"""``rag-drg setup``: everything after the install, in one command.

A local install used to be a list of steps from the README: fetch the public sources, build the
index, register the MCP server with each agent (absolute path), copy the skill and the /lesson
command. This command does them in order, skips what is already done, and says what it did.
It is safe to run again (after a `git pull`, or after installing another agent).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .install_hook import launcher

SERVER_NAME = "rag-drg"
SNIPPET_MARK = "## Group knowledge base (rag-drg)"


def server_command() -> str | None:
    """What an agent should run: this checkout's bin/rag-drg, else `rag-drg` on PATH. Absolute,
    because agents start the server themselves and activate no environment."""
    exe = launcher()
    if exe is not None:
        return str(exe)
    found = shutil.which("rag-drg")
    return str(Path(found).resolve()) if found else None


def integrations_dir() -> Path | None:
    p = Path(__file__).resolve().parents[2] / "integrations"
    return p if p.is_dir() else None


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    # from the home directory: inside this repo `claude mcp get` would find the project's .mcp.json
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=Path.home())


def register_agent(agent: str, command: str, dry_run: bool, out: Callable[[str], None]) -> str:
    """Register the server with one agent CLI. Returns "missing", "kept", "added" or "failed"."""
    if not shutil.which(agent):
        return "missing"
    if _run([agent, "mcp", "get", SERVER_NAME]).returncode == 0:
        out(f"  {agent}: already has an MCP server named {SERVER_NAME}, kept "
            f"(`{agent} mcp remove {SERVER_NAME}` first to replace it)")
        return "kept"
    add = [agent, "mcp", "add"] + (["--scope", "user"] if agent == "claude" else []) + [SERVER_NAME, "--", command, "serve"]
    if dry_run:
        out(f"  {agent}: would run: {' '.join(add)}")
        return "added"
    r = _run(add)
    if r.returncode != 0:
        out(f"  {agent}: registering failed: {(r.stderr or r.stdout).strip()}\n    run it yourself: {' '.join(add)}")
        return "failed"
    out(f"  {agent}: registered ({command} serve)")
    return "added"


def copy_file(src: Path, dest: Path, dry_run: bool, out: Callable[[str], None]) -> None:
    """Copy one integration file, keeping a different file that is already there."""
    if dest.exists():
        same = dest.read_bytes() == src.read_bytes()
        out(f"  {dest}: {'up to date' if same else 'exists and differs, kept (delete it to get the new one)'}")
        return
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    out(f"  {dest}: {'would be ' if dry_run else ''}installed")


def append_snippet(snippet: Path, dest: Path, dry_run: bool, out: Callable[[str], None]) -> None:
    """Add the "use rag-drg" instructions to an agent's instruction file, once."""
    have = dest.read_text() if dest.exists() else ""
    if SNIPPET_MARK in have:
        out(f"  {dest}: already has the rag-drg instructions")
        return
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(have + ("\n" if have and not have.endswith("\n\n") else "") + snippet.read_text())
    out(f"  {dest}: rag-drg instructions {'would be ' if dry_run else ''}added")


def setup_agents(home: Path, codex_home: Path, dry_run: bool, out: Callable[[str], None]) -> None:
    command = server_command()
    if command is None:
        out("  can't find bin/rag-drg or rag-drg on PATH; agents not registered")
        return
    found = {agent: register_agent(agent, command, dry_run, out) for agent in ("claude", "codex")}
    if all(state == "missing" for state in found.values()):
        out("  neither `claude` nor `codex` is on PATH; for another MCP client, register this command:\n"
            f"    {command} serve")
    files = integrations_dir()
    if files is None:
        out("  integrations/ is not next to this install (not an editable install): skill and /lesson not copied")
        return
    if found["claude"] != "missing":
        # the skill is what makes Claude Code consult the knowledge base before writing an input
        copy_file(files / "claude-code/skills/group-knowledge/SKILL.md",
                  home / ".claude/skills/group-knowledge/SKILL.md", dry_run, out)
        copy_file(files / "claude-code/commands/lesson.md", home / ".claude/commands/lesson.md", dry_run, out)
    if found["codex"] != "missing":
        # Codex has no skills: AGENTS.md is the only thing that tells it to use rag-drg
        append_snippet(files / "claude-code/CLAUDE.md.snippet", codex_home / "AGENTS.md", dry_run, out)
        copy_file(files / "codex/prompts/lesson.md", codex_home / "prompts/lesson.md", dry_run, out)


