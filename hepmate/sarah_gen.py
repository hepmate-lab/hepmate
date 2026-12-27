"""Generator of SARAH model files (non-supersymmetric) from the YAML specification.

Produces <Model>.m, parameters.m, particles.m and (with a ``sarah.spheno`` block)
SPheno.m. Gauge groups, global symmetries, fields and Lagrangian come directly from
the YAML. The symmetry-breaking part (VEVs, gauge and matter mixing, Dirac spinors,
Goldstones, PDG codes) is built by :mod:`hepmate.ewsb` from the rule "states with
the same conserved quantum numbers mix". ``sarah.raw_ewsb`` overrides it with literal text.

Validated against two hand-made SARAH implementations (Scotogenic and DarkBS). Always
run ``hepmate sarah ... --run check`` before trusting a new class of model.
"""
import re
import re as re_mod
import shutil
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path

from .checks import canon
from .groups import irrep_weights, dim_of
from .sarah_gen_util import (short_plain, RESERVED, SARAH_BLOCK_LOCALS, FORTRAN_LOCAL, nplet_info, TENSOR_SUFFIX, _symbol, fname, cname, model_name, _esc, _ascii, frac,
                             sarah_rep, _comp_names, comp_entries, components, plain)
from .i18n import t as tr
from .split import for_sarah

STD_GAUGE = {("U1", None): ("B", "hypercharge", "g1", False),
             ("SU", 2): ("WB", "left", "g2", True),
             ("SU", 3): ("G", "color", "g3", False)}


# ----------------------------------------------------------------------------
# Gauge groups and global symmetries
# ----------------------------------------------------------------------------
def gauge_list(model):
    items = [(n, "SU", N) for n, N in model.su] + [(u, "U1", None) for u in model.u1]
    order = model.sarah.get("gauge_order")
    if order:
        by = {i[0]: i for i in items}
        if set(order) != set(by):
            raise ValueError(tr("sarah.gauge_order must list exactly the gauge groups"))
        items = [by[o] for o in order]
    else:
        items = [i for i in items if i[1] == "U1"] + sorted(
            [i for i in items if i[1] == "SU"], key=lambda i: i[2])
    out, used = [], set()
    y = model.electric.get("Y_of")
    for idx, (name, kind, n) in enumerate(items):
        std = STD_GAUGE.get((kind, n))
        if kind == "U1" and y and name != y:
            std = None                                   # an extra U(1): not the hypercharge
        boson, gname, coupling, expand = std or (name, name.lower(), f"g{idx + 1}", False)
        if boson in used:
            boson = name
        ov = (model.sarah.get("gauge", {}) or {}).get(name, {}) or {}
        boson = ov.get("boson", boson)
        used.add(boson)
        # SARAH names the indices of a group by the first three letters of its name (StringTake[name, 3]): a shorter
        # name filled the log with errors and made CheckModel[] and MakeSPheno[] last over an hour (12 Dec 2026,
        # U(1)_{B-L} named BL)
        if "name" in ov:
            gname = str(ov["name"])
            if len(gname) < 3:
                raise ValueError(tr("sarah.gauge.{0}.name = {1}: SARAH needs a group name of at least 3 characters "
                                    "(it names the indices by the first three)", name, gname))
        elif len(gname) < 3:
            gname += "grp"
        out.append({"name": name, "kind": kind, "N": n, "boson": boson,
                    "gname": gname, "coupling": ov.get("coupling", coupling),
                    "expand": bool(ov.get("expand", expand)),
                    "group": "U[1]" if kind == "U1" else f"SU[{n}]"})
    return out


def _global_decl(model):
    out = []
    for i, (gname, kind, n) in enumerate(model.globals, 1):
        if kind == "Z" and n == 2:
            out.append(f"Global[[{i}]] = {{Z[2], {gname}}};")
        elif kind == "U1":
            out.append(f"Global[[{i}]] = {{U[1], {gname}}};")
        else:
            raise NotImplementedError(tr("Global symmetry Z_{0} is not supported yet by the generator", n))
    return out


def _global_charge(model, f):
    ch = []
    for gname, kind, n in model.globals:
        q = f.glob[gname]
        ch.append(("1" if q % 2 == 0 else "-1") if kind == "Z" else str(q))
    return ch


# ----------------------------------------------------------------------------
# Main model file
# ----------------------------------------------------------------------------
def _field_row(model, f, groups, idx, kind):
    info = nplet_info(model, f)
    cols = [fname(f), str(f.gen), info["row"] if info else components(model, f)]
    names = [n for n, _ in model.su]
    for g in groups:
        if g["kind"] == "U1":
            cols.append(frac(f.charges[g["name"]]))
        else:
            i = names.index(g["name"])
            over = (f.sarah.get("rep", {}) or {}).get(g["name"])
            cols.append(str(over) if over is not None else sarah_rep(f.partitions[i], g["N"]))
    cols += _global_charge(model, f)
    return f"{kind}[[{idx}]] = {{{', '.join(cols)}}};"


def _written_fields(model, t):
    """Fields of a term with the conjugation as written in the YAML: a real multiplet with
    several components (e.g. a self-dual bidoublet) is still written with conj[] in SARAH."""
    out = []
    for (n, cj), raw in zip(t["fields"], t.get("raw", [None] * len(t["fields"]))):
        f = model.fields[n]
        if f.real and raw is not None and len(comp_names_of(model, f)) > 1:
            cj = str(raw).strip().endswith(("*", "†"))
        out.append((n, cj))
    return out


def comp_names_of(model, f):
    try:
        return _comp_names(components(model, f))
    except ValueError:
        return [fname(f)]


def sarah_order(model, t):
    """Position (0-based) of each YAML field of the term in the product written for SARAH
    (scalars first, then fermions, each in the YAML order)."""
    fl = t["fields"]
    sc = [i for i, (n, _) in enumerate(fl) if not model.fields[n].is_fermion]
    fe = [i for i, (n, _) in enumerate(fl) if model.fields[n].is_fermion]
    pos = {i: k for k, i in enumerate(sc + fe)}
    return [pos[i] for i in range(len(fl))]


def contraction_plan(model):
    """Explicit SU(2) contractions: {term index: {'links', 'var', 'expr', 'auto'}} and notes.

    Terms with a 'contraction' in the YAML use it. Terms without one get an automatic choice
    when several couplings share the same fields (several independent invariants) and the
    fields are doublets or tensor multiplets (d >= 4). Everything is checked numerically
    (invariance, non-vanishing, independence) before it is written.
    """
    model = for_sarah(model)
    from . import contractions as ct
    from collections import defaultdict
    out, notes, items = {}, [], []
    groups = defaultdict(list)
    for i, t in enumerate(model.declared):
        groups[canon(model, t["fields"])[0]].append(i)
    for key, idxs in groups.items():
        given = [i for i in idxs if model.declared[i].get("contraction")]
        missing = [i for i in idxs if not model.declared[i].get("contraction")]
        for i in given:
            t = model.declared[i]
            links = ct.parse(t["contraction"])
            ct.validate(model, _written_fields(model, t), links)
            out[i] = {"links": links, "auto": False}
        if missing and (len(idxs) > 1 or given):
            fields = _written_fields(model, model.declared[missing[0]])
            if any(ct.rank(model, model.fields[n]) is None for n, _ in fields):
                continue                          # e.g. triplets written by hand: left to SARAH
            # first choice: SARAH's own contraction of each term as written (e.g. H*.H.Phi*.Phi
            # and H*.Phi.Phi*.H), if those are independent of each other and of the given ones
            nat = [(model.declared[i]["coupling"], _written_fields(model, model.declared[i]),
                    ct.natural_links(model, _written_fields(model, model.declared[i]))) for i in missing]
            giv = [(model.declared[i]["coupling"], _written_fields(model, model.declared[i]), out[i]["links"])
                   for i in given]
            if all(l is not None for _, _, l in nat) and not ct.check_terms(model, giv + nat):
                continue
            basis = ct.auto_basis(model, fields, len(idxs))
            taken = [out[i]["links"] for i in given]
            free = [b for b in basis if b not in taken]
            for i, links in zip(missing, free):
                out[i] = {"links": links, "auto": True}
                notes.append(tr("{0}: contraction chosen automatically {1}", model.declared[i]['coupling'], ct.fmt(links)))
    for i, c in out.items():
        t = model.declared[i]
        fields = _written_fields(model, t)
        c["expr"] = ct.sarah_expr(model, fields, c["links"], sarah_order(model, t))
        c["var"] = "cont" + re.sub(r"[^A-Za-z0-9]", "", cname(model, t["coupling"]))
        items.append((t["coupling"], fields, c["links"]))
    problems = ct.check_terms(model, items) + ct.check_multiplets(model)
    return out, notes, problems


def lag_term(model, t, cont=None):
    fl = _written_fields(model, t)
    ordered = ([x for x in fl if not model.fields[x[0]].is_fermion] +
               [x for x in fl if model.fields[x[0]].is_fermion])
    flds = ".".join(f"conj[{fname(model.fields[n])}]" if cj else fname(model.fields[n])
                    for n, cj in ordered)
    fac = t["factor"].strip()
    pre = "" if fac == "1" else f"({fac}) "
    return f"{pre}{cname(model, t['coupling'])} {flds}" + (f" {cont['var']}" if cont else "")


def _lag_blocks(model, conts=None):
    conts = conts or {}
    hc, nohc = [], []
    for i, t in enumerate(model.declared):
        (hc if canon(model, t["fields"])[1] else nohc).append(lag_term(model, t, conts.get(i)))
    return hc, nohc


