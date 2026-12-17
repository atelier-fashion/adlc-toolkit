---
id: TASK-427
title: "The comparator's reply contract covers review criteria only, word for word in its agent file and its prompt"
status: complete
parent: REQ-750
created: 2026-12-16
updated: 2026-12-16
dependencies: [TASK-425]
repo: adlc-toolkit
---

## Description

The text half of REQ-750: the comparator agent and the compare step's prompt carry one
narrowed reply contract, word for word, between `<!-- comparator-reply-contract -->`
markers; the compare step passes only `review:` criteria and skips the dispatch when there
are none; SKILL.md's step 11 and resume table and the cost step say the same. A lint test
pins the contract in both files.

## Files to Create/Modify

- `agents/comparator.md` — the narrowed contract and judging rules: `review:` criteria only; benchmark and test evidence remain readable context
- `innovate/references/teams-and-pick.md` — "The compare": the contract word for word, review criteria only, no dispatch without one
- `innovate/SKILL.md` — step 11 and the resume table's `compare` row
- `innovate/references/setup-and-gate.md` — "The cost": no comparator counted without a review criterion
- `tools/lint-skills/tests/test_innovate_agents.py` — the contract is identical in both files and says review only
- `tools/lint-skills/tests/test_innovate_skill_text.py` — the compare step runs `scorecard` without `--input` when no criterion is `review:`

## Acceptance Criteria

- [ ] Both files hold the same contract block, byte for byte, and the lint test fails when one changes.
- [ ] The contract says the reply covers only `review:` criteria and that code refuses a value or order for a `benchmark:` or `test:` criterion.
- [ ] The compare step names the no-comparator path, and the lint test pins it.
- [ ] `tools/lint-skills` passes; `python3 tools/adlc/fence_census.py --check` passes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_comparator_reply_contract_is_review_only_and_shared` | yes |
| BR-10 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_compare_skips_the_comparator_without_a_review_criterion` | no |
| AC-7 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_comparator_reply_contract_is_review_only_and_shared` | yes |

## Technical Notes

- The comparator still reads every entry's gate results and benchmark values as context for
  a `review:` judgement, and may cite them (`bench:<name>`); it only no longer values or
  orders a measured criterion.
- Any change to a fenced block shifts `fence_census` counts: run `--check` and update the
  census only if a fence was added or changed.
