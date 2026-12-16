---
id: TASK-379
title: "Exec engine: per-phase session usage from the transcript, declared by exec.usage_transcript"
status: complete
parent: REQ-742
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-376]
---

## Description

Read the exec session's own token usage from its transcript and record it per phase
(architecture ADR-6), for adapters that declare `exec.usage_transcript` (Claude Code).

## Files to Create/Modify

- `tools/adlc/usage_record.py` — new: bind the transcript by session id, read usage records, dedupe by message id, attribute to phases by the ADR-2 interval rule
- `tools/adlc/harness_adapter.py` — validate the optional `exec.usage_transcript` block
- `harness/claude.yml` — declare `usage_transcript`
- `tools/adlc/sprint_exec.py` — at each terminal, before `_emit`, read usage and run `record-agent-usage --replace session`
- `tools/adlc/tests/test_usage_record.py` — new: synthetic transcript fixtures

## Acceptance Criteria

- [ ] A transcript with repeated message ids counts each id once
- [ ] Records are attributed to the phase whose interval holds their timestamp; records after the last completion are not attributed
- [ ] A transcript that is absent, a link, or outside the root writes nothing and never raises into the engine
- [ ] The adapter validator refuses a malformed `usage_transcript` block and accepts claude.yml
- [ ] The exec suites pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/adlc/tests/test_usage_record.py::TestUsageRecord::test_attributes_by_phase_interval` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_usage_record.py::TestUsageRecord::test_engine_records_session_usage_at_terminal` | no |

## Technical Notes

- Reuse `session_record.open_bound` and `SESSION_ID_RE`; never find a transcript by time.
- Import the interval rule from `run_outcome.py` by path (as `spec_attack.py` does) so both engines share one rule.
- Usage is telemetry: wrap the read so no exception reaches the engine's terminal path.
