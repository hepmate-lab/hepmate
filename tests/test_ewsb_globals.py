"""EWSB plan with global symmetries broken by VEVs (beta test of 7 Dec 2026).

Two textbook models (the fixture of the beta test was a model of the user that is not published; replaced on
10 Dec 2026). The DFSZ axion model: a global U(1)_PQ broken by the VEVs of two doublets and a singlet, so the
scalars of H, chi and sigma must mix, the Goldstones are the first states of the mixed CP-odd and charged blocks,
and m_W fixes v^2 + vChi^2, not v^2. The singlet Majoron model: U(1)_L broken to lepton parity by a VEV of lepton
number 2, so (nu_L, Nc) mix.
"""
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

from hepmate import load_model, run_all
from hepmate.ewsb import build_plan, residual_globals
from hepmate.sarah_gen import (bsm_states, ew_vev_weights, model_name, render_model, render_spheno,
                               write_model, render_parameters, for_sarah)

HERE = Path(__file__).resolve().parent
DFSZ = HERE / "data" / "models" / "dfsz.yaml"
MAJ = HERE / "data" / "models" / "singlet_majoron.yaml"
SM_BASE = HERE / "data" / "sarah_sm"


@pytest.fixture(scope="module")
def ls():
    return load_model(str(DFSZ))


@pytest.fixture(scope="module")
def maj():
    return load_model(str(MAJ))


def test_checks_pass(ls, maj, tmp_path):
    for m, n in ((ls, 14), (maj, 10)):
        r = run_all(m)
        assert all(x["ok"] for x in r["anomalies"])
        terms = r["declared"]["terms"]
        assert len(terms) == n and all(t["ok"] for t in terms)
        assert r["declared"]["missing"] == []
    # without the Majorana Yukawa the completeness check misses Nc Nc sigma
    text = MAJ.read_text(encoding="utf-8").replace('  - {coupling: lambda_N, fields: ["Nc", "Nc", "sigma"], factor: "-1/2"}\n', "")
    (tmp_path / "m.yaml").write_text(text, encoding="utf-8")
    r = run_all(load_model(str(tmp_path / "m.yaml")))
    assert [sorted(n for n, _ in o["content"]) for o in r["declared"]["missing"]] == [["Nc", "Nc", "sigma"]]


def test_lepton_number_broken_to_parity(ls, maj):
    assert residual_globals(maj) == [("U1L", "Z", 2)]
    assert residual_globals(ls) == [("U1PQ", "Z", 1)]      # PQ broken completely


def test_mixing_blocks(ls, maj):
    p = build_plan(ls)
    blocks = {b.mass: b for b in p.scalar_blocks + p.fermion_blocks}
    assert blocks["hh"].states == ["hH", "hChi", "hSigma"] and blocks["hh"].matrix == "ZH"
    assert blocks["Ah"].states == ["aH", "aChi", "aSigma"] and blocks["Ah"].matrix == "ZA"
    assert blocks["Hpm"].states == ["conj[Hp]", "conj[Cp]"] and blocks["Hpm"].matrix == "ZP"
    assert len(p.scalar_blocks) == 3                       # nothing left unmixed
    assert p.goldstones == {"VZ": "Ah[{1}]", "VWp": "Hpm[{1}]"}
    p = build_plan(maj)
    blocks = {b.mass: b for b in p.scalar_blocks + p.fermion_blocks}
    assert blocks["hh"].states == ["hH", "hSigma"] and blocks["Ah"].states == ["aH", "aSigma"]
    assert blocks["VL"].states == ["vL", "conj[nR]"] and blocks["VL"].n == 6
    assert "{{vL, conj[nR]}, {VL, UV}}" in render_model(maj)


def test_pdg_codes(ls, maj):
    st = {s["name"]: s for s in bsm_states(ls)}
    assert st["hh"]["pdg"] == [25, 35, 45]                # not 37, the charged Higgs
    st = {s["name"]: s for s in bsm_states(maj)}
    # not 22, the photon (10 Dec 2026, the MASS block of SPheno wrote Fv_6 in its place)
    assert st["Fv"]["pdg"] == [12, 14, 16, 18, 20, 8000012]


