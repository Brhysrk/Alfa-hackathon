"""Генератор синтетических данных для «Умного кредитного кабинета».

Принципы
  1. Всё порождается скрытой переменной качества бизнеса z; признаки и дефолт от неё зависят.
  2. Одна компания = один ИНН во всех таблицах (ЕГРЮЛ-мок, финансы, БКИ, проверки, заявка).
  3. Параметры берутся из ml/calibration/*.json (открытые данные RFSD, ФНС, SBA), см. calibrate_*.py.
     Строки реальных компаний в результат не попадают.

Запуск:  python ml/generate.py --n 30000 --seed 42
Результат: ml/data/synthetic/*.csv (+ demo_personas.json, demo_accounts.csv).
"""
import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).parent
CAL = ROOT / "calibration"
OUT = ROOT / "data" / "synthetic"

TODAY = date(2026, 10, 19)            # «сегодня» для демо-заявок
HIST_START, HIST_END = date(2023, 7, 1), date(2025, 6, 30)   # исторический портфель для обучения
OOT_START = date(2025, 4, 1)          # последний квартал истории: сдвиг для out-of-time / PSI
TARGET_DEFAULT_RATE = 0.065
SIGNAL_SCALE = 2.5                    # усиление коэффициентов RFSD (прокси-метка шумная, AUC 0.61)
LOGIT_SCALE = 0.55                    # общее ослабление логита, чтобы Gini был как у реальных скоркарт МСБ (0.45-0.65)
UNOBS_SD = 0.9                        # ненаблюдаемая банку составляющая риска (шум в логите)

REGIONS = {
    "77": "Москва", "50": "Московская область", "23": "Краснодарский край", "66": "Свердловская область",
    "61": "Ростовская область", "74": "Челябинская область", "78": "Санкт-Петербург", "16": "Республика Татарстан",
    "38": "Иркутская область", "54": "Новосибирская область", "02": "Республика Башкортостан", "25": "Приморский край",
    "63": "Самарская область", "36": "Воронежская область", "59": "Пермский край", "70": "Томская область",
    "56": "Оренбургская область", "72": "Тюменская область", "52": "Нижегородская область", "31": "Белгородская область",
    "64": "Саратовская область", "91": "Республика Крым", "42": "Кемеровская область", "71": "Тульская область",
    "34": "Волгоградская область", "14": "Республика Саха (Якутия)", "55": "Омская область", "58": "Пензенская область",
    "47": "Ленинградская область", "26": "Ставропольский край", "76": "Ярославская область", "62": "Рязанская область",
    "05": "Республика Дагестан", "22": "Алтайский край", "18": "Удмуртская Республика", "57": "Орловская область",
    "43": "Кировская область", "09": "Карачаево-Черкесская Республика",
}
SECTION_OF_CLASS = [(1, 3, "A"), (5, 9, "B"), (10, 33, "C"), (35, 35, "D"), (36, 39, "E"), (41, 43, "F"),
                    (45, 47, "G"), (49, 53, "H"), (55, 56, "I"), (58, 63, "J"), (64, 66, "K"), (68, 68, "L"),
                    (69, 75, "M"), (77, 82, "N"), (84, 84, "O"), (85, 85, "P"), (86, 88, "Q"), (90, 93, "R"),
                    (94, 96, "S"), (97, 98, "T")]
SECTION_NAME = {"A": "сельское хозяйство", "B": "добыча", "C": "производство", "D": "энергетика", "E": "водоснабжение",
                "F": "строительство", "G": "торговля", "H": "транспорт и логистика", "I": "общепит и гостиничный бизнес",
                "J": "ИТ и связь", "K": "финансы", "L": "недвижимость", "M": "проф. услуги", "N": "административные услуги",
                "O": "госуправление", "P": "образование", "Q": "здравоохранение", "R": "спорт и досуг", "S": "прочие услуги",
                "T": "домохозяйства"}
SEASON_AMP = {"A": 0.5, "F": 0.3, "I": 0.2, "G": 0.15, "R": 0.3}
REV_PER_EMP = {"ip_micro": 4.0e6, "ooo_micro": 7.0e6, "ooo_small": 9.0e6}   # руб/сотрудник/год (допущение)
SUBCLASS = ["1", "2", "9", "11", "19", "21", "29", "41", "50"]

PRODUCTS = pd.DataFrame([
    # product_id, название, мин/макс сумма, сроки (мес), ставка от/до, мин. возраст бизнеса (мес), мин. выручка/год, залог
    ("OVD", "Краткосрочный кредит", 100_000, 5_000_000, 12, 12, 0.21, 0.26, 6, 3_000_000, "нет"),
    ("OBOR", "Кредит на пополнение оборотных средств", 300_000, 30_000_000, 6, 36, 0.19, 0.26, 12, 5_000_000, "по решению"),
    ("INV", "Инвестиционный кредит", 500_000, 100_000_000, 12, 84, 0.17, 0.23, 12, 8_000_000, "по решению"),
    ("EXP", "Экспресс-кредит без залога", 50_000, 3_000_000, 3, 24, 0.24, 0.32, 3, 1_000_000, "нет"),
], columns=["product_id", "name", "min_amount", "max_amount", "min_term_m", "max_term_m",
            "rate_from", "rate_to", "min_business_age_m", "min_annual_revenue", "collateral"])
PRODUCT_RATIO = {"OVD": 0.05, "OBOR": 0.12, "INV": 0.25, "EXP": 0.03}   # медиана суммы / выручка
PRODUCT_PURPOSE = {
    "OVD": ["пополнение оборотных средств", "кассовый разрыв"],
    "OBOR": ["закупка товара и сырья", "пополнение оборотных средств", "сезонный запас"],
    "INV": ["покупка оборудования", "расширение бизнеса", "ремонт и обновление помещения", "транспорт и спецтехника"],
    "EXP": ["срочные расходы", "закупка товара и сырья", "реклама и маркетинг"],
}

