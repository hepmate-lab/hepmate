"""Parameter scans: sample entries of the SPheno input, run SPheno (and micrOMEGAs) at each point.

One row per point goes to ``results/<Model>/scan/<label>/points.jsonl`` (appended and flushed, so
an interrupted scan can be resumed) and to ``points.csv``. The columns are the scanned entries
(``MINPAR.5``, ``MNIN.1.1``...), ``status`` and the observables:

  m(<label>)             SPheno masses by particle label, absolute value (GeV): m(etR), m(hh_1), ...
  BR(mu->egamma) ...     the FlavorKit LFV block of the spectrum
  omega_h2, xf           micrOMEGAs relic density
  sigma_SI_p/_n, sigma_SD_p/_n   direct detection cross sections (pb)
  m_dm                   mass of the dark-matter candidate (GeV)
  eft_valid, m_new_min, dchi2_smelli, dlogL:<sector>, flavio:<obs>, mnu_1 ...   the EFT chain (stage
                         'smelli': Matchete and smelli at every point; stage 'eft': Matchete and flavio, without
                         smelli, so no dchi2_smelli or dlogL; see hepmate.eftchain)
  hb_allowed, hb_max_ratio, hs_chi2, dchi2_hs   HiggsBounds and HiggsSignals (stage 'higgstools', added by itself
                         when HiggsTools is set up; see hepmate.steps.higgstools.HiggsSession)
  zp_allowed, zp_smax, zp_width_ratio, zp_S_<search>   Z'-explorer (stage 'zprime', added by itself when it is set
                         up and the model has a second U(1); see hepmate.steps.zprime.ZprimeStage)

A scan with the stage 'eft' (or 'smelli') alone runs no SPheno: the EFT chain needs only the parameters of the
Lagrangian (decision of the user, 9 Dec 2026: SPheno runs only when something needs it: micrOMEGAs, HiggsTools,
Z'-explorer, branching ratios or masses). A list scan (``--from``) can carry columns that are not parameters (the
results of an earlier run, a label...) to its output file (``--output``, ``RowWriter``): every original column
unchanged, then the new ones, one row per point as soon as it is done, in the order of the file.

The evaluation of one point (``Evaluator``) is separate from the sampling and the bookkeeping
(``run_scan``), so that both can be tested with a fake evaluator.
"""
import csv
import hashlib
import json
import math
import random
import re
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .i18n import t as tr

STAGES = ("spheno", "micromegas", "eft", "smelli", "higgstools", "zprime")
EFT_STAGES = ("eft", "smelli")          # the EFT chain at every point: with flavio only (eft) or with smelli
NEED_SPHENO = ("micromegas", "higgstools", "zprime")     # stages that read the SPheno spectrum
FAIL = "failed"
_MICROMEGAS_SETUP = threading.Lock()   # the projects of the workers are set up and compiled one after another


# --------------------------------------------------------------------------- parameters
@dataclass
class Param:
    name: str                  # 'MINPAR.5', 'MNIN.1.1'
    lo: float
    hi: float
    log: bool = False
    listed: bool = False       # a column of the file of a list scan: lo and hi are its smallest and largest value
    nodes: int = None          # nodes of this axis in a grid (def.: the same number on every axis)
    values: tuple = None       # a discrete parameter: only these values (lo and hi are the smallest and largest);
                               # one value: the parameter is fixed at it (NAME=v)

    def __post_init__(self):
        if self.values is not None:
            vals = tuple(float(v) for v in self.values)
            if not vals or len(set(vals)) != len(vals):
                raise ValueError(tr("{0}: the values of a list must be different", self.name))
            self.values = vals
            self.lo, self.hi = min(vals), max(vals)
            if self.log or self.nodes:
                raise ValueError(tr("{0}: a list of values has no scale and no number of nodes", self.name))
        elif not self.lo < self.hi and not self.listed:
            raise ValueError(tr("{0}: the range must have min < max", self.name))
        if self.log and self.lo <= 0:
            raise ValueError(tr("{0}: a logarithmic range needs min > 0", self.name))
        if self.nodes is not None and int(self.nodes) < 2:
            raise ValueError(tr("{0}: a grid axis needs at least 2 nodes", self.name))
        from .params import is_lagrangian_name, parse_name
        if is_lagrangian_name(self.name):
            parse_name(self.name)              # checked against the model by the Evaluator
        else:
            entry_key(self.name)

    @property
    def fixed(self):
        """A parameter given one value (NAME=v): the same at every point."""
        return self.values is not None and len(self.values) == 1

    def value(self, u):
        """Value for a unit-interval coordinate u in [0, 1] (a discrete parameter: the value of the cell of u)."""
        if self.values is not None:
            return self.values[min(int(u * len(self.values)), len(self.values) - 1)]
        if self.log:
            return math.exp(math.log(self.lo) + u * (math.log(self.hi) - math.log(self.lo)))
        return self.lo + u * (self.hi - self.lo)

    def unit(self, x):
        if self.values is not None:
            k = min(range(len(self.values)), key=lambda i: abs(self.values[i] - x))
            return (k + 0.5) / len(self.values)
        if self.log:
            return (math.log(x) - math.log(self.lo)) / (math.log(self.hi) - math.log(self.lo))
        return (x - self.lo) / (self.hi - self.lo)

    def axis(self, k):
        """The k values of this axis in a grid (all the values of a discrete parameter)."""
        if self.values is not None:
            return list(self.values)
        return [self.value(i / (k - 1)) for i in range(k)]

    def as_dict(self):
        d = {"name": self.name, "min": self.lo, "max": self.hi,
             "scale": "list" if self.listed else "values" if self.values is not None else "log" if self.log else "lin"}
        if self.values is not None:
            d["values"] = list(self.values)
        if self.nodes:
            d["nodes"] = int(self.nodes)
        return d


def entry_key(name):
    """'MNIN.1.1' -> ('MNIN', (1, 1))."""
    from .steps.spheno import parse_assignment
    block, key, _ = parse_assignment(f"{name}=0")
    return block, key


_BAD_PARAM = "Bad parameter '{0}': use NAME=min:max[:log][:nodes], NAME=v1,v2,... or NAME=v, e.g. MINPAR.5=1e-11:1e-9:log"


def _pname(name):
    from .rules import canonical
    return canonical(name.strip())


