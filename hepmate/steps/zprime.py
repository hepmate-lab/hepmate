"""Z'-explorer step: LHC searches for a Z' boson (resonances into jj, bb, tt, ee, mumu, tautau, WW and Zh).

Z'-explorer (version 2.0, C++, on GitHub) works at leading order and needs no event generation: the production
cross section at 13 TeV is the sum over u, d, c, s, b of tables made with MadGraph for a Z' with unit couplings,
weighted by g_L^2 + g_R^2 of each quark, taken at the tabulated mass nearest to M_Z' (no interpolation; the tables go
from 0.4 to 8.1 TeV); each channel's sigma x BR is divided by the experimental limit at the nearest mass of that
search, S = sigma_pred / sigma_lim, and S > 1 excludes the point. What follows was read in its source code
(``lib/program.cpp``, ``lib/aux.cpp``; commit 2091815 of 22 Jul 2024), not taken from its README:

* the input card (``incard/card_1.dat``) has 26 columns per row: M_Z' [TeV]; g_L, g_R of u, d, c, s, b, t, e, mu,
  tau; Gamma(nu nu), Gamma(WW), Gamma(Zh) [TeV]; m_chi [TeV], g_chi,L, g_chi,R of a Dirac fermion; Gamma(xx) [TeV],
  the width into anything else. The widths of the input are added as they are to the widths it computes;
* the fermion widths are Gamma = N_c M (g_L^2 + g_R^2) / (24 pi), massless (also for b), and for the top
  Gamma = N_c M / (48 pi) beta [(g_R - g_L)^2 (1 - 4 r) + (g_R + g_L)^2 (1 + 2 r)], r = (m_t/M)^2, m_t = 0.174 TeV;
* a mass nearest to the first or the last mass of a search's table gets sigma_lim = 1e9 pb: outside the mass range
  of a search (each one has its own) S is ~0, without any message. ``in_range`` says which searches have a limit;
* S(nu nu) and S(xx) are placeholders (their limit tables are all 1e9 pb): an invisible Z' decay only widens the
  Z'. S(chi chi) is a mono-jet recast for Dirac-fermion dark matter with M_Z' <= 2.5 TeV; it is not used here;
* ``output/1.dat`` (one row per card row, fixed-point numbers with 12 decimals) has the 26 inputs, S of the 11
  channels, the total width and a flag for Gamma/M > 5 %; ``extra/2.dat`` has the 15 partial widths.

From SPheno. SPheno computes the Z' couplings but prints only the mass, the width and the branching ratios. At
leading order Z'-explorer uses the couplings of a fermion only through g_L^2 + g_R^2 (production from the quarks and
the partial widths) and those of the top through its width, so the partial widths of the spectrum fix everything it
uses, whatever the Z-Z' and fermion mixing: each pair f fbar of SM fermions is entered as g_L = g_R with the coupling
that Z'-explorer's own formula turns back into SPheno's width (so the widths are the same by construction; the
check at every run compares them). Lost: the split between L and R and the signs (they matter for the interference
with Drell-Yan and for asymmetries, which Z'-explorer does not include). Z' -> nu_i nu_j of the three light
neutrinos goes to Gamma(nu nu), W+W- to Gamma(WW), Z h(125) to Gamma(Zh), and everything else (flavour-violating
pairs, new states, dark matter, decays below SPheno's output threshold for branching ratios, SPHENOINPUT 12) to
Gamma(xx), so that the total width is SPheno's. If SPheno's widths into quarks include QCD corrections, the
couplings, and so the production, come out a few per cent high (not checked).

Verdict (decision of the user, 2 Dec 2026): the point is excluded if the largest S among the searches that have a
limit at that mass is above 1; with Gamma/M > 5 % (narrow-width approximation not valid) or no search at that mass
there is no verdict and it says why.
"""
import math
import os
import shutil
import subprocess
from pathlib import Path

