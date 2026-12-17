# `workflows/tests/` — unit tests for the deterministic workflow helpers

These are the **unit tests** for the pure, deterministic helpers of the
`adlc-sprint` Dynamic Workflows engine — its security-critical and consolidation
logic. The Workflow runtime has no `require`/`import`/`fs`, so the engine is ONE
self-contained file ([`adlc-sprint.workflow.js`](../adlc-sprint.workflow.js)) and
those helpers are **inlined** behind the `// ==== BEGIN/END PURE ====` sentinels.
The shared loader [`_load-pure.js`](./_load-pure.js) reads just that section and
evaluates it with the runtime globals absent, so `node:test` can cover the logic
with **no build step**. (REQ-474, TASK-063, ADR-2, ADR-10)

The orchestration itself (the control-flow below the sentinels) is **dogfooded**
by running `/sprint --workflow` on a real REQ — it only runs inside the Workflow
runtime. The *pure* helpers, however, are exactly the code that must never
silently regress (the LESSON-008 citation boundary, the BR-7 review-consolidation
gate, the BR-12 max-5 bound), so they get real, deterministic unit coverage here.
Since REQ-740, `engineRuntime()` in `helpers.test.js` also runs that orchestration
(`runReq`, `gate`, `verify`) from the engine's source with a scripted `agent`, for
the paths a test can drive; reuse it for any new scripted path.
Since REQ-741, `innovate.test.js` covers
[`adlc-innovate.workflow.js`](../adlc-innovate.workflow.js) the same way: its PURE
section through `_load-pure.js`, and its orchestration run from source with a scripted
`agent` and `parallel`.

## What is covered

