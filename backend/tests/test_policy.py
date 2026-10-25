"""Политика решений demo-0.5.0: допустимый платёж, лимит заёмщика, применимость модели."""
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from app.capacity import capacity, coverage
from app.integrations import build_mock_integrations
from app.main import create_app
from app.models import Consent, Evaluation, PipelineStep, SourceResponse
from golden_flow import PERSONAS
from helpers import MANAGER, TamperPort, as_persona, auth, payload, submit, with_ports

POLICY = {"pti_cap": 0.4, "cashflow_cover_min": 1.2}


def evaluation_of(client, application_id):
    with Session(client.app.state.engine) as session:
        return session.scalars(select(Evaluation).where(Evaluation.application_id == application_id)
                               .order_by(Evaluation.id.desc())).first()


def issue(client, headers, amount, key="ideal"):
    url, item = submit(client, headers, payload(key, amount=amount))
    if item["status"] in ("approved", "counter_offer"):
        if client.post(url + "/accept", headers=headers).status_code == 200:
            item = client.post(url + "/sign", headers=headers, json={"code": "1234"}).json()
    return url, item


# --- допустимый платёж: нагрузка и денежный поток, собственные обязательства ---

def test_capacity_takes_the_stricter_of_load_and_cash_flow():
    flow_binds = capacity(POLICY, {"monthly_revenue": 1_000_000, "net_monthly_cashflow": 120_000, "bki_monthly_payment": 0})
    assert flow_binds["binding"] == "cashflow" and flow_binds["available"] == Decimal("100000")
    assert flow_binds["pti_available"] == Decimal("400000")
    load_binds = capacity(POLICY, {"monthly_revenue": 1_000_000, "net_monthly_cashflow": 900_000, "bki_monthly_payment": 0})
    assert load_binds["binding"] == "pti" and load_binds["available"] == Decimal("400000")
    with_debts = capacity(POLICY, {"monthly_revenue": 1_000_000, "net_monthly_cashflow": 120_000, "bki_monthly_payment": 30_000})
    assert with_debts["available"] == Decimal("70000")  # действующие платежи вычитаются из обоих ограничений
    assert coverage({"net_monthly_cashflow": 120_000, "bki_monthly_payment": 30_000}, Decimal("70000")) == pytest.approx(1.2)


def test_ideal_and_greedy_follow_the_cash_flow_not_the_turnover_share(settings):
    """Q1: 40% оборота сохранено, но решает покрытие потоком. Результат не подгонялся: меняется политика, а не персонаж."""
    with TestClient(create_app(settings)) as c:
        url, ideal, _ = as_persona(c, "ideal")  # 10 млн
        assert ideal["status"] == "counter_offer" and ideal["decision"]["capacity"]["binding"] == "cashflow"
        assert float(ideal["decision"]["approved_amount"]) < 10_000_000
        assert ideal["decision"]["cashflow_coverage"] >= POLICY["cashflow_cover_min"] - 1e-9
        assert "Денежный поток" in ideal["decision"]["reasons"][0]
        _, fitting, _ = as_persona(c, "ideal", amount="8000000.00")
        assert fitting["status"] == "approved" and fitting["decision"]["cashflow_coverage"] >= POLICY["cashflow_cover_min"]
        _, greedy, _ = as_persona(c, "greedy")
        # Платёж по БКИ (45 тыс.) больше доступного потока (42,7 тыс.): подтверждённая нехватка — отказ, не «демо встречного».
        assert greedy["status"] == "rejected" and greedy["decision"]["capacity"]["binding"] == "cashflow"
        assert "даже минимальная сумма" in greedy["decision"]["reasons"][0]
        features = evaluation_of(c, greedy["id"]).features
        pti_room = Decimal("0.4") * Decimal(str(features["monthly_revenue"])) - Decimal(str(features["bki_monthly_payment"]))
        assert pti_room > Decimal(str(features["net_monthly_cashflow"]))  # прежнее правило 40% оборота это пропускало


def test_receipts_far_above_reported_revenue_need_a_specialist(settings):
    """SC-03: поступления на счёт не подтверждены отчётностью, автоматическое решение не принимается."""
    def inflate(data):
        for m in data["months"]:
            m["credit"], m["debit"] = m["credit"] * 1.45, m["debit"] * 1.45  # 1,52 выручки: выше порога 1,5, но заявленная выручка ещё сходится
        return data
    port = TamperPort(build_mock_integrations(settings).abs_turnover, inflate)
    with TestClient(create_app(settings, integrations=with_ports(settings, abs_turnover=port))) as c:
        _, item = submit(c, auth(c), payload("ideal", amount="3000000.00"))
        assert item["status"] == "manual_review" and "выше выручки" in item["decision"]["reasons"][0]
        assert evaluation_of(c, item["id"]).features["turnover_to_revenue"] > 1.5