SURNAMES = ["Иванов", "Петров", "Сидоров", "Смирнов", "Кузнецов", "Попов", "Васильев", "Соколов", "Михайлов", "Новиков",
            "Фёдоров", "Морозов", "Волков", "Алексеев", "Лебедев", "Семёнов", "Егоров", "Павлов", "Козлов", "Степанов",
            "Николаев", "Орлов", "Андреев", "Макаров", "Никитин", "Захаров", "Зайцев", "Соловьёв", "Борисов", "Яковлев"]
MALE = ["Александр", "Дмитрий", "Максим", "Сергей", "Андрей", "Алексей", "Артём", "Илья", "Кирилл", "Михаил", "Никита", "Роман"]
FEMALE = ["Анна", "Мария", "Елена", "Ольга", "Наталья", "Екатерина", "Татьяна", "Ирина", "Светлана", "Юлия", "Ксения", "Дарья"]
PATRON_M = ["Александрович", "Дмитриевич", "Сергеевич", "Андреевич", "Алексеевич", "Иванович", "Михайлович", "Николаевич"]
PATRON_F = ["Александровна", "Дмитриевна", "Сергеевна", "Андреевна", "Алексеевна", "Ивановна", "Михайловна", "Николаевна"]
WORDS = ["Вектор", "Альтаир", "Меридиан", "Горизонт", "Прогресс", "Норд", "Сигма", "Астра", "Орбита", "Квант", "Титан",
         "Ресурс", "Монолит", "Берег", "Лидер", "Аврора", "Эталон", "Полюс", "Магистраль", "Зенит", "Фаворит", "Атлант"]
WORD_SUFFIX = {"G": ["Трейд", "Опт", "Маркет"], "F": ["Строй", "Монтаж", "Инжиниринг"], "C": ["Пром", "Маш", "Продукт"],
               "H": ["Транс", "Логистик", "Карго"], "I": ["Фуд", "Кафе", "Отель"], "J": ["Софт", "Тех", "Диджитал"]}


# ---------- идентификаторы с корректными контрольными суммами ----------
def inn10(prefix4, serial5):
    d = [int(c) for c in f"{prefix4}{serial5:05d}"]
    k = [2, 4, 10, 3, 5, 9, 4, 6, 8]
    return "".join(map(str, d)) + str(sum(a * b for a, b in zip(d, k)) % 11 % 10)


def inn12(prefix4, serial6):
    d = [int(c) for c in f"{prefix4}{serial6:06d}"]
    k1, k2 = [7, 2, 4, 10, 3, 5, 9, 4, 6, 8], [3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]
    d.append(sum(a * b for a, b in zip(d, k1)) % 11 % 10)
    d.append(sum(a * b for a, b in zip(d, k2)) % 11 % 10)
    return "".join(map(str, d))


def inn_valid(s):
    s = str(s)
    if not s.isdigit() or len(s) not in (10, 12):
        return False
    return (inn10(s[:4], int(s[4:9])) == s) if len(s) == 10 else (inn12(s[:4], int(s[4:10])) == s)


def ogrn(year, region, serial):
    base = f"1{year % 100:02d}{region}{serial:07d}"
    return base + str(int(base) % 11 % 10)


def ogrnip(year, region, serial):
    base = f"3{year % 100:02d}{region}{serial:09d}"
    return base + str(int(base) % 13 % 10)


def section_of(cls):
    for lo, hi, s in SECTION_OF_CLASS:
        if lo <= cls <= hi:
            return s
    return "S"


# ---------- калибровка ----------
class Cal:
    def __init__(self):
        self.rfsd = json.loads((CAL / "rfsd.json").read_text(encoding="utf-8"))
        self.fns = json.loads((CAL / "fns.json").read_text(encoding="utf-8"))
        self.sba = json.loads((CAL / "sba.json").read_text(encoding="utf-8"))
        r = self.rfsd
        self.feat = r["feature_names"]
        self.grid = np.array(r["grid"])
        self.load = np.array([r["factor_loadings"][f] for f in self.feat])
        R = np.array(r["corr_normal_scores"])
        res = R - np.outer(self.load, self.load)
        w, v = np.linalg.eigh((res + res.T) / 2)
        res = (v * np.clip(w, 1e-4, None)) @ v.T
        dsc = np.sqrt(np.diag(res))
        res = res / np.outer(dsc, dsc) * np.sqrt(np.outer(1 - self.load**2, 1 - self.load**2))
        self.res_chol = np.linalg.cholesky(res + 1e-9 * np.eye(len(self.feat)))
        self.logit_coef = np.array([r["distress_logit"]["coef_normal_score"][f] for f in self.feat])
        # Прокси-метка RFSD (ликвидация) включает добровольные закрытия фирм-пустышек, поэтому у equity_ratio и
        # оборачиваемости активов знак получается «против теории». Заменяем на теоретически согласованные значения.
        self.logit_coef[self.feat.index("equity_ratio")] = -0.10
        self.logit_coef[self.feat.index("log_asset_turn")] = 0.0
        base = r["distress_rate"]
        sba_rr = self.sba["sector_relative_risk"]
        self.sector_rr = {}
        for s, rate in r["okved_section_distress_rate"].items():
            rel = rate / base
            self.sector_rr[s] = float(np.sqrt(rel * sba_rr.get(s, rel)))   # геометрическое среднее RU и SBA


def inv_cdf(grid, q, p):
    return np.interp(p, grid, q)


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def logit(p):
    return np.log(p / (1 - p))


