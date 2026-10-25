"""Качество данных источников: ответ относится к этой компании и согласию, числа и даты осмысленны, невалидное не кэшируется."""
import json
import pytest
from datetime import date
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.catalog import Catalog
from app.integrations import SOURCES, build_mock_integrations
from app.integrations.contracts import MODELS
from app.integrations.validation import Context, check_cross, check_source, month_window
from app.main import create_app
from app.models import SourceResponse, now
from app.offers import business_age_months, preapproved
from golden_flow import PERSONAS
from helpers import CONSENT, TamperPort, auth, create, payload, snapshot_for, with_ports

AS_OF = date(2026, 10, 24)


def attempts(client, application_id, source):
    with Session(client.app.state.engine) as session:
        rows = session.scalars(select(SourceResponse).where(SourceResponse.application_id == application_id,
                                                             SourceResponse.source == source).order_by(SourceResponse.id)).all()
        return [(r.attempt, r.status) for r in rows]


def tampered_run(settings, source, mutate, times=None):
    """Отправляет типовую заявку, пока источник отдаёт испорченный ответ. Возвращает (клиент, url, заголовки, заявка, порт)."""
    port = TamperPort(getattr(build_mock_integrations(settings), source), mutate, times)
    client = TestClient(create_app(settings, integrations=with_ports(settings, **{source: port})))
    client.__enter__()
    headers = auth(client)
    url = create(client, headers)
    item = client.post(url + "/submit", headers=headers, json=CONSENT).json()
    return client, url, headers, item, port


def shift_year(data):
    for m in data["months"]:
        year, month = m["month"].split("-")
        m["month"] = f"{int(year) + 1}-{month}"
    return data


def set_bki_payment(data):
    data["summary"]["monthly_payment"] = -50000.0
    return data


def break_equity_ratio(data):
    st = data["statements"]
    assert st["total_assets"] and st["equity"] is not None, "у персонажа должен быть баланс"
    st["equity_ratio"] = st["equity"] / st["total_assets"] + 0.3
    return data


def empty_bki_details(data):
    data["obligations"] = []
    data["summary"]["obligations"] = 0  # детализация и счётчик пусты, а остаток и платёж в сводке остались
    return data


def zero_balance_sheet(data):
    st = data["statements"]
    st.update(total_assets=0.0, equity=0.0, liabilities=0.0, equity_ratio=999.0)
    return data


CASES = [
    ("egrul", lambda d: {**d, "inn": "7707083893"}, "invalid", "другому ИНН"),
    ("fns", lambda d: {**d, "inn": "7707083893"}, "invalid", "другому ИНН"),
    ("bki", lambda d: {**d, "consent_id": "someone-elses-consent"}, "invalid", "другому согласию"),
    ("bki", set_bki_payment, "error", None),  # отрицательный платёж отсекает контракт: он не улучшает решение
    ("fns", break_equity_ratio, "invalid", "коэффициент капитала"),
    ("bki", empty_bki_details, "invalid", "остаток в сводке не сходится"),
    ("fns", zero_balance_sheet, "invalid", "нулевых активах"),
    ("abs_turnover", shift_year, "invalid", "12 последовательных месяцев"),
    ("abs_turnover", lambda d: {**d, "months": []}, "invalid", "12 последовательных месяцев"),
    ("abs_turnover", lambda d: {**d, "months": d["months"][:11]}, "invalid", "12 последовательных месяцев"),
]


@pytest.mark.parametrize("source,mutate,status,fragment", CASES)
def test_bad_source_answer_is_marked_invalid_and_never_enters_the_snapshot(settings, source, mutate, status, fragment):
    client, url, headers, item, port = tampered_run(settings, source, mutate)
    try:
        assert item["status"] == "submitted" and item["next_action"] == "retry_check"
        assert SOURCES[source]["label"] in item["steps"][-1]["text"]
        made = attempts(client, item["id"], source)
        assert made and all(s == status for _, s in made), made
        with Session(client.app.state.engine) as session:
            row = session.scalars(select(SourceResponse).where(SourceResponse.application_id == item["id"],
                                                                SourceResponse.source == source)).first()
            assert fragment is None or fragment in row.error
        assert port.calls == len(made)
        # Повтор запрашивает источник заново, а не берёт испорченный ответ из снимка.
        client.post(url + "/retry", headers=headers)
        assert port.calls > len(made)
    finally:
        client.__exit__(None, None, None)


def test_a_bad_answer_that_clears_up_lets_the_application_through(settings):
    client, url, headers, item, port = tampered_run(settings, "egrul", lambda d: {**d, "inn": "7707083893"}, times=1)
    try:
        assert item["next_action"] == "retry_check"
        done = client.post(url + "/retry", headers=headers).json()
        assert done["status"] in ("approved", "counter_offer")
        assert attempts(client, item["id"], "egrul") == [(1, "invalid"), (2, "ok")]
    finally:
        client.__exit__(None, None, None)


