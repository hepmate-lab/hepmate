"""The parameter point of a model in the names of its Lagrangian (``parameters:`` block of the YAML).

One block holds the point, with the names of the ``lagrangian:`` terms of the YAML::

    parameters:
      lambda1: 0.25
      lambda5: 1.0e-10
      mu_eta2: 5.0e4
      M_N: [300, 400, 500]                      # diagonal; a full matrix is also accepted
      y_N: [["6.09535e-2", "-2.06998e-2+1.28434e-3i", ...], ...]

Named points: a ``points:`` block holds further points, each with only what changes with respect
to ``parameters:`` (the base point, called ``base``)::

    points:
      tev:
        lambda5: 1.0e-9
        mu_eta2: 2.5e7
        M_N: [1000, 2000, 3000]           # a whole coupling, or one element: "M_N[1]": 1000

Every command that works at a point takes ``--point NAME`` (:func:`read`); the point of the EFT chain
is ``matchete: {point: NAME}``. A point changes Lagrangian parameters only: the SPheno switches
(``SPHENOINPUT``...) are global (``sarah.spheno.input``).

HEPmate derives from it both chains:

* the SPheno input (:func:`to_slha`): couplings without generation indices go to ``MINPAR``
  (and ``IMMINPAR``), matrices and vectors to ``<BLOCK>IN`` / ``IM<BLOCK>IN``, with the indices
  reordered as SARAH writes them (:func:`hepmate.sarah_gen.spheno_info` knows which is which);
* the point of the EFT chain (:func:`matchete_values`), in the same layout as ``matchete.point``.

Layout of a coupling with generation indices: one index per field with ``gen > 1`` of the term, in
the order the fields are written in the ``lagrangian:`` entry of the YAML (the order Matchete uses;
SARAH's own order, scalars first, is handled here). Complex numbers are written as strings ``"a+bi"``.

A coupling whose term has the same field twice (with generations) only enters through its part with the
symmetry of the gauge contraction of the two copies (:func:`pair_symmetry`): a Majorana mass ``N N`` or
``k* ec ec`` is a symmetric matrix (a plain list is its diagonal), ``L L h`` (SU(2) contracted with epsilon)
an antisymmetric one (zero diagonal; it can be given whole or by its entries with i < j, the others
following from f = -f^T). ``sarah.couplings.<c>.symmetry`` (symmetric, antisymmetric or none) declares it
by hand; it is needed when both contractions exist, and an error when it contradicts a definite one. The
SPheno input holds the whole matrix (:func:`mirror_entries`): SARAH's SPheno reads the matrix as given and
its vertices use M + M^T (or f - f^T), so writing only half of it would halve the off-diagonal entries.

Names accepted in a scan or a fit (:func:`entries`), as aliases of SPheno input entries:

* ``lambda5`` (a coupling without indices), ``y_N[1,2]`` (one element; real part), ``Im(y_N[1,2])``
  (imaginary part), ``M_N[2]`` (diagonal element of a symmetric matrix, i.e. ``M_N[2,2]``);
  ``M_N[1,2]`` and ``M_N[2,1]`` are the same element of a symmetric matrix (SPheno input ``1 2`` and
  ``2 1``); ``f[2,1]`` of an antisymmetric matrix is ``-f[1,2]`` (setting it sets ``f[1,2]`` to minus the
  value); its diagonal elements are zero and are not parameters;
* SARAH symbols in ``MINPAR`` that are not Lagrangian couplings (gauge couplings of an extra U(1),
  VEVs, ``MZp``, ``TanBeta``).

Parameters fixed by the tadpole equations (``sarah.spheno.tadpoles``; by default the coefficient of
``|phi|^2`` of each field with a VEV) and the SM Yukawas (matched to the SM inputs by SPheno) are
not inputs: giving them is an error.
"""
import re
from dataclasses import dataclass

import numpy as np

from .i18n import t as tr


