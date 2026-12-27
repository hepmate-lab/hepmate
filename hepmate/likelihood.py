"""The likelihood of scans, fits and profiles: smelli by default, plus optional data of the user.

    chi2 = dchi2_smelli + dchi2_hs + sum of the terms of the user's data

``dchi2_hs`` is the HiggsSignals chi2 of the point minus that of an SM-like scalar at 125.09 GeV; it is part of
the likelihood when HiggsTools is set up and smelli is (modes ``smelli`` and ``both``), and then smelli's
``higgs`` sector is left out. HiggsBounds is a veto in every mode: a point with ``hb_allowed = 0`` has no chi2
(decisions of the user, 1-2 Dec 2026; see hepmate.steps.higgstools). So are the Z' searches of Z'-explorer: a point
with ``zp_allowed = 0`` (largest S above 1) has no chi2 (decision of the user, 2 Dec 2026; see hepmate.steps.zprime).

``dchi2_smelli`` is -2 Δ log L of smelli with respect to the SM, computed per point by the EFT chain
(``hepmate.eftchain``) for the sectors kept by the screening. It exists only where the EFT is valid; a
point outside (``eft_valid = 0``) has no chi2 when smelli is part of the likelihood. The user's data come
from the ``likelihood:`` block of the YAML::

    likelihood:
      mode: both                   # smelli | user | both (def.: both with data, smelli without)
      eft_min_mass: 1000           # GeV: lightest new state for the EFT to be trusted (def. 1000)
      mass_tolerance: 0.10         # flag points where a heavy mass of SPheno differs more from the Lagrangian one
      smelli:                      # all optional
        include: [lfv, ewpt]       # fixed sectors: no screening
        exclude: [fast:quarks]     # sectors never used
        threshold: 0.01            # screening: keep sectors with |Δ log L| above this at a reference point
        reference_points: 8        # screening: random points of the box
        fix_ckm: false
        observables: [BR(mu->egamma)]   # smelli predictions stored as flavio:<obs> (def.: muon and tau LFV)
      data:
        - {observable: omega_h2, value: 0.12, sigma: 0.001, theory: '10%'}
        - {observable: BR(mu->egamma), upper: 1.5e-13, cl: 0.90}
        - {observable: sigma_SI_p, upper: {curve: data/si_limit.csv, x: m_dm}, cl: 0.90}
    derived:
      R_3e: 'BR(mu->3e) / BR(mu->egamma)'

``likelihood:`` can also be just the list of data. The old ``fit.data`` block is still read when there is
no ``likelihood:`` block, with its old meaning: the user's data alone (mode ``user``) unless a mode is given. A datum whose observable smelli also contains (same flavio name, or a known
SPheno name of it such as ``BR(mu->3e)`` for ``BR(mu->eee)``, or listed in ``replaces:``) replaces it:
smelli leaves it out and HEPmate says so. HEPmate ships no experimental numbers: every value, limit and
curve is the user's.

Terms of a datum (``pull`` is the signed distance that is squared):
  value + sigma            Gaussian; ``sigma: [minus, plus]`` asymmetric; ``theory`` (number or '10%')
                           added in quadrature; ``log: true`` in log10 (sigma in dex)
  upper / lower            zero while satisfied, ``(log10(model/limit)/width)²`` when violated (def. width
                           0.1 dex; ``log: false``: linear)
  upper + cl               half-normal likelihood: chi2 = (model/sigma)², with the limit at that CL
  upper: {curve, x}        a limit that depends on another column, read from a two-column file
"""
import ast
import bisect
import math
import operator
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import decays
from .i18n import t as tr

HUGE = 1e6
MODES = ("smelli", "user", "both")
SIGMAS = (1, 2, 3)
MAX_SIGMA = 8.0


