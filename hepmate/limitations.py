"""Known limitations of the programs that HEPmate drives: one registry, one way to warn.

Every entry has a stable identifier (``program.what``), a severity and what HEPmate does about it; each one has a
section of the same name in ``docs/known-limitations.md`` (``<a id="...">``), and a test keeps the two in step.

Severities:
  stop           the program cannot do it correctly: HEPmate refuses, with the reason;
  unreliable     the program gives a number, but it is known to be wrong or not validated there;
  approximation  valid within a known approximation of the program;
  environment    installation or compilation of the program.

What HEPmate does (``handling``):
  stops          refuses before running the program;
  warns          a ⚠ line and an entry in ``limitations`` of summary.json (``warn``);
  works_around   HEPmate avoids the problem (a setting, a second run, a fix of its own copy) and says so;
  documented     only the document: there is no reliable way to detect it.

A warning is printed once per process, as ``⚠ [id] message (docs/known-limitations.md#id)``, and recorded in the
step's summary.json under ``limitations`` (a list of {id, severity, message, doc, detail}), which the assistant gets
with every summary. ``for_model`` lists, from the YAML alone, the limitations that can affect a model (``hepmate
check`` and ``hepmate status``).

A limitation that a program may fix in a later version carries a ``signature``: a file of the program's folder and a
piece of its text that is there while the problem is. ``applies`` reads the installed copy: when the file is there
without that text, the program has been fixed and ``warn`` says nothing (``hepmate doctor --json`` lists those
under ``limitations_fixed``; its text says nothing). ``fixed_in``
(the first version without the problem) does the same from the version of the program, when it is known. A limitation
without either always applies.
"""
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from .i18n import t as tr

DOC = "docs/known-limitations.md"
SEVERITIES = ("stop", "unreliable", "approximation", "environment")
HANDLING = ("stops", "warns", "works_around", "documented")
NEAR_DEGENERATE = 1e-6      # relative difference of two heavy masses below which Matchete is flagged (decision 8 Dec 2026)
ZPRIME_INVISIBLE = 0.10     # fraction of the Z' width into nu nu and x x above which zprime.invisible is flagged
GOLDSTONE_MASS = 1e-3       # GeV: a Goldstone of a global symmetry heavier than this in SPheno's spectrum is flagged
LIGHT_STATE = 5.28          # GeV (the B meson): a new boson lighter than this makes FlavorKit's observables unreliable


@dataclass(frozen=True)
class Limitation:
    id: str
    program: str
    severity: str
    handling: str
    message: str            # English; translated by message()
    signature: tuple = None  # (file in the program's folder, text found there while the problem is there)
    fixed_in: str = None     # first version of the program without the problem