def plan(model):
    from .ewsb import build_plan
    return build_plan(for_sarah(model))


def warnings(model):
    """Things worth a look before running SARAH/SPheno on this model (strings, translated)."""
    from .limitations import doc_link
    out = []
    n = physical_goldstones(model)
    if n:
        out.append(tr("The VEVs break {0} global continuous symmetry(ies) of the Lagrangian spontaneously (a Majoron, an "
                      "axion, ...): {0} massless CP-odd state(s) at tree level besides the electroweak Goldstones. "
                      "SPheno's two-loop Higgs corrections give them a mass, so hepmate spheno turns them off "
                      "(SPHENOINPUT 7 = 1); a massless state makes SPheno's flavor observables unreliable, and "
                      "hepmate spheno checks the spectrum.", n)
                   + " [spheno.majoron] (" + doc_link("spheno.majoron") + ")")
    return out


def physical_goldstones(model):
    """Number of massless Goldstone bosons that no gauge boson eats: continuous phase symmetries of the declared
    Lagrangian (one phase per field, declared and accidental ones alike) broken by the VEVs, minus the broken gauge
    U(1)s (hypercharge and extra ones). 0 when it cannot be decided."""
    from sympy import Matrix
    from .ewsb import vev_fields, broken_extra_u1
    try:
        names = list(model.fields)
        idx = {n: i for i, n in enumerate(names)}
        rows = []
        for t in model.declared:
            r = [0] * len(names)
            for n, cj in t["fields"]:
                r[idx[n]] += -1 if cj else 1
            rows.append(r)
        vf = vev_fields(model)
        if not rows or not vf:
            return 0
        vrows = []
        for f in vf:
            r = [0] * len(names)
            r[idx[f.name]] = 1
            vrows.append(r)
        free = len(Matrix(rows).nullspace())
        left = len(Matrix(rows + vrows).nullspace())
        y = model.electric.get("Y_of")
        gauge = (1 if y and any(f.charges.get(y, 0) != 0 for f in vf) else 0) + len(broken_extra_u1(model))
        return max(0, free - left - gauge)
    except Exception:
        return 0


def notes(model):
    """What the generator changes for SARAH (strings, translated): fields split into generations."""
    from .split import notes as split_notes
    return split_notes(model)


def _no_zero_vev_in_a_vev_block(model, p):
    """A neutral field without a VEV that mixes with fields with a VEV (a second doublet in the Higgs basis, as in
    examples/zee.yaml) gets the VEV 0 in SARAH's VEVs, and SARAH then writes a literal 0 among the VEVs of its
    tadpole routines, which does not compile (11 Dec 2026: "OneLoopTadpoleshh(0,vvSM,..."). Such a field needs a VEV
    symbol set to zero and a parameter of its own tadpole equation: say so before SARAH runs."""
    with_vev = {re for c, v, im, re in p.vevs if v != "0"}
    for c, v, im, re in p.vevs:
        if v != "0" or im is None:         # a real component (the neutral one of dm7's 7-plet) works in SARAH
            continue
        for b in p.scalar_blocks:
            if re in b.states and with_vev & set(b.states):
                field = next((f for f in model.fields.values()
                              if re_mod.search(rf"(?<![A-Za-z0-9]){re_mod.escape(c)}(?![A-Za-z0-9])",
                                               str(f.sarah.get("components", "")))), None)
                name = field.name if field else c
                vev_fields = [f.name for f in model.fields.values() if "vev" in f.sarah]
                bilinear = next((cname(model, t["coupling"]) for t in model.declared
                                 if len(t["fields"]) == 2 and {n for n, _ in t["fields"]} & {name}
                                 and {n for n, _ in t["fields"]} & set(vev_fields)), None)
                raise ValueError(tr(
                    "{0} has no VEV but mixes with fields that have one ({1}): SARAH needs a VEV for it. Give it a "
                    "VEV (sarah: vev: {{neutral: ..., name: ...}}) set to 0 in parameters:, and put the parameter its "
                    "tadpole equation fixes in sarah.spheno.tadpoles, next to the others{2}.",
                    name, ", ".join(sorted(set(b.states) & with_vev)),
                    tr(" (here probably {0}, which then is not an input)", bilinear) if bilinear else ""))


def render_ewsb(model):
    model = for_sarah(model)
    if "raw_ewsb" in model.sarah:
        return str(model.sarah["raw_ewsb"]).rstrip() + "\n"
    p = plan(model)
    L = ["(* ---- Electroweak symmetry breaking ---- *)", ""]
    for n in p.notes:
        L.append(f"(* NOTE: {n} *)")
    L += ["DEFINITION[EWSB][GaugeSector] =", "{",
          f"  {{{{{', '.join(p.neutral_gauge)}}}, {{{', '.join(p.neutral_mass)}}}, ZZ}},",
          f"  {{{{{', '.join(p.charged_gauge)}}}, {{{', '.join(p.charged_mass)}}}, ZW}}", "};", ""]
    _no_zero_vev_in_a_vev_block(model, p)
    L += ["DEFINITION[EWSB][VEVs] =", "{"]
    L.append(",\n".join(
        f"  {{{c}, {{{v}, 1/Sqrt[2]}}, {{{im}, \\[ImaginaryI]/Sqrt[2]}}, {{{re}, 1/Sqrt[2]}}}}" if v != "0"
        else (f"  {{{c}, {{0, 0}}, {{0, 0}}, {{{re}, 1}}}}" if im is None      # real component
              else f"  {{{c}, {{0, 0}}, {{{im}, \\[ImaginaryI]/Sqrt[2]}}, {{{re}, 1/Sqrt[2]}}}}")
        for c, v, im, re in p.vevs))
    L += ["};", ""]
    ms = []
    for b in p.scalar_blocks:
        if b.matrix:
            ms.append(f"  {{{{{', '.join(b.states)}}}, {{{b.mass}, {b.matrix}}}}}")
    order = {"Fd": 0, "Fu": 1, "Fe": 2}
    fbs = sorted(p.fermion_blocks, key=lambda b: (b.kind != "dirac", order.get(b.dirac, 9)))
    for b in fbs:
        if not b.matrix:                       # one state: no entry in the matter sector
            continue
        if b.kind == "dirac":
            ms.append(f"  {{{{{{{', '.join(b.left)}}}, {{{', '.join(b.right)}}}}}, "
                      f"{{{{{b.mass}, {b.matrix}}}, {{{b.mass_r}, {b.matrix_r}}}}}}}")
        elif b.kind == "majorana":
            ms.append(f"  {{{{{', '.join(b.states)}}}, {{{b.mass}, {b.matrix}}}}}")
    L += ["DEFINITION[EWSB][MatterSector] =", "{", ",\n".join(ms), "};", ""]
    ds = []
    order = {"Fd": 0, "Fe": 1, "Fu": 2, "Fv": 3}
    for b in sorted(p.fermion_blocks, key=lambda b: order.get(b.dirac, 9)):
        if b.kind == "dirac":
            right = b.mass_r[5:-1] if b.mass_r.startswith("conj[") else f"conj[{b.mass_r}]"
            ds.append(f"  {b.dirac} -> {{{b.mass}, {right}}}")
        elif b.kind == "majorana":
            ds.append(f"  {b.dirac} -> {{{b.mass}, conj[{b.mass}]}}")
        elif b.kind == "massless":
            ds.append(f"  {b.dirac} -> {{{b.mass}, 0}}")
    L += ["DEFINITION[EWSB][DiracSpinors] =", "{", ",\n".join(ds), "};", ""]
    L += ["(* Dirac spinors in the gauge-eigenstate basis (as in SARAH's SM; need not be exhaustive) *)",
          "DEFINITION[EWSB][GaugeES] =", "{",
          ",\n".join(["  Fd1 -> {FdL, 0}", "  Fd2 -> {0, FdR}", "  Fu1 -> {Fu1, 0}",
                      "  Fu2 -> {0, Fu2}", "  Fe1 -> {Fe1, 0}", "  Fe2 -> {0, Fe2}"]),
          "};", ""]
    return "\n".join(L)


