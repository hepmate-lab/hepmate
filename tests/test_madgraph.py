"""MadGraph step with a fake MadGraph (bin/mg5_aMC reads the script and prints a cross section)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.steps.madgraph import (script_text, parse_output, compare, install_copy, sanitise_param_card,
                                    card_rejection)
from hepmate.workspace import init_workspace, load_workspace

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"

FAKE_MG = r'''#!/usr/bin/env python3
import sys, os
lines = open(sys.argv[1]).read().splitlines()
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
model = next(l.split()[2] for l in lines if l.startswith("import model"))
assert os.path.isfile(os.path.join(root, "models", model, "particles.py")), "model not installed"
proc = next(l.split()[1] for l in lines if l.startswith("output"))
os.makedirs(os.path.join(proc, "Cards"), exist_ok=True)
card = next(l for l in lines if l.endswith("param_card.dat"))
assert os.path.isfile(card)
# like models/check_param_card.py: any line starting with "decay" is a DECAY header
seen = {}
for l in open(card):
    w = l.split()
    if w and w[0].lower().startswith("decay"):
        pdg = abs(int(w[1]))
        if pdg in seen:
            print("ERROR: Current param_card is not valid. We are going to use the default one. ")
            print("ERROR: problem detected: decay (%d,) is already define to %s impossible to assign %d %s "
                  % (pdg, seen[pdg], pdg, w[2]))
            print("     Cross-section :   0.123 +- 0.001 pb")      # computed with the default card
            sys.exit(0)
        seen[pdg] = w[2]
gen = next(l for l in lines if l.startswith("generate"))
if "nonsense" in gen:
    print("InvalidCmd : No particle nonsense in model"); sys.exit(0)
open("py.py", "w").write("history\n")
print("  === Results Summary for run: run_01 tag: tag_1 ===")
print("     Cross-section :   0.0006561 +- 1.2e-06 pb")
print("     Nb of events :  10000")
'''


SPC_1L = """# SPheno spectrum with one-loop decays
Block MASS  # Mass spectrum
   1001     2.02536074E+02  # etR
   1003     2.39085434E+02  # etp
DECAY         4     3.85175679E-13   # Fc_2
#    BR                NDA      ID1      ID2
     1.00000000E+00    2        3       24   # BR(Fc_2 -> Fc_1 VWp )
DECAY1L         4     2.25207414E-26   # Fc_2
#    BR                NDA      ID1      ID2
     1.00000000E+00    2        3       24   # BR(Fc_2 -> Fc_1 VWp )
DECAY      1003     1.00000000E-02   # etp
     1.00000000E+00    2     1001      -11   # BR(etp -> etR e+)
decay1l    1003     1.10000000E-02   # etp
     1.00000000E+00    2     1001      -11   # BR(etp -> etR e+)
Block SPhenoLowEnergy  # low energy observables
    701     1.57000000E-09   # BR(mu->e gamma)
