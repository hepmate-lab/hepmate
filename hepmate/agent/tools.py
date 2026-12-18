"""The tools that the language model can call.

* ``hepmate``: any HEPmate command, run as ``python -m hepmate <command> ... --json --lang en`` in a subprocess
  inside the work folder (the same contract as for any other agent; see CLAUDE.md). Every run is a background job:
  the tool waits up to ``wait`` seconds and otherwise returns ``running`` with the progress.
* ``job_status``, ``job_cancel``, ``list_jobs``: the background jobs.
* ``command_help``, ``read_doc``, ``load_skill``: the documentation, the options of each command and the skills.
* ``list_files``, ``read_file``, ``write_file``, ``edit_file``, ``copy_file``: files, confined to the work folder by
  ``files.py``; ``copy_file`` also reads the example models of the repository, so that a copy never passes through
  the language model.
* ``run_command``: off by default; a few build tools (``make``, ``gfortran``, ``gdb``) after confirmation, when
  ``assistant: run_command: enabled: true`` is set in ``workspace.yaml``.

Rules enforced here, not in the prompt: ``--json`` and ``--lang`` are added by the tool; ``--workspace`` is
refused (the work folder is fixed); ``--force``, ``--restart``, options that point HEPmate to other programs or
folders, and ``clean``/``reset`` with ``--yes`` need the user's confirmation.
"""
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from .. import resources
from ..i18n import t
from .compact import compact, dumps
from .files import CONFIRM, FREE, MAX_WRITE_BYTES, AccessError, WorkFolder
from .jobs import RUNNING, JobManager
from .summaries import summarize

PACKAGE_PARENT = Path(__file__).resolve().parents[2]     # folder that contains the ``hepmate`` package
EXAMPLES = resources.path("examples")                    # example models (validated), readable by copy_file

COMMANDS = ("check", "doctor", "status", "all", "sarah", "spheno", "micromegas", "madgraph", "matchete", "dsixtools",
            "flavio", "smelli", "higgstools", "zprime", "sym2int", "compare", "potential", "rge", "scan", "fit",
            "profile", "plot", "cite", "calc", "selftest", "clean", "reset", "get")
CONFIRM_OPTIONS = {"--force": "overwrites a model folder (HEPmate makes a backup first)",
                   "--restart": "throws away the results of a previous run"}
EXTERNAL_OPTIONS = ("--sarah-dir", "--spheno-dir", "--micromegas-dir", "--madgraph-dir", "--matchete-dir",
                    "--dsixtools-dir", "--wolframscript", "--python", "--flavio-python", "--sarah-src",
                    "--spheno-src", "--micromegas-src", "--madgraph-src", "--matchete-src", "--dsixtools-src")
RUN_COMMAND_DEFAULT_ALLOW = ("make", "gfortran", "gdb")
# every first word that `python -m hepmate` treats as a subcommand (also those the assistant may not run)
SUBCOMMANDS = set(COMMANDS) - {"check"} | {"init", "chat", "ui", "eft", "dsix", "install", "update", "uninstall",
                                           "statusline", "migrate", "aptitude"}


def _say(text, *args):
    """(English text for the model, the same text in the language of the interface for the user)."""
    return text.format(*args), t(text, *args)


def _abbrev(given, option, minimum):
    """True if ``given`` is ``option`` or a prefix of it that argparse would accept (at least ``minimum`` chars)."""
    return len(given) >= minimum and option.startswith(given)


class ToolError(Exception):
    """A request the tool cannot run; the message goes back to the model."""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable

    def schema(self):
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


@dataclass
class Context:
    """What a tool may ask of the front end: a confirmation (a terminal prompt, a card in the interface).
    ``cancelled`` (a threading.Event, optional) is set when the user stops the assistant: waits end early and
    nothing more is confirmed."""
    confirm: Callable = lambda reason, details=None: False
    events: list = field(default_factory=list)
    cancelled: object = None

    def stopped(self):
        return self.cancelled is not None and self.cancelled.is_set()

    def ask(self, reason, details=None):
        return not self.stopped() and bool(self.confirm(reason, details))

    def wait(self, job, seconds):
        """Wait for a job up to ``seconds``, but return at once (False) if the user stops the assistant."""
        end = time.monotonic() + seconds
        while True:
            left = end - time.monotonic()
            if job.wait(min(max(left, 0), 0.25)):
                return True
            if left <= 0 or self.stopped():
                return False


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


