"""Workspace mode: keep every generated file inside one folder.

``init`` creates the folder and copies the programs you name (SARAH, SPheno, ...) into <workspace>/tools/ (the
original installations are only read, once); a work folder may start without any program. All later commands use those private copies, write their
results to <workspace>/results/<Model>/, and refuse to write outside the workspace.

Layout::

    <workspace>/
      workspace.yaml     paths (relative to the workspace) and provenance
      tools/SARAH/       private copy of SARAH (without Output/)
      tools/SPheno/      private copy of SPheno (without *.backup-* folders)
      tools/micromegas/  private copy of micrOMEGAs (optional; rebuilt in place)
      tools/MG5/         private copy of MadGraph5_aMC@NLO (optional)
      tools/Matchete/    private copy of Matchete (optional; loaded from there by 'eft')
      tools/DsixTools/   private copy of DsixTools, Mathematica version (optional; used by 'dsix')
      tools/HiggsTools/  copies of the HiggsBounds and HiggsSignals datasets (optional; HiggsTools itself is the
                         Python package of ``higgstools_python``, run and not copied)
      tools/Zprime/      private copy of Z'-explorer, compiled there (optional; used by 'zprime')
      tools/Sym2Int/     private copies of Sym2Int and GroupMath, folders Sym2Int/ and GroupMath/ (optional;
                         used by 'sym2int')
      models/            your YAML model files (suggested place)
      results/           reports, SARAH logs, SPheno inputs/spectra/logs
      exchange/          files exchanged between the user and the agents: what the user gives them to read (data,
                         a table of points, a draft) and what they make for the user (tables, CSV files, notes)

Work folders made before 28 Nov 2026 have ``modelos/`` and ``resultados/`` instead; they are still used when the
English folder does not exist (``models_dir``, ``results_dir``), and ``hepmate migrate`` renames them
(``hepmate/migrate.py``). ``layout:`` in ``workspace.yaml`` is the version of this layout.

Mathematica still writes its own configuration under ~/.Mathematica and ~/.Wolfram;
that is outside the control of this package.
"""
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml
from .i18n import t as tr

CONFIG = "workspace.yaml"
MODELS, RESULTS = "models", "results"
EXCHANGE = "exchange"     # files exchanged between the user and the agents (read and written by both)
LEGACY_FOLDERS = {MODELS: "modelos", RESULTS: "resultados"}   # names of work folders made before 28 Nov 2026
LAYOUT = 2              # version of the layout of a work folder (hepmate/migrate.py); 1 = before layout: existed


def _folder(root, kind):
    root = Path(root)
    new, old = root / kind, root / LEGACY_FOLDERS[kind]
    return old if not new.exists() and old.is_dir() else new


def models_dir(root):
    """``<root>/models``, or ``<root>/modelos`` in a work folder not yet migrated."""
    return _folder(root, MODELS)


def results_dir(root):
    """``<root>/results``, or ``<root>/resultados`` in a work folder not yet migrated."""
    return _folder(root, RESULTS)


def exchange_dir(root, create=False):
    """``<root>/exchange``: the folder where the user and the agents leave files for each other. ``create`` makes it
    when missing (work folders made before 8 Dec 2026 do not have it until ``init``, ``update`` or the assistant)."""
    d = Path(root) / EXCHANGE
    if create:
        d.mkdir(exist_ok=True)
    return d


@dataclass
class Workspace:
    root: Path
    sarah: Path                  # None: not configured (a work folder can exist without SARAH or SPheno)
    spheno: Path
    wolframscript: str
    micromegas: Path = None
    madgraph: Path = None
    matchete: Path = None
    dsixtools: Path = None
    flavio_python: str = None
    higgstools: Path = None      # tools/HiggsTools, with hbdataset/ and hsdataset/
    higgstools_python: str = None
    zprime: Path = None          # tools/Zprime, a compiled copy of Z'-explorer
    sym2int: Path = None         # tools/Sym2Int, with the folders Sym2Int/ and GroupMath/

    # result folders written by versions before the per-program renaming
    LEGACY_STEPS = {"matchete": "eft", "dsixtools": "dsix", "spheno_matchete": "spheno_eft"}

    @property
    def models_dir(self):
        return models_dir(self.root)

    @property
    def results_dir(self):
        return results_dir(self.root)

    @property
    def exchange_dir(self):
        return exchange_dir(self.root)

    def results(self, model_name, step):
        base = self.results_dir / model_name
        new = base / step
        old = self.LEGACY_STEPS.get(step)
        if old and not new.exists() and (base / old).exists():
            return base / old
        return new

    def contains(self, path):
        try:
            Path(path).resolve().relative_to(self.root)
            return True
        except ValueError:
            return False

    def require_inside(self, path, what):
        if not self.contains(path):
            raise PermissionError(
                tr("{0} ({1}) is outside the work folder {2}. In work-folder mode nothing is written outside it.", what, Path(path).resolve(), self.root))


