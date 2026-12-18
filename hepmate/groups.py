"""SU(N) representation algebra using Gelfand-Tsetlin patterns.

Conventions
-----------
* An SU(N) irrep is represented by a partition ``lam`` (tuple of N non-increasing
  integers, the last one equal to 0), i.e. as a GL(N) irrep.
* A "character" is a dict {GL(N) weight (tuple of integers): multiplicity}.
  Conjugation flips the sign of all weights.
* For a product of factors SU(N1)xSU(N2)x... the weights are concatenated into a
  single tuple ("joint character"), so that symmetric powers (needed for repeated
  identical fields) are computed correctly on the product group.
"""
from fractions import Fraction
from functools import lru_cache
from itertools import permutations, product
import json
from .i18n import t as tr


# --------------------------------------------------------------------------
# Irreps and labels
# --------------------------------------------------------------------------
def _sign(p):
    inv = sum(1 for i in range(len(p)) for j in range(i + 1, len(p)) if p[i] > p[j])
    return -1 if inv % 2 else 1


def dynkin_to_partition(a):
    """Dynkin labels [a1..a_{N-1}] -> partition of length N."""
    return tuple(sum(a[i:]) for i in range(len(a))) + (0,)


@lru_cache(maxsize=None)
def irrep_weights(lam):
    """Weights (with multiplicity) of the GL(N) irrep with partition ``lam``.

    Sums over Gelfand-Tsetlin patterns. Returns a read-only dict.
    """
    n = len(lam)
    if n == 1:
        return {(lam[0],): 1}
    out = {}
    ranges = [range(lam[i + 1], lam[i] + 1) for i in range(n - 1)]
    for mu in product(*ranges):
        last = sum(lam) - sum(mu)
        for w, m in irrep_weights(tuple(mu)).items():
            key = w + (last,)
            out[key] = out.get(key, 0) + m
    return out


_SU3 = {"1": [0, 0], "3": [1, 0], "3b": [0, 1], "6": [2, 0], "6b": [0, 2],
        "8": [1, 1], "10": [3, 0], "10b": [0, 3], "15": [2, 1], "15b": [1, 2],
        "27": [2, 2]}


def parse_rep(label, n):
    """User label -> partition of SU(n).

    SU(2): dimension ("1","2","3",...). SU(3): "1","3","3b","6","6b","8",...
    SU(N>3): "1", "N", "Nb", "adj". A Dynkin list "[a1,a2,...]" is always accepted.
    """
    s = str(label).strip()
    if s.startswith("["):
        a = json.loads(s)
    elif n == 2:
        a = [int(s) - 1]
    elif s == "1":
        a = [0] * (n - 1)
    elif n == 3:
        a = _SU3[s]
    elif s == str(n):
        a = [1] + [0] * (n - 2)
    elif s == str(n) + "b":
        a = [0] * (n - 2) + [1]
    elif s == "adj":
        a = [1] + [0] * (n - 3) + [1]
    else:
        raise ValueError(tr("Representation '{0}' not recognised for SU({1})", label, n))
    if len(a) != n - 1:
        raise ValueError(tr("Dynkin {0} does not belong to SU({1})", a, n))
    return dynkin_to_partition(a)


# --------------------------------------------------------------------------
# Character algebra
# --------------------------------------------------------------------------
def dim_of(ch):
    return sum(ch.values())


def conj_weights(ch):
    return {tuple(-x for x in w): m for w, m in ch.items()}


def mul(a, b):
    out = {}
    for w1, m1 in a.items():
        for w2, m2 in b.items():
            k = tuple(x + y for x, y in zip(w1, w2))
            out[k] = out.get(k, 0) + m1 * m2
    return out


def tensor_power(ch, k):
    out = ch
    for _ in range(k - 1):
        out = mul(out, ch)
    return out


def adams(ch, k):
    return {tuple(k * x for x in w): m for w, m in ch.items()}


def sym_power(ch, k):
    """Character of Sym^k, via h_k = (1/k) sum_i p_i h_{k-i}."""
    zero = tuple(0 for _ in next(iter(ch)))
    h = [{zero: Fraction(1)}]
    p = [None] + [adams(ch, i) for i in range(1, k + 1)]
    for j in range(1, k + 1):
        acc = {}
        for i in range(1, j + 1):
            for w, m in mul(p[i], h[j - i]).items():
                acc[w] = acc.get(w, 0) + m
        h.append({w: Fraction(m) / j for w, m in acc.items()})
    res = {}
    for w, m in h[k].items():
        if m != 0:
            assert m.denominator == 1
            res[w] = int(m)
    return res


def joint_char(parts):
    """Character of the product group from one character per factor."""
    out = {(): 1}
    for d in parts:
        new = {}
        for w1, m1 in out.items():
            for w2, m2 in d.items():
                new[w1 + w2] = new.get(w1 + w2, 0) + m1 * m2
        out = new
    return out


def singlet_mult(ch, ns):
    """Number of singlets in a joint character of SU(n1)x SU(n2)x...

    Formula: c_mu = sum_w sgn(w) m(mu + rho - w rho), with mu = (k,...,k).
    """
    if not ch:
        return 0
    w0 = next(iter(ch))
    offs, o = [], 0
    for n in ns:
        offs.append((o, n))
        o += n
    ks = []
    for o, n in offs:
        t = sum(w0[o:o + n])
        if t % n:           # non-zero N-ality: no singlet
            return 0
        ks.append(t // n)
    perms = [list(permutations(range(n))) for _, n in offs]
    total = 0
    for combo in product(*perms):
        sgn, nu = 1, []
        for (o, n), p, k in zip(offs, combo, ks):
            sgn *= _sign(p)
            rho = list(range(n - 1, -1, -1))
            nu += [k + rho[i] - rho[p[i]] for i in range(n)]
        total += sgn * ch.get(tuple(nu), 0)
    return total


# --------------------------------------------------------------------------
# Indices for anomalies (per SU(N) factor)
# --------------------------------------------------------------------------
def dynkin_index(ch, n):
    """T(R), normalised so that T(fundamental) = 1/2."""
    h = [1, -1] + [0] * (n - 2)
    s = sum(m * sum(wi * hi for wi, hi in zip(w, h)) ** 2 for w, m in ch.items())
    return Fraction(s, 4)


def cubic_index(ch, n):
    """A(R), normalised so that A(fundamental) = 1 (n >= 3; zero for SU(2))."""
    if n < 3:
        return Fraction(0)
    h = list(range(1, n)) + [-(n * (n - 1) // 2)]
    fund = sum(x ** 3 for x in h)
    s = sum(m * sum(wi * hi for wi, hi in zip(w, h)) ** 3 for w, m in ch.items())
    return Fraction(s, fund)
