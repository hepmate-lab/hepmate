# SPheno

`hepmate spheno` compiles the SPheno code that SARAH wrote for the model and runs it: the mass spectrum with loop
corrections, the decays, the low-energy observables of FlavorKit (LFV, quark flavor, g−2), and the files that
HiggsTools, micrOMEGAs and MadGraph read. HEPmate writes the input file from `parameters:`, sets the SPheno switches
that the later steps need, and checks the spectrum.

> **Ask the assistant:** "Compute the spectrum and the decays of `models/scoto.yaml` at the base point."\
> **It runs:** `hepmate all models/scoto.yaml --only sarah,spheno` (or `hepmate sarah models/scoto.yaml --run spheno`,
> then `hepmate spheno models/scoto.yaml --build --run`)\
> **Results:** `results/<Model>/spheno/summary.json` (masses, LFV observables, SPheno's warnings, the checks of the
> spectrum) and the SLHA spectrum `SPheno.spc.<Model>` next to it

## Usage

```
python -m hepmate sarah model.yaml --run check spheno       # SARAH writes the SPheno code
python -m hepmate spheno model.yaml --build --run \
       --set MINPAR.5=8e-11 --set SPHENOINPUT.50=0
python -m hepmate spheno model.yaml --run --point tev       # a named point of points: (results in spheno_tev/)
python -m hepmate spheno model.yaml --run --matchete-point  # the point of the EFT chain (matchete.point)
```

`--build` copies SARAH's code into the SPheno copy and runs `make Model=<Name>`; `--run` executes SPheno
and reads the spectrum. `--set BLOCK.i[.j]=value` edits the template `LesHouches.in.<Model>`.

The Fortran compiler is the one SPheno's `Makefile` names (`F90 = ...`). The archives of SPheno 4.0.5 and 4.0.8 on
hepforge say `F90 = ifort`; when that compiler is not on the computer and `gfortran` is, `--build` runs
`make Model=<Name> F90=gfortran` and says so (the `Makefile` is not edited). make runs with `LC_ALL=C`, so that its
messages, and the compiler's, can be read in the log whatever the language of the computer.

- The output shows the masses (hh and the new states with their PDG codes) and SPheno's warnings. `--run` also
  writes `summary.json` in the results folder (point, input and spectrum files, the masses as printed, the
  `FlavorKitLFV` observables, SPheno's warnings, any imposed mass splittings and, with vector-like quarks, the
  CKM check of the section below); `--json` prints it. The full
  SLHA spectrum is `SPheno.spc.<Model>` and can be read with `hepmate.slha`.
- `SPHENOINPUT.50=0` (real mixing matrices) and `SPHENOINPUT.77=1` (running light-quark masses) are needed
  by micrOMEGAs; without 77 = 1 the direct detection comes out about 4 % off. The `micromegas` step warns
  if the spectrum was made without them.
- **Heavy neutrinos.** With the low-energy observables on (`SPHENOINPUT 57 = 1`), SARAH's SPheno replaces
  the neutrino masses and mixing at the end by the one-loop ones, which exist only if the matching order is
  ≥ 0, otherwise they come out zero. When the neutrino block has heavy states, `hepmate spheno --run` makes a
  second run with `57 = 0` and copies from it the `Fv` masses and `UVMIX`/`IMUVMIX` into the main `.spc`
  (the second output stays as `SPheno.spc.<Model>_noLE`).
- `SPheno.m` is written whenever the model allows it, with or without a `sarah.spheno` block (`sarah.spheno: false`
  turns it off): `MINPAR`
  with the scalar couplings (quartics first), the tadpole parameter (deduced from the |H|² term of the field
  with a VEV), matrices as `LHInput[...]`, matching conditions to the SM and the decay list.
  `sarah.spheno.defaults` fills `DefaultInputValues`.
