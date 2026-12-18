"""Runs flavio on the Matchete Wilson coefficients (standalone script).

It is executed with the Python that has flavio and wilson installed:

    python3 flavio_run.py input.json output.json

input.json : {"scale": GeV, "coefficients": {"cll[1, 2, 2, 2]": [re, im], ...},
              "observables": [...], "wcxf": "path of the WCxf file to write"}
             or, with DsixTools as the runner (the default since 9 Dec 2026), the LEFT at low scales:
             {"wet": {"1.8": {"VeeRR_2223": [re, im], ...}, ...}, "obs_scales": {obs: "1.8", ...},
              "observables": [...], "wcxf_dir": "folder for the WCxf files"}
output.json: {"values": {obs: value}, "errors": {obs: message}, "versions": {...}, "unmapped": [...],
              "dropped": [...]}

The Matchete couplings are the Warsaw-basis coefficients of the SMEFT; here they are renamed to the
WCxf names (basis 'Warsaw'), the dimension-5 Weinberg operator is not passed (not in the flavio/wilson
SMEFT runner) and wilson runs the SMEFT to the electroweak scale, matches onto the WET and
translates to the flavio basis. Only standard library, wcxf, wilson and flavio are used.
"""
import json
import re
import sys

NAMES = {
    # bosonic
    "cG": "G", "cGt": "Gtilde", "cW": "W", "cWt": "Wtilde", "cH": "phi", "cHBox": "phiBox", "cHD": "phiD",
    "cHG": "phiG", "cHGt": "phiGtilde", "cHW": "phiW", "cHWt": "phiWtilde", "cHB": "phiB",
    "cHBt": "phiBtilde", "cHWB": "phiWB", "cHWtB": "phiWtildeB",
    # two fermions
    "ceH": "ephi", "cuH": "uphi", "cdH": "dphi", "ceW": "eW", "ceB": "eB", "cuG": "uG", "cuW": "uW",
    "cuB": "uB", "cdG": "dG", "cdW": "dW", "cdB": "dB", "cHl1": "phil1", "cHl3": "phil3", "cHe": "phie",
    "cHq1": "phiq1", "cHq3": "phiq3", "cHu": "phiu", "cHd": "phid", "cHud": "phiud",
    # four fermions
    "cll": "ll", "cqq1": "qq1", "cqq3": "qq3", "clq1": "lq1", "clq3": "lq3", "cee": "ee", "cuu": "uu",
    "cdd": "dd", "ceu": "eu", "ced": "ed", "cud1": "ud1", "cud8": "ud8", "cle": "le", "clu": "lu",
    "cld": "ld", "cqe": "qe", "cqu1": "qu1", "cqu8": "qu8", "cqd1": "qd1", "cqd8": "qd8",
    "cledq": "ledq", "cquqd1": "quqd1", "cquqd8": "quqd8", "clequ1": "lequ1", "clequ3": "lequ3",
    "cduq": "duql", "cqqu": "qque", "cqqq": "qqql", "cduu": "duue"}

DEFAULT_OBS = ["BR(mu->egamma)", "BR(mu->eee)", "CR(mu->e, Al)", "CR(mu->e, Au)",
               "BR(tau->mugamma)", "BR(tau->egamma)", "BR(tau->mumumu)", "BR(tau->eee)"]

_KEY = re.compile(r"^(\w+)\[(.*)\]$")

# Symmetry classes of the four-fermion operators whose index permutations give the *same* operator
# (classes as in wilson.util.smeftutil.C_symm_keys). Matchete writes the Lagrangian as a sum over all
# flavour indices, with symmetric coefficients (e.g. C_ll[2223] = C_ll[2322], both multiplying the
# same operator). WCxf lists each operator once: its coefficient is the sum of all the equivalent
# entries, i.e. the Matchete value times the number of distinct equivalent index orderings
# (wilson divides by that same number when it rebuilds the symmetric arrays). Hermitian-conjugate
# entries are not included: they belong to the h.c. term.
SYMMETRY_CLASS = {"ll": 4, "qq1": 4, "qq3": 4, "uu": 4, "dd": 4, "ee": 6, "qque": 7, "qqql": 8}


