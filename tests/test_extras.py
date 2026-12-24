"""Additional analyses, checked against textbook results."""
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

from hepmate import load_model, run_all
from hepmate.analysis import (residual_symmetries, lepton_baryon, higher_dim_operators, rho_parameter,
                                 discrete_anomalies, pq_coefficients, snf, phase_group)
from hepmate.neutrino import find_neutrino_mass_diagrams
from hepmate.potential import bounded_from_below, unitarity
from hepmate.rge import running, beta_coefficients

HERE = Path(__file__).resolve().parent
EX = HERE.parent / "examples"
M = HERE / "data" / "models"


def load(p):
    return load_model(str(p))


# ----------------------------------------------------------------- Smith normal form
def test_snf_reconstructs():
    import numpy as np
    A = [[2, 4, 4], [-6, 6, 12], [10, -4, -16]]
    U, D, V = snf(A)
    assert (np.array(U) @ np.array(A) @ np.array(V) == np.array(D)).all()
    diag = [D[i][i] for i in range(3)]
    assert diag == [2, 6, 12]                                  # known invariant factors
    u1, zn = phase_group([[2, 0], [0, 3]], 2)
    assert u1 == [] and [n for n, _ in zn] == [6]               # Z2 x Z3 = Z6


# ----------------------------------------------------------------- residual symmetries
def test_dark_parity_scotogenic():
    r = residual_symmetries(load(EX / "scotogenic.yaml"))
    assert [s["group"] for s in r["sectors"]] == ["Z_2"]
    s = r["sectors"][0]
    assert set(s["charges"]) == {"N", "eta"}
    assert any(c.startswith("nR") for c, _, _ in s["candidates"])
    assert any("etR" in c for c, _, _ in s["candidates"]) and s["warning"] is None


def test_dark_u1_darkbs_and_z2_if_phi_chi_chi(tmp_path):
    r = residual_symmetries(load(EX / "darkbs.yaml"))
    assert [(s["group"], set(s["charges"])) for s in r["sectors"]] == [("U(1)", {"Chi"})]
    d = yaml.safe_load(open(EX / "darkbs.yaml", encoding="utf-8"))
    d["lagrangian"].append({"coupling": "muCP", "fields": ["Phi", "Chi", "Chi"]})
    p = tmp_path / "m.yaml"; p.write_text(yaml.safe_dump(d), encoding="utf-8")
    r2 = residual_symmetries(load(p))
    assert [(s["group"], set(s["charges"])) for s in r2["sectors"]] == [("Z_2", {"Chi"})]


def test_no_dark_symmetry_in_sm():
    assert residual_symmetries(load(EX / "sm.yaml"))["sectors"] == []


# ----------------------------------------------------------------- L and B
def test_lepton_number_scotogenic_joint_breaking():
    L = lepton_baryon(load(EX / "scotogenic.yaml"))["L"]
    assert L["conserved"] is False and L["joint"] is True
    assert set(L["culprits"]) == {"lambda5", "y_N", "M_N"} and L["parity_conserved"] is True


def test_lb_darkbs_conserved():
    lb = lepton_baryon(load(EX / "darkbs.yaml"))
    assert lb["L"]["conserved"] and lb["B"]["conserved"]
    assert lb["L"]["assignment"]["LL"] == "1" and lb["B"]["assignment"]["QL"] == "1/3"


def test_higher_dim_operators():
    h = higher_dim_operators(load(EX / "sm.yaml"))
    assert h["weinberg"] is True
    contents = {o["content"] for o in h["b_violating_dim6"]}
    assert len(contents) == 4 and "L Q Q Q" in contents          # the four SMEFT BNV operators


# ----------------------------------------------------------------- neutrino masses
@pytest.mark.parametrize("model, loops, couplings", [
    (EX / "scotogenic.yaml", 1, {"y_N", "M_N", "lambda5"}),
    (M / "seesaw_type1.yaml", 0, {"Ynu", "MN"}),
    (M / "triplet_vev.yaml", 0, {"YD"}),                         # m_nu = Y_Delta v_T (declared triplet VEV)
    (M / "zee_babu.yaml", 2, {"f", "g", "mu", "Ye"}),
])
def test_neutrino_mass_order(model, loops, couplings):
    r = find_neutrino_mass_diagrams(load(model))
    assert r["min_loops"] == loops
    assert set(r["diagrams"][0]["couplings"]) == couplings


