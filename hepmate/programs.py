"""Download the physics programs and add them to a work folder (step D3): ``hepmate get``.

For each program there is a *recipe*: where its versions are listed, how the archive of a version is named, what a
folder of that program contains (markers), and which option of ``hepmate init`` adds it. ``hepmate get PROGRAM``

1. lists the versions offered by the program's site and asks which one (decision of the user, 29 Nov 2026: ask
   every time; the version HEPmate was validated with is marked, the others say "not tested with HEPmate");
2. shows where it comes from, where it goes, its size and licence, what else it needs (Mathematica, a Fortran
   compiler...) and asks for confirmation;
3. downloads it with ``urllib`` (the proxy settings of the system apply; the User-Agent is HEPmate's own, never a
   browser's; until 6 Dec 2026 that kept hepforge's anti-bot page away, see below), keeps the archive and its sha256, unpacks it
   safely into the folder of programs of the user (``programs_dir``: one copy per version, shared by every work
   folder) and does the few steps the program's own installer would do (DsixTools: unzip the evolution matrices);
4. adds it to the work folder with the existing ``hepmate init <folder> --<program>-src <copy>`` (which copies it
   to ``tools/`` and, for micrOMEGAs, compiles the copy). flavio, wilson and smelli go into a virtual environment
   of their own in the same folder of programs, and ``--flavio-python`` points to its Python.

Nothing is installed in the system and nothing runs with administrator rights: missing compilers and libraries
(``gfortran``, ``make``, the X11 headers) are reported with the command that installs them, for the user to run.
Mathematica is never downloaded (it needs the user's licence); ``hepmate get mathematica`` only explains.

Version lists: hepforge's archive folders (SARAH, SPheno), launchpad's API (MadGraph: the official download page
asks browsers to shift-click the link; the files themselves are on launchpad and need no browser), Zenodo's API
(micrOMEGAs 6 and later; older versions are not there: use ``--url``), gitlab's API (Matchete), GitHub's API
(DsixTools) and PyPI (flavio). ``HEPMATE_GET_BASE`` (tests only) sends every request to another server.

Sym2Int (step S2, 5 Dec 2026) is two zip archives from its author's pages, Sym2Int and the GroupMath it needs, put
side by side (``Sym2Int/Sym2Int.m``, ``GroupMath/``): the layout ``--sym2int-src`` takes.

HiggsTools (step H2, 2 Dec 2026) is three gitlab archives (the code, hbdataset, hsdataset), unpacked side by side and
compiled with pip into a virtual environment of their own folder (``venv/``), the layout ``--higgstools-src`` takes.

Sites that only let browsers through (6 Dec 2026: hepforge put Anubis, a proof-of-work page in JavaScript, in front of
every request, HEPmate's User-Agent and curl's included). HEPmate always tries the download first; only when it meets
such a page (``BrowserNeeded``) does it switch to "download it yourself" (decision of the user, 6 Dec 2026): it says
which page to open and which archive to save, and then takes that archive from the user's Downloads folder
(``downloads_dirs``: the XDG download folder, ``~/Downloads``), where only file names that match the program's archive
are looked at, or from ``--url file://...``. An archive saved by a browser is checked to be an archive and not a web
page, and its sha256 is compared with the pinned one when HEPmate was validated with that version.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from .system import stdin_is_terminal
from .i18n import t

TIMEOUT = 30
LIST_LIMIT = 15                         # versions shown by default
CHUNK = 1 << 16

# key: label, where the versions are listed, archive name, markers of an unpacked folder, option of `hepmate init`,
# the version HEPmate was validated with, licence (None: see the web page), web page, what else it needs.
# "archive" (the name of the archive of version {0}) and "page" (where a browser downloads it) are what HEPmate tells
# the user when the site only lets browsers through; "sha256" pins the archives HEPmate was validated with.
# SARAH 4.15.5, SPheno 4.0.8 and MadGraph 3.8.1: validated on 6 Dec 2026 (task 1 of the road to 1.0: the Scotogenic
# example through SARAH, SPheno, micrOMEGAs 5.3.41 and MadGraph gave the numbers of SARAH 4.15.1, SPheno 4.0.5 and
# MadGraph 3.4.2 to every digit shown, and sigma within 0.3 of its statistical error; archives downloaded by the user,
# SARAH and SPheno with a browser); the versions validated before stay validated ("also_tested").
RECIPES = {
    "sarah": {"label": "SARAH", "source": ("hepforge", "sarah"), "file": r"^SARAH-(\d+(?:\.\d+)+)\.tar\.gz$",
              "markers": ["SARAH.m"], "option": "--sarah-src", "tested": "4.15.5", "also_tested": {"4.15.1": None},
              "licence": "GNU LGPL",
              "home": "https://sarah.hepforge.org", "mathematica": True, "tool": "sarah", "tools_dir": "SARAH",
              "archive": "SARAH-{0}.tar.gz", "page": "https://sarah.hepforge.org/downloads/",
              "sha256": {"4.15.5": "e7f5bb7d7ef055c9f26a9feb5437054420e0e1103090b3eff3323f60dda8fc72"}},
    "spheno": {"label": "SPheno", "source": ("hepforge", "spheno"), "file": r"^SPheno-(\d+(?:\.\d+)+)\.tar\.gz$",
               "markers": ["src", "Makefile"], "option": "--spheno-src", "tested": "4.0.8",
               "also_tested": {"4.0.5": None}, "licence": None,
               "home": "https://spheno.hepforge.org", "tool": "spheno", "tools_dir": "SPheno",
               "archive": "SPheno-{0}.tar.gz", "page": "https://spheno.hepforge.org/downloads/",
               "sha256": {"4.0.8": "aa23ebde480862b4e8b1c8c7ce581206c995ff8c3f48508ac2bd4971b32edddb"}},
    "micromegas": {"label": "micrOMEGAs", "source": ("zenodo", "20267206"),
                   "file": r"^micromegas_(\d+(?:\.\d+)*[a-z]?(?:\.[a-z0-9]+)?)\.(?:tgz|tar\.gz)$",
                   "markers": ["newProject", "include", "CalcHEP_src"], "option": "--micromegas-src",
                   "tested": "5.3.41", "licence": None, "home": "https://micromegasdm.github.io",
                   "tool": "micromegas", "tools_dir": "micromegas", "archive": "micromegas_{0}.tgz",
                   "page": "https://micromegasdm.github.io"},
    "madgraph": {"label": "MadGraph5_aMC@NLO", "source": ("launchpad", "mg5amcnlo"),
                 "file": r"^MG5_aMC_v(\d+\.\d+\.\d+)\.tar\.gz$", "markers": ["bin/mg5_aMC"],
                 "option": "--madgraph-src", "tested": "3.8.1", "also_tested": {"3.4.2": None}, "licence": "UoI-NCSA",
                 "home": "https://launchpad.net/mg5amcnlo", "tool": "madgraph", "tools_dir": "MG5",
                 "archive": "MG5_aMC_v{0}.tar.gz", "page": "https://launchpad.net/mg5amcnlo",
                 "sha256": {"3.8.1": "281b9055af99f45217dc99378c520215f3129e65a9ab2fde6636e274aa6cd692"}},
    "matchete": {"label": "Matchete", "source": ("gitlab", "matchete/matchete"), "file": None,
                 "markers": ["Kernel/init.m", "Models/SMEFT_Warsaw.m"], "option": "--matchete-src",
                 "tested": "0.6.1", "licence": "GNU GPL 3.0", "home": "https://gitlab.com/matchete/matchete",
                 "mathematica": True, "tool": "matchete", "tools_dir": "Matchete"},
    # DsixTools: 2.1 validated on 6 Dec 2026 (decision of the user: it gave the validated numbers in the chain on
    # 29 Nov 2026, BR(mu->e gamma) = 1.332e-13 as 2.0); its PacletInfo.m still says 2.0. 2.1.1 (14 Dec 2026, released
    # by the user, one of its authors) fixes dsixtools.chl1_matching and carries the fixes made on GitHub after the tag
    # v2.1 (July 2022: SMEFT RGEs, diagonalisation at the EW scale, qqql symmetry relations); validated the same day
    # with selftest --full --smelli (every number as with 2.1).
    "dsixtools": {"label": "DsixTools", "source": ("github", "DsixTools/DsixTools"), "file": None,
                  "markers": ["DsixTools.m", "Package"], "option": "--dsixtools-src", "tested": "2.1.1",
                  "also_tested": {"2.1": None},
                  "licence": "GNU GPL", "home": "https://dsixtools.github.io", "mathematica": True,
                  "tool": "dsixtools", "tools_dir": "DsixTools"},
    "flavio": {"label": "flavio + wilson + smelli", "source": ("pypi", "flavio"), "file": None, "markers": [],
               "option": "--flavio-python", "tested": "2.7.1", "licence": None, "home": "https://flav-io.github.io",
               "tool": "flavio_python",
               "python": ["wilson", "smelli"],
               # particle<0.25 only below flavio 2.8: flavio 2.7.1 reads particle2022.csv, which newer particle
               # releases no longer ship (import fails with particle 1.1.0; checked on 29 Nov 2026), while flavio
               # 2.8.0 requires particle>=1.0.0, so the pin made its installation unsolvable (13 Dec 2026)
               "python_below": {"2.8": ["particle<0.25"]}},
    # HiggsTools: the code and its two datasets are three gitlab repositories; the code is compiled into a virtual
    # environment of its own (probe of 1 Dec 2026: v1.3 with hbdataset v1.7 and hsdataset v1.1 on Ubuntu 22.04)
    "higgstools": {"label": "HiggsTools", "source": ("gitlab", "higgsbounds/higgstools"), "file": None,
                   "markers": ["CMakeLists.txt"], "option": "--higgstools-src", "tested": "1.3",
                   "licence": "GNU GPL 3.0", "home": "https://gitlab.com/higgsbounds/higgstools",
                   "tool": "higgstools", "tools_dir": "HiggsTools",
                   "datasets": {"hbdataset": ("higgsbounds/hbdataset", "1.7"),
                                "hsdataset": ("higgsbounds/hsdataset", "1.1")},
                   "python": ["pandas"]},
    # Z'-explorer (step Z2, 2 Dec 2026): a GitHub repository without releases; its default branch is offered as the
    # version, with the commit it points to. The C++ code is compiled by `hepmate init --zprime-src` in the copy.
    # Validated: main at commit 2091815, downloaded, compiled and run through HEPmate by the user on 2 Dec 2026 (the
    # sha256 of that archive is pinned; a branch that moved on is offered as not tested).
    "zprime": {"label": "Z'-explorer", "source": ("github", "ro-sanda/Z--explorer-2.0"), "file": None,
               "markers": ["lib/program.cpp", "cards/sim_card_1.dat"], "option": "--zprime-src", "tested": "main",
               "commit": "2091815",
               "sha256": {"main@2091815": "b1fdf352ff5133bfb5b5c87e0e53d03b32f3ac02acd536d178c9c52c6b917c4c"},
               "licence": "GNU GPL 3.0", "home": "https://github.com/ro-sanda/Z--explorer-2.0", "tool": "zprime",
               "tools_dir": "Zprime", "branch": True, "dest": "Zprime-explorer"},
    # Sym2Int (step S2, 5 Dec 2026): a zip with Sym2Int.m and README (no folder) from the author's download page, and
    # the GroupMath it needs, another zip (folder GroupMath/) from the GroupMath page. Validated: Sym2Int 2.3 with
    # GroupMath 1.1.2 (the user's own installation, identical to these zips but for the date in GroupMath's banner),
    # run by the probe of 5 Dec 2026, and Sym2Int 2.4 with GroupMath 1.1.3, downloaded by `hepmate get` and run by the
    # user the same day; their sha256 are pinned. "tested" is the pair proposed; "also_tested" the other pairs.
    "sym2int": {"label": "Sym2Int", "source": ("fonseca", "sym2int"), "file": r"^Sym2Int-(\d+(?:\.\d+)+)\.zip$",
                "markers": ["Sym2Int/Sym2Int.m", "GroupMath"], "option": "--sym2int-src", "tested": "2.4",
                "also_tested": {"2.3": "1.1.2"},
                "licence": None, "home": "https://renatofonseca.net/sym2int.php", "mathematica": True,
                "tool": "sym2int", "tools_dir": "Sym2Int",
                "sha256": {"2.4": "e8de8fb70f479b1411e113edf10d286542f500bec34a4f9128b5d5f6020833f8",
                           "2.3": "c195d99818dd3e4a6320e85fc2a1f4602aa4aaa459173c1fc5642ba585f09741"},
                "companion": {"name": "GroupMath", "source": ("fonseca", "groupmath"),
                              "file": r"^GroupMath-(\d+(?:\.\d+)*)\.zip$", "tested": "1.1.3",
                              "licence": "GNU GPL 3.0",
                              "sha256": {"1.1.3": "65b84bae88c3098cc04209e822b9732fc76d13ca2a2419cf6e9b7d372f67cc50",
                                         "1.1.2": "cef2f25835bd5332f55127c32a7801fd900345577dfb0aefb6adafaf9c47fe53"}}},
}
ALIASES = {"mg5": "madgraph", "mg5_amc": "madgraph", "mg": "madgraph", "d6t": "dsixtools", "wilson": "flavio",
           "smelli": "flavio", "z_explorer": "zprime", "zprime_explorer": "zprime", "zpexplorer": "zprime",
           "micromegas": "micromegas", "mathematica": "mathematica", "wolframscript": "mathematica",
           "groupmath": "sym2int"}
ORDER = ["sarah", "spheno", "micromegas", "madgraph", "matchete", "dsixtools", "flavio", "higgstools", "zprime",
         "sym2int"]

MATHEMATICA_TEXT = ("Mathematica is not downloaded by HEPmate: it needs your own licence (or your institution's). "
                    "Install it from Wolfram (wolfram.com), or the Wolfram Engine (wolfram.com/engine; check that "
                    "its licence covers your use), then tell HEPmate where wolframscript is: {0}")


class GetError(Exception):
    """A step of ``hepmate get`` that cannot go on; the message says why and what to do."""


class BrowserNeeded(GetError):
    """The site answered with an anti-bot page that only a web browser passes (Anubis, in front of hepforge since
    6 Dec 2026): the user downloads the archive and HEPmate takes it from the Downloads folder or ``--url``. ``key``
    and ``version``, when known, make the message name the page to open and the archive to save."""

    def __init__(self, url, key=None, version=None):
        self.url, self.key, self.version = url, key, version
        super().__init__(browser_text(url, key, version))

    def info(self):
        """What an agent or the interface needs to tell the user (JSON)."""
        r = RECIPES.get(self.key) or {}
        return {"site": _host(self.url), "page": r.get("page") or r.get("home") or self.url,
                "archive": _archive_name(self.key, self.version), "validated": r.get("tested"),
                "downloads": [str(d) for d in downloads_dirs()]}


# ----------------------------------------------------------------------------- where things go
def programs_dir():
    """The folder of downloaded programs of this user (one folder per program and version, shared by all work
    folders): ``HEPMATE_PROGRAMS_DIR``, else ``$XDG_DATA_HOME/hepmate/programs`` (``~/.local/share``) on Linux,
    ``~/Library/Application Support/hepmate/programs`` on macOS, ``%LOCALAPPDATA%\\hepmate\\programs`` on Windows."""
    env = os.environ.get("HEPMATE_PROGRAMS_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "hepmate" / "programs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "hepmate" / "programs"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "hepmate" / "programs"


def manifest_file():
    return programs_dir() / "programs.json"


def read_manifest():
    try:
        return json.loads(manifest_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_manifest(data):
    f = manifest_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def resolve_key(name):
    """Recipe key of a program name (``sarah``, ``SPheno``, ``mg5``, ``smelli``...) or ``mathematica``; else
    GetError with the names it knows."""
    k = re.sub(r"[^a-z0-9_]", "", str(name).lower().replace("@", "").replace("-", "_"))
    k = ALIASES.get(k, k)
    if k in RECIPES or k == "mathematica":
        return k
    if k.startswith("madgraph") or k.startswith("mg5"):
        return "madgraph"
    raise GetError(t("Unknown program '{0}'. Programs: {1}", name, ", ".join(ORDER + ["mathematica"])))


def dest_name(key, version):
    r = RECIPES[key]
    if r.get("python") and not r.get("datasets"):
        return f"python-flavio-{version}"
    return f"{r.get('dest') or r['label'].split('_')[0].split(' ')[0]}-{version}"


# ----------------------------------------------------------------------------- network
def _user_agent():
    from . import __version__
    return f"hepmate/{__version__} (python-urllib/{sys.version_info[0]}.{sys.version_info[1]})"


def _url(u):
    base = os.environ.get("HEPMATE_GET_BASE")
    if not base or not u.startswith(("http://", "https://")):
        return u
    return base.rstrip("/") + "/" + u.split("://", 1)[1]


def _open(url, method="GET", headers=None, timeout=TIMEOUT):
    req = urllib.request.Request(_url(url), method=method,
                                 headers=dict({"User-Agent": _user_agent()}, **(headers or {})))
    return urllib.request.urlopen(req, timeout=timeout)


def _fetch(url, what=None):
    try:
        with _open(url) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        body = _body(e)
        if antibot(body):
            raise BrowserNeeded(url)
        raise GetError(t("Could not read {0}: {1}", what or url, _reason(e, body)))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GetError(t("Could not read {0}: {1}", what or url, _reason(e)))
    if antibot(data):
        raise BrowserNeeded(url)
    return data


def antibot(body):
    """True if ``body`` is the page of an anti-bot wall that only a web browser passes: Anubis (proof of work in
    JavaScript; its pages load ``/.within.website/...`` and name Techaro), seen in front of hepforge on 6 Dec 2026
    with HEPmate's User-Agent and with curl's alike."""
    if not body:
        return False
    low = (body if isinstance(body, bytes) else str(body).encode("utf-8", "replace"))[:300000].lower()
    return b"anubis" in low and (b"within.website" in low or b"techaro" in low or b"proof of work" in low or
                                 b"proof-of-work" in low)


def _body(e):
    """The first part of the body of an HTTP error, or b""."""
    try:
        return e.read(300000) or b""
    except Exception:
        return b""


def _json(url, what=None):
    data = _fetch(url, what)
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        raise GetError(t("{0} did not answer with JSON (the site may be blocking automated requests)", what or url))


def _reason(e, raw=None):
    if isinstance(e, urllib.error.HTTPError):
        text = ""
        try:
            body = (raw[:2000] if raw is not None else e.read(2000)).decode("utf-8", "replace")
            try:
                d = json.loads(body)
                text = str(d.get("message") or d.get("error") or "") if isinstance(d, dict) else ""
            except ValueError:
                text = "" if "<" in body[:50] else body
        except Exception:
            pass
        text = " ".join(text.split())[:200]
        return f"HTTP {e.code} {e.reason}" + (f" ({text})" if text else "")
    if isinstance(e, urllib.error.URLError):
        return str(e.reason)
    return str(e)


def remote_size(url):
    """Size in bytes from the server (HEAD, following redirects), or None."""
    try:
        with _open(url, method="HEAD", timeout=15) as r:
            n = r.headers.get("Content-Length")
            return int(n) if n and n.isdigit() else None
    except (urllib.error.URLError, OSError, ValueError):
        return None


# ----------------------------------------------------------------------------- sites that want a browser
def _host(url):
    return urllib.parse.urlparse(str(url or "")).netloc or str(url or "")


def _archive_name(key, version=None):
    """The name of the archive of ``version`` (the validated one if None) that the user is asked to save, or None."""
    r = RECIPES.get(key) or {}
    v = version or r.get("tested")
    return r["archive"].format(v) if r.get("archive") and v else None


def downloads_dirs():
    """The folders where a browser saves downloads, that exist: ``HEPMATE_DOWNLOADS_DIR`` (one or more, separated
    like the PATH; for tests and unusual set-ups), else the XDG download folder of Linux desktops (read from
    ``user-dirs.dirs``: ``~/Descargas`` in Spanish) and ``~/Downloads`` (macOS, Windows, English Linux), and inside
    WSL the Downloads folder of Windows (``/mnt/c/Users/<name>/Downloads``: the browser runs on Windows)."""
    env = os.environ.get("HEPMATE_DOWNLOADS_DIR")
    if env:
        cands = [Path(x).expanduser() for x in env.split(os.pathsep) if x]
    else:
        cands = []
        cfg = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
        try:
            m = re.search(r'^XDG_DOWNLOAD_DIR="?([^"\n]+)"?', cfg.read_text(encoding="utf-8"), re.M)
            if m:
                cands.append(Path(m.group(1).replace("$HOME", str(Path.home()))).expanduser())
        except OSError:
            pass
        cands.append(Path.home() / "Downloads")
        from .system import windows_home
        win = windows_home()                            # None outside WSL
        if win is not None:
            cands.append(win / "Downloads")
    out = []
    for d in cands:
        if d.is_dir() and d not in out:
            out.append(d)
    return out


def browser_versions(key):
    """The archives of program ``key`` that the user saved in a Downloads folder, newest first, as entries of
    ``list_versions`` (``url`` is a ``file://`` address, ``browser`` is True). Only the names are looked at, and only
    those that match the program's archive; nothing is opened or reported but those."""
    r = RECIPES[key]
    if not r.get("file"):
        return []
    out = {}
    for d in downloads_dirs():
        try:
            names = sorted(x.name for x in d.iterdir())
        except OSError:
            continue
        for name in names:
            m = re.match(r["file"], name)
            f = d / name
            if m and m.group(1) not in out and f.is_file():
                v = m.group(1)
                out[v] = {"version": v, "url": f.resolve().as_uri(), "filename": name, "size": f.stat().st_size,
                          "browser": True, "note": t("in your Downloads folder"),
                          "tested": v == r["tested"] or v in r.get("also_tested", {})}
    return sorted(out.values(), key=lambda v: vkey(v["version"]), reverse=True)


def _browser_file(key, version):
    """The archive of ``version`` of program ``key`` in a Downloads folder, or None."""
    return next((_local_file(v["url"]) for v in browser_versions(key) if v["version"] == version), None)


def browser_text(url, key=None, version=None):
    """What to tell the user when a site only lets browsers through."""
    host = _host(url)
    r = RECIPES.get(key)
    if not r:
        return t("{0} answered with an anti-bot page that only a web browser passes (Anubis): download the archive "
                 "in your browser and give it with --url file://<path>", host)
    dirs = downloads_dirs()
    where = str(dirs[0]) if dirs else str(Path.home() / "Downloads")
    name = _archive_name(key, version)
    page = r.get("page") or r["home"]
    if not name:
        return t("{0} only lets web browsers through (an anti-bot page, Anubis): HEPmate cannot download {1} by "
                 "itself. Open {2} in your browser, download the archive and give it with --url file://<path>",
                 host, r["label"], page)
    which = name if version else t("{0} (the version HEPmate was validated with; another version: its archive of "
                                   "the same form)", name)
    return t("{0} only lets web browsers through (an anti-bot page, Anubis): HEPmate cannot download {1} by itself. "
             "Open {2} in your browser and download {3} into your Downloads folder ({4}); then run the same command "
             "again, and HEPmate takes it from there. An archive saved elsewhere: --url file://<path>",
             host, r["label"], page, which, where)


def check_archive_file(path):
    """GetError if the file is not there or is a web page (a browser may save the anti-bot page under the name of the
    archive)."""
    path = Path(path)
    if not path.is_file():
        raise GetError(t("{0} does not exist", path))
    with open(path, "rb") as f:
        head = f.read(4096)
    if head.lstrip()[:1] == b"<":
        raise GetError(t("{0} is a web page, not the archive of the program (the browser may have saved the "
                         "anti-bot page): download it again from the page of the program", path))


# ----------------------------------------------------------------------------- versions
def vkey(v):
    """Sort key of a version text (numbers first, then the rest)."""
    nums = [int(x) for x in re.findall(r"\d+", str(v))]
    return (nums, str(v))


def python_packages(key, version):
    """The pip requirements installed next to version ``version`` of program ``key``: the recipe's ``python`` list,
    plus the pins of ``python_below`` whose bound is above that version."""
    r = RECIPES[key]
    out = list(r.get("python") or [])
    for bound, pins in (r.get("python_below") or {}).items():
        if vkey(version)[0] < vkey(bound)[0]:
            out += pins
    return out


def _hepforge_links(url, html, pattern):
    """{version: entry} from the links of a hepforge download listing: plain file names, full addresses, or the
    ``?f=FILE`` links of the projects' own download pages."""
    out = {}
    for href in re.findall(r'href="([^"]+)"', html):
        full = urllib.parse.urljoin(url, href.replace("&amp;", "&"))
        parsed = urllib.parse.urlparse(full)
        name = (urllib.parse.parse_qs(parsed.query).get("f") or [""])[0] or parsed.path.rsplit("/", 1)[-1]
        name = urllib.parse.unquote(name).rsplit("/", 1)[-1]
        m = re.match(pattern, name)
        if m and m.group(1) not in out:
            out[m.group(1)] = {"version": m.group(1), "filename": name, "url": full}
    return out


# where hepforge lists the files of a project: the project's own download page first (the old archive folder
# answered 404 on 29 Nov 2026)
HEPFORGE_LISTINGS = ("https://{0}.hepforge.org/downloads/", "https://www.hepforge.org/downloads/{0}/",
                     "https://www.hepforge.org/archive/{0}/")


def _hepforge(project, pattern):
    tried = []
    for tmpl in HEPFORGE_LISTINGS:
        url = tmpl.format(project)
        try:
            html = _fetch(url).decode("utf-8", "replace")
        except BrowserNeeded:
            raise                       # the whole site is behind it: the next address would answer the same
        except GetError as e:
            tried.append(str(e))
            continue
        out = _hepforge_links(url, html, pattern)
        if out:
            return list(out.values()), url
        tried.append(t("{0}: no archive of the program in the page", url))
    raise GetError(t("No version of {0} found on hepforge (the site may be blocking automated requests, or its "
                     "layout changed). Tried: {1}", project, "; ".join(tried)))


def _fonseca(project, pattern):
    """The download page of a package of renatofonseca.net (Sym2Int, GroupMath): links ``ProgramVersions/<file>``."""
    url = f"https://renatofonseca.net/{project}/downloads.php"
    html = _fetch(url).decode("utf-8", "replace")
    return list(_hepforge_links(url, html, pattern).values()), url


def _launchpad(project, pattern):
    api = f"https://api.launchpad.net/devel/{project}/releases"
    out = {}

    def entries(url):
        while url:
            d = _json(url)
            for e in d.get("entries") or []:
                yield e
            url = d.get("next_collection_link")
    for rel in entries(api):
        ver = str(rel.get("version") or "")
        m = re.match(r"(?:lts\.)?(\d+)", ver)
        if not m or int(m.group(1)) < 3 or not rel.get("files_collection_link"):
            continue
        for f in entries(rel["files_collection_link"]):
            self_link = str(f.get("self_link") or "")
            fname = f.get("filename") or self_link.rsplit("/", 1)[-1]
            mm = re.match(pattern, fname)
            if not mm or mm.group(1) in out:
                continue
            url = self_link.replace("https://api.launchpad.net/devel/", "https://launchpad.net/").replace(
                "/+file/", "/+download/")
            out[mm.group(1)] = {"version": mm.group(1), "filename": fname, "url": url,
                                "date": str(f.get("date_uploaded") or "")[:10],
                                "note": "LTS" if "LTS" in str(f.get("description") or "") else ""}
    return list(out.values()), api


def _zenodo_hits(d):
    hits = (d.get("hits") or {}).get("hits") if isinstance(d, dict) else None
    return hits or []


ZENODO_PAGE = 25        # the most Zenodo gives per page without an account (since Nov 2025; more is an HTTP 400)
ZENODO_MAX_PAGES = 8


def _zenodo_pages(url):
    """Hits of a Zenodo listing, following its ``links.next`` page by page."""
    hits, seen = [], set()
    for _ in range(ZENODO_MAX_PAGES):
        seen.add(url)
        d = _json(url)
        page = _zenodo_hits(d)
        hits.extend(page)
        nxt = ((d.get("links") or {}).get("next") if isinstance(d, dict) else None)
        if not page or not nxt or nxt in seen or len(page) < ZENODO_PAGE:
            break
        url = nxt
    return hits


def _zenodo(seed, pattern):
    """All versions of the Zenodo record ``seed``: its ``/versions`` list, or else a search by its concept. Pages
    of 25: Zenodo answers HTTP 400 ("A validation error occurred") to a larger page without an account."""
    api = f"https://zenodo.org/api/records/{seed}/versions?size={ZENODO_PAGE}"
    errors = []
    try:
        hits = _zenodo_pages(api)
    except BrowserNeeded:
        raise
    except GetError as e:
        hits, _ = [], errors.append(str(e))
    if not hits:
        try:
            rec = _json(f"https://zenodo.org/api/records/{seed}")
            cid = rec.get("conceptrecid") or rec.get("conceptid")
            api = f"https://zenodo.org/api/records?q=conceptrecid:{cid}&all_versions=true&size={ZENODO_PAGE}"
            hits = _zenodo_pages(api)
        except BrowserNeeded:
            raise
        except GetError as e:
            errors.append(str(e))
    if not hits and errors:
        raise GetError("; ".join(errors))
    out = {}
    for rec in hits:
        files = rec.get("files") or []
        if isinstance(files, dict):
            files = list((files.get("entries") or {}).values())
        for f in files:
            key = f.get("key") or f.get("filename") or ""
            m = re.match(pattern, key)
            if not m:
                continue
            links = f.get("links") or {}
            url = links.get("self") or links.get("content") or \
                f"https://zenodo.org/records/{rec.get('id')}/files/{urllib.parse.quote(key)}?download=1"
            ck = str(f.get("checksum") or "")
            out[m.group(1)] = {"version": m.group(1), "filename": key, "url": url,
                               "size": f.get("size") or f.get("filesize"),
                               "md5": ck[4:] if ck.startswith("md5:") else None,
                               "date": str((rec.get("metadata") or {}).get("publication_date") or "")[:10]}
    return list(out.values()), api


def _gitlab(project):
    enc = urllib.parse.quote(project, safe="")
    api = f"https://gitlab.com/api/v4/projects/{enc}/repository/tags?per_page=100"
    name = project.rsplit("/", 1)[-1]
    out = []
    for tg in _json(api):
        tag = tg.get("name")
        if not tag or not re.match(r"^[vV]?\d", tag):          # tags that are not versions (CDE, ...)
            continue
        out.append({"version": tag.lstrip("vV"), "tag": tag, "filename": f"{name}-{tag}.tar.gz",
                    "url": f"https://gitlab.com/{project}/-/archive/{tag}/{name}-{tag}.tar.gz",
                    "date": str((tg.get("commit") or {}).get("committed_date") or "")[:10]})
    try:
        branch = _json(f"https://gitlab.com/api/v4/projects/{enc}").get("default_branch")
    except GetError:
        branch = None
    if branch:
        out.append({"version": branch, "tag": branch, "filename": f"{name}-{branch}.tar.gz", "branch": True,
                    "url": f"https://gitlab.com/{project}/-/archive/{branch}/{name}-{branch}.tar.gz",
                    "note": t("development version")})
    return out, api


def _github(repo, branch=False):
    api = f"https://api.github.com/repos/{repo}/releases?per_page=100"
    out = []
    for r in _json(api):
        tag = r.get("tag_name")
        if not tag or r.get("draft"):
            continue
        out.append({"version": tag.lstrip("vV"), "tag": tag, "filename": f"{repo.split('/')[1]}-{tag}.tar.gz",
                    "url": f"https://github.com/{repo}/archive/refs/tags/{tag}.tar.gz",
                    "date": str(r.get("published_at") or "")[:10],
                    "note": t("pre-release") if r.get("prerelease") else ""})
    if branch:                       # a repository without releases (Z'-explorer): its default branch
        name = repo.split("/")[1]
        try:
            br = _json(f"https://api.github.com/repos/{repo}").get("default_branch")
        except GetError:
            br = None
        if br:
            entry = {"version": br, "tag": br, "filename": f"{name}-{br}.tar.gz", "branch": True,
                     "url": f"https://github.com/{repo}/archive/refs/heads/{br}.tar.gz",
                     "note": t("development version")}
            try:
                c = _json(f"https://api.github.com/repos/{repo}/commits/{br}")
                entry["commit"] = str(c.get("sha") or "")[:7]
                entry["date"] = str(((c.get("commit") or {}).get("committer") or {}).get("date") or "")[:10]
                entry["note"] += f" {entry['commit']}"
            except GetError:
                pass
            out.append(entry)
    return out, api


def _pypi(pkg):
    api = f"https://pypi.org/pypi/{pkg}/json"
    d = _json(api)
    out = []
    for v, files in (d.get("releases") or {}).items():
        if not files or all(f.get("yanked") for f in files) or re.search(r"(a|b|rc|dev)\d*$", v):
            continue
        out.append({"version": v, "url": f"https://pypi.org/project/{pkg}/{v}/",
                    "date": min(str(f.get("upload_time") or "9") for f in files)[:10]})
    return out, api


def list_versions(key):
    """The versions offered by the site of program ``key``, newest first: dicts with ``version``, ``url``,
    ``filename`` and, when the site says, ``date``, ``size``, ``md5``, ``note`` (LTS...), plus ``tested`` (the version
    HEPmate was validated with). GetError if the site cannot be read or lists nothing."""
    r = RECIPES[key]
    kind, where = r["source"]
    try:
        if kind == "hepforge":
            vs, url = _hepforge(where, r["file"])
        elif kind == "launchpad":
            vs, url = _launchpad(where, r["file"])
        elif kind == "fonseca":
            vs, url = _fonseca(where, r["file"])
        elif kind == "zenodo":
            vs, url = _zenodo(where, r["file"])
        elif kind == "gitlab":
            vs, url = _gitlab(where)
        elif kind == "github":
            vs, url = _github(where, r.get("branch"))
        else:
            vs, url = _pypi(where)
    except BrowserNeeded as e:
        raise BrowserNeeded(e.url, key) from None
    if not vs:
        raise GetError(t("No version of {0} found at {1} (the site may be blocking automated requests, or its "
                         "layout changed): open {2} in a browser and use --url with the address of the archive",
                         r["label"], url, r["home"]))
    for v in vs:
        v["tested"] = (v["version"] == r["tested"] or v["version"] in r.get("also_tested", {})) and \
            (not r.get("commit") or v.get("commit") == r["commit"])
        if v["version"] == r["tested"] and r.get("commit") and v.get("commit") != r["commit"]:
            v["note"] = (v.get("note", "") + "; " + t("not the validated commit {0}", r["commit"])).lstrip("; ")
    branches = [v for v in vs if v.get("branch")]
    rel = sorted((v for v in vs if not v.get("branch")), key=lambda v: vkey(v["version"]), reverse=True)
    return rel + branches


def default_version(versions):
    """The version proposed when asking: the validated one if offered, else the newest release."""
    for v in versions:
        if v.get("tested"):
            return v["version"]
    return versions[0]["version"] if versions else None


def versions_text(key, versions, limit=None):
    """Numbered list of versions, as printed by ``hepmate get PROGRAM --list``: the ``limit`` newest (and the
    validated one, if older), or all."""
    r = RECIPES[key]
    lines = []
    shown = [i for i, v in enumerate(versions) if limit is None or i < limit or v.get("tested") or v.get("branch")]
    hidden = len(versions) - len(shown)
    for i, v in enumerate(versions, 1):
        if i - 1 not in shown:
            if hidden:          # the line about the hidden ones goes where the first of them would be
                lines.append(t("  … and {0} older ones (all of them: --list --all; any of them can be given with "
                               "--version)", hidden))
                hidden = 0
            continue
        extra = [x for x in (v.get("date"), v.get("note")) if x]
        if v.get("size"):
            extra.append(human_size(v["size"]))
        mark = "✓ " + t("validated with HEPmate") if v.get("tested") else ""
        lines.append(f"  {i:>2}. {v['version']:<12} {'  '.join(extra):<28} {mark}".rstrip())
    if r["tested"] is None:
        lines.append(t("  (HEPmate has not been validated with any version of {0} yet.)", r["label"]))
    elif not any(v.get("tested") for v in versions):
        lines.append(t("  (The version HEPmate was validated with, {0}, is not offered here.)", r["tested"]))
    return "\n".join(lines)


def human_size(n):
    if not n:
        return "?"
    n = float(n)
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000


# ----------------------------------------------------------------------------- what else is needed
def _have_x11_headers():
    for d in ("/usr/include/X11", "/usr/X11/include/X11", "/opt/X11/include/X11", "/usr/local/include/X11",
              "/opt/homebrew/include/X11"):
        if (Path(d) / "Xlib.h").is_file():
            return True
    return False


def _linux_family():
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8").lower()
    except OSError:
        return ""
    ids = " ".join(re.findall(r"^(?:id|id_like)=\"?([^\"\n]+)", text, re.M))
    for fam in ("debian", "ubuntu", "fedora", "rhel", "centos", "arch", "suse"):
        if fam in ids:
            return {"ubuntu": "debian", "rhel": "fedora", "centos": "fedora"}.get(fam, fam)
    return ""


PACKAGES = {  # what -> package per family (debian, fedora, arch, suse, brew)
    "gfortran": {"debian": "gfortran", "fedora": "gcc-gfortran", "arch": "gcc-fortran", "suse": "gcc-fortran",
                 "brew": "gcc"},
    "make": {"debian": "make", "fedora": "make", "arch": "make", "suse": "make", "brew": "make"},
    "C compiler": {"debian": "gcc", "fedora": "gcc", "arch": "gcc", "suse": "gcc", "brew": None},
    "Python venv": {"debian": f"python{sys.version_info[0]}.{sys.version_info[1]}-venv", "fedora": None,
                    "arch": None, "suse": None, "brew": None},
    "X11 headers": {"debian": "libx11-dev", "fedora": "libX11-devel", "arch": "libx11", "suse": "libX11-devel",
                    "brew": None},
    "cmake": {"debian": "cmake", "fedora": "cmake", "arch": "cmake", "suse": "cmake", "brew": "cmake"},
    "C++ compiler": {"debian": "g++", "fedora": "gcc-c++", "arch": "gcc", "suse": "gcc-c++", "brew": None},
    "Python headers": {"debian": f"python{sys.version_info[0]}.{sys.version_info[1]}-dev", "fedora": "python3-devel",
                       "arch": None, "suse": "python3-devel", "brew": None},
}


def install_command(missing):
    """The command that installs the missing system tools on this computer (to be run by the user), or None."""
    if not missing:
        return None
    if sys.platform == "darwin":
        parts = []
        if "C compiler" in missing or "make" in missing or "C++ compiler" in missing:
            parts.append("xcode-select --install")
        brew = sorted({PACKAGES[m]["brew"] for m in missing if PACKAGES.get(m, {}).get("brew")})
        if brew:
            parts.append("brew install " + " ".join(brew))
        if "X11 headers" in missing:
            parts.append("XQuartz (https://www.xquartz.org)")
        return " ; ".join(parts) or None
    if sys.platform.startswith("win"):
        return None
    fam = _linux_family()
    pk = sorted({PACKAGES[m][fam] for m in missing if fam and PACKAGES.get(m, {}).get(fam)})
    if not pk:
        return None
    return {"debian": "sudo apt install ", "fedora": "sudo dnf install ", "arch": "sudo pacman -S ",
            "suse": "sudo zypper install "}[fam] + " ".join(pk)


def prerequisites(key, ws=None):
    """What else program ``key`` needs on this computer: list of {"what", "ok", "required", "why"}. ``required``
    ones stop ``hepmate get`` before downloading (micrOMEGAs is compiled while it is added); the others are
    warnings (SPheno is compiled later, by ``hepmate spheno --build``)."""
    have = lambda *names: any(shutil.which(n) for n in names)
    out = []
    r = RECIPES.get(key, {})
    if r.get("mathematica"):
        ws_cmd = getattr(ws, "wolframscript", None) or "wolframscript"
        ok = bool(shutil.which(str(ws_cmd)) or Path(str(ws_cmd)).is_file())
        out.append({"what": "Mathematica (wolframscript)", "ok": ok, "required": False,
                    "why": t("{0} runs inside Mathematica", r["label"])})
    if key in ("spheno", "micromegas", "madgraph"):
        out.append({"what": "make", "ok": have("make", "gmake"), "required": key == "micromegas",
                    "why": t("to compile {0}", r["label"])})
        out.append({"what": "gfortran", "ok": have("gfortran"), "required": False,
                    "why": {"spheno": t("SPheno is written in Fortran"),
                            "micromegas": t("for the Fortran parts of micrOMEGAs"),
                            "madgraph": t("MadGraph compiles every process with it")}[key]})
    if key == "micromegas":
        out.append({"what": "C compiler", "ok": have("gcc", "cc", "clang"), "required": True,
                    "why": t("micrOMEGAs and CalcHEP are written in C")})
        if not sys.platform.startswith("win"):
            out.append({"what": "X11 headers", "ok": _have_x11_headers(), "required": False,
                        "why": t("CalcHEP links with X11 (without it the build of micrOMEGAs fails)")})
    if key == "zprime":
        out.append({"what": "make", "ok": have("make", "gmake"), "required": True,
                    "why": t("to compile {0}", r["label"])})
        out.append({"what": "C++ compiler", "ok": have("g++"), "required": True,
                    "why": t("Z'-explorer is written in C++ (its makefile calls g++)")})
        if sys.platform.startswith("win"):
            out.append({"what": "WSL", "ok": False, "required": False,
                        "why": t("{0} is built with make and g++: on Windows, use HEPmate inside WSL (not tested)",
                                 r["label"])})
    if key == "higgstools":
        cm = _cmake_version()
        out.append({"what": "cmake", "ok": bool(cm) and cm >= (3, 17), "required": True,
                    "why": t("to compile HiggsTools (version 3.17 or later; found: {0})",
                             ".".join(map(str, cm)) if cm else t("none"))})
        out.append({"what": "C++ compiler", "ok": have("g++", "c++", "clang++"), "required": True,
                    "why": t("HiggsTools is written in C++ (gcc 9 or later)")})
        out.append({"what": "Python headers", "ok": _have_python_headers(), "required": True,
                    "why": t("to build the Python interface of HiggsTools")})
        if sys.platform.startswith("win"):
            out.append({"what": "WSL", "ok": False, "required": False,
                        "why": t("{0} is built with cmake and a C++ compiler: on Windows, use HEPmate inside WSL "
                                 "(not tested)", r["label"])})
    if r.get("python") and not find_uv():
        out.append({"what": "Python venv", "ok": _can_make_venv(), "required": True,
                    "why": t("to create the virtual environment of {0} (or install uv)", r["label"])})
    if key in ("spheno", "micromegas") and sys.platform.startswith("win"):
        out.append({"what": "WSL", "ok": False, "required": False,
                    "why": t("{0} is built with make and gfortran: on Windows, use HEPmate inside WSL (not tested)",
                             r["label"])})
    return out


def _cmake_version():
    """(major, minor) of the cmake on the PATH, or None."""
    exe = shutil.which("cmake")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _have_python_headers():
    """True if this Python's headers (Python.h) are installed; Debian and Ubuntu ship them apart (python3.X-dev)."""
    import sysconfig
    inc = sysconfig.get_paths().get("include")
    return bool(inc) and (Path(inc) / "Python.h").is_file()


def _same_version(a, b):
    """1.3 and 1.3.0 are the same version."""
    norm = lambda v: [x for x in re.findall(r"\d+", str(v or ""))]
    x, y = norm(a), norm(b)
    while x and x[-1] == "0":
        x.pop()
    while y and y[-1] == "0":
        y.pop()
    return bool(x) and x == y


def _dataset_parts(r, version):
    """The archives of the HiggsTools datasets that go with code ``version``: the validated tags when the code is
    the validated version, else the newest tag of each dataset (their compatibility is then not checked)."""
    parts = []
    for name, (project, tested) in r["datasets"].items():
        vs, _ = _gitlab(project)
        rel = sorted((v for v in vs if not v.get("branch")), key=lambda v: vkey(v["version"]), reverse=True)
        if not rel:
            raise GetError(t("No version of {0} found at gitlab.com/{1}", name, project))
        pick = next((v for v in rel if v["version"] == tested), None) if _same_version(version, r["tested"]) else None
        pick = pick or rel[0]
        parts.append({"name": name, "version": pick["version"], "tag": pick["tag"], "url": pick["url"],
                      "filename": pick["filename"], "tested": pick["version"] == tested})
    return parts


def _companion_part(r, version):
    """The second archive of a program made of two (Sym2Int: GroupMath): the version validated with that version
    of the program, else the newest one (their compatibility is then not checked)."""
    c = r["companion"]
    kind, where = c["source"]
    vs, _ = _fonseca(where, c["file"])
    vs = sorted(vs, key=lambda v: vkey(v["version"]), reverse=True)
    if not vs:
        raise GetError(t("No version of {0} found on its site", c["name"]))
    want = {r["tested"]: c["tested"], **r.get("also_tested", {})}.get(version)
    pick = next((v for v in vs if v["version"] == want), None) if want else None
    pick = pick or vs[0]
    return {"name": c["name"].lower(), "label": c["name"], "version": pick["version"], "url": pick["url"],
            "filename": pick["filename"], "tested": want is not None and pick["version"] == want,
            "licence": c.get("licence")}


# ----------------------------------------------------------------------------- the plan
def plan(key, version=None, url=None, ws=None, versions=None):
    """Everything ``hepmate get`` will do, before doing it (the text of the confirmation): program, version,
    whether HEPmate was validated with it, source address, size, licence, destination, what is already there and
    what else is needed. ``versions``: the list already read (else it is read now, unless ``url`` is given)."""
    r = RECIPES[key]
    entry = None
    if url and r.get("datasets"):
        raise GetError(t("{0} is three archives (the code and two datasets): --url is not supported, choose a "
                         "--version", r["label"]))
    if url:
        fname = urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]) or "download"
        m = re.match(r["file"], fname) if r.get("file") else None
        version = version or (m.group(1) if m else None)
        if not version:
            raise GetError(t("Give the version of that archive with --version"))
        entry = {"version": version, "url": url, "filename": fname}
    elif not r.get("python") or r.get("datasets"):
        blocked = None
        if versions is None:
            try:
                versions = list_versions(key)
            except BrowserNeeded as e:            # the site wants a browser: the archive the user downloaded
                if not r.get("archive"):
                    raise
                blocked, versions = e, browser_versions(key)
        if not version:
            if blocked:
                raise BrowserNeeded(blocked.url, key)
            raise GetError(t("Choose a version: hepmate get {0} --list", key))
        entry = next((v for v in versions if v["version"] == version or v.get("tag") == version), None)
        if entry is None and (blocked or any(v.get("browser") for v in versions)):
            raise BrowserNeeded(blocked.url if blocked else r.get("page") or r["home"], key, version)
        if entry is None:
            raise GetError(t("{0} {1} is not offered by its site. Versions: {2}", r["label"], version,
                             ", ".join(v["version"] for v in versions[:12])))
    else:
        versions = versions if versions is not None else list_versions(key)
        if not version:
            raise GetError(t("Choose a version: hepmate get {0} --list", key))
        entry = next((v for v in versions if v["version"] == version), None)
        if entry is None:
            raise GetError(t("{0} {1} is not offered by its site. Versions: {2}", "flavio", version,
                             ", ".join(v["version"] for v in versions[:12])))
    version = entry["version"]
    dest = programs_dir() / dest_name(key, version)
    tested = entry["tested"] if "tested" in entry else \
        ((version == r["tested"] or version in r.get("also_tested", {})) and not r.get("commit"))
    p = {"program": key, "label": r["label"], "version": version, "tested": tested,
         "validated_version": (f"{r['tested']} ({r['commit']})" if r.get("commit") else r["tested"]),
         "url": entry["url"], "filename": entry.get("filename"),
         "size": entry.get("size"), "md5": entry.get("md5"), "licence": r.get("licence"), "home": r["home"],
         "commit": entry.get("commit"),
         "dest": str(dest), "already": _ready(key, dest, version), "custom_url": bool(url),
         "prerequisites": prerequisites(key, ws), "python_packages": None,
         "browser": bool(entry.get("browser")), "page": r.get("page") or r["home"]}
    if r.get("archive") and not url and not p["browser"] and not r.get("companion"):
        found = _browser_file(key, version)      # used only if the download meets a page for browsers
        p["browser_file"] = str(found) if found else None
    p["notes"] = []
    if key == "micromegas" and re.match(r"\s*([6-9]|\d\d)", str(version)):
        p["notes"].append(MICROMEGAS_6_NOTE)
    if r.get("companion"):
        p["parts"] = [{"name": key, "label": r["label"], "version": version, "url": entry["url"],
                       "filename": entry.get("filename") or Path(urllib.parse.urlparse(entry["url"]).path).name,
                       "tested": p["tested"]}, _companion_part(r, version)]
        if p["parts"][1].get("licence"):
            p["licence"] = (p["licence"] or t("see {0}", r["home"])) + \
                f"; {p['parts'][1]['label']}: {p['parts'][1]['licence']}"
        if not p["already"]:
            sizes = [remote_size(x["url"]) if not _local_file(x["url"]) else _local_file(x["url"]).stat().st_size
                     for x in p["parts"]]
            p["size"] = sum(sizes) if all(sizes) else None
        if not p["tested"] or not p["parts"][1]["tested"]:
            p["notes"].append(t("HEPmate was validated with {0} {1} and {2} {3}; this combination is not tested",
                                r["label"], r["tested"], r["companion"]["name"], r["companion"]["tested"]))
    if r.get("datasets"):
        code = {"name": "higgstools", "version": version, "tag": entry.get("tag"), "url": entry["url"],
                "filename": entry.get("filename"), "tested": p["tested"]}
        p["parts"] = [code] + _dataset_parts(r, version)
        p["python_packages"] = list(r["python"]) + [str(dest / "higgstools")]
        if not p["already"]:
            sizes = [remote_size(x["url"]) for x in p["parts"]]
            p["size"] = sum(sizes) if all(sizes) else None
        if not p["tested"] or not all(x["tested"] for x in p["parts"]):
            p["notes"].append(t("HEPmate was validated with HiggsTools {0} and the datasets hbdataset {1} and "
                                "hsdataset {2}; this combination is not tested", r["tested"],
                                r["datasets"]["hbdataset"][1], r["datasets"]["hsdataset"][1]))
    elif r.get("python"):
        p["python_packages"] = [f"flavio=={version}"] + python_packages(key, version)
        p["url"] = f"https://pypi.org/project/flavio/{version}/"
    elif not p["already"] and not p["size"] and not p.get("parts"):
        local = _local_file(entry["url"])
        p["size"] = local.stat().st_size if local and local.is_file() else remote_size(entry["url"])
    if ws is not None:
        root = Path(ws.root)
        p["workspace"] = str(root)
        current = getattr(ws, r["tool"], None)
        p["target"] = f"tools/{r['tools_dir']}" if r.get("tools_dir") else "workspace.yaml (flavio_python)"
        p["replaces"] = str(current) if current and (r.get("python") or Path(current).exists()) else None
    return p


