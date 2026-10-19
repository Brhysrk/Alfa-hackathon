"""Обучение скоркарты: биннинг -> WoE -> отбор по IV -> логистическая регрессия -> баллы -> грейды -> валидация.

Запуск:  python ml/scoring/train_scorecard.py
Артефакты:
  ml/scoring/artifacts/scorecard.json   — модель (её читает scorer.py / сервис)
  ml/scoring/artifacts/scorecard_table.csv — таблица баллов для людей
  ml/reports/scorecard_report.md        — отчёт о качестве
"""
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).parent))
from binning import bin_labels, fit_categorical, fit_numeric, transform  # noqa: E402
from features import CATEGORICAL, FEATURES, LABELS, MISSING_REASONS, REASONS, SYN, build_features, load_tables  # noqa: E402
from scorer import Scorecard  # noqa: E402

HERE = Path(__file__).parent
ART = HERE / "artifacts"
REPORTS = HERE.parent / "reports"
OOT_START = pd.Timestamp("2025-04-01")
SEED = 42

# шкала (Siddiqi / optbinning / R scorecard): 600 баллов при шансах good:bad 50:1, PDO = 20
BASE_SCORE, BASE_ODDS, PDO = 600, 50, 20
FACTOR = PDO / math.log(2)
OFFSET = BASE_SCORE - FACTOR * math.log(BASE_ODDS)
PD_FLOOR = 0.0003                                   # Basel IRB: минимум 0.03%
# 7 грейдов (Basel IRB: не менее 7 разрядов для недефолтных заёмщиков)
GRADE_PD = [("A", "минимальный риск", 0.005), ("B", "низкий риск", 0.01), ("C", "умеренно низкий", 0.025),
            ("D", "умеренный", 0.05), ("E", "повышенный", 0.10), ("F", "высокий", 0.20), ("G", "очень высокий", 1.0)]

MIN_IV, MAX_CORR, MAX_FEATURES = 0.02, 0.6, 14
BINARY = {"current_overdue", "thin_file", "has_tax_offence"}
# ожидаемое направление риска (asc — риск растёт с ростом значения); None — определить по данным
DIRECTION = {"business_age_years": "desc", "log_revenue_12m": "desc", "turnover_cv": "asc", "account_margin": "desc",
             "net_margin": "desc", "equity_ratio": "desc", "current_ratio": "desc", "bki_debt_to_revenue": "asc",
             "pti": "asc", "loan_to_revenue": "asc", "dpd30_count": "asc", "max_dpd": "asc", "inquiries_30d": "asc",
             "tax_debt_amount": "asc", "arbitration_cases": "asc", "log_employees": "desc"}


def score_from_pd(p):
    return OFFSET + FACTOR * math.log((1 - p) / p)


def gini(y, s):
    return 2 * roc_auc_score(y, s) - 1


def ks(y, s):
    fpr, tpr, _ = roc_curve(y, s)
    return float(np.max(tpr - fpr))


def psi(a, b, edges):
    pa = np.histogram(a, edges)[0] / len(a)
    pb = np.histogram(b, edges)[0] / len(b)
    pa, pb = np.clip(pa, 1e-4, None), np.clip(pb, 1e-4, None)
    return float(np.sum((pa - pb) * np.log(pa / pb)))


def load_dataset():
    F = build_features(load_tables())
    labels = pd.read_csv(SYN / "labels.csv", dtype={"inn": str})[["inn", "default_12m"]]
    comp = pd.read_csv(SYN / "companies.csv", dtype={"inn": str})[["inn", "is_demo"]]
    F = F.merge(labels, on="inn").merge(comp, on="inn")
    return F


def fit_bins(train):
    specs = {}
    y = train["default_12m"].to_numpy()
    for f in FEATURES:
        if f in CATEGORICAL:
            specs[f] = fit_categorical(train[f], y)
        else:
            specs[f] = fit_numeric(train[f], y, direction=DIRECTION.get(f, "auto"))
    return specs


def woe_frame(df, specs, feats):
    return pd.DataFrame({f: transform(specs[f], df[f].tolist())[1] for f in feats}, index=df.index)


