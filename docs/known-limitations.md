# Known limitations of the programs

> **Ask the assistant:** "Which known problems of the programs can affect `models/scoto.yaml`?"\
> **It runs:** `hepmate status models/scoto.yaml --json --lang en` and reads its `limitations`

What is known not to work, or to work only approximately, in the programs that HEPmate drives, and what HEPmate
does about each. Every entry has an identifier (`program.what`), the same one HEPmate prints in its warnings:

```
⚠ [spheno.lto3l] SPheno's BR(l->3l) is not reliable; use the values of the EFT chain (flavio) instead. (docs/known-limitations.md#spheno.lto3l)
```

and writes in the `limitations` list of a step's `summary.json` (`id`, `severity`, `message`, `doc`, `detail`) and of
`all_summary.json`. Scans, fits and profiles end with one such line for each limitation met, with the number of
points (or nodes) where it applies. `hepmate check` and `hepmate status` list, from the YAML alone, the limitations
that can affect a model.

**Only when it matters.** A warning is printed only when the limitation can change what the run gives: not for an
observable that is zero or that the model cannot change. For example `spheno.lto3l` needs a
non-zero BR(ℓ → 3ℓ) (and, in `check`/`status`, new couplings to more than one lepton generation at the base point or
at a point of `points:`), and `spheno.zgamma` needs a new charged state or a new scalar with a VEV.
The identifiers, severities and what HEPmate does are kept in `hepmate/limitations.py`; a test checks that this page
has one section for each of them, and that every limitation marked *warns* is raised somewhere in the code.

