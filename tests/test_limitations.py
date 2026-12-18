"""Known limitations of the programs (hepmate.limitations): the registry, the document, the detectors and the
warnings."""
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate import limitations as L
from hepmate.spec import load_model

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "known-limitations.md"
SCOTO = REPO / "examples" / "scotogenic.yaml"


@pytest.fixture
def english():
    from hepmate import i18n
    old = i18n.get_language() if hasattr(i18n, "get_language") else None
    i18n.set_language("en")
    L.reset_shown()
    yield
    L.reset_shown()
    if old:
        i18n.set_language(old)


# --------------------------------------------------------------------------- registry and document
def test_registry_and_document_agree():
    """One section (<a id>) and one table row per identifier, with the severity and the handling of the registry."""
    text = DOC.read_text(encoding="utf-8")
    anchors = re.findall(r'<a id="([\w.]+)"></a>', text)
    assert len(anchors) == len(set(anchors))
    assert set(anchors) == set(L.REGISTRY)
    rows = {m.group(1): (m.group(3).strip(), m.group(4).strip())
            for m in re.finditer(r"^\| \[`([\w.]+)`\]\(#([\w.]+)\) \|[^|]*\| ([^|]+)\|([^|]+)\|$", text, re.M)}
    assert set(rows) == set(L.REGISTRY)
    words = {"stops": "stops", "warns": "warns", "works_around": "works around", "documented": "documented"}
    for lid, x in L.REGISTRY.items():
        assert rows[lid] == (x.severity, words[x.handling]), lid
        sec = text.split(f'<a id="{lid}"></a>', 1)[1].split("<a id=", 1)[0]
        assert f"### `{lid}`" in sec


def test_every_warning_is_raised_in_the_code():
    """A limitation marked 'warns' or 'stops' is used outside the registry list: in the code of a step, or in a
    detector of hepmate/limitations.py."""
    src = {p: p.read_text(encoding="utf-8") for p in (REPO / "hepmate").rglob("*.py")}
    reg = src[REPO / "hepmate" / "limitations.py"]
    reg_list = reg[reg.index("_L = ["):reg.index("REGISTRY = ")]
    for lid, x in L.REGISTRY.items():
        if x.handling not in ("warns", "stops"):
            continue
        n = sum(t.count(f'"{lid}"') for t in src.values()) - reg_list.count(f'"{lid}"')
        assert n >= 1, lid


