---
id: TASK-367
title: "innovate.py: the bake-off record, refusals, brief check, halts, Phase-1 rewind, gate and team worktrees, seeded team state, prompts and the mark"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Build `tools/delegate/innovate.py`, the stdlib module that owns the `innovate` record in the
primary-path `pipeline-state.json` and every lifecycle verb up to the end of the teams. The
design is in architecture "Components: `tools/delegate/innovate.py`", "State", ADR-2, ADR-3,
ADR-4, ADR-9 (the prompt builder), ADR-10 (`summary`), ADR-11 and ADR-13. Judging, pick and
ship are TASK-371. The gate runner is TASK-368.

Covers BR-1, BR-3, BR-4, BR-5, BR-6, BR-7, BR-8, BR-9, BR-10, BR-11, BR-12, BR-15, BR-21,
BR-22 and BR-23 (their code side), and AC-6 to AC-10, AC-12 to AC-14, AC-18 to AC-20, AC-22,
AC-23, AC-26 to AC-28, AC-31, AC-33 and AC-34.

## Files to Create/Modify

- `tools/delegate/innovate.py` — new:
  - the vocabularies (`STATUSES`, `MARK_STATUSES`, `STAGES`, `HALT_KEYS` with their answer
    grammars, `ENTRY_STATES`, `ELIMINATION_REASONS`, `PICK_MATCHES`, `ROSTER`,
    `RESERVED_STANCES`, `BRIEF_FIELDS`, `SEED_KEYS`, `IN_FLIGHT_SECONDS`);
  - the pure name builders;
  - the brief parser;
  - the `_sibling` loader for `run_outcome`, `spec_attack` and `_machine_config`;
  - one argv-only `git` helper;
  - the subcommands `preflight`, `brief`, `roster`, `begin`, `halt`, `answer`, `resume`,
    `start`, `phase1-plan`, `rewind`, `phase1-done`, `cost`, `prepare-gate`,
    `prepare-teams`, `team-prompt`, `check-prompts`, `teams-todo`, `team-done`, `guard`,
    `stop`, `release`, `status` and `branches`;
  - the library function `summary(state)`.
- `tools/delegate/tests/test_innovate.py` — new. It builds temporary git repos with a
  committed spec, `feat/` branch, worktree and state, and covers every verb above.

## Acceptance Criteria

- [ ] `preflight` refuses a malformed id before building any path. It refuses, each with its reason:
  - a cross-repo config;
  - status `complete`;
  - an in-flight REQ (an `exec` object with a top-level `status` not in `sprint_exec.TERMINAL`, or a quiet-window state);
  - any `completedPhases` entry above 1, or `currentPhase` above 2 (AC-27: Phase 4 in progress);
  - an `architecture.md` or `tasks/` in the spec directory.
- [ ] `preflight` lifts the phase, `architecture.md` and `tasks/` refusals under an
  `in-progress` mark (`run: resume`) or a `stopped` mark (`run: new-run`). It allows a REQ
  that `/proceed` left at Phase 1 longer than the window ago (benign).
- [ ] Benign `preflight` tests clear `CI` and `ADLC_EXEC_RUN` from the child environment, so they pass where CI sets them.
- [ ] `preflight` refuses a non-interactive caller (`ADLC_EXEC_RUN` set, `CI` true,
  `--caller subagent` or `workflow-leaf`, AC-9) and a harness with neither dispatch route
  (AC-34). It passes `--caller interactive` with no marker (benign), and prints `mode:
  workflow` or `mode: agent`.
- [ ] `brief` names every missing or bad field (AC-19). With no fixed interface, or one that
  reads `none`, it refuses with BR-5's reason (AC-8). It refuses stances outside 2 to 4, a
  reserved `gate`, a duplicate or a bad slug (AC-28: a five-stance brief). It passes a
  complete brief (benign).
- [ ] `roster` refuses `innovate.teams: 5`, `1` and `"three"` rather than clamping them
  (AC-10). With `innovate.teams: 4` it gives four stances for a draft, but a confirmed brief
  of three stances gives three teams (AC-28). With no config it gives the three-stance
  roster.
- [ ] `answer` refuses a key that is not `pending` and leaves the pending halt and its record
  unchanged: given a cost halt, an answer keyed `pick` is refused and `resume` prints the cost
  question again (AC-33). It applies an answer for the pending key (benign). Each key's value
  grammar is enforced.
- [ ] `start` sets `in-progress` and assigns `r1`. After `stop` or `release`, `start` assigns
  `r2`, archives the previous entries into `history`, and the names carry `/r2/` (AC-26). No
  branch name starts with `feat/`.
- [ ] `guard` exits 1 under `in-progress` and under `stopped`, whatever the phase's age, and
  names the ways forward (AC-14, AC-26). It exits 0 under `released`, `shipped`, `drafting`
  and with no object (benign).
