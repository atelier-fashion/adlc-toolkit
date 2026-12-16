---
id: BUG-333
title: "Under /sprint --workflow, a REQ re-run after an adversary-findings hold restarts the spec attack from the top instead of the recorded stage, so it cannot leave Phase 1"
status: open
severity: high
created: 2026-12-16
updated: 2026-12-16
component: "workflows/sprint"
domain: "sprint"
stack: ["javascript"]
concerns: ["resume", "unattended", "correctness"]
tags: [workflow-engine, adversary, spec-attack, resume, specattack-stage, phase-1, adversary-findings, halt]
introduced_by: [REQ-740]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

`attackSpec` in `workflows/adlc-sprint.workflow.js` (line 3463 at `a4220b2`) runs the
REQ-740 spec attack as a fixed sequence of leaves. The sequence is config, adversary,
record, plan, propose, arbiter, settle, fix, answer, the second gate, and done. Every
call starts at the top: it never reads the `specAttack.stage` that `spec_attack.py`
records in `pipeline-state.json`.

A step that does not complete holds the REQ as `adversary-findings`, and the
documented way out is to repair what the hold names and run the REQ again. That re-run
dispatches the adversary again and records a new reply over a state already past
`judged`. `spec_attack.py propose` then refuses the out-of-order transition (exit 2).
The REQ is held again at the same place, and no re-run gets it out of Phase 1.

The solo `/proceed` path resumes from the recorded stage (`proceed/phases-adversary.md`,
"resume table"). Only the workflow engine lacks this.

## Reproduction Steps

1. Run `/sprint --workflow REQ-xxx` on a full-lane REQ whose spec attack reaches
   `judged`, and have a later leaf (settle, fix or done) report anything but `ok`. The
   REQ returns `{state: 'blocked', reason: 'adversary-findings'}`.
2. Repair what the hold's `detail` names, then run the REQ again, as `sprint/SKILL.md`
   step 4 says for this hold.

## Expected Behavior

The re-run reads `specAttack.stage` and continues from the step after it, as the solo
engine's resume table does. The adversary is never dispatched twice for one attack.

## Actual Behavior

The re-run dispatches the adversary again and runs record and propose against a state
already at `judged` or later. `propose` exits 2, and the REQ is held again as
`adversary-findings`.

## Environment

- Platform: `/sprint --workflow` (Dynamic Workflows engine)
- Version: adlc-toolkit `main` at `a4220b2`

## Evidence

Found in the REQ-744 BR-10 pilot (2026-12-16), a review of REQ-740's diff
`f626aac^1..f626aac`. The old panel's reflector and correctness-reviewer raised it as
F1 (`workflows/adlc-sprint.workflow.js:3311` at `f626aac`). The arbiter upheld it.
Results: branch `claude/req-744-pilot-old`,
`.adlc/specs/REQ-744-phase-5-diff-digest-and-single-owner-panel/pilot/old-panel.json`.
Re-checked by reading `attackSpec` at `a4220b2`: no read of `specAttack.stage` before
the adversary leaf. `git blame` attributes the function to `f626aac` (REQ-740).

## Root Cause

(filled during investigation)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
