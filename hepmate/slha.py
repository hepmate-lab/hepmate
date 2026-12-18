"""Minimal SLHA reader/editor.

* ``parse`` reads blocks (``Block NAME``) and decay tables (``DECAY pdg width``).
* ``set_entries`` changes (or adds) entries of a block in an SLHA text, preserving
  the rest of the file and the trailing comments, so a SARAH-generated template
  ``LesHouches.in.<Model>`` can be edited point by point.
"""
import re
from dataclasses import dataclass, field

_INT = re.compile(r"^[+-]?\d+$")
_FLOAT = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eEdD][+-]?\d+)?$")
_BLOCK = re.compile(r"^\s*block\s+(\S+)", re.IGNORECASE)
_DECAY = re.compile(r"^\s*decay\s+([+-]?\d+)\s+(\S+)", re.IGNORECASE)
_OTHER_DECAY = re.compile(r"^\s*decay\S+", re.IGNORECASE)     # DECAY1L (SPheno's one-loop decays): not read


def _num(tok):
    return float(tok.replace("D", "E").replace("d", "e"))


def _split(line):
    return line.split("#", 1)[0].split()


def _value_first(tokens):
    """A line that gives its numbers first and then the particles, as SPheno's HiggsCouplingsBosons and
    HiggsCouplingsFermions do ("0.99 0.0 3 25 13 -13": values, the number of PDG codes, the codes) -> (codes, first
    value), else None. ``slha_value`` of calc reads them by the codes (17 Dec 2026: an agent had to retype the h mu mu
    coupling)."""
    k = 0
    while k < len(tokens) and not _INT.match(tokens[k]) and _FLOAT.match(tokens[k]):
        k += 1
    if k == 0 or k >= len(tokens):
        return None
    n = int(tokens[k])
    ids = tokens[k + 1:]
    if n < 1 or len(ids) != n or not all(_INT.match(x) for x in ids):
        return None
    return tuple(int(x) for x in ids), _num(tokens[0])


def _parse_entry(tokens):
    """Tokens of a block line -> (key tuple, value) or None."""
    vf = _value_first(tokens)
    if vf is not None:
        return vf
    ints = []
    i = 0
    while i < len(tokens) and _INT.match(tokens[i]):
        ints.append(int(tokens[i]))
        i += 1
    rest = tokens[i:]
    if not rest:
        if len(ints) >= 2:                           # e.g. "50 0": key (50,), value 0
            return tuple(ints[:-1]), ints[-1]
        return None
    if len(rest) == 1 and _FLOAT.match(rest[0]):
        return tuple(ints), _num(rest[0])
    return tuple(ints), " ".join(rest)               # string value, e.g. SPINFO


@dataclass
class SLHA:
    blocks: dict = field(default_factory=dict)       # NAME (upper) -> {key tuple: value}
    decays: dict = field(default_factory=dict)       # pdg -> {"width": float, "channels": [...]}

    def get(self, block, *key, default=None):
        return self.blocks.get(block.upper(), {}).get(tuple(key), default)

    def masses(self):
        """{pdg: mass} from block MASS (signed masses are kept as they are)."""
        return {k[0]: v for k, v in self.blocks.get("MASS", {}).items() if k}

    def matrix(self, block, n=None):
        """Block with two-index entries -> list of rows."""
        d = {k: v for k, v in self.blocks.get(block.upper(), {}).items() if len(k) == 2}
        if not d:
            return []
        rows = n or max(k[0] for k in d)
        cols = n or max(k[1] for k in d)
        return [[d.get((i, j), 0.0) for j in range(1, cols + 1)] for i in range(1, rows + 1)]


def parse(text):
    out = SLHA()
    cur, dec = None, None
    for raw in text.splitlines():
        m = _BLOCK.match(raw)
        if m:
            cur, dec = m.group(1).upper(), None
            out.blocks.setdefault(cur, {})
            continue
        if _OTHER_DECAY.match(raw):
            cur, dec = None, None        # its lines must not go to the DECAY block before it
            continue
        m = _DECAY.match(raw)
        if m:
            dec = int(m.group(1))
            try:
                w = _num(m.group(2))
            except ValueError:
                w = float("nan")
            out.decays[dec] = {"width": w, "channels": []}
            cur = None
            continue
        tok = _split(raw)
        if not tok:
            continue
        if dec is not None:
            try:
                br, nda = _num(tok[0]), int(tok[1])
                ids = [int(x) for x in tok[2:2 + nda]]
                out.decays[dec]["channels"].append((br, ids))
            except (ValueError, IndexError):
                pass
            continue
        if cur is not None:
            e = _parse_entry(tok)
            if e is not None:
                out.blocks[cur][e[0]] = e[1]
    return out


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return parse(fh.read())


def _fmt(v):
    return str(int(v)) if isinstance(v, int) else f"{float(v):.8E}"


def set_entries(text, block, entries):
    """Set ``entries`` ({key tuple: value}) in ``block`` of an SLHA text.

    Existing entries are replaced in place (comments are kept); missing entries are
    appended at the end of the block; a missing block is appended at the end of the file.
    """
    block = block.upper()
    lines = text.splitlines()
    pending = {tuple(k): v for k, v in entries.items()}
    out, cur, last_in_block = [], None, {}
    for idx, raw in enumerate(lines):
        m = _BLOCK.match(raw)
        if m:
            cur = m.group(1).upper()
        elif _DECAY.match(raw):
            cur = None
        elif cur == block:
            body, _, comment = raw.partition("#")
            tok = body.split()
            e = _parse_entry(tok) if tok else None
            if e is not None and e[0] in pending:
                key = e[0]
                indent = re.match(r"\s*", raw).group(0) or "  "
                new = f"{indent}{'  '.join(str(k) for k in key)}  {_fmt(pending.pop(key))}"
                # always a comment: SARAH's SPheno reads vector blocks as 'index value comment'
                raw = new + (f"   #{comment}" if comment else "   # set by hepmate")
        out.append(raw)
        if cur == block and raw.strip():
            last_in_block[block] = len(out)
    if pending:
        add = [f"  {'  '.join(str(k) for k in key)}  {_fmt(v)}   # set by hepmate"
               for key, v in pending.items()]
        if block in last_in_block:
            pos = last_in_block[block]
            out[pos:pos] = add
        else:
            out += ["", f"Block {block} #"] + add
    return "\n".join(out) + ("\n" if text.endswith("\n") or not text else "")


def decay_labels(text):
    """{pdg: particle label} from the comments of the DECAY lines (e.g. 'DECAY 25 4.1E-03 # hh')."""
    out = {}
    for raw in text.splitlines():
        m = _DECAY.match(raw)
        if m and "#" in raw:
            lab = raw.split("#", 1)[1].strip()
            if lab:
                out[int(m.group(1))] = lab
    return out


def mass_labels(text):
    """{pdg: particle label} from the comments of block MASS (e.g. '# Ah_3')."""
    out, inside = {}, False
    for raw in text.splitlines():
        if _BLOCK.match(raw):
            inside = _BLOCK.match(raw).group(1).upper() == "MASS"
            continue
        if _DECAY.match(raw):
            inside = False
            continue
        if inside and "#" in raw:
            tok = raw.split("#", 1)[0].split()
            if tok and tok[0].lstrip("-").isdigit():
                out[int(tok[0])] = raw.split("#", 1)[1].strip()
    return out
