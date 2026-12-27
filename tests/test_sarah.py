import os
import shutil
import tempfile
from pathlib import Path

import pytest
import yaml

from hepmate import load_model
from hepmate.groups import parse_rep
from hepmate.sarah_gen import (render_model, render_parameters, render_particles,
                                  sarah_rep, merge_list, write_model, _scan_close)
from hepmate.steps.sarah_run import script_text, run_sarah

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
SCOTO = os.path.join(EX, "scotogenic.yaml")


@pytest.fixture(scope="module")
def model():
    return load_model(SCOTO)


def balanced(text):
    start = text.index("{")
    # walk through all the top-level lists
    pos = 0
    while True:
        try:
            i = text.index("{", pos)
        except ValueError:
            return True
        pos = _scan_close(text, i) + 1


def test_model_file_structure(model):
    t = render_model(model)
    for line in [
        'Model`Name = "ScotogenicHM";',
        "Global[[1]] = {Z[2], Z2};",
        "Gauge[[1]] = {B, U[1], hypercharge, g1, False, 1};",
        "Gauge[[2]] = {WB, SU[2], left, g2, True, 1};",
        "Gauge[[3]] = {G, SU[3], color, g3, False, 1};",
        "FermionFields[[1]] = {q, 3, {uL, dL}, 1/6, 2, 3, 1};",
        "FermionFields[[2]] = {u, 3, conj[uR], -2/3, 1, -3, 1};",
        "FermionFields[[6]] = {n, 3, conj[nR], 0, 1, 1, -1};",
        "ScalarFields[[1]] = {H, 1, {Hp, H0}, 1/2, 2, 1, 1};",
        "ScalarFields[[2]] = {Et, 1, {etp, et0}, 1/2, 2, 1, -1};",
        "NameOfStates = {GaugeES, EWSB};",
        "{{vL}, {VL, Vv}}",
        "{{conj[nR]}, {X0, ZX}}",
    ]:
        assert line in t, line
    assert balanced(t)


def test_lagrangian_terms(model):
    t = render_model(model)
    hc = t[t.index("LagHC ="):t.index("LagNoHC =")]
    nohc = t[t.index("LagNoHC ="):t.index("(* ---- Electroweak")]
    # terms with a distinct conjugate go to LagHC (AddHC->True)
    assert "(1/2) lambda5 conj[H].Et.conj[H].Et" in hc
    # scalars first, fermions after; signs as in the reference implementation
    assert "(-1) Yn Et.n.l" in hc and "(-1/2) Mn n.n" in hc
    assert "(-1) Ye conj[H].e.l" in hc and "(-1) Yu H.u.q" in hc and "(-1) Yd conj[H].d.q" in hc
    # the field order fixes the pairing: (H†H)(η†η) vs (H†η)(η†H)
    assert "lambda3 conj[H].H.conj[Et].Et" in nohc
    assert "lambda4 conj[H].Et.conj[Et].H" in nohc
    assert "(1/2) lambda1 conj[H].H.conj[H].H" in nohc
    assert "lambda5" not in nohc


def test_vevs_inert_and_sm(model):
    t = render_model(model)
    assert "{H0, {v, 1/Sqrt[2]}, {Ah, \\[ImaginaryI]/Sqrt[2]}, {hh, 1/Sqrt[2]}}" in t
    assert "{et0, {0, 0}, {etI, \\[ImaginaryI]/Sqrt[2]}, {etR, 1/Sqrt[2]}}" in t


def test_other_files(model):
    p, q = render_parameters(model), render_particles(model)
    assert "{Yn, {" in p and "LesHouches -> YN" in p and "{lambda5, {" in p
    assert "LaTeX -> \"m_\\\\eta^2\"" in p            # escaped backslash
    assert all(ord(c) < 128 for c in p + q)             # ASCII only
    assert '{et0, {PDG -> {0}, Width -> 0, Mass -> Automatic, LaTeX -> "et0", OutputName -> "et0"}}' in q
    assert "{etR, {" in q and "ElectricCharge -> 1" in q
    chi = [ln for ln in q.splitlines() if ln.strip().startswith("{Chi,")][0]
    assert "PDG -> {1012, 1014, 1016}" in chi and "Mass -> LesHouches" in chi and 'OutputName -> "N"' in chi
    x0 = [ln for ln in q.splitlines() if ln.strip().startswith("{X0,")][0]
    assert "PDG" not in x0                              # intermediate Weyl state: no PDG/mass here
    assert balanced(p) and balanced(q)


