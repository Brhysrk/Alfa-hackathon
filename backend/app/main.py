import hashlib
import hmac
import logging
import time
from datetime import date
from decimal import Decimal
from contextlib import asynccontextmanager
from datetime import timezone
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker, Session
from . import migrations
from .config import Settings
from .models import Base, Application, Event, ApplicationInfo, Consent, Evaluation, SourceResponse, now
from .schemas import (ApplicationCreate, ApplicationPatch, Login, LoginOut, ApplicationOut, AdditionalInfo, Sign, SubmitIn,
                      MeOut, OfferOut, AssistantRequest, AssistantOut)
from .auth import USERS, issue_token, verify_token, role_for
from .bank import install_bank_routes
from .scoring import ScorecardAdapter
from .catalog import Catalog
from .decisions import DecisionEngine
from .assistant import Assistant, LLMClient, build_facts, name_token, read_company_names
from .integrations import SourceError, SourceNotFound, build_mock_integrations
from .integrations.contracts import AbsTurnoverResponse, CrmProfile
from .integrations.validation import Context, check_source
from .offers import preapproved
from .portfolio import internal_monthly_payment, lock_borrower, lock_sqlite_writer
from .capacity import capacity
from .pipeline.runner import Pipeline
from .pipeline.snapshot import load_snapshot
from .statuses import CONSENT_MAY_BE_MISSING, CONTINUABLE, NEXT_ACTION as NEXT, PROCESSING

# Поля решения, которые видит только банк: клиентский ответ их не содержит.
INTERNAL_DECISION_FIELDS = ("applicability", "audit")

# Текст и версия согласия хранятся вместе с отметкой о согласии: по ним видно, на что клиент согласился.
CONSENT_BKI = {"version": "bki-2026-10",
               "text": "Я разрешаю банку запросить мою кредитную историю в бюро кредитных историй "
                       "для рассмотрения этой кредитной заявки."}


