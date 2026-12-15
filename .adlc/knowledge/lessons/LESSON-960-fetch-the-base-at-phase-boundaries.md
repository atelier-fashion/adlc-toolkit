---
id: LESSON-960
title: "A long /proceed run should fetch its integration branch at each phase boundary, not only at the merge gate"
component: "adlc/proceed"
domain: "adlc"
stack: ["git", "markdown"]
concerns: ["orchestration", "merge-conflicts", "rework"]
tags: ["integration-branch", "trial-merge", "parallel-change", "phase-5", "bug-331"]
req: REQ-740
created: 2026-12-15
updated: 2026-12-15
kind: process
evidence: "fb5cbc5: REQ-740's branch had to merge origin/main by hand after BUG-331 (9ea0777) landed mid-run and added its own answerFor and ANSWER_TOKENS to the same workflow function; the conflict in workflows/adlc-sprint.workflow.js, workflows/tests/helpers.test.js, sprint/SKILL.md and workflows/tests/README.md was first noticed by the Phase-5 quality reviewer, after all eight tasks were implemented."
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-740 took several hours from Phase 0 to Phase 8. While it ran, BUG-331 was fixed
and merged to `main`. That fix added `answerFor` and `ANSWER_TOKENS` to the same
workflow function REQ-740 was changing, which had its own `answerFor`. Nothing fetched
`main` between Phase 0 and the Phase-8 trial merge, so a Phase-5 reviewer found the
conflict by reading `git log HEAD..origin/main`. Resolving it meant a hand merge of
four files, rewriting three tests to the merged names, and dropping a duplicate
CHANGELOG bullet. All of that came after review had already spent its tokens on code
that was about to change.

## Lesson

At each phase boundary of a long run, and before Phase 5's panel starts, run
`git fetch origin <integrationBranch>` and a trial merge
(`git merge-tree --write-tree HEAD origin/<integrationBranch>`). A clean result costs
seconds. A conflict, or a commit on the base that touches a file the REQ touches,
means merging the base before review, so the panel reviews the code that will ship.

## Why It Matters

A conflict found in Phase 5 makes the review partly stale. The merge resolution is
new code, but no reviewer sees it unless it is re-verified (LESSON-906). Found at the
merge gate, the same conflict blocks the merge and forces another review loop.

## Applies When

A full-lane `/proceed` run, or a `/sprint` REQ, that lasts more than an hour, or whose
footprint overlaps a REQ or bug that is in flight at the same time.
