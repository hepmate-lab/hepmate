"""What each stage of the chain ran on, and the status of the chain of a model (``hepmate status``).

Every time a stage writes its results (SARAH's SPheno, CalcHEP and UFO output, the SPheno build, SPheno at each
point, micrOMEGAs, MadGraph, Matchete at each point, DsixTools, flavio, smelli and the LaTeX reports), a record is
kept in ``results/<Model>/runs.json``: when it ran, whether it worked, the command, the version of HEPmate,
*fingerprints* of the parts of the YAML that the stage uses and which run of the stage before it it read. The record
is written whatever started the command (a terminal, ``hepmate all``, the assistant or the interface), by the
dispatcher of ``hepmate/__main__.py`` (``begin``) and the steps (``note``).

A stage is **outdated** when a part of the YAML that it uses has changed since it ran, or when a stage it depends on
was run again after it (or is outdated itself). The parts are chosen from what the code reads (decision of 26 Nov
2026, "fingerprints per section"): SARAH depends on the definition of the model (fields, Lagrangian, ``sarah:``
options) but not on ``parameters:``, ``points:``, ``matchete:``, ``likelihood:``, ``plots:``, ``scan``/``fit``/
``profile``, ``labels`` or ``sarah.spheno.input`` / ``mass_splittings``; SPheno at a point depends on the values of
that point (as HEPmate reads them, so ``1000`` and ``1e3`` are the same) and on ``sarah.spheno.input``; Matchete on
the definition, the point and the ``matchete:`` block. Comments and the layout of the YAML do not count. Since step
D3 (29 Nov 2026) a record also keeps the versions of the programs the stage used (``versions``, read as ``hepmate
doctor`` reads them), and a stage is outdated when one of them is now another version (``hepmate get`` with a new
version); records written before keep no versions and are not judged by them. Results
from before these records existed are shown as *no record*, and as probably outdated when the YAML is newer.
"""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

import yaml

from .i18n import t

try:
    import fcntl
except ImportError:                 # Windows: no lock (records are still written atomically)
    fcntl = None

LEDGER = "runs.json"

# parts of the YAML that no step of the chain reads (they matter for checks, scans, fits, plots)
NOT_DEFINITION = ("parameters", "points", "values", "matchete", "eft", "likelihood", "fit", "derived", "scan",
                  "profile", "labels", "plots", "references")
NOT_REPORT = ("likelihood", "fit", "derived", "scan", "profile", "labels", "plots", "references")
SPHENO_INPUT = ("input", "matchete_input", "mass_splittings")       # keys of sarah.spheno read only when running

OK, OUTDATED, FAILED, MISSING, UNRECORDED, UNAVAILABLE = ("ok", "outdated", "failed", "missing", "unrecorded",
                                                          "unavailable")
MARK = {OK: "✓", OUTDATED: "⚠", FAILED: "✗", MISSING: "–", UNRECORDED: "?", UNAVAILABLE: "·"}

_RUN = None                     # the command being run (set by begin, read by note)


# ---------------------------------------------------------------------- fingerprints
def _plain(x):
    """JSON-able form of the values HEPmate reads (complex numbers, numpy arrays)."""
    try:
        import numpy as np
        if isinstance(x, np.ndarray):
            return [_plain(v) for v in x.tolist()]
        if isinstance(x, np.generic):
            x = x.item()
    except ImportError:
        pass
    if isinstance(x, complex):
        return [x.real, x.imag]
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    return x


