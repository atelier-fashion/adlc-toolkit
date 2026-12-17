---
id: REQ-750
title: "/innovate ranks benchmark criteria in code from the recorded values, so a benchmark's place on the scorecard can't differ from what the gate measured"
status: complete
deployable: false
created: 2026-12-16
updated: 2026-12-17
component: "adlc/innovate"
domain: "adlc"
stack: ["python", "markdown", "claude-skills"]
concerns: ["verify-quality", "correctness"]
tags: ["innovate", "bake-off", "scorecard", "benchmark", "comparator", "ranking", "citation"]
lane: "full"
lane_reason: "changes the comparator's reply contract and the scorecard record that the pick, the report and telemetry read"
lane_forced: false
---

## Description

In an `/innovate` bake-off (REQ-741), the mechanical gate runs each benchmark the brief
names on every surviving entry and records the measured value in the entry's
`gateResults`. The brief gives each benchmark a direction, `lower-is-better` or
`higher-is-better`. The comparator agent then ranks the entries on every criterion,
benchmark criteria included, and cites the benchmark value as its evidence. Code checks
that the cited value exists in the record. It does not check that the comparator's
ranking matches the values. A comparator that ranks the slower entry first, while citing
both real numbers, passes every check, and that ranking feeds the weighted total that
picks the recommendation.

This came up in REQ-741's Phase 5 review (finding `citation-checks-presence-not-value`,
deferred to this REQ). It matters most when benchmarks decide the run. In the REQ-741
dogfood, correctness tied three ways and speed alone decided the recommendation.

A benchmark criterion needs no judgement: its value is measured and its direction is
declared. This REQ has code rank benchmark criteria straight from the recorded values,
and leaves the comparator to rank only `review:` criteria, where judgement is the point.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| Scorecard criterion | source | enum | `measured` for a `benchmark:` or `test:` criterion, ranked by code; `judged` for a `review:` criterion, ranked by the comparator |
| Scorecard value (measured) | value | number or text | for a `benchmark:` criterion, the number copied from the entry's `gateResults.benchmarks[<name>]`; for a `test:` criterion, the entry's recorded acceptance result (`<passed> of <total> passed`); never from the comparator's reply |
| Scorecard value (measured) | checked | boolean | always `true`: the value is the gate's own record |
| Scorecard order (measured) | groups | list of list of stance | the surviving stances ordered by value and the benchmark's direction; entries with equal values share a group |

## Business Rules

- [ ] BR-1: For each `benchmark: <name>` criterion, code orders the surviving entries by
  the value recorded at `gateResults.benchmarks[<name>]`, ascending for
  `lower-is-better` and descending for `higher-is-better`, as the brief at the gate
  commit declares. It reads the brief with the one brief parser (informed by LESSON-716).
- [ ] BR-2: Entries whose recorded values are equal share one rank group. Code never
  breaks such a tie, as REQ-741 BR-17 requires for totals.
- [ ] BR-3: The comparator's reply covers only `review:` criteria. Its reply contract and
  prompt say so. Code refuses a reply that carries a value or an order for a `benchmark:`
  or `test:` criterion, as it refuses any key outside the contract, so a reply can't set
  a measured criterion.
- [ ] BR-4: A `test:` criterion is ranked by code too: every surviving entry passed every
  acceptance test (REQ-741 BR-14), so all survivors share one group. Its value is each
  entry's recorded acceptance result, `<passed> of <total> passed`, copied from the
  entry's `gateResults.acceptance`.
- [ ] BR-5: A surviving entry with no recorded value for a benchmark the brief names is a
  defect in the record. Code refuses to build the scorecard and names the entry and the
  benchmark, rather than ranking the entry last. A survivor always has every value,
  because a benchmark that does not run to completion eliminates the entry (REQ-741
  BR-14). Nothing is recorded, the stage stays `compare`, and the refusal says the way
  forward: stop the bake-off. The gate check records an entry's values once per head, so
  it cannot fill the gap.
