---
id: LESSON-977
title: "Run a multi-hour full-suite gate detached, and wait on the gate's own pid"
component: "adlc/proceed-phase5"
domain: "adlc"
stack: ["bash", "claude-code"]
concerns: ["reliability", "long-running-jobs"]
tags: ["full-suite-gate", "background-task", "setsid", "time-limit", "waiter"]
req: REQ-749
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "REQ-750's full-suite gate, started as a harness background task, was stopped at the 2-hour limit with no verdict; REQ-749's gate at f15d087, started with setsid nohup (parent pid 1), ran past 2 hours to its verdict while only its waiter was stopped"
confidence: medium
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

In this checkout, `test_baseline.py gate` runs every suite on both the merge base and the
branch. `tools/adlc` alone takes about 70 minutes per side, so the gate needs 2.5 to 3
hours. On the same day, two pipelines ran it:

- **REQ-750** started its gate as a harness background task. The harness stopped it at
  the 2-hour background limit, before it gave a verdict.
- **REQ-749** started its gate with `setsid nohup python3 -E tools/adlc/test_baseline.py gate … > gate.out 2>&1 &`.
  Its parent pid was 1, outside the harness's task tree. The background waiter that
  polled `kill -0 <pid>` was stopped at 2 hours, but the gate kept running. A second
  waiter picked up the verdict at 04:26 UTC, 2h46m after the start.

The first REQ-749 waiter returned at once. It had watched `$!`, which after
`setsid … &` is the pid of the short-lived `setsid` launcher, not the gate. The gate's
real pid had to be found with `ps`.

## Lesson

Start a gate that can outlast the harness's background limit detached: `setsid nohup`,
with output sent to a file. Then find the gate's own pid with
`ps -eo pid,ppid,cmd | grep test_baseline`, not with `$!`. Wait on that pid from a
background waiter, and re-arm the waiter when the limit stops it. Never re-arm by
restarting the gate. When a gate does die, check whether the merge-base baseline was
cached before rerunning both sides.

## Why It Matters

A gate stopped at the limit leaves no verdict and costs the 2 hours it ran. Rerunning it
the same way fails again at the same point. A waiter on the wrong pid reports "done" at
once, and a runner that believes it reads a gate output file that is still being
written.

## Applies When

A `/proceed` Phase-5 full-suite gate, or any test run expected to take longer than the
harness's background-task limit (2 hours in Claude Code cloud sessions). The repository
must be large enough that one suite takes about an hour per side, as `tools/adlc` does
here.
