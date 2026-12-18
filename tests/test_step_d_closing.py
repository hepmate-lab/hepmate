"""Small changes that close step D (D3e2, 29 Nov 2026): the app's packages only for the app, the installed command
in old messages, micrOMEGAs 6 and later, the token counts of streamed answers and the aptitude test's texts."""
import json
import sys
from pathlib import Path

import pytest

from agent_fakes import FakeLLM
from hepmate import i18n, installer, programs
from hepmate.agent import aptitude
from hepmate.agent import config as cfg
from hepmate.agent.providers import Provider
from hepmate.steps import micromegas as mo


# ------------------------------------------------------------------ Gradio only for the app
def test_update_keeps_the_app_packages(monkeypatch):
    monkeypatch.setattr(installer, "have_gradio", lambda: True)
    assert installer.update_requirement("hepmate @ https://x/main.tar.gz") == "hepmate[ui] @ https://x/main.tar.gz"
    assert installer.update_requirement("hepmate[ui] @ https://x/main.tar.gz") == "hepmate[ui] @ https://x/main.tar.gz"
    assert installer.update_requirement("hepmate[dev] @ /x") == "hepmate[ui,dev] @ /x"
    assert installer.update_requirement(None) == "hepmate[ui]"
    monkeypatch.setattr(installer, "have_gradio", lambda: False)
    assert installer.update_requirement("hepmate @ https://x/main.tar.gz") == "hepmate @ https://x/main.tar.gz"
    assert installer.update_requirement(None) == "hepmate"


def test_app_packages_added_with_uv_only_in_a_uv_tool_environment(monkeypatch):
    state = {"gradio": False, "calls": []}
    monkeypatch.setattr(installer, "have_gradio", lambda: state["gradio"])
    monkeypatch.setattr(installer, "find_uv", lambda: "/fake/uv")

    class P:
        returncode = 0

    def run(cmd):
        state["calls"].append(cmd)
        state["gradio"] = True
        return P()
    monkeypatch.setattr(installer.subprocess, "run", run)
    said = []
    monkeypatch.setattr(installer, "uv_tool_env", lambda: False)        # pip or a checkout: only the command
    ok, msg = installer.ensure_app_packages(say=said.append)
    assert not ok and "pip install" in msg and "gradio>=6,<7" in msg and not state["calls"]
    monkeypatch.setattr(installer, "uv_tool_env", lambda: True)         # the installer's environment: uv pip
    ok, msg = installer.ensure_app_packages(say=said.append)
    assert ok and msg is None and said
    assert state["calls"][0][:4] == ["/fake/uv", "pip", "install", "--python"] and "keyring" in state["calls"][0]
    state["calls"].clear()
    assert installer.ensure_app_packages(say=said.append) == (True, None) and not state["calls"]


# ------------------------------------------------------------------ the installed command in old messages
def test_old_messages_show_the_installed_command(monkeypatch):
    msg = "The work folder has no MadGraph. Add it with:\n  python -m hepmate init {0} --madgraph-src <your MadGraph>"
    monkeypatch.setattr(i18n, "_COMMAND", ["hepmate"])
    assert "  hepmate init /w --madgraph-src" in i18n.t(msg, "/w") and "python -m" not in i18n.t(msg, "/w")
    monkeypatch.setattr(i18n, "_COMMAND", ["python -m hepmate"])
    assert "python -m hepmate init /w" in i18n.t(msg, "/w")


# ------------------------------------------------------------------ micrOMEGAs 6 and later
def test_micromegas_drivers_and_versions(tmp_path):
    chep = tmp_path / "chep"
    chep.mkdir()
    for n in ("CalcOmega.cpp", "CalcOmega_with_DDetection_MOv5.cpp"):
        (chep / n).write_text("", encoding="utf-8")
    mo_dir = tmp_path / "micromegas"
    mo_dir.mkdir()
    assert mo.default_driver(mo_dir, chep, "5.3.41") == "CalcOmega_with_DDetection_MOv5.cpp"
    assert mo.default_driver(mo_dir, chep, "7.1") == "CalcOmega_with_DDetection_MOv5.cpp"   # the only one there
    assert mo.driver_too_old("CalcOmega_with_DDetection_MOv5.cpp", "7.1")
    assert mo.driver_too_old("CalcOmega_with_DDetection_MOv5.cpp", "6.3.0")
    assert not mo.driver_too_old("CalcOmega_with_DDetection_MOv5.cpp", "5.3.41")
    assert not mo.driver_too_old("CalcOmega_with_DDetection_MOv6.cpp", "6.3.0")
    assert not mo.driver_too_old("CalcOmega.cpp", "7.1") and not mo.driver_too_old("x_MOv5.cpp", "")


