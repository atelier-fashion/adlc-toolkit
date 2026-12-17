---
parent: proceed
section: "Pipeline State Tracking"
---

# /proceed — Pipeline State Tracking

Companion to `proceed/SKILL.md` (REQ-661). Its "Pipeline State Tracking" section sends you here before Step 0. Read this file whole, then return to `proceed/SKILL.md` at "Run-outcome telemetry (REQ-648)". The Gate Protocol below is what every phase's **Gate** line applies.

## Pipeline State Tracking

**CRITICAL**: You MUST maintain a state file to track pipeline progress. This prevents phases from being skipped during long-running pipelines.

**State file location**: `.adlc/specs/REQ-xxx-*/pipeline-state.json`

**Schema**:
```json
{
  "req": "REQ-xxx",
  "branch": "feat/REQ-xxx-short-description",
  "startedAt": "2026-03-27T10:00:00Z",
  "completed": false,
  "currentPhase": 0,
  "completedPhases": [],
  "integrationBranch": "staging",
  "phaseHistory": [
    { "phase": 0, "name": "Create Worktree", "completedAt": "2026-03-27T10:01:00Z" }
  ],
  "repos": {
    "web": {
      "primary": true,
      "path": "/absolute/path/to/web",
      "worktree": "/absolute/path/to/web/.worktrees/REQ-xxx",
      "branch": "feat/REQ-xxx-short-description",
      "integrationBranch": "staging",
      "touched": true,
      "prUrl": null,
      "merged": false,
      "snapshotBranch": null,
      "snapshotPR": null
    },
    "api": {
      "primary": false,
      "path": "/absolute/path/to/api",
      "worktree": "/absolute/path/to/api/.worktrees/REQ-xxx",
      "branch": "feat/REQ-xxx-short-description",
      "integrationBranch": "main",
      "touched": true,
      "prUrl": null,
      "merged": false,
      "snapshotBranch": null,
      "snapshotPR": null
    }
  },
  "mergeOrder": ["api", "web"],
  "phase4": {
    "currentTask": null,
    "completedTasks": [],
    "failedTasks": []
  },
  "conflictsResolved": [],
  "closeOut": { "status": "ok", "at": "2026-03-27T10:45:00Z" },
  "harness": { "version": "5.4.0", "sha": "c013262" },
  "validateAttempts": { "phase1": 1, "phase3": 2 },
  "verify": { "findings": [ { "severity": "Major", "file": "partials/forge.sh", "title": "…", "class": "unanchored-marker-regex", "lessonId": "LESSON-404", "fixed": true } ], "loops": 1, "consolidatedAt": "2026-03-27T10:36:00Z" },
  "lessonsWritten": ["LESSON-605"],
  "lane": {
    "initial": "lite",
    "current": "full",
    "forced": false,
    "skippedPhases": [1, 2, 3],
    "escalations": [ { "at": "2026-03-27T10:30:00Z", "phase": 5, "trigger": "blocked-path", "detail": "packages/domain/src/page.ts", "actor": "solo" } ],
    "overrides": []
  },
  "lessons": {
    "step0": { "query": { "components": ["adlc/proceed"], "domain": "adlc", "stack": [], "concerns": [], "tags": [] }, "lessons": [ { "id": "LESSON-604", "title": "…", "path": ".adlc/knowledge/lessons/LESSON-604-….md", "component": "adlc/proceed", "score": 11, "kind": "process" } ], "cap": 10, "retrievedAt": "2026-03-27T10:01:00Z" },
    "tasks": { "TASK-012": { "query": { "components": ["adlc/partials/forge", "adlc/partials"] }, "lessons": [ { "id": "LESSON-582", "newerThanSpec": true } ], "cap": 15, "retrievedAt": "2026-03-27T10:20:00Z" } },
    "phase5": { "query": { "components": ["adlc/proceed"] }, "lessons": [], "cap": 15, "retrievedAt": "2026-03-27T10:35:00Z" }
  }
}
```

