"""Выгрузка справочников для API в формате контракта docs/api-contract.md (ветка main).

  ml/data/synthetic/api/demo_clients.json  — GET /api/demo-clients  (DemoClient[]): 12 персонажей из синтетики
  ml/data/synthetic/api/products.json      — GET /api/products      (Product[]): каталог из products.csv

Источник правды — CSV генератора (ИНН с корректными контрольными суммами, лимиты продуктов), поэтому клиентов и продукты
для API нужно брать отсюда, а не придумывать отдельно. Запуск: python ml/export_api_catalog.py
"""
import json
from pathlib import Path

import pandas as pd

from generate import PRODUCT_PURPOSE, SECTION_NAME, TODAY

SYN = Path(__file__).parent / "data" / "synthetic"
OUT = SYN / "api"

# id продуктов в API (формат контракта) <-> id в данных ML
PRODUCT_IDS = {"OBOR": "p-working-capital", "INV": "p-investment", "OVD": "p-overdraft", "EXP": "p-express"}
PRODUCT_TEXT = {
    "OBOR": ("Кредит на пополнение оборотных средств", "Для закупки товара и текущих расходов"),
    "INV": ("Инвестиционный кредит", "Для покупки оборудования, ремонта и расширения бизнеса"),
    "OVD": ("Краткосрочный кредит", "Разовая сумма на 12 месяцев на оборотные средства и кассовые разрывы, погашение равными платежами"),
    "EXP": ("Экспресс-кредит без залога", "Небольшая сумма на короткий срок без залога"),
}

# Короткие описания для экрана выбора (без исхода заявки, исход определяют правила и скоринг).
PERSONA_TEXT = {
    "ideal": "Грузоперевозки, 8 лет работы, стабильные обороты, кредитная история без просрочек",
    "greedy": "Розничная торговля, 3 года работы, просит сумму больше своего годового оборота",
    "nodocs": "Строительство, 4 года работы, выписку по счёту и отчётность не загружал",
    "delinquent": "Оптовая торговля, 5 лет работы, были просрочки по кредитам и налоговый долг",
    "liquidation": "ИТ-компания, 2 года работы, находится в процессе ликвидации",
    "young_ip": "Кафе, ИП открыт 5 месяцев назад, кредитной истории ещё нет",
    "taxdebt": "Пищевое производство, 6 лет работы, есть налоговая задолженность и одна просрочка",
    "investment": "Металлообработка, 11 лет работы, хочет купить оборудование",
    "seasonal": "Сельское хозяйство, 4,5 года работы, сезонная выручка, нужен краткосрочный кредит на сезонные расходы",
    "shell": "Оптовая торговля, меньше года работы, массовый адрес регистрации",
    "borderline": "Кофейня, 2,5 года работы, невысокая маржа и одна небольшая просрочка",
    "inconsistent": "Консалтинг, ИП 2 года, указанная выручка заметно выше оборотов по счёту",
}


def build_demo_clients():
    comp = pd.read_csv(SYN / "companies.csv", dtype={"inn": str})
    fin = pd.read_csv(SYN / "financials.csv", dtype={"inn": str}).set_index("inn")
    acc = pd.read_csv(SYN / "demo_accounts.csv", dtype=str)
    comp = comp.set_index("inn")
    clients = []
    for i, r in enumerate(acc.itertuples(), start=1):
        c = comp.loc[r.inn]
        age = (pd.Timestamp(TODAY) - pd.Timestamp(c.reg_date)).days / 365.25
        monthly = int(round(fin.loc[r.inn, "declared_revenue"] / 12, -3))
        no_revenue = r.persona_key == "nodocs"        # клиент «не указал выручку» -> дозапрос
        clients.append({
            "id": f"c-{i}",
            "name": c["name"],
            "inn": r.inn,
            "type": "IP" if c.legal_form == "ИП" else "OOO",
            "persona": PERSONA_TEXT[r.persona_key],
            "company": {
                "name": c["name"],
                "monthlyRevenue": None if no_revenue else monthly,
                "employees": int(c.employees),
                "yearsInBusiness": round(age, 1),
                "contactPhone": f"+7999000{i:04d}",
            },
        })
    return clients


def build_products():
    p = pd.read_csv(SYN / "products.csv")
    out = []
    for r in p.itertuples():
        name, desc = PRODUCT_TEXT[r.product_id]
        out.append({
            "id": PRODUCT_IDS[r.product_id],
            "name": name,
            "description": desc,
            "minAmount": int(r.min_amount),
            "maxAmount": int(r.max_amount),
            "minTermMonths": int(r.min_term_m),
            "maxTermMonths": int(r.max_term_m),
            "rateFrom": round(float(r.rate_from) * 100, 1),
            "rateTo": round(float(r.rate_to) * 100, 1),                  # расширение контракта (предложение)
            "minBusinessAgeMonths": int(r.min_business_age_m),           # расширение контракта (предложение)
            "purposes": [s[:1].upper() + s[1:] for s in PRODUCT_PURPOSE[r.product_id]],
            "requiresCollateral": False,                                 # залог «по решению» в MVP не требуется
        })
    return out


def main():
    OUT.mkdir(exist_ok=True)
    clients, products = build_demo_clients(), build_products()
    (OUT / "demo_clients.json").write_text(json.dumps(clients, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "products.json").write_text(json.dumps(products, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"demo_clients.json: {len(clients)}, products.json: {len(products)}")


if __name__ == "__main__":
    main()
