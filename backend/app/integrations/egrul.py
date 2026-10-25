from .contracts import EgrulAddress, EgrulDirector, EgrulResponse, EgrulStatus
from .mock_base import MockSource

STATUS_CODES = {"Действует": "active", "В процессе ликвидации": "liquidating", "Банкротство": "bankruptcy"}


class MockEgrul(MockSource):
    """Выписка из ЕГРЮЛ/ЕГРИП: статус, регистрационные данные, адрес, руководитель."""
    name = "egrul"

    def build(self, inn, **context):
        company = self.store.row("companies", inn)
        checks = self.store.row("checks", inn)
        text = str(company["status"])
        return EgrulResponse(
            inn=inn, ogrn=str(company["ogrn"]), kind="ip" if company["legal_form"] == "ИП" else "ul",
            name=str(company["name"]), status=EgrulStatus(code=STATUS_CODES[text], text=text),
            liquidation_in_progress=bool(checks["in_liquidation"]), registered_at=str(company["reg_date"]),
            okved_main=str(company["okved"]), okved_section=str(company["okved_section"]),
            address=EgrulAddress(region_code=int(company["region_code"]), region=str(company["region"]),
                                 mass_registration=bool(company["mass_address"])),
            director=EgrulDirector(name=str(company["director"]), disqualified=bool(checks["director_disqualified"])),
            founders_count=int(company["founders_count"]))
