"""hepmate all: order, reuse of finished stages, failures and selection (fake runner, no programs)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate import load_model, pipeline
from hepmate.sarah_gen import model_name
from hepmate.workspace import Workspace, init_workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


@pytest.fixture
def env(tmp_path):
    ws = Workspace(tmp_path, tmp_path / "S", tmp_path / "P", "wolframscript", micromegas=tmp_path / "mo",
                   matchete=tmp_path / "mt", dsixtools=tmp_path / "ds", flavio_python="/usr/bin/python3")
    model = load_model(str(SCOTO))
    return ws, model, model_name(model)


class Fake:
    """Runner that records the subcommand of every call and writes a results folder."""
    def __init__(self, ws, name, fail=(), summaries=None):
        self.ws, self.name, self.fail, self.calls = ws, name, set(fail), []
        self.summaries = summaries or {}

    def __call__(self, stage, args):
        self.calls.append(stage.name)
        self.ws.results(self.name, stage.results or stage.name).mkdir(parents=True, exist_ok=True)
        if stage.name in self.fail:
            return 1, {"returncode": 1, "summary": None}
        return 0, {"returncode": 0, "summary": self.summaries.get(stage.name)}


def go(env, runner, **kw):
    ws, model, name = env
    kw.setdefault("cheap", lambda st: (True, "ok"))
    return pipeline.run(str(SCOTO), ws, model, kw.pop("options", {}), runner=runner, log=lambda r: None, **kw)


def statuses(summary):
    return {r["stage"]: r["status"] for r in summary["stages"]}


def test_order_and_optional_stages(env):
    ws, model, name = env
    r = Fake(ws, name)
    s = go(env, r)
    assert s["ok"]
    assert r.calls == ["report", "sarah", "spheno", "spheno_matchete", "micromegas", "matchete", "dsixtools", "flavio"]
    st = statuses(s)
    assert st["smelli"] == "skipped" and st["madgraph"] == "skipped" and st["check"] == "ok"
    assert (ws.results(name, "all").parent / "all_summary.json").is_file()


def test_smelli_and_madgraph_when_asked(env):
    ws, model, name = env
    ws.madgraph = ws.root / "mg"
    r = Fake(ws, name)
    go(env, r, options={"smelli": True, "madgraph": "p p > etr etp"})
    assert r.calls[-1] == "smelli" and "madgraph" in r.calls
    assert r.calls.index("madgraph") > r.calls.index("sarah")


def test_reuse_and_restart(env):
    ws, model, name = env
    go(env, Fake(ws, name))
    r2 = Fake(ws, name)
    s = go(env, r2)
    assert r2.calls == ["report"]                                    # only the cheap stage reruns
    assert statuses(s)["matchete"] == "reused" and statuses(s)["sarah"] == "reused"
    r3 = Fake(ws, name)
    go(env, r3, restart=True)
    assert "matchete" in r3.calls and "sarah" in r3.calls


def test_sarah_models_of_version_1_0_0_are_redone(env, monkeypatch):
    """Version 1.0.0 had no salt for ``sarah`` and left some neutral states massless: ``all`` makes SARAH's files again and
    runs what reads them; the EFT chain, which starts from the YAML, is reused."""
    ws, model, name = env
    with monkeypatch.context() as m:
        m.delitem(pipeline.STAGE_SALT, "sarah")
        go(env, Fake(ws, name))
    r = Fake(ws, name)
    s = go(env, r)
    assert r.calls == ["report", "sarah", "spheno", "spheno_matchete", "micromegas"]
    assert statuses(s)["matchete"] == statuses(s)["flavio"] == "reused"
    r = Fake(ws, name)
    go(env, r)
    assert r.calls == ["report"]                                     # once


def _rerun(env, tmp_path, text):
    ws, model, name = env
    spec2 = tmp_path / "changed.yaml"
    spec2.write_text(text, encoding="utf-8")
    r = Fake(ws, name)
    s = pipeline.run(str(spec2), ws, load_model(str(spec2)), {}, runner=r, cheap=lambda st: (True, "ok"),
                     log=lambda x: None)
    return r.calls, s


def test_changed_yaml_invalidates(env, tmp_path):
    """Each stage reruns when a part of the YAML it reads changes (as hepmate status sees it): a field reruns all,
    a parameter reruns SPheno and what reads it but not SARAH, a comment nothing but the cheap stages."""
    ws, model, name = env
    go(env, Fake(ws, name))
    text = SCOTO.read_text(encoding="utf-8")
    calls, _ = _rerun(env, tmp_path, text + "\n# a comment\n")
    assert calls == ["report"]
    calls, _ = _rerun(env, tmp_path, text.replace("M_N: [300, 400, 500]", "M_N: [310, 400, 500]"))
    assert "sarah" not in calls and "spheno" in calls and "micromegas" in calls
    assert "matchete" not in calls               # the EFT chain is at the point tev, which sets its own M_N
    go(env, Fake(ws, name))
    calls, _ = _rerun(env, tmp_path, text.replace("name: ", "name: Changed ", 1))
    assert "sarah" in calls and "matchete" in calls and "flavio" in calls


def test_stage_left_out_of_only_and_outdated_is_not_a_success(env, tmp_path):
    """all --only spheno,micromegas after a change that needs SARAH again: the stages are skipped and the run is not
    'ok' (it was, with return code 0: seen in a paper session, 15 Dec 2026)."""
    ws, model, name = env
    go(env, Fake(ws, name))
    text = SCOTO.read_text(encoding="utf-8").replace("name: ", "name: Changed ", 1)
    spec2 = tmp_path / "changed.yaml"
    spec2.write_text(text, encoding="utf-8")
    r = Fake(ws, name)
    s = pipeline.run(str(spec2), ws, load_model(str(spec2)), {}, only=["spheno", "micromegas"], runner=r,
                     cheap=lambda st: (True, "ok"), log=lambda x: None)
    row = next(x for x in s["stages"] if x["stage"] == "spheno")
    assert row["status"] == "skipped" and row.get("blocked") and "--only" in row["detail"]
    assert not s["ok"] and "spheno" not in r.calls
    # a change of a parameter only: SARAH is still valid, so --only spheno runs
    text = SCOTO.read_text(encoding="utf-8").replace("M_N: [300, 400, 500]", "M_N: [310, 400, 500]")
    go(env, Fake(ws, name))
    spec2.write_text(text, encoding="utf-8")
    r = Fake(ws, name)
    s = pipeline.run(str(spec2), ws, load_model(str(spec2)), {}, only=["spheno", "micromegas"], runner=r,
                     cheap=lambda st: (True, "ok"), log=lambda x: None)
    assert s["ok"] and "spheno" in r.calls and "sarah" not in r.calls


def test_failure_stops_or_continues(env):
    ws, model, name = env
    r = Fake(ws, name, fail={"sarah"})
    s = go(env, r)
    st = statuses(s)
    assert not s["ok"] and st["sarah"] == "failed" and st["spheno"] == "not_run" and st["matchete"] == "not_run"
    assert r.calls == ["report", "sarah"]
    r = Fake(ws, name, fail={"sarah"})
    s = go(env, r, keep_going=True)
    st = statuses(s)
    assert st["spheno"] == "skipped" and st["micromegas"] == "skipped"        # need sarah / spheno
    assert st["matchete"] == "ok" and st["dsixtools"] == "ok" and st["flavio"] == "ok"
    assert not s["ok"]
    # a failed stage is not reused next time
    r = Fake(ws, name)
    go(env, r, keep_going=True)
    assert "sarah" in r.calls and "matchete" not in r.calls


def test_unconfigured_tools_are_skipped(env):
    ws, model, name = env
    ws.matchete = ws.micromegas = None
    r = Fake(ws, name)
    s = go(env, r)
    st = statuses(s)
    assert st["matchete"] == "skipped" and st["micromegas"] == "skipped"
    assert st["dsixtools"] == "skipped" and st["flavio"] == "skipped"          # they need matchete
    assert s["ok"] and "matchete" not in r.calls


def test_only_and_skip(env):
    ws, model, name = env
    r = Fake(ws, name)
    s = go(env, r, only=["flavio"])
    assert statuses(s)["flavio"] == "skipped" and r.calls == []                 # matchete never ran
    go(env, Fake(ws, name))
    r = Fake(ws, name)
    go(env, r, only=["flavio"], restart=False)
    assert r.calls == []                                                        # flavio already done
    r = Fake(ws, name)
    go(env, r, only=["flavio"], restart=True)
    assert r.calls == ["flavio"]
    r = Fake(ws, name)
    go(env, r, skip=["sarah", "spheno", "spheno_matchete", "micromegas"], restart=True)
    assert r.calls == ["report", "matchete", "dsixtools", "flavio"]
    with pytest.raises(ValueError, match="desconocido"):
        pipeline.selection(["nope"], None)


def test_headline_numbers(env):
    ws, model, name = env
    r = Fake(ws, name, summaries={"dsixtools": {"br_mu_e_gamma": 1.33e-13}, "flavio": {"values": {"BR(mu->egamma)": 1.27e-13}},
                                  "smelli": {"delta_log_likelihood": {"global": -0.12}}})
    s = go(env, r, options={"smelli": True})
    rows = {x["stage"]: x for x in s["stages"]}
    assert rows["dsixtools"]["headline"] == {"br_mu_e_gamma": 1.33e-13}
    assert rows["flavio"]["headline"]["BR(mu->egamma)"] == 1.27e-13
    assert rows["smelli"]["headline"]["delta_logL_global"] == -0.12
    assert pipeline.build_args(pipeline.BY_NAME["madgraph"], "m.yaml", {"madgraph": "p p > a a"})[:2] == ["madgraph", "m.yaml"]


def test_cli_with_cheap_stages_only(tmp_path):
    for n in ("SARAH", "SPheno"):
        (tmp_path / "src" / n).mkdir(parents=True)
    ws = tmp_path / "ws"
    init_workspace(ws, tmp_path / "src" / "SARAH", tmp_path / "src" / "SPheno", "wolframscript", False)
    p = subprocess.run([sys.executable, "-m", "hepmate", "all", str(SCOTO), "--workspace", str(ws),
                        "--only", "selftest", "--json"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)                           # stdout is only the JSON summary
    assert out["ok"] and {r["stage"] for r in out["stages"]} == {"selftest", "check"}
    assert "hepmate all" in p.stderr and "selftest" in p.stderr
    # the known limitations of the summary are listed at the end, as ⚠ [id] lines (17 Dec 2026)
    assert out["limitations"] and all(f"⚠ [{e['id']}]" in p.stderr for e in out["limitations"])
    name = model_name(load_model(str(SCOTO)))
    assert (ws / "results" / name / "all_summary.json").is_file()
    q = subprocess.run([sys.executable, "-m", "hepmate", "all", str(SCOTO), "--workspace", str(ws), "--only", "nope"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert q.returncode == 2 and "desconocido" in q.stderr


def test_stage_rows_carry_their_point(env):
    ws, model, name = env
    s = go(env, Fake(ws, name), options={"smelli": True})
    rows = {x["stage"]: x for x in s["stages"]}
    assert rows["spheno"]["point"] == "base"
    assert rows["spheno_matchete"]["point"] == rows["flavio"]["point"] == rows["dsixtools"]["point"] == "tev"
    assert "point" not in rows["check"]


def test_sarah_stage_generates_everything_downstream_needs():
    args = pipeline.STAGES[[s.name for s in pipeline.STAGES].index("sarah")].command
    assert {"spheno", "ufo", "calchep"} <= set(args)


def test_eft_chain_at_the_base_point_needs_no_second_spheno_run(env, tmp_path):
    """Without matchete.point the EFT chain works at the base point: SPheno and flavio share the label and
    spheno_matchete is skipped (it would be the same run)."""
    import yaml
    ws, _, name = env
    d = yaml.safe_load(SCOTO.read_text(encoding="utf-8"))
    d["matchete"].pop("point")
    p = tmp_path / "base_eft.yaml"
    p.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    model = load_model(str(p))
    r = Fake(ws, name)
    s = pipeline.run(str(p), ws, model, {}, runner=r, log=lambda x: None, cheap=lambda st: (True, "ok"))
    rows = {x["stage"]: x for x in s["stages"]}
    assert rows["spheno_matchete"]["status"] == "skipped" and "spheno_matchete" not in r.calls
    assert rows["spheno"]["point"] == rows["matchete"]["point"] == rows["flavio"]["point"] == "base"


# ---- SARAH outputs asked for by the chosen stages (beta test, 7 Dec 2026: `all --only sarah,spheno` ran
# MakeUFO[] and MakeCHep[], which hung for an hour on the Zee-Babu model)
class ArgsFake(Fake):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.args = {}

    def __call__(self, stage, args):
        self.args[stage.name] = list(args)
        return super().__call__(stage, args)


def _sarah_run(args):
    return args[args.index("--run") + 1:]


def test_sarah_outputs_follow_the_chosen_stages(env):
    ws, model, name = env
    ws.madgraph = ws.root / "mg"
    r = ArgsFake(ws, name)
    go(env, r, only=["sarah", "spheno"])
    assert _sarah_run(r.args["sarah"]) == ["check", "spheno"]
    # the whole chain later: only the outputs not made yet
    r2 = ArgsFake(ws, name)
    s = go(env, r2, options={"madgraph": "p p > etr etp"})
    assert _sarah_run(r2.args["sarah"]) == ["ufo", "calchep"]
    assert statuses(s)["spheno"] == "reused"
    r3 = ArgsFake(ws, name)
    go(env, r3, options={"madgraph": "p p > etr etp"})
    assert "sarah" not in r3.calls                                   # everything already there
    r4 = ArgsFake(ws, name)
    go(env, r4, restart=True)
    assert _sarah_run(r4.args["sarah"]) == ["check", "spheno", "calchep"]   # no --madgraph: no UFO


def test_sarah_alone_makes_what_the_set_up_programs_need(env):
    ws, model, name = env
    r = ArgsFake(ws, name)
    go(env, r, only=["sarah"])
    assert _sarah_run(r.args["sarah"]) == ["check", "spheno", "calchep"]     # no MadGraph set up
    assert pipeline.sarah_outputs({"sarah"}, {}, ws) == ["check", "spheno", "calchep"]
    ws.madgraph = ws.root / "mg"
    assert pipeline.sarah_outputs({"sarah"}, {}, ws) == ["check", "spheno", "ufo", "calchep"]
    assert pipeline.sarah_outputs({"sarah", "spheno"}, {}, ws, has_dm=False) == ["check", "spheno"]


def test_runs_recorded_before_made_every_output(env):
    ws, model, name = env
    go(env, Fake(ws, name))
    sf = ws.results(name, "all").parent / "all_state.json"
    st = json.loads(sf.read_text(encoding="utf-8"))
    del st["sarah"]["outputs"]                                       # a record of an older HEPmate
    sf.write_text(json.dumps(st), encoding="utf-8")
    r = ArgsFake(ws, name)
    go(env, r, options={"madgraph": "p p > etr etp"})
    assert "sarah" not in r.calls


def test_no_calchep_without_dark_matter(tmp_path):
    ws = Workspace(tmp_path, tmp_path / "S", tmp_path / "P", "wolframscript", micromegas=tmp_path / "mo")
    zb = ROOT / "tests" / "data" / "models" / "zee_babu.yaml"
    model = load_model(str(zb))
    r = ArgsFake(ws, model_name(model))
    s = pipeline.run(str(zb), ws, model, {}, runner=r, cheap=lambda st: (True, "ok"), log=lambda row: None,
                     only=["sarah", "micromegas"])
    assert _sarah_run(r.args["sarah"]) == ["check"]
    row = next(x for x in s["stages"] if x["stage"] == "micromegas")
    assert row["status"] == "skipped" and "--run calchep --yes" in row["detail"]
