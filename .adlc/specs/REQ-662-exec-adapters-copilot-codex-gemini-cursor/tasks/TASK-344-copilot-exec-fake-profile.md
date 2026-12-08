---
id: TASK-344
title: "The exec fake speaks Copilot"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-342]
---

## Description

Add a `copilot` profile to the engine's exec double (architecture ADR-20), so the offline suites can run Copilot once its block lands in TASK-345.

## Files to Create/Modify

- `tools/adlc/tests/fake_harness/exec_harness.py` — `PROFILES` gains `copilot`: parse the launch and resume templates (repeated `--allow-tool`/`--deny-tool`, `--trust-folder`, `--no-auto-update`, `--output-format json`, `--no-ask-user`, `--disable-builtin-mcps`, `--no-custom-instructions`, `--resume <id>`), answer `--no-auto-update --version`, refuse a `-p` loudly (BR-12: Copilot's template has none, so a `-p` means the engine built the wrong argv), read the whole prompt from stdin and record its line count, argv and environment; print `session.start`, `tool.execution_start`/`tool.execution_complete`, `assistant.message` and `result` records; scriptable to deny a command and carry on, exit `0` with a denial, mark a tool record `toolTelemetry.sandboxApplied: "true"`, add a `trustedFolders` entry to the watched config, and every behaviour the Codex profile scripts (exit codes, `awaiting_approval`, a config-surface edit, a `trust_watch` write, a nested launch). Fails loudly on any `forbidden_flags` token.
- `tools/adlc/tests/exec_helpers.py` — `Sandbox` accepts `copilot` (the wrapper is installed under the adapter's binary name).
- `tools/adlc/tests/test_exec_fake.py` (new, or the existing fake test module if one exists) — the shape test below.

## Acceptance Criteria

- [x] The fake's records for a scripted run equal, in event types and the keys the parser reads, those of `tools/adlc/tests/fixtures/copilot-1.0.119-events.jsonl`.
- [x] Given a 600-line prompt on stdin it records exactly 600 lines.
- [x] A scripted denial yields a `tool.execution_complete` with `success: false` and an `error.message` holding one of `harness_probe.COPILOT_REFUSALS`' texts, then more records and a `result`, exit `0`.
- [x] `copilot --no-auto-update --version` prints the declared version.
- [x] Any `forbidden_flags` token, and a `-p`, exits non-zero with a message naming it.
- [x] The shipped launch and resume argv run clean: exit `0`, no refusal.
- [x] The Claude and Codex profiles are unchanged.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-12 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_records_match_the_committed_capture` | no |
| AC-3 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_receives_a_600_line_prompt_whole` | no |
| BR-2 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_refuses_a_forbidden_flag` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_refuses_p_and_runs_the_clean_argv` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_denies_a_command_and_carries_on` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_answers_the_pinned_version_lookup` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_exec_fake.py::test_copilot_profile_writes_a_trusted_folder_when_scripted` | yes |

Lessons acknowledged: LESSON-847 (the fake puts a command only in its tool records and a refusal only in `data.error.message`; the tests read denials through the `toolCallId` join, never from the echoed prompt), LESSON-777 (the trust write lands in the file the block's `trust_watch` names, read back with the engine's own reader), LESSON-787 (the wrapper is what `copilot` resolves to on the sandbox PATH), LESSON-762 (each new test was seen to fail against a broken fake), LESSON-919 (every run and the direct profile call without bytecode).

## Technical Notes

- Stage 1 kept the exec fake separate from REQ-664's probe double (ADR-10); keep that, and hold shapes equal by the test above.
- Until TASK-345 the profile is exercised through a fixture adapter.
