"""Калибровка по открытым данным ФНС (потоковый разбор XML прямо из zip).

Пишет ml/calibration/fns.json. Персональные данные (ФИО ИП) не читаются и не сохраняются,
сохраняются только агрегаты.

Запуск: python ml/calibrate_fns.py
"""
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

RAW = Path(__file__).parent / "data" / "raw" / "fns"
OUT = Path(__file__).parent / "calibration"
OUT.mkdir(exist_ok=True)

DOC = re.compile(r"<Документ\b(.*?)</Документ>", re.S)
INN = re.compile(r'ИНН(?:ЮЛ|ФЛ)="(\d+)"')
QUANTILES = [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99]


def docs(zip_path, step=1, offset=0):
    """Итерирует документы XML; step/offset — чтобы брать подвыборку файлов."""
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()[offset::step]
        for n in names:
            text = z.read(n).decode("utf-8", "ignore")
            for m in DOC.finditer(text):
                yield m.group(0)


def qs(values):
    a = np.asarray(values, dtype=float)
    if len(a) == 0:
        return {}
    return {str(q): float(np.quantile(a, q)) for q in QUANTILES} | {"n": int(len(a))}


def revexp():
    """ИНН -> (доход, расход). Универсум компаний, сдавших отчётность."""
    data = {}
    rx = re.compile(r'СумДоход="([\d.]+)"\s+СумРасход="([\d.]+)"')
    for d in docs(RAW / "revexp.zip"):
        i = INN.search(d)
        r = rx.search(d)
        if i and r:
            data[i.group(1)] = (float(r.group(1)), float(r.group(2)))
    return data


def debtam():
    """ИНН -> суммарная недоимка (нал+пени+штраф), руб."""
    rx = re.compile(r'ОбщСумНедоим="([\d.]+)"')
    data = {}
    for d in docs(RAW / "debtam.zip"):
        i = INN.search(d)
        if i:
            data[i.group(1)] = sum(float(x) for x in rx.findall(d))
    return data


def taxoffence():
    rx = re.compile(r'СумШтраф\w*="([\d.]+)"')
    data = {}
    for d in docs(RAW / "taxoffence.zip"):
        i = INN.search(d)
        r = rx.search(d)
        if i and r:
            data[i.group(1)] = float(r.group(1))
    return data


def paytax(rev, step=3):
    """Налоговая нагрузка = уплаченные налоги / доход, по подвыборке файлов."""
    rx = re.compile(r'СумУплНал="([\d.]+)"|СумУпл\w*="([\d.]+)"')
    burdens, taxes = [], []
    for d in docs(RAW / "paytax.zip", step=step):
        i = INN.search(d)
        if not i or i.group(1) not in rev:
            continue
        total = 0.0
        for a, b in rx.findall(d):
            total += float(a or b)
        income = rev[i.group(1)][0]
        if income > 0:
            burdens.append(total / income)
            taxes.append(total)
    return burdens, taxes


def rsmp(step=25):
    """Структура реестра МСП: ИП/ЮЛ, категория, регион, ОКВЭД-раздел, возраст, новая."""
    seg = Counter()
    region = Counter()
    okved2 = Counter()
    age_years = defaultdict(list)
    new_share = Counter()
    rx_doc = re.compile(
        r'ДатаВклМСП="(\d\d)\.(\d\d)\.(\d{4})"\s+ВидСубМСП="(\d)"\s+КатСубМСП="(\d)"\s+ПризНовМСП="(\d)"')
    rx_reg = re.compile(r'<СведМН КодРегион="(\d+)"')
    rx_okved = re.compile(r'<СвОКВЭДОсн КодОКВЭД="([\d.]+)"')
    for d in docs(RAW / "rsmp.zip", step=step):
        m = rx_doc.search(d)
        if not m:
            continue
        dd, mm, yy, kind, cat, new = m.groups()
        seg[(kind, cat)] += 1
        new_share[new] += 1
        r = rx_reg.search(d)
        if r:
            region[r.group(1)] += 1
        o = rx_okved.search(d)
        if o:
            okved2[o.group(1).split(".")[0]] += 1
        age_years[(kind, cat)].append(2026.8 - (int(yy) + int(mm) / 12))
    return {
        "segments": {f"{k}_{c}": n for (k, c), n in seg.items()},
        "region_code_share": dict(region.most_common(40)),
        "okved_class_share": dict(okved2.most_common(60)),
        "new_flag": dict(new_share),
        "years_in_registry": {f"{k}_{c}": qs(v) for (k, c), v in age_years.items()},
    }


def main():
    out = {}
    print("revexp...")
    rev = revexp()
    out["universe_revexp"] = len(rev)
    inc = [v[0] for v in rev.values() if v[0] > 0]
    exp = [v[1] for v in rev.values() if v[0] > 0]
    out["income_rub"] = qs(inc)
    margin = [(a - b) / a for a, b in rev.values() if a > 0]
    out["margin_income_minus_expense"] = qs(margin)

    print("debtam...")
    debt = debtam()
    inter = [debt[i] for i in debt if i in rev]
    out["tax_debt"] = {
        "firms_with_debt_record": len(debt),
        "share_of_universe_any": len(inter) / max(len(rev), 1),
        "share_of_universe_ge_10k": sum(x >= 10_000 for x in inter) / max(len(rev), 1),
        "share_of_universe_ge_100k": sum(x >= 100_000 for x in inter) / max(len(rev), 1),
        "amount_rub_given_debt": qs([x for x in inter if x > 0]),
    }

    print("taxoffence...")
    off = taxoffence()
    out["tax_offence"] = {
        "firms": len(off),
        "share_of_universe": sum(i in rev for i in off) / max(len(rev), 1),
        "amount_rub": qs(list(off.values())),
    }

    print("paytax (подвыборка)...")
    burdens, taxes = paytax(rev)
    out["tax_burden"] = {"ratio_to_income": qs(burdens), "taxes_rub": qs(taxes)}

    print("rsmp (подвыборка)...")
    out["rsmp"] = rsmp()

    (OUT / "fns.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK ->", OUT / "fns.json")


if __name__ == "__main__":
    main()
