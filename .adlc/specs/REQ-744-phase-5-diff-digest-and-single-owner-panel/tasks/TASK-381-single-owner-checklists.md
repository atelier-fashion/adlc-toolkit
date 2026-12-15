---
id: TASK-381
title: "One owner per concern: agent checklists, the conventions.md owner table, the concern-owners lint, /reflect and the reflector's Sonnet default"
status: complete
parent: REQ-744
created: 2026-12-15
updated: 2026-12-15
dependencies: []
repo: adlc-toolkit
---

## Description

Rewrite the six panel agents' checklists so each concern has one owner (BR-4),
narrow the reflector to completeness and intent with a BR/AC coverage table in
`lite-reviewer`'s row format (BR-5), put the owner table in `conventions.md`
between `<!-- concern-owners -->` markers, and add the `concern-owners` lint that
holds them equal (AC-3). Move the reflector's shipped default to Sonnet (BR-7) and
update `/reflect` to say what the reflector now covers.

## Files to Create/Modify

- `agents/reflector.md` — completeness-and-intent checklist, `coverage:` table, `model: sonnet`, digest input
- `agents/correctness-reviewer.md` — drop `Security`, full-diff mandate over every hunk, digest input
- `agents/quality-reviewer.md` — `Validation Consistency`, drop the logs-PII bullet, digest/slice input
- `agents/architecture-reviewer.md` — drop `Test Coverage`, `Mock Completeness` and response-format bullets, digest/slice input
- `agents/test-auditor.md` — Phase-5 digest/slice input
- `agents/security-auditor.md` — Phase-5 digest/slice input
- `.adlc/context/conventions.md` — the concern-owner table under "Agent dispatch patterns"
- `tools/lint-skills/check.py` — the `concern-owners` check
- `tools/lint-skills/tests/test_concern_owners.py` — new
- `tools/lint-skills/README.md` — the check
- `tools/adlc/agents_render.py` — reflector shipped default `sonnet`
- `tools/adlc/tests/test_agents_render.py` — the shipped models
- `reflect/SKILL.md` — the reflector is the completeness-and-intent check; `/review` for the rest

## Acceptance Criteria

- [ ] `concern-owners` passes on the tree and fails on a fixture where an agent keeps a heading another row owns, where a heading sits in two rows, and where an agent has a heading no row names.
- [ ] The reflector's Output Format holds a `coverage:` table with the header `| id | status | evidence |` and says every BR-n and AC-n gets a row.
- [ ] `adlc agents render --check` reports no drift; every other agent's shipped model is unchanged.
- [ ] The reflector still says it receives no advisory candidates.
- [ ] lint-skills passes with no new finding.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_a_heading_kept_by_another_agent_is_a_finding` | yes |
| BR-4 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_the_tree_passes` | yes |
| BR-5 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_reflector_coverage_table_matches_lite_reviewer` | no |
| BR-6 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_reflector_gets_no_advisory_block` | no |
| BR-7 | test-case | `tools/adlc/tests/test_agents_render.py::test_reflector_ships_on_sonnet_and_others_are_unchanged` | no |
| AC-3 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_a_heading_in_two_rows_is_a_finding` | no |
| AC-4 | test-case | `tools/lint-skills/tests/test_concern_owners.py::test_reflector_coverage_table_matches_lite_reviewer` | no |
| AC-7 | test-case | `tools/adlc/tests/test_agents_render.py::test_no_config_render_is_noop_on_real_agents` | no |

## Technical Notes

- Headings counted: `###` under `## Checklist` (five reviewers); `####` under
  `### 3.` of `## Process` (reflector). Exact text, case-sensitive.
- The table's third column lists backticked headings, comma-separated.
- Keep `<!-- finding-class -->` blocks byte-identical; keep the reflector's lesson
  step text that `test_lessons_contract.py` pins.
- REQ-743 also edits `conventions.md`: change only "Agent dispatch patterns".
