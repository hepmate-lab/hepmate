"""One conversation of the graphical interface (``hepmate ui``), independent of Gradio.

The agent loop runs in a worker thread; its events become chat messages in the format of Gradio's ``Chatbot``
(``{"role", "content", "metadata"}``; a message with a ``metadata`` title is drawn as a collapsible block):

* the answer, as it is streamed;
* the model's reasoning, in a collapsible block;
* every tool call, in a collapsible block whose title is the command and whose body is the result;
* confirmations, in a block that stays open until the user answers with the buttons of the interface.

The interface polls ``snapshot()`` (cheap: a version number changes when something changed) and calls ``send``,
``answer``, ``stop``, ``reset``, ``set_model``, ``open_conversation`` and ``delete_conversation`` from its own
threads. Every conversation is saved in the work folder when it starts and after every turn
(``conversations.Store``), so "New conversation" and leaving the app do not lose it. Everything here is plain Python, so it is
tested with the fake language-model server, without a browser.
"""
import itertools
import shutil
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..i18n import t
from ..workspace import exchange_dir, models_dir, results_dir
from . import config as cfg
from . import conversations, prompt
from .jobs import note as jobs_note
from .loop import Agent, Cancelled
from .providers import ProviderError
from .tools import RUNNING, Toolbox, assistant_settings

MAX_RESULT_CHARS = 4000            # body of a tool block in the chat (the model gets its own, compacted copy)
INTERRUPTED = "[interrupted: the interface was closed during this turn]"


MAX_UPLOAD_BYTES = 200_000_000       # as the binary copies of the assistant's copy_file tool


def upload_name(name):
    """A safe file name for an upload: its last path component, without characters that are awkward in a shell or
    in the YAML of a model; hidden or empty names get a plain one."""
    base = re.split(r"[\\/]", str(name))[-1].strip()
    base = re.sub(r"[^\w.+-]+", "_", base).strip("._") or "upload"
    return base


def uploads_note(uploads):
    """The line for the assistant about the files the user uploaded since the last message (in English, like the
    other notes it gets)."""
    files = ", ".join(f"{u['path']} ({u['bytes']} bytes)" for u in uploads)
    return (f"[automatic note: the user uploaded into the work folder: {files}. Read text files with read_file "
            "when the request needs them; you cannot see images or other binary files, so say so if the user "
            "seems to expect it.]")


@dataclass
class Confirmation:
    id: int
    reason: str
    details: str
    event: threading.Event = field(default_factory=threading.Event)
    answer: bool = False


@dataclass
class Snapshot:
    version: int
    chat: list
    busy: bool
    status: str
    pending: Confirmation = None


