import hashlib
import importlib.util
import json
import math
from decimal import Decimal
from pathlib import Path
from threading import RLock
from .catalog import annuity
from .pipeline.feature_input import build_tables

FEATURES = {"account_margin", "turnover_cv", "tax_debt_amount", "dpd30_count",
            "business_age_years", "pti", "arbitration_cases", "log_revenue_12m",
            "equity_ratio", "inquiries_30d"}


class ScoringUnavailable(Exception):
    pass


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScorecardAdapter:
    """Считает признаки заявки по снимку данных и вызывает сохранённую скоркарту.

    application.snapshot обязателен: сам адаптер никуда за данными не ходит.
    """

    def __init__(self, settings, catalog):
        self.settings, self.catalog = settings, catalog
        self.model = self.builder = None
        self.model_sha256 = None
        self._lock = RLock()

    def score(self, application):
        try:
            import pandas as pd
            with self._lock:
                if self.model is None:
                    path = Path(self.settings.ml_scoring_dir)
                    builder = load_module("alfa_ml_features", path / "features.py").build_features
                    scorer = load_module("alfa_ml_scorer", path / "scorer.py")
                    model = scorer.Scorecard.load()
                    if {f["name"] for f in model.features} != FEATURES:
                        raise ValueError("Unexpected model features")
                    self.model_sha256 = hashlib.sha256(Path(scorer.DEFAULT_PATH).read_bytes()).hexdigest()
                    self.builder, self.model = builder, model
            snapshot = getattr(application, "snapshot", None)
            if snapshot is None or snapshot.missing():
                raise ValueError("Source snapshot is incomplete")
            product_id = self.catalog.get(application.product_id)["id"]
            rate = getattr(application, "annual_rate", self.catalog.rate(product_id))
            payment = annuity(application.amount, rate, application.term_months)
            row_input = {
                "application_id": application.id, "inn": application.inn, "applicant_inn_input": application.inn,
                "app_date": self.settings.demo_date, "product_id": product_id,
                "amount": float(application.amount), "term_m": application.term_months, "purpose": application.purpose,
                "requested_rate": float(rate), "new_payment": float(payment), "greedy_request": False, "is_demo": True}
            internal = Decimal(str(getattr(application, "internal_monthly_payment", 0) or 0))
            tables, documents = build_tables(snapshot, row_input, getattr(application, "provided_info", {}), float(internal))
            if len(tables["turnover"]) != 12 or tables["turnover"]["month"].nunique() != 12:
                raise ValueError("Expected 12 unique turnover months")
            row = self.builder(tables).iloc[0]
            model_features = {name: None if pd.isna(row[name]) else float(row[name]) for name in FEATURES}
            if any(v is not None and not math.isfinite(v) for v in model_features.values()):
                raise ValueError("Non-finite features")
            result = self.model.score(model_features)
            if (not {"score", "pd", "grade", "reasons", "model_version"} <= result.keys()
                    or result["grade"] not in list("ABCDEFG") or not 0 <= result["pd"] <= 1):
                raise ValueError("Unexpected scorecard response")
            # Additional rule inputs stay in the audit; only ten model inputs go to Scorecard.score.
            features = dict(model_features)
            for key in ("in_liquidation", "bankruptcy_case", "director_disqualified", "mass_address",
                        "account_suspended", "thin_file", "current_overdue"):
                features[key] = bool(row[key])
            gap = row["declared_revenue_gap"]
            bki = tables["bki"].iloc[0]
            turnover = tables["turnover"]
            reported = float(tables["financials"].iloc[0].revenue)
            credit = float(turnover.credit_turnover.sum())
            features.update({"declared_revenue_gap": None if pd.isna(gap) else float(gap),
                "has_bank_statement": documents["has_bank_statement"],
                "has_financial_statements": documents["has_financial_statements"],
                "legal_form": str(row.legal_form), "dpd90_count": int(bki.dpd90_count),
                "monthly_revenue": credit / 12,
                # приближение доступного потока: поступления минус списания по счёту (не CFADS), см. capacity.py
                "net_monthly_cashflow": (credit - float(turnover.debit_turnover.sum())) / 12,
                "turnover_to_revenue": credit / reported if reported > 0 else None,
                # обязательства: БКИ плюс собственные принятые и выданные кредиты
                "bki_monthly_payment": float(bki.bki_monthly_payment),
                "new_payment": str(payment), "requested_rate": float(rate), "app_date": self.settings.demo_date})
            if internal > 0:
                features["internal_monthly_payment"] = float(internal)
            json.dumps([features, result], allow_nan=False)
            return features, result
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError, ArithmeticError) as exc:
            raise ScoringUnavailable("Dynamic feature calculation or real scorecard unavailable") from exc
