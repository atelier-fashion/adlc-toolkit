---
id: TASK-332
title: "The engine reads every launch's session version"
status: complete
parent: REQ-738
created: 2026-12-06
updated: 2026-12-06
dependencies: [TASK-330, TASK-331]
repo: adlc-toolkit
---

## Description

`_gate` stores the version it read; `_launch_first` stores the launch's start; `on_exit` and `close_out` read the record and end the run (or the close-out) `failed` on a moved or unread version.

## Files to Create/Modify

- `tools/adlc/sprint_exec.py` — `_gate`, `_launch_first`, `on_exit`, `close_out`, new `_launch_started`, `_session_version`, `_version_note`

## Acceptance Criteria

- [ ] A match changes no outcome; a moved or unread version fails the run with a note naming it
- [ ] The close-out fails before any carry or push on a moved or unread version
- [ ] `exec.sessionVersion` / `exec.closeOutSessionVersion` and one `session_version_read` log line per read

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_relaunch_is_read_again` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_moved_version_fails_the_run` | no |
| BR-5 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_moved_version_fails_the_run` | no |
| BR-8 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_the_close_out_is_held_to_the_session_version` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_matching_run_reaches_the_gate_and_merges` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_exec_launch.py` (unchanged tests on the claude and Codex-shaped adapters) | yes |
| AC-2 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_moved_version_fails_the_run` | no |
| AC-4 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_relaunch_is_read_again` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_the_close_out_is_held_to_the_session_version` | yes |

## Technical Notes

Call `ev.installed_version` + `ev.verdict` in `_gate` (ADR-2). Reason stays `other` (ADR-3). Stragglers stay blocked with the note added.
