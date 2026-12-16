---
id: BUG-336
title: "The workflow engine's second Phase-1 gate, after the adversary's fix pass, raises the same `spec-validation` halt as the first, so an answer to it also re-runs the first gate"
status: open
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "workflows/sprint"
domain: "sprint"
stack: ["javascript"]
concerns: ["human-in-the-loop", "resume", "correctness"]
tags: [workflow-engine, resume, answers, spec-validation, halt-token, adversary, br-6, bug-331]
introduced_by: [REQ-740]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

REQ-740 BR-6 re-validates the spec when the adversary's fix pass changed it.
`attackSpec` does this by calling `gate()` a second time (line 3600 at `a4220b2`),
with the same spec target as Phase 1's first gate (line 3218). `gate()` names its halt
`${spec.target}-validation`, so both gates raise, and read their answer from, the same
key: `spec-validation`.

BUG-331 keyed resume answers by halt so that an answer resumes only the halt it was
given for. The shared key undoes that for these two gates. When the second gate halts
and the operator answers it, the answer is also appended to the first gate's validate
and fix prompts. Those prompts no longer match the journal, so the first gate runs
again on the changed spec, may edit it, and is guided by an answer written for the
second.

## Reproduction Steps

1. Under `/sprint --workflow`, run a full-lane REQ whose adversary fix pass changes the
   spec and whose second validation loop fails three times. The REQ returns `blocked`
   with reason `spec-validation`.
2. Resume with `answers: { 'REQ-xxx': { 'spec-validation': '<guidance>' } }`, as
   `sprint/SKILL.md` step 4 says.

## Expected Behavior

The second gate raises a halt of its own, for example `spec-revalidation`, listed in
`ANSWER_TOKENS` and in `sprint/SKILL.md`'s answer keys. An answer to it changes only
the second gate's prompts. The first gate replays from the journal.

## Actual Behavior

Both gates read the `spec-validation` answer. The first gate misses the cache and runs
again with the second gate's guidance.

## Environment

- Platform: `/sprint --workflow` (Dynamic Workflows engine)
- Version: adlc-toolkit `main` at `a4220b2`

## Evidence

Found in the REQ-744 BR-10 pilot re-run on REQ-740's diff: correctness-reviewer, F1 in
`new-panel-2.json` (branch `claude/req-744-pilot-new-2`). The arbiter did not judge
it. Re-checked by reading `gate()` (the halt is `${spec.target}-validation`, line 3384)
and its two calls at lines 3218 and 3600 at `a4220b2`. `git blame` attributes the
second call to `f626aac` (REQ-740).

## Root Cause

(filled during investigation)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
