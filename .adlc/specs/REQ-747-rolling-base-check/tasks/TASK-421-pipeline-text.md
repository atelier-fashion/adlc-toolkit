---
id: TASK-421
title: "Pipeline text: the base-check companion, its four call points, halt #3 and the baseChecks key"
status: complete
parent: REQ-747
created: 2026-12-16
updated: 2026-12-16
dependencies: [TASK-420]
repo: adlc-toolkit
tier: 1
---

## Description

Wire the engine into `/proceed`: a new read-and-follow companion holds the fences;
Step 0, Phase 4 (after each tier), Phase 5 entry and Phase 7 entry point at it; halt #3
covers a base merge conflict; the state schema documents `baseChecks`.

## Files to Create/Modify

- `proceed/phases-base-check.md` — new companion: Step 0 footprint fence, the check fence, the conflict rule (solo / `/sprint`), after a base merge
- `proceed/SKILL.md` — halt #3 wording; a pointer paragraph after the Phase-4 overlap gate; one at Phase-5 entry; one line in the Phase-7 summary
- `proceed/phase-0-setup.md` — item 4: the advisory footprint after the manifest advisory
- `proceed/phase-4-implementation.md` — the check after each tier (subagent mode: after each task)
- `proceed/phases-6-8-ship.md` — Phase 7: the check before step 1
- `proceed/phases-state.md` — the additive `baseChecks` key
- `partials/trial-merge.md` — "Used by" names the rolling check
- `agents/pipeline-runner.md` — bounded resolution covers base checks; `conflictsResolved.phase` 4, 5 or 7

## Acceptance Criteria

- [ ] `proceed/SKILL.md` halt #3 names Phases 4, 5 and 7 and keeps exactly five halt points; the file stays under 500 lines
- [ ] Every fence uses the canonical root line and runs the engine from ToolkitRoot
- [ ] `python3 tools/lint-skills/check.py` reports no new finding
- [ ] Edits to `proceed/SKILL.md` and `proceed/phase-4-implementation.md` add paragraphs and do not reflow surrounding text (REQ-746 edits the same files)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | structural-check | `tools/lint-skills` (all checks) over `proceed/phases-base-check.md`, `proceed/SKILL.md`, `proceed/phase-4-implementation.md`, `proceed/phases-6-8-ship.md` | no |
| BR-3 | structural-check | `tools/lint-skills` over `proceed/phases-base-check.md`, `agents/pipeline-runner.md` | no |
| BR-4 | structural-check | `tools/lint-skills` over `proceed/SKILL.md` (halt #3 text) | no |
| BR-6 | structural-check | `tools/lint-skills` over `proceed/phases-base-check.md`, `proceed/phases-6-8-ship.md` | no |
| BR-7 | structural-check | `tools/lint-skills` over `proceed/phases-base-check.md` | no |
| BR-9 | structural-check | `tools/lint-skills` over `proceed/phase-0-setup.md` | yes |
| BR-10 | structural-check | `tools/lint-skills` over `proceed/phases-state.md` | no |
| AC-3 | structural-check | `tools/lint-skills` (all checks); text of `proceed/SKILL.md` halt #3 | no |
| AC-6 | structural-check | `tools/lint-skills` over `proceed/SKILL.md`, `proceed/phases-6-8-ship.md` | no |

## Technical Notes

- Follow REQ-743's `proceed/phases-tests.md` as the model for a companion.
- Lessons: LESSON-960, LESSON-626, LESSON-947, LESSON-906.