@pytest.mark.parametrize("lang", ["es", "de", "fr", "it", "ja", "zh"])
def test_registry_messages_are_translated(lang):
    cat = json.loads((REPO / "hepmate" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    assert [x.id for x in L.REGISTRY.values() if x.message not in cat] == []


def test_docs_index_and_agent_instructions_link_the_page():
    assert "known-limitations.md" in (REPO / "docs" / "index.md").read_text(encoding="utf-8")
    for f in ("CLAUDE.md", "AGENTS.md"):
        assert "docs/known-limitations.md" in (REPO / f).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- warn and record
def test_warn_prints_once_and_records(english):
    out, summary = io.StringIO(), {}
    L.warn("spheno.lto3l", summary, out=out)
    L.warn("spheno.lto3l", summary, out=out)
    lines = out.getvalue().splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("  ⚠ [spheno.lto3l] SPheno's BR(l->3l)")
    assert lines[0].endswith("(docs/known-limitations.md#spheno.lto3l)")
    assert summary["limitations"] == [{"id": "spheno.lto3l", "severity": "unreliable",
                                       "message": L.message("spheno.lto3l"),
                                       "doc": "docs/known-limitations.md#spheno.lto3l"}]
    L.warn("spheno.lto3l", summary, detail="3 of 5 points", out=out)        # another detail: another entry
    assert len(summary["limitations"]) == 2 and summary["limitations"][1]["detail"] == "3 of 5 points"


# --------------------------------------------------------------------------- detectors
def test_lto3l_names():
    names = ["BR(mu->egamma)", "BR(mu->3e)", "BR(tau->3e)", "BR(tau->3mu)", "BR(tau-->e-mu+mu-)",
             "BR(tau-->mu-e+e-)", "BR(tau-->e+mu-mu-)", "BR(tau-->mu+e-e-)", "BR(Z->emu)", "BR(tau->mupi)",
             "CR(mu-e,Al)", "BR(mu->e gamma)"]
    assert L.lto3l_names(names) == ["BR(mu->3e)", "BR(tau->3e)", "BR(tau->3mu)", "BR(tau-->e-mu+mu-)",
                                    "BR(tau-->mu-e+e-)", "BR(tau-->e+mu-mu-)", "BR(tau-->mu+e-e-)"]
    assert L.lto3l_names(["BR(tau- -> e- mu+ mu-)"]) == ["BR(tau- -> e- mu+ mu-)"]     # spaces as in the spectrum


def test_lto3l_in_text():
    assert L.lto3l_in_text("BR(mu->3e) / BR(mu->egamma)") == ["BR(mu->3e)"]
    assert L.lto3l_in_text("log10(BR(tau->3mu)) + BR(tau->mu gamma)") == ["BR(tau->3mu)"]
    assert L.lto3l_in_text("BR(Z->emu)") == []


def test_near_degenerate():
    assert L.near_degenerate({"Meta": 5000.0, "MNh": [1000, 2000, 3000]}) == []
    assert L.near_degenerate({"Meta": 3981.0717055349774, "MNh": [3981.071705534977, 2000, 3000]})[0][:2] == \
        ("Meta", "MNh[1]")
    assert L.near_degenerate({"Meta": 5000.0, "MNh": [5000.0, 2000, 3000]}) == []            # exactly equal: fine
    assert L.near_degenerate({"Meta": 5000.0, "MNh": [5000.0 * (1 + 1e-5), 2000, 3000]}) == []
    assert len(L.near_degenerate({"Meta": 5000.0, "MNh": [5000.0 * (1 + 1e-7), 2000, 3000]})) == 1


def test_zprime_checks():
    rng = {"jj": True, "bb": True, "tt": True, "ee": True, "mumu": True, "tautau": False, "WW": False, "Zh": True,
           "production": True}
    res = {"judge": {"allowed": True}, "in_range": rng,
           "widths": {"total": 10.0, "channels": {"uu": 5.0, "nunu": 1.5}, "xx": 0.0}}
    assert L.zprime_checks(res) == [("zprime.out_of_range", "tautau, WW"), ("zprime.invisible", "15%")]
    res["judge"]["allowed"] = None                     # no verdict: no out-of-range warning (the reason says it)
    res["widths"]["channels"]["nunu"] = 0.5
    assert L.zprime_checks(res) == []


# --------------------------------------------------------------------------- from the YAML
def _ids(model):
    return [lid for lid, _ in L.for_model(model)]


def test_for_model_examples():
    assert _ids(load_model(SCOTO)) == ["spheno.lto3l"]
    # DarkBS couples its new fields to the muon only: no ℓ -> 3ℓ, no spheno.lto3l (15 Dec 2026)
    assert _ids(load_model(REPO / "examples" / "darkbs.yaml")) == \
        ["matchete.heavy_vectors", "zprime.leading_order"]
    assert dict(L.for_model(load_model(REPO / "examples" / "rdk.yaml")))["matchete.heavy_vectors"] == "SU2_1, SU2_2"
    assert _ids(load_model(REPO / "tests" / "data" / "models" / "ksvz.yaml")) == ["spheno.majoron"]
    assert _ids(load_model(REPO / "examples" / "sm.yaml")) == []
    # a fermion triplet holding the dark matter: flagged without mass_splittings (the example gives them)
    assert dict(L.for_model(load_model(REPO / "tests" / "data" / "scoto_triplet.yaml")))["spheno.splittings"] == "Sigma"
    assert "spheno.splittings" not in _ids(load_model(REPO / "examples" / "scoto_triplet.yaml"))
    # the lepton doublet of a Majoron model (three generations, SM quantum numbers) is not a dark multiplet
    assert "spheno.splittings" not in _ids(load_model(REPO / "tests" / "data" / "models" / "singlet_majoron.yaml"))


def test_for_model_near_degenerate_at_the_point_of_the_eft_chain():
    m = load_model(SCOTO)
    m.points["tev"]["M_N"] = [5000.0 * (1 + 2e-9), 2000, 3000]          # M_eta = 5000 GeV at 'tev'
    d = dict(L.for_model(m))["matchete.near_degenerate"]
    assert d in ("Meta ~ MNh[1] (2.0e-09)", "MNh[1] ~ Meta (2.0e-09)")


# --------------------------------------------------------------------------- commands
def run(*args):
    return subprocess.run([sys.executable, "-m", "hepmate", *args, "--lang", "en"], capture_output=True, text=True,
                          encoding="utf-8", cwd=REPO)


def test_check_lists_the_limitations_of_the_model():
    p = run(str(SCOTO), "--json", "--no-extras")
    d = json.loads(p.stdout)
    assert [e["id"] for e in d["limitations"]] == ["spheno.lto3l"]
    p = run(str(SCOTO), "--no-extras")
    assert "## Known limitations of the programs for this model (see docs/known-limitations.md)" in p.stdout
    assert "- ⚠ [spheno.lto3l] SPheno's BR(l->3l)" in p.stdout


def test_matchete_refusal_names_the_limitation(tmp_path):
    p = run("matchete", str(REPO / "examples" / "darkbs.yaml"), "--only-model", "--json")
    assert p.returncode == 2
    assert "[matchete.heavy_vectors] (docs/known-limitations.md#matchete.heavy_vectors)" in p.stdout + p.stderr


def test_report_limitations_counts_points(english):
    from hepmate.__main__ import _report_limitations
    rows = [{"status": "ok", "obs": {"BR(mu->3e)": 1e-15}, "info": {"near_degenerate": "Meta ~ MNh[1] (2.0e-09)"}},
            {"status": "ok", "obs": {"BR(mu->3e)": 1e-15}, "info": {"zp_limitations": ["zprime.out_of_range"]}},
            {"status": "failed", "obs": {}, "info": {}}]
    out, res = io.StringIO(), {}
    _report_limitations(rows, res, out)
    ids = {e["id"]: e.get("detail") for e in res["limitations"]}
    assert ids == {"matchete.near_degenerate": "1 of 2 points", "spheno.lto3l": "2 of 2 points",
                   "zprime.out_of_range": "1 of 2 points"}
    assert out.getvalue().count("⚠ [") == 3
    nodes = [{"status": "ok", "BR(tau->3mu)": 1e-13}]                    # profile nodes are flat
    res = {}
    _report_limitations(nodes, res, io.StringIO(), what="nodes")
    assert res["limitations"][0]["detail"] == "1 of 1 nodes"


def test_assistant_summaries_carry_the_limitations(english):
    from hepmate.agent.summaries import summarize
    s = {"model": "M", "point": "base", "ok": True, "masses": [], "lfv": {"BR(mu->3e)": 1e-15},
         "spectrum": "x", "input": "y"}
    L.record(s, "spheno.lto3l")
    out = summarize("spheno", {"step": "spheno", "summary": s})
    assert out["limitations"] == ["[spheno.lto3l] " + L.message("spheno.lto3l")]
    assert "every one" in out["note_limitations"]


def test_status_lists_the_limitations_of_the_model(tmp_path):
    (tmp_path / "workspace.yaml").write_text("language: en\n", encoding="utf-8")
    (tmp_path / "models").mkdir()
    spec = tmp_path / "models" / "darkbs.yaml"
    spec.write_text((REPO / "examples" / "darkbs.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    env_run = lambda *a: subprocess.run([sys.executable, "-m", "hepmate", "status", str(spec), *a, "--lang", "en"],
                                        capture_output=True, text=True, encoding="utf-8", cwd=tmp_path,
                                        env={**__import__("os").environ, "PYTHONPATH": str(REPO)})
    d = json.loads(env_run("--json").stdout)
    assert [e["id"] for e in d["limitations"]] == ["matchete.heavy_vectors", "zprime.leading_order"]
    text = env_run().stdout
    assert "Known limitations of the programs for this model (see docs/known-limitations.md):" in text
    assert "  ⚠ [matchete.heavy_vectors] Matchete does not integrate out heavy vector bosons" in text


def test_a_fixed_program_drops_its_warning(tmp_path, capsys):
    """A limitation with a signature stops warning once the installed program no longer has that code."""
    L.reset_shown()
    d = tmp_path / "DsixTools"
    (d / "Package").mkdir(parents=True)
    assert L.applies("dsixtools.chl1_matching", d) is None              # file missing: cannot tell
    assert L.applies("dsixtools.chl1_matching") is None                 # no folder
    (d / "Package" / "tools.m").write_text("MCHl1New=ELh.MCHl3AtScale.EL;\n", encoding="utf-8")
    assert L.applies("dsixtools.chl1_matching", d) is True
    s = {}
    assert L.warn("dsixtools.chl1_matching", s, "x", program_dir=d)["id"] == "dsixtools.chl1_matching"
    assert "[dsixtools.chl1_matching]" in capsys.readouterr().err
    (d / "Package" / "tools.m").write_text("MCHl1New=ELh.MCHl1AtScale.EL;\n", encoding="utf-8")
    assert L.applies("dsixtools.chl1_matching", d) is False
    s = {}
    assert L.warn("dsixtools.chl1_matching", s, "y", program_dir=d) is None
    assert s == {} and capsys.readouterr().err == ""
    assert [i for i, _ in L.fixed({"DsixTools": (str(d), "2.1")})] == ["dsixtools.chl1_matching"]
    # by version
    from dataclasses import replace
    old = L.REGISTRY["spheno.zgamma"]
    L.REGISTRY["spheno.zgamma"] = replace(old, fixed_in="4.1")
    try:
        assert L.applies("spheno.zgamma", version="4.0.5") is True
        assert L.applies("spheno.zgamma", version="SPheno 4.1.2") is False
    finally:
        L.REGISTRY["spheno.zgamma"] = old
    # every signature names a file and a text
    for x in L.REGISTRY.values():
        assert x.signature is None or (len(x.signature) == 2 and all(x.signature))


# --------------------------------------------------------------------------- checks of an SPheno spectrum
MODELS = REPO / "tests" / "data" / "models"


def test_spectrum_flags_a_goldstone_with_a_loop_mass():
    """Singlet Majoron at one loop on the user's machine (11 Dec 2026): Ah_2 = 63.2 GeV."""
    m = load_model(str(MODELS / "singlet_majoron.yaml"))
    labels = {25: "hh_1", 35: "hh_2", 36: "Ah_2", 18: "Fv_4"}
    found = dict(L.spectrum_limitations(m, {25: 126.24, 35: 1068.6, 36: 63.208, 18: 1434.7}, labels))
    assert found == {"spheno.majoron": "Ah_2 = 63.21 GeV"}
    # at tree level it is massless: no loop mass, but a light boson
    found = dict(L.spectrum_limitations(m, {25: 125.5, 35: 1414.2, 36: 1e-5, 18: 1414.2}, labels))
    assert set(found) == {"spheno.light_states"} and "Ah_2" in found["spheno.light_states"]


def test_spectrum_flags_a_light_boson_but_not_a_light_fermion():
    """DFSZ at tree level (11 Dec 2026): the axion at 1e-5 GeV gave BR(B_s->mu mu)/SM = 8e12."""
    m = load_model(str(MODELS / "dfsz.yaml"))
    labels = {25: "hh_1", 35: "hh_2", 45: "hh_3", 36: "Ah_2", 46: "Ah_3", 37: "Hpm_2", 1000012: "Fx_1"}
    masses = {25: 124.2, 35: 159.6, 45: 7071.1, 36: 1e-5, 46: 158.6, 37: 148.7, 1000012: 1.0}
    found = dict(L.spectrum_limitations(m, masses, labels))
    assert found == {"spheno.light_states": "Ah_2 = 1e-05 GeV"}
    masses[36] = 30.0                        # an axion-like state with a mass above the B meson: nothing to say
    assert L.spectrum_limitations(m, masses, labels, goldstones=0) == []


def test_spectrum_of_a_model_without_goldstones_is_not_flagged():
    m = load_model(str(SCOTO))
    assert L.spectrum_limitations(m, {25: 125.0, 1012: 900.0, 1001: 1500.0, 23: 91.19},
                                  {25: "hh", 1012: "Chi_1", 1001: "etI", 23: "VZ"}) == []


def test_a_goldstone_with_a_negative_mass_squared_that_stopped_spheno():
    """DFSZ with loop masses (11 Dec 2026): SPheno stopped in OneLoopAh, m^2 = -32519 GeV^2."""
    log = ["Calculate loop corrected masses", "Warning from routine OneLoopAh",
           "in the calculation of the masses occurred a negative mass squared!", "generation:            1",
           "mass:   -32519.287991452708", "Mass spectrum converged, but negative mass squared present.",
           "STOP Subroutine TerminateProgram"]
    found = L.failure_limitations(load_model(str(MODELS / "dfsz.yaml")), log)
    assert [lid for lid, _ in found] == ["spheno.majoron"] and "OneLoopAh, m^2 = -32519.3 GeV^2" in found[0][1]
    assert L.failure_limitations(load_model(str(SCOTO)), log) == []      # no Goldstone of a global symmetry
    assert L.failure_limitations(load_model(str(MODELS / "dfsz.yaml")), ["STOP Subroutine TerminateProgram"]) == []


def _dfsz_spectrum(yd33=0.118228, mh=124.2):
    """The blocks of an SPheno spectrum of DFSZ that the SM-input check reads (values of the user's run, 11 Dec
    2026, tree level)."""
    return f"""Block SMINPUTS  # SM parameters
         4     9.11887000E+01  # m_Z(pole)
         5     4.18000000E+00  # m_b(m_b), MSbar
         6     1.72890000E+02  # m_t(pole)
         7     1.77669000E+00  # m_tau(pole)
Block GAUGE Q=  1.60000000E+02  # (Renormalization Scale)
   1    3.55690247E-01  # g1
   2    6.62798598E-01  # g2
   3    1.22132231E+00  # g3
Block BSMPAR Q=  1.60000000E+02  # (Renormalization Scale)
   9    5.00000000E+01  # vChi
  10    1.00000000E+04  # vSigma
Block HMIX Q=  1.60000000E+02  # (Renormalization Scale)
   3    2.41090374E+02  # vvSM
Block Yu Q=  1.60000000E+02  # (Renormalization Scale)
  3  3   1.01329015E+00   # Real(Yu(3,3),dp)
Block Yd Q=  1.60000000E+02  # (Renormalization Scale)
  3  3   {yd33:.8E}   # Real(Yd(3,3),dp)
Block Ye Q=  1.60000000E+02  # (Renormalization Scale)
  3  3   5.02523819E-02   # Real(Ye(3,3),dp)
Block MASS  # Mass spectrum
        24     8.03870000E+01  # VWp
        25     {mh:.8E}  # hh_1
        35     1.59600000E+02  # hh_2
"""


def test_a_spectrum_that_reproduces_the_sm_inputs_is_not_flagged():
    m = load_model(str(MODELS / "dfsz.yaml"))
    assert L.sm_input_limitations(m, _dfsz_spectrum()) == []


def test_the_old_matching_of_dfsz_is_caught():
    """10 Dec 2026: Yd matched as YdSM, not YdSM vSM/vChi: m_b = 0.85 GeV for an input of 4.18 GeV."""
    m = load_model(str(MODELS / "dfsz.yaml"))
    found = L.sm_input_limitations(m, _dfsz_spectrum(yd33=0.118228 * 50 / 246.22))
    assert [lid for lid, _ in found] == ["spheno.sm_inputs"] and "m_b = 0.8488 GeV from Yd and vChi" in found[0][1]
    found = L.sm_input_limitations(m, _dfsz_spectrum(mh=98.0))
    assert "no CP-even scalar within 10 GeV of 125 GeV (closest 98 GeV)" in found[0][1]


def test_chl1_matching_fixed_in_dsixtools_2_1_1():
    """DsixTools 2.1.1 (14 Dec 2026) fixes dsixtools.chl1_matching: without a copy to read, the version decides."""
    assert L.applies("dsixtools.chl1_matching", version="2.1") is True
    assert L.applies("dsixtools.chl1_matching", version="2.1.1") is False


def test_bsnunu_of_spheno_for_models_with_leptoquark_couplings():
    from hepmate.spec import load_model
    ex = REPO / "examples"
    assert L.couples_quarks_to_leptons(load_model(str(ex / "leptoquark_s1.yaml")))
    assert not L.couples_quarks_to_leptons(load_model(str(ex / "scotogenic.yaml")))
    assert "spheno.bsnunu" in [i for i, _ in L.for_model(load_model(str(ex / "leptoquark_s1.yaml")))]


def test_states_without_couplings(tmp_path):
    """15 Dec 2026: the leptoquark called s1 had no coupling in Couplings_LQS1HM.f90 (sarah.block_names)."""
    f = tmp_path / "Couplings_M.f90"
    f.write_text("Complex(dp) :: cplFdFvs1lqL(3,3), cplAhAhss\n cplcFdFdhhL = 0\n")
    assert L.states_without_couplings(f, ["s1lq", "s", "eta", "Chi"]) == ["eta", "Chi"]
    assert L.states_without_couplings(f, ["s1"]) == []                   # inside s1lq: only a state with none is caught
    assert L.states_without_couplings(tmp_path / "missing.f90", ["s1"]) == []


def test_warnings_only_when_they_matter():
    """15 Dec 2026: spheno.lto3l only with non-zero ℓ -> 3ℓ (and, from the YAML, couplings to several lepton
    generations); spheno.zgamma only with a new charged state or a new scalar with a VEV."""
    from hepmate.spec import load_model
    ex = REPO / "examples"
    vll, sdm, scoto = (load_model(str(ex / n)) for n in ("vll.yaml", "singlet_dm.yaml", "scotogenic.yaml"))
    assert L.lepton_flavours_coupled(vll) == {2} and not L.lfv_possible(vll)
    assert "spheno.lto3l" not in [i for i, _ in L.for_model(vll)]
    assert L.lfv_possible(scoto) and "spheno.lto3l" in [i for i, _ in L.for_model(scoto)]
    assert not L.lfv_possible(sdm)
    assert L.lto3l_nonzero({"BR(mu->3e)": 0.0, "BR(tau->3mu)": 0.0, "BR(mu->egamma)": 1e-13}) == []
    assert L.lto3l_nonzero({"BR(mu->3e)": 1e-15, "BR(tau->3mu)": 0.0}) == ["BR(mu->3e)"]
    # numerical noise of SPheno is not a value (vector-like lepton coupled to the muon only, 15 Dec 2026)
    assert L.lto3l_nonzero({"BR(tau->3mu)": 4.29e-32, "BR(tau-->mu-e+e-)": 3.9e-32}) == []
    assert not L.zgamma_relevant(sdm) and L.zgamma_relevant(vll) and L.zgamma_relevant(scoto)
