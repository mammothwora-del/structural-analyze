"""The roof outline along a line (house_roof._Outline.on_line), against the plain roof surface at single points."""
import numpy as np
import pytest

from structural.generator import generate
from structural.house_roof import _Outline

PLANS = {
    "L": [(0, 0), (1, 0), (2, 0), (0, 1), (0, 2)],
    "U": [(0, 0), (1, 0), (2, 0), (0, 1), (2, 1), (0, 2), (2, 2)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1), (1, 2)],
    "ring": [(i, j) for i in range(3) for j in range(3) if (i, j) != (1, 1)],
}
GRIDS = [([0, 4, 8, 12], [0, 4, 8, 12]), ([0, 3.18, 5.61, 9.61], [0, 3.5, 7.0, 12.559677002429442])]


@pytest.mark.parametrize("kind", ["hip", "gable"])
@pytest.mark.parametrize("plan", PLANS)
@pytest.mark.parametrize("grid", GRIDS)
def test_line_test_agrees_with_the_roof_surface(plan, kind, grid):
    xs, ys = grid
    ol = _Outline(PLANS[plan], xs, ys, lambda i, j: False)
    ol.classify(kind, "x")
    rng = np.random.default_rng(3)
    for e in ol.eaves:
        for a in rng.uniform(0, e.L, 8):
            q0 = e.p0 + a * e.d
            ok, end = ol.on_line(q0, e.n, 0.0, 1.0, own=e)
            plain = lambda s: ol.inside(q0 + s * e.n) and ol.reach(e, q0 + s * e.n) is not None and ol.height(q0 + s * e.n)[0] >= s - 1e-9
            for s in rng.uniform(0, 8, 25):
                assert ok(s) == plain(s)
            top = ol.top(e, a)
            assert top > 0 and top == pytest.approx(end(1e-7))
            for f in (0.02, 0.5, 0.98):
                assert plain(f * top)
            assert not plain(top + 1e-6)          # the slope stops there: ridge, hip or valley


def test_rafter_at_an_inner_corner_does_not_depend_on_rounding():
    """The rafter that starts at a re-entrant corner of the eaves, with sums of spans that are not round numbers."""
    m = generate({"type": "house", "plan": [["##", "#."]], "story_heights": [3.0], "x_spans": [3.18, 4.0], "y_spans": [3.5, 5.559677002429442],
                  "roof_type": "hip", "overhang": 0.5, "balconies": [], "stairs": "none"})
    at = {n["id"]: (n["x"], n["y"]) for n in m["nodes"]}
    corners = [(x, y) for x, y in at.values() if abs(x - 3.18) < 1e-6 and (abs(y - 3.5) < 1e-6 or abs(y - 5.559677) < 1e-5)]
    assert corners
    c = corners[0]
    dirs = set()
    for e in m["elements"]:
        if e["role"] != "rafter":
            continue
        p, q = at[e["i"]], at[e["j"]]
        for u, v in ((p, q), (q, p)):
            if np.hypot(u[0] - c[0], u[1] - c[1]) < 1e-6:
                d = np.subtract(v, u)
                dirs.add(tuple(np.round(d / np.linalg.norm(d)).astype(int)) if min(abs(d)) < 1e-6 else "valley")
    # one rafter up each of the two slopes that meet at the corner, and the valley rafter
    assert "valley" in dirs and len([d for d in dirs if d != "valley" and d[0]]) >= 1 and len([d for d in dirs if d != "valley" and d[1]]) >= 1
