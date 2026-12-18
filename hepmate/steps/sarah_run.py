"""Run SARAH from Python (via wolframscript) and summarise what it prints.

Not tested in the development environment (no Mathematica): the first real run
may need adjustments. The generated .m script is always kept so it can be run
by hand if needed.
"""
import re
import subprocess
from pathlib import Path
from ..i18n import t as tr

STAGES = {
    "check": "CheckModel[];",
    "spheno": "MakeSPheno[];",    # Fortran code for SPheno (needs SPheno.m in the model folder)
    "ufo": "MakeUFO[];",          # UFO model for MadGraph
    "calchep": "MakeCHep[];",     # CalcHEP/CompHEP files (micrOMEGAs)
    "validate": None,             # tree-level checks of the multiplets (code from validate.py)
}

# SARAH progress lines that match FLAG but carry no information
NOISE = re.compile(r"Dynamic\[|StyleForm\[|^-{5,}|^checking |^Checking ")
# Known spurious message of CheckModelFiles (also produced by correct, working models)
BENIGN = re.compile(r"MissingParticle.*\{\{\}\[\[1\]\]\}")

FLAG = re.compile(r"error|warning|fail|anomal|conserv|violat|not (defined|found)|unknown",
                  re.IGNORECASE)


LABELS = {"validate": "Validation (tree level)"}


def _call(step):
    """Label of a stage in the terminal: the SARAH call, or a description for stages whose
    code depends on the model."""
    code = STAGES.get(step, step)
    return tr(LABELS.get(step, step)) if code is None else code.rstrip(";")


def script_text(sarah_dir, name, stages, extra=None, symbols=None):
    """``extra``: {stage: Mathematica code} for stages whose code depends on the model. ``symbols``: the names the
    model gives SARAH (hepmate.sarah_gen.sarah_symbols); before Start[] the script stops, with a line
    ``HEPMATE_RESERVED name ...``, when one of them is a symbol of Mathematica itself (11 Dec 2026: a triplet named
    Dt, the total derivative, broke SARAH, which then hung)."""
    extra = extra or {}
    for s in stages:
        if s not in STAGES:
            raise ValueError(tr("Unknown stage '{0}'. Options: {1}", s, ', '.join(STAGES)))
    d = str(Path(sarah_dir).resolve()).replace("\\", "/")
    t = "Round[AbsoluteTime[]]"
    lines = [
        f'Print["HEPMATE_BEGIN ", {t}];',
        f'$SARAHDir = "{d}";',
        'Get[FileNameJoin[{$SARAHDir, "SARAH.m"}]];',
    ]
    if symbols:
        quoted = ", ".join(f'"{x}"' for x in symbols)
        lines += [f'hepmateClash = Select[{{{quoted}}}, Names["System`" <> #] =!= {{}} &];',
                  'If[hepmateClash =!= {}, Print["HEPMATE_RESERVED ", StringRiffle[hepmateClash, " "]]; Quit[]];']
    lines += [
        f'Start["{name}"];',
        f'Print["HEPMATE_STARTED ", {t}];',
    ]
    for s in stages:
        code = extra.get(s, STAGES[s])
        if code is None:
            raise ValueError(tr("Stage '{0}' needs the model (YAML)", s))
        lines += [f'Print["HEPMATE_STAGE {s} ", {t}];', code]
    lines += [f'Print["HEPMATE_FINISHED ", {t}];', "Quit[];"]
    return "\n".join(lines) + "\n"


def _clean(lines):
    """SARAH lines worth showing: real messages, without progress noise and the benign item."""
    out, benign = [], 0
    for ln in lines:
        if BENIGN.search(ln):
            benign += 1
            continue
        if "{}[[1]]" in ln:                       # mixed with real names: keep the real ones
            ln = re.sub(r"\{\}\[\[1\]\],\s*", "", ln)
        if FLAG.search(ln) and not NOISE.search(ln):
            out.append(ln)
    return out, benign


def parse_output(stdout, name, stages):
    """Split SARAH's output into steps (Start[...] and one per stage) with status, time and messages.

    Each step runs from its own marker to the next one; a step without a following marker
    did not finish, and stages after it were never reached.
    """
    lines = [ln.strip() for ln in stdout.splitlines()]
    marks = []                                    # (line index, kind, stage, time)
    for i, ln in enumerate(lines):
        m = re.match(r"HEPMATE_(BEGIN|STARTED|STAGE|FINISHED)(?:\s+([A-Za-z]\w*))?(?:\s+(\d+))?\s*$", ln)
        if m:
            marks.append((i, m.group(1), m.group(2), int(m.group(3)) if m.group(3) else None))
    openers = [k for k, mk in enumerate(marks) if mk[1] in ("BEGIN", "STAGE")]
    if not any(mk[1] == "BEGIN" for mk in marks):   # older script or fake runner: implicit start
        openers = [-1] + openers
    steps = []
    for k in openers:
        i0, kind, word, t0 = marks[k] if k >= 0 else (-1, "BEGIN", None, None)
        nxt = marks[k + 1] if k + 1 < len(marks) else None
        if kind == "BEGIN" and nxt is None and k == -1:
            nxt = next((mk for mk in marks if mk[1] == "STARTED"), None)
        step = "start" if kind == "BEGIN" else word
        call = f'Start["{name}"]' if step == "start" else _call(step)
        seg = lines[i0 + 1:(nxt[0] if nxt else len(lines))]
        msgs, benign = _clean(seg)
        secs = (nxt[3] - t0) if (nxt and nxt[3] is not None and t0 is not None) else None
        steps.append({"step": step, "call": call, "reached": True, "done": nxt is not None,
                      "seconds": secs, "messages": msgs, "benign": benign})
    seen = {st["step"] for st in steps}
    for s_ in stages:                             # requested but never reached
        if s_ not in seen:
            steps.append({"step": s_, "call": _call(s_), "reached": False, "done": False,
                          "seconds": None, "messages": [], "benign": 0})
    return steps


