"""One-loop matching onto the SMEFT with Matchete, from the YAML model.

The YAML model is translated into a Matchete model file (``ParentModel["SM"]`` plus the new
fields, couplings and interactions); a wolframscript then runs ``Match`` at one loop up to
the requested EFT order, maps the result onto the Warsaw basis (``MapEffectiveCouplings``
with ``ShiftRenCouplings``), stores the non-vanishing matching conditions and evaluates them
numerically at the parameter point of the YAML (``eft:`` block).

Supported by the translation (more can be added):
  * new scalars: SU(2) singlets and doublets (complex or real), color singlets, triplets and antitriplets (a 3b
    field is declared with Bar@SU3c[fund], as in Matchete's S1S3LQs model), 1 or 3 generations; their mass is the
    coefficient of the bilinear term in the YAML;
  * new fermions: Majorana singlets (a Majorana mass term), and vector-like pairs E, Ec (a mass term between two
    new fields; one Dirac field, as in Matchete's E_VLL model), SU(2) singlets or doublets, color singlets,
    triplets or antitriplets; 1 or 3 generations, with a flavor-diagonal mass;
  * interactions: scalar terms and Yukawas of any two left-handed Weyl fermions (SM or new) with scalars
    (N L eta, f L L h and g ec ec k* of the Zee-Babu model, Q L S1, uc ec S1*, Ec L H*, ...; see _term);
    SU(2) contractions as in SARAH (pairwise, in the order of the fields) or from the term's ``contraction``;
    color as triplet times antitriplet. A bilinear of a heavy and an SM fermion (mass mixing, m_Ee ec E) is left
    out and must be 0 at the point (it can be rotated away).
The SM part (gauge, Yukawas, Higgs potential) is Matchete's own SM; YAML terms with SM
fields only are left out. A model with any other gauge group is refused (``extra_gauge_groups``): Matchete's parent
model has only the SM gauge group, and Matchete does not integrate out heavy vector bosons at one loop.

Validated with the scotogenic model (Matchete 0.6.1, EFT order 5): the Weinberg operator agrees
with the analytic one-loop formula (c = +1, deviation ~1e-16).
"""
import json
import re
import subprocess
import time
from fractions import Fraction
from pathlib import Path

import numpy as np

from ..sarah_gen_util import RESERVED, su2_dim
from ..i18n import t as tr
from ..system import lower_priority

MATCHETE_SM = {"Q": "q", "uc": "u", "dc": "d", "L": "l", "ec": "e", "H": "H"}
# names used by Matchete's SM and SMEFT model files (and Mathematica)
TAKEN = {"q", "u", "d", "l", "e", "H", "G", "W", "B", "gs", "gL", "gY", "Yu", "Yd", "Ye",
         "Flavor", "Nf", "SU3c", "SU2L", "U1Y", "hbar", "LF"} | RESERVED


def _sym(name):
    s = re.sub(r"[^A-Za-z0-9]", "", str(name))
    if not s or not s[0].isalpha():
        s = "x" + s
    return s + "h" if s in TAKEN else s


class Unsupported(ValueError):
    pass


def roles(model):
    from ..analysis import sm_fields
    return sm_fields(model)


def new_fields(model):
    sm = set(roles(model).values())
    return [f for f in model.fields.values() if f.name not in sm]


def _mass_terms(model):
    """{field: index of its bilinear mass term} for the new fields: the diagonal ones (a scalar, a Majorana fermion)
    and the Dirac mass of a vector-like pair, a bilinear of two different new fermions (E Ec), given to both."""
    new = {f.name for f in new_fields(model)}
    out = {}
    for i, t in enumerate(model.declared):
        names = [n for n, _ in t["fields"]]
        if len(names) != 2 or not all(n in new for n in names):
            continue
        if names[0] == names[1]:
            out.setdefault(names[0], i)
        elif all(model.fields[n].is_fermion for n in names) and not any(c for _, c in t["fields"]):
            for n in names:
                out.setdefault(n, i)
    return out


def _colour(model, f):
    """+1 for a color triplet, -1 for an antitriplet, 0 for a color singlet; None for anything else."""
    from ..groups import parse_rep
    cg = next((g for g, n in model.su if n == 3), None)
    if cg is None:
        return 0
    try:
        a = tuple(parse_rep(f.reps.get(cg, "1"), 3))
    except ValueError:
        return None
    return {(0, 0, 0): 0, (1, 0, 0): 1, (1, 1, 0): -1}.get(a)          # partitions of SU(3): 1, 3, 3b


def extra_gauge_groups(model):
    """Names of the gauge groups of the YAML other than SU(3)_c (the first SU(3)), SU(2)_L and U(1)_Y: the SU(N)
    groups first, then the U(1)s, each in YAML order. With ``T3_of`` a list (SU(2)_1 x SU(2)_2 -> SU(2)_L, broken to
    the diagonal subgroup, with heavy W') none of those SU(2)s is the SM one."""
    colour = next((g for g, n in model.su if n == 3), None)
    t3 = model.electric.get("T3_of")
    if isinstance(t3, (list, tuple)):
        t3 = t3[0] if len(t3) == 1 else None
    sm = {colour, t3, model.electric.get("Y_of")}
    return [g for g, _ in model.su if g not in sm] + [u for u in model.u1 if u not in sm]


def _prepare(model):
    """Classify the new fields; raise Unsupported for what the translation cannot do."""
    y_of = model.electric.get("Y_of")
    if not y_of or not model.electric.get("T3_of") or not roles(model).get("H"):
        raise Unsupported(tr("Matchete: a model with the SM gauge group and Higgs is needed"))
    extra = extra_gauge_groups(model)
    if extra:
        # Matchete's parent model has only the SM gauge group: a field charged under another group would be written
        # as a singlet of it (wrong multiplicity, no gauge interactions), and the heavy vectors of a broken group
        # cannot be integrated out at one loop by Matchete (0.6) at all.
        from ..limitations import doc_link
        raise Unsupported(tr("gauge groups beyond the SM ({0}): Matchete does not integrate out heavy vector bosons "
                             "at one loop, and the translation knows only the SM gauge group", ", ".join(extra))
                          + " [matchete.heavy_vectors] (" + doc_link("matchete.heavy_vectors") + ")")
    masses = _mass_terms(model)
    info, partner_of = {}, {}
    for f in new_fields(model):
        if f.name in partner_of:
            continue
        d = su2_dim(model, f)
        y = Fraction(f.charges.get(y_of, 0))
        if d not in (1, 2):
            raise Unsupported(tr("{0}: for now only SU(2) singlets and doublets in the translation to Matchete", f.name))
        col = _colour(model, f)
        if col is None:
            raise Unsupported(tr("{0}: only color singlets, triplets and antitriplets in the translation to "
                                 "Matchete", f.name))
        if f.gen not in (1, 3):
            raise Unsupported(tr("{0}: {1} generations (only 1 or 3)", f.name, f.gen))
        if f.name not in masses:
            raise Unsupported(tr("{0}: no mass term in the YAML (Matchete needs heavy fields)", f.name))
        partner = None
        if f.is_fermion:
            names_ = [n for n, _ in model.declared[masses[f.name]]["fields"]]
            if names_[0] != names_[1]:
                # a vector-like pair (f, partner): one Dirac field Psi whose left-handed part is the field that is
                # not an antitriplet (the first of the mass term for colorless ones), as Matchete's E_VLL and
                # S1S3LQs models do; the other one is the conjugate of its right-handed part
                partner = names_[1] if names_[0] == f.name else names_[0]
                pf = model.fields[partner]
                if pf.gen != f.gen:
                    raise Unsupported(tr("{0}, {1}: a vector-like pair needs the same number of generations",
                                         f.name, partner))
                if col == -1:
                    f, partner, pf = pf, f.name, f
                    d, y, col = su2_dim(model, f), Fraction(f.charges.get(y_of, 0)), _colour(model, f)
                partner_of[partner] = f.name
            elif not (y == 0 and d == 1 and col == 0):
                raise Unsupported(tr("{0}: new fermions only Majorana singlets or vector-like pairs (a mass term "
                                     "between two fields)", f.name))
        sym = _sym(f.name)
        info[f.name] = {"sym": sym, "mass": "M" + sym, "d": d, "y": y, "flav": f.gen == 3, "color": col,
                        "mass_term": masses[f.name], "fermion": f.is_fermion, "real": bool(f.real),
                        "partner": partner}
    if not info:
        raise Unsupported(tr("the model has no new fields to integrate out"))
    return info


def _heavy_of(info, name):
    """(main field, part) of a YAML field among the heavy ones: part 'L' (scalar, Majorana fermion, or the
    left-handed part of a vector-like pair) or 'Rc' (the partner); None if it is not heavy."""
    if name in info:
        return name, "L"
    for n, i in info.items():
        if i.get("partner") == name:
            return n, "Rc"
    return None