from ..i18n import t as tr

PDG_ZP = 32                      # the PDG code of a Z'; only a fallback: SARAH gave VZp the code 31 in DarkBS
M_TOP = 0.174                    # TeV, as in Z'-explorer's gamma_tt
NARROW = 0.05                    # Gamma/M above which Z'-explorer warns (narrow-width approximation)
WIDTH_TOL = 0.02                 # relative difference allowed between the widths sent and those recomputed
PROGRAM = "program.out"          # what `make` in lib/ builds (one folder up)
MARKERS = ("lib/program.cpp", "lib/aux.cpp", "cards/sim_card_1.dat")
VERSION = "2.0"

# channels of the output, in its order (columns 26-36), with the number of their limit table (cards/exp_card_N.dat)
CHANNELS = ("jj", "bb", "tt", "ee", "mumu", "tautau", "nunu", "WW", "Zh", "chichi", "xx")
EXP_CARD = {"jj": 1, "bb": 2, "tt": 3, "ee": 4, "mumu": 5, "tautau": 6, "nunu": 7, "WW": 8, "Zh": 9, "xx": 10}
SEARCHES = ("jj", "bb", "tt", "ee", "mumu", "tautau", "WW", "Zh")      # the channels with real limits
LABEL = {"jj": "jj", "bb": "bb", "tt": "tt", "ee": "ee", "mumu": "μμ", "tautau": "ττ", "nunu": "νν", "WW": "WW",
         "Zh": "Zh", "chichi": "χχ", "xx": "xx",
         "u": "uu", "d": "dd", "c": "cc", "s": "ss", "b": "bb", "t": "tt", "e": "ee", "mu": "μμ", "tau": "ττ"}
PRODUCTION = ("u", "d", "c", "s", "b")   # the quarks Z'-explorer produces the Z' from

# SM fermions: PDG code -> (card name, colours). Only the three light generations count (vector-like partners
# have other codes, e.g. 7, 8, 17, 18, 20 in DarkBS)
FERMIONS = {2: ("u", 3), 1: ("d", 3), 4: ("c", 3), 3: ("s", 3), 5: ("b", 3), 6: ("t", 3),
            11: ("e", 1), 13: ("mu", 1), 15: ("tau", 1)}
CARD_FERMIONS = ("u", "d", "c", "s", "b", "t", "e", "mu", "tau")       # order of the card
NEUTRINOS = {12, 14, 16}
CARD_COLUMNS = (["M"] + [f"g{f}{h}" for f in CARD_FERMIONS for h in ("L", "R")]
                + ["w_nunu", "w_WW", "w_Zh", "m_chi", "gchiL", "gchiR", "w_xx"])


# ----------------------------------------------------------------------------- the spectrum
def find_zprime(spc_text, pdg=None):
    """PDG code of the Z' in a SPheno spectrum: ``pdg`` if given and in block MASS; else the state block MASS labels
    ``VZp`` (SARAH's name; the lightest if there are several heavy neutral gauge bosons; SARAH gave it the PDG code
    31 in DarkBS); else 32. None if absent."""
    from ..slha import mass_labels, parse
    masses = parse(spc_text).masses()
    if pdg is not None:
        return pdg if pdg in masses else None
    labels = mass_labels(spc_text)
    named = [p for p, lab in labels.items() if lab.startswith("VZp")]
    if named:
        return min(named, key=lambda p: abs(masses.get(p, 1e30)))
    return PDG_ZP if PDG_ZP in masses else None


def _channel(ids):
    """The card channel of a two-body decay (SM fermion name, 'nunu', 'WW', 'Zh') or None (goes to Gamma(xx))."""
    if len(ids) != 2:
        return None
    a, b = ids
    if a == -b and abs(a) in FERMIONS:
        return FERMIONS[abs(a)][0]
    if abs(a) in NEUTRINOS and abs(b) in NEUTRINOS:
        return "nunu"
    if sorted((abs(a), abs(b))) == [24, 24] and a * b < 0:
        return "WW"
    if sorted((abs(a), abs(b))) == [23, 25]:
        return "Zh"
    return None


