"""Cutting plan: which pieces are cut from which stock bar, so that the length bought is as small as possible (one-dimensional cutting stock).

Two plans are made and the shorter one is kept:
  * first fit decreasing: the longest piece first, into the first bar with room;
  * column generation (Gilmore and Gomory): cutting patterns are added while one lowers the cost of the linear relaxation, then whole bars are
    chosen among them by integer programming, and what is left over of a pattern beyond the pieces needed becomes offcut.
The linear relaxation also gives a lower bound: no plan can buy less than that. Lengths are whole millimetres; the bars are cut with a shear, so
a cut takes no length (a saw would).
"""
from __future__ import annotations

import math
from collections import Counter
from functools import reduce

import numpy as np

SLACK = 1e-7
MILP_SECONDS = 4.0


def _first_fit(items: list[int], stocks: list[int]) -> list[tuple[int, tuple[int, ...]]]:
    """[(stock, pieces)] with the longest stock, then every bar changed to the shortest stock that still holds it."""
    big, bars, room = max(stocks), [], []
    for v in sorted(items, reverse=True):
        k = next((i for i, q in enumerate(room) if q >= v), None)
        if k is None:
            bars.append([])
            room.append(big)
            k = len(bars) - 1
        bars[k].append(v)
        room[k] -= v
    return [(min(s for s in stocks if s >= sum(b)), tuple(b)) for b in bars]


def _knapsack(L: list[int], value: np.ndarray, most: list[int], cap: int) -> tuple[float, tuple[int, ...]]:
    """Most valuable pattern (number of every length) for one bar of ``cap``; at most ``most`` pieces of a length."""
    best = np.zeros(cap + 1)
    took = []
    for l, v, m in zip(L, value, most):
        n = np.zeros(cap + 1, dtype=np.int32)
        if v > SLACK:
            left, k = min(m, cap // l), 1
            while left > 0:                              # the pieces in groups of 1, 2, 4 ...
                q = min(k, left)
                w = q * l
                if w > cap:
                    break
                new = best.copy()
                new[w:] = np.maximum(best[w:], best[:cap + 1 - w] + q * v)
                up = new > best + 1e-12
                cnt = n.copy()
                cnt[w:] = np.where(up[w:], n[:cap + 1 - w] + q, n[w:])
                best, n = new, cnt
                left -= q
                k *= 2
        took.append(n)
    c, out = cap, [0] * len(L)
    for i in range(len(L) - 1, -1, -1):
        out[i] = int(took[i][c])
        c -= out[i] * L[i]
    return float(best[cap]), tuple(out)


def _columns(L, D, stocks, rounds=400):
    """(patterns [(stock, counts)], cost of the linear relaxation)."""
    from scipy.optimize import linprog
    cols = {}
    for i, l in enumerate(L):
        s = min(q for q in stocks if q >= l)
        cols[s, tuple(min(s // l, D[i]) if j == i else 0 for j in range(len(L)))] = None
    for s, b in _first_fit([l for l, d in zip(L, D) for _ in range(min(d, 40))], stocks):
        n = Counter(b)
        cols[s, tuple(n[l] for l in L)] = None
    cost = 0.0
    for _ in range(rounds):
        P = list(cols)
        r = linprog([s for s, _ in P], A_ub=-np.array([c for _, c in P], dtype=float).T, b_ub=-np.array(D, dtype=float), method="highs")
        if r.status != 0:
            break
        cost, dual = r.fun, -r.ineqlin.marginals
        new = 0
        for s in stocks:
            v, c = _knapsack(L, dual, D, s)
            if v > s * (1 + 1e-9) + 1e-6 and (s, c) not in cols:
                cols[s, c] = None
                new += 1
        if not new:
            return list(cols), cost
    return list(cols), 0.0                               # not finished: no bound from it


def _integer(L, D, cols):
    """Whole bars of the patterns that hold all pieces at the least length, or None."""
    from scipy.optimize import Bounds, LinearConstraint, milp
    A = np.array([c for _, c in cols], dtype=float).T
    r = milp(np.array([s for s, _ in cols], dtype=float), constraints=LinearConstraint(A, lb=np.array(D, dtype=float)), integrality=np.ones(len(cols)),
             bounds=Bounds(0, np.inf), options={"time_limit": MILP_SECONDS, "mip_rel_gap": 1e-6})
    if r.x is None:
        return None
    left, out = list(D), []
    for (s, c), n in sorted(((q, int(round(v))) for q, v in zip(cols, r.x) if v > 0.5), key=lambda t: (-t[0][0], tuple(-v for v in t[0][1]))):
        for _ in range(n):                               # pieces beyond the need stay on the bar
            use = [min(a, b) for a, b in zip(c, left)]
            left = [b - a for a, b in zip(use, left)]
            b = tuple(l for l, k in zip(L, use) for _ in range(k))
            if b:
                out.append((min(q for q in {s for s, _ in cols} | {s} if q >= sum(b)), b))
    return None if any(left) else out


def cutting_plan(demand: dict[int, int], stocks: list[int]) -> dict:
    """``demand``: {length mm: pieces}, ``stocks``: lengths of the bars on the market, mm. Returns {"bars": [(stock, pieces longest first)], "bought": mm,
    "used": mm, "lower": mm (no plan buys less), "too_long": {length: pieces that fit on no bar}}."""
    stocks = sorted(set(stocks))
    long_ = {l: n for l, n in demand.items() if l > stocks[-1]}
    need = {l: n for l, n in demand.items() if n > 0 and 0 < l <= stocks[-1]}
    if not need:
        return {"bars": [], "bought": 0, "used": 0, "lower": 0, "too_long": long_}
    g = reduce(math.gcd, [*need, *stocks])               # count in the largest unit that divides all lengths
    L = sorted((l // g for l in need), reverse=True)
    D, S = [need[l * g] for l in L], [s // g for s in stocks]
    used = sum(l * d for l, d in zip(L, D))
    best = _first_fit([l for l, d in zip(L, D) for _ in range(d)], S)
    total = lambda b: sum(s for s, _ in b)                                                              # noqa: E731
    unit = reduce(math.gcd, S)
    whole = lambda v: math.ceil(v / unit - 1e-6) * unit                                                 # noqa: E731  only whole bars can be bought
    low = whole(used)
    if total(best) > low:
        cols, lp = _columns(L, D, S)
        low = max(low, whole(lp))
        if total(best) > low:
            other = _integer(L, D, cols)
            if other and total(other) < total(best):
                best = other
    bars = sorted(((s * g, tuple(v * g for v in sorted(b, reverse=True))) for s, b in best), key=lambda t: (-t[0], tuple(-v for v in t[1])))
    return {"bars": bars, "bought": total(best) * g, "used": used * g, "lower": low * g, "too_long": long_}


__all__ = ["cutting_plan"]