# =========================================================================================== data
@dataclass
class Datum:
    observable: str
    kind: str                  # 'gauss' | 'upper' | 'lower'
    target: float              # value or limit (None for a limit given as a curve)
    scale: float               # sigma or width (sigma for model > value when the error is asymmetric)
    log: bool = False
    scale_minus: float = None  # sigma for model < value (asymmetric errors)
    theory_rel: float = 0.0    # theory error as a fraction of the prediction
    theory_abs: float = 0.0    # theory error in the units of the observable
    cl: float = None           # confidence level of a limit treated as a half-normal likelihood
    curve: object = None       # Curve: the limit as a function of the column ``x``
    x: str = None
    replaces: tuple = ()       # smelli observables this datum replaces (besides its own name)

    def as_dict(self):
        d = {"observable": self.observable, "kind": self.kind, "target": self.target,
             "scale": self.scale, "log": self.log}
        for k in ("scale_minus", "cl", "x"):
            if getattr(self, k) is not None:
                d[k] = getattr(self, k)
        for k in ("theory_rel", "theory_abs"):
            if getattr(self, k):
                d[k] = getattr(self, k)
        if self.curve is not None:
            d["curve"] = str(self.curve.path)
        if self.replaces:
            d["replaces"] = list(self.replaces)
        return d

    @property
    def levels(self):
        """Values of the ``raw`` field of a term where the datum draws its edge on a plot:
        +-1 sigma for a Gaussian datum, the limit itself for a limit."""
        return (-1.0, 1.0) if self.kind == "gauss" else (0.0,)


def _theory(d, o):
    """'10%' -> (0.1, 0), 0.02 -> (0, 0.02)."""
    v = d.get("theory")
    if v is None:
        return 0.0, 0.0
    try:
        if isinstance(v, str) and v.strip().endswith("%"):
            rel, ab = float(v.strip()[:-1]) / 100.0, 0.0
        else:
            rel, ab = 0.0, float(v)
    except ValueError:
        raise ValueError(tr("likelihood: {0}: theory must be a number or a percentage like '10%'", o)) from None
    if rel < 0 or ab < 0:
        raise ValueError(tr("likelihood: {0}: theory must be a number or a percentage like '10%'", o))
    return rel, ab


def z_of_cl(cl):
    """Number of sigmas of a one-sided limit at confidence level ``cl`` for a half-normal likelihood
    (a null measurement 0 +- sigma restricted to positive values): 1.645 for 90 %, 1.960 for 95 %."""
    from statistics import NormalDist
    return NormalDist().inv_cdf(0.5 + cl / 2.0)


