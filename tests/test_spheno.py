import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest

from hepmate import load_model
from hepmate import slha
from hepmate.steps import spheno as sp
from hepmate.sarah_gen import render_spheno, bsm_states, _mnum, spheno_info

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
SCOTO = os.path.join(EX, "scotogenic.yaml")


@pytest.fixture(scope="module")
def model():
    return load_model(SCOTO)


# ------------------------------------------------------------------ SPheno.m
def test_spheno_m_structure(model):
    t = render_spheno(model)
    for line in [
        "OnlyLowEnergySPheno = True;",
        "MINPAR = {{1, lambda1Input}, {2, lambda2Input}, {3, lambda3Input}, "
        "{4, lambda4Input}, {5, lambda5Input}, {6, mEt2Input}};",
        "ParametersToSolveTadpoles = {mH2};",
        "{Yn, LHInput[Yn]}",
        "{Mn, LHInput[Mn]}",
        "{v, vSM}", "{Yu, YuSM}", "{Yd, YdSM}", "{Ye, YeSM}", "{g1, g1SM}", "{g2, g2SM}", "{g3, g3SM}",
        "ListDecayParticles = {Fu, Fe, Fd, Fv, VZ, VWp, hh, Chi, etR, etI, etp};",
        'ListDecayParticles3B = {{Fu, "Fu.f90"}, {Fe, "Fe.f90"}, {Fd, "Fd.f90"}};',
        "lambda5Input -> 8*^-11",
    ]:
        assert line in t, line
    # the SM Yukawas are fixed by matching, not read as input
    assert "{Yu, LHInput" not in t and "mH2Input" not in t


def test_spheno_info(model):
    info = spheno_info(model)
    assert info["tadpoles"] == ["mH2"] and info["matrices"] == ["Yn", "Mn"]


def test_mnum():
    assert _mnum(8e-11) == "8*^-11"
    assert _mnum(0.26) == "0.26"
    assert _mnum(185000.0) == "185000"
    assert _mnum(-0.5) == "-0.5"
    assert _mnum(1.85e-5) == "1.85*^-5"


def test_bsm_states(model):
    st = {s["name"]: s for s in bsm_states(model)}
    assert st["etR"]["pdg"] == [1001] and st["etI"]["pdg"] == [1002] and st["etp"]["pdg"] == [1003]
    assert st["X0"]["pdg"] == [1012, 1014, 1016] and st["X0"]["dirac"] == "Chi"


# ---------------------------------------------------------------------- SLHA
TEMPLATE = """\
Block MODSEL # Select model
   1    1    # ModelType
Block MINPAR # Input parameters
   1  2.60000000E-01  # lambda1Input
   2  5.00000000E-01  # lambda2Input
   5  8.00000000E-11  # lambda5Input
   6  1.85000000E+05  # mEt2Input
Block SPhenoInput   # SPheno specific input
   1  -1   # error level
  11   1   # calculate branching ratios
  50   1   # Majorana phases: use only positive masses
Block MNIN   # Mn
  1  1  3.45000000E+02   # Mn(1,1)
  1  2  0.00000000E+00   # Mn(1,2)
  2  2  4.80000000E+03   # Mn(2,2)
"""

SPECTRUM = """\
# SPheno spectrum
Block SPINFO
     1   SPheno     # spectrum calculator
     4   Warning: something odd # warnings
Block MASS
        25     1.25000000E+02   # hh
      1001     2.00000000E+02   # etR
      1002     2.00100000E+02   # etI
      1003     1.95000000E+02   # etp
      1012     3.45000000D+02   # Chi_1
Block UVMIX Q= 1.0E+03
  1  1  7.0E-01  # Re(U(1,1))
  1  2  7.1E-01  # Re(U(1,2))
DECAY      1003     1.00000000E-05   # Gamma(etp)
     6.00000000E-01    2     1001      24   # BR(etp -> etR W+)
     4.00000000E-01    2     1002      24   # BR(etp -> etI W+)
"""


