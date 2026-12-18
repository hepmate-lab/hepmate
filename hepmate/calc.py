"""``hepmate calc``: numerical calculations for the user and the agents, evaluated by the code.

Physics results come from the programs of the chain. Around them there is often a calculation to do: an input to
prepare (a unit conversion, a coupling fixed by a relation, a loop integral, a Yukawa matrix from a
parametrisation) or outputs to combine (a ratio, a difference, a comparison with a limit). A language model must not
do it in its head, so this command does it and shows what it did.

The statements are parsed with :mod:`ast` and only a whitelist is evaluated, by this module (there is no ``eval``):
numbers, ``+ - * / // % ** @``, comparisons, ``and/or/not``, ``x if c else y``, lists and tuples with indexing and
slices, ``lambda`` (to give a function to ``integrate`` or ``findroot``), comprehensions over ``range`` or a list, and
the functions of ``FUNCTIONS`` below. No attribute access, no imports, no names starting with ``_``. Several
statements can be given, as separate arguments or separated by ``;`` or new lines; ``name = expression`` (or
``a, b = ...``) defines variables for the next ones.

Numerics (NumPy, SciPy, mpmath): ``integrate`` (adaptive quadrature in one or more variables, the bounds of an inner
variable may depend on the outer ones, complex integrands), ``findroot``, linear algebra (``eigh``, ``svd``,
``takagi``, ``inv``, ``sqrtm``...), special functions (``li2``, ``polylog``, ``gamma``, Bessel functions...) and the
one-loop scalar functions ``A0``, ``B0``, ``C0`` in the conventions of LoopTools (the finite part: Δ_UV = 0).

Numbers are read straight from result files (no retyping): ``json_value``, ``slha_value``, ``slha_width``,
``slha_br``.
"""
import _thread
import ast
import json
import math
import operator
import threading
import warnings
from pathlib import Path

import numpy as np

MAX_TEXT = 5000              # characters of one statement
MAX_INT_EXPONENT = 10000     # an integer power above this could take forever (2**10**9): refused
MAX_RESULT_DIGITS = 4300     # integers longer than this are refused (Python's own int-to-text limit)
MAX_RANGE = 10_000_000       # elements of a range or of a comprehension
MAX_ARRAY = 1_000_000        # elements of an array made by zeros()/identity()
DEFAULT_TIMEOUT = 300        # seconds for the whole command


class CalcError(Exception):
    """A statement that cannot be evaluated: a syntax error, a name or function that does not exist, a bad file,
    a numerical failure."""


# --------------------------------------------------------------------------- values
def _py(x):
    """NumPy and mpmath scalars as Python numbers (so that the output is exact JSON and repr)."""
    if isinstance(x, np.ndarray) and x.ndim == 0:
        x = x[()]
    if isinstance(x, np.bool_):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.floating):
        return float(x)
    if isinstance(x, np.complexfloating):
        return complex(x)
    if type(x).__module__.startswith("mpmath"):
        c = complex(x)
        return c.real if c.imag == 0 else c
    if isinstance(x, tuple):
        return tuple(_py(v) for v in x)
    return x


def _is_number(x):
    return isinstance(x, (int, float, complex, np.number, np.ndarray)) and not isinstance(x, bool)


def _array_or_scalar(f):
    """A NumPy function applied to a scalar, a list or an array; scalars come back as Python numbers."""
    def g(x, *rest):
        if isinstance(x, (list, tuple)):
            x = np.asarray(x)
        return _py(f(x, *rest))
    return g


def _too_big(name, n):
    raise CalcError(f"{name}({n}): the argument must be between 0 and 1000")


def _range(*args):
    r = range(*[int(a) for a in args])
    if len(r) > MAX_RANGE:
        raise CalcError(f"range with {len(r)} elements: at most {MAX_RANGE}")
    return r


def _limited(*shape):
    n = int(np.prod([int(s) for s in shape]))
    if n > MAX_ARRAY:
        raise CalcError(f"an array of {n} elements: at most {MAX_ARRAY}")
    return tuple(int(s) for s in shape)


def _mp(f):
    """An mpmath function of complex arguments, element by element for arrays."""
    import mpmath

    def conv(a):
        return mpmath.mpc(a) if isinstance(a, complex) else a

    def g(*args):
        if any(isinstance(a, (list, tuple, np.ndarray)) for a in args):
            return _py(np.vectorize(lambda *xs: complex(f(*[conv(x) for x in xs])))(*args))
        return _py(f(*[conv(a) for a in args]))
    return g