# --- лимит заёмщика: свои выдачи считаются вместе с БКИ ---

def test_issued_loans_use_up_the_borrower_limit(settings):
    """SC-01: серия выдач одному ИНН упирается в лимит, суммарное покрытие потоком не опускается ниже политики."""
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        issued, outcome = [], None
        for _ in range(10):
            url, item = issue(c, h, "2000000.00")
            if item["status"] != "issued":
                outcome = item
                break
            issued.append(item)
        assert 2 <= len(issued) < 10 and outcome["status"] == "rejected"
        first = evaluation_of(c, issued[0]["id"]).features
        payments = sum(Decimal(i["decision"]["monthly_payment"]) for i in issued)
        total = Decimal(str(first["bki_monthly_payment"])) + payments
        assert Decimal(str(first["net_monthly_cashflow"])) / total >= Decimal("1.2") - Decimal("1e-9")
        assert Decimal("0.4") * Decimal(str(first["monthly_revenue"])) >= total
        last = evaluation_of(c, issued[-1]["id"]).features
        assert last["internal_monthly_payment"] > 0  # свои выдачи видны признакам и аудиту


def test_offers_reserve_nothing_but_acceptance_rechecks_the_limit(settings):
    """Предложение не резервирует лимит, а принятие пересчитывает его с учётом уже принятых кредитов."""
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        urls = []
        for _ in range(8):
            url, item = submit(c, h, payload("ideal", amount="2000000.00"))
            assert item["status"] == "approved"  # пока ничего не принято, каждое предложение выглядит допустимым
            urls.append(url)
        results = [c.post(url + "/accept", headers=h) for url in urls]
        accepted = [r for r in results if r.status_code == 200]
        refused = [r for r in results if r.status_code == 409]
        assert accepted and refused and len(accepted) + len(refused) == 8
        assert all("Лимит клиента изменился" in r.json()["detail"] for r in refused)
        assert [r.status_code for r in results] == [200] * len(accepted) + [409] * len(refused)  # отказ только после исчерпания
        # Отказанное предложение остаётся одобренным: клиент может подать новую заявку на меньшую сумму.
        assert c.get(urls[-1], headers=h).json()["status"] == "approved"


