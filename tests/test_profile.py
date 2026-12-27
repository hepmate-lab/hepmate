"""The EFT chain per point (with a fake Matchete kernel and a fake smelli), the screening of the smelli sectors,
hepmate profile with adaptive refinement, the plane plot, and the scan/fit/profile/plot commands end to end."""
import json
import math
import stat
from pathlib import Path

import numpy as np
import pytest

from hepmate import eftchain as ec
from hepmate import likelihood as lk
from hepmate import load_model
from hepmate import profile as pf
from hepmate import scan as sc
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


# ------------------------------------------------------------------ validity of the EFT
def test_new_states_and_validity(tmp_path):
    spc = tmp_path / "s.spc"
    spc.write_text("Block MASS\n 25 1.25E+02 # hh_1\n 6 1.7E+02 # Fu_3\n 1001 1.2E+03 # etR\n"
                   " 1012 -9.5E+02 # Chi_1\n 35 3.0E+03 # hh_2\n", encoding="utf-8")
    m = ec.new_state_masses(spc)
    assert m == {"etR": 1200.0, "Chi_1": 950.0, "hh_2": 3000.0}            # |mass|, SM states left out
    assert ec.validity(m) == (False, 950.0, "Chi_1")
    assert ec.validity(m, 900)[0] and ec.validity({}) == (True, math.inf, None)


def test_choose_sectors():
    rows = [{"eft_valid": 1.0, "dlogL:lfv": -3.0, "dlogL:ewpt": 0.002, "dlogL:fast:quarks": 0.0},
            {"eft_valid": 1.0, "dlogL:lfv": -0.1, "dlogL:ewpt": -0.02, "dlogL:fast:quarks": 0.004},
            {"eft_valid": 0.0, "dlogL:higgs": -50.0}]
    kept, worst = ec.choose_sectors(rows, 0.01)
    assert kept == ["ewpt", "lfv"] and worst["fast:quarks"] == 0.004 and "higgs" not in worst
    assert ec.choose_sectors([{"eft_valid": 1.0, "dlogL:a": 1e-4, "dlogL:b": -1e-3}], 0.01)[0] == ["b"]


# ------------------------------------------------------------------ fake Matchete and smelli
V = 246.22


class FakeKernel:
    """Matchete: C_ll3H... the toy only needs a dipole and the Weinberg coefficient, functions of the point."""
    def __init__(self):
        self.calls, self.started = [], 0

    def start(self):
        self.started += 1

    def close(self, kill=False):
        pass

    def evaluate(self, values, scale, timeout=None):
        self.calls.append((dict(values), scale))
        meta, mn = values["Meta"], values["MNh"][0]
        d = 1e-9 * (1000.0 / meta) ** 2 / (1 + (mn / meta) ** 2)          # GeV^-2
        w = -0.05e-9 / V ** 2 * 1000.0 / mn                                 # m_nu ~ 0.05 eV at 1 TeV
        vals = {("ceB", (1, 2)): complex(d), ("ceB", (2, 1)): complex(0.1 * d)}
        for i in range(3):
            vals[("cllHH", (i + 1, i + 1))] = complex(w * (i + 1) / 3)
        return {"finished": True, "values": vals, "seconds": 0.01, "log": "fake.log"}


SMELLI_OBS = {"likelihood_lfv.yaml": ["BR(mu->egamma)", "BR(mu->eee)"], "likelihood_ewpt.yaml": ["m_W"],
              "fast_likelihood_quarks.yaml": ["BR(Bs->mumu)"]}


class FakeSmelli:
    """smelli: Δ log L of lfv from a toy BR(mu->egamma) ∝ |C_eB|²; ewpt and quarks barely change."""
    def __init__(self):
        self.requests = []

    def start(self):
        pass

    def close(self, kill=False):
        pass

    def evaluate(self, req, timeout=None):
        self.requests.append(req)
        if req.get("op") == "observables":
            return {"observables": SMELLI_OBS}
        c = req["coefficients"]["ceB[1, 2]"][0]
        br = 6e-12 * (c / 1e-9) ** 2
        allsec = {"likelihood_lfv.yaml": -0.5 * (br / 4e-13) ** 2 * (0.5 if "BR(mu->egamma)" in req["exclude_observables"] else 1),
                  "likelihood_ewpt.yaml": -1e-4, "fast_likelihood_quarks.yaml": 0.0}
        dll = {k: v for k, v in allsec.items() if not req.get("sectors") or k in req["sectors"]}
        dll["global"] = sum(dll.values())
        return {"delta_log_likelihood": dll, "predictions": {"BR(mu->egamma)": br}, "seconds_total": 0.0,
                "versions": {"smelli": "fake"}}


class FakeFlavio:
    """flavio alone (the stage 'eft'): predictions from the same toy, no likelihood."""
    def __init__(self):
        self.requests = []

    def start(self):
        pass

    def close(self, kill=False):
        pass

    def evaluate(self, req, timeout=None):
        assert "op" not in req and "sectors" not in req          # never asked for smelli's sectors
        self.requests.append(req)
        if "wet" in req:                                         # the LEFT of DsixTools (FakeDsix)
            at = req["obs_scales"]["BR(mu->egamma)"]
            c = req["wet"][at]["egamma_12"][0]
        else:                                                    # runner wilson: the SMEFT coefficients
            c = req["coefficients"]["ceB[1, 2]"][0]
        return {"values": {o: 6e-12 * (c / 1e-9) ** 2 for o in req["observables"] if o == "BR(mu->egamma)"},
                "errors": {}, "versions": {"flavio": "fake"}}


class FakeDsix:
    """DsixTools, the runner of the stage 'eft': the LEFT dipole egamma_12 equal to C_eB[1,2] at every scale."""
    def __init__(self):
        self.calls, self.version = [], "fake"

    def start(self):
        return self

    def close(self, kill=False):
        pass

    def wet(self, coeffs, uv_scale, scales, no_sm=None):
        self.calls.append((uv_scale, sorted(scales)))
        self.no_sm = no_sm
        c = complex(*coeffs["ceB[1, 2]"])
        return {float(s): {"egamma_12": c} for s in scales}, {"below_precision": 0, "dsixtools_seconds": 0.0,
                                                               "dsixtools_version": "fake"}


REAL_CHAIN = ec.EFTChain


def fake_chain(model, ws, workdir, **kw):
    py = FakeSmelli() if kw.get("smelli", True) else FakeFlavio()
    if not kw.get("smelli", True) and kw.get("runner", "dsixtools") == "dsixtools":
        kw.setdefault("dsix_runner", FakeDsix())
    return REAL_CHAIN(model, ws, workdir, matchete_session=FakeKernel(), smelli_session=py, **kw)


@pytest.mark.posix_shell
def test_chain_marks_invalid_points_and_runs_matchete_and_smelli(tmp_path):
    from hepmate import params as pm
    model = load_model(str(SCOTO))
    ch = fake_chain(model, None, tmp_path / "eft").start()
    assert ch.all_sectors() == ["ewpt", "fast:quarks", "lfv"]
    assert ch.files(["lfv", "fast:quarks", "likelihood_ewpt.yaml"]) == ["likelihood_lfv.yaml", "fast_likelihood_quarks.yaml",
                                                                          "likelihood_ewpt.yaml"]
    with pytest.raises(ValueError):
        ch.files(["higgs"])
    vals = pm.read(model, point="tev")
    st, obs, _ = ch.evaluate(vals, {"etR": 900.0, "N_1": 1000.0})
    assert st == "ok" and obs == {"eft_valid": 0.0, "m_new_min": 900.0} and not ch.mt_session.calls
    st, obs, info = ch.evaluate(vals, {"etR": 5000.0, "N_1": 1000.0})
    assert st == "ok" and obs["eft_valid"] == 1.0 and obs["m_new_min"] == 1000.0
    assert obs["matching_scale"] == pytest.approx(1000.0)                  # lightest heavy mass of the point
    assert ch.mt_session.calls[0][1] == pytest.approx(1000.0)
    assert set(obs) >= {"dlogL:lfv", "dlogL:ewpt", "dlogL:fast:quarks", "dchi2_smelli", "flavio:BR(mu->egamma)",
                        "mnu_1", "mnu_3", "s2_12", "nu_ordering"}
    assert obs["dchi2_smelli"] == pytest.approx(-2 * (obs["dlogL:lfv"] + obs["dlogL:ewpt"]))
    ch.sectors = ["lfv"]
    ch.exclude_observables = ["BR(mu->egamma)"]
    st, obs2, _ = ch.evaluate(vals, {"etR": 5000.0, "N_1": 1000.0})
    req = ch.py_session.requests[-1]
    assert req["sectors"] == ["likelihood_lfv.yaml"] and req["exclude_observables"] == ["BR(mu->egamma)"]
    assert "dlogL:ewpt" not in obs2 and obs2["dchi2_smelli"] == pytest.approx(0.5 * -2 * obs["dlogL:lfv"])


