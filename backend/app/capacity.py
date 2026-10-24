"""Допустимый платёж по новому кредиту: два независимых ограничения, действует более строгое.

1. Нагрузка (PTI): все платежи по кредитам, включая новый, не больше `pti_cap` среднемесячных поступлений на счёт.
2. Денежный поток: чистый поток по счёту, делённый на требуемый запас покрытия `cashflow_cover_min`, должен
   покрывать все платежи, включая новый.

`net_monthly_cashflow` здесь равен (поступления - списания по счёту) / 12. Это **приближение** доступного потока,
а не полноценный CFADS: в нём не разделены операционные и финансовые поступления, налоги и инвестиции, а списания
в синтетических данных не содержат платежей по кредитам. Требуемый запас покрытия задан политикой как явное
допущение демо (см. docs/decision-policy.md), а не подогнан под демо-персонажей.

Обязательства (`bki_monthly_payment` в признаках) — это платежи по кредитам в других организациях по БКИ
плюс собственные принятые и выданные кредиты клиента в этом банке (portfolio.py).
"""
from decimal import Decimal


def capacity(policy, features):
    """Доступный платёж и какое ограничение сработало. Все суммы Decimal."""
    obligations = Decimal(str(features["bki_monthly_payment"]))
    pti = Decimal(str(policy["pti_cap"])) * Decimal(str(features["monthly_revenue"])) - obligations
    flow = features.get("net_monthly_cashflow")
    result = {"pti_available": pti, "cashflow_available": None, "obligations": obligations,
              "cover_min": policy["cashflow_cover_min"], "binding": "pti"}
    if flow is None:  # оценка прежней версии без данных о потоке
        result["available"] = pti
        return result
    cashflow = Decimal(str(flow)) / Decimal(str(policy["cashflow_cover_min"])) - obligations
    result["cashflow_available"] = cashflow
    result["available"] = min(pti, cashflow)
    result["binding"] = "cashflow" if cashflow < pti else "pti"
    return result


def coverage(features, payment):
    """Фактическое покрытие всех платежей чистым потоком (None, если потока нет в признаках)."""
    flow = features.get("net_monthly_cashflow")
    total = Decimal(str(features["bki_monthly_payment"])) + Decimal(str(payment))
    if flow is None or total <= 0:
        return None
    return float(Decimal(str(flow)) / total)


def explain(cap, shortage=False):
    """Причина для клиента и сотрудника: какое ограничение определило сумму."""
    if cap["binding"] == "cashflow":
        base = (f"Денежный поток по счёту (поступления минус списания) с запасом покрытия {str(cap['cover_min']).replace('.', ',')} "
                "не позволяет принять такой платёж")
    else:
        base = "Запрошенный платёж превышает допустимую долю оборота"
    return base + ("; даже минимальная сумма продукта не проходит" if shortage else "; предлагаем меньшую сумму")
