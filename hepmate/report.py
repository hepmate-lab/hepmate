"""Markdown report (English): summary, particle content, Lagrangian, checks and extra analyses.

The same structure is reused by the LaTeX report (report_tex.py). Inside the text, field
contents and coupling names are written between backticks so that the LaTeX renderer can
typeset them as mathematics.
"""
from fractions import Fraction

import re

from .checks import fmt
from .i18n import t as tr

OK, BAD, WARN = "✓", "✗", "⚠"


def _q(x):
    x = Fraction(x)
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


_SUB = {"1": "₁", "2": "₂", "3": "₃"}


def _sci(x):
    return "—" if x is None else (f"{x:.3g}" if isinstance(x, float) else str(x))


def _spin(f):
    return "1/2" if f.is_fermion else "0"


def _components(model, f):
    """Electric charges of the components, if the YAML defines 'electric'."""
    from .ewsb import su2l_charges
    q = su2l_charges(model, f)
    return ", ".join(_q(x) for x in q) if q else ""


def su2_multiplet(model, f):
    """Components of f as a list of (T3 or None, Q), highest T3 first, or None if f is an
    SU(2)_L singlet (or the electric charge is not defined in the YAML). T3 is None when the
    field is charged under several SU(2) factors that combine into SU(2)_L."""
    from .ewsb import su2l_factors, _t3_list
    y = model.electric.get("Y_of")
    facs = su2l_factors(model)
    if not y or not facs:
        return None
    dims = []
    for g in facs:
        lab = f.reps.get(g, "1")
        dims.append(int(lab) if str(lab).isdigit() else 1)
    if all(d == 1 for d in dims):
        return None
    ys = f.charges.get(y, 0)
    if len(facs) == 1:
        return [(t, t + ys) for t in _t3_list(dims[0])]
    t3s = [0]
    for d in dims:
        t3s = [a + b for a in t3s for b in _t3_list(d)]
    return [(None, t + ys) for t in sorted(t3s, reverse=True)]


def q_tag(q):
    """Electric charge as a superscript tag: 0, +, -, ++, +2/3, -1/3 ..."""
    q = Fraction(q)
    if q == 0:
        return "0"
    if q.denominator == 1:
        return ("+" if q > 0 else "-") * abs(q.numerator)
    return ("+" if q > 0 else "-") + f"{abs(q.numerator)}/{q.denominator}"


def component_names(model, f, mp):
    """LaTeX names of the components of f (same length as ``mp``) or None to use base^charge.
    From the YAML 'components' list; by default the SM lepton doublet is (nu, e)."""
    if f.comps:
        if len(f.comps) != len(mp):
            raise ValueError(tr("{0}: 'components' has {1} names and the multiplet has {2} components", f.name, len(f.comps), len(mp)))
        return list(f.comps)
    y = model.electric.get("Y_of")
    if not (f.is_fermion and len(mp) == 2 and y):
        return None
    su2 = {g for g, n in model.su if n == 2}
    colour = [str(r) for g, r in f.reps.items() if g not in su2]
    yy, qs = f.charges.get(y), [q for _, q in mp]
    if colour == [] or all(c == "1" for c in colour):
        if yy == Fraction(-1, 2) and qs == [0, -1]:         # lepton doublet
            return [r"\nu", "e"]
    elif len([c for c in colour if c != "1"]) == 1 and [c for c in colour if c != "1"][0] == "3":
        if yy == Fraction(1, 6) and qs == [Fraction(2, 3), Fraction(-1, 3)]:   # quark doublet
            return ["u", "d"]
    return None


def multiplet_lines(model):
    """Markdown lines: each SU(2)_L multiplet written out in components."""
    out = []
    for f in model.fields.values():
        mp = su2_multiplet(model, f)
        if mp is None:
            continue
        names = component_names(model, f, mp)
        comps = ", ".join((n.replace("\\nu", "ν") if names else f"{f.name}^{q_tag(q)}")
                          for n, (_, q) in zip(names or mp, mp))
        out.append(f"- `{f.name}` = ({comps})ᵀ")
    return out


