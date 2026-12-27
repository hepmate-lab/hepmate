"""``hepmate all``: the whole chain for one model, in dependency order.

Every stage is one subcommand of HEPmate (or a cheap in-process check). A stage is *reused* when it
already ran successfully on exactly the same inputs (hash of the YAML, the stage options and the hashes
of the stages it needs) and with the same versions of the programs it uses (since step D3: a stage whose program is
another version now runs again, and so do the stages after it; runs recorded before keep no versions and are not
judged by them); ``--restart`` forces a rerun. A failure stops the run unless ``keep_going``;
stages whose requirements failed or are missing are skipped, never run on stale data.
"""
import hashlib
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from .childenv import child_env
from .i18n import t as tr

PKG_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Stage:
    name: str
    command: tuple = ()        # CLI arguments before the spec / after it, see build_args
    needs: tuple = ()          # stages whose results it reads (hard requirement)
    tool: str = ""             # Workspace fields that must be configured, separated by commas ("" = nothing extra)
    cheap: bool = False        # always re-run, never reused (seconds, no tool involved)
    optional: str = ""         # key in the options that switches it on ("" = on by default)
    results: str = ""          # results folder name if different from the stage name


STAGES = (
    Stage("selftest", cheap=True),
    Stage("check", cheap=True),
    Stage("report", cheap=True),
    Stage("sarah", ("sarah", "--run", "check", "spheno", "ufo", "calchep"), needs=("check",)),
    Stage("spheno", ("spheno", "--build", "--run"), needs=("sarah",)),
    Stage("spheno_matchete", ("spheno", "--run", "--matchete-point"), needs=("spheno",),
          optional="matchete_point", results="spheno_matchete"),
    Stage("micromegas", ("micromegas",), needs=("spheno",), tool="micromegas"),
    Stage("higgstools", ("higgstools",), needs=("spheno",), tool="higgstools"),
    Stage("zprime", ("zprime",), needs=("spheno",), tool="zprime"),
    Stage("madgraph", ("madgraph",), needs=("sarah", "spheno"), tool="madgraph", optional="madgraph"),
    Stage("matchete", ("matchete",), needs=("check",), tool="matchete"),
    Stage("dsixtools", ("dsixtools",), needs=("matchete",), tool="dsixtools"),
    # flavio's predictions need DsixTools too, their default runner (9 Dec 2026)
    Stage("flavio", ("flavio",), needs=("matchete",), tool="flavio_python,dsixtools"),
    Stage("smelli", ("smelli",), needs=("matchete",), tool="flavio_python", optional="smelli"),
)
BY_NAME = {s.name: s for s in STAGES}


def missing_tool(stage, ws):
    """The first program of the stage that the work folder does not have, or ''."""
    for tool in filter(None, (x.strip() for x in stage.tool.split(","))):
        if not getattr(ws, tool, None):
            return tool
    return ""