def parse_data(items, base_dir=None):
    """The list of data of ``likelihood:`` (or ``fit.data``) -> [Datum]. ``base_dir``: folder of the YAML,
    for curve files."""
    out = []
    if not isinstance(items, (list, tuple)) or not items:
        raise ValueError(tr("likelihood: the data must be a list of observables with value/sigma or upper/lower"))
    for d in items:
        if not isinstance(d, dict) or "observable" not in d:
            raise ValueError(tr("likelihood: every datum needs 'observable' (got {0})", d))
        o = decays.canonical(str(d["observable"]))       # BR(25 -> 22, 22) is the column BR(25->22,22)
        rel, ab = _theory(d, o)
        rep = d.get("replaces") or ()
        rep = (rep,) if isinstance(rep, str) else tuple(str(x) for x in rep)
        if "value" in d:
            if not d.get("sigma"):
                raise ValueError(tr("likelihood: {0} has value but no sigma", o))
            sg, minus = d["sigma"], None
            if isinstance(sg, (list, tuple)):
                if len(sg) != 2:
                    raise ValueError(tr("likelihood: {0}: an asymmetric sigma is [minus, plus]", o))
                minus, sg = abs(float(sg[0])), abs(float(sg[1]))
                if minus <= 0:
                    raise ValueError(tr("likelihood: invalid sigma/width/value for {0}", o))
            x = Datum(o, "gauss", float(d["value"]), float(sg), bool(d.get("log", False)), scale_minus=minus,
                      theory_rel=rel, theory_abs=ab, replaces=rep)
            if x.log and (rel or ab):
                raise ValueError(tr("likelihood: {0}: a theory error cannot be combined with log: true (give sigma in dex)", o))
        elif "upper" in d or "lower" in d:
            kind = "upper" if "upper" in d else "lower"
            lim, curve, xcol = d[kind], None, None
            if isinstance(lim, dict):
                if "curve" not in lim or "x" not in lim:
                    raise ValueError(tr("likelihood: {0}: a limit curve needs 'curve' (CSV file) and 'x' (column)", o))
                curve, xcol, lim = Curve.read(lim["curve"], base_dir), str(lim["x"]), None
            else:
                lim = float(lim)
            cl = d.get("cl")
            if cl is not None:
                cl = float(cl)
                if kind != "upper" or not 0 < cl < 1:
                    raise ValueError(tr("likelihood: {0}: cl needs an upper limit and a confidence level between 0 and 1", o))
            positive = curve.positive if curve is not None else lim > 0
            if cl is not None and not positive:
                raise ValueError(tr("likelihood: invalid sigma/width/value for {0}", o))
            log = False if cl is not None else bool(d.get("log", positive))
            width = float(d.get("width", 0.1 if log else (abs(lim) * 0.1 if lim else 0) or 1.0))
            if (rel or ab) and cl is None:
                raise ValueError(tr("likelihood: {0}: a theory error on a limit needs cl", o))
            x = Datum(o, kind, lim, width, log, theory_rel=rel, theory_abs=ab, cl=cl, curve=curve, x=xcol,
                      replaces=rep)
        else:
            raise ValueError(tr("likelihood: {0} needs value+sigma, upper or lower", o))
        if x.scale <= 0 or (x.log and x.target is not None and x.target <= 0):
            raise ValueError(tr("likelihood: invalid sigma/width/value for {0}", o))
        out.append(x)
    return out


def _sigma_tot(d, model, sigma):
    return math.sqrt(sigma ** 2 + (d.theory_rel * model) ** 2 + d.theory_abs ** 2)


def term(d, obs):
    """Contribution of one datum. ``obs`` holds the observables (and, for a limit curve, the column ``x``).

    ``raw`` is a signed field for plots whose edge values are ``d.levels`` (+-1 for a Gaussian datum; 0 on
    a limit, positive where it is violated). A limit curve outside the range of its file is not applied
    (``applied: False``, chi2 = 0). In log scale a vanishing prediction satisfies an upper limit.
    """
    if d.observable not in obs or obs[d.observable] is None:
        raise KeyError(d.observable)
    model = float(obs[d.observable])
    target = d.target
    if d.curve is not None:
        if d.x not in obs:
            raise KeyError(d.x)
        target = d.curve.at(obs[d.x])
        if target is None:
            return {"observable": d.observable, "kind": d.kind, "model": model, "target": None, "pull": 0.0,
                    "chi2": 0.0, "raw": float("nan"), "applied": False}
    if d.kind == "gauss":
        if d.log:
            z = HUGE if model <= 0 else (math.log10(model) - math.log10(target)) / d.scale
        else:
            sigma = d.scale_minus if (d.scale_minus is not None and model < target) else d.scale
            z = (model - target) / _sigma_tot(d, model, sigma)
        raw = z
    elif d.cl is not None:                       # half-normal likelihood of an upper limit
        z = max(model, 0.0) / _sigma_tot(d, model, target / z_of_cl(d.cl))
        raw = model - target
    else:
        if d.log:
            # log scale: a vanishing (or negative) prediction is below any upper limit and above no lower one
            raw = -HUGE if model <= 0 else (math.log10(model) - math.log10(target)) / d.scale
        else:
            raw = (model - target) / d.scale
        z = max(raw, 0.0) if d.kind == "upper" else min(raw, 0.0)
        if d.kind == "lower":
            raw = -raw
    z = max(-HUGE, min(HUGE, z))
    raw = max(-HUGE, min(HUGE, raw))
    return {"observable": d.observable, "kind": d.kind, "model": model, "target": target, "pull": z,
            "chi2": z * z, "raw": raw}


