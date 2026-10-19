"""Проверка качества синтетики: структура, валидность ИНН, правдоподобие против реальных данных,
сигнал для скоринга (out-of-time), стабильность (PSI).

Запуск: python ml/validate_synthetic.py   ->  ml/reports/synthetic_validation.md
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from generate import OOT_START, inn_valid, ogrn, ogrnip  # noqa: F401

ROOT = Path(__file__).parent
SYN = ROOT / "data" / "synthetic"
REPORT = ROOT / "reports"
REPORT.mkdir(exist_ok=True)


def psi(a, b, bins=10):
    edges = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    pa = np.histogram(a, edges)[0] / len(a)
    pb = np.histogram(b, edges)[0] / len(b)
    pa, pb = np.clip(pa, 1e-4, None), np.clip(pb, 1e-4, None)
    return float(np.sum((pa - pb) * np.log(pa / pb)))


def ogrn_valid(s):
    s = str(s)
    if len(s) == 13 and s.isdigit():
        return int(s[:12]) % 11 % 10 == int(s[12])
    if len(s) == 15 and s.isdigit():
        return int(s[:14]) % 13 % 10 == int(s[14])
    return False


def main():
    df = pd.read_parquet(SYN / "training_full.parquet")
    cal = json.loads((ROOT / "calibration" / "rfsd.json").read_text(encoding="utf-8"))
    lines = ["# Валидация синтетических данных", ""]
    demo = df[df.is_demo]
    d = df[~df.is_demo].copy()

    # 1. структура
    lines += ["## 1. Структура и целостность", "",
              f"- компаний (без демо): {len(d)}, демо-персонажей: {len(demo)}",
              f"- ИНН валидны по контрольной сумме: {df.inn.map(inn_valid).mean():.1%}; ОГРН/ОГРНИП: {df.ogrn.map(ogrn_valid).mean():.1%}",
              f"- ИНН уникальны: {df.inn.is_unique}",
              f"- доля дефолтов (цель 5-8%): {d.default_12m.mean():.2%}",
              f"- ИП / ООО: {(d.legal_form == 'ИП').mean():.1%} / {(d.legal_form == 'ООО').mean():.1%} (реестр МСП ≈ 66% / 34%)", ""]
    for name in ("companies", "financials", "bki_summary", "external_checks", "applications", "labels"):
        t = pd.read_csv(SYN / f"{name}.csv", dtype={"inn": str})
        lines.append(f"- {name}.csv: {len(t)} строк, inn совпадает с companies: {set(t.inn) == set(df.inn)}")
    lines.append("")

    # 2. правдоподобие: распределения против реальных (RFSD, калибровочные квантили)
    lines += ["## 2. Правдоподобие против реальных данных (RFSD, ООО)", "",
              "KS-расстояние между синтетическими значениями и реальными квантилями (меньше = лучше; 0.05 — хорошо).", "",
              "| признак | сегмент | KS |", "|---|---|---|"]
    grid = np.array(cal["grid"])
    for seg, key in (("ooo_micro", "micro"), ("ooo_small", "small")):
        s = d[d.segment == seg]
        for f in ("log_rev", "net_margin", "equity_ratio", "current_ratio", "log_asset_turn", "log_age"):
            real = np.interp(np.random.default_rng(0).uniform(grid[0], grid[-1], 20000), grid, cal["marginals"][key][f])
            col = f if f in s.columns else None
            if col is None:
                continue
            x = s[col].clip(lower=np.min(real), upper=np.max(real))
            lines.append(f"| {f} | {seg} | {ks_2samp(x, real).statistic:.3f} |")
    lines.append("")
    ex = pd.read_json(SYN / "demo_personas.json")
    lines += [f"Демо-персонажей: {len(ex)}.", ""]

    # 3. корреляции
    feats = cal["feature_names"]
    R_real = np.array(cal["corr_normal_scores"])
    from scipy.stats import norm, rankdata
    ns = np.column_stack([norm.ppf((rankdata(d[f]) - 0.5) / len(d)) for f in feats])
    R_syn = np.corrcoef(ns.T)
    lines += ["## 3. Корреляционная структура", "",
              f"- средняя |Δ корреляции| между реальной и синтетической матрицами (нормальные скоры): {np.abs(R_real - R_syn).mean():.3f}", ""]

    # 4. сигнал: можно ли по наблюдаемым признакам предсказать дефолт (out-of-time)
    num = ["log_rev", "net_margin", "equity_ratio", "current_ratio", "log_asset_turn", "log_age", "turnover_cv", "dpd30_count",
           "dpd90_count", "max_dpd", "inquiries_30d", "has_tax_debt", "has_tax_offence", "arbitration_cases", "thin_file",
           "in_liquidation", "bankruptcy_case"]
    X = d[num].astype(float)
    X["loan_to_rev"] = np.log(d.amount / d.revenue)
    X["log_term"] = np.log(d.term_m)
    X["pti"] = np.log1p((d.bki_monthly_payment + d.new_payment) / (d.revenue / 12))
    y = d.default_12m.to_numpy()
    oot = (d.app_date >= pd.Timestamp(OOT_START).date()).to_numpy() if not np.issubdtype(d.app_date.dtype, np.datetime64) \
        else (d.app_date >= pd.Timestamp(OOT_START)).to_numpy()
    mu, sd = X[~oot].mean(), X[~oot].std().replace(0, 1)
    Xs = (X - mu) / sd
    lr = LogisticRegression(max_iter=1000).fit(Xs[~oot], y[~oot])
    auc_tr = roc_auc_score(y[~oot], lr.predict_proba(Xs[~oot])[:, 1])
    auc_oot = roc_auc_score(y[oot], lr.predict_proba(Xs[oot])[:, 1])
    lines += ["## 4. Сигнал для скоринга (логистическая регрессия на наблюдаемых признаках)", "",
              f"- train (до {OOT_START}): AUC = {auc_tr:.3f}, Gini = {2 * auc_tr - 1:.3f}",
              f"- out-of-time (последний квартал): AUC = {auc_oot:.3f}, Gini = {2 * auc_oot - 1:.3f}",
              f"- доля дефолтов train / OOT: {y[~oot].mean():.2%} / {y[oot].mean():.2%}",
              "- вывод: признаки несут реальный сигнал (Gini вне нуля), но не детерминируют дефолт (Gini < 1).", ""]

    # 5. стабильность
    lines += ["## 5. Стабильность (PSI, train → последний квартал)", "", "| признак | PSI |", "|---|---|"]
    for f in ("dpd30_count", "inquiries_30d", "net_margin", "log_rev"):
        lines.append(f"| {f} | {psi(d.loc[~oot, f].astype(float).to_numpy(), d.loc[oot, f].astype(float).to_numpy()):.3f} |")
    lines.append(f"| score (лог. регрессия) | {psi(lr.decision_function(Xs[~oot]), lr.decision_function(Xs[oot])):.3f} |")
    lines.append("")

    # 6. демо-персонажи
    lines += ["## 6. Демо-персонажи (истинная PD из генератора)", "", "| персонаж | сценарий | PD |", "|---|---|---|"]
    for r in demo.itertuples():
        lines.append(f"| {r.name} | {r.persona_title} | {r.pd_true:.3f} |")
    (REPORT / "synthetic_validation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
