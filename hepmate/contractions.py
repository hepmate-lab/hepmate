"""Explicit SU(2)_L contractions for terms with large multiplets.

SARAH contracts the SU(2) indices of a term automatically, which is enough for doublets and
triplets but not when a product has several independent invariants or involves multiplets
of dimension >= 4. Those are written as symmetric tensors with doublet indices
(``sarah_gen_util.nplet_info``) and the contraction is given explicitly with epsTensor and
Delta on SARAH's index names (lef1, lef1b, ... for the first field of the term, lef2, ...).

YAML notation (key ``contraction`` of a Lagrangian term): index links between the fields of
the term, numbered as written in ``fields``::

    contraction: "12^6 34^6"          # six links 1-2 and six links 3-4
    contraction: "12^5 32 34^5 14"    # 'ab' alone is one link

Index types follow SARAH (mathParticleProp.m, ContractIndicesSUN): a doublet index and the
indices of the symmetric tensors are covariant; a triplet is the adjoint matrix M^i_j with a
covariant and a contravariant index (in this order: lef1, lef1b); conjugation swaps them.
A link between two indices of the same type is epsTensor[index of a, index of b] (the order
fixes the sign), between different types a Kronecker Delta. The links of a field take its
indices in order. Every field must use all its indices: doublets one, triplets two, a d-plet
written as a tensor d-1, singlets none.

Before anything is written, the invariants are checked numerically: each contraction is
evaluated on random field values and on their SU(2) transforms (gauge invariance), must not
vanish, and the contractions of terms with the same fields must be linearly independent.
"""
import re
from itertools import product as _product

import numpy as np

from .sarah_gen_util import nplet_info, su2_dim, TENSOR_SUFFIX
from .i18n import t as tr

EPS = np.array([[0.0, 1.0], [-1.0, 0.0]])
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


# ----------------------------------------------------------------------------
# Notation
# ----------------------------------------------------------------------------
def parse(spec):
    """'12^6 34^6' -> [(1, 2, 6), (3, 4, 6)]."""
    out = []
    for tok in str(spec).replace(",", " ").split():
        m = re.fullmatch(r"(\d)(\d)(?:\^(\d+))?", tok)
        if not m:
            raise ValueError(tr("contraction '{0}': cannot understand '{1}' (format: 12^6 34^6)", spec, tok))
        a, b, n = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
        if a == b:
            raise ValueError(tr("contraction '{0}': a field is not contracted with itself ({1})", spec, tok))
        out.append((a, b, n))
    return out


def fmt(links):
    return " ".join(f"{a}{b}" + (f"^{n}" if n > 1 else "") for a, b, n in links)


def types(model, f):
    """Index types ('u' covariant, 'd' contravariant) of f in SARAH's form; None if f has no
    usable form (e.g. a triplet whose matrix was written by hand)."""
    d = su2_dim(model, f)
    if d == 1:
        return []
    if d == 2:
        return ["u"]
    info = nplet_info(model, f)
    return list(info["types"]) if info else None


def rank(model, f):
    """Number of SU(2)_L indices of f (None: no usable form)."""
    t = types(model, f)
    return None if t is None else len(t)


def _ftypes(model, field):
    """Index types of a field of a term, conjugation included."""
    n, cj = field
    t = types(model, model.fields[n])
    return [("d" if x == "u" else "u") if cj else x for x in t]


def _ranks(model, fields):
    return [rank(model, model.fields[n]) for n, _ in fields]


def validate(model, fields, links):
    rk = _ranks(model, fields)
    if any(r is None for r in rk):
        bad = [n for (n, _), r in zip(fields, rk) if r is None]
        raise ValueError(tr("explicit contraction not available for {0} (only doublets and multiplets written as tensors, d >= 4)", ', '.join(bad)))
    used = [0] * len(fields)
    for a, b, n in links:
        if not (1 <= a <= len(fields) and 1 <= b <= len(fields)):
            raise ValueError(tr("contraction {0}: the term has {1} fields", fmt(links), len(fields)))
        used[a - 1] += n
        used[b - 1] += n
    if used != rk:
        detail = ", ".join(f"{n}: {u}/{r}" for (n, _), u, r in zip(fields, used, rk))
        raise ValueError(tr("contraction {0}: indices used/available per field: {1}", fmt(links), detail))


