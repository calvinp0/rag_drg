# rag-drg: a shared knowledge base for the group's coding agents

Coding agents (Claude Code, local models) keep making the same mistakes with our tools:
ORCA `%maxcore` taken as total memory, PySCF `spin` taken as the multiplicity, invented Psi4
keywords, ARC input keys that don't exist, submit scripts that don't match the cluster.
Each person then corrects them again, and agents spend tokens re-reading the same manuals.

`rag-drg` fixes this with **one shared, searchable knowledge base** that every agent queries
before it writes ESS inputs, ARC code or HPC scripts. Corrections are written back into it,
so a mistake only has to be fixed once.

```
            sources                                   index                      agents
 ┌──────────────────────────────┐   rag-drg ingest   ┌─────────────────┐  MCP   ┌───────────────┐
 │ knowledge/  curated cards    │ ─────────────────▶ │ SQLite          │ ◀────▶ │ Claude Code   │
 │ knowledge/lessons/ (agents)  │                    │  FTS5 (BM25)    │ stdio/ │ local models  │
 │ ARC repo: docs, examples,    │                    │  + vectors      │  HTTP  │ (MCP clients) │
 │   source, output.yml schema  │                    │  (optional)     │        └───────────────┘
 │ Psi4 docs + read_options.cc  │                    └─────────────────┘  CLI   ┌───────────────┐
 │ PySCF examples               │                            ▲         ◀────▶ │ scripts, other│
 │ ORCA/Gaussian/Molpro manuals │                            │                 │ agents (JSON) │
 │ cluster guides, papers       │                  record_lesson ◀───────────── └───────────────┘
 └──────────────────────────────┘
```

## What's in it

| Domain | Content | Where it comes from |
|---|---|---|
| ESS | Essentials + gotchas for ORCA 5/6, Gaussian 09/16 (CPU/GPU), Q-Chem 6.1, Psi4, Molpro 2024/2026, PySCF; cross-code spin-convention and naming matrix | `knowledge/ess/` (curated) |
| ESS | **Level-of-theory support table**: which code supports each method/functional/dispersion/solvation model and how each one writes it | `knowledge/ess/levels_of_theory.yaml` (`lookup_level_of_theory`, `rag-drg level`) |
| ESS | Psi4 manual + **every Psi4 keyword with default/allowed values** (parsed from `read_options.cc`) | Psi4 GitHub (auto-fetched) |
| ESS | PySCF `examples/` (idiomatic usage for every module) | PySCF GitHub (auto-fetched) |
| ESS | ORCA / Gaussian / Q-Chem / Molpro manuals as PDFs **or many HTML pages** (saved, wget-mirrored or crawled), split by bookmarks/headings and labelled `reference` (keywords/usage) or `theory`; books via `_meta.yaml` (e.g. one Gaussian book tagged for 09 and 16) | `sources/<code>/<version>/` (licensed, git-ignored), or built-in crawls |
| ARC | Input reference, examples, settings, source code, and the **`output.yml` JSON schema** (one chunk per field) | ARC GitHub (auto-fetched) + `knowledge/arc/` |
| Kinetics | RMG and Arkane user guides, theory and API reference; Cantera 3.2 user guide, YAML input reference, science reference, Python API and examples; Ansys Chemkin 2026 R1 Input, Theory, Getting Started and API manuals; the MESS (master equation) manual and example inputs | the projects' documentation sites, crawled by `rag-drg fetch --manuals` (MESS: downloaded from its repository) |
| HPC | Slurm/PBS essentials (submit, query, quota), submit templates for each ESS (programs called by absolute path, no `module load`), one card per cluster with the install paths | `knowledge/hpc/` |
| Projects | Per-project protocol/convention cards, paper notes, paper PDFs | `knowledge/projects/`, `papers/` |
| Lessons | Corrections recorded by agents/people, reviewed via PR | `knowledge/lessons/` |

## Quick start

### Which setup?

| Who | Setup | Why |
|---|---|---|
| Group members (most people) | **Shared server**: register a URL + personal token, install nothing | Everyone sees new lessons at once; one index, one set of licensed manuals |
| Maintainer, or offline use | **Local install**: `./install.sh` | One command: install, index, and connect Claude Code / Codex |
| Developing rag-drg itself | Repo `.venv` or a conda env, plus `bin/rag-drg` | Tests, lint, `.mcp.json` inside this repo |

