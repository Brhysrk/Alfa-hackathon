from .contracts import AbsMonth, AbsTurnoverResponse
from .errors import SourceNotFound
from .mock_base import MockSource


class MockAbsTurnover(MockSource):
    """Помесячные обороты по расчётному счёту клиента в банке (внутренняя АБС)."""
    name = "abs_turnover"

    def build(self, inn, **context):
        months = self.store.rows("turnover", inn)
        if months.empty:
            raise SourceNotFound(f"abs_turnover: нет оборотов по ИНН {inn}")
        return AbsTurnoverResponse(
            inn=inn, account=f"40702810{inn.zfill(12)[-12:]}",
            months=[AbsMonth(month=str(m["month"]), credit=float(m["credit_turnover"]), debit=float(m["debit_turnover"]))
                    for _, m in months.iterrows()])
