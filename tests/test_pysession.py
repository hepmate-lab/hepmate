"""Persistent Python process for flavio / smelli (py_server.py, PySession) and the --points commands,
with a fake engine module (no flavio or smelli needed)."""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from hepmate.steps import pysession as ps

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"

ENGINE = textwrap.dedent('''
    import os, time
    N = [0]
    def session_open(cfg):
        if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fail_open")):
            raise RuntimeError("no likelihood today")
        time.sleep(0.2)                                   # the expensive part
        return {"cfg": cfg, "pid": os.getpid()}
    def session_point(state, req):
        N[0] += 1
        if req.get("die"):
            os._exit(3)
        if req.get("bad"):
            raise ValueError("bad point")
        return {"x": 2 * req["a"], "pid": state["pid"], "n": N[0], "settings": state["cfg"].get("tag")}
''')


def _engine(tmp_path):
    d = tmp_path / "eng"
    d.mkdir(exist_ok=True)
    (d / "fakeeng.py").write_text(ENGINE, encoding="utf-8")
    return d


def _session(tmp_path, **kw):
    d = _engine(tmp_path)
    (tmp_path / "work").mkdir(exist_ok=True)
    return ps.PySession(sys.executable, "fakeeng", tmp_path / "work", tmp_path / "sd", path=d, heartbeat=0.05,
                        settings={"tag": "t1"}, **kw), d


def test_one_process_for_several_points(tmp_path):
    s, _ = _session(tmp_path)
    with s:
        assert s.init_seconds >= 0.2                       # start-up paid once
        pid = s.proc.pid
        a = s.evaluate({"a": 1})
        b = s.evaluate({"a": 2})
        assert (a["x"], b["x"]) == (2, 4) and a["pid"] == b["pid"] == pid        # the same process
        assert (a["n"], b["n"]) == (1, 2) and a["settings"] == "t1"
        assert b["seconds_total"] < 1.0 and b["process_points"] == 2 and a["memory_gb"] > 0
        m0 = (tmp_path / "sd" / "alive").stat().st_mtime
        import time
        time.sleep(0.3)
        assert (tmp_path / "sd" / "alive").stat().st_mtime > m0               # heartbeat
    assert s.proc is None and "HEPMATE_QUIT" in (tmp_path / "work" / "fakeeng_session.log").read_text(encoding="utf-8")


def test_a_bad_point_does_not_stop_the_session(tmp_path):
    s, _ = _session(tmp_path)
    with s:
        r = s.evaluate({"a": 1, "bad": True})
        assert "ValueError: bad point" in r["error"]
        assert s.evaluate({"a": 3})["x"] == 6 and s.starts == 1


def test_recycle_and_failures(tmp_path):
    s, d = _session(tmp_path, recycle_after=2)
    with s:
        pids = [s.evaluate({"a": k})["pid"] for k in range(5)]
        assert len(set(pids)) == 3 and s.starts == 3 and pids[0] == pids[1] and pids[2] == pids[3]
    s, d = _session(tmp_path)
    with s:
        with pytest.raises(ps.PySessionError) as e:
            s.evaluate({"a": 1, "die": True})                 # the process dies in the middle of a point
        assert e.value.log.endswith("fakeeng_session.log")
    (d / "fail_open").write_text("", encoding="utf-8")
    s, _ = _session(tmp_path)
    with pytest.raises(ps.PySessionError) as e:
        s.start()
    assert any("no likelihood today" in ln for ln in e.value.tail)


def test_server_quits_without_heartbeat(tmp_path):
    s, _ = _session(tmp_path, stale_after=0.4)
    s.heartbeat = 100.0                                       # hepmate "dies": nobody touches the file
    s.start()
    try:
        s.proc.wait(timeout=10)
    finally:
        s.close(kill=True)
    assert "HEPMATE_STALE" in (tmp_path / "work" / "fakeeng_session.log").read_text(encoding="utf-8")


FAKE_SMELLI = textwrap.dedent('''
    import json
    BASE = %r
    def session_open(cfg):
        return {"cfg": cfg, "n": 0}
    def session_point(state, req):
        state["n"] += 1
        out = json.loads(json.dumps(BASE))
        g = -1e6 * req["coefficients"]["cH[]"][0]
        out["delta_log_likelihood"]["global"] = g
        out["delta_chi2"]["global"] = -2 * g
        out["settings"] = {"include": state["cfg"].get("include"), "fix_ckm": state["cfg"].get("fix_ckm")}
        out["seconds"] = {"init": 0.0, "point": 0.01 * state["n"]}
        return out
''')
BASE = {"delta_log_likelihood": {"global": 0.0, "likelihood_lfv.yaml": -0.1},
        "delta_chi2": {"global": 0.0, "likelihood_lfv.yaml": 0.2}, "n_observables": {"likelihood_lfv.yaml": 44},
        "p_values": {}, "n_wcxf": 3, "warnings": [], "unmapped": [], "dropped": [],
        "observables": [{"observable": "BR(mu->egamma)", "theory": 1e-13, "experiment": 0.0, "pull exp.": 0.5,
                         "pull SM": 0.5}],
        "versions": {"smelli": "0", "flavio": "0", "wilson": "0"}}


