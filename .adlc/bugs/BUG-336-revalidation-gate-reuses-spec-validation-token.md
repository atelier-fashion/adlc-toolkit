---
id: BUG-336
title: "The workflow engine's second Phase-1 gate, after the adversary's fix pass, raises the same `spec-validation` halt as the first, so an answer to it also re-runs the first gate"
status: resolved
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

Prior lessons consulted:
- LESSON-959 — A resume answer handed to every halt-prone site answers every halt: key it by the halt that asked, and test the resume with the whole engine (score 10)
- LESSON-968 — A journal replay is not a resume: a hold with no answer site is cleared by a fresh run, so the engine must read the recorded stage before any step it must not repeat (score 8)
- LESSON-969 — A recorder that redacts what it stores does not cover the prompts built from the same object: hand every leaf the recorder's stored form, through a ported reducer held equal by a parity test (score 6)
- LESSON-961 — A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate (score 3)
- LESSON-957 — A provider request tested only against canned replies can be one the configured model rejects: check the request shape against that model before deploy, and keep a model-tied feature out of a config-only model switch (score 3)

LESSON-959 describes this failure: its remedy (key every answer by the halt that asked,
take a census of the readers) was applied per site by BUG-331, but its census counted
gates, not gate *calls*. `gate()` derives its halt from the target alone (`const halt =
`${spec.target}-validation``, line 3529 at `885a200`), and REQ-740 BR-6 added a second
call with the same target (`attackSpec`, lines 3803-3818 at `885a200`). Two sites, one
key: both gates block with `spec-validation` and both read `answerFor(ans,
'spec-validation')`. An answer to the second halt is appended to the first gate's
validate and fix prompts, which then miss the journal and run again on the changed spec.
The source check that pinned the gate's token (`const halt = `${spec.target}-validation``)
pinned the expression, not its uniqueness per call, so it passed.

`git blame` on both ranges names only REQ-740 (`f626aac`).

**The solo `/proceed` path does not share the halt.** It has no journal and no keyed
answers: both loops end with the run-outcome token `validation-exhausted`, which is
telemetry, not an answer key, and a resume inside the second loop is picked from the
state file (`proceed/phases-adversary.md` Step 7: `validateAttempts.phase1` against
`revalidateFrom`), so it never re-enters the first loop. The exec engine
(`tools/adlc/sprint_exec.py`) follows the same resume table. Neither changes.

One more reader needed the new halt: `tools/delegate/run_outcome.py`'s
`normalize_blocked_reason` maps the workflow's `reason` onto the closed `blocked_reason`
enum, matching `*-validation`, so `spec-revalidation` would have been filed as `other`
instead of `validation-exhausted`.

## Resolution

`gate()` takes an optional `halt` in its spec (default `<target>-validation`), and blocks
with and reads its answer under that key. `attackSpec`'s second gate passes
`halt: 'spec-revalidation'`, which joins `ANSWER_TOKENS`. An answer keyed
`spec-revalidation` reaches only the second gate's prompts, so the first gate's replay
from the journal; a first run with no answers dispatches the same prompts as before (the
halt name is in no prompt). A plain-string answer still reaches every site.
`run_outcome.py` maps `*-revalidation` to `validation-exhausted`. `sprint/SKILL.md` and
`workflows/README.md` name the new key.

Tests (`workflows/tests/helpers.test.js`): a new whole-`runReq` test with a journal holds
the REQ at `spec-revalidation`, resumes it with the keyed reply, and asserts the first
gate's prompts are byte-identical and replayed, the adversary is not dispatched again, and
the reply reaches only the second gate; also that a kept `spec-validation` answer does not
reach the second gate, and that a plain string still reaches both. It failed on the unfixed
engine (`node --test --test-name-pattern=BUG-336 workflows/tests/helpers.test.js`:
`actual ['blocked', 'spec-validation']`, expected `['blocked', 'spec-revalidation']`) and
passes with the fix. The source check now pins each gate call's halt to a distinct
`ANSWER_TOKENS` entry.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `workflows/adlc-sprint.workflow.js` — `ANSWER_TOKENS` gains `spec-revalidation`;
  `gate()` reads `spec.halt`; the second Phase-1 gate passes it.
- `workflows/tests/helpers.test.js` — the BUG-336 test; the token list, the gate source
  check and the exhausted second loop's reason updated.
- `workflows/tests/README.md`, `workflows/README.md`, `sprint/SKILL.md` — the new key.
- `tools/delegate/run_outcome.py`, `tools/delegate/tests/test_run_outcome.py` —
  `spec-revalidation` maps to `validation-exhausted`.

## Deployment

- Merged: #461, squash `17afc3b`, 2026-12-16.
- No deploy target: the toolkit has no staging, production or iOS deploy. It ships when
  `main` moves.
- Regression tests: off for this project. Set `bugfix.regression_test: required` in
  `.adlc/config.yml` to turn them on. The BUG-336 test in `workflows/tests/helpers.test.js`
  was added anyway.
- Lesson: `.adlc/knowledge/lessons/LESSON-970-one-halt-key-per-call-site.md`. A halt key
  derived from a shared helper's arguments collides when the helper is called twice: give
  each call its own key, and pin uniqueness per call, not the expression.
