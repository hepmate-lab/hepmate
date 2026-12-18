# MadGraph

Parton-level cross section with MadGraph5_aMC@NLO, from SARAH's UFO and an SPheno spectrum used as `param_card`.

> **Ask the assistant:** "Compute the LHC cross section of p p → η_R η⁺ at 13 TeV for `models/scoto.yaml`."\
> **It runs:** `hepmate all models/scoto.yaml --only sarah,spheno,madgraph --madgraph "p p > etr etp"`\
> **Results:** `results/<Model>/madgraph/<process>/summary.json` (the cross section and its error), with the process
> folder, the `param_card` and `mg5.log`

## Usage

```
python -m hepmate init .. --madgraph-src /path/MG5_aMC_v3_x_y        # copy in tools/MG5
python -m hepmate sarah model.yaml --run ufo
python -m hepmate madgraph model.yaml --process "p p > etr etp" \
       [--spc param_card.dat] [--ebeam 6500] [--nevents 10000] [--reference "1.273e-2+-2.2e-5"]
```

- Copies the UFO to `tools/MG5/models/<Model>`, uses the SPheno spectrum as `param_card` and launches the
  process at parton level (no shower, no detector) with the default `run_card` plus `ebeam`, `nevents` and
  whatever is given with `--set`.
- The process folder, the `param_card`, the script, `mg5.log` and `summary.json` stay in
  `results/<Model>/madgraph/<process>`.
- `--reference` compares with another cross section, in combined standard deviations (✓ if ≤ 3).
- The `param_card` is the spectrum without the blocks MadGraph cannot read: SPheno's `DECAY1L` blocks (one-loop
  decays), which MadGraph's parser takes as a second `DECAY` of the same particle ("decay (4,) is already
  define"), the HiggsBounds blocks `HiggsCouplingsBosons` and `HiggsCouplingsFermions` (`SPHENOINPUT 520 = 1`,
  written by the SPheno code of SARAH 4.15.5 also for models with one neutral scalar: their lines start with the
  value, so MadGraph reads "h Z Z" and "h Z γ" as the same entry, "higgscouplingsbosons (3, 25, 23) is already
  define"), and repeated `DECAY` blocks (the first one is kept; a warning only if the widths differ, since SPheno
  writes several zero-width `DECAY 0` blocks for states without a PDG code). The spectrum itself is not touched;
  what was left out is listed in the output and in `summary.json` (`param_card_fixes`).
- If MadGraph still rejects the `param_card` ("Current param_card is not valid") it would continue with the UFO's
  default values, so the step fails and reports no cross section, with the cause from the log.
- Warns if the spectrum was made without `SPHENOINPUT 78 = 1` (the default of `hepmate spheno --run`; without it
  the null blocks are missing and MadGraph takes the UFO defaults).
- `summary.json` is written also when the run fails (`ok: false`, the error lines and the log).
- Processes are compiled with `-std=legacy` (`global_flag`): gfortran ≥ 15 rejects at run time old MadGraph
  ≤ 3.5 formats (`Missing comma between descriptors (F3.1$)` in gensym).
- In `hepmate all` this step runs only with `--madgraph PROCESS`.
- Reference: on the Scotogenic benchmark (`examples/scotogenic.yaml`, m(η_R) = 202.5 GeV, m(η⁺) = 239.1 GeV),
  σ(pp → η_R η⁺) = 1.273·10⁻² ± 2.2·10⁻⁵ pb at 13 TeV with MadGraph 3.4.2. See [validation](../validation.md).
