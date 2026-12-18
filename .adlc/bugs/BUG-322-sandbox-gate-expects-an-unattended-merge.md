---
id: BUG-322
title: "plugin-sandbox.sh's lite_pipeline expects an unattended /adlc:proceed to merge, which BUG-313's deny tier refuses"
status: resolved
severity: medium
created: 2026-12-10
updated: 2026-12-18
component: "adlc/e2e"
domain: "adlc"
stack: ["sh"]
concerns: ["testing"]
tags: [plugin-sandbox, release-gate, lite-pipeline, deny-tier, ask-list, adlc-forge-pr-merge, pr-ready, wrapup]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

The 6.0.0 release gate `tools/adlc/tests/e2e/plugin-sandbox.sh` FAILed `lite_req_end_to_end_with_read_guard.lite_pipeline` with "PR #1 is OPEN, not MERGED; neither a new lesson on main nor the wrapup NO_ENTRY line". The pipeline behaved as designed. `/adlc:init` writes `.claude/settings.json`, whose ask list holds `adlc_forge_pr_merge` since BUG-313. An unattended `claude -p` session cannot confirm an ask, so the merge was refused. The run reported `**pr-ready**` and named the operator as the merge owner, and it did not get around the refusal. The gate still expected the pipeline to merge.

## Reproduction Steps

1. `sh tools/adlc/tests/e2e/plugin-sandbox.sh --with-model --throwaway-repo OWNER/adlc-e2e-… --keep`, with model and GitHub access.

## Expected Behavior

The gate passes when the pipeline does its part: it either merges, or stops at `pr-ready` with the PR open because the merge needs a person.

## Actual Behavior

`lite_pipeline` FAILs, and the release gate cannot exit 0.

## Environment

- Platform: macOS, Claude Code 2.1.316, plugin from `main` at `d70a235`

## Root Cause

Prior lessons consulted: not run (the bug was diagnosed from the gate's transcript).

BUG-313 (`4634bc9`, #394) put the forge adapter's merge in the deny tier, which is Claude Code's ask list. That made every pipeline merge a person's decision. The gate was written under REQ-669, before that change, and still expected a headless run to merge. The lesson check had the same blind spot: the close-out PR's merge is in the deny tier too, so its lesson can wait on an open branch and never reach `main`. The trailer blame names no REQ for the change: BUG-313 is a bug, not a REQ.

## Resolution

After `/adlc:proceed`, the gate reads the terminal tag that the run's final report leads with. If that tag is `pr-ready` and the PR is open, the gate acts as the operator: it merges the PR with `gh`, then runs `/adlc:wrapup <REQ>`, the close-out the merge owner owes. The lesson check now accepts a new lesson on any remote ref, not only `main`, or a `NO_ENTRY:` line in the proceed or wrapup transcripts. A run that merged by itself passes as before. A PR left open for any other reason still FAILs, and the reason now names the terminal tag.

## Regression Test

Regression tests are off for this project. The gate needs model and GitHub access, so no unit test reaches it. The terminal-tag parse was run against the failing run's own transcript, and it reads `pr-ready`. The full gate re-run is the 6.0.0 release's step 1.

## Files Changed

- `tools/adlc/tests/e2e/plugin-sandbox.sh`: `lite_pipeline` handles a `pr-ready` stop, and the lesson check reads any remote ref

## Deployment

Merged in #426 as `9cd8273`. Not yet confirmed live: the 6.0.0 release run FAILed `lite_pipeline` earlier, on a reused repo (BUG-324), before `/adlc:proceed` ran. It stays open until a gate run reaches the `pr-ready` path. BUG-324's fix (2026-12-17) now refuses a reused repo up front, so the next run on a fresh repo reaches that path.

Confirmed live by the 6.1.0 release gate run of 2026-12-18 (`plugin-sandbox.sh --with-model` on `brettluelling/adlc-e2e-20261218c`, toolkit at `6d20ae5`, macOS), RESULT: PASS, 25 of 25 checks. `lite_pipeline` passed: REQ-752 lane lite stopped at `pr-ready` with PR #1 open, the gate merged it as the operator, and `/adlc:wrapup` left a `NO_ENTRY` line. It needed BUG-341's wording fix: the run before it reached the same stop but named the tag mid-sentence.
