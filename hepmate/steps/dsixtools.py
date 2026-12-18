"""Run the SMEFT Wilson coefficients from Matchete through DsixTools (Mathematica version).

The coefficients computed by ``hepmate eft`` (``summary.json``) are written as the SLHA-like
input file of DsixTools (``WCsInput-SMEFT.dat``, Warsaw basis, down basis), together with
``Options.dat`` and ``SMInput.dat``. A wolframscript then loads the private copy of DsixTools,
runs ``RunDsixTools`` (SMEFT running HIGHSCALE -> EWSCALE, matching onto the LEFT, LEFT running
EWSCALE -> LOWSCALE) and exports the three SLHA output files, which are parsed here.

Conventions (to be kept in mind): the Matchete Warsaw model and DsixTools both use the Warsaw
basis with dimensionful coefficients (GeV^-2; the Weinberg operator in GeV^-1). Coefficients are
passed as they come from Matchete; the Weinberg operator is cross-checked by m_nu = -C v^2.
"""
import math
import re
import shutil
import subprocess
import time
from pathlib import Path
from ..i18n import t as tr

# Matchete coupling -> (DsixTools block, kind). kind: "0F{cat}:{k}" bosonic, "2F", "4F".
BOSONIC = {"cG": (1, 1), "cGt": (1, 2), "cW": (1, 3), "cWt": (1, 4),
           "cH": (2, 1), "cHBox": (3, 1), "cHD": (3, 2),
           "cHG": (4, 1), "cHGt": (4, 2), "cHW": (4, 3), "cHWt": (4, 4),
           "cHB": (4, 5), "cHBt": (4, 6), "cHWB": (4, 7), "cHWtB": (4, 8)}
TWO_F = {"ceH": "EH", "cuH": "UH", "cdH": "DH",
         "ceW": "EW", "ceB": "EB", "cuG": "UG", "cuW": "UW", "cuB": "UB",
         "cdG": "DG", "cdW": "DW", "cdB": "DB",
         "cHl1": "HL1", "cHl3": "HL3", "cHe": "HE", "cHq1": "HQ1", "cHq3": "HQ3",
         "cHu": "HU", "cHd": "HD", "cHud": "HUD", "cllHH": "LLHH"}
FOUR_F = {"cll": "LL", "cqq1": "QQ1", "cqq3": "QQ3", "clq1": "LQ1", "clq3": "LQ3",
          "cee": "EE", "cuu": "UU", "cdd": "DD", "ceu": "EU", "ced": "ED",
          "cud1": "UD1", "cud8": "UD8", "cle": "LE", "clu": "LU", "cld": "LD",
          "cqe": "QE", "cqu1": "QU1", "cqu8": "QU8", "cqd1": "QD1", "cqd8": "QD8",
          "cledq": "LEDQ", "cquqd1": "QUQD1", "cquqd8": "QUQD8",
          "clequ1": "LEQU1", "clequ3": "LEQU3", "cduq": "DUQL", "cqqu": "QQUE",
          "cqqq": "QQQL", "cduu": "DUUE"}
# 2F operators with C[p,r] = conj(C[r,p]) (hermitian) and 4F with C[prst] = conj(C[rpts])
HERMITIAN_2F = {"cHl1", "cHl3", "cHe", "cHq1", "cHq3", "cHu", "cHd"}
HERMITIAN_4F = {"cll", "cqq1", "cqq3", "clq1", "clq3", "cee", "cuu", "cdd", "ceu", "ced", "cud1",
                "cud8", "cle", "clu", "cld", "cqe", "cqu1", "cqu8", "cqd1", "cqd8"}
SYMMETRIC_2F = {"cllHH"}
# 4F with two identical currents, C[prst] = C[stpr]; cee also has the Fierz symmetry C[prst] = C[ptsr]
SWAP_4F = {"cll", "cqq1", "cqq3", "cee", "cuu", "cdd"}
FIERZ_4F = {"cee"}

M_MU = 0.1056583755          # GeV
G_F = 1.1663788e-5           # GeV^-2
V_EW = (math.sqrt(2) * G_F) ** -0.5

_KEY = re.compile(r"^(\w+)\[(.*)\]$")


def parse_coefficients(summary):
    """summary.json 'coefficients' -> {(name, (i, j, ...)): complex} for the mapped operators."""
    out = {}
    for key, (re_, im_) in summary["coefficients"].items():
        m = _KEY.match(key)
        if not m:
            continue
        name = m.group(1)
        if name not in BOSONIC and name not in TWO_F and name not in FOUR_F:
            continue
        idx = tuple(int(x) for x in m.group(2).split(",") if x.strip())
        out[(name, idx)] = complex(re_, im_)
    return out


