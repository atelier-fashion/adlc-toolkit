---
id: TASK-352
title: "The exec fake speaks agy"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-350, TASK-351]
---

## Description

Give `tools/adlc/tests/fake_harness/exec_harness.py` an `antigravity` profile, installed as `agy`, that models `agy` 1.5.27's flags as well as its records (architecture ADR-29, LESSON-869): JSON only under `--output-format json`, rules only from `--settings`, a denial recorded only in the transcript, and a version pin it honours only when the engine sets it.

## Files to Create/Modify

- `tools/adlc/tests/fake_harness/exec_harness.py` — `PROFILES["agy"] = "antigravity"`; a parser for the launch (`--output-format json --settings <file>`, operator `--model`/`--effort`) and the resume (`... --conversation <id>`); `--version` (prints the scenario's version, writes nothing); `-p ""` exits 1 with the `status: ERROR` object of `l14`; an unknown flag exits 2; `-p` with a prompt, `--sandbox`, or any `forbidden_flags` token fails loudly. It reads the whole prompt from stdin and records its line count, argv and environment; matches commands against the settings document's `permissions.deny` word by word; writes the transcript chunk and the CLI log (ADR-24, ADR-25 paths) under `$HOME`, every log line behind the glog header in the 1.5.27 spelling (`I<MMDD> <HH:MM:SS.micro> <pad><tid> <file>:<line>] <message>`), with header lines besides the version and conversation lines; on `--conversation` a new log whose conversation line is a placeholder constant (`RESUME_LOG_LINE`) that the orchestrator's live run replaces (TASK-354 stop rules); prints `{conversation_id, status, response, num_turns, usage}`; and can be scripted for: each exit code, `awaiting_approval`, an un-allowed command (runs, as on `agy`), a denied command that the session carries on after, a non-denial `ERROR` record, a missing, late, cut or symlinked transcript, a surface edit mid-run, a nested launch, and a self-update (its next log names a newer version) that happens only when `AGY_CLI_DISABLE_AUTO_UPDATE` is not `true`.
- `tools/adlc/tests/exec_helpers.py` — `Sandbox` installs the fake as `agy`. (`EXEC_ADAPTERS` gains `antigravity` in TASK-356, once the block exists.)
- `tools/adlc/tests/test_exec_fake.py` — the profile cases below.

## Acceptance Criteria

- [ ] Launched with a 600-line prompt on stdin, the fake records exactly 600 lines.
- [ ] Without `--output-format json` it prints plain text; without `--settings` it reads no rules (an engine that dropped either would fail a test).
- [ ] Its transcript records hold, per record type, the same keys as `.adlc/research/harness-probes/fixtures/antigravity.jsonl`, and its denial record the keys of the `lone-deny` evidence's `following` record; `denial_record.read` and `harness_probe.read_transcript` read the same commands from a fake transcript.
- [ ] Its CLI log holds one version line and one conversation line, each behind the glog header in the 1.5.27 log's spelling, read back by `session_record.check` with `line_header: glog` as `match`, and as `version-unconfirmed` with `line_header: none` (the header is really there).
- [ ] A scripted denial: the session continues, exits 0 with `SUCCESS`, and the denial is only in the transcript.
- [ ] The self-update scenario: with the variable absent, its next launch's log names the newer version; with `true`, it does not.
- [ ] `-p`, `--sandbox` and `--dangerously-skip-permissions` each fail the test loudly; the clean argv runs.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-12 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_records_match_the_committed_fixture` | no |
| AC-3 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_receives_a_600_line_prompt_whole` | no |
| BR-2 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_refuses_p_sandbox_and_forbidden_flags` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_gates_output_and_rules_on_the_real_flags` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_denies_and_carries_on_recording_only_in_the_transcript` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_updates_itself_unless_pinned` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_exec_fake.py::test_antigravity_profile_exits_with_each_declared_code` | no |

## Technical Notes

- LESSON-869: model the flag as well as the payload. LESSON-888: the denial's `error` text is the probe's, character for character.
- The fake never shells out to a real `agy` and the suite passes offline (BR-12).
- Keep the probe fake (`fake_harness_impl.py`) and this one apart (ADR-10); hold their `agy` record shapes equal with the test above, not by sharing code.
- The self-update scenario exists so TASK-353 can show, through the engine's real launch, that `env_set` is what holds the version (LESSON-946).