`lane` is optional and additive (REQ-652): written at Step 0 only when the spec carries a `lane` key. Absent means the full lane, and a state file without it parses and runs unchanged. `initial` and `current` are the lane the run started on and the one it is on now; `skippedPhases` lists the phases a lite run recorded as skipped; `escalations` gets one entry per escalation, appended before the pipeline continues; `overrides` gets one entry, `{ at, phase, sha, triggers, pairs, actor }`, each time the operator answers halt #4 with "keep lite", where `pairs` are the exact `<trigger>: <detail>` strings the operator saw and `sha` the commit they saw them at; a later check halts again on any pair not listed or whose file changed since, and a `check-error` is never overridden. The spec frontmatter is the authority on the lane when a run starts, because state files are gitignored and machine-local; once the object exists, `lane.current` decides every lane branch of that run (each phase's "Lite lane" note included), so a lost escalation commit cannot put an escalated REQ back on the lite lane.

`lessons` is optional and additive (REQ-647): one LessonSet per retrieval point — `step0` at Step 0 item 7, `tasks["TASK-xxx"]` before each Phase-4 task, `phase5` before Phase 5 Step A — each `{ query, lessons[], cap, retrievedAt }` without the loaded text. `partials/lessons.sh` writes it, at the moment the set is computed, to the **primary repo path's** copy (`<repos[<primary>].path>/.adlc/specs/REQ-xxx-*/pipeline-state.json`, the same target as Step 8b's terminal record, because the worktree copy is deleted at teardown; when that spec directory does not exist on the primary checkout, the worktree's copy). Absent means "no lessons recorded"; `/status`, resume and both sprint engines read a file without it unchanged, and nothing reads it for control flow. Retrieval is never a gate: a `lessons: unavailable — <reason>` result is logged and the phase continues without lessons. Contract: `partials/lessons.md`.

`closeOut` is optional and additive (BUG-249): written by the Step 8b close-out
actor — `/wrapup --close-out` writes `status: "ok"`; the orchestrator that invoked it
writes `status: "failed", reason: "<why>"` when the mode exits non-zero. Absent means
"close-out not recorded"; nothing reads it for control flow. `/status` reports
`failed` under its Stale Pipeline State heading.

`harness`, `validateAttempts`, `verify` and `lessonsWritten` are optional and
additive (REQ-648): the facts the run-outcome line is derived from, each written
by code at the moment it occurs (**Run-outcome telemetry**, `proceed/phases-telemetry.md`), to the
primary-path copy, as `lessons` is. `harness` is the toolkit's `{version, sha}`
at Step 0, before any pull; `validateAttempts` the attempt counts at Phases 1 and
3; `verify` the consolidated Phase-5 findings, each with a `class` and a `fixed`
flag; `lessonsWritten` the `/wrapup` lesson outcome (recorded at the end of its Step 4) (`LESSON-` ids, or the string
`NO_ENTRY`). `lessons.acknowledged`, written by `ack-check --record`, belongs to
the same record. Absent means not recorded: the emitter prints `-` or `0` for
what it derives from a missing key, and nothing reads any of them for control
flow.

`crossFamilyReview`, and three fields of a `verify` finding, are optional and
additive (REQ-722). `crossFamilyReview.<repo>` is
`{ status, reason, implementerFamily, reviewerFamily, findingCount, droppedCount, declinedCount }`:
`status` is `ran` or `skipped`, `reason` is present only on a skip and is one of
`cross_family.py`'s `SKIP_REASONS`, and both families are `ModelFamily` values. Its
one writer is `run_outcome.py record-cross-family`, called by the cross-family
review partial at the moment the review runs or skips, into the primary-path copy as
`verify` is; `declinedCount` is derived from `verify` on every write. A finding's
`source` lists who raised it (`panel`, `cross-family`, or both), `disposition` is
`fixed`, `deferred` or `declined`, and `declineReason` is the redacted reason for a
decline. An R3 re-record that omits `disposition` or `declineReason` keeps the
earlier entry's (same file and normalised title), and `source` only grows, so Step D
cannot erase a decline. Absent means not recorded (a run before REQ-722, or a lite
run), never `ran`; `/status`, resume and the emitter read a file without them
unchanged. `record-harness --fresh` clears `crossFamilyReview` with the other
run-outcome keys, and the exec engine's close-out keeps the primary path's copy.