def test_slha_parse():
    spc = slha.parse(SPECTRUM)
    m = spc.masses()
    assert m[25] == 125.0 and m[1003] == 195.0 and m[1012] == 345.0     # 'D' exponent accepted
    assert spc.get("SPINFO", 1) == "SPheno"
    assert spc.matrix("UVMIX") == [[0.7, 0.71]]
    d = spc.decays[1003]
    assert d["width"] == pytest.approx(1e-5)
    assert d["channels"] == [(0.6, [1001, 24]), (0.4, [1002, 24])]


def test_slha_set_entries():
    t = slha.set_entries(TEMPLATE, "minpar", {(5,): 1e-10})
    assert "1.00000000E-10" in t and "# lambda5Input" in t                    # comment kept
    spc = slha.parse(t)
    assert spc.get("MINPAR", 5) == 1e-10 and spc.get("MINPAR", 1) == 0.26      # others untouched
    t2 = slha.set_entries(TEMPLATE, "SPhenoInput", {(50,): 0})
    assert slha.parse(t2).get("SPHENOINPUT", 50) == 0 and "# Majorana phases" in t2
    t3 = slha.set_entries(TEMPLATE, "MNIN", {(2, 2): 6800.0, (3, 3): 1.0})      # replace + append
    spc3 = slha.parse(t3)
    assert spc3.get("MNIN", 2, 2) == 6800.0 and spc3.get("MNIN", 3, 3) == 1.0
    assert spc3.get("MNIN", 1, 1) == 345.0
    t4 = slha.set_entries(TEMPLATE, "EXTRA", {(1,): 2.0})                       # new block
    assert slha.parse(t4).get("EXTRA", 1) == 2.0


def test_parse_assignment():
    assert sp.parse_assignment("MINPAR.5=8e-11") == ("MINPAR", (5,), 8e-11)
    assert sp.parse_assignment("sphenoinput.50=0") == ("SPHENOINPUT", (50,), 0)
    assert sp.parse_assignment("YNIN.1.2=-0.01") == ("YNIN", (1, 2), -0.01)
    with pytest.raises(ValueError):
        sp.parse_assignment("MINPAR 5 = 1")


# ---------------------------------------------- runner with a fake SPheno tree
FAKE_BIN = """#!/bin/sh
cp "$1" "$2.in"
printf 'Block MASS\\n 25 1.25E+02 # hh\\n 1001 2.00E+02 # etR\\n 1003 1.95E+02 # etp\\n 1012 3.45E+02 # Chi_1\\n' > "$2"
echo "fake SPheno done"
"""