def select_features(train, specs):
    y = train["default_12m"].to_numpy()
    iv = pd.Series({f: specs[f]["iv"] for f in FEATURES}).sort_values(ascending=False)
    cand = [f for f in iv.index if iv[f] >= MIN_IV]
    W = woe_frame(train, specs, cand)
    kept = []
    for f in cand:                                # по убыванию IV; выкидываем сильно коррелирующие
        if all(abs(np.corrcoef(W[f], W[k])[0, 1]) <= MAX_CORR for k in kept):
            kept.append(f)
    # forward-отбор по AIC
    chosen, best_aic = [], np.inf
    while len(chosen) < MAX_FEATURES:
        trial = []
        for f in kept:
            if f in chosen:
                continue
            m = LogisticRegression(C=1e6, max_iter=2000).fit(W[chosen + [f]], y)
            p = np.clip(m.predict_proba(W[chosen + [f]])[:, 1], 1e-9, 1 - 1e-9)
            ll = np.sum(y * np.log(p) + (1 - y) * np.log(1 - p))
            trial.append((2 * (len(chosen) + 2) - 2 * ll, f))
        if not trial:
            break
        aic, f = min(trial)
        if best_aic - aic < 10:                     # улучшение меньше 10 единиц AIC — останавливаемся
            break
        chosen.append(f)
        best_aic = aic
    # знаки: при WoE = ln(good/bad) все коэффициенты должны быть отрицательными
    while True:
        m = LogisticRegression(C=1e6, max_iter=2000).fit(W[chosen], y)
        bad = [f for f, c in zip(chosen, m.coef_[0]) if c >= 0]
        if not bad:
            break
        chosen.remove(bad[0])
    return chosen, m, iv, kept


def build_spec(specs, chosen, model, version):
    feats = []
    base = OFFSET - FACTOR * model.intercept_[0]
    for f, b in zip(chosen, model.coef_[0]):
        s = specs[f]
        binary = f in BINARY or (s["type"] == "numeric" and s["edges"] == [0.0])
        fmt = None
        if f == "log_revenue_12m":
            fmt = lambda v: f"{math.exp(v) / 1e6:.2g} млн ₽"            # noqa: E731
        elif f == "tax_debt_amount":
            fmt = lambda v: f"{v / 1e3:,.0f} тыс. ₽".replace(",", " ")   # noqa: E731
        elif f in ("account_margin", "net_margin", "equity_ratio"):
            fmt = lambda v: f"{v:.0%}"                                  # noqa: E731
        labels = bin_labels(s, binary=binary, fmt=fmt)
        raw = [-FACTOR * b * x["woe"] for x in s["bins"]]
        raw_missing = -FACTOR * b * s["missing"]["woe"] if s["type"] == "numeric" else None
        mn = min(raw + ([raw_missing] if raw_missing is not None else []))
        base += mn                                   # сдвигаем так, чтобы минимум баллов признака был 0
        bins = [{**{k: v for k, v in x.items() if k in ("categories",)}, "label": lab, "points": int(round(r - mn)),
                 "woe": round(x["woe"], 4), "n": x["n"], "bad_rate": round(x["bad"] / max(x["n"], 1), 4)}
                for x, r, lab in zip(s["bins"], raw, labels)]
        entry = {"name": f, "label": LABELS[f], "reason": REASONS[f], "missing_reason": MISSING_REASONS.get(f, f"Нет данных: {LABELS[f]}"),
                 "type": s["type"], "coef": round(float(b), 5),
                 "iv": round(s["iv"], 4), "bins": bins}
        if s["type"] == "numeric":
            entry["edges"] = s["edges"]
            entry["missing"] = {"label": "нет данных", "points": int(round(raw_missing - mn)), "woe": round(s["missing"]["woe"], 4),
                                "n": s["missing"]["n"]}
        pts = [x["points"] for x in bins] + ([entry["missing"]["points"]] if s["type"] == "numeric" else [])
        entry["max_points"] = max(pts)
        # средний балл по обучающей выборке: от него считаются reason codes
        ns = [x["n"] for x in bins] + ([entry["missing"]["n"]] if s["type"] == "numeric" else [])
        entry["avg_points"] = round(sum(p * n for p, n in zip(pts, ns)) / max(sum(ns), 1), 2)
        feats.append(entry)
    grades = []
    for g, name, pmax in GRADE_PD[:-1]:
        grades.append({"grade": g, "name": name, "pd_max": pmax, "min_score": int(math.ceil(score_from_pd(pmax)))})
    grades.append({"grade": "G", "name": "очень высокий", "pd_max": 1.0, "min_score": -10**9})
    return {"model_version": version, "created": str(date.today()), "target": "default_12m (дефолт в течение 12 мес.)",
            "scaling": {"base_points": int(round(base)), "offset": OFFSET, "factor": FACTOR, "base_score": BASE_SCORE,
                        "base_odds_good_bad": BASE_ODDS, "pdo": PDO, "pd_floor": PD_FLOOR},
            "grades": grades, "features": feats, "stop_factors_not_in_model": True}


