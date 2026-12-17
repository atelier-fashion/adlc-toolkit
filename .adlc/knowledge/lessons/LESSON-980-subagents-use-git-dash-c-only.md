---
id: LESSON-980
title: "Tell a subagent working in a worktree to run git only as git -C <worktree>, never after cd"
component: "adlc/proceed-phase5"
domain: "adlc"
stack: ["bash", "git", "claude-code"]
concerns: ["reliability", "data-integrity"]
tags: ["subagent", "worktree", "git-dash-c", "cd", "stray-commits"]
req: REQ-745
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "REQ-745 Phase 5 Step D, about 03:36 UTC: the correctness re-verify agent's cd into the worktree failed, its later git commands ran elsewhere, and it made 12 junk commits on the REQ-745 branch and moved the local origin/main ref; it reset the branch to 09a5c57 and restored origin/main before anything was pushed. Later reviewer and fix agents were told to use git -C only and made no stray commits."
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

During REQ-745's Phase 5 re-verify, `/proceed` dispatched six reviewer agents into the
worktree `.worktrees/REQ-745`. One agent's `cd` into the worktree failed (each Bash call
in a harness starts from the session's start directory, and a `cd` that fails, or one
outside the working directories, does not carry over). Its next git commands ran in a
different checkout. They made 12 junk commits on the feature branch and moved the local
`origin/main` ref. The agent noticed, reset the branch to `09a5c57` and restored
`origin/main`. The runner checked HEAD, the remote and a clean tree before going on.
From then on, every dispatched agent's prompt said to run git only as
`git -C <worktree> …`, and none made a stray commit.

## Lesson

When a subagent works in a worktree, its brief must say to run every git command as
`git -C <absolute worktree path> …` and every file tool with an absolute path, and never
to rely on `cd` carrying over between calls. A reviewer whose job is read-only should be
told not to commit at all. After each dispatched agent returns, the runner checks
`git -C <worktree> log --oneline <last-known-sha>..HEAD` and the remote ref before
trusting the tree.

## Why It Matters

A git write in the wrong checkout lands silently. Here it moved a remote-tracking ref and
added commits a later push would have published. Undoing it cost a reset, a ref repair
and a full re-check of the branch in the middle of a review.

## Applies When

A pipeline step dispatches subagents (reviewers, fixers, re-verifiers) that run shell
commands inside a git worktree other than the session's start directory, especially
when several agents share one worktree.
