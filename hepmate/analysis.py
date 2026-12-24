"""Further pre-SARAH analyses.

* residual symmetries after symmetry breaking, "dark" symmetries (trivial on the SM),
  stable sectors and dark-matter candidates;
* lepton and baryon number: conservation, terms that break them, lepton parity,
  Weinberg operator and baryon-number-violating dimension-6 operators;
* tree-level rho parameter;
* discrete gauge anomalies (Ibanez-Ross) and Peccei-Quinn anomaly coefficients.

Phase symmetries are those of the *declared* Lagrangian (accidental ones included), acting
with one phase per field (flavour-universal).
"""
from fractions import Fraction
from itertools import combinations_with_replacement, product
from math import gcd

import sympy as sp

from .groups import irrep_weights, dim_of, dynkin_index

SM_QN = {  # role -> (SU(3) label, SU(2) dim, Y, spin)
    "Q": ("3", 2, Fraction(1, 6), Fraction(1, 2)),
    "uc": ("-3", 1, Fraction(-2, 3), Fraction(1, 2)),
    "dc": ("-3", 1, Fraction(1, 3), Fraction(1, 2)),
    "L": ("1", 2, Fraction(-1, 2), Fraction(1, 2)),
    "ec": ("1", 1, Fraction(1), Fraction(1, 2)),
    "H": ("1", 2, Fraction(1, 2), Fraction(0)),
}
B_SM = {"Q": Fraction(1, 3), "uc": Fraction(-1, 3), "dc": Fraction(-1, 3), "L": 0, "ec": 0, "H": 0}
L_SM = {"Q": 0, "uc": 0, "dc": 0, "L": 1, "ec": -1, "H": 0}


# ----------------------------------------------------------------------------
# SM fields
# ----------------------------------------------------------------------------
def _qn(model, f):
    from .ewsb import _color, _su2_dim
    y = model.electric.get("Y_of")
    return (_color(model, f), _su2_dim(model, f), f.charges.get(y, Fraction(0)) if y else Fraction(0), f.spin)


def sm_fields(model):
    """{role: field name} for the SM fields, identified by their quantum numbers under SU(3)_c x SU(2)_L x U(1)_Y
    alone: charges under extra U(1)s and global or discrete symmetries do not stop a field from being an SM one
    (gauged B-L, 16 Dec 2026: the SM fermions carry B-L and only H was recognised). Fermions need 3 generations.
    When several fields have the quantum numbers of a role, those neutral under the extra U(1)s and the symmetries
    are preferred; if none is and more than one is left, the role stays unassigned (mark the SM field with
    ``sm: true``). ``sm: true/false`` in the YAML overrides the guess. The Higgs is the first Y=1/2 doublet with a VEV
    (or the first one, if none has a VEV), the neutral ones first.
    """
    if not model.electric.get("Y_of"):
        return {}
    y = model.electric["Y_of"]

    def neutral(f):
        return not any(f.charges[u] != 0 for u in model.u1 if u != y) and not any(v != 0 for v in f.glob.values())

    out = {}
    for role, qn in SM_QN.items():
        cands = [f for f in model.fields.values() if f.sm is not False and _qn(model, f) == qn
                 and (not f.is_fermion or f.gen == 3 or f.sm is True)]
        marked = [f for f in cands if f.sm is True]
        if marked:
            cands = marked
        elif role == "H":
            cands.sort(key=lambda f: not neutral(f))
        else:
            free = [f for f in cands if neutral(f)]
            cands = free or (cands if len(cands) == 1 else [])
        if role == "H":
            cands.sort(key=lambda f: "vev" not in f.sarah)
        if cands:
            out[role] = cands[0].name
    return out


