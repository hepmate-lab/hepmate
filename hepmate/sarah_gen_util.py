"""Small helpers shared by the SARAH generator modules."""
import re
from fractions import Fraction

from .groups import irrep_weights, dim_of
from .i18n import t as tr

# Mathematica symbols that cannot be used as field or parameter names
RESERVED = {
    "C", "D", "E", "I", "N", "O", "K", "Pi", "Re", "Im", "Abs", "Sin", "Cos", "Tan",
    "Exp", "Log", "Sqrt", "List", "Set", "Plus", "Times", "Power", "Complex", "Real",
    "Integer", "Rational", "True", "False", "Null", "Print", "Table", "Range", "Sum",
    "Product", "Max", "Min", "Dot", "Cross", "Tr", "Det", "Conjugate", "Transpose",
    "Inverse", "Module", "Block", "If", "Do", "For", "While", "Function", "Symbol",
    "String", "Number", "Length", "First", "Last", "Rest", "Map", "Apply", "Select",
    # 11 Dec 2026: a triplet named Dt (Mathematica's total derivative) broke SARAH and left it hanging. Symbols of
    # Mathematica that look like names of particles or couplings; the rest are caught in Mathematica itself before
    # Start[] (sarah_symbols and HEPMATE_RESERVED in hepmate.steps.sarah_run).
    "Dt", "Det", "Div", "Grad", "Curl", "Gamma", "Beta", "Zeta", "Erf", "Sign", "Mod", "Floor", "Ceiling", "Round",
    "Norm", "Arg", "Mean", "Total", "Count", "Line", "Point", "Text", "Style", "Key", "Keys", "Values", "Head",
    "Part", "Span", "Out", "In", "Label", "Root", "Solve", "Limit", "Series", "Element", "Hold", "Unique", "Clear",
    "Remove", "Get", "Put", "Save", "Run", "Begin", "End", "Return", "Break", "Throw", "Catch", "Check", "Interval",
    "Plot", "Graph", "Image", "Sound", "Black", "White", "Red", "Blue", "Green", "Gray", "Yellow", "Orange",
    "Purple", "Pink", "Brown", "Cyan", "Magenta", "Top", "Bottom", "Left", "Right", "Center", "Large", "Small",
    "Medium", "Tiny", "All", "None", "Automatic", "Infinity", "Degree", "Catalan", "Glaisher", "EulerGamma",
    "GoldenRatio", "Indeterminate", "Missing", "Failure", "Factorial", "Binomial", "Erfc", "Sec", "Csc", "Cot",
    "Sinh", "Cosh", "Tanh", "ArcSin", "ArcCos", "ArcTan", "Factor", "Expand", "Simplify", "Together", "Apart",
    "Cases", "Position", "Union", "Join", "Append", "Prepend", "Sort", "Reverse", "Flatten", "Partition", "Order",
    "Dimensions", "Array", "Diagonal", "Eigenvalues", "Eigenvectors", "Integrate", "Derivative", "Exponent",
}

# Symbols that SARAH localises with Block[] (dynamic scope) in routines that evaluate the model: while they run, a
# particle, field or parameter of the same name loses its definitions. MakeVertexListFun (Package/deriveModel.m,
# Block[{s1,s2,s3,s4,s5,s6,fin,iteration,starttime}], SARAH 4.15) computes every vertex: a leptoquark whose
# component was called s1 got no vertex at all, so SPheno had no coupling of it (no decays, no loop corrections, no
# contribution to any observable), with no error (15 Dec 2026; with s1lq the same model is fine). Case-sensitive, as
# in Mathematica (S1 is fine).
SARAH_BLOCK_LOCALS = {"s1", "s2", "s3", "s4", "s5", "s6", "fin", "iteration", "starttime"}

STD_GAUGE = {("U1", None): ("B", "hypercharge", "g1", False),
             ("SU", 2): ("WB", "left", "g2", True),
             ("SU", 3): ("G", "color", "g3", False)}


# ----------------------------------------------------------------------------
# Utilities
# ----------------------------------------------------------------------------
def _symbol(sym, what):
    if not re.fullmatch(r"(?:[A-Za-z]|\\\[[A-Za-z]+\])(?:[A-Za-z0-9]|\\\[[A-Za-z]+\])*", sym):
        raise ValueError(tr("'{0}' ({1}) is not a valid Mathematica symbol (only letters and digits, starting with a letter)", sym, what))
    if sym in RESERVED:
        raise ValueError(tr("'{0}' ({1}) is a reserved Mathematica symbol; define 'sarah: {{name: ...}}' for that field/coupling", sym, what))
    return sym