def _code(names):
    return ", ".join(f"`{n}`" for n in names)


def _has_distinct_conj(model, d):
    from .checks import canon
    return canon(model, d["fields"])[1]


# ----------------------------------------------------------------------------- Dirac notation
def rh_partner(model, name):
    """Right-handed field whose conjugate is the left-handed Weyl field ``name``, as
    (plain name, LaTeX), or None. Recognised: SARAH components conj[xR]; names ending in 'c'
    (dc -> d_R) or in 'R' (QR -> Q_R)."""
    f = model.fields[name]
    if not f.is_fermion:
        return None
    comp = str(f.sarah.get("components", "")).strip()
    m = re.fullmatch(r"conj\[([A-Za-z]+?)R(\d*)\]", comp)
    if m and not re.fullmatch(r"[A-Za-z]+?c", name):
        # a right-handed field named after the left-handed Weyl field (N -> N_R), not after the
        # SARAH component (nR): the reports use the names of the YAML
        from .report_tex import field_tex
        return f"{name}_R", f"{field_tex(f)}_{{R{m.group(2)}}}"
    m = re.fullmatch(r"([A-Za-z]+?)c", name)
    if m:
        return f"{m.group(1)}R", f"{m.group(1)}_R"
    m = re.fullmatch(r"([A-Za-z]+?)R", name)
    if m and len(m.group(1)) >= 1:
        return name, None                       # LaTeX: the field's own (e.g. Q_R)
    return None


def dirac_order(model, fields):
    """For a term with exactly two unconjugated fermions, the Dirac form of the Weyl product:
    psi chi = bar(F_R) psi when chi = (F_R)^c, else bar(psi^c) chi. Returns
    (barred fermion, barred is RH partner?, other fermion, scalars) or None."""
    ferm = [(n, cj) for n, cj in fields if model.fields[n].is_fermion]
    if len(ferm) != 2 or any(cj for _, cj in ferm):
        return None
    scal = [(n, cj) for n, cj in fields if not model.fields[n].is_fermion]
    (a, _), (b, _) = ferm
    ra, rb = rh_partner(model, a), rh_partner(model, b)
    if rb and not ra:
        return b, True, a, scal
    if ra and not rb:
        return a, True, b, scal
    if ra and rb:                                # both conjugates of RH fields: bar(A_R) (B_R)^c
        return a, True, (b, "rhc"), scal
    return a, False, b, scal


def oriented(model, content):
    """Operator content oriented so that the fermions are unconjugated (it is + h.c. anyway)."""
    ferm = [cj for n, cj in content if model.fields[n].is_fermion]
    if ferm and all(ferm):
        return [(n, cj if model.fields[n].real else not cj) for n, cj in content]
    if not ferm:                                 # scalars: phi^dagger phi pairs, as usually written
        out = []
        for nm in dict.fromkeys(n for n, _ in content):
            cs = [x for x in content if x[0] == nm and x[1]]
            us = [x for x in content if x[0] == nm and not x[1]]
            for k in range(max(len(cs), len(us))):  # alternate: phi^dagger phi phi^dagger phi ...
                out += cs[k:k + 1] + us[k:k + 1]
        return out
    return list(content)


def content_text(model, content):
    """Plain-text form of an operator content, fermion bilinears in Dirac notation."""
    c = oriented(model, content)
    return term_text(model, {"fields": c, "raw": [n + ("*" if cj else "") for n, cj in c]})


def term_text(model, d):
    """Plain-text form of a declared term, with fermion bilinears in Dirac notation."""
    dv = dirac_order(model, d["fields"])
    if not dv:
        return " ".join(d["raw"])
    bar, is_rh, other, scal = dv
    lab = rh_partner(model, bar)[0] if is_rh else bar + "^c"
    oth = (rh_partner(model, other[0])[0] + "^c") if isinstance(other, tuple) else other
    return " ".join([f"bar({lab})"] + [n + ("*" if cj else "") for n, cj in scal] + [oth])


