---
id: TASK-403
title: "/architect runs the lint preflight and writes Shared Contracts; /validate runs the same fence; census and lint check"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: [TASK-400]
contracts: [lint-verdict, finding-line-kind, lint-cli, contract-kind, contracts-key, contracts-heading]
tier: 1
---

## Description

Skill text for BR-2, BR-3, BR-5 and BR-6, plus what makes the new fences routable and
held: `architect/SKILL.md` Step 3 always writes `architecture.md` with the Shared
Contracts table, Step 4 adds `contracts:`, a new Step 4.6 runs the lint fence with the
three-run bound; `validate/SKILL.md` "Validating Tasks" runs the same fence;
`templates/task-template.md` gains `contracts:`; the census routes the fences and the
excised acknowledgement fence moves index; a new `architect-preflight` lint check.

## Files to Create/Modify

- `architect/SKILL.md` — Step 3 (Shared Contracts), Step 4 (`contracts:`), Step 4.6 (preflight fence), Quality Checklist
- `validate/SKILL.md` — "Validating Tasks" runs the lint fence; mechanical items leave the prose
- `templates/task-template.md` — `contracts:` key with a comment
- `tools/adlc/fence_census.py` — `task_lint.py` in `TOOLKIT_SCRIPTS_BY_PATH`; `EXCISED` key `validate/SKILL.md#3`
- `harness/claude/exec-fence-census.json` — rewritten by `fence_census --write-goldens` (with the other adapters' goldens)
- `harness/antigravity/exec-fence-census.json` — the same rewrite
- `harness/codex/exec-fence-census.json` — the same rewrite
- `harness/copilot/exec-fence-census.json` — the same rewrite
- `tools/lint-skills/check.py` — `architect-preflight` check
- `tools/lint-skills/tests/test_architect_preflight.py` — real tree and decoy
- `README.md` — the Copilot row's count of runner fences (`test_exec_docs` pins it)
- `.adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/architecture.md` — the same count in ADR-21

## Acceptance Criteria

- [ ] `architect-preflight` passes on the tree and fails on a copy whose Step 4.6 fence is removed or moved after Step 6.
- [ ] `fence_census --check` is clean and `test_fence_census.py`, `test_exec_reach.py`, `test_exec_docs.py` pass.
- [ ] `tools/lint-skills` passes on the tree.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_real_tree_passes` | yes |
| BR-2 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_fence_after_step6_fails` | no |
| BR-3 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_validate_runs_the_same_fence` | no |
| BR-5 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_architect_writes_shared_contracts` | no |
| BR-10 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_phase3_still_runs_validate` | no |
| AC-2 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_validate_runs_the_same_fence` | no |
| AC-3 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_fence_after_step6_fails` | no |

## Technical Notes

- The fences run the installed engine: root line, then
  `command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/task_lint.py" lint --spec "<spec>"`
  (`/validate`'s uses `<requirement.md>`). Both placeholders are already in
  `fence_census.PLACEHOLDERS`.
- The fence is inserted before `validate/SKILL.md`'s excised acknowledgement fence, so
  that fence becomes `#3`; update `EXCISED` and any test naming the index.
- Copy the dispatch paragraph unchanged where a step names an agent.
