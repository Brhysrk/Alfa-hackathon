"""Общая часть моков: чтение синтетических CSV, задержка ответа и сценарии сбоев."""
import json
import time
from pathlib import Path
from threading import RLock
import pandas as pd
from .errors import SourceNotFound, SourceTimeout, SourceUnavailable

FAILURES = {"timeout": SourceTimeout, "unavailable": SourceUnavailable, "not_found": SourceNotFound}


def num(value):
    """Число из CSV без NaN: пустое значение становится None."""
    return None if pd.isna(value) else float(value)


class MockStore:
    """Синтетическая «база» всех моков. Реальные системы заменяются файлами в ml/data/synthetic."""
    FILES = {"companies": "companies", "financials": "financials", "checks": "external_checks",
             "bki": "bki_summary", "turnover": "account_turnover_monthly", "applications": "applications",
             "obligations": "bki_obligations"}

    _cache = {}  # таблицы читаются один раз на каталог данных: их делят все экземпляры (приложения и тесты)
    _cache_lock = RLock()

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self._logins = None

    @property
    def tables(self):
        with self._cache_lock:
            key = str(self.data_dir.resolve())
            if key not in self._cache:
                read = lambda name: pd.read_csv(self.data_dir / f"{name}.csv",  # noqa: E731
                                                dtype={"inn": str, "applicant_inn_input": str, "okved": str})
                tables = {name: read(file) for name, file in self.FILES.items()}
                tables["applications"] = tables["applications"].drop_duplicates("inn")
                # sort_index(kind="stable") сохраняет порядок строк внутри ИНН: месяцы идут как в файле
                self._cache[key] = {name: frame.set_index("inn").sort_index(kind="stable") for name, frame in tables.items()}
            return self._cache[key]

    def row(self, table, inn):
        frame = self.tables[table]
        if inn not in frame.index:
            raise SourceNotFound(f"{table}: нет записи по ИНН {inn}")
        found = frame.loc[inn]
        return found.iloc[0] if isinstance(found, pd.DataFrame) else found

    def rows(self, table, inn):
        frame = self.tables[table]
        if inn not in frame.index:
            return frame.iloc[0:0]
        found = frame.loc[inn]
        return found.to_frame().T if isinstance(found, pd.Series) else found

    @property
    def logins(self):
        """Логин -> ИНН: связь пользователя интернет-банка с компанией (демо-персонажи)."""
        with self._cache_lock:
            if self._logins is None:
                records = json.loads((self.data_dir / "demo_personas.json").read_text(encoding="utf-8"))
                self._logins = {r["login"]: r["inn"] for r in records}
            return self._logins


class Scenarios:
    """Сбои моков под конкретные ИНН: {"ИНН": {"источник": {"fail": "timeout", "times": 1}}}.

    times задаёт, сколько первых запросов к источнику по заявке завершаются сбоем; без него источник не
    отвечает никогда. Номер попытки сквозной по заявке и приходит от конвейера (хранится в
    source_responses), поэтому счётчиков в памяти нет и поведение одинаково после перезапуска.
    """

    def __init__(self, path=None):
        self.rules = {}
        if path and Path(path).is_file():
            self.rules = json.loads(Path(path).read_text(encoding="utf-8"))

    def check(self, inn, source, attempt):
        rule = self.rules.get(inn, {}).get(source)
        if rule and attempt <= rule.get("times", float("inf")):
            raise FAILURES[rule["fail"]](f"{source}: имитация сбоя ({rule['fail']}), попытка {attempt}")


class MockSource:
    name = ""
    uses_scenarios = True

    def __init__(self, store, scenarios=None, latency_ms=0):
        self.store, self.scenarios, self.latency_ms = store, scenarios or Scenarios(), latency_ms

    def fetch(self, key, *, attempt=1, **context):
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        if self.uses_scenarios:
            self.scenarios.check(key, self.name, attempt)
        return self.build(key, **context).model_dump(mode="json")

    def build(self, key, **context):
        raise NotImplementedError
