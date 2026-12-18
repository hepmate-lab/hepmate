"""``hepmate doctor``: is every program of the chain installed, configured and working?

Each check returns a dict ``{"name", "status", "version", "detail", "fix"}`` with status
``ok`` (works), ``missing`` (configured but not usable), ``unconfigured`` (not set up in the
workspace, which is fine if that step is not needed) or ``warning``. ``fix`` is the command that sets it up or
repairs it (``<...>`` marks what the user fills in), or "" when there is nothing to do or no single command: for a
program that is not set up, ``hepmate get <program>`` (downloads it, step D3); for one that is set up but broken,
``hepmate init <folder> --<program>-src <...>``. Version
probes read a few text files of the tool; none of them runs a heavy calculation.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml
from .i18n import t as tr


def _res(name, status, version="", detail=""):
    return {"name": name, "status": status, "version": version or "", "detail": detail, "fix": ""}


# check name -> option of `hepmate init` that sets it up, and what the user gives it
INIT_OPTION = {"Mathematica / wolframscript": ("--wolframscript", "<wolframscript>"),
               "SARAH": ("--sarah-src", "<SARAH folder>"), "SPheno": ("--spheno-src", "<SPheno folder>"),
               "micrOMEGAs": ("--micromegas-src", "<micrOMEGAs folder>"),
               "MadGraph5_aMC@NLO": ("--madgraph-src", "<MadGraph folder>"),
               "Matchete": ("--matchete-src", "<Matchete folder>"), "DsixTools": ("--dsixtools-src", "<DsixTools folder>"),
               "flavio + wilson": ("--flavio-python", "<python with flavio>"),
               "HiggsTools": ("--higgstools-src", "<folder with hbdataset/ and hsdataset/>"),
               "Z'-explorer": ("--zprime-src", "<Z'-explorer folder>"),
               "Sym2Int": ("--sym2int-src", "<Sym2Int folder>")}


# check name -> program of `hepmate get` (step D3) for the rows that are not set up yet
GET_KEY = {"SARAH": "sarah", "SPheno": "spheno", "micrOMEGAs": "micromegas", "MadGraph5_aMC@NLO": "madgraph",
           "Matchete": "matchete", "DsixTools": "dsixtools", "flavio + wilson": "flavio", "HiggsTools": "higgstools",
           "Z'-explorer": "zprime", "Sym2Int": "sym2int"}


def _cli():
    """How the user starts HEPmate (``hepmate`` installed, ``python -m hepmate`` from a checkout)."""
    from .i18n import command
    return command()


def add_fixes(results, ws):
    """Fill ``fix`` of every result that is not ok with the command that sets it up (``hepmate init <folder>
    --<option> <...>`` for the programs of the work folder)."""
    import shlex
    cli = _cli()
    root = shlex.quote(str(ws.root)) if ws is not None else "<folder>"
    for r in results:
        if r["status"] == "ok":
            continue
        if r["name"] in GET_KEY and r["status"] == "unconfigured":
            r["fix"] = f"{cli} get {GET_KEY[r['name']]}"          # downloads it (asks the version first)
        elif r["name"] in INIT_OPTION:
            opt, what = INIT_OPTION[r["name"]]
            if r.get("found"):
                what = shlex.quote(r["found"])
            r["fix"] = f"{cli} init {root} {opt} {what}"
        elif r["name"] == "smelli" and ws is not None and ws.flavio_python:
            r["fix"] = f"{shlex.quote(str(ws.flavio_python))} -m pip install smelli"
        elif r["name"] == "workspace":
            r["fix"] = f"{cli} install"
        elif r["status"] == "warning" and "migrate" in r["detail"]:
            r["fix"] = f"{cli} migrate"
    return results


def grep_version(path, patterns):
    """First capture group of the first pattern that matches the text of ``path``, else ''."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return ""


def dir_version(path):
    """Version number in a folder name such as micromegas_5.3.41 or MG5_aMC_v3_4_2."""
    m = re.search(r"(\d+(?:[._]\d+){1,3})", Path(path).name)
    return m.group(1).replace("_", ".") if m else ""


