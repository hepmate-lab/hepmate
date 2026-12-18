"""Differences between Linux, macOS and Windows that several modules need."""
import os
import subprocess


def lower_priority(nice):
    """Keyword arguments of ``subprocess.Popen`` that start a process with a lower priority: ``os.nice`` on Linux
    and macOS, the below-normal priority class on Windows (which has neither ``os.nice`` nor ``preexec_fn``)."""
    if not nice:
        return {}
    if os.name == "nt":
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return {"preexec_fn": lambda: os.nice(nice)}


def pid_alive(pid):
    """Whether a process with this id is running. Never ``os.kill(pid, 0)`` on Windows: there it terminates the
    process instead of probing it."""
    pid = int(pid)
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:          # it exists, owned by someone else
            return True
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5                  # access denied: it exists; otherwise there is none
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259                             # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def stdin_is_terminal():
    """Whether someone can answer a question on standard input. On Windows ``isatty()`` is also true for ``NUL``
    (``stdin=DEVNULL``, a scheduled task), so there the console itself is asked."""
    import sys
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        if os.name != "nt":
            return True
        import ctypes
        import msvcrt
        from ctypes import wintypes
        mode = wintypes.DWORD()
        return bool(ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(sys.stdin.fileno()), ctypes.byref(mode)))
    except (AttributeError, ValueError, OSError):
        return False


def kill_tree(proc):
    """Stop a process started with :func:`tree_kwargs` and every process it started (wolframscript starts a
    Mathematica kernel, which would otherwise keep running and keep the output pipe open)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()


def tree_kwargs():
    """Keyword arguments of ``subprocess.Popen`` that make the process the head of a group, so that
    :func:`kill_tree` reaches its children too."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def run_text(cmd, timeout=None, **kw):
    """``subprocess.run(cmd, text=True)`` (UTF-8, errors replaced, output captured with standard error) whose
    timeout stops the program and everything it started. Returns ``(output, returncode, timed_out)``; after a
    timeout the returncode is None and the output is what was read."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                         encoding="utf-8", errors="replace", **tree_kwargs(), **kw)
    try:
        out, _ = p.communicate(timeout=timeout)
        return out, p.returncode, False
    except subprocess.TimeoutExpired:
        kill_tree(p)
        try:
            out, _ = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:            # something still holds the pipe: give up reading it
            p.kill()
            out = ""
        return out, None, True


# ------------------------------------------------------------------ WSL (HEPmate inside Linux on Windows)
# On Windows HEPmate runs inside WSL (decision of the user, 8 Dec 2026): Linux with its compilers, and Windows only
# for the browser, the Downloads folder and the Start menu. Windows programs are reachable from WSL ("interop").
def in_wsl(proc_version="/proc/version"):
    """Whether this is Linux inside WSL (Windows Subsystem for Linux)."""
    if os.name == "nt":
        return False
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open(proc_version, encoding="utf-8", errors="replace") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def wsl_distro():
    """The name of this WSL distribution (as ``wsl.exe -d`` wants it), or None."""
    return os.environ.get("WSL_DISTRO_NAME") or None


def _windows_run(args, timeout=30):
    """Output of a Windows program run from WSL (cmd.exe, powershell.exe, wslpath), or None."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (p.stdout or "").strip().splitlines()
    return out[-1].strip() if p.returncode == 0 and out else None


def windows_to_wsl_path(path):
    """A Windows path (``C:\\Users\\ana``) as seen from WSL (``/mnt/c/Users/ana``), or None."""
    return _windows_run(["wslpath", "-u", str(path)])


def wsl_to_windows_path(path):
    """A WSL path as Windows sees it (``\\\\wsl.localhost\\Ubuntu\\home\\ana`` or ``C:\\...``), or None."""
    return _windows_run(["wslpath", "-w", str(path)])


def windows_home():
    """The Windows user folder (``%USERPROFILE%``) as a path of WSL, or None outside WSL or without interop."""
    from pathlib import Path
    if not in_wsl():
        return None
    env = os.environ.get("HEPMATE_WINDOWS_HOME")              # tests and unusual set-ups
    if env:
        return Path(env)
    win = _windows_run(["cmd.exe", "/d", "/c", "echo %USERPROFILE%"])
    if not win or "%" in win:
        return None
    p = windows_to_wsl_path(win)
    return Path(p) if p and Path(p).is_dir() else None


def wsl_browser():
    """A command that opens a URL in the browser of Windows from WSL, for ``webbrowser`` (``$BROWSER``): wslview
    (package wslu) or explorer.exe; None outside WSL."""
    import shutil
    if not in_wsl():
        return None
    for name in ("wslview", "explorer.exe"):
        if shutil.which(name):
            return name
    return None


def use_windows_browser():
    """Inside WSL, make ``webbrowser`` (and Gradio's ``inbrowser``) open the browser of Windows, unless the user set
    ``$BROWSER``. Returns the command chosen, or None."""
    if os.environ.get("BROWSER"):
        return None
    cmd = wsl_browser()
    if cmd:
        os.environ["BROWSER"] = cmd
    return cmd
