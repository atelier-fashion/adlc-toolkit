---
id: TASK-341
title: "Adapter schema: the keys a flag-trust, no-sandbox adapter needs"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: []
---

## Description

Teach the adapter loader the keys stage 2's design adds (architecture ADR-12 to ADR-18), with no engine behaviour yet. After this task a block can declare them and the loader refuses every malformed spelling; nothing reads them.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py` —
  - top level: `version_lookup: {argv, env}` (argv a non-empty token list, env a name→string map under the `env_set` name rules; default `{argv: [--version], env: {}}`);
  - exec keys: `env_set` (name pattern `^[A-Z][A-Z0-9_]*$`, no `ADLC_` prefix, not also in `env_passthrough` or `auth_env`, string values); `forbidden_env` (names refused in `env_passthrough`, `auth_env` and `env_set`); `fence_runner_env` (`admitted | refused`, default `refused`; `admitted` refused when `capabilities.unmatched_default` is `sandbox`); `trust_watch: {path, format, key}` (required under `trust_grant: flag`, refused under any other; `path` absolute or starting `$HOME/`; `format` one of `json-comments`); `denial_continues` (bool, default false); `output.denials.match` (non-empty list of strings, only under `jsonl-stream`);
  - `settings_keys: {}` accepted under `allow_render: flags`, with `{settings}` then not a declared placeholder;
  - `bypass_config_keys` (lines 903-915): a file's list is all dotted-key strings, as today, or exactly one path-keyed map `{map, entry, covers}` (architecture ADR-18): `map` and `entry` non-empty strings, `covers` `ancestor` or `exact`, no other key; a list mixing the two forms, two maps, or a map with a missing or unknown key is refused naming the file. The file-path rule is unchanged.
- `tools/adlc/session_record.py` — the per-session directory layout (ADR-12): `name` may hold one `/` with `{session_id}` in the directory part, `dirs` may be empty; every other refusal unchanged.
- `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_session_record.py` — loader cases for each key: accepted forms and each refusal.

## Acceptance Criteria

- [x] Every new key is in its closed set, and an unknown key still refuses the whole adapter.
- [x] Each refusal listed above has a test naming the key and the reason in the error.
- [x] `harness/claude.yml`, `harness/codex.yml` and `harness/antigravity.yml` load unchanged and read the same defaults as before (`version_lookup` `[--version]`, `fence_runner_env refused`, `denial_continues false`); Codex's `session_record` reads as before.
- [x] `fence_runner_env: admitted` loads on an adapter with no `unmatched_default` and is refused, naming the sandbox, on one whose `unmatched_default` is `sandbox`.
- [x] A `session_record` name with two `/`, a `..` segment, or `{session_id}` absent is refused; `{session_id}/events.jsonl` with empty `dirs` loads.
- [x] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage2_keys_join_the_closed_exec_schema` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage2_key_refusals_name_the_key` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_env_set_refuses_engine_and_passthrough_names` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_fence_runner_env_admitted_is_refused_on_a_sandboxing_adapter` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_session_record.py::test_per_session_directory_layout_loads_and_its_bad_spellings_refuse` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_bypass_config_keys_path_keyed_map_form_and_its_refusals` | yes |

## Technical Notes

- Follow the form-dependent key pattern ADR-1 set: a key for the wrong form is refused, so `trust_watch` under `user-config-entry` and `denials.match` under `json` are errors.
- `forbidden_env` is a list of names; keep it separate from `forbidden_flags`, which the lint matches as argv tokens.
- `version_lookup` is top level, not under `exec`, because REQ-654's detect and doctor rows read it too (ADR-12).
- No `tools/adlc` code may branch on a harness name.
