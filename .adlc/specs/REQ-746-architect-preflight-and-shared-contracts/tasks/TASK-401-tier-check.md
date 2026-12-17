---
id: TASK-401
title: "task_lint.py tier-check: spelling variants of Shared Contracts values in the branch's added lines"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: [TASK-400]
contracts: [tier-verdict, finding-line-kind, lint-cli]
tier: 1
---

## Description

Add the `tier-check` verb to `tools/adlc/task_lint.py` as architecture.md "Tier check
(BR-8)" describes: added lines of `git diff <merge-base>..HEAD` against
`origin/<integration-branch>`, outside `.adlc/specs/`, literal extraction, `norm`, the
exact-value exemption, VARIANT (blocking) and ADVISORY lines, and exit 0, 1 or 2.

## Files to Create/Modify

- `tools/adlc/task_lint.py` — the `tier-check` verb
- `tools/adlc/tests/test_task_lint_tier.py` — real git repos in `tmp_path`

## Acceptance Criteria

- [ ] A committed `"major"` where the contract lists `Major` exits 1 with a VARIANT line naming file and line.
- [ ] `"major"` does not block when another contract lists `major`; a variant written under `.adlc/specs/` does not block.
- [ ] `blocked_reason` blocks against `blocked-reason`; a plural `Majors` blocks against `Major`.
- [ ] A near miss (`Majr`) in a producer's file is ADVISORY and exits 0.
- [ ] No Shared Contracts section, or `None`, exits 0; an unresolvable base exits 2.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_task_lint_tier.py::test_case_variant_blocks` | no |
| BR-8 | test-case | `tools/adlc/tests/test_task_lint_tier.py::test_exact_value_of_another_contract_passes` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_task_lint_tier.py::test_case_variant_blocks` | no |
| AC-7 | test-case | `tools/adlc/tests/test_task_lint_tier.py::test_exact_value_of_another_contract_passes` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_task_lint_tier.py::test_spec_dir_lines_are_skipped` | yes |

## Technical Notes

- Run git with `subprocess.run([...], cwd=root)`, never a shell string. The merge-base is
  `git merge-base origin/<b> HEAD`; a failure is exit 2.
- Parse the diff with `--unified=0 --no-color --no-ext-diff` and track `+++ b/<path>` and
  `@@ … +<start>` to number added lines.
- Levenshtein over normalised strings is a small DP; skip literals longer than 80 chars.
