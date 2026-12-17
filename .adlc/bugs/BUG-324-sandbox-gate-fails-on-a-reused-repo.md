---
id: BUG-324
title: "plugin-sandbox.sh's lite_pipeline FAILs on a reused throwaway repo: nothing to commit after /adlc:init"
status: resolved
severity: low
created: 2026-12-10
updated: 2026-12-17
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

## Root Cause

`lite_pipeline` assumed a fresh throwaway repo. On a reused one, `/adlc:init` had nothing to write and `git commit` failed. Committing only when there is a change would not be enough on its own: the earlier run's `.adlc/specs/` would stay, and the gate's `find … requirement.md | head -n 1` could pick that run's REQ, PR and lesson as this run's.

## Resolution

The gate refuses a reused repo up front. After the clone, a repo that already holds an `.adlc/` scaffold FAILs `lite_pipeline` with that reason, telling the operator to create a new throwaway repo. That happens before any model call. After `/adlc:init`, an empty working-tree change FAILs with "/adlc:init wrote nothing to commit in the fresh repo" in place of git's "nothing to commit". `RELEASING.md` and `tools/adlc/tests/e2e/README.md` say a throwaway repo serves one run.

Verified: `sh -n` on the script. The path needs model and GitHub access, so it is not run here. The next release gate run exercises it, along with BUG-322's `pr-ready` path, which this unblocks.

## Files Changed

- `tools/adlc/tests/e2e/plugin-sandbox.sh`: refuse a repo with an `.adlc/` scaffold; fail clearly when `/adlc:init` writes nothing
- `RELEASING.md`, `tools/adlc/tests/e2e/README.md`: one run per throwaway repo
