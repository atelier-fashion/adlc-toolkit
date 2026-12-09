---
id: TASK-346
title: "The recorded real Copilot run, its rerunnable script, and the parser fixtures it captures"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-345]
---

## Description

Run the engine's own argv, environment and rendered flags against the installed GitHub Copilot CLI 1.0.119 in a throwaway repository with a linked worktree, record what no probe measures (architecture ADR-19, ASSUME-033), and commit the script that reruns it. A row that fails changes the block before the stage ships.

## Files to Create/Modify

- `tools/adlc/tests/e2e/copilot-exec-live.py` (new) — following `codex-exec-live.py`: builds the argv and environment through `exec_adapter`, never by hand; prints `<row> <pass|FAIL> <detail>` and exits 1 on any failure; touches nothing outside its throwaway directory, a throwaway `HOME` copy of the Copilot auth it needs, and `$TMPDIR`.
- `.adlc/research/harness-probes/copilot-exec-manual.md` (new) — following `codex-exec-manual.md`: the engine's launch as shipped, the row table, and the facts no probe measures.
- `tools/adlc/tests/fixtures/exec-output/copilot-exec-launch.1.0.119.stdout.jsonl`, `copilot-exec-resume.1.0.119.stdout.jsonl` (new) — redacted per REQ-664 BR-9; the fixtures README gains their rows.
- `tools/adlc/tests/test_harness_copilot_exec.py` — the capture and live-script tests below.
- `harness/copilot.yml` — only if a row fails (see Technical Notes).

## Acceptance Criteria

- [ ] Rows recorded, each `pass`, or the block changed and the row re-run: `launch-no-p`, `edit-lands`, `resume-continues`, `resume-keeps-rules`, `resume-trust`, `resume-other-copy`, `trust-writes-nothing`, `session-version`, `saved-approvals` (whether an approval saved for a directory applies headlessly, and whether it applies below that directory; narrow the block to `exact`, or drop the entry, only on that evidence), `denial-continues`, `surfaces-absent`, `push-through-runner`, `no-builtin-mcp`.
- [ ] `launch-no-p` and `resume-trust` each run a command only a rendered `--allow-tool` admits (the trust witness at the shipped launch and at resume), and `resume-trust` also shows a denied one refused.
- [ ] `trust-writes-nothing`: `trustedFolders` in `$HOME/.copilot/config.json` is unchanged after the launch and after the resume, and the engine logged no `trust_file_changed` (AC-5 as amended).
- [ ] The committed captures parse with the shipped block: the launch yields its final message and session id, the resume continues the same id, and the denial row's stream reads `denied`; a truncated copy, an empty-message copy and non-JSON stdout each read `exitClass: error`.
- [ ] No string in the captures matches the redaction chain or holds an absolute home path.
- [ ] A test holds the live script to the engine: it builds its argv through `exec_adapter`, and every row name it prints is in the manual's table.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_real_copilot_captures_parse_with_the_shipped_block` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_real_copilot_captures_parse_with_the_shipped_block` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_resume_capture_continues_the_launch_session` | no |
| BR-11 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_manual_records_trust_and_allows_at_the_shipped_launch` | no |
| BR-15 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_copilot_live_script_calls_what_the_engine_has` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_the_manual_records_trust_writes_nothing` | no |

## Technical Notes

- This is a real-binary run with real model calls; run it in the background, once, and commit its output. Pin the version: `--no-auto-update` and `COPILOT_AUTO_UPDATE=false` come from the block, not the script.
- If `resume-other-copy` still moves to the launch's directory with `COPILOT_DISABLE_RESUME_AUTO_CD` set, stop and report: that is a design change. If a working-copy skill, command, agent, MCP server or hook still loads, add its path to `config_surfaces`. If `trust-writes-nothing` fails, stop and report: ADR-15's log becomes a refusal, which is a design change.
- If `--disable-builtin-mcps` is refused by the installed CLI, drop it from `config_isolation` and record the residual.
- LESSON-889: compare before you restore. LESSON-888: measure the shipped spelling character for character. LESSON-777: check which key the harness writes trust under for a linked worktree.
