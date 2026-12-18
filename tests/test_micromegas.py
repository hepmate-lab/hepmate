"""micrOMEGAs step with a fake micrOMEGAs installation (newProject, make, executable)."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.steps import micromegas as mo
from hepmate.steps.micromegas import parse_output, compare_outputs, default_driver, spectrum_name
from hepmate.workspace import init_workspace, load_workspace, add_micromegas

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"
REF_OUT = REPO / "tests" / "data" / "reference" / "scotogenic" / "micromegas_output.dat"

# like micrOMEGAs' script: no #! line (exec would fail with 'Exec format error')
NEWPROJECT = """if(test $# -eq 1) then
mkdir -p "$1/work/models" "$1/work/so_generated" "$1/lib"
echo "Empty Model (template)" > "$1/work/models/extlib1.mdl"
cp Makefile.project "$1/Makefile"
echo "project $1 created"
fi
"""
# the fake executable checks that the spectrum is where func1.mdl reads it
PROJECT_MAKEFILE = """main ?= main.c
exe = $(basename $(main))
all:
\t@test -f $(main)
\t@test -f work/models/func1.mdl
\t@printf '#!/bin/sh\\ntest -f SPheno.spc.ScotogenicHM || exit 3\\ncat "%s"\\necho "1 0.000401 # relic density" > omg.out\\necho "1001 1002 12 12 0.45 # x" > channels.out\\n' "$(CURDIR)/../fake_output.dat" > $(exe)
\t@chmod +x $(exe)
\t@touch work/so_generated/proc.so
"""
# the top-level make records the absolute location, as the real micrOMEGAs does
# as in micrOMEGAs: microPath.h and pathData.f are written only if missing, the libraries
# only if missing, and the clean script asks for confirmation (it must never be called)
TOP_MAKEFILE = """all: include/microPath.h lib/maxGap.so
\t@mkdir -p CalcHEP_src
\t@echo "CALCHEP=$(CURDIR)/CalcHEP_src" > CalcHEP_src/FlagsForSh
\t@mkdir -p CalcHEP_src/bin && printf '#!/bin/sh\\n' > CalcHEP_src/bin/s_calchep && chmod +x CalcHEP_src/bin/s_calchep
include/microPath.h:
\t@mkdir -p include
\t@echo '#define micrO "$(CURDIR)"' > $@
lib/maxGap.so:
\t@mkdir -p lib sources/maxGap
\t@echo "      pathData='$(CURDIR)/sources/maxGap/'" > sources/maxGap/pathData.f
\t@printf 'ELF\\000' > $@
\t@cat sources/maxGap/pathData.f >> $@
clean:
\t@echo "Remove all generated files? (Y/N)"; read answer; rm -f lib/maxGap.so
"""


@pytest.fixture
def setup(tmp_path):
    codes = tmp_path / "codes"
    sarah = codes / "SARAH"
    (sarah / "Models").mkdir(parents=True)
    (sarah / "SARAH.m").write_text("(* fake *)\n", encoding="utf-8")
    spheno = codes / "SPheno"
    spheno.mkdir()
    (spheno / "Makefile").write_text("all:\n", encoding="utf-8")
    mo = codes / "micromegas_5.3.41"
    mo.mkdir()
    (mo / "newProject").write_text(NEWPROJECT, encoding="utf-8")
    (mo / "newProject").chmod(0o755)
    (mo / "Makefile").write_text(TOP_MAKEFILE, encoding="utf-8")
    (mo / "Makefile.project").write_text(PROJECT_MAKEFILE, encoding="utf-8")
    shutil.copy(REF_OUT, mo / "fake_output.dat")
    subprocess.run(["make"], cwd=mo, check=True, capture_output=True)       # "compiled" original
    pk = mo / "Packages" / "softsusy-4"         # an external code downloaded and compiled
    pk.mkdir(parents=True)
    (pk / "softpoint.x").write_bytes(b"\x7fELF\0" + str(mo).encode())
    old = mo / "MyOldModel"                     # a project of the user, compiled in place
    (old / "work" / "so_generated").mkdir(parents=True)
    (old / "lib").mkdir()
    (old / "Makefile").write_text("include ../include/modelMakefile\n", encoding="utf-8")
    (old / "main.c").write_text("int main(){}\n", encoding="utf-8")
    (old / "SPheno.spc.MyOldModel").write_text("Block MASS\n", encoding="utf-8")
    (old / "work" / "path.c").write_text(f'char * WORK="{mo}/MyOldModel/work";\n', encoding="utf-8")
    (old / "work" / "so_generated" / "x.so").write_bytes(b"\x7fELF\0" + str(mo).encode())
    (old / "lib" / "aLib.a").write_bytes(b"!<arch>\0" + str(mo).encode())
    (old / "main").write_bytes(b"\x7fELF\0" + str(mo).encode())
    ws = tmp_path / "ws"
    init_workspace(ws, sarah, spheno)
    chep = ws / "tools" / "SARAH" / "Output" / "ScotogenicHM" / "EWSB" / "CHep"
    chep.mkdir(parents=True)
    for f in ("prtcls1.mdl", "vars1.mdl", "lgrng1.mdl"):      # SARAH writes no extlib1.mdl
        (chep / f).write_text(f"% {f}\n", encoding="utf-8")
    (chep / "func1.mdl").write_text('ScotogenicHM\nrd |slhaRead("SPheno.spc.ScotogenicHM",0)\n', encoding="utf-8")
    for d in ("CalcOmega_MOv5.cpp", "CalcOmega_with_DDetection_MOv5.cpp"):
        (chep / d).write_text("int main(){}\n", encoding="utf-8")
    spc = tmp_path / "SPheno.spc.Scotogenic"
    spc.write_text("Block MASS\n 1001 2.0252E+02 # etR\n", encoding="utf-8")
    return {"ws": ws, "mo": mo, "spc": spc, "chep": chep, "codes": codes}


def snapshot(folder):
    return sorted((str(p.relative_to(folder)), p.stat().st_mtime) for p in folder.rglob("*"))


def cli(args, cwd):
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": str(REPO)})


def test_parse_reference_output():
    r = parse_output(REF_OUT.read_text(encoding="utf-8"))
    assert r["omega"] == pytest.approx(4.01e-4) and r["xf"] == pytest.approx(30.1)
    assert r["cdm"] == ("~etI", 202.52)
    assert r["channels"][0] == (45.0, ["~etI", "~etR"], ["nu3", "nu3"])
    assert r["sigma"]["proton"]["SI"] == pytest.approx(1.210e-27)
    assert r["events"]["131Xe"] == pytest.approx(1.21e-20)
    rows = compare_outputs(r, r)
    assert all(ok for *_, ok in rows) and len(rows) == 2 + 6 + 4 + 4


def test_compare_flags_differences():
    r = parse_output(REF_OUT.read_text(encoding="utf-8"))
    s = parse_output(REF_OUT.read_text(encoding="utf-8").replace("Omega h^2=4.01e-04", "Omega h^2=5.01e-04"))
    bad = [x[0] for x in compare_outputs(s, r) if not x[4]]
    assert bad == ["Omega h^2"]


@pytest.mark.posix_shell
def test_add_micromegas_rebuilds_copy(setup):
    before = snapshot(setup["mo"])
    rep = add_micromegas(setup["ws"], setup["mo"])
    copy = setup["ws"] / "tools" / "micromegas"
    assert rep["rebuilt"] and rep["make"] == 0 and not rep["stale"], rep
    assert str(copy.resolve()) in (copy / "CalcHEP_src" / "FlagsForSh").read_text(encoding="utf-8")
    assert str(copy.resolve()) in (copy / "lib" / "maxGap.so").read_bytes().decode(errors="replace")
    assert str(copy.resolve()) in (copy / "include" / "microPath.h").read_text(encoding="utf-8")
    assert sorted(rep["patched"]) == ["CalcHEP_src/FlagsForSh", "include/microPath.h",
                                      "sources/maxGap/pathData.f"]
    assert rep["removed"] == ["lib/maxGap.so"]
    assert len(rep["packages"]) == 1 and (copy / "Packages" / "softsusy-4" / "softpoint.x").exists()
    assert rep["cleaned_projects"] == {"MyOldModel": 4}
    old = copy / "MyOldModel"                    # user files kept, build products removed
    assert (old / "main.c").exists() and (old / "SPheno.spc.MyOldModel").exists()
    assert not (old / "main").exists() and not (old / "work" / "path.c").exists()
    assert load_workspace(setup["ws"]).micromegas == copy.resolve()
    assert snapshot(setup["mo"]) == before                   # the original is only read


@pytest.mark.posix_shell
def test_existing_copy_is_repaired_not_copied(setup):
    copy = setup["ws"] / "tools" / "micromegas"
    shutil.copytree(setup["mo"], copy, symlinks=True)        # a copy made by the previous version
    (copy / "keep.txt").write_text("x", encoding="utf-8")
    rep = add_micromegas(setup["ws"], setup["mo"])
    assert rep["repaired"] and not rep["stale"] and (copy / "keep.txt").exists()
    assert not list((setup["ws"] / "tools").glob("micromegas.old-*"))
    rep = add_micromegas(setup["ws"], setup["mo"])           # nothing left to fix
    assert not rep["rebuilt"] and not rep["patched"] and not rep["cleaned_projects"]


@pytest.mark.posix_shell
def test_micromegas_step(setup):
    ws, mo = setup["ws"], setup["mo"]
    assert cli(["init", str(ws), "--micromegas-src", str(mo)], ws).returncode == 0
    before = snapshot(setup["codes"])
    copy = ws / "tools" / "micromegas"
    assert default_driver(copy, setup["chep"]) == "CalcOmega_with_DDetection_MOv5.cpp"
    assert spectrum_name(setup["chep"]) == "SPheno.spc.ScotogenicHM"
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"]), "--reference", str(REF_OUT)], ws)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Ω h² = 4.010e-04" in p.stdout and "16/16 coinciden" in p.stdout
    assert "(como SPheno.spc.ScotogenicHM)" in p.stdout
    proj = copy / "ScotogenicHM"
    assert (proj / ".hepmate").exists() and (proj / "SPheno.spc.ScotogenicHM").exists()
    assert sorted(f.name for f in (proj / "work" / "models").glob("*.mdl")) == \
        ["extlib1.mdl", "func1.mdl", "lgrng1.mdl", "prtcls1.mdl", "vars1.mdl"]
    assert "template" in (proj / "work" / "models" / "extlib1.mdl").read_text(encoding="utf-8")
    res = ws / "results" / "ScotogenicHM" / "micromegas"
    for f in ("output.dat", "omg.out", "channels.out", "summary.json", "SPheno.spc.ScotogenicHM"):
        assert (res / f).exists(), f
    assert json.loads((res / "summary.json").read_text(encoding="utf-8"))["omega"] == pytest.approx(4.01e-4)
    assert snapshot(setup["codes"]) == before                # nothing written outside the workspace
    # second run, same model: processes compiled at run time are kept
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], ws)
    assert p.returncode == 0 and "(sin cambios)" in p.stdout
    assert (proj / "work" / "so_generated" / "proc.so").exists()
    # model changed: they are removed
    (setup["chep"] / "lgrng1.mdl").write_text("% new vertices\n", encoding="utf-8")
    (proj / "work" / "so_generated" / "proc.so").write_text("old", encoding="utf-8")
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], ws)
    assert "(modelo actualizado)" in p.stdout
    assert (proj / "work" / "so_generated" / "proc.so").read_text(encoding="utf-8") == ""   # removed, then rebuilt


@pytest.mark.posix_shell
def test_existing_user_project_is_not_touched(setup):
    ws, mo = setup["ws"], setup["mo"]
    add_micromegas(ws, mo)
    mine = ws / "tools" / "micromegas" / "ScotogenicHM"
    mine.mkdir()
    (mine / "notes.txt").write_text("mine", encoding="utf-8")
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], ws)
    assert p.returncode == 3 and "no lo creó hepmate" in p.stderr
    assert (mine / "notes.txt").read_text(encoding="utf-8") == "mine"


@pytest.mark.posix_shell
def test_duplicate_calchep_names_are_reported(setup):
    from hepmate.steps.micromegas import duplicate_names
    f = setup["chep"] / "func1.mdl"
    f.write_text(f.read_text(encoding="utf-8") + 'lambda         |slhaVal("HDM",Q,1,6)\nlambda         |slhaVal("HDM",Q,1,3)\n', encoding="utf-8")
    assert duplicate_names(setup["chep"]) == ["lambda"]
    add_micromegas(setup["ws"], setup["mo"])
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], setup["ws"])
    assert p.returncode == 3 and "lambda" in p.stderr


def test_parameter_output_names_fit_calchep():
    """SARAH's CalcHEP output cuts names to 6 characters (lambda1..5 -> 'lambda' five times)."""
    import re
    from hepmate import load_model
    from hepmate.sarah_gen import parameter_entries
    for m in ("scotogenic", "darkbs", "rdk"):
        ents = parameter_entries(load_model(REPO / "examples" / f"{m}.yaml"))[0]
        outs = re.findall(r"OutputName -> (\w+)", "\n".join(ents))
        assert len({o.lower() for o in outs}) == len(outs), m
        assert all(len(o) <= 6 for o in outs), (m, outs)
        flav = re.findall(r"LesHouches -> (?!\{)\w+, OutputName -> (\w+)", "\n".join(ents))
        assert all(len(o) <= 4 for o in flav), (m, flav)          # + two index digits
    ents = parameter_entries(load_model(SCOTO))[0]
    assert re.findall(r"OutputName -> (lam\d)", "\n".join(ents)) == ["lam1", "lam2", "lam3", "lam4", "lam5"]


@pytest.mark.posix_shell
def test_missing_chep_and_missing_micromegas(setup):
    ws = setup["ws"]
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], ws)
    assert p.returncode == 2 and "--micromegas-src" in p.stderr
    add_micromegas(ws, setup["mo"])
    shutil.rmtree(setup["chep"])
    p = cli(["micromegas", str(SCOTO), "--spc", str(setup["spc"])], ws)
    assert p.returncode == 3 and "--run calchep" in p.stderr