# ----------------------------------------------------------------------------- summary
def summary_rows(model, res, ex=None):
    """(label, status, text) rows for the 'at a glance' table; status in {OK, BAD, WARN, ''}."""
    rows = []
    bad_an = [a["name"] for a in res["anomalies"] if not a["ok"]]
    rows.append(("Gauge anomalies", BAD if bad_an else OK,
                 "do not cancel: " + ", ".join(bad_an) if bad_an else "all cancel"))
    dec = res["declared"]
    bad_t = [t["coupling"] for t in dec["terms"] if not t["ok"]]
    rows.append(("Declared terms", BAD if bad_t else OK,
                 "not invariant: " + _code(bad_t) if bad_t else f"all {len(dec['terms'])} declared terms invariant"))
    if dec.get("contractions"):
        rows.append(("SU(2) contractions", BAD, "; ".join(dec["contractions"])))
    elif any(d.get("contraction") for d in model.declared):
        n = sum(1 for d in model.declared if d.get("contraction"))
        rows.append(("SU(2) contractions", OK, f"{n} explicit: invariant, non-zero, independent"))
    miss = dec["missing"]
    rows.append(("Completeness", WARN if miss else OK,
                 (f"{len(miss)} allowed term{'s' if len(miss) > 1 else ''} missing: "
                  + ", ".join(f"`{content_text(model, o['content'])}`" for o in miss)) if miss
                 else "no allowed renormalisable term is missing"))
    s = res["symmetries"]
    gl = s["free"] - s.get("n_gauge_u1", 0)
    rows.append(("Accidental symmetries", "",
                 f"{gl} global U(1)" + (", " + ", ".join(f"Z_{d}" for d in s["torsion"]) if s["torsion"] else "")))
    if not ex:
        return rows
    r = ex.get("residual", {})
    if "residual" in ex and not r.get("error"):
        if r["sectors"]:
            for sct in r["sectors"]:
                cands = ", ".join(c for c, _, _ in sct["candidates"]) or "none"
                rows.append(("Dark symmetry", WARN if sct["warning"] else OK,
                             f"{sct['group']}; neutral DM candidates: {cands}"))
        else:
            rows.append(("Dark symmetry", "", "none: no new state is stable by symmetry"))
    lb = ex.get("lepton_baryon", {})
    for key, name in (("L", "Lepton number"), ("B", "Baryon number")):
        x = lb.get(key, {}) if isinstance(lb, dict) else {}
        if x.get("available"):
            rows.append((name, "", "broken by the VEV of " + _code(x["broken_by_vev"]) if x.get("broken_by_vev") else
                         "conserved" if x["conserved"] else
                         "broken by " + (_code(x["culprits"]) or "a combination of terms")))
    nu = ex.get("neutrino", {})
    if nu.get("available"):
        if nu.get("lepton_number_conserved"):
            rows.append(("Neutrino masses", "", "no Majorana mass (L conserved)"))
        elif nu.get("min_loops") is None:
            rows.append(("Neutrino masses", WARN, f"no diagram up to {nu.get('max_loops')} loops"))
        else:
            rows.append(("Neutrino masses", OK, "tree level" if nu["min_loops"] == 0
                         else f"{nu['min_loops']} loop{'s' if nu['min_loops'] > 1 else ''}"))
    b, u = ex.get("bfb", {}), ex.get("unitarity", {})
    if b.get("available"):
        rows.append(("Bounded from below", OK if b["bfb"] == "yes" else (WARN if b["bfb"] == "marginal" else BAD),
                     b["bfb"] + " (numerical, benchmark values)"))
    if u.get("available"):
        rows.append(("Perturbative unitarity", OK if u["ok"] else BAD,
                     f"largest eigenvalue modulus {u['max_abs_eigenvalue']:.3g} (bound 8π)"))
    g = ex.get("rge", {})
    if "rge" in ex and not g.get("error"):
        low = {k: v for k, v in g["landau_poles"].items() if v < 1e19}
        txt = ", ".join(f"`{k}` at {v:.3g} GeV" for k, v in g["landau_poles"].items())
        if low:
            rows.append(("Landau poles", WARN, txt))
        else:
            rows.append(("Landau poles", OK, "none below 10^19 GeV" + (f" ({txt})" if txt else "")))
        un = g.get("unification")
        if un and un.get("crossings"):
            c = un["crossings"]
            rows.append(("Gauge unification", "",
                         ", ".join(f"α{_SUB[k[0]]} = α{_SUB[k[1]]} at {_sci(c[k])}" for k in ("12", "23", "13") if k in c)
                         + " GeV" + (f"; spread {un['spread_decades']:.2f} decades"
                                     if un.get("spread_decades") is not None else "")))
    return rows


