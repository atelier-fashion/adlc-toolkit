---
id: LESSON-985
title: "Merging main can break counts, line budgets and shared test fixtures with no conflict marker: after the conflicts are resolved, regenerate and run the checks that compute them"
component: "adlc/proceed-phase7"
domain: "adlc"
stack: ["git", "python", "javascript", "markdown"]
concerns: ["merge-conflicts", "parallel-work", "verification"]
tags: ["base-merge", "census", "skill-line-budget", "test-fixture", "semantic-conflict", "keep-both", "runner-fence-count"]
req: REQ-746
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "REQ-746 merge commits a49ded2 and dd4938d: after every textual conflict was resolved keep-both, REQ-748's boundary-leaves test still ended blocked (the shared sprintLeaves fixture in workflows/tests/helpers.test.js did not answer the new phase4-tier-check leaf), tools/adlc/tests/test_exec_docs.py's runner-fence count assertion failed (each side said 42 of 74 or 41 of 74; the merged tree had 42 of 77, then 53 of 88), and proceed/SKILL.md merged with no conflict to 500 lines and failed tools/lint-skills/check.py's skill-line-budget; each passed once fixed"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-746 merged `main` into its branch three times in one day, as REQ-747, REQ-748 and
REQ-745 landed during multi-hour gates. Each merge conflicted at the append points
LESSON-738 describes: registries, export lists and README items. Resolving those keep-both
was not enough. Three more failures had no conflict marker:

- **A shared test fixture.** REQ-748 added a test that runs real tasks through the shared
  `sprintLeaves` fixture. REQ-746 had added a Phase-4 tier-check leaf that the fixture did
  not answer. The merged run ended `blocked`, and each side's own tests still passed alone.
- **A count stated in prose.** `README.md` and REQ-662's architecture doc say "N of the M
  runner fences take `--arg state=`", and `test_exec_docs.py` pins that line to the census.
  Each side had changed the numbers for its own fences, so whichever side the conflict kept
  was wrong. The merged tree needed 42 of 77, then 53 of 88 after the next merge.
- **A line budget.** `proceed/SKILL.md` was 495 lines on `main` and 497 on the branch. Git
  merged it with no conflict to exactly 500, and lint-skills' 500-line budget failed.

The fixes were one fixture answer, the recounted line and a five-line paragraph folded onto
one line. Each failure showed up only when the computing check ran on the merged tree.

## Lesson

After resolving a merge of the integration branch, treat the files git merged cleanly as
unverified wherever they hold an aggregate fact: a count, a budget, a generated golden, or
a shared test fixture that another REQ's new code path now reaches. Regenerate generated
files (`fence_census.py --write`) rather than merging them. Take every count from the check
that pins it, not from either side. Then run those checks and the shared-fixture suites
(lint-skills, `test_exec_docs.py`, `node --test workflows/tests/*.test.js`) before pushing.
When a file sits near a line budget, write each addition as compactly as the budget needs,
because a concurrent branch can spend the remaining margin.

## Why It Matters

A merge with every conflict resolved looks finished, and pushing it hands the reviewer or
the merger a red tree. Each of these failures took a full test run to find, and the
integration branch kept moving while that run went on. Finding them in the quick checks
right after the merge keeps the PR mergeable between moves.

## Applies When

Merging the integration branch into a REQ branch at a Phase-4 tier boundary, at Phase 5 or
Phase 7 entry, or on an orchestrator's request, when the other side also added pipeline
steps, fences, workflow leaves or skill text. In this toolkit, the files to recheck are
the exec-fence census goldens, the runner-fence count line, SKILL.md line budgets and
`sprintLeaves` in `workflows/tests/helpers.test.js`.
