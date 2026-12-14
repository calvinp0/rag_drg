"""A local install that looks after itself: unchanged sources are skipped, new manual folders
are found, the server indexes what changed, and `rag-drg setup` connects the agents."""

import os
import stat

import rag_drg.ingest as ingest_mod
from rag_drg.config import load_config
from rag_drg.ingest import _IngestLock, ingest
from rag_drg.mcp_server import auto_ingest_interval, auto_ingest_once
from rag_drg.search import Searcher
from rag_drg.store import Store

QUIET = {"embed": False, "progress": lambda *_: None}


def _count_reads(monkeypatch):
    read: list[str] = []
    real = ingest_mod.chunks_for_source

    def counting(cfg, src):
        read.append(src.name)
        return real(cfg, src)

    monkeypatch.setattr(ingest_mod, "chunks_for_source", counting)
    return read


def test_ingest_reads_only_sources_whose_files_changed(project, monkeypatch):
    read = _count_reads(monkeypatch)
    first = ingest(project, **QUIET)
    assert set(read) == {"curated", "manual", "lessons"} and first["manual"]["added"] == 1

    read.clear()
    again = ingest(project, **QUIET)
    assert read == []                                         # nothing opened
    assert again["manual"] == {"added": 0, "updated": 0, "unchanged": 1, "removed": 0}

    (project.root / "manual" / "dft.rst").write_text("DFT\n===\n\nSet ``dft_radial_points`` for the grid.\n")
    report = ingest(project, **QUIET)
    assert read == ["manual"] and report["manual"]["added"] == 1

    read.clear()
    ingest(project, force=True, **QUIET)
    assert set(read) == {"curated", "manual", "lessons"}


def test_changed_source_settings_and_a_dropped_source_are_read_again(project, monkeypatch):
    ingest(project, **QUIET)
    read = _count_reads(monkeypatch)
    project.source("manual").version = "1.9"                  # same files, new tag
    ingest(project, **QUIET)
    assert read == ["manual"]

    read.clear()
    store = Store(project.index_path)
    store.drop_source("manual")
    store.close()
    assert ingest(project, **QUIET)["manual"]["added"] == 1   # not "no file changes, 0 chunks kept"


def test_a_folder_under_sources_becomes_a_source_without_a_config_entry(project):
    root = project.root
    (root / "sources" / "terachem" / "1.9").mkdir(parents=True)
    (root / "sources" / "terachem" / "1.9" / "guide.md").write_text("# Guide\n\nThe `dftgrid` keyword sets the grid.\n")
    (root / "sources" / "terachem" / "_notes").mkdir()        # not a version folder
    (root / "sources" / "orca" / "7").mkdir(parents=True)     # empty: nothing to index yet
    (root / "sources" / "hpc" / "zeus").mkdir(parents=True)   # inside a declared source: left to it
    (root / "sources" / "hpc" / "zeus" / "guide.md").write_text("# Zeus\n")
    cfg_file = root / "rag_drg.yaml"
    cfg_file.write_text(cfg_file.read_text() + "  - {name: hpc-guides, type: local, path: sources/hpc, domain: hpc}\n")

    cfg = load_config(cfg_file)
    found = [s for s in cfg.sources if s.name not in ("curated", "manual", "hpc-guides")]
    assert [(s.name, s.software, s.version, s.domain) for s in found] == [("terachem19-manual", "terachem", "1.9", "ess")]

    ingest(cfg, **QUIET)
    hits = Searcher(cfg).search("dftgrid keyword", software="terachem", version="1.9")
    assert hits and "dftgrid" in hits[0].chunk.text

    cfg_file.write_text("auto_sources: false\n" + cfg_file.read_text())
    assert "terachem19-manual" not in [s.name for s in load_config(cfg_file).sources]


def test_server_indexes_a_new_folder_by_itself_and_leaves_a_running_ingest_alone(project):
    ingest(project, **QUIET)
    assert auto_ingest_once(project) == []                    # nothing new

    folder = project.root / "sources" / "cfour" / "2.1"
    folder.mkdir(parents=True)
    (folder / "zmat.md").write_text("# ZMAT\n\n`FROZEN_CORE=ON` freezes the core orbitals.\n")
    busy = _IngestLock(project, wait=False)
    assert busy.acquire()
    try:
        assert auto_ingest_once(project) == []                # someone else is ingesting: don't queue up
    finally:
        busy.release()
    assert auto_ingest_once(project) == ["cfour21-manual"]    # the config is loaded again: new source
    assert Searcher(project).search("FROZEN_CORE", software="cfour")

    (folder / "zmat.md").unlink()                             # folder emptied: its chunks go as well
    assert auto_ingest_once(project) == ["cfour21-manual"]
    assert not Searcher(project).search("FROZEN_CORE", software="cfour")
    assert auto_ingest_once(project) == []


def test_auto_ingest_can_be_switched_off_or_paced(project, monkeypatch):
    monkeypatch.delenv("RAG_DRG_AUTO_INGEST", raising=False)
    assert auto_ingest_interval(project) == 300
    assert auto_ingest_interval(project, enabled=False) is None
    project.extra["auto_ingest"] = {"interval": 60}
    assert auto_ingest_interval(project) == 60
    project.extra["auto_ingest"] = False
    assert auto_ingest_interval(project) is None
    project.extra["auto_ingest"] = True
    monkeypatch.setenv("RAG_DRG_AUTO_INGEST", "0")
    assert auto_ingest_interval(project) is None


def _fake_agent(bin_dir, name, log):
    """An agent CLI that knows no MCP servers until one is added, and logs what it was told."""
    exe = bin_dir / name
    exe.write_text(f"""#!/bin/sh
echo "{name} $*" >> "{log}"
if [ "$2" = get ]; then [ -f "{bin_dir}/{name}.registered" ]; exit $?; fi
if [ "$2" = add ]; then touch "{bin_dir}/{name}.registered"; fi
""")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)


