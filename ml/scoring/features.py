"""Признаки для скоркарты из «наблюдаемых банком» таблиц.

Источники ровно те, что будут у бэкенда: карточка компании (ЕГРЮЛ-мок), отчётность, выписка по счёту,
БКИ, внешние проверки (ФНС-мок) и сама заявка. Скрытые поля генератора (z, pd_true) не используются.

Одинаково работает для обучения (все заявки) и для одной заявки в сервисе (таблицы из одной строки).
"""
from pathlib import Path

import numpy as np
import pandas as pd

SYN = Path(__file__).resolve().parents[1] / "data" / "synthetic"

# стоп-факторы проверяются правилами ДО скоринга, в скоркарту не входят
STOP_FACTORS = ["in_liquidation", "bankruptcy_case", "director_disqualified", "mass_address", "account_suspended"]

# человекочитаемые названия признаков (для таблицы баллов и reason codes)
LABELS = {
    "business_age_years": "Возраст бизнеса, лет",
    "log_revenue_12m": "Оборот по счёту за 12 мес",
    "turnover_cv": "Нестабильность оборотов (коэф. вариации)",
    "turnover_trend": "Динамика оборотов (посл. 3 мес / первые 3 мес)",
    "account_margin": "Чистый приток по счёту, доля оборота",
    "net_margin": "Чистая маржа по отчётности",
    "equity_ratio": "Доля собственного капитала",
    "current_ratio": "Текущая ликвидность",
    "bki_debt_to_revenue": "Долг в БКИ / годовой оборот",
    "pti": "Платежи по кредитам (с новым) / месячный оборот",
    "loan_to_revenue": "Сумма заявки / годовой оборот",
    "term_m": "Срок кредита, мес",
    "dpd30_count": "Просрочки 30+ дней (число случаев)",
    "max_dpd": "Максимальная просрочка, дней",
    "current_overdue": "Текущая просрочка",
    "thin_file": "Нет кредитной истории",
    "inquiries_30d": "Запросы КИ за 30 дней",
    "tax_debt_amount": "Налоговая недоимка",
    "has_tax_offence": "Налоговые штрафы",
    "arbitration_cases": "Арбитраж (ответчик), дел",
    "log_employees": "Число сотрудников",
    "declared_revenue_gap": "Расхождение заявленной и фактической выручки (|ln|)",
    "okved_section": "Отрасль (раздел ОКВЭД)",
    "legal_form": "Форма (ИП / ООО)",
    "product_id": "Продукт",
}

# короткие причины для клиента/сотрудника (что ухудшило оценку)
REASONS = {
    "business_age_years": "Небольшой срок работы бизнеса",
    "log_revenue_12m": "Небольшой оборот по счёту",
    "turnover_cv": "Нестабильные поступления на счёт",
    "turnover_trend": "Снижение оборотов",
    "account_margin": "Низкий чистый приток денег по счёту",
    "net_margin": "Низкая рентабельность",
    "equity_ratio": "Высокая доля заёмных средств",
    "current_ratio": "Низкая ликвидность",
    "bki_debt_to_revenue": "Высокая текущая задолженность по кредитам",
    "pti": "Высокая нагрузка платежами относительно оборота",
    "loan_to_revenue": "Запрошенная сумма велика относительно оборота",
    "term_m": "Срок кредита",
    "dpd30_count": "Были просрочки по кредитам",
    "max_dpd": "Длительная просрочка в прошлом",
    "current_overdue": "Есть текущая просрочка",
    "thin_file": "Нет кредитной истории",
    "inquiries_30d": "Много обращений за кредитами за последний месяц",
    "tax_debt_amount": "Есть налоговая задолженность",
    "has_tax_offence": "Были налоговые штрафы",
    "arbitration_cases": "Есть арбитражные дела в качестве ответчика",
    "log_employees": "Небольшой штат",
    "declared_revenue_gap": "Заявленная выручка не совпадает с оборотами",
    "okved_section": "Отрасль с повышенным риском",
    "legal_form": "Организационно-правовая форма",
    "product_id": "Выбранный продукт",
}

# причина, если признак не удалось посчитать (бин «нет данных» хуже среднего)
MISSING_REASONS = {
    "net_margin": "Нет бухгалтерской отчётности", "equity_ratio": "Нет бухгалтерской отчётности",
    "current_ratio": "Нет бухгалтерской отчётности", "log_revenue_12m": "Нет выписки по счёту",
    "turnover_cv": "Нет выписки по счёту", "turnover_trend": "Нет выписки по счёту",
    "account_margin": "Нет выписки по счёту", "declared_revenue_gap": "Нет выписки по счёту",
}

