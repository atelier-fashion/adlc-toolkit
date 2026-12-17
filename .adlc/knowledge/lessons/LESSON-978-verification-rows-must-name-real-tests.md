---
id: LESSON-978
title: "A task's Verification row names its test before the test exists; check that each named artifact resolves before the task is marked complete, or the coverage gate counts a rule as proven by a test nobody wrote"
component: "adlc/architect"
domain: "adlc"
stack: ["markdown", "python"]
concerns: ["verify-quality", "correctness"]
tags: ["verification-obligations", "task-files", "coverage-gate", "dangling-artifact", "phase-4", "phase-5", "re-verify"]
req: REQ-750
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "REQ-750 Phase 5 re-verify: the test-auditor found TASK-426's BR-8 row citing tools/delegate/tests/test_innovate_judge.py::test_report_marks_each_criterion_source, a test that never existed (the assertion lived in test_report_after_ship_and_finish); /validate at Phase 3 passed the row, and the row was corrected in 2912fb5"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

`/architect` Step 4.5 wrote each REQ-750 task's `## Verification` table at Phase 2,
naming the test that would prove each rule before any test existed. Phase 3's
`/validate` checked the rows' shape and that every BR and AC was cited. In Phase 4 the
implementer put BR-8's assertion into an existing test (`test_report_after_ship_and_finish`)
instead of the one the row named. Nothing compared the row with the code, so the task was
marked complete with a BR-8 row that pointed at nothing. The first review panel missed it.
The re-verify's test-auditor found it by grepping for the named test.

## Lesson

- A Verification row is a promise made before the code exists. When a task is marked
  `complete`, resolve every `test-case` artifact it names (the file exists and holds a test
  of that name) and fix the row, or the test, before the commit.
- Treat "the coverage gate passed" as "every rule is cited", never as "every cited proof
  exists". The two differ exactly when the implementation took a different route than the
  plan.
- When a reviewer asks whether a rule is tested, check the test the row names, not only
  that some test asserts the behaviour. A wrong row misleads the next reader even when the
  behaviour is covered.

## Why It Matters

The obligation tables exist to make an untested rule visible (REQ-595). A dangling row
hides one: the rule reads as covered in the task file, the PR's test-coverage section and
any later audit, while its only real proof is somewhere else or absent.

## Applies When

A task file carries a `## Verification` table written at architecture time, and the task
is being implemented or closed. It applies most when the implementer folds a planned test
into an existing one, renames a test during review fixes, or splits one test into several.
