---
id: TASK-334
title: "Docs for the session-version guard"
status: complete
parent: REQ-738
created: 2026-12-06
updated: 2026-12-06
dependencies: [TASK-332]
repo: adlc-toolkit
---

## Description

README Codex sections, tools/adlc/README.md (the exec contract key and the guard), REQ-655 dogfood finding 1, CHANGELOG.

## Files to Create/Modify

- `README.md` — Codex section and Codex under `/sprint --exec`
- `tools/adlc/README.md` — `session_record` in the exec adapter contract, and the guard
- `.adlc/specs/REQ-655-codex-harness-adapter/dogfood.md` — finding 1: the guard is built
- `CHANGELOG.md` — entry

## Acceptance Criteria

- [ ] `test_exec_docs.py` passes (the contract section names every exec key)
- [ ] Each BR-12 item is stated

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-12 | test-case | `tools/adlc/tests/test_exec_docs.py::test_adapter_contract_names_every_schema_2_key` | no |
| AC-9 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_the_docs_name_the_guard` | no |

## Technical Notes

No home paths spelled out. Say a resume's own version is not recorded.
