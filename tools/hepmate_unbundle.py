#!/usr/bin/env python3
"""HEPmate unbundle: rebuild a source tree from a ``hepmate_bundle.txt`` made by ``hepmate_bundle.py``.

Standard library only (Python 3.10). This file also holds the bundle format (parser and escaping),
which ``hepmate_bundle.py`` imports, so keep the two scripts in the same folder. See docs/bundle.md.

Usage:
    python tools/hepmate_unbundle.py BUNDLE TARGET_DIR            rebuild the tree
    python tools/hepmate_unbundle.py BUNDLE --list                print the tree, write nothing
    python tools/hepmate_unbundle.py BUNDLE TARGET_DIR --only docs/pipeline.md docs/steps/
    python tools/hepmate_unbundle.py BUNDLE TARGET_DIR --force    allow a non-empty TARGET_DIR

Every byte count and sha256 prefix is verified. Exit status: 0 ok, 1 integrity mismatch,
2 usage or format error.

Format (version 1)
------------------
    === HEPMATE BUNDLE v1 ===            header: "key: value" lines (git_status may repeat)
    ...
    === TREE ===                         one line per file: "<bytes> <lines> <path>"
    ...
    === FILES ===
    ### FILE: <path> | bytes=<n> | sha256=<12 hex> [| exec]
    <content>
    ### END FILE

Content is the raw file text, except that every content line starting with ``###`` or ``\\`` gets
one extra leading ``\\`` (undone on reading), so a content line can never look like a delimiter. A
final newline is always written after the content; ``bytes`` says whether the file really had it
(file bytes == len(content) or len(content) - 1). Lines are split on b"\\n" only, so CRLF files and
bare CRs are kept exactly. ``exec`` marks files with the executable bit.
"""
import argparse
import hashlib
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

FORMAT_VERSION = 1
MAGIC = f"=== HEPMATE BUNDLE v{FORMAT_VERSION} ==="
TREE_MARK = "=== TREE ==="
FILES_MARK = "=== FILES ==="
FILE_PREFIX = b"### FILE: "
END_LINE = b"### END FILE"
SEP = " | "


class BundleError(Exception):
    """The bundle is not in the expected format."""


@dataclass
class Entry:
    path: str
    size: int
    sha12: str
    executable: bool = False
    content: bytes = b""
    problems: list = field(default_factory=list)

    @property
    def lines(self):
        return line_count(self.content)