def test_sm_blocks_with_more_states_never_take_the_codes_of_other_particles():
    from hepmate.sarah_gen import _extend_sm
    taken = {1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25, 35, 36, 37}
    for f in ("Fd", "Fu", "Fe", "Fv"):
        codes = _extend_sm(f, 9)
        assert codes[:3] == {"Fd": [1, 3, 5], "Fu": [2, 4, 6], "Fe": [11, 13, 15], "Fv": [12, 14, 16]}[f]
        assert len(set(codes)) == 9 and not set(codes[3:]) & taken


def test_electroweak_vev(ls, tmp_path):
    assert ew_vev_weights(ls) == [("v", 1), ("vChi", 1)]
    shutil.copytree(SM_BASE, tmp_path / "Models" / "SM")
    write_model(ls, sarah_dir=str(tmp_path))
    par = (tmp_path / "Models" / model_name(ls) / "parameters.m").read_text(encoding="utf-8")
    assert "Sqrt[4*Mass[VWp]^2/g2^2 - (vChi^2)]" in par
    assert "Sqrt[4*Mass[VWp]^2/(g2^2)]" not in par          # the SM entry is replaced
    sp = render_spheno(ls)
    # SARAH solves the VEV matching conditions for vSM and the inputs in them: one equation per VEV, as with TanBeta,
    # all with the inputs (the parameter vChi has no value yet when FirstGuess applies them)
    mc = sp.split("MatchingConditions")[1].split("};")[0]
    assert "{v, Sqrt[vSM^2 - (vChiInput^2)]}" in mc and "{vChi, vChiInput}" in mc
    assert "{9, vChiInput}" in sp and "{10, vSigmaInput}" in sp
    assert "ParametersToSolveTadpoles = {muH2, muchi2, musigma2};" in sp


def test_yukawas_through_the_doublet_that_gives_the_mass(ls):
    # type II: u through H (v), d and e through chi (vChi); m_f = Y v_i/Sqrt[2] = Y_SM vSM/Sqrt[2]
    sp = render_spheno(ls)
    assert "{Yu, YuSM*vSM/Sqrt[vSM^2 - (vChiInput^2)]}" in sp
    assert "{Yd, YdSM*vSM/vChiInput}" in sp and "{Ye, YeSM*vSM/vChiInput}" in sp


def test_triplet_weight():
    m = load_model(str(HERE / "data" / "models" / "triplet_vev.yaml"))
    assert ew_vev_weights(m) == [("v", 1), ("vT", 2)]


def test_unbroken_and_discrete(maj):
    import copy
    m = copy.deepcopy(maj)
    m.globals = [("U1L", "U1", 0), ("Z4", "Z", 4)]
    for f in m.fields.values():
        f.glob["Z4"] = 0
    m.fields["sigma"].glob["Z4"] = 2                       # Z4 broken to Z2 by <sigma>
    m.fields["Nc"].glob["Z4"] = 1
    assert residual_globals(m)[1] == ("Z4", "Z", 2)
    for f in m.fields.values():
        f.glob["U1L"] = 0
    m.fields["Nc"].glob["U1L"] = 1                         # no VEV carries it: unbroken
    assert residual_globals(m)[0] == ("U1L", "U1", 0)


def test_majoron_warning():
    """A spontaneously broken global U(1) leaves a massless Goldstone: SPheno often fails there (warned)."""
    from hepmate.sarah_gen import physical_goldstones, warnings
    assert physical_goldstones(load_model(str(DFSZ))) == 1                                       # the axion
    assert physical_goldstones(load_model(str(MAJ))) == 1                                        # the Majoron
    assert physical_goldstones(load_model(str(HERE / "data" / "models" / "ksvz.yaml"))) == 1      # the axion
    for m in ("scotogenic.yaml", "darkbs.yaml", "rdk.yaml"):
        assert physical_goldstones(load_model(str(HERE.parent / "examples" / m))) == 0, m
    assert physical_goldstones(load_model(str(HERE / "data" / "models" / "triplet_vev.yaml"))) == 0
    assert len(warnings(load_model(str(MAJ)))) == 1


