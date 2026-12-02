---
id: TASK-300
title: "The runner's sandbox check reads the home directory, and every fence is held to the launch record"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-01
dependencies: []
---

## Description

Architecture ADR-5 and ADR-6. `fence_run.sandboxed` stops reading the git directory and asks
whether the home directory is writable, failing closed under an exec run. The engine writes a
launch record before every launch, relaunch, resume and close-out launch and removes it at
cleanup; under an exec run the runner reads it, refuses a call from a working copy whose git
pointers moved, refuses a call when a closed list of remote- and program-shaping config keys
changed since the launch, and gives the fence's git calls the recorded `GIT_DIR` and
`GIT_WORK_TREE`.

## Files to Create/Modify

- `tools/adlc/fence_run.py` — `sandboxed(cwd, environ)`: `os.access(home, W_OK)` on the real path of `$HOME`; under `ADLC_EXEC_RUN`, an unusable home answers with the 69 line; the 69 status and words unchanged; `launch_record(environ)` reads `<adlc_home>/adlc/exec/launch/<ADLC_EXEC_RUN_TAG>.json` (regular file, owned by the caller, mode no wider than 0600, tag matching the engine's tag pattern); `held_to_record(cwd, record, environ)` refuses (3) a different admin or common dir and a changed key, naming it; the fence gets no `GIT_DIR` (amended at implementation: it would redirect `git -C <sibling>` in the id re-check partials); the order stays value checks, sandbox check, record check, PR tie, fence
- `tools/adlc/sprint_exec.py` — `_write_launch_record(run, working_copy)` before each launch, relaunch, resume and close-out launch, under the toolbox's pinned git environment: working copy, admin dir, common dir (real paths), branch, and each key of ADR-6's closed list with its effective value and origin; removed on every terminal, abort and cleanup path
- `tools/adlc/exec_adapter.py` — `child_env` already passes `ADLC_EXEC_RUN_TAG`; assert it on Codex and Claude
- `tools/adlc/tests/test_req726_runner.py` — new
- `tools/adlc/tests/test_fence_run.py` — the BUG-287 sandbox tests (around 821–901) move to the home check; the real `sandbox-exec` test denies writes to the home directory instead of the git dir

## Acceptance Criteria

- [ ] With the git directory writable by the calling process, and again with it inside the working copy, a call whose home check reads "inside" exits 69 with the unchanged line and records no forge call; one whose home check reads "outside" runs (AC-10)
- [ ] Under an exec run, a home that is unset, relative or not a directory exits 69; outside an exec run the call goes on (benign path); on a Claude exec run (home writable) the call runs
- [ ] Under `/usr/bin/sandbox-exec` denying writes to the home directory, a real call exits 69 (darwin only, skipped elsewhere)
- [ ] With each of `core.sshCommand`, a credential helper, `url.<base>.insteadOf`, `remote.origin.url`, `remote.origin.pushurl`, `remote.origin.push`, `remote.origin.receivepack`, `remote.origin.uploadpack`, `core.gitProxy`, `protocol.ext.allow` with an `ext::` URL, and `include.path` written into the repository's config after the launch, the push fence and a fetching fence run no planted program, push and fetch nothing, and exit 3 with one `opaque_entry_refused:` line naming the key (AC-12, as amended)
- [ ] A call from a working copy whose `.git` file or admin `commondir` was rewritten to a repository built inside the working copy exits 3 and runs nothing (AC-4, AC-12)
- [ ] With an ssh command set in user config, and again in the repository's config before the launch, the push fence uses it and pushes (BR-17, benign path)
- [ ] A missing, unreadable, symlinked, foreign-owned or group-readable record under an exec run exits 3; no record outside an exec run changes nothing
- [ ] The record is gone after a `merged`, `rejected`, `blocked`, `failed` and aborted run

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `tools/adlc/tests/test_req726_runner.py::test_a_rewritten_pointer_is_refused_before_any_fence_command` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_req726_runner.py::test_the_check_ignores_the_git_directory` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_req726_runner.py::test_an_unusable_home_fails_closed_only_under_exec` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_req726_runner.py::test_the_69_line_is_unchanged` | no |
| BR-16 | test-case | `tools/adlc/tests/test_req726_runner.py::test_a_changed_remote_key_is_refused_by_name` | yes |
| BR-17 | test-case | `tools/adlc/tests/test_req726_runner.py::test_the_operators_own_ssh_command_still_pushes` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_req726_runner.py::test_a_planted_repository_runs_no_sentinel` | no |
| AC-10 | test-case | `tools/adlc/tests/test_req726_runner.py::test_the_check_ignores_the_git_directory` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_req726_runner.py::test_a_changed_remote_key_is_refused_by_name` | yes |

## Technical Notes

- `fence_run.py`: `sandboxed` (545–574), call site (769–772), `git_env` (359–372), `run_branch_refusal` (504–527), `read_pr` (578–606). The runner runs under `python3 -I` and resolves `adlc_home` itself; it may import `adlc_home.py` from its own directory.
- Read the keys with `git config --show-origin -z --get-regexp '<pattern>'` under the pinned environment; compare value and origin file; an origin in the working copy or the temp roots is itself suspicious, but the comparison with the record is the rule.
- `include.path` resolution is git's: compare the effective values, so a key reached through an included file is caught.
- Tests drive real git in a tmp repository with a bare origin (`test_fence_run.py` helpers). Planted programs write a sentinel; assert it is absent.
- The tag pattern and record directory are constants shared by `sprint_exec.py` and `fence_run.py`; put them in one module (`exec_ledger.py` or a new small one) and import both ways.
- Lessons: LESSON-893, LESSON-892, LESSON-845, LESSON-910, LESSON-909 (an empty variable widens a guard).
