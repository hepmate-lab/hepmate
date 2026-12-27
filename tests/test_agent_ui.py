"""The graphical interface: the Session (conversation in a worker thread, confirmations, Stop) against the fake
OpenAI-compatible server, the side panels, and the Gradio app (built, its handlers called, served on 127.0.0.1)."""
import json
import sys
import time
import urllib.request
from pathlib import Path

import os

import pytest

from agent_fakes import FakeLLM
from hepmate.agent import config as cfg
from hepmate.agent.loop import STOPPED
from hepmate.agent.session import Session, format_result, key_results, model_files, results_of

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "scotogenic.yaml"


@pytest.fixture(autouse=True)
def english():
    from hepmate import i18n
    i18n.set_language("en")


@pytest.fixture
def work(tmp_path):
    w = tmp_path / "work"
    (w / "models").mkdir(parents=True)
    (w / "results").mkdir()
    (w / "hepmate").mkdir()                       # the repository checkout lives here on the user's machine
    (w / "workspace.yaml").write_text("language: es\n", encoding="utf-8")
    return w


@pytest.fixture
def confdir(tmp_path, monkeypatch):
    d = tmp_path / "config"
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(d))
    monkeypatch.setitem(sys.modules, "keyring", None)          # never the user's real keyring
    return d


def _session(work, llm, **kw):
    cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
    return Session(work, **kw)


