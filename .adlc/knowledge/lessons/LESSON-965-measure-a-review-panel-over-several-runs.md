---
id: LESSON-965
title: "Judge a change to a review panel over several runs per panel, count every leaf the change adds, and expect a broad second reader to be load-bearing: one run per panel measures luck, and a shared digest can cost what it saves"
component: "adlc/proceed"
domain: "adlc"
stack: ["markdown", "python", "javascript"]
concerns: ["verify-quality", "cost", "verification"]
tags: ["phase-5", "review-panel", "reflector", "token", "pilot", "measurement", "variance", "diff-digest", "no-loss"]
req: REQ-744
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "REQ-744 BR-10 pilot on REQ-740 (f626aac^1..f626aac), files in .adlc/specs/REQ-744-phase-5-diff-digest-and-single-owner-panel/pilot/ and pilot-rerun/. Old panel (main a4220b2): 1,299,030 tokens over six reviewers, 35 findings, arbiter upheld F1-F3. New panel (769d6f6): 794,344 (-38.9%, -29.0% with the 127,400-token surfaces explorer), F1 missed. Revised new panel (f5b9805, reflector given every hunk and a correctness second look): 944,231 (-27.3%, -15.3% with the 155,768-token explorer), F1 still missed. The two new-panel runs each found a different must-fix Major the other did not. The old reflector raised 13 of 35 findings; the narrowed one raised 1."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-744 replaced the six-agent Phase-5 panel's whole-diff reads with one diff digest,
per-reviewer slices and one owner per concern. It also narrowed the reflector to
completeness and moved it to Sonnet. Its own BR-10 required two things before merge:
no lost upheld blocking finding, and at least 35% fewer panel tokens.

A pilot on REQ-740 ran each panel once in its own session. The first new panel cut
tokens by 38.9% but missed an arbiter-upheld Major (BUG-333), which the old reflector
and old correctness-reviewer had both raised. Restoring a correctness pass to the
reflector, over every hunk, cost back most of the saving (−27.3%) and still missed it.
The surfaces explorer the digest adds cost 128–156k tokens a run, which BR-10 did not
count. REQ-744 was cancelled.

## Lesson

1. **Run each panel several times before judging "no loss".** Reviewer recall varies
   between runs of the same panel on the same diff: the two new-panel runs each found a
   must-fix Major the other did not. A single run per panel compares two samples, not
   two panels. Compare the union over three or more runs per panel, or the per-run hit
   rate on the upheld findings.
2. **Count every leaf the change adds.** A threshold over "the six reviewers" hides a
   new explorer, digest or router leaf. Report the total with the additions included
   next to the threshold's own figure. Here the difference was −38.9% against −29.0%.
3. **A broad second reader is load-bearing.** The old reflector duplicated the panel's
   concerns, and it raised 13 of 35 findings, among them one the owning reviewer missed.
   Before narrowing a "redundant" reviewer, check which upheld findings only it raised.
4. **Saving tokens by reading less is bounded by what the slicing itself costs.** When
   the cost of building slices is close to the cost of the reading they save, the net
   gain goes to cheaper models and tighter checklists, not to sharing reads.

## Why It Matters

A review panel exists to catch what one reader misses. A cost change validated on one
lucky run would ship a panel that loses findings at random. One that leaves out the
leaves it adds reports a saving that is not there. Here either would have reached
`main` as "verified".

## Applies When

- Changing which agents sit on a review panel, what they read, or which model runs them.
- Writing the acceptance rule for any change to a model-driven gate (review, arbiter,
  adversary, validation) whose recall varies from run to run.
- Proposing a cost cut that adds a new pre-processing leaf (digest, router, explorer).