def parse_param(text):
    """'MINPAR.5=1e-11:1e-9:log' -> Param. After min:max, optional fields: lin or log, and a whole number, the nodes
    of this axis in a grid ('M_N[1]=200:1000:log:9'). 'lambda5=1e-10,1e-9,1e-8': only these values. 'lambda5=0.3':
    one value, the parameter is fixed at it (a list of one value)."""
    if "=" not in text:
        raise ValueError(tr(_BAD_PARAM, text))
    name, rng = text.rsplit("=", 1)
    if ":" not in rng:
        try:
            return Param(_pname(name), 0.0, 0.0, values=tuple(float(x) for x in rng.split(",")))
        except ValueError as e:
            if "could not convert" in str(e):
                raise ValueError(tr(_BAD_PARAM, text)) from None
            raise
    parts = rng.split(":")
    if len(parts) not in (2, 3, 4):
        raise ValueError(tr(_BAD_PARAM, text))
    scale, nodes = "lin", None
    for x in parts[2:]:
        if x.lower() in ("log", "lin") and scale == "lin" and nodes is None:
            scale = x.lower()
        elif re.fullmatch(r"\d+", x.strip()) and nodes is None:
            nodes = int(x)
        else:
            raise ValueError(tr(_BAD_PARAM, text))
    try:
        lo, hi = float(parts[0]), float(parts[1])
    except ValueError:
        raise ValueError(tr(_BAD_PARAM, text))
    return Param(_pname(name), lo, hi, scale == "log", nodes=nodes)


def params_from_yaml(block):
    """scan.params / fit.params of the YAML: {name: [min, max]}, [min, max, log], [min, max, log, nodes],
    {min, max, scale, nodes} or {values: [v1, v2, ...]}."""
    out = []
    for name, v in (block or {}).items():
        try:
            if isinstance(v, (list, tuple)) and len(v) in (2, 3, 4):
                rest = [str(x).lower() for x in v[2:]]
                nodes = next((int(x) for x in rest if x.isdigit()), None)
                out.append(Param(_pname(str(name)), float(v[0]), float(v[1]), "log" in rest, nodes=nodes))
            elif isinstance(v, dict) and "values" in v:
                out.append(Param(_pname(str(name)), 0.0, 0.0, values=tuple(v["values"])))
            elif isinstance(v, dict):
                out.append(Param(_pname(str(name)), float(v["min"]), float(v["max"]),
                                 str(v.get("scale", "lin")).lower() == "log",
                                 nodes=int(v["nodes"]) if v.get("nodes") is not None else None))
            else:
                raise TypeError
        except (TypeError, KeyError):
            raise ValueError(tr("Bad parameter '{0}' in the YAML: use [min, max], [min, max, log, nodes], "
                                "{{min, max, scale, nodes}} or {{values: [...]}}", name)) from None
    return out


def no_discrete(params, command):
    """fit and profile move the parameters continuously: a list of values (also one value) is for scans."""
    bad = [p.name for p in params if p.values is not None]
    if bad:
        raise ValueError(tr("{0}: a list of values is for scans; {1} needs a range min:max", bad[0], command))


def check_names(model, params, auxiliary=()):
    """Raise ValueError if a scanned name of the Lagrangian does not exist in ``model``, or if two names stand for
    the same entry of the SPheno input (``M_N[1]`` and ``M_N[1,1]``, ``lambda5`` and ``MINPAR.5``). The names of
    ``auxiliary`` (variables of the run used by relations or conditions, see hepmate.rules) are not checked."""
    from . import params as pm
    sp = None
    seen = {}
    for p in params:
        if p.name in auxiliary:
            if not pm.is_lagrangian_name(p.name):
                raise ValueError(tr("{0}: an SPheno entry cannot be an auxiliary variable", p.name))
            continue
        if pm.is_lagrangian_name(p.name):
            sp = sp or pm.specs(model)
            ents = pm.entries(model, p.name, sp)
        else:
            ents = [entry_key(p.name)]
        for e in ents:
            if e in seen and seen[e] != p.name:
                raise ValueError(tr("{0} and {1} are the same parameter", seen[e], p.name))
            seen[e] = p.name


# --------------------------------------------------------------------------- sampling
METHODS = ("random", "lhs", "sobol", "grid")
LIST = "list"                  # the points of a file of the user (read_points), not a sampling
EXTENDABLE = ("random", "sobol")   # the first n points do not depend on n: a finished scan can get more points
MAX_DRAWS = 1000               # with conditions: at most this many draws per point asked for


class Sampling(list):
    """The points of a sampling (a list of {name: value}), with ``rejected``: the draws that the conditions
    removed (with ``accept``), and ``grid_nodes``: the nodes of each axis of a grid."""
    rejected = 0
    grid_nodes = None


def grid_nodes(params, n):
    """Nodes of each axis of a grid: those given (``nodes``, or the values of a discrete parameter); the other
    axes share what is left of ``n``: round((n / product of the given)**(1/d_rest)), at least 2."""
    fixed = [len(p.values) if p.values is not None else p.nodes for p in params]
    given = math.prod(k for k in fixed if k) if any(fixed) else 1
    rest = sum(1 for k in fixed if not k)
    k_rest = max(2, round((n / given) ** (1.0 / rest))) if rest else None
    return [k or k_rest for k in fixed]


def _unit_stream(params, method, seed):
    """Endless points of the unit cube for 'random', 'sobol' and 'lhs' (the last in batches)."""
    d = len(params)
    rng = random.Random(seed)
    if method == "random":
        while True:
            yield [rng.random() for _ in range(d)]
    elif method == "sobol":
        import warnings
        from scipy.stats import qmc
        sob = qmc.Sobol(d, scramble=True, seed=seed)
        while True:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")          # "balance properties require n to be a power of 2"
                batch = sob.random(64)
            for u in batch:
                yield [float(x) for x in u]


