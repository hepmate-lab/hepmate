"""MadGraph5_aMC@NLO from SARAH's UFO output and an SPheno spectrum.

Workflow:
  1. ``MakeUFO[]`` writes <SARAH>/Output/<Model>/EWSB/UFO.
  2. The UFO is copied to <MG5>/models/<Model>; the SPheno spectrum is the param_card.
  3. A MadGraph script imports the model, generates the process, writes the process folder
     (inside the results folder) and launches it with the param_card and a few run_card
     settings (beam energy, number of events); parton level, no shower or detector.

In workspace mode MadGraph is a private copy in <workspace>/tools/MG5: MadGraph writes into
its models folder when it imports (and, for Python-2 UFOs, converts) a model.

The param_card is not a verbatim copy of the spectrum: ``sanitise_param_card`` drops the
blocks MadGraph cannot read (SPheno's one-loop ``DECAY1L`` blocks, which MadGraph's parser
takes as a second DECAY of the same particle; the HiggsBounds blocks ``HiggsCouplingsBosons`` and
``HiggsCouplingsFermions``, whose lines start with the value) and repeated DECAY blocks.

Tested with a real MadGraph 3.4.2 on the Scotogenic benchmark (13 Nov 2026); the unit tests
use a fake one.
"""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..compat import MARKER, is_ours
from ..i18n import t as tr


def ufo_dir(sarah_dir, model_name):
    return Path(sarah_dir) / "Output" / model_name / "EWSB" / "UFO"


def is_process_dir(d):
    return (Path(d) / "Cards" / "proc_card_mg5.dat").exists()


def install_copy(src, dst, force=False):
    """Copy MadGraph to ``dst`` (process folders of the original are left out)."""
    src, dst = Path(src).resolve(), Path(dst)
    if not (src / "bin" / "mg5_aMC").exists():
        raise FileNotFoundError(tr("{0} does not look like a MadGraph installation (bin/mg5_aMC is missing)", src))
    old = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not deleted).", dst))
        from ..workspace import old_name
        old = old_name(dst)
        dst.rename(old)
    skipped = []

    def ignore(folder, names):
        out = []
        for n in names:
            p = Path(folder) / n
            if n.endswith((".backup", ".pyc")) or n == "__pycache__":
                out.append(n)
            elif Path(folder).resolve() == src and p.is_dir() and is_process_dir(p):
                out.append(n)
                skipped.append(n)
        return out

    shutil.copytree(src, dst, symlinks=True, ignore=ignore)
    cfg = dst / "input" / "mg5_configuration.txt"
    stale = []
    if cfg.exists():
        for ln in cfg.read_text(errors="replace", encoding="utf-8").splitlines():
            if str(src) in ln and not ln.lstrip().startswith("#"):
                stale.append(ln.strip())
    return {"dir": str(dst.resolve()), "renamed": str(old) if old else None,
            "skipped": skipped, "stale": stale}


def install_ufo(mg_dir, model_name, sarah_dir):
    """Copy SARAH's UFO to <MG5>/models/<Model> (replacing an earlier copy made by hepmate)."""
    src = ufo_dir(sarah_dir, model_name)
    if not (src / "particles.py").exists():
        raise FileNotFoundError(tr("{0} has no UFO model: first run 'hepmate sarah <model>.yaml --run ufo'", src))
    dst = Path(mg_dir) / "models" / model_name
    if dst.exists():
        if not is_ours(dst):
            raise FileExistsError(tr("{0} already exists and was not created by hepmate: use another sarah.model_name", dst))
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    (dst / MARKER).write_text("UFO installed by hepmate\n", encoding="utf-8")
    return dst


def script_text(model_name, process, proc_dir, param_card, ebeam=6500.0, nevents=10000,
                extra_set=()):
    """MadGraph commands: import, generate, output, launch with the cards."""
    lines = ["set automatic_html_opening False --no_save",
             "set auto_convert_model True --no_save",      # SARAH's UFO is in Python-2 format
             f"import model {model_name}",
             f"generate {process}",
             f"output {proc_dir} -f",
             f"launch {proc_dir} -n run_01",
             "0",                                     # no shower / detector / analysis
             str(param_card),                         # replaces the param_card
             f"set ebeam1 {ebeam}", f"set ebeam2 {ebeam}", f"set nevents {nevents}",
             # gfortran >= 15 rejects at run time the legacy formats of MadGraph <= 3.5
             # (gensym: 'Missing comma between descriptors (F3.1$)'); -std=legacy accepts them.
             # MadGraph lowercases the value, so '-O' cannot be given here (it would become
             # '-o'); matrix_flag (-O3 by default) still optimises the matrix elements
             "set global_flag -std=legacy"]
    lines += [f"set {s}" for s in extra_set]
    lines += ["0", ""]
    return "\n".join(lines)


# Blocks of SPHENOINPUT 520 = 1 (effective couplings for HiggsBounds), written by the SPheno code of SARAH 4.15.5
# also for models with one neutral scalar. Their lines give the value first and then the number of PDG codes and the
# codes; MadGraph reads the leading numbers as the index, so "h Z Z" and "h Z gamma" (both "3 25 23 ...") clash and
# the card is rejected ("higgscouplingsbosons (3, 25, 23) is already define", 18 Dec 2026). No UFO parameter lives
# in them; they stay in the spectrum, where HiggsTools and `calc` read them.
HIGGSBOUNDS_BLOCKS = ("higgscouplingsbosons", "higgscouplingsfermions")