def _log(x, base=None):
    v = np.emath.log(np.asarray(x) if isinstance(x, (list, tuple)) else x)
    if base is not None:
        v = v / np.emath.log(base)
    return _py(v)


def _matrix(m):
    a = np.asarray(m)
    if a.ndim != 2 or a.shape[0] != a.shape[1]:
        raise CalcError(f"a square matrix is needed (shape {a.shape})")
    return a


def _linalg(f):
    def g(m, *rest):
        return _py(f(_matrix(m), *rest))
    return g


def _takagi(m):
    """takagi(M) = (masses, U) with U^T M U = diag(masses), masses >= 0 (HEPmate's own factorisation)."""
    from .params import takagi
    U, masses = takagi(_matrix(m))
    return masses, U


def _scipy_linalg(name):
    def g(m):
        import scipy.linalg
        return getattr(scipy.linalg, name)(_matrix(m))
    return g


def _special(name):
    def g(*args):
        import scipy.special
        return _py(getattr(scipy.special, name)(*args))
    return g


# --------------------------------------------------------------------------- integration and roots
def _real(v):
    v = _py(v)
    if isinstance(v, complex):
        raise CalcError("the function turned complex where a real value was expected")
    if not _is_number(v) or isinstance(v, np.ndarray):
        raise CalcError(f"the function must return a number, not {type(v).__name__}")
    return float(v)


def _quad(g, lo, hi, notes, points=None, epsabs=1e-13, epsrel=1e-10, limit=200):
    """One-dimensional adaptive quadrature of a real or complex function (real and imaginary parts apart)."""
    from scipy.integrate import IntegrationWarning, quad
    lo, hi = _py(lo), _py(hi)
    if isinstance(lo, complex) or isinstance(hi, complex) or math.isnan(lo) or math.isnan(hi):
        raise CalcError("integrate: the bounds must be real numbers")
    if lo == hi:
        return 0.0
    finite = math.isfinite(lo) and math.isfinite(hi)
    pts = sorted(float(p) for p in points if min(lo, hi) < float(p) < max(lo, hi)) if points and finite else None
    probe = g(0.5 * (lo + hi) if finite else (lo + 1.0 if math.isfinite(lo) else hi - 1.0 if math.isfinite(hi)
                                             else 0.0))
    cplx = isinstance(_py(probe), complex)
    kw = dict(epsabs=epsabs, epsrel=epsrel, limit=int(limit))
    if pts:
        kw["points"] = pts
    parts = ((lambda t: complex(_py(g(t))).real), (lambda t: complex(_py(g(t))).imag)) if cplx \
        else ((lambda t: _real(g(t))),)
    out = []
    for part in parts:
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always", IntegrationWarning)
            val, err = quad(part, lo, hi, **kw)
        for x in w:
            msg = str(x.message).strip().splitlines()[0]
            notes.add(f"integrate: {msg} (estimated error {err:.3g})")
        if math.isfinite(val) and err > max(epsabs, 1e-6 * abs(val)):
            notes.add(f"integrate: estimated error {err:.3g} on a value {val:.6g}")
        out.append(val)
    return complex(out[0], out[1]) if cplx else out[0]


def _findroot(f, a, b=None):
    """findroot(f, a, b): a root of f in [a, b] (bisection-safe, f(a) and f(b) of opposite signs);
    findroot(f, x0): a root near x0 (secant method)."""
    from scipy.optimize import brentq, newton
    if not callable(f):
        raise CalcError("findroot(f, a, b): f must be a function, e.g. lambda x: x**2 - 2")
    try:
        if b is None:
            x = newton(lambda t: _real(f(t)), float(a), maxiter=200)
        else:
            fa, fb = _real(f(float(a))), _real(f(float(b)))
            if fa * fb > 0:
                raise CalcError(f"findroot: f({a}) and f({b}) have the same sign; give a bracket with a sign change")
            x = brentq(lambda t: _real(f(t)), float(a), float(b), xtol=1e-14, rtol=4 * np.finfo(float).eps,
                       maxiter=500)
    except (RuntimeError, ValueError) as e:
        raise CalcError(f"findroot: {e}") from None
    return float(x)


# --------------------------------------------------------------------------- one-loop scalar functions
def _A0(m2, mu2):
    """A0(m²) = m² (1 - ln(m²/μ²)), finite part (Δ_UV = 0), as in LoopTools."""
    m2, mu2 = float(m2), float(mu2)
    if mu2 <= 0:
        raise CalcError("A0: mu2 must be positive")
    if m2 < 0:
        raise CalcError("A0: the squared mass must not be negative")
    return 0.0 if m2 == 0 else m2 * (1 - math.log(m2 / mu2))