@pytest.fixture
def fake_tree(tmp_path):
    sarah = tmp_path / "SARAH"
    out = sarah / "Output" / "ScotogenicHM" / "EWSB" / "SPheno"
    (out / "Input_Files").mkdir(parents=True)
    (out / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (out / "SPheno_stuff.f90").write_text("! fake source\n", encoding="utf-8")
    spheno = tmp_path / "SPheno"
    spheno.mkdir()
    fake = tmp_path / "fake_spheno.sh"
    fake.write_text(FAKE_BIN, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (spheno / "Makefile").write_text(
        f"all:\n\t@mkdir -p bin\n\t@cp {fake} bin/SPheno$(Model)\n\t@test -f $(Model)/SPheno_stuff.f90\n", encoding="utf-8")
    return sarah, spheno


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_build_prepare_run(fake_tree):
    sarah, spheno = fake_tree
    b = sp.build_spheno("ScotogenicHM", sarah, spheno)
    assert b["returncode"] == 0 and b["built"]
    assert (spheno / "ScotogenicHM" / "SPheno_stuff.f90").exists()
    inp = sp.prepare_input("ScotogenicHM", spheno,
                           [sp.parse_assignment("MINPAR.5=1e-9"), sp.parse_assignment("SPHENOINPUT.50=0")])
    r = sp.run_spheno("ScotogenicHM", spheno, inp)
    assert r["ok"] and r["returncode"] == 0
    assert r["slha"].masses()[1003] == 195.0
    sent = slha.parse((spheno / "SPheno.spc.ScotogenicHM.in").read_text(encoding="utf-8"))   # what the "binary" received
    assert sent.get("MINPAR", 5) == 1e-9 and sent.get("SPHENOINPUT", 50) == 0


# the lines of SARAH 4.15.5 for a 2 x 3, a square and a 3 x 2 complex matrix, and a vector
READ_LINES = """   Else If (read_line(7:9).Eq."YIN") Then
    Call ReadMatrixC(99,2,3,YIN,0, "YIN",kont)
   Else If (read_line(7:11).Eq."IMYIN") Then
    Call ReadMatrixC(99,2,2,YIN,1, "YIN",kont)
    Call ReadMatrixC(99,3,3,YeIN,0, "YeIN",kont)
    Call ReadMatrixC(99,3,3,YeIN,1, "YeIN",kont)
    Call ReadMatrixC(99,3,2,hIN,0, "hIN",kont)
    Call ReadMatrixC(99,3,3,hIN,1, "hIN",kont)
    Call ReadVectorC(99,2,y1IN,1, "y1IN",kont)
 Subroutine ReadMatrixC(io, nmax1, nmax2, mat, ic, mat_name, kont, fill)
"""


def test_imaginary_part_of_a_non_square_matrix(tmp_path):
    """SARAH writes the number of rows twice for the imaginary part: SPheno stopped at column 3 of a 2 x 3 Yukawa
    (26 Dec 2026). Only those calls change, and code without the error (or corrected before) is not written again."""
    f = tmp_path / "InputOutput_M.f90"
    f.write_text(READ_LINES, encoding="utf-8")
    assert sp.fix_complex_matrices(tmp_path, "M") == [{"matrix": "Y", "wrong": "2x2", "right": "2x3"},
                                                      {"matrix": "h", "wrong": "3x3", "right": "3x2"}]
    want = READ_LINES.replace("2,2,YIN,1", "2,3,YIN,1").replace("3,3,hIN,1", "3,2,hIN,1")
    assert f.read_text(encoding="utf-8") == want
    before = f.stat().st_mtime_ns
    assert sp.fix_complex_matrices(tmp_path, "M") == [] and f.stat().st_mtime_ns == before
    assert sp.fix_complex_matrices(tmp_path, "Other") == []


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_build_corrects_only_its_copy(fake_tree):
    sarah, spheno = fake_tree
    src = sp.sarah_output_dir(sarah, "ScotogenicHM") / "InputOutput_ScotogenicHM.f90"
    src.write_text(READ_LINES, encoding="utf-8")
    b = sp.build_spheno("ScotogenicHM", sarah, spheno)
    assert [x["matrix"] for x in b["fixes"]] == ["Y", "h"]
    assert "2,3,YIN,1" in (spheno / "ScotogenicHM" / src.name).read_text(encoding="utf-8")
    assert src.read_text(encoding="utf-8") == READ_LINES                # SARAH's output is not touched


FAKE_SHORT_NAMES = """#!/bin/sh
# like SPheno: a file name is cut at 120 characters
in=$(printf %s "$1" | cut -c1-120); out=$(printf %s "$2" | cut -c1-120)
[ -f "$in" ] || { echo " File $in does not exist"; exit 0; }
printf 'Block MASS\\n 25 1.25E+02 # hh\\n' > "$out"
echo "$1|$2" > args.txt
"""


@pytest.mark.posix_shell
def test_run_with_long_paths(tmp_path):
    """SPheno keeps 120 characters of a file name (a profile with a long label in work/w1 lost its input on
    7 Dec 2026): long paths are passed as short names in SPheno's folder, and the spectrum ends where asked."""
    spheno = tmp_path / "SPheno"
    (spheno / "bin").mkdir(parents=True)
    exe = spheno / "bin" / "SPhenoScotogenicHM"
    exe.write_text(FAKE_SHORT_NAMES, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    deep = tmp_path / ("x" * 60) / ("y" * 60) / "work" / "w1"
    deep.mkdir(parents=True)
    inp = deep / "LesHouches.in.ScotogenicHM"
    inp.write_text("Block MODSEL\n", encoding="utf-8")
    r = sp.run_spheno("ScotogenicHM", spheno, inp, deep / "SPheno.spc.ScotogenicHM")
    assert r["ok"] and (deep / "SPheno.spc.ScotogenicHM").is_file() and r["slha"].masses()[25] == 125.0
    sent_in, sent_out = (spheno / "args.txt").read_text(encoding="utf-8").strip().split("|")
    assert sent_in.startswith("hm_in_") and sent_out.startswith("hm_out_")
    assert not list(spheno.glob("hm_*"))                     # nothing left in SPheno's folder
    short = tmp_path / "w"
    short.mkdir()
    (short / "in").write_text("Block MODSEL\n", encoding="utf-8")
    assert sp.run_spheno("ScotogenicHM", spheno, short / "in", short / "out")["ok"]
    assert (spheno / "args.txt").read_text(encoding="utf-8").strip() == f"{short / 'in'}|{short / 'out'}"


def test_build_without_sarah_output(tmp_path):
    with pytest.raises(FileNotFoundError, match="run SARAH first"):
        sp.build_spheno("ScotogenicHM", tmp_path, tmp_path)


def test_run_without_binary(tmp_path):
    with pytest.raises(FileNotFoundError, match="build SPheno first"):
        sp.run_spheno("ScotogenicHM", tmp_path, tmp_path / "in")


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_cli_pipeline(fake_tree):
    sarah, spheno = fake_tree
    repo = os.path.join(os.path.dirname(__file__), "..")
    # cwd outside the repository, so that a work folder around it is not found
    r = subprocess.run([sys.executable, "-m", "hepmate", "spheno", SCOTO, "--spheno-dir", str(spheno),
                        "--sarah-dir", str(sarah), "--build", "--run", "--set", "MINPAR.5=1e-9"],
                       cwd=sarah.parent, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONPATH": os.path.abspath(repo)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "etR" in r.stdout and "N_1" in r.stdout and "345" in r.stdout
    sent = slha.parse((spheno / "SPheno.spc.ScotogenicHM.in").read_text(encoding="utf-8"))
    assert sent.get("MNIN", 1, 1) == 300 and sent.get("MNIN", 3, 3) == 500       # from the YAML
    assert sent.get("IMYNIN", 3, 1) == pytest.approx(4.17182e-2)              # block appended
    assert sent.get("SPHENOINPUT", 50) == 0 and sent.get("MINPAR", 5) == 1e-9   # YAML + --set


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_spheno_overwrite_guard(fake_tree):
    sarah, spheno = fake_tree
    own = spheno / "ScotogenicHM"
    own.mkdir()
    (own / "my_module.f90").write_text("! hand-made\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="--force"):
        sp.build_spheno("ScotogenicHM", sarah, spheno)
    assert not (own / "SPheno_stuff.f90").exists()                 # nothing copied
    b = sp.build_spheno("ScotogenicHM", sarah, spheno, force=True)
    assert b["built"] and b["backup"] and (Path(b["backup"]) / "my_module.f90").exists()
    b2 = sp.build_spheno("ScotogenicHM", sarah, spheno)            # now it carries the marker
    assert b2["built"] and b2["backup"] is None


def test_yaml_assignments(model):
    a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}
    assert a[("SPHENOINPUT", (50,))] == 0 and a[("SPHENOINPUT", (77,))] == 1 and a[("MNIN", (2, 2))] == 400 and a[("MNIN", (1, 2))] == 0


def test_modsel_defaults_to_low_scale_input_and_can_be_overridden(model):
    a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}
    assert a[("MODSEL", (1,))] == 0
    model.sarah["spheno"]["input"]["MODSEL"] = {1: 1}
    try:
        a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}
        assert a[("MODSEL", (1,))] == 1
    finally:
        del model.sarah["spheno"]["input"]["MODSEL"]


def test_sphenoinput_78_defaults_to_1_and_can_be_overridden(model):
    a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}
    assert a[("SPHENOINPUT", (78,))] == 1 and a[("SPHENOINPUT", (50,))] == 0
    assert a[("SPHENOINPUT", (55,))] == 1                            # loop-corrected masses
    assert a[("SPHENOINPUT", (522,))] == 0                           # running masses in the loops [spheno.hgg]
    model.sarah["spheno"]["input"]["SPHENOINPUT"][78] = 0
    try:
        a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}     # later entries win
        assert a[("SPHENOINPUT", (78,))] == 0
    finally:
        del model.sarah["spheno"]["input"]["SPHENOINPUT"][78]


