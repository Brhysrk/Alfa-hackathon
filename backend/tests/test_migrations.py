"""Обновление существующей базы: схема предыдущей версии (24cde42) без колонок consents.text и consents.text_sha256."""
from sqlalchemy import create_engine, inspect, text
from fastapi.testclient import TestClient
import pytest
from app import migrations
from app.main import create_app
from app.models import Base
from helpers import CONSENT, MANAGER, auth, create

# Таблица consents у v0.5 до появления текста согласия: ровно то, что создавал предыдущий коммит.
OLD_CONSENTS = """CREATE TABLE consents (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    application_id VARCHAR(36) NOT NULL REFERENCES applications (id),
    owner_id VARCHAR(80) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    text_version VARCHAR(20) NOT NULL,
    given_at DATETIME NOT NULL
)"""


def previous_schema(url):
    engine = create_engine(url)
    newer = {"consents", "pipeline_runs", "schema_migrations"}
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name not in newer])
    with engine.begin() as connection:
        connection.execute(text(OLD_CONSENTS))
    return engine


def test_previous_schema_is_upgraded_and_new_applications_can_be_submitted(settings):
    engine = previous_schema(settings.database_url)
    with engine.begin() as connection:  # заявка и согласие, созданные прежней версией
        connection.execute(text("INSERT INTO applications (id, owner_id, inn, product_id, amount, term_months, purpose, status, created_at)"
                                " VALUES ('old-app', 'demo01@alfa-demo.test', '1699900019', 'OBOR', 100000, 12, 'x', 'manual_review', CURRENT_TIMESTAMP)"))
        connection.execute(text("INSERT INTO consents (id, application_id, owner_id, kind, text_version, given_at)"
                                " VALUES ('old-consent', 'old-app', 'demo01@alfa-demo.test', 'bki_request', 'bki-2026-10', CURRENT_TIMESTAMP)"))
    assert "text" not in {c["name"] for c in inspect(engine).get_columns("consents")}
    engine.dispose()
    with TestClient(create_app(settings)) as c:
        columns = {col["name"] for col in inspect(c.app.state.engine).get_columns("consents")}
        assert {"text", "text_sha256"} <= columns
        h = auth(c)
        url = create(c, h)
        assert c.post(url + "/submit", headers=h, json=CONSENT).status_code == 200  # раньше HTTP 500
        with c.app.state.engine.connect() as connection:
            old = connection.execute(text("SELECT text_version, text, text_sha256 FROM consents WHERE id = 'old-consent'")).one()
            applied = {row[0] for row in connection.execute(text("SELECT version FROM schema_migrations"))}
        # Историческое согласие сохранено; текст, которого не было, не придуман.
        assert tuple(old) == ("bki-2026-10", "", "") and "0.5.1-consent-text" in applied
        card = c.get("/bank/applications/old-app", headers=auth(c, MANAGER))
        assert card.status_code == 200 and card.json()["consents"][0]["text_version"] == "bki-2026-10"


def test_upgrade_is_idempotent(settings):
    previous_schema(settings.database_url).dispose()
    engine = create_engine(settings.database_url)
    migrations.upgrade(engine)
    migrations.upgrade(engine)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar() == len(migrations.MIGRATIONS)


def test_unknown_missing_column_stops_the_service_instead_of_failing_later(settings):
    engine = previous_schema(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE application_events RENAME COLUMN status TO state"))
    engine.dispose()
    with pytest.raises(migrations.SchemaOutOfDate, match="application_events.status"):
        with TestClient(create_app(settings)):
            pass