# ------------------------------------------------------------------ a fake SPheno that reads the Lagrangian inputs
FAKE_BIN = """#!/bin/sh
export LC_ALL=C
e2=$(awk 'toupper($1)=="BLOCK"{b=toupper($2);next} b=="MINPAR"&&$1==6{print $2}' "$1")
n1=$(awk 'toupper($1)=="BLOCK"{b=toupper($2);next} b=="MNIN"&&$1==1&&$2==1{print $3}' "$1")
printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 %s # etR\\n 1012 %s # N_1\\n' "$(awk "BEGIN{print sqrt($e2)}")" "$n1" > "$2"
printf 'Block FlavorKitLFV\\n 701 %s # BR(mu->e gamma)\\n' "$(awk "BEGIN{print 1e-13*1e6/$e2}")" >> "$2"
"""
TEMPLATE = "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\nBlock SPhenoInput\n 50 1 # phases\n"


@pytest.fixture
def ws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_BIN, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")


X = sc.Param("mu_eta2", 4e5, 2.5e7, True)          # m_eta from 632 GeV to 5 TeV
Y = sc.Param("M_N[1]", 500.0, 5000.0, True)


@pytest.mark.posix_shell
def test_evaluator_with_the_smelli_stage_and_screening(ws, tmp_path):
    model = load_model(str(SCOTO))
    ch = fake_chain(model, ws, tmp_path / "eft").start()
    ev = sc.Evaluator(str(SCOTO), model, ws, ("spheno", "smelli"), [], tmp_path / "w", point="tev", chain=ch)
    with pytest.raises(ValueError):
        ev.check_eft_names([sc.Param("MINPAR.5", 1e-11, 1e-9, True)])        # the EFT chain needs Lagrangian names
    st, obs, info = ev({"mu_eta2": 4e6, "M_N[1]": 1500.0}, 0)
    assert st == "ok" and obs["m(etR)"] == pytest.approx(2000.0) and obs["eft_valid"] == 1.0
    assert ch.mt_session.calls[-1][0]["MNh"][0] == pytest.approx(1500.0)     # the scanned value reaches Matchete
    assert ch.mt_session.calls[-1][0]["Meta"] == pytest.approx(2000.0)
    st, obs, _ = ev({"mu_eta2": 4e5, "M_N[1]": 1500.0}, 1)
    assert st == "ok" and obs["eft_valid"] == 0.0 and "dchi2_smelli" not in obs
    scr = ev.screen([X, Y], 6, seed=3, threshold=0.01)
    assert scr["kept"] == ["lfv"] and scr["valid"] > 0 and ch.sectors == ["lfv"]
    assert scr["max_abs_dlogL"]["ewpt"] == pytest.approx(1e-4) and len(scr["rows"]) == 6
    st, obs, _ = ev.full({"mu_eta2": 4e6, "M_N[1]": 1500.0})
    assert "dlogL:ewpt" in obs and "dlogL:fast:quarks" in obs
    st, obs, _ = ev({"mu_eta2": 4e6, "M_N[1]": 1500.0}, 2)
    assert "dlogL:ewpt" not in obs
    noparams = load_model(str(ROOT / "tests" / "data" / "scotogenic_slha.yaml"))
    with pytest.raises(ValueError):
        sc.Evaluator(str(SCOTO), noparams, ws, ("spheno", "smelli"), [], tmp_path / "w2", chain=ch)


# ------------------------------------------------------------------ profile: a linear toy model
TRUTH = {"MINPAR.1": 1.2, "MINPAR.2": 0.6, "MINPAR.3": 0.3}
COEF = {"a": (1.0, 0.5, 1.0), "b": (1.0, -1.0, 2.0), "c": (0.0, 1.0, 1.0)}
SIG = {"a": 0.05, "b": 0.08, "c": 0.06}


def toy(v):
    x, y, n = v["MINPAR.1"], v["MINPAR.2"], v.get("MINPAR.3", TRUTH["MINPAR.3"])
    return {k: cx * x + cy * y + cn * n for k, (cx, cy, cn) in COEF.items()}


def toy_eval(values, tag="x"):
    return "ok", toy(values), {}


def toy_like():
    t = toy(TRUTH)
    return lk.Likelihood(lk.parse_data([{"observable": k, "value": t[k], "sigma": SIG[k]} for k in COEF]), mode="user")


def exact_profile(x, y):
    """chi2 minimized over the nuisance parameter n, in closed form (the model is linear in n)."""
    t = toy(TRUTH)
    r = {k: (cx * x + cy * y - t[k]) / SIG[k] for k, (cx, cy, _) in COEF.items()}
    g = {k: COEF[k][2] / SIG[k] for k in COEF}
    n = -sum(r[k] * g[k] for k in COEF) / sum(g[k] ** 2 for k in COEF)
    n = min(1.0, max(0.0, n))                          # the box of the nuisance parameter (chi2 is quadratic in n)
    return sum((r[k] + g[k] * n) ** 2 for k in COEF)


PX, PY, PN = sc.Param("MINPAR.1", 0.8, 1.6), sc.Param("MINPAR.2", 0.2, 1.0), sc.Param("MINPAR.3", 0.0, 1.0)


def test_parse_grid_and_straddles():
    assert pf.parse_grid("15") == (15, 15) and pf.parse_grid("20x12") == (20, 12) and pf.parse_grid(7) == (7, 7)
    for bad in ("1", "a", "3x4x5", "0x4"):
        with pytest.raises(ValueError):
            pf.parse_grid(bad)
    assert pf.straddles([1.0, 3.0, 1.5, 1.2], [2.30]) and not pf.straddles([1.0, 2.0, 1.5, 1.2], [2.30])
    assert pf.straddles([1.0, None, 1.5, 1.2], [2.30]) and not pf.straddles([None] * 4, [2.30])
    assert pf.reference([3.0, 5.0, None], lk.Likelihood([], mode="smelli")) == 0.0     # the SM is better
    assert pf.reference([-3.0, 5.0], lk.Likelihood([], mode="smelli")) == -3.0
    assert pf.reference([3.0, 5.0], toy_like()) == 3.0