`arbiter`, and a `verify` finding's `verdict`, are optional and additive (REQ-723).
`arbiter` is `{ passes, observations }`. `passes` holds at most two entries, one per
pass, each `{ pass, status, reason, arbiterFamily, scope, counts, verdicts, at }`:
`status` is `pending` (scoped, no verdict yet), `ran` or `skipped`; `reason` is present
only on a skip and is one of `subagent-mode`, `no-subagents`, `no-blocking-findings`,
`invalid-output` or `no-consolidation` (no R3 record to scope from); `counts` are the verdicts by kind and how each `upheld` came about.
`observations` are `{ pass, file, line, title }`: defects the arbiter noticed that no
finding describes, which never block. A finding's `verdict` is
`{ verdict, severity, evidence, reason, arbiterFamily, pass, at }`, plus `proposed`,
`rejected` or `missing` when the arbiter's answer was rewritten to `upheld`. The one
writer of both is `tools/delegate/arbiter.py`, at the moment a pass is scoped, recorded
or skipped (`proceed/phases-arbiter.md`). R3 never passes `verdict`: a re-record keeps
each entry's by the same key as `disposition`, or takes it back from
`arbiter.passes[].verdicts`. `disposition` gains `unresolved`, for a finding the
arbiter upheld in pass 2 that its one fix pass did not fix. Absent means no arbiter
ran (a run before REQ-723, or a lite run); `/status`, resume and the emitter read a
file without them unchanged, and only Step C and Phase 6 of the run that wrote them
read them for control flow, a resume deciding from `arbiter.passes` and never from
whether a reply file exists. `record-harness --fresh` clears `arbiter` with the other
run-outcome keys, and the exec engine's close-out keeps the primary path's copy.

`specAttack` is optional and additive (REQ-740): the adversary's Phase-1 attack on the
spec (`proceed/phases-adversary.md`). It is
`{ status, skipReason, stage, spec, base, verdict, findings, coverage, specChanged, revalidateFrom, at }`,
each finding `{ ref, severity, confidence, location, breakScenario, refutationAttempt, disposition, note, proposed, verdict, evidence, rejected }`
and `coverage` `{ lensesRun, lensesSkipped: [{ lens, reason }], rules: [{ rule, status, reason }] }`,
with only the keys that apply present. Its one writer is `tools/delegate/spec_attack.py`,
at each stage of the attack, into the primary-path copy as `verify` is.
`status` is `ran` or `skipped`; a skip carries only `skipReason` (`disabled-by-config`,
`lite-lane` or `invalid-output`) and `at`. `stage` is the progress record, one of
`attacked`, `proposed`, `judged`, `fixed`, `questions`, `answered` and `done`. `spec` is
the spec's path in the worktree and `base` the SHA-256 of its bytes at `HEAD` when it was
attacked, the spec the arbiter judges declines on. Each finding has a `ref` (`A1`, `A2`,
…), a lowercase `severity` (`critical`, `major`, `minor`) and `confidence`, its free text
redacted and cut, and once proposed a `disposition` (`fixed`, `declined`, `deferred`,
`open-question`) with a `note`; a proposed decline the arbiter did not let stand is
`fixed` with `proposed: declined`, the arbiter's `verdict` and `evidence`, and `rejected`
saying why. `coverage` is the adversary's coverage statement, every numbered BR and AC
marked `attacked` or `not-attacked`. `specChanged` says whether the fix pass or the
answers changed the spec, and `revalidateFrom` is `validateAttempts.phase1` when it did,
so the second `/validate` loop numbers its attempts on from it. Absent means the attack
was not recorded (a run before REQ-740); `/status`, resume and the emitter read a file
without it unchanged, and only Phase 1 and Phase 6 of the run read it for control flow,
a resume deciding from `stage` and never from whether a reply file exists.
`record-harness --fresh` clears `specAttack` with the other run-outcome keys, and the
exec engine's close-out keeps the primary path's copy.