def _doublet_partner_sign(model, info, name):
    """+1 or -1 for the partner Xc of a vector-like pair of SU(2) doublets, None for any other field.

    The mass term is M eps_ab X_a Xc_b, and the Dirac field Psi of Matchete has a mass M Psibar Psi, so the conjugate
    of its right-handed part is Psi_R^dagger_a = eps_ab Xc_b, an antidoublet: Xc_b = s eps_ab Psi_R^dagger_a with s = +1
    when the mass term is written X Xc and -1 when it is written Xc X (eps_12 = +1)."""
    h = _heavy_of(info, name)
    if h is None or h[1] != "Rc" or info[h[0]]["d"] != 2:
        return None
    first = model.declared[info[h[0]]["mass_term"]]["fields"][0][0]
    return -1 if first == name else 1


def _mixing_terms(model, info):
    """Indices of the bilinears of a heavy fermion with an SM fermion (mass mixing, as m_Ee ec E): left out of the
    model file, as they can be rotated away; their value must be 0 (see ``point``)."""
    out = []
    for k, t in enumerate(model.declared):
        names = [n for n, _ in t["fields"]]
        if len(names) == 2 and all(model.fields[n].is_fermion for n in names) and \
                sum(_heavy_of(info, n) is not None for n in names) == 1:
            out.append(k)
    return out


# ----------------------------------------------------------------------------
# Model file
# ----------------------------------------------------------------------------
def _field_expr(model, info, name, conj, idx, flav, cidx=None):
    """Matchete expression of one field occurrence (Bar@ when conjugated); indices in Matchete's order: color,
    SU(2), flavor. The partner of a vector-like pair is written with the symbol of its Dirac field."""
    h = _heavy_of(info, name)
    if h:
        s = info[h[0]]["sym"]
    else:
        s = MATCHETE_SM[{v: k for k, v in roles(model).items()}[name]]
    args = ",".join(x for x in (cidx, idx, flav) if x)
    core = f"{s}[{args}]"
    return f"Bar@{core}" if conj else core


SM_PART = {"L": "L", "Q": "L", "ec": "Rc", "uc": "Rc", "dc": "Rc"}   # left-handed Weyl fermion of the SM: the
# left-handed part of Matchete's field (l, q) or the conjugate of its right-handed part (e, u, d)


def _part(model, info, name):
    """'L', 'Rc' or 'M' (a Majorana fermion, either) for a fermion of a term, and whether it is a new field."""
    h = _heavy_of(info, name)
    if h:
        return ("M" if info[h[0]]["partner"] is None else h[1]), True
    role = {v: r for r, v in roles(model).items()}.get(name)
    if role not in SM_PART:
        raise Unsupported(tr("{0}: a fermion that the translation to Matchete does not know", name))
    return SM_PART[role], False


def _colour_links(model, t, conj):
    """{position: color index name} pairing each triplet of the term with an antitriplet (after conjugation), in
    the order of the fields; Unsupported for any other color structure (three quarks with epsilon, octets)."""
    open_, links = [], {}
    for j, (n, _) in enumerate(t["fields"]):
        c = _colour(model, model.fields[n])
        if not c:
            if c is None:
                raise Unsupported(tr("{0}: only color singlets, triplets and antitriplets in the translation to "
                                     "Matchete", n))
            continue
        c = -c if conj[j] else c
        k = next((x for x, (_, cx) in enumerate(open_) if cx == -c), None)
        if k is None:
            open_.append((j, c))
        else:
            a, _ = open_.pop(k)
            links[a] = links[j] = f"c{a}"
    if open_:
        raise Unsupported(tr("{0}: color contracted only as triplet times antitriplet in the translation to "
                             "Matchete", t["coupling"]))
    return links


def _term(model, info, t, k):
    """Matchete expression of a YAML term (without coupling and factor), the coupling's flavor
    indices, all index symbols used, and whether the expression is that of the hermitian conjugate
    of the term (then the coupling and the factor enter conjugated). ``k`` makes the index names
    unique.

    Fermions. The YAML fermions are left-handed Weyl spinors; Matchete's SM fermions are chiral Dirac fields (l, q
    left-handed; e, u, d right-handed), its heavy fermions Dirac fields (a vector-like pair E, Ec: Psi with P_L Psi = E
    and P_R Psi = Ec^dagger) or self-conjugate ones (Majorana). Each Weyl fermion is the left-handed part of a field
    ('L': L, Q, E) or the conjugate of the right-handed part ('Rc': ec, uc, dc, Ec); a Majorana fermion is both. With
    Psi^c = C Psibar^T:
      * Rc_a L_b  = Bar[a] PL b              (ec L, Ec L, N L, ec E);
      * L_a L_b   = Bar[CConj[a]] PL b       (L L of the Zee-Babu model, Q L S1);
      * Rc_a Rc_b = (Bar[CConj[a]] PR b)^dagger   (ec ec k*, uc ec S1*).
    The projector is written only when a heavy fermion is in the product (Matchete's SM fermions are chiral). The
    charge-conjugate field is written only as Bar[CConj[x]] ** y, the form of the example Lagrangians of Matchete
    0.6, so a term with two Rc fermions is passed as its hermitian conjugate: PlusHc[T] = PlusHc[T^dagger], with the
    coupling conjugated (Bar), the factor conjugated and the scalars conjugated (k* -> k). The sum over both flavor
    indices is the one of the YAML term (sum over all a, b of c_ab O_ab): the coupling is given as its whole matrix
    (both halves, as hepmate.params writes it), so no factor 1/2 or 2 appears; only the part of c_ab with the
    symmetry of O_ab contributes.

    SU(2): the partner of a vector-like doublet is an antidoublet in Matchete's field (``_doublet_partner_sign``), so
    eps_ij L_i Xc_j is Bar[X[i]] l[i], with no epsilon, and Xc_i phi*_i has one.

    Color: a field in the 3b is declared with Bar@SU3c[fund], as in Matchete's S1S3LQs model, and each triplet of
    the term shares its index with an antitriplet (``_colour_links``)."""
    from ..contractions import parse
    fields = t["fields"]
    conj = [cj for (_, cj) in fields]
    ferm = [j for j, (n, _) in enumerate(fields) if model.fields[n].is_fermion]
    kinds, dagger = None, False
    if ferm:
        if len(ferm) != 2 or any(conj[j] for j in ferm):
            raise Unsupported(tr("{0}: only Yukawas of two (left-handed) fermions without conjugation", t['coupling']))
        (ka, na), (kb, nb) = (_part(model, info, fields[j][0]) for j in ferm)
        if ka == "M":
            ka = "Rc" if kb == "L" else "L"
        if kb == "M":
            kb = "Rc" if ka == "L" else "L"
        kinds = (ka, kb, na or nb)
        dagger = ka == kb == "Rc"
    cidx = _colour_links(model, t, conj)
    if dagger:
        # T^dagger: every field conjugated (the scalar of ec ec k* becomes k; the fermions are written below)
        conj = [not cj for cj in conj]
    dbl = [su2_dim(model, model.fields[n]) == 2 for n, _ in fields]
    idx = [f"i{k}x{j}" if dbl[j] else None for j in range(len(fields))]
    if t.get("contraction"):
        links = []
        for a, b, n in parse(t["contraction"]):
            links += [(a - 1, b - 1)] * n
    else:
        links, free = [], [j for j in range(len(fields)) if dbl[j]]
        while free:
            a = free.pop(0)
            if not free:
                raise Unsupported(tr("{0}: odd number of doublets", t['coupling']))
            links.append((a, free.pop(0)))
    used = {j for l in links for j in l}
    if any(dbl[j] and j not in used for j in range(len(fields))):
        raise Unsupported(tr("{0}: incomplete SU(2) contraction", t['coupling']))
    cg, sign = [], 1
    # the partner of a heavy vector-like doublet is written with the conjugate field, an antidoublet; with
    # Xc_b = s eps_ab Xbar_a, eps_ij A_i Xc_j = s A_i Xbar_i, eps_ij Xc_i A_j = -s Xbar_j A_j,
    # Xc_i phi*_i = s eps_ai Xbar_a phi*_i and eps_ij Xc_i Yc_j = s s' eps_ab Xbar_a Ybar_b
    partner = [_doublet_partner_sign(model, info, n) for n, _ in fields]
    low = [cj != (s is not None) for cj, s in zip(conj, partner)]
    for a, b in links:
        sign *= (partner[a] or 1) * (partner[b] or 1)
        if fields[a][1] == fields[b][1]:
            sign *= -1 if partner[a] is not None and partner[b] is None else 1
        else:
            sign *= -1 if partner[b] is not None else 1
        if low[a] != low[b]:
            idx[b] = idx[a]                                  # Bar@X[i] Y[i]
        elif low[a]:
            cg.append(f"CG[eps[SU2L],{{{idx[a]},{idx[b]}}}]")      # two conjugated doublets
        else:
            cg.append(f"Bar@CG[eps[SU2L],{{{idx[a]},{idx[b]}}}]")  # two unconjugated doublets
    flav = [f"p{k}x{j}" if model.fields[n].gen > 1 else None for j, (n, _) in enumerate(fields)]
    col = [f"{cidx[j]}x{k}" if j in cidx else None for j in range(len(fields))]

    def fx(j, c):
        return _field_expr(model, info, fields[j][0], c, idx[j], flav[j], col[j])
    parts = [fx(j, conj[j]) for j in range(len(fields)) if j not in ferm]
    if kinds:
        ka, kb, heavy = kinds
        a, b = ferm
        if ka == "L" and kb == "Rc":
            a, b = b, a
        if (ka, kb) in (("Rc", "L"), ("L", "Rc")):
            parts.append(fx(a, True) + ("**PL**" if heavy else "**") + fx(b, False))
        else:
            # L L, or the hermitian conjugate of Rc Rc; the first copy carries the first flavor (and SU(2)) index,
            # as in the YAML (and SARAH) order
            proj = ("**PR**" if dagger else "**PL**") if heavy else "**"
            parts.append("Bar@CConj[" + fx(a, False) + "]" + proj + fx(b, False))
    syms = sorted({x for x in idx + flav + col if x})
    return " ".join((["(-1)"] if sign < 0 else []) + cg + parts), [f for f in flav if f], syms, dagger


