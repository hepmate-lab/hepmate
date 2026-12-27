---
name: write-model-yaml
description: Write or edit the HEPmate YAML description of a BSM model (gauge groups, fields, charges, Lagrangian terms, SARAH/Matchete blocks). Use when the user asks to define, change or add a model.
---

# Writing a model YAML for HEPmate

Read `docs/model-format.md` first and use `examples/scotogenic.yaml` as the template (do not edit `examples/`;
write the new file in `models/`).

1. Gauge groups, then global symmetries (`Z2`, `U1`), then `electric: {T3_of: SU2L, Y_of: U1Y}` (Q = T3 + Y).
2. Fields as **left-handed Weyl spinors** (right-handed ones conjugated: `uc`, `ec`), with `gen`, `rep`,
   `charge`, global charges and a `sarah:` block (name, components, VEV for scalars with one). For the LaTeX
   reports (`--tex`, `--paper`) a field may also have `components:`, a YAML list of the LaTeX names of its SU(2)_L
   components, highest T3 first.
3. Every Lagrangian term as `{coupling, fields: [...], factor}`; the order of the fields fixes the contraction.
   Use `contraction:` only for multiplets with several independent invariants.
4. `parameters:` with the parameter point in the coupling names of the Lagrangian (not SLHA entries: HEPmate
   derives the SPheno input and the Matchete point from it); `values:` for the couplings needed by the potential
   and running checks; `points:` for further named points (only what changes, e.g. the heavy point for the EFT
   chain) and `matchete:` (`scale`, and `point: NAME` if the EFT chain works at a named point) if the model will
   go through Matchete; `sarah.spheno` for SPheno (switches in `sarah.spheno.input`). Every coupling the
   SPheno input needs gets a value there: one left out is 0 for SPheno (the checks list them as
   `parameters_without_value`), and a Higgs quartic at 0 stops SPheno. If the user gave no value for a
   parameter, ask before running, or say which value you chose and why (the Higgs quartic can be solved for
   the Higgs mass with `scan --tune`, see the skill `scan-and-fit`).
   Neutrinos: when the Lagrangian or a VEV breaks lepton number HEPmate writes them as Majorana for SARAH, so that SPheno
   computes their loop masses; `sarah.neutrino: massless` (or `majorana`) overrides it.
5. Run `python -m hepmate models/<name>.yaml --json --lang en` and fix whatever the checks report
   (anomalies, violated terms, missing allowed terms) before running any program.

Do not invent charges, couplings or numerical values the user has not given; ask instead. State which
terms you added beyond what was requested. Do not cite papers in the YAML (no authors, years or arXiv numbers in its
comments), and leave out the `references:` block (INSPIRE texkeys of the model's papers) unless the user asks for it
explicitly; then follow step 5 of the workflow in `CLAUDE.md`.
