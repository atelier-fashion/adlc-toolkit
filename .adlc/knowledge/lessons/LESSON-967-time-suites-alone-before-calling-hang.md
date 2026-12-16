---
id: LESSON-967
title: "A stalled test gate is a slow suite until a solo run says otherwise: set suite time limits from measured durations"
component: "adlc/proceed/tests"
domain: "adlc"
stack: ["python", "pytest", "git"]
concerns: ["orchestration", "reliability", "performance"]
tags: ["full-suite-gate", "timeout", "test-baseline", "slow-suite", "phase-5"]
req: REQ-743
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "REQ-743 Phase 5: `test_baseline.py diff --full` hit its caller's 7000s cap with no output and was taken for a hung test; a solo run of the tools/adlc suite then took 4194s, so the full diff (base plus branch) needed about 8400s. The first per-suite default, 1200s, would have failed every run; it was raised to 3600s (tools/adlc/test_baseline.py:307) and tools/adlc given 7200s in .adlc/config.yml:15. Merged as 0714516; test_a_suite_that_hangs_on_the_branch_fails_naming_it covers the kill path."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-743 made a full-suite test diff mandatory before Phase 6. On this repository the
first full run (`test_baseline.py diff --full`) printed nothing and hit its caller's
7000s timeout, and the session that started the run read it as a stuck test. The fix
it asked for was a per-suite time limit, and the first default chosen was 1200s. Timing
each suite on its own showed there was no hang: `tools/adlc` alone takes 4194s, and the
diff runs every suite twice (once at the base, once on the branch), about 8400s in all.
A 1200s limit would have failed every full run, and even 3600s fails `tools/adlc`, which
needed a 7200s entry in `.adlc/config.yml`.

## Lesson

When a test run stalls, time each suite on its own before calling it a hang. Run them in
parallel with `timeout` and a duration report (`pytest --durations`). Set any time limit
from those measured durations, with headroom, and let a slow suite carry its own budget
in config rather than lowering the default for everyone. A run that hits a limit must
fail and name the suite: never pass it, and never stall the gate.

Two related traps:
- A budget that a gate reads from the base commit (as `tests.*` config is) does not apply
  to the PR that adds it.
- A child that keeps the pipes open survives a plain `subprocess.run(timeout=...)`, so
  kill the whole process group (`start_new_session=True`, then `os.killpg`).

## Why It Matters

A timeout guessed below a real suite's duration turns a mandatory gate into a permanent
failure, and every pipeline on the repository stops at it. A gate with no timeout
stalls until the caller gives up instead. Both look the same to whoever started the run,
so time is spent chasing a hang that is not there.

## Applies When

A test run or gate stalls or times out; you are choosing a timeout or budget for test
suites; a gate runs suites more than once (base and branch); or a repository has suites
whose durations nobody has measured.