def score_frame(sc, df):
    rows = df[[f["name"] for f in sc.features]].to_dict("records")
    res = [sc.score({k: (None if (isinstance(v, float) and np.isnan(v)) else v) for k, v in r.items()}) for r in rows]
    return pd.DataFrame({"score": [r["score"] for r in res], "pd": [r["pd"] for r in res], "grade": [r["grade"] for r in res]},
                        index=df.index)


def benchmark(train, test, oot):
    import lightgbm as lgb
    cols = FEATURES
    def prep(d):
        X = d[cols].copy()
        for c in CATEGORICAL:
            X[c] = X[c].astype("category")
        return X
    Xtr = prep(train)
    cats = {c: Xtr[c].cat.categories for c in CATEGORICAL}
    def prep2(d):
        X = prep(d)
        for c in CATEGORICAL:
            X[c] = pd.Categorical(X[c], categories=cats[c])
        return X
    m = lgb.LGBMClassifier(n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=100,
                           subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=SEED, verbose=-1)
    m.fit(Xtr, train["default_12m"])
    return {name: gini(d["default_12m"], m.predict_proba(prep2(d))[:, 1]) for name, d in (("train", train), ("test", test), ("oot", oot))}


def main():
    ART.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    data = load_dataset()
    demo = data[data.is_demo]
    pop = data[~data.is_demo]
    n_stop = int(pop.stop_factor.sum())
    pop = pop[~pop.stop_factor]                     # стоп-факторы отсекаются правилами до скоринга
    oot = pop[pop.app_date >= OOT_START]
    dev = pop[pop.app_date < OOT_START]
    train, test = train_test_split(dev, test_size=0.25, random_state=SEED, stratify=dev["default_12m"])
    print(f"train {len(train)}  test {len(test)}  oot {len(oot)}  (исключено по стоп-факторам: {n_stop})")

    specs = fit_bins(train)
    chosen, model, iv, kept = select_features(train, specs)
    print("отобрано:", chosen)
    version = f"scorecard-v1-{date.today():%Y%m%d}"
    spec = build_spec(specs, chosen, model, version)
    (ART / "scorecard.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    sc = Scorecard(spec)

    # таблица баллов
    rows = [("Базовые баллы", "", spec["scaling"]["base_points"], "", "")]
    for f in spec["features"]:
        for b in f["bins"]:
            rows.append((f["label"], b["label"], b["points"], b["n"], b["bad_rate"]))
        if f["type"] == "numeric" and f["missing"]["n"]:
            rows.append((f["label"], "нет данных", f["missing"]["points"], f["missing"]["n"], ""))
    table = pd.DataFrame(rows, columns=["признак", "интервал", "баллы", "наблюдений (train)", "доля дефолтов (train)"])
    table.to_csv(ART / "scorecard_table.csv", index=False, encoding="utf-8-sig")

    # метрики
    S = {k: score_frame(sc, d) for k, d in (("train", train), ("test", test), ("oot", oot))}
    Y = {"train": train["default_12m"], "test": test["default_12m"], "oot": oot["default_12m"]}
    met = {k: {"gini": gini(Y[k], -S[k]["score"]), "ks": ks(Y[k], -S[k]["score"]), "n": len(Y[k]), "dr": float(Y[k].mean())} for k in S}
    edges = np.quantile(S["train"]["score"], np.linspace(0, 1, 11))
    edges[0], edges[-1] = -np.inf, np.inf
    psi_test, psi_oot = psi(S["train"]["score"], S["test"]["score"], edges), psi(S["train"]["score"], S["oot"]["score"], edges)
    csi = {}
    for f in chosen:
        idx_tr = transform(specs[f], train[f].tolist())[0]
        idx_oot = transform(specs[f], oot[f].tolist())[0]
        cats = sorted(set(idx_tr) | set(idx_oot))
        pa = np.array([(idx_tr == c).mean() for c in cats]).clip(1e-4)
        pb = np.array([(idx_oot == c).mean() for c in cats]).clip(1e-4)
        csi[f] = float(np.sum((pa - pb) * np.log(pa / pb)))
    bench = benchmark(train, test, oot)

    # грейды на test+oot
    val = pd.concat([S["test"].assign(y=Y["test"]), S["oot"].assign(y=Y["oot"])])
    gt = val.groupby("grade").agg(n=("y", "size"), defaults=("y", "sum"), dr=("y", "mean"), pd_mean=("pd", "mean"),
                                  score_min=("score", "min"), score_max=("score", "max")).reindex([g["grade"] for g in spec["grades"]])

    # демо-персонажи (без стоп-факторов скоринг всё равно считаем — для витрины)
    demo_res = []
    for r in demo.itertuples():
        feats = {f["name"]: getattr(r, f["name"]) for f in spec["features"]}
        feats = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in feats.items()}
        out = sc.score(feats)
        demo_res.append((r.inn, out, bool(r.stop_factor)))
    comp = pd.read_csv(SYN / "companies.csv", dtype={"inn": str}).set_index("inn")

    # отчёт
    L = [f"# Отчёт по скоркарте `{version}`", "",
         f"Данные: синтетика `ml/data/synthetic` (seed 42). Целевая переменная: дефолт в течение 12 месяцев.",
         f"Выборки: train {met['train']['n']}, test {met['test']['n']} (случайные 25% до {OOT_START.date()}), "
         f"out-of-time {met['oot']['n']} (заявки с {OOT_START.date()}). Исключено по стоп-факторам: {n_stop}.", "",
         "## Качество", "", "| выборка | Gini | KS | доля дефолтов |", "|---|---|---|---|"]
    for k in ("train", "test", "oot"):
        L.append(f"| {k} | {met[k]['gini']:.3f} | {met[k]['ks']:.3f} | {met[k]['dr']:.2%} |")
    L += ["", f"Бенчмарк LightGBM на тех же признаках (без биннинга): Gini train {bench['train']:.3f}, test {bench['test']:.3f}, "
          f"OOT {bench['oot']:.3f}. Разница со скоркартой на OOT: {bench['oot'] - met['oot']['gini']:+.3f}.", "",
          f"Стабильность скора: PSI train→test = {psi_test:.3f}, train→OOT = {psi_oot:.3f} (< 0.1 — стабильно, 0.1–0.25 — внимание, > 0.25 — пересмотр).", "",
          "## Грейды (test + OOT)", "", "| грейд | мин. скор | PD до | заявок | дефолтов | факт. доля | средняя PD модели |", "|---|---|---|---|---|---|---|"]
    for g in spec["grades"]:
        r = gt.loc[g["grade"]]
        ms = g["min_score"] if g["min_score"] > -10**8 else "—"
        L.append(f"| {g['grade']} ({g['name']}) | {ms} | {g['pd_max']:.1%} | {int(r.n) if r.n == r.n else 0} | "
                 f"{int(r.defaults) if r.n == r.n else 0} | {r.dr:.2%} | {r.pd_mean:.2%} |" if r.n == r.n else
                 f"| {g['grade']} ({g['name']}) | {ms} | {g['pd_max']:.1%} | 0 | 0 | — | — |")
    L += ["", "## Отбор признаков", "", f"Кандидатов: {len(FEATURES)}. Порог IV ≥ {MIN_IV}, корреляция WoE ≤ {MAX_CORR}, forward-отбор по AIC, "
          "проверка знаков коэффициентов.", "", "| признак | IV | после фильтра корреляций | в модели | CSI train→OOT |", "|---|---|---|---|---|"]
    for f in iv.index:
        L.append(f"| {LABELS[f]} | {iv[f]:.3f} | {'да' if f in kept else ''} | {'**да**' if f in chosen else ''} | "
                 f"{csi.get(f, float('nan')):.3f} |".replace("| nan |", "|  |"))
    L += ["", "## Таблица баллов", "", f"Шкала: {BASE_SCORE} баллов при шансах good:bad {BASE_ODDS}:1, PDO = {PDO} "
          f"(каждые +{PDO} баллов — вдвое меньше шансов дефолта). Базовые баллы: {spec['scaling']['base_points']}.", "",
          "| признак | интервал | баллы | доля дефолтов (train) |", "|---|---|---|---|"]
    for f in spec["features"]:
        for b in f["bins"]:
            L.append(f"| {f['label']} | {b['label']} | {b['points']} | {b['bad_rate']:.1%} |")
        if f["type"] == "numeric" and f["missing"]["n"]:
            L.append(f"| {f['label']} | нет данных | {f['missing']['points']} |  |")
    L += ["", "## Демо-персонажи", "", "| компания | скор | PD | грейд | стоп-фактор | главные причины |", "|---|---|---|---|---|---|"]
    for inn, out, stop in demo_res:
        reasons = "; ".join(r["text"] for r in out["reasons"]) or "—"
        L.append(f"| {comp.loc[inn, 'name']} | {out['score']} | {out['pd']:.2%} | {out['grade']} | {'да' if stop else ''} | {reasons} |")
    (REPORTS / "scorecard_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:14]))
    print(f"бенчмарк LGBM: {bench}")


if __name__ == "__main__":
    main()
