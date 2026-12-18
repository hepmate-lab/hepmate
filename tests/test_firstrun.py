"""The guided first run of hepmate ui (step D1): detection of installations, the doctor's `fix`, the example models,
and the guide's handlers in the Gradio app (programs added with `hepmate init` as a job, a local
language model saved, the guide left for the app). No real program and no network: fake folders and a fake server."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_fakes import FakeLLM
from hepmate.agent import config as cfg
from hepmate.agent import firstrun

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def english():
    from hepmate import i18n
    i18n.set_language("en")


@pytest.fixture
def confdir(tmp_path, monkeypatch):
    d = tmp_path / "config"
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(d))
    monkeypatch.setitem(sys.modules, "keyring", None)
    return d


@pytest.fixture
def work(tmp_path):
    from hepmate.workspace import create_workspace
    w = tmp_path / "work"
    create_workspace(w)
    return w


def fake_home(home):
    """A home folder with SARAH four levels down, SPheno, an incomplete micrOMEGAs, an old copy, a hidden copy, a
    Matchete in Mathematica's Applications, wolframscript and mg5_aMC on a PATH and a Python with flavio."""
    sarah = home / "archive" / "work" / "codes" / "SARAH-4.15.1"
    sarah.mkdir(parents=True)
    (sarah / "SARAH.m").write_text('SA`Version = "4.15.1";\n', encoding="utf-8")
    old = home / "archive" / "SARAH.old-20260101"
    old.mkdir(parents=True)
    (old / "SARAH.m").write_text("", encoding="utf-8")
    hidden = home / ".cache" / "SARAH"
    hidden.mkdir(parents=True)
    (hidden / "SARAH.m").write_text("", encoding="utf-8")
    sp = home / "codes" / "SPheno-4.0.5"
    (sp / "src").mkdir(parents=True)
    (sp / "Makefile").write_text("all:\n", encoding="utf-8")
    (home / "codes" / "micromegas_6.0").mkdir()                       # no include/: not an installation
    mt = home / ".Mathematica" / "Applications" / "Matchete"
    (mt / "Kernel").mkdir(parents=True)
    bin_ = home / "bin"
    bin_.mkdir()
    ws = bin_ / "wolframscript"
    ws.write_text("#!/bin/sh\necho 13.2.0\n", encoding="utf-8")
    ws.chmod(0o755)
    mg = home / "MG5_aMC_v3_4_2"
    (mg / "bin").mkdir(parents=True)
    (mg / "bin" / "mg5_aMC").write_text("#!/bin/sh\n", encoding="utf-8")
    (mg / "bin" / "mg5_aMC").chmod(0o755)
    py = home / "miniconda3" / "envs" / "flav" / "bin"
    py.mkdir(parents=True)
    (py / "python").write_text("#!/bin/sh\necho True\n", encoding="utf-8")
    (py / "python").chmod(0o755)
    return {"sarah": sarah, "spheno": sp, "matchete": mt, "wolframscript": ws, "madgraph": mg,
            "python": py / "python", "path": f"{bin_}{os.pathsep}{mg / 'bin'}"}


# ------------------------------------------------------------------ detection
@pytest.mark.posix_shell
def test_detect_finds_installations_in_the_usual_places(tmp_path):
    home = tmp_path / "home"
    f = fake_home(home)
    found = firstrun.detect(root=None, home=home, path_env=f["path"], extra_bases=[], system=False)
    assert found["sarah"] == [f["sarah"]]                            # not the old copy nor the hidden one
    assert found["spheno"] == [f["spheno"]]
    assert found["micromegas"] == []
    assert found["matchete"] == [f["matchete"]]
    assert found["mathematica"] == [f["wolframscript"]]
    assert [p.resolve() for p in found["madgraph"]] == [f["madgraph"].resolve()]
    assert f["python"] in found["flavio"]
    # the work folder's own copies are not proposed, and the depth is bounded
    found = firstrun.find_folders([home], exclude=[home / "archive" / "work"])
    assert found["sarah"] == []
    assert firstrun.find_folders([home], depth=3)["sarah"] == []
    # the time budget stops the search (here at once)
    assert firstrun.find_folders([home], seconds=0)["sarah"] == []


