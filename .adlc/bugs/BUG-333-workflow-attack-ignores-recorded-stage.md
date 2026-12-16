---
id: BUG-333
title: "Under /sprint --workflow, a REQ re-run after an adversary-findings hold restarts the spec attack from the top instead of the recorded stage, so it cannot leave Phase 1"
status: resolved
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

Prior lessons consulted:
- LESSON-959 — A resume answer handed to every halt-prone site answers every halt: key it by the halt that asked, and test the resume with the whole engine (score 6)
- LESSON-961 — A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate (score 4)
- LESSON-943 — A carve-out that keeps a refused run alive as blocked reopens every verb blocked allows: the refusal has to travel with the run, checked where each of those verbs acts (score 4)
- LESSON-930 — An integrity check of state shared with other writers needs chained readings and a check before every step that consumes the state; a fresh snapshot per launch launders whatever changed in between (score 4)
- LESSON-917 — Printing a secret on a surface makes every caller-supplied field on that surface attack surface: sanitize the whole surface, not the lines you added (score 4)

`attackSpec` (`workflows/adlc-sprint.workflow.js`, lines 3484–3513 at `9e7e708`) dispatches
the config leaf and then the adversary unconditionally. Its only protection against a
second attack was the journal: on a `resumeFromRunId` resume, every leaf before the halt
replays from cache. An `adversary-findings` hold has no answer site, so `sprint/SKILL.md`
step 4 sends the operator to repair the state and run the REQ again, and that run has no
journal entries for the held REQ's later leaves. Nothing in the engine then reads the
`specAttack` record `spec_attack.py` keeps, because the script has no filesystem and no leaf
was ever asked for it. The re-run goes back to the adversary, `record` reprints the old
findings (it never records twice), and `propose` refuses a record already at `judged` or
later (exit 2), which the propose leaf reports as `failed`: held again at the same place.

The solo engine does not have this gap because its session reads `specAttack.stage` first
(`proceed/phases-adversary.md`, "On a resume"). LESSON-943 names the shape: a hold that keeps
the run alive (`blocked`) must be checked where each follow-up verb acts, here the re-run.
LESSON-959's remedy for the test: run the whole engine, block, then run it again. Only the
first line of the leaf helper is REQ-742's (its usage tally); the root-cause lines are all
`f626aac` (REQ-740).

## Resolution

`attackSpec` now reads the record first, through a new stage leaf
(`phase1-adversary-stage`, schema `ATTACK_RECORD`): a generic IO worker copies
`specAttack` from the primary-path state file, or reports `absent` or `unreadable`. The pure
`attackResume` checks the copy by `spec_attack.py _record`'s rules and maps it to the step
the solo resume table names: no record → the config leaf, as before; skipped → done;
`attacked` → plan; `proposed` → propose again with the recorded plan, then the arbiter;
`judged` → the fix pass with the recorded dispositions; `questions` → the halt or the
answer; `fixed` / `answered` → the second gate when the spec changed; `done` → done. A
reading the engine cannot use holds the REQ as `adversary-findings` and attacks nothing.
The adversary, config, record and plan leaves run only when there is no record.

The journal property holds. The stage prompt is built from the REQ's paths alone, never
from `args.answers`, so a `resumeFromRunId` resume replays it with the first run's reading
and every leaf after it replays as before. On a first run the stage leaf reads `absent`
and every other leaf is dispatched with the same label, agentType and prompt as before the
fix. That was checked by running the whole engine at `9e7e708` and with the fix on three
scripted first runs (clean, findings with an open question, config off). The one
difference is the Phase-1 mark's usage tally (REQ-742), which lists the stage leaf because
it ran. `sprint/SKILL.md` step 4 says a re-run after `adversary-findings` goes on from the
recorded stage.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `workflows/adlc-sprint.workflow.js`: `ATTACK_RECORD` and `attackResume` (PURE block),
  `attackStagePrompt`, and `attackSpec`'s control flow (stage leaf first, then the step the
  recorded stage names). The prompt builders and the `ATTACK` schema are unchanged.
- `workflows/tests/helpers.test.js`: the BUG-333 tests (the schema, `attackResume` stage by
  stage, a held run then a re-run through the whole engine, every stage's resume path, an
  unusable reading, the stage leaf's journal replay), and the scripted first-run answer for
  the stage leaf (`absent`) in the shared answerers and two label lists.
- `sprint/SKILL.md`: step 4 says an `adversary-findings` re-run goes on from the recorded
  stage.

## Deployment

- Merged: #456, squash `ffe477a`, 2026-12-16.
- No deploy target: the toolkit has no staging, production or iOS deploy. It ships when
  `main` moves.
- Regression tests: off for this project. Set `bugfix.regression_test: required` in
  `.adlc/config.yml` to turn them on. The BUG-333 tests in `workflows/tests/helpers.test.js`
  were added anyway.
- Lesson: `.adlc/knowledge/lessons/LESSON-968-journal-replay-is-not-a-resume.md`. A journal
  replay is not a resume: a hold with no answer site is cleared by a fresh run, so the engine
  reads the recorded stage first.
