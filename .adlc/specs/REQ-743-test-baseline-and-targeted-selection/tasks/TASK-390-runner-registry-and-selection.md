---
id: TASK-390
title: "test_baseline.py: runner registry, suite discovery, TestMap and targeted selection"
status: complete
parent: REQ-743
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Create `tools/adlc/test_baseline.py` with the parts that need no baseline: the runner
registry (architecture "Runner registry"), the output parsers that turn each runner's
output into test IDs and a ran count, suite discovery, config read at the base commit,
the base SHA (merge-base), the TestMap naming rules and the `select` verb. Register
`adlc tests` in `tools/adlc/adlc.py`.

## Files to Create/Modify

- `tools/adlc/test_baseline.py` — new: `RUNNERS` registry with run and parse per runner (`pytest`, `run-sh`, `node-test`, `lint-skills`, `command`); `discover_suites(root)`; `read_base_config(root, base_sha)` via `git show` and `harness_yaml.loads`; `merge_base(root, ref)` with full-ref validation; `select(root, base_sha, changed, suites, config)`; `changed_paths(root, base_sha)` (committed and working-tree changes, deletions flagged); CLI `select`
- `tools/adlc/adlc.py` — register the `tests` subcommand (lazy import)
- `tools/adlc/tests/test_test_baseline_select.py` — new: parser cases for every runner on recorded output, discovery on a fixture tree, the naming rules, the unmapped and deleted-path rules, config read at base and not from the branch

## Acceptance Criteria

- [ ] Each runner's parser turns recorded output into the IDs and ran count the architecture's table gives; `command` yields the suite name as its one ID
- [ ] Discovery on this repo finds `tools/adlc`, `tools/delegate`, `tools/dataset`, `tools/launch`, `tools/lint-skills`, `workflows`, `space`, `partials` and `lint-skills`
- [ ] A changed `tools/x/foo.py` selects `tools/x/tests/test_foo.py` and `test_foo_*.py`; a changed helper in `tests/` selects the whole suite; a changed path no rule covers selects every suite whole
- [ ] A deleted module whose test file is also deleted selects no file of its own and never produces an empty selection for a suite a changed path maps to
- [ ] `tests.map` and `tests.suites` are read from `.adlc/config.yml` at the base SHA; a branch edit of the config does not change the selection
- [ ] `--base` must be a full `refs/remotes/...` or `refs/heads/...` ref; anything else exits 2

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/adlc/tests/test_test_baseline_select.py::test_unmapped_path_selects_every_suite` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_test_baseline_select.py::test_parsers_on_recorded_output` | no |
| AC-4 | test-case | `tools/adlc/tests/test_test_baseline_select.py::test_unmapped_path_selects_every_suite` | no |
| AC-7 | test-case | `tools/adlc/tests/test_test_baseline_select.py::test_deleted_module_and_test_select_nothing_empty` | yes |
| BR-1 | test-case | `tools/adlc/tests/test_test_baseline_select.py::test_config_is_read_at_base_not_branch` | yes |

## Technical Notes

- Stdlib only plus sibling `harness_yaml.py` and `adlc_home.py`; put the module's own
  directory on `sys.path` like `regression_check.py`.
- pytest is run as `python3 -m pytest -q -rA -p no:cacheprovider <selectors>` from the
  repo root; parse summary lines `PASSED|FAILED|ERROR <nodeid>` (strip ` - message`).
  Exit 5 means nothing collected.
- node-test: `node --test --test-reporter=tap <files>`; parse `ok N - name` /
  `not ok N - name` at the file's top level; prefix the file.
- run-sh: `PASS: <check>` / `FAIL: <check>` per harness and shell.
- lint-skills: `python3 tools/lint-skills/check.py --root <root>`; findings
  `file:line: check: message` → `check:file`; ran = the `scanned N SKILL.md file(s)`
  count from stderr.
- Treat `-` and `_` in a stem as one when matching test file names.
- No test here may assert a file is unchanged against `origin/main` (LESSON-782).
