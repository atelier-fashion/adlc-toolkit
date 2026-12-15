---
id: TASK-365
title: "Workflow engine: the Phase-1 attack leaves, a numbered second gate, keyed resume answers and the PR section"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-359, TASK-360, TASK-361]
---

## Description

Run the attack under `/sprint --workflow` with the same record the solo run leaves
(architecture "Workflow engine", ADR-6).

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — PURE: `ATTACK_*` mirrors, `ATTACK` and `DISPOSITIONS_PLAN` schemas, `attackScope`, `answerFor`, `verdictsSchema(refPattern)` with `VERDICTS` and `SPEC_VERDICTS` built from it, `arbiterReply` taking the pattern, exports; `gate()` gains `attemptBase` and returns `{ passed: true, attempts }` on a pass; `runReq` gains the config, attack, record, plan, arbiter, fix, open-question and done leaves after the Phase-1 gate, and a second `gate()` when the spec changed; every read of `ans` selects through `answerFor` with its own key (both Phase-1 gates `spec-validation`, Phase 3 `arch-validation`, the attack `adversary-questions`, the reflector halt, `applyResumeAnswer` and the Phase-5 fix guidance `reflector-questions`, the close-out `close-out`); the `map<reqId,string>` comment shows the keyed form; `openPRsPrompt` renders the `## Adversary` section first, names three sections where it says "both", and runs `spec_attack.py check` beside its other Phase-6 checks; phase meta unchanged
- `workflows/tests/helpers.test.js` — schema cases, `answerFor`, `attackScope`, the `attemptBase` numbering, `SPEC_VERDICTS`, `agentTypeFor('adversary', AGENT_NS)`, a scripted-agent run through each path, the PR-prompt pin at `:1726` updated, and the resume-dispatch test at `:676-697` reading the engine's source instead of copying its condition
- `tools/delegate/tests/test_spec_attack.py` — Python↔JS parity for the mirrored vocabularies
- `workflows/README.md` — the step in the engine's numbered list; `workflows/tests/README.md` coverage table
- `sprint/SKILL.md` — the workflow engine's blocked causes gain the Phase-1 questions, and `cross-family-dispositions` and `arbiter-verdicts`, which the list misses today; the close-out retry sentence and the resume example show answers keyed by token

## Acceptance Criteria

- [ ] Given a recorded `could not find a problem` reply, Phase 1 records `ran`, makes no edit, runs no second gate, and reaches Phase 2
- [ ] Given a recorded reply with an `open-question` finding, the REQ returns `blocked` with `adversary-questions` and the question in `detail.questions`
- [ ] Resumed with `{ "adversary-questions": "<answer>" }`, the REQ advances past Phase 1 and still halts at Phase 5 when the reflector raises a question
- [ ] A string answer behaves exactly as today
- [ ] With an answer keyed for one halt, no prompt contains `[object Object]`, and every site whose key is absent replays from cache
- [ ] A spec-mode arbiter reply with `A…` refs passes `SPEC_VERDICTS`; an `F…` ref fails it, and `VERDICTS` is unchanged
- [ ] When the first gate used three attempts and the spec changed, the second gate records attempts 4 to 6
- [ ] A resumed run replays the attack leaf from cache and does not dispatch it again
- [ ] Every `agentType:` line goes through `agentTypeFor`
- [ ] The vocabularies equal the Python tuples

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `workflows/tests/helpers.test.js` "phase1 attack runs after the spec gate" | no |
| BR-2 | test-case | `workflows/tests/helpers.test.js` "phase1 attack replays from cache on resume" | yes |
| BR-5 | test-case | `workflows/tests/helpers.test.js` "adversary questions block the REQ" | yes |
| BR-6 | test-case | `workflows/tests/helpers.test.js` "second gate numbers attempts from attemptBase" | yes |
| BR-8 | test-case | `workflows/tests/helpers.test.js` "config leaf off records a skip" | no |
| BR-12 | test-case | `tools/delegate/tests/test_spec_attack.py::test_workflow_vocabulary_parity` | no |
| AC-2 | test-case | `workflows/tests/helpers.test.js` "could not find a problem reaches phase 2" | yes |
| BR-4 | test-case | `workflows/tests/helpers.test.js` "spec verdicts accept A refs only" | yes |
| AC-5 | test-case | `workflows/tests/helpers.test.js` "second gate numbers attempts from attemptBase" | no |
| AC-6 | test-case | `workflows/tests/helpers.test.js` "adversary questions block the REQ" | no |
| AC-9 | test-case | `workflows/tests/helpers.test.js` "phase1 attack replays from cache on resume" | no |
| AC-10 | test-case | `workflows/tests/helpers.test.js` "phase1 records specAttack" | no |

## Technical Notes

- No scripted harness for `runReq`, `gate` or `verify` exists; only `arbitrateWith` (`helpers.test.js:2290`). Build one that supplies `args`, `EVIDENCE`, `AGENT_NS` and the other top-level constants, and reuse it for every scripted case here.
- `args.answers` is read once in `runReq`; keep that the single read site. `answerFor` only selects from the value already read.
- The attack and record leaves receive `ans` only through `answerFor(ans, 'adversary-questions')`, so a first run's prompts are byte-identical and the journal replays (REQ-474 BR-5).
- The fix leaf is `task-implementer`, as Phase 1's fix agent is today.
- The engine runs lite REQs on the full lane, so it never records `lite-lane`.
