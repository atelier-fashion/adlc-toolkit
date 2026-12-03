---
id: TASK-317
title: "REQ-657's record check takes a default-allow pass at the exec scope only"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: []
repo: adlc-toolkit
---

## Description

Architecture ADR-8: `probe_record_problem(..., scope=None)`; `restore_ok` passes its scope;
`harness_doctor.deny_under_allow_status` passes `"user"`; `fidelity` unchanged.

## Files to Create/Modify

- `tools/adlc/harness_render.py` — `probe_record_problem` scope argument, `restore_ok`
- `tools/adlc/harness_doctor.py` — `deny_under_allow_status` passes `scope="user"`
- `tools/adlc/tests/test_harness_render_basis.py` — new: AC-18

## Acceptance Criteria

- [ ] AC-18: fixture adapter with `deny_under_allow.prefix: {result: pass, source: probe}` and a result file whose `deny-under-allow` is `pass`: with `basis: default-allow`, `restore_ok` is true at `exec` and false at `user`, `project`, `printed`; a render at those scopes omits the shared-base allow; `harness_doctor.deny_under_allow_status` reports `unverified` with the reason. With `basis: allow-necessary`, and with no `basis` key, every scope reads as before.
- [ ] Existing record-check, doctor and fidelity tests pass unchanged; neither file gains a harness name.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-18 | test-case | `tools/adlc/tests/test_harness_render_basis.py::test_default_allow_pass_is_exec_only` | yes |
| AC-18 | test-case | `tools/adlc/tests/test_harness_render_basis.py::test_default_allow_pass_is_exec_only` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_harness_render_basis.py::test_no_basis_reads_as_before` | yes |

## Technical Notes

- Reuse the fixture shapes of `test_harness_framework.py::test_fake_prefix_git_c_shared_base`
  and `test_exec_adapter.py` (around line 1333) for the adapter and result file.
- The reason string is a module constant so the test and the README can cite it.