def complete(coeffs):
    """Fill in the entries implied by hermiticity/symmetry when only one of them is given."""
    full = dict(coeffs)
    for (name, idx), v in coeffs.items():
        if name in HERMITIAN_2F and len(idx) == 2:
            full.setdefault((name, (idx[1], idx[0])), v.conjugate())
        elif name in SYMMETRIC_2F and len(idx) == 2:
            full.setdefault((name, (idx[1], idx[0])), v)
        elif name in HERMITIAN_4F and len(idx) == 4:
            full.setdefault((name, (idx[1], idx[0], idx[3], idx[2])), v.conjugate())
    return full


def _fmt(x):
    return f"{x:.10e}"


def _orbit(name, idx):
    """The index orders equal to ``idx`` by the symmetries of the operator (not counting hermiticity)."""
    seen, todo = {idx}, [idx]
    while todo:
        p, r, s_, t = todo.pop()
        nxt = []
        if name in SWAP_4F:
            nxt.append((s_, t, p, r))
        if name in FIERZ_4F:
            nxt.append((p, t, s_, r))
        for n in nxt:
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return seen


def self_conjugate(name, idx):
    """True for an entry that hermiticity makes real: C[p,p] of a hermitian two-fermion operator, and a four-fermion
    entry whose hermitian partner C[rpts] is the entry itself by the symmetries of the operator (C[p,p,s,s], and also
    C[p,r,r,p] of cll or cee)."""
    if name in HERMITIAN_2F and len(idx) == 2:
        return idx[0] == idx[1]
    if name in HERMITIAN_4F and len(idx) == 4:
        return (idx[1], idx[0], idx[3], idx[2]) in _orbit(name, tuple(idx))
    return False


def _partners(name, idx):
    """(entries equal to C[idx], entries equal to its complex conjugate) by the symmetries and the hermiticity of
    the operator; the two sets overlap for an entry that must be real."""
    idx = tuple(idx)
    if name in BOSONIC:                                 # the bosonic operators of the Warsaw basis are Hermitian
        return {idx}, {idx}
    if name in HERMITIAN_2F and len(idx) == 2:
        return {idx}, {(idx[1], idx[0])}
    if name in SYMMETRIC_2F and len(idx) == 2:
        return {idx, (idx[1], idx[0])}, set()
    if len(idx) == 4 and (name in SWAP_4F or name in HERMITIAN_4F):
        same = _orbit(name, idx)
        conj = {(r, p, t, s_) for (p, r, s_, t) in same} if name in HERMITIAN_4F else set()
        return same, conj
    return {idx}, set()


def hermitian(coeffs):
    """The coefficients made exactly Hermitian and symmetric, every entry written: each value is the mean of the
    entries the symmetries and hermiticity make equal to it (conjugated where they make it the conjugate), and every
    such entry gets it. Matchete's coefficients satisfy these relations up to rounding (an imaginary part of 1e-28
    where the entry must be real), and DsixTools 2.1 treats any departure as an error of the input whose "fix"
    rescales the operators with four equivalent entries (cll, cqq1, cqq3, cuu, cdd, cee): C[2,2,2,3] of cee becomes
    5/4 of its value and C[2,2,3,3] 7/4 (Zee-Babu FN, 9 Dec 2026; known limitation dsixtools.input_fix)."""
    out, done = {}, set()
    for (name, idx), v in sorted(coeffs.items()):
        if (name, idx) in done:
            continue
        same, conj = _partners(name, idx)
        vals = [coeffs[(name, k)] for k in same if (name, k) in coeffs]
        vals += [coeffs[(name, k)].conjugate() for k in conj if (name, k) in coeffs]
        m = sum(vals) / len(vals)
        if same & conj:
            m = complex(m.real, 0.0)
        for k in same:
            out[(name, k)] = m
            done.add((name, k))
        for k in conj - same:
            out[(name, k)] = m.conjugate()
            done.add((name, k))
    return out


def chl1_differs(coeffs, rel=1e-9):
    """True when C_Hl1 and C_Hl3 differ in some entry: then DsixTools 2.1 matches onto wrong Z couplings of the
    left-handed leptons (known limitation dsixtools.chl1_matching). ``coeffs``: {(name, idx): complex}."""
    for idx in {i for (n, i) in coeffs if n in ("cHl1", "cHl3")}:
        a, b = coeffs.get(("cHl1", idx), 0j), coeffs.get(("cHl3", idx), 0j)
        if abs(a - b) > rel * max(abs(a), abs(b)):
            return True
    return False


def wcs_text(coeffs):
    """Text of WCsInput-SMEFT.dat, with the coefficients made exactly Hermitian (``hermitian``). Returns
    (text, n_entries)."""
    coeffs = hermitian(coeffs)
    blocks = {}                       # block name -> {index tuple: complex}
    for (name, idx), v in sorted(coeffs.items()):
        if name in BOSONIC:
            cat, k = BOSONIC[name]
            blocks.setdefault(f"WC{cat}", {})[(k,)] = v
        elif name in TWO_F:
            blocks.setdefault("WC" + TWO_F[name], {})[idx] = v
        else:
            blocks.setdefault("WC" + FOUR_F[name], {})[idx] = v
    lines = ["# Wilson coefficients (Warsaw basis, GeV^-2; Weinberg in GeV^-1) from Matchete"]
    n = 0
    for b in sorted(blocks):
        for part, name in (("re", b), ("im", "IM" + b)):
            rows = []
            for idx, v in sorted(blocks[b].items()):
                x = v.real if part == "re" else v.imag
                if x == 0.0 and part == "im":
                    continue
                rows.append(" ".join(str(i) for i in idx) + " " + _fmt(x))
            if rows:
                lines.append(f"Block {name}")
                lines.extend(rows)
                n += len(rows)
    return "\n".join(lines) + "\n", n