def assistant_settings(root):
    """The ``assistant:`` block of workspace.yaml (empty dict if there is none)."""
    try:
        d = yaml.safe_load((Path(root) / "workspace.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    a = d.get("assistant") or {}
    return a if isinstance(a, dict) else {}


def subprocess_env(python_path=PACKAGE_PARENT):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(python_path)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["HEPMATE_LANG"] = "en"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("HEPBOX_LANG", None)
    return env


class Toolbox:
    def __init__(self, root, python=None, max_chars=8000, default_wait=60, settings=None):
        self.wf = WorkFolder(root)
        self.root = self.wf.root
        if (self.root / "workspace.yaml").is_file():          # work folders made before 8 Dec 2026 lack it
            from ..workspace import exchange_dir
            try:
                exchange_dir(self.root, create=True)
            except OSError:
                pass
        self.python = python or sys.executable
        self.max_chars = int(max_chars)
        self.default_wait = default_wait
        self.settings = assistant_settings(self.root) if settings is None else settings
        self.env = subprocess_env()
        self.jobs = JobManager(self.root, env=self.env)
        self.job_commands = {}                                  # job id -> HEPmate command, for the summaries
        self.tools = {t.name: t for t in self._build()}

    # ------------------------------------------------------------------ public
    def schemas(self):
        return [t.schema() for t in self.tools.values()]

    def call(self, name, args, ctx=None):
        """Run a tool; never raises: errors come back as ``{"error": ...}`` for the model."""
        ctx = ctx or Context()
        tool = self.tools.get(name)
        if tool is None:
            return {"error": f"unknown tool '{name}'. Available tools: {', '.join(self.tools)}"}
        if not isinstance(args, dict):
            return {"error": "the arguments must be a JSON object"}
        problem = _check_args(tool.parameters, args)
        if problem:
            return {"error": problem}
        try:
            res = tool.run(args, ctx)
        except (AccessError, ToolError) as e:
            return {"error": str(e)}
        except Exception as e:                                   # a bug of ours must not kill the chat
            return {"error": f"{type(e).__name__}: {e}"}
        return compact(res, self.max_chars)

    def close(self):
        self.jobs.cancel_all()

    # ------------------------------------------------------------------ hepmate
    def _hepmate_argv(self, command, args, ctx):
        if command not in COMMANDS:
            raise ToolError(f"unknown command '{command}'. Commands: {', '.join(COMMANDS)}")
        args = [str(a) for a in (args or [])]
        clean, notes, it = [], [], iter(args)
        for a in it:
            if "\x00" in a:
                raise ToolError("arguments must not contain NUL characters")
            name = a.split("=", 1)[0]
            if a == "--json":
                continue
            if _abbrev(name, "--lang", 4):                     # argparse accepts unique prefixes of options
                if "=" not in a:
                    next(it, None)
                continue
            if _abbrev(name, "--workspace", 3):
                if "=" not in a:
                    next(it, None)
                notes.append(f"--workspace ignored: the work folder is fixed ({self.root})")
                continue
            clean.append(a)
        positional = [a for a in clean if not a.startswith("-")]
        if command == "check" and positional and positional[0] in SUBCOMMANDS:
            raise ToolError(f"'{positional[0]}' is a command: call the tool with command='{positional[0]}'")
        if command == "get":
            return self._get_argv(clean, notes, ctx)
        reasons = []                     # (English, for the model; and in the language of the interface)
        opts = {a.split("=", 1)[0] for a in clean if a.startswith("--")}
        for o, why in CONFIRM_OPTIONS.items():
            if any(_abbrev(x, o, 4) for x in opts):
                reasons.append((f"{o}: {why}", f"{o}: {t(why)}"))
        for o in EXTERNAL_OPTIONS:
            if any(_abbrev(x, o, 4) for x in opts):
                why = "points HEPmate to a program or folder other than the copies in the work folder"
                reasons.append((f"{o}: {why}", f"{o}: {t(why)}"))
        outside = self._outside_paths(clean)
        if outside:
            reasons.append(_say("uses paths outside the work folder: {0}", ", ".join(outside)))
        if command in ("clean", "reset") and any(_abbrev(x, "--yes", 3) for x in opts):
            full = command == "reset" or any(_abbrev(x, "--full", 4) for x in opts)
            reasons.append(_say("'{0} --yes' deletes generated files, including scans, fits and profiles", command)
                           if full else _say("'{0} --yes' deletes generated files", command))
        if command == "sarah" and "calchep" in clean and self._no_dark_matter(positional):
            reasons.append(_say("the model has no dark-matter candidate: the CalcHEP files are only used by "
                                "micrOMEGAs, and MakeCHep[] can take long or not end"))
            if not any(_abbrev(x, "--yes", 3) for x in opts):
                clean.append("--yes")
        argv = [self.python, "-m", "hepmate"] + ([] if command == "check" else [command]) + clean + \
               ["--json", "--lang", "en"]
        label = "hepmate " + " ".join(([] if command == "check" else [command]) + clean)
        if reasons and not ctx.ask(t("Run `{0}`?", label), "\n".join(r[1] for r in reasons)):
            raise ToolError(f"the user did not confirm `{label}` ({'; '.join(r[0] for r in reasons)}). Do not "
                            "retry it unless the user asks.")
        return argv, label, notes

    def _get_argv(self, clean, notes, ctx):
        """``hepmate get`` (step D3): listing the versions needs no confirmation; a download needs a version chosen
        by the user and is always confirmed, with the plan written by the code (source, destination, size,
        licence, what else is needed)."""
        from .. import programs
        clean = [a for a in clean if not _abbrev(a.split("=", 1)[0], "--yes", 3)]
        opts = {a.split("=", 1)[0] for a in clean if a.startswith("--")}
        positional = [a for a in clean if not a.startswith("-")]
        if not positional:
            raise ToolError("give the program: get PROGRAM --list, then get PROGRAM --version V")
        try:
            key = programs.resolve_key(positional[0])
        except programs.GetError as e:
            raise ToolError(str(e))
        base = [self.python, "-m", "hepmate", "get"] + clean
        label = "hepmate get " + " ".join(clean)
        if any(_abbrev(o, "--list", 3) for o in opts) or key == "mathematica":
            return base + ["--json", "--lang", "en"], label, notes

        def value(option):
            for i, x in enumerate(clean):
                if x.split("=", 1)[0] == option or (len(x.split("=", 1)[0]) >= 5 and option.startswith(x.split("=", 1)[0])):
                    return x.split("=", 1)[1] if "=" in x else (clean[i + 1] if i + 1 < len(clean) else None)
            return None
        version, url = value("--version"), value("--url")
        if not version and not url:
            raise ToolError("first list the versions (get PROGRAM --list), show them to the user and ask which one "
                            "they want; then call get PROGRAM --version V")
        from ..workspace import load_workspace
        try:
            ws = load_workspace(self.root)
            p = programs.plan(key, version, url, None if "--no-add" in opts else ws)
        except programs.BrowserNeeded as e:
            raise ToolError(f"{e} Tell the user this, with the address of the page, and wait until they say the "
                            "archive is downloaded; then call get again with the same arguments (HEPmate finds it in "
                            "the Downloads folder). Do not look for the file yourself.")
        except programs.GetError as e:
            raise ToolError(str(e))
        if p.get("replaces") and "--force" not in opts:
            raise ToolError(f"{p['label']} is already set up in this work folder ({p['replaces']}); replacing it "
                            "needs --force (tell the user: the old copy is renamed, not deleted)")
        miss = programs.missing_required(p)
        if miss:
            cmd = programs.install_command(miss)
            raise ToolError(f"{p['label']} needs {', '.join(miss)}, which is not on this computer; the user must "
                            f"install it (HEPmate never runs as administrator)" + (f": {cmd}" if cmd else ""))
        if not ctx.ask(t("Download and add {0} {1}?", p["label"], p["version"]), programs.plan_text(p)):
            raise ToolError(f"the user did not confirm `{label}`. Do not retry it unless the user asks.")
        notes.append(f"plan confirmed by the user: {p['label']} {p['version']} from {p['url']} to {p['dest']}")
        return base + ["--yes", "--json", "--lang", "en"], label, notes

    def _no_dark_matter(self, positional):
        """True when the model file of the command has no dark-matter candidate (False if unsure)."""
        if not positional:
            return False
        try:
            from ..spec import load_model
            from ..analysis import dark_matter_candidates
            return dark_matter_candidates(load_model(str(self.wf.resolve(positional[0])))) == []
        except Exception:
            return False

    def _outside_paths(self, args):
        """Arguments that look like paths and resolve outside the work folder."""
        out = []
        for a in args:
            for tok in ([a.split("=", 1)[1]] if a.startswith("--") and "=" in a else [] if a.startswith("-") else [a]):
                if not tok or not (tok.startswith(("~", ".", "/")) or "/" in tok or os.sep in tok):
                    continue
                for part in tok.split(";")[:1]:                # FILE;label=... of --curve and --overlay
                    try:
                        self.wf.resolve(part)
                    except AccessError:
                        out.append(part)
        return out

    def _run_hepmate(self, a, ctx):
        argv, label, notes = self._hepmate_argv(a["command"], a.get("args"), ctx)
        job = self.jobs.start(argv, cwd=self.root, label=label)
        self.job_commands[job.id] = a["command"]
        res = self._job_result(job, a.get("wait", self.default_wait), ctx)
        if notes:
            res["notes"] = notes
        return res

    def _job_result(self, job, wait, ctx=None):
        wait = min(max(int(wait if wait is not None else self.default_wait), 0), 1800)
        finished = (ctx or Context()).wait(job, wait)
        base = {"job_id": job.id, "command": job.label, "seconds": job.seconds}
        if job.warnings:
            base["warnings"] = job.warnings[:30]
        if not finished:
            return {**base, "status": RUNNING, "progress": list(job.tail)[-8:],
                    "note": "still running in the background; tell the user, and call job_status later "
                            "(with wait, not in a tight loop)"}
        text = job.stdout()
        base.update(status=job.status, returncode=job.returncode,
                    full_output=self.wf.rel(job.folder / "stdout.txt"))
        parsed = None
        try:
            parsed = json.loads(text) if text.strip() else None
        except json.JSONDecodeError:
            parsed = None
        if job.returncode != 0 or parsed is None:
            base["stderr_tail"] = list(job.tail)[-25:]
        room = max(self.max_chars - len(dumps(base)) - 200, 1500)
        summary = summarize(self.job_commands.get(job.id), parsed) if parsed is not None else None
        if summary is not None:
            base["result"] = compact(summary, room)
        elif parsed is not None:
            base["result"] = compact(parsed, room)
        elif text.strip():
            base["stdout_tail"] = text[-room:]
        return base

    def _job_status(self, a, ctx):
        job = self.jobs.get(a["job_id"])
        if job is None:
            raise ToolError(f"no job '{a['job_id']}' in this session; jobs: {', '.join(self.jobs.jobs) or 'none'}")
        return self._job_result(job, a.get("wait", 0), ctx)

    def _job_cancel(self, a, ctx):
        job = self.jobs.get(a["job_id"])
        if job is None:
            raise ToolError(f"no job '{a['job_id']}' in this session")
        done = job.cancel()
        return {"job_id": job.id, "cancelled": done, "status": job.status, "returncode": job.returncode,
                "note": "" if done else "the job had already finished"}

    def _list_jobs(self, a, ctx):
        return {"jobs": [{"job_id": j.id, "command": j.label, "status": j.status, "seconds": j.seconds,
                          "returncode": j.returncode} for j in self.jobs.jobs.values()]}

    # ------------------------------------------------------------------ help, docs, skills
    def _command_help(self, a, ctx):
        cmd = a["command"]
        if cmd not in COMMANDS:
            raise ToolError(f"unknown command '{cmd}'. Commands: {', '.join(COMMANDS)}")
        argv = [self.python, "-m", "hepmate"] + ([] if cmd == "check" else [cmd]) + ["--help"]
        p = subprocess.run(argv, cwd=str(self.root), env={**self.env, "COLUMNS": "110"}, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        return {"command": cmd, "help": (p.stdout or p.stderr)[: self.max_chars - 300]}

    def _read_doc(self, a, ctx):
        docs = resources.path("docs")
        if not docs.is_dir():
            raise ToolError("the documentation folder is not available in this installation")
        pages = sorted(p for p in docs.rglob("*.md") if "manual" not in p.parts)
        page = (a.get("page") or "").strip().removesuffix(".md")
        if not page:
            return {"pages": [{"page": p.relative_to(docs).with_suffix("").as_posix(), "title": _title(p)}
                              for p in pages]}
        f = (docs / f"{page}.md").resolve()
        if docs.resolve() not in f.parents or not f.is_file():
            raise ToolError(f"no page '{page}'; call read_doc without a page for the list")
        text = f.read_text(encoding="utf-8")
        sec = (a.get("section") or "").strip().lower()
        if sec:
            parts = re.split(r"(?m)^(?=#{1,3} )", text)
            hits = [p for p in parts if p.splitlines() and sec in p.splitlines()[0].lower()]
            if not hits:
                heads = [p.splitlines()[0] for p in parts if p.startswith("#")]
                raise ToolError(f"no section matching '{sec}' in {page}; sections: {heads[:60]}")
            text = "\n".join(hits)
        limit = self.max_chars - 300
        out = {"page": page, "text": text[:limit]}
        if len(text) > limit:
            out["more"] = "page longer than shown: ask for a section"
        return out

    def _load_skill(self, a, ctx):
        skills = skill_index()
        name = (a.get("name") or "").strip()
        if name not in skills:
            return {"skills": {k: v["description"] for k, v in skills.items()},
                    **({"error": f"no skill '{name}'"} if name else {})}
        return {"skill": name, "text": skills[name]["path"].read_text(encoding="utf-8")}

    # ------------------------------------------------------------------ files
    def _list_files(self, a, ctx):
        return self.wf.list(a.get("path") or ".", a.get("pattern"))

    def _read_file(self, a, ctx):
        return self.wf.read(a["path"], a.get("offset", 0), a.get("limit", 400), max_chars=self.max_chars - 500)

    def _write_plan(self, plan, ctx, verb):
        question = {"Copy to": t("Copy to {0}?", plan["rel"]), "Write": t("Write {0}?", plan["rel"]),
                    "Edit": t("Edit {0}?", plan["rel"])}.get(verb, f"{verb} {plan['rel']}?")
        if plan["zone"] == CONFIRM and not ctx.ask(question, plan["diff"] or t("(no change)")):
            raise ToolError(f"the user did not confirm the change to {plan['rel']}")
        return self.wf.apply(plan)

    def _copy_file(self, a, ctx):
        src = self._copy_source(a["source"])
        with open(src, "rb") as fh:
            head = fh.read(8192)
        binary = b"\x00" in head or src.stat().st_size > MAX_WRITE_BYTES   # large text files are copied as bytes
        if not binary:
            try:
                raw = src.read_bytes()
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                binary = True
        if binary:                         # a figure, a data file or a large table: only into exchange/, never shown
            try:
                out = self.wf.copy_binary(src, a["destination"], bool(a.get("overwrite")))
            except AccessError as e:
                raise ToolError(f"{a['source']} is a binary file: {e}")
            out["copied_from"] = self.wf.rel(src) if _inside(src, self.root) else src.as_posix()
            return out
        plan = self.wf.plan_write(a["destination"], text)
        if plan["old"] is not None and plan["old"] != plan["new"] and not a.get("overwrite"):
            raise ToolError(f"{plan['rel']} exists and differs; choose another name, or overwrite=true (a backup "
                            "is kept)")
        out = self._write_plan(plan, ctx, "Copy to")
        out.pop("diff", None)                                   # the content is the source's: no need to show it
        out.update(copied_from=self.wf.rel(src) if _inside(src, self.root) else src.as_posix(),
                   lines=len(plan["new"].splitlines()))
        if plan["old"] is not None and plan["old"] != plan["new"]:
            out["note"] = "the previous file was replaced; its backup is in 'backup'"
        return out

    def _copy_source(self, source):
        """A file of the work folder, or an example model of the repository (read-only)."""
        p = Path(os.path.expanduser(str(source)))
        if p.is_absolute():
            r = p.resolve()
            if _inside(r, EXAMPLES.resolve()):
                if not r.is_file():
                    raise ToolError(f"{source} does not exist")
                return r
        r = self.wf.resolve(source)
        if not r.is_file():
            raise ToolError(f"{self.wf.rel(r)} does not exist")
        return r

    def _write_file(self, a, ctx):
        return self._write_plan(self.wf.plan_write(a["path"], a["content"]), ctx, "Write")

    def _edit_file(self, a, ctx):
        return self._write_plan(self.wf.plan_edit(a["path"], a["old_string"], a["new_string"],
                                                  bool(a.get("replace_all"))), ctx, "Edit")

    # ------------------------------------------------------------------ run_command
    def _run_command(self, a, ctx):
        rc = self.settings.get("run_command") or {}
        if not (isinstance(rc, dict) and rc.get("enabled")):
            raise ToolError("run_command is disabled; the user can enable it in workspace.yaml "
                            "(assistant: run_command: enabled: true)")
        allow = [str(x) for x in (rc.get("allow") or RUN_COMMAND_DEFAULT_ALLOW)]
        argv = [str(x) for x in a["argv"]]
        if not argv:
            raise ToolError("argv is empty")
        if argv[0] not in allow or "/" in argv[0] or "\\" in argv[0]:
            raise ToolError(f"'{argv[0]}' is not allowed; allowed programs: {', '.join(allow)} (by name, no path)")
        cwd = self.wf.resolve(a.get("cwd") or ".")
        if not cwd.is_dir():
            raise ToolError(f"{self.wf.rel(cwd)} is not a folder")
        line = " ".join(argv)
        if not ctx.ask(t("Run `{0}` in {1}?", line, self.wf.rel(cwd)), t("run_command: a program outside HEPmate")):
            raise ToolError(f"the user did not confirm `{line}`")
        job = self.jobs.start(argv, cwd=cwd, label=line)
        wait = min(max(int(a.get("wait", self.default_wait)), 0), 1800)
        if not ctx.wait(job, wait):
            return {"job_id": job.id, "command": line, "status": RUNNING, "progress": list(job.tail)[-8:]}
        out = job.stdout()
        return {"job_id": job.id, "command": line, "returncode": job.returncode, "seconds": job.seconds,
                "stdout_tail": out[-3000:], "stderr_tail": list(job.tail)[-25:],
                "full_output": self.wf.rel(job.folder / "stdout.txt")}

    # ------------------------------------------------------------------ registry
    def _build(self):
        s, i, b = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
        arr = {"type": "array", "items": {"type": "string"}}
        tools = [
            Tool("hepmate",
                 "Run a HEPmate command (the command line `python -m hepmate`); --json and --lang en are added for "
                 "you. `check` runs the consistency checks of a model (`hepmate MODEL.yaml`). `args` are the other "
                 "arguments, e.g. command='all', args=['models/scoto.yaml', '--only', 'sarah,spheno']. See "
                 "command_help for the options. The tool waits up to `wait` seconds (default "
                 f"{self.default_wait}); longer commands keep running in the background and return status "
                 "'running' with a job_id. Lines with ⚠ are in 'warnings': always report them.",
                 _obj({"command": {"type": "string", "enum": list(COMMANDS)}, "args": arr,
                       "wait": {**i, "description": "seconds to wait before returning (0-1800)"}}, ["command"]),
                 self._run_hepmate),
            Tool("job_status", "Status of a background job; with `wait` > 0 it waits up to that many seconds. "
                               "Returns the result when the job has finished.",
                 _obj({"job_id": s, "wait": i}, ["job_id"]), self._job_status),
            Tool("job_cancel", "Stop a background job (HEPmate keeps what it has already evaluated).",
                 _obj({"job_id": s}, ["job_id"]), self._job_cancel),
            Tool("list_jobs", "The jobs started in this session and their status.", _obj({}), self._list_jobs),
            Tool("command_help", "The options of a HEPmate command (its --help).",
                 _obj({"command": {"type": "string", "enum": list(COMMANDS)}}, ["command"]), self._command_help),
            Tool("read_doc", "Read a page of the HEPmate documentation (without `page`: the list of pages). "
                             "Use `section` to get only the sections whose heading contains that text.",
                 _obj({"page": s, "section": s}), self._read_doc),
            Tool("load_skill", "Load a skill (instructions for a kind of task) before doing that task; without "
                               "`name`: the list of skills.", _obj({"name": s}), self._load_skill),
            Tool("list_files", "List a folder of the work folder (paths relative to it). `pattern` is a glob "
                               "searched recursively, e.g. '*.yaml' or '**/summary.json'.",
                 _obj({"path": s, "pattern": s}), self._list_files),
            Tool("read_file", "Read a text file of the work folder, with line numbers (`offset` and `limit` in "
                              "lines). Results are in results/<Model>/<step>/summary.json.",
                 _obj({"path": s, "offset": i, "limit": i}, ["path"]), self._read_file),
            Tool("write_file", "Create or replace a text file. models/ (model files) and exchange/ (files for the "
                               "user: tables, CSV, notes) are free (a backup is kept and the diff returned); "
                               "tools/ and workspace.yaml need the user's confirmation; results/ and the rest are "
                               "read-only.",
                 _obj({"path": s, "content": s}, ["path", "content"]), self._write_file),
            Tool("edit_file", "Replace an exact piece of text in a file (unique unless replace_all). Same zones "
                              "as write_file.",
                 _obj({"path": s, "old_string": s, "new_string": s, "replace_all": b},
                      ["path", "old_string", "new_string"]), self._edit_file),
            Tool("copy_file", "Copy a file (e.g. an example model, or a model of models/) to a new file; the "
                              "copy is made by the code, byte for byte. Use it instead of reading and rewriting "
                              "a file, then change what is needed with edit_file. Same zones as write_file for "
                              "the destination; an existing different destination needs overwrite=true. Binary "
                              "files (a figure or a data file of results/) can be copied only into exchange/, "
                              "to hand them to the user.",
                 _obj({"source": s, "destination": s, "overwrite": b}, ["source", "destination"]),
                 self._copy_file),
        ]
        rc = self.settings.get("run_command") or {}
        if isinstance(rc, dict) and rc.get("enabled"):
            allow = ", ".join(str(x) for x in (rc.get("allow") or RUN_COMMAND_DEFAULT_ALLOW))
            tools.append(Tool("run_command", f"Run one of these programs inside the work folder, after the user "
                                             f"confirms: {allow}. No shell: argv is the list of arguments.",
                              _obj({"argv": arr, "cwd": s, "wait": i}, ["argv"]), self._run_command))
        return tools


# ------------------------------------------------------------------ helpers
def _inside(path, folder):
    try:
        Path(path).relative_to(folder)
        return True
    except ValueError:
        return False


def examples_location(root):
    """(path to show, model files) of the example models: relative to the work folder when inside it."""
    if not EXAMPLES.is_dir():
        return None, []
    ex = EXAMPLES.resolve()
    shown = ex.relative_to(Path(root).resolve()).as_posix() if _inside(ex, Path(root).resolve()) else ex.as_posix()
    return shown, sorted(p.name for p in ex.glob("*.yaml"))


def _title(p):
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            return line.lstrip("# ").strip()
    return p.stem


def skill_index():
    """{name: {"description", "path"}} of the skills (.claude/skills/ of the repository, or the packaged copy)."""
    out = {}
    base = resources.path("skills")
    for f in sorted(base.glob("*/SKILL.md")) if base.is_dir() else []:
        text = f.read_text(encoding="utf-8")
        desc = ""
        m = re.match(r"---\n(.*?)\n---", text, re.S)
        if m:
            try:
                desc = str((yaml.safe_load(m.group(1)) or {}).get("description") or "")
            except yaml.YAMLError:
                pass
        out[f.parent.name] = {"description": desc.strip(), "path": f}
    return out


_TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}


def _check_args(schema, args):
    props = schema.get("properties", {})
    for k in schema.get("required", []):
        if k not in args:
            return f"missing argument '{k}'"
    for k, v in args.items():
        if k not in props:
            return f"unknown argument '{k}'; arguments: {', '.join(props) or 'none'}"
        typ = props[k].get("type")
        if typ == "integer" and isinstance(v, str) and v.strip().lstrip("-").isdigit():
            args[k] = int(v)                                   # small models often quote numbers
            continue
        if typ == "integer" and isinstance(v, float) and v.is_integer():
            args[k] = int(v)
            continue
        if typ == "boolean" and isinstance(v, str) and v.lower() in ("true", "false"):
            args[k] = v.lower() == "true"
            continue
        if typ == "array" and isinstance(v, str):
            return f"argument '{k}' must be a list of strings, e.g. [\"a\", \"b\"]"
        pytype = _TYPES.get(typ)
        if pytype and (not isinstance(v, pytype) or (pytype is int and isinstance(v, bool))):
            return f"argument '{k}' must be of type {typ}"
        if typ == "array" and not all(isinstance(x, (str, int, float)) for x in v):
            return f"argument '{k}' must be a list of strings"
        if "enum" in props[k] and v not in props[k]["enum"]:
            return f"argument '{k}' must be one of: {', '.join(props[k]['enum'])}"
    return None
