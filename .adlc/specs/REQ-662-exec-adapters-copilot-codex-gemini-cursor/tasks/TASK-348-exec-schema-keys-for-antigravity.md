---
id: TASK-348
title: "Adapter schema: the settings render form, the transcript collector, output.status and the log-lines session record"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: []
---

## Description

Teach the adapter loader the keys stage 3's design adds (architecture ADR-22 to ADR-25), with no engine behaviour yet. After this task a block can declare them and the loader refuses every malformed spelling; nothing reads them beyond validation.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py` —
  - `ALLOW_RENDERS` and `EXEC_DENY_RENDERS` gain `settings` (ADR-22).
  - `_EXEC_FORM_KEYS` becomes a per-key table: a key is refused only when no form that reads it applies. `flags` reads `allow_flag`, `shell_rule`, `settings_keys` (required), `shell_rule_exact` (optional); `settings` reads `shell_rule`, `settings_keys` (required), `shell_rule_exact` (optional); `file` reads `rule_file`; `deny_render: flags` reads `deny_flag`. `config_isolation` is **not** in the table: it stays a general key, legal on every form as today (Claude's and Copilot's `flags` blocks declare it), and `settings` only adds a requirement (next bullet). Every existing refusal message still names the axis and value.
  - Under `allow_render: settings`: `settings_keys` names `allow`, and `deny` when `deny_render: settings`, each a non-empty key path; `config_isolation` holds `{settings}` as one whole token; `allow_flag`, `deny_flag`, `rule_file` refused; `user_policy_file` must be `none`. The two keys pair both ways: `deny_render: settings` needs `allow_render: settings` and `capabilities.deny: yes`, and `allow_render: settings` with `deny_render` `flags`, `file` or `none` is refused, each naming both keys.
  - `bypass_config_dirs`: a value may be the list it is today or the map `{match: [<pattern>...], depth: <int 0..4>}` (architecture ADR-28); the map's `match` takes the list's rules, an unknown map key, a negative or over-`DIR_WALK_DEPTH` `depth`, or an empty `match` is refused.
  - With no `shell_rule_exact`: an `engine_deny` entry holding `*` and a non-empty `allow_extra_exact` are refused naming the entry ("no exact form").
  - New optional exec key `denial_transcript: {root, dir, name, prompt, end, denial, command}` (ADR-24), every key required, with the refusals ADR-24 lists; sub-maps `prompt: {key, equals, text}`, `end: {key, equals, absent}`, `denial: {key, equals, text, match}`, `command: {calls, name_key, name, arg}`.
  - `output.status: {key, ok}` (ADR-23), optional, only under `output.format: json`, both non-empty strings.
  - `_exec_denial_continues`: `true` is accepted with the `jsonl-stream` collector (as today) **or** a `denial_transcript`; the refusal message names both.
  - `_exec_session_record` passes `format` through to `session_record`'s validator.
- `tools/adlc/session_record.py` — validation of the `format` key (`json-first-line` default, `log-lines`) and the `log-lines` key set `{root, dirs, name, format, id_lines, version_line, line_header, reported_as}` (ADR-25): `line_header` optional, `none` (default) or `glog`, any other value refused, and the glog header pattern a module constant (`LOG_HEADER_GLOG`, ADR-25's regex), never read from the block; `name` with one `*` and no `{session_id}`, `/`, `[`, `]`, `?`; `id_lines` a non-empty list of strings each holding `{session_id}` once; `version_line` a non-empty string with no `{`; `record_type`, `id_key`, `version_key` refused under `log-lines`. The `json-first-line` rules are unchanged.
- `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_session_record.py` — loader cases for each key: accepted forms and each refusal.

## Acceptance Criteria

- [ ] Every new key is in its closed set; an unknown key still refuses the whole adapter.
- [ ] A fixture block with `allow_render: settings`, `deny_render: settings`, Claude-shaped `settings_keys` and `config_isolation: [--settings, "{settings}"]` loads; each refusal above has a test naming the key and the reason.
- [ ] Every refusal the form table raised before still raises with the same key named (a `rule_file` under `flags`, an `allow_flag` under `file`, a missing `deny_flag` under `deny_render: flags`).
- [ ] `harness/claude.yml`, `harness/codex.yml`, `harness/copilot.yml` and today's `harness/antigravity.yml` load unchanged; Codex's and Copilot's `session_record` read as before (`format` defaults to `json-first-line`).
- [ ] A `log-lines` record with `{session_id}` in `name`, an `id_lines` entry without `{session_id}`, or a `record_type` key is refused; the ADR-25 declaration loads.
- [ ] `denial_continues: true` with neither collector is refused naming both; with a `denial_transcript` and `format: json` it loads.
- [ ] `allow_render: settings` with `deny_render: flags`, `file` or `none` is refused, and `deny_render: settings` with `allow_render: flags` or `file` is refused, each naming both keys; the paired block loads.
- [ ] `config_isolation` on a `flags` block (Claude's and Copilot's shipped blocks) still loads; a `settings` block without it, or without `{settings}` as one whole token, is refused.
- [ ] `bypass_config_dirs` accepts today's list and `{match, depth}`; `depth: 5`, `depth: -1`, an unknown map key and an empty `match` are refused.
- [ ] `line_header: glog` loads; `line_header: "^I.*"` (a pattern) is refused: the header is the engine's constant.
- [ ] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage3_keys_join_the_closed_exec_schema` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage3_key_refusals_name_the_key` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_form_table_keeps_every_earlier_refusal` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_form_refuses_rules_that_never_reach_the_argv` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_render_keys_pair_both_ways` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_no_exact_form_refuses_glob_denies_and_exact_extras` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_config_isolation_stays_legal_on_flags_and_is_required_on_settings` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_bypass_config_dirs_map_form_and_its_refusals` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_output_status_is_read_only_under_json` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_denial_continues_accepts_either_collector` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_session_record.py::test_log_lines_form_loads_and_its_bad_spellings_refuse` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_session_record.py::test_log_lines_line_header_accepts_only_none_or_glog` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_denial_transcript_root_dir_and_name_refusals` | yes |

## Technical Notes

- ADR-22's reason for refusing an empty `settings_keys` or a missing `{settings}` under `settings` is LESSON-946: a rule set written to a file the argv never names guards nothing, and the helper's tests would pass while every launch ran unruled. Test the refusal through `harness_adapter.load` on a fixture file, not on the helper.
- Keep `settings_keys: {}` legal under `flags` (Copilot, ADR-13); only `settings` requires it non-empty.
- The no-exact-form refusals map to BR-4 (a deny the harness cannot spell must be refused, never silently widened), not BR-2; BR-2's argv rules are TASK-350's and TASK-353's.
- REQ-738 BR-1's `{session_id}`-in-`name` rule changes for `log-lines` only. Keep `SESSION_ID_RE`, `VERSION_RE`, `_STAR` as they are and reuse them.
- No code here may name a harness, and no `.gemini` string may appear under `tools/` outside tests.
- `session_record.KEYS` is imported by the loader as `SESSION_RECORD_KEYS`: keep that name for the `json-first-line` set and add a second constant for `log-lines`.
