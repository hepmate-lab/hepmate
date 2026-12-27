# Matchete

One-loop matching onto the SMEFT (Warsaw basis) with Matchete: the Wilson coefficients of dimension 5 (the Weinberg
operator) and 6 at the matching scale, for the point of the EFT chain. They are the input of DsixTools, flavio and
smelli.

> **Ask the assistant:** "Match `models/scoto.yaml` onto the SMEFT at one loop and give me the largest Wilson
> coefficients."\
> **It runs:** `hepmate all models/scoto.yaml --only matchete`\
> **Results:** `results/<Model>/matchete/summary.json` (numerical coefficients), `matching.m` (symbolic matching
> conditions), the Matchete model file and the log

## Usage

```
python -m hepmate init .. --matchete-src ~/.Mathematica/Applications/Matchete   # copy in tools/Matchete
python -m hepmate matchete model.yaml --order 5       # Weinberg operator only (fast)
python -m hepmate matchete model.yaml                 # up to dimension 6
python -m hepmate matchete model.yaml --only-model    # only write the Matchete model file
```

## What it does

- Translates the YAML into a Matchete model file (`ParentModel["SM"]` + heavy new fields + interactions),
  integrates it out at one loop (`Match`), brings the result to the Warsaw basis as `ExportWCxf` does
  (`EOMSimplify`, `ShiftRenCouplings`, no 1/ε poles) and evaluates the coefficients at the point `matchete.point`
  (a name from `points:`; `--point NAME` for an ad-hoc run) or, without it, at the base `parameters:` point, and
  at the scale `matchete.scale` (couplings of SM fields only, such as λ1, are left to SPheno). Heavy masses come
  from the mass terms ($|\eta|^2$: $M^2$ = value; Majorana: the masses $M_k \geq 0$ of $B = -2 \times \text{factor} \times \text{value}$ after a Takagi factorization, with the
  other couplings of the field rotated to that basis; for a diagonal B with positive entries nothing is
  rotated, $M_k = B_{kk}$). SM couplings are set at the matching scale
  with Matchete's `NumericReplacementsSM` (one-loop running from M_Z, the one `ExportWCxf` uses).
- It loads the copy in `tools/Matchete` with `$TerminalMonitorEnabled = False` and one kernel.
- Matching is done **in pieces**: the tree part and each one-loop supertrace (log-type by field class,
  power-type by propagator set), the same ones `Match` adds up. Each piece is saved in
  `results/<Model>/matchete/pieces_*`; if the run is interrupted (Ctrl+C or memory limit) the same
  command continues from there with a fresh kernel. `--restart` starts from zero.
- The pieces repeat what `Match` does internally, and they can fail where `Match` does not: with Matchete 0.6.1 the
  log-type trace of the heavy scalars of the Zee-Babu model (h, k) gives `Missing[...]` and aborts, while `Match`
  itself works on the same model file. A one-loop piece that aborts or returns `Missing[...]` is not
  saved; the whole one-loop matching is then done with Matchete's own `Match` in one piece (`whole-l1.m`, saved and
  reused by later runs; ⚠ line in the output, `matching_mode` and `piece_failed` in `summary.json`). `--whole` asks
  for it from the start. In one piece there is no resuming and no progress until it ends.
- `--max-memory GB` (default 70 % of the RAM): the kernel stops cleanly when exceeded (`MemoryConstrained`)
  instead of exhausting the machine. The log is written as it goes.
- Output in `results/<Model>/matchete`: the model file, the script, `matching.m` (symbolic matching
  conditions), `matchete.log` and `summary.json` (numerical coefficients).
- `matchete.check` compares with an analytic formula; for now the Scotogenic one: m_ν = −C_llHH v² against
  the analytic one-loop formula, at order v² (ratios of singular values and proportionality of the matrix). `ExportWCxf` drops
  C_llHH (it violates L), so it is evaluated separately.

## Several points in one kernel

```
python -m hepmate matchete model.yaml --order 5 --points base,tev     # one Mathematica kernel for both points
```