`agentUsage` is optional and additive (REQ-742): a list of `{ phase, agent, tokens, at }`,
`phase` 0–8, `agent` a constrained name (`^[a-z0-9][a-z0-9._-]{0,63}$`), `tokens` a
non-negative integer or `null`, `at` the writer's stamp. It is written only by code, through
`run_outcome.py record-agent-usage`, from a usage figure the harness itself returned: the
workflow engine writes one entry per `agent()` leaf (its `tokens` `null`, because the runtime
returns no per-leaf usage), and the exec engine one `session` entry per phase from the
session transcript an adapter declares (`exec.usage_transcript`). A solo `/proceed` and a
`/sprint` subagent-mode runner write none: the Agent tool hands no usage back, and nothing
the model relays is recorded. The workflow engine also writes `phaseHistory` through
`record-phase`, and `startedAt` through `record-phase --start`. Absent means not recorded;
the emitter derives the line's `phaseAgents` from it and nothing reads it for control flow.
`record-harness --fresh` clears it with the other run-outcome keys.

`verify.panel` is optional and additive (REQ-745): one entry per Phase-5 panel member per touched repo, `{ agent, repo, status, rule, reason, model, rerouted, ran, at }`. `status` is `dispatched` or `skipped`; `rule` (one of `panel_route.py`'s closed rule ids) and `reason` are present only on a skip, `model` only on a dispatch (the agent file's `model:`, `inherit` when it names none, or `inline` for a checklist run inline), `rerouted: true` only on an entry a re-route (or `record-all --rerouted`) turned from `skipped` to `dispatched`, and `ran: true` once `ran` recorded that the re-routed reviewer ran; the Phase 6 check refuses a re-routed entry without it. Its one writer is `tools/adlc/panel_route.py` (`route`, `record-all`, `reroute`, `ran`), which rewrites one repo's entries in one write to the primary-path copy and never erases a re-route or its `ran`; `run_outcome.py record-verify` keeps it when it rewrites `verify`. Absent means the whole panel was dispatched (a run before REQ-745, or a lite run, which has no panel); `/status`, resume and the emitter read a file without it unchanged. Only Phase 5's dispatch and Phase 6's route check read it for control flow, and the run-outcome line's `panelSkips` is derived from it.

`testsGate` is optional and additive (REQ-743): `{ attempts: [{ at, baseSha, verdict, newFailures }] }`, one entry per run of the full-suite gate (`proceed/phases-tests.md`), appended by `tools/adlc/test_baseline.py gate` to the primary-path copy as `verify` is. `verdict` is `pass`, `fail` or `unjudged`; the gate counts the `fail` entries to decide the next one: back to Step C for the first two, the "test failures" error handling for the third, and at once for `unjudged`. Absent means the gate has not run (a run before REQ-743, or one still in Phase 4 or 5); `/status`, resume and the emitter read a file without it unchanged, and only the gate reads it for control flow.

`baseChecks` is optional and additive (REQ-747): one entry per rolling base check (`proceed/phases-base-check.md`), `{ at, phase, tier, baseSha, rc, overlapPaths, action, fetched }`, plus `reason` on `blocked` (`in-flight`, `phase-7-conflict`, `unresolved`) and `setup-error`, and `conflicts` on a `merged-base`. `phase` is 4, 5 or 7, `tier` the Phase-4 tier (`null` elsewhere), `action` one of `none`, `merged-base`, `blocked` and `setup-error`, and `fetched` is `false` when the check used the ref the engine fetched before an exec launch. Its one writer is `tools/adlc/base_check.py`, which appends to the primary-path copy, as `testsGate` is written, at the moment of each outcome; a resolved conflict also appends its `conflictsResolved` entry in the same write. Absent means no check ran (a run before REQ-747); `/status`, resume and the emitter read a file without it unchanged, and nothing reads it for control flow.