- The input file is SARAH's template with, in this order, the entries derived from `parameters:` (see
  [model format](../model-format.md#the-parameter-point-parameters)), `sarah.spheno.input` and `--set`; an
  entry of `sarah.spheno.input` that replaces a different value from `parameters:` is reported with ⚠.
- For a field that the generator split into generations for SARAH (see
  [model format](../model-format.md#several-generations-of-an-su2-multiplet-with-a-majorana-mass)), the inputs of
  the original couplings (YAML, `--set`, scans) are translated to those of the split ones.
- Every data line that HEPmate writes in the input file carries a comment: SARAH's SPheno reads vector blocks
  as `index value comment`, and a line without comment swallows the next one (and the next `Block` header).
- `--point NAME` works at a named point (the base point `parameters:` with the changes of `points.NAME`; see
  [model format](../model-format.md#named-points-points)); results go to `spheno_<NAME>/`. The `spheno_matchete`
  stage of `hepmate all` is SPheno at the point of the EFT chain (`matchete.point`); it only runs when that point
  is not `base` (otherwise it would repeat `spheno`); results go to `spheno_matchete/`.

Logs are `build_<Model>.log` and `run_<Model>.log`; check them the first time with a new model.

## Where SPheno runs

`hepmate spheno --run` runs SPheno in `results/<Model>/spheno/run/` (`spheno_<NAME>/run/` for a named point), where
SPheno leaves its input, spectrum, log, `Messages.out` and the HiggsBounds files; what the other steps read is then
copied one level up, as always. Scans, fits and profiles run it in the `work/` folder of the run. So different models
can run SPheno at the same time in one work folder without mixing their files. The program itself stays in
`tools/SPheno/`, and only one compilation runs there at a time: a second `--build` says that it is waiting and starts
when the first one ends (not on Windows outside WSL, which has no such lock).

Two runs of the same model at the same point still write to the same folder of `results/`: do not start them together.
Nor two scans of the same model with the stage `micromegas`, which share the micrOMEGAs project of the model.
`HEPMATE_SPHENO_SHARED=1` in the environment runs SPheno in `tools/SPheno/`, as HEPmate did before 25 December 2026,
if SPheno ever misbehaves in another folder.

## Low-scale input (MODSEL)

SARAH's input template has `MODSEL 1 = 1` (high-scale input). HEPmate models are defined at the low scale, so
`hepmate spheno --run` sets `MODSEL 1 = 0` unless the YAML sets `MODSEL` itself
(`sarah.spheno.input: {MODSEL: {1: 1}}`) or you pass `--set MODSEL.1=1`.

In practice the value should not matter for HEPmate models, whose `SPheno.m` has only low-scale boundary
conditions: with the Scotogenic example `MODSEL 1 = 0` and `1` give identical spectra (SARAH 4.15.1,
SPheno 4.0.5); other models have not been checked. The output always says `1 1 # GUT scale input`, whatever the
input says: ignore that line.

## Complex couplings (MODSEL 5)

SARAH's SPheno reads the imaginary parts (`IM...IN` blocks, e.g. `IMYNIN`) only with CP violation switched on,
`MODSEL 5 = 2`; otherwise it writes "CP violation is switched off" and "Ignoring block IM..." in `Messages.out`
and silently uses real couplings. `hepmate spheno --run` therefore sets `MODSEL 5 = 2` when an `IM...IN` block
has a non-zero entry, unless `MODSEL 5` is given in the YAML or with `--set`, and prints a warning if SPheno
still reports an ignored block.

## Loop-corrected masses (SPHENOINPUT 55)

`hepmate spheno --run` sets `SPHENOINPUT 55 = 1`: SPheno computes the masses with their loop corrections (one loop,
and two loops for the Higgs). SARAH's template for low-scale models has 55 = 0, which gives the tree-level masses.
An entry for 55 in `sarah.spheno.input` or `--set SPHENOINPUT.55=0` overrides it.

In a model whose VEVs break a global symmetry (a Majoron, an axion) `hepmate spheno` also sets `SPHENOINPUT 7 = 1`:
SPheno's two-loop corrections to the Higgs masses give the Goldstone a mass ([`spheno.majoron`](../known-limitations.md#spheno.majoron)).

## Checks of the spectrum

After the run, three [known limitations](../known-limitations.md) are looked for in the spectrum and, when found, go
to `summary.json` (`limitations`) with the states and masses: a Goldstone boson of a global symmetry with a mass
from SPheno's loops (`spheno.majoron`), a new boson lighter than the B meson, which makes the flavor
observables of FlavorKit unreliable (`spheno.light_states`), and a spectrum that does not reproduce the SM inputs
(`spheno.sm_inputs`: m_t, m_b and m_τ rebuilt from the Yukawas and the VEVs, m_W from g2 and the VEVs, a CP-even
scalar near 125 GeV), the sign of an error in the matching of the generated code. A scan checks every point and
counts them.

## Zero blocks for MadGraph (SPHENOINPUT 78)

`hepmate spheno --run` also sets `SPHENOINPUT 78 = 1`, so that SPheno writes the blocks whose entries are all
zero. MadGraph needs them: a parameter missing from the `param_card` takes the UFO's default value, which need
not be zero. The masses and the other outputs do not change. An entry for 78 in `sarah.spheno.input` or
`--set SPHENOINPUT.78=0` overrides it.

## HiggsBounds files (SPHENOINPUT 76)

`hepmate spheno --run` also sets `SPHENOINPUT 76 = 2`: SPheno writes the HiggsBounds-5 data files (`effC.dat`,
`MH_GammaTot.dat`, `BR_H_NP.dat`, ...) in its working folder. Those of an earlier run are removed before SPheno
starts, and the new ones are copied to `hb5/` next to the spectrum, where the [higgstools](higgstools.md) step reads
them. Nothing else in the spectrum changes. An entry for 76 in `sarah.spheno.input` or `--set SPHENOINPUT.76=0`
overrides it.

## Masses in the loop-induced couplings (SPHENOINPUT 522)

`hepmate spheno --run` also sets `SPHENOINPUT 522 = 0`: in the loop-induced couplings of the Higgs bosons (h → gg
and h → γγ, and the effective couplings hgg and hγγ that the [higgstools](higgstools.md) step reads from `effC.dat`)
the masses in the loops are the running ones that come from the same Yukawa and gauge couplings as the vertices.
SARAH's default (522 = 1, `PoleMassesInLoops`) puts the input masses in the loops, m_b(m_b) for the b quark, with
the couplings at the Higgs mass, and the effective hgg came out about 2 % above 1 with SM couplings
([`spheno.hgg`](../known-limitations.md#spheno.hgg)). With 522 = 0 the Scotogenic example gives hgg = 1, and
hγγ = 0.988 from the η⁺ loop (1 without the couplings of η to the Higgs). SPheno's widths of h → gg and h → γγ change
with it. An entry for 522 in `sarah.spheno.input` (then `check` and `status` show `spheno.hgg`) or
`--set SPHENOINPUT.522=1` overrides it.

## Imposed mass splittings (`sarah.spheno.mass_splittings`)

The splitting between the members of a heavy SU(2) multiplet is a cancellation between loop corrections of tens
of GeV, below SPheno's numerical precision (`SPHENOINPUT 34 = 1e-4`): for a fermion triplet with Y = 0 and
M = 1 TeV, SPheno gives m(Σ±) − m(Σ⁰) = 69 MeV instead of about 165 MeV. For dark matter, where the splitting
matters, it can be imposed on the spectrum that micrOMEGAs and MadGraph read:

```yaml
sarah:
  spheno:
    mass_splittings:
      - {state: 9000001, ref: 1012, delta: 0.165}    # GeV; PDG codes or labels of block MASS
```

`m(state) = |m(ref)| + delta`, with the sign of the mass of `state` kept. `hepmate spheno --run` and the scans
apply it after SPheno (and after the second run for heavy neutrinos) and print the change. The value of
`delta` is the user's choice (literature or own calculation); HEPmate does not compute it.

## The CKM matrix with vector-like quarks

Where the SM quarks mix with vector-like quarks, SPheno can reproduce the input quark masses in block `MASS` while
its mixing matrices give a CKM matrix far from the observed one. Seen in DarkBS (SPheno 4.0.5) at
M_Z′ = 4 TeV, g_X = 0.05, where the quark doublets mix almost maximally with the vector-like doublet: |V_ud| = 0.446,
|V_us| = 0.895, and the state labeled u is 79 % vector-like (see [Z'-explorer](zprime.md)). Such a point does not
describe the observed quarks. HEPmate does not correct it: it **warns**.

After every run of SPheno (`hepmate spheno --run`, the `spheno` stages of `hepmate all`, and every point of `scan`,
`fit` and `profile`), when the spectrum has more than three up or three down quarks (UULMIX or UDLMIX larger than
3 × 3), HEPmate (`hepmate/ckm.py`):

- computes the charged current of the doublets, $V = \sum_k Z_{UL}[:, u_k]\, Z_{DL}[:, d_k]^*$, summed over the SU(2)_L
  doublets k (each generation of each doublet field; `IMUULMIX`/`IMUDLMIX` included when present). The columns of
  UULMIX and UDLMIX are SARAH's gauge basis: the left states of the Dirac blocks `Fu` and `Fd` in the order of
  `DEFINITION[EWSB][MatterSector]`, each with its generations in turn, which HEPmate wrote from the YAML. A
  vector-like singlet, or a doublet whose other member is not a down-type quark (Y = 7/6), has no partner and does
  not enter;
- takes the 3 × 3 block of the three lightest up and down states (SARAH orders the states by mass);
- compares |V_ij| with the CKM matrix that SPheno itself uses: block `VCKMIN` (Wolfenstein parameters) of the
  spectrum or of the input when present, else SPheno's defaults (`src/StandardModel.f90` of SPheno 4.0.5, the same
  in 4.0.8: λ = 0.22535, A = 0.811, ρ = 0.131, η = 0.345). SPheno writes no CKM matrix in the spectrum of a SARAH model;
- flags the point when some |V_ij| differs from that reference by **more than 20 %**, for the elements with
  $|V_{ij}| > 0.01$ in the reference (V_ub and V_td are left out: too small for one relative tolerance).

`hepmate spheno --run` prints one ⚠ line with the two elements that differ most (e.g. `|V_us| = 0.895 (SM 0.225)`)
and writes `ckm` in `summary.json` (status `ok`/`off`, the 3 × 3 moduli, the reference and its source), which the
HEPmate assistant gets in its summary of the run. When the
gauge basis of the YAML does not match the size of UULMIX and UDLMIX (a SARAH model not written by HEPmate), the
check is skipped with an ℹ line. Scans, fits and profiles print one line at the end with the number of points (or
nodes) whose CKM matrix is far from the SM; each such row has `ckm_off` (the largest relative deviation) in its
`info`. Nothing is vetoed and no column is added. Fixing the Yukawas so that masses and mixings are reproduced by
construction is left for a later version (see the [roadmap](../roadmap.md)).

The check was tested with the blocks of the real DarkBS point above and with fake spectra; it has not yet run in a
real scan.

