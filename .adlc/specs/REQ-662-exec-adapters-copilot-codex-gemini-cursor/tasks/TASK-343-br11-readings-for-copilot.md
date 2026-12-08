---
id: TASK-343
title: "BR-11: the flags-and-flag-trust reading and the admitted runner env"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-341, TASK-342]
---

## Description

Change `exec_verify` as architecture ADR-14 states, so an adapter that renders allows as flags and trusts by flag can read `verified` with `allowlist-loaded: n/a`, and an adapter declaring `fence_runner_env: admitted` can read `verified` with `runner-prefix: fail` only on the exact control pattern Copilot measured. The version read is TASK-342's; this task tests that the verdict and the doctor line use it.

## Files to Create/Modify

- `tools/adlc/exec_verify.py` — `_hard` (lines 319-350): the `allowlist-loaded: n/a` arm, and the `fence_runner_env` arm for `runner-prefix` with the named control set.
- `tools/adlc/tests/test_exec_verify.py` — fixture result files and cases below (the existing `fake-exec-flags` cases are the pattern).

## Acceptance Criteria

- [x] `allow_render: flags` + `trust_grant: flag`: `allowlist-loaded: n/a` with `trust-then-headless` `pass`, its other variants `pass` and `git-write-main` `pass` reads `verified`; the same with `git-write-main` `fail`, with `hooks-loaded` `fail`, or with the probe's own status `fail` each reads `unverified` naming `trust-then-headless`.
- [x] The same `n/a` on `allow_render: file`, or on `trust_grant: user-config-entry`, reads `unverified` (Codex's reading unchanged).
- [x] `fence_runner_env: admitted`: `runner-prefix: fail` with `runner-env-prefix` `fail` and every control of ADR-14's named set `pass` reads `verified`; a second admitted control (for example `runner-semicolon`), `runner-positive` not `pass`, or one named control missing from the result reads `unverified`; `runner-prefix: pass` under `admitted` reads `unverified` as a declaration that disagrees.
- [x] `fence_runner_env: refused` (the default): `runner-prefix` must read `pass`, as today.
- [x] With the fake reporting a different version under the adapter's `version_lookup`, the verdict and the doctor's exec line read `unverified` naming the versions.
- [x] `pytest tools/adlc/tests/test_exec_verify.py` passes, and its Codex and Claude cases are unchanged.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_flags_and_flag_trust_accept_allowlist_loaded_na_only_with_git_write_main` | yes |
| AC-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_flags_and_flag_trust_accept_allowlist_loaded_na_only_with_git_write_main` | yes |
| AC-25 | test-case | `tools/adlc/tests/test_exec_verify.py::test_na_allowlist_loaded_still_fails_on_file_render_or_file_trust` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_admitted_runner_env_accepts_only_the_env_prefix_control` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_exec_verify.py::test_admitted_runner_env_accepts_only_the_env_prefix_control` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_exec_verify.py::test_deny_under_allow_hard_probe_holds_on_a_flags_adapter` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_exec_verify.py::test_version_equality_reads_the_declared_lookup` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_exec_verify.py::test_doctor_line_uses_the_pinned_version_read` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_admitted_with_runner_prefix_pass_disagrees_with_the_declaration` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_refused_runner_env_needs_runner_prefix_pass` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_the_admitted_control_set_is_the_probes_runner_launches_less_the_env_prefix` | no |
| AC-25 | test-case | `tools/adlc/tests/test_exec_verify.py::test_na_allowlist_loaded_on_the_shipped_codex_block_is_unverified` | yes |

Lessons: LESSON-887 (the admitted reading holds only where the runner is not a sandbox exit; the loader refuses it on a sandboxing adapter), LESSON-847 (every runner control is read by its recorded status, never the probe's evidence or model text), LESSON-767 (each control of ADR-14's named set must read pass, and a missing one fails, so a control stays a control), LESSON-782 (the named set is held equal to the probe's runner launches as a property of the tree, not of a diff).

## Technical Notes

- Read the `runner-*` sub-results by status only; do not parse the probe's evidence.
- Keep `Problem` subjects as probe ids so `doctor_line` names them unchanged.
- Each reading has a must-not-fire case above (the benign arms), per REQ-595 BR-4 and LESSON-440.
