---
id: TASK-429
title: "The sizing in the cost halt, the run-outcome innovate object and the innovation report"
status: complete
parent: REQ-749
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-428]
repo: adlc-toolkit
---

## Description

BR-10 to BR-12: `cmd_cost` prints the sizing and the sizer's spent run after the `cost:`
line; `summary` gains `sizing`, `proposedTeams`, `confirmedTeams` and `sizingAnswer`;
`render_report` gains a `## Sizing` section. The state and telemetry docs name the new
status, the `sizing` key and the object's keys.

## Files to Create/Modify

- `tools/delegate/innovate.py` — `cmd_cost`, `SUMMARY_KEYS`, `summary`, `render_report`
- `tools/delegate/tests/test_innovate_sizing.py` — cost, summary and report tests
- `tools/delegate/tests/test_innovate.py` — the keys pins
- `tools/delegate/tests/test_run_outcome.py` — the keys pins
- `proceed/phases-state.md` — the docs
- `proceed/phases-telemetry.md` — the docs

## Acceptance Criteria

- [ ] The `cost` output names the recommendation, the answer and the sizer run spent.
- [ ] A sized and applied run's run-outcome line carries the four fields; the parity tests pin them.
- [ ] A `proceed-instead` state's summary reads `outcome` `proceed-instead`.
- [ ] The report of a sized run has `## Sizing` with every separable criterion and every stance's reason.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_cost_names_the_sizing_and_counts_the_sizer` | no |
| BR-11 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_run_outcome_carries_the_sizing_fields` | no |
| BR-11 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_proceed_instead_outcome_on_the_proceed_line` | yes |
| BR-12 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_report_has_a_sizing_section` | no |
| AC-7 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_proceed_instead_outcome_on_the_proceed_line` | yes |
| AC-10 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_cost_names_the_sizing_and_counts_the_sizer` | no |
| AC-11 | test-case | `tools/delegate/tests/test_run_outcome.py::test_innovate_object_on_line` | no |
| AC-11 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_run_outcome_carries_the_sizing_fields` | no |
| AC-12 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_report_has_a_sizing_section` | no |

## Technical Notes

- REQ-750 owns `cost_estimate` and the `cost:` line: add lines after it, never change it.
- `summary` values are strings, `-` when not recorded; no `status` key.
