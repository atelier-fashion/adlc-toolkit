---
id: TASK-457
title: "Exclude the delegate-only files from the plugin build"
status: draft
parent: REQ-752
created: 2026-12-18
updated: 2026-12-18
dependencies: []
contracts: [delegate-only-files]
---

## Description

Add one anchored `EXCLUDE` entry per delegate-only file (ADR-1) and let the closure check from REQ-751 TASK-452 prove nothing kept refers to them.

## Files to Create/Modify

- `tools/plugin-dist/build.py` — EXCLUDE entries for `tools/delegate/{adlc-read,adlc-write,_common.py,extract-chat,README.md,install.sh,requirements.txt,claude-md-routing.txt,claude-md-routing.txt.sha256,delegate-launchctl-setenv.sh.in,com.adlc-toolkit.delegate-setenv.plist.in}`
- `tools/plugin-dist/tests/test_plugin_dist_build.py` — pin both lists: delegate-only absent, ships class present (skill-flag.sh, emit-telemetry.sh, check-*.sh, emit-run-outcome.sh, run_outcome.py, cross_family.py, model_family.py, arbiter.py, spec_attack.py, innovate.py, innovate_gate.py, _machine_config.py)

## Acceptance Criteria

- [ ] A real-tree build has none of the delegate-only files and all of the ships class
- [ ] The closure check passes on the real tree after TASK-458's main changes, and fails if a kept file is made to import `_common`

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_delegate_only_files_excluded` | no |
| BR-6 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_delegate_only_files_excluded` | no |
| AC-1 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_ships_class_kept` | yes |

## Technical Notes

Runs after REQ-751 (Sequencing). The closure check will at first report `checks.py`, `exec_safety.py`, `harness_render.py`, `home_layout.py` and `fence_census.py` naming excluded files; TASK-458 makes those references conditional or allowed with a reason. Any allowance is an explicit list in build.py with a reason per entry.
