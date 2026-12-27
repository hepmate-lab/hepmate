# Everything HEPmate does

The features of HEPmate, grouped by what you want to do, each with the command that does it and the page that
explains it. Every option of every command is in [commands](commands.md).

## Describe a model

| Feature | Command or key | Page |
|---|---|---|
| A model in one YAML file: gauge groups SU(N) and U(1), global symmetries Z_N and U(1), fields as left-handed Weyl spinors or scalars (real or complex, any number of generations), the Lagrangian term by term | `models/<name>.yaml` | [model format](model-format.md) |
| Explicit contractions of large SU(2) multiplets, checked numerically (invariant, non-zero, independent) | `contraction:` of a term | [model format](model-format.md#large-su2-multiplets-and-explicit-contractions) |
| Symmetric and antisymmetric coupling matrices found from the representations, or declared | `sarah.couplings.<c>.symmetry` | [model format](model-format.md#the-parameter-point-parameters) |
| The parameter point in the names of the Lagrangian, complex values, matrices; HEPmate derives the SPheno input and the point of the EFT chain | `parameters:` | [model format](model-format.md#the-parameter-point-parameters) |
| Named points with only what changes | `points:`, `--point NAME` | [model format](model-format.md#named-points-points) |
| Names of the SU(2) components in the reports | `components:` of a field | [model format](model-format.md#fields) |
| The papers of the model as INSPIRE texkeys | `references:` | [model format](model-format.md#references-of-the-model-references) |
| Expert choices for SARAH, SPheno and Matchete (names, PDG codes, tadpole parameters, decays, matching scale) | `sarah:`, `matchete:` | [model format](model-format.md#the-sarah-and-matchete-blocks) |
| Example models (the SM, Scotogenic, inert doublet, singlet scalar dark matter, two-Higgs-doublet models, type-II seesaw, Zee, a leptoquark, vector-like leptons, a B−L Z′, DarkBS, a 7-plet, ...) | `examples/` | [model format](model-format.md) |

## Check a model, without external programs

| Feature | Command | Page |
|---|---|---|
| Gauge anomalies (SU(N)³, SU(N)²·U(1), U(1)³, gravitational, Witten) | `hepmate MODEL.yaml` | [checks](check.md) |
| Invariance of every term (Lorentz, gauge, global), with what is violated | `hepmate MODEL.yaml` | [checks](check.md) |
| Allowed terms missing from the Lagrangian, and missing independent contractions, up to any dimension | `hepmate MODEL.yaml --max-dim N` | [checks](check.md) |
| Accidental symmetries; symmetries left by the VEVs; dark symmetries, stable states and dark-matter candidates | `hepmate MODEL.yaml` | [checks](check.md) |
| Lepton and baryon number: conserved or broken, by which terms; the Weinberg operator; proton-decay operators | `hepmate MODEL.yaml` | [checks](check.md) |
| Neutrino masses: the lowest order (tree, one or two loops) and the minimal diagram | `hepmate MODEL.yaml --loops N` | [checks](check.md) |
| Scalar potential: bounded from below and perturbative unitarity | `hepmate potential MODEL.yaml` | [checks](check.md) |
| Tree-level ρ parameter; discrete anomalies (Ibáñez–Ross); N, E, E/N and N_DW of a Peccei–Quinn U(1) | `hepmate MODEL.yaml` | [checks](check.md) |
| One-loop running of the gauge couplings: kinetic mixing, Landau poles, crossings | `hepmate rge MODEL.yaml` | [checks](check.md) |
| Reports: Markdown, a full LaTeX report, and the LaTeX tables for a paper, compiled to PDF on request | `--out`, `--tex`, `--paper`, `--pdf` | [checks](check.md#reports) |
| The operators allowed by the symmetries with an independent code (Sym2Int and GroupMath), compared with the checks; operators of higher dimension with their number of parameters | `hepmate sym2int MODEL.yaml --max-dim N` | [Sym2Int](steps/sym2int.md) |

## Run the programs of the chain

| Feature | Command | Page |
|---|---|---|
| SARAH model files from the YAML (mixing, Goldstones, PDG codes and tadpoles chosen by HEPmate), `CheckModel[]`, a tree-level validation of large multiplets, and the code for SPheno, CalcHEP and UFO | `hepmate sarah` | [SARAH](steps/sarah.md) |
| A SARAH model compared with a hand-made one, structural and informative differences apart, couplings paired by their terms | `hepmate compare` | [SARAH](steps/sarah.md#comparing-with-a-hand-made-implementation) |
| Spectrum, decays and low-energy observables with SPheno, the input written from `parameters:` and the switches the later steps need set | `hepmate spheno --build --run` | [SPheno](steps/spheno.md) |
| Checks of every spectrum: Goldstones with a mass, light bosons, the SM inputs, the CKM matrix with vector-like quarks; imposed mass splittings | `hepmate spheno --run` | [SPheno](steps/spheno.md#checks-of-the-spectrum) |
| Relic density, annihilation channels, direct detection and the comparison with the xenon limits of micrOMEGAs | `hepmate micromegas` | [micrOMEGAs](steps/micromegas.md) |
| LHC searches for new scalars (HiggsBounds), the 125 GeV Higgs measurements (HiggsSignals), invisible Higgs decays | `hepmate higgstools` | [HiggsTools](steps/higgstools.md) |
| LHC searches for a Z′ (jj, bb, tt, ee, μμ, ττ, WW, Zh) | `hepmate zprime` | [Z'-explorer](steps/zprime.md) |
| Parton-level cross sections at the LHC | `hepmate madgraph --process "..."` | [MadGraph](steps/madgraph.md) |
| One-loop matching onto the SMEFT (dimensions 5 and 6), resumable, several points in one kernel | `hepmate matchete` | [Matchete](steps/matchete.md) |
| SMEFT and LEFT running and matching | `hepmate dsixtools` | [DsixTools](steps/dsixtools.md) |
| Flavor observables with their SM prediction, with DsixTools or wilson as the runner | `hepmate flavio` | [flavio](steps/flavio.md) |
| The global likelihood of flavor and electroweak data against the SM | `hepmate smelli` | [smelli](steps/smelli.md) |

## Run the whole chain and keep track of it

| Feature | Command | Page |
|---|---|---|
| Every step in dependency order, reusing what was done with the same inputs and program versions | `hepmate all` | [pipeline](pipeline.md#hepmate-all) |
| Which stages are up to date, outdated (and why) or not run, with the command that updates each | `hepmate status` | [pipeline](pipeline.md#the-status-of-the-chain-hepmate-status) |
| Known problems of the programs that can affect a model, by their identifiers, before and after a run | `hepmate status`, `check` | [known limitations](known-limitations.md) |
| References of HEPmate, of the programs that ran (by version) and of the model; BibTeX; lookups on INSPIRE with the most cited reviews | `hepmate cite` | [pipeline](pipeline.md#citing-what-was-used) |
| JSON output of every command, for programs and agents | `--json` | [pipeline](pipeline.md#json-output) |

## Explore the parameter space

| Feature | Command | Page |
|---|---|---|
| Scans: random, Latin hypercube, Sobol, grid, or your own points from a CSV file; extended and resumed | `hepmate scan` | [scans, fits and plots](scan-fit-plot.md#hepmate-scan) |
| At every point: SPheno, micrOMEGAs, the EFT chain with flavio's predictions or smelli's likelihood, HiggsTools and Z'-explorer | `--stages` | [scans, fits and plots](scan-fit-plot.md#what-is-computed-at-each-point) |
| Widths and branching ratios, SPheno entries and derived quantities as columns | `--decay`, `--slha`, `derived:` | [scans, fits and plots](scan-fit-plot.md) |
| Relations between parameters, conditions checked before a point runs, a parameter solved at every point for an observable | `--tie`, `--require`, `--tune` | [scans, fits and plots](scan-fit-plot.md#rules-of-the-points-relations-conditions-slha-columns-tuning) |
| More points where a condition holds; an output CSV file of your own columns | `--refine`, `--output` | [scans, fits and plots](scan-fit-plot.md#hepmate-scan) |
| χ² minimum (differential evolution or Nelder–Mead), with the best point as a `points:` block | `hepmate fit` | [scans, fits and plots](scan-fit-plot.md#hepmate-fit) |
| Regions allowed at 1, 2 and 3 σ on a plane, with the other parameters minimized and an adaptive grid | `hepmate profile` | [scans, fits and plots](scan-fit-plot.md#hepmate-profile) |
| The likelihood: smelli, your data (limits, Gaussian measurements), HiggsSignals, and vetoes from HiggsBounds and the Z′ searches | `likelihood:` | [scans, fits and plots](scan-fit-plot.md#the-likelihood) |
| Many points at the same time | `--jobs N` | [scans, fits and plots](scan-fit-plot.md#parallel-evaluation---jobs-n) |
| Plots of scans, fits and profiles: points colored by a column, histograms, regions with iso-lines, marked points, overlays, curves of papers, corner plots; a diagnostic and a paper style | `hepmate plot` | [scans, fits and plots](scan-fit-plot.md#hepmate-plot) |
| Figures for a paper kept in the YAML and drawn again in one command; an editable matplotlib script of a figure | `plots:`, `--figures`, `--export` | [scans, fits and plots](scan-fit-plot.md#figures-for-a-paper-plots) |

## Calculate around a result

| Feature | Command | Page |
|---|---|---|
| Arithmetic, linear algebra (Takagi factorization included), integrals with Feynman parameters, roots, special functions, A0, B0 and C0, with numbers read straight from the result files | `hepmate calc` | [calculations](calc.md) |

## Work with an assistant

| Feature | Command | Page |
|---|---|---|
| HEPmate's own assistant in the browser, with any local or cloud language model: chat, jobs, the status of the chain, results, plots, reports, the model file, saved conversations, attached files, seven languages | `hepmate ui` | [the assistant](assistant.md) |
| The app on your phone, with the programs on your computer: the same conversation on both, with an optional password | `hepmate ui`, `hepmate ui --set-password` | [the assistant](assistant.md#from-your-phone) |
| The same assistant in a terminal | `hepmate chat` | [the assistant](assistant.md) |
| A guide for the first run: a language model, the physics programs, an example model | `hepmate ui` | [the assistant](assistant.md#the-first-run) |
| A test of whether a language model follows HEPmate's rules | `hepmate aptitude` | [the assistant](assistant.md#the-aptitude-test-hepmate-aptitude) |
| Work folders for Claude Code and Codex, with instructions, skills and permission rules | `hepmate install` | [how to use HEPmate](usage.md) |
| Several models in parallel, one subagent each, and a reviewer of the report, when you ask for them (Claude Code and Codex) | `.claude/agents/`, `.codex/agents/` | [how to use HEPmate](usage.md#several-agents-at-the-same-time) |

## Install and keep things in order

| Feature | Command | Page |
|---|---|---|
| One line installs HEPmate on Linux, macOS and Windows (inside WSL), with a launcher for the app | `install.sh`, `install.ps1`, `hepmate install` | [install](install.md) |
| Update and remove | `hepmate update`, `hepmate uninstall` | [install](install.md#updating-and-removing) |
| Download a physics program, choosing its version, with checksums, also from sites that only let browsers through | `hepmate get` | [install](install.md#the-physics-programs-hepmate-get) |
| A work folder with private copies of the programs, where nothing is written outside it; your own installations added | `hepmate init` | [workspace](workspace.md) |
| Which programs work, and their versions | `hepmate doctor` | [pipeline](pipeline.md#hepmate-doctor) |
| A self-test of HEPmate against stored reference values | `hepmate selftest` | [pipeline](pipeline.md#hepmate-selftest) |
| Delete generated results, always listed first | `hepmate clean`, `hepmate reset` | [workspace](workspace.md#cleaning-and-resetting) |
| Bring the work folder of an older version up to date | `hepmate migrate` | [workspace](workspace.md#work-folders-of-older-versions-hepmate-migrate) |
| The interface in English, Spanish, German, French, Italian, Japanese or Chinese | `--lang`, `HEPMATE_LANG` | [overview](index.md#language-of-the-interface) |

## Know what to trust

| Feature | Page |
|---|---|
| What each step has been checked against (analytic results, other programs, published models) | [validation](validation.md) |
| The known problems of the programs, each with an identifier, what HEPmate does about it, and the warnings | [known limitations](known-limitations.md) |
| What is planned | [roadmap](roadmap.md) |
