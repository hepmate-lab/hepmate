"""General symmetry breaking, validated against two hand-made SARAH implementations."""
import os
import shutil
from pathlib import Path

import pytest
import yaml

from hepmate import load_model, run_all
from hepmate.compare import compare_models
from hepmate.ewsb import build_plan
from hepmate.sarah_gen import (render_model, render_spheno, particle_entries, write_model,
                                  model_name, bsm_states)

HERE = Path(__file__).resolve().parent
EX = HERE.parent / "examples"
REF = HERE / "data" / "reference"
SM_BASE = HERE / "data" / "sarah_sm"


@pytest.fixture(scope="module")
def darkbs():
    return load_model(str(EX / "darkbs.yaml"))


def _generate(model, tmp_path):
    shutil.copytree(SM_BASE, tmp_path / "Models" / "SM")
    write_model(model, sarah_dir=str(tmp_path))
    return tmp_path / "Models" / model_name(model)


# ------------------------------------------------------------- reference equivalence
@pytest.mark.parametrize("yml, ref", [("darkbs.yaml", "darkbs"), ("scotogenic.yaml", "scotogenic")])
def test_equivalent_to_reference(tmp_path, yml, ref):
    gen = _generate(load_model(str(EX / yml)), tmp_path)
    structural, info = compare_models(gen, REF / ref)
    assert structural == [], "\n".join(structural)


# ------------------------------------------------------------- consistency checks
def test_darkbs_checks(darkbs):
    res = run_all(darkbs)
    assert all(a["ok"] for a in res["anomalies"])
    names = {a["name"] for a in res["anomalies"]}
    assert "U1X·U1X·U1X" in names and "U1Y·U1Y·U1X" in names and "grav^2·U1X" in names
    assert all(t["ok"] for t in res["declared"]["terms"])
    missing = [tuple(o["content"]) for o in res["declared"]["missing"]]
    assert missing == [(("Chi", False), ("Chi", False), ("Phi", False))]     # allowed but not included


# ------------------------------------------------------------- symmetry-breaking plan
def test_darkbs_ewsb_lines(darkbs):
    t = render_model(darkbs)
    for line in [
        "{{VB, VWB[3], VBp}, {VP, VZ, VZp}, ZZ}",
        "{H0, {v, 1/Sqrt[2]}, {sigmaH, \\[ImaginaryI]/Sqrt[2]}, {phiH, 1/Sqrt[2]}}",
        "{phi, {vP, 1/Sqrt[2]}, {sigmaP, \\[ImaginaryI]/Sqrt[2]}, {phiP, 1/Sqrt[2]}}",
        "{{phiH, phiP}, {hh, ZH}}",
        "{{sigmaH, sigmaP}, {Ah, ZA}}",
        "{{{dL, d4}, {conj[dR], d5}}, {{DL, Vd}, {DR, Ud}}}",
        "{{{uL, u4}, {conj[uR], u5}}, {{UL, Vu}, {UR, Uu}}}",
        "{{{eL, e4}, {conj[eR], e5}}, {{EL, Ve}, {ER, Ue}}}",
        "{{vL, v4, v5}, {VL, UV}}",
        "Fv -> {VL, conj[VL]}",
        "Gauge[[4]] = {Bp, U[1], Uchi, gX, False, 1};",
        "FermionFields[[7]] = {lR, 1, {e5, v5}, 1/2, 2, 1, -2, 1};",
        "ScalarFields[[3]] = {Chi, 1, chi, 0, 1, 1, -1, -1};",
    ]:
        assert line in t, line
    assert "chi" not in t[t.index("DEFINITION[EWSB][VEVs]"):t.index("DEFINITION[EWSB][MatterSector]")]


def test_chi_splits_if_phi_chi_chi_is_added(tmp_path):
    d = yaml.safe_load(open(EX / "darkbs.yaml", encoding="utf-8"))
    d["lagrangian"].append({"coupling": "muCP", "fields": ["Phi", "Chi", "Chi"]})
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    m = load_model(str(p))
    assert ("chi", "0", "chiI", "chiR") in build_plan(m).vevs          # accidental U(1) of chi now broken
    st = {s["name"] for s in bsm_states(m)}
    assert {"chiR", "chiI"} <= st


def test_inert_doublet_without_lambda5_stays_complex(tmp_path):
    d = yaml.safe_load(open(EX / "scotogenic.yaml", encoding="utf-8"))
    d["lagrangian"] = [t for t in d["lagrangian"] if t["coupling"] != "lambda5"]
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    plan = build_plan(load_model(str(p)))
    assert all(v[0] != "et0" for v in plan.vevs)                       # eta-number unbroken: no split
    assert any(b.states == ["et0"] and b.kind == "complex" for b in plan.scalar_blocks)


