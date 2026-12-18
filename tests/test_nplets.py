"""SU(2) multiplets of dimension >= 4 and explicit contractions (DM7: real scalar 7-plet)."""
import re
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
REF = HERE / "data" / "reference" / "dm7"
PHI4 = [("phi", False)] * 4


@pytest.fixture(scope="module")
def dm7():
    return load_model(str(EX / "dm7.yaml"))


def test_tensor_matches_reference_phases(dm7):
    info = nplet_info(dm7, dm7.fields["phi"])
    assert info["entries"] == ["phi3", "phi2", "phi1", "phi0", "conj[phi1]", "conj[phi2]", "conj[phi3]"]
    # same phases and normalisations as the reference DM7.m (sep1)
    assert info["coef"] == [1j, 1j, 1j, -1j, -1j, 1j, -1j]
    code = "\n".join(info["code"])
    assert "-I phi0/Sqrt[20]" in code and "I phi2/Sqrt[6]" in code and "-I conj[phi3]}" in code
    assert ct.check_multiplets(dm7) == []


def test_number_of_quartic_invariants(dm7):
    res = run_all(dm7)
    mult = {tuple(o["content"]): o["mult"] for o in res["allowed"]}
    assert mult[(("phi", False),) * 4] == 2
    assert res["declared"]["contractions"] == []


def test_reference_second_quartic_is_not_independent(dm7):
    rng = np.random.default_rng(0)
    s = [ct._random_values(dm7, rng) for _ in range(5)]
    a = np.array([ct.evaluate(dm7, PHI4, ct.parse("12^6 34^6"), x) for x in s])
    b = np.array([ct.evaluate(dm7, PHI4, ct.parse("12^5 32 34^5 14"), x) for x in s])
    assert np.allclose(b / a, 0.5)              # J = 1 part of (phi phi) vanishes for one field
    probs = ct.check_terms(dm7, [("l1", PHI4, ct.parse("12^6 34^6")), ("l2", PHI4, ct.parse("12^5 32 34^5 14"))])
    assert probs == ["linearly dependent contractions: l1, l2"]
    assert [ct.fmt(x) for x in ct.auto_basis(dm7, PHI4, 2)] == ["12^6 34^6", "12^4 13^2 24^2 34^4"]


def test_contraction_errors(dm7):
    with pytest.raises(ValueError, match="índices"):
        ct.validate(dm7, PHI4, ct.parse("12^6 34^5"))
    with pytest.raises(ValueError, match="no entiendo"):
        ct.parse("1-2")
    hh = [("H", True), ("H", False), ("phi", False), ("phi", False)]
    assert ct.check_terms(dm7, [("x", hh, ct.parse("12 34^6"))]) == []


def test_generated_model_file(dm7):
    text = render_model(dm7)
    assert "ScalarFields[[2]] = {phi, 1, tensorPhi, 0, 7, 1};" in text
    assert "RealScalars = {phi0};" in text
    assert "{phi0, {0, 0}, {0, 0}, {phiR, 1}}" in text
    assert "{{HR, phiR}, {hh, ZH}}" in text and "{{conj[Hp], conj[phi1]}, {Hpm, ZP}}" in text
    assert re.search(r"contLambdaCurlyPhi1 = (epsTensor\[lef\d\w?, lef\d\w?\] ?){12};", text)
    assert "(1/24) \\[Lambda]\\[CurlyPhi]2 phi.phi.phi.phi contLambdaCurlyPhi2" in text


def test_dependent_contractions_stop_the_generator(tmp_path):
    y = (EX / "dm7.yaml").read_text(encoding="utf-8").replace("12^4 13^2 24^2 34^4", "12^5 32 34^5 14")
    (tmp_path / "bad.yaml").write_text(y, encoding="utf-8")
    with pytest.raises(ValueError, match="dependent"):
        render_model(load_model(str(tmp_path / "bad.yaml")))


def test_dark_matter_candidate(dm7):
    from hepmate.analysis import residual_symmetries
    sec = residual_symmetries(dm7)["sectors"]
    assert any("phi0 → phiR" in c[0] for s in sec for c in s["candidates"])