def _conj_factor(factor):
    """Complex conjugate of a term's factor, as Matchete text: a rational number stays as it is."""
    f = str(factor).strip()
    try:
        Fraction(f)
        return f"({f})"
    except ValueError:
        return f"Conjugate[{f}]"


def render_model(model):
    """Matchete model file (text) for the YAML model."""
    from ..checks import canon
    info = _prepare(model)
    sm = set(roles(model).values())
    copts = model.sarah.get("couplings", {}) or {}
    L = ["(* Generated by hepmate (matchete.py) from the YAML model. *)",
         "(* SM part: Matchete's own SM model file. *)", "", 'ParentModel["SM"];', ""]
    for n, i in info.items():
        ind = ({1: ["SU3c[fund]"], -1: ["Bar@SU3c[fund]"]}.get(i["color"], []) +
               (["SU2L[fund]"] if i["d"] == 2 else []) + (["Flavor"] if i["flav"] else []))
        opts = [f"Indices->{{{', '.join(ind)}}}"]
        if i["y"] != 0:
            opts.append(f"Charges->{{U1Y[{i['y']}]}}")
        if (i["fermion"] and not i["partner"]) or i["real"]:
            opts.append("SelfConjugate->True")
        opts.append(f"Mass->{{Heavy, {i['mass']}" + (", {Flavor}}" if i["flav"] else "}"))
        L.append(f"DefineField[{i['sym']}, {'Fermion' if i['fermion'] else 'Scalar'}, {', '.join(opts)}];")
    L.append("")
    mass_terms = {i["mass_term"] for i in info.values()} | set(_mixing_terms(model, info))
    terms, cpl, syms = [], {}, set()
    for k, t in enumerate(model.declared):
        if k in mass_terms or all(n in sm for n, _ in t["fields"]):
            continue
        expr, cflav, s, dagger = _term(model, info, t, k)
        syms |= set(s)
        c = _sym(t["coupling"])
        hc = canon(model, t["fields"])[1]
        if dagger:
            # the expression is that of T^dagger (see _term): conjugated factor and coupling; PlusHc adds T
            body = f"{_conj_factor(t['factor'])} Bar@{c}[{','.join(cflav)}] {expr}"
        else:
            body = f"({t['factor'].strip()}) {c}[{','.join(cflav)}] {expr}"
        terms.append(f"PlusHc[{body}]" if hc else body)
        if c not in cpl:
            real = bool((copts.get(t["coupling"]) or {}).get("real")) or not hc
            cpl[c] = (len(cflav), real)
    for c, (nidx, real) in cpl.items():
        opts = []
        if nidx:
            opts.append(f"Indices->{{{', '.join(['Flavor'] * nidx)}}}")
        elif real:
            opts.append("SelfConjugate->True")
        L.append(f"DefineCoupling[{c}{', ' if opts else ''}{', '.join(opts)}];")
    L += ["", f"Module[{{{', '.join(['Lint'] + sorted(syms))}}},",
          "  Lint = -(" + (" +\n    ".join(terms) if terms else "0") + ");",
          f"  FreeLag[{', '.join(i['sym'] for i in info.values())}] + Lint // RelabelIndices",
          "]", ""]
    return "\n".join(L)


def names(model):
    """{YAML name: Matchete name} for the new fields' masses and the couplings."""
    info = _prepare(model)
    out = {t["coupling"]: _sym(t["coupling"]) for t in model.declared}
    for n, i in info.items():
        out[n] = i["sym"]
        if i["partner"]:
            out[i["partner"]] = i["sym"]
    return out


# ----------------------------------------------------------------------------
# Parameter point
# ----------------------------------------------------------------------------
def _num(x):
    if isinstance(x, (list, tuple)):
        return [_num(y) for y in x]
    if isinstance(x, str):
        return complex(x.replace(" ", "").replace("i", "j"))
    return x


def point_source(model, point=None):
    """Where the point of the EFT chain comes from: 'matchete.point' (the old dictionary), 'points.NAME',
    'parameters' (the base point) or None. ``point`` overrides ``matchete: {point: NAME}``."""
    from .. import params as pm
    if point is None and isinstance((model.eft or {}).get("point"), dict):
        return "matchete.point"
    if not getattr(model, "parameters", None):
        return None
    name = pm.check_point(model, point) if point is not None else pm.eft_point(model)
    return "parameters" if name == pm.BASE else "points." + name


def point(model, point=None, values=None, per_point_scale=False):
    """Numerical values (Matchete names) at the point of the EFT chain, and the matching scale.

    ``values`` ({name: value} as from ``hepmate.params.read``) replaces the named point: it is how
    scans and fits pass each parameter point. With ``per_point_scale`` the scale is chosen at each point and
    ``matchete.scale`` of the YAML is not used: True or 'lightest' (the lightest heavy mass), 'heaviest' (the
    heaviest one) or a number (that scale in GeV); see ``scale_rule``.

    The point is the one named by 'matchete: {point: NAME}' (or ``point``): the base ``parameters:``
    block or a point of ``points:`` (hepmate.params); the old dictionary form of matchete.point is
    still read. Heavy masses come from the mass terms: complex scalar M^2 = factor x value,
    real scalar M^2 = 2 x factor x value. A Majorana mass matrix (diagonal or not; a list is its
    diagonal) is brought to the mass basis by a Takagi factorization, N = U N', U^T B U =
    diag(M_k) with B = -2 x factor x value and M_k >= 0, and every other coupling of N is rotated
    accordingly (Matchete defines each heavy field with its own mass). For a diagonal B with
    positive entries U = 1, as before."""
    from .. import params as pm
    src = "values" if values is not None else point_source(model, point)
    if src == "values":
        vals = pm.matchete_values(model, values=values)
        drop = set(pm.sm_only(model, vals))
        p = {str(k): _num(v) for k, v in vals.items() if k not in drop}
    elif src in ("parameters",) or (src or "").startswith("points."):
        vals = pm.matchete_values(model, point=point if point is not None else pm.eft_point(model))
        drop = set(pm.sm_only(model, vals))          # the EFT chain uses Matchete's own SM
        p = {str(k): _num(v) for k, v in vals.items() if k not in drop}
    else:
        p = {str(k): _num(v) for k, v in ((model.eft or {}).get("point") or {}).items()}
    info = _prepare(model)
    out, rot = {}, {}
    for n, i in info.items():
        t = model.declared[i["mass_term"]]
        if t["coupling"] not in p:
            raise ValueError(tr("eft.point: the value of {0} is missing (mass of {1})", t['coupling'], n))
        v, fac = p[t["coupling"]], float(Fraction(t["factor"]))
        if i["fermion"] and i["partner"]:
            # Dirac mass of a vector-like pair: flavor diagonal; its phases go into the partner (Ec -> Ec e^{-i phi})
            a = np.array(v, dtype=complex)
            if a.ndim == 2:
                if a.shape[0] != a.shape[1] or np.max(np.abs(a - np.diag(np.diag(a)))) > 1e-12 * max(1.0, np.max(np.abs(a))):
                    raise ValueError(tr("{0}: the Dirac mass of {1} must be flavor-diagonal in the translation to "
                                        "Matchete", t['coupling'], n))
                a = np.diag(a)
            m = fac * np.atleast_1d(a)
            if i["flav"] and len(m) != 3:
                raise ValueError(tr("{0}: 3 masses are needed", t['coupling']))
            if np.min(np.abs(m)) <= 0:
                raise ValueError(tr("{0}: M = 0 in eft.point (the field is not heavy)", n))
            ph = m / np.abs(m)
            if np.max(np.abs(ph - 1)) > 1e-15:
                rot[i["partner"]] = np.diag(ph.conj())
            vals = [float(x) for x in np.abs(m)]
            out[i["mass"]] = vals if i["flav"] else vals[0]
        elif i["fermion"]:
            a = np.array(v, dtype=complex)
            if a.ndim == 2:
                if a.shape[0] != a.shape[1] or np.max(np.abs(a - a.T)) > 1e-12 * max(1.0, np.max(np.abs(a))):
                    raise ValueError(tr("{0}: the Majorana mass matrix of {1} must be symmetric", t['coupling'], n))
            else:
                a = np.diag(np.atleast_1d(a))
            U, m = pm.takagi(-2 * fac * a)
            vals = [float(x) for x in m]
            if i["flav"] and len(vals) != 3:
                raise ValueError(tr("{0}: 3 masses are needed", t['coupling']))
            if np.max(np.abs(U - np.eye(len(vals)))) > 1e-15:
                rot[n] = U
            out[i["mass"]] = vals if i["flav"] else vals[0]
        else:
            m2 = (2 if i["real"] else 1) * fac * complex(v).real
            if m2 <= 0:
                raise ValueError(tr("{0}: M^2 = {1:g} ≤ 0 in eft.point (the field is not heavy)", n, m2))
            out[i["mass"]] = m2 ** 0.5
    mass_cpl = {model.declared[i["mass_term"]]["coupling"] for i in info.values()}
    for k in _mixing_terms(model, info):
        c = model.declared[k]["coupling"]
        if c in p and np.max(np.abs(np.atleast_1d(np.array(p[c], dtype=complex)))) > 0:
            raise ValueError(tr("{0}: a mass mixing of a heavy and an SM fermion is not in the translation to Matchete; "
                                "it can be rotated away: set it to 0", c))
        mass_cpl.add(c)
    for t in model.declared:
        c = t["coupling"]
        if c in p and c not in mass_cpl:
            out[_sym(c)] = _rotate(model, t, p[c], rot) if rot else p[c]
    heavy = [x for i in info.values() for x in np.atleast_1d(out[i["mass"]])]
    if per_point_scale:
        return out, scale_of(per_point_scale, heavy)
    return out, float((model.eft or {}).get("scale", min(heavy)))


