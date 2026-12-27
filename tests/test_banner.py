"""`hepmate --version` (also -V, -v): the version, the tagline and where this HEPmate comes from."""
import json
import subprocess
import sys
from pathlib import Path

import hepmate.banner as bn

ROOT = Path(__file__).resolve().parents[1]
GH = "https://github.com/hepmate-lab/hepmate/archive/refs/"


def test_banner_lines():
    text = bn.banner("1.2.3", "github.com/hepmate-lab/hepmate v1.2.3")
    lines = text.splitlines()
    assert "HEPmate 1.2.3" in lines[0] and bn.TAGLINE in lines[1] and lines[2].endswith("(github.com/hepmate-lab/hepmate v1.2.3)")
    assert bn.banner("1.2.3").splitlines()[2].strip() == "|    |"          # nothing known: no third text


def test_short_addresses():
    assert bn._short(GH + "tags/v1.0.0.tar.gz") == "github.com/hepmate-lab/hepmate v1.0.0"
    assert bn._short(GH + "heads/main.zip") == "github.com/hepmate-lab/hepmate main"
    assert bn._short("file:///home/me/hepmate%20src") == "/home/me/hepmate src"
    assert bn._short("git+https://example.org/x/hepmate.git") == "example.org/x/hepmate.git"


def test_source_of_a_checkout():
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse"], capture_output=True).returncode:
        return                                          # an unpacked archive: no git here
    assert bn.install_source(ROOT / "hepmate").startswith("git ")
    assert str(ROOT) in bn.install_source(ROOT / "hepmate")


def test_source_of_an_installed_package(tmp_path, monkeypatch):
    import importlib.metadata as md
    import hepmate.installer as ins
    pkg = tmp_path / "site-packages" / "hepmate"
    pkg.mkdir(parents=True)
    monkeypatch.setattr(ins, "receipt_spec", lambda: (f"hepmate[ui] @ {GH}tags/v1.0.0.tar.gz", "3.12"))
    assert bn.install_source(pkg) == "github.com/hepmate-lab/hepmate v1.0.0"            # uv tool (the installer)
    monkeypatch.setattr(ins, "receipt_spec", lambda: ("hepmate @ file:///home/me/hepmate-src", "3.12"))
    assert bn.install_source(pkg) == "/home/me/hepmate-src"
    monkeypatch.setattr(ins, "receipt_spec", lambda: (None, None))

    class Dist:
        def __init__(self, direct):
            self.direct = direct

        def read_text(self, name):
            return self.direct if name == "direct_url.json" else None

    monkeypatch.setattr(md, "distribution", lambda name: Dist(json.dumps(
        {"url": "https://github.com/hepmate-lab/hepmate.git",
         "vcs_info": {"vcs": "git", "requested_revision": "v1.0.0", "commit_id": "0123456789"}})))
    assert bn.install_source(pkg) == "github.com/hepmate-lab/hepmate.git @ v1.0.0"       # pip from git
    monkeypatch.setattr(md, "distribution", lambda name: Dist(None))
    assert bn.install_source(pkg) == "PyPI"


def test_version_options():
    for opt in ("--version", "-V", "-v"):
        p = subprocess.run([sys.executable, "-m", "hepmate", opt], capture_output=True, text=True, cwd=ROOT)
        assert p.returncode == 0 and "HEPmate" in p.stdout and bn.TAGLINE in p.stdout, opt
