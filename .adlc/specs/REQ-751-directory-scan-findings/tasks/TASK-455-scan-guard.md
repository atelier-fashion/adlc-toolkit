---
id: TASK-455
title: "Add the scan guard to the plugin build"
status: complete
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

- [x] Each recorded pattern has a test that fails on the old text and passes on the new
- [x] `build.py --check` passes on the real tree (benign path)
- [x] A regex entry's check time grows no worse than linearly between two line lengths (LESSON-908)
- [x] A guard file with an unknown key or kind is refused

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_each_pattern_catches_old_text` | no |
| BR-9 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_real_tree_passes` | yes |
| AC-3 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_real_tree_passes` | yes |

## Technical Notes

Prefer literal entries. `tools/plugin-dist/` is excluded from the build, so the patterns never ship. REQ-752 TASK-459 appends its delegate entries to the same file.

## Implementation record

- `tools/plugin-dist/scan_guard.json`: 15 entries, one per text TASK-451 to TASK-454 cleared (F1 x6, F2, F3, F4 x5, F5, F7). Every entry but F2 is a literal; F2 is the bounded regex `^\$repos_prs$` (a heredoc line that is one bare variable). Each `path_glob` is the concrete file `findings.md` located it in.
- `tools/plugin-dist/build.py`: `load_scan_guard` refuses a file it cannot read, an empty list, a duplicate key, any key set but `finding, path_glob, kind, pattern, reason`, a kind outside `literal`/`regex`, a finding that is not `F<number>`, a `path_glob` with a parent step, a leading `/` or a character outside `[A-Za-z0-9._/*?-]` (LESSON-008), and a regex with an unbounded repeat (`*`, `+`, `{n,}`) or one that does not compile. `apply_scan_guard` runs after the dev-only strip and the shrink (the bytes that ship) and before `check_tree`, and fails with `<finding> <file>:<line>`. The summary records `scanGuard` (entries checked).
- `tools/plugin-dist/tests/test_scan_guard.py`: `test_each_pattern_catches_old_text` (planted old text fails with finding, file and line; the file without it passes), a per-entry check that the pattern matched the file at f01b68c1 and no longer matches it on main (forge.sh: only after the strip), `test_real_tree_passes`, the regex timed at two line lengths, malformed files refused, and bounded shapes admitted.