The symbolic matching (Matchete loaded, traces, Warsaw basis) does not depend on the numerical point, so it is
done once and then each point is only a numerical evaluation (loop functions, SM couplings at that point's matching
scale). Results: `results/<Model>/matchete_<NAME>/summary.json` for each point and `matchete_session/` for what
they share (model file, saved traces, `matching.m`, log). The kernel talks to hepmate through files in
`matchete_session/session/`; if hepmate is killed the kernel notices and quits. `--recycle-after N` restarts it
every N points (a restart reuses the saved traces); each point reports the kernel memory. `--points` is an
alternative to `--point`; DsixTools still reads only the point of `matchete.point`, while `flavio` and `smelli`
accept `--points` too (see their pages). Checked with Mathematica on the Scotogenic example: same
coefficients as `--point`, 11 s to start the kernel and about 0.1 s for each further point (at dimension 6, 26 s to
start and 4-6 s per point; 20 points in 128 s with 0.2 GB for every point, no growth). A kernel whose `hepmate`
was killed with `kill -9` was gone 5.5 minutes later.

## Supported translation

**Only the SM gauge group.** Matchete's parent model (`ParentModel["SM"]`) has SU(3)_c × SU(2)_L × U(1)_Y only, and
Matchete does not integrate out heavy vector bosons at one loop: heavy vectors cannot in general be written in a
renormalizable form without their mass-generation mechanism, and the interplay of vectors, ghosts and Goldstone
bosons that this brings is not implemented (Matchete's authors, arXiv:2307.08745). A model with any other gauge group
(an extra U(1) or SU(N), or SU(2)₁ × SU(2)₂ broken to SU(2)_L) therefore stops with return code 2 and a message
naming the groups.

New fields:

- **scalars**: SU(2) singlets or doublets, color singlets, triplets or antitriplets (an antitriplet is declared
  with `Bar@SU3c[fund]`, as in Matchete's `S1S3LQs` model), complex or real;
- **fermions**: neutral Majorana singlets (a Majorana mass term `N N`), and vector-like pairs (a mass term between
  two new fields, `M_E E Ec`): one Dirac field whose left-handed part is `E` and whose right-handed part is the
  conjugate of `Ec`, as in Matchete's `E_VLL` model; SU(2) singlets or doublets, with or without color.

1 or 3 generations, with a flavor-diagonal mass. A complex (or negative) Dirac mass is made real and positive by
a phase of `Ec`, which goes into the couplings of `Ec`. Interactions: scalar terms, and Yukawas of any two YAML
fermions (SM or new) with scalars, among them

- a new Majorana fermion with L and a scalar (`y_N N L eta` of the Scotogenic model);
- two copies of the same SM lepton, `L L` or `ec ec`, with a scalar (`f_ZB L L h` and `g_ZB ec ec k*` of the
  Zee-Babu model);
- a leptoquark with a quark and a lepton (`lambda_L Q L S1`, `lambda_R uc ec S1*`);
- a vector-like lepton with L and H (`y_E Ec L H*`).

Color is contracted as triplet times antitriplet, in the order of the fields; three quarks (ε of SU(3)), octets and
larger representations stop with a message, as do SU(2) triplets. A bilinear of a heavy and an SM fermion (mass
mixing, `m_Ee ec E`) is left out of the model file: it can be rotated away, and its value must be 0 at the point.

How the fermions are written. The YAML fermions are left-handed Weyl spinors. Matchete's SM fermions are chiral
Dirac fields (`l`, `q` left-handed; `e`, `u`, `d` right-handed), and its heavy fermions are Dirac or self-conjugate
fields. Each Weyl fermion is either the left-handed part of a field ('L': `L`, `Q`, `E`) or the conjugate of the
right-handed part ('Rc': `ec`, `uc`, `dc`, `Ec`); a Majorana fermion is both. With $\psi^c = C \bar\psi^T$:

| Weyl product | Matchete | examples |
|---|---|---|
| Rc_a L_b | `Bar@a ** PL ** b` | `ec L`, `Ec L H*`, `N L eta` |
| L_a L_b | `Bar@CConj[a] ** PL ** b` | `L L h`, `Q L S1` |
| Rc_a Rc_b | `(Bar@CConj[a] ** PR ** b)`† | `ec ec k*`, `uc ec S1*` |

The projector is written only when a heavy fermion is in the product, as Matchete's SM fermions are chiral.

The `leptoquark_s1` and `vll` examples agree with the tree-level results within the one-loop parts, 0.3–2 % (see
[validation](../validation.md); `dev/check_eft_tree.py`).

For the lepton pairs of the Zee-Babu model, the model file has

```
PlusHc[(factor) fZB[a,b] Bar@CG[eps[SU2L],{i,j}] h[] Bar@CConj[l[i,a]]**l[j,b]]
PlusHc[(factor) Bar@gZB[a,b] k[] Bar@CConj[e[a]]**e[b]]     (Conjugate[factor] if it is not a rational number)
```

The charge-conjugate field is written only as `Bar@CConj[x] ** y`, the form of the example Lagrangians of
Matchete 0.6; the `ec ec k*` term is therefore given as its hermitian conjugate, which `PlusHc` turns back into
the same term plus h.c. (coupling and factor conjugated, `k*` → `k`). The first field of the YAML term carries
the first flavor index and the first SU(2) index of ε, as in SARAH.

Doublets. The conjugate of the right-handed part of Matchete's field is an antidoublet: for the mass term `M_X X Xc`
it is $\epsilon_{ab} X^c_b$. A term with the partner Xc is therefore written with one ε less than in the YAML
(`L Xc h*` is `Bar@X[i] ** PL ** l[i]`) or, with a conjugated doublet (`N Xc Phi*`), with one more, and with the sign
that this gives. A test compares every case with the contraction of the YAML, component by component.

Factors of 2. The term is the one of the YAML, $\mathcal{L} = -\text{factor} \times \sum_{ab} c_{ab}\, O_{ab}$ (+ h.c.), summed over **all** a, b:
no factor 1/2 is added for the two equal fields and the term is written once. The coupling is declared to
Matchete as a general matrix and given as its whole matrix, both halves, as `hepmate/params.py` builds it
($f = -f^T$ also when `parameters:` gives only the entries with $i < j$, $g = g^T$; a scan setting `f_ZB[2,1]` sets
`f_ZB[1,2]` too), the same matrix that goes to SPheno. Only the part of c_ab with the symmetry of O_ab enters
(antisymmetric for `L L` with ε, symmetric for `ec ec`).

**Run with Matchete 0.6.1 (Mathematica 13.2, `tests/data/zeebabu.yaml`, base point, M_h = 1 TeV,
M_k = 3 TeV).** Matchete reads the model file, and `Match` itself works at tree level and at one loop
(run directly in Mathematica). At tree level (`--loop 0`, dimension 6) the result is 36 entries of `cll` and 81 of
`cee`: $\max |C_{ll}| = 9.061\cdot 10^{-8}\,\mathrm{GeV}^{-2} = |f_{23}|^2/M_h^2$ and $\max |C_{ee}| = 7.289\cdot 10^{-8}\,\mathrm{GeV}^{-2} = |g_{22}|^2/(2 M_k^2)$ (the
factor 1/2 is the Fierz one; no factor of 2 lost or doubled), and `cee[1,2,2,2]` = $g_{12}\, g^*_{22}/(2 M_k^2)$ to all digits,
which is $C_{prst} \propto g_{ps}\, g^*_{rt}$, the conjugation expected from the YAML term (with g conjugated by
mistake it would be $g^*_{ps}\, g_{rt}$). The overall signs were not checked. At one loop the trace-by-trace matching failed in the log-type
trace of the heavy scalars (also without f and g: not a problem of `CConj`), hence the fallback above; through it,
the one-loop matching runs to the end (585 coefficients; `cee[2,2,2,2]` 2.8 % above its tree value, `cll[2,2,3,3]`
1.0 % below, dipoles present, no Weinberg operator). On the Scotogenic at dimension 6 the pieces and the whole `Match`
give the same 450 coefficients (maximum relative difference 0.0). **Not yet run:** μ→eγ through DsixTools/flavio
against SPheno.
