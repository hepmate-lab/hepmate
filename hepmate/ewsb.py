"""General electroweak-symmetry-breaking plan for the SARAH generator.

Rule: after symmetry breaking, all states with the same conserved quantum numbers mix.
Conserved quantum numbers used here:

* electric charge Q = T3 + Y and the SU(3)_c representation;
* the declared global symmetries, or what the VEVs leave of them: a Z_N, or a global U(1), broken by VEVs of
  charges q_i keeps Z_g with g = gcd(N, q_i) (gcd(q_i) for a U(1); g = 1 means completely broken). A global
  U(1)_L broken by VEVs of lepton number 2 and 4 keeps lepton parity Z_2, so states of different lepton number
  mix (found in the beta test of 7 Dec 2026: the declared charges kept the scalars and the neutral fermions of
  a Majoron model apart);
* gauge U(1)s that no VEV breaks;
* for complex scalars only: the continuous phase symmetries of the *declared* Lagrangian
  (accidental ones included) that no VEV breaks. A neutral, colorless complex scalar with
  no such charge is split into CP-even and CP-odd real fields (CP conservation assumed).

Opposite charges are the same quantum numbers for the conjugate field: under a residual Z_8, a
scalar of charge 6 mixes with the conjugate of one of charge 2.

Fermions: neutral fields in a real color representation with only self-conjugate charges (0, or N/2 of a
Z_N) mix as Majorana states; the others form Dirac pairs (Weyl fields of charges q with those of charges -q). The
names of the SM blocks (Fd, Fu, Fe, Fv, hh, Ah, ...) follow SARAH's SM; new blocks take their names
from the field's ``sarah`` options or get defaults.

Not covered (an error or a comment is produced): CP violation in the scalar sector,
VEVs of real fields, extra non-abelian gauge groups that break, residual discrete
subgroups of broken U(1)s (they are not used to separate blocks).
"""
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

from sympy import Matrix

from .groups import irrep_weights, dim_of
from .sarah_gen_util import nplet_info, fname, components, comp_entries, sarah_rep, frac, is_matrix, matrix_entries, bare

SM_DIRAC = {  # SM component in the block -> (Dirac spinor, left state, right state, left matrix, right matrix)
    "dL": ("Fd", "DL", "DR", "Vd", "Ud"),
    "uL": ("Fu", "UL", "UR", "Vu", "Uu"),
    "eL": ("Fe", "EL", "ER", "Ve", "Ue"),
    "vL": ("Fv", "VL", "VR", "Vv", "Uv"),        # Dirac neutrinos
}
SM_PDG = {"Fd": [1, 3, 5], "Fu": [2, 4, 6], "Fe": [11, 13, 15], "Fv": [12, 14, 16]}
SM_PDG_IX = {"Fd": -110890200, "Fu": 110100400, "Fe": -110000600, "Fv": -110000000}
LH_MIX = {"ZH": "SCALARMIX", "ZA": "PSEUDOSCALARMIX", "ZP": "CHARGEMIX", "UV": "UVMIX"}


@dataclass
class Comp:
    field: str            # YAML field name
    entry: str            # as written in SARAH (e.g. 'conj[dR]', 'd5', 'H0')
    name: str             # bare name ('dR', 'd5', 'H0')
    Q: Fraction
    color: str            # SARAH representation of SU(3) ('1', '3', '-3', '8', ...)
    parities: tuple       # charges under what the VEVs leave of the declared global symmetries (residual_globals)
    u1: tuple             # charges under unbroken gauge U(1)s
    acc: tuple = ()       # charges under unbroken accidental phase symmetries (scalars)
    gen: int = 1


@dataclass
class Block:
    kind: str             # 'real-even', 'real-odd', 'complex', 'majorana', 'dirac', 'massless'
    states: list          # entries (strings) entering the mixing
    left: list = field(default_factory=list)
    right: list = field(default_factory=list)
    mass: str = ""        # mass eigenstate (left one for Dirac)
    mass_r: str = ""
    matrix: str = ""
    matrix_r: str = ""
    dirac: str = ""       # Dirac/Majorana spinor name (fermions)
    n: int = 0            # number of mass eigenstates
    Q: Fraction = Fraction(0)
    fields: list = field(default_factory=list)
    sm: bool = False      # block of SARAH's SM (names fixed)


