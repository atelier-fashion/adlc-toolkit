---
id: LESSON-988
title: "test_baseline.py gate reads pipeline-state.json at start and writes the whole file back at the end: anything recorded while it runs is lost"
component: "adlc/tools/adlc/test-baseline"
domain: "adlc"
stack: ["python", "json"]
concerns: ["data-loss", "concurrency"]
tags: ["test-baseline", "full-suite-gate", "pipeline-state", "lost-update", "read-modify-write", "phase-5"]
req: REQ-751
created: 2026-12-18
updated: 2026-12-18
kind: process
evidence: "tools/adlc/test_baseline.py:1001 (cmd_gate loads --state before the run) and tools/adlc/test_baseline.py:1021 (writes that snapshot back with testsGate after the hours-long diff); REQ-751's runner stopped its gate rather than lose the Phase-5 end, R3 and base-check records written during the run (pipeline-state notes)"
confidence: low
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-751's Phase-5 runner started `test_baseline.py gate --state <pipeline-state.json>`.
The gate runs every suite on both the merge base and the branch, which takes hours. While
it ran, the runner recorded the Phase-5 end, the review round and a base check in the same
state file. `cmd_gate` had already loaded the file with `json.load` at the start. At the
end it appends its `testsGate` attempt to that in-memory copy and writes the whole object
back. Everything written in between would have been overwritten. The runner stopped the
gate before it wrote, and it gathered full-suite evidence by running each suite directly.

## Lesson

Do not write to `pipeline-state.json` while `test_baseline.py gate` holds it. Either
finish every other state write before starting the gate, or wait for its verdict before
recording anything else. A gate that must run alongside other work should get its own
state file, with its `testsGate` record merged into the real one afterwards. The fix in
the tool is to re-read the file just before writing and merge `testsGate` into that,
under the same lock the other state writers use.

## Why It Matters

The loss is silent. The gate exits with a verdict, and the state file looks well formed.
Records written in the meantime, such as review findings, base checks, blockers or phase
history, disappear, and `/status`, `/wrapup` and the run-outcome line then report a run
that never happened.

## Applies When

Running the Phase-5 full-suite gate, or any long command that takes `--state` and writes
it back, while the same run or an orchestrator may record state in parallel. It also
applies when writing a new tool that updates `pipeline-state.json` after long work.