def test_three_body_decays_need_their_two_body_decays(ls):
    """MakeSPheno[] stopped with ThreeBodyDecays::No2BodyDecay when a decays: list left out Fu (8 Dec 2026)."""
    import copy
    m = copy.deepcopy(ls)
    m.sarah["spheno"] = {"decays": ["hh", "Ah", "Hpm", "Fv"]}
    assert "ListDecayParticles3B = {};" in render_spheno(m)
    m.sarah["spheno"] = {"decays": ["Fe", "hh"]}
    assert 'ListDecayParticles3B = {{Fe, "Fe.f90"}};' in render_spheno(m)
    assert 'ListDecayParticles3B = {{Fu, "Fu.f90"}, {Fe, "Fe.f90"}, {Fd, "Fd.f90"}};' in render_spheno(ls)


def test_physical_pseudoscalars_and_charged_scalars_decay(ls, maj):
    """SARAH's HiggsBounds output needs the widths of the physical CP-odd and charged states (gTAh, gTHpm): without
    Ah in ListDecayParticles the singlet Majoron did not compile ("Function 'gtah' has no IMPLICIT type",
    10 Dec 2026). Models whose Ah and Hp are only Goldstones keep their list."""
    import re
    lst = lambda m: re.search(r"ListDecayParticles = \{([^}]*)\}", render_spheno(m)).group(1).split(", ")  # noqa: E731
    assert lst(maj)[-1] == "Ah" and "Hpm" not in lst(maj)
    assert lst(ls)[-2:] == ["Ah", "Hpm"]
    scoto = load_model(str(HERE.parent / "examples" / "scotogenic.yaml"))
    assert "Ah" not in lst(scoto) and "Hpm" not in lst(scoto)


def test_parameters_avoid_the_names_of_spheno(ls):
    """A coupling called kappa clashed with SPheno's function Kappa (module Mathematics): its OutputName changes."""
    from hepmate.sarah_gen import parameter_entries, spheno_names
    assert {"kappa", "pi", "li2", "b0"} <= spheno_names()
    text = str(parameter_entries(ls)[0])
    assert "OutputName -> kappaP" in text and "OutputName -> kappa," not in text


@pytest.mark.parametrize("path", sorted(str(p) for p in list((HERE.parent / "examples").glob("*.yaml"))
                                        + list((HERE / "data" / "models").glob("*.yaml"))))
def test_no_pdg_code_is_used_twice(path):
    try:
        m = load_model(path)
        states = bsm_states(m)
    except Exception:
        pytest.skip("not a model for SARAH")
    codes = [c for st in states for c in st["pdg"] if c]
    assert len(codes) == len(set(codes)), path
    sm = {st["name"]: st for st in states if st["kind"] == "sm"}
    bosons = {21, 22, 23, 24}
    assert not set(codes) & bosons, path
    for name, st in sm.items():
        assert not set(st["pdg"][st.get("show_from", 1):]) & (set(range(1, 7)) | set(range(11, 17))), path


def test_tan_beta_is_the_vev_of_the_up_quark_doublet_over_the_other():
    """11 Dec 2026: a type-I 2HDM with H1 declared first took TanBeta as v1/v2 and the top Yukawa as Y_t/cos(beta)."""
    m = load_model(str(HERE.parent / "examples" / "thdm_type1.yaml"))
    sp = render_spheno(for_sarah(m))
    mc = sp.split("MatchingConditions")[1].split("};")[0]
    # the VEV of the SM-like doublet (v2 in the YAML) is v for SARAH: its code for the SM uses v (vvSM)
    assert "{v, vSM*Sin[ArcTan[TanBetaInput]]}" in mc and "{v1, vSM*Cos[ArcTan[TanBetaInput]]}" in mc
    assert "OutputName -> vvSM" in render_parameters(for_sarah(m))
    assert "{Yu, YuSM/Sin[ArcTan[TanBetaInput]]}" in mc
    sp = render_spheno(for_sarah(load_model(str(HERE.parent / "examples" / "thdm_type2.yaml"))))
    mc = sp.split("MatchingConditions")[1].split("};")[0]
    assert "{Yu, YuSM*vSM/Sqrt[vSM^2 - (v1Input^2)]}" in mc and "{Yd, YdSM*vSM/v1Input}" in mc