- [ ] BR-6: The totals and the recommendation are computed exactly as REQ-741 BR-17
  describes, over the measured and judged orders together.
- [ ] BR-7: The scorecard and the pick show each benchmark criterion's raw values beside
  its ranks, marked `measured`, so the operator can see how close the entries are.
- [ ] BR-8: The innovation report (REQ-741 BR-20) marks each criterion `measured` or
  `judged`.
- [ ] BR-10: When the brief has no `review:` criterion, no comparator is dispatched: the
  scorecard is built from the measured orders alone, and the report says no criterion
  needed judgement. The cost estimate counts no comparator run for such a brief.
- [ ] BR-9: A bake-off whose scorecard was recorded before this REQ (no `source` on its
  criteria) is still read and shown as it was recorded. Nothing re-ranks a recorded
  scorecard. Where BR-7 or BR-8 would mark a criterion, a criterion with no recorded
  `source` is marked `not recorded`: no source is inferred for it.

## Acceptance Criteria

- [ ] AC-1: Given three survivors with benchmark values 12, 9 and 30 on a
  `lower-is-better` benchmark, the scorecard orders them 9, 12, 30. With
  `higher-is-better`, it orders them 30, 12, 9.
- [ ] AC-2: Two survivors with equal values on a benchmark share a rank group, and their
  totals from that criterion are equal.
- [ ] AC-3: A comparator reply that ranks a benchmark criterion, or gives it a value, is
  refused with a problem naming the criterion. The REQ-741 resend rules then apply to it
  unchanged.
- [ ] AC-4: A comparator reply covering only the `review:` criteria is accepted, and the
  scorecard holds both the judged and the measured orders.
- [ ] AC-5: A survivor with a missing benchmark value makes the scorecard build refuse,
  naming the entry and the benchmark.
- [ ] AC-6: A brief with only `test:` and `benchmark:` criteria builds its scorecard
  without dispatching the comparator, its cost estimate counts no comparator run, and the
  report says no criterion needed judgement.
- [ ] AC-7: The comparator's prompt carries the narrowed reply contract word for word,
  and the agent text test pins that contract.
- [ ] AC-8: The pick display shows each benchmark's raw value beside its rank for every
  surviving entry.
- [ ] AC-9: A scorecard recorded before this REQ still renders at the pick and in the
  report without error. The REQ-741 dogfood's recorded run is the test case.

## External Dependencies

None.

## Assumptions

- A recorded benchmark value is one number per entry, as REQ-741's gate records it today.
- Exact equality is the tie rule. Benchmark noise can make a meaningless difference
  decide a rank; BR-7 shows the raw values so the operator can judge closeness at the
  pick, where the recommendation is only advice (REQ-741 BR-18).
- This REQ's REQ id was allocated without a remote reservation (offline allocation). It
  was checked against the remote's branches, open PRs and code search before the PR.

## Open Questions

- [ ] Should a benchmark be able to declare a noise margin, so values within it share a
  rank? That would change the brief's Benchmarks table, which REQ-749's sizing and the
  brief check also read. This REQ leaves it out, and BR-7 makes closeness visible.

## Out of Scope

- Changing how benchmarks are run, timed or recorded by the gate.
- Re-ranking scorecards recorded before this REQ.
- The comparator's handling of `review:` criteria, apart from narrowing its contract.
- Team-count sizing (REQ-749).

## Retrieved Context

- REQ-741 (spec, score 15): /innovate: competing teams build one validated spec in isolated worktrees, a shared test suite written first eliminates entries, the adversary attacks survivors, and the operator picks the winner to ship
- REQ-749 (spec, score 9): /innovate sizes the bake-off before Phase 0
- LESSON-961 (lesson, score 5): A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate
- LESSON-716 (lesson, score 4): Validators must parse like the reader
- LESSON-963 (lesson, score 4): A check on another module's output must be tested against that module's writer
