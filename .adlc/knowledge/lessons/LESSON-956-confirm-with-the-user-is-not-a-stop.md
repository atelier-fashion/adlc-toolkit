---
id: LESSON-956
title: "\"Confirm with the user\" is not a stop: write a confirmation as stop, ask, wait, and what nothing happens before the answer"
component: "adlc/init"
domain: "adlc"
stack: ["markdown"]
concerns: ["process", "onboarding"]
tags: [init, confirmation, skill-wording, halt, sibling-repos, quickstart, bug-328]
req: ""
created: 2026-12-11
updated: 2026-12-11
kind: process
evidence: "BUG-328: on 6.0.0 (2026-12-11) /adlc:init wrote .adlc/ from README.md with no confirmation and decided the sibling-repos question itself; on ff32e3b the same headless /adlc:init on the Mac mini ended turn 1 with both questions and no .adlc/ directory, and wrote the setup only after the turn-2 answer"
confidence: high
enforcement: test:tools/adlc/tests/test_bug328_init_asks_its_questions.py
generalizes: []
supersedes: []
---

## What Happened

`init/SKILL.md` Step 2 said "extract this info automatically and confirm with the user instead of asking", and Step 9 said "Ask the user" whether there were sibling repos, after Steps 3–8 had written everything. A run on 6.0.0 asked neither: it took the README as confirmed and answered the sibling question from the repo. The fix rewrote Step 2 as an explicit stop, one message with both questions, "write nothing under `.adlc/` until it comes", plus a non-interactive arm. The re-run stopped exactly there.

## Lesson

In a skill, a confirmation the model must not skip needs four things: the word stop or wait, what to show, what must not happen until the answer, and what a run with no one to answer does instead. "Confirm with the user" or "ask the user" alone reads as optional, above all when the model already holds a plausible answer. Put the question before the first write, not after it, and ask related questions in the same stop.

## Why It Matters

A skipped question looks like success: the run finishes and its output is plausible. The quickstart told readers to wait for a question that never came.

## Applies When

Writing or reviewing any skill step that needs the user's input before acting, especially one where the model can infer an answer from files it has read.
