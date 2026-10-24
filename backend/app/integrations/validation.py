"""Проверка ответов источников до того, как на них опирается решение.

Контракт гарантирует форму и знаки чисел, а здесь проверяется смысл: ответ относится именно к этой
компании и этому согласию, период обследуемый, данные не противоречат друг другу. Нарушение не «плохой
кредитный сигнал», а ошибка данных: ответ не попадает в снимок, и повтор запрашивает источник заново.

Допуски выбраны по измерению на всех 30 012 синтетических компаниях: строже нельзя, не сломав штатные данные
(суммы БКИ расходятся с детализацией у ~1% компаний, коэффициент капитала у отдельных строк до 0,041).
"""
from dataclasses import dataclass
from datetime import date

BKI_SUMS_TOLERANCE = 0.05
EQUITY_RATIO_TOLERANCE = 0.05
LIABILITIES_TOLERANCE = 0.01
MARGIN_TOLERANCE = 0.01
STATEMENT_MAX_AGE_YEARS = 2


@dataclass(frozen=True)
class Context:
    owner: str
    inn: str
    consent_id: str | None
    as_of: date


def month_window(as_of):
    """Двенадцать завершённых календарных месяцев перед датой оценки: ['2025-10', ..., '2026-09']."""
    year, month = as_of.year, as_of.month
    window = []
    for _ in range(12):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        window.append(f"{year:04d}-{month:02d}")
    return sorted(window)


def _date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _close(left, right, tolerance):
    return abs(left - right) <= tolerance * max(abs(left), abs(right), 1.0)


def check_source(name, model, ctx):
    """Нарушения одного ответа. Пустой список означает, что ответ пригоден."""
    problems = []
    if name == "crm":
        if model.login != ctx.owner:
            problems.append("досье относится к другому логину")
        if model.company.inn != ctx.inn:
            problems.append("досье относится к другой компании")
        registered = _date(model.company.registered_at)
        if registered is None or registered > ctx.as_of:
            problems.append("дата регистрации в досье некорректна или в будущем")
        return problems
    if model.inn != ctx.inn:
        problems.append("ответ относится к другому ИНН")
    if name == "egrul":
        registered = _date(model.registered_at)
        if registered is None or registered > ctx.as_of:
            problems.append("дата регистрации некорректна или в будущем")
    elif name == "fns":
        st = model.statements
        if not ctx.as_of.year - STATEMENT_MAX_AGE_YEARS <= st.year <= ctx.as_of.year:
            problems.append(f"отчётность за {st.year} год не соответствует дате оценки")
        if st.total_assets is not None and st.equity_ratio is not None and st.total_assets <= 0:
            # Деление на нулевые активы не определено: любое число в коэффициенте было бы выдумкой, а не данными.
            problems.append("коэффициент капитала задан при нулевых активах")
        if st.total_assets is not None and st.equity is not None:
            if st.equity_ratio is not None and st.total_assets > 0 and \
                    abs(st.equity_ratio - st.equity / st.total_assets) > EQUITY_RATIO_TOLERANCE:
                problems.append("коэффициент капитала не сходится с балансом")
            if st.liabilities is not None and not _close(st.liabilities, st.total_assets - st.equity, LIABILITIES_TOLERANCE):
                problems.append("обязательства не сходятся с активами и капиталом")
        if st.net_margin is not None and st.revenue > 0 and abs(st.net_margin - st.net_profit / st.revenue) > MARGIN_TOLERANCE:
            problems.append("рентабельность не сходится с прибылью и выручкой")
    elif name == "abs_turnover":
        months = sorted(m.month for m in model.months)
        expected = month_window(ctx.as_of)
        if months != expected:
            problems.append(f"обороты должны охватывать 12 последовательных месяцев {expected[0]}…{expected[-1]}")
    elif name == "bki":
        if ctx.consent_id and model.consent_id != ctx.consent_id:
            problems.append("отчёт запрошен по другому согласию")
        s = model.summary
        if s.obligations != len(model.obligations):
            problems.append("число обязательств в сводке не совпадает с детализацией")
        if s.dpd90_count > s.dpd30_count:
            problems.append("просрочек от 90 дней больше, чем от 30 дней")
        # Сверка идёт и при пустой детализации: сумма пустого списка равна нулю, поэтому «нет обязательств» при
        # ненулевом остатке в сводке не может считаться чистой историей. На всех 30 012 компаниях таких ответов нет.
        balance = sum(o.balance for o in model.obligations)
        payment = sum(o.monthly_payment for o in model.obligations)
        if not _close(s.total_balance, balance, BKI_SUMS_TOLERANCE):
            problems.append("остаток в сводке не сходится с детализацией")
        if not _close(s.monthly_payment, payment, BKI_SUMS_TOLERANCE):
            problems.append("платёж в сводке не сходится с детализацией")
    return problems


def check_cross(models, ctx):
    """Противоречия между источниками: [(источник, описание)]. Нужны оба участника проверки."""
    egrul, courts = models.get("egrul"), models.get("courts")
    problems = []
    if egrul is not None:
        status, liquidation = egrul.status.code, egrul.liquidation_in_progress
        if status == "liquidating" and not liquidation:
            problems.append(("egrul", "статус «ликвидация» без признака ликвидации"))
        if liquidation and status == "active":
            problems.append(("egrul", "признак ликвидации при статусе «действует»"))
    if egrul is not None and courts is not None:
        if egrul.status.code == "bankruptcy" and not courts.bankruptcy.case:
            problems += [("egrul", "статус «банкротство» без дела о банкротстве"),
                         ("courts", "нет дела о банкротстве при статусе «банкротство» в ЕГРЮЛ")]
        if courts.bankruptcy.case and egrul.status.code != "bankruptcy":
            problems += [("courts", "дело о банкротстве при другом статусе в ЕГРЮЛ"),
                         ("egrul", "статус не отражает дело о банкротстве")]
    return problems
