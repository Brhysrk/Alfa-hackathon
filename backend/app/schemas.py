from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Amount = Annotated[Decimal, Field(gt=0, le=100_000_000, max_digits=16, decimal_places=2)]


def valid_inn(value):
    if not value.isascii() or not value.isdigit() or len(value) not in (10, 12):
        raise ValueError("ИНН должен содержать 10 или 12 цифр")
    digits = list(map(int, value))
    def checksum(weights):
        return sum(a * b for a, b in zip(digits, weights)) % 11 % 10
    if len(value) == 10:
        valid = checksum([2,4,10,3,5,9,4,6,8]) == digits[9]
    else:
        valid = (checksum([7,2,4,10,3,5,9,4,6,8]) == digits[10]
                 and checksum([3,7,2,4,10,3,5,9,4,6,8]) == digits[11])
    if not valid:
        raise ValueError("Некорректная контрольная сумма ИНН")
    return value


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # Компания определяется входом клиента. ИНН можно передать только свой, чужой даёт 403.
    inn: str | None = None
    product_id: str = Field(min_length=1, max_length=40)
    amount: Amount
    term_months: int = Field(strict=True, ge=1, le=120)
    purpose: str = Field(min_length=1, max_length=500)

    @field_validator("inn")
    @classmethod
    def check_inn(cls, v):
        return valid_inn(v) if v is not None else v


class ApplicationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product_id: str | None = Field(default=None, min_length=1, max_length=40)
    amount: Amount | None = None
    term_months: int | None = Field(default=None, strict=True, ge=1, le=120)
    purpose: str | None = Field(default=None, min_length=1, max_length=500)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: str


class LoginOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int
    role: Literal["client", "bank"]


class EventOut(BaseModel):
    status: str
    created_at: datetime


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent_bki: bool = Field(default=False, strict=True)


class StepOut(BaseModel):
    step: str
    status: Literal["ok", "failed"]
    text: str
    started_at: datetime
    finished_at: datetime


class BankStepOut(StepOut):
    details: dict


class ApplicationOut(BaseModel):
    id: str
    owner_id: str
    inn: str
    product_id: str
    amount: str
    term_months: int
    purpose: str
    status: str
    created_at: datetime
    scoring: dict | None
    decision: dict | None
    next_action: str
    events: list[EventOut]
    info_request: dict | None = None
    signing_code: str | None = None
    consent_required: bool = False
    recalculation_required: bool = False
    steps: list[StepOut] = []


class AdditionalInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Нужен только старым заявкам без согласия на запрос в БКИ.
    consent_bki: bool | None = Field(default=None, strict=True)
    has_bank_statement: bool | None = Field(default=None, strict=True)
    has_financial_statements: bool | None = Field(default=None, strict=True)
    declared_revenue: Annotated[Decimal, Field(gt=0, le=1_000_000_000_000, decimal_places=2)] | None = None


class Sign(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=4, max_length=4)


Text = Annotated[str, Field(min_length=1, max_length=500)]


class InfoField(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key: Literal["has_bank_statement", "has_financial_statements", "declared_revenue"]
    label: Text
    type: Literal["boolean", "number"]
    required: Literal[True] = True

    @model_validator(mode="after")
    def matching_type(self):
        expected = "number" if self.key == "declared_revenue" else "boolean"
        if self.type != expected:
            raise ValueError("Тип поля не соответствует ключу дозапроса")
        return self


class InfoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: Text
    fields: list[InfoField] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def unique_fields(self):
        if len({f.key for f in self.fields}) != len(self.fields):
            raise ValueError("Ключи дозапроса не должны повторяться")
        return self


class BankDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    outcome: Literal["approved", "counter_offer", "info_requested", "rejected"]
    reasons: list[Text] = Field(min_length=1, max_length=10)
    comment: str = Field(min_length=1, max_length=2000)
    next_steps: Text | None = None
    approved_amount: Amount | None = None
    term_months: int | None = Field(default=None, strict=True, ge=1, le=120)
    rate: Annotated[Decimal, Field(gt=0, le=100, decimal_places=4)] | None = None
    info_request: InfoRequest | None = None
    # Основание для одобрения заявки вне популяции модели (массовый адрес): сохраняется в аудите решения.
    population_exception: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def outcome_fields(self):
        terms = (self.approved_amount, self.term_months, self.rate)
        if self.population_exception and self.outcome not in ("approved", "counter_offer"):
            raise ValueError("Основание исключения указывается только при одобрении или встречном предложении")
        if self.outcome in ("approved", "counter_offer"):
            if any(v is None for v in terms) or self.info_request is not None:
                raise ValueError("Предложение требует сумму, срок и ставку, без дозапроса")
        elif any(v is not None for v in terms):
            raise ValueError("Условия кредита допустимы только для предложения")
        if (self.outcome == "info_requested") != (self.info_request is not None):
            raise ValueError("info_request обязателен только при info_requested")
        return self


class BankQueueItem(BaseModel):
    id: str
    client_name: str
    inn: str
    product_id: str
    amount: str
    term_months: int
    status: str
    grade: str | None
    created_at: datetime
    updated_at: datetime


class BankReviewOut(BaseModel):
    employee_id: str
    comment: str
    outcome: str
    evaluation_id: int
    created_at: datetime


class BankApplicationOut(ApplicationOut):
    updated_at: datetime
    client: dict
    enrichment: dict
    reviews: list[BankReviewOut]
    steps: list[BankStepOut] = []
    sources: list[dict] = []
    consents: list[dict] = []


class MeCompany(BaseModel):
    client_id: str
    inn: str
    name: str
    legal_form: str
    registered_at: str
    okved_main: str
    representative: dict


class MeOut(BaseModel):
    login: str
    role: Literal["client", "bank"]
    company: MeCompany | None
    last_request: dict | None
    consents: dict


class OfferOut(BaseModel):
    product_id: str
    name: str
    eligible: bool
    available_amount: str | None
    reference_term_months: int
    rate_from: float
    reason: str | None
    basis: str
class AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[AssistantMessage] = Field(default_factory=list, max_length=20)

    @field_validator("messages")
    @classmethod
    def ends_with_question(cls, v):
        if v and v[-1].role != "user":
            raise ValueError("Последнее сообщение должно быть вопросом клиента")
        return v


class AssistantOut(BaseModel):
    answer: str
    source: Literal["llm", "fallback", "guard"]
    suggestions: list[str]