def test_spheno_m_is_written_without_a_spheno_block(tmp_path):
    """11 Dec 2026: models without 'sarah.spheno' got no SPheno.m, and MakeSPheno[] wrote nothing."""
    rep = write_model(load_model(str(HERE.parent / "examples" / "singlet_dm.yaml")), tmp_path)
    assert (Path(rep["dir"]) / "SPheno.m").exists() and "no_spheno" not in rep
    # a model whose SPheno.m cannot be written goes on without it, with the reason (and no stale SPheno.m)
    import hepmate.sarah_gen as G

    def fail(model):
        raise ValueError("No field with a VEV: set sarah.spheno.tadpoles")
    old = G.render_spheno
    G.render_spheno = fail
    m = load_model(str(HERE.parent / "examples" / "singlet_dm.yaml"))
    m.sarah.pop("spheno", None)                          # no sarah.spheno block (the example has one for the input)
    try:
        rep = write_model(m, tmp_path, force=True)
    finally:
        G.render_spheno = old
    assert not (Path(rep["dir"]) / "SPheno.m").exists() and "VEV" in rep["no_spheno"]


def test_no_one_loop_decays_unless_asked():
    """11 Dec 2026: SARAH stopped on the real scalar of singlet_dm in the code of the one-loop decays, which HEPmate
    does not read."""
    path = str(HERE.parent / "examples" / "singlet_dm.yaml")
    assert "SA`AddOneLoopDecay = False;" in render_spheno(load_model(path))
    m = load_model(path)
    m.sarah["spheno"] = {"loop_decays": True}
    assert "AddOneLoopDecay" not in render_spheno(m)


def test_a_real_singlet_is_a_real_scalar_for_sarah():
    """11 Dec 2026: without RealScalars SARAH took the singlet of singlet_dm as complex, its mass as zero
    ("Vertex C[hh, conj[s], conj[s]] does not exist", then 0._dp=... in the two-loop code). As in SARAH's SSDM."""
    t = render_model(load_model(str(HERE.parent / "examples" / "singlet_dm.yaml")))
    assert "ScalarFields[[2]] = {S, 1, s, 0, 1, 1, -1};" in t and "RealScalars = {S};" in t


def test_coupling_names_are_unique_for_fortran():
    """11 Dec 2026: y_E -> yE clashed with the SM's Ye, and the Zee model's f with the F of SARAH's RGE routines
    (Fortran does not tell capitals from small letters). m533 had y and Y."""
    from hepmate.sarah_gen_util import cname
    ex = HERE.parent / "examples"
    m = load_model(str(ex / "vll.yaml"))
    assert cname(m, "Y_e") == "Ye" and cname(m, "y_E") == "yEP"
    assert cname(load_model(str(ex / "zee.yaml")), "f") == "fP"
    m = load_model(str(ex / "m533.yaml"))
    names = [cname(m, c) for c in ("y", "Y", "Yp")]
    assert len({n.lower() for n in names}) == 3 and names[0] == "y" and names[2] == "Yp"


def test_a_clashing_name_given_by_hand_is_an_error():
    m = load_model(str(HERE.parent / "examples" / "vll.yaml"))
    m.sarah.setdefault("couplings", {})["y_E"] = {"name": "YE"}
    with pytest.raises(ValueError, match="YE"):
        render_model(m)


def test_a_neutral_field_without_vev_that_mixes_with_the_higgs_needs_one():
    """12 Dec 2026: the Zee model in the Higgs basis, H2 without a VEV: SARAH wrote OneLoopTadpoleshh(0,vvSM,...),
    which does not compile. HEPmate stops before SARAH, with the way out; the example gives H2 a VEV set to zero."""
    m = load_model(str(HERE.parent / "examples" / "zee.yaml"))
    del m.fields["H2"].sarah["vev"]
    with pytest.raises(ValueError, match="H2.*m12sq"):
        render_model(m)
    m = load_model(str(HERE.parent / "examples" / "zee.yaml"))
    mc = render_spheno(m).split("MatchingConditions")[1].split("};")[0]
    # H1 is the SM-like doublet (its Yukawa is the SM's), although H2 couples to the up quarks too
    assert "{v, Sqrt[vSM^2 - (vH2Input^2)]}" in mc and "{vH2, vH2Input}" in mc
    assert "ParametersToSolveTadpoles = {m11sq, m12sq};" in render_spheno(m)