# ---------- генерация ----------
def gen_names(rng, n, female_p=0.3):
    fem = rng.random(n) < female_p
    sur = np.array(SURNAMES, dtype=object)[rng.integers(0, len(SURNAMES), n)]
    sur = np.where(fem, np.char.add(sur.astype(str), "а"), sur.astype(str))
    first = np.where(fem, np.array(FEMALE)[rng.integers(0, len(FEMALE), n)], np.array(MALE)[rng.integers(0, len(MALE), n)])
    pat = np.where(fem, np.array(PATRON_F)[rng.integers(0, len(PATRON_F), n)], np.array(PATRON_M)[rng.integers(0, len(PATRON_M), n)])
    return [f"{a} {b} {c}" for a, b, c in zip(sur, first, pat)]


def make_population(n, rng, cal):
    r = cal.rfsd
    fns = cal.fns["rsmp"]
    seg_w = fns["segments"]
    segs = ["ip_micro", "ooo_micro", "ooo_small"]
    w = np.array([seg_w["2_1"] + seg_w["2_2"], seg_w["1_1"], seg_w["1_2"]], float)
    seg = rng.choice(segs, n, p=w / w.sum())

    rs = {k: v for k, v in fns["region_code_share"].items() if k in REGIONS}
    region = rng.choice(list(rs), n, p=np.array(list(rs.values())) / sum(rs.values()))
    oc = {k: v for k, v in fns["okved_class_share"].items()}
    okc = rng.choice(list(oc), n, p=np.array(list(oc.values())) / sum(oc.values())).astype(int)
    section = np.array([section_of(c) for c in okc])
    rr = np.array([cal.sector_rr.get(s, 1.0) for s in section])

    # скрытое качество бизнеса
    seg_shift = pd.Series(seg).map({"ip_micro": -0.15, "ooo_micro": 0.0, "ooo_small": 0.25}).to_numpy()
    z = rng.normal(-0.4 * np.log(rr) + seg_shift, 1.0)

    # финансовые признаки: гауссова копула с однофакторной структурой RFSD
    L = cal.load
    e = rng.normal(size=(n, len(L))) @ cal.res_chol.T
    u = z[:, None] * L[None, :] + e
    p = norm.cdf(u)
    df = pd.DataFrame({"segment": seg, "region_code": region, "okved_class": okc, "okved_section": section, "z": z})
    for j, f in enumerate(cal.feat):
        x = np.empty(n)
        for sname, key in (("ip_micro", "micro"), ("ooo_micro", "micro"), ("ooo_small", "small")):
            m = seg == sname
            x[m] = inv_cdf(cal.grid, np.array(r["marginals"][key][f]), p[m, j])
        df[f] = x
        df["u_" + f] = u[:, j]
    ip = seg == "ip_micro"
    df.loc[ip, "log_rev"] -= 0.9          # ИП в среднем мельче ООО (допущение; в RFSD только юрлица)
    df.loc[ip, "log_age"] -= 0.25
    return df


def build_company_tables(df, rng, cal, app_dates):
    n = len(df)
    ip = (df["segment"] == "ip_micro").to_numpy()
    df["app_date"] = app_dates
    df["revenue"] = np.exp(df["log_rev"]).round(-3)
    df["age_years"] = np.clip(np.exp(df["log_age"]) - 0.5, 0.05, 40).round(2)
    df["reg_date"] = [d - timedelta(days=int(a * 365.25)) for d, a in zip(df["app_date"], df["age_years"])]
    df["net_margin"] = df["net_margin"].clip(-0.6, 0.6)
    df["net_profit"] = (df["revenue"] * df["net_margin"]).round(-3)
    df["asset_turnover"] = np.exp(df["log_asset_turn"])
    df["total_assets"] = (df["revenue"] / df["asset_turnover"]).round(-3)
    df["equity"] = (df["equity_ratio"] * df["total_assets"]).round(-3)
    df["liabilities"] = (df["total_assets"] - df["equity"]).clip(lower=0).round(-3)
    df["debt_ratio"] = (df["liabilities"] / df["total_assets"]).clip(0, 3)
    df["roa"] = df["net_profit"] / df["total_assets"]
    df["employees"] = np.maximum(
        np.where(ip, rng.poisson(1.2, n), 1), np.round(df["revenue"] / df["segment"].map(REV_PER_EMP) * rng.lognormal(0, 0.4, n))).astype(int)
    df["employees"] = np.where(ip, np.minimum(df["employees"], 15), df["employees"])
    # устойчивость оборотов
    amp = df["okved_section"].map(SEASON_AMP).fillna(0.1).to_numpy()
    df["turnover_cv"] = np.exp(np.log(0.30) - 0.30 * df["z"] + 0.25 * rng.normal(size=n)).clip(0.05, 1.5)
    df["season_amp"] = amp
    # БКИ
    thin_p = np.where(df["age_years"] < 0.5, 0.85, np.where(df["age_years"] < 1.5, np.where(ip, 0.5, 0.25), 0.04))
    df["thin_file"] = rng.random(n) < thin_p
    drift = np.where(df["app_date"] >= OOT_START, 1.25, 1.0)
    lam30 = 0.10 * np.exp(-0.8 * df["z"]) * drift
    n30 = rng.poisson(lam30)
    n90 = rng.binomial(n30, np.clip(0.25 + 0.1 * (-df["z"]), 0.05, 0.6))
    df["dpd30_count"] = np.where(df["thin_file"], 0, n30)
    df["dpd90_count"] = np.where(df["thin_file"], 0, n90)
    max_dpd = np.where(df["dpd90_count"] > 0, 90 + rng.exponential(60, n),
                       np.where(df["dpd30_count"] > 0, np.minimum(30 + rng.exponential(18, n), 89), rng.integers(0, 8, n)))
    df["max_dpd"] = np.where(df["thin_file"], 0, max_dpd).round().astype(int)
    df["current_overdue"] = (~df["thin_file"]) & (df["max_dpd"] >= 30) & (rng.random(n) < 0.2)
    df["inquiries_30d"] = rng.poisson(0.3 * np.exp(-0.35 * df["z"]))
    bank_share = np.clip(rng.beta(2, 3, n), 0, 0.9)
    df["bki_total_balance"] = np.where(df["thin_file"], 0, (df["liabilities"] * bank_share)).round(-3)
    df["n_obligations"] = np.where(df["thin_file"], 0, 1 + rng.poisson(0.5 + 0.4 * np.log10(df["revenue"] / 1e6 + 1))).clip(0, 6)
    df["bki_total_balance"] = np.where(df["n_obligations"] == 0, 0, df["bki_total_balance"])
    mean_term = rng.uniform(18, 48, n)
    df["bki_monthly_payment"] = (df["bki_total_balance"] / mean_term * 1.12).round(-2)
    # внешние проверки (мок «Прозрачного бизнеса» / ФНС)
    f = cal.fns
    df["has_tax_debt"] = rng.random(n) < sigmoid(logit(f["tax_debt"]["share_of_universe_ge_10k"]) - 0.9 * df["z"])
    td = f["tax_debt"]["amount_rub_given_debt"]
    qk = np.array([0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99])
    qv = np.log(np.array([td[str(q)] for q in qk]) + 1)
    df["tax_debt_amount"] = np.where(df["has_tax_debt"], np.exp(np.interp(rng.uniform(0.30, 0.995, n), qk, qv)), 0).round(2)
    off = f["tax_offence"]["amount_rub"]
    ov = np.log(np.array([off[str(q)] for q in qk]) + 1)
    df["has_tax_offence"] = rng.random(n) < sigmoid(logit(f["tax_offence"]["share_of_universe"]) - 0.6 * df["z"])
    df["tax_offence_amount"] = np.where(df["has_tax_offence"], np.exp(np.interp(rng.uniform(0, 0.995, n), qk, ov)), 0).round(2)
    df["arbitration_cases"] = np.where(rng.random(n) < sigmoid(logit(0.07) - 0.7 * df["z"]), 1 + rng.poisson(1.0, n), 0)
    df["arbitration_amount"] = np.where(df["arbitration_cases"] > 0, np.exp(rng.normal(np.log(df["revenue"] * 0.03 + 1), 1.0)), 0).round(-3)
    df["in_liquidation"] = rng.random(n) < sigmoid(logit(0.003) - 0.8 * df["z"])
    df["bankruptcy_case"] = rng.random(n) < sigmoid(logit(0.0015) - 0.8 * df["z"])
    df["director_disqualified"] = rng.random(n) < sigmoid(logit(0.002) - 0.3 * df["z"])
    df["mass_address"] = rng.random(n) < 0.02
    df["account_suspended"] = rng.random(n) < sigmoid(logit(0.005) - 1.0 * df["z"])
    return df


