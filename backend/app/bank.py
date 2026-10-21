"""Employee queue and audited manual decisions for the synthetic demo."""
from decimal import Decimal
from types import SimpleNamespace
from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from .catalog import money
from .models import Application, ApplicationInfo, BankReview, Evaluation, Event
from .schemas import BankApplicationOut, BankDecision, BankQueueItem
from .scoring import CompanyNotFound, ScoringUnavailable

STATUSES = {"draft", "submitted", "scored", "manual_review", "approved", "counter_offer",
            "info_requested", "rejected", "signing", "issued", "cancelled"}
STEPS = {"approved": "Примите условия, чтобы перейти к подписанию",
         "counter_offer": "Проверьте новые условия и примите предложение либо откажитесь",
         "info_requested": "Дополните данные и отправьте их на повторную оценку",
         "rejected": "Посмотрите причины решения и условия других продуктов"}


def install_bank_routes(app, *, db, employee, catalog, companies, decisions, scoring, view, latest, utc):
    def get_item(session, application_id, lock=False):
        query = select(Application).where(Application.id == application_id)
        item = session.scalar(query.with_for_update() if lock else query)
        if item is None:
            raise HTTPException(404, "Application not found")
        return item

    def updated_at(item):
        return max([utc(item.created_at), *(utc(e.created_at) for e in item.events)])

    def company_card(inn):
        try:
            return companies.bank_card(inn)
        except (CompanyNotFound, OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(503, "Данные компании временно недоступны") from exc

    def detail_view(session, item):
        reviews = session.scalars(select(BankReview).where(BankReview.application_id == item.id)
                                  .order_by(BankReview.id)).all()
        return {**view(session, item), "updated_at": updated_at(item), **company_card(item.inn),
                "reviews": [{"employee_id": r.employee_id, "comment": r.comment, "outcome": r.outcome,
                             "evaluation_id": r.evaluation_id, "created_at": utc(r.created_at)} for r in reviews]}

    @app.get("/bank/applications", response_model=list[BankQueueItem], tags=["bank"])
    def queue(status: str | None = None, limit: int = Query(20, ge=1, le=100),
              offset: int = Query(0, ge=0), employee_id: str = Depends(employee), session: Session = Depends(db)):
        query = select(Application)
        if status is not None:
            statuses = {part.strip() for part in status.split(",")}
            if not statuses <= STATUSES:
                raise HTTPException(422, "Unknown application status")
            query = query.where(Application.status.in_(statuses))
        items = session.scalars(query.order_by(Application.created_at.desc(), Application.id)
                               .limit(limit).offset(offset)).all()
        return [{"id": item.id, "client_name": company_card(item.inn)["client"]["name"], "inn": item.inn,
                 "product_id": catalog.get(item.product_id)["id"], "amount": str(item.amount),
                 "term_months": item.term_months, "status": item.status,
                 "grade": item.scoring.result["grade"] if item.scoring else None,
                 "created_at": utc(item.created_at), "updated_at": updated_at(item)} for item in items]

    @app.get("/bank/applications/{application_id}", response_model=BankApplicationOut, tags=["bank"])
    def detail(application_id: str, employee_id: str = Depends(employee), session: Session = Depends(db)):
        return detail_view(session, get_item(session, application_id))

    @app.post("/bank/applications/{application_id}/decision", response_model=BankApplicationOut, tags=["bank"])
    def decide(application_id: str, data: BankDecision, employee_id: str = Depends(employee), session: Session = Depends(db)):
        item = get_item(session, application_id, lock=True)
        if item.status != "manual_review":
            raise HTTPException(409, "Only manual_review applications can be decided")
        previous = latest(session, item)
        if previous is None or item.scoring is None:
            raise HTTPException(409, "Application must have a saved evaluation")
        decision = {"source": "bank", "outcome": data.outcome, "reasons": data.reasons,
                    "next_steps": data.next_steps or STEPS[data.outcome],
                    "policy_version": decisions.policy["version"], "policy_status": decisions.policy["status"],
                    "manual_policy_version": decisions.policy["manual_review_version"]}
        features, result = previous.features, previous.result
        saved_info = session.get(ApplicationInfo, item.id)
        info = saved_info.data if saved_info else {}
        if data.outcome in ("approved", "counter_offer"):
            try:
                product_id = catalog.validate(item.product_id, data.approved_amount, data.term_months)
                product = catalog.get(product_id)
                if not Decimal(str(product["rate_from"])) <= data.rate <= Decimal(str(product["rate_to"])):
                    raise ValueError("Ставка вне условий продукта")
                if data.approved_amount > item.amount:
                    raise ValueError("Предложение не может превышать запрошенную сумму")
                changed = (data.approved_amount != item.amount or data.term_months != item.term_months
                           or data.rate / 100 != catalog.rate(product_id))
                if (data.outcome == "counter_offer") != changed:
                    raise ValueError("Изменённые условия требуют counter_offer, исходные условия требуют approved")
                offer = SimpleNamespace(id=item.id, inn=item.inn, product_id=product_id, amount=data.approved_amount,
                    term_months=data.term_months, annual_rate=data.rate / 100, purpose=item.purpose, provided_info=info)
                features, result = scoring.score(offer)
                decisions.validate_manual_offer(offer, features, result)
            except (KeyError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
            except ScoringUnavailable as exc:
                raise HTTPException(503, "Оценка временно недоступна, предыдущее состояние сохранено") from exc
            decision.update(approved_amount=money(data.approved_amount), term_months=data.term_months,
                rate=float(data.rate), monthly_payment=features["new_payment"], product_id=product_id,
                offer_features=features, offer_scoring=result)
            item.scoring.features, item.scoring.result = features, result
        elif data.outcome == "info_requested":
            decision["info_request"] = data.info_request.model_dump()
        evaluation = Evaluation(application_id=item.id, features=features, result=result,
                                decision=decision, provided_info=info)
        session.add(evaluation)
        session.flush()
        session.add(BankReview(application_id=item.id, evaluation_id=evaluation.id, employee_id=employee_id,
                               comment=data.comment, outcome=data.outcome))
        item.status = data.outcome
        item.events.append(Event(status=item.status))
        # Render before commit so missing enrichment cannot report an error after saving a decision.
        session.flush()
        response = detail_view(session, item)
        session.commit()
        return response
