"""MCP server exposing the knowledge base to Claude Code and other MCP clients.

Run locally over stdio (one process per agent session)::

    claude mcp add rag-drg -- rag-drg serve

or once for the whole group over HTTP (recommended: one writer, shared lessons)::

    rag-drg serve --transport http --host 0.0.0.0 --port 8765
    claude mcp add --transport http rag-drg http://<host>:8765/mcp \
        --header "Authorization: Bearer $RAG_DRG_TOKEN"      # token from `rag-drg tokens add <name>`
"""

from __future__ import annotations

import logging
import os
import threading
import time

from .config import Config, load_config
from .ingest import embed_missing
from .levels import lookup
from .plugins import ServerContext, plugin_modules
from .lessons import index_lesson, write_lesson
from .search import Searcher, format_hits
from .store import Store, dumps

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
Research-group knowledge base: electronic structure software (ORCA, Gaussian, Q-Chem, Psi4,
Molpro, PySCF), the ARC codebase (input/output schema, settings, capabilities), kinetic modelling
(RMG, Arkane, Cantera, Chemkin mechanism files), HPC cluster
usage (submit scripts, queues, quotas) and project literature.
{coverage}
Use it BEFORE you:
- write or edit any ESS input file or ESS keyword/option (check exact syntax and version),
- write ARC input YAML, touch ARC settings/servers, or parse ARC output,
- run Arkane / compute thermo (check the level has AEC/BAC energy corrections),
- write a submit script or run scheduler/quota commands on a cluster,
- make claims about what a program/method can or cannot do.

Pass `software` (orca, gaussian, qchem, psi4, molpro, pyscf, arc, arkane, rmg, cantera, chemkin, mess) and `version` when you know them.
Use `doc_type="reference"` for keywords/syntax and `doc_type="theory"` for method background.
Use `lookup_level_of_theory` before translating a method/functional between codes.
Results tagged `lesson` or `gotcha` are corrections the group has already made - follow them.
With a small context window, pass `max_tokens` (e.g. 800) to `search_knowledge` for a compact
answer (most relevant lines only), then `get_context(chunk_id)` for the full text if needed.

Workflow for a calculation:
1. `lookup_level_of_theory` / `check_basis` for the method and basis on the target code.
2. Prefer `compose_ess_job(spec)` (checked input + submit script); if you write the input yourself,
   run `check_input(content, filename, submit_script_content)` and fix every error.
   ARC: `check_arc_input` for input.yml, `compose_arc_run` for the runner job and ARC settings.
3. For cluster jobs, `render_submit_script(server, software, input_file, ...)` instead of writing
   one by hand; `check_resources` for limits.
4. When a job fails, `diagnose_output` with the head (~100 lines) and tail (~300 lines) of the
   output file instead of reading the whole log.