@pytest.mark.posix_shell
def test_crash_is_reported(tmp_path):
    from hepmate.steps.micromegas import run
    exe = tmp_path / "CalcOmega"
    exe.write_text("#!/bin/sh\necho 'PROCESS: ~N1,~N1->AllEven'\nkill -SEGV $$\n", encoding="utf-8")
    exe.chmod(0o755)
    r = run(tmp_path, exe)
    assert not r["ok"] and r["signal"] == "SIGSEGV"
    assert any("PROCESS" in ln for ln in r["tail"])



def test_spheno_options_for_micromegas(tmp_path):
    from hepmate.steps.micromegas import input_warnings
    spc = tmp_path / "SPheno.spc.M"
    spc.write_text("Block MASS\n", encoding="utf-8")
    assert input_warnings(spc) == []                      # no input file next to it: no check
    inp = tmp_path / "LesHouches.in.M"
    inp.write_text("Block SPhenoInput\n 50 1 # phases\n 77 0 # micrOMEGAs\n", encoding="utf-8")
    w = input_warnings(spc)
    assert len(w) == 2 and "50" in w[0] and "77" in w[1]
    inp.write_text("Block SPhenoInput\n 50 0\n 77 1\n", encoding="utf-8")
    assert input_warnings(spc) == []


@pytest.mark.posix_shell
def test_repair_follows_the_old_location_of_a_moved_copy(setup):
    """A copy compiled in one folder and then moved: the old path is not the original install."""
    ws, mo = setup["ws"], setup["mo"]
    old_home = setup["codes"] / "OldWorkFolder" / "tools" / "micromegas"
    shutil.copytree(mo, old_home, symlinks=True)
    for f in old_home.rglob("*"):                         # as if it had been compiled at old_home
        if f.is_file() and not f.is_symlink() and f.stat().st_size < 10_000:
            data = f.read_bytes()
            if str(mo).encode() in data:
                f.write_bytes(data.replace(str(mo).encode(), str(old_home).encode()))
    copy = ws / "tools" / "micromegas"
    copy.parent.mkdir(exist_ok=True)
    shutil.move(str(old_home), str(copy))                 # moved to the new work folder
    rep = add_micromegas(ws, mo)
    assert str(old_home) in rep["previous"], rep
    assert str(copy.resolve()) in (copy / "include" / "microPath.h").read_text(encoding="utf-8")
    assert str(old_home) not in (copy / "include" / "microPath.h").read_text(encoding="utf-8")
    assert not rep["stale"], rep


