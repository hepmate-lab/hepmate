"""Deterministic checks: anomalies, invariance, operators and symmetries."""
from collections import Counter
from fractions import Fraction
from itertools import combinations_with_replacement
from math import lcm

from sympy import Matrix, ZZ
from sympy.matrices.normalforms import smith_normal_form

from .groups import (irrep_weights, dim_of, conj_weights, mul, tensor_power,
                     sym_power, singlet_mult, dynkin_index, cubic_index)
from .spec import field_char


# --------------------------------------------------------------------------
# Anomalies (left-handed Weyl fermions)
# --------------------------------------------------------------------------
def anomalies(model):
    fer = [f for f in model.fields.values() if f.is_fermion]
    dims = {f.name: [dim_of(irrep_weights(p)) for p in f.partitions] for f in fer}

    def other(f, skip):
        out = 1
        for j, d in enumerate(dims[f.name]):
            if j not in skip:
                out *= d
        return out

    def dim_tot(f):
        return other(f, ())

    res = []

    def add(name, value, witten=False):
        ok = (value % 2 == 0) if witten else (value == 0)
        res.append({"name": name, "value": value, "ok": ok})

    for i, (gname, n) in enumerate(model.su):
        if n >= 3:
            v = sum(f.gen * cubic_index(irrep_weights(f.partitions[i]), n) * other(f, (i,))
                    for f in fer)
            add(f"{gname}^3", v)
        for u in model.u1:
            v = sum(f.gen * dynkin_index(irrep_weights(f.partitions[i]), n)
                    * other(f, (i,)) * f.charges[u] for f in fer)
            add(f"{gname}^2·{u}", v)
        if n == 2:
            v = 0
            for f in fer:
                d = dims[f.name][i]
                v += f.gen * Fraction(d * (d * d - 1), 6) * other(f, (i,))
            add(f"Witten({gname})", v, witten=True)
    for a in range(len(model.u1)):
        for b in range(a, len(model.u1)):
            for c in range(b, len(model.u1)):
                ua, ub, uc = model.u1[a], model.u1[b], model.u1[c]
                v = sum(f.gen * dim_tot(f) * f.charges[ua] * f.charges[ub] * f.charges[uc]
                        for f in fer)
                add(f"{ua}·{ub}·{uc}", v)
    for u in model.u1:
        v = sum(f.gen * dim_tot(f) * f.charges[u] for f in fer)
        add(f"grav^2·{u}", v)
    return res


# --------------------------------------------------------------------------
# Invariance of terms
# --------------------------------------------------------------------------
def _sgn(conj):
    return -1 if conj else 1


def term_info(model, content):
    """Analyse a term given as a list of (field, conj) pairs."""
    cnt = Counter(content)
    dim = sum(model.fields[n].dim * c for (n, _), c in cnt.items())
    nu = sum(c for (n, cj), c in cnt.items() if model.fields[n].is_fermion and not cj)
    nd = sum(c for (n, cj), c in cnt.items() if model.fields[n].is_fermion and cj)
    lorentz_ok = (nu % 2 == 0) and (nd % 2 == 0)

    broken = []
    for u in model.u1:
        q = sum(_sgn(cj) * model.fields[n].charges[u] for n, cj in content)
        if q != 0:
            broken.append(f"{u} (carga total {q})")
    for gname, kind, nn in model.globals:
        q = sum(_sgn(cj) * model.fields[n].glob[gname] for n, cj in content)
        if (kind == "Z" and q % nn != 0) or (kind == "U1" and q != 0):
            broken.append(f"{gname} (carga total {q})")

    flags = []
    ch = None
    for (n, cj), k in cnt.items():
        f = model.fields[n]
        base = field_char(model, f, cj)
        if k == 1 or f.gen >= k:
            part = tensor_power(base, k)       # distinct flavours available
        elif (not f.is_fermion and f.gen == 1) or (f.is_fermion and k == 2 and f.gen == 1):
            part = sym_power(base, k)          # identical fields, single flavour
        else:
            part = tensor_power(base, k)
            flags.append(f"{n}: power {k} approximated (treated as a tensor product)")
        ch = part if ch is None else mul(ch, part)
    mult = singlet_mult(ch, model.ns)

    failing = []
    if mult == 0:
        for i, (gname, nn) in enumerate(model.su):
            chi = None
            for (n, cj), k in cnt.items():
                w = irrep_weights(model.fields[n].partitions[i])
                if cj:
                    w = conj_weights(w)
                w = tensor_power(w, k)
                chi = w if chi is None else mul(chi, w)
            if singlet_mult(chi, [nn]) == 0:
                failing.append(gname)
    return {"dim": dim, "lorentz_ok": lorentz_ok, "broken_abelian": broken,
            "gauge_mult": mult, "gauge_failing": failing, "flags": flags,
            "allowed": lorentz_ok and not broken and mult > 0}


