<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/hepmate-logo-dark.svg">
  <img alt="HEPmate" src="assets/logo/hepmate-logo-light.svg" height="64">
</picture>

# HEPmate

HEPmate is a toolbox for analysing beyond-the-Standard-Model (BSM) models, **designed to be used together with an AI
assistant**. You tell the assistant, in your own words, which model you have in mind and what you want to know about
it; the assistant writes the model file and runs HEPmate, and HEPmate does the physics with the programs that
physicists already use. Everything the assistant does is an ordinary HEPmate command, so HEPmate can equally be run
**by hand, without any assistant**, from the command line.

You describe a model once in a YAML file; HEPmate checks it and drives the usual chain of programs with it:

```
                ┌─► SARAH ──► SPheno ─┬─► micrOMEGAs   (with SARAH's CalcHEP files)
                │                     ├─► HiggsTools    (HiggsBounds, HiggsSignals)
YAML ─► checks ─┤                     ├─► Z'-explorer
                │                     └─► MadGraph      (with SARAH's UFO model)
                ├─► Matchete ─┬─► DsixTools ─► flavio   (or wilson as the runner)
                │             └─► smelli                (with flavio and wilson)
                └─► Sym2Int and GroupMath               (operators; not part of 'all')
```

**How the assistant and HEPmate share the work.** The assistant understands the request, writes the YAML, chooses
the commands, reads the results and explains them. HEPmate and the programs it drives compute every number: a mass,
a relic density, a branching ratio, a likelihood never comes from the language model. The assistant's part is not
deterministic (two sessions with the same question may take different paths), but the numbers are: the same YAML
with the same program versions gives the same results, whoever (or whatever) typed the commands, and a session can
end with the list of commands that reproduces them. The assistant can be HEPmate's own app in
the browser (`hepmate ui`, with a local or a cloud language model), Claude Code or Codex; HEPmate gives each of them
its rules, and they follow them ([how to use HEPmate](usage.md)).

**Without an assistant.** Every feature is a command with its options ([commands](commands.md)), and each page of
this manual shows the command next to the request an assistant would receive. [Features](features.md) lists
everything HEPmate does.

External programs are only *called*: they are neither bundled nor modified, and they keep their own licenses.
HEPmate itself is MIT-licensed.

## Install

One line in a terminal installs HEPmate on Linux, macOS or Windows and prepares a work folder for the app, Claude
Code or Codex; see [install](install.md):

```
curl -LsSf https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh | sh                          # Linux, macOS
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.ps1 | iex"   # Windows
```

From a copy of the repository:

```
pip install -r requirements.txt        # pyyaml, sympy (+ pytest for the tests; numpy, scipy, matplotlib for scan/fit/plot)
python -m pytest -q                    # unit tests, no external program needed
python -m hepmate doctor                # which programs are installed and working
```

