"""Контракты ответов источников данных.

Это то, что вернули бы реальные системы банка и госсервисы, упрощённое до нужных кредитному
процессу полей. Мок и настоящий адаптер обязаны отдавать одну и ту же форму: остальной код
(конвейер, признаки, карточка сотрудника) знает только эти модели.
"""
from typing import Literal, Protocol
from pydantic import BaseModel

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
    declared_revenue: float


class CrmLastRequest(BaseModel):
    product_id: str
    amount: float
    term_months: int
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
    region_code: int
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
    founders_count: int


# --- ФНС ---

class FnsAmount(BaseModel):
    has: bool
    amount: float


class FnsStatements(BaseModel):
    year: int
    revenue: float
    net_profit: float
    net_margin: float | None
    total_assets: float | None
    equity: float | None
    liabilities: float | None
    debt_ratio: float | None
    equity_ratio: float | None
    roa: float | None
    current_ratio: float | None


class FnsResponse(BaseModel):
    inn: str
    employees: int
    tax_debt: FnsAmount
    tax_offence: FnsAmount
    account_suspended: bool
    statements: FnsStatements


# --- Суды и Федресурс ---

class CourtsArbitration(BaseModel):
    cases: int
    amount: float


class CourtsBankruptcy(BaseModel):
    case: bool


class CourtsResponse(BaseModel):
    inn: str
    arbitration: CourtsArbitration
    bankruptcy: CourtsBankruptcy


# --- Обороты по счёту ---

class AbsMonth(BaseModel):
    month: str
    credit: float
    debit: float


class AbsTurnoverResponse(BaseModel):
    inn: str
    account: str
    months: list[AbsMonth]


# --- Бюро кредитных историй ---

class BkiSummary(BaseModel):
    obligations: int
    total_balance: float
    monthly_payment: float
    dpd30_count: int
    dpd90_count: int
    max_dpd: int
    current_overdue: bool
    inquiries_30d: int
    thin_file: bool


class BkiObligation(BaseModel):
    type: str
    original_amount: float
    balance: float
    monthly_payment: float
    months_left: int
    open_date: str


class BkiResponse(BaseModel):
    report_id: str
    inn: str
    consent_id: str
    summary: BkiSummary
    obligations: list[BkiObligation]


MODELS = {"crm": CrmProfile, "egrul": EgrulResponse, "fns": FnsResponse, "courts": CourtsResponse,
          "abs_turnover": AbsTurnoverResponse, "bki": BkiResponse}
