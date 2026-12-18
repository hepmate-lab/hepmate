"""Rules for the points of ``hepmate scan``, ``fit`` and ``profile`` (request of the user, 10 Dec 2026).

* **Relations** (``--tie NAME=EXPR``, ``relations:`` in the YAML block of the command): a parameter of the model
  computed at every point from the others: ``M_N[2] = 2*M_N[1]``, ``mu_eta2 = (M_N[1]/r)**2``,
  ``y_N[1,2] = a*cos(phi)``. An expression may use the parameters of the run, the other relations (in any order,
  without cycles) and the values of the point (``parameters:`` or ``--point``).
* **Auxiliary variables**: a scanned name that is not a parameter of the model (``r``, ``phi``) is allowed when a
  relation or a condition uses it. It is a column of the table but never reaches SPheno or the EFT chain.
* **Conditions** (``--require "M_N[1] < sqrt(mu_eta2)"``, ``require:``): checked before anything runs. A scan
  samples until it has as many points that satisfy them as were asked for; in a fit, a profile or a list scan a
  point that fails them is not evaluated (status ``condition_failed``, no chi2). They see parameters only.
* **SLHA columns** (``--slha BLOCK.i[.j]`` or ``--slha NAME=BLOCK.i[.j]``, ``slha:``): any entry of the SPheno
  spectrum as a column (``slha:SPHENOLOWENERGY.21``, or the name given).
* **Tuning** (``--tune "lambda1=0.05:0.5:m(hh_1)=125.1"``, ``tune:``): at every point one parameter is solved, inside
  the given range, so that an observable of SPheno takes the given value (bracketed root finding, SPheno alone at
  each iteration); then the whole chain runs at the solution. The parameter becomes a column and ``tune_evals``
  (the runs of SPheno it took) goes to the ``info`` of the row.

Every expression is read with the restricted evaluator of ``hepmate.likelihood`` (numbers, ``+ - * / **``, the
functions of ``FUNCS``, ``pi``): nothing else is evaluated.
"""
import math
import re

from .i18n import t as tr

# a name of a parameter in an expression: Im(y_N[1,2]), y_N[1,2], MINPAR.5, lambda5 (functions are skipped); not
# the exponent of a number (1e-3, 2.5E4: a letter right after a digit or a point; 15 Dec 2026, an agent had to write
# 0.001 in a --tie)
_TOKEN = re.compile(r"(?<![\w.])(?:Im\(\s*[A-Za-z_]\w*\s*(?:\[[^\]]*\])?\s*\)|"
                    r"[A-Za-z_]\w*(?:\s*\[[^\]]*\]|(?:\.[+-]?\d+)+)?)")
_OPS = ("<=", ">=", "==", "!=", "<", ">")
_NOT_SPHENO = ("flavio:", "dlogL:", "hb_", "hs_", "zp_", "dchi2", "chi2")
_NOT_SPHENO_COLUMNS = {"omega_h2", "xf", "sigma_SI_p", "sigma_SI_n", "sigma_SD_p", "sigma_SD_n", "m_dm", "eft_valid",
                       "m_new_min", "matching_scale", "mass_shift", "mnu_1", "mnu_2", "mnu_3", "dm2_21", "dm2_3l",
                       "s2_12", "s2_13", "s2_23", "nu_ordering"}
TUNE_MAX_EVALS = 30


def canonical(name):
    """The spelling used for columns: no spaces (``y_N[1, 2]`` -> ``y_N[1,2]``), SLHA blocks in capitals."""
    from .params import is_lagrangian_name
    n = re.sub(r"\[[^\]]*\]", lambda m: re.sub(r"\s+", "", m.group(0)), str(name).strip())
    n = re.sub(r"^Im\(\s*(.*?)\s*\)$", r"Im(\1)", n)
    n = re.sub(r"\s+\[", "[", n)
    return n if is_lagrangian_name(n) else n.upper()


def _functions():
    from .likelihood import CONSTS, FUNCS
    return FUNCS, CONSTS


def names_in(expr):
    """The parameter names of an expression, canonical, in order of appearance (functions and constants left out)."""
    funcs, consts = _functions()
    out = []
    for m in _TOKEN.finditer(str(expr)):
        tok = m.group(0)
        after = str(expr)[m.end():].lstrip()
        if (tok in funcs and after.startswith("(")) or tok in consts:
            continue
        c = canonical(tok)
        if c not in out:
            out.append(c)
    return out


