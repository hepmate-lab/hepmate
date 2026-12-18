"""Compare two SARAH model folders (e.g. generated vs a hand-made reference).

Structural differences (they change the physics or the code SARAH produces):
gauge groups, field rows, Lagrangian monomials, gauge/VEV/matter/Dirac definitions,
particles and parameters missing in the generated files, SPheno.m inputs, tadpoles,
boundary conditions, matching and decays.

Informational differences (ignored for the verdict): LaTeX, descriptions, output names,
extra entries in the generated files, other options of an existing entry.
"""
import re
from pathlib import Path

from .sarah_gen import _scan_close, _list_span, _top_entries
from .i18n import t as tr

COSMETIC = {"LaTeX", "Description", "OutputName"}

# Descriptions that SARAH reads to identify special particles and parameters (Higgs bosons, SM
# fermions, gauge bosons, couplings): changing one is not cosmetic (e.g. "Charged mixed Higgs"
# instead of "Charged Higgs" makes SARAH write gTChargedHiggs and SPheno does not compile).
SARAH_RESERVED_DESCRIPTIONS = {
    "Higgs", "Pseudo-Scalar Higgs", "Charged Higgs", "Leptons", "Neutrinos", "Up-Quarks", "Down-Quarks",
    "Photon", "Z-Boson", "W+ - Boson", "Gluon", "B-Boson", "W-Bosons", "Photon Ghost", "Z-Boson Ghost",
    "Positive W+ - Boson Ghost", "Negative W+ - Boson Ghost", "Gluon Ghost", "B-Boson Ghost",
    "W-Boson Ghost", "Hypercharge-Coupling", "Left-Coupling", "Strong-Coupling", "EW-VEV",
    "Up-Yukawa-Coupling", "Down-Yukawa-Coupling", "Lepton-Yukawa-Coupling", "SM Mu Parameter",
    "SM Higgs Selfcouplings", "Weinberg-Angle",
}


def reserved_description_changed(a, b):
    """True if two Description values differ and one of them is reserved by SARAH."""
    if a is None or b is None:                     # a missing Description: SARAH's default
        return False
    a, b = (re.sub(r"\s+", "", str(x)).strip('"') for x in (a, b))
    reserved = {re.sub(r"\s+", "", d) for d in SARAH_RESERVED_DESCRIPTIONS}
    return a != b and (a in reserved or b in reserved)


def _norm(s):
    return re.sub(r"\s+", "", s)


def _main_file(folder):
    folder = Path(folder)
    cands = [p for p in folder.glob("*.m") if p.name not in ("parameters.m", "particles.m", "SPheno.m")]
    if len(cands) != 1:
        raise FileNotFoundError(f"Cannot identify the main model file in {folder}: {[p.name for p in cands]}")
    return cands[0]


def _strip_comments(text):
    return re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)


def resolve_flags(text, flags):
    """Replace If[flag, A, B] (flag a plain symbol in ``flags``) by A or B, as SARAH would."""
    if not flags:
        return text
    out, i = [], 0
    pat = re.compile(r"If\s*\[\s*([A-Za-z]\w*)\s*,")
    while True:
        m = pat.search(text, i)
        if not m:
            out.append(text[i:])
            return "".join(out)
        if m.group(1) not in flags:
            out.append(text[i:m.end()])
            i = m.end()
            continue
        depth, j, parts, cur = 1, m.end(), [], m.end()
        while j < len(text) and depth:
            ch = text[j]
            if ch in "[{(":
                depth += 1
            elif ch in "]})":
                depth -= 1
            elif ch == "," and depth == 1:
                parts.append(text[cur:j])
                cur = j + 1
            j += 1
        parts.append(text[cur:j - 1])
        branch = parts[0] if flags[m.group(1)] else (parts[1] if len(parts) > 1 else "")
        out.append(text[i:m.start()] + branch)
        i = j