def _B0(p2, m1s, m2s, mu2, notes):
    """B0(p², m1², m2²) = -∫₀¹ dx ln[(x m1² + (1-x) m2² - x(1-x) p² - iε)/μ²], finite part (Δ_UV = 0), as in
    LoopTools. The imaginary part (above threshold) is computed from the zeros of the argument."""
    p2, m1s, m2s, mu2 = float(p2), float(m1s), float(m2s), float(mu2)
    if mu2 <= 0:
        raise CalcError("B0: mu2 must be positive")
    if m1s < 0 or m2s < 0:
        raise CalcError("B0: the squared masses must not be negative")
    if p2 == 0 and m1s == 0 and m2s == 0:
        raise CalcError("B0(0, 0, 0) is scaleless (zero in dimensional regularisation: the IR and UV poles cancel)")
    a, b, c = p2, m1s - m2s - p2, m2s                     # Δ(x) = a x² + b x + c
    roots = []
    if a != 0:
        disc = b * b - 4 * a * c
        if disc >= 0:
            s = math.sqrt(disc)
            roots = sorted({r for r in ((-b - s) / (2 * a), (-b + s) / (2 * a)) if 0 < r < 1})
    elif b != 0 and 0 < -c / b < 1:
        roots = [-c / b]

    def delta(x):
        return a * x * x + b * x + c

    def integrand(x):
        d = delta(x)
        return math.log(abs(d) / mu2) if d != 0 else 0.0
    re = -_quad(integrand, 0.0, 1.0, notes, points=roots)
    edges = [0.0] + roots + [1.0]
    neg = sum(hi - lo for lo, hi in zip(edges, edges[1:]) if delta(0.5 * (lo + hi)) < 0)
    return complex(re, math.pi * neg) if neg > 0 else re


def _C0(p1s, p2s, p3s, m1s, m2s, m3s, notes):
    """C0(p1², p2², (p1+p2)², m1², m2², m3²) = -∫ over the simplex of 1/Δ, as in LoopTools (propagators q²-m1²,
    (q+p1)²-m2², (q+p1+p2)²-m3²). Only where Δ > 0 on the whole simplex (below every threshold): there C0 is real
    and the integrand regular."""
    p1s, p2s, p3s, m1s, m2s, m3s = (float(v) for v in (p1s, p2s, p3s, m1s, m2s, m3s))

    def delta(x, y):                     # Feynman parameters a1 = x, a2 = y, a3 = 1 - x - y
        z = 1 - x - y
        return x * m1s + y * m2s + z * m3s - x * y * p1s - y * z * p2s - x * z * p3s
    if _min_on_simplex(delta) <= 0:
        raise CalcError("C0: the Feynman-parameter denominator vanishes inside the integration region (at or above "
                        "a threshold, or an IR-divergent massless case): not supported here; use a dedicated loop "
                        "library, or integrate() with your own iε")
    return -_quad(lambda x: _quad(lambda y: 1.0 / delta(x, y), 0.0, 1.0 - x, notes), 0.0, 1.0, notes)


def _min_on_simplex(f):
    """Minimum of a quadratic f(x, y) on the triangle x, y >= 0, x + y <= 1 (exact: vertices, edges, interior)."""
    xs = (0.0, 0.5, 1.0)
    pts = [(x, y) for x in xs for y in xs if x + y <= 1.0]
    M = np.array([[1, x, y, x * x, y * y, x * y] for x, y in pts])
    c, a, b, A, B, C = np.linalg.lstsq(M, np.array([f(x, y) for x, y in pts]), rcond=None)[0]
    cands = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]
    for x0, y0, dx, dy in ((0, 0, 1, 0), (0, 0, 0, 1), (1, 0, -1, 1)):          # the three edges, t in [0, 1]
        q2 = A * dx * dx + B * dy * dy + C * dx * dy
        q1 = a * dx + b * dy + 2 * A * x0 * dx + 2 * B * y0 * dy + C * (x0 * dy + y0 * dx)
        if q2 > 0 and 0 < -q1 / (2 * q2) < 1:
            t = -q1 / (2 * q2)
            cands.append((x0 + t * dx, y0 + t * dy))
    if abs(4 * A * B - C * C) > 1e-300:
        x, y = np.linalg.solve([[2 * A, C], [C, 2 * B]], [-a, -b])
        if x >= 0 and y >= 0 and x + y <= 1:
            cands.append((x, y))
    return min(f(x, y) for x, y in cands)


