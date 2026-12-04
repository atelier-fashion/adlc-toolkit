---
id: BUG-313
title: "On Copilot, the pipeline's own merge reaches `gh pr merge` through the forge adapter, where the line's deny cannot see it"
status: open
severity: medium
created: 2026-12-04
updated: 2026-12-04
component: "harness/copilot"
domain: "harness"
stack: ["markdown", "python", "yaml"]
concerns: ["security", "correctness"]
tags: [copilot, harness, deny-tier, gh-pr-merge, forge-adapter, wrapper, one-way-move, dogfood, permissions]
introduced_by: [REQ-656, REQ-520]
attribution: derived
---

## Description

REQ-656 makes the Copilot launch line's `--deny-tool 'shell(gh pr merge:*)'` a hard deny. Its requirement table says the operator then runs a deny-tier command, the `/wrapup` merge included, from their own shell.

The skills never type `gh pr merge`. Since REQ-520 every merge goes through the forge adapter: `. partials/forge.sh; adlc_forge_pr_merge <url> --squash --delete-branch`. The adapter runs `gh pr merge` inside a shell function. Copilot matches its rules against the command text it is shown, so the deny never sees the merge.

This was seen in the REQ-656 Copilot dogfood, 2026-12-03, on Copilot CLI 1.0.120, session `cb5c7fba-94f1-45a6-a9d1-6f535fcd21d5`:
- `/proceed` Phase 8 merged atelier-fashion#1701 through `adlc_forge_pr_merge` at 14:08:15Z.
- The `/wrapup` close-out merged #1702 the same way at 14:22:54Z.
- Both prompted only because the line withholds `fence.partial-source`. The operator approved both at Copilot's prompt.

Evidence: `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md`, record "Copilot CLI, 2026-12-03", Finding A and the One-way moves table.

The same session shows that Copilot can match a deny inside a compound command. At 13:29:36Z it refused `… ; rm -f "$tmp"` under `shell(rm -f:*)` with no prompt. So the deny is not blind to the inner parts of a command. It is blind to what a shell function does.

## Reproduction Steps

1. In a test-bed repo, launch Copilot CLI with the line `adlc harness render --harness copilot` prints. It carries `--deny-tool 'shell(gh pr merge:*)'`.
2. Run `/proceed` on a lite REQ through to Phase 8, or run `/wrapup` on a merged REQ's close-out.
3. The merge fence (`proceed/phases-6-8-ship.md` line 195, `wrapup/SKILL.md` step 9, `bugfix/SKILL.md` line 214) runs `adlc_forge_pr_merge <prUrl> --squash --delete-branch`.

## Expected Behavior

On a harness whose deny tier is a hard deny, the pipeline's merge is refused at the line, and the operator runs it from their own shell. Either:
- the skill hands the merge to the operator, printing the exact command and waiting; or
- the line denies the adapter's own entry point, and that deny is shown to hold.

## Actual Behavior

The merge fence reached a prompt and, once approved, merged the PR. The deny tier gave a prompt, the same posture as Claude Code's `ask` tier, not the hard deny REQ-656 promises for Copilot. Nothing ran without a prompt.

## Environment

- Copilot CLI 1.0.120 (Homebrew 1.0.119, auto-updated in the interactive session)
- Toolkit `356ae7d`, symlink route (`~/.agents/skills`)
- Test bed atelier-fashion, `dogfood/copilot` at `0030aed9`

## Root Cause (hypothesis, not yet probed)

The deny tier in `templates/permissions.yml` names the command a person would type: `gh pr merge`. REQ-520 moved every forge call behind `adlc_forge_pr_*` functions, so the spelling the harness sees is the function name. Of the deny tier, only `gh pr merge` has a forge wrapper today, `adlc_forge_pr_merge`. `partials/forge.sh` has no `pr_close` or release function, so `gh pr close` and `gh release` are still typed bare and still denied.

BR-17 declares "matching is spelling-level" as a residual. This instance is not a model's spelling, though. It is the toolkit's own wrapper, on the path every merge takes.

## Candidate fixes (to weigh in `/bugfix`)

1. **Deny the adapter's entry points.** Add `adlc_forge_pr_merge` to the deny tier, and render it as `shell(adlc_forge_pr_merge:*)`. The `rm -f` refusal suggests Copilot matches a deny against each simple command in a fence. A `harness probe` row must show it holds before the adapter claims it, and that row should fail if Copilot only matches the first token.
2. **Hand the merge to the operator on hard-deny harnesses.** When the running harness's adapter declares `deny_tier_render` hard, Phase 8, `/wrapup` and `/bugfix` print the merge command and wait, and never run it.
3. **Change the requirement instead.** Make the Copilot contract "the merge is approved at Copilot's prompt", as REQ-656 already accepts for Cursor's shared-base moves. Declare the posture in `accepted_fidelity` and the README.
