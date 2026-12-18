"""File access for the assistant, confined to the work folder by the code (not by the prompt).

Every path is resolved (``..``, symbolic links, absolute paths) before it is used, and must end inside the work
folder. The zone of the resolved path decides what is allowed:

=================  =================================================================================
``models/``        read and write; a backup is made before an existing file changes, and a diff is returned
``exchange/``      read and write, as ``models/``: files the user and the assistant leave for each other (the
                   assistant may also copy binary files there, e.g. a figure of ``results/``)
``tools/``         read; writing needs the user's confirmation for every edit
``workspace.yaml`` read; writing needs the user's confirmation
``results/``       read only (written by the HEPmate commands, for traceability)
anything else      read only (this includes the HEPmate repository when it lives inside the work folder and
                   the assistant's own folder ``.hepmate-assistant/``)
=================  =================================================================================
"""
import difflib
import os
import shutil
from datetime import datetime
from pathlib import Path

from . import STATE_DIR
from ..workspace import EXCHANGE, models_dir, results_dir

FREE, CONFIRM, READ_ONLY = "free", "confirm", "read-only"
MAX_READ_BYTES = 400_000
MAX_WRITE_BYTES = 1_000_000
MAX_COPY_BYTES = 200_000_000        # binary copies into exchange/ (figures, data files)
MAX_DIFF_LINES = 200


class AccessError(Exception):
    """A path outside the work folder, a write to a read-only zone, or a malformed request."""