_L = [
    # --- SARAH and the SPheno code it writes ---
    Limitation("spheno.lto3l", "SARAH/SPheno", "unreliable", "warns",
               "SPheno's BR(l->3l) is not reliable; use the values of the EFT chain (flavio) instead."),
    Limitation("spheno.bsnunu", "SARAH/SPheno", "unreliable", "warns",
               "BR(B->X_s nu nu) and BR(K->pi nu nu) of SPheno (FlavorKit) are wrong when a new field couples quarks to "
               "leptons at tree level (leptoquarks): the generated low-energy code drops the SM loops (boxes and "
               "penguins) of an operator as soon as it has a tree-level contribution, also for b -> s l l and "
               "Delta F = 2 (SARAH 4.15, epsTree); use the EFT chain (flavio)"),
    Limitation("spheno.majoron", "SPheno", "unreliable", "warns",
               "SPheno's two-loop corrections to the Higgs masses do not keep a Goldstone boson of a global symmetry "
               "broken by the VEVs (a Majoron, an axion) massless, and HEPmate turns them off for such models "
               "(SPHENOINPUT 7 = 1); at one loop it stays massless up to rounding, but a negative rounding error "
               "(-4e-6 GeV^2 for the DFSZ axion) stops SPheno: then only tree-level masses (SPHENOINPUT 55 = 0) work"),
    Limitation("spheno.sm_inputs", "SPheno", "unreliable", "warns",
               "the spectrum does not reproduce the SM masses given as input: the masses of the top, the bottom or "
               "the tau from its Yukawas and VEVs, or m_W from g2 and the VEVs, are off by more than a factor 2 "
               "(10 % for m_W), or no CP-even scalar is within 10 GeV of 125 GeV. Apart from the last one (which can "
               "be the point chosen), this points to an error in the matching of the generated SPheno code or in "
               "the model; the numbers of this spectrum are not reliable"),
    Limitation("spheno.light_states", "SPheno", "unreliable", "warns",
               "SPheno's flavor observables (FlavorKit: blocks FlavorKitQFV, FlavorKitLFV, SPhenoLowEnergy) integrate "
               "out every new state at zero momentum: a new boson lighter than the B meson enters as 1/m^2, and those "
               "observables are not reliable (a massless axion gave BR(B_s->mu mu) above 1)"),
    Limitation("spheno.splittings", "SPheno", "unreliable", "warns",
               "the mass splitting inside an SU(2) multiplet of fermions is a loop effect below SPheno's precision "
               "(69 MeV instead of about 165 MeV for a Y = 0 triplet of 1 TeV): give it in sarah.spheno.mass_splittings "
               "for dark matter"),
    Limitation("spheno.ckm_vector_like", "SPheno", "unreliable", "warns",
               "with vector-like quarks SPheno reproduces the quark masses but not necessarily the CKM matrix"),
    Limitation("spheno.cp_phases", "SPheno", "unreliable", "works_around",
               "SARAH's SPheno ignores the imaginary parts of the inputs unless MODSEL 5 = 2"),
    Limitation("spheno.heavy_neutrinos", "SPheno", "unreliable", "works_around",
               "with SPHENOINPUT 57 = 1 SPheno replaces heavy-neutrino masses and mixing by one-loop ones that can be zero"),
    Limitation("spheno.loop_decays", "SPheno", "unreliable", "works_around",
               "SARAH's code for the one-loop decays stopped SARAH for a real scalar and SPheno with a division by "
               "zero in some models; HEPmate does not generate it (it reads the tree-level decays)"),
    Limitation("spheno.zgamma", "SPheno", "approximation", "warns",
               "SPheno does not compute h -> Z gamma: HiggsTools gets the SM value"),
    Limitation("spheno.hgg", "SPheno", "unreliable", "works_around",
               "with SPHENOINPUT 522 = 1 (SARAH's default) SPheno's effective hgg coupling is about 2 % above 1 even "
               "without new colored states, because the loop of the b quark takes the Yukawa coupling at the Higgs "
               "mass with the mass m_b(m_b); HEPmate sets 522 = 0"),
    Limitation("spheno.filenames", "SPheno", "environment", "works_around",
               "SPheno keeps only 120 characters of a file name"),
    Limitation("spheno.ifort", "SPheno", "environment", "works_around",
               "the Makefile of SPheno 4.0.5 and 4.0.8 names ifort as the Fortran compiler"),
    Limitation("sarah.possible_terms", "SARAH", "approximation", "documented",
               "CheckModel[] (PossibleTerms) is not reliable for non-supersymmetric models: it can report terms that "
               "are zero or not Lorentz invariant as missing"),
    Limitation("sarah.block_names", "SARAH", "stop", "stops",
               "SARAH localizes the symbols s1 to s6, fin, iteration and starttime with Block[] while it computes the "
               "vertices (MakeVertexList): a particle, field or coupling with one of these names gets no vertex at all, "
               "and SPheno then has no coupling of it, with no error; HEPmate refuses these names"),
    Limitation("sarah.complex_matrices", "SARAH", "stop", "works_around",
               "the SPheno code of SARAH 4.15.5 reads the imaginary part of a non-square complex matrix (a Yukawa of two new "
               "fermions with the three lepton doublets, say) as a square one, and SPheno stops while reading the input; HEPmate "
               "corrects the size in its copy of the code before compiling"),
    Limitation("spheno.no_couplings", "SARAH/SPheno", "unreliable", "warns",
               "the generated SPheno code has no coupling of a new state: SPheno treats it as a free particle (no "
               "decays, no loop corrections to its mass, no contribution to any observable), so the numbers that "
               "involve it are not reliable; check the names the model gives SARAH"),
    Limitation("sarah.calchep_hang", "SARAH", "unreliable", "warns",
               "MakeCHep[] did not end on a model with charged singlet scalars (Zee-Babu): Part 1 of {} while writing "
               "the scalars, then an endless cascade of string errors"),
    Limitation("sarah.micromegas_drivers", "SARAH/micrOMEGAs", "environment", "warns",
               "SARAH writes its CalcOmega programs for micrOMEGAs 5 only: they do not compile with micrOMEGAs 7.1, "
               "probably not with 6"),
    # --- micrOMEGAs and MadGraph ---
    Limitation("micromegas.gcc14", "micrOMEGAs", "environment", "works_around",
               "CalcHEP inside micrOMEGAs 5.3.41 does not compile with GCC 14 or later"),
    Limitation("madgraph.param_card", "MadGraph", "unreliable", "works_around",
               "MadGraph cannot read SPheno's DECAY1L or repeated DECAY blocks, and takes the UFO default for a "
               "missing block"),
    Limitation("madgraph.gfortran15", "MadGraph", "environment", "works_around",
               "gfortran 15 rejects old Fortran formats of MadGraph 3.5 and earlier at run time"),
    # --- HiggsTools, Z'-explorer ---
    Limitation("higgstools.bindings", "HiggsTools", "environment", "works_around",
               "built with scikit-build 1.0, HiggsTools may install without its Python bindings"),
    Limitation("higgstools.charged_production", "HiggsTools", "approximation", "warns",
               "SPheno writes no production cross sections of charged scalars: HiggsBounds gets zero, so no limit "
               "from their direct production"),
    Limitation("zprime.out_of_range", "Z'-explorer", "approximation", "warns",
               "outside the mass range of a search Z'-explorer gives S = 0 for it without any message: that search "
               "sets no limit at this mass"),
    Limitation("zprime.invisible", "Z'-explorer", "approximation", "warns",
               "Z'-explorer has no limit on invisible or exotic Z' decays (nu nu, dark matter): they only widen the Z'"),
    Limitation("zprime.dijet_acceptance", "Z'-explorer", "unreliable", "warns",
               "the jj and bb limits of Z'-explorer are on sigma x A x BR (jj) and sigma x A x b-tagging efficiency x "
               "BR (bb), but it compares them with sigma x BR: S(jj) and above all S(bb) come out too large, so a "
               "verdict set by these channels can be a false exclusion",
               signature=("lib/program.cpp", "xsBRsim[11*r + 2]=sigmasim[r]*BR[12*r+1];//bb")),
    Limitation("zprime.leading_order", "Z'-explorer", "approximation", "documented",
               "Z'-explorer works at leading order, in the narrow-width approximation, without interference with "
               "Drell-Yan and at the tabulated mass nearest to M_Z'"),
    # --- Matchete and the EFT chain ---
    Limitation("matchete.heavy_vectors", "Matchete", "stop", "stops",
               "Matchete does not integrate out heavy vector bosons at one loop, and HEPmate's translation knows only "
               "the SM gauge group: models with other gauge groups are refused"),
    Limitation("matchete.near_degenerate", "Matchete", "unreliable", "warns",
               "two heavy masses nearly equal but not equal: Matchete's loop functions can lose precision or stop the "
               "kernel (recursion limit at a relative difference of 1e-16)"),
    Limitation("matchete.mathematica_version", "Matchete", "environment", "documented",
               "Matchete 0.6.1 was developed for Mathematica 14.0 and warns with earlier versions"),
    Limitation("matchete.weinberg_export", "Matchete", "approximation", "works_around",
               "ExportWCxf drops the Weinberg operator (it violates lepton number)"),
    Limitation("dsixtools.eevlr_slha", "DsixTools", "unreliable", "works_around",
               "DsixTools 2.1 writes the block WCeeVLR of its SLHA output (Output_EWmatcher.dat, "
               "Output_LEFTrunner.dat) with wrong entries: values of other operators at its positions",
               signature=("Package/output.m", 'WriteWC4F["WCeeVLR","neelr",LEFTFindParameter[LeeVLR]//First,5,0,')),
    Limitation("dsixtools.input_fix", "DsixTools", "unreliable", "works_around",
               "when DsixTools 2.1 finds an input that is not exactly Hermitian (even an imaginary part of 1e-28 that "
               "should be zero) it 'fixes' it and rescales the operators with four equivalent entries (C_ll, C_qq, "
               "C_uu, C_dd, C_ee): C_ee[2,2,2,3] becomes 5/4 of its value, C_ee[2,2,3,3] 7/4",
               signature=("Package/input.m",
                          "WCnew[2,2,2,3]->(CC[WC[2,2,3,2]]+CC[WC[3,2,2,2]]+WC[2,2,2,3]+WC[2,3,2,2])/2")),
    Limitation("dsixtools.chl1_matching", "DsixTools", "unreliable", "warns",
               "DsixTools 2.1 uses C_Hl3 in place of C_Hl1 in the matching onto the LEFT (Package/tools.m, "
               "SMEFTChangeBasis): the Z couplings of left-handed leptons and neutrinos are wrong where C_Hl1 differs "
               "from C_Hl3, which changes for example mu->3e, mu-e conversion and tau->3e",
               signature=("Package/tools.m", "MCHl1New=ELh.MCHl3AtScale.EL"), fixed_in="2.1.1"),
    Limitation("dsixtools.read_once", "DsixTools", "unreliable", "works_around",
               "in a kernel where DsixTools 2.1 has already run with NDSolve or the leading log, ReadInputFiles no "
               "longer reaches the SMEFT running: later runs repeat the input of the first one"),
    Limitation("dsixtools.evolution_matrix", "DsixTools", "unreliable", "works_around",
               "DsixTools 2.1 with the evolution matrix (RGE method 3) stopped with NDSolve::ndsz at the electroweak "
               "scale and gave coefficients of order 1e20 in every run tried outside HEPmate's runner"),
    Limitation("smelli.scope", "smelli", "approximation", "documented",
               "smelli has no dark-matter data and no direct searches, and its absolute p-values are dominated by "
               "known SM tensions"),
]
REGISTRY = {x.id: x for x in _L}
assert len(REGISTRY) == len(_L)
for _x in _L:
    assert _x.severity in SEVERITIES and _x.handling in HANDLING, _x.id