def partial_widths(spc_text, pdg):
    """The Z' widths of a SPheno spectrum, in GeV: {"mass", "total", "channels": {name: width}, "xx": width,
    "xx_detail": [(ids, width)], "br_sum"}. ValueError if the spectrum has no DECAY block for ``pdg``."""
    from ..slha import parse
    s = parse(spc_text)
    if pdg not in s.decays:
        raise ValueError(tr("the spectrum has no DECAY block for the Z' (PDG {0}): is {0} in the decays that SPheno "
                            "computes (sarah.spheno.decays)?", pdg))
    mass = abs(s.masses().get(pdg, 0.0))
    total = s.decays[pdg]["width"]
    chans, detail, br_sum = {}, [], 0.0
    for br, ids in s.decays[pdg]["channels"]:
        br_sum += br
        c = _channel(ids)
        if c is None:
            detail.append((list(ids), br * total))
        else:
            chans[c] = chans.get(c, 0.0) + br * total
    mapped = sum(chans.values())
    return {"mass": mass, "total": total, "channels": chans, "xx": max(total - mapped, 0.0),
            "xx_detail": detail, "br_sum": br_sum}


def card_row(w):
    """The 26 numbers of the input card for the widths ``w`` of ``partial_widths`` (GeV): M in TeV, g_L = g_R for
    each fermion chosen so that Z'-explorer's own formula gives SPheno's width, the other widths in TeV."""
    m = w["mass"] / 1000.0
    row = {"M": m}
    for f in CARD_FERMIONS:
        gam = w["channels"].get(f, 0.0) / 1000.0
        if f == "t":
            r = (M_TOP / m) ** 2
            g2 = 8 * math.pi * gam / (m * math.sqrt(1 - 4 * r) * (1 + 2 * r)) if gam > 0 and r < 0.25 else 0.0
        else:
            nc = 3 if f in ("u", "d", "c", "s", "b") else 1
            g2 = 24 * math.pi * gam / (nc * m) if gam > 0 else 0.0
        g = math.sqrt(g2 / 2)                      # g_L = g_R: g_L^2 + g_R^2 = g2
        row[f"g{f}L"] = row[f"g{f}R"] = g
    row.update(w_nunu=w["channels"].get("nunu", 0.0) / 1000.0, w_WW=w["channels"].get("WW", 0.0) / 1000.0,
               w_Zh=w["channels"].get("Zh", 0.0) / 1000.0, m_chi=0.0, gchiL=0.0, gchiR=0.0, w_xx=w["xx"] / 1000.0)
    return [row[c] for c in CARD_COLUMNS]


def expected_widths(row):
    """Z'-explorer's own widths for a card row (TeV), in the order of ``extra/2.dat`` for the fermions (uu ... tautau):
    the formula of its ``aux.cpp``, used to check that the run got what was meant."""
    m = row[0]
    out = []
    for i, f in enumerate(CARD_FERMIONS):
        gl, gr = row[1 + 2 * i], row[2 + 2 * i]
        if f == "t":
            r = (M_TOP / m) ** 2
            out.append(m * 3 / (48 * math.pi) * math.sqrt(1 - 4 * r) * ((gr - gl) ** 2 * (1 - 4 * r)
                                                                         + (gr + gl) ** 2 * (1 + 2 * r))
                       if m > 2 * M_TOP else 0.0)
        else:
            nc = 3 if f in ("u", "d", "c", "s", "b") else 1
            out.append(nc * m * 2 / (48 * math.pi) * (gl * gl + gr * gr))
    return out


