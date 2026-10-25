"""Контракты ответов источников данных.

Это то, что вернули бы реальные системы банка и госсервисы, упрощённое до нужных кредитному
процессу полей. Мок и настоящий адаптер обязаны отдавать одну и ту же форму: остальной код
(конвейер, признаки, карточка сотрудника) знает только эти модели.

Типы несут экономический смысл: суммы, платежи, остатки и счётчики неотрицательны, числа конечны.
Отрицательный платёж по кредиту или бесконечная выручка не «странное значение», а ошибка данных,
которая не должна улучшать решение. Проверки согласованности между полями и источниками лежат в validation.py.
"""
from typing import Annotated, Literal, Protocol
from pydantic import BaseModel, Field, StringConstraints

Money = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0)]
Month = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]

SOURCES = {
    "crm": {"label": "Клиентское досье банка", "internal": True},
    "egrul": {"label": "ЕГРЮЛ / ЕГРИП", "internal": False},
    "fns": {"label": "ФНС: налоги и отчётность", "internal": False},
    "courts": {"label": "Суды и Федресурс", "internal": False},
    "abs_turnover": {"label": "Обороты по счёту (АБС)", "internal": True},
    "bki": {"label": "Бюро кредитных историй", "internal": False},
}


class SourcePort(Protocol):
    """Единственное, что конвейер требует от источника."""
    name: str

    def fetch(self, key: str, *, attempt: int = 1, **context) -> dict:
        """Возвращает ответ по ключу (логин для досье, иначе ИНН) или бросает SourceError."""


# --- Клиентское досье банка (CRM) ---

class CrmCompany(BaseModel):
    inn: str
    name: str
    legal_form: Literal["ООО", "ИП"]
    registered_at: str
    okved_main: str


class CrmRepresentative(BaseModel):
    full_name: str
    role: Literal["director", "owner"]


class CrmDocuments(BaseModel):
    has_bank_statement: bool
    has_financial_statements: bool


class CrmQuestionnaire(BaseModel):
    declared_revenue: Money


class CrmLastRequest(BaseModel):
    product_id: str
    amount: Money
    term_months: Annotated[int, Field(ge=1)]
    purpose: str


class CrmProfile(BaseModel):
    login: str
    client_id: str
    company: CrmCompany
    representative: CrmRepresentative
    questionnaire: CrmQuestionnaire
    documents: CrmDocuments
    last_request: CrmLastRequest | None = None


# --- ЕГРЮЛ / ЕГРИП ---

class EgrulStatus(BaseModel):
    code: Literal["active", "liquidating", "bankruptcy"]
    text: str


class EgrulAddress(BaseModel):
    region_code: Count
    region: str
    mass_registration: bool


class EgrulDirector(BaseModel):
    name: str
    disqualified: bool


class EgrulResponse(BaseModel):
    inn: str
    ogrn: str
    kind: Literal["ul", "ip"]
    name: str
    status: EgrulStatus
    liquidation_in_progress: bool
    registered_at: str
    okved_main: str
    okved_section: str
    address: EgrulAddress
    director: EgrulDirector
    founders_count: Count


# --- ФНС ---

class FnsAmount(BaseModel):
    has: bool
    amount: Money


class FnsStatements(BaseModel):
    year: int
    revenue: Money
    net_profit: Finite  # убыток допустим
    net_margin: Finite | None
    total_assets: Money | None
    equity: Finite | None  # отрицательный капитал допустим и не обрезается
    liabilities: Money | None
    debt_ratio: Money | None
    equity_ratio: Finite | None
    roa: Finite | None
    current_ratio: Money | None


class FnsResponse(BaseModel):
    inn: str
    employees: Count
    tax_debt: FnsAmount
    tax_offence: FnsAmount
    account_suspended: bool
    statements: FnsStatements


# --- Суды и Федресурс ---

class CourtsArbitration(BaseModel):
    cases: Count
    amount: Money


class CourtsBankruptcy(BaseModel):
    case: bool


class CourtsResponse(BaseModel):
    inn: str
    arbitration: CourtsArbitration
    bankruptcy: CourtsBankruptcy


# --- Обороты по счёту ---

class AbsMonth(BaseModel):
    month: Month
    credit: Money
    debit: Money


class AbsTurnoverResponse(BaseModel):
    inn: str
    account: str
    months: list[AbsMonth]


# --- Бюро кредитных историй ---

class BkiSummary(BaseModel):
    obligations: Count
    total_balance: Money
    monthly_payment: Money
    dpd30_count: Count
    dpd90_count: Count
    max_dpd: Count
    current_overdue: bool
    inquiries_30d: Count
    thin_file: bool


class BkiObligation(BaseModel):
    type: str
    original_amount: Money
    balance: Money
    monthly_payment: Money
    months_left: Count
    open_date: str


class BkiResponse(BaseModel):
    report_id: str
    inn: str
    consent_id: str
    summary: BkiSummary
    obligations: list[BkiObligation]


MODELS = {"crm": CrmProfile, "egrul": EgrulResponse, "fns": FnsResponse, "courts": CourtsResponse,
          "abs_turnover": AbsTurnoverResponse, "bki": BkiResponse}
