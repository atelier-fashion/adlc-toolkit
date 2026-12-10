---
id: BUG-321
title: "On the plugin route, a command that sources a partial without the ToolkitRoot line reads ~/.claude/skills"
status: resolved
severity: medium
created: 2026-12-10
updated: 2026-12-10
component: "adlc/plugin"
domain: "adlc"
stack: ["sh"]
concerns: ["correctness", "portability"]
tags: [plugin-route, session-start, claude-env-file, toolkit-root, partials, forge, read-guard, release-gate]
introduced_by: [REQ-669]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

Every skill fence opens with the ToolkitRoot line, which sets `ADLC_TOOLKIT_ROOT` before it sources a partial. When the model writes its own command and sources a partial without that line, the partial's fallback is `${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}`. On the plugin route that directory does not hold the toolkit. The fallback ignores `CLAUDE_PLUGIN_ROOT` even when the command set it, and it ignores the plugin-root pointer.

The 6.0.0 release gate `tools/adlc/tests/e2e/plugin-sandbox.sh` found it. In the `lite_req_end_to_end_with_read_guard` case, the lite `/adlc:proceed` run's Step 0 command exported `CLAUDE_PLUGIN_ROOT`, then ran `. .adlc/partials/forge.sh` and `adlc_forge_pr_create`. `forge.sh` ran `python3 ~/.claude/skills/tools/adlc/forge_config.py`, which the sandbox's mode-000 guard refused, so `guard_transcripts` FAILed.

## Reproduction Steps

1. A plugin-route session, with no symlink install.
2. A Bash command that sources `.adlc/partials/forge.sh` without the ToolkitRoot line, then calls any forge function.

## Expected Behavior

The partial finds the plugin's `tools/adlc/forge_config.py`.

## Actual Behavior

It runs `~/.claude/skills/tools/adlc/forge_config.py`: a missing file, or under the e2e guard, a refused read.

## Environment

- Platform: macOS, Claude Code 2.1.316, plugin `adlc@adlc-toolkit` 5.4.0 from `main` at `d70a235`

## Root Cause

Prior lessons consulted: not run (the bug was diagnosed from the gate's transcript).

Eleven partials fall back to `${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}`. That is right on the symlink route and wrong on the plugin route. The contract is that the caller's fence sets `ADLC_TOOLKIT_ROOT` first. A command the model writes itself does not always honour it, and on the plugin route nothing else in the session names the toolkit. The plugin's SessionStart hook (`scripts/session-start.sh`) already writes one line to `CLAUDE_ENV_FILE`, which Claude Code sources before every Bash command, but that line set only `PATH`.

## Resolution

The hook's line now also sets `ADLC_TOOLKIT_ROOT` to the plugin root when it is unset: `export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-<root>}" PATH="$PATH:<root>/scripts" # adlc-plugin-path`. Every Bash command of a plugin session then names the plugin as ToolkitRoot, so a partial sourced without the line falls back to the plugin, not `~/.claude/skills`. The value is per session and is never machine-global, unlike the pointer (LESSON-718). A ToolkitRoot already set is kept, and the skills' own ToolkitRoot line still sets it as before.

## Regression Test

Regression tests are off for this project. A failing-first case was still written: `partials/tests/session-start.test.sh`, `case_env_file_toolkit_root_bug321`. Without the fix it fails with `unset ToolkitRoot becomes the plugin root (expected '<sandbox>/plugins/cache/adlc-toolkit/adlc/5.4.0', got '')`. With the fix it passes under bash, zsh, sh and dash.

## Files Changed

- `scripts/session-start.sh`: the `CLAUDE_ENV_FILE` line also sets `ADLC_TOOLKIT_ROOT` when unset
- `partials/tests/session-start.test.sh`: the expected line, and the BUG-321 cases
- `README.md`: the hook's PATH line as written now

## Deployment

Merged in #426 as `9cd8273`. Confirmed live by the 6.0.0 `plugin-sandbox.sh` run of 2026-12-10: `guard_transcripts` PASSed in both cases, with no read refused under the guard. It ships in 6.0.0.