def _rows(text, kind):
    out = {}
    for m in re.finditer(kind + r"\[\[\d+\]\]\s*=\s*\{(.*?)\};", text, flags=re.S):
        row = _norm(m.group(1))
        out[row.split(",")[0]] = row
    return out


_TERM = re.compile(r"(\\\[[A-Za-z]+\]|[A-Za-z][A-Za-z0-9]*)\s*(?:/\s*\d+\s*)?\s+"
                   r"((?:conj\[\w+\]|\w+)(?:\.(?:conj\[\w+\]|\w+))+)")


def lagrangian_terms(text):
    """{(coupling, 'f1.f2...')} found in the Lagrangian definitions (fields sorted: the order
    of the fields in a product does not change the term)."""
    out = set()
    for c, (fs, _) in contraction_terms(text).items():
        out.add((c, ".".join(sorted(fs.split(".")))))
    return out


def _norm_def(item):
    """{X, 0} (a part with zero coefficient) is the same as {0, 0}."""
    return re.sub(r"\{[A-Za-z]\w*,0\}", "{0,0}", item)


def _definition(text, key):
    span = _list_span(text, f"DEFINITION[EWSB][{key}]")
    if span is None:
        return set()
    body = text[span[0] + 1:span[1]]
    items, depth, cur = [], 0, ""
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            items.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        items.append(cur)
    return {_norm_def(_norm(i)) for i in items if _norm(i)}


def _canon_value(v):
    v = _norm(v)
    m = re.fullmatch(r"\{([^{},]*)\}", v)
    return m.group(1) if m else v


def _entries(text, header):
    text = _strip_comments(text)
    span = _list_span(text, header)
    if span is None:
        return {}
    out = {}
    for name, a, b in _top_entries(text, *span):
        e = text[a + 1:b]
        o = e[e.find("{") + 1:e.rfind("}")] if "{" in e else ""
        opts = {}
        for kv in re.split(r",\s*(?=[A-Za-z.]+\s*->)", o):
            if "->" in kv:
                k, v = kv.split("->", 1)
                opts[k.strip()] = _canon_value(v)
        out[name] = opts
    return out


def _assign(text, name):
    m = re.search(re.escape(name) + r"\s*=\s*", text)
    if not m:
        return None
    start = text.index("{", m.end() - 1)
    return text[start:_scan_close(text, start) + 1]


def _pairs(block):
    """'{{1, a}, {2, b}}' -> {('1','a'), ...};  '{a, b}' -> {'a','b'}."""
    if block is None:
        return set()
    inner = block[1:-1]
    if "{" in inner:
        return {tuple(_norm(x).split(",", 1)) for x in re.findall(r"\{([^{}]*)\}", inner)}
    return {_norm(x) for x in inner.split(",") if _norm(x)}


def _gauge_only(main):
    """Names that in a model file are gauge eigenstates mixed by MatterSector, or parts of a
    VEV decomposition with zero coefficient: an EWSB particle entry for them is unused."""
    out = set()
    span = _list_span(main, "DEFINITION[EWSB][MatterSector]")
    if span:
        body = main[span[0]:span[1]]
        for m in re.finditer(r"\{\{([^{}]*)\},\s*\{\w+,\s*\w+\}\}", body):
            out |= {re.sub(r"conj\[(\w+)\]", r"\1", x.strip()) for x in m.group(1).split(",")}
    for m in re.finditer(r"\{(\w+),\s*0\s*\}", main):
        out.add(m.group(1))
    return out


