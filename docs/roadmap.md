# Roadmap

What HEPmate does not do yet and is planned or under consideration. Problems of the external programs, and what
HEPmate does about each, are in [known limitations](known-limitations.md); what has been checked against independent
results is in [validation](validation.md).

## Planned after version 1.0

- **Neutrino data by construction in scans.** In models with Majorana neutrinos, parametrize the Yukawas so that the
  neutrino masses and mixings are reproduced at every point, with the master parametrization (more general than
  Casas–Ibarra). The idea is to take from the Weinberg coefficient that Matchete computes the matrix that multiplies
  the Yukawas, and to scan the free matrices of the general solution. Until then, the neutrino data enter a scan or a
  fit as data of the `likelihood:` block.
- **Quark Yukawas that reproduce the CKM matrix.** In models where the SM quarks mix with vector-like quarks, SPheno
  reproduces the quark masses but not necessarily the CKM matrix; HEPmate checks it and warns (see
  [SPheno](steps/spheno.md#the-ckm-matrix-with-vector-like-quarks)). Fixing the Yukawas so that masses and mixings
  are reproduced by construction is planned together with the item above.
- **micrOMEGAs 6 and later.** SARAH writes drivers for micrOMEGAs 5 only, so the `micromegas` step needs
  micrOMEGAs 5 today (`hepmate get micromegas` and the step say so). A driver of HEPmate's own for the current
  micrOMEGAs API is planned.
- **Invariants of large multiplets from GroupMath.** The contractions of large multiplets (a scalar 7-plet, a fermion
  5-plet) are written by hand in the YAML today. Generating them with GroupMath needs the change between GroupMath's
  basis of each representation and SARAH's, and an agreement on the basis of couplings with the checks and Matchete.
- **Mass mixing of heavy and light fermions in the EFT chain.** A gauge-invariant bilinear of a heavy and an SM
  fermion (`m_Ee ec E` of a vector-like lepton) is left out of the translation to Matchete, and its value must be 0:
  with it neither field has a definite mass in the unbroken phase, which Matchete needs. The planned fix rotates the
  fields with the same quantum numbers at each point (here $e^c_i$ and $E^c$, so that $M' = \sqrt{M_E^2 + \sum_i |m_{Ee,i}|^2}$
  and $y_E$ becomes a combination of $y_E$ and $Y_e$), and checks that dropping the change of Y_e (Matchete uses its own SM
  Yukawas) is consistent. Unlike the neutrino mixing of a seesaw, which comes from a Yukawa and appears only after
  electroweak symmetry breaking, this is a mass term of the unbroken phase.

- **Open checks of SPheno**: the one-loop Z′ mass of a gauged B−L 4 % below
  the input at g_BL = 0.3 (with the low scale Q = 160 GeV; less with Q = M_Z′), and the muon mass 1.5 % below the
  physical one in a model where the muon mixes with a vector-like lepton. Neither is understood yet (with
  `SPHENOINPUT 55 = 0`, tree-level masses, the Z′ mass is the input).
- **The jj and bb searches of Z'-explorer with their acceptance and b-tagging efficiency.** Their limits include
  both, and Z'-explorer compares them with σ × BR ([`zprime.dijet_acceptance`](known-limitations.md#zprime.dijet_acceptance)):
  HEPmate warns. Applying the acceptance and the efficiency of the search would make S(jj) and S(bb) usable.

- **References by version for other programs.** `hepmate cite` chooses the papers of a program by the version used
  (`by_version` in `hepmate/data/references.json`); only micrOMEGAs has ranges so far. Which papers go with which
  version of SARAH, SPheno, MadGraph, DsixTools, flavio, smelli or HiggsTools is still to be decided with their
  authors' recommendations.

## Under consideration

- **Terms that break a global symmetry on purpose and effective operators.** Soft breaking terms (a mass for a
  Majoron, for example), intentional zeros in the completeness check, and higher-dimensional operators, with a clear
  message when a program of the chain cannot take them.
- **One-loop decays of SPheno** (`IncludeLoopDecays`): they crash in some models, and HEPmate does not generate
  them (it reads the tree-level decays); reading them is under consideration.
- **More sampling algorithms.** HEPmate scans with random, Latin-hypercube, Sobol and grid sampling, refines around a
  region, fits and profiles; it has no Markov-chain or nested sampling. For those, a model prepared with HEPmate can be
  scanned with a dedicated tool.

Requests and reports are welcome as issues of the repository.