SCALE_RULES = ("lightest", "heaviest")


def scale_rule(text):
    """The matching scale of a scan from ``--matching-scale``: 'lightest' (the default), 'heaviest' or a number of
    GeV. ValueError for anything else."""
    if text is None or text is True:
        return "lightest"
    t = str(text).strip().lower()
    if t in SCALE_RULES:
        return t
    try:
        v = float(t)
    except ValueError:
        raise ValueError(tr("--matching-scale: 'lightest', 'heaviest' or a scale in GeV, not '{0}'", text)) from None
    if not v > 0:
        raise ValueError(tr("--matching-scale: the scale must be positive"))
    return v


def scale_of(rule, heavy):
    """Matching scale for a rule of ``scale_rule`` and the heavy masses of a point."""
    if rule is True or rule == "lightest":
        return float(min(heavy))
    if rule == "heaviest":
        return float(max(heavy))
    return float(rule)


def _rotate(model, t, value, rot):
    """Coupling of term ``t`` in the mass basis of the fields in ``rot`` ({field: U}; Majorana fields, and the
    partners of vector-like pairs with a complex mass): C'[..j..] = sum_i C[..i..] U[i,j] for each index of such a
    field (U* if it is conjugated); a field of one generation multiplies the coupling by U[0,0] (or its conjugate)."""
    if not any(n in rot for n, _ in t["fields"]):
        return value
    c = np.array(value, dtype=complex)
    for n, conj in t["fields"]:
        if n in rot and model.fields[n].gen == 1:
            u = complex(np.atleast_2d(rot[n])[0, 0])
            c = c * (u.conjugate() if conj else u)
    flav = [j for j, (n, _) in enumerate(t["fields"]) if model.fields[n].gen > 1]
    for axis, j in enumerate(flav):
        n, conj = t["fields"][j]
        if n in rot:
            U = rot[n].conj() if conj else rot[n]
            c = np.moveaxis(np.tensordot(c, U, axes=([axis], [0])), -1, axis)
    return c.tolist()


def missing_values(model, values):
    """Couplings of the generated Lagrangian without a numerical value."""
    from ..checks import canon
    info = _prepare(model)
    sm = set(roles(model).values())
    mass_terms = {i["mass_term"] for i in info.values()} | set(_mixing_terms(model, info))
    need = {_sym(t["coupling"]) for k, t in enumerate(model.declared)
            if k not in mass_terms and not all(n in sm for n, _ in t["fields"])}
    return sorted(need - set(values))


def _wl(x):
    """Python number/list -> Mathematica literal."""
    if isinstance(x, (list, tuple)):
        return "{" + ", ".join(_wl(y) for y in x) + "}"
    c = complex(x)
    f = lambda r: f"{r:.17g}".replace("e", "*^")
    return f(c.real) if c.imag == 0 else f"({f(c.real)} + {f(c.imag)} I)"


# ----------------------------------------------------------------------------
# Script and run
# ----------------------------------------------------------------------------
def _prelude(matchete_dir, model_file, out_dir, eft_order, loop_order, pdir, cap, t, whole=False):
    """Mathematica lines up to the symbolic matching conditions (``nz``) saved in matching.m: load
    Matchete (the given copy) and match piece by piece, the tree-level part and then each one-loop
    supertrace (log-type per field class, power-type per propagator set; Match with
    WhichTraces), every piece saved in ``pdir`` (a later run reuses the saved pieces, so an
    interrupted run resumes) and computed under MemoryConstrained (``cap`` bytes: a clean stop
    instead of exhausting the machine). The sum is mapped onto the Warsaw basis as ExportWCxf
    does (EOMSimplify, ShiftRenCouplings, 1/eps poles dropped).

    The piecewise matching repeats what Match does internally and can fail where Match does not (the
    one-loop traces of the Zee-Babu model, 8 Dec 2026): a one-loop piece whose result holds
    Missing[...] stops the piecewise matching (HEPMATE_PIECEFAIL) and the whole one-loop matching
    is done with Matchete's own Match in one piece ("whole", HEPMATE_WHOLE). ``whole`` does that
    from the start (``hepmate matchete --whole``)."""
    d = Path(matchete_dir).resolve().as_posix()      # forward slashes: a backslash starts an escape in Mathematica
    o = Path(out_dir).resolve().as_posix()
    L = [f'Print["HEPMATE_BEGIN ", {t}];',
         f'SetDirectory["{d}"];',
         'Get["Kernel/init.m"];',
         'Matchete`$TerminalMonitorEnabled = False;',
         'ResetDirectory[];',
         f'Print["HEPMATE_STARTED ", {t}];',
         f'LUV = LoadModel["{Path(model_file).resolve().as_posix()}"];',
         f'mcDir = "{pdir}"; Quiet@CreateDirectory[mcDir];',
         f'mcCap = {cap};',
         'mcMem[] := ToString@NumberForm[N[MaxMemoryUsed[]/2^30], {4, 2}];',
         'mcOOM[what_] := (Print["HEPMATE_OUTOFMEMORY ", what, " ", mcMem[]]; Quit[]);',
         # internal building blocks of Match (resolved by name: not all are exported)
         'mcS[n_] := Module[{c = Select[{"Matchete`PackageScope`" <> n, "Matchete`" <> n}, NameQ]}, '
         'If[c === {}, c = Names["*`" <> n]]; If[c === {}, Print["HEPMATE_MISSING ", n]; Quit[]]; Symbol[First[c]]];',
         # one piece: saved result reused, otherwise computed under the memory cap and saved
         'SetAttributes[{mcPiece, mcPieceC}, HoldAll];',
         'mcPiece[name_, k_, n_, expr_] := mcPieceC[name, k, n, expr, False];',
         # with chk = True (the one-loop pieces of the piecewise matching) a piece that calls Abort[] or
         # whose result holds Missing[...] (Matchete's internal lookups failed, as in the log-type trace
         # of the heavy scalars of the Zee-Babu model: messages, then an abort that ended the whole
         # script) is not saved: it prints HEPMATE_PIECEFAIL, sets mcBad and gives 0. CheckAbort is
         # outside MemoryConstrained, which keeps its own abort (memory limit -> $Aborted -> mcOOM)
         'mcBad = "";',
         'mcPieceC[name_, k_, n_, expr_, chk_] := Module[{f = FileNameJoin[{mcDir, name <> ".m"}], r, t0 = AbsoluteTime[], old},',
         '  old = FileExistsQ[f];',
         '  r = Which[old, Get[f], chk, CheckAbort[MemoryConstrained[expr, mcCap, $Aborted], $Failed], '
         'True, MemoryConstrained[expr, mcCap, $Aborted]];',
         '  If[r === $Aborted, mcOOM[name]];',
         '  If[chk && !old && !FreeQ[r, _Missing | $Failed],',
         '    Print["HEPMATE_PIECEFAIL ", k, " ", n, " ", name]; mcBad = name; ClearSystemCache[]; 0,',
         '    If[!old, Put[r, f]];',
         '    ClearSystemCache[];',
         '    Print["HEPMATE_PIECE ", k, " ", n, " ", name, " ", Round[AbsoluteTime[] - t0], " ", mcMem[], " ", If[old, 1, 0]];',
         '    r]];',
         f'Print["HEPMATE_STAGE match ", {t}];']
    match_whole = (f'LEFT = mcPiece["whole-l{loop_order}", 1, 1, '
                   f'Match[LUV, LoopOrder -> {loop_order}, EFTOrder -> {eft_order}]];')
    if loop_order == 0:
        L += [f'LEFT = mcPiece["tree", 1, 1, Match[LUV, LoopOrder -> 0, EFTOrder -> {eft_order}]];']
    elif whole:
        L += ['Print["HEPMATE_WHOLE asked"];', match_whole]
    else:
        # Match[LUV, LoopOrder -> 1] = tree + sum of the one-loop supertraces (LoopMatch), each
        # reduced with ContractCGs and MatchReduce and made manifestly hermitian: all linear,
        # so the pieces are computed (and saved) one by one and added up
        L += [
         'mcSetL = mcS["SetCurrentLagrangian"]; mcLT = mcS["LogTypeSTr"]; mcPT = mcS["PowerTypeSTr"];',
         'mcRed = mcS["MatchReduce"]; mcCG = mcS["ContractCGs"]; mcFT = mcS["$FieldTypes"];',
         'mcFBP = mcS["FieldByProperty"]; mcGFR = mcS["GroupFromRep"]; mcGG = mcS["$GaugeGroups"];',
         'mcFin[x_] := With[{y = mcRed[mcCG[x]]}, (y + Bar[y])/2];',
         'mcReady = False;',
         f'mcEnsure[] := If[!mcReady, If[MemoryConstrained[mcSetL[LUV, 1, {eft_order}, Verbose -> False], mcCap, $Aborted] === $Aborted, '
         'mcOOM["X-terms"]]; mcReady = True; Print["HEPMATE_XTERMS ", ' + t + ', " ", mcMem[]]];',
         # same condition as LoopMatch for the log-type traces
         'mcLogOK[fd_] := Or[Length@mcFBP[Sequence @@ Normal@mcFT@fd, Charges -> {__}] > 0, '
         'Length@mcFBP[Sequence @@ Normal@mcFT@fd, Indices -> inds_ /; IntersectingQ[mcGFR /@ inds, Keys@mcGG]] > 0];',
         'mcLog = Symbol["Matchete`PackageScope`" <> #] & /@ {"hScalar", "hFermion", "hVector", "hGhost", "hAntiGhost"};',
         'mcTrF = FileNameJoin[{mcDir, "traces.m"}];',
         # a whole matching saved by an earlier run (after the piecewise one failed) is reused directly
         f'If[FileExistsQ[FileNameJoin[{{mcDir, "whole-l{loop_order}.m"}}]], mcBad = "saved"];',
         f'mcPow = If[mcBad =!= "", {{}}, If[FileExistsQ[mcTrF], Get[mcTrF], mcEnsure[]; Put[mcS["ListPowerTypeTraces"][{eft_order}], mcTrF]; Get[mcTrF]]];',
         'mcName[tr_] := StringRiffle[SymbolName /@ Flatten[{tr}], "-"];',
         'mcN = 1 + Length[mcLog] + Length[mcPow];',
         'If[mcBad === "", Print["HEPMATE_PIECES ", mcN]];',
         f'LEFT = If[mcBad === "", mcPiece["tree", 1, mcN, Match[LUV, LoopOrder -> 0, EFTOrder -> {eft_order}]], 0];',
         'Do[If[mcBad === "", With[{fd = mcLog[[k]], kk = k + 1}, LEFT += mcPieceC["log-" <> mcName[fd], kk, mcN, '
         f'(mcEnsure[]; If[mcLogOK[fd], mcFin[mcLT[fd, {eft_order}]], 0]), True]]], {{k, Length[mcLog]}}];',
         'Do[If[mcBad === "", With[{tr = mcPow[[k]], kk = k + 1 + Length[mcLog]}, LEFT += mcPieceC["pow-" <> mcName[tr], kk, mcN, '
         f'(mcEnsure[]; mcFin[mcPT[tr, {eft_order}]]), True]]], {{k, Length[mcPow]}}];',
         # fallback: the piecewise matching failed, so the whole one-loop matching with Match itself
         'If[mcBad =!= "", Print["HEPMATE_WHOLE ", mcBad];',
         '  ' + match_whole.rstrip(';') + '];']
    L += [f'Print["HEPMATE_STAGE map ", {t}];',
         'mc = MemoryConstrained[MapEffectiveCouplings[LEFT, LoadModel["SMEFT_Warsaw"], EOMSimplify -> True, '
         'ShiftRenCouplings -> True, AppendEffectiveCouplingsDefs -> True], mcCap, $Aborted];',
         'If[mc === $Aborted, mcOOM["MapEffectiveCouplings"]];',
         'mc = mc /. \\[Epsilon]^-1 -> 0;',
         'If[!FreeQ[mc, \\[Epsilon]], Print["HEPMATE_EPSILON"]; mc = mc /. \\[Epsilon] -> 0];',
         'nz = DeleteCases[mc, _ -> 0];',
         f'Put[nz, "{o}/matching.m"];',
         'Print["HEPMATE_RULES ", Length[nz]];']
    return L


