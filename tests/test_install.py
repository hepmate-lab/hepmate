"""Step D0: the package files, `hepmate install` / `update` / `uninstall` / `statusline`, a work folder without
programs, the launchers for Windows and macOS (only their text: they are written on Linux) and the installer scripts.
No real uv, Claude Code or Codex is needed (an optional test builds the wheel with uv if it is there)."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate import installer, resources
from hepmate.i18n import set_language

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private config dir and menu folder, so that nothing of the real user is touched."""
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.delenv("HEPMATE_LANG", raising=False)
    set_language("en")
    yield tmp_path
    set_language("en")


def _cli(args, cwd, env=None):
    e = dict(os.environ, PYTHONPATH=str(REPO), **(env or {}))
    e.pop("HEPMATE_LANG", None)
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, env=e, capture_output=True,
                          text=True, encoding="utf-8", stdin=subprocess.DEVNULL)


# ------------------------------------------------------------------ package files
def test_resources_checkout_and_packaged(monkeypatch, tmp_path):
    assert resources.checkout() == REPO and not resources.installed()
    assert resources.path("CLAUDE.md") == REPO / "CLAUDE.md"
    assert resources.path("skills") == REPO / ".claude" / "skills"
    monkeypatch.setattr(resources, "checkout", lambda: None)
    monkeypatch.setattr(resources, "SHARED", tmp_path / "_shared")
    assert resources.installed() and resources.path("docs") == tmp_path / "_shared" / "docs"
    with pytest.raises(KeyError):
        resources.path("nothing")


def test_pyproject_maps_existing_files():
    """Every file the wheel copies into hepmate/_shared exists, under the name resources.py expects."""
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    block = text.split("[tool.hatch.build.targets.wheel.force-include]", 1)[1].split("\n[", 1)[0]
    pairs = [ln.split("=") for ln in block.splitlines() if "=" in ln and not ln.lstrip().startswith("#")]
    mapping = {a.strip().strip('"'): b.strip().strip('"') for a, b in pairs}
    for src, dst in mapping.items():
        assert (REPO / src).exists(), src
        name = dst.split("hepmate/_shared/", 1)[1]
        assert resources.path(name) == REPO / src
    assert set(resources._IN_CHECKOUT) == {d.split("hepmate/_shared/", 1)[1] for d in mapping.values()}
    assert 'hepmate = "hepmate.__main__:console"' in text


@pytest.mark.skipif(shutil.which("uv") is None or os.environ.get("HEPMATE_TEST_WHEEL") != "1",
                    reason="set HEPMATE_TEST_WHEEL=1 (needs uv and network) to build the wheel")
