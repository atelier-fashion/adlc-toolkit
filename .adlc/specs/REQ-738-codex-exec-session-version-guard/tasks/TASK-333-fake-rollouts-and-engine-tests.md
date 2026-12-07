---
id: TASK-333
title: "The fake writes rollouts; engine tests"
status: complete
parent: REQ-738
created: 2026-12-06
updated: 2026-12-06
dependencies: [TASK-332]
repo: adlc-toolkit
---

## Description

The jsonl fake writes a codex-cli 0.166.0-shaped rollout for each new session and appends on a resume, scripted per REQ; engine tests cover the guard end to end; a fixture holds the record's keys.

## Files to Create/Modify

- `tools/adlc/tests/fake_harness/exec_harness.py` — rollout writer, `rollout` scenario keys
- `tools/adlc/tests/fixtures/exec-output/codex-exec-rollout.0.166.0.session-meta.derived.jsonl` — new fixture
- `tools/adlc/tests/fixtures/exec-output/README.md` — the fixture's row
- `tools/adlc/tests/exec_helpers.py` — a Codex-shaped adapter that declares the record, if needed
- `tools/adlc/tests/test_req738_session_version.py` — new engine tests

## Acceptance Criteria

- [ ] Every existing engine test on the shipped `codex` block passes with the fake's rollouts
- [ ] The fake's first-record keys are a subset of the fixture's, and the fixture holds no home path

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_the_fakes_record_keys_are_the_fixtures` | no |
| AC-7 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_the_fakes_record_keys_are_the_fixtures` | no |
| AC-1 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_a_matching_run_reaches_the_gate_and_merges` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_req738_session_version.py::test_an_unread_version_fails_the_run` | no |
| AC-8 | test-case | `tools/adlc/tests/test_exec_launch.py`, `test_exec_approve.py`, `test_exec_adapter.py` | yes |

## Technical Notes

The fake reuses `session-<REQ>` across launches, so it keeps one rollout per id (removes an older one for the same id in that directory). A resume appends one non-`session_meta` line unless the close-out spec says not to.
