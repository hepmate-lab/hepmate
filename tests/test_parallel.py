"""Parallel evaluation (``--jobs``): the loop that keeps N points in flight, the pool of workers (fake SPheno, fake
Matchete kernel and fake smelli), scan and profile with several workers giving the same results as one."""
import json
import os
import stat
import threading
import time
from pathlib import Path

import pytest

from hepmate import eftchain as ec
from hepmate import load_model
from hepmate import parallel as par
from hepmate import scan as sc
from test_profile import BLOCKS, FakeKernel, FakeSmelli, fake_chain, ws, cli  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


# ------------------------------------------------------------------ run_many
def test_run_many_keeps_n_in_flight_and_calls_back_in_the_calling_thread():
    state = {"now": 0, "max": 0}
    lock = threading.Lock()
    main = threading.current_thread()
    got = []

    def fn(x):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.03)
        with lock:
            state["now"] -= 1
        return x * x

    def on_result(key, res):
        assert threading.current_thread() is main
        got.append((key, res))

    assert par.run_many(fn, [(i, i) for i in range(12)], 4, on_result) is None
    assert sorted(got) == [(i, i * i) for i in range(12)]
    assert 2 <= state["max"] <= 4


def test_run_many_stop_waits_for_the_calls_in_flight_and_starts_no_more():
    started, got = [], []

    def fn(x):
        started.append(x)
        time.sleep(0.05)
        return x

    t0 = time.monotonic()
    r = par.run_many(fn, [(i, i) for i in range(100)], 3, lambda k, v: got.append(k),
                     stop=lambda: time.monotonic() - t0 > 0.12)
    assert r == "stopped" and 3 <= len(got) < 100 and sorted(got) == sorted(started)    # everything started was collected


def test_run_many_reads_items_lazily_and_raises_what_the_callback_raises():
    seen = []

    def gen():
        for i in range(50):
            seen.append(i)
            yield i, i

    def boom(k, v):
        if k == 5:
            raise ValueError("no observable")
    with pytest.raises(ValueError, match="no observable"):
        par.run_many(lambda x: (time.sleep(0.01), x)[1], gen(), 2, boom)
    assert len(seen) < 50                                                   # it did not read everything first


def test_check_jobs():
    assert par.check_jobs(1) == 1 and par.check_jobs("4", ("spheno", "smelli")) == 4
    with pytest.raises(ValueError):
        par.check_jobs(0)
    with pytest.raises(ValueError):
        par.check_jobs(par.MAX_JOBS + 1)
    assert par.check_jobs(2, ("spheno", "micromegas")) == 2       # each worker has its own project (10 Dec 2026)


# ------------------------------------------------------------------ run_scan with several workers
def slow_eval(values, i):
    time.sleep(0.01)
    if i == 3:
        raise RuntimeError("boom")
    return "ok", {"y": values["a"] * 2}, {}


slow_eval.jobs = 4
PARAMS = [sc.Param("a", 0.0, 1.0, False)]
POINTS = [{"a": k / 20} for k in range(20)]


def test_run_scan_in_parallel_writes_every_row_once_and_a_crash_is_a_status(tmp_path):
    s = sc.run_scan(tmp_path / "s", {"label": "x"}, PARAMS, POINTS, slow_eval)
    rows = sc.read_rows(tmp_path / "s" / "points.jsonl")
    assert s["done"] == 20 and sorted(r["index"] for r in rows) == list(range(20)) and s["stopped"] is None
    by = {r["index"]: r for r in rows}
    assert by[3]["status"].startswith("error: RuntimeError") and by[7]["obs"]["y"] == pytest.approx(0.7)
    csv = (tmp_path / "s" / "points.csv").read_text(encoding="utf-8").splitlines()
    assert [ln.split(",")[0] for ln in csv[1:]] == [str(i) for i in range(20)]       # the table is in order of index