def test_sm_parts_that_mix_are_not_named_as_the_mass_states():
    """hh/Ah as names of the SM doublet's parts made SARAH take the gauge part Ah as the Goldstone of the Z and hang
    while writing SPheno (12 Dec 2026, type-II seesaw and B-L). Where the parts mix, SARAH sees phiH and sigmaH."""
    for name, other in (("seesaw_type2", "phiT"), ("bl_zprime", "phiR")):
        t = render_model(load_model(str(HERE.parent / "examples" / f"{name}.yaml")))
        assert "{H0, {v, 1/Sqrt[2]}, {sigmaH, \\[ImaginaryI]/Sqrt[2]}, {phiH, 1/Sqrt[2]}}" in t, name
        assert f"{{{{phiH, {other}}}, {{hh, ZH}}}}" in t, name
    # a single Higgs keeps SARAH's SM names
    t = render_model(load_model(str(HERE.parent / "examples" / "singlet_dm.yaml")))
    assert "{H0, {v, 1/Sqrt[2]}, {Ah, \\[ImaginaryI]/Sqrt[2]}, {hh, 1/Sqrt[2]}}" in t


def test_a_vev_set_to_zero_is_no_insertion_for_neutrino_masses():
    """The Zee example gives its second doublet a VEV set to 0 (Higgs basis): its neutrino masses stay at one loop."""
    from hepmate.neutrino import find_neutrino_mass_diagrams
    assert find_neutrino_mass_diagrams(load_model(str(HERE.parent / "examples" / "zee.yaml")))["min_loops"] == 1


def test_sarah_group_names_have_three_characters():
    """SARAH names the indices of a group by the first three letters of its name: BL made CheckModel last 24 minutes
    (12 Dec 2026). A name given by hand must have three; a default one is lengthened."""
    import pytest
    m = load_model(str(HERE.parent / "examples" / "bl_zprime.yaml"))
    assert "Gauge[[4]] = {Bp, U[1], BminusL, gBL, False};" in render_model(m)
    m.sarah["gauge"]["U1BL"]["name"] = "BL"
    with pytest.raises(ValueError, match="3"):
        render_model(m)


def test_a_singlet_scalar_never_gets_the_name_of_its_field_as_component(tmp_path):
    """14 Dec 2026: a real singlet S without 'components' got the component S, and SARAH's MakeCHep hung for an hour
    (Extract::psl1). The default is now s, as in examples/singlet_dm.yaml; S as component by hand is an error."""
    src = (HERE.parent / "examples" / "singlet_dm.yaml").read_text()
    assert "components: s}" in src
    y = tmp_path / "m.yaml"
    y.write_text(src.replace("sarah: {name: S, components: s}", "sarah: {name: S}"))
    assert "ScalarFields[[2]] = {S, 1, s, 0, 1, 1, -1};" in render_model(load_model(str(y)))
    y.write_text(src.replace("sarah: {name: S, components: s}", "sarah: {name: S, components: S}"))
    with pytest.raises(ValueError, match="MakeCHep"):
        render_model(load_model(str(y)))


def test_a_coloured_su2_singlet_gets_its_component_by_default(tmp_path):
    """14 Dec 2026: an agent had to add 'components' to the leptoquark S1; without them the generated model is now
    the same as examples/leptoquark_s1.yaml up to the name of the component (S1 -> s10: s1 is one of the names
    SARAH localizes while it computes the vertices, 15 Dec 2026)."""
    src = (HERE.parent / "examples" / "leptoquark_s1.yaml").read_text()
    y = tmp_path / "m.yaml"
    y.write_text(src.replace("sarah: {name: S1, components: s1lq}", "sarah: {name: S1}"))
    got = render_model(load_model(str(y)))
    assert "ScalarFields[[2]] = {S1, 1, s10," in got
    assert got == render_model(load_model(str(HERE.parent / "examples" / "leptoquark_s1.yaml"))).replace("s1lq", "s10")


