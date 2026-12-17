---
id: REQ-748
title: "One `adlc phase` call per phase boundary writes the gate, the history entry, that phase's run-outcome record and its lessons line, instead of a separate fence for each"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-17
component: "adlc/proceed"
domain: "adlc"
stack: ["python", "shell", "markdown", "javascript"]
concerns: ["observability", "structural-enforcement", "performance"]
tags: ["telemetry", "run-outcome", "pipeline-state", "fences", "cross-fence", "phase-gate"]
lane: "full"
lane_reason: "changes how the REQ-648 run-outcome records and the pipeline-state gate are written (criterion 1) across tools/adlc, proceed companions and the workflow engine (criterion 5)"
lane_forced: false
---

## Description

A full-lane, 8-task `/proceed` run makes about 45–55 tool round trips whose only job is a state write or a log line:
- R1–R5;
- the Phase-5 skill-flag, gate and resolve fences;
- about 20 lessons select and log-line fences;
- the cross-family and arbiter record and check fences.

Each opens with the 4-line `ADLC_TOOLKIT_ROOT` resolver and costs a model turn, so latency adds up to minutes. Under `/sprint --workflow`, the script has no filesystem, so each write is a separate `agent()` leaf on the session model.

Only some of those fall at a phase or task boundary: the Gate Protocol read and update with `phaseHistory` at each of 9 transitions, R1, R4 and R5, and the per-task `currentTask`/`completedTasks` writes and lessons log-line. That is roughly 25–35 round trips on an 8-task run, to be measured with REQ-742. The rest are written at the moment of an event and stay as they are (BR-3).

This REQ adds one CLI entry, `adlc phase`, which performs every record due at a boundary in one process. Examples: `adlc phase end 3 --validate-attempts 2` and `adlc phase task-done TASK-004`. The call still writes from code at the moment of the boundary, and the emitter still derives every field from state. Only the number of round trips changes.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| PhaseCall | verb | `start`, `end`, `task-start`, `task-done`, `carry`, `terminal` | closed set |
| PhaseCall | records | list of records the verb performs | fixed per verb, documented in one table |
| PhaseCall output | lines | one stdout line per record, the same text as today's fence | the model relays them |

## Business Rules

