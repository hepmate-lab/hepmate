"""``hepmate chat``: the HEPmate assistant in a terminal (the graphical interface uses the same loop)."""
import argparse
import getpass
import json
import sys

from ..system import stdin_is_terminal
from ..i18n import t
from . import config as cfg
from .providers import PRESETS, TOOL_MODES, ProviderError

EXAMPLES = """\
examples:
  hepmate chat --add local --preset ollama --model-id qwen3:8b --reasoning-effort none --default
  hepmate chat --add claude --preset anthropic --model-id claude-sonnet-5-5     (key in ANTHROPIC_API_KEY)
  hepmate chat --add claude --preset anthropic --model-id claude-opus-5-5       (a second model of 'claude')
  hepmate chat                      (in the work folder)
  hepmate chat --model claude -m "Run the checks of models/scoto.yaml"
"""


def parser():
    ap = argparse.ArgumentParser(prog="hepmate chat", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=t("Talk to the HEPmate assistant with a language model, local or in "
                                               "the cloud. The models are configured once in "
                                               "~/.config/hepmate/assistant.yaml."),
                                 epilog=EXAMPLES)
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--model", help=t("configured model to use (def.: 'assistant: model:' in workspace.yaml, "
                                      "or the default)"))
    ap.add_argument("-m", "--message", help=t("send one message, print the answer and exit"))
    ap.add_argument("--wait", type=int, default=60,
                    help=t("seconds a command may run before it continues in the background (def. 60)"))
    ap.add_argument("--max-steps", type=int, default=None,
                    help=t("maximum steps (model calls) per message (def.: 25 for a local model, 60 for one in the "
                           "cloud, or max_steps of the model's entry)"))
    g = ap.add_argument_group(t("configuration of the models"))
    g.add_argument("--list", action="store_true", help=t("list the configured models"))
    g.add_argument("--add", metavar="NAME", help=t("add a service under this name, or add the model of --model-id to the "
                                                       "service of that name (it becomes the one in use)"))
    g.add_argument("--preset", choices=list(PRESETS), help=t("kind of server for --add"))
    g.add_argument("--model-id", help=t("name of the model on the server, for --add (e.g. qwen3:14b)"))
    g.add_argument("--base-url", help=t("address of the server, for --add (def.: that of the preset)"))
    g.add_argument("--key-env", help=t("environment variable with the API key, for --add (def.: that of the "
                                       "preset)"))
    g.add_argument("--tool-mode", choices=list(TOOL_MODES), help=t("tool calling: auto, native or json (def. auto)"))
    g.add_argument("--timeout", type=float, help=t("for --add: seconds to wait without receiving anything from the "
                                                   "model, the first word included (def. 900 local, 300 cloud)"))
    g.add_argument("--reasoning-effort", help=t("for --add: thinking of the model, passed to the server (e.g. none "
                                                "to switch it off in Ollama, where the model allows it)"))
    g.add_argument("--no-stream", action="store_true", help=t("for --add: wait for whole answers instead of "
                                                              "receiving them as they are written"))
    g.add_argument("--default", action="store_true", help=t("with --add: make it the default model"))
    g.add_argument("--set-default", metavar="NAME", help=t("make this model the default"))
    g.add_argument("--remove", metavar="NAME", help=t("remove a service from the configuration; with --model-id, only that "
                                                         "model of the service"))
    g.add_argument("--rename", nargs=2, metavar=("OLD", "NEW"), help=t("give a model another name (settings, "
                                                                       "default and key are kept)"))
    g.add_argument("--store-key", metavar="NAME", help=t("store the API key of a model in the system keyring "
                                                         "(asked without echo)"))
    g.add_argument("--ping", action="store_true", help=t("check that the server of the model answers, and list "
                                                         "its models"))
    return ap


def chat_main(argv):
    a = parser().parse_args(argv)
    try:
        r = _config_actions(a)
        if r is not None:
            return r
        return _chat(a)
    except cfg.ConfigError as e:
        print(f"✗ {e}", file=sys.stderr)
        if not cfg.load()["models"]:
            print(t("No language model is configured yet. For example:\n  hepmate chat --add local --preset ollama "
                    "--model-id qwen3:14b --default"), file=sys.stderr)
        return 2


