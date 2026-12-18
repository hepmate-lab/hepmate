"""The higgstools step, with a fake HiggsTools (tests/higgstools_fakes.py) and the HiggsBounds-5 files that a real
SPheno 4.0.5 wrote for the Scotogenic example at its base point (tests/data/higgstools/, 1 Dec 2026)."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hepmate.steps import higgstools as ht
from hepmate.steps import spheno as sp

from higgstools_fakes import make_higgstools

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "higgstools"
SCOTO = ROOT / "examples" / "scotogenic.yaml"
NAME = "ScotogenicHM"

SPC = """Block MASS  # Mass spectrum
#   PDG code      mass          particle
        25     1.24667810E+02  # hh
        23     9.11887000E+01  # VZ
        24     8.01971404E+01  # VWp
      1001     2.02519748E+02  # etR
      1002     2.02519748E+02  # etI
      1003     2.39072483E+02  # etp
"""

RDK_LIKE = """Block MASS
        53     1.50629475E+03  # Ah_3
        25     1.23671740E+02  # hh_1
        35     1.50633752E+03  # hh_2
        67     3.17693676E+03  # hh_3
        81     1.50629475E+03  # Hpm_3
       -81     1.50629475E+03  # Hpm_3
"""


def run(*args, cwd, env=None):
    e = {**os.environ, "PYTHONPATH": str(ROOT), "HEPMATE_LANG": "en", **(env or {})}
    return subprocess.run([sys.executable, "-m", "hepmate", *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env=e)


def test_scalar_ids(tmp_path):
    assert ht.scalar_ids(SPC, DATA) == (["25"], [])
    hb5 = tmp_path / "hb5"
    hb5.mkdir()
    (hb5 / "MH_GammaTot.dat").write_text("1 " + " ".join(["1.0"] * 8) + "\n", encoding="utf-8")
    (hb5 / "MHplus_GammaTot.dat").write_text("1 1500.0 1.0\n", encoding="utf-8")
    assert ht.scalar_ids(RDK_LIKE, hb5) == (["25", "35", "67", "53"], ["81"])     # hh_k first, then Ah_k
    (hb5 / "MHplus_GammaTot.dat").write_text("1\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"1 \(81\)"):
        ht.scalar_ids(RDK_LIKE, hb5)


@pytest.mark.posix_shell
def test_spheno_writes_and_collects_the_hb5_files(tmp_path):
    from hepmate.spec import load_model
    entries = sp.yaml_assignments(load_model(SCOTO))
    assert ("SPHENOINPUT", (76,), 2) in entries and ("SPHENOINPUT", (78,), 1) in entries
    spheno = tmp_path / "SPheno"
    (spheno / "bin").mkdir(parents=True)
    (spheno / "effC.dat").write_text("stale\n", encoding="utf-8")                    # left by an earlier run
    (spheno / "BR_H_OP.dat").write_text("stale\n", encoding="utf-8")
    fake = spheno / "bin" / f"SPheno{NAME}"
    fake.write_text(f"#!/bin/sh\ncp {DATA}/*.dat .\nprintf 'Block MASS\\n 25 1.2466781E+02 # hh\\n' > \"$2\"\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (spheno / "in").write_text("Block MODSEL\n", encoding="utf-8")
    r = sp.run_spheno(NAME, spheno, spheno / "in")
    assert r["ok"]
    assert sorted(Path(f).name for f in r["hb5"]) == sorted(f.name for f in DATA.iterdir())
    assert not (spheno / "BR_H_OP.dat").exists()                   # stale file removed, not taken for this run
    assert (spheno / "effC.dat").read_text(encoding="utf-8") != "stale\n"


@pytest.fixture
def work(tmp_path):
    """A work folder with the Scotogenic example, a SPheno run at the base point (spectrum + hb5/) and a fake
    HiggsTools added with init --higgstools-src."""
    from hepmate.workspace import create_workspace
    ws = tmp_path / "work"
    create_workspace(ws)
    shutil.copy(SCOTO, ws / "models" / "scoto.yaml")
    dest = ws / "results" / NAME / "spheno"
    (dest / "hb5").mkdir(parents=True)
    (dest / f"SPheno.spc.{NAME}").write_text(SPC, encoding="utf-8")
    for f in DATA.iterdir():
        shutil.copy(f, dest / "hb5" / f.name)
    make_higgstools(tmp_path / "ht")
    r = run("init", ws, "--higgstools-src", tmp_path / "ht", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "tools/HiggsTools" in r.stdout and "Warning" not in r.stdout
    return ws


@pytest.mark.posix_shell
def test_init_records_datasets_and_python(work, tmp_path):
    cfg = yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8"))
    assert cfg["higgstools"] == "tools/HiggsTools"
    assert cfg["higgstools_python"] == str(tmp_path / "ht" / "venv" / "bin" / "python")
    assert (work / "tools" / "HiggsTools" / "hbdataset" / "data.json").is_file()
    assert (work / "tools" / "HiggsTools" / "hsdataset").is_dir()
    r = run("init", work, "--higgstools-src", tmp_path / "ht", cwd=tmp_path)          # already there
    assert r.returncode == 3 and "--force" in r.stdout + r.stderr
    (tmp_path / "bare").mkdir()
    (tmp_path / "bare" / "hbdataset").mkdir()
    r = run("init", work, "--higgstools-src", tmp_path / "bare", "--force", cwd=tmp_path)
    assert r.returncode == 3 and "hsdataset" in r.stdout + r.stderr


@pytest.mark.posix_shell
def test_doctor_and_status_rows(work):
    r = run("doctor", "--json", "--workspace", work, cwd=work)
    rows = {x["name"]: x for x in json.loads(r.stdout)["checks"]} if r.stdout.lstrip().startswith("{") else \
        {x["name"]: x for x in json.loads(r.stdout)}
    assert rows["HiggsTools"]["status"] == "ok" and rows["HiggsTools"]["version"].startswith("1.3.0")
    from hepmate.workspace import load_workspace
    from hepmate import runinfo
    assert runinfo.program_versions(load_workspace(work), "higgstools")["HiggsTools"].startswith("1.3.0")


@pytest.mark.posix_shell
def test_higgstools_end_to_end(work, tmp_path):
    log = tmp_path / "calls.jsonl"
    r = run("higgstools", "models/scoto.yaml", cwd=work, env={"HT_FAKE_LOG": str(log)})
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert "HiggsTools 1.3.0" in out and "allowed (95 % C.L.)" in out and "h → Zγ" in out
    assert "observed ratio 0.84" in out
    s = json.loads((work / "results" / NAME / "higgstools" / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] and s["hb_allowed"] and s["neutral"] == ["25"] and s["point"] == "base"
    # the SM reference has the same 2 GeV mass uncertainty as the point: neither pays the mass measurement
    # (125.25 +- 0.17 GeV in the fake, as in HS dataset v1.1); before 16 Dec 2026 the reference paid 0.886
    assert s["hs_chi2_sm"] == pytest.approx(152.553)
    assert s["hs_delta_chi2"] == pytest.approx(200 * (1.0333967 - 1) ** 2, rel=1e-6)   # gamma gamma of SPheno kept
    top = {x["measurement"]: x for x in s["hs_top"]}
    assert "Higgs mass (ParticleDataGroup:2020ssz)" in top and "" not in top
    assert top["Higgs mass (ParticleDataGroup:2020ssz)"]["chi2_sm"] == pytest.approx(0.0)
    assert s["notes"] == ["zgamma_sm:25"] and s["mass_unc"] == 2.0
    call = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert call["calcggH"] is False and call["calcHgamgam"] is False and call["neutral"] == ["25"]
    assert call["data"]["effc_25_Zgam"] == 1.0 and call["data"]["dm_25"] == 2.0
    assert call["data"]["effc_25_gamgam"] == pytest.approx(1.0333967)
    # no theoretical uncertainty, for the point and for the reference: both pay the mass measurement
    r = run("higgstools", "models/scoto.yaml", "--mass-unc", "0", "--json", cwd=work)
    j = json.loads(r.stdout)
    assert j["returncode"] == 0 and j["summary"]["hs_chi2_sm"] == pytest.approx(152.553 + (0.16 / 0.17) ** 2)
    assert j["summary"]["hs_delta_chi2"] == pytest.approx(
        ((125.25 - 124.66781) / 0.17) ** 2 - (0.16 / 0.17) ** 2 + 200 * 0.0333967 ** 2, rel=1e-6)
    # recorded for hepmate status
    from hepmate.workspace import load_workspace
    from hepmate import runinfo
    st = runinfo.status(load_workspace(work), work / "models" / "scoto.yaml")
    row = next(x for x in st["rows"] if x["key"] == "higgstools")
    assert row["state"] == "ok" and row["point"] == "base" and row["stage"] == "HiggsTools"


@pytest.mark.posix_shell
def test_higgstools_needs_the_hb5_files(work):
    shutil.rmtree(work / "results" / NAME / "spheno" / "hb5")
    r = run("higgstools", "models/scoto.yaml", cwd=work)
    assert r.returncode == 2 and "SPHENOINPUT 76 = 2" in r.stdout + r.stderr and "spheno" in r.stdout + r.stderr
    r = run("higgstools", "models/scoto.yaml", "--point", "tev", cwd=work)
    assert r.returncode == 2 and "spheno_tev" in r.stdout + r.stderr


def test_the_sm_reference_follows_the_mass_uncertainty():
    """The SM reference of HiggsSignals gets the mass uncertainty of the point, once per value; a HiggsTools without
    setMassUnc keeps the reference without it and says so (note sm_reference_without_mass_unc)."""
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location("ht_run", ROOT / "hepmate" / "steps" / "higgstools_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class Part:
        def __init__(self, *a):
            self.dm = 0.0

        def setMass(self, m):
            self.m = m

        def setMassUnc(self, dm):
            self.dm = dm

    class Pred:
        def addParticle(self, p):
            self.part = p
            return p

    HP = types.SimpleNamespace(Predictions=Pred, BsmParticle=Part, ECharge=types.SimpleNamespace(neutral="n"),
                               CP=types.SimpleNamespace(even="e"), smLikeEffCouplings="SM",
                               effectiveCouplingInput=lambda h, c: None)
    calls = []

    def signals(p):
        calls.append(p.part.dm)
        return (max(0.0, abs(p.part.m - 125.25) - p.part.dm) / 0.17) ** 2

    state = {"HP": HP, "signals": signals, "sm_mass": 125.09}
    assert mod._sm_reference(state, 2.0)["chi2"] == 0.0
    assert mod._sm_reference(state, None)["chi2"] == pytest.approx((0.16 / 0.17) ** 2)
    assert mod._sm_reference(state, 2.0)["unc_set"] and calls == [2.0, 0.0]        # kept, not computed again
    del Part.setMassUnc
    pred, ok = mod._sm_prediction(HP, 125.09, 2.0)
    assert not ok and pred.part.dm == 0.0
    info = {1812251: {"reference": "", "cite_key": "ParticleDataGroup:2020ssz", "mass": True}}
    meas = types.SimpleNamespace(reference=lambda: "", citeKey=lambda: "", id=lambda: 1812251)
    assert mod._measurement_name(meas, info) == "Higgs mass (ParticleDataGroup:2020ssz)"
    assert mod._measurement_name(types.SimpleNamespace(reference=lambda: "", id=lambda: 7)) == "id 7"


def test_higgstools_without_the_tool(tmp_path):
    from hepmate.workspace import create_workspace
    create_workspace(tmp_path / "w")
    shutil.copy(SCOTO, tmp_path / "w" / "models" / "scoto.yaml")
    r = run("higgstools", "models/scoto.yaml", cwd=tmp_path / "w")
    assert r.returncode == 2 and "--higgstools-src" in r.stdout + r.stderr
    from hepmate import pipeline
    st = pipeline.BY_NAME["higgstools"]
    assert st.needs == ("spheno",) and st.tool == "higgstools" and "higgstools" in pipeline.BASE_STAGES


def test_charged_scalars_get_zero_production_files(tmp_path):
    """SARAH's SPheno writes no production cross sections of charged scalars, and readHB5Datafiles needs them
    (12 Dec 2026, 2HDM): they are written with zeros, as many columns as HiggsTools reads."""
    from hepmate.steps.higgstools_run import _fill_charged
    (tmp_path / "MHplus_GammaTot.dat").write_text("1 400.0 2.5\n")
    (tmp_path / "LEP_HpHm_CS_ratios.dat").write_text("1 0.7\n")        # a file that exists is kept
    made = _fill_charged(str(tmp_path) + "/", ["25", "35", "36"], ["37"])
    assert made == ["LHC8_Hplus_hadCS", "LHC13_Hplus_hadCS"]
    assert (tmp_path / "LEP_HpHm_CS_ratios.dat").read_text() == "1 0.7\n"
    cols = (tmp_path / "LHC13_Hplus_hadCS.dat").read_text().split()
    assert cols[0] == "1" and len(cols) == 1 + 9 * 1 + 1 * 3 and set(cols[1:]) == {"0"}
    assert _fill_charged(str(tmp_path) + "/", ["25"], []) == []


def test_invisible_br_of_the_higgs_from_the_decays_of_spheno():
    """14 Dec 2026: SPheno's BR_H_NP.dat has 0 for h -> S S (singlet dark matter at 62 GeV, BR 2.3e-4 in the
    spectrum); HEPmate takes it from the DECAY blocks: light neutrinos and new neutral states of zero width."""
    import importlib.util
    from hepmate.steps import higgstools as ht
    spc = ("Block MASS\n   25 1.2584E+02 # hh\n 1001 6.197E+01 # s\n 1002 3.0E+02 # chi\n"
           "DECAY 25 3.9E-03 # hh\n   5.8E-01 2 5 -5\n   2.3E-04 2 1001 1001\n   1.0E-05 2 12 -12\n"
           "   4.0E-02 2 1002 1001\n"
           "DECAY 1001 0.0 # s\nDECAY 1002 1.0E-02 # chi\n   1.0 2 1001 22\n")
    assert ht.invisible_brs(spc, ["25"], [1001, 1002]) == {"25": pytest.approx(2.4e-4)}
    assert ht.invisible_brs(spc, ["25"], []) == {"25": pytest.approx(1.0e-5)}       # neutrinos only
    spec = importlib.util.spec_from_file_location("ht_run", ht.Path(ht.__file__).with_name("higgstools_run.py"))
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    notes = []
    row = {"m_25": 125.84, "br_25_directInv": 0.0}
    assert run._set_invisible(row, {"25": 2.4e-4}, notes) == {"25": "br_25_directInv"}
    assert row["br_25_directInv"] == pytest.approx(2.4e-4) and notes == ["invisible_br:25:0.00024"]
    row, notes = {"m_25": 125.84}, []
    run._set_invisible(row, {"25": 2.4e-4}, notes)
    assert row["br_25_directInv"] == pytest.approx(2.4e-4)
    assert "invisible" in ht.note_text(notes[0]) and "25" in ht.note_text(notes[0])
    from hepmate.spec import load_model
    assert ht.neutral_bsm_pdgs(load_model(str(ROOT / "examples" / "singlet_dm.yaml"))) == [1001]
