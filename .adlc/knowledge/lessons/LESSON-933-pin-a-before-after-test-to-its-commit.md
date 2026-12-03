---
id: LESSON-933
title: "A test that compares this change with the code before it must find both sides by the change's own commit, not by origin/main, or it compares the module with itself once merged"
component: "adlc/tools/adlc/tests"
domain: "adlc"
stack: ["python", "git"]
concerns: ["testing", "regression"]
tags: ["baseline", "git-archive", "commit-subject", "before-after", "moving-base"]
req: REQ-725
created: 2026-12-03
updated: 2026-12-03
kind: domain
evidence: "REQ-725 Phase 5 panel finding 'AC-16 test diffs against origin/main and fails once merged' (class diff-against-moving-base-test). test_other_profiles_differ_only_by_new_fields ran the probe from origin/main and from this tree and asserted that the diff touched the renderer. After the merge, origin/main is this tree, so that assertion fails. Fixed in 024318d: _sides() at tools/adlc/tests/test_harness_probe_sandbox.py:105 finds the newest commit whose subject starts with the REQ's subject and compares it with its parent. It uses the working tree when that commit is HEAD, falls back to origin/main only before the commit exists, and asserts if the REQ is already on origin/main without the anchor."
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-725's AC-16 says the new probe differs from the old one only by the fields REQ-725 adds, and that the diff stays out of the adapters. The first test took "old" to be `origin/main`. That holds on the branch, but once the PR merges, `origin/main` contains the change. The comparison then becomes the module against itself, and the assertion that the renderer's diff is non-empty fails on every later run.

## Lesson

A before/after test of one change needs a fixed anchor for "before". `origin/main` is fixed only until the merge. Anchor on something that survives a squash-merge, such as the commit subject (the PR title becomes it). Take the parent of that commit as "before", and that commit, or the working tree when it is HEAD, as "after". Keep the `origin/main` fallback for the branch before the commit exists, and assert loudly when the change is already on `origin/main` but the anchor is missing, so a renamed subject fails with its cause named instead of passing vacuously.

## Why It Matters

The test is green throughout review, so nothing flags it. It then breaks on main, or worse, passes vacuously, after the people who knew its intent have moved on.

## Applies When

Writing a test that runs the code from before a change against the code after it (golden diffs, "only these fields changed", "the diff touches only these files"), and the test is meant to keep running after the change merges.
