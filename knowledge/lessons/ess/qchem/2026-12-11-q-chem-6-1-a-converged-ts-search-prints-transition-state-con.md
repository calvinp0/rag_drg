---
title: 'Q-Chem 6.1: a converged TS search prints TRANSITION STATE CONVERGED, not OPTIMIZATION
  CONVERGED'
domain: ess
software: qchem
version: '6.1'
doc_type: lesson
status: unreviewed
tags:
- libopt3
- transition state
- convergence marker
- pes_scan
- max cycles
- troubleshooting
author: calvinp0
date: '2026-12-11'
---

# Q-Chem 6.1: a converged TS search prints TRANSITION STATE CONVERGED, not OPTIMIZATION CONVERGED

## Mistake

Assumed (curated card chunk 291) that JOBTYPE ts prints the same `**  OPTIMIZATION CONVERGED  **` block as JOBTYPE opt, so a TS output without that block was treated as converged/exempt.

## Correct approach

LIBOPT3 TS success prints 'Found a transition state' (after Hessian verification) and `**  TRANSITION STATE CONVERGED  **`; opt success prints `**  OPTIMIZATION CONVERGED  **`. A LIBOPT3 opt or TS hitting its cycle limit prints 'Maximum number of iterations reached during minimization algorithm.' and 'Q-Chem error occurred in module libopt3/qchem/opt3_main.C ... Optimization reached max iterations and did not reach convergence criteria.', with no 'Thank you very much for using Q-Chem' and a nonzero exit. Both $rem GEOM_OPT_MAX_CYCLES and $geom_opt MAXITER set the limit. JOBTYPE pes_scan does NOT use LIBOPT3: each point prints `**  OPTIMIZATION CONVERGED  **` then 'PES scan, value: <deg> energy: <Eh>'; failure prints `**  MAXIMUM OPTIMIZATION CYCLES REACHED  **` / 'Q-Chem fatal error occurred in module 0 ... Maximum optimization cycles reached'.

## Evidence / source

Probe job on Zeus 2026-12-11 (b3lyp/def2-svp, CH4+OH TS, methanol opt), outputs in ~/runs/ARC/qchem_probe_20261211.