# ----------------------------------------------------------------------------
# SARAH expression
# ----------------------------------------------------------------------------
def sarah_expr(model, fields, links, order):
    """epsTensor/Delta product for SARAH. ``order[i]`` is the position (0-based) that YAML
    field i takes in the term as written for SARAH."""
    nxt = [0] * len(fields)
    ty = [_ftypes(model, f) for f in fields]
    parts = []
    for a, b, n in links:
        for _ in range(n):
            ia = f"lef{order[a - 1] + 1}{TENSOR_SUFFIX[nxt[a - 1]]}"
            ib = f"lef{order[b - 1] + 1}{TENSOR_SUFFIX[nxt[b - 1]]}"
            same = ty[a - 1][nxt[a - 1]] == ty[b - 1][nxt[b - 1]]
            nxt[a - 1] += 1
            nxt[b - 1] += 1
            parts.append(f"epsTensor[{ia}, {ib}]" if same else f"Delta[{ia}, {ib}]")
    return " ".join(parts)


# ----------------------------------------------------------------------------
# Numerical evaluation
# ----------------------------------------------------------------------------
def _random_values(model, rng):
    """Random tensors (numpy arrays with doublet indices) for every field."""
    vals = {}
    for n, f in model.fields.items():
        r = rank(model, f)
        if r is None:
            continue
        if r == 0:
            vals[n] = np.array(rng.normal() + 1j * rng.normal())
        elif r == 1:
            vals[n] = rng.normal(size=2) + 1j * rng.normal(size=2)
        else:
            info = nplet_info(model, f)
            d = info["d"]
            comp = rng.normal(size=d) + 1j * rng.normal(size=d)
            if info["real"]:
                half = (d - 1) // 2
                comp[half] = comp[half].real
                for k in range(half):
                    comp[d - 1 - k] = np.conj(comp[k])
            vals[n] = nplet_tensor(info, comp)
    return vals


def nplet_tensor(info, comp):
    """Tensor from the component values (in the order of info['entries'], T3 descending)."""
    from math import comb
    if info.get("kind") == "adj":               # M^i_j = {{t0/sqrt2, t+}, {t-, -t0/sqrt2}}
        tp, t0, tm = comp
        return np.array([[t0 / np.sqrt(2), tp], [tm, -t0 / np.sqrt(2)]], dtype=complex)
    n = info["rank"]
    t = np.zeros((2,) * n, dtype=complex)
    for idx in _product((0, 1), repeat=n):
        k = sum(idx)
        t[idx] = info["coef"][k] * comp[k] / np.sqrt(comb(n, k))
    return t


def _transform(t, u, ty=None):
    """Act with u on the covariant indices and with conj(u) on the contravariant ones."""
    ty = ty or ["u"] * t.ndim
    for ax in range(t.ndim):
        m = u if ty[ax] == "u" else np.conj(u)
        t = np.moveaxis(np.tensordot(m, t, axes=([1], [ax])), 0, ax)
    return t


def _random_su2(rng):
    a = rng.normal(size=4)
    a /= np.linalg.norm(a)
    return np.array([[a[0] + 1j * a[1], a[2] + 1j * a[3]], [-a[2] + 1j * a[3], a[0] - 1j * a[1]]])


