---
id: TASK-342
title: "Engine arms: env_set, the pinned version lookup, the flag trust watch, denials that outrank a claim, and the sandbox refusal"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-341]
---

## Description

Make the engine act on the keys TASK-341 added (architecture ADR-12, ADR-14's sandbox clause, ADR-15, ADR-16, ADR-18's reader). This task owns the version lookup for every reader; TASK-343 only consumes it.

## Files to Create/Modify

- `tools/adlc/harness.py` — `_version` runs `<binary> <version_lookup.argv>` with `version_lookup.env` applied, for every caller (REQ-654 detect and doctor rows, `exec_verify.installed_version`, `sprint_exec._gate`).
- `tools/adlc/exec_adapter.py` — `child_env` applies `env_set` after the passthrough copy and before `ADLC_EXEC_RUN`/`ADLC_DISABLE_DELEGATE`; the `denials` collector over every event of `output.denials.event` with `match`; `exit_class` returns `denied` on a `denial_continues` block whenever the collector found one, claim or not, and `error` for a stream cut short whatever it holds; a stream whose tool records carry `toolTelemetry.sandboxApplied: "true"` under `fence_runner_env: admitted` is a protocol violation.
- `tools/adlc/exec_trust.py` — `user_config_path` reads `trust_watch.path` when the adapter has no `paths.config.user`; the `json-comments` reader lives here (whole-line `//` comments dropped, then strict JSON, one object required).
- `tools/adlc/exec_surfaces.py` — `_json_hits` reads `json-comments` files through that reader (one reader, two callers); the path-keyed map form of `bypass_config_keys` (architecture ADR-18): keys compared as `realpath`ed absolute paths, never split on dots, `covers: ancestor | exact`, checked against the working copy, the main repository root and the close-out working copy; a file that does not parse refuses naming it, with the trailing-comma remediation line.
- `tools/adlc/harness_doctor.py` — the version read at line 228 passes the adapter, so it takes `version_lookup`.
- `tools/adlc/sprint_exec.py` — pre-flight accepts `trust_grant: flag` (`sprint_exec.py:813`); `_trust_baseline`/`_trust_file_check` run for it through `user_config_path`, and `trust_snapshot` (`sprint_exec.py:502`) gains the `json-comments` format (snapshot = sorted list at `trust_watch.key`, `unreadable` when the reader refuses); `blockers` holds the harness's last message and the denied commands.
- `tools/adlc/tests/test_exec_launch.py`, `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_exec_trust.py`, `tools/adlc/tests/test_harness.py` (or the module that tests `_version`) — the cases below, on fixture adapters (the Copilot block lands in TASK-345).

## Acceptance Criteria

- [x] A fixture adapter with `env_set: {FOO_PIN: "false"}` launches its fake with `FOO_PIN=false` and nothing else beyond `env_passthrough`, `auth_env` and the engine's variables; a block without `env_set` launches exactly as before.
- [x] Every version read runs `<binary> <version_lookup.argv>` under `version_lookup.env`; an adapter without `version_lookup` runs `<binary> --version` as before.
- [x] Pre-flight accepts `trust_grant: flag`; grant and revoke write nothing; an entry the fake adds to the watched key logs `trust_file_changed` naming it and does not block; a change elsewhere in the file, or no change, logs nothing; a file that does not parse after its comments are dropped logs `unreadable`.
- [x] On a `denial_continues` fixture, a stream with one denial record and a `Terminal state: completed` claim reads `denied`, the REQ is `status: blocked` with the last message and the denied command in `blockers`, never `completed` or `merged`; a failed tool record whose message matches no `match` entry is not a denial; a cut-short stream holding a denial reads `error`.
- [x] On a block without `denial_continues`, a claim still outranks a denial, as today (Claude and Codex unchanged).
- [x] A `sandboxApplied: "true"` record under `fence_runner_env: admitted` blocks the run as a protocol violation; the same record under `refused`, and `"false"` under `admitted`, do not.
- [x] The bypass scan reads a `json-comments` file with `//` lines and finds its keys; a strict-JSON file reads as before; a file with a trailing comma refuses naming the file.
- [x] Path-keyed map: an approval at the working copy, the main repo root, or (under `ancestor`) an ancestor of either refuses naming the location; an approval at a sibling path, an empty `tool_approvals`, or (under `exact`) an ancestor does not; a location key holding dots is matched whole.
- [x] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-13 | test-case | `tools/adlc/tests/test_exec_launch.py::test_env_set_reaches_the_child_and_nothing_else_does` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_exec_launch.py::test_env_set_reaches_the_child_and_nothing_else_does` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_exec_trust.py::test_flag_trust_writes_nothing_and_watches_the_trust_key` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_exec_trust.py::test_flag_trust_writes_nothing_and_watches_the_trust_key` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_denials_are_collected_from_every_tool_record` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_denial_outranks_the_claim_when_the_harness_carries_on` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_denial_outranks_the_claim_when_the_harness_carries_on` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_launch.py::test_every_version_read_takes_the_declared_lookup` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_bypass_scan_reads_json_with_comment_lines` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_path_keyed_saved_approvals_refuse_only_covering_locations` | yes |
| BR-19 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_sandboxed_tool_record_blocks_an_admitted_runner_env_run` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_env_set_refuses_every_name_the_engine_sets` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_a_denial_outranks_the_claim_only_where_the_harness_carries_on` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_denial_command_is_read_beside_match_only` | yes |
| BR-19 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_a_sandboxed_tool_record_violates_only_an_admitted_runner_env` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_saved_approvals_are_checked_at_the_repo_root_and_the_working_copy` | yes |

Lessons: LESSON-887 (the sandbox refusal under `fence_runner_env: admitted`), LESSON-777 (a
path-keyed approval is checked at the main repository roots, not only the working copy),
LESSON-847 (denials and their commands are read from the harness's tool records, never from
model text), LESSON-787 (the version-lookup test asserts its stub is what `PATH` resolves).

## Technical Notes

- The match strings are `harness_probe.COPILOT_REFUSALS`' texts; the engine must not import `harness_probe` (stdlib-pinned, ADR-5). The strings live in the adapter data.
- `exit_class` today ignores `denials` when a claim exists (`exec_adapter.py:823`); keep that branch for blocks without `denial_continues`.
- The `json-comments` reader drops only lines whose first non-blank characters are `//`; anything else is strict JSON. Security-relevant: a file it cannot read is never treated as empty for the bypass scan (refuse), only for the trust log (`unreadable`).
- Test env: throwaway `HOME`, `ADLC_HOME`; never mix test directories in one pytest call.