def test_run_scan_in_parallel_max_time_then_resume(tmp_path):
    ev = lambda v, i: (time.sleep(0.03), ("ok", {"y": v["a"]}, {}))[1]
    ev.jobs = 3
    s = sc.run_scan(tmp_path / "s", {"label": "x"}, PARAMS, POINTS, ev, max_time=0.1)
    assert s["stopped"] == "max_time" and 0 < s["done"] < 20
    s = sc.run_scan(tmp_path / "s", {"label": "x"}, PARAMS, POINTS, ev, resume=True)
    rows = sc.read_rows(tmp_path / "s" / "points.jsonl")
    assert s["done"] == 20 and s["stopped"] is None and sorted(r["index"] for r in rows) == list(range(20))   # none twice


def test_run_scan_parallel_equals_serial(tmp_path):
    f = lambda v, i: ("ok", {"y": v["a"] ** 2}, {})
    sc.run_scan(tmp_path / "a", {"label": "x"}, PARAMS, POINTS, f)
    f.jobs = 4
    sc.run_scan(tmp_path / "b", {"label": "x"}, PARAMS, POINTS, f)
    key = lambda r: (r["index"], r["params"], r["status"], r["obs"])
    assert sorted(map(key, sc.read_rows(tmp_path / "a" / "points.jsonl"))) == \
        sorted(map(key, sc.read_rows(tmp_path / "b" / "points.jsonl")))


# ------------------------------------------------------------------ the pool of workers
class FakeWorker:
    """What PooledEvaluator needs of a worker: a chain with start/close, close, and a call."""
    def __init__(self, k, fail_starts=0):
        self.k, self.fail_starts, self.starts, self.closed = k, fail_starts, 0, 0
        self.chain = self
        self.sectors = self.exclude_observables = None

    def start(self, log=None):
        self.starts += 1
        if self.starts <= self.fail_starts:
            raise ec.ChainError("kernel exit 255")

    def close(self, kill=False):
        self.closed += 1


def test_add_workers_retries_a_failed_start_and_goes_on_without_one_that_keeps_failing():
    master = FakeWorker(0)
    pool = par.PooledEvaluator(master)
    made = {}

    def make(k):
        first = k not in made                                                     # worker 2 fails once, 3 always
        made.setdefault(k, []).append(FakeWorker(k, fail_starts=1 if (k == 2 and first) or k == 3 else 0))
        return made[k][-1]
    msgs = []
    n = pool.add_workers(4, make, log=msgs.append, stagger=0.0, retries=2, sleep=lambda s: None)
    assert n == 3 and pool.jobs == 3 and [k for k, _ in pool.failed_starts] == [3]
    assert len(made[2]) == 2 and made[2][0].closed == 1                           # worker 2: killed and tried again
    assert len(made[3]) == 3 and all(w.closed for w in made[3])                   # worker 3: three tries, all closed
    assert any("kernel exit 255" in m and "3" in m for m in msgs) and len(msgs) == 4          # two ready lines, the failed worker, the count
    assert sorted(pool.start_seconds) == [1, 2] and all(v >= 0 for v in pool.start_seconds.values())
    pool.close()
    assert all(w.closed for w in pool.workers[1:])


def test_pooled_evaluator_gives_each_call_a_free_worker_and_copies_the_sectors():
    class W(FakeWorker):
        def __init__(self, k):
            super().__init__(k)
            self.calls, self.inside = 0, 0

        def __call__(self, values, tag="x", sectors=None):
            assert self.inside == 0                                               # never two calls at once in one worker
            self.inside += 1
            time.sleep(0.02)
            self.calls += 1
            self.inside -= 1
            return "ok", {"k": self.k, "sectors": self.chain.sectors, "excl": self.chain.exclude_observables}, {}
    master = W(0)
    pool = par.PooledEvaluator(master)
    pool.add_workers(3, W, stagger=0.0, sleep=lambda s: None)
    master.sectors, master.exclude_observables = ["lfv"], ["BR(mu->egamma)"]
    out = []
    par.run_many(lambda i: pool({"a": i}, i), [(i, i) for i in range(12)], pool.jobs, lambda k, r: out.append(r))
    assert len(out) == 12 and sum(w.calls for w in pool.workers) == 12 and sum(w.calls > 0 for w in pool.workers) >= 2
    assert all(o[1]["sectors"] == ["lfv"] and o[1]["excl"] == ["BR(mu->egamma)"] for o in out)