def test_x11_missing_is_detected(tmp_path):
    from hepmate.steps.micromegas import x11_missing
    d = tmp_path / "mo" / "CalcHEP_src"
    d.mkdir(parents=True)
    (d / "FlagsForMake").write_text("HX11 = \nLX11 = \n", encoding="utf-8")
    assert x11_missing(tmp_path / "mo")
    (d / "FlagsForMake").write_text("HX11 = -I/usr/include/X11\nLX11 = -lX11\n", encoding="utf-8")
    assert not x11_missing(tmp_path / "mo")
    assert not x11_missing(tmp_path / "nothing")


def test_summary_for_the_assistant():
    """The summary the assistant reads, from the summary.json of the step (here built from the reference output)."""
    import json
    from hepmate.agent.summaries import summarize
    r = parse_output(REF_OUT.read_text(encoding="utf-8"))
    s = json.loads(json.dumps({**{k: r[k] for k in ("omega", "xf", "odd_masses", "channels", "sigma", "events",
                                                    "cdm")}, "model": "ScotogenicHM", "ok": True}))
    a = summarize("micromegas", {"step": "micromegas", "returncode": 0, "summary": s})
    assert a["relic_density"] == "Omega h^2 = 4.01e-04 (x_f = 30.1)"
    assert a["dark_matter"] == "~etI, mass 202.52 GeV"
    assert a["annihilation_channels"][0] == "45% ~etI ~etR -> nu3 nu3"
    assert a["direct_detection_pb"][0].startswith("proton: SI 1.21e-27")
    assert summarize("micromegas", {"step": "micromegas", "summary": None}) is None