def _config_actions(a):
    if a.add:
        if not (a.preset and a.model_id):
            raise cfg.ConfigError(t("--add needs --preset and --model-id"))
        f = cfg.add_model(a.add, a.preset, a.model_id, a.base_url, a.key_env, a.tool_mode, a.default,
                          timeout=a.timeout, reasoning_effort=a.reasoning_effort,
                          stream=False if a.no_stream else None)
        print(t("Model '{0}' saved in {1}", a.add, f))
        return 0
    if a.set_default:
        cfg.set_default(a.set_default)
        print(t("Default model: {0}", a.set_default))
        return 0
    if a.remove and a.model_id:
        cfg.forget_model_id(a.remove, a.model_id)
        print(t("'{0}' removed from the models of '{1}'", a.model_id, a.remove))
        return 0
    if a.remove:
        cfg.remove_with_key(a.remove)
        print(t("Model '{0}' removed", a.remove))
        return 0
    if a.rename:
        cfg.rename_model(*a.rename)
        print(t("Service '{0}' is now called '{1}'", *a.rename))
        return 0
    if a.store_key:
        cfg.choose(a.store_key)
        key = getpass.getpass(t("API key for '{0}' (not shown): ", a.store_key)).strip()
        if not key:
            print(t("Nothing stored."))
            return 1
        cfg.store_key(a.store_key, key)
        print(t("Key stored in the system keyring ({0}).", cfg.masked(key)))
        return 0
    if a.list:
        d = cfg.load()
        if not d["models"]:
            print(t("No model configured ({0}).", cfg.config_file()))
            return 0
        for name, e in d["models"].items():
            kind, where = cfg.privacy_line(e)
            mark = "*" if name == d.get("default") else " "
            key = cfg.masked(cfg.api_key(name, e)) if cfg.key_env(e) else "-"
            if cfg.keyring_problem(name):
                key += f" ({cfg.keyring_problem(name)})"
            print(f"{mark} {name:14s} {e.get('preset', ''):10s} {e.get('model', ''):28s} "
                  f"{(t('local (this computer)') if kind == 'local' else t('cloud')) + ': ' + where:48s} {t('key')}: {key}")
            others = [m for m in cfg.model_ids(e) if m != e.get("model")]
            if others:
                print(" " * 27 + t("also: {0}", ", ".join(others)))
            from . import aptitude
            for m in [e.get("model")] + others:
                res = aptitude.load_result(name, m) if m else None
                if res:
                    print(" " * 27 + (f"{m}: " if others else "") + aptitude.short_text(res))
        print(t("(* = default; file {0})", cfg.config_file()))
        return 0
    if a.ping:
        from .tools import assistant_settings
        ws = _work_folder(a, required=False)
        name, entry = cfg.choose(a.model, assistant_settings(ws.root) if ws else None)
        prov = cfg.make_provider(name, entry)
        try:
            models = prov.list_models()
        except ProviderError as e:
            print(f"✗ {name}: {e}")
            return 1
        print(t("✓ {0} answers at {1}", name, prov.base_url))
        if models:
            print(t("  Models there: {0}", ", ".join(m for m in models[:30] if m)))
            if entry["model"] not in models:
                print(t("  ⚠ '{0}' is not in that list", entry["model"]))
        return 0
    return None


def _work_folder(a, required=True):
    from ..workspace import find_workspace, load_workspace
    ws = load_workspace(a.workspace) if a.workspace else find_workspace()
    if ws is None and required:
        raise cfg.ConfigError(t("the assistant works in a work folder (workspace.yaml): run it there, or use "
                                "--workspace (create one with hepmate init)"))
    return ws


