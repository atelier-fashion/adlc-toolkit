---
id: LESSON-940
title: "A setup step that creates a pair (worktree and branch) needs every early teardown site to undo both — the final cleanup covers only what survives to it — and scope should be read before per-repo resources are made"
component: "proceed/phase-0-setup"
domain: "adlc"
stack: ["git", "markdown", "sh"]
concerns: ["correctness", "hygiene", "state-integrity"]
tags: [proceed, worktree, branch, prune, teardown, cross-repo, sibling, lite-lane, phase-0, phase-2]
req: BUG-317
created: 2026-12-06
updated: 2026-12-06
kind: process
evidence: "BUG-317; tools/adlc/tests/test_bug317_sibling_branch_prune.py (13 failed before the fix, 13 passed after); git worktree remove left feat/REQ-900-x listed by git branch in the reproduction"
confidence: high
enforcement: test:tools/adlc/tests/test_bug317_sibling_branch_prune.py
generalizes: []
supersedes: []
---

## What Happened

`/proceed` Step 0 ran `git worktree add -b feat/REQ-xxx-<slug>` in every configured repo before it knew which repos the REQ would touch. It read the lane only at item 8. Two later sites pruned the siblings the REQ did not need, the lite setup and Phase 2's reconcile, and each ran `git worktree remove` alone. That command never deletes a branch. Phase 8's cleanup does run `branch -D` (BUG-252), but only in repos still marked touched, so a pruned sibling was out of its reach. `atelier-fashion`'s REQ-737 left an empty branch in three siblings.

## Lesson

1. **Enumerate what a setup step creates, and make every teardown site undo all of it.** `git worktree add -b` makes two things: a worktree and a branch. A teardown written for one of them leaks the other. That holds most of all for an *early* teardown, such as a prune, an abort or a lane switch, because the final cleanup only walks what survived to it.
2. **Gate the delete on a lossless test, not on intent.** Delete the branch only when `git rev-list -n 1 <branch> --not --remotes=origin` is empty. Chain it with `&&` after the worktree remove, so a dirty worktree, which the remove refuses, keeps its branch too.
3. **Read the input that decides scope before creating per-unit resources.** Here the lane was in the spec that preflight had already read. Not creating the resources beats pruning them later. Keep the prune anyway, as a net for runs begun before the change.

## Why It Matters

Every lite REQ left one empty branch per sibling, and every full-lane REQ left one per sibling it never used. These pile up across a project's repos and clutter `/manifest` and `git branch`. Nothing in the pipeline ever removes them.

## Applies When

A skill, script or engine creates per-unit resources (worktrees, branches, PRs, temp dirs, reservations) and removes some of them before the run's final cleanup. Also when you write a new early-exit or prune path into a pipeline whose final cleanup filters by a "still in use" flag.