# --------------------------------------------------------------------------- the function table
def _np_fn(name):
    return _array_or_scalar(getattr(np, name))


def _bad_array(x):
    a = np.asarray(x)
    if a.dtype == object:
        raise CalcError("array(): only numbers, in a regular (rectangular) layout")
    return a


FUNCTIONS = {
    # elementary (complex where the real value does not exist: sqrt(-4) = 2j)
    "sqrt": _array_or_scalar(np.emath.sqrt), "exp": _np_fn("exp"), "log": _log, "ln": _log,
    "log10": _array_or_scalar(np.emath.log10), "log2": _array_or_scalar(np.emath.log2),
    "sin": _np_fn("sin"), "cos": _np_fn("cos"), "tan": _np_fn("tan"),
    "asin": _array_or_scalar(np.emath.arcsin), "acos": _array_or_scalar(np.emath.arccos), "atan": _np_fn("arctan"),
    "atan2": lambda y, x: _py(np.arctan2(y, x)), "sinh": _np_fn("sinh"), "cosh": _np_fn("cosh"),
    "tanh": _np_fn("tanh"), "asinh": _np_fn("arcsinh"),
    "acosh": _array_or_scalar(lambda x: np.emath.log(x + np.emath.sqrt(x * x - 1))),
    "atanh": _array_or_scalar(np.emath.arctanh),
    "hypot": lambda x, y: _py(np.hypot(x, y)), "degrees": _np_fn("degrees"), "radians": _np_fn("radians"),
    "floor": lambda x: math.floor(x), "ceil": lambda x: math.ceil(x), "sign": _np_fn("sign"),
    "factorial": lambda n: math.factorial(n) if 0 <= n <= 1000 else _too_big("factorial", n),
    "binomial": lambda n, k: math.comb(int(n), int(k)) if 0 <= n <= 1000 else _too_big("binomial", n),
    "abs": _array_or_scalar(np.abs),
    "min": lambda *a: _py(min(*a)) if len(a) > 1 else _py(np.min(a[0])),
    "max": lambda *a: _py(max(*a)) if len(a) > 1 else _py(np.max(a[0])),
    "sum": lambda x: _py(np.sum(x, axis=0) if isinstance(x, np.ndarray) else sum(x)),
    "prod": lambda x: _py(np.prod(np.asarray(x), axis=0)),
    "round": lambda x, n=0: _py(np.round(x, int(n))), "len": len, "range": _range,
    "re": _array_or_scalar(np.real), "im": _array_or_scalar(np.imag), "conj": _array_or_scalar(np.conj),
    "arg": _array_or_scalar(np.angle),
    "isclose": lambda a, b, rtol=1e-9, atol=0.0: bool(np.allclose(a, b, rtol=rtol, atol=atol)),
    # special functions (li2, polylog and zeta: mpmath, added in Calculator)
    "gamma": _special("gamma"), "loggamma": _special("loggamma"), "beta": _special("beta"),
    "erf": _special("erf"), "erfc": _special("erfc"), "besselj": _special("jv"), "bessely": _special("yv"),
    "besseli": _special("iv"), "besselk": _special("kv"),
    # arrays and linear algebra
    "array": _bad_array,
    "zeros": lambda n, m=None: np.zeros(_limited(n, m) if m is not None else _limited(n)),
    "identity": lambda n: np.identity(_limited(n, n)[0]),
    "diag": lambda x: np.diag(np.asarray(x)), "transpose": lambda m: np.transpose(np.asarray(m)),
    "dagger": lambda m: np.conj(np.transpose(np.asarray(m))), "trace": lambda m: _py(np.trace(np.asarray(m))),
    "dot": lambda a, b: _py(np.dot(a, b)), "outer": lambda a, b: np.outer(a, b), "kron": lambda a, b: np.kron(a, b),
    "norm": lambda x: _py(np.linalg.norm(np.asarray(x))),
    "det": _linalg(np.linalg.det), "inv": _linalg(np.linalg.inv), "eigvals": _linalg(np.linalg.eigvals),
    "eigvalsh": _linalg(np.linalg.eigvalsh), "eig": lambda m: _py(tuple(np.linalg.eig(_matrix(m)))),
    "eigh": lambda m: _py(tuple(np.linalg.eigh(_matrix(m)))), "svd": lambda m: _py(tuple(np.linalg.svd(_matrix(m)))),
    "takagi": _takagi, "sqrtm": _scipy_linalg("sqrtm"), "expm": _scipy_linalg("expm"), "logm": _scipy_linalg("logm"),
    # one-loop: A0, B0 and C0 need the calculator's notes and are added in Calculator
}
CONSTANTS = {"pi": math.pi, "e": math.e, "inf": math.inf}
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.MatMult: operator.matmul}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}
_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
        ast.GtE: operator.ge}


