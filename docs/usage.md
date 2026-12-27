# How to use HEPmate

HEPmate was designed from the start to be used **with an AI assistant**: you say in words what you want to know
about a model, and the assistant writes the model file, runs the HEPmate commands and explains the results. It is
not a chatbot that guesses physics: the numbers never come from the language model. Every mass, width, relic
density, cross section, Wilson coefficient or likelihood comes from a HEPmate command or from a program it drives,
and the assistant only reads and explains them.

HEPmate is **just as usable without an assistant**: the assistant has no feature of its own, it only types the
commands of this manual, which you can type yourself. Use the assistant to go faster, to avoid learning the options
or to be guided through a program you do not know; use the command line when you prefer to be in control of every
step, in scripts, or on a cluster.

## Three ways to work

| | The app (`hepmate ui`) | Claude Code or Codex | The command line |
|---|---|---|---|
| What it is | HEPmate's own assistant, in your web browser | an AI agent of your choice in a terminal, guided by the files that HEPmate puts in the work folder | the `hepmate` commands, typed by you |
| What it needs | the app's packages (the installer adds them) and a language model: local (Ollama, LM Studio, ...) or a cloud service with an API key | Claude Code or Codex installed and an account with its provider | nothing else |
| What you see | a chat, the jobs that run, the status of the chain, results, plots, reports and the model file in tabs | the agent's conversation in the terminal | the output of each command (`--json` for machines) |
| Set up by | `hepmate install`, choosing the app ([install](install.md)) | `hepmate install`, choosing Claude Code or Codex | `hepmate install` (or a copy of the repository) |
| Read more | [the assistant](assistant.md) | [install](install.md#what-it-prepares) | [commands](commands.md) |

A work folder can be prepared for all three at once. They share it: a model written by the assistant in the app
can be run by hand, and the results of a run of Claude Code show in the app's tabs.

### The app

`hepmate ui` opens the app in your browser (on Linux, macOS and Windows also from the menu, the Launchpad or the
Start menu). The first time, a guide in five steps sets up a language model, finds or downloads the physics
programs, and copies an example model. Then you write in the chat, in any language. The app shows every command
the assistant runs as a job that you can follow and stop, asks before anything that downloads, deletes or
overwrites, and keeps your conversations. An aptitude test (`hepmate aptitude`) tells whether a language model
follows HEPmate's rules well enough before you rely on it. With a local model nothing leaves your computer; with a
cloud model the conversation and the tool results are sent to that service.

### Claude Code and Codex

When the installer prepares a work folder for Claude Code or Codex, it writes there the instructions the agent reads
(`CLAUDE.md`, or `AGENTS.md`), the skills (how to write a model, analyze it, scan and fit) and, for Claude Code, the
permission rules: downloads, deletions and installations always ask you first, and some commands are refused. Open
the agent in the work folder and talk to it as you would to the app.

### The command line

Every feature has a command, listed by kind in [commands](commands.md) and explained in the pages of this manual.
The commands find the work folder by themselves from any folder inside it. `--json` prints one JSON object for
programs and agents, and `--lang` chooses the language of the messages.

## What to ask

The pages of this manual start with a box like this one, with a request you could make, the command the
assistant runs for it and where the results are:

> **Ask the assistant:** "Check `models/scoto.yaml`: anomalies, missing terms, dark matter candidates and how the
> neutrinos get their mass."\
> **It runs:** `hepmate models/scoto.yaml --json --lang en`\
> **Results:** the report on screen

A typical session, as requests to the assistant:

1. "Write the YAML of the Scotogenic model with three right-handed neutrinos and an inert doublet, in
   `models/scoto.yaml`." The assistant writes it from the [model format](model-format.md) and runs the checks.
2. "Run the whole chain and tell me the dark matter mass, its relic density, and BR(μ→eγ)." It runs `hepmate all`
   and reads the summaries.
3. "Scan λ5 and the lightest N between ... and ..., and plot the relic density." It runs `hepmate scan` and
   `hepmate plot`.
4. "Make the figure of that plane for my paper, and give me the BibTeX of the programs." It exports the figure to
   `exchange/` and runs `hepmate cite --bibtex`.

The list of everything that can be asked for is in [features](features.md).

## Several agents at the same time

In Claude Code and Codex you can ask for more than one agent. Nothing changes if you do not: the assistant works alone.

> **Ask the assistant:** "Compare `models/a.yaml`, `models/b.yaml` and `models/c.yaml`: run them in parallel, one
> subagent each, and have a reviewer check the report."\
> **It does:** passes the checks of the three models with you, launches one `model-runner` per model, writes the
> comparison from their result files and has a `result-reviewer` check it before you see it

- **`model-runner`** runs the chain for one model and returns its numbers with their files, its failures and its
  warnings. It changes no file and takes no decision.
- **`result-reviewer`** compares a draft with the result files: numbers, points, missing warnings, claims. You can ask
  for it with a single model too. In Claude Code it has no shell and no tool to write files; in Codex that is an
  instruction. It is another language model: it finds copying errors and omissions, it does not verify the physics.

At most three models run at a time, each with one agent. This helps with several models; for one model the steps depend
on each other, and scans, fits and profiles have [`--jobs`](scan-fit-plot.md#parallel-evaluation---jobs-n). Every agent
uses tokens of its own. SARAH and Matchete start one Mathematica kernel per model, so your license must allow several.
Asking for subagents is up to you: the instructions tell the assistant not to launch them by itself, which is a
rule for a language model and not a lock.

`hepmate install` writes the two roles in the work folder (`.claude/agents/`, `.codex/agents/`), and `hepmate update`
adds them to the folders you already have. HEPmate's own app and `hepmate chat` work with one agent. This has been
tried in Claude Code with two models at once and the real programs; Codex and three models at once have not been tried.

## Rules the assistants follow

The same rules hold in the app, Claude Code and Codex (they read the same instructions):

- **Numbers come from the programs.** An estimate of the assistant's own (a formula of a paper, an approximation)
  is made with `hepmate calc` only when you ask for it, and is called an estimate.
- **Everything stays in the work folder.** Your files for the assistant, and its files for you, go in `exchange/`
  ([workspace](workspace.md#the-exchange-folder)); `results/` is written only by the commands.
- **It asks before** downloading a program (and tells you the version, where it comes from and where it goes),
  deleting results, or overwriting a model it did not write.
- **It reports what went wrong** with the command, the return code and the lines of the log, and every warning
  about the model and every [known limitation](known-limitations.md) that applies, by its name.
- **It stops when the model is inconsistent** (anomalies, a term that breaks a symmetry) and asks you how to go on,
  rather than changing the fields of your model.
- **References** of a model are written only when you ask, checked on INSPIRE, and offered as candidates.
