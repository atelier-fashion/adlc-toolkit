---
id: TASK-425
title: "Code ranks benchmark and test criteria from the record; the comparator's reply narrows to review criteria"
status: complete
parent: REQ-750
created: 2026-12-16
updated: 2026-12-16
dependencies: []
repo: adlc-toolkit
---

## Description

The scorecard engine half of REQ-750 (architecture items 1 to 5): criteria carry a
`source`, measured criteria are valued and ordered by code from `gateResults`, the reply
check refuses a value or order for a measured criterion, a survivor missing a benchmark
value refuses the build, and a brief with no `review:` criterion builds its scorecard with
no comparator reply.

## Files to Create/Modify

- `tools/delegate/innovate.py` — `brief_criteria`, `measured_orders`, `check_score_reply(..., measured=)`, `build_scorecard(..., measured=)`, `_brief_criteria`, `cmd_scorecard` (no-input path, BR-5 refusal)
- `tools/delegate/tests/test_innovate_judge.py` — scorecard tests for BR-1 to BR-6, BR-10's build, AC-1 to AC-6

## Acceptance Criteria

- [ ] A `lower-is-better` benchmark orders values 12, 9, 30 as 9, 12, 30; `higher-is-better` as 30, 12, 9.
- [ ] Equal values share a group and equal points from that criterion.
- [ ] A reply valuing or ordering a `benchmark:` or `test:` criterion exits 3 with a problem naming the criterion, and records nothing.
- [ ] A reply covering only `review:` criteria is recorded with both measured and judged orders; criteria carry `source`.
- [ ] A survivor missing a benchmark value refuses the build (exit 2), naming the entry and the benchmark and the stop, and records nothing; a complete record builds (benign).
- [ ] A brief with no `review:` criterion builds the scorecard without `--input`, and refuses `--input`.
- [ ] A criterion list without `source` (a recorded scorecard's) builds exactly as before.
- [ ] Targeted tests pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_benchmark_criterion_is_ordered_by_recorded_value` | no |
| BR-1 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_directions_are_read_from_the_brief_at_the_gate_base` | yes |
| BR-2 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_equal_benchmark_values_share_a_group` | no |
| BR-3 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_reply_ranking_a_measured_criterion_is_refused` | yes |
| BR-4 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_review_only_reply_records_measured_and_judged_orders` | no |
| BR-5 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_missing_benchmark_value_refuses_the_build` | yes |
| BR-6 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_review_only_reply_records_measured_and_judged_orders` | no |
| BR-10 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_no_review_criterion_needs_no_comparator` | no |
| BR-10 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_review_criterion_still_needs_the_reply` | yes |
| AC-1 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_benchmark_criterion_is_ordered_by_recorded_value` | no |
| AC-2 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_equal_benchmark_values_share_a_group` | no |
| AC-3 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_reply_ranking_a_measured_criterion_is_refused` | yes |
| AC-4 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_review_only_reply_records_measured_and_judged_orders` | no |
| AC-5 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_missing_benchmark_value_refuses_the_build` | yes |
| AC-6 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_no_review_criterion_needs_no_comparator` | no |

## Technical Notes

- Read the brief at the gate commit with `parse_brief` (LESSON-716); never a second parser.
- Build the record in tests through the gate's `entry-check` (the fixture `Run` does), so
  `gateResults` has the writer's shape (LESSON-963). For AC-1's three values use `Run`'s
  benchmark files or `measured_orders` directly with entries shaped like `judge_entry`'s.
- A recorded benchmark value is `int` or `float` (`innovate_gate.benchmark_value`); treat a
  `bool`, a non-finite float or any other type as missing.
- `COMPARATOR` in the judge tests covers every criterion today: it becomes review-only, and
  the existing tests' expected orders and totals stay the same because the fixture's
  benchmark values (minimal 10.0, ideal 5.0) and one acceptance group already match the
  comparator's orders.
