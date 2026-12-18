import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.workspace import init_workspace, find_workspace, load_workspace

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"

SM_PARAMS = 'ParameterDefinitions = {\n{g1, {Description -> "g1"}},\n{mH2, {Description -> "m"}}\n};\n'
SM_PARTICLES = """ParticleDefinitions[GaugeES] = {
  {H0, {LaTeX -> "H^0", OutputName -> "H0"}},
  {Hp, {LaTeX -> "H^+", OutputName -> "Hp"}}
};
ParticleDefinitions[EWSB] = {
  {hh, {Description -> "Higgs", PDG -> {25}}},
  {VZ, {Description -> "Z-Boson", Goldstone -> Ah}}
};
WeylFermionAndIndermediate = {
  {q, {LaTeX -> "q"}}
};
"""
FAKE_BIN = """#!/bin/sh
cp "$1" "$2.in"
printf 'Block MASS\\n 25 1.25E+02 # hh\\n 1001 4.30E+02 # etR\\n 1012 3.45E+02 # N_1\\n' > "$2"
"""
TEMPLATE = "Block MINPAR\n 1 2.6E-01 # lambda1Input\nBlock SPhenoInput\n 50 1 # phases\nBlock MNIN\n 1 1 0.0E+00 # Mn(1,1)\n"


@pytest.fixture
def originals(tmp_path):
    """Fake 'real' installations of SARAH and SPheno outside the workspace."""
    sarah = tmp_path / "codes" / "SARAH"
    (sarah / "Models" / "SM").mkdir(parents=True)
    (sarah / "SARAH.m").write_text("(* fake SARAH *)\n", encoding="utf-8")
    (sarah / "Models" / "SM" / "parameters.m").write_text(SM_PARAMS, encoding="utf-8")
    (sarah / "Models" / "SM" / "particles.m").write_text(SM_PARTICLES, encoding="utf-8")
    (sarah / "Output" / "Old" ).mkdir(parents=True)
    (sarah / "Output" / "Old" / "big.f90").write_text("! old output\n", encoding="utf-8")
    spheno = tmp_path / "codes" / "SPheno"
    (spheno / "src").mkdir(parents=True)
    (spheno / "src" / "Control.f90").write_text("! fake\n", encoding="utf-8")
    (spheno / "Scotogenic.backup-20260101-000000").mkdir()
    fake = tmp_path / "codes" / "fake_spheno.sh"
    fake.write_text(FAKE_BIN, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (spheno / "Makefile").write_text(f"all:\n\t@mkdir -p bin\n\t@cp {fake} bin/SPheno$(Model)\n", encoding="utf-8")
    return sarah, spheno


def snapshot(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


@pytest.mark.posix_shell
def test_init_copies_and_config(tmp_path, originals):
    sarah, spheno = originals
    ws_dir = tmp_path / "Claude"
    rep = init_workspace(ws_dir, sarah, spheno, "/opt/wolframscript")
    assert (ws_dir / "tools" / "SARAH" / "SARAH.m").exists()
    assert not (ws_dir / "tools" / "SARAH" / "Output").exists()            # generated output not copied
    assert (ws_dir / "tools" / "SPheno" / "src" / "Control.f90").exists()
    assert not any("backup" in p.name for p in (ws_dir / "tools" / "SPheno").iterdir())
    assert (ws_dir / "models").is_dir() and (ws_dir / "results").is_dir()
    ws = load_workspace(ws_dir)
    assert ws.sarah == (ws_dir / "tools" / "SARAH").resolve() and ws.wolframscript == "/opt/wolframscript"
    with pytest.raises(FileExistsError):
        init_workspace(ws_dir, sarah, spheno)                                # no silent re-copy
    rep2 = init_workspace(ws_dir, sarah, spheno, force=True)
    assert len(rep2["renamed"]) == 2 and all(Path(p).exists() for p in rep2["renamed"])


@pytest.mark.posix_shell
def test_find_workspace_from_subfolder(tmp_path, originals):
    sarah, spheno = originals
    ws_dir = tmp_path / "Claude"
    init_workspace(ws_dir, sarah, spheno)
    sub = ws_dir / "hepmate" / "examples"
    sub.mkdir(parents=True)
    assert find_workspace(sub).root == ws_dir.resolve()
    assert find_workspace(tmp_path) is None
    ws = find_workspace(sub)
    assert ws.contains(ws_dir / "results" / "x") and not ws.contains(sarah)


def _cli(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(REPO))
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8")


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_full_flow_never_touches_originals(tmp_path, originals):
    sarah, spheno = originals
    before = (snapshot(sarah), snapshot(spheno))
    ws_dir = tmp_path / "Claude"
    r = _cli(["init", str(ws_dir), "--sarah-src", str(sarah), "--spheno-src", str(spheno)], tmp_path)
    assert r.returncode == 0, r.stderr
    work = ws_dir / "hepmate"                     # commands are run from inside the workspace
    work.mkdir()

    r = _cli(["sarah", str(SCOTO)], work)            # no paths given: the private copy is used
    assert r.returncode == 0, r.stdout + r.stderr
    assert (ws_dir / "tools" / "SARAH" / "Models" / "ScotogenicHM" / "ScotogenicHM.m").exists()

    # simulate MakeSPheno[] output inside the private SARAH copy
    out = ws_dir / "tools" / "SARAH" / "Output" / "ScotogenicHM" / "EWSB" / "SPheno"
    (out / "Input_Files").mkdir(parents=True)
    (out / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    r = _cli(["spheno", str(SCOTO), "--build", "--run"], work)
    assert r.returncode == 0, r.stdout + r.stderr
    res = ws_dir / "results" / "ScotogenicHM" / "spheno"
    assert (res / "SPheno.spc.ScotogenicHM").exists() and (res / "LesHouches.in.ScotogenicHM").exists()
    assert "N_1" in r.stdout and "345" in r.stdout

    assert (snapshot(sarah), snapshot(spheno)) == before          # originals untouched


@pytest.mark.posix_shell
def test_refuses_to_write_outside(tmp_path, originals):
    sarah, spheno = originals
    ws_dir = tmp_path / "Claude"
    init_workspace(ws_dir, sarah, spheno)
    work = ws_dir / "hepmate"
    work.mkdir()
    r = _cli(["sarah", str(SCOTO), "--sarah-dir", str(sarah)], work)            # the original SARAH
    assert r.returncode == 4 and "fuera de la carpeta de trabajo" in r.stderr
    assert not (sarah / "Models" / "ScotogenicHM").exists()
    r = _cli(["sarah", str(SCOTO), "--out", str(tmp_path / "elsewhere")], work)
    assert r.returncode == 4
    r = _cli(["spheno", str(SCOTO), "--spheno-dir", str(spheno), "--run"], work)
    assert r.returncode == 4
    r = _cli([str(SCOTO), "--out", str(tmp_path / "informe.md")], work)
    assert r.returncode == 4 and not (tmp_path / "informe.md").exists()