def fname(f):
    return _symbol(str(f.sarah.get("name", f.name)), tr("field {0}", f.name))


# Names that SARAH's Fortran routines use for their own variables (the RGEs: Subroutine rgeN(len, T, GY, F), g(N),
# q, loop indices; kont everywhere). Fortran is case-insensitive: a coupling f clashed with F (Zee model, 11 Dec 2026).
# lambda: a variable of Boundaries_<Model>.f90 ("Symbol 'lambda' conflicts with symbol from module
# 'model_data_...'", a Higgs quartic called lambda, 17 Dec 2026).
FORTRAN_LOCAL = {"f", "t", "gy", "len", "g", "q", "kont", "i1", "i2", "i3", "i4",
                 "j1", "j2", "j3", "j4", "j5", "j6", "j7", "lambda"}
SM_COUPLING_NAMES = ("Yu", "Yd", "Ye")


def _base_cname(model, coupling):
    opt = model.sarah.get("couplings", {}).get(coupling, {}) or {}
    default = re.sub(r"[^A-Za-z0-9]", "", coupling)
    return _symbol(str(opt.get("name", default)), tr("coupling {0}", coupling)), "name" in opt


def _cnames(model):
    """{coupling: SARAH name} for every coupling of the model, unique without regard to case (SARAH's names are
    Fortran variables; 11 Dec 2026: y_E -> yE clashed with the SM's Ye) and different from the names of SARAH's
    own Fortran variables (FORTRAN_LOCAL). A default name that clashes gets 'P' (as kappa -> kappaP for SPheno); a
    name given in sarah.couplings that clashes is an error. The SM Yukawas keep their names."""
    cache = getattr(model, "_hepmate_cnames", None)
    if cache is not None:
        return cache
    order = list(dict.fromkeys(t["coupling"] for t in model.declared))
    order.sort(key=lambda c: _base_cname(model, c)[0] not in SM_COUPLING_NAMES)
    taken, out = set(), {}
    bases = {c: _base_cname(model, c)[0].lower() for c in order}
    for c in order:
        base, explicit = _base_cname(model, c)
        others = {b for o, b in bases.items() if o != c}
        cand, k = base, 0
        while cand.lower() in taken or cand.lower() in FORTRAN_LOCAL or (k and cand.lower() in others):
            if explicit:
                raise ValueError(tr("The SARAH name {0} of the coupling {1} clashes with another name (Fortran does "
                                    "not tell capitals from small letters) or with a variable of SARAH's code: "
                                    "choose another one in sarah.couplings.", base, c))
            k += 1
            cand = base + ("P" if k == 1 else f"P{k}")
        taken.add(cand.lower())
        out[c] = cand
    try:
        object.__setattr__(model, "_hepmate_cnames", out)
    except (AttributeError, TypeError):
        pass
    return out


def cname(model, coupling):
    names = _cnames(model)
    if coupling in names:
        return names[coupling]
    return _base_cname(model, coupling)[0]


def model_name(model):
    return str(model.sarah.get("model_name", re.sub(r"\W", "", model.name) or "Model"))


def _esc(s):
    """Escape a string for Mathematica (backslashes and quotes)."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


def _ascii(s, fallback):
    s = str(s)
    return s if s.isascii() else fallback


def frac(x):
    x = Fraction(x)
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def sarah_rep(partition, n):
    """SU(n) representation in SARAH's convention (dimension; negative if conjugated)."""
    d = dim_of(irrep_weights(partition))
    if n == 2 or d == 1:
        return str(d)
    conj = tuple(partition[0] - partition[n - 1 - i] for i in range(n))
    if conj == tuple(partition):
        return str(d)                                 # self-conjugate
    dyn = [partition[i] - partition[i + 1] for i in range(n - 1)]
    if dyn == [1] + [0] * (n - 2):
        return str(d)
    if dyn == [0] * (n - 2) + [1]:
        return str(-d)
    if n == 3:
        return str(d) if dyn[0] > dyn[1] else str(-d)
    return "{" + ", ".join(map(str, dyn)) + "}"


def plain(sym):
    """Symbol usable inside other names: '\\[Lambda]' -> 'Lambda'."""
    return re.sub(r"\\\[([A-Za-z]+)\]", r"\1", sym)