These are the usual patterns for MCP servers: remote servers for teams, and `uv tool` / `pipx` /
`uvx` installs for local Python servers.

### Connect: shared server (group members)

```bash
# on the server, once (see deploy/rag-drg.service and deploy/refresh.sh)
rag-drg serve --transport http --host 0.0.0.0 --port 8765
rag-drg tokens add <member>                 # once per person; see docs/auth.md
# each member
claude mcp add --scope user --transport http rag-drg http://<server>:8765/mcp \
    --header "Authorization: Bearer $RAG_DRG_TOKEN"
codex mcp add rag-drg --url http://<server>:8765/mcp --bearer-token-env-var RAG_DRG_TOKEN
```
For the Codex `config.toml` form, see
[`integrations/codex/config.toml.example`](integrations/codex/config.toml.example); check
`codex mcp add --help` for the HTTP flags your version has. Input checks and searches from the
terminal need only one standard-library file, [`integrations/rag-drg-remote`](integrations/rag-drg-remote)
(see "Using the shared server without installing anything" below).

### Install locally (maintainer / offline)

This puts the whole knowledge base on your own machine: the index, the search server and the
connection to your coding agents. Nothing is sent anywhere, and it works offline once installed.

**You need**

* Linux or macOS with `bash` and `git` (on Windows, use WSL);
* Python 3.10 or newer, **or** [uv](https://docs.astral.sh/uv/) (uv brings its own Python, and
  is the easier route on a machine where conda is active);
* about 1 GB of free disk space (the environment and the public documentation), and about
  another 500 MB if you add the vendor manuals;
* optionally Claude Code and/or Codex, already installed, so they can be connected for you.

#### 1. Install

```bash
git clone https://github.com/calvinp0/rag_drg.git ~/code/rag_drg
cd ~/code/rag_drg
./install.sh
```

The folder can be anywhere, but don't move it afterwards: your agents are given its full path.
`install.sh` takes a few minutes the first time and does three things, printing each one:

| Step | What happens | Where it ends up |
|---|---|---|
| Install | Creates a private Python environment and installs rag-drg into it. Your system Python and conda environments are not touched. | `.venv/` in the checkout |
| Index | Downloads the public documentation (ARC, Psi4, PySCF; about 200 MB) and indexes it together with the curated cards and lessons. | `sources_cache/`, `index/` |
| Agents | If the `claude` or `codex` command is found, registers rag-drg with it as an MCP server and installs the instructions that tell the agent to use it. | see below |

What the last step writes outside the checkout:

| Agent | Files |
|---|---|
| Claude Code | the MCP server entry (user scope), `~/.claude/skills/group-knowledge/SKILL.md`, `~/.claude/commands/lesson.md` |
| Codex | the MCP server entry, a "Group knowledge base" section appended to `~/.codex/AGENTS.md`, `~/.codex/prompts/lesson.md` |

A file that already exists is never overwritten, and an MCP server already registered under the
name `rag-drg` is kept. To see all of this without changing anything, run
`./install.sh --dry-run`; to build the index only, `./install.sh --no-agents`.

#### 2. Check that it works

From a terminal (`bin/rag-drg` is the command; it needs no environment to be activated):

```bash
cd ~/code/rag_drg
bin/rag-drg stats                                             # how many chunks, per source
bin/rag-drg search "maxcore memory per core" --software orca  # should print a curated ORCA card
bin/rag-drg level "wb97xd/def2tzvp" --software orca           # is it supported, and how is it written?
```

From the agent:

```bash
claude mcp list        # rag-drg ... ✔ Connected
codex mcp list
```

Then **start a new agent session** (a session that was already open does not see the new
server) and ask something the knowledge base answers, for example *"How do I run a transition
state search in ORCA 6?"*. The agent should call `search_knowledge` before it answers.

#### 3. Add the manuals

A fresh install has the curated cards, the lessons and the public documentation, but no vendor
manuals. Two ways to add them, and you can use both:

