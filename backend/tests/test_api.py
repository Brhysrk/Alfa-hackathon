import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings
from app.scoring import ScoringUnavailable, ScorecardAdapter, FEATURES

PAYLOAD = {"inn": "7707083893", "product_id": "working_capital", "amount": "100000.00", "term_months": 12, "purpose": "Закупка материалов"}


class FakeScorer:
    # Test double only. Never available via application configuration.
    def __init__(self):
        self.calls = 0

    def score(self, application):
        self.calls += 1
        return {"pti": 0.15}, {"score": 619, "pd": 0.01, "grade": "C", "reasons": [], "model_version": "TEST-ONLY"}


@pytest.fixture
def settings(tmp_path):
    return Settings(f"sqlite:///{tmp_path}/test.db", "s" * 40, "test-password-long")


def auth(client, username="demo01@alfa-demo.test"):
    response = client.post("/auth/login", json={"username": username, "password": "test-password-long"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_full_lifecycle_and_restart(settings):
    scorer = FakeScorer()
    with TestClient(create_app(settings, scorer)) as client:
        assert client.get("/health").json()["database"] == "ok"
        headers = auth(client)
        created = client.post("/applications", headers=headers, json=PAYLOAD)
        assert created.status_code == 201
        application_id = created.json()["id"]
        url = f"/applications/{application_id}"
        assert client.patch(url, headers=headers, json={"purpose": "Новая цель"}).status_code == 200
        result = client.post(url + "/submit", headers=headers)
        assert result.status_code == 200
        assert result.json()["status"] == "scored"
        assert result.json()["decision"] is None
        assert [e["status"] for e in result.json()["events"]] == ["draft", "submitted", "scored"]
        assert client.post(url + "/submit", headers=headers).status_code == 200
        assert scorer.calls == 1
        assert client.patch(url, headers=headers, json={"amount": "200000"}).status_code == 409
        assert len(client.get("/applications", headers=headers).json()) == 1
    with TestClient(create_app(settings, scorer)) as restarted:
        saved = restarted.get(url, headers=auth(restarted)).json()
        assert saved["scoring"]["model_version"] == "TEST-ONLY"
        assert saved["purpose"] == "Новая цель"


def test_access_isolation(settings):
    with TestClient(create_app(settings, FakeScorer())) as client:
        first, second = auth(client), auth(client, "demo02@alfa-demo.test")
        application_id = client.post("/applications", headers=first, json=PAYLOAD).json()["id"]
        url = f"/applications/{application_id}"
        assert client.get(url).status_code == 401
        assert client.get(url, headers={"Authorization": "Bearer bad.token"}).status_code == 401
        assert client.get(url, headers=second).status_code == 404
        assert client.patch(url, headers=second, json={"purpose": "wrong"}).status_code == 404
        assert client.post(url + "/submit", headers=second).status_code == 404
        assert client.get("/applications", headers=second).json() == []


@pytest.mark.parametrize("changes", [{"inn": "7707083894"}, {"amount": "-1"}, {"amount": "NaN"},
    {"amount": "0.001"}, {"term_months": 0}, {"term_months": True}, {"product_id": "unknown"},
    {"owner_id": "intruder"}, {"purpose": "   "}, {"inn": "１２３４５６７８９０"}])
def test_input_validation(settings, changes):
    with TestClient(create_app(settings, FakeScorer())) as client:
        assert client.post("/applications", headers=auth(client), json={**PAYLOAD, **changes}).status_code == 422


def test_null_patch_rejected(settings):
    with TestClient(create_app(settings, FakeScorer())) as client:
        headers = auth(client)
        application_id = client.post("/applications", headers=headers, json=PAYLOAD).json()["id"]
        assert client.patch(f"/applications/{application_id}", headers=headers, json={"amount": None}).status_code == 422


def test_missing_model_keeps_draft(settings):
    with TestClient(create_app(settings)) as client:
        headers = auth(client)
        application_id = client.post("/applications", headers=headers, json=PAYLOAD).json()["id"]
        url = f"/applications/{application_id}"
        assert client.post(url + "/submit", headers=headers).status_code == 503
        item = client.get(url, headers=headers).json()
        assert item["status"] == "draft" and item["scoring"] is None
        assert len(item["events"]) == 1


def test_wrong_password_and_openapi(settings):
    with TestClient(create_app(settings, FakeScorer())) as client:
        assert client.post("/auth/login", json={"username": "demo01@alfa-demo.test", "password": "wrong"}).status_code == 401
        schema = client.get("/openapi.json").json()
        assert "/applications/{application_id}/submit" in schema["paths"]
        assert client.get("/docs").status_code == 200


def test_adapter_validates_request_binding_and_calls_real_interface(tmp_path):
    # Simulate external module contract without shipping/replacing Semyon's actual model.
    scoring_dir = tmp_path / "scoring"
    scoring_dir.mkdir()
    (scoring_dir / "scorer.py").write_text('''class Scorecard:
    @classmethod
    def load(cls): return cls()
    def score(self, features):
        return {"score": 600, "pd": 0.02, "grade": "C", "reasons": [], "model_version": "INTERFACE-TEST"}
''')
    snapshots = tmp_path / "snapshots.json"
    snapshots.write_text(json.dumps([{**PAYLOAD, "features": {key: 0 for key in FEATURES}}]))
    settings = Settings("sqlite://", "s" * 40, "test-password-long", str(snapshots), str(scoring_dir))
    from types import SimpleNamespace
    from decimal import Decimal
    application = SimpleNamespace(**{**PAYLOAD, "amount": Decimal(PAYLOAD["amount"])})
    adapter = ScorecardAdapter(settings)
    assert adapter.score(application)[1]["model_version"] == "INTERFACE-TEST"
    application.amount = Decimal("99999")
    with pytest.raises(ScoringUnavailable):
        adapter.score(application)
