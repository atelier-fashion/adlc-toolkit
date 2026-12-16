---
id: LESSON-966
title: "Text added to a /proceed companion is exec prompt text: a terminal token on a new line is refused by the prompt scan, so run exec_prompt.scan on every companion edit before the exec suites"
component: "adlc/proceed/telemetry"
domain: "adlc"
stack: ["markdown", "python"]
concerns: ["reliability", "verification", "unattended"]
tags: ["exec-engine", "exec-prompt", "prompt-scan", "pipeline-allow", "companion", "phases-telemetry", "terminal-token", "pr-ready"]
req: REQ-742
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "REQ-742 (merged as a4220b2), TASK-380. A sentence added to proceed/phases-telemetry.md R5 read 'so a `pr-ready` or `blocked` line has them too'. tools/adlc/tests/test_bug289_early_harness_stamp.py then failed with exec_prompt.PromptRefused: prompt refused: 'pr-ready' at line 779, and a 64-file run of the exec test files showed several hundred failures, while the same files on main failed only their known ones. Rewording the line to 'a line written before Phase 8' made test_bug289 pass (2 passed) and the exec subset match main except one finding of its own (the adapter contract table)."
confidence: high
enforcement: "test:tools/adlc/tests/test_bug289_early_harness_stamp.py"
generalizes: []
supersedes: []
---

## What Happened

REQ-742 added one sentence to the R5 paragraph of `proceed/phases-telemetry.md`, naming the
`pr-ready` terminal in passing. The exec engine builds each session's prompt from the
`/proceed` text, and `exec_prompt.scan` refuses any line holding a guarded token (`pr-ready`,
`/wrapup` and others) unless that whole line matches an allowlisted pattern
(`PIPELINE_ALLOW`), so a model under exec never reads a terminal claim it could echo. The
new line matched no pattern. Every exec test that builds a prompt raised `PromptRefused`, and
the failures only surfaced in a long exec-suite run, not in `tools/lint-skills` or the
delegate tests that covered the change.

## Lesson

- A `proceed/*.md` companion is prompt text for the exec engine, not only documentation. Treat
  a prose edit there like a code edit to the prompt.
- After editing any companion, run the scan on it before anything slower:
  `python3 -c "import sys; sys.path.insert(0,'tools/adlc'); import exec_prompt as ep; print(ep.scan(open('<file>').read()))"`,
  and compare its hits with the same file on `main`. A new hit is a refused prompt.
- Fix a new hit by rewording the line so it names no guarded token (say "a line written
  before Phase 8", not the terminal's name). Do not widen `PIPELINE_ALLOW` to fit prose.
- When an exec suite shows a wall of failures after a docs-only change, suspect the prompt
  scan first and run one exec test (`test_bug289_early_harness_stamp.py`) to read the
  `PromptRefused` line.

## Why It Matters

The refusal stops every exec launch whose prompt carries the companion, so one descriptive
sentence can break the unattended engine for every REQ. Found late it costs a full exec-suite
run (tens of minutes here) to locate; found at the edit it costs one scan.

## Applies When

Editing `proceed/SKILL.md` or any `proceed/phase*.md` companion, above all a sentence that
names a terminal (`merged`, `pr-ready`, `blocked`, `failed`), a skill the exec prompt guards
(`/wrapup`), or a halt token; reviewing such an edit; or reading a mass of exec-test failures
after a change that touched only markdown.