@pytest.mark.posix_shell
def test_copy_with_x11_left_empty_and_the_work_link(setup, tmp_path, monkeypatch):
    """6 Dec 2026: a copy of the user's micrOMEGAs 5.3.41 did not link (undefined XAllocColor...): its FlagsForSh had
    LX11="" (written before libx11-dev was installed), from which getFlags writes FlagsForMake again at every make;
    and the copied link CalcHEP_src/work/bin made setPath fail ("File exists")."""
    from hepmate.steps import micromegas as mo
    hdr = tmp_path / "X11"
    hdr.mkdir()
    (hdr / "Xlib.h").write_text("/* */\n", encoding="utf-8")
    monkeypatch.setattr(mo, "X11_DIRS", (str(hdr),))
    src = setup["mo"]
    cdir = src / "CalcHEP_src"
    (cdir / "FlagsForSh").write_text(f"CALCHEP={cdir}\nHX11=\nLX11=\"\"\n", encoding="utf-8")
    (cdir / "FlagsForMake").write_text("HX11 = \nLX11 = \n", encoding="utf-8")
    (cdir / "work").mkdir()
    (cdir / "work" / "bin").symlink_to(cdir / "bin")
    # as the real getFlags and setPath: FlagsForMake written from FlagsForSh at every make, and a plain ln -s
    (src / "Makefile").write_text(TOP_MAKEFILE.replace(
        '\t@echo "CALCHEP=$(CURDIR)/CalcHEP_src" > CalcHEP_src/FlagsForSh\n',
        '\t@grep -v "^CALCHEP=" CalcHEP_src/FlagsForSh > CalcHEP_src/fs.tmp || true\n'
        '\t@echo "CALCHEP=$(CURDIR)/CalcHEP_src" > CalcHEP_src/FlagsForSh\n'
        '\t@cat CalcHEP_src/fs.tmp >> CalcHEP_src/FlagsForSh; rm -f CalcHEP_src/fs.tmp\n'
        '\t@. ./CalcHEP_src/FlagsForSh; printf "HX11 = %s\\nLX11 = %s\\n" "$$HX11" "$$LX11" > CalcHEP_src/FlagsForMake\n'
        '\t@ln -s $(CURDIR)/CalcHEP_src/bin CalcHEP_src/work/bin\n'), encoding="utf-8")
    rep = add_micromegas(setup["ws"], src)
    copy = setup["ws"] / "tools" / "micromegas" / "CalcHEP_src"
    assert rep["make"] == 0, open(rep["log"], encoding="utf-8").read()
    assert rep["x11_set"] == ["CalcHEP_src/FlagsForSh", "CalcHEP_src/FlagsForMake"] and not rep["no_x11"]
    assert 'LX11="-lX11"' in (copy / "FlagsForSh").read_text(encoding="utf-8") and f'HX11="-I{hdr}"' in (copy / "FlagsForSh").read_text(encoding="utf-8")
    assert "LX11 = -lX11" in (copy / "FlagsForMake").read_text(encoding="utf-8")
    assert (copy / "work" / "bin").resolve() == (copy / "bin").resolve()      # made again by "setPath", in the copy
    rep = add_micromegas(setup["ws"], src)                     # a second make: the link is there again
    assert rep["make"] == 0 and rep["repaired"] and not rep["x11_set"]
    assert (cdir / "work" / "bin").is_symlink() and 'LX11=""' in (cdir / "FlagsForSh").read_text(encoding="utf-8")   # original kept
    # without the headers nothing is changed, and the warning says to install them
    monkeypatch.setattr(mo, "X11_DIRS", (str(tmp_path / "none"),))
    assert mo.fix_x11_flags(src) == []


