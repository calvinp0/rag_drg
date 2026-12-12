---
title: 'Q-Chem 6.1 pes_scan: set SYM_IGNORE true, or a torsion scan of a symmetric
  molecule fails'
domain: ess
software: qchem
version: '6.1'
doc_type: lesson
status: unreviewed
tags:
- pes_scan
- symmetry
- SYM_IGNORE
- torsion scan
- rotor
- constraint
author: calvinp0
date: '2026-12-11'
---

# Q-Chem 6.1 pes_scan: set SYM_IGNORE true, or a torsion scan of a symmetric molecule fails

## Mistake

Ran JOBTYPE pes_scan (tors -180 180 30) on Cs methanol with symmetry on. The dihedral stayed at -180 for the -150 target ('Value -180.000 Constraint -150.000') until MAXIMUM OPTIMIZATION CYCLES REACHED; with a planar cis start, the point labelled -180 converged at 0 deg.

## Correct approach

Add `SYM_IGNORE true` to $rem for pes_scan. Same input then gave all 13 points with each constraint met exactly, -180/180 energies equal to 4e-6 Eh, a symmetric 3-fold methyl barrier of 1.36 kcal/mol. Check the 'Constraints and their Current Values' Value vs Constraint columns before trusting a scan point.

## Evidence / source

Zeus probes 2026-12-11, ~/runs/ARC/qchem_probe2_20261211/scan_sym.out vs scan_nosym.out (b3lyp/def2-svp).