@pytest.mark.posix_shell
def test_check_path_and_init_command(tmp_path):
    f = fake_home(tmp_path / "home")
    assert firstrun.check_path("sarah", str(f["sarah"])) is None
    assert "SARAH.m" in firstrun.check_path("sarah", str(f["spheno"]))
    assert "does not exist" in firstrun.check_path("spheno", str(tmp_path / "nope"))
    assert "not a file" in firstrun.check_path("mathematica", str(tmp_path))
    assert firstrun.check_path("flavio", str(f["python"])) is None
    assert firstrun.check_path("sarah", "  ") == "Give the path first."
    assert firstrun.init_command("/w", "sarah", f" {f['sarah']} ") == ["init", "/w", "--sarah-src", str(f["sarah"])]


def test_program_rows_and_doctor_fix(work, tmp_path):
    from hepmate import doctor
    from hepmate.workspace import load_workspace
    res = doctor.collect(load_workspace(work), deep=False)
    sarah = next(r for r in res if r["name"] == "SARAH")
    assert sarah["status"] == "unconfigured" and sarah["fix"].endswith("get sarah")    # D3: download it
    assert all(r["fix"] == "" for r in res if r["status"] == "ok")
    rows = firstrun.program_rows(res)
    assert [r["key"] for r in rows] == [p["key"] for p in firstrun.PROGRAMS]
    table = firstrun.programs_table(rows)
    assert "| – | SARAH |" in table and "needs Mathematica" in table
    assert doctor.collect(None)[-1]["fix"].endswith("install")
    # the text output shows the command for what is broken
    (work / "workspace.yaml").write_text("layout: 2\nwolframscript: /nope/wolframscript\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(REPO), "HEPMATE_LANG": "en"}
    p = subprocess.run([sys.executable, "-m", "hepmate", "doctor", "--workspace", str(work), "--no-save"],
                       capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, env=env)
    assert "→ python -m hepmate init" in p.stdout and "--wolframscript <wolframscript>" in p.stdout


def test_examples_are_copied_without_replacing(work):
    exs = firstrun.examples()
    names = [n for n, _ in exs]
    assert names[0] == "scotogenic.yaml" and "scotogenic_bad.yaml" not in names and "sm_noec.yaml" not in names
    assert dict(exs)["scotogenic.yaml"] == "Scotogenic model"
    (work / "models" / "dm7.yaml").write_text("mine\n", encoding="utf-8")
    copied, skipped = firstrun.copy_examples(work, ["scotogenic.yaml", "dm7.yaml", "../evil.yaml"])
    assert copied == ["scotogenic.yaml"] and skipped == ["dm7.yaml"]
    assert (work / "models" / "dm7.yaml").read_text(encoding="utf-8") == "mine\n"


# ------------------------------------------------------------------ the guide in the app
def _until(cond, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_guide_is_due_only_when_something_is_missing(work, confdir):
    from hepmate.agent.session import Session
    from hepmate.agent.ui import App
    s = Session(work)
    app = App(s, None)
    assert app.guide_due() and not firstrun.is_done(work)
    with FakeLLM([]) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        firstrun.copy_examples(work, ["sm.yaml"])
        assert not app.guide_due() and firstrun.is_done(work)        # both there: marked done, not shown
    s.close()


@pytest.mark.posix_shell
def test_guide_handlers(work, confdir, tmp_path, monkeypatch):
    gr = pytest.importorskip("gradio")
    from hepmate.agent.session import Session
    from hepmate.agent.ui import App
    f = fake_home(tmp_path / "home")
    found = {p["key"]: [] for p in firstrun.PROGRAMS}
    found["sarah"] = [f["sarah"]]
    monkeypatch.setattr(firstrun, "detect", lambda root=None, **kw: found)      # not the real home folder
    monkeypatch.delenv("HEPMATE_NO_DETECT")
    s = Session(work)
    app = App(s, gr)
    app.build()
    assert _until(lambda: app.programs["results"] is not None and not app.found["running"])
    table, prog, path, cmd = app.guide_programs()
    assert "Found on this computer: SARAH" in table and prog["value"] == "sarah"
    assert path["value"] == str(f["sarah"]) and "--sarah-src" in cmd
    assert "does not look like SARAH" in app.guide_command("sarah", str(f["spheno"]))
    assert app.guide_add("sarah", str(tmp_path / "nope")).startswith("✗")
    msg = app.guide_add("sarah", str(f["sarah"]))
    assert msg.startswith("⋯ Started: hepmate init")
    job = next(iter(s.toolbox.jobs.jobs.values()))
    assert _until(lambda: job.status != "running") and job.returncode == 0, list(job.tail)
    out = app.guide_tick("", "sarah", str(f["sarah"]))
    assert out[-1].startswith("✓ Done: hepmate init")
    ticks = [out]
    while not isinstance(out[1], str):                               # redrawn once the check has ended
        assert _until(lambda: not app.programs["running"] and not app.found["running"])
        out = app.guide_tick(out[0], "sarah", str(f["sarah"]))
        ticks.append(out)
        assert len(ticks) < 5
    assert "| ✓ | SARAH | 4.15.1 |" in out[1]
    rows = app.guide_rows()                     # the next program not ready is proposed (Mathematica may be ready)
    assert out[2]["value"] == next(r["key"] for r in rows if r["status"] != "ok") != "sarah"
    assert app.guide_tick(out[0], "mathematica", "")[1] == gr.update()   # nothing new: no redraw
    assert (work / "tools" / "SARAH" / "SARAH.m").is_file()
    # a local language model
    with FakeLLM([]) as llm:
        monkeypatch.setattr(firstrun, "local_servers", lambda: [("ollama", llm.url, ["qwen3:14b", "other"])])
        upd, note = app.guide_find_local()
        assert upd["value"] == "ollama|qwen3:14b" and note.startswith("✓ 2 models")
        res = app.guide_save("local", "", upd["value"])
        assert res[0].startswith("✓ Model 'ollama' saved") and s.model_name == "ollama"
        assert cfg.load()["models"]["ollama"]["model"] == "qwen3:14b" and cfg.load()["default"] == "ollama"
    monkeypatch.setattr(firstrun, "local_servers", lambda: [])
    assert app.guide_find_local()[1].startswith("✗ No Ollama")
    # the model list of a cloud card fills itself when a key is already there (environment or keyring)
    from hepmate.agent import providers
    with FakeLLM([]) as llm:
        monkeypatch.setitem(providers.PRESETS, "openai", (llm.url, "OPENAI_API_KEY", False))
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        assert app.guide_autolist("openai")[0]["choices"] == []         # no key: nothing asked
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        upd, msg = app.guide_autolist("openai")
        assert upd["choices"] == ["fake-model", "other"] and msg.startswith("✓")
        assert app.guide_models_open("openai", "", "other")["value"] == "other"
    # a cloud card without a key: nothing is asked of the network
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert "needs an API key" in app.guide_test("anthropic", "")[1]
    assert firstrun.preferred_model("anthropic", ["claude-opus-5-5", "claude-sonnet-5-5"]) == "claude-sonnet-5-5"
    assert "Choose a model first" in app.guide_save("openai", "", None)[0]
    # examples, summary, leaving the guide
    intro, choices = app.guide_examples()
    assert "models/ is empty" in intro and choices["value"] == ["scotogenic.yaml"]
    out = app.guide_copy(["scotogenic.yaml"], None)
    assert out[0] == "✓ Copied to models/: scotogenic.yaml" and out[-1]["value"] == "models/scotogenic.yaml"
    summary = app.guide_summary(None)
    assert "Language model: ollama" in summary[0] and "Models in models/: scotogenic.yaml" in summary[0]
    assert summary[1]["value"] == "Run the checks of models/scotogenic.yaml and summarise them."
    leave = app.guide_finish(summary[1]["value"], None)
    assert leave[0]["visible"] is False and leave[1]["visible"] is True and leave[2]["open"] is True
    assert leave[3] == summary[1]["value"] and leave[4]["value"] == "models/scotogenic.yaml"
    assert firstrun.is_done(work) and not app.guide_due()
    again = app.guide_open("models/scotogenic.yaml")
    assert again[0]["visible"] is True and again[3]["selected"] == 0
    s.close()


def test_ui_without_work_folder_uses_the_one_prepared_for_the_app(work, confdir, tmp_path, monkeypatch):
    from hepmate.agent import ui
    from hepmate import installer
    monkeypatch.chdir(tmp_path)
    assert ui.app_folder() is None
    installer.save_record({"folders": {str(work): {"targets": ["ui"], "updated": "2026-11-28T10:00:00"},
                                       str(tmp_path / "gone"): {"targets": ["ui"], "updated": "2026-11-29T10:00:00"},
                                       str(tmp_path): {"targets": ["claude"], "updated": "2026-11-30T10:00:00"}}})
    assert ui.app_folder() == work
    seen = {}
    monkeypatch.setattr(ui, "import_gradio", lambda: seen.setdefault("ws", True) and None)
    monkeypatch.setattr(ui, "apply_saved_language", lambda root: seen.update(root=Path(root)))
    assert ui.ui_main(["--no-browser"]) == 2                       # stops at "no Gradio", after choosing the folder
    assert seen["root"] == work
