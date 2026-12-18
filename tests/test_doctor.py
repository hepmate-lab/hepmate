"""doctor, selftest and the --json output of the subcommands (no real programs involved)."""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hepmate import doctor, selftest
from hepmate.workspace import Workspace, load_workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


def cli(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-m", "hepmate", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def fake_wolframscript(path):
    path.write_text("#!/bin/sh\necho '13.2.0 for Linux x86 (64-bit) (December 2, 2022)'\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


@pytest.fixture
def ws_root(tmp_path):
    """A workspace folder with fake SARAH, SPheno, Matchete and DsixTools copies."""
    t = tmp_path / "tools"
    (t / "SARAH").mkdir(parents=True)
    (t / "SARAH" / "SARAH.m").write_text('SA`Version = "4.15.2";\n', encoding="utf-8")
    (t / "SPheno" / "src").mkdir(parents=True)
    (t / "SPheno" / "src" / "SPheno4.f90").write_text("! main program, version 3.0beta\n", encoding="utf-8")
    (t / "SPheno" / "src" / "Control.F90").write_text(' Character(len=8), Save :: version="v4.0.5"\n', encoding="utf-8")
    (t / "Matchete" / "Kernel").mkdir(parents=True)
    (t / "Matchete" / "version").write_text("0.6.1", encoding="utf-8")                   # no trailing newline, as in the real copy
    (t / "Matchete" / "PacletInfo.wl").write_text('<|"Name" -> "Matchete", "Version" -> "0.3.0"|>\n', encoding="utf-8")   # stale
    (t / "DsixTools").mkdir()
    (t / "DsixTools" / "DsixTools.m").write_text("(* package *)\n", encoding="utf-8")
    (t / "DsixTools" / "PacletInfo.m").write_text('Paclet[Name -> "DsixTools", Version -> "2.0"]\n', encoding="utf-8")
    (t / "micromegas" / "include").mkdir(parents=True)
    (t / "micromegas" / "history").write_text("8. Version 5.3.36  05.08.2022\n", encoding="utf-8")
    (t / "micromegas" / "CalcHEP_src" / "bin").mkdir(parents=True)          # CalcHEP compiled
    (t / "micromegas" / "CalcHEP_src" / "bin" / "s_calchep").write_text("#!/bin/sh\n", encoding="utf-8")
    (t / "micromegas" / "CalcHEP_src" / "bin" / "s_calchep").chmod(0o755)
    wl = fake_wolframscript(tmp_path / "wolframscript")
    cfg = {"sarah": "tools/SARAH", "spheno": "tools/SPheno", "wolframscript": str(wl),
           "matchete": "tools/Matchete", "dsixtools": "tools/DsixTools",
           "micromegas": "tools/micromegas", "copied_from": {"micromegas": "/x/micromegas_5.3.41"}}
    (tmp_path / "workspace.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return tmp_path


def by_name(results):
    return {r["name"]: r for r in results}


def test_version_probes(tmp_path):
    f = tmp_path / "v"
    f.write_text("blah\nversion = 3.4.2\n", encoding="utf-8")
    assert doctor.grep_version(f, [r"version\s*=\s*(\S+)"]) == "3.4.2"
    assert doctor.grep_version(tmp_path / "nope", [r"(x)"]) == ""
    assert doctor.dir_version(Path("/a/micromegas_5.3.41")) == "5.3.41"
    assert doctor.dir_version(Path("/a/MG5_aMC_v3_4_2")) == "3.4.2"
    assert doctor.dir_version(Path("/a/Matchete")) == ""


@pytest.mark.posix_shell
def test_collect_reads_versions(ws_root):
    r = by_name(doctor.collect(load_workspace(ws_root)))
    assert r["Mathematica / wolframscript"]["status"] == "ok" and r["Mathematica / wolframscript"]["version"] == "13.2.0"
    assert (r["SARAH"]["status"], r["SARAH"]["version"]) == ("ok", "4.15.2")
    assert (r["SPheno"]["status"], r["SPheno"]["version"]) == ("ok", "4.0.5")
    assert (r["Matchete"]["status"], r["Matchete"]["version"]) == ("ok", "0.6.1")
    assert (r["DsixTools"]["status"], r["DsixTools"]["version"]) == ("ok", "2.0")
    assert (r["micrOMEGAs"]["status"], r["micrOMEGAs"]["version"]) == ("ok", "5.3.41")   # folder name beats 'history'
    assert r["MadGraph5_aMC@NLO"]["status"] == "unconfigured" and r["flavio + wilson"]["status"] == "unconfigured"
    assert doctor.worst(list(r.values())) == 0


@pytest.mark.posix_shell
def test_collect_flags_broken_tools(ws_root):
    (ws_root / "tools" / "Matchete" / "Kernel").rmdir()
    ws = load_workspace(ws_root)
    ws.flavio_python = "/nonexistent/python"
    r = by_name(doctor.collect(ws, deep=False))
    assert r["Matchete"]["status"] == "missing" and "Kernel" in r["Matchete"]["detail"]
    assert r["flavio + wilson"]["status"] == "missing"
    assert doctor.worst(list(r.values())) == 1


def _fake_python(path, versions):
    path.write_text("#!/bin/sh\necho '" + json.dumps(versions) + "'\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@pytest.mark.posix_shell
def test_flavio_python_versions(ws_root):
    ws = load_workspace(ws_root)
    ws.flavio_python = _fake_python(ws_root / "py1", {"flavio": "2.7.1", "wilson": "2.5.2", "smelli": "2.4.3"})
    r = by_name(doctor.collect(ws, deep=False))
    assert (r["flavio + wilson"]["status"], r["flavio + wilson"]["version"]) == ("ok", "flavio 2.7.1, wilson 2.5.2")
    assert (r["smelli"]["status"], r["smelli"]["version"]) == ("ok", "2.4.3")
    ws.flavio_python = _fake_python(ws_root / "py2", {"flavio": "2.7.1", "wilson": None, "smelli": None})
    r = by_name(doctor.collect(ws, deep=False))
    assert r["flavio + wilson"]["status"] == "missing" and r["smelli"]["status"] == "unconfigured"


@pytest.mark.posix_shell
def test_doctor_cli_saves_versions(ws_root):
    p = cli("doctor", "--workspace", str(ws_root), "--json")
    out = json.loads(p.stdout)
    assert p.returncode == 0 and out["ok"] and out["workspace"] == str(ws_root)
    cfg = yaml.safe_load((ws_root / "workspace.yaml").read_text(encoding="utf-8"))
    assert cfg["versions"]["Matchete"] == "0.6.1" and cfg["versions"]["SARAH"] == "4.15.2" and "versions_checked" in cfg
    # the workspace still loads, and --no-save leaves the file alone
    load_workspace(ws_root)
    before = (ws_root / "workspace.yaml").read_text(encoding="utf-8")
    cli("doctor", "--workspace", str(ws_root), "--no-save")
    assert (ws_root / "workspace.yaml").read_text(encoding="utf-8") == before
    p = cli("doctor", "--workspace", str(ws_root))
    assert "Matchete" in p.stdout and "0.6.1" in p.stdout


# ------------------------------------------------------------------ selftest
def test_selftest_quick():
    r = selftest.quick()
    assert len(r) == 4 and all(x["status"] == "ok" for x in r), r
    p = cli("selftest", "--json")
    out = json.loads(p.stdout)
    assert p.returncode == 0 and out["ok"] and out["level"] == "quick"


def test_compare_values():
    assert selftest.compare_values("x", 1.01, 1.0, 0.03)["status"] == "ok"
    r = selftest.compare_values("x", [1.0, 2.2], [1.0, 2.0], 0.03)
    assert r["status"] == "fail" and "10.0 %" in r["detail"]
    assert selftest.compare_values("x", [1.0], [1.0, 2.0], 0.03)["status"] == "fail"


def _fake_runner(ws_root, scale=1.0, fail=None):
    ref = json.loads(selftest.REFERENCE.read_text(encoding="utf-8"))

    def runner(args):
        step = args[0]
        out = Path(ws_root) / "results" / selftest.TEST_NAME / step
        out.mkdir(parents=True, exist_ok=True)
        if step == "matchete":
            s = {"weinberg_singular_eV": [v * scale for v in ref["matchete"]["weinberg_singular_eV"]]}
        elif step == "dsixtools":
            s = {k: ([v * scale for v in x] if isinstance(x, list) else x * scale)
                 for k, x in ref["dsixtools"].items()}
        elif step == "smelli":
            s = {"delta_log_likelihood": {k: v * scale for k, v in ref["smelli"]["delta_log_likelihood"].items()}}
        else:
            s = {"values": {k: v * scale for k, v in ref["flavio"].items()}}
        (out / "summary.json").write_text(json.dumps(s), encoding="utf-8")
        return subprocess.CompletedProcess(args, 1 if step == fail else 0, "", "boom" if step == fail else "")
    return runner


@pytest.mark.posix_shell
def test_selftest_full_passes_and_detects_changes(ws_root):
    ws = load_workspace(ws_root)
    ws.flavio_python = "/usr/bin/python3"
    ok = selftest.full(ws, runner=_fake_runner(ws_root))
    assert ok and all(x["status"] == "ok" for x in ok), ok
    assert any("flavio: BR(mu->egamma)" == x["name"] for x in ok)
    bad = selftest.full(ws, runner=_fake_runner(ws_root, scale=1.1))
    assert selftest.worst(bad) == 1 and all(x["status"] == "fail" for x in bad)
    assert selftest.worst(selftest.full(ws, runner=_fake_runner(ws_root, fail="dsixtools"))) == 1


@pytest.mark.posix_shell
def test_selftest_full_with_smelli(ws_root):
    ws = load_workspace(ws_root)
    ws.flavio_python = "/usr/bin/python3"
    r = selftest.full(ws, runner=_fake_runner(ws_root), with_smelli=True)
    assert [x["name"] for x in r if x["name"].startswith("smelli")] == ["smelli: Δ log L global", "smelli: Δ log L lfv"]
    assert all(x["status"] == "ok" for x in r)
    bad = selftest.full(ws, runner=_fake_runner(ws_root, scale=1.2), with_smelli=True)
    assert all(x["status"] == "fail" for x in bad if x["name"].startswith("smelli"))
    assert not any(x["name"].startswith("smelli") for x in selftest.full(ws, runner=_fake_runner(ws_root)))


@pytest.mark.posix_shell
def test_selftest_full_skips_unconfigured(ws_root):
    ws = load_workspace(ws_root)                       # no flavio python
    r = selftest.full(ws, runner=_fake_runner(ws_root))
    assert r[-1]["name"] == "flavio" and r[-1]["status"] == "skip"
    assert selftest.worst(r) == 0
    r = selftest.full(None)
    assert r[0]["status"] == "skip"


@pytest.mark.posix_shell
def test_selftest_uses_its_own_model_name(ws_root):
    ws = load_workspace(ws_root)
    spec = selftest._selftest_spec(ws)
    assert spec.parent == ws_root / "results" / "_selftest"
    from hepmate import load_model
    from hepmate.sarah_gen import model_name
    assert model_name(load_model(str(spec))) == selftest.TEST_NAME


# ------------------------------------------------------------------ --json of the steps
@pytest.mark.posix_shell
def test_json_for_a_step(ws_root):
    p = cli("matchete", str(SCOTO), "--workspace", str(ws_root), "--json")
    out = json.loads(p.stdout)                         # stdout is only the JSON object
    assert out["step"] == "matchete" and out["returncode"] == p.returncode != 0
    assert out["summary"] is None and out["results"]


@pytest.mark.posix_shell
def test_json_for_old_alias(ws_root):
    p = cli("eft", str(SCOTO), "--workspace", str(ws_root), "--json")
    assert json.loads(p.stdout)["step"] == "matchete"


@pytest.mark.parametrize("sub", ["potential", "rge"])
def test_json_for_analysis_commands(sub):
    p = cli(sub, str(SCOTO), "--json")
    assert isinstance(json.loads(p.stdout), dict)


@pytest.mark.posix_shell
def test_micromegas_without_calchep_is_broken(ws_root):
    """Beta test, 7 Dec 2026: the build of CalcHEP failed (GCC 15) and doctor still said ok."""
    (ws_root / "tools" / "micromegas" / "CalcHEP_src" / "bin" / "s_calchep").unlink()
    r = by_name(doctor.collect(load_workspace(ws_root), deep=False))
    assert r["micrOMEGAs"]["status"] == "missing" and "s_calchep" in r["micrOMEGAs"]["detail"]


@pytest.mark.posix_shell
def test_higgstools_needs_its_compiled_part(tmp_path):
    """Beta test, 7 Dec 2026: the wheel had no Higgs._Higgs; the metadata said 1.3.0 and doctor said ok."""
    good = _fake_python(tmp_path / "good", {})
    bad = tmp_path / "bad"
    bad.write_text("#!/bin/sh\necho \"ModuleNotFoundError: No module named 'Higgs._Higgs'\" >&2\nexit 1\n",
                   encoding="utf-8")
    bad.chmod(0o755)
    assert doctor.higgstools_import_problem(good) is None
    assert doctor.higgstools_import_problem(str(bad)) == "ModuleNotFoundError: No module named 'Higgs._Higgs'"


def test_doctor_shows_operating_system_and_gradio(monkeypatch):
    """The rows asked for the table of supported versions (docs/install.md): the operating system, and Gradio read
    from the package metadata (never imported), with a warning outside Gradio 6."""
    from importlib import metadata
    r = by_name(doctor.collect(None, deep=False))
    assert r["OS"]["status"] == "ok" and r["OS"]["version"]
    assert r["Gradio"]["status"] in ("ok", "unconfigured", "warning")
    monkeypatch.setattr(metadata, "version", lambda name: "5.9.1")
    row = doctor.gradio_row()
    assert row["status"] == "warning" and row["version"] == "5.9.1"

    def missing(name):
        raise metadata.PackageNotFoundError(name)
    monkeypatch.setattr(metadata, "version", missing)
    assert doctor.gradio_row()["status"] == "unconfigured"


def test_doctor_text_says_nothing_about_fixed_limitations(monkeypatch, capsys):
    """A limitation that the installed program no longer has is only in the JSON (decision of 13 Dec 2026)."""
    from hepmate import __main__ as cli
    from hepmate import limitations as lim
    monkeypatch.setattr(lim, "fixed", lambda programs: [("dsixtools.chl1_matching", "fixed in the copy")])
    cli.main(["doctor", "--quick", "--lang", "en"])
    assert "no longer applies" not in capsys.readouterr().out
    cli.main(["doctor", "--quick", "--json", "--lang", "en"])
    out = json.loads(capsys.readouterr().out)
    assert out["limitations_fixed"] == [{"id": "dsixtools.chl1_matching", "reason": "fixed in the copy"}]
