# Scans, fits, profiles and plots

Four numerical tools work on the parameters of the model: `hepmate scan` evaluates many points, `hepmate fit`
looks for the point with the lowest χ², `hepmate profile` draws the regions allowed at 1, 2 and 3 σ on a plane of
two parameters, and `hepmate plot` draws the results (also corner plots, and the figures of a paper listed in the
`plots:` block of the YAML). The parameters are named as in the Lagrangian (`lambda5`,
`y_N[1,2]`; see `parameters:` in the [model format](model-format.md)) or, without the EFT chain, as entries of the
SPheno input (`MINPAR.5`); the parameters that are not scanned keep the values of the YAML point. Like the rest of
HEPmate they are deterministic: every number comes from SPheno, micrOMEGAs, Matchete or smelli. They need the
SPheno binary built by `hepmate all` (or `hepmate spheno --build`) and `numpy`, `scipy` and `matplotlib`
(`pip install numpy scipy matplotlib`). The likelihood of smelli also needs Matchete and smelli in the work folder,
as for `hepmate all --smelli`.

## The likelihood

```
chi2 = dchi2_smelli + dchi2_hs + sum of the terms of the data of the user
```

- **smelli (the default).** `dchi2_smelli` is −2 Δ log L of smelli with respect to the SM: flavor, LFV, electroweak
  precision and Higgs data, as in the installed smelli and flavio (their versions are stored with the results).
  It needs no input from the user. It is computed at every point by the EFT chain below.
- **Data of the user (optional).** The `likelihood:` block of the YAML adds what smelli does not contain (relic
  density, direct detection, masses, direct searches, neutrino data) or replaces a datum of smelli. HEPmate ships
  no experimental numbers: every value, limit and curve is yours; write its source next to it.
- `--likelihood smelli|user|both` (or `mode:` in the block) chooses: by default `both` when the block has data and
  `smelli` otherwise. `user` uses only your data and does not run the EFT chain.
- **HiggsTools (only with `--higgstools`).** HiggsBounds and HiggsSignals run at every point (see "HiggsTools at
  every point" below): HiggsBounds is a **veto** in every mode (a point it excludes has no χ²), and in the modes
  `smelli` and `both` the HiggsSignals `dchi2_hs` is a term of χ² that **replaces smelli's `higgs` sector** (left out
  of smelli, with a note). Not run by default, even when it is set up (`--no-higgstools` is still accepted and does
  nothing).

```yaml
likelihood:
  mode: both                    # def.: both with data, smelli without
  eft_min_mass: 1000            # GeV (def. 1000), see "Validity of the EFT"
  mass_tolerance: 0.10          # flag points where SPheno and the Lagrangian disagree on a heavy mass
  smelli:                       # all optional
    include: [lfv, ewpt]        # fixed sectors: no screening
    exclude: [fast:quarks]      # sectors never used
    threshold: 0.01             # screening threshold on |Δ log L|
    reference_points: 8         # screening: random points of the box
    fix_ckm: false
    observables: [BR(mu->egamma), BR(mu->eee)]   # smelli predictions stored as flavio:<obs> (def.: μ and τ LFV)
  data:
    - {observable: omega_h2, value: 0.12, sigma: 0.0012, theory: '10%'}       # Gaussian, theory error in quadrature
    - {observable: BR(mu->egamma), upper: 1.5e-13, cl: 0.90}                  # limit as a half-normal likelihood
    - {observable: sigma_SI_p, upper: {curve: data/si_limit.csv, x: m_dm}, cl: 0.90}
    - {observable: m(hh_1), value: 125.1, sigma: [0.2, 0.3]}                  # asymmetric: [minus, plus]
derived:
  R_3e: 'BR(mu->3e) / BR(mu->egamma)'
```

The block can also be just the list of data. A YAML with the old `fit: {data: [...]}` block and no `likelihood:`
block still works, with its old meaning: those data alone (`user`), unless `--likelihood` says otherwise.

Terms of a datum (`pull` is the signed distance that is squared):

| datum | χ² |
|---|---|
| `value`, `sigma` | $\left((\text{model} - \text{value})/\sigma\right)^2$; `sigma: [minus, plus]` asymmetric; `theory` (a number or `'10%'` of the prediction) added in quadrature; `log: true` in log10 (σ in dex) |
| `upper` or `lower` | 0 while satisfied, $\left(\log_{10}(\text{model}/\text{limit})/\text{width}\right)^2$ when violated (default width 0.1 dex; `log: false` linear). A prediction exactly 0 satisfies an upper limit |
| `upper`, `cl` | half-normal likelihood: $\chi^2 = (\text{model}/\sigma)^2$ with $\sigma = \text{limit}/z(\text{cl})$ ($\Delta\chi^2 = 2.71$ at a 90 % CL limit); `theory` allowed |
| `upper: {curve, x}` | the limit as a function of the column `x`, from a two-column file (log-log interpolation, never extrapolated: outside the file the limit is not applied) |

`derived:` defines new columns as expressions of the others (`+ − * / **`, `abs sqrt log log10 exp min max sin cos tan asin acos atan atan2`, `pi`, column
names written as in the tables: `BR(mu->3e)`, `m(etR)`, `y_N[1,2]`, `dlogL:lfv`, `flavio:BR(mu->egamma)`,
`width(etR)`, `BR(25->22,22)`); nothing else is evaluated. A datum or a derived column may use a decay column
(`width(P)`, `BR(P->A,B)`, see "Decay widths and branching ratios"): it is then stored at every point by itself.

**Replacements.** A datum whose observable smelli also contains replaces it: smelli leaves that observable out (in
its sector and in the SM reference) and HEPmate prints a line saying so. The match is by flavio name, also through
the SPheno (FlavorKit) names of the LFV observables (`BR(mu->3e)` is flavio's `BR(mu->eee)`, `CR(mu-e, Au)` is
`CR(mu->e, Au)`, `flavio:BR(mu->egamma)` is `BR(mu->egamma)`). For other names give `replaces: <flavio name>` (or a
list) in the datum.

**Limits of the default.** smelli alone gives an allowed region, not a preferred point: the decoupling limit of the
model fits as well as the SM. It has no dark-matter data and no direct searches. Both are said in the output.

## The EFT chain at every point (stage `smelli`)

With the stage `smelli` (added automatically when the likelihood uses smelli), every point runs SPheno and then:

1. **Validity of the EFT.** The lightest new state of the SPheno spectrum (every mass of block MASS whose PDG code
   is not one of the SM particles) must be at least `eft_min_mass` (`--eft-min-mass`, default 1 TeV). If it is not,
   Matchete and smelli are not run, the point is marked `eft_valid = 0` and it has no χ² when smelli is part of the
   likelihood (in plots it is tinted light gray). For such points use `--likelihood user` with your own data for the
   observables that SPheno computes at fixed order.
2. **Matchete**, in a persistent Mathematica kernel: the symbolic matching is done once (the traces are shared with
   `hepmate matchete`) and each point is a numerical evaluation (about 4 s at dimension 6). The matching scale is the
   lightest heavy mass of each point (`matchete.scale` of the YAML is not used here). The EFT order is 6.
3. **smelli**, in a persistent Python process: Δ log L of the sectors in use.

The parameters must be names of the Lagrangian (the EFT chain does not read SLHA entries), and the YAML needs a
`parameters:` block. `--set` changes only the SPheno input, not the point of the EFT chain (a warning says so).
A point where Matchete or smelli fails is kept with its status (`matchete_failed`, `smelli_failed`) and the run
continues.

