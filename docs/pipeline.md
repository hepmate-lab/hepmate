# The whole chain, diagnosis and JSON

Two words are used throughout: a **step** is one program of the chain with its subcommand (`hepmate spheno`, the
pages under `steps/`); a **stage** is a step, or one of the in-process tasks (`selftest`, `check`, `report`), as part
of a run of `hepmate all` (`--only`, `--skip`, `hepmate status`) or of the points of a scan (`--stages`). A stage has
the name of its step, except `spheno_matchete`: SPheno at the point of the EFT chain, `matchete.point`.

## `hepmate all`

> **Ask the assistant:** "Run the whole analysis of `models/scoto.yaml`, smelli included, and summarise the results."\
> **It runs:** `hepmate all models/scoto.yaml --smelli`\
> **Results:** `results/<Model>/all_summary.json` (status, time and main figures of every stage) and each stage's
> `summary.json`

```
python -m hepmate all model.yaml                                   # selftest, checks, reports, SARAH ... flavio
python -m hepmate all model.yaml --smelli                          # and smelli
python -m hepmate all model.yaml --madgraph "p p > etr etp"
python -m hepmate all model.yaml --only matchete,dsixtools,flavio
python -m hepmate all model.yaml --skip sarah,spheno,spheno_matchete,micromegas --keep-going
```

- Order: `selftest`, `check`, `report`, `sarah`, `spheno`, `spheno_matchete` (only if the point of the
  EFT chain, `matchete.point`, is not the base point), `micromegas`, `higgstools`, `zprime`, `madgraph` (only with `--madgraph PROCESS`), `matchete`,
  `dsixtools`, `flavio`, `smelli` (only with `--smelli`).
- A step whose program is not configured is skipped with the reason; a step does not run if something it
  needs is missing. When what it needs is a step left out of `--only` that is not up to date, the step is skipped
  with "needs X, which is not up to date: add it to --only" and the run is not a success (return code 1).
- A step already done with the **same inputs** (the parts of the YAML it reads, its options and the steps it depends
  on) and the **same versions of its programs** is reused. The parts are those of `hepmate status`: SARAH reads the
  definition of the model (not `parameters:` nor `points:`), SPheno the base point and `sarah.spheno.input`, Matchete
  the definition and the point of the EFT chain, and the later steps only the steps before them; the checks and the
  reports read the whole file. So a new value of a parameter reruns SPheno and what follows, not SARAH, and a comment
  reruns nothing but the checks. `--restart` forces the selected steps to be redone. A step whose program is now
  another version (for example after `hepmate get matchete --version ... --force`) runs again, and so do the steps
  after it, and so does a step whose computation HEPmate changed (see `hepmate status` below). Mathematica's own
  version is not checked.
- It stops at the first failure; with `--keep-going` it continues and skips whatever depended on the failed
  step. `check` always runs (seconds) unless `--skip check`.
- It writes `results/<Model>/all_summary.json` (status, time and main figures of every step) and
  `all_state.json` (what allows reuse). A stage that met a [known limitation](known-limitations.md) of its program
  has it in its row (`limitations`), and `all_summary.json` lists all of them, with those of the model, in
  `limitations`; `all` also prints them at the end, one `⚠ [id]` line each.

Typical times on the Scotogenic example: SARAH 3 min, SPheno 1 min, Matchete 30 s, DsixTools 25 s,
flavio 6 s, micrOMEGAs 4 s; about five minutes in total.

## The status of the chain (`hepmate status`)

> **Ask the assistant:** "I changed λ5 in `models/scoto.yaml`. What needs to be run again?"\
> **It runs:** `hepmate status models/scoto.yaml --json --lang en`, then the commands it lists, in order

```
python -m hepmate status models/<name>.yaml          # a table; --json for agents
```

