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
