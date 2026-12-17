---
id: REQ-748
title: "Architecture — one `adlc phase` call per phase boundary"
status: approved
created: 2026-12-17
updated: 2026-12-17
---

# Architecture — REQ-748

## Approach

One new stdlib module, `tools/adlc/phase_cmd.py`, behind one new row in
`tools/adlc/adlc.py`'s `SUBCOMMANDS` table (`phase`). It owns every record a
boundary writes, in a fixed order per verb, and does each write by calling the
**existing** writer, never a copy of it:

- the run-outcome records (R1, R4, R5, `record-phase`, `record-agent-usage`,
  `record-validate`) through `tools/delegate/emit-run-outcome.sh`, run as a
  subprocess from the CLI's own toolkit root, so each record's bytes, its
  always-exit-0 rule and its `run-outcome:` failure line are exactly today's
  (BR-1, BR-4);
- the lessons log-line through `tools/adlc/lessons.py log-line`, the engine
  `adlc_lessons log-line` already runs;
- the Gate Protocol and `phase4` writes in-process, with the
  read-modify-`os.replace` pattern `run_outcome.py` and `lessons.py` use
  (merge-preserving, atomic), because today those writes are model edits with no
  code writer to call.

The toolkit root is `toolkit_root.toolkit_root()` (REQ-669), resolved from the
CLI's own file, so every path the CLI runs is the installed toolkit's (BR-5,
LESSON-718). The fence finds the CLI with the one root line every toolkit fence
carries (`$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py`, as `phases-arbiter.md` and
`phases-tests.md` already do); it sources no partial and resolves nothing else.

### Verbs and the records each performs

| Verb | Moment | Records, in order |
|------|--------|-------------------|
| `end 0 --run fresh\|resume` | end of Step 0 | gate update (append 0, `phaseHistory`, `currentPhase=1`); R1 (`record-harness`, `--fresh` on a fresh run), which runs even when Step 0 is already recorded (a lite run's lane read records it first) |
| `start N` | a resume, or a phase entered without the previous `end` in this session | gate check only |
| `end N` (1–7) | a phase's end | already-recorded check; gate check; `--validate-attempts n` re-record (phases 1 and 3, idempotent `max`); gate update; phase 5: the `phase5` lessons log-line |
| `task-start TASK` | before a Phase-4 task | gate check (phase 4); `phase4.currentTask=TASK` |
| `task-done TASK [--failed]` | after its commit | `phase4.completedTasks` (or `failedTasks`) append, `currentTask` cleared; the task's lessons log-line |
| `carry` | Phase 8, after the merge, before `/wrapup` | R4 (`record-carry` from the worktree copy) |
| `end 8 --merge-commit SHA` | Step 8b, after `/wrapup`, before teardown | already-recorded check; gate check (`currentPhase` 8 and 7 done); terminal record: `completed:true`, `currentPhase:8`, 8 appended, a phase-8 `phaseHistory` entry naming the merge commit, `repos[*].merged:true` for every touched repo |
| `terminal --terminal T --engine E [--reason R]` | each terminal (halt, `failed`, `pr-ready`, `merged`) | R5 |

`end N`'s gate update makes `start N+1`'s check true by construction, so a
straight run calls `end` once per transition and `start` only on a resume: one
call per transition (AC-4).

### State copies (BR-1, adversary A3)

Each fence names both copies it touches: `--state "<run-state>"`, the run's own
`pipeline-state.json` (in the primary worktree; under `--exec`, the session's working
copy), where the Gate Protocol and `phase4` fields live, and `--outcome-state "<state>"`,
the primary-path copy, where R1, R4, R5, the lessons records and `end 8`'s terminal record
go. Passing both explicitly is what lets the exec runner bind `state` to the parent copy,
as it always has, and `run_state` to the session's own file (`exec_prompt._STATE_NOTE`),
and what lets R5 run after Step 8b's teardown has removed the run file. Left out (the
workflow engine), the outcome copy is derived from `repos[<primary>].path` when that spec
directory exists on the primary checkout, else it is the run file. `end 8` checks the gate
on the run file and writes each of the terminal record's five fields to the outcome copy
only where it is missing.

