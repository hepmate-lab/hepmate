"""SPheno runs in a folder of the model and point, and compiles one model at a time (25 Dec 2026): two models can be
run at the same time in one work folder. With a fake SPheno that writes, slowly, the files the real one leaves in its
working folder."""
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from hepmate import slha
from hepmate.steps import spheno as sp
from hepmate.steps.higgstools import HB5_FILES, HB5_FOLDER

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("ModelA", "ModelB")

TEMPLATE = """Block MODSEL      #
 1 0               #  1/0: High/low scale input
Block SMINPUTS    # Standard Model inputs
 1 1.279340E+02    # alpha^(-1)
Block MINPAR      # Input parameters
 1   2.6000000E-01    # LambdaInput
Block SPhenoInput   # SPheno specific input
 1 -1              # error level
"""

# Each file is written twice, before and after a pause, with the name of the model: a run that shared its folder with
# another model would end with lines (or files) of both.
FAKE = """#!/bin/sh
m=$(basename "$0" | sed s/SPheno//)
echo "start $m" >> Messages.out
for f in @FILES@; do echo "$m" >> $f; done
sleep 1
echo "end $m" >> Messages.out
for f in @FILES@; do echo "$m" >> $f; done
mass=125; [ "$m" = ModelB ] && mass=126
printf 'Block SPINFO\\n 1 SPheno\\nBlock MASS\\n 25 %s.0 # hh\\n 1001 200.0 # etR\\n 1003 195.0 # etp\\n' $mass > "$2"
echo "fake SPheno $m"
"""


