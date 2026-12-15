---
id: TASK-364
title: "Exec engine: deliver the companion, admit the adversary and the reply files, regenerate the fence census"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-362, TASK-363]
---

## Description

Make `/sprint --exec` run the attack (architecture "Exec engine", BR-12): the companion
reaches the model, every new fence routes, and the adversary checklist is one the exec
session may show.

## Files to Create/Modify

- `tools/adlc/exec_prompt.py` — `proceed/phases-adversary.md` joins `PIPELINE_SOURCES`
- `tools/adlc/fence_census.py` — `adversary` joins `EXEC_AGENTS`; `SCOPES` and `PLACEHOLDERS` gain the `adversary-reply.json`, `adversary-dispositions.json` and `adversary-verdicts.json` scopes under the spec directory
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json`, `harness/copilot/exec-fence-census.json`, `harness/antigravity/exec-fence-census.json` — regenerated with `fence_census.py --write`
- `tools/adlc/tests/test_fence_census.py` — the "file no delivered text names" example moves off `agents/adversary.md`; cases for the new scopes
- `tools/adlc/tests/test_exec_prompt.py` — the companion is inlined; no forbidden token in it
- `tools/adlc/tests/e2e/claude-exec-live.sh` — `fid proceed/phases-lite.md#2:` becomes `#3:`, the lane check's new ordinal
- `sprint/references/exec-engine.md` — one sentence: a Phase-1 question resumes through `answer` like any blocked run

## Acceptance Criteria

- [ ] An exec prompt build succeeds, with every fence in the companion routed (none `unrouted`), on all four adapters
- [ ] The goldens equal a fresh census, and every fence id a test or script pins names the fence it meant
- [ ] A reply-file placeholder outside the spec directory, or with `..`, is refused
- [ ] A fake exec session that writes an open question ends `blocked` with `adversary-questions`
- [ ] The adversary runs inline under exec; the arbiter is recorded skipped as `no-subagents`, so a proposed decline is fixed

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-12 | test-case | `tools/adlc/tests/test_fence_census.py::test_adversary_companion_fences_route` | no |
| BR-13 | test-case | `tools/adlc/tests/test_fence_census.py::test_adversary_in_exec_agents` | no |
| BR-5 | test-case | `tools/adlc/tests/test_exec_prompt.py::test_exec_open_question_blocks` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_exec_prompt.py::test_exec_records_spec_attack` | no |

## Technical Notes

- `report` and `settle` derive the report's path from `--spec`, so the report needs no new placeholder.
- Ids are `<file>#<ordinal>:<sha8>`; an earlier added fence renumbers later ones. Check that `EXCISED` still names the delegate pre-pass and R3's heredoc after regeneration.
- `fake_harness/exec_harness.py` and `exec_helpers.py` already write `blockers`; extend, do not copy.
