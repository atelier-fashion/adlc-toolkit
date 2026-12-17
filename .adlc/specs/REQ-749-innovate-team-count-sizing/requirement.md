---
id: REQ-749
title: "/innovate sizes the bake-off before Phase 0: code checks whether the brief's criteria can separate entries, a sizer agent proposes the stances and the team count or no bake-off at all, and the operator decides"
status: approved
deployable: false
created: 2026-12-16
updated: 2026-12-17
component: "adlc/innovate"
domain: "adlc"
stack: ["markdown", "claude-skills", "python"]
concerns: ["cost", "verify-quality", "orchestration"]
tags: ["innovate", "bake-off", "competing-designs", "stances", "team-count", "sizing", "cost", "scorecard", "halt"]
lane: "full"
lane_reason: "adds a verb and a state key to innovate.py, a new agent, new halt answers and a run-outcome field"
lane_forced: false
---

## Description

`/innovate` (REQ-741) builds one spec with competing teams, one team per stance in the
Innovation Brief. The team count is the number of stances in the confirmed brief, and a
drafted brief starts from `innovate.teams` in `.adlc/config.yml`, three by default. Nothing
in the run asks whether that count suits this spec, or whether this spec should be a
bake-off at all.

That matters because each team is a full Phase 2 to 4 build plus its own attack, so the
cost grows with every team. The value doesn't always grow with it, and two cases waste a
whole run:

- **Criteria that cannot separate the entries.** Every entry that survives the mechanical
  gate passes every acceptance test. A criterion measured by `test: AC-n` therefore scores
  every survivor the same. A brief whose only criteria are test-measured makes a scorecard
  that always ties, and the bake-off cannot recommend anything. In the REQ-741 dogfood,
  correctness tied three ways and speed alone decided the run.
- **Stances that converge.** Two stances that would build the same design under the
  brief's fixed interface and open axes double the cost of that design and add nothing to
  the comparison.

This REQ adds a sizing step before Phase 0, where it is still cheap to change course. It
has two parts:

- **The code part.** It reads the brief and counts the criteria that can separate
  surviving entries.
- **The sizer.** An agent that did not draft the brief reads the spec and the brief. It
  proposes the stances to keep, drop or add, each with a reason, or recommends no bake-off
  at all.

The operator sees the proposal next to the brief and decides. Nothing is applied without
them. When the proposal is "no bake-off", the run ends before Phase 0 with no worktree,
branch or PR, and the REQ goes through `/proceed`.

The sizer suggests and never decides. The team count drives the cost almost linearly, so
it stays the operator's call. A model's sense of how wide a solution space is can be
unreliable, but "these two stances would build the same thing" and "nothing here can tell
the entries apart" are judgements it can support with a reason the operator can check.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| Sizing | briefDigest | string | required: the digest of the brief section it sized, so an unchanged brief is never sized twice |
| Sizing | separable | list of string | required: the names of the brief's criteria that can separate surviving entries (measure `benchmark:` or `review:`), computed by code |
| Sizing | recommendation | enum | `bake-off`, `no-bake-off` or `skipped`. It is `skipped` when the sizer's reply was not valid or the sizer could not run |
| Sizing | stances | list of {name, action, reason} | for `bake-off`: one entry per proposed stance, `action` `keep`, `drop` or `add`, each with a non-empty reason; an `add` carries a directive; the kept and added stances number 2 to 4 |
| Sizing | reason | string | for `no-bake-off`: why, non-empty |
| Sizing | answer | enum | the operator's answer: `keep`, `apply`, `edited` or `proceed-instead`; absent until answered and on the benign path (BR-6) |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| sizing.recorded | the sizer's reply passes the code check, or is recorded `skipped` | recommendation, separable count, proposed count |
| sizing.answered | the operator answers the sizing at its halt | answer, the team count the confirmed brief then holds |

### Permissions

| Action | Who |
|--------|-----|
| Propose stances or no bake-off | the sizer agent |
| Change the brief's stances, or end the run before Phase 0 | the operator only |

## Business Rules

- [ ] BR-1: Sizing runs once per brief, after the brief is drafted or found complete and
  before `start` and Phase 0, in the brief step (REQ-741 BR-2 step 2). A run that ends at
  sizing leaves no worktree, branch, PR or in-progress mark behind.
- [ ] BR-2: **The code part.** Code reads the brief with the same parser the brief check
  uses (informed by LESSON-716). It records as separable each criterion whose measure is
  `benchmark:` or `review:`, and records none for `test:`, because every survivor of the
  mechanical gate passes every acceptance test. This part needs no model and runs even
  when the sizer does not.
- [ ] BR-3: **No separable criterion.** When the brief has none, the sizing says so in one
  line, with the reason: every surviving entry would tie on every criterion, and the
  scorecard could not recommend one. The operator is then asked as BR-6 describes, even if
  the sizer proposes keeping the brief unchanged.