def normalise(expr):
    """The expression with every name written canonically (so that it matches the columns)."""
    funcs, consts = _functions()

    def sub(m):
        tok = m.group(0)
        if tok in funcs or tok in consts:
            return tok
        return canonical(tok)
    return _TOKEN.sub(sub, str(expr)).strip()


def _check(expr):
    from .likelihood import check_expression
    try:
        check_expression(expr)
    except ValueError:
        raise ValueError(tr("Cannot read the expression '{0}'", expr)) from None


def split_condition(text):
    """'M_N[1] < sqrt(mu_eta2)' -> (left, op, right); the operator is the first one outside brackets."""
    s, depth = str(text), 0
    for i, ch in enumerate(s):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif depth == 0:
            for op in _OPS:
                if s.startswith(op, i) and not (op in ("<", ">") and s[i - 1:i] == "-"):
                    left, right = s[:i].strip(), s[i + len(op):].strip()
                    if left and right:
                        return left, op, right
    raise ValueError(tr("Cannot read the condition '{0}': use EXPRESSION < EXPRESSION (also <=, >, >=, ==, !=)", text))


def _compare(a, op, b):
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b, "!=": a != b}[op]


# --------------------------------------------------------------------------- reading the options
def parse_relations(items):
    """``NAME=EXPR`` texts (``--tie``) or a mapping {name: expression or number} (``relations:``) -> [(name, expr)]."""
    out = []
    if isinstance(items, dict):
        pairs = [(str(k), str(v)) for k, v in items.items()]
    else:
        pairs = []
        for x in items or []:
            if "=" not in str(x):
                raise ValueError(tr("Bad relation '{0}': use NAME=EXPRESSION, e.g. 'M_N[2]=2*M_N[1]'", x))
            k, v = str(x).split("=", 1)
            pairs.append((k, v))
    for k, v in pairs:
        name, expr = canonical(k.strip()), normalise(v)
        if not name or not expr:
            raise ValueError(tr("Bad relation '{0}': use NAME=EXPRESSION, e.g. 'M_N[2]=2*M_N[1]'", f"{k}={v}"))
        _check(expr)
        if name in [n for n, _ in out]:
            raise ValueError(tr("{0} is given by two relations", name))
        out.append((name, expr))
    return out


def parse_require(items):
    out = []
    for x in ([items] if isinstance(items, str) else items or []):
        left, op, right = split_condition(x)
        left, right = normalise(left), normalise(right)
        _check(left)
        _check(right)
        out.append(f"{left} {op} {right}")
    return out


def parse_slha(items):
    """``BLOCK.i[.j]`` or ``NAME=BLOCK.i[.j]`` (``--slha``), or a mapping {name: BLOCK.i[.j]} / a list (``slha:``)
    -> [(column, BLOCK, key)]. The column is ``slha:BLOCK.i.j`` unless a name is given."""
    from .scan import entry_key
    pairs = list(items.items()) if isinstance(items, dict) else [
        (str(x).split("=", 1) if "=" in str(x) else (None, str(x))) for x in ([items] if isinstance(items, str) else items or [])]
    out = []
    for col, entry in pairs:
        e = str(entry).strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[+-]?\d+)+", e):
            raise ValueError(tr("Bad SLHA entry '{0}': use BLOCK.i or BLOCK.i.j, e.g. SPhenoLowEnergy.21", e))
        block, key = entry_key(e)
        name = str(col).strip() if col else "slha:" + ".".join([block] + [str(k) for k in key])
        if not name or re.search(r"[\s,]", name):
            raise ValueError(tr("Bad name '{0}' for an SLHA column: no spaces or commas", name))
        if name in [c for c, _, _ in out]:
            raise ValueError(tr("The column {0} is asked for twice", name))
        out.append((name, block, tuple(key)))
    return out