# ----------------------------------------------------------------------------
# Smith normal form with transformation matrices
# ----------------------------------------------------------------------------
def snf(A):
    """Integer matrix A (m x n) -> (U, D, V) with U A V = D diagonal, U and V unimodular."""
    m = len(A)
    n = len(A[0]) if m else 0
    D = [list(map(int, r)) for r in A]
    U = [[int(i == j) for j in range(m)] for i in range(m)]
    V = [[int(i == j) for j in range(n)] for i in range(n)]

    def swap_rows(M, i, j):
        M[i], M[j] = M[j], M[i]

    def swap_cols(M, i, j):
        for r in M:
            r[i], r[j] = r[j], r[i]

    def add_row(M, src, dst, k):          # row_dst += k * row_src
        M[dst] = [a + k * b for a, b in zip(M[dst], M[src])]

    def add_col(M, src, dst, k):          # col_dst += k * col_src
        for r in M:
            r[dst] += k * r[src]

    t = 0
    while t < min(m, n):
        nz = [(abs(D[i][j]), i, j) for i in range(t, m) for j in range(t, n) if D[i][j] != 0]
        if not nz:
            break
        _, i, j = min(nz)
        swap_rows(D, t, i); swap_rows(U, t, i)
        swap_cols(D, t, j); swap_cols(V, t, j)
        while True:
            changed = False
            for i in range(t + 1, m):
                if D[i][t]:
                    q = D[i][t] // D[t][t]
                    add_row(D, t, i, -q); add_row(U, t, i, -q)
                    if D[i][t]:
                        changed = True
            for j in range(t + 1, n):
                if D[t][j]:
                    q = D[t][j] // D[t][t]
                    add_col(D, t, j, -q); add_col(V, t, j, -q)
                    if D[t][j]:
                        changed = True
            if changed:
                cand = [(abs(D[i][t]), i, t) for i in range(t, m) if D[i][t]] + \
                       [(abs(D[t][j]), t, j) for j in range(t, n) if D[t][j]]
                _, i, j = min(cand)
                swap_rows(D, t, i); swap_rows(U, t, i)
                swap_cols(D, t, j); swap_cols(V, t, j)
                continue
            bad = [(i, j) for i in range(t + 1, m) for j in range(t + 1, n) if D[i][j] % D[t][t]]
            if bad:
                add_row(D, bad[0][0], t, 1); add_row(U, bad[0][0], t, 1)
                continue
            break
        if D[t][t] < 0:
            D[t] = [-x for x in D[t]]
            U[t] = [-x for x in U[t]]
        t += 1
    return U, D, V


def phase_group(rows, n):
    """Group {theta in (R/Z)^n : rows . theta = 0 mod 1} as generators.

    Returns (u1, zn): u1 = list of integer charge vectors (free U(1) factors);
    zn = list of (N, charge vector mod N) for the discrete factors Z_N (N > 1).
    """
    if not rows:
        return [[int(i == j) for j in range(n)] for i in range(n)], []
    U, D, V = snf(rows)
    r = sum(1 for i in range(min(len(D), n)) if D[i][i] != 0)
    u1 = [[V[f][i] for f in range(n)] for i in range(r, n)]
    zn = []
    for i in range(r):
        d = D[i][i]
        if d > 1:
            zn.append((d, [V[f][i] % d for f in range(n)]))
    return u1, zn


def _term_rows(model, names, terms=None):
    idx = {nm: i for i, nm in enumerate(names)}
    rows = []
    for t in (terms if terms is not None else model.declared):
        r = [0] * len(names)
        for nm, cj in t["fields"]:
            r[idx[nm]] += -1 if cj else 1
        rows.append(r)
    return rows


def _unit(names, nm):
    return [int(x == nm) for x in names]


def _neutral_by_numbers(model, f):
    """Whether a component of ``f`` is electrically neutral and a singlet of the other SU(N) factors, from its
    quantum numbers alone (Q = T3 + Y over the SU(2) multiplet): for fields without ``sarah: {components: ...}``."""
    from fractions import Fraction
    t3 = model.electric.get("T3_of")
    Y = Fraction(f.charges.get(model.electric.get("Y_of"), 0))
    n = 1
    for (g, _N), part in zip(model.su, f.partitions):
        if g == t3:
            n = part[0] - part[1] + 1
        elif len(set(part)) > 1:
            return False
    return any(Fraction(-(n - 1), 2) + k + Y == 0 for k in range(n))