def test_sarahs_pole_masses_in_loops_put_back_by_the_yaml_are_flagged(model):
    """HEPmate sets SPHENOINPUT 522 = 0; a YAML that puts SARAH's default (1) back gets spheno.hgg."""
    from hepmate import limitations as lim
    assert "spheno.hgg" not in dict(lim.for_model(model))
    model.sarah["spheno"]["input"]["SPHENOINPUT"][522] = 1
    try:
        assert dict(lim.for_model(model))["spheno.hgg"] == "SPHENOINPUT 522 = 1"
        a = {(b, k): v for b, k, v in sp.yaml_assignments(model)}
        assert a[("SPHENOINPUT", (522,))] == 1                       # the YAML wins over the default
    finally:
        del model.sarah["spheno"]["input"]["SPHENOINPUT"][522]


def test_prepare_input_switches_on_cp_phases(tmp_path):
    """Non-zero IM...IN blocks -> MODSEL 5 = 2 (SARAH's SPheno ignores them otherwise), unless MODSEL 5
    is set explicitly; no change for real inputs."""
    from hepmate.steps import spheno as sp
    from hepmate import slha
    tpl = tmp_path / "LesHouches.in.M"
    tpl.write_text("Block MODSEL #\n 1 1 # input scale\nBlock MINPAR #\n 1 0.25 # lam1\n"
                   "Block YNIN #\n 1 1 0.1 # Yn\nBlock IMYNIN #\n 1 1 0.0 # ImYn\n", encoding="utf-8")
    real = sp.prepare_input("M", tmp_path, [("MODSEL", (1,), 0)], out=tmp_path / "a", template=tpl)
    assert (5,) not in slha.read(real).blocks["MODSEL"]
    cplx = sp.prepare_input("M", tmp_path, [("IMYNIN", (1, 1), 1e-3)], out=tmp_path / "b", template=tpl)
    assert slha.read(cplx).blocks["MODSEL"][(5,)] == 2
    assert sp.complex_inputs(cplx.read_text(encoding="utf-8")) == ["IMYNIN"]
    forced = sp.prepare_input("M", tmp_path, [("IMYNIN", (1, 1), 1e-3), ("MODSEL", (5,), 0)],
                              out=tmp_path / "c", template=tpl)
    assert slha.read(forced).blocks["MODSEL"][(5,)] == 0


