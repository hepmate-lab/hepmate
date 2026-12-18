# Sym2Int

The operators allowed by the symmetries of a model, up to a mass dimension, with Sym2Int (a Mathematica package that
uses the group-theory package GroupMath), compared with the operators that the checks of HEPmate find
(`hepmate MODEL.yaml`). It is a second, independent route to the allowed and missing terms of a Lagrangian, and it
also gives what the checks do not: the number of parameters of each operator with flavour included, and the operators
with derivatives and field strengths from dimension 5 on.

> **Ask the assistant:** "Does the Lagrangian of `models/scoto.yaml` have every term allowed by its symmetries? List the
> operators up to dimension 6 too."\
> **It runs:** `hepmate sym2int models/scoto.yaml --max-dim 6`\
> **Results:** `results/<Model>/sym2int/summary.json` (`comparison`, `missing`, `operators`) and `operators.md`

## Usage

```
hepmate init .. --sym2int-src ~/.Mathematica/Applications/Sym2Int    # copies Sym2Int and the GroupMath next to it
hepmate sym2int model.yaml                    # operators up to dimension 4: results/<Model>/sym2int/
hepmate sym2int model.yaml --max-dim 6        # also the list of the operators of dimension 5 and 6
```

The command has two uses, in one run of Sym2Int up to `--max-dim`:

- **The check of the implementation**, always only up to dimension 4: the comparison with the checks and the allowed
  operators that the Lagrangian of the YAML does not have.
- **The list of the operators above dimension 4** (with `--max-dim` 5 or more): the effective operators of the model,
  with derivatives and field strengths, and their number of parameters. A feature of its own: they are listed, not
  compared with anything. On screen, up to 40 types per dimension; all of them in `operators.md` and `summary.json`.

The checks themselves do not use Sym2Int: they need no external program. `hepmate sym2int`
is a separate command, it is not a stage of `hepmate all`, and it is not run by scans or fits. `hepmate status`
shows a `Sym2Int` row, outdated when the definition of the model (fields, symmetries, Lagrangian) changes.

## Installing it

Sym2Int and GroupMath are Mathematica packages, distributed from their author's web pages. They are usually kept in
Mathematica's `Applications` folder (`~/.Mathematica/Applications` on Linux): `--sym2int-src` takes the folder with
`Sym2Int.m` (or the `Applications` folder itself) and copies it, with the folder `GroupMath/` next to it (without its
`Documentation/`), to `tools/Sym2Int/Sym2Int` and `tools/Sym2Int/GroupMath`. The script puts `tools/Sym2Int` first in
Mathematica's `$Path`, so the copy of GroupMath is loaded even if another one is installed. `hepmate doctor` shows
both versions (from Sym2Int's `README` and GroupMath's `README.md`, else its `PacletInfo.m`, which in GroupMath 1.1.3
still says 1.1.2).

