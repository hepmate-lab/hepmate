"""The EFT chain at every point of a scan, a fit or a profile: Matchete -> smelli.

At each point the SPheno spectrum decides first whether the EFT is valid: the lightest new state (every
mass of block MASS whose PDG code is not one of the SM particles) must be at least ``min_mass`` GeV
(1 TeV by default). If it is not, Matchete and smelli are not run and the point is marked
``eft_valid = 0``: it does not enter the default likelihood. Otherwise the Matchete coefficients are
evaluated in a persistent Mathematica kernel (the symbolic matching is done once, the scale is the
lightest heavy mass of each point) and smelli gives Δ log L in a persistent Python process.

Columns added to every row (see docs/scan-fit-plot.md):

  eft_valid        1 or 0
  m_new_min        mass of the lightest new state in the SPheno spectrum (GeV)
  matching_scale   scale of the Matchete coefficients (GeV)
  dchi2_smelli     -2 Δ log L summed over the sectors used (the smelli part of chi2)
  dlogL:<sector>   Δ log L of each sector used (lfv, ewpt, fast:quarks, ...)
  flavio:<obs>     smelli's own prediction of the observables requested (e.g. BR(mu->egamma) with running)
  mnu_1..3, dm2_21, dm2_3l, s2_12, s2_13, s2_23, nu_ordering   from the Weinberg coefficient (no running)
  mass_shift       largest relative difference between a heavy mass of the Lagrangian (what Matchete integrates
                   out) and the SPheno mass paired with it (see ``mass_shift``); above ``mass_tolerance`` (10 %)
                   the point is only flagged: the EFT chain and SPheno do not describe the same heavy states there

Without smelli (``smelli=False``, the stage 'eft' of a scan; decision of the user, 9 Dec 2026) the second process is
flavio alone (``steps/flavio_run.py``): the ``flavio:<obs>`` predictions and the neutrino observables at every point,
without loading smelli's likelihood (much faster to start and lighter), and without ``dchi2_smelli`` or ``dlogL``.
There the runner is DsixTools by default (``runner='dsixtools'``, decision of the user, 9 Dec 2026): a third,
persistent Mathematica kernel runs Matchete's coefficients from the matching scale to the electroweak scale, matches
onto the LEFT and runs it to the scale of each observable (``steps/dsixtools.Runner``), and flavio computes the
observables from that LEFT. ``runner='wilson'`` gives the SMEFT coefficients to flavio, whose library wilson runs and
matches them (as before). smelli always works with wilson: its likelihood needs the SMEFT (electroweak and Higgs
data).

Without a SPheno spectrum (a scan with the stage 'eft' alone: the EFT chain needs only the parameters of the
Lagrangian) the validity of the EFT is decided with the heavy masses of the Lagrangian, those Matchete integrates out.

The matching scale is the lightest heavy mass of each point, or the heaviest one, or a fixed scale (``scale_rule``,
``--matching-scale``).

Which sectors are used is decided once per run by screening (``screen_sectors``): random points of the
box are evaluated with every sector and only the sectors whose |Δ log L| exceeds a threshold at one of
them are kept; the final points can be evaluated again with every sector (``all_sectors``).
"""
import json
import math
from pathlib import Path

from .i18n import t as tr

# PDG codes of the SM particles that SARAH keeps (quarks, leptons, gluon, photon, Z, W, h)
SM_PDG = frozenset(list(range(1, 7)) + list(range(11, 17)) + [21, 22, 23, 24, 25])
MIN_MASS = 1000.0                   # GeV: the EFT is trusted only above this
MASS_TOLERANCE = 0.10               # relative difference Lagrangian / SPheno masses that is flagged
THRESHOLD = 0.01                    # |Δ log L| of a sector that is kept by the screening
REFERENCE_POINTS = 8                # random points of the box used by the screening
DEFAULT_OBSERVABLES = ("BR(mu->egamma)", "BR(mu->eee)", "CR(mu->e, Al)", "CR(mu->e, Au)",
                       "BR(tau->mugamma)", "BR(tau->egamma)", "BR(tau->mumumu)", "BR(tau->eee)")


