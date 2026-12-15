---
id: TASK-360
title: "Run-outcome `adversary` object, the `adversary-questions` token, and the state key's owners"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-359]
---

## Description

Carry the attack onto the run-outcome line and register the new state key and halt
token everywhere they are owned (architecture "Telemetry", ADR-5, ADR-8). The writer
and both readers of the run-outcome object land together (LESSON-729).

## Files to Create/Modify

- `tools/delegate/run_outcome.py` — an optional `adversary` object built from `spec_attack.summary()`, placed first among the optional keys, before `crossFamily`; `RUN_KEYS` gains `specAttack`; `BLOCKED_REASONS` and `normalize_blocked_reason` gain `adversary-questions`
- `tools/delegate/check-run-outcomes.sh` — an `Adversary:` block before `Cross-family:`, printed only when a record has the object
- `tools/adlc/sprint_exec.py` — `specAttack` joins `PRIMARY_OWNED`; `_halt_token` recognises `adversary-questions`
- `tools/delegate/README.md` — the `blocked_reason` list gains `adversary-questions`
- `tools/delegate/tests/test_run_outcome.py` — key order, optional-tail combinations, counts, fresh clear, the token, byte-identical pre-REQ lines
- `tools/delegate/tests/test_check_run_outcomes.py` (or the existing reader test file) — the block, and the Arbiter and Cross-family blocks still read correctly with an `adversary` object present
- `tools/adlc/tests/test_exec_approve.py` — the close-out `ignored` list pinned at `:1067-1073` keeps `specAttack`; the halt token maps, using `exec_helpers.py`'s `blocked()`

## Acceptance Criteria

- [ ] The run-outcome line carries `adversary: {attack, verdict, critical, major, minor, fixed, declined, deferred, openQuestions, revalidations}`, all strings, when the state has `specAttack`, and no `adversary` key otherwise
- [ ] A pre-REQ state produces a byte-identical line
- [ ] With an `adversary` object present, `check-run-outcomes.sh` still prints the Arbiter and Cross-family blocks exactly as before, and its own block only when a record has the object
- [ ] The object has no `status` key and no key that is also a top-level key name
- [ ] `--terminal blocked --reason adversary-questions` records that token; unknown text still maps to `other`
- [ ] `record-harness --fresh` clears `specAttack`; an exec close-out keeps the primary path's `specAttack`

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/delegate/tests/test_run_outcome.py::test_adversary_object_in_line` | yes |
| BR-5 | test-case | `tools/delegate/tests/test_run_outcome.py::test_adversary_questions_token` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_exec_approve.py::test_close_out_keeps_spec_attack` | no |
| AC-11 | test-case | `tools/delegate/tests/test_run_outcome.py::test_adversary_object_in_line` | no |
| AC-6 | test-case | `tools/adlc/tests/test_exec_approve.py::test_halt_token_adversary_questions` | no |

## Technical Notes

- Read the existing `OPTIONAL_KEYS` and `KEYS` tests first: `test_run_outcome.py:70-73` pins `("crossFamily", "arbiter")` and the allowed optional tails. Update them to the new order in this task.
- The awk readers in `check-run-outcomes.sh` take the last `"arbiter":{` with no `{` after it, and scan `"status":"` to the end of the line for the cross-family block. Placing `adversary` first and keeping `status` out of it is what keeps them correct; a test with all three objects present proves it.
- List every top-level key before naming the object's keys, and check none collides.
- The new reader skips an `"adversary":{` inside `crossFamily.repos`, as the arbiter reader does for a repo named `arbiter` (`check-run-outcomes.sh:258-267`); `REPO_ID_RE` admits a repo named `adversary`. Test it.