@dataclass
class Plan:
    vevs: list            # (component, vev, im, re) ; vev may be '0'
    scalar_blocks: list
    fermion_blocks: list
    neutral_gauge: list   # gauge eigenstates of the neutral vector bosons
    neutral_mass: list    # mass eigenstates (VP, VZ, VZp, ...)
    broken_extra_u1: list # extra gauge U(1) names broken by VEVs
    goldstones: dict      # vector boson -> Goldstone (e.g. 'Ah[{1}]')
    notes: list
    charged_gauge: list = field(default_factory=list)   # e.g. ['VWB[1]', 'VWB[2]']
    charged_mass: list = field(default_factory=list)    # e.g. ['VWp', 'conj[VWp]']


# ----------------------------------------------------------------------------
def _gauge_by_name(model):
    from .sarah_gen import gauge_list
    return {g["name"]: g for g in gauge_list(model)}


def vev_fields(model):
    return [f for f in model.fields.values() if "vev" in f.sarah]


def broken_extra_u1(model):
    y = model.electric.get("Y_of")
    vf = vev_fields(model)
    return [u for u in model.u1 if u != y and any(f.charges[u] != 0 for f in vf)]


def residual_globals(model):
    """[(name, kind, n)] of the declared global symmetries after the VEVs.

    kind 'U1' (n = 0): an unbroken global U(1); kind 'Z' (n >= 1): the unbroken Z_n subgroup of a Z_N or of a
    global U(1) broken by VEVs (n = 1: nothing is left). Charges are integers (spec.py).
    """
    vf = vev_fields(model)
    out = []
    for g, k, n in model.globals:
        qs = [int(f.glob[g]) for f in vf if f.glob[g] != 0]
        if k == "Z":
            out.append((g, "Z", math.gcd(n, *qs) if qs else n))
        elif qs:
            out.append((g, "Z", math.gcd(*qs)))
        else:
            out.append((g, k, n))
    return out


def _parities(model, f):
    return tuple((f.glob[g] % n) if k == "Z" else f.glob[g] for g, k, n in residual_globals(model))


def unbroken_gauge_u1(model):
    y = model.electric.get("Y_of")
    vf = vev_fields(model)
    return [u for u in model.u1 if u != y and all(f.charges[u] == 0 for f in vf)]


def accidental_unbroken(model):
    """Basis of the continuous phase symmetries of the declared Lagrangian left unbroken by the VEVs.

    Returns a list of dicts {field: charge}. Hypercharge is broken by the Higgs VEV; the
    electric charge is accounted for separately through Q.
    """
    names = list(model.fields)
    idx = {n: i for i, n in enumerate(names)}
    rows = []
    for t in model.declared:
        r = [0] * len(names)
        for n, cj in t["fields"]:
            r[idx[n]] += -1 if cj else 1
        rows.append(r)
    for f in vev_fields(model):                    # VEVs must be invariant
        r = [0] * len(names)
        r[idx[f.name]] = 1
        rows.append(r)
    if not rows:
        return [{n: Fraction(1) if n == m else Fraction(0) for n in names} for m in names]
    basis = Matrix(rows).nullspace()
    return [{n: Fraction(str(v[idx[n]])) for n in names} for v in basis]


def _t3_list(d):
    return [Fraction(d - 1, 2) - k for k in range(d)]


def su2l_factors(model):
    """SU(2) factors whose diagonal subgroup is SU(2)_L (one for the SM, two for SU(2)xSU(2)->SU(2)_L)."""
    su2 = model.electric.get("T3_of")
    if isinstance(su2, (list, tuple)):
        return list(su2)
    if not su2:                                  # fall back to the unique SU(2) factor, if any
        two = [g for g, n in model.su if n == 2]
        su2 = two[0] if len(two) == 1 else None
    return [su2] if su2 else []


def _su2_dim(model, f):
    """Dimension of the SU(2)_L multiplet of f; 0 if f is reducible under SU(2)_L
    (non-trivial under more than one of the SU(2) factors, e.g. a bidoublet)."""
    dims = []
    for g in su2l_factors(model):
        lab = f.reps.get(g, "1")
        dims.append(int(lab) if str(lab).isdigit() else 1)
    big = [d for d in dims if d > 1]
    if len(big) > 1:
        return 0
    return big[0] if big else 1