def cli(*args, cwd, env=None):
    e = {**os.environ, "PYTHONPATH": str(ROOT), "HEPMATE_LANG": "en", **(env or {})}
    return subprocess.Popen([sys.executable, "-m", "hepmate", *map(str, args)], cwd=cwd, env=e, text=True,
                            encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


@pytest.fixture
def work(tmp_path):
    """A work folder with two models (the Scotogenic example under two names) ready to build and run."""
    root = tmp_path / "work"
    fake = tmp_path / "fake.sh"
    fake.write_text(FAKE.replace("@FILES@", " ".join(HB5_FILES)), encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (root / "models").mkdir(parents=True)
    spheno = root / "tools" / "SPheno"
    spheno.mkdir(parents=True)
    # make notes in overlap.log when it starts while another make is running
    (spheno / "Makefile").write_text(
        "all:\n\t@test ! -e building || echo $(Model) >> overlap.log\n\t@touch building\n\t@sleep 1\n"
        f"\t@mkdir -p bin\n\t@cp {fake} bin/SPheno$(Model)\n\t@rm -f building\n", encoding="utf-8")
    text = (ROOT / "examples" / "scotogenic.yaml").read_text(encoding="utf-8")
    assert "model_name: ScotogenicHM" in text
    for m in MODELS:
        (root / "models" / f"{m}.yaml").write_text(text.replace("model_name: ScotogenicHM", f"model_name: {m}"),
                                                   encoding="utf-8")
        out = root / "tools" / "SARAH" / "Output" / m / "EWSB" / "SPheno"
        (out / "Input_Files").mkdir(parents=True)
        (out / "Input_Files" / f"LesHouches.in.{m}").write_text(TEMPLATE, encoding="utf-8")
    (root / "workspace.yaml").write_text("sarah: tools/SARAH\nspheno: tools/SPheno\n", encoding="utf-8")
    return root


def finish(procs):
    outs = [p.communicate(timeout=120)[0] for p in procs]
    assert [p.returncode for p in procs] == [0] * len(procs), "\n".join(outs)
    return outs


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_two_models_at_the_same_time(work):
    outs = finish([cli("spheno", f"models/{m}.yaml", "--build", cwd=work) for m in MODELS])
    spheno = work / "tools" / "SPheno"
    assert not (spheno / "overlap.log").exists()                                # one compilation at a time
    assert all((spheno / "bin" / f"SPheno{m}").exists() for m in MODELS)
    assert sum("waiting for it to finish" in o for o in outs) <= 1

    finish([cli("spheno", f"models/{m}.yaml", "--run", cwd=work) for m in MODELS])
    for m, mass in zip(MODELS, (125.0, 126.0)):
        res = work / "results" / m / "spheno"
        assert (res / "Messages.out").read_text(encoding="utf-8").split() == ["start", m, "end", m]
        for f in HB5_FILES:
            assert (res / HB5_FOLDER / f).read_text(encoding="utf-8").split() == [m, m], f
        assert slha.read(res / f"SPheno.spc.{m}").masses()[25] == mass
        assert (res / f"LesHouches.in.{m}").is_file() and (res / f"run_{m}.log").is_file()
        assert json.loads((res / "summary.json").read_text(encoding="utf-8"))["ok"] is True
    left = {p.name for p in spheno.iterdir()}                                   # nothing of the runs in tools/SPheno
    assert not [n for n in left if n.startswith(("SPheno.spc", "LesHouches.in", "run_", "Messages")) or n in HB5_FILES]


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_input_file_named_point_and_the_old_way(work):
    m = MODELS[0]
    finish([cli("spheno", f"models/{m}.yaml", "--build", "--run", cwd=work)])
    res = work / "results" / m
    mine = work / "exchange"
    mine.mkdir()
    shutil.copy(res / "spheno" / f"LesHouches.in.{m}", mine / "my_input")
    before = (mine / "my_input").read_bytes()
    finish([cli("spheno", f"models/{m}.yaml", "--run", "--input", "exchange/my_input", "--set", "MINPAR.1=0.3", cwd=work)])
    assert (mine / "my_input").read_bytes() == before                           # the user's file is only read
    assert slha.read(res / "spheno" / f"LesHouches.in.{m}").get("MINPAR", 1) == 0.3
    # the input that a run left in its own folder can be used again
    finish([cli("spheno", f"models/{m}.yaml", "--run", "--input", f"results/{m}/spheno/run/LesHouches.in.{m}",
                "--set", "MINPAR.1=0.4", cwd=work)])
    assert slha.read(res / "spheno" / f"LesHouches.in.{m}").get("MINPAR", 1) == 0.4
    finish([cli("spheno", f"models/{m}.yaml", "--run", "--point", "tev", cwd=work)])
    assert (res / "spheno_tev" / "run" / f"SPheno.spc.{m}").is_file() and (res / "spheno_tev" / f"SPheno.spc.{m}").is_file()
    assert not (work / "tools" / "SPheno" / "Messages.out").exists()
    finish([cli("spheno", f"models/{m}.yaml", "--run", cwd=work, env={"HEPMATE_SPHENO_SHARED": "1"})])
    assert (work / "tools" / "SPheno" / "Messages.out").exists()


@pytest.mark.posix_shell
@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_two_scans_with_one_worker(work):
    m = MODELS[0]
    finish([cli("spheno", f"models/{m}.yaml", "--build", cwd=work)])
    finish([cli("scan", f"models/{m}.yaml", "--param", "lambda5=1e-9:1e-8", "--points", "2", "--label", s, cwd=work)
            for s in ("s1", "s2")])
    for s in ("s1", "s2"):
        text = (work / "results" / m / "scan" / s / "work" / "spheno" / "Messages.out").read_text(encoding="utf-8")
        assert text.split() == ["start", m, "end", m]
    assert not (work / "tools" / "SPheno" / "Messages.out").exists()


@pytest.mark.skipif(sp.fcntl is None, reason="no fcntl")
def test_build_lock(tmp_path):
    order, waited = [], []

    def second():
        with sp.build_lock(tmp_path, on_wait=lambda: waited.append(1)):
            order.append("second")
    with sp.build_lock(tmp_path, on_wait=lambda: waited.append(0)):
        th = threading.Thread(target=second)
        th.start()
        end = time.time() + 20
        while not waited and time.time() < end:
            time.sleep(0.01)
        order.append("first")
    th.join(timeout=20)
    assert order == ["first", "second"] and waited == [1]


def test_a_spectrum_left_in_the_spheno_folder_is_not_used(work):
    """Before 25 Dec 2026 micromegas and madgraph fell back on tools/SPheno/SPheno.spc.<Model>: now it can only be old."""
    m = MODELS[0]
    (work / "tools" / "SPheno" / f"SPheno.spc.{m}").write_text("Block MASS\n 25 1.0\n", encoding="utf-8")
    for tool in ("micromegas", "MG5"):
        (work / "tools" / tool).mkdir()
    with open(work / "workspace.yaml", "a", encoding="utf-8") as fh:
        fh.write("micromegas: tools/micromegas\nmadgraph: tools/MG5\n")
    for args in (("micromegas", f"models/{m}.yaml"), ("madgraph", f"models/{m}.yaml", "--process", "p p > etR etp")):
        p = cli(*args, cwd=work)
        out = p.communicate(timeout=60)[0]
        assert p.returncode == 2 and "No spectrum" in out, out
