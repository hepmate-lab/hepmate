# Releases and the public repository

Decided by the user on 18 Dec 2026, when 1.0.0 was published.

## Two repositories

- **`hepmate-lab/hepmate-dev`** (private): where HEPmate is developed. Every change is a pull request here, with its
  history, its branches and the diary (`dev/open-issues.md`).
- **`hepmate-lab/hepmate`** (public): one commit per release, `HEPmate X.Y.Z`, tagged `vX.Y.Z`, whose tree is the
  `git archive` of the release commit of `hepmate-dev`. That leaves out what `.gitattributes` marks `export-ignore`
  (the diary); everything else, `dev/` included, is published. Nothing is developed or edited in the public
  repository directly, not even the README: a change there would be lost at the next release.

The installer installs the latest release of the public repository (`releases/latest`), so users get a change only
when it is released. Zenodo archives every release of the public repository (concept DOI for all versions, one DOI
per version).

Remotes: a clone of the development repository points to `hepmate-dev`
(`git remote set-url origin https://github.com/hepmate-lab/hepmate-dev.git`). A clone that still says
`hepmate-lab/hepmate` would pull and push the public repository; the public one refuses a push of the development
history, but check `git remote -v` before pushing.

## Making a release

1. **Version pull request** in `hepmate-dev`: `__version__` (`hepmate/__init__.py`), `version:` and
   `date-released:` of `CITATION.cff`, the manual rebuilt (`python docs/build_manual.py`; its cover takes the
   version), and a line in the diary. Patch versions (1.0.1) for fixes, minor versions (1.1.0) for new features.
2. After the merge, from a clone of `hepmate-dev` on `main`, with nothing uncommitted:
   ```
   sh dev/publish.sh X.Y.Z
   ```
   It checks the version, replaces the files of a clone of the public repository (`../hepmate-public` by default)
   by the tree of the release and commits `HEPmate X.Y.Z`. Nothing is pushed or tagged: look at
   `git -C ../hepmate-public show --stat HEAD` (it lists what changed since the previous release). The script prints
   the commands of the next two steps.
3. **The commit, without the tag**: `git -C ../hepmate-public push origin main`. Users do not get it yet, because the
   installer and `hepmate update` take the latest release. Then **GitHub Actions** on the public repository, where it is
   free: "Run workflow" with all systems, which runs Linux, Windows and macOS (it replaces the run that the push
   started). If something fails, correct it in `hepmate-dev` and run `dev/publish.sh` again: the public repository then
   has one more commit with the same title; the tag goes on the last one.
4. **The tag, only when everything is green**: the two commands that the script printed (`git tag -a vX.Y.Z` on that
   commit, `git push origin vX.Y.Z`).
5. **GitHub release** in the public repository: tag `vX.Y.Z`, title `HEPmate X.Y.Z`, notes with what changed, the
   PDF of the manual built from the release commit as `hepmate-manual.pdf`; not a pre-release.
6. **Checks**: the one-line installer says the new version, `hepmate update` takes an installation of the previous
   release to the new one and there is a new record on Zenodo.

## Contributions from outside

Issues and pull requests arrive at the public repository. A pull request is not merged there: its change is
applied in `hepmate-dev` (as a patch, crediting its author with a `Co-authored-by:` line), goes out with the next
release, and the public pull request is closed with a note that says in which version it is.

## Next release

Nothing yet.

## 1.1.0 (27 Dec 2026)

Planned as 1.0.1 until 26 Dec 2026; 1.1.0 because it has new features. The notes of its GitHub release come from this list.

- Native Windows (dev PR #73, merged): two failures of the CI of the public repository, file names in
  `tests/test_profile.py` and `UnicodeEncodeError` of the exported figure script on a cp1252 console. They do not
  affect Linux, macOS or Windows with WSL.
- American English in the whole repository and new keywords in `CITATION.cff` (dev PR #75).
- `hepmate --version` (also `-v`) says where HEPmate comes from.
- The paper, arXiv:2612.31523, in the README, `CITATION.cff` (`doi:`, `preferred-citation`) and `hepmate cite`, with
  the Zenodo DOI badge in the README (step 10 of the release of 1.0.0).
- Vector-like SU(2) doublets: the terms with the partner of the pair are translated to Matchete with the right SU(2)
  contraction, and a lone state (a doubly charged lepton, say) is written for SARAH without its 1x1 matrix, with
  which SPheno did not compile. Neutrinos are Majorana for SARAH by default when lepton number is broken.
- A VEV that breaks lepton number (a gauged B−L, a singlet Majoron) no longer hides the Majorana neutrino masses: the
  check said "no Majorana mass at any order" for `examples/bl_zprime.yaml`, a type-I seesaw.
- Neutral fermions with a charge under a declared unbroken symmetry other than Z_2 (a dark U(1), a Z_8, a conserved
  lepton number) are Dirac fermions for SARAH: their two halves were separate states without the mass term that joins
  them, so massless. Neutral scalars with opposite charges under a residual Z_N mix (one with the conjugate of the other).
  **Results of such models made with 1.0.0 are wrong.** So are those of a model that breaks lepton number, without
  `sarah.neutrino` in its YAML, if its neutrinos came out massless.
- **To say first in the notes of the release:** after the update, `hepmate status` marks the SARAH output of every model
  as outdated; `hepmate all` makes it again, with SPheno and what follows, once per model. Scans, fits and profiles
  are not redone: run `hepmate all` before a new one and repeat with another `--label` those of the models above.
- A Majorana fermion of one generation that mixes with nothing (one singlet N) is written for SARAH without its 1x1
  mixing matrix, with which SPheno did not compile.
- A complex coupling matrix that is not square (two new fermions and three lepton doublets) no longer stops SPheno: an
  error in the code that SARAH writes, corrected in HEPmate's copy (`sarah.complex_matrices`).
- `Im(...)` of a parameter is accepted inside the expressions of `--tie`, `--require` and `derived:`.
- README: a section "Author" (asked by the user on 22 Dec 2026).
- Two models can run SPheno at the same time in one work folder: each run has its own folder in `results/`, and only one
  compilation runs at a time. Before, their `Messages.out` and HiggsBounds files could mix without an error.
- `hepmate all`, the app and `hepmate chat` gave the `site-packages` of HEPmate to the programs that have a Python of their
  own (HiggsTools, flavio, smelli). If that Python is of another version, they stopped with "Unable to import required
  dependency numpy". Version 1.0.0 has this defect; there, the same steps work when they are run one by one in a terminal.
- Figures in the paper style: `<` and `>` in the legend were printed as inverted exclamation and question marks (`|`, `_`,
  `{`, `}` and `\` were wrong too). `--usetex` had the same problem and lost what follows a `%`. Limits are written as
  1.5 × 10⁻¹³. The shading of `--curve ...;shade=above|below` is now over the regions, which hid it. An exported script that
  already exists is kept as it is: to get the new shading, delete it and export again, or change its `zorder`. The exported
  figure no longer loses the ticks at the ends of the axes.
- **New feature:** the subagents `model-runner` and `result-reviewer` for Claude Code and Codex, used only when the user
  asks. `hepmate update` adds them to existing work folders.
- **New feature:** the app can be used from a phone, with the programs on the computer (`docs/assistant.md`, "From your
  phone"): every open page follows the same conversation, the sidebar no longer covers the chat on a narrow screen, the
  browser can install it as an app and `hepmate ui --set-password` adds a password.
