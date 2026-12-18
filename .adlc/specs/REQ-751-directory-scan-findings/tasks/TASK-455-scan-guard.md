---
id: TASK-455
title: "Add the scan guard to the plugin build"
status: draft
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-451, TASK-452, TASK-453]
contracts: [scan-guard-patterns, findings-record, dev-only-markers]
---

## Description

Add `tools/plugin-dist/scan_guard.json` with one entry per text TASK-451–453 cleared, and a check in `build()` that fails a build whose kept files match any entry (ADR-3, BR-9).

## Files to Create/Modify

- `tools/plugin-dist/scan_guard.json` — new: `[{finding, path_glob, kind, pattern, reason}]`, built from `findings.md`
- `tools/plugin-dist/build.py` — load and validate the file (closed keys, `kind` in literal/regex, path_glob charset), check kept text files after stripping and before `check_tree`, BuildError naming finding, file and line
- `tools/plugin-dist/tests/test_scan_guard.py` — new: per entry, a planted old text fails and the cleaned tree passes; regex entries timed at two line lengths; malformed file refused

## Acceptance Criteria

- [ ] Each recorded pattern has a test that fails on the old text and passes on the new
- [ ] `build.py --check` passes on the real tree (benign path)
- [ ] A regex entry's check time grows no worse than linearly between two line lengths (LESSON-908)
- [ ] A guard file with an unknown key or kind is refused

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_each_pattern_catches_old_text` | no |
| BR-9 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_real_tree_passes` | yes |
| AC-3 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_real_tree_passes` | yes |

## Technical Notes

Prefer literal entries. `tools/plugin-dist/` is excluded from the build, so the patterns never ship. REQ-752 TASK-459 appends its delegate entries to the same file.