def su2l_charges(model, f):
    """Electric charges of all the components of f (T3 summed over the SU(2)_L factors), or None."""
    y = model.electric.get("Y_of")
    if not y:
        return None
    t3s = [Fraction(0)]
    for g in su2l_factors(model):
        lab = f.reps.get(g, "1")
        d = int(lab) if str(lab).isdigit() else 1
        t3s = [a + b for a in t3s for b in _t3_list(d)]
    return [t + f.charges.get(y, Fraction(0)) for t in t3s]


def _color(model, f):
    names = [n for n, _ in model.su]
    for g, n in model.su:
        if n == 3:
            return sarah_rep(f.partitions[names.index(g)], 3)
    return "1"


def _conj_color(c):
    if c.startswith("-"):
        return c[1:]
    if c in ("1", "8", "27") or c.startswith("{"):
        return c
    return "-" + c


def _real_color(c):
    return not c.startswith("-") and c in ("1", "8", "27")


def field_comps(model, f, acc_basis=None):
    if not model.electric.get("Y_of"):
        raise ValueError("Define 'electric: {T3_of: ..., Y_of: ...}' to build the symmetry breaking")
    y = f.charges[model.electric["Y_of"]]
    d = _su2_dim(model, f)
    if d == 0:
        return _bidoublet_comps(model, f, y, acc_basis)
    entries = comp_entries(components(model, f))
    if len(entries) != d:
        raise ValueError(f"{f.name}: {len(entries)} components given but the SU(2) multiplet has {d}")
    par = _parities(model, f)
    u1 = tuple(f.charges[u] for u in unbroken_gauge_u1(model))
    acc = tuple(b[f.name] for b in acc_basis) if acc_basis else ()
    out = []
    for e, t3 in zip(entries, _t3_list(d)):
        bare = e[5:-1] if e.startswith("conj[") else e
        out.append(Comp(f.name, e, bare, t3 + y, _color(model, f), par, u1, acc, f.gen))
    return out


def _bidoublet_comps(model, f, y, acc_basis=None):
    """Independent components of a bidoublet written as a 2x2 matrix in SARAH.

    Rows: the first of the two SU(2) factors in SARAH's gauge order; columns: the second.
    A factor given as '-2' in sarah.rep (antidoublet) contributes -T3. Entries such as
    -conj[x] or conj[x] refer to the same field x (self-dual bidoublets).
    """
    from .sarah_gen import gauge_list
    comp = components(model, f)
    if not is_matrix(comp):
        raise ValueError(f"{f.name}: a bidoublet needs its components as a 2x2 matrix in sarah.components")
    order = [g["name"] for g in gauge_list(model)]
    facs = sorted([g for g in su2l_factors(model) if str(f.reps.get(g, "1")) == "2"], key=order.index)
    over = f.sarah.get("rep", {}) or {}
    sign = [(-1 if str(over.get(g, "2")).startswith("-") else 1) for g in facs]
    t = _t3_list(2)
    par = _parities(model, f)
    u1 = tuple(f.charges[u] for u in unbroken_gauge_u1(model))
    acc = tuple(b[f.name] for b in acc_basis) if acc_basis else ()
    out, seen = [], set()
    for i, row in enumerate(matrix_entries(comp)):
        for j, e in enumerate(row):
            name, cj, _ = bare(e)
            if name in seen:
                continue
            seen.add(name)
            Q = sign[0] * t[i] + sign[1] * t[j] + y
            out.append(Comp(f.name, name, name, -Q if cj else Q, _color(model, f), par, u1, acc, f.gen))
    return out


def _neg(t, model=None):
    return tuple(-x for x in t)


def _neg_par(par, model):
    return tuple((-p) % n if k == "Z" else -p for p, (_, k, n) in zip(par, residual_globals(model)))