- [ ] `phase1-plan` prints `reuse` when the SHA-256 of `requirement.md` at the REQ head equals
  `phase1.specSha`, and `rerun` otherwise. On a rerun, `rewind` appends the history event,
  trims `completedPhases` to `[0]`, sets `currentPhase` 1, and moves `specAttack` and
  `validateAttempts.phase1` into `innovate.rewinds`. `rewind` refuses unless `in-progress`.
- [ ] `phase1-done` refuses a state with a `skipped` history entry or a `lite-lane` attack
  skip (AC-31). It accepts a full-lane Phase 1 whose attack is at `done` (benign), and
  records `specSha`, `stancesSha` and `head`.
- [ ] `prepare-gate` creates `innovate/<REQ>-<slug>/r<n>/gate` and its worktree from the REQ
  head, and records `base`. `--recut` removes the unpushed gate worktree and branch and
  opens a new round.
- [ ] `prepare-teams` refuses when `gate.commit` is not recorded, so no team can be dispatched
  after refused gates (AC-22). With a built gate it creates every entry branch and worktree
  from `gate.commit`, and is idempotent on a rerun.
- [ ] Each seeded team state has exactly `SEED_KEYS`:
  - `currentPhase` 2, `completedPhases` `[0, 1]`;
  - `repos[<primary>].path` and `.worktree` set to the team worktree, `branch` set to the
    entry branch;
  - no `prNumber`, `prUrl`, `prCreatedAt` or `innovate`.
- [ ] Two teams' simulated Phase-3 and Phase-4 writes resolve to their own files, through
  `run_outcome.py record-validate --phase 3` and a `lessons.tasks` write at
  `<repos[primary].path>/<spec dir>/pipeline-state.json`. Every key of the REQ's two state
  files outside `innovate` is byte-identical before and after (AC-23).
- [ ] `team-prompt` names only its own stance, directive, worktree, branch and state file.
  `check-prompts` exits 1 on a crafted prompt that holds another team's worktree path or
  branch, and 0 on the real prompts (AC-12). It matches a path or branch only at a boundary (followed by `/`, whitespace, a quote or the end), so stances `ideal` and `ideal-x` both pass (benign case).
- [ ] `team-done`:
  - `--outcome halted --reason "validation failed 3 times at Phase 3"` eliminates that entry
    `build-failed` and changes no other entry (AC-6);
  - `error`, `abandoned`, or a branch with no commit past the gate gives `no-output`;
  - `built` with a commit past the gate records `finishedAt` and `head`.
- [ ] `teams-todo` after two of three entries are finished prints only the third (AC-13).
- [ ] `stop --reason no-survivors` sets `stopped` and leaves `completedPhases` `[0, 1]`,
  `currentPhase` 2, and every entry and branch name in place (AC-7).
- [ ] `status` prints the run, the stage and each stance's state with its elimination reason
  (AC-18).
- [ ] `summary` returns string leaves only, with no `status` key and no key that is a
  run-outcome top-level or optional key name. It returns None with no object (AC-20).
- [ ] The module never runs a command but `git`, and never with a shell.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_phase_past_one` | yes |
| BR-1 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_in_flight_window` | yes |
| BR-3 | test-case | `tools/delegate/tests/test_innovate.py::test_guard_holds_under_both_marks` | yes |
| BR-4 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_names_missing_fields` | yes |
| BR-5 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_refuses_no_fixed_interface` | yes |
| BR-6 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_complete_passes` | yes |
| BR-7 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_non_interactive_callers` | yes |
| BR-8 | test-case | `tools/delegate/tests/test_innovate.py::test_roster_refuses_out_of_range_teams` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_innovate.py::test_phase1_done_refuses_skipped_phase` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_innovate.py::test_prepare_teams_refuses_unbuilt_gate` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_innovate.py::test_rewind_trims_to_phase_zero` | no |
| BR-11 | test-case | `tools/delegate/tests/test_innovate.py::test_team_done_halt_is_build_failed` | yes |
| BR-12 | test-case | `tools/delegate/tests/test_innovate.py::test_seeded_state_has_exactly_seed_keys` | no |
| BR-15 | test-case | `tools/delegate/tests/test_innovate.py::test_new_run_after_stop_uses_r2` | no |
| BR-21 | test-case | `tools/delegate/tests/test_innovate.py::test_summary_strings_only` | no |
| BR-22 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_without_dispatch` | yes |
| BR-23 | test-case | `tools/delegate/tests/test_innovate.py::test_answer_refuses_other_halt_key` | yes |
| AC-6 | test-case | `tools/delegate/tests/test_innovate.py::test_team_done_halt_is_build_failed` | yes |
| AC-7 | test-case | `tools/delegate/tests/test_innovate.py::test_stop_keeps_entries_and_phase_one_state` | no |
| AC-8 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_refuses_no_fixed_interface` | yes |
| AC-9 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_non_interactive_callers` | yes |
| AC-10 | test-case | `tools/delegate/tests/test_innovate.py::test_roster_refuses_out_of_range_teams` | yes |
| AC-12 | test-case | `tools/delegate/tests/test_innovate.py::test_check_prompts_isolation` | yes |
| AC-13 | test-case | `tools/delegate/tests/test_innovate.py::test_teams_todo_after_two_finished` | no |
| AC-14 | test-case | `tools/delegate/tests/test_innovate.py::test_guard_holds_under_both_marks` | yes |
| AC-18 | test-case | `tools/delegate/tests/test_innovate.py::test_status_line_lists_entries` | no |
| AC-19 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_names_missing_fields` | yes |
| AC-20 | test-case | `tools/delegate/tests/test_innovate.py::test_summary_strings_only` | no |
| AC-22 | test-case | `tools/delegate/tests/test_innovate.py::test_prepare_teams_refuses_unbuilt_gate` | yes |
| AC-23 | test-case | `tools/delegate/tests/test_innovate.py::test_two_teams_write_only_their_state` | no |
| AC-26 | test-case | `tools/delegate/tests/test_innovate.py::test_new_run_after_stop_uses_r2` | yes |
| AC-27 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_phase_past_one` | yes |
| AC-28 | test-case | `tools/delegate/tests/test_innovate.py::test_brief_stance_count_sets_team_count` | yes |
| AC-31 | test-case | `tools/delegate/tests/test_innovate.py::test_phase1_done_refuses_skipped_phase` | yes |
| AC-33 | test-case | `tools/delegate/tests/test_innovate.py::test_answer_refuses_other_halt_key` | yes |
| AC-34 | test-case | `tools/delegate/tests/test_innovate.py::test_preflight_refuses_without_dispatch` | yes |