# --------------------------------------------------------------------------- numbers
def number(x):
    """YAML value -> complex ('1e-3+2e-4i', 0.5, [..]) (lists kept as nested lists)."""
    if isinstance(x, (list, tuple)):
        return [number(y) for y in x]
    if isinstance(x, str):
        s = x.replace(" ", "").replace("I", "i").replace("i", "j")
        try:
            return complex(s)
        except ValueError:
            raise ValueError(tr("Bad number '{0}': use e.g. 0.5, 1e-3 or \"1e-3+2e-4i\"", x))
    if isinstance(x, bool) or not isinstance(x, (int, float, complex)):
        raise ValueError(tr("Bad number '{0}': use e.g. 0.5, 1e-3 or \"1e-3+2e-4i\"", x))
    return complex(x)


def _plain(c):
    """complex -> float when real (YAML/JSON friendly)."""
    c = complex(c)
    return c.real if c.imag == 0 else c


# --------------------------------------------------------------------------- what each name is
@dataclass
class Spec:
    name: str                 # YAML coupling name (or SARAH symbol for non-coupling MINPAR entries)
    kind: str                 # 'minpar', 'matrix', 'tadpole', 'sm', 'none'
    real: bool = True
    minpar: int = None        # MINPAR index
    block: str = None         # matrix: SLHA block without 'IN' (e.g. 'YN')
    dims: tuple = ()          # matrix: number of generations of each index (YAML order)
    perm: tuple = ()          # matrix: perm[k] = YAML index position of the k-th SLHA index
    symmetry: str = ""        # matrix with the same field twice: 'symmetric', 'antisymmetric' or '' (general)
    fields: tuple = ()        # fields with generations (YAML order)

    @property
    def symmetric(self):
        return self.symmetry == SYM

    @property
    def antisymmetric(self):
        return self.symmetry == ANTI

    @property
    def sign(self):
        """Factor between the entries [i,j] and [j,i] (0 for a general matrix)."""
        return {SYM: 1, ANTI: -1}.get(self.symmetry, 0)


SYM, ANTI = "symmetric", "antisymmetric"
SYMMETRIES = (SYM, ANTI, "none")


def _repeated_char(model, content):
    """Joint character of a list of (field, conj) with repeated entries (as in checks.term_info)."""
    from collections import Counter
    from .groups import mul, sym_power, tensor_power
    from .spec import field_char
    ch = None
    for (n, cj), k in Counter(content).items():
        f = model.fields[n]
        base = field_char(model, f, cj)
        part = sym_power(base, k) if k > 1 and not f.is_fermion and f.gen == 1 else tensor_power(base, k)
        ch = part if ch is None else mul(ch, part)
    return ch


def _pair(model, t):
    """Positions of the two copies of the same field (same conjugation) of term ``t`` when they are its only
    fields with generations; else None."""
    fl = [tuple(x) for x in t["fields"]]
    pos = [i for i, (n, _) in enumerate(fl) if model.fields[n].gen > 1]
    return pos if len(pos) == 2 and fl[pos[0]] == fl[pos[1]] else None


def pair_symmetry(model, t):
    """Symmetry in flavour of the coupling of term ``t`` when the term has the same field (and the same
    conjugation) twice and no other field with generations: 'symmetric', 'antisymmetric', 'both' (the
    gauge contraction can be either: it must be declared) or None (no such pair, or no invariant).

    Under the exchange of the two copies the operator O_ab picks up the symmetry of the invariant tensor of
    the gauge contraction (for two Weyl fermions the Lorentz contraction and the Grassmann sign cancel), so
    only the part of the coupling with that symmetry enters. Counted with characters: invariants in
    Sym^2(R) x rest and in Lambda^2(R) x rest."""
    from .groups import mul, singlet_mult, sym_power, tensor_power
    from .spec import field_char
    pos = _pair(model, t)
    if pos is None:
        return None
    fl = [tuple(x) for x in t["fields"]]
    n, cj = fl[pos[0]]
    base = field_char(model, model.fields[n], cj)
    sym = sym_power(base, 2)
    anti = {w: m - sym.get(w, 0) for w, m in tensor_power(base, 2).items()}
    anti = {w: m for w, m in anti.items() if m}
    rest = [x for i, x in enumerate(fl) if i not in pos]
    rc = _repeated_char(model, rest) if rest else None
    counts = []
    for ch in (sym, anti):
        if not ch:
            counts.append(0)
            continue
        counts.append(singlet_mult(mul(ch, rc) if rc is not None else ch, model.ns))
    ns, na = counts
    if ns and na:
        return "both"
    return SYM if ns else ANTI if na else None


