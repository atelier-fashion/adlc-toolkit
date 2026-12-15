---
id: TASK-361
title: "The arbiter agent's spec mode for Phase-1 declines"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Teach `agents/arbiter.md` to judge proposed declines of spec findings (architecture
"Agent", ADR-4), without changing what it does in Phase 5.

## Files to Create/Modify

- `agents/arbiter.md` — a **Phase 1: spec findings** section: the spec-mode scope (`mode: "spec"`, refs `A…`), what to read, the question it answers, the citation grammar applied to the spec and the files it names, and `downgraded` not used in this mode
- `tools/lint-skills/tests/test_arbiter_skill_text.py` — cases for the new section, and that the pinned phrases are unchanged

## Acceptance Criteria

- [ ] The pinned phrases stay byte for byte: "**The Phase-5 LessonSet**", "This file is never run inline.", `tools: Read, Grep, Glob`, and the finding-class block
- [ ] The new section names the spec-mode scope fields `spec_attack.py scope` prints (TASK-359) and the reply contract `spec_attack.py judge` reads
- [ ] `render-parity` and the `agents.json` digest test pass with the goldens unchanged: they record only the `tools:` line and Codex's `restraint`, so `RESTRAINT_SENTENCE` stays in the file

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_arbiter_spec_mode_section` | no |
| AC-3 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_arbiter_pinned_phrases_unchanged` | yes |

## Technical Notes

- The workflow engine's spec-mode schema is TASK-365's; this task changes only the agent's text.
- The section is data for a fresh agent: it adds no tool and no finding.