def residual_symmetries(model):
    """Phase symmetries of the declared Lagrangian left unbroken by the VEVs, and the
    'dark' subgroup acting trivially on the SM fields, with stable sectors."""
    from .ewsb import field_comps
    names = list(model.fields)
    vev = [f.name for f in model.fields.values() if "vev" in f.sarah]
    sm = sm_fields(model)
    rows = _term_rows(model, names) + [_unit(names, v) for v in vev]
    u1, zn = phase_group(rows, len(names))
    drows = rows + [_unit(names, s) for s in sm.values()]
    du1, dzn = phase_group(drows, len(names))

    def comps(nm):
        f = model.fields[nm]
        if not model.electric.get("Y_of"):
            return []
        try:
            return field_comps(model, f)
        except Exception:
            return []

    split = {}                                 # neutral complex component -> its real parts after EWSB
    try:
        from .ewsb import build_plan
        for c, v, im, re_ in build_plan(model).vevs:
            if v == "0":
                split[c] = f"{c} → {re_}, {im}" if im else f"{c} → {re_}"
    except Exception:
        pass

    sectors = []
    for kind, gens in (("U1", [(None, v) for v in du1]), ("Z", dzn)):
        for N, q in gens:
            charged = [nm for nm, x in zip(names, q) if x != 0]
            if not charged:
                continue
            cand, other = [], []
            for nm in charged:
                cs = comps(nm)
                if not cs and model.electric.get("Y_of"):
                    # no components (no sarah: {components: ...}): from the quantum numbers, so that a field with a
                    # neutral component is not reported as "no neutral candidate" (15 Dec 2026, a fourth generation
                    # of leptons with a lepton-number U(1))
                    f = model.fields[nm]
                    neutral = _neutral_by_numbers(model, f)
                    (cand if neutral else other).append((f"{nm} (its neutral component)" if neutral else nm, nm,
                                                         f.is_fermion))
                for c in cs:
                    neutral = c.Q == 0 and c.color in ("1",)
                    label = split.get(c.name, c.name)
                    (cand if neutral else other).append((label, nm, model.fields[nm].is_fermion))
            sectors.append({"group": f"U(1)" if kind == "U1" else f"Z_{N}",
                            "charges": {nm: x for nm, x in zip(names, q) if x != 0},
                            "candidates": cand, "charged_states": other,
                            "warning": (None if cand or not model.electric.get("Y_of") else
                                        "no neutral candidate: the lightest state of the sector would be a "
                                        "stable charged or coloured relic")})
    return {"fields": names, "u1": u1, "zn": zn, "dark_u1": du1, "dark_zn": dzn,
            "sectors": sectors, "sm": sm, "vev_fields": vev}


def dark_matter_candidates(model):
    """Neutral, colourless states made stable by a symmetry (the 'Dark symmetry' row of the checks): a list of
    labels, empty when no new state is stable by symmetry; None when it cannot be decided (no electric charge
    defined, or the analysis failed), which callers must not read as "no candidate"."""
    if not model.electric.get("Y_of"):
        return None
    try:
        r = residual_symmetries(model)
    except Exception:
        return None
    return [c for sct in r["sectors"] for c, _, _ in sct["candidates"]]


# ----------------------------------------------------------------------------
# Lepton and baryon number
# ----------------------------------------------------------------------------
def zero_vev(model, f):
    """Whether the VEV declared for the field ``f`` is set to 0 in ``parameters:`` (a doublet in the Higgs basis)."""
    vev = f.sarah.get("vev")
    v = (getattr(model, "parameters", None) or {}).get(vev.get("name", "v")) if isinstance(vev, dict) else None
    try:
        return v is not None and float(v) == 0
    except (TypeError, ValueError):
        return False


def _broken_by_vevs(model, terms, solvable):
    """Fields whose VEVs break a number that the Lagrangian conserves; [] if some assignment leaves all of them
    neutral. ``solvable`` is asked again with the charge of each field with a VEV set to zero."""
    vevs = [n for n, f in model.fields.items() if "vev" in f.sarah and not zero_vev(model, f)]
    neutral = [{"fields": [(n, False)]} for n in vevs]
    if solvable(terms + neutral) is not None:
        return []
    alone = [n for n, t in zip(vevs, neutral) if solvable(terms + [t]) is None]
    return alone or [n for n, t in zip(vevs, neutral) if solvable(terms + [u for u in neutral if u is not t]) is not None]


