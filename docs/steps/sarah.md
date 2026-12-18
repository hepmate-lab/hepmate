# SARAH

`hepmate sarah` translates the YAML into the SARAH model files (`<Model>.m`, `parameters.m`, `particles.m`, and
`SPheno.m` unless the YAML says `spheno: false`), writes them into the work folder's copy of SARAH, and can run SARAH
in Mathematica: `CheckModel[]`, a tree-level validation, and the code for SPheno, micrOMEGAs (CalcHEP) and MadGraph
(UFO).

> **Ask the assistant:** "Generate the SARAH model of `models/scoto.yaml` and check it with CheckModel."\
> **It runs:** `hepmate sarah models/scoto.yaml --run check`\
> **Results:** `results/<Model>/sarah/` (`summary.json`; the script and log of every run in `runs/`)

## Usage

```
python -m hepmate sarah model.yaml --out sarah_out                  # only generate (no Mathematica needed)
python -m hepmate sarah model.yaml --run check                      # in the work folder: load + CheckModel[]
python -m hepmate sarah model.yaml --run check spheno               # also MakeSPheno[]
python -m hepmate sarah model.yaml --run calchep                    # MakeCHep[], for micrOMEGAs
python -m hepmate sarah model.yaml --run ufo                        # MakeUFO[], for MadGraph
python -m hepmate sarah model.yaml --run check validate             # tree-level validation, seconds
```

## Behaviour

- If the model fails the checks (anomalies, invariance, wrong SU(2) contractions), nothing is generated.
  Before generating, the missing allowed terms and the dark symmetries are shown; `--strict` refuses to
  generate if any is missing.
- **No overwriting.** If `Models/<Name>/` (or `<SPheno>/<Name>/`) exists and was not created by HEPmate,
  it stops without touching anything. With `--force` the folder is first copied to `<Name>.backup-<date>`.
  The example YAMLs use `model_name: ...HB` so they do not clash with hand-made models.
- `parameters.m` and `particles.m` are built from SARAH's SM ones (new entries added, existing ones kept).
- `--run` accepts `check`, `validate`, `spheno`, `ufo`, `calchep`. Each run keeps its own script and log in
  `runs/` of the output folder (`run_<Model>_<date>-<time>_<stages>.m` / `.log`); `run_<Model>.m` and
  `run_<Model>.log` are copies of the last ones. The log is written **while SARAH runs**, so a run that hangs
  keeps what SARAH printed. The stage being run is printed when it starts (`… MakeSPheno[] (started at 4 s)`);
  lines with errors, warnings or anomalies are printed at the end.
- `--timeout S` (default 3600 s; `0` for no limit) stops SARAH, wolframscript and the Mathematica kernel it
  started; so does Ctrl-C (or stopping the job in the app). Either way the command ends with a message naming the
  stage that was running (return code 124 after a timeout, 130 when stopped), the log is kept, and `summary.json`
  says what happened (`timed_out`, `stopped`, `running`, the steps).
- `calchep` for a model without a dark-matter candidate asks first (the CalcHEP files are only used by
  micrOMEGAs, and `MakeCHep[]` did not end in an hour on the Zee-Babu model); `--yes` answers yes. Without a
  terminal to ask, it stops with return code 6. The assistant shows the question as a confirmation card.
- `CheckModel[]` uses SARAH's `PossibleTerms`, which SARAH itself says is not reliable for non-supersymmetric
  models. Terms it reports as missing that `hepmate check` (and `hepmate sym2int`) do not are usually zero or not
  Lorentz invariant, e.g. ε_ij H^i H^j for a single doublet, or `d conj[hp] conj[u]` (two Weyl fermions of opposite
  chirality, no scalar without a derivative), as with the Zee-Babu model.
- `validate` compares, at tree level and without `MakeSPheno`, the components of large multiplets that do
  not mix: masses (`MassMatrix`), vertices with γ, Z, W and quartics. HEPmate makes the prediction on its own;
  the result is `validate_<Model>.txt`. A model without such multiplets (the Zee-Babu model: only singlets and
  doublets) has nothing to compare: the file and the output say so.
- Reserved Mathematica names (`N`, `C`, `D`, `E`, `I`, `O`, `K`...) are rejected: use `sarah: {name: ...}`.
- PDG codes of new states: new scalars from 1001 upwards, Majorana fermions 1012, 1014, ..., Dirac fermions from
  9000001 upwards; an SM fermion block with more than three states takes the fourth-generation codes (and 19, 20
  for leptons) and then 8000000 + the codes of the three generations. Change them with `sarah.pdg`.

## Comparing with a hand-made implementation

> **Ask the assistant:** "Compare the SARAH model generated from `models/darkbs.yaml` with my implementation in
> `exchange/DarkBS`."\
> **It runs:** `hepmate compare tools/SARAH/Models/DarkBSHM exchange/DarkBS --spec models/darkbs.yaml`

```
python -m hepmate compare tools/SARAH/Models/DarkBSHM /path/to/your/DarkBS [--all] [--flag selfdual] [--spec model.yaml]
```

Compares gauge groups, field rows, Lagrangian monomials, VEVs, mixings, Dirac spinors, particles,
parameters and the `SPheno.m` entries. Structural differences (those that change the physics) are separated
from informative ones (LaTeX, descriptions, extra options; `--all` shows them). If the reference uses
variables such as `If[selfdual, ...]`, name them with `--flag`. Couplings named differently in the two models (two
YAMLs of one model written by different hands) are paired by their term: the same fields in the same order with the
same contraction, or else the same fields, when exactly one term without a partner of the same name has that
structure in each model. The pair is reported as a renamed coupling (informative), and the parameters and `SPheno.m`
entries are compared under the new name; terms that cannot be paired so stay structural differences. Fields with
other names are not paired.

Results go to `results/<Model>/sarah`.
