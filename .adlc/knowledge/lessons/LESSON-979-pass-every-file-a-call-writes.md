---
id: LESSON-979
title: "A call that writes two copies of one record must be handed both paths: deriving one from the other breaks when the first is gone or a runner binds the other"
component: "adlc/tools/adlc"
domain: "adlc"
stack: ["python", "markdown"]
concerns: ["observability", "structural-enforcement"]
tags: ["pipeline-state", "state-copy", "fence-placeholder", "exec-engine", "teardown"]
req: REQ-748
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "REQ-748 Phase-5 findings on tools/adlc/phase_cmd.py (R5 after teardown, exec state binding), fixed and re-verified in a6a612e"
confidence: high
enforcement: test:tools/lint-skills/tests/test_phase_boundary_text.py
generalizes: []
supersedes: []
---

## What Happened

REQ-748 batched each `/proceed` boundary's records into one `adlc phase` call. A run has
two state copies: the run's own `pipeline-state.json` in the worktree (the gate fields) and
the primary-path copy (the run-outcome and lessons records). The first version took only
the worktree copy and derived the primary-path copy from its `repos` block. The Phase-5
panel found two ways that broke:
- Step 8b removes the worktree before R5 writes the `merged` line, so the derivation read
  a deleted file and the line was lost.
- Under `--exec`, the fence runner binds the `state` placeholder to the parent copy, so
  the call would have run its gate check against a file with no gate fields.

The fix makes every fence name both copies: `--state "<run-state>"` and
`--outcome-state "<state>"`. That gives the exec runner one placeholder per copy, and
`terminal` reads only the copy that survives teardown.

## Lesson

When one command writes records that live in two files, take each file as its own
argument, bound through its own placeholder. Don't derive the second path from the
first's contents. Then check every moment the call runs against what exists at that
moment: before the file is created (an early call), after teardown, and under each
engine's runner binding.

## Why It Matters

A derived path works on the fixture, where both files always exist, and fails silently in
the run. Telemetry never halts, so a lost run-outcome line or a gate written to the wrong
copy shows up only later, as a missing line or a resume that stops on STOP.

## Applies When

You move several fence writes behind one CLI call, or add a command whose records target
more than one state copy (worktree vs primary path, working copy vs parent repository),
especially when an exec runner binds its placeholders or a teardown step runs before it.
