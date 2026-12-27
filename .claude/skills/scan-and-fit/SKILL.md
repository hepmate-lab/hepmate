---
name: scan-and-fit
description: Run parameter scans, chi-square fits, profiles (regions at 1-3 sigma on a plane) and plots on a HEPmate model (SPheno, micrOMEGAs and the EFT chain with smelli per point). Use when the user asks to scan parameters, find the region allowed by data, find a point that reproduces data, or plot masses, couplings, relic density or LFV against parameters.
---

# Scans, fits, profiles and plots with HEPmate

Prerequisite: `python -m hepmate all models/<name>.yaml --json --lang en` has already built SPheno (and
`numpy`, `scipy`, `matplotlib` are installed; `doctor` shows it). For the default likelihood the work folder also
needs Matchete and smelli (as for `all --smelli`). Read `docs/scan-fit-plot.md` first.

1. Choose the parameters by their names in the Lagrangian (`lambda5`, `y_N[1,2]`, `Im(y_N[1,2])`, `M_N[1]`; the
   index order is that of `parameters:`, see `docs/model-format.md`), with sensible ranges, `log` for several
   decades; quote names with brackets. With the EFT chain (stage `smelli`) only these names work. Ask the user for
   ranges if they did not give them. Parameters fixed by the tadpole equations are not inputs. The parameters that
   are not scanned keep the values of the base point; `--point NAME` takes those of a named point (say which).
   Rules of the points (scan, fit and profile; `docs/scan-fit-plot.md`, "Rules of the points"): `--tie NAME=EXPR`
   computes a parameter from others (`"M_N[2]=2*M_N[1]"`; a scanned name that is not a parameter, such as `r` in
   `"mu_eta2=(M_N[1]/r)**2"`, is a variable of the run; expressions are real: write a complex relation as two, for `x`
   and for `Im(x)`, and use `Im(...)` inside them); `--require "M_N[1] < sqrt(mu_eta2)"` keeps only points that
   satisfy it before anything runs (parameters only); `--tune "lambda1=0.1:0.5:m(hh_1)=125.1"` solves one parameter at
   every point so that an SPheno observable takes a value (several SPheno runs per point; report `tune_failed`); to
   solve it at one point, give `--tune` with no `--param`: `scan models/<name>.yaml --point NAME --tune "..."` runs
   only the point of `--point` (base by default) — do not invent a second value or a one-row CSV for that;
   `--slha BLOCK.i[.j]` stores any entry of the spectrum (`slha:BLOCK.i.j`). Say which rules you used. A grid axis can
   have its own nodes (`"M_N[1]=200:1000:log:9"`), `"lambda5=1e-10,1e-9"` takes only those values, and `lambda5=0.3`
   fixes it at one value (scans only; with only fixed parameters the scan is one point).