class WorkFolder:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise AccessError(f"work folder {self.root} does not exist")
        self.state = self.root / STATE_DIR

    # ------------------------------------------------------------------ paths
    def resolve(self, path):
        """Absolute, resolved path inside the work folder; AccessError otherwise."""
        if path is None or str(path).strip() == "":
            raise AccessError("empty path")
        p = Path(os.path.expanduser(str(path)))
        if not p.is_absolute():
            p = self.root / p
        r = p.resolve()                       # follows every symbolic link, also of missing parents' ancestors
        try:
            r.relative_to(self.root)
        except ValueError:
            raise AccessError(f"{path} is outside the work folder {self.root}") from None
        return r

    def rel(self, path):
        r = Path(path).resolve()
        try:
            return r.relative_to(self.root).as_posix() or "."
        except ValueError:
            return str(r)

    def zone(self, path):
        r = self.resolve(path)
        parts = r.relative_to(self.root).parts
        if not parts:
            return READ_ONLY
        if parts == ("workspace.yaml",):
            return CONFIRM
        head = parts[0]
        if head in (models_dir(self.root).name, EXCHANGE) and len(parts) > 1:
            return FREE
        if head == "tools" and len(parts) > 1:
            return CONFIRM
        return READ_ONLY

    # ------------------------------------------------------------------ reading
    def read(self, path, offset=0, limit=400, max_chars=20000):
        r = self.resolve(path)
        if r.is_dir():
            raise AccessError(f"{self.rel(r)} is a folder: use list_files")
        if not r.is_file():
            raise AccessError(f"{self.rel(r)} does not exist")
        size = r.stat().st_size
        if size > 50 * MAX_READ_BYTES:
            raise AccessError(f"{self.rel(r)} has {size} bytes: too large to read here")
        raw = r.read_bytes()
        if b"\x00" in raw[:8192]:
            return {"path": self.rel(r), "binary": True, "bytes": size,
                    "note": "binary file: not shown (images are listed by the HEPmate commands that make them)"}
        lines = raw.decode("utf-8", errors="replace").splitlines()
        offset = max(int(offset or 0), 0)
        limit = len(lines) if limit is None else max(int(limit), 1)
        chunk = lines[offset:offset + limit]
        text = "\n".join(f"{offset + i + 1:6d}  {line}" for i, line in enumerate(chunk))
        cut = len(text) > max_chars
        if cut:
            text = text[:max_chars]
        out = {"path": self.rel(r), "lines": f"{offset + 1}-{offset + len(chunk)} of {len(lines)}", "text": text}
        if cut or offset + len(chunk) < len(lines):
            out["more"] = "use offset/limit to read the rest"
        return out

    def list(self, path=".", pattern=None, max_entries=300):
        r = self.resolve(path)
        if not r.is_dir():
            raise AccessError(f"{self.rel(r)} is not a folder")
        if pattern and (".." in Path(pattern).parts or Path(pattern).is_absolute()):
            raise AccessError("the pattern must stay inside the folder (no '..', no absolute path)")
        inside_state = self.rel(r).split("/")[0] == STATE_DIR
        it = r.rglob(pattern) if pattern else sorted(r.iterdir())
        entries, n, cap = [], 0, 20 * max_entries
        for p in it:
            try:
                relp = p.relative_to(self.root)
            except ValueError:
                continue
            if not inside_state and relp.parts[:1] == (STATE_DIR,):
                continue
            if ".git" in relp.parts:
                continue
            n += 1
            if n > cap:
                break
            if len(entries) < max_entries:
                try:
                    kind = "dir" if p.is_dir() else "file"
                    entries.append({"path": relp.as_posix(), "type": kind,
                                    **({"bytes": p.stat().st_size} if kind == "file" else {})})
                except OSError:
                    pass
        if pattern:
            entries.sort(key=lambda e: e["path"])
        out = {"folder": self.rel(r), "zone": self.zone(r), "entries": entries}
        if n > len(entries):
            out["more"] = (f"{'at least ' if n > cap else ''}{n - len(entries)} more entries; "
                           "narrow the folder or the pattern")
        return out

    # ------------------------------------------------------------------ writing
    def plan_write(self, path, content):
        """Check a write and prepare it: returns a dict with zone, diff and what to do (nothing is written)."""
        if not isinstance(content, str):
            raise AccessError("content must be text")
        if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
            raise AccessError(f"content larger than {MAX_WRITE_BYTES} bytes")
        r = self.resolve(path)
        zone = self.zone(r)
        if zone == READ_ONLY:
            raise AccessError(f"{self.rel(r)} is in a read-only zone ({_zone_help(self.rel(r))}); "
                              f"write model files in models/ and other files for the user in {EXCHANGE}/")
        if r.is_dir():
            raise AccessError(f"{self.rel(r)} is a folder")
        old = r.read_bytes().decode("utf-8", errors="replace") if r.is_file() else None
        return {"path": r, "rel": self.rel(r), "zone": zone, "old": old, "new": content,
                "diff": diff_text(old, content, self.rel(r)), "created": old is None}

    def plan_edit(self, path, old_string, new_string, replace_all=False):
        r = self.resolve(path)
        if not r.is_file():
            raise AccessError(f"{self.rel(r)} does not exist (use write_file to create it)")
        text = r.read_bytes().decode("utf-8", errors="replace")
        if not old_string:
            raise AccessError("old_string is empty")
        crlf = "\r\n" in text and "\r\n" not in old_string      # a file with Windows line ends, an edit without
        if crlf:
            text = text.replace("\r\n", "\n")
        n = text.count(old_string)
        if n == 0:
            raise AccessError("old_string not found in the file (it must match exactly, including spaces)")
        if n > 1 and not replace_all:
            raise AccessError(f"old_string occurs {n} times: give more context to make it unique, or replace_all")
        new = text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1)
        if crlf:
            new = new.replace("\r\n", "\n").replace("\n", "\r\n")             # keep the line ends of the file
        return self.plan_write(r, new)

    def copy_binary(self, source, destination, overwrite=False):
        """Copy a binary file (a figure, a data file) of the work folder into exchange/, byte for byte; an existing
        different destination needs ``overwrite`` and is backed up first. ``source`` is already resolved."""
        src = Path(source)
        r = self.resolve(destination)
        if r.relative_to(self.root).parts[:1] != (EXCHANGE,) or r == self.root / EXCHANGE:
            raise AccessError(f"binary files are copied only into {EXCHANGE}/ (destination: {self.rel(r)})")
        if r.is_dir():
            raise AccessError(f"{self.rel(r)} is a folder")
        size = src.stat().st_size
        if size > MAX_COPY_BYTES:
            raise AccessError(f"{self.rel(src)} has {size} bytes: too large to copy here")
        backup = None
        if r.is_file():
            if r.read_bytes() == src.read_bytes():
                return {"path": self.rel(r), "created": False, "unchanged": True, "bytes": size}
            if not overwrite:
                raise AccessError(f"{self.rel(r)} exists and differs; choose another name, or overwrite=true (a "
                                  "backup is kept)")
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = self.state / "backups" / stamp / r.relative_to(self.root)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(r, backup)
        created = not r.exists()
        r.parent.mkdir(parents=True, exist_ok=True)
        tmp = r.with_name(f".{r.name}.tmp-{os.getpid()}")
        shutil.copyfile(src, tmp)
        os.replace(tmp, r)
        out = {"path": self.rel(r), "created": created, "unchanged": False, "bytes": size}
        if backup:
            out["backup"] = self.rel(backup)
        return out

    def apply(self, plan):
        """Write a planned change; back up the old file first. Returns a summary for the model."""
        r, backup = plan["path"], None
        if plan["old"] is not None and plan["old"] != plan["new"]:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = self.state / "backups" / stamp / r.relative_to(self.root)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(r, backup)
        r.parent.mkdir(parents=True, exist_ok=True)
        # write through a temporary file in the same folder, so a failure never leaves half a file
        tmp = r.with_name(f".{r.name}.tmp-{os.getpid()}")
        tmp.write_text(plan["new"], encoding="utf-8", newline="")     # as given: no \r added on Windows
        os.replace(tmp, r)
        out = {"path": plan["rel"], "created": plan["created"], "unchanged": plan["old"] == plan["new"],
               "diff": plan["diff"]}
        if backup:
            out["backup"] = self.rel(backup)
        return out


def _zone_help(rel):
    if rel.startswith(("results", "resultados")):
        return "results are written only by the HEPmate commands"
    if rel.startswith(STATE_DIR):
        return "the assistant's own records"
    return f"only models/ and {EXCHANGE}/ are free; tools/ and workspace.yaml need confirmation"


def diff_text(old, new, name, max_lines=MAX_DIFF_LINES):
    lines = list(difflib.unified_diff((old or "").splitlines(), new.splitlines(),
                                      fromfile=f"a/{name}" if old is not None else "/dev/null",
                                      tofile=f"b/{name}", lineterm="", n=2))
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... ({len(lines) - max_lines} more diff lines)"]
    return "\n".join(lines)
