---
id: TASK-368
title: "innovate_gate.py: the gate manifest and JUnit contract, the gate check on the gate commit, and the mechanical gate on each entry"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Build `tools/delegate/innovate_gate.py`, the only toolkit code that runs a test or benchmark
command (architecture ADR-1, ADR-6, and "Components: `tools/delegate/innovate_gate.py`"). It
reads `gate-manifest.json` at the gate commit and parses JUnit XML. It decides BR-10 with
`gate-check` and BR-13 and BR-14 with `entry-check`, and writes `innovate.gate` and
`innovate.entries[<stance>]` in the shape the architecture's "State" section fixes. It does
not import `innovate.py`: TASK-371 holds the two modules' shared shape equal with a test.

Covers BR-10, BR-13, BR-14 and BR-23 (no rerun on an unchanged head), and AC-3, AC-4, AC-5
(the elimination), AC-21, AC-22 (the attempt limit), AC-24 and AC-25.

## Files to Create/Modify

- `tools/delegate/innovate_gate.py` — new:
  - `MANIFEST_KEYS` (including `existingWhy`, the reason required when `existing` is null), `load_manifest(worktree, commit, spec_dir)`, which reads with `git
    cat-file` at the commit;
  - `parse_junit(path)`, which returns `{id: status, …}` plus failure messages and types,
    and refuses DOCTYPE, ENTITY and oversize input;
  - `run_suite(command, cwd, timeout)`;
  - `changed_paths(worktree, a, b)` and `benchmark_value(stdout)`;
  - the subcommands `gate-check --state S` and `entry-check --state S --stance N`;
  - the `_sibling` loader for `run_outcome`.
- `tools/delegate/tests/test_innovate_gate.py` — new. It builds temporary git repos with a
  gate commit, an entry branch and a fixture state, and covers every arm below.
- `tools/delegate/tests/fixtures/innovate/fake_runner.py` — new. A runner-agnostic fixture
  command that writes a JUnit file from a scenario JSON: per id, a status, a failure type or
  message, and a per-invocation sequence for the flake case. It lets every arm be tested
  without pytest's timing.
- `tools/delegate/tests/fixtures/innovate/pytest-junit/` — new: recorded pytest JUnit
  samples (a collection error, an assertion failure, an exception from the call, a skip, a
  pass), so the classification is pinned against pytest's real output.

## Acceptance Criteria

- [ ] `gate-check` refuses a suite whose JUnit holds an `<error>` (an import or collection
  failure), a suite that writes no JUnit, and a suite in which any non-guard acceptance test
  passes. It names each offending id (AC-3).
- [ ] `gate-check` refuses a non-guard failure whose type or message is an exception other
  than an assertion (`ModuleNotFoundError: …`, `TypeError: …`). It accepts `assert …` and
  `AssertionError…` (benign). A guard test may pass (benign).
- [ ] `gate-check` also refuses:
  - collected ids that differ from the declared ids in either direction;
  - a duplicate id;
  - a skipped test;
  - a diff `base..HEAD` that touches a file outside the manifest, `paths` and `stubs`;
  - `paths` overlapping `stubs`;
  - a listed file missing at `HEAD`;
  - a `HEAD` not descended from `gate.base`;
  - manifest benchmarks that differ from the brief's (`shlex.split` of each command).
- [ ] On a pass, `gate-check` records `commit`, `paths` (with the manifest), `stubs`,
  `testCount`, `manifestSha` and `baseline`, and appends a passing attempt. A rerun on the
  same commit with a recorded pass reprints and runs nothing.
- [ ] Every attempt is appended with its reasons. The third refusal in a round prints the
  halt line, and a fourth attempt in the same round exits 2 and runs nothing (AC-22).
- [ ] AC-21 fixture, with real pytest: the fixed interface is a new Python function, the gate
  commit carries its stub, and every acceptance test fails an assertion. `gate-check` passes.
  An entry that replaces the stub's body and passes every test survives, and is not
  `gate-files-changed`.
- [ ] `entry-check` eliminates an entry whose diff against the gate commit touches a gate path
  (a test file, a benchmark harness, or the manifest) with `gate-files-changed`, even when
  every test passes (AC-4). A rename away from a gate path counts as a change.