def terms(data, obs):
    """Per-datum contributions. Raises KeyError for an observable the chain does not produce."""
    return [term(d, obs) for d in data]


def chi2(data, obs):
    return sum(x["chi2"] for x in terms(data, obs))


def n_data(data, ts):
    """Degrees of freedom of the user's data: Gaussian terms plus the limits that are active (violated)."""
    return sum(1 for d, x in zip(data, ts) if d.kind == "gauss" or x["chi2"] > 0)


# =========================================================================================== expressions
FUNCS = {"abs": abs, "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "exp": math.exp, "min": min, "max": max,
         "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
         "atan2": math.atan2}
CONSTS = {"pi": math.pi}
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow}
_UN = {ast.USub: operator.neg, ast.UAdd: operator.pos}


def _substitute(expr, names):
    """Replace the column names found in ``expr`` (longest first) by placeholders; -> (text, {placeholder: name})."""
    used = {}
    for k, name in enumerate(sorted(names, key=len, reverse=True)):
        if name in FUNCS or name in CONSTS:
            continue
        pat = (r"(?<![\w.:])" if re.match(r"\w", name) else "") + re.escape(name) \
            + (r"(?![\w.(])" if re.search(r"\w$", name) else "")
        ph = f"__c{k}__"
        expr, n = re.subn(pat, ph, expr)
        if n:
            used[ph] = name
    return expr, used


def _eval(node, env):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in CONSTS:
            return CONSTS[node.id]
        raise KeyError(node.id)
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        return _BIN[type(node.op)](_eval(node.left, env), _eval(node.right, env))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        return _UN[type(node.op)](_eval(node.operand, env))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
        return FUNCS[node.func.id](*[_eval(a, env) for a in node.args])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        raise KeyError(node.func.id + "(...)")           # m(label) or BR(...) of a column this row does not have
    raise ValueError(tr("Not allowed in an expression: {0}", ast.dump(node)[:60]))


def evaluate(expr, row):
    """Value of ``expr`` for a row {column: number}. KeyError: a column is missing; ValueError: bad expression;
    ArithmeticError: the expression fails at this point (division by zero, log of a negative number)."""
    text, used = _substitute(decays.normalize_text(expr), [k for k, v in row.items() if isinstance(v, (int, float))])
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError:
        raise KeyError(str(expr)) from None          # what is left unparsed is usually a missing column
    try:
        v = _eval(tree, {ph: float(row[name]) for ph, name in used.items()})
    except ValueError as e:
        if "math domain" in str(e):
            raise ArithmeticError(str(e)) from None
        raise
    if isinstance(v, complex) or math.isnan(v) or math.isinf(v):
        raise ArithmeticError(tr("the result is not a finite real number"))
    return v


def check_expression(expr):
    """Reject at load time what can never be evaluated (calls, attributes, ...), whatever the columns are."""
    decays.find(expr)                                                                             # width(P), BR(P->A,B)
    text = re.sub(r"(?:flavio:)?[A-Za-z_][\w.]*\([^()]*->[^()]*\)|(?<![\w.:])(?:m|width)\([^()]*\)", "1",
                  str(expr))                                                                      # BR(a->b), m(label)
    text = re.sub(r"[A-Za-z_]\w*(\.\d+)+", "1", text)                                            # MINPAR.5
    text = re.sub(r"(?<![\w.])Im\(\s*[A-Za-z_]\w*\s*(?:\[[\d,\s]+\])?\s*\)", "1", text)       # Im(y_N[1,2])
    text = re.sub(r"[A-Za-z_]\w*\[[\d,\s]+\]", "1", text)                                         # y_N[1,2]
    text = re.sub(r"(?:dlogL|flavio):[\w:()\->, ]+", "1", text)                                   # dlogL:lfv
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError:
        raise ValueError(tr("Cannot read the expression '{0}'", expr)) from None
    for n in ast.walk(tree):
        ok = isinstance(n, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Name, ast.Load, ast.Constant,
                            ast.Call) + tuple(_BIN) + tuple(_UN))
        if isinstance(n, ast.Call):
            ok = isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords
        if isinstance(n, ast.Constant):
            ok = isinstance(n.value, (int, float)) and not isinstance(n.value, bool)
        if not ok:
            raise ValueError(tr("Cannot read the expression '{0}'", expr))


