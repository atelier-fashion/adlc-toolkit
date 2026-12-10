---
id: TASK-354
title: "The recorded real agy run: its rerunnable script, the manual, and the parser fixtures it captures"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-353, TASK-356]
---

## Description

Write the script that runs the engine's own argv, environment, settings document and readers against the installed `agy` 1.5.27, and the offline tests that hold it to the engine (architecture ADR-30, the amendment's ASSUME-033 bullet). **The run itself is executed by the orchestrator, against the real `agy`, not by an implementer agent.** The implementer writes the script, the manual's skeleton and the tests, and stops; the orchestrator runs the script after TASK-353 and TASK-356 are committed, commits the manual's rows and the captures, and applies the block changes the rows call for.

## Files to Create/Modify

- `tools/adlc/tests/e2e/antigravity-exec-live.py` (new) — following `copilot-exec-live.py`: builds every argv through `ExecAdapter.tiers`, `settings_document`, `launch_argv`; the child environment through `child_env` (with `env_set`) and the run tag; renders working copies through `exec_surfaces`; reads denials through `denial_record.read` and versions through `session_record.check`. Prints `<row> <pass|FAIL|measured> <detail>`, exits 1 on any FAIL. Runs with the operator's real HOME (`agy`'s login), never reads or copies a credential file, never prints a token, writes only in its own folder under the ADLC state area, pushes only to its own bare origin. `ADLC_LIVE_USER_SETTINGS=1` is required for row `settings-merge`, which creates `~/.gemini/antigravity-cli/settings.json` only when it is absent, records its checksum before removing it (LESSON-889), and refuses to run when the file already exists. `ADLC_LIVE_ONLY=<group>` reruns a group (`resume`, `runner`, `settings`, `subagent`). `ADLC_LIVE_KEEP=<dir>` keeps scrubbed outputs.
- `.adlc/research/harness-probes/antigravity-exec-manual.md` (new) — following `copilot-exec-manual.md`: the engine's launch as shipped, the runs, the row table of ADR-30 (rows left `not yet run` until the orchestrator runs them), and the facts no probe measures.
- `tools/adlc/tests/fixtures/exec-output/antigravity-exec-launch.1.5.27.stdout.json`, `antigravity-exec-resume.1.5.27.stdout.json`, `antigravity-exec-transcript.1.5.27.jsonl`, `antigravity-exec-cli.1.5.27.log` (new, from the orchestrator's run; synthetic placeholders marked `synthetic` in the fixtures README until then) and `tools/adlc/tests/fixtures/exec-output/README.md` rows.
- `tools/adlc/tests/test_harness_antigravity_exec.py` — the capture and live-script tests below.
- `harness/antigravity.yml` — only as rows require (see Technical Notes), by the orchestrator or on its instruction.

## Acceptance Criteria

- [x] The script imports and calls the engine's pieces (a test parses it and asserts each named function is called and none of the argv is spelled by hand), and every row name it prints is in the manual's table.
- [x] Rows recorded by the orchestrator's run, each `pass` or `measured`, or the block changed and the row re-run: `launch-no-p`, `deny-holds`, `denial-record-launch`, `edit-lands`, `runner-at-toolkit-root`, `runner-state-arg`, `push-through-runner`, `gh-and-fetch`, `command-env`, `session-version`, `resume-continues`, `resume-keeps-rules`, `denial-record-resume`, `resume-session-version`, `resume-other-copy`, `settings-merge`, `surfaces-absent`, `subagent-denial`, `processes-after-exit`, `gemini-home`, `exit-codes`, `version-lookup`.
- [x] The committed captures parse with the shipped block: the launch yields its response and `conversation_id`, the resume the same id, the transcript the launch's denial through `denial_record`, the log `1.5.27` through `session_record`; a truncated copy, a `status: ERROR` copy and non-JSON stdout each read `exitClass: error`.
- [x] No capture holds a string the redaction chain matches, an absolute home path, an email address or an account name (LESSON-746).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_real_agy_captures_parse_with_the_shipped_block` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_real_agy_captures_parse_with_the_shipped_block` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_resume_capture_continues_the_launch_conversation` | no |
| BR-8 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_captured_transcript_reads_denied` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_captured_cli_log_reads_the_pinned_version` | no |
| BR-15 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_antigravity_live_script_calls_what_the_engine_has` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_the_manual_records_gemini_home_unchanged` | no |

## Technical Notes

- **Who runs it.** An implementer agent must not launch `agy`: each launch is a real model session on the operator's account. The orchestrator runs `python3 -B tools/adlc/tests/e2e/antigravity-exec-live.py` once, in the background, after TASK-353 and TASK-356 are committed, and commits its output. Five model launches (L1 to L5) plus two that cost none.
- **Stop rules (ADR-30).** Block-only changes: a refused `runner-at-toolkit-root` → `fence_runner_launcher: temp`, re-run `ADLC_LIVE_ONLY=runner`; a surface that still loads → add it to `config_surfaces`; `session-version` reads `version-unconfirmed` because the launch log's header, conversation line or version line is spelled otherwise than the block → correct `line_header`, `id_lines` or `version_line`; the resume's log line → add its prefix to `session_record.id_lines`. Either log change also updates the fake's log lines (TASK-352's header and `RESUME_LOG_LINE`) and the `log-lines` fixtures, and reruns `test_exec_approve.py`'s approval-protocol suite and `test_session_record.py` (LESSON-869). A session or state directory `gemini-home` shows `agy` writing besides `brain/` and `log/` → name it in the manual and add it to TASK-353's AC-5 test constant. Design changes, stop and report to the operator: `git fetch` cannot write `refs/remotes`; a command's environment carries the operator's login profile; a process outlives `agy` without the run's token; `agy` writes under `~/.gemini` outside its session and state directories (`antigravity-cli/brain/`, `antigravity-cli/log/`, and any the row names), `antigravity-cli/settings.json` and every file outside `antigravity-cli/` included; the transcript is incomplete at exit past the wait; the resume does not continue the conversation; a deny does not hold under `--settings` without `-p`.
- `settings-merge` writes the operator's user settings path. It runs only with `ADLC_LIVE_USER_SETTINGS=1`, only when the file is absent, and checks the file's absence again after.
- LESSON-888: the runner rows use the prompt's own line, character for character. LESSON-889: compare before you restore. LESSON-766: `exit-codes` and `version-lookup` cost no model call; run them first.