def test_setup_builds_the_index_registers_agents_once_and_copies_the_skill(project, tmp_path, monkeypatch):
    from rag_drg.tools import setup as st

    bin_dir, home, log = tmp_path / "bin", tmp_path / "home", tmp_path / "calls.log"
    bin_dir.mkdir()
    home.mkdir()
    _fake_agent(bin_dir, "claude", log)
    _fake_agent(bin_dir, "codex", log)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    (home / ".codex").mkdir()
    (home / ".codex" / "AGENTS.md").write_text("# Mine\n")
    said: list[str] = []

    def run(**kw):
        return st.setup(project, fetch=False, home=home, codex_home=home / ".codex", out=said.append, **kw)

    assert run(dry_run=True) == 0
    assert not project.index_path.exists() and not (home / ".claude").exists()
    assert not (bin_dir / "claude.registered").exists()       # a dry run changes nothing

    assert run() == 0
    assert Searcher(project).search("maxcore memory", software="orca")
    command = st.server_command()
    calls = log.read_text()
    assert f"claude mcp add --scope user rag-drg -- {command} serve" in calls
    assert f"codex mcp add rag-drg -- {command} serve" in calls
    assert (home / ".claude/skills/group-knowledge/SKILL.md").is_file()
    assert (home / ".claude/commands/lesson.md").is_file()
    agents_md = (home / ".codex/AGENTS.md").read_text()
    assert agents_md.startswith("# Mine\n") and st.SNIPPET_MARK in agents_md

    assert run() == 0                                         # again: nothing registered or appended twice
    assert log.read_text().count("mcp add") == 2
    assert (home / ".codex/AGENTS.md").read_text() == agents_md
    assert any("already has an MCP server" in line for line in said)


def test_program_domains_file_a_discovered_folder_under_another_domain(project):
    root = project.root
    (root / "sources" / "chemkin" / "2024R1").mkdir(parents=True)
    (root / "sources" / "chemkin" / "2024R1" / "input.md").write_text("# Input\n\nThe `REACTIONS` line sets the units.\n")
    cfg_file = root / "rag_drg.yaml"
    cfg_file.write_text("program_domains: {chemkin: kinetics}\n" + cfg_file.read_text())
    cfg = load_config(cfg_file)
    src = cfg.source("chemkin2024r1-manual")
    assert (src.domain, src.software, src.version) == ("kinetics", "chemkin", "2024R1")
    ingest(cfg, **QUIET)
    assert Searcher(cfg).search("REACTIONS units", domain="kinetics", software="chemkin")


def test_software_rules_tag_part_of_a_source_as_another_program(project):
    """RMG-Py documents RMG and Arkane in one repository."""
    docs = project.root / "manual"
    (docs / "users" / "arkane").mkdir(parents=True)
    (docs / "users" / "arkane" / "input.rst").write_text("Arkane input\n============\n\nUse ``hinderedRotor`` for torsions.\n")
    src = project.source("manual")
    src.domain, src.software = "kinetics", "rmg"
    src.software_rules = [{"glob": "users/arkane/**", "software": "arkane", "domain": "arc"}]
    ingest(project, **QUIET)
    searcher = Searcher(project)
    hit = searcher.search("hinderedRotor torsions", software="arkane", domain="arc")
    assert hit and hit[0].chunk.path == "users/arkane/input.rst"
    assert not searcher.search("hinderedRotor torsions", software="rmg")
    assert searcher.search("d_convergence", software="rmg", domain="kinetics")   # the rest keeps the source's tags


def test_a_snapshot_of_a_crawled_manual_is_unpacked_instead_of_crawling(project):
    from rag_drg.config import SourceConfig
    from rag_drg.snapshots import MARKER, restore_snapshot, write_snapshot

    cache = project.cache_dir / "docs"
    cache.mkdir(parents=True)
    (cache / "page_1.html").write_text("<html><body><h1>PLOG</h1><p>PLOG gives pressure-dependent rates.</p></body></html>")
    (cache / "_urls.json").write_text('{"page_1.html": "https://example.org/plog.html"}')
    src = SourceConfig(name="docs", type="url", path=cache, urls=["https://example.org/"], software="chemkin",
                       domain="kinetics", manual=True)
    project.sources.append(src)

    archive = write_snapshot(project, src, project.root / "snapshots")
    first = archive.read_bytes()
    assert write_snapshot(project, src, project.root / "snapshots").read_bytes() == first   # same pages, same file

    assert not restore_snapshot(project, src, lambda *_: None)      # fetched here: left alone
    import shutil
    shutil.rmtree(cache)                                             # another machine: nothing fetched
    report = ingest(project, **QUIET)
    assert report["docs"]["added"] >= 1 and (cache / MARKER).is_file()
    hit = Searcher(project).search("PLOG pressure-dependent", software="chemkin")
    assert hit and hit[0].chunk.url == "https://example.org/plog.html"

    (cache / "page_1.html").write_text("<html><body><h1>PLOG</h1><p>old page</p></body></html>")
    assert not restore_snapshot(project, src, lambda *_: None)      # same snapshot: not unpacked again
    (project.root / "snapshots" / "docs.tar.gz").unlink()
    (cache / "page_1.html").write_text("<html><body><h1>TROE</h1><p>TROE falloff parameters.</p></body></html>")
    write_snapshot(project, src, project.root / "site" / "snapshots")   # a newer one, in the private repo
    (cache / "page_1.html").write_text("stale")
    assert restore_snapshot(project, src, lambda *_: None)          # came from a snapshot: replaced
    assert "TROE" in (cache / "page_1.html").read_text()