def sample(params, n, method="random", seed=1, accept=None):
    """List of {name: value} dicts (a ``Sampling``). 'random': uniform in the (log) range; 'lhs': Latin hypercube;
    'sobol': a scrambled Sobol sequence (covers the box more evenly than random, and its first n points do not
    depend on n); 'grid': a regular grid, with ``grid_nodes`` per axis (so the number of points can differ).
    ``accept(values)`` (the conditions of hepmate.rules) removes points: random, sobol and lhs draw more until
    there are ``n``; a grid only loses nodes."""
    if method == LIST:
        raise ValueError(tr("The method list takes its points from a file: give --from FILE.csv"))
    if method not in METHODS:
        raise ValueError(tr("Unknown method '{0}'. Options: {1}", method, ", ".join(METHODS)))
    if not params:
        raise ValueError(tr("No parameters to scan: use --param NAME=min:max or a scan: block in the YAML"))
    if all(p.fixed for p in params):              # NAME=v only: one point, whatever the method and n
        out = Sampling()
        x = {p.name: p.values[0] for p in params}
        if accept is None or accept(x):
            out.append(x)
        else:
            out.rejected = 1
        return out
    d = len(params)
    out = Sampling()
    if method == "grid":
        ks = grid_nodes(params, n)
        out.grid_nodes = ks
        pts = [{}]
        for p, k in zip(params, ks):
            pts = [{**x, p.name: v} for x in pts for v in p.axis(k)]
        for x in pts:
            if accept is None or accept(x):
                out.append(x)
            else:
                out.rejected += 1
        return out
    if method == "lhs" and accept is None:
        rng = random.Random(seed)
        cols = []
        for _ in range(d):
            c = [(i + rng.random()) / n for i in range(n)]
            rng.shuffle(c)
            cols.append(c)
        out.extend({p.name: p.value(cols[j][i]) for j, p in enumerate(params)} for i in range(n))
        return out
    if method == "lhs":                          # with conditions: hypercubes of n points until n are accepted
        k = 0
        while len(out) < n:
            batch = sample(params, n, "lhs", seed + 7907 * k)
            k += 1
            for x in batch:
                if len(out) >= n:
                    break
                if accept(x):
                    out.append(x)
                else:
                    out.rejected += 1
            if out.rejected > MAX_DRAWS * n:
                break
    else:
        for u in _unit_stream(params, method, seed):
            if len(out) >= n:
                break
            x = {p.name: p.value(u[j]) for j, p in enumerate(params)}
            if accept is None or accept(x):
                out.append(x)
            else:
                out.rejected += 1
                if out.rejected > MAX_DRAWS * max(n, 1):
                    break
    if len(out) < n:
        raise ValueError(tr("The conditions (--require) reject almost every point of the box: {0} of {1} draws "
                            "accepted. Check them, or shrink the ranges", len(out), len(out) + out.rejected))
    return out


def refine_points(params, rows, n, width=None, seed=1, accept=None, start_index=0):
    """``n`` new points around the rows given (the points of a scan that satisfy the conditions of --refine): each
    is a row chosen in turn (shuffled with ``seed``), moved in the unit cube of every continuous parameter by a
    normal deviate of standard deviation ``width`` (def.: half the typical spacing of the rows, 0.5 / m**(1/d) for m
    rows), reflected at the border; a discrete parameter keeps its value. ``accept`` as in ``sample`` (up to 100
    tries per point). -> [({name: value}, index of the row it comes from)]."""
    if not rows or n <= 0:
        return []
    cont = [p for p in params if p.values is None]
    d = max(1, len(cont))
    w = float(width) if width else 0.5 / max(1.0, len(rows)) ** (1.0 / d)
    rng = random.Random(seed + 104729)
    order = list(range(len(rows)))
    rng.shuffle(order)
    out = []
    for j in range(n):
        r = rows[order[j % len(order)]]
        for _ in range(100):
            x = dict(r["params"])
            for p in cont:
                u = p.unit(float(r["params"][p.name])) + rng.gauss(0.0, w)
                u = abs(u) % 2.0
                u = 2.0 - u if u > 1.0 else u                 # reflected at 0 and 1
                x[p.name] = p.value(u)
            if accept is None or accept(x):
                out.append((x, r.get("index")))
                break
    return out


def _cell(text):
    """A number of the file of a list scan ('1e-3', '2.5D+02'); ValueError otherwise."""
    t = text.strip()
    v = float(t.replace("D", "E").replace("d", "e")) if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eEdD][+-]?\d+)?", t) \
        else float("nan")
    if not math.isfinite(v):
        raise ValueError(t)
    return v


def is_model_parameter(model, name, sp=None):
    """True for a column of a list scan that is a parameter of the model: a name of the Lagrangian that the model has
    (``mu_h2``, ``f_ZB[1,2]``, ``Im(f_ZB[1,2])``) or an entry of the SPheno input (``MINPAR.5``)."""
    from . import params as pm
    if not pm.is_lagrangian_name(name):
        return True
    try:
        pm.signed_entries(model, name, sp)
        return True
    except (ValueError, KeyError):
        return False


def read_points(path, is_param=None):
    """The points of a list scan (see ``read_table_points``) -> (params, points, digest)."""
    return read_table_points(path, is_param)[:3]