def _chat(a):
    from . import prompt
    from .loop import Agent
    from .tools import Toolbox, assistant_settings
    ws = _work_folder(a)
    settings = assistant_settings(ws.root)
    name, entry = cfg.choose(a.model, settings)
    provider = cfg.make_provider(name, entry)
    lim = cfg.limits(entry)                             # local or cloud model, or what the entry sets
    toolbox = Toolbox(ws.root, max_chars=lim["max_tool_chars"], default_wait=a.wait, settings=settings)
    interactive = a.message is None
    err = sys.stderr
    kind, where = cfg.privacy_line(entry)
    print(t("HEPmate assistant · model {0} ({1}) · work folder {2}", name, entry["model"], ws.root), file=err)
    print("  " + (t("Local model at {0}: the conversation stays on this computer.", where) if kind == "local" else
                  t("Cloud model ({0}): your messages and the results the assistant reads are sent to {0}.", where)),
          file=err)
    provider.on_mode_change = lambda mode, why: print(
        t("  ℹ The model does not accept native tool calls; switching to JSON mode ({0}).", why[:120]), file=err)
    printer = _Printer(err)
    agent = Agent(provider, toolbox, prompt.build(ws.root), confirm=_confirm, on_event=printer,
                  max_steps=a.max_steps or lim["max_steps"], max_context_chars=lim["max_context_chars"])
    try:
        if not interactive:
            return _one(agent, a.message, printer)
        print(t("  Write your request; /exit to leave, /reset to start again, /jobs for the running jobs."), file=err)
        try:
            import readline  # noqa: F401  (line editing and history)
        except ImportError:
            pass
        while True:
            try:
                text = input("\n› ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not text:
                continue
            if text in ("/exit", "/quit", "/salir"):
                break
            if text == "/reset":
                agent.reset()
                print(t("  Conversation cleared."), file=err)
                continue
            if text == "/jobs":
                print(json.dumps(toolbox.call("list_jobs", {}), indent=1, ensure_ascii=False), file=err)
                continue
            _one(agent, text, printer)
        if toolbox.jobs.running():
            print(t("  Stopping {0} running job(s)…", len(toolbox.jobs.running())), file=err)
        return 0
    finally:
        toolbox.close()


def _one(agent, text, printer):
    from .jobs import note as jobs_note
    reported = agent.__dict__.setdefault("_reported_jobs", set())
    jobs = jobs_note(agent.toolbox.jobs, reported)          # what runs in the background
    try:
        answer = agent.ask(text + ("\n\n" + jobs if jobs else ""))
    except ProviderError as e:
        printer.newline()
        print(t("✗ The language model failed: {0}", e), file=sys.stderr)
        if getattr(e, "kind", None) == "timeout":
            print(t("  A local model on a CPU can need minutes per step. Options: a longer wait (hepmate chat --add "
                    "NAME ... --timeout 1800), no thinking (--reasoning-effort none), a smaller model, or a cloud "
                    "model."), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        printer.newline()
        print(t("\n  Interrupted."), file=sys.stderr)
        return 130
    if agent.last_shown:
        printer.newline()                      # the answer was printed while it was being written
    else:
        printer.newline()
        print("\n" + answer)
    return 0


def _confirm(reason, details=None):
    err = sys.stderr
    print("\n  " + t("⚠ Confirmation needed: {0}", reason), file=err)
    if details:
        for line in str(details).splitlines()[:40]:
            print("    " + line, file=err)
    if not stdin_is_terminal():
        print(t("  (no terminal to answer: not confirmed)"), file=err)
        return False
    try:
        ans = input(t("  Confirm? [y/N] ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in ("y", "yes", "s", "si", "sí", "sì", "j", "ja", "o", "oui", "はい", "是")


class _Printer:
    """Shows the events of the agent: tool calls on the error output, the answer on the standard output as it is
    written (and the model's reasoning, dimmed, when the error output is a terminal)."""

    def __init__(self, err):
        self.err = err
        self.tty = err.isatty()
        self.open = None            # "content" or "reasoning" while a streamed line is open

    def newline(self):
        if self.open == "content":
            print(flush=True)
        elif self.open == "reasoning":
            print(("\033[0m" if self.tty else "") + "", file=self.err, flush=True)
        self.open = None

    def __call__(self, kind, **d):
        err = self.err
        if kind == "model" and self.tty:
            print("  ⋯ " + t("waiting for the model"), file=err, flush=True)
        elif kind == "delta":
            if d["part"] == "reasoning":
                if not self.tty:
                    return
                if self.open != "reasoning":
                    self.newline()
                    print("  \033[2m", end="", file=err)
                    self.open = "reasoning"
                print(d["text"].replace("\n", "\n  "), end="", file=err, flush=True)
            else:
                if self.open != "content":
                    self.newline()
                    print()
                    self.open = "content"
                print(d["text"], end="", flush=True)
        elif kind == "model_done":
            if self.open == "reasoning":
                self.newline()
        elif kind == "tool_start":
            self.newline()
            print("  → " + _describe(d["name"], d["arguments"]), file=err)
        elif kind == "tool_end":
            r = d["result"] or {}
            if "error" in r:
                print("    ✗ " + str(r["error"])[:300], file=err)
            elif r.get("status") == "running":
                print("    … " + t("running in the background (job {0}, {1} s)", r.get("job_id"), r.get("seconds")),
                      file=err)
            elif "returncode" in r:
                mark = "✓" if r["returncode"] == 0 else "✗"
                print(f"    {mark} " + t("exit code {0}, {1} s", r["returncode"], r.get("seconds")), file=err)
            elif r.get("diff"):
                for line in r["diff"].splitlines()[:25]:
                    print("    " + line, file=err)
                if r.get("backup"):
                    print("    " + t("(backup: {0})", r["backup"]), file=err)
            for w in r.get("warnings", [])[:10]:
                print("    " + w.strip(), file=err)
        elif kind == "text":
            self.newline()
            print("  " + d["text"].replace("\n", "\n  "), file=err)
        elif kind == "trimmed":
            self.newline()
            print(t("  ℹ Older messages were dropped to fit the model's context."), file=err)


def _describe(name, args):
    if not isinstance(args, dict):
        return f"{name} {str(args)[:80]}"
    if name == "hepmate":
        cmd = args.get("command", "")
        return "hepmate " + " ".join(([] if cmd == "check" else [cmd]) + [str(x) for x in args.get("args") or []])
    main = args.get("path") or args.get("job_id") or args.get("page") or args.get("name") or args.get("command") or ""
    if name == "run_command":
        main = " ".join(map(str, args.get("argv", [])))
    return f"{name} {main}".strip()