def test_eftchain_clone_keeps_the_settings_in_another_folder(tmp_path):
    model = load_model(str(SCOTO))
    ch = ec.EFTChain(model, None, tmp_path / "eft", min_mass=1500.0, fix_ckm=True, mass_tolerance=0.2, smelli_threads=1,
                     nice=5, memory_fraction=0.17, exclude_observables=["x"])
    c = ch.clone(tmp_path / "eft" / "w1")
    assert c.workdir == tmp_path / "eft" / "w1" and (c.min_mass, c.fix_ckm, c.mass_tolerance) == (1500.0, True, 0.2)
    assert (c.smelli_threads, c.nice, c.memory_fraction, c.exclude_observables) == (1, 5, 0.17, ["x"])
    assert c.mt_session is None and c.py_session is None                         # not started, no shared session
    assert ec.thread_env(1)["OMP_NUM_THREADS"] == "1" and ec.thread_env(None) == {}


# ------------------------------------------------------------------ SPheno in the folder of each worker
OVERLAP_BIN = """#!/bin/sh
# the SPheno of the work folder: a run that finds another one in progress records it
d=$(dirname "$0")/..
if mkdir "$d/running" 2>/dev/null; then sleep 0.05; rmdir "$d/running"; else echo overlap >> "$d/overlap.log"; sleep 0.05; fi
printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 5.0E+03 # etR\\n 1012 1.0E+03 # N_1\\n' > "$2"
printf 'Block FlavorKitLFV\\n 701 1.0E-13 # BR(mu->e gamma)\\n' >> "$2"
"""


@pytest.mark.posix_shell
@pytest.mark.parametrize("shared", [False, True])
def test_spheno_runs_in_the_folder_of_each_worker(ws, tmp_path, monkeypatch, shared):
    """Each worker runs SPheno in its own folder, at the same time as the others (10 Dec 2026); with
    HEPMATE_SPHENO_SHARED=1, in the SPheno folder one run at a time, as before."""
    if shared:
        monkeypatch.setenv("HEPMATE_SPHENO_SHARED", "1")
    else:
        monkeypatch.delenv("HEPMATE_SPHENO_SHARED", raising=False)
    (ws.spheno / "bin" / "SPhenoScotogenicHM").write_text(OVERLAP_BIN.replace(
        'd=$(dirname "$0")/..', 'd=$(dirname "$0")/..; [ -n "$SHARED_MARK" ] || d=$PWD'), encoding="utf-8")
    monkeypatch.setenv("SHARED_MARK", "1" if shared else "")
    model = load_model(str(SCOTO))
    ch = fake_chain(model, ws, tmp_path / "eft").start()
    ev = sc.Evaluator(str(SCOTO), model, ws, ("spheno", "smelli"), [], tmp_path / "w", point="tev", chain=ch)
    created = []

    def make(k):
        w = ev.clone(tmp_path / "work" / f"w{k}", ch.clone(tmp_path / "eft" / f"w{k}", matchete_session=FakeKernel(),
                                                           smelli_session=FakeSmelli()))
        created.append(w)
        return w
    pool = par.PooledEvaluator(ev)
    assert pool.add_workers(3, make, stagger=0.0, sleep=lambda s: None) == 3
    out = []
    par.run_many(lambda i: pool({"mu_eta2": 4e6, "M_N[1]": 1500.0 + i}, f"t{i}"), [(i, i) for i in range(12)], 3,
                 lambda k, r: out.append(r))
    assert [r[0] for r in out] == ["ok"] * 12
    if shared:
        assert not (ws.spheno / "overlap.log").exists()                           # never two SPheno at once
        logs = [tmp_path / "w" / "run_ScotogenicHM_scan.log"] + [tmp_path / "work" / f"w{k}" / "run_ScotogenicHM_scan.log"
                                                                   for k in (1, 2)]
    else:
        folders = [tmp_path / "w" / "spheno"] + [tmp_path / "work" / f"w{k}" / "spheno" for k in (1, 2)]
        assert not any((f / "overlap.log").exists() for f in folders)             # never two runs in one folder
        assert not (ws.spheno / "Messages.out").exists()
        logs = [f / "run_ScotogenicHM_scan.log" for f in folders]
    assert all(p.exists() for p in logs)                                         # the log of each worker is its own
    assert sum(len(w.chain.mt_session.calls) > 0 for w in [ev] + created) >= 2   # the work was shared
    pool.close()


