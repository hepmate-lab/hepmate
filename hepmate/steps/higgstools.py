"""HiggsTools step: HiggsBounds (searches for scalars) and HiggsSignals (measurements of the 125 GeV Higgs).

HiggsTools (HiggsPredictions, HiggsBounds-6, HiggsSignals-3) is a C++ library with a Python interface; it runs in
its own Python (``higgstools_python`` in workspace.yaml) through ``higgstools_run.py``, and reads its datasets
from the copies in ``tools/HiggsTools/hbdataset`` and ``tools/HiggsTools/hsdataset``.

Input. SPheno writes the HiggsBounds-5 data files (``effC.dat``, ``MH_GammaTot.dat``, ``BR_H_NP.dat``,
``BR_t.dat``, ``MHplus_GammaTot.dat``, ``BR_Hplus.dat``, ...) with ``SPHENOINPUT 76 = 2``, which ``hepmate spheno``
sets by default, in its working folder; ``hepmate spheno`` copies them to ``hb5/`` next to the spectrum. The SLHA
route of HiggsTools needs the blocks ``HiggsCouplingsBosons`` / ``HiggsCouplingsFermions``, which SARAH 4.15.1's
SPheno code (``SPHENOINPUT 520 = 1``) writes only for models with several neutral scalars (the MadGraph step leaves
them out of its param_card): the data files work for every model.

Conventions (decisions of 1 Dec 2026, after a probe with HiggsTools 1.3 on the Scotogenic model):
  * the effective couplings are SPheno's, normalised to the SM; the gg and gamma gamma ones are used as they are
    (``calcggH = calcHgamgam = False``), so loops of new particles count;
  * SPheno does not compute h -> Z gamma (0 in ``effC.dat``): it is set to the SM value and the output says so;
  * the theoretical uncertainty of the neutral masses (``dm``) is 2 GeV by default; HiggsSignals treats it as a
    flat window, so within it a shift of m_h costs nothing;
  * the HiggsSignals chi2 is compared with an SM-like scalar at 125.09 GeV: Delta chi2 = chi2(point) - chi2(SM);
  * the scalars passed are those of the data files, named ``hh``/``hh_k``/``Ah``/``Ah_k`` (neutral) and
    ``Hpm``/``Hpm_k`` (charged) in block MASS, in that order. Dark scalars with other names (eta in the Scotogenic
    model) are not in the files: they enter only through the decays of the Higgs bosons.
"""
import re
from pathlib import Path

from ..i18n import t as tr

MASS_UNC = 2.0          # GeV, theoretical uncertainty of the neutral masses passed to HiggsSignals
SM_MASS = 125.09        # GeV, mass of the SM reference of the HiggsSignals chi2
HB5_FOLDER = "hb5"      # next to the spectrum, in results/<Model>/spheno*/
# data files of SPHENOINPUT 76 = 2 that a run may leave in SPheno's folder (removed before each run, so that a
# file of an earlier run is never taken for this one)
HB5_FILES = ("MH_GammaTot.dat", "MHplus_GammaTot.dat", "BR_H_NP.dat", "BR_H_OP.dat", "BR_Hplus.dat", "BR_t.dat",
             "effC.dat", "LEP_HpHm_CS_ratios.dat", "LHC8_Hplus_hadCS.dat", "LHC13_Hplus_hadCS.dat", "CS_lep_hjZ_ratio.dat", "CS_lep_bbhj_ratio.dat",
             "CS_lep_tautauhj_ratio.dat", "CS_lep_hjhi_ratio.dat", "CS_tev_hj_ratio.dat", "CS_lhc7_hj_ratio.dat",
             "CS_lhc8_hj_ratio.dat")
VALIDATED = {"higgstools": "v1.3", "hbdataset": "v1.7", "hsdataset": "v1.1"}   # probe of 1 Dec 2026

_NEUTRAL = re.compile(r"^(hh|Ah)(?:_(\d+))?$")
_CHARGED = re.compile(r"^(Hpm)(?:_(\d+))?$")


def _columns(path):
    """Number of columns of the first data row of a HiggsBounds-5 file (0 if empty or missing)."""
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                return len(line.split())
    except OSError:
        pass
    return 0


