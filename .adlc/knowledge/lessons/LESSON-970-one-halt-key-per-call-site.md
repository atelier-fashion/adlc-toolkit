---
id: LESSON-970
title: "A halt key derived from a shared helper's arguments collides when the helper is called twice: give each call its own key, and pin uniqueness per call, not the expression"
component: "workflows/sprint"
domain: "adlc"
stack: ["javascript"]
concerns: ["human-in-the-loop", "resumability", "correctness"]
tags: ["resume", "answers", "halt", "halt-token", "spec-revalidation", "journal-replay", "gate", "source-check", "bug-336"]
req: BUG-336
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "BUG-336, PR #461 (squash 17afc3b): gate() in workflows/adlc-sprint.workflow.js named its halt `${spec.target}-validation`, and REQ-740 BR-6 called it a second time with target 'spec', so both Phase-1 gates blocked with and read spec-validation. workflows/tests/helpers.test.js 'BUG-336: the re-validation gate halts as spec-revalidation, and its answer leaves the first gate byte-identical' failed on 885a200 (actual ['blocked', 'spec-validation'], expected ['blocked', 'spec-revalidation']) and passes with spec.halt = 'spec-revalidation'. BUG-331's source check pinned the expression `${spec.target}-validation`, so it stayed green."
confidence: high
enforcement: "test:workflows/tests/helpers.test.js"
generalizes: [LESSON-959]
supersedes: []
---

## What Happened

BUG-331 keyed resume answers by halt, one key per gate, with the key computed inside the
shared `gate()` helper from its target. REQ-740 then called `gate()` a second time for the
same target, after the adversary's fix pass. Both calls raised and read `spec-validation`,
so an answer to the second halt also reached the first gate's prompts. They missed the
journal and re-ran on the changed spec. The source check passed because it pinned the
expression that built the key, which was still correct for each call.

## Lesson

- **A key is per call site, not per function.** When a helper derives a halt (or any
  cache, journal or answer key) from its arguments, two calls with the same arguments share
  it. Let the caller name the key, with the derived name only as a default, and have every
  extra call pass its own.
- **Pin the census of calls, not the formula.** A source test that checks how the key is
  built stays green when a new call reuses it. Collect the key each call site would use and
  assert that they are distinct, and that each one is in the answerable vocabulary
  (`ANSWER_TOKENS`).
- **Follow a new key to every reader of the old vocabulary**: the operator's docs, and the
  normalisers that map reasons onto a closed enum (`run_outcome.py` would have filed
  `spec-revalidation` as `other`).

## Why It Matters

Under a positional replay journal, an answer that reaches the wrong site's prompt silently
re-runs that site and everything after it, guided by the wrong answer. Nothing fails: the
run just does extra, misdirected work.

## Applies When

- Calling an existing halt-raising helper (`gate()`, a validate loop, a review pass) a second
  time in the same REQ, in the `/sprint` workflow engine or any journal-resumed orchestrator.
- Writing a source check for a key, token or label that a helper derives from its arguments.
