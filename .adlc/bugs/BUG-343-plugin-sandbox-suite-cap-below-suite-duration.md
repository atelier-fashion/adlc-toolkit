---
id: BUG-343
title: "plugin-sandbox.sh caps each symlink-only suite at 30 minutes, and the Python suite takes hours, so suite_pytest always fails at exit 124"
status: resolved
severity: medium
created: 2026-12-18
updated: 2026-12-18
component: "tools/adlc/tests/e2e"
domain: "release"
stack: ["sh"]
concerns: ["release-gate", "timeout"]
tags: [plugin-sandbox, suite-pytest, timeout, release-gate]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: "The cap only shows on a multi-hour suite run; plugin-sandbox.selftest.sh covers the option parsing it shares with the other options, and the next gate run is the check."
---

## Description

The 6.1.0 release gate (2026-12-18) failed
`symlink_only_regressions.suite_pytest: python3 -m pytest tools -q: exit 124`. Its log
ends at 11% with `e2e-launch: python3 timed out after 1800s`. The case runs each suite
under `E2E_TIMEOUT=1800`, and at 6.1.0 the Python suite has 10,203 tests and runs for
hours; the same 11% after 30 minutes is what it reaches on Linux. It cannot pass.

## Reproduction Steps

1. `sh tools/adlc/tests/e2e/plugin-sandbox.sh --case symlink_only_regressions`
2. `suite_pytest` fails at exit 124 after 30 minutes.

## Expected Behavior

The cap is above the suite's run time, can be set, and a suite cut off by it is reported
as cut off, not as an exit code.

## Actual Behavior

A fixed 30-minute cap, reported as `exit 124`.

## Environment

- toolkit 6.1.0 release branch, macOS and Linux alike

## Root Cause

The cap was set when the suite took minutes, and the README still said the offline
checks take about 10 minutes. The suite grew; its exec-engine tests take several seconds
each, most of it in BUG-344's repeated hashing.

## Resolution

- `--suite-timeout-min N` sets the cap for each of the four suites, default 360, refused
  unless a whole number above 0.
- A suite still running at the cap fails as `still running at the N-minute cap
  (--suite-timeout-min)` with its log's last line.
- The e2e README's time estimate and `RELEASING.md` say a run takes hours.

## Regression Test

None; see `regression_waiver`. `plugin-sandbox.selftest.sh` passes with the new option.

## Files Changed

- `tools/adlc/tests/e2e/plugin-sandbox.sh`, `tools/adlc/tests/e2e/README.md`, `RELEASING.md`

## Deployment

Confirmed by the 6.1.0 release gate run of 2026-12-18 (`plugin-sandbox.sh --with-model` on `brettluelling/adlc-e2e-20261218c`, toolkit at `6d20ae5`, macOS), RESULT: PASS, 25 of 25 checks: `suite_pytest` passed under the new default cap, 9,991 passed and 266 skipped in 1:43:50.
