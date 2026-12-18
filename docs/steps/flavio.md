# flavio

Flavour observables with `flavio`, from the SMEFT Wilson coefficients computed by `matchete`: lepton-flavour
violation (μ→eγ, μ→3e, μ–e conversion, τ decays) by default, any other flavio observable on request, each with its
SM prediction and the ratio to it.

> **Ask the assistant:** "Give me BR(μ→eγ), BR(μ→3e) and the μ–e conversion rate in titanium for `models/scoto.yaml`."\
> **It runs:** `hepmate all models/scoto.yaml --only matchete,dsixtools,flavio`, or
> `hepmate flavio models/scoto.yaml --obs "BR(mu->egamma)" --obs "BR(mu->eee)" --obs "CR(mu->e, Ti)"`\
> **Results:** `results/<Model>/flavio/summary.json` (the predictions, `sm_values`, `ratios`, the runner), with the
> WCxf files and flavio's output

## Usage

```
python -m hepmate init .. --flavio-python /usr/bin/python3    # once; it is run, not copied
python -m hepmate flavio model.yaml
python -m hepmate flavio model.yaml --obs "BR(mu->egamma)" --obs "CR(mu->e, Ti)"
python -m hepmate flavio model.yaml --runner wilson       # wilson does the running and the matching
```

**Comparison with the SM.** For every observable the table and `summary.json` give flavio's SM prediction
(`sm_values`, with flavio's own inputs and scales) and the ratio point / SM (`ratios`; none for observables whose SM
value is 0, such as the LFV ones). No point with the new couplings at zero is needed to see the effect of a model.

## The runner: DsixTools (default) or wilson

By default **DsixTools** takes Matchete's coefficients from the matching scale:
SMEFT running to the electroweak scale, matching onto the LEFT, LEFT running down to the scale where flavio computes
each observable (1 GeV for muon observables and μ–e conversion, 1.8 GeV for tau decays: flavio's own scales; 2 GeV
for the others; `--low-scale` puts every observable at one scale; DsixTools runs the LEFT down to 0.99 of the lowest
of them, so that it is never evaluated at the very end of its range). The LEFT reaches flavio as a WCxf file (WET, JMS
basis, `wet_jms_<scale>GeV.json` in the results), and flavio uses wilson only to translate it to its own basis (and to
run from that scale to its own one when they differ). DsixTools runs in a Mathematica kernel (`steps/dsixtools.Runner`;
the work folder needs DsixTools and wolframscript):

