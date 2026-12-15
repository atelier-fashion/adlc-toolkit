---
id: TASK-380
title: "Docs: agentUsage in the state schema, phaseSeconds in the telemetry companion, architecture and changelog"
status: draft
parent: REQ-742
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-376, TASK-377, TASK-378, TASK-379]
---

## Description

Write the new key and the new line objects into the documents readers use.

## Files to Create/Modify

- `proceed/phases-state.md` — `agentUsage` paragraph: shape, writers, absent meaning, `--fresh`
- `proceed/phases-telemetry.md` — R5: the line carries `phaseSeconds`/`phaseAgents`, derived, nothing passed
- `.adlc/context/architecture.md` — the run-outcome bullet names the two objects and `--cost`
- `tools/delegate/README.md` — `record-phase`, `record-agent-usage`, `--cost`
- `CHANGELOG.md` — Unreleased entry

## Acceptance Criteria

- [ ] `tools/lint-skills` passes
- [ ] `tools/delegate/tests/test_run_outcome_docs.py` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-5 | structural-check | `tools/lint-skills`: all checks over `proceed/phases-state.md`, `proceed/phases-telemetry.md` | no |

## Technical Notes

- Keep the companions' "no fence runs on reading" wording; add no fence.
