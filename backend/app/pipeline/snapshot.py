"""Снимок данных заявки: последний успешный и не отозванный ответ каждого источника.

Решение по заявке принимается на снимке, а не на «живых» данных: повторная оценка после дозапроса,
контрпредложение сотрудника и карточка заявки не ходят в источники заново и воспроизводимы.

Попытка со статусом `invalid` (ответ не прошёл проверку) в снимок не попадает. Статус `invalidated`
отзывает уже сохранённый ответ источника: так «отравленный» снимок лечится повторной проверкой.
"""
from dataclasses import dataclass, field
from sqlalchemy import select
from ..integrations import MODELS, SOURCES
from ..models import SourceResponse, now

ENRICHMENT = tuple(SOURCES)  # порядок источников в журнале и карточке


@dataclass
class Snapshot:
    responses: dict = field(default_factory=dict)
    fetched_at: dict = field(default_factory=dict)
    ids: dict = field(default_factory=dict)

    def has(self, name):
        return name in self.responses

    def missing(self):
        return [name for name in ENRICHMENT if name not in self.responses]

    def get(self, name):
        """Ответ источника как проверенная модель контракта."""
        return MODELS[name].model_validate(self.responses[name])

    def models(self):
        return {name: self.get(name) for name in self.responses}


def load_snapshot(session, application_id):
    rows = session.scalars(select(SourceResponse).where(SourceResponse.application_id == application_id)
                           .order_by(SourceResponse.id)).all()
    snapshot = Snapshot()
    for row in rows:  # более поздний успешный ответ заменяет ранний, invalidated отзывает ответ
        if row.status == "ok":
            snapshot.responses[row.source] = row.response
            snapshot.fetched_at[row.source] = row.requested_at
            snapshot.ids[row.source] = row.id
        elif row.status == "invalidated":
            for store in (snapshot.responses, snapshot.fetched_at, snapshot.ids):
                store.pop(row.source, None)
    return snapshot


def invalidate(session, application_id, sources, reason):
    """Отзывает ответы источников: следующая проверка запросит их заново."""
    for source in sources:
        attempt = session.scalar(select(SourceResponse.attempt).where(
            SourceResponse.application_id == application_id, SourceResponse.source == source)
            .order_by(SourceResponse.id.desc()).limit(1)) or 0
        session.add(SourceResponse(application_id=application_id, source=source, attempt=attempt, status="invalidated",
                                   request={}, response=None, error=reason[:500], duration_ms=0, requested_at=now()))


def attempts_by_source(session, application_id):
    """Все попытки запросов по источникам для карточки сотрудника: сырой ответ и причина сбоя."""
    rows = session.scalars(select(SourceResponse).where(SourceResponse.application_id == application_id)
                           .order_by(SourceResponse.id)).all()
    grouped = {}
    for row in rows:
        entry = grouped.setdefault(row.source, {"source": row.source, "label": SOURCES[row.source]["label"],
                                                "internal": SOURCES[row.source]["internal"], "attempts": [], "response": None})
        entry["attempts"].append({"attempt": row.attempt, "status": row.status, "error": row.error,
                                  "duration_ms": row.duration_ms, "requested_at": row.requested_at})
        if row.status == "ok":
            entry["response"] = row.response
        elif row.status == "invalidated":
            entry["response"] = None
    return [grouped[name] for name in ENRICHMENT if name in grouped]