def parse_tune(item, tol=None):
    """``lambda1=0.05:0.5:m(hh_1)=125.1`` (``--tune``) or {param, range: [lo, hi], observable, value, tolerance}
    (``tune:``) -> dict. The default tolerance is 1e-4 of the value (absolute 1e-12 for a value 0)."""
    if not item:
        return None
    if isinstance(item, dict):
        try:
            lo, hi = (float(x) for x in item["range"])
            d = {"param": canonical(item["param"]), "lo": lo, "hi": hi, "observable": str(item["observable"]).strip(),
                 "value": float(item["value"])}
        except (KeyError, TypeError, ValueError):
            raise ValueError(tr("tune: needs param, range: [min, max], observable and value")) from None
        tol = item.get("tolerance", tol)
    else:
        s = str(item)
        try:
            name, rest = s.split("=", 1)
            lo, hi, target = rest.split(":", 2)
            obs, value = target.rsplit("=", 1)
            d = {"param": canonical(name.strip()), "lo": float(lo), "hi": float(hi), "observable": obs.strip(),
                 "value": float(value)}
        except ValueError:
            raise ValueError(tr("Bad --tune '{0}': use PARAM=min:max:OBSERVABLE=value, e.g. 'lambda1=0.05:0.5:m(hh_1)=125.1'",
                                s)) from None
    from .decays import canonical as dcanon
    d["observable"] = dcanon(d["observable"])
    if not d["lo"] < d["hi"]:
        raise ValueError(tr("{0}: the range must have min < max", d["param"]))
    o = d["observable"]
    if o.startswith(_NOT_SPHENO) or o in _NOT_SPHENO_COLUMNS:
        raise ValueError(tr("--tune: {0} is not an output of SPheno (a mass m(...), a width, a branching ratio, an "
                            "LFV observable of FlavorKit or an slha: column)", o))
    d["tolerance"] = float(tol) if tol is not None else (1e-4 * abs(d["value"]) or 1e-12)
    if not d["tolerance"] > 0:
        raise ValueError(tr("--tune: the tolerance must be positive"))
    return d


def spec_from(a, block):
    """The rules of a run from the command line (``--tie``, ``--require``, ``--slha``, ``--tune``, ``--tune-tol``)
    and, for what the command line does not give, the YAML block of the command (``relations``, ``require``,
    ``slha``, ``tune``). -> a dict of plain data (it goes to the configuration of the run)."""
    block = block or {}
    tie = getattr(a, "tie", None) or []
    req = getattr(a, "require", None) or []
    sl = getattr(a, "slha", None) or []
    tune = getattr(a, "tune", None)
    spec = {
        "relations": parse_relations(tie) if tie else parse_relations(block.get("relations") or {}),
        "require": parse_require(req) if req else parse_require(block.get("require") or []),
        "slha": parse_slha(sl) if sl else parse_slha(block.get("slha") or []),
        "tune": parse_tune(tune, getattr(a, "tune_tol", None)) if tune
        else parse_tune(block.get("tune"), getattr(a, "tune_tol", None)),
    }
    return spec


def config(spec):
    """The part of the configuration (and of its hash) that the rules add: only what is used, so that a run made
    before the rules existed keeps its hash."""
    out = {}
    if spec.get("relations"):
        out["relations"] = {n: e for n, e in spec["relations"]}
    if spec.get("require"):
        out["require"] = list(spec["require"])
    if spec.get("slha"):
        out["slha"] = {c: ".".join([b] + [str(k) for k in key]) for c, b, key in spec["slha"]}
    if spec.get("tune"):
        out["tune"] = dict(spec["tune"])
    return out


def empty(spec):
    return not spec or not any(spec.get(k) for k in ("relations", "require", "slha", "tune"))


def is_spheno_observable(name):
    o = str(name)
    return not (o.startswith(_NOT_SPHENO) or o in _NOT_SPHENO_COLUMNS)


