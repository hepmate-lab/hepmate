---
name: analyze-model
description: Run and interpret the full HEPmate analysis of a BSM model (checks, SARAH, SPheno, dark matter, collider, EFT matching, flavour, global fit) and report the results. Use when the user asks to analyse or validate a model.
---

# Analysing a model with HEPmate

1. `python -m hepmate doctor --json --lang en`: note which programs are unavailable and tell the user which steps
   will therefore be skipped.
2. Checks: `python -m hepmate models/<name>.yaml --json --lang en`. Summarise anomalies, allowed-but-missing terms,
   dark symmetries and stable states, L/B conservation, neutrino-mass order, potential stability and unitarity.
3. Chain: `python -m hepmate all models/<name>.yaml --json --lang en` (add `--smelli`, `--madgraph "..."` only
   if asked). Never add `--restart` or `--force` on your own.
4. Read `results/<Model>/all_summary.json`, then the `summary.json` of each step. Report, per step: status,
   the headline numbers, and any warning. Typical quantities: SPheno masses; micrOMEGAs Ω h², σ_SI;
   MadGraph σ; Matchete coefficients (dim 5 and 6) and the Weinberg check; DsixTools m_ν and BR(μ→eγ);
   flavio LFV observables; smelli Δ log L per sector and the observables with the largest |pull SM| (`pull SM`
   is how much the model worsens (+) or improves (−) that observable with respect to the SM, not the SM's own
   tension; see `observables_columns` in smelli's `summary.json`).
5. Interpretation rules (see `docs/validation.md`): compare only stages with the same `point`; programs agree within their approximations; Δ log L is
   relative to the SM; Matchete dim-6 coefficients are not independently validated.
   Compare with experimental limits only from sources you cite, never from memory. For direct detection use the
   `direct_detection` block of micrOMEGAs' `summary.json` (the limits that micrOMEGAs carries); do not look up other
   limits on the web unless the user asks.
6. If a step failed or was skipped, say which and why, with the log lines. Do not substitute estimates.
7. Finish with `python -m hepmate cite models/<name>.yaml` and tell the user the references need checking.

Write the report as text in the reply, or as a document if the user asks; never write outside the work folder.