```bash
bin/rag-drg fetch --manuals     # the manuals vendors publish openly: ORCA 5 and 6, Q-Chem 6.1,
                                # Gaussian 09 reference and 16 keyword pages, Molpro, CFOUR,
                                # RMG, Cantera, Chemkin, MESS
```

This downloads several hundred MB. The PDFs take a few minutes; the Gaussian, CFOUR, RMG, Cantera and
Chemkin manuals are read page by page, some from slow sites, and can take up to an hour together. The Molpro manual
needs Chrome or Chromium installed and is skipped without it. You can interrupt and run the
command again: a manual that is already complete is kept. RMG, Cantera and Chemkin need no crawl at all:
packed copies ship in `snapshots/` and are unpacked when the index is built, and a group can
keep packed copies of the vendor manuals in its private site repository
([snapshots/README.md](snapshots/README.md)). The table in
[sources/README.md](sources/README.md) lists each one.

For any other manual (a licensed PDF, a program not in the list), make a folder named after the
program and its version and put the file in it:

```
sources/terachem/1.9/userguide.pdf        ->  software "terachem", version "1.9"
sources/orca/6/orca_manual_6_1.pdf        ->  software "orca",     version "6"
```

That is all: no configuration and no command. PDFs, saved HTML pages and Markdown all work. If
a PDF is a scan, `bin/rag-drg check-pdf <file>` says so and how to make it searchable
([sources/README.md](sources/README.md)).

#### 4. Optional extras

* **Your clusters** (queues, install paths, submit scripts): clone your group's private site
  repository into `site/`, see "Add your group's cluster data" below.
* **Automatic input checks in Claude Code**: `bin/rag-drg install-hook` makes Claude Code check
  every ESS input and submit script it writes, see "Automatic input checks in Claude Code".

#### Day to day

**New and changed documents are indexed by themselves.** Whenever an agent session is open (or
the local server runs), rag-drg looks for new and changed files at start and every 5 minutes.
A new PDF in `sources/<program>/<version>/`, or a new card under `knowledge/`, is searchable
within minutes. Only the folders that changed are read again. To index at once, and see what
was read:

```bash
bin/rag-drg ingest            # --force re-reads every file, changed or not
```

**Updating rag-drg:**

```bash
cd ~/code/rag_drg && git pull && ./install.sh
```

Running `install.sh` again is always safe: it updates the environment, indexes what changed and
skips everything that is already set up. Open agent sessions keep the old version until restarted.

**Removing it:** `claude mcp remove rag-drg`, `codex mcp remove rag-drg`, delete the files
listed under step 1, then delete the checkout.

#### If something goes wrong