- **NDSolve, Hermitian input, one input per run.** DsixTools solves the RGEs with NDSolve (`RGEsMethod` 1; its
  evolution matrix gave coefficients of order 10²⁰ in the runs tried:
  [`dsixtools.evolution_matrix`](../known-limitations.md#dsixtools.evolution_matrix)). Its input is written exactly
  Hermitian and symmetric ([`dsixtools.input_fix`](../known-limitations.md#dsixtools.input_fix)); if DsixTools still
  reports that it fixed the input of C_ll, C_qq, C_uu, C_dd or C_ee, the point is not used (`dsixtools_failed`). After each `ReadInputFiles` the kernel
  calls DsixTools' own `InitializeSMEFTrunnerInput` (and the matcher and LEFT ones), without which every run of the
  kernel would repeat the input of the first one
  ([`dsixtools.read_once`](../known-limitations.md#dsixtools.read_once)).
- **C_Hl1 in the matching.** DsixTools 2.1 matches onto the LEFT with C_Hl3 in place of C_Hl1
  ([`dsixtools.chl1_matching`](../known-limitations.md#dsixtools.chl1_matching)); where they differ, the Z couplings of
  left-handed leptons are wrong (μ→3e, μ–e conversion, τ→3e). Fixed in DsixTools 2.1.1, the version `hepmate get`
  proposes; with 2.1, HEPmate warns and counts such points in scans, and `--runner wilson` avoids it.
- **The SM part.** DsixTools' matching includes the SM contributions, and flavio adds the SM itself, so a run with
  every SMEFT coefficient zero (same scales and SM input) gives the SM part, which is subtracted entry by entry;
  differences below 10⁻⁷ of the SM value are numerical noise and are dropped (their number is in the summary,
  `below_precision`). That SM run does not depend on the point. Whether it depends on the
  matching scale is checked: at the first point with another matching scale it is made again and compared, and if every
  entry agrees within 10⁻⁷ it is made only once for the whole run (a line says so; `sm_shared`); if not, every point
  gets its own.
- **Observables with no SM part: no SM run.** When every observable asked for belongs to a sector
  with no SM part, only the coefficients of the LEFT of those sectors are passed to flavio, and no SM run is made:
  one run of DsixTools per point instead of two (`no_sm_sectors` in the summary; a line says so in scans). The
  sectors (`dsixtools.no_sm_sectors`):
  - **lepton-flavour violation**: a muon or a tau that decays or converts with no neutrino in the final state (μ→eγ,
    μ→3e, μ–e conversion, τ→3μ, τ→μγ, τ→φμ), or a meson that decays to two charged leptons of different flavour
    (K_L→eμ, B→Kμτ, B_s→eμ, J/ψ→eτ, Υ→μτγ): 387 observables of flavio 2.7. Decays of the Z (Z→eμ) are not counted:
    flavio computes them from the SMEFT. The coefficients (`dsixtools.lfv_coefficient`): the lepton flavours of the
    barred fields differ from those of the others, charged leptons and neutrinos counted together (834 of the 2257 of
    the WCxf JMS basis);
  - **baryon-number violation** (proton and neutron decays) and **lepton-number violation** (two charged leptons of
    the same charge, neutrinoless double beta decay): flavio 2.7 has no such observable, so this never happens yet;
    their coefficients in the JMS basis are the ones with ΔB = ΔL = 1 (`SduuLL`, `SuddLL`, ...).

  The default observables of `hepmate flavio` are all lepton-flavour violation. With any other observable in the
  list, everything is as above.
- **Full precision.** DsixTools' own exports print 7 significant digits (6 decimals for a number above 10⁻⁵ in fixed
  notation), too few for that subtraction: the kernel writes the WCxf files itself, built as `LEFTrunnerExport["JSON",
  ...]` builds them (in DsixTools' private context), with machine precision.
- **LEFT operators without a WCxf name** (lepton-number violating ones, for example) are not passed to flavio; their
  number is in `dropped`.

Without DsixTools in the work folder the command stops and says so (`--runner wilson` works without it). The selftest
keeps `--runner wilson`: its stored values were computed so.

## The runner wilson

The coefficients are renamed to the WCxf Warsaw basis (those Matchete gives as redundant by hermiticity or
symmetry are dropped; the Weinberg operator and the shifts of renormalisable couplings are not passed on)
and `wilson` runs the SMEFT, matches onto the WET and translates to the flavio basis. By default it
computes BR(μ→eγ), BR(μ→3e), CR(μ→e) in Al and Au and the tau LFV modes.

Symmetry factors: Matchete sums over all flavour indices, so equivalent index orderings of the same operator
(e.g. `ll` 2223 and 2322) each carry the full coefficient; WCxf lists the operator once, with the sum. The export
multiplies by the number of equivalent orderings (`ll`, `qq1`, `qq3`, `uu`, `dd`: interchange of the currents;
`ee`: also Fierz; `qque`: first two indices) and then checks with `wilson` that the rebuilt symmetric arrays give
back Matchete's entries; a mismatch is reported in `warnings`. The ΔB = ΔL = 1 operator `qqql` has no
factor per entry: its symmetries relate entries by linear combinations, so its WCxf values are computed from the
whole array, as wilson's `unscale_8` does (`flavio_run.unscale_qqql`). This assumes that Matchete gives `cqqq` symmetrized like the operator, as for the other classes; the check
with `wilson` reports it if not. DsixTools receives `cqqq` as Matchete gives it; its own convention for that operator
has not been checked.

If they exist, it compares with SPheno at the same point (`spheno --run`, or `--matchete-point` when the point of the chain is not `base`) and with
`dsixtools`. Results in `results/<Model>/flavio/`: the input, `wc_smeft_warsaw.json` (WCxf),
`flavio_output.json`, `summary.json` and the log.

The script that runs inside the other Python (`flavio_run.py`) imports nothing from HEPmate.

## Several points in one process

```
python -m hepmate matchete model.yaml --order 5 --points base,tev
python -m hepmate flavio model.yaml --points base,tev
```

`--points` reads `matchete_<NAME>/summary.json` of each point (from `matchete --points`) and evaluates them in a
single Python process, so that flavio and wilson are imported once: about 4-5 s for the first point and 0.3-0.7 s
for each further one (Scotogenic example), against about 6 s per point in separate runs. Results in `flavio_<NAME>/` and
the shared log in `flavio_session/`. The process talks to hepmate through files and quits by itself if hepmate
stops; `--recycle-after N` restarts it every N points. A point that fails is reported and the rest go on.
The SPheno and DsixTools columns of each point are results of that same point: `spheno` for `base`,
`spheno_<NAME>` for the others (`spheno_matchete` for the point of the EFT chain), and DsixTools only if it was run
at that point; a point without such results is shown without those columns.
