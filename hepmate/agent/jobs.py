"""Background jobs: every command the assistant runs is a job, so a long one (SARAH, a scan) never blocks the chat.

A job is a subprocess in its own process group. Standard output goes to ``stdout.txt`` and standard error to
``stderr.txt`` in ``<work>/.hepmate-assistant/jobs/<id>/``; the last lines of standard error and every line with a
``⚠`` are also kept in memory for the progress shown to the user and to the model. Cancelling sends SIGINT first
(HEPmate keeps what it has evaluated, as with Ctrl-C), then SIGTERM, then SIGKILL.
"""
import collections
import itertools
import json
import os
import re
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import STATE_DIR

RUNNING, DONE, CANCELLED = "running", "finished", "cancelled"
_PROGRESS = re.compile(r"^\s*\[\s*(\d+)(?:/(\d+))?\]\s")       # the point lines of scan, fit and profile
_ids = itertools.count(1)


class Job:
    def __init__(self, jid, argv, cwd, folder, label, env):
        self.id, self.argv, self.cwd, self.folder, self.label = jid, list(argv), Path(cwd), Path(folder), label
        self.folder.mkdir(parents=True, exist_ok=True)
        self.start = time.time()
        self.end = None
        self.cancelled = False
        self.tail = collections.deque(maxlen=40)
        self.warnings = []
        self.progress = None            # {"i", "n", "t0", "i0", "t"}: see _progress
        self._out = open(self.folder / "stdout.txt", "wb")
        self._err = open(self.folder / "stderr.txt", "wb")
        (self.folder / "command.json").write_text(json.dumps({"argv": self.argv, "cwd": str(self.cwd),
                                                              "label": label, "start": self.start}, indent=1),
                                                  encoding="utf-8")
        env = dict(os.environ if env is None else env)
        env.setdefault("PYTHONIOENCODING", "utf-8")       # a Python job writes UTF-8, which is how it is read back
        self.proc = subprocess.Popen(self.argv, cwd=str(self.cwd), env=env, stdin=subprocess.DEVNULL,
                                     stdout=self._out, stderr=subprocess.PIPE, **_group_options())
        self._reader = threading.Thread(target=self._read_err, daemon=True)
        self._reader.start()

    def _read_err(self):
        buf = b""
        for chunk in iter(lambda: self.proc.stderr.read1(4096) if hasattr(self.proc.stderr, "read1")
                          else self.proc.stderr.read(4096), b""):
            self._err.write(chunk)
            self._err.flush()
            buf += chunk
            *lines, buf = buf.replace(b"\r", b"\n").split(b"\n")
            for raw in lines:
                self._line(raw)
        if buf:
            self._line(buf)
        self._err.close()

    def _line(self, raw):
        line = raw.decode("utf-8", errors="replace").rstrip()
        if not line.strip():
            return
        self.tail.append(line)
        if "⚠" in line and line not in self.warnings and len(self.warnings) < 50:
            self.warnings.append(line)
        m = _PROGRESS.match(line)
        if m:
            self._progress(int(m.group(1)), int(m.group(2)) if m.group(2) else None)

    def _progress(self, i, n):
        """A point line of a scan, fit or profile ("  [12/40] ok ..."): the progress of the job. A new total (the
        screening of the smelli sectors, then the scan itself) starts the rate again."""
        now = time.time()
        if self.progress is None or self.progress["n"] != n or i < self.progress["i"]:
            self.progress = {"i": i, "n": n, "t0": now, "i0": i - 1}
        else:
            self.progress.update(i=i)
        self.progress["t"] = now

    def progress_text(self, width=12):
        """'▰▰▰▱▱▱ 12/40 · ~3 min' (the time left, from the rate so far), or '12 points' without a total (a
        profile); '' without point lines."""
        p = self.progress
        if not p:
            return ""
        if not p["n"]:
            from ..i18n import t
            return t("{0} points", p["i"])
        frac = min(max(p["i"] / p["n"], 0.0), 1.0)
        full = int(round(frac * width))
        text = "▰" * full + "▱" * (width - full) + f" {p['i']}/{p['n']}"
        done, spent = p["i"] - p["i0"], p["t"] - p["t0"]
        if 0 < p["i"] < p["n"] and done >= 2 and spent >= 1:
            left = (p["n"] - p["i"]) * spent / done
            text += " · ~" + (f"{left / 60:.0f} min" if left >= 90 else f"{left:.0f} s")
        return text

    # ------------------------------------------------------------------ state
    @property
    def status(self):
        if self.proc.poll() is None:
            return RUNNING
        self._finish()
        return CANCELLED if self.cancelled else DONE

    def _finish(self):
        if self.end is None:
            self.end = time.time()
            self._reader.join(timeout=5)
            if not self._out.closed:
                self._out.close()
            meta = {"returncode": self.proc.returncode, "seconds": round(self.end - self.start, 1),
                    "cancelled": self.cancelled}
            (self.folder / "result.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    @property
    def returncode(self):
        return self.proc.poll()

    @property
    def seconds(self):
        return round((self.end or time.time()) - self.start, 1)

    def wait(self, timeout):
        try:
            self.proc.wait(timeout=max(float(timeout), 0))
        except subprocess.TimeoutExpired:
            return False
        self._finish()
        return True

    def stdout(self):
        self.wait(0)
        return (self.folder / "stdout.txt").read_text(encoding="utf-8", errors="replace")

    def cancel(self, grace=10):
        if self.proc.poll() is not None:
            return False
        self.cancelled = True
        if os.name == "nt":
            self._cancel_windows(grace)
        else:
            for sig, wait in ((signal.SIGINT, grace), (signal.SIGTERM, 5), (getattr(signal, "SIGKILL", signal.SIGTERM), 5)):
                try:
                    os.killpg(self.proc.pid, sig)
                except (ProcessLookupError, PermissionError, OSError):
                    break
                if self.wait(wait):
                    break
        self._finish()
        return True

    def _cancel_windows(self, grace):
        """Windows (written, not tried): Ctrl+Break to the job's process group when this process shares its
        console (HEPmate turns it into the same KeyboardInterrupt as Ctrl+C and keeps what it evaluated), then
        ``taskkill /T /F``, which also ends the programs the job started."""
        if _windows_console():
            try:
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
                if self.wait(grace):
                    return
            except (OSError, ValueError, AttributeError):
                pass
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        if not self.wait(5):
            self.proc.kill()
            self.wait(5)


def _windows_console():
    """True if this (Windows) process has a console window, i.e. it was not started with pythonw."""
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except (ImportError, AttributeError, OSError):
        return False


def _group_options():
    """Start each job in its own process group, so that it can be stopped with everything it started."""
    if os.name == "posix":
        return {"start_new_session": True}
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    if not _windows_console():                      # started from the menu (pythonw): no console windows
        flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return {"creationflags": flags}


class JobManager:
    def __init__(self, root, env=None):
        self.root = Path(root).resolve()
        self.env = env
        self.jobs = {}

    def start(self, argv, cwd=None, label=None):
        jid = f"{time.strftime('%Y%m%d-%H%M%S')}-{next(_ids)}"
        folder = self.root / STATE_DIR / "jobs" / jid
        job = Job(jid, argv, cwd or self.root, folder, label or " ".join(argv), self.env)
        self.jobs[jid] = job
        return job

    def get(self, jid):
        return self.jobs.get(str(jid))

    def running(self):
        return [j for j in self.jobs.values() if j.status == RUNNING]

    def cancel_all(self):
        for j in self.running():
            j.cancel(grace=5)


def note(manager, reported):
    """An automatic note for the model, sent with each message of the user: the jobs still running, and those that
    ended since the last note (``reported``: the ids already told as ended; updated). '' without jobs to tell. Without
    it, a model whose earlier turns were shortened did not know that a scan was running (9 Dec 2026)."""
    lines = []
    for j in list(manager.jobs.values()):
        st = j.status
        if st == RUNNING:
            prog = getattr(j, "progress", None)
            where = (f", point {prog['i']}" + (f" of {prog['n']}" if prog.get("n") else "")) if prog else ""
            lines.append(f"job {j.id} running for {int(j.seconds)} s{where}: {j.label}")
        elif j.id not in reported:
            reported.add(j.id)
            what = "cancelled" if st == CANCELLED else "ended"
            lines.append(f"job {j.id} {what} (return code {j.returncode}, {j.seconds:g} s): {j.label}")
    if not lines:
        return ""
    return ("[automatic note: background jobs; check them with job_status before answering about them] "
            + "; ".join(lines))