def _number_analysis(model, sm_charges, label):
    sm = sm_fields(model)
    role_of = {v: k for k, v in sm.items()}
    if not sm or "L" not in sm:
        return {"available": False}
    names = list(model.fields)
    new = [nm for nm in names if nm not in role_of]
    xs = sp.symbols(f"x0:{max(len(new), 1)}")
    sym = {nm: xs[i] for i, nm in enumerate(new)}

    def charge(nm):
        return sp.Rational(sm_charges[role_of[nm]]) if nm in role_of else sym[nm]

    def eqs(terms):
        out = []
        for t in terms:
            e = sum(((-1 if cj else 1) * charge(nm) for nm, cj in t["fields"]), sp.Integer(0))
            if e != 0:
                out.append(e)
        return out

    def solvable(terms):
        E = eqs(terms)
        if not E:
            return {}
        sol = sp.linsolve(E, *[sym[nm] for nm in new]) if new else (sp.FiniteSet(()) if all(e == 0 for e in E)
                                                                     else sp.EmptySet)
        if sol == sp.EmptySet or not sol:
            return None
        s = next(iter(sol))
        free = set().union(*[x.free_symbols for x in s]) if new else set()
        vals = {nm: v.subs({f: 0 for f in free}) for nm, v in zip(new, s)}
        return {"assignment": vals, "free": bool(free)}

    terms = model.declared
    res = solvable(terms)
    out = {"available": True, "label": label}
    if res is not None:
        out.update(conserved=True, assignment={k: str(v) for k, v in (res.get("assignment") or {}).items()},
                   unique=not res.get("free", False))
        out["broken_by_vev"] = _broken_by_vevs(model, terms, solvable)
        return out
    culprits = [t["coupling"] for t in terms if solvable([u for u in terms if u is not t]) is not None]
    # culprits: each one, if removed, restores a conserved number. If there are several, the
    # number is broken only by their simultaneous presence (e.g. y_N, M_N, lambda5 in the scotogenic)
    out.update(conserved=False, culprits=culprits, joint=len(culprits) > 1)
    # parity (-1)^X: is X conserved modulo 2? (charges scaled to integers)
    scale = 3 if label == "B" else 1
    if len(new) <= 14:
        A = []
        for t in terms:
            row = {nm: 0 for nm in new}
            const = 0
            for nm, cj in t["fields"]:
                s_ = -1 if cj else 1
                if nm in role_of:
                    const += s_ * Fraction(sm_charges[role_of[nm]]) * scale
                else:
                    row[nm] += s_
            A.append((row, const))
        ok = False
        for vals in product((0, 1), repeat=len(new)):
            v = dict(zip(new, vals))
            if all((sum(r[nm] * v[nm] for nm in new) + c) % 2 == 0 for r, c in A):
                ok = True
                break
        out["parity_conserved"] = ok
    return out


def lepton_baryon(model):
    return {"L": _number_analysis(model, L_SM, "L"), "B": _number_analysis(model, B_SM, "B")}


def higher_dim_operators(model):
    """Weinberg operator and baryon-number-violating dimension-6 operators (SM fields only)."""
    from .checks import term_info, canon, fmt
    sm = sm_fields(model)
    if not all(r in sm for r in ("Q", "uc", "dc", "L", "ec", "H")):
        return {"available": False}
    Lf, Hf = sm["L"], sm["H"]
    w = term_info(model, [(Lf, False), (Lf, False), (Hf, False), (Hf, False)])
    ferm = [(sm[r], cj) for r in ("Q", "uc", "dc", "L", "ec") for cj in (False, True)]
    bnum = {sm[r]: B_SM[r] for r in B_SM}
    lnum = {sm[r]: L_SM[r] for r in L_SM}
    seen, bviol = set(), []
    for combo in combinations_with_replacement(ferm, 4):
        key, distinct = canon(model, list(combo))
        if key in seen:
            continue
        seen.add(key)
        dB = sum((-1 if cj else 1) * bnum[nm] for nm, cj in combo)
        if dB == 0:
            continue
        info = term_info(model, list(combo))
        if info["allowed"]:
            dL = sum((-1 if cj else 1) * lnum[nm] for nm, cj in combo)
            bviol.append({"content": fmt(list(key)), "dB": str(dB), "dL": str(dL), "hc": distinct})
    return {"available": True, "weinberg": w["allowed"], "weinberg_broken_by": w["broken_abelian"],
            "b_violating_dim6": bviol}


