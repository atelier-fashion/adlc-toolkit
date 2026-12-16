---
id: TASK-371
title: "innovate.py: the diff-lens attack record, the checked scorecard and its totals, the pick, the ship, the report and the cleanup"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-367, TASK-368]
---

## Description

Add the post-gate verbs to `tools/delegate/innovate.py` (architecture "Subcommands built in
TASK-371", ADR-3's rule 3c record, ADR-5 and ADR-12), and hold `innovate.py` and
`innovate_gate.py` to one state shape. The two verbs that move a branch, `ship`'s
fast-forward and `cleanup`'s worktree removal, are here so a test can drive them on
fixture branches.

Covers BR-15 (the stopped run's report and kept branches), BR-16, BR-17, BR-18, BR-19, BR-20
and BR-23 (no rerun of a finished attack), and AC-2, AC-5 (the judging side), AC-7 (the
report), AC-11, AC-15 (the PR side is TASK-374's), AC-16, AC-17, AC-29 and AC-30.

## Files to Create/Modify

- `tools/delegate/innovate.py` — add:
  - `attack --stance S --input F --worktree T`;
  - `scorecard --input F [--print]`;
  - `pick --stance S | --none`;
  - `ship --phase-state W`;
  - `findings --stance S`;
  - `report --spec S`;
  - `cleanup`;
  - `finish`;
  - the citation checker (ADR-12) and the rank adjustment and totals.
- `tools/delegate/spec_attack.py` — two public aliases, `stored_findings = _stored_findings`
  and `stored_coverage = _stored_coverage`, with a one-line comment naming their second
  caller. No behaviour change.
- `tools/delegate/tests/test_innovate_judge.py` — new. Fixture states, temporary git repos
  with a gate commit and entry branches, a bare repo as `origin` for the push and cleanup
  cases, and recorded adversary and comparator replies.

## Acceptance Criteria

- [ ] `attack` records a valid diff-lens reply:
  - refs `A1`… per entry, free text cut and redacted, coverage with `missing`;
  - a reply that fails `spec_attack.parse_reply` is recorded `skipped` / `invalid-output`
    (exit 3);
  - a second `attack` reprints and writes nothing (BR-23);
  - it refuses an entry that is `eliminated` (AC-5) or still `building`.
- [ ] `scorecard`, given a recorded comparator reply with one citation that does not resolve
  (a `diff:` range outside the entry's changed lines, an unknown `attack:A9`, an unrecorded
  `bench:`), shows that value `unverified` and every other value checked (AC-2). A value with
  every citation resolving is checked (benign).
- [ ] An `unverified` value ranks last on its criterion, whatever the comparator's order. A
  criterion whose groups do not partition the survivors becomes one group, a tie.
- [ ] Totals are Σ weight × (the number of entries in later groups). Given equal top totals,
  the recommendation is `tie` with every top name and no entry is recommended (AC-29). A
  unique top total recommends that stance (benign). One survivor still gets a scorecard, and
  is recommended.
- [ ] `scorecard` refuses a reply that scores an eliminated entry, so an `acceptance-failed`
  entry never reaches the comparator (AC-5).
- [ ] `pick` requires a pending `pick` halt and a surviving stance, and records `matched`,
  `overridden` or `no-recommendation` (after a tie). The other survivors become `runner-up`.
  `pick --none` stops the run with `no-pick`, ships nothing and keeps every branch (AC-17).
- [ ] `ship` refuses when the REQ branch head is not `gate.base`, printing `req-branch-moved`,
  and changes nothing. Otherwise it fast-forwards the REQ branch to the winner's head and
  writes rule 3c's record:
  - `completedPhases` gains 2, 3 and 4, each `phaseHistory` entry carrying `innovate: {run,
    stance, head}`;
  - `currentPhase` is 5;
  - the winner's `phase4`, `validateAttempts.phase3` and `lessons.tasks` are carried over.

  The resulting state passes the Gate Protocol check at Phase 5: `currentPhase` is 5, 4 is in
  `completedPhases`, and the history names the winner's head (AC-16).
- [ ] Before `pick`, no key of the REQ's two state files outside `innovate` has changed. The
  test snapshots them across `attack`, `scorecard` and `pick` (AC-23's tail).
- [ ] `report` renders `innovation-report.md` with every entry's stance, branch, head, state,
  elimination reason or gate results, attack findings and scorecard row. It covers both a
  ship and a stop with every entry eliminated, each reason listed (AC-7). Its bytes are
  stable for one record.
- [ ] `cleanup`, after every gate and entry branch is pushed to `origin`, removes the gate and
  team worktrees, and every branch stays on the remote (AC-30, AC-11's remote half). A branch
  whose remote head differs, or a dirty worktree, is reported, and that worktree is kept
  (benign: the clean ones are still removed).
- [ ] `finish` refuses before `report` and on a stop. On a ship it sets `shipped`, and
  `innovate.py guard` then exits 0, so `/proceed` Phase 5 is not refused.
- [ ] `findings --stance <winner>` prints the attack findings in the Phase-5 consolidation
  shape.
- [ ] One test runs `innovate.py` and `innovate_gate.py` over one fixture run (`prepare-gate`,
  `gate-check`, `prepare-teams`, `team-done`, `entry-check`), and asserts that every key each
  one reads is one the other wrote, in the architecture's "State" shape.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-15 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_report_after_every_entry_eliminated` | no |
| BR-16 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_attack_records_diff_lens_reply` | yes |
| BR-17 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_unresolved_citation_is_unverified` | yes |
| BR-17 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_equal_top_totals_is_a_tie` | yes |
| BR-18 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_pick_records_match` | no |
| BR-19 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_ship_refuses_moved_req_branch` | yes |
| BR-19 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_ship_records_phases_two_to_four` | no |
| BR-20 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_cleanup_keeps_branches_on_remote` | yes |
| BR-23 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_second_attack_writes_nothing` | no |
| AC-2 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_unresolved_citation_is_unverified` | yes |
| AC-5 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_eliminated_entry_never_attacked_or_scored` | yes |
| AC-7 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_report_after_every_entry_eliminated` | no |
| AC-11 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_cleanup_keeps_branches_on_remote` | no |
| AC-16 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_ship_records_phases_two_to_four` | no |
| AC-17 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_pick_none_stops_and_keeps_branches` | no |
| AC-29 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_equal_top_totals_is_a_tie` | yes |
| AC-30 | test-case | `tools/delegate/tests/test_innovate_judge.py::test_cleanup_keeps_branches_on_remote` | yes |

## Technical Notes

- **The citation checker** reads only recorded state and git at the entry's recorded `head`.
  For `diff:`, parse `git diff -U0 <gate.commit> <head> -- <path>` hunk headers
  (`@@ -a,b +c,d @@`) into new-side ranges, and refuse `..` and any path outside
  `cross_family`'s path charset before any git call (LESSON-008).
- **`ship`'s fast-forward** is `git -C <REQ worktree> merge --ff-only <winner branch>`. Check
  `rev-parse HEAD == gate.base` first, so a moved branch is a refusal, never a merge.
  `ship` does not push: the skill pushes after `report` is committed (TASK-374).
- **The rule 3c `phaseHistory` entries** use `/proceed`'s phase names (2 "Architect & Break
  Into Tasks", 3 "Validate Architecture & Tasks", 4 "Implement"), with `completedAt` now and
  `innovate: {run, stance, head}`. `head` is the winner's head as judged, never the later
  report commit.
- **`cleanup`** compares `git ls-remote origin refs/heads/<branch>` with `rev-parse <branch>`
  for each branch, then runs `git worktree remove <path>` without `--force`. It never deletes
  a branch, local or remote.
- **The report** is markdown with one section per entry, then the scorecard table, then the
  pick. Write it through a temporary file and rename, as `spec_attack.py report` does.
- **Stage checks.** `attack` needs stage `attack`, `scorecard` stage `compare`, `pick` stage
  `pick`, `ship` stage `ship`, `report` stage `ship` or a stop, and `finish` stage `report`.
  Out of order exits 2.