def _neutral_fermion_blocks(model, comps, notes):
    """Blocks of the fermions with Q = 0 and a real color representation.

    Returns (majorana, dirac): two lists, of [components] and of (left, right). Self-conjugate conserved charges
    allow a Majorana mass; otherwise the mass terms join the fields of charges q with those of charges -q, a Dirac
    pair (25 Dec 2026: the neutral states of a vector-like doublet with a dark U(1) were two blocks, without the
    mass term M Xc X). With different numbers of states on the two sides (lepton number conserved and three
    nu_L, three N^c and three S) some states stay massless and SARAH has no such Dirac block: all of them go to one
    Majorana block, which gives the same masses, each massive Dirac state as two degenerate Majorana ones."""
    groups = {}
    for c in comps:
        key = (c.color, c.parities, c.u1)
        neg = (_conj_color(c.color), _neg_par(c.parities, model), _neg(c.u1))
        if key not in groups and neg != key and neg in groups:
            groups[neg][1].append(c)
        else:
            groups.setdefault(key, ([], []))[0].append(c)
    majorana, dirac = [], []
    for left, right in groups.values():
        nl, nr = sum(c.gen for c in left), sum(c.gen for c in right)
        if not right:
            majorana.append(left)
        elif nl == nr:
            swap = any(c.name == "vL" for c in right)          # Fv -> {VL, conj[VR]}, whatever the order of the fields
            dirac.append((right, left) if swap else (left, right))
        else:
            majorana.append([c for c in comps if c in left or c in right])
            notes.append(f"{', '.join(c.entry for c in majorana[-1])}: {nl} + {nr} neutral states of opposite charges, "
                         f"written as one Majorana block ({abs(nl - nr)} massless, the others in degenerate pairs)")
    return majorana, dirac


