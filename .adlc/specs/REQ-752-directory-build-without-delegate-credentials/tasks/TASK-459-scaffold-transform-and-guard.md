---
id: TASK-459
title: "Directory scaffold text at build time, and delegate guard patterns"
status: draft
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

- [ ] The built `scripts/session-start.sh` tells the user nothing about API keys and keeps the config body byte-identical
- [ ] `test_config_scaffold_parity.py` still passes on main
- [ ] Planting `api.moonshot.ai` or a delegate-only file name in any kept file fails the build
- [ ] `partials/delegate-gate.sh` naming `MOONSHOT_API_KEY` with no host passes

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