# Bump when what a stage computes changes without the YAML changing (defaults, generator fixes), so
# that results of an older hepmate are not reused. 2: SPheno input defaults to MODSEL 1 = 0.
# 3: SU(2) multiplets with a Majorana mass and several generations split into fields for SARAH;
# sarah.spheno.mass_splittings. 4: SPheno.m of models with a second doublet, an axion or a Majoron (decays of Ah
# and Hpm, names of SPheno's modules, matching of the VEVs and the SM Yukawas), PDG codes of SM blocks with more
# states, SPHENOINPUT 55 = 1 (loop-corrected masses) by default.
# 5: the textbook battery (12 Dec 2026): SARAH models (phiH/sigmaH where the SM doublet mixes, RealScalars, coupling
# names unique for Fortran, a VEV set to 0, group names of 3 characters), HiggsTools with charged scalars, the
# translation to Matchete (color, vector-like fermions, mu2 and lambda of its SM given numbers).
HASH_SALT = "5"
# Per stage: bump the entry of one stage when only what it computes changes (a fix in the translation to Matchete
# need not redo SARAH); the stages after it follow, as their hashes contain its hash.
STAGE_SALT = {"sarah": "1", "matchete": "2", "micromegas": "3", "spheno": "1", "higgstools": "1", "madgraph": "1"}  # matchete 2: mu2 and lambda of its SM get numbers (12 Dec 2026)
# sarah 1: neutral fermions with opposite charges under a residual symmetry are Dirac, neutral scalars mix with the
# conjugate of another, neutrinos Majorana when lepton number is broken, also by a VEV, lone states without their 1x1
# matrix (dev PRs #80, #82, #84 and #86, 23-26 Dec 2026; bumped on 27 Dec 2026: version 1.0.0 left some states massless)
# micromegas 2: masses of c, b, t as their Yukawa couplings and virtual W/Z (15 Dec 2026, docs/steps/micromegas.md)
# micromegas 3: direct-detection limits of micrOMEGAs in the summary (15 Dec 2026)
# spheno 1: SPHENOINPUT 522 = 0 by default (running masses in the loop-induced couplings; spheno.hgg, 16 Dec 2026)
# higgstools 1: the SM reference of HiggsSignals with the mass uncertainty of the point (16 Dec 2026)
# madgraph 1: the HiggsBounds blocks left out of the param_card (MadGraph rejected it with SARAH 4.15.5, 18 Dec 2026)
# When the current salt came in (local time of the merge into main, as the ledger writes its times): a stage recorded
# without its salt (before 16 Dec 2026) counts as made with the salt in force at its date. Update with every bump
# (a test checks that the values are the current salts).
SALT_SINCE = {"": ("5", "2026-12-12T18:27:13"),
              # sarah 1: every sarah record without a salt is older than the salts in the ledger (PR #58)
              "sarah": ("1", "9999-12-31T23:59:59"), "matchete": ("2", "2026-12-12T18:27:13"),
              "micromegas": ("3", "2026-12-15T14:48:48"),
              # spheno 1 came in with the salts in the ledger (PR #58): every spheno record without a salt is older
              "spheno": ("1", "9999-12-31T23:59:59"),
              # higgstools 1: every higgstools record without a salt is older than the salts in the ledger (PR #58)
              "higgstools": ("1", "9999-12-31T23:59:59"),
              # madgraph 1: every madgraph record without a salt is older than the salts in the ledger
              "madgraph": ("1", "9999-12-31T23:59:59")}


def stage_salt(name):
    """The salt of a stage as the ledger records it (``HASH_SALT`` and the stage's ``STAGE_SALT``)."""
    return HASH_SALT + "." + STAGE_SALT.get(name, "")


def salt_current(name, rec):
    """Whether a ledger record of stage ``name`` was made with the current salts, as ``all`` decides: by the salt it
    recorded, or, for a record without one, by its date. Always true for the cheap stages and those ``all`` does not
    run (``all`` reruns the first anyway)."""
    stage = BY_NAME.get(name)
    if stage is None or stage.cheap:
        return True
    if rec.get("salt") is not None:
        return rec["salt"] == stage_salt(name)
    fin = str(rec.get("finished") or "")
    return fin >= SALT_SINCE[""][1] and (name not in STAGE_SALT or fin >= SALT_SINCE[name][1])

# Parameter point each stage works at (hepmate.params): numbers from stages with different points are NOT
# comparable. SPheno and micrOMEGAs work at the base point (parameters:); the EFT chain (Matchete, DsixTools,
# flavio, smelli, and SPheno at its point) at the point of 'matchete: {point: NAME}', which is the base point
# when there is none. A 'matchete.point' written as a dictionary (old form) is labeled 'matchete'.
BASE_STAGES = ("spheno", "micromegas", "higgstools", "zprime")
EFT_STAGES = ("spheno_matchete", "matchete", "dsixtools", "flavio", "smelli")


def point_label(stage_name, model):
    """Name of the parameter point of a stage, or None if the stage has none."""
    from . import params
    if stage_name in BASE_STAGES:
        return params.BASE
    if stage_name in EFT_STAGES:
        return params.eft_point(model)
    return None


# status values
OK, REUSED, FAILED, SKIPPED, NOT_RUN = "ok", "reused", "failed", "skipped", "not_run"
GOOD = (OK, REUSED)