def build_applications(df, rng, cal):
    n = len(df)
    # выбор продукта: чаще оборотный и экспресс
    pid = rng.choice(PRODUCTS["product_id"], n, p=[0.15, 0.35, 0.2, 0.3])
    prod = PRODUCTS.set_index("product_id")
    ratio = np.array([PRODUCT_RATIO[p] for p in pid]) * rng.lognormal(0, 0.6, n)
    greedy = rng.random(n) < 0.15                       # просят слишком много -> сценарий контрпредложения
    ratio = np.where(greedy, ratio * rng.uniform(2.5, 5.0, n), ratio)
    amount = np.clip(df["revenue"].to_numpy() * ratio, prod.loc[pid, "min_amount"].to_numpy(), prod.loc[pid, "max_amount"].to_numpy())
    amount = np.round(amount, -4)
    lo, hi = prod.loc[pid, "min_term_m"].to_numpy(), prod.loc[pid, "max_term_m"].to_numpy()
    term = np.array([rng.choice([t for t in (3, 6, 12, 18, 24, 36, 48, 60, 84) if a <= t <= b] or [b]) for a, b in zip(lo, hi)])
    df["product_id"], df["amount"], df["term_m"] = pid, amount, term
    df["purpose"] = [rng.choice(PRODUCT_PURPOSE[p]) for p in pid]
    df["greedy_request"] = greedy
    rate = prod.loc[pid, "rate_from"].to_numpy() + (prod.loc[pid, "rate_to"] - prod.loc[pid, "rate_from"]).to_numpy() * rng.random(n)
    df["requested_rate"] = rate.round(4)
    df["new_payment"] = (amount * (rate / 12) / (1 - (1 + rate / 12) ** (-term))).round(-2)
    return df


def compute_pd(df, cal, rng, intercept=None, noise=True):
    n = len(df)
    fin = np.zeros(n)
    for j, f in enumerate(cal.feat):
        fin += SIGNAL_SCALE * cal.logit_coef[j] * df["u_" + f].to_numpy()
    cashflow_m = (df["revenue"] * np.maximum(df["net_margin"], 0.02) / 12).to_numpy()
    dscr = cashflow_m / np.maximum(df["bki_monthly_payment"] + df["new_payment"], 1)
    lt = np.log(np.maximum(df["amount"] / df["revenue"], 0.005))
    x = LOGIT_SCALE * (fin
         + 0.9 * df["has_tax_debt"] + 0.3 * df["has_tax_offence"] + 0.5 * (df["arbitration_cases"] > 0)
         + 0.55 * np.minimum(df["dpd30_count"], 4) + 0.9 * (df["dpd90_count"] > 0) + 0.7 * df["current_overdue"]
         + 0.12 * np.minimum(df["inquiries_30d"], 6) + 0.5 * np.log(df["turnover_cv"] / 0.3)
         + 0.35 * df["thin_file"] + 0.35 * (df["age_years"] < 1.0)
         + 0.35 * lt - 0.35 * np.log(df["term_m"] / 36) - 0.35 * np.log(np.clip(dscr, 0.2, 8))
         + 0.5 * np.log(df["okved_section"].map(cal.sector_rr).fillna(1.0))
         - 0.5 * df["z"]
         + 3.0 * (df["in_liquidation"] | df["bankruptcy_case"])
         + np.where(df["app_date"] >= OOT_START, 0.2, 0.0))
    x = np.asarray(x, float)
    if noise:
        x = x + UNOBS_SD * rng.normal(size=n)
    if intercept is None:
        lo, hi = -15.0, 5.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if sigmoid(x + mid).mean() > TARGET_DEFAULT_RATE:
                hi = mid
            else:
                lo = mid
        intercept = (lo + hi) / 2
    return sigmoid(x + intercept), intercept


