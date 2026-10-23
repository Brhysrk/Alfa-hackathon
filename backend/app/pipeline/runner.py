"""Конвейер обработки заявки: проверка -> данные из источников -> скоринг -> решение.

Каждый этап пишет статус заявки и запись в журнал (pipeline_steps): клиент видит краткий итог этапа,
сотрудник подробности. Сбой этапа возвращает заявку в submitted с понятным текстом, а повтор
дозапрашивает только недостающее: успешные ответы источников берутся из снимка.

Режим sync выполняет всё внутри запроса, background отвечает сразу и считает в потоке.
В банке на этом месте стояли бы очередь сообщений и оркестратор процессов.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy import func, select
from ..integrations import MODELS, SOURCES, SourceError
from ..models import (Application, ApplicationInfo, Consent, Evaluation, Event, PipelineStep, ScoringResult,
                      SourceResponse, now)
from ..scoring import ScoringUnavailable
from .snapshot import load_snapshot

PROCESSING = ("submitted", "checking", "enrichment", "scoring")
STAGES = ("checking", "enrichment", "scoring", "decision")
log = logging.getLogger(__name__)


class StageFailed(Exception):
    """Этап не выполнен. text увидит клиент, details только банк."""

    def __init__(self, text, details=None):
        super().__init__(text)
        self.text, self.details = text, details or {}


@dataclass
class Attempt:
    number: int
    status: str
    request: dict
    response: dict | None
    error: str | None
    duration_ms: int
    started: object


class Pipeline:
    def __init__(self, *, sessions, integrations, scoring, decisions, catalog, settings):
        self.sessions, self.integrations, self.scoring = sessions, integrations, scoring
        self.decisions, self.catalog, self.settings = decisions, catalog, settings
        self._running, self._lock = set(), Lock()
        self._executor = (ThreadPoolExecutor(max_workers=4, thread_name_prefix="pipeline")
                          if settings.pipeline_mode == "background" else None)

    # --- запуск ---

    def begin(self, application_id):
        """Резервирует запуск; False, если заявка уже обрабатывается. Вызывать до commit статуса."""
        with self._lock:
            if application_id in self._running:
                return False
            self._running.add(application_id)
            return True

    def is_running(self, application_id):
        with self._lock:
            return application_id in self._running

    def launch(self, application_id):
        """Запускает обработку заявки, для которой уже вызван begin."""
        if self._executor is not None:
            self._executor.submit(self._guarded, application_id)
        else:
            self._guarded(application_id)

    def close(self):
        if self._executor is not None:
            self._executor.shutdown(wait=True)

    def _guarded(self, application_id):
        try:
            self.run(application_id)
        except Exception:  # noqa: BLE001 - заявка не должна зависнуть из-за непредвиденной ошибки
            log.exception("Pipeline crashed for application %s", application_id)
            self._record_crash(application_id)
        finally:
            with self._lock:
                self._running.discard(application_id)

    def _record_crash(self, application_id):
        with self.sessions() as session:
            item = session.get(Application, application_id)
            if item is None:
                return
            self._fail(session, item, str(uuid4()), "internal", now(),
                       "Внутренняя ошибка при обработке заявки. Проверку можно повторить", {"error": "unexpected exception"})
            session.commit()

    def recover(self):
        """После перезапуска заявки, застрявшие в обработке, возвращаются в submitted и ждут повтора."""
        with self.sessions() as session:
            for item in session.scalars(select(Application).where(Application.status.in_(PROCESSING))).all():
                if self.is_running(item.id) or self.failed(session, item):
                    continue
                self._fail(session, item, str(uuid4()), "interrupted", now(),
                           "Обработка прервана перезапуском сервиса. Проверку можно повторить", {})
            session.commit()

    # --- журнал ---

    def last_run(self, session, application_id):
        latest = session.scalar(select(PipelineStep).where(PipelineStep.application_id == application_id)
                                .order_by(PipelineStep.id.desc()).limit(1))
        if latest is None:
            return []
        return session.scalars(select(PipelineStep).where(PipelineStep.application_id == application_id,
                               PipelineStep.run_id == latest.run_id).order_by(PipelineStep.id)).all()

    def failed(self, session, item):
        """Обработка остановилась на сбое и ждёт повтора."""
        if item.status != "submitted" or self.is_running(item.id):
            return False
        steps = self.last_run(session, item.id)
        return bool(steps) and steps[-1].status == "failed"

    def _record(self, session, item, run_id, step, status, started, summary, details):
        session.add(PipelineStep(application_id=item.id, run_id=run_id, step=step, status=status, started_at=started,
                                 finished_at=now(), summary={"text": summary}, details=details))

    def _fail(self, session, item, run_id, step, started, text, details):
        self._record(session, item, run_id, step, "failed", started, text, details)
        item.status = "submitted"
        item.events.append(Event(status="submitted"))

    # --- обработка ---

    def run(self, application_id):
        run_id = str(uuid4())
        with self.sessions() as session:
            item = session.get(Application, application_id)
            if item is None or item.status not in PROCESSING:
                return
            run = SimpleNamespace(session=session, item=item, id=run_id, consent_id=None, snapshot=None,
                                  info={}, request=None, features=None, result=None)
            actions = {"checking": self._checking, "enrichment": self._enrichment,
                       "scoring": self._scoring, "decision": self._decision}
            for name in STAGES:
                if not self._stage(run, name, actions[name]):
                    return

    def _stage(self, run, name, action):
        session, item, started = run.session, run.item, now()
        if name != "decision":  # статус заявки показывает текущий этап
            item.status = name
            item.events.append(Event(status=name))
            session.commit()
        try:
            summary, details = action(run)
        except StageFailed as failure:
            session.rollback()
            self._fail(session, item, run.id, name, started, failure.text, failure.details)
            session.commit()
            return False
        except ScoringUnavailable as exc:
            log.warning("Scoring unavailable for application %s: %s", item.id, exc)
            session.rollback()
            self._fail(session, item, run.id, name, started, "Оценка временно недоступна. Проверку можно повторить",
                       {"error": str(exc)})
            session.commit()
            return False
        self._record(session, item, run.id, name, "ok", started, summary, details)
        session.commit()
        return True

    def _checking(self, run):
        item = run.item
        try:
            self.catalog.validate(item.product_id, item.amount, item.term_months)
        except ValueError as exc:
            raise StageFailed("Условия заявки не соответствуют продукту", {"error": str(exc)}) from exc
        consent = run.session.scalar(select(Consent).where(Consent.application_id == item.id, Consent.kind == "bki_request")
                                     .order_by(Consent.given_at.desc()).limit(1))
        if consent is None:
            raise StageFailed("Нужно согласие на запрос в бюро кредитных историй", {"error": "consent is missing"})
        run.consent_id = consent.id
        return ("Условия заявки соответствуют продукту, согласие на запрос кредитной истории получено",
                {"product_id": item.product_id, "consent_id": consent.id, "consent_version": consent.text_version})

    def _enrichment(self, run):
        item, session = run.item, run.session
        snapshot = load_snapshot(session, item.id)
        pending = snapshot.missing()
        # Номер попытки сквозной по заявке: после сбоя повторный запуск продолжает счёт, а не начинает заново.
        made = dict(session.execute(select(SourceResponse.source, func.max(SourceResponse.attempt))
                                    .where(SourceResponse.application_id == item.id).group_by(SourceResponse.source)).all())
        results = self._fetch(item, run.consent_id, pending, made)
        for name, attempts in results.items():
            for a in attempts:
                session.add(SourceResponse(application_id=item.id, source=name, attempt=a.number, status=a.status,
                                           request=a.request, response=a.response, error=a.error,
                                           duration_ms=a.duration_ms, requested_at=a.started))
        session.commit()  # ответы источников сохраняются, даже если этап не удался: повтор их не запрашивает
        report = [{"source": n, "label": SOURCES[n]["label"], "status": "reused", "attempts": 0}
                  for n in SOURCES if n not in pending]
        report += [{"source": n, "label": SOURCES[n]["label"], "status": attempts[-1].status, "attempts": len(attempts),
                    "duration_ms": sum(a.duration_ms for a in attempts)} for n, attempts in results.items()]
        report.sort(key=lambda r: list(SOURCES).index(r["source"]))
        failed = [n for n, attempts in results.items() if attempts[-1].status != "ok"]
        if failed:
            labels = ", ".join(SOURCES[n]["label"] for n in failed)
            raise StageFailed(f"Не удалось получить данные: {labels}. Проверку можно повторить", {"sources": report})
        run.snapshot = load_snapshot(session, item.id)
        if run.snapshot.get("crm").company.inn != item.inn:
            raise StageFailed("Клиентское досье не соответствует компании заявки", {"sources": report})
        text = ("Использовали данные, полученные ранее" if not pending else
                "Получили данные: " + ", ".join(SOURCES[n]["label"] for n in pending))
        return text, {"sources": report}

    def _fetch(self, item, consent_id, names, made):
        """Параллельно запрашивает недостающие источники. Сеть и сон только в потоках, БД не трогаем."""
        if not names:
            return {}
        calls = {name: (item.owner_id if name == "crm" else item.inn,
                        {"consent_id": consent_id} if name == "bki" else {}) for name in names}
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures = {name: pool.submit(self._fetch_one, name, key, context, made.get(name, 0))
                       for name, (key, context) in calls.items()}
            return {name: future.result() for name, future in futures.items()}

    def _fetch_one(self, name, key, context, made=0):
        attempts = []
        for number in range(made + 1, made + max(1, self.settings.pipeline_attempts) + 1):
            started, t0 = now(), time.perf_counter()
            request = {"key": key, **context}
            retry = False
            try:
                data = self.integrations.get(name).fetch(key, attempt=number, **context)
                MODELS[name].model_validate(data)
                status, error = "ok", None
            except SourceError as exc:
                data, status, error = None, exc.code, str(exc)[:500]
                retry = exc.retryable
            except Exception as exc:  # noqa: BLE001 - ответ вне контракта или сбой клиента источника
                data, status, error, retry = None, "error", f"{type(exc).__name__}: {exc}"[:500], False
            attempts.append(Attempt(number, status, request, data, error, int((time.perf_counter() - t0) * 1000), started))
            if status == "ok" or not retry:
                break
            if self.settings.pipeline_backoff_ms:
                time.sleep(self.settings.pipeline_backoff_ms / 1000 * (number - made))
        return attempts

    def _scoring(self, run):
        item = run.item
        saved = run.session.get(ApplicationInfo, item.id)
        run.info = saved.data if saved else {}
        run.request = SimpleNamespace(id=item.id, inn=item.inn, product_id=self.catalog.get(item.product_id)["id"],
                                      amount=item.amount, term_months=item.term_months, purpose=item.purpose,
                                      provided_info=run.info, snapshot=run.snapshot)
        run.features, run.result = self.scoring.score(run.request)
        r = run.result
        return "Оценили риск заявки", {"score": r["score"], "grade": r["grade"], "pd": r["pd"], "model_version": r["model_version"]}

    def _decision(self, run):
        item, session = run.item, run.session
        decision = self.decisions.decide(run.request, run.features, run.result, self.scoring)
        item.events.append(Event(status="scored"))
        if item.scoring is None:
            item.scoring = ScoringResult(features=run.features, result=run.result)
        else:
            item.scoring.features, item.scoring.result = run.features, run.result
        session.add(Evaluation(application_id=item.id, features=run.features, result=run.result,
                               decision=decision, provided_info=run.info))
        item.status = decision["outcome"]
        item.events.append(Event(status=item.status))
        text = ("Заявка передана кредитному специалисту" if decision["outcome"] == "manual_review"
                else "Решение принято")
        return text, {"outcome": decision["outcome"], "policy_version": decision["policy_version"],
                      "reasons": decision["reasons"]}
