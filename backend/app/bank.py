"""Employee queue and audited manual decisions for the synthetic demo."""
from decimal import Decimal
from uuid import uuid4
from types import SimpleNamespace
from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from .catalog import money
from .integrations import SOURCES
from .models import (Application, ApplicationInfo, BankReview, Consent, Evaluation, Event, PipelineStep, SourceResponse, now)
from .offers import business_age_months
from .portfolio import internal_monthly_payment, lock_borrower, lock_sqlite_writer
from .pipeline.snapshot import attempts_by_source, invalidate, load_snapshot
from .schemas import BankApplicationOut, BankDecision, BankQueueItem
from .scoring import ScoringUnavailable
from .statuses import STATUSES

STEPS = {"approved": "Примите условия, чтобы перейти к подписанию",
         "counter_offer": "Проверьте новые условия и примите предложение либо откажитесь",
         "info_requested": "Дополните данные и отправьте их на повторную оценку",
         "rejected": "Посмотрите причины решения и условия других продуктов"}


def company_card(inn, snapshot, on_date):
    """Сведения о компании для карточки сотрудника: из снимка заявки, а не из живых источников."""
    crm = snapshot.get("crm") if snapshot.has("crm") else None
    client = {"name": crm.company.name if crm else None, "inn": inn,
              "type": None if crm is None else ("OOO" if crm.company.legal_form == "ООО" else "IP")}
    enrichment = {}
    if snapshot.has("egrul"):
        e = snapshot.get("egrul")
        # возраст считается так же, как в признаках скоринга и правилах: на дату оценки, дни / 365,25 * 12
        enrichment["egrul"] = {"status": e.status.text, "registered_at": e.registered_at, "okved": e.okved_main,
                               "business_age_months": round(business_age_months(e.registered_at, on_date), 1),
                               "region": e.address.region, "liquidation": e.liquidation_in_progress}
    if snapshot.has("fns"):
        f = snapshot.get("fns")
        enrichment["fns"] = {"revenue_last_year": money(f.statements.revenue), "tax_debt": money(f.tax_debt.amount),
                             "employees": f.employees}
    if snapshot.has("bki"):
        b = snapshot.get("bki").summary
        enrichment["bki"] = {"active_loans": b.obligations, "overdue_days_max": b.max_dpd, "requests_30d": b.inquiries_30d}
    return {"client": client, "enrichment": enrichment}


