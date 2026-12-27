"""HEPmate is written in American English: no British spellings in the text a person reads.

Checked: every file of the repository that git tracks, except the copies of other programs and their outputs
(tools/, tests/data/), bibliographies and the titles of papers (written as published), the diary (a record of past
text) and the generated files (rebuilt from the sources checked here). In Python files only comments and strings
are read: internal names may keep their old spelling. In the translations only the keys (the English messages).
"""
import io
import json
import re
import subprocess
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_IZE = ("normal renormal minim maxim optim recogn organ reorgan summar sanit initial real final priorit emphas "
        "character general special standard visual custom categor stabil token capital discret vector parallel "
        "random linear symmetr harmon synchron util theor hypothes parametr factor diagonal regular local penal "
        "serial polar quant neutral central").split()
_OUR = ("flavour colour behaviour neighbour favour honour humour rumour vapour odour armour endeavour labour "
        "vigour").split()
_WORDS = ([s + e for s in _IZE for e in ("ise", "ises", "ised", "ising", "isation", "isations", "iser", "isers",
                                         "isable")]
          + [w + e for w in _OUR for e in ("", "s", "ed", "ing", "less", "ful", "able", "ite", "ites")]
          + ["disfavour", "disfavoured", "neighbouring", "neighbourhood", "unfavourable",
             "analyse", "analysed", "analysing", "centre", "centres", "centred", "metre", "metres", "fibre", "fibres",
             "licence", "licences", "grey", "judgement", "judgements", "acknowledgement", "catalogue", "catalogues",
             "artefact", "artefacts", "ageing", "fulfil", "skilful", "defence", "sceptical", "focussed", "learnt"]
          + [w + e for w in ("label", "unlabel", "model", "travel", "level", "signal", "total", "channel", "tunnel",
                             "cancel") for e in ("led", "ling")])
BRITISH = re.compile(r"(?<!\w)(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")(?!\w)", re.IGNORECASE)

SKIP = re.compile(r"^(tools/|tests/data/|dev/open-issues\.md$|docs/manual/hepmate-manual\.tex$|docs/commands\.md$"
                  r"|tests/test_spelling\.py$)|\.bib$")


def _tracked():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [f for f in out.split() if not SKIP.search(f)]


def _python_text(s):
    """The comments and strings of a Python file: the prose in it."""
    kinds = {tokenize.COMMENT, tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1)}
    return [t.string for t in tokenize.generate_tokens(io.StringIO(s).readline) if t.type in kinds]


def _readable(f, s):
    if f.endswith(".py"):
        return _python_text(s)
    if f.startswith("hepmate/locales/") and f.endswith(".json"):
        return list(json.loads(s))
    if f == "hepmate/data/references.json":
        return [l for l in s.splitlines() if not re.match(r'\s*"(title|journal)"', l)]
    return [s]


def test_american_spelling():
    found = []
    for f in _tracked():
        try:
            s = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for piece in _readable(f, s):
            found += [f"{f}: {m.group(0)}" for m in BRITISH.finditer(piece)]
    assert not found, "British spellings (HEPmate writes American English):\n" + "\n".join(sorted(set(found)))


def test_the_check_sees_them():
    assert BRITISH.search("the flavour of the colour, normalised") and BRITISH.search("Labelled centre")
    assert not BRITISH.search("flavor, color, normalized, labeled, center, analyses, expertise, advise")
    assert _python_text("colour = 1  # colour\nx = 'grey'\n") == ["# colour", "'grey'"]