"""


@pytest.fixture
def setup(tmp_path):
    codes = tmp_path / "codes"
    sarah = codes / "SARAH"
    (sarah / "Models").mkdir(parents=True)
    (sarah / "SARAH.m").write_text("(* fake *)\n", encoding="utf-8")
    spheno = codes / "SPheno"
    spheno.mkdir()
    mg = codes / "MG5_aMC_v3_4_2"
    (mg / "bin").mkdir(parents=True)
    (mg / "models").mkdir()
    (mg / "input").mkdir()
    (mg / "input" / "mg5_configuration.txt").write_text("# lhapdf = lhapdf-config\n", encoding="utf-8")
    (mg / "bin" / "mg5_aMC").write_text(FAKE_MG, encoding="utf-8")
    (mg / "bin" / "mg5_aMC").chmod(0o755)
    (mg / "MyOldProcess" / "Cards").mkdir(parents=True)
    (mg / "MyOldProcess" / "Cards" / "proc_card_mg5.dat").write_text("generate p p > t t~\n", encoding="utf-8")
    ws = tmp_path / "ws"
    init_workspace(ws, sarah, spheno)
    ufo = ws / "tools" / "SARAH" / "Output" / "ScotogenicHM" / "EWSB" / "UFO"
    ufo.mkdir(parents=True)
    (ufo / "particles.py").write_text("# fake UFO\n", encoding="utf-8")
    spc = tmp_path / "param_card.dat"
    spc.write_text("Block MASS\n 1001 4.454197e+02 # etr\n", encoding="utf-8")
    spc1l = tmp_path / "SPheno.spc.loop"
    spc1l.write_text(SPC_1L, encoding="utf-8")
    return {"ws": ws, "mg": mg, "spc": spc, "spc1l": spc1l, "codes": codes}


def cli(args, cwd):
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": str(REPO)})


def snapshot(folder):
    return sorted((str(p.relative_to(folder)), p.stat().st_mtime) for p in folder.rglob("*"))


def test_script_and_parsing():
    t = script_text("M", "p p > etr etp", "/w/proc", "/w/param_card.dat", 6500, 10000, ["ptj 20"])
    assert t.splitlines()[:6] == ["set automatic_html_opening False --no_save",
                                  "set auto_convert_model True --no_save", "import model M",
                                  "generate p p > etr etp", "output /w/proc -f", "launch /w/proc -n run_01"]
    assert "/w/param_card.dat" in t and "set ebeam1 6500" in t and "set ptj 20" in t
    assert "set global_flag -std=legacy" in t and "-O" not in t.split("global_flag")[1].splitlines()[0]
    assert parse_output("Cross-section :   6.559e-04 +- 1.1e-06 pb") == (6.559e-4, 1.1e-6)
    n, rel, ok = compare((6.561e-4, 1.2e-6), (6.559e-4, 1.1e-6))
    assert ok and n < 1.5
    assert not compare((7.0e-4, 1e-6), (6.559e-4, 1.1e-6))[2]


def test_copy_leaves_out_processes(setup, tmp_path):
    rep = install_copy(setup["mg"], tmp_path / "MG5copy")
    assert rep["skipped"] == ["MyOldProcess"]
    assert (tmp_path / "MG5copy" / "bin" / "mg5_aMC").exists()


def test_madgraph_step(setup):
    ws = setup["ws"]
    p = cli(["init", str(ws), "--madgraph-src", str(setup["mg"])], ws)
    assert p.returncode == 0, p.stderr
    assert load_workspace(ws).madgraph == (ws / "tools" / "MG5").resolve()
    before = snapshot(setup["codes"])
    p = cli(["madgraph", str(SCOTO), "--process", "p p > etr etp", "--spc", str(setup["spc"]),
             "--reference", "6.559e-4+-1.1e-6"], ws)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "σ = 6.5610e-04 ± 1.2e-06 pb" in p.stdout and "✓" in p.stdout
    res = ws / "results" / "ScotogenicHM" / "madgraph" / "p_p_etr_etp"
    assert (res / "param_card.dat").exists() and (res / "proc" / "Cards").is_dir()
    assert (res / "py.py").exists()                       # MadGraph's history stays inside
    assert json.loads((res / "summary.json").read_text(encoding="utf-8"))["reference"]["ok"]
    assert (ws / "tools" / "MG5" / "models" / "ScotogenicHM" / ".hepmate").exists()
    assert snapshot(setup["codes"]) == before            # nothing written outside the workspace
    # a reference that disagrees
    p = cli(["madgraph", str(SCOTO), "--process", "p p > etr etp", "--spc", str(setup["spc"]),
             "--reference", "7.0e-4+-1e-6"], ws)
    assert p.returncode == 1 and "✗" in p.stdout


def test_madgraph_errors(setup):
    ws = setup["ws"]
    p = cli(["madgraph", str(SCOTO), "--process", "p p > etr etp", "--spc", str(setup["spc"])], ws)
    assert p.returncode == 2 and "--madgraph-src" in p.stderr
    cli(["init", str(ws), "--madgraph-src", str(setup["mg"])], ws)
    p = cli(["madgraph", str(SCOTO), "--process", "p p > nonsense", "--spc", str(setup["spc"])], ws)
    assert p.returncode == 1 and "No particle nonsense" in p.stdout


def test_sanitise_param_card():
    text, rep = sanitise_param_card(SPC_1L)
    assert "DECAY1L" not in text and "decay1l" not in text and "2.25207414E-26" not in text
    assert "DECAY         4     3.85175679E-13" in text and "DECAY      1003" in text
    assert "Block SPhenoLowEnergy" in text and "701     1.57000000E-09" in text    # blocks after it survive
    assert text.count("BR(etp -> etR e+)") == 1
    assert rep == {"dropped": ["DECAY1L 4", "decay1l 1003"], "duplicates": [], "identical": []}
    text2, rep2 = sanitise_param_card("DECAY 25 4e-3\n 1.0 2 5 -5\nDECAY -25 5e-3\n 1.0 2 4 -4\nBlock MASS\n 25 125\n")
    assert rep2["duplicates"] == [25] and "5e-3" not in text2 and "Block MASS" in text2
    clean, rep3 = sanitise_param_card("Block MASS\n 25 125\nDECAY 25 4e-3\n")
    assert clean == "Block MASS\n 25 125\nDECAY 25 4e-3\n" and rep3 == {"dropped": [], "duplicates": [], "identical": []}
    # SPheno's DECAY 0 blocks of states without a PDG code: same (zero) width, accepted by MadGraph, not reported
    text4, rep4 = sanitise_param_card("DECAY 0 0.0E+00 # a\nDECAY 0 0.00000000E+00 # b\nDECAY 0 0.0 # c\n")
    assert rep4 == {"dropped": [], "duplicates": [], "identical": [0, 0]} and text4 == "DECAY 0 0.0E+00 # a\n"
    # the HiggsBounds blocks of SPHENOINPUT 520 = 1 (value first): MadGraph read "h Z Z" and "h Z gamma" as one
    # entry and rejected the card (SARAH 4.15.5, 18 Dec 2026); the blocks after them stay
    hb = ("Block HiggsCouplingsBosons # \n    1.00000000E+00        3             25        23        23 # h_1 Z Z\n"
          "    0.00000000E+00        3             25        23        22 # h_1 Z gamma\n"
          "Block HiggsCouplingsFermions # \n    1.0 0.0     3      25     5     5 # h_1 b b\n"
          "Block EFFHIGGSCOUPLINGS # \n        25           22           22     0.30451407E-04 # H-Photon-Photon\n")
    text5, rep5 = sanitise_param_card(hb)
    assert "HiggsCouplings" not in text5 and "h_1 Z gamma" not in text5 and "0.30451407E-04" in text5
    assert rep5["dropped"] == ["Block HiggsCouplingsBosons", "Block HiggsCouplingsFermions"]


def test_card_rejection():
    assert card_rejection("ERROR: Current param_card is not valid. We are going to use the default one.\n"
                          "ERROR: problem detected: decay (4,) is already define to 3.8e-13 impossible to assign 4 2.2e-26") \
        == (True, "decay (4,) is already define to 3.8e-13 impossible to assign 4 2.2e-26")
    assert card_rejection("Cross-section : 1 +- 0.1 pb") == (False, None)


def test_madgraph_drops_decay1l(setup):
    ws = setup["ws"]
    cli(["init", str(ws), "--madgraph-src", str(setup["mg"])], ws)
    p = cli(["madgraph", str(SCOTO), "--process", "p p > etr etp", "--spc", str(setup["spc1l"])], ws)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "DECAY1L" in p.stdout and "σ = 6.5610e-04" in p.stdout
    res = ws / "results" / "ScotogenicHM" / "madgraph" / "p_p_etr_etp"
    assert "DECAY1L" not in (res / "param_card.dat").read_text(encoding="utf-8")
    assert "DECAY1L" in setup["spc1l"].read_text(encoding="utf-8")                 # the spectrum itself is not touched
    s = json.loads((res / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] and s["param_card_fixes"]["dropped"] == ["DECAY1L 4", "decay1l 1003"]
    assert "Warning" not in p.stdout


def test_rejected_card_is_a_failure(setup, monkeypatch):
    """If MadGraph still refuses the card it runs with the UFO defaults: no cross section is reported."""
    import hepmate.steps.madgraph as mg
    monkeypatch.setattr(mg, "sanitise_param_card", lambda text: (text, {"dropped": [], "duplicates": []}))
    ws = setup["ws"]
    cli(["init", str(ws), "--madgraph-src", str(setup["mg"])], ws)
    res = ws / "results" / "ScotogenicHM" / "madgraph" / "p_p_etr_etp"
    res.mkdir(parents=True)
    card = res / "param_card.dat"
    mg_dir = ws / "tools" / "MG5"
    mg.write_param_card(setup["spc1l"], card)                     # unsanitised, thanks to the patch
    script = res / "run.mg5"
    script.write_text(script_text("ScotogenicHM", "p p > etr etp", (res / "proc").resolve(), card.resolve()), encoding="utf-8")
    (mg_dir / "models" / "ScotogenicHM").mkdir(parents=True, exist_ok=True)
    (mg_dir / "models" / "ScotogenicHM" / "particles.py").write_text("# fake UFO\n", encoding="utf-8")
    r = mg.run(mg_dir, script.resolve(), res)
    assert r["xs"] == (0.123, 0.001) and not r["ok"] and r["card_rejected"]
    assert r["card_cause"].startswith("decay (4,) is already define")


def test_failure_writes_summary(setup):
    ws = setup["ws"]
    cli(["init", str(ws), "--madgraph-src", str(setup["mg"])], ws)
    p = cli(["madgraph", str(SCOTO), "--process", "p p > nonsense", "--spc", str(setup["spc"])], ws)
    assert p.returncode == 1
    s = json.loads((ws / "results" / "ScotogenicHM" / "madgraph" / "p_p_nonsense" / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] is False and any("No particle nonsense" in e for e in s["errors"]) and "xs_pb" not in s