def install_bank_routes(app, *, db, employee, catalog, pipeline, decisions, scoring, view, latest, utc):
    def get_item(session, application_id, lock=False):
        if lock:
            lock_sqlite_writer(session)
        query = select(Application).where(Application.id == application_id)
        item = session.scalar(query.with_for_update() if lock else query)
        if item is None:
            raise HTTPException(404, "Application not found")
        return item

    def updated_at(item):
        return max([utc(item.created_at), *(utc(e.created_at) for e in item.events)])

    def detail_view(session, item):
        reviews = session.scalars(select(BankReview).where(BankReview.application_id == item.id)
                                  .order_by(BankReview.id)).all()
        consents = session.scalars(select(Consent).where(Consent.application_id == item.id).order_by(Consent.given_at)).all()
        steps = [{"step": s.step, "status": s.status, "text": s.summary["text"], "details": s.details,
                  "started_at": utc(s.started_at), "finished_at": utc(s.finished_at)}
                 for s in pipeline.last_run(session, item.id)]
        return {**view(session, item, internal=True), "updated_at": updated_at(item), **company_card(item.inn, load_snapshot(session, item.id), pipeline.as_of.isoformat()),
                "steps": steps, "sources": [{**s, "attempts": [{**a, "requested_at": utc(a["requested_at"])} for a in s["attempts"]]}
                                            for s in attempts_by_source(session, item.id)],
                "consents": [{"kind": c.kind, "text_version": c.text_version, "given_at": utc(c.given_at)} for c in consents],
                "reviews": [{"employee_id": r.employee_id, "comment": r.comment, "outcome": r.outcome,
                             "evaluation_id": r.evaluation_id, "created_at": utc(r.created_at)} for r in reviews]}

    @app.get("/bank/applications", response_model=list[BankQueueItem], tags=["bank"])
    def queue(status: str | None = None, limit: int = Query(20, ge=1, le=100),
              offset: int = Query(0, ge=0), employee_id: str = Depends(employee), session: Session = Depends(db)):
        query = select(Application)
        if status is not None:
            statuses = {part.strip() for part in status.split(",")}
            if not statuses <= set(STATUSES):
                raise HTTPException(422, "Unknown application status")
            query = query.where(Application.status.in_(statuses))
        else:  # чужие черновики банку не видны, пока клиент не отправил заявку
            query = query.where(Application.status != "draft")
        items = session.scalars(query.order_by(Application.created_at.desc(), Application.id)
                               .limit(limit).offset(offset)).all()
        names = {}
        if items:
            rows = session.scalars(select(SourceResponse).where(
                SourceResponse.application_id.in_([i.id for i in items]), SourceResponse.source == "crm",
                SourceResponse.status == "ok")).all()
            names = {r.application_id: r.response["company"]["name"] for r in rows}
        return [{"id": item.id, "client_name": names.get(item.id, f"ИНН {item.inn}"), "inn": item.inn,
                 "product_id": catalog.get(item.product_id)["id"], "amount": str(item.amount),
                 "term_months": item.term_months, "status": item.status,
                 "grade": item.scoring.result["grade"] if item.scoring else None,
                 "created_at": utc(item.created_at), "updated_at": updated_at(item)} for item in items]

    @app.get("/bank/applications/{application_id}", response_model=BankApplicationOut, tags=["bank"])
    def detail(application_id: str, employee_id: str = Depends(employee), session: Session = Depends(db)):
        return detail_view(session, get_item(session, application_id))

    @app.post("/bank/applications/{application_id}/refresh-data", response_model=BankApplicationOut, tags=["bank"])
    def refresh_data(application_id: str, employee_id: str = Depends(employee), session: Session = Depends(db)):
        """Сотрудник запрашивает свежие данные источников (например, после снятия ограничения по счёту) и пересчёт."""
        item = get_item(session, application_id, lock=True)
        if item.status != "manual_review":
            raise HTTPException(409, "Обновить данные можно только у заявки на ручном рассмотрении")
        if session.scalar(select(Consent.id).where(Consent.application_id == item.id).limit(1)) is None:
            raise HTTPException(409, "Нет согласия клиента на запрос кредитной истории: сначала клиент должен продолжить заявку")
        invalidate(session, item.id, [name for name in SOURCES if name != "crm"],
                   f"Обновление данных по запросу сотрудника {employee_id}")
        item.status = "submitted"
        item.events.append(Event(status="submitted"))
        run_id = pipeline.claim(session, item.id)
        t = now()  # запись открывает журнал нового прохода, поэтому клиент и сотрудник видят, откуда он начался
        session.add(PipelineStep(application_id=item.id, run_id=run_id or str(uuid4()), step="refresh", status="ok",
                                 started_at=t, finished_at=t,
                                 summary={"text": "Сотрудник запросил обновление данных источников"},
                                 details={"employee_id": employee_id}))
        session.commit()
        if run_id:
            pipeline.launch(item.id, run_id)
        session.expire_all()
        return detail_view(session, item)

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
                    "manual_policy_version": decisions.policy["manual_review_version"],
                    "applicability": decisions.applicability(previous.features),
                    # какой файл политики и какая модель действовали в момент ручного решения (как у автоматического)
                    "audit": {"policy_sha256": decisions.policy_sha256, "model_sha256": getattr(scoring, "model_sha256", None)}}
        features, result = previous.features, previous.result
        saved_info = session.get(ApplicationInfo, item.id)
        info = saved_info.data if saved_info else {}
        if data.outcome in ("approved", "counter_offer"):
            lock_borrower(session, item.inn)
            snapshot = load_snapshot(session, item.id)
            if snapshot.missing():
                raise HTTPException(409, "У заявки нет снимка данных: она создана до версии 0.5. Клиент должен продолжить заявку, "
                                         "дав согласие на запрос кредитной истории, после чего данные будут собраны заново")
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
                    term_months=data.term_months, annual_rate=data.rate / 100, purpose=item.purpose, provided_info=info,
                    snapshot=snapshot, internal_monthly_payment=internal_monthly_payment(session, item.inn, item.id))
                features, result = scoring.score(offer)
                decisions.validate_manual_offer(offer, features, result, data.population_exception)
            except (KeyError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
            except ScoringUnavailable as exc:
                raise HTTPException(503, "Оценка временно недоступна, предыдущее состояние сохранено") from exc
            decision.update(approved_amount=money(data.approved_amount), term_months=data.term_months,
                rate=float(data.rate), monthly_payment=features["new_payment"], product_id=product_id,
                offer_features=features, offer_scoring=result)
            decision["applicability"] = {**decisions.applicability(features),
                                         "exception_basis": (data.population_exception or "").strip() or None}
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
        # Render before commit so a rendering error cannot report a failure after saving a decision.
        session.flush()
        response = detail_view(session, item)
        session.commit()
        return response
