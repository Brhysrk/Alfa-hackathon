"""Надёжность конвейера: владение запуском в БД, дедлайны, сохранение ответов по мере прихода, воспроизводимость."""
import hashlib
import time
from dataclasses import replace
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.integrations import build_mock_integrations
from app.main import create_app
from app.models import Application, Consent, Evaluation, PipelineRun, PipelineStep, SourceResponse, now
from app.statuses import PROCESSING
from helpers import (CONSENT, GatePort, HookPort, MANAGER, as_persona, auth, create, payload, with_ports, wait_for_status)


def rows(client, model, application_id=None):
    with Session(client.app.state.engine) as session:
        query = select(model)
        if application_id is not None:
            query = query.where(model.application_id == application_id)
        return session.scalars(query.order_by(*model.__table__.primary_key.columns)).all()


def application_id_of(url):
    return url.rsplit("/", 1)[-1]


def background(settings, **changes):
    return replace(settings, pipeline_mode="background", **changes)


def test_background_submit_returns_while_a_source_is_still_blocked(settings):
    """Вместо замера времени: пока источник удерживается барьером, submit уже вернул ответ, а заявка потом доходит до конца."""
    settings = background(settings)
    gate = GatePort(build_mock_integrations(settings).bki)
    with TestClient(create_app(settings, integrations=with_ports(settings, bki=gate))) as c:
        h = auth(c)
        url = create(c, h)
        try:
            item = c.post(url + "/submit", headers=h, json=CONSENT).json()
            assert gate.entered.wait(10) and not gate.release.is_set()
            assert item["status"] in PROCESSING and item["next_action"] == "wait_check"
            assert wait_for_status(c, url, h, ("enrichment",))["next_action"] == "wait_check"
        finally:
            gate.release.set()
        done = wait_for_status(c, url, h, ("approved", "counter_offer", "manual_review"))
        assert done["status"] == "approved" and done["next_action"] == "accept_or_decline"
        assert [s["step"] for s in done["steps"]] == ["checking", "enrichment", "scoring", "decision"]
        assert c.post(url + "/submit", headers=h, json=CONSENT).json() == done


def test_second_instance_leaves_a_live_run_alone(settings):
    """PIPE-01: запуск первого экземпляра жив, второй экземпляр на той же БД его не перехватывает при старте."""
    settings = background(settings)
    gate = GatePort(build_mock_integrations(settings).bki)
    with TestClient(create_app(settings, integrations=with_ports(settings, bki=gate))) as first:
        h = auth(first)
        url = create(first, h)
        try:
            first.post(url + "/submit", headers=h, json=CONSENT)
            assert gate.entered.wait(10)
            with TestClient(create_app(settings)) as second:  # его recover() видит чужую живую аренду
                seen = second.get(url, headers=auth(second)).json()
                assert seen["status"] == "enrichment" and seen["next_action"] == "wait_check"
                assert not [s for s in rows(second, PipelineStep) if s.step == "interrupted"]
        finally:
            gate.release.set()
        assert wait_for_status(first, url, h, ("approved",))["status"] == "approved"
        assert rows(first, PipelineRun) == []


def test_run_that_lost_the_application_writes_nothing(settings):
    """PIPE-01: если пока шёл запуск заявку уже выдал другой экземпляр, старый запуск её не откатывает."""
    app_id = {}

    def issue_elsewhere():
        with Session(client.app.state.engine) as session:
            item = session.get(Application, app_id["id"])
            item.status = "issued"
            session.commit()

    base = build_mock_integrations(settings)
    with TestClient(create_app(settings, integrations=with_ports(settings, bki=HookPort(base.bki, issue_elsewhere)))) as client:
        h = auth(client)
        url = create(client, h)
        app_id["id"] = application_id_of(url)
        item = client.post(url + "/submit", headers=h, json=CONSENT).json()
        assert item["status"] == "issued"
        assert rows(client, Evaluation, app_id["id"]) == []
        assert [s.step for s in rows(client, PipelineStep, app_id["id"])] == ["checking"]
        events = [e["status"] for e in client.get(url, headers=h).json()["events"]]
        assert events == ["draft", "submitted", "checking", "enrichment"]  # ни отката в submitted, ни нового решения
        assert rows(client, PipelineRun) == []


def test_claim_during_a_live_run_requests_one_more_pass(settings):
    """PIPE-04: данные, пришедшие в окне старого запуска, не теряются: запуск делает ещё один проход."""
    with TestClient(create_app(settings)) as c:
        pipeline, engine = c.app.state.pipeline, c.app.state.engine
        application_id = application_id_of(create(c, auth(c)))
        with Session(engine) as session:
            first = pipeline.claim(session, application_id)
            session.get(Application, application_id).status = "enrichment"
            session.commit()
        with Session(engine) as session:
            assert pipeline.claim(session, application_id) is None  # запуск жив: только пометка
            session.commit()
            assert session.get(PipelineRun, application_id).rerun is True
        again = pipeline._finish(application_id, first)
        assert again and again != first
        with Session(engine) as session:
            assert session.get(PipelineRun, application_id).rerun is False
        assert pipeline._finish(application_id, first) is None  # старый run_id больше не владелец
        assert pipeline._finish(application_id, again) is None
        assert rows(c, PipelineRun) == []


