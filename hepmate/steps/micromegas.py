"""micrOMEGAs from SARAH's CalcHEP output and an SPheno spectrum.

Workflow (as with SARAH's MakeCHep and its CalcOmega drivers):
  1. ``MakeCHep[]`` writes <SARAH>/Output/<Model>/EWSB/CHep/: the CalcHEP model files
     (prtcls1.mdl, vars1.mdl, func1.mdl, lgrng1.mdl, extlib1.mdl) and the drivers
     CalcOmega*.cpp. func1.mdl reads the spectrum with slhaRead("SPheno.spc.<Model>").
  2. A micrOMEGAs project (``./newProject <Model>`` in the micrOMEGAs folder) receives the
     model files in work/models/, the drivers and the spectrum in its main folder.
  3. ``make main=<driver>.cpp`` and ``./<driver>`` in the project folder.

In workspace mode micrOMEGAs is a private copy in <workspace>/tools/micromegas, so the
project and everything micrOMEGAs compiles at run time stay inside the workspace.

Not tested against a real micrOMEGAs in the development environment (the runner is
tested with a fake one): check the logs on the first real run.
"""
import hashlib
import os
import re
import shutil
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from ..compat import MARKER, is_ours, read_model_hash, MODEL_HASH
from ..i18n import t as tr
MODEL_FILES = ("prtcls1.mdl", "vars1.mdl", "func1.mdl", "lgrng1.mdl")
# SARAH does not write extlib1.mdl: the (empty) one of the newProject template is kept,
# unless CHep/ has its own
OPTIONAL_FILES = ("extlib1.mdl",)
EMPTY_EXTLIB = ("Empty Model\nLibraries\nExternal libraries  and citation"
                "                                      <|\n" + "=" * 72 + "\n")


def chep_dir(sarah_dir, model_name):
    return Path(sarah_dir) / "Output" / model_name / "EWSB" / "CHep"


def major_version(version):
    m = re.match(r"\s*(\d+)", str(version or ""))
    return int(m.group(1)) if m else None


def driver_too_old(driver, version):
    """True when SARAH's program ``driver`` is written for an older micrOMEGAs than ``version``: SARAH 4.15.1 writes
    ``..._MOv5.cpp`` only, which does not compile with micrOMEGAs 7.1 (``cutRecoilResult``; seen on 29 Nov 2026)."""
    m = re.search(r"MOv(\d+)", driver or "")
    major = major_version(version)
    return bool(m and major and int(m.group(1)) < major and major >= 6)


def default_driver(mo_dir, chep, version=None):
    """The CalcOmega driver that matches the micrOMEGAs version (5.x -> ...MOv5.cpp); ``version`` as reported by
    ``doctor`` (the copy in ``tools/`` has no version in its name), else read from the folder's name."""
    major = major_version(version)
    if major is None:
        m = re.search(r"(\d+)\.(\d+)", Path(mo_dir).resolve().name)
        major = int(m.group(1)) if m else 5
    cands = sorted(p.name for p in Path(chep).glob("CalcOmega*.cpp"))
    for pref in ([f"CalcOmega_with_DDetection_MOv{major}.cpp", f"CalcOmega_MOv{major}.cpp"] +
                 [c for c in cands if "DDetection" in c] + cands):
        if pref in cands:
            return pref
    return None


def spectrum_name(chep):
    """File name that func1.mdl passes to slhaRead (e.g. 'SPheno.spc.ScotogenicHM')."""
    f = Path(chep) / "func1.mdl"
    if f.exists():
        m = re.search(r'slhaRead\(\s*"([^"]+)"', f.read_text(encoding="utf-8", errors="replace"))
        if m:
            return m.group(1)
    return None


def duplicate_names(chep):
    """Names defined more than once in vars1.mdl + func1.mdl (CalcHEP stops on them)."""
    seen, dup = set(), []
    for f in ("vars1.mdl", "func1.mdl"):
        path = Path(chep) / f
        if not path.exists():
            continue
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
            if "|" not in ln:
                continue
            name = ln.split("|", 1)[0].strip()
            if not name or name == "Name" or name.startswith(("%", "=")):
                continue
            if name in seen and name not in dup:
                dup.append(name)
            seen.add(name)
    return dup


# SARAH's CalcHEP model writes the Yukawa couplings of c, b and t with the running masses McEff(Q), MbEff(Q),
# MtEff(Q) of micrOMEGAs, but gives the quarks themselves the masses of the spectrum (slhaVal("MASS",...)).
# micrOMEGAs sets Q = 2 M_DM for the direct detection and divides each quark amplitude by the mass of the quark in
# the model, so the c, b and t (gluon) parts of sigma_SI came out multiplied by m_q(Q)/m_q: 0.33, 0.59 and 0.86 at
# M_DM = 1 TeV, sigma_SI about 1.8 times too small for a Higgs portal (found in a run of the paper's singlet example,
# 15 Dec 2026). micrOMEGAs' own models give the quarks the same McEff(Q), MbEff(Q), MtEff(Q) as their couplings
# (MtEff is the pole mass for Q < 2 m_t, so the thresholds do not move): HEPmate does the same.
EFF_MASS = {4: "McEff", 5: "MbEff", 6: "MtEff"}
EFF_NAME = {4: "McQeff", 5: "MbQeff", 6: "MtQeff"}       # at most 6 characters, as SARAH's names