@pytest.mark.posix_shell
def test_version_of_a_copy_made_from_another_work_folder(setup, tmp_path):
    """The micrOMEGAs of a work folder made from the copy of another one: the version of the first folder's origin
    (here micromegas_5.3.41), not the last entry of micrOMEGAs' own history file."""
    from hepmate import doctor
    ws1 = setup["ws"]
    add_micromegas(ws1, setup["mo"])
    (ws1 / "tools" / "micromegas" / "history").write_text("8. Version 5.3.36  05.08.2022\n", encoding="utf-8")
    ws2 = tmp_path / "ws2"
    init_workspace(ws2)
    add_micromegas(ws2, ws1 / "tools" / "micromegas")
    row = next(r for r in doctor.collect(load_workspace(ws2), deep=False) if r["name"] == "micrOMEGAs")
    assert row["version"] == "5.3.41"


@pytest.mark.posix_shell
def test_old_c_flags_for_gcc_14_and_later(tmp_path, monkeypatch):
    """Beta test, 7 Dec 2026 (GCC 15.2): CalcHEP did not compile, make of the copy failed or left no s_calchep, and
    doctor said ok. A fake core that builds s_calchep only when CFLAGS has -std=gnu17 -fpermissive."""
    src = tmp_path / "micromegas_5.3.41"
    (src / "CalcHEP_src").mkdir(parents=True)
    (src / "newProject").write_text(NEWPROJECT, encoding="utf-8")
    (src / "CalcHEP_src" / "FlagsForSh").write_text('CC="gcc"\nCFLAGS="-g -fPIC"\n', encoding="utf-8")
    (src / "Makefile").write_text(
        "all:\n\t@mkdir -p CalcHEP_src/bin\n"
        "\t@grep -q -- '-fpermissive' CalcHEP_src/FlagsForSh || (echo 'error: incompatible pointer type'; exit 2)\n"
        "\t@printf '#!/bin/sh\\n' > CalcHEP_src/bin/s_calchep && chmod +x CalcHEP_src/bin/s_calchep\n",
        encoding="utf-8")
    monkeypatch.setattr(mo, "gcc_major", lambda cc="gcc": 15)
    rep = mo.install_copy(src, tmp_path / "copy")
    assert rep["make"] == 0 and rep["core_problem"] is None
    assert rep["old_c_flags"] == ["CalcHEP_src/FlagsForSh"]
    assert 'CFLAGS="-g -fPIC -std=gnu17 -fpermissive"' in (tmp_path / "copy" / "CalcHEP_src" / "FlagsForSh").read_text()
    assert "-fpermissive" not in (src / "CalcHEP_src" / "FlagsForSh").read_text()       # the original is untouched
    # GCC 13: nothing is added, and the missing s_calchep is reported even if make returns 0
    (src / "Makefile").write_text("all:\n\t@true\n", encoding="utf-8")
    monkeypatch.setattr(mo, "gcc_major", lambda cc="gcc": 13)
    rep = mo.install_copy(src, tmp_path / "copy2")
    assert rep["make"] == 0 and rep["old_c_flags"] == [] and "s_calchep" in rep["core_problem"]


