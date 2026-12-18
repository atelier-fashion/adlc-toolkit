---
id: TASK-454
title: "Declare the SessionStart hook as command and args"
status: draft
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: []
contracts: []
---

## Description

Change `hooks/hooks.json` to `"command": "sh", "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"]` (ADR-5) and prove on a real install that the hook still does its three duties.

## Files to Create/Modify

- `hooks/hooks.json` — command + args form
- `partials/tests/session-start.test.sh` — update the pin at lines 651-653 to the new form
- `README.md` — state the supported platforms (macOS and Linux, POSIX sh) beside the plugin install, with the Claude Code version the hook was verified on

## Acceptance Criteria

- [ ] `partials/tests/session-start.test.sh` passes in bash, zsh, sh and dash
- [ ] `tools/adlc/tests/test_plugin_route.py` passes
- [ ] On a fresh plugin install on the current Claude Code release, a new session writes the plugin-root pointer, scaffolds the delegation-off config when none exists, and puts `scripts/adlc` on PATH; the version is recorded
- [ ] `tools/lint-skills/check.sh` exits 0 (manifest parity)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `partials/tests/session-start.test.sh` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_plugin_route.py` | yes |

## Technical Notes

Independent of the probes: the docs name no Windows support (README.md:22-23, docs/quickstart.md:22-23). Use a sandbox `HOME` and `claude --plugin-dir` or a local marketplace for the real-install check, as RELEASING.md's plugin e2e does.