def test_plane_with_fixed_parameters_and_refinement(tmp_path):
    r0 = pf.run_profile(tmp_path / "a", {}, PX, PY, 9, 9, [], toy_like(), toy_eval, adapt=0, best_evals=0)
    assert r0["evaluations"] == 81 and r0["nodes"] == 81 and not r0["profiled"]
    assert r0["best"]["params"] == {"MINPAR.1": pytest.approx(1.2), "MINPAR.2": pytest.approx(0.6)}
    assert r0["best"]["chi2"] == pytest.approx(0.0, abs=1e-12) and r0["reference"] == "best"
    r2 = pf.run_profile(tmp_path / "b", {}, PX, PY, 9, 9, [], toy_like(), toy_eval, adapt=2, best_evals=0)
    assert r2["nodes_refined"] > 0 and r2["nodes"] == 81 + r2["nodes_refined"]
    cfg, nodes = pf.load_grid(tmp_path / "b")
    # the refined nodes gather along the contours (Δχ² up to 11.83), not in the excluded bulk of the plane
    near = lambda gs: sum(1 for g in gs if g["chi2"] < 30) / len(gs)
    refined = [g for g in nodes.values() if g["level"] > 0]
    assert near(refined) >= 0.85 > 0.3 > near([g for g in nodes.values() if g["level"] == 0])
    assert r2["nodes_refined"] <= 81                                       # default budget: as many as the grid
    r3 = pf.run_profile(tmp_path / "c", {}, PX, PY, 9, 9, [], toy_like(), toy_eval, adapt=2, best_evals=0, max_refined=20)
    assert 15 <= r3["nodes_refined"] <= 20
    assert len(refined) < 0.6 * 81 * 15                                  # far fewer than a uniformly finer grid
    pts = pf.points(cfg, nodes)
    assert len(pts["x"]) == r2["nodes"] and max(pts["u"]) == 1.0 and len(pts["raw"]) == 3
    lines = (tmp_path / "b" / "grid.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("kx,ky,MINPAR.1,MINPAR.2,status,chi2,evals,level,a,b,c") and len(lines) == r2["nodes"] + 1


def test_refinement_improves_the_area_of_the_regions(tmp_path):
    """Fraction of the plane inside 1 sigma (2 dof), from a coarse grid without and with refinement, against the
    exact one (the other parameter fixed at its true value)."""
    pytest.importorskip("matplotlib")
    import matplotlib.tri as mtri
    g = np.linspace(0, 1, 400)
    U, Vv = np.meshgrid(g, g)
    t = toy(TRUTH)
    exact_chi2 = sum(((cx * PX.value(U) + cy * PY.value(Vv) + cn * 0.3 - t[k]) / SIG[k]) ** 2
                     for k, (cx, cy, cn) in COEF.items())
    exact = float(np.mean(exact_chi2 < 2.30))

    def area(folder, ref):
        cfg, nodes = pf.load_grid(folder)
        p = pf.points(cfg, nodes)
        f = mtri.LinearTriInterpolator(mtri.Triangulation(p["u"], p["v"]), np.array(p["chi2"]) - ref)
        return float(np.mean(f(U, Vv) < 2.30))
    errors = []
    for adapt in (0, 3):
        r = pf.run_profile(tmp_path / f"c{adapt}", {}, PX, PY, 6, 6, [], toy_like(), toy_eval, adapt=adapt, best_evals=30,
                           max_refined=10000)
        assert r["reference_chi2"] < 0.01                     # the best fit was found between the nodes
        errors.append(abs(area(tmp_path / f"c{adapt}", r["reference_chi2"]) - exact))
    assert exact > 0.02 and errors[1] < errors[0] and errors[1] < 0.1 * exact


def test_closure_the_profile_recovers_the_input_point_and_the_exact_region(tmp_path):
    """Pseudo-data at a known point: best fit there, and chi2 at every node equal to the analytic profile."""
    pytest.importorskip("scipy")
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 15, 15, [PN], toy_like(), toy_eval, evals_per_cell=60, adapt=0)
    b = r["best"]
    assert b["chi2"] < 1e-3 and r["profiled"]
    for k, v in TRUTH.items():
        assert b["params"][k] == pytest.approx(v, abs=0.01)
    cfg, nodes = pf.load_grid(tmp_path / "p")
    worst = max(abs(g["chi2"] - exact_profile(g["x"], g["y"])) for g in nodes.values())
    assert worst < 0.05
    exact_inside = sum(1 for g in nodes.values() if exact_profile(g["x"], g["y"]) <= 2.30)
    assert abs(r["nodes_inside"]["1σ"] - exact_inside) <= 1 and r["nodes_inside"]["1σ"] < r["nodes_inside"]["2σ"]
    saved = json.loads((tmp_path / "p" / "best.json").read_text(encoding="utf-8"))
    assert saved["best"]["chi2"] == b["chi2"] and list(saved["levels"]) == ["1σ", "2σ", "3σ"]


def test_resume_max_time_and_no_overwrite(tmp_path):
    clock = iter(range(0, 100000, 10))
    calls = []

    def ev(v, tag="x"):
        calls.append(tag)
        return toy_eval(v)
    first = pf.run_profile(tmp_path / "p", {"model": "toy"}, PX, PY, 4, 4, [], toy_like(), ev, best_evals=0, adapt=0,
                           max_time=45, now=lambda: next(clock))
    assert first["stopped"] == "max_time" and 0 < first["nodes"] < 16 and "incomplete" in first["warnings"]
    with pytest.raises(FileExistsError):
        pf.run_profile(tmp_path / "p", {"model": "toy"}, PX, PY, 4, 4, [], toy_like(), ev, best_evals=0, adapt=0)
    with pytest.raises(pf.OtherConfiguration):
        pf.run_profile(tmp_path / "p", {"model": "toy"}, PX, PY, 5, 4, [], toy_like(), ev, best_evals=0, adapt=0, resume=True)
    done = pf.run_profile(tmp_path / "p", {"model": "toy"}, PX, PY, 4, 4, [], toy_like(), ev, best_evals=0, adapt=0, resume=True)
    assert done["nodes"] == 16 and done["stopped"] is None and len(calls) == 16      # each node exactly once


def test_nodes_without_chi2_failures_and_warnings(tmp_path):
    """A smelli likelihood: the corner x < 1.0 has no valid EFT; the model is never better than the SM."""
    def ev(v, tag="x"):
        x, y = v["MINPAR.1"], v["MINPAR.2"]
        if y > 0.95:
            return "spheno_failed", {}, {}
        if x < 1.0:
            return "ok", {"eft_valid": 0.0}, {}
        return "ok", {"eft_valid": 1.0, "dchi2_smelli": 1.0 + 40 * (1.6 - x) ** 2 + 30 * (y - 0.2) ** 2}, {}
    like = lk.Likelihood([], mode="smelli")
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 9, 9, [], like, ev, adapt=1, best_evals=0)
    assert r["nodes_no_chi2"] > 0 and r["nodes_failed"] > 0 and r["reference_chi2"] == 0.0 and r["reference"] == "sm"
    assert {"eft_not_valid_in_part_of_the_plane", "failed_nodes", "allowed_region_only"} <= set(r["warnings"])
    cfg, nodes = pf.load_grid(tmp_path / "p")
    assert any(g["level"] == 1 and g["status"] == "ok" for g in nodes.values())    # the border of validity is refined
    none = pf.run_profile(tmp_path / "n", {}, PX, PY, 2, 2, [], like, lambda v, tag="x": ("ok", {"eft_valid": 0.0}, {}),
                          adapt=0, best_evals=0)
    assert none["best"] is None and none["warnings"] == ["no_node_with_chi2", "eft_not_valid"]
    with pytest.raises(ValueError, match="observable"):
        pf.run_profile(tmp_path / "m", {}, PX, PY, 2, 2, [], lk.Likelihood(lk.parse_data([{"observable": "zz", "value": 1, "sigma": 1}]), mode="user"),
                       toy_eval, adapt=0)
    with pytest.raises(ValueError):
        pf.run_profile(tmp_path / "d", {}, PX, PX, 2, 2, [], toy_like(), toy_eval)


