"""Model specification (YAML) -> Python objects.

Convention: all fermions are given as LEFT-HANDED Weyl spinors (right-handed
fields enter through their conjugate: u^c, d^c, e^c, N^c...). Scalars are complex
unless marked ``real: true``.
"""
from dataclasses import dataclass, field
from fractions import Fraction
import yaml

from .groups import parse_rep, irrep_weights
from .i18n import t as tr


def _frac(x):
    return Fraction(str(x))


@dataclass
class Field:
    name: str
    spin: Fraction                 # 0 or 1/2
    gen: int
    reps: dict                     # SU factor -> label
    partitions: list               # one partition per SU factor
    charges: dict                  # gauge U(1) -> charge
    glob: dict                     # global symmetry -> integer charge
    real: bool = False
    sarah: dict = field(default_factory=dict)   # options for the SARAH generator
    latex: str = ""                # LaTeX name (reports)
    sm: object = None              # True/False forces (not) being an SM field; None: by quantum numbers
    comps: list = field(default_factory=list)   # LaTeX names of the SU(2)_L components (reports), optional

    @property
    def is_fermion(self):
        return self.spin != 0

    @property
    def dim(self):                 # mass dimension of the field
        return Fraction(3, 2) if self.is_fermion else Fraction(1)


@dataclass
class Model:
    name: str
    su: list                       # [(name, N)]
    u1: list                       # [name]
    globals: list                  # [(name, 'Z'|'U1', n)]
    fields: dict
    declared: list                 # declared Lagrangian terms
    electric: dict = field(default_factory=dict)
    sarah: dict = field(default_factory=dict)   # global options for SARAH
    global_opts: dict = field(default_factory=dict)   # name -> {"gauged": bool, "pq": bool}
    values: dict = field(default_factory=dict)        # numerical values of couplings (analyses)
    eft: dict = field(default_factory=dict)           # options for the EFT matching (Matchete)
    parameters: dict = field(default_factory=dict)    # the base parameter point, in Lagrangian names (hepmate.params)
    points: dict = field(default_factory=dict)        # named points: {name: changes with respect to parameters:}

    @property
    def ns(self):
        return [n for _, n in self.su]


def parse_field_ref(model, text):
    """'H*' / 'H†' -> (name, conj)."""
    t = str(text).strip()
    conj = t.endswith("*") or t.endswith("†")
    if conj:
        t = t[:-1]
    if t not in model.fields:
        raise ValueError(tr("Unknown field '{0}' in a Lagrangian term", text))
    if model.fields[t].real:
        conj = False
    return (t, conj)


def load_model(path):
    with open(path, encoding="utf-8") as fh:
        d = yaml.safe_load(fh)
    return model_from_dict(d)


def load_model_text(text):
    """The model of a YAML text (``load_model`` of a file's content, e.g. a snapshot taken when a step starts)."""
    return model_from_dict(yaml.safe_load(text))


def model_from_dict(d):
    su, u1 = [], []
    for g in d["gauge"]:
        if g["type"].upper() == "SU":
            su.append((g["name"], int(g["N"])))
        elif g["type"].upper() == "U1":
            u1.append(g["name"])
        else:
            raise ValueError(tr("Unknown gauge type: {0}", g['type']))
    globals_ = []
    for g in d.get("global", []) or []:
        kind = g["kind"].upper()
        globals_.append((g["name"], kind, int(g.get("n", 0))))
    fields = {}
    for f in d["fields"]:
        reps = {n: str(f.get("rep", {}).get(n, "1")) for n, _ in su}
        extra = set(f.get("rep", {})) - {n for n, _ in su}
        if extra:
            raise ValueError(tr("{0}: unknown SU groups {1}", f['name'], extra))
        parts = [parse_rep(reps[n], N) for n, N in su]
        charges = {n: _frac(f.get("charge", {}).get(n, 0)) for n in u1}
        extra = set(f.get("charge", {})) - set(u1)
        if extra:
            raise ValueError(tr("{0}: unknown U(1)s {1}", f['name'], extra))
        glob = {n: int(f.get("global", {}).get(n, 0)) for n, _, _ in globals_}
        spin = _frac(f["spin"])
        if spin not in (0, Fraction(1, 2)):
            raise ValueError(tr("{0}: spin must be 0 or 1/2", f['name']))
        fields[f["name"]] = Field(f["name"], spin, int(f.get("gen", 1)), reps,
                                  parts, charges, glob, bool(f.get("real", False)),
                                  dict(f.get("sarah", {}) or {}), str(f.get("latex", "") or ""),
                                  f.get("sm", None), [str(x) for x in (f.get("components", []) or [])])
    model = Model(d.get("name", "modelo"), su, u1, globals_, fields, [],
                  d.get("electric", {}) or {}, dict(d.get("sarah", {}) or {}),
                  {g["name"]: {"gauged": bool(g.get("gauged", False)), "pq": bool(g.get("pq", False))}
                   for g in (d.get("global", []) or [])},
                  {str(k): float(v) for k, v in (d.get("values", {}) or {}).items()},
                  dict(d.get("matchete", d.get("eft", {})) or {}),
                  dict(d.get("parameters", {}) or {}),
                  {str(k): dict(v or {}) for k, v in (d.get("points", {}) or {}).items()})
    for t in d.get("lagrangian", []) or []:
        model.declared.append({
            "coupling": t.get("coupling", "?"),
            "fields": [parse_field_ref(model, x) for x in t["fields"]],
            "raw": list(t["fields"]),
            "note": t.get("note", ""),
            "factor": str(t.get("factor", "1")),
            "contraction": t.get("contraction"),
        })
    return model


def field_char(model, f, conj):
    """Joint character (all SU factors) of a field or its conjugate."""
    from .groups import conj_weights, joint_char
    parts = []
    for p in f.partitions:
        w = irrep_weights(p)
        parts.append(conj_weights(w) if conj else w)
    return joint_char(parts)
