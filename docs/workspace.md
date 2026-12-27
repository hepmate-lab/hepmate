# The work folder

HEPmate can run inside a *work folder*: a directory that holds private copies of the programs, the
model files and all results. In this mode **nothing is written outside it**; a command that asks for
a path outside (for example `--sarah-dir` pointing at your original SARAH) refuses to run. Your own
installations are read once, to be copied.

> **Ask the assistant:** "Add my SARAH in `~/Mathematica/Applications/SARAH-4.15.5` to the work folder."\
> **It runs:** `hepmate init . --sarah-src ~/Mathematica/Applications/SARAH-4.15.5`, after asking you to copy it in
> `exchange/` if its rules keep it inside the work folder (in `hepmate ui`, the first-run guide does it with buttons)

## Create it

`hepmate install` creates one (see [install](install.md)), or by hand:

```
hepmate init ~/HEPmate                                  # an empty work folder: no program yet
hepmate init ~/HEPmate --sarah-src /path/SARAH --spheno-src /path/SPheno --wolframscript /path/wolframscript
```

(From a copy of the repository, `python -m hepmate init ..`, where `..` is the folder that contains `hepmate/`.)
This creates `models/`, `results/`, `exchange/`, `tools/` and `workspace.yaml`, plus `tools/SARAH` and `tools/SPheno` when
they are given. From any subfolder the commands find the work folder by themselves (they look for
`workspace.yaml` upwards), so no paths are needed afterwards.

Every program is optional. A program is configured only when `workspace.yaml` lists it: without SARAH or SPheno
the checks still work, `hepmate doctor` shows `–` with the option that adds it, and `sarah`/`spheno` stop with
the command to add it.

