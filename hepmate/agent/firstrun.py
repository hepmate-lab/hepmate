"""First run of ``hepmate ui`` (step D1): what the guided screen shows and does, without Gradio.

``hepmate install`` leaves a work folder without physics programs, without model files (for the app) and, the first
time, without a language model. The guided screen (``ui.py``) walks through five steps: welcome, language model,
physics programs, a first model, and a summary. This module holds everything that is not drawing:

* whether the guide is due (``setup_done`` in ``.hepmate-assistant/ui-settings.json`` of the work folder);
* the programs: what each one is for, its row of ``hepmate doctor``, the ``hepmate init`` command that adds an
  installation the user already has, and a simple detection of such installations (``detect``);
* the language-model cards (where to get a key; which model of the server list to propose) and the local servers
  (Ollama, LM Studio) answering on this computer;
* the example models that can be copied to ``models/``;
* the summary and the first messages proposed.

Nothing here installs a program: an installation is only found and added with ``hepmate init``; downloading one
(step D3) is ``hepmate get`` (``hepmate/programs.py``), which the guide's «Download and add» starts as a job.
The detection looks in a few places only: the PATH, the ``Applications`` folders of Mathematica/Wolfram, folders
whose names start with the program's name down to ``SEARCH_DEPTH`` levels under the home folder and under ``/opt``,
``/usr/local`` (no hidden folders, at most ``SEARCH_SECONDS`` seconds), and the Pythons of the PATH and of conda or
virtual environments that have flavio and wilson.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from ..i18n import t

# ----------------------------------------------------------------------------- the programs
# key, name of the doctor row, option of `hepmate init`, what is given ("exe", "folder", "python"), markers that a
# folder must contain, regular expression of folder names, and what the program is for (English, through t()).
PROGRAMS = [
    {"key": "mathematica", "row": "Mathematica / wolframscript", "label": "Mathematica (wolframscript)",
     "option": "--wolframscript", "kind": "exe", "markers": [], "names": None,
     "purpose": "runs SARAH, Matchete and DsixTools (they are Mathematica packages)"},
    {"key": "sarah", "row": "SARAH", "label": "SARAH", "option": "--sarah-src", "kind": "folder",
     "markers": ["SARAH.m"], "names": r"^sarah",
     "purpose": "writes the SPheno code, the UFO model for MadGraph and the CalcHEP model for micrOMEGAs "
                "(needs Mathematica)"},
    {"key": "spheno", "row": "SPheno", "label": "SPheno", "option": "--spheno-src", "kind": "folder",
     "markers": ["src", "Makefile"], "names": r"^spheno",
     "purpose": "spectrum, decays and flavour observables at one loop (needs SARAH and a Fortran compiler)"},
    {"key": "micromegas", "row": "micrOMEGAs", "label": "micrOMEGAs", "option": "--micromegas-src",
     "kind": "folder", "markers": ["include", "CalcHEP_src"], "names": r"^micromegas",
     "purpose": "relic density and direct detection of dark matter (needs SARAH and SPheno)"},
    {"key": "madgraph", "row": "MadGraph5_aMC@NLO", "label": "MadGraph5_aMC@NLO", "option": "--madgraph-src",
     "kind": "folder", "markers": ["bin/mg5_aMC"], "names": r"^(mg5|madgraph)",
     "purpose": "cross sections at colliders (needs SARAH and SPheno)"},
    {"key": "matchete", "row": "Matchete", "label": "Matchete", "option": "--matchete-src", "kind": "folder",
     "markers": ["Kernel"], "names": r"^matchete",
     "purpose": "one-loop matching of the model onto the SMEFT (needs Mathematica)"},
    {"key": "dsixtools", "row": "DsixTools", "label": "DsixTools", "option": "--dsixtools-src", "kind": "folder",
     "markers": ["DsixTools.m"], "names": r"^dsixtools",
     "purpose": "running of the SMEFT coefficients (needs Mathematica and Matchete)"},
    {"key": "flavio", "row": "flavio + wilson", "label": "flavio + wilson (+ smelli)", "option": "--flavio-python",
     "kind": "python", "markers": [], "names": None,
     "purpose": "flavour observables from the SMEFT, and smelli's global likelihood for scans and fits (needs "
                "Matchete)"},
    {"key": "higgstools", "row": "HiggsTools", "label": "HiggsTools", "option": "--higgstools-src", "kind": "folder",
     "markers": ["hbdataset", "hsdataset"], "names": r"higgs",
     "purpose": "searches for new scalars (HiggsBounds) and the measurements of the 125 GeV Higgs (HiggsSignals) "
                "(needs SPheno)"},
    {"key": "zprime", "row": "Z'-explorer", "label": "Z'-explorer", "option": "--zprime-src", "kind": "folder",
     "markers": ["lib/program.cpp", "cards"], "names": r"explorer|zprime",
     "purpose": "LHC searches for a Z' boson (needs SPheno and a C++ compiler)"},
    {"key": "sym2int", "row": "Sym2Int", "label": "Sym2Int (+ GroupMath)", "option": "--sym2int-src",
     "kind": "folder", "markers": ["Sym2Int.m"], "names": r"^sym2int",
     "purpose": "lists the operators allowed by the symmetries and checks the checks with them (needs "
                "Mathematica and GroupMath)"},
]
BY_KEY = {p["key"]: p for p in PROGRAMS}
NO_PROGRAMS_NEEDED = "The checks of a model (anomalies, invariance, symmetries, neutrino masses, potential, running) " \
                     "need none of them."

SEARCH_DEPTH = 4                 # levels under the home folder (e.g. ~/archive/work/codes/SARAH)
SEARCH_SECONDS = 3.0             # time budget of the folder search
SEARCH_MAX_DIRS = 40000
SKIP_DIRS = {"node_modules", "__pycache__", "site-packages", "dist-packages", "snap", "Library", "AppData",
             "Pictures", "Music", "Videos", "Movies", "Photos", "Imágenes", "Música", "Vídeos", "proc", "sys"}


# ----------------------------------------------------------------------------- is the guide due?
def is_done(root):
    from .ui import load_settings
    return bool(load_settings(root).get("setup_done"))


def mark_done(root):
    from .ui import save_settings
    save_settings(root, setup_done=datetime.now().isoformat(timespec="seconds"))


# ----------------------------------------------------------------------------- programs
def program_rows(results):
    """Rows of the programs step from the results of ``doctor.collect``: one per program of ``PROGRAMS`` (smelli
    goes with flavio), with key, label, status, version, detail, fix and purpose (translated)."""
    by_name = {r["name"]: r for r in results}
    rows = []
    for p in PROGRAMS:
        r = by_name.get(p["row"]) or {"status": "unconfigured", "version": "", "detail": "", "fix": ""}
        row = {"key": p["key"], "label": p["label"], "status": r["status"], "version": r.get("version", ""),
               "detail": r.get("detail", ""), "fix": r.get("fix", ""), "purpose": t(p["purpose"])}
        if p["key"] == "flavio" and "smelli" in by_name:
            s = by_name["smelli"]
            row["smelli"] = s["version"] if s["status"] == "ok" else ""
        rows.append(row)
    return rows


MARK = {"ok": "✓", "missing": "✗", "unconfigured": "–", "warning": "⚠"}


def programs_table(rows):
    """Markdown table of the programs step."""
    out = [f"| | {t('Program')} | {t('Version')} | {t('What for')} |", "|---|---|---|---|"]
    for r in rows:
        ver = r["version"]
        if r["key"] == "flavio" and r.get("smelli"):
            ver += f", smelli {r['smelli']}"
        what = r["purpose"] + (f" — ✗ {r['detail']}" if r["status"] == "missing" and r["detail"] else "")
        out.append(f"| {MARK.get(r['status'], '·')} | {r['label']} | {_md(ver)} | {_md(what)} |")
    return "\n".join(out)


def _md(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def check_path(key, path):
    """None if ``path`` looks like an installation of program ``key``, else why not (translated)."""
    p = BY_KEY[key]
    if not (path or "").strip():
        return t("Give the path first.")
    f = Path(path.strip()).expanduser()
    if not f.exists():
        return t("{0} does not exist", f)
    if p["kind"] in ("exe", "python"):
        if not f.is_file():
            return t("{0} is not a file", f)
        return None
    if not f.is_dir():
        return t("{0} is not a folder", f)
    absent = [m for m in p["markers"] if not (f / m).exists()]
    if absent:
        return t("{0} does not look like {1}: {2} missing", f, p["label"], ", ".join(absent))
    return None


def init_command(root, key, path):
    """Arguments of ``hepmate`` that add an installation to the work folder (``init <folder> --<option> PATH``)."""
    return ["init", str(root), BY_KEY[key]["option"], str(Path(path.strip()).expanduser())]


# ----------------------------------------------------------------------------- detection
def _which(name, path_env=None):
    found = shutil.which(name, path=path_env)
    return [Path(found)] if found else []


def wolframscript_candidates(home=None, path_env=None, system=True):
    """``wolframscript`` on the PATH, in the usual system places (``system``) and under the home folder."""
    home = Path(home or Path.home())
    cands = _which("wolframscript", path_env)
    globs = [] if not system else ["/usr/local/bin/wolframscript", "/usr/bin/wolframscript", "/usr/local/Wolfram/*/*/Executables/wolframscript",
             "/usr/local/Wolfram/WolframScript/bin/wolframscript", "/opt/Wolfram/*/*/Executables/wolframscript",
             "/opt/Wolfram/WolframScript/bin/wolframscript",
             "/Applications/Mathematica.app/Contents/MacOS/wolframscript",
             "/Applications/Wolfram.app/Contents/MacOS/wolframscript",
             "/Applications/Wolfram Engine.app/Contents/MacOS/wolframscript",
             "C:/Program Files/Wolfram Research/WolframScript/wolframscript.exe",
             "C:/Program Files/Wolfram Research/*/*/wolframscript.exe"]
    for g in globs:
        cands += sorted(Path(x) for x in _glob(g))
    cands += sorted(Path(x) for x in _glob(str(home / "Wolfram*/*/Executables/wolframscript")))
    return _unique(c for c in cands if c.is_file())


def find_wolframscript():
    """The first ``wolframscript`` of ``wolframscript_candidates`` (on the PATH or in the usual places, such as inside
    Mathematica.app on macOS), or None. ``HEPMATE_NO_DETECT`` turns the search off (the tests set it, so that a
    real Mathematica of the computer is never picked)."""
    if os.environ.get("HEPMATE_NO_DETECT"):
        return None
    found = wolframscript_candidates()
    return found[0] if found else None


def mathematica_app_dirs(home=None):
    """The ``Applications`` folders of Mathematica/Wolfram where packages such as SARAH are often kept."""
    home = Path(home or Path.home())
    appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    dirs = [home / ".Mathematica" / "Applications", home / ".Wolfram" / "Applications",
            home / "Library" / "Mathematica" / "Applications", home / "Library" / "Wolfram" / "Applications",
            appdata / "Mathematica" / "Applications", appdata / "Wolfram" / "Applications"]
    return [d for d in dirs if d.is_dir()]


def _glob(pattern):
    import glob
    try:
        return glob.glob(pattern)
    except (OSError, ValueError):
        return []


def _unique(paths):
    out, seen = [], set()
    for p in paths:
        try:
            key = os.path.realpath(p)
        except OSError:
            key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(Path(p))
    return out


def find_folders(bases, exclude=(), depth=SEARCH_DEPTH, seconds=SEARCH_SECONDS, max_dirs=SEARCH_MAX_DIRS):
    """Folders under ``bases`` whose name matches a program and that have its markers: {key: [paths]}. Walks at most
    ``depth`` levels, skips hidden folders, ``SKIP_DIRS``, old copies (``.old-``, ``.backup-``) and ``exclude``
    (e.g. the work folder, whose copies are already known), and stops after ``seconds`` or ``max_dirs`` folders."""
    patterns = [(p["key"], re.compile(p["names"], re.I)) for p in PROGRAMS if p["names"]]
    exclude = {os.path.realpath(e) for e in exclude}
    found = {k: [] for k, _ in patterns}
    start, visited = time.monotonic(), 0
    queue = [(Path(b), 0) for b in bases if Path(b).is_dir()]
    while queue:
        folder, level = queue.pop(0)
        if time.monotonic() - start > seconds or visited > max_dirs:
            break
        visited += 1
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            name = e.name
            if name.startswith(".") or name in SKIP_DIRS or ".old-" in name or ".backup-" in name:
                continue
            try:
                if not e.is_dir():
                    continue
            except OSError:
                continue
            path = Path(e.path)
            if os.path.realpath(path) in exclude:
                continue
            hit = False
            for key, rx in patterns:
                if rx.search(name) and check_path(key, str(path)) is None:
                    found[key].append(path)
                    hit = True
            if not hit and level + 1 < depth:
                queue.append((path, level + 1))
    return {k: _unique(v) for k, v in found.items()}


def python_candidates(home=None, path_env=None, system=True):
    """Python interpreters that may have flavio: the PATH, this one, and conda or virtual environments."""
    home = Path(home or Path.home())
    names = ["python3", "python"] + [f"python3.{n}" for n in range(8, 15)]
    cands = []
    for n in names:
        cands += _which(n, path_env)
    if system:
        cands.append(Path(sys.executable))
    for base in ("miniconda3", "anaconda3", "miniforge3", "mambaforge", ".conda"):
        cands += [Path(x) for x in _glob(str(home / base / "bin" / "python"))]
        cands += sorted(Path(x) for x in _glob(str(home / base / "envs" / "*" / "bin" / "python")))
        cands += sorted(Path(x) for x in _glob(str(home / base / "envs" / "*" / "python.exe")))
    for base in (".virtualenvs", "venvs", ".venvs", "envs"):
        cands += sorted(Path(x) for x in _glob(str(home / base / "*" / "bin" / "python")))
    return _unique(c for c in cands if c.is_file())[:16]


def has_flavio(python, timeout=15):
    """True if ``python`` can import flavio and wilson (found without importing them: fast)."""
    code = "import importlib.util as u; print(bool(u.find_spec('flavio')) and bool(u.find_spec('wilson')))"
    try:
        p = subprocess.run([str(python), "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return p.returncode == 0 and p.stdout.strip().endswith("True")


def detect(root=None, home=None, path_env=None, extra_bases=None, seconds=SEARCH_SECONDS, system=True):
    """Installations found on this computer: {key: [paths]} for every program of ``PROGRAMS`` (may be empty).
    ``system=False`` (tests) looks only at ``home``, ``path_env`` and ``extra_bases``."""
    home = Path(home or Path.home())
    out = {p["key"]: [] for p in PROGRAMS}
    out["mathematica"] = wolframscript_candidates(home, path_env, system)
    mg = _which("mg5_aMC", path_env)
    bases = mathematica_app_dirs(home) + [home] + [Path(b) for b in (extra_bases if extra_bases is not None
                                                                     else ["/opt", "/usr/local"])]
    exclude = [root] if root else []
    folders = find_folders(bases, exclude=exclude, seconds=seconds)
    for key, paths in folders.items():
        out[key] = paths
    if mg:
        out["madgraph"] = _unique([mg[0].resolve().parent.parent] + out["madgraph"])
        out["madgraph"] = [p for p in out["madgraph"] if check_path("madgraph", str(p)) is None]
    out["flavio"] = [p for p in python_candidates(home, path_env, system) if has_flavio(p)]
    return out


def suggestions(found, rows):
    """{key: [paths]} of the detected installations of the programs that are not working yet."""
    ok = {r["key"] for r in rows if r["status"] == "ok"}
    return {k: [str(p) for p in v] for k, v in found.items() if k not in ok and v}


# ----------------------------------------------------------------------------- language models
# preset -> name of the service in assistant.yaml, label, where to get a key, and the models to propose first
CARDS = {
    "anthropic": {"name": "claude", "label": "Claude (Anthropic)", "key_url": "https://platform.claude.com/settings/keys",
                  "prefer": ["sonnet", "opus"],
                  "note": "Paid per use with a key of the Claude Console (separate from a claude.ai subscription)."},
    "openai": {"name": "openai", "label": "OpenAI", "key_url": "https://platform.openai.com/api-keys",
               "prefer": [], "note": "Paid per use with a key of the OpenAI platform."},
    "gemini": {"name": "gemini", "label": "Google Gemini", "key_url": "https://aistudio.google.com/apikey",
               "prefer": ["flash"], "note": "Has a free tier."},
    "local": {"name": "local", "label": "", "key_url": "https://ollama.com/download", "prefer": [],
              "note": "Runs on this computer: nothing leaves it and no key is needed, but a laptop without a "
                      "graphics card is slow (minutes per answer)."},
}
LOCAL_PRESETS = ("ollama", "lmstudio")


def card_label(card):
    return t("A model on this computer (Ollama, LM Studio)") if card == "local" else CARDS[card]["label"]


def card_text(card):
    """Markdown under the card: what it costs and where to get a key (or a local server)."""
    from .session import gemini_note
    c = CARDS[card]
    text = t(c["note"])
    if card == "gemini":
        text += " " + gemini_note()
    if card == "local":
        text += " " + t("Install [Ollama]({0}) or [LM Studio](https://lmstudio.ai), download a model in it (for "
                        "example `ollama pull qwen3:14b`), then press «Look for local servers».", c["key_url"])
    else:
        text += " " + t("Get a key at [{0}]({0}), paste it below and press «Test».", c["key_url"])
    return text


def preferred_model(card, models):
    """The model of a server list to propose: the first one containing a preferred word, else the first one."""
    for word in CARDS.get(card, {}).get("prefer", []):
        for m in models:
            if word in m.lower():
                return m
    return models[0] if models else None


def local_servers(timeout=1.5):
    """Local servers that answer: [(preset, base URL, [models])]. Asks only 127.0.0.1/localhost."""
    from .providers import PRESETS, Provider
    out = []
    for preset in LOCAL_PRESETS:
        url = PRESETS[preset][0]
        try:
            models = Provider(url, "-", timeout=timeout, retries=0).list_models()
        except Exception:
            continue
        out.append((preset, url, [m for m in models if m]))
    return out


# ----------------------------------------------------------------------------- example models
HIDDEN_EXAMPLES = {"scotogenic_bad.yaml", "sm_noec.yaml"}       # made for the tests
FIRST_EXAMPLE = "scotogenic.yaml"


def examples():
    """[(file name, title)] of the example models shipped with HEPmate, the Scotogenic first."""
    from .. import resources
    folder = resources.path("examples")
    out = []
    for f in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        if f.name in HIDDEN_EXAMPLES:
            continue
        title = ""
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                m = re.match(r"name:\s*(.+)", line)
                if m:
                    title = m.group(1).strip().strip("\"'")
                    break
        except OSError:
            pass
        if not title and f.name == "scoto_triplet.yaml":
            title = "Scotogenic model with a fermion triplet"
        out.append((f.name, title or f.stem))
    out.sort(key=lambda x: (x[0] != FIRST_EXAMPLE, x[0]))
    return out


def copy_examples(root, names):
    """Copy example models to ``models/`` (an existing file is never replaced). Returns (copied, skipped)."""
    from .. import resources
    from ..workspace import models_dir
    folder = resources.path("examples")
    dest = models_dir(root)
    dest.mkdir(parents=True, exist_ok=True)
    known = {n for n, _ in examples()}
    copied, skipped = [], []
    for n in names:
        if n not in known:
            continue
        target = dest / n
        if target.exists():
            skipped.append(n)
            continue
        shutil.copyfile(folder / n, target)
        copied.append(n)
    return copied, skipped


# ----------------------------------------------------------------------------- summary
def summary(root, llm_name, rows):
    """Markdown summary of the last step."""
    from .session import model_files
    files = model_files(root)
    ok = sum(r["status"] == "ok" for r in rows)
    lines = [("✓ " + t("Language model: {0}", llm_name)) if llm_name else
             ("– " + t("No language model yet: add one in step 2 or later in the sidebar.")),
             ("✓" if ok else "–") + " " + t("Physics programs: {0} of {1} ready.", ok, len(rows)) +
             ("" if ok == len(rows) else " " + t(NO_PROGRAMS_NEEDED)),
             ("✓ " + t("Models in models/: {0}", ", ".join(Path(f).name for f in files))) if files else
             ("– " + t("No models in models/ yet."))]
    return "\n\n".join(lines)


def first_messages(model_file):
    """Messages proposed to start with (translated), about the given model file if any."""
    if model_file:
        return [t("Run the checks of {0} and summarise them.", model_file),
                t("Show the Lagrangian of {0} and the table of charges of all its fields.", model_file),
                t("Which physics programs do I need to compute the relic density of {0}, and which are missing?",
                  model_file)]
    return [t("Help me write the YAML file of a model."), t("What can HEPmate do?")]
