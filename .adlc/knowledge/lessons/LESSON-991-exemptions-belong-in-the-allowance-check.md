---
id: LESSON-991
title: "When a ship guard needs per-file exemptions, put it in the check that already has an allowance list, not a closed-schema pattern file, and test that every allowance is still used"
component: "adlc/plugin-dist"
domain: "adlc"
stack: ["python", "json"]
concerns: ["security", "maintainability"]
tags: ["exclusion-closure", "allowance", "scan-guard", "stale-exemption", "claude-directory"]
req: REQ-752
created: 2026-12-18
updated: 2026-12-18
kind: domain
evidence: "REQ-752 TASK-459 (delegate exclusion closure with DELEGATE_CLOSURE_ALLOWED, closing TASK-457 AC-2); tools/plugin-dist/build.py:88 (each allowance names the files it may name and why); test_every_allowance_has_a_reason_and_is_used in tools/plugin-dist/tests/test_plugin_dist_build.py:475; merged as 9fde3958"
confidence: low
enforcement: test:tools/plugin-dist/tests/test_plugin_dist_build.py
generalizes: []
supersedes: []
---

## What Happened

REQ-752 left the delegate-only files out of the Claude directory build. Several kept
files still name one of them for a good reason: the README's symlink-route install,
`adlc doctor` reading an absent file as "delegation not installed", docstrings that point
at the config parser a module mirrors. The build has two places a rule could live:
`tools/plugin-dist/scan_guard.json`, a closed-schema list of patterns that apply to every
kept file, and the exclusion closure in `build.py`, which already held kept files to the
excluded set with per-file allowances. The runner put the rule in the closure check as
`DELEGATE_CLOSURE_ALLOWED`, with each entry giving the file, the names it may use and the
reason. A test fails if an allowance has no reason, names a file outside the excluded set,
or no longer matches anything in the built file.

## Lesson

When a guard needs exceptions per file, extend the check that already models exceptions
rather than adding the rule to a pattern file whose schema has no place for them. Bending
a closed schema to hold exemptions, or loosening the pattern until the legitimate files
pass, weakens it for every file. Give each allowance its file, its exact names and a
written reason. Then add a test that every allowance is still used: the allowed file is in
the build and still names what it is allowed to name. An exemption whose reference was
removed has become a hole that nothing reports.

## Why It Matters

Allowances outlive the text that justified them. Without the "still used" test, a list
of exemptions grows, and each stale entry quietly permits a reference the guard was built
to refuse.

## Applies When

Adding a build, lint or scan rule that a few known files must be allowed to break, or
choosing between a declarative pattern file and a code check for a new ship-time guard.
