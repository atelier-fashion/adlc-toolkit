---
id: TASK-404
title: "Phase 4 runs the tier check after each tier; task-implementer copies contract values and reports missing ones"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: [TASK-401, TASK-403]
contracts: [tier-verdict, finding-line-kind, lint-cli, state-integration-branch]
tier: 2
---

## Description

BR-7 and BR-8 in the pipeline text. `proceed/phase-4-implementation.md` gains a
**tier check** step after each tier: the tier-check fence, then targeted mode, a
violation fixed before the next tier; and the BR-7 amendment (add the entry, commit
`docs(REQ-xxx): shared contract <name>`, set the tasks to cite it, not a halt point).
`proceed/SKILL.md` Phase 4 says so in one sentence. `agents/task-implementer.md` copies
contract values verbatim and reports a missing one. Edit only these steps: REQ-747 adds
its own per-tier trial merge to the same file.

## Files to Create/Modify

- `proceed/phase-4-implementation.md` — the tier check and the amendment step
- `proceed/SKILL.md` — one sentence in Phase 4
- `agents/task-implementer.md` — Shared Contracts rule in Process, Constraints and Output
- `harness/claude/exec-fence-census.json` — goldens rewritten for the new fence (all adapters)
- `harness/antigravity/exec-fence-census.json` — the same rewrite
- `harness/codex/exec-fence-census.json` — the same rewrite
- `harness/copilot/exec-fence-census.json` — the same rewrite
- `tools/lint-skills/check.py` — `architect-preflight` also holds the Phase-4 tier-check fence and the amendment step
- `tools/lint-skills/tests/test_architect_preflight.py` — Phase-4 cases
- `README.md` — the Copilot row's count of runner fences (`test_exec_docs` pins it)
- `.adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/architecture.md` — the same count in ADR-21

## Acceptance Criteria

- [ ] The Phase-4 companion runs the tier-check fence after each tier and gates the next tier on its exit code.
- [ ] The amendment step is written as a log step, not a halt.
- [ ] `fence_census --check` clean; `test_fence_census.py` and `test_exec_prompt.py` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_phase4_amends_contracts_without_halting` | yes |
| BR-8 | test-case | `tools/lint-skills/tests/test_architect_preflight.py::test_phase4_runs_the_tier_check` | no |

## Technical Notes

- Fence: root line, then
  `command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/task_lint.py" tier-check --root "<worktree>" --spec "<spec>" --integration-branch "<integrationBranch>"`.
- Insert the new step after step 5 and before "Main conversation mode", and only add
  lines there, so REQ-747's edits elsewhere merge cleanly.