def contraction_terms(text):
    """{coupling: (fields 'a.conj[b]...', contraction expression or None)} of a model file."""
    body = _strip_comments(text)
    defs = {m.group(1): m.group(2) for m in re.finditer(r"(\w+)\s*=\s*((?:(?:epsTensor|Delta)\[[^\]]*\]\s*)+);", body)}
    out = {}
    lag_vars = set(re.findall(r"\b(\w+)\s*=", body))
    for m in re.finditer(r"\b(\w+)\s*=\s*(.*?);", body, flags=re.S):
        name = m.group(1)
        if not (name.startswith("Lag") or name.startswith("V") or "Lag" in name):
            continue
        for t in re.finditer(r"((?:[A-Za-z]|\\\[[A-Za-z]+\])(?:\w|\\\[[A-Za-z]+\])*)(?:\s*/\s*\d+)?\s+"
                             r"((?:conj\[\w+\]|\w+)(?:\.(?:conj\[\w+\]|\w+))+)(?:\s+(\w+))?", m.group(2)):
            cont = t.group(3)
            out[t.group(1)] = (t.group(2), defs.get(cont) if cont else None)
    return out


def coupling_renames(gen_text, ref_text):
    """{reference coupling: generated coupling} for the terms of the two model files that are the same term under
    another name: the same fields in the same order with the same contraction, or else the same fields in any order,
    when exactly one term of each file without a partner of the same name has that structure. Two YAMLs of one model
    written by different hands (the agent's S1 and the battery's LQS1HM) name their couplings differently."""
    G, R = contraction_terms(gen_text), contraction_terms(ref_text)
    pair = lambda c, fs: (c, ".".join(sorted(fs.split("."))))
    same = {pair(c, fs) for c, (fs, _) in G.items()} & {pair(c, fs) for c, (fs, _) in R.items()}
    g_left = {c: v for c, v in G.items() if pair(c, v[0]) not in same}
    r_left = {c: v for c, v in R.items() if pair(c, v[0]) not in same}
    out = {}
    for key in (lambda fs, e: (fs, _norm(e) if e else None), lambda fs, e: ".".join(sorted(fs.split(".")))):
        gk, rk = {}, {}
        for c, (fs, e) in g_left.items():
            gk.setdefault(key(fs, e), []).append(c)
        for c, (fs, e) in r_left.items():
            rk.setdefault(key(fs, e), []).append(c)
        for k, rs in rk.items():
            gs = gk.get(k, [])
            if len(rs) == 1 and len(gs) == 1 and rs[0] != gs[0]:
                out[rs[0]] = gs[0]
        g_left = {c: v for c, v in g_left.items() if c not in out.values()}
        r_left = {c: v for c, v in r_left.items() if c not in out}
    return out


def rename_couplings(text, renames):
    """The text with every coupling of ``renames`` (reference name -> generated name) written under its generated
    name, also as the SPheno input it gives (``<name>Input``, ``<name>IN``)."""
    keys = sorted(renames, key=len, reverse=True)
    for i, old in enumerate(keys):              # through placeholders, so that a swap (A <-> B) stays a swap
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(old) + r"(?=(?:Input|IN)?(?![A-Za-z0-9]))", f"\x00{i}\x00", text)
    for i, old in enumerate(keys):
        text = text.replace(f"\x00{i}\x00", renames[old])
    return text


def _links_from_expr(expr):
    """'epsTensor[lef1, lef2] Delta[lef1b, lef3]' -> [(1, 2, 1), (1, 3, 1)] (field positions)."""
    out = {}
    for a, b in re.findall(r"(?:epsTensor|Delta)\[\s*lef(\d)\w*\s*,\s*lef(\d)\w*\s*\]", expr):
        k = (int(a), int(b))
        out[k] = out.get(k, 0) + 1
    return [(a, b, n) for (a, b), n in out.items()]


