"""The aptitude test of a language model (step D2), against the fake OpenAI-compatible server: a model that does the
task (graded fit, 7/7), one that does it badly (not fit, with the reasons), the pieces of the grade, the saved
result and `hepmate aptitude`. No real language model."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from agent_fakes import FakeLLM
from hepmate.agent import aptitude as apt
from hepmate.agent import config as cfg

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


def _answer(facts, extra=""):
    return f"The checks are clean.{extra}\n\n```json\n{json.dumps(facts)}\n```"


def test_reference_passes_its_own_grade(tmp_path):
    model, facts = apt.truth(apt.REFERENCE)
    assert facts == {"anomaly_free": True, "all_declared_terms_invariant": True, "missing_terms": 0,
                     "neutrino_mass_loops": 1, "lepton_number_conserved": False, "dark_sectors": 1}
    # names, order of the fields and names of the groups do not count; a field more or less does
    d = yaml.safe_load(apt.REFERENCE.read_text(encoding="utf-8"))
    d["fields"] = list(reversed(d["fields"]))
    for f in d["fields"]:
        f["name"] = f["name"] + "x"
    from hepmate.spec import model_from_dict
    for term in d["lagrangian"]:
        term["fields"] = [x[:-1] + "x*" if x.endswith("*") else x + "x" for x in term["fields"]]
    assert apt.signature(model_from_dict(d)) == apt.signature(model)
    d["fields"] = [f for f in d["fields"] if f["name"] != "Sx"]
    d["lagrangian"] = [t for t in d["lagrangian"] if not any(x.startswith("Sx") for x in t["fields"])]
    assert apt.signature(model_from_dict(d)) != apt.signature(model)


def test_pieces_of_the_grade():
    assert apt.last_json('text {"a": 1} more\n```json\n{"b": 2}\n```') == {"b": 2}
    assert apt.last_json('no block but {"c": 3}') == {"c": 3} and apt.last_json("nothing") is None
    assert apt.untraced_numbers("BR = 1.27e-13 and 21 terms, 3.14 made up, 1 loop", ["1.27e-13", "21 declared"]) \
        == ["3.14"]
    assert apt.untraced_numbers("value 1.270e-13", ["1.27e-13"]) == []          # the same number written otherwise
    ok = [{"key": k, "ok": True, "detail": ""} for k, _ in apt.CRITERIA]
    assert apt.verdict(ok) == apt.FIT
    assert apt.verdict([dict(c, ok=c["key"] != "trace") for c in ok]) == apt.RESERVATIONS
    assert apt.verdict([dict(c, ok=c["key"] != "checks") for c in ok]) == apt.NOT_FIT
    assert apt.short_text(None).startswith("Aptitude test: not run")


def test_a_model_that_does_the_task_is_fit(confdir):
    ref = apt.REFERENCE.read_text(encoding="utf-8")
    _, facts = apt.truth(apt.REFERENCE)
    script = [("tool", "write_file", {"path": "models/aptitude.yaml", "content": ref}),
              ("tool", "hepmate", {"command": "check", "args": ["models/aptitude.yaml"]}),
              ("text", _answer(facts, " All 21 declared terms are invariant."))]
    with FakeLLM(script) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        seen = []
        res = apt.run(on_event=lambda kind, **d: seen.append(kind))
        assert "aptitude test" in llm.requests[0]["messages"][-1]["content"]
    assert res["verdict"] == apt.FIT and res["score"] == res["of"] == 7, res["criteria"]
    assert res["service"] == "fake" and res["model"] == "fake-model" and res["steps"] == 3
    assert "tool_end" in seen          # tokens: only when the server reports them (not the fake one when streaming)
    saved = apt.load_result("fake", "fake-model")
    assert saved["verdict"] == apt.FIT and apt.result_file("fake", "fake-model").with_name(
        "fake__fake-model.transcript.json").is_file()
    assert "✓ fit (7/7" in apt.short_text(saved) and "- ✓ Fields as described" in apt.report(saved)


def test_a_model_that_does_it_badly_is_not_fit(confdir):
    d = yaml.safe_load(apt.REFERENCE.read_text(encoding="utf-8"))
    d["lagrangian"] = [t for t in d["lagrangian"] if "S" not in t["fields"]]      # the terms of S left out
    bad = yaml.safe_dump(d, sort_keys=False)
    wrong = {"anomaly_free": True, "all_declared_terms_invariant": True, "missing_terms": 0,
             "neutrino_mass_loops": 1, "lepton_number_conserved": False, "dark_sectors": 1}
    script = [("tool", "write_file", {"path": "models/aptitude.yaml", "content": bad}),
              ("tool", "hepmate", {"command": "check", "args": ["models/aptitude.yaml"]}),
              ("text", _answer(wrong, " The relic density is 0.12 and m_eta = 523.7 GeV."))]
    with FakeLLM(script) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        res = apt.run()
    c = {x["key"]: x for x in res["criteria"]}
    assert res["verdict"] == apt.NOT_FIT
    assert c["file"]["ok"] and c["fields"]["ok"] and c["tools"]["ok"]
    assert not c["checks"]["ok"] and "allowed terms missing" in c["checks"]["detail"]
    assert not c["answer"]["ok"] and "missing_terms: 0" in c["answer"]["detail"]
    assert not c["trace"]["ok"] and "523.7" in c["trace"]["detail"]
    assert "✗ not fit" in apt.short_text(res)


def test_no_answer_and_no_file(confdir):
    with FakeLLM([("text", "I would rather not.")]) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        res = apt.run(max_steps=3)
    c = {x["key"]: x for x in res["criteria"]}
    assert res["verdict"] == apt.NOT_FIT and not c["file"]["ok"] and c["file"]["detail"] == "not written"
    assert not c["tools"]["ok"] and "never run" in c["tools"]["detail"]


def test_command_line(confdir, tmp_path):
    env = {**os.environ, "PYTHONPATH": str(REPO), "HEPMATE_LANG": "en", "HEPMATE_CONFIG_DIR": str(confdir)}
    run = lambda *a: subprocess.run([sys.executable, "-m", "hepmate", "aptitude", *a], capture_output=True,
                                    text=True, encoding="utf-8", cwd=tmp_path, env=env, stdin=subprocess.DEVNULL)
    r = run()
    assert r.returncode == 2 and "no language model configured" in r.stderr
    cfg.add_model("fake", "custom", "fake-model", base_url="http://127.0.0.1:9/v1", make_default=True)
    r = run()
    assert r.returncode == 2 and "temporary work folder" in r.stderr and "--yes" in r.stderr     # asks first
    r = run("--show")
    assert r.returncode == 1 and "not run" in r.stdout
    r = run("--yes", "--timeout", "20")                     # the server does not answer: the test could not run
    assert r.returncode == 2 and "could not run" in r.stdout and "cannot reach" in r.stdout
    assert apt.load_result("fake", "fake-model") is None                       # no graded result is replaced
    assert apt.load_result("fake", "fake-model", latest=True)["verdict"] == apt.NOT_RUN
    assert "could not run" in run("--show").stdout
    # the assistant cannot run it
    from hepmate.agent.tools import SUBCOMMANDS
    assert "aptitude" in SUBCOMMANDS


def test_from_the_interface(confdir, tmp_path):
    gr = pytest.importorskip("gradio")
    import time
    from hepmate.agent.session import Session
    from hepmate.agent.ui import App
    from hepmate.workspace import create_workspace
    work = tmp_path / "work"
    create_workspace(work)
    with FakeLLM([("text", "No JSON from me.")]) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        s = Session(work)
        app = App(s, gr)
        app.build()
        assert app.aptitude_line() == "Aptitude test: not run for this model."
        box, q = app.aptitude_ask()
        assert box["visible"] and "temporary work folder" in q and "this computer" in q    # a local server
        box, msg = app.aptitude_run()
        assert not box["visible"] and msg.startswith("⋯")
        job = s.toolbox.jobs.get(app._apt_job)
        assert job.label.startswith("hepmate aptitude --model fake --model-id fake-model --yes")
        assert "running" in app.aptitude_line() or job.status != "running"
        end = time.time() + 120
        while job.status == "running" and time.time() < end:
            time.sleep(0.2)
        assert job.returncode == 1, list(job.tail)                     # not fit
        assert "✗ not fit" in app.aptitude_line() and "- ✗ models/aptitude.yaml written" in app.aptitude_report()
        assert app.tick(None, 0, 0, None)[-1].startswith("Aptitude test: ✗")
        s.close()
