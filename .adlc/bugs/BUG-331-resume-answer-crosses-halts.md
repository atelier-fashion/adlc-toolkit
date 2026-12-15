---
id: BUG-331
title: "A workflow resume answer for one halt skips another: a REQ resumed past a validation halt no longer stops at its Phase-5 reflector questions"
status: resolved
severity: high
created: 2026-12-15
updated: 2026-12-15
component: "workflows/sprint"
domain: "sprint"
stack: ["javascript"]
concerns: ["human-in-the-loop", "resume"]
tags: [workflow-engine, resume, answers, reflector-questions, spec-validation, arch-validation, halt]
introduced_by: [REQ-474]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

Under `/sprint --workflow`, `runReq` in `workflows/adlc-sprint.workflow.js` reads one resume answer per REQ (`const ans = args.answers?.[id];`) and passes it to every halt-prone site: both validation `gate()` calls (as validate and fix guidance), Phase 5's `verify()`, and the close-out prompt (through `EVIDENCE`). `verify()` raises the reflector halt only when `hadReflectorQ && !ans`.

So a REQ that halted at Phase 1 (`spec-validation`) or Phase 3 (`arch-validation`) and was resumed with an answer never stops at Phase 5 when the reflector raises user-facing questions. The halt is skipped, and the Phase-1 or Phase-3 answer goes to the Phase-5 fix as guidance (`applyResumeAnswer`). The operator never sees the Phase-5 questions.

## Reproduction Steps

1. Run the engine with a scripted agent whose Phase-1 validate fails three times: the REQ returns `blocked` / `spec-validation`.
2. Resume with an answer for that halt. Phase 1 now passes, and Phases 2 to 4 run.
3. Have the Phase-5 reflector return a finding with `userFacing: true`.

The new `workflows/tests/helpers.test.js` case "BUG-331: an answer to a Phase-1 or Phase-3 halt does not answer the Phase-5 reflector" scripts exactly this with the whole engine.

## Expected Behavior

An answer resumes only the halt it was given for. The resumed REQ passes Phase 1 and then returns `blocked` / `reflector-questions` with the reflector's questions, and no Phase-5 fix runs.

## Actual Behavior

The resumed REQ dispatches `phase5-fix` with ` — user guidance: <the Phase-1 answer>` and goes on to Phase 6. The reflector's question appears nowhere.

## Environment

- Platform: any; the Workflow engine of `/sprint --workflow`
- Version: toolkit 6.0.2 (`4726bfd`)

## Root Cause

Prior lessons consulted:
- LESSON-712 — A rule phrased 'whoever performs X owns Y' reaches only the sites you edit — take a census of every X site when you write it, and keep the evidence Y will need (score 2)
- LESSON-957 — A provider request tested only against canned replies can be one the configured model rejects (score 1)
- LESSON-956 — "Confirm with the user" is not a stop (score 1)
- LESSON-942 — A file a later step resumes or appends to lives under its creation date (score 1)
- LESSON-903 — A second attempt inherits what the first left behind (score 1)

LESSON-712 applies: the fix starts with a census of every site that reads the answer, rather than fixing only the reflector site.

REQ-474 (ADR-6, BR-5) modeled a resume answer as one string per REQ: "the user's reply to THIS REQ's prior halt". Each halt-prone site was written as if it were the only one, so each reads "an answer exists" as "my halt was answered":

Line numbers are at `4726bfd`.

| Site | Reads | Effect of an answer given for another halt |
|---|---|---|
| `gate()` Phase 1 (`workflow.js:2687`, `2808`) | guidance on validate and fix prompts | a reflector answer re-runs Phase 1 with unrelated guidance, so its validate prompt misses the journal cache |
| `gate()` Phase 3 (`2737`, `2808`) | the same | the same, for Phase 3 |
| `verify()` (`3844`, `3879`, `3898`) | `!ans` gates the reflector halt; `ans` is fix guidance | **the halt is skipped**, and the Phase-1/3 answer is fed to `phase5-fix` |
| `closeOutPrompt` (`2661` via `EVIDENCE`, `4713`) | guidance on the close-out retry | any answer is appended to a merged REQ's close-out prompt |

The reflector site is the harmful one: a halt is skipped. The others misdirect guidance and defeat cache replay. The script cannot tell which halt a string answers, because it has no record of the REQ's last block. Only the caller knows that: it is the `reason` of the `blocked` terminal `/sprint` surfaced.

