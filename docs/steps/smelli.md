# smelli

Global likelihood of the flavour and electroweak data against the Standard Model, for the SMEFT Wilson
coefficients computed by `matchete`.

> **Ask the assistant:** "Is `models/scoto.yaml` better or worse than the SM in the flavour and electroweak data?"\
> **It runs:** `hepmate all models/scoto.yaml --only matchete,smelli --smelli`, or
> `hepmate smelli models/scoto.yaml --include lfv --include ewpt`\
> **Results:** `results/<Model>/smelli/summary.json` (Δ log L global and per sector, the observables that change
> most)

## Usage

```
python -m hepmate smelli model.yaml                       # all sectors (about 1 minute for the Scotogenic)
python -m hepmate smelli model.yaml --include lfv --include ewpt
```

It uses the same Warsaw coefficients as `flavio` and the Python of `--flavio-python`, which must also have
`smelli`. Results in `results/<Model>/smelli/`.

- Output: $\Delta \log L = \log L(\text{model}) - \log L(\text{SM})$, global and per smelli sector (`lfv`, `ewpt`, `eeww`, `lept`,
  `higgs`, `zlfv`, `bqnunu`... and the fast likelihoods `fast:quarks`, `fast:leptons`), with
  $\Delta\chi^2 = -2\, \Delta \log L$. Positive: the model fits better than the SM; negative: worse.
- It also lists the observables the model changes most with respect to the SM (largest |pull SM|; `observables`
  in `summary.json`, with the meaning of each column in `observables_columns`). `theory` is the prediction of the
  model. `pull SM` is smelli's sign(Δχ²)·√|Δχ²| of that observable between the model and the SM: positive, the
  model fits it worse than the SM; negative, better. It is **not** the SM's own pull from the experiment, which
  is not listed. `pull exp.` is the distance of the model's prediction to the experiment and includes tensions
  the SM already has, which is why the list is not sorted by it. Example: an observable with `pull exp.` 4.1 and
  `pull SM` 4.0 is one the SM describes well and the model moves about 4σ away; it is not a 4σ tension of the
  SM.
- `--fix-ckm` speeds the computation up at the cost of coherence; `--include/--exclude` accept `lfv` or
  `likelihood_lfv.yaml`.
- The absolute p-values in `summary.json` measure the goodness of the whole fit and are dominated by SM
  tensions (B anomalies); the informative quantity for a model is Δ log L.
- The experimental data are those shipped with smelli (for muon LFV, PDG 2017 and SINDRUM II), which can be
  older than the latest MEG II results.

## Several points in one process

```
python -m hepmate matchete model.yaml --order 5 --points base,tev
python -m hepmate smelli model.yaml --points base,tev --include lfv --include ewpt
```

`GlobalLikelihood` is built once ("Python process ready in N s") and every point is then only
`parameter_point` of the same object. Each point writes `smelli_<NAME>/summary.json` (with `seconds.point`);
`smelli_session/` has the shared log. The options `--include/--exclude/--fix-ckm/--top/--min-pull` apply to all
the points. Measured with smelli 2.4.3 on the Scotogenic example: the process is ready in 4-10 s and each point
takes about 1 s with `--include lfv --include ewpt`, 26-34 s with all the sectors and 18 s with `--fix-ckm` (the first
point of a session is slower, 46-63 s, which is warm-up). One sector at a time, `fast_likelihood_quarks` (306
observables) takes about 47 s, `lfu_fccc` and `lfu_fcnc` 10-12 s, and the others less than 6 s; over 20 points with
`lfv` + `ewpt` smelli takes 1.1 s per point. Memory about 0.9 GB. The cost per point is therefore in the sectors, not in building
the likelihood: scans, fits and profiles choose the sectors that the model changes (below).

## At every point of a scan, a fit or a profile

`hepmate scan --stages smelli`, `hepmate fit` and `hepmate profile` keep one smelli process open (all the sectors
loaded) and send each point with the sectors to evaluate and the observables to leave out
(`smelli_run.evaluate_sectors`): Δ log L of each sector is computed with flavio's `log_likelihood(...,
exclude_observables=...)` minus the SM reference of the same sector with the same exclusions (computed once). Without
exclusions the sum is smelli's own `log_likelihood_dict()` (checked to the last digit with smelli 2.4.3). The
predictions of the observables requested come from the same evaluation at no extra cost. Which sectors are used is
decided by a screening at random points of the box; see [scans, fits and plots](../scan-fit-plot.md#which-sectors-of-smelli).
