"""The step registry, the renamed subcommands and the legacy results folders."""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.steps import STEPS, BY_NAME, get
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", "hepmate", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def test_registry_is_consistent():
    names = [s.name for s in STEPS]
    assert len(names) == len(set(names))
    for s in STEPS:
        importlib.import_module(f"hepmate.steps.{s.module}")
        assert all(n in BY_NAME for n in s.needs)                  # dependencies are registered steps
        if s.workspace_field:
            assert s.workspace_field in Workspace.__dataclass_fields__


def test_aliases_resolve_to_the_new_names():
    assert get("eft").name == "matchete" and get("dsix").name == "dsixtools" and get("flavio").name == "flavio"
    assert get("nonexistent") is None


@pytest.mark.parametrize("old,new", [("eft", "matchete"), ("dsix", "dsixtools")])
def test_old_subcommand_names_still_work(old, new):
    a, b = run(old, "--help"), run(new, "--help")
    assert a.returncode == 0 and b.returncode == 0
    assert a.stdout == b.stdout


def test_legacy_results_folders(tmp_path):
    ws = Workspace(tmp_path, tmp_path / "s", tmp_path / "p", "wolframscript")
    assert ws.results("M", "matchete") == tmp_path / "results" / "M" / "matchete"   # nothing yet: new name
    (tmp_path / "results" / "M" / "eft").mkdir(parents=True)
    assert ws.results("M", "matchete") == tmp_path / "results" / "M" / "eft"        # old folder is found
    (tmp_path / "results" / "M" / "matchete").mkdir()
    assert ws.results("M", "matchete") == tmp_path / "results" / "M" / "matchete"   # the new one wins


def test_yaml_matchete_block_and_old_eft_block(tmp_path):
    from hepmate import load_model
    text = (ROOT / "examples" / "scotogenic.yaml").read_text(encoding="utf-8")
    assert "\nmatchete:" in text
    new = load_model(str(ROOT / "examples" / "scotogenic.yaml"))
    old_path = tmp_path / "old.yaml"
    old_path.write_text(text.replace("\nmatchete:", "\neft:"), encoding="utf-8")
    old = load_model(str(old_path))
    assert new.eft and new.eft == old.eft
