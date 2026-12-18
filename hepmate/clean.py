"""Delete what HEPmate generated, never what it copied or what you wrote.

Per model ``N`` the generated things are:

  results/N/                      reports, summaries, per-step results; ``scan/``, ``fit/`` and ``profile/``
                                  are the expensive part and are kept by the light clean, and so is
                                  ``figures/`` (the plots: block of the YAML)
  tools/SARAH/Output/N            SARAH output (SPheno, UFO, CalcHEP code), when the model file is HEPmate's or the
                                  model was named by its YAML (a hand-made model of SARAH has no HEPmate model file)
  tools/SARAH/Models/N            model files written by ``hepmate sarah`` (only if they say so)
  tools/SPheno/N, bin/SPhenoN     SPheno module and binary, its build/run logs, its input and spectrum files
  tools/SPheno/lib, include       the library libSPhenoN.a and the .mod files of the model's Fortran modules
  tools/micromegas/N, N_w<k>      micrOMEGAs projects (only if created by hepmate; N_w<k>: workers of a parallel run)
  tools/MG5/models/N              UFO installed by hepmate (only if created by hepmate)

Not touched: workspace.yaml, models/, the copies of the programs themselves, folders without the HEPmate
marker. ``backups=True`` also removes the ``N.backup-*`` folders that HEPmate made when it replaced something.
Everything must resolve inside the work folder; symbolic links are removed, never followed.
"""
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .compat import is_generated, is_ours

KEEP_LIGHT = ("scan", "fit", "profile", "figures")


@dataclass
class Target:
    path: Path
    what: str                  # short label: results, sarah, spheno, ...
    model: str
    size: int = 0

    def as_dict(self, root):
        try:
            rel = self.path.relative_to(root).as_posix()
        except ValueError:
            rel = str(self.path)
        return {"path": rel, "what": self.what, "model": self.model, "bytes": self.size}


def _size(p):
    p = Path(p)
    if p.is_symlink() or p.is_file():
        try:
            return p.lstat().st_size
        except OSError:
            return 0
    n = 0
    for f in p.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                n += f.stat().st_size
        except OSError:
            pass
    return n


WORKER = re.compile(r"^(?P<model>.+)_w\d+$")         # micrOMEGAs project of a worker of a parallel run


def known_models(ws):
    """Models with something generated in the work folder: results, a SARAH output whose model file HEPmate wrote,
    folders with HEPmate's marker (the projects of the workers of a parallel run count as their model), and the
    SPheno library of a model whose module folder was already deleted, when HEPmate wrote its model file."""
    names = set()
    res = ws.results_dir
    if res.is_dir():
        names |= {d.name for d in res.iterdir() if d.is_dir()}
    if ws.sarah and (Path(ws.sarah) / "Output").is_dir():
        names |= {d.name for d in (Path(ws.sarah) / "Output").iterdir()
                  if d.is_dir() and _generated_model_file(Path(ws.sarah) / "Models" / d.name, d.name)}
    for base in (ws.spheno, ws.micromegas, ws.madgraph / "models" if ws.madgraph else None):
        if not base or not Path(base).is_dir():
            continue
        for d in Path(base).iterdir():
            if d.is_dir() and not d.name.startswith(".") and ".backup-" not in d.name and is_ours(d):
                m = WORKER.match(d.name) if base == ws.micromegas else None
                names.add(m.group("model") if m and not (res / d.name).is_dir() else d.name)
    if ws.spheno and ws.sarah and (Path(ws.spheno) / "lib").is_dir():
        for f in (Path(ws.spheno) / "lib").glob("libSPheno*.a"):
            n = f.name[len("libSPheno"):-2]
            if n and _generated_model_file(Path(ws.sarah) / "Models" / n, n):
                names.add(n)
    return sorted(names)


MODULE = re.compile(r"^\s*module\s+(?!procedure\b)(\w+)\s*(?:!.*)?$", re.I | re.M)