# ----------------------------------------------------------------------------
def build_plan(model):
    from .split import for_sarah
    model = for_sarah(model)
    notes = []
    acc = accidental_unbroken(model)
    vev_of = {f.sarah["vev"]["neutral"]: f for f in vev_fields(model)}
    gauge = _gauge_by_name(model)

    # ---------------- scalars
    vevs, real_states, complex_states = [], [], []
    higgs_re = higgs_im = higgs_charged = None
    for f in model.fields.values():
        if f.is_fermion:
            continue
        for c in field_comps(model, f, acc):
            if c.name in vev_of:
                v = f.sarah["vev"]
                vevs.append((c.name, v.get("name", "v"), v["im"], v["re"]))
                real_states.append(("even", v["re"], c))
                real_states.append(("odd", v["im"], c))
                if f.name == _sm_higgs(model):
                    higgs_re, higgs_im = v["re"], v["im"]
                continue
            if f.real and _su2_dim(model, f) == 1:
                real_states.append(("even", c.name, c))
                continue
            if f.real and nplet_info(model, f):
                # real SU(2) multiplet: the conj[...] entries repeat the positive components;
                # the neutral component is a real field (a CP-even state, no CP-odd partner)
                if c.entry.startswith("conj["):
                    continue
                if c.Q == 0:
                    re_ = (f.sarah.get("inert", {}) or {}).get("re", fname(f) + "R")
                    vevs.append((c.name, "0", None, re_))
                    real_states.append(("even", re_, c))
                    continue
            # a charge N/2 of a Z_N (every charge of a Z_2) allows phi^2, which splits the two real parts
            conserved = any(x != 0 for x in c.acc) or any(x != 0 for x in c.u1) or \
                _neg_par(c.parities, model) != c.parities
            if c.Q == 0 and _real_color(c.color) and not conserved:
                ine = f.sarah.get("inert", {})
                re_ = ine.get("re", c.name + "R") if ine.get("neutral", c.name) == c.name else c.name + "R"
                im_ = ine.get("im", c.name + "I") if ine.get("neutral", c.name) == c.name else c.name + "I"
                vevs.append((c.name, "0", im_, re_))
                real_states.append(("even", re_, c))
                real_states.append(("odd", im_, c))
            else:
                complex_states.append(c)
                if f.name == _sm_higgs(model) and c.Q == 1:
                    higgs_charged = c.name

    scalar_blocks = []
    groups = {}
    for cp, nm, c in real_states:
        groups.setdefault((cp, c.color, c.parities), []).append((nm, c))
    for (cp, color, par), items in groups.items():
        b = Block(kind="real-" + cp, states=[nm for nm, _ in items], n=len(items),
                  fields=[c.field for _, c in items])
        if cp == "even" and higgs_re in b.states:
            b.mass, b.matrix, b.sm = ("hh", "ZH", True) if b.n > 1 else (higgs_re, "", True)
        elif cp == "odd" and higgs_im in b.states:
            b.mass, b.matrix, b.sm = ("Ah", "ZA", True) if b.n > 1 else (higgs_im, "", True)
        elif b.n == 1:
            b.mass = b.states[0]
        else:
            nm = _block_names(model, b.fields, "S" + ("R" if cp == "even" else "I"))
            b.mass, b.matrix = nm["mass"], nm["mixing"]
        scalar_blocks.append(b)
    vevs = _sm_parts_not_named_as_mass_states(model, vevs, scalar_blocks, higgs_re, higgs_im)
    cgroups = {}
    for c in complex_states:
        # orientation: positive Q (or, if neutral, positive first non-zero charge)
        key_charges = (c.Q,) + c.u1 + c.acc
        flip = next((x for x in key_charges if x != 0), 0) < 0
        entry = f"conj[{c.entry}]" if flip and not c.entry.startswith("conj[") else (
            c.entry[5:-1] if flip else c.entry)
        Q = -c.Q if flip else c.Q
        color = _conj_color(c.color) if flip else c.color
        par = _neg_par(c.parities, model) if flip else c.parities
        u1 = _neg(c.u1) if flip else c.u1
        ac = _neg(c.acc) if flip else c.acc
        key = (Q, color, par, u1, ac)
        neg = (-Q, _conj_color(color), _neg_par(par, model), _neg(u1), _neg(ac))
        if key not in cgroups and neg in cgroups:   # neutral states with opposite Z_N charges (25 Dec 2026)
            key, entry = neg, entry[5:-1] if entry.startswith("conj[") else f"conj[{entry}]"
        cgroups.setdefault(key, []).append((entry, c))
    for (Q, color, par, u1, ac), items in cgroups.items():
        b = Block(kind="complex", states=[e for e, _ in items], n=len(items), Q=Q,
                  fields=[c.field for _, c in items])
        if higgs_charged and higgs_charged in [c.name for _, c in items]:
            b.mass, b.matrix, b.sm = ("Hpm", "ZP", True) if b.n > 1 else (higgs_charged, "", True)
            if b.n > 1:                          # as SARAH's Hpm: the Q = -1 states
                b.states = [e[5:-1] if e.startswith("conj[") else f"conj[{e}]" for e in b.states]
                b.Q = -b.Q
        elif b.n == 1:
            b.mass = items[0][1].name
        else:
            nm = _block_names(model, b.fields, "SC")
            b.mass, b.matrix = nm["mass"], nm["mixing"]
        scalar_blocks.append(b)

    # ---------------- fermions
    fermion_blocks = []
    neutral, left, right = [], {}, {}
    for f in model.fields.values():
        if not f.is_fermion:
            continue
        for c in field_comps(model, f, acc):
            if c.Q == 0 and _real_color(c.color):
                neutral.append(c)
                continue
            # Dirac orientation: complex color -> the '3'-like side is "left";
            # real color (singlet, octet) -> the negatively charged side is "left"
            is_left = (not c.color.startswith("-")) if not _real_color(c.color) else c.Q < 0
            # states with different accidental (unbroken) charges cannot mix
            if is_left:
                left.setdefault((c.Q, c.color, c.parities, c.u1, c.acc), []).append(c)
            else:
                key = (-c.Q, _conj_color(c.color), _neg_par(c.parities, model), _neg(c.u1), _neg(c.acc))
                right.setdefault(key, []).append(c)
    maj, neutral_dirac = _neutral_fermion_blocks(model, neutral, notes)
    pairs = [(key[0], left.get(key, []), right.get(key, []))
             for key in list(left) + [k for k in right if k not in left]]
    for Q, L, R in pairs + [(Fraction(0), L, R) for L, R in neutral_dirac]:
        nl, nr = sum(c.gen for c in L), sum(c.gen for c in R)
        if nl != nr:
            raise ValueError(f"Dirac block with charge {Q} has {nl} left and {nr} right Weyl "
                             f"states ({[c.entry for c in L]} vs {[c.entry for c in R]}): a massless "
                             "chiral state would remain; check the field content")
        b = Block(kind="dirac", states=[], left=[c.entry for c in L], right=[c.entry for c in R],
                  n=nl, Q=Q, fields=[c.field for c in L + R])
        sm = next((SM_DIRAC[c.name] for c in L if c.name in SM_DIRAC), None)
        if sm:
            b.dirac, b.mass, b.mass_r, b.matrix, b.matrix_r = sm
            b.sm = True
        else:
            nm = _block_names(model, b.fields, "F")
            b.dirac, b.mass, b.mass_r = nm["dirac"], nm["mass"], nm["mass_r"]
            b.matrix, b.matrix_r = nm["mixing"], nm["mixing_r"]
        fermion_blocks.append(b)
    for cs in maj:
        b = Block(kind="majorana", states=[c.entry for c in cs], n=sum(c.gen for c in cs),
                  fields=[c.field for c in cs])
        names = [c.name for c in cs]
        if "vL" in names:
            b.sm, b.dirac = True, "Fv"
            if names == ["vL"] and neutrino_kind(model) != "majorana":
                b.kind, b.mass = "massless", "vL"
            else:
                b.mass, b.matrix = "VL", model.sarah.get("neutrino_mixing",
                                                         "Vv" if names == ["vL"] else "UV")
        else:
            nm = _block_names(model, b.fields, "X")
            b.dirac, b.mass, b.matrix = nm["dirac"], nm["mass"], nm["mixing"]
        fermion_blocks.append(b)

    # ---------------- gauge sector and Goldstones
    extra = broken_extra_u1(model)
    y = model.electric["Y_of"]
    from .sarah_gen import gauge_list
    order = [g["name"] for g in gauge_list(model)]
    su2 = sorted(su2l_factors(model), key=order.index)
    if len(su2) > 1:                         # SU(2)_1 x SU(2)_2 x ... -> SU(2)_L (diagonal)
        neutral_gauge = [f"V{gauge[w]['boson']}[3]" for w in su2] + [f"V{gauge[y]['boson']}"] + \
            [f"V{gauge[u]['boson']}" for u in extra]
        charged_gauge = [f"V{gauge[w]['boson']}[{k}]" for w in su2 for k in (1, 2)]
    else:
        neutral_gauge = [f"V{gauge[y]['boson']}", f"V{gauge[su2[0]]['boson']}[3]"] + \
            [f"V{gauge[u]['boson']}" for u in extra]
        charged_gauge = [f"V{gauge[su2[0]]['boson']}[1]", f"V{gauge[su2[0]]['boson']}[2]"]
    n_heavy = len(neutral_gauge) - 2
    neutral_mass = ["VP", "VZ"] + ["VZ" + "p" * (i + 1) for i in range(n_heavy)]
    charged_w = ["VW" + "p" * (i + 1) for i in range(len(su2))]
    charged_mass = [x for w in charged_w for x in (w, f"conj[{w}]")]
    for u in unbroken_gauge_u1(model):
        notes.append(f"Gauge group {u} is not broken: its boson is left out of the neutral mixing")
    for g, n in model.su:
        if g not in su2 and n != 3 and any(dim_of(irrep_weights(f.partitions[[x for x, _ in model.su].index(g)])) > 1
                                           for f in vev_fields(model)):
            raise NotImplementedError(f"Breaking of the extra non-abelian group {g} is not supported yet")
    goldstones = {}
    ah = next((b for b in scalar_blocks if b.mass == "Ah" and b.n > 1), None)
    if ah is not None:                       # several CP-odd states: Goldstones by index
        for i, v in enumerate(neutral_mass[1:], 1):
            goldstones[v] = f"Ah[{{{i}}}]"
    hpm = next((b for b in scalar_blocks if b.mass == "Hpm"), None)
    if hpm is not None:
        for i, w in enumerate(charged_w, 1):
            goldstones[w] = f"Hpm[{{{i}}}]"
    _apply_unmixed(model, fermion_blocks)
    _unique_names(scalar_blocks + fermion_blocks)
    _disambiguate_matrices(scalar_blocks + fermion_blocks)
    return Plan(vevs, scalar_blocks, fermion_blocks, neutral_gauge, neutral_mass, extra, goldstones, notes,
                charged_gauge, charged_mass)


