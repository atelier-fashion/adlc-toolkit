---
id: TASK-405
title: "Workflow engine: the tier check after each tier group of the serial Phase 4"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: [TASK-401]
contracts: [tier-verdict, finding-line-kind, lint-cli, state-integration-branch, tier-check-schema]
tier: 2
---

## Description

BR-9. In `workflows/adlc-sprint.workflow.js`, `implement()` runs one `tierCheck` leaf
after the last task of each tier group, reading its report with the pure
`tierCheckNext`; a `fix` runs one task-implementer fix leaf, at most three check leaves
per tier, then a `blocked` terminal (`tier-check`) that `runReq` returns. The Phase-2
architect prompt names the lint preflight and Shared Contracts.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `TIER_CHECK`, `tierGroups`, `tierCheckNext`, `tierCheckPrompt`, the loop in `implement()`, its caller, the Phase-2 prompt
- `workflows/tests/helpers.test.js` — the pure helpers
- `workflows/README.md` — one paragraph

## Acceptance Criteria

- [ ] `tierCheckNext` is `pass` only on exit 0 with both verdict lines passing; exit 1 with a blocked or fail line is `fix`; everything else `blocked`.
- [ ] `tierGroups` splits a tier-ordered list at each tier change, an untiered plan being one group.
- [ ] `node --test 'workflows/tests/*.test.js'` passes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `workflows/tests/helpers.test.js::tierCheckNext` | yes |
| BR-9 | test-case | `workflows/tests/helpers.test.js::tierGroups` | no |

## Technical Notes

Model it on `fullSuiteGate`/`testsGateNext` (REQ-743): a report is never a pass by
default (LESSON-581), and the cap holds even if a leaf never reaches the engine.
