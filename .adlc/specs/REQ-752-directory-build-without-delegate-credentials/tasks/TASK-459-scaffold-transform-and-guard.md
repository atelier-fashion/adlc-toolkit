---
id: TASK-459
title: "Directory scaffold text at build time, and delegate guard patterns"
status: complete
parent: REQ-752
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-457]
contracts: [delegate-only-files, delegation-absent-line]
---

## Description

Add the anchored, counted scaffold transform to `build.py` (ADR-3), and append the delegate patterns to `scan_guard.json`: provider hosts, delegate-only file names, and key-env names paired with a remote host in the same file (ADR-4).

## Files to Create/Modify

- `tools/plugin-dist/build.py` — scaffold transform on `scripts/session-start.sh`, exactly one match or BuildError; host-pairing rule for key-env names
- `tools/plugin-dist/scan_guard.json` — delegate entries
- `tools/plugin-dist/tests/test_plugin_dist_build.py` — built hook holds the directory text and still `delegate:` / `  enabled: false`; a changed scaffold on main fails the build
- `tools/plugin-dist/tests/test_scan_guard.py` — each delegate entry fails when planted; key name alone in a host-free file passes; real tree passes

## Acceptance Criteria

- [x] The built `scripts/session-start.sh` tells the user nothing about API keys and keeps the config body byte-identical
- [x] `test_config_scaffold_parity.py` still passes on main
- [x] Planting `api.moonshot.ai` or a delegate-only file name in any kept file fails the build
- [x] `partials/delegate-gate.sh` naming `MOONSHOT_API_KEY` with no host passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_built_scaffold_has_no_key_instructions` | no |
| BR-5 | test-case | `tools/adlc/tests/test_config_scaffold_parity.py` | yes |
| BR-6 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_delegate_entries_catch_planted_text` | no |
| BR-6 | test-case | `tools/plugin-dist/tests/test_scan_guard.py::test_key_name_without_host_passes` | yes |
| BR-7 | test-case | `tools/plugin-dist/tests/test_plugin_dist_build.py::test_built_scaffold_has_no_key_instructions` | yes |

## Technical Notes

`adlc doctor`'s `_config_scaffold` reads the hook text, so a directory install compares against the transformed text; add a check that doctor reports the scaffold unedited on a built tree.

## Implementation Notes

- `build.apply_scaffold` replaces `SCAFFOLD_OLD` with `SCAFFOLD_NEW` in the built `scripts/session-start.sh` only on exactly one match, else `BuildError` (a missing hook is 0 matches). The new text holds the `delegation-absent-line` token, no single quote and no parent step; `delegate:` / `  enabled: false` are untouched. A test runs the built hook in an empty HOME and checks `checks._is_untouched_scaffold` reads what it wrote as the scaffold.
- `scan_guard.json` gains two `F4` literal entries with glob `*`: `api.moonshot.ai` and `platform.moonshot.ai`. The delegate-only file names are guarded by the exclusion closure rather than by guard entries, because the closure has the allowance list that the guard file's schema does not: `closure_problems` now takes `allowed`, `apply_dev_only` takes `also_removed` (the delegate-only paths), and `DELEGATE_CLOSURE_ALLOWED` lists the eleven kept files that may still name one, each with its reason. An allowance never covers an `import _common`. This closes TASK-457 AC-2.
- `key_host_problems` fails a kept file that names a `DELEGATE_KEY_NAMES` entry and a non-loopback `scheme://host` (bounded regex, LESSON-908). The five shipped files that name a key name no host.
- The build also fails by name if a delegate-only file reaches the tree past `EXCLUDE`, and the summary records `delegateOnly`.
- README's `tools/delegate/` link now points at the repository, so the directory build has no dead link to an excluded file (BR-4).