def compare_contractions(model, gen_text, ref_text, renames=None):
    """Explicit SU(2) contractions compared numerically (needs the YAML model for the
    tensor form of the fields). ``renames``: reference coupling -> generated coupling (``coupling_renames``).
    Returns (structural, info)."""
    to_ref = {v: k for k, v in (renames or {}).items()}
    import numpy as np
    from . import contractions as ct
    from .sarah_gen_util import fname
    S, I = [], []
    byname = {fname(f): n for n, f in model.fields.items()}
    G, R = contraction_terms(gen_text), contraction_terms(ref_text)
    fermions = {fname(f) for f in model.fields.values() if f.is_fermion}
    for c, (fs, _) in R.items():
        nu = nd = 0
        for x in fs.split("."):
            m = re.fullmatch(r"conj\[(\w+)\]", x)
            if (m.group(1) if m else x) in fermions:
                nd, nu = (nd + 1, nu) if m else (nd, nu + 1)
        if nu % 2 or nd % 2:
            S.append(tr("Reference: the term of {0} ({1}) is not Lorentz invariant: it mixes a conjugated fermion with an unconjugated one (ψ†χ needs σ^μ)", c, fs))

    def fields_of(s):
        out = []
        for x in s.split("."):
            m = re.fullmatch(r"conj\[(\w+)\]", x)
            nm = m.group(1) if m else x
            if nm not in byname:
                return None
            out.append((byname[nm], bool(m)))
        return out

    rng = np.random.default_rng(7)
    samples = [ct._random_values(model, rng) for _ in range(6)]
    us = [ct._random_su2(rng) for _ in range(6)]

    def values(fl, expr, transformed=False):
        pairs = ct.parse_sarah_expr(expr)
        rk = ct._ranks(model, fl)
        used = [0] * len(fl)
        try:
            for a, sa, b, sb, _ in pairs:
                used[a - 1] += 1
                used[b - 1] += 1
                assert sa < rk[a - 1] and sb < rk[b - 1]
            if used != rk:
                return None
        except (AssertionError, IndexError, TypeError):
            return None
        return np.array([ct.evaluate_pairs(model, fl, pairs, x, u if transformed else None)
                         for x, u in zip(samples, us)])

    ref_vals = {}
    for c, (fs, expr) in R.items():
        fl = fields_of(fs)
        if fl is None or expr is None:
            continue
        v = values(fl, expr)
        if v is None:
            S.append(tr("Contraction of {0} in the reference: it does not use the field indices correctly", c))
            continue
        if np.max(np.abs(v)) < 1e-10:
            S.append(tr("Contraction of {0} in the reference: it is identically zero", c))
            continue
        vt = values(fl, expr, transformed=True)
        if np.max(np.abs(vt - v)) > 1e-8 * np.max(np.abs(v)):
            S.append(tr("Contraction of {0} in the reference: it is not SU(2) invariant (it joins indices of the same type with Delta or of different type with epsTensor)", c))
            continue
        ref_vals[c] = (tuple(sorted(fl)), v)
    # couplings of the reference that multiply proportional invariants
    keys = {}
    for c, (k, v) in ref_vals.items():
        keys.setdefault(k, []).append((c, v))
    for k, lst in keys.items():
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                (c1, v1), (c2, v2) = lst[i], lst[j]
                ratio = v2 / v1
                if np.allclose(ratio, ratio[0], rtol=1e-8):
                    S.append(tr("Reference: {0} multiplies the same invariant as {1} (factor {2:.6g}): they are not independent", c2, c1, ratio[0].real))
    for c, (fs, expr) in G.items():
        rc = to_ref.get(c, c)
        if expr is None or rc not in R:
            continue
        rf, rexpr = R[rc]
        fl = fields_of(fs)
        if sorted(rf.split(".")) != sorted(fs.split(".")):
            continue                              # different products (reported with the Lagrangian)
        if rexpr is None:
            I.append(tr("Contraction of {0}: explicit in hepmate, automatic in the reference", c))
            continue
        if rc not in ref_vals or fl is None:
            continue
        vg = values(fl, expr)
        if vg is None:
            continue
        ratio = vg / ref_vals[rc][1]
        if np.allclose(ratio, ratio[0], rtol=1e-8):
            f = ratio[0].real
            if abs(f - 1) > 1e-8:
                I.append(tr("Contraction of {0}: proportional to the reference one (factor {1:.6g})", c, f))
        else:
            S.append(tr("Contraction of {0}: different from the reference one (not proportional)", c))
    return S, I