def evaluate(model, fields, links, vals, u=None):
    """Value of the contraction for field tensors ``vals`` (transformed by u if given)."""
    tensors, subs, letters = [], [], iter(LETTERS)
    idx = [[] for _ in fields]
    rk = _ranks(model, fields)
    for i, r in enumerate(rk):
        idx[i] = [next(letters) for _ in range(r)]
    nxt = [0] * len(fields)
    ty = [_ftypes(model, f) for f in fields]
    extra_t, extra_s = [], []
    for a, b, n in links:
        for _ in range(n):
            la, lb = idx[a - 1][nxt[a - 1]], idx[b - 1][nxt[b - 1]]
            same = ty[a - 1][nxt[a - 1]] == ty[b - 1][nxt[b - 1]]
            nxt[a - 1] += 1
            nxt[b - 1] += 1
            extra_t.append(EPS if same else np.eye(2))
            extra_s.append(la + lb)
    for (n, cj), ix in zip(fields, idx):
        t = vals[n]
        if u is not None and t.ndim:
            t = _transform(t, u, types(model, model.fields[n]))
        tensors.append(np.conj(t) if cj else t)
        subs.append("".join(ix))
    expr = ",".join(subs + extra_s) + "->"
    return complex(np.einsum(expr, *(tensors + extra_t), optimize=True))


def evaluate_pairs(model, fields, pairs, vals, u=None):
    """Like evaluate, but with the index pairs written out as in a SARAH expression:
    pairs = [(field a, slot of a, field b, slot of b, 'eps' | 'delta')] (positions 1-based,
    slots 0-based). The tensor (epsilon or delta) is the one written, whatever the index
    types: this is how a contraction written by hand is tested."""
    letters = iter(LETTERS)
    idx = [[next(letters) for _ in range(r)] for r in _ranks(model, fields)]
    tensors, subs = [], []
    for (n, cj), ix in zip(fields, idx):
        t = vals[n]
        if u is not None and t.ndim:
            t = _transform(t, u, types(model, model.fields[n]))
        tensors.append(np.conj(t) if cj else t)
        subs.append("".join(ix))
    for a, sa, b, sb, kind in pairs:
        tensors.append(EPS if kind == "eps" else np.eye(2))
        subs.append(idx[a - 1][sa] + idx[b - 1][sb])
    return complex(np.einsum(",".join(subs) + "->", *tensors, optimize=True))


def parse_sarah_expr(expr):
    """'epsTensor[lef1, lef2b] Delta[...]' -> [(1, 0, 2, 1, 'eps'), ...]."""
    out = []
    for head, a, sa, b, sb in re.findall(r"(epsTensor|Delta)\[\s*lef(\d)([a-j]?)\s*,\s*lef(\d)([a-j]?)\s*\]", expr):
        out.append((int(a), TENSOR_SUFFIX.index(sa), int(b), TENSOR_SUFFIX.index(sb),
                    "eps" if head == "epsTensor" else "delta"))
    return out


def check_terms(model, items, seed=1, npoints=6):
    """items: [(label, fields, links)]. Returns a list of problems (empty if all is fine),
    in English (they go to the report; the SARAH step prints them as they are)."""
    rng = np.random.default_rng(seed)
    problems = []
    samples = [_random_values(model, rng) for _ in range(npoints)]
    us = [_random_su2(rng) for _ in range(npoints)]
    rows = {}
    for label, fields, links in items:
        v = np.array([evaluate(model, fields, links, s) for s in samples])
        scale = max(1e-300, np.max(np.abs(v)))
        if scale < 1e-10:
            problems.append(f"{label}: the contraction {fmt(links)} vanishes identically")
            continue
        vt = np.array([evaluate(model, fields, links, s, u) for s, u in zip(samples, us)])
        if np.max(np.abs(vt - v)) > 1e-8 * scale:
            problems.append(f"{label}: the contraction {fmt(links)} is not SU(2) invariant")
            continue
        key = tuple(sorted((n, cj) for n, cj in fields))
        rows.setdefault(key, []).append((label, v / scale))
    for key, lst in rows.items():
        if len(lst) > 1:
            m = np.array([r for _, r in lst])
            if np.linalg.matrix_rank(m, tol=1e-8) < len(lst):
                problems.append("linearly dependent contractions: " + ", ".join(l for l, _ in lst))
    return problems