# DsixTools' RGEsMethod: 1 NDSolve, 2 leading log, 3 evolution matrix. HEPmate uses 1: on the user's machine
# (9 Dec 2026) every run of DsixTools 2.1 with the evolution matrix outside HEPmate's runner stopped with NDSolve::ndsz
# at the electroweak scale and gave coefficients of order 1e20, for any UV and low scale (known limitation
# dsixtools.evolution_matrix), while NDSolve agreed with wilson to 1e-4.
RGE_METHOD = 1


def options_text(uv, ew=91.1876, low=1.0, method=RGE_METHOD, smeft_loop=5, left_loop=5, match_loop=1):
    return (f"Block SCALES\n1 {uv:.10g}  # UV scale [GeV]\n2 {ew:.10g}  # EW scale [GeV]\n"
            f"3 {low:.10g}  # low scale [GeV]\n"
            f"Block OPTIONS\n1 {method}  # RGE method (1 NDSolve, 2 leading log, 3 evolution matrix)\n"
            f"2 1  # SM RGEs for the SM parameters at the UV scale\n"
            f"3 {smeft_loop}  # SMEFT RGE loop order\n4 {left_loop}  # LEFT RGE loop order\n"
            f"5 {match_loop}  # matching loop order\n")


# Printed by HEPmate's scripts when DsixTools reported an error in the input of one of the operators whose "fix"
# rescales coefficients in DsixTools 2.1 (categories 6 and 8, dsixtools.input_fix; DsixTools' own names), with the
# entries; such a run is not used. Fixes of other operators keep the normalization and are not reported.
FIX_RESCALES = ("Cll", "Cqq1", "Cqq3", "Cuu", "Cdd", "Cee")
INPUT_FIXED = "HEPMATE_DSIX_INPUT_FIXED"
_BEFORE_READ = "DsixTools`Private`NonHermitianErrorsTemp = {};"
_AFTER_READ = ("hmFixed = Select[DsixTools`Private`NonHermitianErrorsTemp, StringQ[#[[1]]] && StringMatchQ[#[[1]], ("
               + " | ".join(f'"{x}"' for x in FIX_RESCALES) + ') ~~ "[" ~~ ___] &];')
_REPORT_FIX = f'If[hmFixed =!= {{}}, Print["{INPUT_FIXED} ", StringRiffle[First /@ hmFixed, " "]]];'


def script_text(dsix_dir, workdir, markers=True):
    d = Path(dsix_dir).resolve().as_posix()          # forward slashes: a backslash starts an escape in Mathematica
    w = Path(workdir).resolve().as_posix()
    return "\n".join([
        f'Get["{d}/DsixTools.m"];',
        f'SetDirectory["{w}"];',
        'Print["HEPMATE_DSIX_BEGIN"];',
        _BEFORE_READ,
        'ReadInputFiles["Options.dat", "WCsInput-SMEFT.dat", "SMInput.dat", "SMEFT"];',
        _AFTER_READ,
        _REPORT_FIX,
        'Print["HEPMATE_DSIX_READ"];',
        'RunDsixTools;',
        'Print["HEPMATE_DSIX_RUN"];',
        'SMEFTrunnerExport[];',
        'EWmatcherExport[];',
        'LEFTrunnerExport[];',
        'Print["HEPMATE_DSIX_FINISHED"];',
        ""])


def parse_slha(path):
    """SLHA-like file -> {BLOCK: {index tuple: float}} (block names upper-cased)."""
    out, cur = {}, None
    for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.split("#")[0].strip()
        if not ln:
            continue
        t = ln.split()
        if t[0].lower() == "block":
            cur = t[1].upper()
            out[cur] = {}
            continue
        if cur is None:
            continue
        try:
            out[cur][tuple(int(x) for x in t[:-1])] = float(t[-1].replace("*^", "e"))
        except ValueError:
            continue
    return out


def block_complex(blocks, name, idx):
    return complex(blocks.get(name, {}).get(idx, 0.0), blocks.get("IM" + name, {}).get(idx, 0.0))


def matrix(blocks, name, n=3):
    import numpy as np
    return np.array([[block_complex(blocks, name, (i, j)) for j in range(1, n + 1)]
                     for i in range(1, n + 1)])