class Stopped(Exception):
    """SIGTERM received while SARAH runs (the jobs of the assistant stop a command this way)."""


def run_sarah(name, sarah_dir, stages=("check",), wolframscript="wolframscript",
              outdir=".", timeout=3600, extra=None, progress=None, symbols=None):
    """Run SARAH with wolframscript.

    The output is written to the log while SARAH runs (``runs/run_<name>_<date>_<stages>.log``, one script and one
    log per run; ``run_<name>.m`` and ``run_<name>.log`` are copies of the last ones), so a run that hangs, times
    out or is stopped leaves what SARAH printed. A timeout or a stop (Ctrl-C, SIGTERM) ends wolframscript and the
    Mathematica kernel it started, and comes back as ``timed_out`` / ``stopped`` with the stage that was running
    (``running``), not as an exception. ``progress(stage, seconds_since_start)`` is called when a stage starts.
    """
    import shutil
    import signal
    import threading
    import time
    from datetime import datetime
    from ..system import kill_tree, tree_kwargs
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    runs = out / "runs"
    runs.mkdir(exist_ok=True)
    tag = datetime.now().strftime("%Y%m%d-%H%M%S") + "_" + "-".join(stages)
    script = runs / f"run_{name}_{tag}.m"
    k = 2
    while script.exists():
        script = runs / f"run_{name}_{tag}-{k}.m"
        k += 1
    log = script.with_suffix(".log")
    script.write_text(script_text(sarah_dir, name, stages, extra, symbols), encoding="utf-8")
    shutil.copyfile(script, out / f"run_{name}.m")
    try:
        p = subprocess.Popen([wolframscript, "-file", str(script)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", **tree_kwargs())
    except FileNotFoundError:
        raise RuntimeError(
            tr("'{0}' not found. Give the full path with --wolframscript (on macOS it is usually /Applications/Mathematica.app/Contents/MacOS/wolframscript).", wolframscript))
    state = {"timed_out": False}

    def expire():
        state["timed_out"] = True
        kill_tree(p)

    timer = threading.Timer(timeout, expire) if timeout else None
    old_term = None
    if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGTERM"):
        def on_term(signum, frame):
            raise Stopped()
        try:
            old_term = signal.signal(signal.SIGTERM, on_term)
        except (ValueError, OSError):
            old_term = None
    lines, running, stopped, t0 = [], None, False, time.monotonic()
    try:
        if timer:
            timer.daemon = True
            timer.start()
        with open(log, "w", encoding="utf-8") as fh:
            try:
                for ln in p.stdout:
                    fh.write(ln)
                    fh.flush()
                    lines.append(ln)
                    m = re.match(r"HEPMATE_(STARTED|STAGE)(?:\s+([A-Za-z]\w*))?", ln.strip())
                    if m:
                        running = "start" if m.group(1) == "STARTED" else m.group(2)
                        if progress and m.group(1) == "STAGE":
                            progress(m.group(2), round(time.monotonic() - t0))
                    elif ln.startswith("HEPMATE_FINISHED"):
                        running = None
                p.wait()
            except (KeyboardInterrupt, Stopped):
                stopped = True
                kill_tree(p)
                try:
                    p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
                fh.write("\n--- stopped by the user ---\n")
            if state["timed_out"]:
                fh.write(f"\n--- timed out after {timeout} s ---\n")
    finally:
        if timer:
            timer.cancel()
        if old_term is not None:
            try:
                signal.signal(signal.SIGTERM, old_term)
            except (ValueError, OSError):
                pass
    shutil.copyfile(log, out / f"run_{name}.log")
    stdout = "".join(lines)
    if running is None and "HEPMATE_STARTED" not in stdout:
        running = "start"                                  # still loading SARAH or in Start[...]
    finished = "HEPMATE_FINISHED" in stdout
    steps = parse_output(stdout, name, stages)
    flagged, benign = _clean([ln.strip() for ln in stdout.splitlines()])
    tail = [ln.strip() for ln in stdout.splitlines()
            if ln.strip() and not ln.strip().startswith("HEPMATE_")][-8:]
    return {"returncode": p.returncode if not (stopped or state["timed_out"]) else None,
            "started": "HEPMATE_STARTED" in stdout,
            "finished": finished, "timed_out": state["timed_out"], "stopped": stopped,
            "running": None if finished else running, "seconds": round(time.monotonic() - t0),
            "steps": steps, "flagged": flagged, "benign": benign, "tail": tail,
            "log": str(log), "script": str(script), "stdout": stdout}
