---
id: TASK-306
title: "State carry-forward and run-outcome telemetry for verdicts"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-304]
---

## Description

Make the verdict record survive every R3 re-record, give the run-outcome line its verdict
counts, and register the new halt token and state key (architecture "State",
"Telemetry", ADR-6).

## Files to Create/Modify

- `tools/delegate/run_outcome.py` — `finding_extras`/`normalize_findings`/`carry_forward` keep `verdict` and `mustFix`; `record-verify` re-attaches verdicts from `arbiter.passes[].verdicts`; `record-harness --fresh` clears `arbiter`; `arbiter_summary()` and an optional `arbiter` object last in `KEYS`; `BLOCKED_REASONS` gains `arbiter-dispute`
- `tools/delegate/check-run-outcomes.sh` — an `Arbiter:` block after `Cross-family:`, printed only when a record has the object
- `tools/adlc/sprint_exec.py` — `arbiter` joins `PRIMARY_OWNED`
- `tools/delegate/tests/test_run_outcome.py` — cases for carry-forward, counts, fresh clear, the token
- `tools/delegate/tests/test_check_run_outcomes.py` (or the existing check-run-outcomes test file) — the new block and byte-identical pre-REQ output

## Acceptance Criteria

- [ ] An R3 re-record with no `verdict` keeps each entry's recorded verdict (dedupe key), and a verdict-only entry is not dropped
- [ ] The run-outcome line carries `arbiter: {passes, upheld, downgraded, refuted, cannotDecide, rejected, skipped}` derived from state when `arbiter` exists, and no `arbiter` key otherwise
- [ ] `check-run-outcomes.sh` output on a pre-REQ log is byte-identical; with an arbiter record it prints the block after the table
- [ ] `--terminal blocked --reason arbiter-dispute` records `blocked_reason: arbiter-dispute`
- [ ] `record-harness --fresh` removes `arbiter`; `sprint_exec`'s close-out keeps the primary path's `arbiter`
- [ ] A pre-REQ state file parses and its line is unchanged

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/delegate/tests/test_run_outcome.py::test_rerecord_keeps_verdict` | yes |
| BR-14 | test-case | `tools/delegate/tests/test_run_outcome.py::test_arbiter_counts_in_line` | yes |
| AC-14 | test-case | `tools/delegate/tests/test_run_outcome.py::test_arbiter_counts_in_line` | no |
| AC-17 | test-case | `tools/delegate/tests/test_run_outcome.py::test_pre_req723_state_line_unchanged` | yes |
| AC-11 | test-case | `tools/delegate/tests/test_run_outcome.py::test_arbiter_dispute_token` | no |

## Technical Notes

- `record-verify` replaces `verify` wholesale; the carry must go through `carry_forward`'s dedupe key, as `disposition` does.
- A verdict's `reason` is free text: redact it like `declineReason`. Evidence tokens are kept verbatim.
- Keep `crossFamily` placement; `arbiter` goes after it, last.