# ------------------------------------------------------------------ the commands with --jobs
def key_rows(path):
    return sorted((r["index"], json.dumps(r["params"], sort_keys=True), r["status"], json.dumps(r["obs"], sort_keys=True))
                  for r in sc.read_rows(path))


def watch_chains(monkeypatch):
    """Record the chains that the command builds (the fixture of the CLI makes them with fake sessions)."""
    made, orig = [], ec.EFTChain

    def mk(*a, **k):
        c = orig(*a, **k)
        made.append(c)
        return c
    monkeypatch.setattr(ec, "EFTChain", mk)
    return made


@pytest.mark.posix_shell
def test_scan_with_jobs_gives_the_same_rows_and_uses_the_workers(cli, capsys, monkeypatch):
    hm, spec, res = cli
    made = watch_chains(monkeypatch)
    args = ["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--param", "M_N[1]=500:5000:log", "--point", "tev",
            "--points", "30", "--method", "lhs", "--stages", "spheno,smelli", "--json"]
    assert hm.main(args + ["--label", "serial"]) == 0
    s1 = json.loads(capsys.readouterr().out)
    n_serial = len(made)
    assert hm.main(args + ["--label", "par", "--jobs", "3"]) == 0
    cap = capsys.readouterr()
    s2 = json.loads(cap.out)
    assert s1["jobs"] == 1 and s2["jobs"] == 3 and s2["ok"] == s1["ok"] == 30 and "seconds_wall" in s2
    assert len(made) - n_serial == 3                                              # three chains, one per worker
    assert sorted(c.workdir.name for c in made[n_serial:]) == ["eft", "w1", "w2"]
    assert sum(len(c.mt_session.calls) > 0 for c in made[n_serial:]) >= 2
    a = key_rows(res / "scan" / "serial" / "points.jsonl")
    b = key_rows(res / "scan" / "par" / "points.jsonl")
    assert a == b                                                                 # the screening chose the same sectors too
    assert json.loads((res / "scan" / "par" / "scan.json").read_text(encoding="utf-8"))["smelli_sectors"] == ["lfv"]
    assert hm.main(args + ["--label", "par", "--jobs", "2", "--resume"]) == 0       # --jobs is not part of the configuration


@pytest.mark.posix_shell
def test_profile_with_jobs_gives_the_same_regions(cli, capsys, monkeypatch):
    hm, spec, res = cli
    args = ["profile", str(spec), "--point", "tev", "--grid", "5", "--adapt", "1", "--no-plot", "--json"]
    assert hm.main(args + ["--label", "serial"]) == 0
    a = json.loads(capsys.readouterr().out)
    assert hm.main(args + ["--label", "par", "--jobs", "3"]) == 0
    b = json.loads(capsys.readouterr().out)
    assert b["jobs"] == 3 and a["jobs"] == 1
    for k in ("nodes", "nodes_ok", "nodes_no_chi2", "nodes_refined", "nodes_inside", "evaluations", "reference_chi2", "warnings"):
        assert a[k] == b[k], k
    assert a["best"]["chi2"] == pytest.approx(b["best"]["chi2"])
    from hepmate import profile as pf
    _, na = pf.load_grid(res / "profile" / "serial")
    _, nb = pf.load_grid(res / "profile" / "par")
    assert sorted(na) == sorted(nb) and all(na[k]["chi2"] == nb[k]["chi2"] for k in na)
    idx = sorted(r["index"] for r in sc.read_rows(res / "profile" / "par" / "points.jsonl"))
    assert idx == list(range(len(idx)))                                           # every evaluation numbered once