def test_wheel_contains_the_shared_files(tmp_path):
    import zipfile
    r = subprocess.run(["uv", "build", "--wheel", str(REPO), "-o", str(tmp_path)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    names = zipfile.ZipFile(next(tmp_path.glob("*.whl"))).namelist()
    for n in ("hepmate/_shared/CLAUDE.md", "hepmate/_shared/AGENTS.md", "hepmate/_shared/claude-settings.json",
              "hepmate/_shared/skills/analyze-model/SKILL.md", "hepmate/_shared/agents/model-runner.md", "hepmate/_shared/examples/scotogenic.yaml",
              "hepmate/_shared/docs/model-format.md", "hepmate/locales/es.json", "hepmate/data/references.json"):
        assert n in names, n
    assert not [n for n in names if "__pycache__" in n]


# ------------------------------------------------------------------ agent files
def test_agent_files_use_the_installed_command():
    files = installer.files_for(["claude", "codex"])
    for rel in ("CLAUDE.md", "AGENTS.md", ".claude/settings.json", ".claude/skills/analyze-model/SKILL.md",
                ".agents/skills/scan-and-fit/SKILL.md", ".claude/agents/model-runner.md",
                ".codex/agents/result-reviewer.toml", "docs/model-format.md", "docs/steps/spheno.md",
                "examples/scotogenic.yaml"):
        assert rel in files, rel
    assert not [r for r in files if r.startswith("docs/manual") or r.startswith("docs/assets") or r.endswith(".py")]
    for rel, data in files.items():
        if rel.endswith((".md", ".json", ".toml")) and not rel.startswith("docs/"):
            assert b"python -m hepmate" not in data and b"python3 -m hepmate" not in data, rel
    assert files["CLAUDE.md"].startswith(b"<!-- Written by 'hepmate install'")
    assert files[".claude/skills/analyze-model/SKILL.md"].startswith(b"---\n")     # front matter stays first
    st = json.loads(files[".claude/settings.json"])
    assert st["statusLine"] == {"type": "command", "command": "hepmate statusline"}
    assert "Bash(hepmate:*)" in st["permissions"]["allow"]
    assert {"Bash(hepmate clean:*)", "Bash(hepmate reset:*)"} <= set(st["permissions"]["ask"])
    assert {"Bash(hepmate install:*)", "Bash(hepmate uninstall:*)", "Edit(./docs/**)"} <= set(st["permissions"]["deny"])
    assert set(installer.files_for(["ui"])) == set()


def toml_strings(text):
    """The keys of a file of .codex/agents/ (Python 3.10 has no tomllib)."""
    import re
    d = {k: json.loads(v) for k, v in re.findall(r'^(\w+) = (".*")$', text, re.M)}
    d["developer_instructions"] = re.search(r"^developer_instructions = '''\n(.*)'''\n\Z", text, re.M | re.S).group(1)
    try:
        import tomllib
    except ImportError:
        return d
    assert tomllib.loads(text) == d
    return d


def test_subagents():
    """The two roles for work with several agents (25 Dec 2026): the same text for Claude Code and Codex, no tool that
    writes, and used only when the user asks."""
    import yaml
    files = installer.files_for(["claude", "codex"])
    names = {Path(r).stem for r in files if r.startswith(".claude/agents/")}
    assert names == {"model-runner", "result-reviewer"} == {Path(r).stem for r in files if r.startswith(".codex/agents/")}
    for name in names:
        head, body = files[f".claude/agents/{name}.md"].decode("utf-8").split("---\n", 2)[1:]
        meta = yaml.safe_load(head)
        codex = toml_strings(files[f".codex/agents/{name}.toml"].decode("utf-8"))
        assert meta["name"] == name and codex["name"] == name.replace("-", "_")
        assert codex["description"] == meta["description"] and codex["developer_instructions"] == body.strip() + "\n"
        assert "only when the user explicitly asks" in meta["description"]
        tools = {x.strip() for x in meta["tools"].split(",")}
        assert not tools & {"Write", "Edit", "NotebookEdit", "Agent"}
        assert ("Bash" in tools) == (name == "model-runner")
        for skill in str(meta.get("skills") or "").split():
            assert f".claude/skills/{skill}/SKILL.md" in files
        for rules in ("CLAUDE.md", "AGENTS.md"):
            text = files[rules].decode("utf-8")
            assert f"`{name}`" in text and f"`{codex['name']}`" in text and "only when the user asks" in text
    only = installer.files_for(["claude"])
    assert ".claude/agents/model-runner.md" in only and not [r for r in only if r.startswith(".codex")]


def test_parse_targets():
    p = installer.parse_targets
    assert p("1") == ["ui"] and p("1,2") == ["ui", "claude"] and p("3 1") == ["ui", "codex"]
    assert p("claude, codex") == ["claude", "codex"] and p("all") == ["ui", "claude", "codex"]
    for bad in ("", "4", "vscode"):
        with pytest.raises(ValueError):
            p(bad)


# ------------------------------------------------------------------ preparing a work folder
@pytest.mark.skipif(os.name == "nt", reason="the Linux menu entry, written with Linux paths")
def test_prepare_update_and_remove(home, monkeypatch):
    from hepmate import doctor
    from hepmate.workspace import load_workspace
    monkeypatch.setattr(sys, "platform", "linux")
    root = home / "My HEPmate"
    rep = installer.prepare(root, ["ui", "claude"], "es")
    assert rep["created"] and (root / "workspace.yaml").is_file() and (root / "models").is_dir()
    assert (root / "CLAUDE.md").is_file() and (root / ".claude" / "skills" / "write-model-yaml" / "SKILL.md").is_file()
    assert (root / ".claude" / "agents" / "model-runner.md").is_file() and not (root / ".codex").exists()
    assert not (root / "AGENTS.md").exists()
    desktop = home / "share" / "applications" / "hepmate.desktop"
    assert rep["shortcuts"] == [str(desktop)] and str(root) in desktop.read_text(encoding="utf-8")
    ws = load_workspace(root)
    assert ws.sarah is None and ws.spheno is None
    assert "language: es" in (root / "workspace.yaml").read_text(encoding="utf-8")
    rows = {r["name"]: r for r in doctor.collect(ws, deep=False)}
    assert rows["SARAH"]["status"] == "unconfigured" and "--sarah-src" in rows["SARAH"]["detail"]
    assert rows["SPheno"]["status"] == "unconfigured"
    record = json.loads((home / "config" / "install.json").read_text(encoding="utf-8"))
    assert record["folders"][str(root.resolve())]["targets"] == ["ui", "claude"]

    again = installer.prepare(root, ["ui", "claude"], "es")                  # nothing changed
    assert not again["written"] and not again["created"] and not again["backups"]

    (root / "CLAUDE.md").write_text("my own notes\n", encoding="utf-8")       # the user edits a file
    (root / "models" / "m.yaml").write_text("name: m\n", encoding="utf-8")
    rep = installer.prepare(root, ["claude", "codex"], "es")                  # app dropped, Codex added
    assert rep["backups"] and (root / rep["backups"][0]).read_text(encoding="utf-8") == "my own notes\n"
    assert (root / "CLAUDE.md").read_text(encoding="utf-8").startswith("<!-- Written by")
    assert (root / "AGENTS.md").is_file() and (root / ".agents" / "skills" / "analyze-model" / "SKILL.md").is_file()
    assert not desktop.exists()                                               # the launcher of this folder goes

    rep = installer.prepare(root, ["codex"], "es")                            # Claude Code dropped
    assert not (root / "CLAUDE.md").exists() and not (root / ".claude").exists()
    assert (root / "docs").is_dir() and (root / "AGENTS.md").is_file()
    assert (root / ".codex" / "agents" / "model-runner.toml").is_file()

    (root / "AGENTS.md").write_text("changed\n", encoding="utf-8")
    assert installer.uninstall_main(["--yes", "--keep-package"]) == 0
    assert (root / "AGENTS.md").read_text(encoding="utf-8") == "changed\n"                    # changed by the user: kept
    assert not (root / "docs").exists() and not (root / ".agents").exists() and not (root / ".codex").exists() and not (root / ".hepmate-install.json").exists()
    assert (root / "models" / "m.yaml").is_file() and (root / "workspace.yaml").is_file()
    assert not (home / "config" / "install.json").exists()


def test_install_command_non_interactive(home, tmp_path):
    root = tmp_path / "w"
    r = _cli(["install", "--yes", "--for", "claude", "--folder", str(root), "--language", "de", "--json"], tmp_path,
             {"HEPMATE_CONFIG_DIR": str(home / "config"), "XDG_DATA_HOME": str(home / "share")})
    assert r.returncode == 0, r.stderr
    rep = json.loads(r.stdout)
    assert rep["targets"] == ["claude"] and "CLAUDE.md" in rep["written"] and rep["shortcuts"] == []
    assert "language: de" in (root / "workspace.yaml").read_text(encoding="utf-8")
    # again without --language: the language of the work folder is kept
    r = _cli(["install", "--yes", "--for", "claude", "--folder", str(root)], tmp_path,
             {"HEPMATE_CONFIG_DIR": str(home / "config"), "XDG_DATA_HOME": str(home / "share"), "LANG": "C"})
    assert r.returncode == 0 and "HEPmate ist bereit" in r.stdout and "Claude Code:" in r.stdout
    # no terminal and no --yes: it does not hang on a question
    r = _cli(["install"], tmp_path, {"HEPMATE_CONFIG_DIR": str(home / "config")})
    assert r.returncode == 2 and "--yes" in r.stderr
    r = _cli(["install", "--yes", "--for", "vscode"], tmp_path)
    assert r.returncode == 2 and "vscode" in r.stderr


def test_warning_when_the_app_is_not_set_up(home, tmp_path):
    """Without the app among the choices, the end of 'hepmate install' (and of the installers, through
    --last-warnings) says so with the command that adds it; running it again keeps Claude Code (decision of the
    user, 7 Dec 2026)."""
    root = tmp_path / "w"
    env = {"HEPMATE_CONFIG_DIR": str(home / "config"), "XDG_DATA_HOME": str(home / "share")}
    r = _cli(["install", "--yes", "--for", "claude", "--folder", str(root), "--language", "en"], tmp_path, env)
    assert r.returncode == 0, r.stderr
    last = r.stdout.rstrip().splitlines()[-1]
    assert last.startswith("⚠ The app (HEPmate in the browser) was not set up: you chose Claude Code.")
    assert "install --for ui,claude --folder " in last and last.endswith(" --yes")
    r2 = _cli(["install", "--last-warnings"], tmp_path, env)
    assert r2.returncode == 0 and r2.stdout.strip() == last
    # again without --for: still Claude Code only (the files of Claude Code are not removed)
    r = _cli(["install", "--yes", "--folder", str(root), "--json"], tmp_path, env)
    rep = json.loads(r.stdout)
    assert rep["targets"] == ["claude"] and rep["removed"] == [] and len(rep["warnings"]) == 1
    # the command of the warning adds the app and keeps Claude Code; then nothing to warn about, unless Gradio
    # cannot be installed here (then that is the warning)
    r = _cli(["install", "--yes", "--for", "ui,claude", "--folder", str(root), "--no-shortcut", "--json"], tmp_path, env)
    rep = json.loads(r.stdout)
    assert rep["targets"] == ["ui", "claude"] and (root / "CLAUDE.md").is_file()
    assert all("was not set up" not in w for w in rep["warnings"])
    if installer.have_gradio():
        assert rep["warnings"] == []
        assert _cli(["install", "--last-warnings"], tmp_path, env).stdout == ""
    else:
        assert rep["warnings"][0].startswith("The app is not ready")


def test_install_warnings_text(home):
    rep = {"root": "/w x", "targets": ["claude", "codex"], "app_packages": None}
    w = installer.install_warnings(rep)
    assert len(w) == 1 and "Claude Code, Codex" in w[0] and "--for ui,claude,codex --folder '/w x' --yes" in w[0]
    assert installer.install_warnings({"root": "/w", "targets": ["ui"], "app_packages": None}) == []
    w = installer.install_warnings({"root": "/w", "targets": ["ui"], "app_packages": "Try: uv pip install gradio"})
    assert w == ["The app is not ready: its components (Gradio) were not installed. Try: uv pip install gradio"]


def test_wolframscript_inside_mathematica_app(tmp_path, monkeypatch):
    """On macOS wolframscript is inside Mathematica.app, not on the PATH: a new work folder takes it, and doctor
    gives the command with its path."""
    from hepmate import doctor, workspace
    from hepmate.agent import firstrun
    ws_exe = tmp_path / "Mathematica.app" / "Contents" / "MacOS" / "wolframscript"
    monkeypatch.setattr(firstrun, "find_wolframscript", lambda: ws_exe)
    monkeypatch.setattr(workspace.shutil, "which", lambda name: None)
    workspace.create_workspace(tmp_path / "w")
    assert f"wolframscript: {ws_exe}" in (tmp_path / "w" / "workspace.yaml").read_text(encoding="utf-8")
    r = doctor._wolfram("wolframscript")
    assert r["status"] == "missing" and r["found"] == str(ws_exe) and str(ws_exe) in r["detail"]
    fixes = doctor.add_fixes([r], None)
    import shlex
    assert fixes[0]["fix"].endswith(f"--wolframscript {shlex.quote(str(ws_exe))}")     # quoted on Windows


def test_interactive_questions(home, tmp_path):
    answers = iter(["xx", "es", "7", "2,3", str(tmp_path / "nuevo")])
    asked = []

    def inp(prompt):
        asked.append(prompt)
        return next(answers)

    out = io.StringIO()
    sys_stdout, sys.stdout = sys.stdout, out
    try:
        got = installer.interactive({"language": "en", "targets": ["ui"], "folder": tmp_path / "def"}, inp)
    finally:
        sys.stdout = sys_stdout
    lang, targets, folder = got
    assert lang == "es" and targets == ["claude", "codex"] and folder == tmp_path / "nuevo"
    assert asked[0].startswith("Language (") and asked[2].startswith("Tu elección [1]")   # Spanish after answering
    assert "Please write one of" in out.getvalue() and "Escribe los números" in out.getvalue()
    # a folder with other files asks before going on
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "notes.txt").write_text("x", encoding="utf-8")
    answers2 = iter(["en", "1", str(busy), "n"])
    sys.stdout = io.StringIO()
    try:
        assert installer.interactive({"language": "en", "targets": ["ui"], "folder": busy},
                                     lambda p: next(answers2)) is None
    finally:
        sys.stdout = sys_stdout


def test_statusline(tmp_path):
    root = tmp_path / "w"
    (root / "models").mkdir(parents=True)
    (root / "workspace.yaml").write_text("{}\n", encoding="utf-8")
    (root / "models" / "a.yaml").write_text("name: a\n", encoding="utf-8")
    data = json.dumps({"model": {"display_name": "Opus"}, "workspace": {"current_dir": str(root)}})
    e = dict(os.environ, PYTHONPATH=str(REPO))
    r = subprocess.run([sys.executable, "-m", "hepmate", "statusline"], input=data, capture_output=True, text=True, encoding="utf-8",
                       cwd=tmp_path, env=e)
    assert r.returncode == 0
    line = r.stdout.strip()
    assert "\033[38;2;217;102;31m" in line and "HEPmate" in line and "Opus" in line and "w · 1 model" in line
    r = subprocess.run([sys.executable, "-m", "hepmate", "statusline"], input="not json", capture_output=True,
                       text=True, encoding="utf-8", cwd=tmp_path, env=e)
    assert r.returncode == 0 and "HEPmate" in r.stdout


def test_receipt_spec(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    (tmp_path / "uv-receipt.toml").write_text(
        '[tool]\nrequirements = [{ name = "hepmate", extras = ["ui"], url = "https://example.org/main.tar.gz" }]\n'
        'python = "3.12"\n', encoding="utf-8")
    assert installer.uv_tool_env()
    assert installer.receipt_spec() == ("hepmate[ui] @ https://example.org/main.tar.gz", "3.12")
    (tmp_path / "uv-receipt.toml").write_text('[tool]\nrequirements = [{ name = "hepmate" }]\n', encoding="utf-8")
    assert installer.receipt_spec() == (None, None)
    by_hand = installer._receipt_by_hand('[tool]\nrequirements = [{ name = "hepmate", extras = ["ui"], '
                                         'path = "/x/main.zip" }]\npython = "3.12"\n')
    assert by_hand["tool"]["requirements"][0] == {"name": "hepmate", "path": "/x/main.zip", "extras": ["ui"]}
    assert by_hand["tool"]["python"] == "3.12"


# ------------------------------------------------------------------ work folder without programs
def test_init_without_programs_and_adding_them_later(tmp_path):
    ws_dir = tmp_path / "w"
    r = _cli(["init", str(ws_dir)], tmp_path)
    assert r.returncode == 0, r.stderr
    assert (ws_dir / "workspace.yaml").is_file() and (ws_dir / "tools").is_dir()
    scoto = REPO / "examples" / "scotogenic.yaml"
    (ws_dir / "models").mkdir(exist_ok=True)
    shutil.copy(scoto, ws_dir / "models" / "s.yaml")
    r = _cli(["sarah", "models/s.yaml", "--run", "spheno"], ws_dir)
    assert r.returncode == 2 and "has no SARAH" in r.stderr and "--sarah-src" in r.stderr
    r = _cli(["spheno", "models/s.yaml", "--run"], ws_dir)
    assert r.returncode == 2 and "has no SPheno" in r.stderr
    r = _cli(["models/s.yaml", "--no-extras", "--json"], ws_dir)               # the checks need no program
    assert r.returncode == 0, r.stderr
    sarah = tmp_path / "src" / "SARAH"
    (sarah / "Output").mkdir(parents=True)
    (sarah / "SARAH.m").write_text('SA`Version = "4.15.1";\n', encoding="utf-8")
    r = _cli(["init", str(ws_dir), "--sarah-src", str(sarah)], tmp_path)        # SARAH alone, later
    assert r.returncode == 0, r.stderr
    from hepmate.workspace import load_workspace
    ws = load_workspace(ws_dir)
    assert ws.sarah == (ws_dir / "tools" / "SARAH").resolve() and ws.spheno is None
    assert not (ws_dir / "tools" / "SARAH" / "Output").exists()
    r = _cli(["init", str(ws_dir), "--sarah-src", str(sarah)], tmp_path)        # twice: needs --force
    assert r.returncode == 3 and "--force" in r.stderr


def test_assistant_cannot_run_the_install_commands(tmp_path):
    from hepmate.agent.tools import COMMANDS, SUBCOMMANDS
    for c in ("install", "update", "uninstall", "statusline"):
        assert c not in COMMANDS and c in SUBCOMMANDS


# ------------------------------------------------------------------ launchers for other systems (text only)
@pytest.mark.posix_shell
def test_windows_and_mac_launchers(tmp_path, monkeypatch):
    from hepmate.agent import launcher
    root = Path("C:/Users/O'Neil/My HEPmate")
    args = launcher._windows_args(root, "claude")
    assert args.startswith("-m hepmate ui --workspace ") and '"' in args and args.endswith("--log --model claude")
    ps = launcher.windows_shortcut_script(Path("C:/x/HEPmate.lnk"), Path("C:/py/pythonw.exe"), args, root,
                                          Path("C:/i/hepmate.ico"))
    assert "CreateShortcut(" in ps and "O''Neil" in ps and "$s.Save()" in ps and "IconLocation" in ps
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shutil, "which", lambda name: None)                     # no sips: no icon
    paths, icon = launcher.install_shortcuts(tmp_path / "a b", platform="darwin")
    app = tmp_path / "Applications" / "HEPmate.app"
    assert paths == [app] and icon is None
    exe = app / "Contents" / "MacOS" / "HEPmate"
    text = exe.read_text(encoding="utf-8")
    assert os.access(exe, os.X_OK) and text.startswith("#!/bin/sh\nPATH=") and "\nexec " in text
    assert "/opt/homebrew/bin" in text and "export PATH" in text          # the Finder gives no terminal PATH
    assert f"'{(tmp_path / 'a b').resolve()}'" in exe.read_text(encoding="utf-8")
    assert "<key>CFBundleExecutable</key><string>HEPmate</string>" in (app / "Contents" / "Info.plist").read_text(encoding="utf-8")
    assert launcher.remove_shortcuts([app]) == [app] and not app.exists()


def test_job_groups_on_posix():
    from hepmate.agent import jobs
    if os.name == "posix":
        assert jobs._group_options() == {"start_new_session": True}


# ------------------------------------------------------------------ installer scripts
def test_install_scripts():
    sh = (REPO / "install.sh").read_text(encoding="utf-8")
    ps = (REPO / "install.ps1").read_text(encoding="utf-8")
    for s in (sh, ps):
        assert "astral.sh/uv/install" in s and "tool install --force --reinstall-package hepmate" in s
        assert "hepmate @ " in s and "hepmate[ui]" not in s and "HEPMATE_SOURCE" in s
    assert "</dev/tty" in sh and "set -eu" in sh
    assert '"$BIN" install --last-warnings' in sh                              # the warnings are the last lines
    # no PowerShell 'exit' inside the functions (pasted with irm | iex it would close the window); the only one is
    # the last line, for a run as a file (-File); the 'exit 1' in the command given to bash inside WSL is not one
    assert "function Install-HEPmateWsl" in ps and "function Install-HEPmateNative" in ps
    funcs = ps.split("function Show-WslHelp", 1)[1].split("\nif ($env:HEPMATE_NATIVE -eq '1')", 1)[0]
    assert [x for x in funcs.splitlines() if re.search(r"\bexit\b", x) and "sudo apt install curl >&2; exit 1; }" not in x] == []
    assert ps.rstrip().splitlines()[-1].startswith("if ($PSCommandPath -and $script:HEPmateExit) { exit $script:HEPmateExit }")
    # on Windows HEPmate runs inside WSL (docs/windows.md)
    assert "wsl --install" in ps and "-e bash -lc $cmd" in ps and "HEPMATE_WSL_DISTRO" in ps and "wslpath -a -u" in ps
    assert '"' not in ps.split("$cmd = $prefix + 'command -v curl", 1)[1].split("\n", 2)[0]   # no " for bash (PS 5.1)
    if shutil.which("sh"):
        r = subprocess.run(["sh", "-n", str(REPO / "install.sh")], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
    # the default address is the real repository (the scripts are not run here: that would install HEPmate)
    assert 'ARCHIVES="https://github.com/$REPO/archive/refs"' in sh and 'REPO="hepmate-lab/hepmate"' in sh
    assert '"$ARCHIVES/tags/$TAG.tar.gz"' in sh and 'MAIN_SOURCE="$ARCHIVES/heads/main.tar.gz"' in sh
    assert "$Archives = 'https://github.com/hepmate-lab/hepmate/archive/refs'" in ps
    assert '"$Archives/tags/$tag.zip"' in ps and "api.github.com/repos/hepmate-lab/hepmate/releases/latest" in ps
    assert "HEPMATE_VERSION=" in ps                                     # passed on to install.sh inside WSL
    assert "OWNER/REPO" not in sh and "OWNER/REPO" not in ps


@pytest.mark.posix_shell
def test_install_sh_picks_the_release(tmp_path):
    """install.sh: the latest release from GitHub's API by default, main when there is none or when asked, a given
    release as vX.Y.Z (curl replaced by a fake one; uv is a fake that records what it was asked to install)."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "curl").write_text('#!/bin/sh\ncat "$FAKE_API" 2>/dev/null || exit 22\n', encoding="utf-8")
    (bin_ / "uv").write_text('#!/bin/sh\nfor a; do last="$a"; done\necho "$last" >> "$UV_LOG"; exit 1\n',
                             encoding="utf-8")
    for f in bin_.iterdir():
        f.chmod(0o755)

    def run(api=None, **env):
        log = tmp_path / "uv.log"
        log.unlink(missing_ok=True)
        e = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "UV_LOG": str(log),
             "FAKE_API": str(api or tmp_path / "none"), **env}
        r = subprocess.run(["sh", str(REPO / "install.sh")], capture_output=True, text=True, env=e)
        return r.stdout, log.read_text().strip()

    api = tmp_path / "api.json"
    api.write_text('{\n  "url": "x",\n  "tag_name": "v1.2.0",\n  "name": "HEPmate 1.2.0"\n}\n')
    base = "hepmate @ https://github.com/hepmate-lab/hepmate/archive/refs/"
    out, got = run(api)
    assert got == base + "tags/v1.2.0.tar.gz" and "v1.2.0 (the latest release)" in out
    out, got = run()                                                     # no release yet: main
    assert got == base + "heads/main.tar.gz" and "no release was found" in out
    assert run(api, HEPMATE_VERSION="main")[1] == base + "heads/main.tar.gz"
    assert run(api, HEPMATE_VERSION="1.0.0")[1] == base + "tags/v1.0.0.tar.gz"
    assert run(api, HEPMATE_SOURCE="https://example.org/x.tar.gz")[1] == "hepmate @ https://example.org/x.tar.gz"


def test_update_source():
    """What 'hepmate update' installs, for each origin of the installation and each --version."""
    from hepmate.installer import update_source
    gh = "https://github.com/hepmate-lab/hepmate/archive/refs/"
    latest = lambda: ("v1.2.0", None)
    none = lambda: (None, "HTTP Error 404: Not Found")
    # from a release: to the latest one, or nothing to do
    assert update_source(f"hepmate @ {gh}tags/v1.0.0.tar.gz", latest=latest)[0] == f"hepmate @ {gh}tags/v1.2.0.tar.gz"
    req, msg, code = update_source(f"hepmate[ui] @ {gh}tags/v1.2.0.zip", latest=latest)
    assert req is None and code == 0 and "v1.2.0" in msg
    req, msg, code = update_source(f"hepmate @ {gh}tags/v1.0.0.tar.gz", latest=none)
    assert req is None and code == 1 and "404" in msg and "v1.0.0" in msg
    # from main: stays on main unless a release is asked for
    assert update_source(f"hepmate @ {gh}heads/main.zip", latest=latest)[0] == f"hepmate @ {gh}heads/main.zip"
    assert update_source(f"hepmate @ {gh}heads/main.zip", "latest", latest=latest)[0] == f"hepmate @ {gh}tags/v1.2.0.zip"
    assert update_source(f"hepmate[ui] @ {gh}tags/v1.2.0.tar.gz", "main")[0] == f"hepmate[ui] @ {gh}heads/main.tar.gz"
    assert update_source(f"hepmate @ {gh}heads/main.tar.gz", "1.1.0")[0] == f"hepmate @ {gh}tags/v1.1.0.tar.gz"
    assert update_source(f"hepmate @ {gh}tags/v1.1.0.tar.gz", "v1.1.0")[:2][0] is None
    # another address: reinstalled as it is; --version refused
    assert update_source("hepmate @ file:///x/hepmate")[0] == "hepmate @ file:///x/hepmate"
    assert update_source("hepmate @ file:///x/hepmate", "1.0.0")[2] == 2
    # from PyPI
    assert update_source(None)[0] == "hepmate"
    assert update_source(None, "1.0.0")[0] == "hepmate==1.0.0"
    assert update_source(None, "main")[0] == f"hepmate @ {gh}heads/main.tar.gz"


def test_every_subcommand_is_in_one_group():
    """`hepmate --help` and docs/commands.md list the subcommands by kind (COMMAND_GROUPS): each exactly once."""
    import hepmate.__main__ as hm
    from hepmate.steps import BY_ALIAS
    listed = [c for _, names in hm.COMMAND_GROUPS for c in names]
    assert len(listed) == len(set(listed))
    src = (REPO / "hepmate" / "__main__.py").read_text(encoding="utf-8")
    registered = (set(re.findall(r'sub\["([a-z0-9_]+)"\]', src)) | set(re.findall(r'"([a-z0-9]+)": [a-z0-9_]+_main\b', src))) \
        - set(BY_ALIAS) - {"statusline"}
    assert set(listed) == registered | {"check"}


def test_every_page_of_the_docs_is_in_the_manual():
    """docs/ holds the user documentation only (the developers' diary is dev/open-issues.md): every page is a
    chapter of the manual, and no page links to the diary."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_manual", REPO / "docs" / "build_manual.py")
    bm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bm)
    pages = sorted([p.name for p in (REPO / "docs").glob("*.md")]
                   + ["steps/" + p.name for p in (REPO / "docs" / "steps").glob("*.md")])
    assert sorted(bm.ORDER) == pages
    for p in pages:
        assert "open-issues" not in (REPO / "docs" / p).read_text(encoding="utf-8"), p


def test_guarded_subcommands_must_come_first(capsys):
    """The permission rules of Claude Code match the start of the command: `hepmate --lang en get ...` or
    `hepmate check clean ...` must not run the subcommand behind a rule for `hepmate get` or `hepmate clean`."""
    from hepmate.__main__ import main, SUBCOMMAND_FIRST
    for sub in SUBCOMMAND_FIRST:
        for argv in (["--lang", "en", sub, "--help"], ["--lang=es", sub, "--help"], ["check", sub, "--help"]):
            assert main(argv) == 2, argv
            err = capsys.readouterr().err
            assert sub in err and "--lang" in err
    # in first place they still parse (their own --help exits with 0)
    import pytest
    with pytest.raises(SystemExit) as e:
        main(["clean", "--help", "--lang", "en"])
    assert e.value.code == 0
    # other subcommands keep accepting --lang anywhere
    with pytest.raises(SystemExit) as e:
        main(["--lang", "en", "status", "--help"])
    assert e.value.code == 0


def test_install_questions_in_english_until_the_language_is_chosen(home, tmp_path, monkeypatch):
    """Decision of the user (17 Dec 2026): before the first question is answered nothing is in the language guessed
    from the computer; that guess is only the default answer."""
    from hepmate import i18n
    monkeypatch.setitem(i18n._state, "cli", None)        # no --lang left over from another test
    monkeypatch.setattr(installer, "system_language", lambda: "es")
    monkeypatch.setattr(installer, "stdin_is_terminal", lambda: True)
    seen = {}

    def fake(defaults, inp=input):
        seen["lang_on_screen"] = i18n.get_language()
        seen["default"] = defaults["language"]
        return None                                    # the user stops
    monkeypatch.setattr(installer, "interactive", fake)
    try:
        assert installer.install_main(["--folder", str(tmp_path / "w")]) == 1
    finally:
        set_language("en")
    assert seen["default"] == "es"
    assert seen["lang_on_screen"] == "en"
