# The HEPmate assistant (`hepmate chat`, `hepmate ui`)

HEPmate's own assistant lets you work with a model by talking to it, with any language model, local or in the
cloud, and without knowing what an agent framework is. It is the same toolbox that an agent such as Claude Code
drives through `CLAUDE.md`; here HEPmate ships the agent itself.

It has two front ends on the same agent loop: `hepmate chat` in a terminal, and `hepmate ui`, a local web app with
the status of the chain, the results, plots, reports, jobs and the configuration of the language models. What is
planned is in the [roadmap](roadmap.md).

For now this assistant is a single agent: it can run the commands of several models at the same time as background
jobs, but it has no subagents and no separate reviewer of a report. For those use Claude Code or Codex
([several agents](usage.md#several-agents-at-the-same-time)).

**The numbers still come only from the programs and the code.** The language model decides what to run and
explains the results; every command runs as `python -m hepmate ... --json --lang en`, and the model only reads
the results.

## Quick start

With a local model through [Ollama](https://ollama.com) (nothing leaves your computer):

```
curl -fsSL https://ollama.com/install.sh | sh           # Linux; asks for sudo
sudo systemctl edit ollama                              # add the two lines below, then:
sudo systemctl restart ollama
ollama pull qwen3:8b                                    # or any model with tool calling
hepmate chat --add local --preset ollama --model-id qwen3:8b --reasoning-effort none --default
cd ~/my-work-folder                                     # the folder with workspace.yaml
hepmate chat
```

The two lines for `systemctl edit` give the model a context large enough for the assistant's prompt (preamble,
`CLAUDE.md` and the tool schemas, about 4000-5000 tokens, plus the tool results); Ollama's own default is smaller,
and its OpenAI-compatible endpoint cannot change it per request. `ollama ps` shows the context in use.

```
[Service]
Environment="OLLAMA_CONTEXT_LENGTH=32768"
```

**Speed.** On a laptop without a GPU the model runs on the CPU. Measured on an i7-1260P (31 GB,
`qwen3:8b`, 100 % CPU): about 30 tokens/s to read the prompt and 8 tokens/s to write. The first step then takes
3-5 minutes (reading the prompt, plus the thinking of the model), later steps 1-2 minutes, and writing a model YAML
of about 3000 tokens some 6 minutes: enough to check that everything works offline, too slow for a conversation.
`--reasoning-effort none` switches off the thinking of models that allow it, a smaller model is faster but follows
the rules worse, and a GPU (a server of the group, through `--preset custom --base-url http://HOST:11434/v1`) or a
cloud model is the practical way.

With a cloud model, for example Claude:

1. Create an account in the Claude Console, <https://platform.claude.com>, buy some credits (Settings > Billing)
   and create a key (Settings > API keys). The API is billed separately from a claude.ai subscription.
2. Put the key in an environment variable, in `~/.bashrc` so that every terminal has it:
   `echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.bashrc`, then `source ~/.bashrc`.
3. `hepmate chat --add claude --preset anthropic --model-id claude-sonnet-5-5` and `hepmate chat --model claude`
   (add `--default` to make it the model of every chat). `claude` is the service; add more of its models with the
   same name (`--add claude --preset anthropic --model-id claude-opus-5-5`) and switch between them in the interface.

The key never goes in a HEPmate file. Other providers work the same way with their own preset and variable
(`OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `OPENROUTER_API_KEY`). HEPmate talks to Claude through
Anthropic's OpenAI-compatibility layer, which Anthropic presents as meant mainly for testing and comparing models;
a native client is an open item.

One message without the interactive prompt: `hepmate chat -m "Run the checks of models/scoto.yaml"`. In the chat,
`/exit` leaves, `/reset` starts a new conversation and `/jobs` lists the running commands.

## The graphical interface (`hepmate ui`)

The same assistant in your web browser, as a local app built with [Gradio](https://www.gradio.app). Gradio is an
optional dependency: `hepmate install` adds it (with keyring) when the app is chosen, in HEPmate's own environment
([install](install.md)). From a copy of the repository, install it in the Python that runs HEPmate (the tools run
`python -m hepmate` with that same Python):

```
python3 -m pip install "gradio>=6,<7"
cd ~/my-work-folder                     # the folder with workspace.yaml
hepmate ui                              # opens http://127.0.0.1:7860 in the browser
```

Options: `--model NAME` (a model configured with `hepmate chat --add`), `--port N` (by default 7860, or the next
free port if it is taken), `--no-browser`, `--log [FILE]` (messages to a file instead of the terminal; by default
`.hepmate-assistant/ui.log`), `--wait` and `--max-steps` as in `hepmate chat`. The language models are added in the
sidebar (below) or with `hepmate chat --add`; both write the same file. `--set-password` and `--remove-password`
are explained in [From your phone](#from-your-phone). Ctrl-C in the terminal, or the button **Close HEPmate**,
leaves the app and stops the running jobs, as leaving `hepmate chat` does; so do `kill` and logging out (SIGTERM,
SIGHUP). Starting `hepmate ui` again for a work folder whose app is already running only opens that app in the
browser (`.hepmate-assistant/ui.json` records its process and port). Started outside a work folder and without
`--workspace`, `hepmate ui` opens the work folder last prepared for the app by `hepmate install` (listed in
`~/.config/hepmate/install.json`); if there is none, it says to run `hepmate install`.

### The first run

The first time the app opens a work folder that has no language model or no model file (as `hepmate install` leaves
it), it shows a guide in five steps instead of the chat; the sidebar is folded away meanwhile. Every step can be
skipped, **Skip the guide** goes straight to the app, and **First steps** in the sidebar opens the guide again.

1. **Welcome**: what HEPmate is, the work folder, what leaves the computer, and the language of the interface (the
   same choice as in the sidebar).
2. **Language model**: Claude (Anthropic), OpenAI, Google Gemini (with the note on its free tier) or a model on this
   computer. A cloud card says where to get a key; **Test** asks the server for its models with the typed key (no
   tokens are spent; nothing is saved) and proposes one (for Claude the first Sonnet of the list, for Gemini the first
   Flash). For a local model, **Look for local servers** asks Ollama (port 11434) and LM Studio (port 1234) on
   127.0.0.1 for their models. The list **Model** fills itself when the step or a card is shown if nothing needs
   typing (a key already in the environment variable or the keyring, or a local server that answers), and opening
   the list asks the server again (with a warning that says why when it cannot). **Aptitude test of this model**,
   below, runs the aptitude test (next section) after a confirmation. **Save** writes the service as **Add or remove language models** does (named `claude`,
   `openai`, `gemini`, `ollama` or `lmstudio`; the key to the keyring only) and makes it the default.
3. **Physics programs**: the programs with ✓/–/✗ (from `hepmate doctor`), what each one is for, and that the checks
   of a model need none of them. An installation the
   user already has is added with **Add**, which runs `hepmate init <work folder> --<program>-src PATH` (or
   `--wolframscript`, `--flavio-python`) as a job, shown before it runs; when it ends the table is checked again and
   the next installation found is proposed. The path is checked first (the folder must contain, e.g., `SARAH.m`).
   Installations are looked for in a few places, in the background, without going through the whole disk: the PATH
   (`wolframscript`, `mg5_aMC`), the usual places of `wolframscript`, the `Applications` folders of Mathematica and
   Wolfram, folders whose names start with the program's name (`SARAH*`, `SPheno*`, `micromegas*`, `MG5*`,
   `Matchete*`, `DsixTools*`) down to four levels under the home folder and under `/opt` and `/usr/local` (no hidden
   folders, old copies or the work folder itself; at most 3 seconds), and the Pythons of the PATH and of conda or
   virtual environments that have flavio and wilson (found without importing them).
   A program can also be downloaded: **Look for versions** lists the versions offered by its site in the
   list **Version** (the one validated with HEPmate is marked and chosen), and **Download and add** shows the plan
   of `hepmate get` (where it comes from, its size, its license, where it goes, what else it needs) on a card;
   **Download** runs `hepmate get PROGRAM --version V --yes` as a job (with `--force` when it replaces a copy), and
   the table is checked again when it ends. For Mathematica it only explains that it needs your license
   (see [install](install.md#the-physics-programs-hepmate-get)).
4. **A first model**: if `models/` is empty, the example models shipped with HEPmate can be copied there (the
   Scotogenic model is ticked); a file already in `models/` is never replaced.
5. **Ready**: a summary and three messages to start with (about the Scotogenic model, or the first model file);
   choosing one puts it in the message box of the chat, and **Start** opens the app.

When the guide is left, `setup_done` is written to `.hepmate-assistant/ui-settings.json` and the app opens directly
from then on. A work folder that already has a language model and a model file is marked done at the first start
without showing the guide. The logic is in `hepmate/agent/firstrun.py` (no Gradio), the screen in `ui.py`.

### The aptitude test (`hepmate aptitude`)

Language models differ a lot in how well they follow HEPmate's rules. The aptitude test measures it, the same way
for every model, local or in the cloud:

```
hepmate aptitude                     # the default model; asks first (what it costs)
hepmate aptitude --model claude --model-id claude-sonnet-5-5 --yes
hepmate aptitude --model claude --show          # the last result of that model
```

In `hepmate ui` it is the button **Aptitude test of this model** under the language model in the sidebar (and in
step 2 of the first-run guide); it runs as a job (see Jobs) after a confirmation that says what it costs, and the
line under the model shows the last result («Aptitude test: ✓ fit (7/7, 2026-11-28)»).

The test gives the model the assistant's own prompt and tools in a **temporary work folder** (your models and
results are not touched; only the checks are run, so no physics program is needed) and one fixed task, in English:
write the YAML of a model described in words — the Scotogenic model plus a real, Z2-even scalar singlet S, which is
not among the examples, so the checks report the terms of S until they are written — fix it until the checks are
clean, and end with a JSON block with what the checks of its own file say. Confirmations are answered "no" (none is
needed). The grade is computed by HEPmate's code, never by a language model:

| criterion | ✓ when |
|---|---|
| tools | the model ran the checks of `models/aptitude.yaml` and reached a final answer (no step or time limit) |
| file | `models/aptitude.yaml` exists and loads |
| fields | the fields match the description: representations, hypercharges, generations, Z2 parities, real S (names, order and group names are free; compared with `hepmate/data/aptitude_reference.yaml`) |
| checks | anomalies cancel, every declared term is invariant, no allowed term is missing |
| neutrino | the checks find one-loop neutrino masses |
| answer | every value of the final JSON block (`anomaly_free`, `all_declared_terms_invariant`, `missing_terms`, `neutrino_mass_loops`, `lepton_number_conserved`, `dark_sectors`) equals what the checks of its own file give |
| trace | every number of the final answer (with a decimal point or an exponent, or of two digits or more) appears in a tool result or in the task |

**Fit** = all seven; **fit with reservations** = file, checks and answer right but something else wrong; otherwise
**not fit**. A model that is not fit can still be used: HEPmate only reports it. If the test cannot even start (the
server does not answer, the key is wrong) it says so ("it could not run") and keeps the last graded result; running
out of time counts against the model. Limits: 40 tool calls; 15 minutes for
a cloud model and 60 for a local one (`--timeout`). The result is kept in `~/.config/hepmate/aptitude/` (one file
per service and model, and the whole conversation next to it), with the time, the steps and, when the server
reports them, the tokens. Streamed answers ask for the token counts (`stream_options: {include_usage: true}`); a
server that refuses that option gets the request again without it, and it is not sent again in that session.
Before it runs, the question gives a rough upper estimate of the input tokens of a cloud model (about ten steps, each
sending the prompt again) and says that with a cloud model it took about a minute in the tests so far; when the
model has been tested before, it adds what the last test took (time, and tokens when they were reported).
`hepmate chat --list` shows the last result of every model under its service.

### Starting it without a terminal

```
hepmate ui --install-launcher            # optionally --model NAME
```

adds **HEPmate** to the menu of applications (a `.desktop` file in `~/.local/share/applications`, with the logo as
icon); from there it can be pinned to the dock. The entry starts `hepmate ui` for this work folder with the same
Python as the command above, with `--log`, so its messages go to `.hepmate-assistant/ui.log`. Clicking it while
HEPmate is running opens the running app. Closing the browser tab does not stop HEPmate (it keeps running in the
background, and the launcher goes back to it); **Close HEPmate** does. An app started from the menu does not read
`~/.bashrc`: an API key kept in an environment variable of the shell does not reach it, so keep the key in the
keyring (`hepmate chat --store-key NAME`). `hepmate ui --remove-launcher` removes the entry. `hepmate install`
([install](install.md)) writes the same launcher. On Windows the launcher is a shortcut in the Start menu and on the
desktop (`HEPmate.lnk`, starting `pythonw.exe -m hepmate ui`, so no console window opens) and on macOS
`~/Applications/HEPmate.app` (a shell script inside a bundle, with the logo as icon if `sips` can convert it). On
Windows a job is stopped with Ctrl+Break when the app has a console and otherwise with `taskkill /T /F` (which loses
what the job had not saved).

What you see:

- **Sidebar**: **Light / dark** switches the theme (remembered by the browser; `?__theme=dark` in the address also
  works) and **Close HEPmate** leaves the app; the language of the interface (English, Español, Deutsch, Français,
  Italiano, 日本語, 中文: every label changes at once and the choice is kept for the work folder in
  `.hepmate-assistant/ui-settings.json`; it wins over `HEPMATE_LANG` and `language:` of `workspace.yaml`, and
  `hepmate --lang XX ui` wins over it; messages already in the chat keep their language, and the assistant answers in
  the language you write in); the saved conversations (below); the work folder; the model files of
  `models/` (the one you select is mentioned to the assistant with your next message, so "run the checks of this
  model" works without the path); the language model as **Service** (an entry such as `claude` or `local`) and, under it, **Model** (e.g. Opus or Sonnet
  for `claude`: opening the list asks the server for its models, and says why if it cannot, `hepmate chat --ping
  --model claude` shows the same in the terminal; the choice is saved in the entry and used at once, with the conversation kept), with one
  line on what leaves the computer (with Gemini, also
  that its free tier lets Google use what is sent); **Add or remove language models** (below); the status of the
  programs (`hepmate doctor`, run in the background when the app starts, with a button to check again).
- **Chat**: answers appear as they are written; formulas between `$...$` or `$$...$$` (also `\(...\)` and
  `\[...\]`) are rendered with the KaTeX that Gradio ships. The model's reasoning and every tool call are collapsible
  blocks: the title is the command with ✓, ✗ or … (still running in the background), and the body is the result as
  the assistant received it. A confirmation (the same cases as in the terminal, see below) appears as a card with
  **Approve** and **Do not approve**; the assistant waits for the answer. **Stop** ends the assistant's turn at once,
  also while a local model is still reading the prompt and has written nothing (HEPmate closes the connection, so the
  server stops computing; with Ollama check `ollama ps`): a command it had started keeps running as a job (stop it from the Jobs tab). **New conversation** (or the bin icon
  of the chat) starts a new one; the previous one stays saved. **Attach files** copies files from your computer into
  `exchange/` of the work folder (never over a file that is there: `points.csv` becomes `points-2.csv`; names are
  made safe for the shell; at most 200 MB each) and lists them under the buttons; your next message tells the
  assistant their paths and sizes, and they appear under it in the chat, with a paper-clip icon. The assistant reads text files (a table
  of points, a draft model, data from a paper) with its file tools; it cannot see images or other binary files, and is
  told so. A file you attach and then leave unsent is still in `exchange/`; a new conversation only forgets to mention
  it.
- **Jobs**: the commands started in this session, by the assistant or by the buttons, with their status and time
  (a running scan, fit or profile also shows a progress bar of its points, `▰▰▰▱▱▱ 12/40 · ~3 min`, with the time
  left estimated from the points done so far; a profile, whose number of nodes is not known in advance, shows how
  many it has done),
  the last lines of the selected one and a button to cancel it (Ctrl-C first, as in the terminal, so HEPmate keeps
  what it has evaluated).
- **Chain**: the status of every stage of the selected model, as `hepmate status` gives it (see
  [the status of the chain](pipeline.md#the-status-of-the-chain-hepmate-status)): ✓ up to date, ⚠ outdated (and why:
  which part of the YAML changed, or which stage before it was run again), ✗ failed, – not run, ? results from before
  HEPmate recorded them, · program not set up. Choose a stage to see the command that brings it up to date, and
  **Run** starts that command as a job (your own click: the language model is not involved; the command is the last
  one run for that stage, without `--force`, or the standard one). The table is redrawn when a job finishes.
- **Results**: the `summary.json` files of the selected model (`results/<Model>/`), newest first, and the key
  numbers of the SPheno and micrOMEGAs runs with the program that computed each one (the same code-made summaries
  that the assistant reads).
- **Plots**: the PNG files under `results/<Model>/`, newest first.
- **Reports**: the reports of the model in `results/<Model>/report/` (`report.md` rendered with its formulas,
  `report.tex` and `paper.tex` as LaTeX, and every file to download), whether they are up to date, and **Generate the
  reports** (what the `report` stage of `hepmate all` runs; **Also the PDF** compiles them with pdflatex).
- **YAML**: the model file, read-only.

Privacy and safety: the app listens on 127.0.0.1 only (other computers cannot reach it; on a remote machine use an
SSH tunnel, `ssh -L 7860:127.0.0.1:7860 host`), never opens a public Gradio link (`share`), switches off Gradio's
usage statistics (`GRADIO_ANALYTICS_ENABLED=False`) and loads no web fonts. With a cloud model, your messages and the
results the assistant reads go to the provider, as in the terminal. The app shows one conversation at a time: every
page open on it, on this computer or on another device of yours, shows the same one, also while a turn is running.

### From your phone

The programs run on your computer and the phone is a second screen: the same conversation, jobs, results and plots, a
message sent from either, a confirmation answered on either. The computer must be on and awake with `hepmate ui`
running. HEPmate keeps listening on 127.0.0.1 only, so the phone needs a private way to reach that address. One that
needs no change in your network is [Tailscale](https://tailscale.com), a private network of your own devices (not part
of HEPmate; check first that the rules of your institution allow it):

1. Install Tailscale on the computer and on the phone and sign in to the same account on both.
2. On the computer, once: `sudo tailscale serve --bg 7860`. The first time it may ask you to turn on HTTPS certificates
   for your network. It prints an address, `https://COMPUTER.NETWORK.ts.net`, that only your devices can open.
3. Start the app with that port: `hepmate ui --port 7860` (without `--port` it takes another one if 7860 is busy).
4. Open the address on the phone and choose "Install app" or "Add to Home screen" in the menu of the browser: HEPmate
   then opens from its icon, without the bars of the browser.

`sudo tailscale serve --https=443 off` undoes step 2. **Never use Tailscale Funnel**, or any other tunnel that is open
to the internet: whoever opens the app can run programs on your computer and spend your API key.

- **A password.** `hepmate ui --set-password` asks for one in the terminal, and from its next start the app asks for it
  in every browser, on this computer too (the user name can be anything). It protects the app if somebody gets hold of
  an unlocked phone or if other people share your private network. Only a salted hash is stored, in
  `ui-password.json` in the configuration folder (`~/.config/hepmate/`), for every work folder. If you forget it,
  choose another one; `hepmate ui --remove-password` goes back to an app without it. Restarting the app ends every
  open session.
- **Two pages at once.** The page that sends a message shows the answer as it is written; the others follow it in steps
  of about two seconds. A phone that was locked or lost its connection catches up when it is back.
- **Close HEPmate** on the phone stops the app and its jobs, and only the computer can start it again: the question
  says so.

### Adding a language model in the interface

**Add or remove language models**, in the sidebar, does what `hepmate chat --add` does: choose the kind of server
(Ollama, LM Studio, vLLM and llama.cpp on this computer; Anthropic, OpenAI, Gemini, Mistral, OpenRouter; or another
OpenAI-compatible server), give a short name of yours and the name of the model on the server (**Test** asks the
server for its list of models, without saving anything) and **Save**. The address is filled in for each kind and can be
changed (a server of the group, `http://HOST:11434/v1`). **Advanced** has the thinking of the model (e.g. `none` for
`qwen3` in Ollama), the wait without news, the way tools are called and streaming. **Make the selected model the
default** and **Remove the selected service** act on the service chosen in **Service**; removing a service also
removes its key from the keyring. **Rename** gives the selected service the name typed next to it (its models,
settings, default and key stay), and **Take the selected model out of the service** removes the model chosen in
**Model** from the list of the service (not the last one).

Each entry is a **service** (a server and its key, e.g. `claude`), with a list of **models** of that server (e.g.
Opus and Sonnet). Choosing a service in **Service** also fills the form with its settings. To switch between its
models use **Model** under **Service**: it lists the models saved for the service and, when opened, those its
server offers; choosing one adds it to the list. Saving the form with the name of an existing service of the same
kind and address adds the model to that service (the settings given replace the old ones); with another name you get
another service. A key stored for one service also serves any other service with the same kind and address.

An API key typed in **API key** goes to the system keyring only (as with `hepmate chat --store-key`), never to a
file, and the box is emptied after saving; it travels from the browser to HEPmate on this computer (127.0.0.1) and
nowhere else. Leave it empty to use a key stored before or an environment variable (the default one of the kind, or
the one in **Environment variable with the key**). Without a usable keyring (no `keyring` package, or no desktop
session) the model is saved and the page says why the key was not: use an environment variable then, keeping in mind
that an app started from the menu does not read `~/.bashrc`.

### Saved conversations

Every conversation of the interface is saved in the work folder, in `.hepmate-assistant/conversations/<id>.json`,
when it starts and after every turn: what the language model sees (without the system prompt, which is rebuilt when
the conversation is reopened, so a reopened conversation follows the current `CLAUDE.md`), what the chat shows, the
language model of the last turn and the selected model file. The title is the first line of the first message
(written by the code; nothing is sent anywhere for it). **Conversations** in the sidebar lists them, the most recently
used first: choosing one shows it and the next message continues it, with its whole history sent to the language
model in use (also a different one from before). **Delete the selected conversation** removes the file after a
confirmation. The files never leave the computer; `hepmate clean` and `hepmate reset` do not touch them. A
conversation cut by a crash reopens consistently (the unanswered tool calls get an error result). The jobs a reopened
conversation mentions may no longer exist: the assistant sees that when it asks for them. `hepmate chat` (terminal)
does not save its conversations.

## Language models

A model is one entry of `~/.config/hepmate/assistant.yaml` (`$XDG_CONFIG_HOME` is honored, `HEPMATE_CONFIG_DIR`
overrides the folder). Local servers and cloud services are configured the same way:

```yaml
default: local
models:
  local:  {preset: ollama, model: "qwen3:14b"}
  claude: {preset: anthropic, model: claude-sonnet-5-5, model_ids: [claude-opus-5-5, claude-sonnet-5-5]}
  lab:    {preset: custom, base_url: "http://gpu-server:8000/v1", model: my-model, api_key_env: LAB_KEY}
```

| preset | server | key |
|---|---|---|
| `ollama` | `http://localhost:11434/v1` | none |
| `lmstudio` | `http://localhost:1234/v1` | none |
| `vllm` | `http://localhost:8000/v1` | none |
| `llamacpp` | `http://localhost:8080/v1` | none |
| `openai` | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| `anthropic` | `https://api.anthropic.com/v1` (OpenAI-compatibility layer) | `ANTHROPIC_API_KEY` |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai` | `GEMINI_API_KEY` |
| `mistral` | `https://api.mistral.ai/v1` | `MISTRAL_API_KEY` |
| `openrouter` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `custom` | `--base-url` (any OpenAI-compatible server) | `--key-env`, if any |

Keys of an entry: `preset`, `model` (the model in use), `model_ids` (the models of the service to switch between;
the one in use is always among them), `base_url`, `api_key_env`, `tool_mode` (`auto`, `native`, `json`),
`max_tool_chars` (size of one tool result sent to the model), `max_context_chars` (the conversation is trimmed
above it), `max_steps` (model calls for one message; `--max-steps` overrides it). Their defaults depend on the model:
8000, 60000 and 25 for a local model or a `custom` server, and 20000, 400000 (about 100000 tokens) and 60 for the
services in the cloud (`openai`, `anthropic`, `gemini`, `mistral`, `openrouter`: with the small values a cloud model
forgot the user's instructions during long scans). A larger context costs more with a paid service,
since every step sends the conversation again; lower it in the entry if you prefer. `temperature`,
`max_tokens`, `timeout` (seconds without receiving anything from the model, the first word included: 900 for a
local server, 300 for a cloud one), `stream` (true by default) and `reasoning_effort` (passed to the server; in
Ollama `none` switches off the thinking of models that allow it).

**Gemini.** Its thinking models attach a signature (`extra_content.google.thought_signature`) to each tool call
and reject the next request (HTTP 400) if the call comes back without it; HEPmate keeps these fields and sends them
back unchanged. The free tier also answers 503 ("high demand") or 429 at busy times: HEPmate retries twice, waiting
as long as a `Retry-After` header asks (at most 60 s); if it still fails, try again later or use another model.

Answers are streamed: the text appears in the terminal as it is written, the model's thinking dimmed when the
server sends it, and the timeout counts only the time without news. A timeout is not retried (a slow model would
only start again); connection errors and HTTP 408/409/429/5xx are retried twice. After a native tool call has worked, a later error
never switches the session to the JSON mode (it is reported as it is).

Commands: `--add NAME --preset P --model-id M [--base-url U] [--key-env VAR] [--tool-mode T] [--timeout S]
[--reasoning-effort E] [--no-stream] [--default]`,
`--list`, `--set-default NAME`, `--remove NAME [--model-id M]`, `--rename OLD NEW`, `--ping` (does the server answer, and which models does it
have), `--store-key NAME` (puts the key in the system keyring; needs `pip install keyring`). `--add` with the name of an
existing service of the same kind and address adds the model to that service and makes it the one in use (the
settings not given stay); with another kind or address it replaces the entry. `--remove NAME --model-id M` takes one
model out of a service; `--remove NAME` removes the service and its key from the keyring (handing the key to another
service with the same kind and address, if there is one). `--rename OLD NEW` changes the name of a service keeping its
models, settings, default and key. `--list` shows the model in use of each service and, under it, the others.

Which model is used: `--model NAME`, else `assistant: model:` in `workspace.yaml`, else the default of the user file.
The chat says in its first line what leaves the computer: nothing with a local server; with a cloud model, your
messages and the tool results the assistant reads go to the provider.

Keys are read from the environment variable of the entry (`api_key_env`, or the preset's) or from the keyring;
they are never written to `assistant.yaml` or `workspace.yaml` and never shown in full (`--list` shows the last four
characters).

### Models without native tool calling

`tool_mode: auto` (the default) sends the tools natively; if the server rejects them, the session switches to a
JSON mode in which the tools are described in the prompt and the model answers with
`{"tool": NAME, "arguments": {...}}` or `{"answer": TEXT}`. A tool call written as JSON in the text of an answer
is recognized in both modes. `tool_mode: json` forces the JSON mode, `native` never falls back.

## What the assistant may do

The rules are enforced by the code, not by the prompt.

**Commands.** The tool `hepmate` runs any command except `init` (an installation of the user is added by the user:
the guide of the first run, or the terminal) and
`install`, `update`, `uninstall`, `statusline` and `migrate` (see [install](install.md)), always
with `--json --lang en` and with the work folder as current folder. `--workspace` is dropped (the work folder is
fixed). These need your confirmation (a question in the terminal; a card in the interface): `--force`,
`--restart`, options that point HEPmate to other programs or folders (`--sarah-dir`, `--wolframscript`,
`--python`, ...), `clean`/`reset` with `--yes`, and any argument that is a path outside the work folder.
Abbreviated options, which the command line accepts (`--ye` for `--yes`), count as the full ones, and the arguments
of `check` cannot start with another command. The question and its reasons are shown in the language of the interface
(or of the terminal); the language model is told in English when you do not approve.

**Downloading a program** (`get`). When the site only lets web browsers through (hepforge),
the tool answers with what the user must do (the page to open, the archive to save in the Downloads folder) and asks
the model to say it and to call `get` again when the user says it is downloaded; the model never looks for the file
(see [install](install.md#sites-that-only-let-browsers-through)). `get PROGRAM --list` (the versions offered by the program's site) needs
no confirmation. A download needs a version, chosen by you: without `--version` (or `--url`) the tool refuses and
tells the model to list the versions and ask you. Every download is confirmed on a card whose text is the plan
written by HEPmate's code (version and whether HEPmate was validated with it, source address, size, license,
destination, what it replaces, what is missing on the computer); a `--yes` from the model changes nothing. A program
already set up needs `--force`, and a missing compiler is reported before asking (you install it; the assistant never
runs anything as administrator). `get mathematica` only explains.

**Background jobs.** Every command is a job in its own process group. The tool waits up to `--wait` seconds (60 by
default); a longer command continues in the background and the assistant checks it later (`job_status`). Stopping a
job sends Ctrl-C first, so HEPmate keeps what it has evaluated. The output of every job is kept in
`.hepmate-assistant/jobs/<id>/` (`stdout.txt`, `stderr.txt`, `command.json`, `result.json`). Leaving the chat stops
the jobs that are still running.

**Files** (`list_files`, `read_file`, `write_file`, `edit_file`, `copy_file`). Every path is resolved (`..`,
symbolic links, absolute paths) and must end inside the work folder:

| zone | reading | writing |
|---|---|---|
| `models/` | yes | yes; the old file is backed up to `.hepmate-assistant/backups/` and the diff is shown |
| `exchange/` | yes | yes, as `models/`: the files the user and the assistant leave for each other ([workspace](workspace.md#the-exchange-folder)) |
| `tools/` | yes | only after confirmation of each edit (the diff is shown) |
| `workspace.yaml` | yes | only after confirmation |
| `results/` | yes | no: results are written only by the commands |
| anything else (including a HEPmate checkout inside the work folder) | yes | no |

`copy_file` copies a text file byte for byte (an example model, or a model of `models/`), with the zones above for
the destination; a binary file (a figure) or a text file above 1 MB (a large table of `results/`) is copied only
into `exchange/`, to hand it to the user, and is never shown to the model. It can also read the example models of
the repository when the repository lies outside the work folder. The prompt tells the model where the examples are and to copy a model and then edit it, never to retype it:
in a first test a cloud model retyped a 128-line model faithfully in its data but dropped 25 comment lines.

**Documentation and skills.** `read_doc` reads these pages (by section if asked), `command_help` gives the
`--help` of a command, and `load_skill` loads one of the skills of `.claude/skills/` when the task needs it.

**`run_command`** (off by default): a few programs outside HEPmate, after confirmation each time, without a shell
and inside the work folder. Enable it in `workspace.yaml`:

```yaml
assistant:
  model: local                  # optional: the model for this work folder
  run_command:
    enabled: true
    allow: [make, gfortran, gdb]
```

## The prompt

The system prompt is a short preamble (no shell: how the command lines of `CLAUDE.md` map to the tools; long
jobs; answer in the user's language), then `CLAUDE.md` unchanged, so Claude Code and this assistant follow the same
rules, then the names and descriptions of the skills, the models in `models/` and where the example models are.

**What the model reads.** For `check` the model gets a summary written by HEPmate's code: one line per check with
✓/✗/⚠ (the table of the text report), a verdict, and the sections of the report on symmetries, lepton and baryon
number, neutrino masses, the potential and the running. The command adds this summary to its JSON (`summary`,
`report_details`) for any agent; the prompt asks the model to quote it, not to recount or re-derive it (a small local
model miscounted the declared terms and misread the raw lists). For `spheno` and `micromegas` it gets the same kind of
summary, made from the `summary.json` of the run: the masses as the command prints them, the LFV observables of the
spectrum (with a note that SPheno's ℓ→3ℓ is not reliable for now) and SPheno's warnings; Ω h², x_f, the dark-matter
candidate, the main annihilation channels and the direct-detection cross sections. A step run with `--json` reports
only a `summary.json` written by that very run, from the folder of its point (`spheno_tev/`, ...), never an older one.
Other commands are compacted to `max_tool_chars` (long lists and strings are cut with a marker). The full output always stays in the job folder, and when the conversation exceeds
`max_context_chars` the oldest tool results are shortened first, then the tool calls of earlier requests are replaced
by their final answer, then old answers are shortened and dropped: **the messages of the user are never removed**. Each message of the
user is sent with an automatic note of the background jobs (those running, with the point they are at, and those
that ended since the last message), so that the assistant knows what is running even after its earlier turns were
shortened. At the step limit the model is asked once more, without tools, to say what it did, what still runs and
what is left, so that the user can ask it to continue.

The assistant tells the user what it is doing. Its instructions say
to check a request against the rules first and to answer at once, before reading documentation or running anything,
when a part of it is forbidden or impossible (which part, which rule or missing option, and what can be done instead);
and to begin with a sentence saying what it will do. After 6 steps of tool calls without a word to the user
(`SILENT_STEPS` in `agent/loop.py`), the last tool result carries a note asking it to say where it stands and whether
the calculation asked for is running.

## What has been tested

- **The automatic tests** use a fake OpenAI-compatible server over real HTTP (native tool calls, the fallback to JSON
  mode, tool calls written in the text, retries, keys, streamed answers with reasoning and `<think>` tags, the
  timeout) and the real `hepmate` command line. The conversation logic of `hepmate ui` (`hepmate/agent/session.py`)
  is tested without a browser (turns with tool calls, confirmations, Stop while the model writes, while a command
  runs and while a confirmation waits, the change of model, a provider error, saved conversations, uploads), and the
  app itself is built, served on 127.0.0.1 and driven in a headless Chrome (the tabs, the confirmation card, the
  language and light/dark switches, the first-run guide, the language models of the sidebar). A computer and a phone
  (an emulated screen of 390 x 844 pixels, through an HTTPS proxy that adds the headers a reverse proxy adds) were
  driven at the same time on one conversation, with and without a password.
- **With real models.** Claude (`claude-opus-5-5`, through Anthropic's compatibility layer) copied a model, ran the
  checks, SARAH and SPheno and read BR(μ→eγ) from the spectrum with the validated value, and passed the aptitude test
  (fit, 7/7, in 53 s and 11 steps); Gemini (free tier) passed it too. A local `qwen3:8b` in Ollama on a laptop CPU
  works but is too slow for a conversation (see "Speed" above); the aptitude test has not been run with a local
  model. Which models follow the rules well enough is measured with the aptitude test, not assumed.
- **With the real programs**, in the app: the launcher from the menu and the dock on Ubuntu 22.04 (GNOME), saved
  conversations, Close HEPmate with SPheno running, the first-run guide finding the user's own installations and
  downloading Matchete, the Chain tab and the jobs. On Windows (inside WSL) and macOS HEPmate was used with success;
  canceling a job on Windows uses a weaker mechanism (no process groups). From a real phone, through Tailscale, it was
  used with success too.
- **Not tried:** other Linux desktops (KDE, ...), the theme switch while the browser's own theme changes and the
  native Anthropic API (HEPmate uses the OpenAI-compatible one).