def test_unpaired_dirac_fermion_is_reported(tmp_path):
    d = yaml.safe_load(open(EX / "darkbs.yaml", encoding="utf-8"))
    d["fields"] = [f for f in d["fields"] if f["name"] != "LR"]          # remove the partner of LL
    d["lagrangian"] = [t for t in d["lagrangian"] if "LR" not in t["fields"]]
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    with pytest.raises(ValueError, match="left and .* right Weyl"):
        build_plan(load_model(str(p)))


# ------------------------------------------------------------- particles and SPheno
def test_darkbs_particles(darkbs):
    e = particle_entries(darkbs)
    ew = "\n".join(e["EWSB"])
    assert "{hh, {Description -> \"Higgs\", PDG -> {25, 35}, PDG.IX -> {101000001, 101000002}}}" in ew
    assert "{Ah, {Description -> \"Pseudo-Scalar Higgs\", PDG -> {0, 0}, PDG.IX -> {0, 0}, " \
           "Mass -> {0, 0}, Width -> {0, 0}}}" in ew
    assert "{VZ, {Description -> \"Z-Boson\", Goldstone -> Ah[{1}]}}" in ew
    assert "{VZp, {Description -> \"Z'-Boson\", Goldstone -> Ah[{2}]}}" in ew and "{gZp," in ew
    assert "PDG -> {1, 3, 5, 7}" in ew and "PDG -> {12, 14, 16, 18, 20}" in ew
    assert "{chi, {" in ew and "PDG -> {50}" in ew
    assert {"hh", "Ah", "VZ", "Fd", "Fu", "Fe", "Fv"} <= e["override"]


def test_darkbs_spheno(darkbs):
    t = render_spheno(darkbs)
    assert ("MINPAR = {{1, LambdaInput}, {2, LamPInput}, {3, LamCInput}, {4, LamCPInput}, {5, LamHPInput}, "
            "{6, LamHCInput}, {10, mChi2Input}, {11, mQInput}, {12, mLInput}, {20, gXInput}, {21, MZpMass}};") in t
    assert "ParametersToSolveTadpoles = {mH2, mPhi2};" in t
    for line in ("{vP, MZpMass/(2*gX)}", "{g1X, 0}", "{gX1, 0}", "{lamQ, LHInput[lamQ]}", "{lamL, LHInput[lamL]}"):
        assert line in t, line
    assert "ListDecayParticles = {Fu, Fe, Fd, hh, VZp};" in t


def test_reference_input_file_matches_minpar(darkbs):
    """The reference LesHouches input can be used as is (--input): same MINPAR indices and blocks."""
    from hepmate import slha
    inp = slha.read(REF / "darkbs" / "LesHouches.in.DarkBS")
    t = render_spheno(darkbs)
    import re
    idx = {int(i) for i in re.findall(r"\{(\d+), \w+\}", t[t.index("MINPAR"):t.index("ParametersToSolve")])}
    assert idx == {k[0] for k in inp.blocks["MINPAR"]}
    assert "LAMQIN" in inp.blocks and "LAMLIN" in inp.blocks         # LesHouches -> LAMQ, LAML (+ IN)


def test_alpha_beta_and_extra_gauge_boson(darkbs):
    from hepmate.sarah_gen import parameter_entries
    pe = "\n".join(parameter_entries(darkbs)[0])
    assert "{\\[Alpha], {" in pe and "{\\[Beta], {" in pe and "ArcSin[Abs[ZH[1,2]]]" in pe
    ge = "\n".join(particle_entries(darkbs)["GaugeES"])
    assert "{VBp, {" in ge and "{gBp, {" in ge
    scoto = load_model(str(EX / "scotogenic.yaml"))                 # single Higgs: no alpha/beta, no Bp
    assert "Alpha" not in "\n".join(parameter_entries(scoto)[0])
    assert "Boson" not in "\n".join(particle_entries(scoto)["GaugeES"])


def test_output_names_avoid_fortran_mass_variables(darkbs):
    """Fortran is case-insensitive: OutputName mChi2 would clash with Mchi2 (mass^2 of chi)."""
    import re
    from hepmate.sarah_gen import parameter_entries, fortran_reserved
    reserved = fortran_reserved(darkbs)
    assert "mchi2" in reserved
    outs = re.findall(r"OutputName -> (\w+)", "\n".join(parameter_entries(darkbs)[0]))
    assert all(o.lower() not in reserved for o in outs)
    assert len({o.lower() for o in outs}) == len(outs)          # no duplicates either
    assert "mChi2P" in outs


