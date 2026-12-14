# rag-drg repository notes for agents

- Python package in `rag_drg/`; config in `rag_drg.yaml`; curated content in `knowledge/`.
- Setup: `python -m venv .venv && .venv/bin/pip install -e '.[mcp,pdf,dev]'` (or uv / a conda env: README "Install").
  Run the CLI through `bin/rag-drg`, which finds the install (`.venv`, `$RAG_DRG_BIN`, conda env, PATH).
  `./install.sh` does the install and runs `rag-drg setup` (index + agent registration).
- Before committing: `bin/rag-drg lint` and `python -m pytest -q` with that environment's Python (e.g. `.venv/bin/python`).
- Knowledge cards must have front matter (`title`, `domain`, `doc_type`, `status`, and
  `software` for ESS cards). Only write facts you can back with the manual or a calculation;
  new cards start as `status: draft`. Never mark a card `verified` yourself; that's for a human reviewer.
- `index/`, `sources_cache/`, and PDFs under `sources/` and `papers/` are git-ignored; never commit them.
  `snapshots/*.tar.gz` (packed crawls, `rag-drg snapshot`) are committed, but only for documentation whose
  licence allows redistribution (licence text in `snapshots/LICENSES/`); vendor manuals go to `site/snapshots/`.
  The Chemkin snapshot is a decision of the repository owner, noted in `snapshots/README.md`; don't add others like it.
- This repository is public. Cluster details (hosts, IPs, node names, queue access lists, install
  paths) live in the private `site/` clone (docs/site.md, git-ignored); never copy them into tracked files.
- The MCP server supports both MCP Python SDK 1.x (`FastMCP`) and 2.x (`MCPServer`); keep both paths working.
- Agent tasks (`eval/tasks.yaml`): every task needs `eval/tasks/<id>/reference/` passing and ideally
  `bad/` variants failing (`bin/rag-drg agent-eval check-graders`). Never edit cards or ranking just to pass a
  `holdout` task.
