"""Калибровка относительных рисков по SBA (≈900 тыс. кредитов малому бизнесу США, CHGOFF/PIF).

Берём не уровень дефолтов (он другой в России), а ОТНОСИТЕЛЬНЫЕ эффекты: новый бизнес против
действующего, срок кредита, размер, число сотрудников, отрасль. Пишет ml/calibration/sba.json.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

RAW = Path(__file__).parent / "data" / "raw" / "sba" / "SBAnational.csv"
OUT = Path(__file__).parent / "calibration"

# NAICS (2 знака) -> раздел ОКВЭД
NAICS_TO_SECTION = {"11": "A", "21": "B", "23": "F", "31": "C", "32": "C", "33": "C", "42": "G", "44": "G", "45": "G",
                    "48": "H", "49": "H", "51": "J", "52": "K", "53": "L", "54": "M", "56": "N", "61": "P",
                    "62": "Q", "71": "R", "72": "I", "81": "S"}


def money(s):
    return pd.to_numeric(s.astype(str).str.replace(r"[$,\s]", "", regex=True), errors="coerce")


def main():
    d = pd.read_csv(RAW, low_memory=False,
                    usecols=["NAICS", "ApprovalFY", "Term", "NoEmp", "NewExist", "DisbursementGross", "MIS_Status"])
    d = d[d["MIS_Status"].isin(["CHGOFF", "P I F"])].copy()
    d["y"] = (d["MIS_Status"] == "CHGOFF").astype(int)
    d["amt"] = money(d["DisbursementGross"])
    d["ApprovalFY"] = pd.to_numeric(d["ApprovalFY"], errors="coerce")
    d = d[d["NewExist"].isin([1, 2]) & (d["amt"] > 0) & (d["Term"] > 0)]
    # исключаем кредиты, выданные позже 2010: у них исход ещё не известен (цензурирование)
    d = d[d["ApprovalFY"] <= 2010]
    d["new_biz"] = (d["NewExist"] == 2).astype(int)
    d["log_amt"] = np.log(d["amt"])
    d["log_term"] = np.log(d["Term"])
    d["log_emp"] = np.log1p(d["NoEmp"].clip(0, 500))
    d["sector"] = d["NAICS"].astype(str).str[:2].map(NAICS_TO_SECTION)

    out = {"n": int(len(d)), "default_rate": float(d["y"].mean())}
    out["rate_new_vs_existing"] = d.groupby("new_biz")["y"].mean().round(4).to_dict()
    buckets = pd.cut(d["Term"], [0, 12, 36, 60, 84, 120, 240, 600])
    out["rate_by_term_bucket"] = {str(k): float(v) for k, v in d.groupby(buckets, observed=True)["y"].mean().items()}
    out["rate_by_fy"] = {int(k): float(v) for k, v in d.groupby("ApprovalFY")["y"].mean().items() if k >= 1990}

    X = d[["new_biz", "log_amt", "log_term", "log_emp"]].copy()
    mu, sd = X.mean(), X.std()
    Xs = (X - mu) / sd
    lr = LogisticRegression(max_iter=500).fit(Xs, d["y"])
    out["logit_std_coef"] = dict(zip(X.columns, lr.coef_[0].round(4).tolist()))
    out["logit_auc"] = float(roc_auc_score(d["y"], lr.predict_proba(Xs)[:, 1]))
    base = d["y"].mean()
    sec = d.dropna(subset=["sector"]).groupby("sector")["y"].agg(["mean", "size"])
    out["sector_relative_risk"] = {k: float(v["mean"] / base) for k, v in sec.iterrows() if v["size"] > 3000}
    (OUT / "sba.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("n", "default_rate", "rate_new_vs_existing", "logit_std_coef", "logit_auc", "sector_relative_risk")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