def _rows(text):
    """(index, fields) of the table rows of a CalcHEP .mdl file (after its 3 header lines)."""
    out = []
    for i, ln in enumerate(text.splitlines(keepends=True)):
        if i < 3 or "|" not in ln:
            continue
        out.append((i, ln.split("|")))
    return out


def align_quark_masses(prtcls, func, defined=()):
    """Give c, b and t the running masses that their Yukawa couplings use (see EFF_MASS). ``prtcls`` and ``func``:
    texts of prtcls1.mdl and func1.mdl; ``defined``: names already defined (vars1.mdl). Returns (prtcls, func,
    fixed) with fixed = [(pdg, old mass name, new name)]; nothing changes for a model whose couplings do not use
    McEff(Q), MbEff(Q), MtEff(Q) (e.g. Yukawa couplings read from the spectrum)."""
    flines = func.splitlines(keepends=True)
    names = set(defined) | {f[1][0].strip() for f in _rows(func)}
    qcd = next(((i, f[0].strip()) for i, f in _rows(func) if "initQCD" in f[1]), None)
    if qcd is None:
        return prtcls, func, []
    plines = prtcls.splitlines(keepends=True)
    fixed, extra = [], []
    for i, f in _rows(prtcls):
        if len(f) < 6:
            continue
        try:
            pdg = int(f[3].strip())
        except ValueError:
            continue
        mass = f[5].strip()
        eff, new = EFF_MASS.get(pdg), EFF_NAME.get(pdg)
        if not eff or not mass or mass == "0" or f"{eff}(Q)" not in func or new in names:
            continue
        f[5] = new.ljust(len(f[5])) if len(new) <= len(f[5]) else new
        plines[i] = "|".join(f)
        extra.append(f"{new:<15}|{eff}(Q)*one({qcd[1]}) \n")
        names.add(new)
        fixed.append((pdg, mass, new))
    if not fixed:
        return prtcls, func, []
    flines[qcd[0] + 1:qcd[0] + 1] = extra
    return "".join(plines), "".join(flines), fixed


# SARAH's drivers switch off the annihilation into one virtual W or Z (VZdecay = VWdecay = 0), which micrOMEGAs'
# own programs keep on: below the WW threshold, and on the Higgs resonance (M_DM ~ m_h/2, where h* -> WW* is about a
# fifth of the width), Omega h^2 came out too large. HEPmate switches them on (15 Dec 2026).
_VV_OFF = re.compile(r"VZdecay\s*=\s*0\s*;\s*VWdecay\s*=\s*0\s*;")


def enable_virtual_vv(text):
    """The driver with VZdecay = VWdecay = 1, and whether it changed."""
    new, n = _VV_OFF.subn("VZdecay=1; VWdecay=1;", text)
    return new, bool(n)


# Limits on sigma_SI that micrOMEGAs carries as functions of the dark-matter mass (90 % C.L., per nucleon, cm^2; all
# on xenon). HEPmate compares the model with those that the installed micrOMEGAs declares (include/micromegas.h), so
# that a verdict comes from the program and not from a search: micrOMEGAs 5.3.41 has the three below. Its LZ curve is
# that of LZ's first release (minimum 5.9e-48 cm^2 at 30 GeV), which LZ later revised to weaker limits; newer searches
# are not in it (15 Dec 2026).
DD_LIMITS = {"LZ5T": "LZ 2022 (first release)", "PandaX4T": "PandaX-4T 2021", "XENON1T_90": "XENON1T 2018"}
DD_MARK = "/* HEPmate: direct-detection limits of micrOMEGAs */"


def dd_limit_functions(mo_dir):
    """The functions of DD_LIMITS that the micrOMEGAs in ``mo_dir`` declares."""
    h = Path(mo_dir) / "include" / "micromegas.h"
    text = h.read_text(encoding="utf-8", errors="replace") if h.is_file() else ""
    return [f for f in DD_LIMITS if re.search(r"\b" + f + r"\s*\(\s*double", text)]


