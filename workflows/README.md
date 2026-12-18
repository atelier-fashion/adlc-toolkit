# `workflows/` — Dynamic Workflow scripts

This directory holds the deterministic **Workflow scripts** the toolkit runs
through the Workflow tool: the `adlc-sprint` engine behind `/sprint --workflow`,
and the `adlc-innovate` team fan-out behind `/innovate` (see
[below](#adlc-innovateworkflowjs--the-innovate-team-fan-out-req-741)). A Workflow script owns control
flow — sequence, fan-out, loops, merge ordering — and dispatches agents as
leaves; it carries no business prose. See REQ-474 (`/sprint` two-engine
re-platform) and the spec's ADR-2 / ADR-7.

## Single self-contained file (no `require`, `meta` first)

Dogfooding the real Dynamic-Workflows runtime proved it has **no `require` /
`import` / `fs`** and requires `export const meta` to be the **first statement**.
So the engine is **ONE self-contained file** — there are no sibling `schemas.js`
/ `helpers.js` modules to import. Inside `adlc-sprint.workflow.js`:

1. `export const meta = { … }` is the **first statement** (the runtime reads it
   statically to render the phase timeline).
2. A **PURE block** immediately follows, delimited by exact sentinel comments:

   ```js
   // ==== BEGIN PURE ====
   <the 7 JSON-Schema literals + REVIEWER_DIMENSIONS, inlined>
   <every pure helper: validateCitations, dedupeAndRank, selectEligible,
    orderByTier, groupCrossRepoReqs, blocked/failed, …>
   if (typeof module !== 'undefined') module.exports = { /* every name above */ };
   // ==== END PURE ====
   ```

   The `if (typeof module !== 'undefined')` guard is **load-bearing**: in the
   Workflow runtime `module` is undefined so the line is skipped (a bare
   `module.exports = …` would throw); under the test loader `module` is defined
   so the exports populate. The inlined consts/functions are in normal file
   scope, so the orchestration below the sentinels references them directly (no
   import).
3. Everything below `// ==== END PURE ====` is the orchestration (Preflight +
   the per-REQ Phase 0–8 chain) using `agent()` / `parallel()` / `pipeline()`,
   followed by three post-pipeline passes: the ADR-12 cross-repo merge barrier,
   the REQ-485 unblock pass, and the **BUG-249 Step-8b close-out pass** — every
   `merged` REQ gets `/wrapup --close-out` in a dedicated
   `<repoRoot>/.worktrees/<id>-close-out` worktree (spec status, the five-field
   terminal record, knowledge capture from the run evidence the engine keeps in
   memory, a squash-merged `chore(<id>): close-out` PR, worktree teardown),
   serially per repo. The terminal stays `state:"merged"` and carries
   `closeOut: ok|failed|skipped` beside it.
4. **Lessons (REQ-647).** Three retrieval leaves run `adlc_lessons select`
   (`partials/lessons.sh`) and return a schema-validated `LESSONS` value: the
   Step-0 set after Phase 0, every task's set in one `TASK_LESSONS` call before
   Phase 4, and the Phase-5 set before the panel fans out. Each leaf also writes
   the set, without its loaded text, to `lessons.<set>` in the primary-path
   `pipeline-state.json`. `architectPrompt`, `implementPrompt` and
   `reviewPrompt` (all six members; the reflector is told the set was
   pre-computed) carry the loaded text. Before consolidation,
   `escalateByLessons` raises a finding one severity level only when its
   `lessonId` is an id in the Phase-5 set (an id outside it is dropped), honoring
   the `confidence: low` and superseded exemptions, and `dedupeAndRank` unions
   lesson ids across duplicates. The leaf prompts never read `args.answers`, so
   a resume replays them from the journal and every prompt built from them stays
   byte-identical. Retrieval never halts a REQ: an unavailable set is logged and
   the prompts carry no lessons block.
5. **Run-outcome telemetry (REQ-648).** Every panel member's `FINDINGS` entry
   carries a required `class` matching `FINDING_CLASS_PATTERN` (a kebab-case
   defect pattern, a lesson id, or a `title-slug:`; the same regex as
   `tools/delegate/run_outcome.py` `CLASS_RE`, held equal by a test). After the
   first consolidation, and again after the re-verify when the fix loop ran, a
   state-write leaf records `verify` in the primary-path `pipeline-state.json`
   through `emit-run-outcome.sh record-verify`; `markWorkflowFixed` marks a
   finding fixed only when it was blocking and is absent from the re-verify.
   Each validate attempt records `validateAttempts.phase<1|3>` with the gate's
   loop counter (absolute and monotone, so a replay never double-counts). After
   the close-out pass, `emitRunOutcomes` runs one leaf per REQ, whatever its
   terminal, passing `TERMINAL.state` verbatim and the raw reason
   (`runOutcomeArgs`), which the Python normalises onto its closed enum. None of
   these leaves can halt a REQ or change `{results}`, and none reads
   `args.answers`.
6. **The cross-family reviewer (REQ-722).** Beside the pre-pass, `verify` runs
   `runCrossFamily`: one `cross-family-reviewer` leaf per touched repo, once per
   run. The leaf is a pass-through. It sources `partials/cross-family-review.sh`,
   runs `adlc_cross_family_review` (another model family's review, post-validated
   in `tools/delegate/cross_family.py`, which also writes the repo's
   `crossFamilyReview` record), and returns a `CROSS_FAMILY` value. It is not a
   panel member: `panelMembers()` stays six and `REVIEWER_DIMENSIONS` has no entry
   for it, so `fixedPairs` never schedules it for the Step D re-verify (BR-1).

   - **`FINDINGS`** items gain three optional fields: `source`, a non-empty list
     of `FINDING_SOURCES` (`panel`, `cross-family`); `disposition`, one of
     `fixed`, `deferred`, `declined`; and `declineReason`. A panel finding omits
     `source`, and an absent `source` means `panel`. The engine owns all three:
     `joinCrossFamily` drops whatever a review leaf wrote, and sets `source:
     ["cross-family"]` on the cross-family findings itself.
   - **`CROSS_FAMILY`** is closed: `status` (`ran` | `skipped`), `reason` (one of
     `CROSS_FAMILY_SKIP_REASONS`, exactly when skipped), `implementerFamily` and
     `reviewerFamily` (`MODEL_FAMILIES`), `findings` (the `FINDINGS` item schema),
     `dropped`, `findingCount` (the record's count, read back by the leaf), and an
     optional `ruleMarks` (`met`, `partial`, `unmet`). Each
     vocabulary is a copy of its Python owner (`cross_family.py`,
     `model_family.py`, `run_outcome.py`), held equal by a test. The skip reasons
     are REQ-722's eight, not the pre-pass `CANDIDATES.gateReason` enum.
   - **The leaf's copy is not trusted.** The leaf is a model relaying another
     model's output, so `crossFamilyOutcome` re-validates every finding it relays
     (`crossFamilyFinding`): `file` passes `isSafePath`, `validateCitations`' own
     path rule; `severity` is in the enum; `class` matches
     `FINDING_CLASS_PATTERN`; the title is cut to `[A-Za-z0-9 .,:/_-]` and 200
     characters; `source` is forced to `["cross-family"]`; and no other free-text
     field survives. A finding that fails is dropped and counted into `dropped`.
     A `ran` result whose `findingCount` is missing or differs from the number of
     findings it relays is `invalid-output`: the leaf added or removed one.
     `joinCrossFamily` applies the same rule again.
   - **Consolidation.** `joinCrossFamily` adds a repo's findings as one extra set
     with no `dimension`, so they get `dimensions: []`. No panel prompt ever
     carries them (BR-7). `dedupeAndRank` deduplicates them against the panel's
     under the unchanged key, unions `source` on merge (sorted, so a finding
     both raised is `["cross-family", "panel"]`), and blocks on a Critical or
     `mustFix` one exactly as on a panel finding. A consolidation with no
     cross-family finding carries no `source`, as before. `mergeReverified` keeps
     the dimension-less set, so Step D neither re-runs nor drops it, and
     `verifyEntry` carries `source` into the recorded `verify` findings.
   - **Step D confirms its blocking findings (BR-1).** `confirmersOf` names the
     reviewer dimensions that confirm a blocking finding: each of its panel
     dimensions for a merged one, `CROSS_FAMILY_CONFIRMER` (`correctness`) for a
     cross-family-only one. `confirmLists` hands each re-check its findings
     (`file`, `line`, `title`, `class`, sanitized) in the eighth `reviewPrompt`
     argument, with the instruction to report again any that is still present.
     Only the re-check prompt carries it; the first pass never does, because BR-7
     forbids a panel member seeing these findings before consolidation.
     `retireConfirmedCrossFamily` then drops a blocking finding's cross-family copy
     only when every dimension handed it re-ran (`reranDimensions`: a null result,
     or one filed under another dimension, re-ran nothing). A re-raised finding
     blocks again.
   - **Dispositions (BR-8).** The engine never declines, so `verifyEntry` records
     a cross-family finding `fixed` when fixed, `deferred` when it is neither
     Critical nor `mustFix`, and nothing when it is blocking and unfixed, with
     `mustFix: true` and `line` when it has them.
   - **Phase 6 checks first (BR-8, BR-5).** The Phase-6 leaf runs
     `cross_family.py check-dispositions` from the primary worktree against the
     primary-path state before it pushes anything. On any non-zero exit it opens
     nothing and returns PRS `dispositionCheck: "refused"` with the lines the check
     printed; `dispositionHold` turns that, or a missing `dispositionCheck`, into a
     `blocked` terminal (`cross-family-dispositions`) before CI or merge. On a pass
     it puts `cross_family.py pr-section`'s output, verbatim, into every PR body.
   - **A result the engine cannot use is recorded, never omitted (BR-12).**
     `crossFamilyOutcome` turns `null` (a leaf that threw, returned nothing or
     failed the schema) and a value that breaks "reason exactly when skipped" into
     `skipped` / `invalid-output` with both families `unknown`. A state-write
     leaf then records it through `emit-run-outcome.sh record-cross-family`,
     spelling the repo id only when it matches `REPO_ID_PATTERN`
     (`^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$`, the partial's and the fence census's
     `repo-id`, held equal by a test). Every repo gets one log line naming its
     status or skip reason.

   A consumer's vendored `.adlc/workflows/adlc-sprint.workflow.js` that predates
   REQ-722 is preferred over this copy (see the two-level convention below), so
   it dispatches no cross-family leaf and writes no `crossFamilyReview` record
   until `/init` refreshes it. `/template-drift` reports the copy as stale.
7. **The arbiter (REQ-723 BR-13).** A read-only `arbiter` leaf judges every finding
   that would block, after a consolidation and before any fix: pass 1 after the
   first `dedupeAndRank`, pass 2 after the re-verify's. There is no pass 3.
   `arbitrate()` runs one pass as three leaves, each null-guarded and try/caught,
   so a pass never throws and never halts (BR-9):
   - **Scope.** `arbiterScope(consolidated, prevPass)` picks the findings: in pass
     1 every Critical or `mustFix` one; in pass 2 only those of the re-verify's
     consolidation that still block under their pass-1 verdict (new ones, and
     upheld ones still present), so a refuted, downgraded or fixed finding is not
     judged again (BR-10). A shell leaf records the consolidation
     (`run_outcome.py record-verify`) and the scope (`arbiter.py scope`) in one
     fence joined by `&&`, and relays what `scope` printed and each repo's changed
     files. The engine dispatches only when that scope is its own, ref for ref
     (`scopeAgrees`); otherwise the pass is `not-recorded`. An empty scope
     dispatches nothing (`arbiter.py` records it skipped / `no-blocking-findings`).
   - **Judge.** `agent(arbiterPrompt(…), {schema: VERDICTS, agentType:
     agentTypeFor('arbiter', AGENT_NS)})`. `VERDICTS` is closed: exactly one
     verdict object per ref with `ref` (`^F[0-9]{1,4}$`), `verdict`, `severity`,
     `evidence` (at most 10) and `reason`, and at most 50 observations.
     `arbiterReply` re-checks every rule in JS and makes the reply inert; a null
     result, a throw or a reply it refuses is `invalid-output`.
   - **Record.** A second shell leaf writes the reply to `arbiter-pass-<n>.json`
     beside the state with its file tool (ADR-2, never a heredoc; `null` when there
     is none), runs `arbiter.py check-evidence` over `verdictCitations(scope,
     reply)` (grammar-checked tokens, spelled `--cite='<token>'`), then `arbiter.py
     record`, and relays the per-citation results, the exit (`ran`,
     `invalid-output`, `failed`) and the recorded verdict lines (`ARBITER_EVIDENCE`).
   - **Bind.** `applyVerdicts(scope, value, evidence)` applies BR-3 to BR-8 as
     `arbiter.py judge` does. A refutation or downgrade stands only when every
     citation was confirmed at HEAD, a cross-family-only finding cites a test, and
     `record` reported the same verdict; a citation the leaf did not confirm fails.
     `recomputeBlocking(consolidated, applied)` then drops a stood refutation out of
     `blocking`, moves a downgrade with its new severity, and leaves the rest
     unchanged. `effectiveFinding` is `arbiter.py effective`, held equal by a parity
     test over `EFFECTIVE_FIXTURE`.
   - **Dispositions.** `verifyEntry` records a stood refutation `declined` with a
     `declineReason` built from its confirmed evidence, and a finding pass 2 held
     that its one fix pass (`FIX_REPORT`) did not fix `unresolved`; every entry
     carries `mustFix: true` and its `line` when it has them, so `arbiter.py scope`
     reads the engine's blocking predicate.
   - **Phase 6.** The PR leaf runs `arbiter.py check` beside `check-dispositions`
     and renders `arbiter.py pr-section` right after the cross-family section.
     `arbiterHold` turns a refused or unreported check into a `blocked` terminal
     (`arbiter-verdicts`) before CI or merge (LESSON-906).
8. **The spec attack (REQ-740).** After the Phase-1 gate approves the spec, and
   still inside Phase 1 (the phase meta is unchanged), `attackSpec` has the
   `adversary` agent attack it with its spec lens before Phase 2 designs
   anything. The record is `tools/delegate/spec_attack.py`'s, written by shell
   leaves, so it has the solo run's shape. Every leaf is null-guarded and
   try/caught:
   - **Config.** A leaf reads `proceed.adversary.spec` with its file tool. Only
     the literal `false` turns the step off, and the leaf records `skipped` /
     `disabled-by-config`; anything else runs the attack (BR-8, ADR-7).
   - **Attack and record.** `agent(adversaryPrompt(…), {schema: ATTACK,
     agentType: agentTypeFor('adversary', AGENT_NS)})`. `ATTACK` is the reply
     `spec_attack.py record` accepts, exactly `{verdict, findings, coverage}`,
     and `attackReply` re-checks it rule for rule (`null` when it fails). A
     shell leaf commits the approved spec, writes the reply to
     `adversary-reply.json` beside the state with its file tool, and runs
     `record`. A reply that does not record is `skipped` / `invalid-output`, and
     Phase 1 goes on (BR-9).
   - **Dispositions.** A plan leaf proposes one disposition per finding
     (`DISPOSITIONS_PLAN`), and `attackPlan` holds it to `propose`'s rules: a
     proposal they refuse becomes `fixed`. A shell leaf records it (`propose`).
     The proposed declines (`attackScope`, `spec_attack.py scope`'s entries) go
     to the `arbiter` in spec mode (`schema: SPEC_VERDICTS`, `A…` refs), and a
     shell leaf runs `judge`. A decline stands only when the arbiter refuted it
     and `judge` kept it (`attackDispositions`, BR-4).
   - **Fix.** A `task-implementer` leaf edits the spec for every fixed finding,
     writes each open question into `## Open Questions` tagged `(adversary
     A<n>)`, renders and commits `adversary-report.md` with the spec, and runs
     `settle` (BR-10).
   - **Open questions.** The REQ returns `blocked` / `adversary-questions` with
     the questions in `detail.questions` (BR-5). Resumed with an answer under
     that key, an answer leaf writes it into the spec and runs `answer`.
   - **Re-validation.** A changed spec goes through a second `gate()` whose
     attempts number on from the first loop's (`attemptBase`: 4 to 6 after a
     first loop of 3, BR-6). `gate()` returns `{passed: true, attempts}` on a
     pass. An unchanged spec is not validated again. The second gate halts,
     and reads its answer, as `spec-revalidation`, so an answer to it leaves
     the first gate's prompts byte-identical and they replay (BUG-336).
   - **Done.** A leaf runs `check` and `done`. A step that does not complete
     holds the REQ as `blocked` / `adversary-findings`.
   - **Resume answers are keyed (ADR-6).** `args.answers[<id>]` may be an object
     keyed by the halt token it answers (`spec-validation`, `spec-revalidation`,
     `arch-validation`, `adversary-questions`, `reflector-questions`, `close-out`). Each halt site
     reads only its own key through `answerFor`, so a site with no answer for
     its key builds today's prompt and replays from the journal. A plain string
     is read by every site, as before. No leaf before the attack's halt is built
     from the answer, so a resume never dispatches the adversary twice (BR-2).
   - **Phase 6.** The PR leaf runs `spec_attack.py check` beside the other two
     checks, and puts `spec_attack.py pr-section` (`## Adversary`) first in the
     body, before the cross-family and arbiter sections. `adversaryHold` turns a
     refused or unreported check into `blocked` / `adversary-findings`.
   - This engine runs a lite REQ on the full lane, so it never records
     `lite-lane`.

9. **The full-suite gate (REQ-743).** After `verify()` and before `openPRs()`,
   `fullSuiteGate()` runs one shell leaf per touched repo (`TESTS_GATE`), which runs
   `test_baseline.py gate` (`proceed/phases-tests.md`) and reports its exit code and first
   line. The pure `testsGateNext` / `testsGateCombine` read a pass only from exit 0
   with `tests-gate: pass`, a fix only from exit 1 with `tests-gate: back to Step C`,
   and everything else as blocked. A fix runs one `task-implementer` leaf with the
   `NEW` lines, then the gate again; at most `TESTS_GATE_MAX_LEAVES` (3) gate rounds,
   then `blocked(id, 'test-failures', …)`. The engine itself counts the attempts in the
   state file's `testsGate`. The implement and fix prompts run targeted mode.

10. **The rolling base check (REQ-747).** `baseCheck()` runs one shell leaf per touched
   repo (`BASE_CHECK`) with `base_check.py check --unattended`
   (`proceed/phases-base-check.md`): after each Phase-4 tier but the last
   (`tierBoundaries`, so never mid-tier), before the Phase-5 LessonSet, and before
   `cleanupAndWatchCI` at Phase 7. The pure `baseCheckNext` reads `continue` only from
   exit 0 with `base-check: none` or `merged-base`, `resolve` from exit 1 with
   `base-check: conflict`, `setup-error` from exit 3 (logged; the run continues), and
   everything else as blocked. A conflict runs one leaf with the bounded keep-both rule,
   then `resolved` or `abort`; anything but a `merged-base` from it is
   `blocked(id, 'merge-conflict', …)`. A merged base runs one `task-implementer` leaf in
   targeted mode. The engine writes every `baseChecks` record.

11. **The panel route (REQ-745).** After the pre-pass, `runPanelRoute()` runs one
   `panel-route` leaf per touched repo (`panel_route.py route --json`, with a
   `--candidate-dim` per dimension the pre-pass has a validated candidate in) and
   `routeOutcome` checks its `PANEL_ROUTE` line. Step A dispatches `routedMembers`: the
   reflector and correctness-reviewer always, each other reviewer unless a trusted route
   skipped it. A result `routeOutcome` cannot trust dispatches all six and is recorded by
   a `record-all` leaf. A repo record `panelRepoValid` refuses (a repo id, branch or
   worktree path that is not safe in a fence) is never routed: the whole panel runs and
   is recorded with the reason `invalid repo record`. Every panel fence, and each of
   the Phase-6 PR leaf's checks, passes `--state` as `statePlaceholder`'s double-quoted
   placeholder, which has no apostrophe.
   After each fix pass, `runPanelReroute()` runs `reroute` for each repo with a skip left,
   and every reviewer it flips runs over the diff: after the pass-1 fix in Step D, after
   the pass-2 fix once (`dispatchRerouted`), and, when the full-suite gate ran a fix leaf
   and then passed, once more from `runReq` (`panelRerouteAfterGate`, from the route
   state `verify()` leaves in its `panelCarry` argument). An untrusted re-route
   dispatches every reviewer still skipped and records with `record-all --rerouted`,
   which flips the recorded skips instead of erasing them. After each such dispatch a
   `panel-ran` leaf per repo runs `panel_route.py ran --agent …` for the rerouted
   reviewers whose leaf returned a result; its failure is only logged, because
   Phase 6's check then holds. No fix follows the pass-2 or the gate re-route, so a
   blocking finding of a reviewer either one dispatched holds the REQ as `blocked` /
   `panel-route` (`panelLateBlocked`), its detail naming the reviewer and the finding
   (`panelLateHold`), each line prefixed `late: ` so it reads apart from the Phase-6
   hold. Both late re-routes record their findings with `record-verify` (loops 1)
   before any hold: the pass-2 one in the `reverified` record, the gate one in a
   `reverified-gate` record of what `verify()` last recorded plus each late finding,
   unfixed (`lateVerifyEntries`), since `record-verify` replaces the findings.
   At Phase 6 the PR leaf runs `panel_route.py check` per repo beside the other checks
   (an invalid repo record is reported refused with `invalid repo record`) and puts
   `pr-section` (`### Panel route`) under `## Verify` in the body; `panelHold` turns a
   refused or unreported check into `blocked` / `panel-route`, with the generic reason
   "the panel route check refused the final diff", since the check refuses for more
   than one cause; the lines it printed are the detail.
12. **The tier check (REQ-746).** `implement()` splits its tier-ordered tasks into tier
   groups (`tierGroups`) and, after the last task of each, `tierCheck()` runs one shell
   leaf (`TIER_CHECK`) with two fences from ToolkitRoot: `task_lint.py tier-check`
   (spelling variants of the `## Shared Contracts` values) and `test_baseline.py diff`
   (targeted mode). The pure `tierCheckNext` reads a pass only when both exit 0 with
   their passing lines, a fix only from exit 1 with `tier-check: blocked` or
   `tests-diff: fail`, and everything else as blocked. A fix runs one `task-implementer`
   leaf with the `VARIANT` and `NEW` lines, then the check again; at most
   `TIER_CHECK_MAX_LEAVES` (3) checks, then `blocked(id, 'tier-check', …)`, and the next
   tier never starts. The architect and Phase-3 prompts run `task_lint.py lint`.

The toolkit forbids a build step, so the pure logic stays **inline** and is
unit-tested via a shared `vm` loader (`tests/_load-pure.js`) that evaluates just
the sentinel-delimited section with the runtime globals absent.

## Phase marks and the leaf tally (REQ-742)

The script has no clock and no filesystem, so the run-outcome line's per-phase seconds and
agent counts are written by leaves. Every `agent()` call made for a REQ goes through
`reqLeaf()`, which records the leaf under the REQ's current phase in a per-REQ tally
(`startTally`, `tallyLeaf`, `takeTally`, `usageEntries` in the PURE block). After each of
Phases 0 to 7 completes, `markPhase()` dispatches one low-effort leaf that runs
`emit-run-outcome.sh record-agent-usage` for that phase's leaves (the mark counted in it),
then `record-phase`, against the primary-path state. A halted phase gets no mark; its leaves,
and Phase 8's, are flushed by the post-terminal run-outcome leaf, which itself belongs to no
phase. The Step-0 lessons leaf stamps `startedAt` with `record-phase --start --fresh` right
after it creates the state file, so Phase 0's interval starts after the worktree exists, and
a fresh run never inherits an earlier run's `phaseHistory` or `agentUsage` (a resume replays
the leaf from the journal and changes nothing). Each entry's
`tokens` is `null`: `agent()` returns the agent's text or schema object and no usage figure,
and `budget.spent()` is shared by every concurrent agent, so no per-leaf figure exists to
record (`leafTokens`). Only the preflight, the unblock scan, the marks and the run-outcome
leaf call `agent()` bare; a test pins that list.

## `adlc-innovate.workflow.js` — the `/innovate` team fan-out (REQ-741)

`/innovate` runs its competing teams through this script when the Workflow tool is
invocable, and through one Agent-tool dispatch per team otherwise (BR-22). It has the
same shape as the engine: `export const meta` first (name `adlc-innovate`, one phase,
"Teams — Phases 2 to 4 per stance"), a PURE block behind the same sentinels ending in
the same guarded export, then the orchestration. It dispatches only `pipeline-runner`
leaves, and does no git, file or state work: `/innovate` cuts every entry branch and
worktree before it runs, and records each result after it with `innovate.py team-done`.

- **Args.** `args.teams` is `[{stance, worktree, branch, prompt}]`, one entry per team to
  dispatch, each `prompt` rendered by `innovate.py team-prompt`, the one prompt builder
  (ADR-9: the runtime has no shell or filesystem, so it cannot build one). A resume passes
  only the unfinished teams, so a run given one team dispatches one leaf (BR-23).
  `args.agentNamespace` is the engine's (see [below](#the-agent-namespace-argsagentnamespace)),
  read once and validated by the same `normalizeAgentNamespace`.
- **The isolation check.** Before any `agent()`, the pure `checkIsolation(teams)` checks
  the prompts again: a second guard, not a second builder (BR-11, AC-12). It refuses when
  any team's prompt names another team's `worktree` or `branch`, matched only at a
  boundary (followed by `/`, whitespace, a quote or the end), as `innovate.py
  check-prompts` matches, so stances `ideal` and `ideal-x` both pass. It also refuses a
  team list that is empty or longer than four, a team missing a field, a stance that
  fails `^[a-z][a-z0-9-]{1,30}$`, is reserved (`gate`) or repeats, and two teams sharing a
  worktree or a branch. A reason names a team by its stance only once the stance passed
  the slug check. On a refusal the script dispatches nothing and returns
  `{refused: <reason>}`.
- **The fan-out.** One `parallel()` over the teams, each leaf
  `agent(prompt, {agentType: agentTypeFor('pipeline-runner', AGENT_NS), schema:
  TEAM_RESULT, label: 'team-' + stance})`. `TEAM_RESULT` is closed: `stance`, `outcome`
  (`built` or `halted`) and an optional `reason`, the Team-mode runner's `TEAM RESULT:`
  line. Each leaf is wrapped in its own `try`, so one team's throw or `halted` never
  stops another (BR-11, AC-6).
- **The return.** `{results}`, one per team in the order of `args.teams`, through
  `normalizeResult(stance, value)`: `built`, or `halted` with its reason; a leaf that
  threw or returned null is `{stance, outcome: 'error', reason: 'no-result'}`, a result
  naming another stance is `error` / `stance-mismatch`, and any other outcome is `error`
  / `bad-outcome`. `innovate.py team-done --outcome error` records `error` as
  `no-output`.
- **`agentTypeFor`, `normalizeAgentNamespace` and `AGENT_NAMESPACES`** are copies of the
  engine's, and `tests/innovate.test.js` holds all three byte-identical.
- **Vendoring.** `/init` copies `workflows/*.workflow.js`, so the existing glob vendors
  this file into `.adlc/workflows/` with no change of its own.

## Contents

| File | Role |
|------|------|
| `adlc-sprint.workflow.js` | The `adlc-sprint` engine — ONE self-contained file: `meta` first, the inlined PURE block (schemas + helpers behind the sentinels), then the control-flow orchestration that dispatches `agent()` leaves for all I/O. Runs only inside the Workflow runtime. |
| `adlc-innovate.workflow.js` | The `adlc-innovate` team fan-out behind `/innovate` (REQ-741): `meta` first, the PURE block (`TEAM_RESULT`, `checkIsolation`, `normalizeResult`, the engine's `agentTypeFor`), then one `pipeline-runner` leaf per team in `parallel()`. Refuses with `{refused}` before any dispatch when a prompt names another team; otherwise returns `{results}`. |
| `tests/_load-pure.js` | Reusable `vm` loader: reads the `// ==== BEGIN/END PURE ====` section of a self-contained workflow script and evaluates it with the runtime globals absent, returning its `module.exports` so `node:test` can cover the pure logic with no build step. |
| `tests/helpers.test.js` | `node:test` unit tests for the inlined pure helpers (the LESSON-008 citation boundary, the BR-7 consolidation gate, the BR-12 max-5 bound, cross-REQ merge grouping), loaded via `_load-pure.js`. Run: `node --test 'workflows/tests/*.test.js'`. See [`tests/README.md`](tests/README.md). |
| `tests/innovate.test.js` | `node:test` tests for `adlc-innovate.workflow.js`: its pure section through `_load-pure.js`, and its orchestration run from source with a scripted `agent` and `parallel`. |

## How `workflows/` is reached on both install routes (REQ-669)

The toolkit installs one of two ways, and `workflows/` is reached the same way
on both, through **ToolkitRoot** (`$ADLC_TOOLKIT_ROOT`, resolved by the canonical
root line in conventions.md 'Bash in skills'):

| Route | ToolkitRoot | The engine is at |
|---|---|---|
| symlink | the clone that `install.sh` links into the skills directory | `<clone>/workflows/adlc-sprint.workflow.js` |
| plugin | the plugin's own copy, from the substituted `${CLAUDE_PLUGIN_ROOT}` | `<plugin cache copy>/workflows/adlc-sprint.workflow.js` |

This mirrors how `templates/` and `partials/` are reached, so neither install
needs a step of its own for `workflows/`.

## Two-level path-resolution convention

Like every other shared toolkit asset (`partials/*.sh`, `templates/*.md`,
`.adlc/context/*.md`), workflow modules are resolved with a **two-level
fallback**: prefer the consumer project's vendored copy under `.adlc/`, then
fall back to the toolkit copy under ToolkitRoot.

```
.adlc/workflows/<file>                 # consumer-project copy (vendored by /init)
  ↓ if absent
$ADLC_TOOLKIT_ROOT/workflows/<file>    # canonical toolkit copy, on either route
```

`/sprint` Step 0 does this in one fence: the root line, then `[ -f ]` on each
candidate in that order, printing `SCRIPT_PATH=<path>` or `SCRIPT_PATH=missing`
(missing falls back to the legacy engine).

Why the local copy? Claude Code's sandbox blocks `Read` from paths outside the
current working directory. When the engine runs inside a git worktree (e.g.
`.worktrees/REQ-xxx/`), `$ADLC_TOOLKIT_ROOT/workflows/*` is outside it on either
route, so it is unreadable by subagents and any mid-skill `Read`. `/init` therefore vendors the **runtime
files only** — every `*.workflow.js` (by glob: `adlc-sprint.workflow.js`,
`adlc-innovate.workflow.js`) and this `README.md` — into the
consumer's `.adlc/workflows/` (alongside `templates/` and `partials/`) so the
engine works identically in a main checkout and in a worktree.

**`tests/` is NOT vendored — by design.** The `tests/` directory holds
toolkit-internal `node:test` unit tests (CommonJS `require('node:test')`) for the
inlined pure helpers; they have no purpose in a consumer repo. Worse, shipping a
`*.test.js` under `.adlc/` is a Jest landmine: in any `"type":"module"` repo, the
default Jest `testMatch` discovers `.adlc/workflows/tests/helpers.test.js`, runs
it as ESM, and fails it with `ReferenceError: require is not defined` — reddening
`npm test` and any CI gate. So `/init` copies `*.workflow.js` + `README.md`
explicitly and never `tests/` (and `rm -rf`s a stale `tests/` from an older
`/init`). `/template-drift` flags the stale directory if it lingers.

The prefer-local-then-toolkit order means a consumer project that has not re-run
`/init` since `workflows/` shipped still resolves the module from the toolkit
copy — the engine degrades gracefully rather than breaking.

## The agent namespace (`args.agentNamespace`)

The engine names its specialist agents in code (`feature-tracer`, the six panel
members, `task-implementer`, `delegate-pre-pass`, `cross-family-reviewer`, `arbiter`, `adversary`). Claude Code registers the
toolkit's agents by bare name on the symlink route and as `adlc:<name>` on the
plugin route (REQ-669 `verification.md` row 7). A wrong spelling does not fail
loudly: on the fork path an unresolved name silently became a generic agent with
no checklist. The runtime has no filesystem, so the script cannot tell the
routes apart. That the Workflow tool's `agentType` takes the `adlc:<name>`
spelling is inferred from the agent registry (row 7) and is not yet probed
(row 8 needs a model turn and was not run).

So `/sprint` decides, and passes it in:

- **`args.agentNamespace`** (string, default `""`): `"adlc:"` when `/sprint`
  runs from the plugin install, `""` on the symlink install. `/sprint` reads it
  off its own text: Claude Code substitutes `${CLAUDE_PLUGIN_ROOT}` in a plugin
  skill before the fence runs, so a non-empty value means plugin. Keep it
  identical on every `resumeFromRunId` relaunch, like `reqs` and
  `integrationBranch`. `/innovate` passes the same argument to
  `adlc-innovate.workflow.js`, by the same rule.
- The script reads it **once**, at the top of the orchestration, through the
  pure `normalizeAgentNamespace`. Only the frozen `AGENT_NAMESPACES` values, `""`
  (or an absent value) and `"adlc:"`, are accepted. Anything else, a well-shaped
  `"other:"` or a non-string included, is logged
  (by type, never by value: it is untrusted input, LESSON-008) and replaced by
  `""`, so a bad value degrades to bare names.
- Every `agentType` goes through the pure `agentTypeFor(name, ns)`, which
  normalizes again: `agentTypeFor('reflector', 'adlc:')` is `adlc:reflector`,
  and an invalid `ns` yields the bare name. `tests/helpers.test.js` pins both,
  and also reads this file's source to check that every `agentType:` is
  `agentTypeFor(<name>, AGENT_NS)` and that `args.agentNamespace` has one read
  site.

## Keeping vendored copies fresh

The canonical source of truth is this `workflows/` directory in the toolkit
repo. Consumer projects get a copy at `/init` time. To refresh a stale local
copy, re-run `/init` (`/adlc:init` on the plugin install), which overwrites the
vendored `.adlc/workflows/` from the canonical toolkit copy.
