---
id: REQ-742
title: "The run-outcome line reports how long each /proceed phase took and, where the harness reports it, what each phase's agents spent"
status: complete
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
| RunOutcome | phaseSeconds | object `{ "<phase>": "<seconds>" }` | optional; keys are the phase numbers `0`–`8` that have a measurable interval; values are decimal strings ≥ 0 |
| RunOutcome | phaseAgents | object `{ "<phase>": { agents: "<n>", tokens: "<n>" \| "-" } }` | optional; present only when at least one agent record exists; `-` is an unknown total |
| PipelineState | agentUsage | array of `{ phase, agent, tokens, at }` | optional, additive; written by code when an agent returns, never by the model's own account |
| CostReport | per phase | `{ runs, medianSeconds, p90Seconds, medianTokens }` | printed by `check-run-outcomes.sh --cost` |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| agent_usage_recorded | an agent dispatched by a phase returns and the harness exposes its usage | phase, agent name, tokens |

## Business Rules

- [ ] BR-1: `phaseSeconds` is derived by `run_outcome.py` from `phaseHistory` and `startedAt` in state at emit time. The caller passes nothing (informed by REQ-648). It is derived at every terminal (`merged`, `pr-ready`, `blocked`, `failed`), not only after Phase 8's carry: when the primary-path copy holds no `phaseHistory`, the emitter reads `startedAt` and `phaseHistory` from the worktree copy recorded in that state's primary `repos` entry, and a worktree copy that cannot be read leaves the key absent.
- [ ] BR-2: `phaseHistory` is read in its written order. A completion entry's interval runs from the time of the entry before it (that entry's `completedAt`, or an `{ "event": "escalated" }` entry's `at`) to its own `completedAt`; the first entry's interval starts at `startedAt`. A phase recorded `"skipped": "lite"` gets no key, and its `completedAt` still ends the interval for the entry after it. An escalated entry gets no key and only starts the next interval. An interval whose end is earlier than its start gets no contribution and prints one `run-outcome:` stderr line. The phase in progress when the line is emitted (a halt) has no completion entry and gets no key.
- [ ] BR-3: A resumed run whose `phaseHistory` has two completions of one phase reports the sum of its intervals. Intervals are wall-clock: an interval that spans a gap where no session was running includes that gap, once, and no attempt is made to subtract idle time, because nothing in state records when a session ran (informed by LESSON-719).
- [ ] BR-4: `agentUsage` is written only by code. Under the `/sprint --workflow` engine, one entry is written for every `agent()` leaf a phase dispatches (panel, arbiter and state-writer leaves alike), and its `tokens` is the usage figure the runtime returned with that leaf's own result, or `null` when the result carries none: never a delta of an aggregate counter shared by concurrent agents, never an estimate and never a figure the model relays. Under the exec engine, `tokens` comes from the usage records of the session's own transcript, each attributed to the phase whose BR-2 interval holds the record's timestamp, with `agent` set to `session`. The Agent tool does not hand usage back to a solo `/proceed` or to a `/sprint` subagent-mode runner, so those runs write nothing (informed by LESSON-961). `phaseAgents["<n>"].agents` is the number of `agentUsage` entries for phase `n`, and its `tokens` is their sum, or unknown (`-` on the line, BR-11) when any entry's is `null`.
- [ ] BR-5: Every new key is optional and additive, and no reader uses them for control flow (informed by REQ-648). A state file with no `phaseHistory` and no `agentUsage` emits a line exactly as today; a state file written before this REQ that does hold `phaseHistory` gains `phaseSeconds` and is otherwise unchanged.
- [ ] BR-6: The emitter still always exits 0. A malformed timestamp drops that phase's key and prints one `run-outcome:` stderr line; it never fails the emit.
- [ ] BR-7: `check-run-outcomes.sh --cost` keeps only the latest line for each REQ, as the existing readers do, and reports per phase the run count, the median and p90 seconds and, where present, the median tokens. The median of an even count is the mean of the two middle values, rounded down; p90 is the nearest-rank value, the ⌈0.9·n⌉-th smallest. A phase with no data says so rather than printing 0.
- [ ] BR-8: Phase 1's interval includes REQ-740's adversary spec attack. No separate key is added for it, and it is reported under phase `1`.
- [ ] BR-9: The `/sprint --workflow` and `--exec` engines record the same `phaseSeconds` from the same state keys, so the cost report compares engines like for like. The workflow engine, which today writes only the phase-8 entry, writes a `phaseHistory` completion entry `{ phase, name, completedAt }` through code at each phase transition it reaches.
- [ ] BR-10: `record-harness --fresh` clears `agentUsage` together with the other run keys it clears, so a fresh run of a REQ never inherits an earlier run's agent records.
- [ ] BR-11: The new keys do not change what the existing `check-run-outcomes.sh` reports print for a log that carries them: Recurrence, the harness-fidelity view and the `Adversary:`, cross-family and arbiter blocks read the same values as on the same log with the new keys removed. Values follow the line's encoding: seconds, counts and tokens are decimal strings, and an unknown token total is `-`.

## Acceptance Criteria

- [ ] A state file with phases 0–8 completed in order yields 9 `phaseSeconds` keys whose sum equals `completedAt(8) − startedAt` within one second.
- [ ] A lite run yields no keys for phases 1–3.
- [ ] A state file with no `phaseHistory` and no `agentUsage`, emitted at a fixed time, yields a line byte-identical to the current emitter's at that time, `elapsed_s` included.
- [ ] A `pr-ready` emit whose primary-path copy has no `phaseHistory`, while the worktree copy named in its `repos` entry has phases 0–7 completed, yields 8 `phaseSeconds` keys.
- [ ] A history whose second entry's `completedAt` is earlier than the first's yields no key for that phase, one `run-outcome:` stderr line, and exit 0.
- [ ] After `record-harness --fresh`, a state file that held `agentUsage` holds none.
- [ ] `check-run-outcomes.sh`'s existing reports print the same output for a fixture log with the new keys as for the same log with them removed.
- [ ] A resumed run with a repeated Phase 4 completion reports one summed `4` key.
- [ ] `check-run-outcomes.sh --cost` on a fixture log of 3 REQs prints the median and p90 per phase as BR-7 defines them (for 10, 20 and 40 seconds: median 20, p90 40), and `no data` for a phase none of them recorded.
- [ ] Under the workflow engine, every Phase-5 `agent()` leaf writes one `agentUsage` entry, its `tokens` the figure returned with its result or `null`, and `phaseAgents["5"].agents` equals the number of Phase-5 leaves dispatched.
- [ ] Under the workflow engine, a run that reaches Phase 6 has `phaseHistory` completion entries for phases 0–5 and its line carries their `phaseSeconds`.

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
- Active time: intervals are wall-clock, and subtracting the time no session was running would need a session record that does not exist.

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
