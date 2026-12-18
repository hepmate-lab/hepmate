"""One-loop running of the gauge couplings.

d g_i / d ln(mu) = b_i g_i^3 / (16 pi^2), i.e. alpha_i^{-1}(mu) = alpha_i^{-1}(mu0) - b_i/(2 pi) ln(mu/mu0).

SU(N):  b = -11/3 N + 2/3 sum_Weyl T(R) + 1/3 sum_complex-scalars T(R) + 1/6 sum_real-scalars T(R)
U(1)s:  b_ab = 2/3 sum_Weyl q_a q_b + 1/3 sum_complex q_a q_b   (off-diagonal b_ab != 0: kinetic
        mixing is generated at one loop)
(each sum with the multiplicity of the other gauge factors and the number of generations).

Running: SM content up to the threshold (default M_Z: everything light), full content above.
Initial values at M_Z (MSbar): alpha_em^-1 = 127.951, sin^2(theta_W) = 0.23122, alpha_s = 0.1180.
Couplings of extra gauge groups need a value (YAML 'values:' or --set).
"""
import math
from fractions import Fraction

from .groups import irrep_weights, dim_of, dynkin_index

MZ = 91.1876
ALPHA_EM_INV, SW2, ALPHA_S = 127.951, 0.23122, 0.1180


def _dims(f):
    return [dim_of(irrep_weights(p)) for p in f.partitions]


def beta_coefficients(model, only=None):
    """{'su': {name: b}, 'u1': {(a, b): b_ab}} for the fields in ``only`` (default: all)."""
    fields = [f for f in model.fields.values() if only is None or f.name in only]
    su = {}
    for i, (g, N) in enumerate(model.su):
        b = Fraction(-11, 3) * N
        for f in fields:
            d = _dims(f)
            other = 1
            for j, x in enumerate(d):
                if j != i:
                    other *= x
            T = dynkin_index(irrep_weights(f.partitions[i]), N)
            w = Fraction(2, 3) if f.is_fermion else (Fraction(1, 6) if f.real else Fraction(1, 3))
            b += w * f.gen * T * other
        su[g] = b
    u1 = {}
    for a in model.u1:
        for c in model.u1:
            if (c, a) in u1:
                continue
            b = Fraction(0)
            for f in fields:
                tot = 1
                for x in _dims(f):
                    tot *= x
                w = Fraction(2, 3) if f.is_fermion else (Fraction(1, 6) if f.real else Fraction(1, 3))
                b += w * f.gen * tot * f.charges[a] * f.charges[c]
            u1[(a, c)] = b
    return {"su": su, "u1": u1}


def _alpha_inv_mz(model, values):
    """alpha^-1(M_Z) per gauge group name (hypercharge in its own, non-GUT normalisation)."""
    y, w = model.electric.get("Y_of"), model.electric.get("T3_of")
    if isinstance(w, (list, tuple)):            # SU(2)_L is a diagonal subgroup: no factor is SU(2)_L
        w = None
    out = {}
    for g, N in model.su:
        if g == w:
            out[g] = ALPHA_EM_INV * SW2
        elif N == 3 and not any(n == 3 for gg, n in model.su if gg != g):
            out[g] = 1 / ALPHA_S
    if y:
        out[y] = ALPHA_EM_INV * (1 - SW2)
    from .sarah_gen import gauge_list
    coup = {x["name"]: x["coupling"] for x in gauge_list(model)}
    for g in [g for g, _ in model.su] + list(model.u1):
        if g not in out and coup.get(g) in (values or {}):
            gv = float(values[coup[g]])
            out[g] = 4 * math.pi / gv ** 2
    return out


def running(model, values=None, threshold=MZ):
    from .analysis import sm_fields
    vals = {}
    vals.update((model.sarah.get("spheno", {}) or {}).get("defaults", {}) or {})
    vals.update(getattr(model, "values", {}) or {})
    vals.update(values or {})
    full = beta_coefficients(model)
    smf = set(sm_fields(model).values())
    low = beta_coefficients(model, only=smf) if smf else full
    b_full = dict(full["su"]); b_low = dict(low["su"])
    for u in model.u1:
        b_full[u] = full["u1"][(u, u)]
        b_low[u] = low["u1"][(u, u)]
    a0 = _alpha_inv_mz(model, vals)
    y = model.electric.get("Y_of")
    gut = {}                                  # GUT normalisation of the hypercharge (5/3)
    lt = math.log(max(threshold, MZ) / MZ)

    def alpha_inv(g, mu):
        t = math.log(mu / MZ)
        bl = b_low.get(g, b_full[g]) if g in a0 and threshold > MZ else b_full[g]
        if t <= lt:
            return a0[g] - float(bl) / (2 * math.pi) * t
        return a0[g] - float(bl) / (2 * math.pi) * lt - float(b_full[g]) / (2 * math.pi) * (t - lt)

    poles = {}
    for g in a0:
        bf = float(b_full[g])
        a_th = alpha_inv(g, max(threshold, MZ))
        if bf > 0 and a_th > 0:
            poles[g] = max(threshold, MZ) * math.exp(2 * math.pi * a_th / bf)
    unif = None
    w = model.electric.get("T3_of")
    if isinstance(w, (list, tuple)):
        w = None
    c3 = next((g for g, N in model.su if N == 3), None)
    if y and w and c3 and all(g in a0 for g in (y, w, c3)):
        def a1(mu):
            return 0.6 * alpha_inv(y, mu)
        fns = {"1": a1, "2": lambda mu: alpha_inv(w, mu), "3": lambda mu: alpha_inv(c3, mu)}
        cross = {}
        for i, j in (("1", "2"), ("2", "3"), ("1", "3")):
            lo, hi = math.log(MZ), math.log(1e19)
            d = lambda L: fns[i](math.exp(L)) - fns[j](math.exp(L))
            if d(lo) * d(hi) > 0:
                cross[i + j] = None
                continue
            for _ in range(200):
                mid = 0.5 * (lo + hi)
                if d(lo) * d(mid) <= 0:
                    hi = mid
                else:
                    lo = mid
            cross[i + j] = math.exp(0.5 * (lo + hi))
        scales = [v for v in cross.values() if v]
        unif = {"crossings": cross,
                "spread_decades": (math.log10(max(scales)) - math.log10(min(scales))) if len(scales) == 3 else None,
                "b1_gut": float(b_full[y]) * 0.6, "b2": float(b_full[w]), "b3": float(b_full[c3])}
    kin = {f"{a}-{c}": v for (a, c), v in full["u1"].items() if a != c and v != 0}
    return {"b": {k: str(v) for k, v in b_full.items()}, "b_sm": {k: str(v) for k, v in b_low.items()},
            "b_y_gut": str(Fraction(3, 5) * full["u1"][(y, y)]) if y else None,
            "kinetic_mixing": {k: str(v) for k, v in kin.items()},
            "landau_poles": poles, "unification": unif, "threshold": threshold,
            "no_initial_value": [g for g in list(b_full) if g not in a0]}