def _summary_md(model, res, ex):
    L = ["## Summary", "", "| Check | | Result |", "|---|:-:|---|"]
    for lab, st, txt in summary_rows(model, res, ex):
        L.append(f"| {lab} | {st} | {txt} |")
    return L + [""]


# ----------------------------------------------------------------------------- core sections
def charge_table(model):
    cols = [n for n, _ in model.su] + model.u1 + [g for g, _, _ in model.globals]
    head = ["Field", "Spin", "Gen."] + cols + (["Q (components)"] if model.electric else [])
    lines = ["| " + " | ".join(head) + " |", "|" + ":-:|" * len(head)]
    for f in model.fields.values():
        row = [f"`{f.name}`" + (" (real)" if f.real else ""), _spin(f), str(f.gen)]
        row += [f.reps[n] for n, _ in model.su]
        row += [_q(f.charges[u]) for u in model.u1]
        row += [str(f.glob[g]) for g, _, _ in model.globals]
        if model.electric:
            row.append(_components(model, f))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def lagrangian_block(model, res):
    ferm = [f.name for f in model.fields.values() if f.is_fermion]
    scal = [f.name for f in model.fields.values() if not f.is_fermion]
    out = ["L = L_gauge"]
    if ferm:
        out.append("  + Σ_{ψ ∈ {" + ", ".join(ferm) + "}} i ψ† σ̄^μ D_μ ψ")
    if scal:
        out.append("  + Σ_{φ ∈ {" + ", ".join(scal) + "}} (D_μ φ)† (D^μ φ)")
    for t, d in zip(res["declared"]["terms"], model.declared):
        mark = "" if t["ok"] else "   ← ✗ NOT ALLOWED"
        hc = " + h.c." if _has_distinct_conj(model, d) else ""
        out.append(f"  − [{t['coupling']} · {term_text(model, d)}{hc}]{mark}")
    return "```\n" + "\n".join(out) + "\n```"