def test_ignored_imaginary_blocks():
    from hepmate.steps import spheno as sp
    msgs = " CP violation is switched off\n Ignoring block IMYn\n 2: Ignoring block IMYn\n RGE Running\n"
    assert sp.ignored_imaginary_blocks(msgs) == ["IMYN"]
    assert sp.ignored_imaginary_blocks(" RGE Running\n") == []


def test_mass_splittings_are_imposed_on_the_spectrum(tmp_path, model):
    import copy
    spc = tmp_path / "SPheno.spc.T"
    spc.write_text("Block MASS  # Mass spectrum\n"
                   "   9000001     9.59198834E+02  # FSig\n"
                   "      1012    -9.59129797E+02  # Chi\n"
                   "        25     1.25000000E+02  # hh\n", encoding="utf-8")
    m = copy.copy(model)
    m.sarah = {**model.sarah, "spheno": {**model.sarah.get("spheno", {}),
                                         "mass_splittings": [{"state": "FSig", "ref": 1012, "delta": 0.165}]}}
    changed = sp.apply_mass_splittings(m, spc)
    assert [(c[0], c[1]) for c in changed] == [("FSig", 9000001)]
    masses = slha.read(spc).masses()
    assert masses[9000001] == pytest.approx(959.129797 + 0.165) and masses[1012] == pytest.approx(-959.129797)
    assert "# FSig" in spc.read_text(encoding="utf-8")
    assert sp.apply_mass_splittings(model, spc) == []           # nothing set: file untouched
    bad = copy.copy(m)
    bad.sarah = {**m.sarah, "spheno": {"mass_splittings": [{"state": "Nope", "ref": 1012, "delta": 1}]}}
    with pytest.raises(ValueError):
        sp.apply_mass_splittings(bad, spc)


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_json_summary_of_this_run(fake_tree):
    """spheno --run writes summary.json (masses as printed, LFV, point); --json reports only a summary written by
    this run, from the folder of its point; the assistant gets a summary of it."""
    from hepmate.agent.summaries import summarize
    sarah, spheno = fake_tree
    work = sarah.parent
    (work / "workspace.yaml").write_text("sarah: SARAH\nspheno: SPheno\n", encoding="utf-8")
    fake = work / "fake_spheno.sh"
    fake.write_text(FAKE_BIN.replace('echo "fake SPheno done"',
                                     "printf 'Block FlavorKitLFV\\n 701 1.577E-13 # BR(mu->e gamma)\\n"
                                     " 901 1.554E-15 # BR(mu->3e)\\n' >> \"$2\"\n"
                                     'echo "fake SPheno done"'), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))}

    def run(*args):
        r = subprocess.run([sys.executable, "-m", "hepmate", "spheno", SCOTO, *args, "--json", "--lang", "en"],
                           cwd=work, capture_output=True, text=True, encoding="utf-8", env=env)
        return json.loads(r.stdout)

    out = run("--build", "--run")
    s = out["summary"]
    assert out["returncode"] == 0 and s["ok"] and s["point"] == "base"
    assert {"name": "etR", "pdg": 1001, "mass": 200.0} in s["masses"]
    assert s["lfv"] == {"BR(mu->egamma)": 1.577e-13, "BR(mu->3e)": 1.554e-15}
    assert [e["id"] for e in s["limitations"]] == ["spheno.lto3l"]         # docs/known-limitations.md
    assert out["results"].endswith("results/ScotogenicHM/spheno")
    tev = run("--run", "--point", "tev")
    assert tev["summary"]["point"] == "tev" and tev["results"].endswith("spheno_tev")
    old = run("--build")                                    # no --run: the summary of the earlier run is not shown
    assert old["summary"] is None and "no summary.json" in old["note"]
    a = summarize("spheno", out)
    assert a["verdict"] == "SPheno ran" and "etR (1001): 200" in a["masses_GeV"]
    assert a["lfv"] == ["BR(mu->egamma) = 1.577e-13", "BR(mu->3e) = 1.554e-15"]
    assert a["limitations"][0].startswith("[spheno.lto3l] SPheno's BR(l->3l)")
    assert summarize("spheno", {"step": "spheno", "summary": {"model": "x"}}) is None     # old summary.json


