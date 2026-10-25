"""Граница с внешним миром: все данные о клиенте и компании приходят через этот пакет.

Конвейер зависит только от контрактов (contracts.py). Сейчас за каждым портом стоит мок,
читающий синтетические CSV; в банке на этом месте были бы клиенты соответствующих систем.
"""
from dataclasses import dataclass
from .abs_turnover import MockAbsTurnover
from .bki import MockBki
from .contracts import MODELS, SOURCES, SourcePort
from .courts import MockCourts
from .crm import MockCrm
from .egrul import MockEgrul
from .errors import SourceError, SourceNotFound, SourceTimeout, SourceUnavailable
from .fns import MockFns
from .mock_base import MockStore, Scenarios

__all__ = ["Integrations", "build_mock_integrations", "MODELS", "SOURCES", "SourcePort", "SourceError",
           "SourceNotFound", "SourceTimeout", "SourceUnavailable"]


@dataclass(frozen=True)
class Integrations:
    crm: SourcePort
    egrul: SourcePort
    fns: SourcePort
    courts: SourcePort
    abs_turnover: SourcePort
    bki: SourcePort

    def get(self, name):
        return getattr(self, name)


def build_mock_integrations(settings):
    store = MockStore(settings.data_dir)
    scenarios = Scenarios(settings.mock_scenarios_path or f"{settings.data_dir}/mock_scenarios.json")
    latency = settings.mock_latency_ms
    year = int(settings.demo_date[:4]) - 1
    return Integrations(
        crm=MockCrm(store, scenarios, latency), egrul=MockEgrul(store, scenarios, latency),
        fns=MockFns(store, scenarios, latency, statements_year=year), courts=MockCourts(store, scenarios, latency),
        abs_turnover=MockAbsTurnover(store, scenarios, latency), bki=MockBki(store, scenarios, latency))