GREEK_SHORT = {"Lambda": "l", "CapitalLambda": "L", "CapitalSigma": "Sig", "Sigma": "sig",
               "CapitalPhi": "Phi", "Phi": "phi", "CurlyPhi": "phi", "CapitalDelta": "Del",
               "Delta": "del", "Chi": "Chi", "Mu": "mu", "Kappa": "k", "Alpha": "al",
               "Beta": "be", "Gamma": "ga", "Epsilon": "eps", "Theta": "th", "Eta": "eta",
               "Rho": "rho", "Tau": "tau", "Omega": "om", "Xi": "xi", "Zeta": "z", "Nu": "nu"}


GREEK_MEDIUM = {"Lambda": "Lam", "Mu": "Mu"}


def short_plain(sym, room=6):
    """ASCII form of a symbol for output names, as short as needed to fit ``room``:
    '\\[Lambda]1' -> 'Lambda1' -> 'Lam1';  '\\[Lambda]H\\[CapitalPhi]p' -> 'lHPhip'."""
    full = plain(sym)
    if len(full) <= room:
        return full
    med = re.sub(r"\\\[([A-Za-z]+)\]",
                 lambda m: GREEK_MEDIUM.get(m.group(1), GREEK_SHORT.get(m.group(1), m.group(1)[:3])), sym)
    if len(med) <= room:
        return med
    return re.sub(r"\\\[([A-Za-z]+)\]", lambda m: GREEK_SHORT.get(m.group(1), m.group(1)[:3]), sym)


def _strip_norm(t):
    """Remove an overall normalisation like '/Sqrt[2]' after a matrix of components."""
    return re.sub(r"\}\s*/\s*Sqrt\[\d+\]\s*$", "}", str(t).strip())


def is_matrix(text):
    return _strip_norm(text).startswith("{{")


def matrix_entries(text):
    """'{{a, b}, {-conj[b], conj[a]}}/Sqrt[2]' -> [['a','b'], ['-conj[b]','conj[a]']]."""
    t = _strip_norm(text)
    rows = re.findall(r"\{([^{}]*)\}", t[1:-1])
    return [[x.strip() for x in r.split(",") if x.strip()] for r in rows]


def bare(entry):
    """'-conj[eR4]' -> ('eR4', True, True): name, conjugated?, minus sign?"""
    e = entry.strip()
    neg = e.startswith("-")
    e = e.lstrip("-").strip()
    m = re.fullmatch(r"conj\[(\w+)\]", e)
    return (m.group(1), True, neg) if m else (e, False, neg)


def comp_entries(text):
    """'{uL, dL}' -> ['uL','dL'];  'conj[dR]' -> ['conj[dR]'];  'H' -> ['H'];
    '{-eR4, vR4}' -> ['eR4','vR4'] (signs dropped). Matrices: use matrix_entries."""
    t = str(text).strip()
    if t.startswith("conj["):
        return [t]
    out = []
    for x in t.strip("{} ").split(","):
        x = x.strip()
        if x:
            out.append(x.lstrip("-").strip())
    return out


def _comp_names(text):
    """Independent component names: '{uL, dL}' -> ['uL','dL'];  'conj[dR]' -> ['dR'];
    '{{P0, Pp}, {-conj[Pp], conj[P0]}}/Sqrt[2]' -> ['P0','Pp']."""
    if is_matrix(text):
        out = []
        for row in matrix_entries(text):
            for e in row:
                n, _, _ = bare(e)
                if n not in out:
                    out.append(n)
        return out
    t = str(text).strip()
    m = re.fullmatch(r"conj\[(.*)\]", t)
    if m:
        t = m.group(1)
    t = t.strip("{} ")
    out = []
    for x in t.split(","):
        x = x.strip().lstrip("-").strip()
        m2 = re.fullmatch(r"conj\[(.*)\]", x)
        x = m2.group(1) if m2 else x
        if x and x not in out:
            out.append(x)
    return out


def _suffix(q):
    q = Fraction(q)
    return {Fraction(1): "p", Fraction(0): "0", Fraction(-1): "m"}.get(q, "q" + frac(q).replace("/", "o").replace("-", "n"))


# ----------------------------------------------------------------------------
# SU(2) multiplets of dimension >= 4: symmetric tensors with doublet indices
# ----------------------------------------------------------------------------
TENSOR_SUFFIX = ["", "b", "c", "d", "e", "f", "g", "h", "i", "j"]   # SARAH: lef1, lef1b, ...