Every time a stage writes results, HEPmate records in `results/<Model>/runs.json` when it ran, whether it worked,
the command, the version of HEPmate, *fingerprints* of the parts of the YAML that the stage uses, and which run of the
stage before it it read. This happens whatever started the command: a terminal, `hepmate all`, the assistant or a
button of `hepmate ui` (whose **Chain** tab shows the same table). The stages are SARAH's three outputs (SPheno code,
UFO, CalcHEP), the SPheno build, SPheno at each point (`spheno`, `spheno_<point>`, `spheno_matchete`), micrOMEGAs,
HiggsTools and Z'-explorer at each point, MadGraph (the last process run), Matchete at each point, DsixTools, flavio,
smelli, Sym2Int and the reports in `results/<Model>/report/`.

A stage is **outdated** (⚠) when, since it ran,

- a part of the YAML that it uses has changed:

  | stage | parts of the YAML |
  |---|---|
  | SARAH (all outputs) | the definition of the model: everything except `parameters`, `points`, `values`, `matchete`, `likelihood`, `fit`, `derived`, `scan`, `profile`, `labels`, `plots` and `sarah.spheno.input` / `matchete_input` / `mass_splittings` |
  | SPheno at a point | the values of that point (`parameters:` and its entry of `points:`, as HEPmate reads them), and `sarah.spheno.input` / `mass_splittings` |
  | Matchete at the point of the EFT chain | the definition, the values of the point and the `matchete:` block |
  | Matchete at another point | the definition, the values of the point and the options of `matchete:` |
  | reports | everything except `likelihood`, `fit`, `derived`, `scan`, `profile`, `labels` and `plots` |

