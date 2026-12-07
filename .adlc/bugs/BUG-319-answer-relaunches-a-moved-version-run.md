---
id: BUG-319
title: "sprint-exec `answer` relaunches a run whose last session ran on a moved or unconfirmed version"
status: resolved
severity: medium
created: 2026-12-07
updated: 2026-12-07
component: "adlc/sprint-exec"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "security"]
tags: [sprint-exec, exec-engine, codex, session-version, answer, relaunch, straggler, req-738]
introduced_by: [REQ-738]
attribution: derived
---

## Description

REQ-738 BR-5 holds each Codex exec launch to the version its verdict checked: when the launch's session record names another version (`version-moved`), or none can be read (`version-unconfirmed`, BR-6), the run trusts nothing that session did, it is not left `blocked` for an `answer`, and no further launch starts for it. The one exception is a surviving straggler: a live process is a person's to see, so the run stays `blocked`, with the version note added.

That exception leaves an answer token on a run whose last session is distrusted. `Orchestrator.answer` checks the status and the token and then calls `_relaunch`, and neither reads `exec.sessionVersion`. So once the straggler is gone, a person's `answer` starts a fresh launch in the same working copy, on top of the distrusted session's commits. The relaunch's own version is read (BR-2), but the work it continues is the moved session's.

REQ-738's Phase 5 panel recorded this as findings 18 ("a straggler-blocked moved run can be answered and carry the distrusted commits") and 36 ("the launch after a straggler note is not followed to failed"), both deferred.

## Reproduction Steps

1. A Codex exec run whose session record names `cli_version` 0.174.0 while `codex --version` read 0.166.0, and a straggler that survives the sweep.
2. The run ends `blocked` with `stragglers survived the sweep` and a `version-moved` note, and the dashboard prints an answer token.
3. The straggler exits. `adlc sprint-exec answer` with that token is accepted, and a second launch starts in the same working copy.

## Expected Behavior

`answer` refuses while the run's last launch read `version-moved` or `version-unconfirmed`: the run stays `blocked`, its token unspent, no launch starts, and the refusal names the note and says to `abort` the run.

## Actual Behavior

The answer is accepted and a second launch starts.

## Environment

adlc-toolkit `main` at `81daacf`; `tools/adlc/sprint_exec.py` with the shipped `harness/codex.yml`.

## Root Cause

Prior lessons consulted:
- LESSON-930 — An integrity check of state shared with other writers needs chained readings and a check before every step that consumes the state; a fresh snapshot per launch launders whatever changed in between (score 8)
- LESSON-917 — Printing a secret on a surface makes every caller-supplied field on that surface attack surface: sanitize the whole surface, not the lines you added (score 8)
- LESSON-918 — A hand-written reader held to a real parser only on cases someone wrote has only proven those cases: generate the inputs, and keep the generator in the suite (score 8)
- LESSON-900 — A runner fence loses a bound value silently: `name=` or `for name` in a string unbinds it, and `${NAME:-default}` loses its default (score 8)
- LESSON-873 — A probe effect built from two side effects can be met by two separate commands: tie it to the admitted command's own output, and never read a refusal from a step the shell runs before the command (score 8)

REQ-738 decided the version question once, at the launch's exit (`sprint_exec.py`, the `moved` branch after `exec_exit`), and recorded it in `exec.sessionVersion`. Every outcome that branch chooses keeps BR-5's promise except the straggler one, which calls `_block` like any other blocked exit. `_block` issues an answer token, and nothing downstream reads `exec.sessionVersion` again: `answer` checks the status and the token, `_relaunch` runs the adapter gate, the prompt, the surfaces and the trust grant, and none of them asks whether the session it continues was trusted.

This is LESSON-930's failure: the check ran at one session boundary, and the steps that consume the session's work later (the `answer` relaunch, and the post-merge `_rebase_held`, which rebases and force-pushes the branch before relaunching) do not check again. The remedy is the lesson's: check before every consumer.

The note's text and the refusal reuse `read["reason"]`, which `session_record.check` builds only from a version that passed `VERSION_RE` and a checked version shown with `repr` when not printable, so nothing untrusted reaches the refusal (LESSON-917).

## Resolution

`Orchestrator._distrusted(run)` returns why no launch may follow the run's last one: its `exec.sessionVersion` is not `match` and belongs to that last launch (`launch == launches`). It is checked in two places:

- At the top of `_relaunch`, before the adapter gate. `answer` reaches it after the status and token checks and before the commit point, so a refusal leaves the run `blocked` and its token unspent, records no `answers` entry and counts no `answerRefusals`. The refusal names the result and its reason and says to end the run with `adlc sprint-exec abort <REQ>`.
- In `_rebase_held`, under the lock, before the rebase and its force-push, which would otherwise publish the distrusted commits on a new base. It says `manual resume needed` with the same reason and returns.

A run whose last launch matched, or an adapter that declares no `session_record`, is unaffected.

Also in this change, not part of the bug: `test_a_record_written_after_the_exit_is_read` read with the engine's 2 s bound while its writer waits 1 s, about a second of slack on a loaded machine (REQ-738 Phase 5 finding 22). The test now wraps `srec.check` with a 15 s bound; the read stops at the first look that finds the file, so it costs nothing when the file comes in time.

## Files Changed

- `tools/adlc/sprint_exec.py` — `_distrusted`, checked in `_relaunch` and `_rebase_held`.
- `tools/adlc/tests/test_req738_session_version.py` — `test_an_answer_after_a_straggler_is_held_to_the_moved_version` and `test_a_rebase_never_carries_a_moved_session_forward`, each with its matching-version benign case; the late-write test's 15 s bound.
- `README.md` — the session-version row says an `answer` and a rebase refuse a straggler-blocked moved run.
- `.adlc/bugs/BUG-319-answer-relaunches-a-moved-version-run.md` — this report.

## Regression Test

Regression tests: off for this project (no `.adlc/config.yml`). A contrast was still run:

- `python3 -m pytest tools/adlc/tests/test_req738_session_version.py -k answer_after_a_straggler` without the fix: the moved case fails, `Failed: DID NOT RAISE <class 'sprint_exec.Refused'>`; the matching case passes. With the fix: both pass.
- `-k rebase_never` with the `_rebase_held` check disabled: `AssertionError: assert [('REQ-901', 'REQ-902')] == []`. With it: both pass.

## Deployment

Merged into `main` as `2778e4c` ([atelier-fashion/adlc-toolkit#410](https://github.com/atelier-fashion/adlc-toolkit/pull/410)) on 2026-12-07. The toolkit has no deploy target: the fix reaches a machine when its install is updated from `main`.

## Lessons

- LESSON-943: a carve-out that keeps a refused run alive as `blocked` reopens every verb `blocked` allows.