| Helper | Why it's tested |
|--------|-----------------|
| `validateCitations` | The **LESSON-008** security boundary. Rejects `..` traversal, paths absent from `changedFiles`, charset violations (`^[A-Za-z0-9_./-]+$`: spaces, shell metachars, NUL/tab), and reflector/unknown dimensions; **sanitizes** untrusted descriptions; accepts a valid in-diff candidate. |
| `sanitizeDescription`, `candidatesByDimension` | The sanitizer and per-dimension bucketing that feed reviewer prompts. |
| `dedupeAndRank` | The **BR-7** consolidation gate: within-repo dedupe (unioning dimensions, keeping the most severe), cross-repo tagging, severity ranking, and the `Critical OR mustFix ⇒ blocks` merge predicate. Includes a determinism check. |
| `selectEligible` | The **BR-12** Preflight selection + max-5 truncation (the dropped tail is surfaced, never silently lost). |
| `liteFallbackNotice` | **REQ-652 BR-16**: one log line per lite REQ, which this engine runs on the full lane; none when every REQ is full or has no `lane` (absent means full). |
| `orderByTier` | The Phase-4 stable ascending tier sort. |
| `groupCrossRepoReqs` | The **ADR-12** cross-REQ merge grouping (union-find over "shares a touched repo"). |
| `blocked` / `failed` | The TERMINAL constructors — `state` discriminant, string→`{detail}` normalization, undefined-key omission (closed-schema safe). |
| `agentTypeFor`, `normalizeAgentNamespace`, `AGENT_NAMESPACES`, `panelMembers` | **REQ-669 ADR-6**: the agent namespace `/sprint` passes as `args.agentNamespace`. `agentTypeFor('reflector', '')` is `reflector`, `agentTypeFor('reflector', 'adlc:')` is `adlc:reflector`, and anything outside the closed allowlist `""` / `"adlc:"` (`'../'`, `'adlc'`, a non-string, and a well-shaped other prefix such as `'other:'`) yields the bare name. A source check asserts every `agentType:` in the engine is `agentTypeFor(<name>, AGENT_NS)` and that `args.agentNamespace` is read at one site, because a wrong agentType fails silently rather than loudly. |
| `LESSONS`, `TASK_LESSONS`, `escalateByLessons`, `lessonsBlock`, `lessonsLogLine`, `taskSetsById`, `lessonIdsOf` | **REQ-647 BR-6**: a 15-entry unscored and a 10-entry scored `LESSONS` payload validate against the exported literal (a test-local checker, no ajv) and a 16-entry payload or an unknown key is rejected; a `lessonId` outside the Phase-5 set is dropped and never escalates, one inside escalates one level, and a `confidence: low` or superseded lesson keeps the severity with `/review`'s annotation; `dedupeAndRank` unions lesson ids so a duplicate that alone carried the id keeps it and its escalation; the prompt block caps each lesson at 40 lines and is empty when nothing was retrieved; a source check pins that the retrieval prompts never read `args.answers`. |
| `closeOutEvidenceStatus`, `closeOutDigest`, `repoRootFromWorktree`, `groupMergedByRepo` | The **BUG-249** Step-8b close-out pass: the no-evidence ⇒ `NO_ENTRY` decision, the bounded deterministic evidence digest (byte-identical replay prompts), repo-root recovery from the `<root>/.worktrees/<id>` convention, and per-repo serialization of close-outs. Plus a closed-schema check that `TERMINAL` admits `closeOut`/`closeOutDetail` beside `state:"merged"`. |
| `VERDICTS`, `ARBITER_SCOPE`, `ARBITER_EVIDENCE`, `FIX_REPORT`, `effectiveFinding`, `arbiterCitation`, `arbiterReply`, `arbiterScope`, `verdictCitations`, `applyVerdicts`, `recomputeBlocking`, `markWorkflowFixed` (with passes), `arbiterHold`, `arbitrate` | **REQ-723 BR-13**: `VERDICTS` rejects an unknown verdict, an extra key and a malformed ref, and `arbiterReply` refuses the same values; the vocabularies, bounds and citation grammar equal `arbiter.py`'s (and `test_arbiter.py` runs `effectiveFinding` over `EFFECTIVE_FIXTURE`); a citation the evidence leaf did not confirm fails, a downgrade that is not lower is upheld and rejected, a stood refutation leaves `blocking` and a downgrade moves; pass 2 judges only what the re-verify raised or kept, and a scope after pass 2 is empty; a null arbiter result is `invalid-output` and an empty scope dispatches nothing (`arbitrate` run from its source with a scripted `agent`); a source check pins the two passes, the null guard and the Phase-6 hold. |
| `answerFor`, `ANSWER_TOKENS`, and the whole engine (`runEngine`) | **BUG-331** (REQ-740 ADR-6): a resume answer resumes only the halt it was given for. `runEngine` runs the whole engine module as the Workflow runtime does, with a scripted `agent` that answers each leaf by its label. A REQ blocked at Phase 1 or Phase 3 and resumed with its reply keyed `spec-validation` or `arch-validation` still halts `reflector-questions` at Phase 5, with no Phase-5 fix. A plain string at the reflector resumes as before. A reply keyed `reflector-questions` leaves every dispatch up to the halt byte-identical, so the journal replays it. Answers accumulate across resumes, and only `close-out` reaches the close-out retry. A source check pins `ans` to `answerFor` in `gate` and `verify`, each token to `ANSWER_TOKENS`, and `/sprint`'s keyed resume text. |
| `gate`'s `halt`, `ANSWER_TOKENS`, and `runReq` / `attackSpec` run from source | **BUG-336**: REQ-740 BR-6's second Phase-1 gate halts as `spec-revalidation`, never as the first gate's `spec-validation`. With a journal, a REQ whose second loop fails three times is resumed with its reply keyed under that reason: the first gate's validate and fix prompts are the first run's byte for byte and replay, the adversary is not dispatched again, and the reply reaches only the second gate. A `spec-validation` answer does not reach the second gate, and a plain string still answers both. A source check pins each gate's halt to a distinct `ANSWER_TOKENS` entry. |
| `ATTACK`, `DISPOSITIONS_PLAN`, `SPEC_VERDICTS`, `answerFor`, `attackReply`, `attackPlan`, `attackScope`, `attackDispositions`, `adversaryHold`, and `runReq` / `gate` / `verify` run from source | **REQ-740**: `answerFor` returns a string for every key and an object's string only under its own key (never an object); `SPEC_VERDICTS` accepts `A…` refs and refuses `F…`, and `VERDICTS` is unchanged; `attackReply` refuses what `spec_attack.py record` refuses, and `test_spec_attack.py` holds the vocabularies, the reply check, the plan rules and the scope equal to the Python's. `engineRuntime()` evaluates the orchestration below the PURE block from the engine's source with a scripted `agent` and an optional journal that plays the resume cache: the attack runs after the spec gate and before Phase 2; `could not find a problem` reaches Phase 2 with no plan, arbiter or second gate; a disabled config records the skip; an open question returns `blocked` / `adversary-questions`; a changed spec's second gate records attempts 4 to 6; a run that dies before the fix pass replays the adversary on resume; a keyed answer passes Phase 1 and still halts at the reflector, with no `[object Object]` and every earlier leaf replayed; a string answer reaches every halt site as before; a source check pins every read of the answer to `answerFor` with its own key. |
| `TEAM_RESULT`, `checkIsolation`, `namesAt`, `normalizeResult`, `agentTypeFor`, and the `adlc-innovate` run from source (`innovate.test.js`) | **REQ-741** (TASK-370), the `/innovate` team fan-out in [`adlc-innovate.workflow.js`](../adlc-innovate.workflow.js): `meta` is the first statement, the file has no `require`, `import` or `fs`, names no agent but `pipeline-runner`, and its pure section loads with the runtime globals absent; `TEAM_RESULT` accepts `built` and `halted` and refuses another outcome, an extra key or a bad stance; `checkIsolation` refuses a prompt that names another team's worktree or branch at a boundary (`/`, whitespace, a quote or the end), passes clean prompts and the `ideal` / `ideal-x` pair (benign), refuses `…/r1/ideal/` in the `ideal-x` prompt, and refuses malformed, reserved, repeated or overlapping teams without echoing their text; `normalizeResult` turns null, a throw and a mismatched stance into `error` for that team only; `agentTypeFor`, `normalizeAgentNamespace` and `AGENT_NAMESPACES` are byte-identical to `adlc-sprint.workflow.js`'s; the script run with a scripted `agent` and `parallel` dispatches every team at once through `agentTypeFor('pipeline-runner', …)`, returns all three results when one team halts, dispatches nothing on a refusal, and dispatches one leaf when given one team (BR-11, BR-22, BR-23, AC-6, AC-12). |
| `BOUNDARY_MODEL`, and `runEngine` run from source | **REQ-748** (TASK-448): each phase transition is one `phaseN-mark` leaf and each task completion one `phase4-state-TASK-n` leaf, every one running exactly one `adlc phase` call (`end N --engine workflow`, `task-done TASK --engine workflow`) on `BOUNDARY_MODEL` (`haiku`), with no `emit-run-outcome.sh`, `record-phase` or `record-agent-usage` call of its own; no other leaf makes a boundary call; no boundary leaf's command runs the base check, while the Phase-5 and Phase-7 base-check leaves are still dispatched (BR-3, BR-8, AC-5, AC-8). |

## Running the tests

The toolkit has **no JS package manager and no JS CI** — these tests use Node's
**built-in** `node:test` + `node:assert` runner, so there are **zero new
dependencies**. Run from the **toolkit repo root** (the directory that contains
`workflows/`):

```sh
node --test 'workflows/tests/*.test.js'
```

Expected: all tests pass (`ℹ fail 0`), with a non-zero `ℹ pass` count.

> **Note on Node versions.** The glob form above is the portable invocation. On
> recent Node (≥ 22) you can also let the runner discover tests by walking the
> current directory:
>
> ```sh
> node --test
> ```
>
> Passing a *directory* path (`node --test workflows/tests/`) is **not** a
> portable discovery form — on Node 25 a directory argument is treated as a
> module entry point, not a discovery root — so prefer the glob (or bare
> `node --test`) above.

## Manual gate (no CI)

Because the toolkit ships no `.github/workflows` JS pipeline, this suite is a
**manual gate**: run it after any change to the inlined PURE section of
`workflows/adlc-sprint.workflow.js` or `workflows/adlc-innovate.workflow.js` (or to a
helper's behavior). It is fast
(< 100 ms) and fully deterministic — no clock, no
randomness, no filesystem or network — so a green run on one machine is a green
run everywhere.
