---
id: REQ-742
title: "The run-outcome line reports how long each /proceed phase took and, where the harness reports it, what each phase's agents spent"
status: draft
deployable: false
created: 2026-12-15
updated: 2026-12-15
component: "adlc/proceed"
domain: "adlc"
stack: ["python", "shell", "markdown"]
concerns: ["observability", "cost", "performance"]
tags: ["telemetry", "run-outcome", "pipeline-state", "phase-timing", "token", "cost"]
lane: "full"
lane_reason: "adds keys to the run-outcome record and the pipeline-state schema (criterion 1) across run_outcome.py, check-run-outcomes.sh, phases-state.md, phases-telemetry.md and the workflow engine (criterion 5)"
lane_forced: false
---

## Description

An operator called a `/proceed REQ-740` run "miserably slow", and nothing on disk can say which phase was slow. `pipeline-state.json` already timestamps each phase in `phaseHistory`, and the run-outcome line (REQ-648) is the per-run record that `check-run-outcomes.sh` aggregates. The line carries one duration, `elapsed_s`, for the whole run, and nothing per phase or per agent. So every efficiency claim, including those in `.adlc/knowledge/proposals/proceed-efficiency.md`, rests on one person's recollection of one run.

This REQ adds two derived facts to the line: seconds per phase, taken from `phaseHistory`, and, when the harness reports it, the tokens and agent count spent in each phase. It also adds a `--cost` report that summarises them across runs. This is the measurement that REQ-743 to REQ-748 are judged against, and it ships first.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| RunOutcome | phaseSeconds | object `{ "<phase>": int }` | optional; keys are the phase numbers `0`–`8` that have a measurable interval; values ≥ 0 |
| RunOutcome | phaseAgents | object `{ "<phase>": { agents: int, tokens: int \| null } }` | optional; present only when at least one agent record exists |
| PipelineState | agentUsage | array of `{ phase, agent, tokens, at }` | optional, additive; written by code when an agent returns, never by the model's own account |
| CostReport | per phase | `{ runs, medianSeconds, p90Seconds, medianTokens }` | printed by `check-run-outcomes.sh --cost` |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| agent_usage_recorded | an agent dispatched by a phase returns and the harness exposes its usage | phase, agent name, tokens |

## Business Rules

- [ ] BR-1: `phaseSeconds` is derived by `run_outcome.py` from `phaseHistory` and `startedAt` in state at emit time. The caller passes nothing (informed by REQ-648).
- [ ] BR-2: A phase's interval runs from the previous phase's `completedAt` (Step 0 uses `startedAt`) to its own `completedAt`. A phase recorded `"skipped": "lite"` gets no key. An `{ "event": "escalated" }` entry starts a new interval and never yields a negative or doubled value.
- [ ] BR-3: A resumed run whose `phaseHistory` has two completions of one phase reports the sum of its intervals, and an interval that spans a gap where no session was running counts once (informed by LESSON-719).
- [ ] BR-4: `agentUsage` is written only by code that reads a usage figure the harness itself returned: the `/sprint --workflow` runtime, which returns each `agent()` leaf's usage to the script, or the exec engine's own session transcript. The Agent tool does not hand usage back to a solo `/proceed` or to a `/sprint` subagent-mode runner, so those runs write nothing and `phaseAgents[*].tokens` is `null`, never an estimate or a figure the model relays (informed by LESSON-961).
- [ ] BR-5: Every new key is optional and additive. A state file without them emits a line exactly as today, and no reader uses them for control flow (informed by REQ-648).
- [ ] BR-6: The emitter still always exits 0. A malformed timestamp drops that phase's key and prints one `run-outcome:` stderr line; it never fails the emit.
- [ ] BR-7: `check-run-outcomes.sh --cost` keeps only the latest line for each REQ, as the existing readers do, and reports per phase the run count, the median and p90 seconds and, where present, the median tokens. A phase with no data says so rather than printing 0.
- [ ] BR-8: Phase 1's interval includes REQ-740's adversary spec attack. No separate key is added for it, and it is reported under phase `1`.
- [ ] BR-9: The `/sprint --workflow` and `--exec` engines record the same `phaseSeconds` from the same state keys, so the cost report compares engines like for like.

## Acceptance Criteria

- [ ] A state file with phases 0–8 completed in order yields 9 `phaseSeconds` keys whose sum equals `completedAt(8) − startedAt` within one second.
- [ ] A lite run yields no keys for phases 1–3.
- [ ] A state file from before this REQ emits a line byte-identical to the current emitter's, `elapsed_s` included.
- [ ] A resumed run with a repeated Phase 4 completion reports one summed `4` key.
- [ ] `check-run-outcomes.sh --cost` on a fixture log of 3 REQs prints the median and p90 per phase, and `no data` for a phase none of them recorded.
- [ ] Under the workflow engine, each Phase-5 panel agent's returned usage lands in `agentUsage`, and `phaseAgents["5"].agents` equals the number of panel dispatches.

## External Dependencies

- None

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/742` on `origin`; REQ-740 and REQ-741 were checked as taken).
- `phaseHistory[].completedAt` is written at every phase transition by the Gate Protocol (`proceed/phases-state.md` rule 3); a phase that skipped the write is reported as missing, not guessed.
- The REQ-740 timings quoted in the proposal (each reviewer 4–5 min, 200–240k tokens) came from the operator, not from a record. This REQ is what turns such figures into records (informed by LESSON-751).

## Open Questions

- None open. Resolved by the operator on 2026-12-15: the Agent tool reports per-agent usage only under the workflow runtime. BR-4 records tokens on the workflow and exec engines, and `null` elsewhere. `phaseSeconds` covers every engine.

## Out of Scope

- Any change to pipeline behavior driven by these numbers. They are observability only.
- Dollar cost: prices change, and the report stays in seconds and tokens.

## Retrieved Context

- BUG-299 (bug, score 9): The Phase-5 delegate pre-pass disagrees with itself in four places: a local-main diff base, a temp file the fe
- LESSON-626 (lesson, score 9): A rule written about one actor does not settle the case for another — bound machine conflict-resolution to a p
- BUG-212 (bug, score 9): A conflict resolved during a pipeline run leaves no machine-readable trace — the only record is the runner's c
- REQ-648 (spec, score 8): Per-run outcome telemetry: one record per pipeline run, sprint recurrence report, and an /analyze harness-fide
- REQ-652 (spec, score 8): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and
- REQ-740 (spec, score 7): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- LESSON-934 (lesson, score 7): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: conf
- BUG-307 (bug, score 7): No fence hands an exec session the skill flag its telemetry fences take, so every exec telemetry record says n
- BUG-308 (bug, score 7): /analyze and /spec lose the skill flag between their telemetry fences, so every record they write says no-flag
- LESSON-924 (lesson, score 7): Splitting one shell's steps into fences keeps its one-shell habits: print every handle a later fence needs, dr
- REQ-722 (spec, score 7): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can
- LESSON-906 (lesson, score 7): A fix pass is new code: narrowing a detector to drop one false positive opened false negatives that only the c
- LESSON-899 (lesson, score 7): A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning
- BUG-289 (bug, score 7): An exec session that stamps the harness before the state file exists can report `blocked` and lose the launch
- LESSON-729 (lesson, score 7): Split parallel fix groups so a contract's writer and its readers land in the same group — file ownership alone