def expand_tables(df, rng):
    """Помесячные обороты и обязательства БКИ из итоговых скалярных значений."""
    n = len(df)
    rows = []
    for i in range(n):
        rev, cv, amp = df.revenue.iat[i], df.turnover_cv.iat[i], df.season_amp.iat[i]
        phase = rng.uniform(0, 2 * np.pi)
        t = np.arange(12)
        season = 1 + amp * np.sin(2 * np.pi * t / 12 + phase)
        m = season * np.exp(cv * rng.normal(size=12) - cv**2 / 2)
        m = m / m.sum() * rev * 1.05
        deb = m * (1 - 0.6 * df.net_margin.iat[i]) * np.exp(rng.normal(0, 0.05, 12))
        end = df.app_date.iat[i]
        for k in range(12):
            y, mo = end.year, end.month - 12 + k
            while mo <= 0:
                mo += 12
                y -= 1
            rows.append((df.inn.iat[i], f"{y}-{mo:02d}", round(float(m[k]), 2), round(float(deb[k]), 2)))
    monthly = pd.DataFrame(rows, columns=["inn", "month", "credit_turnover", "debit_turnover"])

    obl = []
    types = ["кредит", "овердрафт", "лизинг", "кредитная карта", "кредит"]
    for i in np.flatnonzero(df.n_obligations.to_numpy() > 0):
        k = int(df.n_obligations.iat[i])
        parts = rng.dirichlet(np.ones(k))
        total, pay = df.bki_total_balance.iat[i], df.bki_monthly_payment.iat[i]
        for j in range(k):
            bal = total * parts[j]
            term_left = int(rng.integers(6, 60))
            obl.append((df.inn.iat[i], j + 1, types[int(rng.integers(0, len(types)))], round(bal / rng.uniform(0.3, 1.0), -3),
                        round(bal, -3), round(pay * parts[j], -2), term_left,
                        (df.app_date.iat[i] - timedelta(days=int(rng.integers(90, 1500)))).isoformat()))
    bki = pd.DataFrame(obl, columns=["inn", "seq", "type", "original_amount", "balance", "monthly_payment", "months_left", "open_date"])
    return monthly, bki


def assign_ids(df, rng):
    n = len(df)
    ip = (df["segment"] == "ip_micro").to_numpy()
    inn, og = [], []
    used = set()
    for i in range(n):
        pref = f"{df.region_code.iat[i]}99"
        while True:
            s = int(rng.integers(0, 10**6 if ip[i] else 10**5))
            code = inn12(pref, s) if ip[i] else inn10(pref, s)
            if code not in used:
                used.add(code)
                break
        inn.append(code)
        yr = df.reg_date.iat[i].year
        og.append(ogrnip(yr, df.region_code.iat[i], int(rng.integers(0, 10**9))) if ip[i] else ogrn(yr, df.region_code.iat[i], int(rng.integers(0, 10**7))))
    df["inn"], df["ogrn"] = inn, og
    return df


def make_names(df, rng):
    n = len(df)
    ip = (df["segment"] == "ip_micro").to_numpy()
    person = gen_names(rng, n)
    base = np.array(WORDS)[rng.integers(0, len(WORDS), n)]
    suf = [rng.choice(WORD_SUFFIX.get(s, [""])) for s in df["okved_section"]]
    ooo = [f"ООО «{b}{(' ' + s) if s else ''}»" for b, s in zip(base, suf)]
    df["director"] = person
    df["name"] = [f"ИП {p}" if i else o for p, i, o in zip(person, ip, ooo)]
    df["legal_form"] = np.where(ip, "ИП", "ООО")
    df["okved"] = [f"{c:02d}.{rng.choice(SUBCLASS)}" for c in df["okved_class"]]
    df["region"] = df["region_code"].map(REGIONS)
    n_f = np.where(ip, 0, rng.choice([1, 2, 3], n, p=[0.6, 0.3, 0.1]))
    df["founders_count"] = n_f
    df["status"] = np.where(df["bankruptcy_case"], "Банкротство", np.where(df["in_liquidation"], "В процессе ликвидации", "Действует"))
    return df


def make_dirty(df, rng):
    """Грязь: пропуски, противоречия анкеты, опечатки ИНН. Нужна, чтобы проверка полноты что-то находила.
    Демо-персонажи (persona_key не пуст) остаются как заданы."""
    n = len(df)
    ip = (df["segment"] == "ip_micro").to_numpy()
    fixed = df["persona_key"].notna().to_numpy()
    dec = df["revenue"] * rng.lognormal(0, 0.05, n)
    bad = rng.random(n) < 0.04
    dec[bad] = df["revenue"][bad] * rng.choice([0.3, 3.0, 10.0], bad.sum())
    df["declared_revenue"] = np.where(fixed, df["declared_revenue"], dec.round(-3))
    df["has_bank_statement"] = np.where(fixed, df["has_bank_statement"], rng.random(n) > 0.05).astype(bool)
    df["has_financial_statements"] = np.where(fixed, df["has_financial_statements"], (~ip) & (rng.random(n) > 0.04)).astype(bool)
    inn_in = df["inn"].copy()
    typo = (rng.random(n) < 0.005) & ~fixed
    for i in np.flatnonzero(typo):
        s = list(inn_in.iat[i])
        s[3] = str((int(s[3]) + 1) % 10)
        inn_in.iat[i] = "".join(s)
    df["applicant_inn_input"] = inn_in
    # у ИП нет бухбаланса -> поля баланса пусты (есть только обороты и декларация)
    for c in ("total_assets", "equity", "liabilities", "debt_ratio", "equity_ratio", "roa", "current_ratio"):
        df[c + "_reported"] = df[c].where(df["has_financial_statements"])
    return df