def find_workspace(start=None):
    """Look for workspace.yaml in ``start`` (default: cwd) and its parents."""
    p = Path(start or Path.cwd()).resolve()
    for d in [p] + list(p.parents):
        cfg = d / CONFIG
        if cfg.is_file():
            return load_workspace(d)
    return None


def load_workspace(root):
    root = Path(root).resolve()
    d = yaml.safe_load((root / CONFIG).read_text(encoding="utf-8")) or {}
    return Workspace(root=root, sarah=(root / d["sarah"]).resolve() if d.get("sarah") else None,
                     spheno=(root / d["spheno"]).resolve() if d.get("spheno") else None,
                     wolframscript=str(d.get("wolframscript") or "wolframscript"),
                     micromegas=(root / d["micromegas"]).resolve() if d.get("micromegas") else None,
                     madgraph=(root / d["madgraph"]).resolve() if d.get("madgraph") else None,
                     matchete=(root / d["matchete"]).resolve() if d.get("matchete") else None,
                     dsixtools=(root / d["dsixtools"]).resolve() if d.get("dsixtools") else None,
                     flavio_python=str(d["flavio_python"]) if d.get("flavio_python") else None,
                     higgstools=(root / d["higgstools"]).resolve() if d.get("higgstools") else None,
                     higgstools_python=str(d["higgstools_python"]) if d.get("higgstools_python") else None,
                     zprime=(root / d["zprime"]).resolve() if d.get("zprime") else None,
                     sym2int=(root / d["sym2int"]).resolve() if d.get("sym2int") else None)


def old_name(path):
    """``<path>.old-<date-time>`` that does not exist yet (``-2``, ``-3``... if two copies are replaced within the
    same second)."""
    path = Path(path)
    base = path.with_name(f"{path.name}.old-{datetime.now():%Y%m%d-%H%M%S}")
    out, n = base, 2
    while out.exists():
        out, n = base.with_name(f"{base.name}-{n}"), n + 1
    return out


def _copy(src, dst, ignore, force):
    src = Path(src).resolve()
    if not src.is_dir():
        raise FileNotFoundError(tr("Folder {0} does not exist", src))
    old = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not deleted).", dst))
        old = old_name(dst)
        dst.rename(old)
    shutil.copytree(src, dst, symlinks=True, ignore=ignore)
    return old


def _read_cfg(root):
    cfg_file = Path(root) / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", Path(root).resolve(), CONFIG))
    return cfg_file, (yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {})


def _write_cfg(cfg_file, cfg):
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")


def create_workspace(root, wolframscript=None):
    """The folders of a work folder and a ``workspace.yaml`` without programs; an existing one is kept as it is
    (only ``wolframscript`` is updated if given). Returns True if the work folder was created now."""
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / "tools").mkdir(exist_ok=True)
    models_dir(root).mkdir(exist_ok=True)           # the old Spanish names are kept until 'hepmate migrate'
    results_dir(root).mkdir(exist_ok=True)
    exchange_dir(root, create=True)
    cfg_file = root / CONFIG
    if cfg_file.is_file():
        if wolframscript:
            cfg_file, cfg = _read_cfg(root)
            cfg["wolframscript"] = str(wolframscript)
            _write_cfg(cfg_file, cfg)
        return False
    if not wolframscript and not shutil.which("wolframscript"):
        # not on the PATH (on macOS it is inside Mathematica.app): the first one found in the usual places
        from .agent.firstrun import find_wolframscript
        found = find_wolframscript()
        wolframscript = str(found) if found else None
    _write_cfg(cfg_file, {"layout": LAYOUT,
                          "wolframscript": str(wolframscript) if wolframscript else "wolframscript",
                          "created": datetime.now().isoformat(timespec="seconds")})
    return True


def _add_copied(root, key, name, src, ignore, force):
    """Copy ``src`` to tools/<name> of an existing work folder and record it; the renamed old copy or None."""
    root = Path(root).expanduser().resolve()
    cfg_file, cfg = _read_cfg(root)
    old = _copy(src, root / "tools" / name, ignore, force)
    cfg[key] = f"tools/{name}"
    cfg.setdefault("copied_from", {})[key] = str(Path(src).expanduser().resolve())
    _write_cfg(cfg_file, cfg)
    return old


