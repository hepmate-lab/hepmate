# HiggsTools

Searches for new scalars (HiggsBounds) and the measurements of the 125 GeV Higgs boson (HiggsSignals), from the
HiggsBounds files that SPheno writes next to the spectrum. HiggsTools contains HiggsPredictions, HiggsBounds-6 and
HiggsSignals-3; it is a C++ library with a Python interface, which HEPmate runs in its own Python.

> **Ask the assistant:** "Is the base point of `models/scoto.yaml` allowed by the Higgs searches and the Higgs signal
> strengths?"\
> **It runs:** `hepmate all models/scoto.yaml --only sarah,spheno,higgstools`\
> **Results:** `results/<Model>/higgstools/summary.json` (`hb_allowed`, the most sensitive limit, `hs_delta_chi2`,
> the measurements that change most)

## Usage

```
python -m hepmate init .. --higgstools-src /path/higgstools-folder      # copies the datasets, records the Python
python -m hepmate spheno model.yaml --run                                # also writes results/<Model>/spheno/hb5/
python -m hepmate higgstools model.yaml                                  # results/<Model>/higgstools/
python -m hepmate higgstools model.yaml --point tev                      # after spheno --point tev
python -m hepmate higgstools model.yaml --mass-unc 0                     # no theoretical uncertainty on the masses
```

In `hepmate all` the stage `higgstools` runs after `spheno` at the base point, when HiggsTools is set up.

## Installing it

```
python -m hepmate get higgstools                    # asks the version (1.3 is the validated one), shows the plan
python -m hepmate get higgstools --version 1.3 --yes
```