`innovate` is optional and additive (REQ-741): the record of a bake-off, in which the
innovate skill has competing teams build one validated spec and the operator picks the
entry that ships. It lives only in the primary-path copy, as `verify` does; the REQ
worktree's copy and a team's seeded state (rule 3c) never hold it. Its writers are
`tools/delegate/innovate.py`, and `tools/delegate/innovate_gate.py` for the gate's and
each entry's check results. Absent means no bake-off. Its `status` is one of `drafting`,
`in-progress`, `stopped`, `released`, `shipped` and `proceed-instead`. The bake-off's mark is a `status` of
`in-progress` or `stopped`: while it is there, Step 0 item 1 refuses the REQ and every
`/sprint` engine excludes it, whatever the REQ's status and however long its phase has not
moved, and only the innovate skill resumes the run or clears the mark. `--release` turns
`stopped` into `released`, and the ship's last step turns `in-progress` into `shipped`,
after rule 3c's record and before Phase 5. `proceed-instead` (REQ-749) is the end of a
brief step whose operator chose no bake-off: it is neither the mark nor a draft, so
nothing refuses `/proceed REQ-xxx`, and the run-outcome object's `outcome` reads
`proceed-instead`. The rest of the object (`stage`, `run`,
`pending`, `halts`, `entries`, `sizing` and the others) is the skill's own: `/status` prints it
through the tool's `status` verb, and no phase reads it for control flow. It is not a run-outcome key, so
`record-harness --fresh` never clears it and the run number is never reset.

`status`, `approval` and `exec` are optional and additive (REQ-659): they exist only on a run of the `/sprint` exec engine, and absent means everything above behaves as it always did. `blockers`, `completed`, `currentPhase`, `completedPhases`, `phaseHistory`, `repos[*].merged`, `conflictsResolved` and `closeOut` keep their meanings. `status` is one of `running`, `awaiting_approval`, `approved`, `merging`, `merged`, `blocked`, `failed`, `rejected`, `stalled`. `approval` is `{ action, repos, prs, deploy, command, requestedAt, decision, decidedAt, decidedBy, channel, callerPid, reason, holdBehind }`: the model writes the first group as display data at the merge gate, and `action` is the closed value `merge`; the decision fields are a mirror of the orchestrator's ledger, which is outside every working copy and is the only record an approval is executed from. `exec` is `{ engine, harness, strategy, workingCopy, pid, closeOutPid, sessionId, startedAt, promptPath, logPath, stalledAt, trustMechanism, trustGrantedAt, trustRevokedAt, exitCode, exitClass, abortedBy, abortedAt, abortedFrom, abortedPid, abortedChannel, checkedVersion, launchStarted, sessionVersion, closeOutSessionVersion }`, holding file names and never the run directory. `checkedVersion` is the `--version` the gate that admitted the latest launch read, `launchStarted` that launch's start in epoch seconds, and `sessionVersion` and `closeOutSessionVersion` the REQ-738 reads of the session's own record (`{result, version, record, reason, checked, launch}`, the record path `~`-relative), on an adapter that declares `exec.session_record`. While the harness process is alive the orchestrator never writes the working-copy file; its fields go to its own run directory and are merged into the primary-path copy after the process exits, and that copy is then authoritative. The engine's gate on a close-out's chore PR may also leave `closeOut.status` at `needs-review`, with the PR open.

The `repos` block is the canonical registry for this pipeline run. Every cd/commit/push/PR/merge operation reads the target repo's `path` or `worktree` from here — never from cwd inference. `touched: true` means at least one task targets this repo; untouched repos skip Phases 4–8. `mergeOrder` is the list of touched repo ids in the order Phase 8 will merge them (primary is always a member).