def add_sarah(root, src, force=False):
    """Add a private copy of SARAH (without Output/) to an existing work folder."""
    return _add_copied(root, "sarah", "SARAH", src, shutil.ignore_patterns("Output", "*.backup-*", "*.old-*"), force)


def add_spheno(root, src, force=False):
    """Add a private copy of SPheno to an existing work folder."""
    return _add_copied(root, "spheno", "SPheno", src, shutil.ignore_patterns("*.backup-*", "*.old-*"), force)


def init_workspace(root, sarah_src=None, spheno_src=None, wolframscript=None, force=False):
    """Create the work folder if needed and copy SARAH and/or SPheno into it (both optional: a work folder without
    programs is fine for the checks and for adding the programs later)."""
    root = Path(root).expanduser().resolve()
    created = create_workspace(root, wolframscript)
    report = {"root": str(root), "renamed": [], "created": created}
    for src, add in ((sarah_src, add_sarah), (spheno_src, add_spheno)):
        if src:
            old = add(root, src, force)
            if old:
                report["renamed"].append(str(old))
    return report


def add_micromegas(root, src, make="make", force=False):
    """Add a private, rebuilt copy of micrOMEGAs to an existing workspace (or repair the
    existing copy: it is not copied again unless ``force``)."""
    from .steps.micromegas import install_copy
    root = Path(root).resolve()
    cfg_file = root / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", root, CONFIG))
    rep = install_copy(src, root / "tools" / "micromegas", make=make, force=force)
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["micromegas"] = "tools/micromegas"
    cfg.setdefault("copied_from", {})["micromegas"] = str(Path(src).resolve())
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return rep


def add_zprime(root, src, make="make", force=False):
    """Add a private, compiled copy of Z'-explorer to an existing work folder (tools/Zprime). ``src`` is the clone of
    its repository or the folder ``Z'-explorer 2.0`` inside it."""
    from .steps.zprime import install_copy
    root = Path(root).expanduser().resolve()
    cfg_file, cfg = _read_cfg(root)
    rep = install_copy(src, root / "tools" / "Zprime", make=make, force=force)
    cfg["zprime"] = "tools/Zprime"
    cfg.setdefault("copied_from", {})["zprime"] = str(Path(src).expanduser().resolve())
    _write_cfg(cfg_file, cfg)
    return rep


def add_sym2int(root, src, force=False):
    """Add private copies of Sym2Int and GroupMath to an existing work folder (tools/Sym2Int/Sym2Int and
    tools/Sym2Int/GroupMath). ``src`` is the folder with Sym2Int.m; GroupMath is taken from next to it."""
    from .steps.sym2int import install_copy, find_parts
    root = Path(root).expanduser().resolve()
    cfg_file, cfg = _read_cfg(root)
    s2i, gm = find_parts(src)
    rep = install_copy(src, root / "tools" / "Sym2Int", force=force)
    cfg["sym2int"] = "tools/Sym2Int"
    cfg.setdefault("copied_from", {})["sym2int"] = str(s2i)
    cfg["copied_from"]["groupmath"] = str(gm)
    _write_cfg(cfg_file, cfg)
    return rep


def add_madgraph(root, src, force=False):
    """Add a private copy of MadGraph to an existing workspace."""
    from .steps.madgraph import install_copy
    root = Path(root).resolve()
    cfg_file = root / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", root, CONFIG))
    rep = install_copy(src, root / "tools" / "MG5", force=force)
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["madgraph"] = "tools/MG5"
    cfg.setdefault("copied_from", {})["madgraph"] = str(Path(src).resolve())
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return rep


def add_matchete(root, src, force=False):
    """Add a private copy of Matchete to an existing workspace."""
    from .steps.matchete import install_copy
    root = Path(root).resolve()
    cfg_file = root / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", root, CONFIG))
    rep = install_copy(src, root / "tools" / "Matchete", force=force)
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["matchete"] = "tools/Matchete"
    cfg.setdefault("copied_from", {})["matchete"] = str(Path(src).expanduser().resolve())
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return rep


def add_dsixtools(root, src, force=False):
    """Add a private copy of DsixTools (Mathematica version) to an existing workspace."""
    from .steps.dsixtools import install_copy
    root = Path(root).resolve()
    cfg_file = root / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", root, CONFIG))
    rep = install_copy(src, root / "tools" / "DsixTools", force=force)
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["dsixtools"] = "tools/DsixTools"
    cfg.setdefault("copied_from", {})["dsixtools"] = str(Path(src).expanduser().resolve())
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return rep