def new_state_masses(spc):
    """{label: |mass|} of the states of an SPheno spectrum that are not SM particles."""
    from . import slha
    text = Path(spc).read_text(encoding="utf-8", errors="replace")
    labels = slha.mass_labels(text)
    return {labels.get(pdg, f"pdg{pdg}"): abs(m) for pdg, m in slha.parse(text).masses().items()
            if abs(pdg) not in SM_PDG}


def validity(masses, min_mass=MIN_MASS):
    """(valid, lightest mass, its label). Without new states the EFT is trivially valid."""
    if not masses:
        return True, math.inf, None
    lab = min(masses, key=masses.get)
    return masses[lab] >= min_mass, masses[lab], lab


def mass_shift(heavy, masses):
    """Pair every heavy mass of the Lagrangian with a distinct new state of the SPheno spectrum (the pairing
    with the smallest sum of |log(m_SPheno/m_Lagrangian)|; a doublet has more SPheno states than masses, the
    extra ones stay unpaired) -> (largest relative difference |m_SPheno - m|/m, the heavy field, its SPheno state)
    or None. A heuristic: with strong mixing between new fields the pairing is not unique."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    hv = [(n, m) for n, m in heavy if m > 0]
    st = [(n, m) for n, m in masses.items() if m > 0]
    if not hv or len(st) < len(hv):
        return None
    cost = np.array([[abs(math.log(ms / m)) for _, ms in st] for _, m in hv])
    rows, cols = linear_sum_assignment(cost)
    worst = max(((abs(st[c][1] - hv[r][1]) / hv[r][1], hv[r][0], st[c][0]) for r, c in zip(rows, cols)))
    return worst


def short_sector(name):
    from .steps.smelli_step import short
    return short(name)


def sector_file(name):
    from .steps.smelli_step import likelihood_file
    return likelihood_file(name)


RUNNERS = ("dsixtools", "wilson")


class ChainError(RuntimeError):
    """Matchete or smelli could not be started for the scan."""


THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                    "VECLIB_MAXIMUM_THREADS")


def thread_env(n):
    """Environment variables that limit the threads of numpy / OpenMP in a process (None: no limit)."""
    return {k: str(int(n)) for k in THREAD_VARIABLES} if n else {}


def sector_names(sectors):
    """'violation of lepton flavour, baryon number' for {"lfv", "bnv"} (translated)."""
    words = {"lfv": tr("lepton flavour"), "bnv": tr("baryon number"), "lnv": tr("lepton number")}
    return tr("violation of {0}", ", ".join(words[x] for x in ("lfv", "bnv", "lnv") if x in sectors))


class EFTChain:
    """Matchete kernel + smelli process kept open during a scan, a fit or a profile.

    ``evaluate(values, masses)`` -> (status, observables): ``values`` are the parameters of the point in
    the names of the Lagrangian (as from ``hepmate.params.read``), ``masses`` the new states of its
    SPheno spectrum. The status is 'ok' (also for a point outside the validity of the EFT, which is only
    marked), 'matchete_failed' or 'smelli_failed'.
    """

    def __init__(self, model, ws, workdir, sectors=None, exclude_observables=(), observables=DEFAULT_OBSERVABLES,
                 min_mass=MIN_MASS, fix_ckm=False, order=6, mass_tolerance=MASS_TOLERANCE, python=None, wolframscript=None, matchete_dir=None,
                 recycle_after=None, timeout=None, matchete_session=None, smelli_session=None,
                 smelli_threads=None, nice=None, memory_fraction=0.7, smelli=True, runner="dsixtools",
                 scale_rule="lightest", dsixtools_dir=None, low_scale=None, dsix_runner=None):
        self.model, self.ws, self.workdir = model, ws, Path(workdir)
        self.sectors = list(sectors) if sectors else None      # None: every loaded sector
        self.exclude_observables = list(exclude_observables)
        self.observables = list(observables)
        self.min_mass, self.fix_ckm, self.order = float(min_mass), bool(fix_ckm), int(order)
        self.mass_tolerance = float(mass_tolerance)
        self.python, self.wolframscript, self.matchete_dir = python, wolframscript, matchete_dir
        self.recycle_after, self.timeout = recycle_after, timeout
        # a worker of a parallel run (see hepmate.parallel): threads of the smelli process, niceness of both
        # processes, share of the memory that the kernel may use
        self.smelli_threads, self.nice, self.memory_fraction = smelli_threads, nice, float(memory_fraction)
        self.mt_session, self.py_session = matchete_session, smelli_session      # injected by the tests
        self.smelli = bool(smelli)              # False: flavio predictions only (the stage 'eft')
        # the runner of flavio's predictions: DsixTools (the default) or wilson; smelli always uses wilson
        self.runner = "wilson" if self.smelli else (runner or "dsixtools")
        if self.runner not in RUNNERS:
            raise ValueError(tr("--runner: {0} or {1}, not '{2}'", *RUNNERS, runner))
        self.scale_rule = scale_rule if scale_rule is not None else "lightest"
        self.dsixtools_dir, self.low_scale, self.dsix = dsixtools_dir, low_scale, dsix_runner
        self.smelli_observables = None
        self.versions = None
        self.startup = {}

    # -- life cycle ------------------------------------------------------------------------------
    def start(self, log=None):
        """Start the Mathematica kernel (symbolic matching, reusing saved traces) and the smelli process."""
        import time
        from .sarah_gen import model_name
        from .steps import matchete as mt
        from .steps import pysession as ps
        self.workdir.mkdir(parents=True, exist_ok=True)
        name = model_name(self.model)
        if self.mt_session is None:
            try:
                text = mt.render_model(self.model)
            except mt.Unsupported as e:
                raise ChainError(tr("Cannot translate this model to Matchete: {0}", e)) from None
            mdir = self.matchete_dir or (str(self.ws.matchete) if self.ws and self.ws.matchete else None)
            if not mdir:
                raise ChainError(tr("The work folder has no Matchete. Add it with:\n  python -m hepmate init {0} --matchete-src <your Matchete>",
                                    self.ws.root if self.ws else "."))
            shared = self.ws.results(name, "matchete_session") if self.ws else self.workdir
            shared.mkdir(parents=True, exist_ok=True)
            mfile = self.workdir / f"{name}_Matchete.m"
            mfile.write_text(text, encoding="utf-8")
            pdir = mt.pieces_dir(shared, text, self.order, 1)              # traces shared with 'hepmate matchete'
            total = mt.memory_total()
            script = self.workdir / "run_matchete_server.wls"
            script.write_text(mt.server_script_text(mdir, mfile, self.workdir, self.workdir / "session", self.order, 1,
                                                    pdir, self.memory_fraction * total if total else None), encoding="utf-8")
            wolfram = self.wolframscript or (self.ws.wolframscript if self.ws else "wolframscript")
            self.mt_session = mt.Session(wolfram, script.resolve(), self.workdir, self.workdir / "session",
                                         recycle_after=self.recycle_after, nice=self.nice)
        if self.py_session is None:
            py = self.python or (self.ws.flavio_python if self.ws and self.ws.flavio_python else "python3")
            sdir = self.workdir / ("smelli" if self.smelli else "flavio")
            sdir.mkdir(parents=True, exist_ok=True)
            self.py_session = ps.PySession(py, "smelli_run" if self.smelli else "flavio_run", sdir, sdir / "session",
                                           settings={"fix_ckm": self.fix_ckm}, recycle_after=self.recycle_after,
                                           start_timeout=self.timeout, nice=self.nice,
                                           env=thread_env(self.smelli_threads))
        t0 = time.monotonic()
        try:
            self.mt_session.start()
        except mt.SessionError as e:
            r = e.result or {}
            raise ChainError(tr("Matchete could not start: {0}", e) + (f" ({r.get('log')})" if r.get("log") else "")) from None
        self.startup["matchete"] = round(time.monotonic() - t0, 1)
        if log:
            log(tr("  Matchete kernel ready in {0:.0f} s", self.startup["matchete"]))
        t0 = time.monotonic()
        if not self.smelli:
            try:
                self.py_session.start()
            except ps.PySessionError as e:
                raise ChainError(tr("flavio could not start: {0}", e) + ("\n    " + "\n    ".join(e.tail) if e.tail else "")) from None
            self.smelli_observables = {}
            self.startup["flavio"] = round(time.monotonic() - t0, 1)
            if log:
                log(tr("  flavio ready in {0:.0f} s (without smelli)", self.startup["flavio"]))
            if self.runner == "dsixtools":
                self._start_dsixtools(log)
            return self
        try:
            self.py_session.start()
            obs = self.py_session.evaluate({"op": "observables"}, timeout=self.timeout)
        except ps.PySessionError as e:
            raise ChainError(tr("smelli could not start: {0}", e) + ("\n    " + "\n    ".join(e.tail) if e.tail else "")) from None
        if obs.get("error"):
            raise ChainError(tr("smelli could not start: {0}", obs["error"]))
        self.smelli_observables = obs.get("observables") or {}
        self.startup["smelli"] = round(time.monotonic() - t0, 1)
        if log:
            log(tr("  smelli ready in {0:.0f} s ({1} sectors loaded)", self.startup["smelli"], len(self.smelli_observables)))
        return self

    def _start_dsixtools(self, log=None):
        """The DsixTools kernel of the runner (``steps/dsixtools.Runner``)."""
        import time
        from .steps import dsixtools as dx
        from .steps import matchete as mt
        if self.dsix is None:
            ddir = self.dsixtools_dir or (str(self.ws.dsixtools) if self.ws and self.ws.dsixtools else None)
            if not ddir or not (Path(ddir) / "DsixTools.m").is_file():
                raise ChainError(tr("The work folder has no DsixTools, the runner of the EFT chain. Add it with "
                                    "'hepmate get dsixtools' (or 'hepmate init {0} --dsixtools-src <your DsixTools>'), "
                                    "or use --runner wilson", self.ws.root if self.ws else "."))
            wolfram = self.wolframscript or (self.ws.wolframscript if self.ws else "wolframscript")
            self.dsix = dx.Runner(ddir, wolfram, self.workdir / "dsixtools", recycle_after=self.recycle_after,
                                  timeout=self.timeout, start_timeout=self.timeout, nice=self.nice)
        t0 = time.monotonic()
        self.dsix.log = log
        try:
            self.dsix.start()
        except (dx.RunnerError, mt.SessionError) as e:
            raise ChainError(tr("DsixTools could not start: {0}", e)) from None
        self.startup["dsixtools"] = round(time.monotonic() - t0, 1)
        if log:
            log(tr("  DsixTools ready in {0:.0f} s (the runner: SMEFT running, matching onto the LEFT and LEFT "
                   "running to the scale of each observable)", self.startup["dsixtools"]))
            if self.no_sm_sectors:
                log(tr("  Only observables with no SM part ({0}): DsixTools runs once per point, with no SM run",
                       sector_names(self.no_sm_sectors)))

    def clone(self, workdir, **override):
        """A new, not started chain with the same settings in another folder (a worker of a parallel run)."""
        kw = dict(sectors=self.sectors, exclude_observables=self.exclude_observables, observables=self.observables,
                  min_mass=self.min_mass, fix_ckm=self.fix_ckm, order=self.order, mass_tolerance=self.mass_tolerance,
                  python=self.python, wolframscript=self.wolframscript, matchete_dir=self.matchete_dir,
                  recycle_after=self.recycle_after, timeout=self.timeout, smelli_threads=self.smelli_threads,
                  nice=self.nice, memory_fraction=self.memory_fraction, smelli=self.smelli, runner=self.runner,
                  scale_rule=self.scale_rule, dsixtools_dir=self.dsixtools_dir, low_scale=self.low_scale)
        kw.update(override)
        return EFTChain(self.model, self.ws, workdir, **kw)

    def close(self, kill=False):
        for s in (self.mt_session, self.py_session, self.dsix):
            if s is not None:
                try:
                    s.close(kill=kill)
                except Exception:                              # pragma: no cover
                    pass

    def all_sectors(self):
        """Short names of the loaded sectors (lfv, ewpt, fast:quarks, ...)."""
        return sorted(short_sector(k) for k in (self.smelli_observables or {}))

    def files(self, names):
        """smelli file names of sectors given by short or file name; ValueError for an unknown one."""
        if names is None:
            return None
        loaded = {short_sector(k): k for k in (self.smelli_observables or {})}
        out = []
        for n in names:
            s = short_sector(sector_file(n)) if not n.startswith("fast:") else n
            if s not in loaded:
                raise ValueError(tr("smelli sector '{0}' is not loaded; available: {1}", n, ", ".join(sorted(loaded))))
            out.append(loaded[s])
        return out

    # -- one point -------------------------------------------------------------------------------
    def evaluate(self, values, masses, sectors=None):
        """Observables of the EFT chain at one point (see the module doc for the columns). ``masses`` are the new
        states of the SPheno spectrum, or None without SPheno: the heavy masses of the Lagrangian decide then."""
        from .steps import matchete as mt
        info = {}
        try:
            mvals, scale = mt.point(self.model, values=values, per_point_scale=self.scale_rule)
        except ValueError as e:
            if masses is None:
                return f"matchete_failed: {e}", {}, {}
            valid, _, _ = validity(masses, self.min_mass)
            return (f"matchete_failed: {e}", {"eft_valid": 1.0 if valid else 0.0}, {}) if valid \
                else ("ok", {"eft_valid": 0.0}, {})
        heavy = mt.heavy_masses(self.model, mvals)
        spectrum = masses is not None
        if not spectrum:
            masses = dict(heavy)
        valid, mlight, _ = validity(masses, self.min_mass)
        obs = {"eft_valid": 1.0 if valid else 0.0}
        if math.isfinite(mlight):
            obs["m_new_min"] = mlight
        shift = mass_shift(heavy, masses) if spectrum else None
        if shift is not None:
            obs["mass_shift"] = shift[0]
            if shift[0] > self.mass_tolerance:
                info["mass_shift_note"] = tr("mass of {0}: {1:.0f}% from the Lagrangian ({2} in SPheno)",
                                             shift[1], 100 * shift[0], shift[2])
        if not valid:
            return "ok", obs, info
        from .limitations import near_degenerate_point
        near = near_degenerate_point(self.model, mvals)
        if near:                                       # counted at the end of a scan (matchete.near_degenerate)
            info["near_degenerate"] = near
        obs["matching_scale"] = scale
        try:
            r = self.mt_session.evaluate(mvals, scale, timeout=self.timeout)
        except mt.SessionError as e:
            return f"matchete_failed: {e}", obs, info
        if not r.get("finished") or not r.get("values"):
            return "matchete_failed", obs, {**info, "matchete_log": r.get("log")}
        info["matchete_seconds"] = r.get("seconds")
        obs.update(mt.neutrino_observables(r["values"]))
        coeffs = {f"{c}{list(idx)}": [v.real, v.imag] for (c, idx), v in r["values"].items()}
        if not self.smelli:                            # the stage 'eft': flavio's predictions only
            return self._flavio(obs, info, scale, coeffs)
        req = {"op": "sectors", "scale": scale, "coefficients": coeffs,
               "sectors": self.files(sectors if sectors is not None else self.sectors),
               "exclude_observables": self.exclude_observables, "observables": self.observables}
        from .steps import pysession as ps
        try:
            s = self.py_session.evaluate(req, timeout=self.timeout)
        except ps.PySessionError as e:
            return f"smelli_failed: {e}", obs, info
        if s.get("error"):
            return f"smelli_failed: {s['error']}", obs, info
        dll = s["delta_log_likelihood"]
        for k, v in dll.items():
            if k != "global":
                obs[f"dlogL:{short_sector(k)}"] = v
        obs["dchi2_smelli"] = -2.0 * dll["global"]
        for k, v in (s.get("predictions") or {}).items():
            if v is not None:
                obs[f"flavio:{k}"] = v
        info["smelli_seconds"] = s.get("seconds_total")
        self.versions = s.get("versions") or self.versions
        return "ok", obs, info

    @property
    def no_sm_sectors(self):
        """With DsixTools, the sectors (lepton-flavour, baryon-number, lepton-number violation) of the observables
        when none of them has an SM part: DsixTools then runs once per point instead of twice (no SM run)."""
        from .steps import dsixtools as dx
        return dx.no_sm_sectors(self.observables)

    def _flavio(self, obs, info, scale, coeffs):
        """flavio's predictions of ``observables`` for the Matchete coefficients of one point (the stage 'eft'): from
        the LEFT of DsixTools at the scale of each observable, or (runner wilson) from the SMEFT coefficients."""
        from .steps import pysession as ps
        req = {"scale": scale, "coefficients": coeffs, "observables": self.observables}
        if self.runner == "dsixtools":
            from .steps import dsixtools as dx
            from .steps import matchete as mt
            at = dx.scales_for(self.observables, self.low_scale)
            try:
                wet, dinfo = self.dsix.wet(coeffs, scale, set(at.values()), no_sm=self.no_sm_sectors)
            except (dx.RunnerError, mt.SessionError) as e:
                return f"dsixtools_failed: {e}", obs, {**info, "dsixtools_log": getattr(e, "log", None)}
            info["dsixtools_seconds"] = dinfo["dsixtools_seconds"]
            if dinfo.get("limitations"):
                info["limitations"] = sorted(set(info.get("limitations") or ()) | set(dinfo["limitations"]))
            if dinfo["below_precision"]:
                info["dsixtools_below_precision"] = dinfo["below_precision"]
            req = {"wet": {repr(s): {k: [v.real, v.imag] for k, v in vals.items()} for s, vals in wet.items()},
                   "obs_scales": {o: repr(float(x)) for o, x in at.items()}, "observables": self.observables}
        try:
            s = self.py_session.evaluate(req, timeout=self.timeout)
        except ps.PySessionError as e:
            return f"flavio_failed: {e}", obs, info
        if s.get("error"):
            return f"flavio_failed: {s['error']}", obs, info
        for k, v in (s.get("values") or {}).items():
            if v is not None:
                obs[f"flavio:{k}"] = v
        if s.get("errors"):
            info["flavio_errors"] = s["errors"]
        if s.get("dropped"):
            info["left_not_in_wcxf"] = len(s["dropped"])        # LEFT operators that WCxf's JMS basis does not have
        self.versions = s.get("versions") or self.versions
        if self.runner == "dsixtools" and self.dsix is not None and self.versions is not None:
            self.versions = {**self.versions, "DsixTools": self.dsix.version}
        return "ok", obs, info


# ------------------------------------------------------------------------------------------- screening
def choose_sectors(rows, threshold=THRESHOLD):
    """Sectors to keep from the screening rows (``dlogL:<sector>`` columns of the valid points): those
    with |Δ log L| > threshold at some point. -> (kept short names, {short name: max |Δ log L|}).
    If no sector passes, the one with the largest change is kept, so that the likelihood is not empty."""
    worst = {}
    for r in rows:
        if r.get("eft_valid") != 1.0:
            continue
        for k, v in r.items():
            if k.startswith("dlogL:") and v is not None and math.isfinite(v):
                s = k[len("dlogL:"):]
                worst[s] = max(worst.get(s, 0.0), abs(v))
    kept = sorted(s for s, v in worst.items() if v > threshold)
    if not kept and worst:
        kept = [max(worst, key=worst.get)]
    return kept, worst


def save_screening(path, info):
    Path(path).write_text(json.dumps(info, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
