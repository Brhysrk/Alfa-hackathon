"""Предварительный лимит по оборотам: «вам доступно до X ₽» ещё до заявки.

Считается только по оборотам счёта в банке, собственным обязательствам клиента перед банком и политике
(нагрузка и покрытие потоком, см. capacity.py). Реестры и БКИ не запрашиваются (у клиента ещё нет согласия),
поэтому цифра ориентировочная, а решение банк принимает по заявке.
"""
from datetime import date
from decimal import Decimal
from .capacity import capacity
from .catalog import annuity, money

BASIS = ("Ориентировочно, по оборотам и денежному потоку счёта за 12 месяцев: "
         "без проверки в реестрах и бюро кредитных историй")
REFERENCE_TERM = 24


def business_age_months(registered_at, on_date):
    """Возраст бизнеса в месяцах так же, как его считают признаки скоринга и правила: дни / 365,25 * 12."""
    return (date.fromisoformat(on_date) - date.fromisoformat(registered_at)).days / 365.25 * 12


def reference_term(product):
    return min(max(REFERENCE_TERM, product["min_term_months"]), product["max_term_months"])


def preapproved(products, catalog, registered_at, turnover, policy, on_date, internal_payment=0):
    credit = sum(Decimal(str(m["credit"])) for m in turnover["months"])
    debit = sum(Decimal(str(m["debit"])) for m in turnover["months"])
    cap = capacity(policy, {"monthly_revenue": credit / 12, "net_monthly_cashflow": (credit - debit) / 12,
                            "bki_monthly_payment": internal_payment})
    available = cap["available"]
    age = business_age_months(registered_at, on_date)
    offers = []
    for product in products:
        rate, term = catalog.rate(product["id"]), reference_term(product)
        lowest, highest = Decimal(product["min_amount"]), Decimal(product["max_amount"])
        amount = reason = None
        if age < product["min_business_age_months"]:
            reason = f"Бизнес работает меньше {product['min_business_age_months']} мес."
        elif credit < Decimal(product["min_annual_revenue"]):
            reason = "Оборот по счёту за год ниже минимума продукта"
        else:
            monthly = rate / 12
            amount = min(available * (1 - (1 + monthly) ** -term) / monthly, highest) // 1000 * 1000
            while amount >= lowest and annuity(amount, rate, term) > available:
                amount -= 1000
            if amount < lowest:
                amount, reason = None, "Оборотов недостаточно для минимальной суммы продукта"
        offers.append({"product_id": product["id"], "name": product["name"], "eligible": amount is not None,
                       "available_amount": money(amount) if amount is not None else None,
                       "reference_term_months": term, "rate_from": product["rate_from"], "reason": reason, "basis": BASIS})
    return offers
