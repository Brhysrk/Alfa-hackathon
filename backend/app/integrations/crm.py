from .contracts import CrmCompany, CrmDocuments, CrmLastRequest, CrmProfile, CrmQuestionnaire, CrmRepresentative
from .errors import SourceNotFound
from .mock_base import MockSource


class MockCrm(MockSource):
    """Клиентское досье банка: какая компания стоит за логином, анкета и документы на хранении.

    В банке связь «пользователь интернет-банка -> организация» берётся из CRM/MDM, куда клиент
    попадает при открытии счёта. ИНН клиент не вводит.
    """
    name = "crm"
    uses_scenarios = False

    def build(self, login, **context):
        inn = self.store.logins.get(login)
        if inn is None:
            raise SourceNotFound(f"crm: для логина {login} нет компании")
        company = self.store.row("companies", inn)
        baseline = self.store.row("applications", inn)
        declared = float(self.store.row("financials", inn)["declared_revenue"])
        return CrmProfile(
            login=login, client_id=f"CL-{inn}",
            company=CrmCompany(inn=inn, name=str(company["name"]), legal_form=str(company["legal_form"]),
                               registered_at=str(company["reg_date"]), okved_main=str(company["okved"])),
            representative=CrmRepresentative(full_name=str(company["director"]),
                                             role="owner" if company["legal_form"] == "ИП" else "director"),
            questionnaire=CrmQuestionnaire(declared_revenue=declared),
            documents=CrmDocuments(has_bank_statement=bool(baseline["has_bank_statement"]),
                                   has_financial_statements=bool(baseline["has_financial_statements"])),
            last_request=CrmLastRequest(product_id=str(baseline["product_id"]), amount=float(baseline["amount"]),
                                        term_months=int(baseline["term_m"]), purpose=str(baseline["purpose"])))
