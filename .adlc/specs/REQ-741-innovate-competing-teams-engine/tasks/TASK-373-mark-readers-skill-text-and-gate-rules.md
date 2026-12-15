---
id: TASK-373
title: "Mark readers in skill text: /proceed Step 0, legacy /sprint, /status Bake-offs, and Gate Protocol rules 3b and 3c"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-367]
---

## Description

This task makes the prose-driven sites honor BR-3's mark (ADR-7). `/proceed`'s Preflight
refuses a held REQ, and the legacy `/sprint` Step 1 excludes it, which leaves `/status`
showing a bake-off. It also documents the `innovate` state key and Gate Protocol rules 3b
(the rewind, ADR-3) and 3c (the seeded team state and the ship record, ADR-4) in
`proceed/phases-state.md`. Every edit to an exec-delivered file is prose with no new fence,
so the exec census goldens do not move.

Covers:

- BR-3 (`/proceed`, legacy `/sprint`, the workflow and exec engine sentences);
- BR-12 (rule 3c's seeded state);
- BR-15 (the stopped mark and the ways forward, as `/proceed` states them);
- BR-19 (rule 3c's ship record);
- BR-23 (`/status` shows the run);
- AC-14 (the `/proceed` half and legacy `/sprint`);
- AC-16 (the rule text the ship's record is checked against);
- AC-18 (the `/status` side);
- AC-26 (the `/proceed` refusal until `--release`).

## Files to Create/Modify

- `proceed/phase-0-setup.md` — item 1 (Preflight) gains one bullet. It reads the primary-path
  `pipeline-state.json`. An `innovate` object whose `status` is `in-progress` or `stopped`
  refuses the REQ, naming the status and the ways forward: the innovate skill resumes an
  in-progress run or starts the next run after a stop, and its `--release` clears a stopped
  one. The refusal holds whatever the REQ's status and however old its phase. Prose, no
  fence. The bullet never writes "run `/innovate`" or a backticked agent name.
- `proceed/phases-state.md`:
  - the schema section gains the `innovate` paragraph (primary-path copy only, the statuses,
    "absent means no bake-off");
  - Gate Protocol gains **3b** (the rewind: written only by the innovate tool while
    `in-progress`; an `{event: "innovate-rewind"}` entry; `completedPhases` trimmed to `[0]`;
    `currentPhase` 1; `specAttack` and `validateAttempts.phase1` moved into the rewind
    record) and **3c** (a seeded team state starts at Phase 2 with `[0, 1]` complete and no
    PR keys; the ship appends 2, 3 and 4 with `phaseHistory` entries carrying
    `innovate: {run, stance, head}` and sets `currentPhase` 5), both directly after 3a.
  - Rules 4 to 9 keep their numbers.
- `sprint/SKILL.md`:
  - legacy Step 1 gains an exclusion item: a REQ whose primary-path state carries an
    `innovate` object at `in-progress` or `stopped` is excluded whatever its phase age, and
    Step 2's pre-flight table shows the reason;
  - the workflow-engine section gains one sentence saying its preflight excludes such a REQ.
- `sprint/references/exec-engine.md` — one sentence: the exec engine refuses such a REQ
  before launch.
- `status/SKILL.md` — Step 2 gains a **Bake-offs** subsection. A fence lists every
  `.adlc/specs/*/pipeline-state.json` holding an `innovate` key and runs
  `python3 "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py" status --state <file>` for each,
  printing nothing when there is none. The section states what each column means.
- `tools/lint-skills/tests/test_innovate_mark_readers.py` — new. Asserts:
  - `phase-0-setup.md` item 1 names both mark statuses and `--release`, and holds no
    "run `/innovate`";
  - legacy `/sprint` Step 1 names both statuses;
  - `exec-engine.md` and the workflow-engine section each carry their sentence;
  - `phases-state.md` has rules 3a, 3b and 3c in that order, between 3 and 4, and rules 7 and
    8 are still the `exec_prompt` anchors;
  - every mark status named in skill text is in `innovate.MARK_STATUSES` (loaded by path);
  - the `status/SKILL.md` fence runs `innovate.py status`, and `fence_census` finds none of
    `innovate/SKILL.md`, `agents/tester.md` or `agents/comparator.md` in the exec file set.

## Acceptance Criteria

- [ ] `/proceed`'s Preflight text refuses a REQ held by either mark, with the status and the
  ways forward. It applies whatever the REQ's status and phase age, and the stopped case
  names `--release` (AC-14, AC-26).
- [ ] Legacy `/sprint` Step 1 excludes a held REQ and Step 2's table shows why (AC-14).
- [ ] `proceed/phases-state.md` defines rules 3b and 3c with the exact keys TASK-367's
  `rewind`/`prepare-teams` and TASK-371's `ship` write: `innovate-rewind`, `innovate-seeded`,
  `[0, 1]`, `currentPhase` 2, `innovate: {run, stance, head}` and `currentPhase` 5 (AC-16).
  A test compares the named keys against `innovate.SEED_KEYS` and the event names in
  `innovate.py`.
- [ ] `/status`'s Bake-offs fence prints each running bake-off's stage and every entry's state
  (AC-18). With no `innovate` object anywhere it prints nothing, and the rest of `/status` is
  unchanged (benign).
- [ ] The exec census goldens, `tools/adlc/tests/test_exec_prompt*.py` and
  `tools/lint-skills/check.py` pass unchanged: no new fence in any exec file, and no new file
  in the exec set.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_proceed_preflight_refuses_both_marks` | no |
| BR-3 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_legacy_sprint_excludes_held_req` | no |
| BR-3 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_exec_set_unchanged` | yes |
| BR-12 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_rule_3c_names_seed_keys` | no |
| BR-15 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_proceed_preflight_refuses_both_marks` | no |
| BR-19 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_rules_3b_3c_order_and_keys` | no |
| BR-23 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_status_bake_offs_fence` | yes |
| AC-14 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_proceed_preflight_refuses_both_marks` | no |
| AC-16 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_rules_3b_3c_order_and_keys` | no |
| AC-18 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_status_bake_offs_fence` | yes |
| AC-26 | test-case | `tools/lint-skills/tests/test_innovate_mark_readers.py::test_stopped_refusal_names_release` | no |

## Technical Notes

- **Why prose in `/proceed`.** A fence in `phase-0-setup.md` would renumber every later
  `phase-0-setup.md#N` id in `tools/adlc/fence_census.py` and every census golden (ADR-7).
  The bullet sits with item 1's existing prose eligibility checks.
- **The `fence_census.invoked_files` hazard.** "run/invoke `/skill`", an `agents/x.md` path,
  or a backticked or bold agent name pulls a file into the exec set. Write "the innovate
  skill" in exec files. `test_exec_set_unchanged` runs `fence_census` and compares its exec
  file list with the list before this change.
- **Rule numbering.** Insert 3b and 3c as lines directly after 3a, in the same `3a.` list
  style. `test_exec_prompt` anchors on rules 7 and 8, which do not move.
- **`/status` fence.** Follow the file's existing fence style (`ADLC_TOOLKIT_ROOT` resolution
  as in the other fences there). `innovate.py status` exits 0 and prints one block per state
  file (TASK-367). Do not loop over a glob (zsh aborts on an unmatched glob, LESSON-335): use `find .adlc/specs -mindepth 2 -maxdepth 2 -name pipeline-state.json -type f | sort | while IFS= read -r f`, and call `command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py"`. No `proceed/*.md` text names an `innovate/references/` path (exec census).