def selection(only=None, skip=None):
    """Set of selected stage names; unknown names raise ValueError."""
    bad = [n for n in list(only or []) + list(skip or []) if n not in BY_NAME]
    if bad:
        raise ValueError(tr("Unknown step(s): {0}. Options: {1}", ', '.join(bad), ', '.join(BY_NAME)))
    names = list(only) if only else [s.name for s in STAGES]
    return {n for n in names if n not in (skip or [])}


def without_references(text):
    """The YAML text without its top-level ``references:`` block (the user's citations of the model, read only by
    ``hepmate cite``), so that adding or changing them reruns no stage. A file without the block is returned
    unchanged, and one whose block was appended at the end hashes as it did before."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if re.match(r"references\s*:", l)), None)
    if start is None:
        return text
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t"):
        end += 1
    if end == len(lines):
        head = "\n".join(lines[:start]).rstrip("\n")
        return head + "\n" if head else ""
    return "\n".join(lines[:start] + lines[end:])


def stage_parts(name, secs):
    """The parts of the YAML (``runinfo.sections``) that a stage reads, as ``hepmate status`` takes them; None for
    the cheap stages (checks, reports), which take the whole text. The stages after SPheno or Matchete read no part
    of their own: they depend on the YAML only through the stages they need. So a new value of a parameter reruns
    SPheno and what follows, not SARAH (15 Dec 2026: an agent changed lambda1 and 'all' regenerated SARAH's code)."""
    eft = (secs or {}).get("eft_point", "base")
    return {"sarah": ["definition"], "spheno": ["point:base", "spheno_input"],
            "spheno_matchete": ["point:" + str(eft), "spheno_input", "eft_point"],
            "matchete": ["definition", "point:" + str(eft), "matchete", "eft_point"]}.get(
        name, None if BY_NAME[name].cheap else [])


def stage_hash(stage, spec_text, options, hashes, secs=None):
    """Hash of everything a stage depends on: the parts of the YAML it reads (``stage_parts``; the whole text when
    ``secs`` is None), its options and the hashes of the stages it needs, except the cheap ones (the checks read
    the parameters too, which SARAH does not). For ``sarah`` the outputs asked for are not part of it: they are
    recorded with the run (``outputs``), and a later run that needs one more makes only that one."""
    h = hashlib.sha256()
    h.update(HASH_SALT.encode())
    h.update(STAGE_SALT.get(stage.name, "").encode())
    parts = stage_parts(stage.name, secs) if secs is not None else None
    if parts is None:
        h.update(spec_text.encode("utf-8"))
    else:
        h.update(json.dumps([[k, secs.get(k)] for k in parts], default=str).encode())
    h.update(json.dumps([stage.command, options.get(stage.name)], sort_keys=True, default=str).encode())
    for n in stage.needs:
        if secs is None or not BY_NAME[n].cheap:
            h.update(hashes[n].encode())
    return h.hexdigest()[:16]


SARAH_OUTPUTS = ("check", "spheno", "ufo", "calchep")
# stage -> SARAH output it reads (MakeSPheno[], MakeUFO[], MakeCHep[])
SARAH_CONSUMERS = {"spheno": "spheno", "spheno_matchete": "spheno", "madgraph": "ufo", "micromegas": "calchep"}


def sarah_outputs(chosen, options, ws, has_dm=True):
    """The SARAH outputs the stage ``sarah`` must make: ``check`` and those that the chosen stages read
    (``all --only sarah,spheno`` makes no UFO nor CalcHEP files). With no consumer chosen (``--only sarah``), those
    of every program that is set up. No CalcHEP files for a model without a dark-matter candidate."""
    picked = [n for n in SARAH_CONSUMERS if n in chosen]
    alone = not picked
    if alone:
        picked = list(SARAH_CONSUMERS)
    want = {"check"}
    for n in picked:
        st = BY_NAME[n]
        if missing_tool(st, ws):
            continue
        if n == "madgraph" and not (options.get("madgraph") or alone):
            continue
        if n == "micromegas" and not has_dm:
            continue
        want.add(SARAH_CONSUMERS[n])
    return [o for o in SARAH_OUTPUTS if o in want]


def build_args(stage, spec, options):
    """Arguments for ``python -m hepmate`` (without --workspace/--json)."""
    if stage.name == "sarah" and options.get("sarah_outputs"):
        return ["sarah", str(spec), "--run", *options["sarah_outputs"]]
    if stage.name == "madgraph":
        return [*stage.command, str(spec), "--process", options["madgraph"], *options.get("madgraph_extra", [])]
    cmd = list(stage.command)
    return [cmd[0], str(spec), *cmd[1:]]


def _fmt(v):
    """Round floats (and lists of floats) to 4 significant digits for display."""
    if isinstance(v, float):
        return float(f"{v:.4g}")
    if isinstance(v, (list, tuple)):
        return [_fmt(x) for x in v]
    return v


def headline(stage, obj, ws, name):
    """A few numbers worth showing for a finished stage (empty dict if unknown)."""
    return {k: _fmt(v) for k, v in _headline(stage, obj, ws, name).items()}


def _headline(stage, obj, ws, name):
    out = {}
    s = (obj or {}).get("summary") or {}
    try:
        if stage.name == "matchete" and s.get("weinberg_singular_eV"):
            out["m_nu_Weinberg_eV"] = s["weinberg_singular_eV"]
        elif stage.name == "dsixtools":
            for k in ("br_mu_e_gamma", "mnu_uv_eV", "mnu_ew_eV"):
                if k in s:
                    out[k] = s[k]
        elif stage.name == "flavio" and s.get("values"):
            out["BR(mu->egamma)"] = s["values"].get("BR(mu->egamma)")
        elif stage.name == "smelli":
            g = s.get("delta_log_likelihood", {}).get("global")
            if g is not None:
                out["delta_logL_global"] = g
        elif stage.name == "micromegas" and "omega" in s:
            out["omega_h2"] = s["omega"]
        elif stage.name == "higgstools" and "hs_delta_chi2" in s:
            out["HB_allowed"] = s.get("hb_allowed")
            out["HS_delta_chi2"] = s["hs_delta_chi2"]
        elif stage.name == "zprime" and s.get("ok") and not s.get("skipped"):
            out["Zp_allowed"] = s.get("allowed")
            if s.get("S_max") is not None:
                out["Zp_S_max"] = s["S_max"]
        elif stage.name in ("spheno", "spheno_matchete") and ws is not None:
            from .steps.flavio_step import spheno_lfv
            spc = ws.results(name, stage.results or stage.name) / f"SPheno.spc.{name}"
            if spc.is_file():
                v = spheno_lfv(spc).get("BR(mu->egamma)")
                if v is not None:
                    out["BR(mu->egamma)"] = v
    except (KeyError, TypeError, ValueError):
        pass
    return out


def _cli_runner(stage, args, workspace):
    """Run one subcommand; its human output streams to our stderr, its JSON object comes back."""
    cmd = [sys.executable, "-m", "hepmate", *args, "--workspace", str(workspace)]
    if stage.name != "report":
        cmd.append("--json")
    # The current folder stays the user's (relative model paths keep their meaning, also for an installed HEPmate,
    # whose package folder is site-packages); PYTHONPATH makes `-m hepmate` find this package first, also when the
    # current folder has a `hepmate/` folder (a checkout inside the work folder). The programs do not inherit it.
    env = child_env(PKG_ROOT)
    p = subprocess.run(cmd, cwd=Path.cwd(), env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    obj = None
    if stage.name != "report":
        try:
            obj = json.loads(p.stdout)
        except ValueError:
            obj = None
    return p.returncode, obj


def _cheap(stage, model, ws, name):
    """The in-process stages: (ok, detail)."""
    if stage.name == "selftest":
        from . import selftest
        res = selftest.quick()
        bad = [r["name"] for r in res if r["status"] == "fail"]
        return not bad, tr("fails: {0}", ", ".join(bad)) if bad else tr("{0} checks", len(res))
    from . import run_all
    res = run_all(model)
    bad = [x["name"] for x in res["anomalies"] if not x["ok"]] + [t["coupling"] for t in res["declared"]["terms"] if not t["ok"]]
    bad += list(res["declared"].get("contractions") or [])
    return not bad, tr("problems: {0}", ", ".join(map(str, bad))) if bad else tr("consistent model")


def run(spec, ws, model, options=None, only=None, skip=None, keep_going=False, restart=False,
        runner=None, cheap=None, log=print):
    """Run the chain. Returns the summary dict (also written to ``results/<Model>/all_summary.json``)."""
    from .sarah_gen import model_name
    options = dict(options or {})
    runner = runner or (lambda st, args: _cli_runner(st, args, ws.root))
    cheap = cheap or (lambda st: _cheap(st, model, ws, name))
    name = model_name(model)
    spec_text = without_references(Path(spec).read_text(encoding="utf-8"))
    chosen = selection(only, skip)
    if "check" not in (skip or []):
        chosen.add("check")                 # seconds, and everything else depends on a coherent model
    folder = ws.results(name, "all")
    folder.parent.mkdir(parents=True, exist_ok=True)
    state_file = ws.results(name, "all").parent / "all_state.json"
    state = {}
    if state_file.is_file():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except ValueError:
            state = {}
    from . import params
    sm = (model.sarah or {}).get("spheno", {}) or {}
    # SPheno at the point of the EFT chain is a separate run only when that point is not the base one
    options.setdefault("matchete_point", params.eft_point(model) != params.BASE)
    from .analysis import dark_matter_candidates
    has_dm = dark_matter_candidates(model) != []        # None (undecided) counts as a candidate
    need_sarah = sarah_outputs(chosen, options, ws, has_dm)
    from . import runinfo as _ri
    try:
        yaml_parts = _ri.sections(spec_text)
    except Exception:                       # an unreadable YAML: every stage takes the whole text
        yaml_parts = None
    hashes, status, rows = {}, {}, []
    failed_stop = False
    from . import runinfo
    vcache, by_version = {}, set()      # stages run again because a program they use is another version now

    def add(stage, st, detail="", seconds=None, extra=None):
        status[stage.name] = st
        row = {"stage": stage.name, "status": st, "detail": detail, "seconds": seconds}
        label = point_label(stage.name, model)
        if label:
            row["point"] = label
        row.update(extra or {})
        rows.append(row)
        log(row)

    for stage in STAGES:
        hashes[stage.name] = stage_hash(stage, spec_text, options, hashes, yaml_parts)
        results_dir = ws.results(name, stage.results or stage.name)
        vers = {} if stage.cheap else runinfo.program_versions(ws, stage.name, vcache)
        was = state.get(stage.name, {}).get("versions")
        version_changed = (was is not None and any(was.get(k) and was[k] != v for k, v in vers.items())) or \
            any(n in by_version for n in stage.needs)
        same_inputs = (state.get(stage.name, {}).get("hash") == hashes[stage.name]
                       and state.get(stage.name, {}).get("returncode") == 0
                       and (stage.cheap or results_dir.exists()) and not version_changed)
        valid_before = same_inputs
        made = []
        if stage.name == "sarah":
            # runs recorded before the outputs were (8 Dec 2026) made all four
            made = state.get("sarah", {}).get("outputs") or list(SARAH_OUTPUTS)
            missing = [o for o in need_sarah if o not in made]
            valid_before = same_inputs and not missing
        if version_changed and stage.name in chosen:
            by_version.add(stage.name)
        if stage.name == "check" and "check" in (skip or []):
            status["check"] = REUSED         # skipped on request: the user takes responsibility
            continue
        if stage.name not in chosen:
            # not selected: usable by others only if an earlier run already did it on these inputs
            status[stage.name] = REUSED if valid_before and not stage.cheap else NOT_RUN
            continue
        if failed_stop:
            add(stage, NOT_RUN, tr("stopped after a failure (use --keep-going to continue)"))
            continue
        if stage.optional and not options.get(stage.optional):
            why = {"smelli": tr("optional: use --smelli"), "madgraph": tr("optional: use --madgraph PROCESS"),
                   "matchete_point": tr("the EFT chain uses the base point (same SPheno)")}[stage.optional]
            add(stage, SKIPPED, why)
            continue
        if missing_tool(stage, ws):
            add(stage, SKIPPED, tr("{0} is not configured in the workspace", missing_tool(stage, ws)))
            continue
        if stage.name == "micromegas" and not has_dm:
            add(stage, SKIPPED, tr("the model has no dark-matter candidate (no new state is stable by a symmetry); "
                                   "to run it anyway: hepmate sarah MODEL --run calchep --yes, then hepmate micromegas MODEL"))
            continue
        lacking = [n for n in stage.needs if status.get(n) not in GOOD]
        if lacking:
            left_out = [n for n in lacking if n not in chosen and status.get(n) == NOT_RUN]
            if left_out:
                # a stage the user left out of --only is not up to date: not a success (15 Dec 2026)
                add(stage, SKIPPED, tr("needs {0}, which is not up to date: add it to --only", ', '.join(left_out)),
                    extra={"blocked": True})
            else:
                add(stage, SKIPPED, tr("needs {0}", ', '.join(lacking)))
            continue
        if stage.cheap:
            t0 = time.monotonic()
            if stage.name == "report":
                out = ws.results(name, "report")
                args = [str(spec), "--out", str(out / "report.md"), "--tex", str(out / "report.tex"),
                        "--paper", str(out / "paper.tex")] + (["--pdf"] if options.get("pdf") else [])
                rc, _ = runner(stage, args)
                ok, detail = rc == 0, tr("reports in {0}", out.relative_to(ws.root)) if rc == 0 else tr("code {0}", rc)
            else:
                ok, detail = cheap(stage)
            add(stage, OK if ok else FAILED, detail, round(time.monotonic() - t0))
            failed_stop = failed_stop or (not ok and not keep_going)
            continue
        if valid_before and not restart:
            prev = _load_summary(results_dir)
            add(stage, REUSED, tr("same inputs as the previous run"),
                extra={"headline": headline(stage, {"summary": prev}, ws, name), **_stage_limitations(prev)})
            continue
        t0 = time.monotonic()
        opts = options
        if stage.name == "sarah":
            todo = need_sarah if (restart or not same_inputs) else [o for o in need_sarah if o not in made]
            opts = {**options, "sarah_outputs": todo}
        rc, obj = runner(stage, build_args(stage, spec, opts))
        secs = round(time.monotonic() - t0)
        state[stage.name] = {"hash": hashes[stage.name], "returncode": rc, "finished": datetime.now().isoformat(timespec="seconds")}
        if stage.name == "sarah":
            keep = made if (same_inputs and not restart) else []
            state["sarah"]["outputs"] = [o for o in SARAH_OUTPUTS if o in set(keep) | set(todo)]
        if vers:
            state[stage.name]["versions"] = vers
        state_file.write_text(json.dumps(state, indent=1), encoding="utf-8")
        if rc == 0:
            add(stage, OK, ", ".join(opts["sarah_outputs"]) if stage.name == "sarah" else "", secs,
                {"headline": headline(stage, obj, ws, name),
                 **_stage_limitations((obj or {}).get("summary") if isinstance(obj, dict) else None)})
        else:
            add(stage, FAILED, tr("code {0}", rc), secs)
            failed_stop = failed_stop or not keep_going
    summary = {"model": name, "spec": str(spec), "created": datetime.now().isoformat(timespec="seconds"),
               "ok": not any(r["status"] == FAILED or r.get("blocked") for r in rows), "stages": rows}
    # known limitations of the programs: those the stages met, then those of the model (hepmate.limitations)
    from . import limitations as lim
    seen, lims = set(), []
    for e in [e for r in rows for e in r.get("limitations", [])] + lim.model_entries(model):
        if e["id"] not in seen:
            seen.add(e["id"])
            lims.append(e)
    if lims:
        summary["limitations"] = lims
    (ws.results(name, "all").parent / "all_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return summary


def _stage_limitations(summary):
    """{"limitations": [...]} of a stage's summary.json (hepmate.limitations), or {} when it has none."""
    lst = (summary or {}).get("limitations") if isinstance(summary, dict) else None
    return {"limitations": lst} if lst else {}


def _load_summary(folder):
    f = Path(folder) / "summary.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except ValueError:
        return None