def render_markdown(model, res, ex=None):
    L = [f"# {model.name}: model analysis", ""]
    L += _summary_md(model, res, ex)
    L += ["## Particle content", "",
          "Fermions are left-handed Weyl spinors (right-handed fields appear conjugated); "
          + ("Q = " + " + ".join(f"T₃({g})" for g in model.electric["T3_of"]) + " + Y."
             if isinstance(model.electric.get("T3_of"), (list, tuple)) else "Q = T₃ + Y."), "",
          charge_table(model), ""]
    ml = multiplet_lines(model)
    if ml:
        L += ["## SU(2)_L components", "", "Multiplets in components (colour and generation indices implicit; "
              "superscript = electric charge):", ""] + ml + [""]
    L += ["## Lagrangian", "", lagrangian_block(model, res), "",
          "Field products indicate the content; SU(2) and SU(3) indices are contracted into the "
          "singlet (with ε where needed).", ""]

    L += ["## Gauge anomalies", "", "| Anomaly | Value | |", "|---|:-:|:-:|"]
    for a in res["anomalies"]:
        L.append(f"| {a['name']} | {_q(a['value'])} | {OK if a['ok'] else BAD + ' does not cancel'} |")
    L.append("")

    dec = res["declared"]
    L += ["## Declared terms", "", "| Coupling | Operator | Dim. | |", "|---|---|:-:|---|"]
    for t, d in zip(dec["terms"], model.declared):
        st = OK if t["ok"] else BAD + " " + "; ".join(t["reasons"])
        if t["ok"] and not t["renorm"]:
            st += " (non-renormalisable)"
        if t["flags"]:
            st += f" {WARN} " + "; ".join(t["flags"])
        cont = f" [{d['contraction']}]" if d.get("contraction") else ""
        L.append(f"| `{t['coupling']}` | `{term_text(model, d)}{cont}` | {_q(t['dim'])} | {st} |")
    L.append("")
    if any(d.get("contraction") for d in model.declared):
        L += ["Explicit SU(2) contractions `[ab^n …]`: n index links between fields a and b of the term "
              "(ε between indices of the same type, δ between a covariant and a contravariant one; "
              "doublet and tensor indices are covariant, a triplet M^i_j has one of each, conjugation "
              "swaps them); checked numerically for invariance, non-vanishing and independence.", ""]
        for msg in dec.get("contractions", []):
            L.append(f"- {BAD} {msg}")
        if dec.get("contractions"):
            L.append("")
    if dec["missing"]:
        L += ["**Terms allowed by the symmetries but missing from the Lagrangian:**", ""]
        for o in dec["missing"]:
            L.append(f"- `{content_text(model, o['content'])}`{' + h.c.' if o['hc'] else ''} "
                     f"(dim {_q(o['dim'])}, {o['mult']} independent contraction{'s' if o['mult'] > 1 else ''})")
        L.append("")
    else:
        L += ["No allowed renormalisable term is missing (at the level of field content).", ""]
    for key, n, m in dec["undercount"]:
        L.append(f"- `{content_text(model, key)}`: {n} term(s) declared, but there are {m} independent contractions.")
    for key, n, m in dec["overcount"]:
        L.append(f"- {WARN} `{content_text(model, key)}`: {n} term(s) declared, but there are only {m} independent contraction(s).")
    if dec["undercount"] or dec["overcount"]:
        L.append("")

    L += [f"## Allowed operators (dim ≤ {res['max_dim']})", "",
          "| Content | Dim. | Contractions |", "|---|:-:|:-:|"]
    for o in res["allowed"]:
        L.append(f"| `{content_text(model, o['content'])}`{' + h.c.' if o['hc'] else ''} | {_q(o['dim'])} | "
                 f"{o['mult']}{' ' + WARN if o['flags'] else ''} |")
    L.append("")

    s = res["symmetries"]
    gl = s["free"] - s.get("n_gauge_u1", 0)
    L += ["## Accidental symmetries", "",
          f"- Rank of the abelian group of field phases: **{s['free']}** U(1) "
          f"({s.get('n_gauge_u1', 0)} of them gauge ⇒ **{gl}** global U(1)).",
          f"- Additional discrete factors: "
          f"{', '.join('Z_%d' % d for d in s['torsion']) if s['torsion'] else 'none'}"
          + (f" (the {', '.join('Z_%d' % d for d in s['torsion_with_centres'])} found before removing the "
             f"centres of the SU(N) factors {'is a gauge transformation' if len(s['torsion_with_centres']) == 1 else 'are gauge transformations'})"
             if s.get("torsion_with_centres", s["torsion"]) != s["torsion"] else "") + ".",
          f"- Basis of U(1) charges (columns: {_code(s['fields'])}):"]
    for v in s["basis"]:
        L.append(f"  - ({', '.join(str(x) for x in v)})")
    L += ["", "Only operators built from the fields as given are counted (no flavour structure); "
          "flavour symmetries need a separate analysis.", ""]
    return "\n".join(L)