def test_names_sarah_localises_are_refused(tmp_path):
    """15 Dec 2026: with the component s1, SARAH's MakeVertexListFun (Block[{s1, ..., s6, ...}]) gave the leptoquark
    no vertex, and SPheno had no coupling of it."""
    from hepmate.sarah_gen import write_model, block_local_names
    from hepmate import limitations as L
    src = (HERE.parent / "examples" / "leptoquark_s1.yaml").read_text()
    y = tmp_path / "m.yaml"
    y.write_text(src.replace("components: s1lq", "components: s1"))
    m = load_model(str(y))
    assert block_local_names(m) == ["s1"]
    with pytest.raises(ValueError, match="MakeVertexList"):
        write_model(m, outdir=tmp_path / "out")
    assert ("sarah.block_names", "s1") in L.for_model(m)
    assert block_local_names(load_model(str(HERE.parent / "examples" / "leptoquark_s1.yaml"))) == []


def test_sm_parts_that_do_not_mix_are_called_hh_and_ah():
    """17 Dec 2026: an agent called the parts of the Higgs doublet phiH and sigmaH in a model where they do not mix
    (a vector-like lepton); particles.m defines hh and Ah only, SARAH stopped with MissingParticle {sigmaH, phiH}
    and SPheno was not written. Such parts are renamed hh and Ah."""
    m = load_model(str(HERE.parent / "examples" / "vll.yaml"))
    h = next(f for f in m.fields.values() if f.sarah.get("vev"))
    h.sarah["vev"] = dict(h.sarah["vev"], re="phiH", im="sigmaH")
    t = render_model(m)
    assert "{H0, {v, 1/Sqrt[2]}, {Ah, \\[ImaginaryI]/Sqrt[2]}, {hh, 1/Sqrt[2]}}" in t
    assert "phiH" not in t and "sigmaH" not in t


def test_a_coupling_called_lambda_is_renamed_for_sarah(tmp_path):
    """17 Dec 2026: an agent called the Higgs quartic lambda; SARAH's Boundaries_<Model>.f90 has a variable of that
    name and SPheno did not compile ("Symbol 'lambda' conflicts with symbol from module 'model_data_...'"). The
    SARAH name and the OutputName change; the YAML keeps lambda."""
    import re
    from hepmate.sarah_gen import render_parameters
    text = (HERE.parent / "examples" / "vll.yaml").read_text(encoding="utf-8")
    assert re.search(r"\blambda_H\b", text)
    (tmp_path / "m.yaml").write_text(re.sub(r"\blambda_H\b", "lambda", text), encoding="utf-8")
    m = load_model(str(tmp_path / "m.yaml"))
    mod, par = render_model(m), render_parameters(m)
    assert "lambdaP" in mod and not re.search(r"\blambda\b", mod)
    assert "{lambdaP," in par and not re.search(r"OutputName -> lambda\b", par)


# ---- opposite charges under a residual symmetry (25 Dec 2026) ----
def _sm_plus(glob, new, terms, lepton=0, first=False):
    """The SM of examples/scotogenic.yaml plus ``new`` fields and ``terms``, with the global symmetry ``glob``."""
    import yaml
    from hepmate.spec import model_from_dict
    d = yaml.safe_load((HERE.parent / "examples" / "scotogenic.yaml").read_text(encoding="utf-8"))
    sm = [{k: v for k, v in f.items() if k != "global"} for f in d["fields"]
          if f["name"] in ("Q", "uc", "dc", "L", "ec", "H")]
    for f in sm:
        if lepton and f["name"] in ("L", "ec"):
            f["global"] = {glob["name"]: lepton if f["name"] == "L" else -lepton}
    names = {f["name"] for f in sm}
    lag = [t for t in d["lagrangian"] if {str(x).rstrip("*") for x in t["fields"]} <= names]
    return model_from_dict({"name": "Test", "gauge": d["gauge"], "electric": d["electric"], "global": [glob],
                            "fields": new + sm if first else sm + new,
                            "lagrangian": lag + [{"coupling": c, "fields": f} for c, f in terms],
                            "sarah": {"model_name": "Test"}})


