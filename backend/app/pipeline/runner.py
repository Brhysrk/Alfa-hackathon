"""Конвейер обработки заявки: проверка -> данные из источников -> скоринг -> решение.

Каждый этап пишет статус заявки и запись в журнал (pipeline_steps): клиент видит краткий итог этапа,
сотрудник подробности. Сбой этапа возвращает заявку в submitted с понятным текстом, а повтор
дозапрашивает только недостающее: успешные ответы источников берутся из снимка.

Владение запуском хранится в БД (pipeline_runs), а не в памяти процесса:

* запуск заявки захватывается атомарно вместе с переходом в `submitted` (`claim`);
* живой запуск другого экземпляра перехватить нельзя, упавший (аренда истекла) можно;
* перед каждой записью запуск сверяет, что он всё ещё владелец и что заявка в обработке (`_fence`),
  поэтому потерявший владение запуск ничего не пишет и выданная заявка не откатывается;
* если пока шёл запуск пришла новая версия данных (ответ на дозапрос), он делает ещё один проход.

Режим sync выполняет всё внутри запроса, background отвечает сразу и считает в потоке.
В банке на этом месте стояли бы очередь сообщений и оркестратор процессов.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout, as_completed, wait
from dataclasses import dataclass
from datetime import date, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy import func, select
from ..integrations import MODELS, SOURCES, SourceError
from ..integrations.validation import Context, check_cross, check_source
from ..models import (Application, ApplicationInfo, Consent, Evaluation, Event, PipelineRun, PipelineStep, ScoringResult,
                      SourceResponse, now)
from ..portfolio import internal_monthly_payment
from ..scoring import ScoringUnavailable
from ..statuses import PROCESSING
from .snapshot import invalidate, load_snapshot

STAGES = ("checking", "enrichment", "scoring", "decision")
log = logging.getLogger(__name__)


class StageFailed(Exception):
    """Этап не выполнен. text увидит клиент, details только банк."""

    def __init__(self, text, details=None):
        super().__init__(text)
        self.text, self.details = text, details or {}


class RunLost(Exception):
    """Запуск больше не владеет заявкой: другой экземпляр перехватил её или заявка уже вышла из обработки."""


@dataclass
class Attempt:
    number: int
    status: str
    request: dict
    response: dict | None
    error: str | None
    duration_ms: int
    started: object


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class Pipeline:
    def __init__(self, *, sessions, integrations, scoring, decisions, catalog, settings):
        self.sessions, self.integrations, self.scoring = sessions, integrations, scoring
        self.decisions, self.catalog, self.settings = decisions, catalog, settings
        self.instance = str(uuid4())
        self.as_of = date.fromisoformat(settings.demo_date)
        self.lease = timedelta(seconds=settings.pipeline_lease_seconds)
        self._futures = set()
        self._executor = (ThreadPoolExecutor(max_workers=4, thread_name_prefix="pipeline")
                          if settings.pipeline_mode == "background" else None)

    # --- владение запуском ---

    def _expired(self, row):
        return aware(row.heartbeat_at) < now() - self.lease

    def claim(self, session, application_id):
        """Захватывает запуск в транзакции вызывающего (вместе со сменой статуса заявки).

        Возвращает run_id, если запуск нужно стартовать. Если заявку уже ведёт живой запуск, он получает
        пометку rerun и после завершения сделает ещё один проход, а здесь возвращается None.
        """
        row = session.scalar(select(PipelineRun).where(PipelineRun.application_id == application_id).with_for_update())
        t, run_id = now(), str(uuid4())
        if row is None:
            session.add(PipelineRun(application_id=application_id, run_id=run_id, owner=self.instance, heartbeat_at=t))
            return run_id
        if self._expired(row):
            session.add(PipelineStep(
                application_id=application_id, run_id=row.run_id, step="interrupted", status="failed",
                started_at=aware(row.heartbeat_at), finished_at=t,
                summary={"text": "Предыдущий запуск проверки не завершился. Проверка начата заново"},
                details={"owner": row.owner}))
            row.run_id, row.owner, row.heartbeat_at, row.rerun = run_id, self.instance, t, False
            return run_id
        row.rerun = True
        return None

    def is_active(self, session, application_id):
        row = session.get(PipelineRun, application_id)
        return row is not None and not self._expired(row)

    def launch(self, application_id, run_id):
        """Запускает обработку заявки, которую захватил claim."""
        if self._executor is None:
            self._guarded(application_id, run_id)
            return
        future = self._executor.submit(self._guarded, application_id, run_id)
        self._futures.add(future)
        future.add_done_callback(self._futures.discard)

    def close(self):
        if self._executor is not None:
            # Заявки, не успевшие стартовать, подхватит проверка аренды: см. failed() и recover().
            self._executor.shutdown(wait=False, cancel_futures=True)
            wait(list(self._futures), timeout=self.settings.pipeline_stage_timeout * 2)

    def _fence(self, run):
        """Начало транзакции записи: блокирует заявку и запуск, подтверждает владение и обновляет аренду.

        Порядок блокировок везде один: сначала строка заявки, потом строка запуска (так же ведут себя маршруты, `claim`
        и `recover`), иначе два писателя могли бы взаимно блокироваться. Статус читается из БД под блокировкой, а не из
        объекта: к этому моменту заявку мог уже решить другой экземпляр.
        """
        app = run.session.scalar(select(Application).where(Application.id == run.item.id).with_for_update()
                                 .execution_options(populate_existing=True))
        row = run.session.scalar(select(PipelineRun).where(PipelineRun.application_id == run.item.id).with_for_update())
        if app is None or row is None or row.run_id != run.id or row.owner != self.instance or app.status not in PROCESSING:
            raise RunLost(run.item.id)
        row.heartbeat_at = now()

    def _guarded(self, application_id, run_id):
        while run_id:
            try:
                self._execute(application_id, run_id)
            except RunLost:
                log.warning("Pipeline lost ownership of application %s, nothing written", application_id)
                self._release(application_id, run_id)
                return
            except Exception:  # noqa: BLE001 - заявка не должна зависнуть из-за непредвиденной ошибки
                log.exception("Pipeline crashed for application %s", application_id)
                try:
                    self._record_crash(application_id, run_id)
                except RunLost:
                    self._release(application_id, run_id)
                    return
            run_id = self._finish(application_id, run_id)

    def _release(self, application_id, run_id):
        """Снимает свою запись о запуске. Запись, которую перехватил другой экземпляр, не трогается."""
        with self.sessions() as session:
            row = session.scalar(select(PipelineRun).where(PipelineRun.application_id == application_id).with_for_update())
            if row is not None and row.run_id == run_id and row.owner == self.instance:
                session.delete(row)
                session.commit()

    def _finish(self, application_id, run_id):
        """Освобождает заявку. Если пока шёл запуск пришли новые данные, возвращает run_id следующего прохода."""
        with self.sessions() as session:
            row = session.scalar(select(PipelineRun).where(PipelineRun.application_id == application_id).with_for_update())
            if row is None or row.run_id != run_id or row.owner != self.instance:
                return None
            status = session.execute(select(Application.status).where(Application.id == application_id)).scalar_one()
            if row.rerun and status in PROCESSING:
                row.run_id, row.rerun, row.heartbeat_at = str(uuid4()), False, now()
                session.commit()
                return row.run_id
            session.delete(row)
            session.commit()
            return None

    def _record_crash(self, application_id, run_id):
        with self.sessions() as session:
            item = session.get(Application, application_id)
            if item is None:
                return
            run = SimpleNamespace(session=session, item=item, id=run_id)
            self._fence(run)
            self._fail(session, item, run_id, "internal", now(),
                       "Внутренняя ошибка при обработке заявки. Проверку можно повторить", {"error": "unexpected exception"})
            session.commit()

    def recover(self):
        """После перезапуска заявки без живого запуска возвращаются в submitted и ждут повтора."""
        with self.sessions() as session:
            ids = session.scalars(select(Application.id).where(Application.status.in_(PROCESSING))).all()
        for application_id in ids:
            self._recover_one(application_id)

    def _recover_one(self, application_id):
        """Возвращает в `submitted` одну прерванную заявку, если она всё ещё прервана.

        Список кандидатов читается без блокировки и может устареть: пока шёл перебор, другой экземпляр мог повторить
        проверку и даже довести заявку до выдачи. Поэтому здесь заявка и запуск блокируются (в общем порядке: заявка,
        потом запуск), а статус и аренда перечитываются под блокировкой. Заявка вне обработки или с живым запуском не
        трогается, чужой выданный кредит откатить нельзя.
        """
        with self.sessions() as session:
            item = session.scalar(select(Application).where(Application.id == application_id).with_for_update()
                                  .execution_options(populate_existing=True))
            run = session.scalar(select(PipelineRun).where(PipelineRun.application_id == application_id).with_for_update())
            if run is not None and not self._expired(run):
                return  # её ведёт другой экземпляр, перехватывать нельзя
            if run is not None:
                session.delete(run)
            if item is not None and item.status in PROCESSING and not (
                    item.status == "submitted" and self._last_step_failed(session, item.id)):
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

    def _last_step_failed(self, session, application_id):
        steps = self.last_run(session, application_id)
        return bool(steps) and steps[-1].status == "failed"

    def failed(self, session, item):
        """Обработка остановилась (сбой или потерянный запуск) и ждёт повтора: живого запуска нет.

        Порядок чтения важен: сначала запись о запуске, потом статус из БД. Запуск удаляет запись уже после записи
        итогового статуса, поэтому так нельзя увидеть «в обработке» без живого запуска у заявки, которую только что
        решили (иначе клиент на мгновение видел бы «Проверка остановилась», а экран переставал опрашивать сервер).
        """
        active = self.is_active(session, item.id)
        status = session.execute(select(Application.status).where(Application.id == item.id)).scalar_one()
        return status in PROCESSING and not active

    def _record(self, session, item, run_id, step, status, started, summary, details):
        session.add(PipelineStep(application_id=item.id, run_id=run_id, step=step, status=status, started_at=started,
                                 finished_at=now(), summary={"text": summary}, details=details))

    def _fail(self, session, item, run_id, step, started, text, details):
        self._record(session, item, run_id, step, "failed", started, text, details)
        item.status = "submitted"
        item.events.append(Event(status="submitted"))

    # --- обработка ---

    def _execute(self, application_id, run_id):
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
        self._fence(run)
        if name != "decision":  # статус заявки показывает текущий этап; решение пишется одной транзакцией с итогом
            item.status = name
            item.events.append(Event(status=name))
            session.commit()
        try:
            summary, details = action(run)
        except (StageFailed, ScoringUnavailable) as failure:
            session.rollback()
            if isinstance(failure, StageFailed):
                text, details = failure.text, failure.details
            else:
                log.warning("Scoring unavailable for application %s: %s", item.id, failure)
                text, details = "Оценка временно недоступна. Проверку можно повторить", {"error": str(failure)}
            self._fence(run)
            self._fail(session, item, run.id, name, started, text, details)
            session.commit()
            return False
        if name != "decision":
            self._fence(run)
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

    def _violations(self, snapshot, ctx):
        """Нарушения в имеющемся снимке: [(источник, описание)]. Ответ, не соответствующий контракту, тоже нарушение."""
        models, problems = {}, []
        for name in snapshot.responses:
            try:
                models[name] = snapshot.get(name)
            except ValueError as exc:
                problems.append((name, f"сохранённый ответ не соответствует контракту: {str(exc).splitlines()[0]}"))
        for name, model in models.items():
            problems += [(name, text) for text in check_source(name, model, ctx)]
        return problems + check_cross(models, ctx)

    def _reject_cached(self, run, problems):
        """Отзывает непригодные ответы: следующий запрос источника получит их заново."""
        sources = sorted({source for source, _ in problems})
        self._fence(run)
        invalidate(run.session, run.item.id, sources, "; ".join(f"{s}: {t}" for s, t in problems))
        run.session.commit()
        return sources

    def _save(self, run, name, attempts):
        """Попытки источника сохраняются сразу, как только он ответил: падение процесса не теряет платный ответ."""
        self._fence(run)
        for a in attempts:
            run.session.add(SourceResponse(application_id=run.item.id, source=name, attempt=a.number, status=a.status,
                                           request=a.request, response=a.response, error=a.error,
                                           duration_ms=a.duration_ms, requested_at=a.started))
        run.session.commit()

    def _enrichment(self, run):
        item, session = run.item, run.session
        ctx = Context(owner=item.owner_id, inn=item.inn, consent_id=run.consent_id, as_of=self.as_of)
        snapshot = load_snapshot(session, item.id)
        # Ответы, полученные раньше (в том числе до появления проверок), проверяются заново: непригодные отзываются
        # и запрашиваются в этом же запуске, поэтому «отравленный» снимок не требует лишнего нажатия «Повторить».
        refreshed = []
        stale = self._violations(snapshot, ctx)
        if stale:
            refreshed = self._reject_cached(run, stale)
            snapshot = load_snapshot(session, item.id)
        pending = snapshot.missing()
        # Номер попытки сквозной по заявке: после сбоя повторный запуск продолжает счёт, а не начинает заново.
        made = dict(session.execute(select(SourceResponse.source, func.max(SourceResponse.attempt))
                                    .where(SourceResponse.application_id == item.id).group_by(SourceResponse.source)).all())
        results = {}
        for name, attempts in self._fetch(item, run.consent_id, pending, made, ctx):
            self._save(run, name, attempts)
            results[name] = attempts
        report = [{"source": n, "label": SOURCES[n]["label"], "status": "reused", "attempts": 0}
                  for n in SOURCES if n not in pending]
        report += [{"source": n, "label": SOURCES[n]["label"], "status": attempts[-1].status, "attempts": len(attempts),
                    "duration_ms": sum(a.duration_ms for a in attempts),
                    **({"error": attempts[-1].error} if attempts[-1].status != "ok" else {})}
                   for n, attempts in results.items()]
        report.sort(key=lambda r: list(SOURCES).index(r["source"]))
        details = {"sources": report, **({"invalidated_cached": refreshed} if refreshed else {})}
        failed = {n: attempts[-1] for n, attempts in results.items() if attempts[-1].status != "ok"}
        if failed:
            parts = [SOURCES[n]["label"] + (f" ({a.error})" if a.status == "invalid" else "") for n, a in failed.items()]
            raise StageFailed("Не удалось получить данные: " + ", ".join(parts) + ". Проверку можно повторить", details)
        snapshot = load_snapshot(session, item.id)
        problems = self._violations(snapshot, ctx)
        if problems:
            self._reject_cached(run, problems)
            raise StageFailed("Данные источников не прошли проверку: " + "; ".join(f"{SOURCES[s]['label']}: {t}" for s, t in problems)
                              + ". Проверку можно повторить", {**details, "violations": [{"source": s, "problem": t} for s, t in problems]})
        run.snapshot = snapshot
        text = ("Использовали данные, полученные ранее" if not pending else
                "Получили данные: " + ", ".join(SOURCES[n]["label"] for n in pending))
        return text, details

    def _fetch(self, item, consent_id, names, made, ctx):
        """Параллельно запрашивает недостающие источники и отдаёт ответы по мере готовности.

        Общий бюджет этапа ограничен: зависший источник записывается как timeout, а его поток не блокирует конвейер.
        """
        if not names:
            return
        calls = {name: (item.owner_id if name == "crm" else item.inn,
                        {"consent_id": consent_id} if name == "bki" else {}) for name in names}
        pool = ThreadPoolExecutor(max_workers=len(calls))
        futures = {pool.submit(self._fetch_one, name, key, context, made.get(name, 0), ctx): name
                   for name, (key, context) in calls.items()}
        budget = self.settings.pipeline_stage_timeout
        try:
            for future in as_completed(futures, timeout=budget):
                yield futures[future], future.result()
        except FuturesTimeout:
            for future, name in futures.items():
                if not future.done():
                    key, context = calls[name]
                    yield name, [Attempt(made.get(name, 0) + 1, "timeout", {"key": key, **context}, None,
                                         f"{name}: источник не ответил за {budget:g} с (дедлайн этапа)",
                                         int(budget * 1000), now())]
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _fetch_one(self, name, key, context, made, ctx):
        attempts = []
        for number in range(made + 1, made + max(1, self.settings.pipeline_attempts) + 1):
            started, t0 = now(), time.perf_counter()
            request = {"key": key, **context}
            retry = False
            try:
                data = self.integrations.get(name).fetch(key, attempt=number, **context)
                problems = check_source(name, MODELS[name].model_validate(data), ctx)
                status, error = ("invalid", "; ".join(problems)[:500]) if problems else ("ok", None)
            except SourceError as exc:
                data, status, error = None, exc.code, str(exc)[:500]
                retry = exc.retryable
            except Exception as exc:  # noqa: BLE001 - ответ вне контракта или сбой клиента источника
                data, status, error = None, "error", f"{type(exc).__name__}: {exc}"[:500]
            attempts.append(Attempt(number, status, request, data, error, int((time.perf_counter() - t0) * 1000), started))
            if status == "ok" or not retry:
                break
            if self.settings.pipeline_backoff_ms:
                time.sleep(self.settings.pipeline_backoff_ms / 1000 * (number - made))
        return attempts

    def _scoring(self, run):
        item, session = run.item, run.session
        saved = session.get(ApplicationInfo, item.id)
        run.info = saved.data if saved else {}
        run.request = SimpleNamespace(id=item.id, inn=item.inn, product_id=self.catalog.get(item.product_id)["id"],
                                      amount=item.amount, term_months=item.term_months, purpose=item.purpose,
                                      provided_info=run.info, snapshot=run.snapshot,
                                      internal_monthly_payment=internal_monthly_payment(session, item.inn, item.id))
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
        # Ссылки для воспроизведения: на каких ответах источников, какой модели и какой политике основано решение.
        return text, {"outcome": decision["outcome"], "policy_version": decision["policy_version"],
                      "reasons": decision["reasons"], "source_response_ids": dict(run.snapshot.ids),
                      "model_sha256": getattr(self.scoring, "model_sha256", None),
                      "policy_sha256": getattr(self.decisions, "policy_sha256", None)}