def br_mu_to_e_gamma(Legamma):
    """BR(mu -> e gamma) from the LEFT coefficients L_{e gamma}^{pr} (3x3, GeV^-1):
    Gamma = m_mu^3/(4 pi) (|L_12|^2 + |L_21|^2), normalised to Gamma(mu -> e nu nu)."""
    gamma = M_MU ** 3 / (4 * math.pi) * (abs(Legamma[0, 1]) ** 2 + abs(Legamma[1, 0]) ** 2)
    gamma_mu = G_F ** 2 * M_MU ** 5 / (192 * math.pi ** 3)
    return gamma / gamma_mu


def install_copy(src, dst, force=False):
    src, dst = Path(src).expanduser().resolve(), Path(dst)
    if not (src / "DsixTools.m").is_file() or not (src / "Package").is_dir():
        raise FileNotFoundError(tr("{0} does not look like a DsixTools installation (DsixTools.m or Package/ is missing)", src))
    old = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not deleted).", dst))
        from ..workspace import old_name
        old = old_name(dst)
        dst.rename(old)
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    return {"dir": str(dst), "renamed": str(old) if old else None}


def run(wolframscript, script, workdir, timeout=None):
    t0 = time.monotonic()
    log = Path(workdir) / "dsixtools.log"
    try:
        p = subprocess.Popen([wolframscript, "-file", str(script)], cwd=workdir, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", bufsize=1)
    except FileNotFoundError:
        raise RuntimeError(tr("'{0}' not found", wolframscript))
    lines = []
    with open(log, "w", encoding="utf-8") as fh:
        try:
            for line in p.stdout:
                fh.write(line)
                fh.flush()
                lines.append(line)
            p.wait(timeout=timeout)
        except KeyboardInterrupt:
            p.terminate()
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
            raise
    text = "".join(lines)
    return {"returncode": p.returncode, "log": str(log), "seconds": round(time.monotonic() - t0),
            "read": "HEPMATE_DSIX_READ" in text, "ran": "HEPMATE_DSIX_RUN" in text,
            "finished": "HEPMATE_DSIX_FINISHED" in text, "input_fixed": INPUT_FIXED in text,
            "messages": [ln.strip() for ln in lines if re.search(r"::|Error|error", ln)][:6],
            "tail": [ln.strip() for ln in lines if ln.strip()][-8:]}


# ------------------------------------------------------------------ DsixTools as the runner of the EFT chain
# Matchete gives the SMEFT coefficients at the matching scale; DsixTools runs them to the electroweak scale, matches
# onto the LEFT and runs the LEFT down to the scale where flavio computes each observable (decision of the user,
# 9 Dec 2026: DsixTools is the default runner; 'wilson' only when asked for). The LEFT coefficients reach flavio as a
# WCxf file (WET, JMS basis) with the new-physics part only: DsixTools includes the SM contributions in its matching,
# so a run with every SMEFT coefficient set to zero (same scales and SM input) gives the SM part, which is subtracted
# entry by entry. That SM run does not depend on the point; whether it depends on the matching scale is checked once,
# with the SM run at a second matching scale: if not, it is made once for the whole run, else once per point
# (``Runner.wet``).

# flavio's renormalization scales (flavio 2.7, config 'renormalization scale'): muon decays and mu-e conversion at
# 1 GeV ('mudecays'), tau decays at 1.8 GeV ('taudecays'). Other observables get the LEFT at 2 GeV and flavio runs it
# to its own scale.
MU_SCALE, TAU_SCALE, OTHER_SCALE = 1.0, 1.8, 2.0
LOW_MARGIN = 0.99             # the LEFT runs down to this fraction of the lowest scale asked for
PRECISION_CUT = 1e-7          # |point - SM| below this fraction of |SM| is numerical noise of the two runs: dropped
SM_ONLY_WCS = "Block WC1\n1 0.0000000000e+00\n"     # an input with every SMEFT coefficient zero


def observable_scale(obs):
    """Scale (GeV) at which DsixTools hands the LEFT to flavio for this flavio observable."""
    o = obs.replace(" ", "")
    if o.startswith(("BR(tau->", "BR(tau-", "BR(tau+")):
        return TAU_SCALE
    if o.startswith(("BR(mu->", "CR(mu->", "BR(mu-", "BR(mu+")):
        return MU_SCALE
    return OTHER_SCALE


_DECAY = re.compile(r"^[A-Za-z_0-9<>/]*\(([^-]+?)[-+]?->([^,)]*)")
_LFV_PAIR = re.compile(r"emu|mue|etau|taue|mutau|taumu")
_SAME_SIGN = re.compile(r"(?:e|mu|tau)([+-])(?:\w*?)(?:e|mu|tau)\1")
_JMS_NAME = re.compile(r"^(?:[STV][18]?)?((?:nu|e|u|d)+)(?:LL|RR|LR|RL)?_(\d+)$|^(e)gamma_(\d\d)$")
_FIELDS = re.compile(r"nu|e|u|d")
# Observables and coefficients with no SM part, by sector: for them DsixTools needs no SM run (Runner.wet)
NO_SM_SECTORS = ("lfv", "bnv", "lnv")


def lfv_observable(obs):
    """True for a flavio observable whose amplitude comes only from coefficients that violate lepton flavour, with
    no SM part: a muon or a tau that decays or converts with no neutrino in the final state (mu->egamma, mu->eee,
    CR(mu->e, Au), tau->mumumu, tau->phimu), or a meson that decays to two charged leptons of different flavour
    (KL->emu,mue, B+->Kmutau, Bs->emu, J/psi->etau, Upsilon(1S)->mutaugamma). Decays of Z, W, h and t are not
    counted: flavio computes them from the SMEFT, not from the LEFT."""
    m = _DECAY.match(obs.replace(" ", ""))
    if not m:
        return False
    initial, final = m.groups()
    if "nu" in final or initial in ("Z", "W", "h", "H", "t"):
        return False
    if initial in ("mu", "tau"):
        return initial == "tau" or final.startswith("e")
    return bool(_LFV_PAIR.search(final))


def bnv_observable(obs):
    """True for an observable of baryon-number violation (a proton or a neutron that decays), with no SM part.
    flavio 2.7 has none; kept so that such observables need no SM run once they exist."""
    m = _DECAY.match(obs.replace(" ", ""))
    return bool(m) and m.group(1) in ("p", "n", "p+", "n0")


def lnv_observable(obs):
    """True for an observable of lepton-number violation (two charged leptons of the same charge in the final state,
    or neutrinoless double beta decay), with no SM part. flavio 2.7 has none."""
    o = obs.replace(" ", "")
    if "0nubb" in o or "0nu2beta" in o:
        return True
    m = _DECAY.match(o)
    return bool(m) and bool(_SAME_SIGN.search(m.group(2)))


def no_sm_sectors(observables):
    """The sectors (``NO_SM_SECTORS``) of the observables when every one of them has no SM part, else None: then a
    run of DsixTools needs no SM run, only the coefficients of those sectors (``no_sm_coefficient``)."""
    out = set()
    for o in observables or ():
        k = next((x for x, f in (("lfv", lfv_observable), ("bnv", bnv_observable), ("lnv", lnv_observable))
                  if f(o)), None)
        if k is None:
            return None
        out.add(k)
    return frozenset(out) or None


def bnv_coefficient(name):
    """True for a coefficient of the LEFT (WCxf, JMS) that violates baryon number: three kinds of fields (SduuLL,
    SuddLL, ...); in that basis they violate lepton number too (Delta B = Delta L = 1), and are its only ones."""
    m = _JMS_NAME.match(name)
    return bool(m) and not m.group(3) and len(_FIELDS.findall(m.group(1))) == 3 and len(m.group(2)) == 4


def no_sm_coefficient(name, sectors):
    """True when the coefficient belongs to one of ``sectors`` (lfv, bnv, lnv): no SM part."""
    return ("lfv" in sectors and lfv_coefficient(name)) or (bool({"bnv", "lnv"} & set(sectors))
                                                            and bnv_coefficient(name))


def lfv_coefficient(name):
    """True for a coefficient of the LEFT (WCxf name, WET basis JMS) that violates lepton flavour, counted on the
    charged leptons and the neutrinos together: VeeLL_1112, VeuLL_1211, egamma_12, VnueduLL_2111. Such a coefficient
    has no SM part, so a run of DsixTools needs no SM run to subtract when only these are wanted. Operators that
    violate baryon number (three kinds of fields) are not counted."""
    m = _JMS_NAME.match(name)
    if not m:
        return False
    if m.group(3):                                   # the dipole of the charged leptons
        return m.group(4)[0] != m.group(4)[1]
    codes, idx = _FIELDS.findall(m.group(1)), m.group(2)
    if len(idx) == 2:
        fields = codes * 2 if len(codes) == 1 else None
    elif len(codes) == 1:
        fields = codes * 4
    elif len(codes) == 2:
        fields = [codes[0], codes[0], codes[1], codes[1]]
    elif len(codes) == 4:
        fields = codes
    else:
        fields = None
    if fields is None or len(fields) != len(idx):
        return False
    lep = [i for i, f in enumerate(fields) if f in ("nu", "e")]
    barred = sorted(idx[i] for i in lep if i % 2 == 0)
    plain = sorted(idx[i] for i in lep if i % 2 == 1)
    return barred != plain


def scales_for(observables, low_scale=None):
    """{observable: scale}; ``low_scale`` (GeV) puts every observable at that scale."""
    return {o: (float(low_scale) if low_scale else observable_scale(o)) for o in observables}


def scale_key(scale):
    """The name of the file (and of the key) of one low scale: 'left_1p8' for 1.8 GeV."""
    return "left_" + f"{float(scale):g}".replace(".", "p").replace("-", "m")


def server_script_text(dsix_dir, session_dir, stale_after=300, abort_on_fix=True):
    """wolframscript of a persistent kernel with DsixTools loaded once. Requests are files in ``session_dir`` as for
    the Matchete kernel (``matchete.server_script_text``): ``req/<id>.req`` holds <|"dir" -> folder, "scales" -> {..},
    "names" -> {..}|>; the kernel reads the input files of that folder (Options.dat, WCsInput-SMEFT.dat, SMInput.dat),
    runs RunDsixTools and writes the LEFT at each scale as a WCxf file (WET, JMS basis) ``<name>.json``, then writes
    the status line to ``res/<id>.res``. The WCxf files are written here with full machine precision: DsixTools' own
    exports print 7 significant digits (a number above 1e-5 in fixed notation keeps only 6 decimals), too few to
    subtract the SM part. They are built exactly as DsixTools' LEFTrunnerExport["JSON", ...] builds its file (names
    WCXFStringLEFT of the parameters from LG on, values ToIndependentSingle at the scale), inside DsixTools' private
    context."""
    d = Path(dsix_dir).resolve().as_posix()
    sd = Path(session_dir).resolve()
    return "\n".join([
        "$HistoryLength = 0;",
        f'Get["{d}/DsixTools.m"];',
        'Begin["DsixTools`Private`"];',
        "hmLEFTjson[file_, scale_] := Module[{data, last, names, vals},",
        "  If[!ValueQ[ParametersLEFTInd], ParametersLEFTInd = ToIndependentSingle /@ ParametersLEFT];",
        "  data = N[LEFTrun /@ ParametersLEFTInd /. \\[Mu] -> scale];",
        "  last = First[LEFTFindParameter[Md[3, 3]]];",
        "  names = WCXFStringLEFT /@ ParametersLEFT[[First[LEFTFindParameter[LG]] ;; -1]];",
        "  vals = Table[If[NumericQ[data[[i + last]]] && data[[i + last]] != 0,",
        "    names[[i]] -> {Re[data[[i + last]]], Im[data[[i + last]]]}, Nothing], {i, Length[names]}];",
        '  Export[file, <|"eft" -> "WET", "basis" -> "JMS", "scale" -> scale, "values" -> Association[vals]|>,',
        '    "RawJSON"]];',
        "End[];",
        f'hmReqDir = "{(sd / "req").as_posix()}"; hmResDir = "{(sd / "res").as_posix()}"; '
        f'hmQuit = "{(sd / "quit").as_posix()}"; hmAlive = "{(sd / "alive").as_posix()}";',
        f"hmStale = {int(stale_after)};",
        "hmAliveQ[] := Quiet@Check[UnixTime[] - UnixTime[FileDate[hmAlive]] < hmStale, True];",
        "hmRun[spec_] := Module[{status},",
        '  SetDirectory[spec["dir"]];',
        '  Print["HEPMATE_DSIX_BEGIN ", spec["dir"]];',
        '  status = CheckAbort[',
        '    hmT = AbsoluteTime[];',
        "    hmFixed = {}; " + _BEFORE_READ,
        '    ReadInputFiles["Options.dat", "WCsInput-SMEFT.dat", "SMInput.dat", "SMEFT"];',
        "    " + _AFTER_READ,
        # ReadInputFiles fills InputValues but not the input of the SMEFT running, which DsixTools sets when it is
        # loaded and which a run with methods 1 and 2 overwrites: without this, every later run of the kernel would
        # repeat the input of the first one (DsixTools 2.1, dsixtools.read_once)
        "    DsixTools`Private`InitializeSMEFTrunnerInput; DsixTools`Private`InitializeEWmatcherInput;",
        "    DsixTools`Private`InitializeLEFTrunnerInput;",
        '    Print["HEPMATE_DSIX_READ ", Round[AbsoluteTime[] - hmT, 0.01]]; hmT = AbsoluteTime[];',
        "    " + _REPORT_FIX, "    If[hmFixed =!= {}, Abort[]];" if abort_on_fix else "",
        "    RunDsixTools;",
        '    Print["HEPMATE_DSIX_RUN ", Round[AbsoluteTime[] - hmT, 0.01]]; hmT = AbsoluteTime[];',
        '    Do[DsixTools`Private`hmLEFTjson[spec["names"][[i]] <> ".json", spec["scales"][[i]]],',
        '      {i, Length[spec["scales"]]}];',
        '    Print["HEPMATE_DSIX_EXPORT ", Round[AbsoluteTime[] - hmT, 0.01]];',
        '    "HEPMATE_DSIX_FINISHED",',
        '    If[hmFixed =!= {}, "HEPMATE_DSIX_INPUT_FIXED", "HEPMATE_DSIX_ABORTED"]];',
        "  ResetDirectory[];",
        "  status];",
        "hmServe[] := Module[{fs, f, spec, rf, tmp, status, idle = 0.02},",
        "  While[True,",
        '    If[FileExistsQ[hmQuit] || !hmAliveQ[], Print["HEPMATE_QUIT"]; Quit[]];',
        '    fs = Sort@FileNames["*.req", hmReqDir];',
        "    If[fs === {}, Pause[idle]; idle = Min[1.5 idle, 0.25],",
        "      idle = 0.02; f = First[fs]; spec = Quiet@Check[Get[f], $Failed]; DeleteFile[f];",
        '      status = If[AssociationQ[spec], hmRun[spec], "HEPMATE_ERROR request"];',
        '      rf = FileNameJoin[{hmResDir, FileBaseName[f] <> ".res"}]; tmp = rf <> ".tmp";',
        '      Export[tmp, status <> "\\n", "Text"]; RenameFile[tmp, rf];',
        '      Print["HEPMATE_DONE ", FileBaseName[f]];',
        "      ClearSystemCache[]]]];",
        'Print["HEPMATE_READY ", Round[AbsoluteTime[]]];',
        "hmServe[];",
        ""])


def read_left_json(path):
    """The WCxf file of the kernel -> (scale, {name: complex}). Values are [re, im] (the kernel) or a number or
    {"Re": .., "Im": ..} (WCxf as DsixTools' own export writes it)."""
    import json
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for k, v in (d.get("values") or {}).items():
        if isinstance(v, (list, tuple)):
            out[k] = complex(float(v[0]), float(v[1]) if len(v) > 1 else 0.0)
        elif isinstance(v, dict):
            out[k] = complex(float(v.get("Re", 0.0)), float(v.get("Im", 0.0)))
        else:
            out[k] = complex(float(v), 0.0)
    return float(d.get("scale")), out


def new_physics(point, sm, cut=PRECISION_CUT):
    """{name: complex} of the point minus the SM run; entries whose difference is below ``cut`` times the SM value
    (numerical noise of the two runs) are left out. -> (values, number of entries left out)."""
    out, noise = {}, 0
    for k in set(point) | set(sm):
        p, s = point.get(k, 0j), sm.get(k, 0j)
        d = p - s
        if d == 0:
            continue
        if s != 0 and abs(d) <= cut * abs(s):
            noise += 1
            continue
        out[k] = d
    return out, noise


class RunnerError(RuntimeError):
    """DsixTools could not run a point (the message says why; ``log`` is the kernel log)."""
    def __init__(self, msg, log=None):
        super().__init__(msg)
        self.log = log


class Runner:
    """DsixTools in a persistent Mathematica kernel, for the EFT chain of a scan, a fit, a profile or of
    'hepmate flavio': ``wet(coefficients, uv_scale, scales)`` -> ({scale: {WCxf name: complex}}, info) with the LEFT
    (WET, JMS basis, new physics only) at each scale. Two runs per point: the point and the SM (cached per UV
    scale)."""

    def __init__(self, dsix_dir, wolframscript, workdir, sm_input=None, ew_scale=91.1876, recycle_after=None,
                 timeout=None, start_timeout=None, nice=None, session=None):
        from . import matchete as mt
        self.dsix_dir, self.workdir = Path(dsix_dir), Path(workdir)
        self.sm_input = Path(sm_input) if sm_input else self.dsix_dir / "IO" / "SMInput.dat"
        self.ew_scale, self.timeout = float(ew_scale), timeout
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.session = session
        # the known problems of DsixTools 2.1 that this copy still has (hepmate.limitations.applies: None is
        # "cannot tell", taken as present): a run whose input DsixTools "fixed" is not used only while the fix
        # rescales coefficients, and points with C_Hl1 != C_Hl3 are marked only while the matching mixes them up
        from .. import limitations as lim
        self.input_fix_bug = lim.applies("dsixtools.input_fix", self.dsix_dir) is not False
        self.chl1_bug = lim.applies("dsixtools.chl1_matching", self.dsix_dir) is not False
        if self.session is None:
            script = self.workdir / "run_dsixtools_server.wls"
            script.write_text(server_script_text(self.dsix_dir, self.workdir / "session",
                                                 abort_on_fix=self.input_fix_bug), encoding="utf-8")
            self.session = mt.Session(wolframscript, script.resolve(), self.workdir, self.workdir / "session",
                                      recycle_after=recycle_after, start_timeout=start_timeout, nice=nice,
                                      log_name="dsixtools.log")
        # the SM run, per set of low scales: {"uv": its matching scale, "values": {scale: {name: complex}},
        # "shared": None (not checked yet), True (the same at every matching scale) or False (one per point)}
        self._sm = {}
        self.sm_runs = 0
        self.log = None              # log(text): the line that says whether the SM run is shared
        self.version = None

    def start(self):
        if not self.sm_input.is_file():
            raise RunnerError(tr("Cannot find {0} (the SM input of DsixTools)", self.sm_input))
        self.session.start()
        m = re.search(r"DsixTools\s+(\d+(?:\.\d+)+)", getattr(self.session, "header", "") or "")
        self.version = m.group(1) if m else None
        return self

    def close(self, kill=False):
        self.session.close(kill=kill)

    def _run(self, folder, wcs_text_, uv, scales):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        names = [scale_key(s) for s in scales]
        for n in names:
            (folder / f"{n}.json").unlink(missing_ok=True)
        (folder / "WCsInput-SMEFT.dat").write_text(wcs_text_, encoding="utf-8")
        # the LEFT runs a little below the lowest scale asked for: evaluating it exactly at the end of its range
        # (log10(1 GeV) = 0) gave InterpolatingFunction::dmval messages (9 Dec 2026)
        low = LOW_MARGIN * min(scales)
        (folder / "Options.dat").write_text(options_text(uv, self.ew_scale, low), encoding="utf-8")
        shutil.copy(self.sm_input, folder / "SMInput.dat")
        spec = ('<|"dir" -> "' + folder.resolve().as_posix() + '", "scales" -> {'
                + ", ".join(f"{float(s):.10g}" for s in scales) + '}, "names" -> {'
                + ", ".join(f'"{n}"' for n in names) + "}|>\n")
        from . import matchete as mt
        try:
            text, seconds, _ = self.session._request(spec, self.timeout)
        except mt.SessionError as e:
            raise RunnerError(tr("DsixTools: {0}", e), str(self.session.log)) from None
        status = text.strip()
        if status == INPUT_FIXED:
            raise RunnerError(tr("DsixTools reported an error in its input and changed it; with DsixTools 2.1 that "
                                 "change rescales coefficients, so the point is not used (dsixtools.input_fix)"),
                              str(self.session.log))
        if status != "HEPMATE_DSIX_FINISHED":
            raise RunnerError(tr("DsixTools did not finish ({0})", status or "?"), str(self.session.log))
        out = {}
        for s, n in zip(scales, names):
            f = folder / f"{n}.json"
            if not f.is_file():
                raise RunnerError(tr("DsixTools wrote no LEFT file at {0:g} GeV", s), str(self.session.log))
            out[float(s)] = read_left_json(f)[1]
        return out, seconds

    def wet(self, coefficients, uv_scale, scales, no_sm=None):
        """``coefficients``: Matchete's {"name[i, j, ...]": [re, im]}. -> ({scale: {name: complex}}, info).
        ``no_sm``: sectors (``no_sm_sectors`` of the observables: lfv, bnv, lnv) whose coefficients have no SM part:
        only those coefficients are returned and no SM run is made, half the time."""
        uv = float(uv_scale)
        if not uv > self.ew_scale:
            raise RunnerError(tr("DsixTools: the matching scale ({0:g} GeV) must be above the electroweak scale "
                                 "({1:g} GeV)", uv, self.ew_scale))
        scales = sorted({float(s) for s in scales})
        coeffs = parse_coefficients({"coefficients": coefficients})
        text, n = wcs_text(coeffs)
        point, secs = self._run(self.workdir / "point", text, uv, scales)
        out, noise = {}, 0
        if no_sm:
            for s in scales:
                out[s] = {k: v for k, v in point[s].items() if no_sm_coefficient(k, no_sm)}
            info = {"n_input": n, "below_precision": 0, "dsixtools_seconds": secs, "dsixtools_version": self.version,
                    "sm_shared": None, "no_sm_sectors": sorted(no_sm)}
        else:
            sm, sm_secs = self._sm_part(uv, scales)
            secs += sm_secs
            for s in scales:
                out[s], k = new_physics(point[s], sm[s])
                noise += k
            info = {"n_input": n, "below_precision": noise, "dsixtools_seconds": secs,
                    "dsixtools_version": self.version, "sm_shared": self._sm[tuple(scales)]["shared"]}
        if self.chl1_bug and chl1_differs(coeffs):
            info["limitations"] = ["dsixtools.chl1_matching"]
        return out, info

    def _sm_part(self, uv, scales):
        """The SM run for these low scales -> ({scale: {name: complex}}, seconds spent now). The first one is kept; at
        the first point with another matching scale the SM run is made again and compared: if every entry agrees
        within PRECISION_CUT the kept one serves the whole run, else every point gets its own."""
        key = tuple(scales)
        e = self._sm.get(key)
        if e is not None and (e["shared"] is True or e["uv"] == uv):
            return e["values"], 0.0
        values, secs = self._run(self.workdir / "sm", SM_ONLY_WCS, uv, scales)
        self.sm_runs += 1
        if e is None:
            self._sm[key] = {"uv": uv, "values": values, "shared": None}
            return values, secs
        if e["shared"] is None:
            same = all(agree(e["values"][s], values[s]) for s in scales)
            e["shared"] = same
            if self.log:
                self.log(tr("  DsixTools: the SM part is the same at {0:g} and {1:g} GeV: computed once for the whole "
                            "run", e["uv"], uv) if same else
                         tr("  DsixTools: the SM part changes with the matching scale ({0:g} and {1:g} GeV): one SM run "
                            "per point", e["uv"], uv))
            if same:
                return e["values"], secs
        e["uv"], e["values"] = uv, values
        return values, secs


def agree(a, b, cut=PRECISION_CUT):
    """Two runs of the LEFT ({name: complex}) agree entry by entry within ``cut`` of the larger value."""
    for k in set(a) | set(b):
        x, y = a.get(k, 0j), b.get(k, 0j)
        if abs(x - y) > cut * max(abs(x), abs(y)):
            return False
    return True