def _weyl(name, comps, charge, gen, doublet=0):
    f = {"name": name, "spin": "1/2", "gen": gen, "global": charge, "sarah": {"name": name + "x", "components": comps}}
    return {**f, "rep": {"SU2L": "2"}, "charge": {"U1Y": f"{doublet}/2"}} if doublet else f


DARK = {"name": "D", "kind": "U1"}
LEP = {"name": "Lep", "kind": "U1"}


@pytest.mark.parametrize("gen", [1, 2])
def test_neutral_states_of_a_vector_like_doublet_are_a_dirac_fermion(gen):
    """They were two blocks {x0L} and {conj[x0R]}, without the mass term M Xc X that joins them."""
    m = _sm_plus(DARK, [_weyl("X", "{x0L, xmL}", {"D": 1}, gen, -1),
                        _weyl("Xc", "{conj[xmR], conj[x0R]}", {"D": -1}, gen, 1)], [("M_X", ["Xc", "X"])])
    b = next(b for b in build_plan(m).fermion_blocks if "x0L" in b.left)
    assert (b.kind, b.right, b.n, b.Q) == ("dirac", ["conj[x0R]"], gen, 0)
    t = render_model(m)
    st = {s["dirac"]: s for s in bsm_states(m) if s["kind"] == "fermion"}
    assert set(st) == {"FXx0", "FXx1"} and st["FXx0"]["charge"] == 0 and st["FXx1"]["charge"] == -1
    assert not set(st["FXx0"]["pdg"]) & set(st["FXx1"]["pdg"])
    if gen == 1:                                          # as every lone state of a vector-like pair: no 1x1 matrices
        assert "FXx0 -> {x0L, x0R}" in t and "FXx1 -> {xmL, xmR}" in t
    else:
        assert "{{{x0L}, {conj[x0R]}}, {{XXL0, ZXX0}, {XXR0, UXX0}}}" in t and "FXx0 -> {XXL0, conj[XXR0]}" in t
    assert "FXx0" in render_spheno(m)


def test_neutral_states_with_the_dark_symmetry_of_a_vev():
    """The same when the charge is what a VEV leaves of a global U(1): Z_8, with charges 3 and 5 = -3."""
    s = {"name": "s", "spin": 0, "global": {"D": 8},
         "sarah": {"name": "sx", "components": "s0", "vev": {"neutral": "s0", "name": "vs", "re": "hs", "im": "as"}}}
    m = _sm_plus(DARK, [s, _weyl("X", "x0L", {"D": 3}, 2), _weyl("Xc", "conj[x0R]", {"D": -3}, 2),
                        _weyl("N", "n0", {"D": 4}, 1)],
                 [("mu_s2", ["s*", "s"]), ("M_X", ["Xc", "X"]), ("y_N", ["s*", "N", "N"])])
    bl = {b.fields[0]: b for b in build_plan(m).fermion_blocks}
    assert bl["X"].kind == "dirac" and bl["X"].left == ["x0L"] and bl["X"].right == ["conj[x0R]"]
    assert bl["N"].kind == "majorana"                     # charge 4 of Z_8 is its own opposite: <s> gives N a Majorana mass


@pytest.mark.parametrize("first", [False, True])
def test_dirac_neutrinos_with_conserved_lepton_number(first):
    m = _sm_plus(LEP, [_weyl("Nc", "conj[nR]", {"Lep": -1}, 3)], [("Y_nu", ["Nc", "L", "H"])], lepton=1, first=first)
    t = render_model(m)
    assert "{{{vL}, {conj[nR]}}, {{VL, Vv}, {VR, Uv}}}" in t and "Fv -> {VL, conj[VR]}" in t


