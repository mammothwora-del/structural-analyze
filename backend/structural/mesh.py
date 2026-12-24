"""Shell meshing of slabs and walls and the frame/shell model hand-off.

``build_fe_model(model, slabs_as_shells)`` returns an analysis model in which

* every wall (and every slab when ``slabs_as_shells``) is meshed with 4-node
  shell elements. Axis-aligned rectangular panels share one set of global mesh
  lines per axis, so neighbouring panels, walls and the beams on their edges
  always have matching nodes (a conforming mesh). Other quadrilateral panels get
  a mapped mesh;
* frame members that pass through mesh nodes are split into sub-elements
  ``"<id>~<k>"`` so that slabs and walls are connected to them along their
  length, not just at the corners. Member loads are re-mapped onto the
  sub-elements;
* a member that runs under a panel (not along its edges) gets its own mesh line,
  and so does every member joint on a panel, so a beam added under an existing
  slab carries that slab without the slab having to be divided by hand. The same
  goes for a panel that meets another one inside it (a wall under the middle of a
  slab, a T of two walls), and for a column or beam that passes through a panel;
* area loads on slabs become shell pressure loads (slab self-weight comes from
  the shell's thickness and density in self-weight cases);
* wall base nodes get the wall's base support.

``merge_case`` puts the sub-element results back together under the original
member ids, averages shell resultants at nodes per panel for contour plots,
reports the force each panel delivers to each member (slab -> beam transfer
computed by FEM, not by a tributary assumption) and the forces on horizontal cuts
through every wall (for the wall design).
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .slabs import CONCRETE_DENSITY, members_under
from .solver import element_releases

TOL = 1e-6
# A slab panel whose shell elements along its edges (where the beams are) are wider than COARSE_EDGE gets a
# "coarse_mesh" warning (see docs/conventions.md, "Shell mesh size").
COARSE_EDGE = 0.3                # m
MIN_MESH = 0.1                   # m, smallest shell element size


def _key(p):
    return tuple(int(round(c / 1e-5)) for c in p)


def _axis_aligned(C: np.ndarray):
    """Return (normal_axis, (a1, a2)) if C (4x3) is an axis-aligned rectangle, else None."""
    span = C.max(axis=0) - C.min(axis=0)
    flat = [a for a in range(3) if span[a] < TOL]
    if len(flat) != 1:
        return None
    n = flat[0]
    a1, a2 = [a for a in range(3) if a != n]
    lo, hi = C.min(axis=0), C.max(axis=0)
    for p in C:
        if not ((abs(p[a1] - lo[a1]) < TOL or abs(p[a1] - hi[a1]) < TOL) and
                (abs(p[a2] - lo[a2]) < TOL or abs(p[a2] - hi[a2]) < TOL)):
            return None
    return n, (a1, a2)


def _one_axis(C: np.ndarray):
    """Return (k, axis) if C (4x3) is a rectangle (not axis-aligned) with one pair of sides parallel to a global axis.

    k = 1: sides C0-C1 and C3-C2 run along the axis; k = 3: sides C0-C3 and C1-C2 do. Used for sloping panels such
    as stair flights: along the axis they take the global mesh lines (so they share nodes with the panels and beams
    beside them), across it they are divided on their own."""
    e1, e3 = C[1] - C[0], C[3] - C[0]
    if np.linalg.norm(C[2] - C[0] - e1 - e3) > TOL or abs(e1 @ e3) > TOL * max(1.0, np.linalg.norm(e1) * np.linalg.norm(e3)):
        return None
    for k, e in ((1, e1), (3, e3)):
        nz = [a for a in range(3) if abs(e[a]) > TOL]
        if len(nz) == 1:
            return k, nz[0]
    return None


def _subdivide(breaks, h, graded=False):
    """Mesh lines between consecutive breaks (panel edges), elements no longer than h.

    graded: the first elements next to each break are h/4 and h/2 long (not below MIN_MESH), then equal elements of
    at most h. Beams and columns sit on the panel edges, and the slab bends sharply next to them: a uniform coarse mesh
    there makes the slab too stiff along the beam and the beam moments come out too low (docs/conventions.md)."""
    layers = [s for s in (h / 4, h / 2) if s >= MIN_MESH - 1e-12] if graded else []
    out = []
    for a, b in zip(breaks[:-1], breaks[1:]):
        L = b - a
        edge = list(layers)
        while edge and L < 2 * sum(edge) + h / 2 - 1e-9:   # short interval: drop the larger layer first
            edge.pop()
        mid = L - 2 * sum(edge)
        m = max(1, math.ceil(mid / h - 1e-9))
        seg = edge + [mid / m] * m + edge[::-1]
        out += list(a + np.concatenate([[0.0], np.cumsum(seg[:-1])]))
    out.append(breaks[-1])
    return np.array(out)


def _member_lines(panels, elements, xyz, breaks):
    """Add mesh lines for the frame inside the axis-aligned panels: one through every member joint on a panel, one along
    every member that lies in the plane of a panel parallel to its sides, and one through every column or beam that
    passes through a panel.

    Without them a joint can fall between two mesh lines: the panel would pass over the member without touching it, or
    a mesh node could land millimetres from the joint and leave a tiny piece of member."""
    if not elements:
        return
    Pi = np.array([xyz[e["i"]] for e in elements])
    Pj = np.array([xyz[e["j"]] for e in elements])
    ends = np.unique(np.round(np.vstack([Pi, Pj]), 6), axis=0)
    solid = np.array([not e.get("truss") and e.get("type") in ("column", "beam") for e in elements])
    extra = [set(), set(), set()]
    for p in panels:
        if not p["aa"]:
            continue
        n, axes = p["aa"]
        lo, hi = p["C"].min(axis=0) - TOL, p["C"].max(axis=0) + TOL
        for q in ends[np.all((ends >= lo) & (ends <= hi), axis=1)]:
            for a in axes:
                extra[a].add(round(float(q[a]), 6))
        flat = (np.abs(Pi[:, n] - p["C"][0, n]) < TOL) & (np.abs(Pj[:, n] - p["C"][0, n]) < TOL)
        for a, b in (axes, axes[::-1]):              # members along a, at a constant b
            along = flat & (np.abs(Pi[:, b] - Pj[:, b]) < TOL) & (Pi[:, b] >= lo[b]) & (Pi[:, b] <= hi[b])
            over = np.minimum(np.maximum(Pi[:, a], Pj[:, a]), hi[a]) - np.maximum(np.minimum(Pi[:, a], Pj[:, a]), lo[a])
            for k in np.where(along & (over > 1e-3))[0]:
                extra[b].add(round(float(Pi[k, b]), 6))
        # columns and beams that pass through the panel without a joint: braces and truss members go through a hole
        di, dj = Pi[:, n] - p["C"][0, n], Pj[:, n] - p["C"][0, n]
        for k in np.where(solid & (di * dj < 0) & (np.minimum(np.abs(di), np.abs(dj)) > TOL))[0]:
            q = Pi[k] + (Pj[k] - Pi[k]) * di[k] / (di[k] - dj[k])
            if np.all((q >= lo) & (q <= hi)):
                for a in axes:
                    extra[a].add(round(float(q[a]), 6))
    for a in range(3):
        for v in sorted(extra[a]):
            _add_line(breaks[a], v)


def _add_line(lines: set, v: float):
    if all(abs(v - w) > 1e-5 for w in lines):
        lines.add(v)


def _meeting_lines(panels, breaks):
    """Add a mesh line where one axis-aligned panel meets another inside it, so that the two share nodes there."""
    aa = [(p["aa"][0], p["C"].min(axis=0), p["C"].max(axis=0)) for p in panels if p["aa"]]
    if not aa:
        return
    N, lo, hi = np.array([a[0] for a in aa]), np.array([a[1] for a in aa]), np.array([a[2] for a in aa])
    for n, l, h in aa:
        for k in np.where((N != n) & np.all((lo <= h + TOL) & (hi >= l - TOL), axis=1))[0]:
            _add_line(breaks[n], round(float(l[n]), 6))       # the plane of this panel, on panel k
            _add_line(breaks[N[k]], round(float(lo[k][N[k]]), 6))


def build_fe_model(model: dict, slabs_as_shells: bool):
    settings = model.get("settings", {})
    h = float(settings.get("mesh_size", 1.0) or 1.0)
    h = min(max(h, MIN_MESH), 10.0)
    graded = bool(settings.get("mesh_grading", True))
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    warnings = []

    panels = []
    if slabs_as_shells:
        for s in model.get("slabs", []):
            panels.append({"id": s["id"], "kind": "slab", "corners": s["corners"], "t": float(s.get("thickness", 0.2)),
                           "material": s.get("material"), "density": s.get("density", CONCRETE_DENSITY)})
    for w in model.get("walls", []):
        panels.append({"id": w["id"], "kind": "wall", "corners": w["corners"], "t": float(w.get("thickness", 0.2)),
                       "material": w.get("material"), "density": w.get("density"),
                       "base_support": w.get("base_support")})
    if not panels:
        return model, None, warnings

    mats = model.get("materials", {})
    default_mat = next((k for k, v in mats.items() if v.get("kind") == "concrete"), "C30/37")
    for p in panels:
        if any(c not in xyz for c in p["corners"]) or len(p["corners"]) != 4:
            raise ValueError(f"{p['kind'].capitalize()} {p['id']} must have 4 existing corner nodes")
        p["C"] = np.array([xyz[c] for c in p["corners"]])
        p["aa"] = _axis_aligned(p["C"])
        p["oa"] = None if p["aa"] else _one_axis(p["C"])
        if not p.get("material"):
            p["material"] = default_mat

    # global mesh lines per axis from all axis-aligned panels
    breaks = [set(), set(), set()]
    for p in panels:
        if p["aa"]:
            _, (a1, a2) = p["aa"]
            for a in (a1, a2):
                breaks[a].update(round(float(v), 6) for v in p["C"][:, a])
        elif p["oa"]:
            a = p["oa"][1]
            breaks[a].update(round(float(v), 6) for v in p["C"][:, a])
    _meeting_lines(panels, breaks)
    _member_lines(panels, model["elements"], xyz, breaks)
    lines = [_subdivide(sorted(b), h, graded) if len(b) > 1 else np.array(sorted(b)) for b in breaks]

    node_at = {_key(p): nid for nid, p in xyz.items()}
    new_nodes: dict[str, list] = {}

    def get_node(p):
        k = _key(p)
        nid = node_at.get(k)
        if nid is None:
            nid = f"m{len(new_nodes) + 1}"
            node_at[k] = nid
            new_nodes[nid] = [float(v) for v in p]
        return nid

    shells, groups, coarse = [], {}, []
    for p in panels:
        C = p["C"]
        normal = np.cross(C[2] - C[0], C[3] - C[1])
        if p["aa"]:
            n, (a1, a2) = p["aa"]
            lo, hi = C.min(axis=0), C.max(axis=0)
            u = lines[a1][(lines[a1] >= lo[a1] - TOL) & (lines[a1] <= hi[a1] + TOL)]
            v = lines[a2][(lines[a2] >= lo[a2] - TOL) & (lines[a2] <= hi[a2] + TOL)]
            grid = np.zeros((len(u), len(v), 3))
            grid[:, :, a1] = u[:, None]
            grid[:, :, a2] = v[None, :]
            grid[:, :, n] = C[0, n]
            e1, e2 = np.eye(3)[a1], np.eye(3)[a2]
            flip = np.dot(np.cross(e1, e2), normal) < 0
        elif p["oa"]:
            k, a = p["oa"]
            ea = C[k] - C[0]                         # along the global axis a
            eb = C[4 - k] - C[0]                     # across (the slope)
            lo, hi = sorted((C[0, a], C[k, a]))
            la = lines[a][(lines[a] >= lo - TOL) & (lines[a] <= hi + TOL)]
            sa = (la - C[0, a]) / ea[a]
            sa = np.sort(sa)
            Lb = float(np.linalg.norm(eb))
            sb = _subdivide([0.0, Lb], h, graded) / Lb
            if k == 1:
                grid = C[0] + sa[:, None, None] * ea + sb[None, :, None] * eb
            else:
                grid = C[0] + sb[:, None, None] * eb + sa[None, :, None] * ea
            flip = False
        else:
            n1 = max(1, math.ceil(max(np.linalg.norm(C[1] - C[0]), np.linalg.norm(C[2] - C[3])) / h - 1e-9))
            n2 = max(1, math.ceil(max(np.linalg.norm(C[3] - C[0]), np.linalg.norm(C[2] - C[1])) / h - 1e-9))
            s = np.linspace(0, 1, n1 + 1)[:, None, None]
            t = np.linspace(0, 1, n2 + 1)[None, :, None]
            grid = (1 - s) * (1 - t) * C[0] + s * (1 - t) * C[1] + s * t * C[2] + (1 - s) * t * C[3]
            flip = False
        ids = [[get_node(grid[i, j]) for j in range(grid.shape[1])] for i in range(grid.shape[0])]
        gnodes, gidx, quads = [], {}, []
        for i in range(grid.shape[0] - 1):
            for j in range(grid.shape[1] - 1):
                q = [ids[i][j], ids[i + 1][j], ids[i + 1][j + 1], ids[i][j + 1]]
                if flip:
                    q = q[::-1]
                sid = f"{p['id']}:{len(quads) + 1}"
                shells.append({"id": sid, "nodes": q, "t": p["t"], "material": p["material"],
                               "density": p["density"], "group": p["id"]})
                for nn in q:
                    if nn not in gidx:
                        gidx[nn] = len(gnodes)
                        gnodes.append(nn)
                quads.append([gidx[nn] for nn in q])
        groups[p["id"]] = {"kind": p["kind"], "t": p["t"], "nodes": gnodes, "quads": quads,
                           "shells": [s["id"] for s in shells[-len(quads):]]}
        p["grid_ids"] = ids
        if p["kind"] == "slab":
            g = grid
            w = max(float(np.linalg.norm(g[1, 0] - g[0, 0])), float(np.linalg.norm(g[-1, 0] - g[-2, 0])),
                    float(np.linalg.norm(g[0, 1] - g[0, 0])), float(np.linalg.norm(g[0, -1] - g[0, -2])))
            if w > COARSE_EDGE + TOL:
                coarse.append((w, p["id"]))
    if coarse:
        w, pid = max(coarse)
        warnings.append({"level": "warning", "code": "coarse_mesh", "message": (
            f"Coarse shell mesh along the beams: in {len(coarse)} slab panel(s) the shell elements next to the panel "
            f"edges are wider than {COARSE_EDGE:.2f} m (widest: {w:.2f} m in {pid}). Beam moments next to such panels "
            f"can come out too low: in convergence checks on 2-5 m slab panels, beam end moments were 5-17% low with "
            f"0.5 m elements along the beams and within 2% with 0.25 m. Use a smaller mesh size or mesh grading "
            f"(settings.mesh_grading) for design.")})

    out = copy.deepcopy(model)
    all_xyz = {**xyz, **{k: np.array(v) for k, v in new_nodes.items()}}
    out["nodes"] = out["nodes"] + [{"id": k, "x": v[0], "y": v[1], "z": v[2], "mesh": True} for k, v in new_nodes.items()]

    # ---- split frame members at mesh nodes lying on them
    # (also at the corners of panels that are not a joint of the member)
    on_shell = {n for p in panels for row in p["grid_ids"] for n in row}
    mids = list(new_nodes.keys()) + [n for n in xyz if n in on_shell]
    M = np.array([all_xyz[n] for n in mids]) if mids else np.zeros((0, 3))
    new_elements, split = [], {}
    for e in model["elements"]:
        xi, xj = xyz[e["i"]], xyz[e["j"]]
        L = float(np.linalg.norm(xj - xi))
        hits = []
        if len(M):
            tdir = (xj - xi) / L
            lo, hi = np.minimum(xi, xj) - TOL, np.maximum(xi, xj) + TOL
            box = np.all((M >= lo) & (M <= hi), axis=1)
            for k in np.where(box)[0]:
                d = M[k] - xi
                s = float(d @ tdir)
                if TOL < s < L - TOL and np.linalg.norm(d - s * tdir) < TOL:
                    hits.append((s, mids[k]))
        if not hits:
            new_elements.append(copy.deepcopy(e))
            continue
        hits.sort()
        chain = [(0.0, e["i"])] + hits + [(L, e["j"])]
        subs = []
        ri, rj = element_releases(e)
        nsub = len(chain) - 1
        for k, ((sa, na), (sb, nb)) in enumerate(zip(chain[:-1], chain[1:])):
            sub = {**copy.deepcopy(e), "id": f"{e['id']}~{k + 1}", "i": na, "j": nb, "parent": e["id"],
                   "n_stations": max(3, math.ceil(11 * (sb - sa) / L) + 1), "n_dense": 9,
                   # end releases stay at the parent's ends only
                   "releases": {"i": ri if k == 0 else [0] * 6, "j": rj if k == nsub - 1 else [0] * 6}}
            sub.pop("truss", None)
            new_elements.append(sub)
            subs.append({"id": sub["id"], "s0": sa, "s1": sb, "j": nb})
        split[e["id"]] = {"L": L, "subs": subs}
    out["elements"] = new_elements

    # ---- members under a slab that the mesh does not follow (diagonal, or under a panel with a mapped mesh)
    ends = {e["id"]: e for e in model["elements"]}
    for eid, sid, s0, s1 in members_under([p for p in panels if p["kind"] == "slab"], model["elements"], xyz):
        on = set(groups[sid]["nodes"])
        e = ends[eid]
        L = float(np.linalg.norm(xyz[e["j"]] - xyz[e["i"]]))
        at = [(0.0, e["i"]), *((sb["s1"], sb["j"]) for sb in split.get(eid, {"subs": []})["subs"]), (L, e["j"])]
        pos = [s0, *sorted(s for s, nid in at if nid in on and s0 < s < s1), s1]
        if max(b - a for a, b in zip(pos[:-1], pos[1:])) > 1.5 * h + TOL:
            warnings.append({"level": "warning", "code": "beam_not_on_slab", "element": eid, "message": (
                f"Member {eid} runs under slab {sid} but is not parallel to its edges, so the slab mesh is not "
                f"connected to it along its length: the slab passes over it and gives it no load there. Divide the slab "
                f"along the member if it is meant to carry the slab.")})
    out["shells"] = shells

    # ---- loads
    loads = []
    slab_ids = {p["id"] for p in panels if p["kind"] == "slab"}
    for ld in out.get("loads", []):
        kind = ld.get("kind")
        if kind == "area":
            targets = ld.get("slabs") or [ld["slab"]]
            for sid in targets:
                if sid in slab_ids:
                    loads.append({"case": ld["case"], "kind": "pressure", "group": sid, "q": float(ld["q"]),
                                  "direction": [0, 0, -1], "source": {"type": "area_load", "slab": sid, "q": ld["q"]}})
                else:
                    warnings.append({"level": "warning", "code": "missing_slab",
                                     "message": f"Area load refers to unknown slab {sid}"})
        elif kind in ("dist", "point") and ld.get("element") in split:
            loads += _split_member_load(ld, split[ld["element"]])
        else:
            loads.append(ld)
    out["loads"] = loads

    # ---- wall base supports
    supported = {s["node"] for s in out.get("supports", [])}
    wall_base = {}
    for p in panels:
        bs = p.get("base_support")
        if p["kind"] != "wall" or not bs:
            continue
        zmin = p["C"][:, 2].min()
        for row in p["grid_ids"]:
            for nid in row:
                if abs(all_xyz[nid][2] - zmin) < TOL and nid not in supported:
                    out.setdefault("supports", []).append({"node": nid, "type": bs, "wall": p["id"]})
                    supported.add(nid)
                    wall_base.setdefault(p["id"], []).append(nid)

    # axes of each group (from the first element, for the legend / interpretation)
    from .shell import shell_frame
    for gid, g in groups.items():
        s0 = shells[[s["id"] for s in shells].index(g["shells"][0])] if g["shells"] else None
        if s0:
            R, *_ = shell_frame(np.array([all_xyz[n] for n in s0["nodes"]]))
            g["axes"] = R.tolist()
        g.pop("shells")

    meta = {"split": split, "groups": groups, "mesh_nodes": new_nodes, "mesh_size": h, "mesh_grading": graded,
            "original_nodes": set(xyz.keys()), "wall_base": wall_base, "shell_group": {s["id"]: s["group"] for s in shells},
            "shell_nodes": {s["id"]: s["nodes"] for s in shells}, "wall_rows": _wall_rows(panels, shells, all_xyz), "xyz": all_xyz}
    return out, meta, warnings


def _wall_rows(panels, shells, xyz) -> dict:
    """For every vertical rectangular wall: its axes and its rows of elements, for the section cuts of ``merge_case``.

    {wall id: {"ex": along the wall, "n": normal = ez x ex, "mid": plan centre, "L", "z0", "z1", "rows": [(z bottom, z top,
    [(shell id, corner)] on the lower line, the same on the upper line)]}}"""
    out = {}
    by_group: dict[str, list] = {}
    for s in shells:
        by_group.setdefault(s["group"], []).append(s)
    for p in panels:
        C = p["C"]
        z0, z1 = float(C[:, 2].min()), float(C[:, 2].max())
        foot = C[C[:, 2] < z0 + TOL]
        if p["kind"] != "wall" or z1 - z0 < TOL or len(foot) != 2 or np.sum(C[:, 2] > z1 - TOL) != 2:
            continue
        ex = foot[1] - foot[0]
        L = float(np.linalg.norm(ex))
        ex = ex / L
        if next(v for v in ex if abs(v) > 1e-9) < 0:
            ex = -ex
        rows: dict[float, list] = {}
        for s in by_group.get(p["id"], []):
            z = np.array([xyz[n][2] for n in s["nodes"]])
            lo, hi = z < z.min() + TOL, z > z.max() - TOL
            if lo.sum() != 2 or hi.sum() != 2:
                break
            r = rows.setdefault(round(float(z.min()), 6), [float(z.min()), float(z.max()), [], []])
            r[2] += [(s["id"], a) for a in np.where(lo)[0]]
            r[3] += [(s["id"], a) for a in np.where(hi)[0]]
        else:
            top = C[C[:, 2] > z1 - TOL]
            if abs((top.mean(axis=0) - foot.mean(axis=0)) @ ex) > TOL or abs(np.linalg.norm(top[1] - top[0]) - L) > TOL or \
                    abs(np.linalg.norm((top.mean(axis=0) - foot.mean(axis=0))[:2])) > TOL:
                continue                                                   # leaning or trapezoidal panel
            out[p["id"]] = {"ex": ex, "n": np.cross([0.0, 0.0, 1.0], ex), "mid": foot.mean(axis=0), "L": L, "z0": z0, "z1": z1,
                            "rows": [rows[k] for k in sorted(rows)]}
    return out


def _wall_cuts(fe: dict, meta: dict, xyz) -> dict:
    """Forces on horizontal cuts through the walls, from the nodal forces of the elements: exact equilibrium, not the
    average of stresses. Two cuts per row of elements: just above its lower line and just below its upper line.

    {wall id: [[z, C, V, Vo, Mi, Mo], ...]} in kN, m, about the middle of the wall at that height: C compression, V horizontal
    force along the wall and Vo across it that the part below gives to the part above, Mi = sum of (compression x distance along ex),
    Mo = the same across the wall (along n)."""
    out = {}
    for wid, w in meta["wall_rows"].items():
        cuts = []
        for zb, zt, lower, upper in w["rows"]:
            for z, nodes, sg in ((zb, lower, 1.0), (zt, upper, -1.0)):
                f = sg * np.array([fe[sid][6 * a: 6 * a + 6] for sid, a in nodes])
                x = np.array([xyz[meta["shell_nodes"][sid][a]] for sid, a in nodes]) - (w["mid"][0], w["mid"][1], z)
                F, M = f[:, :3].sum(axis=0), f[:, 3:].sum(axis=0) + np.cross(x, f[:, :3]).sum(axis=0)
                cuts.append([z, F[2], float(F @ w["ex"]), float(F @ w["n"]), -float(M @ w["n"]), float(M @ w["ex"])])
        out[wid] = cuts
    return out


def _split_member_load(ld, info):
    L = info["L"]
    out = []
    if ld["kind"] == "point":
        a = ld["a"] * L if ld.get("relative") else float(ld["a"])
        for k, sb in enumerate(info["subs"]):
            last = k == len(info["subs"]) - 1
            if sb["s0"] - 1e-12 <= a < sb["s1"] or (last and a <= sb["s1"] + 1e-12):
                out.append({**ld, "element": sb["id"], "a": a - sb["s0"], "relative": False, "parent": ld["element"]})
                break
        return out
    pts = [[x * L if ld.get("relative") else float(x), float(w)] for x, w in ld["points"]]
    xs = np.array([p[0] for p in pts])
    ws = np.array([p[1] for p in pts])
    for sb in info["subs"]:
        s0, s1 = sb["s0"], sb["s1"]
        a, b = max(s0, xs[0]), min(s1, xs[-1])
        if b - a <= 1e-12:
            continue
        inner = [x for x in xs if a < x < b]
        seg = [a, *inner, b]
        # values: interpolate, taking the left/right limits at a and b inside the segment
        vals = []
        for k, x in enumerate(seg):
            if k == 0:
                vals.append(float(np.interp(x, xs, ws, left=0, right=0)) if not np.any(np.isclose(xs, x)) else
                            float(ws[np.where(np.isclose(xs, x))[0][-1]]))
            elif k == len(seg) - 1:
                vals.append(float(np.interp(x, xs, ws)) if not np.any(np.isclose(xs, x)) else
                            float(ws[np.where(np.isclose(xs, x))[0][0]]))
            else:
                vals.append(float(np.interp(x, xs, ws)))
        out.append({**ld, "element": sb["id"], "relative": False, "parent": ld["element"],
                    "points": [[x - s0, v] for x, v in zip(seg, vals)]})
    return out


def merge_case(res: dict, meta: dict) -> dict:
    """Combine sub-element results under the parent member ids; nodal-average shell resultants."""
    split = meta["split"]
    els = res["elements"]
    for pid, info in split.items():
        parts = [els.pop(sb["id"]) for sb in info["subs"]]
        L = info["L"]
        m = {k: [] for k in ("x", "N", "Vy", "Vz", "T", "My", "Mz", "disp", "sigma_max", "sigma_min")}
        for k, (sb, st) in enumerate(zip(info["subs"], parts)):
            xs = [sb["s0"] + x for x in st["x"]]
            if k > 0:
                xs[0] += 1e-6 * L   # right side of the junction (a force may enter there)
            m["x"] += xs
            for c in ("N", "Vy", "Vz", "T", "My", "Mz", "disp", "sigma_max", "sigma_min"):
                m[c] += st[c]
        m["end_i"] = parts[0]["end_i"]
        m["end_j"] = parts[-1]["end_j"]
        m["end_check"] = max(p["end_check"] for p in parts)
        els[pid] = m

    # forces delivered by each panel to the members it is connected to (interior nodes of split members)
    fe = res.pop("_shell_fe", {})
    if meta["wall_rows"]:
        res["wall_cuts"] = _wall_cuts(fe, meta, meta["xyz"])
    group_node: dict[str, dict[str, np.ndarray]] = {}
    for sid, f in fe.items():
        g = meta["shell_group"][sid]
        gn = group_node.setdefault(g, {})
        for a, n in enumerate(meta["shell_nodes"][sid]):
            gn[n] = gn.get(n, 0) - np.asarray(f[6 * a: 6 * a + 3])
    transfer = {}
    for pid, info in split.items():
        interior = [sb["j"] for sb in info["subs"][:-1]]
        for g, gn in group_node.items():
            tot = sum((gn[n] for n in interior if n in gn), np.zeros(3))
            if np.abs(tot).max() > 1e-9:
                transfer.setdefault(pid, {})[g] = tot.tolist()
    res["panel_transfer"] = transfer

    # nodal averaged resultants per panel
    shells = res.pop("shells", {})
    nodal = {}
    for g, info in meta["groups"].items():
        acc = np.zeros((len(info["nodes"]), 8))
        cnt = np.zeros(len(info["nodes"]))
        for q, sid in zip(info["quads"], [f"{g}:{k + 1}" for k in range(len(info["quads"]))]):
            r = shells.get(sid)
            if r is None:
                continue
            for a, ni in enumerate(q):
                acc[ni] += r["n"][a]
                cnt[ni] += 1
        nodal[g] = (acc / np.maximum(cnt, 1)[:, None]).tolist()
    res["panel_results"] = nodal
    # shell forces only at nodes of the user's model (for node balance in the load path)
    res["shell_node_force"] = {n: v for n, v in res.get("shell_node_force", {}).items() if n in meta["original_nodes"]}
    return res


def merge_element_info(info: dict, meta: dict) -> dict:
    for pid, sp in meta["split"].items():
        subs = [info.pop(sb["id"]) for sb in sp["subs"]]
        info[pid] = {**subs[0], "L": sp["L"]}
    return info