_shown = set()


def doc_link(lid):
    return f"{DOC}#{lid}"


def message(lid, detail=None):
    """The translated message of a limitation, with an optional detail (already translated) after a colon."""
    m = tr(REGISTRY[lid].message)
    return f"{m}: {detail}" if detail else m


def entry(lid, detail=None):
    """{id, severity, message, doc, detail} for summary.json."""
    x = REGISTRY[lid]
    e = {"id": lid, "severity": x.severity, "message": message(lid), "doc": doc_link(lid)}
    if detail:
        e["detail"] = str(detail)
    return e


def line(lid, detail=None):
    return f"⚠ [{lid}] {message(lid, detail)} ({doc_link(lid)})"


_VERSION = re.compile(r"\d+(?:\.\d+)*")


def _version_key(text):
    m = _VERSION.search(str(text or ""))
    return tuple(int(x) for x in m.group(0).split(".")) if m else None


def applies(lid, program_dir=None, version=None):
    """Whether the installed program still has the problem: True, False (fixed: the file of the signature is there
    without its text, or the version is ``fixed_in`` or later) or None (cannot tell: no signature or version, or the
    file is missing). ``warn`` treats None as True."""
    x = REGISTRY[lid]
    if x.signature and program_dir:
        f = Path(program_dir) / x.signature[0]
        try:                                  # read every time: a few kB, and a copy can be fixed at any moment
            return x.signature[1] in f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    if x.fixed_in and version:
        have, fixed = _version_key(version), _version_key(x.fixed_in)
        if have and fixed:
            return have < fixed
    return None


