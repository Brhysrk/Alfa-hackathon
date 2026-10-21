from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    inn: str
    product_id: str = Field(min_length=1, max_length=40)
    amount: Amount
    term_months: int = Field(strict=True, ge=1, le=120)
    purpose: str = Field(min_length=1, max_length=500)
    _inn = field_validator("inn")(valid_inn)


class ApplicationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    inn: str | None = None
    product_id: str | None = Field(default=None, min_length=1, max_length=40)
    amount: Amount | None = None
    term_months: int | None = Field(default=None, strict=True, ge=1, le=120)
    purpose: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("inn")
    @classmethod
    def check_inn(cls, v):
        return valid_inn(v) if v is not None else v


class Login(BaseModel):
    username: str
    password: str


class EventOut(BaseModel):
    status: str
    created_at: datetime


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


class AdditionalInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    has_bank_statement: bool | None = Field(default=None, strict=True)
    has_financial_statements: bool | None = Field(default=None, strict=True)
    declared_revenue: Annotated[Decimal, Field(gt=0, le=1_000_000_000_000, decimal_places=2)] | None = None


class Sign(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=4, max_length=4)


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
