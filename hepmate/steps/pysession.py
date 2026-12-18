"""A persistent Python process for flavio / smelli (see py_server.py): the expensive start-up (importing
flavio, building smelli's GlobalLikelihood) is paid once and every parameter point is one request.

The same life cycle as the Mathematica kernel of the Matchete step: the server is told to stop with a file,
killed if it does not obey, and quits by itself when hepmate stops touching its ``alive`` file."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from ..i18n import t as tr
from ..system import lower_priority

READY = "HEPMATE_READY"


class PySessionError(RuntimeError):
    """The process could not start or died; ``tail`` has the last lines of its output."""
    def __init__(self, msg, tail=None, log=None):
        super().__init__(msg)
        self.tail, self.log = tail or [], log


class PySession:
    def __init__(self, python, module, workdir, session_dir, settings=None, recycle_after=None,
                 start_timeout=None, heartbeat=5.0, stale_after=300, path=None, env=None, nice=None):
        self.python, self.module = python, module
        self.env, self.nice = dict(env or {}), nice      # extra environment variables; niceness (a worker of a parallel run)
        self.workdir, self.dir = Path(workdir), Path(session_dir)
        self.settings = dict(settings or {})
        self.recycle_after, self.start_timeout = recycle_after, start_timeout
        self.heartbeat, self.stale_after, self.path = heartbeat, stale_after, path
        self.proc = None
        self.n = 0              # points of the current process
        self.total = 0          # points of the session
        self.starts = 0
        self.init_seconds = None
        self.log = self.workdir / f"{module}_session.log"
        self._lines, self._ready, self._stop = [], None, None

    def start(self):
        for sub in ("req", "res"):
            shutil.rmtree(self.dir / sub, ignore_errors=True)
            (self.dir / sub).mkdir(parents=True, exist_ok=True)
        (self.dir / "quit").unlink(missing_ok=True)
        (self.dir / "alive").touch()
        cfg = {**self.settings, "module": self.module, "stale_after": self.stale_after}
        if self.path:
            cfg["path"] = str(self.path)
        (self.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        server = Path(__file__).with_name("py_server.py")
        self._lines, self._ready, self._stop = [], threading.Event(), threading.Event()
        t0 = time.monotonic()
        try:
            self.proc = subprocess.Popen([self.python, str(server), str(self.dir)], cwd=self.workdir,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                         env={**os.environ, **self.env} if self.env else None,
                                         **lower_priority(self.nice))
        except FileNotFoundError:
            raise RuntimeError(tr("'{0}' not found", self.python))
        self.starts += 1
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._beat = threading.Thread(target=self._heartbeat, daemon=True)
        self._beat.start()
        while not self._ready.is_set():
            if self.proc.poll() is not None:
                self._reader.join(5)
                raise PySessionError(tr("the Python process stopped before it was ready"), self._tail(), str(self.log))
            if self.start_timeout and time.monotonic() - t0 > self.start_timeout:
                self.close(kill=True)
                raise PySessionError(tr("the Python process was not ready after {0} s", self.start_timeout),
                                     self._tail(), str(self.log))
            self._ready.wait(0.05)
        self.init_seconds = round(time.monotonic() - t0, 1)
        self.n = 0
        return self

    def _read(self):
        with open(self.log, "a" if self.starts > 1 else "w", encoding="utf-8") as fh:
            for line in self.proc.stdout:
                fh.write(line)
                fh.flush()
                self._lines.append(line)
                if line.startswith(READY):
                    self._ready.set()

    def _heartbeat(self):
        while not self._stop.wait(self.heartbeat):
            try:
                (self.dir / "alive").touch()
            except OSError:
                pass

    def _tail(self, n=10):
        return [ln.strip() for ln in "".join(self._lines).splitlines() if ln.strip()][-n:]

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def evaluate(self, request, timeout=None):
        """Answer of the process (a dict) for one point; ``{"error": ...}`` in it if the point failed."""
        if self.proc is None:
            self.start()
        elif self.recycle_after and self.n >= self.recycle_after:
            self.close()
            self.start()
        self.total += 1
        self.n += 1
        rid = f"p{self.total:06d}"
        req = self.dir / "req" / f"{rid}.req"
        tmp = req.with_suffix(".tmp")
        tmp.write_text(json.dumps(request), encoding="utf-8")
        tmp.rename(req)
        res = self.dir / "res" / f"{rid}.res"
        t0 = time.monotonic()
        while not res.exists():
            if self.proc.poll() is not None:
                self._reader.join(5)
                raise PySessionError(tr("the Python process stopped while evaluating a point"), self._tail(),
                                     str(self.log))
            if timeout and time.monotonic() - t0 > timeout:
                self.close(kill=True)
                raise PySessionError(tr("the point took more than {0} s", timeout), self._tail(), str(self.log))
            time.sleep(0.02)
        out = json.loads(res.read_text(encoding="utf-8"))
        out.update({"seconds_total": round(time.monotonic() - t0, 2), "request": rid, "process_points": self.n,
                    "process_init_seconds": self.init_seconds})
        return out

    def close(self, kill=False):
        if self.proc is None:
            return
        if self._stop is not None:
            self._stop.set()
        if self.proc.poll() is None:
            if not kill:
                (self.dir / "quit").touch()
                try:
                    self.proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    pass
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        self._reader.join(5)
        self.proc = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close(kill=exc[0] is not None)