def coupling_symmetry(model, t, opt=None):
    """The symmetry of a matrix coupling with the same field twice ('symmetric', 'antisymmetric' or '' for a
    general matrix): from the gauge contraction (:func:`pair_symmetry`) or from
    ``sarah.couplings.<c>.symmetry``. ValueError if the declaration is not one of SYMMETRIES or contradicts the
    contraction."""
    opt = ((model.sarah.get("couplings", {}) or {}).get(t["coupling"]) or {}) if opt is None else opt
    found = pair_symmetry(model, t)
    declared = opt.get("symmetry")
    if declared is None:
        return found if found in (SYM, ANTI) else ""
    declared = str(declared).strip().lower()
    if declared not in SYMMETRIES:
        raise ValueError(tr("sarah.couplings.{0}.symmetry: '{1}' is not one of {2}", t["coupling"], declared,
                            ", ".join(SYMMETRIES)))
    if declared != "none" and _pair(model, t) is None:
        raise ValueError(tr("sarah.couplings.{0}.symmetry: only a term with the same field twice (and no other "
                            "field with generations) can be {1}", t["coupling"], declared))
    if found in (SYM, ANTI) and declared != found:
        raise ValueError(tr("sarah.couplings.{0}.symmetry is {1}, but the gauge contraction of the two equal "
                            "fields of its term makes it {2} (only that part of the coupling enters)",
                            t["coupling"], declared, found))
    return "" if declared == "none" else declared


def specs(model):
    """{name: Spec} for every coupling of the Lagrangian and every MINPAR entry."""
    from .sarah_gen import spheno_info, _is_flavored
    from .sarah_gen_util import cname, plain
    from .split import _flavored_order
    try:
        info = spheno_info(model)
    except ValueError:
        info = {"minpar": [], "tadpoles": [], "sm_matched": []}
    minpar = {sym: i for i, sym in info["minpar"]}
    tad = set(info["tadpoles"])
    sm = {n for n, _ in info["sm_matched"]}
    copts = model.sarah.get("couplings", {}) or {}
    out = {}
    for t in model.declared:
        c = t["coupling"]
        if c in out:
            continue
        try:
            sym = cname(model, c)
        except ValueError:
            sym = c
        opt = copts.get(c, {}) or {}
        has_fermion = any(model.fields[n].is_fermion for n, _ in t["fields"])
        real = bool(opt.get("real", not has_fermion))
        if sym in tad:
            out[c] = Spec(c, "tadpole", real)
        elif sym in sm:
            out[c] = Spec(c, "sm", real)
        elif _is_flavored(model, t):
            yaml_pos = [i for i, (n, _) in enumerate(t["fields"]) if model.fields[n].gen > 1]
            sarah_pos = _flavored_order(model, t)
            names = [t["fields"][i][0] for i in yaml_pos]
            out[c] = Spec(c, "matrix", real, block=str(opt.get("block", plain(sym).upper())),
                          dims=tuple(model.fields[n].gen for n in names),
                          perm=tuple(yaml_pos.index(p) for p in sarah_pos),
                          symmetry=coupling_symmetry(model, t, opt), fields=tuple(names))
        elif sym in minpar:
            out[c] = Spec(c, "minpar", real, minpar=minpar[sym])
        else:
            out[c] = Spec(c, "none", real)
    known = {cname_safe(model, c) for c in out}
    for i, sym in info["minpar"]:
        if sym not in known:                     # gauge couplings, VEVs, MZp, TanBeta
            out[sym] = Spec(sym, "minpar", True, minpar=i)
    return out


def cname_safe(model, c):
    from .sarah_gen_util import cname
    try:
        return cname(model, c)
    except ValueError:
        return c


def _not_input(model, s):
    if s.kind == "tadpole":
        return tr("{0} is fixed by the tadpole equations (sarah.spheno.tadpoles), it is not an input. "
                  "To give it instead of another parameter, list that one in sarah.spheno.tadpoles and "
                  "regenerate the SARAH and SPheno code (expert option)", s.name)
    if s.kind == "sm":
        return tr("{0} is an SM parameter: SPheno takes it from the SM inputs (SMINPUTS), not from parameters:",
                  s.name)
    return tr("{0} is not an input of the SPheno code generated for this model", s.name)