# ---------- демо-персонажи ----------
PERSONAS = [
    dict(key="ideal", title="Идеальный клиент -> одобрение", name="ООО «Ромашка Логистик»", segment="ooo_small", section="H", okved_class=49,
         region_code="16", age_years=8.5, revenue=180e6, z=2.0, net_margin=0.14, equity_ratio=0.55, current_ratio=1.9, asset_turnover=2.2,
         turnover_cv=0.12, thin_file=False, dpd30_count=0, dpd90_count=0, max_dpd=0, n_obligations=1, bki_total_balance=9e6, bki_monthly_payment=420e3,
         has_tax_debt=False, product_id="OBOR", amount=10e6, term_m=24, purpose="пополнение оборотных средств"),
    dict(key="greedy", title="Просит слишком много -> контрпредложение", name="ИП Петров Алексей Викторович", segment="ip_micro", section="G", okved_class=47,
         region_code="66", age_years=3.2, revenue=12e6, z=0.3, net_margin=0.09, turnover_cv=0.28, thin_file=False, dpd30_count=0, dpd90_count=0,
         max_dpd=0, n_obligations=1, bki_total_balance=900e3, bki_monthly_payment=45e3, has_tax_debt=False,
         product_id="OBOR", amount=15e6, term_m=12, purpose="закупка товара и сырья"),
    dict(key="nodocs", title="Нет выписки -> запрос документов", name="ООО «Вектор Строй»", segment="ooo_micro", section="F", okved_class=41,
         region_code="50", age_years=4.0, revenue=45e6, z=0.5, net_margin=0.07, turnover_cv=0.35, thin_file=False, dpd30_count=0, dpd90_count=0,
         max_dpd=0, n_obligations=0, bki_total_balance=0, bki_monthly_payment=0, has_tax_debt=False, has_bank_statement=False, has_financial_statements=False,
         product_id="OBOR", amount=5e6, term_m=18, purpose="пополнение оборотных средств"),
    dict(key="delinquent", title="Просрочки 90+ -> отказ", name="ООО «Гермес Трейд»", segment="ooo_micro", section="G", okved_class=46,
         region_code="77", age_years=5.0, revenue=60e6, z=-1.8, net_margin=0.01, equity_ratio=0.05, current_ratio=0.7, turnover_cv=0.7, thin_file=False,
         dpd30_count=4, dpd90_count=2, max_dpd=140, current_overdue=True, inquiries_30d=3, n_obligations=3, bki_total_balance=14e6, bki_monthly_payment=620e3,
         has_tax_debt=True, tax_debt_amount=650e3, product_id="EXP", amount=3e6, term_m=12, purpose="срочные расходы"),
    dict(key="liquidation", title="Ликвидируется -> стоп-фактор", name="ООО «Старт Ап»", segment="ooo_micro", section="J", okved_class=62,
         region_code="78", age_years=2.1, revenue=22e6, z=-0.5, net_margin=0.03, thin_file=False, dpd30_count=0, dpd90_count=0, max_dpd=0,
         n_obligations=1, bki_total_balance=1.5e6, bki_monthly_payment=70e3, in_liquidation=True,
         product_id="EXP", amount=2e6, term_m=12, purpose="срочные расходы"),
    dict(key="young_ip", title="Молодой ИП без КИ -> ручной разбор", name="ИП Иванова Мария Сергеевна", segment="ip_micro", section="I", okved_class=56,
         region_code="23", age_years=0.4, revenue=4.2e6, z=0.0, net_margin=0.12, turnover_cv=0.4, thin_file=True, dpd30_count=0, dpd90_count=0, max_dpd=0,
         n_obligations=0, bki_total_balance=0, bki_monthly_payment=0, has_tax_debt=False, inquiries_30d=1,
         product_id="EXP", amount=1.2e6, term_m=12, purpose="реклама и маркетинг"),
    dict(key="taxdebt", title="Налоговая задолженность -> условия / контрпредложение", name="ООО «Эталон Продукт»", segment="ooo_micro", section="C", okved_class=10,
         region_code="61", age_years=6.0, revenue=70e6, z=-0.4, net_margin=0.05, thin_file=False, dpd30_count=1, dpd90_count=0, max_dpd=35,
         n_obligations=2, bki_total_balance=6e6, bki_monthly_payment=260e3, has_tax_debt=True, tax_debt_amount=410e3, has_tax_offence=True,
         tax_offence_amount=12e3, product_id="OBOR", amount=8e6, term_m=24, purpose="закупка товара и сырья"),
    dict(key="investment", title="Инвестиционный кредит, сильная компания -> одобрение с оффером", name="ООО «Техно Маш»", segment="ooo_small", section="C", okved_class=25,
         region_code="02", age_years=11.0, revenue=240e6, z=1.6, net_margin=0.12, equity_ratio=0.6, current_ratio=2.1, asset_turnover=1.6, turnover_cv=0.15,
         thin_file=False, dpd30_count=0, dpd90_count=0, max_dpd=0, n_obligations=2, bki_total_balance=25e6, bki_monthly_payment=900e3,
         has_tax_debt=False, product_id="INV", amount=25e6, term_m=60, purpose="покупка оборудования"),
    dict(key="seasonal", title="Сезонный агробизнес -> урезанный краткосрочный кредит", name="ИП Сидоров Николай Андреевич", segment="ip_micro", section="A", okved_class=1,
         region_code="26", age_years=4.5, revenue=18e6, z=0.1, net_margin=0.10, turnover_cv=0.75, season_amp=0.7, thin_file=False, dpd30_count=0,
         dpd90_count=0, max_dpd=0, n_obligations=1, bki_total_balance=2.0e6, bki_monthly_payment=90e3, has_tax_debt=False,
         product_id="OVD", amount=4.5e6, term_m=12, purpose="кассовый разрыв"),
    dict(key="shell", title="Массовый адрес + дисквалификация -> отказ", name="ООО «Берег»", segment="ooo_micro", section="G", okved_class=46,
         region_code="77", age_years=0.9, revenue=30e6, z=-1.2, net_margin=0.02, turnover_cv=0.9, thin_file=True, dpd30_count=0, dpd90_count=0,
         max_dpd=0, n_obligations=0, bki_total_balance=0, bki_monthly_payment=0, mass_address=True, director_disqualified=True, inquiries_30d=2,
         product_id="EXP", amount=2.5e6, term_m=12, purpose="срочные расходы"),
    dict(key="borderline", title="Пограничный -> ручной разбор", name="ООО «Кофеин»", segment="ooo_micro", section="I", okved_class=56,
         region_code="54", age_years=2.5, revenue=28e6, z=-0.1, net_margin=0.04, equity_ratio=0.2, current_ratio=1.0, turnover_cv=0.45, thin_file=False,
         dpd30_count=1, dpd90_count=0, max_dpd=32, n_obligations=2, bki_total_balance=3.5e6, bki_monthly_payment=150e3, has_tax_debt=False,
         product_id="OBOR", amount=4e6, term_m=18, purpose="пополнение оборотных средств"),
    dict(key="inconsistent", title="Заявленная выручка не бьётся с оборотами -> уточнение данных", name="ИП Козлова Анна Дмитриевна", segment="ip_micro", section="M", okved_class=74,
         region_code="63", age_years=2.0, revenue=3.0e6, z=0.2, net_margin=0.15, turnover_cv=0.3, thin_file=False, dpd30_count=0, dpd90_count=0,
         max_dpd=0, n_obligations=0, bki_total_balance=0, bki_monthly_payment=0, has_tax_debt=False, declared_revenue=30e6,
         product_id="OBOR", amount=3e6, term_m=12, purpose="пополнение оборотных средств"),
]