def _sm_parts_not_named_as_mass_states(model, vevs, blocks, higgs_re, higgs_im):
    """The CP-even and CP-odd parts of the SM-like doublet are usually called hh and Ah, as in SARAH's SM, where they
    are also its mass states. Where they mix with other states (a triplet or a singlet with a VEV), hh and Ah are the
    names of the mixed mass states, and a part with the same name confuses SARAH: it took the gauge part Ah as the
    Goldstone of the Z ({VZ, Ah} instead of Ah[{1}]) and hung in getGenSPhenoStart while writing SPheno (12 Dec 2026,
    type-II seesaw and B-L). Such a part is renamed for SARAH (phiH, sigmaH, as in SARAH's own models); nothing in
    the YAML refers to it. The other way round, a part that does not mix is its own mass state and must be called hh
    or Ah, the names of SARAH's SM: an agent that called them phiH and sigmaH in a model where they do not mix got
    "MissingParticle {sigmaH, phiH}" from SARAH and no SPheno (17 Dec 2026, a vector-like lepton). Such a part is
    renamed hh or Ah."""
    ren = {}
    used = {x for c, v, im, r in vevs for x in (c, im, r) if x} | {s for b in blocks for s in b.states}
    used |= set(re.findall(r"[A-Za-z]\w*", " ".join(str(f.sarah.get("components", "")) for f in model.fields.values())))
    for old, mass, base in ((higgs_re, "hh", "phiH"), (higgs_im, "Ah", "sigmaH")):
        if old is None:
            continue
        b = next((b for b in blocks if b.mass == mass and b.n > 1), None)
        if b is None:
            alone = next((b for b in blocks if b.n == 1 and b.states == [old]), None)
            if alone is None or old == mass or mass in used:
                continue
            ren[old] = mass
            alone.states, alone.mass = [mass], mass
            used.add(mass)
            continue
        if old != mass:
            continue
        new, k = base, 2
        while new in used:
            new, k = f"{base}{k}", k + 1
        used.add(new)
        ren[old] = new
        b.states = [new if s == old else s for s in b.states]
    if not ren:
        return vevs
    return [(c, v, ren.get(im, im), ren.get(re_, re_)) for c, v, im, re_ in vevs]