# --------------------------------------------------------------------------- the parameters: block
BASE = "base"                       # name of the point given by the ``parameters:`` block


def raw_block(model):
    return dict(getattr(model, "parameters", None) or {})


def point_names(model):
    """['base', <named points>]."""
    return [BASE] + [k for k in (getattr(model, "points", None) or {}) if k != BASE]


def check_point(model, point):
    """The name of the point (None -> 'base'); ValueError if the YAML has no such point."""
    point = BASE if point in (None, "") else str(point)
    if point != BASE and point not in (getattr(model, "points", None) or {}):
        raise ValueError(tr("Unknown point '{0}': the YAML has {1}", point, ", ".join(point_names(model))))
    return point


def read(model, block=None, point=None):
    """The point -> {name: complex or numpy array (YAML layout)}; checked.

    ``block`` replaces the ``parameters:`` block (used by tests and by the scan); ``point`` names a
    point of ``points:``: its entries are applied on top of the base point, a whole coupling
    replacing the base value and ``"M_N[1]"`` or ``"Im(y_N[1,2])"`` changing one element."""
    base = raw_block(model) if block is None else dict(block)
    point = check_point(model, point)
    sp = specs(model)
    out = {}
    for name, v in base.items():
        out[str(name)] = _read_one(model, sp, str(name), v, "parameters")
    if point == BASE:
        return out
    for key, v in (model.points[point] or {}).items():
        key = str(key)
        where = "points." + point
        if "[" in key or "(" in key:                      # one element of a matrix / the imaginary part
            x = number(v)
            if isinstance(x, list) or x.imag != 0:
                raise ValueError(tr("{0}: {1} is one real number (use Im(...) for the imaginary part)", where, key))
            out = set_value(model, out, key, x.real, sp)
        else:
            out[key] = _read_one(model, sp, key, v, where)
    return out


def _read_one(model, sp, name, v, where):
    s = sp.get(name)
    if s is None:
        raise ValueError(tr("{0}: unknown name '{1}' (use the coupling names of the lagrangian: block)", where, name))
    if s.kind not in ("minpar", "matrix"):
        raise ValueError(_not_input(model, s))
    return _value(s, v)


def _value(s, v):
    x = number(v)
    if s.kind == "minpar":
        if isinstance(x, list):
            raise ValueError(tr("parameters: {0} has no generation indices: give one number", s.name))
        if s.real and x.imag != 0:
            raise ValueError(tr("parameters: {0} is real (it has no imaginary part)", s.name))
        return x
    a = np.array(x, dtype=complex)
    if a.ndim == 0:
        raise ValueError(tr("parameters: {0} needs a {1} array", s.name, "x".join(map(str, s.dims))))
    if s.symmetric and a.ndim == 1:
        a = np.diag(a)
    if a.shape != s.dims:
        raise ValueError(tr("parameters: {0} has shape {1}, expected {2}", s.name,
                            "x".join(map(str, a.shape)), "x".join(map(str, s.dims))))
    tol = 1e-12 * max(1.0, float(np.max(np.abs(a))) if a.size else 1.0)
    if s.symmetric and np.max(np.abs(a - a.T)) > tol:
        raise ValueError(tr("parameters: {0} is a symmetric matrix (same field twice): [i,j] and [j,i] must agree",
                            s.name))
    if s.antisymmetric:
        if np.max(np.abs(np.diag(a))) > tol:
            raise ValueError(tr("parameters: {0} is an antisymmetric matrix (the gauge contraction of its two equal "
                                "fields is antisymmetric): its diagonal must be zero", s.name))
        if not np.any(np.tril(a, -1)):
            a = a - a.T                       # only the entries with i < j were given
        elif np.max(np.abs(a + a.T)) > tol:
            raise ValueError(tr("parameters: {0} is an antisymmetric matrix (the gauge contraction of its two equal "
                                "fields is antisymmetric): [j,i] must be -[i,j] (or give only the entries with i < j)",
                                s.name))
    if s.real and np.any(a.imag != 0):
        raise ValueError(tr("parameters: {0} is real (it has no imaginary part)", s.name))
    return a