# =========================================================================================== limit curves
@dataclass
class Curve:
    """A limit as a function of another column: two columns (x, limit) in a CSV or whitespace file.

    Interpolation is linear in log-log when every number is positive, linear otherwise. Outside the
    range of the file ``at`` returns None: the limit is not applied there (never extrapolated).
    """
    path: Path
    xs: list
    ys: list

    @property
    def positive(self):
        return all(v > 0 for v in self.xs + self.ys)

    @classmethod
    def read(cls, path, base_dir=None):
        p = Path(path)
        if not p.is_absolute() and base_dir is not None:
            p = Path(base_dir) / p
        if not p.is_file():
            raise ValueError(tr("Limit curve not found: {0}", p))
        pts = []
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            f = [x for x in re.split(r"[,;\s]+", ln) if x]
            try:
                pts.append((float(f[0]), float(f[1])))
            except (ValueError, IndexError):
                if pts:                                    # a header line is fine, garbage after the data is not
                    raise ValueError(tr("Limit curve {0}: cannot read the line '{1}'", p, ln)) from None
        pts.sort()
        if len(pts) < 2 or any(a[0] == b[0] for a, b in zip(pts, pts[1:])):
            raise ValueError(tr("Limit curve {0}: needs at least two points with different x", p))
        return cls(p, [a for a, _ in pts], [b for _, b in pts])

    def at(self, x):
        if x is None or not self.xs[0] <= x <= self.xs[-1]:
            return None
        i = min(max(bisect.bisect_right(self.xs, x) - 1, 0), len(self.xs) - 2)
        x0, x1, y0, y1 = self.xs[i], self.xs[i + 1], self.ys[i], self.ys[i + 1]
        if self.positive:
            u = (math.log(x) - math.log(x0)) / (math.log(x1) - math.log(x0))
            return math.exp(math.log(y0) + u * (math.log(y1) - math.log(y0)))
        return y0 + (x - x0) / (x1 - x0) * (y1 - y0)


# =========================================================================================== levels
def dchi2_of_sigma(n, dof):
    """Δχ² of an n-sigma region for ``dof`` parameters: chi2.ppf(erf(n/√2), dof) (2.30, 6.18, 11.83 for 2)."""
    from scipy import stats
    return float(stats.chi2.ppf(math.erf(n / math.sqrt(2.0)), dof))


def sigma_of_dchi2(d, dof):
    """Inverse of :func:`dchi2_of_sigma` (two-sided Gaussian equivalent), capped at MAX_SIGMA."""
    from scipy import stats
    if d is None or not math.isfinite(d) or d <= 0:
        return 0.0 if d is not None and math.isfinite(d) else MAX_SIGMA
    if d >= dchi2_of_sigma(MAX_SIGMA, dof):
        return MAX_SIGMA
    p = float(stats.chi2.sf(d, dof))
    return min(MAX_SIGMA, float(stats.norm.isf(p / 2.0)))


def levels(dof, sigmas=SIGMAS):
    """{'1σ': Δχ², ...} for ``dof`` parameters."""
    return {f"{n:g}σ": dchi2_of_sigma(n, dof) for n in sigmas}


# =========================================================================================== the likelihood
# FlavorKit (SPheno) names of LFV observables that smelli/flavio write differently
_ALIASES = {"BR(mu->3e)": "BR(mu->eee)", "BR(tau->3e)": "BR(tau->eee)", "BR(tau->3mu)": "BR(tau->mumumu)",
            "BR(mu->e gamma)": "BR(mu->egamma)", "BR(tau->e gamma)": "BR(tau->egamma)",
            "BR(tau->mu gamma)": "BR(tau->mugamma)"}
_CR = re.compile(r"^CR\(mu-e,\s*(\w+)\)$")