`hepmate get higgstools` downloads the code and the two datasets from gitlab, compiles HiggsTools into a
virtual environment of its own in the folder of programs, and adds it to the work folder (see
[install](../install.md#the-physics-programs-hepmate-get)). It checks CMake ≥ 3.17, a C++ compiler and the Python
headers first. By hand:

HiggsTools is not on PyPI. It has three repositories on gitlab (`higgsbounds/higgstools`, the code;
`higgsbounds/hbdataset` and `higgsbounds/hsdataset`, the data). HEPmate was tried with HiggsTools v1.3, hbdataset
v1.7 and hsdataset v1.1. Building the Python package needs CMake ≥ 3.17, a C++ compiler (gcc ≥ 9) and the Python
headers (`python3.X-dev` on Debian/Ubuntu). One way, in a folder of your choice:

```
git clone --depth 1 --branch v1.3 https://gitlab.com/higgsbounds/higgstools.git
git clone --depth 1 --branch v1.7 https://gitlab.com/higgsbounds/hbdataset.git
git clone --depth 1 --branch v1.1 https://gitlab.com/higgsbounds/hsdataset.git
python3 -m venv venv && venv/bin/python -m pip install pandas ./higgstools      # about two minutes
python -m hepmate init <work folder> --higgstools-src .
```

`--higgstools-src` takes a folder with `hbdataset/` and `hsdataset/`; the datasets are copied to
`tools/HiggsTools/` (without their git history; their tags, from git or from the `VERSIONS` file that `hepmate get`
writes, go to `tools/HiggsTools/VERSIONS`). HiggsTools itself is
not copied: the Python of `venv/` inside that folder is recorded as `higgstools_python` in `workspace.yaml`
(`--higgstools-python` gives another one). `hepmate doctor` shows the version of HiggsTools and of the two datasets.

## Input

With `SPHENOINPUT 76 = 2`, which `hepmate spheno` sets by default (like `78 = 1`; an entry of the YAML or `--set`
overrides it), SPheno writes the HiggsBounds-5 data files (`effC.dat`, `MH_GammaTot.dat`, `BR_H_NP.dat`,
`BR_t.dat`, `MHplus_GammaTot.dat`, `BR_Hplus.dat`) in its working folder; `hepmate spheno` removes those of an earlier
run first and copies the new ones to `hb5/` next to the spectrum. The step reads them with HiggsTools'
`readHB5Datafiles`. The SLHA reader of HiggsTools needs the blocks `HiggsCouplingsBosons` and
`HiggsCouplingsFermions` (`SPHENOINPUT 520 = 1`), which older SARAH versions (4.15.1) write only for models with
several neutral scalars (the MadGraph step leaves them out of its `param_card`); the data files work for every
model.

The scalars passed are those that block MASS names `hh`, `hh_k`, then `Ah`, `Ah_k` (neutral) and `Hpm`, `Hpm_k`
(charged), in that order, which must be the number of scalars in the files (otherwise the step stops and says so).
Scalars with other names, such as the dark doublet η of the Scotogenic model, are not in the files: they enter only
through the decays of the Higgs bosons (`BR_H_NP.dat`).

## Conventions

- **Loop-induced couplings.** The hgg and hγγ effective couplings are SPheno's (they contain the loops of new
  particles, e.g. η⁺ in h → γγ). By default HiggsTools recomputes them from the tree-level couplings and would drop
  those loops; the step passes `calcggH = calcHgamgam = False`.
- **h → Zγ.** SPheno does not compute it and writes 0 in `effC.dat`; the step uses the SM value instead and says so
  in a line `ℹ` (the loops of new particles in h → Zγ are not included).
- **h → invisible.** SPheno writes 0 for the invisible decays in `BR_H_NP.dat` even when the spectrum has, e.g.,
  h → S S into the dark-matter candidate. The step takes BR(h → invisible) from the DECAY blocks of the spectrum
  (final states made only of light neutrinos and of new neutral states with zero width), passes it to HiggsTools so
  that the limits on invisible decays apply, and says so in a line `ℹ`; if HiggsTools does not give it back, a
  line says that too. Also at every point of `scan`, `fit` and `profile` with `--higgstools`.
- **Mass uncertainty.** The theoretical uncertainty of the masses of the neutral scalars passed to HiggsSignals is
  2 GeV (`--mass-unc`). HiggsSignals treats it as a window: within it, a shift of m_h costs nothing.
- **HiggsSignals reference.** $\Delta\chi^2 = \chi^2(\text{point}) - \chi^2(\text{SM})$, with an SM-like scalar at 125.09 GeV that has the same
  theoretical mass uncertainty as the point (`--mass-unc`; computed once per value, also in the sessions of `scan`,
  `fit` and `profile`), so that a wrong m_h counts beyond the window and a right one costs nothing against the SM.
  (A reference without the window would pay the Higgs-mass measurement of the dataset, 125.25 ± 0.17 GeV in HS
  dataset v1.1, χ² = 0.886 at 125.09 GeV, while a point inside the window does not: every such point would gain about
  0.89 against the SM.) If the installed HiggsTools cannot set the uncertainty of the reference, `notes` has
  `sm_reference_without_mass_unc`.
- **HiggsBounds.** `hb_allowed` is HiggsBounds' verdict at 95 % C.L. (no observed ratio above 1); per particle the
  most sensitive limit, with its observed and expected ratio, process, collider and reference.

## Output

`results/<Model>/higgstools/summary.json` (`higgstools_<NAME>/` with `--point NAME`, `higgstools_matchete/` with
`--matchete-point`): `hb_allowed`, `hb_max_obs_ratio`, `hb_selected`, `hb_applied_top`, `hs_chi2`, `hs_chi2_sm`,
`hs_delta_chi2`, `hs_n_observables`, `hs_top` (the measurements whose χ² changes most with respect to the SM,
named by their arXiv reference, else their cite key; the mass measurement, which has no reference in the dataset,
as `Higgs mass (ParticleDataGroup:2020ssz)`), the
inputs HiggsTools received (`inputs`: masses, widths, effective couplings), `notes`, `mass_unc`, `sm_mass` and the
versions of HiggsTools and of the datasets. `higgstools_input.json`, `higgstools_output.json` and `higgstools.log`
are kept next to it.

## Validation and what has been tried

With HiggsTools 1.3.0, hbdataset v1.7 and hsdataset v1.1 (Ubuntu 22.04, Python 3.10), the Scotogenic example and
SARAH 4.15.1 / SPheno 4.0.5, loading the datasets takes 0.5 s (310 HiggsBounds limits, 159 HiggsSignals observables,
0.14 GB) and one point about 4 ms. The two points of the example give:

| point | m_h (GeV) | hγγ, hgg | HiggsBounds | HiggsSignals Δχ² |
|---|---|---|---|---|
| `base` | 124.67 | 0.988, 1.000 | allowed (largest observed ratio 0.72, LHC8 VH → bb) | +0.83 |
| `tev` | 141.93 | 1.000, 1.000 | excluded (observed ratio 12.1, LHC13 [vbfH,H] → ZZ, 1804.01939) | +1080.3 |

In the example λ1 is an input and m_h is not tuned to 125 GeV, hence `tev` (where SPheno also warns
[`spheno.sm_inputs`](../known-limitations.md#spheno.sm_inputs): no CP-even scalar within 10 GeV of 125 GeV). At
`base` the Δχ² comes mostly from 2103.06956 (+0.69) and 1606.02266 (+0.17). With SARAH's default
`SPHENOINPUT 522 = 1`, `base` had hγγ, hgg = 1.033, 1.023 instead: SPheno's treatment of the b loop pushed both above
1 and hid the −1.2 % of the η⁺ loop in hγγ ([`spheno.hgg`](../known-limitations.md#spheno.hgg)).

The step was tested with the real programs on these points. Scans, fits and profiles can use HiggsTools at every
point (see [scans, fits and profiles](../scan-fit-plot.md#higgstools-at-every-point)): HiggsBounds as a veto,
HiggsSignals as a term of χ² that replaces smelli's `higgs` sector.
