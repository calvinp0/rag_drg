#!/usr/bin/env bash
# One-command local install:   git clone <this repo> && cd rag_drg && ./install.sh
#
# Makes .venv/ in this folder (with uv when it is installed, else python3 -m venv), installs
# rag-drg into it, then runs `rag-drg setup`: builds the index and registers the MCP server
# with Claude Code and Codex. Arguments go to setup (--manuals, --no-agents, --dry-run, ...).
# Safe to run again; do so after a `git pull` that changed pyproject.toml.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$repo"
extras="${RAG_DRG_EXTRAS:-mcp,pdf,chem}"

if command -v uv >/dev/null 2>&1; then
    [ -x .venv/bin/python ] || uv venv --python 3.12 .venv
    # --python: install into .venv even when a conda env is active
    uv pip install --python .venv/bin/python -e ".[$extras]"
else
    py="$(command -v python3 || command -v python || true)"
    if [ -z "$py" ] || ! "$py" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        echo "install.sh: needs Python >= 3.10 (or install uv: https://docs.astral.sh/uv/)" >&2
        exit 1
    fi
    [ -x .venv/bin/python ] || "$py" -m venv .venv
    .venv/bin/python -m pip install --quiet --upgrade pip
    .venv/bin/python -m pip install -e ".[$extras]"
fi

# the launcher would prefer an RAG_DRG_BIN from the environment over the .venv just made
RAG_DRG_BIN="$repo/.venv/bin/rag-drg" exec "$repo/bin/rag-drg" setup "$@"
