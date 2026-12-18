"""Desktop launcher for ``hepmate ui`` (Linux: a freedesktop ``.desktop`` file).

``hepmate ui --install-launcher`` writes ``$XDG_DATA_HOME/applications/hepmate.desktop`` (by default
``~/.local/share/applications``), which puts "HEPmate" in the menu of applications; from there it can be pinned to
the dock. The entry starts ``hepmate ui`` for one work folder, with the same Python as now and without a terminal,
so its messages go to ``.hepmate-assistant/ui.log`` (``--log``). Clicking it again while HEPmate is running opens
the running app instead of a second one.

On Windows the same is a shortcut in the Start menu and on the desktop (``.lnk``, made with PowerShell; it starts
``pythonw.exe -m hepmate ui`` so that no console window opens). Inside WSL, where HEPmate runs on Windows (decision
of the user, 8 Dec 2026), the shortcuts are those of Windows too, made with ``powershell.exe`` from WSL: they run
``wsl.exe -d <distribution> -e bash -lc "exec hepmate ui ..."`` in a minimized window, and the app opens in the
browser of Windows (``system.use_windows_browser``). On macOS an application bundle
``~/Applications/HEPmate.app`` whose executable is a two-line shell script. Both are written by ``hepmate install``
(``install_shortcuts``) and were not tried on a real Windows or macOS (written on Linux).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import resources
from .ui_logo import icon_path

FILE_NAME = "hepmate.desktop"


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def entry_path():
    return data_home() / "applications" / FILE_NAME


def _quote(arg):
    """One argument of the Exec key (Desktop Entry Specification): quoted when it has reserved characters."""
    s = str(arg)
    if s and not any(c in s for c in ' \t\n"\'\\><~|&;$*?#()`%'):
        return s
    for c in ('\\', '"', '`', '$'):
        s = s.replace(c, '\\' + c)
    return '"' + s.replace('%', '%%') + '"'


def _value(s):
    """A string value of a key: no line breaks, backslashes escaped."""
    return str(s).replace("\\", "\\\\").replace("\n", " ").replace("\r", " ")


def package_parent():
    return Path(__file__).resolve().parent.parent.parent                # the folder that contains hepmate/


def hepmate_executable():
    """The installed ``hepmate`` command next to this Python (or on the PATH), or None."""
    here = Path(sys.executable).parent
    for name in ("hepmate.exe", "hepmate") if os.name == "nt" else ("hepmate",):
        if (here / name).is_file():
            return here / name
    found = shutil.which("hepmate")
    return Path(found) if found else None


def command(root, model=None, python=None):
    """The argument list the launcher runs: the installed ``hepmate`` command, or (from a checkout of the
    repository, or with an explicit ``python``) that Python with the repository on its path."""
    exe = hepmate_executable() if python is None and resources.installed() else None
    if exe is not None:
        cmd = [str(exe), "ui", "--workspace", str(root), "--log"]
    else:
        cmd = ["env", f"PYTHONPATH={package_parent()}", python or sys.executable, "-m", "hepmate", "ui",
               "--workspace", str(root), "--log"]
    if model:
        cmd += ["--model", model]
    return cmd


def desktop_entry(root, model=None, python=None, icon=None):
    """Text of the .desktop file."""
    lines = ["[Desktop Entry]", "Type=Application", "Version=1.5", "Name=HEPmate",
             "Comment=" + _value(f"Your AI companion for high energy physics ({root})"),
             "Exec=" + " ".join(_quote(a) for a in command(root, model, python)),
             "Path=" + _value(root if resources.installed() else package_parent()), "Terminal=false", "Categories=Science;Physics;Education;",
             "Keywords=physics;BSM;SARAH;SPheno;assistant;", "StartupNotify=false"]
    if icon:
        lines.append("Icon=" + _value(icon))
    return "\n".join(lines) + "\n"


def install(root, model=None, python=None):
    """Write the launcher (and a copy of the icon next to it, so it survives moving the repository).
    Returns (path of the .desktop file, path of the icon or None)."""
    icon = None
    src = icon_path()
    if src is not None:
        icon = data_home() / "hepmate" / ("hepmate" + src.suffix)
        icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, icon)
    p = entry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(desktop_entry(Path(root).resolve(), model, python, icon), encoding="utf-8")
    p.chmod(0o755)
    if shutil.which("update-desktop-database"):                     # refresh the menu (optional)
        subprocess.run(["update-desktop-database", str(p.parent)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    return p, icon


# ------------------------------------------------------------------ Windows and macOS (written, not tried)
def _windows_folders(powershell="powershell"):
    """(Start menu programs folder, desktop folder) of this user, asked to Windows itself (the desktop may be
    redirected to OneDrive). From WSL ``powershell`` is ``powershell.exe`` and the paths are Windows paths."""
    ps = ("[Environment]::GetFolderPath('Programs'); [Environment]::GetFolderPath('Desktop')")
    p = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    lines = [x.strip() for x in p.stdout.splitlines() if x.strip()]
    if p.returncode != 0 or len(lines) < 2:
        raise OSError(p.stderr.strip() or "powershell did not return the folders")
    if powershell != "powershell":
        return lines[0], lines[1]                       # Windows paths, as strings (this is Linux)
    return Path(lines[0]), Path(lines[1])


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def windows_shortcut_script(lnk, target, args, workdir, icon=None, minimized=False):
    """PowerShell that writes one .lnk with WScript.Shell."""
    lines = ["$s = (New-Object -ComObject WScript.Shell).CreateShortcut(%s)" % _ps_quote(lnk),
             "$s.TargetPath = %s" % _ps_quote(target),
             "$s.Arguments = %s" % _ps_quote(args),
             "$s.WorkingDirectory = %s" % _ps_quote(workdir),
             "$s.Description = 'HEPmate: your AI companion for high energy physics'"]
    if icon:
        lines.append("$s.IconLocation = %s" % _ps_quote(f"{icon},0"))
    if minimized:
        lines.append("$s.WindowStyle = 7")             # the console of wsl.exe starts minimized
    lines.append("$s.Save()")
    return "; ".join(lines)


def _windows_args(root, model):
    args = ["-m", "hepmate", "ui", "--workspace", str(root), "--log"] + (["--model", model] if model else [])
    return subprocess.list2cmdline(args)


def install_windows(root, model=None):
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    target = pythonw if pythonw.is_file() else Path(sys.executable)
    icon = None
    src = icon_path(kinds=(".ico",))
    if src is not None:
        icon = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "hepmate" / "hepmate.ico"
        icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, icon)
    programs, desktop = _windows_folders()
    written = []
    for folder in (programs, desktop):
        lnk = folder / "HEPmate.lnk"
        script = windows_shortcut_script(lnk, target, _windows_args(root, model), root, icon)
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if p.returncode != 0:
            raise OSError(p.stderr.strip() or f"could not write {lnk}")
        written.append(lnk)
    return written, icon


WSL_EXE = r"C:\Windows\System32\wsl.exe"


def wsl_arguments(root, model=None, distro=None):
    """Arguments of ``wsl.exe`` (one Windows command line) that start ``hepmate ui`` for ``root`` inside this WSL
    distribution, through a login shell (so that ``~/.profile`` puts ``~/.local/bin`` and the programs on the
    PATH)."""
    import shlex
    from ..system import wsl_distro
    inner = "exec " + " ".join(shlex.quote(str(a)) for a in command(root, model))
    args = (["-d", distro or wsl_distro()] if (distro or wsl_distro()) else []) + ["--cd", "~", "-e", "bash", "-lc",
                                                                                    inner]
    return subprocess.list2cmdline(args)


def install_wsl(root, model=None):
    """The Windows shortcuts (Start menu and desktop) of a HEPmate that runs inside WSL, written from WSL with
    ``powershell.exe``. Returns (paths of the .lnk files as WSL paths, icon or None)."""
    from ..system import windows_home, windows_to_wsl_path, wsl_to_windows_path
    win_home = windows_home()
    if win_home is None:
        raise OSError("Windows cannot be reached from WSL (interop): run hepmate ui and open the address it shows "
                      "in your browser")
    icon_win = None
    src = icon_path(kinds=(".ico",))
    if src is not None:
        icon = win_home / "AppData" / "Local" / "hepmate" / "hepmate.ico"
        icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, icon)
        icon_win = wsl_to_windows_path(icon)
    workdir = wsl_to_windows_path(win_home) or ""
    written = []
    for folder in _windows_folders("powershell.exe"):
        lnk = folder.rstrip("\\") + "\\HEPmate.lnk"
        script = windows_shortcut_script(lnk, WSL_EXE, wsl_arguments(root, model), workdir, icon_win, minimized=True)
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                           stdin=subprocess.DEVNULL)
        if p.returncode != 0:
            raise OSError(p.stderr.strip() or f"could not write {lnk}")
        written.append(Path(windows_to_wsl_path(lnk) or lnk))
    return written, (win_home / "AppData" / "Local" / "hepmate" / "hepmate.ico") if icon_win else None


def mac_app_path():
    return Path.home() / "Applications" / "HEPmate.app"


def mac_info_plist():
    return """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>HEPmate</string>
  <key>CFBundleDisplayName</key><string>HEPmate</string>
  <key>CFBundleIdentifier</key><string>org.hepmate.app</string>
  <key>CFBundleExecutable</key><string>HEPmate</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleIconFile</key><string>hepmate</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><false/>