# ----------------------------------------------------------------------------
# Automatic basis
# ----------------------------------------------------------------------------
def natural_links(model, fields):
    """The contraction SARAH makes by itself for a product written in this order, as
    hepmate models it: indices linked greedily pair by pair (1-2, 1-3, ..., 3-4). For
    doublets this is SARAH's rule (conj[H].Phi.conj[Phi].H = (H^dag Phi)(Phi^dag H))."""
    rk = _ranks(model, fields)
    if any(r is None for r in rk):
        return None
    left, links = list(rk), []
    for a in range(len(fields)):
        for b in range(a + 1, len(fields)):
            n = min(left[a], left[b])
            if n:
                links.append((a + 1, b + 1, n))
                left[a] -= n
                left[b] -= n
    return links if not any(left) else None


# ----------------------------------------------------------------------------
# ----------------------------------------------------------------------------
def link_patterns(model, fields, limit=200):
    """All ways of linking the indices of the fields (multigraphs with the right degrees)."""
    rk = _ranks(model, fields)
    if any(r is None for r in rk):
        return []
    m = len(fields)
    pairs = [(a, b) for a in range(1, m + 1) for b in range(a + 1, m + 1)]
    out = []

    def rec(i, left, cur):
        if len(out) >= limit:
            return
        if i == len(pairs):
            if not any(left):
                out.append([(a, b, n) for (a, b), n in zip(pairs, cur) if n])
            return
        a, b = pairs[i]
        for n in range(min(left[a - 1], left[b - 1]), -1, -1):
            left[a - 1] -= n
            left[b - 1] -= n
            rec(i + 1, left, cur + [n])
            left[a - 1] += n
            left[b - 1] += n

    rec(0, list(rk), [])
    return out


def auto_basis(model, fields, count, seed=2):
    """``count`` independent, non-vanishing contractions for the fields (first found)."""
    rng = np.random.default_rng(seed)
    samples = [_random_values(model, rng) for _ in range(max(6, count + 3))]
    chosen, rows = [], []
    for links in link_patterns(model, fields):
        v = np.array([evaluate(model, fields, links, s) for s in samples])
        if np.max(np.abs(v)) < 1e-10:
            continue
        trial = rows + [v / np.max(np.abs(v))]
        if np.linalg.matrix_rank(np.array(trial), tol=1e-8) == len(trial):
            rows, chosen = trial, chosen + [links]
            if len(chosen) == count:
                break
    return chosen


# ----------------------------------------------------------------------------
# Tensor conventions of the multiplets
# ----------------------------------------------------------------------------
def check_multiplets(model, seed=3):
    """Reality condition (real multiplets) and canonical normalisation of the tensors."""
    from math import comb
    rng = np.random.default_rng(seed)
    problems = []
    for n, f in model.fields.items():
        info = nplet_info(model, f)
        if not info:
            continue
        vals = _random_values(model, rng)
        t = vals[n]
        d = info["d"]
        if info.get("kind") == "adj":
            if info["real"] and np.max(np.abs(t - np.conj(t.T))) > 1e-9 * np.max(np.abs(t)):
                problems.append(f"{n}: the real triplet matrix is not hermitian")
            continue
        # normalisation: conj(T).T (all indices with Delta) = sum of |components|^2
        norm = np.sum(np.abs(t) ** 2)
        comp = np.array([np.sqrt(comb(info["rank"], k)) / info["coef"][k] *
                         t[(1,) * k + (0,) * (info["rank"] - k)] for k in range(d)])
        if abs(norm - np.sum(np.abs(comp) ** 2)) > 1e-9 * norm:
            problems.append(f"{n}: the tensor is not canonically normalised")
        if info["real"]:
            s = -(-1) ** (info["rank"] // 2)
            et = t
            for ax in range(t.ndim):
                et = np.moveaxis(np.tensordot(EPS, et, axes=([1], [ax])), 0, ax)
            if np.max(np.abs(np.conj(t) - s * et)) > 1e-9 * np.max(np.abs(t)):
                problems.append(f"{n}: the phases do not make the multiplet real (T* ≠ ±ε…ε T)")
    return problems
