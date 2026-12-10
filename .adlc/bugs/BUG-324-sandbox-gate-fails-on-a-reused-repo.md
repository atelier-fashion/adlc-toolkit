---
id: BUG-324
title: "plugin-sandbox.sh's lite_pipeline FAILs on a reused throwaway repo: nothing to commit after /adlc:init"
status: open
severity: low
created: 2026-12-10
updated: 2026-12-10
component: "adlc/e2e"
domain: "adlc"
stack: ["sh"]
concerns: ["testing"]
tags: [plugin-sandbox, release-gate, throwaway-repo, follow-up-6.0.1]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

The 6.0.0 release run of `tools/adlc/tests/e2e/plugin-sandbox.sh` reused `brettluelling/adlc-e2e-20261210`, which already held a previous run's `/adlc:init` scaffold. `/adlc:init` changed nothing, and the gate's `git commit -m 'chore: adlc init'` failed with "nothing to commit". `lite_pipeline` FAILed with "committing and pushing the /adlc:init scaffold failed" before `/adlc:proceed` ran, so BUG-322's `pr-ready` path was not exercised live.

## Expected Behavior

The gate commits the scaffold only when there is something to commit, or it refuses a non-empty repo up front with a clear reason. RELEASING.md and the e2e README say whether a throwaway repo may be reused.

## Resolution

(open: 6.0.1)

## Files Changed

(open)