def add_dd_limits(text, functions):
    """The driver with a block that prints sigma_SI on xenon and the limits ``functions`` at the dark-matter mass
    (before it closes its files), and whether it changed. sigma_SI on xenon: the amplitudes on protons and neutrons
    weighted with Z = 54, A - Z = 77 (A = 131), with the normalisation of SARAH's driver."""
    if not functions or DD_MARK in text:
        return text, False
    m = re.search(r"\n[ \t]*fclose\(channels\);", text)
    if not m:
        return text, False
    block = ["", DD_MARK,
             "{ double hA0p[2],hA5p[2],hA0n[2],hA5n[2], hmN=0.939;",
             "  nucleonAmplitudes(CDM1,hA0p,hA5p,hA0n,hA5n);",
             "  double hSC=4/M_PI*3.8937966E8*pow(hmN*Mcdm/(hmN+Mcdm),2.)*1E-36;",
             "  double hXe=hSC*pow((54*hA0p[0]+77*hA0n[0])/131.,2.);",
             '  printf("\\nHEPmate direct detection, mass %.6E sigma_SI_Xe %.6E cm2\\n",Mcdm,hXe);']
    block += [f'  printf("HEPmate limit {f} %.6E\\n",{f}(Mcdm));' for f in functions]
    block += ["}", ""]
    return text[:m.start()] + "\n".join(block) + text[m.start():], True


def dd_verdict(res):
    """{"sigma_SI_Xe_cm2", "limits": [{"name", "label", "limit_cm2", "ratio", "excluded"}]} from parse_output, or None."""
    d = res.get("dd")
    if not d:
        return None
    rows = []
    for f, lim in d["limits"]:
        ok = lim == lim and lim > 0                       # NaN: outside the mass range of the curve
        r = d["sigma"] / lim if ok else None
        rows.append({"name": f, "label": DD_LIMITS.get(f, f), "limit_cm2": lim if ok else None,
                     "ratio": r, "excluded": None if r is None else r > 1})
    return {"mass": d["mass"], "sigma_SI_Xe_cm2": d["sigma"], "limits": rows,
            "note": "90 % C.L. limits carried by micrOMEGAs; the candidate is taken as all the local dark matter "
                    "(0.3 GeV/cm3 in micrOMEGAs); newer searches are not included"}


def _hash(files):
    h = hashlib.sha1()
    for f in files:
        h.update(Path(f).read_bytes())
    return h.hexdigest()


def setup_project(mo_dir, model_name, sarah_dir, force=False, timeout=600, project=None):
    """Create (if needed) the micrOMEGAs project and install SARAH's CalcHEP model in it. ``project`` is the name of
    the project folder (def.: the model name; the workers of a parallel scan have one each, ``<model>_w<k>``, so
    that the processes micrOMEGAs compiles while it runs are never written by two runs at once).

    Returns {'project', 'created', 'backup', 'model_changed', 'chep', 'drivers', 'fixes'} (fixes: HEPmate's changes to SARAH's files, see align_quark_masses and enable_virtual_vv).
    """
    mo_dir, chep = Path(mo_dir), chep_dir(sarah_dir, model_name)
    if not all((chep / f).exists() for f in MODEL_FILES):
        raise FileNotFoundError(tr("{0} has no CalcHEP files: first run 'hepmate sarah <model>.yaml --run calchep'", chep))
    dup = duplicate_names(chep)
    if dup:
        raise RuntimeError(tr("The SARAH CalcHEP files define several times: {0}. SARAH truncates names to 6 characters: regenerate the model with this version of hepmate ('hepmate sarah <model>.yaml --run calchep').", ', '.join(dup)))
    proj = mo_dir / (project or model_name)
    created, backup = False, None
    if proj.exists() and not is_ours(proj):
        if not force:
            raise FileExistsError(tr("{0} already exists and was not created by hepmate (a project of yours?). Use another sarah.model_name or --force (a backup will be made).", proj))
        backup = proj.with_name(f"{proj.name}.backup-{datetime.now():%Y%m%d-%H%M%S}")
        proj.rename(backup)
    if not proj.exists():
        script = mo_dir / "newProject"
        if not script.exists():
            raise FileNotFoundError(tr("Cannot find {0}: is {1} a micrOMEGAs installation?", script, mo_dir))
        # micrOMEGAs' newProject is a Bourne-shell script without a #! line: run it with sh
        p = subprocess.run(["sh", "./newProject", proj.name], cwd=mo_dir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL)
        if not proj.is_dir():
            raise RuntimeError(tr("newProject did not create {0}:\n{1}\n{2}", proj, p.stdout[-1500:], p.stderr[-1500:]))
        (proj / MARKER).write_text("project created by hepmate\n", encoding="utf-8")
        created = True
    models = proj / "work" / "models"
    models.mkdir(parents=True, exist_ok=True)
    present = [f for f in MODEL_FILES + OPTIONAL_FILES if (chep / f).exists()]
    texts = {f: (chep / f).read_text(encoding="utf-8", errors="replace") for f in present}
    defined = {f[1][0].strip() for f in _rows(texts.get("vars1.mdl", ""))}
    texts["prtcls1.mdl"], texts["func1.mdl"], quarks = align_quark_masses(texts["prtcls1.mdl"], texts["func1.mdl"],
                                                                          defined)
    h = hashlib.sha1()
    for f in present:                            # the hash of the model as installed (with HEPmate's changes)
        h.update(texts[f].encode("utf-8"))
    new = h.hexdigest()
    stamp = proj / MODEL_HASH
    changed = read_model_hash(proj) != new
    for f in models.glob("*.mdl"):
        if f.name not in OPTIONAL_FILES:
            f.unlink()
    for f in present:
        (models / f).write_text(texts[f], encoding="utf-8")
    for f in OPTIONAL_FILES:
        if not (models / f).exists():
            (models / f).write_text(EMPTY_EXTLIB, encoding="utf-8")
    drivers, vv, dd = [], False, False
    dd_funcs = dd_limit_functions(mo_dir)
    for f in chep.glob("CalcOmega*.cpp"):
        text, on = enable_virtual_vv(f.read_text(encoding="utf-8", errors="replace"))
        vv = vv or on
        text, on = add_dd_limits(text, dd_funcs)
        dd = dd or on
        for d in (proj / f.name, models / f.name):
            d.write_text(text, encoding="utf-8")
        drivers.append(f.name)
    fixes = []
    if quarks:
        fixes.append("masses of " + ", ".join(f"{q[1]} -> {q[2]}" for q in quarks) +
                     " (as their Yukawa couplings, as in micrOMEGAs' own models)")
    if vv:
        fixes.append("VZdecay = VWdecay = 1 (annihilation into W*W and Z*Z)")
    if dd:
        fixes.append("direct-detection limits of micrOMEGAs printed by the drivers: " + ", ".join(dd_funcs))
    if changed:                                  # processes compiled for the old model are stale
        for sub in ("so_generated", "results"):
            d = proj / "work" / sub
            if d.is_dir():
                for x in d.iterdir():
                    if x.is_file():
                        x.unlink()
        stamp.write_text(new + "\n", encoding="utf-8")
    return {"project": str(proj), "created": created, "backup": str(backup) if backup else None,
            "model_changed": changed, "chep": str(chep), "drivers": sorted(drivers), "fixes": fixes}


