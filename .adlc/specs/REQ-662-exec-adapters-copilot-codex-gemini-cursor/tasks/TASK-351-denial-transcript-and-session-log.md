---
id: TASK-351
title: "Read the harness's own records after exit: denials from the session transcript, the version from the CLI log"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-348, TASK-350]
---

## Description

Build architecture ADR-24's transcript reader and ADR-25's `log-lines` session-record reader, and wire the transcript read into the engine's two exit paths (the launch, the close-out resume), so a denial `agy` records only in its transcript blocks the run, a transcript the engine cannot bind or read blocks it too, and each session's version is read from `agy`'s own per-launch log.

## Files to Create/Modify

- `tools/adlc/denial_record.py` (new, standard library only) — `read(spec, session_id, prompt_text, started, home, resume=False, wait=DENIAL_RECORD_WAIT_S, clock=..., sleep=...)` returning `{"result": "read"|"unread", "denials": [{message, command}], "path": <~-relative>, "reason": str|None, "count": int}`; constants `DENIAL_RECORD_WAIT_S = 5.0`, `DENIAL_RECORD_POLL_S = 0.1`, `DENIAL_RECORD_LINE_CAP = 16 MiB`, `DENIAL_RECORD_READ_CAP = 1 GiB`. Binding steps 1 to 6 and the read exactly as ADR-24 states; reuse `session_record.SESSION_ID_RE`, `_STAR` and `tilde`, and `read_first`'s open-and-recheck pattern (factor a shared helper into `session_record.py` rather than copy it).
- `tools/adlc/session_record.py` — the `log-lines` reader (ADR-25): candidates are the files in `root` matching `name` with mtime at or after the floor; under `line_header: glog` a line is read only when it opens with `LOG_HEADER_GLOG` and is matched **after** the header (a line without it is not read); exactly one candidate must hold a line whose message starts with an `id_lines` entry for the id; that file must hold exactly one `version_line` message; the remainder is the version, held to `VERSION_RE`, formatted through `reported_as`. Every failure is `version-unconfirmed` with its reason; `check()` dispatches on `format`. **The floor:** under `log-lines`, `check` ignores `created` and searches no second instant: the floor is the `started` it is given, so at the close-out (`_session_version(..., created=self._launch_started(run), resume=True)`, `sprint_exec.py` about line 4448) only the resume's own log can satisfy the resume, never the launch's; the `json-first-line` path keeps both instants (about line 273) unchanged.
- `tools/adlc/sprint_exec.py` — at the launch's exit, after `_read_result` and `_line_events` and **before `adapter.exit_class`** (about line 2817, ahead of `_session_version` at about 2826), and at the close-out resume's exit, after `_line_events` and before `_stream_hits` (about line 4423): when the block declares `denial_transcript`, call `denial_record.read` with the session id from the parsed result, the prompt the engine sent (`exec.promptPath`'s text, or the resume prompt), and the launch's start; append its denials to `result["denials"]` before `exit_class` and `_stream_hits` read them; log `denial_record_read`. At the launch, an `unread` result blocks the run with a blocker and note `denial_record_unread: <reason>` (decided after the version and straggler branches, before the halt), unless the launch already reads `error` with no session id, where it is a note only (that run ends `error` and never reaches the gate, architecture ADR-24). At the close-out, an `unread` result ends it through `_close_out_failed(run, "failed", "denial_record_unread: <reason>")`, after the surface and denial branches and before the version read, so nothing the resume wrote is carried back or merged. Record the read under `exec.denialRecord` (and `exec.closeOutDenialRecord`), path `~`-relative.
- `tools/adlc/tests/test_denial_record.py` (new), `tools/adlc/tests/test_session_record.py`, `tools/adlc/tests/test_exec_launch.py`, `tools/adlc/tests/test_exec_approve.py` — the cases below. Transcript fixtures are built from `.adlc/research/harness-probes/fixtures/antigravity.jsonl` plus the `ERROR` record shape in `antigravity.json`'s `lone-deny` evidence.

## Acceptance Criteria

- [ ] Over a transcript built from the committed fixture with one deny `ERROR` record, `read` returns one denial whose `command` is the refused `CommandLine`; with a non-denial `ERROR` record (no `match` text) and a failed command (`status: DONE`, exit 1), it returns none (benign).
- [ ] Each binding failure reads `unread` with its reason: no session id, an id failing the charset, a chunk directory whose real path leaves the root, a chunk file that is a symlink or a FIFO, a newest mtime before the launch's start, a line over the cap, a non-JSON line before the last, no `USER_INPUT` record holding the prompt, a last record that is not the final `PLANNER_RESPONSE` after the wait.
- [ ] A transcript that appears, or completes, within the wait reads `read`; one that does not reads `unread` after the wait (clock and sleep injected).
- [ ] At resume only records after the resume's prompt record count: a launch-time denial earlier in the same chunk file is not the resume's.
- [ ] Through the engine with a fake that writes the transcript: a denial with an `awaiting_approval` claim ends `blocked` with the command in `blockers`; a missing transcript ends `blocked` with `denial_record_unread`; a clean transcript halts at the gate as before (benign). The same three through the close-out resume: the denial and the missing transcript each end through `_close_out_failed` with `closeOut.status: failed` (reasons the denied command and `denial_record_unread`), nothing carried back; the clean one goes on to the version read (benign).
- [ ] `log-lines`, every fixture line behind the glog header (`I1209 05:15:29.069695      40 server.go:3178] Language server version: 1.5.27`): exactly one log holding `Created conversation <id> (backend=…)` and the version line reads `match` for checked `1.5.27`; the same lines with no header, or with the message not directly after the header, read `version-unconfirmed`; a newer version reads `version-moved`; zero or two logs holding the id, a log before the launch's start, a link, or two version lines read `version-unconfirmed`. A Codex `json-first-line` record reads as before.
- [ ] The resume floor: a launch log holding the id and `1.5.27`, mtime before the resume's start, with no resume log, reads `version-unconfirmed` at the close-out (the `created` instant is ignored); adding a resume log after the start reads `match`.
- [ ] `denial_record.py` imports only standard-library modules and not `harness_probe` (an `ast` walk of its imports against a fixed allowlist of the standard-library modules it uses, plus the toolkit's own stdlib-only modules it names; `sys.stdlib_module_names` is 3.10+, and the suite runs on 3.9).
- [ ] Blocks without `denial_transcript` (Claude, Codex, Copilot) make no transcript read and log nothing new.
- [ ] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_transcript_denial_blocks_the_run_whatever_the_claim` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_transcript_denial_blocks_the_run_whatever_the_claim` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_denial_record.py::test_each_binding_failure_reads_unread` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_exec_launch.py::test_an_unread_denial_record_blocks_the_run` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_denial_record.py::test_only_matching_error_records_are_denials` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_denial_record.py::test_resume_reads_only_records_after_its_own_prompt` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_exec_approve.py::test_close_out_resume_reads_its_transcript` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_session_record.py::test_log_lines_record_binds_by_content_and_reads_the_version` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_session_record.py::test_log_lines_record_binds_by_content_and_reads_the_version` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_denial_record.py::test_denial_record_imports_only_the_standard_library` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_denial_record.py::test_late_transcript_is_waited_for_within_the_bound` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_session_record.py::test_log_lines_matches_after_the_glog_header_only` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_session_record.py::test_a_launch_log_older_than_the_resume_never_satisfies_it` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_exec_approve.py::test_close_out_unread_transcript_fails_the_close_out` | yes |

## Technical Notes

- The reader never writes, moves or deletes; it reads the operator's home, so every test runs under a sandbox `HOME`.
- Bind to the stdout session id and the engine's own prompt, never to a path or id the model's text names (REQ-738 BR-3, REQ-725 BR-6, LESSON-847).
- Do not import `harness_probe` (ADR-5's reason). A test holds `denial_record` and `harness_probe.read_transcript` to the same commands over the committed fixture (TASK-352 holds the fake's shape).
- "Unread blocks" is a detector with a benign path: a complete, bound transcript with no denial must halt at the gate exactly as Codex does today.
- Keep the version read independent of the transcript read: one may be `match` and the other `unread`.
- LESSON-918: split lines on `b"\n"` only. LESSON-946: drive the block decision through `sprint_exec`, not `denial_record` alone.