def test_reserved_symbol_rejected(tmp_path):
    d = yaml.safe_load(open(SCOTO, encoding="utf-8"))
    for f in d["fields"]:
        if f["name"] == "N":
            f["sarah"].pop("name")                       # N is a Mathematica symbol
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    with pytest.raises(ValueError, match="reservado"):
        render_model(load_model(str(p)))


def test_sarah_rep_convention():
    assert sarah_rep(parse_rep("3", 3), 3) == "3"
    assert sarah_rep(parse_rep("3b", 3), 3) == "-3"
    assert sarah_rep(parse_rep("6b", 3), 3) == "-6"
    assert sarah_rep(parse_rep("8", 3), 3) == "8"
    assert sarah_rep(parse_rep("2", 2), 2) == "2"
    assert sarah_rep(parse_rep("5b", 5), 5) == "-5"
    assert sarah_rep(parse_rep("[0,1,0,0]", 5), 5) == "{0, 1, 0, 0}"   # 10: ambiguous -> Dynkin


BASE = '''(* base list {with braces} in a comment *)
ParticleDefinitions[GaugeES] = {
  {H0, {LaTeX -> "H^0"}},
  {Hp, {LaTeX -> "H^{+}"}}
};
ParticleDefinitions[EWSB] = {
  {hh, {Description -> "Higgs", PDG -> {25}}},
  {VZ, {Description -> "Z-Boson", Goldstone -> Ah}}
};
'''


def test_merge_list():
    new = ['  {hh, {Description -> "duplicado"}}', '  {etR, {PDG -> {1001}}}']
    out, skipped = merge_list(BASE, "ParticleDefinitions[EWSB]", new)
    assert skipped == ["hh"]
    assert "{etR, {PDG -> {1001}}}" in out and "duplicado" not in out
    assert out.index("etR") > out.index("VZ")
    assert out.count("ParticleDefinitions[GaugeES]") == 1 and balanced(out)
    # the GaugeES section is left untouched
    assert out[:out.index("ParticleDefinitions[EWSB]")] == BASE[:BASE.index("ParticleDefinitions[EWSB]")]


def test_write_model_merges_with_sm(tmp_path, model):
    sm = tmp_path / "Models" / "SM"
    sm.mkdir(parents=True)
    (sm / "particles.m").write_text(BASE, encoding="utf-8")
    (sm / "parameters.m").write_text(
        'ParameterDefinitions = {\n  {g1, {Description -> "g1"}},\n  {Yu, {Description -> "base"}}\n};\n', encoding="utf-8")
    rep = write_model(model, sarah_dir=str(tmp_path))
    d = tmp_path / "Models" / "ScotogenicHM"
    assert {x.name for x in d.iterdir()} == {"ScotogenicHM.m", "parameters.m", "particles.m", "SPheno.m"}
    params = (d / "parameters.m").read_text(encoding="utf-8")
    assert "{g1," in params and "{lambda1," in params and params.count("{Yu,") == 1
    assert "Yu" in rep["skipped"]["parameters"]
    parts = (d / "particles.m").read_text(encoding="utf-8")
    assert "{VZ," in parts and "{etR," in parts and "{X0," in parts and "{Chi," in parts
    assert "WeylFermionAndIndermediate" in parts and "{VL, {" in parts and "{Et, {" in parts
    assert balanced(params) and balanced(parts)


def test_runner_script_and_errors(tmp_path):
    s = script_text("/opt/SARAH", "Scotogenic", ["check", "ufo"])
    assert 'Start["Scotogenic"];' in s and "CheckModel[];" in s and "MakeUFO[];" in s
    with pytest.raises(ValueError):
        script_text("/opt/SARAH", "Scotogenic", ["nope"])
    with pytest.raises(RuntimeError, match="wolframscript"):
        run_sarah("Scotogenic", "/opt/SARAH", ["check"],
                  wolframscript="/no/existe/wolframscript", outdir=str(tmp_path))
    assert (tmp_path / "run_Scotogenic.m").exists()


def test_gauge_basis_dirac_spinors_key(model):
    t = render_model(model)
    # same key and entries as the reference implementation (and SARAH's SM)
    assert "DEFINITION[EWSB][GaugeES] =" in t and "Fu1 -> {Fu1, 0}" in t
    assert "DEFINITION[GaugeES][DiracSpinors]" not in t