def fixed(programs):
    """[(id, reason)] of the limitations whose program, as installed, no longer has the problem. ``programs``:
    {program name as in the registry: (folder or None, version or None)}."""
    out = []
    for x in _L:
        d, v = programs.get(x.program, (None, None))
        if (x.signature or x.fixed_in) and applies(x.id, d, v) is False:
            out.append((x.id, tr("{0} no longer contains the code of the problem", x.signature[0])
                        if x.signature and d and (Path(d) / x.signature[0]).is_file()
                        else tr("version {0} (fixed in {1})", v, x.fixed_in)))
    return out


def record(summary, lid, detail=None):
    """Add the limitation to ``summary['limitations']`` (once per id and detail); returns the entry."""
    e = entry(lid, detail)
    lst = summary.setdefault("limitations", []) if summary is not None else []
    if not any(o.get("id") == lid and o.get("detail") == e.get("detail") for o in lst):
        lst.append(e)
    return e


def warn(lid, summary=None, detail=None, out=None, indent="  ", program_dir=None, version=None):
    """Print the ⚠ line of a limitation (once per process for each id and detail) and record it in ``summary``;
    nothing when the installed program (``program_dir``, ``version``) no longer has the problem (``applies``)."""
    if applies(lid, program_dir, version) is False:
        return None
    e = record(summary, lid, detail)
    key = (lid, e.get("detail"))
    if key not in _shown:
        _shown.add(key)
        print(indent + line(lid, detail), file=out or sys.stderr)
    return e


def reset_shown():
    """Forget which warnings were printed (tests; every hepmate command, also those of the assistant, is its own
    process)."""
    _shown.clear()


# ------------------------------------------------------------------------------------------- detectors on outputs
def states_without_couplings(couplings_f90, names):
    """The names (SARAH mass states) that appear in no coupling of SARAH's Couplings_<Model>.f90 (the names of its
    couplings are cpl + the states of the vertex, as in cplFdFvs1lqL): [] when the file is not there. A name inside
    another name passes (a state called s and a coupling cplAhAhss), so this catches only a state with no coupling at
    all (15 Dec 2026: a leptoquark whose component was called s1, see sarah.block_names)."""
    from pathlib import Path
    try:
        text = Path(couplings_f90).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    cpls = set(re.findall(r"\bcpl[A-Za-z0-9]+", text))
    return [n for n in names if n and not any(n in c[3:] for c in cpls)]



_LTO3L = re.compile(r"^BR\((mu|tau)-?->(3(e|mu)|(e|mu)[+-](e|mu)[+-](e|mu)[+-])\)$")


def lto3l_names(names):
    """The ℓ -> 3ℓ observables of SPheno's FlavorKitLFV block among ``names`` (keys without spaces, as in
    summary.json and the scan columns: BR(mu->3e), BR(tau->3mu), BR(tau-->e-mu+mu-) ...)."""
    return [n for n in names if _LTO3L.match(re.sub(r"\s+", "", str(n)))]


def lto3l_in_text(text):
    """The ℓ -> 3ℓ observable names that occur in an expression (a likelihood datum or a derived column)."""
    flat = re.sub(r"\s+", "", str(text))
    return sorted({m.group(0) for m in re.finditer(r"BR\((?:mu|tau)-?->[^()]*\)", flat) if _LTO3L.match(m.group(0))})


