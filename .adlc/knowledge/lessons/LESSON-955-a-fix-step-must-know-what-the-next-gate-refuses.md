---
id: LESSON-955
title: "A fix step that cannot see the next gate's refusal list trips it: check a fix's files against the gate before editing"
component: "adlc/proceed/lane-check"
domain: "adlc"
stack: ["markdown"]
concerns: ["process"]
tags: [lite-lane, lane-check, blocked-path, fix-pass, escalation, lite-reviewer, bug-327]
req: REQ-652
created: 2026-12-11
updated: 2026-12-11
kind: process
evidence: "BUG-327: on the 2026-12-11 plugin-route run REQ-740's lite fix pass edited .adlc/context/conventions.md for a Nit and the Phase 5 lane check escalated with trigger=blocked-path; tools/adlc/tests/test_bug327_lite_fix_blocked_path.py failed 4 of 5 on 57aaf02 and passes with proceed/phases-lite.md step 5's blocked-path rule"
confidence: medium
enforcement: test:tools/adlc/tests/test_bug327_lite_fix_blocked_path.py
generalizes: []
supersedes: []
---

## What Happened

The lite lane's Phase 5 runs a review, a fix pass, then a mechanical lane check of the fixed diff. The fix pass fixed every finding, Nits included, with no knowledge of `blocked_paths`. A reviewer finding that `conventions.md` did not describe a new test helper led the fix pass to edit `.adlc/context/conventions.md`, a blocked path, and the lane check escalated a change that was already correct. Phases 1–3 and the full review panel re-ran.

## Lesson

When an automated step edits and a later mechanical gate judges the edit, give the step the gate's refusal list and make it check first. Route a low-severity fix that would cross the gate to a follow-up, and send a must-fix one through the gate's own escalation on purpose, before editing. Do not loosen the gate to fit the fix.

## Why It Matters

The gate did its job, but the cost of tripping it (a full-lane re-run) was far larger than the Nit it came from.

## Applies When

Writing a fix, cleanup or auto-format step that runs before a path-based or diff-based gate (lane checks, protected-path lists, CODEOWNERS-style rules), or a reviewer whose findings point at files such a gate protects.
