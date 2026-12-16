---
id: BUG-338
title: "The id-alloc test harness assumes `git init --bare` points HEAD at main, so its checks fail wherever git's default branch is master or unset"
status: open
severity: low
created: 2026-12-16
updated: 2026-12-16
component: "partials/tests"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["test-reliability", "portability"]
tags: [id-alloc, id-recheck, test-harness, init-defaultbranch, ls-remote, cloud-session]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

`partials/tests/id-alloc.test.sh` builds a bare "remote" with `git init --bare`, then
pushes its seed commit with `git push origin HEAD:main`. The bare repository's `HEAD`
points at whatever git's `init.defaultBranch` is: `refs/heads/master` when it is unset
or `master`. `main` then exists but `HEAD` names a branch that does not.

`partials/id-alloc.sh` (line 263 at `4cf9e47`) finds the remote tip with
`git ls-remote origin HEAD`. Against such a remote it prints nothing, so the
git-transport scan finds no tip, falls back, and warns that the merged-artifact scan
could not run. Every check that depends on that scan then fails.

The harness is the defect, not `id-alloc.sh`: a forge remote's `HEAD` always names its
default branch. `partials/tests/exec-engine.test.sh` already pins
`init.defaultBranch = main` in its own `$HOME/.gitconfig`, and
`cross-family-review.test.sh` passes `-c init.defaultBranch=...`; `id-alloc.test.sh`
does neither.

## Reproduction Steps

1. In an environment where `git config --get init.defaultBranch` prints nothing (as in
   Claude Code cloud sessions), run `bash partials/tests/id-alloc.test.sh`.
2. Run it again with
   `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=main`.

## Expected Behavior

The harness's result does not depend on the machine's git defaults.

## Actual Behavior

Step 1 prints 21 `FAIL:` lines, for example `recheck collision returns 1 (expected '1',
got '0')` and `recheck collision renumber command (got: WARNING: merged-artifact scan
could not run ...)`. Step 2 prints 3: the two-clone race checks (`two-clone race
distinct 100/101`, `missing req/101 ref`, `ASSUME two-clone race 1/2`), which fail for
another reason that this report does not cover.

Combined with BUG-337, these failures read as `NEW` in every REQ-743 test gate run in
such an environment.

## Environment

- Platform: any machine whose git default branch is `master` or unset; seen in Claude
  Code cloud sessions
- Version: adlc-toolkit `main` at `4cf9e47`

## Evidence

- Reproduced in this session at `4cf9e47`: 21 failures without the setting, 3 with it.
- REQ-747's session hit the same failures (33 across the id-alloc and id-recheck
  harnesses and both shells), and REQ-746's session reports them failing on a clean
  `origin/main` too.
- Attribution: this checkout is shallow, so `git blame` cannot reach the commit that
  introduced the harness's bare-remote setup. Left `attribution: none`.

## Root Cause

(filled during investigation; the likely fix is to give each bare remote a `HEAD` that
names `main`, for example `git init --bare --initial-branch=main` or
`git symbolic-ref HEAD refs/heads/main`, or to pin `init.defaultBranch` for the whole
harness as `exec-engine.test.sh` does. Check `id-recheck-rewrite.test.sh` and the other
harnesses that create bare remotes for the same pattern.)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