# --------------------------------------------------------------------------- SPheno input
def _slha_key(s, idx):
    """YAML-ordered 1-based index tuple -> SLHA key (SARAH order)."""
    return tuple(idx[p] for p in s.perm)


def to_slha(model, values):
    """{name: value} -> [(BLOCK, key, value)] for the SPheno input (original model; entries of
    couplings split into generations for SARAH are translated later by hepmate.split)."""
    sp = specs(model)
    out = []
    for name, v in values.items():
        s = sp[name]
        if s.kind == "minpar":
            c = complex(v)
            out.append(("MINPAR", (s.minpar,), c.real))
            if c.imag != 0:
                out.append(("IMMINPAR", (s.minpar,), c.imag))
            continue
        a = np.asarray(v, dtype=complex)
        imag = not s.real and bool(np.any(a.imag != 0))
        for idx in np.ndindex(*a.shape):
            if s.sign and (idx[0] > idx[1] or (s.antisymmetric and idx[0] == idx[1])):
                continue                       # the other half is written by mirror_entries
            key = _slha_key(s, tuple(i + 1 for i in idx))
            out.append((s.block + "IN", key, float(a[idx].real)))
            if imag:
                # only when some imaginary part is non-zero: SPheno then needs MODSEL 5 = 2 (set by
                # hepmate.steps.spheno), and without it would print "Ignoring block IM..."
                out.append(("IM" + s.block + "IN", key, float(a[idx].imag)))
    return out


def without_value(model, values, assignments=()):
    """Input parameters of SPheno (couplings of the Lagrangian given through MINPAR or <BLOCK>IN) that neither
    ``values`` (the point) nor the SPheno ``assignments`` (BLOCK, key, value) set: SPheno takes them as 0 from
    SARAH's template (17 Dec 2026: an agent left out the Higgs quartic and SPheno stopped with "negative mass squared
    present")."""
    given = {(str(b).upper(), tuple(k) if isinstance(k, (list, tuple)) else (k,)) for b, k, _ in assignments}
    blocks = {b for b, _ in given}
    out = []
    for name, s in specs(model).items():
        if s.kind not in ("minpar", "matrix") or name in values:
            continue
        if s.kind == "minpar" and ("MINPAR", (s.minpar,)) in given:
            continue
        if s.kind == "matrix" and (s.block + "IN").upper() in blocks:
            continue
        out.append(name)
    return out


def mirror_entries(model, assignments):
    """SPheno input entries with the other half of every symmetric or antisymmetric matrix: after each entry
    [i,j] (i != j) of such a block (``<BLOCK>IN`` or ``IM<BLOCK>IN``) comes [j,i] with the same value (or minus
    it), so that the last entry given for either one fixes both. SARAH's SPheno reads a matrix as given (the
    entries not given keep the template's values) and its vertices use M + M^T or f - f^T. A non-zero diagonal
    entry of an antisymmetric matrix is an error. Other entries are returned unchanged."""
    sp = None
    blocks = {}
    out = []
    for block, key, value in assignments:
        b = str(block).upper()
        if sp is None and b.endswith("IN"):
            sp = specs(model)
            for s in sp.values():
                if s.kind == "matrix" and s.sign and len(s.dims) == 2:
                    blocks[s.block.upper() + "IN"] = blocks["IM" + s.block.upper() + "IN"] = s
        s = blocks.get(b)
        key = tuple(key)
        if s is None or len(key) != 2:
            out.append((block, key, value))
            continue
        if key[0] == key[1]:
            if s.antisymmetric and float(value) != 0:
                raise ValueError(tr("{0} {1}: {2} is antisymmetric, its diagonal entries are zero",
                                    block, " ".join(map(str, key)), s.name))
            out.append((block, key, value))
            continue
        out.append((block, key, value))
        out.append((block, key[::-1], -value if s.antisymmetric else value))
    return out


def slha_assignments(model, point=None):
    """SPheno input entries of the point (empty without a ``parameters:`` block)."""
    return to_slha(model, read(model, point=point)) if raw_block(model) else []


def eft_point(model):
    """Name of the point of the EFT chain: ``matchete: {point: NAME}``, else 'base'. A ``matchete.point``
    given as a dictionary (the old form) is not a named point: it is labelled 'matchete'."""
    p = (model.eft or {}).get("point")
    if isinstance(p, dict):
        return "matchete"
    return check_point(model, p) if p else BASE


