# Z'-explorer

The LHC searches for a Z' boson that decays into pairs of Standard Model particles (resonances into jj, bb, tt, ee,
μμ, ττ, WW and Zh), with Z'-explorer 2.0, from the mass and the decays of the Z' in the spectrum that
`hepmate spheno --run` writes. Z'-explorer works at leading order and needs no event generation, so a point takes a
fraction of a second.

> **Ask the assistant:** "Is the Z′ of `models/darkbs.yaml` at the point `zveto` excluded by the LHC searches?"\
> **It runs:** `hepmate spheno models/darkbs.yaml --run --point zveto`, then
> `hepmate zprime models/darkbs.yaml --point zveto`\
> **Results:** `results/<Model>/zprime_zveto/summary.json` (`allowed`, `S_max`, `channel_max`, S of every search,
> the widths)

## Usage

```
hepmate get zprime                                    # download it (GitHub) and add it; asks the version
hepmate init .. --zprime-src /path/Z--explorer-2.0    # or add a clone you have (copied and compiled)
hepmate spheno model.yaml --run                       # the spectrum, with the decays of the Z'
hepmate zprime model.yaml                             # results/<Model>/zprime/
hepmate zprime model.yaml --point heavy               # after spheno --point heavy
```

In `hepmate all` the stage `zprime` runs after `spheno` at the base point, when Z'-explorer is set up. Scans, fits
and profiles run it at every point (a point the searches exclude has no χ²): see
[scans, fits and profiles](../scan-fit-plot.md#z-explorer-at-every-point). A spectrum
without a Z' (no state called `VZp` in block MASS, no PDG 32) is skipped with a line, and `hepmate status` shows a
`zprime` row only for models with a second U(1) gauge group.

## Installing it

Z'-explorer is a GitHub repository (`ro-sanda/Z--explorer-2.0`, GNU GPL 3.0) with no releases: `hepmate get zprime`
offers its default branch (`main`) and the commit it points to, downloads the archive of that branch into the folder
of programs (`Zprime-explorer-main/`, with a `VERSION` file such as `2.0 (main 2091815)`) and adds it with
`hepmate init --zprime-src`, which copies the program to `tools/Zprime/` and compiles it there (`make` in `lib/`,
which calls `g++`; `make` and `g++` are checked before downloading). `--zprime-src` takes the clone of the
repository or the folder `Z'-explorer 2.0` inside it. `hepmate doctor` shows the version of the copy and whether it is
compiled. Validated version: `main` at commit 2091815 (downloaded, compiled and run through HEPmate); the
sha256 of that archive is kept in the recipe, and a download whose sha256 differs is reported (GitHub may rebuild the
archive of the same commit). When the branch has moved to another commit, the list marks it as not tested.

## What Z'-explorer does

Read in its source code (`lib/program.cpp`, `lib/aux.cpp`, commit 2091815 of 22 Jul 2024):

- **Input card** (`incard/card_1.dat`, 26 columns per row): M_Z' in TeV; g_L, g_R of u, d, c, s, b, t, e, μ, τ;
  Γ(νν), Γ(WW), Γ(Zh) in TeV; $m_\chi$ in TeV and $g_{\chi,L}$, $g_{\chi,R}$ of a Dirac fermion $\chi$; Γ(xx) in TeV, the width into
  anything else. The input widths are added as they are to the widths it computes.
- **Widths** it computes: $\Gamma = N_c M (g_L^2 + g_R^2)/(24\pi)$ for each fermion pair, massless (also for b); for the top
  $\Gamma = \frac{N_c M}{48\pi}\, \beta \left[(g_R - g_L)^2 (1 - 4r) + (g_R + g_L)^2 (1 + 2r)\right]$ with $r = (m_t/M)^2$,
  $m_t = 0.174$ TeV.
- **Production**: the sum over u, d, c, s, b of tables made with MadGraph at 13 TeV for a Z' with unit couplings,
  weighted by g_L² + g_R² of each quark, at the tabulated mass nearest to M_Z' (from 0.4 to 8.1 TeV, no
  interpolation).
