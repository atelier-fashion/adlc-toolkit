---
id: TASK-448
title: "The workflow engine runs one `adlc phase` leaf per boundary, on Haiku"
status: complete
parent: REQ-748
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-446]
repo: adlc-toolkit
---

## Description

`markPhase` and the per-task `phase4` state leaf each run one `adlc phase` fence
(`end N --engine workflow --usage -`, `task-done TASK --engine workflow`) with
`model: 'haiku'`, instead of a model-written state edit or two wrapper calls.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `markPhasePrompt`, `markPhase`, `phase4StatePrompt` and its leaf.
- `workflows/tests/helpers.test.js` — the boundary leaves' prompts and tier.
- `workflows/tests/README.md` — the coverage row.

## Acceptance Criteria

- [ ] Each phase boundary and each task completion dispatches one I/O leaf, with `model: 'haiku'`, whose prompt runs `adlc phase`.
- [ ] No boundary leaf runs the base check.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `workflows/tests/helpers.test.js::REQ-748 boundary leaves` | no |
| AC-5 | test-case | `workflows/tests/helpers.test.js::REQ-748 boundary leaves` | no |
| AC-8 | test-case | `workflows/tests/helpers.test.js::REQ-748 no base check in a boundary leaf` | yes |

## Technical Notes

The prompt is built only from the REQ id, the repo records and script data, so a
resume replays it byte-identically.
