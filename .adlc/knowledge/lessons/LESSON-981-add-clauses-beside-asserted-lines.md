---
id: LESSON-981
title: "Put a new clause on its own line when another REQ's test asserts the line verbatim"
component: "adlc/skill-text"
domain: "adlc"
stack: ["markdown", "pytest"]
concerns: ["maintainability", "testing"]
tags: ["skill-text", "exact-line-assertion", "proceed-skill", "text-tests"]
req: REQ-745
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "tools/lint-skills/tests/test_adversary_skill_text.py::test_pr_section_order failed on the REQ-745 branch after its Phase-6 sentence was appended to the spec attack's line in proceed/SKILL.md, and passed once the panel route's clause moved to its own line in merge commit ab412c3"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-745 had to add the panel route's binding check to the Phase-6 paragraph of
`proceed/SKILL.md`. It appended `, and the panel route's (...)` to the end of the
existing line `and the spec attack's, \`spec_attack.py\`'s \`check\` (...).` REQ-740's
`test_pr_section_order` asserts that line exactly, so it failed. REQ-745's own targeted
runs did not include `tools/lint-skills/tests/test_adversary_skill_text.py`, and the
failure surfaced only in the targeted run after merging main. Moving the new clause to its
own sentence on its own line (`So must the panel route's \`check\` (...).`) fixed it
without touching REQ-740's line.

## Lesson

Before editing a line in a skill or companion file, grep the test suites for that line's
text. If any test asserts it, leave the line as it is and add the new clause as a
separate sentence on its own line. Include every test file that quotes the edited
section in the targeted run, not only the REQ's own text tests.

## Why It Matters

Many skill-text tests assert exact lines that another REQ wrote. Appending to such a line
breaks a test the editing REQ never runs. The failure then shows up late, after a merge
with main or in someone else's run, where it looks like a conflict.

## Applies When

A REQ edits prose in `proceed/SKILL.md`, a `proceed/phases-*.md` companion or another
skill file that earlier REQs' text tests (`tools/lint-skills/tests/test_*_skill_text.py`,
`tools/adlc/tests/test_req*_text.py`) quote.