def near_degenerate(masses, threshold=NEAR_DEGENERATE):
    """Pairs of heavy masses {name: value or list} whose relative difference is below ``threshold`` without being
    exactly equal (exactly equal masses are handled by Matchete's degenerate limits). -> [(a, b, relative difference)]."""
    flat = []
    for k, v in masses.items():
        vals = v if isinstance(v, (list, tuple)) else [v]
        for i, x in enumerate(vals):
            try:
                x = abs(float(x))
            except (TypeError, ValueError):
                continue
            if x > 0:
                flat.append((f"{k}[{i + 1}]" if len(vals) > 1 else k, x))
    out = []
    for i in range(len(flat)):
        for j in range(i + 1, len(flat)):
            (a, x), (b, y) = flat[i], flat[j]
            rel = abs(x - y) / max(x, y)
            if 0 < rel < threshold:
                out.append((a, b, rel))
    return out


def near_degenerate_point(model, values, point_name=None, threshold=NEAR_DEGENERATE):
    """The detail of matchete.near_degenerate for the Matchete values of one point (hepmate.steps.matchete.point),
    or None: the heavy masses of the model that are nearly, but not exactly, equal."""
    from .steps import matchete as mt
    try:
        heavy = {v["mass"] for v in mt._prepare(model).values()}
    except mt.Unsupported:
        return None
    near = near_degenerate({k: v for k, v in values.items() if k in heavy}, threshold)
    if not near:
        return None
    return "; ".join(f"{x} ~ {y} ({rel:.1e})" for x, y, rel in near) + (f", point {point_name}" if point_name else "")


def zprime_checks(res):
    """[(id, detail)] for a Z'-explorer result: the searches with no limit at this mass (when there is a verdict), a
    large invisible or exotic width, and a verdict set by the jj or bb search (``zprime.dijet_acceptance``). ``res``
    is the dict of hepmate.steps.zprime.evaluate (``in_range``, ``widths`` of partial_widths, ``judge``)."""
    from .steps.zprime import SEARCHES
    out = []
    judge = res.get("judge") or {}
    rng = res.get("in_range") or {}
    if judge.get("allowed") is not None and rng:
        missing = [c for c in SEARCHES if not rng.get(c)]
        if missing:
            out.append(("zprime.out_of_range", ", ".join(missing)))
    if judge.get("allowed") is not None and judge.get("channel_max") in ("jj", "bb"):
        out.append(("zprime.dijet_acceptance", f"S_max = {judge.get('S_max', 0):.3g} in {judge['channel_max']}"))
    w = res.get("widths") or {}
    total = w.get("total") or 0.0
    if total > 0:
        inv = float((w.get("channels") or {}).get("nunu", 0.0)) + float(w.get("xx", 0.0) or 0.0)
        if inv / total > ZPRIME_INVISIBLE:
            out.append(("zprime.invisible", f"{inv / total:.0%}"))
    return out


# ------------------------------------------------------------------------------------------- from the YAML
def _new_fields(model):
    from .analysis import sm_fields
    sm = set(sm_fields(model).values())
    return [f for f in model.fields.values() if f.name not in sm]


def _couples_to_leptons(model):
    """True when a declared term has a new field together with L or ec (LFV at one loop and ℓ -> 3ℓ in SPheno)."""
    from .analysis import sm_fields
    roles = sm_fields(model)
    leptons = {roles.get("L"), roles.get("ec")} - {None}
    new = {f.name for f in _new_fields(model)}
    for t in model.declared:
        names = {n for n, _ in t["fields"]}
        if names & leptons and names & new:
            return True
    return False


def lepton_flavours_coupled(model):
    """The lepton generations (1-based) that the couplings of new fields to L or ec reach with a non-zero value, at
    the base point or at any point of ``points:``; None when it cannot be told (then assume several). With one
    generation there is no lepton flavor violation, so ℓ -> 3ℓ is zero and spheno.lto3l does not matter."""
    import numpy as np
    from .analysis import sm_fields
    from . import params as pm
    roles = sm_fields(model)
    leptons = {roles.get("L"), roles.get("ec")} - {None}
    new = {f.name for f in _new_fields(model)}
    try:
        sp = pm.specs(model)
        values = [pm.read(model)] + [pm.read(model, point=p) for p in (model.points or {})]
    except Exception:
        return None
    gens = set()
    for t in model.declared:
        names = {n for n, _ in t["fields"]}
        if not (names & leptons and names & new):
            continue
        s = sp.get(t["coupling"])
        axes = [k for k, f in enumerate(s.fields) if f in leptons] if s and s.kind == "matrix" else []
        if not axes:                        # no lepton generation index (one-generation leptons): nothing to tell
            return None
        for vals in values:
            v = vals.get(t["coupling"])
            if v is None:
                return None
            for idx in np.argwhere(np.abs(np.asarray(v, dtype=complex)) > 0):
                gens.update(int(idx[k]) + 1 for k in axes)
    return gens


