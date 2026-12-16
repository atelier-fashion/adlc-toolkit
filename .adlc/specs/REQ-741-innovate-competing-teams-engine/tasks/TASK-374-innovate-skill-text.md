---
id: TASK-374
title: "The /innovate skill: SKILL.md, its two companions, and the lint lists that hold dispatching and lane sites"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-369, TASK-370, TASK-371]
---

## Description

Write the `/innovate` skill (architecture "Skill text"). Each step calls the TASK-367,
TASK-368 and TASK-371 fences, and dispatches the TASK-369 agents and the TASK-370 workflow.
The skill holds no logic that the tools decide. It orders the steps (BR-2), shows each
halt, dispatches, and reads the tools' exit codes. This task also registers the new files in
the lint lists that enumerate dispatching and lane sites, and pins the text against the
code's vocabularies.

Covers:

- BR-2 (the order);
- BR-4 (draft, confirm, commit the brief);
- BR-7 (the cost halt shown and waited on);
- BR-9 (Phase 0/1 as `/proceed` runs them, `--full` on a lite spec);
- BR-16 (the diff-lens dispatch and its JSON contract);
- BR-19 (the ship sequence and the footprint by `/architect` Step 5 with the REQ's
  `prNumber`);
- BR-20 (report commit on the REQ branch, push, cleanup);
- BR-22 (Workflow, else Agent, else refuse; no inline arm);
- BR-23 (the resume table).

ACs: AC-11 (the skill side: the PR carries `innovation-report.md`), AC-15, AC-19 (brief
parity), AC-31 (the skill side) and AC-34 (the skill side).

## Files to Create/Modify

- `innovate/SKILL.md` — new; under 500 lines and under the 24 000-byte skill-body cap. It
  holds:
  - frontmatter (`name: innovate`, a description within the 512-character budget,
    `argument-hint`), the ETHOS line and the context fence;
  - the input (`REQ-xxx`, `--release`);
  - the BR-2 order, as a numbered list;
  - the refusals (`innovate.py preflight`, and the `brief` refusal before Phase 0);
  - the resume table (architecture "Resume table");
  - read-and-follow pointers to the two companions.
- `innovate/references/setup-and-gate.md` — new. It covers:
  - the brief: draft from the spec with `roster`, the `brief` halt, the `brief` check, and
    the BR-5 refusal;
  - Phase 0 and Phase 1 by `/proceed`'s own files, as `/proceed REQ-xxx --full` on a lite
    spec. Step 0 item 1's bake-off refusal does not apply to the skill's own run, because
    `start` sets the mark;
  - the brief commit;
  - `phase1-plan`, `rewind`, `phase1-done`;
  - the `cost` halt;
  - the gate: tester dispatch with `innovate-tester-notes.json`, `gate-check`, the
    `gate-refused` halt with its three answers, then the rewind and `prepare-gate --recut`.
- `innovate/references/teams-and-pick.md` — new. It covers:
  - the teams: `prepare-teams`, `team-prompt` and `check-prompts`, then dispatch through the
    Workflow tool with `workflows/adlc-innovate.workflow.js` when invocable, else one Agent
    call per team in a single message, then `team-done`;
  - the `unfinished-teams` halt;
  - `entry-check` for each entry;
  - the attack: diff-lens adversary dispatch whose prompt carries the JSON contract
    (ADR-5), then `attack`;
  - the comparator, then `scorecard` and `scorecard --print`;
  - the `pick` halt;
  - the ship:
    - `ship`, and the `req-branch-moved` halt;
    - the footprint by `/architect` Step 5's fence run against the REQ's own state;
    - `report` committed on the REQ branch;
    - push the REQ branch, the gate and every entry branch;
    - `cleanup`, then `finish`;
    - hand-off to `/proceed` Phase 5 with `innovate.py findings`;
  - the stop (`stop`, `report`, push, `cleanup`, the run-outcome line) and `--release`.
- `tools/lint-skills/tests/test_innovate_skill_text.py` — new. It pins:
  - the BR-2 order: preflight, brief, Phase 0, brief commit, Phase 1, cost, gate, teams;
  - every `innovate.py` and `innovate_gate.py` subcommand the text names exists in the
    tool's argparse;
  - every halt key the text names is in `innovate.HALT_KEYS`;
  - the brief field list in the companion equals `innovate.BRIEF_FIELDS`, and the template's
    commented example brief, uncommented, passes `innovate.py brief` (AC-19);
  - the tester's manifest key list in `agents/tester.md` equals
    `innovate_gate.MANIFEST_KEYS`;
  - the setup companion names `--full` for a lite spec, and never the lite lane (AC-31);
  - every dispatching step carries the dispatch-requires-subagents block, and no step offers
    an inline arm (AC-34);
  - a seeded team state from `innovate.py prepare-teams`, run through `/architect` Step 5's
    footprint fence with no `prNumber`, prints the "no draft PR" skip and calls no `gh`
    (AC-15);
  - the ship section commits `innovation-report.md` on the REQ branch before the push, and
    the footprint runs against the REQ's state (AC-11, AC-15).