Programs are added to an existing work folder with the same command, from an installation you already have; or
downloaded and added in one go with `hepmate get PROGRAM` (see [install](install.md#the-physics-programs-hepmate-get)),
which unpacks them in the folder of programs of the user (`~/.local/share/hepmate/programs/` on Linux) and then runs
this same `init`:

| Option | What it does |
|---|---|
| `--sarah-src DIR` | copies SARAH, without its `Output/` folder |
| `--spheno-src DIR` | copies SPheno |
| `--micromegas-src DIR` | copies micrOMEGAs and recompiles the copy (it stores its own path when compiled) |
| `--madgraph-src DIR` | copies MadGraph5_aMC@NLO, without your process folders |
| `--matchete-src DIR` | copies Matchete (`matchete` loads the copy) |
| `--dsixtools-src DIR` | copies DsixTools, Mathematica version |
| `--flavio-python PYTHON` | records the Python that has `flavio`, `wilson` (and `smelli`); it is run, not copied |
| `--higgstools-src DIR` | copies the HiggsBounds and HiggsSignals datasets of `DIR` (`hbdataset/`, `hsdataset/`) to `tools/HiggsTools/` and records the Python of `DIR/venv/` that has HiggsTools (run, not copied) |
| `--higgstools-python PYTHON` | with `--higgstools-src`: another Python that has HiggsTools |
| `--zprime-src DIR` | copies Z'-explorer (the clone of its repository, or its folder `Z'-explorer 2.0`) to `tools/Zprime/` and compiles the copy (`make`, `g++`) |
| `--sym2int-src DIR` | copies Sym2Int (`DIR` has `Sym2Int.m`) and the `GroupMath/` folder next to it to `tools/Sym2Int/` |
| `--wolframscript PATH` | records the `wolframscript` executable |

If a copy already exists, the same command *repairs* it instead of copying again. `--force` redoes
a copy; the previous one is renamed to `*.old-<date>`, never deleted.

## What is inside

```
workspace.yaml              paths (relative to the folder), provenance, tool versions, language
tools/                      private copies of SARAH, SPheno, micromegas, MG5, Matchete, DsixTools, and the
                            datasets of HiggsTools (HiggsTools/hbdataset, HiggsTools/hsdataset), Zprime (Z'-explorer),
                            Sym2Int (Sym2Int/Sym2Int and Sym2Int/GroupMath)
models/                    model files
exchange/                  files you and the assistants leave for each other (see below)
results/<Model>/<step>/  logs, generated scripts, inputs, spectra, summary.json of every step
results/<Model>/runs.json what each stage ran on, for hepmate status (see pipeline)
.hepmate-assistant/         outputs of the commands the assistant ran, backups of the files it edited, and for
                            hepmate ui its conversations and ui-settings.json (language, setup_done)
.hepmate-install.json       what hepmate install wrote here, with hashes (see install)
CLAUDE.md, .claude/         for Claude Code, and AGENTS.md, .agents/, .codex/ for Codex, with docs/ and examples/,
                            if hepmate install prepared the folder for them
```

`workspace.yaml` is plain YAML (`layout:` is written by HEPmate, see below). Keys you may edit by hand:
`language` (`en`, `es`, `de`, `fr`, `it`, `ja`, `zh`),
the paths, and the `assistant:` block (the language model of this folder and `run_command`; see
[assistant](assistant.md)). `hepmate doctor` writes the detected program versions under `versions`; for what is
broken (✗ or ⚠) it also prints the command that sets it up (`→ hepmate init <folder> --sarah-src <SARAH folder>`),
which `--json` gives for every row that is not ok as `fix` (for a program that is not set up at all, `hepmate get
<program>`). The first run of the app does the same with buttons
([assistant](assistant.md#the-first-run)).

## The exchange folder

`exchange/` is where you and the assistants (Claude Code, Codex, `hepmate chat`/`hepmate ui`) leave files for each
other. The assistants cannot read or write outside the work folder, so this is the place:

- **for you to give them files**: data from a paper, a table of points for `hepmate scan --from exchange/points.csv`,
  a draft of a model, a list of benchmark values. Put a copy there and tell the assistant its name; in `hepmate ui`
  the **Attach files** button does both (see [the assistant](assistant.md#the-graphical-interface-hepmate-ui)).
- **for them to give you files**: tables and CSV files they put together, notes, a report, and (in `hepmate ui`)
  copies of figures or tables of `results/` that you asked for.

The assistants may create files there freely; they change or overwrite a file of yours only when you ask, and
`hepmate ui` keeps a backup of the old version in `.hepmate-assistant/backups/`. `results/` stays reserved for the
HEPmate commands. `hepmate clean` and `hepmate reset` never touch `exchange/`.

An older work folder without `exchange/` gets it from `hepmate init <folder>`, `hepmate update`, the first start of
the assistant, or simply when you create it yourself.

## Things outside HEPmate's control

Mathematica writes its configuration to `~/.Mathematica` and `~/.Wolfram`, and `pip install` puts
dependencies in your Python environment. Nothing else leaves the work folder.

## Work folders of older versions (`hepmate migrate`)

`layout:` in `workspace.yaml` is the version of the layout of the work folder (currently 2; a folder without the key
has version 1). When a new version of HEPmate changes the layout, the old one keeps working, and

```
hepmate migrate              # list what would change
hepmate migrate --yes        # do it
```

brings the folder up to date. `hepmate update` offers to do it for every work folder prepared with
`hepmate install`, and `hepmate doctor` shows a `⚠` row while it is pending. The changes so far:

1. result folders under their former names, `eft/`, `dsix/` and `spheno_eft/`, become `matchete/`, `dsixtools/`
   and `spheno_matchete/` (until then they are read where they are);
2. the Spanish names of older work folders, `modelos/` and `resultados/`, become `models/` and
   `results/` (until then HEPmate uses the Spanish ones when the English folder does not exist; if both exist,
   `migrate` stops and asks you to merge them by hand).

Folders are renamed, never copied or deleted. The paths that HEPmate stored inside the results are rewritten with
the new names: the JSON files under `results/` (`runs.json`, whose commands the **Run** button of `hepmate ui`
replays; `scan.json` and `profile.json`, whose configuration hash `--resume` checks and which is recomputed;
`summary.json`, `figures.json`, ...) and the model file selected in each saved conversation of `hepmate ui`. Only
paths inside the work folder change (relative ones that start with a moved folder, absolute ones under the work
folder). The text of saved conversations and the logs of old jobs keep the old names. After a migration, resume a
scan or profile with the new path (`hepmate scan models/m.yaml --resume ...`): its stored configuration now has it.

The former subcommand names `eft` and `dsix` work as aliases for `matchete` and `dsixtools`, and the former names
of the analyses of `--only` and `--skip`, `simetrias`, `potencial` and `discretas`, for `symmetries`, `potential`
and `discrete`; the markers of folders made by the earlier names of HEPmate are recognized.

## Cleaning and resetting

Everything HEPmate generates can be deleted again, without touching what you wrote or what was copied.

> **Ask the assistant:** "Free the space taken by the results of `models/old.yaml`."\
> **It runs:** `hepmate clean models/old.yaml` (the list, which it shows you), then the same with `--yes` once you
> confirm

```
python -m hepmate clean                    # list what the light clean would delete (all models)
python -m hepmate clean models/m.yaml --yes     # light clean of one model
python -m hepmate clean --full --yes       # also scans and fits
python -m hepmate reset --yes              # the work folder as right after init
```

Without `--yes` the commands only list what would be deleted, with sizes. Per model they remove:

- **light `clean`**: the step results in `results/<Model>/` (except `scan/` and `fit/`, which are costly to
  recompute), the SARAH output (`tools/SARAH/Output/<Model>`, and the model files `hepmate sarah` wrote to
  `tools/SARAH/Models/<Model>`), the SPheno module, binary, build and run logs, input files and spectrum
  (`tools/SPheno/...`), its library `tools/SPheno/lib/libSPheno<Model>.a` and the `.mod` files of its modules in
  `tools/SPheno/include/`, the micrOMEGAs projects (`tools/micromegas/<Model>` and the `<Model>_w<k>` of the workers
  of a parallel scan) and the UFO that was installed in MadGraph. `hepmate all` regenerates all this in about five
  minutes. Without a YAML, `clean` finds the models by these leftovers too (a model whose YAML was deleted); a SARAH
  output counts as HEPmate's only when HEPmate wrote its model file, so a model you made by hand in SARAH is never
  a model of `clean` (name its YAML to clean the output of a model of yours).
- **`clean --full`**: the same and the whole `results/<Model>/`, including scans and fits.
- **`reset`**: `clean --full` for every model of the work folder and the `<Model>.backup-*` folders that HEPmate
  made when it replaced something.

Never deleted: `workspace.yaml`, `models/`, `exchange/`, the copies of the programs, and any folder without the HEPmate marker
(your own SPheno modules and their libraries, the micrOMEGAs examples such as `SingletDM`). Nothing outside the work folder is touched, and symbolic links
are removed, not followed. Deleting is irreversible: use the list first.
