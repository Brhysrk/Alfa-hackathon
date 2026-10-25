from .contracts import CourtsArbitration, CourtsBankruptcy, CourtsResponse
from .mock_base import MockSource


class MockCourts(MockSource):
    """Картотека арбитражных дел и Федресурс: дела в роли ответчика и сведения о банкротстве."""
    name = "courts"

    def build(self, inn, **context):
        checks = self.store.row("checks", inn)
        return CourtsResponse(
            inn=inn,
            arbitration=CourtsArbitration(cases=int(checks["arbitration_cases"]), amount=float(checks["arbitration_amount"])),
            bankruptcy=CourtsBankruptcy(case=bool(checks["bankruptcy_case"])))