def scalar_ids(spc_text, hb5_dir):
    """(neutral ids, charged ids) as strings, in the order of the HiggsBounds-5 files: the PDG codes that block
    MASS names hh, hh_k, then Ah, Ah_k (neutral) and Hpm, Hpm_k (charged). Raises ValueError if their number
    does not match the files (MH_GammaTot.dat has 1 + 2 n columns)."""
    from ..slha import mass_labels
    labels = mass_labels(spc_text)
    neutral, charged = [], []
    for pdg, lab in labels.items():
        m = _NEUTRAL.match(lab)
        if m:
            neutral.append(((0 if m.group(1) == "hh" else 1), int(m.group(2) or 0), pdg))
        m = _CHARGED.match(lab)
        if m and pdg > 0:
            charged.append((int(m.group(2) or 0), pdg))
    neutral = [str(p) for _, _, p in sorted(neutral)]
    charged = [str(p) for _, p in sorted(charged)]
    hb5 = Path(hb5_dir)
    n_files = (_columns(hb5 / "MH_GammaTot.dat") - 1) // 2
    c_cols = _columns(hb5 / "MHplus_GammaTot.dat")
    c_files = (c_cols - 1) // 2 if c_cols > 1 else 0
    if n_files != len(neutral) or c_files != len(charged):
        raise ValueError(tr("the HiggsBounds files have {0} neutral and {1} charged scalars, block MASS names {2} "
                            "({3}) and {4} ({5})", n_files, c_files, len(neutral), ", ".join(neutral) or "-",
                            len(charged), ", ".join(charged) or "-"))
    return neutral, charged


LIGHT_NEUTRINOS = (12, 14, 16)


def neutral_bsm_pdgs(model):
    """PDG codes of the new electrically neutral mass eigenstates of the model (those of ``bsm_states``)."""
    from ..sarah_gen import bsm_states
    try:
        return sorted({abs(int(p)) for st in bsm_states(model) if st["kind"] in ("scalar", "fermion")
                       and st["charge"] == 0 for p in st["pdg"]})
    except Exception:                                   # no symmetry breaking defined: no new invisible states
        return []


def invisible_brs(spc_text, neutral, neutral_bsm=()):
    """{id: BR(id -> invisible)} of the neutral scalars passed to HiggsTools, from the DECAY blocks of the spectrum.
    A final state is invisible when every daughter is a light neutrino or a new neutral state that SPheno gives a
    zero width (stable: the dark-matter candidate). SPheno's ``BR_H_NP.dat`` has 0 there (14 Dec 2026, singlet
    dark matter at m_S = 62 GeV: BR(h -> S S) = 2.3e-4 in the spectrum, 0 in the file), so HiggsTools saw h -> S S
    only as width of unknown decays and applied no limit on invisible decays. Only BRs above 0 are returned."""
    from ..slha import parse
    s = parse(spc_text)
    stable = {p for p in neutral_bsm if (s.decays.get(p) or {}).get("width") == 0.0}
    inv = set(LIGHT_NEUTRINOS) | stable
    out = {}
    for i in neutral:
        d = s.decays.get(int(i))
        if not d:
            continue
        br = sum(b for b, ids in d["channels"] if ids and all(abs(x) in inv for x in ids))
        if br > 0:
            out[str(i)] = float(br)
    return out


def higgs_mass(spc_text):
    """|mass| of PDG 25 in block MASS of a spectrum, or None."""
    from ..slha import parse
    m = parse(spc_text).masses().get(25)
    return abs(m) if m is not None else None


