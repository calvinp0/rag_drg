"""``rag-drg snapshot``: pack crawled manuals so other people don't have to crawl them."""

from __future__ import annotations

import sys

from ..config import site_dir
from ..snapshots import SNAPSHOT_DIR, find_snapshot, write_snapshot


def register_cli(subparsers):
    p = subparsers.add_parser(
        "snapshot", help="pack a crawled manual into snapshots/<source>.tar.gz; `ingest` unpacks it for everyone else")
    p.add_argument("source", nargs="*", help="fetched sources to pack (none: list the snapshots there are)")
    p.add_argument("--site", action="store_true",
                   help="write to site/snapshots/ (the group's private repository) instead of snapshots/. "
                        "Use this for anything that is not licensed for redistribution.")
    return {"snapshot": _cli}


def _cli(args, cfg) -> int:
    out = lambda m: print(m, file=sys.stderr)  # noqa: E731
    if not args.source:
        for src in cfg.sources:
            archive = find_snapshot(cfg, src)
            if archive is not None:
                out(f"{src.name}: {archive.relative_to(cfg.root)} ({archive.stat().st_size / 1e6:.1f} MB)")
        return 0
    folder = (site_dir(cfg.root) if args.site else cfg.root) / SNAPSHOT_DIR
    if args.site and not site_dir(cfg.root).is_dir():
        out("snapshot: there is no site/ clone here (see docs/site.md)")
        return 1
    status = 0
    for name in args.source:
        try:
            archive = write_snapshot(cfg, cfg.source(name), folder)
            out(f"{name}: wrote {archive.relative_to(cfg.root)} ({archive.stat().st_size / 1e6:.1f} MB)")
        except (KeyError, ValueError) as e:
            out(f"snapshot: {e}")
            status = 1
    if not args.site:
        out("snapshots/ is in the public repository: commit only documentation whose licence allows "
            "redistribution, and add its licence text to snapshots/LICENSES/.")
    return status