def _key(name):
    return re.sub(r"\s+", "", str(name))


def smelli_names(observable):
    """flavio names a HEPmate column may stand for: itself, without 'flavio:', and the FlavorKit aliases."""
    o = str(observable)
    if o.startswith("flavio:"):
        o = o[len("flavio:"):]
    out = {o}
    for a, b in _ALIASES.items():
        if _key(a) == _key(o):
            out.add(b)
    m = _CR.match(o)
    if m:
        out.add(f"CR(mu->e, {m.group(1)})")
    return out


@dataclass
class Likelihood:
    data: list = field(default_factory=list)          # [Datum]
    derived: dict = field(default_factory=dict)       # {name: expression}
    mode: str = "smelli"                              # smelli | user | both
    smelli: dict = field(default_factory=dict)        # settings of the smelli part
    min_mass: float = 1000.0                          # GeV, validity of the EFT
    source: str = None                                # 'likelihood', 'fit.data' or None
    mass_tolerance: float = 0.10                      # Lagrangian vs SPheno heavy masses: flagged above this
    replaced: dict = field(default_factory=dict)      # {datum observable: [(sector, smelli observable)]}
    higgstools: bool = False                          # HiggsTools at every point: HiggsBounds veto, HiggsSignals term
    zprime: bool = False                              # Z'-explorer at every point: a veto

    @property
    def uses_higgs(self):
        """The HiggsSignals Δχ² is a term (it replaces smelli's higgs sector, so only where smelli is used)."""
        return self.higgstools and self.uses_smelli

    @property
    def uses_smelli(self):
        return self.mode in ("smelli", "both")

    @property
    def uses_data(self):
        return self.mode in ("user", "both") and bool(self.data)

    def add_derived(self, values, obs):
        """New observables from the ``derived:`` block. A column that is missing leaves the derived one out;
        an arithmetic failure raises ArithmeticError."""
        out = dict(obs)
        for name, expr in self.derived.items():
            try:
                out[name] = evaluate(expr, {**values, **out})
            except KeyError:
                continue
            except ArithmeticError as e:
                raise ArithmeticError(f"{name}: {e}") from None
        return out

    def wrap(self, evaluate_point):
        """An evaluator (``scan.Evaluator`` interface) that also returns the derived observables."""
        if not self.derived:
            return evaluate_point

        def ev(values, tag="x"):
            status, obs, info = evaluate_point(values, tag)
            if status == "ok":
                try:
                    obs = self.add_derived(values, obs)
                except ArithmeticError as e:
                    status = f"derived_failed: {e}"
            return status, obs, info
        for k in ("close", "screen", "full", "chain", "jobs", "model_values", "rules"):
            if hasattr(evaluate_point, k):
                setattr(ev, k, getattr(evaluate_point, k))
        return ev

    def evaluate(self, row):
        """(chi2, terms of the user's data, smelli part) of a row {column: value}; chi2 is None when smelli is
        part of the likelihood and the point has no smelli value (EFT not valid, or the chain failed).
        KeyError: a datum's observable is not in the row."""
        sm = None
        if self.higgstools and row.get("hb_allowed") == 0.0:
            return None, [], None                    # excluded by HiggsBounds: a veto, not a term
        if self.zprime and row.get("zp_allowed") == 0.0:
            return None, [], None                    # excluded by the Z' searches: a veto
        if self.uses_smelli:
            sm = row.get("dchi2_smelli")
            if row.get("eft_valid") != 1.0 or sm is None or not math.isfinite(float(sm)):
                return None, [], None
        try:
            ts = terms(self.data, row) if self.uses_data else []
        except KeyError:
            if row.get("eft_valid") == 0.0:          # an observable of the EFT chain, not computed outside its validity
                return None, [], None
            raise
        c2 = sum(x["chi2"] for x in ts) + (float(sm) if sm is not None else 0.0)
        if self.uses_higgs:
            hs = row.get("dchi2_hs")
            if hs is None or not math.isfinite(float(hs)):
                return None, [], None
            c2 += float(hs)
        return c2, ts, sm

    def chi2(self, row):
        return self.evaluate(row)[0]

    def replacements(self, smelli_observables):
        """Observables of smelli that the user's data replace -> (list to exclude, [(datum, sector, observable)]).
        ``smelli_observables`` is {sector file: [names]} as the smelli session reports it."""
        if not (self.uses_smelli and self.uses_data):
            return [], []
        index = {}
        for sec, names in (smelli_observables or {}).items():
            for n in names:
                index.setdefault(_key(n), []).append((sec, n))
        excl, notes = [], []
        for d in self.data:
            for cand in sorted(smelli_names(d.observable) | set(d.replaces)):
                for sec, n in index.get(_key(cand), []):
                    if n not in excl:
                        excl.append(n)
                    notes.append((d.observable, sec, n))
                    self.replaced.setdefault(d.observable, []).append((sec, n))
        return excl, notes

    def ndof_note(self):
        """Number of Gaussian data (user's), to tell whether a 'best fit' means anything."""
        return sum(1 for d in self.data if d.kind == "gauss") if self.uses_data else 0


