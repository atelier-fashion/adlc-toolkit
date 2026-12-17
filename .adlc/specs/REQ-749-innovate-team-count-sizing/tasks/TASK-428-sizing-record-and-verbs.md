---
id: TASK-428
title: "innovate.py sizes the brief: separable criteria, the sizer's reply check, the sizing record, the halts and proceed-instead"
status: complete
parent: REQ-749
created: 2026-12-17
updated: 2026-12-17
dependencies: []
repo: adlc-toolkit
---

## Description

The code half of REQ-749 (architecture items 1 to 8 and ADR-3): `separable_criteria`,
`SIZER_CONTRACT` and `check_sizer_reply`, `sizing_decision`, the verbs `size`,
`size-prompt`, `size-record` and `apply-sizing`, the `sizing` halt, the extended
`brief` answers, the `proceed-instead` status and its effect on `begin` and `preflight`.

## Files to Create/Modify

- `tools/delegate/innovate.py` — vocabularies (`HALT_KEYS`, `ANSWERS`, `STATUSES`), `_record`, `check_answer`, `cmd_halt`, `cmd_answer`, `cmd_begin`, `preflight`, new sizing functions and verbs, the parser and `COMMANDS`
- `tools/delegate/tests/test_innovate_sizing.py` — new test file

## Acceptance Criteria

- [ ] An all-`test:` brief yields `separable: none` and the BR-3 line, and the complete path asks `sizing` even for a keep-all proposal.
- [ ] A `benchmark:` and a `review:` criterion are separable; a `test:` one is not.
- [ ] The benign path records the sizing and prints `halt: none`; `start` then runs with the brief unchanged.
- [ ] A drop of one of three stances prints `halt: sizing` with `apply` offered; `apply-sizing` writes two stances and the brief check passes with `teams: 2`.
- [ ] Every malformed reply of AC-5, AC-6 and AC-16 is recorded `skipped` with its problem, exit 3, and asks nothing beyond BR-3.
- [ ] `proceed-instead` sets status `proceed-instead`, no mark; `guard` does not hold; preflight applies the in-flight check; `begin` then clears the answer and `size` reuses the sizing and asks again.
- [ ] A reused digest dispatches no sizer; a second sizing offers no `apply`; a third prints `sizer: limit` and records `skipped`.
- [ ] `size-prompt` carries `SIZER_CONTRACT` verbatim.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_proceed_instead_leaves_no_mark` | no |
| BR-2 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_benchmark_and_review_are_separable_test_is_not` | no |
| BR-3 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_all_test_criteria_ask_even_a_keep_all_proposal` | no |
| BR-4 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_size_prompt_carries_the_contract` | no |
| BR-5 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_invalid_replies_are_recorded_skipped` | no |
| BR-5 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_benign_path_asks_nothing` | yes |
| BR-6 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_drop_asks_the_sizing_halt_and_apply_writes_two` | no |
| BR-6 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_benign_path_asks_nothing` | yes |
| BR-7 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_apply_reads_back_exactly_the_proposed_stances` | no |
| BR-8 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_proceed_instead_leaves_no_mark` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_second_sizing_offers_no_apply_and_no_third` | no |
| BR-9 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_reuse_after_proceed_instead_asks_again` | yes |
| AC-1 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_all_test_criteria_ask_even_a_keep_all_proposal` | no |
| AC-2 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_benchmark_and_review_are_separable_test_is_not` | no |
| AC-3 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_benign_path_asks_nothing` | yes |
| AC-4 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_drop_asks_the_sizing_halt_and_apply_writes_two` | no |
| AC-5 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_invalid_replies_are_recorded_skipped` | no |
| AC-6 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_invalid_replies_are_recorded_skipped` | no |
| AC-7 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_proceed_instead_leaves_no_mark` | yes |
| AC-8 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_resume_with_unchanged_brief_reuses_and_asks_pending` | no |
| AC-9 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_second_sizing_offers_no_apply_and_no_third` | no |
| AC-13 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_size_prompt_carries_the_contract` | no |
| AC-15 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_reuse_after_proceed_instead_asks_again` | yes |
| AC-16 | test-case | `tools/delegate/tests/test_innovate_sizing.py::test_apply_reads_back_exactly_the_proposed_stances` | no |

## Technical Notes

- Read the brief only through `parse_brief` and `brief_section` (LESSON-716).
- The reply file is model output: read it with `_read_reply`, parse with `parse_json_reply`,
  check every key at every level against a closed set (the REQ-741 dogfood `note` key).
- Every state write through `_update`; nothing printed before the write.
- A halt key `sizing` may be asked while `drafting` or `stopped`, like `brief`.