`integrationBranch` is the primary repo's integration branch, resolved at Step 0 item 4. `repos[<id>].integrationBranch` is each repo's own, resolved the same way from that repo's config and confirmed on its own `origin` (BUG-312): in the example, `api` has no `staging` branch, so it integrates into `main` while the primary integrates into `staging`. Wherever a phase uses `<integrationBranch>` for a repo (its PR base, its diff and trial-merge base, its merge target, its rebase), it reads `repos[<id>].integrationBranch`, and only a state file written before BUG-312, which lacks that key, falls back to the top-level value.

**Single-repo mode**: `repos` contains exactly one entry with `primary: true, touched: true`, and `mergeOrder` is `[that-one-id]`. All phase logic still reads from `repos` — there is no separate code path.

The `phase4` block tracks task-level progress during implementation so that a mid-Phase-4 context compression can resume from the exact task in progress rather than restarting the phase. `currentTask` holds the TASK-xxx ID being worked on right now; `completedTasks` holds IDs of tasks whose status is `complete` and whose commit has landed; `failedTasks` holds IDs that hit unrecoverable errors and were surfaced to the user. Other phases do not need sub-state.

The `conflictsResolved` array is the audit record for every merge or rebase conflict that was **resolved** during this run — by the runner, by the user on a halt, or by anyone else — one entry per event, appended **at the moment of resolution, before the pipeline continues** (BUG-212). It is not a control-flow input: nothing reads it to decide what to do next, which is exactly why it was never written before — the only record of a mid-run resolution was the runner's closing narrative, and a runner that said nothing left no trace. Entry schema is in `agents/pipeline-runner.md` ("Conflict resolution record"). **Additive and optional**: a state file without the key parses and processes unchanged, and absent reads as "no conflicts were resolved", never as a missing value. A *clean* auto-rebase is not a resolution and appends nothing; a `blocked` halt that was never resumed appends nothing either — the entry records that a conflict was *resolved*, not that one occurred (`blockers` already records that).

The `snapshotBranch` and `snapshotPR` fields on each `repos.<id>` entry are **deprecated as of REQ-380**. The skill no longer writes them; they remain in the schema for read-back compatibility with state files written between REQ-362 and REQ-380. A missing or null value is the expected state on all new runs. Snapshot promotion (the `staging → main` PR creation that previously ran in Phase 8a) is now handled out-of-band by a per-project workflow on staging-tip CI greenness; consult the project's CI configuration.

**Gate Protocol — follow exactly**:

