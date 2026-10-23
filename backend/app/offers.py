"""Предварительный лимит по оборотам: «вам доступно до X ₽» ещё до заявки.

Считается только по оборотам счёта в банке и политике нагрузки. Реестры и БКИ не запрашиваются
(у клиента ещё нет согласия), поэтому цифра ориентировочная, а решение банк принимает по заявке.
"""
from decimal import Decimal
from .catalog import annuity, money

BASIS = "Ориентировочно, по оборотам за 12 месяцев: без проверки в реестрах и бюро кредитных историй"
REFERENCE_TERM = 24


def months_between(start, end):
    (y1, m1), (y2, m2) = (int(start[:4]), int(start[5:7])), (int(end[:4]), int(end[5:7]))
    return (y2 - y1) * 12 + m2 - m1


def reference_term(product):
    return min(max(REFERENCE_TERM, product["min_term_months"]), product["max_term_months"])


def preapproved(products, catalog, registered_at, turnover, pti_cap, on_date):
    credit = sum(Decimal(str(m["credit"])) for m in turnover["months"])
    available = Decimal(str(pti_cap)) * credit / 12
    age = months_between(registered_at, on_date)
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