class _Lambda:
    """A ``lambda`` of a statement: its body is evaluated by the calculator, with its arguments as local names."""

    def __init__(self, calc, params, body, scope, text):
        self.calc, self.params, self.body, self.scope, self.text = calc, params, body, scope, text

    def __call__(self, *args):
        if len(args) != len(self.params):
            raise CalcError(f"{self.text}: takes {len(self.params)} argument(s), {len(args)} given")
        return self.calc.eval(self.body, {**self.scope, **dict(zip(self.params, (_py(a) for a in args)))})

    def __repr__(self):
        return f"<function {self.text}>"


class _Notes:
    """Warnings of a statement (estimated errors of integrals and the like), shown with its result."""

    def __init__(self):
        self.items = []

    def add(self, text):
        if text not in self.items and len(self.items) < 20:
            self.items.append(text)


class Calculator:
    """Evaluates statements one after the other; ``variables`` keeps the names defined so far."""

    def __init__(self, workspace_root=None, cwd=None, timeout=None):
        import mpmath
        self.root = Path(workspace_root).resolve() if workspace_root else None
        self.cwd = Path(cwd or ".").resolve()
        self.timeout = timeout
        self.variables = {}
        self.files = []                                  # files read, relative to the work folder when inside
        self.notes = _Notes()
        self.functions = dict(
            FUNCTIONS, json_value=self._json_value, slha_value=self._slha_value, slha_width=self._slha_width,
            slha_br=self._slha_br,
            li2=_mp(lambda z: mpmath.polylog(2, z)), polylog=_mp(lambda n, z: mpmath.polylog(n, z)),
            zeta=_mp(mpmath.zeta), integrate=self._integrate, findroot=_findroot, A0=_A0,
            B0=lambda p2, m1s, m2s, mu2: _B0(p2, m1s, m2s, mu2, self.notes),
            C0=lambda p1s, p2s, p3s, m1s, m2s, m3s: _C0(p1s, p2s, p3s, m1s, m2s, m3s, self.notes))

    # ------------------------------------------------------------------ statements
    def run(self, texts):
        """Every statement of ``texts`` (a list of strings); a list of {input, name, value[, notes]}."""
        timer = None
        if self.timeout and threading.current_thread() is threading.main_thread():
            timer = threading.Timer(self.timeout, _thread.interrupt_main)
            timer.daemon = True
            timer.start()
        try:
            out = []
            for text in texts:
                for stmt in split_statements(text):
                    self.notes = _Notes()
                    name, value = self.statement(stmt)
                    row = {"input": stmt, "name": name, "value": value}
                    if self.notes.items:
                        row["notes"] = list(self.notes.items)
                    out.append(row)
        except KeyboardInterrupt:
            raise CalcError(f"stopped after {self.timeout} s (--timeout)" if timer else "interrupted") from None
        except RecursionError:
            raise CalcError("expression nested too deeply") from None
        except MemoryError:
            raise CalcError("out of memory") from None
        finally:
            if timer:
                timer.cancel()
        if not out:
            raise CalcError("nothing to calculate: give an expression, e.g. hepmate calc \"2*pi/3\"")
        return out

    def statement(self, text):
        if len(text) > MAX_TEXT:
            raise CalcError(f"statement longer than {MAX_TEXT} characters")
        try:
            tree = ast.parse(text.strip(), mode="exec")
        except SyntaxError as e:
            raise CalcError(f"syntax error in '{text}': {e.msg}") from None
        if len(tree.body) != 1:
            raise CalcError(f"one statement at a time: '{text}'")
        node = tree.body[0]
        if isinstance(node, ast.Assign):
            if len(node.targets) != 1:
                raise CalcError(f"'{text}': only 'name = expression' or 'a, b = expression' is allowed")
            names = self._targets(node.targets[0], text)
            for n in names:
                if n in self.functions:
                    raise CalcError(f"'{n}' is a function and cannot be a variable")
            value = self.eval(node.value, {})
            if isinstance(node.targets[0], ast.Name):
                self.variables[names[0]] = value
                return names[0], value
            parts = list(value) if isinstance(value, (list, tuple, np.ndarray)) else None
            if parts is None:
                raise CalcError(f"'{text}': the value cannot be unpacked")
            if len(parts) != len(names):
                raise CalcError(f"'{text}': {len(names)} names for {len(parts)} values")
            for n, v in zip(names, parts):
                self.variables[n] = _py(v)
            return ", ".join(names), value
        if isinstance(node, ast.Expr):
            return None, self.eval(node.value, {})
        raise CalcError(f"'{text}' is not an expression or an assignment 'name = expression'")

    def _targets(self, node, text):
        if isinstance(node, ast.Name):
            return [self._name(node.id)]
        if isinstance(node, (ast.Tuple, ast.List)) and node.elts and all(isinstance(e, ast.Name) for e in node.elts):
            return [self._name(e.id) for e in node.elts]
        raise CalcError(f"'{text}': only 'name = expression' or 'a, b = expression' is allowed")

    @staticmethod
    def _name(n):
        if n.startswith("_"):
            raise CalcError(f"names starting with '_' are not allowed ({n})")
        return n

    # ------------------------------------------------------------------ expressions
    def eval(self, node, scope):
        ev = self.eval
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (bool, int, float, complex, str)):
                raise CalcError(f"unsupported constant {node.value!r}")
            return node.value
        if isinstance(node, ast.Name):
            n = self._name(node.id)
            for table in (scope, self.variables, CONSTANTS, self.functions):
                if n in table:
                    return table[n]
            raise CalcError(f"unknown name '{n}' (define it first: {n} = ...)")
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            a, b = ev(node.left, scope), ev(node.right, scope)
            _numbers(a, b)
            if isinstance(node.op, ast.Pow) and isinstance(a, int) and isinstance(b, int) and abs(a) > 1 \
                    and (abs(b) > MAX_INT_EXPONENT or a.bit_length() * b > MAX_RESULT_DIGITS * 3.33):
                raise CalcError(f"integer power too large: write the base as a float ({a}.0)")
            try:
                with np.errstate(divide="raise", over="raise", invalid="ignore"):
                    r = _BIN[type(node.op)](a, b)
            except ZeroDivisionError:
                raise CalcError("division by zero") from None
            except FloatingPointError as e:
                raise CalcError("division by zero" if "divide" in str(e)
                                else "overflow: the result is too large for a floating-point number") from None
            except OverflowError:
                raise CalcError("overflow: the result is too large for a floating-point number") from None
            except ValueError as e:
                raise CalcError(f"'{ast.unparse(node)}': {e}") from None
            if isinstance(r, int) and r.bit_length() > MAX_RESULT_DIGITS * 3.33:
                raise CalcError("the integer result is too large; use floats")
            return _py(r)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            v = ev(node.operand, scope)
            if not isinstance(node.op, ast.Not):
                _numbers(v)
            return _py(_UNARY[type(node.op)](v))
        if isinstance(node, ast.Compare):
            left = ev(node.left, scope)
            for op, comp in zip(node.ops, node.comparators):
                if type(op) not in _CMP:
                    _not_allowed(node)
                right = ev(comp, scope)
                r = _CMP[type(op)](left, right)
                if isinstance(r, np.ndarray):
                    return r if len(node.ops) == 1 else _not_allowed(node)
                if not r:
                    return False
                left = right
            return True
        if isinstance(node, ast.BoolOp):
            v = None
            for x in node.values:
                v = ev(x, scope)
                if isinstance(node.op, ast.And) and not v or isinstance(node.op, ast.Or) and v:
                    return v
            return v
        if isinstance(node, ast.IfExp):
            return ev(node.body, scope) if ev(node.test, scope) else ev(node.orelse, scope)
        if isinstance(node, ast.List):
            return [ev(x, scope) for x in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(ev(x, scope) for x in node.elts)
        if isinstance(node, ast.Subscript):
            base = ev(node.value, scope)
            if not isinstance(base, (list, tuple, np.ndarray, range)):
                raise CalcError(f"'{ast.unparse(node.value)}' cannot be indexed")
            idx = self._index(node.slice, scope)
            if isinstance(idx, tuple) and not isinstance(base, np.ndarray):
                base = np.asarray(base)
            try:
                return _py(base[idx])
            except (IndexError, TypeError) as e:
                raise CalcError(f"'{ast.unparse(node)}': {e}") from None
        if isinstance(node, ast.Lambda):
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.kw_defaults or a.posonlyargs:
                raise CalcError("lambda: only plain arguments (lambda x, y: ...)")
            return _Lambda(self, [self._name(x.arg) for x in a.args], node.body, dict(scope), ast.unparse(node))
        if isinstance(node, (ast.GeneratorExp, ast.ListComp)):
            return list(self._comprehension(node, scope))
        if isinstance(node, ast.Call):
            f = ev(node.func, scope)
            if not callable(f):
                raise CalcError(f"'{ast.unparse(node.func)}' is not a function")
            args = []
            for x in node.args:
                if isinstance(x, ast.Starred):
                    raise CalcError("'*' arguments are not allowed")
                args.append(ev(x, scope))
            kwargs = {}
            for k in node.keywords:
                if k.arg is None:
                    raise CalcError("'**' arguments are not allowed")
                kwargs[self._name(k.arg)] = ev(k.value, scope)
            fname = ast.unparse(node.func)
            try:
                with np.errstate(all="ignore"):
                    return _py(f(*args, **kwargs))
            except (CalcError, KeyboardInterrupt, RecursionError, MemoryError):
                raise
            except np.linalg.LinAlgError as e:
                raise CalcError(f"{fname}(): {e}") from None
            except (TypeError, ValueError, ArithmeticError, IndexError) as e:
                raise CalcError(f"{fname}(): {e}") from None
        return _not_allowed(node)

    def _index(self, node, scope):
        if isinstance(node, ast.Slice):
            def part(x):
                return None if x is None else self._int(self.eval(x, scope))
            return slice(part(node.lower), part(node.upper), part(node.step))
        if isinstance(node, ast.Tuple):
            return tuple(self._index(x, scope) for x in node.elts)
        return self._int(self.eval(node, scope))

    @staticmethod
    def _int(v):
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
            raise CalcError("indices must be integers (counted from 0)")
        return int(v)

    def _comprehension(self, node, scope):
        count = [0]

        def walk(gens, sc):
            if not gens:
                count[0] += 1
                if count[0] > MAX_RANGE:
                    raise CalcError(f"comprehension with more than {MAX_RANGE} elements")
                yield self.eval(node.elt, sc)
                return
            g = gens[0]
            if g.is_async:
                _not_allowed(node)
            names = self._targets(g.target, ast.unparse(node))
            it = self.eval(g.iter, sc)
            if not isinstance(it, (list, tuple, range, np.ndarray)):
                raise CalcError("a comprehension runs over range(...), a list or an array")
            for v in it:
                if isinstance(g.target, ast.Name):
                    new = {**sc, names[0]: _py(v)}
                else:
                    vs = list(v)
                    if len(vs) != len(names):
                        raise CalcError(f"{len(names)} names for {len(vs)} values")
                    new = {**sc, **dict(zip(names, map(_py, vs)))}
                if all(self.eval(c, new) for c in g.ifs):
                    yield from walk(gens[1:], new)
        return walk(node.generators, dict(scope))

    # ------------------------------------------------------------------ integration
    def _integrate(self, f, *ranges, points=None, epsrel=1e-10, epsabs=1e-13, limit=200):
        """integrate(f, [a, b]) or integrate(f, [a, b], [c, d], ...): f(x, y, ...) for x in [a, b], y in [c, d]...;
        a bound of an inner variable may be a function of the outer ones (e.g. [0, lambda x: 1 - x])."""
        if not callable(f):
            raise CalcError("integrate(f, [a, b], ...): f must be a function, e.g. lambda x: x**2")
        if not ranges:
            raise CalcError("integrate(f, [a, b], ...): give the interval of every variable")
        for r in ranges:
            if not isinstance(r, (list, tuple)) or len(r) != 2:
                raise CalcError("integrate: every interval is a list [a, b]")
        if points is not None and not isinstance(points, (list, tuple)):
            raise CalcError("integrate: points=[...] is a list of difficult points of the outer variable")
        notes = self.notes

        def bound(b, outer):
            v = _py(b(*outer) if callable(b) else b)
            return v if isinstance(v, float) and math.isinf(v) else _real(v)

        def level(i, outer):
            lo, hi = bound(ranges[i][0], outer), bound(ranges[i][1], outer)
            pts = points if i == 0 else None
            if i == len(ranges) - 1:
                return _quad(lambda t: f(*outer, t), lo, hi, notes, pts, epsabs, epsrel, limit)
            return _quad(lambda t: level(i + 1, outer + [t]), lo, hi, notes, pts, epsabs, epsrel, limit)
        return level(0, [])

    # ------------------------------------------------------------------ result files
    def _file(self, path):
        if not isinstance(path, str):
            raise CalcError("the file must be given as a string, e.g. \"results/M/spheno/summary.json\"")
        p = Path(path).expanduser()
        if not p.is_absolute():
            here = self.cwd / p
            p = here if here.exists() or self.root is None else self.root / p
        p = p.resolve()
        rel = str(p)
        if self.root is not None:
            try:
                rel = p.relative_to(self.root).as_posix()
            except ValueError:
                raise CalcError(f"{path} is outside the work folder {self.root}; put the file in exchange/") \
                    from None
        if not p.is_file():
            raise CalcError(f"{path} does not exist")
        if rel not in self.files:
            self.files.append(rel)
        return p

    def _json_value(self, path, key=""):
        p = self._file(path)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise CalcError(f"{path}: not a JSON file ({e})") from None
        cur = data
        for part in [x for x in str(key).split(".") if x != ""]:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.lstrip("-").isdigit() and -len(cur) <= int(part) < len(cur):
                cur = cur[int(part)]
            else:
                keys = list(cur)[:30] if isinstance(cur, dict) else f"a list of {len(cur)}" \
                    if isinstance(cur, list) else type(cur).__name__
                raise CalcError(f"{path}: no entry '{part}' in '{key}' (there: {keys})")
        if isinstance(cur, bool) or not isinstance(cur, (int, float)):
            raise CalcError(f"{path}: '{key}' is not a number ({json.dumps(cur)[:200]})")
        return cur

    def _slha(self, path):
        from . import slha
        p = self._file(path)
        try:
            return slha.read(p)
        except OSError as e:
            raise CalcError(f"{path}: {e}") from None

    def _slha_value(self, path, block, *index):
        if not isinstance(block, str):
            raise CalcError("slha_value(FILE, \"BLOCK\", i, ...): the block is a string")
        v = self._slha(path).get(block, *[int(i) for i in index])
        if v is None or isinstance(v, str):
            raise CalcError(f"{path}: no number at {block.upper()} {' '.join(str(int(i)) for i in index)}")
        return v

    def _slha_width(self, path, pdg):
        d = self._slha(path).decays.get(int(pdg))
        if d is None:
            raise CalcError(f"{path}: no DECAY block for {int(pdg)}")
        return d["width"]

    def _slha_br(self, path, pdg, *daughters):
        """The branching ratio of DECAY ``pdg`` into ``daughters`` (PDG codes, signs as in the file, any order;
        the sum when the channel appears more than once). A channel that is not listed is an error that names the
        listed ones, so that a wrong sign or code is not read as zero."""
        d = self._slha(path).decays.get(int(pdg))
        if d is None:
            raise CalcError(f"{path}: no DECAY block for {int(pdg)}")
        if not daughters:
            raise CalcError("slha_br(FILE, pdg, d1, d2, ...): give the PDG codes of the daughters")
        want = sorted(int(x) for x in daughters)
        hits = [br for br, ids in d["channels"] if sorted(int(i) for i in ids) == want]
        if not hits:
            there = ", ".join("(" + " ".join(str(int(i)) for i in ids) + ")" for _, ids in d["channels"][:20])
            raise CalcError(f"{path}: no channel {int(pdg)} -> {' '.join(map(str, want))} (there: {there})")
        return sum(hits)


def _not_allowed(node):
    raise CalcError(f"'{ast.unparse(node)}' is not allowed (attributes, imports, assignments inside expressions and "
                    "other Python constructs are not evaluated)")


def _numbers(*values):
    for v in values:
        if not _is_number(v):
            what = "a function" if callable(v) else type(v).__name__
            raise CalcError(f"arithmetic only works on numbers and arrays ({what} given; write array([...]) for a "
                            "list)")


def split_statements(text):
    """Statements of one argument: separated by ';' or new lines (empty ones dropped)."""
    out = []
    for line in str(text).replace("\r", "").split("\n"):
        out += [s.strip() for s in line.split(";") if s.strip()]
    return out


def as_json(value):
    """A value for JSON: real numbers as they are (full precision), complex numbers as {re, im}, arrays as nested
    lists, functions as their text."""
    value = _py(value)
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, complex):
        return {"re": as_json(value.real), "im": as_json(value.imag)}
    if isinstance(value, (list, tuple, range)):
        return [as_json(x) for x in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if callable(value):
        return repr(value)
    return value


def as_text(value):
    value = _py(value)
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, complex):
        return f"{value.real!r} {'-' if value.imag < 0 else '+'} {abs(value.imag)!r}j"
    if isinstance(value, (list, tuple, range)):
        o, c = ("(", ")") if isinstance(value, tuple) else ("[", "]")
        return o + ", ".join(as_text(x) for x in value) + c
    return repr(value)
