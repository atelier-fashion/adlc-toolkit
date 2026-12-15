---
id: TASK-391
title: "test_baseline.py: baseline cache, diff and the full-suite gate"
status: complete
parent: REQ-743
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-390]
---

## Description

Add the baseline cache (architecture "Baseline cache"), the `diff` verb (targeted by
default, `--full` for every suite) and the `gate` verb with its `testsGate` state
record, to `tools/adlc/test_baseline.py`.

## Files to Create/Modify

- `tools/adlc/test_baseline.py` — `tool_sha()`, cache path under `adlc_home.adlc_home()/cache/test-baselines/`, coverage-keyed entries, build in a detached worktree at the base SHA, locked merge with atomic replace, `diff` (exit 0/1/3/2), `gate` (dirty-tree refusal, `testsGate.attempts`, exit 0/1/3/2), engine-inside-root refusal
- `tools/adlc/tests/test_test_baseline_diff.py` — new: fixture repo cases for AC-1, AC-2, AC-3, AC-5, AC-6, AC-8, BR-8's fallback, BR-9, BR-11 and the merge under a concurrent writer

## Acceptance Criteria

- [ ] Fixture: 2 tests failing at base, 1 new failing test on the branch; `diff` prints exactly one `NEW` line and exits 1
- [ ] A second `diff` at the same base reads the cache (no worktree is built); a new merge-base builds once
- [ ] A branch commit that changes the engine copy in the tree or writes a file at the cache path does not change the baseline file used (the key comes from the running engine and the base SHA)
- [ ] A second targeted run with a different selection builds only the uncovered selectors; a test failing at base in it is `still`, not `NEW`
- [ ] An unbuildable base prints `UNJUDGED` lines and exits 3
- [ ] A suite that ran zero tests is `vacuous` and exits 1
- [ ] A failing `command` suite is `NEW` even when it failed at base
- [ ] `gate` returns 1, 1, then 3 on three failing attempts; 3 at once on `unjudged`; 0 on pass; 2 on a dirty tree
- [ ] Two writers merging different coverage into one key leave both selectors covered

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_branch_edits_do_not_change_baseline` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_one_new_failure_against_two_preexisting` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_zero_test_suite_fails` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_gate_refuses_dirty_tree` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_cache_reuse_and_one_rebuild_on_new_base` | no |
| BR-8 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_command_suite_failure_is_always_new` | no |
| BR-9 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_unbuildable_base_is_unjudged` | no |
| BR-9 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_one_new_failure_against_two_preexisting` (a buildable base is never unjudged) | yes |
| BR-10 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_second_selection_builds_only_uncovered` | no |
| BR-11 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_gate_counts_attempts` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_one_new_failure_against_two_preexisting` | no |
| AC-2 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_cache_reuse_and_one_rebuild_on_new_base` | no |
| AC-3 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_branch_edits_do_not_change_baseline` | no |
| AC-5 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_second_selection_builds_only_uncovered` | no |
| AC-6 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_unbuildable_base_is_unjudged` | no |
| AC-8 | test-case | `tools/adlc/tests/test_test_baseline_diff.py::test_zero_test_suite_fails` | no |

## Technical Notes

- Tests set `ADLC_HOME` to `tmp_path` and use a real `git` in a fixture repo with a
  bare `origin`; nothing reaches the network (LESSON-846).
- The detached build worktree lives in a `tempfile.mkdtemp()` directory and is removed
  with `git worktree remove --force` plus `git worktree prune` in a `finally`.
- Lock: `os.mkdir(<file>.lock)`; stale after 1800 s by mtime; give up after 120 s and
  write nothing (the next run builds again).
- `gate` writes the state file with a temp file and `os.replace`; it only appends to
  `testsGate.attempts` and never touches other keys.
