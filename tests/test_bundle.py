"""tools/hepmate_bundle.py and tools/hepmate_unbundle.py: a faithful round trip, skipping, --check."""
import importlib.util
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(TOOLS))
    spec.loader.exec_module(mod)
    return mod


bundle = load("hepmate_bundle")
unbundle = load("hepmate_unbundle")

TRICKY = (b"normal line\n"
          b"### FILE: fake.txt | bytes=3 | sha256=000000000000\n"
          b"x\n"
          b"### END FILE\n"
          b"\\### END FILE\n"
          b"\\\n"
          b"###\n"
          b"  ### END FILE (indented)\n"
          b"last line without newline: ### END FILE")


def make_repo(tmp_path, git=True):
    r = tmp_path / "repo"
    (r / "pkg").mkdir(parents=True)
    (r / "pkg" / "__main__.py").write_text("print('hi')\n", encoding="utf-8")
    (r / "pkg" / "pipeline.py").write_text("# pipeline\n", encoding="utf-8")
    (r / "pkg" / "locales").mkdir()
    (r / "pkg" / "locales" / "es.json").write_text('{"Informe": "Año núm. 1 ¿qué? 中文"}\n', encoding="utf-8")
    (r / "docs").mkdir()
    (r / "docs" / "a b.md").write_text("# spaces in the name\n", encoding="utf-8")
    (r / "tricky.txt").write_bytes(TRICKY)
    (r / "noeol.txt").write_bytes(b"no newline at the end")
    (r / "empty.txt").write_bytes(b"")
    (r / "blank.txt").write_bytes(b"\n\n")
    (r / "crlf.txt").write_bytes(b"one\r\ntwo\r\nlone cr\rend\r\n")
    (r / "run.sh").write_bytes(b"#!/bin/sh\necho hi\n")
    os.chmod(r / "run.sh", 0o755)
    (r / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0binary")
    (r / "data.txt").write_bytes(b"looks like text\0but has a NUL")
    (r / "latin1.txt").write_bytes("caf\xe9\n".encode("latin-1"))
    (r / "big.txt").write_text("x" * 2048, encoding="utf-8")
    (r / "docs" / "manual").mkdir()
    (r / "docs" / "manual" / "m.tex").write_text("generated\n", encoding="utf-8")
    (r / "results" / "M").mkdir(parents=True)
    (r / "results" / "M" / "out.json").write_text("{}\n", encoding="utf-8")
    (r / "tools" / "SARAH").mkdir(parents=True)
    (r / "tools" / "SARAH" / "x.m").write_text("third party\n", encoding="utf-8")
    (r / "tools" / "hepmate_own.py").write_text("# kept\n", encoding="utf-8")
    (r / "pkg" / "__pycache__").mkdir()
    (r / "pkg" / "__pycache__" / "a.pyc").write_bytes(b"\0")
    if git:
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "init", "-q"], cwd=r, check=True)
        subprocess.run(["git", "add", "-f", "."], cwd=r, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=r, check=True, env=env)
    return r


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def run_bundle(repo, *extra):
    out = repo.parent / "b.txt"
    rc = bundle.main(["--root", str(repo), "-o", str(out), "--max-file-kb", "1", *extra])
    return rc, out


def same_tree(a: Path, b: Path, names):
    for n in names:
        assert (a / n).read_bytes() == (b / n).read_bytes(), n
        assert bool((a / n).stat().st_mode & stat.S_IXUSR) == bool((b / n).stat().st_mode & stat.S_IXUSR), n


@pytest.mark.posix_shell
@needs_git
def test_round_trip_and_skipping(tmp_path, capsys):
    repo = make_repo(tmp_path)
    rc, out = run_bundle(repo)
    assert rc == 0
    text = capsys.readouterr().out
    for skipped in ("image.png", "data.txt", "latin1.txt", "big.txt", "docs/manual/m.tex", "results/M/out.json",
                    "tools/SARAH/x.m", "pkg/__pycache__/a.pyc"):
        assert skipped in text
    header, entries = unbundle.parse_bundle(out.read_bytes())
    paths = [e.path for e in entries]
    assert paths == sorted(paths) and header["package_dir"] == "pkg" and header["git_dirty"] == "no"
    assert "tools/hepmate_own.py" in paths and "image.png" not in paths and "docs/manual/m.tex" not in paths
    target = tmp_path / "out"
    assert unbundle.main([str(out), str(target)]) == 0
    same_tree(repo, target, paths)
    assert (target / "run.sh").stat().st_mode & stat.S_IXUSR
    assert (target / "tricky.txt").read_bytes() == TRICKY
    assert (target / "pkg" / "locales" / "es.json").read_text(encoding="utf-8").count("中文") == 1


@needs_git
def test_the_real_repository_round_trips(tmp_path):
    out = tmp_path / "real.txt"
    assert bundle.main(["--root", str(ROOT), "-o", str(out)]) == 0
    header, entries = unbundle.parse_bundle(out.read_bytes())
    assert not [e for e in entries if e.problems] and len(entries) == int(header["files"])
    target = tmp_path / "rebuilt"
    assert unbundle.main([str(out), str(target)]) == 0
    same_tree(ROOT, target, [e.path for e in entries])


