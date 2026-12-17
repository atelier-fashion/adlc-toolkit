---
id: TASK-433
title: "The workflow engine dispatches the routed panel and re-routes after the fix"
status: complete
parent: REQ-745
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-430]
repo: adlc-toolkit
---

## Description

In `verify()`, run one `panel-route` leaf per touched repo after the pre-pass, dispatch only
the routed members, and after the pass-1 fix run a `reroute` leaf whose newly routed members
join Step D for that repo.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `PANEL_ROUTE` schema, pure `routeOutcome` / `routedMembers` / `reroutedDims`, the leaves in `verify()`
- `workflows/tests/helpers.test.js` — tests for the pure helpers

## Acceptance Criteria

- [ ] An untrusted or null route result dispatches all six and triggers a record-all leaf
- [ ] reflector and correctness are in every routed member set
- [ ] A rerouted security-auditor joins the Step D fan-out even when `fixedPairs` names no security pair
- [ ] `node --test workflows/tests/*.test.js` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `workflows/tests/helpers.test.js::reroutedDims adds a rerouted reviewer to Step D` | no |
| BR-14 | test-case | `workflows/tests/helpers.test.js::routeOutcome passes candidate dimensions` | no |
| AC-6 | test-case | `workflows/tests/helpers.test.js::reroutedDims adds a rerouted reviewer to Step D` | no |
| AC-18 | test-case | `workflows/tests/helpers.test.js::reroutedDims adds a rerouted reviewer to Step D` | no |
| AC-20 | test-case | `workflows/tests/helpers.test.js::routeOutcome passes candidate dimensions` | no |

## Technical Notes

Keep changes inside the Phase-5 block and the PURE block; REQ-746 edits other phases of this
file. The leaf is a pass-through like the cross-family leaf: it runs the fence and returns the
object, deciding nothing.
