---
id: TASK-452
title: "Clear the credential look-alikes and keep dev-only material out of the build"
status: draft
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-450]
contracts: [findings-record, dev-only-markers]
---

## Description

Clear each F4 finding per its classification in `findings.md`. Reword prose on main where that clears it. For the `mock.forge` test host, mark dev-only blocks on main and strip them in the build, or exclude whole dev-only files, and make the build prove nothing kept refers to anything removed (ADR-2 remedy 3, BR-5).

## Files to Create/Modify

- `tools/plugin-dist/build.py` — dev-only block stripper (`# >>> adlc-dev-only` / `# <<< adlc-dev-only`, balanced or BuildError); record excluded members and stripped blocks; closure check that fails when a kept file names an excluded path or imports/loads a removed module
- `tools/plugin-dist/tests/test_plugin_dist_build.py` — tests for the stripper, unbalanced markers, the closure check (fails on a dangling reference, passes on the real tree), and the new exclusions
- `partials/forge.sh` — mark the ADLC_FORGE_MOCK branch dev-only, if `findings.md` locates F4 there
- `tools/adlc/sprint_exec.py` — mark `MOCK_HOST` and its users dev-only, if located
- `tools/adlc/forge_mock.py` — exclude from the build if no user-run path needs it (verify sprint_exec, harness_probe, fence_census, exec_safety)
- `README.md` — F4: located prose only
- `partials/lesson-check.md` — F4: located prose only
- `tools/adlc/checks.py` — F4: located text only; `test_checks.py` pins on PAT wording stay or change with it
- `tools/adlc/exec_safety.py` — F4: located text only
- `.claude-plugin/plugin.json` — F4 cross-surface: only if `findings.md` locates it in manifest text; `test_manifest_parity.py` must pass
- `init/SKILL.md` — F4 cross-surface: located text only
- `analyze/SKILL.md` — F4 cross-surface: located text only; regenerate the fence-census golden if a fence changes

## Acceptance Criteria

- [ ] A probe build shows no F4 finding on the seven REQ-751 files, or each remaining one has an appeal note drafted for TASK-456
- [ ] No test that pins `mock.forge` changes: main keeps the mock; only the build loses it
- [ ] `build.py --check` fails on a planted dangling reference and on an unbalanced marker, and passes on the real tree
- [ ] All forge, exec and checks suites pass on main

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_f4_file_classified` | no |
| BR-5 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_closure_fails_on_dangling_reference` | no |
| BR-5 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_real_tree_closure_passes` | yes |
| AC-2 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_real_tree_closure_passes` | yes |

## Technical Notes

The closure check should match a removed path's repo-relative form and, for Python, `import <mod>` / `_sibling("<file>")` / `spec_from_file_location` path loads by basename. Stripped shell blocks must leave the file valid: run `sh -n` on each stripped `.sh` in the built tree as part of `check_tree`. Keep `build.py` stdlib-only. REQ-752 TASK-457 reuses the closure check for the delegate exclusions.