def _numeric_setup(coef_timeout, t):
    """Mathematica lines that prepare the numerical evaluation and do not depend on the point: the
    flavor indices of the matching conditions expanded, the temporary couplings of
    AppendEffectiveCouplingsDefs substituted and the SM Yukawas renamed to the renormalizable ones
    (``mcFl0``), and the evaluation function ``mcNum`` (numbers first, loop functions
    afterwards, as ExportWCxf does). A symbolic Coupling[...] is held so that N does not turn its
    integer indices into reals."""
    return [
         'mcPart[v_, {}] := v; mcPart[v_List, idx_List] := Part[v, Sequence @@ idx]; mcPart[v_, _] := v;',
         # a coupling without a value of the point: Matchete's SM Higgs parameters (mcSMH, set per point), else symbolic
         'mcSMH = <||>;',
         'mcVal[s_, idx_] := With[{v = Lookup[mcVals, SymbolName[s], $Failed]}, If[v === $Failed, '
         'If[idx === {} && KeyExistsQ[mcSMH, SymbolName[s]], mcSMH[SymbolName[s]], Coupling[s, idx, 0]], '
         'mcPart[v, idx /. Index[n_, _] :> n]]];',
         'mcTmp = Quiet@Check[Flatten[{ToExpression /@ Names["*`$TempCouplings"]}], {}];',
         'mcExp = Names["*`ExpandFlavorInMatchingConditions"];',
         'mcFl = If[mcExp === {}, $Failed, Quiet[Symbol[First[mcExp]][Association @@ nz]]];',
         'If[!AssociationQ[mcFl], Print["HEPMATE_NOFLAVOR"]; mcFl = Association @@ nz];',
         'mcTmpRules = Normal@KeySelect[mcFl, MatchQ[#, Coupling[Alternatives @@ mcTmp, ___]] &];',
         'mcFl = KeyDrop[mcFl, Keys[mcTmpRules]];',
         'mcFl = (# //. mcTmpRules) & /@ mcFl;',
         'mcSMn = Names["*`NumericReplacementsSM"]; mcSMp = Names["*`ParametersSM"];',
         # SM Yukawas of the matching conditions = the renormalizable Yukawas (celH, cquH, cdqH) that
         # NumericReplacementsSM fixes from the masses (their difference is of higher loop order)
         'mcFl0 = (# /. {Coupling[Ye, i_, o_] :> Coupling[celH, i, o], Coupling[Yu, i_, o_] :> Coupling[cquH, i, o], '
         'Coupling[Yd, i_, o_] :> Coupling[cdqH, i, o]}) & /@ mcFl;',
         'mcFl = .;',
         'SetAttributes[mcHold, HoldAll];',
         # the result lines (MCVAL ...) are printed and kept in mcBuf (the server writes them to a file)
         'mcBuf = {}; mcEmit[s_String] := (AppendTo[mcBuf, s]; Print[s]);',
         # each loop function is evaluated once per point (numeric masses, integer indices untouched) and reused
         'mcLFc = <||>;',
         'mcLFv[m_List, i_List] := With[{k = {m, i}}, If[KeyExistsQ[mcLFc, k], mcLFc[k], mcLFc[k] = '
         'With[{v = Quiet[EvaluateLoopFunctions[LF[m, i]]]}, If[FreeQ[v, LF], N[v], LF[m, i]]]]];',
         'mcNum[e_] := Module[{x = e},',
         '  x = x /. {Bar[Coupling[s_, idx_, ___]] :> Conjugate[mcVal[s, idx]], Coupling[s_, idx_, ___] :> mcVal[s, idx]};',
         '  x = x /. s_Symbol /; SymbolName[s] === "hbar" :> 1/(16 Pi^2);',
         '  x = x /. s_Symbol /; SymbolName[s] === "\\[Mu]bar2" :> mcMu2;',
         '  x = x /. LF[m_List, i_List] :> mcLFv[N[m], i];',
         # evaluating the loop functions brings back Log[mubar2] (and hbar): substitute again
         '  x = x /. s_Symbol /; SymbolName[s] === "hbar" :> 1/(16 Pi^2);',
         '  x = x /. s_Symbol /; SymbolName[s] === "\\[Mu]bar2" :> mcMu2;',
         '  x = x /. c_Coupling :> mcHold[c];',
         '  x = Chop[N[x], 10^-30];',
         '  x /. mcHold[c_] :> c];',
         f'mcTO = {int(coef_timeout)};',
         'mcKeys = Keys[mcFl0]; mcNK = Length[mcKeys];',
         # one parameter point: values of the couplings (association of names) and matching scale (GeV);
         # SM couplings at that scale from Matchete's NumericReplacementsSM
         'mcEvalPoint[vals_Association, scale_?NumericQ] := (',
         f'  mcEmit["HEPMATE_STAGE numeric " <> ToString[{t}]];',
         '  mcVals = vals; mcMu2 = N[scale]^2; mcLFc = <||>;',
         '  mcSM = If[mcSMn === {}, $Failed, Quiet@Check[Symbol[First[mcSMn]][N[scale]], $Failed]];',
         '  If[!ListQ[mcSM], mcEmit["HEPMATE_NOSM"]; mcSM = {}];',
         # NumericReplacementsSM names the Higgs parameters as in the EFT (cH2 = mu_EW^2 = m_h^2/2, cH4 = m_h^2/v^2);
         # the UV model has those of Matchete's SM (mu2, lambda; V = -mu2 |H|^2 + lambda/2 |H|^4, the same
         # normalization). Without them every coefficient with a Higgs-mass insertion stayed symbolic and did not
         # reach DsixTools (12 Dec 2026, vector-like lepton: C_Hl1, the leading one)
         # (the values from ParametersSM, as NumericReplacementsSM takes them; the symbols matched by their names,
         # whatever their context, as for hbar; ToExpression["cH2"] did not find them)
         '  mcPar = If[mcSMp === {}, $Failed, Quiet@Check[Symbol[First[mcSMp]][N[scale]], $Failed]];',
         '  If[ListQ[mcPar] && NumericQ[mcPar[[1]]] && NumericQ[mcPar[[2]]],',
         '    mcSM = Join[mcSM, {Coupling[s_Symbol /; SymbolName[s] === "\\[Mu]2", {}, ___] :> Evaluate[mcPar[[1]]^2],',
         '      Coupling[s_Symbol /; SymbolName[s] === "\\[Lambda]", {}, ___] :> Evaluate[mcPar[[2]]]}];',
         '    mcSMH = <|"\\[Mu]2" -> mcPar[[1]]^2, "\\[Lambda]" -> mcPar[[2]]|>;',
         '    mcEmit["HEPMATE_SMHIGGS " <> ToString[InputForm[N[{mcPar[[1]]^2, mcPar[[2]]}]]]],',
         '    mcEmit["HEPMATE_NOSMHIGGS"]];',
         '  mcFl = (# /. mcSM) & /@ mcFl0;',
         '  Do[With[{key = mcKeys[[k]]},',
         '    Print["HEPMATE_COEF ", k, " ", mcNK, " ", ToString[InputForm[key]]];',
         '    mcEmit["MCVAL " <> ToString[InputForm[key]] <> " := " <>',
         '      ToString[InputForm[TimeConstrained[mcNum[mcFl[key]], mcTO, "$Timeout"]]]]], {k, mcNK}];',
         f'  mcEmit["HEPMATE_FINISHED " <> ToString[{t}] <> " " <> mcMem[]]);']