def _module_files(ws, n):
    """The .mod files that the build of model ``n`` put in SPheno's include/: from the module names in its sources
    (SPheno's copy, else SARAH's output). Fortran writes module names in lower case."""
    inc = Path(ws.spheno) / "include"
    if not inc.is_dir():
        return []
    srcs = [Path(ws.spheno) / n]
    if ws.sarah:
        srcs.append(Path(ws.sarah) / "Output" / n / "EWSB" / "SPheno")
    mods = set()
    for d in srcs:
        if d.is_dir():
            for f in list(d.glob("*.f90")) + list(d.glob("*.F90")):
                try:
                    mods |= {m.lower() for m in MODULE.findall(f.read_text(encoding="utf-8", errors="replace"))}
                except OSError:
                    pass
            if mods:
                break
    return sorted(inc / f"{m}.mod" for m in mods if (inc / f"{m}.mod").is_file())


def _generated_model_file(folder, name):
    f = Path(folder) / f"{name}.m"
    try:
        return f.is_file() and is_generated(f.read_text(encoding="utf-8", errors="replace")[:2000])
    except OSError:
        return False


def targets(ws, names, full=False, backups=False, explicit=False):
    """What to delete for the models ``names``. ``explicit``: the names come from YAML files (``hepmate clean
    model.yaml``), so their SARAH output is HEPmate's even without its model file."""
    out = []

    def add(path, what, name):
        p = Path(path)
        if p.is_symlink() or p.exists():
            out.append(Target(p, what, name, _size(p)))

    for n in names:
        rdir = ws.results_dir / n
        if rdir.is_dir():
            if full:
                add(rdir, "results", n)
            else:
                for e in sorted(rdir.iterdir()):
                    if e.name not in KEEP_LIGHT:
                        add(e, "results", n)
        generated = bool(ws.sarah) and _generated_model_file(Path(ws.sarah) / "Models" / n, n)
        if ws.spheno:
            sp = Path(ws.spheno)
            if ((sp / n).is_dir() and is_ours(sp / n)) or (not (sp / n).exists() and generated):
                for f in _module_files(ws, n):          # read before the sources go
                    add(f, "spheno", n)
                add(sp / n, "spheno", n)
                add(sp / "bin" / f"SPheno{n}", "spheno", n)
                add(sp / "lib" / f"libSPheno{n}.a", "spheno", n)
                add(sp / f"build_{n}.log", "spheno", n)
                for f in (f"SPheno.spc.{n}", f"SPheno.spc.{n}_noLE", f"LesHouches.in.{n}", f"LesHouches.in.{n}_noLE"):
                    add(sp / f, "spheno", n)
                for lg in sorted(sp.glob(f"run_{n}*.log")):
                    add(lg, "spheno", n)
        if ws.sarah:
            if generated or explicit:
                add(Path(ws.sarah) / "Output" / n, "sarah", n)
            if generated:
                add(Path(ws.sarah) / "Models" / n, "sarah-model", n)
        if ws.micromegas and Path(ws.micromegas).is_dir():
            mo = Path(ws.micromegas)
            for d in [mo / n] + sorted(d for d in mo.glob(f"{n}_w*") if WORKER.match(d.name)
                                       and WORKER.match(d.name).group("model") == n):
                if d.is_dir() and is_ours(d):
                    add(d, "micromegas", n)
        mg = Path(ws.madgraph) / "models" if ws.madgraph else None
        if mg and (mg / n).is_dir() and is_ours(mg / n):
            add(mg / n, "madgraph", n)
        if backups:
            for base in (ws.sarah and Path(ws.sarah) / "Models", ws.spheno, ws.micromegas,
                         ws.madgraph and Path(ws.madgraph) / "models"):
                if base and Path(base).is_dir():
                    for b in sorted(Path(base).glob(f"{n}.backup-*")):
                        add(b, "backup", n)
    seen, uniq = set(), []
    for tg in out:                       # a folder listed twice (results inside results) is deleted once
        if tg.path not in seen:
            seen.add(tg.path)
            uniq.append(tg)
    return uniq


def inside(ws, path):
    """True if the path (not following a final symlink) lies inside the work folder."""
    p = Path(path)
    return ws.contains(p.parent) if p.is_symlink() else ws.contains(p)


def delete(ws, tgs):
    """Remove the targets; returns (deleted, refused, errors)."""
    done, refused, errors = [], [], []
    for tg in tgs:
        if not inside(ws, tg.path):
            refused.append(tg)
            continue
        try:
            if tg.path.is_symlink() or tg.path.is_file():
                tg.path.unlink()
            else:
                shutil.rmtree(tg.path)
            done.append(tg)
        except OSError as e:
            errors.append((tg, str(e)))
    return done, refused, errors
