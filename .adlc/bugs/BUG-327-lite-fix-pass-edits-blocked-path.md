---
id: BUG-327
title: "The lite fix pass edits a blocked path to fix a Nit, and the lane check escalates a correct change"
status: resolved
severity: medium
created: 2026-12-11
updated: 2026-12-11
component: "adlc/proceed/lane-check"
domain: "adlc"
stack: ["markdown"]
concerns: ["process"]
tags: [lite-lane, escalation, blocked-path, lite-reviewer, conventions, follow-up-6.0.1]
introduced_by: [REQ-652]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

On the 2026-12-11 plugin-route run (REQ-740 in `brettluelling/adlc-e2e-plugin-20261211`), a two-file lite change added a test helper. The lite reviewer flagged as a Nit that `.adlc/context/conventions.md` did not describe it. The fix pass edited that file, the Phase 5 lane check failed with `trigger=blocked-path`, `detail=.adlc/context/conventions.md`, and the REQ escalated: Phases 1–3 and the full Phase 5 panel re-ran on a change that was already correct. The run's own LESSON-951, in the test repo, records it.

## Expected Behavior

A Nit or Minor finding whose only fix is in a blocked path is left unfixed and listed as a follow-up. A Critical or Major finding that needs such an edit escalates deliberately, before the edit. A correct lite change stays lite.

## Root Cause

Prior lessons consulted:
- LESSON-604 — A spec's Retrieved Context is frozen at spec time — re-run retrieval at implementation time or you will rediscover a lesson captured in the gap (score 8)
- LESSON-330 — The Phase-5 review catches OMITTED requirements, not just bugs — cross-check every BR against the diff (score 8)
- LESSON-947 — With parallel agents editing one worktree, a test failure is not a verdict until it reproduces on a committed tree (score 7)
- LESSON-719 — Decide resume from the progress record, not from whether a setup object exists — and check that a sub-step's state write survives the step's own closing rule (score 7)
- LESSON-616 — Gate commits on the runner's exit code, and keep agent verification runs targeted (score 7)

None of these describes the failure. The run's own LESSON-951 ("A lite-review fix that edits .adlc/context escalates the REQ to the full lane") does, and LESSON-626 is why the lane check stays mechanical: a machine may add scrutiny, so the fix pass routes around a blocked path rather than loosening the check.

`proceed/phases-lite.md` Phase 5 step 5 told the orchestrator to fix every finding "as Phase 5 Step C does", trivial nits inline, and only step 6 compared the fixed diff against `blocked_paths`. Nothing connected the two: the fix pass did not know which files the lane check would refuse. `agents/lite-reviewer.md` checks the diff against `conventions.md`, so a context file that falls behind the change is a natural finding, and its natural fix is an edit to a blocked path (`.adlc/context/**`, blocked since REQ-652 because the context names the gates later runs execute).

LESSON-951 suggested this remedy: keep context-doc edits out of the lite fix pass and file them as a follow-up.

Attribution: `git blame` of Phase 5 step 5 named two candidates, REQ-648 and REQ-652; the operator chose REQ-652, which added the lite lane, its fix pass and the blocked paths.

## Resolution

- `proceed/phases-lite.md` Phase 5 step 5: the fix pass checks every file a fix would change against `partials/lane-check.md`'s `blocked_paths` and the project's `lanes.lite.blocked_paths` first. A Minor or Nit finding whose fix is only in a blocked path is left unfixed, listed under `## Follow-ups` in the PR body, and recorded `fixed: false`. A Critical, Major, `unmet` or `partial` one escalates with trigger `blocked-path` before any edit.
- `agents/lite-reviewer.md`: context-file drift is reported at most as a Nit with `Fix: follow-up — <file>: …`, or as Major when the change cannot be correct without it.
- `.adlc/context/**` stays a blocked path: the fix routes around the rule, it does not loosen it.

## Files Changed

- `proceed/phases-lite.md`
- `agents/lite-reviewer.md`
- `tools/adlc/tests/test_bug327_lite_fix_blocked_path.py`
- `CHANGELOG.md`

## Deployment

- PR: #428, merged as 0b42ff3 (2026-12-11).
- The toolkit has no deploy targets; the fix ships to plugin users in the next release (6.0.1). Until then the marketplace serves it from `main` only to a fresh install, because the plugin cache is keyed by version.
- Not re-run live: triggering it needs a lite run whose reviewer flags a context file. Verified by `test_bug327_lite_fix_blocked_path.py` and the lane-check suite.

## Regression Test

Regression tests: off for this project. The new test failed on `57aaf02` and passes with the fix.

## Lessons

- LESSON-955
