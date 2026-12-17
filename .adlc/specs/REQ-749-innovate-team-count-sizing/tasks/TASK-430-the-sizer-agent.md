---
id: TASK-430
title: "The sizer agent, its reply contract word for word, and the agent census"
status: complete
parent: REQ-749
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-428]
repo: adlc-toolkit
---

## Description

ADR-1: `agents/sizer.md`, read-only, tier `reviewer`, model `opus`, carrying
`SIZER_CONTRACT` verbatim. Every site that enumerates agents takes it (LESSON-712).

## Files to Create/Modify

- `agents/sizer.md` — new
- `tools/adlc/agents_render.py` — `_SHIPPED_DEFAULTS`
- `harness/codex/rendered/agents.json` — re-rendered
- `harness/copilot/rendered/agents.json` — re-rendered
- `harness/antigravity/rendered/agents.json` — re-rendered
- `tools/adlc/tests/test_exec_docs.py` — the rendered manifest's hash
- `tools/lint-skills/tests/test_innovate_agents.py` — the sizer parses read-only and carries the contract
- `tools/lint-skills/tests/test_innovate_mark_readers.py` — innovate-only list

## Acceptance Criteria

- [ ] The sizer parses at tier `reviewer` with the rendered `model:` line and tools Read, Grep, Glob, Bash.
- [ ] Its file holds `innovate.SIZER_CONTRACT` word for word, and that contract refuses any unlisted key.
- [ ] `adlc harness render` drift checks pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_sizer_is_read_only_and_carries_the_contract` | no |
| AC-13 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_sizer_is_read_only_and_carries_the_contract` | no |

## Technical Notes

- Model the file on `agents/comparator.md`. Regenerate the rendered manifests with the
  harness renderer, never by hand.
