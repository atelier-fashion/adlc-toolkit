---
id: BUG-323
title: "quickstart_e2e.py expects an unattended /adlc:proceed to merge, which BUG-313's deny tier refuses"
status: open
severity: medium
created: 2026-12-10
updated: 2026-12-10
component: "adlc/e2e"
domain: "adlc"
stack: ["python"]
concerns: ["testing"]
tags: [quickstart, release-gate, deny-tier, pr-ready, wrapup, follow-up-6.0.1]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

The quickstart gate's twin of BUG-322. In the 6.0.0 release run against `brettluelling/adlc-e2e-quickstart-20261210b`, `/adlc:init` wrote `.claude/settings.json`, whose ask list holds `adlc_forge_pr_merge` (BUG-313). The headless `/adlc:proceed` step stopped at `**pr-ready**` with PR #1 open, as designed. `pr-merged` and `lesson-or-no-entry` then FAILed. An earlier run that day, whose init wrote no settings file, merged by itself and still wrote no lesson or `NO_ENTRY:` line. That transcript was not kept, so the cause is unknown.

## Expected Behavior

As in BUG-322's fix: after a `pr-ready` stop with the PR open, the driver merges as the operator would, runs `/adlc:wrapup <REQ>`, and reads the lesson from any remote ref or a `NO_ENTRY:` line in either transcript.

## Root Cause

`tools/launch/quickstart_e2e.py` and `tools/launch/quickstart_check.py` were written before BUG-313 made every pipeline merge a person's decision.

## Resolution

(open: 6.0.1)

## Files Changed

(open)