# ----------------------------------------------------------------------------- the program
def program_dir(src):
    """The folder of Z'-explorer inside ``src`` (the clone of the repository has it as ``Z'-explorer 2.0/``), or
    None."""
    src = Path(src).expanduser()
    if all((src / m).exists() for m in MARKERS):
        return src
    for d in sorted(x for x in src.glob("*") if x.is_dir()) if src.is_dir() else []:
        if all((d / m).exists() for m in MARKERS):
            return d
    return None


def install_copy(src, dst, make="make", force=False):
    """Copy Z'-explorer (without its output) to ``dst`` and compile it there (``make`` in ``lib/``, which writes
    ``program.out`` one folder up). -> dict with ``dir``, ``built``, ``seconds``, ``log``, ``renamed``, ``version``."""
    import time
    from ..workspace import old_name
    root = program_dir(src)
    if root is None:
        raise FileNotFoundError(tr("{0} is not a Z'-explorer folder (missing: {1})", Path(src).expanduser(),
                                   ", ".join(MARKERS)))
    dst = Path(dst)
    renamed = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not "
                                     "deleted).", dst))
        renamed = old_name(dst)
        dst.rename(renamed)
    shutil.copytree(root, dst, ignore=shutil.ignore_patterns("output", "extra", PROGRAM, "rows_card_1.dat",
                                                             "card_1.dat", ".git"))
    version = (root / "VERSION").read_text(encoding="utf-8").strip() if (root / "VERSION").is_file() else ""
    if not version:                      # `hepmate get zprime` writes VERSION; a clone has its git commit
        version = VERSION
        commit = _git_commit(Path(src).expanduser())
        if commit:
            version += f" ({commit})"
    (dst / "VERSION").write_text(version + "\n", encoding="utf-8")
    t0 = time.monotonic()
    log = dst / "build.log"
    try:
        p = subprocess.run([make], cwd=dst / "lib", capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                           env=dict(os.environ, LC_ALL="C"))
        log.write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
        built = p.returncode == 0 and (dst / PROGRAM).is_file()
    except (OSError, subprocess.SubprocessError) as e:
        log.write_text(str(e), encoding="utf-8")
        built = False
    return {"dir": str(dst), "built": built, "seconds": round(time.monotonic() - t0), "log": str(log),
            "renamed": str(renamed) if renamed else None, "version": version}


def _git_commit(folder):
    for d in [folder] + list(folder.parents)[:2]:
        if (d / ".git").exists():
            try:
                p = subprocess.run(["git", "-C", str(d), "rev-parse", "--short", "HEAD"], capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=30)
                return p.stdout.strip() if p.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                return ""
    return ""