def canon(model, content):
    """Canonical key (modulo h.c.) and whether the conjugate term is distinct."""
    c = tuple(sorted(content))
    cc = tuple(sorted((n, (not j) if not model.fields[n].real else j)
                      for n, j in content))
    return min(c, cc), c != cc


def fmt(content):
    return " ".join(n + ("*" if j else "") for n, j in content)


# --------------------------------------------------------------------------
# Enumeration of allowed operators
# --------------------------------------------------------------------------
def enumerate_allowed(model, max_dim=4):
    items = []
    for n, f in model.fields.items():
        items.append((n, False))
        if not f.real:
            items.append((n, True))
    seen, out = set(), []
    for size in range(1, int(max_dim) + 1):
        for content in combinations_with_replacement(items, size):
            dim = sum(model.fields[n].dim for n, _ in content)
            if dim > max_dim:
                continue
            key, distinct = canon(model, content)
            if key in seen:
                continue
            info = term_info(model, list(content))
            seen.add(key)
            if info["allowed"]:
                out.append({"content": list(key), "hc": distinct,
                            "mult": info["gauge_mult"], "dim": info["dim"],
                            "flags": info["flags"]})
    out.sort(key=lambda o: (o["dim"], fmt(o["content"])))
    return out


# --------------------------------------------------------------------------
# Declared Lagrangian: invariance and completeness
# --------------------------------------------------------------------------
def check_declared(model, allowed):
    terms, by_key = [], Counter()
    for t in model.declared:
        info = term_info(model, t["fields"])
        key, _ = canon(model, t["fields"])
        by_key[key] += 1
        reasons = []
        if not info["lorentz_ok"]:
            reasons.append("not Lorentz invariant (odd number of spinors)")
        reasons += [f"viola {b}" for b in info["broken_abelian"]]
        if info["gauge_mult"] == 0:
            reasons.append("no singlet under " + ", ".join(info["gauge_failing"] or ["the gauge group"]))
        terms.append({"coupling": t["coupling"], "raw": t["raw"], "dim": info["dim"],
                      "ok": info["allowed"], "reasons": reasons, "flags": info["flags"],
                      "mult": info["gauge_mult"], "renorm": info["dim"] <= 4})
    allowed_by_key = {tuple(o["content"]): o for o in allowed}
    missing = [o for k, o in allowed_by_key.items() if k not in by_key]
    under, over = [], []
    for key, n in by_key.items():
        o = allowed_by_key.get(key)
        if o is None:
            continue
        if n < o["mult"]:
            under.append((key, n, o["mult"]))
        elif n > o["mult"]:
            over.append((key, n, o["mult"]))
    return {"terms": terms, "missing": missing, "undercount": under, "overcount": over,
            "contractions": contraction_problems(model)}


