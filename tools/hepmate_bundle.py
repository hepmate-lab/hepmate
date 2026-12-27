#!/usr/bin/env python3
"""HEPmate bundle: pack the repository into ONE UTF-8 text file (``hepmate_bundle.txt``).

Standard library only (Python 3.10). The bundle is a faithful, compact snapshot of the source files
(see the format in ``hepmate_unbundle.py``, which must sit in the same folder) to keep in a claude.ai
Project; ``hepmate_unbundle.py`` rebuilds the tree from it. See docs/bundle.md.

Usage:
    python tools/hepmate_bundle.py                       write hepmate_bundle.txt in the repo root
    python tools/hepmate_bundle.py -o /tmp/b.txt         write it elsewhere
    python tools/hepmate_bundle.py --check               is the bundle in the Project stale?
    python tools/hepmate_bundle.py --exclude 'docs/*' --include 'docs/pipeline.md' --max-file-kb 200

Files come from ``git ls-files`` (a filesystem walk if the folder is not a git repository). Exit
status: 0 ok (``--check``: identical), 1 (``--check``: differences), 2 error or bundle > 8 MiB.
"""
import argparse
import fnmatch
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hepmate_unbundle as fmt  # noqa: E402  (shared format code)

# ------------------------------------------------------------------------------ configuration
PROJECT = "HEPmate"
DEFAULT_OUTPUT = "hepmate_bundle.txt"
MAX_BUNDLE_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_FILE_KB = 500

# Source files that are bundled: by extension, by exact name, or by folder prefix.
INCLUDE_EXTENSIONS = {".py", ".yaml", ".yml", ".json", ".md", ".tex", ".toml", ".cfg", ".txt", ".cff", ".ini",
                      ".sh", ".ps1", ".m", ".wl"}
INCLUDE_NAMES = {"CLAUDE.md", "AGENTS.md", "LICENSE", ".gitignore", "Makefile"}
INCLUDE_PREFIXES = (".claude/skills/", ".claude/agents/", ".claude/settings.json", "tests/data/")   # test fixtures without a text extension

# Never bundled (fnmatch patterns on the POSIX relative path; '*' also matches '/').
EXCLUDE_PATTERNS = [
    ".git/*", "*/.git/*", "__pycache__/*", "*/__pycache__/*", "*.pyc", ".pytest_cache/*", "*/.pytest_cache/*",
    "docs/manual/*",            # build products of the manual (PDF, .aux, .log, generated .tex ...)
    "results/*", "resultados/*",  # results of runs (resultados/: work folders before 28 Nov 2026)
    "tools/*/*",                # third-party program copies (SARAH, SPheno, ...); tools/hepmate_*.py are kept
    "*.zip",
]
GIT_TIMEOUT = 60


# ------------------------------------------------------------------------------ helpers
def posix(p) -> str:
    return Path(p).as_posix()


def git(root: Path, *args):
    """Output of a git command in ``root`` (bytes), or None if git is missing or the command fails."""
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def find_package(root: Path):
    """The Python package of the project: the top-level folder with __main__.py and pipeline.py."""
    for d in sorted(root.iterdir()):
        if d.is_dir() and (d / "__main__.py").is_file() and (d / "pipeline.py").is_file():
            return d.name
    return "unknown"


def matches(path: str, patterns) -> str | None:
    for pat in patterns:
        if fnmatch.fnmatchcase(path, pat):
            return pat
    return None


class Options:
    def __init__(self, include=(), exclude=(), max_file_kb=DEFAULT_MAX_FILE_KB, output=DEFAULT_OUTPUT,
                 include_untracked=False):
        self.include = list(include)
        self.exclude = list(EXCLUDE_PATTERNS) + list(exclude)
        self.max_bytes = int(max_file_kb * 1024)
        self.output = output
        self.include_untracked = include_untracked


