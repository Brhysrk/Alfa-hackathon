"""Калибровка по RFSD (бухотчётность всех российских юрлиц).

Из отчётности 2022 года берём малые компании и считаем:
  - маржинальные распределения финансовых признаков по сегментам (микро / малое);
  - корреляционную структуру (однофакторная модель -> нагрузки на скрытое «качество» z);
  - долю отраслей и регионов;
  - прокси дефолта: компания ликвидирована в течение ~2 лет после отчёта
    (dissolution_date в файле RFSD за год отчёта: там проставлены реальные даты ликвидации до конца 2025) -> логистическая регрессия даёт направления и
    силу связи признаков с «неблагополучием» на реальных российских данных.

Пишет ml/calibration/rfsd.json.  Запуск: python ml/calibrate_rfsd.py
"""
import json
from pathlib import Path

import numpy as np
import polars as pl
from scipy.stats import norm, rankdata
from sklearn.decomposition import FactorAnalysis
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

RAW = Path(__file__).parent / "data" / "raw" / "rfsd"
OUT = Path(__file__).parent / "calibration"
OUT.mkdir(exist_ok=True)

YEAR_T = 2022
BAL_DATE = "2022-12-31"
# горизонт прокси дефолта: ликвидация между этими датами (≈ 6-24 мес. после отчётной даты)
H_FROM, H_TO = "2023-07-01", "2024-12-31"
# debt_ratio ≈ 1 - equity_ratio и roa = net_margin * оборачиваемость -> в копулу не входят, выводятся в генераторе
FEATURES = ["log_rev", "net_margin", "equity_ratio", "current_ratio", "log_asset_turn", "log_age"]
GRID = np.linspace(0.005, 0.995, 100)


def load_data():
    cols = ["inn", "filed", "eligible", "okved_section", "region", "creation_date",
            "line_2110", "line_2120", "line_2400", "line_1600", "line_1200",
            "line_1300", "line_1400", "line_1500", "dissolution_date"]
    t = pl.read_parquet(RAW / f"year={YEAR_T}.parquet", columns=cols)
    t = t.with_columns(
        pl.col("creation_date").cast(pl.Date, strict=False),
        pl.col("dissolution_date").cast(pl.Date, strict=False),
    )
    return t


def prepare(t):
    t = t.filter(
        (pl.col("filed") == 1)
        & (pl.col("line_2110") >= 500)          # выручка >= 0.5 млн руб (данные в тыс. руб)
        & (pl.col("line_2110") <= 800_000)      # <= 800 млн руб (критерий малого бизнеса)
        & (pl.col("line_1600") > 0)
        & (pl.col("creation_date") < pl.date(YEAR_T, 1, 1))
    )
    rev = pl.col("line_2110")
    t = t.with_columns(
        (pl.col("line_2110") * 1000).log().alias("log_rev"),
        (pl.col("line_2400") / rev).clip(-1, 1).alias("net_margin"),
        (pl.col("line_1300") / pl.col("line_1600")).clip(-1, 1).alias("equity_ratio"),
        (pl.col("line_1200") / pl.col("line_1500").clip(lower_bound=1)).clip(0, 10).alias("current_ratio"),
        ((pl.col("line_1400") + pl.col("line_1500")) / pl.col("line_1600")).clip(0, 3).alias("debt_ratio"),
        (pl.col("line_2400") / pl.col("line_1600")).clip(-1, 1).alias("roa"),
        (pl.col("line_2110") / pl.col("line_1600")).clip(0.02, 60).log().alias("log_asset_turn"),
        ((pl.date(YEAR_T, 12, 31) - pl.col("creation_date")).dt.total_days() / 365.25 + 0.5).log().alias("log_age"),
        pl.when(pl.col("line_2110") < 120_000).then(pl.lit("micro")).otherwise(pl.lit("small")).alias("segment"),
        (
            (pl.col("dissolution_date") >= pl.lit(H_FROM).str.to_date())
            & (pl.col("dissolution_date") <= pl.lit(H_TO).str.to_date())
        ).fill_null(False).cast(pl.Int8).alias("distress"),
    )
    return t.drop_nulls(FEATURES + ["okved_section", "region"])


def normal_scores(x):
    return norm.ppf((rankdata(x) - 0.5) / len(x))


def main():
    t = prepare(load_data())
    n = t.height
    print("малых компаний:", n, "доля прокси-дефолта:", t["distress"].mean())
    out = {"year": YEAR_T, "n_firms": n, "distress_window": [H_FROM, H_TO],
           "distress_rate": float(t["distress"].mean())}

    out["segment_share"] = {s: float(v) for s, v in
                            t.group_by("segment").len().with_columns(pl.col("len") / n).iter_rows()}
    for key in ("okved_section", "region"):
        g = t.group_by(key).agg(pl.len().alias("n"), pl.col("distress").mean().alias("rate"))
        out[f"{key}_share"] = {r[0]: float(r[1] / n) for r in g.sort("n", descending=True).head(40).iter_rows()}
        out[f"{key}_distress_rate"] = {r[0]: float(r[2]) for r in g.filter(pl.col("n") > 2000).iter_rows()}

    # маржинальные распределения (обратные CDF на сетке) по сегментам
    out["marginals"] = {}
    for seg in ("micro", "small"):
        s = t.filter(pl.col("segment") == seg)
        out["marginals"][seg] = {f: np.quantile(s[f].to_numpy(), GRID).round(5).tolist() for f in FEATURES}
    out["grid"] = GRID.round(4).tolist()

    # корреляции и однофакторная модель на нормальных скорах (подвыборка)
    sub = t.sample(min(n, 600_000), seed=1)
    Z = np.column_stack([normal_scores(sub[f].to_numpy()) for f in FEATURES])
    out["feature_names"] = FEATURES
    out["corr_normal_scores"] = np.corrcoef(Z.T).round(4).tolist()
    fa = FactorAnalysis(n_components=1, random_state=0).fit(Z)
    load = fa.components_[0]
    if load[FEATURES.index("equity_ratio")] < 0:
        load = -load
    out["factor_loadings"] = dict(zip(FEATURES, load.round(4).tolist()))

    # логистическая модель «неблагополучия» на стандартизованных нормальных скорах
    y = sub["distress"].to_numpy()
    sec = sub["okved_section"].to_numpy()
    lr = LogisticRegression(C=1.0, max_iter=500).fit(Z, y)
    p = lr.predict_proba(Z)[:, 1]
    out["distress_logit"] = {"coef_normal_score": dict(zip(FEATURES, lr.coef_[0].round(4).tolist())),
                             "intercept": float(lr.intercept_[0]), "auc_in_sample": float(roc_auc_score(y, p))}
    print("AUC прокси-модели:", out["distress_logit"]["auc_in_sample"])
    print("коэффициенты:", out["distress_logit"]["coef_normal_score"])
    print("нагрузки:", out["factor_loadings"])

    (OUT / "rfsd.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK ->", OUT / "rfsd.json")


if __name__ == "__main__":
    main()
