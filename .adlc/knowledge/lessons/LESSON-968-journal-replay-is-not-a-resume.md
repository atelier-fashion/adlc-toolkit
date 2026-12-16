---
id: LESSON-968
title: "A journal replay is not a resume: a hold with no answer site is cleared by a fresh run, so the engine must read the recorded stage before any step it must not repeat"
component: "workflows/sprint"
domain: "adlc"
stack: ["javascript"]
concerns: ["resumability", "unattended", "correctness"]
tags: ["resume", "journal-replay", "specattack-stage", "adversary-findings", "halt", "state-machine", "workflow-engine", "bug-333"]
req: BUG-333
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "BUG-333 (ffe477a, #456): attackSpec in workflows/adlc-sprint.workflow.js dispatched the config leaf and the adversary unconditionally and relied on the journal for 'never twice'. workflows/tests/helpers.test.js 'BUG-333: a re-run after an adversary-findings hold goes on from the recorded stage, not from the adversary' failed on 9e7e708 (the re-run dispatched phase1-adversary-config, phase1-adversary and phase1-adversary-record instead of phase1-adversary-stage and phase1-adversary-fix) and passes after the stage leaf and attackResume landed."
confidence: high
enforcement: "test:workflows/tests/helpers.test.js"
generalizes: [LESSON-959]
supersedes: []
---

## What Happened

REQ-740's workflow spec attack claimed that the adversary is never dispatched twice. The
claim rested on the positional journal: on a `resumeFromRunId` resume, every leaf before the
halt replays from cache. An `adversary-findings` hold has no answer site, so the operator
clears it by repairing the state and running the REQ again. That fresh run has no journal for
the held steps. The engine has no filesystem and never read the `specAttack` record, so it
attacked the spec again, and `spec_attack.py propose` refused the out-of-order transition. The
REQ was held at the same place on every run. The solo engine reads the stage first and did not
have this bug.

## Lesson

- **List how each hold is cleared.** An answer resumes through the journal. A repair-and-re-run
  starts fresh. "Replays from the journal" protects only the first kind.
- **Have a leaf read the recorded state before any step that must not run twice**, and branch on
  the state, not on the run, as the solo engine's resume table does. Hold the run when the
  reading is missing or malformed. Never read that as "first run" (LESSON-906).
- **Keep the reading leaf's prompt static** (paths only, no answers). A journal resume then
  replays the first run's reading, and the replay stays exact. On a first run, the only change
  is the one added leaf.
- **Test the re-run with the whole engine.** Hold the REQ, then start a fresh run whose stage
  leaf reports the record. Have a scripted leaf that must not repeat throw if it is dispatched.

## Why It Matters

A state machine that refuses out-of-order steps turns a repeated step into a permanent hold.
No retry gets the run out, and the documented recovery ("repair, then run it again") is
exactly the path that fails.

## Applies When

- Adding a halt, especially one with no answer site, to the `/sprint` workflow engine, or to
  any orchestrator whose resume is a positional replay cache.
- A workflow step drives a tool that keeps its own stage (`spec_attack.py`, a state file), while
  a solo engine resumes the same step from that stage.
