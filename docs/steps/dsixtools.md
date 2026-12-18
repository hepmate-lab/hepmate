# DsixTools

SMEFT and LEFT running with DsixTools (Mathematica version): Matchete's coefficients run from the matching scale to
the electroweak scale, matched onto the low-energy EFT (LEFT) and run down to a low scale. It gives the neutrino
masses and BR(μ→eγ) after the running, and it is the default runner of the flavio predictions.

> **Ask the assistant:** "Run the SMEFT coefficients of `models/scoto.yaml` down to 2 GeV with DsixTools."\
> **It runs:** `hepmate all models/scoto.yaml --only matchete,dsixtools`\
> **Results:** `results/<Model>/dsixtools/summary.json` (neutrino masses, BR(μ→eγ) from the LEFT dipole), with
> DsixTools' input and output files

## Usage

```
python -m hepmate init .. --dsixtools-src ~/.Mathematica/Applications/DsixTools
python -m hepmate dsixtools model.yaml
```

Takes the Wilson coefficients of `matchete` (`results/<Model>/matchete/summary.json`), writes them in
DsixTools' SLHA input format (`WCsInput-SMEFT.dat`, Warsaw basis, including the Weinberg operator in
`WCLLHH`) and runs `RunDsixTools`: SMEFT running from the matching scale to the electroweak scale, matching
onto the LEFT, and LEFT running down to a low scale.

DsixTools solves the RGEs with NDSolve (`RGEsMethod` 1 in `Options.dat`): its evolution-matrix method (3) gave
coefficients of order 10²⁰ in the runs tried with DsixTools 2.1 ([`dsixtools.evolution_matrix`](../known-limitations.md#dsixtools.evolution_matrix)). The input is
written exactly Hermitian and symmetric, every entry the mean of those the symmetries make equal to it: DsixTools 2.1
"fixes" any departure, even an imaginary part of 10⁻²⁸ where an entry must be real, and that fix rescales C_ll, C_qq,
C_uu, C_dd and C_ee ([`dsixtools.input_fix`](../known-limitations.md#dsixtools.input_fix)). If DsixTools still reports
a fix of one of those operators, the step warns and records it in `summary.json` (`limitations`). The step also warns
when C_Hl1 differs from C_Hl3, which DsixTools 2.1 mixes up in the matching onto the LEFT
([`dsixtools.chl1_matching`](../known-limitations.md#dsixtools.chl1_matching); fixed in DsixTools 2.1.1, the version
`hepmate get` proposes).

Options: `--uv-scale`, `--ew-scale` (91.1876), `--low-scale` (2 GeV), `--sm-input` (default the
`SMInput.dat` of DsixTools), `--only-input` (write the files only). Output in `results/<Model>/dsixtools/`:
inputs, `Output_SMEFTrunner.dat`, `Output_EWmatcher.dat`, `Output_LEFTrunner.dat`, `dsixtools.log`,
`summary.json`.

It gives the neutrino masses m_ν = −C_llHH v² before and after the running, and BR(μ→eγ) from the LEFT
dipole L_eγ (JMS convention). Matchete and DsixTools use the same Warsaw basis, with coefficients in GeV⁻²; DsixTools takes the
coefficient arrays as given (all entries related by hermiticity or symmetry must be written), and HEPmate writes
every non-zero entry Matchete gives. (The WCxf file of `flavio`/`smelli` uses another convention: see
[flavio](flavio.md).)
DsixTools is also the runner of the EFT chain of `hepmate flavio` and of scans, fits and profiles with the stage
`eft` (see [flavio](flavio.md)): there it runs in a kernel kept open and hands the LEFT to flavio as
a WCxf file written with full precision. That path does not read the SLHA files of this step, and it should not: in
DsixTools 2.1 the block `WCeeVLR` of `Output_EWmatcher.dat` and `Output_LEFTrunner.dat` is not usable (its writer uses
the index list of a general 3×3×3×3 array, its comments say `neelr`, and its rows show values of other operators, such
as those of `WCNUVLR`, at lepton-flavour-violating positions, as seen on a point of the Zee-Babu model). This step
only reads the dipole `WCEGAMMA` and the Weinberg operator ([`dsixtools.eevlr_slha`](../known-limitations.md#dsixtools.eevlr_slha)).

Running the SMEFT between 5 TeV and M_Z lowers the neutrino mass by 9 % and the BR by 13 % in the Scotogenic
example. See [validation](../validation.md).