def sanitise_param_card(text):
    """The spectrum as a param_card MadGraph accepts, and what was removed.

    MadGraph (models/check_param_card.py) treats every line whose first word starts with
    "decay" as a DECAY header and refuses a card with two widths for the same particle. SPheno
    writes, next to each ``DECAY <pdg>`` block, a ``DECAY1L <pdg>`` block with the one-loop
    decays when those are switched on, so the raw spectrum is rejected ("decay (4,) is already
    define to ...") and MadGraph falls back to the UFO's default card. Here every block whose
    header word is not exactly BLOCK or DECAY is dropped, and of repeated ``DECAY <pdg>`` blocks
    only the first is kept. MadGraph accepts a repeated DECAY with the same width (SPheno writes
    several ``DECAY 0`` with zero width for states without a PDG code), so only repeats with a
    different width are reported in "duplicates"; the others go to "identical". The blocks of
    ``HIGGSBOUNDS_BLOCKS`` are dropped too (listed in "dropped" as ``BLOCK <name>``).
    Returns (text, {"dropped": [...], "duplicates": [pdg, ...], "identical": [pdg, ...]}).
    """
    out, dropped, duplicates, identical, seen = [], [], [], [], {}
    keep = True
    for line in text.splitlines(keepends=True):
        words = line.split()
        head = words[0].lower() if words else ""
        if head.startswith("block"):
            keep = not (len(words) > 1 and words[1].lower() in HIGGSBOUNDS_BLOCKS)
            if not keep:
                dropped.append(" ".join(words[:2]))
        elif head.startswith("decay"):
            pdg = width = None
            try:
                pdg = abs(int(float(words[1])))
                width = float(words[2].replace("D", "E").replace("d", "e"))
            except (IndexError, ValueError):
                pass
            if head != "decay" or pdg is None:
                keep = False
                dropped.append(" ".join(words[:2]))
            elif pdg in seen:
                keep = False
                (identical if width == seen[pdg] else duplicates).append(pdg)
            else:
                keep = True
                seen[pdg] = width
        if keep:
            out.append(line)
    return "".join(out), {"dropped": dropped, "duplicates": duplicates, "identical": identical}


def write_param_card(spc, card):
    """Write the sanitised spectrum ``spc`` to ``card``; returns the report of sanitise_param_card."""
    text, report = sanitise_param_card(Path(spc).read_text(encoding="utf-8", errors="replace"))
    Path(card).write_text(text, encoding="utf-8")
    return report


_CARD_REJECTED = re.compile(r"param_card is not valid", re.IGNORECASE)
_CARD_CAUSE = re.compile(r"(?:problem detected:|InvalidParamCard:)\s*(.+)")


def card_rejection(text):
    """(rejected, cause): MadGraph refused our param_card and fell back to the default one."""
    if not _CARD_REJECTED.search(text):
        return False, None
    m = _CARD_CAUSE.search(text)
    return True, (m.group(1).strip() if m else None)


_XS = re.compile(r"Cross-section\s*:\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*\+-\s*"
                 r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*pb")


def parse_output(text):
    m = None
    for m in _XS.finditer(text):
        pass
    if not m:
        return None
    return float(m.group(1)), float(m.group(2))


def parse_banner(path):
    """Cross section and error from a MadGraph banner (or results) file."""
    t = Path(path).read_text(errors="replace", encoding="utf-8")
    xs = parse_output(t)
    if xs:
        return xs
    m = re.search(r"Integrated weight \(pb\)\s*:\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", t)
    return (float(m.group(1)), None) if m else None


def run(mg_dir, script, workdir, timeout=7200, python=None):
    """Run MadGraph on the script with cwd ``workdir`` (MadGraph writes py.py there)."""
    t0 = time.monotonic()
    exe = Path(mg_dir) / "bin" / "mg5_aMC"
    cmd = [python or sys.executable, str(exe), str(script)]
    p = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       stdin=subprocess.DEVNULL)
    log = Path(workdir) / "mg5.log"
    log.write_text(p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else ""), encoding="utf-8")
    both = p.stdout + "\n" + p.stderr
    xs = parse_output(p.stdout)
    errors = [ln.strip() for ln in both.splitlines()
              if re.search(r"\b(error|invalid|not valid|no diagrams|not found)\b", ln, re.IGNORECASE)][:10]
    # a rejected param_card means MadGraph used the UFO defaults: a cross section, if any, is
    # not the one of our spectrum
    rejected, cause = card_rejection(both)
    return {"returncode": p.returncode, "xs": xs, "log": str(log), "errors": errors,
            "seconds": round(time.monotonic() - t0), "ok": xs is not None and not rejected,
            "card_rejected": rejected, "card_cause": cause,
            "tail": [ln.strip() for ln in both.splitlines() if ln.strip()][-8:]}


def compare(xs, ref, nsigma=3.0):
    """(difference in combined standard deviations, relative difference, ok)."""
    (a, ea), (b, eb) = xs, ref
    err = ((ea or 0) ** 2 + (eb or 0) ** 2) ** 0.5
    rel = abs(a - b) / max(abs(a), abs(b))
    if err > 0:
        n = abs(a - b) / err
        return n, rel, n <= nsigma
    return None, rel, rel < 0.01


def input_warnings(spc):
    """SPheno options for MadGraph, checked in the LesHouches.in.* next to the spectrum."""
    from .. import slha
    spc = Path(spc)
    name = spc.name.replace("SPheno.spc.", "", 1)
    inp = spc.with_name(f"LesHouches.in.{name}")
    if not inp.exists():
        return []
    d = slha.parse(inp.read_text(encoding="utf-8", errors="replace"))
    out = []
    if d.get("SPHENOINPUT", 78) not in (1, 1.0):
        out.append(tr("SPHENOINPUT 78 ≠ 1: SPheno does not write the null blocks MadGraph expects (use --set SPHENOINPUT.78=1 in 'hepmate spheno')"))
    return out