def lfv_possible(model):
    """True unless the new fields couple to a single lepton generation (or to none)."""
    if not _couples_to_leptons(model):
        return False
    g = lepton_flavours_coupled(model)
    return g is None or len(g) > 1


# below this a branching ratio of SPheno is numerical noise, far below any measurement (a vector-like lepton coupled
# only to the muon gave BR(tau -> 3mu) = 4e-32 and the warning, 15 Dec 2026)
LTO3L_NOISE = 1e-20


def lto3l_nonzero(lfv):
    """The ℓ -> 3ℓ observables of SPheno's FlavorKitLFV block above the numerical noise (LTO3L_NOISE)."""
    out = []
    for n in lto3l_names(lfv):
        try:
            if abs(float(lfv[n])) > LTO3L_NOISE:
                out.append(n)
        except (TypeError, ValueError):
            out.append(n)                   # not a number: say it
    return out


def new_charged_states(model):
    """True when the model has a new electrically charged mass eigenstate (it enters h -> Z gamma at one loop)."""
    from .sarah_gen import bsm_states
    try:
        return any(st["charge"] != 0 for st in bsm_states(model))
    except Exception:
        return True                         # cannot tell: keep the note


def zgamma_relevant(model):
    """True when taking h -> Z gamma from the SM can change a result: a new charged state runs in its loop, or a new
    scalar with a VEV mixes with the Higgs. For a model with only neutral, VEV-less new states (singlet dark
    matter) the SM value is the model's at one loop, and spheno.zgamma is not worth a line (15 Dec 2026)."""
    from .analysis import sm_fields
    sm = set(sm_fields(model).values())
    if any(not f.is_fermion and f.sarah.get("vev") for f in model.fields.values() if f.name not in sm):
        return True
    return new_charged_states(model)


def couples_quarks_to_leptons(model):
    """True when a declared term has a new field together with a quark (Q, uc, dc) and a lepton (L, ec): a
    leptoquark-like coupling, which gives b -> s nu nu at tree level (spheno.bsnunu)."""
    from .analysis import sm_fields
    roles = sm_fields(model)
    leptons = {roles.get("L"), roles.get("ec")} - {None}
    quarks = {roles.get("Q"), roles.get("uc"), roles.get("dc")} - {None}
    new = {f.name for f in _new_fields(model)}
    for t in model.declared:
        names = {n for n, _ in t["fields"]}
        if names & leptons and names & quarks and names & new:
            return True
    return False


def splitting_fermions(model):
    """New fermion fields in SU(2) multiplets that hold a dark-matter candidate, when the YAML gives no
    sarah.spheno.mass_splittings (their splitting is a loop effect below SPheno's precision). -> sorted names."""
    sp = ((model.sarah or {}).get("spheno") or {})
    if sp.get("mass_splittings"):
        return []
    try:
        from .analysis import residual_symmetries, SM_QN, _qn
        from .sarah_gen_util import su2_dim
        r = residual_symmetries(model)
    except Exception:
        return []
    fermions = {f for sct in r["sectors"] for _, f, is_f in sct["candidates"] if is_f}
    sm_qn = set(SM_QN.values())             # three generations with SM quantum numbers (an SM lepton doublet with
    new = {f.name for f in _new_fields(model)  # a global charge, as in a Majoron model) are not a dark multiplet
           if not (f.gen == 3 and _qn(model, f) in sm_qn)}
    return sorted(f for f in fermions & new if su2_dim(model, model.fields[f]) >= 2)


def spectrum_limitations(model, masses, labels, goldstones=None):
    """[(id, detail)] read from an SPheno spectrum (``masses`` {pdg: mass}, ``labels`` {pdg: label}, as in
    hepmate.slha): ``spheno.majoron`` when the lightest physical CP-odd states that should be Goldstones of a global
    symmetry (``goldstones``, default sarah_gen.physical_goldstones) are not massless, ``spheno.light_states`` when a
    new boson (scalar or vector) is lighter than the B meson. Found on 11 Dec 2026: the singlet Majoron got 63 GeV at
    one loop, and the DFSZ axion, written with 1e-5 GeV, gave BR(B_s->mu mu)/SM = 8e12."""
    from .sarah_gen import physical_goldstones, plan
    from .split import for_sarah
    if goldstones is None:
        try:
            goldstones = physical_goldstones(model)
        except Exception:
            goldstones = 0
    try:
        bosons = {b.mass for b in plan(for_sarah(model)).scalar_blocks}
    except Exception:
        bosons = {"hh", "Ah", "Hpm"}
    sm = {1, 2, 3, 4, 5, 6, 11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25}

    def base(lab):
        return lab.rsplit("_", 1)[0] if re.search(r"_\d+$", lab) else lab

    out = []
    if goldstones:
        cp_odd = sorted((abs(m), labels[k]) for k, m in masses.items() if k in labels and base(labels[k]) == "Ah")
        heavy = [(m, lab) for m, lab in cp_odd[:goldstones] if m > GOLDSTONE_MASS]
        if heavy:
            out.append(("spheno.majoron", ", ".join(f"{lab} = {m:.4g} GeV" for m, lab in heavy)))
    light = sorted((abs(m), labels[k]) for k, m in masses.items()
                   if k in labels and abs(k) not in sm and abs(m) < LIGHT_STATE
                   and (base(labels[k]) in bosons or labels[k].startswith("V")))
    if light:
        out.append(("spheno.light_states", ", ".join(f"{lab} = {m:.3g} GeV" for m, lab in light)))
    return out


