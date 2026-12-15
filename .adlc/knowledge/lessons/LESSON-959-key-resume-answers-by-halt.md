---
id: LESSON-959
title: "A resume answer handed to every halt-prone site answers every halt: key it by the halt that asked, and test the resume with the whole engine"
component: "workflows/sprint"
domain: "adlc"
stack: ["javascript", "markdown"]
concerns: ["human-in-the-loop", "resumability", "silent-failure"]
tags: ["resume", "answers", "halt", "reflector-questions", "spec-validation", "journal-replay", "scripted-agent", "bug-331"]
req: BUG-331
created: 2026-12-15
updated: 2026-12-15
kind: process
evidence: "BUG-331: workflows/adlc-sprint.workflow.js verify() skipped the reflector halt when `hadReflectorQ && !ans`, and ans was the one args.answers[id] value every site read, so a REQ resumed past spec-validation ran on to Phase 8 with its reflector question dropped. helpers.test.js 'BUG-331: an answer to a spec-validation halt does not answer the Phase-5 reflector' failed on the unfixed engine (actual { state: 'failed', reason: 'phase8-no-pr' }, expected blocked reflector-questions) and passes after 9ea0777 (#440), which reads each site's part through answerFor(ans, token)."
confidence: high
enforcement: "test:workflows/tests/helpers.test.js"
generalizes: [LESSON-712]
supersedes: []
---

## What Happened

The `/sprint` workflow engine took one resume answer per REQ and handed it to every site that can halt: both validation gates, the Phase-5 reflector, and the close-out retry. Each site was written as if it were the only one, so each read "an answer exists" as "my halt was answered". A REQ answered at its Phase-1 validation halt went on to skip the Phase-5 reflector halt, and the Phase-1 answer went to the Phase-5 fix. The unit tests covered each site's pure inputs, never a resume that crosses two halts. A test that ran the whole engine module under a scripted `agent` reproduced the bug in a few lines.

## Lesson

- **An answer names its question.** A resume answer is a reply to one halt, so it should carry that halt's token. Each site reads only its own part, through one selector (`answerFor(ans, token)`), and a site's token should be the same expression it blocks with. A legacy unkeyed answer can keep its old meaning, but the caller should send the keyed form whenever it knows which halt it is answering.
- **Take a census of the readers (LESSON-712).** Every site that reads the answer is a site that can be misdirected, including ones with no halt of their own (here, the close-out prompt, where a keyed object would have printed `[object Object]`). Pin the census with a source test, so a new site (REQ-740's adversary) cannot read the raw value.
- **Under a replay journal, an answer that reaches a prompt changes it.** Under a positional replay cache, an answer that leaks into an earlier phase's prompt re-runs everything after it. Keyed answers keep the other sites' prompts byte-identical. The caller should accumulate keys across resumes, never drop or reword one.
- **Test halts and resumes end to end.** Run the whole engine with a scripted agent answering each leaf by its label (`runEngine` in `workflows/tests/helpers.test.js`): block, resume with the answer, and assert the next halt still fires.

## Why It Matters

A skipped halt is silent. The pipeline goes on as if the operator had been asked, and the questions it should have asked are never shown.

## Applies When

- Adding a halt, or a resume input, to the `/sprint` workflow engine or any orchestrator that resumes from a journal with operator answers.
- Writing a "skip when answered" condition: ask which question the answer was given for.
