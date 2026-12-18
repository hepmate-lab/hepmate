"""The installed package has no repository around it: its files are in ``hepmate/_shared/``."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def test_quick_selftest_without_a_checkout(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(REPO / "hepmate", site / "hepmate", ignore=shutil.ignore_patterns("__pycache__", "_shared"))
    shutil.copytree(REPO / "examples", site / "hepmate" / "_shared" / "examples")
    code = ("from hepmate import selftest; "
            "bad = [r for r in selftest.quick() if r['status'] == 'fail']; assert not bad, bad")
    env = dict(os.environ, PYTHONPATH=str(site))
    p = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux menu entry")
def test_uninstall_keeps_a_launcher_it_did_not_make(tmp_path, monkeypatch):
    """A launcher made from a checkout survives the uninstall of folders prepared without the app."""
    from hepmate import installer
    from hepmate.agent import launcher
    for var, sub in (("HOME", "home"), ("XDG_DATA_HOME", "data"), ("HEPMATE_CONFIG_DIR", "config")):
        monkeypatch.setenv(var, str(tmp_path / sub))
    entry = launcher.entry_path()
    assert tmp_path in entry.parents
    entry.parent.mkdir(parents=True)
    entry.write_text("Exec=hepmate ui --workspace /somewhere/else\n", encoding="utf-8")
    installer.prepare(tmp_path / "work", ["claude"], "en")
    assert installer.uninstall_main(["--yes", "--keep-package"]) == 0
    assert entry.is_file()
