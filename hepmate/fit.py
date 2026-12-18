"""Chi-square fits (best fit, not a posterior): minimise chi2 over parameters of the model.

The chi2 is that of ``hepmate.likelihood``: smelli by default (-2 Δ log L with respect to the SM, from
the EFT chain at every point) plus the user's data of the ``likelihood:`` block of the YAML (or, in old
YAMLs, ``fit.data``). A point where the chain fails, or where the EFT is not valid while smelli is part of
the likelihood, has no chi2: the optimiser sees ``FAIL_CHI2`` there. chi2 values above ``FAIL_CHI2`` are
seen as ``FAIL_CHI2`` too (smelli's chi2 of an excluded point can be 1e27), so the optimiser is not driven
by the size of an exclusion.

The history uses the same columns as a scan (plus ``chi2``), so ``hepmate plot`` works on both.
The evaluation of the chain is ``scan.Evaluator``; the optimiser only sees a function of the
parameters scaled to [0, 1] (log parameters in log scale).

Parallel evaluation (``--jobs N``, an evaluator of ``hepmate.parallel`` with ``jobs > 1``): differential
evolution then works by generations (``updating="deferred"``, ``vectorized=True``) and the candidates of a
generation are evaluated by N workers at a time. The rows are numbered in the order of the candidates, so for a
given seed the fit is the same with 2, 4 or 8 workers. With one worker the update stays ``immediate`` (as before
``--jobs`` existed, so the fits already made are reproduced): a fit with ``--jobs 1`` and one with ``--jobs 4``
follow different paths for the same seed, both valid. Nelder-Mead is sequential and always runs with one worker.
"""
import json
import time
from pathlib import Path

from . import scan as sc
from .i18n import t as tr
from .likelihood import (HUGE, Datum, Likelihood, chi2, n_data, parse_data, sigma_of_dchi2, term, terms,  # noqa: F401
                         z_of_cl)

FAIL_CHI2 = 1e8
METHODS = ("de", "nelder-mead")


class _Stop(Exception):
    pass


class _Fatal(Exception):
    """Carries an error out of scipy, which would wrap ValueError in RuntimeError."""


def as_likelihood(like):
    """A Likelihood, or a list of Datum (the user's data only, as before)."""
    return like if isinstance(like, Likelihood) else Likelihood(list(like), mode="user", source="fit.data")