@pytest.mark.posix_shell
def test_jobs_errors_and_notes(cli, capsys):
    hm, spec, res = cli
    assert hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--stages", "spheno,micromegas",
                    "--jobs", "2", "--label", "m"]) == 2                          # this work folder has no micrOMEGAs
    assert "micrOMEGAs" in capsys.readouterr().err
    assert hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--jobs", "0", "--label", "z"]) == 2
    capsys.readouterr()
    assert hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--points", "3", "--label", "n", "--jobs", "3",
                    "--json"]) == 0                                               # without the EFT chain too (10 Dec 2026)
    cap = capsys.readouterr()
    assert json.loads(cap.out)["jobs"] == 3


# ------------------------------------------------------------------ run_profile with several workers (toy model)
def _toy_jobs(jobs, delay=0.0, record=None):
    from test_profile import toy_eval

    def ev(values, tag="x"):
        if delay:
            time.sleep(delay)
        if record is not None:
            record.append(tag)
        return toy_eval(values, tag)
    ev.jobs = jobs
    return ev


def test_profile_with_free_parameter_in_parallel_recovers_the_exact_profile(tmp_path):
    """The closure test of the serial profile (chi2 at every node equal to the analytic profile), with 3 workers
    minimising over the free parameter in threads at the same time."""
    pytest.importorskip("scipy")
    from test_profile import PN, PX, PY, TRUTH, exact_profile, toy_like
    from hepmate import profile as pf
    tags = []
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 9, 9, [PN], toy_like(), _toy_jobs(3, 0.001, tags), evals_per_cell=40, adapt=0)
    assert r["nodes"] == 81 and r["best"]["chi2"] < 1e-3 and r["profiled"]
    for k, v in TRUTH.items():
        assert r["best"]["params"][k] == pytest.approx(v, abs=0.01)
    _, nodes = pf.load_grid(tmp_path / "p")
    assert max(abs(g["chi2"] - exact_profile(g["x"], g["y"])) for g in nodes.values()) < 0.05
    rows = sc.read_rows(tmp_path / "p" / "points.jsonl")
    assert [r_["index"] for r_ in rows] == list(range(len(rows))) and r["evaluations"] == len(rows)   # numbered without gaps
    assert len(set(tags)) == len(tags)                                                           # every call has its own tag


def test_profile_in_parallel_max_time_then_resume_does_each_node_once(tmp_path):
    from test_profile import PX, PY, toy_like
    from hepmate import profile as pf
    calls = []
    ev = _toy_jobs(3, 0.02, calls)
    first = pf.run_profile(tmp_path / "p", {"m": "t"}, PX, PY, 5, 5, [], toy_like(), ev, best_evals=0, adapt=0, max_time=0.1)
    assert first["stopped"] == "max_time" and 0 < first["nodes"] < 25 and "incomplete" in first["warnings"]
    done = pf.run_profile(tmp_path / "p", {"m": "t"}, PX, PY, 5, 5, [], toy_like(), ev, best_evals=0, adapt=0, resume=True)
    assert done["nodes"] == 25 and done["stopped"] is None
    assert len(calls) == 25                                                       # each node exactly once, none lost or repeated


# ------------------------------------------------------------------ run_fit with several workers (step 3b)
from hepmate import fit as ft  # noqa: E402

FPARAMS = [sc.Param("a", 0.0, 4.0, False), sc.Param("b", 1e-3, 1e1, True)]
FDATA = ft.parse_data([{"observable": "y", "value": 2.25, "sigma": 0.05}, {"observable": "z", "value": 0.3, "sigma": 0.1}])