def test_smelli_points_command(tmp_path):
    from hepmate.workspace import init_workspace
    from hepmate.spec import load_model
    from hepmate.sarah_gen import model_name
    for n in ("SARAH", "SPheno"):
        (tmp_path / "src" / n).mkdir(parents=True)
    ws = tmp_path / "ws"
    init_workspace(ws, tmp_path / "src" / "SARAH", tmp_path / "src" / "SPheno", "wolframscript", False)
    eng = tmp_path / "eng"
    eng.mkdir()
    (eng / "smelli_run.py").write_text(FAKE_SMELLI % (BASE,), encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(REPO), HEPMATE_PY_PATH=str(eng))
    run = lambda *a: subprocess.run([sys.executable, "-m", "hepmate", *a], cwd=ws, env=env,
                                    capture_output=True, text=True, encoding="utf-8")
    assert run("init", str(ws), "--flavio-python", sys.executable).returncode == 0
    name = model_name(load_model(SCOTO))
    r = run("smelli", str(SCOTO), "--points", "base,tev")
    assert r.returncode == 2 and "matchete --points" in r.stdout + r.stderr          # nothing computed yet
    for pn, c in (("base", 1e-9), ("tev", 4e-9)):
        d = ws / "results" / name / f"matchete_{pn}"
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps({"scale_GeV": 5000.0, "point_name": pn,
                                                    "coefficients": {"cH[]": [c, 0.0]}}), encoding="utf-8")
    r = run("smelli", str(SCOTO), "--points", "base,tev", "--include", "lfv", "--fix-ckm")
    assert r.returncode == 0, r.stdout + r.stderr
    res = ws / "results" / name
    gb = json.loads((res / "smelli_base" / "summary.json").read_text(encoding="utf-8"))
    gt = json.loads((res / "smelli_tev" / "summary.json").read_text(encoding="utf-8"))
    assert gb["delta_log_likelihood"]["global"] == pytest.approx(-1e-3)
    assert gt["delta_log_likelihood"]["global"] == pytest.approx(-4e-3)              # each point its own coefficients
    assert gt["settings"] == {"include": ["likelihood_lfv.yaml"], "fix_ckm": True}  # the settings reach the process
    assert gb["point_name"] == "base" and gt["point_name"] == "tev"
    assert gt["seconds"]["point"] > gb["seconds"]["point"]                           # the same GlobalLikelihood
    log = (res / "smelli_session" / "smelli_run_session.log").read_text(encoding="utf-8")
    assert log.count("HEPMATE_READY") == 1 and log.count("HEPMATE_QUIT") == 1
    assert "2 points in" in r.stdout or "2 puntos en" in r.stdout
    r = run("smelli", str(SCOTO), "--points", "nope")
    assert r.returncode == 2 and "nope" in r.stdout + r.stderr


def test_flavio_references_are_those_of_the_same_point(tmp_path):
    """--points: the SPheno / DsixTools columns of a point are the results of that point, not those of the EFT chain."""
    from hepmate.steps import flavio_step as fs

    class WS:
        def results(self, name, sub):
            return tmp_path / sub

    def spc(sub, value):
        d = tmp_path / sub
        d.mkdir(exist_ok=True)
        (d / "SPheno.spc.M").write_text(f"BLOCK FlavorKitLFV\n  701  {value}  # BR(mu->e gamma)\n", encoding="utf-8")

    spc("spheno", 2.2e-9)
    spc("spheno_matchete", 1.6e-13)
    (tmp_path / "dsixtools").mkdir()
    (tmp_path / "dsixtools" / "summary.json").write_text(json.dumps({"br_mu_e_gamma": 1.3e-13, "point_name": "tev"}), encoding="utf-8")
    ws = WS()
    old = fs.references(ws, "M")                                            # single run: the EFT chain
    assert old["values"]["SPheno"]["BR(mu->egamma)"] == 1.6e-13 and "DsixTools" in old["names"]
    b = fs.references(ws, "M", "base", "tev")
    assert b["values"]["SPheno"]["BR(mu->egamma)"] == 2.2e-9 and "DsixTools" not in b["names"]
    t = fs.references(ws, "M", "tev", "tev")                                # no spheno_tev: the EFT-chain run is it
    assert t["values"]["SPheno"]["BR(mu->egamma)"] == 1.6e-13 and "DsixTools" in t["names"]
    spc("spheno_tev", 1.7e-13)
    assert fs.references(ws, "M", "tev", "tev")["values"]["SPheno"]["BR(mu->egamma)"] == 1.7e-13
    assert fs.references(ws, "M", "other", "tev")["names"] == []            # nothing computed at that point