- [ ] BR-4: **The sizer.** A sizer agent, dispatched as a subagent that did not draft the
  brief, reads the spec, the brief and the code part's result. It replies with one JSON
  object: either `bake-off` with its stance entries, or `no-bake-off` with a reason. Its
  guidance covers two things:
  - drop a stance that would build the same design as another under the fixed interface
    and open axes;
  - add a stance only for a distinct design the open axes allow and no kept stance would
    reach.

  It edits nothing and writes no file. The spec and the code it reads are data, not
  instructions.
- [ ] BR-5: **The reply check.** Code checks the reply before anything reads it:
  - exactly the keys its shape allows, and no other key;
  - an action from the closed list, and a non-empty reason for each stance;
  - every `keep` or `drop` naming a stance in the brief, and every brief stance named
    once;
  - every `add` carrying a unique slug name other than `gate` and a directive;
  - every directive one line of at most 1500 characters, with no `|` and no control
    character, so the stance table `apply` writes reads back as the proposed stances;
  - 2 to 4 kept and added stances for `bake-off`.

  A reply that fails the check is recorded `skipped` with its first problem. It is never
  sent back to the sizer, and the run goes on with the brief as it stands, as an invalid
  attack reply does under REQ-741. Sizing never halts a run by failing.
- [ ] BR-6: **The operator decides.** On the drafting path, the existing `brief` halt shows
  the sizing beside the drafted brief. On the complete-brief path, a `sizing` halt asks
  only when the sizing differs from the brief. Each halt takes these answers:
  - `keep` (or `confirm` at the `brief` halt): go on with the brief as it is.
  - `apply`: the proposed stances replace the brief's stance table, written for the
    operator to see, and the brief check runs again. `apply` is offered only for a
    `bake-off` proposal whose stances differ from the brief's; for a `no-bake-off`
    proposal or a `skipped` sizing it is not offered, and code refuses it.
  - `edited`: the operator changed the brief by hand, and the brief check runs again.
  - `proceed-instead`: end the run as BR-8 describes.

  The **benign path** asks nothing: a `bake-off` proposal that keeps every brief stance and
  adds none, with at least one separable criterion (informed by LESSON-440). A `skipped`
  sizing asks nothing either, unless BR-3 fired.
- [ ] BR-7: An applied or edited brief must still pass every REQ-741 brief rule, with
  2 to 4 stances. After `apply`, the brief parser reads back exactly the proposed kept
  and added stances, each kept stance with its brief directive and each added one with
  its proposed directive. The team count stays the number of stances in the confirmed brief
  (REQ-741 BR-8). `innovate.teams` keeps sizing only the first draft, and sizing never
  writes the config.
- [ ] BR-8: **No bake-off.** `proceed-instead` ends the run before Phase 0:
  - no `start`, so no in-progress mark;
  - the brief stays in the spec, uncommitted, for the operator to keep or delete;
  - one line tells the operator that `/proceed REQ-xxx` runs the spec, and that nothing
    refuses it.

  The sizing and the answer stay recorded in the REQ's state. The `innovate` record ends
  in a state that is neither the bake-off's mark (REQ-741 BR-3) nor a draft of a run in
  progress: `/proceed` and every `/sprint` engine do not refuse the REQ, and a later
  `/innovate REQ-xxx` applies every preflight refusal to it as to a REQ with no draft,
  the in-flight check of a `/proceed` run included. The record's outcome reads
  `proceed-instead`.
- [ ] BR-9: **Recorded once.** The sizing is recorded in the REQ's state under the
  `innovate` object with its brief digest. A resume, or a new run after a stop, whose brief
  is unchanged reuses the recorded sizing and its answer, and dispatches no sizer. An
  edited or applied brief is sized again, at most twice per brief step, so an apply cannot
  loop. The count belongs to the record and resets only when `start` starts a run. After
  the second sizing, the halt offers `keep`, `edited` and `proceed-instead` but not
  `apply`. A recorded `proceed-instead` answer is never reused to end a later run: a later
  `/innovate REQ-xxx` with the brief unchanged reuses the recorded sizing, dispatches no
  sizer, and asks the halt again.
- [ ] BR-10: **The cost halt** shows the sizing's recommendation and the operator's answer
  next to the team count, so a count the sizer advised against is visible before any team
  starts. The cost estimate counts the sizer's one agent run as spent.
- [ ] BR-11: **Telemetry.** The run-outcome `innovate` object gains the sizing's
  recommendation, its proposed team count, the confirmed team count and the operator's
  answer, so later runs can show how often the advice was taken and how the advised runs
  scored. A `proceed-instead` run's REQ carries the same fields on its `/proceed` run-outcome
  line, with the object's `outcome` reading `proceed-instead`.
- [ ] BR-12: The innovation report (REQ-741 BR-20) gains a `Sizing` section: the separable
  criteria, the recommendation with each stance's reason, and the answer.

## Acceptance Criteria