# --------------------------------------------------------------------------- the rules at a point
class PointRules:
    """The relations and conditions of a run, checked against the model and the point.

    ``apply(values)`` -> (the values for the chain: the scanned parameters of the model and the related ones,
    without the auxiliary variables; the columns the rules add: every related parameter). ``accepts(values)``
    -> True when every condition holds (the values after ``apply``, or the scanned ones). ArithmeticError: an
    expression cannot be evaluated at this point (a division by zero, the root of a negative number)."""

    def __init__(self, spec, model, point=None, base_slha=(), scanned=()):
        from . import params as pm
        self.model, self.point = model, point
        self.spec = spec or {}
        self.relations = list(self.spec.get("relations") or [])
        self.require = list(self.spec.get("require") or [])
        self._base_slha = list(base_slha)              # [(BLOCK, key, value)] of the SPheno input of the point
        self._lagr = None
        self._sp = None
        self._ent = {}
        self.scanned = [canonical(n) for n in scanned]
        self.auxiliary = [n for n in self.scanned if pm.is_lagrangian_name(n) and not self.is_parameter(n)]
        self.order = self._order()

    # -- names ---------------------------------------------------------------------------------
    def specs(self):
        from . import params as pm
        if self._sp is None:
            self._sp = pm.specs(self.model)
        return self._sp

    def is_parameter(self, name):
        from .scan import is_model_parameter
        return is_model_parameter(self.model, name, self.specs())

    def _entries(self, name):
        """{(BLOCK, key): sign} of a parameter name (empty for an auxiliary variable)."""
        from . import params as pm
        from .scan import entry_key
        if name not in self._ent:
            try:
                if pm.is_lagrangian_name(name):
                    self._ent[name] = {(b, tuple(k)): s for b, k, s in pm.signed_entries(self.model, name, self.specs())}
                else:
                    b, k = entry_key(name)
                    self._ent[name] = {(b, tuple(k)): 1}
            except (ValueError, KeyError):
                self._ent[name] = {}
        return self._ent[name]

    def used(self):
        """Every name used by a relation or a condition."""
        out = []
        for _, e in self.relations:
            out += [n for n in names_in(e) if n not in out]
        for c in self.require:
            out += [n for n in names_in(c) if n not in out]
        return out

    def _order(self):
        """The relations in an order where each comes after those it uses; a cycle is an error."""
        tied = {n for n, _ in self.relations}
        deps = {n: [m for m in names_in(e) if m in tied] for n, e in self.relations}
        done, out, busy = set(), [], set()

        def visit(n):
            if n in done:
                return
            if n in busy:
                raise ValueError(tr("The relations depend on each other in a cycle: {0}", n))
            busy.add(n)
            for m in deps[n]:
                visit(m)
            busy.discard(n)
            done.add(n)
            out.append(n)
        for n, _ in self.relations:
            visit(n)
        expr = dict(self.relations)
        return [(n, expr[n]) for n in out]

    # -- values of the point -----------------------------------------------------------------------
    def base_value(self, name):
        """The value of a parameter at the point of the run (``parameters:``, ``--point``, ``--set``), or None."""
        from . import params as pm
        if not pm.is_lagrangian_name(name):
            from .scan import entry_key
            b, k = entry_key(name)
            for bb, kk, v in reversed(self._base_slha):
                if bb == b and tuple(kk) == tuple(k):
                    return float(v)
        if self._lagr is None:
            try:
                self._lagr = pm.read(self.model, point=self.point)
            except (ValueError, KeyError):
                self._lagr = {}
        try:
            return pm.get_value(self.model, self._lagr, name, self.specs())
        except (ValueError, KeyError):
            return None

    def _resolve(self, name, env):
        """The value of ``name`` at this point: given (scanned or related), the same entry under another name
        (``M_N[1]`` and ``M_N[1,1]``), or the value of the point."""
        if name in env:
            return env[name]
        mine = self._entries(name)
        if mine:
            for other, v in env.items():
                theirs = self._entries(other)
                common = set(mine) & set(theirs)
                if common:
                    k = next(iter(common))
                    return v * mine[k] * theirs[k]
        v = self.base_value(name)
        if v is None:
            raise KeyError(name)
        return v

    def _eval(self, expr, env):
        from .likelihood import evaluate
        row = {n: self._resolve(n, env) for n in names_in(expr)}
        return evaluate(expr, row)

    # -- checks before the run -------------------------------------------------------------------
    def check(self, eft=False):
        """Errors that no point can avoid: a related name that is not a parameter of the model or that is also
        scanned, an auxiliary variable that nothing uses, a name without a value, an SLHA entry with the EFT chain."""
        from . import params as pm
        tied = [n for n, _ in self.relations]
        for n in tied:
            if not self.is_parameter(n):
                raise ValueError(tr("{0}: a relation must give a parameter of the model (a name of the Lagrangian or "
                                    "an entry of the SPheno input)", n))
            if eft and not pm.is_lagrangian_name(n):
                raise ValueError(tr("With the EFT chain a relation must give a name of the Lagrangian, not an SPheno "
                                    "entry: {0}", n))
            clash = [s for s in self.scanned if set(self._entries(s)) & set(self._entries(n))]
            if clash:
                raise ValueError(tr("{0} is scanned and also given by a relation", clash[0]))
        used = self.used()
        for n in self.auxiliary:
            if n not in used:
                raise ValueError(tr("{0} is not a parameter of the model; a variable of the run that is not one must "
                                    "be used by a relation (--tie) or a condition (--require)", n))
        env = {n: 1.0 for n in self.scanned}
        env.update({n: 1.0 for n in tied})
        for n in used:
            try:
                self._resolve(n, env)
            except KeyError:
                raise ValueError(tr("{0}: not a parameter of the run, of a relation or of the point; relations and "
                                    "conditions see parameters only (the observables are known after the chain: use "
                                    "--where of hepmate plot, or --refine of hepmate scan)", n)) from None
        tune = self.spec.get("tune")
        if tune:
            p = tune["param"]
            if not self.is_parameter(p):
                raise ValueError(tr("--tune: {0} is not a parameter of the model", p))
            if eft and not pm.is_lagrangian_name(p):
                raise ValueError(tr("With the EFT chain the tuned parameter must be a name of the Lagrangian: {0}", p))
            if any(set(self._entries(s)) & set(self._entries(p)) for s in self.scanned + tied):
                raise ValueError(tr("--tune: {0} is also scanned or given by a relation", p))

    # -- at every point --------------------------------------------------------------------------
    def apply(self, values):
        env = {canonical(k): v for k, v in values.items()}
        cols = {}
        for n, e in self.order:
            try:
                v = self._eval(e, env)
            except KeyError as k:
                raise ArithmeticError(tr("{0}: no value for {1}", n, k)) from None
            except ArithmeticError as err:
                raise ArithmeticError(f"{n}: {err}") from None
            env[n] = cols[n] = v
        model_values = {k: v for k, v in env.items() if k not in self.auxiliary}
        return model_values, cols

    def accepts(self, values):
        env = {canonical(k): v for k, v in values.items()}
        for c in self.require:
            left, op, right = split_condition(c)
            try:
                if not _compare(self._eval(left, env), op, self._eval(right, env)):
                    return False
            except KeyError as k:
                raise ArithmeticError(tr("{0}: no value for {1}", c, k)) from None
        return True

    def acceptor(self):
        """``accept(values)`` for the sampling of hepmate.scan: the conditions, after the relations; a point where an
        expression cannot be evaluated is rejected. None when there are no conditions."""
        if not self.require:
            return None

        def accept(values):
            try:
                return self.full(values)[0]
            except ArithmeticError:
                return False
        return accept

    def full(self, values):
        """``apply`` and then ``accepts`` with the related values too: -> (accepted, model values, columns)."""
        model_values, cols = self.apply(values)
        return self.accepts({**values, **cols}), model_values, cols