@pytest.mark.parametrize("model, field, couplings", [
    (EX / "bl_zprime.yaml", "Phi", {"Y_nu", "y_N"}),
    (M / "singlet_majoron.yaml", "sigma", {"y_N", "lambda_N"}),
])
def test_majorana_mass_when_a_vev_breaks_L(model, field, couplings):
    """The Lagrangian conserves L, but the VEV of a field with L = 2 gives N its Majorana mass: a type-I seesaw. The
    check said "no Majorana mass at any order" (24 Dec 2026)."""
    m = load(model)
    lb = lepton_baryon(m)
    assert lb["L"]["conserved"] and lb["L"]["broken_by_vev"] == [field] and lb["B"]["broken_by_vev"] == []
    r = find_neutrino_mass_diagrams(m)
    assert r["min_loops"] == 0 and not r["lepton_number_conserved"] and r["broken_by_vev"] == [field]
    assert set(r["diagrams"][0]["couplings"]) == couplings


def test_no_majorana_mass_when_L_conserved():
    r = find_neutrino_mass_diagrams(load(EX / "darkbs.yaml"))
    assert r["lepton_number_conserved"] and r["min_loops"] is None


# ----------------------------------------------------------------- potential
def test_unitarity_textbook():
    # phi^4/4!: |kappa/2| < 8 pi  ->  kappa < 16 pi
    assert unitarity(load(M / "real_singlet.yaml"), {"kappa": 1.0})["max_abs_eigenvalue"] == pytest.approx(0.5)
    # V = lam (H^dag H)^2: largest eigenvalue 6 lam  ->  lam < 4 pi / 3 (Lee-Quigg-Thacker)
    assert unitarity(load(M / "sm_quartic.yaml"), {"lam": 1.0})["max_abs_eigenvalue"] == pytest.approx(6.0)


@pytest.mark.parametrize("upd", [{}, {"lambda3": -0.5}, {"lambda3": 0.0, "lambda4": -0.5}, {"lambda3": -0.3},
                                 {"lambda4": 0.2, "lambda5": 0.5, "lambda3": 0.0}, {"lambda2": -0.1}])
def test_bfb_inert_doublet_matches_analytic(upd):
    v = {**dict(lambda1=0.26, lambda2=0.5, lambda3=0.5, lambda4=-0.5, lambda5=8e-11), **upd}
    s = math.sqrt(abs(v["lambda1"] * v["lambda2"]))
    ana = (v["lambda1"] > 0 and v["lambda2"] > 0 and v["lambda3"] > -s
           and v["lambda3"] + v["lambda4"] - abs(v["lambda5"]) > -s)
    assert (bounded_from_below(load(EX / "scotogenic.yaml"), v)["bfb"] == "yes") == ana


def test_potential_missing_values():
    r = bounded_from_below(load(M / "sm_quartic.yaml"))
    assert not r["available"] and "lam" in r["reason"]


# ----------------------------------------------------------------- rho
def test_rho():
    assert rho_parameter(load(EX / "scotogenic.yaml"))["exact_one"]
    import sympy as sp
    v, vT = sp.symbols("v vT", positive=True)
    rho = sp.sympify(rho_parameter(load(M / "triplet_vev.yaml"))["rho"], locals={"v": v, "vT": vT})
    assert sp.simplify(rho - (v**2 + 2 * vT**2) / (v**2 + 4 * vT**2)) == 0


# ----------------------------------------------------------------- discrete anomalies and PQ
def test_discrete_anomalies():
    a = {x["name"]: x for x in discrete_anomalies(load(M / "z3_anomalous.yaml"))}
    assert not a["Z3-SU2L^2"]["ok"] and not a["Z3-grav^2"]["ok"] and a["Z3-SU3c^2"]["ok"]
    m = load(EX / "scotogenic.yaml"); m.global_opts["Z2"]["gauged"] = True
    assert all(x["ok"] for x in discrete_anomalies(m))


def test_ksvz():
    (p,) = pq_coefficients(load(M / "ksvz.yaml"))
    assert p["N"] == 0.5 and p["E"] == 0 and p["N_DW"] == 1


# ----------------------------------------------------------------- running
def test_sm_beta_and_crossings():
    r = running(load(EX / "sm.yaml"))
    assert r["b"] == {"SU3c": "-7", "SU2L": "-19/6", "U1Y": "41/6"} and r["b_y_gut"] == "41/10"
    c = r["unification"]["crossings"]
    assert 5e12 < c["12"] < 3e13 and 5e16 < c["23"] < 2e17


def test_scotogenic_and_darkbs_beta():
    assert running(load(EX / "scotogenic.yaml"))["b"]["SU2L"] == "-3"
    b = beta_coefficients(load(EX / "darkbs.yaml"))
    assert str(b["u1"][("U1X", "U1X")]) == "133/3" and b["u1"][("U1Y", "U1X")] == 0   # no kinetic mixing
    r = running(load(EX / "darkbs.yaml"), {"gX": 1.0}, threshold=1000.0)
    assert 3e3 < r["landau_poles"]["U1X"] < 1e4


