"""Parallel evaluation of independent points of the chain (``--jobs N`` of ``hepmate scan``, ``fit`` and ``profile``).

The heavy work of a point is done by other processes (SPheno, the Mathematica kernel of Matchete, the smelli
process); the Python side only starts them and polls files. So a pool of threads is enough: ``PooledEvaluator``
keeps N workers, each a ``scan.Evaluator`` with its own ``eftchain.EFTChain`` (its own kernel and smelli process,
in ``<result>/eft/w<k>``) and its own work folder (``<result>/work/w<k>``), and gives every call the first free one.
It has the interface of ``scan.Evaluator`` (``evaluator(values, tag) -> (status, observables, info)``), so a scan,
a fit or a profile does not need to know that it is there; ``run_many`` is the loop that scans and profiles use
to keep N points in flight.

What is shared between the workers, and how it is kept safe:
  * SPheno: each worker runs it in its own folder (``<result>/work/w<k>/spheno``, ``Evaluator.spheno_cwd``; since
    25 Dec 2026 also a run without ``--jobs``, in ``<result>/work/spheno``), where
    SPheno leaves its log, ``Messages.out`` and the HiggsBounds-5 files, so the runs go at the same time (from
    10 Dec 2026; before, they ran one at a time in the SPheno folder, behind a lock). The binary is the same. With
    the environment variable ``HEPMATE_SPHENO_SHARED=1`` the old way is used.
  * micrOMEGAs: each worker has its own project (``<micrOMEGAs>/<Model>_w<k>``, set up and compiled once, then
    reused), so the processes that micrOMEGAs compiles while it runs are never written by two runs at once.
  * The Matchete pieces saved on disk (``matchete_session/``) are read by every kernel: the first worker (already
    started by the caller) computes and saves them, the others are started afterwards.
  * ``chain.sectors`` and ``chain.exclude_observables`` are set once, on the chain of the first worker (by the screening or
    by the caller); the others copy them at every call.
"""
import queue
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from .i18n import t as tr

DEFAULT_JOBS = 4
MAX_JOBS = 16
STAGGER = 2.0              # seconds between the starts of the kernels (an intermittent failure of a simultaneous start was seen)
START_RETRIES = 2          # more attempts to start a worker that failed
NICE = 5                   # workers of a parallel run are a little below the normal priority: the machine stays usable


def check_jobs(jobs, stages=()):
    """The number of workers asked for (an int >= 1); ValueError if it is not one."""
    try:
        n = int(jobs)
    except (TypeError, ValueError):
        raise ValueError(tr("--jobs must be a whole number of 1 or more, not '{0}'", jobs)) from None
    if n < 1 or n > MAX_JOBS:
        raise ValueError(tr("--jobs must be between 1 and {0}", MAX_JOBS))
    return n


def shared_spheno():
    """HEPMATE_SPHENO_SHARED=1: SPheno runs in its own folder, one run at a time (the way before 10 Dec 2026)."""
    import os
    return os.environ.get("HEPMATE_SPHENO_SHARED", "").strip() not in ("", "0")


def _own_folder(w):
    """The worker runs SPheno in its own folder (or behind the lock with HEPMATE_SPHENO_SHARED)."""
    if shared_spheno() or getattr(w, "workdir", None) is None:
        return
    w.spheno_lock = None
    w.spheno_cwd = w.workdir / "spheno"


def run_many(fn, items, jobs, on_result, stop=None):
    """Evaluate ``fn(arg)`` for the ``(key, arg)`` of ``items`` with up to ``jobs`` calls in flight, in threads.

    ``on_result(key, result)`` is called in the calling thread, in the order of completion (so the callback may
    write files and update counters without locks). ``items`` is read lazily, one at a time, as workers become
    free. ``stop()`` is asked before every new call: when it is true nothing more is started and the calls in
    flight are waited for. ``fn`` must not raise (a crash of one point is a result); an exception of ``on_result``
    stops the run (the calls in flight are not waited for) and is raised again.
    Returns ``None`` when every item was done, ``"stopped"`` or ``"interrupted"`` (KeyboardInterrupt)."""
    it = iter(items)
    ex = ThreadPoolExecutor(max_workers=max(1, int(jobs)))
    pending, reason, exhausted = {}, None, False
    try:
        while True:
            while not exhausted and reason is None and len(pending) < jobs:
                if stop is not None and stop():
                    reason = "stopped"
                    break
                try:
                    key, arg = next(it)
                except StopIteration:
                    exhausted = True
                    break
                pending[ex.submit(fn, arg)] = key
            if not pending:
                break
            done, _ = wait(list(pending), return_when=FIRST_COMPLETED)
            for f in done:
                on_result(pending.pop(f), f.result())
    except KeyboardInterrupt:
        ex.shutdown(wait=False, cancel_futures=True)
        return "interrupted"
    except BaseException:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    ex.shutdown(wait=True)
    return reason