def test_expired_lease_is_taken_over_and_a_fresh_one_is_not(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        application_id = application_id_of(url)
        with Session(c.app.state.engine) as session:  # запуск, который «умер» вместе с процессом
            item = session.get(Application, application_id)
            item.status = "enrichment"
            session.add(Consent(application_id=application_id, owner_id=item.owner_id, kind="bki_request", text_version="test"))
            session.add(PipelineRun(application_id=application_id, run_id="dead", owner="gone",
                                    heartbeat_at=now() - timedelta(seconds=settings.pipeline_lease_seconds + 5)))
            session.commit()
        stuck = c.get(url, headers=h).json()
        assert stuck["next_action"] == "retry_check"
        done = c.post(url + "/retry", headers=h).json()
        assert done["status"] == "approved"
        assert [s.step for s in rows(c, PipelineStep, application_id)][0:2] == ["interrupted", "checking"]
        assert rows(c, PipelineRun) == []
        with Session(c.app.state.engine) as session:  # свежая аренда: чужой запуск жив, retry ничего не запускает
            session.add(PipelineRun(application_id=application_id, run_id="alive", owner="other", heartbeat_at=now()))
            item = session.get(Application, application_id)
            item.status = "enrichment"
            session.commit()
        waiting = c.post(url + "/retry", headers=h).json()
        assert waiting["next_action"] == "wait_check" and waiting["status"] == "enrichment"
        assert [(r.run_id, r.owner) for r in rows(c, PipelineRun)] == [("alive", "other")]


def test_hanging_source_times_out_and_does_not_block_the_stage(settings):
    settings = replace(settings, pipeline_stage_timeout=0.4)
    gate = GatePort(build_mock_integrations(settings).fns, wait=30)
    with TestClient(create_app(settings, integrations=with_ports(settings, fns=gate))) as c:
        h = auth(c)
        url = create(c, h)
        try:
            item = c.post(url + "/submit", headers=h, json=CONSENT).json()
            assert item["next_action"] == "retry_check" and "ФНС" in item["steps"][-1]["text"]
            attempts = [(r.source, r.status) for r in rows(c, SourceResponse, item["id"])]
            assert ("fns", "timeout") in attempts
            assert {source for source, status in attempts if status == "ok"} == {"crm", "egrul", "courts", "abs_turnover", "bki"}
        finally:
            gate.release.set()
        done = c.post(url + "/retry", headers=h).json()
        assert done["status"] == "approved"
        assert [(r.attempt, r.status) for r in rows(c, SourceResponse, item["id"]) if r.source == "fns"] == [(1, "timeout"), (2, "ok")]


def test_source_answers_are_saved_as_they_arrive(settings):
    """Платный ответ БКИ не теряется, пока другой источник ещё не ответил."""
    settings = background(settings)
    gate = GatePort(build_mock_integrations(settings).courts)
    with TestClient(create_app(settings, integrations=with_ports(settings, courts=gate))) as c:
        h = auth(c)
        url = create(c, h)
        try:
            c.post(url + "/submit", headers=h, json=CONSENT)
            assert gate.entered.wait(10)
            deadline = time.time() + 10
            while time.time() < deadline and not {"bki", "egrul", "fns", "abs_turnover"} <= {
                    r.source for r in rows(c, SourceResponse, application_id_of(url)) if r.status == "ok"}:
                time.sleep(0.02)
            saved = {r.source for r in rows(c, SourceResponse, application_id_of(url)) if r.status == "ok"}
            assert {"bki", "egrul", "fns", "abs_turnover"} <= saved and "courts" not in saved
        finally:
            gate.release.set()
        assert wait_for_status(c, url, h, ("approved",))["status"] == "approved"


def test_decision_step_records_what_the_decision_is_based_on(settings):
    with TestClient(create_app(settings)) as c:
        url, item, _ = as_persona(c, "ideal", amount="8000000.00")
        detail = c.get("/bank" + url, headers=auth(c, MANAGER)).json()
        step = [s for s in detail["steps"] if s["step"] == "decision"][0]["details"]
        ids = {r.source: r.id for r in rows(c, SourceResponse, item["id"]) if r.status == "ok"}
        assert step["source_response_ids"] == ids and set(ids) == {"crm", "egrul", "fns", "courts", "abs_turnover", "bki"}
        policy = c.app.state.pipeline.decisions
        assert step["policy_sha256"] == policy.policy_sha256
        assert len(step["model_sha256"]) == 64 and int(step["model_sha256"], 16) >= 0
        assert step["policy_version"] == policy.policy["version"]
        from app.scoring import ScorecardAdapter
        scorer = c.app.state.pipeline.scoring
        assert isinstance(scorer, ScorecardAdapter) and step["model_sha256"] == scorer.model_sha256
        assert hashlib.sha256(open(c.app.state.pipeline.settings.policy_path, "rb").read()).hexdigest() == step["policy_sha256"]


def test_every_status_has_an_action_and_every_pending_status_renders(settings):
    """PIPE-07: статусы обработки (checking, enrichment, scoring) открываются и клиентом, и ассистентом."""
    from app import assistant
    from app.statuses import NEXT_ACTION, STATUSES
    assert set(NEXT_ACTION) == set(STATUSES) == set(assistant.STATUS)
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        application_id = application_id_of(url)
        with Session(c.app.state.engine) as session:  # запуск идёт: заявка ждёт, а не требует повтора
            session.add(PipelineRun(application_id=application_id, run_id="x", owner="y", heartbeat_at=now()))
            session.commit()
        for status in PROCESSING:
            with Session(c.app.state.engine) as session:
                session.get(Application, application_id).status = status
                session.commit()
            shown = c.get(url, headers=h)
            assert shown.status_code == 200 and shown.json()["next_action"] == "wait_check", status
            reply = c.post(url + "/assistant", headers=h, json={})
            assert reply.status_code == 200 and "Проверка идёт" in reply.json()["answer"], status


def test_a_finished_run_is_never_reported_as_stopped(settings):
    """Гонка чтения: заявку загрузили «в обработке», пока шёл запуск, а к проверке живого запуска он уже завершился."""
    with TestClient(create_app(settings)) as c:
        pipeline = c.app.state.pipeline
        h = auth(c)
        url = create(c, h)
        application_id = application_id_of(url)
        with Session(c.app.state.engine) as session:
            stale = session.get(Application, application_id)
            stale.status = "scoring"  # объект, загруженный до окончания запуска
            session.expunge(stale)
        with Session(c.app.state.engine) as session:
            session.get(Application, application_id).status = "approved"  # запуск записал итог и снял запись о запуске
            session.commit()
        with Session(c.app.state.engine) as session:
            assert pipeline.failed(session, stale) is False
        with Session(c.app.state.engine) as session:  # а настоящий останов по-прежнему виден
            session.get(Application, application_id).status = "scoring"
            session.commit()
        with Session(c.app.state.engine) as session:
            assert pipeline.failed(session, session.get(Application, application_id)) is True


def test_stale_recovery_cannot_roll_back_an_application_that_was_issued_meanwhile(settings):
    """Гонка из повторного аудита: recovery прочитал прерванную заявку, а другой экземпляр довёл её до выдачи."""
    with TestClient(create_app(settings)) as c:
        pipeline, engine = c.app.state.pipeline, c.app.state.engine
        h = auth(c)
        url = create(c, h, payload("ideal", amount="8000000.00"))
        application_id = application_id_of(url)
        with Session(engine) as session:  # прерванная заявка: статус «в обработке», запуск умер и аренда истекла
            item = session.get(Application, application_id)
            item.status = "enrichment"
            session.add(Consent(application_id=application_id, owner_id=item.owner_id, kind="bki_request", text_version="t"))
            session.add(PipelineRun(application_id=application_id, run_id="dead", owner="gone",
                                    heartbeat_at=now() - timedelta(seconds=settings.pipeline_lease_seconds + 5)))
            session.commit()
        candidates = [application_id]  # так recovery увидел заявку при старте
        assert c.post(url + "/retry", headers=h).json()["status"] == "approved"  # другой экземпляр успел повторить проверку
        assert c.post(url + "/accept", headers=h).json()["status"] == "signing"
        assert c.post(url + "/sign", headers=h, json={"code": "1234"}).json()["status"] == "issued"
        with Session(engine) as session:  # и оставил устаревшую запись о запуске, как после падения
            session.add(PipelineRun(application_id=application_id, run_id="stale", owner="gone",
                                    heartbeat_at=now() - timedelta(seconds=settings.pipeline_lease_seconds + 5)))
            session.commit()
        for candidate in candidates:
            pipeline._recover_one(candidate)  # продолжение recovery по устаревшему списку
        shown = c.get(url, headers=h).json()
        assert shown["status"] == "issued" and shown["next_action"] == "none"
        assert "interrupted" not in [s["step"] for s in shown["steps"]]
        assert rows(c, PipelineRun) == []  # устаревшая запись убрана, статус не тронут


def test_recovery_still_returns_a_really_interrupted_application_to_retry(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        application_id = application_id_of(url)
        with Session(c.app.state.engine) as session:
            item = session.get(Application, application_id)
            item.status = "scoring"
            session.add(PipelineRun(application_id=application_id, run_id="dead", owner="gone",
                                    heartbeat_at=now() - timedelta(seconds=settings.pipeline_lease_seconds + 5)))
            session.commit()
        c.app.state.pipeline._recover_one(application_id)
        shown = c.get(url, headers=h).json()
        assert shown["status"] == "submitted" and shown["next_action"] == "retry_check"
        assert shown["steps"][-1]["step"] == "interrupted"
        with Session(c.app.state.engine) as session:  # живой запуск другого экземпляра recovery не трогает
            item = session.get(Application, application_id)
            item.status = "scoring"
            session.add(PipelineRun(application_id=application_id, run_id="alive", owner="other", heartbeat_at=now()))
            session.commit()
        c.app.state.pipeline._recover_one(application_id)
        assert c.get(url, headers=h).json()["status"] == "scoring"