def _assoc(vals):
    return "<|" + ", ".join(f'"{k}" -> {_wl(v)}' for k, v in vals.items()) + "|>"


def script_text(matchete_dir, model_file, out_dir, eft_order=6, loop_order=1, values=None, scale=1000.0,
                pieces_dir=None, max_memory=None, coef_timeout=300, whole=False):
    """wolframscript for one run: the symbolic matching (``_prelude``), the numerical setup and the
    evaluation at one parameter point: temporary couplings of AppendEffectiveCouplingsDefs
    substituted, SM couplings at the matching scale from Matchete's NumericReplacementsSM, loop
    functions evaluated, hbar = 1/(16 pi^2), mubar^2 = scale^2. The non-vanishing matching
    conditions are saved in ``out_dir``/matching.m."""
    pdir = Path(pieces_dir or (Path(out_dir) / "pieces")).resolve().as_posix()
    t = "Round[AbsoluteTime[]]"
    cap = int(max_memory) if max_memory else "Infinity"
    L = _prelude(matchete_dir, model_file, out_dir, eft_order, loop_order, pdir, cap, t, whole)
    L += _numeric_setup(coef_timeout, t)
    L += [f"mcEvalPoint[{_assoc(values or {})}, {_wl(float(scale))}];", "Quit[];"]
    return "\n".join(L) + "\n"


SERVER_READY = "HEPMATE_READY"


def server_script_text(matchete_dir, model_file, out_dir, session_dir, eft_order=6, loop_order=1,
                       pieces_dir=None, max_memory=None, coef_timeout=300, stale_after=300, whole=False):
    """wolframscript of a persistent kernel: the same symbolic matching and numerical setup as
    ``script_text`` (done once), then a loop that serves requests until it is told to stop. The
    protocol is made of files in ``session_dir`` (nothing depends on how the kernel reads its
    input): hepmate writes ``req/<id>.req`` (an association with "scale" and "vals"; first to a
    temporary name, then renamed), the kernel evaluates it with the same ``mcEvalPoint`` as the
    single run and writes the result lines to ``res/<id>.res`` (same renaming trick), and the
    file ``quit`` stops it. hepmate also touches ``alive`` every few seconds; a kernel that
    finds it older than ``stale_after`` s (hepmate was killed) quits instead of staying around."""
    pdir = Path(pieces_dir or (Path(out_dir) / "pieces")).resolve().as_posix()
    sd = Path(session_dir).resolve()
    t = "Round[AbsoluteTime[]]"
    cap = int(max_memory) if max_memory else "Infinity"
    L = ["$HistoryLength = 0;"]
    L += _prelude(matchete_dir, model_file, out_dir, eft_order, loop_order, pdir, cap, t, whole)
    L += _numeric_setup(coef_timeout, t)
    L += [f'mcReqDir = "{(sd / "req").as_posix()}"; mcResDir = "{(sd / "res").as_posix()}"; '
          f'mcQuit = "{(sd / "quit").as_posix()}"; mcAlive = "{(sd / "alive").as_posix()}";',
          f'mcStale = {int(stale_after)};',
          'mcAliveQ[] := Quiet@Check[UnixTime[] - UnixTime[FileDate[mcAlive]] < mcStale, True];',
          'mcServe[] := Module[{fs, f, spec, rf, tmp, idle = 0.02},',
          '  While[True,',
          '    If[FileExistsQ[mcQuit] || !mcAliveQ[], Print["HEPMATE_QUIT"]; Quit[]];',
          '    fs = Sort@FileNames["*.req", mcReqDir];',
          '    If[fs === {}, Pause[idle]; idle = Min[1.5 idle, 0.25],',
          '      idle = 0.02; f = First[fs]; spec = Quiet@Check[Get[f], $Failed]; DeleteFile[f];',
          '      mcBuf = {};',
          '      If[AssociationQ[spec], mcEvalPoint[spec["vals"], spec["scale"]], mcEmit["HEPMATE_ERROR request"]];',
          '      rf = FileNameJoin[{mcResDir, FileBaseName[f] <> ".res"}]; tmp = rf <> ".tmp";',
          '      Export[tmp, StringRiffle[mcBuf, "\\n"] <> "\\n", "Text"]; RenameFile[tmp, rf];',
          '      Print["HEPMATE_DONE ", FileBaseName[f]];',
          '      ClearSystemCache[]]]];',
          f'Print["{SERVER_READY} ", {t}, " ", mcMem[]];',
          'mcServe[];']
    return "\n".join(L) + "\n"