# ----------------------------------------------------------------------------- extra analyses
def render_extras_md(model, ex):
    L = []
    r = ex.get("residual", {})
    if "residual" in ex:
        L += ["## Symmetries after breaking and stability", ""]
        if r.get("error"):
            L += [f"(not available: {r['error']})", ""]
        else:
            L.append(f"- Phase symmetries left unbroken by the VEVs: **{len(r['u1'])}** U(1)"
                     + (", " + ", ".join(f"Z_{n}" for n, _ in r["zn"]) if r["zn"] else "") + ".")
            if r["sm"]:
                L.append(f"- Fields identified as Standard Model fields: {_code(r['sm'].values())}.")
            if not r["sectors"]:
                L.append("- No dark symmetry (one acting trivially on the SM): "
                         "**no new state is stable by symmetry**.")
            for s in r["sectors"]:
                ch = ", ".join(f"`{k}` ({v})" for k, v in s["charges"].items())
                L.append(f"- Dark symmetry **{s['group']}**, charges: {ch}. The lightest state with a non-trivial charge under it is stable.")
                if s["candidates"]:
                    L.append("  - Neutral dark matter candidates: " +
                             ", ".join(f"{c} ({'fermion' if fer else 'scalar'})" for c, _, fer in s["candidates"]))
                if s["warning"]:
                    L.append(f"  - {WARN} {s['warning']}")
            L.append("")
    lb = ex.get("lepton_baryon", {})
    if "lepton_baryon" in ex:
        L += ["## Lepton and baryon number", ""]
        for key, name in (("L", "Lepton number"), ("B", "Baryon number")):
            x = lb.get(key, {}) if isinstance(lb, dict) else {}
            if not x.get("available"):
                L.append(f"- {name}: not available ({x.get('error', 'SM fields not identified')}).")
            elif x["conserved"]:
                a = ", ".join(f"`{k}` = {v}" for k, v in x["assignment"].items())
                L.append(f"- {name}: **conserved**" + (f" (assignment: {a}" + ("" if x["unique"] else "; not unique")
                                                       + ")" if a else "")
                         + (f" by the Lagrangian, **broken** by the VEV of {_code(x['broken_by_vev'])}"
                            if x.get("broken_by_vev") else "") + ".")
            else:
                c = _code(x["culprits"]) or "a combination of several terms"
                how = "only by the simultaneous presence of " if x.get("joint") else "by "
                L.append(f"- {name}: **broken** {how}{c}.")
                if "parity_conserved" in x:
                    par = ("conserved (violation in ΔL = 2 units)" if x["parity_conserved"] and key == "L"
                           else ("conserved" if x["parity_conserved"] else "also broken"))
                    L.append(f"  - (−1)^{key}: {par}.")
        h = ex.get("higher_dim", {})
        if h.get("available"):
            lcons = isinstance(lb, dict) and lb.get("L", {}).get("conserved")
            if h["weinberg"]:
                w = ("allowed by the imposed symmetries, but not generated while L is (accidentally) conserved"
                     if lcons else "allowed by the symmetries")
            else:
                w = "forbidden (by " + _code(h["weinberg_broken_by"]) + ")"
            L.append(f"- Weinberg operator (`L L H H`, dim 5): {w}.")
            if h["b_violating_dim6"]:
                L.append("- Allowed baryon-number-violating dim-6 operators (SM fields only): " +
                         ", ".join(f"`{o['content']}` (ΔB = {o['dB']}, ΔL = {o['dL']})" for o in h["b_violating_dim6"]) +
                         ". Proton stability is not protected by a symmetry.")
            else:
                L.append("- No dim-6 operator with SM fields only violates B: the proton is protected by a symmetry.")
        L.append("")
    nu = ex.get("neutrino", {})
    if "neutrino" in ex:
        L += ["## Neutrino masses (Majorana)", ""]
        if not nu.get("available"):
            L.append(f"- Not available: {nu.get('reason', nu.get('error', ''))}")
        elif nu.get("lepton_number_conserved"):
            L.append("- Lepton number is conserved: no Majorana mass at any order.")
        elif nu.get("min_loops") is None:
            L.append(f"- No diagram found up to {nu.get('max_loops')} loops"
                     + ("" if nu.get("complete") else " (search stopped by the time limit)") + ".")
        else:
            order = "tree level" if nu["min_loops"] == 0 else \
                f"{nu['min_loops']} loop{'s' if nu['min_loops'] > 1 else ''}"
            L.append(f"- Lowest order: **{order}**.")
            for d in nu["diagrams"]:
                L.append(f"  - couplings {_code(d['couplings'])}; vertices "
                         + ", ".join(f"`{v}`" for v in d["vertices"])
                         + f"; internal fields {_code(d['internal'])}")
        L.append("")
    b, u, rho = ex.get("bfb", {}), ex.get("unitarity", {}), ex.get("rho", {})
    if "bfb" in ex or "rho" in ex:
        L += ["## Scalar potential", ""]
        if "bfb" in ex:
            if b.get("available"):
                L.append(f"- Bounded from below: **{b['bfb']}** (minimum of V₄ on the unit sphere: "
                         f"{b['min_V4_unit_sphere']:.3g}; numerical check).")
            else:
                L.append(f"- Bounded from below: not evaluated ({b.get('reason', b.get('error', ''))}).")
        if "unitarity" in ex:
            if u.get("available"):
                L.append(f"- Perturbative unitarity: **{'yes' if u['ok'] else 'NO'}** "
                         f"(max |eigenvalue| = {u['max_abs_eigenvalue']:.3g}, bound 8π = {u['bound']:.3g}).")
            else:
                L.append(f"- Perturbative unitarity: not evaluated ({u.get('reason', u.get('error', ''))}).")
        if rho.get("available"):
            L.append("- Tree-level ρ parameter: " + ("**1** (exact)" if rho.get("exact_one")
                                                     else str(rho.get("rho") or rho.get("note"))) + ".")
        L.append("")
    da, pq = ex.get("discrete_anomalies", []), ex.get("pq", [])
    if (isinstance(da, list) and da) or (isinstance(pq, list) and pq):
        L += ["## Discrete anomalies and Peccei–Quinn", ""]
        for a in da if isinstance(da, list) else []:
            L.append(f"- {a['name']}: {_q(a['value'])} (mod {a['mod']}) {OK if a['ok'] else BAD + ' anomalous'}")
        for p in pq if isinstance(pq, list) else []:
            L.append(f"- {p['symmetry']}: N = {_q(p['N'])}, E = {_q(p['E'])}, E/N = {_sci(p['E_over_N'])}, "
                     f"N_DW = {_sci(p['N_DW'])}" + (f" ({p['note']})" if p['note'] else ""))
        L.append("")
    g = ex.get("rge", {})
    if "rge" in ex:
        L += ["## One-loop gauge running", ""]
        if g.get("error"):
            L.append(f"(not available: {g['error']})")
        else:
            L.append("- b coefficients: " + ", ".join(f"`{k}`: {v}" for k, v in g["b"].items())
                     + (f" (b_Y in GUT normalisation: {g['b_y_gut']})" if g.get("b_y_gut") else ""))
            if g["kinetic_mixing"]:
                L.append(f"- {WARN} Kinetic mixing generated at one loop: "
                         + ", ".join(f"b({k}) = {v}" for k, v in g["kinetic_mixing"].items()))
            for k, v in g["landau_poles"].items():
                L.append(f"- Landau pole of `{k}`: {v:.3g} GeV")
            if g["no_initial_value"]:
                L.append(f"- No initial value (not run): {_code(g['no_initial_value'])}")
            un = g.get("unification")
            if un:
                c = un["crossings"]
                L.append("- Crossings α₁ = α₂, α₂ = α₃, α₁ = α₃ (GeV): " + ", ".join(_sci(c[k]) for k in ("12", "23", "13"))
                         + (f"; spread: {un['spread_decades']:.2f} decades" if un["spread_decades"] is not None else ""))
            L.append(f"- Threshold of the new fields: {g['threshold']:.4g} GeV")
        L.append("")
    return "\n".join(L)
