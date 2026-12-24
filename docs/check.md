# Checks without external programs

`hepmate MODEL.yaml` (or `hepmate check MODEL.yaml`) checks a model with HEPmate's own code, in seconds and without
any external program: gauge anomalies, the invariance of every term, the terms allowed and missing, the accidental and
residual symmetries, dark matter candidates, lepton and baryon number, the order at which neutrinos get a mass, the
scalar potential, ρ and the running of the gauge couplings. It also writes the Markdown report of the model and, on
request, two LaTeX reports.

> **Ask the assistant:** "Check `models/scoto.yaml`: anomalies, missing terms, dark matter candidates and how the
> neutrinos get their mass."\
> **It runs:** `hepmate models/scoto.yaml --json --lang en`\
> **Results:** the report on screen (or `--out report.md`); `hepmate all` also writes the reports to
> `results/<Model>/report/` (`report.md`, `report.tex`, `paper.tex`)

## Usage

```
python -m hepmate model.yaml                  # Markdown report
python -m hepmate model.yaml --out report.md
python -m hepmate model.yaml --json           # for agents
python -m hepmate model.yaml --max-dim 5      # include dimension-5 operators
python -m hepmate check model.yaml            # the same: `check` may be written or left out
```

The exit code is 0 if anomalies and declared terms are fine, 1 otherwise.

## What it checks

- **Anomalies**: SU(N)³, SU(N)²·U(1), U(1)³, grav²·U(1), SU(2) Witten.
- **Invariance** of every declared term (Lorentz, gauge U(1), global Z_n/U(1), SU(N) through the singlet
  of the product of representations). It says what is violated.
- **Completeness**: lists all allowed operators up to `--max-dim`, warns about allowed ones you did not
  include and about independent contractions that are missing. `hepmate sym2int` checks this list with an
  independent code, Sym2Int (see [steps/sym2int](steps/sym2int.md)).
- **Accidental symmetries**: global U(1)s and discrete factors (Smith normal form).
- **Symmetries after breaking**: the phase group that leaves the VEVs invariant; **dark symmetries**
  (trivial on the SM), their sectors, the stable state and the neutral dark-matter candidates (with a
  warning if a sector has only charged or coloured states).
- **L and B**: whether conserved (with the assignment to the new fields) or which terms break them, and
  whether the breaking needs their simultaneous presence; the fields whose VEVs break a number that the
  Lagrangian conserves (a gauged B−L, a singlet Majoron); (−1)^L parity; the Weinberg operator;
  dimension-6 B-violating operators (proton decay).
- **Neutrino masses**: searches diagrams with the declared vertices; minimal order (tree, 1 loop,
  2 loops) and the couplings and internal fields of the minimal diagram.
- **Potential**: bounded from below (numerical, on the unit sphere) and perturbative unitarity
  ($|\text{eigenvalue}| < 8\pi$), using `values:` in the YAML, `sarah.spheno.defaults` or `--set`. Doublets and
  singlets, complex and real.
- **Tree-level ρ** (symbolic in the VEVs).
- **Discrete anomalies** (Ibáñez–Ross) for Z_N with `gauged: true`; **N, E, E/N and N_DW** for global U(1)
  with `pq: true`.
- **One-loop gauge running**: b coefficients, generated kinetic mixing, Landau poles, crossings of the
  couplings (threshold of the new fields with `--threshold`).

## Options

`--set coupling=value`, `--threshold GeV`, `--loops N`, `--no-extras`, `--only a,b`, `--skip a,b`
(analyses: `symmetries, LB, neutrinos, potential, rho, discrete, rge`; the older names `simetrias`, `potencial`,
`discretas` still work), `--json`, `--out`, `--tex`, `--paper`, `--pdf`. `--max-dim` is the largest dimension of the
operators listed (4 by default) and `--loops` the largest order of the search for neutrino-mass diagrams.

Two of the analyses also have a subcommand of their own, for a quick look with other numbers:

```
python -m hepmate potential model.yaml --set lambda3=-0.5     # bounded from below and perturbative unitarity
python -m hepmate rge model.yaml --threshold 1000 --set gX=1   # one-loop running of the gauge couplings
```

`potential` uses the values of `values:`, `sarah.spheno.defaults` and `--set`; `rge` takes the threshold of the new
fields in GeV and the values at M_Z of extra gauge couplings (`--set gX=1`).

## Reports

> **Ask the assistant:** "Make the LaTeX tables of `models/scoto.yaml` for my paper."\
> **It runs:** `hepmate models/scoto.yaml --paper exchange/scoto_paper.tex --pdf`

- Markdown report (`--out report.md`, or on screen): every check, in the order above.
- Full LaTeX report (`--tex report.tex [--pdf]`): summary, particle content, multiplets decomposed into SU(2)_L
  components with their electric charge, the Lagrangian and every check.
- Paper report (`--paper paper.tex [--pdf]`): only what goes into a paper: the field table (without the Q column), the
  SU(2)_L multiplets in components, and the Lagrangian split into Yukawas (with the fermion mass terms) and scalar
  potential.
- `--pdf` compiles the LaTeX files with `pdflatex`. The names of the components in both LaTeX reports are those of
  the field's `components:` list in the YAML, else charge superscripts (and (ν, e) for a lepton doublet; see
  [model format](model-format.md#fields)).
- `hepmate all` writes the three reports of the model in `results/<Model>/report/` (stage `report`; compiled with
  `--pdf`).
