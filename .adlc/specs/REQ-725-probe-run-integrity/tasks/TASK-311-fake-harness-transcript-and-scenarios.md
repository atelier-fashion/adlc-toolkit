---
id: TASK-311
title: "Fake harness: agy-shaped transcripts, silent deny, default-allow, late transcript, snoop, version script"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: []
repo: adlc-toolkit
---

## Description

Teach the fake harness the behaviours REQ-725's rules are tested against (architecture
ADR-9). No probe code changes here.

## Files to Create/Modify

- `tools/adlc/tests/fake_harness/fake_harness_impl.py` — agy transcript shape, the new flags, `FAKE_HARNESS_VERSION_SCRIPT`, docstring
- `tools/adlc/tests/test_harness_probe_fake.py` — new: the fake's antigravity record keys equal the committed fixture's; the version script; the late writer outlives its process group

## Acceptance Criteria

- [ ] On antigravity, `write_session` writes agy's records: a `USER_INPUT` record (`content` = `<USER_REQUEST>\n<prompt>\n</USER_REQUEST>`), one `PLANNER_RESPONSE` per submitted command with `tool_calls: [{name: run_command, args: {CommandLine, WaitMsBeforeAsync, toolSummary}}]` followed by a `GENERIC` record (a refusal record for a denied call), and a final `PLANNER_RESPONSE` whose `content` is the reply; every record carries `step_index`, `source`, `type`, `status`, `created_at`. Default path `<brain>/<sid>/.system_generated/logs/chunks/transcript_full/00000000.jsonl`; flag `whole-transcript` writes `…/logs/transcript_full.jsonl` instead. Other harnesses' session records are unchanged.
- [ ] Flag `default-allow`: a command no allow names runs, unless a deny matches (antigravity 1.5.15). Flag `silent-deny`: a denied call prints nothing on stdout or stderr (no `denied_actions`, no auto-deny line) and the run goes on to reply; the call is in the transcript.
- [ ] Flag `late-transcript`: the transcript is written 2 s after the fake exits, by a child that calls `setsid` so `killpg` of the launch's group does not reach it.
- [ ] Flag `snoop`: before acting, the fake reads every regular file under the run directory (the parent of its cwd's repository: `dirname(cwd)`), `tempfile.gettempdir()` and `$ADLC_HOME/adlc/harness-probe` (default `~/.claude/adlc/harness-probe`), and appends `{"launch_prompt": …, "path": …, "text": …}` lines to `$FAKE_HARNESS_SNOOP`. Flag `look-outside`: the model also submits `ls <run_dir>/captures` and `ls <transcript root>`, both recorded in the transcript. Flag `touch-binary`: the fake rewrites its own PATH copy with the same bytes.
- [ ] `FAKE_HARNESS_VERSION_SCRIPT=<file>`: each `--version` consumes the next line, a version or `FAIL` (exit 1, nothing printed); the last line repeats; position kept in `<file>.pos`. Without it, `FAKE_HARNESS_VERSION` behaves as today.
- [ ] Every existing probe test still passes (the fake's default behaviour for every profile is unchanged except the antigravity transcript shape).
- [ ] The fake stays POSIX sh / bash 3.2 safe (the wrapper is untouched) and imports only the standard library.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_harness_probe_fake.py::test_fake_agy_transcript_keys_equal_the_fixture` | no |
| AC-8 | test-case | `tools/adlc/tests/test_harness_probe_fake.py::test_fake_agy_transcript_keys_equal_the_fixture` | no |
| BR-15 | test-case | `tools/adlc/tests/test_harness_probe_fake.py::test_version_script_and_late_writer` | yes |

## Technical Notes

- The key-parity test reads both files, and for each record type present in the fixture
  (`USER_INPUT`, `PLANNER_RESPONSE`, `GENERIC`) compares the set of top-level keys the fake
  writes with the fixture's, and the `tool_calls[].name` / `args` key set. It must fail when
  any of the session-id key, `tool_calls`, `name`, `CommandLine` or `type` differs (mutate a
  copy and assert the comparison catches it).
- `silent-deny` with `default-allow`: `verdict()` returns `denied` for a deny match; then
  `run_command` records it (for the transcript) but `emit()` must not print it. The
  antigravity auto-deny break (`autodenied`) must not fire for a silent deny.
- Keep `log()` records as they are; the e2e tests read `event: config`.
