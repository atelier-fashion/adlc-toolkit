---
id: TASK-375
title: "BR-24 census, docs, dataset classification, final-tree suites and the dogfood run"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-372, TASK-373, TASK-374]
---

## Description

Apply the architecture's BR-24 census table to every site no earlier task owns, pin the
census with a test, and run every suite on the final tree (LESSON-742, LESSON-403). Then run
the AC-1 dogfood once and keep its evidence. This is the last task, and nothing else edits
these files.

Covers BR-24, and AC-1 (the dogfood) and AC-32 (`/manifest` ignores `innovate/` branches).

## Files to Create/Modify

- `AGENTS.md` — `- /innovate` in sorted position in the skill list.
- `README.md`:
  - an `/innovate` row in the Skills table;
  - the Workflows paragraph names `adlc-innovate.workflow.js`;
  - the Codex budget row ("All 17 skills listed … 6,107 characters") is either re-measured
    with `codex debug prompt-input` in a sandbox home, or reworded to say when the count
    was measured (LESSON-403);
  - line 67's "exposes all 17 root-level `<skill>/SKILL.md` directories" gets the same
    re-measure-or-reword rule (add it to the architecture's census table).
- `template-drift/SKILL.md` — Step 3d iterates every toolkit `workflows/*.workflow.js` plus
  `README.md`, not the hardcoded `adlc-sprint.workflow.js`. The surface line at the top
  names the glob, and line 266, which names only `adlc-sprint.workflow.js`, follows Step 3d.
- `init/SKILL.md`:
  - line 251, which names only `adlc-sprint.workflow.js`, names the workflows glob;
  - the directory sketch adds `adlc-innovate.workflow.js`;
  - Step 5's gitignore fence adds `.adlc/specs/*/innovate-*.json`.
- `.gitignore` — `.adlc/specs/*/innovate-*.json`.
- `tools/dataset/classify.py` — exclusions for `innovation-report.md` and `gate-manifest.json`
  under a spec directory, each with a one-line reason.
- `tools/dataset/tests/test_dataset_inputs.py` — both files are classified as excluded, and a
  spec directory holding them still classifies every other file as before (benign).
- `tools/delegate/run_outcome.py`, `tools/delegate/_machine_config.py`,
  `tools/delegate/arbiter.py`, `tools/delegate/cross_family.py`,
  `tools/delegate/spec_attack.py` — comments only. "One of six by-path loaders" becomes
  "one of eight", and each list names `innovate._sibling` and `innovate_gate._sibling`.
- `tools/delegate/README.md` — `innovate.py` and `innovate_gate.py`: their purpose,
  subcommands and exit codes.
- `.adlc/context/architecture.md` — the bake-off, its two tools, the `tester` and `comparator`
  agents, and the `innovate` state key.
- `CHANGELOG.md` — the REQ-741 entry.
- `.adlc/specs/REQ-741-innovate-competing-teams-engine/architecture.md` — an "Implementation
  notes" section at the end recording any deviation found while building.
- `.adlc/specs/REQ-741-innovate-competing-teams-engine/dogfood-innovate/` — new. The AC-1
  evidence:
  - the fixture spec;
  - `innovation-report.md`;
  - the scorecard print;
  - the run-outcome line;
  - the run's `innovate` state object and the comparator reply (`state.json`,
    `comparator.json`), so the scorecard can be replayed;
  - a `README.md` naming the commit, the date and the harness the run used.
- `tools/lint-skills/tests/test_innovate_census.py` — new. It asserts:
  - `AGENTS.md`'s skill list and the README Skills table each name every plugin-root skill
    directory (`check._plugin_root_skill_dirs`). Deleting the `/innovate` row fails the
    test;
  - `template-drift/SKILL.md` Step 3d covers every `workflows/*.workflow.js`;
  - `.gitignore` and `init/SKILL.md` Step 5 both carry the reply-file line;
  - `/manifest` lists only `feat/REQ-*` branches: its branch filter, run on fixture refs
    `innovate/REQ-123-x/r1/gate`, `innovate/REQ-123-x/r1/minimal` and `feat/REQ-123-x`,
    keeps only the last (AC-32);
  - every innovate name from `innovate.py` (gate and entry branches) fails that filter;
  - the dogfood evidence: the recorded `innovate` object names three entries with three
    distinct worktrees and branches cut from one gate commit, and `innovate.py scorecard
    --print`, replayed over the recorded state and comparator reply, shows every value with
    a citation, checked or `unverified` (AC-1). The test skips with a reason when
    `dogfood-innovate/` is absent, so it runs on the final tree only.

## Acceptance Criteria

- [ ] Every row of the architecture's census table is applied or confirmed needing no change.
  The table's "none" rows are confirmed by the lints passing.
- [ ] `test_innovate_census.py` passes, and fails when the README row, the `AGENTS.md`
  line, the Step-3d glob or the gitignore line is removed.
- [ ] `/manifest`'s branch filter keeps `feat/REQ-123-x` and drops both `innovate/` names
  (AC-32).
- [ ] The dataset classifier excludes `innovation-report.md` and `gate-manifest.json`, and
  `tools/dataset/tests` passes.
- [ ] On the final tree all of these pass, each named with its result in the Implementation
  notes:
  - `partials/tests/run.sh`;
  - `python3 tools/lint-skills/check.py`;
  - `pytest tools/lint-skills/tests tools/delegate/tests tools/adlc/tests tools/dataset/tests`
    and every other `tools/*/tests`;
  - `node --test workflows/tests/`;
  - the exec census goldens;
  - `claude plugin validate .claude-plugin/plugin.json --strict` where the CLI is present.
- [ ] The dogfood runs once on a fixture spec with a fixed interface and three stances. The
  gate is built, three teams run in separate worktrees, and the scorecard shows every value
  with a citation, checked or `unverified`. The evidence is committed under
  `dogfood-innovate/` (AC-1).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-24 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_every_skill_listed` | no |
| BR-24 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_template_drift_covers_every_workflow` | no |
| BR-24 | test-case | `tools/dataset/tests/test_dataset_inputs.py::test_innovate_files_excluded` | yes |
| AC-1 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_dogfood_evidence_scorecard_is_cited` | no |
| AC-32 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_manifest_ignores_innovate_branches` | yes |

## Technical Notes

- **Out of this task's footprint.** `workflows/README.md` and `workflows/tests/README.md` are
  TASK-370's, the harness `agents.json` goldens TASK-369's, and `DISPATCHING_FILES`,
  `STOP_FILES` and `LANE_SITES` TASK-374's. Verify them here. Do not edit them.
- **The AC-32 filter.** Read `/manifest`'s skill text for the branch pattern it lists (the
  census found `feat/REQ-*`). The test extracts that pattern from the text, so it fails if
  the pattern is widened later.
- **The dogfood** needs live model runs, and the Workflow or Agent tool, in an interactive
  session. It cannot run under `/sprint` or exec (BR-7). Use a small fixture spec: a new
  Python function with a fixed signature and a pytest gate. The run may stop with every entry
  eliminated, which still shows the gate and the report, but AC-1 needs one run that reaches
  the scorecard. If no interactive session is available, the task stays `in-progress`, with
  a note in the Implementation notes. It does not complete.
- **The README budget row.** Re-measure only in a sandbox home. Otherwise reword the row to
  name the skill count and date measured, so a new skill does not make it false.
