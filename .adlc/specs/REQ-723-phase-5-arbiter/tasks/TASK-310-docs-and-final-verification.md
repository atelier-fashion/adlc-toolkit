---
id: TASK-310
title: "Docs and final verification"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-03
dependencies: [TASK-308, TASK-309]
---

## Description

Document the arbiter where REQ-722 documented the cross-family reviewer, and run every
gate on the final tree (LESSON-742).

## Files to Create/Modify

- `CHANGELOG.md` — one bounded REQ-723 entry
- `README.md` — Phase 5 description mentions the arbiter
- `.adlc/context/architecture.md` — the arbiter beside the cross-family reviewer, if REQ-722 is described there
- `.adlc/specs/REQ-723-phase-5-arbiter/architecture.md` — implementation notes recording deviations

## Acceptance Criteria

- [ ] `tools/lint-skills/check.sh`, `sh partials/tests/run.sh`, `node --test 'workflows/tests/*.test.js'` and the sharded `pytest tools` pass on the final tree
- [ ] No sentence states another REQ's progress in time (LESSON-764)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| AC-19 | structural-check | `tools/lint-skills/check.sh`, `partials/tests/run.sh`, workflow tests, `pytest tools` | no |

## Technical Notes

- Shard pytest per test directory, each with a throwaway HOME (USER, LOGNAME, TMPDIR set).