def test_weyl_and_intermediate_states(model):
    q = render_particles(model)
    weyl = q[q.index("WeylFermionAndIndermediate"):]
    for name in ("q", "l", "n", "H", "Et", "VL", "X0", "nR", "uL", "eR"):
        assert "{%s, {" % name in weyl, name
    ewsb = q[q.index("ParticleDefinitions[EWSB]"):q.index("WeylFermionAndIndermediate")]
    assert "{Chi, {" in ewsb and "{X0, {" not in ewsb


def test_overwrite_guard(tmp_path, model):
    d = tmp_path / "Models" / "ScotogenicHM"
    d.mkdir(parents=True)
    (d / "ScotogenicHM.m").write_text("(* my own hand-made model *)\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="--force"):
        write_model(model, sarah_dir=str(tmp_path))
    assert (d / "ScotogenicHM.m").read_text(encoding="utf-8") == "(* my own hand-made model *)\n"   # untouched
    rep = write_model(model, sarah_dir=str(tmp_path), force=True)
    assert rep["backup"] and "my own" in (Path(rep["backup"]) / "ScotogenicHM.m").read_text(encoding="utf-8")
    assert "Generated by hepmate" in (d / "ScotogenicHM.m").read_text(encoding="utf-8")
    rep2 = write_model(model, sarah_dir=str(tmp_path))      # our own files: no guard, no backup
    assert rep2["backup"] is None


def test_gauge_es_only_scalars(model):
    q = render_particles(model)
    gauge = q[q.index("ParticleDefinitions[GaugeES]"):q.index("ParticleDefinitions[EWSB]")]
    for c in ("Hp", "H0", "etp", "et0"):
        assert "{%s, {" % c in gauge
    for c in ("uL", "dL", "vL", "eR", "nR"):          # Weyl fermion components: not gauge particles
        assert "{%s, {" % c not in gauge, c


def test_leshouches_indices_skip_tadpole(model):
    p = render_parameters(model)
    line = lambda n: [l for l in p.splitlines() if l.strip().startswith("{%s," % n)][0]
    assert "LesHouches" not in line("mH2")                 # fixed by the tadpole equation
    assert "{HDM, 1}" in line("mEt2") and "{HDM, 2}" in line("lambda1") and "{HDM, 6}" in line("lambda5")


def test_ensure_option_on_base_hh(tmp_path, model):
    from hepmate.sarah_gen import ensure_option
    out = ensure_option(BASE, "ParticleDefinitions[EWSB]", "hh", "Mass", "Automatic")
    hh = out[out.index("{hh,"):out.index("{VZ,")]
    assert "Mass -> Automatic" in hh and balanced(out)
    assert ensure_option(out, "ParticleDefinitions[EWSB]", "hh", "Mass", "Automatic") == out   # idempotent


@pytest.mark.posix_shell
def test_runner_filters_benign_messages(tmp_path):
    import stat
    fake = tmp_path / "wolframscript"
    fake.write_text("#!/bin/sh\necho HEPMATE_STARTED\n"
                    "echo 'Checking for anomalies: Dynamic[DynamicCheckAnomalies]'\n"
                    "echo 'CheckModelFiles::MissingParticle: The following particle are not defined in "
                    "ParticleDefinitions in particles.m: {{}[[1]]}'\n"
                    "echo 'CheckModelFiles::MissingParticle: The following particle are not defined in "
                    "ParticleDefinitions in particles.m: {Chi}'\n"
                    "echo HEPMATE_FINISHED\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    r = run_sarah("ScotogenicHM", "/opt/SARAH", ["check"], wolframscript=str(fake), outdir=str(tmp_path))
    assert r["finished"]
    assert any("{Chi}" in ln for ln in r["flagged"])                  # real problems are kept
    assert not any("Dynamic[" in ln for ln in r["flagged"])           # progress noise dropped
    assert r["benign"] == 1 and not any("{}[[1]]" in ln for ln in r["flagged"])   # benign one dropped


@pytest.mark.posix_shell
def test_runner_drops_benign_item_mixed_with_real_names(tmp_path):
    import stat
    fake = tmp_path / "wolframscript"
    fake.write_text("#!/bin/sh\necho HEPMATE_STARTED\n"
                    "echo 'CheckModelFiles::MissingParticle: The following particle are not defined in "
                    "ParticleDefinitions in particles.m: {{}[[1]], VBp, gBp}'\n"
                    "echo HEPMATE_FINISHED\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    r = run_sarah("X", "/opt/SARAH", ["check"], wolframscript=str(fake), outdir=str(tmp_path))
    assert any(ln.endswith("{VBp, gBp}") for ln in r["flagged"])
    assert not any("{}[[1]]" in ln for ln in r["flagged"])


def test_runner_steps_with_times():
    from hepmate.steps.sarah_run import parse_output
    out = ("HEPMATE_BEGIN 100\nHEPMATE_STARTED 108\nHEPMATE_STAGE check 108\n"
           "CheckModelFiles::MissingParticle: ... particles.m: {{}[[1]]}\n"
           "HEPMATE_STAGE spheno 123\nWarning: odd\n")
    st = parse_output(out, "M", ["check", "spheno", "ufo"])
    assert [(x["call"], x["done"], x["seconds"]) for x in st] == [
        ('Start["M"]', True, 8), ("CheckModel[]", True, 15), ("MakeSPheno[]", False, None),
        ("MakeUFO[]", False, None)]
    assert st[1]["messages"] == [] and st[1]["benign"] == 1
    assert st[2]["messages"] == ["Warning: odd"] and not st[3]["reached"]


TRIPLET = Path(__file__).parent / "data" / "scoto_triplet.yaml"


def _triplet(**sarah_opts):
    d = yaml.safe_load(TRIPLET.read_text(encoding="utf-8"))
    d["fields"][[f["name"] for f in d["fields"]].index("Sigma")]["sarah"].update(sarah_opts)
    p = Path(tempfile.gettempdir()) / "triplet_variant.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return load_model(str(p))


def _matter_matrices(model):
    import re
    text = render_model(model) if False else __import__("hepmate.sarah_gen", fromlist=["render_ewsb"]).render_ewsb(model)
    return re.findall(r"\{\{\{[^}]*\}(?:, \{[^}]*\})?\}, \{\{\w+, (\w+)\}(?:, \{\w+, (\w+)\})?\}\}", text)


def test_fermion_triplet_default_names_do_not_clash():
    from hepmate.sarah_gen import particle_entries
    m = _triplet()
    ws = [x for pair in _matter_matrices(m) for x in pair if x]
    assert len(ws) == len(set(ws)), ws
    assert any(x.startswith("ZSIG") for x in ws) and "ZSIG1" in ws


def test_fermion_triplet_field_level_dirac_output_does_not_clash():
    from hepmate.sarah_gen import particle_entries
    m = _triplet(mass_state="X0", mixing="ZX", dirac="Chi", dirac_output="N", dirac_latex="N")
    ws = [x for pair in _matter_matrices(m) for x in pair if x]
    assert len(ws) == len(set(ws)), ws
    outs = [e.split("OutputName -> ")[1].strip('"}) ') for e in particle_entries(m)["EWSB"] if "9000001" in e or "1012" in e]
    assert len(outs) == len(set(outs)), outs


def _one_gen_triplet(**opts):
    d = yaml.safe_load(TRIPLET.read_text(encoding="utf-8"))
    sig = d["fields"][[f["name"] for f in d["fields"]].index("Sigma")]
    sig["gen"] = 1
    sig["sarah"].update(opts)
    p = Path(tempfile.gettempdir()) / "triplet_1gen.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return load_model(str(p))


def _ewsb(model):
    from hepmate.sarah_gen import render_ewsb
    return render_ewsb(model)


def test_single_triplet_is_written_without_matrices_by_default():
    t = _ewsb(_one_gen_triplet())
    assert "ZSIG" not in t and "USIG" not in t
    assert "FSig -> {Sigm, conj[Sigp]}" in t and "XSig -> {Sig0, conj[Sig0]}" in t


def test_unmixed_false_restores_the_matrices():
    t = _ewsb(_one_gen_triplet(unmixed=False))
    assert "{{{Sigm}, {Sigp}}, {{SIGL1, ZSIG1}, {SIGR1, USIG1}}}" in t
    assert "{{Sig0}, {SIG0, ZSIG}}" in t


def test_lone_one_state_block_keeps_its_matrix():
    # m533: a single doubly charged Dirac state is not a multiplet of several blocks
    from hepmate.sarah_gen import render_ewsb
    t = render_ewsb(load_model(os.path.join(EX, "m533.yaml")))
    assert "{{chimm}, {chipp}}" in t and "ZCHI" in t


def _vector_like_doublet(**opts):
    """The SM plus one generation of a vector-like doublet with Y = -3/2: X^- mixes with e, X^-- is alone."""
    d = yaml.safe_load(Path(EX, "vll.yaml").read_text(encoding="utf-8"))
    d["fields"] = [f for f in d["fields"] if f["name"] not in ("E", "Ec")]
    d["fields"] += [{"name": "X", "spin": "1/2", "gen": 1, "rep": {"SU2L": "2"}, "charge": {"U1Y": "-3/2"},
                     "sarah": {"name": "X", "components": "{Xm, Xmm}", **opts}},
                    {"name": "Xc", "spin": "1/2", "gen": 1, "rep": {"SU2L": "2"}, "charge": {"U1Y": "3/2"},
                     "sarah": {"name": "Xc", "components": "{Xcpp, Xcp}", **opts}}]
    d["lagrangian"] = [t for t in d["lagrangian"] if t["coupling"] not in ("M_E", "y_E", "m_Ee")]
    d["lagrangian"] += [{"coupling": "M_X", "fields": ["X", "Xc"]}, {"coupling": "y_X", "fields": ["ec", "X", "H"]}]
    d["parameters"] = {"lambda_H": 0.26, "M_X": 2000, "y_X": [0, 0.1, 0]}
    from hepmate.spec import model_from_dict
    return model_from_dict(d)


def test_lone_state_of_a_vector_like_pair_has_no_matrix():
    # with a 1x1 matrix the SPheno code of SARAH did not compile: rank mismatch of 'mfx' (23 Dec 2026)
    t = _ewsb(_vector_like_doublet())
    assert "FX -> {Xmm, conj[Xcpp]}" in t and "{{Xmm}, {Xcpp}}" not in t
    assert "{{{eL, Xm}, {conj[eR], Xcp}}, {{EL, Ve}, {ER, Ue}}}" in t          # X^- still mixes with e
    assert "{{{Xmm}, {Xcpp}}, {" in _ewsb(_vector_like_doublet(unmixed=False))


def test_neutrinos_are_majorana_when_lepton_number_is_broken():
    """Written as massless (Fv -> {vL, 0}), SPheno gives them no loop mass and says nothing (23 Dec 2026)."""
    from hepmate.spec import model_from_dict
    d = yaml.safe_load(Path(EX, "scotogenic.yaml").read_text(encoding="utf-8"))
    kept = _ewsb(model_from_dict(d))
    del d["sarah"]["neutrino"]
    assert _ewsb(model_from_dict(d)) == kept and "Fv -> {VL, conj[VL]}" in kept
    d["sarah"]["neutrino"] = "massless"
    assert "Fv -> {vL, 0}" in _ewsb(model_from_dict(d))
    assert "Fv -> {vL, 0}" in _ewsb(load_model(os.path.join(EX, "vll.yaml")))     # L conserved


def test_neutrinos_are_majorana_when_a_vev_breaks_lepton_number():
    """The scotogenic model with the mass of N from the VEV of a singlet with L = 2: the Lagrangian conserves L, but
    the neutrinos get their loop masses all the same (24 Dec 2026)."""
    from hepmate.analysis import lepton_baryon
    from hepmate.spec import model_from_dict
    d = yaml.safe_load(Path(EX, "scotogenic.yaml").read_text(encoding="utf-8"))
    del d["sarah"]["neutrino"]
    d["fields"].append({"name": "sigma", "spin": 0, "sarah": {
        "name": "Sig", "components": "s0", "vev": {"neutral": "s0", "name": "vS", "re": "hS", "im": "aS"}}})
    d["lagrangian"] = [t for t in d["lagrangian"] if t["coupling"] != "M_N"]
    d["lagrangian"] += [{"coupling": "y_S", "fields": ["N", "N", "sigma"], "factor": "-1/2"},
                        {"coupling": "mu_S2", "fields": ["sigma*", "sigma"]},
                        {"coupling": "lambda_S", "fields": ["sigma*", "sigma", "sigma*", "sigma"], "factor": "1/2"}]
    m = model_from_dict(d)
    lb = lepton_baryon(m)["L"]
    assert lb["conserved"] and lb["broken_by_vev"] == ["sigma"]
    assert "Fv -> {VL, conj[VL]}" in _ewsb(m)


def test_unmixed_option_can_target_one_kind():
    t = _ewsb(_one_gen_triplet(unmixed="majorana"))
    assert "{{Sig0}, {SIG0" not in t and "{{{Sigm}, {Sigp}}, {{SIGL, ZSIG}" in t
    t = _ewsb(_one_gen_triplet(unmixed="dirac"))
    assert "{{{Sigm}, {Sigp}}" not in t and "{{Sig0}, {SIG0, ZSIG}}" in t


def test_single_triplet_with_field_level_spinor_name_has_distinct_particles():
    from hepmate.sarah_gen import particle_entries
    m = _one_gen_triplet(dirac="Chi", dirac_output="N", dirac_latex="N")
    t = _ewsb(m)
    assert "Chi1 -> {Sigm, conj[Sigp]}" in t and "Chi -> {Sig0, conj[Sig0]}" in t
    ents = particle_entries(m)["EWSB"]
    names = [e.strip()[1:].split(",")[0] for e in ents if "9000001" in e or "1012" in e]
    outs = [e.split("OutputName -> ")[1].strip('"}) ') for e in ents if "9000001" in e or "1012" in e]
    assert len(names) == len(set(names)) == 2 and len(outs) == len(set(outs)) == 2


def test_triplet_with_several_generations_is_split_for_sarah():
    # SARAH writes beta(MSig) with wrong indices (MSig[i2,i2]) for several generations of an SU(2)
    # multiplet with a Majorana mass: the generator writes one field per generation instead
    from hepmate.sarah_gen import warnings as gen_warnings, notes, render_spheno
    m = _triplet()
    assert gen_warnings(m) == []
    assert len(notes(m)) == 1 and "Sigma1, Sigma2, Sigma3" in notes(m)[0]
    assert notes(_one_gen_triplet()) == [] and notes(load_model(SCOTO)) == []
    text = render_model(m)
    for k in (1, 2, 3):
        assert f"{{Sig{k}, 1, {{{{Sig0{k}/Sqrt[2], Sigp{k}}}, {{Sigm{k}, -Sig0{k}/Sqrt[2]}}}}, 0, 3, 1, -1}};" in text
        assert f"(-1/2) Ms{k} Sig{k}.Sig{k}" in text and f"(-1) Ys{k} Et.Sig{k}.l" in text
    for kl in ("12", "13", "23"):
        assert f"(-1) Ms{kl} Sig{kl[0]}.Sig{kl[1]}" in text      # 2 x (-1/2): M_kl = M_lk
    assert "Sig, 3" not in text and " Ms Sig.Sig" not in text
    # the generations still mix, with the names the unsplit field had
    assert "{{{Sigm1, Sigm2, Sigm3}, {Sigp1, Sigp2, Sigp3}}, {{SIGL1, ZSIG1}, {SIGR1, USIG1}}}" in text
    assert "{{Sig01, Sig02, Sig03}, {SIG0, ZSIG}}" in text
    # the new mass parameters come after the old MINPAR entries, whose indices do not move
    sp = render_spheno(m)
    assert "{6, mEt2Input}, {7, Ms1Input}" in sp and "{12, Ms23Input}" in sp
    assert "{Ys1, LHInput[Ys1]}" in sp and "Ms, " not in sp
    # the model used by the rest of hepmate is untouched
    assert m.fields["Sigma"].gen == 3 and "Sigma1" not in m.fields


def test_split_triplet_inputs_are_translated():
    from hepmate.split import translate
    m = _triplet()
    a = [("MSIN", (1, 1), 1000.0), ("MSIN", (3, 3), 2000.0), ("MSIN", (1, 2), 10.0), ("MSIN", (2, 1), 30.0),
         ("YSIN", (2, 3), 0.1), ("IMYSIN", (3, 1), 0.01), ("MINPAR", (1,), 0.25), ("SPHENOINPUT", (55,), 1)]
    out = translate(m, a)
    assert ("MINPAR", (7,), 1000.0) in out and ("MINPAR", (9,), 2000.0) in out
    assert out[3] == ("MINPAR", (10,), 20.0)        # SARAH uses (M12 + M21)/2
    assert ("YS2IN", (3,), 0.1) in out and ("IMYS3IN", (1,), 0.01) in out
    assert ("MINPAR", (1,), 0.25) in out and ("SPHENOINPUT", (55,), 1) in out
    assert translate(load_model(SCOTO), a) == a


def test_prepare_input_translates_split_inputs_and_comments_vector_lines(tmp_path):
    from hepmate.steps import spheno as sp
    tpl = tmp_path / "LesHouches.in.T"
    tpl.write_text("Block MINPAR\n 1  2.5E-01  # lambda1Input\n 7  1.0E+03\nBlock YS1IN\n 1  0.0\n", encoding="utf-8")
    out = sp.prepare_input("T", tmp_path, [("MSIN", (1, 1), 500.0), ("YSIN", (1, 1), 0.2), ("YSIN", (1, 2), 0.3)],
                           out=tmp_path / "in", template=tpl, model=_triplet())
    text = out.read_text(encoding="utf-8")
    assert " 7  5.00000000E+02   # set by hepmate" in text
    lines = text.split("Block YS1IN")[1].strip().splitlines()
    assert all("#" in ln for ln in lines)          # SPheno's ReadVectorC reads 'index value comment'
    assert len(lines) == 2 and lines[1].split()[:2] == ["2", "3.00000000E-01"]   # YSIN 1 2 = YS1(2)


# ---- beta test, 7 Dec 2026 (Zee-Babu): MakeCHep[] never ended; the log was lost at the timeout
ZB = """name: Zee-Babu
gauge:
  - {name: SU3c, type: SU, N: 3}
  - {name: SU2L, type: SU, N: 2}
  - {name: U1Y, type: U1}
electric: {T3_of: SU2L, Y_of: U1Y}
fields:
  - {name: Q,  spin: 1/2, gen: 3, rep: {SU3c: "3",  SU2L: "2"}, charge: {U1Y: 1/6}, sarah: {name: q, components: "{uL, dL}"}}
  - {name: uc, spin: 1/2, gen: 3, rep: {SU3c: "3b"}, charge: {U1Y: -2/3}, sarah: {name: u, components: "conj[uR]"}}
  - {name: dc, spin: 1/2, gen: 3, rep: {SU3c: "3b"}, charge: {U1Y: 1/3}, sarah: {name: d, components: "conj[dR]"}}
  - {name: L,  spin: 1/2, gen: 3, rep: {SU2L: "2"}, charge: {U1Y: -1/2}, sarah: {name: l, components: "{vL, eL}"}}
  - {name: ec, spin: 1/2, gen: 3, charge: {U1Y: 1}, sarah: {name: e, components: "conj[eR]"}}
  - {name: H,  spin: 0, rep: {SU2L: "2"}, charge: {U1Y: 1/2}, sarah: {components: "{Hp, H0}", vev: {neutral: H0, name: v, re: hh, im: Ah}}}
  - {name: h,  spin: 0, charge: {U1Y: 1}, sarah: {components: hp}}
  - {name: k,  spin: 0, charge: {U1Y: 2}, sarah: {components: kpp}}
lagrangian:
  - {coupling: mH2, fields: ["H*", "H"]}
  - {coupling: Yu, fields: ["uc", "Q", "H"]}
  - {coupling: Yd, fields: ["dc", "Q", "H*"]}
  - {coupling: Ye, fields: ["ec", "L", "H*"]}
  - {coupling: f,  fields: ["h", "L", "L"]}
  - {coupling: g,  fields: ["k*", "ec", "ec"]}
  - {coupling: mu, fields: ["h*", "h*", "k"]}
sarah: {model_name: ZeeBabuT}
"""


def _zb(tmp_path):
    spec = tmp_path / "zb.yaml"
    spec.write_text(ZB, encoding="utf-8")
    shutil.copytree(Path(__file__).parent / "data" / "sarah_sm", tmp_path / "S" / "Models" / "SM")
    return spec


def test_calchep_without_dark_matter_needs_yes(tmp_path, capsys, monkeypatch):
    import hepmate.__main__ as hm
    from hepmate.__main__ import main
    monkeypatch.setattr(hm, "_workspace", lambda a: None)     # not the work folder the tests may run inside
    spec = _zb(tmp_path)
    base = ["sarah", str(spec), "--sarah-dir", str(tmp_path / "S"), "--out", str(tmp_path / "o"),
            "--wolframscript", str(tmp_path / "no-wolframscript")]
    assert main(base + ["--run", "check", "calchep"]) == 6
    err = capsys.readouterr().err
    assert "MakeCHep[]" in err and "--yes" in err
    assert main(base + ["--run", "calchep", "--yes"]) == 2          # goes on: then wolframscript is missing
    assert "--wolframscript" in capsys.readouterr().err
    assert main(base + ["--run", "check"]) == 2                     # no question without calchep


def _fake_ws(tmp_path, body):
    import stat
    fake = tmp_path / "wolframscript"
    fake.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    return fake


@pytest.mark.posix_shell
def test_timeout_keeps_the_log_and_stops_the_kernel(tmp_path):
    import os
    import time
    from hepmate.system import pid_alive
    pidf = tmp_path / "kernel.pid"
    fake = _fake_ws(tmp_path, "echo HEPMATE_BEGIN 1\necho HEPMATE_STARTED 2\necho 'Writing Particle List'\n"
                    "echo HEPMATE_STAGE calchep 3\necho 'Scalars'\n"
                    f"sleep 300 & echo $! > {pidf}\nsleep 300\n")
    seen = []
    r = run_sarah("ZB", "/opt/SARAH", ["check", "calchep"], wolframscript=str(fake), outdir=str(tmp_path / "o"),
                  timeout=2, progress=lambda st, s: seen.append(st))
    assert r["timed_out"] and not r["finished"] and r["running"] == "calchep" and r["returncode"] is None
    assert seen == ["calchep"]
    log = Path(r["log"]).read_text(encoding="utf-8")
    assert "Scalars" in log and "timed out after 2 s" in log
    assert (tmp_path / "o" / "run_ZB.log").read_text(encoding="utf-8") == log
    time.sleep(0.5)
    pid = int(pidf.read_text().strip())
    stat_ = Path(f"/proc/{pid}/stat")
    zombie = stat_.is_file() and stat_.read_text().split(")")[-1].split()[0] == "Z"
    assert zombie or not pid_alive(pid)                             # the "kernel" was stopped too
    r2 = run_sarah("ZB", "/opt/SARAH", ["check"], wolframscript=str(_fake_ws(tmp_path, "echo HEPMATE_FINISHED\n")),
                   outdir=str(tmp_path / "o"))
    assert r2["finished"] and Path(r2["log"]) != Path(r["log"]) and Path(r["log"]).is_file()   # one log per run
    assert len(list((tmp_path / "o" / "runs").glob("*.m"))) == 2


@pytest.mark.posix_shell
def test_sarah_command_reports_a_timeout(tmp_path, capsys, monkeypatch):
    import json as _json
    import hepmate.__main__ as hm
    from hepmate.__main__ import main
    monkeypatch.setattr(hm, "_workspace", lambda a: None)     # not the work folder the tests may run inside
    spec = _zb(tmp_path)
    fake = _fake_ws(tmp_path, "echo HEPMATE_BEGIN 1\necho HEPMATE_STARTED 2\necho HEPMATE_STAGE check 3\n"
                    "sleep 300\n")
    rc = main(["sarah", str(spec), "--sarah-dir", str(tmp_path / "S"), "--out", str(tmp_path / "o"),
               "--wolframscript", str(fake), "--run", "check", "--timeout", "1"])
    assert rc == 124
    err = capsys.readouterr().err
    assert "1 s" in err and "CheckModel[]" in err and "--timeout" in err and "Traceback" not in err
    summ = _json.loads((tmp_path / "o" / "summary.json").read_text(encoding="utf-8"))
    assert summ["timed_out"] and summ["running"] == "check" and summ["returncode"] == 124


def test_names_of_the_model_are_checked_against_mathematica_before_start():
    """11 Dec 2026: a triplet named Dt (Mathematica's total derivative) broke SARAH, which then hung for half an hour."""
    from hepmate import load_model
    from hepmate.sarah_gen import sarah_symbols
    from hepmate.steps.sarah_run import script_text
    ex = Path(__file__).parent.parent / "examples"
    syms = sarah_symbols(load_model(str(ex / "seesaw_type2.yaml")))
    assert {"Dlt", "Dpp", "Dp", "D0", "vT", "phiT", "sigmaT", "YDelta", "muDelta"} <= set(syms)
    assert "N" not in sarah_symbols(load_model(str(ex / "scotogenic.yaml")))     # dirac_output is not a symbol
    text = script_text("/opt/SARAH", "SeesawIIHM", ["spheno"], symbols=syms)
    check = text.index('Names["System`" <> #]')
    assert text.index("SARAH.m") < check < text.index('Start["SeesawIIHM"]') and "HEPMATE_RESERVED" in text


def test_a_field_named_like_a_mathematica_function_is_refused():
    from hepmate import load_model
    from hepmate.sarah_gen import render_model
    m = load_model(str(Path(__file__).parent.parent / "examples" / "seesaw_type2.yaml"))
    m.fields["Delta"].sarah["name"] = "Dt"
    with pytest.raises(ValueError, match="Dt"):
        render_model(m)


@pytest.mark.posix_shell
def test_sarah_command_stops_on_a_mathematica_symbol(tmp_path, capsys, monkeypatch):
    import hepmate.__main__ as hm
    from hepmate.__main__ import main
    monkeypatch.setattr(hm, "_workspace", lambda a: None)
    spec = _zb(tmp_path)
    fake = _fake_ws(tmp_path, "echo HEPMATE_BEGIN 1\necho HEPMATE_RESERVED Dt Beta\n")
    rc = main(["sarah", str(spec), "--sarah-dir", str(tmp_path / "S"), "--out", str(tmp_path / "o"),
               "--wolframscript", str(fake), "--run", "check"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "Dt, Beta" in err and "Mathematica" in err
