"""Fake programs written as Python scripts, runnable on every system.

On Linux and macOS the script itself is run (its first line is a shebang). Windows does not read shebangs, so a
``<name>.cmd`` next to it runs the script with the Python of the tests; that is the path to give to HEPmate.
"""
import os
import stat
import sys
from pathlib import Path


def fake_program(path, text):
    """Write ``text`` (a Python script) to ``path``, make it executable and return the path that runs it."""
    path = Path(path)
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    if os.name != "nt":
        return path
    cmd = path.with_name(path.name + ".cmd")
    cmd.write_text(f'@"{sys.executable}" "%~dp0{path.name}" %*\r\n', encoding="utf-8")
    return cmd
