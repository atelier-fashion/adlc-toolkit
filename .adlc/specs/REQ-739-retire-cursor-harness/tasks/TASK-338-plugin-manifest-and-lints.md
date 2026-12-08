---
id: TASK-338
title: "Plugin manifest and lints: remove .cursor-plugin, two-entry manifest-parity, harness-loss table without Cursor"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-335]
repo: adlc-toolkit
---

## Description

Remove `.cursor-plugin/`. `MANIFEST_REGISTRY` becomes claude and copilot. The
`harness-loss-table` lint stops holding a Cursor section, and the README's two Cursor
sections (`#### Cursor (pinned plugin)` and `### Cursor` with its `harness-loss: cursor`
block) go in the same commit so the lint stays green. `RELEASING.md` loses its Cursor
manifest step.

## Files to Create/Modify

- `.cursor-plugin/plugin.json` — delete
- `tools/lint-skills/check.py` — drop the cursor `ManifestEntry` and its comment; `LOSS_TABLE_HARNESSES` and `LOSS_EXTRA_ROWS` without cursor; keep `.cursor` in `OTHER_HARNESS_HOMES` (ADR-5)
- `tools/lint-skills/README.md` — drop the manifest row
- `tools/lint-skills/tests/test_manifest_parity.py`, `test_plugin_manifest.py`, `test_harness_loss_table.py`, `test_exec_lints.py`, `test_harness_lints.py`, `test_toolkit_path.py` — drop Cursor; rewrite shared rules onto copilot
- `tools/lint-skills/tests/fixtures/exec-lints/placeholder-only/harness/cursor.yml`, `tools/lint-skills/tests/fixtures/plugin-manifest/ok/.cursor-plugin/plugin.json` — delete
- `README.md` — delete the two Cursor sections; fix the manifest links that point at `.cursor-plugin/`
- `RELEASING.md` — drop the Cursor manifest step
- `tools/adlc/tests/test_install_home.py`, `tools/adlc/tests/e2e/plugin-sandbox.sh` — drop `.cursor-plugin`
- `tools/launch/README.md`, `tools/launch/tests/test_installed_surface.py` — drop `.cursor-plugin`

## Acceptance Criteria

- [x] `sh tools/lint-skills/check.sh` passes with `.claude-plugin/` and `.github/plugin/` only
- [x] No lint test constructs a Cursor manifest; a stray `.cursor-plugin/` in a tree draws no Cursor check
- [x] Lint, launch and install tests pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-5 | structural-check | `tools/lint-skills`: manifest-parity, harness-loss-table | no |
| BR-5 | test-case | `tools/lint-skills/tests/test_manifest_parity.py` | yes |
| AC-7 | test-case | `tools/lint-skills/tests/test_manifest_parity.py` stray-cursor-dir case | yes |

## Technical Notes

`scanned == 3` assertions become 2, `== 2` become 1. Shared remediation and path-key
cases move to the copilot manifest.