def symmetry_factor(op, idx):
    """Number of index orderings of WCxf operator ``op`` (e.g. 'll') with indices ``idx`` (e.g. '2223')
    that give the same operator; 1 for operators without such a symmetry. None for class 8 (qqql): its
    relations are linear combinations, not equalities (``unscale_qqql``)."""
    cls = SYMMETRY_CLASS.get(op)
    if cls is None or len(idx) != 4:
        return 1
    i, j, k, l = idx
    if cls == 4:                                   # interchange of the two currents
        return len({(i, j, k, l), (k, l, i, j)})
    if cls == 6:                                   # interchange of currents + Fierz (same chirality)
        return len({(i, j, k, l), (k, l, i, j), (k, j, i, l), (i, l, k, j)})
    if cls == 7:                                   # first two indices
        return len({(i, j, k, l), (j, i, k, l)})
    return None


def unscale_qqql(b):
    """Class 8 (qqql, the Delta B = Delta L = 1 operator q q q l): from the array of coefficients symmetrized like the
    operator (Matchete's entries, 0-based 3x3x3x3) to the values of the non-redundant WCxf operators. Its symmetries
    relate entries by linear combinations, not by equalities, so there is no single factor per entry: this is
    wilson's ``unscale_8`` (wilson.util.common, the inverse of its ``scale_8``), written out here and checked against
    wilson in the tests. Entries it does not list keep their value."""
    a = [[[[b[p][r][s][t] for t in range(3)] for s in range(3)] for r in range(3)] for p in range(3)]
    for i in range(3):
        a[0][0][1][i] = 2 * b[0][0][1][i]
        a[0][0][2][i] = 2 * b[0][0][2][i]
        a[0][1][1][i] = 2 * b[0][1][1][i]
        a[0][1][2][i] = 2 * b[0][1][2][i] + b[0][2][1][i] - b[1][2][0][i]
        a[0][2][1][i] = b[0][1][2][i] + 3 * b[0][2][1][i] - b[1][0][2][i] - 2 * b[1][2][0][i]
        a[0][2][2][i] = 2 * b[0][2][2][i]
        a[1][0][2][i] = -b[0][2][1][i] + 2 * b[1][0][2][i] + b[1][2][0][i]
        a[1][1][2][i] = 2 * b[1][1][2][i]
        a[1][2][0][i] = -b[0][1][2][i] - 2 * b[0][2][1][i] + b[1][0][2][i] + 3 * b[1][2][0][i]
        a[1][2][2][i] = 2 * b[1][2][2][i]
    return a


def build_wcxf(coeffs, scale, basis_wcs, warnings=None):
    """Matchete coefficients -> {WCxf name: value}; names not in the basis (dependent entries by
    hermiticity/symmetry, dimension 5, ...) are dropped, never guessed. Four-fermion operators with
    equivalent index orderings get the symmetry factor of ``symmetry_factor`` (see SYMMETRY_CLASS)."""
    values, unmapped, dropped = {}, [], []
    qqql = None                                    # class 8: from the whole array (unscale_qqql)
    for key, (re_, im_) in coeffs.items():
        m = _KEY.match(key)
        if m and NAMES.get(m.group(1)) == "qqql":
            idx = [int(x) - 1 for x in m.group(2).split(",")]
            if len(idx) == 4 and all(0 <= x < 3 for x in idx):
                if qqql is None:
                    qqql = [[[[0j] * 3 for _ in range(3)] for _ in range(3)] for _ in range(3)]
                qqql[idx[0]][idx[1]][idx[2]][idx[3]] = complex(re_, im_)
    if qqql is not None:
        qqql = unscale_qqql(qqql)
    for key, (re_, im_) in coeffs.items():
        m = _KEY.match(key)
        if not m:
            continue
        name = m.group(1)
        idx = "".join(x.strip() for x in m.group(2).split(",") if x.strip())
        if name not in NAMES:
            unmapped.append(key)
            continue
        wname = NAMES[name] + ("_" + idx if idx else "")
        if wname in basis_wcs:
            if NAMES[name] == "qqql":
                p, r, s_, t = (int(x) - 1 for x in idx)
                values[wname] = qqql[p][r][s_][t]
                continue
            values[wname] = symmetry_factor(NAMES[name], idx) * complex(re_, im_)
        else:
            dropped.append(key)
    return values, unmapped, dropped