def _named_entries(text):
    """{name: value} of the entries 'i value # name' of the blocks at a scale (Q=), first occurrence: the running
    VEVs (vvSM in HMIX, the others in BSMPAR) as SPheno writes them."""
    out, scaled = {}, False
    for raw in text.splitlines():
        m = re.match(r"\s*Block\s+(\S+)(.*)", raw, re.I)
        if m:
            scaled = "Q=" in m.group(2)
            continue
        if raw.lstrip().upper().startswith("DECAY"):
            scaled = False
            continue
        if scaled and "#" in raw:
            tok = raw.split("#", 1)[0].split()
            name = raw.split("#", 1)[1].strip()
            if len(tok) == 2 and re.fullmatch(r"\w+", name):
                try:
                    out.setdefault(name, float(tok[1].replace("D", "E")))
                except ValueError:
                    pass
    return out


SM_FERMIONS = {"YuSM": ("m_t", 6, 172.5), "YdSM": ("m_b", 5, 4.18), "YeSM": ("m_tau", 7, 1.777)}


def sm_input_limitations(model, text, parsed=None):
    """[(id, detail)]: ``spheno.sm_inputs`` when an SPheno spectrum does not reproduce the SM inputs (the heaviest
    up quark, down quark and charged lepton from the Yukawas and the VEV of the doublet in their term, m_W from g2
    and the VEVs) or has no CP-even scalar near 125 GeV. Catches matching errors that give no message (10-11 Dec
    2026: the Yukawas of DFSZ matched to the wrong doublet, m_b = 0.85 GeV for 4.18; TanBeta of a type-I 2HDM read
    as v1/v2, a top Yukawa 5 times too large). Tolerances: a factor 2 for the fermions (running Yukawas at the scale
    of the spectrum against the inputs), 10 % for m_W, 10 GeV for m_h."""
    import cmath
    import numpy as np
    from . import slha
    from .sarah_gen import spheno_info, _yukawa_doublet, ew_vev_weights, for_sarah, plan
    s = parsed or slha.parse(text)
    try:
        m = for_sarah(model)
        info = spheno_info(m)
        weights = ew_vev_weights(m)
    except Exception:
        return []
    named = _named_entries(text)

    def vev(name):
        for key in (("vvSM", "v") if name == "v" else (name,)):
            if key in named:
                return named[key]
        return None

    vev_names = [n for n, _ in weights]
    bad = []
    for coupling, sm in info["sm_matched"]:
        if sm not in SM_FERMIONS:
            continue
        lab, idx, default = SM_FERMIONS[sm]
        re_ = s.matrix(coupling)
        if not re_:
            continue
        im_ = s.matrix("IM" + coupling) or [[0.0] * len(re_[0]) for _ in re_]
        y = np.array([[complex(a, b) for a, b in zip(r1, r2)] for r1, r2 in zip(re_, im_)])
        d = _yukawa_doublet(m, coupling, vev_names) or (vev_names[0] if vev_names else "v")
        v = vev(d)
        if v is None:
            continue
        pred = float(np.linalg.svd(y, compute_uv=False)[0]) * abs(v) / 2 ** 0.5
        ref = s.get("SMINPUTS", idx, default=default)
        if not ref or pred <= 0 or abs(cmath.log(pred / ref).real) > np.log(2):
            bad.append(f"{lab} = {pred:.4g} GeV from {coupling} and {d}, input {ref:.4g} GeV")
    g2 = s.get("GAUGE", 2)
    mw = s.get("MASS", 24)
    vs = [(vev(n), c) for n, c in weights]
    if g2 and mw and vs and all(v is not None for v, _ in vs):
        pred = abs(g2) / 2 * sum(c * v * v for v, c in vs) ** 0.5
        if abs(pred / mw - 1) > 0.10:
            bad.append(f"m_W = {pred:.4g} GeV from g2 and the VEVs, spectrum {mw:.4g} GeV")
    labels = slha.mass_labels(text)
    try:
        cp_even = {b.mass for b in plan(m).scalar_blocks} & {"hh"}
    except Exception:
        cp_even = {"hh"}
    hs = [abs(mass) for k, mass in s.masses().items()
          if k in labels and re.sub(r"_\d+$", "", labels[k]) in cp_even]
    if hs and min(abs(h - 125.0) for h in hs) > 10.0:
        near = min(hs, key=lambda h: abs(h - 125.0))
        bad.append(f"no CP-even scalar within 10 GeV of 125 GeV (closest {near:.4g} GeV)")
    return [("spheno.sm_inputs", "; ".join(bad))] if bad else []