def install_spectrum(project, chep, spc, model_name):
    """Copy the SPheno spectrum to the project under the name func1.mdl reads."""
    name = spectrum_name(chep) or f"SPheno.spc.{model_name}"
    dst = Path(project) / name
    shutil.copy2(spc, dst)
    return dst


def build(project, driver, make="make", timeout=3600):
    t0 = time.monotonic()
    try:
        p = subprocess.run([make, f"main={driver}"], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise RuntimeError(tr("'{0}' not found", make))
    log = Path(project) / f"build_{Path(driver).stem}.log"
    log.write_text(p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else ""), encoding="utf-8")
    exe = Path(project) / Path(driver).stem
    errors = [ln.strip() for ln in (p.stdout + "\n" + p.stderr).splitlines()
              if re.search(r"\berror\b", ln, re.IGNORECASE)][:12]
    return {"returncode": p.returncode, "exe": str(exe), "built": exe.exists() and p.returncode == 0,
            "log": str(log), "seconds": round(time.monotonic() - t0), "errors": errors}


def run(project, exe, timeout=3600):
    t0 = time.monotonic()
    cmd = [str(Path(exe).resolve())]
    if shutil.which("stdbuf"):        # line-buffered stdout: nothing is lost if the program crashes
        cmd = ["stdbuf", "-oL", "-eL"] + cmd
    p = subprocess.run(cmd, cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, stdin=subprocess.DEVNULL)
    out = Path(project) / "output.dat"
    out.write_text(p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else ""), encoding="utf-8")
    res = parse_output(p.stdout)
    res.update({"returncode": p.returncode, "output": str(out), "seconds": round(time.monotonic() - t0),
                "files": [str(Path(project) / f) for f in ("omg.out", "channels.out")
                          if (Path(project) / f).exists()],
                "tail": [ln.strip() for ln in (p.stdout + "\n" + p.stderr).splitlines() if ln.strip()][-8:]})
    res["ok"] = p.returncode == 0 and res["omega"] is not None
    res["signal"] = None
    if p.returncode < 0:
        try:
            res["signal"] = signal.Signals(-p.returncode).name
        except ValueError:
            res["signal"] = f"signal {-p.returncode}"
    elif p.returncode > 128:            # killed signal reported by a shell wrapper
        try:
            res["signal"] = signal.Signals(p.returncode - 128).name
        except ValueError:
            pass
    return res


_NUM = r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?"


