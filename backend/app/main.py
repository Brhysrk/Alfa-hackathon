import hmac
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker, Session
from .config import Settings
from .models import Base, Application, Event, ScoringResult
from .schemas import ApplicationCreate, ApplicationPatch, Login, ApplicationOut
from .auth import USERS, issue_token, verify_token
from .scoring import ScorecardAdapter, ScoringUnavailable

# Provisional technical IDs, not imported bank product terms.
PRODUCTS = [{"id": "working_capital", "name": "Оборотный кредит"},
            {"id": "investment", "name": "Инвестиционный кредит"},
            {"id": "overdraft", "name": "Овердрафт"},
            {"id": "express", "name": "Экспресс-кредит"}]


def create_app(settings=None, scorer=None):
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url,
                           connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {},
                           pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    scoring = scorer if scorer is not None else ScorecardAdapter(settings)

    @asynccontextmanager
    async def lifespan(app):
        # Bootstrap only. Replace with migrations before evolving a deployed schema.
        Base.metadata.create_all(engine)
        yield
        engine.dispose()

    app = FastAPI(title="Alfa Hackathon Backend", version="0.1.0", lifespan=lifespan)
    app.state.engine = engine
    app.add_middleware(CORSMiddleware, allow_origins=[settings.cors_origin],
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
    bearer = HTTPBearer(auto_error=False)

    def db():
        with sessions() as session:
            yield session

    def owner(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials is None:
            raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
        return verify_token(credentials.credentials, settings.secret_key)

    def get_application(session, application_id, owner_id, lock=False):
        query = select(Application).where(Application.id == application_id, Application.owner_id == owner_id)
        if lock:
            query = query.with_for_update()
        item = session.scalar(query)
        if item is None:
            raise HTTPException(404, "Application not found")
        return item

    def validate_product(product_id):
        if product_id not in {p["id"] for p in PRODUCTS}:
            raise HTTPException(422, "Unknown product_id; see GET /products")

    def view(item):
        return {"id": item.id, "owner_id": item.owner_id, "inn": item.inn,
                "product_id": item.product_id, "amount": str(item.amount),
                "term_months": item.term_months, "purpose": item.purpose, "status": item.status,
                "created_at": item.created_at,
                "scoring": item.scoring.result if item.scoring else None,
                "decision": None,
                "next_action": "Решение ожидает согласованного слоя правил" if item.status == "scored" else "Заполните и отправьте заявку",
                "events": [{"status": event.status, "created_at": event.created_at} for event in item.events]}

    @app.get("/health")
    def health(session: Session = Depends(db)):
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @app.post("/auth/login")
    def login(data: Login):
        if data.username not in USERS or not hmac.compare_digest(data.password.encode(), settings.demo_password.encode()):
            raise HTTPException(401, "Invalid credentials")
        return {"access_token": issue_token(data.username, settings.secret_key), "token_type": "bearer", "expires_in": 3600}

    @app.get("/products")
    def products():
        return PRODUCTS

    @app.post("/applications", status_code=201, response_model=ApplicationOut)
    def create(data: ApplicationCreate, owner_id: str = Depends(owner), session: Session = Depends(db)):
        validate_product(data.product_id)
        item = Application(owner_id=owner_id, **data.model_dump())
        item.events.append(Event(status="draft"))
        session.add(item)
        session.commit()
        return view(item)

    @app.get("/applications", response_model=list[ApplicationOut])
    def listing(owner_id: str = Depends(owner), session: Session = Depends(db),
                limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
        items = session.scalars(select(Application).where(Application.owner_id == owner_id)
                                .order_by(Application.created_at.desc(), Application.id).limit(limit).offset(offset)).all()
        return [view(item) for item in items]

    @app.get("/applications/{application_id}", response_model=ApplicationOut)
    def detail(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        return view(get_application(session, application_id, owner_id))

    @app.patch("/applications/{application_id}", response_model=ApplicationOut)
    def patch(application_id: str, data: ApplicationPatch, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status != "draft":
            raise HTTPException(409, "Only drafts can be edited")
        changes = data.model_dump(exclude_unset=True)
        if any(value is None for value in changes.values()):
            raise HTTPException(422, "Fields cannot be null")
        if "product_id" in changes:
            validate_product(changes["product_id"])
        for key, value in changes.items():
            setattr(item, key, value)
        session.commit()
        return view(item)

    @app.post("/applications/{application_id}/submit", response_model=ApplicationOut)
    def submit(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status == "scored":
            return view(item)
        if item.status != "draft":
            raise HTTPException(409, "Invalid transition")
        try:
            features, result = scoring.score(item)
        except ScoringUnavailable:
            logging.getLogger(__name__).warning("Scoring unavailable for application %s", item.id)
            raise HTTPException(503, "Real scorecard or matching feature snapshot unavailable; application remains draft")
        item.events.extend([Event(status="submitted"), Event(status="scored")])
        item.scoring = ScoringResult(features=features, result=result)
        item.status = "scored"
        session.commit()
        return view(item)

    return app
