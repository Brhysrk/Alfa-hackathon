"""Схемные миграции при старте.

`Base.metadata.create_all` создаёт недостающие таблицы, но не меняет существующие. Версия, в которой таблица уже была
(`consents` в v0.5), при обновлении оставалась бы без новых колонок: сервис стартует, healthcheck зелёный, а отправка
заявки падает с HTTP 500. Поэтому каждое изменение существующей таблицы описано шагом ниже: шаг идемпотентен
(смотрит фактические колонки), выполняется до обработки запросов и сохраняет данные. Применённые шаги записываются в
`schema_migrations`.

Исторические согласия не «восстанавливаются»: у строк, созданных до появления текста, `text` и `text_sha256` пустые,
а версия текста (`text_version`) остаётся. Это честнее придуманного текста: по пустому значению видно, что артефакт
не сохранялся.

После шагов проверяется, что в БД есть все колонки моделей. Если нет, сервис не стартует и говорит об этом сразу, а не
отвечает 500 на первой заявке. Для нового изменения таблицы: добавьте шаг в MIGRATIONS (колонка с DEFAULT, чтобы
старые строки остались валидными) и тест на схему предыдущей версии (`tests/test_migrations.py`).
"""
import logging
from sqlalchemy import inspect, text
from .models import Base, SchemaMigration, now

log = logging.getLogger(__name__)


def add_columns(table, columns):
    """Шаг: добавить в существующую таблицу недостающие колонки. columns: [(имя, объявление типа с DEFAULT)]."""
    def step(connection):
        present = {c["name"] for c in inspect(connection).get_columns(table)}
        for name, definition in columns:
            if name not in present:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
                log.warning("Migration: added column %s.%s", table, name)
    return step


# Порядок важен только для читаемости: шаги независимы и идемпотентны.
MIGRATIONS = [
    ("0.5.1-consent-text", add_columns("consents", [("text", "VARCHAR(1000) NOT NULL DEFAULT ''"),
                                                     ("text_sha256", "VARCHAR(64) NOT NULL DEFAULT ''")])),
]


class SchemaOutOfDate(RuntimeError):
    pass


def verify(connection):
    """Все таблицы и колонки моделей должны существовать; иначе сервис нельзя запускать на этой базе."""
    inspector = inspect(connection)
    problems = []
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            problems.append(f"нет таблицы {table.name}")
            continue
        present = {c["name"] for c in inspector.get_columns(table.name)}
        problems += [f"нет колонки {table.name}.{c.name}" for c in table.columns if c.name not in present]
    if problems:
        raise SchemaOutOfDate("Схема БД не соответствует версии сервиса и не обновляется автоматически: "
                              + "; ".join(problems) + ". Добавьте шаг в backend/app/migrations.py")


def upgrade(engine):
    """Создаёт недостающие таблицы, применяет шаги миграции и проверяет итоговую схему."""
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":  # два экземпляра стартуют одновременно: шаги выполняет один
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 5_071_001})
        applied = {row[0] for row in connection.execute(text("SELECT version FROM schema_migrations"))}
        for version, step in MIGRATIONS:
            step(connection)
            if version not in applied:
                connection.execute(SchemaMigration.__table__.insert().values(version=version, applied_at=now()))
        verify(connection)
