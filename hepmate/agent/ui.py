"""``hepmate ui``: the HEPmate assistant as a local web app (Gradio), on the same loop as ``hepmate chat``.

Layout (sketch of 16 Nov 2026): a sidebar with the work folder, the models of ``models/``, the language-model
selector with its privacy line and the status of the programs; the chat in the center (LaTeX rendered by Gradio's
KaTeX, tool calls as collapsible blocks, confirmations as a card with buttons); a panel with the jobs, the results
of the selected model (each number with the program that computed it), its plots and its YAML.

The app listens on 127.0.0.1 only and never opens a public link (``share``); Gradio's usage statistics are switched
off before Gradio is imported. One conversation on screen per app (a single user): every page open on it, also on
another device of the user (``docs/assistant.md``, "From your phone"), shows the same conversation. The page that
sends a message streams the answer; the others notice within a tick of the timer (``sync``). An optional password
(``--set-password``, ``ui_password.py``) is asked on every page. Every conversation is saved in the work folder
(``conversations.py``) and can be reopened from the sidebar. Leaving the app (Ctrl-C, or the button "Close HEPmate")
stops the running jobs, as leaving ``hepmate chat`` does.

Started from the desktop launcher (``--install-launcher``, ``launcher.py``) there is no terminal: the messages go to
a log file (``--log``), and a second start while the app is running only opens the running app in the browser
(``.hepmate-assistant/ui.json`` says which process and port).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .. import i18n
from ..i18n import t
from ..workspace import models_dir, results_dir
from . import config as cfg
from . import aptitude as apt
from . import firstrun
from .providers import PRESETS
from .session import Session, gemini_note, key_results, model_files, programs_markdown, results_of
from . import ui_password
from .ui_logo import THEME_ON_LOAD_JS, THEME_TOGGLE_JS, favicon_path, sidebar_header_html

LATEX = [{"left": "$$", "right": "$$", "display": True}, {"left": "\\[", "right": "\\]", "display": True},
         {"left": "$", "right": "$", "display": False}, {"left": "\\(", "right": "\\)", "display": False}]
POLL = 0.15                    # seconds between two looks at the conversation while a turn runs
HOST = "127.0.0.1"
PORT = 7860                    # default port; without --port, the next free one up to PORT + PORT_TRIES - 1
PORT_TRIES = 20
CSS = """
#hm-confirm {border: 2px solid var(--color-accent); border-radius: var(--radius-lg); padding: 4px 8px;}
#hm-status {min-height: 1.6em; color: var(--body-text-color-subdued);}
#hm-status p {margin: 0;}
#hm-guide {max-width: 980px; margin: 0 auto; width: 100%;}
#hm-guide td:nth-child(3), #hm-guide th:nth-child(3) {white-space: nowrap;}
#hm-close-ask {border: 2px solid var(--error-border-color, var(--color-accent)); border-radius: var(--radius-lg);
               padding: 4px 8px;}