- **S = σ_pred / σ_lim** per channel, with σ_lim at the mass of the search's table nearest to M_Z'. Each search has
  its own mass range (jj 1.2–7.0 TeV, bb 1.2–4.5, tt 0.5–7.0, ee 0.2–5.4, μμ 0.2–5.4, ττ 0.2–4.0, WW 1.0–4.5,
  Zh 0.8–4.5 TeV in that version); at the first or the last mass of a table it uses σ_lim = 10⁹ pb, so outside the
  range of a search S ≈ 0 without any message. `in_range` in the summary says which searches have a limit. The jj
  and bb tables are limits on σ × A × BR and σ × A × ε_b × BR (acceptance and b-tagging efficiency included) but
  are compared with σ × BR, so S(jj) and S(bb) come out too large: a verdict set by them is flagged
  ([`zprime.dijet_acceptance`](../known-limitations.md#zprime.dijet_acceptance)).
- S(νν) and S(xx) are placeholders (their tables are 10⁹ pb everywhere): an invisible or exotic decay only widens
  the Z'. S(χχ) is a mono-jet recast for Dirac-fermion dark matter with M_Z' ≤ 2.5 TeV; HEPmate does not use it
  (m_χ and g_χ are 0 in the card) and puts any decay into dark matter in Γ(xx).
- **Output**: `output/1.dat` (fixed point, 12 decimals) with the inputs, S of the 11 channels, the total width and
  a flag for Γ/M > 5 %; `extra/2.dat` with the 15 partial widths.

## From SPheno to the input card

SPheno computes the couplings of the Z' but prints only its mass, its width and its branching ratios. At leading
order Z'-explorer uses the couplings of a light fermion only through g_L² + g_R² (in the production and in the
width) and those of the top through its width, so the partial widths of the spectrum fix everything it uses,
whatever the Z–Z′ and fermion mixing. HEPmate:

- reads the Z' (the state block MASS calls `VZp`, whatever its code: SARAH gave it 31 in DarkBS; else PDG 32;
  `--pdg` gives another) and its `DECAY` block (the `DECAY1L`
  blocks of one-loop decays are not read);
- enters each pair $f\bar f$ of Standard Model fermions (the three light generations: PDG 1–6, 11, 13, 15) as g_L = g_R,
  with the coupling that Z'-explorer's own formula turns back into SPheno's width;
- puts Z′ → ν_i ν_j of the three light neutrinos in Γ(νν), W⁺W⁻ in Γ(WW), Z h(125) in Γ(Zh), and everything else
  (flavour-violating pairs, new states such as the vector-like fermions or dark matter, three-body decays, and the
  decays below SPheno's output threshold for branching ratios, `SPHENOINPUT 12`) in Γ(xx) = Γ_total − the rest, so
  that Z'-explorer's total width is SPheno's;
- checks after each run that the widths Z'-explorer computed (`extra/2.dat`) are those of the spectrum (a note if
  they differ by more than 2 %).

A Z' with no width into u, d, c, s or b in the spectrum (none, or below SPheno's output threshold) is not produced
at all in Z'-explorer: its S are 0, and the output says that this is no production, not a limit passed with margin
(`no_production` in the summary).

