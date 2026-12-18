"""Scalar potential: boundedness from below and perturbative unitarity (tree level).

The quartic part V4 is built in real components from the declared terms, with the same
contraction rule as the SARAH output: fields are contracted in adjacent pairs
(1,2)(3,4); a pair with one conjugated field is an inner product, a pair of doublets
without (or with two) conjugates is contracted with epsilon, singlets multiply.
Supported: SU(2) singlets and doublets, colourless; real singlets. Other cases are reported
as not supported.

Convention: L = -(sum factor * coupling * term) (+h.c.), so V = sum factor * coupling * term (+h.c.).

* Bounded from below (BFB): V4 > 0 on the unit sphere of all real components. Checked
  numerically (many local minimisations from random starts): a strong indication, not a proof.
* Perturbative unitarity: high-energy 2->2 scattering of the scalars. With
  lambda_abcd = d^4 V4 / dphi_a dphi_b dphi_c dphi_d and two-particle states |ab> (a <= b,
  1/sqrt(2) for identical particles), every eigenvalue x of the scattering matrix must
  satisfy |x| < 8 pi  (|Re a_0| < 1/2).
"""
import numpy as np
import sympy as sp

from .checks import canon


class NotSupported(Exception):
    pass


def _scalar_components(model):
    """{field: list of complex sympy expressions (one per SU(2) component)}, real variables."""
    from .ewsb import _su2_dim, su2l_factors
    comps, xs = {}, []
    for f in model.fields.values():
        if f.is_fermion:
            continue
        if any(p != tuple(0 for _ in p) and len(set(p)) > 1 for i, p in enumerate(f.partitions)
               if model.su[i][1] == 3):
            comps[f.name] = None                       # coloured scalar: not supported
            continue
        d = _su2_dim(model, f)
        if d == 0:                                   # bidoublet of two SU(2) factors
            dims = [int(f.reps.get(g, "1")) for g in su2l_factors(model)
                    if str(f.reps.get(g, "1")).isdigit()]
            if [d_ for d_ in dims if d_ > 1] != [2, 2]:
                comps[f.name] = None
                continue
            if f.real:                               # self-dual: {{P0, Pp}, {-Pp*, P0*}}/Sqrt[2]
                a, b, c, e = sp.symbols(f"{f.name}0_a {f.name}0_b {f.name}p_a {f.name}p_b", real=True)
                xs += [a, b, c, e]
                p0, pp = (a + sp.I * b) / sp.sqrt(2), (c + sp.I * e) / sp.sqrt(2)
                comps[f.name] = [p0 / sp.sqrt(2), pp / sp.sqrt(2),
                                 -sp.conjugate(pp) / sp.sqrt(2), sp.conjugate(p0) / sp.sqrt(2)]
            else:                                    # general complex bidoublet {{a, b}, {c, d}}
                lst = []
                for k in range(4):
                    a, b = sp.symbols(f"{f.name}{k}_a {f.name}{k}_b", real=True)
                    xs += [a, b]
                    lst.append((a + sp.I * b) / sp.sqrt(2))
                comps[f.name] = lst
            continue
        if d > 2:
            comps[f.name] = None
            continue
        if f.real:
            if d != 1:
                comps[f.name] = None
                continue
            x = sp.Symbol(f"{f.name}_r", real=True)
            xs.append(x)
            comps[f.name] = [x]
        else:
            lst = []
            for k in range(d):
                a, b = sp.symbols(f"{f.name}{k}_a {f.name}{k}_b", real=True)
                xs += [a, b]
                lst.append((a + sp.I * b) / sp.sqrt(2))
            comps[f.name] = lst
    return comps, xs


def _pair(model, comps, A, B):
    (na, ca), (nb, cb) = A, B
    va, vb = comps[na], comps[nb]
    if va is None or vb is None:
        raise NotSupported(f"field not supported in the potential: {na if va is None else nb}")
    if model.fields[na].real and len(va) == 1:      # real singlet: conjugation is trivial
        ca = False
    if model.fields[nb].real and len(vb) == 1:
        cb = False
    xa = [sp.conjugate(z) if ca else z for z in va]
    xb = [sp.conjugate(z) if cb else z for z in vb]
    if len(xa) != len(xb):
        if len(xa) == 1 and len(xb) == 1:
            return xa[0] * xb[0]
        raise NotSupported(f"unsupported contraction: ({na}{'*' if ca else ''}, {nb}{'*' if cb else ''})")
    if len(xa) == 1:
        return xa[0] * xb[0]
    if ca != cb:
        return sum(p * q for p, q in zip(xa, xb))
    if len(xa) == 4:                                    # two bidoublets: epsilon x epsilon
        return xa[0] * xb[3] - xa[1] * xb[2] - xa[2] * xb[1] + xa[3] * xb[0]
    return xa[0] * xb[1] - xa[1] * xb[0]               # epsilon contraction of two doublets