REQ-740's architecture (ADR-6, in draft on `claude/brave-curie-2nf7mf`, not merged) designs the helper `answerFor(ans, token)` for its Phase-1 adversary halt, and names this validation-gate leak as pre-existing and to be filed separately. This is that report. REQ-740 has not landed, so this fix adds `answerFor` once, with ADR-6's contract, for REQ-740 to reuse.

## Resolution

An answer now resumes only the halt it was given for. The engine selects each site's part of the answer, and `/sprint` keys the operator's reply under the halt it answers.

- **`answerFor(ans, token)` and `ANSWER_TOKENS`** join the PURE block. The contract is REQ-740's ADR-6: an object returns its own string under `token`, and a string returns itself. Anything else, a non-string value and an inherited key included, is no answer. The tokens are `spec-validation`, `arch-validation`, `reflector-questions` and `close-out`. REQ-740 should reuse this helper rather than add its own, and add `adversary-questions` to `ANSWER_TOKENS`.
- **Every site in the census reads its own part.** `gate()` derives `halt = '<target>-validation'` once and uses it both to block and to read `answerFor(ans, halt)`, so the token it reads is the reason it blocks with. `verify()` reads `answerFor(ans, 'reflector-questions')` for the halt check, the apply trigger and the fix guidance. `runReq` stores `answerFor(ans, 'close-out')` in `EVIDENCE`, so a keyed object can no longer reach the close-out prompt as `[object Object]`. `runReq` is still the only reader of `args.answers`.
- **A plain string keeps its old meaning.** It names no halt, and the script has no record of the REQ's last block, so it still answers every site. Only `/sprint` knows the last block: it is the `reason` of the `blocked` terminal `/sprint` surfaced. So `/sprint` now always sends `{ '<its reason>': '<reply>' }` for the four tokens, and a plain string remains for a hand-written resume or a `reason` no site reads by key. A scripted comparison against the unfixed engine dispatched byte-identical prompts in six cases: three first runs, and a plain string at the reflector, at Phase 1 and at Phase 3. So a run that was in flight before this change replays and resumes as it did.
- **`sprint/SKILL.md` steps 3 and 4** key the reply under the blocked `reason`, or `close-out`. Across resumes in the same chain, earlier keys stay unchanged, so their gates' prompts replay from the journal. A key answering the same halt again is replaced. The dispatch block that `exec_prompt.py` rewrites is untouched.
- **Side effect:** a reflector resume keyed `reflector-questions` leaves the Phase-1 and Phase-3 prompts byte-identical. Every dispatch up to the halt now replays from the journal. Before, a string re-ran the pipeline from Phase 1, because the positional cache misses from the first changed prompt onward.

Contrast: the eight `BUG-331` tests in `workflows/tests/helpers.test.js` were written before the fix. Against the unfixed engine, seven fail. The first fails with `actual: { state: 'failed', reason: 'phase8-no-pr' }` against `expected: { state: 'blocked', reason: 'reflector-questions', detail: { questions: [...] } }`: the resumed REQ skipped the reflector and ran on to Phase 8. The eighth, "a plain-string answer to a reflector halt resumes as before", passes on both engines, because it pins unchanged behaviour. With the fix, all eight pass, and so does the full `node --test 'workflows/tests/*.test.js'` (130 tests).

Not changed: the halts no site reads an answer for (`merge-conflict`, `merge-unverified`, `cross-family-dispositions`, `arbiter-verdicts` and `needs-manual-rebase`) resume as before.

## Regression Test

Regression tests: off for this project (no `.adlc/config.yml`).

## Files Changed

- `workflows/adlc-sprint.workflow.js` — `ANSWER_TOKENS` and `answerFor` in the PURE block and its exports; `gate()`, `verify()` and `runReq`'s `EVIDENCE` read through them.
- `workflows/tests/helpers.test.js` — `runEngine`, the whole engine under a scripted `agent`, and the eight `BUG-331` tests.
- `workflows/tests/README.md` — the coverage row.
- `sprint/SKILL.md` — steps 3 and 4: the keyed resume answer.

## Deployment

- Merged as #440 (`9ea0777`). The fix is in the `/sprint` workflow engine, which ships with the toolkit, so there is no deploy target. It reaches users with the next release.
- Lesson: LESSON-959.