| Symptom | What to do |
|---|---|
| `install.sh: needs Python >= 3.10` | Install [uv](https://docs.astral.sh/uv/) and run `./install.sh` again; uv downloads a suitable Python itself. |
| "neither `claude` nor `codex` is on PATH" | Install the agent, then run `bin/rag-drg setup` (it only does what is missing). For another MCP client, register the command it prints: `<checkout>/bin/rag-drg serve`. |
| "already has an MCP server named rag-drg, kept" | An older registration exists (perhaps the shared server). To replace it: `claude mcp remove rag-drg`, then `bin/rag-drg setup`. |
| `claude mcp list` shows rag-drg as failed | Run `bin/rag-drg serve` in a terminal; it prints the reason and then waits (Ctrl-C to stop). |
| `rag-drg: no installation found` | `.venv/` is missing or incomplete: run `./install.sh`. |
| The agent answers without calling rag-drg | Start a new session. In Claude Code, `/mcp` should list rag-drg; in Codex, check that `~/.codex/AGENTS.md` has the "Group knowledge base" section. |
| A manual you added is not found | `bin/rag-drg ingest` shows each folder and how many chunks it gave. No chunks from a PDF usually means a scan: `bin/rag-drg check-pdf <file>`. Files directly in `sources/<program>/`, without a version folder, are not picked up. |
| An old install is used instead of `.venv` | `RAG_DRG_BIN` is set in your shell and wins over `.venv`; unset it. |

Options: the automatic check is switched off with `rag-drg serve --no-auto-ingest`,
`RAG_DRG_AUTO_INGEST=0` or `auto_ingest: false` in `rag_drg.yaml` (`auto_ingest: {interval: 60}`
changes the pace), and `auto_sources: false` stops undeclared folders from being indexed. The
list of manuals in the server's instructions to agents is written when the server starts, so a
new program or version appears there in the next agent session.

### Other ways to install (by hand, as a `uv tool`, for development)

`install.sh` is the short form of the steps below. Use them if you want a different layout.

rag-drg is a normal Python package (Python >= 3.10). Extras: `mcp` (MCP server), `pdf` (PDF
manuals), `chem` (basis-set checks, SMILES via RDKit), `st` (local embeddings), `dev` (tests).

**As a `uv tool`.** One fixed `rag-drg` command on your PATH. This works on a machine with conda, and doesn't care which env is active.

```bash
git clone <this repo> ~/code/rag_drg
uv tool install --python 3.12 --editable "$HOME/code/rag_drg[mcp,pdf,chem]"
uv tool dir --bin                    # where the `rag-drg` command is, usually ~/.local/bin
```
* `--python 3.12` makes uv use its own Python. Otherwise uv may base the tool on the active conda
  env's Python, and the tool breaks if that env is removed.
* `--editable` means `git pull` updates the code. rag-drg then finds the repo's `rag_drg.yaml`
  (and so its `index/`, `sources/` and `knowledge/`) from any directory. With a non-editable
  install, set `RAG_DRG_CONFIG=/path/to/rag_drg/rag_drg.yaml`.
* When a pull changes dependencies (`pyproject.toml`), re-run the install command with `--reinstall`.
* `pipx install --editable "$HOME/code/rag_drg[mcp,pdf,chem]"` is the pipx equivalent.

**For developing rag-drg (tests, lint):** use an environment inside the repo.

```bash
python -m venv .venv && .venv/bin/pip install -e '.[mcp,pdf,chem,dev]'   # or:
uv venv --python 3.12 && uv pip install --python .venv/bin/python -e '.[mcp,pdf,chem,dev]'   # or:
conda create -n rag-drg python=3.12 && conda activate rag-drg && pip install -e '.[mcp,pdf,chem,dev]'
```
Run `conda deactivate` before the `uv venv` line, or uv installs into the active conda env.
Everything in the repo calls **`bin/rag-drg`**: `.mcp.json`, the hooks, `deploy/refresh.sh` and
`deploy/rag-drg.service`. That launcher finds whichever install you have, trying in order:
1. `$RAG_DRG_BIN`;
2. `.venv/bin/rag-drg`;
3. the active conda env, unless it is conda's `base`;
4. a conda env named `rag-drg`/`rag_drg` (or `$RAG_DRG_CONDA_ENV`), then an active `base`
   (base is active in every shell, so a copy installed there must not shadow the named env);
5. `rag-drg` on PATH, which includes a `uv tool` install.

It also points `RAG_DRG_CONFIG` at the repo's `rag_drg.yaml`. In a service or cron job, set
`RAG_DRG_BIN` unless one of those already matches.

For the MCP server, don't use `conda run -n rag-drg rag-drg serve`: `conda run` captures the
program's output by default, and MCP talks over that output.

After installing by hand, `rag-drg setup` does the rest (index and agents), or do it step by
step: `rag-drg ingest --fetch` builds the index, and "Connect a local install" below registers
the server.

### Add your group's cluster data (the private site repository)

This repository is public, so it holds no cluster details. Login hosts, queues and their access
lists, node names and install paths live in a second, **private** repository that is cloned into
`site/` inside this one (`site/` is git-ignored). Skip this and everything still works, just with
no clusters: `list_servers()` is empty and no submit scripts are rendered.

**Your group already has a site repository** (you need read access to it):

```bash
cd ~/code/rag_drg
git clone git@github.com:<your-org>/<your-site-repo>.git site
rag-drg servers validate             # prints "servers.yaml: ok"
rag-drg servers list                 # your clusters, queues and installs
rag-drg ingest                       # indexes site/knowledge as the source `site`
```

**Starting one for a new group:**

```bash
cd ~/code/rag_drg
mkdir -p site/knowledge/hpc/servers && cd site && git init -b main
cp ../servers.example.yaml servers.yaml       # then replace the example clusters with yours
cd .. && rag-drg servers validate
rag-drg servers render-cards         # writes site/knowledge/hpc/servers/generated/<cluster>.md
rag-drg ingest
git -C site add -A && git -C site commit -m "Cluster registry"
gh repo create <your-org>/<your-site-repo> --private --source site --push
```

Keeping it up to date:
* `git pull` in this repository does not update `site/`. Run `git -C site pull --ff-only`, then
  `rag-drg ingest`. On a shared server the nightly `deploy/refresh.sh` pulls both; the account
  that runs it needs read access to the site repository (e.g. a read-only deploy key).
* On the shared server only the server needs the clone; members who connect over HTTP get the
  cluster data through the MCP tools.
* Never copy hosts, IP addresses, node lists or queue access lists from `site/` into this
  repository. What goes where, and how each part is read: [docs/site.md](docs/site.md).

### Connect a local install

`rag-drg setup` (run by `install.sh`) does this for Claude Code and Codex. By hand, or for
another client: register the absolute path of the command, because MCP clients start the server themselves and
don't activate environments:

```bash
RAG="$(uv tool dir --bin)/rag-drg"           # or /path/to/rag_drg/bin/rag-drg for a dev install
claude mcp add --scope user rag-drg -- "$RAG" serve
codex mcp add rag-drg -- "$RAG" serve        # or ~/.codex/config.toml, see integrations/codex/
claude mcp list; codex mcp list              # both should show rag-drg connected
```
Inside this repo, `.mcp.json` already registers the server through `bin/rag-drg`.

**Many agents on one machine.** Every MCP client started as above runs its own rag-drg
process: about 100 MB with keyword search, but about 900 MB with local embeddings
(`provider: sentence-transformers` loads torch and the model into each one). With several agents
open, run one local server and point them all at it:

```bash
cp deploy/rag-drg-local.service ~/.config/systemd/user/     # fix the paths inside
systemctl --user daemon-reload && systemctl --user enable --now rag-drg-local
curl http://127.0.0.1:8765/api/health

claude mcp remove rag-drg                                   # the entry that starts its own process
claude mcp add --scope user --transport http rag-drg http://127.0.0.1:8765/mcp
codex mcp remove rag-drg
codex mcp add rag-drg --url http://127.0.0.1:8765/mcp       # or url = "..." in ~/.codex/config.toml
```
(Without systemd: `bin/rag-drg serve --transport http --host 127.0.0.1 --port 8765 --auth none`
in a `tmux` session.) It listens on loopback only, so it needs no tokens. One process also means
one writer for `record_lesson`. The server must be running before you start agents; restart it
after pulling code changes (`systemctl --user restart rag-drg-local`). The HTTP transport is
stateless (no MCP session IDs), so agents that are already open keep working across a restart
(`--stateful` turns sessions back on). For semantic search with
many agents, an embedding server (`provider: openai` with Ollama or vLLM) keeps the model in one
place as well.
`GET /mcp 400` and `/.well-known/oauth-*` 404 lines in the server log are clients probing (for an
event stream, for a login) and are harmless when `claude mcp list` / `codex mcp list` show rag-drg
connected. If a client never connects, check it is registered as HTTP (Claude Code:
`--transport http`, not `sse`) and that your Codex version supports URL servers (`codex mcp add
--help` lists `--url`). Codex reads `$CODEX_HOME/config.toml` (default `~/.codex`): edit the one
`codex mcp list` actually uses.

Then give agents the habit:

* copy `integrations/claude-code/skills/group-knowledge/` to `~/.claude/skills/`, and/or
* append `integrations/claude-code/CLAUDE.md.snippet` to `~/.claude/CLAUDE.md` or to your project's
  `CLAUDE.md`.

**Codex** reads `AGENTS.md`, not `CLAUDE.md`, and has no skills or hooks for this, so the snippet is
the only thing that tells it to use rag-drg. Without it, Codex answers from memory or greps
whatever files it can find (a local ARC settings file, the rag_drg checkout).
```bash
echo "${CODEX_HOME:-$HOME/.codex}"      # Codex's home; the global AGENTS.md goes here
cat integrations/claude-code/CLAUDE.md.snippet >> "${CODEX_HOME:-$HOME/.codex}/AGENTS.md"
```
Or append it to a project's `AGENTS.md` to scope it to that project. Then, in a new Codex session:
1. `/mcp` should list rag-drg with its tools. If there are none, the server wasn't reachable when
   Codex started (with the shared local server: start it first).
2. Ask "What's the Q-Chem path on zeus?". The answer should come from a `server_info` or
   `search_knowledge` call, not from `rg` over files: the install path, the environment script
   to source and the Unix group the licence is limited to, as in your `servers.yaml`.

If you already have a Codex skill or `AGENTS.md` rule about a cluster, add a line to it that points
to `server_info(<cluster>)`, so the two don't send the agent in different directions.

The Claude Code `PostToolUse` hook (below) does not carry over to Codex, so in Codex, input
checks rely on that instruction (`check_input` via MCP, or `rag-drg check-input <file>`).

**Recording lessons.** When you correct an agent, turn the correction into a lesson so the next
agent doesn't repeat it:
* **Claude Code:** `cp integrations/claude-code/commands/lesson.md ~/.claude/commands/`, then type
  `/lesson` (optionally `/lesson the Q-Chem path was wrong`). The agent drafts the lesson from the
  conversation, shows it to you, and records it with `record_lesson` after your OK.
* **Codex:** `cp integrations/codex/prompts/lesson.md ~/.codex/prompts/`. Invoke it as a custom
  prompt; recent Codex versions list custom prompts under `/`, so check `/` in your version.
* **Terminal:** `rag-drg lesson` asks for the title, mistake, correction, domain and so on.
  Scripts pass them as flags instead.

Lessons start as `unreviewed`; `rag-drg lessons report` lists them for review (docs/lessons.md).

Local models: see [`integrations/local-models.md`](integrations/local-models.md) (MCP, or the
`rag-drg search --json` CLI as a tool).

### MCP tools

| Tool | Purpose |
|---|---|
| `search_knowledge(query, software, version, domain, doc_type, k)` | Hybrid search; results show scope, doc type, review status, `chunk_id`, source path/URL |
| `get_context(chunk_id, neighbors)` | Surrounding chunks from the same file |
| `read_document(path)` | A whole card or template (e.g. `slurm_orca`) |
| `list_documents(domain, software, doc_type)` | Browse what exists (e.g. all HPC templates) |
| `lookup_level_of_theory(name, software)` | Support/keyword table for a method across Gaussian, ORCA, Q-Chem, Psi4, Molpro, PySCF |
| `list_knowledge_sources()` | Index statistics: sources, software, versions |
| `record_lesson(title, mistake, correction, domain, software, version, evidence, tags)` | Write + index a correction; flags near-duplicates and can open a GitHub PR (disabled with `serve --readonly`) |
| `check_input(content, filename, submit_script_content)` | Check an ESS input (+ submit script) for known mistakes: spin/electron parity, memory/cores vs allocation, section structure, missing aux basis, functional/basis support, cluster limits |
| `check_basis(basis, elements \| smiles \| xyz)` | Is this basis defined for these elements (Basis Set Exchange)? ECPs, auxiliary sets, spelling |
| `diagnose_output(content, filename)` | What went wrong in a failed ESS job, and the ordered fixes |
| `list_servers()`, `server_info(name)` | The group's clusters from `servers.yaml` |
| `render_submit_script(server, software, input_file, cores, mem_gb, walltime, ...)` | A ready-to-run Slurm/PBS script with the registered absolute paths, checked against partition limits |
| `check_resources(server, partition, cores, mem_gb, walltime, gpus)` | Does a request fit the partition? |
| `cluster_query(server, what)` | Read-only live queries (jobs, quota, partitions); off unless enabled |

**Tool profiles.** `rag-drg serve --profile minimal` exposes only `search_knowledge`,
`find_tool` and `run_tool` (about 650 tokens instead of 4,800) for clients that load every tool
schema up front, e.g. local models; see [integrations/local-models.md](integrations/local-models.md).

### Command line

| Command | Purpose | Docs |
|---|---|---|
| `rag-drg search "..." [--software X --version V --max-tokens N --json]` | Search from a terminal or a script | |
| `rag-drg compose SPEC.yaml` (or `--program orca --job sp --method ...`) | Compose a checked ESS input + submit script from an explicit spec or your project's protocol file | [docs/compose.md](docs/compose.md) |
| `rag-drg arc check input.yml`, `arc compose input.yml --server zeus`, `arc schema` | ARC: validate input.yml against a schema generated from ARC `main`; compose the runner job (e.g. alon_q on node00) and ARC's `settings.py` / `submit.py` snippets | [docs/arc-input.md](docs/arc-input.md), [docs/arc-run.md](docs/arc-run.md) |
| `rag-drg check-input FILE [--submit SCRIPT]`, `--hook` | Input checker; `--hook` is the Claude Code hook mode (also routes ARC input.yml) | [docs/input-checker.md](docs/input-checker.md) |
| `rag-drg install-hook [--project] [--dry-run]` | Add that hook to Claude Code's `settings.json` (absolute path, tested, replaces an old one) | [docs/input-checker.md](docs/input-checker.md) |
| `rag-drg basis NAME --elements C,H,I` | Basis coverage check | [docs/input-checker.md](docs/input-checker.md) |
| `rag-drg diagnose OUTPUT` | Diagnose a failed job | [docs/diagnose.md](docs/diagnose.md) |
| `rag-drg level NAME [--software X]` | Level-of-theory support table | |
| `rag-drg servers list\|show\|validate\|render-cards\|arc-settings\|submit\|check\|query` | Cluster registry | [docs/servers.md](docs/servers.md) |
| `rag-drg eval`, `rag-drg queries report\|to-qa` | Retrieval test set, query log reports | [docs/evaluation.md](docs/evaluation.md) |
| `rag-drg agent-eval validate\|check-graders\|run\|report` | Real group tasks run by an agent with and without rag-drg, graded pass/fail | [docs/agent-eval.md](docs/agent-eval.md) |
| `rag-drg lessons report\|pr\|similar\|tidy` | Lesson review workflow | [docs/lessons.md](docs/lessons.md) |
| `rag-drg zotero sync\|status` | Zotero library sync | [docs/zotero.md](docs/zotero.md) |
| `rag-drg tokens add\|list\|revoke` | Per-person tokens for the HTTP server | [docs/auth.md](docs/auth.md) |
| `rag-drg tools-schema --format openai\|ollama` | Tool definitions for local-model frameworks | [integrations/local-models.md](integrations/local-models.md) |
| `rag-drg check-pdf`, `ingest`, `fetch`, `lint`, `stats`, `sources` | Content management | [sources/README.md](sources/README.md) |

### Using the shared server without installing anything

Group members only need one file: [`integrations/rag-drg-remote`](integrations/rag-drg-remote)
(standard-library Python) plus their token. It checks inputs, diagnoses outputs and searches via
the server, and works as the Claude Code hook. What runs where (shared server vs. your machine
vs. a per-user install for live cluster queries) is explained in
[docs/remote-client.md](docs/remote-client.md).

### Automatic input checks in Claude Code

Local install: `bin/rag-drg install-hook` adds the hook to `~/.claude/settings.json` (`--project`
for one project). It writes the absolute launcher path, tests the command before saving, and
replaces an earlier (or broken) rag-drg hook. Writing it by hand is error-prone, see
[docs/input-checker.md](docs/input-checker.md). Thin client, no install: add the hook from
[`integrations/claude-code/hooks.remote.json`](integrations/claude-code/hooks.remote.json). Every time an agent
writes an input file or submit script, it is checked; errors are fed back to the agent, which
then fixes them before anything is submitted.

## Growing the knowledge base (the part that matters)

The tool is only as good as what's in it. In order of value:

1. **Describe your clusters in `servers.yaml`** (copy `servers.example.yaml`; keep the real file in
   the private `site/` repository, [docs/site.md](docs/site.md); see
   [docs/servers.md](docs/servers.md)): partitions and limits, **absolute install paths of each
   ESS**, scratch, storage and quota commands. `rag-drg servers render-cards` then generates the
   cluster cards, `rag-drg servers arc-settings` the ARC `servers` block, and submit scripts and
   input checks use the real limits and paths.
2. **Review the draft cards** in `knowledge/ess/`, `knowledge/arc/`, `knowledge/hpc/`. They
   were written from general knowledge and marked `status: draft`; check each against the
   manual/your experience, fix, and set `status: verified`.
3. **Add the licensed manuals**, one PDF per manual and version, no manual splitting needed
   (see [`sources/README.md`](sources/README.md)): ORCA in `sources/orca/{5,6}/`, Gaussian in
   `sources/gaussian/{09,16}/`, Q-Chem in `sources/qchem/6.1/`, Molpro in
   `sources/molpro/{2024,2026}/`. HTML manuals (ORCA 6, Gaussian keyword pages) can be saved,
   wget-mirrored or crawled; books go in e.g. `sources/gaussian/book/` with a `_meta.yaml`;
   run `rag-drg check-pdf` to see whether a PDF needs OCR first. Exported cluster
   docs in `sources/hpc/<cluster>/`. These are git-ignored, so they go on the shared server or
   each person's copy. `rag-drg fetch --manuals` fetches every
   manual the vendors publish openly (ORCA 5 and 6, Q-Chem 6.1, Gaussian 09 and 16, CFOUR, the
   current Molpro manual as one PDF, which needs Chrome/Chromium); see `sources/README.md`.
   Also fill the `unknown` cells in `knowledge/ess/levels_of_theory.yaml` as you check them.
4. **Only group-wide knowledge belongs here.** Project-specific protocols and notes stay in each
   project's own repository (the compose tools accept a protocol file by path);
   `knowledge/projects/_TEMPLATE.md` is there for anything a project wants to share group-wide.
5. **Review lessons** that agents record: they arrive as `status: unreviewed` files in
   `knowledge/lessons/`; merge them via PR (verify, or fold into a card).

`rag-drg lint` validates front matter (run in CI). See [`knowledge/README.md`](knowledge/README.md) for the card format.

## How retrieval works

* **Chunking follows document structure**: Markdown/RST headings, Python functions/classes
  (ARC source), JSON-schema properties (ARC `output.yml`), Psi4 option subsections, PDF
  bookmarks (with page ranges; theory vs. keyword sections labelled), HTML headings, and one
  chunk per method in the level-of-theory table. Every chunk carries a heading breadcrumb title and metadata
  (`domain`, `software`, `version`, `doc_type`, `status`, `url`).
* **Hybrid ranking**: SQLite FTS5 BM25 over the whole query, an exact-phrase pass for
  identifiers (`GEOM_MAXITER`, `opt=(ts,calcfc)`, `def2-TZVP`), and, if configured,
  dense-vector similarity, fused with reciprocal-rank fusion.
* **Curated knowledge first**: lessons/gotchas/cards get a ranking boost, `verified` > `draft` >
  `unreviewed`, and at most 2 chunks per file are returned so one manual can't flood the results.
  When several manuals still fill every slot (ORCA 5 and 6 are separate files), the best curated
  card or lesson takes the last one. A chunk whose title names an identifier from the query
  (`wB97M-V`, `GEOM_MAXITER`) ranks above chunks that only mention it.
* **Version-aware filters**: `version="6"` matches chunks tagged 6, 6.0, or `5|6`, plus every
  chunk without a version.
* **Incremental**: re-ingest only touches changed chunks; embeddings are only computed for new ones.

Embeddings are optional. Keyword search already handles most agent queries (they are mostly
exact keywords); enable `sentence-transformers` or an OpenAI-compatible endpoint (Ollama,
vLLM) in `rag_drg.yaml` for paraphrased questions.

## Repository layout

```
rag_drg/            python package (chunking, store, search, ingest, lessons, MCP server, CLI)
rag_drg.yaml        source configuration
knowledge/          curated cards, templates, lessons  (committed, reviewed via PR)
papers/  sources/   local PDFs/HTML (git-ignored)
site/               your group's private site repository: servers.yaml, cluster cards (git-ignored)
integrations/       Claude Code skill + CLAUDE.md snippet, local-model notes
deploy/             systemd unit and nightly refresh script for a shared server
tests/              pytest suite
```

## Licence

MIT, see [LICENSE](LICENSE). Vendor manuals fetched into `sources/` keep their own licences and are not part of this repository.
