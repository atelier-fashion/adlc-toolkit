---
id: LESSON-947
title: "With parallel agents editing one worktree, a test failure is not a verdict until it reproduces on a committed tree"
component: "adlc/proceed"
domain: "adlc"
stack: ["python", "git"]
concerns: ["testing", "process"]
tags: ["parallel-agents", "fan-out", "worktree", "flaky", "mid-edit", "pytest", "git-worktree", "fix-pass"]
req: REQ-662
created: 2026-12-08
updated: 2026-12-08
kind: process
evidence: "REQ-662 stage 2 final fix pass: two task-implementer agents edited the session worktree at once. The orchestrator's combined sweep showed three tools/adlc/tests/test_exec_approve.py failures (test_req719_an_offline_abort_releases_the_hold_queued_behind_it and two others) that reproduced on the live tree; the same three passed in throwaway git worktrees at the committed HEAD 06023f8 and at origin/main, which pinned them to uncommitted edits. The code agent's own run had separately failed on a sha256 manifest mismatch because it edited exec_adapter.py mid-run. The final sweep at 0ba6fb4 passed test_exec_approve.py 121 of 121."
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

To finish faster, the fix pass ran two agents in the same worktree with disjoint files, while the orchestrator ran a long test sweep on the same tree. Three approval tests failed. A re-run on the live tree failed again, which looked like a real regression. Running the same three tests in a `git worktree add --detach` copy at the committed HEAD and at `origin/main` passed both, so the failures came from someone's uncommitted edits, not from the branch. The agent itself had hit a different false failure: a manifest checksum test broke because it edited a hashed file while its own run was going.

## Lesson

When more than one writer shares a worktree, the live tree is a moving target and any test result on it describes a moment, not a commit. Before acting on a failure, reproduce it in a throwaway worktree at a named commit (`git worktree add --detach <dir> <sha>`, run, `git worktree remove --force`). If it passes there, send it to the agent that owns the uncommitted files, with the commit it passes at, and let that agent re-run after its edits settle. Run the gating sweep only after every writer has committed, on that commit. Give each agent a rule to run its own tests only after its last edit.

## Why It Matters

Acting on a mid-edit failure sends a fixer after a bug that is not on the branch, or blocks a merge on noise. Treating it as flaky and moving on is worse when the failure is real. The throwaway-worktree check separates the two in one run.

## Applies When

A fan-out with several agents in one checkout, a long test sweep running while files change, any test that hashes or snapshots source files, or a failure that appears in the combined run and not in an agent's own report.
