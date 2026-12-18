"""Columns of decay widths and branching ratios from the ``DECAY`` blocks of the SPheno spectrum.

Two kinds of column, usable in tables, plots, ``--where``, the ``likelihood:`` block and ``derived:``:

  width(P)           total width of P (GeV)
  BR(P->A,B[,C...])  branching ratio of P into A B (C...); at least two products, separated by commas

A particle is a PDG code (``25``, ``-24``) or a label of block MASS (``hh``, ``Fv_4``, ``VWp``), with ``^*`` for
the antiparticle of a label (``VWp^*``, as SPheno writes it in its comments). The parent must be a particle, not an
antiparticle (SLHA gives the decays of particles). The order of the products does not matter: the channels of the
DECAY block with the same products (signs included) are summed. The comma tells these columns from the FlavorKit
ones (``BR(mu->egamma)``, ``BR(Z->emu)``), which never have one.

``width(<label>)`` of every particle with a DECAY block is added to every row, like ``m(<label>)``; a branching
ratio only when it is requested (``--decay``, ``decays:`` of the block of the command, the ``likelihood:`` data or
``derived:``). A channel that the DECAY block of the parent does not list is 0: SPheno writes only the branching
ratios above ``SPHENOINPUT 12`` (1e-4 in SARAH's template), and none of a closed channel. SPheno writes a DECAY
block with width 0 for the particles it treats as stable (their width and branching ratios are 0); a particle
without a DECAY block (decays not computed) gives no column. SPheno's one-loop decays (``DECAY1L``)
are not read (hepmate.slha).
"""
import re

from .i18n import t as tr

_WIDTH = re.compile(r"^\s*width\s*\(\s*([^()]*?)\s*\)\s*$")
_BR = re.compile(r"^\s*BR\s*\(\s*([^()]*?)\s*->\s*([^()]*?)\s*\)\s*$")
_TOKEN = re.compile(r"^(?:[+-]?\d+|[A-Za-z_]\w*(?:\^\*)?)$")
# a candidate column inside an expression (derived:) or a condition
_FIND = re.compile(r"(?<![\w.:])(?:width|BR)\s*\([^()]*\)")


def parse(name):
    """'width(hh)' -> ('width', 'hh', ()); 'BR(25->22,22)' -> ('br', '25', ('22', '22')); None if ``name`` is
    not a decay column (e.g. the FlavorKit 'BR(mu->egamma)', which has no comma). ValueError for a decay column
    that is written wrongly."""
    s = str(name)
    m = _WIDTH.match(s)
    if m:
        parent, products = m.group(1), ()
    else:
        m = _BR.match(s)
        if not m or "," not in m.group(2):
            return None
        parent = m.group(1)
        products = tuple(x.strip() for x in m.group(2).split(","))
    toks = (parent,) + products
    if any(not _TOKEN.match(x) for x in toks) or any(re.fullmatch(r"[+-]?0+", x) for x in toks):
        raise ValueError(tr("Bad decay column '{0}': use width(P) or BR(P->A,B), with PDG codes (25, -24) or labels of "
                            "block MASS (hh, VWp, VWp^* for the antiparticle)", name))
    if parent.startswith("-") or parent.endswith("^*"):
        raise ValueError(tr("{0}: give the decay of the particle, not of its antiparticle (conjugate the products "
                            "instead)", name))
    return ("width" if not products else "br"), parent, products


def canonical(name):
    """The name of the column: without spaces if it is a decay column, else unchanged (e.g. 'BR(25 -> 22, 22)'
    -> 'BR(25->22,22)')."""
    try:
        p = parse(name)
    except ValueError:
        return name
    if p is None:
        return name
    kind, parent, products = p
    return f"width({parent})" if kind == "width" else f"BR({parent}->{','.join(products)})"


def is_column(name):
    try:
        return parse(name) is not None
    except ValueError:
        return False


def find(text):
    """Decay columns named in an expression or a condition, canonical, in order (written wrongly: ValueError)."""
    out = []
    for m in _FIND.finditer(str(text)):
        p = parse(m.group(0))
        if p is not None:
            c = canonical(m.group(0))
            if c not in out:
                out.append(c)
    return out


def normalize_text(text):
    """``text`` with every decay column written without spaces (so it matches the name of the column)."""
    return _FIND.sub(lambda m: canonical(m.group(0)), str(text))


def labels(text):
    """{pdg: label} of an SPheno spectrum: the comments of block MASS, and those of the DECAY lines for the rest."""
    from . import slha
    out = slha.decay_labels(text)
    out.update(slha.mass_labels(text))
    return out


def _pdg(token, by_label):
    """A particle -> signed PDG code, or None if the label is not in the spectrum."""
    if re.fullmatch(r"[+-]?\d+", token):
        return int(token)
    anti = token.endswith("^*")
    base = token[:-2] if anti else token
    code = by_label.get(base)
    return None if code is None else (-code if anti else code)


def values(s, lab, requested=()):
    """Columns of one spectrum: ``width(<label>)`` of every DECAY block, and the ``requested`` decay columns.

    ``s`` is an hepmate.slha.SLHA, ``lab`` its {pdg: label}. A requested column whose particle is not in the
    spectrum, or whose parent has no DECAY block, is left out."""
    out = {}
    for pdg, d in s.decays.items():
        out[f"width({lab.get(pdg, 'pdg' + str(pdg))})"] = d["width"]
    by_label = {}
    for pdg, name in lab.items():
        by_label.setdefault(name, pdg)
    for name in requested:
        kind, parent, products = parse(name)
        code = _pdg(parent, by_label)
        if code is None or code not in s.decays:
            continue
        d = s.decays[code]
        if kind == "width":
            out[name] = d["width"]
            continue
        want = [_pdg(x, by_label) for x in products]
        if any(x is None for x in want):
            continue
        want = sorted(want)
        out[name] = sum(br for br, ids in d["channels"] if sorted(ids) == want)
    return out


def unknown_particles(text, requested):
    """The particles of the ``requested`` columns that the spectrum ``text`` does not have (neither a MASS nor a
    DECAY entry): [(column, particle)]."""
    from . import slha
    s = slha.parse(text)
    lab = labels(text)
    codes = set(s.masses()) | set(s.decays) | set(lab)
    by_label = {v: k for k, v in lab.items()}
    bad = []
    for name in requested:
        _, parent, products = parse(name)
        for tok in (parent,) + products:
            code = _pdg(tok, by_label)
            if code is None or abs(code) not in codes:
                bad.append((name, tok))
    return bad


def requested(names=(), data=(), derived=None):
    """The decay columns asked for: ``names`` (--decay, decays: of the YAML block), the observables of the
    ``likelihood:`` data and the columns named in ``derived:``. -> canonical names, in order. ValueError if
    one is written wrongly."""
    out = []

    def add(c):
        if c not in out:
            out.append(c)
    for n in names or ():
        if parse(n) is None:
            raise ValueError(tr("Bad decay column '{0}': use width(P) or BR(P->A,B), with PDG codes (25, -24) or labels of "
                                "block MASS (hh, VWp, VWp^* for the antiparticle)", n))
        add(canonical(n))
    for d in data or ():
        if parse(d.observable) is not None:
            add(canonical(d.observable))
    for expr in (derived or {}).values():
        for c in find(expr):
            add(c)
    return out
