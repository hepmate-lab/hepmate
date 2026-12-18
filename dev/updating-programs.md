# When a physics program has a new version

A checklist for the developers (decision of the user, 13 Dec 2026). HEPmate's test suite does not use the programs
installed on a computer: it runs fake programs written in temporary folders, also for the known bugs. A new version
of SARAH, SPheno (FlavorKit), micrOMEGAs, MadGraph, Matchete, DsixTools, flavio/wilson/smelli, HiggsTools,
Z'-explorer or Sym2Int therefore never breaks the tests. What it can leave out of date is listed here, with what to do.

## 1. Try it in a work folder of its own

```
hepmate init /tmp/hm-new
cd /tmp/hm-new && hepmate get <program> --version <new>    # plus the other programs, at their validated versions
hepmate doctor
```

Do not try a new version in a work folder with results you keep: `hepmate status` and `hepmate all` mark every
stage of that program, and those after it, as outdated when its version changes, and run them again.

## 2. Compare with the validated numbers

- `hepmate selftest --full --smelli` runs the validated Scotogenic chain and compares it with
  `hepmate/data/scotogenic_reference.json` (tolerance 3 %, `--tol`). A failure there is the signal that the new
  version changes a validated number: find out why before anything else (a fix of the program, a change of
  convention, or a new bug).
- For a program that the Scotogenic example does not exercise well (SARAH's generator, SPheno with several scalars,
  micrOMEGAs, HiggsTools, Z'-explorer, the EFT chain of other models), run the battery of textbook models
  (`dev/battery.sh`, `dev/battery_stages.sh`, outputs in `exchange/battery/`) and compare with the results recorded in
  `open-issues.md`, section "Battery of textbook models".

## 3. The known limitations (`hepmate/limitations.py`)

- `hepmate doctor --json` lists under `limitations_fixed` the limitations whose program, as installed, no longer has
  the problem. Only the entries with a `signature` (today the three of DsixTools: `input_fix`, `eevlr_slha`,
  `chl1_matching`) are detected this way, by reading the installed code every time.
- For an entry without a signature (for instance `spheno.lto3l`, the ℓ→3ℓ of FlavorKit), check by hand whether the
  new version fixes it. If it does, add `fixed_in="<first fixed version>"` to the entry, so that the warning stops for
  that version and later ones; for a bug in a file of the program, a `signature` is better, since it also follows a
  copy fixed by hand.
- Keep the entry, and its section in `docs/known-limitations.md`, while a supported version still has the problem;
  remove both (the test `tests/test_limitations.py` keeps them in step) only when the oldest supported version has
  the fix.
- A new bug: a new entry, with a signature of the faulty code when there is one (see "Known limitations of the
  programs" in `open-issues.md`), its section in `docs/known-limitations.md`, and a warning where it matters.

## 4. Update the validated versions

- The recipe of the program in `hepmate/programs.py`: `tested` becomes the new version and the old one goes to
  `also_tested` (pin the sha256 of the archive when the recipe pins them).
- `validated_with` and, if they changed, the values of `hepmate/data/scotogenic_reference.json`.
- `docs/validation.md` (numbers and versions), the table "Supported versions" of `docs/install.md` when Mathematica,
  Python or Gradio change, and the page of the step in `docs/steps/`.
- `CITATION.cff` and `hepmate/data/references.json` only if the program's own reference changes.

## 5. HEPmate's workarounds

Some code exists only because of a bug of a program: the exactly hermitian input and the refreshed input of DsixTools
(`dsixtools.input_fix`, `dsixtools.read_once`), NDSolve instead of DsixTools' evolution matrix
(`dsixtools.evolution_matrix`), the CalcHEP flags for GCC 14 and later in micrOMEGAs, `F90=gfortran` for SPheno's
Makefile. They are harmless with a fixed version; simplify them only when no supported version needs them.

## 6. Record it

An entry in `open-issues.md` (what was tried, with which versions, what changed), the public `docs/roadmap.md` if an
item there is affected, and `00_HEPmate-estado.md` in the claude.ai project.

A local patch (a program fixed by hand, as the user's DsixTools 2.1 for `chl1_matching`) keeps its version number:
`hepmate status` does not see it, and a signature then reports the limitation as fixed on that computer only. Results
for a paper should come from the public version (`hepmate get`), so that readers get the same numbers.