def render_model(model):
    model = for_sarah(model)
    name = model_name(model)
    groups = gauge_list(model)
    L = ["(* Generated by hepmate.sarah_gen: REVIEW before use *)",
         "Off[General::spell]", "",
         f'Model`Name = "{name}";',
         f'Model`NameLaTeX = "{_esc(_ascii(model.sarah.get("latex_name", model.name), name))}";',
         f'Model`Authors = "{_esc(_ascii(model.sarah.get("authors", "hepmate"), "hepmate"))}";',
         f'Model`Date = "{model.sarah.get("date", date.today().isoformat())}";', ""]
    if model.globals:
        L += ["(* Global symmetries *)"] + _global_decl(model) + [""]
    L += ["(* Gauge groups *)"]
    for i, g in enumerate(groups, 1):
        glob = ["1" if k == "Z" else "0" for _, k, _ in model.globals]
        row = [g["boson"], g["group"], g["gname"], g["coupling"], str(g["expand"])] + glob
        L.append(f"Gauge[[{i}]] = {{{', '.join(row)}}};")
    L += ["", "(* Matter fields: left-handed Weyl fermions *)"]
    for i, f in enumerate([f for f in model.fields.values() if f.is_fermion], 1):
        info = nplet_info(model, f)
        if info:
            L += info["code"]
        L.append(_field_row(model, f, groups, i, "FermionFields"))
    L += ["", "(* Scalar fields *)"]
    reals = []
    for i, f in enumerate([f for f in model.fields.values() if not f.is_fermion], 1):
        info = nplet_info(model, f)
        if info:
            L += info["code"]
            if info["real"]:
                reals.append(info["neutral"])
        elif f.real:
            # a real field that is not a large multiplet (a real singlet): SARAH treats it as complex unless it is
            # in RealScalars, and then (1/2) m^2 S.S is no mass term (11 Dec 2026, scalar singlet DM: the mass of s
            # was 0 in SARAH's code, "Vertex C[hh, conj[s], conj[s]] does not exist" and 0._dp=... in 2LPole)
            # the name of the field, as in SARAH's own SSDM (ScalarFields[[2]] = {S, 1, ss, ...}; RealScalars = {S})
            reals.append(fname(f))
        L.append(_field_row(model, f, groups, i, "ScalarFields"))
    if reals:
        L.append(f"RealScalars = {{{', '.join(reals)}}};")
    conts, notes, problems = contraction_plan(model)
    if problems:
        raise ValueError(tr("Wrong SU(2) contractions (SARAH is not generated): ") + "; ".join(problems))
    hc, nohc = _lag_blocks(model, conts)
    L += ["", "NameOfStates = {GaugeES, EWSB};", "",
          "(* ---- Before symmetry breaking ---- *)", "",
          "DEFINITION[GaugeES][LagrangianInput] =", "{",
          "  {LagHC,   {AddHC -> True}},", "  {LagNoHC, {AddHC -> False}}", "};", ""]
    if conts:
        from . import contractions as ct
        L.append("(* Explicit SU(2) contractions (checked numerically: invariant, non-zero, independent) *)")
        for i in sorted(conts):
            c = conts[i]
            tag = "automatic" if c["auto"] else "from the YAML"
            L.append(f"{c['var']} = {c['expr']};   (* {ct.fmt(c['links'])}, {tag} *)")
        L.append("")
    L.append("LagHC = -(" + (" +\n    ".join(hc) if hc else "0") + ");")
    L.append("LagNoHC = -(" + (" +\n    ".join(nohc) if nohc else "0") + ");")
    L += ["", render_ewsb(model)]
    return "\n".join(L)


# ----------------------------------------------------------------------------
# Extra (broken) U(1): couplings, kinetic mixing, Z-Z' mixing
# ----------------------------------------------------------------------------
def extra_u1_info(model):
    """Names for the case of exactly one extra broken U(1) (otherwise None)."""
    model = for_sarah(model)
    from .ewsb import broken_extra_u1
    extra = broken_extra_u1(model)
    if len(extra) != 1:
        return None
    g = {x["name"]: x for x in gauge_list(model)}
    gy, gx = g[model.electric["Y_of"]]["coupling"], g[extra[0]]["coupling"]
    a, b = gy[1:] if gy.startswith("g") else gy, gx[1:] if gx.startswith("g") else gx
    vf = [f for f in model.fields.values() if "vev" in f.sarah and f.charges[extra[0]] != 0]
    return {"u1": extra[0], "g": gx, "gy": gy, "kin": (f"g{a}{b}", f"g{b}{a}"),
            "vev_fields": vf, "boson": g[extra[0]]["boson"]}


# ----------------------------------------------------------------------------
# parameters.m
# ----------------------------------------------------------------------------
def _latex_default(coupling, sym):
    m = re.fullmatch(r"(lambda|mu|Lambda)_?(.*)", coupling)
    if m:
        greek = {"lambda": "\\lambda", "mu": "\\mu", "Lambda": "\\Lambda"}[m.group(1)]
        return greek + (f"_{{{m.group(2)}}}" if m.group(2) else "")
    return sym