# --------------------------------------------------------------------------- names in scans and fits
_NAME = re.compile(r"^\s*(?:(Re|Im)\(\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[([0-9,\s]+)\])?\s*(\))?\s*$")


def is_lagrangian_name(name):
    """SLHA entries are written BLOCK.i[.j]; anything else is a name of the Lagrangian."""
    return not re.fullmatch(r"[A-Za-z0-9_]+(?:\.[+-]?\d+)+", str(name).strip())


def parse_name(name):
    """'y_N[1,2]' -> ('y_N', (1, 2), 're'); 'Im(y_N[1,2])' -> (..., 'im'); 'lambda5' -> ('lambda5', (), 're')."""
    m = _NAME.match(str(name))
    if not m or bool(m.group(1)) != bool(m.group(4)):
        raise ValueError(tr("Bad parameter name '{0}': use e.g. lambda5, y_N[1,2], Im(y_N[1,2]) or M_N[1]", name))
    idx = tuple(int(x) for x in m.group(3).replace(" ", "").split(",") if x) if m.group(3) else ()
    return m.group(2), idx, (m.group(1) or "re").lower()


def entries(model, name, sp=None):
    """SPheno input entries [(BLOCK, key)] that a Lagrangian name stands for (see the module doc). For a
    symmetric or antisymmetric matrix the entry is [i,j] with i <= j (the other half is written by
    :func:`mirror_entries`); :func:`signed_entries` gives the sign of the value."""
    return [(b, k) for b, k, _ in signed_entries(model, name, sp)]


def signed_entries(model, name, sp=None):
    """[(BLOCK, key, sign)]: the SPheno input entry of a Lagrangian name and the factor (1 or -1) between the
    value of the name and that of the entry (-1 for ``f[2,1]`` of an antisymmetric f, whose entry is ``1 2``)."""
    sp = specs(model) if sp is None else sp
    base, idx, part = parse_name(name)
    s = sp.get(base)
    if s is None:
        raise ValueError(tr("Unknown parameter '{0}': not a coupling of the lagrangian: block nor a MINPAR entry", name))
    if s.kind not in ("minpar", "matrix"):
        raise ValueError(_not_input(model, s))
    if part == "im" and s.real:
        raise ValueError(tr("{0} is real: Im(...) is not an input", base))
    if s.kind == "minpar":
        if idx:
            raise ValueError(tr("{0} has no generation indices", base))
        return [("IMMINPAR" if part == "im" else "MINPAR", (s.minpar,), 1)]
    if s.symmetric and len(idx) == 1:
        idx = (idx[0], idx[0])
    if len(idx) != len(s.dims):
        raise ValueError(tr("{0} needs {1} indices, e.g. {0}[{2}]", base, len(s.dims),
                            "1,2" if s.antisymmetric else ",".join("1" * len(s.dims))))
    if any(not 1 <= i <= d for i, d in zip(idx, s.dims)):
        raise ValueError(tr("{0}: index out of range (dimensions {1})", name, "x".join(map(str, s.dims))))
    if s.antisymmetric and idx[0] == idx[1]:
        raise ValueError(tr("{0}: {1} is antisymmetric, its diagonal elements are zero (not parameters)", name, base))
    sign = 1
    if s.sign and idx[0] > idx[1]:
        idx, sign = idx[::-1], s.sign            # the entry [i,j] with i < j; [j,i] follows (mirror_entries)
    block = ("IM" if part == "im" else "") + s.block + "IN"
    return [(block, _slha_key(s, idx), sign)]


def set_value(model, values, name, x, sp=None):
    """Copy of ``values`` ({name: value}, as from :func:`read`) with the Lagrangian name set to ``x``."""
    sp = specs(model) if sp is None else sp
    entries(model, name, sp)                              # checks the name
    base, idx, part = parse_name(name)
    s = sp[base]
    new = dict(values)
    if s.kind == "minpar":
        old = complex(new.get(base, 0))
        new[base] = complex(x, old.imag) if part == "re" else complex(old.real, x)
        return new
    a = np.array(new.get(base, np.zeros(s.dims, dtype=complex)), dtype=complex)
    if s.symmetric and len(idx) == 1:
        idx = (idx[0], idx[0])
    pos = tuple(i - 1 for i in idx)
    targets = [(pos, 1)] + ([(pos[::-1], s.sign)] if s.sign and pos[0] != pos[1] else [])
    for p, f in targets:
        a[p] = complex(f * x, a[p].imag) if part == "re" else complex(a[p].real, f * x)
    new[base] = a
    return new