def run_fit(outdir, cfg, params, like, evaluate, method="de", max_evals=300, seed=1, x0=None, log=None,
            max_time=None, now=time.monotonic, final=None):
    """Minimise chi2 with scipy. ``evaluate(values, tag) -> (status, obs, info)`` as in a scan.

    ``final(values) -> (status, obs, info)``, if given, re-evaluates the best point with every smelli sector
    (the run itself used only the sectors kept by the screening); the result goes to ``best['all_sectors']``.
    ``evaluate.jobs`` > 1 (``hepmate.parallel``) evaluates the generations of differential evolution in
    parallel (see the module doc)."""
    try:
        import numpy as np
        from scipy import optimize
    except ImportError as e:                                   # pragma: no cover
        raise RuntimeError(tr("hepmate fit needs numpy and scipy (pip install numpy scipy)")) from e
    if method not in METHODS:
        raise ValueError(tr("Unknown method {0}: use one of {1}", method, ", ".join(METHODS)))
    like = as_likelihood(like)
    outdir = Path(outdir)
    meta, jl = outdir / "fit.json", outdir / "history.jsonl"
    if meta.exists() or jl.exists():
        raise FileExistsError(tr("{0} already exists: use another --label", outdir))
    outdir.mkdir(parents=True, exist_ok=True)
    d = len(params)
    jobs = int(getattr(evaluate, "jobs", 1) or 1) if method == "de" else 1
    updating = "deferred" if jobs > 1 else "immediate"
    cfg = {**cfg, "method": method, "max_evals": max_evals, "seed": seed, "likelihood": like.mode, "jobs": jobs,
           **({"updating": updating} if method == "de" else {}),
           "data": [x.as_dict() for x in like.data] if like.uses_data else []}
    meta.write_text(json.dumps(cfg, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    rows = []
    t_start = now()
    fh = open(jl, "a", encoding="utf-8")

    def values_of(u):
        u = [min(1.0, max(0.0, float(x))) for x in u]
        return {p.name: p.value(x) for p, x in zip(params, u)}

    def make_row(i, values, status, obs, info, seconds):
        """The row of one evaluation (chi2 of the likelihood); _Fatal if the chain lacks an observable of the data."""
        ts, c2 = [], None
        if status == "ok":
            try:
                c2, ts, _ = like.evaluate({**values, **obs})
            except KeyError as e:
                raise _Fatal(ValueError(tr("The chain does not produce the observable {0}; available: {1}",
                                           e.args[0], ", ".join(sorted(obs))))) from None
        return {"index": i, "params": values, "status": status, "obs": obs, "chi2": c2,
                "seconds": seconds, **({"terms": ts} if ts else {}), **({"info": info} if info else {})}

    def commit(row):
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        fh.flush()
        rows.append(row)

    def energy(row):
        c2 = row["chi2"]
        return FAIL_CHI2 if c2 is None else min(c2, FAIL_CHI2)

    def time_over():
        return max_time is not None and now() - t_start > max_time

    def objective(u):
        """One point (serial: Nelder-Mead, and differential evolution with one worker)."""
        if len(rows) >= max_evals:
            raise _Stop("max_evals")
        if time_over():
            raise _Stop("max_time")
        values = values_of(u)
        t0 = now()
        try:
            status, obs, info = evaluate(values, len(rows))
        except KeyboardInterrupt:
            raise _Stop("interrupted")
        except Exception as e:
            status, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
        row = make_row(len(rows), values, status, obs, info, round(now() - t0, 2))
        commit(row)
        if log:
            log(row["index"], max_evals, row)
        return energy(row)

    def timed(arg):
        """One point of a generation, in a worker thread -> (status, obs, info, seconds); a crash is a status."""
        i, values = arg
        t0 = now()
        try:
            status, obs, info = evaluate(values, i)
        except Exception as e:
            status, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
        return status, obs, info, round(now() - t0, 2)

    def generation(us):
        """A whole generation of differential evolution (``vectorized``: ``us`` has shape (d, S)), evaluated by
        ``jobs`` workers at a time. The rows are numbered and written in the order of the candidates, not of
        completion, so for a given seed the run does not depend on the number of workers. If ``max_evals`` falls
        inside the generation only the candidates up to it are evaluated; ``max_time`` stops starting new ones."""
        from . import parallel
        cands = np.asarray(us, dtype=float).reshape(d, -1).T
        base = len(rows)
        left = max_evals - base
        if left <= 0:
            raise _Stop("max_evals")
        if time_over():
            raise _Stop("max_time")
        todo = {base + j: values_of(u) for j, u in enumerate(cands[:left])}
        got = {}

        def finished(i, res):
            row = make_row(i, todo[i], *res)
            got[i] = row
            if log:
                log(i, max_evals, row)
        try:
            r = parallel.run_many(timed, [(i, (i, v)) for i, v in todo.items()], jobs, finished, stop=time_over)
        finally:
            for i in sorted(got):          # what was evaluated is kept, also when the run stops here
                commit(got[i])
        if r == "interrupted":
            raise _Stop("interrupted")
        if r == "stopped" or len(got) < len(todo):
            raise _Stop("max_time")
        if len(todo) < len(cands):
            raise _Stop("max_evals")
        return np.array([energy(got[i]) for i in sorted(got)])

    start = None
    if x0:
        start = np.array([p.unit(x0[p.name]) if p.name in x0 else 0.5 for p in params])
    stopped = None
    try:
        if method == "de":
            pop = max(5, min(15, max_evals // (4 * d)))
            kw = dict(seed=seed, maxiter=10 ** 6, popsize=pop, tol=1e-8, polish=False, updating=updating)
            if start is not None:
                kw["x0"] = start
            if jobs > 1:
                kw["vectorized"] = True
            optimize.differential_evolution(generation if jobs > 1 else objective, [(0.0, 1.0)] * d, **kw)
        else:
            x = start if start is not None else np.full(d, 0.5)
            optimize.minimize(objective, x, method="Nelder-Mead", bounds=[(0.0, 1.0)] * d,
                              options={"maxfev": max_evals, "xatol": 1e-6, "fatol": 1e-6})
    except _Stop as e:
        stopped = str(e)
    except KeyboardInterrupt:                      # outside an evaluation (in scipy, between two generations)
        stopped = "interrupted"
    except _Fatal as e:
        raise e.args[0] from None
    finally:
        fh.close()

    sc.write_csv(outdir / "history.csv", rows, [p.as_dict() for p in params])
    best = best_result(rows, like, params, method, seed, stopped)
    best["jobs"] = jobs
    if method == "de":
        best["updating"] = updating
    if final is not None and best.get("best"):
        best["all_sectors"] = check_all_sectors(best["best"], like, final)
    (outdir / "best.json").write_text(json.dumps(best, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    best.update({"dir": str(outdir), "csv": str(outdir / "history.csv")})
    return best


def check_all_sectors(b, like, final):
    """Re-evaluate the best point with every smelli sector and compare with the chi2 of the run."""
    try:
        status, obs, _ = final(b["params"])
    except Exception as e:                                       # pragma: no cover
        status, obs = f"error: {type(e).__name__}: {e}", {}
    out = {"status": status}
    if status == "ok":
        c2 = like.evaluate({**b["params"], **obs})[0]
        out.update({"chi2": c2, "dchi2_smelli": obs.get("dchi2_smelli"),
                    "difference": None if c2 is None else c2 - b["chi2"],
                    "sectors": {k[len("dlogL:"):]: v for k, v in obs.items() if k.startswith("dlogL:")}})
    return out


def preference(like, best_chi2, n_params):
    """With smelli alone the SM (the decoupling limit of the model) has chi2 = 0: how much better the best
    fit is, in sigmas for ``n_params`` parameters. -> (Δχ² = best - SM, sigmas) or None."""
    if like.mode != "smelli" or best_chi2 is None:
        return None
    d = best_chi2
    return d, (sigma_of_dchi2(-d, max(1, n_params)) if d < 0 else 0.0)


def best_result(rows, like, params, method, seed, stopped):
    like = as_likelihood(like)
    ok = [r for r in rows if r["status"] == "ok" and r.get("chi2") is not None]
    res = {"method": method, "seed": seed, "evaluations": len(rows), "ok": len(ok), "stopped": stopped,
           "likelihood": like.mode,
           "no_chi2": sum(1 for r in rows if r["status"] == "ok" and r.get("chi2") is None)}
    hb = sum(1 for r in rows if r["status"] == "ok" and r.get("chi2") is None and (r.get("obs") or {}).get("hb_allowed") == 0.0)
    if hb:
        res["hb_excluded"] = hb
    zp = sum(1 for r in rows if r["status"] == "ok" and r.get("chi2") is None
             and (r.get("obs") or {}).get("hb_allowed") != 0.0 and (r.get("obs") or {}).get("zp_allowed") == 0.0)
    if zp:
        res["zp_excluded"] = zp
    if not ok:
        return {**res, "best": None}
    b = min(ok, key=lambda r: r["chi2"])
    ts = b.get("terms", [])
    res["best"] = {"index": b["index"], "params": b["params"], "chi2": b["chi2"], "terms": ts,
                   "observables": b["obs"]}
    if like.uses_smelli:
        res["best"]["dchi2_smelli"] = b["obs"].get("dchi2_smelli")
    pref = preference(like, b["chi2"], len(params))
    if pref is not None:
        res["sm"] = {"dchi2_best_minus_sm": pref[0], "sigma": pref[1]}
    if like.mode == "user":
        # chi2/dof and p-value only for the user's data alone (smelli's hundreds of correlated observables
        # with Δχ² relative to the SM do not define them)
        dof = n_data(like.data, ts) - len(params)
        res["dof"] = dof if dof > 0 else None
        if dof > 0:
            res["chi2_dof"] = b["chi2"] / dof
            try:
                from scipy import stats
                res["p_value"] = float(stats.chi2.sf(b["chi2"], dof))
            except ImportError:                                    # pragma: no cover
                pass
    return res


# --------------------------------------------------------------------------- the best point as a named point
def point_name(label):
    """Name of the point of a fit in the points: block: 'fit_<label>' with only letters, digits, '_' and '-'."""
    import re
    return "fit_" + re.sub(r"[^\w-]", "_", str(label))


def best_point(model, params, point=None, set_entries=(), name="fit"):
    """The best point of a fit as a named point of the ``points:`` block, ready to paste into the YAML.

    ``params`` are the fitted values ({name: value}, Lagrangian names or SPheno entries such as MINPAR.5), ``point``
    the named point the fit started from, ``set_entries`` the (BLOCK, key, value) of --set. An SPheno entry is
    written with the name of the Lagrangian parameter whose input it is (``MINPAR.5`` -> ``lambda5``); one that is
    the input of no parameter (a switch, an SM input) cannot be part of a point and is listed in ``not_in_block``.
    The block holds what differs from the base point (``parameters:``), with every number in full (repr), so the
    pasted point is the point of the fit. It is checked by reading it back: the point in the names of the
    Lagrangian and the SPheno input must be those of the fit; a difference goes to ``warnings``.

    -> {"name", "values" ({key: YAML value}), "text" (the YAML), "not_in_block" ([text of --set]), "warnings",
    "same"} or None when the YAML has no parameters: block (a named point needs it)."""
    import copy
    import re
    import numpy as np
    import yaml
    from . import params as pm
    from .steps import spheno as sp
    if not pm.raw_block(model):
        return None
    specs = pm.specs(model)
    full = pm.read(model, point=point)
    spheno = list(sp.yaml_assignments(model, point=point))      # later entries win (as in the SPheno input)
    not_in_block, warnings, skip = [], [], set()

    def apply(lname, value):
        nonlocal full
        full = pm.set_value(model, full, lname, value, specs)

    for b, k, v in set_entries:
        spheno.append((b, tuple(k), v))
        lname = pm.entry_name(model, b, k, specs)
        if lname is None:
            not_in_block.append(f"{b}.{'.'.join(map(str, k))}={v}")
            skip.add((b, tuple(k)))
        else:
            apply(lname, float(v))
    for n, v in params.items():
        if pm.is_lagrangian_name(n):
            for b, k, s in pm.signed_entries(model, n, specs):
                spheno.append((b, tuple(k), s * v))
            apply(n, v)
        else:
            from .scan import entry_key
            b, k = entry_key(n)
            spheno.append((b, tuple(k), v))
            lname = pm.entry_name(model, b, k, specs)
            if lname is None:
                not_in_block.append(f"{n}={v!r}")
                skip.add((b, tuple(k)))
            else:
                apply(lname, v)
    spheno = {(b, tuple(k)): v for b, k, v in pm.mirror_entries(model, spheno)}   # [j,i] of (anti)symmetric matrices
    values = pm.point_entries(model, full, sp=specs)
    class Dumper(yaml.SafeDumper):              # mappings in block style, lists (rows of a matrix) in flow style
        pass
    Dumper.add_representer(list, lambda d, x: d.represent_sequence("tag:yaml.org,2002:seq", x, flow_style=True))
    Dumper.add_representer(str, lambda d, x: d.represent_scalar(                       # "M_N[1]", "1e-3+2e-4i"
        "tag:yaml.org,2002:str", x, style='"' if re.search(r"[\[(]|i$", x) else None))
    text = yaml.dump({"points": {name: values}}, Dumper=Dumper, sort_keys=False, allow_unicode=True,
                     default_flow_style=False, width=1000)
    # read it back as the YAML would: the same Lagrangian point and the same SPheno input
    back = copy.copy(model)
    back.points = {**(getattr(model, "points", None) or {}), name: (yaml.safe_load(text)["points"][name] or {})}
    again = pm.read(back, point=name)
    same = set(again) == set(full) and all(np.array_equal(np.asarray(again[k], dtype=complex),
                                                          np.asarray(full[k], dtype=complex)) for k in full)
    if not same:
        warnings.append("lagrangian")
    new = {(b, tuple(k)): v for b, k, v in pm.mirror_entries(model, sp.yaml_assignments(back, point=name))}
    for key in sorted(set(spheno) | set(new), key=str):
        if key in skip:
            continue                                     # listed in not_in_block
        x, y = spheno.get(key), new.get(key)
        try:
            ok = x is not None and y is not None and abs(float(x) - float(y)) <= 1e-12 * max(abs(float(x)), abs(float(y)), 1e-300)
        except (TypeError, ValueError):
            ok = x == y
        if not ok:
            warnings.append(f"{key[0]}.{'.'.join(map(str, key[1]))}")
    return {"name": name, "values": values, "text": text, "not_in_block": not_in_block, "warnings": warnings,
            "same": same and len(warnings) == 0}