def test_the_plan_of_micromegas_7_warns(monkeypatch, tmp_path):
    monkeypatch.setenv("HEPMATE_PROGRAMS_DIR", str(tmp_path))
    versions = [{"version": "7.1", "url": "file:///nowhere/micromegas_7.1.tgz", "size": 10},
                {"version": "6.3.0", "url": "file:///nowhere/micromegas_6.3.0.tgz", "size": 10},
                {"version": "5.3.41", "url": "file:///nowhere/micromegas_5.3.41.tgz", "size": 10}]
    for v, warned in (("7.1", True), ("6.3.0", True), ("5.3.41", False)):
        p = programs.plan("micromegas", v, versions=versions)
        assert bool(p["notes"]) == warned
        assert ("micrOMEGAs 7.1" in programs.plan_text(p)) == warned
    assert programs.plan("sarah", "4.15.1", versions=[{"version": "4.15.1", "url": "file:///x/SARAH-4.15.1.tar.gz",
                                                       "size": 1}])["notes"] == []


# ------------------------------------------------------------------ token counts of streamed answers
def test_stream_options_asked_and_dropped_when_refused():
    def refuse(body):
        return ("status", 400, "Unrecognized request argument: stream_options") if "stream_options" in body \
            else ("text", "hi")
    with FakeLLM([refuse, ("text", "hello"), ("text", "again")]) as srv:
        p = Provider(srv.url, "fake-model", timeout=10)
        r = p.complete([{"role": "user", "content": "x"}], [])
        assert r.content == "hello"
        assert srv.requests[0]["stream_options"] == {"include_usage": True}
        assert "stream_options" not in srv.requests[1] and p.usage_in_stream is False
        p.complete([{"role": "user", "content": "y"}], [])
        assert "stream_options" not in srv.requests[2]
    with FakeLLM([("text", "ok")]) as srv:
        p = Provider(srv.url, "fake-model", timeout=10)
        p.complete([{"role": "user", "content": "x"}], [])
        assert srv.requests[0]["stream_options"] == {"include_usage": True} and p.usage_in_stream


# ------------------------------------------------------------------ the aptitude test's texts
def test_aptitude_question_and_chat_list(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setitem(sys.modules, "keyring", None)
    old = i18n.get_language()
    i18n.set_language("en")
    try:
        _aptitude_texts(tmp_path, capsys)
    finally:
        i18n.set_language(old)


def _aptitude_texts(tmp_path, capsys):
    entry = {"preset": "anthropic", "model": "claude-x", "base_url": "https://api.anthropic.com/v1"}
    q = aptitude.question("claude", entry, tmp_path)
    assert "about a minute" in q and "a few minutes" not in q and "last test" not in q
    d = aptitude.results_dir()
    d.mkdir(parents=True)
    res = {"service": "claude", "model": "claude-x", "date": "2026-11-29T10:00:00", "verdict": aptitude.FIT,
           "score": 7, "of": 7, "seconds": 53.2, "usage": {"prompt_tokens": 61234, "completion_tokens": 2345},
           "criteria": []}
    aptitude.result_file("claude", "claude-x").write_text(json.dumps(res), encoding="utf-8")
    q = aptitude.question("claude", entry, tmp_path)
    assert "took 53 s" in q and "61234 input" in q
    cfg.save({"default": "claude", "models": {"claude": dict(entry, key_env="ANTHROPIC_API_KEY")}})
    from hepmate.agent import chat
    assert chat.chat_main(["--list"]) == 0
    assert "Aptitude test: ✓" in capsys.readouterr().out
