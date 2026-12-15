# Local documentation sources

Licensed manuals, saved web pages, books and exported cluster guides go here. Everything
except `_meta.yaml` files is git-ignored. A running server indexes new and changed files by
itself within 5 minutes; `rag-drg ingest` does it at once. Sources whose files did not change
are not read again.

**A new program or version needs only a folder:** `sources/<program>/<version>/` (for example
`sources/terachem/1.9/`) is indexed with those two names as its `software` and `version`,
without an entry in `rag_drg.yaml`. Delete the folder and its entries leave the index. The
folder is filed as an electronic-structure manual (domain `ess`) unless `program_domains` in
`rag_drg.yaml` names another domain for the program, as it does for `chemkin`, `mess`, `rmg` and `cantera`. Add an
entry in `rag_drg.yaml` only when the folder needs other settings (a download, a different
`doc_type`, several versions).

| Folder | Content |
|---|---|
| `orca/5/` | ORCA 5 manual (PDF) |
| `orca/6/` | ORCA 6 manual: **HTML pages** (saved or mirrored), and/or PDFs |
| `gaussian/09/`, `gaussian/16/` | Gaussian keyword pages (HTML) and/or PDFs, per version |
| `gaussian/book/` | Gaussian books (theory + worked examples), tagged for both 09 and 16 |
| `qchem/6.1/` | Q-Chem 6.1 manual (PDF or HTML) |
| `molpro/2024/`, `molpro/2026/` | Molpro manuals (PDF or HTML) |
| `terachem/1.9/` | TeraChem 1.9 user guide (PDF; put it there yourself) |
| `chemkin/<version>/` | Chemkin manuals as PDFs, if you have them (the public Ansys pages are crawled, see below). Filed under the `kinetics` domain |
| `hpc/<cluster>/` | Cluster user guides (HTML, PDF, Markdown) |

Any folder can mix PDFs, `.html` pages and Markdown. Sub-folders are fine.

## Get every public manual with one command

```bash
rag-drg fetch --manuals      # then: rag-drg ingest
```

fetches everything the vendors publish openly into the folders here (or `sources_cache/`):

