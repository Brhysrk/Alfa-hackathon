import json
from pathlib import Path
import pytest
from app.config import Settings
from app.integrations import (MODELS, SOURCES, Integrations, SourceNotFound, SourceTimeout, SourceUnavailable,
                              build_mock_integrations)
from golden_flow import PERSONAS

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def integrations():
    return build_mock_integrations(Settings("sqlite://", "s" * 40, "test-password-long", data_dir=str(ROOT / "ml/data/synthetic")))


def fetch_all(integrations, login, inn):
    # attempt=2: у одного персонажа в сценариях запрос в БКИ с первого раза не проходит
    return {"crm": integrations.crm.fetch(login), "egrul": integrations.egrul.fetch(inn, attempt=2),
            "fns": integrations.fns.fetch(inn, attempt=2), "courts": integrations.courts.fetch(inn, attempt=2),
            "abs_turnover": integrations.abs_turnover.fetch(inn, attempt=2),
            "bki": integrations.bki.fetch(inn, attempt=2, consent_id="consent-1")}


def test_every_source_has_a_contract():
    assert set(SOURCES) == set(MODELS) == set(Integrations.__dataclass_fields__)


@pytest.mark.parametrize("key", sorted(PERSONAS))
def test_responses_follow_contracts_for_every_persona(integrations, key):
    persona = PERSONAS[key]
    inn = persona["payload"]["inn"]
    for name, response in fetch_all(integrations, persona["login"], inn).items():
        assert MODELS[name].model_validate(response).model_dump(mode="json") == response
        json.dumps(response, allow_nan=False)  # в снимок попадают только JSON-совместимые значения
    crm = integrations.crm.fetch(persona["login"])
    assert crm["company"]["inn"] == inn and crm["client_id"] == f"CL-{inn}"
    assert len(integrations.abs_turnover.fetch(inn)["months"]) == 12


def test_sole_proprietor_and_company_differ_in_contracts(integrations):
    ip, ooo = PERSONAS["greedy"], PERSONAS["ideal"]
    assert integrations.egrul.fetch(ip["payload"]["inn"])["kind"] == "ip"
    assert integrations.egrul.fetch(ooo["payload"]["inn"])["kind"] == "ul"
    assert integrations.crm.fetch(ip["login"])["representative"]["role"] == "owner"
    assert integrations.crm.fetch(ooo["login"])["representative"]["role"] == "director"
    assert integrations.fns.fetch(ip["payload"]["inn"])["statements"]["equity"] is None
    assert integrations.fns.fetch(ooo["payload"]["inn"])["statements"]["equity"] is not None


def test_flags_land_in_the_right_source(integrations):
    liquidation = PERSONAS["liquidation"]["payload"]["inn"]
    assert integrations.egrul.fetch(liquidation)["liquidation_in_progress"] is True
    assert integrations.egrul.fetch(liquidation)["status"]["code"] == "liquidating"
    shell = PERSONAS["shell"]["payload"]["inn"]
    assert integrations.egrul.fetch(shell)["address"]["mass_registration"] is True
    assert integrations.egrul.fetch(shell)["director"]["disqualified"] is True
    assert integrations.fns.fetch(PERSONAS["delinquent"]["payload"]["inn"])["tax_debt"] == {"has": True, "amount": 650000.0}
    assert integrations.bki.fetch(PERSONAS["delinquent"]["payload"]["inn"], consent_id="c")["summary"]["dpd90_count"] >= 0


def test_unknown_company_and_login(integrations):
    for source in ("egrul", "fns", "courts", "abs_turnover"):
        with pytest.raises(SourceNotFound):
            integrations.get(source).fetch("1111111111")
    with pytest.raises(SourceNotFound):
        integrations.crm.fetch("stranger@alfa-demo.test")


def test_credit_history_requires_consent(integrations):
    with pytest.raises(ValueError):
        integrations.bki.fetch(PERSONAS["ideal"]["payload"]["inn"])


def test_default_scenario_fails_once_then_recovers(integrations):
    inn = PERSONAS["investment"]["payload"]["inn"]
    with pytest.raises(SourceTimeout):
        integrations.bki.fetch(inn, attempt=1, consent_id="c")
    assert integrations.bki.fetch(inn, attempt=2, consent_id="c")["inn"] == inn
    assert integrations.egrul.fetch(inn, attempt=1)["inn"] == inn


def test_scenarios_and_latency(tmp_path, monkeypatch):
    path = tmp_path / "scenarios.json"
    path.write_text(json.dumps({"1699900019": {"fns": {"fail": "unavailable"}, "courts": {"fail": "timeout", "times": 2}}}))
    settings = Settings("sqlite://", "s" * 40, "test-password-long", data_dir=str(ROOT / "ml/data/synthetic"),
                        mock_scenarios_path=str(path), mock_latency_ms=250)
    sleeps = []
    monkeypatch.setattr("app.integrations.mock_base.time.sleep", sleeps.append)
    local = build_mock_integrations(settings)
    inn = "1699900019"
    for attempt in (1, 5):
        with pytest.raises(SourceUnavailable):
            local.fns.fetch(inn, attempt=attempt)
    for attempt in (1, 2):
        with pytest.raises(SourceTimeout):
            local.courts.fetch(inn, attempt=attempt)
    assert local.courts.fetch(inn, attempt=3)["inn"] == inn
    assert sleeps and set(sleeps) == {0.25}