def test_compare_with_reference(dm7, tmp_path):
    shutil.copytree(HERE / "data" / "sarah_sm", tmp_path / "Models" / "SM")
    write_model(dm7, sarah_dir=str(tmp_path))
    S, I = compare_models(tmp_path / "Models" / model_name(dm7), REF, model=dm7)
    # the reference's two quartics multiply the same invariant; ours uses an independent one
    assert any("multiplica el mismo invariante" in x and "factor 0.5" in x for x in S)
    assert any("\\[CurlyPhi]2: distinta de la de la referencia" in x for x in S)
    # tensor name, zero VEV parts, Ah[{1}] and unused EWSB entries are not structural
    assert not any("ScalarFields" in x or "VEVs" in x or "Goldstone" in x or "falta phi" in x for x in S)
    # remaining: PDG / ElectricCharge sign conventions of the charged states
    rest = [x for x in S if "invariante" not in x and "Contracción" not in x]
    assert all(re.search(r"(PDG|ElectricCharge) referencia", x) for x in rest), rest


# ------------------------------------------------------------- tree-level validation in SARAH
def _fake_sarah(dm7, tweak=None):
    """MCVAL lines as SARAH would print them if everything agrees (quartics times i)."""
    from hepmate.validate import probes
    out = []
    for label, _, p in probes(dm7):
        v = p["value"]
        if p["kind"] == "mass":
            s = f"{{{{{v.real!r}}}}}"
        elif p["kind"] == "abs":
            s = f"0. + {v!r}*I"
        else:
            w = 1j * v
            s = f"{w.real!r} + {w.imag!r}*I"
        if tweak:
            s = tweak(label, s)
        out.append(f"MCVAL {label} := {s}")
    return "\n".join(out)


def test_validation_agrees(dm7):
    from hepmate.validate import compare, mathematica_code
    code = mathematica_code(dm7)
    assert "RXi[_] -> 1" in code and "TreeMass[phi3, EWSB]" in code and "MassMatrix[Hpm]" in code and "Vertex[{conj[phi3], phi2, VWp}][[2, 1]]" in code
    assert "D[Vertex[{phi3, conj[phi3], phi2, conj[phi2]}][[2, 1]], \\[Lambda]\\[CurlyPhi]2]" in code
    rows, notes = compare(dm7, _fake_sarah(dm7))
    assert len(rows) == 15 and all(r[3] == "ok" for r in rows), rows
    assert notes and "i of a vertex" in notes[0]


def test_validation_detects_problems(dm7):
    from hepmate.validate import compare, probes

    def double_w(label, s):                      # e.g. a kinetic term twice too large
        return s.replace("*I", "*2*I") if label.startswith("W ") else s
    rows, _ = compare(dm7, _fake_sarah(dm7, double_w))
    assert [r[0] for r in rows if r[3] == "x"] == ["W phi3-phi2"]

    def flip_portal(label, s):
        if label.startswith("mass"):
            p = next(p for l, _, p in probes(dm7) if l == label)
            return f"{{{{{p['alt']!r}}}}}"
        return s
    rows, _ = compare(dm7, _fake_sarah(dm7, flip_portal))
    assert {r[3] for r in rows if r[0].startswith("mass")} == {"portal sign"}

    def one_quartic(label, s):
        return "0. + 0.5*I" if label == "quartic phi3 phi2 d/dLambdaCurlyPhi2" else s
    rows, _ = compare(dm7, _fake_sarah(dm7, one_quartic))
    assert any(r[3] == "x" for r in rows if r[0].startswith("quartic"))
    rows, _ = compare(dm7, "MCVAL mass phi3 := Null")
    assert rows[0][3] == "?"


def test_validate_stage_in_script(dm7):
    from hepmate.steps.sarah_run import script_text
    from hepmate.validate import mathematica_code
    t = script_text("/x/SARAH", "DM7HM", ["check", "validate"], {"validate": mathematica_code(dm7)})
    assert t.index("CheckModel[]") < t.index("HEPMATE_STAGE validate") < t.index("MCVAL mass phi3")
    with pytest.raises(ValueError, match="necesita el modelo"):
        script_text("/x/SARAH", "DM7HM", ["validate"])
