"""Regions of a plane of two parameters: chi2 on a grid, levels in sigmas, adaptive refinement.

``run_profile`` evaluates chi2 (``hepmate.likelihood``) on a regular grid of two parameters (the plane).
The other parameters keep the values of the YAML point (default) or, if some are given as free, chi2 is
minimised over them at every node (a profile likelihood; much more expensive).

The regions are the nodes with ``chi2 - chi2_ref`` below the Δχ² of 1, 2 and 3 sigma for two parameters
(2.30, 6.18, 11.83): outside the n-sigma region the model is excluded at n sigma. ``chi2_ref`` is the
lowest chi2 found; with smelli alone it is at most 0, the SM, which the model reproduces in its
decoupling limit (so a plane that does not reach it is still measured against the SM).

Adaptive refinement: after the grid and the best fit (a minimisation from the best node), every cell
whose corners lie on both sides of a level (or, in the first pass, on both sides of the border of the
validity of the EFT), and the cell that holds the best fit, is split in four, adding the centre and the middle of its sides;
``adapt`` such passes put the extra points along the contours and around the minimum, where they matter,
instead of smoothing the picture. Nodes are kept on a lattice 2^adapt finer than the grid. The number of new
nodes is bounded by ``max_refined`` (def.: as many as the grid has); when it does not reach every cell, the
cell of the best fit goes first, then the 2-sigma contour, then 1 and 3 sigma, then the border of validity.

Files in ``results/<Model>/profile/<label>/``:

  profile.json   configuration
  points.jsonl   every evaluation of the chain (same columns as a scan, plus chi2 and the node)
  grid.jsonl     one row per node: its best evaluation (a later row of the same node replaces an earlier one)
  grid.csv       the same as a table
  best.json      best fit, reference, levels, number of nodes in each region, warnings
"""
import itertools
import json
import math
import threading
import time
from pathlib import Path

from . import fit as ft
from . import likelihood as lk
from . import scan as sc
from .i18n import t as tr

DOF = 2
FAIL = ft.FAIL_CHI2


def levels():
    return lk.levels(DOF)


def parse_grid(text):
    """'15' -> (15, 15); '20x12' -> (20, 12)."""
    try:
        parts = [int(x) for x in str(text).lower().replace(",", "x").split("x")]
    except ValueError:
        parts = []
    if len(parts) == 1:
        parts *= 2
    if len(parts) != 2 or min(parts) < 2:
        raise ValueError(tr("Bad grid '{0}': use N or NXxNY (at least 2 per axis), e.g. 15 or 20x12", text))
    return parts[0], parts[1]


def _order(nx, ny):
    """Boustrophedon order, so that consecutive nodes are neighbours (warm starts)."""
    for j in range(ny):
        for i in (range(nx) if j % 2 == 0 else range(nx - 1, -1, -1)):
            yield i, j


class _Stop(Exception):
    pass


class OtherConfiguration(ValueError):
    """--resume on a folder made with other options."""


def reference(values, like):
    """chi2_ref: the lowest chi2, and with smelli alone at most 0 (the SM)."""
    fin = [v for v in values if v is not None and math.isfinite(v)]
    if not fin:
        return None
    r = min(fin)
    return min(r, 0.0) if like.mode == "smelli" else r


def straddles(vals, lv, mixed=True):
    """True if the corner values of a cell are on both sides of a level, or (``mixed``) some have chi2 and
    some not."""
    return priority(vals, lv, mixed) is not None


# order in which cells are refined when the budget does not reach them all: the 2-sigma contour (the usual
# exclusion), then 1 and 3 sigma, then the border of the validity of the EFT
LEVEL_ORDER = (1, 0, 2)


def priority(vals, lv, mixed=True):
    """Rank of a cell for the refinement (lower first), or None if it is not crossed by a contour."""
    have = [v for v in vals if v is not None]
    if not have:
        return None
    ranks = [r for r, k in enumerate(LEVEL_ORDER) if k < len(lv) and min(have) < lv[k] < max(have)]
    ranks += [len(LEVEL_ORDER) + k for k in range(len(LEVEL_ORDER), len(lv)) if min(have) < lv[k] < max(have)]
    if ranks:
        return 1 + min(ranks)
    if len(have) < len(vals) and mixed:
        return 1 + len(lv) + 1
    return None


