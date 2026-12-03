---
id: TASK-323
title: "Fill Copilot's deny_under_allow records from copilot.json; README, header, OQ-1, dogfood.md, ASSUME-014; full test run"
status: complete
parent: REQ-732
created: 2026-12-03
updated: 2026-12-03
dependencies: [TASK-321, TASK-322]
repo: adlc-toolkit
---

## Description

Write every record and every prose fact from the committed `copilot.json`, never from the spec's Description table or a hand-read log (BR-9, BR-13 to BR-16). Then run the full test suite and lint (AC-14).

## Files to Create/Modify

- `harness/copilot.yml`
  - **`capabilities.deny_under_allow`**, filled from the committed result:
    - `prefix` from `deny-under-allow`, `git-c` from `wrapped-allow`, `env-prefix` from `env-prefix-under-deny`.
    - Each takes that sub-result's `pass` or `fail`, the file's exact `harness_version` string, and `source: probe`.
    - A shape whose sub-result is not `pass` or `fail`, and `shell-opener`, stays `unverified` with `harness_version: unverified`.
  - **Header** (BR-15): drop "no copilot binary was available". Name the version and the result file the records come from.
  - **Comments and `fidelity_notes`** that cite OQ-8/OQ-9 as open are rewritten to the observed results. The omissions themselves stay.
  - `capabilities.subagent_start_hook` stays `"no"`.
- `harness/copilot/rendered/*`: regenerate with `adlc harness render --write-goldens`. Expect no change from the records, because the omissions are held by `never_restore`.
- `README.md`, Copilot section (about lines 595-640):
  - **The "What is lost on Copilot CLI" table and Declared residuals** state each BR-13 result with its version:
    - chains, `$(…)` and redirects prompt;
    - backticks are blocked;
    - the partial-sourcing fence prompts in every spelling tried, so the broad-spelling remedy is ineffective on Copilot;
    - an env prefix gets past a deny under an allow.
  - Each row the committed result decides loses its "unverified"; a row it does not decide keeps it.
  - **`RESIDUAL_STATEMENTS` tokens** must all survive in the block: `unverified`, `env-prefix`, `shell-opener`, `` `;` ``, `` `&&` ``, `` `$()` ``, "the allowlist is not the gate", `REQ-659`. Never write "chained-command matching is verified".
  - **The BR-14 warning**: do not answer "Yes, and don't ask again" for `git push`, `git reset`, `git clean`, `git branch`, `gh pr`, `gh release`, `rm` or `terraform`, with the reason.
  - **The printed-line description** names the one `read(<ToolkitRoot>/**)` allow.
  - **Stale sentences**: fix "no run has happened yet", and "No probe result: copilot.json does not exist" (about line 378).
- `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/requirement.md`
  - OQ-1 is checked and answered: `sessionStart` injects ETHOS once, through `additionalContext` (BR-15).
  - Fix the stale "OQ-1 and OQ-2 stay open" line.
- `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md`: the `gh pr merge` sentence in "One-way moves" says that a multi-token deny was observed to hold for `git push --force` (with the version), and that `gh` was not tested (BR-16).
- `.adlc/knowledge/assumptions/ASSUME-014-copilot-matches-multi-token-shell-patterns.md`: update from `multi-token-deny-under-allow`'s committed reading.
- `tools/adlc/tests/test_harness_copilot_render.py` (or `test_harness_adapters.py`): AC-9's committed-data test. Each copilot record's `result` and `harness_version` equal the committed `copilot.json`'s mapped sub-result, and the test fails on a mismatch.

## Acceptance Criteria

- [ ] AC-9:
  - `harness/copilot.yml` loads.
  - Each record's `result` and `harness_version` equal the committed `copilot.json`.
  - TASK-321's check fails on a `pass`/`fail` record with no matching sub-result.
- [ ] AC-12:
  - The README's Copilot loss table and residuals hold each BR-13 result with its version.
  - The BR-14 warning is present.
  - `harness-loss-table` passes.
- [ ] AC-13: the `harness/copilot.yml` header, REQ-656's OQ-1 and `dogfood.md` read as BR-15 and BR-16 state.
- [ ] AC-14:
  - `pytest tools/adlc/tests tools/lint-skills/tests` passes, sharded per test directory as the memory note on full test runs says.
  - `sh tools/lint-skills/check.sh` is clean.
  - Fence census goldens are regenerated if any partial gained a command (expected: none).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_copilot_records_equal_committed_result` | no |
| BR-13 | test-case | `tools/lint-skills/check.sh` (`harness-loss-table`) | no |
| BR-13 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_readme_loss_block_states_the_measured_results` | no |
| BR-14 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_readme_warns_against_dont_ask_again` | no |
| BR-15 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_copilot_header_names_probe_result` | no |
| BR-16 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_dogfood_gh_sentence_corrected` | no |
| AC-9 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_copilot_records_equal_committed_result` | no |
| AC-12 | test-case | `tools/lint-skills/check.sh` (`harness-loss-table`) | no |
| AC-13 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_copilot_header_names_probe_result` | no |
| AC-14 | test-case | `pytest tools/adlc/tests tools/lint-skills/tests` (sharded) and `sh tools/lint-skills/check.sh` | no |

## Technical Notes

**Version string.** Copy `harness_version` verbatim, including any trailing period. `probe_record_problem` compares it exactly.

**Basis.** A `pass` whose sub-result records `basis: default-allow` is a valid record (equality holds), but `restore_ok` will not read it as a pass at the printed scope (REQ-725 BR-18). Note the basis in a yml comment.

**Test runs.** Full test runs take over an hour in a single process, so shard per test directory. If any partial gained a command, also regenerate the fence census goldens.

**Commits.** One commit per PR at merge time (squash). Intermediate commits on the branch are fine.

**Carried over from TASK-321 (commit 8cd06e1):**
- `harness_doctor.deny_under_allow_status` (about line 210) reports a `fail` record as `unverified`. Make it report `fail`, and test it.
- `test_harness_adapters.py::test_unverified_records_are_not_checked_but_a_pass_is` matches the literal `prefix: {mechanism: deny, result: unverified`. Update it when the records are filled.