Lost in the translation: the split between L and R and the signs (they matter for the interference with Drell–Yan
and for asymmetries, which Z'-explorer does not include anyway). If SPheno's widths into quarks include QCD
corrections, the couplings, and so the production, come out a few per cent high (not checked).

## Verdict

The point is **excluded** if the largest S among the searches that have a limit at
that mass is above 1. There is **no verdict** (`allowed: null`, with `reason`) when M_Z' is outside the
cross-section tables (`mass_outside_tables`), when no search has a limit at that mass (`no_search_at_this_mass`) or
when Γ/M > 5 % (`wide`: the narrow-width approximation of Z'-explorer does not hold).

## Output

`results/<Model>/zprime/summary.json` (`zprime_<NAME>/` with `--point NAME`, `zprime_matchete/` with
`--matchete-point`): `pdg`, `mass_GeV`, `width_GeV`, `width_ratio`, `widths_GeV` (per channel), `width_xx_GeV` and
`xx_decays`, `br_sum` (the sum of the branching ratios SPheno printed), `card` (the 26 numbers sent), `S` (the 11
channels), `in_range`, `searches_with_limit`, `S_max`, `channel_max`, `allowed`, `reason`, `width_check`, `notes`
and `version`. Next to it: `zprime_card.dat`, `zprime_output.dat` (`output/1.dat`), `zprime_widths.dat`
(`extra/2.dat`), `zprime.log`, and `run/`, the private folder where the program ran (links to its tables, so runs
in parallel do not share files).

## Example and what has been tried

The example model is DarkBS (`examples/darkbs.yaml`), whose Z′ couples to the Standard Model fermions only through
their mixing with vector-like fermions; its base point is the benchmark of the reference input (M_Z′ = 4 TeV,
g_X = 1). The step was written from the program's source code and tested with a fake Z'-explorer that does what that
code does (`tests/zprime_fakes.py`) and spectra written by hand.

**Run with the real programs** (Ubuntu, `hepmate get zprime --version main`, the build took 1 s, SARAH 4.15.1 and
SPheno 4.0.5): at the DarkBS base point SPheno gives the Z′ (PDG 31) Γ = 3080 GeV, Γ/M = 77 %: the vector-like
fermions (X = ±2, the quark doublet at 1 TeV, the lepton states at 1.73 TeV) are open channels with g_X = 1 (about
0.42 TeV of width per Dirac component with charge 2). Γ(μμ) = Γ(νν) = 94.3 GeV: with $\lambda_{L,2} = 1$ and $v_P = 2$ TeV the
second lepton doublet mixes with $L_L$ at $\theta \approx 55^\circ$ ($\tan\theta = \lambda v_P/(\sqrt{2}\, m_L) = 1.41$), so the light $\mu_L$ carries an X
charge $2 \sin^2\theta = 1.33$. The widths into quarks (λ_Q = 3·10⁻³) are below SPheno's output threshold, there is no Z–Z′ mass
mixing at tree level and the input sets g1X = 0: no production, every S = 0, and no verdict anyway because of Γ/M.
The benchmark does not exercise the veto: the named point `zveto` does (`hepmate spheno examples/darkbs.yaml --point
zveto --run`, then `hepmate zprime examples/darkbs.yaml --point zveto`): M_Z′ = 2 TeV, g_X = 0.2, $\lambda_{Q,2} = \lambda_{Q,3} = 0.3$,
so v_P = 5 TeV, the vector-like quarks at about 1.8 TeV and leptons at 3.7 TeV are heavier than M_Z′/2, s, c and b
mix with Q_L with sin²θ ≈ 0.7 and μ_L with L_L with sin²θ ≈ 0.93. A tree-level estimate with Z'-explorer's own tables
(couplings from the charges and the mixing angles, not from SPheno) gave Γ/M ≈ 1 % and S(μμ) ≈ 7. The real chain
gives Γ = 20.0 GeV (Γ/M = 1.0 %), Γ($s\bar s$) = 3.57, Γ($c\bar c$) = 3.10, Γ(μμ) = Γ(νν) = 3.64,
Γ($b\bar b$) = 0.34, Γ($t\bar t$) = 0.26, Γ($u\bar u$) = 0.04 and Γ(xx) = 5.41 GeV (flavour-violating pairs $s\bar b$, $c\bar t$, $u\bar c$ and pairs with
a vector-like quark); S(μμ) = 17.2, S(jj) = 0.20, S(bb) = 0.11: **excluded** by μμ; `width_check` = 9·10⁻⁹. It is a
test point, not a viable one (with $\lambda_{Q,2} = \lambda_{Q,3}$ the Z′ couples to $\bar b s$).

**Scan with the real programs:** `hepmate scan examples/darkbs.yaml --point zveto
--param MINPAR.21=1500:4000 --param MINPAR.20=0.05:0.5:log --points 16 --method grid` (M_Z′ from 1.5 to 4 TeV,
g_X from 0.05 to 0.5) ran SPheno, HiggsTools and Z'-explorer at every point (1.3 s per point): HiggsBounds excludes
none, μμ excludes the 14 points with a verdict (S from 1.5 to 29), and the two points at g_X = 0.5 and 3.2 and
4 TeV have no verdict (Γ/M = 13 % and 15 %).

**Caveat: the CKM matrix is not physical where the quark mixing is large.** With $v_P = M_{Z'}/(2 g_X)$ large, the
doublet $(Q_2 + Q_3)/\sqrt{2}$ mixes almost maximally with $Q_L$ ($\tan\theta \approx 12$ at $M_{Z'} = 4$ TeV, $g_X = 0.05$). SPheno's block
MASS still gives the input quark masses, but the mixing matrices do not reproduce the CKM matrix: summing over
the four doublets, $Z_{UL} Z_{DL}^T$ gives $|V_{ud}| = 0.446$ and $|V_{us}| = 0.895$ at that point, and the state SPheno labels u
(2.5 MeV) is 79 % the vector-like doublet. The X-charged up-type partner of s_L, which should be mostly c, is the
lightest up-type state, so the Z′ couples to it with g = 0.056 and is produced from uū: S(μμ) = 1.48 at 4 TeV,
and S falls only by a factor 12 from 1.5 to 4 TeV. HEPmate and Z'-explorer translate that spectrum correctly; the
point does not describe the observed quarks, so the exclusions in that region do not hold. HEPmate warns: after
every run of SPheno with vector-like quarks, HEPmate computes
the CKM matrix from the mixing matrices and warns when it is far from the SM (one line per point in `hepmate spheno`,
one line with the count at the end of scans, fits and profiles; see
[SPheno](spheno.md#the-ckm-matrix-with-vector-like-quarks)). Yukawas that reproduce the masses and the CKM matrix by
construction are left for a later version, together with the master parametrization (see the [roadmap](../roadmap.md)).