**Same point, different heavy masses.** Matchete integrates out the heavy fields with the mass parameters of the
Lagrangian; SPheno computes the pole masses, with loop corrections. Where these differ much, the EFT chain and the
SPheno observables describe different heavy states. Every point therefore pairs each heavy mass of the Lagrangian
with a distinct new state of the SPheno spectrum (the pairing with the smallest sum of $|\log(m_{\rm SPheno}/m)|$; a doublet
has more states than masses) and stores the largest relative difference in `mass_shift`. Above `mass_tolerance`
(`--mass-tolerance`, default 0.10) the point is flagged in the output and counted in the summary
(`mass_shift_points`, or `nodes_mass_shift` and the warning `eft_and_spheno_masses_differ` in a profile); it is not
excluded. The EFT chain keeps the Lagrangian masses on purpose: one-loop matching with one-loop pole masses would
leave the loop order ill defined. A large `mass_shift` means large loop corrections to the heavy masses, and so a
large theory uncertainty of the one-loop result at that point. The pairing is a heuristic: when a heavy state moves close to another one it can pair them the other way
round, but the size of the shift is still reported. Example: in the Scotogenic at
`tev` with μ_η² = 2.2·10⁶ GeV², SPheno's one-loop correction from the TeV-scale N with |y_N| ≈ 1 brings η from
1.48 TeV (Lagrangian) to 0.98 TeV, and for μ_η² ≲ 1.2·10⁶ GeV² η becomes tachyonic (SPheno: "negative mass squared
present", status `no_spectrum`).

Columns added to every row:

| column | |
|---|---|
| `eft_valid` | 1 or 0 |
| `m_new_min` | mass of the lightest new state (GeV) |
| `matching_scale` | scale of the Matchete coefficients (GeV) |
| `dchi2_smelli` | −2 Δ log L summed over the sectors used |
| `dlogL:<sector>` | Δ log L of each sector used (`lfv`, `ewpt`, `fast:quarks`, ...) |
| `flavio:<observable>` | smelli's prediction (with running) of the observables of `likelihood.smelli.observables`, when a sector in use contains them |
| `mnu_1`, `mnu_2`, `mnu_3` | light-neutrino masses (eV) from the Weinberg coefficient, m_ν = −C_llHH v², at the matching scale (no running) |
| `dm2_21`, `dm2_3l` | Δm² (eV²): Δm²₃₁ for normal ordering, Δm²₃₂ (negative) for inverted |
| `mass_shift` | largest relative difference between a heavy mass of the Lagrangian and its SPheno mass (above) |
| `s2_12`, `s2_13`, `s2_23`, `nu_ordering` | mixing angles and ordering (+1 normal, −1 inverted), in the flavor basis of the model (charged-lepton mass basis, as the LFV observables of the chain) |

Neutrino data are not imposed by construction: give them in `likelihood: data:` (e.g. `{observable: dm2_21, value:
..., sigma: ...}`) if you want them in the χ².

### Which sectors of smelli

With all the sectors smelli takes about 26 s per point; the sector `fast:quarks` is most of it and a model of
leptons barely changes it. So scans, fits and profiles first **screen** the sectors: `reference_points` (8) random
points of the box are evaluated with every sector, and only the sectors whose |Δ log L| exceeds `threshold` (0.01)
at one of the valid ones are kept for the run (`screening.json` in the results folder). If no sector passes, the
one that changes most is kept and a warning says so. At the end, fit and profile evaluate the best point again with
every sector and print the difference (`all_sectors` in `best.json`). `--include lfv --include ewpt` fixes the
sectors (no screening, no final check); `--exclude` removes sectors; `--reference-points 0` uses all of them.
`--fix-ckm` makes smelli faster and less consistent.

χ² of smelli spans many orders of magnitude (from 10⁻³ near the SM to 10⁸ or more at excluded points: its LFV
likelihood is Gaussian in the observable). Fits see χ² capped at 10⁸, plots measure everything from the reference
and clip.

## What is computed at each point

`--stages` (or `stages:` in the YAML block of the command):

- `spheno` (default): masses `m(<label>)` (absolute value, GeV), total widths `width(<label>)` (GeV), the LFV
  observables `BR(mu->egamma)`, ... of the FlavorKit block, and the branching ratios asked for (see "Decay widths
  and branching ratios" below).
- `micromegas`: `omega_h2`, `xf`, `sigma_SI_p`, `sigma_SI_n`, `sigma_SD_p`, `sigma_SD_n` and `m_dm`. The micrOMEGAs
  project is set up and compiled once.
- `smelli`: the EFT chain above (Matchete → smelli: `dchi2_smelli`, `dlogL:<sector>`, `flavio:<obs>`, neutrino
  observables).
- `eft` (scans): the EFT chain **without smelli**: Matchete, DsixTools and flavio's
  predictions at every point (`eft_valid`, `m_new_min`, `matching_scale`, `flavio:<obs>` of `--obs`, of
  `likelihood.smelli.observables` or the default LFV list, the neutrino observables), without loading smelli's
  likelihood (it starts in seconds instead of minutes, and uses much less memory) and without `dchi2_smelli` or
  `dlogL`. With `--jobs N` each worker has its own Matchete kernel, DsixTools kernel and flavio process. With `smelli`
  too, `smelli` runs the chain and `eft` is dropped. A scan has no likelihood unless it is asked for (`--likelihood`,
  or the stage `smelli`); `fit` and `profile` keep smelli as their default likelihood.

  **The runner (`--runner`).** Matchete gives the SMEFT coefficients at the matching
  scale; by default **DsixTools** runs them to the electroweak scale, matches onto the LEFT and runs the LEFT down to the
  scale where flavio computes each observable (1 GeV for muon observables, 1.8 GeV for tau ones, flavio's own scales;
  2 GeV for the others), and flavio computes the observables from that LEFT (WCxf, WET, JMS basis). With only observables with no SM part (lepton-flavor violation:
  μ→eγ, μ→3e, μ–e conversion, τ→3μ, K_L→eμ, B→Kμτ, ...; also baryon- and lepton-number violation, which flavio does
  not have yet) DsixTools runs once per point, with no SM run ([flavio](steps/flavio.md)). DsixTools stays
  open in its own Mathematica kernel during the run and solves the RGEs with NDSolve. Its matching includes the SM
  contributions, so a run with every SMEFT coefficient zero is subtracted (differences below 10⁻⁷ of the SM value are
  numerical noise and are dropped); that SM run is made once for the whole run when it does not change with the
  matching scale, which is checked at the second matching scale (see [flavio](steps/flavio.md)); with NDSolve it
  changes, so each point costs two runs of DsixTools, or one with only observables with no SM part.
  `--runner wilson` gives the SMEFT coefficients to flavio instead, whose library wilson runs and matches them (always
  the runner of smelli, whose likelihood needs the SMEFT). `scan.json` records
  the runner.

  **The matching scale (`--matching-scale`).** The lightest heavy mass of each point (the default), `heaviest`, or a
  fixed scale in GeV.

  **Without SPheno.** `--stages eft` (or `smelli`) alone runs no SPheno: the EFT chain needs only the parameters of the
  Lagrangian, and the validity of the EFT is decided with the heavy masses of the Lagrangian (`m_new_min`) instead of
  the SPheno spectrum; `mass_shift` is not computed. SPheno is added by itself, with a line that says why, when
  something needs it: micrOMEGAs, `--higgstools`, branching ratios, or data of the `likelihood:` block that are not
  columns of the EFT chain. Z'-explorer is not added to a run without SPheno, and `--set` and `--decay` are errors
  there.
- `higgstools`: only with `--higgstools` (see below).

### Decay widths and branching ratios

From the `DECAY` blocks of the SPheno spectrum (SPheno's one-loop decays, `DECAY1L`, are not read), in `scan`, `fit`
and `profile`, and so in `plot`, `--where`, `--iso`, the `likelihood:` data and `derived:`:

| column | |
|---|---|
| `width(P)` | total width of P (GeV) |
| `BR(P->A,B)` | branching ratio of P into A B; three-body `BR(P->A,B,C)`; at least two products, separated by commas |

A particle is a PDG code (`25`, `-24`) or a label of block MASS (`hh`, `Fv_4`, `VWp`, as in `m(<label>)`), with `^*`
for the antiparticle of a label (`VWp^*`, as SPheno writes it in its comments): `BR(25->24,-24)` and
`BR(hh->VWp,VWp^*)` are the same number, stored under the name you wrote (spaces removed). The parent must be a
particle, not an antiparticle (SLHA gives the decays of particles; conjugate the products instead). The order of the
products does not matter: the channels of the DECAY block with the same products, signs included, are summed. The
comma is what tells these columns from the FlavorKit ones (`BR(mu->egamma)`, `BR(Z->emu)`), which never have one.

- **Which columns.** `width(<label>)` of every particle with a DECAY block is stored at every point, like the
  masses. A branching ratio only when the run asks for it: `--decay "BR(25->22,22)"` (repeatable), `decays:` (a
  list) in the `scan:`, `fit:` or `profile:` block of the YAML, and every one named in the `likelihood:` data or in
  `derived:` (added by themselves). Storing every channel of every particle would add hundreds of columns; a plot
  of a branching ratio that the run did not store says how to ask for it. The list is part of the configuration
  (`decays` in `scan.json`), so `--resume` with another list is refused.
- **A channel that SPheno does not print is 0.** SPheno writes only the branching ratios above `SPHENOINPUT 12`
  (10⁻⁴ in SARAH's template) and nothing for a closed channel, so 0 means "below the threshold or closed", not a
  computed zero. Lower `SPHENOINPUT 12` in `sarah.spheno.input` if smaller branching ratios matter.
- **Stable particles.** SPheno 4.0.8 writes a DECAY block with width 0 and no channel for the particles it treats as
  stable (the photon, the gluon, the light leptons and neutrinos, the Goldstone bosons, the lightest odd state of the
  Scotogenic model, `Chi_1`): their `width(...)` is 0 and every branching ratio 0. Note also that SPheno gives tiny
  widths to some SM states it decays at tree level (`width(Fd_1)` ≈ 10⁻²⁶ GeV in the Scotogenic example).
- **A particle without a DECAY block gives no column** (when the decays are not computed, `SPHENOINPUT 11 = 0`, or
  the width is below `SPHENOINPUT 15`). A datum of the user on such a column then has no χ² at those points (a fit
  stops: the chain does not produce the observable). The end of the run counts the points where a requested column
  is missing (`decays_missing`).
- **Quote these names in the shell** (`"BR(25->22,22)"`): `>`, `(` and `*` are special there.
- **Checked before the run.** A column written wrongly is an error; when the SPheno spectrum of the point exists
  (`hepmate spheno`), a particle that it does not have is an error that lists its labels.

```
python -m hepmate scan models/scoto.yaml --param "mu_eta2=1e4:1e6:log" --points 50 \
    --decay "BR(25->22,22)" --decay "BR(25->24,-24)" --label s3
python -m hepmate plot models/scoto.yaml s3 --x "m(etR)" --y "BR(25->22,22)" --where "BR(25->24,-24)>0.1"
```

With more than three up or down quarks (vector-like quarks), every point is also checked for a CKM matrix far from
the SM (from UULMIX and UDLMIX; see [SPheno](steps/spheno.md#the-ckm-matrix-with-vector-like-quarks)). It is only a
warning: a flagged point keeps its χ², the row gets `ckm_off` in its `info` (no column), and `scan`, `fit` and
`profile` print one line at the end with the number of such points or nodes.

## HiggsTools at every point

Not used by default. With `--higgstools`, and HiggsTools in
`workspace.yaml` (`hepmate get higgstools`, or `hepmate init --higgstools-src`), `scan`, `fit` and `profile` add the
stage `higgstools`; `--mass-unc` sets the theoretical uncertainty of the neutral masses (2 GeV). A run asked to
resume with the configuration of an earlier run made with HiggsTools needs `--higgstools` again. After each run of
SPheno the HiggsBounds-5 files (`SPHENOINPUT 76 = 2`, set by default) are copied to the point's work folder (inside
the lock of SPheno, so that a parallel run does not overwrite them) and passed to one HiggsTools process kept open
for the whole run (the datasets are loaded once, about 0.5 s; then about 4 ms per point; the workers of `--jobs N`
share it). The conventions are those of the [HiggsTools step](steps/higgstools.md): SPheno's gg and γγ couplings,
h → Zγ at its SM value, Δχ² with respect to an SM-like scalar at 125.09 GeV with the same mass uncertainty
(`--mass-unc`).

| column | meaning |
|---|---|
| `hb_allowed` | 1 if HiggsBounds allows the point at 95 % C.L., 0 if not |
| `hb_max_ratio` | largest observed ratio of the limits HiggsBounds selected (above 1: excluded) |
| `hs_chi2` | HiggsSignals χ² of the point |
| `dchi2_hs` | `hs_chi2` minus the χ² of the SM reference (the term of the likelihood) |

The process and reference of the most sensitive limit (`hb_channel`) and, where m_h is farther than `--mass-unc`
from 125.09 GeV, `mh_outside` are kept in the `info` of each row (and in the nodes of a profile). Outside the
validity of the EFT a point still has no χ² when smelli is part of the likelihood: χ² with and without smelli are
never mixed on one plane. The summary counts the points excluded by HiggsBounds and those with m_h outside the
window; before the run starts, a warning says so when the spectrum of the starting point already has m_h outside
it. **The Scotogenic example:** λ1 is an input and the η loops move m_h (124.7 GeV at `base`, 141.9 GeV at `tev`,
128 to 184 GeV across the plane of `p1`), so with HiggsTools most of that plane is excluded by HiggsBounds; to study
it, solve λ1 at every point for m_h = 125 GeV with `--tune` (see "Rules of the points"), make λ1 a parameter of the run,
or run without `--higgstools`.
Plots draw the nodes excluded by HiggsBounds as a zone of their own (light blue, dashed border); where a node is
also outside the EFT or failed, the order is: failed, then excluded by HiggsBounds, then EFT not valid. A run made
with HiggsTools is plotted with the same likelihood (its stages are read from `scan.json`, `fit.json` or
`profile.json`). When HiggsTools is not used (no `--higgstools`, or not set up), a line says that the Higgs data
are those of smelli's `higgs` sector and that nothing is vetoed.

With the real HiggsTools 1.3 on the Scotogenic example, a scan at `base` over μ_η² = 10⁴–10⁶ GeV² (m_h from 124.3 to
126.9 GeV) is allowed by HiggsBounds everywhere (largest observed ratio 0.64–0.91); a 4 × 4 profile at `tev` is
vetoed at every node with a spectrum (m_h from 129.8 to 183.7 GeV); with λ1 = 0.176 (`--set MINPAR.1=0.176`) only the
column μ_η² ≈ 4·10⁷ GeV² survives. When the nodes with χ² do not form a single triangle of the grid (as there), the
plot draws them as squares in the color of their band instead of contouring regions (`regions: nodes_only` in the
report).

## Z'-explorer at every point

$S > 1$ is a veto in every mode of the likelihood. When `workspace.yaml` has a compiled
Z'-explorer (`hepmate get zprime`, or `hepmate init --zprime-src`) and the YAML has a second U(1) gauge group,
`scan`, `fit` and `profile` add the stage `zprime` by themselves; `--no-zprime` switches it off. After each run of
SPheno the Z' of the spectrum (the state called `VZp`, else PDG 32) is translated into a card and Z'-explorer runs
in the point's work folder (`work/zprime/`, or `work/w<k>/zprime/` for each worker of `--jobs N`: nothing is shared,
and the program is fast, so no process is kept open). The translation and the verdict are those of the
[Z'-explorer step](steps/zprime.md).

| column | meaning |
|---|---|
| `zp_allowed` | 1 if the largest S among the searches with a limit at that mass is at most 1, 0 if above; absent when there is no verdict |
| `zp_smax` | that largest S |
| `zp_width_ratio` | Γ/M of the Z' (above 5 %: no verdict) |
| `zp_S_<search>` | S of each search with a limit at that mass (`jj`, `bb`, `tt`, `ee`, `mumu`, `tautau`, `WW`, `Zh`) |

The `info` of each row (and the nodes of a profile) keeps `zp_channel` (the search of `zp_smax`), `zp_reason` when
there is no verdict (`mass_outside_tables`, `no_search_at_this_mass`, `wide`) and `zp_no_production` when the Z' has
no width into u, d, c, s, b (then every S is 0: no production, not a limit passed with margin). A spectrum without a
Z' gives no column. A point excluded by the Z' searches has no χ², in every mode of the likelihood; a point without
a verdict is not vetoed. The summary counts the points excluded, those without a verdict (by reason) and those
without production. Plots draw the nodes excluded by the Z' searches as a zone of their own (light purple,
dash-dotted border), and the nodes without a verdict as another one (light sand, dotted border: "no verdict of the
Z' searches"; their χ² is not drawn, so that they never look allowed); the order is: failed, excluded by HiggsBounds,
excluded by the Z' searches, no verdict of the Z' searches, EFT not valid. A
model without a second U(1) never gets the stage; when Z'-explorer is not set up for a model that has one, a line
says that nothing is vetoed by the Z' searches.

Tested with a fake SPheno and a fake Z'-explorer (`tests/test_zprime_runs.py`) and with the real programs in a 4 × 4
scan of DarkBS around `zveto` (see the [Z'-explorer step](steps/zprime.md), where a caveat on
the CKM matrix in that model is described). `fit` and `profile` with the real Z'-explorer, and `--jobs`, have not
been tried.

## Rules of the points: relations, conditions, SLHA columns, tuning

They work the same in `scan`, `fit` and `profile` (on the command line, or
in the block of the command in the YAML: `scan:`, `fit:` or `profile:`; the command line wins), enter the
configuration of the run (`scan.json`, `fit.json`, `profile.json`: a run is resumed only with the same ones), and
use the restricted expressions of `derived:` (numbers, `+ − * / **`, the functions listed there, `pi`, names of
parameters). Nothing else is evaluated.

- **Relations** (`--tie NAME=EXPR`, repeatable; `relations:` in the block): a parameter of the model computed at
  every point from the others, before anything runs. `--tie "M_N[2]=2*M_N[1]"` keeps a ratio of masses;
  `--tie "M_N[3]=3000"` fixes a value by its name in the Lagrangian. An expression can use the parameters of the
  run, the other relations (in any order; a cycle is an error) and the values of the point (`parameters:`,
  `--point`, `--set`), by any name of the same entry (`M_N[1]` or `M_N[1,1]`, `lambda5` or `MINPAR.5`). A related
  parameter cannot be scanned too, and with the EFT chain it must be a name of the Lagrangian. Its value is a column
  of every row.
- **Variables of the run.** A scanned name that is not a parameter of the model (`r`, `phi`) is allowed when a
  relation or a condition uses it; it is a column (so it can be plotted) but never reaches SPheno or the EFT chain.
  So a scan can run over the variables that suit the physics: a ratio of masses, a modulus and a phase:

  ```
  python -m hepmate scan models/scoto.yaml --point tev --param "M_N[1]=1000:5000:log" --param r=0.2:0.9 \
      --tie "mu_eta2=(M_N[1]/r)**2" --label ratio
  python -m hepmate scan models/scoto.yaml --param a=0:1 --param phi=0:6.2832 \
      --tie "y_N[1,2]=a*cos(phi)" --tie "Im(y_N[1,2])=a*sin(phi)" --label phase
  ```

  Expressions are real: a complex relation is written as two, one for the real part and one for the imaginary part,
  and `Im(...)` of a parameter can be used in them. y_N[1,3] = (1 + 2i) y_N[1,2] is
  `--tie "y_N[1,3]=y_N[1,2]-2*Im(y_N[1,2])" --tie "Im(y_N[1,3])=Im(y_N[1,2])+2*y_N[1,2]"`.
- **Conditions** (`--require CONDITION`, repeatable; `require:`): `EXPR < EXPR` (also `<=`, `>`, `>=`, `==`, `!=`)
  on parameters, variables of the run and relations, checked before anything runs. A scan draws points until it has
  as many as were asked for that satisfy all of them (`random`, `sobol`, `lhs`; a grid only loses nodes), and says how
  many draws were rejected (`rejected` in `scan.json`); if they reject almost every draw the scan stops before
  running. In a list scan, a fit or a profile a point that fails them is not evaluated: its status is
  `condition_failed` and it has no χ². Conditions on observables are what `--where` (plots, `--output-where`) and
  `--refine` are for: the observables are known only after the chain.

  ```
  python -m hepmate scan models/scoto.yaml --param "M_N[1]=100:2000" --param "mu_eta2=1e4:4e6:log" \
      --require "M_N[1] > 1.1*sqrt(mu_eta2)" --stages spheno,micromegas --label dm_eta
  ```
- **SLHA columns** (`--slha BLOCK.i[.j]` or `--slha NAME=BLOCK.i[.j]`, repeatable; `slha:` as a list or a mapping):
  any number of the SPheno spectrum as a column, e.g. the low-energy observables of SPheno that are not stored by
  default (`SPhenoLowEnergy`, `FlavorKitQFV`), the entries of a mixing matrix or a block of the model. The column is
  `slha:BLOCK.i.j` (the block in capitals) or the name given: `--slha "amu=SPhenoLowEnergy.21"`. An entry that the
  spectrum of a point does not have gives no column there. Those named by the data of `likelihood:`, by `derived:`
  or by `--tune` are stored by themselves. Check in the spectrum (`results/<Model>/spheno/SPheno.spc.<Model>`) which
  entry holds what: HEPmate does not interpret them.
- **Tuning a parameter** (`--tune PARAM=min:max:OBS=value`, `--tune-tol`; `tune: {param, range: [min, max],
  observable, value, tolerance}`): at every point PARAM is solved in [min, max] so that the SPheno observable OBS
  takes the value, within the tolerance (default 10⁻⁴ of the value), and then the whole chain runs at the solution.
  At each iteration only SPheno runs: first the two ends of the range, then, if OBS minus the value has the same sign
  at both, four points inside (log-spaced when the range spans more than two decades), then regula falsi (the
  Illinois variant) on the interval where the sign changes; at most 30 runs of SPheno. A point without a solution in
  the range, or where SPheno gives no spectrum during the search, gets the status `tune_failed: ...` with the reason.
  The solved value is a column (the name of the parameter) and `tune_evals` (the runs of SPheno it took) is in the
  `info` of the row; the summary gives how many points were solved and the mean number of runs. OBS is an output of
  SPheno: a mass `m(label)`, a width, a branching ratio, an LFV observable of FlavorKit or an `slha:` column. This is
  the way to keep m_h at 125 GeV in a model where a quartic coupling is an input (the Scotogenic example, see
  "HiggsTools at every point"):

  ```
  python -m hepmate scan models/scoto.yaml --point tev --param "mu_eta2=1e6:1e8:log" \
      --tune "lambda1=0.05:0.4:m(hh)=125.1" --higgstools --label mh125
  ```

  With `--tune` and no parameter to scan (no `--param`, no `--from`, no `params:` in the `scan:` block) the scan is
  one point, that of `--point` (the base point by default), with PARAM solved there: "adjust λ1 so that
  m_h = 125.1 GeV at this point" is

  ```
  python -m hepmate scan models/scoto.yaml --point tev --tune "lambda1=0.05:0.4:m(hh)=125.1" --label tev_mh
  ```

  Without `--tune`, a scan with no parameter is still an error.
- **The best point of a fit** is written with the relations applied and the tuned value, without the variables of
  the run, so the pasted `points:` block gives the point of the fit.

## `hepmate scan`

> **Ask the assistant:** "Scan λ5 from 10⁻¹¹ to 10⁻⁹ and M_N1 from 200 to 1000 GeV in `models/scoto.yaml`, 200 points,
> with the relic density at every point."\
> **It runs:** `hepmate scan models/scoto.yaml --param lambda5=1e-11:1e-9:log --param "M_N[1]=200:1000" --points 200
> --method lhs --stages spheno,micromegas --label s1`\
> **Results:** `results/<Model>/scan/s1/` (`points.jsonl`, `points.csv`, `scan.json`)

```
python -m hepmate scan models/scoto.yaml --param lambda5=1e-11:1e-9:log --param "M_N[1]=200:1000" \
    --points 200 --method lhs --stages spheno,micromegas --label s1
python -m hepmate scan models/scoto.yaml --point tev --param "mu_eta2=1e6:1e8:log" --param "M_N[1]=1000:1e4:log" \
    --points 100 --stages spheno,smelli --label s2
```

`--param NAME=min:max[:log][:nodes]` names a parameter; `log` samples uniformly in the logarithm, and a whole
number after the range is the number of nodes of that axis in a grid (`"M_N[1]=200:1000:log:9"`; the axes without
one share what is left of `--points`). `--param "lambda5=1e-10,1e-9,1e-8"` takes only those values (a grid uses
each of them; the other methods choose among them with equal weight; not in `fit` or `profile`). `--param
lambda_HS=0.3` (one value) fixes the parameter at it, a list of one value: with only such parameters the scan is one
point, whatever `--method` and `--points` say (one way to run the chain at a point with other values than those of
`--point`, kept in the scan's table). In the YAML block: `[min, max]`, `[min, max, log, nodes]`,
`{min, max, scale, nodes}` or `{values: [...]}` (also `{values: [0.3]}`). NAME is a coupling of the
Lagrangian (`lambda5`, `mu_eta2`), one element of a matrix in the index order of `parameters:` (`y_N[1,2]`, its real
part, or `Im(y_N[1,2])`; for a symmetric matrix `M_N[2]` is `M_N[2,2]`, and `M_N[1,2]` also sets `M_N[2,1]`; for an
antisymmetric one `f[2,1] = x` sets `f[1,2] = -x`, and the diagonal is not a parameter), or an entry of the SPheno input
(`MINPAR.5`; not with the stage `smelli`). `--point NAME` takes the parameters that are not scanned from a named
point. Quote names with brackets in the shell. `--method` is `random` (default), `lhs`, `sobol` or `grid`; `--seed`
makes the sampling reproducible. `sobol` is a scrambled Sobol sequence (scipy): it covers the box more evenly than
`random` (no clusters and holes), which matters most with few points in several dimensions.

**More points for a finished scan.** With `--method random` or `sobol` the first N points do not depend on how many
are asked for, so `--resume` with a larger `--points` evaluates only the new ones (the number of points is not part
of the configuration of these scans, and the points already done are checked against the new sampling). With `lhs`
and `grid` every point depends on the number, so a resume with another one is refused. A scan with `--refine` cannot
be extended this way (its refinement comes after the points of the scan).

**Refinement around a condition (`--refine`).** `--refine "omega_h2>0.11" --refine "omega_h2<0.13"` (repeatable: all
of them; the syntax of `--where`) draws, after the points of the scan, `--refine-points` (default: as many as the scan
has) more points around those that satisfy the conditions: each new point starts from one of them, in turn, and moves
every continuous parameter by a normal deviate in the unit box of its range (`log` ranges in the logarithm) of
standard deviation `--refine-width` (default half the typical spacing of the selected points, 0.5/m^(1/d) for m points
in d dimensions), reflected at the border; discrete parameters keep their value, and the conditions of `--require`
still hold. The new rows follow with the next indices and have `refine_of` (the index of their origin) in their
`info`; `refine_points` is in the summary. It fills thin regions (the relic density, a narrow band of a limit) with
the points of one scan, without MCMC; the density of points then says nothing about probability. In the YAML:
`scan: {refine: {where: [...], points: N, width: W}}`. Not with a list scan.

**Points of your own (`--method list --from FILE.csv`).** A CSV file whose header names the parameters, as in
`--param`, and whose rows are the points:

```
# benchmark points from the paper
lambda5,mu_eta2,"M_N[1]"
1.0e-10,2.5e7,1000
3.0e-10,4.0e7,1500
```

**An output file of your own (`--output`, `--column`, `--output-where`).**
`--output FILE.csv` (inside the work folder, e.g. `exchange/`) writes every point as soon as it is done, in the order
of the scan (with `--jobs N` a point that ends early waits for those before it): `index` and the scanned parameters,
then the columns of `--column` (repeatable, or `columns:` in the block: any column of the rows, `m(etR)`, `omega_h2`,
`chi2`, `slha:...`, `flavio:...`, a relation; each number in the shortest form that gives back the same value, e.g.
`330.77437`) and `status` (`ok`, the failure of the point, `not computed:
<columns>` or `EFT not valid`). With the EFT chain and no `--column`, the columns are `flavio_<observable>` of each
observable and the status `flavio_status`, as below. `--output-where "m(etR)<800"` (repeatable) writes only the points
that satisfy it. An existing file is never overwritten; `--resume` writes it again from the points already done.

**Files with more columns (`--keep-columns`, `--output`).** A file whose
other columns are not parameters (the results of an earlier run, a status, labels) is an error unless `--keep-columns`
is given: then the columns that are not parameters of the model are carried unchanged (any text), and the log lists
them (a misspelled parameter would be carried too: check the list; a column used by a relation is a variable of the
run). With `--output` each row starts with the original line of the file, the same text, then `flavio_<observable>`
for each observable of the EFT chain (in the shortest form that gives back the same value) and `flavio_status` (`ok`, the failure of the point, the error of
flavio for an observable, or `EFT not valid`), or the columns of `--column` and `status` (`hepmate_status` when the
file has a column `status`). `--max-time` stops after the point in progress, so the file always holds the points
done, in order. An existing file is never overwritten; `--resume` writes it again from the points already done and
goes on. For example, flavio's ℓ→3ℓ′ at points computed before, with the EFT chain alone, the matching scale at the
heaviest mass and a stop after 50 minutes:

```
python -m hepmate scan models/zeebabu.yaml --from exchange/points.csv --keep-columns --stages eft \
    --obs "BR(mu->eee)" --obs "BR(tau->mumumu)" --obs "BR(tau->eee)" --matching-scale heaviest \
    --max-time 3000 --output exchange/points_flavio.csv --label lto3l
```

`--from FILE.csv` alone means `--method list` (in the YAML: `scan: {method: list, from: FILE.csv}`, relative to the
YAML). Every point is evaluated in the order of the file (`index` is the row, counting from 0), with the same stages,
likelihood, `--jobs` and `--set` as any scan; the parameters that are not in the file take the values of the base
point or of `--point NAME`. Lines that are empty or start with `#` are skipped; the separator is a comma, or `;` or a
tab when the header has one (quote a name with a comma in it, `"y_N[1,2]"`, in a file separated by commas); every
cell must be a number, with a point as the decimal separator (a spreadsheet in Spanish or German writes `;` and
decimal commas: change the decimal separator before exporting). An empty cell is an error: leave the column out to
keep the value of the point. Everything is checked before the first point runs: the header (known names, no
parameter twice, also under two names such as `M_N[1]` and `M_N[1,1]`), the number of values in each row and the
numbers. `--points N` evaluates the first N rows (`scan.points` of the YAML does not apply to a list); `--param` is
an error. `--seed` only chooses which points of the file are the reference points of the screening of the smelli
sectors (`reference_points` of them, chosen among the rows instead of in a box). The numbers of the file, not its
path or its layout, enter the configuration (`points_sha256` in `scan.json`): `--resume` works with the same points
in a file that was moved or rewritten, and is refused when a number changed. `scan.json` keeps the path
(`points_file`); the range of each parameter in it is the smallest and largest value of its column (`scale: list`).

A scan has no likelihood unless it runs the stage `smelli` or the YAML has data: then the table has a `chi2` column
(empty where there is none). The table goes to `results/<Model>/scan/<label>/`: `points.csv`, `points.jsonl`
(appended while running), `scan.json` (configuration, also the smelli sectors and the replaced observables). A point
where SPheno fails is kept with its `status`; the input and log of the first 20 are saved in `work/failed/`.
`--resume` continues an interrupted scan with the same options (and reuses its screening); `--max-time SECONDS`
stops cleanly. A scan never overwrites another one.

## `hepmate fit`

> **Ask the assistant:** "Find the point of `models/scoto.yaml` around `tev` with the lowest χ² for my data in the
> `likelihood:` block and smelli, varying μ_η² and M_N1."\
> **It runs:** `hepmate fit models/scoto.yaml --point tev --param "mu_eta2=1e6:1e8:log" --param "M_N[1]=1000:1e4:log"
> --label f1`\
> **Results:** `results/<Model>/fit/f1/` (`best.json`, `best_point.yaml` with the best point as a `points:` block,
> `history.jsonl`)

```
python -m hepmate fit models/scoto.yaml --point tev --param "mu_eta2=1e6:1e8:log" --param "M_N[1]=1000:1e4:log" \
    --max-evals 200 --label f1
```

A χ² **minimum**, not a posterior. `--method de` (differential evolution, global, default) or `nelder-mead` (local;
good after a scan with `--from-scan <label>`). `--max-evals` (300) bounds the evaluations of the chain. Points
without χ² (EFT not valid, chain failed) are seen by the optimizer as χ² = 10⁸.

Output in `results/<Model>/fit/<label>/`: `best.json` (parameters, χ², the terms of your data with their pulls,
`dchi2_smelli`, `all_sectors`, and with smelli alone `sm`: Δχ² of the best point minus the SM and its significance
for the number of fitted parameters) and `history.csv`/`history.jsonl`. χ²/dof and a p-value are given only with
`--likelihood user` and more data than parameters: smelli's hundreds of correlated observables measured relative
to the SM do not define them. Differential evolution may stop at a local minimum: repeat with another `--seed`.

`--jobs N` (with the EFT chain) evaluates the candidates of differential evolution N at a time; see "Parallel
evaluation" below. It is ignored, with a note, with `--method nelder-mead`, which needs each point before the next.

### The best point as a named point

At the end `fit` prints the best point as a block of [named points](model-format.md#named-points-points), ready to
paste into the YAML, and saves it in `best_point.yaml` (and in `best.json`, `point_block`). It never changes your
YAML.

```yaml
points:
  # hepmate fit f1: chi2 = 0.00612, from the point tev
  fit_f1:
    lambda5: 1.0e-09
    mu_eta2: 94612345.67891234
    "M_N[1]": 2067.3333333333335
    "M_N[2]": 2000.0
    "M_N[3]": 3000.0
```

- It holds parameters of the Lagrangian only, and everything that differs from the base point (`parameters:`): the
  fitted values, and also those of the point the fit started from (`--point`) and the `--set` entries that are the
  input of a parameter of the Lagrangian, so the pasted point alone gives the point of the fit (`--point fit_f1`).
  Numbers are written in full (17 significant digits), complex ones as `"a+bi"`. A matrix with at most three
  changed numbers is written element by element (`"M_N[1]"`, `"y_N[1,2]"`, `"Im(y_N[1,2])"`), otherwise whole.
- **Parameters given as SPheno entries** (`--param MINPAR.5=...`, `--set MINPAR.1=0.2`) are written with the name
  of the Lagrangian parameter whose input they are (`lambda5`, `lambda1`, `y_N[2,1]` for `YNIN 2 1`, `Im(...)` for
  an `IM...` block, the SARAH symbol for a `MINPAR` entry that is not a coupling, such as a gauge coupling of an
  extra U(1)). An entry that is the input of no parameter (`SPHENOINPUT`, `SMINPUTS`, `MODSEL`, a block HEPmate does
  not know) cannot be part of a point: it is listed under the block (`not_in_block`), to be given again with `--set`
  or in `sarah.spheno.input`.
- **Checked by reading it back.** The block is read as the YAML would read it, and the point in the names of the
  Lagrangian and the SPheno input entries are compared with those of the fit. A difference is reported (`warnings`):
  an entry of `sarah.spheno.input` wins over a named point (it did not win over the fitted value or `--set`), or
  `parameters:` does not give a coupling whose element was fitted.
- **With the EFT chain**, `--set` changed only the SPheno input of the fit; in the point the same values go to both
  chains, and a line says so.
- Without a `parameters:` block there are no named points: the best values stay in `best.json`.
- The name is `fit_<label>`; if your YAML already has a `points:` block, paste only the lines below `points:`.

## `hepmate profile`

> **Ask the assistant:** "Draw the regions allowed at 1, 2 and 3 σ in the plane μ_η², M_N1 of `models/scoto.yaml`."\
> **It runs:** `hepmate profile models/scoto.yaml --point tev --x "mu_eta2=1e6:1e8:log" --y "M_N[1]=1000:1e4:log"
> --grid 10 --adapt 2 --label p1`, then `hepmate plot models/scoto.yaml p1`\
> **Results:** `results/<Model>/profile/p1/` (`grid.csv`, `best.json`, `profile.json`, `plots/plane.pdf`)

```
python -m hepmate profile models/scoto.yaml --point tev --x "mu_eta2=1e6:1e8:log" --y "M_N[1]=1000:1e4:log" \
    --grid 10 --adapt 2 --label p1
```

χ² on a grid of two parameters (`--grid N` or `NXxNY`, default 12; or the `profile:` block of the YAML with `x`, `y`,
`grid`, `adapt`, `max_refine`, `params`, `stages`). By default the other parameters keep the values of the point;
`--param NAME=min:max` minimizes χ² over them at every node (a profile likelihood: `--evals-per-node` (40)
evaluations per node, so up to 40 times more expensive; try a coarse grid first).

The regions are the nodes with $\chi^2 - \chi^2_{\rm ref}$ below the $\Delta\chi^2$ of **1, 2 and 3 σ for two parameters** (2.30, 6.18 and
11.83): outside the n σ region the model is excluded at n σ. χ²_ref is the lowest χ² found (the grid plus a short
minimization from the best node, `--best-evals` 20); with smelli alone it is at most 0, the SM, which the model
reproduces in its decoupling limit, so the regions are measured from the SM when no point does better. Then
`allowed_region_only` is among the warnings and the plot shows no best-fit star.

**Adaptive refinement** (`--adapt`, default 2 passes): after the grid, the cell that holds the best fit and every
cell whose corners lie on both sides of a contour (in the first pass also of the border of the validity of the EFT)
are split in four, adding the center and the middle of the sides. The extra points go along the contours, where they
change the picture; nothing is smoothed. `--max-refine` bounds the new nodes (default: as many as the grid has);
when it does not reach every cell, the 2 σ contour goes first, then 1 and 3 σ, then the border of validity.

Files in `results/<Model>/profile/<label>/`: `profile.json`, `points.jsonl` (every evaluation), `grid.jsonl` and
`grid.csv` (one row per node), `screening.json`, `best.json` (best point, reference, number of nodes in each region,
warnings) and `plots/plane.png`, `plots/plane.pdf`. `--resume` continues an interrupted profile.

With Z'-explorer at every node, `best.json` also has `zp_edge`: the edge S_max = 1 between neighboring nodes of a
column (`along: "y"`) or a row (`along: "x"`), with log₁₀ S_max interpolated linearly in the coordinate of the axis
(log for a log axis), as the smooth plot draws it; the profile prints a few of its points. Nodes without a verdict
take no part in it: the edge is never drawn across them. They are counted in `nodes_zp_no_verdict` and listed in
`zp_no_verdict` (`x`, `y`, `reason`).

Warnings in `best.json`: `incomplete`, `failed_nodes`, `eft_not_valid_in_part_of_the_plane`,
`higgsbounds_excludes_part_of_the_plane` (with `nodes_hb_excluded`), `zprime_searches_exclude_part_of_the_plane`
(with `nodes_zp_excluded`), `allowed_region_only`, `vetoes_only` (no term of the χ² varies over the plane, e.g. only
the vetoes of Z'-explorer or HiggsBounds: the plane is an allowed region and the plot has no best-fit star; it fills
the allowed region up to the zones, named "allowed (only vetoes, no chi2)"; such a profile is run with
`--likelihood user` and no data, which is accepted when Z'-explorer or `--higgstools` runs at every point),
`best_fit_on_the_border` (the minimum may lie outside the plane), `region_<n>σ_touches_the_border`,
`region_1σ_under_resolved` (fewer than 4 nodes: use a finer grid or a smaller plane).

## `hepmate plot`

> **Ask the assistant:** "Make a figure of profile `p1` for my paper, with the region names written on it."\
> **It runs:** `hepmate plot models/scoto.yaml p1 --style paper --export exchange/fig1`, then edits
> `exchange/fig1.py` and lists what it added for you to keep or drop\
> **Results:** `exchange/fig1.pdf`, with `fig1.py`, `fig1.npz` and `fig1.json`

```
python -m hepmate plot models/scoto.yaml p1                                   # the regions of a profile
python -m hepmate plot models/scoto.yaml p1 --nodes --out plano.pdf
python -m hepmate plot models/scoto.yaml s2 --contours --x mu_eta2 --y "M_N[1]" --logx --logy --bins 15
python -m hepmate plot models/scoto.yaml s1 --x "m(etR)" --y "BR(mu->egamma)" --color omega_h2 --logy --logc
python -m hepmate plot models/scoto.yaml f1 --x lambda5 --y chi2 --logy
python -m hepmate plot models/scoto.yaml s1 --hist omega_h2 --logx
python -m hepmate plot models/scoto.yaml p1 --style paper --iso "flavio:BR(mu->egamma)=1e-14,1e-13" --mark tev
python -m hepmate plot models/scoto.yaml s3,f3 --corner --params "mu_eta2,M_N[1],lambda5" --style paper
python -m hepmate plot models/scoto.yaml --figures                            # every figure of the plots: block
```

The label can be a scan, a fit or a profile. For a profile the default is the plot of its regions (filled 1, 2 and
3 σ, only the bands that have nodes, and an entry when part of the plane is excluded beyond 3 σ; light gray where
the EFT is not valid; light red where the chain failed, e.g. no SPheno spectrum, so that the plot always
covers the whole plane (each zone reaches the first nodes with χ², so the unresolved half cell at a border is
never left white); the edge of each datum of the user, ±1 σ or the limit; a star at the best fit). `--contours` on a scan or a fit bins the points (`--bins`) and keeps the lowest χ² of each bin: cheaper
than a profile, but an empty bin says nothing. `--nodes` marks the evaluated nodes, `--no-edges` hides the data,
`--no-fill` draws the 1, 2 and 3 σ contours as solid, dashed and dotted lines instead of filled regions, and `--fill`
fills them (the default depends on the style, see "Styles").
The output file can be PNG, PDF or SVG (`--out`, inside the work folder).

Scatter plots: `--where "m(etR)<800"` (repeatable; also `"BR(mu->egamma)<1e-13"` and `"width(etR)<1e-3"`) selects rows; `--allowed` keeps the points that satisfy every
limit and every Gaussian datum of the user within `--nsigma` (2); `--limits` draws those data on the axes named like
the observables. Plots never run the chain again.

### Styles

`--style diagnostic` (the default of the command) has a title with the model, the run and the likelihood, and the
legend on the right. `--style paper` (the default of the `plots:` block) is for a journal: the width of one column
(`--width single`, 3.4 in) or of the page (`double`, 7.0 in; the default of a corner plot) or a number of inches;
Computer Modern through matplotlib's mathtext (no LaTeX installation needed; `--usetex` uses yours), 10 pt (11 pt
for the width of the page; the legend 2 pt smaller), ticks inside, no title (`--title` adds one), the legend below the
axes (`--legend right|below|inside|none`), TrueType fonts embedded in the PDF and 300 dpi for PNG. The text of a
paper figure is always in English, whatever `--lang` says. Labels of yours may have `<`, `>`, `|`, `_`, `{`, `}` and `\`
outside `$...$`: the font has other characters in their places, so HEPmate writes them as mathematics. With `--usetex` it
also escapes `%`, `#`, `&` and `^`; a label with a backslash is taken as LaTeX of yours.

The two styles draw the regions of a plane differently:

| | `diagnostic` | `paper` |
|---|---|---|
| 1, 2, 3 σ | filled regions (`--no-fill`: lines) | lines (solid, dashed, dotted) and a faint tint inside 1 σ (`--fill`: filled regions) |
| contours | on the triangles of the nodes, as computed (`--smooth` to change) | from a fine grid (`--no-smooth` to change) |
| zones without χ² or vetoed | light tints with a border: gray (EFT not valid), red (chain failed), blue (HiggsBounds), purple (Z′ searches) | the same |

The smooth drawing interpolates every quantity of the nodes (Δχ², the column of an iso-line, the edge of a datum)
with a C¹ piecewise-cubic interpolant (Clough–Tocher) on a 320 × 320 grid in the unit square of the plot (log axes
as log), smoothed by a Gaussian of a third of a cell, and blurs each zone by half a cell before its 0.5 line is
drawn: the corners of the coarse cells disappear and the zones keep their place on straight stretches. The zone of
the Z′ searches is the exception: its edge is the line S_max = 1 of Z′-explorer, log₁₀ S_max interpolated as the Δχ²
is, at the nodes with a verdict. Only the drawing changes: the nodes, their χ² and what the run reports are the same, and nothing below the size of a cell is
resolved either way. `diagnostic` keeps the triangles, so that what was computed is seen as it is. The labels of
the iso-lines of different columns are written at different heights, and a piece shorter than its label is left
without one.

### Editing the look of a figure (`--export`)

```
python -m hepmate plot models/scoto.yaml p1 --style paper --iso "flavio:BR(mu->egamma)" --mark tev --export exchange/fig1
cd exchange && python fig1.py                     # draws fig1.pdf and fig1.png
```

`--export STEM` (with the regions of a plane) also writes, inside the work folder:

- `STEM.npz`: the grids as drawn (Δχ², the zones, the iso-lines, the edges of the data, the overlays);
- `STEM.json`: the layers in order (what each one is, its levels, colors, line styles, the texts of the labels and
  where they go), the named fields that annotations may use (`fields`), the axes (labels in LaTeX, scales, limits,
  ticks), the legend, and the provenance (the command and the runs with the sha256 of the tables they read);
- `STEM.py`: a short script that draws the figure from those two files with numpy and matplotlib only;
- `hepmate.mplstyle`, if the folder has none: the rc settings of the style, used by every `STEM.py` of the folder
  (one place for the fonts and sizes of all the figures of a paper; it is never overwritten).

HEPmate draws the data the same way every time. The script is where the figure is made to tell them well, by
judgment rather than by rule: an agent preparing figures for a paper is expected to edit it on its own initiative
(CLAUDE.md, skill `scan-and-fit`), and so may you. Anything about how the figure looks can change (colors, line
widths, fonts and sizes, the wording and place of the legend, the size of the figure, panels), and any element that
helps a reader can be added with matplotlib code: names of regions, arrows, callouts, a highlighted point or line,
shading between levels the figure draws, a box with the fixed parameters, an inset. What it shows stays that of the
run: every line, region, point and number comes from `STEM.npz` and `STEM.json`, the model's YAML or the user, with
no new levels, lines or regions, no smoothing or interpolation of one's own and no layer left out (the rule is
written at the top of the script and in `STEM.json`). An agent lists what it added, as its choices, so that you can
keep or drop each one. `--export` needs the smooth drawing. A second `--export` with the same `STEM` writes the new
`STEM.npz` and `STEM.json` and keeps the `STEM.py` that is there (it may hold edits and annotations; it draws the
new data); delete it for a fresh script.

In the `plots:` block, `export: true` exports a plane to `exchange/<figure name>` every time `--figures` draws it
(`export: paper/fig2` to `exchange/paper/fig2`); `figures.json` records the files (`export`, `export_kept`). The
figure for the paper is then `exchange/<name>.pdf`, drawn by `python <name>.py`; HEPmate's own version stays in
`results/<Model>/figures/`.

#### Annotations

`python STEM.py --layers` lists the layers of the figure with the levels it draws:

```
zone:eft                         levels 0.5                     EFT not valid (m_new < 1000 GeV)
zone:failed                      levels 0.5                     no result (the chain failed)
chi2                             levels 2.296, 6.18, 11.83      Δχ² of this profile (relative to its minimum)
iso:flavio:BR(mu->egamma)        levels 1.5e-13, 3e-13, ...     flavio:BR(mu->egamma)
iso:m(etR)                       levels 2500, 5000, 7500, 1e+04 m(etR)
```

(also `zone:higgsbounds`, `zone:zprime`, `zone:zprime_no_verdict`, `edge:<observable>` for the edges of the data and
`overlay:<label>` for
other profiles). The section "annotations" of the script has helpers that use them:

| helper | what it draws |
|---|---|
| `text(s, x, y, axes=False)` | text at a point (data coordinates, or fractions of the axes), with a white halo |
| `arrow(s, to, frm, to_axes=False, frm_axes=False)` | an arrow from the text at `frm` to the point `to` |
| `box(s, loc="upper left")` | a text box in a corner (e.g. the parameters held fixed, from the model's YAML) |
| `shade(name, below=, above=, color=, alpha=, hatch=, label=)` | the part of the plane where a layer is below / above one of its levels (both: between two; a zone: where it holds); `label` adds it to the legend |
| `spot(name, below=, above=)` | a point well inside that part of the plane, away from its border, the frame, the other lines, the labels of the iso-lines and the marked points: where to write its name |

```python
text(r"$1\sigma$", *spot("chi2", below=2.30), color="#1f5fae")
arrow("EFT not valid", to=spot("zone:eft"), frm=(0.42, 0.80), frm_axes=True)
shade("iso:m(etR)", above=7500, color="#c9a227", alpha=0.12, hatch="//", label=r"$m_{\eta_R} > 7.5$ TeV")
box(r"$\lambda_5 = 10^{-9}$, $M_{N_{2,3}} = 2, 3$ TeV", loc="upper right")     # PARAMS["fixed"] at point tev
```

`--layers` also prints the parameters of the plane (`STEM.json`, `provenance.parameters`): the point of the run,
the two on the axes, those a scan, a fit or a profile varied, and the values of all the others at that point
(`PARAMS["fixed"]` in the script). A box of fixed parameters is copied from there: the point of the run (e.g. `tev`)
is not necessarily the `parameters:` block of the YAML.

The helpers are a convenience, not a limit: any matplotlib code goes. Levels are values of the quantity (2.30 for 1σ, 7500 for the iso-line at 7500 GeV, `1e-12` for one at 10⁻¹²), and
only those the figure draws: `shade("iso:m(etR)", above=6000)` stops with "6000 is not a level of iso:m(etR)". To
shade at another value, draw that iso-line first (`--iso "m(etR)=6000"`) and export again. A number written in a
label comes from the export, the model's YAML or the user. A limit from a paper is not an annotation: it is a curve
of the user with its source (`--curve`).

### Layers on a plane

With `--contours` (or a profile) some layers can be drawn on top of the regions. They use only what the run
stored: nothing is computed again.

- `--iso COLUMN[=v1,v2][;label=TEXT]` (repeatable): labeled iso-lines of any numeric column of the nodes (an
  observable, `flavio:BR(mu->egamma)`, `m(etR)`, `mnu_3`, a derived column, a parameter that was minimized over).
  Without levels HEPmate chooses them: whole decades when the values span two decades or more (contoured in log10),
  otherwise round numbers; a level outside the range of the values on the plane is skipped (`iso[].drawn` in the
  JSON). An iso-line is the value at the nodes interpolated linearly between them: on a coarse grid it is as
  polygonal as the regions.
- `--mark NAME` (repeatable): a named point of the YAML (`base`, `tev`) placed with its values of the two parameters
  of the plane (a point that does not set one of them is an error), or any point with `--mark "BP;x=2e7;y=3000"`.
  A point outside the plane is not drawn and is reported.
- `--overlay PROFILE[;label=TEXT]` (repeatable, profiles only): the 1, 2 and 3 σ contours of another profile of the
  same two parameters, as lines of one color (each with its own reference χ²). Use it to compare likelihoods
  (smelli alone against smelli + Ω h²) or points (`--point base` against `tev`).
- `--curve FILE[;label=TEXT;shade=above|below;x_factor=F;y_factor=F]` (repeatable; also on scatter plots): a curve of
  your own, two columns in the units of the axes (`x_factor`, `y_factor` convert, e.g. `y_factor=1e36` for cm² to
  pb), in the order of the file (an exclusion contour may turn back; a blank line starts a new piece). `shade` tints
  the side that the curve excludes, over the regions and under the lines; a zone (EFT not valid, excluded by a search,
  ...) stays on top of it; on a scatter plot so do the points. Curves never change the frame set by the points. HEPmate
  ships no curves: write the source of each next to it.

### Corner plots

```
python -m hepmate plot models/scoto.yaml s3,f3 --corner [--params a,b,c] [--bins 15]
```

The profile likelihood of N parameters from the points of one or more scans, fits or profiles together (the label
can be a list). On the diagonal, Δχ² of each parameter profiled over the others: the lowest χ² of the points in each
bin, with lines at Δχ² = 1, 4, 9 (1, 2, 3 σ for one parameter). Below it, each pair of parameters with the lowest
Δχ² of each cell and the regions of two parameters (2.30, 6.18, 11.83). Light gray cells have no point; rose
cells have points but no χ² (EFT not valid or the chain failed). Δχ² is measured from the lowest χ² of all the
points, and with smelli alone from at most the SM, as in a profile; then no best fit is drawn.

Nothing is interpolated or smoothed, and the picture is only as good as the points: the lowest χ² of a bin is
above the true profile unless some point of the bin reached the minimum over the other parameters, so with a coarse
sampling the regions come out **smaller** than they are. A random or LHS scan covers the box, a fit concentrates its
points near the minimum: combine both (`s3,f3`). The output says what fraction of the cells has points. The ranges
and scales (lin or log) of the parameters come from the runs; `--params` chooses and orders them (default: all the
parameters of the runs). The runs must use the same likelihood (`--likelihood` to force one); runs with different
smelli sectors are compared with a warning. For two parameters a profile (`hepmate profile`) is better: it
minimizes at fixed nodes and refines along the contours.

### Figures for a paper (`plots:`)

A `plots:` block in the YAML lists the figures of a paper; `hepmate plot MODEL.yaml --figures` draws all of them
again (or `--figures NAME ...` some), without running the chain, in `results/<Model>/figures/<name>.<format>`.

```yaml
plots:
  defaults: {style: paper, width: single, formats: [pdf, png]}   # optional; these are the defaults
  plane_tev:                         # the name of the figure is the name of its files
    from: p1                         # a profile: its regions
    iso: ["flavio:BR(mu->egamma)=1e-14,1e-13", {column: "m(etR)", levels: [2000, 4000], label: "m_eta"}]
    mark: [tev]
    overlay: [{from: p2, label: "smelli + relic density"}]
    curves: [{file: data/limit.csv, label: "Some search (2025)", shade: above}]
  corner:
    from: [s3, f3]                   # several runs: a corner plot
    params: [mu_eta2, "M_N[1]", lambda5]
    width: double
  lfv_vs_meta:
    from: s1
    x: m(etR)
    y: BR(mu->egamma)
    color: omega_h2
    logy: true
```

Every key is an option of `hepmate plot` without the dashes: `from` is the label (a list for a corner plot),
`kind` is `plane`, `scatter`, `hist` or `corner` (guessed when absent: several runs or `params` → corner, `hist` →
hist, `x` and `y` → scatter, otherwise plane; give `kind: plane` for the binned regions of a scan), `iso`, `mark`,
`overlay` and `curves` are lists (of texts as on the command line, or of mappings), `edges: false` is `--no-edges`,
`fill` and `smooth` (true or false) are `--fill`/`--no-fill` and `--smooth`/`--no-smooth` (absent: the style
decides), `export: true` (planes only) is `--export exchange/<figure name>` (a text: `exchange/<text>`; see "Editing
the look of a figure"), `formats` is a list of `pdf`, `png`, `svg`. An unknown key is an error and nothing
is drawn. A figure whose run does not exist yet is reported (✗) and the others are drawn; the command then ends with
status 1.

`results/<Model>/figures/figures.json` records, for each figure, the equivalent command (`hepmate plot ...`), its
options, the files, the runs it was drawn from with the sha256 of the table each one read (`grid.jsonl` of a
profile, `points.jsonl` of a scan, `history.jsonl` of a fit), the versions of HEPmate and matplotlib, and the best
point and warnings of the run: what a referee may ask later. `hepmate clean` keeps `figures/` (only `clean --full`
deletes it).

### LaTeX labels

Axes are labeled with LaTeX (matplotlib's own mathtext). HEPmate knows `omega_h2`, `m_dm`, `sigma_SI_p`, `chi2`,
`dchi2_smelli`, `BR(mu->egamma)`, the neutrino columns, `flavio:` and `dlogL:` columns, and derives `m(<label>)` as
`m_{label}` in GeV. The parameters of the Lagrangian get the `latex` of `sarah.couplings` (or a guess from the
name: `lambda5` → λ₅), with the indices of a matrix element (`M_N[1]` → (M_N)₁₁), `Im` and the units of the term
(a scalar bilinear is GeV², a fermion bilinear or a cubic scalar coupling GeV). For anything else, or to change
them, add a `labels:` block to the YAML (column → LaTeX, without `$`, single quotes):

```yaml
labels:
  "M_N[1]": 'M_{N_1}\ [\mathrm{GeV}]'
  mu_eta2: 'm_\eta^2\ [\mathrm{GeV}^2]'
```

`--xlabel`, `--ylabel` and `--clabel` override one plot; `--usetex` uses your own LaTeX.

## Times

Every point (or node) prints its time, and every command ends with the total and the mean per evaluation of the
chain (`seconds_total`, `seconds_per_evaluation` in the JSON; the screening has `screening_seconds`). For a scan or a
fit the total is the sum over the points; for a profile it is the wall time.

## Parallel evaluation (`--jobs N`)

`hepmate scan`, `hepmate profile` and `hepmate fit` evaluate N points at the same time, with or without the EFT chain.
Each worker is a complete chain of its own: SPheno runs in the folder of the worker
(`work/w<k>/spheno`, `work/spheno` for the first), where it leaves its log, `Messages.out` and the HiggsBounds files,
so the runs of SPheno go at the same time; with the stage `micromegas` each worker has its own micrOMEGAs project
(`<micrOMEGAs>/<Model>_w<k>`, set up and compiled when the worker starts, about as long as the first `hepmate
micromegas`, and reused by later runs), so the processes that micrOMEGAs compiles while it runs are never written by
two runs at once; with the EFT chain, a Matchete kernel and a smelli process (about 1.3 GB of memory together). The
workers live in `eft/w<k>` and `work/w<k>` of the result folder. Without the EFT chain the workers start at once. The first worker starts as
always (and saves the Matchete pieces); the others start 2 s apart, and a start that fails is tried again twice; if it
still fails the run goes on with the workers that did start (it says so). The screening of the smelli sectors is also
parallel. The workers run a little below the normal priority and the smelli process with one thread, so the machine
stays usable (smelli alone would use about 3 cores).

- `--jobs` is not part of the configuration: a run can be resumed with another number of workers.
- The rows of `points.jsonl` are written in the order in which the points finish; `index` is the position in the scan
  (a scan) or the order of completion (a profile). The tables are the same as with one worker.
- `HEPMATE_SPHENO_SHARED=1` in the environment makes SPheno run one at a time in the SPheno folder (behind a lock),
  if SPheno ever misbehaves when several copies run at the same time in different folders. The lock is between the
  workers of one run: do not start two runs at the same time with it.
- A profile with other free parameters (`--param`) starts the minimization of a node from the nearest nodes already
  done when it starts: with several workers the result depends on the order in which the nodes finish (the grid and
  the contours at the end do not, within the noise of the minimization). The best-fit minimization from the best
  node is sequential.
- `fit` with differential evolution: with `--jobs` above 1 the population is updated once per generation
  (`updating="deferred"` of scipy) instead of after every candidate (`"immediate"`, the default with one worker), and
  the candidates of a generation are evaluated N at a time. The rows of `history.jsonl` are numbered and written in
  the order of the candidates, so for a given seed the fit is the same with 2, 4 or 8 workers (only the time
  changes). `--jobs 1` keeps the immediate update; a fit
  with `--jobs 1` and one with `--jobs 4` follow different paths for the same seed (both are valid minimizations;
  according to scipy the immediate update can converge faster). `fit.json` and `best.json` record `jobs`
  and `updating`. If `--max-evals` falls inside a generation only the candidates up to it are evaluated; with
  `--max-time` no new candidate is started and the ones in flight are finished. Each generation waits for its
  slowest point, and fast failures (`no_spectrum`) leave workers idle, so the gain is below that of a scan with the
  same number of workers (not measured). Nelder-Mead is sequential and always uses one worker.
- Time: the total of a scan or a fit is the sum over the points (with `--jobs` the wall time is printed too, `seconds_wall`).
- Measured once (Scotogenic, 4 × 4 profile, laptop with 12 cores): 3 min 18 s with 4 workers against
  7 min 26 s with one (×2.25), of which about 1 min is the start-up. A fit of two parameters (40 evaluations,
  generations of 10): 2.7 min with 2 workers and 2.2 min with 4 after the screening, the same rows with both. With
  few parameters the generations are small, so 2 workers already take most of the gain. Not measured: long runs and
  the number of workers for which the memory or the thermal limit of a laptop show.

## Limits of this version

- MCMC and nested sampling are not planned: a fit is a χ² minimum and a profile gives the regions; a corner plot
  is a profile likelihood of the points that exist, not a posterior.
- The paper style was checked for missing glyphs with matplotlib 3.11 only; matplotlib must find its own
  `cmr10` font (it ships with it). Labels of the `labels:` block are written as they are.
- Starting the workers takes about as long as starting the first kernel (30–35 s with the Scotogenic model, all
  workers at the same time) and is printed per worker (`Worker k ready in N s`). The run pays it once, so `--jobs`
  does not help with a profile or a scan of a few minutes. In one measured run (a 4 × 4 profile) a start took
  2 min 45 s for two workers and the gain was lost; it did not happen again in a second run and its cause is not known.
- A Matchete kernel that dies while evaluating a point fails that point only: the next point starts a new kernel
  (from the saved pieces, about 20 s), at most three times per session. Why a kernel dies is in its log
  (`eft/.../matchete.log` of the run). The one case seen is a point
  where two heavy masses differ by one unit in the last place ($M_\eta = \sqrt{\mu_\eta^2}$ and $M_{N_1}$ on the diagonal of a log grid):
  `$RecursionLimit` in the numerical coefficients. Exactly equal masses run normally. This is a limitation of
  Matchete with (nearly) degenerate masses, which HEPmate does not work around: avoid such grids (e.g. give the two
  axes different numbers of nodes, `--param "M_N[1]=200:1000:log:9"`).
- The Matchete kernel waits for requests with a pause that grows from 0.02 to 0.25 s (an idle kernel used about 20 %
  of a core); the extra delay per point is at most 0.25 s.
- The Weinberg coefficient gives the neutrino masses at the matching scale, without running.
- `--stages smelli` needs the Matchete translation of the model (`docs/steps/matchete.md`); for other models use
  `--likelihood user`.
- Decay columns, list scans and the `points:` block of a fit were tried with the real programs (Scotogenic,
  SPheno 4.0.8, HiggsTools, Matchete and smelli): `BR(25->22,22)`, `BR(25->5,-5)` and `width(hh)`
  equal the DECAY block of the spectrum to the last digit; a list scan at `tev` with `--max-time`, `--resume` and the
  screening among its rows; a fit at `tev` whose `points:` block, pasted into a copy of the YAML, gives with
  `hepmate spheno --point` the same masses and BR(μ→eγ) as the best evaluation (largest relative difference 0).
  Not tried: labels in a branching ratio (`BR(hh->VWp,VWp^*)`, only PDG codes), three-body channels, `--jobs` with
  a list scan, `profile` with decay columns.
- Relations, conditions, variables of the run, SLHA columns, tuning, discrete values, grid nodes per axis, Sobol,
  the extension of a scan, the refinement, `--output` for any scan and `--jobs` without the EFT chain were tested
  with a fake SPheno and a fake micrOMEGAs, and with the real programs on the Scotogenic example: SPheno and micrOMEGAs in parallel gave the same rows as serial scans, and `--tune` solved λ1 for
  m_h = 125.1 GeV in 6 runs of SPheno per point. The gain in speed of parallel runs was not measured.
- The automatic tests use fake SPheno, Matchete and smelli executables; the per-sector smelli evaluation was checked
  with the real smelli 2.4.3. Try a small run (a 4 × 4 profile, a 10-point scan) on your model before a large one.
