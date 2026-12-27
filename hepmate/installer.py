"""``hepmate install``, ``hepmate update``, ``hepmate uninstall`` and ``hepmate statusline``.

``install.sh`` / ``install.ps1`` install the package (with uv) and then run ``hepmate install``, which asks three
questions (language; what to use HEPmate with: the app, Claude Code, Codex; the work folder) and prepares the work
folder:

* every choice: ``workspace.yaml`` (no programs: they are added later), ``models/``, ``results/``, ``tools/``;
* the app (``ui``): a launcher in the menu of applications (``agent/launcher.py``);
* Claude Code (``claude``): ``CLAUDE.md``, ``.claude/skills/``, ``.claude/agents/``, ``.claude/settings.json`` (permissions and the
  status line ``hepmate statusline``), ``docs/`` and ``examples/``;
* Codex (``codex``): ``AGENTS.md``, ``.agents/skills/``, ``.codex/agents/``, ``docs/`` and ``examples/``.

The agent files are the ones of the repository (``hepmate/resources.py``) with ``python -m hepmate`` replaced by
the installed command ``hepmate``. What was written, with a hash of each file, is kept in
``<work folder>/.hepmate-install.json``; ``update`` rewrites only the files that are still as HEPmate wrote them
(a file the user changed is first copied to ``<name>.backup-<date>``), and ``uninstall`` deletes only those. The
work folders prepared on this computer are listed in ``<config dir>/install.json`` (``agent/config.py``).

No external program (SARAH, SPheno, Mathematica, ...) is installed here.
"""
import argparse
import hashlib
import json
import locale
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .system import stdin_is_terminal
from . import __version__, resources
from .banner import TAGLINE
from .i18n import LANGUAGES, normalize, set_language, t

MANIFEST = ".hepmate-install.json"
TARGETS = ("ui", "claude", "codex")
CLAUDE_CODE_SETUP = "https://code.claude.com/docs/en/setup"
CODEX_SETUP = "https://developers.openai.com/codex/cli"
DOC_SKIP = ("manual", "assets")             # folders of docs/ not copied to the work folder
ORANGE, BOLD, RESET = "\033[38;2;217;102;31m", "\033[1m", "\033[0m"


# ------------------------------------------------------------------ helpers
def _sha(data):
    return hashlib.sha256(data).hexdigest()


def default_folder():
    return Path.home() / "HEPmate"


def system_language():
    """The language of the computer, if HEPmate has it (else English)."""
    cands = [os.environ.get(k) for k in ("LC_ALL", "LC_MESSAGES", "LANG")]
    try:
        cands.append(locale.getlocale()[0])
    except ValueError:
        pass
    for c in cands:
        code = normalize(c)
        if code:
            return code
    return "en"


def user_record_file():
    from .agent.config import config_dir
    return config_dir() / "install.json"


