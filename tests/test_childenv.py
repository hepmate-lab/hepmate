"""The Python of a program does not inherit the folder of HEPmate on PYTHONPATH (27 Dec 2026, the user: ``hepmate all`` with an
installed HEPmate gave its site-packages, of Python 3.12, to the Python 3.10 of HiggsTools, which could not import numpy)."""
import json
import os
import subprocess
import sys

import pytest

from hepmate import childenv, pipeline
from hepmate.agent import tools
from hepmate.workspace import create_workspace, set_flavio_python


@pytest.fixture
def program(tmp_path):
    """A work folder whose Python of flavio writes the PYTHONPATH it gets, and the lines it wrote."""
    ws, log, py = tmp_path / "work", tmp_path / "log.txt", tmp_path / "python"
    create_workspace(ws)
    py.write_text(f'#!/bin/sh\necho "[$PYTHONPATH][$HEPMATE_USER_PYTHONPATH]" >> "{log}"\nexec "{sys.executable}" "$@"\n',
                  encoding="utf-8")
    py.chmod(0o755)
    set_flavio_python(ws, py)
    return ws, lambda: set(log.read_text(encoding="utf-8").split())


@pytest.mark.posix_shell
@pytest.mark.parametrize("own", ["", "/of/the/user"])
@pytest.mark.parametrize("start", ["all", "assistant"])
def test_programs_get_the_pythonpath_of_the_user(program, monkeypatch, own, start):
    ws, seen = program
    if own:
        monkeypatch.setenv("PYTHONPATH", own)
    else:
        monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.chdir(ws)                                                 # the package is found from any folder
    if start == "all":
        rc, obj = pipeline._cli_runner(pipeline.BY_NAME["flavio"], ["doctor"], ws)
        assert obj, rc
    else:
        p = subprocess.run([sys.executable, "-m", "hepmate", "doctor", "--json", "--workspace", str(ws)], cwd=ws,
                           env=tools.subprocess_env(), capture_output=True, text=True, encoding="utf-8")
        assert json.loads(p.stdout), p.stderr
    assert seen() == {f"[{own}][]"}


def test_child_env_and_back(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/mine")
    env = childenv.child_env("/package")
    assert env["PYTHONPATH"] == os.pathsep.join(["/package", "/mine"]) and os.environ["PYTHONPATH"] == "/mine"
    childenv.restore_user_path()                                          # not a child: nothing changes
    assert os.environ["PYTHONPATH"] == "/mine"
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    childenv.restore_user_path()
    assert os.environ["PYTHONPATH"] == "/mine" and childenv.USER_PATH not in os.environ
