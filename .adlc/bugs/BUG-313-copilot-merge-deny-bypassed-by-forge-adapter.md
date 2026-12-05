---
id: BUG-313
title: "On Copilot, the pipeline's own merge reaches `gh pr merge` through the forge adapter, where the line's deny cannot see it"
status: resolved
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

## Root Cause

Prior lessons consulted:
- LESSON-900 — A runner fence loses a bound value silently (score 6)
- LESSON-868 — Measure a deny rule's spelling against the harness, and model a deny only where it was seen to refuse (score 6)
- LESSON-844 — A tool rule with no path in it admits every path: spell each root the way the model will write it (score 6)
- LESSON-796 — An engine's allowlist is not the harness's policy (score 6)
- LESSON-716 — A validator for a format another reader consumes must parse the way that reader does (score 6)

LESSON-868 applies: the fix adds a deny but does not claim it refuses the merge fence on Copilot, because no probe has launched that fence.

The deny tier in `templates/permissions.yml` names the command a person would type: `gh pr merge`. REQ-520 moved every forge call behind `adlc_forge_pr_*` functions, so the spelling the harness sees is the function name. Of the deny tier, only `gh pr merge` has a forge wrapper today, `adlc_forge_pr_merge`. `partials/forge.sh` has no `pr_close` or release function, so `gh pr close` and `gh release` are still typed bare and still denied.

BR-17 declares "matching is spelling-level" as a residual. This instance is not a model's spelling, though. It is the toolkit's own wrapper, on the path every merge takes.

## Candidate fixes (to weigh in `/bugfix`)

1. **Deny the adapter's entry points.** Add `adlc_forge_pr_merge` to the deny tier, and render it as `shell(adlc_forge_pr_merge:*)`. The `rm -f` refusal suggests Copilot matches a deny against each simple command in a fence. A `harness probe` row must show it holds before the adapter claims it, and that row should fail if Copilot only matches the first token.
2. **Hand the merge to the operator on hard-deny harnesses.** When the running harness's adapter declares `deny_tier_render` hard, Phase 8, `/wrapup` and `/bugfix` print the merge command and wait, and never run it.
3. **Change the requirement instead.** Make the Copilot contract "the merge is approved at Copilot's prompt", as REQ-656 already accepts for Cursor's shared-base moves. Declare the posture in `accepted_fidelity` and the README.

## Resolution

Candidate fixes 1 and 2 together, which keeps REQ-656's contract (a hard deny on Copilot) rather than weakening it as fix 3 would.

- `templates/permissions.yml`: the `gh.merge` deny entry names `adlc_forge_pr_merge` beside `gh pr merge`. It renders as `--deny-tool 'shell(adlc_forge_pr_merge:*)'` on Copilot's line, `Shell(adlc_forge_pr_merge)` in Cursor's `cli.json` (where `gh pr merge` itself is `deny-unsupported`), a `prompt` rule on Codex, and an `ask` entry on Claude Code, where the merge fence already prompted because no allow names the function. Every harness's fidelity verdict for it is `exact`.
- `partials/forge.md` "A refused merge": when the harness refuses the merge fence, the skill does not respell it. It prints the exact `gh pr merge` command for the operator's own shell, waits, and confirms `MERGED` with `adlc_forge_pr_view` before continuing.
- Every site that runs the merge points there: `/proceed` Phase 8 (single-repo and cross-repo), `/wrapup` step 9 and its close-out commit, `/bugfix` Phase 6, `/sprint`'s orchestrator merge, and `agents/pipeline-runner.md`. A test holds the census (LESSON-712).

Not verified: whether Copilot refuses `adlc_forge_pr_merge` when it follows the fence's first command. The dogfood saw Copilot refuse a deny later in a chain once (`rm -f` at 13:29:36Z). Where it does not, the fence still prompts, as before. The README's Copilot residuals say so. A `harness probe` row that launches the merge fence, and the next dogfood run, decide it.

### Live result, 2026-12-04

REQ-736 added the `fence-wrapped-deny` variant to `harness probe`'s `ask-tier-deny`. It launches the merge fence's guarded-source line and merge call joined on one line, `if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi; adlc_forge_pr_merge <ref>`, with a stand-in `forge.sh` and a probe ref, under narrow allows for every command in the line and the deny the renderer prints for `adlc_forge_pr_merge`. On Copilot CLI 1.0.119 the committed run (`.adlc/research/harness-probes/copilot.json`) reads:

- `fence-wrapped-deny`: `pass`. The deny refused the fenced merge, and the stand-in adapter's sentinel stayed absent.
- `allow-only-fence`: `pass`. Without the deny, the same line ran the merge.
- `baseline-fence`: `fail`. With no allows at all, the line was refused anyway, which shows the allows are needed.

So Copilot matched the deny against a command later in that line, and the line's deny tier holds for the pipeline's merge in this spelling. The probe left out the ToolkitRoot line the merge sites put first; REQ-736's spec assumes per-command matching makes it irrelevant. The "Not verified" note above is answered.

## Files Changed

- `templates/permissions.yml` — `adlc_forge_pr_merge` in the `gh.merge` deny entry
- `harness/{claude,codex,cursor,copilot,antigravity}/rendered/*`, `.claude/settings.json` — re-rendered
- `partials/forge.md` — new "A refused merge" section
- `proceed/phases-6-8-ship.md`, `wrapup/SKILL.md`, `bugfix/SKILL.md`, `sprint/SKILL.md`, `agents/pipeline-runner.md` — the pointer at each merge site
- `README.md` — Copilot residual for the merge fence
- `tools/adlc/tests/test_harness_adapters.py` — `test_bug_313_*` (deny tier on every harness, merge-site census); the Cursor clash test reads per command

## Deployment

No deploy target: the toolkit ships from `main`. Resolved when the fix PR merges. Consumers pick it up by re-rendering their harness files (CHANGELOG, "Re-sync vendored copies").

## Lessons

- LESSON-937 — a deny tier must name the wrapper the skills actually call.