def test_binned_points_from_a_table():
    rows = [{"status": "ok", "MINPAR.1": 0.8 + 0.8 * i / 29, "MINPAR.2": 0.2 + 0.8 * j / 29,
             **toy({"MINPAR.1": 0.8 + 0.8 * i / 29, "MINPAR.2": 0.2 + 0.8 * j / 29})} for i in range(30) for j in range(30)]
    g = pf.binned(rows, toy_like(), "MINPAR.1", "MINPAR.2", bins=10)
    assert g["filled_bins"] == 100 and g["best"]["chi2"] < 0.5
    assert g["best"]["x"] == pytest.approx(1.2, abs=0.03) and g["best"]["y"] == pytest.approx(0.6, abs=0.03)
    with pytest.raises(ValueError):
        pf.binned([], toy_like(), "MINPAR.1", "MINPAR.2")


def test_plane_plot_png_and_pdf(tmp_path):
    pytest.importorskip("matplotlib")
    from hepmate import plot as pl
    t = toy(TRUTH)
    like = toy_like()
    like.data += lk.parse_data([{"observable": "a", "upper": t["a"] + 0.3, "cl": 0.9},
                                {"observable": "b", "lower": -50.0, "log": False}])
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 9, 9, [], like, toy_eval, best_evals=0, adapt=1)
    cfg, nodes = pf.load_grid(tmp_path / "p")
    pts = pf.points(cfg, nodes)
    pts["eft_valid"] = [0.0 if x < 0.95 else 1.0 for x in pts["x"]]
    out, drawn = pl.make_plane_plot(pts, tmp_path / "plots" / "plane.png", like.data, best=(1.2, 0.6, 0.0),
                                    chi2_ref=r["reference_chi2"], labels={"MINPAR.1": r"M_N\ [\mathrm{GeV}]"},
                                    title="toy", show_nodes=True, min_mass=1000)
    assert out.read_bytes()[:4] == b"\x89PNG"
    assert [d["edge"] for d in drawn] == ["drawn", "drawn", "drawn", "drawn", "inside_everywhere"]
    pdf, _ = pl.make_plane_plot(pts, tmp_path / "plane.pdf", like.data, show_edges=False)
    assert pdf.read_bytes()[:4] == b"%PDF"
    with pytest.raises(ValueError):
        pl.make_plane_plot(dict(pts, chi2=[float("nan")] * len(pts["x"])), tmp_path / "x.png", like.data)
    assert "90% CL" in pl.datum_legend(like.data[3])
    assert pl.label_for("dlogL:fast:quarks").startswith("$") and "flavio" in pl.label_for("flavio:BR(mu->egamma)")


# ------------------------------------------------------------------ the commands, with fake SPheno, Matchete and smelli
BLOCKS = """
likelihood:
  smelli: {reference_points: 6}
profile:
  x: {mu_eta2: [4.0e+5, 2.5e+7, log]}
  y: {"M_N[1]": [500, 5000, log]}
  grid: 7
  adapt: 1
labels:
  mu_eta2: 'm_\\eta^2\\ [\\mathrm{GeV}^2]'
"""


@pytest.fixture
def cli(ws, tmp_path, monkeypatch):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    monkeypatch.setattr(ec, "EFTChain", lambda model, ws_, workdir, **kw: fake_chain(model, ws_, workdir, **kw))
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + BLOCKS, encoding="utf-8")
    return hm, spec, ws.root / "results" / "ScotogenicHM"