def _until(cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


# ------------------------------------------------------------------ the conversation
def test_turn_with_tools_reasoning_and_streamed_answer(work, confdir):
    script = [("tool", "copy_file", {"source": str(EXAMPLE), "destination": "models/scoto.yaml"}),
              ("tool", "hepmate", {"command": "check", "args": ["models/scoto.yaml"]}),
              ("think", "The summary says every check passes.", "All checks pass for $\\mathcal{L}$.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        assert s.model_name == "fake" and "stays on this computer" in s.privacy()
        assert s.send("Run the checks", model_file="models/scoto.yaml")
        assert not s.send("another one")                         # one turn at a time
        assert s.wait(120)
        chat = s.snapshot().chat
        assert chat[0] == {"role": "user", "content": "Run the checks"}   # the hint is not shown
        tools = [m for m in chat if m.get("metadata", {}).get("title", "").startswith(("✓", "✗"))]
        assert [m["metadata"]["title"] for m in tools] == [
            f"✓ copy_file {EXAMPLE} → models/scoto.yaml", "✓ hepmate models/scoto.yaml"]
        assert all(m["metadata"]["status"] == "done" for m in chat if "metadata" in m)
        assert "all checks pass" in tools[1]["content"] and "exit code 0" in tools[1]["content"]
        reasoning = [m for m in chat if m.get("metadata", {}).get("title") == "Reasoning"]
        assert reasoning and reasoning[0]["content"] == "The summary says every check passes."
        assert chat[-1] == {"role": "assistant", "content": "All checks pass for $\\mathcal{L}$."}
        assert "(Model file selected in the interface: models/scoto.yaml)" in llm.requests[0]["messages"][-1][
            "content"]
        assert (work / "models" / "scoto.yaml").read_bytes() == EXAMPLE.read_bytes()
        # the hint is sent again only when the selection changes
        assert s.send("and now?", model_file="models/scoto.yaml") and s.wait(30)
        sent = llm.requests[-1]["messages"][-1]["content"]
        assert sent.startswith("and now?\n\n[automatic note: background jobs") and "Model file selected" not in sent
        assert "ended (return code 0" in sent and "hepmate models/scoto.yaml" in sent     # the job of the first turn
        assert s.reset() and s.snapshot().chat == [] and len(s.agent.messages) == 1
        s.close()


def test_confirmation_answered_from_the_interface(work, confdir):
    script = [("tool", "hepmate", {"command": "clean", "args": ["--yes"]}), ("text", "Not deleted."),
              ("tool", "hepmate", {"command": "clean", "args": ["--yes"]}), ("text", "Deleted.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        assert s.send("borra los results")
        assert _until(lambda: s.snapshot().pending is not None)
        snap = s.snapshot()
        assert "clean --yes" in snap.pending.reason and "deletes generated files" in snap.pending.details
        assert snap.chat[-1]["metadata"]["status"] == "pending"
        assert not s.answer(snap.pending.id + 1000, True)       # an old card does not answer the new one
        assert s.answer(snap.pending.id, False) and s.wait(30)
        chat = s.snapshot().chat
        assert any(m.get("metadata", {}).get("title") == "✗ Not confirmed" for m in chat)
        assert "did not confirm" in llm.tool_results()[-1]["error"]
        assert chat[-1]["content"] == "Not deleted."
        assert s.send("sí, bórralos") and _until(lambda: s.snapshot().pending is not None)
        assert s.answer(None, True) and s.wait(60)
        assert any(m.get("metadata", {}).get("title") == "✓ Confirmed" for m in s.snapshot().chat)
        assert llm.tool_results()[-1]["returncode"] == 0
        s.close()


def test_stop_while_the_model_writes(work, confdir):
    with FakeLLM([("text", "A long answer that never ends " * 20), ("text", "second")], delay=1.0) as llm:
        s = _session(work, llm)
        assert s.send("hola")
        time.sleep(0.3)
        assert s.snapshot().busy and s.stop()
        assert s.wait(30)
        snap = s.snapshot()
        assert not snap.busy and snap.pending is None and "Stopped" in snap.chat[-1]["content"]
        assert s.agent.messages[-1] == {"role": "assistant", "content": STOPPED}
        assert s.send("otra vez") and s.wait(30)                 # the conversation goes on
        roles = [m["role"] for m in llm.requests[-1]["messages"]]
        assert roles[-3:] == ["user", "assistant", "user"]
        assert s.snapshot().chat[-1]["content"] == "second"
        s.close()


def test_stop_while_a_command_runs_keeps_the_job(work, confdir):
    (work / "workspace.yaml").write_text("assistant:\n  run_command: {enabled: true, allow: [sleep]}\n",
                                         encoding="utf-8")
    script = [("tool", "run_command", {"argv": ["sleep", "30"], "wait": 60}), ("text", "never reached")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        assert s.send("duerme")
        assert _until(lambda: s.snapshot().pending is not None)
        s.answer(None, True)
        assert _until(lambda: any(r[3].startswith("⋯") for r in s.jobs()))
        t0 = time.time()
        assert s.stop() and s.wait(10)
        assert time.time() - t0 < 5                              # the 60 s wait of the tool was cut short
        job = s.jobs()[0]
        assert job[2] == "sleep 30" and job[3].startswith("⋯ running")   # Stop stops the assistant, not the command
        assert "Jobs" in s.snapshot().chat[-1]["content"]
        assert s.cancel_job(job[0])
        assert _until(lambda: s.jobs()[0][3].startswith("■ canceled"), 30)
        assert not s.cancel_job(job[0]) and not s.cancel_job("nope")
        s.close()


def test_stop_answers_a_pending_confirmation(work, confdir):
    with FakeLLM([("tool", "hepmate", {"command": "reset", "args": ["--yes"]})]) as llm:
        s = _session(work, llm)
        assert s.send("reset") and _until(lambda: s.snapshot().pending is not None)
        assert s.stop() and s.wait(10)
        assert any(m.get("metadata", {}).get("title") == "✗ Not confirmed" for m in s.snapshot().chat)
        assert not (work / ".hepmate-assistant" / "jobs").exists() or not s.jobs()
        s.close()


def test_models_and_errors(work, confdir, monkeypatch):
    s = Session(work)
    assert s.agent.provider is None and "no language model" in s.model_error
    assert not s.send("hola")
    with FakeLLM([("text", "ok")], delay=0.5) as llm:
        cfg.add_model("fake", "custom", "fake-model", base_url=llm.url, make_default=True)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        cfg.add_model("claude", "anthropic", "claude-x")
        assert s.models() == (["fake", "claude"], "fake")
        assert s.set_model("fake") == "fake"
        with pytest.raises(cfg.ConfigError, match="ANTHROPIC_API_KEY"):
            s.set_model("claude")
        assert s.model_name == "fake"                            # unchanged after a failure
        assert s.send("hola")
        with pytest.raises(cfg.ConfigError, match="wait until"):
            s.set_model("fake")
        assert s.wait(30)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x-1234")
        assert s.set_model("claude") == "claude" and "api.anthropic.com" in s.privacy()
        s.close()


def test_provider_error_is_shown(work, confdir):
    with FakeLLM([("status", 401, "invalid key")]) as llm:
        s = _session(work, llm)
        assert s.send("hola") and s.wait(30)
        last = s.snapshot().chat[-1]["content"]
        assert last.startswith("✗") and "invalid key" in last
        s.close()


# ------------------------------------------------------------------ panels
def test_format_result_shapes():
    assert format_result({"error": "boom"}) == ("✗", "boom")
    mark, body = format_result({"job_id": "j1", "status": "running", "seconds": 3, "progress": ["a", "b"]})
    assert mark == "…" and "j1" in body and "a\nb" in body
    mark, body = format_result({"returncode": 1, "seconds": 2, "warnings": ["⚠ careful"], "stderr_tail": ["x"]})
    assert mark == "✗" and "> ⚠ careful" in body and '"stderr_tail"' in body
    mark, body = format_result({"path": "models/a.yaml", "diff": "-a\n+b", "backup": "b.yaml"})
    assert "```diff\n-a\n+b\n```" in body and "b.yaml" in body
    _, body = format_result({"returncode": 0, "result": {"verdict": "all checks pass",
                                                         "summary": ["✓ m_eta: $x$ *y*"]}})
    assert "**all checks pass**" in body and "- ✓ m\\_eta: \\$x\\$ \\*y\\*" in body
    _, body = format_result({"text": "```inner```"})
    assert body.startswith("````json")                          # a fence longer than any inside


def test_results_panel(work):
    (work / "models" / "scoto.yaml").write_bytes(EXAMPLE.read_bytes())
    (work / "models" / "broken.yaml").write_text("name: Odd Name!\nsarah: [\n", encoding="utf-8")
    assert model_files(work) == ["models/broken.yaml", "models/scoto.yaml"]
    r = results_of(work, "models/scoto.yaml")
    assert r["name"] == "ScotogenicHM" and r["summaries"] == [] and r["plots"] == []
    sp = work / "results" / "ScotogenicHM" / "spheno_tev"
    sp.mkdir(parents=True)
    (sp / "summary.json").write_text(json.dumps({
        "ok": True, "model": "ScotogenicHM", "point": "tev",
        "masses": [{"name": "N_1", "pdg": 1000012, "mass": 1000.0}],
        "lfv": {"BR(mu->e gamma)": 1.577e-13}}), encoding="utf-8")
    (sp / "plot.png").write_bytes(b"\x89PNG\r\n")
    r = results_of(work, "models/scoto.yaml")
    assert [lab for lab, _ in r["summaries"]] == ["spheno_tev"] and r["plots"] == [sp / "plot.png"]
    md = key_results("spheno_tev", sp / "summary.json")
    assert "SPheno" in md and "`tev`" in md and "N\\_1 (1000012): 1000" in md
    assert "*LFV*\n\n- BR(mu->e gamma) = 1.577e-13" in md                # a list, not run into the label
    assert key_results("matchete", sp / "summary.json") is None       # no code-made summary for that step
    assert results_of(work, "models/broken.yaml")["summaries"] == []


# ------------------------------------------------------------------ the Gradio app
def test_gradio_app(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent.ui import App, LATEX, import_gradio
    assert import_gradio() is gr
    import os
    assert os.environ["GRADIO_ANALYTICS_ENABLED"] == "False"
    (work / "models" / "scoto.yaml").write_bytes(EXAMPLE.read_bytes())
    script = [("tool", "hepmate", {"command": "clean", "args": ["--yes"]}), ("text", "Hecho: $\\Omega h^2$.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        app = App(s, gr)
        demo = app.build()
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        opts = app.launch_options(port, quiet=True, prevent_thread_lock=True)
        assert opts["server_name"] == "127.0.0.1" and opts["share"] is False
        assert opts["allowed_paths"] == [str(s.root / "results")]
        # handlers, without a browser: a turn with a confirmation approved from "another click"
        gen = app.send("borra", "models/scoto.yaml")
        first = next(gen)
        assert first[0] == "" and first[1][0]["content"] == "borra"
        views = []
        for v in gen:
            views.append(v)
            if v[2]["visible"]:                                 # the confirmation card is shown
                assert "clean --yes" in v[3]
                app.approve()
        last = views[-1]
        assert last[1][-1]["content"] == "Hecho: $\\Omega h^2$."
        assert last[5]["interactive"] is True and last[6]["interactive"] is False   # Send on, Stop off
        assert any(v[2]["visible"] for v in views)
        panels = app.model_panels("models/scoto.yaml")
        assert "ScotogenicHM" in panels[0] and "No results yet for ScotogenicHM" in panels[1]
        table, sel, log = app.jobs(None)
        assert "`hepmate clean --yes`" in table and sel["value"] == s.jobs()[0][0]
        assert "_" not in app.privacy_text()[:1]
        # served on 127.0.0.1
        _, url, _ = demo.launch(**opts)
        try:
            assert url.startswith("http://127.0.0.1:")
            page = urllib.request.urlopen(url, timeout=30).read().decode()
            assert "HEPmate" in page
            conf = json.loads(urllib.request.urlopen(url.rstrip("/") + "/config", timeout=30).read())
            assert conf.get("analytics_enabled") is False
            chatbots = [c for c in conf["components"] if c.get("type") == "chatbot"]
            assert chatbots and chatbots[0]["props"]["latex_delimiters"] == LATEX
        finally:
            demo.close()
            s.close()


def test_without_gradio(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "gradio", None)
    from hepmate.agent.ui import import_gradio
    assert import_gradio() is None
    assert 'pip install "gradio>=6,<7"' in capsys.readouterr().err


def test_port_problem():
    import socket
    from hepmate.agent.ui import port_problem
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        assert port_problem(port)                                # taken
    assert port_problem(port) is None                            # free again


# ------------------------------------------------------------------ saved conversations (C1b)
def test_conversations_are_saved_reopened_and_continued(work, confdir):
    from hepmate.agent import conversations
    script = [("tool", "list_files", {"path": "models"}), ("text", "First answer."),
              ("text", "Second answer."), ("text", "Third answer, after reopening.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        assert s.conversations() == []
        assert s.send("First question\nwith a second line", model_file="models/scoto.yaml") and s.wait(30)
        first = s.conv_id
        assert first and s.conv_title == "First question"
        saved = json.loads((conversations.folder(work) / f"{first}.json").read_text(encoding="utf-8"))
        assert saved["llm"] == "fake" and saved["model_file"] == "models/scoto.yaml"
        assert saved["chat"][-1]["content"] == "First answer."
        assert [m["role"] for m in saved["messages"]] == ["user", "assistant", "tool", "assistant"]
        assert "system" not in {m["role"] for m in saved["messages"]}
        shown = s.snapshot().chat
        # a new conversation: the first one stays on disk
        assert s.reset() and s.conv_id is None
        assert s.send("Second question") and s.wait(30)
        second = s.conv_id
        listed = s.conversations()
        assert [c["id"] for c in listed] == [second, first] and listed[1]["turns"] == 1
        # reopen the first: same chat, same model hint state, and the model sees the old messages
        assert s.open_conversation(first)
        assert s.snapshot().chat == shown and s.conv_id == first
        assert s.conversation_model_file() == "models/scoto.yaml"      # the interface selects it again
        assert s.agent.messages[0]["role"] == "system" and s.agent.messages[1]["content"].startswith("First question")
        assert s.send("Third question", model_file="models/scoto.yaml") and s.wait(30)
        sent = llm.requests[-1]["messages"]
        assert sent[1]["content"].startswith("First question") and sent[-1]["content"] == "Third question"
        ids = [m["metadata"]["id"] for m in s.snapshot().chat if "metadata" in m]
        assert len(ids) == len(set(ids))                           # new blocks do not reuse ids
        assert s.conversations()[0]["id"] == first                 # most recently used first
        # deleting the conversation on screen starts a new one
        assert s.delete_conversation(first) and s.conv_id is None and s.snapshot().chat == []
        assert [c["id"] for c in s.conversations()] == [second]
        s.close()


def test_conversation_store_edges(work, confdir, tmp_path):
    from hepmate.agent import conversations
    from hepmate.agent.session import INTERRUPTED
    st = conversations.Store(work)
    with pytest.raises(ValueError):
        st.path("../../etc/passwd")
    assert conversations.title_of("\n\n  " + "x" * 80) == "x" * 59 + "…"
    # a conversation saved in the middle of a turn (the app was killed): reopened consistently
    cid = conversations.new_id()
    st.save({"id": cid, "title": "cut", "created": 1.0, "updated": 2.0, "llm": "fake", "model_file": None,
             "messages": [{"role": "user", "content": "go"},
                          {"role": "assistant", "content": None, "tool_calls": [
                              {"id": "c1", "type": "function", "function": {"name": "list_files",
                                                                            "arguments": "{}"}}]}],
             "chat": [{"role": "user", "content": "go"},
                      {"role": "assistant", "content": "", "metadata": {"title": "→ list_files", "id": 7,
                                                                       "status": "pending"}}]})
    (st.dir / "20990101-000000-zzzz.json").write_text("{}", encoding="utf-8")         # not an id: ignored
    (st.dir / "20990101-000000-abcd.json").write_text("not json", encoding="utf-8")   # unreadable: skipped
    assert [c["id"] for c in st.list()] == [cid]
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        assert s.open_conversation(cid)
        assert s.snapshot().chat[1]["metadata"]["status"] == "done"
        roles = [m["role"] for m in s.agent.messages]
        assert roles == ["system", "user", "assistant", "tool"]
        assert s.agent.messages[3]["tool_call_id"] == "c1"        # the dangling call got an error result
        with pytest.raises(ValueError):
            s.open_conversation("20990101-000000-abcd")
        s.close()
    # a saved turn with no answer at all
    cid2 = conversations.new_id()
    st.save({"id": cid2, "title": "q", "created": 1.0, "updated": 3.0, "messages": [{"role": "user",
             "content": "q"}], "chat": [{"role": "user", "content": "q"}]})
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        assert s.open_conversation(cid2) and s.agent.messages[-1] == {"role": "assistant", "content": INTERRUPTED}
        s.close()


def test_conversation_saving_failure_does_not_stop_the_chat(work, confdir):
    with FakeLLM([("text", "ok")]) as llm:
        s = _session(work, llm)
        (work / ".hepmate-assistant").mkdir()
        (work / ".hepmate-assistant" / "conversations").write_text("a file where the folder should be", encoding="utf-8")
        assert s.send("hello") and s.wait(30)
        assert s.snapshot().chat[-1]["content"] == "ok" and s.save_error
        s.close()


# ------------------------------------------------------------------ desktop launcher and one app per folder (C1b)
@pytest.mark.skipif(os.name == "nt", reason="the Linux menu entry, written with Linux paths")
def test_desktop_launcher(tmp_path, monkeypatch):
    from hepmate.agent import launcher
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert launcher._quote("/usr/bin/python3") == "/usr/bin/python3"
    assert launcher._quote("/home/a b/50%") == '"/home/a b/50%%"'
    assert launcher._quote('x"$y') == '"x\\"\\$y"'
    root = tmp_path / "My work"
    root.mkdir()
    path, icon = launcher.install(root, model="claude", python="/usr/bin/python3")
    text = path.read_text(encoding="utf-8")
    assert path == tmp_path / "share" / "applications" / "hepmate.desktop"
    assert "Terminal=false" in text and "Name=HEPmate" in text
    exec_line = next(x for x in text.splitlines() if x.startswith("Exec="))
    assert exec_line.startswith("Exec=env PYTHONPATH=") and " /usr/bin/python3 -m hepmate ui --workspace " in exec_line
    assert f'"{root}"' in exec_line and exec_line.endswith("--log --model claude")
    assert ("Icon=" in text) == (icon is not None)
    assert launcher.remove() and not path.exists()
    assert launcher.remove() == []


def test_install_launcher_command(work, tmp_path, monkeypatch, capsys):
    from hepmate.agent.ui import ui_main
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setattr(sys, "platform", "linux")
    assert ui_main(["--workspace", str(work), "--install-launcher"]) == 0
    out = capsys.readouterr().out
    assert "Launcher written" in out and "--store-key" in out
    assert (tmp_path / "share" / "applications" / "hepmate.desktop").is_file()
    assert ui_main(["--remove-launcher"]) == 0 and "Removed" in capsys.readouterr().out


def test_choose_port_and_log(tmp_path, monkeypatch):
    import socket
    from hepmate.agent import ui
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        taken = sock.getsockname()[1]
        assert ui.choose_port(taken)[1]                           # given with --port: refused
        monkeypatch.setattr(ui, "PORT", taken)
        port, problem = ui.choose_port(None)                      # default: the next free one
        assert problem is None and port > taken
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    log = tmp_path / "logs" / "ui.log"
    ui._log_to(log)
    print("to the log", file=sys.stderr)
    sys.stderr.flush()
    assert "to the log" in log.read_text(encoding="utf-8") and "=== hepmate ui" in log.read_text(encoding="utf-8")


def test_app_extras_and_second_start(work, confdir, monkeypatch):
    import subprocess
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    from hepmate.agent.ui import App
    with FakeLLM([("text", "One."), ("text", "Two.")]) as llm:
        s = _session(work, llm)
        app = App(s, gr)
        demo = app.build()
        opts = app.launch_options(_free_port(), quiet=True, prevent_thread_lock=True)
        assert "localStorage" in opts["js"]
        (work / "models" / "scoto.yaml").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        list(app.send("first", "models/scoto.yaml"))
        first = s.conv_id
        chat, convs = app.new_conversation()
        assert chat == [] and convs["value"] is None and [c[1] for c in convs["choices"]] == [first]
        list(app.send("second", None))
        chat, convs, model = app.open_conversation(first)
        assert chat[-1]["content"] == "One." and convs["value"] == first
        assert model["value"] == "models/scoto.yaml"               # the model file of that conversation again
        box, text = app.ask_delete(first)
        assert box["visible"] and "first" in text
        box, chat, convs = app.delete_conversation(first)
        assert not box["visible"] and chat == [] and len(convs["choices"]) == 1
        box, text = app.ask_close()
        assert box["visible"] and "saved" in text
        _, url, _ = demo.launch(**opts)
        port = int(url.rstrip("/").rsplit(":", 1)[1])
        try:
            conf = json.loads(urllib.request.urlopen(url.rstrip("/") + "/config", timeout=30).read())
            labels = [c["props"].get("value") for c in conf["components"] if c.get("type") == "button"]
            assert "Light / dark" in labels and "Close HEPmate" in labels
            # a second start for the same work folder opens the running app instead
            other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            try:
                ui._instance_file(work).parent.mkdir(exist_ok=True)
                ui._instance_file(work).write_text(json.dumps({"pid": other.pid, "port": port}), encoding="utf-8")
                assert ui.running_instance(work) == {"pid": other.pid, "port": port}
                assert ui.ui_main(["--workspace", str(work), "--no-browser"]) == 0
            finally:
                other.kill()
                other.wait()
            assert ui.running_instance(work) is None                    # that process is gone: stale file
            # Close HEPmate stops the server
            box, farewell = app.close_app()
            assert "closed" in farewell
            assert _until(lambda: not demo.is_running, 10)
        finally:
            demo.close()
            s.close()


def _free_port():
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_language_switch(work, confdir, monkeypatch):
    gr = pytest.importorskip("gradio")
    from hepmate import i18n
    from hepmate.agent import ui
    monkeypatch.setenv("HEPMATE_LANG", "en")
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        out = app.choose_language("de")
        assert i18n.get_language() == "de" and out[-1] == "de"
        values = [u.get("value") for u in out[:len(app.texts)] if isinstance(u, dict)]
        assert "Senden" in values and "Neues Gespräch" in values
        labels = [u.get("label") for u in out[:len(app.texts)] if isinstance(u, dict)]
        assert "Aufträge" in labels                                   # a tab
        assert "Arbeitsordner" in out[len(app.texts) + len(app.dynamic)]
        assert ui.load_settings(work) == {"language": "de"}
        s.close()
    # the next start uses it, unless --lang was given
    i18n.resolve(None, work)
    assert ui.apply_saved_language(work) == "de"
    i18n.resolve("fr", work)
    assert ui.apply_saved_language(work) == "fr"
    i18n.resolve(None, None)
    i18n.set_language("en")


# ------------------------------------------------------------------ step (C2): models, chain, reports
FAKE_SPHENO = """#!/bin/sh
cp "$1" "$2.in"
printf 'Block MASS\\n 25 1.25E+02 # hh\\n 1001 2.00E+02 # etR\\n 1012 3.45E+02 # Chi_1\\n' > "$2"
"""


def _with_spheno(work):
    """models/scoto.yaml and a SPheno copy with a fake binary (no SARAH: its rows stay 'not run')."""
    import stat
    sp = work / "tools" / "SPheno"
    (sp / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (sp / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\n", encoding="utf-8")
    (sp / "bin").mkdir()
    b = sp / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_SPHENO, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    (work / "models" / "scoto.yaml").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    with open(work / "workspace.yaml", "a", encoding="utf-8") as fh:     # a program is configured only if listed
        fh.write("sarah: tools/SARAH\nspheno: tools/SPheno\n")


def test_language_models_from_the_interface(work, confdir, monkeypatch):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    from hepmate.agent.session import is_gemini
    for var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        url, key_box, env_box, note = app.form_preset("ollama")
        assert url["value"] == "http://localhost:11434/v1" and key_box["visible"] is False and "this computer" in note
        assert app.form_preset("gemini")[3].startswith("On the free tier of the Gemini API")
        models, msg = app.form_test("lab", "custom", "fake-model", llm.url, "", "")
        assert msg.startswith("✓") and models["choices"] == ["fake-model", "other"]
        assert "needs an API key" in app.form_test("c", "anthropic", "claude-x", "", "", "")[1]
        # a key typed in the page goes to the keyring only; here there is none, so it is not stored anywhere
        msg, key_box, llm_list, privacy, llm_id = app.form_save("lab", "custom", "other", llm.url, "sk-secret-123456", "",
                                                         "none", 120, "json", True, True)
        assert "saved" in msg and "could not be stored" in msg and key_box["value"] == ""
        text = cfg.config_file().read_text(encoding="utf-8")
        assert "sk-secret" not in text and "lab" in text
        entry = cfg.load()["models"]["lab"]
        assert entry == {"preset": "custom", "model": "other", "base_url": llm.url, "model_ids": ["other"],
                         "tool_mode": "json", "timeout": 120.0, "reasoning_effort": "none", "stream": False}
        assert cfg.load()["default"] == "lab" and s.model_name == "lab" and "lab" in llm_list["choices"]
        assert app.form_save("bad name", "custom", "m", llm.url, "", "", "", None, "auto", False, False)[0] \
            .startswith("✗")
        assert app.make_default("fake").startswith("✓") and cfg.load()["default"] == "fake"
        box, text = app.ask_remove_llm("lab")
        assert box["visible"] and "lab" in text
        box, llm_list, privacy, msg = app.remove_llm("lab")
        assert "lab" not in cfg.load()["models"] and s.model_name == "fake" and msg.startswith("✓")
        # the free tier of Gemini is named in the privacy line
        monkeypatch.setenv("GEMINI_API_KEY", "x" * 12)
        s.add_llm("g", "gemini", "gemini-x")
        s.set_model("g")
        assert is_gemini(s.model_entry) and "free tier of the Gemini API" in s.privacy()
        s.close()


@pytest.mark.posix_shell
def test_chain_tab_runs_a_stage_and_refreshes(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    from hepmate import runinfo
    _with_spheno(work)
    model = "models/scoto.yaml"
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        out = app.chain_panels(model)
        assert len(out) == 8 and "| – | SPheno · base | not run |  |" in out[0]
        assert "Not set up in this work folder (see Programs): micrOMEGAs · base, HiggsTools · base, MadGraph · base" in out[0]
        keys = [v for _, v in out[1]["choices"]]
        assert "spheno" in keys and "madgraph" not in keys           # MadGraph needs a process
        assert out[2] == "Command: `hepmate sarah models/scoto.yaml --run spheno`"   # the first one not up to date
        assert app.chain_command("spheno") == "Command: `hepmate spheno models/scoto.yaml --run`"
        app.run_stage("spheno", model)
        app.run_stage("spheno", model)                                 # already running: not started twice
        assert len(s.toolbox.jobs.jobs) == 1
        job = next(iter(s.toolbox.jobs.jobs.values()))
        assert job.argv[-2:] == ["--lang", "en"] and job.label == "hepmate spheno models/scoto.yaml --run"
        assert _until(lambda: job.status != "running", 60), job.tail
        assert job.returncode == 0, list(job.tail)
        tick = app.tick(None, 0, 0, model)
        assert tick[5] == 1 and "| ✓ | SPheno · base | up to date |" in tick[6]
        assert app.tick(None, 0, 1, model)[6] == gr.update()             # nothing new: no redraw
        led = runinfo.read_ledger(work / "results" / "ScotogenicHM")
        assert led["spheno"]["command"] == "spheno" and led["spheno"]["ok"]
        s.close()


@pytest.mark.posix_shell
def test_reports_tab(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    _with_spheno(work)
    model = "models/scoto.yaml"
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        app.chain_panels(model)
        state, choices, md, tex, files = app.report_panels(model)
        assert "No reports yet" in state and files is None
        app.make_reports(model, False)
        job = next(iter(s.toolbox.jobs.jobs.values()))
        assert "--out results/ScotogenicHM/report/report.md" in job.label
        assert _until(lambda: job.status != "running", 60) and job.returncode == 0, list(job.tail)
        app.chain_panels(model)
        state, choices, md, tex, files = app.report_panels(model)
        assert state.startswith("✓ Reports: up to date")
        assert choices["choices"] == ["report.md", "report.tex", "paper.tex"] and md.startswith("# Scotogenic")
        assert len(files) == 3 and tex["visible"] is False
        md, tex = app.report_view(model, "paper.tex")
        assert md == "" and tex["visible"] and "\\documentclass" in tex["value"]
        s.close()


def test_one_key_serves_the_models_of_the_same_service_and_the_form_loads_a_model(work, confdir, monkeypatch):
    """Changing from Opus to Sonnet is another entry (or the same one with another model id) and must not ask for
    the key again; selecting a model in the list fills the form with its settings."""
    import types
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    store = {}
    fake = types.ModuleType("keyring")
    fake.get_keyring = lambda: object()
    fake.get_password = lambda service, name: store.get((service, name))
    fake.set_password = lambda service, name, key: store.__setitem__((service, name), key)
    fake.delete_password = lambda service, name: store.pop((service, name))
    monkeypatch.setitem(sys.modules, "keyring", fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        app.form_save("opus", "anthropic", "claude-opus-x", "", "sk-ant-123456789", "", "", None, "auto", False, False)
        assert store == {("hepmate", "opus"): "sk-ant-123456789"}
        # a second entry of the same service, no key typed
        app.form_save("sonnet", "anthropic", "claude-sonnet-x", "", "", "", "", None, "auto", False, False)
        assert ("hepmate", "sonnet") not in store
        assert cfg.api_key("sonnet", cfg.load()["models"]["sonnet"]) == "sk-ant-123456789"
        # another service does not borrow it
        cfg.add_model("gem", "gemini", "gemini-x")
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        assert cfg.api_key("gem", cfg.load()["models"]["gem"]) is None
        # the form shows the chosen model; the key box stays empty
        out = app.form_load("sonnet")
        assert out[0]["value"] == "anthropic" and out[1]["value"] == "sonnet" and out[2]["value"] == "claude-sonnet-x"
        assert out[3]["value"] == "https://api.anthropic.com/v1" and out[4]["value"] == "" and out[4]["visible"]
        # same name, other model id: the entry is replaced and keeps working
        app.form_save("sonnet", "anthropic", "claude-opus-y", "", "", "", "", None, "auto", False, False)
        assert cfg.load()["models"]["sonnet"]["model"] == "claude-opus-y"
        # removing the entry that holds the key hands it to the one that stays
        app.remove_llm("opus")
        assert store == {("hepmate", "sonnet"): "sk-ant-123456789"}
        s.close()


def test_model_list_is_filled_from_the_server_when_opened(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        assert app.form_load("fake")[2]["choices"] == ["fake-model"]          # only the saved one at first
        upd = app.form_models("fake", "custom", "fake-model", llm.url, "", "")
        assert upd["choices"] == ["fake-model", "other"]
        with pytest.warns(UserWarning, match="cannot reach"):                        # the page shows the reason
            assert "choices" not in app.form_models("fake", "custom", "fake-model", "http://127.0.0.1:9/v1", "", "")
        s.close()


def test_service_and_model_are_chosen_in_the_sidebar(work, confdir):
    """One entry per service ('claude'); the model of that service (Opus, Sonnet...) is chosen next to it, without
    the form for adding models."""
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        assert app.llm_id_show("fake")["value"] == "fake-model"
        assert app.llm_id_list("fake")["choices"] == ["fake-model", "other"]         # asked to the server
        upd, privacy = app.pick_llm_id("fake", "other")
        assert upd["value"] == "other" and cfg.load()["models"]["fake"]["model"] == "other"
        assert s.model_entry["model"] == "other" and s.agent.provider.model == "other"
        assert cfg.load()["models"]["fake"]["base_url"] == llm.url                  # the rest of the entry stays
        upd, privacy = app.pick_llm_id("fake", "  ")                                # nothing chosen: nothing changes
        assert cfg.load()["models"]["fake"]["model"] == "other"
        s.close()


def test_rename_and_remove_keep_the_key_of_the_service(work, confdir, monkeypatch):
    import types
    store = {}
    fake = types.ModuleType("keyring")
    fake.get_keyring = lambda: object()
    fake.get_password = lambda service, name: store.get((service, name))
    fake.set_password = lambda service, name, key: store.__setitem__((service, name), key)
    fake.delete_password = lambda service, name: store.pop((service, name))
    monkeypatch.setitem(sys.modules, "keyring", fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg.add_model("claude", "anthropic", "claude-sonnet-x", make_default=True)
    cfg.add_model("local", "ollama", "qwen3:8b")
    cfg.store_key("claude", "sk-ant-123456789")
    cfg.rename_model("claude", "sonnet")
    d = cfg.load()
    assert list(d["models"]) == ["sonnet", "local"] and d["default"] == "sonnet"
    assert store == {("hepmate", "sonnet"): "sk-ant-123456789"}
    with pytest.raises(cfg.ConfigError):
        cfg.rename_model("sonnet", "local")
    cfg.add_model("opus", "anthropic", "claude-opus-x")
    cfg.remove_with_key("sonnet")                                  # the key goes to the model that stays
    assert store == {("hepmate", "opus"): "sk-ant-123456789"}
    assert cfg.api_key("opus", cfg.load()["models"]["opus"]) == "sk-ant-123456789"


def test_one_service_with_several_models(work, confdir, monkeypatch):
    """'claude' is one service; Opus and Sonnet are two models of it, chosen in Model; the service can be renamed."""
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-123456789")
    cfg.add_model("claude", "anthropic", "claude-opus-x", timeout=200)
    cfg.add_model("claude", "anthropic", "claude-sonnet-x")             # a second model of the same service
    e = cfg.load()["models"]["claude"]
    assert e["model"] == "claude-sonnet-x" and cfg.model_ids(e) == ["claude-opus-x", "claude-sonnet-x"]
    assert e["timeout"] == 200.0                                         # settings not given are kept
    cfg.add_model("claude", "openai", "gpt-x")                           # another service under that name replaces it
    assert cfg.model_ids(cfg.load()["models"]["claude"]) == ["gpt-x"]
    cfg.add_model("claude", "anthropic", "claude-opus-x")
    cfg.add_model("claude", "anthropic", "claude-sonnet-x")
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        s.set_model("claude")
        shown = app.llm_id_show("claude")
        assert shown["choices"] == ["claude-opus-x", "claude-sonnet-x"] and shown["value"] == "claude-sonnet-x"
        app.pick_llm_id("claude", "claude-opus-x")
        assert s.agent.provider.model == "claude-opus-x" and len(cfg.load()["models"]) == 2
        # taking a model out of the service; the last one cannot go
        upd, privacy, msg = app.forget_llm_id("claude", "claude-opus-x")
        assert msg.startswith("✓") and upd["choices"] == ["claude-sonnet-x"] and s.agent.provider.model == "claude-sonnet-x"
        assert app.forget_llm_id("claude", "claude-sonnet-x")[2].startswith("✗")
        # renaming the service in use
        names, box, msg = app.rename_llm("claude", "anthropic")
        assert msg.startswith("✓") and names["value"] == "anthropic" and box["value"] == ""
        assert "anthropic" in cfg.load()["models"] and "claude" not in cfg.load()["models"] and s.model_name == "anthropic"
        assert app.rename_llm("anthropic", "fake")[2].startswith("✗")                # the name is taken
        s.close()


def test_cli_adds_models_to_a_service_and_lists_them(work, confdir, monkeypatch):
    from hepmate.agent.chat import chat_main
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-123456789")
    assert chat_main(["--add", "claude", "--preset", "anthropic", "--model-id", "claude-opus-x"]) == 0
    assert chat_main(["--add", "claude", "--preset", "anthropic", "--model-id", "claude-sonnet-x"]) == 0
    assert cfg.model_ids(cfg.load()["models"]["claude"]) == ["claude-opus-x", "claude-sonnet-x"]
    assert chat_main(["--remove", "claude", "--model-id", "claude-opus-x"]) == 0
    assert cfg.model_ids(cfg.load()["models"]["claude"]) == ["claude-sonnet-x"]
    assert chat_main(["--rename", "claude", "anthropic"]) == 0 and "anthropic" in cfg.load()["models"]


# ------------------------------------------------------------------ files uploaded from the app (13 Dec 2026)
def test_uploads_go_to_exchange_and_are_told_once(work, confdir, tmp_path):
    from hepmate.agent import session as sess
    src = tmp_path / "in"
    src.mkdir()
    (src / "points.csv").write_text("lambda5,M_N\n1e-9,1000\n", encoding="utf-8")
    (src / "plot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    (src / "big.bin").write_bytes(b"x" * 10)
    script = [("text", "Seen."), ("text", "Again.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        a = s.upload(src / "points.csv")
        b = s.upload(src / "points.csv")                       # same name: never over the first copy
        c = s.upload(src / "plot.png", name="../../plot of μ→eγ.png")
        assert [a["path"], b["path"], c["path"]] == ["exchange/points.csv", "exchange/points-2.csv",
                                                     "exchange/plot_of_μ_eγ.png"]
        assert (work / "exchange" / "points-2.csv").read_text(encoding="utf-8").startswith("lambda5")
        assert (work / "exchange" / "plot_of_μ_eγ.png").read_bytes() == (src / "plot.png").read_bytes()
        assert not list((work / "exchange").glob(".*part"))
        with pytest.raises(ValueError):
            s.upload(src)                                        # a folder
        old = sess.MAX_UPLOAD_BYTES
        sess.MAX_UPLOAD_BYTES = 5
        try:
            with pytest.raises(ValueError):
                s.upload(src / "big.bin")
        finally:
            sess.MAX_UPLOAD_BYTES = old
        assert s.send("Use these points") and s.wait(30)
        sent = llm.requests[0]["messages"][-1]["content"]
        assert "the user uploaded into the work folder: exchange/points.csv (" in sent
        assert "exchange/plot_of_μ_eγ.png" in sent and "cannot see images" in sent
        chat = s.snapshot().chat
        assert chat[0]["content"].startswith("Use these points\n\n📎 `exchange/points.csv`")
        assert s.uploads == []
        assert s.send("and now?") and s.wait(30)                 # told once
        assert "uploaded" not in llm.requests[-1]["messages"][-1]["content"]
        s.upload(src / "points.csv")
        assert s.reset() and s.uploads == []                     # a new conversation forgets what was not sent
        s.close()


def test_attach_button_of_the_app(work, confdir, tmp_path):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    f = tmp_path / "table.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")
    with FakeLLM([("text", "ok")]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        assert app.uploads_line() == ""
        line = app.attach([str(f), str(tmp_path)])              # the folder is refused with a warning
        assert "`exchange/table.csv`" in line and (work / "exchange" / "table.csv").is_file()
        gen = app.send("look", None)
        for _ in gen:
            pass
        assert app.uploads_line() == ""
        s.close()


# ------------------------------------------------------------------ the app from another device (a phone)
def test_an_idle_page_follows_a_turn_started_elsewhere(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    script = [("tool", "hepmate", {"command": "clean", "args": ["--yes"]}), ("text", "Not deleted.")]
    with FakeLLM(script) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        app.build()
        page = app.view(s.snapshot())[-1]                     # the version an idle page has
        assert all(u == gr.update() for u in app.sync(page))  # nothing new: nothing is sent
        assert s.send("borra los results")                    # from another page
        assert _until(lambda: s.snapshot().pending is not None)
        out = app.sync(page)
        assert out[0][0]["content"] == "borra los results" and out[1]["visible"] and "clean --yes" in out[2]
        assert out[7] == gr.update()                          # the list of conversations waits for the end
        app.reject()                                          # answered on the idle page
        assert s.wait(30)
        end = app.sync(out[6])
        assert end[0][-1]["content"] == "Not deleted." and not end[1]["visible"]
        assert end[7]["value"] == s.conv_id
        assert all(u == gr.update() for u in app.sync(end[6]))
        s.close()


def test_close_from_another_device_warns(work, confdir):
    gr = pytest.importorskip("gradio")
    from hepmate.agent import ui
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr)
        assert "another device" in app.ask_close(True)[1] and "another device" not in app.ask_close(False)[1]
        s.close()


def test_password(work, confdir, monkeypatch, capsys):
    gr = pytest.importorskip("gradio")
    import getpass
    import os
    import stat
    import subprocess
    import urllib.error
    from hepmate.agent import ui, ui_password
    assert ui_password.checker() is None
    # chosen in a terminal, twice; not accepted from a pipe
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    assert ui.ui_main(["--set-password"]) == 2 and ui_password.checker() is None
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    for typed in (["short"], ["correct horse", "correct mouse"]):
        answers = iter(typed)
        monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))
        assert ui.ui_main(["--set-password"]) == 2 and ui_password.checker() is None
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "correct hórse")
    assert ui.ui_main(["--set-password"]) == 0
    f = ui_password.path()
    assert "correct" not in f.read_text(encoding="utf-8") + capsys.readouterr().out
    if os.name == "posix":
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    check = ui_password.checker()
    assert check("anyone", "correct hórse") and not check("anyone", "correct horse") and not check("anyone", None)
    # the app: closed without the password, and still recognized by a second start
    with FakeLLM([]) as llm:
        s = _session(work, llm)
        app = ui.App(s, gr, auth=check)
        demo = app.build()
        port = _free_port()
        demo.launch(**app.launch_options(port, quiet=True, prevent_thread_lock=True))
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/config", timeout=30)
            assert e.value.code == 401
            ui._instance_file(work).parent.mkdir(exist_ok=True)
            ui._instance_file(work).write_text(json.dumps({"pid": other.pid, "port": port}), encoding="utf-8")
            assert ui.running_instance(work) == {"pid": other.pid, "port": port}
        finally:
            other.kill()
            other.wait()
            demo.close()
            s.close()
    # a damaged file does not open the app without a password
    f.write_text("{}", encoding="utf-8")
    assert ui.ui_main(["--workspace", str(work), "--no-browser"]) == 2
    assert "--set-password" in capsys.readouterr().err
    assert ui.ui_main(["--remove-password"]) == 0 and ui_password.checker() is None
    assert ui.ui_main(["--remove-password"]) == 0
