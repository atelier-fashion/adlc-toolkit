---
id: TASK-372
title: "Mark readers in code (exec engine, workflow preflight) and the run-outcome innovate object"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-367]
---

## Description

This task makes the two `/sprint` engines that decide eligibility in code honor BR-3's mark
(ADR-7), and it puts the `innovate` object on the run-outcome line (ADR-10). Both read only
what TASK-367 defines: `innovate.MARK_STATUSES` (`in-progress`, `stopped`) and
`innovate.summary(state)`.

Covers BR-3 (exec and workflow engines) and BR-21, and AC-14 (the `/sprint` half: exec and
workflow engines) and AC-20 (the line itself).

## Files to Create/Modify

- `tools/delegate/run_outcome.py`:
  - `innovate` joins `KEYS` and `OPTIONAL_KEYS`, first among the optional keys;
  - `build_record` loads `innovate.py` by path (the `_sibling` pattern) and adds
    `innovate.summary(state)` only when the state has an `innovate` key.

  `RUN_KEYS` is unchanged.
- `tools/delegate/tests/test_run_outcome.py`:
  - the `OPTIONAL_KEYS` pin becomes `("innovate", "adversary", "crossFamily", "arbiter")`;
  - the mask test covers the new key;
  - a state with no `innovate` key gives a line byte-identical to today's;
  - a stopped state gives `--terminal failed --engine solo` with `outcome: stopped`.
- `tools/delegate/tests/test_check_run_outcomes.py` — `check-run-outcomes.sh`, run unchanged
  over lines carrying the object beside `adversary` and `arbiter`, reads the same values it
  reads without it.
- `tools/adlc/sprint_exec.py`:
  - a module constant `INNOVATE_MARKS = ("in-progress", "stopped")`;
  - `_prepare` reads `<primary>/<spec dir>/pipeline-state.json` from disk and raises `Refused`
    when `innovate.status` is in `INNOVATE_MARKS`, or when the file exists but does not parse (fail closed), naming the status and the ways forward (in
    prose: resume with the innovate skill, or `--release` a stopped run);
  - `innovate` joins `PRIMARY_OWNED`, so a close-out never carries a worktree copy over it.
- `tools/adlc/tests/test_exec_launch.py` — a held REQ is refused before any worktree or child
  process, under both marks. A `released` or `shipped` object, or none, launches as before
  (benign). A primary-path state that does not parse is refused before any worktree add; a missing one launches (benign); both in `test_innovate_mark_refuses_before_launch`.
- `workflows/adlc-sprint.workflow.js`:
  - a frozen `INNOVATE_MARKS = ['in-progress', 'stopped']` inside the PURE section, exported by the guarded `module.exports`; `ELIGIBILITY_SCHEMA` (which sits after END PURE) gains an optional `innovate` string with `enum: [...INNOVATE_MARKS]`, and `selectEligible` reads `INNOVATE_MARKS`;
  - `preflightPrompt` tells the agent to copy `innovate.status` from the primary-path
    `pipeline-state.json` when it is one of those two;
  - the pure `selectEligible` forces such a record ineligible with reason
    `innovate run <status>`, whatever `eligible` says.
- `workflows/tests/helpers.test.js` — `selectEligible` cases: a held REQ with
  `eligible: true` is excluded with the reason, a record without the field is unchanged
  (benign), and a `max` cap counts only eligible records.
- `proceed/phases-telemetry.md` — the run-outcome section documents the `innovate` object:
  its keys, that it is strings only, and its place before `adversary`. Prose only: no fence
  is added, moved or changed.
- `tools/delegate/tests/test_innovate_mark_parity.py` — new. The mark statuses are one set in
  three places: `innovate.MARK_STATUSES`, `INNOVATE_MARKS` read through
  `workflows/tests/_load-pure.js` via `node` (skipped with a reason when `node` is absent),
  and `sprint_exec.INNOVATE_MARKS`.

## Acceptance Criteria

- [ ] `run_outcome.KEYS` ends with `("innovate", "adversary", "crossFamily", "arbiter")`.
  `build_record` on a state with no `innovate` key returns the same bytes as before this
  change (benign).
- [ ] With an `innovate` object, the line carries `innovate` with the keys `run`, `stances`,
  `entries`, `recommendation`, `pick`, `match` and `outcome`, all strings, and no key named
  `status` (AC-20).
- [ ] `check-run-outcomes.sh` reports the same adversary, arbiter and status fields for a line
  with the object as for the same line without it.
- [ ] `sprint_exec` refuses a REQ whose primary-path state carries `innovate.status`
  `in-progress` or `stopped`, before any worktree add, whatever the REQ's status and phase
  timestamps. It launches the same REQ with `released`, `shipped` or no object (AC-14, exec
  half).
- [ ] The workflow engine's `selectEligible` excludes a REQ whose preflight record carries
  `innovate: "in-progress"` or `"stopped"`, even when the record says `eligible: true`
  (AC-14, workflow half).
- [ ] `innovate` is in `PRIMARY_OWNED`, so the close-out merge keeps the primary-path value.
- [ ] The mark-status parity test passes, and fails when any one of the three sets is edited
  alone.
- [ ] `tools/adlc/tests` (census goldens included), `tools/delegate/tests` and
  `node --test workflows/tests/` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_exec_launch.py::test_innovate_mark_refuses_before_launch` | yes |
| BR-3 | test-case | `workflows/tests/helpers.test.js` "selectEligible excludes an innovate-held REQ" | yes |
| BR-3 | test-case | `tools/delegate/tests/test_innovate_mark_parity.py::test_mark_statuses_agree` | no |
| BR-21 | test-case | `tools/delegate/tests/test_run_outcome.py::test_innovate_object_on_line` | yes |
| AC-14 | test-case | `tools/adlc/tests/test_exec_launch.py::test_innovate_mark_refuses_before_launch` | yes |
| AC-14 | test-case | `workflows/tests/helpers.test.js` "selectEligible excludes an innovate-held REQ" | yes |
| AC-20 | test-case | `tools/delegate/tests/test_run_outcome.py::test_innovate_object_on_line` | yes |
| AC-20 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::test_readers_unchanged_with_innovate_object` | no |

## Technical Notes

- **The `_sibling` loader in `run_outcome.py`.** Load `innovate.py` the same way the existing
  by-path loaders load their siblings. TASK-375 updates the loader-count comments ("six" to
  "eight") in every file that carries them, so leave the comment here alone, to keep the
  footprint disjoint.
- **Where `_prepare` finds the file.** It already resolves the REQ's spec directory under the
  primary path. `read_primary_state` returns `{}` for malformed JSON, so do not rely on it for the mark: read the file with a strict parse and refuse when it exists and does not parse. A missing file launches as before.
- **The workflow preflight agent** has no filesystem in some harnesses. The prompt asks it to
  report the field, and the pure function enforces it. If the agent omits the field, the REQ
  is still caught by `/proceed`'s own Step-0 refusal when its runner starts (TASK-373), which
  is the second line of defence ADR-7 relies on.
- **Fences.** No fence is added to `proceed/phases-telemetry.md`, so the exec census goldens
  do not change. Run `tools/adlc/tests/test_fence_census*.py` to confirm.