def test_pre_approved_limit_counts_own_loans(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        before = {o["product_id"]: o for o in c.get("/me/offers", headers=h).json()}
        url, item = issue(c, h, "2000000.00")
        assert item["status"] == "issued"
        after = {o["product_id"]: o for o in c.get("/me/offers", headers=h).json()}
        assert Decimal(after["OBOR"]["available_amount"]) < Decimal(before["OBOR"]["available_amount"])


# --- применимость модели и разрешение выдачи ---

def flagged(settings, source, mutate):
    port = TamperPort(getattr(build_mock_integrations(settings), source), mutate)
    return create_app(settings, integrations=with_ports(settings, **{source: port}))


def mass_address(data):
    data["address"]["mass_registration"] = True
    return data


def suspended(data):
    data["account_suspended"] = True
    return data


REVIEW = {"outcome": "approved", "approved_amount": "150000.00", "term_months": 12, "rate": 28,
          "reasons": ["Сведения проверены кредитным специалистом"], "comment": "Проверка завершена"}


def review_case(c, key="young_ip"):
    h = auth(c, PERSONAS[key]["login"])
    url, item = submit(c, h, payload(key, amount="150000.00"))
    assert item["status"] == "manual_review"
    return url, item, h


def test_mass_address_is_out_of_population_and_needs_a_recorded_basis(settings):
    with TestClient(flagged(settings, "egrul", mass_address)) as c:
        url, item, _ = review_case(c)
        bank = auth(c, MANAGER)
        detail = c.get("/bank" + url, headers=bank).json()
        applicability = detail["decision"]["applicability"]
        assert applicability["model_applicable"] is False and applicability["out_of_population"] == ["mass_address"]
        assert "не валидирована" in applicability["note"]
        # Без основания и с отговоркой разрешения нет, ничего не записывается.
        for basis in (None, "", "ок", "x" * 19):
            body = {**REVIEW, **({"population_exception": basis} if basis is not None else {})}
            response = c.post("/bank" + url + "/decision", headers=bank, json=body)
            assert response.status_code == 422 and "вне популяции" in response.json()["detail"], basis
        assert c.get("/bank" + url, headers=bank).json()["reviews"] == []
        reason = "Адрес подтверждён договором аренды и выпиской из ЕГРН, учредитель на месте"
        done = c.post("/bank" + url + "/decision", headers=bank, json={**REVIEW, "population_exception": reason})
        assert done.status_code == 200, done.text
        stored = evaluation_of(c, item["id"]).decision["applicability"]
        assert stored["exception_basis"] == reason and stored["out_of_population"] == ["mass_address"]
        assert c.get("/bank" + url, headers=bank).json()["decision"]["applicability"]["exception_basis"] == reason


def test_exception_basis_is_only_for_approvals(settings):
    with TestClient(flagged(settings, "egrul", mass_address)) as c:
        url, _, _ = review_case(c)
        reject = {"outcome": "rejected", "reasons": ["Отказ"], "comment": "Отказ", "population_exception": "x" * 40}
        assert c.post("/bank" + url + "/decision", headers=auth(c, MANAGER), json=reject).status_code == 422


def test_suspended_account_blocks_approval_until_refreshed_data_shows_it_lifted(settings):
    """Q4: для account_suspended основание не помогает; выдача возможна только по обновлённым данным."""
    port = TamperPort(build_mock_integrations(settings).fns, suspended, times=1)  # ограничение снимают после первого запроса
    with TestClient(create_app(settings, integrations=with_ports(settings, fns=port))) as c:
        url, item, _ = review_case(c)
        bank = auth(c, MANAGER)
        applicability = c.get("/bank" + url, headers=bank).json()["decision"]["applicability"]
        assert applicability["out_of_population"] == ["account_suspended"]
        blocked = c.post("/bank" + url + "/decision", headers=bank,
                         json={**REVIEW, "population_exception": "Клиент принёс справку, что ограничение снято"})
        assert blocked.status_code == 422 and "Ограничение по счёту не снято" in blocked.json()["detail"]
        assert c.get("/bank" + url, headers=bank).json()["reviews"] == []
        refreshed = c.post("/bank" + url + "/refresh-data", headers=bank).json()
        assert refreshed["status"] == "manual_review"  # грейд D: решение по-прежнему за сотрудником
        assert refreshed["decision"]["applicability"]["model_applicable"] is True
        assert [s["step"] for s in refreshed["steps"]][0] == "refresh"
        assert c.post("/bank" + url + "/decision", headers=bank, json=REVIEW).status_code == 200
        assert port.calls == 2  # ФНС запрошена заново, а не взята из снимка


def test_refresh_is_for_manual_review_with_a_consent_only(settings):
    with TestClient(create_app(settings)) as c:
        bank = auth(c, MANAGER)
        url, approved, _ = as_persona(c, "ideal", amount="8000000.00")
        assert c.post("/bank" + url + "/refresh-data", headers=bank).status_code == 409
        review_url, review, h = review_case(c)
        with Session(c.app.state.engine) as session:
            session.execute(delete(Consent).where(Consent.application_id == review["id"]))
            session.commit()
        assert c.post("/bank" + review_url + "/refresh-data", headers=bank).status_code == 409
        assert c.post("/bank" + review_url + "/refresh-data", headers=h).status_code == 403


# --- старая БД: продолжение с явным согласием, без задним числом созданных согласий ---

def make_legacy(client, application_id):
    """Приводит заявку к виду БД версии 0.4: нет согласия, снимка, журнала и оценки потока."""
    with Session(client.app.state.engine) as session:
        for model in (Consent, SourceResponse, PipelineStep):
            session.execute(delete(model).where(model.application_id == application_id))
        evaluation = session.scalars(select(Evaluation).where(Evaluation.application_id == application_id)).first()
        evaluation.features = {k: v for k, v in evaluation.features.items()
                               if k not in ("net_monthly_cashflow", "turnover_to_revenue", "internal_monthly_payment")}
        session.commit()


def test_cancelling_before_signing_releases_the_reserved_limit(settings):
    """Принятое, но неподписанное предложение занимает лимит; отказ до подписания его освобождает."""
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        urls = []
        for _ in range(8):
            url, item = submit(c, h, payload("ideal", amount="2000000.00"))
            assert item["status"] == "approved"
            urls.append(url)
        accepted = []
        for url in urls:
            response = c.post(url + "/accept", headers=h)
            if response.status_code != 200:
                break
            accepted.append(url)
        assert accepted and response.status_code == 409  # лимит исчерпан принятыми предложениями
        released = c.post(accepted[-1] + "/decline", headers=h)
        assert released.status_code == 200 and released.json()["status"] == "cancelled"
        assert c.post(accepted[-1] + "/decline", headers=h).json()["status"] == "cancelled"  # повтор безопасен
        assert c.post(accepted[-1] + "/accept", headers=h).status_code == 409  # отменённое не принять
        assert c.post(urls[len(accepted)] + "/accept", headers=h).status_code == 200  # освобождённый лимит доступен другому


def test_parallel_accepts_on_sqlite_do_not_exceed_the_borrower_limit(settings):
    """Проверка лимита и принятие идут одной критической секцией и на SQLite (BEGIN IMMEDIATE), не только на PostgreSQL."""
    from concurrent.futures import ThreadPoolExecutor
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        urls = [submit(c, h, payload("ideal", amount="2000000.00"))[0] for _ in range(8)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(lambda url: c.post(url + "/accept", headers=h).status_code, urls))
        assert statuses.count(200) >= 1 and set(statuses) <= {200, 409}
        signing = [u for u in urls if c.get(u, headers=h).json()["status"] == "signing"]
        assert len(signing) == statuses.count(200)
        first = evaluation_of(c, urls[0].rsplit("/", 1)[-1]).features
        payments = sum(Decimal(c.get(u, headers=h).json()["decision"]["monthly_payment"]) for u in signing)
        total = Decimal(str(first["bki_monthly_payment"])) + payments
        # покрытие потоком принятыми кредитами вместе с БКИ не ниже политики, как у последовательных принятий
        assert Decimal(str(first["net_monthly_cashflow"])) / total >= Decimal("1.2") - Decimal("1e-9")
        sequential = len(signing)
    with TestClient(create_app(settings.__class__(settings.database_url.replace("test.db", "seq.db"), settings.secret_key,
                                                  settings.demo_password))) as c:
        h = auth(c)
        urls = [submit(c, h, payload("ideal", amount="2000000.00"))[0] for _ in range(8)]
        assert [c.post(u + "/accept", headers=h).status_code for u in urls].count(200) == sequential


# --- приватность, пересчёт старых предложений, исторические данные ---

def test_internal_exception_basis_is_not_visible_to_the_client(settings):
    """Повторный аудит: основание исключения сотрудника есть в аудите и банковской карточке, но не в клиентском API."""
    with TestClient(flagged(settings, "egrul", mass_address)) as c:
        url, item, h = review_case(c)
        bank = auth(c, MANAGER)
        reason = "ВНУТРЕННИЙ-МАРКЕР адрес подтверждён договором аренды и выпиской из ЕГРН"
        done = c.post("/bank" + url + "/decision", headers=bank,
                      json={**REVIEW, "population_exception": reason, "comment": "ВНУТРЕННИЙ-КОММЕНТАРИЙ"})
        assert done.status_code == 200
        assert done.json()["decision"]["applicability"]["exception_basis"] == reason  # банку видно
        assert evaluation_of(c, item["id"]).decision["audit"]["policy_sha256"]  # хеши политики и модели закреплены и у ручного решения
        for response in (c.get(url, headers=h), c.get("/applications", headers=h), c.post(url + "/accept", headers=h),
                         c.post(url + "/sign", headers=h, json={"code": "1234"}), c.get(url, headers=h)):
            assert response.status_code == 200, response.text
            text = response.text
            assert "ВНУТРЕННИЙ" not in text and "exception_basis" not in text and "applicability" not in text and "audit" not in text


def test_retired_product_in_the_crm_profile_does_not_break_the_cabinet(settings):
    def retire(data):
        data["last_request"] = {"product_id": "RETIRED", "amount": 1000000.0, "term_months": 12, "purpose": "x"}
        return data
    port = TamperPort(build_mock_integrations(settings).crm, retire)
    with TestClient(create_app(settings, integrations=with_ports(settings, crm=port))) as c:
        me = c.get("/me", headers=auth(c))
        assert me.status_code == 200 and me.json()["last_request"] is None and me.json()["company"]["inn"]

