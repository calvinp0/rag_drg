# Snapshots of crawled documentation

Each `<source>.tar.gz` here is a documentation site that somebody already crawled, packed into
one file. `rag-drg ingest` (and `./install.sh`) unpacks it into `sources_cache/<source>/`, so a
new install has this documentation in a second instead of crawling the site for minutes.

| Snapshot | Content | Licence |
|---|---|---|
| `rmg-docs.tar.gz` | RMG-Py documentation (reactionmechanismgenerator.github.io/RMG-Py): RMG and Arkane user guides, theory, API reference | MIT, [LICENSES/RMG-Py.txt](LICENSES/RMG-Py.txt) |
| `cantera-docs.tar.gz` | Cantera 3.2 documentation (cantera.org/3.2): user guide, science and YAML reference, Python API and examples | BSD 3-clause, [LICENSES/Cantera.txt](LICENSES/Cantera.txt) |
| `chemkin-manual.tar.gz` | Ansys Chemkin 2026 R1 Input, Theory, Getting Started and API manuals, from the pages Ansys serves without a login at ansyshelp.ansys.com | **None.** Copyright Ansys, Inc. See below |

The pages are unmodified copies; the copyright stays with their authors.

**The Chemkin snapshot is the exception to the rule below.** It is Ansys's copyrighted
documentation, copied unmodified from pages anyone can read, and hosted here for convenience
without a redistribution licence from Ansys. It is not covered by this repository's MIT licence.
If Ansys asks for it to be removed, delete the file; `rag-drg fetch --source chemkin-manual`
still fetches the manual from Ansys directly.

**This repository is public. Documentation belongs here only when its licence allows
redistribution**, together with its licence text. Vendor manuals that are merely readable on the
vendor's website (Gaussian, CFOUR) are not licensed for that: pack those with
`rag-drg snapshot --site <source>`, which writes to `site/snapshots/` in your group's private
repository, where `ingest` finds them the same way.

Making or refreshing one:

```bash
rag-drg fetch --source rmg-docs        # crawl the site again
rag-drg snapshot rmg-docs              # pack it (add --site for the private repository)
```

Packing the same pages twice gives the same file, so git only sees a change when the
documentation changed. A folder you fetched yourself is never replaced by a snapshot; a folder
that was unpacked from an older snapshot is.
