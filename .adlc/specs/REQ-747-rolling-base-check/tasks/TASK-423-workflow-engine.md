---
id: TASK-423
title: "Workflow engine: base checks after each tier, at Phase-5 entry and at Phase-7 entry"
status: complete
parent: REQ-747
created: 2026-12-16
updated: 2026-12-16
dependencies: [TASK-420]
repo: adlc-toolkit
tier: 1
---

## Description

The `/sprint` workflow engine runs the same checks at the same points (BR-11): a pure
`baseCheckNext`, a `baseCheck` helper with one check leaf and, on a conflict, one
bounded-resolution leaf; called between tiers in `implement()` and in `runReq` before
Phase 5 and before Phase 7.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `BASE_CHECK` schema, `baseCheckNext` (pure, exported), `baseCheckPrompt`, `baseCheckResolvePrompt`, `baseCheck()`; calls in `implement()` and `runReq`
- `workflows/tests/helpers.test.js` — `baseCheckNext` cases, the tier-boundary rule, and that the prompts name the engine from ToolkitRoot

## Acceptance Criteria

- [ ] `node --test workflows/tests/*.test.js` passes
- [ ] `baseCheckNext` returns `blocked` for any exit code whose verdict line disagrees
- [ ] `implement()` runs a check only between tiers, never mid-tier

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `workflows/tests/helpers.test.js::tierBoundaries marks the last task of each tier` | no |
| BR-6 | test-case | `workflows/tests/helpers.test.js::tierBoundaries never marks a mid-tier task` | yes |
| BR-8 | test-case | `workflows/tests/helpers.test.js::baseCheckNext setup-error continues` | yes |
| BR-11 | test-case | `workflows/tests/helpers.test.js::baseCheckNext maps exit and verdict` | no |
| AC-4 | test-case | `workflows/tests/helpers.test.js::baseCheckNext blocked on exit 4` | no |
| AC-6 | test-case | `workflows/tests/helpers.test.js::baseCheckPrompt runs the engine from ToolkitRoot` | no |

## Technical Notes

- Follow `fullSuiteGate` / `testsGateNext` (REQ-743) for shape.
- A `blocked` result returns `blocked(id, 'merge-conflict', …)`; a `setup-error` logs and continues (BR-8).
- Lessons: LESSON-581, LESSON-947.
