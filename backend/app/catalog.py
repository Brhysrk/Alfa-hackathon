import csv
from decimal import Decimal
from pathlib import Path

ALIASES = {"working_capital": "OBOR", "investment": "INV", "overdraft": "OVD", "express": "EXP",
           "p-working-capital": "OBOR", "p-investment": "INV", "p-overdraft": "OVD", "p-express": "EXP"}


def money(value):
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def annuity(amount, annual_rate, months):
    amount, rate = Decimal(str(amount)), Decimal(str(annual_rate)) / 12
    return (amount / months if rate == 0 else amount * rate / (1 - (1 + rate) ** -months)).quantize(Decimal("0.01"))


class Catalog:
    def __init__(self, path):
        with Path(path).open(encoding="utf-8") as file:
            self.products = {}
            for row in csv.DictReader(file):
                key = row["product_id"]
                self.products[key] = {
                    "id": key, "name": row["name"], "description": row["name"],
                    "min_amount": money(row["min_amount"]), "max_amount": money(row["max_amount"]),
                    "min_term_months": int(row["min_term_m"]), "max_term_months": int(row["max_term_m"]),
                    "rate_from": float(Decimal(row["rate_from"]) * 100),
                    "rate_to": float(Decimal(row["rate_to"]) * 100),
                    "min_business_age_months": int(row["min_business_age_m"]),
                    "min_annual_revenue": money(row["min_annual_revenue"]), "collateral": row["collateral"],
                }
        if not self.products:
            raise ValueError("Empty product catalog")

    def get(self, key):
        return self.products[ALIASES.get(key, key)]

    def validate(self, key, amount, months):
        p = self.get(key)
        if not Decimal(p["min_amount"]) <= amount <= Decimal(p["max_amount"]):
            raise ValueError("Сумма вне условий продукта")
        if not p["min_term_months"] <= months <= p["max_term_months"]:
            raise ValueError("Срок вне условий продукта")
        return p["id"]

    def rate(self, key):
        p = self.get(key)
        return (Decimal(str(p["rate_from"])) + Decimal(str(p["rate_to"]))) / 200
