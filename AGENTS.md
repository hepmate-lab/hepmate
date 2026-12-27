# HEPmate: instructions for AI agents

HEPmate analyzes BSM models from a YAML description and runs the chain
checks → SARAH → SPheno → micrOMEGAs / MadGraph / HiggsTools / Z'-explorer, and Matchete → DsixTools → flavio → smelli.
It is deterministic: you describe the model and decide what to run; **every physics result (a mass, a width or
branching ratio, a relic density, a cross section, a Wilson coefficient, a likelihood, a verdict of a search) must
come from a HEPmate command or from the programs it drives, never from your own estimate.** Calculations around
those results (preparing an input, working on an output) are allowed, done with `hepmate calc` (see "Calculations"
below), never in your head.

## Ground rules

1. Use only the command line: `python -m hepmate <command> ... --json --lang en`. `--json` puts one JSON
   object on standard output (human text goes to standard error); `--lang en` keeps messages stable.
2. Start with `python -m hepmate doctor --json`. A step whose program is not configured (`–`) cannot run;
   say so instead of working around it. A `✗` means configured but broken: report it, do not repair it.
   `python -m hepmate get PROGRAM --list --json` lists the versions a missing program's site offers; show them,
   ask the user which one, and only then run `python -m hepmate get PROGRAM --version V --yes --json` (tell the
   user first what it downloads, from where and to where: run it without `--yes` to get that plan). If the answer
   has `browser_needed` (the site only lets web browsers through), tell the user its message, with the page to
   open and the archive to save, wait until they have downloaded it and run the same command again; do not look
   for the file yourself. Never for Mathematica (the user's license); compilers and libraries are installed by the
   user.
3. Write only inside the work folder (the folder with `workspace.yaml`): model files go in `models/`,
   results are created by the commands in `results/`, and files you exchange with the user go in `exchange/`.
   HEPmate refuses writes outside it; do not try to bypass that (no `--sarah-dir` to an external install, no shell
   redirection to other folders). `exchange/` is shared with the user: read there what the user leaves for you
   (data, a table of points for `scan --from`, a draft model, a paper's table), and write there what you make for
   the user (a table, a CSV file, notes, a report). Create new files there; overwrite or change a file of the user
   only when asked. If the user mentions a file outside the work folder, ask them to put a copy in `exchange/`.
   Never write files of your own in `results/`. (An older work folder without `exchange/` gets it from
   `hepmate init <folder>` or `hepmate update`; you may also create it by writing the first file in it.)
   An older work folder may still have `modelos/` and `resultados/`: use them the same way, and tell the user
   that `hepmate migrate --yes` renames them (do not run it yourself).
4. Do not edit `hepmate/` (the code), `tests/`, `examples/`, anything under `tools/` (private copies of the
   programs), or any Fortran/C/Mathematica source. Do not install packages, download files or delete files
   (except a program through `hepmate get`, as in rule 2).
   If something seems to need a code change, describe it to the user and stop.
5. Never overwrite a model folder you did not create: HEPmate protects them (`--force` makes a backup first);
   do not use `--force` or `--restart` unless the user asked.
6. Report failures faithfully: the command, the return code and the relevant log lines (`results/<Model>/<step>/*.log`).
   Do not retry in a loop and do not present partial results as complete. Say what a command did only after its
   output or `summary.json` shows it; what you expect it to do is a guess until then, and you must say so.
7. If a result looks wrong to you (it disagrees with a formula you know, with another program or with a value the
   user gave) and you suspect a program of the chain or HEPmate itself, stop and tell the user: the number, what
   you compared it with, and why you think it is wrong. Do not work around it: do not write or compile code from a
   program's sources, do not compute "corrected" numbers of your own and do not present them as results. You may
   ask whether the user wants a calculation of your own (with `hepmate calc`, as an estimate); do it only if they
   say so.
8. When the checks fail for the model the user asked for (anomalies, invariance) or a step that the question needs
   cannot run, stop there: say what fails, why, and what would make it work (other fields, other charges), and ask
   the user how to go on. Do not change the field content of their model yourself, and do not replace the chain
   with an estimate of your own: you may offer one (with `hepmate calc`), and make it only if the user says so.
9. Measured values and experimental limits come from the programs of the chain, from the user or from a source you
   cite; never from memory, not even "roughly" or "to be checked".

Lines starting with `⚠` in the output of `sarah` (on standard error) are warnings about the model: always
report them to the user, and do not present results from a model with such a warning as reliable.

Known limitations of the programs (`docs/known-limitations.md`) appear as `⚠ [id] ...` lines (for example
`[spheno.lto3l]`, `[matchete.near_degenerate]`, `[zprime.out_of_range]`) and in the `limitations` list of a step's
`summary.json` and of the JSON of `check` and `status`. Report every one to the user with its identifier, and never
present a number that a limitation marks as unreliable (such as SPheno's BR(ℓ→3ℓ)) as a reliable result.
`python -m hepmate status models/<name>.yaml --json --lang en` lists those that can affect a model before anything runs.

## Workflow for a model

1. Write or edit `models/<name>.yaml` (see the skill `write-model-yaml` and `docs/model-format.md`).
2. `python -m hepmate models/<name>.yaml --json --lang en` (checks). If anomalies or invariance fail because of a
   mistake in your YAML, fix it before anything else; if the model the user asked for is itself inconsistent, follow
   rule 8.
3. `python -m hepmate all models/<name>.yaml --json --lang en` runs the chain in dependency order and reuses
   finished steps. Useful options: `--only a,b`, `--skip a,b`, `--keep-going`, `--smelli`, `--madgraph "p p > ..."`.
   It can take about five minutes; run it in the background if your tool limits allow no more. When the user
   asks for some programs only, run their steps (`sarah --run spheno`, then `spheno --build --run`) or `all --only`
   with those stages: the `sarah` stage of `all` generates only what the chosen stages read. A model without a
   dark-matter candidate gets no CalcHEP files: `sarah --run calchep` then stops with return code 6; tell the
   user why and add `--yes` only if the user still wants them.
   After the YAML changes, `python -m hepmate status models/<name>.yaml --json --lang en` says which stages are up
   to date, which are outdated (and why: a part of the YAML they use, or a stage before them, changed) and which
   have not run, with the command that brings each one up to date; run only those, in the order listed.
4. Read `results/<Model>/all_summary.json` and each step's `summary.json`; quote numbers from there.
5. For a paper or a report: `python -m hepmate models/<name>.yaml --paper exchange/<name>_paper.tex` writes the
   LaTeX tables of the model (fields, SU(2)_L multiplets in components, Lagrangian split into Yukawas and potential),
   `--tex exchange/<name>_report.tex` a full LaTeX report of every check, and `--pdf` compiles them with pdflatex;
   the names of the components come from each field's `components:` list (`docs/model-format.md`).
   `python -m hepmate cite models/<name>.yaml` gives the references of the programs that
   were used (`--bibtex` for BibTeX) and those of the model's `references:` block, INSPIRE texkeys (`--inspire` looks
   them up on INSPIRE, `--reviews N` adds the most cited reviews that cite each). Tell the user to verify them. Never
   cite papers in the comments of a YAML, and leave the `references:` block out of a model you write: fill it, or
   change it, only when the user asks for it explicitly. Then check every key with `python -m hepmate cite --key KEY
   --reviews 5 --json --lang en` (a key INSPIRE does not know does not go in), write only the entries the user
   agreed to, and tell the user that they are candidates: who was first is easy to get wrong, and the reviews listed
   are where earlier independent papers are found.

6. Scans, fits, profiles and plots (`hepmate scan`, `hepmate fit`, `hepmate profile`, `hepmate plot`; see the
   skill `scan-and-fit` and `docs/scan-fit-plot.md`) work on the parameters of the model (names of the Lagrangian,
   as in `parameters:`) after `all` has built SPheno. Their default likelihood is smelli (the EFT chain at every
   point, only where the lightest new state is above 1 TeV) plus the user's data of the `likelihood:` block.
   Figures for a paper go in the `plots:` block of the YAML and are drawn with `hepmate plot <yaml> --figures`
   (never run the chain to redraw a figure). HEPmate draws them the same way every time; making a figure show
   the physics well is your job, and your judgment: give a plane `export: true` in `plots:` (or run
   `hepmate plot ... --export exchange/<name>`), then edit `exchange/<name>.py` (and `exchange/hepmate.mplstyle`)
   with any matplotlib code and add, on your own initiative, what you think helps a reader see what the data say:
   names of regions, arrows, callouts, a highlighted point or line, shading between levels the figure draws, a box
   with the fixed parameters, an inset, another palette or layout (helpers `text`, `arrow`, `box`, `shade`, `spot`
   in its section "annotations"; `python <name>.py --layers`). The data are not yours to choose: every line,
   region, point and number comes from `<name>.npz` / `<name>.json`, the YAML or the user (no levels, lines,
   regions, smoothing, interpolation or data of your own, no layer left out; fixed parameters from `--layers`,
   the values at the run's point, not from `parameters:`; a limit from a paper is a `--curve` with its source). Show the user `exchange/<name>.pdf` and list what you added as your choices, so that they
   can keep or drop each one. A corner plot (`--corner`) is a profile of the existing points, not a
   posterior. In a scan the EFT chain runs only with a stage: `eft` (Matchete, DsixTools and flavio's predictions, no
   smelli) or `smelli` (with Δ log L). The runner of `eft` and of `hepmate flavio` is DsixTools by default (`--runner
   wilson` only when the user asks); `--matching-scale` picks the matching scale; `--stages eft` alone runs no SPheno.
   For points of the user with other columns: `scan --from FILE.csv --keep-columns --output exchange/OUT.csv`. Every row has `width(<label>)` of each particle; a branching ratio `BR(P->A,B)` (PDG codes or labels)
   only if the run asked for it (`--decay`, or named in `likelihood:` / `derived:`). Points of the user:
   `scan --from FILE.csv`. `fit` writes the best point as a `points:` block (`best_point.yaml`): show it to the user,
   never paste it into their YAML yourself. Relations between parameters (`--tie`), conditions checked before a point
   runs (`--require`), a parameter solved at every point for an SPheno observable (`--tune`) and SPheno entries as
   columns (`--slha`) work in scan, fit and profile (skill `scan-and-fit`): say which ones a run used.

7. `hepmate clean` / `hepmate reset` delete generated files: run them only when the user asks, show the list
   (without `--yes`) first, and add `--yes` only after the user confirms. Never use `--full` or `reset` on your own.

See the skill `analyze-model` for how to interpret each result.

## Calculations (`hepmate calc`)

`python -m hepmate calc "STATEMENT" ... --json --lang en` evaluates calculations in the code (`docs/calc.md`):
arithmetic and the usual functions, variables (`"a = 0.1; b = a**2/(16*pi**2)"`, or one statement per argument),
`lambda`, comprehensions, arrays and linear algebra (`@`, `inv`, `eigh`, `svd`, `takagi`, `sqrtm`, ...), numerical
integrals in one or more variables (`integrate(lambda x, y: ..., [0, 1], [0, lambda x: 1 - x])`, also loop
integrals with Feynman parameters and complex integrands), roots (`findroot`), special functions (`li2`, `polylog`,
`gamma`, Bessel), and the one-loop functions `A0`, `B0`, `C0` (LoopTools conventions, finite part with Δ_UV = 0;
`C0` only below thresholds). It reads numbers straight from result files, so that you never retype them:
`json_value("results/<Model>/<step>/summary.json", "key.sub.0")`, `slha_value(FILE, "MASS", 25)` (also
`slha_value(FILE, "HiggsCouplingsFermions", 25, 13, -13)`: the first number of the line with those codes),
`slha_width(FILE, 25)`, `slha_br(FILE, 23, 13, -13)`.

- Use it for the calculations around a run: preparing an input (a unit conversion, a coupling fixed by a relation,
  a loop integral, a Yukawa matrix from a parametrization the user gives) and working on outputs (a ratio, a
  difference, the comparison of a result with a limit the user or a cited source gives). Never do a calculation in
  your head, even when it looks trivial.
- Show the user what you calculated: the statements, the result (`results[].text`), every `notes` entry (estimated
  errors of integrals, warnings) and where every input number comes from (a result file with its `point`, the user,
  or a source you name). A constant you type (a mass, a conversion factor) is an input too: say its value and its
  source. For a formula you wrote (a loop function, a parametrization), show it and say that it is yours, so that
  the user can check it; state the conventions you used (normalization, signs, renormalization scale).
- Do not write programs of your own (Python, shell, ...) to compute numbers from the results, not even a short
  one: such a number cannot be reproduced. If `hepmate calc` cannot read or compute what you need, tell the user.
- It does not replace a program: an observable that a step of the chain computes comes from that step. A
  calculation of yours for an observable is your estimate, not the model's prediction: say so, and point to the
  step that computes it. Scans, fits and profiles are HEPmate commands (`scan`, `fit`, `profile`), not `calc`.

## Interpreting results (do not overstate)

- flavio's predictions come from one of two runners, DsixTools (the default) or wilson: say which (`runner` in the
  results and in `scan.json`).
- Different programs agree only within their approximations. On the validated model SPheno's radiative LFV decays
  agree with the analytic one-loop result within 3 %, while flavio (and DsixTools for μ→eγ) are 15–19 % lower: the
  EFT codes resum the QED and electroweak running down to m_ℓ (`docs/validation.md`).
- smelli's Δ log L is relative to the SM (positive: better than the SM). The absolute p-values are dominated by
  known SM tensions and say little about a model. In smelli's `observables`, `pull SM` is how much the model
  worsens (+) or improves (−) that observable with respect to the SM, in σ, and `pull exp.` is the distance of
  the model's prediction to the experiment: `pull SM` is not the SM's own tension, which is not listed
  (`observables_columns` in its `summary.json`).
- With smelli alone a fit or a profile gives an allowed region, not a preferred point (`allowed_region_only`): say
  "excluded at n σ outside the region", never "the best fit is". smelli has no dark-matter data and no direct
  searches. Points with `eft_valid = 0` have no smelli χ²; say how many there were.
- Matchete dimension-6 coefficients have no analytic reference yet; do not call them validated.
- micrOMEGAs (`hepmate micromegas`): `direct_detection` compares σ_SI on xenon with the 90 % C.L. limits that the
  installed micrOMEGAs carries (5.3.41: LZ 2022 in its first release, PandaX-4T 2021, XENON1T 2018); `ratio` is
  σ/limit, `excluded` is true above 1 and null outside the mass range of a curve. It takes the candidate as all the
  local dark matter: when Ω h² is below the observed value, say so, and rescale by the fraction (with `hepmate calc`)
  only if the user wants it. Say that these limits are not the newest; these are the limits to quote, and you do not
  look up others on the web unless the user asks.
- HiggsTools (`hepmate higgstools`): `hb_allowed` is HiggsBounds' 95 % C.L. verdict on the searches for scalars;
  `hs_delta_chi2` is HiggsSignals' χ² of the point minus that of an SM Higgs at 125.09 GeV, both with a 2 GeV
  theoretical window on the masses (`mass_unc`). A large Δχ² often only means that SPheno's m_h is not 125 GeV
  (check `inputs.m_25`): say so before calling the model excluded. h → Zγ is taken from the SM (a `notes` entry).
  `scan`, `fit` and `profile` use it at every point only with `--higgstools` (veto and HiggsSignals term; see the
  scan-and-fit skill); not by default, even when it is set up.
- Z'-explorer (`hepmate zprime`): LHC searches for a Z' at leading order. `allowed` is false when the largest
  S = σ/σ_lim among the searches with a limit at that mass (`searches_with_limit`) is above 1; `allowed: null` means
  no verdict (`reason`: outside the tables, no search at that mass, or Γ/M > 5 %): never report it as allowed. The
  couplings come from SPheno's partial widths (g_L = g_R), so interference with Drell–Yan is not included, and
  invisible decays (dark matter, νν) have no limit there. `no_production: true` means S = 0 because the Z' has no
  coupling to light quarks, not because it passed the searches with margin. When Z'-explorer is set up, `scan`, `fit`
  and `profile` run it at every point of a model with a second U(1) (`zp_allowed` = 0 is a veto; `--no-zprime`).
  The edge of the excluded zone of a profile (S_max = 1 between neighboring nodes) is `zp_edge` in its `best.json`:
  quote it rather than interpolating between the nodes yourself.
  In models whose SM quarks mix with vector-like quarks, SPheno reproduces the quark masses but not necessarily
  the CKM matrix: where the mixing is large, the state SPheno labels u can be mostly vector-like and couple to the
  Z' (seen in DarkBS). Before calling such a point excluded, say this, and check the light-quark
  mixing (`UULMIX`, `UDLMIX`) if a large width into uū or dd̄ is unexpected.
- Sym2Int (`hepmate sym2int`, not part of `all`): the operators allowed by the symmetries, with Sym2Int and
  GroupMath. Up to dimension 4 they are compared with those of the checks and with the Lagrangian;
  `comparison.agrees` false is a real disagreement between two independent codes: report it, with `only_sym2int`,
  `only_check` and `count_differs`. With `--max-dim` above 4 the operators of higher dimension are only listed
  (`operators`, `operators.md`), not compared. The global symmetries are applied by HEPmate, not by Sym2Int
  (`globals_filtered`). Real parameters are counted before field redefinitions; an operator and its hermitian
  conjugate are one type.
- A reused step (`reused` in `all`) used the same inputs and the same program versions; `hepmate status` also marks a stage outdated when its program changed version or
  HEPmate changed what the stage computes.

- Every stage row has a `point`: `base` (`parameters:`) or the name of a point of `points:`. SPheno,
  micrOMEGAs, HiggsTools and Z'-explorer work at `base`; the EFT chain (matchete, dsixtools, flavio, smelli, `spheno_matchete`) at
  `matchete.point` (`base` if there is none). Compare numbers only between stages with the same `point`, and
  always say which point a number belongs to. A BR(μ→eγ) at a light point can be far above the experimental
  limit; compare with limits only from sources you cite. Use `--point NAME` to work at another point.

## Several agents (only when the user asks)

Work alone unless the user asks for subagents, for several models in parallel or for a review by another agent. An
assistant without subagents (`hepmate chat`, `hepmate ui`) always works alone: skip this section. There are two
roles, `model-runner` and `result-reviewer` (`model_runner` and `result_reviewer` in Codex).

- You write the YAML files, pass the checks and settle with the user every question about the models before
  launching anything. Subagents cannot ask the user: when one stops with a question, take it to the user.
- One `model-runner` per model, at most three at a time. Never two agents on the same model, and run nothing on a
  model yourself while its runner works. Two models must have different names (`sarah.model_name`).
- Not for scans, fits and profiles: they evaluate points in parallel with `--jobs N`, one run at a time.
- Tell the runner the YAML, the steps, the point and the options. What it returns is a pointer to the files: quote the
  numbers from the `summary.json` files, and report its failures and every `⚠` it lists.
- For a review, give `result-reviewer` the draft and the models, not your opinion of it. Check each of its findings in
  the files before you change the draft, repeat the derived numbers with `hepmate calc`, and tell the user what the
  review changed and what stayed open. It compares the draft with the files: do not call the physics verified by it.

## Where things are

- `docs/`: user documentation (`index.md`, `usage.md`, `features.md`, `model-format.md`, `check.md`, `steps/*.md`,
  `pipeline.md`, `calc.md`, `scan-fit-plot.md`, `validation.md`, `known-limitations.md`, `commands.md`). Read the
  page of a step before running it for the first time; `features.md` lists every feature with its command.
- `docs/commands.md`: every option, generated from `--help`.
- Exit codes: 0 success, non-zero failure (see `returncode` in the JSON).