def su2_dim(model, f):
    """Dimension of f under the SU(2) of T3 (single SU(2)_L factor); 1 otherwise."""
    su2 = model.electric.get("T3_of")
    if not isinstance(su2, str):
        return 1
    lab = str(f.reps.get(su2, "1"))
    return int(lab) if lab.isdigit() else 1


def _binom(n, k):
    from math import comb
    return comb(n, k)


def nplet_info(model, f):
    """Symmetric-tensor form of an SU(2)_L multiplet with d >= 4 components, as SARAH needs it
    (the multiplet is a rank d-1 tensor with doublet indices; entry with k indices equal to
    2 holds the component with T3 = (d-1)/2 - k, normalised by 1/sqrt(binomial(d-1, k))).

    For a real multiplet (Y = 0, d odd) the negative-charge components are the conjugates of
    the positive ones and the phases satisfy T* = s eps...eps T (s = -(-1)^((d-1)/2)), so that
    the tensor is a real representation; the neutral component is real.
    Returns None for d < 4.
    """
    d = su2_dim(model, f)
    if d < 3 or not model.electric.get("Y_of"):
        return None
    given = f.sarah.get("components")
    if d == 3:
        if given and is_matrix(str(given)):
            return None                        # triplet written by hand as a matrix: as given
        return _triplet_info(model, f)
    n = d - 1
    y = Fraction(f.charges[model.electric["Y_of"]])
    qs = [Fraction(n, 2) - k + y for k in range(d)]
    base = fname(f)

    def auto(q):
        if q.denominator != 1:
            return base + _suffix(q)
        q = int(q)
        return f"{base}{q}" if q > 0 else (f"{base}0" if q == 0 else f"{base}M{-q}")

    names = None
    if given:
        names = [x.strip() for x in str(given).strip("{} ").split(",") if x.strip()]
    real = bool(f.real)
    if real:
        if y != 0 or d % 2 == 0:
            raise ValueError(tr("{0}: a real SU(2) multiplet needs Y = 0 and odd dimension", f.name))
        half = n // 2
        if names and len(names) == d:
            names = names[:half + 1]
        if names and len(names) != half + 1:
            raise ValueError(tr("{0}: for a real {1}-plet give {2} components (from positive charge to neutral) in sarah.components", f.name, d, half + 1))
        pos = names or [auto(q) for q in qs[:half + 1]]
        entries = pos + [f"conj[{x}]" for x in reversed(pos[:half])]
        sigma = -(-1) ** half
        coef = []
        for k in range(d):
            if k < half:
                coef.append(1j)
            elif k == half:
                coef.append(1j * (-1) ** half)
            else:
                coef.append(sigma * (-1) ** (n - k) * (-1j))
        neutral = pos[half]
    else:
        if names and len(names) != d:
            raise ValueError(tr("{0}: sarah.components must have {1} components", f.name, d))
        entries = names or [auto(q) for q in qs]
        coef = [1] * d
        neutral = next((e for e, q in zip(entries, qs) if q == 0), None)
    var = f"tensor{base[0].upper()}{base[1:]}"
    idx = [f"mcI{i}" for i in range(1, n + 1)]

    def term(c, e, k):
        cs = {1: "", -1: "-", 1j: "I ", -1j: "-I "}[c]
        b = _binom(n, k)
        return f"{cs}{e}" + (f"/Sqrt[{b}]" if b != 1 else "")

    elems = [term(c, e, k) for k, (c, e) in enumerate(zip(coef, entries))]
    code = [f"(* {d}-plet {base}: rank-{n} symmetric tensor of SU(2) doublet indices *)",
            f"{var} = Table[0, " + ", ".join(["{2}"] * n) + "];",
            f"Do[{var}[[{', '.join(idx)}]] = {{{', '.join(elems)}}}[[Count[{{{', '.join(idx)}}}, 2] + 1]], "
            + ", ".join(f"{{{i}, 1, 2}}" for i in idx) + "];"]
    return {"d": d, "rank": n, "entries": entries, "charges": qs, "coef": coef, "var": var,
            "code": code, "real": real, "neutral": neutral, "kind": "sym", "types": ["u"] * n,
            "row": var}