def read_table_points(path, is_param=None):
    """The points of a list scan: a CSV file whose header names the parameters (as in --param: ``lambda5``,
    ``y_N[1,2]``, ``Im(y_N[1,2])``, ``M_N[1]``, ``MINPAR.5``) and whose rows are numbers.

    Lines that are empty or start with ``#`` are skipped. The separator is ``,``, or ``;`` or a tab when the
    header has one (quote a name with a comma in it, ``"y_N[1,2]"``, in a file separated by commas). Every cell
    must be a number (a point as the decimal separator). Everything is checked before a point is evaluated.

    With ``is_param(name)`` (``--keep-columns``) only the columns it accepts are parameters; the others are carried
    unchanged (any text) to the output file of the scan.

    -> (params: [Param] with the range of each column, points: [{name: value}], digest: sha256 of the names and
    numbers, which enters the configuration hash of the scan, so a resume with another file is refused, table:
    {"names": the header as written, "rows": the cells of each point as written, "delimiter", "carried": the names
    of the columns that are not parameters})."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(tr("File of points not found: {0}", p))
    try:
        text = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(tr("{0}: not a text file in UTF-8", p)) from None
    lines = [(i + 1, ln) for i, ln in enumerate(text.splitlines()) if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise ValueError(tr("{0}: no header and no points", p))
    head = lines[0][1]
    delim = ";" if ";" in head else "\t" if "\t" in head else ","
    rows = list(csv.reader([ln for _, ln in lines], delimiter=delim, skipinitialspace=True))
    names, header = [], [raw.strip() for raw in rows[0]]
    for raw in rows[0]:
        n = raw.strip()
        if not n:
            raise ValueError(tr("{0}, line {1}: an empty name in the header", p, lines[0][0]))
        if n.count("[") != n.count("]") or n.count("(") != n.count(")"):
            raise ValueError(tr("{0}: the name '{1}' is cut by the separator: quote a name with a comma in it, "
                                "\"y_N[1,2]\"", p, n))
        n = n.upper() if "." in n and "[" not in n and "(" not in n else n
        if n in names:
            raise ValueError(tr("{0}: the column {1} appears twice", p, n))
        names.append(n)
    if len(rows) < 2:
        raise ValueError(tr("{0}: the header has no points below it", p))
    carried = [n for n in names if is_param is not None and not is_param(n)]
    if is_param is not None and len(carried) == len(names):
        raise ValueError(tr("{0}: no column is a parameter of the model", p))
    points, cells = [], []
    for (lineno, _), row in zip(lines[1:], rows[1:]):
        if len(row) != len(names):
            raise ValueError(tr("{0}, line {1}: {2} values for {3} columns", p, lineno, len(row), len(names)))
        cells.append(list(row))
        pt = {}
        for n, cell in zip(names, row):
            if n in carried:
                continue
            try:
                pt[n] = _cell(cell)
            except ValueError:
                raise ValueError(tr("{0}, line {1}, column {2}: '{3}' is not a number (use a point as the decimal "
                                    "separator; leave the column out to keep the value of the point)",
                                    p, lineno, n, cell.strip())) from None
        points.append(pt)
    pnames = [n for n in names if n not in carried]
    try:
        params = [Param(n, min(x[n] for x in points), max(x[n] for x in points), listed=True) for n in pnames]
    except ValueError as e:
        raise ValueError(f"{p}: {e}") from None
    digest = hashlib.sha256(json.dumps({"names": pnames, "points": [[repr(x[n]) for n in pnames] for x in points]})
                            .encode()).hexdigest()[:16]
    return params, points, digest, {"names": header, "rows": cells, "delimiter": delim, "carried": carried,
                                    "lines": [ln.rstrip("\r\n") for _, ln in lines]}


# --------------------------------------------------------------------------- observables
_NUM = r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?"


_SPECTRUM = {}


def read_spectrum(spc):
    """(text, parsed SLHA, labels of block MASS) of an SPheno spectrum, read once per file and version: the
    observables of a point and the checks of its spectrum share one read."""
    from . import slha
    p = Path(spc)
    st = p.stat()
    key = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    if key not in _SPECTRUM:
        text = p.read_text(encoding="utf-8", errors="replace")
        _SPECTRUM.clear()                       # keep only the last spectrum
        _SPECTRUM[key] = (text, slha.parse(text), slha.mass_labels(text))
    return _SPECTRUM[key]


def spheno_observables(spc, decays=(), slha_columns=()):
    """Masses by label, the total widths, the LFV observables, the requested branching ratios (``decays``,
    canonical names of hepmate.decays) and the requested SLHA entries (``slha_columns``: [(column, BLOCK, key)],
    see hepmate.rules; an entry that the spectrum does not have, or that is not a number, gives no column) from an
    SPheno spectrum."""
    from . import decays as dc
    from . import slha
    from .steps.flavio_step import spheno_lfv
    text, s, labels = read_spectrum(spc)
    obs = {}
    for pdg, m in s.masses().items():
        obs[f"m({labels.get(pdg, 'pdg' + str(pdg))})"] = abs(m)
    obs.update(dc.values(s, dc.labels(text), decays))
    obs.update(spheno_lfv(spc))
    for col, block, key in slha_columns:
        v = s.get(block, *key)
        if isinstance(v, (int, float)) and math.isfinite(v):
            obs[col] = float(v)
    return obs


def micromegas_observables(res):
    obs = {"omega_h2": res.get("omega"), "xf": res.get("xf")}
    for nuc, tag in (("proton", "p"), ("neutron", "n")):
        sg = (res.get("sigma") or {}).get(nuc)
        if sg:
            obs[f"sigma_SI_{tag}"], obs[f"sigma_SD_{tag}"] = sg["SI"], sg["SD"]
    if res.get("cdm"):
        obs["m_dm"] = abs(res["cdm"][1])
    return {k: v for k, v in obs.items() if v is not None}


# --------------------------------------------------------------------------- evaluation
class Evaluator:
    """Runs the chain for the requested stages at one point of parameters.

    ``evaluator(values)`` returns ``(status, observables, info)``; status is 'ok' or a failure
    reason ('spheno_failed', 'no_spectrum', 'micromegas_failed'). Work files go to ``workdir``;
    the input and log of a failed point are kept in ``workdir/failed/<tag>``.
    """

    def __init__(self, spec, model, ws, stages=("spheno",), fixed=(), workdir=None, keep_failed=20, point=None,
                 chain=None, higgs=None, zprime=None, decays=(), rules=None, scanned=(), worker=None):
        from .sarah_gen import model_name
        from .steps import micromegas as mo
        from .steps import spheno as sp
        from .parallel import shared_spheno
        self.sp, self.mo = sp, mo
        self._args = dict(spec=spec, model=model, ws=ws, stages=tuple(stages), fixed=tuple(fixed), keep_failed=keep_failed,
                          point=point, decays=tuple(decays), rules=rules, scanned=tuple(scanned))
        self.decays = tuple(decays)              # branching ratios asked for (hepmate.decays); widths always
        self.spheno_lock = None                  # hepmate.parallel with HEPMATE_SPHENO_SHARED: one run at a time
        self.spheno_cwd = None                   # where SPheno runs: its own folder in workdir (set below)
        self.worker = worker                     # k of a worker of a parallel run (its own micrOMEGAs project)
        self.jobs = 1                            # workers of a parallel run (see hepmate.parallel)
        self.model, self.ws = model, ws
        self.name = model_name(model)
        self.stages = tuple(stages)
        self.spheno = "spheno" in self.stages     # without it only the EFT chain runs (stage eft or smelli alone)
        bad = [s for s in self.stages if s not in STAGES]
        if bad or not self.stages or not (self.spheno or all(s in EFT_STAGES for s in self.stages)):
            raise ValueError(tr("Stages for a scan: spheno[,micromegas][,eft or smelli][,higgstools][,zprime], or eft "
                                "(or smelli) alone without SPheno; got {0}", ",".join(self.stages) or "-"))
        from . import rules as rl
        self.rule_spec = rules or {}
        self.slha_columns = [tuple(x) for x in self.rule_spec.get("slha") or []]
        self.tune = self.rule_spec.get("tune")
        if not self.spheno and (fixed or decays or self.slha_columns or self.tune):
            raise ValueError(tr("--set, --decay, --slha and --tune act on SPheno, and this scan has no SPheno: add the "
                                "stage spheno"))
        self.point = point
        self._entries = {}
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        if not shared_spheno():                  # also with one worker: two scans at the same time do not mix their files
            self.spheno_cwd = self.workdir / "spheno"
        self.keep_failed, self.n_failed = keep_failed, 0
        self.proj = self.exe = self.chep = None
        self.spheno_dir, self.base = None, []
        if self.spheno:
            if not ws.spheno:
                raise FileNotFoundError(tr("The work folder has no SPheno; add it with hepmate init"))
            self.spheno_dir = Path(ws.spheno)
            self.base = sp.yaml_assignments(model, point=point) + [sp.parse_assignment(x) if isinstance(x, str) else x
                                                                  for x in fixed]
            binary = self.spheno_dir / "bin" / f"SPheno{self.name}"
            if not binary.exists():
                raise FileNotFoundError(tr("{0} not found: run 'hepmate all' (or hepmate spheno --build) first", binary))
        if "micromegas" in self.stages:
            with _MICROMEGAS_SETUP:
                self._prepare_micromegas()
        self.chain = chain                       # eftchain.EFTChain for the stage 'eft' or 'smelli' (started by the caller)
        self.higgs = higgs                       # steps.higgstools.HiggsSession for the stage 'higgstools' (shared)
        self.zprime = zprime                     # steps.zprime.ZprimeStage for the stage 'zprime' (no process)
        self._base_values = None
        self.rules = None                        # relations and conditions (hepmate.rules), with the scanned names
        if self.rule_spec.get("relations") or self.rule_spec.get("require") or self.tune:
            self.rules = rl.PointRules(self.rule_spec, model, point, self.base, scanned)
            self.rules.check(eft=self.eft)
        from .ckm import PointCheck
        self.ckm = PointCheck(model)             # a warning only: the CKM matrix of UULMIX and UDLMIX (hepmate.ckm)
        if self.eft:
            from . import params as pm
            if not pm.raw_block(model):
                raise ValueError(tr("The stage smelli needs the parameters: block in the YAML (the point of the EFT chain is derived from it)"))

    @property
    def eft(self):
        """The EFT chain runs at every point (stage 'eft' or 'smelli')."""
        return any(s in self.stages for s in EFT_STAGES)

    def check_eft_names(self, params):
        """The stage smelli needs the scanned names in the Lagrangian (the EFT chain does not read SLHA entries)."""
        from . import params as pm
        if not self.eft:
            return
        bad = [p.name for p in params if not pm.is_lagrangian_name(p.name)
               and p.name not in (self.rules.auxiliary if self.rules is not None else ())]
        if bad:
            raise ValueError(tr("With the stage smelli the parameters must be names of the Lagrangian (lambda5, y_N[1,2], ...), not SPheno entries: {0}",
                                ", ".join(bad)))

    def lagrangian_values(self, values):
        """The point in the names of the Lagrangian: the YAML point with the scanned names set."""
        from . import params as pm
        if self._base_values is None:
            self._base_values = pm.read(self.model, point=self.point)
        out = self._base_values
        for n, v in values.items():
            out = pm.set_value(self.model, out, n, v)
        return out

    def clone(self, workdir, chain, worker=None):
        """The same evaluator with its own work folder and chain (a worker of a parallel run; ``worker`` = k gives it
        its own micrOMEGAs project)."""
        return Evaluator(workdir=workdir, chain=chain, higgs=self.higgs, zprime=self.zprime, worker=worker, **self._args)

    def model_values(self, values):
        """The values for the chain of a point of the run: with the relations applied and without the auxiliary
        variables (the best point of a fit is written with them)."""
        if self.rules is None:
            return dict(values)
        return self.rules.apply(values)[0]

    def close(self, kill=False):
        if self.chain is not None:
            self.chain.close(kill=kill)
        if self.higgs is not None:
            self.higgs.close(kill=kill)

    def _prepare_micromegas(self):
        mo, ws = self.mo, self.ws
        if not ws.micromegas:
            raise FileNotFoundError(tr("The work folder has no micrOMEGAs; add it with hepmate init"))
        if not ws.sarah:
            raise FileNotFoundError(tr("The work folder has no SARAH; add it with hepmate init"))
        pr = mo.setup_project(str(ws.micromegas), self.name, str(ws.sarah),
                              project=None if self.worker is None else f"{self.name}_w{self.worker}")
        self.proj, self.chep = Path(pr["project"]), pr["chep"]
        driver = mo.default_driver(str(ws.micromegas), self.chep)
        if not driver or not (self.proj / driver).exists():
            raise FileNotFoundError(tr("Cannot find program {0} in {1}", driver or "CalcOmega*.cpp", self.chep))
        b = mo.build(self.proj, driver)
        if not b["built"]:
            raise RuntimeError(tr("micrOMEGAs does not compile: see {0}", b["log"]))
        self.exe = b["exe"]

    def _keep_failed(self, tag, inp, log):
        if self.n_failed >= self.keep_failed:
            return
        self.n_failed += 1
        d = self.workdir / "failed" / str(tag)
        d.mkdir(parents=True, exist_ok=True)
        for f in (inp, log):
            if f and Path(f).exists():
                shutil.copy2(f, d)

    def _keep_hb5(self, r, dest):
        """Copy the HiggsBounds-5 files of this run of SPheno (SPHENOINPUT 76 = 2) to ``dest``."""
        if "higgstools" not in self.stages:
            return
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        for f in r.get("hb5") or []:
            if Path(f).is_file():
                shutil.copy2(f, dest / Path(f).name)

    def entries(self, name):
        """SPheno input entries [(BLOCK, key, sign)] of a scanned name: an SLHA entry (MINPAR.5) or a name
        of the Lagrangian (lambda5, y_N[1,2], Im(y_N[1,2]); see hepmate.params). ``sign`` is -1 for the
        element [j,i] of an antisymmetric matrix, whose entry is [i,j]."""
        if name not in self._entries:
            from . import params
            self._entries[name] = (params.signed_entries(self.model, name) if params.is_lagrangian_name(name)
                                   else [(*entry_key(name), 1)])
        return self._entries[name]

    def __call__(self, values, tag="x", sectors=None):
        """One point: the relations and conditions of the run (hepmate.rules), the tuned parameter, then the chain.
        The related and tuned parameters are columns of the row."""
        cols, info0 = {}, {}
        if self.rules is not None:
            try:
                ok, values, cols = self.rules.full(values)
            except ArithmeticError as e:
                return f"relation_failed: {e}", {}, {}
            if not ok:
                return "condition_failed", dict(cols), {}
        if self.tune:
            from . import rules as rl
            t = self.tune
            try:
                x, _, n = self._solve(values, tag)
            except rl.TuneFailed as e:
                return f"tune_failed: {e}", dict(cols), {}
            values = {**values, t["param"]: x}
            cols[t["param"]] = x
            info0["tune_evals"] = n
        st, obs, info = self._run(values, tag, sectors)
        if cols:
            obs = {**cols, **obs}
        if info0:
            info = {**info0, **(info or {})}
        return st, obs, info

    def _spectrum_limitations(self, spc):
        """Ids of hepmate.limitations.spectrum_limitations and sm_input_limitations at this spectrum (set; empty
        when it cannot be read)."""
        from . import limitations as lim
        from . import slha
        if not hasattr(self, "_goldstones"):
            from .sarah_gen import physical_goldstones
            try:
                self._goldstones = physical_goldstones(self.model)
            except Exception:
                self._goldstones = 0
        try:
            text, parsed, labels = read_spectrum(spc)
            found = lim.spectrum_limitations(self.model, parsed.masses(), labels, self._goldstones)
            found += lim.sm_input_limitations(self.model, text, parsed)
        except Exception:
            return set()
        return {lid for lid, _ in found}

    def _solve(self, values, tag):
        """The tuned parameter (``--tune``): SPheno alone at every iteration (hepmate.rules.solve)."""
        from . import rules as rl
        t = self.tune
        o = t["observable"]

        def f(x):
            r, inp, spc = self._spheno({**values, t["param"]: x}, f"{tag}_tune")
            if not r["ok"]:
                raise rl.TuneFailed(tr("no spectrum of SPheno at {0} = {1:.6g}", t["param"], x))
            self.sp.apply_mass_splittings(self.model, spc)
            obs = spheno_observables(spc, self.decays, self.slha_columns)
            if o not in obs:
                raise rl.TuneFailed(tr("SPheno does not give {0}", o))
            return float(obs[o]) - t["value"]
        log_scale = t["lo"] > 0 and t["hi"] / t["lo"] > 100
        return rl.solve(f, t["lo"], t["hi"], t["tolerance"], log_scale=log_scale)

    def _spheno(self, values, tag):
        """One run of SPheno at ``values`` (names of the Lagrangian or SPheno entries) -> (result, input, spectrum)."""
        sp = self.sp
        assigns = self.base + [(b, k, s * v) for n, v in values.items() for b, k, s in self.entries(n)]
        inp = sp.prepare_input(self.name, self.spheno_dir, assigns, out=self.workdir / f"LesHouches.in.{self.name}",
                               model=self.model)
        spc = self.workdir / f"SPheno.spc.{self.name}"
        hb5 = self.workdir / "hb5"
        if self.spheno_lock is None:
            r = sp.run_spheno(self.name, self.spheno_dir, inp, spc, tag="_scan", cwd=self.spheno_cwd)
            self._keep_hb5(r, hb5)
        else:
            with self.spheno_lock:               # the log and Messages.out of SPheno are in one folder: one run at a time
                r = sp.run_spheno(self.name, self.spheno_dir, inp, spc, tag="_scan")
                if r.get("log") and Path(r["log"]).exists():
                    r["log"] = str(shutil.copy2(r["log"], self.workdir / Path(r["log"]).name))
                self._keep_hb5(r, hb5)           # the next run of SPheno writes them again in its folder
        return r, inp, spc

    def _run(self, values, tag="x", sectors=None):
        if not self.spheno:                      # the EFT chain alone: the heavy masses of the Lagrangian decide
            if self.chain is None:
                raise RuntimeError(tr("The stage smelli was not started"))
            st, obs, extra = self.chain.evaluate(self.lagrangian_values(values), None, sectors=sectors)
            return st, obs, {k: v for k, v in extra.items() if v is not None}
        sp, mo = self.sp, self.mo
        r, inp, spc = self._spheno(values, tag)
        hb5 = self.workdir / "hb5"
        info = {"warnings": len(r.get("warnings") or [])}
        if not r["ok"]:
            self._keep_failed(tag, inp, r["log"])
            return ("no_spectrum" if r["returncode"] == 0 else "spheno_failed"), {}, info
        sp.apply_mass_splittings(self.model, spc)       # sarah.spheno.mass_splittings, if any
        obs = spheno_observables(spc, self.decays, self.slha_columns)
        off = self.ckm(spc, inp)
        if off is not None:
            info["ckm_off"] = off               # largest relative deviation of |V_ij| from the SM
        lims = self._spectrum_limitations(spc)  # a Goldstone with a loop mass, a boson lighter than the B meson
        if lims:
            info["limitations"] = sorted(set(info.get("limitations") or ()) | lims)
        if "higgstools" in self.stages:
            if self.higgs is None:
                raise RuntimeError(tr("The stage higgstools was not started"))
            st, o, extra = self.higgs.point(spc, hb5)
            obs.update(o)
            info.update(extra)
            if st != "ok":
                self._keep_failed(tag, inp, r["log"])
                return st, obs, info
        if "zprime" in self.stages:
            if self.zprime is None:
                raise RuntimeError(tr("The stage zprime was not started"))
            st, o, extra = self.zprime.point(spc, self.workdir / "zprime")
            obs.update(o)
            info.update(extra)
            if st != "ok":
                self._keep_failed(tag, inp, r["log"])
                return st, obs, info
        if "micromegas" in self.stages:
            mo.install_spectrum(self.proj, self.chep, spc, self.name)
            m = mo.run(self.proj, self.exe)
            if not m["ok"]:
                self._keep_failed(tag, inp, r["log"])
                return "micromegas_failed", obs, info
            obs.update(micromegas_observables(m))
        if self.eft:
            from . import eftchain as ec
            if self.chain is None:
                raise RuntimeError(tr("The stage smelli was not started"))
            st, o, extra = self.chain.evaluate(self.lagrangian_values(values), ec.new_state_masses(spc), sectors=sectors)
            obs.update(o)
            info.update({k: v for k, v in extra.items() if v is not None})
            if st != "ok":
                self._keep_failed(tag, inp, r["log"])
                return st, obs, info
        return "ok", obs, info

    # -- sectors of smelli -----------------------------------------------------------------------
    def screen(self, params, n, seed=1, threshold=None, candidates=None, log=None, points=None):
        """Choose the smelli sectors for the run: ``n`` random points of the box of ``params`` (or, with ``points``,
        the points of a list scan, ``n`` of them chosen at random), every candidate sector, keep those with
        |Δ log L| > threshold at one of the valid points (hepmate.eftchain)."""
        from . import eftchain as ec
        threshold = ec.THRESHOLD if threshold is None else threshold
        cands = candidates or self.chain.all_sectors()

        def one(arg):
            k, v = arg
            t0 = time.monotonic()
            try:
                st, obs, info = self(v, tag=f"screen{k}", sectors=cands)
            except Exception as e:                                # a crash must not stop the run
                st, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
            return {"params": v, "status": st, "obs": obs, "seconds": round(time.monotonic() - t0, 1),
                    **({"info": info} if info else {})}

        done = {}

        def finished(k, row):
            done[k] = row
            if log:
                log(len(done) - 1, n, row)

        if points is not None:                                  # a list scan: reference points from the list itself
            pick = sorted(random.Random(seed + 7919).sample(range(len(points)), min(n, len(points))))
            n = len(pick)
            points = list(enumerate(points[k] for k in pick))
        else:
            rules = getattr(self, "rules", None) or getattr(getattr(self, "master", None), "rules", None)
            points = list(enumerate(sample(params, n, "random", seed + 7919,
                                           accept=None if rules is None else rules.acceptor())))
        if self.jobs > 1:
            from . import parallel
            if parallel.run_many(one, [(k, (k, v)) for k, v in points], self.jobs, finished) == "interrupted":
                raise KeyboardInterrupt
        else:
            for k, arg in points:
                finished(k, one((k, arg)))
        rows = [done[k] for k in sorted(done)]                   # in the order of the sample, not of completion
        valid = [r["obs"] for r in rows if r["status"] == "ok" and r["obs"].get("eft_valid") == 1.0]
        kept, worst = ec.choose_sectors(valid, threshold)
        if not valid:
            kept = list(cands)
        self.chain.sectors = kept
        return {"points": n, "valid": len(valid), "threshold": threshold, "candidates": list(cands), "kept": kept,
                "max_abs_dlogL": worst, "rows": rows, "all_kept_no_valid_point": not valid}

    def full(self, values, candidates=None):
        """Evaluate one point with every candidate sector (the final points of a fit or a profile)."""
        return self(values, tag="final", sectors=candidates or self.chain.all_sectors())


# --------------------------------------------------------------------------- the scan
def config_hash(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]


def table_columns(rows, params):
    obs = sorted({k for r in rows for k in r.get("obs", {})})
    chi2 = ["chi2"] if any("chi2" in r for r in rows) else []
    return ["index"] + [p["name"] for p in params] + ["status", "seconds"] + chi2 + obs


def flat(row):
    """JSON row -> flat dict for the CSV / plots."""
    d = {"index": row["index"], **row["params"], "status": row["status"], "seconds": row.get("seconds")}
    d.update(row.get("obs", {}))
    if "chi2" in row:
        d["chi2"] = row["chi2"]
    why = (row.get("info") or {}).get("zp_reason")
    if why:                                   # Z'-explorer gave no verdict here (the plots draw a zone for it)
        d["zp_reason"] = why
    return d


def write_csv(path, rows, params):
    cols = table_columns(rows, params)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(flat(r))


def read_rows(path):
    path = Path(path)
    if not path.is_file():
        return []
    rows = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            try:
                rows.append(json.loads(ln))
            except ValueError:
                pass                      # a line cut by an interruption
    return rows


def run_scan(outdir, cfg, params, points, evaluate, resume=False, max_time=None, log=None, now=time.monotonic,
             chi2_of=None, on_row=None, refine=None):
    """Evaluate ``points`` ([{name: value}]) with ``evaluate(values, tag) -> (status, obs, info)``.

    ``chi2_of(row)`` (a likelihood.Likelihood's ``chi2``), if given, adds a ``chi2`` column (None where
    the point has no chi2, e.g. outside the validity of the EFT). ``on_row(index, row)`` is called for every row,
    those of an interrupted run kept by ``resume`` first (``RowWriter.add``). ``refine(rows)`` (``--refine``), if
    given, is called with the rows of ``points`` once they are all done and returns more points
    [({name: value}, index of the row each comes from)], evaluated next, with the following indices.

    Returns the summary dict. Rows already in points.jsonl are kept when ``resume`` is set and the
    configuration is unchanged; otherwise a non-empty folder is an error (nothing is overwritten). A scan whose
    method is in ``EXTENDABLE`` (random, sobol: its first points do not depend on how many there are) and has no
    refinement can be resumed with more points: its configuration does not include their number, and the points
    already done must be the first ones of the new sampling.
    """
    outdir = Path(outdir)
    cfg = {**cfg, "points_total": len(points)}
    extendable = cfg.get("method") in EXTENDABLE and refine is None
    skip = ("label", "created", "screening_seconds", "points_file", "rejected") + (("points_total",) if extendable else ())
    h = config_hash({k: v for k, v in cfg.items() if k not in skip})
    meta, jl = outdir / "scan.json", outdir / "points.jsonl"
    done = {}
    if meta.exists() or jl.exists():
        if not resume:
            raise FileExistsError(tr("{0} already exists: use another --label or --resume", outdir))
        old = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        if old.get("hash") != h:
            raise ValueError(tr("The scan in {0} was made with another configuration: use another --label", outdir))
        done = {r["index"]: r for r in read_rows(jl)}
        if extendable:
            if len(points) < int(old.get("points_total") or 0):
                raise ValueError(tr("The scan in {0} has {1} points: give at least as many (--points) to resume it",
                                    outdir, old.get("points_total")))
            for i, r in done.items():
                if i < len(points) and not all(
                        math.isclose(float(r["params"].get(k, math.nan)), float(v), rel_tol=1e-12, abs_tol=0.0)
                        for k, v in points[i].items()):
                    raise ValueError(tr("The points of the scan in {0} are not the first ones of this sampling "
                                        "(another seed, range or condition?): use another --label", outdir))
    outdir.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({**cfg, "hash": h}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    t_start = now()
    stopped = None
    jobs = int(getattr(evaluate, "jobs", 1) or 1)
    if on_row is not None:
        for i in sorted(done):
            on_row(i, done[i])
    total = [len(points)]
    origin = {}                                # index of a refinement point -> index of the row it comes from

    def timed(arg):
        """One point -> (status, obs, info, seconds); a crash of the point is a status (also in a thread)."""
        i, values = arg
        t0 = now()
        try:
            status, obs, info = evaluate(values, i)
        except Exception as e:                 # a crash in one point must not kill the scan
            status, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
        return status, obs, info, round(now() - t0, 2)

    with open(jl, "a", encoding="utf-8") as fh:
        def commit(i, values, status, obs, info, seconds):
            if i in origin:
                info = {**(info or {}), "refine_of": origin[i]}
            row = {"index": i, "params": values, "status": status, "obs": obs,
                   "seconds": seconds, **({"info": info} if info else {})}
            if chi2_of is not None:
                row["chi2"] = None
                if status == "ok":
                    try:
                        row["chi2"] = chi2_of({**values, **obs})
                    except KeyError:
                        pass                       # an observable of the data is missing at this point
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            fh.flush()
            done[i] = row
            if on_row is not None:
                on_row(i, row)
            if log:
                log(i, total[0], row)

        def evaluate_all(items):
            """items: [(index, values)] -> None, or why the run stopped."""
            if jobs > 1:                           # N points in flight; rows are written as they complete
                from . import parallel
                values = dict(items)
                why = parallel.run_many(
                    timed, [(i, (i, v)) for i, v in items if i not in done], jobs,
                    lambda i, res: commit(i, values[i], *res),
                    stop=lambda: max_time is not None and now() - t_start > max_time)
                return {"stopped": "max_time"}.get(why, why)
            for i, values in items:
                if i in done:
                    continue
                if max_time is not None and now() - t_start > max_time:
                    return "max_time"
                t0 = now()
                try:
                    status, obs, info = evaluate(values, i)
                except KeyboardInterrupt:
                    return "interrupted"
                except Exception as e:                 # a crash in one point must not kill the scan
                    status, obs, info = f"error: {type(e).__name__}: {e}", {}, {}
                commit(i, values, status, obs, info, round(now() - t0, 2))
            return None

        stopped = evaluate_all(list(enumerate(points)))
        refined = None
        if refine is not None and stopped is None:
            more = refine([done[i] for i in range(len(points)) if i in done])
            refined = len(more)
            items = []
            for k, (values, src) in enumerate(more):
                origin[len(points) + k] = src
                items.append((len(points) + k, values))
            total[0] = len(points) + len(more)
            stopped = evaluate_all(items)
    rows = [done[i] for i in sorted(done)]
    write_csv(outdir / "points.csv", rows, [p.as_dict() for p in params])
    n_ok = sum(1 for r in rows if r["status"] == "ok")
    summary = {"dir": str(outdir), "points": total[0], "done": len(rows), "ok": n_ok,
               "failed": len(rows) - n_ok, "stopped": stopped, "csv": str(outdir / "points.csv")}
    if refined is not None:
        summary["refine_points"] = refined
    return summary


# --------------------------------------------------------------------------- the output file of a list scan
def _num(x, fmt=None):
    """A number for a CSV file: with ``fmt`` (e.g. '%.6g') as asked; without it the shortest text that gives back the
    same double (``repr``: 330.77437, not 330.77436999999998), so nothing is lost. Empty for no value."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(v):
        return ""
    return fmt % v if fmt else repr(v)