# ----------------------------------------------------------------- reports and CLI
@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex not available")
def test_latex_report_compiles(tmp_path):
    from hepmate.extras import run_extras
    from hepmate.report_tex import write_tex
    m = load(EX / "darkbs.yaml")
    r = write_tex(m, run_all(m), run_extras(m), tmp_path / "informe.tex", pdf=True)
    assert r["pdf"] and Path(r["pdf"]).exists(), r["log"]
    tex = (tmp_path / "informe.tex").read_text(encoding="utf-8")
    assert "\\lambda_{Q}" in tex and "\\begin{tabular}" in tex and "\\chi\\,\\chi\\,\\Phi" in tex and "Summary" in tex


def _cli(args):
    # run outside the repository: if the repository sits inside a work folder (as in the user's
    # development setup, a clone inside the work folder) the CLI would find its workspace.yaml and refuse /tmp paths
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=tempfile.gettempdir(),
                          capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": str(HERE.parent)})


def test_cli_full_report_and_strict(tmp_path):
    r = _cli([str(EX / "scotogenic.yaml")])
    assert r.returncode == 0 and "Neutrino masses" in r.stdout and "1 loop" in r.stdout and "## Summary" in r.stdout
    r = _cli(["sarah", str(EX / "darkbs.yaml"), "--out", str(tmp_path), "--strict"])
    assert r.returncode == 5 and "Chi Chi Phi" in r.stderr
    r = _cli(["sarah", str(EX / "darkbs.yaml"), "--out", str(tmp_path)])
    assert r.returncode == 0 and "Simetría oscura" not in r.stdout
    r = _cli(["potential", str(EX / "scotogenic.yaml"), "--set", "lambda3=-0.5"])
    assert r.returncode == 1 and "Acotado inferiormente: no" in r.stdout


def test_only_and_skip():
    from hepmate.extras import run_extras
    m = load(EX / "scotogenic.yaml")
    assert set(run_extras(m, only=["neutrinos"])) == {"sm_fields", "neutrino"}
    ex = run_extras(m, skip=["neutrinos", "rge"])
    assert "neutrino" not in ex and "rge" not in ex and "residual" in ex
    with pytest.raises(ValueError, match="desconocido"):
        run_extras(m, only=["nada"])
    r = _cli([str(EX / "scotogenic.yaml"), "--only", "neutrinos"])
    assert "Neutrino masses" in r.stdout and "gauge running" not in r.stdout


def test_check_is_a_synonym():
    """`hepmate check MODEL.yaml` is `hepmate MODEL.yaml` (decision of 28 Nov 2026)."""
    plain = _cli([str(EX / "scotogenic.yaml"), "--only", "neutrinos", "--json"])
    named = _cli(["check", str(EX / "scotogenic.yaml"), "--only", "neutrinos", "--json"])
    assert plain.returncode == named.returncode == 0 and plain.stdout == named.stdout
    r = _cli(["check", "--help"])
    assert r.returncode == 0 and "hepmate [check]" in r.stdout and "doctor" in r.stdout and "ui" in r.stdout


# ----------------------------------------------------------------- 3221 (two SU(2) factors)
def test_rdk_3221_checks():
    from hepmate.extras import run_extras
    from hepmate.potential import quartic_potential
    import sympy as sp
    m = load(EX / "rdk.yaml")
    r = run_all(m)
    assert all(a["ok"] for a in r["anomalies"]) and not r["declared"]["missing"]
    s = r["symmetries"]
    assert s["free"] - s["n_gauge_u1"] == 2
    assert s["torsion_with_centres"] == [2] and s["torsion"] == []      # centre of SU(2)_1 removed
    V, xs, _ = quartic_potential(m)
    phi = {x: 0 for x in xs if not str(x).startswith("Phi")}
    r2 = sum(x ** 2 for x in xs if str(x).startswith("Phi"))
    assert sp.simplify(V.subs(phi) - sp.Symbol("lam3", real=True) * r2 ** 2 / 8) == 0
    ex = run_extras(m)
    assert ex["bfb"]["bfb"] == "yes" and ex["unitarity"]["ok"]
    assert ex["rge"]["b"] == {"SU3c": "-13/3", "SU2_1": "-5/3", "SU2_2": "-3", "U1Y": "79/9"}
    assert ex["lepton_baryon"]["L"]["conserved"] and ex["rho"]["exact_one"]


def test_dark_sector_candidates_without_components():
    """A fourth generation of leptons with its own lepton number and no sarah components: the neutral component of
    the doublet and the singlet neutrino are candidates; no "no neutral candidate" warning (15 Dec 2026)."""
    m = load_model(str(Path(__file__).parent / "data" / "sm4_leptons_no_components.yaml"))
    (sec,) = residual_symmetries(m)["sectors"]
    assert sec["warning"] is None
    assert {nm for _, nm, _ in sec["candidates"]} == {"L4", "N4c"}
    assert [nm for _, nm, _ in sec["charged_states"]] == ["e4c"]