class Session:
    def __init__(self, root, model=None, wait=60, max_steps=None):
        self.root = Path(root).resolve()
        self.settings = assistant_settings(self.root)
        self.toolbox = Toolbox(self.root, default_wait=wait, settings=self.settings)
        self.max_steps = max_steps
        self.lock = threading.RLock()
        self.version = 0
        self.chat = []
        self.busy = False
        self.status = ""
        self.pending = None
        self.thread = None
        self._ids = itertools.count(1)
        self._open = {}                    # "content" / "reasoning" -> index of the message being streamed
        self._tools = []                   # indexes of the tool blocks of the current step, in call order
        self._sent_model_file = None       # the model file last mentioned to the assistant
        self._reported_jobs = set()        # jobs whose end the assistant was already told
        self.uploads = []                  # files the user put in exchange/, told with the next message
        self.model_name = self.model_entry = None
        self.model_error = None
        self.store = conversations.Store(self.root)
        self.conv_id = self.conv_title = self.conv_created = None
        self.save_error = None
        self.agent = Agent(None, self.toolbox, prompt.build(self.root), confirm=self._confirm,
                           on_event=self._event, max_steps=max_steps or cfg.LOCAL_LIMITS["max_steps"])
        try:
            self.set_model(model)
        except cfg.ConfigError as e:
            self.model_error = str(e)

    # ------------------------------------------------------------------ models
    def models(self):
        """(names of the configured models, the one in use or the default)."""
        d = cfg.load()
        names = list(d["models"])
        current = self.model_name
        if current is None and names:
            try:
                current = cfg.choose(None, self.settings)[0]
            except cfg.ConfigError:
                current = names[0]
        return names, current

    def set_model(self, name):
        """Use another configured language model; the conversation is kept. Raises ConfigError."""
        with self.lock:
            if self.busy:
                raise cfg.ConfigError(t("wait until the assistant has finished, or stop it, to change the model"))
            name, entry = cfg.choose(name, self.settings)
            provider = cfg.make_provider(name, entry)
            self.agent.provider = provider
            lim = cfg.limits(entry)                     # local or cloud model, or what the entry sets
            self.agent.max_context_chars = lim["max_context_chars"]
            self.toolbox.max_chars = lim["max_tool_chars"]
            self.agent.max_steps = self.max_steps or lim["max_steps"]     # --max-steps wins
            self.model_name, self.model_entry, self.model_error = name, entry, None
            self._touch()
            return name

    def set_model_id(self, name, model_id):
        """Use another model of the same service (e.g. Sonnet instead of Opus in the entry 'claude'): the entry is
        updated in the user's file and used at once. Raises ConfigError."""
        with self.lock:
            if self.busy:
                raise cfg.ConfigError(t("wait until the assistant has finished, or stop it, to change the model"))
        cfg.set_model_id(name, model_id)
        return self.set_model(name)

    def model_ids(self, name, ask=False):
        """(model in use of a service, its models: those saved in the entry and, with ``ask``, those its server
        offers; why the server could not be asked, or "")."""
        e = self.llm_entry(name)
        if not e:
            return None, [], ""
        ids, msg = cfg.model_ids(e), ""
        if ask:
            ok, msg, offered = self.test_llm(name, e.get("preset", "custom"), e.get("model"), e.get("base_url"), None,
                                             e.get("api_key_env"))
            if ok:
                ids, msg = ids + [m for m in offered if m not in ids], ""
        return e.get("model"), ids, msg

    def forget_model_id(self, name, model_id):
        cfg.forget_model_id(name, model_id)
        if name == self.model_name and not self.busy:
            self.set_model(name)

    def rename_llm(self, old, new):
        """Give a service another name (settings, models, default and key are kept). Raises ConfigError."""
        new = (new or "").strip()
        with self.lock:
            if self.busy and old == self.model_name:
                raise cfg.ConfigError(t("wait until the assistant has finished, or stop it, to change the model"))
            cfg.rename_model(old, new)
            if old == self.model_name:
                self.model_name = new
                self.model_entry = dict(cfg.load()["models"][new])
                if self.agent.provider is not None:
                    self.agent.provider.name = new
            self._touch()

    def privacy(self):
        """One line: what leaves the computer with the model in use."""
        if not self.model_entry:
            return ""
        kind, where = cfg.privacy_line(self.model_entry)
        where = f"`{where}`" if "://" in str(where) else where     # not an autolink that swallows "：" in Chinese
        text = (t("Local model at {0}: the conversation stays on this computer.", where) if kind == "local" else
                t("Cloud model ({0}): your messages and the results the assistant reads are sent to {0}.", where))
        return text + (" " + gemini_note() if is_gemini(self.model_entry) else "")

    # ------------------------------------------------------------------ managing the configured models
    def add_llm(self, name, preset, model_id, base_url=None, key=None, key_env=None, tool_mode=None, timeout=None,
                reasoning_effort=None, stream=None, make_default=False):
        """Add (or replace) a model in the user's configuration, as ``hepmate chat --add``; a key typed in the
        interface goes to the system keyring only. Returns (file, problem with the key or None); raises
        ConfigError when the entry is not valid."""
        name = (name or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", name):
            raise cfg.ConfigError(t("the name must be one word of letters, digits, '.', '_' or '-'"))
        if not (model_id or "").strip():
            raise cfg.ConfigError(t("give the name of the model on the server"))
        f = cfg.add_model(name, preset, model_id.strip(), (base_url or "").strip() or None,
                          (key_env or "").strip() or None, tool_mode if tool_mode not in (None, "", "auto") else None,
                          make_default, timeout=timeout or None, reasoning_effort=(reasoning_effort or "").strip() or None,
                          stream=stream)
        problem = None
        if key and key.strip():
            try:
                cfg.store_key(name, key.strip())
            except cfg.ConfigError as e:
                problem = str(e)
        return f, problem

    def llm_entry(self, name):
        """The configuration of a model (a copy), or None."""
        e = cfg.load().get("models", {}).get(name)
        return dict(e) if isinstance(e, dict) else None

    def test_llm(self, name, preset, model_id, base_url=None, key=None, key_env=None):
        """Ask the server for its models with these settings, without saving anything: (ok, message, [models])."""
        from .providers import PRESETS, Provider, is_local
        url = (base_url or "").strip() or PRESETS.get(preset, (None,))[0]
        if not url:
            return False, "✗ " + t("give the address of the server"), []
        entry = {"preset": preset, "model": model_id or ""}
        if key_env:
            entry["api_key_env"] = key_env.strip()
        k = (key or "").strip() or (cfg.api_key(name, entry) if name else None) or \
            (os.environ.get(cfg.key_env(entry)) if cfg.key_env(entry) else None)
        if not k and cfg.key_env(entry) and not is_local(url):
            return False, "✗ " + t("this server needs an API key: type it above, or set the environment variable {0}",
                                   cfg.key_env(entry)), []
        try:
            models = Provider(url, model_id or "-", api_key=k, timeout=30, retries=0).list_models()
        except ProviderError as e:
            return False, f"✗ {e}", []
        except Exception as e:
            return False, f"✗ {type(e).__name__}: {e}", []
        msg = t("✓ The server at {0} answers.", url)
        if models:
            msg += " " + t("{0} models there.", len(models))
            if model_id and model_id not in models:
                msg += " " + t("⚠ '{0}' is not in that list.", model_id)
        return True, msg, [m for m in models if m]

    def remove_llm(self, name):
        """Remove a configured model (and its stored key). If it was in use, the default one is used instead."""
        cfg.remove_with_key(name)
        with self.lock:
            if name == self.model_name and not self.busy:
                self.agent.provider, self.model_name, self.model_entry = None, None, None
                try:
                    self.set_model(None)
                except cfg.ConfigError as e:
                    self.model_error = str(e)
                self._touch()

    def set_default_llm(self, name):
        cfg.set_default(name)

    # ------------------------------------------------------------------ the chain and the reports
    def workspace(self):
        from ..workspace import load_workspace
        return load_workspace(self.root)

    def chain(self, model_file):
        """``hepmate status`` of a model file (``runinfo.status``); raises OSError or ValueError."""
        from .. import runinfo
        return runinfo.status(self.workspace(), self.root / model_file)

    def run_command(self, command):
        """Start ``hepmate <command>`` as a job, from a button of the interface (the user's own click: no language
        model involved), in the language of the interface. (job, None), or (None, why not)."""
        from .. import i18n, runinfo
        line = runinfo.command_line(command)
        if any(j.label == line for j in self.toolbox.jobs.running()):
            return None, t("That command is already running (see Jobs).")
        argv = [self.toolbox.python, "-m", "hepmate"] + [str(x) for x in command] + ["--lang", i18n.get_language()]
        return self.toolbox.jobs.start(argv, cwd=self.root, label=line), None

    def reports(self, model_file):
        """{"folder", "files": [path], "texts": {file name: text}} of results/<Model>/report/."""
        r = results_of(self.root, model_file)
        folder = r["folder"] / "report" if r["folder"] else None
        out = {"folder": folder, "files": [], "texts": {}}
        if folder is None or not folder.is_dir():
            return out
        order = {"report.md": 0, "report.tex": 1, "paper.tex": 2, "report.pdf": 3, "paper.pdf": 4}
        files = sorted((f for f in folder.iterdir() if f.is_file() and f.suffix in (".md", ".tex", ".pdf")),
                       key=lambda f: (order.get(f.name, 9), f.name))
        out["files"] = files
        for f in files:
            if f.suffix in (".md", ".tex"):
                try:
                    out["texts"][f.name] = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    pass
        return out

    # ------------------------------------------------------------------ state
    def _touch(self):
        self.version += 1

    def snapshot(self):
        with self.lock:
            return Snapshot(self.version, [dict(m, metadata=dict(m["metadata"])) if "metadata" in m else dict(m)
                                           for m in self.chat], self.busy, self.status, self.pending)

    def _add(self, role, content, title=None, status=None):
        m = {"role": role, "content": content}
        if title is not None:
            m["metadata"] = {"title": title, "id": next(self._ids)}
            if status:
                m["metadata"]["status"] = status
        self.chat.append(m)
        self._touch()
        return len(self.chat) - 1

    # ------------------------------------------------------------------ a turn
    def send(self, text, model_file=None):
        """Start a turn in the background; False if one is running, the text is empty or no model is usable."""
        text = (text or "").strip()
        with self.lock:
            if self.busy or not text or self.agent.provider is None:
                return False
            self._add("user", text)
            if self.conv_id is None:
                self.conv_id, self.conv_created = conversations.new_id(), time.time()
                self.conv_title = conversations.title_of(text)
            to_model = text
            if self.uploads:
                to_model += "\n\n" + uploads_note(self.uploads)
                self.chat[-1]["content"] += "\n\n" + "\n".join(f"📎 `{u['path']}`" for u in self.uploads)
                self.uploads = []
            if model_file and model_file != self._sent_model_file:
                to_model += "\n\n" + f"(Model file selected in the interface: {model_file})"
                self._sent_model_file = model_file
            jobs = jobs_note(self.toolbox.jobs, self._reported_jobs)     # what runs in the background
            if jobs:
                to_model += "\n\n" + jobs
            self.busy, self.status, self._open, self._tools = True, t("waiting for the model"), {}, []
            self._save(pending_user=to_model)
            self.thread = threading.Thread(target=self._run, args=(to_model,), daemon=True)
            self.thread.start()
            return True

    def _run(self, text):
        answer, problem = None, None
        try:
            answer = self.agent.ask(text)
        except Cancelled:
            problem = t("Stopped. Commands already started keep running in the background (see Jobs).")
        except ProviderError as e:
            problem = t("✗ The language model failed: {0}", e)
            if getattr(e, "kind", None) == "timeout":
                problem += "\n\n" + t("A local model on a CPU can need minutes per step. Options: a longer wait "
                                      "(hepmate chat --add NAME ... --timeout 1800), no thinking "
                                      "(--reasoning-effort none), a smaller model, or a cloud model.")
        except Exception as e:                          # a bug must not leave the interface waiting for ever
            problem = f"✗ {type(e).__name__}: {e}"
        with self.lock:
            self._close_open()
            for i in self._tools:                       # a tool interrupted by Stop
                md = self.chat[i]["metadata"]
                if md.get("status") == "pending":
                    md["status"] = "done"
            if answer is not None and not self.agent.last_shown:
                self._add("assistant", answer)
            if problem:
                self._add("assistant", problem)
            self.busy, self.status, self.pending = False, "", None
            self._save()
            self._touch()

    def stop(self):
        """Stop the running turn; a pending confirmation is answered no."""
        with self.lock:
            if not self.busy:
                return False
            self.agent.cancel()
            self.status = t("stopping…")
            if self.pending:
                self.pending.answer = False
                self.pending.event.set()
            self._touch()
            return True

    def wait(self, timeout=None):
        """Wait for the running turn to end (tests and shutdown)."""
        th = self.thread
        if th is not None:
            th.join(timeout)
        return not self.busy

    def upload(self, source, name=None):
        """Copy a file the user chose in the app into exchange/ (created if needed), never over an existing file
        (``data.csv`` becomes ``data-2.csv``); the assistant is told with the next message. Returns the record
        {"path": "exchange/...", "bytes": n}. A folder, or a file above the size limit, raises ValueError."""
        src = Path(source)
        if not src.is_file():
            raise ValueError(t("{0} is not a file", src.name))
        size = src.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ValueError(t("{0} has {1} MB; the limit is {2} MB", name or src.name, round(size / 1e6),
                               MAX_UPLOAD_BYTES // 1_000_000))
        dest = exchange_dir(self.root, create=True) / upload_name(name or src.name)
        stem, suffix, n = dest.stem, dest.suffix, 2
        while dest.exists():
            dest = dest.with_name(f"{stem}-{n}{suffix}")
            n += 1
        tmp = dest.with_name(f".{dest.name}.part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
        record = {"path": dest.relative_to(self.root).as_posix(), "bytes": size}
        with self.lock:
            self.uploads.append(record)
            self._touch()
        return record

    def reset(self):
        """Start a new conversation (the current one is already saved); False while a turn is running."""
        with self.lock:
            if self.busy:
                return False
            self.agent.reset()
            self.chat, self._sent_model_file, self.uploads = [], None, []
            self.conv_id = self.conv_title = self.conv_created = None
            self._touch()
            return True

    # ------------------------------------------------------------------ saved conversations
    def _save(self, pending_user=None):
        """Write the current conversation (called with the lock held). ``pending_user``: the message of a turn that
        is starting, which the agent has not added to its messages yet. A failure is kept in ``save_error`` and
        never stops the conversation."""
        if self.conv_id is None:
            return
        messages = [m for m in self.agent.messages if m.get("role") != "system"]
        if pending_user is not None:
            messages.append({"role": "user", "content": pending_user})
        try:
            self.store.save({"id": self.conv_id, "title": self.conv_title, "created": self.conv_created,
                             "updated": time.time(), "llm": self.model_name, "model_file": self._sent_model_file,
                             "messages": messages, "chat": self.chat})
            self.save_error = None
        except (OSError, TypeError, ValueError) as e:
            self.save_error = f"{type(e).__name__}: {e}"

    def conversations(self):
        """The saved conversations, the most recently used first (see ``conversations.Store.list``)."""
        return self.store.list()

    def conversation_model_file(self):
        """The model file of the conversation on screen (the one last mentioned to the assistant), or None."""
        return self._sent_model_file

    def open_conversation(self, cid):
        """Show and continue a saved conversation. False while a turn is running; raises OSError or ValueError if
        it cannot be read."""
        with self.lock:
            if self.busy:
                return False
            d = self.store.load(cid)
            chat = []
            for m in d["chat"]:
                if not isinstance(m, dict) or "role" not in m:
                    continue
                m = dict(m)
                if isinstance(m.get("metadata"), dict):
                    m["metadata"] = dict(m["metadata"])
                    if m["metadata"].get("status") == "pending":      # saved in the middle of a turn
                        m["metadata"]["status"] = "done"
                chat.append(m)
            self.agent.reset()
            self.agent.messages += [m for m in d["messages"] if isinstance(m, dict) and m.get("role") != "system"]
            self.agent.repair()                                       # a turn cut by a crash: no dangling calls
            if self.agent.messages[-1].get("role") == "user":         # ... or no answer at all
                self.agent.messages.append({"role": "assistant", "content": INTERRUPTED})
            ids = [m["metadata"].get("id") for m in chat if isinstance(m.get("metadata"), dict)]
            self._ids = itertools.count(max([i for i in ids if isinstance(i, int)], default=0) + 1)
            self.chat, self._sent_model_file = chat, d.get("model_file")
            self.conv_id, self.conv_title = cid, d.get("title") or ""
            self.conv_created = d.get("created") or time.time()
            self._touch()
            return True

    def delete_conversation(self, cid):
        """Delete a saved conversation; deleting the one on screen also starts a new one. False while a turn is
        running."""
        with self.lock:
            if self.busy:
                return False
            if cid == self.conv_id:
                self.reset()
            self.store.delete(cid)
            self._touch()
            return True

    def close(self):
        self.stop()
        self.wait(30)
        self.toolbox.close()

    # ------------------------------------------------------------------ confirmations
    def _confirm(self, reason, details=None):
        with self.lock:
            c = Confirmation(next(self._ids), str(reason), str(details or ""))
            self._close_open()
            body = c.reason + ("\n\n```\n" + c.details.strip() + "\n```" if c.details.strip() else "")
            idx = self._add("assistant", body, title="⚠ " + t("Confirmation needed"), status="pending")
            self.pending, self.status = c, t("waiting for your confirmation")
            self._touch()
        while not c.event.wait(0.2):
            if self.agent.cancel_event.is_set():
                break
        with self.lock:
            md = self.chat[idx]["metadata"]
            md["title"] = ("✓ " + t("Confirmed")) if c.answer else ("✗ " + t("Not confirmed"))
            md["status"] = "done"
            self.pending, self.status = None, t("working")
            self._touch()
        return c.answer

    def answer(self, confirmation_id, yes):
        """The user's answer to a confirmation (from a button); False if it is no longer pending."""
        with self.lock:
            c = self.pending
            if c is None or (confirmation_id is not None and c.id != confirmation_id):
                return False
            c.answer = bool(yes)
            c.event.set()
            return True

    # ------------------------------------------------------------------ events of the loop
    def _close_open(self):
        for part, i in list(self._open.items()):
            md = self.chat[i].get("metadata")
            if md is not None and md.get("status") == "pending":
                md["status"] = "done"
        self._open = {}

    def _event(self, kind, **d):
        with self.lock:
            if kind == "model":
                self._close_open()
                self._tools = []
                self.status = t("waiting for the model")
            elif kind == "delta":
                part = "reasoning" if d["part"] == "reasoning" else "content"
                if part == "content" and "reasoning" in self._open:
                    self._close_open()
                i = self._open.get(part)
                if i is None:
                    i = (self._add("assistant", "", title=t("Reasoning"), status="pending") if part == "reasoning"
                         else self._add("assistant", ""))
                    self._open[part] = i
                self.chat[i]["content"] += d["text"]
                self.status = t("the model is writing")
            elif kind == "model_done":
                self._close_open()
            elif kind == "text":
                self._add("assistant", d["text"])
            elif kind == "tool_start":
                self._close_open()
                self._tools.append(self._add("assistant", "", title="→ " + describe(d["name"], d["arguments"]),
                                             status="pending"))
                self.status = t("running {0}", d["name"])
            elif kind == "tool_end":
                i = next((j for j in self._tools if self.chat[j]["metadata"].get("status") == "pending"), None)
                if i is None:
                    i = self._add("assistant", "", title="→ " + describe(d["name"], d["arguments"]))
                mark, body = format_result(d["result"])
                md = self.chat[i]["metadata"]
                md["title"] = f"{mark} " + md["title"].lstrip("→ ").strip()
                md["status"] = "done"
                self.chat[i]["content"] = body
                self.status = t("waiting for the model")
            elif kind == "trimmed":
                self._add("assistant", t("Older messages were dropped to fit the model's context."),
                          title="ℹ " + t("Context"))
            self._touch()

    # ------------------------------------------------------------------ side panels
    def jobs(self):
        """[[id, started (HH:MM:SS), command, status], ...] of the jobs, newest first; the status in words with the
        time and, for a failure, the exit code."""
        rows = []
        for j in reversed(list(self.toolbox.jobs.jobs.values())):
            st, rc = j.status, j.returncode
            if st == RUNNING:
                text = f"⋯ {t('running')} · {j.seconds:.0f} s"
                prog = j.progress_text()                # scans, fits and profiles: a bar with the points done
                if prog:
                    text += " · " + prog
            elif st == "cancelled":
                text = f"■ {t('cancelled')} · {j.seconds:.0f} s"
            else:
                text = (f"✓ {j.seconds:g} s" if rc == 0 else f"✗ {j.seconds:g} s · {t('exit')} {rc}")
            rows.append([j.id, time.strftime("%H:%M:%S", time.localtime(j.start)), j.label, text])
        return rows

    def job_log(self, job_id, lines=40):
        j = self.toolbox.jobs.get(job_id)
        return "" if j is None else "\n".join(list(j.tail)[-lines:])

    def cancel_job(self, job_id):
        """Cancel a job in the background (it can take a few seconds); False if there is no such running job."""
        j = self.toolbox.jobs.get(job_id)
        if j is None or j.status != RUNNING:
            return False
        threading.Thread(target=j.cancel, daemon=True).start()
        return True


# ---------------------------------------------------------------------- helpers shared with the interface
def describe(name, args):
    """One line for a tool call, as in ``hepmate chat``."""
    from .chat import _describe
    if name == "copy_file" and isinstance(args, dict):
        return f"copy_file {args.get('source', '')} → {args.get('destination', '')}"
    return _describe(name, args)


def format_result(r):
    """(mark, markdown body) of a tool result for the chat."""
    r = r or {}
    if not isinstance(r, dict):
        return "✓", _fence(str(r))
    if "error" in r:
        return "✗", str(r["error"])
    parts = []
    if r.get("status") == RUNNING:
        mark = "…"
        parts.append(t("Running in the background (job {0}, {1} s).", r.get("job_id"), r.get("seconds")))
        if r.get("progress"):
            parts.append(_fence("\n".join(r["progress"])))
    elif "returncode" in r:
        mark = "✓" if r["returncode"] == 0 else "✗"
        parts.append(t("exit code {0}, {1} s", r["returncode"], r.get("seconds")))
    else:
        mark = "✓"
    for w in r.get("warnings", [])[:10]:
        parts.append("> " + str(w).strip())
    if r.get("diff"):
        parts.append(_fence(r["diff"], "diff"))
        if r.get("backup"):
            parts.append(t("(backup: {0})", r["backup"]))
    res = r.get("result")
    if isinstance(res, dict) and res.get("verdict"):
        parts.append("**" + str(res["verdict"]) + "**")
        rows = res.get("summary")
        if isinstance(rows, list):
            parts.append("\n".join("- " + _md_escape(str(x)) for x in rows))
    shown = {k: v for k, v in r.items() if k not in ("status", "returncode", "seconds", "warnings", "diff",
                                                      "backup", "progress", "job_id", "command")}
    if shown:
        text = json.dumps(shown, indent=1, ensure_ascii=False, default=str)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "\n…"
        parts.append(_fence(text, "json"))
    return mark, "\n\n".join(parts)


def _fence(text, lang=""):
    n = max([3] + [len(m) + 1 for m in re.findall(r"`{3,}", text)])
    return "`" * n + lang + "\n" + text.rstrip() + "\n" + "`" * n


def _md_escape(s):
    """Plain text inside markdown: no stray LaTeX ($) or emphasis."""
    return s.replace("\\", "\\\\").replace("$", "\\$").replace("*", "\\*").replace("_", "\\_")


def is_gemini(entry):
    """Whether a model entry talks to Google's Gemini API (its free tier has its own privacy terms)."""
    return (entry or {}).get("preset") == "gemini" or "generativelanguage.googleapis.com" in str(cfg.base_url(entry or {}))


def gemini_note():
    return t("On the free tier of the Gemini API, Google may use what is sent to improve its products, and people "
             "may read it: avoid unpublished work there.")


def model_files(root):
    """The model files of ``models/`` (relative paths), sorted."""
    d = models_dir(root)
    return sorted(p.relative_to(root).as_posix() for p in d.glob("*.yaml")) if d.is_dir() else []


def sarah_name(path):
    """The SARAH name of a model (the folder of its results), or None."""
    try:
        from ..spec import load_model
        from ..sarah_gen_util import model_name
        return model_name(load_model(str(path)))
    except Exception:
        try:
            d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
            return str((d.get("sarah") or {}).get("model_name") or re.sub(r"\W", "", str(d.get("name", "")))) or None
        except Exception:
            return None


def results_of(root, model_file):
    """{"name", "folder", "summaries": [(label, path)], "plots": [path]} for a model file, newest first."""
    root = Path(root)
    name = sarah_name(root / model_file) if model_file else None
    folder = results_dir(root) / name if name else None
    out = {"name": name, "folder": folder, "summaries": [], "plots": []}
    if not folder or not folder.is_dir():
        return out
    by_time = lambda p: p.stat().st_mtime
    for f in sorted(folder.rglob("summary.json"), key=by_time, reverse=True)[:200]:
        out["summaries"].append((f.parent.relative_to(folder).as_posix(), f))
    out["plots"] = sorted((p for p in folder.rglob("*.png")), key=by_time, reverse=True)[:48]
    return out


def key_results(label, summary_file):
    """Markdown with the key numbers of a step's summary.json, each with the program that computed it (the same
    code-made summaries that the assistant reads); None if there is no such summary for that step."""
    from .summaries import summarize
    step = label.split("/")[0].split("_")[0]
    try:
        s = json.loads(Path(summary_file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    d = summarize(step, {"step": step, "summary": s})
    if not d:
        return None
    program = {"spheno": "SPheno", "micromegas": "micrOMEGAs"}.get(step, step)
    # the verdicts are written in English for the assistant; the panel shows them in the language of the interface
    blocks = [f"**{t(str(d.get('verdict', '')))}** · {t('computed by {0}', program)}"
              + (f" · {t('point')} `{d['point']}`" if d.get("point") else "")]
    labels = {"masses_GeV": t("Masses (GeV)"), "lfv": "LFV", "relic_density": t("Relic density"),
              "dark_matter": t("Dark matter"), "odd_masses_GeV": t("Masses of the odd states (GeV)"),
              "direct_detection_pb": t("Direct detection (pb)"), "mass_splittings": t("Imposed mass splittings"),
              "spheno_warnings": t("Warnings of SPheno"), "tail": t("Last lines of SPheno")}
    for key, label in labels.items():
        v = d.get(key)
        if v:
            blocks.append(f"*{label}*\n\n" + "\n".join("- " + _md_escape(str(x))
                                                       for x in (v if isinstance(v, list) else [v])))
    if d.get("note_lfv"):
        blocks.append("> " + _md_escape(t(d["note_lfv"])))
    return "\n\n".join(blocks)


def programs_status(root, deep=True):
    """Markdown with the status of the external programs (``hepmate doctor``); slow when deep (Mathematica)."""
    from ..doctor import collect
    from ..workspace import load_workspace
    try:
        ws = load_workspace(root)
    except Exception as e:
        return f"✗ {e}", 0, 0
    return programs_markdown(collect(ws, deep=deep))


def programs_markdown(res):
    """(Markdown, number ok, number of rows) of the results of ``doctor.collect``."""
    mark = {"ok": "✓", "missing": "✗", "unconfigured": "–", "warning": "⚠"}
    lines = []
    for r in res:
        extra = r.get("version") or r.get("detail") or ""
        lines.append(f"{mark.get(r['status'], '·')} {r['name']}" + (f" · {_md_escape(str(extra))}" if extra else ""))
    ok = sum(r["status"] == "ok" for r in res)
    return "\n\n".join(lines), ok, len(res)