@pytest.mark.posix_shell
def test_fortran_compiler_of_the_makefile(tmp_path, monkeypatch):
    """The SPheno 4.0.5 archive says F90 = ifort; without ifort and with gfortran, make gets F90=gfortran."""
    from hepmate.steps import spheno as sp
    (tmp_path / "Makefile").write_text("# compiler\nF90 = ifort\nModel = src\n", encoding="utf-8")
    have = {"gfortran"}
    monkeypatch.setattr(sp.shutil, "which", lambda name: f"/usr/bin/{name}" if name in have else None)
    assert sp.fortran_override(tmp_path) == {"makefile": "ifort", "used": "gfortran"}
    have.add("ifort")
    assert sp.fortran_override(tmp_path) is None
    have.clear()
    assert sp.fortran_override(tmp_path) is None                 # nothing better to offer
    (tmp_path / "Makefile").write_text("F90 = gfortran\n", encoding="utf-8")
    have.add("gfortran")
    assert sp.fortran_override(tmp_path) is None


def test_no_two_loop_higgs_corrections_for_a_goldstone_of_a_global_symmetry(tmp_path):
    """11 Dec 2026: with the two-loop corrections the singlet Majoron got 63 GeV; at one loop it stayed massless."""
    from hepmate import load_model
    from hepmate.steps import spheno as sp
    models = Path(__file__).parent / "data" / "models"
    a = {(b, tuple(k)): v for b, k, v in sp.yaml_assignments(load_model(str(models / "dfsz.yaml")))}
    assert a[("SPHENOINPUT", (7,))] == 1 and a[("SPHENOINPUT", (55,))] == 1      # fermions keep their loops
    a = {(b, tuple(k)): v for b, k, v in sp.yaml_assignments(load_model(str(models / "singlet_majoron.yaml")))}
    assert a[("SPHENOINPUT", (7,))] == 1
    a = {(b, tuple(k)): v for b, k, v in sp.yaml_assignments(load_model(str(Path(__file__).parent.parent
                                                                             / "examples" / "scotogenic.yaml")))}
    assert ("SPHENOINPUT", (7,)) not in a                                         # no Goldstone: two loops stay