@pytest.mark.posix_shell
def test_a_project_for_each_worker_of_a_parallel_scan(setup):
    """The workers of a parallel scan each have their own project (<model>_w<k>), next to the one of the model, so
    that two runs never write the processes of one project at once (10 Dec 2026)."""
    ws, mo_src = setup["ws"], setup["mo"]
    assert cli(["init", str(ws), "--micromegas-src", str(mo_src)], ws).returncode == 0
    copy = ws / "tools" / "micromegas"
    sarah = ws / "tools" / "SARAH"
    runs = []
    for name in (None, "ScotogenicHM_w1", "ScotogenicHM_w2"):
        pr = mo.setup_project(str(copy), "ScotogenicHM", str(sarah), project=name)
        proj = Path(pr["project"])
        assert proj.name == (name or "ScotogenicHM") and (proj / ".hepmate").exists()
        b = mo.build(proj, "CalcOmega_with_DDetection_MOv5.cpp")
        assert b["built"], b
        mo.install_spectrum(proj, setup["chep"], setup["spc"], "ScotogenicHM")
        runs.append(mo.run(proj, b["exe"]))
    assert [r["ok"] for r in runs] == [True] * 3 and runs[1]["omega"] == pytest.approx(4.01e-4)
    assert len({r["output"] for r in runs}) == 3                   # each project has its own output


@pytest.mark.posix_shell
def test_micromegas_at_a_named_point(setup):
    """14 Dec 2026: without --point an agent ran micrOMEGAs on spheno_<point>/ with --spc, which overwrote the base
    point's results. A named point reads spheno_<NAME>/ and writes micromegas_<NAME>/."""
    ws, mo = setup["ws"], setup["mo"]
    assert cli(["init", str(ws), "--micromegas-src", str(mo)], ws).returncode == 0
    res = ws / "results" / "ScotogenicHM"
    p = cli(["micromegas", str(SCOTO), "--point", "tev"], ws)
    assert p.returncode == 2 and "spheno_tev" in p.stdout + p.stderr and "--point tev" in p.stdout + p.stderr
    p = cli(["micromegas", str(SCOTO), "--point", "nope"], ws)
    assert p.returncode == 2
    p = cli(["micromegas", str(SCOTO), "--point", "tev", "--spc", str(setup["spc"])], ws)
    assert p.returncode == 2 and "--spc" in p.stdout + p.stderr
    sdir = res / "spheno_tev"
    sdir.mkdir(parents=True)
    shutil.copy(setup["spc"], sdir / "SPheno.spc.ScotogenicHM")
    p = cli(["micromegas", str(SCOTO), "--point", "tev"], ws)
    assert p.returncode == 0, p.stdout + p.stderr
    s = json.loads((res / "micromegas_tev" / "summary.json").read_text(encoding="utf-8"))
    assert s["point"] == "tev" and s["spectrum"] == str(sdir / "SPheno.spc.ScotogenicHM")
    assert not (res / "micromegas").exists()                 # the base point's folder is not touched


