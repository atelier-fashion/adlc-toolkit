---
id: TASK-452
title: "Clear the credential look-alikes and keep dev-only material out of the build"
status: complete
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

- [ ] A probe build shows no F4 finding on the seven REQ-751 files, or each remaining one has an appeal note drafted for TASK-456 — the probe is pending orchestrator portal check; appeal notes for each finding that may remain are in `docs/directory-submission.md` (TASK-456)
- [x] No test that pins `mock.forge` changes: main keeps the mock; only the build loses it
- [x] `build.py --check` fails on a planted dangling reference and on an unbalanced marker, and passes on the real tree
- [x] All forge, exec and checks suites pass on main

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_f4_file_classified` | no |
| BR-5 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_closure_fails_on_dangling_reference` | no |
| BR-5 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_real_tree_closure_passes` | yes |
| AC-2 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_real_tree_closure_passes` | yes |

## Technical Notes

The closure check should match a removed path's repo-relative form and, for Python, `import <mod>` / `_sibling("<file>")` / `spec_from_file_location` path loads by basename. Stripped shell blocks must leave the file valid: run `sh -n` on each stripped `.sh` in the built tree as part of `check_tree`. Keep `build.py` stdlib-only. REQ-752 TASK-457 reuses the closure check for the delegate exclusions.

## Implementation record

- `tools/plugin-dist/build.py`: `DEV_ONLY_FILES` (`tools/adlc/forge_mock.py`), excluded by `excluded()`; a stale entry fails the build. `strip_dev_only` removes each marked block (`# >>> adlc-dev-only` / `# <<< adlc-dev-only`; in Markdown the same text in an HTML comment, `<!-- >>> adlc-dev-only -->`), and refuses a nested, unclosed, unopened or misspelt marker. `closure_problems` fails the build when a kept file names a removed file's repo-relative path, a kept Python file imports or loads one (`import`, `from ... import`, any non-docstring string literal ending in its basename: `_sibling`, `spec_from_file_location`), or a shell function or Python top-level name defined only in a stripped block is still named. `check_tree` runs `sh -n` (`bash -n` under a bash shebang), `ast.parse` or `json.loads` on each stripped file. The summary records `devOnly: {excluded, stripped}`.
- `partials/forge.sh`: the mock backend (`_adlc_forge_mock`, `_adlc_forge_mock_new`, `_adlc_forge_mock_py`, all `mock.forge` URLs) is a dev-only block. A stand-in `_adlc_forge_mock` before it is what the build keeps: `ADLC_FORGE_MOCK=1` there fails with `feature-unsupported` instead of reaching the real forge. On main the later definition wins, so the mock is unchanged.
- `partials/forge.md`: the "Mock backend (BR-10)" section and the stateful-mock and `pr_checks`-on-the-mock paragraphs are dev-only (Markdown markers).
- `tools/adlc/fence_census.py`: the `$adlc_mkp_py` executable entry is dev-only (its forge.sh caller is stripped too). Census goldens unchanged.
- F4 `README.md:988`: `TOOLKIT="$(git rev-parse --show-toplevel)"` instead of `$PWD` (works from any directory of the clone). Line 5's link is kept.
- F4 `partials/lesson-check.md:207`: "pass —" reworded ("are allowed, while"). 196 and 285 kept.
- F4 `tools/adlc/checks.py`: the forge-provider probe passes the working directory as `$1` (`os.getcwd()`) instead of reading `$PWD`. The PAT docstring is kept.
- F4 `tools/adlc/exec_safety.py`: `PR_URL` is assembled from `_PR_HOST`; the compiled pattern is byte-identical (pinned by `test_req751_pr_url_pattern_is_unchanged_by_its_assembly`). The `BASE_ENV` copy (786) is kept.
- F4 `tools/adlc/forge_mock.py`: excluded from the build. User-run paths checked: `sprint_exec` and `harness_probe` only set `ADLC_FORGE_MOCK=1` (the stand-in refuses), `exec_safety.install_files` includes only files that exist, and `fence_census` reaches the helper only through the stripped forge.sh block.
- F4 `.claude-plugin/plugin.json` (`init`, `analyze`): not located by TASK-450; appeal note.
- Tests: `test_plugin_dist_build.py` gains the stripper, marker, closure and stripped-syntax tests plus `test_real_tree_closure_passes`; forge, checks, doctor, exec-safety, forge-mock, exec-reach, fence-run, exec-gates, harness-probe and fence-census suites (527 passed); `forge.test.sh` under bash, zsh, sh and dash; census `--check`; lint.