- or a program it uses is now another version: every record keeps the versions of
  the programs the stage used, read as `hepmate doctor` reads them (SARAH for SARAH's outputs, SPheno for the build and
  the runs, micrOMEGAs, HiggsTools (with the tags of its datasets), Z'-explorer, MadGraph, Matchete, DsixTools, flavio and wilson for flavio, smelli, flavio and wilson for
  smelli; Mathematica itself is not probed), and a version that differs now outdates the stage ("SPheno changed from
  4.0.5 to 4.0.6"), and through it the stages after it;
- or HEPmate changed what the stage computes (a fix in how it writes the input of a program or reads its output,
  `STAGE_SALT` and `HASH_SALT` in `hepmate/pipeline.py`): every record keeps the salt it was made with, and a
  record with another salt is outdated ("HEPmate changed what this stage computes"), so that `status` and `all` agree
  on what is outdated;
- or a stage it depends on was run again after it, or is outdated itself: the SPheno build depends on SARAH's SPheno
  code (compiling the same code again outdates nothing), SPheno on the build, micrOMEGAs on SARAH's CalcHEP output
  and SPheno at `base`, HiggsTools and Z'-explorer on SPheno at the same point, MadGraph on the UFO and SPheno at `base`, DsixTools, flavio and smelli on Matchete at the same
  point.

Comments, the layout of the file and the way a number is written (`1e3` or `1000`) do not count. So changing λ5 in
`parameters:` outdates SPheno at `base` (and what depends on it) and the reports, but not SARAH, nor SPheno at a
named point that sets its own λ5. Other states: ✓ up to date, ✗ the last run failed, – not run (or its results were
deleted), · its program is not set up in the work folder, ? results from before HEPmate kept these records (probably
outdated when the YAML is newer than them).

For each stage that is not up to date the table gives the command that brings it up to date: the last command run for
that stage (with `--set`, `--point`… as it was; without options that need a confirmation, such as `--force`), or the
standard one; SPheno gets `--build` when its build is not up to date. Run them in the order of the table. A run with
`--set`, `--input` or `--spc` is marked as such: its results do not follow the YAML alone. Only results in the work
folder's own copies of the programs are recorded (not those of `--sarah-dir`, `--spheno-dir`...). `hepmate all` keeps
its own record (`all_state.json`) to decide what to reuse, with the versions of the programs of each stage.

## `hepmate doctor`

> **Ask the assistant:** "Which programs are installed in my work folder, and which versions?"\
> **It runs:** `hepmate doctor --json --lang en`

```
python -m hepmate doctor [--quick] [--no-save]
```

Checks that every program is installed and works, and records the versions in `workspace.yaml`.
`✓` works, `✗` configured but broken, `–` not configured (normal if you do not need that step). `--quick` does
not start Mathematica and does not write `workspace.yaml`; `--no-save` does not write it either.

## `hepmate selftest`

```
python -m hepmate selftest              # quick: analyses, SARAH model and reports of the Scotogenic, no external program
python -m hepmate selftest --full       # also matchete -> dsixtools -> flavio, against the validated values
python -m hepmate selftest --full --smelli
```

`--full` works in `results/SelfTestScotogenic/` (it does not touch your results), uses a 3 % tolerance
(`--tol`) and skips steps whose program is not configured. It takes about a minute (about a minute more with
`--smelli`). The reference values are in `hepmate/data/scotogenic_reference.json`, with the versions they were
validated with.

## JSON output

Every subcommand accepts `--json`: standard output contains one JSON object and the human text goes to the
error output. For steps the object is `{"step", "returncode", "results", "summary"}` with the step's
`summary.json`; for `all` it is the full summary; for the main check command it is the report. JSON keys
and step names are never translated; pass `--lang en` for stable messages.

## Citing what was used

> **Ask the assistant:** "Give me the BibTeX of the programs I used for `models/scoto.yaml`."\
> **It runs:** `hepmate cite models/scoto.yaml --bibtex`

`python -m hepmate cite models/<name>.yaml` lists the references of the programs that actually ran for that
model (it looks at the results folders). Without a model, or with `--all`, it lists the whole chain.
`--bibtex` prints BibTeX entries and `--json` a machine-readable list. The references of the programs ship with
HEPmate and were checked against INSPIRE (10 Dec 2026): check them again before submitting a paper. The papers of
the model itself are the INSPIRE texkeys of its `references:` block, written only when you ask for them; `--inspire` looks
them up on INSPIRE and `--reviews N` lists the most cited reviews that cite each (see
[the model format](model-format.md#references-of-the-model-references)).

The references of some programs depend on their version (`by_version` in `hepmate/data/references.json`; for now
micrOMEGAs: 5.x → the micrOMEGAs 5.0 paper; 6.x → also the 6.0 paper). `cite` takes the version from the latest run
of that step recorded for the model (`results/<Model>/runs.json`), else
the one `doctor` reads in the work folder, and says which one in a line `ℹ` (in the JSON: `versions` and `notes`).
When neither is known it lists all the references of that program and says so. A program without version ranges
always gets its whole list.

## Parameter points

Each row of `all_summary.json` has a `point` field with the name of the point. `spheno`, `micromegas`, `higgstools` and `zprime` work at
the base point, `base` (`parameters:`); `spheno_matchete`, `matchete`, `dsixtools`, `flavio` and `smelli` work at
the point of the EFT chain, `matchete.point` (a name from `points:`; `base` if there is none, and then SPheno and
the EFT chain are directly comparable). Only numbers with the same `point` can be compared: for the Scotogenic
example BR(μ→eγ) is 2.2·10⁻⁹ at `base` and 1.6·10⁻¹³ at `tev` (SPheno). A `matchete.point` written as a dictionary
(an older form) is labelled `matchete`.

The `sarah` stage of `all` runs `CheckModel[]` and generates what the chosen stages read, so that they find it
without any manual `hepmate sarah ... --run` beforehand: the SPheno code for `spheno` (and the stages that need
SPheno), the UFO model for `madgraph` (only with `--madgraph`) and the CalcHEP files for `micromegas`. So
`all --only sarah,spheno` runs only `CheckModel[]` and `MakeSPheno[]`. With no such stage chosen (`--only sarah`) it
generates what the programs that are set up need. The outputs made are recorded (`outputs` in `all_state.json`):
a later run that needs one more, with the same inputs, generates only that one.

A model without a dark-matter candidate (no new state stable by a symmetry, the "Dark symmetry" row of the checks)
gets no CalcHEP files and the `micromegas` stage is skipped, with the reason: `MakeCHep[]` can take very long on
such models (it did not end in an hour for the Zee-Babu model) and its files are only used by micrOMEGAs.
`hepmate sarah MODEL --run calchep` asks before generating them for such a model (`--yes` answers; without a
terminal, it stops and says so).