def contraction_problems(model):
    """Explicit SU(2) contractions of the YAML: index use, invariance, non-vanishing and
    independence (see contractions.py). Returns a list of messages."""
    items, out = [], []
    if not any(t.get("contraction") for t in model.declared):
        return out
    from . import contractions as ct
    for t in model.declared:
        if not t.get("contraction"):
            continue
        fields = [(n, (str(r).strip().endswith(("*", "†")) if model.fields[n].real else cj))
                  for (n, cj), r in zip(t["fields"], t["raw"])]
        try:
            links = ct.parse(t["contraction"])
            ct.validate(model, fields, links)
        except ValueError as e:
            out.append(f"{t['coupling']}: {e}")
            continue
        items.append((t["coupling"], fields, links))
    return out + ct.check_terms(model, items) + ct.check_multiplets(model)


# --------------------------------------------------------------------------
# Accidental symmetries: per-field phases compatible with the allowed terms
# --------------------------------------------------------------------------
def symmetries(model, allowed):
    names = list(model.fields)
    idx = {n: i for i, n in enumerate(names)}
    rows = []
    for o in allowed:
        r = [0] * len(names)
        for n, cj in o["content"]:
            r[idx[n]] += -1 if cj else 1
        rows.append(r)
    nf = len(names)
    if not rows:
        return {"fields": names, "free": nf, "torsion": [], "rank": 0, "basis": []}
    m = Matrix(rows)
    snf = smith_normal_form(m, domain=ZZ)
    diag = [abs(int(snf[i, i])) for i in range(min(snf.shape)) if snf[i, i] != 0]
    basis = []
    for v in m.nullspace():
        den = lcm(*[int(x.q) for x in v])
        vec = [int(x * den) for x in v]
        basis.append(vec)
    raw = sorted(d for d in diag if d > 1)
    torsion = _torsion_mod_centres(model, rows) if raw else raw
    return {"fields": names, "rank": len(diag), "free": nf - len(diag),
            "torsion": torsion, "torsion_with_centres": raw, "basis": basis,
            "n_gauge_u1": len(model.u1)}


def _torsion_mod_centres(model, rows):
    """Discrete factors of the phase group after removing the centres of the SU(N) factors.

    A Z_N acting as exp(2 pi i k/N) on fields of N-ality k is a gauge transformation, not a
    global symmetry (e.g. the centre of an SU(2) under which only some fields are doublets).
    Characters of the quotient: M = {x in Z^n : sum_f x_f k_f = 0 mod N for every SU(N)},
    so the discrete part is the torsion of M / L, with L the lattice of allowed operators.
    """
    from .analysis import snf
    n = len(model.fields)
    fl = list(model.fields.values())
    K, mods = [], []
    for i, (g, N) in enumerate(model.su):
        k = [sum(f.partitions[i]) % N for f in fl]
        if any(k):
            K.append(k)
            mods.append(N)
    if not K:
        return sorted(d for d in _snf_diag(rows) if d > 1)
    A = [K[j] + [mods[j] if jj == j else 0 for jj in range(len(K))] for j in range(len(K))]
    U, D, V = snf(A)
    r = sum(1 for i in range(min(len(D), len(A[0]))) if D[i][i] != 0)
    gens = [[V[f][c] for f in range(n)] for c in range(r, len(A[0]))]
    U2, D2, V2 = snf(gens)
    Vinv = Matrix(V2).inv()
    DV = Matrix(D2) * Vinv
    B = Matrix([list(DV.row(i)) for i in range(DV.rows) if any(DV.row(i))][:n])
    R = Matrix(rows) * B.inv()
    return sorted(d for d in _snf_diag([[int(x) for x in R.row(i)] for i in range(R.rows)]) if d > 1)


def _snf_diag(rows):
    m = Matrix(rows)
    snf_ = smith_normal_form(m, domain=ZZ)
    return [abs(int(snf_[i, i])) for i in range(min(snf_.shape)) if snf_[i, i] != 0]


def run_all(model, max_dim=4):
    allowed = enumerate_allowed(model, max_dim)
    return {"model": model.name, "max_dim": max_dim,
            "anomalies": anomalies(model),
            "allowed": allowed,
            "declared": check_declared(model, allowed),
            "symmetries": symmetries(model, allowed)}
