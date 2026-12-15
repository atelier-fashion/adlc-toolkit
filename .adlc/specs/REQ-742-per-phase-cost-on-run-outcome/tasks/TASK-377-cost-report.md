---
id: TASK-377
title: "check-run-outcomes.sh --cost: per-phase runs, median and p90 seconds, median tokens"
status: complete
parent: REQ-742
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-376]
---

## Description

Add the `--cost` mode (architecture ADR-7) to the POSIX reader, and pin that the existing
modes print the same output on a log whose lines carry the new objects (BR-11).

## Files to Create/Modify

- `tools/delegate/check-run-outcomes.sh` — `--cost` mode, usage line, header comment
- `tools/delegate/tests/test_check_run_outcomes.py` — the cases below

## Acceptance Criteria

- [ ] `--cost` on a 3-REQ fixture prints median and p90 per BR-7 (10, 20, 40 → 20, 40) and `no data` for an unrecorded phase
- [ ] Only the latest line per REQ counts
- [ ] Median tokens is `-` when no line carries a known total for the phase
- [ ] Summary and `--recurrence` output is byte-identical with and without the new objects on every line
- [ ] Existing tests still pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::TestCost::test_median_and_p90_per_phase` | no |
| BR-11 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::TestCost::test_existing_reports_ignore_the_new_objects` | yes |
| AC-7 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::TestCost::test_existing_reports_ignore_the_new_objects` | yes |
| AC-9 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::TestCost::test_median_and_p90_per_phase` | no |

## Technical Notes

- POSIX `sh` + `awk` only, no `jq`; read the objects by substring as the other blocks do.
- Fixture lines come from `run_outcome.build_record` where possible, so the reader is held to what the emitter writes.