# Lines of SARAH 4.15.5's CalcHEP output for a Higgs-portal singlet (SingletDMHM, 15 Dec 2026)
SARAH_PRTCLS = """SingletDMHM  % Created by SARAH
Particles
Full name |A       |A+      | number |2*spin| mass |width |color|aux|>LaTex(A)             <|>LaTex(A+)               <<|
s         |~s      |~s      |1001    |0     |Ms    |Ws    |1    |0  |s_{1}                  |s_{1}
Fd[{3}]   |d3      |D3      |5       |1     |Md3   |Wd3   |3    |-1 |d_{3}                  |\\bar{d}_{3}
Fd[{2}]   |d2      |D2      |3       |1     |Md2   |Wd2   |3    |-1 |d_{2}                  |\\bar{d}_{2}
Fu[{2}]   |u2      |U2      |4       |1     |Mu2   |Wu2   |3    |2  |u_{2}                  |\\bar{u}_{2}
Fu[{3}]   |u3      |U3      |6       |1     |Mu3   |Wu3   |3    |2  |u_{3}                  |\\bar{u}_{3}
"""
SARAH_FUNC = """SingletDMHM  % Created by SARAH
Constraints
 Name          |> Expression                                                           <|
Md3            |slhaVal("MASS",Q,1,5)
Mu2            |slhaVal("MASS",Q,1,4)
Mu3            |slhaVal("MASS",Q,1,6)
QCDok          |initQCD(alfSMZ,Mu2,Md3,Mu3)
g3             |sqrt(alphaQCD(Q)*4*3.1415927)*one(QCDok)
Yd33           |(sqrt2*MbEff(Q)*one(QCDok))/vvSM
Yu22           |(sqrt2*McEff(Q)*one(QCDok))/vvSM
Yu33           |(sqrt2*MtEff(Q)*one(QCDok))/vvSM
"""
SARAH_DRIVER = "int main()\n{\n \t\tVZdecay=0; VWdecay=0; cleanDecayTable();\n}\n"


def test_heavy_quarks_get_the_masses_of_their_couplings():
    """micrOMEGAs divides each quark amplitude of the direct detection by the quark mass of the model: c, b and t must
    have the running masses that their Yukawa couplings use (else sigma_SI of a Higgs portal is ~1.8 times low)."""
    from hepmate.steps.micromegas import align_quark_masses, enable_virtual_vv, _rows
    p, f, fixed = align_quark_masses(SARAH_PRTCLS, SARAH_FUNC)
    assert sorted(fixed) == [(4, "Mu2", "McQeff"), (5, "Md3", "MbQeff"), (6, "Mu3", "MtQeff")]
    mass = {int(r[3]): r[5].strip() for _, r in _rows(p)}
    assert mass == {1001: "Ms", 5: "MbQeff", 3: "Md2", 4: "McQeff", 6: "MtQeff"}     # s quark and DM unchanged
    lines = f.splitlines()
    i = next(k for k, ln in enumerate(lines) if "initQCD" in ln)
    assert [ln.split("|")[1].strip() for ln in lines[i + 1:i + 4]] == \
        ["MbEff(Q)*one(QCDok)", "McEff(Q)*one(QCDok)", "MtEff(Q)*one(QCDok)"]       # after QCDok, before use
    assert "initQCD(alfSMZ,Mu2,Md3,Mu3)" in f                                        # QCD still from the spectrum
    assert align_quark_masses(p, f)[2] == []                                         # applied once
    # couplings read from the spectrum (no McEff/MbEff/MtEff): nothing changes
    plain = SARAH_FUNC.replace("MbEff(Q)", "Md3").replace("McEff(Q)", "Mu2").replace("MtEff(Q)", "Mu3")
    assert align_quark_masses(SARAH_PRTCLS, plain) == (SARAH_PRTCLS, plain, [])
    # a name taken already (vars1.mdl): that quark is left as it is
    assert [x[0] for x in align_quark_masses(SARAH_PRTCLS, SARAH_FUNC, {"MbQeff"})[2]] == [4, 6]
    text, on = enable_virtual_vv(SARAH_DRIVER)
    assert on and "VZdecay=1; VWdecay=1; cleanDecayTable();" in text
    assert enable_virtual_vv(text) == (text, False)