def test_bankruptcy_case_must_match_the_registry_status(settings):
    def case_without_status(data):
        data["bankruptcy"]["case"] = True
        return data
    client, url, headers, item, port = tampered_run(settings, "courts", case_without_status, times=1)
    try:
        text = item["steps"][-1]["text"]
        assert item["next_action"] == "retry_check" and "не прошли проверку" in text and "банкрот" in text
        # Оба участника противоречия отозваны: повтор получает чистые данные от обоих.
        assert attempts(client, item["id"], "egrul")[-1][1] == "invalidated"
        assert attempts(client, item["id"], "courts")[-1][1] == "invalidated"
        done = client.post(url + "/retry", headers=headers).json()
        assert done["status"] in ("approved", "counter_offer")
    finally:
        client.__exit__(None, None, None)


def test_empty_statement_saved_by_an_older_version_heals_itself(settings):
    """PIPE-05: «ok» с пустыми месяцами, сохранённый до появления проверок, отзывается и запрашивается заново в этом же запуске."""
    integrations = build_mock_integrations(settings)
    with TestClient(create_app(settings, integrations=integrations)) as c:
        h = auth(c)
        url = create(c, h)
        application_id = url.rsplit("/", 1)[-1]
        inn = PERSONAS["ideal"]["payload"]["inn"]
        with Session(c.app.state.engine) as session:
            session.add(SourceResponse(application_id=application_id, source="abs_turnover", attempt=1, status="ok", request={},
                                       response={"inn": inn, "account": "40702810000000000000", "months": []}, error=None,
                                       duration_ms=0, requested_at=now()))
            session.commit()
        item = c.post(url + "/submit", headers=h, json=CONSENT).json()
        assert item["status"] in ("approved", "counter_offer")
        assert attempts(c, application_id, "abs_turnover") == [(1, "ok"), (1, "invalidated"), (2, "ok")]
        detail = c.get("/bank" + url, headers=auth(c, "manager01@alfa-demo.test")).json()
        assert detail["steps"][1]["details"]["invalidated_cached"] == ["abs_turnover"]


def test_crm_and_offers_return_503_for_a_bad_answer_not_500(settings):
    foreign = TamperPort(build_mock_integrations(settings).crm, lambda d: {**d, "login": "someone@else.test"})
    with TestClient(create_app(settings, integrations=with_ports(settings, crm=foreign))) as c:
        assert c.get("/me", headers=auth(c)).status_code == 503
    broken = TamperPort(build_mock_integrations(settings).crm, lambda d: {k: v for k, v in d.items() if k != "company"})
    with TestClient(create_app(settings, integrations=with_ports(settings, crm=broken))) as c:
        assert c.get("/me", headers=auth(c)).status_code == 503
    future = TamperPort(build_mock_integrations(settings).abs_turnover, shift_year)
    with TestClient(create_app(settings, integrations=with_ports(settings, abs_turnover=future))) as c:
        response = c.get("/me/offers", headers=auth(c))
        assert response.status_code == 503 and "не прошли проверку" in response.json()["detail"]


def test_business_age_uses_days_so_the_six_month_boundary_is_exact(settings):
    assert business_age_months("2026-04-25", "2026-10-24") < 6 <= business_age_months("2026-04-24", "2026-10-24")
    catalog = Catalog(f"{settings.data_dir}/products.csv")
    with open(settings.policy_path, encoding="utf-8") as f:
        policy = json.load(f)
    turnover = {"months": [{"month": m, "credit": 2_000_000, "debit": 1_000_000} for m in month_window(AS_OF)]}

    def overdraft(registered_at):
        offers = preapproved(list(catalog.products.values()), catalog, registered_at, turnover, policy, str(AS_OF))
        return next(o for o in offers if o["product_id"] == "OVD")
    assert overdraft("2026-04-25")["eligible"] is False and "меньше 6 мес." in overdraft("2026-04-25")["reason"]
    assert overdraft("2026-04-24")["eligible"] is True


def test_month_window_is_the_twelve_calendar_months_before_the_date():
    window = month_window(date(2026, 10, 24))
    assert window[0] == "2025-10" and window[-1] == "2026-09" and len(set(window)) == 12
    assert month_window(date(2026, 1, 5))[0] == "2025-01" and month_window(date(2026, 1, 5))[-1] == "2025-12"


@pytest.mark.parametrize("key", list(PERSONAS))
def test_regular_personas_pass_every_check(settings, key):
    """Новые проверки не дают ложных срабатываний на 12 штатных персонажах."""
    snapshot = snapshot_for(settings, key)
    persona = PERSONAS[key]
    ctx = Context(owner=persona["login"], inn=persona["payload"]["inn"], consent_id="test-consent", as_of=AS_OF)
    models = {name: MODELS[name].model_validate(response) for name, response in snapshot.responses.items()}
    problems = [(name, text) for name, model in models.items() for text in check_source(name, model, ctx)]
    assert problems + check_cross(models, ctx) == []