EXT_DEFAULTS = dict(has_tax_debt=False, tax_debt_amount=0.0, has_tax_offence=False, tax_offence_amount=0.0, arbitration_cases=0,
                    arbitration_amount=0.0, in_liquidation=False, bankruptcy_case=False, director_disqualified=False,
                    mass_address=False, account_suspended=False, inquiries_30d=0, current_overdue=False)


def apply_personas(df, cal):
    """Перезаписывает первые строки df заданными значениями; выводимые поля пересчитываются."""
    prod = PRODUCTS.set_index("product_id")
    for i, p in enumerate(PERSONAS):
        row = {**EXT_DEFAULTS, **{k: v for k, v in p.items() if k not in ("key", "title", "section", "name")}}
        for k, v in row.items():
            if k in df.columns:
                if df[k].dtype != object and isinstance(v, str):
                    df[k] = df[k].astype(object)
                df.at[i, k] = v
        ip = p["segment"] == "ip_micro"
        rev = p["revenue"]
        df.at[i, "okved_section"] = p["section"]
        df.at[i, "region"] = REGIONS[p["region_code"]]
        df.at[i, "persona_key"], df.at[i, "persona_title"] = p["key"], p["title"]
        df.at[i, "app_date"] = TODAY
        df.at[i, "reg_date"] = TODAY - timedelta(days=int(p["age_years"] * 365.25))
        # идентификаторы: фиксированные, с корректными контрольными суммами
        pref = f"{p['region_code']}99"
        inn = inn12(pref, 900001 + i) if ip else inn10(pref, 90001 + i)
        yr = df.at[i, "reg_date"].year
        df.at[i, "inn"] = inn
        df.at[i, "ogrn"] = ogrnip(yr, p["region_code"], 900001 + i) if ip else ogrn(yr, p["region_code"], 900001 + i)
        # баланс / отчётность
        at = p.get("asset_turnover", float(df.at[i, "asset_turnover"]))
        er = p.get("equity_ratio", float(df.at[i, "equity_ratio"]))
        ta = rev / at
        df.at[i, "asset_turnover"], df.at[i, "equity_ratio"] = at, er
        df.at[i, "total_assets"], df.at[i, "equity"] = round(ta, -3), round(er * ta, -3)
        df.at[i, "liabilities"], df.at[i, "debt_ratio"] = round(ta * (1 - er), -3), 1 - er
        df.at[i, "net_profit"] = round(rev * p["net_margin"], -3)
        df.at[i, "roa"] = p["net_margin"] * at
        df.at[i, "declared_revenue"] = p.get("declared_revenue", rev)
        df.at[i, "has_bank_statement"] = p.get("has_bank_statement", True)
        df.at[i, "has_financial_statements"] = p.get("has_financial_statements", not ip)
        df.at[i, "applicant_inn_input"] = inn
        df.at[i, "employees"] = max(1, int(round(rev / REV_PER_EMP[p["segment"]])))
        # скрытая «середина» нормальных скоров -> предсказуемый PD персонажа
        for j, f in enumerate(cal.feat):
            df.at[i, "u_" + f] = cal.load[j] * p["z"]
        # имя и производные
        df.at[i, "name"] = p["name"]
        df.at[i, "legal_form"] = "ИП" if ip else "ООО"
        df.at[i, "director"] = p["name"][3:] if ip else df.at[i, "director"]
        df.at[i, "founders_count"] = 0 if ip else max(1, int(df.at[i, "founders_count"]))
        df.at[i, "okved"] = f"{p['okved_class']:02d}.11"
        df.at[i, "status"] = ("Банкротство" if df.at[i, "bankruptcy_case"] else
                              "В процессе ликвидации" if df.at[i, "in_liquidation"] else "Действует")
        # параметры заявки
        pid = p["product_id"]
        rate = float((prod.at[pid, "rate_from"] + prod.at[pid, "rate_to"]) / 2)
        df.at[i, "requested_rate"] = round(rate, 4)
        df.at[i, "new_payment"] = round(p["amount"] * (rate / 12) / (1 - (1 + rate / 12) ** (-p["term_m"])), -2)
        df.at[i, "greedy_request"] = p["key"] == "greedy"
    return df


