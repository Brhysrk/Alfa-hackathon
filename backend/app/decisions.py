import hashlib
import json
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from types import SimpleNamespace
from .capacity import capacity, coverage, explain
from .catalog import annuity, money


class DecisionEngine:
    def __init__(self, path, catalog):
        raw = Path(path).read_bytes()
        self.policy = json.loads(raw.decode("utf-8"))
        self.policy_sha256 = hashlib.sha256(raw).hexdigest()  # версия политики подтверждается содержимым, а не только номером
        self.catalog = catalog
        if not 0 < self.policy["pti_cap"] < 1 or self.policy["cashflow_cover_min"] <= 0:
            raise ValueError("Invalid capacity policy")

    def applicability(self, features):
        """Попадает ли заявка в популяцию, на которой модель обучена и проверена."""
        out = [k for k in self.policy["out_of_population_factors"] if features.get(k)]
        return {"model_applicable": not out, "out_of_population": out,
                "note": "PD модели для этой группы не валидирована" if out else None}

    def validate_manual_offer(self, application, features, result, exception_basis=None):
        """Employees can resolve review flags, but cannot bypass demo risk limits."""
        p, f = self.policy, features
        product = self.catalog.get(application.product_id)
        if any(f[key] for key in p["hard_stop_factors"]):
            raise ValueError("Стоп-факторы запрещают одобрение")
        if any(f.get(key) for key in p["manual_block_factors"]):
            raise ValueError("Ограничение по счёту не снято: одобрение невозможно, пока обновлённые данные не покажут обратное")
        if (p["reject_dpd90"] and f["dpd90_count"] > 0) or (p["reject_current_overdue"] and f["current_overdue"]):
            raise ValueError("Просрочка запрещает одобрение")
        if (not f["has_bank_statement"] or (f["legal_form"] == "ООО" and not f["has_financial_statements"])
                or (f["declared_revenue_gap"] is not None and f["declared_revenue_gap"] > p["revenue_gap_max"])):
            raise ValueError("Сначала запросите недостающие или уточнённые данные")
        if f["business_age_years"] * 12 < product["min_business_age_months"]:
            raise ValueError("Возраст бизнеса ниже минимума продукта")
        if f["monthly_revenue"] * 12 < float(product["min_annual_revenue"]):
            raise ValueError("Оборот ниже минимума продукта")
        if result["grade"] not in p["manual_approved_grades"]:
            raise ValueError("Грейд риска запрещает одобрение")
        if any(f.get(key) for key in p["population_exception_factors"]):
            if len((exception_basis or "").strip()) < p["population_exception_min_length"]:
                raise ValueError("Заявка вне популяции модели (массовый адрес): нужно отдельное обоснование исключения, "
                                 f"не короче {p['population_exception_min_length']} символов")
        cap = capacity(p, f)
        if Decimal(f["new_payment"]) > cap["available"]:
            raise ValueError("Платёж превышает допустимую нагрузку или возможности денежного потока; "
                             "уменьшите сумму или измените срок")

    def decide(self, application, features, result, scorer):
        p, f = self.policy, features
        product = self.catalog.get(application.product_id)
        base = {"policy_version": p["version"], "policy_status": p["status"], "applicability": self.applicability(f)}

        def outcome(status, reasons, **extra):
            steps = {"approved": "Примите условия, чтобы перейти к подписанию",
                "counter_offer": "Проверьте новую сумму и примите предложение либо откажитесь",
                "info_requested": "Дополните данные и отправьте их на повторную оценку",
                "manual_review": "Заявка ожидает проверки сотрудником",
                "rejected": "Вы можете посмотреть причины решения и условия других продуктов"}
            return {**base, "outcome": status, "reasons": reasons, "next_steps": steps[status], **extra}

        stop_reasons = {"in_liquidation": "Компания находится в процессе ликвидации",
                        "bankruptcy_case": "В отношении компании открыто дело о банкротстве",
                        "director_disqualified": "Руководитель компании дисквалифицирован"}
        stops = [stop_reasons[key] for key in p["hard_stop_factors"] if f[key]]
        if stops:
            return outcome("rejected", stops)
        if (p["reject_dpd90"] and f["dpd90_count"] > 0) or (p["reject_current_overdue"] and f["current_overdue"]):
            return outcome("rejected", ["В кредитной истории есть текущая просрочка или просрочка 90 дней и более"])
        fields = []
        if not f["has_bank_statement"]:
            fields.append({"key": "has_bank_statement", "label": "Получить выписку за 12 месяцев из демо-данных", "type": "boolean", "required": True})
        if f["legal_form"] == "ООО" and not f["has_financial_statements"]:
            fields.append({"key": "has_financial_statements", "label": "Получить бухгалтерскую отчётность из демо-данных", "type": "boolean", "required": True})
        if f["declared_revenue_gap"] is not None and f["declared_revenue_gap"] > p["revenue_gap_max"]:
            fields.append({"key": "declared_revenue", "label": "Уточнённая годовая выручка, ₽", "type": "number", "required": True})
        if fields:
            return outcome("info_requested", ["Нужны дополнительные данные для рассмотрения заявки"],
                           info_request={"message": "Дополните сведения о компании", "fields": fields})
        if any(f[k] for k in p["review_factors"]):
            return outcome("manual_review", ["Адрес регистрации или ограничения по счёту требуют проверки сотрудником"])
        ratio = f.get("turnover_to_revenue")
        if ratio is not None and ratio > p["turnover_to_revenue_max"]:
            return outcome("manual_review", ["Поступления на счёт заметно выше выручки по отчётности: источник поступлений "
                                              "должен подтвердить сотрудник"])
        if f["business_age_years"] * 12 < product["min_business_age_months"]:
            return outcome("rejected", [f"Для продукта бизнес должен работать не менее {product['min_business_age_months']} месяцев"])
        if f["monthly_revenue"] * 12 < float(product["min_annual_revenue"]):
            return outcome("rejected", ["Оборот по счёту ниже минимума выбранного продукта"])
        if result["grade"] in p["review_grades"] or f["thin_file"]:
            return outcome("manual_review", ["Оценка риска или недостаточная кредитная история требуют проверки сотрудником"])
        if result["grade"] not in p["approved_grades"]:
            reasons = [r["text"] for r in result["reasons"]] or ["Оценка риска превышает допустимый для демо уровень"]
            return outcome("rejected", reasons)

        rate = self.catalog.rate(product["id"])
        cap = capacity(p, f)
        available = cap["available"]
        capacity_note = {"pti_available": money(cap["pti_available"]),
                         "cashflow_available": None if cap["cashflow_available"] is None else money(cap["cashflow_available"]),
                         "binding": cap["binding"], "cashflow_cover_min": cap["cover_min"],
                         "net_monthly_cashflow": f.get("net_monthly_cashflow")}
        requested = Decimal(str(application.amount))
        months = application.term_months
        if available < annuity(Decimal(product["min_amount"]), rate, months):
            return outcome("rejected", [explain(cap, shortage=True)], capacity=capacity_note)
        approved = requested
        status = "approved"
        offer_result = result
        offer_features = features
        if annuity(requested, rate, months) > available:
            # Search in kopecks so rounded monthly payment never exceeds the cap.
            lo, hi = 0, int((requested * 100).to_integral_value(rounding=ROUND_FLOOR))
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if annuity(Decimal(mid) / 100, rate, months) <= available:
                    lo = mid
                else:
                    hi = mid - 1
            approved = Decimal(lo) / 100
            candidate = SimpleNamespace(id=application.id, inn=application.inn,
                product_id=product["id"], amount=approved, term_months=months,
                purpose=application.purpose, provided_info=getattr(application, "provided_info", {}),
                snapshot=getattr(application, "snapshot", None),
                internal_monthly_payment=getattr(application, "internal_monthly_payment", 0))
            offer_features, offer_result = scorer.score(candidate)
            if offer_result["grade"] not in p["approved_grades"]:
                return outcome("manual_review", ["Новые условия требуют дополнительной проверки риска"])
            status = "counter_offer"
        payment = annuity(approved, rate, months)
        return outcome(status, ["Запрошенные условия соответствуют правилам демо"] if status == "approved" else [explain(cap)],
            approved_amount=money(approved), term_months=months, rate=float(rate * 100),
            monthly_payment=str(payment), product_id=product["id"], capacity=capacity_note,
            cashflow_coverage=coverage(offer_features, payment),
            offer_scoring=offer_result, offer_features=offer_features)
