---
id: LESSON-921
title: "A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks"
component: "adlc/tools/adlc/exec-prompt"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["exec-prompt", "close-out", "prose-command", "fence-census", "forge", "git-push", "chore-pr", "codex", "sprint-exec", "test-guard"]
req: BUG-301
created: 2026-12-01
updated: 2026-12-01
kind: process
evidence: "BUG-301, fixed in dcb9e6d (PR #357). BUG-300's guard, KNOWN_PROSE_FORGE_CALLS = {\"adlc_forge_pr_create\"} in tools/adlc/tests/test_bug300_closeout_precondition_read.py, matched only adlc_forge_\\w+ in the close-out prompt. Rule 5's same sentence also told the session to 'push', and harness/codex.yml makes git push inexpressible at exec, so that step had no route either, and no guard listed it. The fake harness pushed and opened the PR itself (tests/fake_harness/exec_harness.py close_out). tools/adlc/tests/test_bug301_closeout_chore_pr_by_engine.py failed 7 of 7 on the unfixed tree and passes 7 of 7 with the engine pushing the checked oid and opening the PR."
confidence: medium
enforcement: test:tools/adlc/tests/test_bug301_closeout_chore_pr_by_engine.py
generalizes: [LESSON-920]
supersedes: []
---

## What Happened

BUG-300 removed one forge read from the exec close-out prompt. It pinned the one left,
`adlc_forge_pr_create` in rule 5, as a known prose forge call, with a test that listed every
`adlc_forge_*` name in the prompt. The same sentence of rule 5 also said "push". On Codex a
plain `git push` has no exec allow, and only the runner can push, so that step was just as
impossible. The guard could not see it, because it looked for forge names and a push is not
one. The fake harness pushed and opened the PR by itself, so no test failed. The fix took both
steps away from the session: the engine checks the commit the session reports, pushes that
oid, and opens the PR.

## Lesson

When you list the commands an unattended prompt asks for that the session has no route to
run, define the list by the route that is missing, not by a family of names. Ask, per
instruction, "can this session run this here?". For a sandboxed session that includes every
network call and every write outside its working copy: forge calls, `gh`, `git push`,
`git fetch`, installs. A guard keyed on one name pattern certifies only that family, and the
blocker next to it in the same sentence passes silently.

When the engine takes over a step the session cannot do, have the session report what it
made (here, the commit), and have the engine check that report against the system of record
before acting: the branch tip, its ancestry, and then the push of that exact oid.

## Applies When

Writing or extending a test that pins what an exec prompt still asks a session to run outside
a fence. Building REQ-726 AC-7's enumeration. Moving a step from a session to the engine.
