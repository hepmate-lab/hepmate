import os
import subprocess
import sys
from fractions import Fraction

import pytest
import yaml

from hepmate import load_model, run_all
from hepmate.groups import (parse_rep, irrep_weights, dim_of, conj_weights, mul,
                               sym_power, singlet_mult, dynkin_index, cubic_index)

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def ch(label, n, conj=False):
    w = irrep_weights(parse_rep(label, n))
    return conj_weights(w) if conj else w


# ------------------------------------------------------------- group theory
def test_dimensions():
    assert dim_of(ch("3", 3)) == 3 and dim_of(ch("6", 3)) == 6
    assert dim_of(ch("8", 3)) == 8 and dim_of(ch("10", 3)) == 10
    assert dim_of(ch("4", 2)) == 4
    assert dim_of(ch("[0,1,0,0]", 5)) == 10


def test_indices():
    assert dynkin_index(ch("3", 3), 3) == Fraction(1, 2)
    assert dynkin_index(ch("6", 3), 3) == Fraction(5, 2)
    assert dynkin_index(ch("8", 3), 3) == 3
    assert dynkin_index(ch("3", 2), 2) == 2          # SU(2) triplet
    assert cubic_index(ch("3", 3), 3) == 1
    assert cubic_index(ch("3b", 3), 3) == -1
    assert cubic_index(ch("6", 3), 3) == 7
    assert cubic_index(ch("8", 3), 3) == 0
    # SU(5): the 10 has A=+1 and the 5bar A=-1 (Georgi-Glashow)
    assert cubic_index(ch("[0,1,0,0]", 5), 5) == 1
    assert cubic_index(ch("5b", 5), 5) == -1


def test_singlets():
    c3, c3b, c8 = ch("3", 3), ch("3b", 3), ch("8", 3)
    assert singlet_mult(mul(c3, c3b), [3]) == 1
    assert singlet_mult(mul(mul(c3, c3), c3), [3]) == 1
    assert singlet_mult(mul(c8, c8), [3]) == 1
    assert singlet_mult(mul(mul(c8, c8), c8), [3]) == 2
    assert singlet_mult(sym_power(c8, 2), [3]) == 1
    d2 = ch("2", 2)
    assert singlet_mult(mul(d2, d2), [2]) == 1
    assert singlet_mult(sym_power(d2, 2), [2]) == 0   # the singlet is antisymmetric


# ------------------------------------------------------------------- models
def _anom(res):
    return {a["name"]: a for a in res["anomalies"]}


def test_sm():
    res = run_all(load_model(os.path.join(EX, "sm.yaml")))
    assert all(a["ok"] for a in res["anomalies"])
    s = res["symmetries"]
    assert s["free"] - s["n_gauge_u1"] == 2           # accidental B and L
    assert s["torsion"] == []
    assert all(t["ok"] for t in res["declared"]["terms"])
    assert res["declared"]["missing"] == []


def test_sm_without_ec_has_anomalies():
    res = run_all(load_model(os.path.join(EX, "sm_noec.yaml")))
    a = _anom(res)
    assert not a["U1Y·U1Y·U1Y"]["ok"] and a["U1Y·U1Y·U1Y"]["value"] == -3
    assert not a["grav^2·U1Y"]["ok"]
    assert a["SU3c^3"]["ok"]


def test_witten_extra_doublet(tmp_path):
    d = yaml.safe_load(open(os.path.join(EX, "sm.yaml"), encoding="utf-8"))
    d["fields"].append({"name": "X", "spin": "1/2", "gen": 1,
                        "rep": {"SU3c": "1", "SU2L": "2"}, "charge": {"U1Y": 0}})
    p = tmp_path / "x.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    a = _anom(run_all(load_model(str(p))))
    assert not a["Witten(SU2L)"]["ok"]


def test_scotogenic():
    res = run_all(load_model(os.path.join(EX, "scotogenic.yaml")))
    assert all(a["ok"] for a in res["anomalies"])
    dec = res["declared"]
    assert all(t["ok"] for t in dec["terms"])
    assert dec["missing"] == [] and dec["undercount"] == [] and dec["overcount"] == []
    mult = {tuple(o["content"]): o["mult"] for o in res["allowed"]}
    assert mult[(("H", False), ("H", True), ("eta", False), ("eta", True))] == 2
    assert mult[(("H", False), ("H", False), ("eta", True), ("eta", True))] == 1  # lambda5
    # N L H (Dirac) forbidden by Z2; N N allowed
    assert (("H", False), ("L", False), ("N", False)) not in mult
    assert (("N", False), ("N", False)) in mult
    s = res["symmetries"]
    assert s["free"] - s["n_gauge_u1"] == 1            # only B (L broken by M_N)
    assert s["torsion"] == [2, 2]                      # dark parity and lepton parity


def test_scotogenic_bad_flags_errors():
    res = run_all(load_model(os.path.join(EX, "scotogenic_bad.yaml")))
    t = {x["coupling"]: x for x in res["declared"]["terms"]}
    assert t["Y_e"]["ok"] and t["lambda5"]["ok"]
    assert not t["y_nuD"]["ok"] and any("Z2" in r for r in t["y_nuD"]["reasons"])
    assert not t["bad_Y"]["ok"] and any("U1Y" in r for r in t["bad_Y"]["reasons"])
    assert not t["bad_c"]["ok"] and any("SU3c" in r for r in t["bad_c"]["reasons"])
    assert not t["bad_L"]["ok"] and any("Lorentz" in r for r in t["bad_L"]["reasons"])
    assert res["declared"]["missing"]                   # allowed terms are missing


def test_cli_exit_codes():
    py = [sys.executable, "-m", "hepmate"]
    cwd = os.path.join(os.path.dirname(__file__), "..")
    ok = subprocess.run(py + [os.path.join(EX, "scotogenic.yaml")], cwd=cwd, capture_output=True)
    bad = subprocess.run(py + [os.path.join(EX, "scotogenic_bad.yaml")], cwd=cwd, capture_output=True)
    assert ok.returncode == 0 and bad.returncode == 1
