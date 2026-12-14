"""Snapshots: a crawled manual packed into one file, so nobody else has to crawl it.

Crawling a documentation site takes minutes (the Chemkin manual: 800 pages, 11 minutes). One
person crawls, `rag-drg snapshot <source>` packs the pages into `snapshots/<source>.tar.gz`, and
everyone else gets them unpacked by `rag-drg ingest` in a second.

Where a snapshot lives decides who gets it:
  * `snapshots/`       in this repository, which is public: documentation whose licence allows
                       redistribution (RMG-Py: MIT, Cantera: BSD), with the licence text. Exceptions
                       are the repository owner's decision and are named in snapshots/README.md.
  * `site/snapshots/`  in the group's private repository: vendor manuals the vendor shows on its
                       website but does not license for redistribution (Gaussian, Chemkin, CFOUR).
"""

from __future__ import annotations

import hashlib
import shutil
import tarfile
from pathlib import Path
from typing import Callable

from .config import Config, SourceConfig, site_dir

SNAPSHOT_DIR = "snapshots"
MARKER = ".snapshot"   # in an unpacked folder: the hash of the archive it came from


def snapshot_dirs(cfg: Config) -> list[Path]:
    """Private first: a group's own snapshot of a source wins over the public one."""
    return [site_dir(cfg.root) / SNAPSHOT_DIR, cfg.root / SNAPSHOT_DIR]


def find_snapshot(cfg: Config, src: SourceConfig) -> Path | None:
    for folder in snapshot_dirs(cfg):
        archive = folder / f"{src.name}.tar.gz"
        if archive.is_file():
            return archive
    return None


def _digest(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def restore_snapshot(cfg: Config, src: SourceConfig, progress: Callable[[str], None] = print) -> bool:
    """Unpack the snapshot of a fetched source into its cache folder, if there is one and it is
    needed. A folder somebody fetched themselves is kept. A folder that came from an older
    snapshot is replaced. Returns True when pages were unpacked."""
    if src.type == "local" or src.path is None:
        return False
    archive = find_snapshot(cfg, src)
    if archive is None:
        return False
    marker = src.path / MARKER
    has_pages = src.path.is_dir() and any(p.name != MARKER for p in src.path.iterdir())
    if has_pages and not marker.is_file():
        return False                      # fetched here: the user's own copy
    digest = _digest(archive)
    if has_pages and marker.read_text().strip() == digest:
        return False                      # already unpacked from this snapshot
    if not hasattr(tarfile, "data_filter"):  # Python < 3.10.12 / 3.11.4
        progress(f"[{src.name}] this Python cannot unpack {archive.name} safely; run `rag-drg fetch --source {src.name}`")
        return False
    if src.path.exists():
        shutil.rmtree(src.path)
    src.path.mkdir(parents=True)
    with tarfile.open(archive) as tar:
        # "data" refuses absolute paths, `..`, links out of the folder and device files
        tar.extractall(src.path, filter="data")
    marker.write_text(digest + "\n")
    progress(f"[{src.name}] unpacked {archive.relative_to(cfg.root)} (no crawl needed)")
    return True


def write_snapshot(cfg: Config, src: SourceConfig, folder: Path) -> Path:
    """Pack a fetched source's cache folder into <folder>/<name>.tar.gz. The archive depends on
    the pages only (sorted, no timestamps or owners), so packing the same pages twice gives the
    same file and git sees no change."""
    import gzip

    if src.type == "local" or src.path is None:
        raise ValueError(f"'{src.name}' is a local folder, not a fetched source")
    files = sorted(p for p in src.path.rglob("*") if p.is_file() and p.name != MARKER and ".git" not in p.parts) \
        if src.path.is_dir() else []
    if not files:
        raise ValueError(f"'{src.name}' has not been fetched (run `rag-drg fetch --source {src.name}`)")
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / f"{src.name}.tar.gz"
    with open(archive, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:
        for path in files:
            info = tarfile.TarInfo(path.relative_to(src.path).as_posix())
            info.size = path.stat().st_size
            info.mode = 0o644
            with open(path, "rb") as fh:
                tar.addfile(info, fh)
    return archive
