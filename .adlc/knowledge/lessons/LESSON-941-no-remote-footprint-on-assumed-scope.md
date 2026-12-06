---
id: LESSON-941
title: "Create no remote footprint (push, PR) for a unit whose scope is still assumed: an automatic prune undoes only local state, and its remote undo is a one-way move that needs approval"
component: "proceed/phase-0-setup"
domain: "adlc"
stack: ["git", "markdown", "sh"]
concerns: ["correctness", "hygiene"]
tags: [proceed, cross-repo, sibling, push, draft-pr, remote-branch, prune, assumed-scope, phase-0, phase-2, sprint-exec]
req: BUG-318
created: 2026-12-06
updated: 2026-12-06
kind: process
evidence: "BUG-318; tools/adlc/tests/test_bug318_sibling_push_deferred.py (5 of 8 failed before the fix, first on assert \"BUG-318\" in item8a; 8 of 8 passed after); proceed/phase-0-setup.md item 8a pushed every assumed-touched sibling while Phase 2's prune ran only worktree remove and branch -D"
confidence: medium
enforcement: test:tools/adlc/tests/test_bug318_sibling_push_deferred.py
generalizes: []
supersedes: []
---

## What Happened

On a fresh cross-repo run, `/proceed` Step 0 item 3 assumes every configured repo is touched until Phase 2 writes tasks. Item 8a then pushed each of those repos' `feat/REQ-xxx` branches and opened draft PRs. Phase 2's prune, made to delete the local branch by BUG-317 (LESSON-940), touches no remote. So every sibling no task named kept a stray branch on its `origin`. `/sprint --exec` had the same gap, because `sprint_exec.cleanup` also deletes only local branches. The fix moved the sibling's push and draft PR into Phase 2, after the touched set is confirmed.

## Lesson

1. **Sort a step's outputs into local and remote before deciding when it runs.** A local artifact made on an assumption can be pruned automatically. A remote one (a pushed branch, a PR, a reservation) can only be undone by a one-way remote move, which a pipeline should not make without approval. So a remote footprint waits until the assumption is confirmed.
2. **Defer the footprint rather than adding a remote delete to the prune.** A prune that deletes remote branches turns an assumption into an unattended one-way move. Deferring creates nothing that needs undoing.
3. **When you defer a step, carry along the steps that read its output.** Here `/architect` Step 5 publishes a footprint into the draft PR. It ran before the deferred PR existed, so Phase 2 re-runs it for the repo whose PR it just opened.
4. **Check the engine variant separately.** An engine that "creates and cleans every working copy itself" may still clean only local state, while its sessions run the shared skill text that pushes.

## Why It Matters

A stray `feat/REQ-xxx` branch on a sibling's origin shows up in every session's `/manifest` as in-flight work. Nothing in the pipeline removes it, and a draft PR the forge accepted stays open with no commit behind it.

## Applies When

A skill or engine pushes, opens a PR, reserves an id or otherwise writes to a shared remote, for a set of units whose membership a later phase confirms or prunes. Also when the cleanup that follows is local-only or runs unattended.