"""
# On a narrow screen (a phone) the open sidebar covers the chat: close it when the page loads and when the guide
# ends. Several attempts, because the sidebar opens a moment after the event.
CLOSE_SIDEBAR_JS = """
() => {
  if (window.innerWidth >= 768) return;
  const close = () => { const b = document.querySelector('.sidebar.open .toggle-button'); if (b) b.click(); };
  close();
  setTimeout(close, 250);
  setTimeout(close, 700);
}
"""
# Whether the page is open on another device (through Tailscale, say) and not on the computer that runs HEPmate.
REMOTE_JS = "() => !['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname)"


def parser():
    ap = argparse.ArgumentParser(prog="hepmate ui",
                                 description=t("The HEPmate assistant in your web browser (a local app built with "
                                               "Gradio). It uses the language models configured with hepmate chat "
                                               "--add."))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--model", help=t("configured model to use (def.: 'assistant: model:' in workspace.yaml, "
                                      "or the default)"))
    ap.add_argument("--port", type=int,
                    help=t("port on 127.0.0.1 (def. 7860, or the next free one if it is taken)"))
    ap.add_argument("--no-browser", action="store_true", help=t("do not open the browser"))
    ap.add_argument("--wait", type=int, default=60,
                    help=t("seconds a command may run before it continues in the background (def. 60)"))
    ap.add_argument("--max-steps", type=int, default=None,
                    help=t("maximum steps (model calls) per message (def.: 25 for a local model, 60 for one in the "
                           "cloud, or max_steps of the model's entry)"))
    ap.add_argument("--log", nargs="?", const="", metavar="FILE",
                    help=t("write the messages to a file instead of the terminal (def. FILE: "
                           ".hepmate-assistant/ui.log in the work folder); the desktop launcher uses it"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--install-launcher", action="store_true",
                   help=t("add HEPmate to the menu of applications (the Start menu on Windows, Applications on "
                          "macOS), to start this work folder without a terminal; with --model, that model"))
    g.add_argument("--remove-launcher", action="store_true", help=t("remove that entry of the menu"))
    g.add_argument("--set-password", action="store_true",
                   help=t("choose a password that the app will ask for in the browser (typed here, not shown; only "
                          "a hash is stored)"))
    g.add_argument("--remove-password", action="store_true", help=t("stop asking for that password"))
    return ap


def import_gradio():
    """Gradio, with its usage statistics switched off; None (and a message) if it is missing or too old."""
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    try:
        import gradio as gr
    except ImportError:
        print(t("✗ hepmate ui needs Gradio 6, in the same Python as HEPmate ({0}):\n    {0} -m pip install "
                "\"gradio>=6,<7\"", sys.executable), file=sys.stderr)
        return None
    if int(str(gr.__version__).split(".")[0]) < 6:
        print(t("✗ hepmate ui needs Gradio 6; this Python has Gradio {0}:\n    {1} -m pip install "
                "\"gradio>=6,<7\"", gr.__version__, sys.executable), file=sys.stderr)
        return None
    return gr


def ui_main(argv):
    a = parser().parse_args(argv)
    if a.remove_launcher:
        from . import launcher
        gone = launcher.remove_shortcuts(_windows_mac_shortcuts())
        print("\n".join(t("Removed {0}", p) for p in gone) if gone else t("There was no launcher to remove."))
        return 0
    if a.set_password:
        return ui_password.set_from_terminal()
    if a.remove_password:
        gone = ui_password.remove()
        print(t("The app no longer asks for a password (from its next start).") if gone else
              t("The app had no password."))
        return 0
    from .chat import _work_folder
    try:
        ws = _work_folder(a, required=False)
    except cfg.ConfigError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if ws is None:                                  # not inside a work folder: the one prepared for the app
        from ..workspace import load_workspace
        folder = app_folder()
        if folder is None:
            print("✗ " + t("There is no work folder here and none has been prepared for the app: run 'hepmate "
                           "install' (or use --workspace)."), file=sys.stderr)
            return 2
        print(t("Using the work folder prepared for the app: {0}", folder), file=sys.stderr)
        ws = load_workspace(folder)
    if a.install_launcher:
        return install_launcher(ws.root, a.model)
    if a.log is not None:
        _log_to(Path(a.log) if a.log else Path(ws.root) / ".hepmate-assistant" / "ui.log")
    apply_saved_language(ws.root)
    gr = import_gradio()
    if gr is None:
        return 2
    from ..system import use_windows_browser
    use_windows_browser()                               # inside WSL: open the browser of Windows
    other = running_instance(ws.root)
    if other:                                       # e.g. the launcher clicked twice: show the running app
        url = f"http://{HOST}:{other['port']}"
        print(t("HEPmate is already running for this work folder at {0} (process {1}); opening it.", url,
                other["pid"]), file=sys.stderr)
        if not a.no_browser:
            webbrowser.open(url)
        return 0
    port, problem = choose_port(a.port)
    if problem:
        print(t("✗ Could not listen on {0}:{1} ({2}); choose another port with --port.", HOST, port, problem),
              file=sys.stderr)
        return 1
    if a.port is None and port != PORT:
        print(t("  Port {0} is taken; using {1}.", PORT, port), file=sys.stderr)
    try:
        auth = ui_password.checker()
    except ui_password.PasswordFileError as e:          # never start open when a password was chosen
        print(f"✗ {e}", file=sys.stderr)
        return 2
    session = Session(ws.root, a.model, wait=a.wait, max_steps=a.max_steps)
    app = App(session, gr, auth=auth)
    demo = app.build()
    print(t("HEPmate assistant · work folder {0}", ws.root), file=sys.stderr)
    print(t("  Open http://{0}:{1} in your browser (only this computer can reach it). Ctrl-C to leave.", HOST,
            port), file=sys.stderr)
    if auth is not None:
        print(t("  It asks for your password (any user name)."), file=sys.stderr)
    _write_instance(ws.root, port)
    _stop_on_signals()
    try:
        demo.launch(**app.launch_options(port, inbrowser=not a.no_browser, quiet=True))
    except KeyboardInterrupt:
        pass
    except OSError as e:                                  # the port is taken (another hepmate ui, Jupyter...)
        print(t("✗ Could not listen on {0}:{1} ({2}); choose another port with --port.", HOST, port, e),
              file=sys.stderr)
        return 1
    finally:
        _clear_instance(ws.root)
        running = session.toolbox.jobs.running()
        if running:
            print(t("  Stopping {0} running job(s)…", len(running)), file=sys.stderr)
        session.close()
    return 0


def app_folder():
    """The work folder last prepared for the app with ``hepmate install`` that still exists, or None."""
    from ..installer import load_record
    from ..workspace import CONFIG
    folders = load_record().get("folders") or {}
    cands = [(str(info.get("updated") or ""), f) for f, info in folders.items()
             if isinstance(info, dict) and "ui" in (info.get("targets") or []) and (Path(f) / CONFIG).is_file()]
    return Path(max(cands)[1]) if cands else None


def _stop_on_signals():
    """SIGTERM and SIGHUP (logging out, ``kill``) leave like Ctrl-C: the running jobs are stopped and the record of
    the running app is removed. Started from a launcher there is no terminal to press Ctrl-C in."""
    import signal

    def leave(signum, frame):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, leave)
            except (ValueError, OSError):            # not the main thread (tests)
                pass


def _windows_mac_shortcuts():
    """Launchers outside the Linux menu that may exist (Windows .lnk, macOS .app); the Windows ones are found
    through the records of 'hepmate install'."""
    from . import launcher
    out = [launcher.mac_app_path()] if sys.platform == "darwin" else []
    from ..system import in_wsl
    wsl = in_wsl()                                      # inside WSL the shortcuts are those of Windows too
    if sys.platform == "win32" or wsl:
        from ..installer import load_record, read_manifest
        for folder in (load_record().get("folders") or {}):
            out += read_manifest(folder).get("shortcuts", [])
        try:
            if wsl:
                from ..system import windows_to_wsl_path
                out += [Path(p) for p in (windows_to_wsl_path(d.rstrip("\\") + "\\HEPmate.lnk")
                                          for d in launcher._windows_folders("powershell.exe")) if p]
            else:
                out += [d / "HEPmate.lnk" for d in launcher._windows_folders()]
        except (OSError, subprocess.SubprocessError):
            pass
    return out


def install_launcher(root, model=None):
    from . import launcher
    try:
        paths, icon = launcher.install_shortcuts(root, model)
    except (OSError, subprocess.SubprocessError) as e:
        print(t("✗ The launcher could not be made: {0}; start the app with: hepmate ui", e), file=sys.stderr)
        return 2
    for path in paths:
        print(t("✓ Launcher written: {0}", path))
    from ..system import in_wsl, wsl_distro
    if in_wsl():
        print(t("  HEPmate is now in the Start menu and on the desktop of Windows. It runs inside WSL ({0}) with "
                "the work folder {1}, and opens in your Windows browser.", wsl_distro() or "WSL", root))
    else:
        print(t("  HEPmate is now in the menu of applications (it may take a few seconds to appear); from there "
                "you can pin it to the dock. It starts the work folder {0} with {1}.", root, sys.executable))
    if icon is None:
        print(t("  ⚠ No logo file was found, so the launcher has no icon."))
    if import_gradio_quietly() is None:
        print(t("  ⚠ Gradio is not installed in this Python yet: {0} -m pip install \"gradio>=6,<7\"",
                sys.executable))
    print(t("  Started this way there is no terminal: an API key in an environment variable of your shell "
            "(~/.bashrc) does not reach it; keep the key in the keyring (hepmate chat --store-key NAME). Messages "
            "go to .hepmate-assistant/ui.log. Remove it with: hepmate ui --remove-launcher"))
    return 0


def import_gradio_quietly():
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    try:
        import gradio
        return gradio
    except ImportError:
        return None


def _log_to(path):
    """Send stdout and stderr (our messages, Gradio's, tracebacks) to a file, appending."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a", encoding="utf-8", buffering=1)
    f.write(f"\n=== hepmate ui · {time.strftime('%Y-%m-%d %H:%M:%S')} · pid {os.getpid()} ===\n")
    sys.stdout = sys.stderr = f


# ---------------------------------------------------------------------- settings of the interface
def _settings_file(root):
    return Path(root) / ".hepmate-assistant" / "ui-settings.json"


def load_settings(root):
    """Settings of the interface for a work folder (today only ``language``); {} if none or unreadable."""
    try:
        d = json.loads(_settings_file(root).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(root, **changes):
    d = load_settings(root)
    d.update(changes)
    try:
        f = _settings_file(root)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def apply_saved_language(root):
    """The language chosen in the interface for this work folder, unless --lang was given (which wins)."""
    code = i18n.normalize(load_settings(root).get("language"))
    if code and not i18n.cli_language():
        i18n.set_language(code)
        os.environ["HEPMATE_LANG"] = code
    return i18n.get_language()


# ---------------------------------------------------------------------- one app per work folder
def _instance_file(root):
    return Path(root) / ".hepmate-assistant" / "ui.json"


def _alive(pid):
    from ..system import pid_alive          # not os.kill(pid, 0): on Windows that terminates the process
    try:
        return pid_alive(pid)
    except (OSError, ValueError, TypeError):
        return False


def running_instance(root):
    """{"pid", "port"} of a running ``hepmate ui`` of this work folder, or None (also for a stale file)."""
    try:
        d = json.loads(_instance_file(root).read_text(encoding="utf-8"))
        pid, port = int(d["pid"]), int(d["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if pid == os.getpid() or not _alive(pid) or port_problem(port) is None or not _is_hepmate(port):
        return None                     # gone, not listening any more, or the port is now something else
    return {"pid": pid, "port": port}


def _is_hepmate(port):
    """Whether the app on 127.0.0.1:port is a HEPmate interface (its web app manifest has our title; unlike
    Gradio's /config, it is served also when the app has a password)."""
    import urllib.request
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # never through a proxy
        with opener.open(f"http://{HOST}:{port}/manifest.json", timeout=3) as r:
            return json.loads(r.read().decode("utf-8", "replace")).get("name") == "HEPmate"
    except Exception:
        return False


def _write_instance(root, port):
    try:
        f = _instance_file(root)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"pid": os.getpid(), "port": port, "started": time.time()}), encoding="utf-8")
    except OSError:
        pass


def _clear_instance(root):
    try:
        f = _instance_file(root)
        if json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():
            f.unlink()
    except (OSError, ValueError):
        pass


def choose_port(port):
    """(port, None) with a free port, or (port, reason). A port given with --port is used or refused; without it,
    the first free one from PORT on."""
    if port is not None:
        return port, port_problem(port)
    first = None
    for p in range(PORT, PORT + PORT_TRIES):
        problem = port_problem(p)
        if problem is None:
            return p, None
        first = first or problem
    return PORT, first


def port_problem(port):
    """None if ``port`` is free on 127.0.0.1, otherwise the reason."""
    import socket
    with socket.socket() as sock:
        if os.name != "nt":             # like the server: a port left in TIME_WAIT by a closed app is usable
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError as e:
            return e.strerror or str(e)
    return None


class App:
    """The Gradio app around one Session. The handlers are methods, so the tests call them without a browser."""

    def __init__(self, session, gr, auth=None):
        self.s, self.gr = session, gr
        self.auth = auth                   # check(user, password) of ui_password, or None
        self.programs = {"body": None, "ok": 0, "n": 0, "error": None, "version": 0, "running": False,
                         "results": None}
        self.found = {"paths": None, "version": 0, "running": False}     # installations detected (firstrun.detect)
        self._local = {}                   # value of the guide's model list -> (preset, model) of a local server
        self._init_jobs = set()            # `hepmate init` jobs whose end has been seen (programs checked again)
        self._advance = False              # after one: propose the next program found at the next redraw
        self._apt_job = None               # the job of the last aptitude test started from the interface
        self._versions = {}                # versions offered by each program's site (hepmate get, step D3)
        self.demo = None
        self.closed = False
        self.texts, self.dynamic, self._chain = {}, {}, {}

    # ------------------------------------------------------------------ launching
    def launch_options(self, port, inbrowser=False, quiet=False, prevent_thread_lock=False):
        gr = self.gr
        font = [gr.themes.Font("system-ui"), "sans-serif"]        # no web fonts: nothing fetched from the net
        mono = [gr.themes.Font("ui-monospace"), "monospace"]
        return dict(server_name=HOST, server_port=port, share=False, inbrowser=inbrowser, quiet=quiet,
                    prevent_thread_lock=prevent_thread_lock, footer_links=[], css=CSS, ssr_mode=False,
                    favicon_path=favicon_path(), js=THEME_ON_LOAD_JS, pwa=True,      # pwa: "Install app" on a phone
                    auth=self.auth, auth_message=t("Your HEPmate password (any user name).") if self.auth else None,
                    theme=gr.themes.Soft(primary_hue="blue", font=font, font_mono=mono),
                    allowed_paths=[str(results_dir(self.s.root))])

    # ------------------------------------------------------------------ programs (hepmate doctor)
    def check_programs(self):
        """Start `hepmate doctor` in the background (Mathematica can take a minute)."""
        if self.programs["running"]:
            return
        self.programs["running"] = True

        def run():
            try:
                from ..doctor import collect
                from ..workspace import load_workspace
                res = collect(load_workspace(self.s.root))
                body, ok, n = programs_markdown(res)
                self.programs.update(body=body, ok=ok, n=n, error=None, results=res)
            except Exception as e:
                self.programs["error"] = f"✗ {type(e).__name__}: {e}"
            self.programs["version"] += 1                 # before "running" goes off: a reader sees both
            self.programs["running"] = False

        threading.Thread(target=run, daemon=True).start()

    def programs_text(self):
        p = self.programs
        if p["error"]:
            return p["error"]
        if p["body"] is None:
            return t("Checking the programs…")
        return f"**{t('{0} of {1} ready', p['ok'], p['n'])}**\n\n{p['body']}"

    # ------------------------------------------------------------------ the conversation
    def view(self, snap):
        """Values of [chatbot, confirm box, confirm text, status, send, stop, seen] for a snapshot. ``seen`` is its
        version, kept by the page: what it sends back is what it has really received."""
        gr = self.gr
        p = snap.pending
        text = ""
        if p is not None:
            text = f"**{t('Confirmation needed')}**\n\n{p.reason}" + \
                   (f"\n\n```\n{p.details.strip()}\n```" if p.details.strip() else "")
        status = f"⋯ {snap.status}" if snap.busy and snap.status else ""
        return [snap.chat, gr.update(visible=p is not None), text, status,
                gr.update(interactive=not snap.busy), gr.update(interactive=snap.busy), snap.version]

    def sync(self, seen):
        """[*view, conversation list] when the conversation is no longer the one the page shows: a turn started, a
        confirmation answered or another conversation opened from another page, or a page that lost its connection
        (a phone that was locked). One look per tick of the timer, so the page that streams a turn is not slowed."""
        snap = self.s.snapshot()
        if snap.version == seen:
            return [self.gr.update()] * 8
        return self.view(snap) + [self.gr.update() if snap.busy else self.conversation_list()]

    def follow(self):
        """Yield the view until the running turn ends (at once if none is running)."""
        last = None
        while True:
            snap = self.s.snapshot()
            if snap.version != last:
                last = snap.version
                yield self.view(snap)
            if not snap.busy:
                return
            time.sleep(POLL)

    def send(self, text, model_file):
        gr = self.gr
        if self.s.agent.provider is None:
            gr.Warning(t("No language model is usable: {0}", self.s.model_error or t("none is configured")))
            yield [gr.update()] + self.view(self.s.snapshot())
            return
        if not self.s.send(text, model_file):
            if self.s.busy:
                gr.Info(t("The assistant is still working: wait, or stop it."))
            yield [gr.update()] + self.view(self.s.snapshot())
            return
        first = True
        for v in self.follow():
            yield (["" if first else gr.update()]) + v
            first = False

    def stop(self):
        self.s.stop()

    def uploads_line(self):
        """The files waiting to be told to the assistant with the next message."""
        if not self.s.uploads:
            return ""
        return "📎 " + t("Sent with your next message: {0}", ", ".join(f"`{u['path']}`" for u in self.s.uploads))

    def attach(self, files):
        """Copy the chosen files into exchange/ (never over an existing file); the assistant hears of them with the
        next message."""
        for f in files or []:
            path = getattr(f, "name", f)
            try:
                rec = self.s.upload(path)
            except (OSError, ValueError) as e:
                self.gr.Warning(t("Could not copy {0}: {1}", Path(str(path)).name, e))
                continue
            self.gr.Info(t("Copied to {0}", rec["path"]))
        return self.uploads_line()

    def approve(self):
        self.s.answer(None, True)

    def reject(self):
        self.s.answer(None, False)

    def new_conversation(self):
        """[chatbot, conversation list]."""
        if not self.s.reset():
            self.gr.Info(t("The assistant is still working: wait, or stop it."))
        return [self.s.snapshot().chat, self.conversation_list()]

    # ------------------------------------------------------------------ saved conversations
    def conversation_list(self):
        """Update of the dropdown of saved conversations (the one on screen selected)."""
        choices = [(conversation_label(c), c["id"]) for c in self.s.conversations()]
        ids = [c[1] for c in choices]
        return self.gr.update(choices=choices, value=self.s.conv_id if self.s.conv_id in ids else None)

    def open_conversation(self, cid):
        """[chatbot, conversation list, model file] after choosing a saved conversation: the model file of the
        conversation (the one last mentioned to the assistant) is selected again, if it still exists."""
        model = self.gr.update()
        if cid and cid != self.s.conv_id:
            try:
                if not self.s.open_conversation(cid):
                    self.gr.Info(t("The assistant is still working: wait, or stop it."))
                else:
                    mf = self.s.conversation_model_file()
                    if mf and mf in model_files(self.s.root):
                        model = self.gr.update(value=mf)
                    elif mf:
                        self.gr.Info(t("The model file of this conversation, {0}, is no longer in the work folder.", mf))
            except (OSError, ValueError) as e:
                self.gr.Warning(t("Could not open the conversation: {0}", e))
        return [self.s.snapshot().chat, self.conversation_list(), model]

    def ask_delete(self, cid):
        """[box visible, question] for deleting the selected conversation."""
        gr = self.gr
        c = next((c for c in self.s.conversations() if c["id"] == cid), None)
        if c is None:
            gr.Info(t("Choose a saved conversation first."))
            return [gr.update(visible=False), ""]
        return [gr.update(visible=True), t("Delete the conversation «{0}»? This cannot be undone.",
                                           c["title"] or c["id"])]

    def delete_conversation(self, cid):
        """[box hidden, chatbot, conversation list]."""
        if cid and not self.s.delete_conversation(cid):
            self.gr.Info(t("The assistant is still working: wait, or stop it."))
        return [self.gr.update(visible=False), self.s.snapshot().chat, self.conversation_list()]

    # ------------------------------------------------------------------ language of the interface
    def work_folder_text(self):
        return f"**{t('Work folder')}**\n\n`{self.s.root}`"

    def choose_language(self, code, model_file=None):
        """Switch the interface language (remembered for this work folder) and redraw every text of the app.
        Returns updates for the registered components, then [work folder, privacy, programs, jobs, key results,
        language]."""
        code = i18n.set_language(code)
        os.environ["HEPMATE_LANG"] = code               # commands started from here (not the assistant's: --lang en)
        save_settings(self.s.root, language=code)
        return self.redraw(model_file)

    def redraw(self, model_file=None):
        """Every text of the app in the current language (also when a page is loaded: the layout sent to the browser
        keeps the language of the start, while the app may have switched since)."""
        gr = self.gr
        out = [gr.update(**{prop: t(key) for prop, key in props.items()}) for props in self.texts.values()]
        out += [make() for make in self.dynamic.values()]
        key = self.key_text(results_of(self.s.root, model_file)) if model_file else t("No model selected.")
        return out + [self.work_folder_text(), self.privacy_text(), self.programs_text(), jobs_table(self.s.jobs()),
                      key, i18n.get_language()]

    # ------------------------------------------------------------------ closing the app
    def ask_close(self, remote=False):
        """[box visible, question]. ``remote``: asked from another device, which cannot start the app again."""
        n = len(self.s.toolbox.jobs.running())
        text = t("Close HEPmate?") + (" " + t("{0} running job(s) will be stopped.", n) if n else "") + " " + \
            t("The conversations are saved.")
        if remote:
            text += "\n\n⚠ " + t("You are on another device: HEPmate can only be started again at its computer.")
        return [self.gr.update(visible=True), text]

    def close_app(self):
        """Stop the server (``ui_main`` then stops the jobs). Returns the farewell text for the page."""
        self.closed = True

        def later():
            time.sleep(0.8)                               # let the answer reach the page first
            self.s.stop()
            if self.demo is not None:
                self.demo.close(verbose=False)

        threading.Thread(target=later, daemon=True).start()
        return [self.gr.update(visible=False), "**" + t("HEPmate is closed; you can close this tab.") + "**"]

    # ------------------------------------------------------------------ sidebar
    def choose_llm(self, name):
        try:
            self.s.set_model(name)
        except cfg.ConfigError as e:
            self.gr.Warning(str(e))
            return f"✗ {e}"
        return self.privacy_text()

    def privacy_text(self):
        if self.s.agent.provider is None:
            return "✗ " + (self.s.model_error or t("No language model is configured yet. For example:\n  "
                                                    "hepmate chat --add local --preset ollama --model-id qwen3:14b "
                                                    "--default"))
        return self.s.privacy()

    def refresh_models(self, current):
        files = model_files(self.s.root)
        return self.gr.update(choices=files, value=current if current in files else (files[0] if files else None))

    # ------------------------------------------------------------------ adding and removing language models
    def preset_choices(self):
        """(label, preset) for the kind of server, local servers first."""
        names = {"ollama": "Ollama", "lmstudio": "LM Studio", "vllm": "vLLM", "llamacpp": "llama.cpp",
                 "anthropic": "Anthropic (Claude)", "openai": "OpenAI", "gemini": "Google Gemini",
                 "mistral": "Mistral", "openrouter": "OpenRouter"}
        out = [(t("{0} (this computer)", names[p]) if PRESETS[p][2] else names[p], p) for p in PRESETS
               if p != "custom"]
        return out + [(t("Another server (OpenAI-compatible)"), "custom")]

    def form_preset(self, preset):
        """[address, key box, environment variable, note] when the kind of server changes."""
        gr = self.gr
        url, env, local = PRESETS.get(preset, (None, None, None))
        note = gemini_note() if preset == "gemini" else (
            t("Runs on this computer: nothing is sent elsewhere, and no key is needed.") if local else
            t("Give the address of the server; the key, if it needs one, below.") if preset == "custom" else
            t("A cloud service: what you write and the results the assistant reads are sent to it."))
        return [gr.update(value=url or ""), gr.update(visible=not local),
                gr.update(visible=not local, placeholder=env or ""), note]

    def pick_llm_id(self, name, model_id):
        """[model dropdown, privacy line] when another model of the service is chosen in the sidebar."""
        gr = self.gr
        if not name or not (model_id or "").strip():
            return [gr.update(), self.privacy_text()]
        try:
            self.s.set_model_id(name, model_id)
        except cfg.ConfigError as e:
            gr.Warning(str(e))
            e0 = self.s.llm_entry(name) or {}
            return [gr.update(value=e0.get("model")), "✗ " + str(e)]
        return [gr.update(value=model_id.strip()), self.privacy_text()]

    def llm_id_show(self, name):
        """The models saved for the selected service, and the one in use."""
        current, ids, _ = self.s.model_ids(name) if name else (None, [], "")
        return self.gr.update(choices=ids, value=current)

    def llm_id_list(self, name):
        """When the list is opened: the saved models of the service, then the others its server offers. A server
        that cannot be asked is reported only when there is nothing else to choose."""
        current, ids, msg = self.s.model_ids(name, ask=True) if name else (None, [], "")
        if msg and len(ids) <= 1:
            self.gr.Warning(msg)
        return self.gr.update(choices=ids) if ids else self.gr.update()

    def forget_llm_id(self, name, model_id):
        """[model dropdown, privacy line, message]: take the selected model out of the list of the service."""
        gr = self.gr
        if not name or not model_id:
            return [gr.update(), self.privacy_text(), t("Choose a model first.")]
        try:
            self.s.forget_model_id(name, model_id)
            msg = "✓ " + t("'{0}' removed from the models of '{1}'", model_id, name)
        except cfg.ConfigError as e:
            msg = "✗ " + str(e)
        return [self.llm_id_show(name), self.privacy_text(), msg]

    def rename_llm(self, name, new):
        """[service dropdown, new-name box, message]."""
        gr = self.gr
        if not name:
            return [gr.update(), gr.update(), t("Choose a model first.")]
        try:
            self.s.rename_llm(name, new)
        except cfg.ConfigError as e:
            return [gr.update(), gr.update(), "✗ " + str(e)]
        names, _ = self.s.models()
        new = new.strip()
        return [gr.update(choices=names, value=new), gr.update(value=""),
                "✓ " + t("Service '{0}' is now called '{1}'", name, new)]

    def form_load(self, name):
        """Fill the form with the settings of the chosen model, to change them (e.g. only the model on the server).
        [preset, name, model on the server, address, key box, variable, note, thinking, timeout, tools, no stream,
        default]"""
        gr = self.gr
        e = self.s.llm_entry(name) if name else None
        if not e:
            return [gr.update()] * 12
        preset = e.get("preset", "custom")
        url, env, local = PRESETS.get(preset, (None, None, None))
        note = self.form_preset(preset)[3]
        names, _ = self.s.models()
        default = cfg.load().get("default") == name
        return [gr.update(value=preset), gr.update(value=name), gr.update(value=e.get("model"), choices=cfg.model_ids(e)),
                gr.update(value=e.get("base_url") or url or ""), gr.update(value="", visible=not local),
                gr.update(value=e.get("api_key_env") or "", visible=not local, placeholder=env or ""), note,
                gr.update(value=e.get("reasoning_effort") or ""), gr.update(value=e.get("timeout")),
                gr.update(value=e.get("tool_mode") or "auto"), gr.update(value=e.get("stream") is False),
                gr.update(value=default)]

    def form_models(self, name, preset, current, url, key, env):
        """The models of the server when the user opens the list of **Model on the server** (it only has the saved
        one after loading a model); the typed value stays. Nothing changes if the server cannot be asked."""
        ok, msg, models = self.s.test_llm(name, preset, current, url, key, env)
        if not (ok and models):
            if not ok:
                self.gr.Warning(msg)
            return self.gr.update()
        return self.gr.update(choices=models if current in models or not current else [current] + models)

    def form_test(self, name, preset, model_id, url, key, env):
        """[models dropdown, message]."""
        ok, msg, models = self.s.test_llm(name, preset, model_id, url, key, env)
        upd = self.gr.update(choices=models, value=model_id or (models[0] if models else None)) if models else \
            self.gr.update()
        return [upd, msg]

    def form_save(self, name, preset, model_id, url, key, env, reasoning, timeout, tool_mode, no_stream, default):
        """[message, key box (emptied), language-model dropdown, privacy line, model dropdown]."""
        gr = self.gr
        try:
            f, problem = self.s.add_llm(name, preset, model_id, url, key, env, tool_mode, timeout, reasoning,
                                        False if no_stream else None, bool(default))
        except cfg.ConfigError as e:
            return ["✗ " + str(e), gr.update(), gr.update(), self.privacy_text(), gr.update()]
        msg = "✓ " + t("Model '{0}' saved in {1}", name.strip(), f)
        if key and key.strip():
            msg += "\n\n" + ("⚠ " + t("The key could not be stored: {0}", problem) if problem else
                              t("The key is in the system keyring ({0}).", cfg.masked(key.strip())))
        names, current = self.s.models()
        if not self.s.busy and (default or self.s.agent.provider is None or self.s.model_name == name.strip()):
            try:
                current = self.s.set_model(name.strip())
            except cfg.ConfigError as e:
                msg += "\n\n⚠ " + str(e)
        return [msg, gr.update(value=""), gr.update(choices=names, value=current, interactive=bool(names)),
                self.privacy_text(), self.llm_id_show(current)]

    def make_default(self, name):
        if not name:
            return t("Choose a model first.")
        try:
            self.s.set_default_llm(name)
        except cfg.ConfigError as e:
            return "✗ " + str(e)
        return "✓ " + t("Default model: {0}", name)

    def ask_remove_llm(self, name):
        gr = self.gr
        if not name:
            gr.Info(t("Choose a model first."))
            return [gr.update(visible=False), ""]
        return [gr.update(visible=True), t("Remove the service «{0}» and all its models from the configuration (and "
                                           "its key from the keyring)?", name)]

    def remove_llm(self, name):
        """[box hidden, language-model dropdown, privacy line, message]."""
        gr = self.gr
        try:
            self.s.remove_llm(name)
            msg = "✓ " + t("Model '{0}' removed", name)
        except cfg.ConfigError as e:
            msg = "✗ " + str(e)
        names, current = self.s.models()
        return [gr.update(visible=False), gr.update(choices=names, value=current, interactive=bool(names)),
                self.privacy_text(), msg]

    # ------------------------------------------------------------------ the chain of a model
    def chain_panels(self, model_file):
        """[table, stage choices, command] of the Chain tab and [state, choices, view, code, files] of Reports."""
        gr = self.gr
        if not model_file:
            empty = t("No model selected.")
            return [empty, gr.update(choices=[], value=None), "", empty, gr.update(choices=[], value=None), "",
                    gr.update(value="", visible=False), None]
        try:
            st = self.s.chain(model_file)
        except Exception as e:                       # a YAML being written, a missing workspace.yaml...
            st = None
            table = "✗ " + t("Could not read the status of the chain: {0}", f"{type(e).__name__}: {e}")
        if st is not None:
            table = chain_table(st)
            rows = [r for r in st["rows"] if r["command"]]
            choices = [(f"{r['mark']} {r['stage']}" + (f" · {r['point']}" if r["point"] else ""), r["key"])
                       for r in rows]
            first = next((r["key"] for r in rows if r["state"] != "ok"), rows[0]["key"] if rows else None)
            self._chain = {r["key"]: r for r in st["rows"]}
        else:
            choices, first, self._chain = [], None, {}
        return [table, gr.update(choices=choices, value=first), self.chain_command(first)] + \
            self.report_panels(model_file)

    def chain_command(self, key):
        from .. import runinfo
        r = getattr(self, "_chain", {}).get(key)
        if not r or not r["command"]:
            return ""
        return t("Command:") + f" `{runinfo.command_line(r['command'])}`"

    def run_stage(self, key, model_file):
        """Start the command of a stage as a job (a click of the user, not a decision of the language model)."""
        from .. import runinfo
        r = getattr(self, "_chain", {}).get(key)
        if not r or not r["command"]:
            self.gr.Info(t("Choose a stage first."))
            return
        job, why = self.s.run_command(r["command"])
        if job is None:
            self.gr.Info(why)
        else:
            self.gr.Info(t("Started: {0} (see Jobs)", runinfo.command_line(r["command"])))

    # ------------------------------------------------------------------ reports
    def report_panels(self, model_file):
        """[state of the reports, choices, Markdown view, LaTeX view, files]."""
        gr = self.gr
        rep = self.s.reports(model_file)
        r = getattr(self, "_chain", {}).get("report")
        state = (f"{r['mark']} " + t("Reports: {0}", runinfo_state(r["state"])) +
                 ("; " + "; ".join(r["reasons"]) if r["reasons"] else "")) if r else ""
        names = list(rep["texts"])
        value = names[0] if names else None
        if not names:
            state += ("\n\n" if state else "") + t("No reports yet: «Generate the reports» writes them in "
                                                    "results/<Model>/report/.")
        return [state, gr.update(choices=names, value=value)] + self.report_view(model_file, value) + \
            [[str(f) for f in rep["files"]] or None]

    def report_view(self, model_file, name):
        """[Markdown view, LaTeX view] of one report file."""
        gr = self.gr
        if not (model_file and name):
            return ["", gr.update(value="", visible=False)]
        text = self.s.reports(model_file)["texts"].get(name, "")
        if name.endswith(".md"):
            return [text, gr.update(value="", visible=False)]
        return ["", gr.update(value=text, visible=True)]

    def make_reports(self, model_file, pdf):
        from .. import runinfo
        if not model_file:
            self.gr.Info(t("No model selected."))
            return
        name = results_of(self.s.root, model_file)["name"]
        cmd = runinfo.default_command("report", model_file, name, None, results_dir(self.s.root).name) + (["--pdf"] if pdf else [])
        job, why = self.s.run_command(cmd)
        self.gr.Info(why if job is None else t("Started: {0} (see Jobs)", runinfo.command_line(cmd)))

    # ------------------------------------------------------------------ right panel
    def jobs(self, job_id):
        """[table (markdown), job choices, last lines of the selected job]."""
        rows = self.s.jobs()
        ids = [r[0] for r in rows]
        sel = job_id if job_id in ids else (ids[0] if ids else None)
        log = self.s.job_log(sel) if sel else ""
        choices = [(f"{r[1]} · {r[2][:60]}", r[0]) for r in rows]
        return [jobs_table(rows), self.gr.update(choices=choices, value=sel), log]

    def cancel_job(self, job_id):
        if job_id and self.s.cancel_job(job_id):
            self.gr.Info(t("Stopping job {0}…", job_id))

    def tick(self, job_id, programs_version, finished, model_file):
        """Every two seconds: the jobs, the programs' status when a check has finished, and the chain and the
        reports of the selected model when a job has finished."""
        out = self.jobs(job_id)
        if programs_version != self.programs["version"]:
            out += [self.programs_text(), self.programs["version"]]
        else:
            out += [self.gr.update(), programs_version]
        done = sum(1 for j in self.s.toolbox.jobs.jobs.values() if j.status != "running")
        apt_line = self.aptitude_line() if self._apt_job else self.gr.update()
        if done != finished:
            return out + [done] + self.chain_panels(model_file) + [apt_line]
        return out + [finished] + [self.gr.update()] * 8 + [apt_line]

    def model_panels(self, model_file):
        """[YAML, key results, result choices, result JSON, plots] of a model file."""
        gr = self.gr
        if not model_file:
            return ["", t("No model selected."), gr.update(choices=[], value=None), None, []]
        path = self.s.root / model_file
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            text = f"# {e}"
        r = results_of(self.s.root, model_file)
        choices = [label for label, _ in r["summaries"]]
        value = choices[0] if choices else None
        key = self.key_text(r)
        return [text, key, gr.update(choices=choices, value=value), self.summary(model_file, value),
                [(str(p), p.relative_to(r["folder"]).as_posix()) for p in r["plots"]]]

    def key_text(self, r):
        if not r["name"]:
            return t("Could not read the model's name.")
        if not r["summaries"]:
            return t("No results yet for {0} (results/{0}/).", r["name"])
        blocks, seen = [], set()
        for label, f in r["summaries"]:                    # newest first: one block per step
            step = label.split("/")[0]
            if step in seen:
                continue
            seen.add(step)
            md = key_results(label, f)
            if md:
                blocks.append(f"#### {label}\n" + md)
        head = t("Results of {0}, newest first. Each number comes from the program named; the language model "
                 "computes nothing.", r["name"])
        return head + "\n\n" + ("\n\n".join(blocks) if blocks else
                                t("No summary with key numbers yet (SPheno and micrOMEGAs have one)."))

    def summary(self, model_file, label):
        if not (model_file and label):
            return None
        r = results_of(self.s.root, model_file)
        for lab, f in r["summaries"]:
            if lab == label:
                try:
                    return json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    return {"error": str(e)}
        return None

    # ------------------------------------------------------------------ first run (step D1; logic in firstrun.py)
    def guide_due(self):
        """True if the guide opens at start: not done in this work folder and something is missing (no language
        model or no model file). A work folder that already has both is marked done without showing it."""
        if firstrun.is_done(self.s.root):
            return False
        names, _ = self.s.models()
        if names and model_files(self.s.root):
            firstrun.mark_done(self.s.root)
            return False
        return True

    def start_detection(self):
        """Look for installations of the programs in the background (a few seconds at most)."""
        if self.found["running"]:
            return
        self.found["running"] = True

        def run():
            try:
                # HEPMATE_NO_DETECT: set by the tests, so that they do not look through the real home folder
                self.found["paths"] = {} if os.environ.get("HEPMATE_NO_DETECT") else firstrun.detect(self.s.root)
            except Exception:                              # detection is a convenience: never break the app
                self.found["paths"] = self.found["paths"] or {}
            self.found["version"] += 1
            self.found["running"] = False

        threading.Thread(target=run, daemon=True).start()

    def guide_version(self):
        return f"{self.programs['version']}.{self.found['version']}"

    def guide_rows(self):
        res = self.programs.get("results")
        return firstrun.program_rows(res) if res is not None else None

    def guide_programs(self, key=None, path=None):
        """[table, program choice, path choice, command] of the programs step (a path typed by the user stays)."""
        gr = self.gr
        rows = self.guide_rows()
        if rows is None:
            table = self.programs["error"] or t("Checking the programs…")
            return [table, gr.update(), gr.update(), ""]
        table = firstrun.programs_table(rows)
        found = firstrun.suggestions(self.found["paths"] or {}, rows)
        if self.found["running"] or self.found["paths"] is None:
            table += "\n\n" + t("Looking for installations on this computer…")
        elif found:
            labels = {r["key"]: r["label"] for r in rows}
            table += "\n\n" + t("Found on this computer: {0}. Choose the program and press «Add».", "; ".join(
                f"{labels[k]} (`{v[0]}`" + (f" {t('and {0} more', len(v) - 1)}" if len(v) > 1 else "") + ")"
                for k, v in found.items()))
        else:
            table += "\n\n" + t("No installation found in the usual places: type the path of yours.")
        choices = [(f"{firstrun.MARK.get(r['status'], '·')} {r['label']}", r["key"]) for r in rows]
        keys = [r["key"] for r in rows]
        if key not in keys and (self.found["running"] or self.found["paths"] is None):
            return [table, gr.update(choices=choices, value=None), gr.update(), ""]   # chosen once detection ends
        if key not in keys:
            key = next((k for k in keys if k in found), None) or \
                next((r["key"] for r in rows if r["status"] != "ok"), keys[0])
        path_upd, cmd = self.guide_pick(key, path)
        return [table, gr.update(choices=choices, value=key), path_upd, cmd]

    def guide_pick(self, key, path=None):
        """[path choice, command] when a program is chosen: the installations found, the first one proposed (or the
        path already typed)."""
        rows = {r["key"]: r for r in (self.guide_rows() or [])}
        found = firstrun.suggestions(self.found["paths"] or {}, list(rows.values()))
        paths = found.get(key, [])
        path = (path or "").strip() or (paths[0] if paths else None)
        return [self.gr.update(choices=paths, value=path), self.guide_command(key, path)]

    def guide_command(self, key, path):
        """What «Add» will run, or why it cannot."""
        from .. import runinfo
        if not key:
            return ""
        p = firstrun.BY_KEY[key]
        row = {r["key"]: r for r in (self.guide_rows() or [])}.get(key, {})
        head = (("✓ " + t("{0} is ready.", p["label"]) + (" " + t("Another installation can replace it:")
                                                            if path else "")) if row.get("status") == "ok" else "")
        if not (path or "").strip():
            hint = {"exe": t("Give the path of wolframscript."), "python": t("Give the path of a Python that has "
                    "flavio and wilson (e.g. /usr/bin/python3)."), "folder": t("Give the folder of your {0} "
                    "installation.", p["label"])}[p["kind"]]
            return (head + " " if head else "") + hint
        problem = firstrun.check_path(key, path)
        if problem:
            return (head + " " if head else "") + "✗ " + problem
        cmd = runinfo.command_line(firstrun.init_command(self.s.root, key, path))
        note = " " + t("micrOMEGAs is compiled in the copy: a few minutes.") if key == "micromegas" else ""
        return (head + " " if head else "") + t("«Add» runs: {0}", f"`{cmd}`") + note

    def guide_add(self, key, path):
        """Start `hepmate init <folder> --<option> PATH` as a job; the table is redrawn when it ends."""
        if not key:
            return t("Choose a program first.")
        problem = firstrun.check_path(key, path)
        if problem:
            return "✗ " + problem
        from .. import runinfo
        cmd = firstrun.init_command(self.s.root, key, path)
        job, why = self.s.run_command(cmd)
        if job is None:
            return why
        return "⋯ " + t("Started: {0}", runinfo.command_line(cmd)) + " " + t("The table is updated when it ends.")

    # ------------------------------------------------------------------ downloads from the guide (step D3; programs.py)
    def guide_versions(self, key):
        """[version choice, message, «I have downloaded it», archive box]: the versions offered by the site of the
        chosen program (asked every time: decision of 29 Nov 2026); the one HEPmate was validated with is marked and
        proposed. When the site only lets browsers through (hepforge, 6 Dec 2026), the message says which page to
        open and which archive to save, the archives already in the Downloads folder are offered instead, and the
        button and the box for an archive saved elsewhere appear."""
        from .. import programs
        gr = self.gr
        hide = [gr.update(visible=False), gr.update(visible=False)]
        if not key:
            return [gr.update(choices=[], value=None), t("Choose a program first.")] + hide
        if key == "mathematica":
            return [gr.update(choices=[], value=None),
                    t(programs.MATHEMATICA_TEXT, f"`hepmate init {self.s.root} --wolframscript <wolframscript>`")] + hide
        try:
            vs = programs.list_versions(key)
        except programs.BrowserNeeded as e:
            return self._guide_browser(key, e)
        except programs.GetError as e:
            return [gr.update(choices=[], value=None), "✗ " + str(e)] + hide
        self._versions[key] = vs
        choices = [(v["version"] + (f" ({v['note']})" if v.get("note") else "") +
                    (" ✓ " + t("validated with HEPmate") if v.get("tested") else ""), v["version"]) for v in vs]
        msg = t("{0} versions of {1} found.", len(vs), programs.RECIPES[key]["label"])
        if programs.RECIPES[key]["tested"] is None:
            msg += " " + t("HEPmate has not been validated with any version of {0} yet.",
                           programs.RECIPES[key]["label"])
        elif not any(v.get("tested") for v in vs):
            msg += " " + t("The version HEPmate was validated with, {0}, is not among them.",
                           programs.RECIPES[key]["tested"])
        return [gr.update(choices=choices, value=programs.default_version(vs)), msg] + hide

    def _guide_browser(self, key, e):
        """guide_versions when the site wants a browser: the page to open, the archive to save, and the archives of
        the program already in the Downloads folder."""
        from .. import programs
        gr = self.gr
        r = programs.RECIPES[key]
        show = [gr.update(visible=True), gr.update(visible=True)]
        if not r.get("archive"):
            return [gr.update(choices=[], value=None), "✗ " + str(e)] + show
        info = e.info()
        vs = programs.browser_versions(key)
        self._versions[key] = vs
        msg = "⚠ " + str(e) + f"\n\n[{t('Open the download page')}]({info['page']})"
        if vs:
            msg += "\n\n" + t("Archives of {0} in your Downloads folder: {1}. Choose one and press «Download and "
                               "add».", r["label"], ", ".join(v["version"] for v in vs))
        else:
            msg += "\n\n" + t("When it is downloaded, press «I have downloaded it».")
        choices = [(v["version"] + (" ✓ " + t("validated with HEPmate") if v.get("tested") else ""), v["version"])
                   for v in vs]
        return [gr.update(choices=choices, value=programs.default_version(vs) if vs else None), msg] + show

    def _guide_plan(self, key, version, path=""):
        from .. import programs
        from ..workspace import load_workspace
        url = None
        if path and path.strip():
            f = Path(path.strip()).expanduser()
            if not f.is_file():
                raise programs.GetError(t("{0} does not exist", f))
            url, version = f.resolve().as_uri(), None
        return programs.plan(key, version, url, load_workspace(self.s.root), None if url else self._versions.get(key))

    def guide_get_ask(self, key, version, path=""):
        """[confirmation box, its text, message]: what «Download and add» will do, before it does it. ``path``: an
        archive the user downloaded and saved outside the Downloads folder (the box shown when the site wants a
        browser)."""
        from .. import programs
        gr = self.gr
        hide = gr.update(visible=False)
        if not key or key == "mathematica":
            return [hide, "", self.guide_versions(key)[1] if key else t("Choose a program first.")]
        if not version and not (path or "").strip():
            return [hide, "", t("Look for the versions first, and choose one.")]
        try:
            p = self._guide_plan(key, version, path)
        except programs.GetError as e:
            return [hide, "", "✗ " + str(e)]
        miss = programs.missing_required(p)
        text = f"```\n{programs.plan_text(p)}\n```"
        if miss:
            return [hide, "", "✗ " + t("{0} needs {1}, which is not on this computer.", p["label"], ", ".join(miss))
                    + "\n\n" + text]
        return [gr.update(visible=True), f"**{t('Download and add {0} {1}?', p['label'], p['version'])}**\n\n" + text,
                ""]

    def guide_get_run(self, key, version, path=""):
        """Start `hepmate get KEY --version V --yes` (with `--url file://...` for an archive given in the box, and
        --force when it replaces a copy) as a job, after the user's click on the card. [box hidden, message]"""
        from .. import programs, runinfo
        gr = self.gr
        try:
            p = self._guide_plan(key, version, path)
        except programs.GetError as e:
            return [gr.update(visible=False), "✗ " + str(e)]
        cmd = ["get", key, "--version", p["version"]] + (["--url", p["url"]] if p.get("custom_url") else []) + \
            ["--yes"] + (["--force"] if p.get("replaces") else [])
        job, why = self.s.run_command(cmd)
        if job is None:
            return [gr.update(visible=False), why]
        return [gr.update(visible=False), "⋯ " + t("Started: {0}", runinfo.command_line(cmd)) + " " +
                t("The table is updated when it ends.")]

    def guide_look_again(self):
        self.start_detection()
        self.check_programs()
        return t("Looking for installations on this computer…")

    def guide_card(self, card):
        """[note, key box, «Look for local servers», «Test», model list] when a kind of language model is chosen."""
        gr = self.gr
        local = card == "local"
        return [firstrun.card_text(card), gr.update(visible=not local, value=""), gr.update(visible=local),
                gr.update(visible=not local), gr.update(choices=[], value=None)]

    def guide_find_local(self):
        """[model list, message]: the models of the local servers that answer."""
        gr = self.gr
        servers = firstrun.local_servers()
        self._local = {}
        choices = []
        for preset, url, models in servers:
            name = "Ollama" if preset == "ollama" else "LM Studio"
            for m in models:
                value = f"{preset}|{m}"
                self._local[value] = (preset, m)
                choices.append((f"{m} ({name})", value))
        if not servers:
            return [gr.update(choices=[], value=None),
                    "✗ " + t("No Ollama or LM Studio answers on this computer. Start it (or install it), then look "
                             "again.")]
        if not choices:
            return [gr.update(choices=[], value=None),
                    "⚠ " + t("A local server answers but has no models: download one in it (e.g. `ollama pull "
                             "qwen3:14b`).")]
        return [gr.update(choices=choices, value=choices[0][1]),
                "✓ " + t("{0} models found on this computer.", len(choices))]

    def guide_test(self, card, key):
        """[model list, message]: ask a cloud server for its models with the key typed (nothing is saved)."""
        gr = self.gr
        if card == "local":
            return self.guide_find_local()
        c = firstrun.CARDS[card]
        ok, msg, models = self.s.test_llm(c["name"], card, None, None, key, None)
        if not (ok and models):
            return [gr.update(), msg]
        return [gr.update(choices=models, value=firstrun.preferred_model(card, models)),
                msg + " " + t("Choose the model and press «Save».")]

    def guide_autolist(self, card):
        """[model list, message] when the step or a card is shown: the models of the server, without a click, if
        that needs no typing (a local server; a cloud key already in the environment or the keyring). Listing the
        models spends no tokens. Otherwise nothing changes: the note of the card says what to do."""
        gr = self.gr
        if card == "local":
            return self.guide_find_local()
        c = firstrun.CARDS.get(card)
        if not c:
            return [gr.update(), ""]
        try:
            have = cfg.api_key(c["name"], {"preset": card, "model": ""})
        except Exception:
            have = None
        if not have:
            return [gr.update(choices=[], value=None), ""]
        return self.guide_test(card, "")

    def guide_models_open(self, card, key, current):
        """The list of **Model** when the user opens it: the models of the server (as «Test» does), keeping what is
        typed; when the server cannot be asked, a warning says why and the list stays as it is."""
        gr = self.gr
        if card == "local":
            upd, msg = self.guide_find_local()
            if not upd.get("choices"):
                gr.Warning(msg)
                return gr.update()
            return upd
        c = firstrun.CARDS.get(card)
        if not c:
            return gr.update()
        ok, msg, models = self.s.test_llm(c["name"], card, None, None, key, None)
        if not (ok and models):
            gr.Warning(msg.lstrip("✗ "))
            return gr.update()
        value = current if current in models else firstrun.preferred_model(card, models)
        return gr.update(choices=models, value=value)

    def guide_save(self, card, key, model):
        """[message, key box (emptied), language-model dropdown, privacy line, model dropdown]."""
        gr = self.gr
        if not model:
            return [t("Choose a model first (press «Test» or «Look for local servers»)."), gr.update(), gr.update(),
                    self.privacy_text(), gr.update()]
        if card == "local":
            preset, model_id = self._local.get(model) or ("ollama", str(model).split("|")[-1])
            name = preset
        else:
            preset, model_id, name = card, model, firstrun.CARDS[card]["name"]
        return self.form_save(name, preset, model_id, None, key, None, None, None, None, False, True)

    def guide_examples(self):
        """[intro, choices] of the step «A first model»."""
        gr = self.gr
        have = model_files(self.s.root)
        exs = firstrun.examples()
        names = {Path(f).name for f in have}
        choices = [(f"{title} ({name})", name) for name, title in exs if name not in names]
        value = [firstrun.FIRST_EXAMPLE] if not have and any(v == firstrun.FIRST_EXAMPLE for _, v in choices) else []
        intro = (t("models/ already has: {0}.", ", ".join(sorted(names))) + " ") if have else \
            (t("models/ is empty.") + " ")
        intro += t("A model is a YAML file in models/. Copy an example to start with: you can ask the assistant to "
                   "explain it, check it, or change it into your own model.")
        return [intro, gr.update(choices=choices, value=value)]

    def guide_copy(self, names, model_file):
        """[message, intro, choices, model-file radio]."""
        gr = self.gr
        copied, skipped = firstrun.copy_examples(self.s.root, names or [])
        if not copied and not skipped:
            msg = t("Choose at least one example.")
        else:
            msg = ("✓ " + t("Copied to models/: {0}", ", ".join(copied)) if copied else "") + \
                (("\n\n" if copied else "") + t("Already there, not replaced: {0}", ", ".join(skipped))
                 if skipped else "")
        files = model_files(self.s.root)
        value = model_file if model_file in files else (f"{models_dir(self.s.root).name}/{copied[0]}" if copied
                                                        else (files[0] if files else None))
        return [msg] + self.guide_examples() + [gr.update(choices=files, value=value)]

    def guide_summary(self, model_file):
        """[summary, three suggested messages (buttons)] of the last step."""
        gr = self.gr
        rows = self.guide_rows() or []
        files = model_files(self.s.root)
        mf = model_file if model_file in files else (next((f for f in files if f.endswith("/" + firstrun.FIRST_EXAMPLE)),
                                                          files[0] if files else None))
        text = firstrun.summary(self.s.root, self.s.model_name, rows)
        msgs = firstrun.first_messages(mf)
        buttons = [gr.update(value=m, visible=True) for m in msgs] + [gr.update(visible=False)] * (3 - len(msgs))
        return [text] + buttons[:3]

    def guide_go(self, step, model_file=None):
        """Updates to show another step (the summary is computed when its step is shown)."""
        out = [self.gr.update(selected=step)]
        return out + (self.guide_summary(model_file) if step == 4 else [self.gr.update()] * 4)

    def guide_open(self, model_file):
        """Show the guide again (button «First steps»): [guide, main view, sidebar, step] + programs step."""
        gr = self.gr
        self.start_detection()
        self.check_programs()
        return [gr.update(visible=True), gr.update(visible=False), gr.update(open=False), gr.update(selected=0)] + \
            self.guide_programs() + self.guide_examples()

    def guide_finish(self, text, model_file):
        """Leave the guide for the app (remembered for this work folder): [guide, main view, sidebar, message box,
        model-file radio, language-model dropdown, privacy line, model dropdown]."""
        gr = self.gr
        firstrun.mark_done(self.s.root)
        files = model_files(self.s.root)
        mf = model_file if model_file in files else (next((f for f in files if f.endswith("/" + firstrun.FIRST_EXAMPLE)),
                                                          files[0] if files else None))
        names, current = self.s.models()
        msg = text if text else gr.update()
        return [gr.update(visible=False), gr.update(visible=True), gr.update(open=True), msg,
                gr.update(choices=files, value=mf), gr.update(choices=names, value=current, interactive=bool(names)),
                self.privacy_text(), self.llm_id_show(current)]

    def guide_tick(self, version, key, path):
        """Every two seconds while the guide is open: redraw the programs step when a check or the detection ends,
        and check the programs again when a `hepmate init` job ends (its result goes to the message, and the next
        program found is proposed). [version, table, program, path, command, message]"""
        gr = self.gr
        msg = gr.update()
        for j in list(self.s.toolbox.jobs.jobs.values()):
            if j.status != "running" and j.label.startswith(("hepmate init ", "hepmate get ")) and \
                    j.id not in self._init_jobs:
                self._init_jobs.add(j.id)
                self.check_programs()
                self.start_detection()
                self._advance = True                      # propose the next program found
                if j.returncode == 0:
                    msg = "✓ " + t("Done: {0}", j.label)
                else:
                    tail = "\n".join(list(j.tail)[-8:])
                    msg = "✗ " + t("Failed: {0}", j.label) + (f"\n\n```\n{tail}\n```" if tail else "")
        v = self.guide_version()
        if v == version or self.programs["running"] or self.found["running"]:
            return [version, gr.update(), gr.update(), gr.update(), gr.update(), msg]
        if self._advance:
            self._advance, key, path = False, None, None
        return [v] + self.guide_programs(key, path) + [msg]

    # ------------------------------------------------------------------ aptitude test (step D2; aptitude.py)
    def _apt_running(self):
        j = self.s.toolbox.jobs.get(self._apt_job) if self._apt_job else None
        return j if j is not None and j.status == "running" else None

    def aptitude_line(self):
        """One line under the language model: its last aptitude test, or that one is running."""
        j = self._apt_running()
        if j is not None:
            return "⋯ " + t("Aptitude test running ({0} s): see Jobs.", round(j.seconds))
        e = self.s.model_entry
        if not (self.s.model_name and e):
            return ""
        return apt.short_text(apt.load_result(self.s.model_name, e.get("model"), latest=True))

    def aptitude_report(self):
        """The guide's text under the button: running, or every criterion of the last test of the model."""
        j = self._apt_running()
        if j is not None:
            return "⋯ " + t("Aptitude test running ({0} s): see Jobs.", round(j.seconds))
        e = self.s.model_entry
        if not (self.s.model_name and e and self._apt_job):
            return self.gr.update()
        res = apt.load_result(self.s.model_name, e.get("model"), latest=True)
        return apt.report(res) if res else self.gr.update()

    def aptitude_ask(self):
        """[confirmation box, its text]: what the test costs, before it runs."""
        gr = self.gr
        if not (self.s.model_name and self.s.model_entry):
            gr.Info(t("Choose a model first."))
            return [gr.update(visible=False), ""]
        if self._apt_running() is not None:
            gr.Info(t("That command is already running (see Jobs)."))
            return [gr.update(visible=False), ""]
        return [gr.update(visible=True), apt.question(self.s.model_name, self.s.model_entry, self.s.root)]

    def aptitude_run(self):
        """Start `hepmate aptitude --model NAME --yes` as a job (the user's click). [box hidden, status]"""
        gr = self.gr
        name, e = self.s.model_name, self.s.model_entry or {}
        if not name:
            return [gr.update(visible=False), ""]
        job, why = self.s.run_command(["aptitude", "--model", name, "--model-id", str(e.get("model")), "--yes"])
        if job is None:
            return [gr.update(visible=False), why]
        self._apt_job = job.id
        return [gr.update(visible=False), "⋯ " + t("Aptitude test running ({0} s): see Jobs.", 0)]

    # ------------------------------------------------------------------ the guide (layout)
    def build_guide(self, tr, visible):
        """The guided first run: a column with five steps (gr.Walkthrough). Returns its components by name."""
        gr = self.gr
        g = {}
        with gr.Column(visible=visible, elem_id="hm-guide") as g["column"]:
            with gr.Walkthrough(selected=0) as g["walk"]:
                with tr(gr.Step(t("Welcome"), id=0), "Welcome"):
                    gr.HTML(sidebar_header_html())
                    g["welcome"] = gr.Markdown(self.guide_welcome_text())
                    self.dynamic[g["welcome"]] = lambda: self.guide_welcome_text()
                    g["lang"] = gr.Dropdown([(name, code) for code, name in i18n.LANGUAGES.items()],
                                            value=i18n.get_language(), label="Language · Idioma · Sprache · Langue · 语言")
                    self.dynamic[g["lang"]] = lambda: self.gr.update(value=i18n.get_language())
                    with gr.Row():
                        g["skip"] = tr(gr.Button(t("Skip the guide"), size="sm"), "Skip the guide", "value")
                        g["next0"] = tr(gr.Button(t("Next"), variant="primary"), "Next", "value")
                with tr(gr.Step(t("Language model"), id=1), "Language model"):
                    g["llm_intro"] = gr.Markdown(t(LLM_INTRO))
                    self.dynamic[g["llm_intro"]] = lambda: t(LLM_INTRO)
                    g["card"] = tr(gr.Radio([(firstrun.card_label(c), c) for c in firstrun.CARDS], value="anthropic",
                                            label=t("Kind of language model")), "Kind of language model")
                    self.dynamic[g["card"]] = lambda: self.gr.update(
                        choices=[(firstrun.card_label(c), c) for c in firstrun.CARDS])
                    g["card_text"] = gr.Markdown(firstrun.card_text("anthropic"))
                    g["key"] = tr(gr.Textbox(type="password", label=t("API key"), max_lines=1), "API key")
                    g["find_local"] = tr(gr.Button(t("Look for local servers"), visible=False, size="sm"),
                                         "Look for local servers", "value")
                    hint = "Opening the list asks the server for its models (no tokens are spent)."
                    g["model"] = tr(tr(gr.Dropdown([], value=None, allow_custom_value=True, label=t("Model"),
                                                   info=t(hint)), "Model"), hint, "info")
                    with gr.Row():
                        g["test"] = tr(gr.Button(t("Test"), size="sm"), "Test", "value")
                        g["save"] = tr(gr.Button(t("Save"), variant="primary", size="sm"), "Save", "value")
                    g["llm_msg"] = gr.Markdown()
                    g["apt_intro"] = gr.Markdown(t(APTITUDE_INTRO))
                    self.dynamic[g["apt_intro"]] = lambda: t(APTITUDE_INTRO)
                    g["apt_btn"] = tr(gr.Button(t("Aptitude test of this model"), size="sm"),
                                      "Aptitude test of this model", "value")
                    with gr.Group(visible=False) as g["apt_box"]:
                        g["apt_q"] = gr.Markdown()
                        with gr.Row():
                            g["apt_yes"] = tr(gr.Button(t("Run the test"), variant="primary", size="sm"),
                                              "Run the test", "value")
                            g["apt_no"] = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                    g["apt_msg"] = gr.Markdown()
                    with gr.Row():
                        g["back1"] = tr(gr.Button(t("Back")), "Back", "value")
                        g["next1"] = tr(gr.Button(t("Next"), variant="primary"), "Next", "value")
                with tr(gr.Step(t("Physics programs"), id=2), "Physics programs"):
                    g["prog_intro"] = gr.Markdown(t(PROGRAMS_INTRO) + " " + t(firstrun.NO_PROGRAMS_NEEDED))
                    self.dynamic[g["prog_intro"]] = lambda: t(PROGRAMS_INTRO) + " " + t(firstrun.NO_PROGRAMS_NEEDED)
                    g["table"] = gr.Markdown(t("Checking the programs…"))
                    with gr.Row(equal_height=True):
                        g["prog"] = tr(gr.Dropdown([], value=None, label=t("Program"), scale=2), "Program")
                        g["path"] = tr(gr.Dropdown([], value=None, allow_custom_value=True, scale=3,
                                                   label=t("Your installation (found, or type the path)")),
                                       "Your installation (found, or type the path)")
                    g["cmd"] = gr.Markdown()
                    with gr.Row():
                        g["add"] = tr(gr.Button(t("Add"), variant="primary", size="sm"), "Add", "value")
                        g["again"] = tr(gr.Button(t("Look again"), size="sm"), "Look again", "value")
                    g["dl_head"] = gr.Markdown(t(DOWNLOAD_INTRO))
                    self.dynamic[g["dl_head"]] = lambda: t(DOWNLOAD_INTRO)
                    g["dl_ver"] = tr(gr.Dropdown([], value=None, label=t("Version")), "Version")
                    with gr.Row():
                        g["dl_get"] = tr(gr.Button(t("Download and add"), variant="primary", size="sm"),
                                         "Download and add", "value")
                        g["dl_list"] = tr(gr.Button(t("Look for versions"), size="sm"), "Look for versions", "value")
                        g["dl_done"] = tr(gr.Button(t("I have downloaded it"), size="sm", visible=False),
                                          "I have downloaded it", "value")
                    g["dl_file"] = tr(gr.Textbox("", visible=False, lines=1,
                                                 label=t("Or the archive you downloaded, if it is not in your Downloads "
                                                         "folder (its path)")),
                                      "Or the archive you downloaded, if it is not in your Downloads folder (its path)")
                    with gr.Group(visible=False, elem_id="hm-confirm") as dl_box:
                        g["dl_box"] = dl_box
                        g["dl_q"] = gr.Markdown()
                        with gr.Row():
                            g["dl_yes"] = tr(gr.Button(t("Download"), variant="primary", size="sm"), "Download",
                                             "value")
                            g["dl_no"] = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                    g["prog_msg"] = gr.Markdown()
                    with gr.Row():
                        g["back2"] = tr(gr.Button(t("Back")), "Back", "value")
                        g["next2"] = tr(gr.Button(t("Next"), variant="primary"), "Next", "value")
                with tr(gr.Step(t("A first model"), id=3), "A first model"):
                    intro, choices = self.guide_examples()
                    g["ex_intro"] = gr.Markdown(intro)
                    g["examples"] = tr(gr.CheckboxGroup(choices["choices"], value=choices["value"],
                                                        label=t("Examples")), "Examples")
                    g["copy"] = tr(gr.Button(t("Copy to models/"), variant="primary", size="sm"), "Copy to models/",
                                   "value")
                    g["ex_msg"] = gr.Markdown()
                    with gr.Row():
                        g["back3"] = tr(gr.Button(t("Back")), "Back", "value")
                        g["next3"] = tr(gr.Button(t("Next"), variant="primary"), "Next", "value")
                with tr(gr.Step(t("Ready"), id=4), "Ready"):
                    g["summary"] = gr.Markdown()
                    g["try"] = gr.Markdown(t("Start with one of these messages, or write your own:"))
                    self.dynamic[g["try"]] = lambda: t("Start with one of these messages, or write your own:")
                    g["ask"] = [gr.Button("", size="sm") for _ in range(3)]
                    with gr.Row():
                        g["back4"] = tr(gr.Button(t("Back")), "Back", "value")
                        g["start"] = tr(gr.Button(t("Start"), variant="primary"), "Start", "value")
            g["version"] = gr.State("")
            g["timer"] = gr.Timer(2.0, active=visible)
        return g

    def guide_welcome_text(self):
        return t(WELCOME) + "\n\n" + t("Work folder: {0}", f"`{self.s.root}`") + "\n\n" + t(PRIVACY_NOTE)

    def wire_guide(self, g, m):
        """Events of the guide; ``m`` has the components of the app it changes."""
        gr = self.gr
        nav = [g["walk"], g["summary"]] + g["ask"]
        for btn, step in ((g["next0"], 1), (g["back1"], 0), (g["next1"], 2), (g["back2"], 1), (g["next2"], 3),
                          (g["back3"], 2), (g["next3"], 4), (g["back4"], 3)):
            btn.click(lambda mf, step=step: self.guide_go(step, mf), [m["model_file"]], nav, show_progress="hidden")
        leave = [g["column"], m["main_row"], m["sidebar"], m["msg"], m["model_file"], m["llm"], m["privacy"],
                 m["llm_id"]]
        for btn in (g["skip"], g["start"]):
            btn.click(lambda mf: self.guide_finish("", mf), [m["model_file"]], leave).then(
                lambda: gr.Timer(active=False), None, [g["timer"]], js=CLOSE_SIDEBAR_JS).then(
                self.model_panels, [m["model_file"]], m["panels"], show_progress="hidden").then(
                self.chain_panels, [m["model_file"]], m["chain"], show_progress="hidden")
        for btn in g["ask"]:
            btn.click(self.guide_finish, [btn, m["model_file"]], leave).then(
                lambda: gr.Timer(active=False), None, [g["timer"]], js=CLOSE_SIDEBAR_JS).then(
                self.model_panels, [m["model_file"]], m["panels"], show_progress="hidden").then(
                self.chain_panels, [m["model_file"]], m["chain"], show_progress="hidden")
        programs = [g["table"], g["prog"], g["path"], g["cmd"]]
        m["guide_open"].click(self.guide_open, [m["model_file"]],
                              [g["column"], m["main_row"], m["sidebar"], g["walk"]] + programs +
                              [g["ex_intro"], g["examples"]]).then(
            lambda: gr.Timer(active=True), None, [g["timer"]])
        g["lang"].input(lambda code, mf: self.choose_language(code, mf), [g["lang"], m["model_file"]], m["texts"],
                        show_progress="hidden").then(self.guide_programs, [g["prog"], g["path"]], programs,
                                                     show_progress="hidden")
        g["card"].input(self.guide_card, [g["card"]], [g["card_text"], g["key"], g["find_local"], g["test"],
                                                       g["model"]]).then(
            self.guide_autolist, [g["card"]], [g["model"], g["llm_msg"]], show_progress="hidden")
        g["next0"].click(self.guide_autolist, [g["card"]], [g["model"], g["llm_msg"]], show_progress="hidden")
        g["model"].focus(self.guide_models_open, [g["card"], g["key"], g["model"]], [g["model"]])
        g["find_local"].click(self.guide_find_local, None, [g["model"], g["llm_msg"]])
        g["test"].click(self.guide_test, [g["card"], g["key"]], [g["model"], g["llm_msg"]])
        g["save"].click(self.guide_save, [g["card"], g["key"], g["model"]],
                        [g["llm_msg"], g["key"], m["llm"], m["privacy"], m["llm_id"]])
        g["prog"].input(self.guide_pick, [g["prog"]], [g["path"], g["cmd"]])
        g["path"].change(self.guide_command, [g["prog"], g["path"]], [g["cmd"]], show_progress="hidden")
        g["add"].click(self.guide_add, [g["prog"], g["path"]], [g["prog_msg"]])
        # another program (chosen by the user, or proposed when a job ends): its versions are looked for again
        g["prog"].change(lambda: (self.gr.update(choices=[], value=None), self.gr.update(visible=False),
                                  self.gr.update(visible=False), self.gr.update(visible=False, value="")), None,
                         [g["dl_ver"], g["dl_box"], g["dl_done"], g["dl_file"]], show_progress="hidden")
        versions_out = [g["dl_ver"], g["prog_msg"], g["dl_done"], g["dl_file"]]
        g["dl_list"].click(self.guide_versions, [g["prog"]], versions_out)
        g["dl_done"].click(self.guide_versions, [g["prog"]], versions_out)
        g["dl_get"].click(self.guide_get_ask, [g["prog"], g["dl_ver"], g["dl_file"]],
                          [g["dl_box"], g["dl_q"], g["prog_msg"]])
        g["dl_no"].click(lambda: self.gr.update(visible=False), None, [g["dl_box"]])
        g["dl_yes"].click(self.guide_get_run, [g["prog"], g["dl_ver"], g["dl_file"]], [g["dl_box"], g["prog_msg"]])
        g["again"].click(self.guide_look_again, None, [g["prog_msg"]])
        g["copy"].click(self.guide_copy, [g["examples"], m["model_file"]],
                        [g["ex_msg"], g["ex_intro"], g["examples"], m["model_file"]])
        g["timer"].tick(self.guide_tick, [g["version"], g["prog"], g["path"]], [g["version"]] + programs +
                        [g["prog_msg"]], show_progress="hidden").then(
            self.aptitude_report, None, [g["apt_msg"]], show_progress="hidden")
        g["apt_btn"].click(self.aptitude_ask, None, [g["apt_box"], g["apt_q"]])
        g["apt_no"].click(lambda: self.gr.update(visible=False), None, [g["apt_box"]])
        g["apt_yes"].click(self.aptitude_run, None, [g["apt_box"], g["apt_msg"]])

    # ------------------------------------------------------------------ layout
    def build(self):
        gr, s = self.gr, self.s
        names, current = s.models()
        files = model_files(s.root)
        self.texts = {}                    # component -> {property: English text}: redrawn when the language changes
        self.dynamic = {}                  # component -> function returning its update in the current language

        def tr(comp, key, prop="label"):
            self.texts.setdefault(comp, {})[prop] = key
            return comp

        first = self.guide_due()
        with gr.Blocks(title="HEPmate", analytics_enabled=False, fill_height=True, fill_width=True) as demo:
            with gr.Sidebar(open=not first, width=300) as sidebar:
                gr.HTML(sidebar_header_html())
                with gr.Row():
                    theme = tr(gr.Button(t("Light / dark"), size="sm", min_width=80), "Light / dark", "value")
                    close = tr(gr.Button(t("Close HEPmate"), size="sm", min_width=80), "Close HEPmate", "value")
                language = gr.Dropdown([(name, code) for code, name in i18n.LANGUAGES.items()],
                                       value=i18n.get_language(), show_label=False, container=False,
                                       elem_id="hm-language")
                guide_open = tr(gr.Button(t("First steps"), size="sm"), "First steps", "value")
                with gr.Group(visible=False, elem_id="hm-close-ask") as close_box:
                    close_text = gr.Markdown()
                    with gr.Row():
                        close_yes = tr(gr.Button(t("Close"), variant="stop", size="sm"), "Close", "value")
                        close_no = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                closed_text = gr.Markdown()
                with tr(gr.Accordion(t("Conversations"), open=True), "Conversations"):
                    convs = tr(tr(gr.Dropdown([], label=t("Saved conversations"), filterable=True,
                                              info=t("Choose one to see it and continue it.")),
                                  "Saved conversations"), "Choose one to see it and continue it.", "info")
                    delete_conv = tr(gr.Button(t("Delete the selected conversation"), size="sm"),
                                     "Delete the selected conversation", "value")
                    with gr.Group(visible=False) as delete_box:
                        delete_text = gr.Markdown()
                        with gr.Row():
                            delete_yes = tr(gr.Button(t("Delete"), variant="stop", size="sm"), "Delete", "value")
                            delete_no = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                work_md = gr.Markdown(self.work_folder_text())
                model_file = tr(gr.Radio(files, value=files[0] if files else None, label=t("Model files (models/)")),
                                "Model files (models/)")
                refresh_models = tr(gr.Button(t("Refresh the list"), size="sm"), "Refresh the list", "value")
                tr(gr.Markdown(t("**Language model**")), "**Language model**", "value")
                llm = tr(gr.Dropdown(names, value=current, label=t("Service"), interactive=bool(names)), "Service")
                llm_id = tr(gr.Dropdown(self.s.llm_entry(current) and [self.s.llm_entry(current).get("model")] or [],
                                        value=(self.s.llm_entry(current) or {}).get("model"), allow_custom_value=True,
                                        label=t("Model"), interactive=bool(names)), "Model")
                privacy = gr.Markdown(self.privacy_text())
                apt_md = gr.Markdown(self.aptitude_line())
                apt_btn = tr(gr.Button(t("Aptitude test of this model"), size="sm"), "Aptitude test of this model",
                             "value")
                with gr.Group(visible=False) as apt_box:
                    apt_q = gr.Markdown()
                    with gr.Row():
                        apt_yes = tr(gr.Button(t("Run the test"), variant="primary", size="sm"), "Run the test",
                                     "value")
                        apt_no = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                with tr(gr.Accordion(t("Add or remove language models"), open=not names),
                        "Add or remove language models"):
                    lm_preset = tr(gr.Dropdown(self.preset_choices(), value="anthropic", label=t("Kind of server")),
                                   "Kind of server")
                    self.dynamic[lm_preset] = lambda: self.gr.update(choices=self.preset_choices())
                    lm_note = gr.Markdown(self.form_preset("anthropic")[3])
                    lm_name = tr(tr(gr.Textbox(label=t("Name"), placeholder="claude", max_lines=1,
                                               info=t("a short name of the service (e.g. claude), shown in Service; with the name of an existing service of the same kind, the model is added to its list")), "Name"),
                                 "a short name of the service (e.g. claude), shown in Service; with the name of an existing service of the same kind, the model is added to its list", "info")
                    lm_model = tr(tr(gr.Dropdown([], value=None, allow_custom_value=True,
                                                 label=t("Model on the server"),
                                                 info=t("e.g. claude-sonnet-5-5 or qwen3:14b; «Test» lists the "
                                                        "models of the server")), "Model on the server"),
                                  "e.g. claude-sonnet-5-5 or qwen3:14b; «Test» lists the models of the server", "info")
                    lm_url = tr(gr.Textbox(value=PRESETS["anthropic"][0], label=t("Address of the server"),
                                           max_lines=1), "Address of the server")
                    lm_key = tr(tr(gr.Textbox(type="password", label=t("API key"), max_lines=1,
                                              info=t("kept in the system keyring, never in a file; empty: the "
                                                     "key already stored, or an environment variable")), "API key"),
                                "kept in the system keyring, never in a file; empty: the key already stored, or an "
                                "environment variable", "info")
                    lm_env = tr(gr.Textbox(label=t("Environment variable with the key (optional)"), max_lines=1,
                                           placeholder=PRESETS["anthropic"][1]),
                                "Environment variable with the key (optional)")
                    with tr(gr.Accordion(t("Advanced"), open=False), "Advanced"):
                        lm_reason = tr(gr.Textbox(label=t("Thinking of the model (e.g. none, low, high)"),
                                                  max_lines=1), "Thinking of the model (e.g. none, low, high)")
                        lm_timeout = tr(gr.Number(label=t("Seconds to wait without news (empty: 900 local, 300 "
                                                          "cloud)"), precision=0, minimum=1),
                                        "Seconds to wait without news (empty: 900 local, 300 cloud)")
                        lm_tools = tr(gr.Dropdown(["auto", "native", "json"], value="auto",
                                                  label=t("Tool calling")), "Tool calling")
                        lm_nostream = tr(gr.Checkbox(label=t("Wait for whole answers (no streaming)")),
                                         "Wait for whole answers (no streaming)")
                    lm_default = tr(gr.Checkbox(label=t("Make it the default model"), value=not names),
                                    "Make it the default model")
                    with gr.Row():
                        lm_test = tr(gr.Button(t("Test"), size="sm"), "Test", "value")
                        lm_save = tr(gr.Button(t("Save"), variant="primary", size="sm"), "Save", "value")
                    lm_msg = gr.Markdown()
                    with gr.Row():
                        lm_make_default = tr(gr.Button(t("Make the selected service the default"), size="sm"),
                                             "Make the selected service the default", "value")
                        lm_remove = tr(gr.Button(t("Remove the selected service"), size="sm"),
                                       "Remove the selected service", "value")
                    with gr.Row(equal_height=True):
                        lm_new_name = tr(gr.Textbox(label=t("New name of the selected service"), max_lines=1,
                                                    scale=2), "New name of the selected service")
                        lm_rename = tr(gr.Button(t("Rename"), size="sm", scale=1, min_width=80), "Rename", "value")
                    lm_forget = tr(gr.Button(t("Take the selected model out of the service"), size="sm"),
                                   "Take the selected model out of the service", "value")
                    with gr.Group(visible=False) as lm_remove_box:
                        lm_remove_text = gr.Markdown()
                        with gr.Row():
                            lm_remove_yes = tr(gr.Button(t("Remove"), variant="stop", size="sm"), "Remove", "value")
                            lm_remove_no = tr(gr.Button(t("Cancel"), size="sm"), "Cancel", "value")
                with tr(gr.Accordion(t("Programs"), open=False), "Programs"):
                    programs = gr.Markdown(self.programs_text())
                    recheck = tr(gr.Button(t("Check again"), size="sm"), "Check again", "value")
                programs_version = gr.State(0)
            guide = self.build_guide(tr, visible=first)
            with gr.Row(equal_height=False, visible=not first) as main_row:
                with gr.Column(scale=3, min_width=480):
                    hint = "Ask a question, describe a model, or ask to run the checks of a model of models/."
                    chatbot = tr(gr.Chatbot(value=s.snapshot().chat, height="68vh", latex_delimiters=LATEX,
                                            feedback_options=None, buttons=["copy", "copy_all"], show_label=False,
                                            placeholder=t(hint)), hint, "placeholder")
                    with gr.Group(visible=False, elem_id="hm-confirm") as confirm_box:
                        confirm_text = gr.Markdown()
                        with gr.Row():
                            approve = tr(gr.Button(t("Approve"), variant="primary"), "Approve", "value")
                            reject = tr(gr.Button(t("Do not approve"), variant="secondary"), "Do not approve",
                                        "value")
                    status = gr.Markdown("", elem_id="hm-status")
                    hint = "Message for the assistant (Enter sends, Shift+Enter is a new line)"
                    msg = tr(gr.Textbox(show_label=False, lines=1, max_lines=12, placeholder=t(hint)), hint,
                             "placeholder")
                    with gr.Row():
                        send = tr(gr.Button(t("Send"), variant="primary", scale=3, min_width=100), "Send", "value")
                        stop = tr(gr.Button(t("Stop"), variant="stop", interactive=False, scale=1, min_width=100),
                                  "Stop", "value")
                        new = tr(gr.Button(t("New conversation"), scale=1, min_width=160), "New conversation",
                                 "value")
                        attach = tr(gr.UploadButton(t("Attach files"), file_count="multiple", type="filepath",
                                                    scale=1, min_width=140), "Attach files", "label")
                    attached = gr.Markdown(self.uploads_line(), elem_id="hm-attached")
                with gr.Column(scale=2, min_width=360):
                    with gr.Tabs():
                        with tr(gr.Tab(t("Jobs")), "Jobs"):
                            jobs_md = gr.Markdown(jobs_table([]))
                            with gr.Row():
                                job_id = tr(gr.Dropdown([], label=t("Job"), scale=3), "Job")
                                cancel_job = tr(gr.Button(t("Cancel the job"), variant="stop", size="sm", scale=1),
                                                "Cancel the job", "value")
                            job_log = tr(gr.Code(label=t("Last lines"), interactive=False, lines=12), "Last lines")
                        with tr(gr.Tab(t("Chain")), "Chain"):
                            chain_md = gr.Markdown()
                            with gr.Row():
                                chain_choice = tr(gr.Dropdown([], label=t("Stage"), scale=3), "Stage")
                                chain_run = tr(gr.Button(t("Run"), variant="primary", size="sm", scale=1), "Run",
                                               "value")
                            chain_cmd = gr.Markdown()
                            chain_refresh = tr(gr.Button(t("Refresh"), size="sm"), "Refresh", "value")
                        with tr(gr.Tab(t("Results")), "Results"):
                            key = gr.Markdown(latex_delimiters=LATEX)
                            summary_choice = gr.Dropdown([], label="summary.json")
                            summary_json = gr.JSON(open=False)
                            refresh_results = tr(gr.Button(t("Refresh"), size="sm"), "Refresh", "value")
                        with tr(gr.Tab(t("Plots")), "Plots"):
                            gallery = gr.Gallery(columns=2, height="auto", allow_preview=True, show_label=False)
                        with tr(gr.Tab(t("Reports")), "Reports"):
                            report_state = gr.Markdown()
                            with gr.Row():
                                report_pdf = tr(gr.Checkbox(label=t("Also the PDF (pdflatex)"), scale=1),
                                                "Also the PDF (pdflatex)")
                                report_make = tr(gr.Button(t("Generate the reports"), variant="primary", size="sm",
                                                           scale=1), "Generate the reports", "value")
                            report_choice = gr.Radio([], show_label=False)
                            report_md = gr.Markdown(latex_delimiters=LATEX, max_height="60vh")
                            report_tex = gr.Code(language="latex", interactive=False, lines=25, visible=False,
                                                 show_label=False)
                            report_files = tr(gr.File(label=t("Files"), file_count="multiple", interactive=False),
                                              "Files")
                        with gr.Tab("YAML"):
                            yaml_code = gr.Code(language="yaml", interactive=False, lines=30, show_label=False)
            timer = gr.Timer(2.0)

            finished = gr.State(0)
            seen = gr.Number(value=-1, precision=0, visible=False)     # held by the page, not a State of the server
            remote = gr.Checkbox(value=False, visible=False)
            view = [chatbot, confirm_box, confirm_text, status, send, stop, seen]
            panels = [yaml_code, key, summary_choice, summary_json, gallery]
            reports = [report_state, report_choice, report_md, report_tex, report_files]
            chain = [chain_md, chain_choice, chain_cmd] + reports
            for trigger in (send.click, msg.submit):
                trigger(self.send, [msg, model_file], [msg] + view, show_progress="hidden").then(
                    self.uploads_line, None, [attached], show_progress="hidden").then(
                    self.model_panels, [model_file], panels, show_progress="hidden").then(
                    self.chain_panels, [model_file], chain, show_progress="hidden").then(
                    self.conversation_list, None, [convs], show_progress="hidden")
            stop.click(self.stop, None, None)
            approve.click(self.approve, None, None)
            reject.click(self.reject, None, None)
            new.click(self.new_conversation, None, [chatbot, convs]).then(self.uploads_line, None, [attached])
            attach.upload(self.attach, [attach], [attached], show_progress="hidden")
            chatbot.clear(self.new_conversation, None, [chatbot, convs])   # the bin icon: a new conversation
            theme.click(None, None, None, js=THEME_TOGGLE_JS)
            texts = list(self.texts) + list(self.dynamic) + [work_md, privacy, programs, jobs_md, key, language]
            language.input(self.choose_language, [language, model_file], texts, show_progress="hidden").then(
                self.chain_panels, [model_file], chain, show_progress="hidden")
            convs.input(self.open_conversation, [convs], [chatbot, convs, model_file]).then(
                self.follow, None, view, show_progress="hidden")
            delete_conv.click(self.ask_delete, [convs], [delete_box, delete_text])
            delete_no.click(lambda: self.gr.update(visible=False), None, [delete_box])
            delete_yes.click(self.delete_conversation, [convs], [delete_box, chatbot, convs])
            close.click(self.ask_close, [remote], [close_box, close_text])
            close_no.click(lambda: self.gr.update(visible=False), None, [close_box])
            close_yes.click(self.close_app, None, [close_box, closed_text])
            llm.change(self.choose_llm, [llm], [privacy]).then(self.aptitude_line, None, [apt_md],
                                                               show_progress="hidden")
            llm_id.input(self.aptitude_line, None, [apt_md], show_progress="hidden")
            apt_btn.click(self.aptitude_ask, None, [apt_box, apt_q])
            apt_no.click(lambda: self.gr.update(visible=False), None, [apt_box])
            apt_yes.click(self.aptitude_run, None, [apt_box, apt_md]).then(
                self.jobs, [job_id], [jobs_md, job_id, job_log], show_progress="hidden")
            llm.change(self.llm_id_show, [llm], [llm_id])
            llm_id.focus(self.llm_id_list, [llm], [llm_id])
            llm_id.input(self.pick_llm_id, [llm, llm_id], [llm_id, privacy])
            llm.change(self.form_load, [llm], [lm_preset, lm_name, lm_model, lm_url, lm_key, lm_env, lm_note,
                                               lm_reason, lm_timeout, lm_tools, lm_nostream, lm_default])
            lm_model.focus(self.form_models, [lm_name, lm_preset, lm_model, lm_url, lm_key, lm_env], [lm_model])
            lm_preset.input(self.form_preset, [lm_preset], [lm_url, lm_key, lm_env, lm_note])
            lm_test.click(self.form_test, [lm_name, lm_preset, lm_model, lm_url, lm_key, lm_env], [lm_model, lm_msg])
            lm_save.click(self.form_save, [lm_name, lm_preset, lm_model, lm_url, lm_key, lm_env, lm_reason, lm_timeout,
                                           lm_tools, lm_nostream, lm_default], [lm_msg, lm_key, llm, privacy, llm_id])
            lm_make_default.click(self.make_default, [llm], [lm_msg])
            lm_remove.click(self.ask_remove_llm, [llm], [lm_remove_box, lm_remove_text])
            lm_rename.click(self.rename_llm, [llm, lm_new_name], [llm, lm_new_name, lm_msg])
            lm_forget.click(self.forget_llm_id, [llm, llm_id], [llm_id, privacy, lm_msg])
            lm_remove_no.click(lambda: self.gr.update(visible=False), None, [lm_remove_box])
            lm_remove_yes.click(self.remove_llm, [llm], [lm_remove_box, llm, privacy, lm_msg])
            model_file.change(self.model_panels, [model_file], panels).then(
                self.chain_panels, [model_file], chain, show_progress="hidden")
            chain_choice.change(self.chain_command, [chain_choice], [chain_cmd])
            chain_run.click(self.run_stage, [chain_choice, model_file], None).then(
                self.jobs, [job_id], [jobs_md, job_id, job_log], show_progress="hidden")
            chain_refresh.click(self.chain_panels, [model_file], chain)
            report_choice.change(self.report_view, [model_file, report_choice], [report_md, report_tex])
            report_make.click(self.make_reports, [model_file, report_pdf], None).then(
                self.jobs, [job_id], [jobs_md, job_id, job_log], show_progress="hidden")
            refresh_models.click(self.refresh_models, [model_file], [model_file])
            refresh_results.click(self.model_panels, [model_file], panels)
            summary_choice.change(self.summary, [model_file, summary_choice], [summary_json])
            recheck.click(self.check_programs, None, None)
            cancel_job.click(self.cancel_job, [job_id], None)
            job_id.change(lambda j: self.s.job_log(j) if j else "", [job_id], [job_log])
            timer.tick(self.tick, [job_id, programs_version, finished, model_file],
                       [jobs_md, job_id, job_log, programs, programs_version, finished] + chain + [apt_md],
                       show_progress="hidden")
            timer.tick(self.sync, [seen], view + [convs], show_progress="hidden")
            demo.load(None, None, None, js=CLOSE_SIDEBAR_JS)
            demo.load(None, None, [remote], js=REMOTE_JS)
            demo.load(self.redraw, [model_file], texts, show_progress="hidden").then(
                self.model_panels, [model_file], panels, show_progress="hidden").then(
                self.chain_panels, [model_file], chain, show_progress="hidden")
            demo.load(self.follow, None, view, show_progress="hidden")
            demo.load(self.llm_id_show, [llm], [llm_id], show_progress="hidden")
            demo.load(self.form_load, [llm], [lm_preset, lm_name, lm_model, lm_url, lm_key, lm_env, lm_note,
                                              lm_reason, lm_timeout, lm_tools, lm_nostream, lm_default],
                      show_progress="hidden")
            demo.load(self.conversation_list, None, [convs], show_progress="hidden")
            self.wire_guide(guide, dict(sidebar=sidebar, main_row=main_row, guide_open=guide_open, msg=msg,
                                        model_file=model_file, llm=llm, privacy=privacy, llm_id=llm_id,
                                        lm_key=lm_key, texts=texts, panels=panels, chain=chain))
        self.check_programs()
        if first:
            self.start_detection()
        self.demo = demo
        return demo

WELCOME = ("**Welcome to HEPmate**, your AI companion for high energy physics.\n\n"
           "You describe a model in a YAML file. HEPmate checks it (anomalies, invariance, symmetries, neutrino "
           "masses, potential, running) and runs the physics programs on it: SARAH, SPheno, micrOMEGAs, MadGraph, "
           "Matchete, DsixTools, flavio and smelli. An assistant, the language model you choose, talks with you and "
           "runs HEPmate for you; every result comes from the programs, and every calculation around them is done by "
           "HEPmate's code, never by the language model.\n\n"
           "These steps set up what is missing. Each one can be skipped, and «First steps» in the sidebar opens "
           "this guide again.")
APTITUDE_INTRO = ("Optional: the aptitude test checks, with a short fixed task graded by HEPmate's code, whether the "
                  "chosen model can work with HEPmate (write a model file and read its checks). It runs in a "
                  "temporary work folder and can be repeated from the sidebar.")
PRIVACY_NOTE = ("With a model in the cloud, what you write and the results the assistant reads are sent to its "
                "provider; with a model on this computer, nothing leaves it.")
LLM_INTRO = ("Choose the language model the assistant uses. It is saved for every work folder of this computer; "
             "more can be added, and changed at any time, in the sidebar («Add or remove language models»). The key "
             "goes to the system keyring, never to a file.")
PROGRAMS_INTRO = ("If you already have a program, add it here: HEPmate copies it into tools/ of the work folder "
                  "(wolframscript and the Python of flavio are used where they are).")
DOWNLOAD_INTRO = ("Or let HEPmate download it: choose the program, look for its versions and pick one (the one "
                  "validated with HEPmate is marked). Before downloading you see where it comes from, where it goes "
                  "and its size. Mathematica is not downloaded (it needs your license); compilers and libraries are "
                  "installed by you.")


def runinfo_state(state):
    from .. import runinfo
    return runinfo.state_text(state)


def chain_table(st):
    """Markdown table of ``runinfo.status`` for the Chain tab (the stages whose program is not set up go in one line
    below it)."""
    from .. import runinfo
    esc = lambda x: str(x).replace("|", "\\|").replace("`", "'")
    head = t("Chain of {0} ({1}); point of the EFT chain: {2}", st["model"], st["spec"], st["eft_point"])
    lines = [head, "", f"| | {t('stage')} | {t('state')} | {t('last run')} |", "|:-:|---|---|---|"]
    off = []
    for r in st["rows"]:
        name = r["stage"] + (f" · {r['point']}" if r["point"] else "")
        if r["state"] == "unavailable":
            off.append(name)
            continue
        why = "; ".join(r["reasons"] + [f"*{n}*" for n in r["notes"]])
        when = ""
        if r["finished"]:
            try:
                when = time.strftime("%d/%m %H:%M", time.strptime(r["finished"], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                when = r["finished"]
        lines.append(f"| {r['mark']} | {esc(name)} | {esc(runinfo.state_text(r['state']))}" +
                     (f"<br><small>{esc(why)}</small>" if why else "") + f" | {esc(when)} |")
    n = {k: sum(r["state"] == k for r in st["rows"]) for k in runinfo.MARK}
    lines += ["", t("✓ {0} up to date · ⚠ {1} outdated · ✗ {2} failed · – {3} not run · ? {4} without a record",
                    n["ok"], n["outdated"], n["failed"], n["missing"], n["unrecorded"])]
    if off:
        lines += ["", "· " + t("Not set up in this work folder (see Programs): {0}", ", ".join(off))]
    return "\n".join(lines)


def conversation_label(c):
    """"26/11 06:41 · title" for the list of saved conversations."""
    when = time.strftime("%d/%m %H:%M", time.localtime(c.get("updated") or c.get("created") or 0))
    return f"{when} · {c.get('title') or c['id']}"


def jobs_table(rows):
    """Markdown table of the jobs (newest first)."""
    head = f"| {t('started')} | {t('command')} | {t('status')} |\n|---|---|---|"
    esc = lambda x: str(x).replace("|", "\\|").replace("`", "'")
    return "\n".join([head] + [f"| {esc(r[1])} | `{esc(r[2])}` | {esc(r[3])} |" for r in rows])
