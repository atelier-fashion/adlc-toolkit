---
id: BUG-342
title: "/adlc:template-drift can skip Step 0a's baseline fence and compare with a loop of its own, so its report names no baseline"
status: resolved
severity: medium
created: 2026-12-18
updated: 2026-12-18
component: "template-drift"
domain: "template-drift"
stack: ["markdown"]
concerns: ["baseline", "release-gate", "model-compliance"]
tags: [template-drift, step-0a, baseline, plugin-route, plugin-sandbox]
introduced_by: []
attribution: none
regression_tests: ["tools/lint-skills/tests/test_report_opening_text.py::test_bug342_template_drift_runs_step_0a_next_and_opens_its_report_with_the_baseline"]
regression_waiver: ""
---

## Description

The 6.1.0 release gate (2026-12-18) failed `test_release_update.template_drift_skill_run`:
no tool result in the `/adlc:template-drift` run printed `baseline: adlc plugin 6.0.3-e2e`.
The run (3 turns, $0.15) ran an adapted copy of the context fence, then a comparison loop
it wrote itself over the toolkit's templates, and reported. It never ran Step 0a, and its
report had no baseline line. The fence itself is sound: the gate's direct run of it,
`template_drift_baseline_fence`, passed in the same run.

## Reproduction Steps

1. Run `plugin-sandbox.sh --with-model` on 6.1.0 before this fix.
2. List the tool calls in `logs/test_release_update-drift.jsonl`: two Bash calls, neither
   Step 0a's fence.

## Expected Behavior

Step 0a's fence runs before any comparison, and the report opens with the baseline it
printed.

## Actual Behavior

The skill compared files against a root nobody checked and reported without a baseline,
the failure Step 0a exists to prevent (BUG-204).

## Environment

- toolkit 6.1.0 release branch (`557c619`), plugin route, Claude Code on macOS, the model
  Claude Code defaults to

## Root Cause

Step 0a says to run its fence first, but it sits after the context fence, the input and
the prerequisites, and nothing after the context fence pointed at it. Step 5 sends the
model to a reference file for the report's shape, so a model that wrote its report from
the skill's own text saw no requirement that the report carry a baseline.

## Resolution

- The context fence's last line prints that the next call is Step 0a's fence and that the
  report opens with its baseline, so the instruction is in the first tool result.
- The Context section says the next Bash call is Step 0a's fence, run as written.
- Step 5 says the report's first line under its title is the `baseline:` line as printed,
  and that a run with no such line in its tool output has skipped Step 0a and must run it
  before reporting.

Confirmed only by a live gate run: the next `plugin-sandbox.sh --with-model` run's
`template_drift_skill_run` is that check.

## Regression Test

`test_bug342_template_drift_runs_step_0a_next_and_opens_its_report_with_the_baseline`
pins the three texts.

## Files Changed

- `template-drift/SKILL.md`
- `tools/lint-skills/tests/test_report_opening_text.py`

## Deployment

Confirmed live by the 6.1.0 release gate run of 2026-12-18 (`plugin-sandbox.sh --with-model` on `brettluelling/adlc-e2e-20261218c`, toolkit at `6d20ae5`, macOS), RESULT: PASS, 25 of 25 checks. `template_drift_skill_run` passed, and passed in the run before it too: the skill ran Step 0a and printed `baseline: adlc plugin 6.1.1-e2e`.
