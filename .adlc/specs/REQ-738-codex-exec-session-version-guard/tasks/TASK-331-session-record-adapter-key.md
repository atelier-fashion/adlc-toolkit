---
id: TASK-331
title: "The exec.session_record adapter key"
status: complete
parent: REQ-738
created: 2026-12-06
updated: 2026-12-06
dependencies: []
repo: adlc-toolkit
---

## Description

The loader accepts an optional `exec.session_record` block and refuses a malformed one by key; `ExecAdapter` exposes it; `harness/codex.yml` declares it.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py` — `_EXEC_KEYS` gains the key; `_exec_session_record` validator
- `tools/adlc/exec_adapter.py` — `ExecAdapter.session_record`
- `harness/codex.yml` — the declaration with the measurement comment
- `tools/adlc/tests/test_session_record.py` — loader cases

## Acceptance Criteria

- [ ] Each malformed form of BR-1 is refused with the key named
- [ ] `harness/codex.yml` loads and is the only adapter that declares the key

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_session_record.py::test_the_loader_refuses_a_malformed_block` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_session_record.py::test_only_codex_declares_a_session_record` | yes |

## Technical Notes

Model on `_exec_sandbox_write`. `root` accepts `$HOME/` only, not `$ADLC_HOME/`.
