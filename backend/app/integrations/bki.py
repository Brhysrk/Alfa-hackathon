from .contracts import BkiObligation, BkiResponse, BkiSummary
from .mock_base import MockSource


class MockBki(MockSource):
    """Кредитный отчёт бюро. Запрос возможен только по согласию клиента (consent_id)."""
    name = "bki"

    def build(self, inn, *, consent_id=None, **context):
        if not consent_id:
            raise ValueError("Запрос в БКИ без согласия клиента запрещён")
        summary = self.store.row("bki", inn)
        return BkiResponse(
            report_id=f"BKI-{inn}", inn=inn, consent_id=str(consent_id),
            summary=BkiSummary(
                obligations=int(summary["n_obligations"]), total_balance=float(summary["bki_total_balance"]),
                monthly_payment=float(summary["bki_monthly_payment"]), dpd30_count=int(summary["dpd30_count"]),
                dpd90_count=int(summary["dpd90_count"]), max_dpd=int(summary["max_dpd"]),
                current_overdue=bool(summary["current_overdue"]), inquiries_30d=int(summary["inquiries_30d"]),
                thin_file=bool(summary["thin_file"])),
            obligations=[BkiObligation(
                type=str(o["type"]), original_amount=float(o["original_amount"]), balance=float(o["balance"]),
                monthly_payment=float(o["monthly_payment"]), months_left=int(o["months_left"]), open_date=str(o["open_date"]))
                for _, o in self.store.rows("obligations", inn).iterrows()])