def fit_eval(jobs, delay=0.0, record=None, crash_at=None):
    """A smooth two-parameter model; the time of every point is pseudo-random (from its values), so the order in
    which the points of a generation complete differs between runs with different numbers of workers."""
    state = {"now": 0, "max": 0}
    lock = threading.Lock()

    def ev(values, i):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        try:
            if delay:
                time.sleep(delay * (1 + (hash((round(values["a"], 9), round(values["b"], 9))) % 5)))
            if record is not None:
                record.append(i)
            if crash_at is not None and i == crash_at:
                raise RuntimeError("boom")
            if values["a"] < 0.2:
                return "no_spectrum", {}, {}
            return "ok", {"y": values["a"] ** 2, "z": values["b"] * values["a"]}, {}
        finally:
            with lock:
                state["now"] -= 1
    ev.jobs = jobs
    ev.state = state
    return ev


def history(folder):
    return [(r["index"], r["params"], r["status"], r["chi2"]) for r in sc.read_rows(folder / "history.jsonl")]


def test_fit_in_parallel_does_not_depend_on_the_number_of_workers(tmp_path):
    pytest.importorskip("scipy")
    e2, e4 = fit_eval(2, 0.001), fit_eval(4, 0.001)
    a = ft.run_fit(tmp_path / "a", {}, FPARAMS, FDATA, e2, "de", max_evals=150, seed=7)
    b = ft.run_fit(tmp_path / "b", {}, FPARAMS, FDATA, e4, "de", max_evals=150, seed=7)
    assert history(tmp_path / "a") == history(tmp_path / "b")                     # same rows, same order, same numbers
    assert a["best"]["params"] == b["best"]["params"] and a["evaluations"] == b["evaluations"] == 150
    assert a["jobs"] == 2 and b["jobs"] == 4 and a["updating"] == b["updating"] == "deferred"
    assert e4.state["max"] > 2 and e2.state["max"] <= 2                            # N points in flight, never more
    assert [r[0] for r in history(tmp_path / "b")] == list(range(150))
    cfg = json.loads((tmp_path / "b" / "fit.json").read_text(encoding="utf-8"))
    assert cfg["jobs"] == 4 and cfg["updating"] == "deferred"


def test_fit_in_parallel_finds_the_minimum(tmp_path):
    pytest.importorskip("scipy")
    r = ft.run_fit(tmp_path / "f", {}, FPARAMS, FDATA, fit_eval(3), "de", max_evals=400, seed=3)
    assert r["best"]["params"]["a"] == pytest.approx(1.5, abs=0.03)
    assert r["best"]["params"]["b"] == pytest.approx(0.2, abs=0.03) and r["best"]["chi2"] < 0.5   # z = 0.3 ± 0.1: b = 0.20 ± 0.07


def test_fit_with_one_worker_keeps_the_immediate_update(tmp_path):
    """--jobs 1 is the fit as it was before --jobs: the same history as an evaluator without the attribute."""
    pytest.importorskip("scipy")
    plain = lambda v, i: fit_eval(1)(v, i)
    a = ft.run_fit(tmp_path / "a", {}, FPARAMS, FDATA, plain, "de", max_evals=60, seed=7)
    b = ft.run_fit(tmp_path / "b", {}, FPARAMS, FDATA, fit_eval(1), "de", max_evals=60, seed=7)
    c = ft.run_fit(tmp_path / "c", {}, FPARAMS, FDATA, fit_eval(2), "de", max_evals=60, seed=7)
    assert history(tmp_path / "a") == history(tmp_path / "b") and a["updating"] == b["updating"] == "immediate"
    assert history(tmp_path / "c") != history(tmp_path / "a") and c["updating"] == "deferred"   # another path, also valid


def test_fit_in_parallel_stops_at_max_evals_inside_a_generation(tmp_path):
    pytest.importorskip("scipy")
    # 2 parameters, popsize 5 (37 // 8 = 4 -> 5): generations of 10, so 37 falls inside the fourth one
    r = ft.run_fit(tmp_path / "f", {}, FPARAMS, FDATA, fit_eval(4), "de", max_evals=37, seed=2)
    assert r["evaluations"] == 37 and r["stopped"] == "max_evals"
    assert [x[0] for x in history(tmp_path / "f")] == list(range(37))
    assert len((tmp_path / "f" / "history.csv").read_text(encoding="utf-8").splitlines()) == 38
    assert (tmp_path / "f" / "best.json").exists()


