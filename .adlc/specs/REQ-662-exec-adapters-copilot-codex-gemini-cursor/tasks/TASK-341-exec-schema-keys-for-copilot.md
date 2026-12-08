---
id: TASK-341
title: "Exec schema: the keys a flag-trust, no-sandbox adapter needs"
status: draft
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: []
---

## Description

Teach the adapter loader the keys stage 2's design adds (architecture ADR-12 to ADR-16), with no engine behaviour yet. After this task a block can declare them and the loader refuses every malformed spelling; nothing reads them.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py` — `_EXEC_KEYS` and the validators: `env_set` (name pattern `^[A-Z][A-Z0-9_]*$`, no `ADLC_` prefix, not also in `env_passthrough` or `auth_env`, string values), `version_argv` (non-empty list of tokens, default `[--version]` when absent), `forbidden_env` (names refused in `env_passthrough`, `auth_env` and `env_set`), `fence_runner_env` (`admitted | refused`, default `refused`; `admitted` refused when `capabilities.unmatched_default` is `sandbox`), `trust_watch` (required under `trust_grant: flag`, refused under any other; an absolute path or one starting `$HOME/`), `denial_continues` (bool, default false), `output.denials.match` (non-empty list of strings, only under `jsonl-stream`), and `settings_keys: []` accepted under `allow_render: flags`, with `{settings}` then not a declared placeholder.
- `tools/adlc/tests/test_exec_adapter.py` — loader cases for each key: accepted forms and each refusal.
- `tools/adlc/tests/fixtures/harness/` — fixture adapters only if an existing one cannot carry a case.

## Acceptance Criteria

- [ ] Every new key is in the closed set, and an unknown key still refuses the whole adapter.
- [ ] Each refusal listed above has a test naming the key and the reason in the error.
- [ ] `harness/claude.yml` and `harness/codex.yml` load unchanged, and their exec blocks read the same defaults as before (`version_argv [--version]`, `fence_runner_env refused`, `denial_continues false`).
- [ ] `fence_runner_env: admitted` loads on an adapter with no `unmatched_default` and is refused, naming the sandbox, on one whose `unmatched_default` is `sandbox`.
- [ ] `pytest tools/adlc/tests/test_exec_adapter.py` passes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage2_keys_join_the_closed_exec_schema` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_stage2_key_refusals_name_the_key` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_env_set_refuses_engine_and_passthrough_names` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_fence_runner_env_admitted_is_refused_on_a_sandboxing_adapter` | yes |

## Technical Notes

- Follow the form-dependent key pattern ADR-1 set: a key for the wrong form is refused, so `trust_watch` under `user-config-entry` and `denials.match` under `json` are errors.
- `forbidden_env` is a list of names; keep it separate from `forbidden_flags`, which the lint matches as argv tokens.
- No `tools/adlc` code may branch on a harness name.
