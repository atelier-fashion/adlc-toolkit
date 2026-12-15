---
id: TASK-394
title: "Workflow engine: targeted mode in its prompts and the full-suite gate before Phase 6"
status: complete
parent: REQ-743
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-392]
---

## Description

In `workflows/adlc-sprint.workflow.js`, name targeted mode in the implement and fix
prompts, and add `fullSuiteGate()` between `verify()` and `openPRs()`: an I/O leaf runs
the gate fence, the pure `testsGateNext()` maps its exit to `pass`, `fix` or `blocked`,
`fix` runs one `task-implementer` leaf with the new failures, and the loop is capped.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `TESTS_GATE` schema; `testsGatePrompt`, `testsGateFixPrompt`; pure `testsGateNext` in the PURE section and exported; `fullSuiteGate`; the call between `verify` and `openPRs`; targeted mode in `implementPrompt`, `fixFindingsPrompt`, `fixPassTwoPrompt`
- `workflows/tests/helpers.test.js` — `testsGateNext` cases; the gate's call sits after `verify(` and before `openPRs(` in the source
- `workflows/README.md` — one line on the gate

## Acceptance Criteria

- [ ] `testsGateNext` maps exit 0 to `pass`, 1 to `fix`, 3 to `blocked`, and anything else (2, missing) to `blocked`
- [ ] The gate runs after `verify()` and before `openPRs()`; a `blocked` result returns `blocked(id, 'test-failures', …)` and opens no PR
- [ ] The loop runs at most three gate leaves
- [ ] `node --test workflows/tests/*.test.js` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `workflows/tests/helpers.test.js` (test `REQ-743: the full-suite gate runs between verify and openPRs`) | no |
| BR-11 | test-case | `workflows/tests/helpers.test.js` (test `REQ-743: testsGateNext`) | yes |
| BR-5 | test-case | `workflows/tests/helpers.test.js` (test `REQ-743: implement and fix prompts name targeted mode`) | no |
| AC-9 | test-case | `workflows/tests/helpers.test.js` (test `REQ-743: the full-suite gate runs between verify and openPRs`) | no |

## Technical Notes

- The workflow script has no filesystem: the gate fence runs inside an agent leaf, which
  reports the fence's exit code and output verbatim in `TESTS_GATE`.
- A leaf that throws or returns null counts as `blocked` (never a pass).
