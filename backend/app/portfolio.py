"""Собственные обязательства заёмщика перед банком.

БКИ показывает кредиты других организаций, но не то, что этот банк выдал или зарезервировал по соседним
заявкам: без них шесть одинаковых заявок подряд получали одобрение и вместе превышали лимит нагрузки.
Учитываются принятые условия (`signing`: резерв лимита) и выданные кредиты (`issued`) других заявок того же ИНН.
Предложения, которые клиент ещё не принял (`approved`, `counter_offer`), лимит не резервируют.

Ограничения прототипа: график погашения не ведётся, платёж считается действующим весь срок, а в БКИ выданный
здесь кредит появился бы с задержкой, поэтому двойного учёта в синтетике нет.
"""
import hashlib
from decimal import Decimal
from sqlalchemy import select, text
from .models import Application, Evaluation

COMMITTED = ("signing", "issued")


def lock_sqlite_writer(session):
    """Занимает запись до чтения статуса: SQLite игнорирует SELECT FOR UPDATE.

    Уже открытая транзакция драйвера сохраняет блокировку. Ошибку занятости базы
    пропускать нельзя: иначе вызывающий продолжит работу без защиты.
    """
    if session.get_bind().dialect.name == "sqlite":
        connection = session.connection()
        if not connection.connection.driver_connection.in_transaction:
            session.execute(text("BEGIN IMMEDIATE"))


def lock_borrower(session, inn):
    """Сериализует решения по одному заёмщику: проверка лимита и запись принятия идут одной критической секцией.

    PostgreSQL: advisory-блокировка по ИНН до конца транзакции. SQLite: `BEGIN IMMEDIATE` занимает запись на всю базу
    до коммита, поэтому второй писатель ждёт (до таймаута драйвера) и перечитывает уже принятые кредиты. Вызывать нужно
    до первой записи в сессии: внутри открытой записывающей транзакции SQLite её не повторит (это не ошибка, но тогда
    защита зависит от вызывающего).
    """
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        key = int(hashlib.sha256(inn.encode()).hexdigest()[:15], 16)
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
    elif dialect == "sqlite":
        lock_sqlite_writer(session)


def internal_monthly_payment(session, inn, exclude_id=None):
    """Сумма месячных платежей по принятым и выданным кредитам других заявок этого ИНН."""
    query = select(Application).where(Application.inn == inn, Application.status.in_(COMMITTED))
    if exclude_id is not None:
        query = query.where(Application.id != exclude_id)
    total = Decimal("0")
    for item in session.scalars(query).all():
        evaluation = session.scalar(select(Evaluation).where(Evaluation.application_id == item.id)
                                    .order_by(Evaluation.id.desc()).limit(1))
        payment = (evaluation.decision or {}).get("monthly_payment") if evaluation else None
        if payment:
            total += Decimal(str(payment))
    return total