def get_value(model, values, name, sp=None):
    """The real number that a Lagrangian name (as in scans: ``lambda5``, ``M_N[1]``, ``Im(y_N[1,2])``) or an SPheno
    input entry (``MINPAR.5``) has at a point ({name: value}, as from :func:`read`). None if the point does not
    set it."""
    if not is_lagrangian_name(name):
        from .scan import entry_key
        block, key = entry_key(name)
        for b, k, v in mirror_entries(model, to_slha(model, values)):
            if b == block and tuple(k) == tuple(key):
                return float(v)
        return None
    sp = specs(model) if sp is None else sp
    entries(model, name, sp)                              # checks the name
    base, idx, part = parse_name(name)
    if base not in values:
        return None
    s = sp[base]
    if s.kind == "minpar":
        c = complex(values[base])
        return c.real if part == "re" else c.imag
    a = np.asarray(values[base], dtype=complex)
    if s.symmetric and len(idx) == 1:
        idx = (idx[0], idx[0])
    c = a[tuple(i - 1 for i in idx)]
    return float(c.real if part == "re" else c.imag)


# --------------------------------------------------------------------------- EFT chain
def matchete_values(model, values=None, point=None):
    """{coupling: value} for the EFT chain (the layout of the old ``matchete.point`` dictionary)."""
    values = read(model, point=point) if values is None else values
    sp = specs(model)
    out = {}
    for name, v in values.items():
        if sp[name].kind == "matrix":
            out[name] = [[_plain(x) for x in row] for row in np.asarray(v)] if np.ndim(v) == 2 \
                else [_plain(x) for x in np.ravel(v)]
        elif name in {t["coupling"] for t in model.declared}:
            out[name] = _plain(v)
    return out


def sm_only(model, names):
    """Names of couplings whose terms have only SM fields (the EFT chain uses Matchete's SM)."""
    from .analysis import sm_fields
    sm = set(sm_fields(model).values())
    return sorted({t["coupling"] for t in model.declared
                   if t["coupling"] in names and all(n in sm for n, _ in t["fields"])})


# --------------------------------------------------------------------------- Majorana masses
def takagi(B, tol=1e-12):
    """Takagi factorization of a complex symmetric matrix: unitary U with U^T B U = diag(m), m >= 0.

    A diagonal B keeps its order (only phases); otherwise the masses come out in ascending order."""
    B = np.asarray(B, dtype=complex)
    n = B.shape[0]
    scale = max(np.max(np.abs(B)), 1e-300)
    if np.max(np.abs(B - np.diag(np.diag(B)))) <= tol * scale:
        d = np.diag(B)
        U = np.diag(np.exp(-0.5j * np.angle(d)))
        return U, np.abs(d)
    w, V = np.linalg.eigh(B.conj().T @ B)                 # singular values squared, ascending
    s = np.sqrt(np.clip(w, 0, None))
    U = np.zeros((n, n), dtype=complex)
    i = 0
    while i < n:                                          # degenerate singular values in blocks
        j = i + 1
        while j < n and abs(s[j] - s[i]) <= 1e-9 * max(s[-1], 1e-300):
            j += 1
        Vb = V[:, i:j]
        C = Vb.T @ B @ Vb                                 # complex symmetric, C^H C = s^2 1
        if j - i == 1:
            U[:, i] = Vb[:, 0] * np.exp(-0.5j * np.angle(C[0, 0]))
        elif s[i] <= tol * scale:
            U[:, i:j] = Vb                                # zero masses: any basis
        else:
            W = C / s[i]                                  # unitary and symmetric
            rng = np.random.default_rng(0)
            t = rng.normal()
            _, O = np.linalg.eigh(W.real + t * W.imag)    # Re W, Im W commute: real orthogonal O
            ph = np.diag(O.T @ W @ O)
            U[:, i:j] = Vb @ O @ np.diag(np.exp(-0.5j * np.angle(ph)))
        i = j
    D = U.T @ B @ U
    if np.max(np.abs(D - np.diag(np.diag(D)))) > 1e-8 * scale:
        raise ValueError(tr("Takagi factorization failed (numerically degenerate masses?)"))
    return U, np.real(np.diag(D))