def version(folder):
    """The version recorded in a copy (``VERSION``, written when it was added), or ''."""
    try:
        return (Path(folder) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _first_column(path):
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            tok = line.split()
            if tok:
                try:
                    out.append(float(tok[0]))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _nearest(masses, m):
    return min(range(len(masses)), key=lambda i: abs(m - masses[i])) if masses else -1


def ranges(zdir):
    """{channel: (first, last mass in TeV)} of the limit tables, plus "production": the range of the cross-section
    tables (cards/sim_card_1.dat)."""
    out = {}
    for ch, n in EXP_CARD.items():
        ms = _first_column(Path(zdir) / "cards" / f"exp_card_{n}.dat")
        if ms:
            out[ch] = (ms[0], ms[-1])
    ms = _first_column(Path(zdir) / "cards" / "sim_card_1.dat")
    if ms:
        out["production"] = (min(ms), max(ms))
    return out


def in_range(zdir, m_tev):
    """{search: True/False}: whether Z'-explorer has a limit for that search at ``m_tev`` (its nearest tabulated
    mass is neither the first nor the last of the table; otherwise it uses 1e9 pb), and "production"."""
    out = {}
    for ch in SEARCHES:
        ms = _first_column(Path(zdir) / "cards" / f"exp_card_{EXP_CARD[ch]}.dat")
        i = _nearest(ms, m_tev)
        out[ch] = 0 < i < len(ms) - 1
    ms = _first_column(Path(zdir) / "cards" / "sim_card_1.dat")
    out["production"] = bool(ms) and min(ms) <= m_tev <= max(ms)
    return out


def prepare(zdir, run_dir, rows):
    """A private folder for one run: ``cards/`` with links to the program's tables (Z'-explorer writes
    ``cards/rows_card_1.dat`` there), ``incard/card_1.dat`` with ``rows``; old output removed. Each run has its own
    folder, so runs can go in parallel."""
    zdir, run_dir = Path(zdir).resolve(), Path(run_dir)
    for d in ("output", "extra", "cards", "incard"):
        p = run_dir / d
        if p.is_symlink() or p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)
    (run_dir / "cards").mkdir(parents=True)
    (run_dir / "incard").mkdir()
    for f in (zdir / "cards").iterdir():
        if f.name != "rows_card_1.dat":
            (run_dir / "cards" / f.name).symlink_to(f)
    with open(run_dir / "incard" / "card_1.dat", "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write("  ".join(f"{x:.10e}" for x in row) + "\n")
    return run_dir


def run(zdir, run_dir, timeout=300):
    """Run Z'-explorer in ``run_dir`` (prepared with ``prepare``) -> (returncode, stdout + stderr)."""
    exe = Path(zdir).resolve() / PROGRAM
    p = subprocess.run([str(exe)], cwd=run_dir, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       env=dict(os.environ, LC_ALL="C"))
    return p.returncode, p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else "")


def _rows(path):
    out = []
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines[1:]:                    # the first line is the header
        tok = line.split()
        if tok:
            try:
                out.append([float(x) for x in tok])
            except ValueError:
                pass
    return out


def read_output(run_dir):
    """The rows of ``output/1.dat`` -> list of {"S": {channel: S}, "width_TeV", "wide"} and the partial widths of
    ``extra/2.dat`` (list of 15 numbers per row, TeV). ValueError if the output is missing or malformed."""
    rows = _rows(Path(run_dir) / "output" / "1.dat")
    if not rows or any(len(r) < 39 for r in rows):
        raise ValueError(tr("Z'-explorer wrote no output (output/1.dat is missing or incomplete)"))
    out = [{"S": dict(zip(CHANNELS, r[26:37])), "width_TeV": r[37], "wide": bool(r[38])} for r in rows]
    return out, _rows(Path(run_dir) / "extra" / "2.dat")


def judge(m_tev, res, widths_row, card, rng):
    """The verdict of one point: S of the searches with a limit, the largest, Gamma/M, the check of the widths and
    ``allowed`` (True, False, or None with ``reason``)."""
    S = {ch: res["S"][ch] for ch in CHANNELS}
    limited = [ch for ch in SEARCHES if rng.get(ch)]
    smax, chmax = (max((S[ch], ch) for ch in limited) if limited else (None, None))
    ratio = res["width_TeV"] / m_tev if m_tev else None
    closure = None
    if widths_row and len(widths_row) >= 9:
        exp = expected_widths(card)
        diffs = [abs(widths_row[i] - exp[i]) / exp[i] for i in range(9) if exp[i] > 1e-8]
        closure = max(diffs) if diffs else 0.0
    out = {"S": S, "searches_with_limit": limited, "S_max": smax, "channel_max": chmax, "width_ratio": ratio,
           "width_check": closure}
    if not rng.get("production"):
        out.update(allowed=None, reason="mass_outside_tables")
    elif not limited:
        out.update(allowed=None, reason="no_search_at_this_mass")
    elif ratio is not None and ratio > NARROW:
        out.update(allowed=None, reason="wide")
    else:
        out.update(allowed=smax <= 1.0, reason=None)
    return out