class PooledEvaluator:
    """``scan.Evaluator`` interface over N workers (see the module doc). ``master`` is the evaluator of the first
    worker, with its chain started; ``add_workers`` starts the others."""

    def __init__(self, master):
        self.master = master
        self.workers = [master]
        self.jobs = 1
        self.spheno_lock = threading.Lock()
        master.spheno_lock = self.spheno_lock
        _own_folder(master)
        self._free = queue.Queue()
        self._free.put(master)
        self.failed_starts = []
        self.start_seconds = {}             # k -> seconds the start of worker k took

    # -- the interface of scan.Evaluator --------------------------------------------------------
    @property
    def chain(self):
        return self.master.chain

    @property
    def rules(self):
        return getattr(self.master, "rules", None)

    def model_values(self, values):
        return self.master.model_values(values)

    def check_eft_names(self, params):
        return self.master.check_eft_names(params)

    def __call__(self, values, tag="x", sectors=None):
        w = self._free.get()
        try:
            if w is not self.master and w.chain is not None and self.master.chain is not None:
                # sectors and excluded observables follow the first chain
                w.chain.sectors = self.master.chain.sectors
                w.chain.exclude_observables = self.master.chain.exclude_observables
            return w(values, tag, sectors=sectors)
        finally:
            self._free.put(w)

    def screen(self, *a, **k):
        from . import scan as sc
        return sc.Evaluator.screen(self, *a, **k)

    def full(self, *a, **k):
        from . import scan as sc
        return sc.Evaluator.full(self, *a, **k)

    def close(self, kill=False):
        for w in self.workers:
            w.close(kill=kill)

    # -- the workers -----------------------------------------------------------------------------
    def add_workers(self, jobs, make, log=None, stagger=STAGGER, retries=START_RETRIES, sleep=time.sleep):
        """Start up to ``jobs - 1`` more workers. ``make(k)`` -> a ``scan.Evaluator`` (k = 1, 2, ...) with its own chain,
        not started. The starts are ``stagger`` seconds apart and run at the same time; one that fails is tried
        again ``retries`` times, and if it still fails the run goes on with the workers that did start (reported
        in ``failed_starts`` and through ``log``). Returns the number of workers."""
        new, seconds = {}, {}
        lock = threading.Lock()

        def start(k):
            sleep(stagger * (k - 1))
            t0 = time.monotonic()
            w, err = None, None
            for attempt in range(retries + 1):
                w = None
                try:
                    w = make(k)
                    w.spheno_lock = self.spheno_lock
                    _own_folder(w)
                    if w.chain is not None:
                        w.chain.start(log=None)
                    break
                except Exception as e:                      # ChainError, or a kernel that did not start
                    err = e
                    if w is not None:
                        w.close(kill=True)
                    w = None
                    sleep(stagger)
            with lock:
                if w is not None:
                    new[k] = w
                    seconds[k] = time.monotonic() - t0
                else:
                    self.failed_starts.append((k, str(err)))

        threads = [threading.Thread(target=start, args=(k,), daemon=True) for k in range(1, int(jobs))]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        for k in sorted(new):
            self.workers.append(new[k])
            self._free.put(new[k])
        self.jobs = len(self.workers)
        self.start_seconds = {k: round(v, 1) for k, v in seconds.items()}
        if log:
            for k in sorted(seconds):
                log(tr("  Worker {0} ready in {1} s", k, round(seconds[k])))
            for k, err in sorted(self.failed_starts):
                log(tr("  ⚠ Worker {0} could not start ({1}): the run goes on with {2} workers", k, err.splitlines()[0] if err else "?", self.jobs))
            log(tr("  Parallel evaluation: {0} workers", self.jobs))
        return self.jobs


def make_workers(ev, jobs, outdir, log=None, **kw):
    """``ev`` (a ``scan.Evaluator``, with its chain started if it has one) and ``jobs - 1`` more workers started next
    to it: the pooled evaluator. Worker k works in ``outdir/work/w<k>`` and ``outdir/eft/w<k>``; without the EFT
    chain the workers start at once (nothing to stagger)."""
    from pathlib import Path
    outdir = Path(outdir)
    pool = PooledEvaluator(ev)

    def make(k):
        chain = ev.chain.clone(outdir / "eft" / f"w{k}") if ev.chain is not None else None
        return ev.clone(outdir / "work" / f"w{k}", chain, worker=k)
    if ev.chain is None:
        kw.setdefault("stagger", 0.0)
    pool.add_workers(jobs, make, log=log, **kw)
    return pool