def quartic_potential(model, values=None):
    """(V4 sympy expression, list of real variables, list of coupling names used)."""
    comps, xs = _scalar_components(model)
    V, used = sp.Integer(0), []
    for t in model.declared:
        fl = t["fields"]
        if len(fl) != 4 or any(model.fields[n].is_fermion for n, _ in fl):
            continue
        term = _pair(model, comps, fl[0], fl[1]) * _pair(model, comps, fl[2], fl[3])
        c = sp.Symbol(t["coupling"], real=True) if values is None else sp.nsimplify(values[t["coupling"]])
        fac = sp.Rational(t["factor"]) if t["factor"] not in ("", "1") else 1
        piece = fac * c * term
        if canon(model, list(fl))[1]:
            piece = piece + sp.conjugate(piece)
        V += piece
        used.append(t["coupling"])
    return sp.expand(sp.simplify(sp.expand(V))), xs, used


def _values(model, values):
    vals = {}
    vals.update((model.sarah.get("spheno", {}) or {}).get("defaults", {}) or {})
    vals.update(getattr(model, "values", {}) or {})
    vals.update(values or {})
    return vals


def required_couplings(model):
    return [t["coupling"] for t in model.declared
            if len(t["fields"]) == 4 and not any(model.fields[n].is_fermion for n, _ in t["fields"])]


def bounded_from_below(model, values=None, starts=80, seed=1):
    vals = _values(model, values)
    need = required_couplings(model)
    missing = [c for c in need if c not in vals]
    if missing:
        return {"available": False, "reason": f"missing values for: {', '.join(missing)}"}
    try:
        V, xs, _ = quartic_potential(model, vals)
    except NotSupported as e:
        return {"available": False, "reason": str(e)}
    if not xs or V == 0:
        return {"available": False, "reason": "no quartic terms"}
    f = sp.lambdify([xs], V, "numpy")
    g = sp.lambdify([xs], [sp.diff(V, x) for x in xs], "numpy")
    from scipy.optimize import minimize
    rng = np.random.default_rng(seed)

    def fs(y):
        n = np.linalg.norm(y)
        return float(f(y / n)) if n > 0 else 0.0

    best, arg = np.inf, None
    for _ in range(starts):
        y0 = rng.normal(size=len(xs))
        r = minimize(fs, y0, method="BFGS")
        if r.fun < best:
            best, arg = r.fun, r.x / np.linalg.norm(r.x)
    tol = 1e-9
    status = "yes" if best > tol else ("marginal" if best > -tol else "no")
    direction = {str(x): round(float(v), 4) for x, v in zip(xs, arg) if abs(v) > 1e-3}
    return {"available": True, "bfb": status, "min_V4_unit_sphere": float(best), "direction": direction}


def unitarity(model, values=None):
    vals = _values(model, values)
    need = required_couplings(model)
    missing = [c for c in need if c not in vals]
    if missing:
        return {"available": False, "reason": f"missing values for: {', '.join(missing)}"}
    try:
        V, xs, _ = quartic_potential(model, vals)
    except NotSupported as e:
        return {"available": False, "reason": str(e)}
    n = len(xs)
    if n == 0:
        return {"available": False, "reason": "no scalars"}
    lam = np.zeros((n, n, n, n))
    idx = {x: i for i, x in enumerate(xs)}
    poly = sp.Poly(V, *xs)
    from itertools import permutations
    from math import factorial
    for monom, coeff in poly.terms():
        if sum(monom) != 4:
            continue
        legs = [i for i, k in enumerate(monom) for _ in range(k)]
        val = float(coeff) * np.prod([factorial(k) for k in monom])
        for p in set(permutations(legs)):
            lam[p] = val
    pairs = [(a, b) for a in range(n) for b in range(a, n)]
    M = np.zeros((len(pairs), len(pairs)))
    for i, (a, b) in enumerate(pairs):
        na = 1 / np.sqrt(2) if a == b else 1.0
        for j, (c, d) in enumerate(pairs):
            nc = 1 / np.sqrt(2) if c == d else 1.0
            M[i, j] = na * nc * lam[a, b, c, d]
    eig = np.linalg.eigvalsh(M)
    mx = float(np.max(np.abs(eig)))
    return {"available": True, "max_abs_eigenvalue": mx, "bound": float(8 * np.pi), "ok": bool(mx < 8 * np.pi),
            "ratio": float(mx / (8 * np.pi))}