def _unique_names(blocks):
    """Blocks of the same fields with different charges (e.g. the Q = 1, 2, 3 Dirac states of
    a triplet pair) would get the same names: append |Q| to them."""
    from collections import Counter
    cnt = Counter(b.mass for b in blocks if not b.sm and b.matrix)
    for b in blocks:
        if b.sm or not b.matrix or cnt[b.mass] < 2:
            continue
        q = str(abs(Fraction(b.Q))).replace("/", "o")
        if b.kind == "complex":
            b.mass = (b.mass[:-1] if b.mass.endswith("0") else b.mass) + q
            b.matrix += q
        else:
            b.mass += q
            b.matrix += q
            if b.kind == "dirac":
                b.dirac += q
                b.mass_r += q
                b.matrix_r += q


def neutrino_kind(model):
    """'majorana' or 'massless': how SARAH writes left-handed neutrinos that mix with no other state. ``sarah:
    {neutrino: ...}`` decides; without it, Majorana when the Lagrangian or a VEV breaks lepton number: written as
    massless (Fv -> {vL, 0}), SPheno computes no loop mass for them and says nothing."""
    kind = model.sarah.get("neutrino")
    if kind:
        return kind
    from .analysis import lepton_baryon
    lb = lepton_baryon(model)["L"]
    return "massless" if lb.get("conserved", True) and not lb.get("broken_by_vev") else "majorana"


def _apply_unmixed(model, fermion_blocks):
    """One-state fermion blocks without a mixing matrix (the Weyl fields are the mass states).

    ``sarah: {unmixed: true | "dirac" | "majorana" | false}`` on the field decides. Default (not set):
    a field whose multiplet gives SEVERAL non-SM blocks, all with one state (the Sigma+- and Sigma0 of a
    single fermion triplet), is written without matrices, as in a hand-made model with one generation
    of a triplet, and so is the lone state of a vector-like pair of one generation (the doubly charged one of a
    doublet with Y = -3/2, whose other component mixes with the charged leptons): with a 1x1 matrix the SPheno code
    of SARAH does not compile ("Rank mismatch in argument 'mfx'", 23 Dec 2026). So is a lone Majorana state, such as one
    singlet N that mixes with nothing (the same error for 'mxn', 25 Dec 2026). A lone Dirac state of one single
    field (m533's doubly charged state of a real 5-plet) keeps its 1x1 matrix."""
    one = [b for b in fermion_blocks if not b.sm and b.kind in ("dirac", "majorana") and b.n == 1]
    for b in one:
        f = b.fields[0]
        opt = model.fields[f].sarah.get("unmixed", None)
        if opt is None:
            same = [x for x in fermion_blocks if not x.sm and x.fields and x.fields[0] == f]
            pair = b.kind == "dirac" and len(set(b.fields)) == 2
            ok = pair or b.kind == "majorana" or (len(same) >= 2 and all(x.n == 1 for x in same))
        else:
            ok = opt is True or (isinstance(opt, str) and opt.lower() == b.kind)
        if not ok:
            continue
        if b.kind == "dirac":
            if b.Q == 0 and b.left[0].startswith("conj[") and not b.right[0].startswith("conj["):
                b.left, b.right = b.right, b.left      # F -> {x0L, x0R}, whatever the order of the fields
            b.mass, b.mass_r, b.matrix, b.matrix_r = b.left[0], b.right[0], "", ""
        else:
            b.mass, b.matrix = b.states[0], ""