def _h(obj):
    return hashlib.sha256(json.dumps(_plain(obj), sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def sections(text):
    """Fingerprints of the parts of a YAML text that the stages read: ``definition``, ``spheno_input``,
    ``matchete``, ``matchete_options``, ``report``, ``point:<NAME>`` for every point, and ``eft_point`` (the name
    of the point of the EFT chain, not a hash)."""
    raw = yaml.safe_load(text) or {}
    if not isinstance(raw, dict):
        raw = {}
    definition = {k: v for k, v in raw.items() if k not in NOT_DEFINITION}
    sp_input = {}
    if isinstance(raw.get("sarah"), dict):
        sarah = dict(raw["sarah"])
        if isinstance(sarah.get("spheno"), dict):
            sp = dict(sarah["spheno"])
            sp_input = {k: sp.pop(k) for k in SPHENO_INPUT if k in sp}
            sarah["spheno"] = sp
        definition["sarah"] = sarah
    mblock = raw.get("matchete", raw.get("eft")) or {}
    mblock = mblock if isinstance(mblock, dict) else {"value": mblock}
    out = {"definition": _h(definition), "spheno_input": _h(sp_input), "matchete": _h(mblock),
           "matchete_options": _h({k: v for k, v in mblock.items() if k != "point"}),
           "report": _h({k: v for k, v in raw.items() if k not in NOT_REPORT})}
    from . import params
    base = raw.get("parameters") or {}
    points = raw.get("points") or {}
    points = points if isinstance(points, dict) else {}
    try:
        from .spec import load_model_text
        model = load_model_text(text)
    except Exception:
        model = None
    names = [params.BASE] + [str(k) for k in points if str(k) != params.BASE]
    for p in names:
        try:
            out["point:" + p] = _h(params.read(model, point=p)) if model is not None and model.parameters else \
                _h({"raw": [base, points.get(p)]})
        except Exception:                                  # an invalid point: its text still identifies it
            out["point:" + p] = _h({"raw": [base, points.get(p)]})
    try:
        eft = params.eft_point(model) if model is not None else params.BASE
    except Exception:
        eft = params.BASE
    out["eft_point"] = eft
    if eft == "matchete":                                  # old form: matchete.point as a dictionary
        out["point:matchete"] = _h(mblock.get("point"))
    return out


def needs(key, eft):
    """([sections of the YAML], [stages before it]) that a stage depends on."""
    if key.startswith("sarah:"):
        return ["definition"], []
    if key == "spheno:build":
        return [], ["sarah:spheno"]
    if key == "spheno":
        return ["point:base", "spheno_input"], ["spheno:build"]
    if key == "spheno_matchete":
        return ["point:" + eft, "spheno_input", "eft_point"], ["spheno:build"]
    if key.startswith("spheno_"):
        return ["point:" + key[len("spheno_"):], "spheno_input"], ["spheno:build"]
    if key == "micromegas":
        return [], ["sarah:calchep", "spheno"]
    if key == "micromegas_matchete":
        return [], ["sarah:calchep", "spheno_matchete"]
    if key.startswith("micromegas_"):
        return [], ["sarah:calchep", "spheno_" + key[len("micromegas_"):]]
    if key == "madgraph":
        return [], ["sarah:ufo", "spheno"]
    if key == "higgstools":
        return [], ["spheno"]
    if key.startswith("higgstools_"):
        return [], ["spheno_" + key[len("higgstools_"):]]
    if key == "zprime":
        return [], ["spheno"]
    if key.startswith("zprime_"):
        return [], ["spheno_" + key[len("zprime_"):]]
    if key == "matchete":
        return ["definition", "point:" + eft, "matchete", "eft_point"], []
    if key.startswith("matchete_"):
        return ["definition", "point:" + key[len("matchete_"):], "matchete_options"], []
    if key == "dsixtools":
        return [], ["matchete"]
    for s in ("flavio", "smelli"):
        if key == s:
            return [], ["matchete"]
        if key.startswith(s + "_"):
            return [], ["matchete_" + key[len(s) + 1:]]
    if key == "report":
        return ["report"], []
    if key == "sym2int":
        return ["definition"], []
    return [], []


def ident(rec):
    """What a later stage records about this one: the run, or for the SPheno build the SARAH run it compiled (so
    compiling the same code again does not make every SPheno result outdated)."""
    if not rec:
        return None
    return rec.get("source") or rec.get("run_id")


# ---------------------------------------------------------------------- the ledger
def ledger_file(model_dir):
    return Path(model_dir) / LEDGER


def read_ledger(model_dir):
    try:
        d = json.loads(ledger_file(model_dir).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(model_dir, key, rec):
    """Add one record, under a lock (two jobs of the interface may finish at once)."""
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    lock = open(model_dir / (LEDGER + ".lock"), "a+", encoding="utf-8")
    try:
        try:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError:
            pass
        d = read_ledger(model_dir)
        d[key] = rec
        tmp = ledger_file(model_dir).with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ledger_file(model_dir))
    finally:
        lock.close()


# ---------------------------------------------------------------------- recording a command
def _spec_of(argv):
    """The YAML file among the arguments of a step (the first existing .yaml/.yml file)."""
    for x in argv:
        if not x.startswith("-") and x.lower().endswith((".yaml", ".yml")) and Path(x).expanduser().is_file():
            return x
    return None


def _clean_args(argv, spec):
    """The arguments worth replaying: without the model file, --json, --workspace and --lang."""
    out, skip = [], False
    for x in argv:
        if skip:
            skip = False
            continue
        if x == spec or x == "--json":
            continue
        if x in ("--workspace", "--lang"):
            skip = True
            continue
        if x.startswith(("--workspace=", "--lang=")):
            continue
        out.append(x)
    return out


def begin(command, argv):
    """Called by the dispatcher before a step (or the reports) runs: takes a snapshot of the YAML, so a record
    describes the file as it was when the run started even if it is edited meanwhile."""
    global _RUN
    _RUN = None
    spec = _spec_of(argv)
    if spec is None:
        return
    try:
        text = Path(spec).expanduser().read_text(encoding="utf-8")
    except OSError:
        return
    _RUN = {"command": command, "spec": str(Path(spec).expanduser().resolve()), "text": text,
            "args": _clean_args(argv, spec), "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "sections": None}


def end():
    global _RUN
    _RUN = None


def note(model_dir, key, ok, custom=None):
    """Record that stage ``key`` (a results folder name such as ``spheno_tev``, or ``sarah:spheno``,
    ``sarah:ufo``, ``sarah:calchep``, ``spheno:build``, ``report``) of the model in ``model_dir``
    (``results/<Model>``) has run. Does nothing outside a command started through the dispatcher. ``custom``:
    options that make the result differ from the YAML (``--set``, ``--input``, ``--spc``), shown as a note. Never
    raises: a record that cannot be written must not make a run fail."""
    run = _RUN
    if run is None:
        return None
    try:
        from . import __version__
        if run["sections"] is None:
            run["sections"] = sections(run["text"])
        cur = run["sections"]
        secs, ups = needs(key, cur.get("eft_point"))
        model_dir = Path(model_dir)
        led = read_ledger(model_dir)
        root = model_dir.parent.parent
        spec = Path(run["spec"])
        try:
            spec_rel = spec.relative_to(root.resolve()).as_posix()
        except ValueError:
            spec_rel = str(spec)
        rec = {"key": key, "ok": bool(ok), "run_id": uuid.uuid4().hex[:12], "started": run["started"],
               "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), "command": run["command"], "spec": spec_rel,
               "args": run["args"], "hepmate": __version__,
               "fingerprints": {s: cur.get(s) for s in secs}, "upstream": {u: ident(led.get(u)) for u in ups}}
        if key == "spheno:build" and ok:
            rec["source"] = ident(led.get("sarah:spheno"))
        from .pipeline import BY_NAME, stage_salt
        if stage_of(key) in BY_NAME:
            rec["salt"] = stage_salt(stage_of(key))
        try:
            from .workspace import load_workspace
            vers = program_versions(load_workspace(root), key)
            if vers:
                rec["versions"] = vers
        except Exception:
            pass
        if custom:
            rec["custom"] = [str(c) for c in custom]
        _write(model_dir, key, rec)
        return rec
    except Exception:
        return None


# ---------------------------------------------------------------------- the status of a model
FAMILY = ["sarah:spheno", "spheno:build", "spheno", "spheno_matchete", "spheno_", "sarah:calchep", "micromegas",
          "micromegas_", "higgstools", "higgstools_", "zprime", "zprime_", "sarah:ufo", "madgraph", "matchete", "matchete_", "dsixtools", "flavio", "flavio_", "smelli", "smelli_",
          "report", "sym2int"]
TOOL = {"sarah": "sarah", "spheno": "spheno", "micromegas": "micromegas", "madgraph": "madgraph",
        "matchete": "matchete", "dsixtools": "dsixtools", "flavio": "flavio_python", "smelli": "flavio_python",
        "higgstools": "higgstools", "zprime": "zprime", "sym2int": "sym2int"}
PROGRAM = {"sarah": "SARAH", "spheno": "SPheno", "micromegas": "micrOMEGAs", "madgraph": "MadGraph",
           "matchete": "Matchete", "dsixtools": "DsixTools", "flavio": "flavio", "smelli": "smelli",
           "higgstools": "HiggsTools", "zprime": "Z'-explorer", "sym2int": "Sym2Int"}
SARAH_OUT = {"sarah:spheno": "SPheno", "sarah:ufo": "UFO", "sarah:calchep": "CHep"}
# the programs whose version a stage depends on (names of hepmate doctor; step D3, 29 Nov 2026)
PROGRAMS_OF = {"sarah": ["SARAH"], "spheno": ["SPheno"], "micromegas": ["micrOMEGAs"],
               "madgraph": ["MadGraph5_aMC@NLO"], "matchete": ["Matchete"], "dsixtools": ["DsixTools"],
               "flavio": ["flavio", "wilson", "DsixTools"], "smelli": ["smelli", "flavio", "wilson"],
               "higgstools": ["HiggsTools"], "zprime": ["Z'-explorer"], "sym2int": ["Sym2Int"]}
NEEDS_CONFIRMATION = ("--force", "--restart", "--sarah-dir", "--spheno-dir", "--micromegas-dir", "--madgraph-dir",
                      "--matchete-dir", "--dsixtools-dir", "--wolframscript", "--python", "--out")


def program_versions(ws, key, cache=None):
    """{program: version} of the programs that stage ``key`` (or a stage name of ``hepmate all``) uses, as
    installed in the work folder ``ws`` now. ``cache``: a dict reused across the stages of one status."""
    from .doctor import program_versions as probe
    names = PROGRAMS_OF.get(stage_of(key), [])
    if not names or ws is None:
        return {}
    if cache is None:
        return probe(ws, names)
    missing = [n for n in names if n not in cache]
    if missing:
        cache.update({n: None for n in missing})
        cache.update(probe(ws, missing))
    return {n: cache[n] for n in names if cache.get(n)}


def _order(key):
    for i, f in enumerate(FAMILY):
        if key == f or (f.endswith("_") and key.startswith(f)):
            return (i, key)
    return (len(FAMILY), key)


def stage_of(key):
    return key.split(":")[0].split("_")[0]


def point_of(key, eft):
    from .params import BASE
    s = stage_of(key)
    if key.startswith("sarah:") or key in ("spheno:build", "report", "sym2int"):
        return None
    if key in ("spheno", "micromegas", "madgraph", "higgstools", "zprime"):
        return BASE
    if key in ("spheno_matchete", "matchete", "dsixtools", "flavio", "smelli", "higgstools_matchete",
               "zprime_matchete", "micromegas_matchete"):
        return eft
    return key[len(s) + 1:]


def label(key):
    """Name of a stage for the table (translated)."""
    if key in SARAH_OUT:
        return "SARAH → " + {"sarah:spheno": t("SPheno code"), "sarah:ufo": "UFO", "sarah:calchep": "CalcHEP"}[key]
    if key == "spheno:build":
        return t("SPheno (compilation)")
    if key == "spheno_matchete":
        return t("SPheno (EFT point)")
    if key == "report":
        return t("Reports")
    return PROGRAM.get(stage_of(key), key)


def _section_text(s, cur, rec):
    if s.startswith("point:"):
        p = s[len("point:"):]
        if s not in cur:
            return t("point {0} is no longer in the YAML", p)
        return t("the values of point {0} (parameters: / points:)", p)
    if s == "eft_point":
        return t("the point of the EFT chain ({0} → {1})", (rec.get("fingerprints") or {}).get("eft_point"),
                 cur.get("eft_point"))
    return {"definition": t("the model (fields, Lagrangian, sarah: options)"),
            "spheno_input": t("sarah.spheno.input / mass_splittings"),
            "matchete": t("the matchete: block"), "matchete_options": t("the options of matchete:"),
            "report": t("the model")}.get(s, s)


def _exists(ws, name, key):
    if key in SARAH_OUT:
        return bool(ws.sarah) and (Path(ws.sarah) / "Output" / name / "EWSB" / SARAH_OUT[key]).is_dir()
    if key == "spheno:build":
        return bool(ws.spheno) and (Path(ws.spheno) / "bin" / f"SPheno{name}").exists()
    return ws.results(name, key).is_dir()


def _where(ws, name, key):
    if key in SARAH_OUT:
        return Path(ws.sarah) / "Output" / name / "EWSB" / SARAH_OUT[key] if ws.sarah else None
    if key == "spheno:build":
        return Path(ws.spheno) / "bin" / f"SPheno{name}" if ws.spheno else None
    return ws.results(name, key)


def _newest(path):
    """Newest modification time inside a folder (or of a file); 0 if it does not exist."""
    p = Path(path)
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_mtime
    best, n = p.stat().st_mtime, 0
    for f in p.rglob("*"):
        n += 1
        if n > 3000:
            break
        try:
            best = max(best, f.stat().st_mtime)
        except OSError:
            pass
    return best


def _has_extra_u1(text):
    try:
        import yaml
        gauge = (yaml.safe_load(text) or {}).get("gauge") or []
        return sum(1 for g in gauge if isinstance(g, dict) and str(g.get("type", "")).upper() == "U1") > 1
    except Exception:
        return False


def default_command(key, spec, name, eft, results="results"):
    """The command that produces a stage from scratch (a list of arguments after ``hepmate``), or None."""
    if key in SARAH_OUT:
        return ["sarah", spec, "--run", key.split(":")[1]]
    if key == "spheno:build":
        return ["spheno", spec, "--build"]
    if key == "spheno":
        return ["spheno", spec, "--run"]
    if key == "spheno_matchete":
        return ["spheno", spec, "--run", "--matchete-point"]
    if key.startswith("spheno_"):
        return ["spheno", spec, "--run", "--point", key[len("spheno_"):]]
    if key == "higgstools":
        return ["higgstools", spec]
    if key == "higgstools_matchete":
        return ["higgstools", spec, "--matchete-point"]
    if key.startswith("higgstools_"):
        return ["higgstools", spec, "--point", key[len("higgstools_"):]]
    if key == "zprime":
        return ["zprime", spec]
    if key == "zprime_matchete":
        return ["zprime", spec, "--matchete-point"]
    if key.startswith("zprime_"):
        return ["zprime", spec, "--point", key[len("zprime_"):]]
    if key == "micromegas":
        return ["micromegas", spec]
    if key == "micromegas_matchete":
        return ["micromegas", spec, "--matchete-point"]
    if key.startswith("micromegas_"):
        return ["micromegas", spec, "--point", key[len("micromegas_"):]]
    if key == "madgraph":
        return None                                   # needs a process
    if key == "matchete":
        return ["matchete", spec]
    if key.startswith("matchete_"):
        return ["matchete", spec, "--point", key[len("matchete_"):]]
    for s in ("dsixtools", "flavio", "smelli"):
        if key == s:
            return [s, spec]
        if key.startswith(s + "_"):
            return [s, spec, "--points", key[len(s) + 1:]]
    if key == "sym2int":
        return ["sym2int", spec]
    if key == "report":
        d = f"{results}/{name}/report"
        return [spec, "--out", f"{d}/report.md", "--tex", f"{d}/report.tex", "--paper", f"{d}/paper.tex"]
    return None


def _replay(rec, spec):
    """The recorded command with the current model file, if it needs no confirmation (no --force, no programs or
    folders other than the work folder's)."""
    args = list(rec.get("args") or [])
    cmd = rec.get("command")
    if not cmd or any(a.split("=", 1)[0] in NEEDS_CONFIRMATION for a in args):
        return None
    if rec.get("key") in SARAH_OUT and "--run" in args:       # SARAH: only this output, not all of the last run
        return None
    return ([] if cmd == "check" else [cmd]) + [spec] + args


def status(ws, spec):
    """The status of every stage of a model: {"model", "spec", "eft_point", "rows": [...]} where each row has
    ``key``, ``stage`` (translated name), ``point``, ``state`` (ok, outdated, failed, missing, unrecorded,
    unavailable), ``mark``, ``reasons``, ``notes``, ``finished``, ``where`` and ``command`` (the arguments after
    ``hepmate`` that bring it up to date, or None)."""
    from .sarah_gen import model_name
    from .spec import load_model_text
    from . import params
    spec = Path(spec)
    text = spec.read_text(encoding="utf-8")
    model = load_model_text(text)
    name = model_name(model)
    root = Path(ws.root)
    try:
        spec_rel = spec.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        spec_rel = str(spec)
    from .workspace import results_dir
    model_dir = results_dir(root) / name
    led = read_ledger(model_dir)
    cur = sections(text)
    eft = cur["eft_point"]
    yaml_time = spec.stat().st_mtime
    keys = {"sarah:spheno", "spheno:build", "spheno", "sarah:calchep", "micromegas", "sarah:ufo", "madgraph",
            "matchete", "dsixtools", "flavio", "smelli", "higgstools", "report", "sym2int"}
    if eft != params.BASE:
        keys.add("spheno_matchete")
    if _has_extra_u1(text):              # a Z' only with a second U(1) gauge group (else no row for zprime)
        keys.add("zprime")
    keys |= {k for k in led if _order(k)[0] < len(FAMILY)}
    if model_dir.is_dir():
        for d in model_dir.iterdir():
            n = d.name
            if d.is_dir() and not n.endswith("_session") and n.startswith(("spheno_", "matchete_", "flavio_",
                                                                         "smelli_", "higgstools_", "zprime_",
                                                                         "micromegas_")):
                keys.add(n)
    rows, state, vcache = [], {}, {}
    for key in sorted(keys, key=_order):
        rec = led.get(key)
        tool = TOOL.get(stage_of(key))
        exists = _exists(ws, name, key)
        secs, ups = needs(key, eft)
        reasons, notes = [], []
        if rec is None:
            if exists:
                st = UNRECORDED
                reasons.append(t("run before HEPmate recorded what each stage used"))
                where = _where(ws, name, key)
                made = _newest(where) if where is not None else 0
                if yaml_time > made:
                    reasons.append(t("the YAML was changed after it: probably outdated"))
                for u in ups:
                    fin = (led.get(u) or {}).get("finished")
                    if fin and time.mktime(time.strptime(fin, "%Y-%m-%dT%H:%M:%S")) > made:
                        reasons.append(t("{0} was run again after it: probably outdated", label(u)))
            elif tool and not getattr(ws, tool, None):
                st = UNAVAILABLE
                reasons.append(t("{0} is not set up in this work folder (see hepmate doctor)", PROGRAM.get(stage_of(key))))
            else:
                st = MISSING
        elif not exists:
            st = MISSING
            reasons.append(t("its results are no longer there (hepmate clean?)"))
        elif not rec.get("ok"):
            st = FAILED
            reasons.append(t("the last run failed"))
        else:
            st = OK
            rfp = rec.get("fingerprints") or {}
            for s in secs:
                if s == "eft_point":
                    if s in rfp and rfp[s] != cur.get(s):
                        reasons.append(t("{0} changed", _section_text(s, cur, rec)))
                    continue
                if rfp.get(s) != cur.get(s):
                    reasons.append(_section_text(s, cur, rec) if s not in cur else
                                   t("{0} changed", _section_text(s, cur, rec)))
            from .pipeline import salt_current
            if not salt_current(stage_of(key), rec):
                reasons.append(t("HEPmate changed what this stage computes"))
            if rec.get("versions"):
                now = program_versions(ws, key, vcache)
                for prog, was in rec["versions"].items():
                    if now.get(prog) and now[prog] != was:
                        reasons.append(t("{0} changed from {1} to {2}", prog, was, now[prog]))
            for u in ups:
                urec, ust, recorded = led.get(u), state.get(u), (rec.get("upstream") or {}).get(u)
                if ust == OUTDATED:
                    reasons.append(t("{0} is outdated", label(u)))
                elif ust == FAILED:
                    reasons.append(t("the last run of {0} failed", label(u)))
                elif urec is not None and recorded is not None and ident(urec) != recorded:
                    reasons.append(t("{0} was run again after it", label(u)))
                elif urec is not None and recorded is None and str(urec.get("finished")) > str(rec.get("finished")):
                    reasons.append(t("{0} was run again after it", label(u)))
            if reasons:
                st = OUTDATED
            if rec.get("custom"):
                notes.append(t("run with {0}", " ".join(rec["custom"])))
            if rec.get("spec") and rec["spec"] != spec_rel:
                notes.append(t("run from {0}", rec["spec"]))
        state[key] = st
        if st == UNAVAILABLE:
            cmd = None
        else:
            cmd = (_replay(rec, spec_rel) if rec else None) or default_command(key, spec_rel, name, eft, model_dir.parent.name)
            if cmd and stage_of(key) == "spheno" and key != "spheno:build" and "--build" not in cmd and \
                    state.get("spheno:build") in (OUTDATED, FAILED, MISSING):
                cmd = cmd[:2] + ["--build"] + cmd[2:]
        if key == "madgraph" and cmd is None and st != UNAVAILABLE:
            notes.append(t("needs a process (--process): ask the assistant, or run it in a terminal"))
        where = _where(ws, name, key)
        rows.append({"key": key, "stage": label(key), "point": point_of(key, eft), "state": st, "mark": MARK[st],
                     "reasons": reasons, "notes": notes, "finished": (rec or {}).get("finished"),
                     "where": (where.relative_to(root).as_posix() if where is not None and _inside(where, root)
                               else (str(where) if where else None)),
                     "command": cmd})
    return {"model": name, "spec": spec_rel, "eft_point": eft, "rows": rows}


def _inside(p, root):
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


STATE_TEXT = {OK: "up to date", OUTDATED: "outdated", FAILED: "failed", MISSING: "not run",
              UNRECORDED: "no record", UNAVAILABLE: "not available"}


def state_text(st):
    return t(STATE_TEXT[st])


def command_line(cmd):
    """The command as one line to show and copy."""
    import shlex
    return "hepmate " + " ".join(shlex.quote(str(x)) for x in cmd) if cmd else ""


def render(s):
    """Plain-text table of ``status()`` for the terminal."""
    lines = [f"hepmate status · {s['model']}  ({s['spec']})"]
    for r in s["rows"]:
        when = (r["finished"] or "").replace("T", " ")[:16]
        lines.append(f"  {r['mark']} {r['stage'][:30]:<30} {(r['point'] or ''):<10} {state_text(r['state']):<14} "
                     f"{when}")
        for x in r["reasons"] + r["notes"]:
            lines.append(f"      · {x}")
        if r["state"] != OK and r["command"]:
            lines.append(f"      → {command_line(r['command'])}")
    n = {k: sum(r["state"] == k for r in s["rows"]) for k in MARK}
    lines.append(t("  {0} up to date, {1} outdated, {2} failed, {3} not run, {4} without a record", n[OK],
                   n[OUTDATED], n[FAILED], n[MISSING], n[UNRECORDED]))
    return "\n".join(lines)