def wanted_type(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (name in INCLUDE_NAMES or os.path.splitext(name)[1].lower() in INCLUDE_EXTENSIONS
            or any(path.startswith(p) for p in INCLUDE_PREFIXES))


def classify(root: Path, rel: str, opts: Options):
    """-> (data, exec_flag, None) if the file is bundled, or (None, False, reason) if it is skipped."""
    forced = matches(rel, opts.include)
    full = root / rel
    if "\n" in rel or fmt.SEP in rel or "\\" in rel:
        return None, False, "unusable file name (newline, ' | ' or backslash)"
    if rel == opts.output:
        return None, False, "the bundle itself"
    if full.is_symlink():
        return None, False, "symbolic link"
    if not full.is_file():
        return None, False, "listed but missing on disk"
    if not forced:
        pat = matches(rel, opts.exclude)
        if pat:
            return None, False, f"excluded ({pat})"
        if not wanted_type(rel):
            return None, False, "not a source file type"
    size = full.stat().st_size
    if size > opts.max_bytes:
        return None, False, f"larger than {opts.max_bytes // 1024} kB ({size // 1024} kB)"
    data = full.read_bytes()
    if b"\0" in data:
        return None, False, "binary (NUL bytes)"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None, False, "binary (not UTF-8)"
    return data, bool(full.stat().st_mode & 0o111), None


def list_files(root: Path, opts: Options):
    """-> (paths, mode, untracked) ; mode is 'git' or 'walk'."""
    out = git(root, "ls-files", "-z")
    if out is not None:
        tracked = sorted(p for p in out.decode("utf-8", "surrogateescape").split("\0") if p)
        un = git(root, "ls-files", "-z", "--others", "--exclude-standard") or b""
        untracked = sorted(p for p in un.decode("utf-8", "surrogateescape").split("\0") if p)
        return tracked, "git", untracked
    paths = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = posix(Path(dirpath).relative_to(root))
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__", ".pytest_cache"))
        paths += [rel_dir + f for f in filenames]
    return sorted(paths), "walk", []


def collect(root: Path, opts: Options):
    """-> dict with the selected files, the skipped ones and the git state."""
    paths, mode, untracked = list_files(root, opts)
    selected, skipped, untracked_in = [], [], []
    for rel in paths + (untracked if opts.include_untracked else []):
        data, ex, why = classify(root, rel, opts)
        if why:
            skipped.append((rel, why))
        else:
            selected.append((rel, data, ex))
    for rel in untracked if not opts.include_untracked else []:
        data, ex, why = classify(root, rel, opts)
        if not why:
            untracked_in.append(rel)
    selected.sort(key=lambda t: t[0])
    state = {"mode": mode, "commit": "unknown", "dirty": "unknown", "status": []}
    if mode == "git":
        head = git(root, "rev-parse", "HEAD")
        if head:
            state["commit"] = head.decode().strip()
        st = git(root, "status", "--porcelain")
        if st is not None:
            lines = [ln for ln in st.decode("utf-8", "replace").splitlines()
                     if ln[3:].strip().strip('"') != opts.output]
            state["status"] = lines
            state["dirty"] = "yes" if lines else "no"
    return {"selected": selected, "skipped": skipped, "untracked_included": untracked_in, "git": state}


def build_bundle(root: Path, found, now=None):
    now = now or datetime.now(timezone.utc)
    sel = found["selected"]
    total = sum(len(d) for _, d, _ in sel)
    g = found["git"]
    head = [fmt.MAGIC, f"format_version: {fmt.FORMAT_VERSION}", f"project: {PROJECT}",
            f"generated_utc: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}", f"package_dir: {find_package(root)}",
            f"git_commit: {g['commit']}"]
    n = len(g["status"])
    head.append("git_dirty: " + (f"yes ({n} entries)" if g["dirty"] == "yes" else g["dirty"]))
    head += [f"git_status: {s}" for s in g["status"]]
    head += [f"files: {len(sel)}", f"bytes: {total}", fmt.TREE_MARK]
    head += [f"{len(d):>9} {fmt.line_count(d):>6} {rel}" + ("  (exec)" if ex else "") for rel, d, ex in sel]
    head.append(fmt.FILES_MARK)
    parts = ["\n".join(head).encode("utf-8") + b"\n"]
    for rel, data, ex in sel:
        parts.append(fmt.file_header(rel, len(data), fmt.sha12(data), ex))
        parts.append(fmt.encode_content(data))
        parts.append(fmt.END_LINE + b"\n")
    return b"".join(parts)


def report_skipped(skipped, out):
    if not skipped:
        return
    print(f"Skipped {len(skipped)} files:", file=out)
    by = {}
    for rel, why in skipped:
        by.setdefault(why, []).append(rel)
    for why, items in sorted(by.items()):
        print(f"  - {why}: {len(items)}", file=out)
        for rel in items:
            print(f"      {rel}", file=out)


def compare(old_entries, selected):
    """-> (differ, new, deleted) path lists between a bundle and the current selection."""
    old = {e.path: e for e in old_entries}
    cur = {rel: data for rel, data, _ in selected}
    differ = sorted(p for p in cur if p in old and (len(cur[p]) != old[p].size or fmt.sha12(cur[p]) != old[p].sha12))
    return differ, sorted(set(cur) - set(old)), sorted(set(old) - set(cur))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hepmate_bundle.py", description="Pack the repository into one text file.")
    ap.add_argument("-o", "--output", help=f"bundle file (default: {DEFAULT_OUTPUT} in the repository root)")
    ap.add_argument("--root", help="repository root (default: the parent of the folder holding this script)")
    ap.add_argument("--include", action="append", default=[], metavar="PATTERN",
                    help="also bundle files matching this fnmatch pattern, overriding the default exclusions and file types")
    ap.add_argument("--exclude", action="append", default=[], metavar="PATTERN", help="do not bundle files matching this pattern")
    ap.add_argument("--max-file-kb", type=float, default=DEFAULT_MAX_FILE_KB, help="skip files larger than this (default 500)")
    ap.add_argument("--include-untracked", action="store_true", help="also bundle untracked, not-ignored files (git mode)")
    ap.add_argument("--check", action="store_true", help="compare an existing bundle with the repository; write nothing")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve() if a.root else Path(__file__).resolve().parent.parent
    out_path = Path(a.output) if a.output else root / DEFAULT_OUTPUT
    try:
        out_rel = posix(out_path.resolve().relative_to(root))
    except ValueError:
        out_rel = ""                      # the bundle is outside the repository
    opts = Options(a.include, a.exclude, a.max_file_kb, out_rel or DEFAULT_OUTPUT, a.include_untracked)
    found = collect(root, opts)
    sel, g = found["selected"], found["git"]
    if a.check:
        return run_check(root, out_path, found)
    data = build_bundle(root, found)
    total = sum(len(d) for _, d, _ in sel)
    if len(data) > MAX_BUNDLE_BYTES:
        print(f"ERROR: the bundle would be {len(data) / 1048576:.2f} MiB, above the {MAX_BUNDLE_BYTES // 1048576} MiB limit. "
              "Nothing was written. Largest files:", file=sys.stderr)
        for rel, d, _ in sorted(sel, key=lambda t: -len(t[1]))[:10]:
            print(f"  {len(d):>10} bytes  {rel}", file=sys.stderr)
        print("Use --exclude PATTERN or --max-file-kb N to reduce it.", file=sys.stderr)
        return 2
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    report_skipped(found["skipped"], sys.stdout)
    print(f"Bundle: {out_path}  ({len(data)} bytes)")
    print(f"  files: {len(sel)}  content bytes: {total}  package: {find_package(root)}")
    print(f"  commit: {g['commit']}  dirty: {g['dirty']}  source: {found['git']['mode']}")
    if g["mode"] == "walk":
        print("  WARNING: not a git repository (or git is unavailable): files come from a filesystem walk "
              "and the commit is unknown.")
    if g["dirty"] == "yes":
        print(f"  WARNING: the working tree is DIRTY ({len(g['status'])} entries); the bundle holds the files as they are on disk:")
        for s in g["status"]:
            print(f"      {s}")
    if found["untracked_included"]:
        print("  WARNING: untracked files that WOULD be bundled (not included; use --include-untracked or git add):")
        for rel in found["untracked_included"]:
            print(f"      {rel}")
    return 0


def run_check(root: Path, bundle: Path, found):
    try:
        header, entries = fmt.parse_bundle(bundle.read_bytes())
    except (OSError, fmt.BundleError) as e:
        print(f"error: cannot read {bundle}: {e}", file=sys.stderr)
        return 2
    differ, new, deleted = compare(entries, found["selected"])
    g = found["git"]
    same_commit = header.get("git_commit") == g["commit"]
    print(f"Bundle: {bundle}")
    print(f"  made at commit {header.get('git_commit', '?')} on {header.get('generated_utc', '?')} "
          f"(dirty: {header.get('git_dirty', '?')}); repository now at {g['commit']} (dirty: {g['dirty']})")
    for title, items in (("Modified", differ), ("New (not in the bundle)", new), ("Deleted (only in the bundle)", deleted)):
        if items:
            print(f"  {title}: {len(items)}")
            for p in items:
                print(f"      {p}")
    if not (differ or new or deleted):
        print("  The bundle is up to date: every file is identical." + ("" if same_commit else " (the commit differs, the files do not)"))
        return 0
    print("  The bundle is STALE: regenerate it and replace it in the Project.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