- [ ] `entry-check` eliminates with `acceptance-failed`:
  - a failing gate test (AC-5);
  - a gate test skipped, deselected or not collected by the entry's own configuration, such
    as a `conftest.py` that skips or a `pytest.ini` that deselects (AC-24);
  - an `<error>`;
  - no JUnit.
- [ ] The existing suite: a test that already failed on the gate commit eliminates nothing.
  A test that fails once and passes when the command runs again eliminates nothing. A test
  that passed at baseline and fails twice eliminates with `existing-tests-failed` (AC-25).
- [ ] A benchmark that exits non-zero, times out, or prints no number on its last line
  eliminates with `benchmark-failed`. A completed benchmark's value is recorded and
  eliminates nothing by itself.
- [ ] `entry-check` on an entry whose `gateHead` equals its `head` reprints the recorded result
  and runs no command (BR-23).
- [ ] No command runs with a shell. Every JUnit path is under a fresh temporary directory
  outside every worktree. The manifest is never read from a worktree's file.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_gate_refuses_import_error_suite` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_gate_refuses_passing_acceptance_test` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_gate_attempt_limit_per_round` | yes |
| BR-13 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_entry_touching_gate_path_is_eliminated` | yes |
| BR-14 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_deselected_gate_test_is_acceptance_failed` | yes |
| BR-14 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_existing_suite_baseline_and_rerun` | yes |
| BR-14 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_benchmark_failure_and_value` | yes |
| BR-23 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_entry_check_unchanged_head_runs_nothing` | no |
| AC-3 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_gate_refuses_import_error_suite` | yes |
| AC-4 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_entry_touching_gate_path_is_eliminated` | yes |
| AC-5 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_failing_gate_test_is_acceptance_failed` | yes |
| AC-21 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_python_stub_fixture_end_to_end` | yes |
| AC-22 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_gate_attempt_limit_per_round` | yes |
| AC-24 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_deselected_gate_test_is_acceptance_failed` | yes |
| AC-25 | test-case | `tools/delegate/tests/test_innovate_gate.py::test_existing_suite_baseline_and_rerun` | yes |

## Technical Notes

- **JUnit.** Parse with `xml.etree.ElementTree` after refusing input over 16 MiB or holding
  `<!DOCTYPE` or `<!ENTITY`. Read `<testcase>` anywhere in the tree.
  - The id is `classname + "::" + name`, or `name` when the classname is empty.
  - The child element decides the status: `failure`, `error`, `skipped`, or none.
  - For a failure, match `assertionPattern` (default `^(assert\b|AssertionError\b)`)
    against the `type` attribute when present, else against `message`.
- **pytest's shapes,** pinned by the recorded samples:
  - a collection error is `<testcase classname="" name="<module>"><error message="collection
    failure">`;
  - a rewritten assert's message starts `assert`;
  - a `ModuleNotFoundError` raised in the test body is a `<failure>` whose message starts
    `ModuleNotFoundError:`.

  Check the samples against the installed pytest before pinning them.
- **Commands.** `subprocess.run(argv, cwd=worktree, shell=False, timeout=…,
  capture_output=True)`. The one `{junit}` element is replaced by the temporary path.
  `timeoutSeconds` defaults to 1800 and is capped at 7200. A `TimeoutExpired` is a failed
  run.
- **The gate paths** are the manifest's `paths` plus the manifest itself. Stubs are never
  gate paths (BR-10, BR-13). The diff is `git diff --name-only --no-renames <gate.commit>
  <head>`.
- **Benchmark direction** is not used here. It is recorded in the brief and read by the
  comparator and the report.
- **The reason order** within one entry: `gate-files-changed`, `acceptance-failed`,
  `existing-tests-failed`, `benchmark-failed`. Stop at the first, so an entry that touched
  the gate runs no command (LESSON-718: the gate does not run what changed it).
- **Concurrency.** `entry-check` is run for one entry at a time (the skill runs them in
  sequence). Writes go through `run_outcome._update`.
- **The loader comment** names eight by-path loaders, as `innovate.py`'s does.
- **The AC-21 test** runs `python3 -m pytest` in the temporary repo with `-p
  no:cacheprovider`, so no cache lands in the worktree.