def reason_text(reason, m_tev=None, ratio=None):
    if reason == "mass_outside_tables":
        return tr("M_Z' = {0:g} TeV is outside the cross-section tables of Z'-explorer (0.4-8.1 TeV): no verdict",
                  m_tev or 0)
    if reason == "no_search_at_this_mass":
        return tr("no search of Z'-explorer has a limit at M_Z' = {0:g} TeV: no verdict", m_tev or 0)
    if reason == "wide":
        return tr("Γ/M = {0:.1%} is above 5 %: the narrow-width approximation of Z'-explorer does not hold, no "
                  "verdict", ratio or 0)
    return ""


# ----------------------------------------------------------------------------- one point (scans, fits, profiles)
def evaluate(zdir, spc_text, run_dir, pdg=None, timeout=60):
    """Z'-explorer at one point of a scan: the Z' of the spectrum ``spc_text``, run in ``run_dir`` (each worker its
    own). -> ("ok", result) where result is None when the spectrum has no Z', else {"pdg", "widths" (of
    partial_widths), "card", "in_range", "judge"}; or ("zprime_failed", {"error"})."""
    found = find_zprime(spc_text, pdg)
    if found is None:
        return "ok", None
    try:
        w = partial_widths(spc_text, found)
        card = card_row(w)
        prepare(zdir, run_dir, [card])
        rc, log = run(zdir, run_dir, timeout)
        outs, wrows = read_output(run_dir)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        return "zprime_failed", {"error": str(e)}
    rng = in_range(zdir, card[0])
    return "ok", {"pdg": found, "widths": w, "card": card, "in_range": rng,
                  "judge": judge(card[0], outs[0], wrows[0] if wrows else None, card, rng)}


class ZprimeStage:
    """The stage 'zprime' of scan.Evaluator (step Z3, 2 Dec 2026): Z'-explorer at every point. Columns:
    ``zp_allowed`` (1.0 or 0.0; absent without a verdict), ``zp_smax`` (largest S among the searches with a limit),
    ``zp_width_ratio`` (Gamma/M), and ``zp_S_<search>`` for each search that has a limit at that mass; in the info
    of the row ``zp_channel``, ``zp_reason`` (why there is no verdict) and ``zp_no_production``. A spectrum without a
    Z' gives no column. Nothing is kept running between points: the program is fast, and each worker of
    ``--jobs`` runs it in its own folder."""

    def __init__(self, zdir, pdg=None, timeout=60):
        self.zdir, self.pdg, self.timeout = Path(zdir), pdg, timeout
        self.version = version(zdir)

    def point(self, spc, run_dir):
        try:
            text = Path(spc).read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return "zprime_failed", {}, {"zp_error": str(e)}
        st, res = evaluate(self.zdir, text, run_dir, self.pdg, self.timeout)
        if st != "ok":
            return st, {}, {"zp_error": res.get("error")}
        if res is None:
            return "ok", {}, {}
        j, w = res["judge"], res["widths"]
        obs = {"zp_width_ratio": w["total"] / w["mass"] if w["mass"] else float("nan")}
        if j["S_max"] is not None:
            obs["zp_smax"] = j["S_max"]
        for ch in j["searches_with_limit"]:
            obs[f"zp_S_{ch}"] = j["S"][ch]
        if j["allowed"] is not None:
            obs["zp_allowed"] = 1.0 if j["allowed"] else 0.0
        info = {"zp_channel": j["channel_max"]} if j["channel_max"] else {}
        if j["reason"]:
            info["zp_reason"] = j["reason"]
        if not any(w["channels"].get(q) for q in PRODUCTION):
            info["zp_no_production"] = True
        from ..limitations import applies, zprime_checks
        # zprime.out_of_range, zprime.invisible, zprime.dijet_acceptance (unless this copy no longer has the problem):
        # counted at the end
        lims = [lid for lid, _ in zprime_checks(res) if applies(lid, self.zdir) is not False]
        if lims:
            info["zp_limitations"] = lims
        return "ok", obs, info
