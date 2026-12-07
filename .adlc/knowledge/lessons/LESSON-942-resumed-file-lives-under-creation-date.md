---
id: LESSON-942
title: "A file a later step resumes or appends to lives under its creation date: search the creating launch's dated directory, not only the reader's"
component: "adlc/tools/sprint-exec"
domain: "adlc"
stack: ["python"]
concerns: ["correctness"]
tags: ["date-partitioned", "rollout", "resume", "close-out", "codex", "session-record"]
req: REQ-738
created: 2026-12-07
updated: 2026-12-07
kind: domain
evidence: "REQ-738 Phase-5 Critical finding (close-out searches only its own date's directories, tools/adlc/sprint_exec.py), fixed in 4caeb040 by passing created=self._launch_started(run); test_a_close_out_on_a_later_day_finds_the_session"
confidence: high
enforcement: test:tools/adlc/tests/test_req738_session_version.py
generalizes: []
supersedes: []
---

## What Happened

REQ-738's close-out read a Codex session's rollout under `~/.codex/sessions/YYYY/MM/DD/`, searching the dated directories for the close-out's own start and for now. `codex exec resume` appends to the rollout the session's first launch created, and that file stays in the directory for the day the session was first filed. A run approved on a later day would therefore never find its record. The guard would fail a session whose version matched, as `version-unconfirmed`. Same-day tests passed. The Phase-5 panel caught it, and a test that backdates the rollout three days now covers it.

## Lesson

When a step resumes, appends to or re-reads a file that an earlier launch created in a date-partitioned store, search the dated directory of the **creating** launch's start, alongside the reader's own instants. Keep two timestamps apart: the creation time locates the file, and the current step's start is the floor its fresh write must clear. Store the creating launch's start in the run record (here `exec.launchStarted`), so a later supervisor process can still find it. A partition key derived from "now" is a bet that the step runs on the same day.

## Why It Matters

The failure is a false refusal that appears only across midnight or a weekend approval, so a same-day suite never shows it. In a guard that fails closed it looks like correct strictness, and an operator learns to distrust the guard.

## Applies When

Reading any per-launch file stored under a date-derived path (`YYYY/MM/DD`, a dated log or rollout directory, a dated bucket prefix) from a later step: a resume, a close-out, an approval or a retry. Also when the writer's time zone may differ from the reader's. The same search must cover each zone's date of the instant.