- `tools/lint-skills/tests/test_check.py` — `DISPATCHING_FILES` gains `innovate/SKILL.md`,
  `innovate/references/setup-and-gate.md` and `innovate/references/teams-and-pick.md`.
  `STOP_FILES` gains the same three: no inline arm, so each is owed the stop block.
- `tools/lint-skills/tests/test_dispatch_has_fallback.py` — the repo-clean list gains the
  three, each owed the stop block.
- `tools/lint-skills/check.py` — `LANE_SITES` gains `innovate/SKILL.md`, so its companions
  are scanned.

## Acceptance Criteria

- [ ] `python3 tools/lint-skills/check.py` reports no finding on the new files. That covers
  ETHOS line, description budget, line budget, skill-body cap, dispatch-has-fallback,
  lane-vocabulary, read-bin fences, toolkit path, portability, and builtin collision.
- [ ] The BR-2 order in `innovate/SKILL.md` puts every refusal before Phase 0, and the text
  says that a refused run leaves no worktree, branch or PR. The order test fails when two
  steps are swapped. A fresh REQ that `preflight` and `brief` accept (exit 0) goes on to
  Phase 0, with no halt when the spec already carries a complete brief (benign).
- [ ] Every subcommand and halt key named in the three files exists in the tools. A renamed
  subcommand fails the test.
- [ ] The brief field list and the tester manifest keys equal the code's tuples (AC-19).
- [ ] A lite spec runs Phase 0 as `--full`, and the text never records a skipped phase
  (AC-31, the skill side of TASK-367's `phase1-done` refusal).
- [ ] The teams step names the Workflow tool first and the Agent tool second, and refuses on
  neither, with no inline arm (AC-34).
- [ ] Run on a seeded team state, `/architect` Step 5's footprint fence skips with no PR
  write. The ship publishes the footprint once, on the REQ's own state (AC-15).
- [ ] The ship section commits `innovation-report.md` on the REQ branch on top of the
  winner's head, then pushes, then cleans up, then finishes (AC-11).
- [ ] `tools/lint-skills/tests` passes in full.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_step_order` | no |
| BR-2 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_unrefused_run_reaches_phase0` | yes |
| BR-4 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_brief_drafted_confirmed_committed_before_phase1` | no |
| BR-7 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_cost_halt_before_gate` | no |
| BR-9 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_lite_spec_runs_full` | no |
| BR-16 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_attack_prompt_carries_json_contract` | no |
| BR-19 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_ship_sequence` | no |
| BR-20 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_ship_sequence` | no |
| BR-22 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_dispatch_has_no_inline_arm` | yes |
| BR-23 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_resume_table_names_every_stage` | no |
| AC-11 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_ship_sequence` | no |
| AC-15 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_footprint_fence_skips_seeded_state` | yes |
| AC-19 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_brief_fields_match_code` | no |
| AC-31 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_lite_spec_runs_full` | no |
| AC-34 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_dispatch_has_no_inline_arm` | yes |

## Technical Notes

- **Fence style.** Follow `proceed/phases-adversary.md`. Each fence resolves
  `ADLC_TOOLKIT_ROOT`, runs one tool call, and states beside it what its exit codes mean and
  the precondition it needs (LESSON-899). Exit 1 is a refusal shown to the operator, 2 is a
  usage or order error to stop on, and 3 is an invalid reply.
- **Halts.** Every halt is `innovate.py halt --key K --question Q`, then the operator's
  answer goes to `answer --key K --value V`. The skill never applies an answer itself: the
  tool refuses one for a key that is not pending (AC-33). After any halt, the skill reads
  `innovate.py resume` again.
- **The `/architect` Step 5 test** extracts the fence from `architect/SKILL.md` (the same way
  `test_architect_footprint_state.py` does) and runs it against a temporary seeded state,
  with `gh` replaced by a stub that records calls. A recorded call fails the test.
- **The Workflow dispatch** passes `args.teams`, the prompts rendered by `team-prompt`, and
  the gate run command. The script checks isolation again. Read the `TEAM RESULT:` lines
  from its result and pass each to `team-done`.
- **Do not name** "run `/innovate`" in any exec-delivered file. This task edits none, but the
  test in TASK-373 holds that line.
