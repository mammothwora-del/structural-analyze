"""Shell mesh grading next to the panel edges (beam lines) and the coarse-mesh warning."""
import numpy as np
import pytest

from structural.analysis import analyze
from structural.house import generate_house
from structural.mesh import COARSE_EDGE, MIN_MESH, _subdivide

# one 3 x 3 m room on two storeys: the floor-2 slab sits on four beams that also carry the outside walls
ROOM = {"x_spans": [3.0], "y_spans": [3.0], "story_heights": [3.0, 3.0], "plan": [["#"], ["#"]]}


def test_graded_lines_refine_next_to_the_breaks():
    x = _subdivide([0.0, 3.0, 7.0], 1.0, graded=True)
    d = np.diff(x)
    assert x[0] == 0.0 and x[-1] == 7.0 and 3.0 in x
    assert d.max() <= 1.0 + 1e-12
    assert np.allclose(d[:2], [0.25, 0.5]) and np.allclose(d[-2:], [0.5, 0.25])
    i = int(np.where(np.isclose(x, 3.0))[0][0])
    assert np.allclose(d[i - 2:i + 2], [0.5, 0.25, 0.25, 0.5])
    # short interval: the h/2 layer is dropped first; never smaller than MIN_MESH
    assert np.allclose(np.diff(_subdivide([0.0, 1.5], 1.0, graded=True)), [0.25, 1.0, 0.25])
    assert np.diff(_subdivide([0.0, 3.0], 0.25, graded=True)).min() >= MIN_MESH - 1e-12
    # uniform (grading off) as before
    assert np.allclose(np.diff(_subdivide([0.0, 3.0], 1.0)), 1.0)


def _beam_moments(mesh_size, graded):
    m = generate_house({**ROOM, "mesh_size": mesh_size})
    m["settings"]["mesh_grading"] = graded
    r = analyze(m)
    assert r["ok"] and r["cases"]["SDL"]["equilibrium"]["ok"]
    my = r["cases"]["SDL"]["elements"]["B1"]["My"]
    return max(my), min(my), r


@pytest.fixture(scope="module")
def reference():
    """Fine uniform mesh (0.1 m, 30 elements across)."""
    end, mid, _ = _beam_moments(0.1, False)
    return end, mid


def test_graded_mesh_gives_the_converged_beam_moments(reference):
    end_ref, mid_ref = reference
    for h, tol in ((0.5, 0.01), (1.0, 0.03)):
        end, mid, r = _beam_moments(h, True)
        assert end == pytest.approx(end_ref, rel=tol) and mid == pytest.approx(mid_ref, rel=tol)
        assert not [w for w in r["warnings"] if w.get("code") == "coarse_mesh"]


def test_uniform_coarse_mesh_underestimates_and_warns(reference):
    end_ref, _ = reference
    end, _, r = _beam_moments(0.5, False)
    assert end < 0.95 * end_ref       # beam end moment more than 5 % low with 0.5 m elements along the beam
    w = [w for w in r["warnings"] if w.get("code") == "coarse_mesh"]
    assert len(w) == 1 and w[0]["level"] == "warning" and f"{COARSE_EDGE:.2f} m" in w[0]["message"]


def test_house_default_mesh():
    m = generate_house({})
    assert m["settings"]["mesh_size"] == 0.5 and m["settings"].get("mesh_grading", True)