def _local_file(url):
    """The local path of a ``file://`` address or a plain path, else None."""
    if url.startswith("file://"):
        return Path(urllib.request.url2pathname(urllib.parse.urlparse(url).path))
    if "://" not in url:
        return Path(url).expanduser()
    return None


def venv_version(py):
    """The flavio version that ``py`` imports together with wilson and smelli, or None (no such Python, or an
    environment left half made: on 29 Nov 2026 a ``python -m venv`` that failed for lack of ensurepip had left a
    Python without pip, which a later ``hepmate get flavio`` took as ready)."""
    if not Path(py).is_file():
        return None
    try:
        p = subprocess.run([str(py), "-c", "import flavio, wilson, smelli; print(flavio.__version__)"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    out = p.stdout.strip().splitlines()
    return out[-1].strip() if p.returncode == 0 and out else None


MICROMEGAS_6_NOTE = ("The micromegas step of HEPmate uses the programs that SARAH 4.15.1 writes, which are for "
                     "micrOMEGAs 5: they do not compile with micrOMEGAs 7.1 (and probably not with 6). For relic "
                     "densities in HEPmate use micrOMEGAs 5 (validated: 5.3.41; not on Zenodo, so give your archive "
                     "with --url file://...).")


def _ready(key, dest, version=None):
    r = RECIPES[key]
    dest = Path(dest)
    if r.get("datasets"):
        if not all((dest / d).is_dir() for d in r["datasets"]):
            return False
        from .doctor import higgstools_version
        py = _venv_python(dest / "venv")
        return py.is_file() and _same_version(higgstools_version(py), version)
    if r.get("python"):
        return venv_version(_venv_python(dest)) == version
    return dest.is_dir() and all((dest / m).exists() for m in r["markers"])


def missing_required(p):
    return [x["what"] for x in p["prerequisites"] if x["required"] and not x["ok"]]


def plan_text(p):
    """The confirmation text of a plan (translated)."""
    L = [f"{p['label']} {p['version']}  " +
         ("✓ " + t("validated with HEPmate") if p["tested"] else
          "⚠ " + (t("not tested with HEPmate (validated with {0})", p["validated_version"]) if p["validated_version"]
                   else t("not tested with HEPmate yet")))]
    compiled = p["program"] == "higgstools"
    if p.get("parts") and p["already"]:
        L.append(t("  Already downloaded and compiled: {0} (not done again)", p["dest"]) if compiled else
                 t("  Already downloaded: {0} (not downloaded again)", p["dest"]))
    elif p.get("parts"):
        for x in p["parts"]:
            L.append(t("  From: {0}", x["url"]) + (f"  ({x['label']} {x['version']})" if x.get("label") else ""))
        L.append(t("  Size: {0}", human_size(p["size"]) if p["size"] else t("unknown (the server does not say)")))
        L.append(t("  Unpacked into: {0}", p["dest"]))
        if compiled:
            L.append(t("  Then compiled into a virtual environment of its own ({0}; a few minutes), with pip: {1}",
                       str(Path(p["dest"]) / "venv"), "pandas"))
    elif p.get("python_packages"):
        L.append(t("  Installs with pip, from PyPI: {0}", " ".join(p["python_packages"])))
        L.append(t("  Into a virtual environment of its own: {0}", p["dest"]))
    elif p["already"]:
        L.append(t("  Already downloaded: {0} (not downloaded again)", p["dest"]))
    else:
        if p.get("browser"):
            L.append(t("  From: {0} (your download from {1})", _local_file(p["url"]), p["page"]))
        else:
            L.append(t("  From: {0}", p["url"]))
            if p.get("browser_file"):
                L.append(t("  If {0} asks for a browser: your download {1}", _host(p["url"]), p["browser_file"]))
        L.append(t("  Size: {0}", human_size(p["size"]) if p["size"] else t("unknown (the server does not say)")))
        L.append(t("  Unpacked into: {0}", p["dest"]))
    L.append(t("  Licence: {0}", p["licence"] or t("see {0}", p["home"])))
    if p.get("workspace"):
        L.append(t("  Then added to the work folder {0}: {1}", p["workspace"], p["target"]))
        if p.get("replaces"):
            L.append(t("  It replaces {0} (the old copy is renamed, not deleted)", p["replaces"]))
    for note in p.get("notes") or []:
        L.append("  ⚠ " + t(note))
    for x in p["prerequisites"]:
        if not x["ok"]:
            L.append(("  ✗ " if x["required"] else "  ⚠ ") + t("{0} not found: {1}", x["what"], x["why"]))
    cmd = install_command([x["what"] for x in p["prerequisites"] if not x["ok"] and x["what"] in PACKAGES])
    if cmd:
        L.append(t("  Install it yourself with: {0}", cmd))
    return "\n".join(L)


# ----------------------------------------------------------------------------- download and unpack
def download(url, target, progress=None, md5=None):
    """Download ``url`` to the file ``target`` (through ``target.part``); returns (size, sha256). ``progress`` is
    called with (bytes so far, total or None)."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    sha, md = hashlib.sha256(), hashlib.md5()
    n = 0
    try:
        with _open(url, timeout=60) as r, open(part, "wb") as out:
            ctype = (r.headers.get("Content-Type") or "").lower()
            total = r.headers.get("Content-Length")
            total = int(total) if total and total.isdigit() else None
            first = True
            while True:
                b = r.read(CHUNK)
                if not b:
                    break
                if first and "text/html" in ctype and b.lstrip()[:1] == b"<":
                    if antibot(b + r.read(300000)):
                        raise BrowserNeeded(url)
                    raise GetError(t("{0} answered with a web page instead of the archive (a login or anti-bot "
                                     "page?): download it in a browser and use --url file://<path>", url))
                first = False
                out.write(b)
                sha.update(b)
                md.update(b)
                n += len(b)
                if progress:
                    progress(n, total)
    except GetError:
        part.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as e:
        part.unlink(missing_ok=True)
        body = _body(e)
        if antibot(body):
            raise BrowserNeeded(url)
        raise GetError(t("The download of {0} failed: {1}", url, _reason(e, body)))
    except (urllib.error.URLError, OSError, ValueError) as e:
        if part.exists():
            part.unlink()
        raise GetError(t("The download of {0} failed: {1}", url, _reason(e)))
    if md5 and md.hexdigest() != md5:
        part.unlink()
        raise GetError(t("The file downloaded from {0} does not match the checksum given by the site (md5)", url))
    os.replace(part, target)
    return n, sha.hexdigest()


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def _safe_members_tar(tf, dest):
    dest = Path(dest).resolve()
    for m in tf.getmembers():
        name = m.name
        if name.startswith(("/", "\\")) or ".." in Path(name).parts or re.match(r"^[A-Za-z]:", name):
            raise GetError(t("The archive contains a path outside its folder: {0}", name))
        if m.issym() or m.islnk():
            target = (dest / Path(name).parent / m.linkname).resolve() if m.issym() else (dest / m.linkname).resolve()
            try:
                target.relative_to(dest)
            except ValueError:
                raise GetError(t("The archive contains a link outside its folder: {0}", name))
        if m.isdev() or m.isfifo():
            continue
        yield m


def unpack(archive, dest):
    """Unpack a .tar.gz/.tgz/.tar.bz2/.tar.xz/.zip into the (new) folder ``dest``, refusing paths and links that
    leave it."""
    archive, dest = Path(archive), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if n.startswith(("/", "\\")) or ".." in Path(n).parts or re.match(r"^[A-Za-z]:", n):
                    raise GetError(t("The archive contains a path outside its folder: {0}", n))
            z.extractall(dest)
            for info in z.infolist():             # keep the executable bits (bin/mg5_aMC, newProject...)
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    try:
                        os.chmod(dest / info.filename, mode)
                    except OSError:
                        pass
        return
    try:
        with tarfile.open(archive) as tf:
            members = list(_safe_members_tar(tf, dest))
            if hasattr(tarfile, "data_filter"):
                tf.extractall(dest, members=members, filter="fully_trusted")    # paths already checked above
            else:
                tf.extractall(dest, members=members)
    except tarfile.TarError as e:
        raise GetError(t("{0} is not an archive that HEPmate can unpack: {1}", archive.name, e))


def find_root(folder, markers, depth=3):
    """The folder at most ``depth`` levels under ``folder`` that contains all ``markers``, or None."""
    folder = Path(folder)
    level = [folder]
    for _ in range(depth + 1):
        nxt = []
        for d in level:
            if all((d / m).exists() for m in markers):
                return d
            try:
                nxt += sorted(x for x in d.iterdir() if x.is_dir() and not x.name.startswith("."))
            except OSError:
                pass
        level = nxt
    return None


def _post_dsixtools(root):
    """What DsixTools' own install.m does after unpacking: the evolution matrices come zipped in Package/."""
    done = []
    pkg = Path(root) / "Package"
    for z in sorted(pkg.glob("*.m.zip")):
        target = pkg / z.name[:-4]
        if not target.exists():
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.startswith(("/", "\\")) or ".." in Path(n).parts:
                        raise GetError(t("The archive contains a path outside its folder: {0}", n))
                zf.extractall(pkg)
            done.append(target.name)
    return done


POST = {"dsixtools": _post_dsixtools}


def _venv_python(d):
    d = Path(d)
    return d / "Scripts" / "python.exe" if sys.platform.startswith("win") else d / "bin" / "python"


def _run(cmd, say, cwd=None, env=None):
    say("  $ " + " ".join(str(c) for c in cmd))
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        tail = (tail + [line])[-30:]
        say("    " + line)
    return p.wait(), tail


def find_uv():
    """uv on the PATH or where its installer and HEPmate's put it (~/.local/bin, ~/.cargo/bin), which a desktop
    session may not have on its PATH; None if there is none."""
    uv = shutil.which("uv")
    if uv:
        return uv
    exe = "uv.exe" if sys.platform.startswith("win") else "uv"
    for d in (Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"):
        if (d / exe).is_file() and os.access(d / exe, os.X_OK):
            return str(d / exe)
    return None


def _can_make_venv():
    """True if this Python can create a virtual environment with pip (Debian and Ubuntu leave ensurepip out of
    the system Python until python3.X-venv is installed)."""
    try:
        return subprocess.run([sys.executable, "-m", "ensurepip", "--version"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _install_python(p, say):
    dest = Path(p["dest"])
    py = _venv_python(dest)
    if py.is_file() and p["already"]:
        return py
    if dest.exists():
        shutil.rmtree(dest)
    uv = find_uv()
    if uv:
        rc, tail = _run([uv, "venv", "--python", sys.executable, dest], say)
        pip = [uv, "pip", "install", "--python", py]
    else:
        rc, tail = _run([sys.executable, "-m", "venv", dest], say)
        pip = [py, "-m", "pip", "install"]
        if rc != 0 and any("ensurepip" in x for x in tail):
            ver = f"{sys.version_info[0]}.{sys.version_info[1]}"
            raise GetError(t("Python cannot create virtual environments here (ensurepip is missing). Install it "
                             "yourself with: {0}", f"sudo apt install python{ver}-venv"))
    if rc != 0:
        raise GetError(t("Could not create the virtual environment {0}", dest))
    rc, tail = _run(pip + p["python_packages"], say)
    if rc != 0:
        raise GetError(t("pip could not install {0}", " ".join(p["python_packages"])))
    got = venv_version(py)
    if got != p["version"]:
        raise GetError(t("The new environment {0} does not import flavio {1}, wilson and smelli (it gives: {2})",
                         dest, p["version"], got or t("an error")))
    return py


def fetch(p, progress=None, say=print, force=False):
    """Download and unpack the program of plan ``p`` into the folder of programs (or create the virtual
    environment of flavio); returns a dict with ``dir`` (for flavio, ``python``), ``sha256``, ``size``,
    ``downloaded`` and ``post`` (extra steps done). The archive is kept in ``programs_dir()/downloads``."""
    key = p["program"]
    r = RECIPES[key]
    dest = Path(p["dest"])
    res = {"dir": str(dest), "sha256": None, "size": None, "downloaded": False, "post": []}
    if r.get("datasets"):
        return _fetch_higgstools(p, progress, say, force, res)
    if r.get("companion"):
        return _fetch_pair(p, progress, say, force, res)
    if r.get("python"):
        if force and dest.exists():
            p = dict(p, already=False)
        res["python"] = str(_install_python(p, say))
        _record(key, p["version"], dict(res, url=p["url"], packages=p["python_packages"]))
        return res
    if p["already"] and not force:
        return res
    downloads = programs_dir() / "downloads"
    archive = downloads / (p.get("filename") or dest.name + ".tar.gz")
    src = _local_file(p["url"])
    if src is None:
        say(t("Downloading {0}…", p["url"]))
        try:
            res["size"], res["sha256"] = download(p["url"], archive, progress, p.get("md5"))
            res["downloaded"] = True
        except BrowserNeeded as e:                   # first the download; only now "download it yourself"
            src = _browser_file(key, p["version"]) if r.get("archive") else None
            if src is None:
                raise BrowserNeeded(e.url, key, p["version"]) from None
            say(t("{0} only lets web browsers through: using your download {1}", _host(e.url), src))
            res["from_browser"] = True
    elif p.get("browser"):
        res["from_browser"] = True
    if src is not None:
        check_archive_file(src)
        downloads.mkdir(parents=True, exist_ok=True)
        if src.resolve() != archive.resolve():
            shutil.copyfile(src, archive)
        res["size"], res["sha256"] = archive.stat().st_size, sha256_of(archive)
    say(f"  sha256 {res['sha256']}")
    pin = (r.get("sha256") or {}).get(f"{p['version']}@{p['commit']}" if p.get("commit") else p["version"])
    if pin and res["sha256"] != pin:
        say("  ⚠ " + t("this archive is not the one HEPmate was validated with (sha256 {0}); the site may have "
                       "rebuilt it from the same code, or the code changed", pin[:12]))
    res["sha256_pinned"] = pin
    tmp = Path(tempfile.mkdtemp(prefix=".unpack-", dir=programs_dir()))
    try:
        unpack(archive, tmp)
        root = find_root(tmp, r["markers"])
        if root is None:
            raise GetError(t("{0} does not contain a {1} folder (missing: {2})", archive.name, r["label"],
                             ", ".join(r["markers"])))
        if dest.exists():
            from .workspace import old_name
            old = old_name(dest)
            dest.rename(old)
            say(t("  previous copy renamed to") + f" {old}")
        shutil.move(str(root), str(dest))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if key == "zprime":              # what `hepmate init --zprime-src` records as the version of the copy
        (dest / "VERSION").write_text(f"2.0 ({p['version']}" + (f" {p['commit']}" if p.get("commit") else "") + ")\n",
                                      encoding="utf-8")
    if key in POST:
        res["post"] = POST[key](dest)
        if res["post"]:
            say(t("  Unzipped: {0}", ", ".join(res["post"])))
    _record(key, p["version"], dict(res, url=p["url"], archive=str(archive)))
    return res


def _fetch_higgstools(p, progress, say, force, res):
    """HiggsTools: the code and the two datasets unpacked side by side into the folder of programs
    (``higgstools/``, ``hbdataset/``, ``hsdataset/``, with their tags in ``VERSIONS``), and the code compiled into a
    virtual environment of its own (``venv/``): the layout that ``hepmate init --higgstools-src`` takes."""
    dest = Path(p["dest"])
    if p["already"] and not force:
        return res
    downloads = programs_dir() / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".unpack-", dir=programs_dir()))
    sums = {}
    try:
        for x in p["parts"]:
            archive = downloads / x["filename"]
            say(t("Downloading {0}…", x["url"]))
            size, sums[x["name"]] = download(x["url"], archive, progress)
            say(f"  sha256 {sums[x['name']]}")
            res["downloaded"] = True
            res["size"] = (res["size"] or 0) + size
            out = tmp / x["name"]
            unpack(archive, out)
            entries = [e for e in out.iterdir()]
            root = entries[0] if len(entries) == 1 and entries[0].is_dir() else out
            if x["name"] == "higgstools" and find_root(root, RECIPES["higgstools"]["markers"], depth=0) is None:
                raise GetError(t("{0} does not contain a {1} folder (missing: {2})", archive.name, "HiggsTools",
                                 "CMakeLists.txt"))
            x["root"] = root
        if dest.exists():
            from .workspace import old_name
            old = old_name(dest)
            dest.rename(old)
            say(t("  previous copy renamed to") + f" {old}")
        dest.mkdir(parents=True)
        for x in p["parts"]:
            shutil.move(str(x["root"]), str(dest / x["name"]))
        (dest / "VERSIONS").write_text("".join(f"{x['name']} {x['tag'] or x['version']}\n" for x in p["parts"]),
                                       encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    py = _build_higgstools(dest, p, say)
    res.update(python=None, sha256=sums, built=str(py))
    _record("higgstools", p["version"], dict(res, url=p["url"], parts=[
        {k: x[k] for k in ("name", "version", "url")} for x in p["parts"]]))
    return res


def _writable(folder):
    """Give the owner write permission on every folder under ``folder`` (GroupMath's zip has read-only folders,
    which would make the copy impossible to replace or delete)."""
    for d in [Path(folder)] + [x for x in Path(folder).rglob("*") if x.is_dir() and not x.is_symlink()]:
        try:
            d.chmod(d.stat().st_mode | 0o700)
        except OSError:
            pass


def _fetch_pair(p, progress, say, force, res):
    """Sym2Int: its zip (``Sym2Int.m`` and ``README``, no folder) and the zip of GroupMath (folder ``GroupMath/``),
    put side by side into the folder of programs as ``Sym2Int/`` and ``GroupMath/``, with their versions in
    ``VERSIONS``: the layout that ``hepmate init --sym2int-src`` takes."""
    r = RECIPES[p["program"]]
    dest = Path(p["dest"])
    if p["already"] and not force:
        return res
    downloads = programs_dir() / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".unpack-", dir=programs_dir()))
    sums = {}
    try:
        for i, x in enumerate(p["parts"]):
            archive = downloads / x["filename"]
            src = _local_file(x["url"])
            if src is not None:
                if not src.is_file():
                    raise GetError(t("{0} does not exist", src))
                if src.resolve() != archive.resolve():
                    shutil.copyfile(src, archive)
                size, sums[x["name"]] = archive.stat().st_size, sha256_of(archive)
            else:
                say(t("Downloading {0}…", x["url"]))
                size, sums[x["name"]] = download(x["url"], archive, progress)
                res["downloaded"] = True
            say(f"  sha256 {sums[x['name']]}  ({x['label']} {x['version']})")
            pins = (r if i == 0 else r["companion"]).get("sha256") or {}
            if pins.get(x["version"]) and pins[x["version"]] != sums[x["name"]]:
                say("  ⚠ " + t("this archive is not the one HEPmate was validated with (sha256 {0}); the site may "
                               "have rebuilt it from the same code, or the code changed", pins[x["version"]][:12]))
            res["size"] = (res["size"] or 0) + size
            out = tmp / x["name"]
            unpack(archive, out)
            _writable(out)
            if i == 0:          # the folder with Sym2Int.m (its name may be written sym2Int.m)
                hits = sorted(f for f in out.rglob("*") if f.is_file() and f.name.lower() == "sym2int.m")
                if not hits:
                    raise GetError(t("{0} does not contain a {1} folder (missing: {2})", archive.name, r["label"],
                                     "Sym2Int.m"))
                if hits[0].name != "Sym2Int.m":
                    hits[0].rename(hits[0].with_name("Sym2Int.m"))
                x["root"] = hits[0].parent
            else:
                root = find_root(out, ["Kernel/init.m"]) or find_root(out, ["GroupMath.m"])
                if root is None:
                    raise GetError(t("{0} does not contain a {1} folder (missing: {2})", archive.name, x["label"],
                                     "GroupMath.m"))
                x["root"] = root
        if dest.exists():
            from .workspace import old_name
            old = old_name(dest)
            dest.rename(old)
            say(t("  previous copy renamed to") + f" {old}")
        dest.mkdir(parents=True)
        for x in p["parts"]:
            shutil.move(str(x["root"]), str(dest / x["label"]))
        (dest / "VERSIONS").write_text("".join(f"{x['label']} {x['version']}\n" for x in p["parts"]),
                                       encoding="utf-8")
    finally:
        _writable(tmp)
        shutil.rmtree(tmp, ignore_errors=True)
    res["sha256"] = sums
    _record(p["program"], p["version"], dict(res, url=p["url"], parts=[
        {k: x[k] for k in ("name", "version", "url")} for x in p["parts"]]))
    return res


HIGGSTOOLS_BUILD_CONSTRAINTS = ("scikit-build<1",)


def _build_higgstools(dest, p, say):
    """Create ``dest/venv`` and build HiggsTools into it (``pip install pandas dest/higgstools``; cmake and the
    compiler run inside pip). Returns its Python; GetError if it does not import ``Higgs`` at that version."""
    venv = dest / "venv"
    py = _venv_python(venv)
    uv = find_uv()
    if uv:
        rc, tail = _run([uv, "venv", "--python", sys.executable, venv], say)
        pip = [uv, "pip", "install", "--python", py]
    else:
        rc, tail = _run([sys.executable, "-m", "venv", venv], say)
        pip = [py, "-m", "pip", "install"]
        if rc != 0 and any("ensurepip" in x for x in tail):
            ver = f"{sys.version_info[0]}.{sys.version_info[1]}"
            raise GetError(t("Python cannot create virtual environments here (ensurepip is missing). Install it "
                             "yourself with: {0}", f"sudo apt install python{ver}-venv"))
    if rc != 0:
        raise GetError(t("Could not create the virtual environment {0}", venv))
    env = dict(os.environ, CMAKE_BUILD_PARALLEL_LEVEL=str(max(1, (os.cpu_count() or 2) - 1)))
    # HiggsTools' setup.py uses scikit-build's classic API; scikit-build 1.0 is a shim over scikit-build-core that
    # builds the C++ library but leaves the Python extension (Higgs._Higgs) out of the wheel, and the install still
    # "succeeds" (beta test, 7 Dec 2026, Ubuntu 26.04). The build environment is kept on scikit-build < 1.
    cons = dest / "build-constraints.txt"
    cons.write_text("".join(x + "\n" for x in HIGGSTOOLS_BUILD_CONSTRAINTS), encoding="utf-8")
    if uv:
        pip = pip + ["--build-constraint", str(cons)]
    else:
        env["PIP_CONSTRAINT"] = str(cons)             # pip passes it on to the isolated build environment
    say(t("Compiling HiggsTools (a few minutes)…"))
    rc, tail = _run(pip + p["python_packages"], say, env=env)
    if rc != 0:
        raise GetError(t("The build of HiggsTools failed (see the lines above). The sources are in {0}", dest))
    from .doctor import higgstools_version, higgstools_import_problem, _PY_CACHE
    _PY_CACHE.pop(("higgstools", str(py)), None)
    problem = higgstools_import_problem(py)
    if problem:
        raise GetError(t("HiggsTools was installed into {0} but cannot be imported: {1}. The compiled part "
                         "(Higgs._Higgs) is probably missing from the build; see docs/install.md", venv, problem))
    got = higgstools_version(py)
    if not _same_version(got, p["version"]) and not (got and p["version"] in ("main", "master")):
        raise GetError(t("The new environment {0} does not import HiggsTools {1} (it gives: {2})", venv,
                         p["version"], got or t("an error")))
    return py


def _record(key, version, info):
    data = read_manifest()
    data.setdefault(key, {})[version] = dict(info, date=datetime.now().isoformat(timespec="seconds"))
    _write_manifest(data)


def version_of_copy(key, path):
    """The version of program ``key`` that ``hepmate get`` unpacked into ``path`` (from the manifest), or "".
    It is the release that was chosen: a program's own files are not always updated for a release (DsixTools
    2.1 still says 2.0 in its PacletInfo.m)."""
    if not path:
        return ""
    try:
        target = Path(path).expanduser().resolve()
    except OSError:
        return ""
    for v, info in (read_manifest().get(key) or {}).items():
        d = info.get("dir")
        try:
            if d and Path(d).resolve() == target:
                return v
        except OSError:
            continue
    return ""


def downloaded(key):
    """Versions of program ``key`` already in the folder of programs (from the manifest, if the folder is there)."""
    out = []
    for v, info in (read_manifest().get(key) or {}).items():
        d = Path(info.get("python") or info.get("dir") or "")
        if d.exists():
            out.append(v)
    return sorted(out, key=vkey, reverse=True)


def add_command(p, res, cli="hepmate"):
    """Arguments of ``hepmate init`` that add the fetched program to the work folder of the plan."""
    r = RECIPES[p["program"]]
    what = res.get("python") or res["dir"]
    return ["init", p["workspace"], r["option"], what]


# ----------------------------------------------------------------------------- hepmate get
def parser():
    import argparse
    ap = argparse.ArgumentParser(
        prog="hepmate get",
        description=t("Downloads a physics program (SARAH, SPheno, micrOMEGAs, MadGraph, Matchete, DsixTools, "
                      "flavio with wilson and smelli, HiggsTools, Z'-explorer, Sym2Int with GroupMath) and adds it to "
                      "the work folder. It lists the versions on the program's site and asks which one, shows where "
                      "it comes from, where it goes and its size, and asks before downloading. Nothing is installed "
                      "in the system and nothing runs as administrator; Mathematica is never downloaded (it needs "
                      "your licence)."))
    ap.add_argument("program", help=t("sarah, spheno, micromegas, madgraph, matchete, dsixtools, flavio, higgstools, "
                                      "zprime, sym2int or mathematica"))
    ap.add_argument("--list", action="store_true", help=t("only list the versions offered by the program's site"))
    ap.add_argument("--all", action="store_true", help=t("list every version (def.: the 15 newest)"))
    ap.add_argument("--version", help=t("the version to install (see --list); without it, the versions are listed "
                                        "and you are asked"))
    ap.add_argument("--url", help=t("the address (or file://path) of an archive of the program, for a version that "
                                    "the site does not list; give its version with --version if the name does not "
                                    "say it"))
    ap.add_argument("--yes", action="store_true", help=t("do not ask for confirmation (needs --version or --url)"))
    ap.add_argument("--force", action="store_true",
                    help=t("replace the copy in the work folder (the old one is renamed)"))
    ap.add_argument("--no-add", action="store_true", help=t("only download, do not add it to a work folder"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--lang", help=argparse.SUPPRESS)
    return ap


def _yes(answer):
    return answer.strip().lower() in ("y", "yes", "s", "si", "sí", "sì", "j", "ja", "o", "oui", "はい", "是")


def _cli():
    """How the user starts HEPmate (``hepmate`` installed, ``python -m hepmate`` from a checkout)."""
    from .i18n import command
    return command()


def main(argv):
    a = parser().parse_args(argv)
    err = sys.stderr
    out = {"ok": False, "program": a.program}

    def done(code, **kw):
        out.update(kw)
        if a.json:
            print(json.dumps(out, indent=1, ensure_ascii=False))
        elif out.get("error"):
            print(f"✗ {out['error']}", file=err)
        return code
    try:
        key = resolve_key(a.program)
    except GetError as e:
        return done(2, error=str(e))
    from .workspace import find_workspace, load_workspace
    ws = None
    if a.workspace:
        try:
            ws = load_workspace(a.workspace)
        except (OSError, ValueError):
            return done(3, error=t("{0} is not a work folder ({1} is missing)", a.workspace, "workspace.yaml"))
    elif not a.list:
        ws = find_workspace()
    if key == "mathematica":
        cmd = f"{_cli()} init {ws.root if ws else '<folder>'} --wolframscript <wolframscript>"
        msg = t(MATHEMATICA_TEXT, cmd)
        if not a.json:
            print(msg)
        return done(0, ok=True, program="mathematica", guide=msg)
    if ws is None and not (a.list or a.no_add):
        return done(3, error=t("No work folder here: run it inside one, give --workspace, or use --no-add"))
    r = RECIPES[key]
    out["program"] = key
    versions = None
    if a.list or (not a.version and not a.url):
        blocked = None
        try:
            versions = list_versions(key)
        except BrowserNeeded as e:
            out["browser_needed"] = e.info()
            if not r.get("archive"):
                return done(1, error=str(e))
            blocked, versions = e, browser_versions(key)
            out["browser_needed"]["found"] = [v["version"] for v in versions]
            if not versions:                 # nothing downloaded yet: what to do, and stop
                return done(1, error=str(e))
            if not a.json:
                print("⚠ " + str(e), file=err)
        except GetError as e:
            return done(1, error=str(e))
        title = (t("Archives of {0} in your Downloads folder:", r["label"]) if blocked else
                 t("Versions of {0} ({1}):", r["label"], r["home"]))
        if a.list:
            if not a.json:
                print(title)
                print(versions_text(key, versions, None if a.all else LIST_LIMIT))
                print(t("Install one with: {0}", f"{_cli()} get {key} --version <version>"))
            return done(0, ok=True, versions=versions, validated=r["tested"])
        if a.yes or a.json or not stdin_is_terminal():
            if not a.json:
                print(title, file=err)
                print(versions_text(key, versions, LIST_LIMIT), file=err)
            return done(2, error=t("Choose a version with --version (hepmate get {0} --list)", key),
                        versions=versions, validated=r["tested"])
        print(title)
        print(versions_text(key, versions, None if a.all else LIST_LIMIT))
        dv = default_version(versions)
        try:
            ans = input(t("Which version? [number or version, Enter = {0}] ", dv)).strip()
        except EOFError:
            ans = ""
        if not ans:
            a.version = dv
        elif ans.isdigit() and 1 <= int(ans) <= len(versions):
            a.version = versions[int(ans) - 1]["version"]
        else:
            a.version = ans
    try:
        p = plan(key, a.version, a.url, ws if not a.no_add else None, versions)
    except BrowserNeeded as e:
        return done(1, error=str(e), browser_needed=e.info())
    except GetError as e:
        return done(1, error=str(e))
    out["plan"] = p
    if p.get("replaces") and not a.force:
        return done(3, error=t("{0} is already set up in this work folder ({1}); use --force to replace it (the "
                               "old copy is renamed, not deleted)", r["label"], p["replaces"]))
    miss = missing_required(p)
    if not a.json:
        print(plan_text(p), file=err if a.yes else sys.stdout)
    if miss:
        cmd = install_command(miss)
        return done(4, error=t("{0} needs {1}, which is not on this computer.", r["label"], ", ".join(miss)) +
                    (" " + t("Install it yourself with: {0}", cmd) if cmd else ""))
    if a.json and not a.yes:
        return done(2, error=t("Not done: this is what it would do; run it again with --yes to go ahead"))
    if not a.yes:
        if not stdin_is_terminal():
            return done(2, error=t("Without a terminal, run it with --yes (after reading what it will do)"))
        try:
            if not _yes(input(t("Go ahead? [y/N] "))):
                return done(1, error=t("Cancelled"))
        except EOFError:
            return done(1, error=t("Cancelled"))
    say = (lambda s: print(s, file=err, flush=True)) if a.json else (lambda s: print(s, flush=True))
    last = [0.0]

    def progress(n, total):
        now = time.time()
        if now - last[0] < 2 and (total is None or n < total):
            return
        last[0] = now
        pct = f" ({100 * n / total:.0f} %)" if total else ""
        say(f"  {human_size(n)}{pct}")
    try:
        res = fetch(p, progress, say)
    except BrowserNeeded as e:
        return done(1, error=str(e), browser_needed=e.info())
    except GetError as e:
        return done(1, error=str(e))
    out["result"] = res
    if a.no_add or ws is None:
        say(t("{0} {1} is in {2}", r["label"], p["version"], res.get("python") or res["dir"]))
        say(t("Add it to a work folder with: {0}", f"{_cli()} init <folder> {r['option']} {res.get('python') or res['dir']}"))
        return done(0, ok=True)
    args = add_command(p, res)
    if a.force:
        args.append("--force")
    say(t("Adding it to the work folder: {0}", f"{_cli()} " + " ".join(args)))
    from .__main__ import init_main
    old_stdout = sys.stdout
    if a.json:
        sys.stdout = err                       # keep stdout for the JSON answer
    try:
        rc = init_main(args[1:])
    finally:
        sys.stdout = old_stdout
    if rc != 0:
        return done(1, error=t("The download worked, but adding it to the work folder failed (see above). The "
                               "program is in {0}", res.get("python") or res["dir"]), added=False)
    say(t("✓ {0} {1} ready. Check it with: {2}", r["label"], p["version"], f"{_cli()} doctor"))
    return done(0, ok=True, added=True)