def test_unequal_numbers_of_neutral_states_are_one_majorana_block():
    """Inverse seesaw with lepton number conserved: three massless neutrinos and three heavy Dirac pairs. The two sides
    (6 + 3 states) cannot form a Dirac block, and apart they had no mass term."""
    m = _sm_plus(LEP, [_weyl("Nc", "conj[nR]", {"Lep": -1}, 3), _weyl("S", "sL", {"Lep": 1}, 3)],
                 [("Y_nu", ["Nc", "L", "H"]), ("M_R", ["Nc", "S"])], lepton=1)
    p = build_plan(m)
    b = next(b for b in p.fermion_blocks if b.dirac == "Fv")
    assert b.kind == "majorana" and b.states == ["vL", "conj[nR]", "sL"] and b.n == 9
    assert any("6 + 3 neutral states" in n and "3 massless" in n for n in p.notes)


def _z8_scalars(qb):
    s = {"name": "s", "spin": 0, "global": {"D": 8},
         "sarah": {"name": "sx", "components": "s0", "vev": {"neutral": "s0", "name": "vs", "re": "hs", "im": "as"}}}
    sc = lambda n, q: {"name": n, "spin": 0, "global": {"D": q}, "sarah": {"name": n + "x", "components": n + "0"}}  # noqa: E731
    b = "b" if qb == -6 else "b*"
    c = "b*" if qb == -6 else "b"
    return _sm_plus(DARK, [s, sc("a", -2), sc("b", qb), sc("q", 4)],
                    [("mu_s2", ["s*", "s"]), ("Ma2", ["a*", "a"]), ("Mb2", ["b*", "b"]), ("Mq2", ["q*", "q"]),
                     ("mu_s", ["s", "a", b]), ("lab", ["a", "a", "a", c]), ("muq", ["s*", "q", "q"])])


@pytest.mark.parametrize("qb,states", [(6, ["a0", "b0"]), (-6, ["a0", "conj[b0]"])])
def test_scalars_with_opposite_charges_mix(qb, states):
    """<s> a b mixes a (charge 6 of the residual Z_8) with b* (b has charge 2): they were two separate states, and only
    writing the model with b* in the place of b gave the mixing."""
    p = build_plan(_z8_scalars(qb))
    assert [b.states for b in p.scalar_blocks if b.kind == "complex" and b.n == 2] == [states]
    # the charge N/2 is its own opposite: <s>* q^2 splits the two real parts of q
    assert ("q0", "0", "q0I", "q0R") in p.vevs


# ---- a lone Majorana state has no 1x1 mixing matrix (25 Dec 2026) ----
@pytest.mark.parametrize("comp,state", [("conj[nR]", "nR"), ("n0", "n0")])
def test_lone_majorana_state_has_no_matrix(comp, state):
    """One generation of a singlet N that mixes with nothing: with a 1x1 matrix the SPheno code of SARAH did not compile
    ("Rank mismatch in argument 'mxn' (rank-1 and scalar)"). Written as conj[nR], SARAH gets it as nR."""
    z2 = {"name": "Z2", "kind": "Z", "n": 2}
    lone = lambda gen=1, **o: (lambda f: _sm_plus(z2, [{**f, "sarah": {**f["sarah"], **o}}],  # noqa: E731
                                                  [("M_N", ["N", "N"])]))(_weyl("N", comp, {"Z2": 1}, gen))
    m = lone()
    t = render_model(m)
    assert f"XNx -> {{{state}, conj[{state}]}}" in t and "ZNX" not in t and f"{{Nx, 1, {state}, 0" in t
    assert m.fields["N"].sarah["components"] == comp                     # only SARAH's copy of the model changes
    assert next(s for s in bsm_states(m) if s.get("dirac") == "XNx")["pdg"] == [1012]
    assert "XNx" in render_spheno(m)
    for other in (lone(gen=2), lone(unmixed=False)):                     # several states, or the option: with the matrix
        assert f"{{{{{comp}}}, {{NX0, ZNX}}}}" in render_model(other)


def test_lone_dirac_state_does_not_depend_on_the_order_of_the_fields():
    m = _sm_plus(DARK, [_weyl("Xc", "conj[x0R]", {"D": -1}, 1), _weyl("X", "x0L", {"D": 1}, 1)], [("M_X", ["Xc", "X"])])
    assert "-> {x0L, x0R}" in render_model(m)
