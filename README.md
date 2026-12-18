<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo/hepmate-logo-dark.svg">
  <img alt="HEPmate" src="docs/assets/logo/hepmate-logo-light.svg" height="64">
</picture>

A toolbox for analysing beyond-the-Standard-Model (BSM) models, **designed to be used with an AI assistant**: you
ask in words, the assistant writes the model and runs HEPmate, and HEPmate computes. It works just as well **by hand**,
from the command line. You describe a model once in a YAML file; HEPmate checks it and drives the usual chain of
programs with it:

```
                ┌─► SARAH ──► SPheno ─┬─► micrOMEGAs   (with SARAH's CalcHEP files)
                │                     ├─► HiggsTools    (HiggsBounds, HiggsSignals)
YAML ─► checks ─┤                     ├─► Z'-explorer
                │                     └─► MadGraph      (with SARAH's UFO model)
                ├─► Matchete ─┬─► DsixTools ─► flavio   (or wilson as the runner)
                │             └─► smelli                (with flavio and wilson)
                └─► Sym2Int and GroupMath               (operators; not part of 'all')
```

The work is split in two. The assistant's part is creative and **not deterministic**: it reads your question,
chooses conventions, writes the YAML and decides what to run, and two sessions with the same question need not take
the same path. Everything after that is **deterministic**: the checks, the programs and the calculations are
HEPmate's code and the programs themselves, the language model never produces a number, and the same YAML with the
same versions gives the same results. Every session can therefore end with the short list of commands that
reproduces all its numbers. The assistant can be HEPmate's own app in the browser (with a local or a cloud model),
Claude Code or Codex ([docs/usage.md](docs/usage.md)). External programs are only called, never bundled or
modified.

## Install

Copy one line into a terminal; it installs HEPmate (with its own Python) and asks three questions: the language,
what to use it with (the HEPmate app in the browser, Claude Code, Codex) and the work folder. See
[docs/install.md](docs/install.md).

**Linux and macOS** (Terminal):

```
curl -LsSf https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh | sh
```

**Windows** (PowerShell):

```
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.ps1 | iex"
```

`hepmate doctor` says which physics programs HEPmate finds; `hepmate init` adds the ones you already have to the
work folder, and `hepmate get PROGRAM` downloads one (it asks which version and shows where it comes from first;
Mathematica needs your licence and is never downloaded). The first time the app opens, a short guide sets up the
language model, finds, adds or downloads the programs, and copies an example model. `hepmate update` and
`hepmate uninstall` do what they say.

## From a copy of the repository

```
pip install -r requirements.txt
python -m pytest -q
python -m hepmate examples/scotogenic.yaml                 # consistency checks
python -m hepmate init .. --sarah-src /path/SARAH --spheno-src /path/SPheno --wolframscript /path/wolframscript
python -m hepmate doctor                                   # which programs work
python -m hepmate all examples/scotogenic.yaml             # the whole chain (about 5 min)
```

## Documentation

Start with [docs/index.md](docs/index.md), which says what to ask for each physics question, and
[docs/usage.md](docs/usage.md), which explains how to work with the app, Claude Code, Codex or the command line.
[docs/features.md](docs/features.md) lists everything HEPmate does, each with its command and its page. The same
pages, as a PDF manual, are attached to every release (`python docs/build_manual.py` builds it; needs pandoc and
xelatex).

| | |
|---|---|
| Installing and the work folder | [install](docs/install.md), [workspace](docs/workspace.md) |
| Writing a model | [model format](docs/model-format.md), [checks](docs/check.md) |
| Running the programs | [the chain](docs/pipeline.md) (`all`, `status`, `doctor`, `cite`), one page per program in [docs/steps/](docs/steps/) |
| Exploring a model | [scans, fits, profiles and plots](docs/scan-fit-plot.md), [calculations](docs/calc.md) |
| The HEPmate assistant | [app and chat](docs/assistant.md), with a local or a cloud language model |
| Reliability | [validation](docs/validation.md), [known limitations](docs/known-limitations.md) |
| Reference | [all the options](docs/commands.md), [roadmap](docs/roadmap.md), [adding a program](docs/adding_a_step.md) |

The interface speaks English by default, and also Spanish, German, French, Italian, Japanese and Chinese
(`--lang es`, `HEPMATE_LANG`, or `language:` in `workspace.yaml`).

## Citation

If you use HEPmate in a scientific publication, please cite:

> A. Vicente, "HEPmate: your AI companion for high energy physics" (the arXiv number will be added here when the
> paper appears).

Please also cite the programs that HEPmate drives, where much of the real work is done: `hepmate cite
models/<name>.yaml` lists the references of those your model used (`--bibtex` gives BibTeX).

Every release of HEPmate is archived on Zenodo. GitHub's "Cite this repository" button gives the entry of the
version you use, from [CITATION.cff](CITATION.cff).

## License

HEPmate is released under the [MIT license](LICENSE). The programs it drives keep their own licenses.
