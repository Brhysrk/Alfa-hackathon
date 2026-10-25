from datetime import datetime, timezone
from uuid import uuid4
from decimal import Decimal
from sqlalchemy import String, Numeric, ForeignKey, JSON, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(80), index=True)
    inn: Mapped[str] = mapped_column(String(12))
    product_id: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    term_months: Mapped[int]
    purpose: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    events: Mapped[list["Event"]] = relationship(order_by="Event.created_at", cascade="all, delete-orphan")
    scoring: Mapped["ScoringResult | None"] = relationship(uselist=False, cascade="all, delete-orphan")


class Event(Base):
    __tablename__ = "application_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ScoringResult(Base):
    __tablename__ = "scoring_results"
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), primary_key=True)
    features: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ApplicationInfo(Base):
    __tablename__ = "application_info"
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class Evaluation(Base):
    __tablename__ = "application_evaluations"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    features: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    decision: Mapped[dict] = mapped_column(JSON)
    provided_info: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BankReview(Base):
    __tablename__ = "bank_reviews"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    evaluation_id: Mapped[int] = mapped_column(ForeignKey("application_evaluations.id"), unique=True)
    employee_id: Mapped[str] = mapped_column(String(80))
    comment: Mapped[str] = mapped_column(String(2000))
    outcome: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SourceResponse(Base):
    """Одна попытка запроса к источнику данных. Последний успешный ответ каждого источника — снимок заявки."""
    __tablename__ = "source_responses"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    attempt: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))  # ok | timeout | unavailable | not_found | error | invalid | invalidated
    request: Mapped[dict] = mapped_column(JSON)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int]
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PipelineStep(Base):
    """Журнал конвейера: что сделала система по заявке. summary видит клиент, details только банк."""
    __tablename__ = "pipeline_steps"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    run_id: Mapped[str] = mapped_column(String(36))
    step: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))  # ok | failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict] = mapped_column(JSON)
    details: Mapped[dict] = mapped_column(JSON)


class Consent(Base):
    """Согласие клиента на запрос в бюро кредитных историй: версия, текст и его хеш на момент согласия."""
    __tablename__ = "consents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    owner_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))
    text_version: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(String(1000), default="")
    text_sha256: Mapped[str] = mapped_column(String(64), default="")
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SchemaMigration(Base):
    """Какие шаги схемной миграции (migrations.py) применены к этой базе."""
    __tablename__ = "schema_migrations"
    version: Mapped[str] = mapped_column(String(40), primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PipelineRun(Base):
    """Кто сейчас ведёт заявку по конвейеру. Запись есть только у активного запуска.

    owner — экземпляр сервиса, heartbeat_at — аренда: чужой живой запуск нельзя перехватить, а упавший
    (аренда истекла) можно. rerun — пока шёл запуск, пришла новая версия данных (например ответ на дозапрос)
    и после его завершения нужен ещё один проход.
    """
    __tablename__ = "pipeline_runs"
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36))
    owner: Mapped[str] = mapped_column(String(36))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rerun: Mapped[bool] = mapped_column(default=False)
