"""Ответы источников -> таблицы для ml/scoring/features.build_features.

build_features написан под плоские таблицы (companies, financials, bki, checks, turnover, applications).
Здесь они собираются из снимка заявки: каждая колонка берётся из того источника, который за неё отвечает.
"""
import pandas as pd

CHECK_FLAGS = ("has_tax_debt", "has_tax_offence", "in_liquidation", "bankruptcy_case", "director_disqualified",
               "mass_address", "account_suspended")
STATEMENT_COLUMNS = ("net_margin", "equity_ratio", "current_ratio")


def build_tables(snapshot, application, info, other_obligations=0.0):
    """application: словарь строки заявки для build_features; info: данные клиента из дозапроса.

    other_obligations: собственные принятые и выданные кредиты клиента в этом банке. Они прибавляются к платежам БКИ,
    поэтому признак PTI и допустимая нагрузка видят все обязательства заёмщика.
    """
    crm, egrul, fns = snapshot.get("crm"), snapshot.get("egrul"), snapshot.get("fns")
    courts, absr, bki = snapshot.get("courts"), snapshot.get("abs_turnover"), snapshot.get("bki")
    inn = application["inn"]
    declared = float(info["declared_revenue"]) if "declared_revenue" in info else crm.questionnaire.declared_revenue
    documents = {
        "has_bank_statement": info.get("has_bank_statement", crm.documents.has_bank_statement),
        "has_financial_statements": info.get("has_financial_statements", crm.documents.has_financial_statements)}

    companies = pd.DataFrame([{
        "inn": inn, "name": egrul.name, "legal_form": crm.company.legal_form, "reg_date": egrul.registered_at,
        "okved_section": egrul.okved_section, "employees": fns.employees, "mass_address": egrul.address.mass_registration}])
    st = fns.statements
    financials = pd.DataFrame([{"inn": inn, "revenue": st.revenue, "declared_revenue": declared,
                                **{c: getattr(st, c) for c in STATEMENT_COLUMNS}}]).astype(
        {"revenue": float, "declared_revenue": float, **{c: float for c in STATEMENT_COLUMNS}})
    s = bki.summary
    bki_table = pd.DataFrame([{
        "inn": inn, "thin_file": s.thin_file, "n_obligations": s.obligations, "bki_total_balance": s.total_balance,
        "bki_monthly_payment": s.monthly_payment + other_obligations, "dpd30_count": s.dpd30_count, "dpd90_count": s.dpd90_count,
        "max_dpd": s.max_dpd, "current_overdue": s.current_overdue, "inquiries_30d": s.inquiries_30d}])
    checks = pd.DataFrame([{
        "inn": inn, "has_tax_debt": fns.tax_debt.has, "tax_debt_amount": fns.tax_debt.amount,
        "has_tax_offence": fns.tax_offence.has, "arbitration_cases": courts.arbitration.cases,
        "in_liquidation": egrul.liquidation_in_progress, "bankruptcy_case": courts.bankruptcy.case,
        "director_disqualified": egrul.director.disqualified, "mass_address": egrul.address.mass_registration,
        "account_suspended": fns.account_suspended}])
    turnover = pd.DataFrame([{"inn": inn, "month": m.month, "credit_turnover": m.credit, "debit_turnover": m.debit}
                             for m in absr.months])
    applications = pd.DataFrame([{**application, **documents}])
    return {"companies": companies, "financials": financials, "bki": bki_table, "checks": checks,
            "turnover": turnover, "applications": applications}, documents
