---
id: TASK-309
title: "Workflow engine: arbiter leaf, VERDICTS schema, evidence leaf, recomputed blocking subset"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-03
dependencies: [TASK-305, TASK-307]
---

## Description

BR-13 in `/sprint --workflow` (architecture "Workflow engine").

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `VERDICTS`, `ARBITER_EVIDENCE`, `ARBITER_VERDICTS`, `ARBITER_SKIP_REASONS`; pure `arbiterScope`, `verdictCitations`, `applyVerdicts`, `recomputeBlocking`, `effectiveFinding`; dispatch after pass-1 and pass-2 `dedupeAndRank`; the evidence and record leaves; `verifyEntry` for `declined`/`unresolved`; the PR leaf runs `arbiter.py check` and `pr-section`; `DISPOSITIONS` gains `unresolved`
- `workflows/tests/helpers.test.js` — tests for every new pure function and schema, and wiring assertions
- `tools/delegate/tests/test_arbiter.py` — a parity test reading the engine's vocabularies and `effectiveFinding` fixture table
- `workflows/README.md` — the arbiter in the agent list

## Acceptance Criteria

- [ ] `VERDICTS` rejects an unknown verdict, an extra key and a malformed ref; `applyVerdicts` rejects a `downgraded` verdict whose severity is not lower (→ upheld, rejected)
- [ ] A citation the evidence leaf did not confirm fails; a refuted verdict with all citations confirmed drops the finding out of `blocking`; a downgraded one moves with its new severity; everything else is unchanged
- [ ] A null arbiter result is `invalid-output` and leaves `blocking` unchanged; an empty scope dispatches nothing
- [ ] Pass 2 runs only over findings the re-verify raised or kept; there is no pass 3
- [ ] `node --test 'workflows/tests/*.test.js'` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-13 | test-case | `workflows/tests/helpers.test.js::applyVerdicts` | yes |
| BR-10 | test-case | `workflows/tests/helpers.test.js::arbiterScope pass 2` | no |
| AC-16 | test-case | `workflows/tests/helpers.test.js::VERDICTS schema` | yes |
| AC-19 | test-case | `workflows/tests/helpers.test.js` | no |

## Technical Notes

- Insertion points: after line ~2919's `dedupeAndRank` and after ~3012's; null-guard every leaf (do not copy `gate()`'s unguarded `verdict.pass`).
- `agentType: agentTypeFor('arbiter', AGENT_NS)` (the helpers test counts `agentType:` lines).
- Evidence tokens are grammar-validated in JS before they reach a leaf prompt, so they are shell-inert.