Python 3.10 or later. The external programs are optional and each step is skipped, with the reason,
if its program is not configured: Mathematica/`wolframscript` (SARAH, Matchete, DsixTools, Sym2Int), SPheno,
micrOMEGAs, MadGraph5_aMC@NLO, HiggsTools, Z'-explorer, and a Python with `flavio`, `wilson` and `smelli`. All but
Mathematica can be downloaded and added with `hepmate get PROGRAM`
([install](install.md#the-physics-programs-hepmate-get)).

## Quick start

```
python -m hepmate examples/scotogenic.yaml            # consistency checks, Markdown report
python -m hepmate init .. --sarah-src /path/SARAH --spheno-src /path/SPheno --wolframscript /path/wolframscript
python -m hepmate all examples/scotogenic.yaml        # the whole chain, reusing what is already done
```

`hepmate all` takes about five minutes on the Scotogenic example (SARAH 3 min, SPheno 1 min, the rest
well under a minute each). See [pipeline](pipeline.md).

## What do you want to know?

| You want to know... | Ask the assistant, for example | Read |
|---|---|---|
| whether the model is consistent: anomalies, invariant terms, missing terms | "Check `models/my.yaml`." | [checks](check.md) |
| its symmetries, dark matter candidates, lepton and baryon number, how neutrinos get a mass | "Which states are stable, and at which order do neutrinos get a mass?" | [checks](check.md) |
| whether every allowed operator is in the Lagrangian, and the operators of dimension 5 and 6 | "List the operators up to dimension 6 with Sym2Int." | [Sym2Int](steps/sym2int.md) |
| the mass spectrum and the decays | "Compute the spectrum and the decays at the base point." | [SPheno](steps/spheno.md) |
| the relic density and direct detection of the dark matter | "Is the dark matter excluded by direct detection?" | [micrOMEGAs](steps/micromegas.md) |
| whether the Higgs searches and measurements allow the point | "Is the point allowed by HiggsBounds and HiggsSignals?" | [HiggsTools](steps/higgstools.md) |
| whether the LHC excludes the Z′ | "Is the Z′ excluded at the point `heavy`?" | [Z'-explorer](steps/zprime.md) |
| an LHC cross section | "Compute σ(p p → η_R η⁺) at 13 TeV." | [MadGraph](steps/madgraph.md) |
| the low-energy effective theory: Wilson coefficients, their running | "Match the model onto the SMEFT at one loop." | [Matchete](steps/matchete.md), [DsixTools](steps/dsixtools.md) |
| flavour observables: lepton-flavour violation, meson decays | "Give me BR(μ→eγ) and the μ–e conversion rate." | [flavio](steps/flavio.md) |
| whether the model fits the flavour and electroweak data better than the SM | "Compute smelli's Δ log L." | [smelli](steps/smelli.md) |
| all of the above at once | "Run the whole chain and summarise." | [pipeline](pipeline.md) |
| which regions of the parameters are allowed, and the best point | "Scan λ5 and M_N1", "Profile the plane μ_η², M_N1." | [scans, fits and plots](scan-fit-plot.md) |
| figures and tables for a paper, and what to cite | "Make the figure for my paper; give me the BibTeX." | [plots](scan-fit-plot.md#hepmate-plot), [checks](check.md#reports), [cite](pipeline.md#citing-what-was-used) |
| a number derived from the results (a ratio, a loop integral, a conversion) | "Divide BR(μ→eγ) by the limit I give you." | [calculations](calc.md) |
| how much to trust a number | "Is there a known problem with SPheno's BR(τ→3μ)?" | [validation](validation.md), [known limitations](known-limitations.md) |

## Getting started and reference

| You want to... | Read |
|---|---|
| install HEPmate, for the app, Claude Code or Codex | [install](install.md), [Windows](windows.md), [macOS](macos.md) |
| choose between the app, Claude Code, Codex and the command line | [how to use HEPmate](usage.md) |
| set up the work folder, add programs, exchange files with the assistant, clean up | [workspace](workspace.md) |
| write the model YAML | [model format](model-format.md) |
| use the app or `hepmate chat` with a local or cloud language model | [the assistant](assistant.md) |
| see everything HEPmate does | [features](features.md) |
| look up an option | [commands](commands.md) (generated from `--help`) |
| add a new program to the chain; keep a text snapshot of the repository | [adding a step](adding_a_step.md), [bundle](bundle.md) |
| see what is planned | [roadmap](roadmap.md) |

## Language of the interface

English by default; Spanish (`es`), German (`de`), French (`fr`), Italian (`it`), Japanese (`ja`) and Chinese (`zh`) are also available.
The language is chosen, in this order, by `--lang es` on any command, the `HEPMATE_LANG` environment
variable, or `language: es` in `workspace.yaml`. Messages, `--help`, `doctor`, `selftest` and `all` are
translated; JSON keys and step names never are. Agents should pass `--lang en` to get stable text.
The catalogs are `hepmate/locales/*.json`; see [adding_a_step](adding_a_step.md#messages-and-languages)
to correct a translation or add a language.
