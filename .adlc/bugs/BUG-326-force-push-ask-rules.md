---
id: BUG-326
title: "Claude's rendered asks miss common force-push spellings: `git push -f origin main` runs unasked"
status: resolved
severity: high
created: 2026-12-11
updated: 2026-12-11
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml"]
concerns: ["security", "permissions"]
tags: [permissions, force-push, ask-tier, claude-adapter, harness-render, follow-up-6.0.1]
introduced_by: [REQ-657]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

On a clean plugin install (Mac mini, test repo `brettluelling/adlc-e2e-plugin-20261211`), `/adlc:init`'s render notes reported `git.push.force` as `residual:exact-deny`. The rendered `.claude/settings.json` asks for `Bash(git push --force)` and `Bash(git push -f)` in their exact spelling only, and for `git push --force main` and `git push --force origin main` as prefixes. Every other force spelling falls to the routine allow `Bash(git push:*)`, so `git push -f origin main`, `git push origin main --force`, `git push --force origin <branch>`, `git push origin +<branch>` and `git push --force-with-lease origin main` run with no prompt. The README, the docs and the 6.0 announcement say force-pushing always reaches a person.

Reproduced headless on claude 2.1.345: all five ran under 6.0.0's rules (`.adlc/research/harness-probes/bug-326-force-push-asks.md`, column "old").

## Expected Behavior

On Claude Code every common force spelling asks: `--force` or `-f` anywhere after `git push`, a `+refspec`, and `--force-with-lease` against `main`. `git push --force-with-lease origin <feature-branch>`, the pipeline's own rebase push, stays routine, and so does a plain push.

## Root Cause

Prior lessons consulted:
- LESSON-938 — Measure both sides of a permission grant before shipping it: that it admits what you want, and what else it opens (score 9)
- LESSON-935 — A measured env-prefix fail voids every prefix-pass restore: guard the shape with a rule, not a list of protected commands (score 9)
- LESSON-887 — On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval: render only what has to leave (score 9)
- LESSON-769 — A project default carried into a user-level render widens to every project: re-ask what each key means at the scope it lands in (score 9)
- LESSON-847 — A probe reads `refused` only with proof the command was submitted, taken from the harness's tool-record fields and never from model text (score 8)

LESSON-938 and LESSON-847 shaped the probe: it measures both sides (rows E and G must still run) and reads a refusal from `permission_denials` and the bare remote's ref, never from the model's reply. LESSON-769 is why the new asks render at `project` scope only.

`templates/permissions.yml` is the shared source for four harnesses. Codex, Copilot and Antigravity match literal tokens, so a deny there cannot carry a glob (LESSON-757). The template therefore spells the force-push deny as exact tokens (`match: exact`), and REQ-657 grandfathered the gap under Rule A, recording it in `harness/claude.yml` as `accepted_fidelity: git.push.force: residual:exact-deny`. Claude can express more than the shared template: a `*` inside an exact-form `Bash(...)` rule is a glob over any characters, spaces included, and an ask beats the broader allow (BUG-269 measured this; `exec_matcher.Rule` models it). Nothing let an adapter add deny spellings its own format can express, so Claude rendered only the lowest common denominator.

Not a cause: `match: exact` itself. Dropping it would render `Bash(git push --force:*)`, which still misses `git push origin main --force` and `+refspec`.

## Resolution

- `harness/claude.yml` gains `project_deny`: twelve glob asks for the force spellings the template misses, rendered at `project` scope in the exact form. Its `residual:exact-deny` acceptance for `git.push.force` is removed: the render no longer reports one.
- `tools/adlc/harness_adapter.py` accepts the new top-level key and refuses it on a format with no exact form, so a literal-token harness cannot be handed a glob it would widen or ignore.
- `tools/adlc/harness_render.py` renders `project_deny` after the template's denies, and the residual check counts a rendered exact or glob deny that catches the spelling as closing the residual (`glob_matches`).
- Goldens and this repo's `.claude/settings.json` are re-rendered.
- Codex, Copilot and Antigravity are unchanged; their force-push residual stays declared.

## Files Changed

- `harness/claude.yml`
- `tools/adlc/harness_adapter.py`
- `tools/adlc/harness_render.py`
- `harness/claude/rendered/settings.json`
- `.claude/settings.json`
- `tools/adlc/tests/test_bug326_force_push_asks.py`
- `tools/adlc/tests/e2e/claude-force-push-probe.sh`
- `.adlc/research/harness-probes/bug-326-force-push-asks.md`

## Deployment

- PR: #430, merged as 48c3446 (2026-12-11).
- The toolkit has no deploy targets; the fix ships to plugin users in the next release (6.0.1). Until then the marketplace serves it from `main` only to a fresh install, because the plugin cache is keyed by version.
- Re-tested on the Mac mini plugin route (current main reinstalled): `/adlc:init` rendered `.claude/settings.json` with all 16 `git push` asks.

## Regression Test

Regression tests: off for this project. The new test failed on `57aaf02` and passes with the fix.

## Lessons

- LESSON-954