# --------------------------------------------------------------------------- a point written back as YAML
def entry_name(model, block, key, sp=None):
    """The Lagrangian name (as in scans) of an SPheno input entry: ('MINPAR', (5,)) -> 'lambda5', ('IMYNIN', (2, 1))
    -> 'Im(y_N[1,2])' (indices in the order of the YAML), ('MNIN', (1, 1)) -> 'M_N[1]'. None if the entry is not
    the input of a parameter of the Lagrangian (a switch, an SM input, an unknown block)."""
    sp = specs(model) if sp is None else sp
    block, key = str(block).upper(), tuple(int(k) for k in key)
    for s in sp.values():
        if s.kind == "minpar":
            if block in ("MINPAR", "IMMINPAR") and key == (s.minpar,):
                return f"Im({s.name})" if block == "IMMINPAR" else s.name
            continue
        if s.kind != "matrix" or block not in (s.block + "IN", "IM" + s.block + "IN") or len(key) != len(s.dims):
            continue
        for idx in np.ndindex(*s.dims):
            one = tuple(i + 1 for i in idx)
            if s.antisymmetric and one[0] == one[1]:
                continue
            if _slha_key(s, one) == key:
                el = f"{s.name}[{one[0]}]" if s.symmetric and one[0] == one[1] else f"{s.name}[{','.join(map(str, one))}]"
                return f"Im({el})" if block.startswith("IM") else el
    return None


def _yaml_number(c):
    """complex -> float, or the string 'a+bi' (the form of parameters:)."""
    c = complex(c)
    if c.imag == 0:
        return float(c.real)
    return f"{float(c.real)!r}{'+' if c.imag >= 0 else '-'}{abs(float(c.imag))!r}i"


ELEMENTS_MAX = 3                  # a matrix with more changed numbers than this is written whole


def point_entries(model, values, base=None, sp=None):
    """What a named point of ``points:`` needs to hold so that, on top of the base point, it gives ``values``
    ({name: value}, as from :func:`read`): {key: YAML value}, in the order of ``values``. A coupling that changes
    is written whole (a number, a list, a matrix; complex numbers as 'a+bi'), or as single elements
    (``"M_N[1]"``, ``"y_N[1,2]"``, ``"Im(y_N[1,2])"``) when at most ELEMENTS_MAX numbers of a matrix change."""
    sp = specs(model) if sp is None else sp
    base = read(model) if base is None else base
    out = {}
    for name, v in values.items():
        s = sp[name]
        if s.kind == "minpar":
            if name not in base or complex(base[name]) != complex(v):
                out[name] = _yaml_number(v)
            continue
        a = np.asarray(v, dtype=complex)
        b = np.asarray(base[name], dtype=complex) if name in base else None
        if b is not None and np.array_equal(a, b):
            continue
        changed = []
        if b is not None:
            for idx in np.ndindex(*a.shape):
                if s.sign and (idx[0] > idx[1] or (s.antisymmetric and idx[0] == idx[1])):
                    continue
                one = tuple(i + 1 for i in idx)
                el = f"{name}[{one[0]}]" if s.symmetric and one[0] == one[1] else f"{name}[{','.join(map(str, one))}]"
                if a[idx].real != b[idx].real:
                    changed.append((el, float(a[idx].real)))
                if a[idx].imag != b[idx].imag:
                    changed.append((f"Im({el})", float(a[idx].imag)))
        if b is not None and len(changed) <= ELEMENTS_MAX:
            out.update(changed)
        elif s.symmetric and np.count_nonzero(a - np.diag(np.diag(a))) == 0:
            out[name] = [_yaml_number(x) for x in np.diag(a)]
        elif a.ndim == 1:
            out[name] = [_yaml_number(x) for x in a]
        else:
            out[name] = _nested(a)
    return out


def _nested(a):
    if a.ndim == 1:
        return [_yaml_number(x) for x in a]
    return [_nested(x) for x in a]