def make_wc(cfg):
    """WCxf object (SMEFT, Warsaw) from the Matchete coefficients of ``cfg`` and a dict with the
    bookkeeping: unmapped and dropped entries, warnings, number of coefficients. Shared with smelli_run."""
    from wilson import wcxf
    basis = wcxf.Basis["SMEFT", "Warsaw"]
    real_wcs = {n for sec in basis.sectors.values() for n, d in sec.items() if d.get("real", False)}
    warnings = []
    values, unmapped, dropped = build_wcxf(cfg["coefficients"], cfg["scale"], set(basis.all_wcs), warnings)
    vals = {}
    for k, v in values.items():
        if k in real_wcs:
            if abs(v.imag) > 1e-6 * max(abs(v.real), 1e-300):
                warnings.append(f"{k}: parte imaginaria {v.imag:.3e} ignorada (el coeficiente es real en la base)")
            vals[k] = float(v.real)
        else:
            vals[k] = complex(v)
    wc = wcxf.WC("SMEFT", "Warsaw", cfg["scale"], {k: _json_value(v) for k, v in vals.items()})
    wc.validate()
    warnings += check_roundtrip(cfg["coefficients"], vals)
    if cfg.get("wcxf"):
        with open(cfg["wcxf"], "w", encoding="utf-8") as fh:
            wc.dump(fh, "json")
    return wc, {"unmapped": unmapped, "dropped": dropped, "warnings": warnings, "n_wcxf": len(vals)}


def check_roundtrip(coeffs, vals, rtol=1e-6):
    """Rebuild the symmetric coefficient arrays from the WCxf values with wilson and compare them with
    the Matchete entries of the four-fermion operators. Returns warnings (empty if they agree or if
    wilson's helper is not available)."""
    try:
        import numpy as np
        from wilson.util import smeftutil
        arrays = smeftutil.wcxf2arrays_symmetrized(vals)
    except Exception:                               # pragma: no cover - depends on the wilson version
        return []
    worst = {}
    for key, (re_, im_) in coeffs.items():
        m = _KEY.match(key)
        if not m or NAMES.get(m.group(1)) not in SYMMETRY_CLASS:
            continue
        op = NAMES[m.group(1)]
        idx = tuple(int(x) - 1 for x in m.group(2).split(","))
        arr = np.asarray(arrays.get(op))
        if arr is None or arr.shape != (3, 3, 3, 3):
            continue
        scale = max(np.max(np.abs(arr)), 1e-300)
        dev = abs(complex(arr[idx]) - complex(re_, im_)) / scale
        worst[op] = max(worst.get(op, 0.0), dev)
    return [f"{op}: WCxf -> symmetric arrays differs from Matchete by {d:.1e} (relative)"
            for op, d in sorted(worst.items()) if d > rtol]


def make_wet(values, scale, wcxf_file=None):
    """WCxf object (WET, JMS basis) at ``scale`` from {name: [re, im]} (the LEFT that DsixTools computed, new physics
    only) and the bookkeeping: names that are not in the basis are dropped (never guessed), a coefficient that is real
    in the basis keeps its real part (a warning if the imaginary part is not negligible)."""
    from wilson import wcxf
    basis = wcxf.Basis["WET", "JMS"]
    allowed = set(basis.all_wcs)
    real_wcs = {n for sec in basis.sectors.values() for n, d in sec.items() if d.get("real", False)}
    vals, dropped, warnings = {}, [], []
    for k, v in values.items():
        re_, im_ = (v[0], v[1]) if isinstance(v, (list, tuple)) else (complex(v).real, complex(v).imag)
        if k not in allowed:
            dropped.append(k)
            continue
        if k in real_wcs:
            if abs(im_) > 1e-6 * max(abs(re_), 1e-300):
                warnings.append(f"{k}: imaginary part {im_:.3e} ignored (the coefficient is real in the basis)")
            vals[k] = float(re_)
        else:
            vals[k] = complex(re_, im_)
    wc = wcxf.WC("WET", "JMS", float(scale), {k: _json_value(v) for k, v in vals.items()})
    wc.validate()
    if wcxf_file:
        with open(wcxf_file, "w", encoding="utf-8") as fh:
            wc.dump(fh, "json")
    return wc, {"dropped": dropped, "warnings": warnings, "n_wcxf": len(vals)}


_SM = {}                  # flavio's SM prediction of each observable, computed once per process


