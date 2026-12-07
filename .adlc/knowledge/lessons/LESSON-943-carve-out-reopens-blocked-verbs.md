---
id: LESSON-943
title: "A carve-out that keeps a refused run alive as blocked reopens every verb blocked allows: the refusal has to travel with the run, checked where each of those verbs acts"
component: "adlc/sprint-exec"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "security", "unattended"]
tags: ["exec-engine", "carve-out", "terminal-state", "blocked", "answer", "relaunch", "rebase", "session-version", "straggler"]
req: REQ-738
created: 2026-12-07
updated: 2026-12-07
kind: domain
evidence: "BUG-319: REQ-738 BR-5 ends a version-moved run failed, except that a surviving straggler leaves it blocked, and _block issued an answer token that answer() and _relaunch() honoured without reading exec.sessionVersion. tools/adlc/tests/test_req738_session_version.py::test_an_answer_after_a_straggler_is_held_to_the_moved_version failed with `DID NOT RAISE <class 'sprint_exec.Refused'>` before the fix and passes after it; ::test_a_rebase_never_carries_a_moved_session_forward failed with `assert [('REQ-901', 'REQ-902')] == []` with the _rebase_held check disabled. Fixed in 2778e4c (#410)."
confidence: high
enforcement: test:tools/adlc/tests/test_req738_session_version.py
generalizes: []
supersedes: []
---

## What Happened

REQ-738 made the exec engine end a run `failed` when a Codex session ran on a version its verdict did not check, so no further launch could build on that session. One exception kept such a run `blocked` instead: a straggler process still alive, which a person should see. The exception reused the ordinary `_block`, and `blocked` is the state `answer` relaunches from and the post-merge pass rebases. Neither of those read the version result again, so the exception quietly restored both ways out that the `failed` outcome had closed. The Phase 5 panel saw it and deferred it as Minor. BUG-319 fixed it.

## Lesson

When a rule says "end the run, except in case X, where it stays in an ordinary waiting state":

- **List every verb the waiting state admits**, not only the one the exception was written for. Here `blocked` admits `answer`, the post-merge rebase and relaunch, and `abort`. Only `abort` is safe on a run whose work is distrusted.
- **Store the refusal on the run, and check it inside each of those verbs**, at the point where they act: before the relaunch's gate, and before a rebase that would force-push. A note in the run's text does not stop anything.
- **Keep the safe exit open and name it in the refusal.** Here that is `abort`, so a person who meets the refusal knows the next step.
- **Test the exception with the follow-up verb**, not just the state it leaves. REQ-738's straggler test checked only "the run is `blocked` and the note is there", and it passed while `answer` still went through.

## Why It Matters

An exception to a terminal outcome looks like a narrow, harmless change, and its tests pass because they check the state, not what can happen next from it. Every verb the waiting state allows becomes a way back to the behaviour the rule forbade. In an unattended engine that way back is a relaunch or a force-push built on work the run had already decided not to trust.

## Applies When

- A guard ends a run or task in a terminal state, with a carve-out that leaves it in a resumable one (`blocked`, `held`, `awaiting`).
- Operator verbs or background passes (answer, approve, resume, retry, rebase) act on that resumable state.
- Reviewing a fix that adds "except when …" to a fail-closed rule.