def setup(cfg, fetch: bool = True, manuals: bool = False, agents: bool = True, dry_run: bool = False,
          home: Path | None = None, codex_home: Path | None = None, out: Callable[[str], None] = print) -> int:
    import os

    from ..ingest import download_manuals, fetch_source, ingest
    from ..snapshots import restore_snapshot

    home = home or Path.home()
    codex_home = codex_home or Path(os.environ.get("CODEX_HOME") or home / ".codex")

    out("1. Index" + (" (dry run: skipped)" if dry_run else ""))
    if not dry_run:
        if manuals:
            for src in cfg.sources:
                try:
                    if src.download:
                        download_manuals(src, progress=out)
                    if src.manual and src.type != "local":
                        restore_snapshot(cfg, src, out)
                    if src.manual and src.type != "local" and not (src.path / "_urls.json").exists():
                        out(f"[{src.name}] crawling (this one is slow) ...")
                        fetch_source(src, cfg)
                except Exception as e:  # noqa: BLE001 - one vendor site being down must not stop the setup
                    out(f"[{src.name}] not fetched: {e}")
        # a new install has none of the licensed manuals yet: don't list every empty folder
        quiet = (" 0 chunks: ", "skipped: ", "no file changes, 0 chunks")
        report = ingest(cfg, fetch=fetch, progress=lambda m: None if any(q in m for q in quiet) else out(m))
        chunks = sum(sum(v for k, v in res.items() if k != "removed") for res in report.values() if isinstance(res, dict))
        out(f"  index: {cfg.index_path} ({chunks} chunks)")

    out("2. Agents")
    if agents:
        setup_agents(home, codex_home, dry_run, out)
    else:
        out("  skipped (--no-agents)")

    sources = cfg.root / "sources"
    out(f"""
Done. Start a new agent session and ask it something (e.g. "how do I run a TS search in ORCA 6?").

Adding documents later needs no command:
  * a manual: put the PDF (or saved HTML pages) in {sources}/<program>/<version>/
  * a card or a lesson: add the Markdown file under {cfg.root / 'knowledge'}/
  The server notices new and changed files by itself within a few minutes.
Manuals that are public (ORCA, Q-Chem, Gaussian keywords, Molpro, CFOUR, RMG, Cantera, Chemkin, MESS):
  rag-drg fetch --manuals      (or run setup with --manuals)""")
    return 0


# ------------------------------------------------------------------ plugin hooks


def register_cli(subparsers):
    p = subparsers.add_parser(
        "setup", help="after installing: build the index and connect Claude Code / Codex (safe to re-run)")
    p.add_argument("--manuals", action="store_true",
                   help="also download the manuals vendors publish (several hundred MB, some slow sites)")
    p.add_argument("--no-fetch", action="store_true", help="don't clone/update the public repositories (ARC, Psi4, PySCF)")
    p.add_argument("--no-agents", action="store_true", help="only build the index; register nothing, copy nothing")
    p.add_argument("--dry-run", action="store_true", help="say what would be registered and copied; change nothing")
    return {"setup": _cli}


def _cli(args, cfg) -> int:
    return setup(cfg, fetch=not args.no_fetch, manuals=args.manuals, agents=not args.no_agents,
                 dry_run=args.dry_run, out=lambda m: print(m, file=sys.stderr))
