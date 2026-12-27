import argparse
import re
import json
import shutil
import sys
import time
from fractions import Fraction
from pathlib import Path

from . import load_model, run_all, render_markdown
from .childenv import restore_user_path
from .i18n import t


def _default(o):
    if isinstance(o, Fraction):
        return str(o)
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
    except ImportError:
        pass
    return str(o)


def _workspace(a):
    """Workspace given with --workspace, or found from the current folder upwards."""
    from .workspace import find_workspace, load_workspace
    if getattr(a, "workspace", None):
        return load_workspace(a.workspace)
    return find_workspace()


def _values(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit(t("--set expects name=value, not '{0}'", it))
        k, v = it.split("=", 1)
        out[k.strip()] = float(v)
    return out


def _fail(msg, code):
    print(msg, file=sys.stderr)
    return code


def _rel(path, ws=None):
    """Path relative to the working folder when it lies inside it (shorter and easier to read)."""
    if path is None:
        return ""
    p = Path(path).resolve()
    if ws is not None:
        try:
            return p.relative_to(Path(ws.root).resolve()).as_posix()
        except ValueError:
            pass
    return str(p)


def _pad(text, width):
    """Left-justify ``text`` to ``width`` terminal columns (CJK characters take two)."""
    import unicodedata
    w = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(width - w, 0)


def _row(label, ok, seconds=None, note=""):
    mark = {True: "✓", False: "✗", None: "–"}[ok]
    tm = f"{seconds:>4d} s" if isinstance(seconds, int) else "      "
    print(f"  {_pad(label, 24)}{mark}  {tm}" + (f"   {note}" if note else ""))


def _show(lines, limit=10, indent="      "):
    for ln in lines[:limit]:
        print(indent + ln)
    if len(lines) > limit:
        print(indent + t("... ({0} more in the log)", len(lines) - limit))


# ----------------------------------------------------------------------------- init
def _cli():
    """How the user starts HEPmate (``hepmate`` installed, ``python -m hepmate`` from a checkout)."""
    from .i18n import command
    return command()


def _no_tool(ws, program, option):
    return _fail(t("The work folder has no {0}. Add it with:\n  {1} init {2} --{3} <your {0}>",
                   program, _cli(), ws.root, option), 2)


def mo_flags():
    from .steps.micromegas import OLD_C_FLAGS
    return OLD_C_FLAGS


def init_main(argv):
    from .workspace import init_workspace, add_micromegas, add_madgraph, add_matchete, add_dsixtools, set_flavio_python, CONFIG
    ap = argparse.ArgumentParser(
        prog="hepmate init",
        description=t("Creates a work folder (models/, results/, exchange/, tools/) with private copies of the programs you name; from then on nothing is written outside it. All programs are optional and can be added later: on an existing work folder, adds the tools you name."))
    ap.add_argument("folder", help=t("work folder (e.g. .. for the folder that contains hepmate/)"))
    ap.add_argument("--sarah-src", help=t("your SARAH installation (only read, to copy it)"))
    ap.add_argument("--spheno-src", help=t("your SPheno installation (only read, to copy it)"))
    ap.add_argument("--micromegas-src", help=t("your micrOMEGAs installation (copied, and the copy is recompiled)"))
    ap.add_argument("--madgraph-src", help=t("your MadGraph5_aMC@NLO installation (copied, without the process folders)"))
    ap.add_argument("--matchete-src", help=t("your Matchete installation (copied; 'matchete' loads the copy)"))
    ap.add_argument("--dsixtools-src", help=t("your DsixTools installation, Mathematica version (copied; 'dsixtools' uses the copy)"))
    ap.add_argument("--flavio-python", help=t("the python that has flavio and wilson (it is run, not copied), e.g. /usr/bin/python3"))
    ap.add_argument("--higgstools-src",
                    help=t("a HiggsTools folder with hbdataset/ and hsdataset/ (the datasets are copied) and, if it "
                           "has one, the virtual environment venv/ with HiggsTools"))
    ap.add_argument("--higgstools-python", help=t("the python that has HiggsTools (it is run, not copied; def.: "
                                                  "venv/ inside --higgstools-src)"))
    ap.add_argument("--zprime-src", help=t("your Z'-explorer (the clone of its repository, or its folder with lib/ and "
                                           "cards/; copied, and the copy is compiled)"))
    ap.add_argument("--sym2int-src", help=t("your Sym2Int (the folder with Sym2Int.m; GroupMath is taken from "
                                            "the folder GroupMath next to it; both copied)"))
    ap.add_argument("--wolframscript", help=t("path to wolframscript (it is run, not copied)"))
    ap.add_argument("--make", default="make", help=t("the make program (def.: make)"))
    ap.add_argument("--force", action="store_true",
                    help=t("redo the copies if they already exist (the old ones are renamed, not deleted)"))
    a = ap.parse_args(argv)
    try:
        rep = init_workspace(a.folder, a.sarah_src, a.spheno_src, a.wolframscript, a.force)
    except (FileExistsError, FileNotFoundError) as e:
        return _fail(str(e), 3)
    if rep["created"]:
        print(t("Work folder ready at"), rep["root"])
        print("  models/, results/, exchange/, tools/, workspace.yaml")
    if a.sarah_src:
        print(t("SARAH → tools/SARAH (copy)"))
    if a.spheno_src:
        print(t("SPheno → tools/SPheno (copy)"))
    for r in rep["renamed"]:
        print(t("  previous copy renamed to"), r)
    if a.micromegas_src:
        print(t("micrOMEGAs → tools/micromegas (may take a few minutes)"))
        try:
            r = add_micromegas(a.folder, a.micromegas_src, a.make, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        if r["repaired"]:
            print(t("  The copy already existed: it is repaired (not copied again)"))
        if r["cleaned_projects"]:
            print(t("  Projects compiled with the original path, cleaned (they are recompiled on use): ")
                  + ", ".join(r["cleaned_projects"]))
        if r["patched"]:
            print(t("  Path updated in: ") + ", ".join(r["patched"]))
        if r["removed"]:
            print(t("  Compiled with the original path, deleted to be recompiled: {0}", len(r['removed'])))
        if r.get("x11_set"):
            print(t("  LX11 = -lX11 and HX11 set in {0}: micrOMEGAs had left them empty although the X11 headers are "
                    "installed", ", ".join(r["x11_set"])))
        if r.get("old_c_flags"):
            print(t("  GCC 14 or later: {0} added to CFLAGS in {1} (CalcHEP is old C code that newer compilers refuse)",
                    " ".join(mo_flags()), ", ".join(r["old_c_flags"])))
        _row(t("make"), r["make"] == 0 and not r.get("core_problem"), r["seconds"])
        if r.get("core_problem"):
            print("  ✗ " + r["core_problem"])
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
        if r["stale"]:
            print(t("  Warning: {0} files in the copy still contain the original path:", r['n_stale']))
            _show([_rel(x, None) for x in r["stale"]], 6)
        if r.get("no_x11") and r.get("x11_headers"):
            print(t("  Warning: LX11 is still empty in CalcHEP_src/FlagsForMake although the X11 headers are installed "
                    "({0}): linking will fail; set LX11=\"-lX11\" in CalcHEP_src/FlagsForSh and run make in {1}",
                    r["x11_headers"], r["dir"]))
        elif r.get("no_x11"):
            print(t("  Warning: micrOMEGAs was configured without X11 (LX11 is empty in CalcHEP_src/FlagsForMake): linking will fail; install libx11-dev and set LX11 = -lX11, HX11 = -I/usr/include/X11"))
        if r["packages"]:
            print(t("  Note: {0} files in Packages/ (external codes already compiled) keep the original path; they are not touched.", len(r['packages'])))
        if r["make"] != 0 or r.get("core_problem"):
            print(t("  Log: {0}", r['log']))
            return 1
    if a.madgraph_src:
        print(t("MadGraph → tools/MG5 (copy)"))
        try:
            r = add_madgraph(a.folder, a.madgraph_src, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        print(t("  Copied to {0}", r['dir']) + (t("  (without your processes: {0})", ', '.join(r['skipped'])) if r["skipped"] else ""))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
        for ln in r["stale"]:
            print(t("  Warning: input/mg5_configuration.txt points to the original installation: {0}", ln))
    if a.matchete_src:
        try:
            r = add_matchete(a.folder, a.matchete_src, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        print(t("Matchete {0} → tools/Matchete (copy)", r['version']))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
    if a.dsixtools_src:
        try:
            r = add_dsixtools(a.folder, a.dsixtools_src, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        print(t("DsixTools → tools/DsixTools (copy)"))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
    if a.flavio_python:
        try:
            set_flavio_python(a.folder, a.flavio_python)
        except FileNotFoundError as e:
            return _fail(str(e), 3)
        print(t("flavio: {0} will be used (saved in workspace.yaml)", a.flavio_python))
    if a.higgstools_python and not a.higgstools_src:
        return _fail(t("--higgstools-python goes with --higgstools-src (the folder with the datasets)"), 2)
    if a.higgstools_src:
        from .workspace import add_higgstools
        try:
            r = add_higgstools(a.folder, a.higgstools_src, a.higgstools_python, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        vers = ", ".join(f"{k} {v}" for k, v in r["versions"].items() if v)
        print(t("HiggsTools datasets → tools/HiggsTools (copy){0}", f" ({vers})" if vers else ""))
        print(t("HiggsTools: {0} will be used (saved in workspace.yaml)", r["python"]))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
        from .doctor import higgstools_version
        if not higgstools_version(r["python"]):
            print(t("  Warning: HiggsTools cannot be imported with {0} (import Higgs)", r["python"]))
    if a.sym2int_src:
        from .workspace import add_sym2int
        try:
            r = add_sym2int(a.folder, a.sym2int_src, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        v = r["versions"]
        print(t("Sym2Int {0} and GroupMath {1} → tools/Sym2Int (copy)", v["Sym2Int"] or "?", v["GroupMath"] or "?"))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
    if a.zprime_src:
        from .workspace import add_zprime
        try:
            r = add_zprime(a.folder, a.zprime_src, a.make, a.force)
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        print(t("Z'-explorer {0} → tools/Zprime (copy)", r["version"]))
        if r["renamed"]:
            print(t("  previous copy renamed to"), r["renamed"])
        _row("make", r["built"], r["seconds"])
        if not r["built"]:
            print(t("  Z'-explorer did not compile (it needs a C++ compiler, g++). Log: {0}", r["log"]))
            return 1
    return 0


# ----------------------------------------------------------------------------- sarah
def sarah_main(argv):
    from .sarah_gen import write_model, model_name
    from .steps.sarah_run import run_sarah
    ap = argparse.ArgumentParser(prog="hepmate sarah",
                                 description=t("Generates the SARAH files and, optionally, runs them"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--out", help=t("folder for logs and script (def.: results/<Model>/sarah in the work folder, or sarah_out)"))
    ap.add_argument("--sarah-dir", help=t("SARAH folder (def.: the copy in the work folder)"))
    ap.add_argument("--run", nargs="+", metavar="STAGE", help=t("run SARAH: check, validate, spheno, ufo, calchep"))
    ap.add_argument("--wolframscript", help=t("path to wolframscript (def.: the one in workspace.yaml)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--force", action="store_true",
                    help=t("overwrite a model folder not created by hepmate (it is first copied to <name>.backup-<date>)"))
    ap.add_argument("--strict", action="store_true",
                    help=t("do not generate if any term allowed by the symmetries is missing"))
    ap.add_argument("--timeout", type=float, default=3600,
                    help=t("stop SARAH after this many seconds (def.: 3600; 0 = no limit)"))
    ap.add_argument("--yes", action="store_true",
                    help=t("answer yes to the questions (CalcHEP files for a model without a dark-matter candidate)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    sarah_dir = a.sarah_dir or (str(ws.sarah) if ws and ws.sarah else None)
    out = a.out or (str(ws.results(name, "sarah")) if ws else "sarah_out")
    wolfram = a.wolframscript or (ws.wolframscript if ws else "wolframscript")
    if ws:
        try:
            if sarah_dir:
                ws.require_inside(sarah_dir, t("The SARAH folder"))
            ws.require_inside(out, t("The output folder"))
        except PermissionError as e:
            return _fail(str(e), 4)
    # consistency checks first: nothing is generated if the model is inconsistent
    res = run_all(model)
    bad = [x["name"] for x in res["anomalies"] if not x["ok"]] + \
          [t["coupling"] for t in res["declared"]["terms"] if not t["ok"]]
    if bad:
        return _fail(t("The model fails the checks (") + ", ".join(bad) + t("); SARAH is not generated."), 1)
    if res["declared"].get("contractions"):
        return _fail(t("Wrong SU(2) contractions; SARAH is not generated:\n  ")
                     + "\n  ".join(res["declared"]["contractions"]), 1)
    if a.strict and res["declared"]["missing"]:
        from .checks import fmt
        miss = ", ".join(fmt(o["content"]) for o in res["declared"]["missing"])
        return _fail(t("--strict: terms allowed by the symmetries are missing: {0}", miss), 5)
    try:
        rep = write_model(model, out, sarah_dir, force=a.force)
    except FileExistsError as e:
        return _fail(str(e), 3)
    except (ValueError, NotImplementedError) as e:
        return _fail(str(e), 1)
    print(t("SARAH · {0}", name))
    order = {f"{name}.m": 0, "parameters.m": 1, "particles.m": 2, "SPheno.m": 3}
    files = sorted((f.name for f in Path(rep["dir"]).glob("*.m")), key=lambda x: (order.get(x, 9), x))
    print(t("  Model files: {0}/  ({1})", _rel(rep['dir'], ws), ', '.join(files)))
    if rep.get("backup"):
        print(t("  Previous folder saved in {0}", _rel(rep['backup'], ws)))
    from .sarah_gen import warnings as gen_warnings, notes as gen_notes
    for w in gen_notes(model):
        print("  ℹ " + w)
    for w in gen_warnings(model):
        print("  ⚠ " + w, file=sys.stderr)
    if not a.run:
        return 0
    if "spheno" in a.run and not (Path(rep["dir"]) / "SPheno.m").exists():
        # SARAH's MakeSPheno[] without SPheno.m says "File for SPheno-Output does not exist!" and writes nothing,
        # but finishes normally (11 Dec 2026)
        return _fail(t("No SPheno.m for this model ({0}): SARAH cannot write the SPheno code. Set "
                       "sarah.spheno in the YAML (for example the tadpole parameters) or leave 'spheno' out of "
                       "--run.", rep.get("no_spheno", "?")), 1)
    if not sarah_dir:
        if ws:
            return _no_tool(ws, "SARAH", "sarah-src")
        return _fail(t("--run needs --sarah-dir (or a work folder)"), 2)
    if "calchep" in a.run:
        from .analysis import dark_matter_candidates
        if dark_matter_candidates(model) == []:
            msg = t("The model has no dark-matter candidate (no new state is stable by a symmetry): the CalcHEP "
                    "files are only used by micrOMEGAs, and MakeCHep[] can take long or not end.")
            if a.yes:
                print("  ⚠ " + msg, file=sys.stderr)
            else:
                from .system import stdin_is_terminal
                print("  ⚠ " + msg, file=sys.stderr)
                ok = False
                if stdin_is_terminal() and sys.stdout.isatty():
                    try:
                        ok = input(t("  Generate the CalcHEP files anyway? [y/N] ")).strip().lower() in (
                            "y", "yes", "s", "si", "sí", "sì", "j", "ja", "o", "oui", "はい", "是")
                    except EOFError:
                        ok = False
                if not ok:
                    return _fail(t("CalcHEP files not generated. Run again with --yes to generate them anyway, "
                                   "or leave 'calchep' out of --run."), 6)
    extra = {}
    if "validate" in a.run:
        from .validate import mathematica_code
        extra["validate"] = mathematica_code(model)

    def progress(stage, secs):
        print(t("  … {0} (started at {1} s)", _call(stage), secs), flush=True)

    from .steps.sarah_run import _call
    print(t("  Log (written while SARAH runs): {0}", _rel(Path(out) / "runs", ws)), flush=True)
    from .sarah_gen import sarah_symbols
    try:
        symbols = sarah_symbols(model)
    except (ValueError, KeyError):
        symbols = None
    try:
        r = run_sarah(name, sarah_dir, a.run, wolfram, out, extra=extra, timeout=a.timeout or None,
                      progress=progress, symbols=symbols)
    except RuntimeError as e:
        return _fail(str(e), 2)
    clash = re.search(r"HEPMATE_RESERVED (.+)", r.get("stdout") or "")
    if clash:
        return _fail(t("These names of the model are symbols of Mathematica itself, and SARAH cannot use them: {0}. "
                       "Give the fields other SARAH names (sarah: {{name: ...}}, components, vev) or the couplings "
                       "other names (sarah.couplings.<c>.name).", ", ".join(clash.group(1).split())), 1)
    if ws and not a.out and not a.sarah_dir:            # the work folder's SARAH: record what it produced
        from . import runinfo
        for st in r["steps"]:
            if "sarah:" + st["step"] in runinfo.SARAH_OUT and st["reached"]:
                runinfo.note(ws.results(name, "sarah").parent, "sarah:" + st["step"], st["done"])
    outdirs = {"spheno": Path(sarah_dir) / "Output" / name / "EWSB" / "SPheno",
               "ufo": Path(sarah_dir) / "Output" / name / "EWSB" / "UFO",
               "calchep": Path(sarah_dir) / "Output" / name / "EWSB" / "CHep"}
    for st in r["steps"]:
        if not st["reached"]:
            _row(st["call"], None, note=t("it was not run"))
            continue
        note = ""
        if st["done"] and st["step"] in outdirs and outdirs[st["step"]].is_dir():
            note = "→ " + _rel(outdirs[st["step"]], ws)
        _row(st["call"], st["done"], st["seconds"], note)
        _show(st["messages"])
    if "validate" in a.run and any(st["step"] == "validate" and st["reached"] for st in r["steps"]):
        from .validate import compare as vcompare
        rows, notes = vcompare(model, r["stdout"])
        good = sum(1 for x in rows if x[3] in ("ok", "portal sign"))
        rep = Path(out) / f"validate_{name}.txt"
        with open(rep, "w", encoding="utf-8") as fh:
            fh.write("# tree-level validation: quantity | SARAH | hepmate prediction | status\n")
            for lab, v, pr, st in rows:
                fh.write(f"{lab} | {v} | {pr} | {st}\n")
            for n in notes:
                fh.write(f"# {n}\n")
        if not rows:
            with open(rep, "a", encoding="utf-8") as fh:
                fh.write("# nothing to validate: the validation covers the components of SU(2) multiplets of "
                         "dimension >= 4 that do not mix, and this model has none\n")
            print(t("  Tree-level validation: nothing to compare (it covers only SU(2) multiplets of dimension "
                    "4 or more whose components do not mix)  → {0}", _rel(rep, ws)))
        else:
            print(t("  Tree-level validation: {0}/{1} agree  → {2}", good, len(rows), _rel(rep, ws)))
        for lab, v, pr, st in rows:
            if st == "portal sign":
                print(t("      {0}: the H†H φφ term enters with the opposite sign (SARAH automatic contraction)", lab))
            elif st not in ("ok",):
                print(t("      ✗ {0}: SARAH {1}  |  expected {2}", lab, v, pr))
        for n in notes:
            print(t("      note: {0}", n))
    running = _call(r["running"]) if r.get("running") and r["running"] != "start" else (
        t("loading SARAH / Start[]") if r.get("running") == "start" else None)
    if r.get("timed_out"):
        print(t("  ✗ SARAH timed out after {0} s, during {1}; wolframscript and its kernel were stopped "
                "(--timeout to change the limit).", int(a.timeout), running or "?"), file=sys.stderr)
    elif r.get("stopped"):
        print(t("  ✗ Stopped by the user during {0}; wolframscript and its kernel were stopped.", running or "?"),
              file=sys.stderr)
    elif not r["finished"]:
        print(t("  SARAH stopped before finishing. Last lines:"))
        _show(r["tail"], 8, "      ")
    print(t("  Log: {0}", _rel(r['log'], ws)))
    rc = 0 if r["finished"] else (124 if r.get("timed_out") else 130 if r.get("stopped") else 1)
    summ = {"model": name, "stages": list(a.run), "finished": r["finished"], "returncode": rc,
            "wolframscript_returncode": r["returncode"], "timed_out": r.get("timed_out", False),
            "stopped": r.get("stopped", False), "running": r.get("running"), "seconds": r.get("seconds"),
            "steps": [{k: v for k, v in st.items() if k != "messages"} | {"messages": st["messages"][:20]}
                      for st in r["steps"]],
            "tail": r["tail"], "log": str(r["log"]), "script": str(r["script"])}
    if r.get("timed_out") and r.get("running") == "calchep":
        from . import limitations as _lim
        _lim.warn("sarah.calchep_hang", summ)
    try:
        _write_summary(Path(out), summ)
    except OSError:
        pass
    return rc


# ----------------------------------------------------------------------------- spheno
def spheno_main(argv):
    from .sarah_gen import model_name, bsm_states
    from .steps import spheno as sp
    ap = argparse.ArgumentParser(prog="hepmate spheno",
                                 description=t("Compiles and runs the SPheno module generated by SARAH"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--spheno-dir", help=t("SPheno folder (def.: the copy in the work folder)"))
    ap.add_argument("--sarah-dir", help=t("SARAH folder (def.: the copy in the work folder)"))
    ap.add_argument("--build", action="store_true", help=t("copy the SARAH code and compile (make)"))
    ap.add_argument("--run", action="store_true", help=t("run SPheno"))
    ap.add_argument("--set", action="append", default=[], metavar="BLOCK.i[.j]=value",
                    help=t("change an entry of the template, e.g. MINPAR.5=8e-11 or SPHENOINPUT.50=0"))
    ap.add_argument("--input", help=t("use this input file instead of SARAH's template"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("work at this named point of the points: block (def.: the base point, parameters:); results in spheno_<NAME>/"))
    ap.add_argument("--matchete-point", "--eft-point", dest="eft_point", action="store_true",
                    help=t("use the point of the EFT chain (matchete.point = NAME); results in spheno_matchete/"))
    ap.add_argument("--make", default="make", help=t("the make program (def.: make)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--force", action="store_true",
                    help=t("overwrite <SPheno>/<Model> even if hepmate did not create it (with a backup)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    spheno_dir = a.spheno_dir or (str(ws.spheno) if ws and ws.spheno else None)
    sarah_dir = a.sarah_dir or (str(ws.sarah) if ws and ws.sarah else None)
    if not spheno_dir:
        if ws:
            return _no_tool(ws, "SPheno", "spheno-src")
        ap.error(t("give --spheno-dir (or work inside a work folder)"))
    if not (a.build or a.run):
        ap.error(t("give --build and/or --run"))
    if ws:
        try:
            ws.require_inside(spheno_dir, t("The SPheno folder"))
        except PermissionError as e:
            return _fail(str(e), 4)
    from . import params as pm
    try:
        pname = pm.check_point(model, a.point)
    except ValueError as e:
        return _fail(str(e), 2)
    if a.eft_point and a.point:
        return _fail(t("--point and --matchete-point are alternatives"), 2)
    folder = "spheno_matchete" if a.eft_point else ("spheno" if pname == pm.BASE else f"spheno_{pname}")
    dest = ws.results(name, folder) if ws else None
    print(t("SPheno · {0}", name) + (t(" (matchete: point)") if a.eft_point else
                                    (t(" (point {0})", pname) if pname != pm.BASE else "")))
    if a.build:
        if not sarah_dir:
            if ws:
                return _no_tool(ws, "SARAH", "sarah-src")
            ap.error(t("--build needs --sarah-dir (or a work folder)"))
        try:
            r = sp.build_spheno(name, sarah_dir, spheno_dir, a.make, force=a.force, on_wait=lambda: print(
                t("  Another compilation of SPheno is running in this folder: waiting for it to finish"), flush=True))
        except (FileExistsError, FileNotFoundError) as e:
            return _fail(str(e), 3)
        print(t("  Code: {0} → {1}", _rel(r['source'], ws), _rel(r['dest'], ws)))
        if r.get("compiler"):
            print("  ℹ " + t("SPheno's Makefile asks for {0}, which is not on this computer: compiled with {1}",
                             r["compiler"]["makefile"], r["compiler"]["used"]))
        if r.get("fixes"):
            print("  ℹ [sarah.complex_matrices] " + t(
                "SARAH's code reads the imaginary part of a non-square matrix with the wrong size; corrected in this copy: {0}",
                ", ".join(f"{x['matrix']} ({x['wrong']} → {x['right']})" for x in r["fixes"])))
        if r.get("backup"):
            print(t("  Previous folder saved in {0}", _rel(r['backup'], ws)))
        _row(t("make Model={0}", name), r["built"], r["seconds"],
             ("→ " + _rel(r["binary"], ws)) if r["built"] else "")
        if dest and not a.spheno_dir and not a.sarah_dir:
            from . import runinfo
            runinfo.note(dest.parent, "spheno:build", r["built"])
        if dest:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(r["log"], dest)
        if not r["built"]:
            for e in r["errors"][:6]:
                print("      " + (e["where"] + ": " if e["where"] else "") + e["error"])
                if e["code"]:
                    print("        " + e["code"])
            print(t("  Log: {0}", _rel(r['log'], ws)))
            return 1
    if a.run:
        cli = [sp.parse_assignment(x) for x in a.set]
        run_dir = sp.run_folder(dest, spheno_dir)        # SPheno runs here: one folder per model and point
        first_in = run_dir / f"LesHouches.in.{name}"
        if a.input and not Path(a.input).expanduser().is_file():
            return _fail(t("Input file does not exist: {0}", a.input), 2)
        if a.input:
            a.input = str(Path(a.input).expanduser().resolve())
            inp = sp.prepare_input(name, spheno_dir, cli, out=first_in, template=a.input, model=model) if cli else a.input
            origin = _rel(a.input, ws)
        else:
            try:
                ya = sp.yaml_assignments(model, a.eft_point, a.point)
            except ValueError as e:
                return _fail(str(e), 2)
            inp = sp.prepare_input(name, spheno_dir, ya + cli, out=first_in, model=model)
            legacy = a.eft_point and isinstance((model.eft or {}).get("point"), dict)
            shown = pm.eft_point(model) if a.eft_point else pname
            origin = (t("SARAH template + parameters: + spheno.input of the YAML") if model.parameters
                      else t("SARAH template + spheno.input of the YAML"))
            if legacy:
                origin += " + matchete_input"
            elif shown != pm.BASE:
                origin += t(" + point {0}", shown)
            _parameter_overrides(model, point=None if legacy else shown)
            if not sp.gives_point(ya + cli):
                print("  ⚠ " + t("The YAML gives no parameter point (no parameters:, no named point, no entries of "
                                 "sarah.spheno.input, no --input or --set): SPheno starts from the zeros of SARAH's "
                                 "template, which often ends in a NaN in the tadpole equations. Add a parameters: "
                                 "block to the YAML."))
            else:
                try:
                    unset = pm.without_value(model, pm.read(model, point=None if legacy else shown), ya + cli)
                except ValueError:
                    unset = []
                if unset:
                    print("  ⚠ " + t("Parameters without a value in parameters: {0}. SPheno takes them as 0 (a Higgs "
                                     "quartic at 0 ends in \"negative mass squared\"); give them a value.",
                                     ", ".join(unset)))
        print(t("  Input: {0}", origin) + (t("  (changes: {0})", ', '.join(a.set)) if a.set else ""))
        r = sp.run_spheno(name, spheno_dir, inp, run_dir / f"SPheno.spc.{name}", cwd=run_dir)
        kept = {}
        if dest:                         # keep input, spectrum, messages and log in results/<Model>/spheno
            dest.mkdir(parents=True, exist_ok=True)
            for key, f in (("input", inp), ("log", r["log"]), ("spc", r["spectrum"]),
                           ("messages", r["messages"])):
                if f and Path(f).exists():
                    kept[key] = dest / Path(f).name
                    shutil.copy2(f, kept[key])
            from .steps.higgstools import HB5_FOLDER
            hb5 = dest / HB5_FOLDER                     # HiggsBounds-5 data files (SPHENOINPUT 76 = 2), for higgstools
            if hb5.is_dir():
                shutil.rmtree(hb5)
            if r.get("hb5"):
                hb5.mkdir()
                for f in r["hb5"]:
                    shutil.copy2(f, hb5 / Path(f).name)
        spc = kept.get("spc", r["spectrum"] if r["ok"] else None)
        _row(t("SPheno{0}", name), r["ok"], r["seconds"], ("→ " + _rel(spc, ws)) if r["ok"] else t("no spectrum"))
        try:
            point_label = pm.eft_point(model) if a.eft_point else pname
        except Exception:
            point_label = "matchete" if a.eft_point else pname
        summary = {"model": name, "point": point_label, "ok": bool(r["ok"]), "seconds": r["seconds"],
                   "input": str(kept.get("input", inp)), "spectrum": str(spc) if spc else None}
        if not r["ok"]:
            summary["tail"] = list(r["tail"])[-8:]
            try:
                out = Path(kept.get("log", r["log"])).read_text(encoding="utf-8", errors="replace").splitlines()
            except (OSError, TypeError):
                out = list(r["tail"])
            from . import limitations as _lim
            for lid, detail in _lim.failure_limitations(model, out):
                print()
                _lim.warn(lid, summary, detail)
            _write_summary(dest, summary)
            _note_spheno(a, dest, False)
            _show(r["tail"], 8)
            print(t("  Log: {0}", _rel(kept.get('log', r['log']), ws)))
            return 1
        if sp.neutrino_fix_needed(model, inp):
            # SPheno zeroes the neutrino masses/mixing when it computes the low-energy
            # observables (nuMasses is not filled): take them from a run without them
            aux_in = sp.prepare_input(name, spheno_dir, [sp.parse_assignment("SPHENOINPUT.57=0")],
                                      out=run_dir / f"LesHouches.in.{name}_noLE", template=inp)
            r2 = sp.run_spheno(name, spheno_dir, aux_in, run_dir / f"SPheno.spc.{name}_noLE", tag="_noLE",
                               cwd=run_dir)
            ok2 = r2["ok"]
            if ok2:
                fv = next((st for st in bsm_states(model) if st["name"] == "Fv"), None)
                pdgs = set(fv["pdg"]) if fv else {12, 14, 16}
                merged = sp.merge_neutrinos(Path(r["spectrum"]).read_text(encoding="utf-8"),
                                            Path(r2["spectrum"]).read_text(encoding="utf-8"), pdgs)
                Path(r["spectrum"]).write_text(merged, encoding="utf-8")
                from . import slha as _slha
                r["slha"] = _slha.read(r["spectrum"])
                if dest:
                    for f in (aux_in, r2["log"], r2["spectrum"], r["spectrum"]):
                        shutil.copy2(f, dest / Path(f).name)
            _row(t("SPheno{0} (57 = 0)", name), ok2, r2["seconds"],
                 t("Fv masses and mixing → ") + _rel(kept.get("spc", r["spectrum"]), ws) if ok2 else t("no spectrum"))
            if not ok2:
                _show(r2["tail"], 8)
        try:
            changed = sp.apply_mass_splittings(model, r["spectrum"])
        except ValueError as e:
            return _fail(str(e), 2)
        if changed:
            from . import slha as _slha
            r["slha"] = _slha.read(r["spectrum"])
            if dest:
                shutil.copy2(r["spectrum"], dest / Path(r["spectrum"]).name)
            for lab, pdg, old, new in changed:
                print(t("  Mass of {0} ({1}) set to {2:.6g} GeV (SPheno: {3:.6g}; sarah.spheno.mass_splittings)",
                        lab, pdg, new, old))
        masses = r["slha"].masses()
        listed = []                                     # the masses as printed, for summary.json
        print()
        print(t("  Masses (GeV)"))
        states = bsm_states(model)
        from .split import for_sarah            # field names as written for SARAH (generations split)
        shown = set()
        if not any(st["name"] in ("hh",) or 25 in st["pdg"] for st in states) and 25 in masses:
            print(f"    {'hh':<10}{25:>9}   {masses[25]:.6g}")
            listed.append({"name": "hh", "pdg": 25, "mass": masses[25]})
            shown.add(25)
        for st in states:
            base = (for_sarah(model).fields[st["field"]].sarah.get("dirac_output", st["dirac"])
                    if st["kind"] == "fermion" else st["name"])
            for i, pdg in enumerate(st["pdg"], 1):
                if i <= st.get("show_from", 0):          # SM members of an extended SM block
                    continue
                lab = base + (f"_{i}" if len(st["pdg"]) > 1 else "")
                if pdg in masses:
                    print(f"    {lab:<10}{pdg:>9}   {masses[pdg]:.6g}")
                    listed.append({"name": lab, "pdg": pdg, "mass": masses[pdg]})
                    shown.add(pdg)
        # other new states in the spectrum (heavy Higgs bosons mixed with Goldstones, Z', W', ...)
        from .slha import mass_labels
        labels = mass_labels(Path(r["spectrum"]).read_text(encoding="utf-8"))
        sm_codes = {1, 2, 3, 4, 5, 6, 11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25}
        for pdg in sorted(masses, key=lambda k: (abs(k) < 30, abs(k))):
            if pdg not in shown and abs(pdg) not in sm_codes and pdg in labels:
                print(f"    {labels[pdg]:<10}{pdg:>9}   {masses[pdg]:.6g}")
                listed.append({"name": labels[pdg], "pdg": pdg, "mass": masses[pdg]})
        from . import limitations as _lim
        # a new state with no coupling in the generated code (15 Dec 2026: a leptoquark called s1, sarah.block_names)
        free = _lim.states_without_couplings(
            Path(spheno_dir) / name / f"Couplings_{name}.f90",
            [(st.get("dirac") or st["name"]) if st["kind"] == "fermion" else st["name"]
             for st in states if st["kind"] != "sm"])
        if free:
            print()
            _lim.warn("spheno.no_couplings", summary, ", ".join(free))
        ckm_res = _spheno_ckm(model, r["slha"], inp)
        if ckm_res:
            summary["ckm"] = ckm_res
            if ckm_res.get("status") == "off":            # the ⚠ line was printed by _spheno_ckm
                _lim.record(summary, "spheno.ckm_vector_like")
        if r["warnings"]:
            print()
            print(t("  SPheno warnings"))
            _show(r["warnings"], 10, "    ")
        from .steps.flavio_step import spheno_lfv
        summary.update(masses=listed, warnings=list(r["warnings"])[:20],
                       mass_splittings=[{"name": lab, "pdg": pdg, "spheno": old, "set": new}
                                        for lab, pdg, old, new in changed])
        try:
            summary["lfv"] = spheno_lfv(kept.get("spc", r["spectrum"]))
        except OSError:
            summary["lfv"] = {}
        # 15 Dec 2026: not when every ℓ -> 3ℓ is zero or noise, nor when the new fields reach one lepton generation
        if _lim.lfv_possible(model) and _lim.lto3l_nonzero(summary["lfv"]):
            print()
            _lim.warn("spheno.lto3l", summary)
        if _lim.couples_quarks_to_leptons(model):        # FlavorKit's B -> X_s nu nu (14 Dec 2026, leptoquark S1)
            print()
            _lim.warn("spheno.bsnunu", summary)
        for lid, detail in _lim.spectrum_limitations(model, masses, labels):
            print()
            _lim.warn(lid, summary, detail)
        try:
            spc_text = Path(r["spectrum"]).read_text(encoding="utf-8", errors="replace")
            for lid, detail in _lim.sm_input_limitations(model, spc_text, r.get("slha")):
                print()
                _lim.warn(lid, summary, detail)
        except OSError:
            pass
        _write_summary(dest, summary)
        _note_spheno(a, dest, True)
    return 0


def _spheno_ckm(model, spectrum, inp):
    """The CKM check of a spectrum with more than three up or down quarks (hepmate.ckm): prints a ⚠ line when the
    CKM matrix of UULMIX and UDLMIX is far from the SM, an ℹ line when it cannot be checked. -> dict for
    summary.json, or None."""
    from . import ckm
    from . import slha as _slha
    try:
        res = ckm.check(spectrum, ckm.doublet_pairs(model), _slha.read(inp) if inp else None)
    except Exception as e:                      # only a warning: never stop the step
        print(t("  ℹ CKM matrix not checked ({0})", f"{type(e).__name__}: {e}"))
        return None
    if not res:
        return None
    if res["status"] == "not_checked":
        if res["reason"] == "basis":
            print(t("  ℹ CKM matrix not checked: the gauge basis of the YAML ({0} up, {1} down states) does not match UULMIX and UDLMIX ({2}, {3})",
                    *res["columns"], *res["matrices"]))
        return res
    if res["status"] == "off":
        print()
        print("  " + ckm.warning(res))
    return {k: res[k] for k in ("status", "max_deviation", "worst", "V", "reference", "source")}


def _report_ckm(rows, res, out, what="points"):
    """One line with the number of points whose CKM matrix is far from the SM (``ckm_off`` in the info of a row)."""
    ok = [r for r in rows if r.get("status") == "ok"]
    off = sum(1 for r in ok if (r.get("info") or r).get("ckm_off") is not None)
    if off:
        res["ckm_off"] = off
        msg = (t("  ⚠ {0} of {1} points with a CKM matrix far from the SM (from UULMIX and UDLMIX): their quark sector is not the observed one",
                 off, len(ok)) if what == "points" else
               t("  ⚠ {0} of {1} nodes with a CKM matrix far from the SM (from UULMIX and UDLMIX): their quark sector is not the observed one",
                 off, len(ok)))
        print(msg, file=out)


def _report_limitations(rows, res, out, what="points"):
    """Known limitations met by the rows of a scan, fit or profile (hepmate.limitations): one ⚠ line for each, with
    the number of points (or nodes) where it applies, and ``limitations`` in the result. ``rows`` are rows of
    points.jsonl (``obs`` and ``info``) or nodes of a profile grid (flat)."""
    from . import limitations as _lim
    ok = [r for r in rows if r.get("status") == "ok"]
    count = {}
    for r in ok:
        info, obs = (r.get("info") or r), (r.get("obs") or r)
        ids = set(info.get("zp_limitations") or ()) | set(info.get("limitations") or ())
        if info.get("near_degenerate"):
            ids.add("matchete.near_degenerate")
        if _lim.lto3l_nonzero(obs):                 # 15 Dec 2026: only points where some ℓ -> 3ℓ is non-zero
            ids.add("spheno.lto3l")
        for i in ids:
            count[i] = count.get(i, 0) + 1
    for lid in sorted(count):
        n = count[lid]
        detail = (t("{0} of {1} points", n, len(ok)) if what == "points" else t("{0} of {1} nodes", n, len(ok)))
        _lim.warn(lid, res, detail, out=out)


def _report_decays(rows, decays, res, out, what="points"):
    """One line per requested decay column that some ok points lack (the parent has no DECAY block there, or the
    spectrum has no such particle)."""
    ok = [r for r in rows if r.get("status") == "ok"]
    missing = {}
    for c in decays or ():
        n = sum(1 for r in ok if c not in (r.get("obs") or {}))
        if n:
            missing[c] = n
            print(t("  ⚠ {0} is missing at {1} of {2} points: there the SPheno spectrum has no DECAY block for its parent "
                    "(or no such particle)", c, n, len(ok)) if what == "points" else
                  t("  ⚠ {0} is missing at {1} of {2} nodes: there the SPheno spectrum has no DECAY block for its parent "
                    "(or no such particle)", c, n, len(ok)), file=out)
    if missing:
        res["decays_missing"] = missing


def _note_spheno(a, dest, ok):
    """Record a SPheno run of the work folder's SPheno (hepmate.runinfo)."""
    if dest and not a.spheno_dir:
        from . import runinfo
        custom = [f"--set {x}" for x in a.set] + ([f"--input {a.input}"] if a.input else [])
        runinfo.note(dest.parent, dest.name, ok, custom)


def _write_summary(dest, summary):
    """summary.json of a step in its results folder (read by --json and by the assistant)."""
    if dest:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str),
                                           encoding="utf-8")


# ----------------------------------------------------------------------------- micromegas
def micromegas_main(argv):
    from .sarah_gen import model_name
    from .steps import micromegas as mo
    ap = argparse.ArgumentParser(prog="hepmate micromegas",
                                 description=t("Relic density and direct detection with micrOMEGAs, from SARAH's CalcHEP output and an SPheno spectrum"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--spc", help=t("SLHA spectrum (def.: the latest from 'hepmate spheno --run')"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("use the SPheno run at this named point (spheno_<NAME>/); results in micromegas_<NAME>/"))
    ap.add_argument("--matchete-point", dest="eft_point", action="store_true",
                    help=t("use the SPheno run at the point of the EFT chain (spheno_matchete/)"))
    ap.add_argument("--driver", help=t("SARAH program to use (def.: CalcOmega_with_DDetection_MOv<version>.cpp)"))
    ap.add_argument("--reference", help=t("micrOMEGAs output to compare with (e.g. an output.dat of yours)"))
    ap.add_argument("--micromegas-dir", help=t("micrOMEGAs folder (def.: the copy in the work folder)"))
    ap.add_argument("--sarah-dir", help=t("SARAH folder (def.: the copy in the work folder)"))
    ap.add_argument("--make", default="make", help=t("the make program (def.: make)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--force", action="store_true",
                    help=t("replace <micrOMEGAs>/<Model> even if hepmate did not create it (it is renamed, not deleted)"))
    a = ap.parse_args(argv)
    if a.point and a.eft_point:
        return _fail(t("--point and --matchete-point are alternatives"), 2)
    if a.spc and (a.point or a.eft_point):
        return _fail(t("--spc and --point (or --matchete-point) are alternatives: a named point reads its own "
                       "spectrum"), 2)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if (a.point or a.eft_point) and ws is None:
        return _fail(t("--point and --matchete-point work inside a work folder (hepmate init)"), 2)
    from . import params as pm
    try:
        pname = pm.check_point(model, a.point) if a.point else pm.BASE
    except ValueError as e:
        return _fail(str(e), 2)
    # 14 Dec 2026: without --point an agent ran micrOMEGAs on spheno_<point>/ with --spc, which overwrote the
    # results of the base point (one folder per point now, as for HiggsTools and Z'-explorer)
    suffix = "_matchete" if a.eft_point else ("" if pname == pm.BASE else f"_{pname}")
    mo_dir = a.micromegas_dir or (str(ws.micromegas) if ws and ws.micromegas else None)
    sarah_dir = a.sarah_dir or (str(ws.sarah) if ws and ws.sarah else None)
    if not mo_dir:
        if ws:
            return _fail(t("The work folder has no micrOMEGAs. Add it with:\n  python -m hepmate init {0} --micromegas-src <your micrOMEGAs>", ws.root), 2)
        ap.error(t("give --micromegas-dir (or work inside a work folder)"))
    if not sarah_dir:
        if ws:
            return _no_tool(ws, "SARAH", "sarah-src")
        ap.error(t("give --sarah-dir (or work inside a work folder)"))
    if ws:
        try:
            ws.require_inside(mo_dir, t("The micrOMEGAs folder"))
            ws.require_inside(sarah_dir, t("The SARAH folder"))
        except PermissionError as e:
            return _fail(str(e), 4)
    if a.spc:
        spc = Path(a.spc).expanduser().resolve()
    elif suffix:
        spc = ws.results(name, "spheno" + suffix) / f"SPheno.spc.{name}"
        if not spc.is_file():
            cmd = f"{_cli()} spheno {a.spec} --run" + (" --matchete-point" if a.eft_point else f" --point {pname}")
            return _fail(t("{0} is missing: first run '{1}'", _rel(spc, ws), cmd), 2)
    else:
        spc = ws.results(name, "spheno") / f"SPheno.spc.{name}" if ws else None
        if spc is None or not spc.is_file():
            return _fail(t("No spectrum: first run 'hepmate spheno <model>.yaml --run' or use --spc"), 2)
    if not spc.is_file():
        return _fail(t("Spectrum does not exist: {0}", spc), 2)
    ref = None
    if a.reference:
        if not Path(a.reference).expanduser().is_file():
            return _fail(t("Reference file does not exist: {0}", a.reference), 2)
        ref = mo.parse_output(Path(a.reference).expanduser().read_text(encoding="utf-8", errors="replace"))
    print(t("micrOMEGAs · {0}", name) + (t(" · point {0}", "matchete" if a.eft_point else pname) if suffix else ""))
    problem = mo.core_problem(mo_dir)
    if problem:
        return _fail(t("  ✗ {0}. Build it again with: hepmate init {1} --micromegas-src {2} (see {3})", problem,
                       ws.root if ws else ".", mo_dir, Path(mo_dir) / "build_hepmate.log"), 3)
    try:
        pr = mo.setup_project(mo_dir, name, sarah_dir, force=a.force)
    except (FileNotFoundError, FileExistsError, RuntimeError) as e:
        return _fail(str(e), 3)
    proj = Path(pr["project"])
    state = t("new") if pr["created"] else (t("model updated") if pr["model_changed"] else t("unchanged"))
    print(t("  Project: {0}  ({1})", _rel(proj, ws), state))
    if pr["backup"]:
        print(t("  Previous project renamed to {0}", _rel(pr['backup'], ws)))
    mo_version = ""
    if ws and not a.micromegas_dir:
        from . import doctor
        mo_version = doctor.program_versions(ws, ["micrOMEGAs"]).get("micrOMEGAs", "")
    driver = a.driver or mo.default_driver(mo_dir, pr["chep"], mo_version)
    if not driver or not (proj / driver).exists():
        return _fail(t("Cannot find program {0} in {1}", driver or 'CalcOmega*.cpp', pr['chep']), 3)
    used = mo.install_spectrum(proj, pr["chep"], spc, name)
    print(t("  Spectrum: {0}", _rel(spc, ws)) + (t("  (as {0})", used.name) if used.name != spc.name else ""))
    print(t("  Program: {0}", driver))
    too_old = mo.driver_too_old(driver, mo_version)
    from . import limitations as _lim
    lims = {}                                           # known limitations met by this run (summary.json)
    if too_old:
        print("  ⚠ " + t("{0} is written for micrOMEGAs 5 (SARAH 4.15.1 writes no program for later versions) and "
                         "may not compile with micrOMEGAs {1} (it does not with 7.1). HEPmate was validated with "
                         "micrOMEGAs 5.3.41.", driver, mo_version) + " (" + _lim.doc_link("sarah.micromegas_drivers") + ")")
        _lim.record(lims, "sarah.micromegas_drivers")
    split = _lim.splitting_fermions(model)
    if split:
        _lim.warn("spheno.splittings", lims, ", ".join(split))
    for w in mo.input_warnings(spc):
        print(t("  Warning: {0}", w))
    dest = ws.results(name, "micromegas" + suffix) if ws else proj / "hepmate_results"
    dest.mkdir(parents=True, exist_ok=True)
    b = mo.build(proj, driver, a.make)
    shutil.copy2(b["log"], dest)
    _row(t("make"), b["built"], b["seconds"])
    if not b["built"]:
        if ws and not a.micromegas_dir and not a.sarah_dir:
            from . import runinfo
            runinfo.note(dest.parent, dest.name, False)
        _show(b["errors"], 8)
        print(t("  Log: {0}", _rel(dest / Path(b['log']).name, ws)))
        if too_old:
            print("  → " + t("Use micrOMEGAs 5 for this step: python -m hepmate init {0} --micromegas-src <micrOMEGAs 5 "
                             "folder> --force, or python -m hepmate get micromegas --url file://<archive of 5.x> "
                             "--version 5.x --force", ws.root if ws else ".."))
        return 1
    r = mo.run(proj, b["exe"])
    for f in [r["output"], used] + r["files"]:
        shutil.copy2(f, dest)
    summary = {k: r[k] for k in ("omega", "xf", "odd_masses", "channels", "sigma", "events", "cdm") if k in r}
    summary.update({"model": name, "point": "matchete" if a.eft_point else pname, "spectrum": str(spc),
                    "driver": driver, "ok": bool(r["ok"])})
    if pr.get("fixes"):
        summary["calchep_changes"] = pr["fixes"]           # HEPmate's changes to SARAH's CalcHEP files
    ddv = mo.dd_verdict(r)
    if ddv:
        summary["direct_detection"] = ddv
    if lims:
        summary["limitations"] = lims["limitations"]
    (dest / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    if ws and not a.micromegas_dir and not a.sarah_dir:
        from . import runinfo
        runinfo.note(dest.parent, dest.name, r["ok"], ([f"--spc {a.spc}"] if a.spc else []) +
                     ([f"--driver {a.driver}"] if a.driver else []))
    _row(t("micrOMEGAs"), r["ok"], r["seconds"], "→ " + _rel(dest / "output.dat", ws))
    if not r["ok"]:
        if r["signal"]:
            print(t("      the program was interrupted ({0})", r['signal']))
        elif r["returncode"]:
            print(t("      the program ended with code {0}", r['returncode']))
        elif r["omega"] is None:
            print(t("      'Omega h^2' was not found in the output"))
        _show(r["tail"], 8)
        return 1
    print()
    if r.get("cdm"):
        print(t("  Dark matter: {0}   m = {1:.6g} GeV", r['cdm'][0], abs(r['cdm'][1])))
    print(f"  Ω h² = {r['omega']:.3e}   (Xf = {r['xf']:.3g})")
    if r["channels"]:
        print(t("  Annihilation channels"))
        for pct, ini, fin in r["channels"][:8]:
            print(f"    {pct:>4.0f} %  {' '.join(ini)} → {' '.join(fin)}")
        if len(r["channels"]) > 8:
            print(t("    ... ({0} more in output.dat)", len(r['channels']) - 8))
    sg = r["sigma"]
    if sg:
        for k in ("SI", "SD"):
            print(f"  σ_{k} (pb): " + ", ".join(f"{es} {sg[n][k]:.3e}" for n, es in (("proton", t("proton")), ("neutron", t("neutron")))
                                           if n in sg))
    if r["events"]:
        print(t("  Events (/day/kg): ") + ", ".join(f"{n} {v:.2e}" for n, v in r["events"].items()))
    if ddv:
        print(t("  Direct-detection limits in micrOMEGAs (90 % C.L.; σ_SI on xenon {0:.3e} cm²):",
                ddv["sigma_SI_Xe_cm2"]))
        for x in ddv["limits"]:
            if x["ratio"] is None:
                print(t("    {0:<26} no limit at this mass", x["label"]))
            else:
                print(t("    {0:<26} limit {1:.3e} cm²   σ/limit = {2:.3g}   {3}", x["label"], x["limit_cm2"], x["ratio"],
                        t("excluded") if x["excluded"] else t("not excluded")))
        print(t("    (taking the candidate as all the local dark matter; newer searches are not in micrOMEGAs)"))
    if ref:
        rows = mo.compare_outputs(r, ref)
        bad = [x for x in rows if not x[4]]
        print()
        print(t("  Comparison with {0}: {1}/{2} agree (tolerance 2 %)", _rel(a.reference, ws), len(rows) - len(bad), len(rows)))
        for lab, x, y, d, ok in rows:
            if not ok:
                fx = "—" if x is None else f"{x:.4g}"
                fy = "—" if y is None else f"{y:.4g}"
                print(f"    ✗ {lab:<20} {fx:>11} vs {fy:>11}" + (f"   ({100 * d:.1f} %)" if d is not None else ""))
        return 1 if bad else 0
    return 0


# ----------------------------------------------------------------------------- madgraph
def madgraph_main(argv):
    from .sarah_gen import model_name
    from .steps import madgraph as mg
    ap = argparse.ArgumentParser(prog="hepmate madgraph",
                                 description=t("Parton-level cross section with MadGraph, from SARAH's UFO and an SPheno spectrum as param_card"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--process", required=True, help=t("MadGraph process, e.g. \"p p > etr etp\""))
    ap.add_argument("--spc", help=t("spectrum/param_card (def.: the latest from 'hepmate spheno --run')"))
    ap.add_argument("--ebeam", type=float, default=6500.0, help=t("energy of each beam in GeV (def. 6500)"))
    ap.add_argument("--nevents", type=int, default=10000, help=t("number of events (def. 10000)"))
    ap.add_argument("--set", action="append", default=[], metavar="'parameter value'",
                    help=t("another 'set' line for the cards, e.g. --set 'ptj 20'"))
    ap.add_argument("--reference", help=t("reference cross section: 'value+-error' (pb) or a MadGraph banner"))
    ap.add_argument("--name", help=t("name of the process folder (def.: derived from the process)"))
    ap.add_argument("--madgraph-dir", help=t("MadGraph folder (def.: the copy in the work folder)"))
    ap.add_argument("--sarah-dir", help=t("SARAH folder (def.: the copy in the work folder)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    mg_dir = a.madgraph_dir or (str(ws.madgraph) if ws and ws.madgraph else None)
    sarah_dir = a.sarah_dir or (str(ws.sarah) if ws and ws.sarah else None)
    if not mg_dir:
        if ws:
            return _fail(t("The work folder has no MadGraph. Add it with:\n  python -m hepmate init {0} --madgraph-src <your MadGraph>", ws.root), 2)
        ap.error(t("give --madgraph-dir (or work inside a work folder)"))
    if not sarah_dir:
        if ws:
            return _no_tool(ws, "SARAH", "sarah-src")
        ap.error(t("give --sarah-dir (or work inside a work folder)"))
    if ws:
        try:
            ws.require_inside(mg_dir, t("The MadGraph folder"))
            ws.require_inside(sarah_dir, t("The SARAH folder"))
        except PermissionError as e:
            return _fail(str(e), 4)
    if a.spc:
        spc = Path(a.spc).expanduser().resolve()
    else:
        spc = ws.results(name, "spheno") / f"SPheno.spc.{name}" if ws else None
        if spc is None or not spc.is_file():
            return _fail(t("No spectrum: first run 'hepmate spheno <model>.yaml --run' or use --spc"), 2)
    if not spc.is_file():
        return _fail(t("Spectrum does not exist: {0}", spc), 2)
    ref = None
    if a.reference:
        m = re.fullmatch(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*(?:\+-|±)\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*",
                         a.reference)
        if m:
            ref = (float(m.group(1)), float(m.group(2)))
        elif Path(a.reference).expanduser().is_file():
            ref = mg.parse_banner(Path(a.reference).expanduser())
        if not ref:
            return _fail(t("Cannot understand the reference '{0}' (use 'value+-error' in pb or a banner)", a.reference), 2)
    print(t("MadGraph · {0}", name))
    try:
        ufo = mg.install_ufo(mg_dir, name, sarah_dir)
    except (FileNotFoundError, FileExistsError) as e:
        return _fail(str(e), 3)
    print(t("  UFO model: {0}", _rel(ufo, ws)))
    tag = a.name or re.sub(r"[^A-Za-z0-9]+", "_", a.process.replace("~", "bar").replace("+", "p")
                                                    .replace("-", "m")).strip("_")
    dest = (ws.results(name, "madgraph") if ws else Path("madgraph_out")) / tag
    dest.mkdir(parents=True, exist_ok=True)
    card = dest / "param_card.dat"
    fixes = mg.write_param_card(spc, card)
    print(t("  param_card: {0}", _rel(spc, ws)))
    if fixes["dropped"]:
        # DECAY1L blocks by kind, other blocks by name (HiggsCouplingsBosons, ...)
        kinds = sorted({d.split()[1] if d.split()[0].lower() == "block" else d.split()[0] for d in fixes["dropped"]})
        print(t("  param_card: {0} block(s) left out that MadGraph cannot read ({1}); the spectrum keeps them",
                len(fixes["dropped"]), ", ".join(kinds)))
    if fixes["duplicates"]:
        print(t("  Warning: {0}", t("DECAY blocks repeated with different widths in the spectrum (PDG {0}): only the first one is kept",
                                    ", ".join(str(x) for x in sorted(set(fixes["duplicates"]))))))
    warnings = mg.input_warnings(spc)
    for w in warnings:
        print(t("  Warning: {0}", w))
    from . import limitations as _lim
    lims = {}                                           # known limitations met by this run (summary.json)
    split = _lim.splitting_fermions(model)
    if split:
        _lim.warn("spheno.splittings", lims, ", ".join(split))
    print(t("  Process: {0}   (√s = {1:g} TeV, {2} events)", a.process, 2 * a.ebeam / 1000, a.nevents))
    proc = dest / "proc"
    script = dest / "run.mg5"
    script.write_text(mg.script_text(name, a.process, proc.resolve(), card.resolve(), a.ebeam,
                                     a.nevents, a.set), encoding="utf-8")
    r = mg.run(mg_dir, script.resolve(), dest)
    _row(t("MadGraph"), r["ok"], r["seconds"], ("→ " + _rel(proc, ws)) if r["ok"] else "")
    summary = {"model": name, "process": a.process, "sqrt_s_GeV": 2 * a.ebeam, "nevents": a.nevents,
               "ok": r["ok"], "param_card": str(spc), "param_card_fixes": fixes,
               "spheno_warnings": warnings, "process_dir": str(proc), "log": str(r["log"])}
    if lims:
        summary["limitations"] = lims["limitations"]
    if not r["ok"]:
        if r["card_rejected"]:
            print(t("  MadGraph rejected the param_card and would have used the UFO's default values instead; "
                    "no cross section is reported."))
            if r["card_cause"]:
                print(t("  Cause: {0}", r["card_cause"]))
            if warnings:
                print(t("  Check the SPheno warnings above and rerun 'hepmate spheno --run' with those options."))
        _show(r["errors"] or r["tail"], 8)
        print(t("  Log: {0}", _rel(r['log'], ws)))
        summary.update({"errors": r["errors"] or r["tail"], "card_rejected": r["card_rejected"], "card_cause": r["card_cause"]})
        (dest / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        _note_madgraph(a, ws, dest, False)
        return 1
    xs, err = r["xs"]
    summary.update({"xs_pb": xs, "err_pb": err})
    print()
    print(f"  σ = {xs:.4e} ± {err:.1e} pb")
    rc = 0
    if ref:
        n, rel, ok = mg.compare(r["xs"], ref)
        summary["reference"] = {"xs_pb": ref[0], "err_pb": ref[1], "nsigma": n, "ok": ok}
        txt = f"{n:.1f} σ" if n is not None else f"{100 * rel:.2f} %"
        print(t("  Reference: {0:.4e}", ref[0]) + (f" ± {ref[1]:.1e}" if ref[1] else "") +
              t(" pb  →  difference {0}  {1}", txt, '✓' if ok else '✗'))
        rc = 0 if ok else 1
    (dest / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    _note_madgraph(a, ws, dest, True)
    print(t("  Results: {0}", _rel(dest, ws)))
    return rc


def _note_madgraph(a, ws, dest, ok):
    """Record a MadGraph run (one record per model: the last process run; hepmate.runinfo)."""
    if ws and not a.madgraph_dir and not a.sarah_dir:
        from . import runinfo
        runinfo.note(dest.parent.parent, "madgraph", ok, [f"--spc {a.spc}"] if a.spc else [])


# ----------------------------------------------------------------------------- eft
def _matchete_progress():
    """Progress line of the Matchete kernel (only on a terminal)."""
    tty = sys.stdout.isatty()

    def progress(f):
        # HEPMATE_PIECE k n name seconds memGB reused  /  HEPMATE_COEF k n key
        if not tty:
            return
        if f[0] == "HEPMATE_COEF":
            msg = t("  Numerical evaluation: coefficient {0}/{1}  {2:<40}", f[1], f[2], ' '.join(f[3:])[:40])
        elif f[0] == "HEPMATE_WHOLE":
            msg = t("  Match: Matchete's Match in one piece (no progress shown until it ends)")
        else:
            msg = t("  Match: trace {0}/{1}  {2:<32} {3:>5d} s   memory {4} GB", f[1], f[2], f[3][:32], int(f[4]), f[5])
        print("\r" + msg, end="", flush=True)
    return progress


def _matchete_tools(a, ap, ws):
    """(Matchete folder, wolframscript, error code) of the Matchete commands."""
    mdir = a.matchete_dir or (str(ws.matchete) if ws and ws.matchete else None)
    if not mdir:
        if ws:
            return None, None, _fail(t("The work folder has no Matchete. Add it with:\n  python -m hepmate init {0} --matchete-src <your Matchete>", ws.root), 2)
        ap.error(t("give --matchete-dir (or work inside a work folder)"))
    if ws:
        try:
            ws.require_inside(mdir, t("The Matchete folder"))
        except PermissionError as e:
            return None, None, _fail(str(e), 4)
    return mdir, a.wolframscript or (ws.wolframscript if ws else "wolframscript"), 0


def _js(x):
    if isinstance(x, (list, tuple)):
        return [_js(y) for y in x]
    c = complex(x)
    return c.real if c.imag == 0 else [c.real, c.imag]


def _matchete_results(model, name, a, r, values, scale, point_name, dest, ws, matching_file=None, startup=True):
    """Print the result of a Matchete run (or of one point of a session) and write ``summary.json``
    in ``dest``. ``r`` is what ``matchete.run`` or ``Session.evaluate`` returns."""
    import numpy as np
    from .steps import matchete as mt
    js = _js
    mk = r["marks"]
    def dt(x, y):
        return mk[y] - mk[x] if x in mk and y in mk else None
    if startup:
        _row(t("Matchete loading"), r["started"], dt("BEGIN", "STARTED"))
        note = ""
        if r.get("whole"):
            note = t("Matchete's Match in one piece")
        elif r["pieces"]:
            note = t("{0}/{1} traces", r['done_pieces'], r['pieces']) + (t(" ({0} reused)", r['reused']) if r["reused"] else "")
        _row(t("Match"), "map" in mk, dt("match", "map"), note)
        if r.get("piece_failed"):
            print(t("  ⚠ The trace-by-trace matching failed in {0}; the whole one-loop matching was done with "
                    "Matchete's own Match (saved, reused by later runs)", r["piece_failed"]))
        _row(t("Warsaw basis"), r["rules"] is not None, dt("map", "numeric"),
             t("{0} non-zero coefficients", r['rules']) if r["rules"] is not None else "")
    _row(t("Numerical evaluation"), r["finished"], dt("numeric", "FINISHED"),
         t("max. memory {0:.1f} GB", r['memory_gb']) if r["finished"] and r["memory_gb"] else "")
    if not startup and r["finished"]:
        print(t("  Point evaluated in {0:.1f} s in the kernel that was already running", r["seconds"]))
    if not r["finished"]:
        if r["oom"]:
            print(t("  Stopped on reaching the memory limit ({0:.1f} GB) in: {1}", r['memory_gb'], r['oom']))
            if r["oom"] not in ("X-terms", "MapEffectiveCouplings"):
                print(t("  The previous traces are saved: the same command resumes from there (with a new kernel, without the accumulated memory)."))
        elif r["missing"]:
            print(t("  Cannot find Matchete's internal function '{0}' (another Matchete version?)", r['missing']))
        else:
            _show(r["tail"], 8)
        print(t("  Log: {0}", _rel(r['log'], ws)))
        _note_eft(ws, dest, False)
        return 1
    if r.get("timeouts"):
        print(t("  Warning: {0} coefficients exceeded the evaluation time and were not evaluated (they appear as \"$Timeout\" in the log)", r['timeouts']))
    if r["epsilon"]:
        print(t("  Warning: ε terms remained after removing the poles; they were set to zero"))
    if not r["flavor_expanded"]:
        print(t("  Warning: the flavor indices could not be expanded (see the log)"))
    if not r["sm_numeric"]:
        print(t("  Warning: Matchete's SM values could not be obtained; they remain symbolic"))
    vals = r["values"]
    kind = lambda c: 5 if c in mt.DIM5 else 6 if c in mt.DIM6 else 4
    print()
    n = {d: sum(1 for (c, _) in vals if kind(c) == d) for d in (4, 5, 6)}
    print(t("  Numerical coefficients: {0} of dim. 5, {1} of dim. 6, {2} shifts of renormalizable couplings", n[5], n[6], n[4]) + (t(";  symbolic: {0}", len(r['symbolic'])) if r["symbolic"] else ""))
    sym6 = sorted({c for (c, _) in r["symbolic"] if kind(c) > 4})
    if sym6:
        # a coefficient that stays symbolic is not passed to DsixTools (12 Dec 2026: Matchete's SM mass parameter
        # left the leading C_Hl1 of a vector-like lepton symbolic, and nothing said so)
        print(t("  Warning: {0} coefficients of dimension 5 or 6 stayed symbolic ({1}) and are not passed to DsixTools "
                "(see summary.json, \"symbolic\")", sum(1 for (c, _) in r["symbolic"] if kind(c) > 4),
                ", ".join(sym6[:8]) + (", ..." if len(sym6) > 8 else "")))
    groups = {}
    for (c, idx), v in vals.items():
        if kind(c) > 4:
            groups.setdefault(c, []).append(abs(v))
    for c, xs in sorted(groups.items(), key=lambda kv: (kind(kv[0]), -max(kv[1])))[:15]:
        print(t("    {0:<8} {1:>3} entries   max |C| = {2:.3e} GeV^-{3}", c, len(xs), max(xs), kind(c) - 4))
    if len(groups) > 15:
        print(t("    ... ({0} more operators in summary.json)", len(groups) - 15))
    from . import limitations as _lim
    lims = {}                                           # known limitations met by this point (summary.json)
    near = _lim.near_degenerate_point(model, values, point_name)
    if near:
        _lim.warn("matchete.near_degenerate", lims, near)  # printed already before the run (once per process)
    summary = {"model": name, "order": a.order, "loop": a.loop, "scale_GeV": scale,
               "point_name": point_name,
               "point": {k: js(v) for k, v in values.items()},
               "coefficients": {f"{c}{list(idx)}": [v.real, v.imag] for (c, idx), v in vals.items()},
               "symbolic": {f"{c}{list(idx)}": e for (c, idx), e in r["symbolic"].items()},
               "matching_file": str(matching_file or dest / "matching.m"),
               "matching_mode": "whole" if r.get("whole") else "pieces",
               "piece_failed": r.get("piece_failed")}
    rc = 0
    W = mt.weinberg_matrix(vals)
    if W is not None:
        mnu = -W * mt.V_EW ** 2
        sv = np.sort(np.linalg.svd(mnu, compute_uv=False))
        print(t("  Weinberg: m_ν = -C_llHH v² → singular values ") + ", ".join(f"{x * 1e9:.4g}" for x in sv) + " eV")
        summary["weinberg_singular_eV"] = [x * 1e9 for x in sv]
        try:
            pred = mt.check_formula(model, values)
        except (ValueError, KeyError) as e:
            pred = None
            print(t("  Warning: cannot evaluate matchete.check: {0}", e))
        if pred is not None:
            P, desc = pred
            sa, sb, ratio = mt.compare_singular(mnu, P)
            c, dev = mt.proportional(mnu, P)
            ok = bool(np.all(np.abs(ratio - 1) < 0.02))
            print(f"  {t(desc)}: " + ", ".join(f"{x * 1e9:.4g}" for x in sb) + " eV")
            print(t("    ratio of singular values: ") + ", ".join(f"{x:.4f}" for x in ratio) +
                  f"  {'✓' if ok else '✗'}")
            print(t("    matrix: m_ν(Matchete) = c · m_ν(formula) with c = {0:+.4f}{1:+.4f} i, deviation {2:.1e}", c.real, c.imag, dev))
            summary["check"] = {"formula": desc, "singular_eV": [x * 1e9 for x in sb],
                                "ratio": [float(x) for x in ratio], "c": [c.real, c.imag],
                                "deviation": dev, "ok": ok}
            rc = 0 if ok else 1
    elif (model.eft or {}).get("check"):
        print(t("  Warning: Matchete gives no C_llHH (--order 4 or the operator vanishes?): no comparison"))
        rc = 1
    if lims:
        summary["limitations"] = lims["limitations"]
    (dest / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    _note_eft(ws, dest, True)
    print(t("  Results: {0}", _rel(dest, ws)))
    return rc


def _note_eft(ws, dest, ok):
    """Record a run of Matchete, DsixTools, flavio or smelli in its results folder (hepmate.runinfo)."""
    if ws and dest is not None and not Path(dest).name.endswith("_session"):
        from . import runinfo
        runinfo.note(Path(dest).parent, Path(dest).name, ok)


def _matchete_points(a, ap, model, name, ws, names):
    """``hepmate matchete --points a,b,c``: one Mathematica kernel for all the points. The model
    file, the saved traces and matching.m are shared (``matchete_session/``); each point has its own
    ``matchete_<NAME>/summary.json``."""
    from . import params as pm
    from .steps import matchete as mt
    sdir = ws.results(name, "matchete_session") if ws else Path("matchete_session")
    sdir.mkdir(parents=True, exist_ok=True)
    print(t("EFT (Matchete) · {0}", name) + t(" · {0} points in one session", len(names)))
    try:
        text = mt.render_model(model)
    except mt.Unsupported as e:
        return _fail(t("Cannot translate this model to Matchete: {0}", e), 2)
    mfile = sdir / f"{name}_Matchete.m"
    mfile.write_text(text, encoding="utf-8")
    print(t("  Matchete model: {0}", _rel(mfile, ws)))
    if a.only_model:
        return 0
    pts = []
    for pn in names:                    # everything that can be wrong with a point, before starting the kernel
        try:
            values, scale = mt.point(model, pn)
        except ValueError as e:
            return _fail(str(e), 2)
        miss = mt.missing_values(model, values)
        if miss:
            print(t("  Warning: no value in matchete.point (they remain symbolic): {0}", ', '.join(miss)))
        from . import limitations as _lim
        near = _lim.near_degenerate_point(model, values, pn)
        if near:                                        # before the kernel starts: it may not come back
            _lim.warn("matchete.near_degenerate", None, near)
        pts.append((pn, values, a.scale or scale))
    mdir, wolfram, rc = _matchete_tools(a, ap, ws)
    if rc:
        return rc
    pdir = mt.pieces_dir(sdir, text, a.order, a.loop)
    if a.restart and pdir.exists():
        old = pdir.with_name(pdir.name + f".old-{int(time.time())}")
        pdir.rename(old)
        print(t("  Previous traces set aside in {0}", _rel(old, ws)))
    total = mt.memory_total()
    cap = a.max_memory * 2 ** 30 if a.max_memory else (0.7 * total if total else None)
    script = sdir / "run_matchete_server.wls"
    script.write_text(mt.server_script_text(mdir, mfile, sdir, sdir / "session", a.order, a.loop, pdir, cap,
                                              whole=a.whole),
                      encoding="utf-8")
    saved = len(list(pdir.glob("*-*.m")) + list(pdir.glob("tree.m"))) if pdir.exists() else 0
    print(t("  Matching: {0} loop(s), dimension ≤ {1}", a.loop, a.order) + (t(", max. memory {0:.1f} GB", cap / 2 ** 30) if cap else ""))
    if saved:
        print(t("  Reusing {0} traces already computed ({1})", saved, _rel(pdir, ws)))
    progress = _matchete_progress()
    rc, t0 = 0, time.monotonic()
    sess = mt.Session(wolfram, script.resolve(), sdir, sdir / "session", recycle_after=a.recycle_after,
                      progress=progress)
    try:
        sess.start()
        if sys.stdout.isatty():
            print("\r" + " " * 100 + "\r", end="")
        print(t("  Kernel ready in {0:.0f} s", time.monotonic() - t0))
        for k, (pn, values, scale) in enumerate(pts):
            print()
            print(t("  Point: {0} ({1})", pn, t("parameters: of the YAML") if pn == pm.BASE else t("points: of the YAML"))
                  + t(", scale {0:g} GeV", scale))
            sm_only = pm.sm_only(model, pm.read(model, point=pn))
            if sm_only:
                print(t("  ℹ {0}: used by SPheno only; the EFT chain uses Matchete's own SM parameters",
                        ", ".join(sm_only)))
            dest = ws.results(name, f"matchete_{pn}") if ws else Path(f"matchete_{pn}")
            dest.mkdir(parents=True, exist_ok=True)
            try:
                r = sess.evaluate(values, scale)
            except mt.SessionError as e:
                _matchete_results(model, name, a, e.result, values, scale, pn, dest, ws)
                return 1
            rc = max(rc, _matchete_results(model, name, a, r, values, scale, pn, dest, ws,
                                           matching_file=sdir / "matching.m", startup=k == 0))
    except mt.SessionError as e:
        if sys.stdout.isatty():
            print("\r" + " " * 100 + "\r", end="")
        return _matchete_results(model, name, a, e.result, pts[0][1], pts[0][2], pts[0][0], sdir, ws)
    except RuntimeError as e:
        return _fail(str(e), 2)
    except KeyboardInterrupt:
        print(t("\n  Interrupted. The traces already computed are saved: the same command resumes from there."))
        return 130
    finally:
        sess.close(kill=sys.exc_info()[0] is not None)
    print()
    print(t("  {0} points in {1:.0f} s with {2} Mathematica kernel(s)", len(pts), time.monotonic() - t0, sess.starts))
    return rc


def matchete_main(argv):
    import numpy as np
    from .sarah_gen import model_name
    from .steps import matchete as mt

    ap = argparse.ArgumentParser(prog="hepmate matchete",
                                 description=t("One-loop matching onto the SMEFT (Warsaw basis) with Matchete: writes the model file, integrates out the new fields and evaluates the Wilson coefficients at the 'matchete:' point of the YAML"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--order", type=int, default=6, choices=(5, 6),
                    help=t("maximum operator dimension (5: Weinberg only, much faster; def. 6)"))
    ap.add_argument("--loop", type=int, default=1, choices=(0, 1), help=t("loop order (def. 1)"))
    ap.add_argument("--scale", type=float, help=t("matching scale in GeV (def.: matchete.scale or the lightest heavy mass)"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("named point of the points: block (def.: matchete.point of the YAML, else the base point); "
                           "results in matchete_<NAME>/, which the later steps do not read"))
    ap.add_argument("--points", metavar="NAME,NAME,...",
                    help=t("evaluate several named points of the points: block in one Mathematica session (the "
                           "matching is done once); results in matchete_<NAME>/ for each, shared work in matchete_session/"))
    ap.add_argument("--recycle-after", type=int, metavar="N",
                    help=t("with --points: restart the Mathematica kernel after N points (def.: never)"))
    ap.add_argument("--only-model", action="store_true", help=t("only write the Matchete model file"))
    ap.add_argument("--max-memory", type=float, metavar="GB",
                    help=t("maximum kernel memory; when exceeded it stops cleanly (def.: 70%% of the RAM)"))
    ap.add_argument("--restart", action="store_true",
                    help=t("do not reuse the traces already computed (by default it resumes where it left off)"))
    ap.add_argument("--whole", action="store_true",
                    help=t("one-loop matching with Matchete's Match in one piece instead of trace by trace (no resuming; "
                           "used anyway when the trace-by-trace matching fails)"))
    ap.add_argument("--matchete-dir", help=t("Matchete folder (def.: the copy in the work folder)"))
    ap.add_argument("--wolframscript", help=t("path to wolframscript (def.: the one in workspace.yaml)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    from . import params as pm
    try:
        pname = pm.check_point(model, a.point) if a.point else None
        names = list(dict.fromkeys(pm.check_point(model, x.strip()) for x in a.points.split(",") if x.strip())) \
            if a.points else []
    except ValueError as e:
        return _fail(str(e), 2)
    if a.points and (a.point or not names):
        return _fail(t("--points takes a list of names and is an alternative to --point"), 2)
    if names:
        return _matchete_points(a, ap, model, name, ws, names)
    dest = ws.results(name, "matchete" if pname is None else f"matchete_{pname}") if ws else Path("matchete_out")
    dest.mkdir(parents=True, exist_ok=True)
    print(t("EFT (Matchete) · {0}", name))
    try:
        text = mt.render_model(model)
    except mt.Unsupported as e:
        return _fail(t("Cannot translate this model to Matchete: {0}", e), 2)
    mfile = dest / f"{name}_Matchete.m"
    mfile.write_text(text, encoding="utf-8")
    print(t("  Matchete model: {0}", _rel(mfile, ws)))
    if a.only_model:
        return 0
    try:
        values, scale = mt.point(model, pname)
    except ValueError as e:
        return _fail(str(e), 2)
    scale = a.scale or scale
    src = mt.point_source(model, pname)
    point_name = pname or pm.eft_point(model)
    from . import limitations as _lim
    near = _lim.near_degenerate_point(model, values, point_name)
    if near:                                            # before the run: the kernel may not come back
        _lim.warn("matchete.near_degenerate", None, near)
    if src == "parameters" or (src or "").startswith("points."):
        print(t("  Point: {0} ({1})", point_name,
                t("parameters: of the YAML") if src == "parameters" else t("points: of the YAML")))
        sm_only = pm.sm_only(model, pm.read(model, point=point_name))
        if sm_only:
            print(t("  ℹ {0}: used by SPheno only; the EFT chain uses Matchete's own SM parameters",
                    ", ".join(sm_only)))
    miss = mt.missing_values(model, values)
    if miss:
        print(t("  Warning: no value in matchete.point (they remain symbolic): {0}", ', '.join(miss)))
    mdir, wolfram, rc = _matchete_tools(a, ap, ws)
    if rc:
        return rc
    script = dest / "run_matchete.wls"
    pdir = mt.pieces_dir(dest, text, a.order, a.loop)
    if a.restart and pdir.exists():
        old = pdir.with_name(pdir.name + f".old-{int(time.time())}")
        pdir.rename(old)
        print(t("  Previous traces set aside in {0}", _rel(old, ws)))
    total = mt.memory_total()
    cap = a.max_memory * 2 ** 30 if a.max_memory else (0.7 * total if total else None)
    script.write_text(mt.script_text(mdir, mfile, dest, a.order, a.loop, values, scale, pdir, cap, whole=a.whole),
                      encoding="utf-8")
    saved = len(list(pdir.glob("*-*.m")) + list(pdir.glob("tree.m"))) if pdir.exists() else 0
    print(t("  Matching: {0} loop(s), dimension ≤ {1}, scale {2:g} GeV", a.loop, a.order, scale)
          + (t(", max. memory {0:.1f} GB", cap / 2 ** 30) if cap else ""))
    if saved:
        print(t("  Reusing {0} traces already computed ({1})", saved, _rel(pdir, ws)))
    progress = _matchete_progress()
    try:
        r = mt.run(wolfram, script.resolve(), dest, progress=progress)
    except RuntimeError as e:
        return _fail(str(e), 2)
    except KeyboardInterrupt:
        print(t("\n  Interrupted. The traces already computed are saved: the same command resumes from there."))
        return 130
    if sys.stdout.isatty():
        print("\r" + " " * 100 + "\r", end="")
    return _matchete_results(model, name, a, r, values, scale, point_name, dest, ws)


# ----------------------------------------------------------------------------- dsix
def dsixtools_main(argv):
    import numpy as np
    from .steps import dsixtools as dx
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate dsixtools",
                                 description=t("Runs the SMEFT Wilson coefficients (computed by 'matchete') with DsixTools: SMEFT RGEs down to the electroweak scale, matching to the LEFT and LEFT RGEs; gives m_ν and BR(μ→eγ)"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--uv-scale", type=float, help=t("input scale of the coefficients in GeV (def.: the matching scale)"))
    ap.add_argument("--ew-scale", type=float, default=91.1876, help=t("electroweak scale in GeV (def. 91.1876)"))
    ap.add_argument("--low-scale", type=float, default=2.0, help=t("low LEFT scale in GeV (def. 2)"))
    ap.add_argument("--sm-input", help=t("DsixTools SMInput.dat file (def.: the one in the DsixTools copy)"))
    ap.add_argument("--dsixtools-dir", help=t("DsixTools folder (def.: the copy in the work folder)"))
    ap.add_argument("--only-input", action="store_true", help=t("only write the DsixTools input files"))
    ap.add_argument("--wolframscript", help=t("path to wolframscript (def.: the one in workspace.yaml)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    eft_dir = ws.results(name, "matchete") if ws else Path("matchete_out")
    dest = ws.results(name, "dsixtools") if ws else Path("dsixtools_out")
    sfile = eft_dir / "summary.json"
    print(t("DsixTools · {0}", name))
    if not sfile.is_file():
        return _fail(t("{0} is missing: first run 'hepmate matchete' on this model.", _rel(sfile, ws)), 2)
    summary = json.loads(sfile.read_text(encoding="utf-8"))
    coeffs = dx.parse_coefficients(summary)
    if not coeffs:
        return _fail(t("summary.json contains no dim. 5 or 6 operator coefficients."), 2)
    ddir = a.dsixtools_dir or (str(ws.dsixtools) if ws and ws.dsixtools else None)
    if not ddir:
        if ws:
            return _fail(t("The work folder has no DsixTools. Add it with:\n  python -m hepmate init {0} --dsixtools-src <your DsixTools>", ws.root), 2)
        ap.error(t("give --dsixtools-dir (or work inside a work folder)"))
    if ws:
        try:
            ws.require_inside(ddir, t("The DsixTools folder"))
        except PermissionError as e:
            return _fail(str(e), 4)
    ddir = Path(ddir)
    if not (ddir / "DsixTools.m").is_file():
        return _fail(t("{0} does not contain DsixTools.m", ddir), 3)
    uv = a.uv_scale or summary.get("scale_GeV")
    dest.mkdir(parents=True, exist_ok=True)
    text, n = dx.wcs_text(coeffs)
    (dest / "WCsInput-SMEFT.dat").write_text(text, encoding="utf-8")
    (dest / "Options.dat").write_text(dx.options_text(uv, a.ew_scale, a.low_scale), encoding="utf-8")
    sm = Path(a.sm_input) if a.sm_input else ddir / "IO" / "SMInput.dat"
    if not sm.is_file():
        return _fail(t("Cannot find {0} (use --sm-input)", sm), 3)
    shutil.copy(sm, dest / "SMInput.dat")
    q = ddir / "IO" / "QCDQEDInput.dat"
    if q.is_file():
        shutil.copy(q, dest / "QCDQEDInput.dat")
    script = dest / "run_dsixtools.wls"
    script.write_text(dx.script_text(ddir, dest), encoding="utf-8")
    ops = sorted({c for (c, _) in coeffs})
    print(t("  Input: {0} values in {1} operators, scale {2:g} GeV → {3}", n, len(ops), uv, _rel(dest / 'WCsInput-SMEFT.dat', ws)))
    if a.only_input:
        return 0
    wolfram = a.wolframscript or (ws.wolframscript if ws else "wolframscript")
    try:
        r = dx.run(wolfram, script, dest)
    except RuntimeError as e:
        return _fail(str(e), 3)
    _row(t("Reading the input"), r["read"], None)
    _row(t("RunDsixTools"), r["ran"], r["seconds"])
    _row(t("Export"), r["finished"], None)
    if not r["finished"]:
        _show(r["messages"] or r["tail"], 8)
        print(t("  Log: {0}", _rel(r['log'], ws)))
        return 1
    files = {k: dest / f for k, f in (("smeft", "Output_SMEFTrunner.dat"), ("left_ew", "Output_EWmatcher.dat"),
                                       ("left_low", "Output_LEFTrunner.dat"))}
    miss = [f.name for f in files.values() if not f.is_file()]
    if miss:
        print(t("  Output files missing: ") + ", ".join(miss))
        _show(r["messages"] or r["tail"], 6)
        return 1
    out = {k: dx.parse_slha(f) for k, f in files.items()}
    from . import limitations as _lim
    lims = {}                                           # known limitations met by this run (summary.json)
    if r.get("input_fixed"):
        _lim.warn("dsixtools.input_fix", lims, _rel(r["log"], ws), program_dir=ddir)
    if dx.chl1_differs(dx.hermitian(coeffs)):
        _lim.warn("dsixtools.chl1_matching", lims, t("C_Hl1 differs from C_Hl3"), program_dir=ddir)

    def sym(M):
        M = M.copy()
        for i in range(3):
            for j in range(i):
                if M[i, j] == 0:
                    M[i, j] = M[j, i]
        return M
    res = {"model": name, "uv_scale_GeV": uv, "ew_scale_GeV": a.ew_scale, "low_scale_GeV": a.low_scale,
           "n_input": n, "operators": ops, "rge_method": dx.RGE_METHOD}
    if lims:
        res["limitations"] = lims["limitations"]
    rc = 0
    W_uv = np.zeros((3, 3), complex)
    for (c, idx), v in dx.complete(coeffs).items():
        if c == "cllHH" and len(idx) == 2:
            W_uv[idx[0] - 1, idx[1] - 1] = v
    W_ew = sym(dx.matrix(out["smeft"], "WCLLHH"))
    print()
    if np.any(W_uv) and np.any(W_ew):
        sv_uv = np.sort(np.linalg.svd(-W_uv * dx.V_EW ** 2, compute_uv=False)) * 1e9
        sv_ew = np.sort(np.linalg.svd(-W_ew * dx.V_EW ** 2, compute_uv=False)) * 1e9
        print(t("  m_ν = -C_llHH v²  (singular values, eV)"))
        print(t("    at {0:g} GeV:  ", uv) + ", ".join(f"{x:.4g}" for x in sv_uv))
        print(t("    at {0:g} GeV: ", a.ew_scale) + ", ".join(f"{x:.4g}" for x in sv_ew) + t("   (after the SMEFT running)"))
        res["mnu_uv_eV"] = [float(x) for x in sv_uv]
        res["mnu_ew_eV"] = [float(x) for x in sv_ew]
    elif np.any(W_uv):
        print(t("  Warning: DsixTools does not return C_llHH at the EW scale"))
    Leg = dx.matrix(out["left_low"], "WCEGAMMA")
    if not np.any(Leg):
        Leg = dx.matrix(out["left_ew"], "WCEGAMMA")
    br = dx.br_mu_to_e_gamma(Leg)
    print(t("  BR(μ→eγ) = {0:.3e}   (from L_eγ of the LEFT, JMS convention; |L_12| = {1:.3e}, |L_21| = {2:.3e} GeV⁻¹)", br, abs(Leg[0, 1]), abs(Leg[1, 0])))
    res["br_mu_e_gamma"] = br
    from . import params as pm
    res["point_name"] = summary.get("point_name") or pm.eft_point(model)
    spc_dir = "spheno" if res["point_name"] == pm.BASE else "spheno_matchete"
    spc = (ws.results(name, spc_dir) / f"SPheno.spc.{name}") if ws else None
    if spc is not None and spc.is_file():
        from . import slha as _slha
        ref = _slha.read(spc).get("FLAVORKITLFV", 701, default=None)
        if ref:
            print(t("  SPheno (same point): BR(μ→eγ) = {0:.3e}   EFT/SPheno ratio = {1:.3f}", ref, br / ref))
            res["br_mu_e_gamma_spheno"] = ref
    elif ws:
        print(t("  (to compare with SPheno at this point: python -m hepmate spheno {0} --run {1})", a.spec,
                "" if res["point_name"] == pm.BASE else "--matchete-point"))
    res["Legamma"] = [[[z.real, z.imag] for z in row] for row in Leg]
    (dest / "summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    _note_eft(ws, dest, True)
    print(t("  Results: {0}", _rel(dest, ws)))
    return rc


# ----------------------------------------------------------------------------- flavio
def _py_names(a, model):
    """Names of the points of ``--points`` (checked against the YAML), or [] without the option."""
    from . import params as pm
    if not a.points:
        return []
    names = list(dict.fromkeys(pm.check_point(model, x.strip()) for x in a.points.split(",") if x.strip()))
    if not names:
        raise ValueError(t("--points takes a list of names"))
    return names


def _py_points(kind, a, ws, name, names, module, settings, extra, report, prepare=None):
    """``hepmate flavio|smelli --points a,b,c``: one Python process for all the points, started once (for
    smelli the GlobalLikelihood is built once). The coefficients of each point are those of
    ``matchete_<NAME>/summary.json`` (``hepmate matchete --points``); the results go to ``<kind>_<NAME>/``."""
    from .steps import pysession as ps
    pts = []
    for pn in names:
        sfile = (ws.results(name, f"matchete_{pn}") if ws else Path(f"matchete_{pn}")) / "summary.json"
        if not sfile.is_file():
            return _fail(t("{0} is missing: first run 'hepmate matchete --points {1}' on this model.",
                           _rel(sfile, ws), a.points), 2)
        summary = json.loads(sfile.read_text(encoding="utf-8"))
        dest = ws.results(name, f"{kind}_{pn}") if ws else Path(f"{kind}_{pn}")
        dest.mkdir(parents=True, exist_ok=True)
        scale = a.scale or summary.get("scale_GeV")
        pts.append((pn, summary, dest, scale,
                    {"scale": scale, "coefficients": summary["coefficients"],
                     "wcxf": str(dest / "wc_smeft_warsaw.json"), **extra}))
    runner = None
    if prepare is not None:                         # DsixTools, the runner of flavio (one kernel for all the points)
        try:
            runner = prepare("start", None, None, None)
        except RuntimeError as e:
            return _fail(str(e), 3)
    py = a.python or (ws.flavio_python if ws and ws.flavio_python else "python3")
    sdir = ws.results(name, f"{kind}_session") if ws else Path(f"{kind}_session")
    sdir.mkdir(parents=True, exist_ok=True)
    print((t("flavio · {0}", name) if kind == "flavio" else t("smelli · {0}", name))
          + t(" · {0} points in one session", len(pts)))
    if kind == "smelli":
        print(t("  Computing the likelihood (may take several minutes)..."), flush=True)
    t0, rc = time.monotonic(), 0
    sess = ps.PySession(py, module, sdir, sdir / "session", settings=settings,
                        recycle_after=a.recycle_after, start_timeout=getattr(a, "timeout", None))
    try:
        try:
            sess.start()
            print(t("  Python process ready in {0:.0f} s", time.monotonic() - t0))
            for pn, summary, dest, scale, cfg in pts:
                print()
                print(t("  Point: {0}", pn))
                if runner is not None:
                    try:
                        cfg = {**prepare(runner, summary, scale, dest), "sm": cfg.get("sm", False)}
                    except RuntimeError as e:
                        print(t("  Point failed: {0}", e))
                        rc = 1
                        continue
                r = sess.evaluate(cfg, timeout=getattr(a, "timeout", None))
                r.update(cfg.get("hepmate") or {})
                if r.get("error"):
                    print(t("  Point failed: {0}", r["error"]))
                    rc = 1
                    continue
                _row((t("DsixTools + flavio") if runner is not None else t("wilson + flavio")) if kind == "flavio"
                     else t("wilson + smelli"), True, None,
                     f"{r['seconds_total']:.1f} s   {r.get('memory_gb', 0):.1f} GB")
                rc = max(rc, report(r, summary, scale, dest))
        except ps.PySessionError as e:
            print("  " + str(e))
            _show(e.tail, 8)
            if e.log:
                print(t("  Log: {0}", _rel(e.log, ws)))
            return 1
        except RuntimeError as e:
            return _fail(str(e), 3)
        except KeyboardInterrupt:
            print(t("  Interrupted."))
            return 130
    finally:
        sess.close(kill=sys.exc_info()[0] is not None)
        if runner is not None:
            runner.close(kill=sys.exc_info()[0] is not None)
    secs = time.monotonic() - t0
    print()
    print(t("  {0} points in {1:.0f} s with {2} Python process(es); start-up {3:.0f} s, {4:.1f} s per point on average",
            len(pts), secs, sess.starts, sess.init_seconds or 0, (secs - (sess.init_seconds or 0)) / len(pts)))
    return rc


def flavio_main(argv):
    import subprocess
    from . import params as pm
    from .steps import flavio_step as fs
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate flavio",
                                 description=t("Flavor observables with flavio from the SMEFT Wilson coefficients (computed by 'matchete'): DsixTools runs the SMEFT, matches onto the LEFT and runs it to the scale of each observable, and flavio computes the observables (with --runner wilson, flavio's library wilson does the running and the matching)"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--obs", action="append", metavar="OBSERVABLE",
                    help=t("flavio observable, e.g. 'BR(mu->egamma)' (repeatable; def.: muon and tau LFV)"))
    ap.add_argument("--runner", choices=("dsixtools", "wilson"), default="dsixtools",
                    help=t("what runs the coefficients down to the observables: dsixtools (def.) or wilson"))
    ap.add_argument("--low-scale", type=float, metavar="GeV",
                    help=t("with DsixTools: the scale of the LEFT given to flavio for every observable (def.: 1 GeV for "
                           "muon observables, 1.8 GeV for tau ones, 2 GeV for the others, flavio's own scales)"))
    ap.add_argument("--scale", type=float, help=t("scale of the coefficients in GeV (def.: the matching scale)"))
    ap.add_argument("--points", metavar="NAME,NAME,...",
                    help=t("points of the YAML, in one Python process (after 'hepmate matchete --points')"))
    ap.add_argument("--recycle-after", type=int, metavar="N",
                    help=t("with --points: restart the Python process after N points (def.: never)"))
    ap.add_argument("--python", help=t("python with flavio and wilson (def.: the one in workspace.yaml or python3)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    try:
        names = _py_names(a, model)
    except ValueError as e:
        return _fail(str(e), 2)
    if names:
        extra = {"observables": a.obs, "sm": True} if a.obs else {"sm": True}
        prepare = None
        if a.runner == "dsixtools":
            def prepare(runner, summary, scale, dest):
                if runner == "start":
                    return _dsix_runner(a, ws, (ws.results(name, "flavio_session") if ws else Path("flavio_session"))
                                        / "dsixtools").start()
                return _dsix_cfg(a, runner, summary, scale, dest)
        return _py_points("flavio", a, ws, name, names, "flavio_run", {}, extra,
                          lambda res, summary, scale, dest: _flavio_report(
                              res, summary, scale, dest, ws, name, point=summary.get("point_name"),
                              eft_point=pm.eft_point(model)), prepare=prepare)
    eft_dir = ws.results(name, "matchete") if ws else Path("matchete_out")
    dest = ws.results(name, "flavio") if ws else Path("flavio_out")
    sfile = eft_dir / "summary.json"
    print(t("flavio · {0}", name))
    if not sfile.is_file():
        return _fail(t("{0} is missing: first run 'hepmate matchete' on this model.", _rel(sfile, ws)), 2)
    summary = json.loads(sfile.read_text(encoding="utf-8"))
    py = a.python or (ws.flavio_python if ws and ws.flavio_python else "python3")
    dest.mkdir(parents=True, exist_ok=True)
    scale = a.scale or summary.get("scale_GeV")
    cfg = {"scale": scale, "coefficients": summary["coefficients"], "wcxf": str(dest / "wc_smeft_warsaw.json")}
    if a.obs:
        cfg["observables"] = a.obs
    if a.runner == "dsixtools":
        runner = None
        t_d = time.monotonic()
        try:
            runner = _dsix_runner(a, ws, dest / "dsixtools").start()
            cfg = _dsix_cfg(a, runner, summary, scale, dest)
        except RuntimeError as e:
            _row(t("DsixTools (SMEFT → LEFT)"), False, round(time.monotonic() - t_d))
            return _fail(str(e), 3 if runner is None else 1)
        finally:
            if runner is not None:
                runner.close()
        _row(t("DsixTools (SMEFT → LEFT)"), True, round(time.monotonic() - t_d))
    cfg["sm"] = True                                # flavio's SM prediction and the ratio, for the table
    (dest / "flavio_input.json").write_text(json.dumps(cfg), encoding="utf-8")
    out_file = dest / "flavio_output.json"
    if out_file.exists():
        out_file.unlink()
    t0 = time.monotonic()
    try:
        p = subprocess.run([py, str(Path(fs.__file__).with_name("flavio_run.py")), str(dest / "flavio_input.json"),
                            str(out_file)], cwd=dest, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return _fail(t("'{0}' not found", py), 3)
    (dest / "flavio.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
    secs = round(time.monotonic() - t0)
    ok = p.returncode == 0 and out_file.is_file()
    _row(t("flavio") if a.runner == "dsixtools" else t("wilson + flavio"), ok, secs)
    if not ok:
        _show([ln for ln in (p.stderr or p.stdout).splitlines() if ln.strip()][-8:], 8)
        print(t("  Log: {0}", _rel(dest / 'flavio.log', ws)))
        return 1
    res = json.loads(out_file.read_text(encoding="utf-8"))
    res.update(cfg.get("hepmate") or {})
    return _flavio_report(res, summary, scale, dest, ws, name)


def _dsix_runner(a, ws, workdir):
    """DsixTools as the runner of 'hepmate flavio' (steps/dsixtools.Runner), not started."""
    from .steps import dsixtools as dx
    ddir = ws.dsixtools if ws and ws.dsixtools else None
    if not ddir or not (Path(ddir) / "DsixTools.m").is_file():
        raise RuntimeError(t("The work folder has no DsixTools, the runner of flavio's predictions. Add it with "
                             "'hepmate get dsixtools' (or 'hepmate init {0} --dsixtools-src <your DsixTools>'), or use "
                             "--runner wilson", ws.root if ws else "."))
    wolfram = ws.wolframscript if ws and ws.wolframscript else "wolframscript"
    return dx.Runner(ddir, wolfram, workdir, recycle_after=getattr(a, "recycle_after", None))


def _dsix_cfg(a, runner, summary, scale, dest):
    """The input of flavio_run with the LEFT of DsixTools at the scale of each observable (one point)."""
    from .steps import dsixtools as dx
    from .steps.flavio_run import DEFAULT_OBS
    obs = list(a.obs or DEFAULT_OBS)
    at = dx.scales_for(obs, getattr(a, "low_scale", None))
    no_sm = dx.no_sm_sectors(obs)
    try:
        wet, info = runner.wet(summary["coefficients"], scale, set(at.values()), no_sm=no_sm)
    except dx.RunnerError as e:
        raise RuntimeError(str(e) + (t(" (log: {0})", e.log) if e.log else "")) from None
    return {"wet": {repr(s): {k: [v.real, v.imag] for k, v in vals.items()} for s, vals in wet.items()},
            "obs_scales": {o: repr(float(x)) for o, x in at.items()}, "observables": obs, "wcxf_dir": str(dest),
            "hepmate": {"runner": "dsixtools", "dsixtools_version": info.get("dsixtools_version"),
                        "below_precision": info.get("below_precision"),
                        "dsixtools_limitations": info.get("limitations") or [],
                        "no_sm_sectors": sorted(no_sm) if no_sm else None,
                        "left_scales": sorted({float(x) for x in at.values()})}}


def _flavio_report(res, summary, scale, dest, ws, name, point=None, eft_point=None):
    """Print the flavio result of one point and write its ``summary.json``; returns the exit code."""
    from .eftchain import sector_names
    from .steps import flavio_step as fs
    if res.get("runner") == "dsixtools" or "scales" in res:
        res["runner"] = "dsixtools"
        print(t("  DsixTools {0} from {1:g} GeV to the LEFT at {2} GeV (WET, JMS basis, the SM part subtracted); "
                "flavio {3}, wilson {4} (only to translate the basis)", res.get("dsixtools_version") or "?", scale,
                ", ".join(f"{x:g}" for x in res.get("left_scales") or []), res['versions']['flavio'],
                res['versions']['wilson']) if not res.get("no_sm_sectors") else
              t("  DsixTools {0} from {1:g} GeV to the LEFT at {2} GeV (WET, JMS basis, only the coefficients of {3}, "
                "which have no SM part); flavio {4}, wilson {5} (only to translate the basis)",
                res.get("dsixtools_version") or "?", scale, ", ".join(f"{x:g}" for x in res.get("left_scales") or []),
                sector_names(res["no_sm_sectors"]), res['versions']['flavio'], res['versions']['wilson']))
        if res.get("dropped"):
            print(t("  {0} LEFT coefficients of DsixTools are not in the WCxf JMS basis and are not passed to flavio "
                    "(e.g. {1})", len(res["dropped"]), ", ".join(res["dropped"][:3])))
        from . import limitations as _lim
        for lid in res.pop("dsixtools_limitations", None) or ():
            _lim.warn(lid, res, t("C_Hl1 differs from C_Hl3") if lid == "dsixtools.chl1_matching" else None)
    else:
        res["runner"] = "wilson"
        print(t("  flavio {0}, wilson {1}; {2} WCxf coefficients at {3:g} GeV (SMEFT, Warsaw basis)", res['versions']['flavio'], res['versions']['wilson'], res['n_wcxf'], scale))
    for w in res["warnings"][:5]:
        print(t("  Warning:"), w)
    refs = fs.references(ws, name, point, eft_point)
    sm, ratios = res.get("sm_values") or {}, res.get("ratios") or {}
    with_sm = any(o in ratios for o in res["values"])
    print()
    print(f"  {'observable':<20}{'flavio':>12}" + (f"{'SM':>12}{t('ratio'):>9}" if with_sm else "")
          + "".join(f"{k:>14}" for k in refs["names"]))
    for obs, v in res["values"].items():
        cells = ""
        for k in refs["names"]:
            r = refs["values"].get(k, {}).get(obs.replace(" ", ""))
            cells += f"{r:>14.3e}" if r else f"{'':>14}"
        smc = ""
        if with_sm:
            smc = (f"{sm[obs]:>12.3e}" if obs in sm else f"{'':>12}") + (f"{ratios[obs]:>9.4f}" if obs in ratios
                                                                         else f"{'':>9}")
        print(f"  {obs:<20}{v:>12.3e}{smc}{cells}")
    for obs, e in res["errors"].items():
        print(f"  {obs:<20}  ✗ {e}")
    for k in refs["names"]:
        for obs, v in res["values"].items():
            r = refs["values"].get(k, {}).get(obs.replace(" ", ""))
            if r and obs == "BR(mu->egamma)":
                print(t("  ratio flavio/{0} in BR(μ→eγ): {1:.3f}", k, v / r))
    if with_sm:
        print(t("  SM: flavio's SM prediction of the same observable (its own inputs and scales); ratio = flavio / SM"))
    res["references"] = refs["values"]
    if summary.get("point_name"):
        res["point_name"] = summary["point_name"]          # the point of the Matchete run it started from
    (dest / "summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    _note_eft(ws, dest, not (res["errors"] and not res["values"]))
    print(t("  Results: {0}", _rel(dest, ws)))
    return 1 if res["errors"] and not res["values"] else 0

# ----------------------------------------------------------------------------- smelli
def smelli_main(argv):
    import subprocess
    from .steps import smelli_step as ss
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate smelli",
                                 description=t("Global likelihood of the flavor and electroweak data versus the SM (smelli) for the SMEFT Wilson coefficients computed by 'matchete'. It may take several minutes"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--include", action="append", metavar="SECTOR",
                    help=t("only these smelli sectors, e.g. lfv, ewpt, lept (repeatable)"))
    ap.add_argument("--exclude", action="append", metavar="SECTOR", help=t("exclude these sectors (repeatable)"))
    ap.add_argument("--fix-ckm", action="store_true", help=t("fix the CKM to the SM values (faster, less consistent)"))
    ap.add_argument("--top", type=int, default=15, help=t("number of observables shown (def. 15)"))
    ap.add_argument("--min-pull", type=float, default=0.0, help=t("show only observables with |pull SM| above this"))
    ap.add_argument("--scale", type=float, help=t("scale of the coefficients in GeV (def.: the matching scale)"))
    ap.add_argument("--python", help=t("python with smelli, flavio and wilson (def.: the one in workspace.yaml or python3)"))
    ap.add_argument("--timeout", type=float, default=7200, help=t("maximum seconds (def. 7200)"))
    ap.add_argument("--points", metavar="NAME,NAME,...",
                    help=t("points of the YAML, in one Python process (after 'hepmate matchete --points')"))
    ap.add_argument("--recycle-after", type=int, metavar="N",
                    help=t("with --points: restart the Python process after N points (def.: never)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    try:
        names = _py_names(a, model)
    except ValueError as e:
        return _fail(str(e), 2)
    if names:
        settings = {"fix_ckm": a.fix_ckm, "include": [ss.likelihood_file(x) for x in a.include] if a.include else None,
                    "exclude": [ss.likelihood_file(x) for x in a.exclude] if a.exclude else None}
        return _py_points("smelli", a, ws, name, names, "smelli_run", settings,
                          {"top": a.top, "min_pull": a.min_pull},
                          lambda res, summary, scale, dest: _smelli_report(res, summary, scale, dest, ws, a.top))
    eft_dir = ws.results(name, "matchete") if ws else Path("matchete_out")
    dest = ws.results(name, "smelli") if ws else Path("smelli_out")
    sfile = eft_dir / "summary.json"
    print(t("smelli · {0}", name))
    if not sfile.is_file():
        return _fail(t("{0} is missing: first run 'hepmate matchete' on this model.", _rel(sfile, ws)), 2)
    summary = json.loads(sfile.read_text(encoding="utf-8"))
    py = a.python or (ws.flavio_python if ws and ws.flavio_python else "python3")
    dest.mkdir(parents=True, exist_ok=True)
    scale = a.scale or summary.get("scale_GeV")
    cfg = {"scale": scale, "coefficients": summary["coefficients"], "wcxf": str(dest / "wc_smeft_warsaw.json"),
           "fix_ckm": a.fix_ckm, "top": a.top, "min_pull": a.min_pull}
    if a.include:
        cfg["include"] = [ss.likelihood_file(x) for x in a.include]
    if a.exclude:
        cfg["exclude"] = [ss.likelihood_file(x) for x in a.exclude]
    (dest / "smelli_input.json").write_text(json.dumps(cfg), encoding="utf-8")
    out_file = dest / "smelli_output.json"
    if out_file.exists():
        out_file.unlink()
    print(t("  Computing the likelihood (may take several minutes)..."), flush=True)
    t0 = time.monotonic()
    try:
        p = subprocess.run([py, str(Path(ss.__file__).with_name("smelli_run.py")), str(dest / "smelli_input.json"),
                            str(out_file)], cwd=dest, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=a.timeout)
    except FileNotFoundError:
        return _fail(t("'{0}' not found", py), 3)
    except subprocess.TimeoutExpired:
        return _fail(t("smelli did not finish in {0:g} s (use --timeout, --fix-ckm or --include to shorten it)", a.timeout), 1)
    (dest / "smelli.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
    secs = round(time.monotonic() - t0)
    ok = p.returncode == 0 and out_file.is_file()
    _row(t("wilson + smelli"), ok, secs)
    if not ok:
        _show([ln for ln in (p.stderr or p.stdout).splitlines() if ln.strip()][-8:], 8)
        print(t("  Log: {0}", _rel(dest / 'smelli.log', ws)))
        return 1
    res = json.loads(out_file.read_text(encoding="utf-8"))
    return _smelli_report(res, summary, scale, dest, ws, a.top)

# ----------------------------------------------------------------------------- higgstools
def higgstools_main(argv):
    import subprocess
    from . import params as pm
    from .steps import higgstools as ht
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate higgstools",
                                 description=t("Searches for scalars (HiggsBounds) and measurements of the 125 GeV "
                                               "Higgs (HiggsSignals) with HiggsTools, from the HiggsBounds files that "
                                               "'hepmate spheno --run' keeps next to the spectrum"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("use the SPheno run at this named point (spheno_<NAME>/); results in higgstools_<NAME>/"))
    ap.add_argument("--matchete-point", dest="eft_point", action="store_true",
                    help=t("use the SPheno run at the point of the EFT chain (spheno_matchete/)"))
    ap.add_argument("--mass-unc", type=float, default=ht.MASS_UNC, metavar="GeV",
                    help=t("theoretical uncertainty of the masses of the neutral scalars for HiggsSignals (def. {0:g} GeV)",
                           ht.MASS_UNC))
    ap.add_argument("--top", type=int, default=8, help=t("number of measurements shown (def. 8)"))
    ap.add_argument("--python", help=t("python with HiggsTools (def.: the one in workspace.yaml)"))
    ap.add_argument("--timeout", type=float, default=600, help=t("maximum seconds (def. 600)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    if a.point and a.eft_point:
        return _fail(t("--point and --matchete-point are alternatives"), 2)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("hepmate higgstools works inside a work folder (hepmate init)"), 2)
    if not ws.higgstools:
        return _no_tool(ws, "HiggsTools", "higgstools-src")
    py = a.python or ws.higgstools_python
    try:
        pname = pm.check_point(model, a.point) if a.point else pm.BASE
    except ValueError as e:
        return _fail(str(e), 2)
    suffix = "_matchete" if a.eft_point else ("" if pname == pm.BASE else f"_{pname}")
    sdir, dest = ws.results(name, "spheno" + suffix), ws.results(name, "higgstools" + suffix)
    spc, hb5 = sdir / f"SPheno.spc.{name}", sdir / ht.HB5_FOLDER
    spheno_cmd = f"{_cli()} spheno {a.spec} --run" + (" --matchete-point" if a.eft_point else
                                                        (f" --point {pname}" if suffix else ""))
    print(f"HiggsTools · {name}" + t(" · point {0}", "matchete" if a.eft_point else pname))
    if not spc.is_file():
        return _fail(t("{0} is missing: first run '{1}'", _rel(spc, ws), spheno_cmd), 2)
    if not (hb5 / "MH_GammaTot.dat").is_file():
        return _fail(t("{0} has no HiggsBounds files (SPHENOINPUT 76 = 2, set by this HEPmate): run '{1}' again",
                       _rel(sdir, ws), spheno_cmd), 2)
    try:
        neutral, charged = ht.scalar_ids(spc.read_text(encoding="utf-8", errors="replace"), hb5)
    except ValueError as e:
        return _fail(str(e), 2)
    from .workspace import higgstools_dataset_versions
    dv = higgstools_dataset_versions(ws.higgstools)
    dest.mkdir(parents=True, exist_ok=True)
    cfg = {"hbdataset": str(Path(ws.higgstools) / "hbdataset"), "hsdataset": str(Path(ws.higgstools) / "hsdataset"),
           "hb5_dir": str(hb5), "neutral": neutral, "charged": charged, "mass_unc": a.mass_unc,
           "invisible_br": ht.invisible_brs(spc.read_text(encoding="utf-8", errors="replace"), neutral,
                                            ht.neutral_bsm_pdgs(model)),
           "sm_mass": ht.SM_MASS, "top": a.top, "hbdataset_version": dv.get("hbdataset"),
           "hsdataset_version": dv.get("hsdataset")}
    (dest / "higgstools_input.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    out_file = dest / "higgstools_output.json"
    if out_file.exists():
        out_file.unlink()
    t0 = time.monotonic()
    try:
        p = subprocess.run([py, str(Path(ht.__file__).with_name("higgstools_run.py")),
                            str(dest / "higgstools_input.json"), str(out_file)], cwd=dest, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=a.timeout)
    except FileNotFoundError:
        return _fail(t("'{0}' not found", py), 3)
    except subprocess.TimeoutExpired:
        return _fail(t("HiggsTools did not finish in {0:g} s", a.timeout), 1)
    (dest / "higgstools.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
    secs = round(time.monotonic() - t0)
    try:
        res = json.loads(out_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        res = {"ok": False, "error": ([ln for ln in (p.stderr or p.stdout).splitlines() if ln.strip()] or ["?"])[-1]}
    ok = bool(res.get("ok"))
    _row("HiggsBounds + HiggsSignals", ok, secs)
    res.update(model=name, point="matchete" if a.eft_point else pname, spectrum=str(spc))
    if not ok:
        print("  " + str(res.get("error", "")))
        _show([ln for ln in (res.get("traceback") or p.stderr or "").splitlines() if ln.strip()][-6:], 6)
        _write_summary(dest, res)
        _note_eft(ws, dest, False)
        print(t("  Log: {0}", _rel(dest / 'higgstools.log', ws)))
        return 1
    v = res.get("versions") or {}
    print(t("  HiggsTools {0}; HiggsBounds dataset {1} ({2} limits), HiggsSignals dataset {3} ({4} observables)",
            v.get("higgstools") or "?", v.get("hbdataset") or "?", res.get("n_limits") or "?",
            v.get("hsdataset") or "?", res.get("hs_n_observables") or "?"))
    inp = res.get("inputs") or {}
    for i in res.get("neutral", []) + res.get("charged", []):
        m, w = inp.get(f"m_{i}"), inp.get(f"w_{i}")
        if m is not None:
            print(f"  {i}: m = {m:.6g} GeV, Γ = {w or 0.0:.4g} GeV")
    from . import limitations as _limz
    if not _limz.zgamma_relevant(model):        # 15 Dec 2026: warn only when it can change the result
        res["notes"] = [n for n in res.get("notes", []) if not str(n).startswith("zgamma_sm:")]
    for n in res.get("notes", []):
        print("  ℹ " + ht.note_text(n))
        if str(n).startswith("zgamma_sm:"):
            from . import limitations as _lim
            _lim.record(res, "spheno.zgamma", str(n).split(":", 1)[1])
        if str(n).startswith("charged_no_production:"):
            from . import limitations as _lim
            _lim.record(res, "higgstools.charged_production", str(n).split(":", 1)[1])
    print()
    print("  HiggsBounds: " + (t("allowed (95 % C.L.)") if res["hb_allowed"] else t("EXCLUDED (95 % C.L.)")))
    for pid, lim in (res.get("hb_selected") or {}).items():
        if not isinstance(lim, dict):
            continue
        print(t("    {0}: observed ratio {1:.3g} (expected {2:.3g})  {3}  {4} {5}", pid, lim.get("obs_ratio") or 0,
                lim.get("exp_ratio") or 0, lim.get("process", ""), lim.get("collider", ""), lim.get("reference", "")))
    print(t("  HiggsSignals: χ² = {0:.2f} for {1} observables; SM ({2:g} GeV): {3:.2f};  Δχ² = {4:+.3f}",
            res["hs_chi2"], res.get("hs_n_observables") or "?", res["sm_mass"], res["hs_chi2_sm"],
            res["hs_delta_chi2"]))
    print(t("    (theoretical uncertainty of the masses: {0:g} GeV)", res.get("mass_unc") or 0))
    for r in [r for r in res.get("hs_top", []) if abs(r.get("delta", 0)) >= 1e-3]:
        print(f"    Δχ² {r['delta']:+8.3f}   {r['measurement']}")
    res["seconds"]["wall"] = secs
    _write_summary(dest, res)
    _note_eft(ws, dest, True)
    print("  " + ht.verdict(res))
    print(t("  Results: {0}", _rel(dest, ws)))
    return 0


# ----------------------------------------------------------------------------- zprime
def zprime_main(argv):
    import subprocess
    from . import params as pm
    from .steps import zprime as zp
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate zprime",
                                 description=t("LHC searches for a Z' (jj, bb, tt, ee, μμ, ττ, WW, Zh) with Z'-explorer, "
                                               "from the mass and the decays of the Z' in the spectrum of "
                                               "'hepmate spheno --run'"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("use the SPheno run at this named point (spheno_<NAME>/); results in zprime_<NAME>/"))
    ap.add_argument("--matchete-point", dest="eft_point", action="store_true",
                    help=t("use the SPheno run at the point of the EFT chain (spheno_matchete/)"))
    ap.add_argument("--pdg", type=int, help=t("PDG code of the Z' (def.: the state block MASS calls VZp, else 32)"))
    ap.add_argument("--timeout", type=float, default=300, help=t("maximum seconds (def. 300)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    if a.point and a.eft_point:
        return _fail(t("--point and --matchete-point are alternatives"), 2)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("hepmate zprime works inside a work folder (hepmate init)"), 2)
    if not ws.zprime:
        return _no_tool(ws, "Z'-explorer", "zprime-src")
    if not (Path(ws.zprime) / zp.PROGRAM).is_file():
        return _fail(t("{0} has no {1}: Z'-explorer is not compiled. Add it again with:\n  {2} init {3} --zprime-src "
                       "<your Z'-explorer> --force", _rel(ws.zprime, ws), zp.PROGRAM, _cli(), ws.root), 2)
    try:
        pname = pm.check_point(model, a.point) if a.point else pm.BASE
    except ValueError as e:
        return _fail(str(e), 2)
    suffix = "_matchete" if a.eft_point else ("" if pname == pm.BASE else f"_{pname}")
    sdir, dest = ws.results(name, "spheno" + suffix), ws.results(name, "zprime" + suffix)
    spc = sdir / f"SPheno.spc.{name}"
    spheno_cmd = f"{_cli()} spheno {a.spec} --run" + (" --matchete-point" if a.eft_point else
                                                        (f" --point {pname}" if suffix else ""))
    print(f"Z'-explorer · {name}" + t(" · point {0}", "matchete" if a.eft_point else pname))
    if not spc.is_file():
        return _fail(t("{0} is missing: first run '{1}'", _rel(spc, ws), spheno_cmd), 2)
    text = spc.read_text(encoding="utf-8", errors="replace")
    base = {"model": name, "point": "matchete" if a.eft_point else pname, "spectrum": str(spc),
            "version": zp.version(ws.zprime)}
    pdg = zp.find_zprime(text, a.pdg)
    if pdg is None:
        print("  ℹ " + t("no Z' in the spectrum (no state VZp, no PDG {0} in block MASS): nothing to do",
                         a.pdg or zp.PDG_ZP))
        _write_summary(dest, dict(base, ok=True, skipped="no_zprime"))
        _note_eft(ws, dest, True)
        return 0
    try:
        w = zp.partial_widths(text, pdg)
    except ValueError as e:
        _write_summary(dest, dict(base, ok=False, error=str(e)))
        _note_eft(ws, dest, False)
        return _fail("  " + str(e), 1)
    card = zp.card_row(w)
    m_tev = card[0]
    dest.mkdir(parents=True, exist_ok=True)
    run_dir = zp.prepare(ws.zprime, dest / "run", [card])
    t0 = time.monotonic()
    try:
        rc, log = zp.run(ws.zprime, run_dir, a.timeout)
    except subprocess.TimeoutExpired:
        return _fail(t("Z'-explorer did not finish in {0:g} s", a.timeout), 1)
    except OSError as e:
        return _fail(str(e), 3)
    secs = round(time.monotonic() - t0)
    (dest / "zprime.log").write_text(log, encoding="utf-8")
    try:
        outs, wrows = zp.read_output(run_dir)
    except ValueError as e:
        _row("Z'-explorer", False, secs)
        print("  " + str(e) + (t(" (return code {0})", rc) if rc else ""))
        _show([ln for ln in log.splitlines() if ln.strip()][-6:], 6)
        _write_summary(dest, dict(base, ok=False, error=str(e)))
        _note_eft(ws, dest, False)
        print(t("  Log: {0}", _rel(dest / 'zprime.log', ws)))
        return 1
    for f in (run_dir / "incard" / "card_1.dat", run_dir / "output" / "1.dat", run_dir / "extra" / "2.dat"):
        if f.is_file():
            shutil.copy2(f, dest / {"card_1.dat": "zprime_card.dat", "1.dat": "zprime_output.dat",
                                    "2.dat": "zprime_widths.dat"}[f.name])
    rng = zp.in_range(ws.zprime, m_tev)
    j = zp.judge(m_tev, outs[0], wrows[0] if wrows else None, card, rng)
    _row("Z'-explorer", True, secs)
    notes = []
    if w["br_sum"] < 0.999:
        notes.append(t("{0:.2%} of the width is in decays that SPheno does not print (branching ratios below its "
                       "threshold, SPHENOINPUT 12): counted in Γ(xx)", 1 - w["br_sum"]))
    no_production = not any(w["channels"].get(q) for q in zp.PRODUCTION)
    if no_production:
        notes.append(t("the spectrum has no Z' width into u, d, c, s or b (none, or below SPheno's threshold for "
                       "branching ratios): Z'-explorer predicts no production, so S = 0 is not a limit passed with "
                       "margin; at leading order the LHC searches say nothing about this Z'"))
    if w["channels"].get("nunu") or w["xx"] > 0:
        notes.append(t("Z'-explorer has no limit for invisible or other decays (Γ(νν), Γ(xx)): they only widen the Z'"))
    if j["width_check"] is not None and j["width_check"] > zp.WIDTH_TOL:
        notes.append(t("the fermion widths that Z'-explorer computed differ by up to {0:.1%} from those of the "
                       "spectrum: the conversion of the widths into couplings does not match this Z'-explorer",
                       j["width_check"]))
    print(t("  Z' (PDG {0}): M = {1:.6g} GeV, Γ = {2:.4g} GeV (Γ/M = {3:.2%})", pdg, w["mass"], w["total"],
            w["total"] / w["mass"] if w["mass"] else 0))
    shown = [(c, w["channels"][c]) for c in zp.CARD_FERMIONS + ("nunu", "WW", "Zh") if w["channels"].get(c)]
    shown.append(("xx", w["xx"]))
    print("  " + t("partial widths (GeV): ") + ", ".join(f"{zp.LABEL.get(c, c)} {g:.3g}" for c, g in shown if g))
    print()
    print("  " + t("search").ljust(10) + "S = σ/σ_lim".rjust(14))
    for ch in zp.SEARCHES:
        s = j["S"][ch]
        print("  " + zp.LABEL[ch].ljust(10) + (f"{s:14.3g}" if rng.get(ch) else t("no limit at this mass").rjust(24)))
    for n in notes:
        print("  ℹ " + n)
    if j["allowed"] is None:
        print("  " + zp.reason_text(j["reason"], m_tev, j["width_ratio"]))
    elif j["allowed"]:
        print("  " + t("Allowed by the Z' searches (largest S = {0:.3g}, {1})", j["S_max"], zp.LABEL[j["channel_max"]]))
    else:
        print("  " + t("EXCLUDED by the Z' searches: S = {0:.3g} in {1}", j["S_max"], zp.LABEL[j["channel_max"]]))
    from . import limitations as _lim
    lims = {}                                           # zprime.out_of_range, zprime.invisible (summary.json)
    for lid, d in _lim.zprime_checks({"judge": j, "in_range": rng, "widths": w}):
        _lim.warn(lid, lims, d, program_dir=ws.zprime)
    res = dict(base, ok=True, pdg=pdg, mass_GeV=w["mass"], width_GeV=w["total"], widths_GeV=w["channels"],
               width_xx_GeV=w["xx"], xx_decays=[{"ids": ids, "width_GeV": g} for ids, g in w["xx_detail"]],
               br_sum=w["br_sum"], card=dict(zip(zp.CARD_COLUMNS, card)), in_range=rng, notes=notes,
               no_production=no_production,
               seconds={"wall": secs}, **j)
    if j["reason"]:
        res["reason_text"] = zp.reason_text(j["reason"], m_tev, j["width_ratio"])
    if lims:
        res["limitations"] = lims["limitations"]
    _write_summary(dest, res)
    _note_eft(ws, dest, True)
    print(t("  Results: {0}", _rel(dest, ws)))
    return 0


# ----------------------------------------------------------------------------- sym2int
def sym2int_main(argv):
    from .steps import sym2int as si
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate sym2int",
                                 description=t("The operators allowed by the symmetries of the model, with Sym2Int "
                                               "(and GroupMath): up to dimension 4 compared with those of the "
                                               "checks, with the allowed terms the Lagrangian lacks; with --max-dim "
                                               "above 4, also the list of the operators of higher dimension. Also "
                                               "the number of parameters of each operator, flavor included"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--max-dim", type=int, default=4,
                    help=t("list the operators up to this dimension (def. 4); the comparison with the checks is "
                           "always up to dimension 4"))
    ap.add_argument("--timeout", type=float, default=300, help=t("maximum seconds (def. 300)"))
    ap.add_argument("--wolframscript", help=t("path to wolframscript (def.: the one in workspace.yaml)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    if a.max_dim < 2:
        return _fail(t("--max-dim must be at least 2"), 2)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("hepmate sym2int works inside a work folder (hepmate init)"), 2)
    if not ws.sym2int:
        return _no_tool(ws, "Sym2Int", "sym2int-src")
    tool = Path(ws.sym2int)
    if not (tool / "Sym2Int" / "Sym2Int.m").is_file() or not (tool / "GroupMath").is_dir():
        return _fail(t("{0} does not contain Sym2Int/Sym2Int.m and GroupMath/. Add them again with:\n  {1} init {2} "
                       "--sym2int-src <your Sym2Int folder> --force", _rel(tool, ws), _cli(), ws.root), 2)
    dest = ws.results(name, "sym2int")
    dest.mkdir(parents=True, exist_ok=True)
    vers = si.versions(tool)
    print(t("Sym2Int · {0} · operators up to dimension {1}", name, a.max_dim))
    raw_file = dest / si.RAW
    if raw_file.exists():
        raw_file.unlink()
    script = dest / "run_sym2int.wl"
    script.write_text(si.script_text(tool, model, a.max_dim, raw_file), encoding="utf-8")
    wolfram = a.wolframscript or ws.wolframscript
    base = {"model": name, "max_dim": a.max_dim, "versions": vers, "ok": False}
    try:
        r = si.run(wolfram, script, dest, timeout=a.timeout)
    except RuntimeError as e:
        _write_summary(dest, dict(base, error=str(e)))
        _note_eft(ws, dest, False)
        return _fail(str(e), 3)
    _row(t("Loading Sym2Int"), r["loaded"], None,
         f"Sym2Int {vers['Sym2Int'] or '?'}, GroupMath {vers['GroupMath'] or '?'}")
    raw = None
    if raw_file.is_file():
        try:
            raw = json.loads(raw_file.read_text(encoding="utf-8"))
        except ValueError:
            raw = None
    ok = bool(r["finished"] and raw and raw.get("ok"))
    _row("GenerateListOfCouplings", ok, int(round(r["seconds"])))
    if not ok:
        if r["timed_out"]:
            print(t("  No answer in {0} s (--timeout)", a.timeout))
        elif raw and not raw.get("ok"):
            print(t("  Sym2Int returned {0} instead of a list", raw.get("result")))
        _show(r["messages"] or r["tail"], 8)
        print(t("  Log: {0}", _rel(r["log"], ws)))
        _write_summary(dest, dict(base, log=r["log"], tail=r["tail"]))
        _note_eft(ws, dest, False)
        return 1
    try:
        entries = si.parse_result(raw["result"])
    except ValueError as e:
        _write_summary(dest, dict(base, error=str(e)))
        _note_eft(ws, dest, False)
        return _fail(str(e), 1)
    an = si.analyse(model, entries, a.max_dim)
    res = dict(base, ok=True, seconds={"wall": r["seconds"], "load": raw.get("seconds_load"),
                                       "sym2int": raw.get("seconds")},
               groupmath_loaded_from=raw.get("groupmath"), **an)
    allowed = [o for o in an["operators"] if o["allowed"] and o["kind"] == "plain"]
    print(t("  Operator types: {0} allowed by the symmetries", len(allowed)) +
          (t(" ({0} more break {1} and are left out)", an["n_removed_by_globals"], ", ".join(an["globals_filtered"]))
           if an["n_removed_by_globals"] else ""))
    for dim, st in an["statistics"].items():
        extra = t(", and {0} with derivatives or field strengths ({1} real parameters)", st["types_D_F"],
                  st["real_parameters_D_F"]) if st["types_D_F"] else ""
        print(t("    dimension {0}: {1} types, {2} real parameters{3}", dim, st["types"], st["real_parameters"], extra))
    c = an["comparison"]
    if c["agrees"]:
        print("  ✓ " + t("Sym2Int agrees with the checks up to dimension {0}: the same {1} operator types and the "
                         "same number of independent contractions", an["check_dim"], c["n_types"]))
        if c["types_compared_only"]:
            print("    " + t("({0} types with four or more fermions compared as types only: the checks do not count "
                             "their Lorentz contractions)", c["types_compared_only"]))
    else:
        print("  ✗ " + t("Sym2Int differs from the checks up to dimension {0}: {1} operator types in Sym2Int, {2} "
                         "in the checks", an["check_dim"], c["n_types"], c["n_types_check"]))
        if c["only_sym2int"]:
            print("    " + t("only in Sym2Int: {0}", ", ".join(c["only_sym2int"])))
        if c["only_check"]:
            print("    " + t("only in the checks: {0}", ", ".join(c["only_check"])))
        for d in c["count_differs"]:
            print("    " + t("{0}: {1} contractions in the checks, {2} in Sym2Int", d["operator"], d["check"],
                             d["sym2int"]) + (t(" (approximate in the checks)") if d["approximate_in_check"] else ""))
    m = an["missing"]
    if m["missing"] or m["fewer"]:
        print("  ⚠ " + t("Allowed operators that the Lagrangian does not have, or has with fewer terms than "
                         "independent contractions:"))
        _show([f"{x['operator']}  (d = {x['dim']})" for x in m["missing"]] +
              [t("{0}: {1} terms for {2} independent contractions", x["operator"], x["declared"], x["contractions"])
               for x in m["fewer"]], 12)
    else:
        print("  ✓ " + t("The Lagrangian has every allowed operator"))
    (dest / "operators.md").write_text(si.markdown(res), encoding="utf-8")
    _write_summary(dest, res)
    _note_eft(ws, dest, True)
    high = [o for o in an["operators"] if o["allowed"] and o["dim"] > si.CHECK_DIM]
    if high:
        print(t("  Operators of dimension {0} to {1} (allowed by the symmetries; # independent operators with "
                "flavor, real parameters):", si.CHECK_DIM + 1, a.max_dim))
        for dim in sorted({o["dim"] for o in high}):
            rows = [o for o in high if o["dim"] == dim]
            print("    " + t("dimension {0}:", dim))
            for o in rows[:40]:
                print(f"      {o['name']:<34} {o['n_operators']:>5}  {o['n_real']:>6}")
            if len(rows) > 40:
                print("      " + t("... and {0} more (operators.md)", len(rows) - 40))
    (dest / "operators.md").write_text(si.markdown(res), encoding="utf-8")
    _write_summary(dest, res)
    _note_eft(ws, dest, True)
    print(t("  The list of operators: {0}", _rel(dest / "operators.md", ws)))
    print(t("  Results: {0}", _rel(dest, ws)))
    return 0 if c["agrees"] else 1


def _smelli_report(res, summary, scale, dest, ws, top):
    """Print the smelli result of one point and write its ``summary.json``; returns the exit code."""
    from .steps import smelli_step as ss
    v = res["versions"]
    print(t("  smelli {0}, flavio {1}, wilson {2}; {3} WCxf coefficients at {4:g} GeV (SMEFT, Warsaw basis)", v['smelli'], v['flavio'], v['wilson'], res['n_wcxf'], scale))
    for w in res["warnings"][:5]:
        print(t("  Warning:"), w)
    print()
    print(t("  Δ log L = log L(model) − log L(SM)   (positive: better than the SM; Δχ² = −2 Δ log L)"))
    print(f"  {'sector':<26}{'Δ log L':>10}{'Δχ²':>10}{'obs.':>7}")
    rows = ss.sector_rows(res)
    for sec, dl, d2, n in rows:
        print(f"  {ss.short(sec):<26}{dl:>10.3g}{d2:>10.3g}{(n if n is not None else ''):>7}")
    g = res["delta_log_likelihood"].get("global")
    if g is not None:
        print(t("\n  Global: {0} (Δ log L = {1:.3g})", ss.verdict(g), g))
    obs = res.get("observables", [])
    if obs:
        print(t("\n  Observables the model changes most with respect to the SM (largest |pull SM|):"))
        print("  " + t("observable").ljust(40) + t("theory").rjust(11) + t("exper.").rjust(11) + t("pull exp.").rjust(10) + t("pull SM").rjust(9))
        f = lambda x: f"{x:.3g}" if isinstance(x, (int, float)) else ""
        for o in obs[:top]:
            print(f"  {o['observable'][:39]:<40}{f(o.get('theory')):>11}{f(o.get('experiment')):>11}"
                  f"{f(o.get('pull exp.')):>10}{f(o.get('pull SM')):>9}")
        print(t("  (negative pull SM: the model fits better than the SM in that observable; pull exp.: distance from the\n   model prediction to the experiment, includes tensions the SM already has)"))
    for k in ("observables_error", "p_values_error", "n_observables_error"):
        if res.get(k):
            print(t("  Warning ({0}): {1}", k, res[k]))
    if summary.get("point_name"):
        res["point_name"] = summary["point_name"]          # the point of the Matchete run it started from
    (dest / "summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    _note_eft(ws, dest, True)
    print(t("  Results: {0}", _rel(dest, ws)))
    return 0


# ----------------------------------------------------------------------------- potential / rge
def potential_main(argv):
    from .potential import bounded_from_below, unitarity
    ap = argparse.ArgumentParser(prog="hepmate potential",
                                 description=t("Bounded-from-below potential and perturbative unitarity"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--set", action="append", default=[], metavar="COUPLING=value",
                    help=t("numerical value of a coupling, e.g. lambda3=-0.5 (repeatable; in addition to 'values:' of the YAML)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    vals = _values(a.set)
    b, u = bounded_from_below(model, vals), unitarity(model, vals)
    if a.json:
        print(json.dumps({"bounded_from_below": b, "unitarity": u}, indent=1, ensure_ascii=False, default=_default))
        return 0 if b.get("bfb") == "yes" and u.get("ok", False) else 1
    if b.get("available"):
        print(t("Bounded from below: {0}  (min V4 on the unit sphere = {1:.4g})", dict(yes=t('yes')).get(b['bfb'], b['bfb']), b['min_V4_unit_sphere']))
        if b["bfb"] != "yes":
            print(t("  direction:"), b["direction"])
    else:
        print(t("Bounded from below: not evaluated:"), b.get("reason", b.get("error")))
    if u.get("available"):
        print(t("Unitarity: {0}  (max |eigenvalue| = {1:.4g}, bound 8π = {2:.4g})", t('yes') if u['ok'] else t('NO'), u['max_abs_eigenvalue'], u['bound']))
    else:
        print(t("Unitarity: not evaluated:"), u.get("reason", u.get("error")))
    ok = b.get("bfb") == "yes" and u.get("ok", False)
    return 0 if ok else 1


def rge_main(argv):
    from .rge import running
    ap = argparse.ArgumentParser(prog="hepmate rge", description=t("One-loop gauge running"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--threshold", type=float, default=91.1876, help=t("scale of the new fields (GeV)"))
    ap.add_argument("--set", action="append", default=[], metavar="g=value",
                    help=t("value at M_Z of extra gauge couplings, e.g. gX=1"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    r = running(model, _values(a.set), a.threshold)
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False, default=_default))
        return 0
    print("b:", ", ".join(f"{k} = {v}" for k, v in r["b"].items()), t("  (b_Y GUT = {0})", r['b_y_gut']))
    if r["kinetic_mixing"]:
        print(t("⚠ one-loop kinetic mixing:"), r["kinetic_mixing"])
    for k, v in r["landau_poles"].items():
        print(t("Landau pole of {0}: {1:.3g} GeV", k, v))
    if r["no_initial_value"]:
        print(t("no initial value (use --set):"), ", ".join(r["no_initial_value"]))
    u = r["unification"]
    if u:
        c = u["crossings"]
        f = lambda x: "—" if x is None else f"{x:.3g}"
        print(t("crossings 12, 23, 13: {0}, {1}, {2} GeV", f(c['12']), f(c['23']), f(c['13']))
              + (t("; spread {0:.2f} decades", u['spread_decades']) if u["spread_decades"] is not None else ""))
    return 0


# ----------------------------------------------------------------------------- compare
def compare_main(argv):
    from .compare import compare_models
    ap = argparse.ArgumentParser(prog="hepmate compare",
                                 description=t("Compares two SARAH model folders (e.g. generated and reference)"))
    ap.add_argument("generated", help=t("generated model folder (Models/<Name>)"))
    ap.add_argument("reference", help=t("reference model folder"))
    ap.add_argument("--all", action="store_true", help=t("also show the informative differences"))
    ap.add_argument("--flag", action="append", default=[], metavar="NAME[=False]",
                    help=t("variable of the reference files, e.g. --flag selfdual (If[selfdual, ...])"))
    ap.add_argument("--spec", help=t("model YAML: also compares the explicit SU(2) contractions numerically"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    a = ap.parse_args(argv)
    flags = {}
    for fl in a.flag:
        k, _, v = fl.partition("=")
        flags[k.strip()] = v.strip().lower() not in ("false", "0", "no") if v else True
    try:
        S, I = compare_models(a.generated, a.reference, flags, load_model(a.spec) if a.spec else None)
    except FileNotFoundError as e:
        return _fail(str(e), 2)
    if a.json:
        print(json.dumps({"structural": S, "informative": I}, indent=1, ensure_ascii=False, default=_default))
        return 1 if S else 0
    print(t("Structural differences: {0}   informative: {1}", len(S), len(I)))
    for x in S:
        print("  ✗", x)
    if a.all:
        for x in I:
            print("  ·", x)
    elif I:
        print(t("  (use --all to see the informative ones: LaTeX, descriptions, extra options...)"))
    return 1 if S else 0


# ----------------------------------------------------------------------------- all
def all_main(argv):
    from . import pipeline
    ap = argparse.ArgumentParser(prog="hepmate all",
                                 description=t("The whole chain for one model, in dependency order: quick selftest, checks, reports, SARAH, SPheno, micrOMEGAs, HiggsTools, Z'-explorer, [MadGraph], Matchete, DsixTools, flavio and [smelli]. Steps already done with the same inputs are reused. Steps: ") + ", ".join(s.name for s in pipeline.STAGES))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--only", help=t("only these steps (comma-separated)"))
    ap.add_argument("--skip", help=t("all steps except these (comma-separated)"))
    ap.add_argument("--keep-going", action="store_true", help=t("keep going after a failure (steps that depend on it are skipped)"))
    ap.add_argument("--restart", action="store_true", help=t("redo the steps even if already done with the same inputs"))
    ap.add_argument("--smelli", action="store_true", help=t("include the smelli step (takes minutes)"))
    ap.add_argument("--madgraph", metavar="PROCESS", help=t("include MadGraph with this process, e.g. \"p p > etr etp\""))
    ap.add_argument("--pdf", action="store_true", help=t("compile the LaTeX reports with pdflatex"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents): the text goes to the error output"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("'all' needs a work folder (workspace.yaml): python -m hepmate init <folder> ..."), 2)
    from .sarah_gen import model_name
    model = load_model(a.spec)
    name = model_name(model)
    split = lambda x: [y.strip() for y in x.split(",") if y.strip()] if x else None
    out = sys.stderr if a.json else sys.stdout
    mark = {"ok": "✓", "reused": "✓", "failed": "✗", "skipped": "–", "not_run": "–"}
    word = {"ok": t("done"), "reused": t("reused"), "failed": t("FAILED"), "skipped": t("skipped"), "not_run": t("not run")}
    print(t("hepmate all · {0}", name), file=out)

    def log(row):
        tm = f"{row['seconds']:>4d} s" if isinstance(row.get("seconds"), int) else "      "
        hl = row.get("headline") or {}
        if hl and row.get("point"):
            hl = {**hl, "point": row["point"]}
        tail = "   ".join(f"{k} = {v:.4g}" if isinstance(v, float) else f"{k} = {v}" for k, v in hl.items())
        print(f"  {row['stage']:<18}{mark[row['status']]} {word[row['status']]:<13}{tm}   {row['detail'] or tail}"
              + (f"   [{tail}]" if row['detail'] and tail else ""), file=out, flush=True)
    try:
        summary = pipeline.run(a.spec, ws, model, {"smelli": a.smelli, "madgraph": a.madgraph, "pdf": a.pdf},
                               only=split(a.only), skip=split(a.skip), keep_going=a.keep_going,
                               restart=a.restart, log=log)
    except ValueError as e:
        return _fail(str(e), 2)
    if summary.get("limitations"):
        # the lines of the stages are lost among their output, and higgstools gives spheno.zgamma as an ℹ note: list
        # at the end those the stages met and those of the model (17 Dec 2026: an agent read the output of all, saw
        # no ⚠ line and missed spheno.zgamma)
        from . import limitations as _lim
        print(_lim.render_for_model(None, summary["limitations"], markdown=False).rstrip("\n"), file=out)
    print(t("  Summary: {0}", _rel(ws.results(name, 'all').parent / 'all_summary.json', ws)), file=out)
    if a.json:
        print(json.dumps(summary, indent=1, ensure_ascii=False, default=_default))
    return 0 if summary["ok"] else 1


# ----------------------------------------------------------------------------- cite
def _yaml_block(spec, key):
    """A top-level block of the YAML that the model loader does not use (scan:, fit:)."""
    import yaml
    with open(spec, encoding="utf-8") as fh:
        return (yaml.safe_load(fh) or {}).get(key) or {}


def _parameter_overrides(model, out=None, point=None):
    """Warn about sarah.spheno.input entries that replace a different value derived from the point."""
    from .steps import spheno as sp
    for b, k, pv, iv in sp.parameter_overrides(model, point):
        print(t("  ⚠ {0} {1}: sarah.spheno.input ({2}) replaces the value from the point ({3})",
                b, " ".join(map(str, k)), iv, pv), file=out or sys.stdout)


def _stages(text):
    return [x.strip() for x in str(text).split(",") if x.strip()]


def _scan_setup(a, block):
    """Parameters, stages and fixed entries from the command line, falling back to the YAML block."""
    from . import scan as sc
    params = [sc.parse_param(x) for x in a.param] if a.param else sc.params_from_yaml(block.get("params") or _yaml_block(a.spec, "fit").get("params"))
    stages = _stages(a.stages or block.get("stages") or "spheno")
    return params, stages


def _point_line(i, n, row):
    obs = row.get("obs") or {}
    keys = [k for k in ("BR(mu->egamma)", "omega_h2", "m_dm", "dchi2_smelli") if k in obs]
    keys += [k for k in obs if k.startswith("flavio:")][:3]
    tail = "  ".join(f"{k}={obs[k]:.4g}" for k in keys)
    if obs.get("eft_valid") == 0.0:
        tail += "  " + t("EFT not valid (m_new = {0:.4g} GeV)", obs.get("m_new_min", float("nan")))
    if row.get("chi2") is not None and "chi2" not in keys:
        tail += f"  chi2={row['chi2']:.4g}"
    shift = (row.get("info") or {}).get("mass_shift_note")
    if shift:
        tail += "  ⚠ " + shift
    if row.get("seconds") is not None:
        tail += f"  ({row['seconds']:.1f} s)"
    pars = "  ".join(f"{k}={v:.4g}" for k, v in row["params"].items())
    total = f"/{n}" if n else ""
    print(f"  [{i + 1:>{len(str(n or ''))}}{total}] {row['status']:<14} {pars}   {tail}", file=sys.stderr, flush=True)


def _jobs_arg(ap):
    """--jobs of scan, profile and fit (hepmate.parallel)."""
    ap.add_argument("--jobs", type=int, default=1, metavar="N",
                    help=t("evaluate N points at the same time: each worker runs SPheno in its own folder, has its own "
                           "micrOMEGAs project and, with the EFT chain, its own Matchete kernel and smelli process (about "
                           "1.3 GB each; 4 is a good start; def.: 1)"))


def _likelihood_args(ap):
    """Options of the likelihood shared by scan, fit and profile."""
    ap.add_argument("--likelihood", choices=("smelli", "user", "both"),
                    help=t("smelli: -2 Δ log L of smelli (the EFT chain at every point); user: the data of the likelihood: block of the YAML; both (def.: both with data, smelli without; for scan: none unless --stages has smelli)"))
    ap.add_argument("--include", action="append", metavar="SECTOR",
                    help=t("only these smelli sectors, without screening (repeatable; e.g. lfv, ewpt)"))
    ap.add_argument("--exclude", action="append", metavar="SECTOR", help=t("never use these smelli sectors (repeatable)"))
    ap.add_argument("--reference-points", type=int, metavar="N",
                    help=t("random points of the box used to choose the smelli sectors (def.: likelihood.smelli.reference_points or 8; 0: all the sectors)"))
    ap.add_argument("--threshold", type=float,
                    help=t("keep the smelli sectors with |Δ log L| above this at a reference point (def.: 0.01)"))
    ap.add_argument("--eft-min-mass", type=float, metavar="GeV",
                    help=t("the EFT is trusted only if the lightest new state of the SPheno spectrum is above this (def.: likelihood.eft_min_mass or 1000)"))
    ap.add_argument("--mass-tolerance", type=float, metavar="FRACTION",
                    help=t("flag the points where a heavy mass of SPheno differs from the one of the Lagrangian used by Matchete by more than this (def.: likelihood.mass_tolerance or 0.10)"))
    ap.add_argument("--fix-ckm", action="store_true", help=t("smelli: fix the CKM to the SM values (faster, less consistent)"))
    ap.add_argument("--python", help=t("python with smelli, flavio and wilson (def.: the one in workspace.yaml or python3)"))
    ap.add_argument("--higgstools", action="store_true",
                    help=t("run HiggsTools at every point (it must be set up): HiggsBounds is a veto and HiggsSignals "
                           "replaces the higgs sector of smelli (def.: not run)"))
    ap.add_argument("--no-higgstools", action="store_true", help=argparse.SUPPRESS)   # the default since 9 Dec 2026
    ap.add_argument("--mass-unc", type=float, metavar="GeV",
                    help=t("HiggsTools: theoretical uncertainty of the masses of the neutral scalars (def.: 2)"))
    ap.add_argument("--no-zprime", action="store_true",
                    help=t("do not run Z'-explorer at every point even if it is set up (by default, when it is and the "
                           "model has a second U(1): a point that the Z' searches exclude has no chi2)"))
    ap.add_argument("--runner", choices=("dsixtools", "wilson"),
                    help=t("stage eft: what runs Matchete's coefficients down to the observables: dsixtools (SMEFT "
                           "running, matching onto the LEFT and LEFT running to the scale of each observable, then "
                           "flavio; the default) or wilson (flavio's own library); smelli always uses wilson"))
    ap.add_argument("--matching-scale", metavar="lightest|heaviest|GeV",
                    help=t("matching scale of the EFT chain at each point: the lightest heavy mass (the default), the "
                           "heaviest one, or a fixed scale in GeV"))
    ap.add_argument("--obs", action="append", metavar="OBSERVABLE",
                    help=t("flavio observable of the EFT chain, e.g. 'BR(tau->mumumu)' (repeatable; def.: "
                           "likelihood.smelli.observables of the YAML, or muon and tau LFV)"))


def _no_traceback_for_missing_file(fn, argv):
    """A subcommand given a file that does not exist (the model YAML, mostly) says so instead of a traceback."""
    try:
        return fn(argv)
    except FileNotFoundError as e:
        if "--json" in argv:
            print(json.dumps({"returncode": 2, "error": str(e)}, ensure_ascii=False))
        print(t("✗ File not found: {0}", e.filename or e), file=sys.stderr)
        return 2


def _start_higgstools(a, model, ws, name, pname, outdir, out, like, stages):
    """HiggsTools at every point only with --higgstools (decision of the user, 9 Dec 2026; from 2 Dec it ran whenever
    it was set up): the stage 'higgstools', the likelihood told, the session started. -> (HiggsSession or None,
    notes)."""
    from .steps import higgstools as ht
    asked = getattr(a, "higgstools", False) and not getattr(a, "no_higgstools", False)
    if not asked or not (ws.higgstools and ws.higgstools_python):
        if asked:
            print(t("  ⚠ --higgstools: HiggsTools is not set up in this work folder (hepmate get higgstools); the run "
                    "goes on without it"), file=out)
        if like is not None and like.uses_smelli:
            print(t("  HiggsTools not used (--higgstools runs it at every point): the Higgs data are those of the "
                    "smelli sector higgs, and nothing is vetoed by searches for scalars"), file=out)
        if getattr(a, "mass_unc", None) is not None:
            print(t("  ⚠ --mass-unc is ignored: HiggsTools is not used in this run"), file=out)
        return None, {}
    unc = a.mass_unc if getattr(a, "mass_unc", None) is not None else ht.MASS_UNC
    if "higgstools" not in stages:
        stages.append("higgstools")
    if like is not None:
        like.higgstools = True
    from . import limitations as _limz
    hs = ht.HiggsSession(ws, outdir / "higgstools", mass_unc=unc, neutral_bsm=ht.neutral_bsm_pdgs(model),
                         zgamma_relevant=_limz.zgamma_relevant(model))
    hs.start(log=lambda msg: print(msg, file=out, flush=True))
    print(t("  HiggsBounds is a veto (a point it excludes has no chi2)") if like is not None else
          t("  HiggsBounds and HiggsSignals columns at every point (hb_allowed, hb_max_ratio, hs_chi2, dchi2_hs)"), file=out)
    if like is not None and like.uses_higgs:
        print(t("  HiggsSignals Δχ² (with respect to the SM at {0:g} GeV) is part of chi2; the higgs sector of smelli is left out",
                ht.SM_MASS), file=out)
    spc = ws.results(name, "spheno" if pname in (None, "base") else f"spheno_{pname}") / f"SPheno.spc.{name}"
    if spc.is_file():
        mh = ht.higgs_mass(spc.read_text(encoding="utf-8", errors="replace"))
        if mh is not None and abs(mh - ht.SM_MASS) > unc:
            print(t("  ⚠ At the point {0} SPheno gives m_h = {1:.2f} GeV, more than {2:g} GeV from {3:g} GeV: HiggsSignals "
                    "will penalize it and HiggsBounds may exclude it. If a coupling of the scalar potential is an input "
                    "(λ1 in the Scotogenic model), adjust it (for example as a parameter of the run)",
                    pname or "base", mh, unc, ht.SM_MASS), file=out)
    return hs, {"higgstools": {"mass_unc": unc, "sm_mass": ht.SM_MASS,
                               **{k: v for k, v in hs.versions.items() if v}}}


def _may_have_zprime(spec):
    """A Z' only with a second U(1) gauge group in the YAML (see runinfo._has_extra_u1)."""
    from .runinfo import _has_extra_u1
    try:
        return _has_extra_u1(Path(spec).read_text(encoding="utf-8"))
    except OSError:
        return False


def _start_zprime(a, ws, out, like, stages):
    """Z'-explorer at every point when it is set up, compiled and the model has a second U(1) (step Z3; decision
    of the user, 2 Dec 2026: S > 1 is a veto in every mode), unless --no-zprime. -> (ZprimeStage or None, notes)."""
    from .steps import zprime as zp
    if not _may_have_zprime(a.spec):
        return None, {}
    if "spheno" not in stages:                   # Z'-explorer reads the SPheno spectrum, and this run has none
        print(t("  Z'-explorer not used: this run has no SPheno (add the stage spheno to veto with the Z' searches)"),
              file=out)
        return None, {}
    if getattr(a, "no_zprime", False) or not ws.zprime or not (Path(ws.zprime) / zp.PROGRAM).is_file():
        print(t("  Z'-explorer not used (--no-zprime): nothing is vetoed by the Z' searches")
              if getattr(a, "no_zprime", False) else
              t("  Z'-explorer is not set up (or not compiled) in this work folder: nothing is vetoed by the Z' "
                "searches (hepmate get zprime)"), file=out)
        return None, {}
    if "zprime" not in stages:
        stages.append("zprime")
    if like is not None:
        like.zprime = True
    stage = zp.ZprimeStage(ws.zprime)
    print(t("  Z'-explorer at every point: a point that the Z' searches exclude (largest S above 1) has no chi2")
          if like is not None else
          t("  Z'-explorer columns at every point (zp_allowed, zp_smax, zp_width_ratio, zp_S_<search>)"), file=out)
    return stage, {"zprime": {"version": stage.version}}


def _report_zprime(rows, res, out):
    """Points excluded by the Z' searches, and those without a verdict or without production."""
    ok = [r for r in rows if r.get("status") == "ok"]
    zx = sum(1 for r in ok if (r.get("obs") or {}).get("zp_allowed") == 0.0)
    nov = {}
    for r in ok:
        why = (r.get("info") or {}).get("zp_reason")
        if why:
            nov[why] = nov.get(why, 0) + 1
    noprod = sum(1 for r in ok if (r.get("info") or {}).get("zp_no_production"))
    res["zp_excluded"], res["zp_no_verdict"], res["zp_no_production"] = zx, nov, noprod
    print(t("  The Z' searches exclude {0} of {1} points", zx, len(ok)), file=out)
    if nov:
        print(t("  ⚠ No verdict of Z'-explorer at {0} points: {1}", sum(nov.values()),
                ", ".join(f"{k} {v}" for k, v in sorted(nov.items()))), file=out)
    if noprod:
        print(t("  ⚠ At {0} points the Z' has no width into light quarks: Z'-explorer predicts no production there",
                noprod), file=out)


def _rules_args(ap):
    """--tie, --require, --slha and --tune of scan, fit and profile (hepmate.rules)."""
    ap.add_argument("--tie", action="append", metavar="NAME=EXPR", default=[],
                    help=t("a parameter of the model computed at every point from the others, e.g. 'M_N[2]=2*M_N[1]' "
                           "or 'mu_eta2=(M_N[1]/r)**2' with r scanned as a variable of the run (repeatable; def.: "
                           "relations: of the YAML block of the command)"))
    ap.add_argument("--require", action="append", metavar="CONDITION", default=[],
                    help=t("a condition on the parameters checked before the chain runs, e.g. 'M_N[1] < sqrt(mu_eta2)': "
                           "a scan draws points until it has enough that satisfy every condition (repeatable; def.: "
                           "require: of the YAML block)"))
    ap.add_argument("--slha", action="append", metavar="[NAME=]BLOCK.i[.j]", default=[],
                    help=t("store this entry of the SPheno spectrum as a column at every point, e.g. "
                           "'SPhenoLowEnergy.21' (column slha:SPHENOLOWENERGY.21) or 'amu=SPhenoLowEnergy.21' "
                           "(repeatable; def.: slha: of the YAML block; those of the likelihood: data and derived: are "
                           "added by themselves)"))
    ap.add_argument("--tune", metavar="PARAM=min:max:OBS=value",
                    help=t("at every point solve PARAM inside [min, max] so that the SPheno observable OBS takes the "
                           "value, e.g. 'lambda1=0.05:0.5:m(hh_1)=125.1' (SPheno alone at each iteration, then the whole "
                           "chain; def.: tune: of the YAML block); with no parameter to scan, the scan is the point of --point alone"))
    ap.add_argument("--tune-tol", type=float, metavar="ABS",
                    help=t("tolerance of --tune on the observable (def.: 1e-4 of the value)"))


def _rule_spec(a, block):
    """The rules of the run (hepmate.rules) from the options and the YAML block of the command."""
    from . import rules as rl
    return rl.spec_from(a, block)


def _print_rules(spec, out):
    """A line for each kind of rule used."""
    if spec["relations"]:
        print(t("  Relations: {0}", "; ".join(f"{n} = {e}" for n, e in spec["relations"])), file=out)
    if spec["require"]:
        print(t("  Conditions (checked before the chain): {0}", "; ".join(spec["require"])), file=out)
    if spec["tune"]:
        tu = spec["tune"]
        print(t("  {0} is solved at every point in [{1:g}, {2:g}] so that {3} = {4:g} (tolerance {5:g})", tu["param"],
                tu["lo"], tu["hi"], tu["observable"], tu["value"], tu["tolerance"]), file=out)


def _auxiliary(model, params, spec):
    """The scanned names that are not parameters of the model (variables of the run for relations and conditions)."""
    from . import params as pm
    from . import scan as sc
    sp = pm.specs(model)
    return {p.name for p in params if pm.is_lagrangian_name(p.name) and not sc.is_model_parameter(model, p.name, sp)
            and not _rule_spec_empty(spec)}


def _rule_spec_empty(spec):
    return not (spec.get("relations") or spec.get("require"))


def _decay_arg(ap):
    """--decay of scan, fit and profile (hepmate.decays)."""
    ap.add_argument("--decay", action="append", metavar="BR(P->A,B)", default=[],
                    help=t("also store this branching ratio (or width(P)) at every point, e.g. 'BR(25->22,22)' or 'BR(hh->VWp,VWp^*)' (repeatable; def.: decays: of the YAML block; those of the likelihood: data and derived: are added by themselves; width(P) of every particle is always stored)"))


def _decay_columns(a, model, ws, pname, like, kind, out):
    """The branching ratios (and widths) asked for: --decay, decays: of the block of the command, the data of the
    likelihood: block and derived:. Checked against the SPheno spectrum of the point when it exists.
    -> canonical names; ValueError for one written wrongly or a particle that the spectrum does not have."""
    from . import decays as dc
    from .sarah_gen import model_name
    block = _yaml_block(a.spec, kind).get("decays") or []
    names = list(getattr(a, "decay", None) or []) + ([block] if isinstance(block, str) else list(block))
    tune = (getattr(a, "rule_spec", None) or {}).get("tune")
    if tune and dc.is_column(tune["observable"]):
        names.append(tune["observable"])
    req = dc.requested(names, like.data, like.derived)
    if not req:
        return []
    name = model_name(model)
    spc = ws.results(name, "spheno" if pname in (None, "base") else f"spheno_{pname}") / f"SPheno.spc.{name}"
    if spc.is_file():
        text = spc.read_text(encoding="utf-8", errors="replace")
        bad = dc.unknown_particles(text, req)
        if bad:
            raise ValueError(t("{0}: the SPheno spectrum of the point ({1}) has no particle {2}; its labels: {3}",
                               bad[0][0], _rel(spc, ws), bad[0][1], ", ".join(sorted(set(dc.labels(text).values())))))
    print(t("  Decay columns asked for: {0} (a channel that SPheno does not print counts as 0)", ", ".join(req)), file=out)
    return req


EFT_COLUMNS = ("eft_valid", "m_new_min", "matching_scale", "mass_shift", "mnu_1", "mnu_2", "mnu_3", "dm2_21", "dm2_3l",
               "s2_12", "s2_13", "s2_23", "nu_ordering", "dchi2_smelli")


def _spheno_reasons(stages, decays, like, rules=None):
    """What in this run needs the SPheno spectrum at every point ([] when nothing does: the EFT chain alone)."""
    from . import scan as sc
    why = [s for s in stages if s in sc.NEED_SPHENO]
    if decays:
        why.append(t("the branching ratios asked for"))
    if (rules or {}).get("slha"):
        why.append(t("the SLHA columns asked for"))
    if (rules or {}).get("tune"):
        why.append("--tune")
    data = [x.observable for x in (like.data if like is not None else [])]
    tied = {n for n, _ in (rules or {}).get("relations") or []}
    other = [o for o in data if not (o.startswith(("flavio:", "dlogL:")) or o in EFT_COLUMNS or o in tied)]
    if other:
        why.append(t("the data of the likelihood: block ({0})", ", ".join(other[:3])))
    return why


def _slha_needed(like, spec):
    """The slha: columns that the likelihood: data, derived: or --tune name, added to those asked for."""
    from . import rules as rl
    have = {c for c, _, _ in spec.get("slha") or []}
    texts = [x.observable for x in like.data] + list((like.derived or {}).values())
    if spec.get("tune"):
        texts.append(spec["tune"]["observable"])
    found = []
    for txt in texts:
        for m in re.finditer(r"slha:([A-Za-z][A-Za-z0-9_]*(?:\.[+-]?\d+)+)", str(txt)):
            entry = m.group(1)
            col = "slha:" + rl.canonical(entry)
            if col not in have and entry not in found:
                found.append(entry)
                have.add(col)
    if found:
        spec["slha"] = list(spec.get("slha") or []) + rl.parse_slha(found)


def _setup_likelihood(a, model, ws, stages, params, pname, outdir, out, kind):
    """The likelihood and the evaluator of scan, fit and profile, with the EFT chain started and the smelli
    sectors chosen. -> (likelihood or None, evaluator, notes for the configuration). Raises ValueError,
    FileNotFoundError or RuntimeError (also eftchain.ChainError) with a message for the user. The rules of the run
    (hepmate.rules: relations, conditions, SLHA columns, tuning) are ``a.rule_spec``."""
    from . import rules as rl
    from . import eftchain as ec
    from . import likelihood as lk
    from . import scan as sc
    from .steps import matchete as mt
    from .steps import spheno as sp
    # a profile with --likelihood user and no data: a plane of vetoes only (Z'-explorer, --higgstools), checked below
    # (15 Dec 2026: an agent added a datum that was not a measurement only to be allowed to draw a B-L plane)
    like = lk.load(a.spec, a.likelihood, allow_empty=kind == "profile")
    smelli_settings = like.smelli
    from . import limitations as _lim
    lto3l = sorted({n for x in like.data for n in _lim.lto3l_in_text(x.observable)}
                   | {n for e in (like.derived or {}).values() for n in _lim.lto3l_in_text(e)})
    if lto3l:                                           # only a warning (decision of the user, 8 Dec 2026)
        _lim.warn("spheno.lto3l", None, t("used in the likelihood: {0}", ", ".join(lto3l)), out=out)
    rspec = getattr(a, "rule_spec", None) or {}
    _slha_needed(like, rspec)
    if rspec.get("slha"):
        print(t("  SLHA columns asked for: {0}", ", ".join(c for c, _, _ in rspec["slha"])), file=out)
    decays = _decay_columns(a, model, ws, pname, like, kind, out)
    if kind == "scan" and not a.likelihood and "smelli" not in stages:
        like = lk.Likelihood(like.data, like.derived, "user", like.smelli, like.min_mass, like.source, like.mass_tolerance) if like.data else None
    if like is not None and like.uses_smelli:
        try:
            mt.render_model(model)
        except mt.Unsupported as e:
            if a.likelihood or not like.data:
                raise ValueError(t("No default likelihood for this model: the EFT chain cannot translate it ({0}). Give data in the likelihood: block of the YAML and use --likelihood user.", e))
            print(t("  ⚠ The EFT chain cannot translate this model ({0}): only the data of the likelihood: block are used", e), file=out)
            like = lk.Likelihood(like.data, like.derived, "user", like.smelli, like.min_mass, like.source, like.mass_tolerance)
        if like.uses_smelli and "smelli" not in stages:
            stages.append("smelli")
    if "eft" in stages and "smelli" in stages:          # smelli runs the EFT chain too
        stages.remove("eft")
    from . import parallel as par
    jobs = par.check_jobs(getattr(a, "jobs", 1), stages)
    notes = {"decays": decays} if decays else {}       # part of the configuration (hash): no translated text here
    notes.update(rl.config(rspec))
    chain = None
    from .sarah_gen import model_name
    higgs, hnotes = _start_higgstools(a, model, ws, model_name(model), pname, outdir, out, like, stages)
    notes.update(hnotes)
    zstage, znotes = _start_zprime(a, ws, out, like, stages)
    if like is not None and like.mode == "user" and not like.data:
        if not (zstage is not None or getattr(like, "higgstools", False)):
            raise ValueError(t("The likelihood 'user' needs data in the likelihood: block of the YAML, or a veto at every "
                               "point (Z'-explorer, --higgstools) for a profile of vetoes only"))
        print(t("  No data: the profile shows the region that the vetoes allow (no chi2 terms)"), file=out)
    notes.update(znotes)
    why = _spheno_reasons(stages, decays, like, rspec)
    if why and "spheno" not in stages:              # SPheno runs only when something needs it (9 Dec 2026)
        stages.insert(0, "spheno")
        print(t("  SPheno runs at every point too: needed by {0}", ", ".join(why)), file=out)
    elif "spheno" not in stages:
        print(t("  No SPheno in this run: the EFT chain alone, valid where the lightest heavy mass of the Lagrangian "
                "is above --eft-min-mass"), file=out)
    if any(x in stages for x in sc.EFT_STAGES):
        min_mass = a.eft_min_mass or (like.min_mass if like else ec.MIN_MASS)
        obs = list(getattr(a, "obs", None) or smelli_settings.get("observables") or ec.DEFAULT_OBSERVABLES)
        tol = a.mass_tolerance if a.mass_tolerance is not None else (like.mass_tolerance if like else ec.MASS_TOLERANCE)
        rule = mt.scale_rule(getattr(a, "matching_scale", None))
        asked = getattr(a, "runner", None)
        chain = ec.EFTChain(model, ws, outdir / "eft", min_mass=min_mass, observables=obs, mass_tolerance=tol,
                            fix_ckm=a.fix_ckm or bool(smelli_settings.get("fix_ckm")), python=a.python,
                            smelli="smelli" in stages, runner=asked or "dsixtools", scale_rule=rule,
                            **({"smelli_threads": 1, "nice": par.NICE, "memory_fraction": 0.7 / jobs} if jobs > 1 else {}))
        a.eft_observables = obs                    # the columns of --output
        notes["eft_min_mass"] = min_mass
        notes["mass_tolerance"] = tol
        if getattr(a, "obs", None):
            notes["observables"] = obs
        if rule != "lightest":
            notes["matching_scale"] = rule
        if chain.smelli:
            if asked == "dsixtools":
                print(t("  ⚠ --runner dsixtools: smelli works with wilson (its likelihood needs the SMEFT: electroweak "
                        "and Higgs data); DsixTools runs with the stage eft"), file=out)
        else:
            notes["runner"] = chain.runner
        if rule != "lightest":
            print(t("  Matching scale at each point: {0}", t("the heaviest heavy mass") if rule == "heaviest"
                    else f"{rule:g} GeV"), file=out)
    try:
        ev = sc.Evaluator(a.spec, model, ws, stages, [sp.parse_assignment(x) for x in a.set], outdir / "work",
                          point=pname, chain=chain, higgs=higgs, zprime=zstage, decays=decays, rules=rspec,
                          scanned=[p.name for p in params])
    except BaseException:
        if higgs is not None:
            higgs.close(kill=True)
        raise
    if chain is None:
        if jobs > 1:
            print(t("  Starting {0} workers (each runs SPheno in its own folder{1})...", jobs,
                    t(" and has its own micrOMEGAs project") if "micromegas" in stages else ""), file=out, flush=True)
            try:
                ev = par.make_workers(ev, jobs, outdir, log=lambda msg: print(msg, file=out, flush=True))
            except BaseException:
                _close(ev, kill=True)
                raise
        return like, (like.wrap(ev) if like else ev), notes
    try:
        ev.check_eft_names(params)
        if a.set:
            print(t("  ⚠ --set changes only the SPheno input: the EFT chain uses the point of the YAML"), file=out)
        if chain.smelli:
            print(t("  EFT chain at every point (Matchete → smelli); EFT valid when the lightest new state is above {0:g} GeV",
                    chain.min_mass), file=out)
        elif chain.runner == "dsixtools":
            print(t("  EFT chain at every point without smelli (Matchete → DsixTools → flavio: flavio:<observable> "
                    "columns, no Δ log L); EFT valid when the lightest new state is above {0:g} GeV", chain.min_mass),
                  file=out)
        else:
            print(t("  EFT chain at every point without smelli (Matchete → flavio: flavio:<observable> columns, no "
                    "Δ log L); EFT valid when the lightest new state is above {0:g} GeV", chain.min_mass), file=out)
        chain.start(log=lambda msg: print(msg, file=out, flush=True))
        if not chain.smelli:                               # the stage 'eft': no sectors to choose, no data replaced
            if jobs > 1:
                print(t("  Starting {0} workers (a Matchete kernel and a flavio process each)...", jobs), file=out,
                      flush=True)
                ev = par.make_workers(ev, jobs, outdir, log=lambda msg: print(msg, file=out, flush=True))
            notes.update({"eft": "flavio", "eft_min_mass": chain.min_mass})
            if chain.runner == "dsixtools" and chain.dsix is not None and chain.dsix.version:
                print(t("  DsixTools {0}", chain.dsix.version), file=out)
            return like, like.wrap(ev) if like else ev, notes
        excl, rep = like.replacements(chain.smelli_observables) if like else ([], [])
        chain.exclude_observables = excl
        for o, sec, n in rep:
            print(t("  ⚠ The datum {0} of the likelihood: block replaces the observable {1} of smelli (sector {2}): it is left out of smelli",
                    o, n, ec.short_sector(sec)), file=out)
        if jobs > 1:                       # the other workers, after the first one (it has saved the Matchete pieces)
            print(t("  Starting {0} workers (a Matchete kernel and a smelli process each)...", jobs), file=out, flush=True)
            ev = par.make_workers(ev, jobs, outdir, log=lambda msg: print(msg, file=out, flush=True))
        include = a.include or smelli_settings.get("include")
        exclude = list(a.exclude or smelli_settings.get("exclude") or [])
        if like is not None and like.uses_higgs:          # HiggsSignals replaces smelli's Higgs data
            if include and "higgs" in include:
                include = [x for x in include if x != "higgs"]
                print(t("  ⚠ The smelli sector higgs is not used: HiggsSignals replaces it"), file=out)
            if "higgs" in chain.all_sectors() and "higgs" not in exclude:
                exclude.append("higgs")
        cands = [s for s in chain.all_sectors() if s not in {ec.short_sector(ec.sector_file(x)) if not x.startswith("fast:") else x for x in exclude}]
        chain.files(exclude)                                     # unknown names are an error
        nref = a.reference_points if a.reference_points is not None else int(smelli_settings.get("reference_points", ec.REFERENCE_POINTS))
        thr = a.threshold if a.threshold is not None else float(smelli_settings.get("threshold", ec.THRESHOLD))
        if include:
            chain.files(include)
            chain.sectors = list(include)
            cands = list(include)                                 # given by the user: no final check with all
            print(t("  smelli sectors (given): {0}", ", ".join(chain.sectors)), file=out)
        elif nref <= 0:
            chain.sectors = cands
            print(t("  smelli sectors: all ({0})", ", ".join(cands)), file=out)
        else:
            saved = outdir / "screening.json"
            old = json.loads(saved.read_text(encoding="utf-8")) if getattr(a, "resume", False) and saved.is_file() else None
            if old and old.get("candidates") == cands and old.get("threshold") == thr and old.get("points") == nref:
                chain.sectors = old["kept"]
                print(t("  smelli sectors (screening of the interrupted run): {0}", ", ".join(chain.sectors)), file=out)
            else:
                listed = getattr(a, "list_points", None)
                print(t("  Choosing the smelli sectors: {0} random points of the box with all of them ({1})...", nref, ", ".join(cands))
                      if listed is None else
                      t("  Choosing the smelli sectors: {0} points of the file, chosen at random, with all of them ({1})...",
                        min(nref, len(listed)), ", ".join(cands)), file=out, flush=True)
                t_scr = time.monotonic()
                scr = ev.screen(params, nref, getattr(a, "seed", None) or 1, thr, cands, log=_point_line,
                                points=getattr(a, "list_points", None))
                scr["seconds"] = round(time.monotonic() - t_scr, 1)
                notes["screening_seconds"] = scr["seconds"]
                print(t("  Screening done in {0}", _duration(scr["seconds"])), file=out)
                outdir.mkdir(parents=True, exist_ok=True)
                ec.save_screening(saved, scr)
                if scr["all_kept_no_valid_point"]:
                    print(t("  ⚠ No reference point has a valid EFT: all the sectors are kept"), file=out)
                else:
                    big = ", ".join(f"{s} ({scr['max_abs_dlogL'][s]:.2g})" for s in scr["kept"])
                    if all(scr["max_abs_dlogL"][s] <= thr for s in scr["kept"]):
                        print(t("  ⚠ No smelli sector changes by more than |Δ log L| = {0:g} at the {1} valid reference points; kept the one that changes most: {2}",
                                thr, scr["valid"], big), file=out)
                    else:
                        print(t("  smelli sectors kept (max |Δ log L| > {0:g} at {1} valid reference points): {2}",
                                thr, scr["valid"], big), file=out)
        notes.update({"smelli_sectors": list(chain.sectors), "smelli_candidates": cands,
                      "excluded_observables": excl, "eft_min_mass": chain.min_mass})
    except BaseException:
        ev.close(kill=True)
        raise
    return like, like.wrap(ev) if like else ev, notes


def _auto_labels(spec, labels, cols):
    """LaTeX labels of the parameters of the Lagrangian from the model (latex of sarah.couplings), for the columns
    that the labels: block of the YAML and the options do not name."""
    from . import plot as pl
    try:
        model = load_model(spec)
    except Exception:                                    # pragma: no cover - the YAML was already read
        return labels
    for c in cols:
        if c and c not in labels:
            lab = pl.param_label(model, c)
            if lab:
                labels[c] = lab
    return labels


def _duration(sec):
    sec = float(sec or 0)
    return f"{sec:.0f} s" if sec < 120 else (f"{sec / 60:.1f} min" if sec < 7200 else f"{sec / 3600:.1f} h")


def _report_time(res, seconds, n, out, wall=False):
    """Total time of a run and the mean per evaluation of the chain (in the summary and the output)."""
    if not seconds:
        return
    res["seconds_total"] = round(float(seconds), 1)
    mean = float(seconds) / n if n else 0.0
    res["seconds_per_evaluation"] = round(mean, 2)
    print(t("  Time: {0} ({1:.1f} s per evaluation of the chain)", _duration(seconds), mean)
          + ("" if wall else t(" (sum over the points)")), file=out)


def _report_mass_shift(rows, tol, res, out):
    """Count the points where SPheno and the Lagrangian disagree on a heavy mass by more than ``tol``."""
    tol = 0.10 if tol is None else tol
    bad = [r for r in rows if r.get("status") == "ok" and (r.get("obs") or {}).get("mass_shift", 0) > tol]
    res["mass_shift_points"] = len(bad)
    if bad:
        worst = max(r["obs"]["mass_shift"] for r in bad)
        print(t("  ⚠ {0} points where a heavy mass of SPheno differs by more than {1:.0%} from the Lagrangian mass used by the EFT chain (largest {2:.0%}): there the two chains do not describe the same states (column mass_shift)",
                len(bad), tol, worst), file=out)


def _report_higgstools(rows, res, out):
    """Points excluded by HiggsBounds and points whose m_h is outside the window of HiggsSignals."""
    ok = [r for r in rows if r.get("status") == "ok"]
    hb = sum(1 for r in ok if (r.get("obs") or {}).get("hb_allowed") == 0.0)
    mh = [(r.get("info") or {}).get("mh_outside") for r in ok if (r.get("info") or {}).get("mh_outside") is not None]
    res["hb_excluded"], res["mh_outside"] = hb, len(mh)
    print(t("  HiggsBounds excludes {0} of {1} points", hb, len(ok)), file=out)
    if mh:
        print(t("  ⚠ At {0} points m_h is outside the window of HiggsSignals (from {1:.1f} to {2:.1f} GeV)",
                len(mh), min(mh), max(mh)), file=out)


def _close(ev, kill=False):
    if hasattr(ev, "close"):
        ev.close(kill=kill)


def _refine_setup(a, block, method, n):
    """--refine (or refine: of the YAML block of scan) -> {"where": parsed conditions, "config": for scan.json} or
    None."""
    from . import plot as pl
    rb = block.get("refine") or {}
    if rb and not isinstance(rb, dict):
        raise ValueError(t("scan.refine of the YAML: a mapping with where:, points: and width:"))
    conds = list(a.refine or ([rb["where"]] if isinstance(rb.get("where"), str) else rb.get("where") or []))
    if not conds:
        if a.refine_points or a.refine_width:
            raise ValueError(t("--refine-points and --refine-width go with --refine CONDITION"))
        return None
    if method == "list":
        raise ValueError(t("--refine draws new points around those of a sampling: not with a list scan"))
    where = pl.parse_where(conds)
    npts = a.refine_points if a.refine_points is not None else int(rb.get("points", n))
    width = a.refine_width if a.refine_width is not None else rb.get("width")
    if npts < 1:
        raise ValueError(t("--refine-points must be 1 or more"))
    if width is not None and not 0 < float(width) <= 1:
        raise ValueError(t("--refine-width is a fraction of the range: between 0 and 1"))
    return {"where": where, "config": {"where": conds, "points": npts,
                                       **({"width": float(width)} if width is not None else {})}}


def _refine_points(rows, params, refine, seed, accept, out):
    """The points of the refinement from the rows of the scan (scan.refine_points)."""
    from . import plot as pl
    from . import scan as sc
    sel = [r for r, f in zip(rows, [sc.flat(r) for r in rows])
           if r.get("status") == "ok" and pl.select([f], refine["where"])]
    cfg = refine["config"]
    if not sel:
        print(t("  No point satisfies {0}: no refinement", " and ".join(cfg["where"])), file=out, flush=True)
        return []
    more = sc.refine_points(params, sel, cfg["points"], cfg.get("width"), seed, accept)
    print(t("  Refinement: {0} points around {1} that satisfy {2}", len(more), len(sel), " and ".join(cfg["where"])),
          file=out, flush=True)
    return more


def _report_rules(rows, res, out):
    """Points that the rules of the run stopped before the chain: conditions, relations, tuning."""
    kinds = {"condition_failed": 0, "relation_failed": 0, "tune_failed": 0}
    for r in rows:
        st = str(r.get("status") or "")
        for k in kinds:
            if st.startswith(k):
                kinds[k] += 1
    tuned = [(r.get("info") or {}).get("tune_evals") for r in rows if (r.get("info") or {}).get("tune_evals")]
    if kinds["condition_failed"]:
        res["condition_failed"] = kinds["condition_failed"]
        print(t("  {0} points do not satisfy the conditions (not evaluated)", kinds["condition_failed"]), file=out)
    if kinds["relation_failed"]:
        res["relation_failed"] = kinds["relation_failed"]
        print(t("  ⚠ At {0} points a relation could not be evaluated (status relation_failed)",
                kinds["relation_failed"]), file=out)
    if tuned or kinds["tune_failed"]:
        res["tune_failed"] = kinds["tune_failed"]
        if tuned:
            res["tune_evals_mean"] = round(sum(tuned) / len(tuned), 1)
        print(t("  Tuning: solved at {0} points ({1:.1f} runs of SPheno each on average), failed at {2}",
                len(tuned), res.get("tune_evals_mean", 0.0), kinds["tune_failed"]), file=out)


def scan_main(argv):
    from . import params as pm
    from . import plot as pl
    from . import scan as sc
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate scan",
                                 description=t("Parameter scan: runs SPheno (and optionally micrOMEGAs and the EFT chain with smelli) at many parameter points and stores a table"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--param", action="append", metavar="NAME=min:max[:log]", default=[],
                    help=t("parameter to scan: a name of the Lagrangian (lambda5=1e-11:1e-9:log, y_N[1,2]=..., Im(y_N[1,2])=..., M_N[1]=200:1000) or an entry of the SPheno input (MINPAR.5=...) (repeatable; def.: scan.params of the YAML); NAME=v1,v2,... takes only those values, and NAME=v fixes the parameter at one value"))
    ap.add_argument("--points", type=int, help=t("number of points (def.: scan.points of the YAML, or 100)"))
    ap.add_argument("--method", choices=sc.METHODS + (sc.LIST,),
                    help=t("random, lhs (Latin hypercube), sobol (a Sobol sequence: covers the box more evenly, and a "
                           "finished scan can get more points), grid, or list: the points of the file of --from (def.: "
                           "random; list with --from)"))
    ap.add_argument("--from", dest="from_file", metavar="FILE.csv",
                    help=t("with --method list: a CSV file with one column per parameter (names as in --param) and one point per row; the parameters that are not in it take the values of the point (def.: scan.from of the YAML)"))
    ap.add_argument("--seed", type=int, help=t("seed of the sampling (def.: 1; with --method list it only chooses the reference points of the screening of the smelli sectors)"))
    ap.add_argument("--stages", help=t("what to compute at each point: spheno, micromegas, eft (the EFT chain with "
                                       "flavio's predictions, without smelli), smelli (the EFT chain with smelli's "
                                       "Δ log L) (def.: spheno)"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("named point of the points: block whose values the parameters that are not scanned take (def.: the base point)"))
    ap.add_argument("--set", action="append", metavar="BLOCK.i[.j]=value", default=[],
                    help=t("fixed change to the SPheno input, on top of the YAML (repeatable)"))
    ap.add_argument("--label", help=t("name of the scan (def.: scan-<date>); its results go to results/<Model>/scan/<label>"))
    ap.add_argument("--resume", action="store_true",
                    help=t("continue an interrupted scan with the same label and configuration; with --method random or "
                           "sobol, also a finished one with more --points"))
    ap.add_argument("--max-time", type=float, metavar="SECONDS", help=t("stop after this time (the scan can be resumed)"))
    ap.add_argument("--refine", action="append", metavar="CONDITION", default=[],
                    help=t("after the points of the scan, draw more around those that satisfy this condition on the "
                           "columns, e.g. 'omega_h2>0.11' (repeatable: all of them; def.: refine.where of the YAML "
                           "block)"))
    ap.add_argument("--refine-points", type=int, metavar="N",
                    help=t("points of the refinement (def.: refine.points of the YAML, or as many as the scan has)"))
    ap.add_argument("--refine-width", type=float, metavar="FRACTION",
                    help=t("spread of the refinement around each point, as a fraction of the range of each parameter "
                           "(def.: half the typical distance between the points that satisfy the condition)"))
    ap.add_argument("--keep-columns", action="store_true",
                    help=t("with --from: the columns that are not parameters of the model (earlier results, labels) "
                           "are carried unchanged to --output instead of being an error"))
    ap.add_argument("--output", metavar="FILE.csv",
                    help=t("write every point to this CSV file as soon as it is done, in the order of the scan (inside "
                           "the work folder, e.g. exchange/; an existing file is not overwritten): with --from, the "
                           "original columns of the file first; then the columns of --column, or with the EFT chain "
                           "flavio_<observable>, and the status"))
    ap.add_argument("--column", action="append", metavar="COLUMN", default=[],
                    help=t("a column of --output, e.g. 'm(etR)', omega_h2, chi2, 'flavio:BR(mu->egamma)' (repeatable; "
                           "def.: columns: of the YAML block; without the EFT chain at least one is needed)"))
    ap.add_argument("--output-where", action="append", metavar="CONDITION", default=[],
                    help=t("write to --output only the points that satisfy this condition, e.g. 'm(etR)<800' "
                           "(repeatable)"))
    _jobs_arg(ap)
    _likelihood_args(ap)
    _decay_arg(ap)
    _rules_args(ap)
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("A scan needs a work folder (workspace.yaml)"), 2)
    table = None
    block = _yaml_block(a.spec, "scan")
    out = sys.stderr if a.json else sys.stdout
    ev = None
    sampling = None
    try:
        a.rule_spec = spec = _rule_spec(a, block)
        pname = pm.check_point(model, a.point)
        method = a.method or (sc.LIST if a.from_file else block.get("method") or (sc.LIST if block.get("from") else "random"))
        seed = a.seed if a.seed is not None else int(block.get("seed", 1))
        a.seed = seed
        from_file = digest = None
        if method == sc.LIST:
            if a.param:
                raise ValueError(t("--param does not go with --method list: the parameters are the columns of the file"))
            if a.from_file:
                from_file = Path(a.from_file)
            elif block.get("from"):
                from_file = Path(str(block["from"]))
                if not from_file.is_absolute():
                    from_file = Path(a.spec).resolve().parent / from_file
            else:
                raise ValueError(t("--method list needs the file of points: --from FILE.csv (or scan.from in the YAML)"))
            is_param = None
            if a.keep_columns:
                sp_names = pm.specs(model)
                is_param = lambda n: sc.is_model_parameter(model, n, sp_names)      # noqa: E731
            if is_param is not None and not _rule_spec_empty(spec):     # a column used by a relation is a variable
                from . import rules as rl
                used = set(rl.PointRules(spec, model, pname).used())
                is_param = (lambda f: lambda n: f(n) or n in used)(is_param)
            params, listed, digest, table = sc.read_table_points(from_file, is_param)
            if a.points is not None and not 0 < a.points <= len(listed):
                raise ValueError(t("--points {0}: the file has {1} points", a.points, len(listed)))
            points = listed[:a.points] if a.points else listed
            a.list_points = points                       # the screening of the smelli sectors picks among them
            stages = _stages(a.stages or block.get("stages") or "spheno")
            sc.check_names(model, params, _auxiliary(model, params, spec))
            if a.refine or block.get("refine"):
                raise ValueError(t("--refine draws new points around those of a sampling: not with a list scan"))
        else:
            if a.from_file:
                raise ValueError(t("--from goes with --method list"))
            if a.keep_columns:
                raise ValueError(t("--keep-columns goes with a list scan (--from FILE.csv)"))
            params, stages = _scan_setup(a, block)
            n = a.points or int(block.get("points", 100))
            sc.check_names(model, params, _auxiliary(model, params, spec))
            accept = None
            if spec["require"] or spec["relations"]:
                from . import rules as rl
                from .steps import spheno as sp_
                pre = rl.PointRules(spec, model, pname, sp_.yaml_assignments(model, point=pname)
                                    + [sp_.parse_assignment(x) for x in a.set], [p.name for p in params])
                pre.check()
                accept = pre.acceptor()
            if not params and spec["tune"]:      # --tune alone: the point of --point, with the tuned parameter solved
                if a.refine or block.get("refine"):
                    raise ValueError(t("--refine draws new points around those of a sampling: not with --tune alone"))
                points = sampling = sc.Sampling()
                if accept is None or accept({}):
                    sampling.append({})
                else:
                    sampling.rejected = 1
            else:
                points = sampling = sc.sample(params, n, method, seed, accept=accept)
        refine = _refine_setup(a, block, method, len(points))
        label = a.label or time.strftime("scan-%Y%m%d-%H%M%S")
        outdir = ws.results(name, "scan") / label
        if not a.resume and ((outdir / "scan.json").exists() or (outdir / "points.jsonl").exists()):
            raise FileExistsError(t("{0} already exists: use another --label or --resume", outdir))
        print(t("hepmate scan · {0}", name), file=out)
        _print_rules(spec, out)
        if sampling is not None and sampling.rejected:
            print(t("  The conditions rejected {0} of {1} points drawn", sampling.rejected,
                    sampling.rejected + len(sampling)), file=out)
        if sampling is not None and sampling.grid_nodes:
            print(t("  Grid: {0} nodes ({1})", len(sampling) + sampling.rejected,
                    " x ".join(f"{p.name} {k}" for p, k in zip(params, sampling.grid_nodes))), file=out)
        if table and table["carried"]:
            print(t("  {0} columns of the file are not parameters and are carried unchanged: {1}", len(table["carried"]),
                    ", ".join(table["carried"][:6]) + (" ..." if len(table["carried"]) > 6 else "")), file=out)
        output = None
        if a.output:
            output = Path(a.output)
            if not output.is_absolute():
                output = Path.cwd() / output
            try:
                ws.require_inside(output, t("The output file"))
            except PermissionError as e:
                return _fail(str(e), 4)
            if output.exists() and not a.resume:
                raise FileExistsError(t("{0} already exists: choose another name for --output (nothing is overwritten)",
                                        _rel(output, ws)))
        columns = list(a.column or block.get("columns") or [])
        if (columns or a.output_where) and output is None:
            raise ValueError(t("--column and --output-where choose what goes to --output: give --output FILE.csv"))
        where = pl.parse_where(a.output_where) if a.output_where else []
        _parameter_overrides(model, out, pname)
        like, ev, notes = _setup_likelihood(a, model, ws, stages, params, pname, outdir, out, "scan")
        writer = None
        if output is not None:
            obs_cols = getattr(a, "eft_observables", None)
            if not columns and not obs_cols:
                _close(ev, kill=True)
                raise ValueError(t("--output needs the columns to write: give --column (e.g. --column 'm(etR)' "
                                   "--column omega_h2), or add the stage eft for flavio's predictions"))
            from .decays import canonical as dcanon
            cols = [(c, dcanon(c)) for c in columns] if columns else [(f"flavio_{o}", f"flavio:{o}") for o in obs_cols]
            names = table["names"] if table else []
            st_name = "flavio_status" if not columns else ("hepmate_status" if "status" in names else "status")
            writer = sc.RowWriter(output, table, cols, status=st_name, resume=a.resume, where=where,
                                  params=[p.name for p in params])
    except FileExistsError as e:
        return _fail(str(e), 3)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        return _fail(str(e), 2)
    cfg = {"model": name, "spec": str(a.spec), "label": label, "method": method, "seed": seed, "stages": stages,
           "params": [p.as_dict() for p in params], "set": list(a.set), "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if sampling is not None and sampling.rejected:
        cfg["rejected"] = sampling.rejected       # not in the configuration hash
    if refine is not None:
        cfg["refine"] = refine["config"]
    if from_file is not None:
        cfg["points_file"] = str(from_file)       # not in the configuration hash; its content is:
        cfg["points_sha256"] = digest
    if pname != pm.BASE:
        cfg["point"] = pname           # part of the configuration, so a resume cannot mix points
    if like is not None:
        cfg["likelihood"] = like.mode
        if like.derived:
            cfg["derived"] = like.derived
    cfg.update(notes)
    print(t("  Scan {0}: {1} points ({2}), parameters: {3}; stages: {4}", label, len(points), method,
            ", ".join(p.name for p in params), ", ".join(stages)), file=out)
    if refine is not None:
        print(t("  Then up to {0} points around those that satisfy {1}", refine["config"]["points"],
                " and ".join(refine["config"]["where"])), file=out)
    t_wall = time.monotonic()
    refine_fn = None
    if refine is not None:
        accept = ev.rules.acceptor() if getattr(ev, "rules", None) is not None else None
        refine_fn = lambda rows: _refine_points(rows, params, refine, seed, accept, out)   # noqa: E731
    try:
        summary = sc.run_scan(outdir, cfg, params, points, ev, resume=a.resume, max_time=a.max_time,
                              log=_point_line, chi2_of=like.chi2 if like else None,
                              on_row=writer.add if writer else None, refine=refine_fn)
    except (FileExistsError, ValueError) as e:
        return _fail(str(e), 3)
    finally:
        _close(ev, kill=sys.exc_info()[0] is not None)
        if writer is not None:
            writer.close()
    summary.update({"label": label, "model": name, "stages": stages, "jobs": getattr(ev, "jobs", 1)})
    print(t("  Done: {0} of {1} points, {2} ok, {3} failed", summary["done"], summary["points"], summary["ok"],
            summary["failed"]) + (t(" (stopped: {0})", summary["stopped"]) if summary["stopped"] else ""), file=out)
    _report_rules(sc.read_rows(outdir / "points.jsonl"), summary, out)
    if "smelli" in stages:
        rows = sc.read_rows(outdir / "points.jsonl")
        bad = sum(1 for r in rows if r["status"] == "ok" and r["obs"].get("eft_valid") == 0.0)
        summary["eft_not_valid"] = bad
        if bad:
            print(t("  {0} points with the EFT not valid (no smelli likelihood there)", bad), file=out)
        _report_mass_shift(rows, notes.get("mass_tolerance"), summary, out)
    if "higgstools" in stages:
        _report_higgstools(sc.read_rows(outdir / "points.jsonl"), summary, out)
    if "zprime" in stages:
        _report_zprime(sc.read_rows(outdir / "points.jsonl"), summary, out)
    _report_ckm(sc.read_rows(outdir / "points.jsonl"), summary, out)
    _report_decays(sc.read_rows(outdir / "points.jsonl"), notes.get("decays"), summary, out)
    _report_limitations(sc.read_rows(outdir / "points.jsonl"), summary, out)
    _report_time(summary, sum(r.get("seconds") or 0 for r in sc.read_rows(outdir / "points.jsonl")), summary["done"], out)
    if summary["jobs"] > 1:
        summary["seconds_wall"] = round(time.monotonic() - t_wall, 1)
        print(t("  Wall time: {0} with {1} workers", _duration(summary["seconds_wall"]), summary["jobs"]), file=out)
    print(t("  Table: {0}", _rel(summary["csv"], ws)), file=out)
    if writer is not None:
        summary["output"], summary["output_rows"] = str(output), writer.written
        print(t("  Output: {0} ({1} rows, in the order of the file)", _rel(output, ws), writer.written)
              if table else t("  Output: {0} ({1} rows, in the order of the scan)", _rel(output, ws), writer.written),
              file=out)
    if a.json:
        print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0 if summary["ok"] else 1


def _print_best(res, like, n_params, out, ws, folder):
    """Best point, terms of the user's data, comparison with the SM and the check with all the sectors."""
    b = res["best"]
    if "vetoes_only" in (res.get("warnings") or []):
        print(t("  No term of the chi2 varies over the plane (only vetoes): the plane shows an allowed region, with no best point"),
              file=out)
        return
    if "allowed_region_only" in (res.get("warnings") or []):
        print(t("  Lowest chi2 on the plane: {0:.4g} ({1} evaluations); the data prefer no point over the SM, so it is not a best fit",
                b["chi2"], res["evaluations"]), file=out)
    else:
        print(t("  Best fit: chi2 = {0:.4g} ({1} evaluations)", b["chi2"], res["evaluations"])
              + (t(", chi2/dof = {0:.3g}, p = {1:.3g}", res["chi2_dof"], res["p_value"]) if "p_value" in res else ""),
              file=out)
    for k, v in b["params"].items():
        print(f"    {k} = {v:.6g}", file=out)
    if b.get("dchi2_smelli") is not None and like.mode == "both":
        print(t("    smelli: Δχ² = {0:.4g} with respect to the SM", b["dchi2_smelli"]), file=out)
    for x in b.get("terms") or []:
        tg = "curve" if x["target"] is None else f"{x['target']:.4g}"
        print(f"    {x['observable']:<18} model {x['model']:.4g}  target {tg}  pull {x['pull']:+.2f}", file=out)
    sm = res.get("sm")
    if sm:
        if sm["sigma"] >= 1:
            print(t("  The best fit is better than the SM by Δχ² = {0:.3g} ({1:.1f} σ for {2} parameters)",
                    -sm["dchi2_best_minus_sm"], sm["sigma"], n_params), file=out)
        else:
            print(t("  No preference over the SM (Δχ² best − SM = {0:.3g}): smelli gives an allowed region, not a preferred point; the decoupling limit fits as well as the SM",
                    sm["dchi2_best_minus_sm"]), file=out)
    alls = res.get("all_sectors")
    if alls:
        if alls.get("status") == "ok" and alls.get("difference") is not None:
            print(t("  With every smelli sector at the best point: chi2 = {0:.4g} (difference {1:+.3g} with respect to the sectors used)",
                    alls["chi2"], alls["difference"]), file=out)
        else:
            print(t("  The check with every smelli sector failed: {0}", alls.get("status")), file=out)
    if like.uses_smelli:
        print(t("  smelli contains no dark-matter data and no direct searches: add them in the likelihood: block if they matter"), file=out)
    print(t("  Results: {0}", _rel(Path(folder) / "best.json", ws)), file=out)


def fit_main(argv):
    from . import params as pm
    from . import fit as ft
    from . import scan as sc
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate fit",
                                 description=t("Chi-square fit: finds the parameter point with the lowest chi2 of the likelihood (smelli by default, plus the data of the likelihood: block of the YAML)"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--param", action="append", metavar="NAME=min:max[:log]", default=[],
                    help=t("parameter to fit: a name of the Lagrangian (lambda5, y_N[1,2], ...) or an entry of the SPheno input (MINPAR.5) (repeatable; def.: fit.params, then scan.params of the YAML)"))
    ap.add_argument("--point", metavar="NAME",
                    help=t("named point of the points: block whose values the parameters that are not fitted take (def.: the base point)"))
    ap.add_argument("--method", choices=ft.METHODS, help=t("de (differential evolution, global, def.) or nelder-mead (local)"))
    ap.add_argument("--max-evals", type=int, help=t("maximum number of evaluations of the chain (def.: 300)"))
    ap.add_argument("--seed", type=int, help=t("seed of the optimizer (def.: 1)"))
    ap.add_argument("--stages", help=t("what to compute at each point: spheno, micromegas, smelli (def.: fit.stages or spheno; smelli is added when the likelihood uses it)"))
    ap.add_argument("--set", action="append", metavar="BLOCK.i[.j]=value", default=[],
                    help=t("fixed change to the SPheno input, on top of the YAML (repeatable)"))
    ap.add_argument("--from-scan", metavar="LABEL", help=t("start from the best point (lowest chi2) of this scan"))
    ap.add_argument("--label", help=t("name of the fit (def.: fit-<date>); its results go to results/<Model>/fit/<label>"))
    ap.add_argument("--max-time", type=float, metavar="SECONDS", help=t("stop after this time"))
    _likelihood_args(ap)
    _decay_arg(ap)
    _rules_args(ap)
    _jobs_arg(ap)
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("A fit needs a work folder (workspace.yaml)"), 2)
    block = _yaml_block(a.spec, "fit")
    out = sys.stderr if a.json else sys.stdout
    try:
        if a.param:
            params = [sc.parse_param(x) for x in a.param]
        else:
            params = sc.params_from_yaml(block.get("params") or _yaml_block(a.spec, "scan").get("params"))
        if not params:
            raise ValueError(t("A fit needs parameters: give --param NAME=min:max or fit.params in the YAML"))
        sc.no_discrete(params, "fit")
        a.rule_spec = _rule_spec(a, block)
        sc.check_names(model, params, _auxiliary(model, params, a.rule_spec))
        stages = _stages(a.stages or block.get("stages") or "spheno")
        method = a.method or block.get("method", "de")
        seed = a.seed if a.seed is not None else int(block.get("seed", 1))
        a.seed = seed
        max_evals = a.max_evals or int(block.get("max_evals", 300))
        label = a.label or time.strftime("fit-%Y%m%d-%H%M%S")
        outdir = ws.results(name, "fit") / label
        if (outdir / "fit.json").exists() or (outdir / "history.jsonl").exists():
            raise FileExistsError(t("{0} already exists: use another --label", outdir))
        print(t("hepmate fit · {0}", name), file=out)
        _print_rules(a.rule_spec, out)
        pname = pm.check_point(model, a.point)
        _parameter_overrides(model, out, pname)
        x0 = None
        if method != "de" and a.jobs != 1:              # before any worker is started
            print(t("  ⚠ --jobs is ignored with --method {0}, which evaluates one point after the other", method), file=out)
            a.jobs = 1
        like, ev, notes = _setup_likelihood(a, model, ws, stages, params, pname, outdir, out, "fit")
        if a.from_scan:
            x0 = _best_of_scan(ws.results(name, "scan") / a.from_scan, like)
    except FileExistsError as e:
        return _fail(str(e), 3)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        if "ev" in locals():
            _close(ev, kill=True)
        return _fail(str(e), 2)
    cfg = {"model": name, "spec": str(a.spec), "label": label, "stages": stages, "set": list(a.set),
           "params": [p.as_dict() for p in params], "created": time.strftime("%Y-%m-%dT%H:%M:%S"), **notes}
    if pname != pm.BASE:
        cfg["point"] = pname
    if like.derived:
        cfg["derived"] = like.derived
    print(t("  Fit {0}: likelihood {1} ({2} data), parameters: {3}; method {4}, at most {5} evaluations",
            label, like.mode, len(like.data) if like.uses_data else 0, ", ".join(p.name for p in params), method,
            max_evals), file=out)
    final = None
    if "smelli" in stages and set(notes.get("smelli_sectors") or []) != set(notes.get("smelli_candidates") or []):
        final = lambda values: ev.full(values, notes["smelli_candidates"])
    if getattr(ev, "jobs", 1) > 1:
        print(t("  Differential evolution by generations (updating deferred): the same fit for a given seed with any number of workers above one, a different path from --jobs 1"),
              file=out)
    t_wall = time.monotonic()
    try:
        res = ft.run_fit(outdir, cfg, params, like, ev, method, max_evals, seed, x0, log=_point_line,
                         max_time=a.max_time, final=final)
    except FileExistsError as e:
        return _fail(str(e), 3)
    except (ValueError, RuntimeError) as e:
        return _fail(str(e), 2)
    finally:
        _close(ev, kill=sys.exc_info()[0] is not None)
    res.update({"label": label, "model": name, "stages": stages})
    b = res.get("best")
    if b is None:
        print(t("  No evaluation has a chi2: see {0}", _rel(outdir, ws)), file=out)
    else:
        _print_best(res, like, len(params), out, ws, outdir)
        _best_point_block(model, {**b, "params": _point_values(ev, b, a.rule_spec)}, pname, a.set, label, stages, res,
                          outdir, out, ws)
    if res.get("no_chi2", 0) - res.get("hb_excluded", 0) - res.get("zp_excluded", 0):
        print(t("  {0} evaluations without chi2 (EFT not valid there)",
                res["no_chi2"] - res.get("hb_excluded", 0) - res.get("zp_excluded", 0)), file=out)
    hist = sc.read_rows(outdir / "history.jsonl")
    if "smelli" in stages:
        _report_mass_shift(hist, notes.get("mass_tolerance"), res, out)
    if "higgstools" in stages:
        _report_higgstools(hist, res, out)
    if "zprime" in stages:
        _report_zprime(hist, res, out)
    _report_ckm(hist, res, out)
    _report_decays(hist, notes.get("decays"), res, out)
    _report_limitations(hist, res, out)
    _report_rules(hist, res, out)
    _report_time(res, sum(r.get("seconds") or 0 for r in hist), res["evaluations"], out)
    if res.get("jobs", 1) > 1:
        res["seconds_wall"] = round(time.monotonic() - t_wall, 1)
        print(t("  Wall time: {0} with {1} workers", _duration(res["seconds_wall"]), res["jobs"]), file=out)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    return 0 if b else 1


def _point_values(ev, row, spec):
    """The parameters of the model at a point of a run: the relations applied, without the variables of the run,
    with the tuned parameter (the best point of a fit is written with them)."""
    vals = dict(row.get("params") or {})
    if hasattr(ev, "model_values"):
        try:
            vals = ev.model_values(vals)
        except ArithmeticError:
            pass
    tune = (spec or {}).get("tune")
    obs = row.get("obs") or {}
    if tune and tune["param"] in obs:
        vals[tune["param"]] = obs[tune["param"]]
    return vals


def _best_point_block(model, b, pname, sets, label, stages, res, outdir, out, ws):
    """The best point of a fit as a named point of points: (hepmate.fit.best_point): printed, saved in
    best_point.yaml and in best.json (``point_block``). The YAML of the user is not changed."""
    from . import fit as ft
    from . import params as pm
    from .steps import spheno as sp
    entries = [sp.parse_assignment(x) for x in sets]
    try:
        bp = ft.best_point(model, b["params"], pname, entries, ft.point_name(label))
    except (ValueError, KeyError) as e:                      # never lose the fit because of the block
        print(t("  ⚠ The best point could not be written as a named point: {0}", e), file=out)
        return
    if bp is None:
        print(t("  ℹ No points: block for the best point: the YAML has no parameters: block (a named point needs it); the values are in best.json"),
              file=out)
        return
    head = f"hepmate fit {label}: chi2 = {b['chi2']:.6g}" + (f", from the point {pname}" if pname != pm.BASE else "")  # a file: English
    text = bp["text"].replace("points:\n", f"points:\n  # {head}\n", 1)
    f = Path(outdir) / "best_point.yaml"
    f.write_text(text, encoding="utf-8")
    res["point_block"] = {k: bp[k] for k in ("name", "values", "not_in_block", "warnings", "same")}
    res["point_block"].update({"text": text, "file": str(f)})
    bj = Path(outdir) / "best.json"
    try:
        d = json.loads(bj.read_text(encoding="utf-8"))
        d["point_block"] = res["point_block"]
        bj.write_text(json.dumps(d, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    except (OSError, ValueError):
        pass
    print(t("  The best point as a named point ({0}): paste it into the YAML (if it already has a points: block, only the lines below points:), then use --point {1}",
            _rel(f, ws), bp["name"]), file=out)
    for ln in text.rstrip("\n").splitlines():
        print("    " + ln, file=out)
    if bp["not_in_block"]:
        print(t("  ⚠ Not part of the point (SPheno entries that are the input of no parameter of the Lagrangian; give them again with --set or in sarah.spheno.input): {0}",
                ", ".join(bp["not_in_block"])), file=out)
    if "smelli" in stages:
        moved = [x for x in entries if pm.entry_name(model, x[0], x[1]) is not None]
        if moved:
            print(t("  ⚠ With the EFT chain, --set changed only the SPheno input of the fit; in the point these values go to both chains: {0}",
                    ", ".join(f"{bk}.{'.'.join(map(str, k))}" for bk, k, _ in moved)), file=out)
    if bp["warnings"]:
        print(t("  ⚠ Read back from the YAML, the point differs from the one of the fit in: {0} (an entry of sarah.spheno.input wins over a named point, or parameters: does not give that coupling)",
                ", ".join(t("the point in the names of the Lagrangian") if w == "lagrangian" else w for w in bp["warnings"])), file=out)


def _best_of_scan(folder, like):
    """Parameters of the point of a scan with the lowest chi2 (for --from-scan)."""
    from . import scan as sc
    rows = sc.read_rows(Path(folder) / "points.jsonl")
    if not rows:
        raise FileNotFoundError(t("No scan found in {0}", folder))
    best = None
    for r in rows:
        if r["status"] != "ok":
            continue
        try:
            c2 = like.chi2(like.add_derived(r["params"], {**r["params"], **r["obs"]}))
        except KeyError as e:
            raise ValueError(t("The scan has no column {0}", e.args[0])) from None
        except ArithmeticError:
            continue
        if c2 is not None and (best is None or c2 < best[0]):
            best = (c2, r["params"])
    if best is None:
        raise ValueError(t("The scan has no point with chi2"))
    return best[1]


def profile_main(argv):
    from . import params as pm
    from . import profile as pf
    from . import scan as sc
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate profile",
                                 description=t("Regions of a plane of two parameters: chi2 of the likelihood (smelli by default, plus the data of the likelihood: block) on a grid refined along the contours, with the regions at 1, 2 and 3 sigma"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--x", metavar="NAME=min:max[:log]", help=t("parameter on the x axis, e.g. \"M_N[1]=1000:5000:log\" (def.: profile.x of the YAML)"))
    ap.add_argument("--y", metavar="NAME=min:max[:log]", help=t("parameter on the y axis (def.: profile.y of the YAML)"))
    ap.add_argument("--param", action="append", metavar="NAME=min:max[:log]", default=[],
                    help=t("other parameter to minimize chi2 over at every node (repeatable; def.: profile.params of the YAML, or none: the other parameters keep the values of the point)"))
    ap.add_argument("--grid", help=t("nodes per axis, N or NXxNY (def.: profile.grid of the YAML, or 12)"))
    ap.add_argument("--adapt", type=int, help=t("passes of refinement along the contours (def.: profile.adapt of the YAML, or 2; 0: none)"))
    ap.add_argument("--max-refine", type=int, metavar="N",
                    help=t("maximum number of nodes added by the refinement (def.: profile.max_refine of the YAML, or as many as the grid has)"))
    ap.add_argument("--evals-per-node", type=int, help=t("maximum evaluations of the chain per node when there are other free parameters (def.: 40)"))
    ap.add_argument("--best-evals", type=int, help=t("evaluations to refine the best fit from the best node (def.: 20; 0: none)"))
    ap.add_argument("--point", metavar="NAME", help=t("named point of the points: block whose values the other parameters take (def.: the base point)"))
    ap.add_argument("--stages", help=t("what to compute at each point: spheno, micromegas, smelli (def.: profile.stages, fit.stages or spheno; smelli is added when the likelihood uses it)"))
    ap.add_argument("--set", action="append", metavar="BLOCK.i[.j]=value", default=[],
                    help=t("fixed change to the SPheno input, on top of the YAML (repeatable)"))
    ap.add_argument("--label", help=t("name of the profile (def.: profile-<date>); its results go to results/<Model>/profile/<label>"))
    ap.add_argument("--resume", action="store_true", help=t("continue an interrupted profile with the same label and configuration"))
    ap.add_argument("--max-time", type=float, metavar="SECONDS", help=t("stop after this time (the profile can be resumed)"))
    ap.add_argument("--no-plot", action="store_true", help=t("do not draw the regions at the end"))
    _jobs_arg(ap)
    _likelihood_args(ap)
    _decay_arg(ap)
    _rules_args(ap)
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("A profile needs a work folder (workspace.yaml)"), 2)
    block = _yaml_block(a.spec, "profile")
    out = sys.stderr if a.json else sys.stdout

    def one(text, key):
        if text:
            return sc.parse_param(text)
        ps = sc.params_from_yaml(block.get(key))
        if len(ps) != 1:
            raise ValueError(t("Give --{0} NAME=min:max[:log] (or profile.{0} with one entry in the YAML)", key))
        return ps[0]
    try:
        px, py = one(a.x, "x"), one(a.y, "y")
        free = [sc.parse_param(x) for x in a.param] if a.param else sc.params_from_yaml(block.get("params"))
        sc.no_discrete([px, py] + free, "profile")
        a.rule_spec = _rule_spec(a, block)
        sc.check_names(model, [px, py] + free, _auxiliary(model, [px, py] + free, a.rule_spec))
        nx, ny = pf.parse_grid(a.grid or block.get("grid", 12))
        adapt = a.adapt if a.adapt is not None else int(block.get("adapt", 2))
        max_refine = a.max_refine if a.max_refine is not None else block.get("max_refine")
        stages = _stages(a.stages or block.get("stages") or _yaml_block(a.spec, "fit").get("stages") or "spheno")
        per = a.evals_per_node or int(block.get("evals_per_node", 40))
        best_evals = a.best_evals if a.best_evals is not None else int(block.get("best_evals", 20))
        label = a.label or time.strftime("profile-%Y%m%d-%H%M%S")
        outdir = ws.results(name, "profile") / label
        if not a.resume and ((outdir / "profile.json").exists() or (outdir / "points.jsonl").exists()):
            raise FileExistsError(t("{0} already exists: use another --label or --resume", outdir))
        a.seed = 1
        print(t("hepmate profile · {0}", name), file=out)
        _print_rules(a.rule_spec, out)
        pname = pm.check_point(model, a.point)
        _parameter_overrides(model, out, pname)
        like, ev, notes = _setup_likelihood(a, model, ws, stages, [px, py] + free, pname, outdir, out, "profile")
    except FileExistsError as e:
        return _fail(str(e), 3)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        return _fail(str(e), 2)
    cfg = {"model": name, "spec": str(a.spec), "label": label, "stages": stages, "set": list(a.set),
           "derived": like.derived, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), **notes}
    if pname != pm.BASE:
        cfg["point"] = pname
    print(t("  Profile {0}: plane {1} x {2}, {3} x {4} nodes, {5} refinement passes; likelihood {6}; minimized over: {7}",
            label, px.name, py.name, nx, ny, adapt, like.mode, ", ".join(p.name for p in free) or "-"), file=out)
    if free:
        print(t("  Up to {0} evaluations of the chain on the grid ({1} per node): try a coarse grid first", nx * ny * per, per), file=out)

    def line(i, n, g):
        c2 = "-" if g["chi2"] is None else f"{g['chi2']:.4g}"
        shift = g.get("mass_shift_note")
        print(f"  [{i:>4}] {g['status']:<14} {px.name}={g['x']:.4g}  {py.name}={g['y']:.4g}  chi2={c2}  "
              f"({g['evals']}, {g.get('seconds', 0):.1f} s{', ' + t('refined') if g.get('level') else ''})"
              + (f"  ⚠ {shift}" if shift else ""), file=sys.stderr, flush=True)
    final = None
    if "smelli" in stages and set(notes.get("smelli_sectors") or []) != set(notes.get("smelli_candidates") or []):
        final = lambda values: ev.full(values, notes["smelli_candidates"])
    try:
        res = pf.run_profile(outdir, cfg, px, py, nx, ny, free, like, ev, evals_per_cell=per, adapt=adapt,
                             best_evals=best_evals, resume=a.resume, max_time=a.max_time, log=line, final=final,
                             max_refined=max_refine)
    except (FileExistsError, pf.OtherConfiguration) as e:
        return _fail(str(e), 3)
    except (ValueError, RuntimeError) as e:
        return _fail(str(e), 2)
    finally:
        _close(ev, kill=sys.exc_info()[0] is not None)
    res.update({"label": label, "model": name, "stages": stages, "jobs": getattr(ev, "jobs", 1)})
    print(t("  Done: {0} nodes ({1} from the refinement), {2} with chi2, {3} without (EFT not valid), {4} failed; {5} evaluations",
            res["nodes"], res["nodes_refined"], res["nodes_ok"],
            res["nodes_no_chi2"] - res.get("nodes_hb_excluded", 0) - res.get("nodes_zp_excluded", 0),
            res["nodes_failed"], res["evaluations"])
          + (t(" (stopped: {0})", res["stopped"]) if res["stopped"] else ""), file=out)
    if res.get("nodes_hb_excluded"):
        print(t("  {0} nodes excluded by HiggsBounds (no chi2)", res["nodes_hb_excluded"]), file=out)
    if res.get("nodes_zp_excluded"):
        print(t("  {0} nodes excluded by the Z' searches (no chi2)", res["nodes_zp_excluded"]), file=out)
    if res.get("nodes_zp_no_verdict"):
        print(t("  {0} nodes without a verdict of the Z' searches: a zone of their own in the plot, not allowed; "
                "zp_edge does not cross them (zp_no_verdict in best.json)", res["nodes_zp_no_verdict"]), file=out)
    if "higgstools" in stages:
        mh = [g["mh_outside"] for g in pf.load_grid(outdir)[1].values() if g.get("mh_outside") is not None]
        res["mh_outside"] = len(mh)
        if mh:
            print(t("  ⚠ At {0} points m_h is outside the window of HiggsSignals (from {1:.1f} to {2:.1f} GeV)",
                    len(mh), min(mh), max(mh)), file=out)
    if "zprime" in stages:
        grid = pf.load_grid(outdir)[1].values()
        nov = {}
        for g in grid:
            if g.get("zp_reason"):
                nov[g["zp_reason"]] = nov.get(g["zp_reason"], 0) + 1
        noprod = sum(1 for g in grid if g.get("zp_no_production"))
        res["zp_no_verdict"], res["zp_no_production"] = nov, noprod
        if nov:
            print(t("  ⚠ No verdict of Z'-explorer at {0} points: {1}", sum(nov.values()),
                    ", ".join(f"{k} {v}" for k, v in sorted(nov.items()))), file=out)
        if noprod:
            print(t("  ⚠ At {0} points the Z' has no width into light quarks: Z'-explorer predicts no production there",
                    noprod), file=out)
    _report_ckm(list(pf.load_grid(outdir)[1].values()), res, out, what="nodes")
    _report_decays(list(pf.load_grid(outdir)[1].values()), notes.get("decays"), res, out, what="nodes")
    _report_limitations(list(pf.load_grid(outdir)[1].values()), res, out, what="nodes")
    _report_time(res, res.get("seconds"), res["evaluations"], out, wall=True)
    if res.get("nodes_mass_shift"):
        print(t("  ⚠ {0} nodes where a heavy mass of SPheno differs by more than {1:.0%} from the Lagrangian mass used by the EFT chain: there the two chains do not describe the same states (column mass_shift)",
                res["nodes_mass_shift"], notes.get("mass_tolerance", 0.1)), file=out)
    if res.get("best") is None:
        print(t("  No node has a chi2: see {0}", _rel(outdir, ws)), file=out)
    else:
        if res.get("reference") == "sm":
            print(t("  Regions measured from the SM (chi2 = 0, the decoupling limit), which is better than every node"), file=out)
        print(t("  Nodes inside the regions: {0}", ", ".join(f"{k}: {v}" for k, v in res["nodes_inside"].items())), file=out)
        for w in res["warnings"]:
            print(t("  Warning: {0}", w), file=out)
        if res.get("zp_edge"):
            e = res["zp_edge"]
            print(t("  Edge of the zone of the Z' searches (S_max = 1, log10 S interpolated between neighboring nodes of a "
                    "column or a row): {0} points in best.json (zp_edge)", len(e)), file=out)
            show = [r for r in e if r["along"] == "y"] or e
            step = max(1, len(show) // 8)
            for r in show[::step][:10]:
                print(f"    {px.name} = {r['x']:.6g}   {py.name} = {r['y']:.6g}", file=out)
        if not a.no_plot:
            try:
                res["plots"] = [str(x) for x in _plane_plots(a.spec, outdir, like, res, name, label)]
                print(t("  Plot: {0}", ", ".join(_rel(x, ws) for x in res["plots"])), file=out)
            except ImportError:
                print(t("  No plot: matplotlib is not installed (pip install matplotlib)"), file=out)
            except ValueError as e:                      # e.g. a label of the YAML that mathtext cannot read
                print(t("  No plot: {0}", str(e).strip().splitlines()[0] if str(e).strip() else e), file=out)
                print(t("  Draw it again with: hepmate plot {0} {1}", a.spec, label), file=out)
        _print_best(res, like, 2 + len(free), out, ws, outdir)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    return 0 if res.get("best") else 1


def _plane_plots(spec, folder, like, res, name, label, outs=None, usetex=False, labels=None, show_edges=True,
                 show_nodes=False, style="diagnostic", width=None, legend=None, fill=None, layers=None, title=None,
                 report=None, smooth=None, export=None):
    """Draw the regions of a profile (PNG and PDF by default); ``export`` ({'export', 'provenance'}) also writes
    the layers and the script of the first file (``plot.write_export``)."""
    from . import plot as pl
    from . import profile as pf
    cfg, nodes = pf.load_grid(folder)
    pts = pf.points(cfg, nodes, len(like.data) if like.uses_data else 0)
    labels = labels if labels is not None else dict(_yaml_block(spec, "labels") or {})
    labels = _auto_labels(spec, dict(labels), [pts["xname"], pts["yname"]])
    b = res["best"]
    # an allowed region only (smelli prefers no point over the SM): the 'best fit' is just the decoupling corner
    best = None if {"allowed_region_only", "vetoes_only"} & set(res.get("warnings") or []) else \
        (b["params"][pts["xname"]], b["params"][pts["yname"]], b["chi2"])
    if title is None and style != "paper":
        title = f"{name} · {label} · " + t("likelihood {0}", like.mode) + \
            (t(" · profiled over {0}", ", ".join(res["free"])) if res.get("free") else "") + \
            (t(" · Δχ² from the SM") if res.get("reference") == "sm" else "")
    lay = (layers or (lambda pts_: {}))(pts)
    outs = outs or [Path(folder) / "plots" / f"plane.{ext}" for ext in ("png", "pdf")]
    report = {} if report is None else report
    for k, o in enumerate(outs):
        _, drawn = pl.make_plane_plot(pts, o, like.data if like.uses_data else (), best=best,
                                      chi2_ref=res["reference_chi2"], labels=labels, title=title, usetex=usetex,
                                      show_edges=show_edges, show_nodes=show_nodes, min_mass=cfg.get("eft_min_mass"),
                                      style=style, width=width, legend=legend, fill=fill, label=label,
                                      report=report, smooth=smooth, **lay, **(export if export and k == 0 else {}))
    res["edges"] = drawn
    return outs


def _plot_parser():
    from . import likelihood as lk
    from . import plot as pl
    ap = argparse.ArgumentParser(prog="hepmate plot",
                                 description=t("Plot of a scan, a fit or a profile (PNG; PDF or SVG with --out): x-y scatter with color, a histogram, the regions of a plane (--contours) or a corner plot (--corner); --figures draws the figures of the plots: block of the YAML"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("label", nargs="?", help=t("label of the scan, the fit or the profile (folder in results/<Model>/scan, fit or profile); with --corner, several separated by commas"))
    ap.add_argument("--x", help=t("column for the x axis (a scanned entry or an observable, e.g. MINPAR.5, m(etR))"))
    ap.add_argument("--y", help=t("column for the y axis, e.g. BR(mu->egamma), omega_h2"))
    ap.add_argument("--color", help=t("column for the color of the points, e.g. omega_h2 or chi2"))
    ap.add_argument("--hist", metavar="COLUMN", help=t("histogram of a column instead of an x-y plot"))
    ap.add_argument("--bins", type=int, default=None, help=t("number of bins: histogram (def. 30), --contours on a scan or fit (def. 20), --corner (def. 15)"))
    ap.add_argument("--logx", action="store_true", help=t("logarithmic x axis"))
    ap.add_argument("--logy", action="store_true", help=t("logarithmic y axis"))
    ap.add_argument("--logc", action="store_true", help=t("logarithmic color scale"))
    ap.add_argument("--where", action="append", metavar="COLUMN<value", default=[],
                    help=t("keep only the points that satisfy the condition (repeatable; <, <=, >, >=, ==, !=)"))
    ap.add_argument("--allowed", action="store_true",
                    help=t("keep only the points that satisfy the limits and Gaussian data of the likelihood: block"))
    ap.add_argument("--nsigma", type=float, default=2.0, help=t("tolerance of the Gaussian data for --allowed (def.: 2 sigma)"))
    ap.add_argument("--limits", action="store_true", help=t("draw the data of the likelihood: block on the axes named like the observables"))
    ap.add_argument("--contours", action="store_true",
                    help=t("regions at 1, 2 and 3 sigma on the plane --x, --y: the nodes of a profile (default for a profile), or the lowest chi2 per bin of a scan or fit (noisier)"))
    ap.add_argument("--corner", action="store_true",
                    help=t("corner plot of the profile likelihood: lowest chi2 per bin of the points of one or more scans, fits or profiles (LABEL may be s1,f1)"))
    ap.add_argument("--params", help=t("with --corner: the parameters, separated by commas (def.: those of the runs)"))
    ap.add_argument("--no-edges", action="store_true", help=t("with --contours: do not draw the edge of each datum"))
    ap.add_argument("--nodes", action="store_true", help=t("with --contours: mark the evaluated nodes"))
    ap.add_argument("--fill", dest="fill", action="store_true", default=None,
                    help=t("with --contours: fill the 1, 2, 3 sigma regions (default of --style diagnostic)"))
    ap.add_argument("--no-fill", dest="fill", action="store_false",
                    help=t("with --contours: draw the 1, 2, 3 sigma contours as lines, not filled (default of --style paper)"))
    ap.add_argument("--smooth", dest="smooth", action="store_true", default=None,
                    help=t("with --contours: draw the contours from a fine interpolated grid, without the corners of the cells (default of --style paper)"))
    ap.add_argument("--no-smooth", dest="smooth", action="store_false",
                    help=t("with --contours: draw the contours on the triangles of the nodes (default of --style diagnostic)"))
    ap.add_argument("--iso", action="append", default=[], metavar="COLUMN[=v1,v2]",
                    help=t("with --contours: labeled iso-lines of a column of the nodes, e.g. 'flavio:BR(mu->egamma)=1e-14,1e-13' or 'm(etR)' (automatic levels); repeatable"))
    ap.add_argument("--mark", action="append", default=[], metavar="POINT[;x=..;y=..;label=..]",
                    help=t("with --contours: mark a named point of the YAML on the plane, or any point with x= and y=; repeatable"))
    ap.add_argument("--overlay", action="append", default=[], metavar="PROFILE[;label=..]",
                    help=t("with --contours on a profile: draw the contours of another profile of the same plane as lines; repeatable"))
    ap.add_argument("--curve", action="append", default=[], metavar="FILE[;label=..;shade=above|below;x_factor=..;y_factor=..]",
                    help=t("draw a curve of your own (two columns, e.g. a limit from a paper) on the axes; repeatable"))
    ap.add_argument("--likelihood", choices=lk.MODES, help=t("likelihood of the regions (def.: the one of the run)"))
    ap.add_argument("--style", choices=pl.STYLES, default="diagnostic",
                    help=t("diagnostic (def.: title with the run, legend on the right) or paper (journal column width, Computer Modern, no title, English text)"))
    ap.add_argument("--width", help=t("with --style paper: single (3.4 in, def.), double (7.0 in, def. for --corner) or inches"))
    ap.add_argument("--legend", choices=pl.LEGENDS, help=t("where the legend goes (def.: right in diagnostic, below or inside in paper)"))
    ap.add_argument("--title", help=t("title of the plot (def.: the run in diagnostic, none in paper)"))
    ap.add_argument("--xlabel", help=t("axis label as LaTeX (mathtext), e.g. M_N; def.: labels: of the YAML, then automatic"))
    ap.add_argument("--ylabel", help=t("label of the y axis (as --xlabel)"))
    ap.add_argument("--clabel", help=t("label of the color bar (as --xlabel)"))
    ap.add_argument("--usetex", action="store_true", help=t("draw the text with your LaTeX installation (slower; def.: matplotlib's own mathtext)"))
    ap.add_argument("--out", help=t("output file, PNG, PDF or SVG (def.: plots/ folder of the scan, fit or profile)"))
    ap.add_argument("--export", metavar="STEM",
                    help=t("with --contours: also write STEM.npz and STEM.json (the layers as drawn) and STEM.py, a script that draws them with matplotlib alone, to edit how the figure looks (e.g. exchange/fig1)"))
    ap.add_argument("--figures", nargs="*", metavar="NAME",
                    help=t("draw the figures of the plots: block of the YAML (all, or those named) in results/<Model>/figures/"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    return ap


def plot_main(argv):
    from .sarah_gen import model_name
    a = _plot_parser().parse_args(argv)
    model = load_model(a.spec)
    name = model_name(model)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("A plot needs a work folder (workspace.yaml)"), 2)
    stdout = sys.stderr if a.json else sys.stdout
    if a.figures is not None:
        from . import figures as fg
        if a.label:
            return _fail(t("--figures takes the names of figures, not a label: hepmate plot MODEL.yaml --figures [NAME ...]"), 2)
        try:
            res = fg.run(a.spec, model, name, ws, a.figures, out=stdout)
        except (ValueError, FileNotFoundError, PermissionError) as e:
            return _fail(str(e), 2)
        except ImportError:
            return _fail(t("hepmate plot needs matplotlib (pip install matplotlib)"), 2)
        if a.json:
            print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
        return 0 if not res["failed"] else 1
    if not a.label:
        return _fail(t("Give the label of a scan, a fit or a profile (or --figures)"), 2)
    try:
        res = plot_run(a, model, name, ws, stdout)
    except (ValueError, FileNotFoundError, PermissionError) as e:
        return _fail(str(e), 2)
    except ImportError:
        return _fail(t("hepmate plot needs matplotlib (pip install matplotlib)"), 2)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    return 0


def plot_run(a, model, name, ws, stdout, outs=None):
    """One plot from parsed options; returns what was drawn (raises ValueError, FileNotFoundError...).
    ``outs`` replaces --out with several files (the formats of a figure of the plots: block)."""
    from . import likelihood as lk
    from . import plot as pl
    pl.check_style(a.style)
    if a.width is not None:
        pl.width_inches(a.width)
    results = ws.results(name, "scan").parent
    outs = list(outs) if outs else ([Path(a.out)] if a.out else None)
    if a.corner:
        return _corner_plot(a, model, name, ws, results, stdout, outs)
    if "," in a.label:
        raise ValueError(t("Several labels ({0}) only go with --corner", a.label))
    kind, folder = pl.find_folder(results, a.label)
    from .decays import canonical
    for k in ("x", "y", "color", "hist"):                # BR(25 -> 22, 22) is the column BR(25->22,22)
        if getattr(a, k, None):
            setattr(a, k, canonical(getattr(a, k)))
    labels = dict(_yaml_block(a.spec, "labels") or {})
    for col, txt in ((a.x or a.hist, a.xlabel), (a.y, a.ylabel), (a.color, a.clabel)):
        if col and txt:
            labels[col] = txt
    labels = _auto_labels(a.spec, labels, [a.x, a.y, a.color, a.hist])
    curves = [pl.read_curve(c, Path(a.spec).resolve().parent) for c in a.curve]
    if a.contours or (kind == "profile" and not (a.x or a.y or a.hist)):
        return _contours(a, model, ws, name, kind, folder, labels, curves, outs, stdout)
    if a.iso or a.mark or a.overlay or a.fill is not None or a.smooth is not None or a.export:
        raise ValueError(t("--iso, --mark, --overlay, --fill, --smooth and --export go with the regions of a plane (--contours)"))
    if not a.hist and not (a.x and a.y):
        raise ValueError(t("Give --x and --y, or --hist"))
    rows = pl.load(folder, kind)
    data = []
    if a.allowed or a.limits:
        data = lk.load(a.spec, "user").data
    sel = pl.select(rows, pl.parse_where(a.where))
    if a.allowed:
        sel = [r for r in sel if pl.is_allowed(r, data, a.nsigma)]
    outs = outs or [folder / "plots" / pl.default_name(a.x, a.y, a.hist)]
    for o in outs:
        ws.require_inside(o, "--out")
    title = a.title if a.title is not None else (None if a.style == "paper" else f"{name} · {a.label} ({len(sel)}/{len(rows)})")
    for o in outs:
        pl.make_plot(sel, o, a.x, a.y, a.color, a.logx, a.logy, a.logc, a.hist, a.bins or 30,
                     data if a.limits else (), title=title, labels=labels, usetex=a.usetex, style=a.style,
                     width=a.width, legend=a.legend, curves=curves)
    res = {"png": str(outs[0]), "files": [str(o) for o in outs], "kind": kind, "label": a.label,
           "points_plotted": len(sel), "points_total": len(rows), "style": a.style,
           "sources": [_source(kind, folder, a.label)]}
    if curves:
        res["curves"] = [c["path"] for c in curves]
    print(t("  Plot: {0} ({1} of {2} points)", ", ".join(_rel(o, ws) for o in outs), len(sel), len(rows)), file=stdout)
    return res


def _export_parameters(model, cfg, on_axes):
    """The parameters of the plane for --export: the point of the run, what changes across the plane (the two axes,
    the parameters a scan or a fit varied, those a profile minimized over), and the values of the point for the
    rest, so that a box of fixed parameters is copied from the export and not guessed from the YAML."""
    from . import params as pm
    point = cfg.get("point") or pm.BASE
    try:
        vals = pm.read(model, point=None if point == pm.BASE else point)
    except (ValueError, KeyError):
        return {"point": point}
    varied = [p["name"] if isinstance(p, dict) else str(p) for p in (cfg.get("params") or []) + (cfg.get("free") or [])]
    import numpy as np
    return {"point": point, "on_axes": list(on_axes), "varied": [v for v in varied if v not in on_axes],
            "fixed": {k: _js(np.asarray(v).tolist() if hasattr(v, "shape") else v) for k, v in vals.items()},
            "spheno_set": list(cfg.get("set") or []),
            "note": "the entries in on_axes and varied change across the plane (varied: the lowest chi2 over them); "
                    "every other entry of fixed has that value; spheno_set are SPheno inputs set by the run"}


def _export_target(a, ws, sources, parameters=None):
    """{'export': STEM, 'provenance': ...} for --export (inside the work folder), or None."""
    if not getattr(a, "export", None):
        return None
    stem = Path(a.export)
    if stem.suffix in (".py", ".json", ".npz", ".pdf", ".png"):
        stem = stem.with_suffix("")
    if not stem.is_absolute():
        stem = Path.cwd() / stem
    for ext in (".npz", ".json", ".py"):
        ws.require_inside(stem.with_suffix(ext), "--export")
    return {"export": stem, "provenance": {"command": "hepmate plot " + " ".join(sys.argv[2:] if len(sys.argv) > 2
                                                                                  else []),
                                           "sources": sources, "parameters": parameters or {}}}


def _source(kind, folder, label):
    """What a figure is drawn from: the run and the table it read (for figures.json)."""
    from . import plot as pl
    table = Path(folder) / ("history.jsonl" if kind == "fit" else "points.jsonl")
    out = {"label": label, "kind": kind, "folder": str(folder), "table": str(table)}
    if kind == "profile" and (Path(folder) / "grid.jsonl").is_file():
        out["table"] = str(Path(folder) / "grid.jsonl")
    out.update(pl.file_digest(out["table"]))
    return out


def _run_likelihood(spec, folder, kind, mode):
    """The likelihood a run was made with (its mode from its configuration), or the one asked for."""
    from . import likelihood as lk
    meta = {"scan": "scan.json", "fit": "fit.json", "profile": "profile.json"}[kind]
    cfg = json.loads((Path(folder) / meta).read_text(encoding="utf-8")) if (Path(folder) / meta).is_file() else {}
    m = mode or cfg.get("likelihood") or None
    vetoes = bool({"higgstools", "zprime"} & set(cfg.get("stages") or []))
    like = lk.load(spec, m, allow_empty=vetoes)                     # a run of vetoes only had no data
    like.higgstools = "higgstools" in (cfg.get("stages") or [])     # the run had HiggsTools at every point
    like.zprime = "zprime" in (cfg.get("stages") or [])             # and Z'-explorer
    return like, cfg


def _named_point(model, name, xname, yname):
    """(x, y) of a named point of the YAML on a plane."""
    from . import params as pm
    vals = pm.read(model, point=name)
    x, y = pm.get_value(model, vals, xname), pm.get_value(model, vals, yname)
    if x is None or y is None:
        raise ValueError(t("The point {0} does not set {1}", name, xname if x is None else yname))
    return x, y


def _layers_for(a, model, ws, name, results, xname, yname, labels):
    """The layers of a plane from the options: iso-lines, marks, overlays (a function of the points of the plane)."""
    from . import plot as pl
    from . import profile as pf
    isos = [pl.parse_iso(x) for x in a.iso]
    marks = []
    for m in a.mark:
        d = pl.parse_spec(m, "name")
        bad = [k for k in d if k not in ("name", "x", "y", "label")]
        if bad:
            raise ValueError(t("Unknown key {0} of a mark; use name, x, y, label", ", ".join(bad)))
        if "x" in d or "y" in d:
            try:
                x, y = float(d["x"]), float(d["y"])
            except (KeyError, ValueError):
                raise ValueError(t("A mark with x= needs y= too (numbers): {0}", m)) from None
        else:
            x, y = _named_point(model, d["name"], xname, yname)
        marks.append({"name": d["name"], "x": x, "y": y, "label": d.get("label")})
    overlays = []
    for o in a.overlay:
        d = pl.parse_spec(o, "run")
        bad = [k for k in d if k not in ("run", "label")]
        if bad:
            raise ValueError(t("Unknown key {0} of an overlay; use the label of a profile and label=", ", ".join(bad)))
        kind, folder = pl.find_folder(results, d["run"])
        if kind != "profile":
            raise ValueError(t("--overlay needs a profile; {0} is a {1}", d["run"], kind))
        like, cfg = _run_likelihood(a.spec, folder, kind, a.likelihood)
        cfg_, nodes = pf.load_grid(folder)
        opts = pf.points(cfg_, nodes, 0)
        if (opts["xname"], opts["yname"]) != (xname, yname):
            raise ValueError(t("The profile {0} is on the plane ({1}, {2}), not ({3}, {4})", d["run"], opts["xname"],
                               opts["yname"], xname, yname))
        bj = Path(folder) / "best.json"
        ref = json.loads(bj.read_text(encoding="utf-8")).get("reference_chi2") if bj.is_file() else None
        if ref is None:
            ref = pf.reference(opts["chi2"], like)
        overlays.append({"label": d.get("label") or d["run"], "pts": opts, "chi2_ref": ref,
                         "source": _source(kind, folder, d["run"])})

    def make(pts):
        iso = []
        for it in isos:
            vals = (pts.get("obs") or {}).get(it["column"])
            if vals is None:
                have = sorted((pts.get("obs") or {}).keys())
                raise ValueError(t("Column {0} not found; available: {1}", it["column"], ", ".join(have)))
            iso.append(dict(it, values=vals))
        return {"iso": iso, "marks": marks, "overlays": [{k: v for k, v in o.items() if k != "source"} for o in overlays]}
    return make, overlays


def _contours(a, model, ws, name, kind, folder, labels, curves, outs, stdout):
    """hepmate plot --contours: regions of a profile, or binned lowest chi2 of a scan or fit."""
    from . import plot as pl
    from . import profile as pf
    like, cfg = _run_likelihood(a.spec, folder, kind, a.likelihood)
    results = ws.results(name, "scan").parent
    report = {}
    if kind == "profile" and not (a.x or a.y):
        best = json.loads((folder / "best.json").read_text(encoding="utf-8"))
        if not best.get("best"):
            raise ValueError(t("No points to plot after the selection"))
        outs = outs or [folder / "plots" / ("plane.png" if a.style != "paper" else "plane_paper.pdf")]
        for o in outs:
            ws.require_inside(o, "--out")
        cfg_p = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
        layers, overlays = _layers_for(a, model, ws, name, results, cfg_p["x"]["name"], cfg_p["y"]["name"], labels)
        export = _export_target(a, ws, [_source(kind, folder, a.label)] + [o["source"] for o in overlays],
                                _export_parameters(model, cfg_p, [cfg_p["x"]["name"], cfg_p["y"]["name"]])
                                if a.export else None)
        _plane_plots(a.spec, folder, like, best, name, a.label, outs, a.usetex, labels, not a.no_edges, a.nodes,
                     style=a.style, width=a.width, legend=a.legend, fill=a.fill, smooth=a.smooth,
                     layers=lambda pts: {**layers(pts), "curves": curves}, title=a.title, report=report,
                     export=export)
        res = {"png": str(outs[0]), "files": [str(o) for o in outs], "kind": kind, "label": a.label, "mode": "nodes",
               "edges": best["edges"], "warnings": best.get("warnings", []), "style": a.style,
               "sources": [_source(kind, folder, a.label)] + [o["source"] for o in overlays]}
    else:
        if a.overlay:
            raise ValueError(t("--overlay needs a profile; {0} is a {1}", a.label, kind))
        if not (a.x and a.y):
            raise ValueError(t("--contours on a scan or fit needs --x and --y"))
        rows = pl.select(pl.load(folder, kind), pl.parse_where(a.where))
        pl.check_columns(rows, [a.x, a.y])
        bins = a.bins or 20
        pts = pf.binned(rows, like, a.x, a.y, bins, a.logx, a.logy)
        if pts["best"] is None:
            raise ValueError(t("No point with chi2 in this selection"))
        outs = outs or [folder / "plots" / ("contours_" + pl.default_name(a.x, a.y, None))]
        for o in outs:
            ws.require_inside(o, "--out")
        b = pts["best"]
        ref = pf.reference([c for c in pts["chi2"] if c == c], like)
        layers, _ = _layers_for(a, model, ws, name, results, a.x, a.y, labels)
        title = a.title if a.title is not None else (None if a.style == "paper" else f"{name} · {a.label}" + t(" · lowest chi2 per bin ({0} of {1} bins filled)", pts["filled_bins"], pts["bins"]))
        export = _export_target(a, ws, [_source(kind, folder, a.label)],
                                _export_parameters(model, cfg, [a.x, a.y]) if a.export else None)
        for k_out, o in enumerate(outs):
            _, drawn = pl.make_plane_plot(pts, o, like.data if like.uses_data else (), best=(b["x"], b["y"], b["chi2"]),
                                          chi2_ref=ref, labels=labels, title=title, usetex=a.usetex,
                                          show_edges=not a.no_edges, show_nodes=a.nodes,
                                          min_mass=cfg.get("eft_min_mass"), style=a.style, width=a.width,
                                          legend=a.legend, fill=a.fill, smooth=a.smooth, label=a.label, curves=curves,
                                          report=report, **layers(pts),
                                          **(export if export and k_out == 0 else {}))
        res = {"png": str(outs[0]), "files": [str(o) for o in outs], "kind": kind, "label": a.label,
               "mode": "binned", "edges": drawn, "filled_bins": pts["filled_bins"], "bins": pts["bins"], "best": b,
               "style": a.style, "sources": [_source(kind, folder, a.label)]}
        print(t("  Binned regions: {0} of {1} bins have points; an empty bin says nothing about the model", pts["filled_bins"], pts["bins"]), file=stdout)
    for k in ("iso", "marks", "overlays", "export"):
        if report.get(k):
            res[k] = report[k]
    if report.get("export"):
        print(t("  Exported (edit the look in the script; the numbers stay those of the run): {0}",
                ", ".join(_rel(Path(f), ws) for f in report["export"])), file=stdout)
    if report.get("export_kept"):
        res["export_kept"] = report["export_kept"]
        print(t("  Kept {0} (it may hold your edits; it draws the new data; delete it for a fresh script)",
                ", ".join(_rel(Path(f), ws) for f in report["export_kept"])), file=stdout)
    for it in report.get("iso") or []:
        if not it.get("drawn"):
            print(t("  Iso-lines of {0}: no level inside the range of its values on this plane", it["column"]), file=stdout)
    for m in report.get("marks") or []:
        if not m["inside"]:
            print(t("  The point {0} is outside the plane: not marked", m["name"]), file=stdout)
    if curves:
        res["curves"] = [c["path"] for c in curves]
    print(t("  Plot: {0}", ", ".join(_rel(o, ws) for o in outs)), file=stdout)
    return res


def _corner_plot(a, model, name, ws, results, stdout, outs):
    """hepmate plot --corner: the profile likelihood of N parameters from one or more runs."""
    from . import plot as pl
    from . import profile as pf
    from . import scan as sc
    labels_runs = [x.strip() for x in a.label.split(",") if x.strip()]
    if a.iso or a.mark or a.overlay or a.curve or a.fill is not None or a.smooth is not None or a.export or \
            a.contours or a.hist:
        raise ValueError(t("--corner does not take --iso, --mark, --overlay, --curve, --fill, --smooth, --export, --contours or --hist"))
    rows, sources, ranges, likes, sectors = [], [], {}, [], set()
    for lab in labels_runs:
        kind, folder = pl.find_folder(results, lab)
        like, cfg = _run_likelihood(a.spec, folder, kind, a.likelihood)
        likes.append(like)
        sectors.add(tuple(cfg.get("smelli_sectors") or ()))
        for r in sc.read_rows(Path(folder) / ("history.jsonl" if kind == "fit" else "points.jsonl")):
            rows.append(sc.flat(r))
        for p in _run_params(cfg):
            q = ranges.setdefault(p["name"], dict(p))
            q["lo"], q["hi"] = min(q["lo"], p["lo"]), max(q["hi"], p["hi"])
        sources.append(_source(kind, folder, lab))
    modes = {lk_.mode for lk_ in likes}
    if len(modes) > 1:
        raise ValueError(t("The runs {0} use different likelihoods ({1}): choose one with --likelihood", a.label, ", ".join(sorted(modes))))
    if len(sectors) > 1:
        print(t("  ⚠ The runs kept different smelli sectors ({0}): their chi2 are not exactly comparable", " / ".join(",".join(s) or "-" for s in sorted(sectors))), file=stdout)
    names = [x.strip() for x in a.params.split(",")] if a.params else list(ranges)
    if len(names) < 2:
        raise ValueError(t("A corner plot needs at least two parameters"))
    params = []
    for n in names:
        if n not in ranges:
            vals = [float(r[n]) for r in rows if isinstance(r.get(n), (int, float))]
            if not vals:
                raise ValueError(t("Parameter {0} is not in the runs {1}", n, a.label))
            lo, hi = min(vals), max(vals)
            ranges[n] = {"name": n, "lo": lo, "hi": hi, "log": lo > 0 and hi / lo > 100}
        params.append(ranges[n])
    if a.logx or a.logy:
        raise ValueError(t("--corner takes the scale of each parameter from its run (lin or log)"))
    if len(params) > 6:
        print(t("  ⚠ {0} parameters: the panels of the corner plot will be small", len(params)), file=stdout)
    bins = a.bins or 15
    like = likes[0]
    grid = pf.corner_grid(pl.select(rows, pl.parse_where(a.where), ok_only=False), like, params, bins)
    labels = dict(_yaml_block(a.spec, "labels") or {})
    labels = _auto_labels(a.spec, labels, names)
    outs = outs or [Path(sources[0]["folder"]) / "plots" / ("corner.png" if a.style != "paper" else "corner_paper.pdf")]
    for o in outs:
        ws.require_inside(o, "--out")
    title = a.title if a.title is not None else (None if a.style == "paper" else f"{name} · {a.label} · " + t("likelihood {0}", like.mode) + t(" · {0} points", grid["points"]))
    report = {}
    for o in outs:
        pl.make_corner(grid, o, labels=labels, title=title, usetex=a.usetex, style=a.style, width=a.width,
                       legend=a.legend, show_best=not grid["allowed_region_only"], report=report)
    mean_fill = sum(grid["filled"].values()) / max(1, len(grid["filled"]))
    res = {"png": str(outs[0]), "files": [str(o) for o in outs], "kind": "corner", "label": a.label,
           "params": names, "points": grid["points"], "points_chi2": grid["points_chi2"],
           "outside_box": grid["outside"], "bins": bins, "filled_fraction": round(mean_fill, 3),
           "reference_chi2": grid["ref"], "best": grid["best"], "best_chi2": grid["best_chi2"],
           "allowed_region_only": grid["allowed_region_only"], "likelihood": like.mode, "style": a.style,
           "sources": sources}
    print(t("  Corner plot of {0} parameters from {1} points ({2} with chi2); {3:.0%} of the cells of a pair have points on average",
            len(names), grid["points"], grid["points_chi2"], mean_fill), file=stdout)
    print(t("  Each bin shows the lowest chi2 of its points: with a coarse sampling it lies above the true profile and the regions come out smaller; combine a scan (coverage) and a fit (the minimum)"), file=stdout)
    if grid["allowed_region_only"]:
        print(t("  smelli alone prefers no point over the SM: the regions are allowed regions, no best fit is drawn"), file=stdout)
    print(t("  Plot: {0}", ", ".join(_rel(o, ws) for o in outs)), file=stdout)
    return res


def _run_params(cfg):
    """The parameters of a run with their ranges: [{'name', 'lo', 'hi', 'log'}] (scan, fit or profile)."""
    out = []
    items = list(cfg.get("params") or [])
    for k in ("x", "y"):
        if isinstance(cfg.get(k), dict):
            items.append(cfg[k])
    items += list(cfg.get("free") or [])
    for p in items:
        if isinstance(p, dict) and "name" in p and "min" in p and "max" in p and float(p["min"]) < float(p["max"]):
            lo, hi = float(p["min"]), float(p["max"])
            log = p.get("scale") == "log" or (p.get("scale") == "list" and lo > 0 and hi / lo > 100)   # a list scan
            out.append({"name": p["name"], "lo": lo, "hi": hi, "log": log})
    return out


def _human(n):
    for u in ("B", "kB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def _clean_run(a, names, full, backups, ws, prog, explicit=False):
    from . import clean as cl
    tgs = cl.targets(ws, names, full=full, backups=backups, explicit=explicit)
    out = sys.stderr if a.json else sys.stdout
    total = sum(x.size for x in tgs)
    print(t("hepmate {0} · {1}", prog, ", ".join(names) or "-"), file=out)
    if not tgs:
        print(t("  Nothing to delete."), file=out)
    for x in tgs:
        print(f"  {x.what:<12} {x.as_dict(ws.root)['path']:<60} {_human(x.size):>10}", file=out)
    res = {"deleted": [], "to_delete": [x.as_dict(ws.root) for x in tgs], "bytes": total, "executed": False}
    if tgs and not a.yes:
        print(t("  This would free {0}. Nothing was deleted: repeat with --yes to do it.", _human(total)), file=out)
    elif tgs:
        done, refused, errors = cl.delete(ws, tgs)
        res.update({"executed": True, "deleted": [x.as_dict(ws.root) for x in done]})
        print(t("  Deleted {0} items ({1}).", len(done), _human(sum(x.size for x in done))), file=out)
        for x in refused:
            print(t("  Refused (outside the work folder): {0}", x.path), file=out)
        for x, e in errors:
            print(t("  Could not delete {0}: {1}", x.path, e), file=out)
        res["errors"] = [str(e) for _, e in errors]
        if refused or errors:
            if a.json:
                print(json.dumps(res, indent=1, ensure_ascii=False))
            return 1
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


def clean_main(argv):
    from . import clean as cl
    from .sarah_gen import model_name
    ap = argparse.ArgumentParser(prog="hepmate clean",
                                 description=t("Deletes what HEPmate generated for a model (or for all): SARAH output, SPheno and micrOMEGAs builds, logs and results. Without --yes it only lists what would be deleted"))
    ap.add_argument("spec", nargs="?", help=t("YAML file with the model (def.: all the models of the work folder)"))
    ap.add_argument("--full", action="store_true",
                    help=t("also delete the scans, fits, profiles and figures (the light clean keeps them: they are expensive or made by hand)"))
    ap.add_argument("--yes", action="store_true", help=t("really delete (without it, only a list)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("clean needs a work folder (workspace.yaml)"), 2)
    names = [model_name(load_model(a.spec))] if a.spec else cl.known_models(ws)
    return _clean_run(a, names, a.full, False, ws, "clean", explicit=bool(a.spec))


def reset_main(argv):
    from . import clean as cl
    ap = argparse.ArgumentParser(prog="hepmate reset",
                                 description=t("Leaves the work folder as after init: deletes everything generated for every model (also scans, fits and the backups HEPmate made); keeps workspace.yaml, models/, exchange/ and the program copies. Without --yes it only lists"))
    ap.add_argument("--yes", action="store_true", help=t("really delete (without it, only a list)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("reset needs a work folder (workspace.yaml)"), 2)
    return _clean_run(a, cl.known_models(ws), True, True, ws, "reset")


def cite_main(argv):
    from . import cite
    ap = argparse.ArgumentParser(prog="hepmate cite",
                                 description=t("Citations for HEPmate, for the programs used in the analysis of a model "
                                               "and for the model itself (the INSPIRE texkeys of its references: block)"))
    ap.add_argument("spec", nargs="?", help=t("YAML file with the model (def.: the programs of the whole chain)"))
    ap.add_argument("--all", action="store_true", help=t("cite every program of the chain, not only those used"))
    ap.add_argument("--bibtex", action="store_true", help=t("output BibTeX entries"))
    ap.add_argument("--inspire", action="store_true",
                    help=t("look the model's references up on INSPIRE: title, authors, date, citations and BibTeX"))
    ap.add_argument("--reviews", type=int, default=0, metavar="N",
                    help=t("with --inspire, also the N most cited reviews that cite each reference (where earlier "
                           "independent papers are usually found)"))
    ap.add_argument("--key", action="append", default=[], metavar="TEXKEY",
                    help=t("look up an INSPIRE texkey that is not in a YAML, e.g. a candidate (repeatable; "
                           "implies --inspire)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    from .steps import STEPS
    steps = [s.name for s in STEPS]
    note = ""
    model_keys, extra_keys = [], []
    if a.spec:
        try:
            model_keys = cite.model_references(a.spec)
        except cite.ReferencesError as e:
            return _fail(str(e), 2)
    for k in a.key:
        if not cite.TEXKEY.match(k.strip()):
            return _fail(t("references: not INSPIRE texkeys: {0}", k), 2)
        if k.strip() not in model_keys + extra_keys:
            extra_keys.append(k.strip())
    inspire = a.inspire or bool(extra_keys) or a.reviews > 0
    if inspire and not (model_keys or extra_keys):
        return _fail(t("Nothing to look up on INSPIRE: the YAML has no references: block (or use --key)."), 2)
    looked, inspire_error = {}, None
    if inspire:
        try:
            looked = cite.inspire_lookup(model_keys + extra_keys, reviews=a.reviews, bibtex=a.bibtex or a.json)
        except OSError as e:
            inspire_error = t("INSPIRE could not be reached: {0}", e)
    missing = [k for k, v in looked.items() if v is None]
    ws = _workspace(a)
    mname = None
    if a.spec:
        from .sarah_gen import model_name
        mname = model_name(load_model(a.spec))
    if a.spec and not a.all:
        if ws is not None:
            used = cite.used_steps(ws, mname)
            if used:
                steps = used
            else:
                note = t("No results found for this model: citing the whole chain.")
        else:
            note = t("No work folder: citing the whole chain.")
    versions = cite.versions_used(ws, mname, steps)       # the references of some programs depend on the version
    keys = cite.select(steps, versions)
    vnotes = cite.version_notes(versions)
    failed = bool(missing or inspire_error)
    if a.json:
        out = cite.as_json(keys)
        out["steps"] = steps
        if versions:
            out["versions"] = versions
            out["notes"] = vnotes
        out["model_references"] = [dict({"texkey": k, "url": cite.inspire_url(k)}, **(looked.get(k) or {}))
                                   for k in model_keys]
        if extra_keys:
            out["looked_up"] = [dict({"texkey": k, "url": cite.inspire_url(k)}, **(looked.get(k) or {}))
                                for k in extra_keys]
        if missing:
            out["not_on_inspire"] = missing
        if inspire_error:
            out["inspire_error"] = inspire_error
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return 1 if failed else 0
    if note:
        print(note, file=sys.stderr)
    for line in vnotes:
        print("ℹ " + line, file=sys.stderr)
    if a.bibtex:
        print(cite.bibtex(keys), end="")
        if model_keys:
            print("\n% " + t("References of the model (its references: block, chosen by the user):"))
            for k in model_keys:
                bib = (looked.get(k) or {}).get("bibtex")
                print(bib + "\n" if bib else f"% {k}  {cite.inspire_url(k)}")
    else:
        print(t("Please cite:"))
        print(cite.text(keys))
        for title, group in ((t("References of the model (its references: block, chosen by the user):"), model_keys),
                             (t("Looked up on INSPIRE (not in the YAML):"), extra_keys)):
            if not group:
                continue
            print(title)
            for k in group:
                print(f"  {k}  {cite.inspire_url(k)}")
                if looked.get(k):
                    print(cite.describe(looked[k], indent="    "))
        print(t("Check the entries against INSPIRE before submitting, and cite the original papers of every program you used."))
    if missing:
        print("✗ " + t("INSPIRE has no record with these texkeys: {0}", ", ".join(missing)), file=sys.stderr)
    if inspire_error:
        print("✗ " + inspire_error, file=sys.stderr)
    return 1 if failed else 0


def calc_main(argv):
    from . import calc
    ap = argparse.ArgumentParser(
        prog="hepmate calc",
        description=t("Numerical calculations evaluated by the code, to prepare an input or to combine results: "
                      "arithmetic, functions, arrays and linear algebra, integrals (also loop integrals with "
                      "Feynman parameters), roots, the one-loop functions A0, B0, C0, and numbers read from result "
                      "files. Statements are separated by ';' or given as separate arguments; 'name = expression' "
                      "defines a variable. See docs/calc.md."))
    ap.add_argument("expression", nargs="+", help=t("expressions or assignments, e.g. \"v = 246.22; v/sqrt(2)\""))
    ap.add_argument("--timeout", type=float, default=calc.DEFAULT_TIMEOUT,
                    help=t("stop after this many seconds (def. {0})", calc.DEFAULT_TIMEOUT))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    c = calc.Calculator(ws.root if ws else None, timeout=a.timeout if a.timeout > 0 else None)
    try:
        rows = c.run(a.expression)
        err = None
    except calc.CalcError as e:
        rows, err = [], str(e)
    if a.json:
        out = {"returncode": 2 if err else 0}
        if err:
            out["error"] = err
        else:
            out["results"] = []
            for r in rows:
                row = {"input": r["input"], "name": r["name"], "value": calc.as_json(r["value"]),
                       "text": calc.as_text(r["value"])}
                if r.get("notes"):
                    row["notes"] = r["notes"]
                out["results"].append(row)
            out["value"] = out["results"][-1]["value"]
            out["variables"] = {k: calc.as_json(v) for k, v in c.variables.items()}
            out["files_read"] = c.files
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return out["returncode"]
    if err:
        return _fail(t("Error: {0}", err), 2)
    width = min(max(len(r["input"]) for r in rows), 60)
    for r in rows:
        print(f"{r['input']:<{width}}  →  {calc.as_text(r['value'])}")
        for n in r.get("notes", []):
            print(f"  ⚠ {n}", file=sys.stderr)
    if c.files:
        print(t("Numbers read from: {0}", ", ".join(c.files)), file=sys.stderr)
    return 0


# ----------------------------------------------------------------------------- doctor / selftest
_MARK = {"ok": "✓", "fail": "✗", "missing": "✗", "skip": "–", "unconfigured": "–", "warning": "⚠"}


def _installed_programs(ws, checks=()):
    """{program name as in hepmate.limitations: (folder in the work folder or None, version or None)}."""
    out = {}
    folders = {"DsixTools": "dsixtools", "SPheno": "spheno", "SARAH": "sarah", "Matchete": "matchete",
               "micrOMEGAs": "micromegas", "MadGraph": "madgraph", "Z'-explorer": "zprime"}
    versions = {r.get("name"): r.get("version") for r in checks or ()}
    for prog, attr in folders.items():
        d = getattr(ws, attr, None) if ws else None
        v = next((x for n, x in versions.items() if n and n.lower().startswith(prog.lower()) and x), None)
        out[prog] = (str(d) if d else None, v)
    return out


def doctor_main(argv):
    from . import doctor
    ap = argparse.ArgumentParser(prog="hepmate doctor",
                                 description=t("Checks that the programs of the chain are installed and working, and saves their versions in workspace.yaml"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--quick", action="store_true", help=t("do not start Mathematica (faster)"))
    ap.add_argument("--no-save", action="store_true", help=t("do not write the versions to workspace.yaml"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    res = doctor.collect(ws, deep=not a.quick)
    saved = False
    if ws and not a.no_save and not a.quick:
        doctor.save_versions(ws, res)
        saved = True
    rc = doctor.worst(res)
    from . import limitations as _lim
    fixed = _lim.fixed(_installed_programs(ws, res))   # known limitations the installed programs no longer have
    if a.json:
        print(json.dumps({"ok": rc == 0, "workspace": str(ws.root) if ws else None, "checks": res,
                          "limitations_fixed": [{"id": i, "reason": why} for i, why in fixed]},
                         indent=1, ensure_ascii=False))
        return rc
    print(t("hepmate doctor"))
    for r in res:
        print(f"  {_pad(r['name'], 28)}{_MARK[r['status']]}  {r['version']:<22}{r['detail']}")
        if r.get("fix") and r["status"] in ("missing", "warning"):
            print(f"  {'':28}   → {r['fix']}")
    # The limitations that the installed programs no longer have stay out of the text (decision of the user, 13 Dec
    # 2026: a fixed program is nothing to report, and the line would stay until the registry drops the entry); they
    # are in the JSON (limitations_fixed), for whoever maintains the registry.
    if saved:
        print(t("  Versions saved in workspace.yaml"))
    return rc


def selftest_main(argv):
    from . import selftest
    ap = argparse.ArgumentParser(prog="hepmate selftest",
                                 description=t("Repeats the validated Scotogenic case and compares with the reference values. Quick level: no external programs and no files written. --full level: the chain matchete → dsixtools → flavio in the work folder").rstrip(".") + ". " +
                                 t("It does not run SARAH, SPheno, micrOMEGAs, MadGraph, HiggsTools, Z'-explorer or Sym2Int: for them, run hepmate all on a copy of the Scotogenic example (models/scotogenic.yaml) and compare with docs/validation.md."))
    ap.add_argument("--full", action="store_true", help=t("also run the configured programs (takes minutes)"))
    ap.add_argument("--smelli", action="store_true", help=t("with --full, add the smelli step (takes a minute more)"))
    ap.add_argument("--tol", type=float, default=0.03, help=t("relative tolerance against the reference (def. 0.03)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    import time as _time
    t0 = [None]

    def progress(step, folder):
        # stderr: the JSON on stdout stays one object
        if t0[0] is not None:
            print(t("    done in {0} s", round(_time.monotonic() - t0[0])), file=sys.stderr, flush=True)
        print(t("  … {0} (results and logs in {1})", step, _rel(folder, ws)), file=sys.stderr, flush=True)
        t0[0] = _time.monotonic()

    level = "full" if a.full else "quick"
    if a.full and not a.json:
        print(t("hepmate selftest · Scotogenic") + t(" (full)") + t(": Matchete, DsixTools and flavio run now; "
                                                                    "this takes minutes"), file=sys.stderr, flush=True)
    res = selftest.run(ws, level, a.tol, with_smelli=a.smelli, progress=progress)
    if t0[0] is not None:
        print(t("    done in {0} s", round(_time.monotonic() - t0[0])), file=sys.stderr, flush=True)
    rc = selftest.worst(res)
    missing = selftest.not_covered(level, a.smelli)
    if a.json:
        print(json.dumps({"ok": rc == 0, "level": level, "checks": res, "not_covered": missing},
                         indent=1, ensure_ascii=False))
        return rc
    print(t("hepmate selftest · Scotogenic") + (t(" (full)") if a.full else t(" (quick)")))
    for r in res:
        print(f"  {_pad(r['name'], 46)}{_MARK[r['status']]}  {r['detail']}")
    print("  " + (t("All correct.") if rc == 0 else t("There are differences with the reference.")))
    print(t("  Not tested here: {0}. For them: hepmate all models/scotogenic.yaml --keep-going, with a copy of the "
            "Scotogenic example, and compare with the reference values of docs/validation.md.", ", ".join(missing)))
    return rc


# ----------------------------------------------------------------------------- assistant
def _chat_main(argv):
    from .agent.chat import chat_main
    return chat_main(argv)


def _aptitude_main(argv):
    from .agent.aptitude import main as aptitude_main
    return aptitude_main(argv)


def _ui_main(argv):
    from .agent.ui import ui_main
    return ui_main(argv)


# ----------------------------------------------------------------------------- --json for steps
def _json_step(step, fn, argv):
    """Run a step subcommand with ``--json``: human output goes to stderr and stdout gets one JSON object
    with the return code, the results folder and the step's summary.json (null if it has none)."""
    import contextlib
    from .sarah_gen import model_name
    argv = [x for x in argv if x != "--json"]

    def summaries(dest):
        # summary.json files in the step's folder and its point folders (spheno_tev/, matchete_<NAME>/, ...)
        folders = [dest] + (sorted(f for f in dest.parent.glob(step.name + "_*") if f.is_dir())
                            if dest.parent.is_dir() else [])
        return {f: f.stat().st_mtime_ns for d in folders if d.is_dir() for f in d.rglob("summary.json")}

    dest, before = None, {}
    try:
        spec = next(x for x in argv if not x.startswith("-"))
        ws_arg = argv[argv.index("--workspace") + 1] if "--workspace" in argv else None
        ws = _workspace(argparse.Namespace(workspace=ws_arg))
        if ws:
            dest = ws.results(model_name(load_model(spec)), step.name)
            before = summaries(dest)
    except (StopIteration, ValueError, OSError):
        pass
    with contextlib.redirect_stdout(sys.stderr):
        rc = fn(argv)
    out = {"step": step.name, "returncode": rc, "results": None, "summary": None}
    try:
        if dest is not None:
            # only a summary.json written by this run: an older one would be taken for this run's
            now = summaries(dest)
            files = sorted((f for f, m in now.items() if before.get(f) != m), key=lambda f: now[f])
            out["results"] = str(files[-1].parent if files else dest)
            if files:
                out["summary"] = json.loads(files[-1].read_text(encoding="utf-8"))
                if len(files) > 1:
                    out["other_summaries"] = [str(f) for f in files[:-1]]
            else:
                out["note"] = "this run wrote no summary.json"
    except (StopIteration, ValueError, OSError):
        pass
    print(json.dumps(out, indent=1, ensure_ascii=False, default=_default))
    return rc


# ----------------------------------------------------------------------------- status
def _note_report(ws, model, paths):
    """Record the reports when they were written to results/<Model>/report/ (as `all` and the interface do)."""
    from . import runinfo
    try:
        paths = [Path(p).resolve() for p in paths if p]
        if ws and paths:
            from .sarah_gen import model_name
            rdir = ws.results(model_name(model), "report").resolve()
            if all(p.parent == rdir for p in paths):
                runinfo.note(rdir.parent, "report", True)
    finally:
        runinfo.end()


def status_main(argv):
    from . import runinfo
    ap = argparse.ArgumentParser(prog="hepmate status",
                                 description=t("Status of the chain of a model: which stages have results, which "
                                               "are outdated (the YAML or a stage before them changed since they "
                                               "ran) and the command that brings each one up to date"))
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    if ws is None:
        return _fail(t("hepmate status needs a work folder (it reads results/ and tools/)"), 2)
    try:
        st = runinfo.status(ws, a.spec)
    except (OSError, ValueError, KeyError) as e:
        return _fail(str(e), 2)
    from . import limitations as _lim
    try:
        st["limitations"] = _lim.model_entries(load_model(a.spec))   # known limitations of the programs for this model
    except Exception:                                                 # status must not fail because of this list
        st["limitations"] = []
    if a.json:
        for r in st["rows"]:
            r["state_text"] = runinfo.STATE_TEXT[r["state"]]
            r["command"] = runinfo.command_line(r["command"]) or None
        print(json.dumps(st, indent=1, ensure_ascii=False))
    else:
        print(runinfo.render(st))
        lim = _lim.render_for_model(None, st["limitations"], markdown=False)
        if lim:
            print("\n" + lim, end="")
    return 0


# ----------------------------------------------------------------------------- check
def _setup_language(argv):
    """Pick the interface language (--lang > HEPMATE_LANG > workspace.yaml > English) and drop --lang from argv."""
    import os
    from . import i18n
    cli, rest, it = None, [], iter(argv)
    for x in it:
        if x == "--lang":
            cli = next(it, None)
        elif x.startswith("--lang="):
            cli = x.split("=", 1)[1]
        else:
            rest.append(x)
    if cli is not None and i18n.normalize(cli) is None:
        raise SystemExit(f"--lang: unknown language '{cli}' (available: {', '.join(i18n.LANGUAGES)})")
    root = None
    if "--workspace" in rest and rest.index("--workspace") + 1 < len(rest):
        root = rest[rest.index("--workspace") + 1]
    else:
        from .workspace import find_workspace
        found = find_workspace()
        root = found.root if found else None
    code = i18n.resolve(cli, root)
    os.environ["HEPMATE_LANG"] = code            # subprocesses (hepmate all) inherit it
    return rest


# The subcommands by kind, in the order of a session: the help of ``hepmate`` and docs/commands.md list them so
# (docs/generate_reference.py reads this table). Every subcommand is in one group (a test checks it).
COMMAND_GROUPS = (
    ("the model", ("check", "potential", "rge", "compare")),
    ("the programs of the chain", ("sarah", "spheno", "micromegas", "madgraph", "higgstools", "zprime", "matchete",
                                   "dsixtools", "flavio", "smelli", "sym2int")),
    ("the whole chain", ("all", "status", "cite")),
    ("parameter space", ("scan", "fit", "profile", "plot")),
    ("calculations", ("calc",)),
    ("the assistant", ("chat", "ui", "aptitude")),
    ("the work folder and the programs", ("init", "doctor", "selftest", "get", "clean", "reset", "migrate")),
    ("installation", ("install", "update", "uninstall")),
)


def _command_groups_text():
    import textwrap
    lines = [t("Subcommands (hepmate COMMAND --help for each):")]
    for title, names in COMMAND_GROUPS:
        lines += textwrap.wrap("  " + t(title) + ": " + ", ".join(names), 88, subsequent_indent="      ")
    lines.append(t("hepmate --version (or -v): the version and where this HEPmate comes from"))
    return "\n".join(lines)


# Subcommands that the permission rules of Claude Code ask about or deny (`.claude/settings.json`). Those rules
# match the start of the command line, so these subcommands must be its first word: `hepmate --lang en get ...`
# or `hepmate check clean ...` would get past a rule for `hepmate get` or `hepmate clean`.
SUBCOMMAND_FIRST = ("install", "update", "uninstall", "migrate", "get", "clean", "reset")


def _subcommand_not_first(raw, argv):
    """The name of a subcommand of SUBCOMMAND_FIRST that ``raw`` (the command line) does not begin with, or None."""
    if argv and argv[0] in SUBCOMMAND_FIRST and (not raw or raw[0] != argv[0]):
        return argv[0]
    return None


def main(argv=None):
    restore_user_path()                              # started by HEPmate itself: programs must not get its PYTHONPATH
    raw = list(sys.argv[1:] if argv is None else argv)
    argv = _setup_language(raw)
    first = _subcommand_not_first(raw, argv[1:] if argv and argv[0] == "check" else argv)
    if first:
        print(t("Write the subcommand first: 'python -m hepmate {0} ...', with --lang and the other options after "
                "it (the permission rules of agents match the start of the command).", first), file=sys.stderr)
        return 2
    if argv and argv[0] in ("--version", "-V", "-v"):
        from . import __version__
        from .banner import banner, install_source
        print(banner(__version__, install_source()), end="")
        return 0
    if argv and argv[0] == "check":                 # `hepmate check MODEL.yaml` is `hepmate MODEL.yaml`
        argv = argv[1:]
    from .steps import STEPS, BY_ALIAS
    sub = {"init": init_main, "sarah": sarah_main, "spheno": spheno_main, "micromegas": micromegas_main,
           "madgraph": madgraph_main, "matchete": matchete_main, "dsixtools": dsixtools_main,
           "flavio": flavio_main, "smelli": smelli_main, "higgstools": higgstools_main, "zprime": zprime_main, "sym2int": sym2int_main, "compare": compare_main, "potential": potential_main, "rge": rge_main}
    for alias, step in BY_ALIAS.items():          # deprecated names, kept for one version
        sub[alias] = sub[step.name]
    sub["doctor"], sub["selftest"], sub["all"], sub["cite"] = doctor_main, selftest_main, all_main, cite_main
    sub["calc"] = calc_main
    sub["clean"], sub["reset"] = clean_main, reset_main
    sub["scan"] = scan_main
    sub["fit"] = fit_main
    sub["plot"] = plot_main
    sub["profile"] = profile_main
    sub["chat"] = _chat_main
    sub["ui"] = _ui_main
    sub["status"] = status_main
    from . import installer
    sub["install"], sub["update"] = installer.install_main, installer.update_main
    sub["uninstall"], sub["statusline"] = installer.uninstall_main, installer.statusline_main
    from .migrate import migrate_main
    sub["migrate"] = migrate_main
    sub["aptitude"] = _aptitude_main
    from .programs import main as get_main
    sub["get"] = get_main
    if argv and argv[0] in {s.name for s in STEPS} | set(BY_ALIAS):
        from . import runinfo
        from .steps import get
        runinfo.begin(get(argv[0]).name, argv[1:])        # what the step runs on (hepmate status)
        try:
            if "--json" in argv[1:]:
                return _json_step(get(argv[0]), sub[argv[0]], argv[1:])
            return _no_traceback_for_missing_file(sub[argv[0]], argv[1:])
        finally:
            runinfo.end()
    if argv and argv[0] in sub:
        return _no_traceback_for_missing_file(sub[argv[0]], argv[1:])
    ap = argparse.ArgumentParser(prog="hepmate [check]", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=t("Consistency checks of a model: hepmate [check] MODEL.yaml.") + "\n\n"
                                 + _command_groups_text())
    ap.add_argument("spec", help=t("YAML file with the model"))
    ap.add_argument("--lang", help=t("interface language: en, es, de, fr, it, ja, zh (def.: HEPMATE_LANG, 'language:' in workspace.yaml, or en)"))
    ap.add_argument("--max-dim", type=float, default=4, help=t("maximum operator dimension (def. 4)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--out", help=t("write the report to this file"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--set", action="append", default=[], metavar="COUPLING=value",
                    help=t("numerical values for the potential and the running (in addition to 'values:' of the YAML)"))
    ap.add_argument("--threshold", type=float, default=None, help=t("scale of the new fields for the running (GeV)"))
    ap.add_argument("--loops", type=int, default=2, help=t("maximum order of the neutrino-mass search"))
    ap.add_argument("--no-extras", action="store_true", help=t("only the basic checks"))
    ap.add_argument("--only", help=t("only these analyses (comma-separated): symmetries, LB, neutrinos, potential, rho, discrete, rge"))
    ap.add_argument("--skip", help=t("all analyses except these (comma-separated)"))
    ap.add_argument("--tex", help=t("also write a LaTeX report to this file"))
    ap.add_argument("--paper", help=t("write a short LaTeX report for a paper (field table without Q, SU(2)_L components and Yukawa + potential Lagrangian) to this file"))
    ap.add_argument("--pdf", action="store_true", help=t("compile the LaTeX reports with pdflatex"))
    a = ap.parse_args(argv)
    ws = _workspace(a)
    for path, what in ((a.out, t("The report file")), (a.tex, t("The LaTeX report")),
                       (a.paper, t("The LaTeX report for a paper"))):
        if ws and path:
            try:
                ws.require_inside(path, what)
            except PermissionError as e:
                return _fail(str(e), 4)
    model = load_model(a.spec)
    if a.out or a.tex or a.paper:
        from . import runinfo
        runinfo.begin("check", argv)
    res = run_all(model, a.max_dim)
    ex = None
    if not a.no_extras:
        from .extras import run_extras
        split = lambda x: [y.strip() for y in x.split(",") if y.strip()] if x else None
        try:
            ex = run_extras(model, _values(a.set), a.threshold, a.loops, split(a.only), split(a.skip))
        except ValueError as e:
            return _fail(str(e), 2)
        res["extras"] = ex
    from . import limitations as _lim
    res["limitations"] = _lim.model_entries(model)        # known limitations of the programs for this model
    unset = []
    if model.parameters:
        from . import params as _pm
        try:
            unset = _pm.without_value(model, _pm.read(model))
        except ValueError:
            unset = []
    res["parameters_without_value"] = unset
    unset_line = (t("Parameters without a value in parameters: {0}. SPheno takes them as 0 (a Higgs quartic at 0 "
                    "ends in \"negative mass squared\"); give them a value.", ", ".join(unset)) if unset else "")
    if a.json:
        from .report import summary_rows, render_extras_md, OK, BAD, WARN
        # written by the code for agents, so that they quote it instead of re-deriving it from the raw lists
        status = {OK: "ok", BAD: "fail", WARN: "warning"}
        res["summary"] = [{"check": lab, "status": status.get(st, "info"), "result": txt}
                          for lab, st, txt in summary_rows(model, res, ex)]
        if unset:
            res["summary"].append({"check": t("parameters"), "status": "warning", "result": unset_line})
        if ex:
            res["report_details"] = render_extras_md(model, ex)
        text = json.dumps(res, default=_default, indent=1, ensure_ascii=False)
    else:
        from .report import render_extras_md
        text = render_markdown(model, res, ex) + ("\n" + render_extras_md(model, ex) if ex else "") \
            + _lim.render_for_model(model, res["limitations"]) + (f"\n⚠ {unset_line}\n" if unset else "")
    if a.tex:
        from .report_tex import write_tex
        r = write_tex(model, res, ex, a.tex, pdf=a.pdf)
        print(t("LaTeX report: {0}", r['tex']) + (t("  PDF: {0}", r['pdf']) if r["pdf"] else
                                              (t("  (pdflatex failed: see the .log)") if a.pdf else "")),
              file=sys.stderr)
    if a.paper:
        from .report_tex import write_paper_tex
        r = write_paper_tex(model, res, a.paper, pdf=a.pdf)
        print(t("Paper report: {0}", r['tex']) + (t("  PDF: {0}", r['pdf']) if r["pdf"] else
                                                   (t("  (pdflatex failed: see the .log)") if a.pdf else "")),
              file=sys.stderr)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)
    _note_report(ws, model, [a.out, a.tex, a.paper])
    bad = (any(not x["ok"] for x in res["anomalies"])
           or any(not t["ok"] for t in res["declared"]["terms"]))
    return 1 if bad else 0


def console():
    """Entry point of the installed ``hepmate`` command (pyproject.toml) and of ``python -m hepmate``."""
    import os
    for stream in (sys.stdout, sys.stderr):           # a Windows console may not encode ✓, ✗, ⚠ or Greek letters
        try:
            if os.name == "nt" and not stream.isatty():
                # a pipe or a file: the code page of Windows would garble σ, →, ✓ and Chinese text; whoever reads it
                # (the assistant, hepmate all, the tests) decodes UTF-8
                stream.reconfigure(encoding="utf-8", errors="replace")
            elif (stream.encoding or "").lower().replace("-", "") != "utf8":
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    if os.name == "nt":                               # a job stopped from hepmate ui gets Ctrl+Break (agent/jobs.py)
        import signal
        try:
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
        except (AttributeError, ValueError, OSError):
            pass
    sys.exit(main())


if __name__ == "__main__":
    console()