**When a program fixes a problem.** An entry that a later version of its program may fix carries a *signature*: a
file of the program's folder and a piece of its code that is there while the problem is (for example the line of
DsixTools 2.1 behind [`dsixtools.chl1_matching`](#dsixtools.chl1_matching)), or the first version without the problem.
HEPmate reads the installed copy each time it would warn: once the program is fixed, the warning (and the workaround
that depends on it) goes away without a new HEPmate. `hepmate doctor` says nothing about them; its JSON (`hepmate doctor --json`) lists
the limitations that no longer apply under `limitations_fixed`.
To add one: `signature=(file, text)` or `fixed_in="version"` in `hepmate/limitations.py`, and a sentence in its
section here. The sections below say which entries have one.

**Severity:** *stop* (the program cannot do it correctly), *unreliable* (it gives a number known to be wrong or not
validated there), *approximation* (valid within a known approximation), *environment* (installation, compilation).
**HEPmate:** *stops* (refuses, with the reason), *warns* (⚠ line and `limitations` entry), *works around* (avoids
the problem and says so), *documented* (only this page: no reliable way to detect it).

| id | program | severity | HEPmate |
|---|---|---|---|
| [`spheno.lto3l`](#spheno.lto3l) | SARAH/SPheno | unreliable | warns |
| [`spheno.bsnunu`](#spheno.bsnunu) | SARAH/SPheno | unreliable | warns |
| [`spheno.no_couplings`](#spheno.no_couplings) | SARAH/SPheno | unreliable | warns |
| [`spheno.majoron`](#spheno.majoron) | SPheno | unreliable | warns |
| [`spheno.light_states`](#spheno.light_states) | SPheno | unreliable | warns |
| [`spheno.sm_inputs`](#spheno.sm_inputs) | SPheno | unreliable | warns |
| [`spheno.splittings`](#spheno.splittings) | SPheno | unreliable | warns |
| [`spheno.ckm_vector_like`](#spheno.ckm_vector_like) | SPheno | unreliable | warns |
| [`spheno.cp_phases`](#spheno.cp_phases) | SPheno | unreliable | works around |
| [`spheno.heavy_neutrinos`](#spheno.heavy_neutrinos) | SPheno | unreliable | works around |
| [`spheno.loop_decays`](#spheno.loop_decays) | SPheno | unreliable | works around |
| [`spheno.zgamma`](#spheno.zgamma) | SPheno | approximation | warns |
| [`spheno.hgg`](#spheno.hgg) | SPheno | unreliable | works around |
| [`spheno.filenames`](#spheno.filenames) | SPheno | environment | works around |
| [`spheno.ifort`](#spheno.ifort) | SPheno | environment | works around |
| [`sarah.possible_terms`](#sarah.possible_terms) | SARAH | approximation | documented |
| [`sarah.block_names`](#sarah.block_names) | SARAH | stop | stops |
| [`sarah.complex_matrices`](#sarah.complex_matrices) | SARAH | stop | works around |
| [`sarah.calchep_hang`](#sarah.calchep_hang) | SARAH | unreliable | warns |
| [`sarah.micromegas_drivers`](#sarah.micromegas_drivers) | SARAH/micrOMEGAs | environment | warns |
| [`micromegas.gcc14`](#micromegas.gcc14) | micrOMEGAs | environment | works around |
| [`madgraph.param_card`](#madgraph.param_card) | MadGraph | unreliable | works around |
| [`madgraph.gfortran15`](#madgraph.gfortran15) | MadGraph | environment | works around |
| [`higgstools.bindings`](#higgstools.bindings) | HiggsTools | environment | works around |
| [`higgstools.charged_production`](#higgstools.charged_production) | HiggsTools | approximation | warns |
| [`zprime.out_of_range`](#zprime.out_of_range) | Z'-explorer | approximation | warns |
| [`zprime.invisible`](#zprime.invisible) | Z'-explorer | approximation | warns |
| [`zprime.dijet_acceptance`](#zprime.dijet_acceptance) | Z'-explorer | unreliable | warns |
| [`zprime.leading_order`](#zprime.leading_order) | Z'-explorer | approximation | documented |
| [`matchete.heavy_vectors`](#matchete.heavy_vectors) | Matchete | stop | stops |
| [`matchete.near_degenerate`](#matchete.near_degenerate) | Matchete | unreliable | warns |
| [`matchete.mathematica_version`](#matchete.mathematica_version) | Matchete | environment | documented |
| [`matchete.weinberg_export`](#matchete.weinberg_export) | Matchete | approximation | works around |
| [`dsixtools.eevlr_slha`](#dsixtools.eevlr_slha) | DsixTools | unreliable | works around |
| [`dsixtools.input_fix`](#dsixtools.input_fix) | DsixTools | unreliable | works around |
| [`dsixtools.chl1_matching`](#dsixtools.chl1_matching) | DsixTools | unreliable | warns |
| [`dsixtools.read_once`](#dsixtools.read_once) | DsixTools | unreliable | works around |
| [`dsixtools.evolution_matrix`](#dsixtools.evolution_matrix) | DsixTools | unreliable | works around |
| [`smelli.scope`](#smelli.scope) | smelli | approximation | documented |

## SARAH and the SPheno code it writes

<a id="spheno.lto3l"></a>
### `spheno.lto3l`: BR(ℓ→3ℓ) of SPheno is not reliable

*Unreliable; HEPmate warns.* BR(ℓ→3ℓ) of the FlavorKit code that SARAH writes for SPheno differs from the one-loop
result in four places, found in the code of SARAH 4.15.1 for SPheno 4.0.5 and checked with a rebuilt SPheno on 14 Nov
2026 (details and numbers in [validation](validation.md)): the box with a Majorana mass insertion is absent for three
identical leptons (it exists only in `CalculateBox4Lcross`, which is not called for them); the interference between
the dipole and the other amplitudes has the opposite sign in `Calculate_Lto3Lp`; with complex couplings the penguins
are complex-conjugated with respect to the box; the photonic terms use α(M_Z). In the Scotogenic example BR(τ→3μ) is
4.3 times the one-loop result; SARAH 4.15.5 with SPheno 4.0.8 gives the same value. The sign and the
conjugation are in code common to all models, so models with dipole and non-dipole contributions, or with complex
couplings, are likely affected too; the missing box, models with Majorana fermions in the loops. Reported to the
authors of SARAH and SPheno.

HEPmate: ⚠ when `hepmate spheno --run` reads a spectrum where one of these observables (`BR(mu->3e)`,
`BR(tau->3e)`, `BR(tau->3mu)` and the mixed τ modes) is above 10⁻²⁰ (below it SPheno gives numerical noise, such as
4·10⁻³² for a lepton coupled to the muon only) for a model whose new fields reach more than one lepton generation, at
the end of a scan, fit or profile whose rows have them above 10⁻²⁰, and when the `likelihood:` data or `derived:` columns use them (only a warning). `check` and `status` list it for
models whose new fields couple to more than one lepton generation (with one, ℓ→3ℓ is zero and there is no warning). Use the EFT chain (flavio) for ℓ→3ℓ.

<a id="spheno.bsnunu"></a>
### `spheno.bsnunu`: B→X_s νν, K→πνν (and b→sℓℓ, ΔF = 2) of SPheno with tree-level contributions

*Unreliable; HEPmate warns.* Found with a scalar leptoquark $S_1 \sim (\bar 3, 1, 1/3)$ at 2 TeV coupled to
the left-handed quarks of the second and third generations and to the muon doublet (λ = 0.1): SPheno's FlavorKit
gave BR(B→X_s νν)/SM = 0.670, while the EFT chain (Matchete → DsixTools → flavio) gives 1.087. Located
in the low-energy code that SARAH 4.15 writes (`LowEnergy_<Model>.f90`), and confirmed with a rebuilt SPheno 4.0.5:

- For the coefficients of the model, the boxes and penguins of the four-fermion operators of down quarks (2d2ν, 2d2ℓ
  and 4d) are computed for a set of indices only when every tree-level coefficient of that set is below
  `epsTree = 1e-20`. The SM reference (`…SM`) has no such condition. With a tree-level contribution, the full
  coefficient loses the SM loops: the ν_μ channel of B→X_s νν was the leptoquark alone, hence 2/3. K→πνν (0.714 and
  0.666) and B→X_d νν (0.666) had the same problem. With the condition removed: 0.935, 1.000, 1.000.
- Also seen, to be confirmed: with the condition removed, the tree-level leptoquark contribution interferes
  destructively with SPheno's SM loops, while it interferes constructively in the EFT chain and in a leading-order
  estimate; the tree-level piece (+λλ*/(2M²)) agrees with Matchete, so the sign of the loops relative to it is in
  question.

The same condition applies to b→sℓℓ (B_s→μμ, B→Kμμ, B→X_s μμ) and ΔF = 2 (ΔM_q, ε_K) in models with a tree-level
contribution to them (a leptoquark coupled to charged leptons and down quarks, a Z′ or a scalar with flavor-changing
couplings to quarks).

HEPmate: ⚠ when `hepmate spheno --run` runs a model with a new field coupled to a quark and a lepton in the same
term; `check` and `status` list it for such models. Models with tree-level flavor-changing couplings of quarks to
a new boson are not detected. Use the EFT chain (flavio) for these observables.

<a id="spheno.no_couplings"></a>
### `spheno.no_couplings`: a new state without couplings in the SPheno code

*Unreliable; HEPmate warns.* When SARAH computes no vertex of a state, the SPheno code it writes has no coupling of
it, and SPheno runs without an error: the state is a free particle (no decays, its tree-level mass with no loop
correction, no contribution to any observable). Found with the leptoquark S1 whose component was
called `s1` (see [`sarah.block_names`](#sarah.block_names)): its pole mass was the tree-level 2000.00000 GeV and every
low-energy observable was the SM one.

HEPmate: after `hepmate spheno --run`, ⚠ with the names of the new mass states that appear in no coupling of
`Couplings_<Model>.f90`.

<a id="spheno.majoron"></a>
### `spheno.majoron`: models with a Majoron

*Unreliable; HEPmate works around it in part and warns.* When the VEVs break a global continuous symmetry of the
Lagrangian (a Majoron, an axion), the Goldstone boson is massless at all orders. Tried with SARAH
4.15.5 and SPheno 4.0.5 on the textbook singlet Majoron (`tests/data/models/singlet_majoron.yaml`) and on DFSZ
(`tests/data/models/dfsz.yaml`):

| Masses | Singlet Majoron, v_σ = 2 TeV | Singlet Majoron, v_σ = 300 GeV | DFSZ |
|---|---|---|---|
| one and two loops (`55 = 1`, `7 = 0`, method 3, gaugeless limit) | Majoron at **63 GeV**, nothing else wrong in sight | m² = −0.64 GeV², SPheno stops | m² = −32519 GeV², SPheno stops |
| one loop (`55 = 1`, `7 = 1`) | massless, m_h 125.9 GeV | massless, m_h 123.9 GeV | $m^2 = -4.2 \times 10^{-6}$ GeV², SPheno stops |
| tree level (`55 = 0`) | massless | massless | massless (written as 10⁻⁵ GeV) |

The cause is in the two-loop part: with the diagrammatic method (`SPHENOINPUT 8 = 3`) SARAH's `OneLoopAh` takes the
mass parameters from the tadpoles at two loops but only the one-loop self-energy of the CP-odd states. At one loop
the Goldstone stays massless up to rounding; the DFSZ value is a rounding error (one part in 10¹³ of the heavy
masses squared), but SPheno stops on any negative mass squared. SPheno has no switch for the loop corrections of
the scalars alone (`55` acts on the whole spectrum).

HEPmate: ⚠ in `hepmate sarah`, listed by `check` and `status`; for such a model `hepmate spheno` sets
`SPHENOINPUT 7 = 1` (no two-loop corrections to the Higgs masses; the fermions keep their one-loop corrections), and
an entry for 7 in `sarah.spheno.input` or `--set` overrides it. After a run, `hepmate spheno --run` (and every point
of a scan) checks the spectrum: when the lightest physical CP-odd states that should be Goldstones are heavier than
1 MeV, the limitation goes to `summary.json` with their masses, and when SPheno stops on a negative mass squared of
a CP-odd state in such a model, it goes there with that mass squared and the way out (`--set SPHENOINPUT.55=0`, the
tree-level spectrum). The massless state also makes SPheno's flavor observables unreliable: see
[`spheno.light_states`](#spheno.light_states).

<a id="spheno.sm_inputs"></a>
### `spheno.sm_inputs`: a spectrum that does not reproduce the SM inputs

*Unreliable; HEPmate warns.* An error in the matching conditions of the generated `SPheno.m` (or in the model) can
give a spectrum that looks normal but is wrong, with no message from SARAH or SPheno. Two such errors were found in
December 2026: the Yukawas of DFSZ matched to the wrong doublet (m_b = 0.85 GeV for an input of 4.18 GeV), and
TanBeta of a type-I 2HDM read as v1/v2 (a top Yukawa five times too large). After every run, `hepmate spheno
--run` and every point of a scan rebuild from the spectrum the masses of the top, the bottom and the tau (the largest
singular value of each Yukawa matrix times the VEV of the doublet in its term, over √2) and m_W (from g2 and the
VEVs that break SU(2)_L), and look for a CP-even scalar near 125 GeV. The limitation goes to `summary.json` when a
fermion mass is off by more than a factor 2 from its input (`SMINPUTS`; the Yukawas run to the scale of the
spectrum, hence the wide tolerance), m_W by more than 10 %, or no CP-even scalar is within 10 GeV of 125 GeV. The
last one can be the point chosen; the others point to an error, and the numbers of that spectrum must not be used.
The check reads the spectrum that the run already read, and adds less than a microsecond of arithmetic per point.

<a id="spheno.light_states"></a>
### `spheno.light_states`: flavor observables with a light new boson

*Unreliable; HEPmate warns.* SPheno's flavor observables (FlavorKit; blocks `FlavorKitQFV`, `FlavorKitLFV` and
`SPhenoLowEnergy`) come from Wilson coefficients with every new state integrated out at zero momentum. A new scalar
or vector lighter than the decaying meson enters through its propagator as 1/m², which has no physical meaning
there. Seen with the DFSZ axion (`tests/data/models/dfsz.yaml`, tree-level masses, axion written
with 10⁻⁵ GeV): BR(B_s→μμ)/SM = 7.9 × 10¹² (a branching ratio of 2.4 × 10⁴), ΔM_Bs/SM = 3300, ΔM_Bd/SM = 1700.
In the singlet Majoron, whose Majoron does not couple to quarks, the same observables were those of the SM.

HEPmate: when the spectrum has a new boson lighter than the B meson (5.28 GeV), `hepmate spheno --run` (and every
point of a scan) adds the limitation, with the states and their masses, to `summary.json`; the flavor observables
of that spectrum must not be quoted. A light new fermion (a sterile neutrino) is not flagged: it enters FlavorKit
only through loops. The EFT chain (Matchete, flavio, smelli) runs only where the lightest new state is above 1 TeV.

<a id="spheno.splittings"></a>
### `spheno.splittings`: mass splittings inside fermion multiplets

*Unreliable; HEPmate warns.* The splitting between the members of a heavy SU(2) multiplet of fermions with one mass
term is a cancellation between loop corrections of tens of GeV, below SPheno's precision (`SPHENOINPUT 34 = 1e-4`):
for a Y = 0 triplet of 1 TeV SPheno gives 69 MeV instead of about 165 MeV. It matters for dark matter (co-annihilation,
disappearing tracks). HEPmate: when a dark-matter candidate is a fermion in an SU(2) multiplet and the YAML has no
`sarah.spheno.mass_splittings`, `check` and `status` list it, and `micromegas` and `madgraph` warn. The value is the
user's choice ([SPheno](steps/spheno.md#imposed-mass-splittings-sarahsphenomass_splittings)). Scalar multiplets are
not flagged: their splitting comes from quartics at tree level.

<a id="spheno.ckm_vector_like"></a>
### `spheno.ckm_vector_like`: CKM matrix with vector-like quarks

*Unreliable; HEPmate warns.* Where the SM quarks mix with vector-like quarks, SPheno reproduces the quark masses but
not necessarily the CKM matrix (DarkBS). HEPmate: ⚠ after every SPheno run and a count in scans
([SPheno](steps/spheno.md#the-ckm-matrix-with-vector-like-quarks)).

<a id="spheno.cp_phases"></a>
### `spheno.cp_phases`: imaginary parts ignored without MODSEL 5 = 2

*HEPmate works around it.* SARAH's SPheno reads the `IM...IN` blocks only with `MODSEL 5 = 2`, and otherwise uses
real couplings without saying so on screen. HEPmate sets it when an imaginary part is not zero, and warns if SPheno
still ignores a block ([SPheno](steps/spheno.md#complex-couplings-modsel-5)).

<a id="spheno.heavy_neutrinos"></a>
### `spheno.heavy_neutrinos`: heavy neutrinos with SPHENOINPUT 57 = 1

*HEPmate works around it.* With the low-energy observables on, SPheno replaces the neutrino masses and mixing by
one-loop ones, zero when the matching order is below 0. HEPmate makes a second run with `57 = 0` and takes the
neutrino block from it ([SPheno](steps/spheno.md)).

<a id="spheno.loop_decays"></a>
### `spheno.loop_decays`: one-loop decays

*HEPmate works around it.* SARAH writes the code of the one-loop decays by default (`IncludeLoopDecays`), and its
SPheno computes them (`SPhenoInput 16 = 1`, block `DECAY1L`). With it, the SPheno of `SeesawIIIauto` crashed with a
division by zero in the one-loop decays of `Fu` (not investigated), and SARAH itself stopped on the
scalar singlet (`examples/singlet_dm.yaml`): "Vertex C[hh, conj[s], conj[s]] does not exist" for a real scalar.
HEPmate reads only the tree-level decays, so the generated `SPheno.m` sets `SA`AddOneLoopDecay = False` (read by
SARAH after the option of `MakeSPheno`; checked in SARAH 4.15.5), which also shortens the generation and every run of
SPheno. `sarah.spheno.loop_decays: true` keeps them (HEPmate does not read them).

<a id="spheno.zgamma"></a>
### `spheno.zgamma`: h → Zγ

*Approximation; HEPmate warns.* SPheno writes 0 for h → Zγ in the HiggsBounds files; the `higgstools` step uses the SM
value and prints an ℹ line (loops of new particles in h → Zγ are not included; [HiggsTools](steps/higgstools.md)),
only for models with a new charged state or a new scalar with a VEV: with only neutral, VEV-less new states the SM
value is the model's at one loop.

<a id="spheno.hgg"></a>
### `spheno.hgg`: effective hgg coupling

*Works around: HEPmate sets `SPHENOINPUT 522 = 0`; `check` and `status` show this limitation when
the YAML sets 522 to another value.* The effective couplings that SPheno writes for HiggsTools (`effC.dat`,
normalized to the SM) are the ratio of the model's loop amplitude to an SM reference computed in the same routine
(`Couplings_hh_2B` in `CouplingsForDecays_<Model>.f90`, code of SARAH 4.15.1 for SPheno 4.0.5). In the model each
quark enters with the factor $r_q = y_q v / m_q$, where $y_q$ is its Yukawa coupling run to the Higgs mass and $m_q$
the mass in the loop; the SM reference has $r_q = 1$ and the same masses. With SARAH's default `PoleMassesInLoops`
(522 = 1) $m_q$ is SPheno's input mass, which for the b quark is $m_b(m_b) = 4.18$ GeV, while $y_b v/\sqrt{2}$ is the much
smaller running mass at the Higgs mass. So the b loop, which interferes destructively with the top one, is about a
third smaller in the model than in the reference, and hgg comes out above 1 with SM couplings: 1.023 at the base
point of the Scotogenic example, where η has no color.

Probe with SARAH 4.15.1 and SPheno 4.0.5 (three runs at the base point of the Scotogenic example, two of them with
522 = 0):

- with λ3 = λ4 = λ5 = 0 (η decoupled from the Higgs) SPheno's absolute hgg coupling (block `EFFHIGGSCOUPLINGS`)
  changes by 0.01 %: η plays no part;
- with `SPHENOINPUT 521 = 0` it changes by a factor 1.365 (the QCD corrections), but the routine multiplies the
  model and the reference by the same factor, so the ratio does not depend on 521 (the earlier guess);
- with the Yukawa couplings at 160 GeV of the spectrum, r_b ≈ 0.64 and the formula of the routine gives 1.018
  (1.023 in `effC.dat`; the routine runs the couplings to the Higgs mass, which the spectrum does not show);
- with 522 = 0 hgg = 1.000 exactly, and hγγ = 0.988 (the η⁺ loop, which lowers SPheno's absolute hγγ coupling by
  the same 1.2 %); with 522 = 0 and λ3 = λ4 = λ5 = 0 both are 1.000. With 522 = 1 hγγ was 1.033: a mismatch of the
  same kind (+4.6 %) hid the physical −1.2 %.

With 522 = 1 HiggsSignals saw the rates of gluon fusion and h → gg raised by about 5 % (1.023²) in models without
new colored states, and the wrong sign of the η⁺ effect in h → γγ.

<a id="spheno.filenames"></a>
### `spheno.filenames`: 120 characters

*HEPmate works around it.* SPheno keeps only 120 characters of a file name; longer paths go through a short name in
SPheno's folder (PR #3).

<a id="spheno.ifort"></a>
### `spheno.ifort`: the Fortran compiler of the Makefile

*HEPmate works around it.* The `Makefile` of SPheno 4.0.5 and 4.0.8 says `F90 = ifort`; without it HEPmate runs
`make ... F90=gfortran` and says so ([SPheno](steps/spheno.md)).

<a id="sarah.possible_terms"></a>
### `sarah.possible_terms`: CheckModel[] and missing terms

*Documented only.* SARAH's `PossibleTerms`, used by `CheckModel[]`, is not reliable for non-supersymmetric models (SARAH
says so itself): it can report as missing terms that are zero or not Lorentz invariant (Zee-Babu:
`d conj[hp] conj[u]`, `H H conj[hp]`, `H H hp conj[kpp]`). `hepmate check` (and `hepmate sym2int`) are the reference
for missing terms ([SARAH](steps/sarah.md)).

<a id="sarah.block_names"></a>
### `sarah.block_names`: names that SARAH localizes while it computes the vertices

*Stop; HEPmate refuses.* `MakeVertexListFun` (`Package/deriveModel.m`, SARAH 4.15) declares
`Block[{s1, s2, s3, s4, s5, s6, fin, iteration, starttime}]`. `Block` scopes dynamically: while the vertices are
computed, a particle, field or coupling with one of these names has no definitions, and it gets no vertex at all. The
SPheno code then has no coupling of it ([`spheno.no_couplings`](#spheno.no_couplings)). Found with the
same leptoquark model with the component `s1lq` has every coupling, with `s1` none. Mathematica is case-sensitive:
`S1` is fine.

HEPmate: `hepmate sarah` refuses a model that gives SARAH one of these names, and `check` and `status` list it; the
default component of a scalar SU(2) singlet avoids them (S1 → `s10`).

<a id="sarah.complex_matrices"></a>
### `sarah.complex_matrices`: the imaginary part of a non-square matrix

*HEPmate works around it.* SARAH 4.15.5 writes the SPheno code that reads the coupling matrices from the input. For the
real part of an n × m matrix it gives both sizes, for the imaginary part the number of rows twice (lines 1053 and 1054
of `Package/SPheno/SPhenoInOut.m`). Nothing happens with square matrices; with the 2 × 3 Yukawa of two new fermions
with the three lepton doublets, SPheno stops at the first entry of the third column of `IMYIN` ("Problem while reading
YIN", in `Messages.out`) and writes no spectrum. `hepmate spheno --build` gives the imaginary part the sizes of the
real one in HEPmate's copy of the generated code (`tools/SPheno/<Model>/InputOutput_<Model>.f90`), and says so with an ℹ
line; SARAH and its output are not touched. When both sizes agree, because SARAH has been fixed, it does nothing.
Checked on 26 Dec 2026 with a model with two new fermions: with the corrected line SPheno's BR(μ → e γ), which depends
on the phases of that matrix, agrees with the one-loop formula within 0.5 %.

<a id="sarah.calchep_hang"></a>
### `sarah.calchep_hang`: MakeCHep[] does not end

*Unreliable; HEPmate warns.* On the Zee-Babu model `MakeCHep[]` gave `Part 1 of {} does not exist` while writing the
scalars of the CalcHEP particle list, then an endless cascade of string errors (guess: a charged singlet
scalar whose mass state has the name of its gauge state). HEPmate: no CalcHEP files for a model without a dark-matter
candidate unless asked (PR #5), and the timeout message of `hepmate sarah` points here when `MakeCHep[]` was running.

<a id="sarah.micromegas_drivers"></a>
### `sarah.micromegas_drivers`: micrOMEGAs 6 and later

*Environment; HEPmate warns.* SARAH 4.15.1 writes the CalcOmega programs for micrOMEGAs 5 only (`_MOv5.cpp`); they do
not compile with micrOMEGAs 7.1 (`cutRecoilResult`), probably not with 6. Not yet checked with SARAH 4.15.5. HEPmate:
warning in `hepmate get micromegas` and in the step ([micrOMEGAs](steps/micromegas.md)).

## micrOMEGAs and MadGraph

<a id="micromegas.gcc14"></a>
### `micromegas.gcc14`: CalcHEP with GCC 14 and later

*HEPmate works around it.* CalcHEP inside micrOMEGAs 5.3.41 does not compile with GCC 14 or later (incompatible
pointer types; C23 by default in GCC 15). HEPmate adds `-std=gnu17 -fpermissive` to its copy and says so; checked on
a test file, not yet on a real micrOMEGAs ([micrOMEGAs](steps/micromegas.md)).

<a id="madgraph.param_card"></a>
### `madgraph.param_card`: blocks MadGraph cannot read

*HEPmate works around it.* MadGraph rejects SPheno's `DECAY1L` and repeated `DECAY` blocks, and a block missing from
the `param_card` takes the UFO's default value. HEPmate removes those blocks from its copy, sets `SPHENOINPUT 78 = 1`,
and stops if MadGraph still rejects the card ([MadGraph](steps/madgraph.md)).

<a id="madgraph.gfortran15"></a>
### `madgraph.gfortran15`: old Fortran formats

*HEPmate works around it.* gfortran 15 rejects at run time formats of MadGraph 3.5 and earlier; processes are compiled
with `-std=legacy`.

## HiggsTools and Z'-explorer

<a id="higgstools.bindings"></a>
### `higgstools.bindings`: Python bindings

*HEPmate works around it.* Built with scikit-build 1.0, HiggsTools installed without `Higgs._Higgs` (seen on
Ubuntu 26.04; the cause is a hypothesis). HEPmate builds with `scikit-build<1` and `doctor` imports the modules.

<a id="higgstools.charged_production"></a>
### `higgstools.charged_production`: production of charged scalars

*Approximation; HEPmate warns.* SARAH's SPheno writes no production cross sections of charged scalars
(`LEP_HpHm_CS_ratios.dat`, `LHC8_Hplus_hadCS.dat`, `LHC13_Hplus_hadCS.dat`), which HiggsTools needs as soon as there is
one (two-Higgs-doublet models: the step stopped). HEPmate writes them with zeros: HiggsBounds applies no
limit from the direct production of the charged scalars; the limits from top decays (`BR_t.dat`) and from the decays of
the neutral scalars stay. The step prints an ℹ line.

<a id="zprime.out_of_range"></a>
### `zprime.out_of_range`: searches outside their mass range

*Approximation; HEPmate warns.* Each search of Z'-explorer has its own mass range; outside it the program uses
σ_lim = 10⁹ pb, i.e. S ≈ 0, without any message. HEPmate: the verdict uses only the searches with a limit
(`searches_with_limit`), and a ⚠ line names the searches that set no limit at this mass ([Z'-explorer](steps/zprime.md)).

<a id="zprime.invisible"></a>
### `zprime.invisible`: invisible and exotic decays

*Approximation; HEPmate warns.* S(νν) and S(xx) are placeholders in Z'-explorer (tables of 10⁹ pb): an invisible or
exotic decay only widens the Z'. HEPmate warns when more than 10 % of the Z' width goes to νν or to channels outside
the card (dark matter included).

<a id="zprime.dijet_acceptance"></a>
### `zprime.dijet_acceptance`: the jj and bb limits include acceptance and b-tagging efficiency

*Unreliable; HEPmate warns.* The tables `exp_card_1.dat` (jj) and `exp_card_2.dat` (bb) of Z'-explorer 2.0 come from
one ATLAS dijet search with 139 fb⁻¹ (named in its README). There the inclusive limits are on σ × A × BR (the
acceptance of a Z′ is 20–45 %, depending on the mass), and the limits of the category with two b-tagged jets, which
ends at 4.5 TeV as the table does, are on σ × A × ε_b × BR, with a b-tagging efficiency of about 10 % per jet at a
jet p_T of 2 TeV. Z'-explorer divides σ × BR by them (`lib/program.cpp`, `xsBRsim`, no acceptance or efficiency), so
S(jj) is too large by $1/A$ and S(bb) by $1/(A\,\epsilon_b^2)$ or so. Seen in the B−L example: at 4 TeV the bb table
is 4.96·10⁻⁵ pb and the jj one 1.16·10⁻³ pb, 23 times weaker, while a Z′ that decays to $b\bar b$ less often than to
light quarks should be constrained less by bb, not more. HEPmate: ⚠ when the largest S of a verdict comes from jj
or bb (also counted in scans, fits and profiles): an exclusion set by these channels may be false, and the lepton
channels are the ones to quote. *Signature:* the line of `lib/program.cpp` that multiplies σ by BR(bb) alone
(`xsBRsim[11*r + 2]=sigmasim[r]*BR[12*r+1];//bb`).

<a id="zprime.leading_order"></a>
### `zprime.leading_order`: approximations of Z'-explorer

*Documented only.* Leading order, narrow width (HEPmate gives no verdict above Γ/M = 5 %), no interference with
Drell–Yan (the couplings come from SPheno's partial widths, g_L = g_R), cross sections at the tabulated mass nearest
to M_Z' (no interpolation). Listed by `check` and `status` for models with a second U(1).

## Matchete and the EFT chain

<a id="matchete.heavy_vectors"></a>
### `matchete.heavy_vectors`: heavy vector bosons

*Stop; HEPmate stops.* Matchete does not integrate out heavy vector fields at one loop: they cannot in general be
written in a renormalizable form without their mass-generation mechanism, with its vectors, ghosts and Goldstone
bosons (arXiv:2307.08745; also arXiv:2412.01759 for Matchete and Matchmakereft). Not checked whether Matchete 0.6.1
changes this. HEPmate's translation, besides, knows only the SM gauge group (`ParentModel["SM"]`). A model with
any other gauge group stops with return code 2 ([Matchete](steps/matchete.md#supported-translation)).

<a id="matchete.near_degenerate"></a>
### `matchete.near_degenerate`: nearly degenerate heavy masses

*Unreliable; HEPmate warns.* With two heavy masses that differ by one unit in the last place (relative 1.1·10⁻¹⁶),
the Matchete kernel stopped at the recursion limit while writing the coefficients; exactly equal masses
work. Whether differences of 10⁻¹⁰–10⁻⁶ give unstable coefficients without stopping the kernel has not been checked.
HEPmate: a ⚠ line (and a count in scans, fits and profiles) when two heavy masses differ by less than 10⁻⁶ relative
without being equal; `check` and `status` list it for the point of the EFT
chain. Avoid grids that put two heavy masses on top of each other.

<a id="matchete.mathematica_version"></a>
### `matchete.mathematica_version`: Mathematica version

*Documented only.* Matchete 0.6.1 was developed for Mathematica 14.0 and warns with 13.2; the validated runs used 13.2.

<a id="matchete.weinberg_export"></a>
### `matchete.weinberg_export`: the Weinberg operator in WCxf

*HEPmate works around it.* `ExportWCxf` drops C_llHH (it violates lepton number); HEPmate evaluates it separately
([Matchete](steps/matchete.md)).

<a id="dsixtools.eevlr_slha"></a>
### `dsixtools.eevlr_slha`: the block WCeeVLR of DsixTools' SLHA output

*HEPmate works around it.* In DsixTools 2.1 the block `WCeeVLR` (and `IMWCeeVLR`) of `Output_EWmatcher.dat` and
`Output_LEFTrunner.dat` holds wrong entries: the writer (`WriteWC4F` in `Package/output.m`, category 5 and the label
`neelr`) goes through the indices of a general 3×3×3×3 array, and its rows show values of other operators, such as those
of `WCNUVLR` and `WCNDVLR`, including SM-size values (∼10⁻⁶ GeV⁻²) at lepton-flavor-violating positions such as
[1,1,2,3] (seen on a point of the Zee-Babu model). The values inside DsixTools are not affected, only that block of
the file. HEPmate never reads it: the runner of the EFT chain writes the LEFT from DsixTools itself as a WCxf file
([flavio](steps/flavio.md)), and `hepmate dsixtools` reads only the dipole `WCEGAMMA` and the Weinberg operator
([DsixTools](steps/dsixtools.md)). Do not use that block of the files by hand.
*Signature:* the line of `Package/output.m` that writes the block (`WriteWC4F["WCeeVLR","neelr",...,5,0,...]`).

<a id="dsixtools.input_fix"></a>
### `dsixtools.input_fix`: DsixTools rescales an input it "fixes"

*HEPmate works around it.* When `ReadInputFiles` of DsixTools 2.1 finds an input that is not exactly Hermitian, it
says "DsixTools found some inconsistencies in the input and fixed them" and rebuilds the whole operator
(`CheckInput` in `Package/input.m`). The independent entries get the value of `checkAction`, which for the operators
with four equivalent entries (categories 6 and 8: C_ll, C_qq(1), C_qq(3), C_uu, C_dd, C_ee) is the sum over the
equivalent entries (2C for C_ee[2,2,2,3], 4C for C_ee[2,2,3,3]); the dependent entries keep the value of the input
(`SubRedu`); `ToSymmetric` (`Package/tools.m`) then averages them, which gives 5/4 C for C_ee[2,2,2,3] and 7/4 C for
C_ee[2,2,3,3]. Any departure triggers it, even an imaginary part of 10⁻²⁸ where the entry must be real, as Matchete
leaves them. Seen on a point of the Zee-Babu model: C_ee[2,2,2,3] at M_Z was 1.250 times wilson's, C_ee[2,2,3,3]
2.76 times (7/4 of its own running plus the unaffected penguin of C_ee[2,2,2,2]), and BR(τ→3μ) about 1.25² times;
every input without it agreed with wilson to 4·10⁻⁴. HEPmate writes the input of DsixTools exactly Hermitian and
symmetric (each entry is the mean of those the symmetries make equal to it), and if DsixTools still reports a fix of
one of those six operators, `hepmate dsixtools` warns and the runner of the EFT chain does not use the point
(`dsixtools_failed`); fixes of other operators keep the normalization and are not reported. *Signature:* the rule of `checkAction[8]` for C_ee[2,2,2,3] in `Package/input.m` (the sum of
four entries divided by 2); without it, HEPmate neither warns nor refuses the point.

<a id="dsixtools.chl1_matching"></a>
### `dsixtools.chl1_matching`: C_Hl3 in place of C_Hl1 in the matching onto the LEFT

*HEPmate warns.* Before the matching onto the LEFT, DsixTools 2.1 rotates the SMEFT coefficients to the mass basis
(`SMEFTChangeBasis` in `Package/tools.m`, called by `SMEFTLEFTMatch` through `RotateSMEFTParameters`), and one line
rotates the wrong coefficient:

```
MCHl1New=ELh.MCHl3AtScale.EL;     (* MCHl1AtScale *)
```

so the matching uses 2 C_Hl3 where C_Hl1 + C_Hl3 should enter the Z couplings of the left-handed leptons (and C_Hl3
for C_Hl1 in those of the neutrinos), in every flavor entry, with tree-level or one-loop matching. The SMEFT running
is not affected. Found on a point of the Zee-Babu model: the SMEFT at M_Z agreed with wilson to 10⁻³, but
$V_{ed}^{LL}[1211]$, $V_{eu}^{LL}[1211]$ and $V_{ee}^{LL}[1112]$ of the LEFT were 96, 3.4 and 16 times wilson's (and of the opposite sign
for the last two). DsixTools' own tree-level formula (`EWMatchingTree.m`) applied to its SMEFT at M_Z gives wilson's
values with C_Hl1 + C_Hl3 and DsixTools' with 2 C_Hl3, within 10⁻⁴ in the three. In that model the Z penguin
(C_Hl1 + C_Hl3) nearly cancels the four-fermion coefficients (C_lq), so the error decides BR(μ→3e) (14 times wilson's),
μ–e conversion (6 to 8 times) and BR(τ→3e) (8 times); BR(μ→eγ) and BR(τ→3μ) do not depend on it. `hepmate dsixtools`
and `hepmate flavio` with the runner DsixTools warn when C_Hl1 differs from C_Hl3, and scans, fits and profiles count
the points where it does; with DsixTools 2.1, use `--runner wilson` for such observables (HEPmate warns rather than
patch DsixTools). **Fixed in DsixTools 2.1.1** (released on 14 Dec 2026; `hepmate get dsixtools` proposes it): the warning remains for 2.1. *Signature:* that line
in `Package/tools.m`, and `fixed_in` 2.1.1; a fixed DsixTools no longer triggers the warning.

<a id="dsixtools.read_once"></a>
### `dsixtools.read_once`: a second input in the same kernel

*HEPmate works around it.* In DsixTools 2.1 `ReadInputFiles` fills `InputValues`, but the SMEFT running reads
`inputSMEFTrunner`, which is set only when the package is loaded (to the symbol `InputValues`, so the first run reads
its input) and which a run with method 1 or 2 overwrites with fixed values (`SMEFTRunRGEs` in `Package/tools.m`). Every
later run in that kernel repeats the input of the first one (four different inputs gave the same
output). The runner of the EFT chain, which keeps one kernel for a whole scan, calls DsixTools' own
`InitializeSMEFTrunnerInput` (and the matcher and LEFT ones) after each `ReadInputFiles`; `hepmate dsixtools` runs one
input per kernel.

<a id="dsixtools.evolution_matrix"></a>
### `dsixtools.evolution_matrix`: the evolution matrix (RGE method 3)

*HEPmate works around it.* With DsixTools 2.1 and Mathematica 13.2, every run with the
evolution matrix outside HEPmate's runner stopped with `NDSolve::ndsz` at t = log10(M_Z) and gave SMEFT coefficients
of order 10²⁰ at the electroweak scale, for UV scales of 2 and 5 TeV, low scales of 1 and 2 GeV and the simplest
input (only C_ee[2,2,2,3]), while the runner itself, with the same method, gave sensible numbers. Not understood yet.
HEPmate uses NDSolve (method 1), which agreed with wilson to 4·10⁻⁴.

<a id="smelli.scope"></a>
### `smelli.scope`: what smelli covers

*Documented only.* smelli has no dark-matter data and no direct searches; its absolute p-values are dominated by
known SM tensions, so Δ log L relative to the SM is what HEPmate reports, and a fit with smelli alone gives an allowed
region, not a preferred point (`allowed_region_only`; [scans, fits and profiles](scan-fit-plot.md)).