def load_record():
    try:
        d = json.loads(user_record_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_record(d):
    f = user_record_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def uv_tool_env():
    """True when this HEPmate was installed with ``uv tool install`` (its environment has uv's receipt)."""
    return (Path(sys.prefix) / "uv-receipt.toml").is_file()


def receipt_spec():
    """(requirement, python) of this tool environment from uv's receipt, when HEPmate came from an address (an
    archive URL, git or a local path) rather than from PyPI; else (None, python)."""
    f = Path(sys.prefix) / "uv-receipt.toml"
    try:
        text = f.read_text(encoding="utf-8")
    except OSError:
        return None, None
    try:
        import tomllib
        d = tomllib.loads(text)
    except ImportError:                                   # Python 3.10: the few keys needed, by hand
        d = _receipt_by_hand(text)
    except ValueError:
        return None, None
    tool = d.get("tool") or {}
    req = next((r for r in tool.get("requirements") or [] if r.get("name") == "hepmate"), None)
    python = tool.get("python")
    if not req:
        return None, python
    extras = f"[{','.join(req['extras'])}]" if req.get("extras") else ""
    if req.get("url"):
        where = req["url"]
    elif req.get("git"):
        where = "git+" + req["git"]
    elif req.get("path") or req.get("directory"):
        where = Path(req.get("path") or req.get("directory")).resolve().as_uri()
    else:
        return None, python
    return f"hepmate{extras} @ {where}", python


def _receipt_by_hand(text):
    import re
    req = {}
    m = re.search(r'\{[^}]*name\s*=\s*"hepmate"[^}]*\}', text)
    if m:
        req["name"] = "hepmate"
        for key in ("url", "git", "path", "directory"):
            v = re.search(key + r'\s*=\s*"([^"]*)"', m.group(0))
            if v:
                req[key] = v.group(1)
        ex = re.search(r'extras\s*=\s*\[([^\]]*)\]', m.group(0))
        if ex:
            req["extras"] = re.findall(r'"([^"]+)"', ex.group(1))
    py = re.search(r'^python\s*=\s*"([^"]*)"', text, re.M)
    return {"tool": {"requirements": [req] if req else [], "python": py.group(1) if py else None}}


# The app's own packages (the ``ui`` extra of pyproject.toml). The installer installs HEPmate without them and
# ``hepmate install`` adds them only when the app is chosen (decision of 29 Nov 2026: Gradio is about 270 MB, of no
# use with Claude Code or Codex).
UI_PACKAGES = ["gradio>=6,<7", "keyring"]


def have_gradio():
    import importlib.util
    importlib.invalidate_caches()
    return importlib.util.find_spec("gradio") is not None


def ensure_app_packages(say=print):
    """Gradio and keyring in this HEPmate's environment, for the app. In an environment made by ``uv tool install``
    (the installer) they are added with ``uv pip install``; elsewhere nothing is installed and the command is
    given. Returns (ok, message or None)."""
    if have_gradio():
        return True, None
    pip_cmd = f"{sys.executable} -m pip install " + " ".join(f'"{p}"' for p in UI_PACKAGES)
    uv = find_uv() if uv_tool_env() else None
    if uv:
        say(t("Installing the components of the app (Gradio, about 270 MB; a few minutes the first time) ..."))
        cmd = [uv, "pip", "install", "--python", sys.executable] + UI_PACKAGES
        p = subprocess.run(cmd)
        if p.returncode == 0 and have_gradio():
            return True, None
        return False, t("The components of the app could not be installed. Try: {0}", " ".join(cmd))
    return False, t("The app needs Gradio, which is not installed here: {0}", pip_cmd)


def update_requirement(spec):
    """The requirement that ``hepmate update`` reinstalls: the one of uv's receipt (``spec``; None for PyPI), with
    the ``ui`` extra when the app's packages are installed now, so that an update keeps them."""
    req = spec or "hepmate"
    if have_gradio() and not re.match(r"hepmate\[[^\]]*\bui\b", req):
        if req.startswith("hepmate["):
            req = req.replace("hepmate[", "hepmate[ui,", 1)
        else:
            req = "hepmate[ui]" + req[len("hepmate"):]
    return req


# Releases (decision of 10 Dec 2026): the installers take the latest release of GitHub (a tag vX.Y.Z) by default and
# main only when asked (HEPMATE_VERSION=main); 'hepmate update' moves an installation from a release to the latest
# release, keeps one from main on main, and takes another one with --version.
REPO = "hepmate-lab/hepmate"
ARCHIVES = f"https://github.com/{REPO}/archive/refs/"
_ARCHIVE = re.compile(r"^https://github\.com/hepmate-lab/hepmate/archive/refs/(tags|heads)/(.+?)\.(tar\.gz|zip)$")


def archive_ref(url):
    """(kind, name, extension) of an archive of the repository on GitHub (kind ``tags`` or ``heads``), or None."""
    m = _ARCHIVE.match(url or "")
    return m.groups() if m else None


def tag_name(version):
    """The tag of a release: ``1.0.0`` and ``v1.0.0`` are both ``v1.0.0``."""
    return "v" + version.strip().lstrip("vV")


def latest_release(timeout=15):
    """(tag of the latest release on GitHub, None) or (None, the reason it could not be read)."""
    import urllib.request
    url = os.environ.get("HEPMATE_RELEASES_API") or f"https://api.github.com/repos/{REPO}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": f"hepmate/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            tag = json.loads(r.read().decode("utf-8")).get("tag_name")
    except Exception as e:                    # no release yet (404), no network, rate limit, ...
        return None, str(getattr(e, "reason", None) or e)
    return (tag, None) if tag else (None, "no tag_name")


def update_source(spec, version=None, latest=latest_release):
    """What ``hepmate update`` installs. ``spec`` is the requirement of uv's receipt (None: from PyPI), ``version``
    the option ``--version`` (a release, ``latest`` or ``main``). Returns (requirement, message, code):
    requirement None means nothing to install (``code`` 0: already the one asked for; else an error)."""
    v = (version or "").strip()
    if spec is None:                                       # from PyPI
        if not v or v == "latest":
            return "hepmate", None, 0
        if v == "main":
            return f"hepmate @ {ARCHIVES}heads/main.tar.gz", t("Version: main (the development version)"), 0
        return f"hepmate=={v.lstrip('vV')}", None, 0
    head, _, where = spec.partition(" @ ")
    ref = archive_ref(where)
    if ref is None:                                        # a local folder, git or another address
        if v:
            return None, t("HEPmate was installed from {0}; --version works only for an installation from GitHub "
                           "(run the installer again with HEPMATE_VERSION).", where), 2
        return spec, None, 0
    kind, name, ext = ref
    if v == "main" or (not v and kind == "heads"):
        return f"{head} @ {ARCHIVES}heads/main.{ext}", t("Version: main (the development version)"), 0
    if v and v != "latest":
        tag = tag_name(v)
        if kind == "tags" and name == tag:
            return None, t("HEPmate {0} is already installed.", tag), 0
        return f"{head} @ {ARCHIVES}tags/{tag}.{ext}", t("Version: {0}", tag), 0
    tag, why = latest()
    if not tag:
        if kind == "tags":
            return None, t("Could not find the latest release of HEPmate on GitHub ({0}); {1} stays.", why, name), 1
        return None, t("Could not find the latest release of HEPmate on GitHub ({0}).", why), 1
    if kind == "tags" and name == tag:
        return None, t("HEPmate {0} is the latest release: nothing to install.", tag), 0
    return f"{head} @ {ARCHIVES}tags/{tag}.{ext}", t("Version: {0} (the latest release)", tag), 0


def find_uv():
    found = shutil.which("uv")
    if found:
        return found
    for p in (Path.home() / ".local" / "bin" / "uv", Path.home() / ".local" / "bin" / "uv.exe",
              Path.home() / ".cargo" / "bin" / "uv"):
        if p.is_file():
            return str(p)
    return None


# ------------------------------------------------------------------ the agent files
def adapt(text):
    """The repository text for an installed HEPmate: the command is ``hepmate``."""
    return text.replace("python3 -m hepmate", "hepmate").replace("python -m hepmate", "hepmate")


def _header(kind):
    return (f"<!-- Written by 'hepmate install' (HEPmate {__version__}) for {kind}. 'hepmate update' rewrites it; "
            f"if you change it, your version is kept as a .backup-<date> copy before the next update. -->\n\n")


def claude_settings():
    """``.claude/settings.json`` for the work folder: the repository permissions with the installed command, the
    install/update/uninstall commands denied, and the HEPmate status line."""
    src = resources.path("claude-settings.json")
    d = json.loads(src.read_text(encoding="utf-8")) if src.is_file() else {"permissions": {}}
    perms = d.setdefault("permissions", {})
    for key in ("allow", "deny", "ask"):
        seen, out = set(), []
        for rule in perms.get(key, []):
            rule = adapt(rule)
            if rule not in seen:
                seen.add(rule)
                out.append(rule)
        perms[key] = out
    for rule in ("Edit(./docs/**)", "Bash(hepmate install:*)", "Bash(hepmate update:*)",
                 "Bash(hepmate uninstall:*)", "Bash(hepmate migrate:*)"):
        if rule not in perms["deny"]:
            perms["deny"].append(rule)
    d["statusLine"] = {"type": "command", "command": "hepmate statusline"}
    return json.dumps(d, indent=2, ensure_ascii=False) + "\n"


def _tree(src, dest_prefix, skip=()):
    """{relative path in the work folder: bytes} for the files of a folder (text files only)."""
    out = {}
    if not src.is_dir():
        return out
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if not p.is_file() or "__pycache__" in rel.parts or (rel.parts and rel.parts[0] in skip):
            continue
        if p.suffix not in (".md", ".yaml", ".yml"):
            continue
        out[(Path(dest_prefix) / rel).as_posix()] = p.read_bytes()
    return out


def _skills(dest_prefix):
    out = {}
    for rel, data in _tree(resources.path("skills"), dest_prefix).items():
        out[rel] = adapt(data.decode("utf-8")).encode("utf-8")
    return out


def _agents():
    """{name: (front matter, instructions, whole file)} of the subagents of ``.claude/agents/`` (used only when the user asks)."""
    import yaml
    out = {}
    for rel, data in _tree(resources.path("agents"), "").items():
        text = adapt(data.decode("utf-8"))
        head, body = text.split("---\n", 2)[1:]
        out[Path(rel).stem] = (yaml.safe_load(head), body.strip() + "\n", text)
    return out


def codex_agent(meta, body):
    """A subagent in the format of Codex (``.codex/agents/<name>.toml``), from the one of Claude Code. Codex has no
    list of tools: that an agent only reads is there an instruction. Its example names have underscores."""
    if "'''" in body:
        raise ValueError("a TOML literal string cannot contain '''")
    return (f"# Written by 'hepmate install' (HEPmate {__version__}) for Codex; 'hepmate update' rewrites it.\n"
            f"name = {json.dumps(meta['name'].replace('-', '_'))}\n"
            f"description = {json.dumps(meta['description'], ensure_ascii=False)}\n"
            f"developer_instructions = '''\n{body}'''\n")


def files_for(targets):
    """{relative path: bytes} of everything HEPmate writes into a work folder for these targets."""
    out = {}
    agents = [x for x in targets if x in ("claude", "codex")]
    if agents:
        for rel, data in _tree(resources.path("docs"), "docs", skip=DOC_SKIP).items():
            out[rel] = data
        for rel, data in _tree(resources.path("examples"), "examples").items():
            out[rel] = data
    if "claude" in targets:
        out["CLAUDE.md"] = (_header("Claude Code") + adapt(resources.path("CLAUDE.md").read_text(encoding="utf-8"))
                            ).encode("utf-8")
        out.update(_skills(".claude/skills"))
        for name, (_, _, text) in _agents().items():
            out[f".claude/agents/{name}.md"] = text.encode("utf-8")
        out[".claude/settings.json"] = claude_settings().encode("utf-8")
    if "codex" in targets:
        out["AGENTS.md"] = (_header("Codex") + adapt(resources.path("AGENTS.md").read_text(encoding="utf-8"))
                            ).encode("utf-8")
        out.update(_skills(".agents/skills"))
        for name, (meta, body, _) in _agents().items():
            out[f".codex/agents/{name}.toml"] = codex_agent(meta, body).encode("utf-8")
    return out


def read_manifest(root):
    try:
        d = json.loads((Path(root) / MANIFEST).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_files(root, files, old_manifest):
    """Write the files; returns (hashes, report) with report = {"written", "unchanged", "backups"}."""
    root = Path(root)
    old = (old_manifest or {}).get("files", {})
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    hashes, rep = {}, {"written": [], "unchanged": [], "backups": []}
    for rel, data in files.items():
        p = root / rel
        h = _sha(data)
        hashes[rel] = h
        if p.is_file():
            current = _sha(p.read_bytes())
            if current == h:
                rep["unchanged"].append(rel)
                continue
            if old.get(rel) != current:                      # not as HEPmate left it: keep the user's version
                backup = p.with_name(f"{p.name}.backup-{stamp}")
                shutil.copyfile(p, backup)
                rep["backups"].append(backup.relative_to(root).as_posix())
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".hepmate-tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)
        rep["written"].append(rel)
    return hashes, rep


def remove_files(root, manifest, keep=()):
    """Delete the files HEPmate wrote that are still unchanged (except those in ``keep``); (removed, kept)."""
    root = Path(root)
    removed, kept = [], []
    for rel, h in sorted((manifest or {}).get("files", {}).items()):
        if rel in keep:
            continue
        p = root / rel
        if not p.is_file():
            continue
        if _sha(p.read_bytes()) == h:
            p.unlink()
            removed.append(rel)
        else:
            kept.append(rel)
    for rel in sorted({str(Path(r).parent) for r in removed}, key=lambda x: -len(Path(x).parts)):
        d = root / rel
        while d != root and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    return removed, kept


# ------------------------------------------------------------------ prepare one work folder
def prepare(root, targets, language=None, shortcuts=True, model=None):
    """Create or update the work folder for these targets; returns a report (dict)."""
    from .workspace import create_workspace, CONFIG
    import yaml
    root = Path(root).expanduser().resolve()
    created = create_workspace(root)
    if language:
        cfg_file = root / CONFIG
        cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
        if cfg.get("language") != language:
            cfg["language"] = language
            cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    old = read_manifest(root)
    files = files_for(targets)
    # files of targets dropped since the last time: removed if unchanged
    dropped = {k: v for k, v in old.get("files", {}).items() if k not in files}
    removed, kept = remove_files(root, {"files": dropped})
    hashes, rep = write_files(root, files, old)
    rep.update(root=str(root), created=created, removed=removed, kept=kept, targets=list(targets),
               shortcuts=[], shortcut_error=None, icon=None)
    from .agent import launcher
    if "ui" not in targets and old.get("shortcuts"):          # the app is no longer wanted here
        rep["removed"] += [str(p) for p in launcher.remove_shortcuts(old["shortcuts"], root)]
    if "ui" in targets and shortcuts:
        try:
            paths, icon = launcher.install_shortcuts(root, model)
            rep["shortcuts"], rep["icon"] = [str(p) for p in paths], (str(icon) if icon else None)
        except (OSError, subprocess.SubprocessError) as e:
            rep["shortcut_error"] = str(e)
    manifest = {"hepmate": __version__, "written": datetime.now().isoformat(timespec="seconds"),
                "targets": list(targets), "files": hashes,
                "shortcuts": (rep["shortcuts"] or old.get("shortcuts", [])) if "ui" in targets else []}
    (root / MANIFEST).write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    record = load_record()
    folders = record.setdefault("folders", {})
    folders[str(root)] = {"targets": list(targets), "language": language,
                          "updated": manifest["written"]}
    save_record(record)
    return rep


# ------------------------------------------------------------------ questions
def _ask(question, default, inp=input):
    try:
        ans = inp(f"{question} [{default}]: ").strip()
    except EOFError:
        ans = ""
    return ans or str(default)


def parse_targets(text):
    """'1,2', '1 3', 'ui claude', 'all' -> list of targets in TARGETS order; ValueError if not understood."""
    words = text.replace(",", " ").replace(";", " ").lower().split()
    if not words:
        raise ValueError(text)
    if words in (["all"], ["todo"], ["todos"], ["alle"], ["tout"], ["tous"], ["全部"]):
        return list(TARGETS)
    out = set()
    for w in words:
        if w in ("1", "2", "3"):
            out.add(TARGETS[int(w) - 1])
        elif w in TARGETS:
            out.add(w)
        elif w in ("app", "browser"):
            out.add("ui")
        elif w in ("claude-code", "claudecode"):
            out.add("claude")
        else:
            raise ValueError(w)
    return [x for x in TARGETS if x in out]


def _say(*parts):
    print(*parts, flush=True)


def interactive(defaults, inp=input):
    """Ask the three questions; returns (language, targets, folder) or None if the user stops."""
    lang = defaults["language"]
    _say("")
    _say(f"{ORANGE}{BOLD}HEPmate{RESET} {__version__} · {TAGLINE}")
    _say("")
    langs = " · ".join(f"{k} = {v}" for k, v in LANGUAGES.items())
    while True:
        ans = _ask(t("Language ({0})", langs), lang, inp)
        if normalize(ans):
            lang = set_language(normalize(ans))
            break
        _say(t("  Please write one of: {0}", ", ".join(LANGUAGES)))
    _say("")
    _say(t("What do you want to use HEPmate with? You can choose several, e.g. 1,2"))
    _say("  1  " + t("The HEPmate app (it opens in your web browser)"))
    _say("  2  Claude Code")
    _say("  3  Codex")
    default_t = ",".join(str(TARGETS.index(x) + 1) for x in defaults["targets"])
    while True:
        ans = _ask(t("Your choice"), default_t, inp)
        try:
            targets = parse_targets(ans)
            break
        except ValueError:
            _say(t("  Please write the numbers of your choices, e.g. 1 or 1,2"))
    _say("")
    folder = Path(_ask(t("Work folder (your models and results will be kept there)"), defaults["folder"], inp)
                  ).expanduser()
    if folder.exists() and not folder.is_dir():
        _say(t("✗ {0} is a file, not a folder.", folder))
        return None
    if folder.is_dir() and any(folder.iterdir()) and not (folder / "workspace.yaml").is_file():
        ans = _ask(t("{0} already has files. HEPmate will add its own next to them. Continue? (y/n)", folder),
                   t("y"), inp)
        if ans.strip().lower()[:1] not in (t("y")[:1].lower(), "y", "s", "j", "o", "是"):
            return None
    return lang, targets, folder


# ------------------------------------------------------------------ messages after preparing
def _how_to_start(rep):
    root = rep["root"]
    lines = [t("✓ HEPmate is ready in {0}", root)]
    if rep["backups"]:
        lines.append(t("  Your own versions of some files were kept as copies: {0}", ", ".join(rep["backups"])))
    if rep["kept"]:
        lines.append(t("  Kept because you changed them: {0}", ", ".join(rep["kept"])))
    lines.append("")
    lines.append(t("How to start:"))
    if "ui" in rep["targets"]:
        if rep["shortcuts"] and sys.platform == "darwin":
            lines.append("  • " + t("The app: open «HEPmate» with Launchpad or Spotlight (it is in the folder "
                                     "Applications of your home folder), or type: hepmate ui"))
        elif rep["shortcuts"]:
            lines.append("  • " + t("The app: open «HEPmate» from the menu of applications of your computer "
                                     "(or type: hepmate ui)."))
        else:
            lines.append("  • " + t("The app: type hepmate ui"))
            if rep["shortcut_error"]:
                lines.append("    " + t("(the shortcut in the menu could not be made: {0})", rep["shortcut_error"]))
        lines.append("    " + t("The first time, the app asks which language model to use."))
    if "claude" in rep["targets"]:
        lines.append("  • " + t("Claude Code: open a terminal in {0} and type: claude", root))
        if not shutil.which("claude"):
            lines.append("    " + t("Claude Code is not installed on this computer yet: {0}", CLAUDE_CODE_SETUP))
    if "codex" in rep["targets"]:
        lines.append("  • " + t("Codex: open a terminal in {0} and type: codex", root))
        if not shutil.which("codex"):
            lines.append("    " + t("Codex is not installed on this computer yet: {0}", CODEX_SETUP))
    lines.append("")
    lines.append(t("The physics programs (SARAH, SPheno, Mathematica, ...) are not installed by HEPmate: "
                   "'hepmate doctor' says which ones it finds, and 'hepmate init' adds them to the work folder."))
    from .migrate import needs_migration
    if needs_migration(root):
        lines.append(t("⚠ This work folder has the layout of an older HEPmate (e.g. modelos/ and resultados/): "
                       "'hepmate migrate --yes' in it brings it up to date."))
    if not shutil.which("hepmate"):
        lines.append(t("⚠ The command 'hepmate' is not on the PATH of this terminal yet: open a new terminal."))
    return "\n".join(lines)


# ------------------------------------------------------------------ commands
def install_main(argv):
    ap = argparse.ArgumentParser(
        prog="hepmate install",
        description=t("Prepares a work folder to use HEPmate with the app, Claude Code and/or Codex (asks three "
                      "questions; with --yes, uses the options given). No physics program is installed."))
    ap.add_argument("--for", dest="targets", help=t("what to prepare, comma-separated: ui, claude, codex "
                                                     "(def.: ui)"))
    ap.add_argument("--folder", help=t("work folder (def.: {0})", "~/HEPmate"))
    ap.add_argument("--language", help=t("language: {0}", ", ".join(LANGUAGES)))
    ap.add_argument("--no-shortcut", action="store_true", help=t("do not put HEPmate in the menu of applications"))
    ap.add_argument("--yes", "-y", action="store_true", help=t("do not ask: use the options given and the defaults"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--last-warnings", action="store_true",
                    help=t("only print again the warnings of the last 'hepmate install' (the installers end with them)"))
    a = ap.parse_args(argv)
    if a.last_warnings:
        for w in load_record().get("last_install_warnings") or []:
            print("⚠ " + w)
        return 0
    if a.language and not normalize(a.language):
        ap.error(t("--language: unknown language '{0}'", a.language))
    folder = Path(a.folder).expanduser() if a.folder else default_folder()
    # without --for: what this work folder was prepared for (running it again must not drop Claude Code or Codex),
    # else the app
    previous = [x for x in (read_manifest(folder.expanduser().resolve()).get("targets") or []) if x in TARGETS]
    try:
        targets = parse_targets(a.targets) if a.targets else (previous or ["ui"])
    except ValueError as e:
        ap.error(t("--for: unknown choice '{0}' (ui, claude, codex)", e))
    from .i18n import cli_language, workspace_language
    # --language > --lang > the language of that work folder > the language of the computer (HEPMATE_LANG is set
    # by the command line for its subprocesses, so it says nothing here)
    lang = normalize(a.language) or cli_language() or workspace_language(folder) or system_language()
    # with questions, everything is in English until the language is chosen (the first question); that guess is only
    # its default answer (decision of the user, 17 Dec 2026)
    set_language(lang if a.yes else "en")
    if not a.yes:
        if not stdin_is_terminal():
            print(t("✗ No terminal to ask the questions: run 'hepmate install' in a terminal, or give the "
                    "options with --yes"), file=sys.stderr)
            return 2
        got = interactive({"language": lang, "targets": targets, "folder": folder})
        if got is None:
            print(t("Nothing was changed."))
            return 1
        lang, targets, folder = got
    record = load_record()
    record.pop("last_install_warnings", None)
    save_record(record)
    rep = prepare(folder, targets, lang, shortcuts=not a.no_shortcut)
    if "ui" in targets:
        ok, msg = ensure_app_packages(say=(lambda s: print(s, file=sys.stderr, flush=True)) if a.json else
                                      (lambda s: print(s, flush=True)))
        rep["app_packages"] = msg
    rep["warnings"] = install_warnings(rep)
    record = load_record()
    record["last_install_warnings"] = rep["warnings"]
    save_record(record)
    if a.json:
        print(json.dumps(rep, indent=1, ensure_ascii=False))
    else:
        print("")
        print(_how_to_start(rep))
        if rep["warnings"]:
            print("")
            for w in rep["warnings"]:
                print("⚠ " + w)
    return 0


def add_app_command(root, targets):
    """The command that adds the app to a work folder prepared for ``targets``, keeping them."""
    import shlex
    from .i18n import command
    keep = [x for x in TARGETS if x in targets or x == "ui"]
    return f"{command()} install --for {','.join(keep)} --folder {shlex.quote(str(root))} --yes"


def install_warnings(rep):
    """What the user must not miss at the end of an installation: the app not set up (not chosen, or its packages
    not installed), each as one sentence with what to do (decision of the user, 7 Dec 2026)."""
    out = []
    names = {"ui": t("the app"), "claude": "Claude Code", "codex": "Codex"}
    if "ui" not in rep["targets"]:
        out.append(t("The app (HEPmate in the browser) was not set up: you chose {0}. To add it to this work folder: "
                     "{1}", ", ".join(names[x] for x in rep["targets"]), add_app_command(rep["root"], rep["targets"])))
    elif rep.get("app_packages"):
        out.append(t("The app is not ready: its components (Gradio) were not installed. {0}", rep["app_packages"]))
    return out


def _offer_migration(folder, out, inp=input):
    """If the work folder has an older layout, say so and, in a terminal, offer 'hepmate migrate'."""
    from . import migrate
    if not migrate.needs_migration(folder):
        return
    p = migrate.pending(folder)
    out(migrate.describe(p) or t("Work folder {0}: layout {1} → {2}", folder, p["layout"] or 1, p["target"]))
    if p["problems"] or not stdin_is_terminal():
        out(t("  To update it: hepmate migrate --yes --workspace {0}", folder))
        return
    try:
        ans = inp(t("Update this work folder now? (y/n)") + " ").strip().lower()
    except EOFError:
        ans = ""
    if ans[:1] in ("y", "s", "j", "o", "是"):
        rep = migrate.apply(folder)
        out(t("  ✓ layout {0}: {1} folders renamed, paths updated in {2} files", rep["layout"],
              len(rep["moved"]), len(rep["rewritten"])) if rep["done"] else t("  ✗ Nothing was changed."))
    else:
        out(t("  To update it later: hepmate migrate --yes --workspace {0}", folder))


def refresh_all(out=print):
    """Rewrite the agent files and launchers of every work folder prepared on this computer (and offer to bring an
    older work folder up to the current layout)."""
    record = load_record()
    n = 0
    for folder, info in sorted((record.get("folders") or {}).items()):
        if not (Path(folder) / "workspace.yaml").is_file():
            out(t("  – {0}: no longer a work folder, skipped", folder))
            continue
        _offer_migration(folder, out)
        rep = prepare(folder, info.get("targets") or ["ui"], info.get("language"))
        out(t("  ✓ {0}: {1} files updated", folder, len(rep["written"])) +
            (t(", copies of your versions: {0}", ", ".join(rep["backups"])) if rep["backups"] else ""))
        n += 1
    if not n:
        out(t("  No work folder prepared with 'hepmate install' on this computer."))
    return 0


def update_main(argv):
    ap = argparse.ArgumentParser(
        prog="hepmate update",
        description=t("Updates HEPmate and then the agent files and launchers of the work folders prepared with "
                      "'hepmate install' (your models and results are not touched)."))
    ap.add_argument("--files-only", action="store_true",
                    help=t("only rewrite the files of the work folders with this version"))
    ap.add_argument("--version", metavar="V",
                    help=t("the version to install: a release (e.g. 1.0.0), 'latest' or 'main' (the development "
                           "version); by default the latest release, or main if HEPmate came from main"))
    a = ap.parse_args(argv)
    if not a.files_only:
        if uv_tool_env():
            uv = find_uv()
            if not uv:
                print(t("✗ uv was not found; HEPmate was installed with it. Run the installer again."),
                      file=sys.stderr)
                return 1
            spec, python = receipt_spec()
            spec, note, code = update_source(spec, a.version)
            if note:
                print(note, file=sys.stderr if code else sys.stdout, flush=True)
            if spec is None:
                if code:
                    return code
                print(t("Updating the work folders ..."), flush=True)
                return refresh_all()
            req = update_requirement(spec)
            if " @ " in req:  # an address has no version to compare: download it again and reinstall
                cmd = [uv, "tool", "install", "--force", "--reinstall-package", "hepmate", "--refresh-package",
                       "hepmate"] + (["--python", python] if python else []) + [req]
            elif req != "hepmate":        # from PyPI, keeping the app's packages
                cmd = [uv, "tool", "install", "--force", "--upgrade"] + (["--python", python] if python else []) + [req]
            else:
                cmd = [uv, "tool", "upgrade", "hepmate"]
            print(t("Updating HEPmate ({0}) ...", " ".join(cmd[1:3]) + f" {req}"),
                  flush=True)
            p = subprocess.run(cmd)
            if p.returncode != 0:
                return p.returncode
            exe = shutil.which("hepmate") or "hepmate"
            print(t("Updating the work folders ..."), flush=True)
            return subprocess.run([exe, "update", "--files-only"]).returncode   # with the new version
        if a.version:
            print(t("--version works only for HEPmate installed with the installer."), file=sys.stderr)
            return 2
        root = resources.checkout()
        if root is not None:
            print(t("This HEPmate runs from a copy of the repository ({0}): update it there (git pull); now the "
                    "work folders are updated with it.", root))
        else:
            print(t("This HEPmate was not installed with the installer: update the package the way you installed "
                    "it (e.g. pip install -U hepmate); now the work folders are updated with this version."))
    print(t("HEPmate {0}: work folders", __version__))
    return refresh_all()


def uninstall_main(argv):
    ap = argparse.ArgumentParser(
        prog="hepmate uninstall",
        description=t("Removes the launchers and the files that 'hepmate install' wrote (those you did not change) "
                      "and then HEPmate itself. Your models, results, programs and workspace.yaml stay."))
    ap.add_argument("--yes", "-y", action="store_true", help=t("do not ask for confirmation"))
    ap.add_argument("--keep-package", action="store_true", help=t("remove the files but keep HEPmate installed"))
    a = ap.parse_args(argv)
    record = load_record()
    folders = sorted((record.get("folders") or {}))
    if not a.yes:
        print(t("This removes the HEPmate launchers and the agent files in: {0}", ", ".join(folders) or "-"))
        print(t("Your models (models/), results (results/), programs (tools/) and workspace.yaml are kept."))
        try:
            ans = input(t("Continue? (y/n)") + " ").strip().lower()
        except EOFError:
            ans = ""
        if ans[:1] not in ("y", "s", "j", "o", "是"):
            print(t("Nothing was changed."))
            return 1
    from .agent import launcher
    gone = []
    for folder in folders:
        man = read_manifest(folder)
        if man.get("shortcuts"):          # only launchers made by the installer, and only if they open this folder
            gone += launcher.remove_shortcuts(man["shortcuts"], folder)
        removed, kept = remove_files(folder, man)
        try:
            (Path(folder) / MANIFEST).unlink()
        except OSError:
            pass
        print(t("  ✓ {0}: {1} files removed", folder, len(removed)) +
              (t("; kept because you changed them: {0}", ", ".join(kept)) if kept else ""))
    for p in gone:
        print(t("  ✓ Removed {0}", p))
    try:
        user_record_file().unlink()
    except OSError:
        pass
    from .agent.config import config_file
    if config_file().is_file():
        print(t("  The language models you set up stay in {0} (API keys in the keyring of the system).",
                config_file()))
    if a.keep_package:
        return 0
    if uv_tool_env() and find_uv():
        cmd = [find_uv(), "tool", "uninstall", "hepmate"]
        if os.name == "nt":                         # a running program cannot delete itself on Windows
            print(t("Last step: close this window, open a new PowerShell and type: {0}", "uv tool uninstall hepmate"))
            return 0
        print(t("Removing HEPmate ({0}) ...", " ".join(cmd[1:])), flush=True)
        return subprocess.run(cmd).returncode
    print(t("HEPmate itself was not installed with the installer: remove it the way you installed it "
            "(e.g. pip uninstall hepmate)."))
    return 0


def statusline_main(argv):
    """One line for the status bar of Claude Code (it sends a JSON object with the session on standard input)."""
    data = {}
    try:
        if sys.stdin and not stdin_is_terminal():
            raw = sys.stdin.read()
            data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    parts = [f"{ORANGE}{BOLD}HEPmate{RESET} {__version__}"]
    model = (data.get("model") or {}).get("display_name") if isinstance(data.get("model"), dict) else None
    if model:
        parts.append(str(model))
    cwd = ((data.get("workspace") or {}).get("current_dir") if isinstance(data.get("workspace"), dict) else None) \
        or data.get("cwd") or os.getcwd()
    from .workspace import find_workspace
    try:
        ws = find_workspace(cwd)
    except Exception:
        ws = None
    if ws is not None:
        n = len(list(ws.models_dir.glob("*.yaml"))) if ws.models_dir.is_dir() else 0
        parts.append(f"{ws.root.name} · {n} " + ("model" if n == 1 else "models"))
    print(" · ".join(parts))
    return 0