def _disambiguate_matrices(blocks):
    """Mixing matrices of different blocks must have different names. A Dirac block and a Majorana
    block of the same field (e.g. the Q = -1 and Q = 0 states of a fermion triplet) would both get
    'Z<FIELD>': the charged (Dirac) one gets |Q| appended, as in _unique_names."""
    from collections import Counter
    def names(b):
        return [x for x in (b.matrix, b.matrix_r) if x]
    cnt = Counter(x for b in blocks if not b.sm for x in names(b))
    for b in blocks:
        if b.sm or not any(cnt[x] > 1 for x in names(b)) or b.kind != "dirac":
            continue
        q = str(abs(Fraction(b.Q))).replace("/", "o")
        for attr in ("mass", "mass_r", "dirac", "matrix", "matrix_r"):
            v = getattr(b, attr)
            if v and not v.endswith(q):
                setattr(b, attr, v + q)
    # Spinor names (the particles SARAH defines) must differ too, also for blocks without matrices
    # (a field-level 'dirac: Chi' would name the charged and the neutral block alike); the mass
    # states of such blocks are the Weyl fields, so only the spinor name changes.
    cnt = Counter(b.dirac for b in blocks if not b.sm and b.dirac)
    for b in blocks:
        if b.sm or not b.dirac or cnt[b.dirac] < 2 or b.kind != "dirac":
            continue
        q = str(abs(Fraction(b.Q))).replace("/", "o")
        if not b.dirac.endswith(q):
            b.dirac += q


def _sm_higgs(model):
    """The doublet with Y = 1/2 and a VEV (SARAH's SM names hh/Ah/Hp refer to it). With several, the one in the
    Yukawa term of the up quarks (tan(beta) = v_u/v_d, as in a type-I or type-II 2HDM), else the first one
    (11 Dec 2026: a type-I 2HDM with H1 declared first took TanBeta as v1/v2, and the top Yukawa as Y_t/cos(beta))."""
    y = model.electric.get("Y_of")
    cands = [f.name for f in vev_fields(model) if _su2_dim(model, f) == 2 and f.charges.get(y) == Fraction(1, 2)]
    if len(cands) > 1:
        up = {f.name for f in model.fields.values() if f.spin != 0 and f.charges.get(y) == Fraction(-2, 3)
              and any(str(r) in ("3b", "-3") for r in (f.reps or {}).values())}
        hits = []
        for t in model.declared:
            names = {n for n, _ in t["fields"]}
            if names & up and len(names & set(cands)) == 1:
                hits.append((t["coupling"], (names & set(cands)).pop()))
        if hits:
            # several doublets coupled to the up quarks (the Zee model, 12 Dec 2026): the one of the Yukawa matched
            # to the SM's (SARAH name Yu)
            from .sarah_gen_util import cname
            for c, h in hits:
                try:
                    if cname(model, c) == "Yu":
                        return h
                except Exception:
                    pass
            return hits[0][1]
    return cands[0] if cands else None


def _block_names(model, fields, prefix):
    """Names of a non-SM block from the 'sarah' options of its first field."""
    f = model.fields[fields[0]]
    s = f.sarah
    base = s.get("_split_base", fname(f))          # generations split for SARAH: original names
    return {"dirac": s.get("dirac", prefix + base),
            "mass": s.get("mass_state", base.upper() + ("L" if prefix == "F" else "0")),
            "mass_r": s.get("mass_state_right", base.upper() + "R"),
            "mixing": s.get("mixing", "Z" + base.upper()),
            "mixing_r": s.get("mixing_right", "U" + base.upper())}