CATEGORICAL = ["okved_section", "legal_form", "product_id"]


def load_tables(path=SYN):
    rd = lambda name: pd.read_csv(path / f"{name}.csv", dtype={"inn": str, "applicant_inn_input": str})  # noqa: E731
    return {
        "companies": rd("companies"), "applications": rd("applications"), "financials": rd("financials"),
        "bki": rd("bki_summary"), "checks": rd("external_checks"), "turnover": rd("account_turnover_monthly"),
    }


def turnover_features(turnover):
    t = turnover.sort_values(["inn", "month"])
    g = t.groupby("inn")
    credit = g["credit_turnover"]
    out = pd.DataFrame({
        "revenue_12m": credit.sum(),
        "turnover_cv": credit.std(ddof=0) / credit.mean(),
        "account_margin": 1 - g["debit_turnover"].sum() / credit.sum(),
        "turnover_trend": g["credit_turnover"].apply(lambda s: s.iloc[-3:].mean() / max(s.iloc[:3].mean(), 1.0)),
        "n_months": credit.size(),
    })
    return out.reset_index()


def build_features(tables):
    """Возвращает DataFrame: application_id, inn, app_date, признаки, флаги стоп-факторов."""
    app = tables["applications"].copy()
    df = (app.merge(tables["companies"], on="inn", how="left", suffixes=("", "_c"))
              .merge(tables["financials"].drop(columns=["turnover_cv"], errors="ignore"), on="inn", how="left", suffixes=("", "_f"))
              .merge(tables["bki"], on="inn", how="left")
              .merge(tables["checks"], on="inn", how="left", suffixes=("", "_x"))
              .merge(turnover_features(tables["turnover"]), on="inn", how="left"))
    app_date = pd.to_datetime(df["app_date"])
    f = pd.DataFrame({"application_id": df["application_id"], "inn": df["inn"], "app_date": app_date})
    rev = df["revenue_12m"].where(df["revenue_12m"] > 0)
    f["business_age_years"] = (app_date - pd.to_datetime(df["reg_date"])).dt.days / 365.25
    f["log_revenue_12m"] = np.log(rev)
    f["turnover_cv"] = df["turnover_cv"]
    f["turnover_trend"] = df["turnover_trend"]
    f["account_margin"] = df["account_margin"]
    # без выписки обороты неизвестны -> пропуск (отдельный бин)
    no_stmt = ~df["has_bank_statement"].astype(bool)
    for c in ("log_revenue_12m", "turnover_cv", "turnover_trend", "account_margin"):
        f.loc[no_stmt, c] = np.nan
    rev_base = rev.where(~no_stmt, df["declared_revenue"])
    f["net_margin"] = df["net_margin"].where(df["has_financial_statements"].astype(bool))
    f["equity_ratio"] = df["equity_ratio"]
    f["current_ratio"] = df["current_ratio"]
    f["bki_debt_to_revenue"] = df["bki_total_balance"] / rev_base
    f["pti"] = (df["bki_monthly_payment"] + df["new_payment"]) / (rev_base / 12)
    f["loan_to_revenue"] = df["amount"] / rev_base
    f["term_m"] = df["term_m"]
    f["dpd30_count"] = df["dpd30_count"]
    f["max_dpd"] = df["max_dpd"]
    f["current_overdue"] = df["current_overdue"].astype(float)
    f["thin_file"] = df["thin_file"].astype(float)
    f["inquiries_30d"] = df["inquiries_30d"]
    f["tax_debt_amount"] = df["tax_debt_amount"]
    f["has_tax_offence"] = df["has_tax_offence"].astype(float)
    f["arbitration_cases"] = df["arbitration_cases"]
    f["log_employees"] = np.log1p(df["employees"])
    f["declared_revenue_gap"] = np.abs(np.log(df["declared_revenue"] / rev)).where(~no_stmt)
    f["okved_section"] = df["okved_section"]
    f["legal_form"] = df["legal_form"]
    f["product_id"] = df["product_id"]
    for c in STOP_FACTORS:
        f[c] = df[c].astype(bool)
    f["stop_factor"] = f[STOP_FACTORS].any(axis=1)
    return f


FEATURES = [c for c in LABELS]