## Technical Notes

- **Exec terminal statuses.** `innovate.py` keeps `EXEC_TERMINAL = ("merged", "rejected", "failed")`, read against the top-level `status` when an `exec` object is present; `test_innovate.py` holds it equal to `sprint_exec.TERMINAL`, loaded by path.

- Exit codes follow `spec_attack.py`: 0 ok, 1 refusal or check failure (one reason per
  line), 2 usage or out of order, 3 invalid reply. Every state write goes through
  `run_outcome._update` / `write_state` before anything is printed (REQ-723 BR-11).
- The `_sibling` loader is the seventh by-path loader. Its comment names eight (this one and
  `innovate_gate._sibling`). The other five comments are updated in TASK-375, not here,
  because TASK-368 runs in parallel.
- `innovate.teams` and `repos:` are read through `_machine_config.load_machine_config(path)`.
  A `malformed` result refuses, naming the reason class. A missing `.adlc/config.yml` is the
  default (three teams, single repo), with no PyYAML needed.
- The REQ id is checked against `^REQ-[0-9]{3,6}$` before it reaches any path or glob
  (LESSON-008). Stance names are checked against `^[a-z][a-z0-9-]{1,30}$` before they reach a
  branch or path. Every branch name is checked with `git check-ref-format --branch`.
- `IN_FLIGHT_SECONDS = 7200`. Tests inject `now` (as `run_outcome.build_record` does)
  rather than sleeping.
- State copies (ADR-2): `--state` is the primary-path copy. `--phase-state` is the REQ
  worktree's copy, read from `repos[<primary>].worktree` in the primary-path copy when
  omitted. `preflight` reads both when present.
- The answer grammars:
  - `brief`: `confirm` | `edited`;
  - `cost`: `go` | `stop`;
  - `phase1-questions`: free text, cut to 1500 characters and redacted;
  - `gate-refused`: `retry` | `edited` | `stop`;
  - `unfinished-teams`: `<stance>=redispatch|abandon`, comma-joined, covering exactly the
    unfinished stances;
  - `req-branch-moved`: `retry` | `stop`;
  - `pick`: a surviving stance | `none`. `answer` records it; `pick` applies it in TASK-371.

  `answer --key gate-refused --value retry` increments `gate.round`.
- The `team-prompt` template is one string constant. It interpolates only that team's values
  and points at `agents/pipeline-runner.md` "Team mode (REQ-741)". The prompt carries the
  `INNOVATE TEAM (mandatory):` and `WORKTREE PATH (mandatory):` lines, and the gate's
  acceptance command for the team to run.
- `summary` keys, in order: `run`, `stances`, `entries`, `recommendation`, `pick`, `match`,
  `outcome`, with `-` for what is not recorded yet (ADR-10). TASK-372 wires it into
  `run_outcome.build_record`.
- Do not add `innovate` to `run_outcome.RUN_KEYS`: the run number must survive
  `record-harness --fresh`.
- The repo for tests: the `test_spec_attack.py` helpers show how to build a temporary git
  repo with a committed spec.