def _triplet_info(model, f):
    """SU(2)_L triplet as SARAH's adjoint 2x2 matrix M^i_j (first index covariant like a
    doublet, second contravariant): {{t0/Sqrt[2], t+}, {t-, -t0/Sqrt[2]}} with the
    components of charge Y+1, Y, Y-1. Real triplet (Y = 0): t- = conj[t+], M hermitian and
    t0 real (as in SARAH's SM+Triplet model)."""
    y = Fraction(f.charges[model.electric["Y_of"]])
    qs = [y + 1, y, y - 1]
    base = fname(f)

    def auto(q):
        if q.denominator != 1:
            return base + _suffix(q)
        q = int(q)
        return f"{base}{q}" if q > 0 else (f"{base}0" if q == 0 else f"{base}M{-q}")

    given = f.sarah.get("components")
    names = [x.strip() for x in str(given).strip("{} ").split(",") if x.strip()] if given else None
    real = bool(f.real)
    if real:
        if y != 0:
            raise ValueError(tr("{0}: a real triplet needs Y = 0", f.name))
        pos = (names[:2] if names else None) or [auto(q) for q in qs[:2]]
        entries = [pos[0], pos[1], f"conj[{pos[0]}]"]
    else:
        if names and len(names) != 3:
            raise ValueError(tr("{0}: sarah.components must have 3 components (from highest to lowest charge)", f.name))
        entries = names or [auto(q) for q in qs]
    tp, t0, tm = entries
    row = f"{{{{{t0}/Sqrt[2], {tp}}}, {{{tm}, -{t0}/Sqrt[2]}}}}"
    neutral = next((e for e, q in zip(entries, qs) if q == 0), None)
    return {"d": 3, "rank": 2, "entries": entries, "charges": qs, "coef": [1, 1, 1], "var": None,
            "code": [], "real": real, "neutral": neutral, "kind": "adj", "types": ["u", "d"],
            "row": row}


def _singlet_component(model, f):
    """The component of a scalar SU(2) singlet (gauge singlet, or with colour or charge) without 'components': the field's name in small letters (S -> s, as
    in SARAH's own singlet models), or with a 0 if that is the same name. It cannot be the name of the field: with
    field and component both called S, SARAH's MakeCHep stopped on Extract::psl1 and then hung for an hour
    (singlet dark matter written by an agent, 14 Dec 2026; MakeSPheno was not affected). Nor one of
    SARAH_BLOCK_LOCALS: S1 -> s10, not s1 (15 Dec 2026)."""
    base = fname(f)
    taken = {str(g.sarah.get("name", g.name)) for g in model.fields.values()} | set(RESERVED) | SARAH_BLOCK_LOCALS
    taken |= {str(g.sarah.get("components")) for g in model.fields.values() if g is not f and g.sarah.get("components")}
    cand = base.lower() if base.lower() != base else base + "0"
    while cand in taken:
        cand += "0"
    return cand


def components(model, f):
    info = nplet_info(model, f)
    if info:
        return "{" + ", ".join(info["entries"]) + "}"
    c = f.sarah.get("components")
    gauge_singlet = all(dim_of(irrep_weights(p)) == 1 for p in f.partitions)
    if c:
        if not f.is_fermion and gauge_singlet and str(c).strip() == fname(f):
            raise ValueError(tr("the component of the scalar {0} has the name of the field ({1}): SARAH's MakeCHep "
                                "then hangs; give it another name in 'sarah: {{components: ...}}'", f.name, fname(f)))
        return str(c)
    if not f.is_fermion and gauge_singlet:
        return _singlet_component(model, f)
    if not f.is_fermion and model.electric.get("T3_of") and str(f.reps.get(model.electric["T3_of"], "1")) == "1":
        # an SU(2) singlet with colour or charge (the leptoquark S1, a charged singlet): the same rule (S1 -> s10,
        # since s1 is one of SARAH_BLOCK_LOCALS); 14 Dec 2026, an agent had to add the component by hand
        return _singlet_component(model, f)
    if not f.is_fermion and model.electric.get("T3_of"):
        su2 = model.electric["T3_of"]
        d = int(f.reps.get(su2, "1")) if f.reps.get(su2, "1").isdigit() else 1
        if d == 2:
            y = f.charges[model.electric["Y_of"]]
            qs = [Fraction(1, 2) + y, Fraction(-1, 2) + y]
            return "{" + ", ".join(fname(f) + _suffix(q) for q in qs) + "}"
    raise ValueError(tr("Define 'sarah: {{components: ...}}' for the field {0}", f.name))