def failure_limitations(model, lines, goldstones=None):
    """[(id, detail)] for an SPheno run that stopped (``lines``: its output): ``spheno.majoron`` when a model with a
    Goldstone of a global symmetry stopped on a negative mass squared of a CP-odd state at one loop (DFSZ, 11 Dec
    2026: OneLoopAh, m^2 = -32519 GeV^2 for the axion)."""
    lines = [str(x).strip() for x in lines]
    hits = []
    for i, ln in enumerate(lines):
        m = re.match(r"Warning from routine (OneLoopAh\w*)", ln)
        if m and any("negative mass squared" in x for x in lines[i + 1:i + 3]):
            mass = next((x.split(":", 1)[1].strip() for x in lines[i + 1:i + 5] if x.startswith("mass:")), None)
            hits.append(f"{m.group(1)}, m^2 = {float(mass):.6g} GeV^2" if mass else m.group(1))
    if not hits:
        return []
    if goldstones is None:
        from .sarah_gen import physical_goldstones
        try:
            goldstones = physical_goldstones(model)
        except Exception:
            goldstones = 0
    if not goldstones:
        return []
    return [("spheno.majoron", tr("SPheno stopped on a negative mass squared ({0}); a Goldstone at one loop is "
                                  "massless up to rounding: --set SPHENOINPUT.55=0 gives the tree-level spectrum",
                                  hits[-1]))]


def for_model(model):
    """[(id, detail)] of the limitations that can affect this model, from the YAML alone (no program is run)."""
    out = []
    from .steps import matchete as mt
    el = model.electric or {}
    sm_like = bool(el.get("Y_of") and el.get("T3_of"))      # without them the EFT chain and the Z' step do not apply
    extra = mt.extra_gauge_groups(model) if sm_like else []
    if not sm_like:
        pass
    elif extra:
        out.append(("matchete.heavy_vectors", ", ".join(extra)))
    else:
        try:
            vals, _ = mt.point(model)
            d = near_degenerate_point(model, vals)
            if d:
                out.append(("matchete.near_degenerate", d))
        except Exception:                     # not translatable to Matchete, or no point: nothing to say here
            pass
    try:
        from .sarah_gen import block_local_names
        clash = block_local_names(model)
        if clash:
            out.append(("sarah.block_names", ", ".join(clash)))
    except Exception:
        pass
    sarah = model.sarah or {}
    if lfv_possible(model):              # 15 Dec 2026: only when ℓ -> 3ℓ can be non-zero (several lepton flavors)
        out.append(("spheno.lto3l", None))
    if couples_quarks_to_leptons(model):        # every model gets SPheno code, with or without sarah.spheno
        out.append(("spheno.bsnunu", None))
    try:
        from .sarah_gen import physical_goldstones
        if physical_goldstones(model):
            out.append(("spheno.majoron", None))
    except Exception:
        pass
    if pole_masses_in_loops(model):        # the YAML puts back SARAH's default that HEPmate turns off
        out.append(("spheno.hgg", "SPHENOINPUT 522 = 1"))
    multi = splitting_fermions(model)
    if multi:
        out.append(("spheno.splittings", ", ".join(multi)))
    if sm_like and any(u != el.get("Y_of") for u in model.u1):
        out.append(("zprime.leading_order", None))
    return out


def pole_masses_in_loops(model):
    """Whether the YAML sets SPHENOINPUT 522 (PoleMassesInLoops) to a value other than 0 (HEPmate's default)."""
    inp = ((model.sarah or {}).get("spheno") or {}).get("input") or {}
    for b, entries in inp.items():
        if str(b).upper() == "SPHENOINPUT" and isinstance(entries, dict):
            for k, v in entries.items():
                if str(k).strip() == "522":
                    try:
                        return float(v) != 0
                    except (TypeError, ValueError):
                        return True
    return False


def model_entries(model):
    """for_model as summary entries (for --json)."""
    return [entry(lid, d) for lid, d in for_model(model)]


def render_for_model(model, entries=None, markdown=True):
    """The limitations of a model as text for check (Markdown) and status (plain); '' when there are none."""
    ents = model_entries(model) if entries is None else entries
    if not ents:
        return ""
    head = tr("Known limitations of the programs for this model (see {0}):", DOC)
    lines = ["", "## " + head.rstrip(":")] if markdown else [head]
    for e in ents:
        lines.append(("- ⚠ " if markdown else "  ⚠ ") + "[" + e["id"] + "] " + e["message"]
                     + (": " + e["detail"] if e.get("detail") else ""))
    return "\n".join(lines) + "\n"