1. **Initialize** the state file at the start of Step 0 with `currentPhase: 0, completedPhases: [], completed: false, repos: {...resolved from config...}, mergeOrder: [...], phase4: { currentTask: null, completedTasks: [], failedTasks: [] }`
2. **Before starting any phase**: read `pipeline-state.json` (the boundary call below does this check). Verify `currentPhase` equals the phase you're about to start AND the previous phase is in `completedPhases`. If either check fails, **STOP** — you skipped a phase. Go back and complete it.
3. **After completing any phase**: append the phase number to `completedPhases`, append an entry to `phaseHistory` with the completion timestamp, set `currentPhase` to the next phase number. The boundary call below makes this write; never edit the three keys by hand.
3a. **Skipped phases still pass through the gate (REQ-652 ADR-5)**: a lite run appends `1`, `2` and `3` to `completedPhases` at Step 0, each with a `phaseHistory` entry carrying `"skipped": "lite"`, so rule 2 holds unchanged at Phase 4. An escalation appends an `{ "event": "escalated" }` history entry, trims `completedPhases` to `[0]` and sets `currentPhase` to `1`; `phaseHistory` stays append-only.
3b. **A bake-off's Phase-1 rewind (REQ-741 ADR-3)**: when the innovate skill runs Phase 1 again (a new run after a stop whose spec or brief changed, or an edit at its `gate-refused` halt), the `rewind` verb of `tools/delegate/innovate.py` appends an `{ "event": "innovate-rewind", "run": <n>, "reason": <why>, "at": <now> }` entry to `phaseHistory`, trims `completedPhases` to `[0]` and sets `currentPhase` to `1`, so rule 2 holds at Phase 1; `phaseHistory` stays append-only. It moves `specAttack` and `validateAttempts.phase1` out of the primary-path copy into that run's `innovate.rewinds` entry (as `specAttack` and `validatePhase1`), so rule 9's attack runs again from an empty record and `/validate` numbers its attempts from 1. Only that verb writes a rewind, and only while `innovate.status` is `in-progress`.
3c. **A bake-off's seeded team state and its ship (REQ-741 ADR-4)**: before a team is dispatched, the `prepare-teams` verb of `tools/delegate/innovate.py` writes the team's own `pipeline-state.json`, under the spec directory in the team's worktree, from the REQ's state after Phase 1. It holds `completedPhases` `[0, 1]`, `currentPhase` `2`, `completed` `false` and a fresh `startedAt`; the REQ's `phaseHistory` plus an `{ "event": "innovate-seeded", "run": <n>, "stance": <name>, "gateCommit": <sha>, "at": <now> }` entry; `branch` set to the entry branch; `repos` with the primary alone, its `path` and `worktree` set to the team's worktree and its `branch` to the entry branch; `mergeOrder` `[<primary>]` and a fresh `phase4`; and `req`, `integrationBranch`, `harness`, `lane`, `specAttack`, `validateAttempts` and `lessons.step0` copied as they are. It holds no `prNumber`, `prUrl` or other PR key, and no `innovate`. So rule 2 holds at Phase 2, rule 5 holds because seeding is the team's Step 0, rule 9 holds because the attack is done, and every state write of the team's Phases 2 to 4 resolves to that file, never to the REQ's. At the ship, its `ship` verb fast-forwards the REQ branch to the winning entry's head, appends `2`, `3` and `4` to the REQ's `completedPhases`, each with a `phaseHistory` entry carrying `phase`, `name`, `completedAt` and `innovate: { run, stance, head }` (`head` is the winning entry's head as judged, never the report commit after it), and sets `currentPhase` to `5`, so rule 2 holds at Phase 5 as rule 3a's skipped entries make it hold at Phase 4.
4. **Phase 4 task-level writes**: When starting a task, set `phase4.currentTask` to its TASK-xxx ID. When its commit lands (in the task's target-repo worktree), append the ID to `phase4.completedTasks` and clear `currentTask`. On unrecoverable failure surfaced to the user, append to `phase4.failedTasks` instead. The `task-start` and `task-done` calls below make these writes.
5. **Worktree paths are immutable post-Step-0**: once Step 0 records `repos[<id>].worktree`, every subsequent phase (1–8) MUST read the path from state and MUST NOT re-derive it from cwd, the REQ id, or any naming convention. This applies on the happy path, not just on resume. (Step 0 itself reads cwd exactly once — at item 2 of Step 0 — to initialize the registry, then freezes the path into state; the prohibition starts from the moment Step 0 completes.)
5b. **Resume from interruption**: If the state file already exists when you start, read it and resume from `currentPhase`. Step 0's lane read still runs first (it is resume-safe): it reads `lane.current` from state rather than the spec, and it handles a `--full` passed on this invocation before the next phase starts. Trust `repos` as the source of truth for worktree paths. If `currentPhase` is 4 and `phase4.currentTask` is non-null, resume that specific task (re-read its file, use `repos[<task.repo>].worktree` for every git/file operation, re-check whether its commit already landed, continue or restart as appropriate) before moving to the next task in the dependency graph. Never replay tasks already in `completedTasks`.
6. **If context has been compressed**: re-read `pipeline-state.json` before doing anything and treat it as the source of truth for `currentPhase`, `repos`, and `phase4`. Do not rely on memory of which phase, task, or repo you're in.
7. **Per-repo writes during Phases 6–8**: when a PR is created, write its URL to `repos[id].prUrl`. When a PR merges, set `repos[id].merged = true`. These writes let a mid-Phase-8 interruption resume merges in order without double-merging.
8. **On completion**: After Phase 8 (Wrapup) finishes, set `"completed": true` in the state file.
9. **Phase 1 ends on the spec attack's record (REQ-740)**: on the full lane, do not append `1` to `completedPhases` until `specAttack` is `skipped` or at stage `done` and the attack's binding check exits 0 (`proceed/phases-adversary.md` "Step 8"). A run resumed with `currentPhase` at `1` after `/validate` approved resumes the attack from `specAttack.stage`, by that file's resume table, and never dispatches the adversary a second time.

Each phase in `proceed/SKILL.md` has a one-line **Gate** reminder. The full protocol above applies to every gate.

## The boundary call (REQ-748)

Every record due at a phase or task boundary is one call, `adlc phase`, the installed
toolkit's CLI (`tools/adlc/phase_cmd.py`). It makes the boundary's records in one process
and in a fixed order: the already-recorded check (a boundary already recorded is a
no-op that reprints its lines and exits 0, never a STOP), item 2's gate check (item 9's
spec-attack condition stays yours to check before Phase 1's call), the gate or `phase4` write stamped at the moment of the call, that boundary's
run-outcome record (R1, R4 or R5 in `proceed/phases-telemetry.md`), then its lessons
line. A run-outcome record that fails prints its `run-outcome:` line and the call goes
on; a gate check that fails prints the STOP message above, writes nothing and exits 1.
Relay every line it prints. The last lines are `currentPhase=`, `completedPhases=` and
`currentTask=`, the values the next step reads.

`<run-state>` is the run's own state file, `.adlc/specs/REQ-xxx-<slug>/pipeline-state.json`
in the primary worktree, where the gate and `phase4` fields live. `<state>` is the
primary-path copy (above), where the run-outcome and lessons records go. Each fence names
both copies it touches, and the call writes each record to the copy its step names.

| Boundary | Call |
|----------|------|
| the end of Step 0 | `end 0`, which is R1 (`proceed/phases-telemetry.md`) |
| the end of Phases 1 to 7 | `end <N>` (the fence below); it holds the next phase's check, so a straight run makes no `start` call |
| a resume, before the phase in `currentPhase` | `start <N>` |
| before and after each Phase-4 task | `task-start` and `task-done` |
| Phase 8, after the merge and before the close-out skill | `carry`, which is R4 (Step 8b) |
| Phase 8, after the close-out skill and before teardown | `end 8` (Step 8b, `proceed/phases-6-8-ship.md`) |
| every terminal | `terminal`, which is R5 |

The end of a phase. This fence does not run on reading this file: it runs once a phase's
last step is done, and never before. `<phase-number>` is the phase just completed, 1 to 7.
`<attempts>` is the last `/validate` attempt number at Phases 1 and 3, which the call
records again (R2 already did, and the count only grows), and empty at every other phase.
At Phase 5 it also prints the `Lessons loaded (phase5): …` line.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase end "<phase-number>" --state "<run-state>" --outcome-state "<state>" --validate-attempts "<attempts>"
```

A resume. This fence does not run on reading this file: it runs once, when a resumed run
is about to start the phase in `currentPhase`. Exit 1 is the STOP above.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase start "<phase-number>" --state "<run-state>"
```

A Phase-4 task. These fences do not run on reading this file: `task-start` runs before the
task's work begins, `task-done` once its commit has landed. `task-done` also prints the
task's `Lessons loaded (task TASK-xxx): …` line, recomputed from the state record.
`<failed>` is empty, or `yes` for a task whose unrecoverable failure was surfaced to the
user, which records it in `phase4.failedTasks` instead.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase task-start "<TASK-xxx>" --state "<run-state>"
```

This fence does not run on reading this file either: it runs once the task's commit has
landed, or once its failure has been surfaced to the user.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase task-done "<TASK-xxx>" --state "<run-state>" --outcome-state "<state>" --failed "<failed>"
```

Records written at the moment of an event are not boundary records and keep their own
fences: R2 before each `/validate` attempt, R3 at Phase 5, the delegate pre-pass marks, the
arbiter's, the cross-family and the spec attack's records, the lessons `select` calls, and
the rolling base check (`proceed/phases-base-check.md`), which merges code and can halt. No
`adlc phase` call runs a base check.