Or let HEPmate download both: `hepmate get sym2int` lists the versions of Sym2Int on its page and takes the GroupMath
that goes with the chosen one (1.1.3 with the validated Sym2Int 2.4, 1.1.2 with the validated 2.3, else the newest), then adds them with the same
`init` (see [install](../install.md#the-physics-programs-hepmate-get)). The first-run guide offers it too.

## What is given to Sym2Int

- The gauge group: the SU(N) factors of `gauge:` in their order, then the U(1) factors in their order.
- Each field: its name; its SU(N) representations as Dynkin labels (`{0, 1}` is the anti-triplet of SU(3), so the
  sign convention for conjugate representations does not matter) and its U(1) charges as written in the YAML;
  Lorentz `"L"` for fermions (every fermion of the YAML is a left-handed Weyl spinor) or `"S"` for scalars; `"R"`
  for a scalar with `real: true`, else `"C"`; and `gen` as the number of flavours.
- `GenerateListOfCouplings` with `MaxOrder` = `--max-dim` (default 4; the time grows quickly with it, under 1 s at
  dimension 6 and about 1 s at dimension 7 for the examples) and `Verbose -> False`; its result is exported
  as Mathematica text and read in Python.

The global symmetries of the YAML (Z_n and U(1)) are **not** given to Sym2Int: an operator type has a fixed field
content, so it is either allowed or forbidden as a whole, and HEPmate removes the types that break a global charge.
The output says how many were removed. (Sym2Int 2.3 still accepts its old `DiscreteSym` option but does not use it.)

## What comes out

For every operator type (an operator and its hermitian conjugate are one type):

- the fields (`*` for a conjugate; `D` a derivative; `F(<group>)` a field strength, its (1,0) part, so `F(...)*` is
  the (0,1) part), the mass dimension and whether the type is self-conjugate;
- Sym2Int's number of independent operators, flavour included (over the complex numbers unless the type is
  self-conjugate), and the real parameters (that number, or twice it). They are counted **before** field
  redefinitions (rephasings, flavour rotations) remove some of them;
- the number of independent contractions in the convention of the checks, and whether a global symmetry forbids it.

The totals per dimension (types and real parameters, and separately those with derivatives or field strengths) are
printed. Then:

- **The comparison with the checks, up to dimension 4** (`✓ Sym2Int agrees with the checks up to dimension 4` or
  `✗ ... differs`): the same operator types, and for each type the same number of independent contractions.
  The checks count the gauge singlets of the product of the fields (a tensor product when a repeated field has at
  least as many flavours as repetitions, the symmetric power for a single flavour) and do not count Lorentz
  contractions. These are unique with at most two fermions, so up to dimension 4 every count is compared (the code
  can also compare higher dimensions, where four-fermion types are compared as types only; `compare` in
  `hepmate/steps/sym2int.py`). The exit code is 1 when the two differ.
- **The terms of the Lagrangian, up to dimension 4**: the allowed types that the `lagrangian:` of the YAML does not
  have, and those it has fewer times than they have independent contractions.
- **Above dimension 4**, with `--max-dim`: the list of the operators by dimension (fields, number of independent
  operators with flavour, real parameters).

Files in `results/<Model>/sym2int/`: `summary.json` (everything above; `operators`, `comparison`, `missing`,
`check_dim`, `statistics`, `versions`, timings), `operators.md` (the tables by dimension), `run_sym2int.wl` (the script),
`sym2int_raw.json` (Sym2Int's result as text) and `sym2int.log`.

## What has been tried

With Sym2Int 2.3 and GroupMath 1.1.2 in Mathematica 13.2, on seven examples (`sm`, `scotogenic`, `darkbs`, `dm7`, `rdk`, `m533`, `scoto_triplet`):

- Sym2Int and the checks agree on every example, up to dimension 6 on all of them and up to 7 on the SM and the
  Scotogenic model: the same operator types and the same number of contractions where they are compared. The same
  result with the representations given as dimensions with a sign (`-3`) as with Dynkin labels.
- At dimension 6 the Standard Model has 3045 real parameters with three flavours, the known count of the operators of
  the SMEFT (2499 that conserve baryon number and 546 that violate it).
- In `m533`, `DeltaS* DeltaS* DeltaS DeltaS`, `DeltaS* H* H DeltaS` and `DeltaS* Phi* Phi DeltaS` have two independent
  contractions each and the YAML gives one term each (the checks say the same).
- Time: about 1.5 s to load Sym2Int and less than 0.1 s per model up to dimension 5 (under 1 s at dimension 6); with
  the start of Mathematica, a few seconds per model.

That run was a probe written for this purpose, with the same input that the step writes. Then, through HEPmate:
`hepmate sym2int` with that installation, and with the copies that `hepmate get
sym2int` downloaded, Sym2Int 2.3 with GroupMath 1.1.2 and Sym2Int 2.4 with GroupMath 1.1.3 (the Scotogenic model, also
with `--max-dim 5`): both pairs work and are the validated ones. The tests (`tests/test_sym2int.py`) use a fake
wolframscript that answers with the recorded output of the probe.
