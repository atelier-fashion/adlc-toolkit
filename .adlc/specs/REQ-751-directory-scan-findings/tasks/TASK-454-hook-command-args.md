---
id: TASK-454
title: "Declare the SessionStart hook as command and args"
status: complete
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

- [x] `partials/tests/session-start.test.sh` passes in bash, zsh, sh and dash
- [x] `tools/adlc/tests/test_plugin_route.py` passes
- [ ] (pending orchestrator check: a real session start needs a model turn on the operator's account, which the unattended runner does not make) On a fresh plugin install on the current Claude Code release, a new session writes the plugin-root pointer, scaffolds the delegation-off config when none exists, and puts `scripts/adlc` on PATH; the version is recorded
- [x] `tools/lint-skills/check.sh` exits 0 (manifest parity)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `partials/tests/session-start.test.sh` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_plugin_route.py` | yes |

## Technical Notes

Independent of the probes: the docs name no Windows support (README.md:22-23, docs/quickstart.md:22-23). Use a sandbox `HOME` and `claude --plugin-dir` or a local marketplace for the real-install check, as RELEASING.md's plugin e2e does.

## Implementation record

- `hooks/hooks.json`: `"command": "sh", "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"]`.
- `partials/tests/session-start.test.sh` (case_hook_registration): the one pin on the old one-line command becomes two pins, `"command": "sh",` and the `args` array.
- `README.md` ("What the plugin runs and writes"): the hook is `sh` with one argument; the plugin supports macOS and Linux (POSIX `sh`), nothing claims Windows; Claude Code 2.1.316 accepts the form.
- Evidence, offline, Claude Code 2.1.316, sandbox `HOME`: `claude plugin validate .claude-plugin/plugin.json --strict` passes with the array form; the same tree with `args` as a string fails ("Invalid command hook (args: Invalid input: expected array, received string); entry ignored at runtime"), so the schema reads `args` as an array. That is the validator's schema, not a session (LESSON-763): the real-session duties (pointer, delegation-off config, PATH line) on 2.1.316 are pending the orchestrator's check, recorded in `pipeline-state.json` notes and in the `docs/directory-submission.md` validation record.
- Tests: `session-start.test.sh` under bash, zsh, sh and dash; `test_plugin_route.py`, `test_newcomer_docs.py`, `test_manifest_parity.py` (463 passed); lint passes.
