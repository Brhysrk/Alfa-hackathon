"""Монотонный биннинг и WoE (fine classing -> coarse classing), как в классической методике скоркарт.

WoE = ln(доля «хороших» в бине / доля «плохих» в бине): чем выше WoE, тем надёжнее бин.
Интервалы числовых признаков правые-замкнутые: бин i = (edges[i-1]; edges[i]].
Пропуски — отдельный бин; если пропусков мало, им присваивается WoE худшего бина (консервативно).
"""
import math

import numpy as np
from scipy.stats import spearmanr

SMOOTH = 0.5
MIN_MISSING = 50          # меньше наблюдений с пропуском -> WoE худшего бина
OTHER = "_OTHER"


def _nice(v):
    """Округление границы до 2 значащих цифр, чтобы таблица баллов читалась."""
    if v == 0 or not np.isfinite(v):
        return float(v)
    p = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return float(round(v / p) * p)


def _woe(good, bad, G, B):
    return math.log(((good + SMOOTH) / (G + SMOOTH)) / ((bad + SMOOTH) / (B + SMOOTH)))


def _chi2(a, b):
    """Хи-квадрат для двух соседних бинов (n, bad)."""
    n1, b1 = a
    n2, b2 = b
    n, bt = n1 + n2, b1 + b2
    if bt == 0 or bt == n:
        return 0.0
    s = 0.0
    for nn, bb in ((n1, b1), (n2, b2)):
        eb = nn * bt / n
        eg = nn - eb
        s += (bb - eb) ** 2 / max(eb, 1e-9) + ((nn - bb) - eg) ** 2 / max(eg, 1e-9)
    return s


def fit_numeric(x, y, max_bins=6, min_share=0.05, n_init=20, direction="auto"):
    x = np.asarray(x, float)
    y = np.asarray(y, int)
    ok = ~np.isnan(x)
    xs, ys = x[ok], y[ok]
    edges = sorted({_nice(e) for e in np.quantile(xs, np.linspace(0, 1, n_init + 1)[1:-1])})
    edges = [e for e in edges if xs.min() <= e < xs.max()]

    def stats(ed):
        idx = np.searchsorted(ed, xs, side="left")
        return [[int((idx == i).sum()), int(ys[idx == i].sum())] for i in range(len(ed) + 1)]

    st = stats(edges)
    # убираем пустые
    while any(s[0] == 0 for s in st) and edges:
        i = next(i for i, s in enumerate(st) if s[0] == 0)
        edges.pop(min(i, len(edges) - 1))
        st = stats(edges)
    if direction == "auto":
        rho = spearmanr(xs, ys).statistic if len(np.unique(xs)) > 1 else 0.0
        direction = "asc" if (rho if np.isfinite(rho) else 0) >= 0 else "desc"   # asc: риск растёт с x

    def merge(i):            # слить бин i и i+1
        edges.pop(i)
        st[i] = [st[i][0] + st[i + 1][0], st[i][1] + st[i + 1][1]]
        st.pop(i + 1)

    n_total = len(xs)
    # 1) минимальная доля бина
    while len(st) > 1:
        small = [i for i, s in enumerate(st) if s[0] < min_share * n_total]
        if not small:
            break
        i = small[0]
        if i == len(st) - 1:
            merge(i - 1)
        elif i == 0:
            merge(0)
        else:
            r = st[i][1] / st[i][0]
            left = abs(st[i - 1][1] / st[i - 1][0] - r)
            right = abs(st[i + 1][1] / st[i + 1][0] - r)
            merge(i - 1 if left <= right else i)
    # 2) монотонность доли «плохих»
    if direction in ("asc", "desc"):
        sign = 1 if direction == "asc" else -1
        changed = True
        while changed and len(st) > 1:
            changed = False
            for i in range(len(st) - 1):
                r1, r2 = st[i][1] / st[i][0], st[i + 1][1] / st[i + 1][0]
                if sign * (r2 - r1) < 0:
                    merge(i)
                    changed = True
                    break
    # 3) не больше max_bins: сливаем самые похожие соседние бины
    while len(st) > max_bins:
        i = int(np.argmin([_chi2(st[j], st[j + 1]) for j in range(len(st) - 1)]))
        merge(i)

    G, B = int((y == 0).sum()), int((y == 1).sum())
    bins = [{"n": n, "bad": b, "woe": _woe(n - b, b, G, B)} for n, b in st]
    miss_n, miss_b = int((~ok).sum()), int(y[~ok].sum())
    worst = min(b["woe"] for b in bins)
    missing = {"n": miss_n, "bad": miss_b,
               "woe": _woe(miss_n - miss_b, miss_b, G, B) if miss_n >= MIN_MISSING else worst}
    spec = {"type": "numeric", "edges": edges, "bins": bins, "missing": missing, "direction": direction}
    spec["iv"] = information_value(spec, G, B)
    return spec


