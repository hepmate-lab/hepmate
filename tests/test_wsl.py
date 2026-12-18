"""HEPmate inside WSL (Windows Subsystem for Linux), the supported way on Windows (docs/windows.md): detection, the
Windows Downloads folder, the browser of Windows and the Windows shortcuts written from WSL. Windows itself is
replaced by fake cmd.exe, wslpath and powershell.exe on the PATH."""
import json
import os
import sys
from pathlib import Path

import pytest

from fakeexe import fake_program
from hepmate import system

pytestmark = pytest.mark.skipif(os.name == "nt", reason="WSL is Linux")


@pytest.fixture
def wsl(monkeypatch, tmp_path):
    """Pretend to be inside WSL, with a Windows user folder and fake Windows programs on the PATH."""
    for k in ("HEPMATE_WINDOWS_HOME", "HEPMATE_DOWNLOADS_DIR", "BROWSER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    c = tmp_path / "c"                                   # what /mnt/c would be
    home = c / "Users" / "ana"
    (home / "Downloads").mkdir(parents=True)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "calls.jsonl"
    head = f"#!{sys.executable}\nimport json, sys\nopen({str(log)!r}, 'a').write(json.dumps(sys.argv) + '\\n')\n"
    fake_program(bin_ / "cmd.exe", head + "print('C:\\\\Users\\\\ana')\n")
    # wslpath: C:\X\Y <-> <tmp>/c/X/Y
    fake_program(bin_ / "wslpath", head + f"""
c = {str(c)!r}
mode, p = sys.argv[1], sys.argv[2]
if mode == '-u':
    print(c + '/' + p[3:].replace('\\\\', '/'))
else:
    print('C:\\\\' + p[len(c) + 1:].replace('/', '\\\\') if p.startswith(c) else '\\\\\\\\wsl.localhost\\\\Ubuntu' + p.replace('/', '\\\\'))
""")
    fake_program(bin_ / "powershell.exe", head + """
cmd = sys.argv[-1]
if 'GetFolderPath' in cmd:
    print('C:\\\\Users\\\\ana\\\\AppData\\\\Roaming\\\\Microsoft\\\\Windows\\\\Start Menu\\\\Programs')
    print('C:\\\\Users\\\\ana\\\\Desktop')
""")
    fake_program(bin_ / "explorer.exe", head)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    return {"home": home, "c": c, "log": log}


def calls(log):
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def test_detection(monkeypatch, tmp_path):
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    v = tmp_path / "version"
    v.write_text("Linux version 6.6.36.6-microsoft-standard-WSL2 (root@host) #1 SMP", encoding="utf-8")
    assert system.in_wsl(str(v))
    v.write_text("Linux version 6.8.0-49-generic (buildd@lcy02-amd64-103) #49-Ubuntu SMP", encoding="utf-8")
    assert not system.in_wsl(str(v))
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu-24.04")
    assert system.in_wsl(str(v)) and system.wsl_distro() == "Ubuntu-24.04"


def test_windows_home_and_downloads(wsl, monkeypatch):
    assert system.windows_home() == wsl["home"]
    from hepmate.programs import downloads_dirs
    assert wsl["home"] / "Downloads" in downloads_dirs()
    monkeypatch.delenv("WSL_DISTRO_NAME")                 # not in WSL (on Linux): no Windows folder
    monkeypatch.setattr(system, "in_wsl", lambda *a: False)
    assert system.windows_home() is None
    assert wsl["home"] / "Downloads" not in downloads_dirs()


def test_windows_home_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    monkeypatch.setenv("HEPMATE_WINDOWS_HOME", str(tmp_path))
    assert system.windows_home() == tmp_path


def test_the_browser_of_windows(wsl, monkeypatch):
    assert system.use_windows_browser() == "explorer.exe" and os.environ["BROWSER"] == "explorer.exe"
    monkeypatch.setenv("BROWSER", "firefox")              # the user's choice wins
    assert system.use_windows_browser() is None and os.environ["BROWSER"] == "firefox"


def test_wsl_arguments_of_the_shortcut(monkeypatch):
    from hepmate.agent import launcher
    monkeypatch.setattr(launcher, "command", lambda root, model=None: ["/home/ana/.local/bin/hepmate", "ui",
                                                                       "--workspace", str(root), "--log"])
    assert launcher.wsl_arguments("/home/ana/HEPmate", distro="Ubuntu") == \
        '-d Ubuntu --cd ~ -e bash -lc "exec /home/ana/.local/bin/hepmate ui --workspace /home/ana/HEPmate --log"'
    assert "--workspace '/home/ana/my models' --log\"" in launcher.wsl_arguments("/home/ana/my models",
                                                                                distro="Ubuntu")


def test_shortcuts_written_from_wsl(wsl, monkeypatch, tmp_path):
    from hepmate.agent import launcher
    monkeypatch.setattr(launcher, "command", lambda root, model=None: ["/home/ana/.local/bin/hepmate", "ui",
                                                                       "--workspace", str(root), "--log"])
    paths, icon = launcher.install_shortcuts(tmp_path / "HEPmate", platform="linux")
    ps = [c[-1] for c in calls(wsl["log"]) if Path(c[0]).name.startswith("powershell") and "CreateShortcut" in c[-1]]
    assert len(ps) == 2                                   # Start menu and desktop
    assert "Start Menu\\Programs\\HEPmate.lnk'" in ps[0] and "Desktop\\HEPmate.lnk'" in ps[1]
    assert "$s.TargetPath = 'C:\\Windows\\System32\\wsl.exe'" in ps[0] and "$s.WindowStyle = 7" in ps[0]
    assert "-d Ubuntu --cd ~ -e bash -lc" in ps[0]
    assert [p.name for p in paths] == ["HEPmate.lnk", "HEPmate.lnk"]
    assert str(paths[1]).startswith(str(wsl["c"]))         # as WSL paths, so that removing them works from WSL
    if icon is not None:                                  # the .ico is copied to the Windows user folder
        assert icon.is_file() and str(icon).startswith(str(wsl["home"]))
        assert "IconLocation = 'C:\\Users\\ana\\AppData\\Local\\hepmate\\hepmate.ico,0'" in ps[0]


def test_doctor_row(wsl, monkeypatch):
    from hepmate import doctor
    r = doctor.system_row()
    assert r["name"] == "WSL" and r["status"] == "ok" and r["version"] == "Ubuntu"
    assert str(wsl["home"] / "Downloads") in r["detail"]
    monkeypatch.setattr(system, "windows_home", lambda: None)
    assert doctor.system_row()["status"] == "warning"
    monkeypatch.delenv("WSL_DISTRO_NAME")
    monkeypatch.setattr(system, "in_wsl", lambda *a: False)
    assert doctor.system_row() is None                    # plain Linux: no row