# ------------------------------------------------------------- 3221: SU(2)_1 x SU(2)_2 -> SU(2)_L
def test_rdk_generator_matches_reference(tmp_path):
    import shutil
    from hepmate.compare import compare_models
    from hepmate.sarah_gen import write_model
    sarah = tmp_path / "SARAH"
    (sarah / "Models" / "SM").mkdir(parents=True)
    for f in (HERE / "data" / "sarah_sm").iterdir():
        shutil.copy2(f, sarah / "Models" / "SM" / f.name)
    m = load_model(str(HERE.parent / "examples" / "rdk.yaml"))
    rep = write_model(m, None, str(sarah))
    S, I = compare_models(rep["dir"], HERE / "data" / "reference" / "rdk", {"selfdual": True})
    assert S == [], S
    txt = (sarah / "Models" / "RDKHM" / "SPheno.m").read_text(encoding="utf-8")
    assert "AdditionalVariablesSPheno = {g2};" in txt
    par = (sarah / "Models" / "RDKHM" / "parameters.m").read_text(encoding="utf-8")
    assert "{g1," not in par and "DependenceSPheno -> gH1*gH2/Sqrt[gH1^2+gH2^2]" in par
    from hepmate.sarah_gen import dropped_base_entries
    assert dropped_base_entries(m)["particles_EWSB"] == {"Hp"}          # only Hpm is 'Charged Higgs'
    ew = "\n".join(particle_entries(m)["EWSB"])
    assert ew.count('"Charged Higgs"') == 1 and "Goldstone -> Hpm[{2}]" in ew and "Goldstone -> Ah[{2}]" in ew


def test_neutrino_merge_from_run_without_observables():
    from hepmate.steps import spheno as sp
    from hepmate import slha
    R = HERE / "data" / "reference" / "rdk"
    m = load_model(str(HERE.parent / "examples" / "rdk.yaml"))
    assert sp.neutrino_fix_needed(m, R / "LesHouches.in.RDK")
    assert not sp.neutrino_fix_needed(load_model(str(HERE.parent / "examples" / "scotogenic.yaml")),
                                      R / "LesHouches.in.RDK")
    out = sp.merge_neutrinos((R / "SPheno.spc.RDK_1").read_text(encoding="utf-8"), (R / "SPheno.spc.RDK_0").read_text(encoding="utf-8"),
                             {12, 14, 16, 18, 20, 63, 64})
    x = slha.parse(out)
    assert abs(x.masses()[18] - 1000.25228) < 1e-3 and abs(x.masses()[64] - 1200.21024) < 1e-3
    assert x.get("UVMIX", 5, 4) != 0 and "IMUVMIX" in x.blocks and "FLAVORKITLFV" in x.blocks


def test_heavy_w_ghost_output_names_do_not_clash():
    """SPheno coupling names use OutputNames; Fortran is case-insensitive:
    'gWppC' + 'VWp' = 'gWpp' + 'cVWp'. The conjugate ghost must be named differently."""
    m = load_model(str(HERE.parent / "examples" / "rdk.yaml"))
    ew = "\n".join(particle_entries(m)["EWSB"])
    assert 'OutputName -> "gWpm"' in ew and 'OutputName -> "gWppC"' not in ew


def test_reserved_description_is_structural(tmp_path):
    # SARAH identifies the Higgs bosons (and SM fermions, couplings...) by their Description:
    # "Charged mixed Higgs" instead of "Charged Higgs" makes SPheno uncompilable (BNT model)
    from hepmate.compare import reserved_description_changed
    gen = _generate(load_model(str(EX / "scotogenic.yaml")), tmp_path / "g")
    ref = tmp_path / "ref"
    shutil.copytree(REF / "scotogenic", ref)
    p = ref / "particles.m"
    p.chmod(p.stat().st_mode | 0o200)            # the copy keeps the mode of read-only reference files
    text = p.read_text(encoding="utf-8")
    assert '"Charged Higgs"' in text
    p.write_text(text.replace('"Charged Higgs"', '"Charged mixed Higgs"'), encoding="utf-8")
    structural, _ = compare_models(gen, ref)
    assert any("Description" in s and "Hp" in s for s in structural), structural
    assert not reserved_description_changed('"Fermion A"', '"Fermion B"')
