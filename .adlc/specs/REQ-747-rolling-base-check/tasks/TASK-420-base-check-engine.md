---
id: TASK-420
title: "base_check.py: fetch, trial merge, overlap, classification, resolution check and the baseChecks record"
status: complete
parent: REQ-747
created: 2026-12-16
updated: 2026-12-16
dependencies: []
repo: adlc-toolkit
tier: 0
---

## Description

The stdlib engine every base check runs (architecture.md "tools/adlc/base_check.py"):
the verbs `check`, `resolved`, `abort` and `footprint`, their exit codes, and the
`baseChecks` / `conflictsResolved` writes to the state file.

## Files to Create/Modify

- `tools/adlc/base_check.py` — new: the four verbs, the atomic state write
- `tools/adlc/tests/test_base_check.py` — new: git fixtures (a bare origin, a clone, a branch) for every case below

## Acceptance Criteria

- [ ] A base commit that touches a REQ file, landed after the branch was cut: `check` merges it, prints `base-check: merged-base`, records `action: merged-base` with the overlap path
- [ ] A base commit that touches no REQ file: `check` merges nothing, records `action: none`
- [ ] A conflict with merged work: `check` exits 1 with `CONFLICT` lines and a merge in progress; `resolved` after a clean commit records `conflictsResolved` and `merged-base`; `resolved` with a marker left exits 1 and records nothing
- [ ] A conflict on a path in `--ahead-path`: exit 4, `blocked`, `reason: in-flight`, no merge in progress
- [ ] A conflict at `--phase 7`: exit 4, `blocked`, `reason: phase-7-conflict`, no merge in progress
- [ ] An unfetchable base, a dirty tree: exit 3, `setup-error`; `--no-fetch` records `fetched: false`
- [ ] `footprint` lists a base commit after the spec's `created` date that touches a REQ path, prints the no-commit line otherwise, and exits 0 in both cases and on a bad spec
- [ ] `python3 -m pytest tools/adlc/tests/test_base_check.py` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_base_check.py::test_check_fetches_then_trial_merges` | no |
| BR-2 | test-case | `tools/adlc/tests/test_base_check.py::test_overlap_merges_base` | no |
| BR-2 | test-case | `tools/adlc/tests/test_base_check.py::test_no_overlap_records_none` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_base_check.py::test_conflict_resolved_records_both` | no |
| BR-4 | test-case | `tools/adlc/tests/test_base_check.py::test_resolved_refuses_markers` | no |
| BR-4 | test-case | `tools/adlc/tests/test_base_check.py::test_conflict_resolved_records_both` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_base_check.py::test_in_flight_conflict_blocks` | no |
| BR-5 | test-case | `tools/adlc/tests/test_base_check.py::test_conflict_off_footprint_is_merged_work` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_base_check.py::test_phase7_conflict_blocks` | no |
| BR-8 | test-case | `tools/adlc/tests/test_base_check.py::test_setup_errors_never_conflict` | no |
| BR-9 | test-case | `tools/adlc/tests/test_base_check.py::test_footprint_lists_and_never_fails` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_base_check.py::test_entry_shape_written_by_engine` | no |
| BR-11 | test-case | `tools/adlc/tests/test_base_check.py::test_no_fetch_records_fetched_false` | no |
| AC-1 | test-case | `tools/adlc/tests/test_base_check.py::test_overlap_merges_base` | no |
| AC-2 | test-case | `tools/adlc/tests/test_base_check.py::test_no_overlap_records_none` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_base_check.py::test_conflict_resolved_records_both` | no |
| AC-4 | test-case | `tools/adlc/tests/test_base_check.py::test_in_flight_conflict_blocks` | no |
| AC-5 | test-case | `tools/adlc/tests/test_base_check.py::test_footprint_lists_and_never_fails` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_base_check.py::test_phase7_conflict_blocks` | no |

## Technical Notes

- Mirror `test_baseline.py`'s shape: `argparse`, a `main(argv)` returning the exit code,
  `_git()` helper with `subprocess.run([...], capture_output=True, text=True)`.
- The trial merge runs `sh -c '. "$1"; adlc_trial_merge "$2" "$3"' sh <partial> <wt> <ref>`,
  the partial resolved as `<engine dir>/../../partials/trial-merge.sh`.
- The fetch is `git -C WT fetch origin +refs/heads/IB:refs/remotes/origin/IB`, so a
  single-branch clone works too.
- Marker scan: `git show HEAD:<file>` lines starting with `<<<<<<< `, `=======` (whole
  line) or `>>>>>>> `.
- Fixture tests set `GIT_AUTHOR_*`/`GIT_COMMITTER_*` and `-c commit.gpgsign=false`.