| Source | What | How |
|---|---|---|
| `orca5-manual` | ORCA 5.0.4 manual PDF (about 33 MB) | download from kofo.mpg.de |
| `orca6-manual` | ORCA 6.1 manual PDF (about 78 MB) | download from faccts.de (the PDF link on the manual's front page) |
| `qchem61-manual` | Q-Chem 6.1 manual PDF (about 5 MB) | download from manual.q-chem.com |
| `gaussian09-manual` | Gaussian 09 User's Reference pages (`g09ur/`) | download from gaussian.com |
| `gaussian-keywords` | Gaussian 16 keyword pages | crawl of gaussian.com (several minutes; the site is slow) |
| `molpro2026-manual` | Molpro online manual as one PDF (about 18 MB) | crawled and printed with Chrome/Chromium (about 2 minutes) |
| `cfour-manual` | CFOUR online manual (v2.1), page by page | crawl of the wiki's print view at cfour.uni-mainz.de (several minutes) |
| `rmg-docs` | RMG-Py documentation: RMG and Arkane user guides, theory, API reference (about 200 pages) | crawl of reactionmechanismgenerator.github.io/RMG-Py (about 2 minutes) |
| `cantera-docs` | Cantera 3.2 documentation: user guide, science and YAML reference, Python API and examples (about 140 pages) | crawl of cantera.org/3.2 (about 3 minutes) |
| `mess-manual` | MESS (Master Equation System Solver) manual PDF, dated April 2016, and four example inputs | download from the Auto-Mech/MESS repository on GitHub (seconds) |
| `chemkin-manual` | Ansys Chemkin 2026 R1: Input, Theory, Getting Started and API manuals (about 800 pages) | crawl of the public pages of ansyshelp.ansys.com (about 10 minutes) |

Crawls that somebody already did are not repeated: a packed copy in `snapshots/` (RMG, Cantera, Chemkin)
or in `site/snapshots/` (your group's private repository: vendor manuals such as Gaussian and
CFOUR) is unpacked by `rag-drg ingest` in seconds; see
[snapshots/README.md](../snapshots/README.md). Without one,
each person fetches their own copy from the vendor; the files stay git-ignored and are never
committed. Whatever is already there is kept: delete a file, or run
`rag-drg fetch --source <name>`, to refresh it. Nothing here runs during a plain `rag-drg fetch`
or the nightly `ingest --fetch`.

In `rag_drg.yaml` these are `download:` entries on a local source (a URL, a `{page, link}` pair,
or `{build: dokuwiki-pdf, ...}`) and `manual: true` on a crawled source.

Not covered:
* **Molpro 2024 / 2025.** Molpro publishes only the manual for its current release, and the build
  stops if that release is not the one the source is labelled for. Older releases need a copy
  made at the time (or from archive.org snapshots).
* **Books** and anything behind a login.

## Manuals that are many HTML pages (ORCA 6, Gaussian keywords, Molpro)

Pick whichever is easiest; all three give one search entry per page section, titled with the
page title and headings, and linked back to the original URL.

**1. Let rag-drg crawl them.** `gaussian-keywords` is part of `rag-drg fetch --manuals` (above).
Page-by-page crawls of the other manuals are also set up in `rag_drg.yaml` (`orca6-manual-web`,
`qchem61-manual-web`, `molpro-manual-web`) as alternatives to the PDFs; they are disabled by
default, and enabling one next to the PDF of the same manual indexes it twice. To use one:

```bash
rag-drg fetch --source orca6-manual-web     # crawls only pages under the manual's URL
rag-drg ingest --source orca6-manual-web
```

Set `enabled: true` once it works, so the nightly refresh keeps it current. Check the start
URL first; it is the one thing to update when a new version comes out.

**2. Mirror the site with wget** into the version folder (the folder layout records each
page's URL, which rag-drg rebuilds for citations):

```bash
cd sources/orca/6
wget --recursive --level=inf --no-parent --adjust-extension --wait=1 \
     --reject-regex '/(_static|_images|_sources|_downloads)/|genindex|search\.html' \
     https://www.faccts.de/docs/orca/6.0/manual/      # use the current manual URL
```

**Gaussian 09 keyword pages** ship as individual `.htm` files: copy them as they are into
`sources/gaussian/09/` (sub-folders fine). Each page becomes its own entry; old
Windows-1252 pages are decoded correctly.

**Molpro as one PDF:** `rag-drg fetch --manuals` does this for the Molpro source. For another
folder or another DokuWiki site, `python scripts/molpro_manual_pdf.py --out <file>.pdf [--start URL]`
crawls from the table of contents (in TOC order) and prints it with Chrome/Chromium.

**3. Save pages from the browser** ("Save page as", *Webpage, Complete* or *HTML only*) into
the folder. The `<page>_files/` asset folders the browser creates are ignored, and the
`saved from url=` note the browser writes lets rag-drg link each page back to its URL.

The indexer handles web-manual clutter for you:

* Only the page's main content is kept. Sidebars, the table of contents repeated on every page,
  headers, footers, "previous/next" links and permalink markers are dropped.
* Sphinx build artefacts (`_static/`, `_sources/`, `genindex.html`, `search.html`) are skipped.
* The same page saved twice (browser copy and wget copy, or two folders) is indexed once,
  preferring the copy whose URL is known.
* Each section is labelled `reference` (keywords, input, options, examples) or `theory`
  (method background), the same as for PDFs.

## PDFs

Keep one PDF per manual and version; no manual splitting is needed. The indexer follows the
PDF's bookmarks, giving entries like
`orca_manual_5_0_4 > Geometry Optimization > Transition States (pp. 312-314)`, each labelled
`reference` or `theory`. PDFs without bookmarks are indexed page by page.

## Books and other files that need their own metadata: `_meta.yaml`

A `_meta.yaml` in a folder applies to every file in it and in its sub-folders. A
`<file>.meta.yaml` next to one file applies to that file only. Keys: `title`, `version` (a
string or a list), `doc_type`, `tags`, `software`, `domain`. Example (`gaussian/book/_meta.yaml`):

```yaml
title: "Exploring Chemistry with Electronic Structure Methods (Foresman & Frisch)"
version: ["09", "16"]      # matches searches filtered to either version
tags: [book, tutorial]
```

For a PDF, the `title` replaces the file name in search results.

## Scanned or unreadable PDFs (OCR)

Older books are often scanned images, or have text that extracts as garbage. Check first:

```bash
rag-drg check-pdf sources/gaussian/book/
#   pages: 540, without text: 523, garbled: 0, bookmarks: 0
#   verdict: scanned - no usable text: run `ocrmypdf --skip-text in.pdf out.pdf` ...
```

Verdicts: `ok` (ingest as is), `partial` (some image-only pages), `scanned` (needs OCR),
`garbled` (text layer exists but is unreadable, e.g. broken font encoding). Ingest also warns
about PDFs that look like this.

Fix with [OCRmyPDF](https://ocrmypdf.readthedocs.io) on your own machine
(`apt install ocrmypdf`, `brew install ocrmypdf` or `conda install -c conda-forge ocrmypdf`):

```bash
ocrmypdf --skip-text --deskew --rotate-pages -l eng book.pdf book_ocr.pdf   # scanned / partial
ocrmypdf --force-ocr -l eng book.pdf book_ocr.pdf                           # garbled
```

Put only the OCR'd file in `sources/` (move the original elsewhere, or both get indexed).
OCR text is good for prose and route/keyword lines. Equations come out poorly, which is
acceptable for search but means agents should not quote formulas from OCR'd pages. OCRmyPDF
keeps the existing bookmarks; a book without bookmarks is indexed page by page.