@pytest.mark.posix_shell
def test_profile_command_end_to_end(cli, capsys):
    pytest.importorskip("matplotlib")
    hm, spec, res = cli
    rc = hm.main(["profile", str(spec), "--label", "p1", "--point", "tev", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    folder = res / "profile" / "p1"
    assert rc == 0 and out["likelihood"] == "smelli" and out["nodes"] == 49 + out["nodes_refined"]
    assert out["nodes_no_chi2"] > 0 and "eft_not_valid_in_part_of_the_plane" in out["warnings"]
    assert out["reference"] == "sm" and "allowed_region_only" in out["warnings"]
    assert (folder / "plots" / "plane.png").read_bytes()[:4] == b"\x89PNG" and (folder / "plots" / "plane.pdf").exists()
    scr = json.loads((folder / "screening.json").read_text(encoding="utf-8"))
    assert scr["kept"] == ["lfv"] and scr["points"] == 6
    cfg = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
    assert cfg["smelli_sectors"] == ["lfv"] and cfg["eft_min_mass"] == 1000.0
    assert out["all_sectors"]["status"] == "ok" and set(out["all_sectors"]["sectors"]) == {"lfv", "ewpt", "fast:quarks"}
    assert out["all_sectors"]["difference"] == pytest.approx(2e-4)          # ewpt: -2 x (-1e-4)
    assert "smelli sectors kept" in cap.err + cap.out or "sectores de smelli" in cap.err + cap.out
    assert hm.main(["profile", str(spec), "--label", "p1"]) == 3              # never overwrites
    assert hm.main(["plot", str(spec), "p1", "--out", str(folder / "plots" / "again.svg"), "--nodes"]) == 0
    assert hm.main(["plot", str(spec), "p1", "--x", "mu_eta2", "--y", "chi2", "--logx", "--logy"]) == 0
    assert hm.main(["profile", str(spec), "--label", "p2", "--include", "lfv", "--grid", "3", "--adapt", "0",
                    "--no-plot", "--eft-min-mass", "500"]) == 0
    p2 = json.loads((res / "profile" / "p2" / "best.json").read_text(encoding="utf-8"))
    assert p2["nodes_no_chi2"] == 0 and "all_sectors" not in p2               # given sectors: no final check
    assert hm.main(["profile", str(spec), "--label", "p3", "--x", "MINPAR.5=1e-11:1e-9:log"]) == 2   # SLHA name


def test_chain_without_smelli(tmp_path):
    """The stage 'eft' (decision of the user, 9 Dec 2026): Matchete and flavio's predictions, no Δ log L."""
    from hepmate import params as pm
    model = load_model(str(SCOTO))
    ch = fake_chain(model, None, tmp_path / "eft", smelli=False).start()
    assert ch.all_sectors() == [] and "flavio" in ch.startup
    vals = pm.read(model, point="tev")
    st, obs, _ = ch.evaluate(vals, {"etR": 5000.0, "N_1": 1000.0})
    assert st == "ok" and obs["eft_valid"] == 1.0 and obs["flavio:BR(mu->egamma)"] > 0 and "mnu_1" in obs
    assert not any(k.startswith(("dlogL:", "dchi2")) for k in obs)
    assert ch.py_session.requests[-1]["observables"] == list(ec.DEFAULT_OBSERVABLES)
    assert ch.clone(tmp_path / "w1").smelli is False


@pytest.mark.posix_shell
def test_scan_with_the_eft_stage_without_smelli(cli, capsys):
    hm, spec, res = cli
    rc = hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--point", "tev", "--points", "6",
                  "--method", "grid", "--stages", "spheno,eft", "--label", "e1", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and out["ok"] == 6 and "eft" in out["stages"] and "smelli" not in out["stages"]
    head = (res / "scan" / "e1" / "points.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert {"eft_valid", "flavio:BR(mu->egamma)", "mnu_1"} <= set(head)
    assert not {"chi2", "dchi2_smelli"} & set(head) and not any(h.startswith("dlogL:") for h in head)
    text = cap.err + cap.out                                     # in English or Spanish (another test may set it)
    assert "without smelli" in text or "sin smelli" in text
    assert "Choosing the smelli sectors" not in text and "Eligiendo los sectores" not in text
    # with both, smelli runs the chain
    rc = hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--point", "tev", "--points", "2",
                  "--stages", "spheno,eft,smelli", "--include", "lfv", "--label", "e2", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and "smelli" in out["stages"] and "eft" not in out["stages"]


@pytest.mark.posix_shell
def test_scan_fit_and_contours_with_smelli(cli, capsys):
    pytest.importorskip("matplotlib")
    hm, spec, res = cli
    rc = hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--param", "M_N[1]=500:5000:log",
                  "--point", "tev", "--points", "40", "--method", "lhs", "--stages", "spheno,smelli", "--label", "s1",
                  "--include", "lfv", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["ok"] == 40 and out["eft_not_valid"] > 0
    head = (res / "scan" / "s1" / "points.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert {"chi2", "dchi2_smelli", "eft_valid", "m_new_min", "dlogL:lfv", "flavio:BR(mu->egamma)", "mnu_1"} <= set(head)
    rows = sc.read_rows(res / "scan" / "s1" / "points.jsonl")
    assert all((r["chi2"] is None) == (r["obs"]["eft_valid"] == 0.0) for r in rows)
    assert hm.main(["plot", str(spec), "s1", "--contours", "--x", "mu_eta2", "--y", "M_N[1]", "--logx", "--logy",
                    "--bins", "6"]) == 0
    assert hm.main(["plot", str(spec), "s1", "--x", "mu_eta2", "--y", "M_N[1]", "--color", "chi2", "--logc"]) == 0
    capsys.readouterr()
    rc = hm.main(["fit", str(spec), "--param", "mu_eta2=1.2e6:2.5e7:log", "--param", "M_N[1]=1100:5000:log",
                  "--point", "tev", "--max-evals", "30", "--label", "f1", "--from-scan", "s1", "--json"])
    text = capsys.readouterr()
    out = json.loads(text.out)
    assert rc == 0 and out["likelihood"] == "smelli" and out["sm"]["sigma"] == 0.0 and "dof" not in out
    assert out["all_sectors"]["status"] == "ok"
    assert hm.main(["scan", str(spec), "--param", "MINPAR.5=1e-11:1e-9:log", "--points", "2", "--stages",
                    "spheno,smelli", "--label", "s2"]) == 2                           # SLHA names cannot reach the EFT


@pytest.mark.posix_shell
def test_user_data_replace_smelli_and_both_likelihood(cli, capsys, tmp_path):
    hm, spec, res = cli
    spec.write_text(spec.read_text(encoding="utf-8").replace("likelihood:\n  smelli: {reference_points: 6}\n",
                                             "likelihood:\n  smelli: {include: [lfv]}\n  data:\n"
                                             "    - {observable: BR(mu->egamma), upper: 4.2e-13, cl: 0.90}\n"), encoding="utf-8")
    rc = hm.main(["profile", str(spec), "--label", "b1", "--point", "tev", "--grid", "4", "--adapt", "0", "--no-plot"])
    text = capsys.readouterr().out
    assert rc == 0 and "BR(mu->egamma)" in text
    cfg = json.loads((res / "profile" / "b1" / "profile.json").read_text(encoding="utf-8"))
    assert cfg["likelihood"] == "both" and cfg["excluded_observables"] == ["BR(mu->egamma)"]
    best = json.loads((res / "profile" / "b1" / "best.json").read_text(encoding="utf-8"))
    assert best["best"]["terms"][0]["observable"] == "BR(mu->egamma)"
    rc = hm.main(["profile", str(spec), "--label", "u1", "--point", "tev", "--grid", "4", "--adapt", "0", "--no-plot",
                  "--likelihood", "user"])
    assert rc == 0
    cfg = json.loads((res / "profile" / "u1" / "profile.json").read_text(encoding="utf-8"))
    assert cfg["likelihood"] == "user" and "smelli" not in cfg["stages"]


REAL_SMELLI = """
import sys, json
sys.path.insert(0, sys.argv[1])
import smelli_run as sr, flavio_run as fr, wilson
st = sr.session_open({"include": ["likelihood_lfv.yaml", "likelihood_ewpt.yaml"]})
req = {"op": "sectors", "scale": 1000.0, "observables": ["BR(mu->egamma)", "BR(Bs->mumu)"],
       "coefficients": {"ceB[1, 2]": [1e-11, 0.0], "cHl1[1, 1]": [3e-8, 0.0]}}
r = sr.session_point(st, req)
ref = st["gl"].parameter_point(wilson.Wilson.from_wc(fr.make_wc(req)[0])).log_likelihood_dict()
r2 = sr.session_point(st, {**req, "exclude_observables": ["BR(mu->egamma)"]})
only = sr.session_point(st, {**req, "sectors": ["likelihood_lfv.yaml"]})["delta_log_likelihood"]
names = sr.session_point(st, {"op": "observables"})["observables"]
try:
    sr.session_point(st, {**req, "sectors": ["likelihood_higgs.yaml"]})
    unknown = "accepted"
except ValueError:
    unknown = "rejected"
print(json.dumps({"r": r["delta_log_likelihood"], "ref": ref, "pred": r["predictions"], "r2": r2["delta_log_likelihood"],
                  "excluded": r2["excluded"], "only": sorted(only), "names": names, "unknown": unknown}))
"""


def test_smelli_run_sectors_with_the_real_smelli(tmp_path):
    """Only where smelli is installed (in a separate process: flavio changes yaml's global state). The sum of the
    sectors evaluated one by one is smelli's own result, and leaving an observable out changes only its sector."""
    import subprocess
    import sys
    import importlib.util
    if importlib.util.find_spec("smelli") is None:            # not imported here: flavio changes yaml's state
        pytest.skip("smelli is not installed")
    (tmp_path / "check.py").write_text(REAL_SMELLI, encoding="utf-8")
    p = subprocess.run([sys.executable, str(tmp_path / "check.py"), str(ROOT / "hepmate" / "steps")],
                       capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, timeout=600)
    assert p.returncode == 0, p.stderr[-2000:]
    o = json.loads(p.stdout.strip().splitlines()[-1])
    for k, v in o["ref"].items():
        assert o["r"][k] == pytest.approx(v, rel=1e-10, abs=1e-12)
    assert "BR(mu->egamma)" in o["pred"] and "BR(Bs->mumu)" not in o["pred"]
    assert o["excluded"] == {"likelihood_lfv.yaml": ["BR(mu->egamma)"]}
    assert o["r2"]["likelihood_ewpt.yaml"] == o["r"]["likelihood_ewpt.yaml"]
    assert o["r2"]["likelihood_lfv.yaml"] != o["r"]["likelihood_lfv.yaml"]
    assert o["only"] == ["global", "likelihood_lfv.yaml"] and o["unknown"] == "rejected"
    assert "BR(mu->egamma)" in o["names"]["likelihood_lfv.yaml"]


# ------------------------------------------------------------------ 19 Nov 2026, after the first real run
def test_mass_shift_pairs_lagrangian_and_spheno_masses():
    """The point 4 of the first real screening (Scotogenic at tev, mu_eta2 = 2.196e6, M_N[1] = 2833): SPheno's
    one-loop correction from the heavy N brings eta from 1482 GeV (Lagrangian) down to 985 GeV."""
    heavy = [("N[1]", 2833.0), ("N[2]", 2000.0), ("N[3]", 3000.0), ("eta", math.sqrt(2195776.0))]
    spc = {"Chi_1": 2015.79736, "Chi_2": 2833.31087, "Chi_3": 3128.83075, "etR": 984.698359, "etI": 984.698359,
           "etp": 993.769399}
    rel, field, state = ec.mass_shift(heavy, spc)
    assert field == "eta" and state == "etp" and rel == pytest.approx(1 - 993.769399 / math.sqrt(2195776.0))
    assert ec.mass_shift([("N", 1000.0)], {"Chi_1": 1010.0})[0] == pytest.approx(0.01)
    assert ec.mass_shift([("a", 1.0), ("b", 2.0)], {"x": 1.0}) is None              # fewer states than masses
    from hepmate.steps import matchete as mt
    model = load_model(str(SCOTO))
    from hepmate import params as pm
    vals, _ = mt.point(model, values=pm.read(model, point="tev"), per_point_scale=True)
    hv = dict(mt.heavy_masses(model, vals))
    assert hv["N[1]"] == pytest.approx(1000.0) and hv["N[3]"] == pytest.approx(3000.0) and hv["eta"] == pytest.approx(5000.0)


@pytest.mark.posix_shell
def test_chain_flags_points_where_spheno_and_the_lagrangian_disagree(tmp_path):
    from hepmate import params as pm
    model = load_model(str(SCOTO))
    ch = fake_chain(model, None, tmp_path / "eft").start()
    vals = pm.read(model, point="tev")                                         # eta 5 TeV, N 1, 2, 3 TeV
    ok = {"etR": 5000.0, "etI": 5000.0, "etp": 5001.0, "Chi_1": 1010.0, "Chi_2": 2010.0, "Chi_3": 3050.0}
    st, obs, info = ch.evaluate(vals, ok)
    assert obs["mass_shift"] == pytest.approx(50 / 3000) and "mass_shift_note" not in info   # N[3]: 3050 vs 3000
    low = {**ok, "etR": 3000.0, "etI": 3000.0, "etp": 3010.0}
    st, obs, info = ch.evaluate(vals, low)
    # eta (5 TeV) now near N[3] (3 TeV): the pairing is ambiguous (here eta takes Chi_3), but the shift is flagged
    assert st == "ok" and obs["mass_shift"] > 0.35 and "mass_shift_note" in info
    st, obs, info = ch.evaluate(vals, {**low, "Chi_1": 900.0})                 # outside the EFT: flagged too
    assert obs["eft_valid"] == 0.0 and "mass_shift" in obs and "dchi2_smelli" not in obs


def test_parameter_labels_from_the_model():
    from hepmate import plot as pl
    model = load_model(str(SCOTO))
    assert pl.param_label(model, "mu_eta2") == r"$m_\eta^2\ [\mathrm{GeV}^2]$"
    assert pl.param_label(model, "M_N[1]") == r"$(M_N)_{11}\ [\mathrm{GeV}]$"
    assert pl.param_label(model, "Im(y_N[1,2])") == r"$\mathrm{Im}\,(Y_N)_{12}$"
    assert pl.param_label(model, "lambda5") == r"$\lambda_{5}$"
    assert pl.param_label(model, "MINPAR.5") is None and pl.param_label(model, "m(etR)") is None
    assert pl.param_label(model, "Im(lambda5") is None


def test_failed_nodes_are_drawn_and_times_recorded(tmp_path):
    pytest.importorskip("matplotlib")
    from hepmate import plot as pl

    def ev(v, tag="x"):
        if v["MINPAR.1"] < 0.9:
            return "no_spectrum", {}, {}
        return toy_eval(v)
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 6, 6, [], toy_like(), ev, adapt=1, best_evals=0)
    assert r["nodes_failed"] > 0 and r["seconds"] >= 0
    cfg, nodes = pf.load_grid(tmp_path / "p")
    assert all("seconds" in g for g in nodes.values())
    pts = pf.points(cfg, nodes)
    assert len(pts["x"]) == r["nodes"] and sum(pts["failed"]) == r["nodes_failed"]
    assert min(pts["x"]) == pytest.approx(0.8)                       # the plane keeps its whole extent
    out, _ = pl.make_plane_plot(pts, tmp_path / "f.png", toy_like().data, chi2_ref=r["reference_chi2"])
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_plane_plot_fills_the_strip_next_to_the_eft_border():
    # the colored regions only fill triangles with chi2 at the three nodes; the half cell between the 0.5 line
    # of the EFT border and the first nodes with chi2 must be filled with the zone, not left white ('excluded')
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mtri
    from hepmate import plot as pl
    u, v = np.meshgrid([0.0, 0.5, 1.0], [0.0, 0.5, 1.0])
    u, v = u.ravel(), v.ravel()
    tri = mtri.Triangulation(u, v)
    z = (u == 0.0).astype(float)                              # first column outside the EFT
    fig, ax = plt.subplots()
    cs = pl._zone_border_strip(ax, mtri, u, v, tri, z, np.zeros_like(z, bool), pl.ZONE_FILL[pl.INVALID])
    area = 0.0
    for path in cs.get_paths():
        for poly in path.to_polygons():
            x, y = poly[:, 0], poly[:, 1]
            area += 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))
    assert abs(area - 0.25) < 1e-9                            # from u = 0.25 to u = 0.5, full height
    # a triangle that touches a node of the other kind is left alone
    assert pl._zone_border_strip(ax, mtri, u, v, tri, z, np.ones_like(z, bool), pl.ZONE_FILL[pl.FAILED]) is None
    plt.close(fig)


def _toy_plane(n=9):
    """A plane of n x n nodes (log x, lin y) with chi2 = a smooth bowl, the first column outside the EFT."""
    import numpy as np
    xs, ys = np.logspace(6, 8, n), np.linspace(1000, 10000, n)
    X, Y = np.meshgrid(xs, ys)
    X, Y = X.ravel(), Y.ravel()
    u = (np.log10(X) - 6) / 2
    v = (Y - 1000) / 9000
    chi2 = 20 * ((u - 0.6) ** 2 + (v - 0.5) ** 2)
    valid = (u > 0.01).astype(float)
    chi2 = np.where(valid > 0, chi2, np.nan)
    return {"x": list(X), "y": list(Y), "u": list(u), "v": list(v), "chi2": list(chi2), "raw": [],
            "eft_valid": list(valid), "failed": [0.0] * len(X), "hb_excluded": [], "zp_excluded": [],
            "logx": True, "logy": False, "xname": "mu_eta2", "yname": "M_N[1]",
            "obs": {"obs": list(10 ** (-13 + u))}}


def test_paper_plane_is_lines_smooth_and_tinted(tmp_path):
    """12 Dec 2026 (the user): in the paper style the 1, 2, 3 sigma levels are lines, the contours come from a fine
    interpolated grid (no corners of the coarse cells) and the zone outside the EFT is a tint, not a hatching; the
    diagnostic style keeps the filled regions on the triangles of the nodes."""
    from hepmate import plot as pl
    pts = _toy_plane()
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "p.png", style="paper", report=rep, min_mass=1000,
                       iso=[{"column": "obs", "levels": None, "values": pts["obs"]["obs"], "label": None}])
    assert rep["fill"] is False and rep["smooth"] is True and rep["iso"][0]["drawn"]
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "d.png", style="diagnostic", report=rep)
    assert rep["fill"] is True and rep["smooth"] is False
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "f.png", style="paper", report=rep, fill=True, smooth=False)
    assert rep["fill"] is True and rep["smooth"] is False
    assert all((tmp_path / f).stat().st_size > 1000 for f in ("p.png", "d.png", "f.png"))


