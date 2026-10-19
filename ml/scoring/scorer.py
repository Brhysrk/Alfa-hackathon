"""Применение скоркарты. Только стандартная библиотека Python: бэкенд может импортировать без sklearn/numpy.

    from ml.scoring.scorer import Scorecard
    sc = Scorecard.load("ml/scoring/artifacts/scorecard.json")
    result = sc.score({"business_age_years": 3.2, "dpd30_count": 0, ...})
    # -> {"score": 612, "pd": 0.031, "grade": "D", "reasons": [...], "points": {...}, "model_version": "..."}

Отсутствующий признак или None/NaN попадает в бин «нет данных».
"""
import bisect
import json
import math
from pathlib import Path

DEFAULT_PATH = Path(__file__).parent / "artifacts" / "scorecard.json"
REASON_MIN_POINTS = 3      # причина показывается, если признак дал на 3+ балла меньше среднего по портфелю


def _is_missing(v):
    return v is None or (isinstance(v, float) and math.isnan(v))


class Scorecard:
    def __init__(self, spec):
        self.spec = spec
        self.features = spec["features"]
        self.scaling = spec["scaling"]
        self.grades = spec["grades"]

    @classmethod
    def load(cls, path=DEFAULT_PATH):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @staticmethod
    def _bin(f, v):
        if f["type"] == "numeric":
            if _is_missing(v):
                return f["missing"]
            return f["bins"][bisect.bisect_left(f["edges"], float(v))]
        s = str(v)
        for b in f["bins"]:
            if s in b["categories"]:
                return b
        for b in f["bins"]:
            if "_OTHER" in b["categories"]:
                return b
        return min(f["bins"], key=lambda b: b["points"])

    def score(self, features, n_reasons=3):
        total = self.scaling["base_points"]
        points, lost = {}, []
        for f in self.features:
            b = self._bin(f, features.get(f["name"]))
            points[f["name"]] = {"points": b["points"], "bin": b["label"], "max_points": f["max_points"],
                                 "avg_points": f["avg_points"]}
            total += b["points"]
            gap = f["avg_points"] - b["points"]
            if gap >= REASON_MIN_POINTS:
                lost.append((gap, f, b))
        s = self.scaling
        log_odds_good = (total - s["offset"]) / s["factor"]
        pd_ = max(1 / (1 + math.exp(log_odds_good)), s["pd_floor"])
        grade = next(g for g in self.grades if total >= g["min_score"])
        lost.sort(key=lambda t: -t[0])
        reasons = [{"feature": f["name"], "text": f["missing_reason"] if b["label"] == "нет данных" else f["reason"],
                    "detail": f"{f['label']}: {b['label']}", "points_below_avg": round(d, 1)} for d, f, b in lost[:n_reasons]]
        return {"score": int(round(total)), "pd": round(pd_, 5), "grade": grade["grade"], "grade_name": grade["name"],
                "reasons": reasons, "points": points, "model_version": self.spec["model_version"]}