# ----------------------------------------------------------------------------
# rho parameter (tree level)
# ----------------------------------------------------------------------------
def rho_parameter(model):
    from .ewsb import _su2_dim
    from .sarah_gen_util import comp_entries, components
    y = model.electric.get("Y_of")
    if not y:
        return {"available": False}
    num, den = sp.Integer(0), sp.Integer(0)
    vevs = []
    for f in model.fields.values():
        v = f.sarah.get("vev")
        if not v:
            continue
        d = _su2_dim(model, f)
        if d == 0:                              # bidoublet-like: VEV along the SU(2)_L singlet
            continue
        T = sp.Rational(d - 1, 2)
        names = [e[5:-1] if e.startswith("conj[") else e for e in comp_entries(components(model, f))]
        k = names.index(v["neutral"]) if v["neutral"] in names else d - 1
        T3 = T - k
        vs = sp.Symbol(v.get("name", "v"), positive=True)
        vevs.append(str(vs))
        num += (T * (T + 1) - T3 ** 2) * vs ** 2
        den += 2 * T3 ** 2 * vs ** 2
    if den == 0:
        return {"available": True, "rho": None,
                "note": "no declared VEVs (sarah.vev) breaking SU(2)_L" if not vevs
                else "no VEV breaks SU(2)_L"}
    rho = sp.simplify(num / den)
    return {"available": True, "rho": str(rho), "exact_one": sp.simplify(rho - 1) == 0, "vevs": vevs}


# ----------------------------------------------------------------------------
# Discrete gauge anomalies and Peccei-Quinn coefficients
# ----------------------------------------------------------------------------
def _dims(f):
    return [dim_of(irrep_weights(p)) for p in f.partitions]


def discrete_anomalies(model):
    """Ibanez-Ross conditions for the discrete symmetries declared with 'gauged: true'.

    Z_N-G-G: sum_f q_f 2T(R_f) = 0 mod N.   Z_N-grav-grav: sum_f q_f dim = 0 mod N (N odd),
    mod N/2 (N even). Cubic and mixed U(1) conditions depend on heavy fractionally charged
    states and are not imposed.
    """
    out = []
    fer = [f for f in model.fields.values() if f.is_fermion]
    for g, kind, n in model.globals:
        if kind != "Z" or not model.global_opts.get(g, {}).get("gauged"):
            continue
        for i, (gname, N) in enumerate(model.su):
            A = Fraction(0)
            for f in fer:
                d = _dims(f)
                other = 1
                for j, x in enumerate(d):
                    if j != i:
                        other *= x
                A += f.gen * f.glob[g] * 2 * dynkin_index(irrep_weights(f.partitions[i]), N) * other
            out.append({"name": f"{g}-{gname}^2", "value": A, "mod": n,
                        "ok": A.denominator == 1 and int(A) % n == 0})
        G = sum(f.gen * f.glob[g] * _prod(_dims(f)) for f in fer)
        m = n if n % 2 else n // 2
        out.append({"name": f"{g}-grav^2", "value": Fraction(G), "mod": m, "ok": G % m == 0})
    return out


def _prod(xs):
    r = 1
    for x in xs:
        r *= x
    return r


def pq_coefficients(model):
    """N, E, E/N and the domain-wall number for the global U(1)s declared with 'pq: true'."""
    from .ewsb import field_comps
    out = []
    names = [n for n, _ in model.su]
    color = next((i for i, (_, N) in enumerate(model.su) if N == 3), None)
    for g, kind, n in model.globals:
        if kind != "U1" or not model.global_opts.get(g, {}).get("pq"):
            continue
        Nc, E = Fraction(0), Fraction(0)
        for f in model.fields.values():
            if not f.is_fermion or f.glob[g] == 0:
                continue
            d = _dims(f)
            if color is not None:
                other = _prod([x for j, x in enumerate(d) if j != color])
                Nc += f.gen * f.glob[g] * dynkin_index(irrep_weights(f.partitions[color]), 3) * other
            if model.electric.get("Y_of"):
                from .ewsb import _su2_dim, _t3_list
                dc = d[color] if color is not None else 1
                y = f.charges[model.electric["Y_of"]]
                for t3 in _t3_list(_su2_dim(model, f)):
                    E += f.gen * f.glob[g] * (t3 + y) ** 2 * dc
        qs = [abs(f.glob[g]) for f in model.fields.values() if "vev" in f.sarah and f.glob[g] != 0]
        gq = 0
        for q in qs:
            gq = gcd(gq, int(q))
        ndw = (abs(2 * Nc) / gq) if gq else None
        out.append({"symmetry": g, "N": Nc, "E": E, "E_over_N": (E / Nc) if Nc else None,
                    "N_DW": ndw, "note": None if gq else "no field with a VEV carries PQ charge: N_DW undefined"})
    return out