def parse_output(text):
    """Relic density, odd-sector masses, channels and direct-detection numbers from the
    standard output of SARAH's CalcOmega drivers (micrOMEGAs printouts)."""
    res = {"omega": None, "xf": None, "odd_masses": {}, "channels": [], "sigma": {}, "events": {}}
    m = re.search(r"Xf\s*=\s*(" + _NUM + r")\s+Omega\s*h\^2\s*=\s*(" + _NUM + ")", text)
    if m:
        res["xf"], res["omega"] = float(m.group(1)), float(m.group(2))
    for name, mass in re.findall(r"(\S+)\s*:\s*M\w*\s*=\s*(" + _NUM + ")", text):
        res["odd_masses"][name] = float(mass)
    for pct, ini, fin in re.findall(r"^\s*(\d+(?:\.\d+)?)%\s+(.+?)\s*->\s*(.+?)\s*$", text, re.M):
        res["channels"].append((float(pct), ini.split(), fin.split()))
    blk = text.split("cross sections[pb]", 1)
    if len(blk) == 2:
        for nuc in ("proton", "neutron"):
            m = re.search(nuc + r"\s+SI\s+(" + _NUM + r")\s+SD\s+(" + _NUM + ")", blk[1])
            if m:
                res["sigma"][nuc] = {"SI": float(m.group(1)), "SD": float(m.group(2))}
    for nuc, n in re.findall(r"^\s*(\w+):\s*Total number of events\s*=\s*(" + _NUM + ")", text, re.M):
        res["events"][nuc] = float(n)
    # no "name: M=" in this line: the masses of the odd sector are read with that pattern (15 Dec 2026: the dark
    # matter came out as "detection")
    m = re.search(r"HEPmate direct detection, mass (" + _NUM + r") sigma_SI_Xe (" + _NUM + ")", text)
    if m:
        lims = []
        for f, v in re.findall(r"^HEPmate limit (\w+) (\S+)", text, re.M):
            try:
                lims.append((f, float(v)))
            except ValueError:
                lims.append((f, float("nan")))
        res["dd"] = {"mass": float(m.group(1)), "sigma": float(m.group(2)), "limits": lims}
    if res["odd_masses"]:
        res["cdm"] = min(res["odd_masses"].items(), key=lambda kv: abs(kv[1]))
    return res


# ----------------------------------------------------------------------------
# Private copy in the workspace
# ----------------------------------------------------------------------------
def install_copy(src, dst, make="make", force=False, timeout=7200):
    """Copy micrOMEGAs to ``dst`` and make the copy independent of the original.

    micrOMEGAs records its own location when it is compiled (core libraries, and work/path.c,
    libraries and run-time processes of every compiled project). If ``dst`` already exists
    (and ``force`` is not given) the copy is not redone, only repaired: see ``repair_copy``.
    """
    src, dst = Path(src).resolve(), Path(dst)
    if not (src / "newProject").exists():
        raise FileNotFoundError(tr("{0} does not look like a micrOMEGAs installation (newProject is missing)", src))
    old, repaired = None, False
    if dst.exists() and force:
        from ..workspace import old_name
        old = old_name(dst)
        dst.rename(old)
    if dst.exists():
        if not (dst / "newProject").exists():
            raise FileExistsError(tr("{0} exists and is not a micrOMEGAs copy", dst))
        repaired = True
    else:
        shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("*.backup-*", "*.old-*"))
    rep = repair_copy(dst, src, make, timeout)
    rep.update({"renamed": str(old) if old else None, "repaired": repaired})
    return rep


def is_project(d):
    """A micrOMEGAs project (made by newProject, or a model shipped with micrOMEGAs)."""
    mk = Path(d) / "Makefile"
    try:
        return mk.is_file() and "modelMakefile" in mk.read_text(errors="replace", encoding="utf-8") and \
            (Path(d) / "work").is_dir()
    except OSError:
        return False