def test_fit_in_parallel_max_time_keeps_what_was_evaluated(tmp_path):
    pytest.importorskip("scipy")
    r = ft.run_fit(tmp_path / "f", {}, FPARAMS, FDATA, fit_eval(3, 0.01), "de", max_evals=300, seed=1, max_time=0.15)
    idx = [x[0] for x in history(tmp_path / "f")]
    assert r["stopped"] == "max_time" and 0 < r["evaluations"] < 300 and idx == list(range(len(idx)))
    assert r["best"] is not None


def test_fit_in_parallel_crash_is_a_status_and_ctrl_c_stops_cleanly(tmp_path):
    pytest.importorskip("scipy")
    r = ft.run_fit(tmp_path / "a", {}, FPARAMS, FDATA, fit_eval(3, crash_at=4), "de", max_evals=30, seed=1)
    rows = {x[0]: x for x in history(tmp_path / "a")}
    assert rows[4][2].startswith("error: RuntimeError") and r["evaluations"] == 30

    def ctrl_c(v, i):
        if i == 12:
            raise KeyboardInterrupt
        return fit_eval(1)(v, i)
    ctrl_c.jobs = 3
    r = ft.run_fit(tmp_path / "b", {}, FPARAMS, FDATA, ctrl_c, "de", max_evals=100, seed=1)
    assert r["stopped"] == "interrupted" and 10 <= r["evaluations"] < 20
    assert 12 not in {x[0] for x in history(tmp_path / "b")} and (tmp_path / "b" / "best.json").exists()


def test_fit_in_parallel_missing_observable_and_nelder_mead_is_serial(tmp_path):
    pytest.importorskip("scipy")
    with pytest.raises(ValueError, match="zz"):
        ft.run_fit(tmp_path / "a", {}, FPARAMS, ft.parse_data([{"observable": "zz", "value": 1, "sigma": 1}]),
                   fit_eval(3), "de", max_evals=30)
    ev = fit_eval(3, 0.001)
    r = ft.run_fit(tmp_path / "b", {}, FPARAMS, FDATA, ev, "nelder-mead", max_evals=40, x0={"a": 1.4, "b": 0.25})
    assert r["jobs"] == 1 and "updating" not in r and ev.state["max"] == 1


@pytest.mark.posix_shell
def test_fit_command_with_jobs(cli, capsys, monkeypatch):
    hm, spec, res = cli
    made = watch_chains(monkeypatch)
    args = ["fit", str(spec), "--param", "mu_eta2=1.2e6:2.5e7:log", "--param", "M_N[1]=1100:5000:log", "--point", "tev",
            "--max-evals", "30", "--seed", "4", "--json"]
    assert hm.main(args + ["--label", "j2", "--jobs", "2"]) == 0
    a = json.loads(capsys.readouterr().out)
    n2 = len(made)
    assert hm.main(args + ["--label", "j3", "--jobs", "3"]) == 0
    cap = capsys.readouterr()
    b = json.loads(cap.out)
    from hepmate.i18n import t
    note = t("  Differential evolution by generations (updating deferred): the same fit for a given seed with any number of workers above one, a different path from --jobs 1")
    assert a["jobs"] == 2 and b["jobs"] == 3 and "seconds_wall" in b and note.strip() in cap.err
    assert n2 == 2 and len(made) - n2 == 3                                          # one chain per worker
    assert history(res / "fit" / "j2") == history(res / "fit" / "j3")
    assert a["best"]["params"] == b["best"]["params"] and a["all_sectors"]["status"] == "ok"
    assert hm.main(args + ["--label", "nm", "--jobs", "3", "--method", "nelder-mead"]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out)["jobs"] == 1 and "--jobs" in cap.err
