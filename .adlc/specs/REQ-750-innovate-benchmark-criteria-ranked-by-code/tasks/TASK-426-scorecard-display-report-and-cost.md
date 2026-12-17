---
id: TASK-426
title: "The pick and the report show measured values and sources; the cost counts no comparator without a review criterion"
status: complete
parent: REQ-750
created: 2026-12-16
updated: 2026-12-17
dependencies: [TASK-425]
repo: adlc-toolkit
---

## Description

The display half of REQ-750 (architecture items 6 to 8): the scorecard lines and table
show each measured criterion's raw values beside its ranks, marked `measured`; the report
marks every criterion `measured`, `judged` or `not recorded` and says when no criterion
needed judgement; the cost estimate counts no comparator for a brief with no `review:`
criterion. A recorded scorecard from before this REQ prints and reports without error.

## Files to Create/Modify

- `tools/delegate/innovate.py` — `scorecard_lines`, `scorecard_table`, `_entry_report`, `render_report`, `cost_estimate`, `cmd_cost`
- `tools/delegate/tests/test_innovate_judge.py` — display and report tests (BR-7 to BR-10, AC-6, AC-8)
- `tools/delegate/tests/test_innovate.py` — the cost estimate with and without a review criterion
- `tools/lint-skills/tests/test_innovate_census.py` — the dogfood replay and print check accept `measured` cells and still pass on REQ-741's recorded run (AC-9)

## Acceptance Criteria

- [ ] `scorecard --print` shows every survivor's benchmark value beside its rank, marked `measured`.
- [ ] The report lists each criterion with `measured`, `judged` or `not recorded`, and says no criterion needed judgement when every criterion is measured.
- [ ] `cost` with no `review:` criterion counts no comparator run; with one, the numbers are unchanged.
- [ ] The REQ-741 dogfood scorecard replays, prints and renders a report with no error, its criteria marked `not recorded`, its table rows unchanged.
- [ ] Targeted tests pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_pick_shows_measured_values_beside_ranks` | no |
| BR-8 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_report_after_ship_and_finish` | no |
| BR-8 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_no_review_criterion_needs_no_comparator` | no |
| BR-9 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_dogfood_evidence_scorecard_is_cited` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_recorded_scorecard_without_source_renders_as_recorded` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_innovate.py::test_cost_counts_no_comparator_without_a_review_criterion` | no |
| BR-10 | test-case | `tools/delegate/tests/test_innovate.py::test_cost_counts_the_comparator_when_the_brief_cannot_be_read` | yes |
| AC-6 | test-case | `tools/delegate/tests/test_innovate.py::test_cost_counts_no_comparator_without_a_review_criterion` | yes |
| AC-6 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_no_review_criterion_needs_no_comparator` | no |
| AC-8 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_pick_shows_measured_values_beside_ranks` | no |
| AC-9 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_dogfood_evidence_scorecard_is_cited` | yes |
| AC-9 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_replay_rebuilds_a_scorecard_with_measured_criteria` | no |
| AC-9 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_recorded_scorecard_without_source_renders_as_recorded` | yes |

## Technical Notes

- Never infer a `source` for a criterion that has none (architecture ADR-4).
- Keep the judged and unrecorded table cells byte-identical to ADR-12's, so the census's
  row comparison with `scorecard.txt` holds.
- `cost_estimate(teams, comparator=True)`: keyword argument, so REQ-749's sizing can add
  its own. `cmd_cost` reads the spec at `phase1.head` from the primary repo with
  `_blob_at` and `parse_brief`; an unreadable or unparseable brief counts the comparator.
