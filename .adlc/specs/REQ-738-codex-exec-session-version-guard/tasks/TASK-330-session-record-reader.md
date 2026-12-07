---
id: TASK-330
title: "The session-record reader"
status: complete
parent: REQ-738
created: 2026-12-06
updated: 2026-12-06
dependencies: []
repo: adlc-toolkit
---

## Description

A standard-library module that finds a launch's session record by its session id, binds it to the launch (REQ-725 BR-6's rules) and compares the version its first line names with the version the gate checked.

## Files to Create/Modify

- `tools/adlc/session_record.py` — new: `check`, `locate`, `read_first`, `candidates`, constants `SESSION_RECORD_READ_CAP`, `SESSION_RECORD_WAIT_S`, `RESULTS`
- `tools/adlc/tests/test_session_record.py` — new: reader cases

## Acceptance Criteria

- [ ] A matching record reads `match`; a different version reads `version-moved`; every BR-3/BR-6 condition reads `version-unconfirmed` with its reason
- [ ] A record that appears during the wait is read; a garbage second line does not matter
- [ ] The record files are byte-identical after every case

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_session_record.py::test_unbound_records_are_unconfirmed` | no |
| BR-6 | test-case | `tools/adlc/tests/test_session_record.py::test_unbound_records_are_unconfirmed` | no |
| BR-7 | test-case | `tools/adlc/tests/test_session_record.py::test_a_matching_record_is_a_match` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_session_record.py::test_a_late_record_is_read` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_session_record.py::test_unbound_records_are_unconfirmed` | no |

## Technical Notes

Inject `clock` and `sleep` so the wait is tested without a real delay. Open with `O_NOFOLLOW`; check `lstat` first. Write `~`-relative paths only.