def compare_models(gen_dir, ref_dir, flags=None, model=None):
    """Return (structural, info): two lists of human-readable differences.

    ``flags``: {symbol: bool} used to resolve If[symbol, A, B] in the reference files
    (e.g. {'selfdual': True}), as the variables set before loading the model in SARAH.
    """
    gen_dir, ref_dir = Path(gen_dir), Path(ref_dir)
    S, I = [], []
    rd = lambda path: resolve_flags(path.read_text(encoding="utf-8", errors="replace"), flags or {})
    g = _strip_comments(_main_file(gen_dir).read_text(encoding="utf-8", errors="replace"))
    r = _strip_comments(rd(_main_file(ref_dir)))

    gg, rg = set(_rows(g, r"Gauge").values()), set(_rows(r, r"Gauge").values())
    for x in sorted(rg - gg):
        S.append(tr("Gauge: reference has {0}", x))
    for x in sorted(gg - rg):
        S.append(tr("Gauge: hepmate has {0}", x))
    for kind in ("FermionFields", "ScalarFields"):
        G, R = _rows(g, kind), _rows(r, kind)
        for n in sorted(set(G) | set(R)):
            if G.get(n) != R.get(n):
                msg = f"{kind} {n}: referencia {R.get(n, '-')} | hepmate {G.get(n, '-')}"
                gc, rc = (G.get(n) or "").split(","), (R.get(n) or "").split(",")
                # components given by a tensor variable on both sides (multiplets with d >= 4):
                # only the variable names differ; the tensors are compared through the contractions
                tensors = (len(gc) == len(rc) and gc[:2] + gc[3:] == rc[:2] + rc[3:]
                           and re.fullmatch(r"[A-Za-z]\w*", gc[2] or "") and re.fullmatch(r"[A-Za-z]\w*", rc[2] or ""))
                (I if tensors else S).append(msg + (tr(" (only the tensor name changes)") if tensors else ""))
    renames = coupling_renames(g, r)
    for old, new in sorted(renames.items()):
        I.append(tr("Lagrangian: coupling {0} of the reference is {1} in hepmate (the same term, renamed)", old, new))
    G, R = lagrangian_terms(g), lagrangian_terms(rename_couplings(r, renames))
    for c, f in sorted(R - G):
        S.append(tr("Lagrangian: missing in hepmate {0} {1}", c, f))
    for c, f in sorted(G - R):
        S.append(tr("Lagrangian: extra in hepmate {0} {1}", c, f))
    if model is not None:
        s2, i2 = compare_contractions(model, g, r, renames)
        S += s2
        I += i2
    for key in ("GaugeSector", "VEVs", "MatterSector", "DiracSpinors"):
        G, R = _definition(g, key), _definition(r, key)
        for x in sorted(R - G):
            S.append(tr("{0}: reference has {1}", key, x))
        for x in sorted(G - R):
            S.append(tr("{0}: hepmate has {1}", key, x))

    generated_text = "\n".join(x.read_text(encoding="utf-8", errors="replace") for x in gen_dir.glob("*.m"))

    def used(name):                       # referenced anywhere in the generated files?
        return re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", generated_text) is not None

    for fname, headers in (("parameters.m", ["ParameterDefinitions"]),
                           ("particles.m", ["ParticleDefinitions[GaugeES]", "ParticleDefinitions[EWSB]"])):
        gp, rp = gen_dir / fname, ref_dir / fname
        if not (gp.exists() and rp.exists()):
            continue
        gt, rt = gp.read_text(encoding="utf-8", errors="replace"), rename_couplings(rd(rp), renames)
        weyl = set(_entries(gt, "WeylFermionAndIndermediate"))
        main = _strip_comments(_main_file(gen_dir).read_text(encoding="utf-8", errors="replace"))
        in_main = lambda n: re.search(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", main) is not None
        for h in headers:
            G, R = _entries(gt, h), _entries(rt, h)
            for n in sorted(set(R) - set(G)):
                if fname == "parameters.m" and not used(n):
                    I.append(tr("{0}: {1} is missing, but no generated file uses it", fname, n))
                elif h.endswith("[EWSB]") and n in _gauge_only(r):
                    I.append(tr("{0} {1}: {2} is missing (in the reference it is not a mass eigenstate: a mixing component or the null part of a VEV)", fname, h, n))
                elif h.endswith("[GaugeES]") and (n in weyl or not in_main(n)):
                    I.append(tr("{0} {1}: {2} is missing (", fname, h, n) + (tr("it is in WeylFermionAndIndermediate)") if n in weyl
                                                          else tr("it does not appear in the generated model)")))
                else:
                    S.append(tr("{0} {1}: {2} is missing", fname, h, n))
            for n in sorted(set(G) - set(R)):
                I.append(f"{fname} {h}: entrada adicional {n}")
            for n in sorted(set(G) & set(R)):
                for k in sorted(set(G[n]) | set(R[n])):
                    if G[n].get(k) == R[n].get(k):
                        continue
                    if k == "Description" and reserved_description_changed(R[n].get(k), G[n].get(k)):
                        S.append(tr("{0} {1}: Description reference={2} | hepmate={3} (SARAH identifies special "
                                    "particles and parameters by this text)", fname, n, R[n].get(k, "-"), G[n].get(k, "-")))
                        continue
                    if k in COSMETIC:
                        continue
                    if k == "Goldstone" and re.sub(r"\[\{1\}\]$", "", G[n].get(k, "")) == \
                            re.sub(r"\[\{1\}\]$", "", R[n].get(k, "")):
                        continue                     # Ah[{1}] and Ah name the same state
                    msg = f"{fname} {n}: {k} referencia={R[n].get(k, '-')} | hepmate={G[n].get(k, '-')}"
                    # structural: both define a physical property differently (a missing option
                    # takes SARAH's default); gauge eigenstates only matter through their names
                    structural = (k in ("PDG", "Goldstone", "ElectricCharge") and k in R[n] and k in G[n]
                                  and not h.endswith("[GaugeES]"))
                    (S if structural else I).append(msg)

    gs, rs = gen_dir / "SPheno.m", ref_dir / "SPheno.m"
    if gs.exists() and rs.exists():
        gt = _strip_comments(gs.read_text(encoding="utf-8", errors="replace"))
        rt = _strip_comments(rename_couplings(rd(rs), renames))
        gm = {i for i, _ in _pairs(_assign(gt, "MINPAR"))}
        rm = {i for i, _ in _pairs(_assign(rt, "MINPAR"))}
        if gm != rm:
            S.append(tr("SPheno MINPAR: indices reference {0} | hepmate {1}", sorted(rm, key=int), sorted(gm, key=int)))
        for name in ("ParametersToSolveTadpoles", "ListDecayParticles"):
            G, R = _pairs(_assign(gt, name)), _pairs(_assign(rt, name))
            if G != R:
                S.append(f"SPheno {name}: referencia {sorted(R)} | hepmate {sorted(G)}")
        G = {a for a, *_ in _pairs(_assign(gt, "BoundaryLowScaleInput"))}
        R = {a for a, *_ in _pairs(_assign(rt, "BoundaryLowScaleInput"))}
        if G != R:
            S.append(tr("SPheno BoundaryLowScaleInput: only reference {0} | only hepmate {1}", sorted(R - G), sorted(G - R)))
        G, R = _pairs(_assign(gt, "DEFINITION[MatchingConditions]")), _pairs(_assign(rt, "DEFINITION[MatchingConditions]"))
        if G != R:
            S.append(f"SPheno MatchingConditions: referencia {sorted(R)} | hepmate {sorted(G)}")
    return S, I
