"""533 model: triplets as SARAH adjoint matrices, a fermion 5-plet, and an explicit
contraction in the Sigma Delta chi Yukawa."""
import shutil
from pathlib import Path

import numpy as np
import pytest

from hepmate import load_model, run_all
from hepmate import contractions as ct
from hepmate.compare import compare_models
from hepmate.sarah_gen import write_model, model_name, render_model
from hepmate.sarah_gen_util import nplet_info

HERE = Path(__file__).resolve().parent
EX = HERE.parent / "examples"
REF = HERE / "data" / "reference" / "m533"


@pytest.fixture(scope="module")
def m():
    return load_model(str(EX / "m533.yaml"))


def test_triplet_as_adjoint_matrix(m):
    info = nplet_info(m, m.fields["DeltaS"])
    assert info["kind"] == "adj" and info["types"] == ["u", "d"]
    assert info["row"] == "{{deltapp/Sqrt[2], deltappp}, {deltap, -deltapp/Sqrt[2]}}"
    assert [str(q) for q in info["charges"]] == ["3", "2", "1"]
    assert nplet_info(m, m.fields["SigmaR"])["row"] == "{{sigmaRmm/Sqrt[2], sigmaRm}, {sigmaRmmm, -sigmaRmm/Sqrt[2]}}"


def test_checks(m):
    res = run_all(m)
    assert all(a["ok"] for a in res["anomalies"])
    assert res["declared"]["contractions"] == []
    under = {tuple(n for n, _ in k): (n, mult) for k, n, mult in res["declared"]["undercount"]}
    assert len(under) == 3                           # (D*D)^2, H*H D*D, Phi*Phi D*D: 1 of 2 each


def test_yukawa_contraction(m):
    f = [("SigmaR", False), ("DeltaS", False), ("Chi", False)]
    assert ct.check_terms(m, [("Y", f, ct.parse("13^2 23^2"))]) == []
    # the reference: Delta[lef1, lef3] Delta[lef2b, lef3b] epsTensor[lef3c, lef1b] epsTensor[lef2, lef3d]
    pairs = ct.parse_sarah_expr("Delta[lef1,lef3] Delta[lef2b,lef3b] epsTensor[lef3c,lef1b] epsTensor[lef2, lef3d]")
    rng = np.random.default_rng(0)
    x = ct._random_values(m, rng)
    u = ct._random_su2(rng)
    assert abs(ct.evaluate_pairs(m, f, pairs, x) - ct.evaluate_pairs(m, f, pairs, x, u)) > 1e-6
    # swapping Delta <-> epsTensor on the first and third pairs makes it invariant
    good = ct.parse_sarah_expr("epsTensor[lef1,lef3] Delta[lef2b,lef3b] Delta[lef3c,lef1b] epsTensor[lef2, lef3d]")
    assert abs(ct.evaluate_pairs(m, f, good, x) - ct.evaluate_pairs(m, f, good, x, u)) < 1e-10


def test_generated_file(m):
    t = render_model(m)
    # Y is YP2 for SARAH: y and Y are the same variable in Fortran (11 Dec 2026)
    assert "contYP2 = epsTensor[lef2, lef3] Delta[lef2b, lef3b] epsTensor[lef1, lef3c] Delta[lef1b, lef3d];" in t
    assert "(-1) YP2 DeltaS.SigmaR.Chi contYP2" in t
    assert "FermionFields[[8]] = {Chi, 1, tensorChi, 0, 5, 1};" in t
    assert "{{{sigmaRmm}, {sigmaLpp}}, {{SIGMARL2, ZSIGMAR2}, {SIGMARR2, USIGMAR2}}}" in t
    assert "FSigmaR3 -> {SIGMARL3, conj[SIGMARR3]}" in t


def test_compare_with_reference(m, tmp_path):
    shutil.copytree(HERE / "data" / "sarah_sm", tmp_path / "Models" / "SM")
    write_model(m, sarah_dir=str(tmp_path))
    S, _ = compare_models(tmp_path / "Models" / model_name(m), REF, model=m)
    assert any("Contracción de Y en la referencia: no es invariante SU(2)" in x for x in S)
    assert any("yp" in x and "no es invariante Lorentz" in x for x in S)
    assert any("Yp" in x and "no es invariante Lorentz" in x for x in S)
