import hmac
import logging
from contextlib import asynccontextmanager
from datetime import timezone
from types import SimpleNamespace
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker, Session
from .config import Settings
from .models import Base, Application, Event, ScoringResult, ApplicationInfo, Evaluation
from .schemas import (ApplicationCreate, ApplicationPatch, Login, LoginOut, ApplicationOut, AdditionalInfo, Sign, valid_inn,
                      AssistantRequest, AssistantOut)
from .auth import USERS, issue_token, verify_token, role_for
from .bank import install_bank_routes
from .scoring import ScorecardAdapter, ScoringUnavailable, CompanyData, CompanyNotFound
from .catalog import Catalog
from .decisions import DecisionEngine
from .assistant import Assistant, LLMClient, build_facts, name_token

NEXT = {"draft": "submit", "scored": "submit", "approved": "accept_or_decline",
        "counter_offer": "accept_or_decline", "info_requested": "provide_info", "manual_review": "wait_review",
        "signing": "sign", "issued": "none", "rejected": "none", "cancelled": "none"}


def create_app(settings=None, scorer=None, llm=None):
    settings = settings or Settings.from_env()
    catalog = Catalog(f"{settings.data_dir}/products.csv")
    companies = CompanyData(settings)
    decisions = DecisionEngine(settings.policy_path, catalog)
    scoring = scorer if scorer is not None else ScorecardAdapter(settings, catalog, companies)
    llm = llm if llm is not None else LLMClient(settings.llm_base_url, settings.llm_api_key, settings.llm_model, settings.llm_timeout,
                                         settings.llm_reasoning_effort)
    assistant = Assistant(llm, lambda: map(name_token, companies.tables["companies"]["name"]))
    engine = create_engine(settings.database_url,
        connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(app):
        Base.metadata.create_all(engine)
        yield
        engine.dispose()

    app = FastAPI(title="Alfa Hackathon Backend", version="0.4.0", lifespan=lifespan)
    app.state.engine = engine
    app.add_middleware(CORSMiddleware, allow_origins=[settings.cors_origin],
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
    bearer = HTTPBearer(auto_error=False)

    def db():
        with sessions() as session:
            yield session

    def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials is None:
            raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
        return verify_token(credentials.credentials, settings.secret_key)

    def owner(username: str = Depends(identity)):
        if role_for(username) != "client":
            raise HTTPException(403, "Client role required")
        return username

    def employee(username: str = Depends(identity)):
        if role_for(username) != "bank":
            raise HTTPException(403, "Bank role required")
        return username

    def get_application(session, application_id, owner_id, lock=False):
        query = select(Application).where(Application.id == application_id, Application.owner_id == owner_id)
        if lock:
            query = query.with_for_update()
        item = session.scalar(query)
        if item is None:
            raise HTTPException(404, "Application not found")
        return item

    def latest(session, item):
        return session.scalar(select(Evaluation).where(Evaluation.application_id == item.id).order_by(Evaluation.id.desc()).limit(1))

    def utc(value):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

    def view(session, item):
        evaluation = latest(session, item)
        decision = evaluation.decision if evaluation else None
        return {"id": item.id, "owner_id": item.owner_id, "inn": item.inn,
                "product_id": catalog.get(item.product_id)["id"], "amount": str(item.amount),
                "term_months": item.term_months, "purpose": item.purpose, "status": item.status,
                "created_at": utc(item.created_at), "scoring": item.scoring.result if item.scoring else None,
                "decision": decision, "next_action": NEXT[item.status],
                "info_request": decision.get("info_request") if decision and item.status == "info_requested" else None,
                "signing_code": "1234" if item.status == "signing" else None,
                "events": [{"status": event.status, "created_at": utc(event.created_at)} for event in item.events]}

    def validate_company(inn):
        try:
            return companies.company(inn)
        except CompanyNotFound as exc:
            raise HTTPException(422, str(exc)) from exc
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "Данные компаний временно недоступны") from exc

    def validate_terms(values):
        try:
            return catalog.validate(values["product_id"], values["amount"], values["term_months"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def evaluate(session, item):
        saved_info = session.get(ApplicationInfo, item.id)
        info = saved_info.data if saved_info else {}
        request = SimpleNamespace(id=item.id, inn=item.inn, product_id=catalog.get(item.product_id)["id"],
            amount=item.amount, term_months=item.term_months, purpose=item.purpose, provided_info=info)
        try:
            features, result = scoring.score(request)
            decision = decisions.decide(request, features, result, scoring)
        except CompanyNotFound as exc:
            raise HTTPException(422, str(exc)) from exc
        except ScoringUnavailable as exc:
            logging.getLogger(__name__).warning("Scoring unavailable for application %s", item.id)
            raise HTTPException(503, "Оценка временно недоступна, предыдущее состояние сохранено") from exc
        item.events.append(Event(status="scored"))
        if item.scoring is None:
            item.scoring = ScoringResult(features=features, result=result)
        else:
            item.scoring.features, item.scoring.result = features, result
        session.add(Evaluation(application_id=item.id, features=features, result=result, decision=decision, provided_info=info))
        item.status = decision["outcome"]
        item.events.append(Event(status=item.status))
        session.commit()
        return view(session, item)

    @app.get("/health")
    def health(session: Session = Depends(db)):
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @app.post("/auth/login", response_model=LoginOut)
    def login(data: Login):
        if data.username not in USERS or not hmac.compare_digest(data.password.encode(), settings.demo_password.encode()):
            raise HTTPException(401, "Invalid credentials")
        return {"access_token": issue_token(data.username, settings.secret_key), "token_type": "bearer",
                "expires_in": 3600, "role": role_for(data.username)}

    @app.get("/products")
    def products():
        return list(catalog.products.values())

    @app.get("/companies/{inn}")
    def company(inn: str, owner_id: str = Depends(owner)):
        try:
            valid_inn(inn)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return validate_company(inn)

    @app.get("/demo/clients")
    def demo_clients(owner_id: str = Depends(owner)):
        return companies.clients()

    @app.post("/applications", status_code=201, response_model=ApplicationOut)
    def create(data: ApplicationCreate, owner_id: str = Depends(owner), session: Session = Depends(db)):
        values = data.model_dump()
        values["product_id"] = validate_terms(values)
        validate_company(data.inn)
        item = Application(owner_id=owner_id, **values)
        item.events.append(Event(status="draft"))
        session.add(item)
        session.commit()
        return view(session, item)

    @app.get("/applications", response_model=list[ApplicationOut])
    def listing(owner_id: str = Depends(owner), session: Session = Depends(db),
                limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
        items = session.scalars(select(Application).where(Application.owner_id == owner_id)
            .order_by(Application.created_at.desc(), Application.id).limit(limit).offset(offset)).all()
        return [view(session, item) for item in items]

    @app.get("/applications/{application_id}", response_model=ApplicationOut)
    def detail(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        return view(session, get_application(session, application_id, owner_id))

    @app.patch("/applications/{application_id}", response_model=ApplicationOut)
    def patch(application_id: str, data: ApplicationPatch, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status != "draft":
            raise HTTPException(409, "Only drafts can be edited")
        changes = data.model_dump(exclude_unset=True)
        if any(value is None for value in changes.values()):
            raise HTTPException(422, "Fields cannot be null")
        values = {key: getattr(item, key) for key in ("product_id", "amount", "term_months")}
        values.update(changes)
        canonical_id = validate_terms(values)
        if "inn" in changes:
            validate_company(changes["inn"])
        for key, value in changes.items():
            setattr(item, key, value)
        item.product_id = canonical_id
        session.commit()
        return view(session, item)

    @app.post("/applications/{application_id}/submit", response_model=ApplicationOut)
    def submit(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if latest(session, item) is not None:
            return view(session, item)
        if item.status not in ("draft", "scored"):
            raise HTTPException(409, "Invalid transition")
        validate_terms({k: getattr(item, k) for k in ("product_id", "amount", "term_months")})
        item.events.append(Event(status="submitted"))
        return evaluate(session, item)

    @app.post("/applications/{application_id}/info", response_model=ApplicationOut)
    def provide_info(application_id: str, data: AdditionalInfo, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status != "info_requested":
            raise HTTPException(409, "Information was not requested")
        required = {f["key"] for f in latest(session, item).decision["info_request"]["fields"]}
        changes = data.model_dump(exclude_unset=True, mode="json")
        if set(changes) != required or any(v is None or v is False for v in changes.values()):
            raise HTTPException(422, "Provide exactly the requested fields; document flags must be true")
        saved = session.get(ApplicationInfo, item.id)
        if saved is None:
            saved = ApplicationInfo(application_id=item.id, data={})
            session.add(saved)
        saved.data = {**saved.data, **changes}
        session.flush()
        return evaluate(session, item)

    def transition(session, item, target, allowed):
        if item.status == target:
            return view(session, item)
        if item.status not in allowed:
            raise HTTPException(409, "Invalid transition")
        item.status = target
        item.events.append(Event(status=target))
        session.commit()
        return view(session, item)

    @app.post("/applications/{application_id}/accept", response_model=ApplicationOut)
    def accept(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status == "issued":
            return view(session, item)
        return transition(session, item, "signing", {"approved", "counter_offer"})

    @app.post("/applications/{application_id}/decline", response_model=ApplicationOut)
    def decline(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        return transition(session, get_application(session, application_id, owner_id, lock=True), "cancelled", {"approved", "counter_offer"})

    @app.post("/applications/{application_id}/sign", response_model=ApplicationOut)
    def sign(application_id: str, data: Sign, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status not in ("signing", "issued"):
            raise HTTPException(409, "Invalid transition")
        if not hmac.compare_digest(data.code, "1234"):
            raise HTTPException(422, "Неверный демонстрационный код")
        return transition(session, item, "issued", {"signing"})

    install_bank_routes(app, db=db, employee=employee, catalog=catalog, companies=companies,
                        decisions=decisions, scoring=scoring, view=view, latest=latest, utc=utc)
    @app.get("/assistant/status")
    def assistant_status():
        return {"enabled": llm.enabled, "model": llm.model if llm.enabled else None}

    @app.post("/applications/{application_id}/assistant", response_model=AssistantOut)
    def ask_assistant(application_id: str, data: AssistantRequest, owner_id: str = Depends(owner)):
        with sessions() as session:
            item = get_application(session, application_id, owner_id)
            evaluation = latest(session, item)
            product = catalog.get(item.product_id)
            try:
                name = companies.company(item.inn)["name"]
            except (CompanyNotFound, OSError, ValueError, KeyError):
                name = None
            facts = build_facts(view(session, item), product, name, evaluation.features if evaluation else None,
                                catalog.rate(product["id"]), decisions.policy["pti_cap"])
            status, inn = item.status, item.inn
        return assistant.reply(facts, status, [m.model_dump() for m in data.messages], inn)

    return app