class RowWriter:
    """``--output FILE.csv``: every point as one row, written and flushed as soon as the point is done and in the order
    of the scan (a point that ends early waits for those before it). For a list scan (``table``) the row is the
    original line of the file, the same text; otherwise it is ``index`` and the scanned parameters (``params``). Then
    one column per entry of ``columns`` [(column name, key of the row: an observable, a parameter or chi2)] with the
    number in ``fmt`` (def.: the shortest text that gives back the same number, see ``_num``), and the status column (``status``, ``flavio_status`` for the predictions of the EFT chain): 'ok',
    or why the point has no value (the failure, an error of flavio for one observable, the EFT not valid there, or a
    column that the point does not have). ``where`` (parsed by hepmate.plot.parse_where) keeps only the points that
    satisfy it. Nothing is overwritten: an existing file is an error unless the scan is resumed, which writes it
    again from the rows already done."""

    def __init__(self, path, table, columns, status="flavio_status", fmt=None, resume=False, where=(), params=()):
        self.path, self.table, self.fmt = Path(path), table, fmt
        self.columns = list(columns)              # [(column name, key of the row's obs)]
        self.status = status
        self.where = list(where)
        self.params = list(params)
        if self.path.exists() and not resume:
            raise FileExistsError(tr("{0} already exists: choose another name for --output (nothing is overwritten)",
                                     self.path))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.delim = (table or {}).get("delimiter") or ","
        self.fh = open(self.path, "w", newline="", encoding="utf-8")
        self._line(0, None, [c for c, _ in self.columns] + [status])
        self.next, self.waiting, self.written = 0, {}, 0

    def _cells(self, cells):
        import io
        buf = io.StringIO()
        csv.writer(buf, delimiter=self.delim, lineterminator="").writerow(cells)
        return buf.getvalue()

    def _line(self, k, row, new):
        """Line ``k`` of the output (0: the header): for a list scan the line of the file as it was written, else the
        index and the parameters of ``row``; then the new cells."""
        if self.table is None:
            old = self._cells(["index"] + self.params if k == 0 else
                              [row.get("index")] + [_num((row.get("params") or {}).get(n), self.fmt) for n in self.params])
        else:
            lines = self.table.get("lines")
            old = lines[k] if lines else self._cells(self.table["names"] if k == 0 else self.table["rows"][k - 1])
        self.fh.write(old + self.delim + self._cells(new) + "\n")
        self.fh.flush()

    @staticmethod
    def value(row, key):
        if key == "chi2":
            return row.get("chi2")
        obs = row.get("obs") or {}
        return obs[key] if key in obs else (row.get("params") or {}).get(key)

    def status_text(self, row):
        st = row.get("status")
        obs, info = row.get("obs") or {}, row.get("info") or {}
        if st != "ok":
            return str(st)
        missing = [k for _, k in self.columns if self.value(row, k) is None]
        if obs.get("eft_valid") == 0.0 and (not missing or any(k.startswith("flavio:") for k in missing)):
            return "EFT not valid (lightest new state {0:.4g} GeV)".format(obs.get("m_new_min", float("nan")))
        errs = {k: v for k, v in (info.get("flavio_errors") or {}).items()
                if any(key == f"flavio:{k}" for _, key in self.columns)} if info.get("flavio_errors") else {}
        if errs:                                   # the file is data: its texts are not translated
            return "; ".join(f"{k}: {v}" for k, v in errs.items())
        if missing:
            return "not computed: " + ", ".join(missing)
        return "ok"

    def keep(self, row):
        if not self.where:
            return True
        from .plot import select
        return bool(select([flat(row)], self.where))

    def add(self, i, row):
        self.waiting[i] = row
        while self.next in self.waiting:
            r = self.waiting.pop(self.next)
            if self.keep(r):
                self._line(self.next + 1, r, [_num(self.value(r, k), self.fmt) for _, k in self.columns]
                           + [self.status_text(r)])
                self.written += 1
            self.next += 1
        self.fh.flush()

    def close(self):
        if not self.fh.closed:
            self.fh.close()