def run_profile(outdir, cfg, px, py, nx, ny, free, like, evaluate, evals_per_cell=40, adapt=2, best_evals=20,
                resume=False, max_time=None, log=None, now=time.monotonic, final=None, max_refined=None):
    """chi2 on the plane ``px`` x ``py`` (``free``: parameters minimised at every node, may be empty).

    ``evaluate(values, tag) -> (status, obs, info)`` as in a scan; ``final(values)`` re-evaluates the best
    point with every smelli sector. Returns the summary (also in best.json)."""
    like = ft.as_likelihood(like)
    try:
        import numpy as np
        from scipy import optimize
    except ImportError:                                        # pragma: no cover
        np = optimize = None
    if (free or best_evals) and optimize is None:
        if free:
            raise RuntimeError(tr("hepmate profile needs numpy and scipy to minimise over other parameters (pip install numpy scipy)"))
        best_evals = 0
    names = [px.name, py.name] + [p.name for p in free]
    if len(set(names)) != len(names):
        raise ValueError(tr("A parameter appears twice: {0}", ", ".join(names)))
    if adapt < 0:
        raise ValueError(tr("--adapt must be 0 or more"))
    S = 2 ** adapt
    NX, NY = (nx - 1) * S, (ny - 1) * S               # lattice size
    max_refined = nx * ny if max_refined is None else int(max_refined)
    outdir = Path(outdir)
    lv = list(levels().values())
    cfg = {**cfg, "x": px.as_dict(), "y": py.as_dict(), "grid": [nx, ny], "free": [p.as_dict() for p in free],
           "evals_per_cell": evals_per_cell, "adapt": adapt, "max_refined": max_refined, "best_evals": best_evals,
           "likelihood": like.mode,
           "data": [d.as_dict() for d in like.data] if like.uses_data else [], "levels": levels(), "dof": DOF}
    h = sc.config_hash({k: v for k, v in cfg.items() if k not in ("label", "created", "screening_seconds")})
    meta, pj, gj = outdir / "profile.json", outdir / "points.jsonl", outdir / "grid.jsonl"
    nodes, n_evals, passes_done = {}, 0, set()
    if meta.exists() or pj.exists():
        if not resume:
            raise FileExistsError(tr("{0} already exists: use another --label or --resume", outdir))
        old = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        if old.get("hash") != h:
            raise OtherConfiguration(tr("The profile in {0} was made with another configuration: use another --label", outdir))
        for r in sc.read_rows(gj):
            if r.get("event") == "pass_done":
                passes_done.add(r["pass"])
            else:
                nodes[tuple(r["node"])] = r
        n_evals = len(sc.read_rows(pj))
    outdir.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({**cfg, "hash": h}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    t_start = now()
    fp, fg = open(pj, "a", encoding="utf-8"), open(gj, "a", encoding="utf-8")
    counter = {"n": n_evals}
    jobs = int(getattr(evaluate, "jobs", 1) or 1)     # workers of a parallel run (hepmate.parallel); 1: serial
    lock = threading.RLock()                          # counter, nodes and the two files, when nodes run in threads
    tags = itertools.count(n_evals)                   # a distinct tag for every call of the chain (names of folders of failed points)
    ux = lambda k: k / NX
    uy = lambda k: k / NY

    def evaluate_row(values):
        """One evaluation of the chain and of the likelihood -> dict (no index yet; safe in a thread)."""
        if max_time is not None and now() - t_start > max_time:
            raise _Stop("max_time")
        t0 = now()
        try:
            status, obs, info = evaluate(values, next(tags))
        except KeyboardInterrupt:
            raise _Stop("interrupted")
        except Exception as e:                     # a crash in one point must not kill the profile
            status, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
        ts, c2 = [], None
        if status == "ok":
            try:
                c2, ts, _ = like.evaluate({**values, **obs})
            except KeyError as e:
                raise ValueError(tr("The chain does not produce the observable {0}; available: {1}",
                                    e.args[0], ", ".join(sorted(obs)))) from None
        return {"params": values, "status": status, "obs": obs, "chi2": c2, "seconds": round(now() - t0, 2),
                "terms": ts, "info": info}

    def commit(r, node):
        """The row of an evaluation, numbered and written (in order of completion)."""
        with lock:
            row = {"index": counter["n"], "node": list(node) if node else None, "params": r["params"],
                   "status": r["status"], "obs": r["obs"], "chi2": r["chi2"], "seconds": r["seconds"],
                   **({"terms": r["terms"]} if r["terms"] else {}), **({"info": r["info"]} if r["info"] else {})}
            fp.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            fp.flush()
            counter["n"] += 1
            return row

    def run_point(values, node):
        """One evaluation of the chain -> row (with chi2, None where there is none)."""
        return commit(evaluate_row(values), node)

    def key(row):
        return FAIL if row["chi2"] is None else min(row["chi2"], FAIL)

    def minimise(params, start, fixed, node, budget):
        """Local minimisation over ``params`` (unit coordinates) from ``start``; -> best row. Powell's method
        (line searches, bounded) and then Nelder-Mead with what is left of the budget: Nelder-Mead alone
        collapses its simplex on a bound of the box when the minimum is close to it."""
        best, calls = {"row": None}, [0]

        def objective(u):
            u = [min(1.0, max(0.0, float(a))) for a in u]
            calls[0] += 1
            row = run_point({**fixed, **{p.name: p.value(a) for p, a in zip(params, u)}}, node)
            if best["row"] is None or key(row) < key(best["row"]):
                best["row"] = row
            return key(row)
        x0 = np.array([min(1.0, max(0.0, a)) for a in start], dtype=float)
        optimize.minimize(objective, x0, method="Powell", bounds=[(0.0, 1.0)] * len(x0),
                          options={"maxfev": budget, "xtol": 1e-4, "ftol": 1e-6})
        left = budget - calls[0]
        if left > len(x0) + 1:
            x1 = np.array([p.unit(best["row"]["params"][p.name]) for p in params], dtype=float)
            simplex = [x1] + [x1 + np.eye(len(x1))[k] * (0.05 if x1[k] <= 0.95 else -0.05) for k in range(len(x1))]
            optimize.minimize(objective, x1, method="Nelder-Mead", bounds=[(0.0, 1.0)] * len(x1),
                              options={"maxfev": left, "xatol": 1e-4, "fatol": 1e-6, "initial_simplex": np.array(simplex)})
        return best["row"], calls[0]

    def store(node, row, n, level, seconds):
        g = {"node": list(node), "x": px.value(ux(node[0])), "y": py.value(uy(node[1])), "status": row["status"],
             "chi2": row["chi2"], "params": row["params"], "obs": row["obs"], "terms": row.get("terms", []),
             "evals": n, "level": level, "seconds": round(seconds, 2)}
        info = row.get("info") or {}
        if info.get("mass_shift_note"):
            g["mass_shift_note"] = info["mass_shift_note"]
        for k in ("hb_channel", "mh_outside", "zp_channel", "zp_reason", "zp_no_production",   # HiggsTools, Z'-explorer
                  "ckm_off"):                                                                # hepmate.ckm
            if info.get(k) is not None:
                g[k] = info[k]
        with lock:
            fg.write(json.dumps(g, ensure_ascii=False, default=str) + "\n")
            fg.flush()
            nodes[node] = g
        if log:
            log(len(nodes), None, g)

    def unit_free(g):
        return [p.unit(g["params"][p.name]) for p in free]

    def compute_node(node):
        """The best row of a node, the evaluations it took and the seconds (safe in a thread)."""
        fixed = {px.name: px.value(ux(node[0])), py.name: py.value(uy(node[1]))}
        t0 = now()
        if not free:
            return run_point(fixed, node), 1, now() - t0
        with lock:
            near = sorted((g for g in nodes.values() if g["status"] == "ok" and g["chi2"] is not None),
                          key=lambda g: (g["node"][0] - node[0]) ** 2 + (g["node"][1] - node[1]) ** 2)[:4]
        start = unit_free(min(near, key=lambda g: g["chi2"])) if near else [0.5] * len(free)
        row, n = minimise(free, start, fixed, node, evals_per_cell)
        return row, n, now() - t0

    def evaluate_node(node, level):
        if node in nodes:
            return
        row, n, seconds = compute_node(node)
        store(node, row, n, level, seconds)

    def evaluate_nodes(todo, level):
        """The nodes that are not done yet: one after the other, or ``jobs`` at a time. With other free
        parameters a node starts from the nearest nodes done when it starts, so the result depends on the
        order of completion."""
        todo = [n for n in todo if n not in nodes]
        if jobs <= 1 or len(todo) <= 1:
            for node in todo:
                evaluate_node(node, level)
            return
        why = []

        def job(node):
            try:
                return ("ok", *compute_node(node))
            except _Stop as e:
                return ("stop", str(e))
            except Exception as e:                  # a ValueError of the likelihood: raised again in the main thread
                return ("error", e)

        def got(node, res):
            if res[0] == "ok":
                store(node, res[1], res[2], level, res[3])
            elif res[0] == "stop":
                why.append(res[1])
            else:
                raise res[1]
        from . import parallel
        r = parallel.run_many(job, [(n, n) for n in todo], jobs, got,
                              stop=lambda: bool(why) or (max_time is not None and now() - t_start > max_time))
        if r == "interrupted":
            raise _Stop("interrupted")
        if why:
            raise _Stop(why[0])
        if r == "stopped":
            raise _Stop("max_time")

    def dchi2(node, ref):
        g = nodes.get(node)
        if g is None or g["status"] != "ok" or g["chi2"] is None or ref is None:
            return None
        return g["chi2"] - ref

    stopped, best_row = None, None
    try:
        evaluate_nodes([(i * S, j * S) for i, j in _order(nx, ny)], 0)     # the grid
        ok = [g for g in nodes.values() if g["status"] == "ok" and g["chi2"] is not None]
        if ok and best_evals > 0:
            # best fit (all the parameters free, from the best node) before the refinement, so that the contours
            # it follows are measured from the right reference
            b = min(ok, key=lambda g: g["chi2"])
            allp = [px, py] + list(free)
            best_row, _ = minimise(allp, [p.unit(b["params"][p.name]) for p in allp], {}, None, best_evals)
        cells = [(i * S, j * S, S) for j in range(ny - 1) for i in range(nx - 1)]
        for level in range(1, adapt + 1):                     # refinement along the contours
            extra = [best_row["chi2"]] if best_row is not None and best_row["status"] == "ok" else []
            ref = reference([g["chi2"] for g in nodes.values() if g["status"] == "ok"] + extra, like)
            new_cells, todo = [], []
            bxy = None
            if best_row is not None and best_row["status"] == "ok" and best_row["chi2"] is not None:
                bxy = (px.unit(best_row["params"][px.name]) * NX, py.unit(best_row["params"][py.name]) * NY)
            ranked = []
            for kx, ky, size in cells:
                corners = [(kx, ky), (kx + size, ky), (kx, ky + size), (kx + size, ky + size)]
                # a cell is split if it holds the best fit (a small region around a minimum between the nodes would
                # otherwise never be seen) or if a contour crosses it; the border of the validity of the EFT only in
                # the first pass: it is a line of masses, the contours near it are what matters
                around_best = bxy is not None and kx <= bxy[0] <= kx + size and ky <= bxy[1] <= ky + size
                pr = 0 if around_best else priority([dchi2(c, ref) for c in corners], lv, mixed=level == 1)
                if pr is not None:
                    ranked.append((pr, kx, ky, size))
            budget = max_refined - sum(1 for g in nodes.values() if g.get("level", 0) > 0)
            for pr, kx, ky, size in sorted(ranked):
                hh = size // 2
                new = [n for n in ((kx + hh, ky), (kx, ky + hh), (kx + hh, ky + hh), (kx + size, ky + hh), (kx + hh, ky + size))
                       if n not in nodes and n not in todo]
                if len(new) > budget:
                    break
                budget -= len(new)
                todo += new
                new_cells += [(kx, ky, hh), (kx + hh, ky, hh), (kx, ky + hh, hh), (kx + hh, ky + hh, hh)]
            evaluate_nodes(todo, level)
            if level not in passes_done:
                fg.write(json.dumps({"event": "pass_done", "pass": level, "cells": len(new_cells) // 4}) + "\n")
                fg.flush()
            cells = new_cells
            if not cells:
                break
    except _Stop as e:
        stopped = str(e)
    finally:
        fp.close()
        fg.close()
    write_grid_csv(outdir / "grid.csv", nodes, px, py, free)
    res = summary(nodes, (nx, ny), adapt, px, py, free, like, best_row, counter["n"], stopped)
    res["seconds"] = round(now() - t_start, 1)
    if final is not None and res.get("best"):
        res["all_sectors"] = ft.check_all_sectors(res["best"], like, final)
    (outdir / "best.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    res.update({"dir": str(outdir), "csv": str(outdir / "grid.csv")})
    return res


# --------------------------------------------------------------------------- results
def write_grid_csv(path, nodes, px, py, free):
    import csv
    rows = [nodes[c] for c in sorted(nodes, key=lambda c: (c[1], c[0]))]
    obs = sorted({k for g in rows for k in g["obs"]})
    cols = ["kx", "ky", px.name, py.name] + [p.name for p in free] + ["status", "chi2", "evals", "level"] + obs
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for g in rows:
            w.writerow({"kx": g["node"][0], "ky": g["node"][1], **g["params"], "status": g["status"],
                        "chi2": g["chi2"], "evals": g["evals"], "level": g.get("level", 0), **g["obs"]})


def zp_edge(nodes, px, py):
    """The edge S_max = 1 of the Z' searches: between two neighbouring nodes of a column (same x) or of a row (same y),
    both with a verdict of Z'-explorer and on both sides of S_max = 1, log10 S_max interpolated linearly in the
    coordinate of the axis (log for a log axis), as the smooth plot draws it. -> [{"x", "y", "along"}] with along
    "y" (from the columns, sorted by x) first, then "x" (from the rows, sorted by y). 15 Dec 2026: an agent computed
    such a table with a script of its own. Nodes without a verdict (``zp_reason``: above the mass range of the
    tables, Γ/M > 5 %, ...) take no part: the edge is never drawn across them (``zp_no_verdict`` in best.json)."""
    pts = {}
    for (kx, ky), g in nodes.items():
        o = g.get("obs") or {}
        s = o.get("zp_smax")
        if g["status"] == "ok" and _number(s) and s > 0 and _number(o.get("zp_allowed")):
            pts[(kx, ky)] = (g["x"], g["y"], math.log10(s))
    out = []
    for along, key, other in (("y", lambda c: c[0], lambda c: c[1]), ("x", lambda c: c[1], lambda c: c[0])):
        lines = {}
        for c in pts:
            lines.setdefault(key(c), []).append(c)
        rows = []
        for k in sorted(lines):
            seq = sorted(lines[k], key=other)
            for c1, c2 in zip(seq, seq[1:]):
                (x1, y1, l1), (x2, y2, l2) = pts[c1], pts[c2]
                if (l1 > 0) == (l2 > 0) or l1 == l2:
                    continue
                f = -l1 / (l2 - l1)
                if along == "y":
                    u1, u2 = py.unit(y1), py.unit(y2)
                    rows.append({"x": x1, "y": py.value(u1 + (u2 - u1) * f), "along": "y"})
                else:
                    u1, u2 = px.unit(x1), px.unit(x2)
                    rows.append({"x": px.value(u1 + (u2 - u1) * f), "y": y1, "along": "x"})
        out += rows
    return out


def summary(nodes, grid, adapt, px, py, free, like, best_row, n_evals, stopped):
    nx, ny = grid
    S = 2 ** adapt
    NX, NY = (nx - 1) * S, (ny - 1) * S
    ok = {c: g for c, g in nodes.items() if g["status"] == "ok" and g["chi2"] is not None}
    no_chi2 = [c for c, g in nodes.items() if g["status"] == "ok" and g["chi2"] is None]
    hb_out = [c for c in no_chi2 if (nodes[c].get("obs") or {}).get("hb_allowed") == 0.0]
    zp_out = [c for c in no_chi2 if c not in hb_out and (nodes[c].get("obs") or {}).get("zp_allowed") == 0.0]
    eft_out = [c for c in no_chi2 if c not in hb_out and c not in zp_out]
    lv = levels()
    res = {"grid": [nx, ny], "adapt": adapt, "nodes": len(nodes), "nodes_ok": len(ok), "nodes_no_chi2": len(no_chi2),
           "nodes_hb_excluded": len(hb_out), "nodes_zp_excluded": len(zp_out),
           "nodes_failed": sum(1 for g in nodes.values() if g["status"] != "ok"),
           "nodes_refined": sum(1 for g in nodes.values() if g.get("level", 0) > 0),
           "evaluations": n_evals, "stopped": stopped, "levels": lv, "dof": DOF, "likelihood": like.mode,
           "free": [p.name for p in free], "profiled": bool(free)}
    nov = [g for c, g in sorted(nodes.items()) if g["status"] == "ok" and g.get("zp_reason")]
    if nov:                  # no verdict of Z'-explorer: a zone of its own in the plot, never crossed by zp_edge
        res["nodes_zp_no_verdict"] = len(nov)
        res["zp_no_verdict"] = [{"x": g["x"], "y": g["y"], "reason": g["zp_reason"]} for g in nov]
    edge_zp = zp_edge(nodes, px, py)
    if edge_zp:
        res["zp_edge"] = edge_zp
    if not ok:
        return {**res, "best": None, "warnings": ["no_node_with_chi2"] + (["eft_not_valid"] if eft_out else [])
                + (["excluded_by_higgsbounds"] if hb_out else []) + (["excluded_by_zprime_searches"] if zp_out else [])}
    cb, gb = min(ok.items(), key=lambda kv: kv[1]["chi2"])
    best = {"params": gb["params"], "chi2": gb["chi2"], "terms": gb["terms"], "observables": gb["obs"], "source": "node"}
    if best_row is not None and best_row["status"] == "ok" and best_row["chi2"] is not None and best_row["chi2"] < gb["chi2"]:
        best = {"params": best_row["params"], "chi2": best_row["chi2"], "terms": best_row.get("terms", []),
                "observables": best_row["obs"], "source": "minimisation"}
    ref = reference([best["chi2"]] + [g["chi2"] for g in ok.values()], like)
    inside = {k: [c for c, g in ok.items() if g["chi2"] - ref <= v] for k, v in lv.items()}
    edge = lambda c: c[0] in (0, NX) or c[1] in (0, NY)
    warn = []
    if stopped:
        warn.append("incomplete")
    if res["nodes_failed"]:
        warn.append("failed_nodes")
    shifted = sum(1 for g in nodes.values() if g.get("mass_shift_note"))
    if shifted:
        res["nodes_mass_shift"] = shifted
        warn.append("eft_and_spheno_masses_differ")       # the two chains do not describe the same heavy states
    if eft_out:
        warn.append("eft_not_valid_in_part_of_the_plane")
    if hb_out:
        warn.append("higgsbounds_excludes_part_of_the_plane")
    if zp_out:
        warn.append("zprime_searches_exclude_part_of_the_plane")
    if len({round(g["chi2"], 9) for g in ok.values()}) == 1:
        # no term of the chi2 varies over the plane (e.g. only the vetoes of Z'-explorer or HiggsBounds): the plane is
        # an allowed region and any node is the 'best' (15 Dec 2026: a B-L profile drew a star at an arbitrary node)
        warn.append("vetoes_only")
    elif like.mode == "smelli" and best["chi2"] >= -lv["1σ"]:
        warn.append("allowed_region_only")                 # no preference over the SM: the regions are exclusions
    elif edge(cb):
        warn.append("best_fit_on_the_border")              # the true minimum may lie outside the plane
    first = next(iter(lv))
    if "allowed_region_only" not in warn and "vetoes_only" not in warn:   # an allowed region reaches the border
        for k in lv:
            if any(edge(c) for c in inside[k]) and len(inside[k]) < len(ok):
                warn.append(f"region_{k}_touches_the_border")
    if 0 < len(inside[first]) < 4:
        warn.append(f"region_{first}_under_resolved")        # fewer than 4 nodes: use a finer grid or a smaller plane
    res.update({"best": best, "best_node": {"node": list(cb), "x": gb["x"], "y": gb["y"], "chi2": gb["chi2"]},
                "reference_chi2": ref, "reference": "sm" if like.mode == "smelli" and ref == 0.0 and best["chi2"] > 0 else "best",
                "nodes_inside": {k: len(v) for k, v in inside.items()}, "warnings": warn})
    return res


def load_grid(folder):
    """-> (config, nodes{(kx, ky): row}) of a finished or interrupted profile."""
    folder = Path(folder)
    cfg = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
    nodes = {}
    for r in sc.read_rows(folder / "grid.jsonl"):
        if "node" in r:
            nodes[tuple(r["node"])] = r
    return cfg, nodes


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def points(cfg, nodes, ndata=None):
    """The nodes as scattered points for the plane plot: x, y, chi2 (nan without chi2), the ``raw`` field of
    every datum, the unit coordinates (for the triangulation), the validity of the EFT and, in ``obs``, every
    numeric column of the nodes (observables and parameters; nan where a node has none), for iso-lines."""
    nan = float("nan")
    nd = len(cfg.get("data") or []) if ndata is None else ndata
    out = {"x": [], "y": [], "u": [], "v": [], "chi2": [], "raw": [[] for _ in range(nd)], "eft_valid": [],
           "failed": [], "hb_excluded": [], "zp_excluded": [], "zp_no_verdict": [], "logx": cfg["x"]["scale"] == "log",
           "logy": cfg["y"]["scale"] == "log",
           "xname": cfg["x"]["name"], "yname": cfg["y"]["name"], "obs": {}}
    nx, ny = cfg["grid"]
    S = 2 ** cfg.get("adapt", 0)
    cols = sorted({k for g in nodes.values() for k, v in (g.get("obs") or {}).items() if _number(v)}
                  | {k for g in nodes.values() for k, v in (g.get("params") or {}).items() if _number(v)})
    for c in cols:
        out["obs"][c] = []
    for (kx, ky), g in sorted(nodes.items()):
        vals = {**(g.get("params") or {}), **(g.get("obs") or {})}
        for c in cols:
            out["obs"][c].append(float(vals[c]) if _number(vals.get(c)) and g["status"] == "ok" else nan)
        bad = g["status"] != "ok"                     # kept, so that the plot covers the whole plane and shows them
        out["failed"].append(1.0 if bad else 0.0)
        out["x"].append(g["x"])
        out["y"].append(g["y"])
        out["u"].append(kx / ((nx - 1) * S))
        out["v"].append(ky / ((ny - 1) * S))
        out["chi2"].append(nan if bad or g["chi2"] is None else g["chi2"])
        out["eft_valid"].append(1.0 if bad else g["obs"].get("eft_valid", 1.0))
        out["hb_excluded"].append(0.0 if bad else (1.0 if g["obs"].get("hb_allowed") == 0.0 else 0.0))
        out["zp_excluded"].append(0.0 if bad or g["chi2"] is not None else
                                  (1.0 if g["obs"].get("zp_allowed") == 0.0 else 0.0))
        out["zp_no_verdict"].append(1.0 if not bad and g.get("zp_reason") else 0.0)
        raws = [x.get("raw", nan) for x in g.get("terms") or []]
        for k in range(nd):
            out["raw"][k].append(raws[k] if k < len(raws) else nan)
    return out


def binned(rows, like, x, y, bins=20, logx=False, logy=False):
    """The same scattered points from a table (a scan or the history of a fit): the lowest chi2 in each bin,
    placed at the centre of the bin. Cheaper than a profile but noisier: an empty bin says nothing."""
    pts = []
    for r in rows:
        try:
            vx, vy = float(r[x]), float(r[y])
            c2, ts, _ = like.evaluate(r)
        except (KeyError, TypeError, ValueError):
            continue
        if (logx and vx <= 0) or (logy and vy <= 0) or math.isnan(vx) or math.isnan(vy):
            continue
        pts.append((vx, vy, c2, ts, r))
    if not pts:
        raise ValueError(tr("No points to plot after the selection"))
    f = lambda v, lg: math.log10(v) if lg else v
    lox, hix = min(f(p[0], logx) for p in pts), max(f(p[0], logx) for p in pts)
    loy, hiy = min(f(p[1], logy) for p in pts), max(f(p[1], logy) for p in pts)
    if hix == lox or hiy == loy:
        raise ValueError(tr("The points do not span a plane in {0} and {1}", x, y))
    cells = {}
    for vx, vy, c2, ts, r in pts:
        i = min(bins - 1, int((f(vx, logx) - lox) / (hix - lox) * bins))
        j = min(bins - 1, int((f(vy, logy) - loy) / (hiy - loy) * bins))
        old = cells.get((i, j))
        better = old is None or (c2 is not None and (old[0] is None or c2 < old[0]))
        if better:
            cells[(i, j)] = (c2, ts, r)
    nan = float("nan")
    cen = lambda k, lo, hi, lg: (10 ** (lo + (k + 0.5) * (hi - lo) / bins)) if lg else lo + (k + 0.5) * (hi - lo) / bins
    out = {"x": [], "y": [], "u": [], "v": [], "chi2": [], "raw": [[] for _ in like.data if like.uses_data],
           "eft_valid": [], "hb_excluded": [], "zp_excluded": [], "zp_no_verdict": [], "logx": logx, "logy": logy,
           "xname": x, "yname": y,
           "obs": {}}
    cols = sorted({k for _, _, r in cells.values() for k, v in r.items() if _number(v)})
    for c in cols:
        out["obs"][c] = []
    best = None
    for (i, j), (c2, ts, r) in sorted(cells.items()):
        for c in cols:
            out["obs"][c].append(float(r[c]) if _number(r.get(c)) else nan)
        out["x"].append(cen(i, lox, hix, logx))
        out["y"].append(cen(j, loy, hiy, logy))
        out["u"].append((i + 0.5) / bins)
        out["v"].append((j + 0.5) / bins)
        out["chi2"].append(nan if c2 is None else c2)
        out["eft_valid"].append(r.get("eft_valid", 1.0))
        out["hb_excluded"].append(1.0 if c2 is None and r.get("hb_allowed") == 0.0 else 0.0)
        out["zp_excluded"].append(1.0 if c2 is None and r.get("zp_allowed") == 0.0 else 0.0)
        out["zp_no_verdict"].append(1.0 if r.get("zp_reason") else 0.0)
        for k in range(len(out["raw"])):
            out["raw"][k].append(ts[k].get("raw", nan) if k < len(ts) else nan)
        if c2 is not None and (best is None or c2 < best[0]):
            best = (c2, float(r[x]), float(r[y]))
    out.update({"best": None if best is None else {"chi2": best[0], "x": best[1], "y": best[2]},
                "filled_bins": len(cells), "bins": bins * bins})
    return out


def corner_grid(rows, like, params, bins=15):
    """The profile likelihood of N parameters from the points of scans, fits or profiles (``plot.make_corner``).

    ``params`` are {'name', 'lo', 'hi', 'log'}. For every parameter, the lowest Δχ² of the points in each bin
    (``one``); for every pair (i > j), the lowest Δχ² in each cell and its state, 0 without points, 1 with points
    but no χ², 2 with χ² (``two``, keyed 'i,j', indexed [bin of j][bin of i]). Δχ² is measured from the
    reference of :func:`reference` (with smelli alone, at most the SM). Rows outside the box are left out."""
    nan = float("nan")
    names = [p["name"] for p in params]
    if len(set(names)) != len(names):
        raise ValueError(tr("A parameter is given twice: {0}", ", ".join(names)))

    def unit(p, v):
        if p["log"]:
            if v <= 0:
                return None
            return (math.log(v) - math.log(p["lo"])) / (math.log(p["hi"]) - math.log(p["lo"]))
        return (v - p["lo"]) / (p["hi"] - p["lo"])

    pts, outside = [], 0
    for r in rows:
        try:
            vals = [float(r[n]) for n in names]
        except (KeyError, TypeError, ValueError):
            continue
        us = [unit(p, v) for p, v in zip(params, vals)]
        if any(u is None or not (-1e-9 <= u <= 1 + 1e-9) or math.isnan(u) for u in us):
            outside += 1
            continue
        idx = [min(bins - 1, max(0, int(u * bins))) for u in us]
        c2 = None
        if r.get("status", "ok") == "ok":
            try:
                c2 = like.evaluate(r)[0]
            except (KeyError, TypeError, ValueError):
                c2 = None
        if c2 is not None and not math.isfinite(c2):
            c2 = None
        pts.append((idx, c2, vals))
    if not pts:
        raise ValueError(tr("No points to plot after the selection"))
    ref = reference([c for _, c, _ in pts], like)
    one = {n: {"dchi2": [nan] * bins, "points": [0] * bins} for n in names}
    two = {f"{i},{j}": {"dchi2": [[nan] * bins for _ in range(bins)], "state": [[0] * bins for _ in range(bins)]}
           for i in range(len(names)) for j in range(i)}
    best, n_chi2 = None, 0
    for idx, c2, vals in pts:
        d = None if c2 is None or ref is None else c2 - ref
        if d is not None:
            n_chi2 += 1
            if best is None or c2 < best[0]:
                best = (c2, vals)
        for k, n in enumerate(names):
            o = one[n]
            o["points"][idx[k]] += 1
            if d is not None and not (o["dchi2"][idx[k]] <= d):
                o["dchi2"][idx[k]] = d
        for key, g in two.items():
            i, j = map(int, key.split(","))
            a, b = idx[j], idx[i]
            if d is not None:
                g["state"][a][b] = 2
                if not (g["dchi2"][a][b] <= d):
                    g["dchi2"][a][b] = d
            elif g["state"][a][b] == 0:
                g["state"][a][b] = 1
    filled = {key: sum(1 for col in g["state"] for s in col if s) / bins ** 2 for key, g in two.items()}
    lv = lk.levels(2)
    return {"params": [dict(p) for p in params], "bins": bins, "ref": ref, "one": one, "two": two,
            "best": None if best is None else dict(zip(names, best[1])),
            "best_chi2": None if best is None else best[0],
            "allowed_region_only": best is not None and like.mode == "smelli" and best[0] >= -lv["1σ"],
            "points": len(pts), "points_chi2": n_chi2, "outside": outside, "filled": filled}