@pytest.mark.posix_shell
def test_works_without_git(tmp_path, capsys):
    repo = make_repo(tmp_path, git=False)
    rc, out = run_bundle(repo)
    assert rc == 0 and "not a git repository" in capsys.readouterr().out
    header, entries = unbundle.parse_bundle(out.read_bytes())
    assert header["git_commit"] == "unknown" and "tricky.txt" in [e.path for e in entries]
    assert "pkg/__pycache__/a.pyc" not in [e.path for e in entries]


@pytest.mark.posix_shell
@needs_git
def test_dirty_tree_and_untracked_are_reported(tmp_path, capsys):
    repo = make_repo(tmp_path)
    (repo / "noeol.txt").write_text("changed\n", encoding="utf-8")
    (repo / "new.py").write_text("x = 1\n", encoding="utf-8")
    rc, out = run_bundle(repo)
    text = capsys.readouterr().out
    assert rc == 0 and "DIRTY" in text and "new.py" in text and "WOULD be bundled" in text
    header, entries = unbundle.parse_bundle(out.read_bytes())
    assert header["git_dirty"].startswith("yes") and "new.py" not in [e.path for e in entries]
    assert [e for e in entries if e.path == "noeol.txt"][0].content == b"changed\n"
    rc, out2 = run_bundle(repo, "--include-untracked")
    assert "new.py" in [e.path for e in unbundle.parse_bundle(out2.read_bytes())[1]]


@pytest.mark.posix_shell
@needs_git
def test_check_detects_changes(tmp_path, capsys):
    repo = make_repo(tmp_path)
    rc, out = run_bundle(repo)
    capsys.readouterr()
    assert bundle.main(["--root", str(repo), "-o", str(out), "--max-file-kb", "1", "--check"]) == 0
    assert "up to date" in capsys.readouterr().out
    (repo / "tricky.txt").write_bytes(TRICKY + b"!")
    (repo / "added.md").write_text("new\n", encoding="utf-8")
    (repo / "empty.txt").unlink()
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    assert bundle.main(["--root", str(repo), "-o", str(out), "--max-file-kb", "1", "--check"]) == 1
    text = capsys.readouterr().out
    assert "STALE" in text and "tricky.txt" in text and "added.md" in text and "empty.txt" in text
    assert text.index("Modified") < text.index("tricky.txt") < text.index("New")


@pytest.mark.posix_shell
def test_unbundle_modes_and_safety(tmp_path, capsys):
    repo = make_repo(tmp_path, git=False)
    rc, out = run_bundle(repo)
    capsys.readouterr()
    assert unbundle.main([str(out), "--list"]) == 0
    listing = capsys.readouterr().out
    assert "run.sh" in listing and "(exec)" in listing and "tricky.txt" in listing
    target = tmp_path / "t"
    assert unbundle.main([str(out), str(target), "--only", "docs/", "noeol.txt"]) == 0
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == ["a b.md", "noeol.txt"]
    assert unbundle.main([str(out), str(target)]) == 2                                   # not empty
    assert unbundle.main([str(out), str(target), "--force"]) == 0
    assert unbundle.main([str(out), str(tmp_path / "t2"), "--only", "nope.txt"]) == 2
    assert unbundle.main([str(out)]) == 2                                                # no target


@pytest.mark.posix_shell
def test_corruption_and_unsafe_paths_are_detected(tmp_path, capsys):
    repo = make_repo(tmp_path, git=False)
    rc, out = run_bundle(repo)
    raw = out.read_bytes()
    bad = tmp_path / "bad.txt"
    bad.write_bytes(raw.replace(b"echo hi", b"echo ho"))
    capsys.readouterr()
    assert unbundle.main([str(bad), str(tmp_path / "x")]) == 1
    assert "MISMATCH run.sh" in capsys.readouterr().err
    evil = tmp_path / "evil.txt"
    evil.write_bytes(raw.replace(b"### FILE: run.sh", b"### FILE: ../run.sh"))
    assert unbundle.main([str(evil), str(tmp_path / "y")]) == 2
    junk = tmp_path / "junk.txt"
    junk.write_text("hello\n", encoding="utf-8")
    assert unbundle.main([str(junk), str(tmp_path / "z")]) == 2


@pytest.mark.posix_shell
@needs_git
def test_oversized_bundle_fails_loudly(tmp_path, capsys, monkeypatch):
    repo = make_repo(tmp_path)
    monkeypatch.setattr(bundle, "MAX_BUNDLE_BYTES", 500)
    rc, out = run_bundle(repo)
    assert rc == 2 and not out.exists()
    assert "Largest files" in capsys.readouterr().err


@pytest.mark.posix_shell
def test_include_and_exclude_options(tmp_path):
    repo = make_repo(tmp_path, git=False)
    rc, out = run_bundle(repo, "--exclude", "docs/*", "--include", "image.png")
    paths = [e.path for e in unbundle.parse_bundle(out.read_bytes())[1]]
    assert "docs/a b.md" not in paths
    assert "image.png" not in paths                    # --include does not override the binary check
    rc, out = run_bundle(repo, "--include", "docs/manual/*")
    assert "docs/manual/m.tex" in [e.path for e in unbundle.parse_bundle(out.read_bytes())[1]]


def test_escape_is_reversible():
    for data in (b"", b"\n", b"a", b"a\n", b"###", b"\\", b"\\\\\n###\n", TRICKY, b"\r", b"x\r\n"):
        enc = unbundle.encode_content(data)
        assert not any(ln.startswith(b"###") for ln in enc.split(b"\n"))
        block = [ln + b"\n" for ln in enc.split(b"\n")[:-1]]
        assert unbundle.decode_content(block, len(data)) == data