def spheno_names():
    """Public names of SPheno's own modules (hepmate/data/spheno_names.txt), lower case: SARAH's Fortran declares
    the parameters by their OutputName next to them, so a parameter 'kappa' clashes with SPheno's function Kappa."""
    path = Path(__file__).with_name("data") / "spheno_names.txt"
    return {ln.strip().lower() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")}


def fortran_reserved(model):
    """Lower-case Fortran names SARAH generates for the masses of every mass eigenstate, and the public names of
    SPheno's modules (``spheno_names``).

    Fortran is case-insensitive: an OutputName 'mChi2' collides with 'Mchi2', the squared
    mass of a particle 'chi'. Parameter output names must avoid these.
    """
    model = for_sarah(model)
    p = plan(model)
    states = {"hh", "Ah", "Hp", "Hpm", "VZ", "VWp", "VP", "VG", "Fd", "Fu", "Fe", "Fv"}
    states |= set(p.neutral_mass)
    for b in p.scalar_blocks:
        states.add(b.mass)
    for b in p.fermion_blocks:
        states |= {b.dirac, b.mass}
    out = spheno_names() | FORTRAN_LOCAL
    for st in states:
        if st:
            out |= {("M" + st).lower(), ("M" + st + "2").lower()}
    return out


CHEP_LEN = 6          # SARAH's CalcHEP output cuts parameter names to 6 characters
_ABBREV = (("lambda", "lam"), ("epsilon", "eps"), ("kappa", "kap"), ("sigma", "sig"),
           ("gamma", "gam"), ("delta", "del"), ("alpha", "al"), ("theta", "th"),
           ("omega", "om"), ("beta", "bet"))


def _short(name, room):
    """``name`` shortened to ``room`` characters: Greek-letter stems abbreviated first,
    then the stem cut, keeping a trailing index (lambda1 -> lam1, kappaXY12 -> kap12)."""
    if len(name) <= room:
        return name
    for long, short in _ABBREV:
        if name.lower().startswith(long):
            name = name[:len(short)] + name[len(long):]
            break
    if len(name) <= room:
        return name
    m = re.match(r"(.*?)(\d*)$", name)
    stem, digits = m.group(1), m.group(2)
    return stem[:max(1, room - len(digits))] + digits


def _safe_output(name, reserved, used, suffix=0):
    """An output name that collides neither with SARAH's mass variables (Fortran is case
    insensitive) nor with other outputs, and survives the CalcHEP output unchanged: at most
    CHEP_LEN characters including the ``suffix`` characters that SARAH appends (matrix
    indices, e.g. Yn -> Yn11)."""
    room = CHEP_LEN - suffix
    base = _short(name, room)
    cand, k = base, 0
    while cand.lower() in reserved or cand.lower() in used:
        k += 1
        tag = "P" if k == 1 else f"P{k}"
        cand = base[:room - len(tag)] + tag
    used.add(cand.lower())
    return cand


def parameter_entries(model):
    """(entries, names whose base definition must be replaced)."""
    model = for_sarah(model)
    block = model.sarah.get("block", "BSMPAR")
    entries, seen, idx, override = [], set(), 1, set()
    try:
        tadpoles = set(_tadpole_params(model, model.sarah.get("spheno", {}) or {}))
    except ValueError:
        tadpoles = set()
    copts = model.sarah.get("couplings", {}) or {}
    reserved, used_out = fortran_reserved(model), set()
    used_idx = {int(o["lh_index"]) for o in copts.values() if o and "lh_index" in o}
    used_idx |= {int(f.sarah["vev"]["lh_index"]) for f in model.fields.values()
                 if "vev" in f.sarah and "lh_index" in f.sarah["vev"]}
    for t in model.declared:
        c = t["coupling"]
        sym = cname(model, c)
        if sym in seen:
            continue
        seen.add(sym)
        opt = copts.get(c, {}) or {}
        has_fermion = any(model.fields[n].is_fermion for n, _ in t["fields"])
        flavored = _is_flavored(model, t)
        real = bool(opt.get("real", not has_fermion))
        desc = opt.get("description") or _ascii(t.get("note") or c, c)
        latex = opt.get("latex", _latex_default(c, sym))
        parts = [f'Description -> "{_esc(desc)}"', f'LaTeX -> "{_esc(latex)}"']
        if real:
            parts.append("Real -> True")
        if flavored:
            parts.append(f"LesHouches -> {opt.get('block', plain(sym).upper())}")
        elif "lh_index" in opt:                    # explicit output index (e.g. to match a reference)
            parts.append(f"LesHouches -> {{{block}, {opt['lh_index']}}}")
        elif sym in tadpoles:
            pass                                   # fixed by the tadpole equations
        else:
            while idx in used_idx:
                idx += 1
            parts.append(f"LesHouches -> {{{block}, {idx}}}")
            idx += 1
        parts.append(f"OutputName -> {_safe_output(opt.get('output_name', short_plain(sym, 4 if flavored else 6)), reserved, used_out, 2 if flavored else 0)}")
        entries.append(f"  {{{sym}, {{{', '.join(parts)}}}}}")
    # VEVs other than the SM one
    for f in model.fields.values():
        v = f.sarah.get("vev")
        if v and v.get("name", "v") != "v":
            if "lh_index" in v:
                k = v["lh_index"]
            else:
                while idx in used_idx:
                    idx += 1
                k, idx = idx, idx + 1
            entries.append(f'  {{{v["name"]}, {{Description -> "VEV of {f.name}", '
                           f'LaTeX -> "{v["name"]}", OutputName -> {_safe_output(v["name"], reserved, used_out)}, '
                           f'LesHouches -> {{{block}, {k}}}}}}}')
    # mixing matrices of the new blocks
    p = plan(model)
    sm_mats = {"Vd", "Ud", "Vu", "Uu", "Ve", "Ue", "ZZ", "ZW", ""}
    for b in p.scalar_blocks + p.fermion_blocks:
        for m in (b.matrix, b.matrix_r):
            if m in sm_mats or m in seen:
                continue
            seen.add(m)
            if m == "Vv":
                entries.append('  {Vv, {Description -> "Neutrino-Mixing-Matrix"}}')
                continue
            kind = {"real-even": "Scalar", "real-odd": "Pseudo-Scalar", "complex": "Charged-Scalar"}.get(
                b.kind, "Fermion")
            desc = f"{kind}-Mixing-Matrix" if b.sm else f"Mixing matrix of {', '.join(dict.fromkeys(b.fields))}"
            if m == "UV":
                desc = "Neutrino-Mixing-Matrix"
            real = ", Real -> True" if b.kind.startswith("real") else ""
            lh = LH_MIX.get(m, m.upper() + "MIX")
            entries.append(f'  {{{m}, {{Description -> "{desc}"{real}, Value -> None, '
                           f'LesHouches -> {lh}, OutputName -> {_safe_output(m, reserved, used_out, 2)}}}}}')
    # SARAH's general parameters.m relates ZH/ZA to the angles alpha/beta: define them
    if any(b.mass in ("hh", "Ah") and b.n > 1 for b in p.scalar_blocks):
        entries.append('  {\\[Alpha], {Description -> "Scalar mixing angle"}}')
        entries.append('  {\\[Beta], {Description -> "Pseudo Scalar mixing angle", '
                       'DependenceSPheno -> ArcSin[Abs[ZH[1,2]]]}}')
    # extra broken U(1): gauge coupling, kinetic mixing, second Weinberg angle, ZZ
    x = extra_u1_info(model)
    if x:
        k1, k2 = x["kin"]
        entries.append(f'  {{{x["g"]}, {{LaTeX -> "{x["g"]}", LesHouches -> {{GAUGE, 4}}, OutputName -> {x["g"]}}}}}')
        entries.append(f'  {{{k1}, {{LaTeX -> "{k1}", LesHouches -> {{GAUGE, 10}}, OutputName -> {k1}}}}}')
        entries.append(f'  {{{k2}, {{LaTeX -> "{k2}", LesHouches -> {{GAUGE, 11}}, OutputName -> {k2}}}}}')
        entries.append('  {ThetaWp, {LaTeX -> "{\\\\Theta\'}_W", Real -> True, '
                       'DependenceSPheno -> ArcCos[Abs[ZZ[3,3]]], OutputName -> TWp, '
                       'LesHouches -> {ANGLES, 10}}}')
        entries.append('  {ZZ, {Description -> "Photon-Z Mixing Matrix", Dependence -> '
                       '{{Cos[ThetaW], -Sin[ThetaW] Cos[ThetaWp], Sin[ThetaW] Sin[ThetaWp]}, '
                       '{Sin[ThetaW], Cos[ThetaW] Cos[ThetaWp], -Cos[ThetaW] Sin[ThetaWp]}, '
                       '{0, Sin[ThetaWp], Cos[ThetaWp]}}}}')
        override.add("ZZ")
    elif p.broken_extra_u1:
        entries.append('  (* several extra U(1)s are broken: add ThetaWp-like angles and ZZ by hand *)')
    # gauge couplings that SARAH's SM parameters.m does not define
    gopt = model.sarah.get("gauge", {}) or {}
    y = model.electric.get("Y_of")
    for g in gauge_list(model):
        c = g["coupling"]
        if c in ("g1", "g2", "g3") or (x and c == x["g"]) or c in seen:
            continue
        seen.add(c)
        o = gopt.get(g["name"], {}) or {}
        parts = ['Description -> "Hypercharge-Coupling"'] if g["name"] == y else []
        parts += ["Real -> True", f'LaTeX -> "{_esc(o.get("latex", c))}"']
        if "lh_index" in o:
            parts.append(f"LesHouches -> {{{block}, {o['lh_index']}}}")
        else:
            while idx in used_idx:
                idx += 1
            parts.append(f"LesHouches -> {{{block}, {idx}}}")
            idx += 1
        parts.append(f"OutputName -> {_safe_output(plain(c), reserved, used_out)}")
        entries.append(f"  {{{c}, {{{', '.join(parts)}}}}}")
    d = diagonal_su2(model)
    if d:
        a, b = d["couplings"]
        entries.append('  {g2, {Description -> "Left-Coupling", Dependence -> None, '
                       'DependenceNum -> e*Csc[ThetaW], DependenceOptional -> e*Csc[ThetaW], '
                       f'DependenceSPheno -> {a}*{b}/Sqrt[{a}^2+{b}^2], Real -> True, '
                       'LesHouches -> {gauge, 2}, LaTeX -> "g_2", OutputName -> g2}}')
        h = _sm_higgs_vev(model)
        entries.append(f'  {{{h}, {{Description -> "EW-VEV", DependenceNum -> '
                       f'2*Mass[VWp]*Sqrt[{a}^2+{b}^2]/({a}*{b}), DependenceSPheno -> None, '
                       f'OutputName -> {h}}}}}')
        entries.append('  {ZZ, {Description -> "Extended Photon-Z Mixing Matrix", Real -> False, OutputName -> zz}}')
        entries.append('  {ZW, {Description -> "Extended W Mixing Matrix", Real -> False, OutputName -> zw}}')
        override |= {"g2", h, "ZZ", "ZW"}
    else:
        w = ew_vev_weights(model)
        h = _sm_higgs_vev(model)
        if len(w) > 1 and w[0][0] == h:
            # several VEVs break SU(2)_L: m_W^2 = g2^2 (v^2 + sum c_i v_i^2)/4, not the SM v = 2 m_W/g2
            entries.append(f'  {{{h}, {{Description -> "EW-VEV", DependenceNum -> '
                           f'Sqrt[4*Mass[VWp]^2/g2^2 - ({_weighted_squares(w[1:])})], '
                           f'DependenceSPheno -> None, OutputName -> {"vvSM" if h == "v" else h}}}}}')
            override.add(h)
    return entries, override


def diagonal_su2(model):
    """SU(2)_1 x SU(2)_2 -> SU(2)_L: the two factors and couplings (SARAH order), or None."""
    model = for_sarah(model)
    from .ewsb import su2l_factors
    fac = su2l_factors(model)
    if len(fac) < 2:
        return None
    if len(fac) > 2:
        raise NotImplementedError("More than two SU(2) factors breaking to SU(2)_L are not supported yet")
    g = {x["name"]: x for x in gauge_list(model)}
    order = [x["name"] for x in gauge_list(model)]
    fac = sorted(fac, key=order.index)
    return {"factors": fac, "couplings": [g[f]["coupling"] for f in fac], "bosons": [g[f]["boson"] for f in fac]}


def ew_vev_weights(model):
    """[(VEV name, c)] of the fields whose VEV breaks SU(2)_L x U(1)_Y, with m_W^2 = g2^2/4 sum_i c_i v_i^2.

    c = 2 [T(T+1) - T3^2] of the neutral component (T3 = -Y), for complex fields written as (v + ...)/Sqrt[2]:
    1 for a Y = 1/2 doublet, 2 for a Y = 1 triplet. The SM Higgs comes first. Fields that are reducible under
    SU(2)_L (bidoublets, see diagonal_su2) and real fields are left out.
    """
    from .ewsb import _su2_dim, _sm_higgs
    y = model.electric.get("Y_of")
    h = _sm_higgs(model)
    out = []
    for f in model.fields.values():
        if "vev" not in f.sarah or f.real:
            continue
        d = _su2_dim(model, f)
        if d < 2:
            continue
        T = Fraction(d - 1, 2)
        t3 = -f.charges.get(y, Fraction(0))
        c = 2 * (T * (T + 1) - t3 * t3)
        if c:
            out.append((f.sarah["vev"].get("name", "v"), c, f.name == h))
    out.sort(key=lambda x: not x[2])
    return [(n, c) for n, c, _ in out]


def _weighted_squares(pairs, fmt=str):
    return " + ".join((f"{frac(c)}*" if c != 1 else "") + f"{fmt(n)}^2" for n, c in pairs)


def _sm_higgs_vev(model):
    from .ewsb import _sm_higgs
    h = _sm_higgs(model)
    return model.fields[h].sarah["vev"].get("name", "v") if h else "v"


def dropped_base_entries(model):
    """Entries of SARAH's SM files that must go: they would clash with the model's own
    (SARAH identifies the SM couplings and particles by their Description)."""
    model = for_sarah(model)
    drop = {"parameters": set(), "particles_EWSB": set()}
    y = model.electric.get("Y_of")
    gy = next((g["coupling"] for g in gauge_list(model) if g["name"] == y), "g1")
    if gy != "g1":
        drop["parameters"].add("g1")                # another 'Hypercharge-Coupling'
    if any(b.mass == "Hpm" and b.n > 1 for b in plan(model).scalar_blocks):
        drop["particles_EWSB"].add("Hp")            # another 'Charged Higgs'
    return drop


LH_MIX = {"ZH": "SCALARMIX", "ZA": "PSEUDOSCALARMIX", "ZP": "CHARGEMIX", "UV": "UVMIX"}


def render_parameters(model):
    model = for_sarah(model)
    entries, _ = parameter_entries(model)
    return "ParameterDefinitions = {\n" + ",\n".join(e for e in entries if not e.strip().startswith("(*")) + "\n};\n"


# ----------------------------------------------------------------------------
# particles.m
# ----------------------------------------------------------------------------
SM_PDG = {"Fd": [1, 3, 5], "Fu": [2, 4, 6], "Fe": [11, 13, 15], "Fv": [12, 14, 16]}
SM_PDG_IX = {"Fd": -110890200, "Fu": 110100400, "Fe": -110000600, "Fv": -110000000}
SM_DESC = {"Fd": "Down-Quarks", "Fu": "Up-Quarks", "Fe": "Leptons", "Fv": "Neutrinos"}


def _extend(codes, n, step=2):
    out = list(codes)
    while len(out) < n:
        out.append(out[-1] + step)
    return out[:n]


# the highest code a block of SM fermions keeps when it has more than three states: the fourth generation (b' 7,
# t' 8, tau' 17, nu' 18) and, for leptons, 19 and 20 (not assigned by the PDG). Beyond that, +2 would reach the
# codes of other particles (10 Dec 2026, singlet Majoron: the sixth neutrino got 22, the photon); the next states
# take 8000000 + the codes of the three generations (8000012, 8000014, ...), as in tests/data/reference/seesaw3split
SM_PDG_MAX = {"Fd": 7, "Fu": 8, "Fe": 19, "Fv": 20}


def _extend_sm(dirac, n):
    out = [c for c in _extend(SM_PDG[dirac], n) if c <= SM_PDG_MAX[dirac]]
    k = 0
    while len(out) < n:
        out.append(8000000 + SM_PDG[dirac][0] + 2 * k)
        k += 1
    return out


def bsm_states(model):
    """Mass eigenstates worth reporting, with PDG codes.

    Each item: name, pdg (list), kind ('scalar' | 'fermion' | 'sm'), charge, desc, field,
    dirac (fermions), show_from (index from which the PDG codes are new; SM blocks).
    """
    model = for_sarah(model)
    p = plan(model)
    over = model.sarah.get("pdg", {}) or {}
    pdg_s, pdg_f, pdg_d = 1001, 1012, 9000001
    out = []
    for b in p.scalar_blocks:
        if b.mass == "hh":
            out.append({"name": "hh", "pdg": over.get("hh", _extend([25, 35], b.n, 10)), "kind": "sm",
                        "charge": Fraction(0), "desc": "Higgs", "field": b.fields[0], "show_from": 0})
        elif b.sm:
            if b.n == 1 and b.kind == "real-even":
                out.append({"name": b.mass, "pdg": [25], "kind": "sm", "charge": Fraction(0),
                            "desc": "Higgs", "field": b.fields[0], "show_from": 0})
            continue
        else:
            n = b.n
            pdg = list(over.get(b.mass, list(range(pdg_s, pdg_s + n))))
            pdg_s += n
            kind = {"real-even": "CP-even neutral scalar", "real-odd": "CP-odd neutral scalar"}.get(
                b.kind, "Charged scalar" if b.Q != 0 else "Neutral complex scalar")
            out.append({"name": b.mass, "pdg": pdg, "kind": "scalar", "charge": b.Q,
                        "desc": f"{kind} of {', '.join(dict.fromkeys(b.fields))}", "field": b.fields[0]})
    for b in p.fermion_blocks:
        if b.sm:
            if b.dirac in SM_PDG and b.n > 3:
                out.append({"name": b.dirac, "pdg": over.get(b.dirac, _extend_sm(b.dirac, b.n)),
                            "kind": "sm", "charge": b.Q, "desc": SM_DESC[b.dirac], "field": b.fields[0],
                            "show_from": 3})
            continue
        if b.kind == "majorana":
            pdg = list(over.get(b.mass, [pdg_f + 2 * i for i in range(b.n)]))
            pdg_f += 2 * b.n
            desc = f"Majorana fermions from {', '.join(dict.fromkeys(b.fields))}"
        else:
            pdg = list(over.get(b.dirac, list(range(pdg_d, pdg_d + b.n))))
            pdg_d += b.n
            desc = f"Dirac fermions from {', '.join(dict.fromkeys(b.fields))}"
        out.append({"name": b.mass, "pdg": pdg, "kind": "fermion", "charge": b.Q, "desc": desc,
                    "field": b.fields[0], "dirac": b.dirac})
    order = list(model.fields)                       # report in the order of the YAML fields
    return sorted(out, key=lambda st: (st["kind"] != "sm", order.index(st["field"])))


def particle_entries(model):
    """{'GaugeES', 'EWSB', 'Weyl': [entries], 'override': set of base entries to replace}."""
    model = for_sarah(model)
    p = plan(model)
    gauge_es, ewsb, weyl, override = [], [], [], set()
    for f in model.fields.values():
        for c in _comp_names(components(model, f)):
            if f.is_fermion:
                weyl.append(f'  {{{c}, {{LaTeX -> "{c}"}}}}')
            else:
                gauge_es.append(f'  {{{c}, {{PDG -> {{0}}, Width -> 0, Mass -> Automatic, '
                                f'LaTeX -> "{c}", OutputName -> "{c}"}}}}')
        weyl.append(f'  {{{fname(f)}, {{LaTeX -> "{fname(f)}"}}}}')
    for g in gauge_list(model):
        if g["boson"] not in ("B", "WB", "G"):     # gauge bosons absent from SARAH's SM
            gauge_es.append(f'  {{V{g["boson"]}, {{Description -> "{g["boson"]}-Boson"}}}}')
            gauge_es.append(f'  {{g{g["boson"]}, {{Description -> "{g["boson"]}-Ghost"}}}}')
    for b in p.fermion_blocks:
        if b.kind in ("majorana", "dirac") and (b.matrix or b.sm):
            for w in ([b.mass] + ([b.mass_r] if b.kind == "dirac" else [])):
                if not b.sm or w in ("VL", "VR"):
                    weyl.append(f'  {{{w}, {{LaTeX -> "{w}"}}}}')
    # scalar mixing blocks of the SM Higgs and their Goldstones
    over = model.sarah.get("pdg", {}) or {}
    n_gold = len(p.neutral_mass) - 1
    n_gold_c = len([m for m in p.charged_mass if not m.startswith("conj[")])
    for b in p.scalar_blocks:
        if b.mass == "Ah" and b.n > 1:
            zeros = ", ".join(["0"] * b.n)
            if b.n == n_gold:
                ewsb.append(f'  {{Ah, {{Description -> "Pseudo-Scalar Higgs", PDG -> {{{zeros}}}, '
                            f'PDG.IX -> {{{zeros}}}, Mass -> {{{zeros}}}, Width -> {{{zeros}}}}}}}')
            else:
                pdg = [str(x) for x in over.get("Ah", [0] * n_gold + [36 + 10 * i for i in range(b.n - n_gold)])]
                mass = ["0"] * n_gold + ["LesHouches"] * (b.n - n_gold)
                ewsb.append(f'  {{Ah, {{Description -> "Pseudo-Scalar Higgs", PDG -> {{{", ".join(pdg)}}}, '
                            f'Mass -> {{{", ".join(mass)}}}, Width -> {{{", ".join(["0"] * n_gold + ["Automatic"] * (b.n - n_gold))}}}}}}}')
            override.add("Ah")
        if b.mass == "Hpm" and b.n > 1:
            pdg = [str(x) for x in over.get("Hpm", [0] * n_gold_c + [37 + 10 * i for i in range(b.n - n_gold_c)])]
            mass = ["0"] * n_gold_c + ["LesHouches"] * (b.n - n_gold_c)
            ewsb.append(f'  {{Hpm, {{Description -> "Charged Higgs", PDG -> {{{", ".join(pdg)}}}, '
                        f'Mass -> {{{", ".join(mass)}}}, ElectricCharge -> {frac(b.Q)}, '
                        f'LaTeX -> {{"H^-","H^+"}}, OutputName -> {{"Hm","Hp"}}}}}}')
    for v, g in p.goldstones.items():
        if v in ("VZ", "VWp"):
            desc = {"VZ": "Z-Boson", "VWp": "W+ - Boson"}[v]
            ewsb.append(f'  {{{v}, {{Description -> "{desc}", Goldstone -> {g}}}}}')
            override.add(v)
    for v in p.neutral_mass[2:]:                    # heavy neutral gauge bosons: VZp, VZpp, ...
        primes = "'" * (len(v) - 2)
        opts = [f'Description -> "Z{primes}-Boson"']
        if v in p.goldstones:
            opts.append(f"Goldstone -> {p.goldstones[v]}")
        if v in over:                               # otherwise SARAH's defaults for "Z'-Boson"
            opts.append(f"PDG -> {{{', '.join(map(str, over[v]))}}}")
        ewsb.append(f"  {{{v}, {{{', '.join(opts)}}}}}")
        ewsb.append(f'  {{g{v[1:]}, {{Description -> "Z{primes}-Ghost"}}}}')
    heavy_w = [m for m in p.charged_mass if not m.startswith("conj[")][1:]
    for v in heavy_w:                               # heavy charged gauge bosons: VWpp, VWppp, ...
        primes = "'" * (len(v) - 3)
        opts = [f'Description -> "W{primes}+ - Boson"']
        if v in p.goldstones:
            opts.append(f"Goldstone -> {p.goldstones[v]}")
        if v in over:
            opts.append(f"PDG -> {{{', '.join(map(str, over[v]))}}}")
        opts += ["Mass -> LesHouches", "ElectricCharge -> 1", "Width -> Automatic",
                 f'LaTeX -> {{"{{W{primes}}}^+","{{W{primes}}}^-"}}', f'OutputName -> {{"{v[1:]}","Wm{"p" * len(primes)}"}}']
        ewsb.append(f"  {{{v}, {{{', '.join(opts)}}}}}")
        # OutputNames enter SPheno's coupling names (Fortran, case-insensitive): 'gWppC' would
        # give cplcgAgWppCVWp = cplcgAgWppcVWp. As SARAH's 'gWC' for gWpC, use 'gW<p..>m'.
        for gname, oname, q, desc in ((f"g{v[1:]}", f"g{v[1:]}", 1, "Positive"),
                                      (f"g{v[1:]}C", "gW" + "p" * len(primes) + "m", -1, "Negative")):
            ewsb.append(f'  {{{gname}, {{Description -> "{desc} W{primes}+ - Boson Ghost", PDG -> {{0}}, '
                        f'Mass -> Mass[{v}], ElectricCharge -> {q}, OutputName -> "{oname}"}}}}')
    used_out_names = set()
    for st in bsm_states(model):
        pdg = ", ".join(map(str, st["pdg"]))
        if st["kind"] == "sm":
            if st["name"] == "hh" and len(st["pdg"]) > 1:
                ix = ", ".join(str(101000001 + i) for i in range(len(st["pdg"])))
                ewsb.append(f'  {{hh, {{Description -> "Higgs", PDG -> {{{pdg}}}, PDG.IX -> {{{ix}}}}}}}')
                override.add("hh")
            elif st["name"] in SM_PDG:
                base = SM_PDG_IX[st["name"]]
                sgn = -1 if base < 0 else 1
                ix = ", ".join(str(sgn * (abs(base) + i + 1)) for i in range(len(st["pdg"])))
                extra = ", Mass -> LesHouches" if st["name"] == "Fv" else ""   # heavy neutral leptons
                ewsb.append(f'  {{{st["name"]}, {{Description -> "{st["desc"]}", PDG -> {{{pdg}}}, '
                            f'PDG.IX -> {{{ix}}}{extra}}}}}')
                override.add(st["name"])
            continue
        if st["kind"] == "fermion":
            name = st["dirac"]
            fs = model.fields[st["field"]].sarah
            out_name = fs.get("dirac_output", name)
            if out_name in used_out_names:         # same field option for several blocks (triplet)
                out_name = name
            used_out_names.add(out_name)
            latex = _esc(fs.get("dirac_latex", "\\chi" if name == "Chi" else name))
        else:
            name = out_name = latex = st["name"]
        ewsb.append(f'  {{{name}, {{Description -> "{st["desc"]}", PDG -> {{{pdg}}}, '
                    f'Mass -> LesHouches, ElectricCharge -> {frac(st["charge"])}, '
                    f'LaTeX -> "{latex}", OutputName -> "{out_name}"}}}}')
    return {"GaugeES": gauge_es, "EWSB": ewsb, "Weyl": weyl, "override": override}


def render_particles(model):
    model = for_sarah(model)
    e = particle_entries(model)
    clean = lambda xs: [x for x in xs if not x.strip().startswith("(*")]
    return ("ParticleDefinitions[GaugeES] = {\n" + ",\n".join(clean(e["GaugeES"])) + "\n};\n\n"
            "ParticleDefinitions[EWSB] = {\n" + ",\n".join(clean(e["EWSB"])) + "\n};\n\n"
            "WeylFermionAndIndermediate = {\n" + ",\n".join(clean(e["Weyl"])) + "\n};\n")


# ----------------------------------------------------------------------------
# SPheno.m (low-scale version, as for non-supersymmetric models)
# ----------------------------------------------------------------------------
SM_MATCHED = {"Yu": "YuSM", "Yd": "YdSM", "Ye": "YeSM"}


def _mnum(x):
    """Python number -> Mathematica literal (8e-11 -> 8*^-11)."""
    s = repr(float(x))
    if "e" in s:
        mant, exp = s.split("e")
        mant = mant[:-2] if mant.endswith(".0") else mant
        return f"{mant}*^{int(exp)}"
    return s[:-2] if s.endswith(".0") else s


def _is_flavored(model, t):
    return any(model.fields[n].is_fermion and model.fields[n].gen > 1 for n, _ in t["fields"])


def _tadpole_params(model, cfg):
    """One parameter per VEV: the coefficient of |field|^2 of each field with a VEV."""
    if "tadpoles" in cfg:
        return [cname(model, c) for c in cfg["tadpoles"]]
    out = []
    for f in model.fields.values():
        if "vev" not in f.sarah:
            continue
        for t in model.declared:
            fl = _written_fields(model, t)
            if len(fl) == 2 and fl[0][0] == fl[1][0] == f.name and fl[0][1] != fl[1][1]:
                out.append(cname(model, t["coupling"]))
                break
        else:
            raise ValueError(f"Cannot infer the tadpole parameter for {f.name}: set sarah.spheno.tadpoles "
                             "(the coupling of its |field|^2 term)")
    if not out:
        raise ValueError("No field with a VEV: set sarah.spheno.tadpoles")
    return out


def spheno_info(model):
    """Names used by SPheno.m (also by the runners): inputs, matrices, tadpoles, decays."""
    model = for_sarah(model)
    cfg = model.sarah.get("spheno", {}) or {}
    tad = _tadpole_params(model, cfg)
    by_name = {}
    for t in model.declared:
        by_name.setdefault(cname(model, t["coupling"]), t)
    matched = dict(SM_MATCHED)
    matched.update(cfg.get("sm_matched", {}) or {})
    x = extra_u1_info(model)
    gauge_syms = {g["coupling"] for g in gauge_list(model)}
    vev_syms = {f.sarah["vev"].get("name", "v") for f in model.fields.values() if "vev" in f.sarah}

    def resolve(name):
        if name in ("MZp", "TanBeta"):
            return name
        if name in gauge_syms or name in vev_syms:
            return name
        return cname(model, name)

    if "minpar" in cfg:
        mp = cfg["minpar"]
        pairs = sorted(((int(k), resolve(v)) for k, v in mp.items()) if isinstance(mp, dict)
                       else ((i, resolve(v)) for i, v in enumerate(mp, 1)))
    else:
        cand = [(n, t) for n, t in by_name.items()
                if not _is_flavored(model, t) and n not in tad and n not in matched]
        # quartics first, then bilinears; couplings of fields split into generations for SARAH
        # (hepmate.split) last, so that the indices of the others are those of the original model
        split = {c for c, o in (model.sarah.get("couplings", {}) or {}).items() if (o or {}).get("_split")}
        cand.sort(key=lambda nt: (nt[1]["coupling"] in split, -len(nt[1]["fields"])))
        names = [n for n, _ in cand]
        if x:
            names.append(x["g"])
            names.append("MZp" if len(x["vev_fields"]) == 1 else None)
            if len(x["vev_fields"]) != 1:
                names.pop()
                names += [f.sarah["vev"]["name"] for f in x["vev_fields"]]
        # VEVs other than the SM Higgs one and those traded for M_Z' are inputs too
        from .ewsb import _sm_higgs
        h = _sm_higgs(model)
        xv = {f.name for f in (x["vev_fields"] if x else [])}
        names += [f.sarah["vev"]["name"] for f in model.fields.values()
                  if "vev" in f.sarah and f.name != h and f.name not in xv and f.sarah["vev"].get("name")
                  and f.sarah["vev"]["name"] not in names and f.sarah["vev"]["name"] not in tad]
        pairs = list(enumerate(names, 1))
    matrices = [n for n, t in by_name.items() if _is_flavored(model, t) and n not in matched]
    sm = [(n, m) for n, m in matched.items() if n in by_name]
    decays = cfg.get("decays")
    if decays is None:
        p = plan(model)
        decays = ["Fu", "Fe", "Fd", "Fv", "VZ", "VWp", "hh"] + [v for v in p.neutral_mass[2:]]
        # a CP-odd or charged block with physical states besides the Goldstones (a second doublet, an axion, a
        # Majoron): SARAH's HiggsBounds output needs their widths (gTAh, gTHpm), so they decay too (10 Dec 2026:
        # "Function 'gtah' has no IMPLICIT type" in the singlet Majoron model)
        eaten = {"Ah": len(p.neutral_mass) - 1,         # the massive neutral vectors (VZ, VZp, ...), not VP
                 "Hpm": sum(1 for g in p.goldstones.values() if g.startswith("Hpm["))}
        for b in p.scalar_blocks:
            if b.mass in eaten and len(b.states) > eaten[b.mass]:
                decays.append(b.mass)
        for st in bsm_states(model):
            if st["kind"] == "fermion":
                decays.append(st["dirac"])
            elif st["kind"] == "scalar":
                decays.append(st["name"])
    return {"cfg": cfg, "tadpoles": tad, "minpar": pairs, "matrices": matrices, "sm_matched": sm,
            "decays": list(dict.fromkeys(decays)), "extra": x}


def _input_symbol(sym):
    return "MZpMass" if sym == "MZp" else plain(sym) + "Input"


def _doublet_vevs(model):
    """Names of the VEVs of the Y = 1/2 doublets of SU(2)_L, the SM Higgs first."""
    from .ewsb import _su2_dim, _sm_higgs
    y = model.electric.get("Y_of")
    h = _sm_higgs(model)
    fs = [f for f in model.fields.values() if "vev" in f.sarah and _su2_dim(model, f) == 2
          and f.charges.get(y) == Fraction(1, 2)]
    fs.sort(key=lambda f: f.name != h)
    return [f.sarah["vev"].get("name", "v") for f in fs]


def _yukawa_doublet(model, coupling, vevs):
    """VEV name of the doublet (one of vevs) in the Lagrangian term of the coupling, or None."""
    names = [f.name for f in model.fields.values() if "vev" in f.sarah and f.sarah["vev"].get("name", "v") in vevs]
    for t in model.declared:
        if cname(model, t["coupling"]) != coupling:
            continue
        hs = {f for f, _ in t["fields"] if f in names}
        if len(hs) == 1:
            return model.fields[hs.pop()].sarah["vev"].get("name", "v")
    return None


def sarah_symbols(model):
    """The names the model gives SARAH (fields, components, VEVs and their parts, mass states, mixing matrices, Dirac
    spinors, couplings, extra gauge bosons): checked in Mathematica against its own symbols before Start[]
    (11 Dec 2026: a triplet named Dt, the total derivative, broke SARAH)."""
    model = for_sarah(model)
    out = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            out.update(re.findall(r"(?<![A-Za-z0-9`\\[])[A-Za-z][A-Za-z0-9]*(?![\\]])", v))

    for f in model.fields.values():
        out.add(fname(f))
        # symbols only: OutputName and LaTeX strings (dirac_output, latex, ...) and representations are not
        walk({k: v for k, v in f.sarah.items()
              if k in ("components", "vev", "inert", "mass_state", "mass_state_right", "mixing", "mixing_right",
                       "dirac")})
    for t in model.declared:
        out.add(cname(model, t["coupling"]))
    walk({k: (v or {}).get(k2) for k, v in ((model.sarah.get("gauge") or {}).items()) for k2 in ("boson", "name", "coupling")})
    return sorted(out - {"conj", "Sqrt", "I"})


def block_local_names(model):
    """The names the model gives SARAH that SARAH localizes with Block[] while it computes the vertices
    (SARAH_BLOCK_LOCALS): sorted, empty when there are none."""
    try:
        names = set(sarah_symbols(model))
    except (ValueError, KeyError):
        return []
    return sorted(names & SARAH_BLOCK_LOCALS)


def render_spheno(model):
    model = for_sarah(model)
    from .ewsb import _su2_dim
    info = spheno_info(model)
    cfg, x = info["cfg"], info["extra"]
    d = diagonal_su2(model)
    inputs = {n for _, n in info["minpar"]}
    L = ["(* Generated by hepmate.sarah_gen: REVIEW before use *)", "",
         "OnlyLowEnergySPheno = True;", ""]
    if not cfg.get("loop_decays"):
        # SARAH writes the one-loop decays by default and SPheno computes them (SPhenoInput 16 = 1), but HEPmate reads
        # the tree-level DECAY blocks only (DECAY1L is skipped). The code took time in SARAH, and broke it for a
        # real scalar ("Vertex C[hh, conj[s], conj[s]] does not exist", singlet DM, 11 Dec 2026) and SPheno for
        # SeesawIIIauto (division by zero). SARAH reads this after MakeSPheno's IncludeLoopDecays.
        L += ["(* no one-loop decays (HEPmate reads the tree-level ones; sarah.spheno.loop_decays: true keeps them) *)",
              "SA`AddOneLoopDecay = False;", ""]
    if d:
        L += ["(* g2 = gH1 gH2/Sqrt[gH1^2+gH2^2] is not a parameter of the Lagrangian, but SARAH's SM",
              "   routines (DeltaVB) need a Fortran variable for the 'Left-Coupling' *)",
              "AdditionalVariablesSPheno = {g2};", ""]
    L.append("MINPAR = {" + ", ".join(f"{{{i}, {_input_symbol(n)}}}" for i, n in info["minpar"]) + "};")
    L.append("")
    L.append("ParametersToSolveTadpoles = {" + ", ".join(info["tadpoles"]) + "};")
    L.append("")
    bl = []
    for _, n in info["minpar"]:
        if n == "TanBeta":
            continue                                   # used in the matching conditions
        if n == "MZp":
            if x:
                if len(x["vev_fields"]) != 1:
                    raise ValueError("MZp needs exactly one field with a VEV charged under the extra U(1)")
                f = x["vev_fields"][0]
                q = abs(f.charges[x["u1"]])
                qs = frac(q)
                bl.append(f"  {{{f.sarah['vev']['name']}, MZpMass/({qs}*{x['g']})}}" if q != 1
                          else f"  {{{f.sarah['vev']['name']}, MZpMass/{x['g']}}}")
            elif d:
                bid = [f for f in model.fields.values() if "vev" in f.sarah and _su2_dim(model, f) == 0]
                if len(bid) != 1 or not bid[0].real:
                    raise ValueError("MZp with SU(2)xSU(2)->SU(2)_L needs one self-dual bidoublet with a VEV")
                a, b = [c + "Input" if c in inputs else c for c in d["couplings"]]
                # M_Z'^2 = (gH1^2 + gH2^2) vP^2 / 4 for {{P0, Pp}, {-Pp*, P0*}}/Sqrt[2], <P0> = vP/Sqrt[2]
                bl.append(f"  {{{bid[0].sarah['vev']['name']}, 2*MZpMass/Sqrt[{a}^2+{b}^2]}}")
            else:
                raise ValueError("MZp needs an extra broken U(1) or SU(2)xSU(2)->SU(2)_L")
        else:
            bl.append(f"  {{{n}, {_input_symbol(n)}}}")
    bl += [f"  {{{n}, LHInput[{n}]}}" for n in info["matrices"]]
    if x:
        bl += [f"  {{{x['kin'][0]}, 0}}", f"  {{{x['kin'][1]}, 0}}"]
    L.append("BoundaryLowScaleInput = {\n" + ",\n".join(bl) + "\n};")
    L.append("")
    # matching to the SM at M_Z. Everything that uses vSM, gNSM or Y*SM must be here (those
    # variables do not exist where BoundaryLowScaleInput is applied); heavy VEVs must not be
    # here (SARAH solves the VEV conditions for vSM and the angles).
    vevs = _doublet_vevs(model)
    tb = "TanBeta" in inputs and len(vevs) == 2
    # the SM Yukawas: Y = Y_SM vSM/v_i, with v_i the VEV of the doublet in the Yukawa term (type II: d and e
    # through the second doublet); yuk[v_i] is the factor that multiplies Y_SM
    yuk = {}
    if tb:
        mc = [f"  {{{vevs[0]}, vSM*Sin[ArcTan[TanBetaInput]]}}", f"  {{{vevs[1]}, vSM*Cos[ArcTan[TanBetaInput]]}}"]
        yuk = {vevs[0]: "/Sin[ArcTan[TanBetaInput]]", vevs[1]: "/Cos[ArcTan[TanBetaInput]]"}
    else:
        mc = [f"  {{{v}, vSM}}" for v in vevs[:1]]
        w = ew_vev_weights(model)
        if not d and len(w) > 1 and vevs and w[0][0] == vevs[0]:
            # the other VEVs that break SU(2)_L take their share of vSM (m_W^2 = g2^2 vSM^2/4). As in a model with
            # TanBeta (rdk): every VEV of the condition has its own equation, written with the inputs. SARAH solves
            # the VEV matching conditions for vSM and the inputs in them: {v, Sqrt[vSM^2 - vChiInput^2]} alone is one
            # equation with two unknowns (10 Dec 2026, DFSZ: "vChiInputQ = ReplaceAll(vChiInput,Part(List(),1))" in
            # LoopMasses); with the parameter vChi instead, FirstGuess (loop masses on) applies the conditions
            # before vChi has a value, and Yd = YdSM vSM/vChi is a NaN (11 Dec 2026).
            if all(n in inputs for n, _ in w[1:]):
                rest = _weighted_squares(w[1:], _input_symbol)
                v0 = f"Sqrt[vSM^2 - ({rest})]"
                mc = [f"  {{{vevs[0]}, {v0}}}"] + [f"  {{{n}, {_input_symbol(n)}}}" for n, _ in w[1:]]
                yuk = {vevs[0]: f"*vSM/{v0}"}
                yuk.update({n: f"*vSM/{_input_symbol(n)}" for n in vevs[1:] if n in inputs})
            else:
                missing = [n for n, _ in w[1:] if n not in inputs]
                L += [f"(* {', '.join(missing)} break SU(2)_L but are not in MINPAR: {vevs[0]} = vSM below ignores",
                      "   them (put them in sarah.spheno.minpar to use v^2 + ... = vSM^2) *)", ""]
    y = model.electric.get("Y_of")
    gl = {g["name"]: g for g in gauge_list(model)}
    mc.append(f"  {{{gl[y]['coupling']}, g1SM}}")
    if d:
        cs = d["couplings"]
        inp = [c for c in cs if c in inputs]
        if len(inp) != 1:
            raise ValueError(f"SU(2)xSU(2)->SU(2)_L: put exactly one of {cs} in sarah.spheno.minpar")
        i = inp[0]
        for c in cs:
            mc.append(f"  {{{c}, g2SM*{i}Input/Sqrt[{i}Input^2-g2SM^2]}}" if c != i else f"  {{{c}, {i}Input}}")
        mc.append(f"  {{g2, {cs[0]}*{cs[1]}/Sqrt[{cs[0]}^2+{cs[1]}^2]}}")
    else:
        from .ewsb import su2l_factors
        for w in su2l_factors(model):
            mc.append(f"  {{{gl[w]['coupling']}, g2SM}}")
    for g in gauge_list(model):
        if g["kind"] == "SU" and g["N"] == 3:
            mc.append(f"  {{{g['coupling']}, g3SM}}")
    for n, m in info["sm_matched"]:
        dv = _yukawa_doublet(model, n, vevs)
        if dv is None and tb:
            dv = vevs[0]
        mc.append(f"  {{{n}, {m}{yuk.get(dv, '')}}}")
    L.append("DEFINITION[MatchingConditions] = {\n" + ",\n".join(mc) + "\n};")
    L.append("")
    defaults = cfg.get("defaults") or {}
    if defaults:
        dv = ", ".join(f"{_input_symbol(cname(model, c))} -> {_mnum(v)}" for c, v in defaults.items())
        L += ["DefaultInputValues = {" + dv + "};", ""]
    L.append("ListDecayParticles = {" + ", ".join(info["decays"]) + "};")
    # SARAH needs the two-body decays of every particle with three-body decays: without Fu in ListDecayParticles,
    # MakeSPheno[] stops with ThreeBodyDecays::No2BodyDecay and $Aborted (seen on 8 Dec 2026 with a decays: list
    # that left out the quarks)
    three = [p for p in ("Fu", "Fe", "Fd") if p in info["decays"]]
    L.append("ListDecayParticles3B = {" + ", ".join(f'{{{p}, "{p}.f90"}}' for p in three) + "};")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------
# Merging with the SM files of SARAH ("copy the SM and add" workflow)
# ----------------------------------------------------------------------------
def _scan_close(text, start):
    """Index of the '}' closing the '{' at text[start]; skips strings and comments."""
    depth, i, n = 0, start, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif text.startswith("(*", i):
            j = text.find("*)", i + 2)
            i = n if j < 0 else j + 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError(tr("unbalanced braces in the base file"))


def _list_span(text, header):
    pos = text.find(header)
    if pos < 0:
        return None
    start = text.index("{", text.index("=", pos))
    return start, _scan_close(text, start)


def _top_entries(text, start, end):
    """[(name, e0, e1)] of the top-level entries '{name, ...}' of the list text[start:end+1]."""
    out, i = [], start + 1
    while i < end:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < end and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif text.startswith("(*", i):
            j = text.find("*)", i + 2)
            i = end if j < 0 else j + 1
        elif ch == "{":
            e1 = _scan_close(text, i)
            m = re.match(r"\{\s*([^,\s]+)\s*,", text[i:e1 + 1])
            if m:
                out.append((m.group(1), i, e1))
            i = e1
        i += 1
    return out


def _head(e):
    return re.match(r"\s*\{\s*([^,\s]+)\s*,", e).group(1)


def merge_list(base_text, header, entries, override=()):
    """Add ``entries`` to the list assigned to ``header`` in ``base_text``.

    Entries already present are skipped, unless their name is in ``override``: then the
    base entry is replaced. Returns (new text, names skipped).
    """
    span = _list_span(base_text, header)
    if span is None:
        raise ValueError(tr("'{0}' not found in the base file", header))
    entries = [e for e in entries if not e.strip().startswith("(*")]
    text = base_text
    present = {n: (a, b) for n, a, b in _top_entries(text, *span)}
    keep, skipped = [], []
    for e in sorted(entries, key=lambda e: -present.get(_head(e), (-1, -1))[0]):
        h = _head(e)
        if h in present:
            if h in override:
                a, b = present[h]
                text = text[:a] + e.strip() + text[b + 1:]
            else:
                skipped.append(h)
        else:
            keep.append(e)
    keep.sort(key=lambda e: entries.index(e))
    if keep:
        start, end = _list_span(text, header)
        before = text[:end].rstrip()
        sep = "" if before.endswith(",") or before.endswith("{") else ","
        text = before + sep + "\n" + ",\n".join(keep) + "\n" + text[end:]
    return text, sorted(skipped, key=lambda h: [_head(e) for e in entries].index(h))


def drop_entries(text, header, names):
    """Remove the entries ``names`` from the list ``header`` (with the separating comma)."""
    if not names:
        return text
    span = _list_span(text, header)
    if span is None:
        return text
    for n, a, b in sorted(_top_entries(text, *span), key=lambda t: -t[1]):
        if n in names:
            j = b + 1
            while j < len(text) and text[j] in " \t\r\n":
                j += 1
            if j < len(text) and text[j] == ",":
                b = j
            else:                                   # last entry: remove the comma before it
                k = a - 1
                while k > 0 and text[k] in " \t\r\n":
                    k -= 1
                if text[k] == ",":
                    a = k
            text = text[:a] + text[b + 1:]
    return text


def ensure_option(text, header, name, option, value):
    """Add ``option -> value`` to entry ``name`` of the list ``header`` if it lacks it."""
    span = _list_span(text, header)
    if span is None:
        return text
    hit = [(a, b) for n, a, b in _top_entries(text, *span) if n == name]
    if not hit:
        return text
    e0, e1 = hit[0]
    entry = text[e0:e1 + 1]
    if re.search(r"\b" + re.escape(option) + r"\s*->", entry):
        return text
    inner_end = text.rindex("}", e0, e1)          # closing brace of the options list
    return text[:inner_end].rstrip() + f",\n                  {option} -> {value} " + text[inner_end:]


from .compat import GENERATED as MARK, is_generated


def _guard(target, main_file, force):
    """Refuse to overwrite a folder holding files not generated by hepmate.

    With ``force`` the folder is first copied to a sibling ``<name>.backup-<date>``.
    Returns the backup path (or None).
    """
    if not target.exists() or not any(target.iterdir()):
        return None
    if main_file.exists() and is_generated(main_file.read_text(encoding="utf-8", errors="replace")[:400]):
        return None
    if not force:
        raise FileExistsError(
            tr("{0} already contains files that hepmate did not generate. Use another sarah.model_name in the YAML or --force (a backup will be made).", target))
    backup = target.parent / f"{target.name}.backup-{datetime.now():%Y%m%d-%H%M%S}"
    shutil.copytree(target, backup)
    return str(backup)


def write_model(model, outdir=None, sarah_dir=None, force=False):
    """Write the model files. With ``sarah_dir`` they are merged with SARAH's SM files."""
    clash = block_local_names(model)
    if clash:
        raise ValueError(tr("These names of the model are local variables of SARAH's vertex calculation "
                            "(MakeVertexList), and what has them would get no vertices: {0}. Give them other names "
                            "(sarah: {{name: ...}}, components, mass_state, or sarah.couplings.<c>.name).",
                            ", ".join(clash)))
    model = for_sarah(model)
    name = model_name(model)
    if sarah_dir:
        target = Path(sarah_dir) / "Models" / name
        base = Path(sarah_dir) / "Models" / "SM"
    else:
        target = Path(outdir or ".") / name
        base = None
    backup = _guard(target, target / f"{name}.m", force)
    target.mkdir(parents=True, exist_ok=True)
    (target / f"{name}.m").write_text(render_model(model), encoding="utf-8")
    report = {"dir": str(target), "skipped": {}, "backup": backup}
    # SPheno.m: always when it can be written (11 Dec 2026: models without a 'sarah.spheno' block got no SPheno.m,
    # and MakeSPheno[] then wrote nothing); 'sarah.spheno: false' turns it off. Without the block, a model whose
    # SPheno.m cannot be written (no VEV, say) goes on without it, with the reason in the report.
    sp = model.sarah.get("spheno", None)
    spheno_file = target / "SPheno.m"
    if sp is False:
        report["no_spheno"] = "sarah.spheno: false"
    elif "spheno" in model.sarah:
        spheno_file.write_text(render_spheno(model), encoding="utf-8")
    else:
        try:
            spheno_file.write_text(render_spheno(model), encoding="utf-8")
        except (ValueError, NotImplementedError, KeyError) as e:
            report["no_spheno"] = str(e)
    if "no_spheno" in report and spheno_file.exists():
        spheno_file.unlink()                       # an old one would not match the model

    pe, pov = parameter_entries(model)
    pbase = base / "parameters.m" if base else None
    drop = dropped_base_entries(model)
    if pbase and pbase.exists():
        text = drop_entries(pbase.read_text(encoding="utf-8"), "ParameterDefinitions", drop["parameters"])
        text, sk = merge_list(text, "ParameterDefinitions", pe, pov)
        report["skipped"]["parameters"] = sk
    else:
        text = render_parameters(model)
    (target / "parameters.m").write_text(text, encoding="utf-8")

    pa = particle_entries(model)
    qbase = base / "particles.m" if base else None
    if qbase and qbase.exists():
        text = drop_entries(qbase.read_text(encoding="utf-8"), "ParticleDefinitions[EWSB]",
                            drop["particles_EWSB"])
        for sec in ("GaugeES", "EWSB"):
            text, sk = merge_list(text, f"ParticleDefinitions[{sec}]", pa[sec], pa["override"])
            report["skipped"]["particles_" + sec] = sk
        if "WeylFermionAndIndermediate" in text:
            text, sk = merge_list(text, "WeylFermionAndIndermediate", pa["Weyl"])
            report["skipped"]["particles_Weyl"] = sk
        else:
            text = text.rstrip() + "\n\nWeylFermionAndIndermediate = {\n" + ",\n".join(pa["Weyl"]) + "\n};\n"
        if "hh" not in pa["override"]:                     # single Higgs: as in the reference
            for f in model.fields.values():
                if "vev" in f.sarah:
                    text = ensure_option(text, "ParticleDefinitions[EWSB]", f.sarah["vev"]["re"],
                                         "Mass", "Automatic")
    else:
        text = render_particles(model)
    (target / "particles.m").write_text(text, encoding="utf-8")
    return report