def run(wolframscript, script, workdir, timeout=None, progress=None):
    """Run the script; the output goes to matchete.log as it comes (so an interrupted run
    leaves its log) and ``progress(line)`` is called for every HEPMATE_PIECE line."""
    t0 = time.monotonic()
    log = Path(workdir) / "matchete.log"
    lines = []
    try:
        p = subprocess.Popen([wolframscript, "-file", str(script)], cwd=workdir, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", bufsize=1)
    except FileNotFoundError:
        raise RuntimeError(tr("'{0}' not found", wolframscript))
    with open(log, "w", encoding="utf-8") as fh:
        try:
            for line in p.stdout:
                fh.write(line)
                fh.flush()
                lines.append(line)
                if progress and line.startswith(("HEPMATE_PIECE ", "HEPMATE_COEF ", "HEPMATE_WHOLE ")):
                    progress(line.split())
            p.wait(timeout=timeout)
        except KeyboardInterrupt:
            p.terminate()          # only our own kernel (started by this wolframscript)
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
            raise
    text = "".join(lines)
    out = parse_output(text)
    out.update({"returncode": p.returncode, "log": str(log), "seconds": round(time.monotonic() - t0),
                "tail": [ln.strip() for ln in lines if ln.strip()][-10:]})
    return out


class SessionError(RuntimeError):
    """The persistent kernel could not start or died; ``result`` is shaped like the result of
    ``run`` (``finished`` False, ``oom``, ``missing``, ``tail``, ``log``) for the usual messages."""
    def __init__(self, msg, result=None):
        super().__init__(msg)
        self.result = result or {}


class Session:
    """A Mathematica kernel kept open: Matchete loaded and the symbolic matching done once (the
    script of ``server_script_text``), then one ``evaluate`` per parameter point. ``evaluate``
    returns what ``parse_output`` gives for a single run (the lines of the start-up and of the
    point together) plus ``seconds`` of the point.

    The kernel is told to stop with a file, killed if it does not obey, and quits by itself if
    hepmate stops touching its ``alive`` file. ``recycle_after`` restarts the kernel after that
    many points (a restart reuses the saved pieces); ``None`` never does. Every point reports the
    kernel memory (``memory_gb``) so that a leak shows up."""

    def __init__(self, wolframscript, script, workdir, session_dir, recycle_after=None, progress=None,
                 start_timeout=None, heartbeat=5.0, nice=None, log_name="matchete.log"):
        self.wolframscript, self.script = wolframscript, Path(script)
        self.nice = nice                    # niceness of the kernel (a worker of a parallel run)
        self.workdir, self.dir = Path(workdir), Path(session_dir)
        self.recycle_after, self.progress = recycle_after, progress
        self.start_timeout, self.heartbeat = start_timeout, heartbeat
        self.proc = None
        self.header = ""
        self.n = 0              # points of the current kernel
        self.total = 0          # points of the session
        self.restarts = 0       # kernels started again after one died (at most max_restarts)
        self.max_restarts = 3
        self.starts = 0
        self.log = self.workdir / log_name
        self._lines, self._ready, self._stop = [], None, None
        self._done = set()      # requests whose HEPMATE_DONE line the reader has handled

    # -- life cycle --------------------------------------------------------------------------
    def start(self):
        import shutil
        import threading
        for sub in ("req", "res"):
            shutil.rmtree(self.dir / sub, ignore_errors=True)
            (self.dir / sub).mkdir(parents=True, exist_ok=True)
        (self.dir / "quit").unlink(missing_ok=True)
        (self.dir / "alive").touch()
        self._lines, self._ready, self._stop = [], threading.Event(), threading.Event()
        t0 = time.monotonic()
        try:
            self.proc = subprocess.Popen([self.wolframscript, "-file", str(self.script)], cwd=self.workdir,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                         **lower_priority(self.nice))
        except FileNotFoundError:
            raise RuntimeError(tr("'{0}' not found", self.wolframscript))
        self.starts += 1
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._beat = threading.Thread(target=self._heartbeat, daemon=True)
        self._beat.start()
        while not self._ready.is_set():
            if self.proc.poll() is not None:
                self._reader.join(5)
                raise SessionError(tr("the Mathematica kernel stopped before it was ready"), self._failure(t0))
            if self.start_timeout and time.monotonic() - t0 > self.start_timeout:
                self.close(kill=True)
                raise SessionError(tr("the Mathematica kernel was not ready after {0} s", self.start_timeout),
                                   self._failure(t0))
            self._ready.wait(0.05)
        self.header = "".join(self._lines)
        self.n = 0
        return self

    def _read(self):
        mode = "a" if self.starts > 1 else "w"
        with open(self.log, mode, encoding="utf-8") as fh:
            for line in self.proc.stdout:
                fh.write(line)
                fh.flush()
                self._lines.append(line)
                if line.startswith(SERVER_READY):
                    self._ready.set()
                if self.progress and line.startswith(("HEPMATE_PIECE ", "HEPMATE_COEF ", "HEPMATE_WHOLE ")):
                    self.progress(line.split())
                if line.startswith("HEPMATE_DONE "):
                    self._done.add(line.split()[1])

    def _wait_done(self, rid, limit=5.0):
        """Wait until the reader thread has handled the kernel's HEPMATE_DONE line of request ``rid``, printed
        after the result file: then every progress line of the point has been shown. A kernel that does not print it
        (or prints it late) falls back to waiting for a quiet moment."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < limit:
            if rid in self._done:
                self._done.discard(rid)
                return
            if self.proc is None or self.proc.poll() is not None:
                break
            time.sleep(0.01)
        self._settle()

    def _settle(self, quiet=0.05, limit=1.0):
        """Wait until the reader thread has handled what the kernel printed up to the end of the
        point (it runs a little behind the result file), so that the progress of this point is
        not shown after the next one has started."""
        t0, n, t1 = time.monotonic(), len(self._lines), time.monotonic()
        while time.monotonic() - t0 < limit:
            time.sleep(0.01)
            if len(self._lines) != n:
                n, t1 = len(self._lines), time.monotonic()
            elif time.monotonic() - t1 >= quiet:
                return

    def _heartbeat(self):
        while not self._stop.wait(self.heartbeat):
            try:
                (self.dir / "alive").touch()
            except OSError:
                pass

    def _failure(self, t0):
        text = "".join(self._lines)
        out = parse_output(text)
        out.update({"returncode": self.proc.poll(), "log": str(self.log), "seconds": round(time.monotonic() - t0),
                    "tail": [ln.strip() for ln in text.splitlines() if ln.strip()][-10:]})
        return out

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def close(self, kill=False):
        if self.proc is None:
            return
        if self._stop is not None:
            self._stop.set()
        if self.proc.poll() is None:
            if not kill:
                (self.dir / "quit").touch()
                try:
                    self.proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    pass
            if self.proc.poll() is None:
                self.proc.terminate()          # only our own kernel (started by this wolframscript)
                try:
                    self.proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        self._reader.join(5)
        self.proc = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close(kill=exc[0] is not None)

    # -- one point ---------------------------------------------------------------------------
    def evaluate(self, values, scale, timeout=None):
        """Evaluate the matching conditions at ``values`` (Matchete names) and matching ``scale``."""
        text, seconds, rid = self._request(f'<|"scale" -> {_wl(float(scale))}, "vals" -> {_assoc(values)}|>\n',
                                           timeout)
        out = parse_output(self.header + text)
        out.update({"returncode": None, "log": str(self.log), "seconds": seconds,
                    "tail": [], "request": rid, "kernel_points": self.n})
        return out

    def _request(self, text, timeout=None):
        """Send one request (an association in Wolfram Language) to the kernel and wait for its result file;
        -> (text of the result, seconds, request id). The kernel is started, restarted after it died at an earlier
        request, or recycled first when needed."""
        if self.proc is None:
            self.start()
        elif self.proc.poll() is not None and self.restarts < self.max_restarts:
            # the kernel died at an earlier point (it was reported there): start a new one instead of failing every
            # point after it (first seen on 2 Dec 2026, a profile of the Scotogenic model)
            self.restarts += 1
            self.close(kill=True)
            self.start()
        elif self.recycle_after and self.n >= self.recycle_after:
            self.close()
            self.start()
        self.total += 1
        self.n += 1
        rid = f"p{self.total:06d}"
        req = self.dir / "req" / f"{rid}.req"
        tmp = req.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.rename(req)
        res = self.dir / "res" / f"{rid}.res"
        t0 = time.monotonic()
        while not res.exists():
            if self.proc.poll() is not None:
                self._reader.join(5)
                raise SessionError(tr("the Mathematica kernel stopped while evaluating a point"), self._failure(t0))
            if timeout and time.monotonic() - t0 > timeout:
                self.close(kill=True)
                raise SessionError(tr("the point took more than {0} s", timeout), self._failure(t0))
            time.sleep(0.02)
        seconds = round(time.monotonic() - t0, 2)
        self._wait_done(rid)
        return res.read_text(encoding="utf-8", errors="replace"), seconds, rid


def memory_total():
    """Physical memory in bytes (Linux), or None."""
    try:
        for ln in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if ln.startswith("MemTotal:"):
                return int(ln.split()[1]) * 1024
    except OSError:
        pass
    return None


def pieces_dir(out_dir, model_text, eft_order, loop_order):
    """Folder of the saved pieces: one per model file content, EFT order and loop order."""
    import hashlib
    h = hashlib.sha1(f"{model_text}|{eft_order}|{loop_order}".encode()).hexdigest()[:10]
    return Path(out_dir) / f"pieces_d{eft_order}_l{loop_order}_{h}"


_COUP = re.compile(r"Coupling\[(\w+),\s*\{([^}]*)\}")


def _mma_number(s):
    """'1.2*^-5 + 3.4*I' (InputForm) -> complex; None if not a number."""
    t = s.strip().replace("*^", "e")
    if not t or not re.fullmatch(r"[0-9.eE+\-*/ I()]+", t):
        return None
    try:
        return complex(eval(t.replace("I", "1j"), {"__builtins__": {}}, {}))
    except Exception:
        return None


def parse_output(text):
    marks = {m.group(1): int(m.group(2)) for m in re.finditer(r"HEPMATE_(?:STAGE )?(\w+) (\d+)", text)}
    res = {"started": "HEPMATE_STARTED" in text, "finished": "HEPMATE_FINISHED" in text,
           "marks": marks, "rules": None, "values": {}, "symbolic": {},
           "flavor_expanded": "HEPMATE_NOFLAVOR" not in text, "epsilon": "HEPMATE_EPSILON" in text,
           "sm_numeric": "HEPMATE_NOSM" not in text, "pieces": None, "done_pieces": 0, "reused": 0,
           "oom": None, "memory_gb": None}
    res["timeouts"] = len(re.findall(r"^MCVAL .* := \"\$Timeout\"$", text, re.M))
    m = re.search(r"HEPMATE_PIECES (\d+)", text)
    if m:
        res["pieces"] = int(m.group(1))
    for m in re.finditer(r"^HEPMATE_PIECE (\d+) (\d+) (\S+) (\d+) (\S+) ([01])", text, re.M):
        res["done_pieces"] += 1
        res["reused"] += int(m.group(6))
        res["memory_gb"] = float(m.group(5))
    m = re.search(r"^HEPMATE_PIECEFAIL \d+ \d+ (\S+)", text, re.M)
    res["piece_failed"] = m.group(1) if m else None
    m = re.search(r"^HEPMATE_WHOLE (\S+)", text, re.M)
    res["whole"] = m.group(1) if m else None
    m = re.search(r"HEPMATE_MISSING (\S+)", text)
    res["missing"] = m.group(1) if m else None
    m = re.search(r"HEPMATE_OUTOFMEMORY (\S+) (\S+)", text)
    if m:
        res["oom"] = m.group(1)
        res["memory_gb"] = float(m.group(2))
    m = re.search(r"HEPMATE_FINISHED \d+ (\S+)", text)
    if m:
        res["memory_gb"] = float(m.group(1))
    m = re.search(r"HEPMATE_RULES (\d+)", text)
    if m:
        res["rules"] = int(m.group(1))
    for m in re.finditer(r"^MCVAL (.+?) := (.*)$", text, re.M):
        c = _COUP.search(m.group(1))
        if not c:
            continue
        idx = tuple(int(x) for x in re.findall(r"\d+", c.group(2)))
        num = _mma_number(m.group(2))
        if m.group(2).strip() == '"$Timeout"':
            continue
        if num is None:
            res["symbolic"][(c.group(1), idx)] = m.group(2)
        else:
            res["values"][(c.group(1), idx)] = num
    return res


# ----------------------------------------------------------------------------
# Validation: Weinberg operator of the scotogenic model
# ----------------------------------------------------------------------------
def scotogenic_weinberg(lam5, yN, MN, Meta, v=246.22):
    """Leading-order (heavy eta, m_R^2 - m_I^2 = lam5 v^2) neutrino mass matrix of the
    scotogenic model: m_ij = lam5 v^2/(32 pi^2) sum_k yN_ki yN_kj M_k F(Meta^2, M_k^2),
    F(x, a) = d/dx [x/(x-a) ln(x/a)] = (x - a - a ln(x/a))/(x - a)^2."""
    yN = np.array(yN, dtype=complex)
    out = np.zeros((yN.shape[1], yN.shape[1]), dtype=complex)
    x = Meta ** 2
    for k, M in enumerate(np.atleast_1d(MN)):
        a = M ** 2
        F = (x - a - a * np.log(x / a)) / (x - a) ** 2
        out += lam5 * v ** 2 / (32 * np.pi ** 2) * M * F * np.outer(yN[k], yN[k])
    return out


V_EW = 246.22   # GeV, <H0> = v/sqrt(2)

# Warsaw-basis Wilson coefficients in Matchete's SMEFT_Warsaw model (the other keys of the
# matching conditions are shifts of renormalizable couplings: cH2, cH4, Yukawas, gauge)
DIM5 = {"cllHH"}
DIM6 = {"cG", "cGt", "cW", "cWt", "cHG", "cHGt", "cHW", "cHWt", "cHB", "cHBt", "cHWB", "cHWtB", "cH",
        "cHBox", "cHD", "ceH", "cuH", "cdH", "ceW", "ceB", "cuG", "cuW", "cuB", "cdG", "cdW", "cdB",
        "cHl1", "cHl3", "cHe", "cHq1", "cHq3", "cHu", "cHd", "cHud", "cll", "cqq1", "cqq3", "clq1",
        "clq3", "cee", "cuu", "cdd", "ceu", "ced", "cud1", "cud8", "cle", "clu", "cld", "cqe", "cqu1",
        "cqu8", "cqd1", "cqd8", "cduq", "cqqu", "cqqq", "cduu", "cledq", "cquqd1", "cquqd8",
        "clequ1", "clequ3"}


def install_copy(src, dst, force=False):
    """Copy Matchete to ``dst`` (the copy is the one loaded by the runs)."""
    import shutil
    src, dst = Path(src).expanduser().resolve(), Path(dst)
    if not (src / "Kernel" / "init.m").is_file() or not (src / "Models" / "SMEFT_Warsaw.m").is_file():
        raise FileNotFoundError(tr("{0} does not look like a Matchete installation (Kernel/init.m or Models/SMEFT_Warsaw.m is missing)", src))
    old = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not deleted).", dst))
        from ..workspace import old_name
        old = old_name(dst)
        dst.rename(old)
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    version = (dst / "version").read_text(encoding="utf-8").split()[0] if (dst / "version").is_file() else "?"
    return {"dir": str(dst), "renamed": str(old) if old else None, "version": version}


def check_formula(model, values):
    """Analytic prediction to compare with, from 'eft: {check: {...}}'. Only the scotogenic
    Weinberg operator for now:
      check: {formula: scotogenic, lambda5: <coupling>, yukawa: <coupling>, fermion: <field>, scalar: <field>}
    Returns (mass matrix in GeV, description) or None."""
    chk = (model.eft or {}).get("check")
    if not chk:
        return None
    if chk.get("formula") != "scotogenic":
        raise ValueError(tr("eft.check: unknown formula '{0}' (only 'scotogenic')", chk.get('formula')))
    nm = names(model)
    info = _prepare(model)
    lam5 = complex(values[nm[chk["lambda5"]]]).real
    y = values[nm[chk["yukawa"]]]
    MN = values[info[chk["fermion"]]["mass"]]
    Meta = values[info[chk["scalar"]]["mass"]]
    return scotogenic_weinberg(lam5, y, MN, Meta), "scotogenic one-loop formula, order v^2"


def proportional(a, b):
    """Best complex c with a ~ c b, and max|a - c b| / max|a|."""
    a, b = np.asarray(a).ravel(), np.asarray(b).ravel()
    c = np.vdot(b, a) / np.vdot(b, b)
    return c, float(np.max(np.abs(a - c * b)) / np.max(np.abs(a)))


def weinberg_matrix(values, name="cllHH", n=3):
    m = np.zeros((n, n), dtype=complex)
    found = False
    for (c, idx), v in values.items():
        if c == name and len(idx) == 2:
            m[idx[0] - 1, idx[1] - 1] = v
            found = True
    return m if found else None


def heavy_masses(model, values):
    """[(label, |mass|)] of the heavy fields at a point: the mass parameters of the Lagrangian that Matchete
    integrates out (``values`` as returned by ``point``), one entry per generation (N[1], N[2], ...)."""
    out = []
    for name, i in _prepare(model).items():
        ms = np.atleast_1d(values[i["mass"]])
        for k, m in enumerate(ms):
            out.append((name if len(ms) == 1 else f"{name}[{k + 1}]", abs(complex(m))))
    return out


def neutrino_observables(values, v=V_EW):
    """Light-neutrino masses and mixing from the Weinberg coefficient of a point: m_ν = -C_llHH v²
    at the matching scale (no running), brought to the mass basis by a Takagi factorization.

    The flavor indices are those of the model (charged-lepton mass basis, as for the LFV observables
    of the chain). Masses in ascending order a < b < c: normal ordering (1, 2, 3) = (a, b, c) when
    m_b² - m_a² < m_c² - m_b², else inverted ordering (3, 1, 2) = (a, b, c). Then, as usual,
    s13² = |U_e3|², s12² = |U_e2|²/(1 - s13²), s23² = |U_μ3|²/(1 - s13²), Δm²_21 = m2² - m1² and
    Δm²_3l = m3² - m1² (NO) or m3² - m2² (IO, negative). Masses in eV, Δm² in eV². Empty dict without
    a Weinberg coefficient."""
    from ..params import takagi
    W = weinberg_matrix(values)
    if W is None:
        return {}
    mnu = -W * v ** 2 * 1e9                        # eV
    if not np.any(np.abs(mnu) > 0):
        return {}
    U, m = takagi(mnu)
    order = np.argsort(m)
    m, U = np.asarray(m)[order], U[:, order]
    a, b, c = m
    normal = (b * b - a * a) < (c * c - b * b)
    lab = [0, 1, 2] if normal else [1, 2, 0]       # columns of (nu_1, nu_2, nu_3)
    m1, m2, m3 = m[lab[0]], m[lab[1]], m[lab[2]]
    A = np.abs(U[:, lab]) ** 2
    s13 = A[0, 2]
    out = {"mnu_1": m1, "mnu_2": m2, "mnu_3": m3, "dm2_21": m2 ** 2 - m1 ** 2,
           "dm2_3l": m3 ** 2 - (m1 if normal else m2) ** 2, "nu_ordering": 1.0 if normal else -1.0,
           "s2_13": s13}
    if s13 < 1:
        out["s2_12"] = A[0, 1] / (1 - s13)
        out["s2_23"] = A[1, 2] / (1 - s13)
    return {k: float(x) for k, x in out.items()}


def compare_singular(a, b):
    sa = np.sort(np.linalg.svd(a, compute_uv=False))
    sb = np.sort(np.linalg.svd(b, compute_uv=False))
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(sb > 0, sa / sb, np.nan)
    return sa, sb, ratio
