---
id: LESSON-963
title: "A check on another module's output must be tested against that module's writer, not a shape remembered from reading it"
component: "tools/delegate"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "verification", "silent-failure"]
tags: ["shape-check", "schema", "fixtures", "lessons", "innovate", "review-fix"]
req: REQ-741
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "05a742d (the REQ-741 squash merge; fix commit 6c46082): REQ-741 Step D found that winner_state_problems in tools/delegate/innovate.py, added in f1cb175 as a review fix, refused the lessons.tasks shape tools/adlc/lessons.py writes, so no winner could ship; its tests passed because their fixture used the same invented list shape. The fix builds the fixture with LESSONS.write_state in tools/delegate/tests/test_innovate_judge.py and checks ids with lessons.py's own TASK_ID pattern and RO.LESSON_ID_RE."
confidence: high
enforcement: "test:tools/delegate/tests/test_innovate_judge.py"
generalizes: [LESSON-716]
supersedes: []
---

## What Happened

A Phase-5 Nit asked the ship step to refuse a winner whose state was malformed. The
fix wrote a shape check for `lessons.tasks` from memory: a list of lesson ids. The
real writer, `tools/adlc/lessons.py`, writes a map of TASK ids to LessonSet records.
The test fixture was written from the same memory, so the check and its test agreed
with each other and both disagreed with production. The re-verify reviewers found it
and the arbiter upheld it as Critical: every real winner would have been refused.

## Lesson

When code validates data another module writes, build the test's input by calling
that module's writer (or loading its constants), never by hand-writing the shape. A
hand-written fixture only proves that the check agrees with the fixture's author. If
the writer can't be called from the test, load its id patterns and key names so a
change there fails the check's test.

## Why It Matters

A shape check that refuses real data is worse than no check: it blocks the success
path, and its own green suite hides that. Fixes written quickly under review pressure
are the most likely to carry a remembered shape.

## Applies When

Writing or reviewing a validator, a parity check or a refusal that reads state,
records or files produced by another module, especially one added as a review fix.
