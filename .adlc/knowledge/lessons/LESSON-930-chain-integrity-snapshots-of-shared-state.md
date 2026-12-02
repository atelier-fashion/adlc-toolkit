---
id: LESSON-930
title: "An integrity check of state shared with other writers needs chained readings and a check before every step that consumes the state; a fresh snapshot per launch launders whatever changed in between"
component: "adlc/tools/adlc/exec-safety"
domain: "adlc"
stack: ["python", "git"]
concerns: ["security", "correctness", "unattended"]
tags: ["object-store", "integrity-check", "snapshot", "chained-baseline", "git-maintenance", "false-positive", "exec-engine", "rule-b"]
req: REQ-726
created: 2026-12-02
updated: 2026-12-02
kind: domain
evidence: "REQ-726 Phase 5 Step D: the first fix (snapshot the common object store at each launch, check it at the launch's end) drew three new findings on re-verify. Security: each launch overwrote the snapshot, so a change made after one launch's exit check by a detached process was taken as the next baseline unreported. Correctness: the operator's own `git maintenance` (commit-graph rewrite, prune-packed) would halt a run the session never touched. The engine's approve-time rebase read and pushed from the store with no check. Fixed in 552dab7; tools/adlc/tests/test_req726_phase5.py::test_a_change_between_launches_is_found_at_the_next, ::test_git_maintenance_of_the_shared_store_is_no_change, ::test_what_maintenance_does_not_explain_is_still_a_change and ::test_the_approve_rebase_holds_the_store_to_the_last_exit_check, whose tampered case failed with the rebase check reverted and passes with it."
confidence: high
enforcement: test:tools/adlc/tests/test_req726_phase5.py
generalizes: []
supersedes: []
---

## What Happened

REQ-726's commit roots leave the shared git object store writable from inside Codex's sandbox, so a session could replace an object in place. The fix took a reading of the store as each launch started and compared it when the launch ended. Re-verification found the check covered only the launches, not the time between them: the next launch's fresh reading accepted whatever had changed meanwhile, and the engine's own rebase at approve consumed the store unchecked. The same reviewers found the opposite failure as well. The store is shared with the operator's git and scheduled maintenance, so any change was read as tampering.

## Lesson

For a point-in-time integrity check of state that outlives the check:

- **Chain the readings.** Keep the reading a clean check saw, and hold the state to it before taking the next one, so the gap between checks is covered.
- **Check before every consumer, not only at session boundaries.** Here that meant the next launch, the close-out and any engine step that reads the state and publishes what it writes: a rebase and push.
- **Tolerate the other legitimate writers by verification, not by trust.** Accept a change only when the owner's own tool proves it harmless: the object still resolves, or `git commit-graph verify` / `git multi-pack-index verify` passes. Everything else stays refused.
- **Name what is still refused that an operator might do**, here `git gc` or `git repack -d` removing a pack.

## Why It Matters

An unchained snapshot turns one missed process into a permanent, unreported change. An engine step that consumes the state turns that change into a commit pushed under the run's name. A check that cries wolf on routine maintenance gets turned off.

## Applies When

Adding an integrity or tamper check on files a sandboxed or untrusted session can write and the engine later reads (object stores, caches, lockfiles, generated config). Reviewing a check that snapshots at launch start; any engine step that reads such state between launches and pushes, merges or publishes the result.