- [ ] BR-1: `adlc phase <verb>` performs, in one process and in a fixed order, every write that the current skill text makes at that boundary: the Gate Protocol check and update, `phaseHistory`, the `phase4` task writes, the boundary R-records (R1 at Step 0, R4 before `/wrapup`, R5 at a terminal), and the lessons log-line. Each write's result is identical to what today's separate fence writes (informed by REQ-648). Each record goes to the state copy today's step writes it to: the Gate Protocol and `phase4` writes to the run's state file in the primary worktree, and the run-outcome records (R1, R4, R5, `phaseHistory`'s copy the emitter reads) and the lessons records to the primary-path copy (`proceed/phases-state.md`); when the two paths are one file, both go there. R4 keeps its moment, after the Phase-8 merge and before `/wrapup`, as the `carry` verb (adversary A3, A4).
- [ ] BR-2: A gate check that fails (wrong `currentPhase`, previous phase missing) stops the call before any other write and prints the Gate Protocol's STOP message.
- [ ] BR-3: Records that must be written at the moment of an event stay where they are: R2 (before each validate attempt), R3 (Phase 5 consolidation and fixes), the Phase-5 pre-pass `invoked`/`exit` marks, the arbiter's scope and record, the cross-family record, and REQ-740's adversary spec-attack records. REQ-747's rolling base check also stays its own fence at every point it runs (each Phase-4 tier boundary, Phase 5 entry and Phase 7 entry): it fetches, merges code and can halt, so it is not a record. Only records already written at a boundary are batched (informed by LESSON-012).
- [ ] BR-4: The call keeps each record's failure semantics. Telemetry records never halt (REQ-648 BR-3), so a failed run-outcome write prints its `run-outcome:` line and the call continues to the next record. The gate check still halts.
- [ ] BR-5: The toolkit root is resolved inside the CLI entry point, so a fence calling `adlc phase` needs no resolver preamble. The CLI is the installed toolkit's, never the tree's (informed by LESSON-718).
- [ ] BR-6: Every value a later step needs is printed as `name=<value>` (informed by LESSON-924).
- [ ] BR-7: The proceed companions replace the per-record fences at each boundary with one `adlc phase` fence, and each fence says beside it that it does not run when the file is read (informed by LESSON-899).
- [ ] BR-8: The workflow engine performs each boundary with one I/O leaf that runs `adlc phase`, on the Haiku tier, instead of one leaf per write. The engine keeps no Gate Protocol of its own (no `currentPhase` or `completedPhases`), so its call names the engine and writes only what the engine writes at that boundary today (its `agentUsage` entries, then the `phaseHistory` entry, then the `phase4` record at a task), with no gate check (adversary A2).
- [ ] BR-9: Old state files and resumed runs work unchanged. A boundary that `adlc phase` finds already recorded is a no-op that reprints its lines and exits 0 (informed by LESSON-719). The already-recorded check runs before the gate check, so `end N` on a state whose `completedPhases` holds N is that no-op, never BR-2's STOP (adversary A1).
- [ ] BR-10: Each `phaseHistory` entry `adlc phase` writes is stamped at the moment of the call, as today's fence stamps it, so REQ-742's `phaseSeconds`, which it derives from `startedAt` and `phaseHistory`, does not shift.
- [ ] BR-11: The lessons `select` calls stay separate fences. Their output is loaded text the model must read, so batching them saves no round trip worth its cost.

## Acceptance Criteria

- [ ] For each boundary, a fixture run through `adlc phase` produces a state file equal as parsed JSON, and a run-outcome log line equal, ignoring timestamps, to the same run through today's separate fences.
- [ ] A gate violation makes `adlc phase start 5` exit non-zero with no write.
- [ ] A failing run-outcome write inside `adlc phase end 3` prints the `run-outcome:` line, still advances the gate and exits 0.
- [ ] On a fixture 8-task full-lane run, every phase transition and every task completion is one `adlc phase` call, and no separate R1, R4, R5, Gate Protocol, `phase4` or task log-line write remains. A test counts the calls in the fixture's transcript.
- [ ] Under the workflow engine, a REQ's I/O leaves fall to one per boundary, and each runs on the Haiku tier.
- [ ] Repeating `adlc phase end 3` on a state that already records it changes nothing.
- [ ] `phaseSeconds` on a run-outcome line written through `adlc phase` matches the same fixture run through today's fences, with the fixture's clock fixed.
- [ ] No `adlc phase` verb runs the REQ-747 base check: a fixture run's base-check fences are the same before and after.

## External Dependencies

- None.

## Assumptions

- The REQ id is settled: this spec merged to `main` as REQ-748 on 2026-12-15.
- The per-fence model turn, not the Python start-up, dominates the latency. REQ-742's phase timings, now on `main`, measure it before and after.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: lessons `select` stays a separate fence (BR-11).

## Out of Scope

- Changing any record's content or the run-outcome line's schema.
- The arbiter and cross-family fences beyond what BR-3 allows.

## Retrieved Context

- REQ-648 (spec, score 10): Per-run outcome telemetry: one record per pipeline run, sprint recurrence report, and an /analyze harness-fide
- BUG-299 (bug, score 9): The Phase-5 delegate pre-pass disagrees with itself in four places: a local-main diff base, a temp file the fe
- LESSON-626 (lesson, score 9): A rule written about one actor does not settle the case for another — bound machine conflict-resolution to a p
- BUG-212 (bug, score 9): A conflict resolved during a pipeline run leaves no machine-readable trace — the only record is the runner's c
- LESSON-019 (lesson, score 9): A literal-presence guard silently rots when the thing it guards moves behind indirection; and a directory-walk
- LESSON-718 (lesson, score 8): A gate that judges a change must not load anything the change can edit — not its code, its config, its partial
- REQ-652 (spec, score 8): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and
- REQ-740 (spec, score 7): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- LESSON-934 (lesson, score 7): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: conf
- BUG-307 (bug, score 7): No fence hands an exec session the skill flag its telemetry fences take, so every exec telemetry record says n
- BUG-308 (bug, score 7): /analyze and /spec lose the skill flag between their telemetry fences, so every record they write says no-flag
- LESSON-924 (lesson, score 7): Splitting one shell's steps into fences keeps its one-shell habits: print every handle a later fence needs, dr
- REQ-722 (spec, score 7): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can
- LESSON-906 (lesson, score 7): A fix pass is new code: narrowing a detector to drop one false positive opened false negatives that only the c
- LESSON-899 (lesson, score 7): A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning
