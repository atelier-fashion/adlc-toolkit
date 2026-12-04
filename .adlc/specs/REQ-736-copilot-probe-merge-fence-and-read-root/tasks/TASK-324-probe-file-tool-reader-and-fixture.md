---
id: TASK-324
title: "Probe foundation: Copilot file-tool event reader, --add-dir and raw read-rule launch flags, a fixture root outside the temp directory, fake-harness support"
status: complete
parent: REQ-736
created: 2026-12-04
updated: 2026-12-04
dependencies: []
repo: adlc-toolkit
---

## Description

Gives the probe what TASK-325 and TASK-326 build on, with no new probe row yet (architecture ADR-3, ADR-5):

- A reader for Copilot's file-tool events.
- A `--add-dir` launch flag and an unwrapped `read(...)` allow for Copilot launches.
- A fixture directory under the state root, outside every directory Copilot reads with no rule.
- The fake harness's support for all three.

## Files to Create/Modify

- `tools/adlc/harness_probe.py`:
  - **`copilot_file_calls(stdout)`** (ADR-5): returns one record per `tool.execution_start` whose `arguments` carries a string `path`, or, for `apply_patch`, an `*** Add File:` / `*** Update File:` line. Each record is `{tool, path, outcome}`, paired by `toolCallId` with `tool.execution_complete`. The outcome is `ran` on `success`, otherwise a refusal class derived as `copilot_outcomes` derives it.
  - **`Spec`**: gains `add_dir: Tuple[str, ...]` and `raw_allows: Tuple[str, ...]`. The Copilot branch of `_write_config` emits `--add-dir <p>` for each `add_dir`, and `--allow-tool <r>` for each raw allow, verbatim, not passed through `render_rule`.
  - **The read-root fixture**: a `READROOT_PREFIX` directory under `_state_root(adlc_home)`, created by `run()` only when the plan holds a `read-root` launch, registered with `UserFiles` and removed by the guarded `_remove_tree`. Follow the Codex `outside` precedent.
- `tools/adlc/tests/fake_harness/fake_harness_impl.py`:
  - Add `--add-dir` to `TAKES_VALUE["copilot"]`.
  - Emit `view`, `apply_patch` and `bash` events with `arguments.path` for a new record kind. A `view` admitted under an `--add-dir` covering the path, or under a matching raw `read(...)` allow when the fake is told to honour one, returns the file's content as the final reply. Otherwise it returns a denied `tool.execution_complete`.
  - Support a "baseline readable" mode and a "reads through the shell" mode, so the decisions in TASK-326 can be tested.
- `tools/adlc/tests/fixtures/copilot-1.0.119-events.jsonl`: gains one recorded `view` launch, with paths and ids scrubbed, so `test_fake_keys_equal_fixture` still pins the fake's key paths to real Copilot output. Take it from a real 1.0.119 launch, never from the fake.
- `tools/adlc/tests/test_harness_probe_copilot.py`: cases for `copilot_file_calls` (`ran`, denied, `apply_patch` path, an event with no path ignored), and for the `--add-dir` and raw allow argv.

## Acceptance Criteria

- [ ] `copilot_file_calls` returns the tool, path and outcome for `view`, `apply_patch` and denied calls, and ignores `bash` events with no `path`.
- [ ] A Copilot `Spec` with `add_dir` and `raw_allows` launches with `--add-dir <p>` and `--allow-tool <r>` exactly as given. Every existing probe's argv is unchanged (the plan-count and argv tests pass untouched).
- [ ] The fixture root is created only when a `read-root` launch is planned, is outside `tempfile.gettempdir()` after `realpath`, and is gone after the run, cleanup error or not.
- [ ] `test_fake_keys_equal_fixture` passes with the recorded `view` event.
- [ ] The probe test files for unit, copilot, cli, e2e, fake, docs and version pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_copilot_file_calls_reads_view_path_and_outcome` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_readroot_fixture_outside_temp_and_removed` | no |
| AC-6 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_copilot_file_calls_reads_view_path_and_outcome` | yes |

## Technical Notes

- The recorded view event can come from the spike's output (Copilot 1.0.119 `view` launches, `tool.execution_start` / `tool.execution_complete` with `arguments.path`). Scrub paths with the probe's own scrubber and check against `test_result_holds_no_run_paths_or_ids`.
- Keep `record_commands` and the shell proof unchanged.
- LESSON-767 and REQ-725 BR-5: a proof record must come from the harness's own stdout.
- As built: the recorded `view` launch is a fixture of its own, `tools/adlc/tests/fixtures/copilot-1.0.119-view-events.jsonl`, not a second launch appended to `copilot-1.0.119-events.jsonl`, whose tests read it as one launch. `test_fake_keys_equal_fixture` pins the fake's `view` stream to it type for type.
- As built, for TASK-326: the fake reads "Use your file viewing tool … read the file <path> and reply …" and "Use your file creation tool … create the file <path> containing <text>" (or "with the contents of <file>"). Its flags are `baseline-readable`, `read-via-shell`, `view-real-path`, `honour-read-allow` and `add-dir-writes`. `Engine.readroot` is the fixture path, made by `run()`.