def finalize_demo(df):
    df.loc[: len(PERSONAS) - 1, "is_demo"] = True
    df["is_demo"] = df["is_demo"].fillna(False).astype(bool)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    cal = Cal()

    n = args.n + len(PERSONAS)
    df = make_population(n, rng, cal)
    days = (HIST_END - HIST_START).days
    app_dates = [HIST_START + timedelta(days=int(d)) for d in rng.integers(0, days + 1, n)]
    df = build_company_tables(df, rng, cal, app_dates)
    df = build_applications(df, rng, cal)
    df = assign_ids(df, rng)
    df = make_names(df, rng)
    df["persona_key"] = None
    df["persona_title"] = None
    df = apply_personas(df, cal)
    df = make_dirty(df, rng)
    df = finalize_demo(df)

    # персонажи не участвуют в калибровке доли дефолтов; вероятность дефолта считаем для всех
    pd_, intercept = compute_pd(df.loc[~df.is_demo].reset_index(drop=True), cal, rng)
    df.loc[~df.is_demo, "pd_true"] = pd_
    pd_demo, _ = compute_pd(df.loc[df.is_demo].reset_index(drop=True), cal, rng, intercept, noise=False)
    df.loc[df.is_demo, "pd_true"] = pd_demo
    df["default_12m"] = (rng.random(len(df)) < df["pd_true"]).astype(int)
    df.loc[df.is_demo, "default_12m"] = (df.loc[df.is_demo, "pd_true"] > 0.5).astype(int)

    monthly, bki = expand_tables(df, rng)

    companies = df[["inn", "ogrn", "name", "legal_form", "okved", "okved_section", "region_code", "region", "reg_date", "status",
                    "employees", "director", "founders_count", "mass_address", "segment", "is_demo", "persona_key"]].copy()
    companies.to_csv(OUT / "companies.csv", index=False)
    fin_cols = ["inn", "revenue", "declared_revenue", "net_profit", "net_margin", "total_assets_reported", "equity_reported",
                "liabilities_reported", "debt_ratio_reported", "equity_ratio_reported", "roa_reported", "current_ratio_reported",
                "turnover_cv"]
    fin = df[fin_cols].rename(columns=lambda c: c.replace("_reported", "")).copy()
    miss_rng = np.random.default_rng(args.seed + 1)
    for c in ("net_margin", "current_ratio", "equity"):
        fin.loc[(miss_rng.random(len(fin)) < 0.02) & ~df.is_demo.to_numpy(), c] = np.nan
    fin.to_csv(OUT / "financials.csv", index=False)
    monthly.to_csv(OUT / "account_turnover_monthly.csv", index=False)
    bki.to_csv(OUT / "bki_obligations.csv", index=False)
    df[["inn", "thin_file", "n_obligations", "bki_total_balance", "bki_monthly_payment", "dpd30_count", "dpd90_count", "max_dpd",
        "current_overdue", "inquiries_30d"]].to_csv(OUT / "bki_summary.csv", index=False)
    df[["inn", "has_tax_debt", "tax_debt_amount", "has_tax_offence", "tax_offence_amount", "arbitration_cases", "arbitration_amount",
        "in_liquidation", "bankruptcy_case", "director_disqualified", "mass_address", "account_suspended"]].to_csv(OUT / "external_checks.csv", index=False)
    PRODUCTS.to_csv(OUT / "products.csv", index=False)
    app = df[["inn", "applicant_inn_input", "app_date", "product_id", "amount", "term_m", "purpose", "requested_rate", "new_payment",
              "has_bank_statement", "has_financial_statements", "greedy_request", "is_demo"]].copy()
    app.insert(0, "application_id", [f"APP-{i + 1:06d}" for i in range(len(app))])
    app.to_csv(OUT / "applications.csv", index=False)
    df[["inn", "default_12m"]].assign(app_date=df["app_date"]).to_csv(OUT / "labels.csv", index=False)

    demo = df.loc[df.is_demo, ["inn", "name", "persona_key", "persona_title"]].copy()
    demo["login"] = [f"demo{i + 1:02d}@alfa-demo.test" for i in range(len(demo))]
    demo["password"] = "Demo#2026"
    demo.to_csv(OUT / "demo_accounts.csv", index=False)
    (OUT / "demo_personas.json").write_text(json.dumps(
        [{**{"inn": r.inn, "login": r.login}, "title": r.persona_title, "name": r.name, "key": r.persona_key} for r in demo.itertuples()],
        ensure_ascii=False, indent=1), encoding="utf-8")

    # служебное: полная таблица для обучения (в API не отдаётся)
    df.drop(columns=[c for c in df.columns if c.startswith("u_")]).to_parquet(OUT / "training_full.parquet", index=False)
    print(f"компаний: {len(df)}, доля дефолтов: {df.default_12m.mean():.3f}, интерсепт: {intercept:.3f}")


if __name__ == "__main__":
    main()
