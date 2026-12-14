"""Configuration loading.

The config file (``rag_drg.yaml``) is looked up in this order:
``--config`` argument, ``$RAG_DRG_CONFIG``, ``./rag_drg.yaml``, then the
repository root next to this package. Relative paths inside the file are
resolved against the directory that contains the config file, so the same
config works for everyone who clones the repo.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_NAME = "rag_drg.yaml"


@dataclass
class EmbeddingConfig:
    # "none" -> keyword (BM25) search only; works everywhere with no extra deps.
    # "sentence-transformers" -> local model, e.g. BAAI/bge-small-en-v1.5.
    # "openai" -> any OpenAI-compatible /v1/embeddings endpoint (Ollama, vLLM, LM Studio, OpenAI).
    provider: str = "none"
    model: str = "BAAI/bge-small-en-v1.5"
    base_url: str | None = None
    api_key_env: str | None = None
    batch_size: int = 32


@dataclass
class SourceConfig:
    name: str
    type: str  # "local" | "git" | "url"
    path: Path | None = None  # local: directory/file; git/url: filled in as cache dir
    url: str | None = None
    urls: list[str] = field(default_factory=list)
    ref: str | None = None
    sparse: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=lambda: ["**/*"])
    exclude: list[str] = field(default_factory=list)
    domain: str | None = None
    software: str | None = None
    version: str | None = None
    doc_type: str = "reference"
    # Per-file overrides: [{"glob": "arc/schemas/*.json", "doc_type": "schema"}, ...]; first match wins.
    doc_type_rules: list[dict] = field(default_factory=list)
    # One repository documenting two programs (RMG-Py: RMG and Arkane): the first rule whose glob
    # matches a file sets its `software` and, optionally, `domain`: [{glob, software, domain}].
    software_rules: list[dict] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    enabled: bool = True
    base_url: str | None = None  # used to build citation links for files in the source
    # url sources only: follow links from the start `urls`, staying under `allow_prefix`.
    crawl: bool = False
    allow_prefix: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)  # substrings; matching URLs are skipped
    # [regex, replacement] pairs applied to every link the crawl finds, before allow/deny. Keeps a
    # crawl in one view of a site whose pages link to both (a wiki's print view and its normal one).
    rewrite: list[list[str]] = field(default_factory=list)
    max_pages: int = 200
    max_depth: int | None = None  # link hops from the start urls (None = unlimited within allow_prefix)
    delay: float = 0.5
    # local sources only: files the vendor publishes for download, fetched into the source folder
    # by `rag-drg fetch --manuals` (see ingest.download_manuals). Each entry is a URL, or
    # {page: URL, link: "orca.pdf"} (the link on that page ending in ...), optionally with
    # `creates: <name>` (file or folder the download produces; skipped when it is already there).
    download: list = field(default_factory=list)
    # A vendor manual that is crawled or cloned (e.g. the Gaussian keyword pages): fetched only by
    # `rag-drg fetch --manuals` or `--source NAME`, never by a plain `fetch` or `ingest --fetch`
    # (the nightly job must not crawl vendor sites). Indexed like any source once it is there.
    manual: bool = False
    # Not declared in the config: found as sources/<program>/<version>/ (see discovered_sources).
    # When the folder goes away, so do its chunks.
    auto: bool = False


@dataclass
class Config:
    root: Path
    index_path: Path
    cache_dir: Path
    lessons_dir: Path
    embeddings: EmbeddingConfig
    sources: list[SourceConfig]
    chunk_size: int = 1500
    chunk_overlap: int = 200
    # The whole merged YAML, so feature plugins can read their own top-level sections
    # (e.g. cfg.extra.get("zotero")) without changes to this file.
    extra: dict = field(default_factory=dict)
    # The file this was loaded from, so a long-running server can load it again.
    path: Path | None = None

    def source(self, name: str) -> SourceConfig:
        for s in self.sources:
            if s.name == name:
                return s
        raise KeyError(f"Unknown source '{name}'. Known: {[s.name for s in self.sources]}")


def _find_config(explicit: str | os.PathLike | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("RAG_DRG_CONFIG"):
        candidates.append(Path(os.environ["RAG_DRG_CONFIG"]))
    candidates.append(Path.cwd() / DEFAULT_CONFIG_NAME)
    candidates.append(Path(__file__).resolve().parent.parent / DEFAULT_CONFIG_NAME)
    for c in candidates:
        if c.is_file():
            return c.resolve()
    raise FileNotFoundError(
        f"No {DEFAULT_CONFIG_NAME} found (tried: {', '.join(str(c) for c in candidates)})"
    )


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _version_str(value: Any) -> str | None:
    """`version: "16"` or `version: ["09", "16"]` -> "16" / "09|16"."""
    if value is None or value == "":
        return None
    if isinstance(value, (list, tuple)):
        return "|".join(str(v) for v in value)
    return str(value)


# The group's private companion repository, cloned into <repo>/site (git-ignored). It holds what
# must not be public: servers.yaml, the cluster cards, site-only eval tasks. See docs/site.md.
SITE_DIR = "site"
SITE_SOURCE = "site"


def site_dir(root: str | os.PathLike) -> Path:
    return Path(root) / SITE_DIR


def discovered_sources(base: Path, taken: list[Path], names: set[str],
                       domains: dict[str, str] | None = None) -> list[dict]:
    """Manual folders nobody declared: every `<base>/<program>/<version>/` that holds something
    and is not inside (or around) a declared local source becomes a source of its own, tagged
    with the program and version from the folder names. So adding a manual is: make the folder,
    put the PDF in. Declare the folder in rag_drg.yaml only when it needs other settings."""
    found: list[dict] = []
    if not base.is_dir():
        return found
    taken = [t.resolve() for t in taken]

    def visible_dirs(folder: Path) -> list[Path]:
        return sorted(d for d in folder.iterdir() if d.is_dir() and not d.name.startswith((".", "_")))

    for program in visible_dirs(base):
        for version in visible_dirs(program):
            here = version.resolve()
            if any(here == t or t in here.parents or here in t.parents for t in taken):
                continue
            if not any(version.iterdir()):
                continue
            name = f"{program.name.lower()}{re.sub(r'[^0-9a-z]', '', version.name.lower())}-manual"
            if name in names:
                name = f"{program.name.lower()}-{version.name.lower()}-auto"
            names.add(name)
            found.append({"name": name, "type": "local", "path": str(version), "auto": True,
                          "domain": (domains or {}).get(program.name.lower(), "ess"),
                          "software": program.name.lower(), "version": version.name})
    return found


def _is_override(p: Path) -> bool:
    return p.name.endswith(".local.yaml") or p.name.startswith("zz-")


def conf_d_files(conf_d: Path) -> list[Path]:
    """conf.d/*.yaml in merge order: shared files alphabetically, then per-machine
    overrides (`zz-*.yaml`, `*.local.yaml`, git-ignored) so they always win."""
    if not conf_d.is_dir():
        return []
    files = sorted(conf_d.glob("*.yaml"))
    return [f for f in files if not _is_override(f)] + [f for f in files if _is_override(f)]


def _deep_merge(base: Any, over: Any) -> Any:
    """Dicts merge key by key (recursively); anything else (lists, scalars) replaces."""
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _deep_merge(base.get(k), v)
        return out
    return over


def load_config(path: str | os.PathLike | None = None) -> Config:
    cfg_path = _find_config(path)
    root = cfg_path.parent
    raw = yaml.safe_load(cfg_path.read_text()) or {}
    # conf.d/*.yaml next to the main file: `sources` lists are appended, other keys merged
    # recursively. Lets each feature keep its own config file.
    # site/conf.d/*.yaml (the private companion repo) is merged the same way; per-machine overrides
    # of either directory still come last.
    extra_files = conf_d_files(root / "conf.d") + conf_d_files(site_dir(root) / "conf.d")
    for extra_file in sorted(extra_files, key=_is_override):
        part = yaml.safe_load(extra_file.read_text()) or {}
        for key, value in part.items():
            if key == "sources":
                raw["sources"] = list(raw.get("sources") or []) + list(value or [])
            else:
                raw[key] = _deep_merge(raw.get(key), value)

    def resolve(p: str | None, default: str) -> Path:
        p = os.path.expandvars(os.path.expanduser(p or default))
        q = Path(p)
        return q if q.is_absolute() else (root / q)

    cache_dir = resolve(raw.get("cache_dir"), "sources_cache")
    emb_raw = raw.get("embeddings") or {}
    embeddings = EmbeddingConfig(
        provider=str(emb_raw.get("provider", "none")),
        model=str(emb_raw.get("model", EmbeddingConfig.model)),
        base_url=emb_raw.get("base_url"),
        api_key_env=emb_raw.get("api_key_env"),
        batch_size=int(emb_raw.get("batch_size", 32)),
    )

    declared = list(raw.get("sources") or [])
    site_knowledge = site_dir(root) / "knowledge"
    if site_knowledge.is_dir() and not any(s.get("name") == SITE_SOURCE for s in declared):
        # The site's cards are curated cards that live in the private repo: same rules, own source.
        curated = next((s for s in declared if s.get("name") == "curated"), {})
        declared.append({"name": SITE_SOURCE, "type": "local", "path": str(site_knowledge),
                         "doc_type": curated.get("doc_type", "card"),
                         "doc_type_rules": curated.get("doc_type_rules")})

    # `auto_sources: sources` (the default): undeclared sources/<program>/<version>/ folders
    # are indexed too. `auto_sources: false` turns that off.
    auto = raw.get("auto_sources", "sources")
    if auto:
        declared += discovered_sources(
            resolve(str(auto), "sources"),
            [resolve(s.get("path"), s["name"]) for s in declared if s.get("type", "local") == "local"],
            {s["name"] for s in declared},
            # programs that are not electronic-structure codes: `program_domains: {chemkin: kinetics}`
            {str(k).lower(): str(v) for k, v in (raw.get("program_domains") or {}).items()})

    sources: list[SourceConfig] = []
    for s in declared:
        stype = s.get("type", "local")
        if stype == "local":
            spath = resolve(s.get("path"), s["name"])
        else:
            spath = cache_dir / s["name"]
        sources.append(
            SourceConfig(
                name=s["name"],
                type=stype,
                path=spath,
                url=s.get("url"),
                urls=_as_list(s.get("urls")),
                ref=s.get("ref"),
                sparse=_as_list(s.get("sparse")),
                include=_as_list(s.get("include")) or ["**/*"],
                exclude=_as_list(s.get("exclude")),
                domain=s.get("domain"),
                software=s.get("software"),
                version=_version_str(s.get("version")),
                doc_type=s.get("doc_type", "reference"),
                doc_type_rules=_as_list(s.get("doc_type_rules")),
                software_rules=_as_list(s.get("software_rules")),
                tags=_as_list(s.get("tags")),
                enabled=bool(s.get("enabled", True)),
                base_url=s.get("base_url"),
                crawl=bool(s.get("crawl", False)),
                allow_prefix=_as_list(s.get("allow_prefix")),
                deny=_as_list(s.get("deny")),
                rewrite=[[str(a), str(b)] for a, b in (s.get("rewrite") or [])],
                max_pages=int(s.get("max_pages", 200)),
                max_depth=None if s.get("max_depth") is None else int(s.get("max_depth")),
                delay=float(s.get("delay", 0.5)),
                download=_as_list(s.get("download")),
                manual=bool(s.get("manual", False)),
                auto=bool(s.get("auto", False)),
            )
        )

    return Config(
        root=root,
        index_path=resolve(raw.get("index_path"), "index/rag_drg.sqlite"),
        cache_dir=cache_dir,
        lessons_dir=resolve(raw.get("lessons_dir"), "knowledge/lessons"),
        embeddings=embeddings,
        sources=sources,
        chunk_size=int(raw.get("chunk_size", 1500)),
        chunk_overlap=int(raw.get("chunk_overlap", 200)),
        extra=raw,
        path=cfg_path,
    )
