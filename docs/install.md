# Installing HEPmate

HEPmate is installed with one line, copied into a terminal. Nothing else needs to be known in advance: no Python,
no pip, no git. The line downloads a small installer that

1. installs [uv](https://docs.astral.sh/uv/) (Astral's Python manager) in your home folder, without administrator
   rights, if it is not there yet;
2. installs HEPmate in an environment of its own and with its own Python (uv downloads one; the Python of the system
   is not touched);
3. runs `hepmate install`, which asks three questions and prepares your work folder. If you choose the app, it also
   installs the app's own packages (Gradio and keyring, about 270 MB); for Claude Code or Codex alone they are not
   installed.

The physics programs (Mathematica, SARAH, SPheno, micrOMEGAs, MadGraph, HiggsTools, Z'-explorer, Matchete, DsixTools,
flavio, smelli, Sym2Int) are
not installed by this line: a work folder starts without them. `hepmate doctor` says which ones are found,
`hepmate init` adds an installation you already have (see [workspace](workspace.md)), and `hepmate get` downloads
one (below, [The physics programs](#the-physics-programs-hepmate-get)). Mathematica is never downloaded: it needs
your license.

## The line to paste

Until version 1.0 the repository is private: the lines below work only once it is public. Meanwhile, someone with
access to it clones it (`git clone https://github.com/hepmate-lab/hepmate`) and runs the installer of the copy with
`HEPMATE_SOURCE` pointing to it: `HEPMATE_SOURCE=/path/to/hepmate sh /path/to/hepmate/install.sh` on Linux and
macOS, and on Windows `$env:HEPMATE_SOURCE = 'C:\path\to\hepmate'` followed by
`powershell -ExecutionPolicy ByPass -File C:\path\to\hepmate\install.ps1`.

**Linux and macOS** — open the Terminal and paste:

```
curl -LsSf https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh | sh
```

On macOS, Mathematica's `wolframscript`, the compilers and the application bundle are described in
[HEPmate on macOS](macos.md).

**Windows** — HEPmate runs inside WSL, the Linux of Windows ([HEPmate on Windows](windows.md): add WSL and Ubuntu
first, once). Then open PowerShell (Start menu → type "PowerShell") and paste:

```
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.ps1 | iex"
```

`-ExecutionPolicy ByPass` lets this one command run a script from the internet; it changes no setting.

The first installation takes a few minutes (HEPmate and its Python are about 100 MB, and the browser app about 270 MB
more). Running the same line again updates HEPmate.

The line installs the latest release of HEPmate (a version tag `vX.Y.Z` on GitHub); while there is no release yet,
it installs the development version (`main`). `HEPMATE_VERSION=main` asks for the development version and
`HEPMATE_VERSION=1.0.0` for a given release (see [Options for experts](#options-for-experts)).

**If `hepmate` is not found** (`hepmate: command not found`) in the terminal where you installed it, or in a new one:
the folder of the command (`~/.local/bin` on Linux and macOS) is not on the PATH of that shell. `install.sh` asks uv
to add it to the shell's startup files (`uv tool update-shell`), which takes effect in terminals opened afterwards.
In the meantime, and if a new terminal still does not find it, run

```
. "$HOME/.local/bin/env"
```

(made by uv's installer; or `export PATH="$HOME/.local/bin:$PATH"`) and add that line at the end of `~/.bashrc` (bash)
or `~/.zshrc` (zsh). The installer prints the line for your machine at the end (seen on Ubuntu 26.04 with uv
0.13.13).

## The three questions

```
Language (en = English · es = Español · de = Deutsch · fr = Français · it = Italiano · ja = 日本語 · zh = 中文) [es]:
What do you want to use HEPmate with? You can choose several, e.g. 1,2
  1  The HEPmate app (it opens in your web browser)
  2  Claude Code
  3  Codex
Your choice [1]:
Work folder (your models and results will be kept there) [/home/you/HEPmate]:
```

Pressing Enter accepts the value in brackets. The questions are in English until the language is chosen; the
language proposed is the one of the computer. The work folder can
be one that already exists; if it has other files, HEPmate asks before adding its own next to them. For a work
folder prepared before, the choices proposed (and those used with `--yes` without `--for`) are the ones it was
prepared for, so running the installer again does not drop Claude Code or Codex.

**If the app is not set up.** Without the app among the choices, or when its components (Gradio) could not be
installed, the installation ends with a ⚠ line that says so and gives what to do, for example
`hepmate install --for ui,claude --folder ~/HEPmate --yes` (it adds the app and keeps Claude Code); `install.sh`
repeats that line as its very last one (`hepmate install --last-warnings`).

## What it prepares

Every choice gets a work folder: `workspace.yaml` (no programs yet), `models/`, `results/`, `tools/`. Then:

| Choice | What is written | How to start |
|---|---|---|
| The app | a launcher: the menu of applications on Linux (`~/.local/share/applications/hepmate.desktop`), the Start menu and the desktop on Windows (`HEPmate.lnk`), `~/Applications/HEPmate.app` on macOS | open **HEPmate** from the menu; or `hepmate ui`. The first time, a guide sets up the language model, adds the physics programs you already have and copies an example model ([assistant](assistant.md#the-first-run)) |
| Claude Code | `CLAUDE.md`, `.claude/skills/`, `.claude/agents/`, `.claude/settings.json` (permissions and the status line), `docs/`, `examples/` | open a terminal in the work folder and type `claude` |
| Codex | `AGENTS.md`, `.agents/skills/`, `.codex/agents/`, `docs/`, `examples/` | open a terminal in the work folder and type `codex` |

The agent files are the ones of the repository with `python -m hepmate` replaced by the installed command
`hepmate`, so Claude Code, Codex and the app follow the same rules. Claude Code and Codex themselves are not
installed by HEPmate (they need an account): if one is missing, the installer gives its address
(<https://code.claude.com/docs/en/setup>, <https://developers.openai.com/codex/cli>).

**Permissions in Claude Code.** `.claude/settings.json` lets Claude Code run `hepmate` and edit `models/` and
`exchange/`; it asks before `hepmate get`, `clean` and `reset`, and refuses `hepmate install`, `update`, `uninstall`
and `migrate`, edits of `docs/`, `examples/`, `tests/` and `tools/`, and `rm`, `sudo`, `curl`, `wget` and
`pip install`. Claude Code's rules match the start of a command, so these seven subcommands must be the first word
after `hepmate` (`hepmate get sarah --list --lang en`, not `hepmate --lang en get ...`): HEPmate refuses them
otherwise, also from the command line. Claude Code counts a command such as `sed` that can write a file as an edit,
so it may also refuse a `sed -n` that only reads `examples/`; its own file-reading tool is not affected.

**Status line in Claude Code.** `.claude/settings.json` sets `statusLine` to `hepmate statusline`: a line at the
bottom of Claude Code with "HEPmate" in the orange of the logo, the version, the model of Claude Code and the work
folder with its number of models. Claude Code cannot show an image, so the logo itself does not appear. Codex shows
no HEPmate mark.

**Your changes are kept.** `<work folder>/.hepmate-install.json` records what was written and a hash of each file.
`hepmate update` rewrites a file only if it is still as HEPmate left it; a file you edited is first copied to
`<name>.backup-<date>`. `hepmate uninstall` deletes only unchanged files. The work folders prepared on a computer
are listed in `~/.config/hepmate/install.json`.

## Supported versions

HEPmate is tested with the versions below (the programs of physics are in the next section). `hepmate doctor` shows
the ones of your computer: the operating system, the Python that runs HEPmate, Gradio (only for the app) and, in a
work folder, Mathematica and every program; please include its output in a report.

| | tested with | needed |
|---|---|---|
| operating system | Ubuntu 22.04 and 26.04, macOS, and Windows with WSL (Ubuntu), with the real programs; the automatic tests on GitHub's Ubuntu, macOS and Windows | Linux or macOS; Windows through WSL ([Windows](windows.md)) |
| Python | 3.10 and 3.12 (the installer's default) | 3.10 or later |
| Mathematica | 13.2 and 14.2 | for SARAH, Matchete, DsixTools and Sym2Int; Matchete 0.6.1 says that it was developed for 14.0 |
| Gradio | 6.32.0 | 6.x, only for the app (`hepmate[ui]`) |

Other versions may work, but have not been tried.

## The physics programs (`hepmate get`)

> **Ask the assistant:** "Add SPheno to my work folder."\
> **It runs:** `hepmate get spheno --list --json`, asks you which version, shows you the plan (what, from where, to
> where), and only then `hepmate get spheno --version 4.0.8 --yes --json`

```
hepmate get sarah                 # lists the versions on SARAH's site, asks which one, shows the plan, asks again
hepmate get sarah --list          # only the list (the 15 newest; --list --all for every one)
hepmate get spheno --version 4.0.5 --yes
hepmate get micromegas --url file:///home/you/Downloads/micromegas_5.3.41.tgz --version 5.3.41
hepmate get higgstools --version 1.3   # the code and its two datasets, compiled into a virtual environment
hepmate get zprime --version main      # Z'-explorer from GitHub (no releases: its default branch)
hepmate get sym2int --version 2.4      # Sym2Int and the GroupMath that goes with it
hepmate get mathematica           # only explains: Mathematica needs your license
```

`hepmate get PROGRAM` downloads a program and adds it to the work folder you are in (or `--workspace`). It always
asks which version: it lists the versions offered by the program's site, newest first, and
marks the one HEPmate was validated with (proposed with Enter); any other one is shown as "not tested with HEPmate".
Long lists show the 15 newest plus the validated one (`--list --all` shows them all); any version of the full list
can be given with `--version`.
Then it shows where the archive comes from, its size, its license, where it is unpacked and what it replaces, and asks
before doing anything. Without a terminal it does nothing unless `--version` and `--yes` are given; with `--json`
and without `--yes` it only returns that plan (what an agent shows the user before asking).

| program | versions listed from | validated with | after unpacking | also needs |
|---|---|---|---|---|
| SARAH | hepforge's download page (`sarah.hepforge.org/downloads/`, else `www.hepforge.org/downloads/sarah/`, else `www.hepforge.org/archive/sarah/`) | 4.15.5 (also 4.15.1) | — | Mathematica |
| SPheno | hepforge's download page (same three places, with `spheno`) | 4.0.8 (also 4.0.5) | compiled later, by `hepmate spheno --build` | `make`, `gfortran` |
| micrOMEGAs | Zenodo's API (the versions of a record, else a search by its concept, in pages of 25, the most Zenodo gives without an account; micrOMEGAs 6 and later; older versions are not there: use `--url`) | 5.3.41 | the copy in `tools/` is compiled while it is added; **the `micromegas` step needs micrOMEGAs 5** (SARAH's programs do not compile with 7.1; see [micrOMEGAs](steps/micromegas.md)), which the plan of a version 6 or later says | `make`, a C compiler, `gfortran`, the X11 headers |
| MadGraph5_aMC@NLO | launchpad's API (3.x and the LTS releases) | 3.8.1 (also 3.4.2) | — | `gfortran` and `make`, to compile processes |
| Matchete | gitlab's API (tags that look like versions, and the default branch as a development version) | 0.6.1 | — | Mathematica |
| DsixTools | GitHub's API (releases) | 2.1.1 (also 2.1 and 2.0) | the evolution matrices in `Package/*.m.zip` are unzipped, as DsixTools' own `install.m` does | Mathematica |
| flavio + wilson + smelli | PyPI (flavio's releases) | flavio 2.7.1 | `pip install flavio==V wilson smelli` in a virtual environment of its own, with `"particle<0.25"` below flavio 2.8 | — |
| HiggsTools | gitlab's API (tags of `higgsbounds/higgstools`, and the default branch); the datasets from the tags of `higgsbounds/hbdataset` and `higgsbounds/hsdataset` | 1.3 (hbdataset 1.7, hsdataset 1.1) | the three archives side by side, then `pip install pandas ./higgstools` in a virtual environment of its own (`venv/`; it compiles the C++ library) | CMake ≥ 3.17, a C++ compiler, the Python headers |
| Z'-explorer | GitHub's API (`ro-sanda/Z--explorer-2.0` has no releases: its default branch, with the commit it points to) | `main` at commit 2091815 (sha256 kept; another commit is offered as not tested) | a `VERSION` file (`2.0 (main <commit>)`); the copy in `tools/Zprime/` is compiled while it is added (`make` in `lib/`) | `make`, `g++` |
| Sym2Int (+ GroupMath) | the download pages of their author (`renatofonseca.net/sym2int/downloads.php`, `renatofonseca.net/groupmath/downloads.php`) | 2.4 with GroupMath 1.1.3, and 2.3 with GroupMath 1.1.2 (sha256 of the four zips kept) | the two zips side by side: `Sym2Int/` (the zip has no folder) and `GroupMath/` (its read-only folders made writable), with their versions in `VERSIONS` | Mathematica |

What it does, step by step:

1. **Download** with Python's own `urllib`, so the proxy settings of the system apply. The User-Agent is
   HEPmate's own (`hepmate/<version> (python-urllib/...)`), never a browser's (hepforge's anti-bot page is handled
   on its own, see below). MadGraph's official download page
   asks you to hold Shift when clicking the link (so that the browser saves the `.tar.gz` instead of opening it) and
   some browsers flag it as an unsafe download (the page is plain HTTP); HEPmate takes the same file from launchpad
   over HTTPS, without a browser. If a site answers with a web page instead of the archive (a login page), HEPmate
   stops and says so: download the archive in a browser and give it with `--url file://<path>`. A site that only
   lets browsers through is handled on its own (below, [Sites that only let browsers
   through](#sites-that-only-let-browsers-through)).
2. **Check**: the sha256 of every download is recorded; where the site gives a checksum (Zenodo's md5) it must match.
   None of the sites publishes a sha256. Where HEPmate was validated with a version, the sha256 of that archive is
   pinned in its recipe: another archive under the same name gives a warning (SARAH 4.15.5, SPheno 4.0.8, MadGraph
   3.8.1, Z'-explorer and Sym2Int).
3. **Unpack** into the folder of programs of the user, one folder per program and version, shared by all work
   folders: `~/.local/share/hepmate/programs/` on Linux (`$XDG_DATA_HOME`), `~/Library/Application
   Support/hepmate/programs/` on macOS, `%LOCALAPPDATA%\hepmate\programs\` on Windows (`HEPMATE_PROGRAMS_DIR`
   overrides it). The archive is kept in `downloads/` there, and `programs.json` records what was downloaded, from
   where, with its sha256. Paths or links that would leave the folder are refused. A version already there is not
   downloaded again.
4. **Add** it to the work folder with `hepmate init <work folder> --<program>-src <that folder>`, exactly as an
   installation of your own (a private copy in `tools/`; micrOMEGAs is compiled there). flavio, wilson and smelli
   go into a virtual environment in the same folder of programs (made with `uv` if it is there, else
   `python -m venv`), and `--flavio-python` points to its Python. A program already set up in the work folder is
   replaced only with `--force` (the old copy is renamed, not deleted).

**HiggsTools** is three archives: the code and the two datasets of HiggsBounds and
HiggsSignals, each a gitlab repository. For the validated code (1.3) HEPmate takes the validated datasets (hbdataset
1.7, hsdataset 1.1); for any other code version it takes the newest tag of each dataset and the plan says that the
combination is not tested. They are unpacked side by side into `HiggsTools-<version>/` (`higgstools/`,
`hbdataset/`, `hsdataset/`, with their tags in `VERSIONS`), the code is compiled with `pip install pandas
./higgstools` into `venv/` there (pip runs CMake; `CMAKE_BUILD_PARALLEL_LEVEL` is the number of cores minus one; about
two minutes), the new environment must import HiggsTools at the chosen version, and then `hepmate init
--higgstools-src` copies the datasets to `tools/HiggsTools/` and records the Python of `venv/`. CMake ≥ 3.17, a C++
compiler and the Python headers are checked before anything is downloaded (`sudo apt install cmake g++
python3.X-dev` on Debian and Ubuntu). `--url` is not accepted for HiggsTools (three archives).

The build keeps scikit-build below 1.0 (`--build-constraint`, or `PIP_CONSTRAINT` without uv): HiggsTools' `setup.py`
uses scikit-build's classic interface, and with scikit-build 1.0 (a layer over scikit-build-core) the C++ library is
built but the Python extension `Higgs._Higgs` is left out of the wheel, while the installation still reports success
(seen on Ubuntu 26.04: `ModuleNotFoundError: No module named 'Higgs._Higgs'`). After the build HEPmate imports
`Higgs.predictions`, `Higgs.bounds` and `Higgs.signals` with the new Python and stops if that fails; `doctor` does the
same import, and `hepmate get higgstools --version 1.3 --force` rebuilds a broken environment.

**Sym2Int** is two zips from its author's pages: Sym2Int, whose zip holds `Sym2Int.m` and
`README` with no folder, and GroupMath, which Sym2Int needs. With a validated Sym2Int HEPmate takes the GroupMath
it was validated with (2.4 with 1.1.3, proposed; 2.3 with 1.1.2); with any other version, the newest GroupMath, and the
plan says that the combination is not tested. They are put side by side into `Sym2Int-<version>/` (`Sym2Int/Sym2Int.m`, `GroupMath/`, `VERSIONS`), and
`hepmate init --sym2int-src` copies both to `tools/Sym2Int/`. GroupMath's zip has read-only folders: HEPmate makes
them writable, so that the copy can be replaced or deleted. `--url` gives another Sym2Int zip; GroupMath still comes
from its page. The version of GroupMath is read from its `README.md` (the `PacletInfo.m` of GroupMath 1.1.3 still
says 1.1.2). Both validated pairs were downloaded from the real pages and run.

The version that `doctor`, `status` and `all` report for a downloaded copy is the release chosen in `hepmate get`
(read from `programs.json`), not what the program says of itself: DsixTools 2.1 still says `2.0` in its
`PacletInfo.m` (2.1.1 says `2.1.1`). When a site answers with an error, its own message is shown with the HTTP status.

Nothing is installed in the system and nothing runs with administrator rights. What a program needs from the system
is checked first: the C compiler and `make` stop the download of micrOMEGAs (it is compiled while it is added),
CMake, a C++ compiler and the Python headers that of HiggsTools, `make` and `g++` that of Z'-explorer;
`gfortran`, the X11 headers and Mathematica only give a warning. Each missing piece comes with the command that
installs it, for you to run (`sudo apt install gfortran libx11-dev` on Debian and Ubuntu, `dnf` on Fedora,
`xcode-select --install` and `brew install gcc` on macOS). On Windows all of this happens inside WSL (Ubuntu):
see [HEPmate on Windows](windows.md).
Below flavio 2.8, `pip` pins `particle<0.25`: flavio 2.7.1 reads `particle2022.csv`, which newer `particle` releases
no longer ship (with `particle` 1.1.0, `import flavio` fails). flavio 2.8.0 requires `particle>=1.0.0` and Python
3.11 or later, so it gets no pin (with the pin its installation could not be solved); it is not tested with HEPmate. The virtual environment is made with
[uv](https://docs.astral.sh/uv/) when it is there (on the PATH, in `~/.local/bin` or in `~/.cargo/bin`), otherwise
with `python -m venv`; on Debian and Ubuntu the system Python needs `python3.X-venv` for that, and `hepmate get
flavio` stops before doing anything with the command that installs it. The new environment is checked (it must
import flavio at the chosen version, wilson and smelli) before it is added; an environment left half made by an
earlier failure is made again.

The app does the same from its guide (step 3, **Look for versions** and **Download and add**,
[assistant](assistant.md#the-first-run)), and the assistant can do it after asking you which version and showing
you the plan ([assistant](assistant.md#what-the-assistant-may-do)). In Claude Code, `hepmate get` always asks for
permission (`.claude/settings.json`).

**What has been tried.** Every program of the table has been listed, downloaded, unpacked, added and run through
HEPmate with the real sites on Linux, and HEPmate with its programs has also been run on Windows (inside WSL) and
macOS; the automatic tests use a fake server that imitates the sites. micrOMEGAs 7.1 downloads and builds, but SARAH's driver for micrOMEGAs 5 does not compile
with it (the plan and the step say so).

### Sites that only let browsers through

hepforge (SARAH, SPheno) puts Anubis in front of every request: a page that makes the browser solve a proof of work
in JavaScript, served with HTTP 200 to HEPmate's User-Agent and to curl's alike. HEPmate always **tries the download
first** and switches to "download it yourself" only when it meets such a page:

```
$ hepmate get sarah --version 4.15.5
✗ sarah.hepforge.org only lets web browsers through (an anti-bot page, Anubis): HEPmate cannot download SARAH by
  itself. Open https://sarah.hepforge.org/downloads/ in your browser and download SARAH-4.15.5.tar.gz into your
  Downloads folder (/home/you/Descargas); then run the same command again, and HEPmate takes it from there.
  An archive saved elsewhere: --url file://<path>
$ hepmate get sarah --version 4.15.5        # after downloading it
SARAH 4.15.5  ✓ validated with HEPmate
  From: /home/you/Descargas/SARAH-4.15.5.tar.gz (your download from https://sarah.hepforge.org/downloads/)
  ...
```

- **Where it looks.** The Downloads folder: the XDG download folder of a Linux desktop (read from
  `~/.config/user-dirs.dirs`; `~/Descargas` on a Spanish desktop) and `~/Downloads` (macOS, Windows, English Linux);
  `HEPMATE_DOWNLOADS_DIR` (one or more folders, separated as in the PATH) replaces them. Only the names are read, and
  only those of the form of the program's archive (`SARAH-<version>.tar.gz`, `SPheno-<version>.tar.gz`,
  `MG5_aMC_v<version>.tar.gz`, `micromegas_<version>.tgz`); a copy renamed by the browser (`SARAH-4.15.5 (1).tar.gz`)
  is not taken. On macOS the system asks once whether the terminal (or Python) may read the Downloads folder.
- **Without a version.** `hepmate get sarah --list` prints what to do and the archives of SARAH already in the
  Downloads folder; `hepmate get sarah` in a terminal offers them (Enter: the validated version if it is there, else
  the newest).
- **When only the download is blocked** (the listing worked): HEPmate tries the address first; if it meets the page,
  it uses an archive of that name in the Downloads folder (the plan says so in advance, "If ... asks for a browser:
  your download ...") or stops with the same instructions.
- **Checks.** An archive saved by a browser is refused if it is a web page (a browser may save the anti-bot page under
  the name of the archive); its sha256 is recorded as for a download (with `from_browser` in `programs.json`) and
  compared with the pinned one, if any.
- **In the app** (guide, step 3): **Look for versions** shows the same message with a link **Open the download page**,
  the button **I have downloaded it** (it looks again) and a box for an archive saved elsewhere (its path, given to
  `hepmate get` as `--url file://...`). **The assistant** gets the instructions as the answer of the tool, tells them
  to the user and calls `get` again when the user says the archive is there; it never looks for the file itself
  (its file tools stay confined to the work folder), and the plan on the card says that the source is the user's
  download.

The automatic tests use the Anubis page as hepforge served it (also with HTTP 403).

## Updating and removing

```
hepmate --version       # which HEPmate runs, and where it comes from
hepmate update          # a new HEPmate, then the agent files and launchers of every work folder
hepmate uninstall       # launchers and unchanged agent files, then HEPmate itself
```

`update` reinstalls HEPmate (with the app's packages if they are installed) and then runs
`hepmate update --files-only` with the new version. What it installs depends on where HEPmate came from (uv keeps
the address; `hepmate --version` shows it under the version, for example `(github.com/hepmate-lab/hepmate v1.0.0)`,
a local folder, or `(git COMMIT, FOLDER)` for a copy of the repository): from a release, the latest release on GitHub (nothing is installed when it is already the latest one;
if GitHub cannot be asked, the installed release stays); from `main`, `main` again; from another address (a local
folder, `git+https://...`), the same address again. `hepmate update --version 1.1.0` installs a given release,
`--version latest` the latest one (also to move from `main` to the releases) and `--version main` the development
version; `--version` works only for an installation from GitHub (or from PyPI, as `hepmate==1.1.0`). If a work folder has the layout of an older HEPmate
(for example `modelos/` and `resultados/` instead of `models/` and `results/`), `update` says so and, in a
terminal, offers to run `hepmate migrate` on it (see [workspace](workspace.md#work-folders-of-older-versions-hepmate-migrate)). Your models (`models/`), results (`results/`), the
programs in `tools/`, `workspace.yaml`, the conversations of the app and the language models you set up
(`~/.config/hepmate/assistant.yaml`, keys in the keyring) are never removed. On Windows the last step of
`uninstall` is printed instead of run (a program cannot delete itself there): `uv tool uninstall hepmate`.

`hepmate install` can be run again at any time to add or drop a choice for a work folder (dropping one removes its
unchanged files and, for the app, the launcher of that folder), or to prepare another work folder. On Linux there is
one menu entry per user: the last work folder prepared for the app is the one it opens.

## Options for experts

`hepmate install --yes --for ui,claude,codex --folder PATH --language es [--no-shortcut] [--json]` does the same
without questions (`--for` defaults to `ui`). Arguments after `sh -s --` reach it from the line above
(`curl ... | sh -s -- --yes --for claude`); on Windows, `$env:HEPMATE_ARGS = "--yes --for claude"` before the line.

Environment variables of the installer scripts: `HEPMATE_VERSION` (a release such as `1.0.0` or `v1.0.0`;
`latest`, the default: the latest release, found with GitHub's API, or `main` when there is none; `main`: the
development version), `HEPMATE_SOURCE` (where to get HEPmate instead of GitHub's archives: an archive URL, a
`git+https://` URL, or a local folder or archive) and `HEPMATE_PYTHON` (default `3.12`; HEPmate needs 3.10 or later).

Without the installer:

```
uv tool install "hepmate[ui] @ https://github.com/hepmate-lab/hepmate/archive/refs/tags/v1.0.0.tar.gz"
pip install "hepmate[ui] @ https://github.com/hepmate-lab/hepmate/archive/refs/tags/v1.0.0.tar.gz"   # in an environment of yours
hepmate install
```

(with the release you want instead of `v1.0.0`, or `refs/heads/main` for the development version).

From a copy of the repository, nothing needs installing: `pip install -r requirements.txt` and
`python -m hepmate ...` from the repository folder, as before. There `hepmate install` also works and reads the agent
files from the repository; `hepmate update` then only rewrites the work folders (update the copy with `git pull`).

The package is described in `pyproject.toml` (build backend hatchling). An installed HEPmate has no repository, so
the wheel carries a copy of `CLAUDE.md`, `AGENTS.md`, `.claude/skills/`, `.claude/agents/`, `.claude/settings.json`,
`docs/` and `examples/` in `hepmate/_shared/`; `hepmate/resources.py` finds them in either place.

## What has been tested

- **Linux** (Ubuntu 22.04 and 26.04): the line to paste, the three questions, the app and its launcher, Claude Code
  and Codex work folders, `update` and `uninstall`; whole sessions in Claude Code with `CLAUDE.md`, the skills, the
  permissions of `.claude/settings.json` (asked and refused commands tried on purpose) and the status line.
- **Windows** (inside WSL) and **macOS**: installed and used with success, with the physics programs; see
  [Windows](windows.md) and [macOS](macos.md).
- **Automatic tests**: the real installation from a checkout runs on GitHub's Linux at every pull request and on
  macOS on demand (`tests/ci/check_install.sh`); the help that `install.ps1` shows without WSL runs on Windows.
