---
id: TASK-378
title: "Workflow engine: a phase-mark leaf per transition, and every REQ leaf tallied for agentUsage"
status: complete
parent: REQ-742
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-376]
---

## Description

Make the `/sprint --workflow` engine write what the emitter derives from (architecture
ADR-5): a `phaseHistory` completion entry at each of phases 0–7 and one `agentUsage` entry
per `agent()` leaf, with `tokens` the per-leaf figure the runtime returned or `null`.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — PURE helpers `tallyLeaf`, `takeTally`, `usageEntries`, `leafTokens`, `agentNameOf`; `reqLeaf()` wrapper used by every REQ-scoped `agent()` call; `markPhase()` and its prompt; the emit leaf flushes the remaining tally
- `workflows/tests/helpers.test.js` — the cases below
- `workflows/README.md` — one paragraph on the phase marks

## Acceptance Criteria

- [ ] Every REQ-scoped `agent()` call goes through `reqLeaf()`; a structural test fails on a new bare call outside the preflight, the unblock scan, the marks, the emit leaf and `reqLeaf` itself
- [ ] `usageEntries` gives one entry per tallied leaf, its `tokens` from `leafTokens` (null for a plain string or schema object)
- [ ] `markPhase` prompts name `record-agent-usage` then `record-phase` with the phase number, and the run calls it after phases 0–7
- [ ] The emit leaf's prompt flushes the tally left after the last mark
- [ ] `node --test 'workflows/tests/*.test.js'` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `workflows/tests/helpers.test.js::REQ-742 usageEntries gives one entry per leaf with null tokens` | yes |
| BR-9 | test-case | `workflows/tests/helpers.test.js::REQ-742 runReq marks phases 0 to 7` | no |
| AC-10 | test-case | `workflows/tests/helpers.test.js::REQ-742 usageEntries gives one entry per leaf with null tokens` | yes |
| AC-11 | test-case | `workflows/tests/helpers.test.js::REQ-742 runReq marks phases 0 to 7` | no |

## Technical Notes

- The script has no clock: `record-phase` stamps `completedAt`. Pass `effort: 'low'` to the mark leaf.
- Agent names come from the leaf label with the REQ id removed, lowercased and cut to `[a-z0-9._-]`.
- The state path is `lessonsStatePath(id, worktree, repos)`, the primary-path copy the emitter reads.
