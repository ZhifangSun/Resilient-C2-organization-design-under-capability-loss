"""Dependency-free statistics for the manuscript.

Implements the tests reported in Section VII: bootstrap confidence intervals,
Welch's unequal-variance t test, the Mann-Whitney U test with tie correction,
Cliff's delta effect size, Cohen's d, and Holm-Bonferroni correction.  Only the
standard library is used, so the numbers can be recomputed anywhere.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Descriptive statistics
# ---------------------------------------------------------------------------
def mean(x: Sequence[float]) -> float:
    return sum(x) / len(x) if x else float("nan")


def sd(x: Sequence[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    m = mean(x)
    return math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1))


def sem(x: Sequence[float]) -> float:
    return sd(x) / math.sqrt(len(x)) if len(x) > 1 else 0.0


def quantile(x: Sequence[float], q: float) -> float:
    if not x:
        return float("nan")
    s = sorted(x)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac


# ---------------------------------------------------------------------------
# Distributions
# ---------------------------------------------------------------------------
def norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _betacf(a: float, b: float, x: float, itmax: int = 200,
            eps: float = 3.0e-12) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    h = d
    for m in range(1, itmax + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function I_x(a, b)."""

    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_sf(t: float, df: float) -> float:
    """Upper tail probability P(T > t) for Student's t."""

    if df <= 0:
        return float("nan")
    x = df / (df + t * t)
    p = 0.5 * betainc(df / 2.0, 0.5, x)
    return p if t >= 0 else 1.0 - p


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def welch_t(a: Sequence[float], b: Sequence[float]) -> Dict[str, float]:
    """Welch's unequal-variance t test (two-sided)."""

    n1, n2 = len(a), len(b)
    m1, m2 = mean(a), mean(b)
    v1, v2 = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(v1 / n1 + v2 / n2)
    if se < 1e-15:
        return {"t": 0.0, "df": float(n1 + n2 - 2), "p": 1.0, "se": 0.0}
    t = (m1 - m2) / se
    df = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    p = 2.0 * t_sf(abs(t), df)
    return {"t": t, "df": df, "p": min(1.0, p), "se": se}


def _ranked(values: Sequence[float]) -> List[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def mann_whitney(a: Sequence[float], b: Sequence[float]) -> Dict[str, float]:
    """Mann-Whitney U test, two-sided, normal approximation with tie correction."""

    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"U": float("nan"), "z": 0.0, "p": 1.0}
    combined = list(a) + list(b)
    ranks = _ranked(combined)
    r1 = sum(ranks[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u = min(u1, n1 * n2 - u1)
    mu = n1 * n2 / 2.0
    # tie correction
    counts: Dict[float, int] = {}
    for v in combined:
        counts[v] = counts.get(v, 0) + 1
    tie = sum(c ** 3 - c for c in counts.values())
    var = n1 * n2 / 12.0 * ((n1 + n2 + 1) - tie / ((n1 + n2) * (n1 + n2 - 1)))
    if var <= 0:
        return {"U": u, "z": 0.0, "p": 1.0}
    z = (u - mu + 0.5) / math.sqrt(var)
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    return {"U": u, "z": z, "p": min(1.0, max(0.0, p))}


def cliffs_delta(a: Sequence[float], b: Sequence[float]) -> float:
    """Cliff's delta: P(a > b) - P(a < b); range [-1, 1]."""

    if not a or not b:
        return 0.0
    gt = lt = 0
    for x in a:
        for y in b:
            if x > y:
                gt += 1
            elif x < y:
                lt += 1
    return (gt - lt) / (len(a) * len(b))


def cohens_d(a: Sequence[float], b: Sequence[float]) -> float:
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return 0.0
    s = math.sqrt(((n1 - 1) * sd(a) ** 2 + (n2 - 1) * sd(b) ** 2) / (n1 + n2 - 2))
    return (mean(a) - mean(b)) / s if s > 1e-12 else 0.0


def bootstrap_ci(x: Sequence[float], stat=mean, n_boot: int = 4000,
                 alpha: float = 0.05, seed: int = 12345) -> Tuple[float, float]:
    """Percentile bootstrap confidence interval."""

    if len(x) < 2:
        v = mean(x) if x else float("nan")
        return (v, v)
    rng = random.Random(seed)
    n = len(x)
    stats = []
    for _ in range(n_boot):
        sample = [x[rng.randrange(n)] for _ in range(n)]
        stats.append(stat(sample))
    lo = quantile(stats, alpha / 2.0)
    hi = quantile(stats, 1.0 - alpha / 2.0)
    return (lo, hi)


def holm(pvalues: Sequence[float]) -> List[float]:
    """Holm-Bonferroni step-down adjusted p values."""

    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = (m - rank) * pvalues[idx]
        running = max(running, val)
        adjusted[idx] = min(1.0, running)
    return adjusted


def paired_diff(a: Sequence[float], b: Sequence[float]) -> List[float]:
    return [x - y for x, y in zip(a, b)]


def effect_label(delta: float) -> str:
    d = abs(delta)
    if d < 0.147:
        return "negligible"
    if d < 0.33:
        return "small"
    if d < 0.474:
        return "medium"
    return "large"


def summarise(x: Sequence[float], seed: int = 7) -> Dict[str, float]:
    lo, hi = bootstrap_ci(x, seed=seed)
    return {"n": len(x), "mean": mean(x), "sd": sd(x), "ci_lo": lo, "ci_hi": hi,
            "min": min(x) if x else float("nan"),
            "max": max(x) if x else float("nan")}

def paired_t(a, b) -> Dict[str, float]:
    """Paired t test on the per-seed differences of two equal-length samples."""

    n = min(len(a), len(b))
    if n < 2:
        return {"t": 0.0, "df": max(1, n - 1), "p": 1.0, "dz": 0.0}
    d = [a[i] - b[i] for i in range(n)]
    md = mean(d)
    sdv = sd(d)
    if sdv < 1e-15:
        return {"t": 0.0, "df": n - 1, "p": 1.0, "dz": 0.0}
    t = md / (sdv / math.sqrt(n))
    p = 2.0 * t_sf(abs(t), n - 1)
    return {"t": t, "df": n - 1, "p": min(1.0, p), "dz": md / sdv}


def wilcoxon(a, b) -> Dict[str, float]:
    """Wilcoxon signed-rank test on paired differences, normal approximation.

    Zero differences are discarded, as in the standard procedure.  Ties in the
    absolute differences receive average ranks, and the variance is corrected
    for them.
    """

    n = min(len(a), len(b))
    if n < 2:
        return {"W": 0.0, "z": 0.0, "p": 1.0}
    d = [a[i] - b[i] for i in range(n)]
    keep = [x for x in d if abs(x) > 1e-12]
    m = len(keep)
    if m < 2:
        return {"W": 0.0, "z": 0.0, "p": 1.0}
    ranks = _ranked([abs(x) for x in keep])
    w_plus = sum(r for r, x in zip(ranks, keep) if x > 0)
    mu = m * (m + 1) / 4.0
    counts: Dict[float, int] = {}
    for x in keep:
        counts[abs(x)] = counts.get(abs(x), 0) + 1
    tie = sum(c ** 3 - c for c in counts.values())
    var = m * (m + 1) * (2 * m + 1) / 24.0 - tie / 48.0
    if var <= 0:
        return {"W": w_plus, "z": 0.0, "p": 1.0}
    z = (w_plus - mu - 0.5) / math.sqrt(var)
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    return {"W": w_plus, "z": z, "p": min(1.0, max(0.0, p))}
