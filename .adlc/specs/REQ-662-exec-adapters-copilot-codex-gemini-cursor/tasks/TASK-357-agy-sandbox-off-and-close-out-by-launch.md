---
id: TASK-357
title: "agy: the sandbox key in the engine's settings, the close-out by launch, and the run's block corrections"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-353, TASK-356]
---

## Description

Implement architecture ADR-32 in the engine, the adapter and the offline suites: the `settings_values` key (`agy`'s `enableTerminalSandbox: false` written into the engine's `--settings` document), the `close_out: launch` key (on `agy` the close-out is a fresh launch in the close-out copy), the working copy's `GEMINI.md` as a config surface, the resume's CLI-log line in `id_lines`, and `agy`'s own `~/.gemini` state paths in the AC-5 constant. The amendment "what the recorded real `agy` run changed" (2026-12-09) holds the findings and the operator's decisions.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py`: loads and validates `settings_values` and `close_out` per ADR-32.
- `tools/adlc/exec_adapter.py`: `settings_document` writes `settings_values` first, then the tiers. A `close_out` property defaults to `resume`.
- `tools/adlc/sprint_exec.py`, `close_out()` and the halt's `resumable`, under `close_out: launch`:
  - no session id and no resume template are needed;
  - the argv comes from the launch template, with the same write roots and state-file carry;
  - the transcript and session version are read as a launch's;
  - a close-out launch that prints no session id fails the close-out at exit;
  - `run.doc["resume"]` is `ok`.
- `harness/antigravity.yml`:
  - `settings_values: {enableTerminalSandbox: false}`;
  - `close_out: launch`;
  - `GEMINI.md` added to `config_surfaces` as `absent`;
  - `session_record.id_lines` gains `Print mode: resuming conversation {session_id}`;
  - the comment provenance cites the recorded run;
  - the `exec-fence-census.json` is regenerated only if `fence_census --check` asks.
- `tools/adlc/tests/fake_harness/exec_harness.py`:
  - `RESUME_LOG_LINE` becomes the measured line;
  - on the `antigravity` profile, a command runs only when the settings document sets `enableTerminalSandbox: false`. Otherwise a command naming a path outside the working copy, or `git` in a linked worktree, fails `operation not permitted` (exit 127, or 128 for git). This holds the engine to the key.
- `tools/adlc/tests/fixtures/` log-lines fixtures that hold the resume line.
- `tools/adlc/README.md`: the exec adapter contract table gains `settings_values` and `close_out` rows (`test_exec_docs` requires every schema key).
- Tests:
  - `tools/adlc/tests/test_exec_adapter.py`: loader cases.
  - `tools/adlc/tests/test_exec_approve.py`: `agy`'s approval protocol, close-out by launch.
  - `tools/adlc/tests/test_harness_antigravity_exec.py`:
    - the settings document and the GEMINI.md surface on the shipped block;
    - `GEMINI_SESSION_DIRS` becomes exactly `("antigravity-cli/brain/", "antigravity-cli/log/", "antigravity-cli/cache/", "antigravity-cli/conversations/", "antigravity-cli/conversation_summaries.db", "antigravity-cli/jetbox_summaries_proto.pb", "antigravity-cli/cli.log")`. TASK-358 sets the live script's `SESSION_DIRS` to the same tuple, and a test asserts the two are equal.
  - `tools/adlc/tests/test_session_record.py`: the resume line.

## Acceptance Criteria

- [x] The loader accepts `settings_values` only under `allow_render: settings`, with scalar values. It refuses a key that is `permissions` (a `settings_keys` first segment) or `hooks`, and a key not listed in the adapter's `bypass_config_keys` for its user settings file. Each refusal names the key.
- [x] `settings_document` on the shipped `agy` block is `{"enableTerminalSandbox": false, "permissions": {"allow": [...], "deny": [...]}}`. Codex's and Copilot's documents and renders are unchanged.
- [x] `close_out` accepts `resume` and `launch` only, and defaults to `resume`. Every adapter but `agy` behaves byte-for-byte as before.
- [x] On `agy` the approval protocol, run on the fake, follows this path:
  - launch, `awaiting_approval`, approve, the forge-mock merge;
  - the close-out is a launch: its argv is the launch template, with no `--conversation`;
  - its process directory is the close-out copy, and its commit lands on `chore/<REQ>-close-out`;
  - its transcript and version are read as a launch's;
  - then done.
  A close-out launch that prints no conversation id fails the close-out, and the merge stands.
- [x] On the fake, an `agy` launch whose settings document lacks `enableTerminalSandbox: false` cannot run the fence runner or commit in its linked worktree. The shipped block's launch can.
- [x] `GEMINI.md` in the working copy is rendered absent at launch and restored as `.agents/` is. A session writing it mid-run is a `config_surface_violation`.
- [x] `session_record` reads a resume's log by `Print mode: resuming conversation <id>`. The fake writes that line, and the log-lines fixtures hold it.
- [x] The doctor still reads `verified` for 1.5.27 on the committed probe result.
- [x] `pytest` passes, one file per process, for every touched test file plus test_exec_launch, test_exec_surfaces, test_req726_line_events, test_harness_copilot_exec, test_harness_codex, test_exec_docs, test_doctor and `tools/lint-skills/tests/test_exec_lints.py`. `tools/lint-skills/check.sh` exits 0.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_values_are_a_pin_never_a_rule` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_gemini_md_renders_absent` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_values_are_a_pin_never_a_rule` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_run_writes_nothing_under_gemini_home` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_refuses_while_the_user_settings_file_exists` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_bypass_config_files_is_a_list_of_user_files` | no |

Evidence (2026-12-09, one file per process on the exec fake only, no real harness launched, on the tree after TASK-358's `9f43bd1`): `test_exec_adapter.py` 389 passed, `test_exec_approve.py` 132, `test_harness_antigravity_exec.py` 21, `test_session_record.py` 64, `test_exec_fake.py` 25, `test_exec_surfaces.py` 110, `test_exec_launch.py` 140, `test_req726_line_events.py` 16, `test_harness_copilot_exec.py` 41, `test_harness_codex.py` 97, `test_exec_docs.py` 27, `test_doctor.py` 18, `tools/lint-skills/tests/test_exec_lints.py` 106; the other suites that put `antigravity` through the engine pass too (`test_bug300` 10, `301` 11, `303` 6, `304` 9, `305` 5, `307` 14, `309` 8, `test_req726_runner` 26, `test_req726_phase5` 36, `test_exec_prompt` 42, `test_exec_reach` 39, `test_fence_run` 31, `test_req738_session_version` 33, `test_denial_record` 34, `test_harness_antigravity` 60, `test_harness_adapters` 87). `sh tools/lint-skills/check.sh` exits 0 and `fence_census.py --check` exits 0, so the census is not regenerated. The doctor reads `verified` for 1.5.27 (`test_doctor_prints_exec_verified_for_antigravity`). No Claude, Codex or Copilot test changed: `test_exec_approve`'s two protocol tests gained a branch taken only where `close_out` is `launch`. Also covered: `test_harness_antigravity_exec.py::test_antigravity_sandbox_key_lets_the_runner_and_commit_run` (the sandbox key, on the engine's own document), `test_exec_approve.py::test_a_close_out_launch_that_names_no_conversation_fails_it` (no conversation id, and a refused turn quoting the harness), `test_session_record.py::test_a_resume_log_is_bound_by_its_print_mode_line`, and `test_exec_fake.py::test_antigravity_profile_confines_commands_unless_the_settings_turn_the_sandbox_off`. Outside the listed files: `test_exec_surfaces.py`'s `.agents/` test reads the block's surfaces, now two, and `test_exec_fake.py`'s `AGY_SESSION_RECORD` mirrors the shipped `id_lines`. The only log-lines capture, `fixtures/exec-output/antigravity-exec-cli.1.5.27.log`, is the launch's log and the live script's to replace, so the resume line is held in `test_session_record.py`'s declaration and `agy_resume_lines` fixture, and in the fake's `RESUME_LOG_LINE`.

Lessons acknowledged: LESSON-887 (the engine renders only the one key that must leave the sandbox, and the loader admits a `settings_values` key only where the user-level bypass scan refuses it, so the session pin is never a widening), LESSON-777 (the fake decides sandboxed or not from the document the launch's argv names, the key the run reads, and the test drops the line from the block, not from the fake), LESSON-779 (the sandbox test runs the engine's real launch and close-out argv and settings document, not a hand-built one), LESSON-847 (the confined runner call and the refused commit are read from the session transcript's tool records, exit 127 and 128, never inferred from the run's ending).

Follow-up after the second recorded run (2026-12-09, ADR-32's "Correction after the second run", "Refuse while the user settings file exists" and "More declared state"): `agy` ignored `enableTerminalSandbox` in `--settings`, and a probe launch showed `toolPermission: always-proceed` turns the sandbox off. The block's `settings_values` is now `{toolPermission: always-proceed}`, and `toolPermission` joins the user settings file's `bypass_config_keys`. A new optional exec key, `bypass_config_files`, lists user files whose presence alone refuses the pre-flight, a launch, the answer relaunch and a close-out at the bypass scan, naming the path: a link counts, a dangling one included, and the file's own bypass keys are not read. `agy` lists `$HOME/.gemini/antigravity-cli/settings.json`; no other adapter declares the key. The fake's `agy` profile confines commands unless the document sets `toolPermission` to `always-proceed`. `implicit/` and `presence/` join `GEMINI_SESSION_DIRS` and the live script's `SESSION_DIRS`. The live script's `settings-merge` row launches past the scan's hit on the file itself and reads `measured` on a rewrite of `permissions` alone. Evidence (one file per process on the exec fake only, no real harness launched): `test_exec_adapter.py` 390 passed, `test_exec_approve.py` 132, `test_harness_antigravity_exec.py` 22, `test_exec_fake.py` 25, `test_exec_surfaces.py` 110, `test_exec_launch.py` 140, `test_exec_prompt.py` 43, `test_harness_copilot_exec.py` 41, `test_harness_codex.py` 97, `test_exec_docs.py` 27, `test_doctor.py` 18, `tools/lint-skills/tests/test_exec_lints.py` 106; also `test_bug300` 10, `301` 11, `303` 6, `304` 9, `305` 5, `307` 14, `309` 8, `test_req726_runner` 26, `test_req726_phase5` 36, `test_req726_line_events` 16, `test_req726_render` 23, `test_exec_reach` 39, `test_fence_run` 31, `test_req738_session_version` 33, `test_denial_record` 34, `test_session_record` 64, `test_harness_antigravity` 60, `test_harness_adapters` 87, `test_toml_differential` 2 (254 skipped). `sh tools/lint-skills/check.sh` and `fence_census.py --check` exit 0. Lessons acknowledged in the commit trailer: LESSON-887, LESSON-777, LESSON-779, LESSON-847.

## Technical Notes

- The `settings_values` rule against `bypass_config_keys` is what keeps the key a pin: the engine may set at session scope only a key that the scan refuses at user scope.
- The close-out by launch reuses `_argv(run, "close-out.json", resume=None, ...)`. Check that every `resume=True` / `resume=sid` path in `close_out()` has a launch arm, and that the `answer` relaunch, which is already a launch, is untouched.
- Judge any failure on a committed tree in a throwaway worktree before acting (LESSON-947).
