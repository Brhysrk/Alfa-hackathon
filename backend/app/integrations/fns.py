from .contracts import FnsAmount, FnsResponse, FnsStatements
from .mock_base import MockSource, num


class MockFns(MockSource):
    """ФНС: «Прозрачный бизнес» (численность, долги, штрафы, блокировки счетов) и отчётность."""
    name = "fns"

    def __init__(self, store, scenarios=None, latency_ms=0, statements_year=2025):
        super().__init__(store, scenarios, latency_ms)
        self.statements_year = statements_year

    def build(self, inn, **context):
        company = self.store.row("companies", inn)
        checks = self.store.row("checks", inn)
        fin = self.store.row("financials", inn)
        return FnsResponse(
            inn=inn, employees=int(company["employees"]),
            tax_debt=FnsAmount(has=bool(checks["has_tax_debt"]), amount=float(checks["tax_debt_amount"])),
            tax_offence=FnsAmount(has=bool(checks["has_tax_offence"]), amount=float(checks["tax_offence_amount"])),
            account_suspended=bool(checks["account_suspended"]),
            statements=FnsStatements(
                year=self.statements_year, revenue=float(fin["revenue"]), net_profit=float(fin["net_profit"]),
                **{k: num(fin[k]) for k in ("net_margin", "total_assets", "equity", "liabilities", "debt_ratio",
                                            "equity_ratio", "roa", "current_ratio")}))
