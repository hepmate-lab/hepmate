"""The assistant's agent loop, the OpenAI-compatible client (over real HTTP, against a fake server), the model
configuration and `hepmate chat`."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_fakes import FakeLLM
from hepmate.agent import config as cfg
from hepmate.agent import prompt
from hepmate.agent.loop import Agent
from hepmate.agent.providers import Provider, ProviderError, parse_json_reply, to_json_mode
from hepmate.agent.tools import Toolbox

REPO = Path(__file__).resolve().parents[1]
SCOTO = (REPO / "examples" / "scotogenic.yaml").read_text(encoding="utf-8")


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
    # never read the user's real keyring: a key stored there for a model of the same name (e.g. "claude") would
    # be found by the tests (seen on 24 Nov 2026 after `hepmate chat --store-key claude`)
    monkeypatch.setitem(sys.modules, "keyring", None)
    return d


# ------------------------------------------------------------------ end to end
def test_write_model_and_check_end_to_end(work):
    """The short aptitude test, scripted: write the Scotogenic YAML, run the checks, answer."""
    script = [("tool", "load_skill", {"name": "write-model-yaml"}),
              ("tool", "write_file", {"path": "models/scoto.yaml", "content": SCOTO}),
              ("tool", "hepmate", {"command": "check", "args": ["models/scoto.yaml"], "wait": 120}),
              ("text", "All gauge anomalies cancel.")]
    with FakeLLM(script) as llm:
        events = []
        agent = Agent(Provider(llm.url, "fake-model", retries=0), Toolbox(work), prompt.build(work),
                      on_event=lambda kind, **d: events.append(kind))
        answer = agent.ask("Write the Scotogenic model and check it")
        assert answer == "All gauge anomalies cancel."
        assert (work / "models/scoto.yaml").read_text(encoding="utf-8") == SCOTO
        check = llm.tool_results()[-1]
        assert check["returncode"] == 0 and check["result"]["verdict"] == "all checks pass"
        first = llm.requests[0]
        assert first["model"] == "fake-model" and {t["function"]["name"] for t in first["tools"]} >= {
            "hepmate", "write_file", "load_skill"}
        system = first["messages"][0]["content"]
        assert "You have no shell" in system and "# Instructions (CLAUDE.md)" in system and "write-model-yaml" in system
        # the conversation sent back has the assistant tool calls and the tool results in the OpenAI format
        last = llm.requests[-1]["messages"]
        assert [m["role"] for m in last].count("tool") == 3
        assert all(m["tool_call_id"] for m in last if m["role"] == "tool")
        assert events.count("tool_start") == 3 and events.count("tool_end") == 3


def test_tool_errors_go_back_to_the_model(work):
    script = [("tool", "write_file", {"path": "results/x.txt", "content": "x"}),
              ("tool", "no_such_tool", {}),
              ("text", "done")]
    with FakeLLM(script) as llm:
        Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys").ask("go")
        errs = llm.tool_results()
        assert "read-only" in errs[0]["error"] and "unknown tool" in errs[1]["error"]


def test_step_limit(work):
    with FakeLLM([("tool", "list_jobs", {})] * 10) as llm:
        events = []
        a = Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys", max_steps=3,
                  on_event=lambda kind, **d: events.append(kind))
        assert "stopped after 3 steps" in a.ask("loop")          # the model asked for a tool again: the fixed note
        assert len(llm.requests) == 4 and "step_limit" in events
        last = llm.requests[-1]                                   # one more call, without tools, to wrap up
        assert "tools" not in last and last["messages"][-1]["content"].startswith("[automatic message] You have used "
                                                                                  "the 3 steps")


def test_step_limit_wrap_up(work):
    """At the step limit the model says where it stands (9 Dec 2026: the fixed note left the user without it)."""
    with FakeLLM([("tool", "list_jobs", {})] * 2 + [("text", "Scan 1 is running as job 4; the plot is left.")]) as llm:
        a = Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys", max_steps=2)
        assert a.ask("scan and plot") == "Scan 1 is running as job 4; the plot is left."
        assert len(llm.requests) == 3 and a.messages[-1] == {"role": "assistant",
                                                             "content": "Scan 1 is running as job 4; the plot is left."}


def test_silent_tool_calls_get_a_reminder(work):
    """9 Dec 2026: the assistant read documentation for a quarter of an hour without telling the user that it would
    not run the scan: after SILENT_STEPS steps of tool calls without a word, the last result carries a reminder."""
    from hepmate.agent.loop import SILENT_NOTE, SILENT_STEPS
    script = [("tool", "list_jobs", {})] * (SILENT_STEPS + 1) + [("text", "Not running: SPheno would run again.")]
    with FakeLLM(script) as llm:
        events = []
        a = Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys", max_steps=20,
                  on_event=lambda kind, **d: events.append(kind))
        assert a.ask("scan without SPheno") == "Not running: SPheno would run again."
        notes = [m for m in a.messages if m["role"] == "tool" and "[automatic note]" in m["content"]]
        assert len(notes) == 1 and events.count("silent_note") == 1
        assert SILENT_NOTE.format(SILENT_STEPS)[:40] in notes[0]["content"]
        assert notes[0] is [m for m in a.messages if m["role"] == "tool"][SILENT_STEPS - 1]


def test_the_prompt_asks_to_refuse_at_once_and_to_report(work):
    text = prompt.build(work)
    assert "answer at once, before reading documentation or running anything" in text
    assert "one sentence saying what you are going to do" in text


# ------------------------------------------------------------------ JSON mode
def test_auto_falls_back_to_json_mode(work):
    def answer(body):
        system = body["messages"][0]["content"]
        assert "tools" not in body and '{"tool": "<tool name>"' in system and "list_files:" in system
        if not any(m["role"] == "user" and m["content"].startswith("Result of the tool") for m in body["messages"]):
            return ("text", 'Sure.\n```json\n{"tool": "list_files", "arguments": {"path": "models"}}\n```')
        return ("text", '{"answer": "The folder is empty."}')

    with FakeLLM([answer, answer], reject_tools=True) as llm:
        prov = Provider(llm.url, "m", retries=0)
        switched = []
        prov.on_mode_change = lambda mode, why: switched.append(mode)
        assert Agent(prov, Toolbox(work), "sys").ask("what is in models?") == "The folder is empty."
        assert switched == ["json"] and prov.mode == "json"
        assert len(llm.requests) == 3                 # rejected native call + two JSON-mode calls
        roles = [m["role"] for m in llm.requests[-1]["messages"]]
        assert "tool" not in roles and roles == ["system", "user", "assistant", "user"]


def test_native_mode_does_not_fall_back(work):
    with FakeLLM([], reject_tools=True) as llm:
        with pytest.raises(ProviderError, match="400"):
            Agent(Provider(llm.url, "m", tool_mode="native", retries=0), Toolbox(work), "sys").ask("x")


def test_tool_call_written_in_the_text_is_recognised(work):
    script = [("text", '<tool_call>{"name": "list_jobs", "arguments": {}}</tool_call>'), ("text", "no jobs")]
    with FakeLLM(script) as llm:
        assert Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys").ask("jobs?") == "no jobs"
        assert llm.tool_results() == [{"jobs": []}]


def test_parse_json_reply():
    names = {"hepmate", "read_file"}
    assert parse_json_reply('{"tool": "read_file", "arguments": {"path": "a"}}', names) == \
        ("tool", "read_file", {"path": "a"})
    assert parse_json_reply('text {"function": {"name": "hepmate", "arguments": "{\\"command\\": \\"doctor\\"}"}}',
                            names) == ("tool", "hepmate", {"command": "doctor"})
    assert parse_json_reply('{"answer": "hi"}', names) == ("answer", "hi")
    assert parse_json_reply('the set {a, b} and {"tool": "rm"}', names) is None
    assert parse_json_reply("no json", names) is None


def test_to_json_mode_translates_the_conversation():
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "1", "type": "function", "function": {"name": "t", "arguments": '{"a": 1}'}}]},
            {"role": "tool", "tool_call_id": "1", "name": "t", "content": '{"r": 2}'},
            {"role": "user", "content": "again"}]
    tools = [{"type": "function", "function": {"name": "t", "description": "D", "parameters": {"type": "object"}}}]
    out = to_json_mode(msgs, tools)
    assert [m["role"] for m in out] == ["system", "user", "assistant", "user"]
    assert json.loads(out[2]["content"]) == {"tool": "t", "arguments": {"a": 1}}
    assert out[3]["content"].startswith("Result of the tool t") and out[3]["content"].endswith("again")


# ------------------------------------------------------------------ HTTP details
def test_key_header_retries_and_errors(work):
    with FakeLLM([("status", 503, "busy"), ("text", "ok")], key="sk-test-1234") as llm:
        p = Provider(llm.url, "m", api_key="sk-test-1234", retries=1)
        p_sleep = __import__("time").sleep
        import hepmate.agent.providers as pv
        pv.time.sleep = lambda s: None
        try:
            assert Agent(p, Toolbox(work), "sys").ask("hi") == "ok"
        finally:
            pv.time.sleep = p_sleep
        assert llm.headers[-1]["Authorization"] == "Bearer sk-test-1234"
    with FakeLLM([], key="right") as llm:
        with pytest.raises(ProviderError, match="401.*invalid key"):
            Provider(llm.url, "m", api_key="wrong", retries=0).complete([{"role": "user", "content": "x"}], [])
    with pytest.raises(ProviderError, match="cannot reach|no answer"):       # Windows waits instead of refusing
        Provider("http://127.0.0.1:9/v1", "m", retries=0, timeout=2).complete([], [])
    with FakeLLM([]) as llm:
        assert Provider(llm.url, "m").list_models() == ["fake-model", "other"]
    # Anthropic's GET /v1/models answers 400 without the API version (seen on 28 Nov 2026); other servers get none
    h = Provider("https://api.anthropic.com/v1", "m", api_key="k")._headers()
    assert h["anthropic-version"] == "2023-06-01" and h["Authorization"] == "Bearer k"
    assert "anthropic-version" not in Provider("http://127.0.0.1:11434/v1", "m")._headers()


def test_trimming_keeps_the_latest_results(work):
    a = Agent(None, Toolbox(work), "sys", max_context_chars=3000)
    for i in range(6):
        a.messages += [{"role": "user", "content": f"q{i}"},
                       {"role": "assistant", "content": None, "tool_calls": [
                           {"id": str(i), "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
                       {"role": "tool", "tool_call_id": str(i), "name": "x", "content": "r" * 900},
                       {"role": "assistant", "content": f"a{i}"}]
    a.trim()
    assert a.size() <= 3000 and a.messages[0]["content"] == "sys"
    assert a.messages[-1]["content"] == "a5" and a.messages[-2]["content"] == "r" * 900
    roles = [m["role"] for m in a.messages]
    assert roles[1] == "user"                       # no orphan tool results
    # every request of the user is kept (9 Dec 2026: dropping whole exchanges made the assistant forget them)
    assert [m["content"] for m in a.messages if m["role"] == "user"] == [f"q{i}" for i in range(6)]
    assert [m["content"] for m in a.messages if m["role"] == "assistant" and not m.get("tool_calls")][:2] == ["a0", "a1"]
    # no tool call is left without its result
    calls = {c["id"] for m in a.messages for c in m.get("tool_calls") or []}
    assert calls == {m["tool_call_id"] for m in a.messages if m["role"] == "tool"}


def test_trimming_shortens_old_answers_before_any_request(work):
    a = Agent(None, Toolbox(work), "sys", max_context_chars=2500)
    for i in range(5):
        a.messages += [{"role": "user", "content": f"request {i}: keep the plots in exchange/"},
                       {"role": "assistant", "content": "x" * 1500}]
    a.messages.append({"role": "user", "content": "now"})
    a.trim()
    assert a.size() <= 2500
    assert [m["content"] for m in a.messages if m["role"] == "user"][:5] == [
        f"request {i}: keep the plots in exchange/" for i in range(5)]


def test_limits_by_model():
    assert cfg.limits({"preset": "anthropic", "model": "claude-opus-5-5"}) == cfg.CLOUD_LIMITS
    assert cfg.limits({"preset": "ollama", "model": "qwen3:14b"}) == cfg.LOCAL_LIMITS
    assert cfg.limits({"preset": "custom", "base_url": "http://gpu:8000/v1", "model": "m"}) == cfg.LOCAL_LIMITS
    assert cfg.limits({"preset": "openai", "base_url": "http://localhost:8000/v1"}) == cfg.LOCAL_LIMITS
    assert cfg.limits({"preset": "gemini", "max_steps": 90, "max_context_chars": "200000"}) == {
        "max_context_chars": 200000, "max_tool_chars": 20000, "max_steps": 90}


# ------------------------------------------------------------------ configuration
def test_config_choice_keys_and_privacy(confdir, monkeypatch):
    with pytest.raises(cfg.ConfigError, match="no language model"):
        cfg.choose()
    cfg.add_model("local", "ollama", "qwen3:14b")
    cfg.add_model("claude", "anthropic", "claude-x")
    assert cfg.load()["default"] == "local"                       # the first one becomes the default
    cfg.add_model("lab", "custom", "m", base_url="http://gpu:8000/v1", api_key_env="LAB_KEY", make_default=True)
    assert cfg.choose()[0] == "lab"
    assert cfg.choose(workspace_settings={"model": "claude"})[0] == "claude"
    assert cfg.choose("local", {"model": "claude"})[0] == "local"
    assert cfg.privacy_line(cfg.choose("local")[1]) == ("local", "http://localhost:11434/v1")
    assert cfg.privacy_line(cfg.choose("claude")[1]) == ("cloud", "api.anthropic.com")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(cfg.ConfigError, match="ANTHROPIC_API_KEY"):
        cfg.make_provider(*cfg.choose("claude"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-9876")
    p = cfg.make_provider(*cfg.choose("claude"))
    assert p.api_key == "sk-ant-secret-9876" and p.base_url == "https://api.anthropic.com/v1"
    assert cfg.masked("sk-ant-secret-9876") == "…9876"
    assert cfg.make_provider(*cfg.choose("local")).api_key is None       # local: no key needed
    text = cfg.config_file().read_text(encoding="utf-8")
    assert "secret" not in text
    assert os.name == "nt" or oct(cfg.config_file().stat().st_mode)[-3:] == "600"     # no such modes on Windows
    with pytest.raises(cfg.ConfigError, match="needs --base-url"):
        cfg.add_model("x", "custom", "m")
    cfg.remove_model("lab")
    assert cfg.load()["default"] == "local"


# ------------------------------------------------------------------ hepmate chat
def _run_chat(args, work, confdir, **env):
    e = {**os.environ, "PYTHONPATH": str(REPO), "HEPMATE_CONFIG_DIR": str(confdir),
         "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring", **env}        # not the user's keyring
    e.pop("HEPMATE_LANG", None)
    return subprocess.run([sys.executable, "-m", "hepmate", "chat", *args], cwd=work, env=e, capture_output=True,
                          text=True, encoding="utf-8", timeout=300, stdin=subprocess.DEVNULL)


def test_chat_command(work, confdir):
    p = _run_chat(["-m", "hola"], work, confdir)
    assert p.returncode == 2 and "hepmate chat --add" in p.stderr
    with FakeLLM([("tool", "hepmate", {"command": "clean", "args": ["--yes"]}),
                  ("text", "No he borrado nada.")]) as llm:
        assert _run_chat(["--add", "fake", "--preset", "custom", "--base-url", llm.url, "--model-id", "fake-model"],
                         work, confdir).returncode == 0
        ls = _run_chat(["--list"], work, confdir)
        assert "* fake" in ls.stdout and "local" in ls.stdout.lower()
        assert "fake-model" in _run_chat(["--ping"], work, confdir).stdout
        p = _run_chat(["-m", "borra los results"], work, confdir)
        assert p.returncode == 0, p.stderr
        assert p.stdout.strip() == "No he borrado nada."
        # Spanish interface (language: es in workspace.yaml); no terminal, so the confirmation is declined
        assert "Asistente de HEPmate" in p.stderr and "no se confirma" in p.stderr
        assert "did not confirm" in llm.tool_results()[-1]["error"]


def test_interrupted_tool_calls_are_answered_before_the_next_message(work):
    with FakeLLM([("text", "ok")]) as llm:
        a = Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys")
        a.messages += [{"role": "user", "content": "q"},
                       {"role": "assistant", "content": None, "tool_calls": [
                           {"id": "a", "type": "function", "function": {"name": "list_jobs", "arguments": "{}"}},
                           {"id": "b", "type": "function", "function": {"name": "list_jobs", "arguments": "{}"}}]},
                       {"role": "tool", "tool_call_id": "a", "name": "list_jobs", "content": "{}"}]
        assert a.ask("again") == "ok"
        tools = [m for m in llm.requests[0]["messages"] if m["role"] == "tool"]
        assert [m["tool_call_id"] for m in tools] == ["a", "b"] and "interrupted" in tools[1]["content"]


def test_json_example_inside_prose_is_not_a_tool_call(work):
    text = 'To read a file I would send {"name": "read_file", "arguments": {"path": "x"}}, but there is no need.'
    with FakeLLM([("text", text)]) as llm:
        assert Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys").ask("explain") == text
        assert len(llm.requests) == 1


# ------------------------------------------------------------------ streaming, timeouts, reasoning
def test_streaming_text_and_reasoning(work):
    script = [("think", "The user wants the jobs.", "Let me look at the jobs that are running now."), ("tool", "list_jobs", {}),
              ("think", "Nothing runs.", "There are no jobs running at the moment.")]
    with FakeLLM(script) as llm:
        seen = []
        a = Agent(Provider(llm.url, "m", retries=0), Toolbox(work), "sys",
                  on_event=lambda kind, **d: seen.append((kind, d.get("part"), d.get("text"))))
        assert a.ask("jobs?") == "Let me look at the jobs that are running now."                  # no tool call in the first reply: final answer
        assert a.last_shown
        reasoning = "".join(t for k, p, t in seen if k == "delta" and p == "reasoning")
        content = "".join(t for k, p, t in seen if k == "delta" and p == "content")
        assert reasoning == "The user wants the jobs." and content == "Let me look at the jobs that are running now."
        assert len([1 for k, p, t in seen if k == "delta" and p == "content"]) > 1          # in pieces
        # the reasoning never enters the conversation sent back to the server
        assert a.messages[-1] == {"role": "assistant", "content": "Let me look at the jobs that are running now."}
        assert all("The user wants" not in json.dumps(m) for m in a.messages)
        assert a.ask("and now?") == "There are no jobs running at the moment."
        assert llm.tool_results() == [{"jobs": []}] and llm.requests[0]["stream"] is True


def test_think_tags_are_not_content(work):
    with FakeLLM([("text", "<think>hmm, short</think>Hola.")] * 2) as llm:
        for stream in (True, False):
            seen = []
            a = Agent(Provider(llm.url, "m", retries=0, stream=stream), Toolbox(work), "sys",
                      on_event=lambda kind, **d: seen.append((d.get("part"), d.get("text"))))
            assert a.ask("hi") == "Hola."
            if stream:
                assert "".join(t for p, t in seen if p == "reasoning") == "hmm, short"
        assert "stream" not in llm.requests[1]


def test_timeout_is_not_retried(work):
    import time
    with FakeLLM([("text", "late")], delay=3) as llm:
        t0 = time.time()
        with pytest.raises(ProviderError) as e:
            Provider(llm.url, "m", retries=2, timeout=1).complete([{"role": "user", "content": "x"}], [])
        assert e.value.kind == "timeout" and "for 1 s" in str(e.value)
        assert len(llm.requests) == 1 and time.time() - t0 < 2.9


def test_reasoning_effort_and_no_stream_reach_the_server(work):
    with FakeLLM([("text", "ok")]) as llm:
        p = Provider(llm.url, "m", stream=False, reasoning_effort="none")
        assert p.complete([{"role": "user", "content": "x"}], []).content == "ok"
        assert llm.requests[0]["reasoning_effort"] == "none" and "stream" not in llm.requests[0]


def test_json_mode_does_not_show_the_json(work):
    replies = ['{"tool": "list_jobs", "arguments": {}}', '{"answer": "No jobs."}']
    with FakeLLM([("text", replies[0]), ("text", replies[1])]) as llm:
        seen = []
        a = Agent(Provider(llm.url, "m", tool_mode="json", retries=0), Toolbox(work), "sys",
                  on_event=lambda kind, **d: seen.append((d.get("part"), d.get("text"))))
        assert a.ask("jobs?") == "No jobs." and not a.last_shown
        assert not [t for p, t in seen if p == "content"]


def test_config_timeout_and_reasoning_defaults(confdir):
    cfg.add_model("local", "ollama", "qwen3:8b", reasoning_effort="none")
    cfg.add_model("slow", "ollama", "qwen3:14b", timeout=1800)
    cfg.add_model("cloud", "openai", "gpt-x", stream=False)
    os.environ["OPENAI_API_KEY"] = "sk-x"
    try:
        loc, slow, cloud = (cfg.make_provider(*cfg.choose(n)) for n in ("local", "slow", "cloud"))
    finally:
        del os.environ["OPENAI_API_KEY"]
    assert (loc.timeout, loc.reasoning_effort, loc.stream) == (cfg.LOCAL_TIMEOUT, "none", True)
    assert slow.timeout == 1800 and cloud.timeout == cfg.CLOUD_TIMEOUT and cloud.stream is False
    with pytest.raises(cfg.ConfigError, match="positive"):
        cfg.add_model("bad", "ollama", "m", timeout=-1)


def test_chat_timeout_hint(work, confdir):
    with FakeLLM([("text", "late")], delay=4) as llm:
        assert _run_chat(["--add", "slow", "--preset", "custom", "--base-url", llm.url, "--model-id", "m",
                          "--timeout", "1"], work, confdir).returncode == 0
        p = _run_chat(["-m", "hola"], work, confdir)
        assert p.returncode == 1 and "--timeout 1800" in p.stderr and "--reasoning-effort none" in p.stderr
        assert len(llm.requests) == 1


# ------------------------------------------------------------------ Gemini's compatibility layer
SIG = {"google": {"thought_signature": "c2lnbmF0dXJl"}}


def _gemini_like(body):
    """Like Gemini: a replayed tool call without its thought signature is rejected with a 400 in a list."""
    for m in body["messages"]:
        for c in m.get("tool_calls") or []:
            if c.get("extra_content") != SIG:
                return ("raw", 400, [{"error": {"code": 400, "status": "INVALID_ARGUMENT", "message":
                        "Function call is missing a thought_signature in functionCall parts."}}])
    return ("text", "Done: the checks pass.")


@pytest.mark.parametrize("stream", [True, False])
def test_gemini_thought_signature_sent_back(work, stream):
    with FakeLLM([("tool", "list_files", {"path": "models"}, SIG), _gemini_like]) as llm:
        from hepmate.agent.providers import Provider
        from hepmate.agent.tools import Toolbox
        agent = Agent(Provider(llm.url, "gemini-x", stream=stream), Toolbox(work), "system")
        assert agent.ask("list the models") == "Done: the checks pass."
        replayed = [c for m in llm.requests[1]["messages"] for c in m.get("tool_calls") or []]
        assert replayed and replayed[0]["extra_content"] == SIG and "tools" in llm.requests[1]


def test_no_json_mode_after_a_native_call_worked(work):
    """A 400 that mentions functions, after native tool calls have worked, is an error, not "no tool support"."""
    from hepmate.agent.providers import Provider, ProviderError
    from hepmate.agent.tools import Toolbox
    bad = ("raw", 400, [{"error": {"code": 400, "message": "Function call is missing a thought_signature."}}])
    with FakeLLM([("tool", "list_files", {"path": "models"}), bad]) as llm:
        p = Provider(llm.url, "gemini-x")
        changes = []
        p.on_mode_change = lambda mode, why: changes.append(mode)
        with pytest.raises(ProviderError, match="^HTTP 400 .*: Function call is missing a thought_signature"):
            Agent(p, Toolbox(work), "system").ask("list the models")
        assert p.mode == "native" and not changes


def test_retry_after_is_honoured(work):
    from hepmate.agent.providers import Provider
    busy = ("raw", 503, [{"error": {"code": 503, "message": "high demand"}}], {"Retry-After": "1"})
    with FakeLLM([busy, ("text", "ok")]) as llm:
        t0 = time.monotonic()
        assert Provider(llm.url, "m").complete([{"role": "user", "content": "hi"}], None).content == "ok"
        assert 0.9 <= time.monotonic() - t0 < 2.0              # 1 s from the header, not the default 2 s


def test_keyring_problems_are_reported(confdir, monkeypatch):
    """A keyring that cannot be read is named in the error instead of a bare 'no key'."""
    import types
    cfg.add_model("claude", "anthropic", "claude-x")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    class Locked:
        def get_password(self, service, name):
            raise RuntimeError("keyring is locked")

        def set_password(self, *a):
            raise RuntimeError("keyring is locked")

    fake = types.SimpleNamespace(get_keyring=lambda: Locked(), get_password=Locked().get_password,
                                 set_password=Locked().set_password)
    monkeypatch.setitem(sys.modules, "keyring", fake)
    with pytest.raises(cfg.ConfigError, match="could not be read .*locked"):
        cfg.make_provider(*cfg.choose("claude"))
    with pytest.raises(cfg.ConfigError, match="could not store the key"):
        cfg.store_key("claude", "sk-x")
    Fail = type("Keyring", (), {"__module__": "keyring.backends.fail"})
    fake.get_keyring = lambda: Fail()
    assert cfg.api_key("claude", cfg.choose("claude")[1]) is None
    assert "no usable system keyring" in cfg.keyring_problem("claude")
    fake.get_keyring, fake.get_password = (lambda: object()), (lambda s, n: "sk-from-keyring")
    assert cfg.api_key("claude", cfg.choose("claude")[1]) == "sk-from-keyring" and not cfg.keyring_problem("claude")


def test_stop_closes_the_request_of_a_model_that_has_not_answered_yet(work):
    """A local model on a CPU can take minutes before the first token: Stop must not wait for it, and must close
    the connection so that the server stops computing."""
    import socket
    import threading
    from hepmate.agent.loop import Cancelled
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    closed = threading.Event()

    def serve():
        conn, _ = srv.accept()
        conn.settimeout(20)
        try:
            while conn.recv(65536):          # reads the request, sends nothing, notices the client leaving
                pass
        except OSError:
            pass
        closed.set()
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    provider = Provider(f"http://127.0.0.1:{srv.getsockname()[1]}/v1", "m", timeout=60, retries=2)
    agent = Agent(provider, Toolbox(work, "es"), "system")
    threading.Timer(0.7, agent.cancel).start()
    t0 = time.time()
    with pytest.raises(Cancelled):
        agent.ask("hello")
    assert time.time() - t0 < 10               # not the 60 s of the timeout
    assert closed.wait(5)                      # the server saw the connection close
    srv.close()


def test_jobs_note():
    """Sent with each message of the user: running jobs every time, ended ones once."""
    from types import SimpleNamespace
    from hepmate.agent.jobs import note, RUNNING, DONE
    jobs = {"7": SimpleNamespace(id="7", status=RUNNING, seconds=125.4, returncode=None, label="hepmate scan zb.yaml"),
            "6": SimpleNamespace(id="6", status=DONE, seconds=3.5, returncode=0, label="hepmate zb.yaml")}
    mgr, seen = SimpleNamespace(jobs=jobs), set()
    first = note(mgr, seen)
    assert first.startswith("[automatic note: background jobs") and "job 7 running for 125 s: hepmate scan zb.yaml" in first
    assert "job 6 ended (return code 0, 3.5 s): hepmate zb.yaml" in first
    second = note(mgr, seen)
    assert "job 6" not in second and "job 7 running" in second
    assert note(SimpleNamespace(jobs={}), set()) == ""


def test_progress_of_a_scan_job():
    """The point lines of a scan ('  [12/40] ok ...') give the bar of the jobs panel of the app."""
    from hepmate import i18n
    from hepmate.agent.jobs import Job
    old = i18n.get_language()
    i18n.set_language("en")                                     # another test may have left Spanish
    j = Job.__new__(Job)
    j.progress, j.tail, j.warnings = None, [], []
    assert j.progress_text() == ""
    j._line(b"  [ 1/6] ok   mu_eta2=1e+06")                    # the screening of the smelli sectors
    j._line(b"  [ 6/6] ok   mu_eta2=1e+06")
    for i in range(1, 11):
        j._line(f"  [ {i:>2}/40] ok             mu_eta2=1e+06   BR(mu->egamma)=1e-13".encode())
    assert j.progress["n"] == 40 and j.progress["i"] == 10
    # 10 points in 100 s: 30 left, about 5 min (with 90 s the estimate was 4.5 min exactly where the clock does not
    # move between the lines, as on Windows, and rounds to 4)
    j.progress["t0"] -= 100
    assert j.progress_text() == "▰▰▰▱▱▱▱▱▱▱▱▱ 10/40 · ~5 min"
    j._line(b"  [  12] ok             M_N[1]=1000  mu_eta2=1e+06  chi2=3.2")   # a profile: no total
    assert j.progress_text() == "12 points"
    j._line(b"not a point line [3/4] ")
    assert j.progress["i"] == 12
    i18n.set_language(old)