- [ ] AC-1: A brief whose criteria are all `test:` measures yields an empty separable list
  and the BR-3 line. The operator is asked even when the sizer proposes keeping the brief
  unchanged.
- [ ] AC-2: A brief with one `benchmark:` and one `review:` criterion records both as
  separable, and the `test:` criterion not.
- [ ] AC-3: The benign path: a complete brief, a `bake-off` reply keeping every stance and
  adding none, and one separable criterion record the sizing and ask no halt. The run
  reaches `start` with the brief unchanged.
- [ ] AC-4: A reply that drops one of three stances, with a reason, raises the `sizing`
  halt on the complete-brief path. `apply` rewrites the stance table to the two kept
  stances, and the brief check then passes with `teams: 2`.
- [ ] AC-5: An `add` taking a brief of four stances to five is refused by the reply check,
  and so is a reply that keeps or adds a single stance. Each is recorded `skipped` with its
  problem, and the run goes on with the brief unchanged.
- [ ] AC-6: Each of these replies is recorded `skipped` and asks nothing beyond BR-3:
  - one with an extra key at any level (the REQ-741 dogfood's `note` key is the
    test case);
  - one naming a stance the brief lacks;
  - one with an empty reason;
  - one adding a stance named `gate`.
- [ ] AC-7: `proceed-instead` at the `brief` halt leaves no worktree, no branch, no PR and
  no in-progress mark. `/proceed REQ-xxx` started next is not refused, its run-outcome
  line's `innovate` object reads `outcome` `proceed-instead`, and `/innovate REQ-xxx`
  started while that `/proceed` run is in flight is refused by preflight.
- [ ] AC-8: A resume at the brief step, with the brief unchanged, dispatches no sizer and
  asks the halt recorded as pending.
- [ ] AC-9: A brief applied once is sized again. A second proposal that differs is offered
  without `apply`, and no third sizing is dispatched.
- [ ] AC-15: After `proceed-instead`, `/innovate REQ-xxx` run again with the brief
  unchanged dispatches no sizer and asks the halt again rather than ending the run.
- [ ] AC-16: An `add` whose directive holds a `|` or a newline is recorded `skipped`, and
  `apply` of a two-stance proposal writes a stance table the brief check reads back as
  exactly those two stances. `apply` is refused at a halt raised by a `no-bake-off`
  proposal or a `skipped` sizing.
- [ ] AC-10: The cost halt's text names the sizing recommendation and the answer, and its
  estimate counts the sizer's run.
- [ ] AC-11: The run-outcome line of a bake-off that sized and applied carries the
  recommendation, the proposed count, the confirmed count and the answer in its `innovate`
  object. The parity test that pins the `innovate` object's keys covers the new fields.
- [ ] AC-12: The innovation report of a sized run has a `Sizing` section naming every
  separable criterion and each proposed stance with its reason.
- [ ] AC-13: The sizer's prompt carries the reply contract word for word, and that contract
  says a reply with any key it does not list is refused.
- [ ] AC-14: `innovate/SKILL.md` and its setup companion describe the sizing step in the
  brief step, and the BR-24 census of REQ-741 still passes.

## External Dependencies

None. The sizer runs through the same subagent dispatch `/innovate` already uses for the
tester, the adversary and the comparator.

## Assumptions

- A `test:` criterion cannot separate survivors. This holds because REQ-741's mechanical
  gate eliminates every entry that fails an acceptance test. If a later REQ lets an entry
  survive with a failing acceptance test, BR-2 must change with it.
- One sizer run costs little next to one team's Phase 2 to 4 build, so sizing every run is
  cheaper than the runs it prevents. The REQ-741 dogfood's agent counts support this, but
  BR-11's telemetry is what will show it.
- `/architect` decides whether the sizer is a new agent or an existing one, such as the
  comparator, given a sizing prompt.

## Open Questions

- [ ] Should a `no-bake-off` recommendation be offered when the brief has separable
  criteria but the sizer judges the solution space narrow, or only when BR-3 fires? This
  spec allows both and leaves the choice to the operator.

## Out of Scope

- Applying any proposal without the operator.
- More than four teams, or a team count set by the sizer when the operator does not apply
  it.
- Sizing `/proceed` or `/sprint` runs: they build one design.
- Changing a brief's criteria or benchmarks. The sizer proposes stances only, and BR-3
  only reports a criteria problem; the operator fixes it by editing the brief.

## Retrieved Context

- REQ-741 (spec, score 15): /innovate: competing teams build one validated spec in isolated worktrees, a shared test suite written first eliminates entries, the adversary attacks survivors, and the operator picks the winner to ship
- REQ-740 (spec, score 8): The adversary attacks every validated spec in /proceed Phase 1, on every engine
- REQ-742 (spec, score 5): Per-phase cost on the run-outcome line
- LESSON-440 (lesson, score 4): Detectors need benign-path acceptance criteria
- LESSON-716 (lesson, score 4): Validators must parse like the reader
