# Model format (YAML)

> **Ask the assistant:** "Write `models/scoto.yaml`: the SM plus three singlet fermions N and an inert doublet η, odd
> under a Z2, with the Yukawa y_N N L η and the full scalar potential."\
> **It runs:** writes the file from this page and `examples/`, then `hepmate models/scoto.yaml --json --lang en`, and
> shows you the checks

A model is one YAML file; see `examples/scotogenic.yaml` for a complete one. The others in
`examples/` are `darkbs`, `rdk` (3221), `dm7` (a real 7-plet), `m533` and `scoto_triplet` (the Scotogenic model
with a fermion triplet of three generations instead of N).

## Conventions

- Fermions are **left-handed Weyl spinors**; right-handed fields enter conjugated (`uc`, `ec`, ...).
- Hypercharge convention: Q = T3 + Y.
- SU(2) representations are given by dimension (`"2"`). SU(3): `"1"`, `"3"`, `"3b"`, `"6"`, `"6b"`,
  `"8"`, `"10"`... SU(N>3): `"N"`, `"Nb"`, `"adj"` or a Dynkin list `"[0,1,0,0]"`.
- A conjugate inside a term is written `"H*"` or `"H†"`.

## Top-level keys

| Key | Meaning |
|---|---|
| `name` | free text title |
| `gauge` | list of `{name, type: SU/U1, N}` groups |
| `global` | global symmetries `{name, kind: Z/U1, n, gauged, pq}`; `gauged: true` (Z_N) enables the Ibáñez–Ross discrete anomaly check, `pq: true` (U(1)) computes N, E, E/N, N_DW |
| `electric` | `{T3_of: SU2L, Y_of: U1Y}` defines Q = T3 + Y |
| `fields` | the fields (below) |
| `lagrangian` / terms | the declared terms: `{coupling, fields: [...], factor, contraction}` |
| `values` | numerical values of couplings for the potential and the running checks |
| `parameters` | the parameter point in the names of the Lagrangian; HEPmate derives from it the SPheno input and the point of the EFT chain (below) |
| `sarah` | model-level options for the SARAH generator (`model_name`, `gauge_order`, `spheno`, `pdg`, `couplings`...); `SPheno.m` is written whenever the model allows it, with or without a `spheno` block (`spheno: false` turns it off) |
| `matchete` | options of the EFT matching: `point` (when absent, `parameters` is used), `scale`, `check` (the old name `eft:` is still read) |
| `likelihood` | likelihood of fits and profiles: `mode`, `eft_min_mass`, `smelli` settings and your `data` (see [scans, fits and plots](scan-fit-plot.md#the-likelihood)); the old `fit: {data: ...}` is still read |
| `derived` | new columns for scans, fits and profiles as expressions of the others |
| `scan`, `fit`, `profile` | defaults of the commands of the same name (`params`, `stages`, `points`, `grid`, `adapt`, `decays`, and for `scan` also `method: list` with `from: FILE.csv`, ...) |
| `labels` | LaTeX labels of columns for the plots |
| `plots` | the figures of a paper, drawn again with `hepmate plot --figures` (see [scans, fits and plots](scan-fit-plot.md#figures-for-a-paper-plots)) |
| `references` | the papers of the model, as a list of INSPIRE texkeys (`[Name:2006ab, ...]`), written only when the user asks for them; listed by `hepmate cite` (below) |

## References of the model (`references:`)

```yaml
references: [Name:1996ab, Name:2006cd]      # INSPIRE texkeys, as on each record's "cite" button
```

The papers of the model are given only as INSPIRE texkeys, never as free text in comments. The block is empty
unless the user asks for it: HEPmate writes no citations of its own, and the agents leave it out of the models they
write and fill or change it only when the user asks explicitly, with keys checked on INSPIRE, as candidates for the
user to confirm (a language model easily cites the well-known paper and misses an earlier independent one). `hepmate cite
MODEL.yaml` lists them, with their INSPIRE links, after the references of the programs. With `--inspire` it looks
them up on INSPIRE (title, first authors, date, citations; with `--bibtex`, their BibTeX after that of the programs),
and a key that INSPIRE does not know is an error; `--reviews N` adds, for each one, the N most cited reviews that cite
it, which is where earlier independent papers are usually found (a paper does not always cite its predecessors);
`--key TEXKEY` looks up a candidate that is not in the YAML. The block is read by no stage of the chain: adding or
changing it reruns nothing (`hepmate all` and `hepmate status` leave it out of what they compare).

## Fields

Each field has `name`, `spin` (`0`, `1/2` or `1`), `gen` (generations), `rep` (one entry per gauge
group), `charge` (U(1) charges), optional `global: {Z2: 1}`, `latex`, `sm: true/false` (override the
automatic Standard Model recognition: it goes by the SU(3)_c × SU(2)_L × U(1)_Y quantum numbers alone, so charges
under an extra U(1), such as B−L, or a global symmetry need no mark; `sm: true` is needed only when two fields with
those numbers are both charged), `real: true`, `components` (below), and a `sarah:` block with the SARAH name,
`components` (e.g. `"{Hp, H0}"`), and for a scalar with a VEV `vev: {neutral, name, re, im}`.

Two keys are called `components`, for different readers:

- **`components:` of the field** (optional): a list of the LaTeX names of its SU(2)_L components, highest T3 first,
  used only by the reports (`--tex`, `--paper` and the multiplets of the Markdown report). It must have as many names
  as the multiplet has components, and it must be a YAML list, not a string:

  ```yaml
  - name: eta
    spin: 0
    rep: {SU3c: "1", SU2L: "2"}
    charge: {U1Y: 1/2}
    components: ["\\eta^+", "\\eta^0"]
  ```

  Without it the reports write the field's name with the electric charge as superscript, except for the SM-like
  doublets, (ν, e) for a lepton doublet and (u, d) for a quark doublet.
- **`sarah: components:`**: the names that SARAH gives to the components, in SARAH's syntax (`"{Hp, H0}"`,
  `conj[uR]`, or a matrix for a bi-doublet). They become names in SARAH's and SPheno's files and must be valid
  Mathematica symbols.

A scalar SU(2) singlet without `sarah: components` (a gauge singlet, or one with color or charge such as the leptoquark
S1) gets its name in small letters (`S` → `s`, or `s0` if the name is already small; a name that SARAH reserves gets a 0 more, as `S1` → `s10`, see [`sarah.block_names`](known-limitations.md#sarah.block_names)); the component of a
gauge singlet cannot have the name of the field, with which SARAH's `MakeCHep` hangs.

## Terms and ordering

The order of the fields in a term is copied as is into SARAH. It fixes the pairing of contractions:
`H* H eta* eta` is (H†H)(η†η) and `H* eta eta* H` is (H†η)(η†H); it also fixes the order of flavor
indices of the couplings. `factor` (for example `"1/2"`) multiplies the coupling; ℒ = −(sum of terms).
Terms with a distinct conjugate go to `LagHC` (AddHC → True), self-conjugate ones to `LagNoHC`.
Only Z2 and U(1) are supported as global symmetries by the generator.

## The parameter point (`parameters:`)

The point is written once, with the coupling names of the `lagrangian:` block:

```yaml
parameters:
  lambda1: 0.25
  lambda5: 1.0e-10
  mu_eta2: 5.0e4
  M_N: [300, 400, 500]                 # diagonal of a symmetric matrix
  y_N: [["6.09535e-2", "-2.06998e-2+1.28434e-3i", "3.76172e-2+1.11288e-3i"],
        ["3.61273e-1", "3.91480e-1+7.61233e-3i", "-3.70427e-1+6.59607e-3i"],
        ["-2.20692e-1+4.17182e-2i", "1.13084", "9.79874e-1"]]
```

- **Numbers.** Complex values are strings `"a+bi"`. A coupling is complex unless it is real for SARAH (scalar
  couplings by default, or `sarah.couplings.<c>.real: true`); an imaginary part for a real one is an error.
- **Indices.** A coupling has one index per field of its term with `gen > 1`, in the order the fields are
  written in the term (`y_N` with `fields: [N, L, eta]` is `y_N[N, L]`). SARAH orders the indices of its input
  blocks differently when a scalar has generations (scalars first); HEPmate does the reordering.
- **Symmetric and antisymmetric matrices.** When a term has the same field twice (same conjugation, and no other
  field with generations), only the part of its coupling with the symmetry of the gauge contraction of the two
  copies enters (for two Weyl fermions the Lorentz contraction and the Grassmann sign cancel). HEPmate finds it from
  the representations: a Majorana mass `N N`, `k* ec ec` or `Delta L L` (SU(2) triplet) is a **symmetric** matrix (a
  plain list is its diagonal); `L L h` (doublets contracted with ε) or `X X S` with three SU(3) triplets is
  **antisymmetric**: zero diagonal, given whole (`f = -f^T` is checked) or by its entries with $i < j$ only (the
  rest is filled with `f[j,i] = -f[i,j]`). When both contractions exist (two octets and an octet) the matrix is
  general unless you declare it with `sarah.couplings.<c>.symmetry: symmetric | antisymmetric | none`; a
  declaration that contradicts the contraction is an error. `S* S` (the same field conjugated once) is not a pair.
- **SPheno input.** Couplings without indices go to `MINPAR` (and `IMMINPAR`), matrices and vectors to
  `<BLOCK>IN` (and `IM<BLOCK>IN`, written only when some imaginary part is non-zero; then `MODSEL 5 = 2` is set as
  for any `IM...IN` block). A symmetric or antisymmetric matrix is written whole: SARAH's SPheno reads the matrix
  as given (entries not given keep the template's value, 0) and its vertices use `M + M^T` (or `f - f^T`), so
  half a matrix would halve its off-diagonal entries. An entry `[i,j]` of such a matrix given by hand
  (`sarah.spheno.input`, `--set FZBIN.2.1=...`) also sets `[j,i]` (with the same value, or minus it), the last one
  given winning; a non-zero diagonal entry of an antisymmetric matrix is an error. Other
  `MINPAR` entries that are not couplings of the Lagrangian (the gauge coupling of an extra U(1), VEVs, `MZp`,
  `TanBeta`) are given by their SARAH name. Couplings split into generations for SARAH (see the last section)
  are given as in the original model.
- **Not inputs.** The parameters fixed by the tadpole equations (by default the coefficient of $|\phi|^2$ of each
  field with a VEV; in the Scotogenic, `mu_H2`) and the SM Yukawas (matched to the SM inputs by SPheno) are
  errors in `parameters:`. Choosing other tadpole parameters is an expert option: list them in
  `sarah.spheno.tadpoles` and generate the SARAH and SPheno code again.
- **Order of the SPheno input.** SARAH's template, then the entries derived from `parameters:`, then
  `sarah.spheno.input` (switches such as `SPHENOINPUT`, and explicit overrides), then `--set`. An entry of
  `sarah.spheno.input` that replaces a different value derived from `parameters:` is reported (⚠) by `spheno`,
  `scan` and `fit`. A YAML without `parameters:` also works, with the point in `sarah.spheno.input`.
- **EFT chain.** The Matchete step takes its point from `matchete: {point: NAME}` (a named point, see below) and,
  without `point`, from `parameters:`. The couplings of
  terms with SM fields only (`lambda1`) go to SPheno only: the EFT chain uses Matchete's own SM parameters (a
  line ℹ says so). A Majorana mass matrix that is not diagonal, or has negative or complex diagonal entries, is
  brought to the mass basis by a Takagi factorization ($N = U N'$, $U^T B\, U = \mathrm{diag}(M_k)$, $M_k \geq 0$), and the other
  couplings of N are rotated with it; SPheno receives the matrices as written.
- **Scans and fits** accept these names (see [scans, fits and plots](scan-fit-plot.md)).

### Named points (`points:`)

`parameters:` is the base point, called `base`. A `points:` block holds further points, each with **only what
changes** with respect to the base:

```yaml
points:
  tev:
    lambda5: 1.0e-9
    mu_eta2: 2.5e+7
    M_N: [1000, 2000, 3000]            # a whole coupling replaces the base value
    # "M_N[1]": 1000                   # or one element; "Im(y_N[1,2])": 0.01 for an imaginary part
matchete:
  point: tev                           # the point of the EFT chain (def.: base)
```

- A point changes parameters of the Lagrangian only. The SPheno switches (`SPHENOINPUT`...) are global, in
  `sarah.spheno.input`; so are `matchete.scale` and the rest of the `matchete:` block (default scale: the lightest
  heavy mass of the point of the chain).
- Commands that work at a point take `--point NAME`: `spheno` (results in `spheno_<NAME>/`), `matchete` (ad hoc
  runs, results in `matchete_<NAME>/`, which DsixTools, flavio and smelli do not read), `scan` and `fit` (the
  parameters that are not scanned or fitted take the values of that point). `spheno --matchete-point` is SPheno
  at the point of the EFT chain, results in `spheno_matchete/`.
- DsixTools, flavio and smelli start from the Matchete results, so they work at its point; their `summary.json`
  has `point_name`.
- `hepmate fit` writes its best point as such a point, named `fit_<label>`, in
  `results/<Model>/fit/<label>/best_point.yaml` (and prints it): paste it into `points:` to use it with
  `--point fit_<label>` (see [scans, fits and plots](scan-fit-plot.md#the-best-point-as-a-named-point)).
- `points:` replaces `sarah.spheno.matchete_input` and the dictionary form of `matchete.point`, which are still read
  (the stage is then labeled `matchete`). Giving a named `matchete.point` together with `matchete_input` is an
  error: move the values to `points:`.

## Large SU(2) multiplets and explicit contractions

An SU(2)_L multiplet of dimension d ≥ 4 (for example `rep: {SU2L: "7"}`) is written in SARAH as a
symmetric tensor of rank d−1 with doublet indices: the component with k indices equal to 2 has
$T_3 = (d-1)/2 - k$ and is normalized with $1/\sqrt{C(d-1, k)}$. With `real: true` (Y = 0, d odd) the negative
components are the conjugates of the positive ones, and the neutral one is real. Default component
names are `phi3, phi2, phi1, phi0`, or `sarah.components`.

When a product has several independent invariants, each term may carry a `contraction`, the index
links between the fields of the term, numbered as in `fields`:

```yaml
- {coupling: lambda_phi1, fields: [phi, phi, phi, phi], factor: "1/24", contraction: "12^6 34^6"}
- {coupling: lambda_phi2, fields: [phi, phi, phi, phi], factor: "1/24", contraction: "12^4 13^2 24^2 34^4"}
```

`ab^n` means n links between fields a and b. Index types follow SARAH (`ContractIndicesSUN`):
doublet and symmetric-tensor indices are covariant; a triplet is the adjoint matrix with one covariant
and one contravariant index; conjugation swaps them. Between indices of the same type SARAH needs
`epsTensor`, between different types `Delta`. Before anything is written, HEPmate checks numerically that
each contraction is invariant and non-zero and that those of terms with the same fields are independent;
otherwise SARAH is not generated. If several couplings share fields and no contraction is given, a basis is
chosen automatically and noted in the file.

## Symmetry breaking in the SARAH generator

The post-breaking part of the SARAH model (VEVs, gauge-boson mixing, scalar and fermion mixing
matrices, Dirac spinors, Goldstones, PDG codes, tadpoles) follows one rule: **all states with the same
conserved quantum numbers mix** — electric charge, color, what the VEVs leave of the declared global
symmetries and unbroken gauge U(1)s; for complex scalars also the phase symmetries of the declared Lagrangian
(accidental ones included) that no VEV breaks. A neutral scalar with no conserved charge is split into CP-even and
CP-odd parts (CP is assumed conserved).

Opposite charges count as the same for the conjugate field: under a residual Z_8 a scalar of charge 6 mixes with the
conjugate of one of charge 2. Neutral fermions follow the same rule. With self-conjugate charges (0, or N/2 of a Z_N,
so any charge of a Z_2) they are Majorana states; a field of any other charge under a symmetry that is **declared** and
unbroken forms a Dirac fermion with the fields of the opposite charge: the neutral states of a vector-like doublet with
a dark U(1), or `Fv` when U(1)_L is declared and conserved and there are as many ν^c as ν_L. If the numbers of states
differ (three ν_L, three N^c and three S with lepton number conserved), all of them go to one Majorana block, which
gives the same masses: some massless states and each Dirac fermion as two degenerate Majorana ones (a note in the
generated file says so). A symmetry that is not declared is not used for the fermions: their Dirac states are then
also written as degenerate Majorana pairs.

A declared global symmetry broken by VEVs keeps only its unbroken subgroup: a Z_N (or a global U(1)) broken by
VEVs of charges $q_i$ keeps $Z_g$ with $g = \gcd(N, q_i)$ ($\gcd(q_i)$ for a U(1)). Example: a global U(1)_L broken by
the VEVs of a singlet with L = 2 and a doublet with L = −4 keeps lepton parity, so the three CP-even, the three
CP-odd and the two charged scalars mix, and ν_L mixes with the new neutral fermions whatever their lepton number.

- Several doublets with a VEV: the SM-like one (whose VEV is matched to $v_{\rm SM}$ (`vSM` in SARAH), and whose names `hh`, `Ah`, `Hp` SARAH
  uses) is the doublet in the Yukawa term of the up quarks, else the first one declared; its VEV is called `v` for
  SARAH, whose code for the SM needs that name, whatever its name in the YAML. With `TanBeta` in
  `sarah.spheno.minpar`, $\tan\beta$ is its VEV over the other's ($v_u/v_d$): `examples/thdm_type1.yaml`.
- Several VEVs that break SU(2)_L (a second doublet, a triplet): the Goldstones are the first states of the mixed
  `Ah` and `Hpm` blocks, the extra CP-even states get PDG codes 35, 45, ..., and $v$ is no longer $2 m_W/g_2$:
  $m_W^2 = g_2^2 \left(v^2 + \sum_i c_i v_i^2\right)/4$, with $c = 1$ for a $Y = 1/2$ doublet and $c = 2$ for a $Y = 1$
  triplet. `parameters.m`
  says so (`DependenceNum` of `v`), and `SPheno.m` matches $v = \sqrt{v_{\rm SM}^2 - \sum_i c_i v_i^2}$ when the other VEVs
  are MINPAR inputs (they are by default when no `minpar` is given). The SM Yukawas are matched through the doublet in
  their Lagrangian term, $Y = Y_{\rm SM}\, v_{\rm SM}/v_i$: in a type-II model (d and e through the second doublet
  $\chi$) `{Yd, YdSM*vSM/vChi}`, and the up quarks through $v$.
- Where the CP-even or CP-odd part of the SM-like doublet mixes with other states, `hh` and `Ah` are the mixed mass
  states; a part called `hh` or `Ah` in its `vev:` is then called `phiH` or `sigmaH` for SARAH (as in SARAH's own
  models), because SARAH otherwise takes it as the Goldstone of the Z and hangs while writing SPheno. Where they
  do not mix, they are their own mass states and are called `hh` and `Ah` for SARAH whatever their names in the
  `vev:` (the names of SARAH's SM, which the generated `particles.m` uses).
- New states that mix with SM fermions (a block `Fv` with six neutrinos, say) keep the SM codes and those of a
  fourth generation (7, 8, 17, 18; 19 and 20 for leptons); further states get 8000000 + the codes of the three
  generations (8000012, 8000014, ...), never the code of another particle (22, the photon). `sarah.pdg` sets
  them by hand.
- A global continuous symmetry broken spontaneously (a Majoron, an axion) leaves a massless CP-odd state at tree
  level. `hepmate sarah` warns (⚠) when the VEVs break more phase symmetries of the declared Lagrangian than the
  gauge U(1)s they break. SPheno's two-loop corrections to the Higgs masses give that state a mass (63 GeV in the
  singlet Majoron), so `hepmate spheno` turns them off for such models (`SPHENOINPUT 7 = 1`); a massless state makes
  SPheno's flavor observables unreliable, and `hepmate spheno --run` checks the spectrum for both (see
  [known limitations](known-limitations.md#spheno.majoron)).
- `sarah.spheno.decays` sets `ListDecayParticles`; the three-body decays (`ListDecayParticles3B`) are written only for
  the quarks and leptons in that list, since SARAH needs their two-body decays too. Without it the list is the SM
  particles, `hh`, the extra neutral vectors, the new states and, when the CP-odd (`Ah`) or charged (`Hpm`) block has
  physical states besides the Goldstones (a second doublet, an axion, a Majoron), that block: SARAH's HiggsBounds
  output reads their widths, and SPheno does not compile without them.
- Parameter names are also kept away from the public names of SPheno's own modules (`kappa`, `pi`, `li2`, ...;
  `hepmate/data/spheno_names.txt`): SARAH declares the parameters next to them in Fortran, so a coupling `kappa`
  is written for SARAH as `kappaP` (its name in the YAML and in `parameters:` does not change). The same holds for
  the names of the variables of SARAH's own Fortran routines (`f`, `g`, `t`, `q`, `lambda`, ...): a quartic called
  `lambda` becomes `lambdaP`.

- VEVs: `sarah.vev: {neutral, name, re, im}` on every scalar with a VEV.
- A broken extra gauge U(1) gives a Z′ (`VZp`), kinetic mixing (`g1X`, `gX1`), `ThetaWp` and a 3×3 ZZ matrix;
  the Z′ mass (`MZp` in `minpar`) can be given instead of the VEV.
- Vector-like fermions mixing with SM ones extend the Fd, Fu, Fe, Fv blocks.
- `sarah.spheno.minpar: {index: coupling}` fixes MINPAR indices; `sarah.couplings.<c>.lh_index` fixes the output index.
- SU(2)₁×SU(2)₂ → SU(2)_L (diagonal): `electric: {T3_of: [SU2_1, SU2_2], Y_of: U1Y}`, with a self-dual
  bidoublet (`real: true`, components as a 2×2 matrix). The generator writes γ–Z–Z′ and W–W′ mixing and
  treats `g2` as a derived coupling.
- Not covered yet: CP violation in the scalar sector, VEVs of real singlets, other breakings of extra
  non-abelian groups, several broken extra U(1)s (a warning is written in the generated file).

## The `sarah:` and `matchete:` blocks

Most models need neither block beyond `sarah: {model_name: ...}`: HEPmate chooses everything else. The keys, for when
a choice must be made by hand:

| Key | Meaning |
|---|---|
| `sarah.model_name` | the name of the SARAH model and of `results/<Model>/` (the examples end in `HB`, so they never clash with hand-made models) |
| `sarah.latex_name`, `authors`, `date` | written into the SARAH model file |
| `sarah.gauge_order`, `sarah.gauge.<group>` | the order of the gauge groups for SARAH, and per group its SARAH `name` (three letters or more) and `latex` |
| `sarah.pdg` | `{state: [codes]}`: PDG codes of mass states by hand |
| `sarah.couplings.<c>` | per coupling: `name` (its SARAH name), `real`, `symmetry` (`symmetric`, `antisymmetric`, `none`), `latex`, `description`, `block` (its SLHA block), `output_name`, `lh_index` (its MINPAR index) |
| `sarah.neutrino` | how SARAH writes left-handed neutrinos that mix with no other state: `majorana` (SPheno computes their loop masses) or `massless`. Default: `majorana` if the Lagrangian or a VEV breaks lepton number, else `massless` |
| `sarah.spheno` | `false` (no `SPheno.m`), or a block with `input` (SPheno input entries, `{BLOCK: {index: value}}`), `tadpoles` (the parameters fixed by the tadpole equations), `minpar` (`{index: coupling}`), `decays` (`ListDecayParticles`), `defaults` (`DefaultInputValues`), `mass_splittings` (see [SPheno](steps/spheno.md#imposed-mass-splittings-sarahsphenomass_splittings)), `sm_matched` (extra matching conditions to the SM) and `loop_decays: true` (SARAH's one-loop decays, off by default: see the [roadmap](roadmap.md)) |
| `sarah:` of a field | `name` (its SARAH name), `components`, `vev: {neutral, name, re, im, lh_index}`, `inert`, `unmixed` (see below), `mass_state`, `mass_state_right`, `mixing`, `mixing_right` (names of its mass states and mixing matrices), `dirac_output`, `dirac_latex` |
| `matchete.point` | the point of the EFT chain: a name of `points:` (default `base`) |
| `matchete.scale` | the matching scale in GeV (default: the lightest heavy mass of that point) |
| `matchete.check` | an analytic comparison of the Weinberg operator: `{formula: scotogenic, lambda5, yukawa, fermion, scalar}` (see [Matchete](steps/matchete.md#what-it-does)) |
| `values` | numbers for the potential and running checks of `hepmate check` (`{coupling: value}`) |

## Known limits

- Terms are compared at the level of field content; HEPmate does not tell which concrete SU(2)/SU(3)
  contraction you use (only how many independent ones exist), unless you give `contraction`.
- Accidental symmetries assume one universal phase per field type (no flavor).
- Repeated identical fields: Sym^k is used for a single flavor; for $1 < \mathrm{gen} < k$ it is approximate (⚠).
- Global and mixed anomalies with global symmetries are not checked.

## Fermion blocks with a single state

A fermion field with one generation whose multiplet gives several mass-state blocks (for example a single
fermion triplet: the charged Dirac state and the neutral Majorana state) is written **without mixing matrices**:
SARAH uses the Weyl fields as mass states (`FSig -> {Sigm, conj[Sigp]}`), as in a hand-made model with one
generation of a triplet. So is the lone Dirac state of a **vector-like pair** of one generation, such as the doubly
charged state of a doublet with Y = −3/2, whose other component mixes with the charged leptons: with a 1x1 matrix,
the SPheno code that SARAH writes for it does not compile. Without a matrix the mass has the sign with which the
component enters the Lagrangian: for `M_X X Xc` with doublets X and Xc, +M_X for the pair (first of X, second of Xc)
and −M_X for the other. If SPheno gives a negative mass, write that term with `factor: "-1"` and change the sign of
the other couplings of Xc (the same physics). If both states are alone (a doublet pair of one generation that mixes
with nothing), one of the two masses is negative whatever the sign of the term. A **lone Majorana state**, such as one
generation of a singlet N that mixes with nothing, has no matrix either, for the same reason, and a component written
`conj[nR]` is called `nR` in the SARAH files; give it a real and positive mass, since no matrix absorbs its phase. The
lone Dirac state of a single field with a Majorana mass term (the doubly charged state of a real 5-plet) keeps its 1x1
matrix. The
field option `sarah: {unmixed: ...}` overrides the rule: `true` (no matrices), `"dirac"` or `"majorana"` (only
that block), `false` (always write the matrices). It has no effect on blocks with several states.

## Several generations of an SU(2) multiplet with a Majorana mass

SARAH (4.15.1) writes the beta function of a Majorana mass `M Sig.Sig` of an SU(2) multiplet of dimension ≥ 3
with several generations with both generation indices equal (`MSig[i2,i2]`), and SPheno then stops in the RGE
running. For SARAH only, the generator therefore writes such a field (`gen: n > 1`, at least one term with the
field twice) as n one-generation fields `<name>1 ... <name>n` with the same quantum numbers, which still mix
among themselves, and rewrites its terms:

- `M Sigma Sigma` (factor f) becomes `M_k Sigma_k Sigma_k` (factor f) and `M_kl Sigma_k Sigma_l` for $k < l$
  (factor 2f), i.e. the symmetric matrix M written entry by entry;
- a term with the field once (coupling Y) becomes one term per generation with coupling `Y_k`, which has one
  generation index less (a matrix becomes a vector).

The SARAH names get the generation as a suffix (`Ms` → `Ms1`, `Ms12`; `Ys` → `Ys1`; components `Sigp` →
`Sigp1`); mass states and mixing matrices keep the names of the original field. The new scalar couplings go
to MINPAR after the existing entries, so the other MINPAR indices do not change. The SPheno inputs written for
the original couplings (`parameters:`, `sarah.spheno.input`, `--set`, scan parameters: `M_Sigma[1,2]`,
`MSIN 1 2`, `YSIN 2 3`, `IMYSIN ...`) are translated automatically; `MSIN k l` and `MSIN l k` are one entry (the
last one given wins, as for any symmetric matrix). Only a symmetric coupling of the split field can be split (an
antisymmetric one, such as `Sigma Sigma T` with a triplet T, stops with a message). `hepmate sarah` prints a line (ℹ) when this happens. The checks, the reports and the EFT steps use the original model.

Validated by hand (type-III seesaw with three generations: same spectrum as SARAH's code with
the beta function corrected by hand) and with the whole chain on `examples/scoto_triplet.yaml` (see
[validation](validation.md)).