def line_count(data: bytes) -> int:
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def sha12(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


# ---------------------------------------------------------------------------------------- escaping
def encode_content(data: bytes) -> bytes:
    """File bytes -> the text stored between the FILE and END FILE lines."""
    lines = data.split(b"\n")
    if data.endswith(b"\n") or not data:
        lines = lines[:-1]                 # the empty piece after the last newline (or of an empty file)
    chunks = []
    for ln in lines:
        if ln.startswith(b"###") or ln.startswith(b"\\"):
            ln = b"\\" + ln
        chunks.append(ln + b"\n")          # the last line gets its newline even if the file has none
    return b"".join(chunks)


def decode_content(block_lines, size: int) -> bytes:
    """Lines of a block (with their b"\\n") -> the file bytes; ``size`` resolves the final newline."""
    text = b"".join(ln[1:] if ln.startswith(b"\\") else ln for ln in block_lines)
    if len(text) == size:
        return text
    if text.endswith(b"\n") and len(text) - 1 == size:
        return text[:-1]
    raise BundleError(f"content has {len(text)} bytes but the header says {size}")


def file_header(path: str, size: int, digest: str, executable: bool) -> bytes:
    parts = [path, f"bytes={size}", f"sha256={digest}"] + (["exec"] if executable else [])
    return FILE_PREFIX + SEP.join(parts).encode("utf-8") + b"\n"


# ---------------------------------------------------------------------------------------- parsing
def parse_bundle(raw: bytes):
    """-> (header dict, [Entry]). Raises BundleError for a malformed bundle; integrity problems
    (size or sha mismatch) are recorded in ``Entry.problems`` instead."""
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    lines = [ln + b"\n" for ln in lines]
    if not lines or lines[0].rstrip(b"\n").decode("utf-8", "replace") != MAGIC:
        raise BundleError(f"not a HEPmate bundle of format v{FORMAT_VERSION} (first line must be '{MAGIC}')")
    header, i = {}, 1
    while i < len(lines) and lines[i].rstrip(b"\n").decode("utf-8", "replace") != FILES_MARK:
        s = lines[i].rstrip(b"\n").decode("utf-8", "replace")
        if ": " in s and not s.startswith(("=== ", " ")) and s.split(": ", 1)[0].replace("_", "").isalnum():
            k, v = s.split(": ", 1)
            if k == "git_status":
                header.setdefault(k, []).append(v)
            else:
                header[k] = v
        i += 1
    if i >= len(lines):
        raise BundleError(f"missing '{FILES_MARK}' line")
    i += 1
    entries = []
    while i < len(lines):
        ln = lines[i]
        if not ln.startswith(FILE_PREFIX):
            if ln.strip() == b"":
                i += 1
                continue
            raise BundleError(f"line {i + 1}: expected '### FILE: ...', found {ln[:40]!r}")
        entry = _parse_file_header(ln.rstrip(b"\n").decode("utf-8"), i + 1)
        i += 1
        block = []
        while i < len(lines) and lines[i].rstrip(b"\n") != END_LINE:
            block.append(lines[i])
            i += 1
        if i >= len(lines):
            raise BundleError(f"file {entry.path}: missing '### END FILE'")
        i += 1
        try:
            entry.content = decode_content(block, entry.size)
        except BundleError as e:
            raise BundleError(f"file {entry.path}: {e}") from None
        if len(entry.content) != entry.size:
            entry.problems.append(f"size {len(entry.content)} != {entry.size}")
        if sha12(entry.content) != entry.sha12:
            entry.problems.append(f"sha256 {sha12(entry.content)} != {entry.sha12}")
        entries.append(entry)
    for key, actual in (("files", len(entries)), ("bytes", sum(e.size for e in entries))):
        if key in header and str(actual) != header[key]:
            raise BundleError(f"header says {key}: {header[key]} but the bundle holds {actual}")
    return header, entries


def _parse_file_header(text: str, lineno: int) -> Entry:
    parts = text[len(FILE_PREFIX):].split(SEP)
    fields, executable = {}, False
    while len(parts) > 1 and (parts[-1] == "exec" or "=" in parts[-1]):
        p = parts.pop()
        if p == "exec":
            executable = True
        else:
            k, v = p.split("=", 1)
            fields[k] = v
    path = SEP.join(parts)
    if "bytes" not in fields or "sha256" not in fields or not fields["bytes"].isdigit():
        raise BundleError(f"line {lineno}: bad file header: {text!r}")
    check_safe_path(path)
    return Entry(path, int(fields["bytes"]), fields["sha256"], executable)


def check_safe_path(path: str):
    p = Path(path)
    if not path or p.is_absolute() or ".." in p.parts or "\\" in path or path.startswith("/"):
        raise BundleError(f"unsafe path in bundle: {path!r}")


# ---------------------------------------------------------------------------------------- commands
def tree_text(entries):
    return "\n".join(f"{e.size:>9} {e.lines:>6} {e.path}" + ("  (exec)" if e.executable else "") for e in entries)


def select(entries, only):
    """Entries named in ``only``: exact paths, or a directory prefix ending in '/'."""
    if not only:
        return list(entries), []
    chosen, missing = [], []
    for want in only:
        want = want.replace("\\", "/")
        hit = [e for e in entries if e.path == want or (want.endswith("/") and e.path.startswith(want))
               or (not want.endswith("/") and e.path.startswith(want + "/"))]
        if not hit:
            missing.append(want)
        for e in hit:
            if e not in chosen:
                chosen.append(e)
    return chosen, missing


def write_tree(entries, target: Path):
    root = target.resolve()
    for e in entries:
        dest = (root / e.path).resolve()
        if root not in dest.parents:
            raise BundleError(f"refusing to write outside the target: {e.path}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(e.content)
        if e.executable:
            os.chmod(dest, (dest.stat().st_mode | 0o111) & 0o7777)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hepmate_unbundle.py",
                                 description="Rebuild a source tree from a HEPmate bundle and verify it.")
    ap.add_argument("bundle", help="hepmate_bundle.txt")
    ap.add_argument("target", nargs="?", help="directory to rebuild the tree in (not needed with --list)")
    ap.add_argument("--list", action="store_true", help="print the tree and the header, write nothing")
    ap.add_argument("--only", nargs="+", metavar="PATH",
                    help="extract only these files (a path ending in / selects a directory); give it last")
    ap.add_argument("--force", action="store_true", help="allow a non-empty target directory (files are overwritten)")
    a = ap.parse_args(argv)
    try:
        raw = Path(a.bundle).read_bytes()
        header, entries = parse_bundle(raw)
    except (OSError, BundleError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    bad = [e for e in entries if e.problems]
    chosen, missing = select(entries, a.only)
    if missing:
        print("error: not in the bundle: " + ", ".join(missing), file=sys.stderr)
        return 2
    if a.list:
        for k in ("project", "generated_utc", "package_dir", "git_commit", "git_dirty", "files", "bytes"):
            if k in header:
                print(f"{k}: {header[k]}")
        for s in header.get("git_status", []):
            print(f"git_status: {s}")
        print(tree_text(chosen))
    else:
        if not a.target:
            print("error: give a target directory (or use --list)", file=sys.stderr)
            return 2
        target = Path(a.target)
        if target.exists() and not target.is_dir():
            print(f"error: {target} is not a directory", file=sys.stderr)
            return 2
        if target.is_dir() and any(target.iterdir()) and not a.force:
            print(f"error: {target} is not empty; use --force to write into it", file=sys.stderr)
            return 2
        try:
            write_tree(chosen, target)
        except (OSError, BundleError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        print(f"wrote {len(chosen)} files ({sum(e.size for e in chosen)} bytes) to {target}")
    for e in bad:
        if e in chosen:
            print(f"MISMATCH {e.path}: " + "; ".join(e.problems), file=sys.stderr)
    if header.get("git_dirty", "").startswith("yes"):
        print("note: the bundle was made from a dirty working tree (see git_status in the header)", file=sys.stderr)
    return 1 if any(e in chosen for e in bad) else 0


if __name__ == "__main__":
    sys.exit(main())
