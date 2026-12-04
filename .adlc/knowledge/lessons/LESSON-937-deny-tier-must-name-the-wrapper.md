---
id: LESSON-937
title: "A deny tier that names the command a person types misses the toolkit's own wrapper: deny the function the skills actually call"
component: "harness/permissions"
domain: "harness"
stack: ["yaml", "markdown", "python"]
concerns: ["security", "correctness"]
tags: [deny-tier, wrapper, forge-adapter, gh-pr-merge, spelling-level, copilot, one-way-move, permissions]
req: REQ-656
created: 2026-12-04
updated: 2026-12-04
kind: process
evidence: "BUG-313: the 2026-12-03 Copilot dogfood merged atelier-fashion#1701 (14:08:15Z) and #1702 (14:22:54Z) through `adlc_forge_pr_merge` with `--deny-tool 'shell(gh pr merge:*)'` on the line; test_bug_313_the_forge_merge_entry_point_is_in_the_deny_tier; REQ-736 harness probe on Copilot CLI 1.0.119 (.adlc/research/harness-probes/copilot.json): ask-tier-deny/fence-wrapped-deny pass (the deny on adlc_forge_pr_merge refused the fenced merge) against allow-only-fence pass (the same line ran it with no deny)"
confidence: high
enforcement: "test:tools/adlc/tests/test_harness_adapters.py"
generalizes: []
supersedes: []
---

## What Happened

REQ-656 made `gh pr merge` a hard deny on Copilot's printed line. REQ-520 had already moved every merge in the skills behind `adlc_forge_pr_merge`, a shell function that runs `gh pr merge` inside it. A harness matches its rules against the command text it is shown, so the deny never saw either of the dogfood's two merges. They reached a prompt only because the partial-sourcing fence around them had no allow. BUG-313 added `adlc_forge_pr_merge` to the `gh.merge` deny entry and told every merge site to hand a refused merge to the operator. REQ-736's `fence-wrapped-deny` probe row then launched the merge fence's guarded-source line and merge call on one line, on Copilot CLI 1.0.119: the wrapper's deny refused the call, and the same line with no deny ran it.

## Lesson

When a deny-tier command is wrapped, name the wrapper's entry point in the deny tier too, beside the command it wraps. A rule matches the text the harness is shown, never what a function or script runs. When the deny tier changes, take a census of every site that calls the wrapper (LESSON-712), and say at each one what happens when the harness refuses it. Do not claim the new deny holds on a harness until something has been seen to refuse it there (LESSON-868).

## Why It Matters

Otherwise a one-way move the requirement promises is a hard deny goes through on a single approval click, and only by accident: here it hung on an unrelated fence happening to have no allow. Nothing in the render, the fidelity report or the goldens showed the gap. Only a live run did.

## Applies When

- Adding or changing an entry in `templates/permissions.yml`'s deny tier.
- Wrapping a deny-tier command in a partial, function or script (`partials/forge.sh` and the like).
- Reviewing a harness adapter's deny-tier claims against how the skills actually spell the move.