When a human corrects you on something this knowledge base should have told you, call
`record_lesson` so the next agent does not repeat the mistake.
"""


def coverage_line(store: Store) -> str:
    """Which program versions have their manual in *this* index, for the server instructions.
    Read from the index, so a server without (say) the Gaussian 16 pages does not claim them."""
    try:
        versions = store.manual_versions()
    except Exception:  # noqa: BLE001 - an empty or older index must not stop the server
        versions = {}
    if not versions:
        return ""
    listed = "; ".join(f"{sw} {', '.join(vs)}" for sw, vs in versions.items())
    return (f"Manuals in this index (use these as `software` / `version`): {listed}. For any other "
            "version only curated cards and lessons apply; say so instead of assuming the syntax is the same.\n")


def backfill_embeddings(cfg: Config, searcher: Searcher, readonly: bool = False) -> int:
    """Embed chunks that have no vector yet, once the server's embedding model is loaded.

    Chunks indexed while embeddings were switched off (or by `ingest --no-embed`) are otherwise
    found by keyword only, and nobody is told to re-run `rag-drg ingest`. Uses its own
    connection, so searches carry on meanwhile. A read-only server cannot write: it logs how
    many chunks are affected instead. Returns the number of chunks embedded."""
    if not searcher.wait_for_embedder():
        return 0  # keyword-only index or model unavailable: nothing to do
    store = Store(cfg.index_path, readonly=True)
    try:
        missing = len(store.chunks_missing_embeddings())
    finally:
        store.close()
    if not missing:
        return 0
    if readonly:
        log.warning("%d chunk(s) have no embedding and are found by keyword only; "
                    "run `rag-drg ingest` on a machine that can write the index", missing)
        return 0
    log.info("embedding %d chunk(s) that have no vector yet (in the background)", missing)
    store = Store(cfg.index_path)
    try:
        return embed_missing(cfg, store, progress=log.info, embedder=searcher.embedder)
    except Exception as e:  # noqa: BLE001 - search keeps working without the new vectors
        log.warning("could not embed %d chunk(s): %s; run `rag-drg ingest`", missing, e)
        return 0
    finally:
        store.close()


AUTO_INGEST_INTERVAL = 300.0


def auto_ingest_interval(cfg: Config, enabled: bool | None = None) -> float | None:
    """Seconds between the server's own checks for new or changed files, or None when it must
    not index: `--no-auto-ingest`, `RAG_DRG_AUTO_INGEST=0`, or `auto_ingest: false` in the
    config. `auto_ingest: {interval: 60}` changes the pace."""
    setting = cfg.extra.get("auto_ingest", True)
    env = os.environ.get("RAG_DRG_AUTO_INGEST", "").strip().lower()
    if enabled is False or env in ("0", "false", "no", "off") or setting is False:
        return None
    interval = setting.get("interval", AUTO_INGEST_INTERVAL) if isinstance(setting, dict) else AUTO_INGEST_INTERVAL
    return max(1.0, float(interval))


def auto_ingest_once(cfg: Config, searcher: Searcher | None = None) -> list[str]:
    """Index whatever changed on disk since the last ingest: a PDF dropped into sources/, an
    edited card. Nothing is downloaded. Sources without file changes cost one directory listing.
    Returns the names of the sources that changed; [] also when another process is ingesting."""
    from .ingest import changed_sources, ingest

    if cfg.path is not None:
        cfg = load_config(cfg.path)  # again each time: a new sources/<program>/<version>/ folder is a new source
    lines: list[str] = []
    report = ingest(cfg, embed=False, progress=lines.append, wait=False)
    changed = changed_sources(report)
    if not changed:
        return []
    for line in lines:
        if any(line.startswith(f"[{name}]") for name in changed):
            log.info("auto-ingest: %s", line)
    if searcher is not None and searcher.wait_for_embedder():  # reuse the server's loaded model
        store = Store(cfg.index_path)
        try:
            embed_missing(cfg, store, progress=log.info, embedder=searcher.embedder)
        finally:
            store.close()
    return changed


def start_auto_ingest(cfg: Config, searcher: Searcher | None, interval: float) -> threading.Thread:
    """Check for changed files now and then every `interval` seconds, in the background."""
    def loop():
        while True:
            try:
                auto_ingest_once(cfg, searcher)
            except Exception as e:  # noqa: BLE001 - searching the existing index must carry on
                log.warning("auto-ingest failed: %s (run `rag-drg ingest` to see why)", e)
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="rag-drg-auto-ingest", daemon=True)
    thread.start()
    return thread


def _server_class():
    """MCP Python SDK 2.x calls it MCPServer; 1.x called it FastMCP."""
    try:
        from mcp.server.mcpserver import MCPServer

        return MCPServer, 2
    except ImportError:
        pass
    try:
        from mcp.server.fastmcp import FastMCP

        return FastMCP, 1
    except ImportError as e:  # pragma: no cover - optional dep
        raise SystemExit("The MCP server needs `pip install 'rag-drg[mcp]'`") from e


def resolve_profile(cfg: Config, profile: str | None = None) -> str:
    """--profile > $RAG_DRG_PROFILE > `mcp: {profile: ...}` in the config > "full"."""
    return (profile or os.environ.get("RAG_DRG_PROFILE") or (cfg.extra.get("mcp") or {}).get("profile")
            or "full").strip().lower()


def build_server(cfg: Config, readonly: bool = False, host: str = "127.0.0.1", port: int = 8765,
                 profile: str | None = None):
    """Build the MCP server. `profile` "full" exposes every tool; "minimal" exposes only
    search_knowledge, find_tool and run_tool (see rag_drg/toolbox.py)."""
    from .toolbox import MINIMAL_INSTRUCTIONS, MINIMAL_SEARCH_DESCRIPTION, ToolRegistrar, register_discovery_tools, tool_hints

    profile = resolve_profile(cfg, profile)
    server_cls, sdk_major = _server_class()
    store = Store(cfg.index_path, readonly=readonly)
    instructions = (MINIMAL_INSTRUCTIONS if profile == "minimal"
                    else INSTRUCTIONS.replace("{coverage}", coverage_line(store)))
    searcher = Searcher(cfg, store=store, lazy=True)  # don't hold up the MCP handshake
    lock = threading.Lock()
    if searcher._embedder_thread is not None:  # semantic search configured: fill in missing vectors
        threading.Thread(target=backfill_embeddings, args=(cfg, searcher, readonly),
                         name="rag-drg-embed-backfill", daemon=True).start()
    if sdk_major >= 2:
        server = server_cls("rag-drg", instructions=instructions)
    else:
        server = server_cls("rag-drg", instructions=instructions, host=host, port=port)
    mcp = ToolRegistrar(server, profile)  # every tool registration goes through the profile filter
    server._rag_drg_sdk_major = sdk_major  # used by serve()
    ctx = ServerContext(cfg=cfg, store=store, searcher=searcher, lock=lock, readonly=readonly)
    server._rag_drg_ctx = ctx
    server._rag_drg_tools = mcp

    @mcp.tool(description=MINIMAL_SEARCH_DESCRIPTION if profile == "minimal" else None)
    def search_knowledge(
        query: str,
        software: str | None = None,
        version: str | None = None,
        domain: str | None = None,
        doc_type: str | None = None,
        k: int = 6,
        max_tokens: int | None = None,
    ) -> str:
        """Search the group knowledge base (hybrid keyword + semantic).

        Args:
            query: Natural-language question or exact keywords, e.g. "ORCA TS optimisation
                with numerical Hessian" or "%maxcore".
            software: Restrict to one program: orca, gaussian, qchem, psi4, molpro, pyscf, arc,
                or a scheduler such as slurm / pbs.
            version: Restrict to a version, e.g. "6" (ORCA 6.x), "16" or "09" (Gaussian), "6.1" (Q-Chem), "2024".
                Chunks without a version always match.
            domain: ess | arc | kinetics | hpc | project | literature | lessons
            doc_type: lesson | gotcha | card | template | schema | reference (keywords/usage) |
                theory (method background from manuals) | code | paper
            k: Number of results (default 6, max 20).
            max_tokens: Answer budget for small-context models (about 4 characters per token).
                When set, curated lessons/gotchas/cards come first and each result is cut to
                its most relevant lines, keeping citations. Default: full results.
        """
        from .search import make_reranker

        if max_tokens is not None:
            max_tokens = max(50, int(max_tokens))
        with lock:
            hits = searcher.search(
                query, k=max(1, min(int(k), 20)), domain=domain, software=software,
                version=version, doc_type=doc_type, rerank=make_reranker(cfg),
            )
        ctx.emit({
            "tool": "search_knowledge",
            "args": {"query": query, "software": software, "version": version, "domain": domain,
                     "doc_type": doc_type, "k": k, "max_tokens": max_tokens},
            "n_results": len(hits),
            "results": [{"source": h.chunk.source, "path": h.chunk.path, "title": h.chunk.title,
                         "doc_type": h.chunk.doc_type, "score": round(h.score, 5)} for h in hits],
        })
        out = format_hits(hits, query=query, max_tokens=max_tokens)
        hints = tool_hints(query, set(mcp.specs))
        if hints:
            how = "run_tool(name, args) (find_tool shows the arguments)" if profile == "minimal" else "the tool"
            out += "\n\nTool hint: " + "; ".join(hints) + f". Call it via {how}."
        return out

    @mcp.tool()
    def get_context(chunk_id: int, neighbors: int = 2) -> str:
        """Return the chunk with `chunk_id` plus `neighbors` chunks before/after it from the same file."""
        with lock:
            chunks = searcher.context(int(chunk_id), max(0, min(int(neighbors), 10)))
        if not chunks:
            return f"No chunk with id {chunk_id}."
        head = f"{chunks[0].source}:{chunks[0].path}"
        return head + "\n\n" + "\n\n".join(f"## {c.title} (chunk {c.id})\n{c.text}" for c in chunks)

    @mcp.tool()
    def read_document(path: str, source: str | None = None) -> str:
        """Return a whole document (e.g. a curated card or submit-script template) by path.

        `path` may be a full indexed path (as shown in search results after `source:`)
        or a unique substring of it, e.g. "slurm_orca".
        """
        with lock:
            matches = store.find_files(path, limit=20)
            if source:
                matches = [m for m in matches if m[0] == source]
            exact = [m for m in matches if m[1] == path]
            if exact:
                matches = exact
            if not matches:
                return f"No document matching '{path}'."
            if len(matches) > 1:
                return "Ambiguous, candidates:\n" + "\n".join(f"- {s}:{p}" for s, p in matches)
            src_name, rel = matches[0]
            # Prefer the file on disk for local sources (exact formatting of templates).
            for s in cfg.sources + [_lessons(cfg)]:
                if s.name == src_name and s.type == "local" and s.path and (s.path / rel).is_file():
                    f = s.path / rel
                    if f.suffix.lower() != ".pdf":
                        return f"{src_name}:{rel}\n\n" + f.read_text(errors="replace")
            chunks = store.file_chunks(src_name, rel)
        return f"{src_name}:{rel}\n\n" + "\n\n".join(c.text for c in chunks)

    @mcp.tool()
    def list_documents(
        domain: str | None = None, software: str | None = None, doc_type: str | None = None, limit: int = 100
    ) -> str:
        """List indexed documents (one line per file), optionally filtered. Useful to browse
        curated cards, templates and lessons for a program before searching."""
        with lock:
            rows = store.list_files(domain=domain, software=software, doc_type=doc_type, limit=min(int(limit), 500))
        if not rows:
            return "No documents match."
        lines = []
        for r in rows:
            scope = "/".join(x for x in (r["domain"], r["software"]) if x) or "-"
            v = f" v{r['version'].replace('|', ',')}" if r["version"] else ""
            st = f" [{r['status']}]" if r["status"] else ""
            lines.append(f"- {r['source']}:{r['path']}  ({scope}{v}, {r['doc_type']}{st}) {(r['title'] or '').split(' > ')[0]}")
        return "\n".join(lines)

    @mcp.tool()
    def lookup_level_of_theory(name: str = "", software: str | None = None) -> str:
        """Which ESS supports a method/functional/dispersion/solvation model, and how each writes it.

        Use this before translating a level of theory between codes (e.g. an ARC level
        'wb97xd/def2tzvp' to ORCA) or choosing a code for a method. Names are matched loosely
        ("wB97X-D", "wb97xd", "DLPNO-CCSD(T)/cc-pVTZ"). Empty name lists all known entries.

        Args:
            name: Method, functional or model name, optionally with '/basis'.
            software: Only show this code's row (gaussian, orca, qchem, psi4, molpro, pyscf),
                plus which other codes support it as-is.
        """
        out = lookup(cfg, name or None, software)
        ctx.emit({"tool": "lookup_level_of_theory", "args": {"name": name, "software": software},
                  "n_results": 0 if out.startswith(("No ", "'")) else 1})
        return out

    @mcp.tool()
    def list_knowledge_sources() -> str:
        """Show what the index contains: chunk counts per source, domain, software, doc type and versions."""
        with lock:
            return dumps(store.stats())

    if not readonly:

        @mcp.tool()
        def record_lesson(
            title: str,
            mistake: str,
            correction: str,
            domain: str,
            software: str | None = None,
            version: str | None = None,
            evidence: str | None = None,
            tags: list[str] | None = None,
        ) -> str:
            """Record a correction so future agents don't repeat a mistake.

            Call this when a user corrects you about ESS syntax/capabilities, ARC usage, HPC
            usage or project conventions - or when you discover the knowledge base itself was
            wrong or missing something. Keep it short and concrete.

            Args:
                title: One line, e.g. "ORCA 6: use %maxcore per core in MB, not total".
                mistake: What was done/assumed wrongly (include the wrong snippet).
                correction: The correct approach (include the right snippet).
                domain: ess | arc | kinetics | hpc | project | literature (ess requires `software`)
                software: orca | gaussian | psi4 | molpro | pyscf | arc | slurm | pbs | ...
                version: Version it applies to, if specific (e.g. "6", "16", "2024").
                evidence: Manual section, URL, error message or who confirmed it.
                tags: Extra keywords that will help retrieval.
            """
            from .lessons import check_lesson_meta, find_similar, lesson_text
            from .tools.lessons_workflow import submit_lesson

            try:
                check_lesson_meta(domain, software)
            except ValueError as e:
                return f"error: {e}"
            author = ctx.current_user() or os.environ.get("RAG_DRG_AUTHOR") or os.environ.get("USER")
            with lock:
                similar = find_similar(
                    cfg, searcher, lesson_text(title, mistake, correction), software=software, domain=domain,
                )
                path = write_lesson(
                    cfg, title=title, mistake=mistake, correction=correction, domain=domain,
                    software=software, version=version, evidence=evidence, tags=tags, author=author,
                    similar=[s.path for s in similar],
                )
                index_lesson(cfg, store, path)
                try:
                    embed_missing(cfg, store, progress=lambda *_: None, embedder=searcher.embedder)
                except Exception:  # noqa: BLE001 - keyword search still finds it
                    pass
            rel = path.relative_to(cfg.root) if path.is_relative_to(cfg.root) else path
            # Git/GitHub work happens outside the index lock and never raises.
            pr = submit_lesson(cfg, path, author=author)
            ctx.emit({"tool": "record_lesson", "args": {"title": title, "domain": domain, "software": software,
                                                        "version": version, "tags": tags},
                      "path": str(rel), "n_results": 1, "similar": [s.path for s in similar],
                      "pr": pr.pr_url if pr else None, "pr_error": pr.error if pr else None})
            out = f"Lesson saved to {rel} (status: unreviewed) and indexed."
            if similar:
                out += "\npossibly duplicates: " + ", ".join(f"{s.path} ({s.score:.2f})" for s in similar)
                out += ("\nIf one of these already says the same thing, tell the user; the reviewer can merge them "
                        "(they are listed in the lesson's `similar:` front matter).")
            if pr is None:
                out += "\nAsk the user to commit it and open a PR so the group can review it."
            else:
                out += "\n" + pr.summary()
            return out

    for mod in plugin_modules():
        if hasattr(mod, "register_mcp"):
            mod.register_mcp(mcp, ctx)
    register_discovery_tools(mcp, ctx)

    return server


def _lessons(cfg: Config):
    from .lessons import lessons_source

    return lessons_source(cfg)


def serve(
    cfg: Config,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8765,
    readonly: bool = False,
    auth: str = "token",
    allowed_hosts: list[str] | None = None,
    allow_unauthenticated: bool = False,
    ssl_certfile: str | None = None,
    ssl_keyfile: str | None = None,
    profile: str | None = None,
    stateful: bool = False,
    auto_ingest: bool | None = None,
):
    """Run the server. stdio: plain MCP. http/sse: MCP + REST API (/api) on one uvicorn server,
    behind bearer-token auth unless `auth="none"` (see docs/auth.md)."""
    interval = None if readonly else auto_ingest_interval(cfg, auto_ingest)
    if transport not in ("http", "streamable-http", "sse"):
        mcp = build_server(cfg, readonly=readonly, host=host, port=port, profile=profile)
        if interval:
            start_auto_ingest(cfg, getattr(getattr(mcp, '_rag_drg_ctx', None), 'searcher', None), interval)
        mcp.run()
        return

    from .auth import TokenStore, is_loopback, tokens_path
    from .http_app import attach_user, run_http

    auth_cfg = cfg.extra.get("auth") or {}
    hosts = list(auth_cfg.get("allowed_hosts") or []) + list(allowed_hosts or [])
    token_store = None
    if auth == "token":
        token_store = TokenStore(tokens_path(cfg))
        if not token_store.entries():
            raise SystemExit(
                f"No API tokens in {token_store.path}. Create one with `rag-drg tokens add <name>`, "
                "or run with `--auth none` (loopback only, or add --allow-unauthenticated)."
            )
    elif auth == "none":
        if not is_loopback(host) and not allow_unauthenticated:
            raise SystemExit(
                f"Refusing to serve licensed manual text without authentication on {host}. "
                "Use token auth (default), bind 127.0.0.1, or pass --allow-unauthenticated."
            )
    else:
        raise SystemExit(f"Unknown auth mode {auth!r} (token | none)")

    # A shared HTTP server runs as a service account: never treat its own Unix identity as the
    # requesting user's for queue-access rules (clients send theirs; see docs/remote-client.md).
    # Set only once all start-up checks have passed, just before the server is built. Forced (not
    # setdefault): an inherited empty/0 value must not turn the shared server into a local one.
    os.environ["RAG_DRG_SERVER_MODE"] = "1"
    mcp = build_server(cfg, readonly=readonly, host=host, port=port, profile=profile)
    attach_user(mcp)  # events (and lessons) carry the token owner's name
    if interval:
        start_auto_ingest(cfg, getattr(getattr(mcp, '_rag_drg_ctx', None), 'searcher', None), interval)
    run_http(mcp, "sse" if transport == "sse" else "http", host, port, hosts, token_store,
             ssl_certfile=ssl_certfile, ssl_keyfile=ssl_keyfile, stateless=not stateful)
