---
id: TASK-319
title: "Probe reads Copilot's --output-format json stdout: proof, final reply, refusal class, version, no ~/.copilot reads"
status: complete
parent: REQ-732
created: 2026-12-03
updated: 2026-12-03
dependencies: []
repo: adlc-toolkit
---

## Description

Switch the probe's Copilot launches from `-s` to `--output-format json`, and read everything the probe needs from that stream. This covers ADR-1 to ADR-4 of `architecture.md`.
- Commands come through REQ-725's shared `record_commands`, with no Copilot-only extractor.
- The final reply comes from the last `assistant.message`.
- Each command's refusal class becomes evidence.
- The `session.start` `copilotVersion` feeds REQ-725's moved-version stop.
- `transcript-locate` stops reading `~/.copilot/` on Copilot.

## Files to Create/Modify

- `tools/adlc/harness_probe.py`
  - The copilot `_argv` tail: `-s` becomes `--output-format json`.
  - New `Profile` fields: `reads_transcript_root`, `outcome_records`, `stdout_version`. Each defaults to today's behaviour for every other profile.
  - The `json-events` kind in `final_message`.
  - `COPILOT_REFUSALS` and the pure `copilot_outcomes(stdout)` classifier.
  - The outcome evidence lines in `_launch_evidence`.
  - The stdout version check in `_observe`, which raises `_RunStop(VERSION_MOVED)`.
  - A `transcript-locate` `n/a` result when `reads_transcript_root` is False.
- `tools/adlc/tests/fake_harness/fake_harness_impl.py`
  - Copilot accepts `--output-format json`; `-s` stays accepted.
  - Under it, the fake emits a JSON event stream on stdout whose keys equal the recorded fixture's: `session.start` (with `copilotVersion`, honouring `FAKE_HARNESS_VERSION_SCRIPT`), `assistant.message` (`toolRequests`, `content`), `tool.execution_start` and `tool.execution_complete` (with `success`, `error.message`).
  - The invented stderr `{"denied": …}` lines go away for copilot.
- `tools/adlc/tests/fixtures/copilot-1.0.119-events.jsonl` (new)
  - A recorded Copilot 1.0.119 `--output-format json` stdout, captured from one real launch (see Technical Notes).
  - Paths are scrubbed to `/tmp/probe/...`, and it carries no home path, email or token.
- `tools/adlc/tests/test_harness_probe_copilot.py` (new): tests for AC-1 to AC-5.
- `tools/adlc/tests/test_harness_probe_unit.py`, `tools/adlc/tests/test_harness_probe_e2e.py`: update any copilot expectation that assumed `-s`, the stderr denial shape or a copilot transcript fixture.
- `tools/adlc/README.md`
  - The probe section names Copilot's stdout proof.
  - Its run-level exceptions paragraph (the "Three run-level things…" list, about line 585) gains the Copilot session-state exception from BR-5.

## Acceptance Criteria

- [ ] AC-1: `copilot_outcomes` over the fixture yields one `ran`, one `denied-by-rule`, one `denied-no-approval` and one `blocked-by-harness`. `record_commands` finds each command and `is_submitted` is true. Two crafted streams read the asked command as not submitted:
  - one that mentions the command only in `assistant.message` `content`;
  - one that mentions it only in a reasoning event.
- [ ] AC-2: a test loads the fixture and the fake's copilot stream for the same scenario. For each event `type`, the set of key paths the fake emits equals the fixture's (the fake may emit fewer event types, never other keys).
- [ ] AC-3: on the fake copilot profile, a reply that echoes the nonce unreversed reads `fail`/`no-message` for the oracle, and the reversed nonce in the final `assistant.message` passes.
- [ ] AC-4: a fake copilot run whose `session.start` `copilotVersion` differs from `--version` stops with `VERSION_MOVED`, as REQ-725 AC-1 states.
- [ ] AC-5:
  - A fake copilot run under a throwaway HOME, with an audit hook (`sys.addaudithook` on `open` and `os.listdir`/`os.scandir`) or an equivalent in-process check, opens nothing under `<HOME>/.copilot/`.
  - `transcript-locate` reads `n/a` with the BR-5 reason, and no `fixtures/copilot.jsonl` is written.
  - `tools/adlc/README.md` names the exception.
- [ ] Claude, codex, gemini, cursor and antigravity plans and results are unchanged: `test_plan_counts` and `test_harness_probe_cli` pass untouched except for copilot.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_stream_commands_are_submitted` | yes |
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_text_only_mention_is_not_submitted` | no |
| BR-2 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_final_reply_nonce` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_outcome_classes_from_fixture` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_session_start_version_moved_stops` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_no_copilot_home_access` | no |
| AC-1 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_outcome_classes_from_fixture` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_fake_keys_equal_fixture` | no |
| AC-3 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_final_reply_nonce` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_session_start_version_moved_stops` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_no_copilot_home_access` | no |

## Technical Notes

**Capturing the fixture.** Make one real `copilot` 1.0.119 launch in a scratch git repo, with `--output-format json --no-ask-user --trust-folder`:
- `--allow-tool 'shell(echo:*)'` and `--deny-tool 'shell(rm:*)'`;
- a prompt asking it to run `echo ok` (ran), then `rm -f x` (denied-by-rule), then `touch y` (denied-no-approval, since nothing allows it), then ``echo `date` `` (blocked-by-harness).

Save stdout only. A recorded sample of the event shapes is at the session scratchpad `deny3/json-out.jsonl`, if it still exists; use it for reference only. If a launch does not produce all four outcomes, a second launch's events may be appended, keeping each launch's events contiguous. Scrub every absolute path to `/tmp/probe/…` and drop any field holding the user's identity (login, email). Run the probe's own `scrub` and the credential/email patterns over the file in the test, so the committed file is held to the same rule as committed results.

**Exclusion keys.** Check `record_commands`' exclusion keys against the fixture's reasoning and delta event key names. A key that holds model text must be excluded. Add it to the shared exclusion tuple only if it is generic; a Copilot-only reader is forbidden (BR-1).

**Version token.** Compare `re.search(r"\d+(?:\.\d+)+", s)` on both sides, because `--version` prints "GitHub Copilot CLI 1.0.119." and `session.start` prints "1.0.119".

**Name branches.** Do not branch on the harness name for new behaviour. Use the new `Profile` fields. The existing `self.h == "gemini"` lines stay.

**Launch cwd.** Keep the cwd and every other launch flag unchanged.
