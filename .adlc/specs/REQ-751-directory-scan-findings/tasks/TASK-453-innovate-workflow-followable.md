---
id: TASK-453
title: "Make adlc-innovate.workflow.js followable by the validator"
status: complete
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-450]
contracts: [findings-record]
---

## Description

Remove what `findings.md` located as the reason the validator can't follow `workflows/adlc-innovate.workflow.js` (F5), so F6 clears with it. The leading hypothesis is the top-level `return` at lines 256-259 and 285, which `adlc-sprint.workflow.js` does not have.

## Files to Create/Modify

- `workflows/adlc-innovate.workflow.js` — restructure the located construct without changing results (for example an if/else instead of an early top-level return)
- `workflows/tests/innovate.test.js` — add a case proving the refused-isolation path and the normal path return the same objects as before

## Acceptance Criteria

- [ ] A probe build shows neither F5 nor F6, or `findings.md` records why the cause could not be found and the appeal note says so — pending orchestrator portal check; `docs/directory-submission.md` carries the appeal note for F5 and F6 in case the probe still shows them
- [x] `node --test workflows/tests/*.test.js` passes, including the stripped copy in a built tree
- [x] `args.teams` and `args.agentNamespace` still appear in the script (`test_innovate_skill_text.py:754-756`)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `workflows/tests/innovate.test.js` | yes |
| AC-1 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_finding_located` | no |

## Technical Notes

The workflow runtime runs the body as an AsyncFunction, where a top-level `return` is legal, so the change is for the static validator only. Keep the `if (typeof module !== 'undefined')` export guard; sprint has the same one and passes.

## Implementation record

- `findings.md` located F5 at line 285, the shorthand `return { results };`, alone; the refusal return at 256-259 is not it, and `adlc-sprint.workflow.js`'s spelled-out `return { results: closed };` is not flagged. The final return is now `return { results: results };`, the same object. The early refusal return and the export guard are unchanged.
- `workflows/tests/innovate.test.js`: "REQ-751: the refused path and the normal path return the same objects as before" asserts the exact objects on both paths (`{ results: [...] }`, key for key, and `{ refused: ... }` with no dispatch).
- Tests: `node --test workflows/tests/*.test.js` 236 passed in the source tree, and again in a built tree with the suites copied beside the built workflows (the sprint workflow is the comment-stripped copy there); `test_innovate_skill_text.py` 22 passed.