def _wolfram(cmd, timeout=90):
    exe = shutil.which(str(cmd)) or (str(cmd) if Path(str(cmd)).is_file() else None)
    if not exe:
        r = _res("Mathematica / wolframscript", "missing", detail=tr("'{0}' not found", cmd))
        from .agent.firstrun import find_wolframscript            # e.g. inside Mathematica.app on macOS
        found = find_wolframscript()
        if found:
            r["detail"] = tr("'{0}' not found; there is one at {1}", cmd, found)
            r["found"] = str(found)
        return r
    try:
        p = subprocess.run([exe, "-code", "Print[$Version]"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return _res("Mathematica / wolframscript", "missing", detail=tr("no response in {0} s (license?)", timeout))
    out = p.stdout.strip()
    if p.returncode != 0 or not out:
        return _res("Mathematica / wolframscript", "missing", detail=(p.stderr or out or "error").strip()[:200])
    m = re.match(r"(\d+(?:\.\d+)*)", out)
    return _res("Mathematica / wolframscript", "ok", m.group(1) if m else out)


def _folder_tool(name, path, markers, version_files, patterns, hint):
    if path is None:
        return _res(name, "unconfigured", detail=hint)
    path = Path(path)
    if not path.is_dir():
        return _res(name, "missing", detail=tr("{0} does not exist", path))
    absent = [m for m in markers if not (path / m).exists()]
    if absent:
        return _res(name, "missing", detail=tr("{0} missing in {1}", ', '.join(absent), path))
    ver = ""
    for f in version_files:
        ver = ver or grep_version(path / f, patterns)
    return _res(name, "ok", ver or dir_version(path) or "?")


def _spheno_version(path):
    """SPheno keeps its number in src/Control.F90 as ``version="v4.0.5"``."""
    src = Path(path) / "src"
    files = sorted(src.glob("Control.[fF]90")) + sorted(src.glob("*.[fF]90")) if src.is_dir() else []
    for f in files:
        v = grep_version(f, [r'(?i)\bversion\s*=\s*"v?(\d+\.\d+\.\d+)"'])
        if v:
            return v
    return ""


COPY_KEY = {"SARAH": "sarah", "SPheno": "spheno", "micrOMEGAs": "micromegas", "MadGraph5_aMC@NLO": "madgraph",
            "Matchete": "matchete", "DsixTools": "dsixtools"}


def _downloaded_version(ws, name):
    """The release chosen in ``hepmate get`` when the copy in the work folder was made from a downloaded program
    (step D3), else "": it wins over the program's own files, which are not always updated for a release."""
    key = COPY_KEY.get(name)
    if not key or ws is None:
        return ""
    try:
        cfg = yaml.safe_load((Path(ws.root) / "workspace.yaml").read_text(encoding="utf-8")) or {}
        from .programs import version_of_copy
        return version_of_copy(key, (cfg.get("copied_from") or {}).get(key, ""))
    except (OSError, yaml.YAMLError, ValueError):
        return ""


def _copied_from_version(ws, key):
    """Version in the name of the folder the tool was copied from (micromegas_5.3.41, MG5_aMC_v3_4_2...). A copy made
    from the copy of another work folder (``<folder>/tools/micromegas``, no version in its name) takes the version
    that folder records for it, up to three folders back (seen on 6 Dec 2026: a work folder made from the user's
    reported 5.3.36, the last entry of micrOMEGAs' own ``history``, instead of 5.3.41)."""
    root = Path(ws.root)
    for _ in range(4):
        try:
            cfg = yaml.safe_load((root / "workspace.yaml").read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return ""
        src = str((cfg.get("copied_from") or {}).get(key, ""))
        v = dir_version(src)
        if v or not src:
            return v
        p = Path(src)
        if p.parent.name != "tools" or not (p.parent.parent / "workspace.yaml").is_file() or \
                p.parent.parent.resolve() == root.resolve():
            return ""
        root = p.parent.parent
    return ""


def _python_deps(python):
    """Versions of flavio, wilson and smelli in another interpreter (smelli is optional)."""
    code = ("import json,importlib\nout={}\nfor m in ('flavio','wilson','smelli'):\n"
            "    try: out[m]=importlib.import_module(m).__version__\n"
            "    except Exception as e: out[m]=None\nprint(json.dumps(out))")
    try:
        p = subprocess.run([python, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1]), ""
    except (ValueError, IndexError):
        return None, (p.stderr or p.stdout).strip()[:200]


def higgstools_version(python, ttl=60):
    """Version of HiggsTools installed for ``python`` (its metadata, without importing it), or '' if it is not
    there or that Python cannot be run. Cached for ``ttl`` seconds."""
    key = ("higgstools", str(python))
    hit = _PY_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    code = ("try:\n    from importlib.metadata import version\nexcept ImportError:\n"
            "    from importlib_metadata import version\nimport importlib.util\nv=''\n"
            "if importlib.util.find_spec('Higgs') is not None:\n"
            "    for d in ('Higgs','higgstools','HiggsTools'):\n"
            "        try:\n            v=version(d); break\n        except Exception: pass\n"
            "    v=v or '?'\nprint(v)")
    try:
        p = subprocess.run([str(python), "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        v = p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else ""
    except (OSError, subprocess.TimeoutExpired, IndexError):
        v = ""
    _PY_CACHE[key] = (time.monotonic(), v)
    return v


def higgstools_import_problem(python, timeout=120):
    """None if ``python`` imports HiggsTools with its compiled part (Higgs.predictions, Higgs.bounds and
    Higgs.signals need the extension Higgs._Higgs), else the error (its last line). A package that is installed but
    lacks the extension passes higgstools_version() and fails here (beta test, 7 Dec 2026)."""
    code = "import Higgs.predictions, Higgs.bounds, Higgs.signals"
    try:
        p = subprocess.run([str(python), "-c", code], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if p.returncode == 0:
        return None
    lines = [x for x in (p.stderr or p.stdout or "").splitlines() if x.strip()]
    return lines[-1].strip() if lines else tr("code {0}", p.returncode)


def _higgstools(ws, deep=True):
    """The HiggsTools row: the Python with the package and the copies of the two datasets."""
    if not ws.higgstools:
        return _res("HiggsTools", "unconfigured", detail="init ... --higgstools-src")
    from .workspace import higgstools_dataset_versions
    folder = Path(ws.higgstools)
    lacking = [d for d in ("hbdataset", "hsdataset") if not (folder / d).is_dir()]
    if lacking:
        return _res("HiggsTools", "missing", detail=tr("no {0} in {1}", " / ".join(lacking), folder))
    v = higgstools_version(ws.higgstools_python) if ws.higgstools_python else ""
    if not v:
        return _res("HiggsTools", "missing",
                    detail=tr("HiggsTools cannot be imported with {0} (import Higgs)", ws.higgstools_python or "-"))
    dv = higgstools_dataset_versions(folder)
    extra = ", ".join(f"{k[:2].upper()} {dv[k]}" for k in ("hbdataset", "hsdataset") if dv.get(k))
    if deep:
        problem = higgstools_import_problem(ws.higgstools_python)
        if problem:
            return _res("HiggsTools", "missing", v, tr("installed but it cannot be imported ({0}): its compiled part is "
                                                       "missing; rebuild it with 'hepmate get higgstools --force'", problem))
    return _res("HiggsTools", "ok", v + (f" ({extra})" if extra else ""))


def _sym2int(ws):
    """The Sym2Int row: the copies of Sym2Int and GroupMath in tools/Sym2Int."""
    from .steps import sym2int as si
    r = _folder_tool("Sym2Int", ws.sym2int, list(si.MARKERS), [], [], "init ... --sym2int-src")
    if r["status"] == "ok":
        r["version"] = si.version(ws.sym2int) or "?"
    return r


def _zprime(ws):
    """The Z'-explorer row: the copy in tools/Zprime and its compiled program."""
    from .steps import zprime as zp
    r = _folder_tool("Z'-explorer", ws.zprime, list(zp.MARKERS), [], [], "init ... --zprime-src")
    if r["status"] != "ok":
        return r
    if not (Path(ws.zprime) / zp.PROGRAM).is_file():
        return _res("Z'-explorer", "missing", detail=tr("{0} is not compiled (no {1})", ws.zprime, zp.PROGRAM))
    r["version"] = zp.version(ws.zprime) or "?"
    return r


# ----------------------------------------------------------------------------- versions only (hepmate status, all)
_PY_CACHE = {}


def python_versions(python, ttl=60):
    """Versions of flavio, wilson and smelli installed for ``python`` (from their metadata, without importing them:
    fast), cached for ``ttl`` seconds; {} if that Python cannot be run."""
    hit = _PY_CACHE.get(str(python))
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    code = ("import json\ntry:\n    from importlib.metadata import version\nexcept ImportError:\n"
            "    from importlib_metadata import version\nout={}\nfor m in ('flavio','wilson','smelli'):\n"
            "    try: out[m]=version(m)\n    except Exception: pass\nprint(json.dumps(out))")
    try:
        p = subprocess.run([str(python), "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        out = {}
    _PY_CACHE[str(python)] = (time.monotonic(), out)
    return out


def program_versions(ws, names):
    """{name: version} of the programs ``names`` (SARAH, SPheno, micrOMEGAs, MadGraph5_aMC@NLO, Matchete,
    DsixTools, flavio, wilson, smelli) as installed in the work folder now; programs not set up, or whose version
    cannot be read, are left out. Cheap: a few small files and, for the Python ones, one short subprocess (cached).
    Mathematica itself is not probed (it takes seconds)."""
    out = {}
    if ws is None:
        return out
    for n in names:
        v = ""
        if n == "SARAH" and ws.sarah:
            v = _folder_tool("SARAH", ws.sarah, ["SARAH.m"], ["SARAH.m"],
                             [r'SA`Version\s*=\s*"([^"]+)"', r'Version\s*=\s*"(\d+\.\d+[\d.]*)"'], "")["version"]
        elif n == "SPheno" and ws.spheno and Path(ws.spheno).is_dir():
            v = _spheno_version(ws.spheno) or dir_version(ws.spheno)
        elif n == "micrOMEGAs" and ws.micromegas and Path(ws.micromegas).is_dir():
            v = _copied_from_version(ws, "micromegas") or grep_version(Path(ws.micromegas) / "history",
                                                                        [r"Version\s+(\d+\.\d+\.\d+)"])
        elif n == "MadGraph5_aMC@NLO" and ws.madgraph:
            v = grep_version(Path(ws.madgraph) / "VERSION", [r"version\s*=\s*(\d+\.\d+[\d.]*)"])
        elif n == "Matchete" and ws.matchete:
            v = grep_version(Path(ws.matchete) / "version", [r"^\s*(\d+\.\d+\.\d+)\s*$"]) or \
                grep_version(Path(ws.matchete) / "PacletInfo.wl", [r'"Version"\s*->\s*"([^"]+)"'])
        elif n == "DsixTools" and ws.dsixtools:
            v = grep_version(Path(ws.dsixtools) / "PacletInfo.m", [r'Version\s*(?:->|=)\s*"([^"]+)"'])
        elif n in ("flavio", "wilson", "smelli") and ws.flavio_python:
            v = python_versions(ws.flavio_python).get(n, "")
        elif n == "HiggsTools" and ws.higgstools and ws.higgstools_python:
            from .workspace import higgstools_dataset_versions
            v = higgstools_version(ws.higgstools_python)
            dv = higgstools_dataset_versions(ws.higgstools)
            if v and v != "?" and dv:
                v += " (" + ", ".join(f"{k[:2].upper()} {dv[k]}" for k in ("hbdataset", "hsdataset") if dv.get(k)) + ")"
        elif n == "Sym2Int" and ws.sym2int:
            from .steps.sym2int import version as sym2int_version
            v = sym2int_version(ws.sym2int)
        elif n == "Z'-explorer" and ws.zprime:
            from .steps.zprime import version as zprime_version
            v = zprime_version(ws.zprime)
        if v and n in COPY_KEY:
            v = _downloaded_version(ws, n) or v
        if v and v != "?":
            out[n] = v
    return out


def collect(ws=None, deep=True):
    """List of check results for the configured workspace (or only the Python parts without one)."""
    out = []
    out.append(_res("OS", "ok", os_version()))
    out.append(_res("Python", "ok", ".".join(map(str, sys.version_info[:3]))))
    sysrow = system_row()
    if sysrow:
        out.append(sysrow)
    for mod in ("yaml", "sympy", "numpy", "scipy", "matplotlib"):
        try:
            m = __import__(mod)
            out.append(_res(f"python:{mod}", "ok", getattr(m, "__version__", "?")))
        except ImportError:
            out.append(_res(f"python:{mod}", "missing" if mod not in ("numpy", "scipy", "matplotlib") else "unconfigured",
                            detail="pip install " + ("pyyaml" if mod == "yaml" else mod)))
    out.append(gradio_row())
    out.append(_res("pdflatex", "ok" if shutil.which("pdflatex") else "unconfigured",
                    detail="" if shutil.which("pdflatex") else tr("only needed for --pdf")))
    if ws is None:
        out.append(_res("workspace", "unconfigured",
                        detail=tr("no workspace.yaml: create one with 'hepmate install' or 'hepmate init <folder>'")))
        return add_fixes(out, None)
    from .migrate import pending
    from .workspace import LAYOUT
    mig = pending(ws.root)
    if mig["moves"] or mig["problems"] or (mig["layout"] or 1) < LAYOUT:
        out.append(_res(tr("work folder layout"), "warning", str(mig["layout"] or 1),
                        tr("older than this HEPmate ({0}): run 'hepmate migrate'", LAYOUT)))
    out.append(_wolfram(ws.wolframscript) if deep else _res("Mathematica / wolframscript", "unconfigured",
                                                            detail=tr("skipped (--quick)")))
    out.append(_folder_tool("SARAH", ws.sarah, ["SARAH.m"], ["SARAH.m"],
                            [r'SA`Version\s*=\s*"([^"]+)"', r'Version\s*=\s*"(\d+\.\d+[\d.]*)"'], "init ... --sarah-src"))
    r = _folder_tool("SPheno", ws.spheno, ["src"], [], [], "init ... --spheno-src")
    if r["status"] == "ok":
        r["version"] = _spheno_version(ws.spheno) or r["version"]
    out.append(r)
    r = _folder_tool("micrOMEGAs", ws.micromegas, ["include"], ["history"], [r"Version\s+(\d+\.\d+\.\d+)"],
                     "init ... --micromegas-src")
    if r["status"] == "ok":              # the folder name is more reliable than the 'history' file
        r["version"] = _copied_from_version(ws, "micromegas") or r["version"]
        from .steps.micromegas import core_problem
        problem = core_problem(ws.micromegas)          # a source tree whose build failed is not usable
        if problem:
            r["status"], r["detail"] = "missing", problem
    out.append(r)
    out.append(_folder_tool("MadGraph5_aMC@NLO", ws.madgraph, ["bin/mg5_aMC"], ["VERSION"],
                            [r"version\s*=\s*(\d+\.\d+[\d.]*)"], "init ... --madgraph-src"))
    # Matchete's own 'version' file is the reference (PacletInfo.wl is not kept up to date)
    out.append(_folder_tool("Matchete", ws.matchete, ["Kernel"], ["version", "PacletInfo.wl"],
                            [r"^\s*(\d+\.\d+\.\d+)\s*$", r'"Version"\s*->\s*"([^"]+)"'], "init ... --matchete-src"))
    out.append(_folder_tool("DsixTools", ws.dsixtools, ["DsixTools.m"], ["PacletInfo.m", "DsixTools.m"],
                            [r'Version\s*(?:->|=)\s*"([^"]+)"', r"DsixTools\s*v?(\d+\.\d+[\d.]*)"],
                            "init ... --dsixtools-src"))
    for r in out:                         # a downloaded release names itself (hepmate get, step D3)
        if r["name"] in COPY_KEY and r["status"] == "ok":
            r["version"] = _downloaded_version(ws, r["name"]) or r["version"]
    if not ws.flavio_python:
        for n in ("flavio + wilson", "smelli"):
            out.append(_res(n, "unconfigured", detail="init ... --flavio-python <python>"))
    else:
        v, err = _python_deps(ws.flavio_python)
        if v is None:
            out.append(_res("flavio + wilson", "missing", detail=tr("could not run {0}: {1}", ws.flavio_python, err)))
            out.append(_res("smelli", "unconfigured"))
        else:
            ok = v.get("flavio") and v.get("wilson")
            out.append(_res("flavio + wilson", "ok" if ok else "missing",
                            f"flavio {v.get('flavio')}, wilson {v.get('wilson')}" if ok else "",
                            "" if ok else tr("flavio or wilson missing in that Python")))
            out.append(_res("smelli", "ok" if v.get("smelli") else "unconfigured", v.get("smelli") or "",
                            "" if v.get("smelli") else tr("pip install smelli (for the smelli step)")))
    out.append(_higgstools(ws, deep))
    out.append(_zprime(ws))
    out.append(_sym2int(ws))
    return add_fixes(out, ws)


def save_versions(ws, results):
    """Record the versions found in workspace.yaml (key ``versions``)."""
    cfg_file = Path(ws.root) / "workspace.yaml"
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["versions"] = {r["name"]: r["version"] for r in results
                       if r["status"] == "ok" and r["version"] and r["version"] != "?"}
    cfg["versions_checked"] = datetime.now().isoformat(timespec="seconds")
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")


def os_version():
    """The operating system and its version, as reported in the supported versions of docs/install.md: the
    PRETTY_NAME of /etc/os-release on Linux (Ubuntu 22.04.5 LTS), macOS and its version, Windows and its release."""
    import platform
    system = platform.system()
    if system == "Linux":
        try:
            for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
        return "Linux " + platform.release()
    if system == "Darwin":
        return ("macOS " + platform.mac_ver()[0]).strip()
    if system == "Windows":
        return f"Windows {platform.release()} ({platform.version()})"
    return f"{system} {platform.release()}".strip()


def gradio_row():
    """Gradio, which only the app (hepmate ui) needs: its version from the package metadata, without importing it
    (an import of Gradio takes seconds and starts its analytics). The app needs Gradio 6."""
    from importlib import metadata
    try:
        v = metadata.version("gradio")
    except metadata.PackageNotFoundError:
        return _res("Gradio", "unconfigured", detail=tr("only for the app (hepmate ui): {0}",
                                                         "hepmate install --for ui"))
    major = v.split(".")[0]
    if major != "6":
        return _res("Gradio", "warning", v, tr("the app (hepmate ui) needs Gradio 6: {0}",
                                              'pip install "gradio>=6,<7"'))
    return _res("Gradio", "ok", v)


def system_row():
    """A row for Windows (HEPmate runs inside WSL there; decision of the user, 8 Dec 2026), or None elsewhere."""
    from .system import in_wsl, wsl_distro, windows_home
    if os.name == "nt":
        return _res("Windows", "warning", "", tr("on Windows HEPmate runs inside WSL (Ubuntu): SPheno, micrOMEGAs, "
                                                 "MadGraph, Z'-explorer and HiggsTools need its compilers; "
                                                 "install it there (docs/windows.md)"))
    if not in_wsl():
        return None
    home = windows_home()
    if home is None:
        return _res("WSL", "warning", wsl_distro() or "",
                    tr("Windows cannot be reached from WSL: the app will not open your Windows browser and the "
                       "Windows Downloads folder is not searched (docs/windows.md)"))
    return _res("WSL", "ok", wsl_distro() or "", tr("Windows Downloads folder: {0}", home / "Downloads"))


def worst(results):
    """0 if nothing configured is broken, 1 otherwise."""
    return 1 if any(r["status"] == "missing" for r in results) else 0
