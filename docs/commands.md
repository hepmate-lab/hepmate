# Command reference

Generated from `--help` by `docs/generate_reference.py`; do not edit by hand.
Every command also accepts `--lang {en,es,de,fr,it,ja,zh}` (see [index](index.md)).

Commands by kind:

- The model: [`check`](#hepmate-check), [`potential`](#hepmate-potential), [`rge`](#hepmate-rge), [`compare`](#hepmate-compare)
- The programs of the chain: [`sarah`](#hepmate-sarah), [`spheno`](#hepmate-spheno), [`micromegas`](#hepmate-micromegas), [`madgraph`](#hepmate-madgraph), [`higgstools`](#hepmate-higgstools), [`zprime`](#hepmate-zprime), [`matchete`](#hepmate-matchete), [`dsixtools`](#hepmate-dsixtools), [`flavio`](#hepmate-flavio), [`smelli`](#hepmate-smelli), [`sym2int`](#hepmate-sym2int)
- The whole chain: [`all`](#hepmate-all), [`status`](#hepmate-status), [`cite`](#hepmate-cite)
- Parameter space: [`scan`](#hepmate-scan), [`fit`](#hepmate-fit), [`profile`](#hepmate-profile), [`plot`](#hepmate-plot)
- Calculations: [`calc`](#hepmate-calc)
- The assistant: [`chat`](#hepmate-chat), [`ui`](#hepmate-ui), [`aptitude`](#hepmate-aptitude)
- The work folder and the programs: [`init`](#hepmate-init), [`doctor`](#hepmate-doctor), [`selftest`](#hepmate-selftest), [`get`](#hepmate-get), [`clean`](#hepmate-clean), [`reset`](#hepmate-reset), [`migrate`](#hepmate-migrate)
- Installation: [`install`](#hepmate-install), [`update`](#hepmate-update), [`uninstall`](#hepmate-uninstall)

## The model

<a id="hepmate-check"></a>

### `hepmate [check] MODEL.yaml (checks)`

```
usage: hepmate [check] [-h] [--lang LANG] [--max-dim MAX_DIM] [--json] [--out OUT]
                       [--workspace WORKSPACE] [--set COUPLING=value] [--threshold THRESHOLD]
                       [--loops LOOPS] [--no-extras] [--only ONLY] [--skip SKIP] [--tex TEX]
                       [--paper PAPER] [--pdf]
                       spec

Consistency checks of a model: hepmate [check] MODEL.yaml.

Subcommands (hepmate COMMAND --help for each):
  the model: check, potential, rge, compare
  the programs of the chain: sarah, spheno, micromegas, madgraph, higgstools, zprime,
      matchete, dsixtools, flavio, smelli, sym2int
  the whole chain: all, status, cite
  parameter space: scan, fit, profile, plot
  calculations: calc
  the assistant: chat, ui, aptitude
  the work folder and the programs: init, doctor, selftest, get, clean, reset, migrate
  installation: install, update, uninstall
hepmate --version (or -v): the version and where this HEPmate comes from

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --lang LANG           interface language: en, es, de, fr, it, ja, zh (def.: HEPMATE_LANG,
                        'language:' in workspace.yaml, or en)
  --max-dim MAX_DIM     maximum operator dimension (def. 4)
  --json                JSON output (for agents)
  --out OUT             write the report to this file
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --set COUPLING=value  numerical values for the potential and the running (in addition to
                        'values:' of the YAML)
  --threshold THRESHOLD
                        scale of the new fields for the running (GeV)
  --loops LOOPS         maximum order of the neutrino-mass search
  --no-extras           only the basic checks
  --only ONLY           only these analyses (comma-separated): symmetries, LB, neutrinos,
                        potential, rho, discrete, rge
  --skip SKIP           all analyses except these (comma-separated)
  --tex TEX             also write a LaTeX report to this file
  --paper PAPER         write a short LaTeX report for a paper (field table without Q, SU(2)_L
                        components and Yukawa + potential Lagrangian) to this file
  --pdf                 compile the LaTeX reports with pdflatex
```

<a id="hepmate-potential"></a>

### `hepmate potential`

```
usage: hepmate potential [-h] [--set COUPLING=value] [--json] spec

Bounded-from-below potential and perturbative unitarity

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --set COUPLING=value  numerical value of a coupling, e.g. lambda3=-0.5 (repeatable; in addition
                        to 'values:' of the YAML)
  --json                JSON output (for agents)
```

<a id="hepmate-rge"></a>

### `hepmate rge`

```
usage: hepmate rge [-h] [--threshold THRESHOLD] [--set g=value] [--json] spec

One-loop gauge running

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --threshold THRESHOLD
                        scale of the new fields (GeV)
  --set g=value         value at M_Z of extra gauge couplings, e.g. gX=1
  --json                JSON output (for agents)
```

<a id="hepmate-compare"></a>

### `hepmate compare`

```
usage: hepmate compare [-h] [--all] [--flag NAME[=False]] [--spec SPEC] [--json]
                       generated reference

Compares two SARAH model folders (e.g. generated and reference)

positional arguments:
  generated            generated model folder (Models/<Name>)
  reference            reference model folder

options:
  -h, --help           show this help message and exit
  --all                also show the informative differences
  --flag NAME[=False]  variable of the reference files, e.g. --flag selfdual (If[selfdual, ...])
  --spec SPEC          model YAML: also compares the explicit SU(2) contractions numerically
  --json               JSON output (for agents)
```

## The programs of the chain

<a id="hepmate-sarah"></a>

### `hepmate sarah`

```
usage: hepmate sarah [-h] [--out OUT] [--sarah-dir SARAH_DIR] [--run STAGE [STAGE ...]]
                     [--wolframscript WOLFRAMSCRIPT] [--workspace WORKSPACE] [--force] [--strict]
                     [--timeout TIMEOUT] [--yes]
                     spec

Generates the SARAH files and, optionally, runs them

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --out OUT             folder for logs and script (def.: results/<Model>/sarah in the work
                        folder, or sarah_out)
  --sarah-dir SARAH_DIR
                        SARAH folder (def.: the copy in the work folder)
  --run STAGE [STAGE ...]
                        run SARAH: check, validate, spheno, ufo, calchep
  --wolframscript WOLFRAMSCRIPT
                        path to wolframscript (def.: the one in workspace.yaml)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --force               overwrite a model folder not created by hepmate (it is first copied to
                        <name>.backup-<date>)
  --strict              do not generate if any term allowed by the symmetries is missing
  --timeout TIMEOUT     stop SARAH after this many seconds (def.: 3600; 0 = no limit)
  --yes                 answer yes to the questions (CalcHEP files for a model without a dark-
                        matter candidate)
```

<a id="hepmate-spheno"></a>

### `hepmate spheno`

```
usage: hepmate spheno [-h] [--spheno-dir SPHENO_DIR] [--sarah-dir SARAH_DIR] [--build] [--run]
                      [--set BLOCK.i[.j]=value] [--input INPUT] [--point NAME] [--matchete-point]
                      [--make MAKE] [--workspace WORKSPACE] [--force]
                      spec

Compiles and runs the SPheno module generated by SARAH

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --spheno-dir SPHENO_DIR
                        SPheno folder (def.: the copy in the work folder)
  --sarah-dir SARAH_DIR
                        SARAH folder (def.: the copy in the work folder)
  --build               copy the SARAH code and compile (make)
  --run                 run SPheno
  --set BLOCK.i[.j]=value
                        change an entry of the template, e.g. MINPAR.5=8e-11 or SPHENOINPUT.50=0
  --input INPUT         use this input file instead of SARAH's template
  --point NAME          work at this named point of the points: block (def.: the base point,
                        parameters:); results in spheno_<NAME>/
  --matchete-point, --eft-point
                        use the point of the EFT chain (matchete.point = NAME); results in
                        spheno_matchete/
  --make MAKE           the make program (def.: make)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --force               overwrite <SPheno>/<Model> even if hepmate did not create it (with a
                        backup)
```

<a id="hepmate-micromegas"></a>

### `hepmate micromegas`

```
usage: hepmate micromegas [-h] [--spc SPC] [--point NAME] [--matchete-point] [--driver DRIVER]
                          [--reference REFERENCE] [--micromegas-dir MICROMEGAS_DIR]
                          [--sarah-dir SARAH_DIR] [--make MAKE] [--workspace WORKSPACE] [--force]
                          spec

Relic density and direct detection with micrOMEGAs, from SARAH's CalcHEP output and an SPheno
spectrum

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --spc SPC             SLHA spectrum (def.: the latest from 'hepmate spheno --run')
  --point NAME          use the SPheno run at this named point (spheno_<NAME>/); results in
                        micromegas_<NAME>/
  --matchete-point      use the SPheno run at the point of the EFT chain (spheno_matchete/)
  --driver DRIVER       SARAH program to use (def.: CalcOmega_with_DDetection_MOv<version>.cpp)
  --reference REFERENCE
                        micrOMEGAs output to compare with (e.g. an output.dat of yours)
  --micromegas-dir MICROMEGAS_DIR
                        micrOMEGAs folder (def.: the copy in the work folder)
  --sarah-dir SARAH_DIR
                        SARAH folder (def.: the copy in the work folder)
  --make MAKE           the make program (def.: make)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --force               replace <micrOMEGAs>/<Model> even if hepmate did not create it (it is
                        renamed, not deleted)
```

<a id="hepmate-madgraph"></a>

### `hepmate madgraph`

```
usage: hepmate madgraph [-h] --process PROCESS [--spc SPC] [--ebeam EBEAM] [--nevents NEVENTS]
                        [--set 'parameter value'] [--reference REFERENCE] [--name NAME]
                        [--madgraph-dir MADGRAPH_DIR] [--sarah-dir SARAH_DIR]
                        [--workspace WORKSPACE]
                        spec

Parton-level cross section with MadGraph, from SARAH's UFO and an SPheno spectrum as param_card

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --process PROCESS     MadGraph process, e.g. "p p > etr etp"
  --spc SPC             spectrum/param_card (def.: the latest from 'hepmate spheno --run')
  --ebeam EBEAM         energy of each beam in GeV (def. 6500)
  --nevents NEVENTS     number of events (def. 10000)
  --set 'parameter value'
                        another 'set' line for the cards, e.g. --set 'ptj 20'
  --reference REFERENCE
                        reference cross section: 'value+-error' (pb) or a MadGraph banner
  --name NAME           name of the process folder (def.: derived from the process)
  --madgraph-dir MADGRAPH_DIR
                        MadGraph folder (def.: the copy in the work folder)
  --sarah-dir SARAH_DIR
                        SARAH folder (def.: the copy in the work folder)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-higgstools"></a>

### `hepmate higgstools`

```
usage: hepmate higgstools [-h] [--point NAME] [--matchete-point] [--mass-unc GeV] [--top TOP]
                          [--python PYTHON] [--timeout TIMEOUT] [--workspace WORKSPACE]
                          spec

Searches for scalars (HiggsBounds) and measurements of the 125 GeV Higgs (HiggsSignals) with
HiggsTools, from the HiggsBounds files that 'hepmate spheno --run' keeps next to the spectrum

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --point NAME          use the SPheno run at this named point (spheno_<NAME>/); results in
                        higgstools_<NAME>/
  --matchete-point      use the SPheno run at the point of the EFT chain (spheno_matchete/)
  --mass-unc GeV        theoretical uncertainty of the masses of the neutral scalars for
                        HiggsSignals (def. 2 GeV)
  --top TOP             number of measurements shown (def. 8)
  --python PYTHON       python with HiggsTools (def.: the one in workspace.yaml)
  --timeout TIMEOUT     maximum seconds (def. 600)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-zprime"></a>

### `hepmate zprime`

```
usage: hepmate zprime [-h] [--point NAME] [--matchete-point] [--pdg PDG] [--timeout TIMEOUT]
                      [--workspace WORKSPACE]
                      spec

LHC searches for a Z' (jj, bb, tt, ee, μμ, ττ, WW, Zh) with Z'-explorer, from the mass and the
decays of the Z' in the spectrum of 'hepmate spheno --run'

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --point NAME          use the SPheno run at this named point (spheno_<NAME>/); results in
                        zprime_<NAME>/
  --matchete-point      use the SPheno run at the point of the EFT chain (spheno_matchete/)
  --pdg PDG             PDG code of the Z' (def.: the state block MASS calls VZp, else 32)
  --timeout TIMEOUT     maximum seconds (def. 300)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-matchete"></a>

### `hepmate matchete`

```
usage: hepmate matchete [-h] [--order {5,6}] [--loop {0,1}] [--scale SCALE] [--point NAME]
                        [--points NAME,NAME,...] [--recycle-after N] [--only-model]
                        [--max-memory GB] [--restart] [--whole] [--matchete-dir MATCHETE_DIR]
                        [--wolframscript WOLFRAMSCRIPT] [--workspace WORKSPACE]
                        spec

One-loop matching onto the SMEFT (Warsaw basis) with Matchete: writes the model file, integrates
out the new fields and evaluates the Wilson coefficients at the 'matchete:' point of the YAML

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --order {5,6}         maximum operator dimension (5: Weinberg only, much faster; def. 6)
  --loop {0,1}          loop order (def. 1)
  --scale SCALE         matching scale in GeV (def.: matchete.scale or the lightest heavy mass)
  --point NAME          named point of the points: block (def.: matchete.point of the YAML, else
                        the base point); results in matchete_<NAME>/, which the later steps do not
                        read
  --points NAME,NAME,...
                        evaluate several named points of the points: block in one Mathematica
                        session (the matching is done once); results in matchete_<NAME>/ for each,
                        shared work in matchete_session/
  --recycle-after N     with --points: restart the Mathematica kernel after N points (def.: never)
  --only-model          only write the Matchete model file
  --max-memory GB       maximum kernel memory; when exceeded it stops cleanly (def.: 70% of the
                        RAM)
  --restart             do not reuse the traces already computed (by default it resumes where it
                        left off)
  --whole               one-loop matching with Matchete's Match in one piece instead of trace by
                        trace (no resuming; used anyway when the trace-by-trace matching fails)
  --matchete-dir MATCHETE_DIR
                        Matchete folder (def.: the copy in the work folder)
  --wolframscript WOLFRAMSCRIPT
                        path to wolframscript (def.: the one in workspace.yaml)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-dsixtools"></a>

### `hepmate dsixtools`

```
usage: hepmate dsixtools [-h] [--uv-scale UV_SCALE] [--ew-scale EW_SCALE] [--low-scale LOW_SCALE]
                         [--sm-input SM_INPUT] [--dsixtools-dir DSIXTOOLS_DIR] [--only-input]
                         [--wolframscript WOLFRAMSCRIPT] [--workspace WORKSPACE]
                         spec

Runs the SMEFT Wilson coefficients (computed by 'matchete') with DsixTools: SMEFT RGEs down to the
electroweak scale, matching to the LEFT and LEFT RGEs; gives m_ν and BR(μ→eγ)

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --uv-scale UV_SCALE   input scale of the coefficients in GeV (def.: the matching scale)
  --ew-scale EW_SCALE   electroweak scale in GeV (def. 91.1876)
  --low-scale LOW_SCALE
                        low LEFT scale in GeV (def. 2)
  --sm-input SM_INPUT   DsixTools SMInput.dat file (def.: the one in the DsixTools copy)
  --dsixtools-dir DSIXTOOLS_DIR
                        DsixTools folder (def.: the copy in the work folder)
  --only-input          only write the DsixTools input files
  --wolframscript WOLFRAMSCRIPT
                        path to wolframscript (def.: the one in workspace.yaml)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-flavio"></a>

### `hepmate flavio`

```
usage: hepmate flavio [-h] [--obs OBSERVABLE] [--runner {dsixtools,wilson}] [--low-scale GeV]
                      [--scale SCALE] [--points NAME,NAME,...] [--recycle-after N]
                      [--python PYTHON] [--workspace WORKSPACE]
                      spec

Flavor observables with flavio from the SMEFT Wilson coefficients (computed by 'matchete'):
DsixTools runs the SMEFT, matches onto the LEFT and runs it to the scale of each observable, and
flavio computes the observables (with --runner wilson, flavio's library wilson does the running
and the matching)

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --obs OBSERVABLE      flavio observable, e.g. 'BR(mu->egamma)' (repeatable; def.: muon and tau
                        LFV)
  --runner {dsixtools,wilson}
                        what runs the coefficients down to the observables: dsixtools (def.) or
                        wilson
  --low-scale GeV       with DsixTools: the scale of the LEFT given to flavio for every observable
                        (def.: 1 GeV for muon observables, 1.8 GeV for tau ones, 2 GeV for the
                        others, flavio's own scales)
  --scale SCALE         scale of the coefficients in GeV (def.: the matching scale)
  --points NAME,NAME,...
                        points of the YAML, in one Python process (after 'hepmate matchete
                        --points')
  --recycle-after N     with --points: restart the Python process after N points (def.: never)
  --python PYTHON       python with flavio and wilson (def.: the one in workspace.yaml or python3)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-smelli"></a>

### `hepmate smelli`

```
usage: hepmate smelli [-h] [--include SECTOR] [--exclude SECTOR] [--fix-ckm] [--top TOP]
                      [--min-pull MIN_PULL] [--scale SCALE] [--python PYTHON] [--timeout TIMEOUT]
                      [--points NAME,NAME,...] [--recycle-after N] [--workspace WORKSPACE]
                      spec

Global likelihood of the flavor and electroweak data versus the SM (smelli) for the SMEFT Wilson
coefficients computed by 'matchete'. It may take several minutes

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --include SECTOR      only these smelli sectors, e.g. lfv, ewpt, lept (repeatable)
  --exclude SECTOR      exclude these sectors (repeatable)
  --fix-ckm             fix the CKM to the SM values (faster, less consistent)
  --top TOP             number of observables shown (def. 15)
  --min-pull MIN_PULL   show only observables with |pull SM| above this
  --scale SCALE         scale of the coefficients in GeV (def.: the matching scale)
  --python PYTHON       python with smelli, flavio and wilson (def.: the one in workspace.yaml or
                        python3)
  --timeout TIMEOUT     maximum seconds (def. 7200)
  --points NAME,NAME,...
                        points of the YAML, in one Python process (after 'hepmate matchete
                        --points')
  --recycle-after N     with --points: restart the Python process after N points (def.: never)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-sym2int"></a>

### `hepmate sym2int`

```
usage: hepmate sym2int [-h] [--max-dim MAX_DIM] [--timeout TIMEOUT]
                       [--wolframscript WOLFRAMSCRIPT] [--workspace WORKSPACE]
                       spec

The operators allowed by the symmetries of the model, with Sym2Int (and GroupMath): up to
dimension 4 compared with those of the checks, with the allowed terms the Lagrangian lacks; with
--max-dim above 4, also the list of the operators of higher dimension. Also the number of
parameters of each operator, flavor included

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --max-dim MAX_DIM     list the operators up to this dimension (def. 4); the comparison with the
                        checks is always up to dimension 4
  --timeout TIMEOUT     maximum seconds (def. 300)
  --wolframscript WOLFRAMSCRIPT
                        path to wolframscript (def.: the one in workspace.yaml)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

## The whole chain

<a id="hepmate-all"></a>

### `hepmate all`

```
usage: hepmate all [-h] [--only ONLY] [--skip SKIP] [--keep-going] [--restart] [--smelli]
                   [--madgraph PROCESS] [--pdf] [--workspace WORKSPACE] [--json]
                   spec

The whole chain for one model, in dependency order: quick selftest, checks, reports, SARAH,
SPheno, micrOMEGAs, HiggsTools, Z'-explorer, [MadGraph], Matchete, DsixTools, flavio and [smelli].
Steps already done with the same inputs are reused. Steps: selftest, check, report, sarah, spheno,
spheno_matchete, micromegas, higgstools, zprime, madgraph, matchete, dsixtools, flavio, smelli

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --only ONLY           only these steps (comma-separated)
  --skip SKIP           all steps except these (comma-separated)
  --keep-going          keep going after a failure (steps that depend on it are skipped)
  --restart             redo the steps even if already done with the same inputs
  --smelli              include the smelli step (takes minutes)
  --madgraph PROCESS    include MadGraph with this process, e.g. "p p > etr etp"
  --pdf                 compile the LaTeX reports with pdflatex
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --json                JSON output (for agents): the text goes to the error output
```

<a id="hepmate-status"></a>

### `hepmate status`

```
usage: hepmate status [-h] [--json] [--workspace WORKSPACE] spec

Status of the chain of a model: which stages have results, which are outdated (the YAML or a stage
before them changed since they ran) and the command that brings each one up to date

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-cite"></a>

### `hepmate cite`

```
usage: hepmate cite [-h] [--all] [--bibtex] [--inspire] [--reviews N] [--key TEXKEY] [--json]
                    [--workspace WORKSPACE]
                    [spec]

Citations for HEPmate, for the programs used in the analysis of a model and for the model itself
(the INSPIRE texkeys of its references: block)

positional arguments:
  spec                  YAML file with the model (def.: the programs of the whole chain)

options:
  -h, --help            show this help message and exit
  --all                 cite every program of the chain, not only those used
  --bibtex              output BibTeX entries
  --inspire             look the model's references up on INSPIRE: title, authors, date, citations
                        and BibTeX
  --reviews N           with --inspire, also the N most cited reviews that cite each reference
                        (where earlier independent papers are usually found)
  --key TEXKEY          look up an INSPIRE texkey that is not in a YAML, e.g. a candidate
                        (repeatable; implies --inspire)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

## Parameter space

<a id="hepmate-scan"></a>

### `hepmate scan`

```
usage: hepmate scan [-h] [--param NAME=min:max[:log]] [--points POINTS]
                    [--method {random,lhs,sobol,grid,list}] [--from FILE.csv] [--seed SEED]
                    [--stages STAGES] [--point NAME] [--set BLOCK.i[.j]=value] [--label LABEL]
                    [--resume] [--max-time SECONDS] [--refine CONDITION] [--refine-points N]
                    [--refine-width FRACTION] [--keep-columns] [--output FILE.csv]
                    [--column COLUMN] [--output-where CONDITION] [--jobs N]
                    [--likelihood {smelli,user,both}] [--include SECTOR] [--exclude SECTOR]
                    [--reference-points N] [--threshold THRESHOLD] [--eft-min-mass GeV]
                    [--mass-tolerance FRACTION] [--fix-ckm] [--python PYTHON] [--higgstools]
                    [--mass-unc GeV] [--no-zprime] [--runner {dsixtools,wilson}]
                    [--matching-scale lightest|heaviest|GeV] [--obs OBSERVABLE]
                    [--decay BR(P->A,B)] [--tie NAME=EXPR] [--require CONDITION]
                    [--slha [NAME=]BLOCK.i[.j]] [--tune PARAM=min:max:OBS=value] [--tune-tol ABS]
                    [--json] [--workspace WORKSPACE]
                    spec

Parameter scan: runs SPheno (and optionally micrOMEGAs and the EFT chain with smelli) at many
parameter points and stores a table

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --param NAME=min:max[:log]
                        parameter to scan: a name of the Lagrangian (lambda5=1e-11:1e-9:log,
                        y_N[1,2]=..., Im(y_N[1,2])=..., M_N[1]=200:1000) or an entry of the SPheno
                        input (MINPAR.5=...) (repeatable; def.: scan.params of the YAML);
                        NAME=v1,v2,... takes only those values, and NAME=v fixes the parameter at
                        one value
  --points POINTS       number of points (def.: scan.points of the YAML, or 100)
  --method {random,lhs,sobol,grid,list}
                        random, lhs (Latin hypercube), sobol (a Sobol sequence: covers the box
                        more evenly, and a finished scan can get more points), grid, or list: the
                        points of the file of --from (def.: random; list with --from)
  --from FILE.csv       with --method list: a CSV file with one column per parameter (names as in
                        --param) and one point per row; the parameters that are not in it take the
                        values of the point (def.: scan.from of the YAML)
  --seed SEED           seed of the sampling (def.: 1; with --method list it only chooses the
                        reference points of the screening of the smelli sectors)
  --stages STAGES       what to compute at each point: spheno, micromegas, eft (the EFT chain with
                        flavio's predictions, without smelli), smelli (the EFT chain with smelli's
                        Δ log L) (def.: spheno)
  --point NAME          named point of the points: block whose values the parameters that are not
                        scanned take (def.: the base point)
  --set BLOCK.i[.j]=value
                        fixed change to the SPheno input, on top of the YAML (repeatable)
  --label LABEL         name of the scan (def.: scan-<date>); its results go to
                        results/<Model>/scan/<label>
  --resume              continue an interrupted scan with the same label and configuration; with
                        --method random or sobol, also a finished one with more --points
  --max-time SECONDS    stop after this time (the scan can be resumed)
  --refine CONDITION    after the points of the scan, draw more around those that satisfy this
                        condition on the columns, e.g. 'omega_h2>0.11' (repeatable: all of them;
                        def.: refine.where of the YAML block)
  --refine-points N     points of the refinement (def.: refine.points of the YAML, or as many as
                        the scan has)
  --refine-width FRACTION
                        spread of the refinement around each point, as a fraction of the range of
                        each parameter (def.: half the typical distance between the points that
                        satisfy the condition)
  --keep-columns        with --from: the columns that are not parameters of the model (earlier
                        results, labels) are carried unchanged to --output instead of being an
                        error
  --output FILE.csv     write every point to this CSV file as soon as it is done, in the order of
                        the scan (inside the work folder, e.g. exchange/; an existing file is not
                        overwritten): with --from, the original columns of the file first; then
                        the columns of --column, or with the EFT chain flavio_<observable>, and
                        the status
  --column COLUMN       a column of --output, e.g. 'm(etR)', omega_h2, chi2,
                        'flavio:BR(mu->egamma)' (repeatable; def.: columns: of the YAML block;
                        without the EFT chain at least one is needed)
  --output-where CONDITION
                        write to --output only the points that satisfy this condition, e.g.
                        'm(etR)<800' (repeatable)
  --jobs N              evaluate N points at the same time: each worker runs SPheno in its own
                        folder, has its own micrOMEGAs project and, with the EFT chain, its own
                        Matchete kernel and smelli process (about 1.3 GB each; 4 is a good start;
                        def.: 1)
  --likelihood {smelli,user,both}
                        smelli: -2 Δ log L of smelli (the EFT chain at every point); user: the
                        data of the likelihood: block of the YAML; both (def.: both with data,
                        smelli without; for scan: none unless --stages has smelli)
  --include SECTOR      only these smelli sectors, without screening (repeatable; e.g. lfv, ewpt)
  --exclude SECTOR      never use these smelli sectors (repeatable)
  --reference-points N  random points of the box used to choose the smelli sectors (def.:
                        likelihood.smelli.reference_points or 8; 0: all the sectors)
  --threshold THRESHOLD
                        keep the smelli sectors with |Δ log L| above this at a reference point
                        (def.: 0.01)
  --eft-min-mass GeV    the EFT is trusted only if the lightest new state of the SPheno spectrum
                        is above this (def.: likelihood.eft_min_mass or 1000)
  --mass-tolerance FRACTION
                        flag the points where a heavy mass of SPheno differs from the one of the
                        Lagrangian used by Matchete by more than this (def.:
                        likelihood.mass_tolerance or 0.10)
  --fix-ckm             smelli: fix the CKM to the SM values (faster, less consistent)
  --python PYTHON       python with smelli, flavio and wilson (def.: the one in workspace.yaml or
                        python3)
  --higgstools          run HiggsTools at every point (it must be set up): HiggsBounds is a veto
                        and HiggsSignals replaces the higgs sector of smelli (def.: not run)
  --mass-unc GeV        HiggsTools: theoretical uncertainty of the masses of the neutral scalars
                        (def.: 2)
  --no-zprime           do not run Z'-explorer at every point even if it is set up (by default,
                        when it is and the model has a second U(1): a point that the Z' searches
                        exclude has no chi2)
  --runner {dsixtools,wilson}
                        stage eft: what runs Matchete's coefficients down to the observables:
                        dsixtools (SMEFT running, matching onto the LEFT and LEFT running to the
                        scale of each observable, then flavio; the default) or wilson (flavio's
                        own library); smelli always uses wilson
  --matching-scale lightest|heaviest|GeV
                        matching scale of the EFT chain at each point: the lightest heavy mass
                        (the default), the heaviest one, or a fixed scale in GeV
  --obs OBSERVABLE      flavio observable of the EFT chain, e.g. 'BR(tau->mumumu)' (repeatable;
                        def.: likelihood.smelli.observables of the YAML, or muon and tau LFV)
  --decay BR(P->A,B)    also store this branching ratio (or width(P)) at every point, e.g.
                        'BR(25->22,22)' or 'BR(hh->VWp,VWp^*)' (repeatable; def.: decays: of the
                        YAML block; those of the likelihood: data and derived: are added by
                        themselves; width(P) of every particle is always stored)
  --tie NAME=EXPR       a parameter of the model computed at every point from the others, e.g.
                        'M_N[2]=2*M_N[1]' or 'mu_eta2=(M_N[1]/r)**2' with r scanned as a variable
                        of the run (repeatable; def.: relations: of the YAML block of the command)
  --require CONDITION   a condition on the parameters checked before the chain runs, e.g. 'M_N[1]
                        < sqrt(mu_eta2)': a scan draws points until it has enough that satisfy
                        every condition (repeatable; def.: require: of the YAML block)
  --slha [NAME=]BLOCK.i[.j]
                        store this entry of the SPheno spectrum as a column at every point, e.g.
                        'SPhenoLowEnergy.21' (column slha:SPHENOLOWENERGY.21) or
                        'amu=SPhenoLowEnergy.21' (repeatable; def.: slha: of the YAML block; those
                        of the likelihood: data and derived: are added by themselves)
  --tune PARAM=min:max:OBS=value
                        at every point solve PARAM inside [min, max] so that the SPheno observable
                        OBS takes the value, e.g. 'lambda1=0.05:0.5:m(hh_1)=125.1' (SPheno alone
                        at each iteration, then the whole chain; def.: tune: of the YAML block);
                        with no parameter to scan, the scan is the point of --point alone
  --tune-tol ABS        tolerance of --tune on the observable (def.: 1e-4 of the value)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-fit"></a>

### `hepmate fit`

```
usage: hepmate fit [-h] [--param NAME=min:max[:log]] [--point NAME] [--method {de,nelder-mead}]
                   [--max-evals MAX_EVALS] [--seed SEED] [--stages STAGES]
                   [--set BLOCK.i[.j]=value] [--from-scan LABEL] [--label LABEL]
                   [--max-time SECONDS] [--likelihood {smelli,user,both}] [--include SECTOR]
                   [--exclude SECTOR] [--reference-points N] [--threshold THRESHOLD]
                   [--eft-min-mass GeV] [--mass-tolerance FRACTION] [--fix-ckm] [--python PYTHON]
                   [--higgstools] [--mass-unc GeV] [--no-zprime] [--runner {dsixtools,wilson}]
                   [--matching-scale lightest|heaviest|GeV] [--obs OBSERVABLE]
                   [--decay BR(P->A,B)] [--tie NAME=EXPR] [--require CONDITION]
                   [--slha [NAME=]BLOCK.i[.j]] [--tune PARAM=min:max:OBS=value] [--tune-tol ABS]
                   [--jobs N] [--json] [--workspace WORKSPACE]
                   spec

Chi-square fit: finds the parameter point with the lowest chi2 of the likelihood (smelli by
default, plus the data of the likelihood: block of the YAML)

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --param NAME=min:max[:log]
                        parameter to fit: a name of the Lagrangian (lambda5, y_N[1,2], ...) or an
                        entry of the SPheno input (MINPAR.5) (repeatable; def.: fit.params, then
                        scan.params of the YAML)
  --point NAME          named point of the points: block whose values the parameters that are not
                        fitted take (def.: the base point)
  --method {de,nelder-mead}
                        de (differential evolution, global, def.) or nelder-mead (local)
  --max-evals MAX_EVALS
                        maximum number of evaluations of the chain (def.: 300)
  --seed SEED           seed of the optimizer (def.: 1)
  --stages STAGES       what to compute at each point: spheno, micromegas, smelli (def.:
                        fit.stages or spheno; smelli is added when the likelihood uses it)
  --set BLOCK.i[.j]=value
                        fixed change to the SPheno input, on top of the YAML (repeatable)
  --from-scan LABEL     start from the best point (lowest chi2) of this scan
  --label LABEL         name of the fit (def.: fit-<date>); its results go to
                        results/<Model>/fit/<label>
  --max-time SECONDS    stop after this time
  --likelihood {smelli,user,both}
                        smelli: -2 Δ log L of smelli (the EFT chain at every point); user: the
                        data of the likelihood: block of the YAML; both (def.: both with data,
                        smelli without; for scan: none unless --stages has smelli)
  --include SECTOR      only these smelli sectors, without screening (repeatable; e.g. lfv, ewpt)
  --exclude SECTOR      never use these smelli sectors (repeatable)
  --reference-points N  random points of the box used to choose the smelli sectors (def.:
                        likelihood.smelli.reference_points or 8; 0: all the sectors)
  --threshold THRESHOLD
                        keep the smelli sectors with |Δ log L| above this at a reference point
                        (def.: 0.01)
  --eft-min-mass GeV    the EFT is trusted only if the lightest new state of the SPheno spectrum
                        is above this (def.: likelihood.eft_min_mass or 1000)
  --mass-tolerance FRACTION
                        flag the points where a heavy mass of SPheno differs from the one of the
                        Lagrangian used by Matchete by more than this (def.:
                        likelihood.mass_tolerance or 0.10)
  --fix-ckm             smelli: fix the CKM to the SM values (faster, less consistent)
  --python PYTHON       python with smelli, flavio and wilson (def.: the one in workspace.yaml or
                        python3)
  --higgstools          run HiggsTools at every point (it must be set up): HiggsBounds is a veto
                        and HiggsSignals replaces the higgs sector of smelli (def.: not run)
  --mass-unc GeV        HiggsTools: theoretical uncertainty of the masses of the neutral scalars
                        (def.: 2)
  --no-zprime           do not run Z'-explorer at every point even if it is set up (by default,
                        when it is and the model has a second U(1): a point that the Z' searches
                        exclude has no chi2)
  --runner {dsixtools,wilson}
                        stage eft: what runs Matchete's coefficients down to the observables:
                        dsixtools (SMEFT running, matching onto the LEFT and LEFT running to the
                        scale of each observable, then flavio; the default) or wilson (flavio's
                        own library); smelli always uses wilson
  --matching-scale lightest|heaviest|GeV
                        matching scale of the EFT chain at each point: the lightest heavy mass
                        (the default), the heaviest one, or a fixed scale in GeV
  --obs OBSERVABLE      flavio observable of the EFT chain, e.g. 'BR(tau->mumumu)' (repeatable;
                        def.: likelihood.smelli.observables of the YAML, or muon and tau LFV)
  --decay BR(P->A,B)    also store this branching ratio (or width(P)) at every point, e.g.
                        'BR(25->22,22)' or 'BR(hh->VWp,VWp^*)' (repeatable; def.: decays: of the
                        YAML block; those of the likelihood: data and derived: are added by
                        themselves; width(P) of every particle is always stored)
  --tie NAME=EXPR       a parameter of the model computed at every point from the others, e.g.
                        'M_N[2]=2*M_N[1]' or 'mu_eta2=(M_N[1]/r)**2' with r scanned as a variable
                        of the run (repeatable; def.: relations: of the YAML block of the command)
  --require CONDITION   a condition on the parameters checked before the chain runs, e.g. 'M_N[1]
                        < sqrt(mu_eta2)': a scan draws points until it has enough that satisfy
                        every condition (repeatable; def.: require: of the YAML block)
  --slha [NAME=]BLOCK.i[.j]
                        store this entry of the SPheno spectrum as a column at every point, e.g.
                        'SPhenoLowEnergy.21' (column slha:SPHENOLOWENERGY.21) or
                        'amu=SPhenoLowEnergy.21' (repeatable; def.: slha: of the YAML block; those
                        of the likelihood: data and derived: are added by themselves)
  --tune PARAM=min:max:OBS=value
                        at every point solve PARAM inside [min, max] so that the SPheno observable
                        OBS takes the value, e.g. 'lambda1=0.05:0.5:m(hh_1)=125.1' (SPheno alone
                        at each iteration, then the whole chain; def.: tune: of the YAML block);
                        with no parameter to scan, the scan is the point of --point alone
  --tune-tol ABS        tolerance of --tune on the observable (def.: 1e-4 of the value)
  --jobs N              evaluate N points at the same time: each worker runs SPheno in its own
                        folder, has its own micrOMEGAs project and, with the EFT chain, its own
                        Matchete kernel and smelli process (about 1.3 GB each; 4 is a good start;
                        def.: 1)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-profile"></a>

### `hepmate profile`

```
usage: hepmate profile [-h] [--x NAME=min:max[:log]] [--y NAME=min:max[:log]]
                       [--param NAME=min:max[:log]] [--grid GRID] [--adapt ADAPT] [--max-refine N]
                       [--evals-per-node EVALS_PER_NODE] [--best-evals BEST_EVALS] [--point NAME]
                       [--stages STAGES] [--set BLOCK.i[.j]=value] [--label LABEL] [--resume]
                       [--max-time SECONDS] [--no-plot] [--jobs N]
                       [--likelihood {smelli,user,both}] [--include SECTOR] [--exclude SECTOR]
                       [--reference-points N] [--threshold THRESHOLD] [--eft-min-mass GeV]
                       [--mass-tolerance FRACTION] [--fix-ckm] [--python PYTHON] [--higgstools]
                       [--mass-unc GeV] [--no-zprime] [--runner {dsixtools,wilson}]
                       [--matching-scale lightest|heaviest|GeV] [--obs OBSERVABLE]
                       [--decay BR(P->A,B)] [--tie NAME=EXPR] [--require CONDITION]
                       [--slha [NAME=]BLOCK.i[.j]] [--tune PARAM=min:max:OBS=value]
                       [--tune-tol ABS] [--json] [--workspace WORKSPACE]
                       spec

Regions of a plane of two parameters: chi2 of the likelihood (smelli by default, plus the data of
the likelihood: block) on a grid refined along the contours, with the regions at 1, 2 and 3 sigma

positional arguments:
  spec                  YAML file with the model

options:
  -h, --help            show this help message and exit
  --x NAME=min:max[:log]
                        parameter on the x axis, e.g. "M_N[1]=1000:5000:log" (def.: profile.x of
                        the YAML)
  --y NAME=min:max[:log]
                        parameter on the y axis (def.: profile.y of the YAML)
  --param NAME=min:max[:log]
                        other parameter to minimize chi2 over at every node (repeatable; def.:
                        profile.params of the YAML, or none: the other parameters keep the values
                        of the point)
  --grid GRID           nodes per axis, N or NXxNY (def.: profile.grid of the YAML, or 12)
  --adapt ADAPT         passes of refinement along the contours (def.: profile.adapt of the YAML,
                        or 2; 0: none)
  --max-refine N        maximum number of nodes added by the refinement (def.: profile.max_refine
                        of the YAML, or as many as the grid has)
  --evals-per-node EVALS_PER_NODE
                        maximum evaluations of the chain per node when there are other free
                        parameters (def.: 40)
  --best-evals BEST_EVALS
                        evaluations to refine the best fit from the best node (def.: 20; 0: none)
  --point NAME          named point of the points: block whose values the other parameters take
                        (def.: the base point)
  --stages STAGES       what to compute at each point: spheno, micromegas, smelli (def.:
                        profile.stages, fit.stages or spheno; smelli is added when the likelihood
                        uses it)
  --set BLOCK.i[.j]=value
                        fixed change to the SPheno input, on top of the YAML (repeatable)
  --label LABEL         name of the profile (def.: profile-<date>); its results go to
                        results/<Model>/profile/<label>
  --resume              continue an interrupted profile with the same label and configuration
  --max-time SECONDS    stop after this time (the profile can be resumed)
  --no-plot             do not draw the regions at the end
  --jobs N              evaluate N points at the same time: each worker runs SPheno in its own
                        folder, has its own micrOMEGAs project and, with the EFT chain, its own
                        Matchete kernel and smelli process (about 1.3 GB each; 4 is a good start;
                        def.: 1)
  --likelihood {smelli,user,both}
                        smelli: -2 Δ log L of smelli (the EFT chain at every point); user: the
                        data of the likelihood: block of the YAML; both (def.: both with data,
                        smelli without; for scan: none unless --stages has smelli)
  --include SECTOR      only these smelli sectors, without screening (repeatable; e.g. lfv, ewpt)
  --exclude SECTOR      never use these smelli sectors (repeatable)
  --reference-points N  random points of the box used to choose the smelli sectors (def.:
                        likelihood.smelli.reference_points or 8; 0: all the sectors)
  --threshold THRESHOLD
                        keep the smelli sectors with |Δ log L| above this at a reference point
                        (def.: 0.01)
  --eft-min-mass GeV    the EFT is trusted only if the lightest new state of the SPheno spectrum
                        is above this (def.: likelihood.eft_min_mass or 1000)
  --mass-tolerance FRACTION
                        flag the points where a heavy mass of SPheno differs from the one of the
                        Lagrangian used by Matchete by more than this (def.:
                        likelihood.mass_tolerance or 0.10)
  --fix-ckm             smelli: fix the CKM to the SM values (faster, less consistent)
  --python PYTHON       python with smelli, flavio and wilson (def.: the one in workspace.yaml or
                        python3)
  --higgstools          run HiggsTools at every point (it must be set up): HiggsBounds is a veto
                        and HiggsSignals replaces the higgs sector of smelli (def.: not run)
  --mass-unc GeV        HiggsTools: theoretical uncertainty of the masses of the neutral scalars
                        (def.: 2)
  --no-zprime           do not run Z'-explorer at every point even if it is set up (by default,
                        when it is and the model has a second U(1): a point that the Z' searches
                        exclude has no chi2)
  --runner {dsixtools,wilson}
                        stage eft: what runs Matchete's coefficients down to the observables:
                        dsixtools (SMEFT running, matching onto the LEFT and LEFT running to the
                        scale of each observable, then flavio; the default) or wilson (flavio's
                        own library); smelli always uses wilson
  --matching-scale lightest|heaviest|GeV
                        matching scale of the EFT chain at each point: the lightest heavy mass
                        (the default), the heaviest one, or a fixed scale in GeV
  --obs OBSERVABLE      flavio observable of the EFT chain, e.g. 'BR(tau->mumumu)' (repeatable;
                        def.: likelihood.smelli.observables of the YAML, or muon and tau LFV)
  --decay BR(P->A,B)    also store this branching ratio (or width(P)) at every point, e.g.
                        'BR(25->22,22)' or 'BR(hh->VWp,VWp^*)' (repeatable; def.: decays: of the
                        YAML block; those of the likelihood: data and derived: are added by
                        themselves; width(P) of every particle is always stored)
  --tie NAME=EXPR       a parameter of the model computed at every point from the others, e.g.
                        'M_N[2]=2*M_N[1]' or 'mu_eta2=(M_N[1]/r)**2' with r scanned as a variable
                        of the run (repeatable; def.: relations: of the YAML block of the command)
  --require CONDITION   a condition on the parameters checked before the chain runs, e.g. 'M_N[1]
                        < sqrt(mu_eta2)': a scan draws points until it has enough that satisfy
                        every condition (repeatable; def.: require: of the YAML block)
  --slha [NAME=]BLOCK.i[.j]
                        store this entry of the SPheno spectrum as a column at every point, e.g.
                        'SPhenoLowEnergy.21' (column slha:SPHENOLOWENERGY.21) or
                        'amu=SPhenoLowEnergy.21' (repeatable; def.: slha: of the YAML block; those
                        of the likelihood: data and derived: are added by themselves)
  --tune PARAM=min:max:OBS=value
                        at every point solve PARAM inside [min, max] so that the SPheno observable
                        OBS takes the value, e.g. 'lambda1=0.05:0.5:m(hh_1)=125.1' (SPheno alone
                        at each iteration, then the whole chain; def.: tune: of the YAML block);
                        with no parameter to scan, the scan is the point of --point alone
  --tune-tol ABS        tolerance of --tune on the observable (def.: 1e-4 of the value)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-plot"></a>

### `hepmate plot`

```
usage: hepmate plot [-h] [--x X] [--y Y] [--color COLOR] [--hist COLUMN] [--bins BINS] [--logx]
                    [--logy] [--logc] [--where COLUMN<value] [--allowed] [--nsigma NSIGMA]
                    [--limits] [--contours] [--corner] [--params PARAMS] [--no-edges] [--nodes]
                    [--fill] [--no-fill] [--smooth] [--no-smooth] [--iso COLUMN[=v1,v2]]
                    [--mark POINT[;x=..;y=..;label=..]] [--overlay PROFILE[;label=..]]
                    [--curve FILE[;label=..;shade=above|below;x_factor=..;y_factor=..]]
                    [--likelihood {smelli,user,both}] [--style {diagnostic,paper}] [--width WIDTH]
                    [--legend {right,below,inside,none}] [--title TITLE] [--xlabel XLABEL]
                    [--ylabel YLABEL] [--clabel CLABEL] [--usetex] [--out OUT] [--export STEM]
                    [--figures [NAME ...]] [--json] [--workspace WORKSPACE]
                    spec [label]

Plot of a scan, a fit or a profile (PNG; PDF or SVG with --out): x-y scatter with color, a
histogram, the regions of a plane (--contours) or a corner plot (--corner); --figures draws the
figures of the plots: block of the YAML

positional arguments:
  spec                  YAML file with the model
  label                 label of the scan, the fit or the profile (folder in results/<Model>/scan,
                        fit or profile); with --corner, several separated by commas

options:
  -h, --help            show this help message and exit
  --x X                 column for the x axis (a scanned entry or an observable, e.g. MINPAR.5,
                        m(etR))
  --y Y                 column for the y axis, e.g. BR(mu->egamma), omega_h2
  --color COLOR         column for the color of the points, e.g. omega_h2 or chi2
  --hist COLUMN         histogram of a column instead of an x-y plot
  --bins BINS           number of bins: histogram (def. 30), --contours on a scan or fit (def.
                        20), --corner (def. 15)
  --logx                logarithmic x axis
  --logy                logarithmic y axis
  --logc                logarithmic color scale
  --where COLUMN<value  keep only the points that satisfy the condition (repeatable; <, <=, >, >=,
                        ==, !=)
  --allowed             keep only the points that satisfy the limits and Gaussian data of the
                        likelihood: block
  --nsigma NSIGMA       tolerance of the Gaussian data for --allowed (def.: 2 sigma)
  --limits              draw the data of the likelihood: block on the axes named like the
                        observables
  --contours            regions at 1, 2 and 3 sigma on the plane --x, --y: the nodes of a profile
                        (default for a profile), or the lowest chi2 per bin of a scan or fit
                        (noisier)
  --corner              corner plot of the profile likelihood: lowest chi2 per bin of the points
                        of one or more scans, fits or profiles (LABEL may be s1,f1)
  --params PARAMS       with --corner: the parameters, separated by commas (def.: those of the
                        runs)
  --no-edges            with --contours: do not draw the edge of each datum
  --nodes               with --contours: mark the evaluated nodes
  --fill                with --contours: fill the 1, 2, 3 sigma regions (default of --style
                        diagnostic)
  --no-fill             with --contours: draw the 1, 2, 3 sigma contours as lines, not filled
                        (default of --style paper)
  --smooth              with --contours: draw the contours from a fine interpolated grid, without
                        the corners of the cells (default of --style paper)
  --no-smooth           with --contours: draw the contours on the triangles of the nodes (default
                        of --style diagnostic)
  --iso COLUMN[=v1,v2]  with --contours: labeled iso-lines of a column of the nodes, e.g.
                        'flavio:BR(mu->egamma)=1e-14,1e-13' or 'm(etR)' (automatic levels);
                        repeatable
  --mark POINT[;x=..;y=..;label=..]
                        with --contours: mark a named point of the YAML on the plane, or any point
                        with x= and y=; repeatable
  --overlay PROFILE[;label=..]
                        with --contours on a profile: draw the contours of another profile of the
                        same plane as lines; repeatable
  --curve FILE[;label=..;shade=above|below;x_factor=..;y_factor=..]
                        draw a curve of your own (two columns, e.g. a limit from a paper) on the
                        axes; repeatable
  --likelihood {smelli,user,both}
                        likelihood of the regions (def.: the one of the run)
  --style {diagnostic,paper}
                        diagnostic (def.: title with the run, legend on the right) or paper
                        (journal column width, Computer Modern, no title, English text)
  --width WIDTH         with --style paper: single (3.4 in, def.), double (7.0 in, def. for
                        --corner) or inches
  --legend {right,below,inside,none}
                        where the legend goes (def.: right in diagnostic, below or inside in
                        paper)
  --title TITLE         title of the plot (def.: the run in diagnostic, none in paper)
  --xlabel XLABEL       axis label as LaTeX (mathtext), e.g. M_N; def.: labels: of the YAML, then
                        automatic
  --ylabel YLABEL       label of the y axis (as --xlabel)
  --clabel CLABEL       label of the color bar (as --xlabel)
  --usetex              draw the text with your LaTeX installation (slower; def.: matplotlib's own
                        mathtext)
  --out OUT             output file, PNG, PDF or SVG (def.: plots/ folder of the scan, fit or
                        profile)
  --export STEM         with --contours: also write STEM.npz and STEM.json (the layers as drawn)
                        and STEM.py, a script that draws them with matplotlib alone, to edit how
                        the figure looks (e.g. exchange/fig1)
  --figures [NAME ...]  draw the figures of the plots: block of the YAML (all, or those named) in
                        results/<Model>/figures/
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

## Calculations

<a id="hepmate-calc"></a>

### `hepmate calc`

```
usage: hepmate calc [-h] [--timeout TIMEOUT] [--json] [--workspace WORKSPACE]
                    expression [expression ...]

Numerical calculations evaluated by the code, to prepare an input or to combine results:
arithmetic, functions, arrays and linear algebra, integrals (also loop integrals with Feynman
parameters), roots, the one-loop functions A0, B0, C0, and numbers read from result files.
Statements are separated by ';' or given as separate arguments; 'name = expression' defines a
variable. See docs/calc.md.

positional arguments:
  expression            expressions or assignments, e.g. "v = 246.22; v/sqrt(2)"

options:
  -h, --help            show this help message and exit
  --timeout TIMEOUT     stop after this many seconds (def. 300)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

## The assistant

<a id="hepmate-chat"></a>

### `hepmate chat`

```
usage: hepmate chat [-h] [--workspace WORKSPACE] [--model MODEL] [-m MESSAGE] [--wait WAIT]
                    [--max-steps MAX_STEPS] [--list] [--add NAME]
                    [--preset {ollama,lmstudio,vllm,llamacpp,openai,anthropic,gemini,mistral,openrouter,custom}]
                    [--model-id MODEL_ID] [--base-url BASE_URL] [--key-env KEY_ENV]
                    [--tool-mode {auto,native,json}] [--timeout TIMEOUT]
                    [--reasoning-effort REASONING_EFFORT] [--no-stream] [--default]
                    [--set-default NAME] [--remove NAME] [--rename OLD NEW] [--store-key NAME]
                    [--ping]

Talk to the HEPmate assistant with a language model, local or in the cloud. The models are configured once in ~/.config/hepmate/assistant.yaml.

options:
  -h, --help            show this help message and exit
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --model MODEL         configured model to use (def.: 'assistant: model:' in workspace.yaml, or
                        the default)
  -m MESSAGE, --message MESSAGE
                        send one message, print the answer and exit
  --wait WAIT           seconds a command may run before it continues in the background (def. 60)
  --max-steps MAX_STEPS
                        maximum steps (model calls) per message (def.: 25 for a local model, 60
                        for one in the cloud, or max_steps of the model's entry)

configuration of the models:
  --list                list the configured models
  --add NAME            add a service under this name, or add the model of --model-id to the
                        service of that name (it becomes the one in use)
  --preset {ollama,lmstudio,vllm,llamacpp,openai,anthropic,gemini,mistral,openrouter,custom}
                        kind of server for --add
  --model-id MODEL_ID   name of the model on the server, for --add (e.g. qwen3:14b)
  --base-url BASE_URL   address of the server, for --add (def.: that of the preset)
  --key-env KEY_ENV     environment variable with the API key, for --add (def.: that of the
                        preset)
  --tool-mode {auto,native,json}
                        tool calling: auto, native or json (def. auto)
  --timeout TIMEOUT     for --add: seconds to wait without receiving anything from the model, the
                        first word included (def. 900 local, 300 cloud)
  --reasoning-effort REASONING_EFFORT
                        for --add: thinking of the model, passed to the server (e.g. none to
                        switch it off in Ollama, where the model allows it)
  --no-stream           for --add: wait for whole answers instead of receiving them as they are
                        written
  --default             with --add: make it the default model
  --set-default NAME    make this model the default
  --remove NAME         remove a service from the configuration; with --model-id, only that model
                        of the service
  --rename OLD NEW      give a model another name (settings, default and key are kept)
  --store-key NAME      store the API key of a model in the system keyring (asked without echo)
  --ping                check that the server of the model answers, and list its models

examples:
  hepmate chat --add local --preset ollama --model-id qwen3:8b --reasoning-effort none --default
  hepmate chat --add claude --preset anthropic --model-id claude-sonnet-5-5     (key in ANTHROPIC_API_KEY)
  hepmate chat --add claude --preset anthropic --model-id claude-opus-5-5       (a second model of 'claude')
  hepmate chat                      (in the work folder)
  hepmate chat --model claude -m "Run the checks of models/scoto.yaml"
```

<a id="hepmate-ui"></a>

### `hepmate ui`

```
usage: hepmate ui [-h] [--workspace WORKSPACE] [--model MODEL] [--port PORT] [--no-browser]
                  [--wait WAIT] [--max-steps MAX_STEPS] [--log [FILE]]
                  [--install-launcher | --remove-launcher | --set-password | --remove-password]

The HEPmate assistant in your web browser (a local app built with Gradio). It uses the language
models configured with hepmate chat --add.

options:
  -h, --help            show this help message and exit
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --model MODEL         configured model to use (def.: 'assistant: model:' in workspace.yaml, or
                        the default)
  --port PORT           port on 127.0.0.1 (def. 7860, or the next free one if it is taken)
  --no-browser          do not open the browser
  --wait WAIT           seconds a command may run before it continues in the background (def. 60)
  --max-steps MAX_STEPS
                        maximum steps (model calls) per message (def.: 25 for a local model, 60
                        for one in the cloud, or max_steps of the model's entry)
  --log [FILE]          write the messages to a file instead of the terminal (def. FILE: .hepmate-
                        assistant/ui.log in the work folder); the desktop launcher uses it
  --install-launcher    add HEPmate to the menu of applications (the Start menu on Windows,
                        Applications on macOS), to start this work folder without a terminal; with
                        --model, that model
  --remove-launcher     remove that entry of the menu
  --set-password        choose a password that the app will ask for in the browser (typed here,
                        not shown; only a hash is stored)
  --remove-password     stop asking for that password
```

<a id="hepmate-aptitude"></a>

### `hepmate aptitude`

```
usage: hepmate aptitude [-h] [--model MODEL] [--model-id MODEL_ID] [--timeout TIMEOUT]
                        [--max-steps MAX_STEPS] [--yes] [--show] [--json]

Aptitude test of a language model: a short fixed task (write the YAML of a model described in
words and read its checks) in a temporary work folder, graded by the code. The result is kept for
that model and shown in hepmate ui.

options:
  -h, --help            show this help message and exit
  --model MODEL         configured service to test (def.: the default one)
  --model-id MODEL_ID   another model of that service (def.: the one in use)
  --timeout TIMEOUT     time limit in seconds (def.: 900 for a cloud model, 3600 for a local one)
  --max-steps MAX_STEPS
                        maximum tool calls (def. 40)
  --yes, -y             do not ask before running it
  --show                only show the last result of that model
  --json                JSON output (for agents)
```

## The work folder and the programs

<a id="hepmate-init"></a>

### `hepmate init`

```
usage: hepmate init [-h] [--sarah-src SARAH_SRC] [--spheno-src SPHENO_SRC]
                    [--micromegas-src MICROMEGAS_SRC] [--madgraph-src MADGRAPH_SRC]
                    [--matchete-src MATCHETE_SRC] [--dsixtools-src DSIXTOOLS_SRC]
                    [--flavio-python FLAVIO_PYTHON] [--higgstools-src HIGGSTOOLS_SRC]
                    [--higgstools-python HIGGSTOOLS_PYTHON] [--zprime-src ZPRIME_SRC]
                    [--sym2int-src SYM2INT_SRC] [--wolframscript WOLFRAMSCRIPT] [--make MAKE]
                    [--force]
                    folder

Creates a work folder (models/, results/, exchange/, tools/) with private copies of the programs
you name; from then on nothing is written outside it. All programs are optional and can be added
later: on an existing work folder, adds the tools you name.

positional arguments:
  folder                work folder (e.g. .. for the folder that contains hepmate/)

options:
  -h, --help            show this help message and exit
  --sarah-src SARAH_SRC
                        your SARAH installation (only read, to copy it)
  --spheno-src SPHENO_SRC
                        your SPheno installation (only read, to copy it)
  --micromegas-src MICROMEGAS_SRC
                        your micrOMEGAs installation (copied, and the copy is recompiled)
  --madgraph-src MADGRAPH_SRC
                        your MadGraph5_aMC@NLO installation (copied, without the process folders)
  --matchete-src MATCHETE_SRC
                        your Matchete installation (copied; 'matchete' loads the copy)
  --dsixtools-src DSIXTOOLS_SRC
                        your DsixTools installation, Mathematica version (copied; 'dsixtools' uses
                        the copy)
  --flavio-python FLAVIO_PYTHON
                        the python that has flavio and wilson (it is run, not copied), e.g.
                        /usr/bin/python3
  --higgstools-src HIGGSTOOLS_SRC
                        a HiggsTools folder with hbdataset/ and hsdataset/ (the datasets are
                        copied) and, if it has one, the virtual environment venv/ with HiggsTools
  --higgstools-python HIGGSTOOLS_PYTHON
                        the python that has HiggsTools (it is run, not copied; def.: venv/ inside
                        --higgstools-src)
  --zprime-src ZPRIME_SRC
                        your Z'-explorer (the clone of its repository, or its folder with lib/ and
                        cards/; copied, and the copy is compiled)
  --sym2int-src SYM2INT_SRC
                        your Sym2Int (the folder with Sym2Int.m; GroupMath is taken from the
                        folder GroupMath next to it; both copied)
  --wolframscript WOLFRAMSCRIPT
                        path to wolframscript (it is run, not copied)
  --make MAKE           the make program (def.: make)
  --force               redo the copies if they already exist (the old ones are renamed, not
                        deleted)
```

<a id="hepmate-doctor"></a>

### `hepmate doctor`

```
usage: hepmate doctor [-h] [--workspace WORKSPACE] [--quick] [--no-save] [--json]

Checks that the programs of the chain are installed and working, and saves their versions in
workspace.yaml

options:
  -h, --help            show this help message and exit
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --quick               do not start Mathematica (faster)
  --no-save             do not write the versions to workspace.yaml
  --json                JSON output (for agents)
```

<a id="hepmate-selftest"></a>

### `hepmate selftest`

```
usage: hepmate selftest [-h] [--full] [--smelli] [--tol TOL] [--workspace WORKSPACE] [--json]

Repeats the validated Scotogenic case and compares with the reference values. Quick level: no
external programs and no files written. --full level: the chain matchete → dsixtools → flavio in
the work folder. It does not run SARAH, SPheno, micrOMEGAs, MadGraph, HiggsTools, Z'-explorer or
Sym2Int: for them, run hepmate all on a copy of the Scotogenic example (models/scotogenic.yaml)
and compare with docs/validation.md.

options:
  -h, --help            show this help message and exit
  --full                also run the configured programs (takes minutes)
  --smelli              with --full, add the smelli step (takes a minute more)
  --tol TOL             relative tolerance against the reference (def. 0.03)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --json                JSON output (for agents)
```

<a id="hepmate-get"></a>

### `hepmate get`

```
usage: hepmate get [-h] [--list] [--all] [--version VERSION] [--url URL] [--yes] [--force]
                   [--no-add] [--workspace WORKSPACE] [--json]
                   program

Downloads a physics program (SARAH, SPheno, micrOMEGAs, MadGraph, Matchete, DsixTools, flavio with
wilson and smelli, HiggsTools, Z'-explorer, Sym2Int with GroupMath) and adds it to the work
folder. It lists the versions on the program's site and asks which one, shows where it comes from,
where it goes and its size, and asks before downloading. Nothing is installed in the system and
nothing runs as administrator; Mathematica is never downloaded (it needs your license).

positional arguments:
  program               sarah, spheno, micromegas, madgraph, matchete, dsixtools, flavio,
                        higgstools, zprime, sym2int or mathematica

options:
  -h, --help            show this help message and exit
  --list                only list the versions offered by the program's site
  --all                 list every version (def.: the 15 newest)
  --version VERSION     the version to install (see --list); without it, the versions are listed
                        and you are asked
  --url URL             the address (or file://path) of an archive of the program, for a version
                        that the site does not list; give its version with --version if the name
                        does not say it
  --yes                 do not ask for confirmation (needs --version or --url)
  --force               replace the copy in the work folder (the old one is renamed)
  --no-add              only download, do not add it to a work folder
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
  --json                JSON output (for agents)
```

<a id="hepmate-clean"></a>

### `hepmate clean`

```
usage: hepmate clean [-h] [--full] [--yes] [--json] [--workspace WORKSPACE] [spec]

Deletes what HEPmate generated for a model (or for all): SARAH output, SPheno and micrOMEGAs
builds, logs and results. Without --yes it only lists what would be deleted

positional arguments:
  spec                  YAML file with the model (def.: all the models of the work folder)

options:
  -h, --help            show this help message and exit
  --full                also delete the scans, fits, profiles and figures (the light clean keeps
                        them: they are expensive or made by hand)
  --yes                 really delete (without it, only a list)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-reset"></a>

### `hepmate reset`

```
usage: hepmate reset [-h] [--yes] [--json] [--workspace WORKSPACE]

Leaves the work folder as after init: deletes everything generated for every model (also scans,
fits and the backups HEPmate made); keeps workspace.yaml, models/, exchange/ and the program
copies. Without --yes it only lists

options:
  -h, --help            show this help message and exit
  --yes                 really delete (without it, only a list)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

<a id="hepmate-migrate"></a>

### `hepmate migrate`

```
usage: hepmate migrate [-h] [--yes] [--json] [--workspace WORKSPACE]

Brings a work folder up to the layout of this version of HEPmate (e.g. the folder names models/
and results/ instead of modelos/ and resultados/), rewriting the paths stored in the results.
Without --yes it only lists what would change.

options:
  -h, --help            show this help message and exit
  --yes                 really do it (without it, only a list)
  --json                JSON output (for agents)
  --workspace WORKSPACE
                        work folder (def.: searched upwards from the current folder)
```

## Installation

<a id="hepmate-install"></a>

### `hepmate install`

```
usage: hepmate install [-h] [--for TARGETS] [--folder FOLDER] [--language LANGUAGE]
                       [--no-shortcut] [--yes] [--json] [--last-warnings]

Prepares a work folder to use HEPmate with the app, Claude Code and/or Codex (asks three
questions; with --yes, uses the options given). No physics program is installed.

options:
  -h, --help           show this help message and exit
  --for TARGETS        what to prepare, comma-separated: ui, claude, codex (def.: ui)
  --folder FOLDER      work folder (def.: ~/HEPmate)
  --language LANGUAGE  language: en, es, de, fr, it, ja, zh
  --no-shortcut        do not put HEPmate in the menu of applications
  --yes, -y            do not ask: use the options given and the defaults
  --json               JSON output (for agents)
  --last-warnings      only print again the warnings of the last 'hepmate install' (the installers
                       end with them)
```

<a id="hepmate-update"></a>

### `hepmate update`

```
usage: hepmate update [-h] [--files-only] [--version V]

Updates HEPmate and then the agent files and launchers of the work folders prepared with 'hepmate
install' (your models and results are not touched).

options:
  -h, --help    show this help message and exit
  --files-only  only rewrite the files of the work folders with this version
  --version V   the version to install: a release (e.g. 1.0.0), 'latest' or 'main' (the
                development version); by default the latest release, or main if HEPmate came from
                main
```

<a id="hepmate-uninstall"></a>

### `hepmate uninstall`

```
usage: hepmate uninstall [-h] [--yes] [--keep-package]

Removes the launchers and the files that 'hepmate install' wrote (those you did not change) and
then HEPmate itself. Your models, results, programs and workspace.yaml stay.

options:
  -h, --help      show this help message and exit
  --yes, -y       do not ask for confirmation
  --keep-package  remove the files but keep HEPmate installed
```
