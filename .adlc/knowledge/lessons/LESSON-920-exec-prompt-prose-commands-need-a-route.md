---
id: LESSON-920
title: "An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place"
component: "adlc/tools/adlc/exec-prompt"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["exec-prompt", "close-out", "fence-census", "prose-command", "forge", "precondition", "run-evidence", "codex", "sprint-exec"]
req: BUG-300
created: 2026-12-01
updated: 2026-12-01
kind: process
evidence: "BUG-300, fixed in 4737eb2 (PR #354). Launch 13 of .adlc/research/harness-probes/codex-exec-manual.md (fact 17): the close-out prompt carried wrapup/SKILL.md:50's prose 'adlc_forge_pr_view <prUrl> --fields state,mergedAt, sourcing partials/forge.sh in the same fence'. No fence id existed for it, and the session ended blocked with nothing changed. Its RUN EVIDENCE said only '<url>, merge commit <sha>', and the session judged that 'not the forge check the instructions require'. tools/adlc/tests/test_bug300_closeout_precondition_read.py failed on the unfixed tree ('adlc_forge_pr_view' not in the prompt; 2 merges where 1 was expected) and passes with the engine's read stated per PR."
confidence: medium
enforcement: test:tools/adlc/tests/test_bug300_closeout_precondition_read.py
generalizes: []
supersedes: []
---

## What Happened

The exec close-out prompt is cut from `wrapup/SKILL.md` and rewritten pair by pair. The fence
census checks that every fence in it has a route, so nothing unrouted can reach a session. Rule
1's precondition, a forge read, was a sentence in the text, not a fence, so the census never
looked at it. A Codex session met it, found no way to run it, refused to improvise, and blocked
with nothing changed. The engine had made the same read one second earlier. The prompt
reported only the engine's conclusion, "merged, commit X", and the session did not accept that
in place of the check its rule named.

## Lesson

When a prompt for an unattended session is built from a skill, read the text it delivers for
commands written as prose, not only for fences: a sentence telling the model to run something
is an instruction too, and the census cannot route it. For each one, choose:

- move it into a fence that routes;
- remove it from the prompt; or
- when the engine has already done it, state the read in the prompt: what was read, and what
  it returned.

A careful model will not take a bare conclusion in place of a check its rules require. A
stated read lets it go on. Have the engine refuse to launch when that read is missing.

## Applies When

Adding or changing a rewrite in `tools/adlc/exec_prompt.py`, or a section the exec file set
delivers. Writing a precondition or verification step into a skill that an exec session will
read. Deciding whether a REQ-726 BR-10 command needs a fence, an exit, or nothing.
