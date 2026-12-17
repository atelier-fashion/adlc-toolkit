---
id: LESSON-982
title: "A no-loss replay proves nothing about a rule that never fired; pick a corpus that exercises each rule"
component: "adlc/panel-route"
domain: "adlc"
stack: ["python"]
concerns: ["testing", "evidence-quality"]
tags: ["replay", "panel-route", "corpus", "skip-rules", "evidence"]
req: REQ-745
created: 2026-12-17
updated: 2026-12-17
kind: domain
evidence: "REQ-745 BR-13 replay (.adlc/specs/REQ-745-phase-5-deterministic-panel-routing/replay.md): panel_route.py replay over REQ-744's pilot/old-panel.json (REQ-740's diff) printed 'whole panel dispatched (.gitignore is a path no rule classifies (BR-3))' and 'not exercised' for all four rules"
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-745's BR-13 asked for the new Phase-5 router to be replayed over recorded panel runs,
to show it would have lost no upheld finding. The only recorded run that names which
reviewer raised each finding was REQ-744's pilot, on REQ-740's diff. That diff touches
`.gitignore`, which no rule classifies, so the router dispatched the whole panel and every
rule printed `not exercised`. The replay reported "no lost findings", which is true but
empty: a router that skips nothing loses nothing. Even without `.gitignore` the diff was
code-heavy and multi-component, so none of the four skip rules
(`security-prose-only`, `tests-no-testable-source`, `architecture-single-component`,
`quality-generated-only`) would have fired.

## Lesson

When a replay is the evidence that a skip or filter rule is safe, check per rule that the
corpus exercises it before calling the result evidence. Report "fired N / not exercised"
per rule, as `panel_route.py replay` does, and treat a rule with zero firings as
unverified by the replay. Build the corpus to include diffs where each rule should fire:
a docs-only diff, a single-component diff, a generated-files-only diff, a change with no
testable source. Recording `raisedBy` on every future panel run is what makes such a
corpus possible.

## Why It Matters

"No lost findings" over a corpus where no rule fired reads like a safety result to a
reviewer skimming the PR body. The router's real exposure is exactly the diffs the corpus
lacked, where it does skip a reviewer.

## Applies When

A requirement uses a replay or backtest over recorded runs to justify dropping work
(skipping reviewers, filtering findings, pruning tests), especially when the recorded
corpus is small or was gathered for another purpose.