def _is_elf(f):
    try:
        with open(f, "rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def _is_text(data):
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def clean_project(proj):
    """Remove what micrOMEGAs builds inside a project (it is rebuilt on the next make/run):
    work/path.c, objects and libraries in work/ and lib/, run-time processes and executables."""
    proj, removed = Path(proj), []
    cands = [proj / "work" / "path.c"]
    for sub in ("work", "lib"):
        d = proj / sub
        if d.is_dir():
            cands += [f for f in d.iterdir() if f.suffix in (".a", ".o", ".so")]
    for sub in ("work/so_generated", "work/results"):
        d = proj / sub
        if d.is_dir():
            cands += [f for f in d.iterdir() if f.is_file()]
    cands += [f for f in proj.iterdir() if f.is_file() and _is_elf(f)]
    for f in cands:
        if f.is_file() and not f.is_symlink():
            f.unlink()
            removed.append(str(f))
    return removed


def _is_binary_product(f):
    return f.suffix in (".a", ".so", ".o") or _is_elf(f)


def previous_locations(dst, src):
    """Locations the copy (or the original) was compiled at: ``src`` and any other root recorded in
    include/microPath.h or CalcHEP_src/FlagsForSh (a copy that was moved keeps the path of its old folder)."""
    dst, found = Path(dst).resolve(), [Path(src).resolve()]
    for rel, pat in (("include/microPath.h", r'micrO\s+"([^"]+)"'),
                     ("CalcHEP_src/FlagsForSh", r"CALCHEP=(\S+?)/CalcHEP_src")):
        f = dst / rel
        try:
            m = re.search(pat, f.read_text(errors="replace", encoding="utf-8"))
        except OSError:
            m = None
        if m:
            q = Path(m.group(1).strip("'\""))
            if q.is_absolute() and q.resolve() != dst and q not in found:
                found.append(q)
    return found


def x11_missing(dst):
    """True if the copy was configured without X11 (empty LX11 in CalcHEP_src/FlagsForMake): linking fails
    with undefined X11 symbols until libx11-dev is installed and LX11 is set."""
    f = Path(dst) / "CalcHEP_src" / "FlagsForMake"
    try:
        text = f.read_text(errors="replace", encoding="utf-8")
    except OSError:
        return False
    m = re.search(r"^LX11\s*=(.*)$", text, re.M)
    return bool(m) and not m.group(1).strip()


X11_DIRS = ("/usr/include/X11", "/usr/X11/include/X11", "/opt/X11/include/X11", "/usr/local/include/X11",
            "/opt/homebrew/include/X11")


def x11_headers():
    """The folder with the X11 headers (Xlib.h), or None."""
    for d in X11_DIRS:
        if (Path(d) / "Xlib.h").is_file():
            return d
    return None


def fix_x11_flags(dst, hdir=None):
    """Set ``LX11 = -lX11`` and ``HX11 = -I<hdir>`` where the copy has them empty, if the X11 headers are installed.

    CalcHEP's ``getFlags`` writes ``FlagsForMake`` again on every ``make``, starting from the values in ``FlagsForSh``,
    and leaves LX11 empty when its test link fails with the value it starts from. A ``FlagsForSh`` written once
    without X11 (before libx11-dev was installed) therefore keeps it empty for good, and setting only
    ``FlagsForMake`` by hand is undone by the next ``make`` (seen on 6 Dec 2026 with the user's micrOMEGAs 5.3.41:
    undefined ``XAllocColor``... at the link of a project; fixed by setting both files). Returns the files changed."""
    hdir = hdir or x11_headers()
    if not hdir:
        return []
    changed = []
    cdir = Path(dst) / "CalcHEP_src"
    sh = cdir / "FlagsForSh"
    try:
        text = sh.read_text(errors="replace", encoding="utf-8")
    except OSError:
        text = None
    if text is not None:
        m = re.search(r"^LX11=(.*)$", text, re.M)
        if m and not m.group(1).strip().strip("\"'"):
            text = re.sub(r"^LX11=.*$", 'LX11="-lX11"', text, flags=re.M)
            text = re.sub(r"^HX11=.*$", f'HX11="-I{hdir}"', text, flags=re.M)
            sh.write_text(text, encoding="utf-8")
            changed.append("CalcHEP_src/FlagsForSh")
    if x11_missing(dst):
        mk = cdir / "FlagsForMake"
        text = mk.read_text(errors="replace", encoding="utf-8")
        text = re.sub(r"^LX11\s*=.*$", "LX11 = -lX11", text, flags=re.M)
        text = re.sub(r"^HX11\s*=.*$", f"HX11 = -I{hdir}", text, flags=re.M)
        mk.write_text(text, encoding="utf-8")
        changed.append("CalcHEP_src/FlagsForMake")
    return changed


def remove_work_link(dst):
    """Remove the symbolic link ``CalcHEP_src/work/bin``: CalcHEP's ``setPath`` makes it with a plain ``ln -s``,
    which fails when it exists (in a copy, or at the second ``make``), and ``make`` then ends with an error although
    everything was built (seen on 6 Dec 2026). ``setPath`` makes it again. True if it was removed."""
    link = Path(dst) / "CalcHEP_src" / "work" / "bin"
    if link.is_symlink():
        link.unlink()
        return True
    return False


S_CALCHEP = Path("CalcHEP_src") / "bin" / "s_calchep"
# GCC 14 makes some old C constructs errors (incompatible pointer types, implicit declarations, int conversions) and
# GCC 15 compiles C23 by default (bool keyword, f() meaning f(void)); CalcHEP 3.x in micrOMEGAs 5.3.41 has both
# (beta test, 7 Dec 2026, GCC 15.2: char* alias[10][10] used as strings in dynamic_cs.c, and callbacks of type
# double(double, sVarW*) passed as double(double, void*) in kin4.c). -std=gnu17 keeps the old C, -fpermissive (C, GCC 14+)
# turns those errors back into warnings. The warnings point at real type errors of CalcHEP, which are not fixed.
OLD_C_FLAGS = ("-std=gnu17", "-fpermissive")


def core_problem(mo_dir):
    """Why the micrOMEGAs copy cannot build a project (None if it can): CalcHEP's ``s_calchep``, which every
    project calls (``VandP.c``), must exist and be executable. Its absence means that the build of the core failed
    even if ``make`` returned 0."""
    f = Path(mo_dir) / S_CALCHEP
    if not f.is_file():
        return tr("CalcHEP is not compiled ({0} is missing): the build of the micrOMEGAs core failed", S_CALCHEP.as_posix())
    if not os.access(f, os.X_OK):
        return tr("{0} is not executable", S_CALCHEP.as_posix())
    return None


def gcc_major(cc="gcc"):
    """Major version of GCC (the C compiler CalcHEP uses on Linux), or None for clang or no compiler."""
    exe = shutil.which(cc)
    if not exe:
        return None
    try:
        p = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    first = (p.stdout or "").splitlines()[:1]
    if not first or "clang" in first[0].lower() or not re.search(r"gcc|GCC", first[0]):
        return None
    m = re.search(r"(\d+)\.\d+(?:\.\d+)?\s*(?:\d{8})?\s*$", first[0]) or re.search(r"\s(\d+)\.\d+", first[0])
    return int(m.group(1)) if m else None


def add_old_c_flags(dst):
    """Add OLD_C_FLAGS to CFLAGS in CalcHEP's FlagsForSh (from which getFlags writes FlagsForMake at every make) and
    in FlagsForMake. Returns the files changed (none if the flags are already there or the files are missing)."""
    changed = []
    cdir = Path(dst) / "CalcHEP_src"
    for name, pat in (("FlagsForSh", r'^(CFLAGS=)(["\']?)(.*?)(\2)\s*$'), ("FlagsForMake", r"^(CFLAGS\s*=\s*)()(.*?)()\s*$")):
        f = cdir / name
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(pat, text, re.M)
        if not m or all(x in m.group(3).split() for x in OLD_C_FLAGS):
            continue
        flags = " ".join([m.group(3).strip()] + [x for x in OLD_C_FLAGS if x not in m.group(3).split()]).strip()
        text = text[:m.start()] + f"{m.group(1)}{m.group(2)}{flags}{m.group(4)}" + text[m.end():]
        f.write_text(text, encoding="utf-8")
        changed.append(f"CalcHEP_src/{name}")
    return changed


def repair_copy(dst, src, make="make", timeout=7200):
    """Remove the traces of the original location ``src`` from the copy ``dst``.

    - projects that hold the old path are cleaned (``clean_project``);
    - text files of the micrOMEGAs core that hold it (include/microPath.h,
      CalcHEP_src/FlagsForMake, sources/maxGap/pathData.f, ...: written once, when missing)
      get the new path;
    - compiled files of the core that hold it (libraries, executables) are removed and
      rebuilt with ``make``.
    ``make clean`` is never used: micrOMEGAs' clean scripts ask for confirmation (and would
    also remove the downloaded packages). Packages/ (external codes that micrOMEGAs
    downloads and compiles on demand) is left as it is. The original is never touched.
    """
    dst, src = Path(dst).resolve(), Path(src).resolve()
    log, t0 = [], time.monotonic()

    def _make(*args):
        p = subprocess.run([make, *args], cwd=dst, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           stdin=subprocess.DEVNULL)
        log.append(f"$ make {' '.join(args)}\n{p.stdout}\n{p.stderr}")
        return p.returncode

    def top(f):
        rel = Path(f).relative_to(dst).parts
        return dst / rel[0] if len(rel) > 1 else None

    olds = previous_locations(dst, src)
    hits = []
    for o in olds:
        hits += [h for h in path_references(dst, o, limit=None) if h not in hits]
    projects = sorted({top(h) for h in hits if top(h) is not None and is_project(top(h))})
    cleaned = {}
    for proj in projects:
        cleaned[proj.name] = len(clean_project(proj))
    patched, removed = [], []
    new_b = str(dst).encode()
    for h in hits:
        f = Path(h)
        if not f.exists() or top(f) in projects or top(f) == dst / "Packages":
            continue
        data = f.read_bytes()
        if _is_text(data):
            for o in olds:
                data = data.replace(str(o).rstrip("/").encode(), new_b)
            f.write_bytes(data)
            patched.append(f.relative_to(dst).as_posix())
            log.append(f"# path updated in {f}")
        elif _is_binary_product(f):
            f.unlink()
            removed.append(f.relative_to(dst).as_posix())
            log.append(f"# removed (rebuilt by make): {f}")
    if (dst / "sources" / "maxGap" / "pathData.f").exists() and \
            any(r.endswith("maxGap/pathData.f") for r in patched):
        so = dst / "lib" / "maxGap.so"              # compiled from pathData.f
        if so.exists():
            so.unlink()
            removed.append(so.relative_to(dst).as_posix())
    x11_set = fix_x11_flags(dst)
    for f in x11_set:
        log.append(f"# LX11 = -lX11 and HX11 = -I{x11_headers()} set in {f} (getFlags had left them empty)")
    if remove_work_link(dst):
        log.append("# removed the link CalcHEP_src/work/bin (setPath makes it again)")
    rc = _make()
    old_c = []
    if (rc != 0 or core_problem(dst)) and (gcc_major() or 0) >= 14:
        old_c = add_old_c_flags(dst)
        if old_c:
            log.append(f"# GCC {gcc_major()}: {' '.join(OLD_C_FLAGS)} added to CFLAGS in {', '.join(old_c)}; make again")
            remove_work_link(dst)
            rc = _make()
    problem = core_problem(dst)
    if problem:
        log.append(f"# {problem}")
    stale = []
    for o in olds:
        stale += [h for h in path_references(dst, o, limit=None) if h not in stale]
    packages = [x for x in stale if top(x) == dst / "Packages"]
    stale = [x for x in stale if x not in packages]
    (dst / "build_hepmate.log").write_text("\n".join(log), encoding="utf-8")
    return {"dir": str(dst), "make": rc, "core_problem": problem, "old_c_flags": old_c, "rebuilt": bool(removed), "removed": removed,
            "cleaned_projects": cleaned, "patched": patched, "stale": stale[:20],
            "n_stale": len(stale), "previous": [str(o) for o in olds[1:]],
            "no_x11": x11_missing(dst), "x11_headers": x11_headers(), "x11_set": x11_set, "packages": packages, "log": str(dst / "build_hepmate.log"),
            "seconds": round(time.monotonic() - t0)}


def path_references(root, original, max_size=30_000_000, limit=20):
    # limit=None: all of them
    """Files under ``root`` (text or binary) that still contain the ``original`` path."""
    needle = str(original).rstrip("/").encode()
    hits = []
    for f in Path(root).rglob("*"):
        if limit is not None and len(hits) >= limit:
            break
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > max_size:
                continue
            if needle in f.read_bytes():
                hits.append(str(f))
        except OSError:
            pass
    return hits


def compare_outputs(new, ref, rtol=0.02):
    """Compare two parsed outputs. Returns rows (quantity, new, ref, rel. difference, ok)."""
    rows = []

    def add(label, a, b):
        if a is None or b is None:
            rows.append((label, a, b, None, False))
            return
        d = 0.0 if a == b else abs(a - b) / max(abs(a), abs(b))
        tol = rtol if max(abs(a), abs(b)) > 1e-300 else 0
        rows.append((label, a, b, d, d <= tol))

    add("Omega h^2", new.get("omega"), ref.get("omega"))
    add("Xf", new.get("xf"), ref.get("xf"))
    # odd particles: by sorted mass (names may differ between implementations)
    mn = sorted(abs(v) for v in new.get("odd_masses", {}).values())
    mr = sorted(abs(v) for v in ref.get("odd_masses", {}).values())
    names = sorted(ref.get("odd_masses", {}), key=lambda k: abs(ref["odd_masses"][k]))
    for i in range(max(len(mn), len(mr))):
        add(f"M[{names[i] if i < len(names) else i + 1}]", mn[i] if i < len(mn) else None,
            mr[i] if i < len(mr) else None)
    for nuc in ("proton", "neutron"):
        for k in ("SI", "SD"):
            add(f"sigma_{k} {nuc}", new.get("sigma", {}).get(nuc, {}).get(k),
                ref.get("sigma", {}).get(nuc, {}).get(k))
    for nuc in ref.get("events", {}):
        add(f"events {nuc}", new.get("events", {}).get(nuc), ref["events"][nuc])
    return rows


def input_warnings(spc):
    """SPheno options that micrOMEGAs needs, checked in the LesHouches.in.* kept next to the
    spectrum by 'hepmate spheno' (returns [] if there is none)."""
    from .. import slha
    spc = Path(spc)
    name = spc.name.replace("SPheno.spc.", "", 1)
    inp = spc.with_name(f"LesHouches.in.{name}")
    if not inp.exists():
        return []
    d = slha.parse(inp.read_text(encoding="utf-8", errors="replace"))
    out = []
    v50, v77 = d.get("SPHENOINPUT", 50), d.get("SPHENOINPUT", 77)
    if v50 is not None and v50 != 0:
        out.append(tr("SPHENOINPUT 50 = {0:g}: micrOMEGAs needs real mixing matrices (50 = 0)", v50))
    if v77 is None or v77 != 1:
        out.append(tr("SPHENOINPUT 77 ≠ 1: without running light-quark masses the direct detection comes out biased (~4 % in the Scotogenic); use --set SPHENOINPUT.77=1 in 'hepmate spheno'"))
    return out