def test_fine_grid_reaches_the_zone_and_is_smooth():
    """_Fine: the field reaches the 0.5 line of a zone without values (no white strip) and keeps the level lines of
    a smooth quantity where they are (within a small fraction of a cell)."""
    import numpy as np
    from hepmate import plot as pl
    pts = _toy_plane(9)
    X, Y = np.array(pts["x"]), np.array(pts["y"])
    f = pl._Fine(X, Y, True, False, n=200)
    ok = np.array(pts["eft_valid"]) > 0
    u = np.array(pts["u"])
    G = f.field(u, ok)                                         # a linear function of the abscissa
    Z = f.zone(~ok)
    edge = (Z < 0.5)
    assert np.isfinite(G[edge]).all()                          # defined up to the edge of the zone
    inner = edge & (f.GU > 0.2) & (f.GU < 0.8)
    assert np.max(np.abs(G[inner] - f.GU[inner])) < 0.01


@pytest.mark.posix_shell
def test_scan_of_a_file_with_the_eft_chain_alone(cli, capsys, monkeypatch):
    """9 Dec 2026: the EFT chain without SPheno, over a file with more columns than parameters, written row by row to
    an output file with the original columns; DsixTools is the runner; the matching scale can be the heaviest mass."""
    hm, spec, res = cli
    chains = []
    monkeypatch.setattr(ec, "EFTChain", lambda model, ws_, workdir, **kw: chains.append(
        fake_chain(model, ws_, workdir, **kw)) or chains[-1])
    root = res.parents[1]
    src = root / "exchange" / "points.csv"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text('index,mu_eta2,"M_N[1]",status,BR(mu->egamma),note\n'
                   '7,4e6,1500,ok,1.5000E-13,"a, b"\n'
                   '8,4e5,1500,ok,2.0e-12,x\n'
                   '9,9e6,2500,failed?,nan,y\n', encoding="utf-8")
    out_csv = root / "exchange" / "points_flavio.csv"
    rc = hm.main(["scan", str(spec), "--from", str(src), "--stages", "eft", "--keep-columns", "--point", "tev",
                  "--output", str(out_csv), "--obs", "BR(mu->egamma)", "--matching-scale", "heaviest",
                  "--label", "f1", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and out["stages"] == ["eft"] and out["output_rows"] == 3, cap.err
    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0] == 'index,mu_eta2,"M_N[1]",status,BR(mu->egamma),note,flavio_BR(mu->egamma),flavio_status'
    assert lines[1].startswith('7,4e6,1500,ok,1.5000E-13,"a, b",') and lines[1].endswith(",ok")
    assert lines[2].startswith("8,4e5,1500,ok,2.0e-12,x,,") and "EFT not valid" in lines[2]      # m_eta 632 GeV
    assert lines[3].startswith("9,9e6,2500,failed?,nan,y,")
    value = float(lines[1].split(",")[7])
    assert value > 0 and lines[1].split(",")[7] == "%.17g" % value
    ch = chains[0]
    assert ch.runner == "dsixtools" and ch.dsix.calls                     # DsixTools ran, at the matching scale
    assert ch.no_sm_sectors == {"lfv"} == ch.dsix.no_sm                     # μ→eγ only: no SM run in DsixTools
    from hepmate.steps import matchete as mt
    mvals = ch.mt_session.calls[0][0]
    heaviest = max(m for _, m in mt.heavy_masses(ch.model, mvals))
    assert heaviest > 2000.0 and ch.mt_session.calls[0][1] == pytest.approx(heaviest)   # not the lightest (1.5 TeV)
    assert not (res / "scan" / "f1" / "work" / "SPheno.spc.ScotogenicHM").exists()      # no SPheno
    row = json.loads((res / "scan" / "f1" / "points.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert not any(k.startswith("m(") for k in row["obs"])
    cfg = json.loads((res / "scan" / "f1" / "scan.json").read_text(encoding="utf-8"))
    assert cfg["runner"] == "dsixtools" and cfg["matching_scale"] == "heaviest"
    assert "No SPheno" in cap.err or "Sin SPheno" in cap.err or "sin SPheno" in cap.err
    # an existing output file is never overwritten
    rc = hm.main(["scan", str(spec), "--from", str(src), "--stages", "eft", "--keep-columns", "--point", "tev",
                  "--output", str(out_csv), "--label", "f2"])
    assert rc == 3
    # without --keep-columns the columns that are not parameters are an error, as before
    assert hm.main(["scan", str(spec), "--from", str(src), "--stages", "eft", "--point", "tev", "--label", "f3"]) == 2
    # runner wilson: no DsixTools
    rc = hm.main(["scan", str(spec), "--from", str(src), "--stages", "eft", "--keep-columns", "--point", "tev",
                  "--runner", "wilson", "--label", "f4", "--json"])
    capsys.readouterr()
    assert rc == 0 and chains[-1].runner == "wilson" and chains[-1].dsix is None


def test_row_writer_keeps_the_order_of_the_file(tmp_path):
    table = {"names": ["a", "b"], "rows": [["1", "x"], ["2", "y"], ["3", "z"]], "delimiter": ",", "carried": ["b"]}
    w = sc.RowWriter(tmp_path / "o.csv", table, [("flavio_X", "flavio:X")])
    ok = lambda v: {"status": "ok", "obs": {"eft_valid": 1.0, "flavio:X": v}}       # noqa: E731
    w.add(1, ok(0.2))
    assert (tmp_path / "o.csv").read_text().splitlines() == ["a,b,flavio_X,flavio_status"]     # waits for row 0
    w.add(0, ok(0.1))
    w.add(2, {"status": "matchete_failed", "obs": {}})
    w.close()
    assert (tmp_path / "o.csv").read_text().splitlines()[1:] == [
        "1,x,0.1,ok", "2,y,0.2,ok", "3,z,,matchete_failed"]                      # shortest exact form
    with pytest.raises(FileExistsError):
        sc.RowWriter(tmp_path / "o.csv", table, [("flavio_X", "flavio:X")])


@pytest.mark.posix_shell
def test_stages_without_spheno(ws, tmp_path):
    model = load_model(str(SCOTO))
    with pytest.raises(ValueError):
        sc.Evaluator(str(SCOTO), model, ws, ("micromegas", "eft"), [], tmp_path / "w", point="tev")
    with pytest.raises(ValueError):
        sc.Evaluator(str(SCOTO), model, ws, ("eft",), [], tmp_path / "w", point="tev", decays=("BR(25->22,22)",))
    ch = fake_chain(model, ws, tmp_path / "eft", smelli=False, scale_rule=750.0).start()
    ev = sc.Evaluator(str(SCOTO), model, ws, ("eft",), [], tmp_path / "w", point="tev", chain=ch)
    st, obs, _ = ev({"mu_eta2": 4e6, "M_N[1]": 1500.0}, 0)
    assert st == "ok" and obs["matching_scale"] == 750.0 and obs["m_new_min"] == pytest.approx(1500.0)
    assert ch.mt_session.calls[-1][1] == 750.0 and "mass_shift" not in obs


def test_export_writes_layers_and_a_script_that_draws_them(tmp_path):
    """--export: STEM.npz, STEM.json and STEM.py (numpy and matplotlib only) and hepmate.mplstyle; the script draws
    the figure from those files alone, with every layer of the plane."""
    import json as js
    import subprocess
    import sys
    from hepmate import plot as pl
    pts = _toy_plane()
    rep = {}
    stem = tmp_path / "fig"
    pl.make_plane_plot(pts, tmp_path / "p.png", style="paper", report=rep, min_mass=1000, export=stem,
                       iso=[{"column": "obs", "levels": None, "values": pts["obs"]["obs"], "label": None}],
                       marks=[{"name": "bp", "x": 1e7, "y": 5000}], provenance={"sources": [{"label": "p1"}]})
    files = {Path(p).name for p in rep["export"]}           # OS paths: backslashes on Windows
    assert files == {"fig.npz", "fig.json", "fig.py", "hepmate.mplstyle"}
    spec = js.loads((tmp_path / "fig.json").read_text(encoding="utf-8"))
    kinds = [it["type"] for it in spec["items"]]
    assert "zone" in kinds and "tint" in kinds and "lines" in kinds and "iso" in kinds and "mark" in kinds
    assert spec["provenance"]["sources"][0]["label"] == "p1" and "no smoothing" in spec["rule"]
    assert spec["axes"]["logx"] is True and spec["legend"]
    r = subprocess.run([sys.executable, str(tmp_path / "fig.py")], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "fig.pdf").stat().st_size > 1000 and (tmp_path / "fig.png").stat().st_size > 1000
    # a second export in the same folder keeps the style the user (or the agent) has edited
    (tmp_path / "hepmate.mplstyle").write_text("font.size: 12\n", encoding="utf-8")
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "q.png", style="paper", report=rep, export=tmp_path / "fig2")
    assert (tmp_path / "hepmate.mplstyle").read_text(encoding="utf-8") == "font.size: 12\n"
    import pytest
    with pytest.raises(ValueError, match="--export"):
        pl.make_plane_plot(pts, tmp_path / "r.png", style="paper", smooth=False, export=tmp_path / "fig3")


def test_export_annotations_use_only_the_layers_of_the_figure(tmp_path):
    """The exported script lists its layers (--layers), and its helpers annotate the figure with them: text at a spot
    inside a region, an arrow, a box, the shading of a layer at one of its levels; a level the figure does not draw is
    refused. A second export keeps the script (it holds the annotations) and writes the new data."""
    import os
    import json as js
    import subprocess
    import sys
    from hepmate import plot as pl
    pts = _toy_plane()
    stem = tmp_path / "fig"
    iso = [{"column": "obs", "levels": None, "values": pts["obs"]["obs"], "label": None}]
    pl.make_plane_plot(pts, tmp_path / "p.png", style="paper", report={}, min_mass=1000, export=stem, iso=iso)
    spec = js.loads((tmp_path / "fig.json").read_text(encoding="utf-8"))
    assert "chi2" in spec["fields"] and "iso:obs" in spec["fields"] and "zone:eft" in spec["fields"]
    r = subprocess.run([sys.executable, "fig.py", "--layers"], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0 and "chi2" in r.stdout and "iso:obs" in r.stdout, r.stderr
    # a console that cannot show Greek letters (Windows' cp1252) gets "?" in their place, not an error (18 Dec 2026)
    r = subprocess.run([sys.executable, "fig.py", "--layers"], capture_output=True, cwd=tmp_path,
                       env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert r.returncode == 0 and b"chi2" in r.stdout, r.stderr.decode("utf-8", "replace")
    lv = spec["fields"]["iso:obs"]
    level = 10 ** lv["levels"][0] if lv["log10"] else lv["levels"][0]
    script = (tmp_path / "fig.py").read_text(encoding="utf-8")
    assert script.count("# (annotations below this line)\n") == 1
    anchor = "# (annotations below this line)\n"
    ann = (f'text(r"$1\\sigma$", *spot("chi2", below=2.30))\n'
           f'arrow("EFT", to=spot("zone:eft"), frm=(0.5, 0.9), frm_axes=True)\n'
           f'shade("iso:obs", above={level!r}, color="#c9a227", label="shaded")\n'
           f'box("fixed")\n')
    (tmp_path / "fig.py").write_text(script.replace(anchor, anchor + ann), encoding="utf-8")
    r = subprocess.run([sys.executable, "fig.py"], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    bad = script.replace(anchor, anchor + f'shade("iso:obs", above={level * 1.37!r})\n')
    (tmp_path / "bad.py").write_text(bad.replace('STEM = "fig"', 'STEM = "fig"'), encoding="utf-8")
    r = subprocess.run([sys.executable, "bad.py"], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode != 0 and "not a level of iso:obs" in r.stderr
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "q.png", style="paper", report=rep, min_mass=1000, export=stem, iso=iso)
    assert rep["export_kept"] == [str(tmp_path / "fig.py")]
    assert {Path(p).name for p in rep["export"]} == {"fig.npz", "fig.json"}
    assert 'box("fixed")' in (tmp_path / "fig.py").read_text(encoding="utf-8")


def test_vetoes_only_has_no_best_point(tmp_path):
    """No term of the chi2 varies (a plane with only the vetoes of Z'-explorer): 'vetoes_only', no region or border
    warnings, and the plot gets no best-fit star (15 Dec 2026, a B-L profile)."""
    def ev(v, tag="x"):
        return "ok", {"zp_allowed": 1.0}, {}
    r = pf.run_profile(tmp_path / "p", {}, PX, PY, 4, 4, [], lk.Likelihood([], mode="user"), ev, adapt=0,
                       best_evals=0)
    assert r["warnings"] == ["vetoes_only"]


def test_zp_edge_along_columns_and_rows():
    """The edge S_max = 1 between neighboring nodes, in the coordinate of the axis (15 Dec 2026)."""
    def nodes_for(f):
        out = {}
        for kx in range(3):
            for ky in range(5):
                ux, uy = kx / 2, ky / 4
                out[(kx, ky)] = {"x": PX.value(ux), "y": PY.value(uy), "status": "ok",
                                 "obs": {"zp_smax": 10 ** f(ux, uy), "zp_allowed": float(f(ux, uy) <= 0)}}
        return out
    e = pf.zp_edge(nodes_for(lambda ux, uy: 4 * (uy - 0.6)), PX, PY)        # horizontal edge at u_y = 0.6
    assert [r["along"] for r in e] == ["y"] * 3 and all(r["y"] == pytest.approx(PY.value(0.6)) for r in e)
    e = pf.zp_edge(nodes_for(lambda ux, uy: 4 * (ux - 0.3)), PX, PY)        # vertical edge at u_x = 0.3
    assert {r["along"] for r in e} == {"x"} and all(r["x"] == pytest.approx(PX.value(0.3)) for r in e)
    n = nodes_for(lambda ux, uy: 4 * (uy - 0.6))
    for g in n.values():
        g["obs"].pop("zp_allowed")                                          # no verdict: no edge
    assert pf.zp_edge(n, PX, PY) == []


def test_nodes_without_a_zprime_verdict_are_a_zone_of_their_own(tmp_path):
    """16 Dec 2026: nodes where Z'-explorer gives no verdict (above the mass range of its tables, ...) were not vetoed
    and so were drawn as allowed. Now best.json lists them, zp_edge stays out of them, and the plot (smooth and
    --no-smooth, and the exported layers) draws them as a zone of their own, with no chi2 region inside."""
    import json as js
    import numpy as np
    from hepmate import plot as pl

    def ev(v, tag="x"):
        heavy = v["MINPAR.1"] > 1.3                      # the right part of the plane: outside Z'-explorer's tables
        obs = {"zp_allowed": None if heavy else 1.0, "zp_smax": None if heavy else 0.5}
        return "ok", {k: x for k, x in obs.items() if x is not None}, ({"zp_reason": "outside_tables"} if heavy else {})
    out = tmp_path / "p"
    r = pf.run_profile(out, {}, PX, PY, 5, 4, [], lk.Likelihood([], mode="user"), ev, adapt=0, best_evals=0)
    assert r["nodes_zp_no_verdict"] == len(r["zp_no_verdict"]) > 0
    assert all(p["reason"] == "outside_tables" and p["x"] > 1.3 for p in r["zp_no_verdict"])
    assert r["nodes_failed"] == 0
    cfg, nodes = pf.load_grid(out)
    pts = pf.points(cfg, nodes)
    assert sum(pts["zp_no_verdict"]) == r["nodes_zp_no_verdict"]
    # the plot: a toy plane whose right columns have no verdict
    pts = _toy_plane()
    u = np.array(pts["u"])
    pts["zp_no_verdict"] = list((u > 0.8).astype(float))
    rep = {}
    pl.make_plane_plot(pts, tmp_path / "s.png", style="paper", report=rep, min_mass=1000, export=tmp_path / "fig")
    spec = js.loads((tmp_path / "fig.json").read_text(encoding="utf-8"))
    assert "zone:zprime_no_verdict" in spec["fields"]
    assert any(h.get("label", "").startswith("no verdict of the Z") for h in spec["legend"])
    A = np.load(tmp_path / "fig.npz")
    chi2 = A[spec["fields"]["chi2"]["field"]]
    GX = A[spec["grid"]["x"]]
    assert np.isnan(chi2[np.log10(GX) > 6 + 2 * 0.9]).all()            # no chi2 region inside the zone
    pl.make_plane_plot(pts, tmp_path / "n.png", style="paper", report={}, min_mass=1000, smooth=False)
    pl.make_plane_plot(pts, tmp_path / "d.png", style="diagnostic", report={}, min_mass=1000)
    assert all((tmp_path / f).stat().st_size > 1000 for f in ("s.png", "n.png", "d.png"))
