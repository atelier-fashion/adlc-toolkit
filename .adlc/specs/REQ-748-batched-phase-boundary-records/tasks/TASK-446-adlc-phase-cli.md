---
id: TASK-446
title: "`adlc phase`: one CLI call performs every record due at a boundary"
status: complete
parent: REQ-748
created: 2026-12-17
updated: 2026-12-17
dependencies: []
repo: adlc-toolkit
---

## Description

Add `tools/adlc/phase_cmd.py` and its `phase` row in `SUBCOMMANDS`
(`tools/adlc/adlc.py`). The verbs `start`, `end`, `task-start`, `task-done`,
`carry` and `terminal` perform the records `architecture.md`'s verb table lists,
in that order, through the existing writers (`emit-run-outcome.sh`,
`lessons.py log-line`) and an in-process atomic write for the Gate Protocol and
`phase4` fields.

## Files to Create/Modify

- `tools/adlc/phase_cmd.py` — new: the verbs, the state-copy resolution, the
  already-recorded and gate checks, `name=value` output.
- `tools/adlc/adlc.py` — the `phase` row in `SUBCOMMANDS`, a lazy-import handler.
- `tools/adlc/tests/test_phase_cmd.py` — new: unit and fixture tests.
- `tools/adlc/README.md` — the `phase` command's entry.

## Acceptance Criteria

- [ ] Each verb's records match a fixture run through today's separate writers, as parsed JSON and log line, ignoring timestamps.
- [ ] `start 5` on a state at phase 4 exits non-zero, prints the STOP message and changes no byte of either copy.
- [ ] A run-outcome write that fails inside `end 3` prints its `run-outcome:` line, the gate still advances, and the call exits 0.
- [ ] `end 3` repeated on a state that records it changes nothing and exits 0.
- [ ] `phaseSeconds` from a state written by `adlc phase` with a fixed clock equals today's.
- [ ] `--engine workflow` writes only `agentUsage` and `phaseHistory` (or the `phase4` append) and never checks the gate.
- [ ] A scripted 8-task full-lane run makes one call per transition and per task start and completion, and the test counts them.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_end_matches_separate_writers` | no |
| BR-2 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_gate_violation_writes_nothing` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_failed_run_outcome_write_continues` | no |
| BR-5 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_runs_installed_writers` | no |
| BR-6 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_prints_name_value_lines` | no |
| BR-9 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_repeat_is_noop` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_phase_seconds_unchanged` | no |
| AC-1 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_end_matches_separate_writers` | no |
| AC-2 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_gate_violation_writes_nothing` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_failed_run_outcome_write_continues` | no |
| AC-4 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_eight_task_run_call_count` | no |
| AC-6 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_repeat_is_noop` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_phase_cmd.py::test_phase_seconds_unchanged` | no |

## Technical Notes

Stdlib only; lazy import from `adlc.py` like every other handler. The wrapper is
run as `sh <root>/tools/delegate/emit-run-outcome.sh …` with the CLI's root from
`toolkit_root.toolkit_root()`. Tests set `ADLC_RUN_OUTCOMES_LOG` to a temp file.
