---
id: TASK-376
title: "run_outcome.py: derive phaseSeconds and phaseAgents, record-phase and record-agent-usage writers"
status: complete
parent: REQ-742
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Teach the emitter the two derived objects and give the engines the two writers they need
(architecture ADR-1 to ADR-4). `build_record` derives `phaseSeconds` from `startedAt` and
`phaseHistory` with the ADR-2 interval rule, falling back to the worktree copy's history
when the primary-path copy has none (ADR-3), and `phaseAgents` from `agentUsage`. Both are
emitted after `elapsed_s` and before `adversary`, as strings, only when non-empty.

## Files to Create/Modify

- `tools/delegate/run_outcome.py` — `phase_seconds()`, `phase_agents()`, the worktree fallback, `KEYS`/`OPTIONAL_KEYS`, `record-phase` and `record-agent-usage` subcommands, `agentUsage` in `RUN_KEYS`, docstring
- `tools/delegate/emit-run-outcome.sh` — pass `record-phase` and `record-agent-usage` through like the other `record-*` subcommands
- `tools/delegate/tests/test_run_outcome.py` — the cases below

## Acceptance Criteria

- [ ] Phases 0–8 completed in order give 9 keys summing to `completedAt(8) − startedAt` within one second
- [ ] Lite skips give no keys 1–3 and still end the next interval; an escalation restarts the cursor at its `at`
- [ ] A repeated Phase 4 completion gives one summed `4` key
- [ ] A backwards interval and a malformed timestamp each drop only their contribution, print one `run-outcome:` stderr line, and exit 0
- [ ] A state with no `phaseHistory` and no `agentUsage` emits the same line as before this change at a fixed `now`
- [ ] A `pr-ready` emit whose primary-path copy lacks `phaseHistory` reads the worktree copy named in `repos`
- [ ] `record-harness --fresh` clears `agentUsage`
- [ ] `record-agent-usage` refuses an invalid entry and writes nothing; `--replace` replaces one agent's entries
- [ ] Existing `test_run_outcome.py` cases still pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_pr_ready_reads_the_worktree_copy` | no |
| BR-2 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_lite_skips_and_escalation` | yes |
| BR-3 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_repeated_completion_is_summed` | no |
| BR-5 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_no_history_line_is_unchanged` | yes |
| BR-6 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_bad_timestamps_drop_one_contribution` | yes |
| BR-8 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_nine_phases_sum_to_the_run` | no |
| BR-10 | test-case | `tools/delegate/tests/test_run_outcome.py::TestAgentUsage::test_fresh_clears_agent_usage` | no |
| BR-11 | test-case | `tools/delegate/tests/test_run_outcome.py::TestAgentUsage::test_phase_agents_encoding` | no |
| AC-1 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_nine_phases_sum_to_the_run` | no |
| AC-2 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_lite_skips_and_escalation` | yes |
| AC-3 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_no_history_line_is_unchanged` | yes |
| AC-4 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_pr_ready_reads_the_worktree_copy` | no |
| AC-5 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_bad_timestamps_drop_one_contribution` | yes |
| AC-6 | test-case | `tools/delegate/tests/test_run_outcome.py::TestAgentUsage::test_fresh_clears_agent_usage` | no |
| AC-8 | test-case | `tools/delegate/tests/test_run_outcome.py::TestPhaseSeconds::test_repeated_completion_is_summed` | no |

## Technical Notes

- Stdlib only. Keep every value a string; the inner keys are `"0"`…`"8"`, `agents`, `tokens`.
- The worktree fallback reads `repos[<primary>].worktree` only when it is an absolute string path; it takes `startedAt` and `phaseHistory` from that copy for `phaseSeconds` alone.
- Warnings go to stderr from `cmd_emit`, never into the line; `build_record` collects them in a list so tests can read them.
- `record-agent-usage` validates `phase` (int 0–8, not bool), `agent` (`^[a-z0-9][a-z0-9._-]{0,63}$`), `tokens` (non-negative int or null).