def why_no_chi2(row):
    """Why a row with status 'ok' has no chi2: 'hb_excluded', 'zp_excluded', 'eft_not_valid' or None (in that
    order)."""
    if row.get("hb_allowed") == 0.0:
        return "hb_excluded"
    if row.get("zp_allowed") == 0.0:
        return "zp_excluded"
    if row.get("eft_valid") == 0.0:
        return "eft_not_valid"
    return None


def read_derived(block):
    if not block:
        return {}
    if not isinstance(block, dict):
        raise ValueError(tr("derived: must be a mapping name -> expression"))
    out = {}
    for name, expr in block.items():
        check_expression(expr)
        out[str(name)] = decays.normalize_text(expr)
    return out


def load(spec, mode=None, allow_empty=False):
    """The likelihood of a model YAML (``likelihood:`` or, without it, ``fit.data``; ``derived:``).

    ``mode`` (from the command line) overrides ``likelihood.mode``; by default it is 'both' when there are
    data and 'smelli' otherwise. A 'user' or 'both' likelihood without data is an error, except 'user' with
    ``allow_empty`` (a profile of vetoes only: the caller checks that a veto runs)."""
    import yaml
    with open(spec, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}
    derived = read_derived(doc.get("derived"))
    block = doc.get("likelihood")
    settings = {}
    items, source = None, None
    if isinstance(block, list):
        items, source = block, "likelihood"
    elif isinstance(block, dict):
        settings = block
        items = block.get("data")
        source = "likelihood" if items else None
    elif block is not None:
        raise ValueError(tr("likelihood: must be a list of data or a mapping with data:, mode:, smelli:"))
    if items is None and isinstance(doc.get("fit"), dict) and doc["fit"].get("data"):
        items, source = doc["fit"]["data"], "fit.data"
    data = parse_data(items, Path(spec).resolve().parent) if items else []
    # the old fit.data block keeps its old meaning (the user's data alone); the likelihood: block adds smelli
    m = mode or settings.get("mode") or ("user" if source == "fit.data" else "both" if data else "smelli")
    if m not in MODES:
        raise ValueError(tr("Unknown likelihood mode '{0}': use smelli, user or both", m))
    if m in ("user", "both") and not data and not (allow_empty and m == "user"):
        raise ValueError(tr("The likelihood '{0}' needs data in the likelihood: block of the YAML", m))
    sm = dict(settings.get("smelli") or {})
    for k in ("include", "exclude", "observables"):
        if isinstance(sm.get(k), str):
            sm[k] = [sm[k]]
    if sm.get("include") and sm.get("exclude"):
        raise ValueError(tr("likelihood.smelli: give include or exclude, not both"))
    return Likelihood(data, derived, m, sm, float(settings.get("eft_min_mass", 1000.0)), source,
                      mass_tolerance=float(settings.get("mass_tolerance", 0.10)))
