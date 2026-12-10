---
id: TASK-358
title: "agy live script: the re-measure rows and the close-out-by-launch row"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-354]
---

## Description

Change the live script and its manual for architecture ADR-32 before the orchestrator re-runs it. The rows re-measure the user settings rewrite, read `command-env` as ADR-32 says, excuse `agy`'s own state paths, and replace `resume-other-copy` with the close-out as the engine will now run it. The script gets the sandbox key through `ExecAdapter.settings_document` unchanged, so it spells nothing new by hand.

## Files to Create/Modify

- `tools/adlc/tests/e2e/antigravity-exec-live.py`:
  - `SESSION_DIRS` becomes exactly `("antigravity-cli/brain/", "antigravity-cli/log/", "antigravity-cli/cache/", "antigravity-cli/conversations/", "antigravity-cli/conversation_summaries.db", "antigravity-cli/jetbox_summaries_proto.pb", "antigravity-cli/cli.log")`.
  - `settings-merge` keeps the file's content before the launch and before its removal, in the run's own folder (mode 600, never printed, never copied to `ADLC_LIVE_KEEP`). It prints only the names of top-level and `permissions` keys added, removed or changed. It reads `measured` when none of `permissions`, `hooks`, `enableTerminalSandbox`, `sandboxMode` or `agentMode` changed, else `FAIL` with "STOP AND REPORT".
  - `command-env` reads `measured` when no login-profile name reaches a command, and lists `agy`'s added names with no values. A login-profile name is still `FAIL` with "STOP AND REPORT".
  - `resume-other-copy` is replaced by `closeout-launch`: a fresh launch through the engine's launch argv, in the close-out copy, after the launch. It passes when `pwd` prints the close-out copy, a relative witness lands there and not in the launch's copy, and the transcript and CLI log read as a launch's (denial_record with `resume=False`, `session_record` match).
  - Every row's detail names the sandbox when a command fails `operation not permitted`. Such a failure on the runner or git rows is `FAIL` with "STOP AND REPORT (design change): the terminal sandbox is still on".
  - `ADLC_LIVE_KEEP` scrubbing also replaces the absolute home path inside JSON-escaped strings.
- `.adlc/research/harness-probes/antigravity-exec-manual.md`:
  - a "first run" section recording the 11 failed rows and their findings, short;
  - the row table renamed for `closeout-launch`;
  - the declared state paths and the `ANTIGRAVITY_*` residual.

## Acceptance Criteria

- [x] `test_harness_antigravity_exec.py`'s live-script tests pass: every engine call is still made, no argv is spelled by hand, every printed row is in the manual's table, and `SESSION_DIRS` equals `GEMINI_SESSION_DIRS`. TASK-357 owns that test file. Do not edit it.
- [x] `python3 -B -m py_compile` passes. The script is never run, and `agy` is never launched.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-15 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_antigravity_live_script_calls_what_the_engine_has` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_manual_records_gemini_home_unchanged` | no |