def create_app(settings=None, scorer=None, llm=None, integrations=None):
    settings = settings or Settings.from_env()
    catalog = Catalog(f"{settings.data_dir}/products.csv")
    decisions = DecisionEngine(settings.policy_path, catalog)
    scoring = scorer if scorer is not None else ScorecardAdapter(settings, catalog)
    integrations = integrations if integrations is not None else build_mock_integrations(settings)
    llm = llm if llm is not None else LLMClient(settings.llm_base_url, settings.llm_api_key, settings.llm_model, settings.llm_timeout,
                                         settings.llm_reasoning_effort)
    assistant = Assistant(llm, lambda: map(name_token, read_company_names(settings.data_dir)))
    engine = create_engine(settings.database_url,
        connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    pipeline = Pipeline(sessions=sessions, integrations=integrations, scoring=scoring, decisions=decisions,
                        catalog=catalog, settings=settings)
    as_of = date.fromisoformat(settings.demo_date)

    @asynccontextmanager
    async def lifespan(app):
        migrations.upgrade(engine)  # недостающие таблицы и колонки до первого запроса
        pipeline.recover()
        yield
        pipeline.close()
        engine.dispose()

    app = FastAPI(title="Alfa Hackathon Backend", version="0.5.0", lifespan=lifespan)
    app.state.engine = engine
    app.state.pipeline = pipeline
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
        if lock:
            lock_sqlite_writer(session)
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

    def public_decision(decision):
        """Решение для клиента: без внутренних полей аудита (применимость модели, основание исключения сотрудника).

        Клиентский вид строится из явного списка исключений, а банковская карточка получает решение целиком
        (`internal=True`). Новое внутреннее поле нужно включить в список исключений.
        """
        if not decision:
            return decision
        return {key: value for key, value in decision.items() if key not in INTERNAL_DECISION_FIELDS}

    def needs_recalculation(session, item):
        """Предложение выдано по правилам прежней версии (в признаках нет денежного потока): его нужно пересчитать."""
        if item.status not in ("approved", "counter_offer"):
            return False
        evaluation = latest(session, item)
        return evaluation is not None and "net_monthly_cashflow" not in evaluation.features

    def view(session, item, internal=False):
        evaluation = latest(session, item)
        decision = evaluation.decision if evaluation else None
        if not internal:
            decision = public_decision(decision)
        next_action = "retry_check" if pipeline.failed(session, item) else NEXT[item.status]
        steps = [{"step": s.step, "status": s.status, "text": s.summary["text"],
                  "started_at": utc(s.started_at), "finished_at": utc(s.finished_at)}
                 for s in pipeline.last_run(session, item.id)]
        consent_required = item.status in CONSENT_MAY_BE_MISSING and not has_consent(session, item.id)
        return {"id": item.id, "owner_id": item.owner_id, "inn": item.inn,
                "product_id": catalog.get(item.product_id)["id"], "amount": str(item.amount),
                "term_months": item.term_months, "purpose": item.purpose, "status": item.status,
                "created_at": utc(item.created_at), "scoring": item.scoring.result if item.scoring else None,
                "decision": decision, "next_action": next_action,
                "info_request": decision.get("info_request") if decision and item.status == "info_requested" else None,
                "signing_code": "1234" if item.status == "signing" else None, "steps": steps,
                "consent_required": consent_required, "recalculation_required": needs_recalculation(session, item),
                "events": [{"status": event.status, "created_at": utc(event.created_at)} for event in item.events]}

    def crm_profile(login):
        """Компания клиента по его входу. Реквизиты берутся из клиентского досье банка, а не из формы."""
        try:
            profile = CrmProfile.model_validate(integrations.crm.fetch(login))
        except SourceNotFound as exc:
            raise HTTPException(403, "Для вашей учётной записи нет компании в клиентском досье") from exc
        except (SourceError, ValueError) as exc:  # ValueError: ответ досье не соответствует контракту
            logging.getLogger(__name__).warning("CRM profile unavailable for %s: %s", login, exc)
            raise HTTPException(503, "Клиентское досье временно недоступно") from exc
        problems = check_source("crm", profile, Context(owner=login, inn=profile.company.inn, consent_id=None, as_of=as_of))
        if problems:
            raise HTTPException(503, "Клиентское досье не прошло проверку: " + "; ".join(problems))
        return profile

    def validate_terms(values):
        try:
            return catalog.validate(values["product_id"], values["amount"], values["term_months"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def has_consent(session, application_id):
        return session.scalar(select(Consent.id).where(Consent.application_id == application_id,
                                                       Consent.kind == "bki_request").limit(1)) is not None

    def ensure_consent(session, item, owner_id, given):
        """Согласие на запрос в БКИ. Старой заявке без него продолжение возможно только с явным согласием клиента."""
        if has_consent(session, item.id):
            return
        if given is not True:
            raise HTTPException(422, "Для продолжения нужно согласие на запрос в бюро кредитных историй")
        session.add(Consent(application_id=item.id, owner_id=owner_id, kind="bki_request",
                            text_version=CONSENT_BKI["version"], text=CONSENT_BKI["text"],
                            text_sha256=hashlib.sha256(CONSENT_BKI["text"].encode()).hexdigest()))

    def start(session, item):
        """Фиксирует переход в обработку, захватывает запуск и стартует конвейер; возвращает актуальное состояние."""
        run_id = pipeline.claim(session, item.id)
        session.commit()
        if run_id:
            pipeline.launch(item.id, run_id)
        session.expire_all()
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

    @app.get("/me", response_model=MeOut)
    def me(username: str = Depends(identity)):
        role = role_for(username)
        if role == "bank":
            return {"login": username, "role": role, "company": None, "last_request": None, "consents": {}}
        profile = crm_profile(username)
        last = profile.last_request
        try:
            last_product = catalog.get(last.product_id)["id"] if last is not None else None
        except (KeyError, ValueError):
            last_product = None  # продукт снят с каталога: подсказки «как в прошлый раз» нет, кабинет открывается
        return {"login": username, "role": role, "consents": {"bki_request": CONSENT_BKI},
                "company": {"client_id": profile.client_id, **profile.company.model_dump(),
                            "representative": profile.representative.model_dump()},
                "last_request": None if last_product is None else {"product_id": last_product,
                                                                   "amount": f"{last.amount:.2f}", "term_months": last.term_months,
                                                                   "purpose": last.purpose}}

    @app.get("/me/offers", response_model=list[OfferOut])
    def my_offers(owner_id: str = Depends(owner), session: Session = Depends(db)):
        profile = crm_profile(owner_id)
        try:
            turnover = AbsTurnoverResponse.model_validate(integrations.abs_turnover.fetch(profile.company.inn))
        except (SourceError, ValueError) as exc:
            logging.getLogger(__name__).warning("Turnover unavailable for %s: %s", owner_id, exc)
            raise HTTPException(503, "Обороты по счёту временно недоступны") from exc
        problems = check_source("abs_turnover", turnover,
                                Context(owner=owner_id, inn=profile.company.inn, consent_id=None, as_of=as_of))
        if problems:
            raise HTTPException(503, "Обороты по счёту не прошли проверку: " + "; ".join(problems))
        return preapproved(list(catalog.products.values()), catalog, profile.company.registered_at, turnover.model_dump(),
                           decisions.policy, settings.demo_date, internal_monthly_payment(session, profile.company.inn))

    @app.get("/products")
    def products():
        return list(catalog.products.values())

    @app.post("/applications", status_code=201, response_model=ApplicationOut)
    def create(data: ApplicationCreate, owner_id: str = Depends(owner), session: Session = Depends(db)):
        values = data.model_dump()
        values["product_id"] = validate_terms(values)
        t0 = time.perf_counter()
        profile = crm_profile(owner_id)
        if values["inn"] not in (None, profile.company.inn):
            raise HTTPException(403, "Заявку можно подать только от своей компании")
        values["inn"] = profile.company.inn
        item = Application(owner_id=owner_id, **values)
        item.events.append(Event(status="draft"))
        session.add(item)
        session.flush()
        # Досье фиксируется в снимке заявки при создании: по нему видно, какая компания и какие документы были в банке
        session.add(SourceResponse(application_id=item.id, source="crm", attempt=1, status="ok", request={"key": owner_id},
                                   response=profile.model_dump(mode="json"), error=None,
                                   duration_ms=int((time.perf_counter() - t0) * 1000), requested_at=now()))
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
        for key, value in changes.items():
            setattr(item, key, value)
        item.product_id = canonical_id
        session.commit()
        return view(session, item)

    @app.post("/applications/{application_id}/submit", response_model=ApplicationOut)
    def submit(application_id: str, data: SubmitIn | None = None, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status in ("draft", "scored") and latest(session, item) is None:
            if data is None or not data.consent_bki:
                raise HTTPException(422, "Для отправки заявки нужно согласие на запрос в бюро кредитных историй")
            validate_terms({k: getattr(item, k) for k in ("product_id", "amount", "term_months")})
            ensure_consent(session, item, owner_id, True)
            item.status = "submitted"
            item.events.append(Event(status="submitted"))
            return start(session, item)
        if latest(session, item) is not None or item.status in PROCESSING:
            return view(session, item)
        raise HTTPException(409, "Invalid transition")

    @app.post("/applications/{application_id}/retry", response_model=ApplicationOut)
    def retry(application_id: str, data: SubmitIn | None = None, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if pipeline.failed(session, item):
            ensure_consent(session, item, owner_id, data.consent_bki if data else None)
            return start(session, item)
        if latest(session, item) is not None or item.status in PROCESSING:
            return view(session, item)
        raise HTTPException(409, "Nothing to retry")

    @app.post("/applications/{application_id}/info", response_model=ApplicationOut)
    def provide_info(application_id: str, data: AdditionalInfo, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status != "info_requested":
            raise HTTPException(409, "Information was not requested")
        required = {f["key"] for f in latest(session, item).decision["info_request"]["fields"]}
        changes = data.model_dump(exclude_unset=True, mode="json")
        consent = changes.pop("consent_bki", None)
        if set(changes) != required or any(v is None or v is False for v in changes.values()):
            raise HTTPException(422, "Provide exactly the requested fields; document flags must be true")
        ensure_consent(session, item, owner_id, consent)
        saved = session.get(ApplicationInfo, item.id)
        if saved is None:
            saved = ApplicationInfo(application_id=item.id, data={})
            session.add(saved)
        saved.data = {**saved.data, **changes}
        item.status = "submitted"
        item.events.append(Event(status="submitted"))
        return start(session, item)

    @app.post("/applications/{application_id}/continue", response_model=ApplicationOut)
    def continue_application(application_id: str, data: SubmitIn, owner_id: str = Depends(owner), session: Session = Depends(db)):
        """Продолжение старой заявки: без согласия (до версии 0.5) нужно явное согласие клиента, с согласием, но с
        предложением по прежним правилам, достаточно запроса: банк пересчитает условия на сохранённом снимке."""
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status not in CONTINUABLE or (has_consent(session, item.id) and not needs_recalculation(session, item)):
            raise HTTPException(409, "Продолжение не требуется: условия актуальны или заявка в другом статусе")
        ensure_consent(session, item, owner_id, data.consent_bki)  # согласие есть: ничего не требуется, нет: нужно явное
        item.status = "submitted"
        item.events.append(Event(status="submitted"))
        return start(session, item)

    def capacity_problem(session, item):
        """Условия принимаются только если платёж всё ещё помещается в лимит клиента с учётом принятых и выданных кредитов."""
        evaluation = latest(session, item)
        features, decision = evaluation.features, evaluation.decision
        if "net_monthly_cashflow" not in features:
            return ("Условия выданы по правилам прежней версии. Продолжите заявку: нужно согласие на запрос кредитной "
                    "истории и пересчёт условий, либо подайте новую заявку с теми же параметрами")
        scored = Decimal(str(features.get("internal_monthly_payment", 0)))
        current = internal_monthly_payment(session, item.inn, item.id)
        others = Decimal(str(features["bki_monthly_payment"])) - scored + current
        cap = capacity(decisions.policy, {**features, "bki_monthly_payment": others})
        if Decimal(str(decision["monthly_payment"])) > cap["available"]:
            return ("Лимит клиента изменился: по другим принятым и выданным кредитам этот платёж уже не помещается. "
                    "Подайте новую заявку на меньшую сумму или измените срок")
        return None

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
        if item.status in ("approved", "counter_offer"):
            lock_borrower(session, item.inn)  # решения по одному заёмщику идут по очереди
            problem = capacity_problem(session, item)
            if problem:
                raise HTTPException(409, problem)
        return transition(session, item, "signing", {"approved", "counter_offer"})

    @app.post("/applications/{application_id}/decline", response_model=ApplicationOut)
    def decline(application_id: str, owner_id: str = Depends(owner), session: Session = Depends(db)):
        # Отказаться можно и после принятия, до подписания: принятое предложение занимает лимит клиента, а отмена его освобождает.
        return transition(session, get_application(session, application_id, owner_id, lock=True), "cancelled",
                          {"approved", "counter_offer", "signing"})

    @app.post("/applications/{application_id}/sign", response_model=ApplicationOut)
    def sign(application_id: str, data: Sign, owner_id: str = Depends(owner), session: Session = Depends(db)):
        item = get_application(session, application_id, owner_id, lock=True)
        if item.status not in ("signing", "issued"):
            raise HTTPException(409, "Invalid transition")
        if not hmac.compare_digest(data.code, "1234"):
            raise HTTPException(422, "Неверный демонстрационный код")
        return transition(session, item, "issued", {"signing"})

    install_bank_routes(app, db=db, employee=employee, catalog=catalog, pipeline=pipeline,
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
            snapshot = load_snapshot(session, item.id)
            name = snapshot.get("crm").company.name if snapshot.has("crm") else None
            facts = build_facts(view(session, item), product, name, evaluation.features if evaluation else None,
                                catalog.rate(product["id"]), decisions.policy)
            status, inn = item.status, item.inn
        return assistant.reply(facts, status, [m.model_dump() for m in data.messages], inn)

    return app