</dict>
</plist>
"""


def _sh_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


# An application opened from the Finder, Launchpad or the Dock gets only /usr/bin:/bin:/usr/sbin:/sbin, not the
# PATH of the terminal: the programs the app runs (gfortran and make of Homebrew, uv, pdflatex, XQuartz) are added
MAC_PATH = ("$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/local/sbin:/opt/X11/bin:"
            "/Library/TeX/texbin")


def mac_script(root, model=None):
    """The executable of the .app: a shell script that starts ``hepmate ui`` for the work folder."""
    return ("#!/bin/sh\n" + f'PATH="{MAC_PATH}:$PATH"\nexport PATH\n'
            + " ".join(["exec"] + [_sh_quote(x) for x in command(root, model)]) + "\n")


def install_mac(root, model=None):
    app = mac_app_path()
    macos = app / "Contents" / "MacOS"
    res = app / "Contents" / "Resources"
    macos.mkdir(parents=True, exist_ok=True)
    res.mkdir(parents=True, exist_ok=True)
    (app / "Contents" / "Info.plist").write_text(mac_info_plist(), encoding="utf-8")
    exe = macos / "HEPmate"
    exe.write_text(mac_script(root, model), encoding="utf-8")
    exe.chmod(0o755)
    icon = None
    src = icon_path(kinds=(".png",))
    if src is not None and shutil.which("sips"):     # sips (part of macOS) converts a PNG to .icns
        out = res / "hepmate.icns"
        p = subprocess.run(["sips", "-s", "format", "icns", str(src), "--out", str(out)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        icon = out if p.returncode == 0 and out.is_file() else None
    return [app], icon


def install_shortcuts(root, model=None, platform=None):
    """Put HEPmate in the menu of applications of this system; (list of paths written, icon or None)."""
    platform = platform or sys.platform
    root = Path(root).resolve()
    if platform.startswith("linux"):
        from ..system import in_wsl
        if in_wsl():                                    # HEPmate on Windows: the shortcuts are Windows ones
            return install_wsl(root, model)
        p, icon = install(root, model)
        return [p], icon
    if platform == "win32":
        return install_windows(root, model)
    if platform == "darwin":
        return install_mac(root, model)
    raise OSError(f"no launcher for this system ({platform})")


def remove_shortcuts(paths=(), root=None):
    """Delete the launchers of this system (and the given paths written before); the paths removed. With ``root``,
    the Linux menu entry goes only if it starts that work folder (there is one entry per user)."""
    gone = []
    if sys.platform.startswith("linux"):
        try:
            mine = root is None or str(Path(root).resolve()) in entry_path().read_text(encoding="utf-8")
        except OSError:
            mine = False
        gone = remove() if mine else []
        paths = [p for p in paths if Path(p) != entry_path()]
    for p in [Path(x) for x in paths]:
        try:
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
            else:
                continue
            gone.append(p)
        except OSError:
            pass
    return gone


def remove():
    """Delete the launcher and its icon; the paths that were removed."""
    gone = []
    for p in [entry_path()] + sorted((data_home() / "hepmate").glob("hepmate.*")):
        try:
            p.unlink()
            gone.append(p)
        except FileNotFoundError:
            pass
    return gone