def set_flavio_python(root, python):
    """Record the Python interpreter that has flavio and wilson (it is run, not copied)."""
    root = Path(root).resolve()
    cfg_file = root / CONFIG
    if not cfg_file.is_file():
        raise FileNotFoundError(tr("{0} is not a work folder ({1} is missing)", root, CONFIG))
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    cfg["flavio_python"] = str(python)
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _git_tag(folder):
    """``git describe --tags`` of a clone (e.g. v1.7), or '' (also for a folder that is not a clone itself, so
    that the repository around it, if any, is never described instead)."""
    import subprocess
    if not (Path(folder) / ".git").exists():
        return ""
    try:
        p = subprocess.run(["git", "-C", str(folder), "describe", "--tags", "--always"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def higgstools_parts(src):
    """{"hbdataset", "hsdataset", "python"} found in a HiggsTools folder: the two datasets as subfolders
    (``hbdataset/``, ``hsdataset/``, also ``HBDataSet``/``HSDataSet`` or ``*-<version>``) and, if there is one, the
    Python of a virtual environment inside it (``venv/``, ``.venv/``, ``env/``). Missing parts are None."""
    src = Path(src).expanduser().resolve()
    out = {"hbdataset": None, "hsdataset": None, "python": None}
    if not src.is_dir():
        return out
    for d in sorted(src.iterdir()):
        low = d.name.lower()
        if d.is_dir() and low.startswith("hbdataset") and out["hbdataset"] is None:
            out["hbdataset"] = d
        elif d.is_dir() and low.startswith("hsdataset") and out["hsdataset"] is None:
            out["hsdataset"] = d
    for env in ("venv", ".venv", "env"):
        for exe in ("bin/python", "Scripts/python.exe"):
            if (src / env / exe).exists():
                out["python"] = str(src / env / exe)
                return out
    return out


def add_higgstools(root, src, python=None, force=False):
    """Copy the HiggsBounds and HiggsSignals datasets of ``src`` (a folder with ``hbdataset/`` and
    ``hsdataset/``) to tools/HiggsTools/ and record the Python that has HiggsTools (``python``, or the virtual
    environment inside ``src``; it is run, not copied). Returns {"dir", "python", "versions", "renamed"}."""
    root = Path(root).expanduser().resolve()
    cfg_file, cfg = _read_cfg(root)
    parts = higgstools_parts(src)
    missing = [k for k in ("hbdataset", "hsdataset") if parts[k] is None]
    if missing:
        raise FileNotFoundError(tr("{0} has no {1} folder (it needs hbdataset/ and hsdataset/)",
                                   Path(src).expanduser().resolve(), " / ".join(missing)))
    python = str(python) if python else parts["python"]
    if not python:
        raise FileNotFoundError(tr("no Python with HiggsTools in {0} (venv/): give it with --higgstools-python",
                                   Path(src).expanduser().resolve()))
    dst = root / "tools" / "HiggsTools"
    renamed = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not deleted).", dst))
        renamed = old_name(dst)
        dst.rename(renamed)
    dst.mkdir(parents=True)
    versions = {}
    given = higgstools_dataset_versions(Path(src).expanduser().resolve())     # written by `hepmate get higgstools`
    for key in ("hbdataset", "hsdataset"):
        versions[key] = _git_tag(parts[key]) or given.get(key, "")
        shutil.copytree(parts[key], dst / key, symlinks=True, ignore=shutil.ignore_patterns(".git", ".gitlab*"))
    (dst / "VERSIONS").write_text("".join(f"{k} {v}\n" for k, v in versions.items() if v), encoding="utf-8")
    cfg["higgstools"] = "tools/HiggsTools"
    cfg["higgstools_python"] = python
    cfg.setdefault("copied_from", {})["higgstools"] = str(Path(src).expanduser().resolve())
    _write_cfg(cfg_file, cfg)
    return {"dir": str(dst), "python": python, "versions": versions, "renamed": str(renamed) if renamed else None}


def higgstools_dataset_versions(folder):
    """{"hbdataset": tag, "hsdataset": tag} recorded in tools/HiggsTools/VERSIONS ({} if unknown)."""
    out = {}
    try:
        for line in (Path(folder) / "VERSIONS").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition(" ")
            if k and v:
                out[k] = v.strip()
    except OSError:
        pass
    return out
