"""Снимок данных заявки: последний успешный ответ каждого источника.

Решение по заявке принимается на снимке, а не на «живых» данных: повторная оценка после дозапроса,
контрпредложение сотрудника и карточка заявки не ходят в источники заново и воспроизводимы.
"""
from dataclasses import dataclass, field
from sqlalchemy import select
from ..integrations import MODELS, SOURCES
from ..models import SourceResponse

ENRICHMENT = tuple(SOURCES)  # порядок источников в журнале и карточке


@dataclass
class Snapshot:
    responses: dict = field(default_factory=dict)
    fetched_at: dict = field(default_factory=dict)

    def has(self, name):
        return name in self.responses

    def missing(self):
        return [name for name in ENRICHMENT if name not in self.responses]

    def get(self, name):
        """Ответ источника как проверенная модель контракта."""
        return MODELS[name].model_validate(self.responses[name])


def load_snapshot(session, application_id):
    rows = session.scalars(select(SourceResponse).where(
        SourceResponse.application_id == application_id, SourceResponse.status == "ok").order_by(SourceResponse.id)).all()
    snapshot = Snapshot()
    for row in rows:  # более поздний успешный ответ заменяет ранний
        snapshot.responses[row.source] = row.response
        snapshot.fetched_at[row.source] = row.requested_at
    return snapshot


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
    return [grouped[name] for name in ENRICHMENT if name in grouped]
