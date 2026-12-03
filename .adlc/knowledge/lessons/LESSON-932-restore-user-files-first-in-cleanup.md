---
id: LESSON-932
title: "In a cleanup that puts back the user's files, run the restore first and guard every optional step after it; an unguarded extra before the restore can leave a user file edited"
component: "adlc/tools/adlc/harness-probe"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "cleanup", "user-data"]
tags: ["finally", "cleanup-order", "restore", "keep", "best-effort", "harness-probe"]
req: REQ-725
created: 2026-12-03
updated: 2026-12-03
kind: domain
evidence: "REQ-725 Phase 5 found this twice. The panel's Major 'the --keep write-back runs unguarded before the user-file restore': an OSError writing kept records back would raise out of run()'s finally and skip user_files.restore. Fixed by moving the write-back after the restore and wrapping it. Step D re-verify then found a second instance: hook payloads were also read unguarded before the restore. Both fixed in 024318d; the order is now tools/adlc/harness_probe.py:3529 (kill, restore, collect payloads, guarded write-back), covered by test_keep_holds_every_launch_and_writes_inside_the_run and test_a_record_that_stays_stops_the_run."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-725 added `--keep`, which writes each launch's records back into the kept run directory, and payload collection for hook records. Both went into `run()`'s `finally` block ahead of `user_files.restore`. That restore puts back the harness settings files the probe edited in the user's home and project. Any OSError in either new step (a full disk, a symlink at the target, an unreadable payload) would raise out of the `finally` block before the restore ran, leaving the user's settings edited. The panel caught the write-back. The fix moved it after the restore. The re-verify then found the payload read in the same position, because the first fix had moved only the step that was named.

## Lesson

In a cleanup path whose job includes putting back state the user owns, that restore is the step that must not be skipped. Run it first, right after stopping the child. Every other step is optional and runs after it: keeping records, collecting diagnostics, writing reports. Guard each optional step so its failure becomes a warning or an event, never an exception that ends the cleanup. When a review names one unguarded step before the restore, check every step in that block, not only the one named.

## Why It Matters

The failure is silent and lands on the user, not the tool: their harness settings stay pointed at a deleted sandbox until they notice. The optional steps are the ones people add later, one at a time, and each is added where it reads naturally, which is usually before the restore.

## Applies When

Adding a step to a `finally`, `trap EXIT` or teardown function that also restores files, settings or configuration the user owns. This includes extras such as `--keep`, diagnostics collection or report writing.