def test_project_gets_the_changed_files(tmp_path):
    from hepmate.steps.micromegas import setup_project, chep_dir
    mo = tmp_path / "mo"
    mo.mkdir()
    (mo / "newProject").write_text('mkdir -p "$1/work/models"\n', encoding="utf-8")
    sarah = tmp_path / "SARAH"
    chep = chep_dir(sarah, "SingletDMHM")
    chep.mkdir(parents=True)
    (chep / "prtcls1.mdl").write_text(SARAH_PRTCLS, encoding="utf-8")
    (chep / "func1.mdl").write_text(SARAH_FUNC, encoding="utf-8")
    (chep / "vars1.mdl").write_text("SingletDMHM\nParameters\n Name |Value\nQ |100\n", encoding="utf-8")
    (chep / "lgrng1.mdl").write_text("% vertices\n", encoding="utf-8")
    (chep / "CalcOmega_with_DDetection_MOv5.cpp").write_text(SARAH_DRIVER, encoding="utf-8")
    pr = setup_project(mo, "SingletDMHM", sarah)
    proj = mo / "SingletDMHM"
    assert "MbQeff" in (proj / "work" / "models" / "prtcls1.mdl").read_text(encoding="utf-8")
    assert "MbQeff         |MbEff(Q)" in (proj / "work" / "models" / "func1.mdl").read_text(encoding="utf-8")
    for d in (proj, proj / "work" / "models"):
        assert "VWdecay=1" in (d / "CalcOmega_with_DDetection_MOv5.cpp").read_text(encoding="utf-8")
    assert len(pr["fixes"]) == 2 and "Md3 -> MbQeff" in pr["fixes"][0]
    assert "Md3" in (chep / "prtcls1.mdl").read_text(encoding="utf-8")              # SARAH's output untouched
    # a project made before this change has another model hash: its compiled processes are removed
    so = proj / "work" / "so_generated"
    so.mkdir(parents=True)
    (so / "old.so").write_text("x", encoding="utf-8")
    assert setup_project(mo, "SingletDMHM", sarah)["model_changed"] is False
    (proj / ".hepmate_model_hash").write_text("hash of SARAH's files as they were\n", encoding="utf-8")
    assert setup_project(mo, "SingletDMHM", sarah)["model_changed"] is True and not (so / "old.so").exists()


def test_direct_detection_limits_of_micromegas(tmp_path):
    """The drivers print sigma_SI on xenon and the limits that the installed micrOMEGAs declares; the step turns them
    into a verdict per search (a function missing from the header is not called)."""
    from hepmate.steps.micromegas import (add_dd_limits, dd_limit_functions, dd_verdict, parse_output, setup_project,
                                          chep_dir, DD_MARK)
    mo = tmp_path / "mo"
    (mo / "include").mkdir(parents=True)
    (mo / "include" / "micromegas.h").write_text(
        "extern double  XENON1T_90(double M);\nextern double  PandaX4T(double M);\n", encoding="utf-8")
    assert dd_limit_functions(mo) == ["PandaX4T", "XENON1T_90"]
    text, on = add_dd_limits(SARAH_DRIVER.replace("}\n", "  fclose(channels);\n}\n", 1), ["PandaX4T"])
    assert on and DD_MARK in text and "PandaX4T(Mcdm)" in text and "XENON1T_90" not in text
    assert text.index(DD_MARK) < text.index("fclose(channels);")
    assert add_dd_limits(text, ["PandaX4T"]) == (text, False)                 # once
    assert add_dd_limits(SARAH_DRIVER, ["PandaX4T"]) == (SARAH_DRIVER, False)  # no place to put it: unchanged
    out = ("~ss : MSs = 1000.5 || \nXf=2.51e+01 Omega h^2=1.23e-01\n\n"
           "HEPmate direct detection, mass 1.000500E+03 sigma_SI_Xe 7.960000E-46 cm2\n"
           "HEPmate limit LZ5T 2.747000E-46\nHEPmate limit XENON1T_90 nan\n")
    r = parse_output(out)
    assert list(r["odd_masses"]) == ["~ss"] and r["cdm"][0] == "~ss"       # not "detection"
    v = dd_verdict(r)
    assert v["sigma_SI_Xe_cm2"] == 7.96e-46 and v["mass"] == 1000.5
    lz, x1 = v["limits"]
    assert lz["label"].startswith("LZ 2022") and lz["excluded"] is True and abs(lz["ratio"] - 2.8977) < 1e-3
    assert x1["ratio"] is None and x1["excluded"] is None                      # outside the range of the curve
    assert dd_verdict(parse_output("Xf=2.5e+01 Omega h^2=1.2e-01\n")) is None
    # the project gets drivers with the block
    (mo / "newProject").write_text('mkdir -p "$1/work/models"\n', encoding="utf-8")
    sarah = tmp_path / "SARAH"
    chep = chep_dir(sarah, "SingletDMHM")
    chep.mkdir(parents=True)
    for f, c in (("prtcls1.mdl", SARAH_PRTCLS), ("func1.mdl", SARAH_FUNC), ("lgrng1.mdl", "% vertices\n"),
                 ("vars1.mdl", "SingletDMHM\nParameters\n Name |Value\nQ |100\n"),
                 ("CalcOmega_with_DDetection_MOv5.cpp", SARAH_DRIVER.replace("}\n", "  fclose(channels);\n}\n", 1))):
        (chep / f).write_text(c, encoding="utf-8")
    pr = setup_project(mo, "SingletDMHM", sarah)
    drv = (mo / "SingletDMHM" / "CalcOmega_with_DDetection_MOv5.cpp").read_text(encoding="utf-8")
    assert "XENON1T_90(Mcdm)" in drv and "PandaX4T(Mcdm)" in drv
    assert any("direct-detection limits" in x for x in pr["fixes"])
