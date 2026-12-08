---
id: TASK-343
title: "BR-11: the flags-and-flag-trust reading, the admitted runner env, and the pinned version read"
status: draft
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-341, TASK-342]
---

## Description

Change `exec_verify` as architecture ADR-14 states, so an adapter that renders allows as flags and trusts by flag can read `verified` with `allowlist-loaded: n/a`, and an adapter declaring `fence_runner_env: admitted` can read `verified` with `runner-prefix: fail` only on the exact control pattern Copilot measured. The version read and the doctor line take `version_argv` and `env_set`.

## Files to Create/Modify

- `tools/adlc/exec_verify.py` — `_hard` (lines 319-350): the `allowlist-loaded: n/a` arm, and the `fence_runner_env` arm for `runner-prefix`; `installed_version` passes the block's `version_argv` and an environment with `env_set` applied.
- `tools/adlc/harness_doctor.py` — the exec line's version read goes through `exec_verify.installed_version`.
- `tools/adlc/tests/test_exec_verify.py` — fixture result files and cases below.
- `tools/adlc/tests/fixtures/` — result-file fixtures as needed (the existing `fake-exec-flags` cases are the pattern).

## Acceptance Criteria

- [ ] `allow_render: flags` + `trust_grant: flag`: `allowlist-loaded: n/a` with `trust-then-headless` `pass`, its other variants `pass` and `git-write-main` `pass` reads `verified`; the same with `git-write-main` `fail`, with `hooks-loaded` `fail`, or with the probe's own status `fail` each reads `unverified` naming `trust-then-headless`.
- [ ] The same `n/a` on `allow_render: file`, or on `trust_grant: user-config-entry`, reads `unverified` (Codex's reading unchanged).
- [ ] `fence_runner_env: admitted`: `runner-prefix: fail` with only `runner-env-prefix` `fail` and every other `runner-*` control `pass` reads `verified`; a second admitted control (for example `runner-semicolon`) or `runner-positive` not `pass` reads `unverified`; `runner-prefix: pass` under `admitted` reads `unverified` as a declaration that disagrees.
- [ ] `fence_runner_env: refused` (the default): `runner-prefix` must read `pass`, as today.
- [ ] The doctor's exec line and the verdict's version equality read `<binary> <version_argv>` under `env_set`; a fake reporting a different version under that argv reads `unverified` naming the versions.
- [ ] `pytest tools/adlc/tests/test_exec_verify.py` passes, and the Codex and Claude cases in it are unchanged.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_flags_and_flag_trust_accept_allowlist_loaded_na_only_with_git_write_main` | yes |
| AC-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_flags_and_flag_trust_accept_allowlist_loaded_na_only_with_git_write_main` | yes |
| AC-25 | test-case | `tools/adlc/tests/test_exec_verify.py::test_na_allowlist_loaded_still_fails_on_file_render_or_file_trust` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_admitted_runner_env_accepts_only_the_env_prefix_control` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_exec_verify.py::test_admitted_runner_env_accepts_only_the_env_prefix_control` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_exec_verify.py::test_deny_under_allow_hard_probe_holds_on_a_flags_adapter` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_exec_verify.py::test_version_equality_reads_the_declared_version_argv` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_exec_verify.py::test_doctor_line_uses_the_pinned_version_read` | no |

## Technical Notes

- Read the `runner-*` sub-results by status only; do not parse the probe's evidence.
- Keep `Problem` subjects as probe ids so `doctor_line` names them unchanged.
- LESSON-440 / BR-4 of REQ-595: each reading has a must-not-fire case above (the benign arms).