def add_sm(out, observables):
    """``sm_values`` {obs: SM prediction of flavio} and ``ratios`` {obs: value / SM} for the observables computed.
    14 Dec 2026: without them an agent added a point with the couplings at zero and ran Matchete again (12 min) to
    compare the leptoquark S1 with the SM. Observables without an SM prediction (LFV: 0) get no ratio."""
    import flavio
    sm, ratios = {}, {}
    for obs in observables:
        if obs not in out["values"]:
            continue
        if obs not in _SM:
            try:
                _SM[obs] = float(flavio.sm_prediction(obs))
            except Exception:                       # no SM prediction for this observable (or it needs arguments)
                _SM[obs] = None
        s = _SM[obs]
        if s is None:
            continue
        sm[obs] = s
        if s != 0.0:
            ratios[obs] = out["values"][obs] / s
    out["sm_values"], out["ratios"] = sm, ratios


def evaluate_wet(cfg):
    """flavio predictions from the LEFT of DsixTools: ``cfg["wet"]`` = {scale (text): {JMS name: [re, im]}} and
    ``cfg["obs_scales"]`` = {observable: scale (text)}; each observable is computed from the LEFT at its scale."""
    import flavio
    import wilson
    out = {"values": {}, "errors": {}, "unmapped": [], "dropped": [], "warnings": [], "n_wcxf": 0, "scales": {},
           "versions": {"flavio": flavio.__version__, "wilson": wilson.__version__}}
    objs = {}
    for key, values in (cfg.get("wet") or {}).items():
        f = None
        if cfg.get("wcxf_dir"):
            f = f"{cfg['wcxf_dir']}/wet_jms_{key.replace('.', 'p')}GeV.json"
        wc, info = make_wet(values, float(key), f)
        objs[key] = wilson.Wilson.from_wc(wc)
        out["dropped"] += [n for n in info["dropped"] if n not in out["dropped"]]
        out["warnings"] += info["warnings"]
        out["n_wcxf"] = max(out["n_wcxf"], info["n_wcxf"])
        out["scales"][key] = info["n_wcxf"]
    scales = cfg.get("obs_scales") or {}
    for obs in cfg.get("observables") or DEFAULT_OBS:
        key = scales.get(obs)
        if key not in objs:
            out["errors"][obs] = f"no LEFT at the scale of this observable ({key})"
            continue
        try:
            out["values"][obs] = float(flavio.np_prediction(obs, objs[key]))
        except Exception as e:                      # one failing observable must not stop the others
            out["errors"][obs] = f"{type(e).__name__}: {e}"[:300]
    if cfg.get("sm"):
        add_sm(out, cfg.get("observables") or DEFAULT_OBS)
    return out


def evaluate(cfg):
    """flavio predictions for the Matchete coefficients of ``cfg`` (the dict of the output file); with ``wet`` in
    ``cfg``, for the LEFT that DsixTools computed (``evaluate_wet``)."""
    if cfg.get("wet") is not None:
        return evaluate_wet(cfg)
    import flavio
    import wilson
    wc, info = make_wc(cfg)
    w = wilson.Wilson.from_wc(wc)
    out = {"values": {}, "errors": {}, **info,
           "versions": {"flavio": flavio.__version__, "wilson": wilson.__version__}}
    for obs in cfg.get("observables") or DEFAULT_OBS:
        try:
            out["values"][obs] = float(flavio.np_prediction(obs, w))
        except Exception as e:                      # one failing observable must not stop the others
            out["errors"][obs] = f"{type(e).__name__}: {e}"[:300]
    if cfg.get("sm"):
        add_sm(out, cfg.get("observables") or DEFAULT_OBS)
    return out


def session_open(cfg):
    """Persistent mode (py_server.py): flavio and wilson are imported once."""
    import flavio  # noqa: F401
    import wilson  # noqa: F401
    return None


def session_point(state, req):
    return evaluate(req)


def main(inp, outp):
    out = evaluate(json.load(open(inp, encoding="utf-8")))
    json.dump(out, open(outp, "w", encoding="utf-8"), indent=1)


def _json_value(v):
    """WCxf value: a float, or {"Re": ..., "Im": ...} for a complex coefficient."""
    return v if isinstance(v, float) else {"Re": v.real, "Im": v.imag}


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