class HiggsSession:
    """HiggsTools kept open during a scan, a fit or a profile (``py_server.py`` with ``higgstools_run.py`` in the
    Python of HiggsTools): the datasets are loaded once, each point is one request (about 4 ms). One session is
    shared by the workers of a parallel run (requests go one at a time).

    ``point(spc, hb5_dir)`` -> (status, observables, info). Observables: ``hb_allowed`` (1 or 0),
    ``hb_max_ratio`` (largest observed ratio of the limits HiggsBounds selected), ``hs_chi2`` and ``dchi2_hs``
    (HiggsSignals chi2 minus that of an SM-like scalar at 125.09 GeV). Info: ``hb_channel`` (process and reference of
    the most sensitive limit), ``mh_outside`` when m_h (PDG 25) is farther than ``mass_unc`` from 125.09 GeV, and the
    h -> Z gamma note of the first point."""

    def __init__(self, ws, workdir, mass_unc=MASS_UNC, python=None, timeout=60, session=None, neutral_bsm=(),
                 zgamma_relevant=True):
        self.ws, self.workdir = ws, Path(workdir)
        self.neutral_bsm = tuple(neutral_bsm)       # new neutral states, for BR(h -> invisible) (invisible_brs)
        self.zgamma_relevant = zgamma_relevant      # limitations.zgamma_relevant: else the zgamma note is dropped
        self.mass_unc = float(mass_unc)
        self.python = python or getattr(ws, "higgstools_python", None)
        self.timeout = timeout
        self.session = session                      # injected by the tests
        self.versions = {}
        self.init_seconds = None
        self.zgamma_noted = False
        import threading
        self._lock = threading.Lock()

    def start(self, log=None):
        from .pysession import PySession, PySessionError
        from ..workspace import higgstools_dataset_versions
        if not self.ws or not self.ws.higgstools or not self.python:
            raise RuntimeError(tr("The work folder has no HiggsTools; add it with hepmate get higgstools or hepmate "
                                  "init --higgstools-src"))
        folder = Path(self.ws.higgstools)
        self.versions = {"hbdataset": None, "hsdataset": None, **higgstools_dataset_versions(folder)}
        if self.session is None:
            self.workdir.mkdir(parents=True, exist_ok=True)
            self.session = PySession(self.python, "higgstools_run", self.workdir, self.workdir / "session",
                                     settings={"hbdataset": str(folder / "hbdataset"),
                                               "hsdataset": str(folder / "hsdataset"), "sm_mass": SM_MASS},
                                     start_timeout=max(60, self.timeout or 0))
        try:
            self.session.start()
        except (PySessionError, RuntimeError) as e:
            tail = getattr(e, "tail", None)
            raise RuntimeError(tr("HiggsTools could not start: {0}", e) + ("\n    " + "\n    ".join(tail) if tail else "")) from None
        self.init_seconds = getattr(self.session, "init_seconds", None)
        if log:
            log(tr("  HiggsTools ready in {0:.1f} s (HiggsBounds and HiggsSignals at every point; Δm = {1:g} GeV)",
                   self.init_seconds or 0.0, self.mass_unc))
        return self

    def close(self, kill=False):
        if self.session is not None:
            try:
                self.session.close(kill=kill)
            except Exception:                         # pragma: no cover
                pass

    def point(self, spc, hb5_dir):
        from .pysession import PySessionError
        text = Path(spc).read_text(encoding="utf-8", errors="replace")
        try:
            neutral, charged = scalar_ids(text, hb5_dir)
        except ValueError as e:
            return f"higgstools_failed: {e}", {}, {}
        req = {"hb5_dir": str(hb5_dir), "neutral": neutral, "charged": charged, "mass_unc": self.mass_unc,
               "brief": True, "top": 0, "invisible_br": invisible_brs(text, neutral, self.neutral_bsm)}
        with self._lock:
            try:
                r = self.session.evaluate(req, timeout=self.timeout)
            except PySessionError as e:
                return f"higgstools_failed: {e}", {}, {}
        if r.get("error") or not r.get("ok"):
            return f"higgstools_failed: {r.get('error') or '?'}", {}, {}
        obs = {"hb_allowed": 1.0 if r.get("hb_allowed") else 0.0}
        for k, src in (("hb_max_ratio", "hb_max_obs_ratio"), ("hs_chi2", "hs_chi2"), ("dchi2_hs", "hs_delta_chi2")):
            if r.get(src) is not None:
                obs[k] = float(r[src])
        info = {}
        if r.get("hb_channel"):
            info["hb_channel"] = r["hb_channel"]
        mh = higgs_mass(text)
        if mh is not None and abs(mh - SM_MASS) > self.mass_unc:
            info["mh_outside"] = round(mh, 2)
        notes = [n for n in (r.get("notes") or []) if self.zgamma_relevant or not str(n).startswith("zgamma_sm:")]
        if notes and not self.zgamma_noted:
            self.zgamma_noted = True
            info["higgstools_notes"] = notes
        self.versions["higgstools"] = (r.get("versions") or {}).get("higgstools") or self.versions.get("higgstools")
        return "ok", obs, info


def note_text(note):
    """Plain-language text of a note of higgstools_run.py."""
    if note.startswith("zgamma_sm:"):
        from ..limitations import doc_link
        return tr("h → Zγ of {0}: the SM value is used, as it is not in SPheno's output for HiggsBounds (the loops "
                  "of the new charged particles in h → Zγ are not included)", note.split(":", 1)[1]) + " (" + doc_link("spheno.zgamma") + ")"
    if note.startswith("invisible_br:"):
        _, i, br = (note.split(":") + ["", ""])[:3]
        return tr("BR({0} → invisible) = {1} from SPheno's decays (light neutrinos and stable new neutral states) "
                  "passed to HiggsTools, which applies the limits on invisible decays", i, br)
    if note.startswith("invisible_br_unverified:"):
        return tr("the invisible branching ratio of {0} was passed to HiggsTools but could not be read back: check "
                  "that HiggsTools used it", note.split(":", 1)[1])
    if note.startswith("charged_no_production:"):
        from ..limitations import doc_link
        return tr("SPheno writes no production cross sections of the charged scalars ({0}): HiggsBounds applies no "
                  "limit from their direct production (only from top decays and from the decays of the neutral ones)",
                  note.split(":", 1)[1]) + " (" + doc_link("higgstools.charged_production") + ")"
    return note


def verdict(res):
    """One line: HiggsBounds verdict and HiggsSignals Delta chi2."""
    hb = tr("allowed by HiggsBounds") if res.get("hb_allowed") else tr("excluded by HiggsBounds")
    d = res.get("hs_delta_chi2")
    return hb + (tr("; HiggsSignals Δχ² = {0:+.2f} with respect to the SM", d) if d is not None else "")
