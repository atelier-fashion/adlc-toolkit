---
id: TASK-301
title: "Every refused line and contained fence call is recorded per launch and shown in the status row in every state"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-01
dependencies: [TASK-298]
---

## Description

Architecture ADR-7. One function, called at every launch's exit (the pipeline launch, a relaunch,
a resume, the close-out) before any branch decides the terminal, reads the harness's own records
and appends line events to the run record. `render_row` shows them for every status. BUG-291's
note is written only where the run did not have the commit roots.

## Files to Create/Modify

- `tools/adlc/sprint_exec.py` — `_line_events(run, stem, result, stderr)`: every `denied_stderr` line (via a new `adapter.refusal_lines`, all matches, each cut like `refusal_line`) and the result's denial list as `refused`; every `fence_run_sandboxed: <id>:` line inside a `command_execution` item's output as `contained`, with `rerun` true when a later item in the same launch ran `fence-run run '<id>'` and printed no such line; where `exec.sandboxCommit.mode` was `roots` for that launch, Git's `index.lock … Operation not permitted` line in an item as `sandbox-commit-failed`; capped at 50 per launch; stored in `run.doc["lineEvents"]`; called from `on_exit` and the close-out's exit path; `_sandboxed_git_note` runs only when the launch's mode was not `roots`; `render_row` prints `lines: N refused, M fence calls contained (a lower bound)` and each distinct refusal and each never-rerun fence, every field through `_one_line`
- `tools/adlc/exec_adapter.py` — `refusal_lines(stderr)`; `_jsonl_events` exposes command items with their output (it already parses them)
- `tools/adlc/tests/test_req726_line_events.py` — new
- `tools/adlc/tests/test_bug291_exec_launch_11_gaps.py` — the note's tests run with the roots off; one more case shows the event replaces the note with them on
- `sprint/references/exec-engine.md` — the Dashboard section says what the line means

## Acceptance Criteria

- [ ] A run refused launch 9's line shows one refused line with ``rejected: policy forbids commands starting with `rm -f` `` in the row in each of: `awaiting_approval`, `merged`, `rejected`, `blocked`, `failed`, and running again after an `answer`; the same on the Claude block from the denial list (AC-13)
- [ ] A run with no event prints the row it prints today, on both blocks (benign path)
- [ ] A run with two contained calls, one rerun and one not, shows both counts, the words "a lower bound", and names the fence never rerun; an agent message quoting `fence_run_sandboxed:` adds no event (AC-14, benign path)
- [ ] Control characters in a refusal or a fence id reach the row as spaces (LESSON-917)
- [ ] In those runs the terminal, exit class and run-outcome line equal the same run's with no event; `test_bug290_refused_chained_line.py` passes unchanged; with the roots on, a blocked run whose stream holds Git's lock line carries the `sandbox-commit-failed` event and not BUG-291's note (AC-15)
- [ ] A close-out launch's events are recorded and shown under the `merged` row

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-18 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_a_refusal_is_recorded_whatever_the_terminal` | yes |
| BR-19 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_contained_calls_come_from_command_items_only` | yes |
| BR-20 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_the_row_shows_events_in_every_state` | yes |
| BR-21 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_events_change_no_terminal` | yes |
| AC-13 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_the_row_shows_events_in_every_state` | yes |
| AC-14 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_contained_calls_come_from_command_items_only` | yes |
| AC-15 | test-case | `tools/adlc/tests/test_req726_line_events.py::test_events_change_no_terminal` | yes |

## Technical Notes

- `on_exit` (`sprint_exec.py:1763–1842`), `_refusals`/`_refusal_note`/`_sandboxed_git_note` (1845–1887), `render_row` (3596–3697), `_one_line` (3588–3593); the close-out's exit path is near 3121.
- The fake harness's `commands` key puts each command's output in a `command_execution` item (`exec_harness.py:175–219`), and `refused` writes the rejection to stderr with no item. A command `echo 'fence_run_sandboxed: <id>: …'; exit 69` produces a contained event; a later `commands` entry whose text holds `fence-run run '<id>'` produces the rerun.
- Use `_outputs(run, name)` from `test_bug291_exec_launch_11_gaps.py` as the reading pattern, not a regex over raw JSON.
- Lessons: LESSON-902, LESSON-917, LESSON-903.
