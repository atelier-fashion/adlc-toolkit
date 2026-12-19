---
id: LESSON-987
title: "Two branches that both regenerate a generated golden always conflict, and the bounded resolver never clears it: a /sprint runner blocks, so regenerate on the merged tree instead"
component: "adlc/sprint"
domain: "adlc"
stack: ["git", "python", "json"]
concerns: ["merge-conflicts", "parallel-work"]
tags: ["exec-fence-census", "generated-golden", "conflict-bound", "base-merge", "phase-7", "needs-manual-rebase"]
req: REQ-751
created: 2026-12-18
updated: 2026-12-18
kind: process
evidence: "REQ-751 pipeline-state blockers[-1] (phase 7): partials/conflict-bound.sh refused all four harness/*/exec-fence-census.json hunks against origin/main 71823472 ('base section non-empty'), holdState needs-manual-rebase; 71823472 (#498) had regenerated the same goldens; resolved by taking the branch's side and running tools/adlc/fence_census.py --check before 35bd48bc merged"
confidence: low
enforcement: none
generalizes: [LESSON-985, LESSON-738]
supersedes: []
---

## What Happened

REQ-751 changed a fence in `architect/SKILL.md`, which changed that fence's id in all four
`harness/*/exec-fence-census.json` goldens. While REQ-751 was in flight, #498
(`71823472`) regenerated the same goldens on `main` to fix a stale entry from #494. Both
sides rewrote the same JSON line for the architect fence, with id `ae4ae85c` on the branch
and `ebeb2aaa` on `main`. The Phase-7 trial merge conflicted in all four files.
`partials/conflict-bound.sh` resolves only pure additions, so it refused every hunk with
"base section non-empty". The runner stopped as `needs-manual-rebase`, and the
orchestrator had to finish the merge.

The fix was mechanical. `main` had not touched `architect/SKILL.md`, so the merged source
was the branch's and the branch's census was correct. The orchestrator took the branch's
side and confirmed it with `fence_census.py --check`.

## Lesson

A generated golden is a function of its sources. When both sides regenerated it, there is
no merge to make: merge the sources, then regenerate (`fence_census.py --write`) and
confirm with `--check`. Taking one side is correct only when the other side changed none
of the inputs. Do not expect a `/sprint` runner to get past this conflict. The bounded
resolver refuses any changed base line, so every such collision ends the run as `blocked`.
When an orchestrator merges a census fix to `main` while REQs that touch SKILL.md fences
are in flight, it should plan to finish each of their Phase-7 merges itself. The
alternative is to land the census fix after them.

## Why It Matters

The block costs a round trip to the orchestrator for a conflict that needs no judgment.
With several REQs editing SKILL.md fences at once, every census fix on `main` blocks
every one of them at Phase 7.

## Applies When

A trial merge or base merge reports conflicts only in generated files:
`harness/*/exec-fence-census.json`, or any golden a `--write` command rebuilds from
sources. It also applies when deciding when to land a golden regeneration while other
REQs are in flight.
