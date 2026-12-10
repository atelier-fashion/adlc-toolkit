---
id: TASK-356
title: "agy in the shared offline exec suites"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-353]
---

## Description

Run every shared offline exec suite with `antigravity` as a parameter, against the block TASK-353 ships and the fake TASK-352 built (architecture ADR-29, "Testing (stage 3)", end to end offline). Split from TASK-353 so the block, its provenance and its census land and are reviewed on their own. After this task the approval-protocol suite, the surfaces suite, the launch suite and the lints treat `agy` as they treat Codex and Copilot.

## Files to Create/Modify

- `tools/adlc/tests/exec_helpers.py` — `EXEC_ADAPTERS` gains `antigravity`.
- `tools/adlc/tests/test_exec_approve.py` — `antigravity` in `EXEC_PATH_SETUPS` (with `.agents/hooks.json` as its exec path); `test_approval_protocol_per_adapter` runs it through `EXEC_ADAPTERS`.
- `tools/adlc/tests/test_exec_launch.py` — `antigravity` in `UNVERIFYING_READING`; `test_nested_launch_is_refused` and the other `EXEC_ADAPTERS` tests run it; fixes where a test names it as the unstaged harness.
- `tools/adlc/tests/test_exec_surfaces.py` — `test_antigravity_agents_dir_renders_absent_and_repairs` (new).
- `tools/adlc/tests/test_harness_codex.py`, `test_harness_copilot_exec.py`, `test_exec_prompt.py`, `test_fence_run.py`, `test_session_record.py`, `tools/lint-skills/tests/test_exec_lints.py` — `antigravity` where they iterate the exec-capable adapters, and fixes where they name it as unstaged.

## Acceptance Criteria

- [ ] The approval-protocol suite passes with `antigravity`: approve path (launch, `awaiting_approval`, approve, forge-mock merge, `--conversation` resume in the close-out copy, done) and reject path, trust untouched in both (`trust_grant: none`).
- [ ] `.agents/` is rendered absent at launch; a tracked `.agents/hooks.json` is hidden and restored from its launch blob oid; a fake that writes `.agents/hooks.json` mid-run is a `config_surface_violation` at exit; a PR fixture touching `.agents/` refuses `approve`.
- [ ] A nested launch under `agy` is refused; `--allow-unverified` outside the CLI has no effect on an unverified `agy` fixture.
- [ ] `exec-no-bypass` and `exit-class-vocabulary` fire on their fixtures with `agy` in the union, and are clean on the shipped tree.
- [ ] Codex's and Copilot's parameters pass unchanged in every touched file (benign).
- [ ] `pytest` passes for each touched test file, one file per call (shard per directory, never `pytest tools` whole).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_antigravity_agents_dir_renders_absent_and_repairs` | yes |
| AC-18 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_antigravity_agents_dir_renders_absent_and_repairs` | yes |
| BR-17 | test-case | `tools/adlc/tests/test_exec_approve.py::test_exec_path_touched_refuses_approve` | yes |
| AC-20 | test-case | `tools/adlc/tests/test_exec_approve.py::test_exec_path_touched_refuses_approve` | yes |
| BR-18 | test-case | `tools/adlc/tests/test_exec_launch.py::test_nested_launch_is_refused` | yes |
| AC-21 | test-case | `tools/adlc/tests/test_exec_launch.py::test_nested_launch_is_refused` | yes |
| AC-15 | test-case | `tools/adlc/tests/test_exec_launch.py::test_allow_unverified_is_cli_only` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_git_c_deny_is_unsupported_and_writes_no_user_file` | yes |

Evidence (2026-12-09, one file per process on the fake only, no real harness launched): `test_exec_approve.py` 130 passed, `test_exec_launch.py` 140, `test_exec_surfaces.py` 110, `test_exec_prompt.py` 42, `test_harness_copilot_exec.py` 41, `test_harness_codex.py` 97, `test_harness_antigravity_exec.py` 13, `test_exec_docs.py` 27, `test_fence_run.py` 31, `test_session_record.py` 63, `test_req726_line_events.py` 15, `tools/lint-skills/tests/test_exec_lints.py` 106; the other `EXEC_ADAPTERS` suites (`test_bug300`, `301`, `303`, `304`, `307`, `test_req726_runner`, `test_req726_phase5`) pass with `antigravity` as a parameter; `sh tools/lint-skills/check.sh` exits 0, `exec-no-bypass` and `exit-class-vocabulary` scanning `antigravity, claude, codex, copilot`. `agy` prints a new conversation id per launch, so the protocol and close-out tests read the id the fake printed (`Sandbox.sessions`) where they had `session-REQ-901`. Not pinned: a denial `agy` records only in its transcript joins the result after `_line_events` (ADR-24's placement), so it blocks the run and is named in the blocker but is no REQ-726 row line; `test_a_refusal_blocks_the_run_and_the_row_keeps_it` stays on stream-read denials (Copilot's) and the gap is reported, not fixed here.

Lessons acknowledged: LESSON-787 (with `antigravity` in `EXEC_ADAPTERS`, every `adapter_sandbox` and `test_the_sandbox_path_reaches_no_real_harness` assert that `agy` resolves to the fake and no real harness binary is on the sandbox PATH), LESSON-779 (the `.agents/` put-back first spelled `rm -r`, which `agy`'s deny tier stops; the scripted session takes `rm` and `rmdir`, spellings that wrap no deny, and nothing in the tier is relaxed).

## Technical Notes

- `test_deny_unsupported_preflight` (existing, `test_exec_launch.py`) is engine-wide and takes no harness parameter, so AC-16's row cites `agy`'s own `deny_unsupported` case, TASK-353's `test_antigravity_git_c_deny_is_unsupported_and_writes_no_user_file`, and the engine-wide test stands unchanged beside it (the Phase-5 finding F22). `test_unspellable_engine_deny_is_deny_unsupported` likewise stands unchanged.
- The fake's resume log line is a placeholder until TASK-354's run; when the orchestrator replaces it, this suite is rerun (LESSON-869, TASK-354 stop rules).
- Judge any failure on a committed tree in a throwaway worktree before acting (LESSON-947).
