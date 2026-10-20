"""Adapter to Semyon's scorer. No fallback model or fabricated scores."""
import importlib.util
import json
import math
from pathlib import Path
from decimal import Decimal
from typing import Protocol

FEATURES = {"account_margin", "turnover_cv", "tax_debt_amount", "dpd30_count",
            "business_age_years", "pti", "arbitration_cases", "log_revenue_12m",
            "equity_ratio", "inquiries_30d"}


class ScoringUnavailable(Exception):
    pass


class Scorer(Protocol):
    def score(self, application) -> tuple[dict, dict]: ...


class ScorecardAdapter:
    def __init__(self, settings):
        self.settings = settings
        self.model = None

    def score(self, application):
        # Snapshots must be calculated server-side from raw tables using features.build_features.
        # Bind PTI-dependent features to the exact requested loan; never reuse by INN alone.
        try:
            records = json.loads(Path(self.settings.feature_snapshots).read_text())
            matching = [r for r in records if r["inn"] == application.inn
                        and r["product_id"] == application.product_id
                        and Decimal(str(r["amount"])) == application.amount
                        and r["term_months"] == application.term_months]
            if len(matching) != 1:
                raise ValueError("No unique snapshot for requested loan")
            features = matching[0]["features"]
            if set(features) != FEATURES:
                raise ValueError("Expected all 10 model features")
            for value in features.values():
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                          or not math.isfinite(value)):
                    raise ValueError("Invalid feature value")
            if self.model is None:
                path = Path(self.settings.ml_scoring_dir).resolve() / "scorer.py"
                spec = importlib.util.spec_from_file_location("alfa_external_scorer", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.model = module.Scorecard.load()
            result = self.model.score(features)
            if (not isinstance(result, dict) or not {"score", "pd", "grade", "reasons", "model_version"} <= result.keys()
                    or result["grade"] not in list("ABCDEFG")
                    or not isinstance(result["pd"], (int, float)) or not 0 <= result["pd"] <= 1):
                raise ValueError("Unexpected scorecard response")
            json.dumps(result, allow_nan=False)
            return features, result
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError) as exc:
            raise ScoringUnavailable("Scoring requires the real model and a server-side feature snapshot") from exc
