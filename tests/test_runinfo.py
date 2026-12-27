"""What each stage ran on and the status of the chain (``hepmate.runinfo``, ``hepmate status``): fingerprints per part
of the YAML, records written by the dispatcher whatever started the command, outdated stages and their commands. The
SPheno build and runs use a fake SPheno (a shell script) and ``make``; SARAH, Matchete, flavio and smelli are recorded
directly with ``begin``/``note``, as their steps do."""
import json
import os
import shutil
import stat
import time
from pathlib import Path

import pytest

import hepmate.__main__ as hm
from hepmate import i18n, runinfo
from hepmate.workspace import Workspace

REPO = Path(__file__).resolve().parents[1]
SCOTO = REPO / "examples" / "scotogenic.yaml"
NAME = "ScotogenicHM"
TEMPLATE = "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\nBlock SPhenoInput\n 50 1 # phases\n"
FAKE_BIN = """#!/bin/sh
cp "$1" "$2.in"
printf 'Block MASS\\n 25 1.25E+02 # hh\\n 1001 2.00E+02 # etR\\n 1012 3.45E+02 # Chi_1\\n' > "$2"
"""


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setenv("HEPMATE_LANG", "en")          # main() resolves the language again (another test may set it)
    i18n.set_language("en")
    yield
    runinfo.end()


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """A work folder with SARAH's SPheno output (fake), a SPheno tree whose Makefile installs a fake binary, and
    models/scoto.yaml; the commands run from it."""
    root = tmp_path / "work"
    out = root / "tools" / "SARAH" / "Output" / NAME / "EWSB" / "SPheno"
    (out / "Input_Files").mkdir(parents=True)
    (out / "Input_Files" / f"LesHouches.in.{NAME}").write_text(TEMPLATE, encoding="utf-8")
    (out / "SPheno_stuff.f90").write_text("! fake source\n", encoding="utf-8")
    spheno = root / "tools" / "SPheno"
    spheno.mkdir(parents=True)
    fake = tmp_path / "fake_spheno.sh"
    fake.write_text(FAKE_BIN, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (spheno / "Makefile").write_text(f"all:\n\t@mkdir -p bin\n\t@cp {fake} bin/SPheno$(Model)\n", encoding="utf-8")
    (root / "models").mkdir()
    (root / "workspace.yaml").write_text("sarah: tools/SARAH\nspheno: tools/SPheno\n", encoding="utf-8")
    (root / "models" / "scoto.yaml").write_text(SCOTO.read_text(encoding="utf-8"), encoding="utf-8")
    w = Workspace(root, root / "tools" / "SARAH", spheno, "wolframscript")
    monkeypatch.setattr(hm, "_workspace", lambda a: w)
    monkeypatch.chdir(root)
    return w


def spec(w):
    return w.root / "models" / "scoto.yaml"


def edit(w, old, new):
    f = spec(w)
    text = f.read_text(encoding="utf-8")
    assert old in text, old
    f.write_text(text.replace(old, new, 1), encoding="utf-8")
    later = time.time() + 2                       # the file is newer than anything made before
    os.utime(f, (later, later))


def rows(w):
    return {r["key"]: r for r in runinfo.status(w, spec(w))["rows"]}


def simulate(w, key, ok=True, command="sarah", args=("--run", "spheno")):
    """A step run as the dispatcher and the steps record it (for programs the sandbox does not have)."""
    runinfo.begin(command, [str(spec(w)), *args])
    rec = runinfo.note(w.root / "results" / NAME, key, ok)
    runinfo.end()
    return rec


# ------------------------------------------------------------------ fingerprints
def test_fingerprints_follow_what_each_stage_reads():
    base = runinfo.sections(SCOTO.read_text(encoding="utf-8"))
    assert base["eft_point"] == "tev" and {"point:base", "point:tev"} <= set(base)
    text = SCOTO.read_text(encoding="utf-8")

    def changed(old, new):
        assert old in text, old
        now = runinfo.sections(text.replace(old, new, 1))
        return sorted(k for k in base if base[k] != now.get(k))

    assert changed("  lambda5: 1.0e-10", "  lambda5: 2.0e-10") == ["point:base", "report"]
    assert changed("  lambda5: 1.0e-10", "  lambda5: 1.0e-10   # a comment") == []
    assert changed("  lambda5: 1.0e-10", "  lambda5: 1e-10") == ["report"]      # a string for YAML, the same value
    assert changed("    lambda5: 1.0e-9", "    lambda5: 2.0e-9") == ["point:tev", "report"]
    assert changed("name: ", "name: Renamed ") == ["definition", "report"]
    assert "spheno_input" in changed("    input:", "    mass_splittings: []\n    input:")


# ------------------------------------------------------------------ records and the status
@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_spheno_build_and_runs_and_what_outdates_them(ws, capsys):
    assert rows(ws)["spheno"]["state"] == runinfo.MISSING
    simulate(ws, "sarah:spheno")
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run"]) == 0
    assert hm.main(["spheno", "models/scoto.yaml", "--run", "--point", "tev", "--json"]) == 0   # the assistant's way
    capsys.readouterr()
    led = runinfo.read_ledger(ws.root / "results" / NAME)
    assert led["spheno:build"]["source"] == led["sarah:spheno"]["run_id"]
    assert led["spheno"]["upstream"] == {"spheno:build": led["sarah:spheno"]["run_id"]}
    assert led["spheno_tev"]["args"] == ["--run", "--point", "tev"] and led["spheno"]["spec"] == "models/scoto.yaml"
    r = rows(ws)
    assert all(r[k]["state"] == runinfo.OK for k in ("sarah:spheno", "spheno:build", "spheno", "spheno_tev"))
    assert r["spheno_matchete"]["state"] == runinfo.MISSING and r["spheno_tev"]["point"] == "tev"

    edit(ws, "  lambda5: 1.0e-10", "  lambda5: 2.0e-10")           # the base point only
    r = rows(ws)
    assert r["spheno"]["state"] == runinfo.OUTDATED and r["spheno"]["reasons"] == [
        "the values of point base (parameters: / points:) changed"]
    assert r["spheno_tev"]["state"] == r["sarah:spheno"]["state"] == runinfo.OK
    assert r["spheno"]["command"] == ["spheno", "models/scoto.yaml", "--build", "--run"]     # replayed
    edit(ws, "  lambda5: 2.0e-10", "  lambda5: 1.0e-10   # back, with a comment")
    assert rows(ws)["spheno"]["state"] == runinfo.OK

    simulate(ws, "sarah:spheno")                                    # SARAH wrote new SPheno code
    r = rows(ws)
    assert r["spheno:build"]["state"] == runinfo.OUTDATED
    assert r["spheno:build"]["reasons"] == ["SARAH → SPheno code was run again after it"]
    assert r["spheno"]["reasons"] == ["SPheno (compilation) is outdated"]
    assert r["spheno_tev"]["command"] == ["spheno", "models/scoto.yaml", "--build", "--run", "--point", "tev"]
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run"]) == 0
    r = rows(ws)
    assert r["spheno"]["state"] == runinfo.OK and r["spheno_tev"]["state"] == runinfo.OUTDATED
    assert r["spheno_tev"]["reasons"] == ["SPheno (compilation) was run again after it"]
    assert r["spheno_tev"]["command"] == ["spheno", "models/scoto.yaml", "--run", "--point", "tev"]
    # compiling the same SARAH code again does not outdate the runs
    assert hm.main(["spheno", "models/scoto.yaml", "--build"]) == 0
    assert rows(ws)["spheno"]["state"] == runinfo.OK


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_a_new_version_of_a_program_outdates_its_stages(ws, capsys):
    """Step D3: the records keep the versions of the programs; another version now outdates the stage and the
    stages after it (hepmate get ... --force with a new version)."""
    control = ws.root / "tools" / "SPheno" / "src" / "Control.F90"
    control.parent.mkdir()
    control.write_text(' character(len=8) :: version="v4.0.5"\n', encoding="utf-8")
    simulate(ws, "sarah:spheno")
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run"]) == 0
    capsys.readouterr()
    led = runinfo.read_ledger(ws.root / "results" / NAME)
    assert led["spheno:build"]["versions"] == led["spheno"]["versions"] == {"SPheno": "4.0.5"}
    assert "versions" not in led["sarah:spheno"]                    # SARAH is not set up in this folder
    assert rows(ws)["spheno"]["state"] == runinfo.OK
    control.write_text(' character(len=8) :: version="v4.0.6"\n', encoding="utf-8")
    r = rows(ws)
    assert r["spheno:build"]["state"] == runinfo.OUTDATED
    assert r["spheno:build"]["reasons"] == ["SPheno changed from 4.0.5 to 4.0.6"]
    assert "SPheno changed from 4.0.5 to 4.0.6" in r["spheno"]["reasons"]
    assert "SPheno (compilation) is outdated" in r["spheno"]["reasons"]
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run"]) == 0
    capsys.readouterr()
    assert rows(ws)["spheno"]["state"] == runinfo.OK
    ledger = ws.root / "results" / NAME / "runs.json"
    led = json.loads(ledger.read_text(encoding="utf-8"))
    led["spheno"].pop("versions")                                  # a record from before D3: not judged by them
    ledger.write_text(json.dumps(led), encoding="utf-8")
    control.write_text(' character(len=8) :: version="v4.0.7"\n', encoding="utf-8")
    r = rows(ws)
    assert r["spheno:build"]["reasons"] == ["SPheno changed from 4.0.6 to 4.0.7"]
    assert not any("changed from" in x for x in r["spheno"]["reasons"])


@pytest.mark.posix_shell
def test_definition_input_failures_and_deleted_results(ws):
    simulate(ws, "sarah:spheno")
    simulate(ws, "sarah:ufo", ok=False)
    edit(ws, "    input:", "    mass_splittings: []\n    input:")      # sarah.spheno: read by SPheno, not SARAH
    r = rows(ws)
    assert r["sarah:spheno"]["state"] == runinfo.OK and r["sarah:ufo"]["state"] == runinfo.MISSING
    (ws.sarah / "Output" / NAME / "EWSB" / "UFO").mkdir()
    assert rows(ws)["sarah:ufo"]["state"] == runinfo.FAILED
    edit(ws, "name: ", "name: Renamed ")
    r = rows(ws)
    assert r["sarah:spheno"]["state"] == runinfo.OUTDATED
    assert r["sarah:spheno"]["reasons"] == ["the model (fields, Lagrangian, sarah: options) changed"]
    assert r["sarah:spheno"]["command"] == ["sarah", "models/scoto.yaml", "--run", "spheno"]
    shutil.rmtree(ws.sarah / "Output")
    r = rows(ws)
    assert r["sarah:spheno"]["state"] == runinfo.MISSING
    assert r["sarah:spheno"]["reasons"] == ["its results are no longer there (hepmate clean?)"]


@pytest.mark.posix_shell
def test_eft_chain_named_points_and_unavailable_programs(ws):
    d = ws.root / "results" / NAME
    for k in ("matchete", "flavio", "smelli", "matchete_base", "smelli_base"):
        (d / k).mkdir(parents=True, exist_ok=True)
        simulate(ws, k, command=k.split("_")[0], args=("--points", "base") if k.endswith("_base") else ())
    ws.matchete = ws.root / "tools" / "Matchete"
    ws.flavio_python = "python3"
    r = rows(ws)
    assert all(r[k]["state"] == runinfo.OK for k in ("matchete", "flavio", "smelli", "matchete_base", "smelli_base"))
    assert r["matchete"]["point"] == "tev" and r["smelli_base"]["point"] == "base"
    assert r["dsixtools"]["state"] == runinfo.UNAVAILABLE and r["dsixtools"]["command"] is None
    assert r["smelli_base"]["command"] == ["smelli", "models/scoto.yaml", "--points", "base"]
    assert r["flavio"]["command"] == ["flavio", "models/scoto.yaml"]
    simulate(ws, "matchete", command="matchete", args=())          # Matchete again at the EFT point
    r = rows(ws)
    assert r["flavio"]["reasons"] == ["Matchete was run again after it"] and r["smelli_base"]["state"] == runinfo.OK
    edit(ws, "    lambda5: 1.0e-9", "    lambda5: 3.0e-9")            # the tev point: the EFT chain
    r = rows(ws)
    assert r["matchete"]["reasons"] == ["the values of point tev (parameters: / points:) changed"]
    assert r["smelli"]["reasons"] == ["Matchete is outdated"] and r["matchete_base"]["state"] == runinfo.OK
    edit(ws, "  point: tev", "  point: base")                        # the EFT chain moves to the base point
    r = rows(ws)
    assert "the point of the EFT chain (tev → base) changed" in r["matchete"]["reasons"]


@pytest.mark.posix_shell
def test_results_without_a_record(ws):
    (ws.root / "results" / NAME / "spheno").mkdir(parents=True)
    (ws.root / "results" / NAME / "spheno" / "summary.json").write_text("{}", encoding="utf-8")
    old = time.time() - 100
    os.utime(ws.root / "results" / NAME / "spheno" / "summary.json", (old, old))
    os.utime(ws.root / "results" / NAME / "spheno", (old, old))
    r = rows(ws)["spheno"]
    assert r["state"] == runinfo.UNRECORDED and r["reasons"] == [
        "run before HEPmate recorded what each stage used", "the YAML was changed after it: probably outdated"]


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_custom_runs_and_commands_that_need_a_confirmation(ws, capsys):
    simulate(ws, "sarah:spheno")
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run", "--set", "MINPAR.5=1e-9"]) == 0
    capsys.readouterr()
    r = rows(ws)["spheno"]
    assert r["state"] == runinfo.OK and r["notes"] == ["run with --set MINPAR.5=1e-9"]
    assert r["command"] == ["spheno", "models/scoto.yaml", "--build", "--run", "--set", "MINPAR.5=1e-9"]
    assert hm.main(["spheno", "models/scoto.yaml", "--run", "--force"]) == 0
    assert rows(ws)["spheno"]["command"] == ["spheno", "models/scoto.yaml", "--run"]   # no --force from a button


@pytest.mark.posix_shell
def test_reports_and_the_status_command(ws, capsys):
    d = f"results/{NAME}/report"
    rc = hm.main(["models/scoto.yaml", "--out", f"{d}/report.md", "--tex", f"{d}/report.tex", "--paper",
                  f"{d}/paper.tex"])
    assert rc == 0 and (ws.root / d / "paper.tex").is_file()
    hm.main(["models/scoto.yaml", "--out", "elsewhere.md"])            # not the reports folder: no record
    capsys.readouterr()
    assert rows(ws)["report"]["state"] == runinfo.OK
    edit(ws, "  lambda5: 1.0e-10", "  lambda5: 2.0e-10")
    assert rows(ws)["report"]["state"] == runinfo.OUTDATED
    assert hm.main(["status", "models/scoto.yaml", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    rep = next(r for r in out["rows"] if r["key"] == "report")
    assert out["model"] == NAME and rep["state_text"] == "outdated"
    assert rep["command"] == (f"hepmate models/scoto.yaml --out {d}/report.md --tex {d}/report.tex "
                              f"--paper {d}/paper.tex")
    assert hm.main(["status", "models/scoto.yaml"]) == 0
    text = capsys.readouterr().out
    assert text.startswith(f"hepmate status · {NAME}") and "⚠ Reports" in text and "→ hepmate models/scoto.yaml" in text


@pytest.mark.posix_shell
def test_a_record_that_cannot_be_written_never_breaks_a_run(ws, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder", encoding="utf-8")
    runinfo.begin("spheno", [str(spec(ws))])
    assert runinfo.note(blocked / "results" / NAME, "spheno", True) is None
    runinfo.end()
    assert runinfo.note(ws.root / "results" / NAME, "spheno", True) is None       # outside a command


@pytest.mark.posix_shell
def test_status_is_a_command_of_the_assistant(ws):
    from hepmate.agent.tools import Context, Toolbox
    tb = Toolbox(ws.root)
    r = tb.call("hepmate", {"command": "status", "args": ["models/scoto.yaml"]}, Context())
    assert "error" not in r, r
    tb.close()


def test_micromegas_at_a_named_point_is_a_stage_of_its_own():
    from hepmate import runinfo as ri
    assert ri.needs("micromegas_tev", "tev") == ([], ["sarah:calchep", "spheno_tev"])
    assert ri.needs("micromegas_matchete", "tev") == ([], ["sarah:calchep", "spheno_matchete"])
    assert ri.point_of("micromegas_tev", "base") == "tev" and ri.point_of("micromegas_matchete", "tev") == "tev"
    assert ri.default_command("micromegas_tev", "m.yaml", "M", "base") == ["micromegas", "m.yaml", "--point", "tev"]
    assert ri.default_command("micromegas_matchete", "m.yaml", "M", "tev") == ["micromegas", "m.yaml",
                                                                                "--matchete-point"]
    assert ri._order("micromegas") < ri._order("micromegas_tev") < ri._order("higgstools")
    assert ri.label("micromegas_tev") == "micrOMEGAs"


def test_status_knows_the_salts_of_the_stages(ws, monkeypatch):
    """A change of what a stage computes (``STAGE_SALT``, ``HASH_SALT``) outdates it in ``status`` as in ``all``: by the
    salt the record keeps, or, for a record written before records kept it, by its date (``SALT_SINCE``)."""
    from hepmate import pipeline
    for k in ("micromegas", "matchete", "dsixtools"):
        (ws.root / "results" / NAME / k).mkdir(parents=True, exist_ok=True)
    simulate(ws, "micromegas", command="micromegas", args=())
    simulate(ws, "matchete", command="matchete", args=())
    simulate(ws, "dsixtools", command="dsixtools", args=())
    led = runinfo.read_ledger(ws.root / "results" / NAME)
    assert led["micromegas"]["salt"] == pipeline.stage_salt("micromegas") == pipeline.HASH_SALT + "." + \
        pipeline.STAGE_SALT["micromegas"]
    r = rows(ws)
    assert r["micromegas"]["state"] == r["matchete"]["state"] == r["dsixtools"]["state"] == runinfo.OK
    monkeypatch.setitem(pipeline.STAGE_SALT, "matchete", "99")
    r = rows(ws)
    assert r["matchete"]["state"] == runinfo.OUTDATED
    assert r["matchete"]["reasons"] == ["HEPmate changed what this stage computes"]
    assert r["dsixtools"]["state"] == runinfo.OUTDATED and r["dsixtools"]["reasons"] == ["Matchete is outdated"]
    assert r["micromegas"]["state"] == runinfo.OK
    monkeypatch.setitem(pipeline.STAGE_SALT, "matchete", "2")
    # a record from before the salt was recorded: judged by its date
    ledger = ws.root / "results" / NAME / "runs.json"
    data = json.loads(ledger.read_text(encoding="utf-8"))
    data["micromegas"].pop("salt")
    data["micromegas"]["finished"] = "2026-12-15T12:00:00"          # before micromegas salt 3 (14:48 that day)
    ledger.write_text(json.dumps(data), encoding="utf-8")
    r = rows(ws)
    assert r["micromegas"]["state"] == runinfo.OUTDATED
    assert "HEPmate changed what this stage computes" in r["micromegas"]["reasons"]
    data["micromegas"]["finished"] = "2026-12-15T15:00:00"
    ledger.write_text(json.dumps(data), encoding="utf-8")
    assert rows(ws)["micromegas"]["state"] == runinfo.OK


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_status_outdates_the_sarah_output_of_version_1_0_0(ws):
    """Its records have the salt "5." (none for ``sarah``), so SARAH and what reads its files are outdated."""
    simulate(ws, "sarah:spheno")
    assert hm.main(["spheno", "models/scoto.yaml", "--build", "--run"]) == 0
    r = rows(ws)
    assert all(r[k]["state"] == runinfo.OK for k in ("sarah:spheno", "spheno:build", "spheno"))
    ledger = ws.root / "results" / NAME / "runs.json"
    data = json.loads(ledger.read_text(encoding="utf-8"))
    data["sarah:spheno"]["salt"] = "5."
    ledger.write_text(json.dumps(data), encoding="utf-8")
    r = rows(ws)
    assert all(r[k]["state"] == runinfo.OUTDATED for k in ("sarah:spheno", "spheno:build", "spheno"))
    assert "HEPmate changed what this stage computes" in r["sarah:spheno"]["reasons"]


def test_salt_since_follows_the_salts():
    """Whoever bumps a salt updates SALT_SINCE (the date its value came in), and ``all`` hashes the same salts."""
    from hepmate import pipeline
    assert pipeline.SALT_SINCE[""][0] == pipeline.HASH_SALT
    assert {k for k in pipeline.SALT_SINCE if k} == set(pipeline.STAGE_SALT)
    for k, v in pipeline.STAGE_SALT.items():
        assert pipeline.SALT_SINCE[k][0] == v
    st = pipeline.BY_NAME["micromegas"]
    h1 = pipeline.stage_hash(st, "x", {}, {n: "h" for n in st.needs})
    old = pipeline.STAGE_SALT["micromegas"]
    pipeline.STAGE_SALT["micromegas"] = old + "x"
    try:
        h2 = pipeline.stage_hash(st, "x", {}, {n: "h" for n in st.needs})
        assert h1 != h2 and not pipeline.salt_current("micromegas", {"salt": pipeline.HASH_SALT + "." + old})
    finally:
        pipeline.STAGE_SALT["micromegas"] = old
