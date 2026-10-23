import importlib.util
import json
import math
from pathlib import Path
from threading import RLock
from .catalog import annuity, money

FEATURES = {"account_margin", "turnover_cv", "tax_debt_amount", "dpd30_count",
            "business_age_years", "pti", "arbitration_cases", "log_revenue_12m",
            "equity_ratio", "inquiries_30d"}


class ScoringUnavailable(Exception):
    pass


class CompanyNotFound(ValueError):
    pass


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CompanyData:
    def __init__(self, settings):
        self.settings = settings
        self._tables = None
        self._lock = RLock()

    @property
    def tables(self):
        with self._lock:
            if self._tables is None:
                import pandas as pd
                names = {"companies": "companies", "financials": "financials", "bki": "bki_summary",
                         "checks": "external_checks", "turnover": "account_turnover_monthly",
                         "applications": "applications"}
                self._tables = {k: pd.read_csv(Path(self.settings.data_dir) / f"{v}.csv",
                                dtype={"inn": str, "applicant_inn_input": str, "okved": str}) for k, v in names.items()}
            return self._tables

    def company(self, inn):
        matches = self.tables["companies"].loc[lambda df: df.inn == inn]
        if len(matches) != 1:
            raise CompanyNotFound("Компания с таким ИНН не найдена в синтетических данных")
        row = matches.iloc[0]
        return {k: str(row[k]) for k in ("inn", "name", "legal_form", "reg_date", "status", "region")}

    def subset(self, inn):
        self.company(inn)
        return {k: v[v.inn == inn].copy() for k, v in self.tables.items()}

    def clients(self):
        records = json.loads((Path(self.settings.data_dir) / "demo_personas.json").read_text(encoding="utf-8"))
        output = []
        for record in records:
            rows = self.tables["applications"]
            row = rows[rows.inn == record["inn"]].iloc[0]
            output.append({**record, "product_id": str(row.product_id), "amount": f"{row.amount:.2f}",
                           "term_months": int(row.term_m), "purpose": str(row.purpose)})
        return output

    def bank_card(self, inn):
        sub = self.subset(inn)
        if any(len(sub[k]) != 1 for k in ("companies", "financials", "bki", "checks")):
            raise ValueError("Incomplete company data")
        c, f, b, checks = (sub[k].iloc[0] for k in ("companies", "financials", "bki", "checks"))
        return {
            "client": {"name": str(c["name"]), "inn": inn, "type": "OOO" if c.legal_form == "ООО" else "IP"},
            "enrichment": {
                "egrul": {"status": str(c.status), "registered_at": str(c.reg_date), "okved": str(c.okved),
                          "region": str(c.region), "liquidation": bool(checks.in_liquidation)},
                "fns": {"revenue_last_year": money(f.revenue), "tax_debt": money(checks.tax_debt_amount),
                        "employees": int(c.employees)},
                "bki": {"active_loans": int(b.n_obligations), "overdue_days_max": int(b.max_dpd),
                        "requests_30d": int(b.inquiries_30d)},
            },
        }


class ScorecardAdapter:
    def __init__(self, settings, catalog, company_data):
        self.settings, self.catalog, self.data = settings, catalog, company_data
        self.model = self.builder = None
        self._lock = RLock()

    def score(self, application):
        try:
            import pandas as pd
            with self._lock:
                if self.model is None:
                    path = Path(self.settings.ml_scoring_dir)
                    builder = load_module("alfa_ml_features", path / "features.py").build_features
                    model = load_module("alfa_ml_scorer", path / "scorer.py").Scorecard.load()
                    if {f["name"] for f in model.features} != FEATURES:
                        raise ValueError("Unexpected model features")
                    self.builder, self.model = builder, model
            sub = self.data.subset(application.inn)
            for key in ("financials", "bki", "checks"):
                if len(sub[key]) != 1:
                    raise ValueError(f"Missing or duplicate {key} data")
            if len(sub["turnover"]) != 12 or sub["turnover"]["month"].nunique() != 12:
                raise ValueError("Expected 12 unique turnover months")
            history = sub.pop("applications")
            if history.empty:
                raise ValueError("Document defaults unavailable")
            baseline = history.iloc[0]
            info = getattr(application, "provided_info", {})
            has_statement = info.get("has_bank_statement", bool(baseline.has_bank_statement))
            has_financials = info.get("has_financial_statements", bool(baseline.has_financial_statements))
            if "declared_revenue" in info:
                sub["financials"].loc[:, "declared_revenue"] = float(info["declared_revenue"])
            rate = getattr(application, "annual_rate", self.catalog.rate(application.product_id))
            payment = annuity(application.amount, rate, application.term_months)
            sub["applications"] = pd.DataFrame([{
                "application_id": application.id, "inn": application.inn, "applicant_inn_input": application.inn,
                "app_date": self.settings.demo_date, "product_id": self.catalog.get(application.product_id)["id"],
                "amount": float(application.amount), "term_m": application.term_months, "purpose": application.purpose,
                "requested_rate": float(rate), "new_payment": float(payment),
                "has_bank_statement": has_statement, "has_financial_statements": has_financials,
                "greedy_request": False, "is_demo": True}])
            row = self.builder(sub).iloc[0]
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
            features.update({"declared_revenue_gap": None if pd.isna(gap) else float(gap),
                "has_bank_statement": has_statement, "has_financial_statements": has_financials,
                "legal_form": str(row.legal_form), "dpd90_count": int(sub["bki"].iloc[0].dpd90_count),
                "monthly_revenue": float(sub["turnover"].credit_turnover.sum()) / 12,
                "bki_monthly_payment": float(sub["bki"].iloc[0].bki_monthly_payment),
                "new_payment": str(payment), "requested_rate": float(rate), "app_date": self.settings.demo_date})
            json.dumps([features, result], allow_nan=False)
            return features, result
        except CompanyNotFound:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError, ArithmeticError) as exc:
            raise ScoringUnavailable("Dynamic feature calculation or real scorecard unavailable") from exc
