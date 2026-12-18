"""Standalone script run with the Python that has smelli (like flavio_run.py, it must not import hepmate).

    python3 smelli_run.py input.json output.json

The input is the same JSON as flavio_run.py (``scale``, ``coefficients``, optional ``wcxf``) plus the
optional keys ``include`` / ``exclude`` (smelli likelihood file names), ``fix_ckm``, ``top`` and ``min_pull``.
It writes the change in log-likelihood with respect to the SM (global and per sector) and the observables
that the model changes most (largest |pull SM|).
"""
import json
import math
import sys
import time


OBSERVABLE_COLUMNS = {
    "theory": "prediction of the model at this point",
    "experiment": "measured value (central)",
    "pull exp.": "distance in sigma between the model's prediction and the experiment; it includes the tensions "
                 "that the SM already has",
    "pull SM": "how much the model changes the fit of this observable with respect to the SM, in sigma: "
               "sign(dchi2) * sqrt(|dchi2|), dchi2 = chi2(model) - chi2(SM); positive: worse than the SM, negative: "
               "better. It is not the SM's own pull from the experiment, which smelli does not list here",
}


def _num(x):
    """JSON-safe number (nan/inf become None; non-numbers become strings)."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return x if math.isfinite(x) else None


def open_likelihood(cfg):
    """(GlobalLikelihood, seconds it took to build). It is the expensive part: once per process."""
    import smelli
    kw = {"fix_ckm": bool(cfg.get("fix_ckm", False))}
    if cfg.get("include"):
        kw["include_likelihoods"] = cfg["include"]
    if cfg.get("exclude"):
        kw["exclude_likelihoods"] = cfg["exclude"]
    t0 = time.time()
    gl = smelli.GlobalLikelihood(**kw)
    return gl, time.time() - t0


def evaluate(gl, t_init, cfg, settings=None):
    """Δ log L of the Matchete coefficients of ``cfg`` with an already built ``gl``."""
    import flavio
    import smelli
    import wilson
    import flavio_run as fr                       # same folder: the WCxf builder shared with flavio
    wc, info = fr.make_wc(cfg)
    w = wilson.Wilson.from_wc(wc)
    t0 = time.time()
    pp = gl.parameter_point(w)
    dll = {k: float(v) for k, v in pp.log_likelihood_dict().items()}
    t_point = time.time() - t0
    out = {"delta_log_likelihood": dll,
           "delta_chi2": {k: -2.0 * v for k, v in dll.items()},
           "n_observables": {}, "p_values": {}, "observables": [], **info,
           "settings": settings or {"fix_ckm": bool(cfg.get("fix_ckm", False)), "include": cfg.get("include"),
                                    "exclude": cfg.get("exclude")},
           "seconds": {"init": round(t_init, 1), "point": round(t_point, 1)},
           "versions": {"smelli": smelli.__version__, "flavio": flavio.__version__, "wilson": wilson.__version__}}
    try:
        out["n_observables"] = {k: int(v) for k, v in gl.number_observations_dict().items()}
    except Exception as e:                        # optional extras must not lose the main result
        out["n_observables_error"] = f"{type(e).__name__}: {e}"[:200]
    try:
        out["p_values"] = {k: _num(v) for k, v in pp.pvalue_dict().items()}
    except Exception as e:
        out["p_values_error"] = f"{type(e).__name__}: {e}"[:200]
    try:
        # the observables the model changes most: |pull SM| (not the raw pull from experiment, which is
        # dominated by tensions that the SM already has and that this model does not touch)
        df = pp.obstable()
        key = df["pull SM"].abs()
        df = df.loc[key.sort_values(ascending=False).index]
        df = df[df["pull SM"].abs() > float(cfg.get("min_pull", 0))]
        for idx, row in df.head(int(cfg.get("top", 15))).iterrows():
            rec = {"observable": str(idx)}
            rec.update({str(c): _num(row[c]) if c != "name" else str(row[c]) for c in df.columns})
            out["observables"].append(rec)
        # what the columns mean, next to them (17 Dec 2026: an agent read "pull SM" as the SM's own tension)
        out["observables_columns"] = OBSERVABLE_COLUMNS
    except Exception as e:
        out["observables_error"] = f"{type(e).__name__}: {e}"[:200]
    return out


# ------------------------------------------------------------------------------------------- scans and fits
def _sectors(gl):
    """{file name: (Fast)Likelihood} of the loaded sectors."""
    return {**gl.fast_likelihoods, **gl.likelihoods}


def _measurement_likelihood(lh):
    """The flavio MeasurementLikelihood of a sector (a FastLikelihood wraps a Likelihood)."""
    return lh.likelihood.measurement_likelihood if hasattr(lh, "pseudo_measurement") else lh.measurement_likelihood


def observable_names(gl):
    """{sector: [observable]} of the loaded sectors; observables with arguments (q² bins) are written
    as 'name[arg1,arg2]'. Only the names without arguments can be replaced by data of the user."""
    def text(o):
        return o if isinstance(o, str) else f"{o[0]}[{','.join(str(x) for x in o[1:])}]"
    return {k: sorted(text(o) for o in lh.observables) for k, lh in _sectors(gl).items()}


def evaluate_sectors(state, req):
    """Δ log L per sector for one point, for scans and fits (no observable table, no p-values).

    ``req``: the Matchete coefficients (``scale``, ``coefficients``) plus ``sectors`` (file names; default
    all the loaded ones), ``exclude_observables`` (flavio names replaced by data of the user: they are
    left out of every sector, and so is their SM reference) and ``observables`` (flavio names whose
    predictions are returned when a computed sector contains them: they come from the same evaluation,
    at no extra cost). The SM reference of each (sector, excluded observables) is computed once."""
    import flavio
    import wilson
    import flavio_run as fr
    gl = state["gl"]
    have = _sectors(gl)
    names = req.get("sectors") or list(have)
    unknown = [n for n in names if n not in have]
    if unknown:
        raise ValueError("sectors not loaded in this session: " + ", ".join(unknown))
    excl = set(req.get("exclude_observables") or [])
    wc, info = fr.make_wc(req)
    w = wilson.Wilson.from_wc(wc)
    t0 = time.time()
    pp = gl.parameter_point(w)
    par_np, w_np = pp.par_dict_np, pp.w        # CKM elements extracted with new physics (unless fix_ckm)
    par_sm = gl.par_dict_sm
    sm = state.setdefault("sm", {})
    dll, used, times = {}, {}, {}
    for n in names:
        lh = have[n]
        ex = sorted(excl & {o for o in lh.observables if isinstance(o, str)})
        key = (n, tuple(ex))
        if key not in sm:
            sm[key] = float(lh.log_likelihood(par_sm, flavio.WilsonCoefficients(), delta=True,
                                              exclude_observables=ex or None))
        t1 = time.time()
        dll[n] = float(lh.log_likelihood(par_np, w_np, delta=True, exclude_observables=ex or None)) - sm[key]
        times[n] = round(time.time() - t1, 3)
        if ex:
            used[n] = ex
    preds = {}
    for o in req.get("observables") or []:
        for n in names:
            ml = _measurement_likelihood(have[n])
            if o in ml.observables:
                try:
                    preds[o] = _num(ml.get_predictions_par(par_np, w_np)[o])     # cached by flavio
                except Exception as e:                   # pragma: no cover - a failing prediction
                    preds[o] = None
                    info.setdefault("warnings", []).append(f"{o}: {type(e).__name__}: {e}"[:200])
                break
    dll["global"] = sum(v for k, v in dll.items())
    return {"delta_log_likelihood": dll, "excluded": used, "predictions": preds, "sector_seconds": times,
            "seconds": {"point": round(time.time() - t0, 2)}, "n_wcxf": info["n_wcxf"],
            "warnings": info["warnings"],
            "versions": {"smelli": __import__("smelli").__version__, "flavio": flavio.__version__,
                         "wilson": wilson.__version__}}


def session_open(cfg):
    """Persistent mode (py_server.py): the likelihood is built once for all the points."""
    gl, t_init = open_likelihood(cfg)
    return {"gl": gl, "t_init": t_init, "cfg": cfg}


def session_point(state, req):
    op = req.get("op", "point")
    if op == "sectors":                               # scans and fits
        return evaluate_sectors(state, req)
    if op == "observables":                           # what the loaded sectors contain
        return {"observables": observable_names(state["gl"])}
    return evaluate(state["gl"], state["t_init"], req)


def main(inp, outp):
    cfg = json.load(open(inp, encoding="utf-8"))
    gl, t_init = open_likelihood(cfg)
    json.dump(evaluate(gl, t_init, cfg), open(outp, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