2. The likelihood: smelli by default (no input needed), plus the data of the `likelihood:` block that the user
   supplies (value, sigma or limit, and the source). Never invent experimental values or take them from memory. A
   datum of the user on an observable smelli contains replaces it (HEPmate prints it). The EFT is used only where
   the lightest new state of the SPheno spectrum is above 1 TeV (`--eft-min-mass`); elsewhere there is no smelli
   χ². For a model the Matchete step cannot translate, use `--likelihood user` with the user's data. HiggsTools runs
   only with `--higgstools` (it must be set up: `doctor`); ask the user whether they want it. With it, HiggsBounds is
   a veto (`hb_allowed = 0`: no χ²) and, with smelli, HiggsSignals' `dchi2_hs` replaces smelli's `higgs` sector.
   Check `hb_excluded` and `mh_outside` in the summary: many vetoed points usually mean that SPheno's m_h is not
   125 GeV (λ1 is an input in the Scotogenic example); say so before calling a region excluded. In a scan, the EFT
   chain runs only with a stage: `--stages spheno,eft` gives flavio's predictions (LFV, neutrino observables) at
   every point without smelli (fast to start, light); `spheno,smelli` adds smelli's Δ log L. `--stages eft` alone runs
   no SPheno (validity from the heavy masses of the Lagrangian); SPheno is added by itself when something needs it.
   The runner of `eft` is DsixTools (`--runner wilson` only if the user asks); `--matching-scale lightest|heaviest|GeV`;
   `--obs` chooses flavio's observables. Points of the user with other columns (earlier results): `--from FILE.csv
   --keep-columns`, and `--output exchange/OUT.csv` writes each point as soon as it is done, original line first. Any
   scan can write such a file: `--output exchange/OUT.csv --column "m(etR)" --column omega_h2 [--output-where ...]`.
   When Z'-explorer is set up
   and the model has a second U(1), every run adds it too: `zp_allowed = 0` (largest S above 1) is a veto. Report
   `zp_excluded`, `zp_no_verdict` (Γ/M > 5 %, no search at that mass) and `zp_no_production` (no coupling to light
   quarks: S = 0 means no production, not a limit passed) from the summary; ask before using `--no-zprime`.
   A plane allowed by the searches alone (no measurement to fit): `profile ... --likelihood user` with no data in
   `likelihood:` (Z'-explorer or `--higgstools` must run): the summary has `vetoes_only` and the plot shows the
   allowed region and the excluded zones, with no best point; `zp_edge` in `best.json` is the edge S_max = 1 (a table
   of the largest allowed coupling at each mass, say). Do not add a datum that is not a measurement to make a
   profile run. Points with no verdict of Z'-explorer (above the mass range of its tables, Γ/M > 5 %, ...) are not
   vetoed, but the plots draw them as a zone of their own ("no verdict of the Z' searches"), never as allowed, and
   `zp_edge` does not cross them (`zp_no_verdict` in `best.json`): say where the searches give no verdict, and keep
   the plane inside their mass range when the question needs a verdict there.
3. Always start small: a scan of 10 points or a 4 x 4 profile with `--adapt 0`, `--json --lang en`; check `status`,
   `failed` and `eft_not_valid` before a large run. Each point with smelli costs SPheno + about 5 s (Matchete and the
   screened smelli sectors); the screening of the sectors costs `reference_points` (8) evaluations of up to a minute
   at the start. Long runs: in the background, with `--max-time` and `--resume`. `--method sobol` covers the box more
   evenly than `random`; a finished `random` or `sobol` scan gets more points with `--resume` and a larger `--points`.
   `--refine COND --refine-points N` adds points around those that satisfy a condition on the columns (a thin region:
   the density of points then means nothing). `--jobs N` (scan, profile and fit, with or without the EFT chain; about
   1.3 GB per worker with it) runs N points at the same time: use it only when the user asks for it, and say how many
   workers.
4. Commands:
   - `python -m hepmate scan models/<name>.yaml --param ... --points N [--stages spheno,micromegas,smelli] --label L --json --lang en`
   - Points the user already has (a CSV with one column per parameter, names as in `--param`, one point per row):
     `python -m hepmate scan models/<name>.yaml --from points.csv --label L --json --lang en`; the parameters not in
     the file keep the values of the point (`--point`). Everything is checked before the first point.
   - `python -m hepmate fit models/<name>.yaml --param ... [--from-scan L] [--max-evals N] --label F --json --lang en`
     (a χ² minimum, not a posterior; a local minimum is possible: repeat with another `--seed`; with `--jobs` > 1
     the path for a seed differs from `--jobs 1` but not between 2, 4 or 8 workers). The best point comes as a
     ready-to-paste `points:` block (`point_block` in the JSON, `best_point.yaml`): show it to the user; do not
     edit their YAML unless they ask, and report `not_in_block` and `warnings` if not empty.
   - `python -m hepmate profile models/<name>.yaml --x NAME=min:max[:log] --y NAME=min:max[:log] [--grid N] [--adapt 2] --label P --json --lang en`
     (regions at 1, 2 and 3 σ for two parameters; the other parameters fixed unless `--param` profiles them, which
     is about 40 times more expensive)
   - `python -m hepmate plot models/<name>.yaml <label> ...` (a profile: its regions by default; a scan or fit:
     `--contours --x --y`, or scatter `--x --y --color`, `--hist`); PNG, PDF or SVG inside the work folder.
     Layers on a plane: `--iso COLUMN[=levels]`, `--mark POINT`, `--overlay PROFILE`, `--curve FILE` (curves only
     from the user, with their source). `--corner` with `s1,f1` for N parameters (say that the regions of a corner
     plot from a coarse sampling come out smaller than they are).
   - Figures for a paper: write them in the `plots:` block of the YAML (`--style paper` is its default) and run
     `python -m hepmate plot models/<name>.yaml --figures --json --lang en`; `figures.json` records the command and
     the sources of each figure. Show the user the block you wrote.
   - Making a paper figure illustrate the data is your job and your judgment, not only when asked. HEPmate's own
     drawing (`docs/scan-fit-plot.md`, "Styles") is deterministic: the paper style draws the 1, 2, 3 σ contours as
     lines with a faint tint inside 1 σ, from a smooth fine grid (`--fill`, `--no-smooth` change that). For each
     plane of a paper, give its figure `export: true` in `plots:` (or `--export exchange/<name>`), run `--figures`,
     look at `exchange/<name>.png`, and edit `exchange/<name>.py` (and `exchange/hepmate.mplstyle`) with any
     matplotlib code: add what you think helps a reader (names of regions, arrows, callouts, a highlighted point or
     line, shading between drawn levels, a box with the fixed parameters, an inset, palette, layout). Helpers in its
     section "annotations": `python <name>.py --layers` lists the layers (`chi2`, `zone:eft`, `iso:<column>`, ...)
     with their levels; `text`, `arrow`, `box`, `shade(layer, below=/above=, label=)` and `spot(layer, ...)` (a free
     place inside a region for its name). Run `python <name>.py` in `exchange/` and look at the result again.
   - The data stay HEPmate's: lines, regions, points and numbers only from the export, the YAML or the user. No
     levels, smoothing or interpolation of your own, no layer left out, nothing from elsewhere; shade only at levels
     the figure draws (another level: add it with `--iso` and export again); a limit from a paper is a `--curve`
     with its source. Fixed parameters for a box: `--layers` prints them (the values at the run's point, e.g. `tev`,
     not necessarily `parameters:`). A new `--export` or `--figures` keeps the edited script and gives it the new data: look at
     the figure again, since a text or arrow at fixed coordinates does not move with the data (`spot` does).
   - Show the user `exchange/<name>.pdf` and list what you added, as your choices, so that they can keep or drop
     each one. HEPmate's version stays in `results/<Model>/figures/`.
5. Decays: every row has `width(<label>)` of each particle with a DECAY block. A branching ratio is a column only
   when asked for: `--decay "BR(25->22,22)"` (PDG codes or labels of block MASS, `VWp^*` for an antiparticle; the
   order of the products does not matter), or when `likelihood:` or `derived:` name it. A channel that SPheno does
   not print is 0 (below its threshold `SPHENOINPUT 12`), not a computed zero: say so if it matters.
6. Labels: before plotting for a paper, add a `labels:` block to the model YAML (column -> LaTeX, single quotes,
   no `$`) with the notation of the model's Lagrangian. Tell the user you invented them and that they should check.
7. Report from `points.csv`, `best.json`, `screening.json` and the plots: the likelihood used, the smelli sectors kept
   and the observables replaced, the number of points or nodes, how many failed and how many had no valid EFT, the
   warnings of `best.json`, and how many points have `mass_shift` above the tolerance (there SPheno and the EFT chain do not describe the same heavy states: say so next to any number from those points). With smelli alone (`allowed_region_only`) speak of regions excluded at n σ, not of a best
   fit; say that smelli contains no dark-matter data and no direct searches. Quote `all_sectors` (the best point
   with every sector) when it differs. χ²/dof only if given (only for `--likelihood user`).
8. Never delete or overwrite a scan, fit or profile; use a new `--label`.
