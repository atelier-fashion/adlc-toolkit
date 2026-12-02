---
id: LESSON-925
title: "Before giving an unroutable prose step a route, find what reads its result in that mode: when the reader is excised, drop the step and pin that premise in a test"
component: "adlc/tools/adlc/exec-prompt"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["exec-prompt", "close-out", "prose-command", "fence-census", "skill-flag", "telemetry", "codex", "sprint-exec", "test-guard"]
req: BUG-303
created: 2026-12-01
updated: 2026-12-01
kind: process
evidence: "BUG-303, fixed in 5202631 (PR #367). wrapup/SKILL.md:198 told an exec close-out to run skill-flag.sh mark \"$flag\" jsonl \"\"; the only reader of jsonl is wrapup/SKILL.md#7, which both harness/*/exec-fence-census.json goldens excise for the close-out. tools/adlc/tests/test_bug303_closeout_skill_flag_step.py failed 3 of 4 on the unfixed tree (the mark still in the prompt) and passes 4 of 4 with exec_prompt.CLOSEOUT_FLAG_PAIR; its premise case, test_bug303_nothing_under_exec_reads_the_mark_the_close_out_drops, passed on both trees."
confidence: high
enforcement: test:tools/adlc/tests/test_bug303_closeout_skill_flag_step.py
generalizes: [LESSON-920]
supersedes: []
---

## What Happened

Codex launch 14's close-out met a prose instruction to mark the skill flag's `jsonl` empty. It
had no flag and no way to set `$DELEGATE_TOOLS`, so it made a flag file and ran
`skill-flag.sh` outside any fence. The obvious fix was a route: have the engine create the flag
and name it in the prompt. That would still have needed a new fence in `wrapup/SKILL.md`, which
would renumber both census goldens, because only a fence can source the partial. Tracing the
value showed that under exec nothing reads it. The one fence that reads `jsonl` back is
excised with transcript discovery, and the telemetry resolver never reads it. So the exec
rewrite dropped the sentence, and a test now fails if any `jsonl` reader is ever routed to run
under exec.

## Lesson

When an exec prompt carries a step the session cannot run, ask first what reads its output in
this mode, before choosing between a route and having the engine state the answer. Under a
mode that excises fences, the step's only consumer is often among the excised ones. In that
case the step is dead weight: drop it in the mode's rewrite, keep it in the skill for the
modes that still read it, and write the "nothing reads it" premise as its own test against the
census, so that routing the reader back in later fails loudly instead of silently losing the
value.

## Applies When

Rewriting a skill's prose for an exec prompt (`exec_prompt._CLOSEOUT_PAIRS`, the pipeline
pairs), deciding whether a step the session cannot run needs a fence or an engine
hand-off, and building REQ-726 AC-7's list of commands asked for outside a fence.