### Idempotence and failure (BR-2, BR-4, BR-9)

`end 0` before the run file exists (an early call, BUG-289) runs R1, writes no gate field,
prints the not-found line with `not a blocker`, and exits 0; `terminal` with no run file
reads only the outcome copy.

The already-recorded check runs first: `end N` on a state whose
`completedPhases` holds N prints `phase N: already recorded` and its lines and
exits 0, with no write; `task-done` on a recorded task likewise. Then the gate
check: a failure prints the Gate Protocol's STOP message, writes nothing and
exits 1. Every run-outcome record runs through the wrapper, which exits 0 and
prints a `run-outcome:` line on failure; the call relays it and goes on. A gate
or `phase4` write that cannot be made (unreadable state) exits 1. Usage errors
exit 2.

### Output (BR-6)

One line per record, the record's own text (the wrapper's or lessons.py's
stdout), then the values a later step reads as `name=<value>`:
`currentPhase=`, `completedPhases=` (comma-joined), `currentTask=`, and on
`end 0` `harness=`. A line whose value is empty prints `name=`.

### Workflow engine (BR-8, adversary A2)

`--engine workflow` names an engine with no Gate Protocol: `end N` there skips
the already-recorded and gate checks and the gate update, and writes what
`markPhase` writes today, the leaves' `agentUsage` entries (`--usage -`, a
JSON array on stdin) and then the `phaseHistory` entry, through the same
wrapper. `task-done --engine workflow` writes the `phase4.completedTasks`
append (and drops the id from `failedTasks`), which the engine's
`phase4StatePrompt` leaf asks a model to do today. The engine's `markPhase`
and per-task state leaf each become one `adlc phase` fence, on `model: 'haiku'`.
No `adlc phase` verb runs a base check (BR-3, AC-8): `baseCheck` stays its own
leaf at every point it runs.

### Skill text (BR-7)

- `proceed/phases-state.md`: the Gate Protocol's items 2, 3 and 4 name the
  `adlc phase` verbs as their writer, with the fence, which says beside it that
  it does not run when the file is read (LESSON-899).
- `proceed/phases-telemetry.md`: R1, R4 and R5's fences become `adlc phase end 0`,
  `adlc phase carry` and `adlc phase terminal`, in place (their ordinals, and so
  the census ids `#3` the exec tables key on, do not move). R2 and R3 stay.
- `proceed/phase-0-setup.md`, `phase-4-implementation.md`, `phases-6-8-ship.md`,
  `phases-1-3-validation.md` and `SKILL.md`'s gate lines point at the verbs.
  Phase 4's per-task log-line fence becomes `task-done`'s.
- The fence census goldens are regenerated; R3 keeps ordinal `#3`.

## Key decisions

- **ADR-1: call the existing writers, do not reimplement them.** Byte-identity
  with today's records (AC-1) is free when the same code writes them, and a
  later change to a record's schema changes one place.
- **ADR-2: `start` is a check, `end` is the write.** Today's protocol checks
  before and writes after; folding the next phase's check into the previous
  `end` (it holds by construction) is what makes one call per transition.
- **ADR-3: the engine mode is a flag, not a second command.** The engine writes
  a subset of the solo records; one verb with `--engine workflow` keeps a single
  writer per record and a single table of what each boundary does.
- **ADR-4: R4 keeps its moment as its own verb (`carry`).** It runs between the
  merge and `/wrapup`, which is no phase boundary; moving it would change what
  it copies (adversary A4).
- **ADR-5: the fence keeps the root line.** There is no `adlc` on PATH on the
  plugin route, and the CLI must be the installed toolkit's (LESSON-718), so the
  fence's one root line finds it; the CLI resolves everything else itself. This
  is how `phases-arbiter.md` and `phases-tests.md` already call toolkit engines.

## Lessons applied

LESSON-718 (installed CLI, never the tree's), LESSON-719 (fresh/resume from the
progress record, idempotent replays), LESSON-899 (each fence says it does not
run on reading), LESSON-924 (print every handle as `name=value`), LESSON-012
(only boundary records are batched).