# --------------------------------------------------------------------------- tuning
def solve(f, lo, hi, tol, max_evals=TUNE_MAX_EVALS, log_scale=False):
    """A root of ``f`` (a callable that may raise ``TuneFailed``) in [lo, hi], with |f| <= tol: the ends first,
    then, without a change of sign, 4 points inside (log-spaced when ``log_scale``), then the Illinois variant of
    regula falsi. -> (x, f(x), evaluations). ``TuneFailed`` when there is no change of sign or no convergence."""
    n = [0]

    def g(x):
        n[0] += 1
        if n[0] > max_evals:
            raise TuneFailed(tr("no convergence in {0} runs of SPheno", max_evals))
        return f(x)
    if log_scale and lo > 0:
        inner = [lo * (hi / lo) ** (k / 5) for k in range(1, 5)]
    else:
        inner = [lo + (hi - lo) * k / 5 for k in range(1, 5)]
    fa = g(lo)
    if abs(fa) <= tol:
        return lo, fa, n[0]
    fb = g(hi)
    if abs(fb) <= tol:
        return hi, fb, n[0]
    a, b = lo, hi
    if fa * fb > 0:                              # look for a change of sign inside
        pts = [(lo, fa)]
        for x in inner:
            fx = g(x)
            if abs(fx) <= tol:
                return x, fx, n[0]
            pts.append((x, fx))
        pts.append((hi, fb))
        pair = next(((p, q) for p, q in zip(pts, pts[1:]) if p[1] * q[1] < 0), None)
        if pair is None:
            span = min(v for _, v in pts), max(v for _, v in pts)
            raise TuneFailed(tr("no solution in [{0:g}, {1:g}]: the observable minus its value goes from {2:.4g} to "
                                "{3:.4g} there", lo, hi, span[0], span[1]))
        (a, fa), (b, fb) = pair
    while True:
        x = (a * fb - b * fa) / (fb - fa)
        fx = g(x)
        if abs(fx) <= tol:
            return x, fx, n[0]
        if fx * fb < 0:
            a, fa = b, fb
        else:
            fa = fa / 2                              # Illinois: halve the end that stays
        b, fb = x, fx


class TuneFailed(Exception):
    """No value of the tuned parameter gives the observable (a reason for the status of the point)."""


def is_finite(x):
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False
