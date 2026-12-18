# Validation

Every step except MadGraph has been checked against an independent result (MadGraph has a regression value only,
see below). The reference case is the Scotogenic model at
the point of `examples/scotogenic.yaml` (M_N = 1, 2, 3 TeV, m_η ≈ 5 TeV, matching scale 5000 GeV).
`hepmate selftest --full` repeats the chain `matchete → dsixtools → flavio` and compares with these values
(3 % tolerance); the stored reference values and the versions they were obtained with are in
`hepmate/data/scotogenic_reference.json`. The flavio numbers of the table below and of the LFV section were computed
with the runner wilson (the selftest keeps `--runner wilson`); the runner DsixTools, the default, is compared with wilson and with the analytic result in "flavio with the runner DsixTools"
below. The DsixTools numbers were computed with its NDSolve method (`RGEsMethod` 1),
the one HEPmate uses. On 9 Dec 2026, C_ee at M_Z from DsixTools 2.1 (NDSolve, Hermitian input) agreed with wilson to
4·10⁻⁴ for single coefficients and for the C_ee block of a Zee-Babu point; a few departures were DsixTools' own
problems, which HEPmate works around ([`dsixtools.input_fix`](known-limitations.md#dsixtools.input_fix),
[`dsixtools.evolution_matrix`](known-limitations.md#dsixtools.evolution_matrix)). DsixTools 2.1.1 (14 Dec 2026), which
fixes [`dsixtools.chl1_matching`](known-limitations.md#dsixtools.chl1_matching) and carries the fixes made after the
2.1 release (SMEFT RGEs among them), gave every number of `selftest --full --smelli` as 2.1 did (BR(μ→eγ) 1.33·10⁻¹³;
those checked do not depend on C_Hl1).

| Step | Quantity | HEPmate | Reference | Result |
|---|---|---|---|---|
| SARAH → SPheno → micrOMEGAs | Ω h², x_f, masses, events | 16 numbers | hand-made implementation | all within 2 % (largest 0.5 %: Ω h² and M_N3)¹; σ_SI: next row² |
| SARAH → SPheno → micrOMEGAs | σ_SI(p) of a real singlet scalar, M_S = 1 TeV, λ_HS = 0.3 | 7.894·10⁻¹⁰ pb | micrOMEGAs' own `SingletDM` model (5.3.41) | agrees (0.03 %)² |
| SARAH → MadGraph | σ(pp → η_R η⁺), 13 TeV, benchmark (m_ηR = 202.5, m_η⁺ = 239.1 GeV) | 1.273·10⁻² ± 2.2·10⁻⁵ pb | none yet: regression value (MadGraph 3.4.2, 13 Nov 2026; same σ with the step's own `param_card` and a hand-cleaned one) | — |
| Matchete | m_ν = −C_llHH v² (Weinberg operator, dim. 5) | c = +1, deviation 4.5·10⁻¹⁶ | analytic one-loop formula at order v² | signs and phases agree |
| Matchete (dim. 6) | 28 traces, 51 non-zero coefficients (453 with flavour) | under one minute | no analytic reference yet | — |
| DsixTools | BR(μ→eγ) | 1.33·10⁻¹³ (with SMEFT running) | one-loop analytic 1.57·10⁻¹³ (SPheno 1.58·10⁻¹³) | 0.85: RG running (see below) |
| DsixTools | BR(μ→eγ), no SMEFT running | 1.54·10⁻¹³ | analytic formula 1.57·10⁻¹³ | agrees |
| flavio | BR(μ→eγ), τ→ℓγ, ℓ→3ℓ | 1.27·10⁻¹³ (μ→eγ) | one-loop analytic (Toma–Vicente) | 0.80–0.86 for all six modes: RG running (see below) |
| flavio, runner DsixTools | BR(μ→eγ), τ→ℓγ, ℓ→3ℓ, CR(μ→e) | 1.33·10⁻¹³ (μ→eγ) | runner wilson; one-loop analytic | 1.016–1.047 times wilson; 0.83–0.87 of the analytic for the six modes (see below) |
| smelli | Δ log L (global) | −0.12 (almost all in `lfv`: −0.13) | other sectors ≈ 0, as expected for lepton-only coefficients | consistent |

¹ Obtained when HEPmate's SPheno input still left out the imaginary parts of the Yukawas (see "Complex couplings in
SPheno" below); both implementations ran with the same real Yukawas. With the phases, Ω h² at the
benchmark goes from 4.03·10⁻⁴ to 4.01·10⁻⁴; the comparison with the hand-made implementation has not been redone.

² After HEPmate gave c, b and t in SARAH's CalcHEP model the running masses that their Yukawa
couplings use ([micrOMEGAs](steps/micromegas.md#changes-to-sarahs-files)); before, σ_SI was 3.9·10⁻¹⁰ pb. The
Scotogenic comparison of the first row was made before that change: with it, at the benchmark of
`sarah.spheno.input`, σ_SI(p) goes from 1.210·10⁻²⁷ to 2.152·10⁻²⁷ pb and Ω h² from 4.010·10⁻⁴ to 4.020·10⁻⁴, so the σ_SI of the hand-made implementation no longer agree; whether that implementation
had the same inconsistency was not checked, and it has not been redone with those masses. With the hand-made
implementation HEPmate is therefore compared in Ω h², x_f, the masses and the events (Ω h² moved by 0.25 %, which
keeps it within the 2 % of the row; the comparison itself was not redone), and σ_SI is validated with micrOMEGAs'
own `SingletDM` model (second row), which agrees to 0.03 %.

The MadGraph row is at the benchmark of `sarah.spheno.input` (M_N = 300, 400, 500 GeV), not at the point of this
page (with m_η ≈ 5 TeV the cross section would be many orders of magnitude smaller). It is a regression value: it
checks that later versions of HEPmate and of the programs give the same cross section (see "Versions for 1.0"),
not that the cross section is right; there is no independent check of it.

Neutrino masses (singular values, eV) at the Scotogenic point: 3.852·10⁻⁵, 5.011·10⁻³, 3.505·10⁻² at the
UV scale and 3.501·10⁻⁵, 4.554·10⁻³, 3.185·10⁻² at M_Z.

## LFV at the `matchete:` point: SPheno, flavio and the analytic result (14 Nov 2026)

Three independent calculations of the same point: SPheno (full theory at one loop, no RG running), flavio
(Matchete coefficients at 5 TeV, SMEFT and WET running with `wilson`) and the one-loop analytic formulas of
Toma and Vicente (arXiv:1312.2840), evaluated with the complex Yukawas of the YAML, tree-level masses,
α = α(0), BR($\tau\to\mu\nu\bar\nu$) = 0.1739 and BR($\tau\to e\nu\bar\nu$) = 0.1782; the Z penguin is left out (suppressed by $m_\alpha m_\beta/m_Z^2$).
The analytic numbers were computed in a chat session (a short Python evaluation of the published formulas); being
specific to this model, the formulas are not part of HEPmate and only the numbers are kept here.

| Observable | Analytic (one loop) | SPheno | flavio | flavio / analytic | SPheno / analytic |
|---|---|---|---|---|---|
| BR(μ→eγ) | 1.570·10⁻¹³ | 1.577·10⁻¹³ | 1.274·10⁻¹³ | 0.81 | 1.00 |
| BR(τ→μγ) | 2.617·10⁻¹² | 2.692·10⁻¹² | 2.192·10⁻¹² | 0.84 | 1.03 |
| BR(τ→eγ) | 4.238·10⁻¹³ | 4.239·10⁻¹³ | 3.492·10⁻¹³ | 0.82 | 1.00 |
| BR(μ→3e) | 1.376·10⁻¹⁵ | 1.554·10⁻¹⁵ | 1.099·10⁻¹⁵ | 0.80 | 1.13 |
| BR(τ→3μ) | 1.274·10⁻¹³ | 5.501·10⁻¹³ | 1.090·10⁻¹³ | 0.86 | **4.32** |
| BR(τ→3e) | 5.26·10⁻¹⁵ | 5.227·10⁻¹⁵ | 4.281·10⁻¹⁵ | 0.81 | 0.99 |
| CR(μ→e, Al) | — | 1.892·10⁻¹⁵ | 2.613·10⁻¹⁵ | — | — |
| CR(μ→e, Au) | — | 2.792·10⁻¹⁵ | 4.919·10⁻¹⁵ | — | — |

SPheno 4.0.5 with `MODSEL 5 = 2`, flavio 2.7.1, wilson 2.5.2. These differences are worth discussing in the
validation section of the paper: none of them is an error of HEPmate any more, but each one shows how far two
"correct" codes can be apart.

**Dipoles: RG running.** SPheno agrees with the analytic one-loop result (0–3 %). flavio is 16–19 % lower in the
three radiative modes, and DsixTools 15 % lower in μ→eγ (1.33·10⁻¹³; without running it gives 1.54·10⁻¹³): the
EFT codes resum the QED and electroweak logarithms between the matching scale (5 TeV) and m_ℓ, which a fixed-order
one-loop calculation does not contain. The suppression is a little larger for μ→eγ (longer running) than for τ→ℓγ.
Without the phases of the Yukawas (see below) SPheno gave 1.25·10⁻¹³ for μ→eγ: its
"agreement" with flavio (ratio 1.02) was a coincidence of two effects of the same size.

**ℓ→3ℓ in flavio.** With the WCxf symmetry factors (see below) flavio lies at 0.80–0.86 of the analytic result in
the three modes, the same suppression as the dipoles. BR(τ→3μ) is box-dominated here: Matchete's coefficient
$C_{ll}[2223] = -8.36\cdot 10^{-12}\,\mathrm{GeV}^{-2}$ agrees with the analytic box $e^2 B/4 = -9.13\cdot 10^{-12}\,\mathrm{GeV}^{-2}$ up to the penguin
contributions, and this agreement fixes the relative weight of the two box terms (see next paragraph), which
cancel strongly at this point.

**ℓ→3ℓ in SPheno: four differences.** SPheno's BR(τ→3μ) is 4.3 times the analytic and the EFT result. The
analytic box has two terms, $\tfrac{1}{2} D_1(\xi_i,\xi_j)$ and $\sqrt{\xi_i\xi_j}\, D_2(\xi_i,\xi_j)$ ($\xi = M_N^2/m_{\eta^+}^2$), the second from the Majorana mass
insertion on the N line. Two tests with a single coupled N (all other Yukawas zero, m_η⁺ ≈ 1008 GeV), one dominated
by the box (y₁μ = 1, y₁τ = 0.1) and one by the photon penguins (y₁μ = 0.05, y₁τ = 1, box below 1 %):

| M_N1 (GeV) | ξ | BR(τ→μγ) SPheno / analytic | BR(τ→3μ), box test: SPheno / analytic | BR(τ→3μ), penguin test: SPheno / analytic |
|---|---|---|---|---|
| 500 | 0.25 | 1.029 | 2.14·10⁻¹² / 8.97·10⁻¹³ | 2.08·10⁻¹⁴ / 8.13·10⁻¹⁵ |
| 1500 | 2.2 | 1.029 | 2.62·10⁻¹³ / 6.93·10⁻¹⁴ | 5.25·10⁻¹⁵ / 1.41·10⁻¹⁵ |
| 3000 | 8.9 | 1.029 | 3.34·10⁻¹⁴ / 1.32·10⁻¹³ | 1.13·10⁻¹⁵ / 2.11·10⁻¹⁶ |

The six τ→3μ numbers (real couplings) are reproduced within 1–3 % by the analytic formula with three changes:

1. *No Majorana-insertion box.* Found in the generated code (SARAH 4.15.1): the diagram (`conj[etp],Chi,etp,Chi`,
   generic SFFS, the `−0.5·MMD0` term of `VLL`) exists only in `CalculateBox4Lcross`, which `LowEnergy_<Model>.f90`
   evaluates for the index sets (3,1,2,2), (3,2,1,1), (3,2,1,2), (3,1,2,1) but not for (2,1,1,1), (3,1,1,1),
   (3,2,2,2); `Calculate_Lto3Lp` uses only the non-crossed `O4l`. Its ratio to the included FSSF diagram, with
   SPheno's loop-function conventions, equals ξD₂/(½D₁) exactly (sign included) for any ξ.
2. *Opposite sign of the interference between the dipole and the other amplitudes* (non-dipole penguin and box).
   Located: `CalculateGamma2l` and the normalisation in `LowEnergy_<Model>.f90` give, for the N–η⁺ loop, exactly
   K2 = +A_D and K1 = −A_ND in the normalisation of Toma–Vicente (checked numerically for any ξ). The CR(μ→e) routine
   uses these K's consistently: with $K_{1L} - K_{2R} = -(A_{ND} + A_D)$ it reproduces SPheno's CR to four digits, and the EFT
   agrees (see the CR paragraph). `Calculate_Lto3Lp` combines the same K's with the opposite relative convention, so
   the dipole interference in ℓ→3ℓ has the wrong sign.
3. *α(M_Z) in the photonic terms* ($e^2 = 4\pi\alpha(M_Z)$ in `Calculate_Lto3Lp`, although the code comment says α(0)).

The remaining 1–3 % is the same factor 1.029 seen in τ→μγ (masses). A fourth difference matters only with complex
couplings: in the generated code K1, K2(gt1,gt2) go as Σᵢ y*ᵢ,gt1 yᵢ,gt2 while the box coefficients `O4l(gt1,gt2,gt3,gt4)`
go as Σ yᵢ,gt1 y*ᵢ,gt2 (…), i.e. the penguins are complex-conjugated with respect to the box. With the four changes the
three ℓ→3ℓ modes of `examples/scotogenic.yaml` (with phases, MODSEL 5 = 2) are reproduced within 0.5 % (μ→3e,
τ→3e) and 2.4 % (τ→3μ, the mass factor above); without the fourth change μ→3e is 25 % off.

The analytic sign is supported by the independent EFT calculation: flavio / analytic is 0.80, 0.81
and 0.86 for μ→3e, τ→3e and τ→3μ, as expected from the running of the dipoles (0.81–0.84); with SPheno's sign it
would be 0.96, 1.00 and 0.68. For now we therefore do not consider SPheno's ℓ→3ℓ reliable: the interference sign is
in generic FlavorKit code and presumably affects any model with both dipole and non-dipole contributions (only this
model tested), the missing box any model with Majorana fermions in the loops, and the conjugation any model with
complex couplings.

*Check with a patched SPheno.* The same SPheno 4.0.5 and generated code, compiled again (gfortran; the unpatched
build reproduces every digit of the original output), with the four corrections added and
switched on at run time: the Majorana-insertion box copied from `CalculateBox4Lcross` into `CalculateBox4L` for
identical leptons, the sign of K2 flipped and K1, K2 complex-conjugated in `Calculate_Lto3Lp`, and α(0) there. Ratio
to the analytic one-loop result:

| Case | SPheno as generated | SPheno with the four corrections |
|---|---|---|
| BR(τ→3μ), box test, M_N1 = 500 / 1500 / 3000 GeV | 2.39 / 3.78 / 0.25 | 1.025 / 1.027 / 1.027 |
| BR(τ→3μ), penguin test, M_N1 = 500 / 1500 / 3000 GeV | 2.56 / 3.72 / 5.36 | 1.030 / 1.034 / 1.034 |
| BR(μ→3e), BR(τ→3e), BR(τ→3μ) at the `matchete:` point | 1.13 / 0.99 / 4.32 | 1.004 / 1.000 / 1.025 |

The residual 2.5–3.4 % is the mass factor 1.029 seen in τ→μγ. With the corrected SPheno, flavio / SPheno is 0.80,
0.81 and 0.84 in the three ℓ→3ℓ modes, the same as in the dipoles: the remaining difference is RG running. The rates
cannot tell whether the penguins or the box carry the wrong conjugation. HEPmate does not patch SPheno; until the
generated code is fixed, SPheno's BR(ℓ→3ℓ) is regarded as unreliable.

**CR(μ→e): nuclear inputs and running.** SPheno (FlavorKit) uses the point-nucleus approximation of Kuno and
Okada (Z_eff and F_p: Al 11.5 and 0.64, Au 33.5 and 0.16), with the dipole entering as a vector coupling to the
proton with $e^2 = 4\pi\alpha(M_Z)$; flavio uses the overlap integrals D, V^(p), V^(n), S of Kitano, Koike and Okada
(hep-ph/0203110). The muon capture rates agree to 0.05 %. Written as overlap integrals, SPheno's V^(p) is 0.94
(Al), 0.98 (Ti) and 0.81 (Au) times Kitano's, and its dipole integral (including the α(M_Z) factor) 1.09, 1.17
and 1.09 times D. Applied to the same coefficients, SPheno's nuclear treatment gives 1.5 % less in Al and 19 % less
in Au. The rest is running: CR(μ→e) is dominated by the vector couplings, and the four-lepton operators mix into
the semileptonic ones through closed lepton loops (leaving out `ll`, `le`, `ee` at the matching scale lowers flavio's
CR(Al) from 2.61·10⁻¹⁵ to 2.13·10⁻¹⁵). Reading the same coefficients at 91 GeV instead of 5 TeV (a device to switch
off the SMEFT running, not a calculation) and applying SPheno's nuclear treatment reproduces SPheno within 2 %:

| | Al | Au |
|---|---|---|
| flavio (Matchete at 5 TeV, full running) | 2.61·10⁻¹⁵ | 4.92·10⁻¹⁵ |
| flavio, coefficients read at 91 GeV | 1.95·10⁻¹⁵ | 3.39·10⁻¹⁵ |
| the same with Kuno–Okada nuclear inputs as in SPheno | 1.92·10⁻¹⁵ | 2.75·10⁻¹⁵ |
| SPheno | 1.89·10⁻¹⁵ | 2.79·10⁻¹⁵ |

The ratio CR(Au)/CR(Al) is 1.88 with Kitano's integrals and 1.48 in SPheno. A detail for FlavorKit: α(M_Z) in the
photon coupling at q² ≈ −m_μ² raises the dipole part of CR by about 8 % with respect to α(0).

**Two HEPmate errors found and fixed with this comparison (14 Nov 2026).**
- *Complex couplings in SPheno.* SARAH's SPheno reads the `IM...IN` blocks only with CP violation switched on
  (`MODSEL 5 = 2`); with the default it writes "CP violation is switched off" and "Ignoring block IMYn" in
  `Messages.out` and uses real Yukawas. The SPheno numbers obtained before the fix had no phases (at the
  benchmark BR(μ→eγ) was 1.57·10⁻⁹ instead of 2.21·10⁻⁹; at the `matchete:` point 1.25·10⁻¹³ instead of
  1.58·10⁻¹³; Ω h² 4.03·10⁻⁴ instead of 4.01·10⁻⁴; σ(pp → η_R η⁺) unchanged). `hepmate spheno` now sets
  `MODSEL 5 = 2` when an `IM...IN` block has a non-zero entry and warns if SPheno says it ignored one.
- *WCxf symmetry factors.* Matchete writes the Lagrangian as a sum over all flavour indices (C_ll[2223] =
  C_ll[2322], both multiplying the same operator); WCxf lists each operator once, with the sum of the equivalent
  entries. The export took one entry, so the four-lepton part of ℓ→3ℓ came out 4 times too small (flavio's τ→3μ
  was 3.83·10⁻¹⁴) and CR(μ→e) about 11 % too small (through the running). The export now applies the factors
  (`ll`, `qq1`, `qq3`, `uu`, `dd`: up to 2; `ee`: up to 4; `qque`) and checks the result with `wilson`. DsixTools
  takes the full arrays as given (both entries), which HEPmate already passed.

## flavio with the runner DsixTools (15 Dec 2026)

The same point and the same Matchete coefficients (Matchete 0.6.1, one loop, 5 TeV) through `hepmate flavio
--runner dsixtools` and `--runner wilson`, with Mathematica 13.2, flavio 2.7.1 and
wilson 2.5.2 and DsixTools 2.1.1 (NDSolve). All eight observables are lepton-flavour violating, so the runner passes only the
coefficients of that sector, with no SM run (816 WCxf coefficients of the LEFT at 1 GeV for the muon observables and
1.8 GeV for the tau ones). The run with wilson reproduces the numbers of the LFV table above to the digits printed;
the analytic column is that of the same table.

| Observable | Analytic (one loop) | flavio, DsixTools | flavio, wilson | DsixTools / wilson | DsixTools / analytic | wilson / analytic |
|---|---|---|---|---|---|---|
| BR(μ→eγ) | 1.570·10⁻¹³ | 1.332·10⁻¹³ | 1.274·10⁻¹³ | 1.046 | 0.85 | 0.81 |
| BR(τ→μγ) | 2.617·10⁻¹² | 2.289·10⁻¹² | 2.192·10⁻¹² | 1.044 | 0.87 | 0.84 |
| BR(τ→eγ) | 4.238·10⁻¹³ | 3.647·10⁻¹³ | 3.492·10⁻¹³ | 1.044 | 0.86 | 0.82 |
| BR(μ→3e) | 1.376·10⁻¹⁵ | 1.147·10⁻¹⁵ | 1.099·10⁻¹⁵ | 1.044 | 0.83 | 0.80 |
| BR(τ→3μ) | 1.274·10⁻¹³ | 1.112·10⁻¹³ | 1.090·10⁻¹³ | 1.020 | 0.87 | 0.86 |
| BR(τ→3e) | 5.26·10⁻¹⁵ | 4.483·10⁻¹⁵ | 4.281·10⁻¹⁵ | 1.047 | 0.85 | 0.81 |
| CR(μ→e, Al) | — | 2.656·10⁻¹⁵ | 2.613·10⁻¹⁵ | 1.016 | — | — |
| CR(μ→e, Au) | — | 5.008·10⁻¹⁵ | 4.919·10⁻¹⁵ | 1.018 | — | — |

The two runners agree within 5 %. The difference is largest (4.4–4.7 %) in the radiative modes and in μ→3e and
τ→3e, which follow them here, and smaller in τ→3μ (2.0 %), box-dominated at this point, and in CR(μ→e) (1.6–1.8 %).
Both lie below the fixed-order one-loop result by the RG running between 5 TeV and m_ℓ (see "Dipoles: RG running"),
DsixTools a little less (0.83–0.87) than wilson (0.80–0.86). The μ→eγ value equals that of DsixTools alone in the
first table (1.33·10⁻¹³). Each runner has its own implementation of the SMEFT running, the matching onto the LEFT
and the LEFT running; which of these differences gives the 2–5 % has not been traced.

## Matchete with a leptoquark and a vector-like lepton: tree level (12 Dec 2026)

The `leptoquark_s1` and `vll` examples (one-loop matching, Matchete 0.6) against the tree-level results of the
literature (`dev/check_eft_tree.py`):

| model | coefficient | Matchete | tree level | ratio |
|---|---|---|---|---|
| S1, M = 1999 GeV, λ_L = 0.1 (s, b with μ), scale 2 TeV | C_lq⁽¹⁾[2222] | +6.346·10⁻¹⁰ | $+\lambda^2/(4M^2) = +6.255\cdot 10^{-10}$ | 1.015 |
| | C_lq⁽³⁾[2222] | −6.393·10⁻¹⁰ | $-\lambda^2/(4M^2)$ | 1.022 |
| | C_lq⁽¹⁾[2223], C_lq⁽³⁾[2223] | | | 1.014, 1.015 |
| E (1, 1, −1), M = 1000 GeV, y_E = 0.05 (μ), scale 1 TeV | C_Hl⁽³⁾[22] | −6.231·10⁻¹⁰ | $-y^2/(4M^2) = -6.250\cdot 10^{-10}$ | 0.997 |
| | C_Hl⁽¹⁾[22] | −6.251·10⁻¹⁰ | $-y^2/(4M^2)$ | 1.000 |

The differences, 0.3–2 %, are the one-loop parts. In the first run C_Hl⁽¹⁾ of the vector-like lepton came out
symbolic: Matchete's `NumericReplacementsSM` gives numbers to the Higgs parameters of the EFT (`cH2`, `cH4`) but not
to those of its SM model (`μ2`, `λ`, written `Coupling[μ2, {}, 2]`), so every coefficient with a Higgs-mass
insertion (311 of dimension 6 in that model) stayed symbolic and was silently left out of DsixTools. HEPmate now
gives them the values of Matchete's `ParametersSM` ($\mu_2 = m_h^2/2$, $\lambda = m_h^2/v^2$, the same normalisation; the log says
`HEPMATE_SMHIGGS`), and warns when a coefficient of dimension 5 or 6 stays symbolic. With that, the vector-like
lepton passes 1313 values in 39 operators to DsixTools (910 in 33 before), and C_Hl⁽¹⁾ is the value in the table.
The line `symbolic: N` of the Matchete step says how many coefficients stayed symbolic.

## Generator validation (SARAH models)

The SARAH models generated from YAML were compared, with `hepmate compare`, against three hand-made
implementations: Scotogenic, DarkBS (`examples/darkbs.yaml`) and the 3221 model (`examples/rdk.yaml`). Large
multiplets were validated with the DM7 (a real scalar 7-plet, `examples/dm7.yaml`) and the 533 model
(fermionic and scalar triplets, a fermionic 5-plet and a Yukawa with explicit contraction,
`examples/m533.yaml`), including the `validate` stage that checks masses, gauge vertices and quartics in
SARAH at tree level.

## Fermion SU(2) triplets in SARAH/SPheno (15 Nov 2026)

Tested with hand-written SARAH models (SARAH 4.15.1, SPheno 4.0.5), outside the generator:

- **One generation, no mixing with the leptons** (SM + Σ(1,3,0), Weyl fields as mass states, the format the
  generator writes): compiles and runs. For $\overline{M} = 1000$ GeV at $Q \approx 160$ GeV, m(Σ±) = 959.20 GeV and m(Σ⁰) = 959.13 GeV:
  the −4 % is the $\overline{\rm MS}$ → pole conversion, $M_{\rm pole} = \overline{M}(Q)\,[1 + (\alpha_2 C_2/4\pi)(4 + 3 \ln Q^2/M^2)]$ with $C_2 = 2$ (this also
  explains an earlier "1876 GeV for an input of 2000 GeV"). The splitting, 69 MeV, is below SPheno's precision
  (expected ≈ 165 MeV): see `sarah.spheno.mass_splittings` in [SPheno](steps/spheno.md).
- **Three generations** (type-III seesaw): SARAH's beta function of the Majorana mass has wrong indices
  (`(-48 g2^2 MSig[i2,i2] + ...)/4`; the coefficients are right) and SPheno stops in the RGE running (error −1006).
  Three one-generation fields give right beta functions and, with the beta function corrected by hand in the
  three-generation code, the same spectrum to every digit. The generator now writes the split form (see
  [model format](model-format.md)). An explicit SU(2) contraction of `MSig Sig.Sig` does not help.
- **Automatic split, whole chain** (`examples/scoto_triplet.yaml`: Scotogenic model with a Z2-odd Σ of three
  generations, M_Σ entries 1000, 1500, 2000 and 100 GeV in (1,2); SARAH, SPheno, micrOMEGAs): SARAH writes the
  beta functions of `Ms1 ... Ms23` with the right structure ($-12\, g_2^2 M_k$ plus the Yukawa terms; $-24\, g_2^2 M_{kl}/2$ for
  the off-diagonal ones), the inputs are translated (MINPAR 7–12, `YS1IN`–`YS3IN`), and SPheno gives
  m(Σ±) = 942.62, 1440.16, 1879.03 GeV and |m(Σ⁰)| = 942.55, 1440.12, 1879.00 GeV (tree level 980.7, 1519.3,
  2000 GeV; the shift is the $\overline{\rm MS}$ → pole conversion). The splittings (30–70 MeV) are again below SPheno's
  precision; `mass_splittings` sets them to 0.165 GeV. micrOMEGAs runs on the split model (η⁰ dark matter,
  210.8 GeV, Ω h² = 6.6·10⁻³).
- **Known limits of SPheno when Σ⁰ mixes with the neutrinos** (type-III seesaw, Σ⁰ inside `Fv`): light neutrino
  masses are right with loop masses (6.8 / 15.1 / 34.9 meV vs 6.9 / 15.3 / 35.3 meV from the tree-level seesaw
  formula) and Σ± agrees with the formula above, but the Σ⁰ pole mass is about 2 % of M too low with respect to Σ±
  (19 / 30 / 40 GeV for M = 1000 / 1500 / 2000 GeV), consistent with a missing finite part of the gauge loop.
  The same triplet outside `Fv` is fine. Do not trust the heavy Σ⁰ mass of such models at that level.
  `QuadruplePrecision = {Fv}` in `SPheno.m` (which HEPmate does not write) makes the loop masses fail.

## Versions for 1.0: SARAH 4.15.5, SPheno 4.0.8, MadGraph 3.8.1 (6 Dec 2026)

The Scotogenic example run with the newest versions (SARAH and SPheno downloaded with a browser, see
[install](install.md#sites-that-only-let-browsers-through); MadGraph 3.8.1 from launchpad) in a new work folder,
`hepmate all --only sarah,spheno,micromegas,madgraph`, `spheno --point tev`, then `micromegas` and `madgraph`
on the spectrum of the base point. Every number agrees with the validated versions (SARAH 4.15.1, SPheno 4.0.5,
MadGraph 3.4.2) to the digits printed:

| Point | Quantity | SARAH 4.15.5 + SPheno 4.0.8 | Before |
|---|---|---|---|
| base | m(η_R) = m(η_I), m(η⁺) | 202.52, 239.082 GeV | 202.52, 239.07 GeV |
| base | $m_h$; $M_{N_{1,2,3}}$ | 124.686; 299.994, 399.347, 495.56 GeV | — |
| base | BR(μ→eγ) | 2.21·10⁻⁹ | 2.21·10⁻⁹ |
| tev | BR(μ→eγ) | 1.577·10⁻¹³ | 1.577·10⁻¹³ |
| tev | BR(τ→3μ) | 5.501·10⁻¹³ | 5.501·10⁻¹³ |
| base | Ω h², micrOMEGAs 5.3.41 (`…_MOv5.cpp` of SARAH 4.15.5) | 4.010·10⁻⁴ (x_f = 30.1; DM η_I) | 4.01·10⁻⁴ |
| base | σ(pp → η_R η⁺), 13 TeV, MadGraph 3.8.1 | 1.2740·10⁻² ± 1.9·10⁻⁵ pb | 1.2730·10⁻² ± 2.2·10⁻⁵ pb (0.3 σ) |

Also seen: the ℓ→3ℓ problem of FlavorKit is still there in SARAH 4.15.5 (the same BR(τ→3μ)); the `Makefile` of
SPheno 4.0.8 still names `ifort` (HEPmate ran `make F90=gfortran`); the default Wolfenstein parameters of SPheno 4.0.8
are those of 4.0.5 (the reference of the CKM check). Not covered by this run: the CKM check itself (no vector-like
quarks), the EFT chain (it does not use these programs) and the other examples. SARAH 4.15.5, like 4.15.1, writes
CalcOmega programs for micrOMEGAs 5 only. Direct detection at the base point: σ_SI = 1.210·10⁻²⁷ pb
(proton), 1.245·10⁻²⁷ pb (neutron), no earlier value to compare with in this page. With HEPmate's changes to SARAH's CalcHEP files (masses of c, b, t
as their Yukawa couplings, annihilation into $W^*W$ and $Z^*Z$): σ_SI = 2.152·10⁻²⁷ pb (proton), 2.195·10⁻²⁷ pb (neutron),
Ω h² = 4.020·10⁻⁴ (x_f = 30.1), same channels.

## Timings

`hepmate selftest --full`: about 60 s. `hepmate all` on the Scotogenic example: about 5 min (SARAH 176 s,
SPheno 53 s, Matchete 32 s, DsixTools 25 s, flavio 6 s, micrOMEGAs 4 s).

## Known limits of the validation

- SPheno is validated against the same hand-made implementations and, for the LFV dipoles, against the analytic
  one-loop formulas; it is not yet inside `selftest` (the reference BR(μ→eγ) = 1.577·10⁻¹³, with phases, is
  stored). Its ℓ→3ℓ disagrees with the analytic and the EFT result for four understood reasons (see above).
- The analytic LFV reference was evaluated in a chat session; the formulas are model-specific and not part of HEPmate.
- Dimension-6 Matchete coefficients have no analytic reference; their physical content is checked only through
  the downstream observables.
- MadGraph has no independent check: σ(pp → η_R η⁺) at the benchmark is a regression value only.
- The runner DsixTools is compared with wilson and the analytic result at a single point.
- smelli uses the experimental data it ships, which may predate the latest MEG II results.

## Note on the SPheno numbers (MODSEL)

The numbers of the LFV section above were obtained on 14 Nov 2026 with `MODSEL 5 = 2` (complex couplings).
All other SPheno numbers on this page were reproduced on 13 Nov 2026 with `MODSEL 1 = 0` (HEPmate's default) in the input,
with SARAH 4.15.1 and SPheno 4.0.5. The same binary run on the same inputs with `MODSEL 1 = 0` and `1` gives identical
spectra and flavour observables at both points (benchmark and `matchete:` point), so `MODSEL 1` has no effect here.
The same is expected for other HEPmate models, whose `SPheno.m` has only low-scale boundary conditions (not
tested). SPheno's output always says `1 1 # GUT scale input`, whatever the input says: that line is fixed text in
the generated output routine.