def fit_categorical(x, y, max_bins=5, min_share=0.01):
    x = np.asarray(x, object)
    y = np.asarray(y, int)
    cats, counts = np.unique(x.astype(str), return_counts=True)
    n = len(x)
    keep = {c for c, k in zip(cats, counts) if k >= min_share * n}
    xm = np.array([v if v in keep else OTHER for v in x.astype(str)], object)
    groups = []
    for c in sorted(set(xm)):
        m = xm == c
        groups.append([[c], int(m.sum()), int(y[m].sum())])
    groups.sort(key=lambda g: g[2] / g[1])
    while len(groups) > max_bins:
        i = int(np.argmin([_chi2((groups[j][1], groups[j][2]), (groups[j + 1][1], groups[j + 1][2])) for j in range(len(groups) - 1)]))
        a, b = groups[i], groups.pop(i + 1)
        groups[i] = [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
    G, B = int((y == 0).sum()), int((y == 1).sum())
    bins = [{"categories": g[0], "n": g[1], "bad": g[2], "woe": _woe(g[1] - g[2], g[2], G, B)} for g in groups]
    spec = {"type": "categorical", "bins": bins}
    spec["iv"] = information_value(spec, G, B)
    return spec


def information_value(spec, G, B):
    rows = list(spec["bins"]) + ([spec["missing"]] if spec.get("missing", {}).get("n") else [])
    iv = 0.0
    for r in rows:
        pg, pb = (r["n"] - r["bad"] + SMOOTH) / (G + SMOOTH), (r["bad"] + SMOOTH) / (B + SMOOTH)
        iv += (pg - pb) * math.log(pg / pb)
    return iv


def bin_index(spec, v):
    """Индекс бина для одного значения; -1 = пропуск (числовые) ; для категорий неизвестное -> группа _OTHER/худшая."""
    if spec["type"] == "numeric":
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return -1
        import bisect
        return bisect.bisect_left(spec["edges"], float(v))
    s = str(v)
    for i, b in enumerate(spec["bins"]):
        if s in b["categories"]:
            return i
    for i, b in enumerate(spec["bins"]):
        if OTHER in b["categories"]:
            return i
    return min(range(len(spec["bins"])), key=lambda i: spec["bins"][i]["woe"])


def transform(spec, values):
    """Векторно: значения -> (индексы бинов, WoE)."""
    idx = np.array([bin_index(spec, v) for v in values])
    woe = np.array([spec["missing"]["woe"] if i == -1 else spec["bins"][i]["woe"] for i in idx])
    return idx, woe


def bin_labels(spec, binary=False, fmt=None):
    fmt = fmt or (lambda v: f"{v:,.4g}".replace(",", " "))
    if spec["type"] == "categorical":
        return [", ".join(sorted(b["categories"])).replace(OTHER, "прочие") for b in spec["bins"]]
    e = spec["edges"]
    if binary and e == [0.0]:
        return ["нет", "да"]
    labels = []
    for i in range(len(e) + 1):
        if i == 0:
            labels.append(f"≤ {fmt(e[0])}" if e else "все значения")
        elif i == len(e):
            labels.append(f"> {fmt(e[-1])}")
        else:
            labels.append(f"({fmt(e[i - 1])}; {fmt(e[i])}]")
    return labels
