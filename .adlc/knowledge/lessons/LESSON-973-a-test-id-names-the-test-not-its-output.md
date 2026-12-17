---
id: LESSON-973
title: "A test ID must name the test, not what it printed: check an ID rule by diffing two runs of the same code"
component: "tools/adlc"
domain: "adlc"
stack: ["python", "shell"]
concerns: ["correctness", "verification", "test-gate"]
tags: ["test-baseline", "test-id", "run-sh", "mktemp", "full-suite-gate", "false-failure", "bug-337"]
req: BUG-337
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "0f0f553 (BUG-337, PR #470): tools/adlc/test_baseline.py parse_run_sh took a run-sh ID from the whole text after FAIL:, so diagnostics holding a /tmp/idalloc.* path changed the ID every run. Two partials/tests/run.sh runs of unchanged main @ 15c8937, diffed as base and branch, gave 33 NEW under the old rule (REQ-747's count) and 0 NEW / 155 still under runsh_check_name; tools/adlc/tests/test_test_baseline_diff.py::test_bug337_runsh_failure_with_a_tmp_path_is_still_not_new failed (assert 1 == 0) before the fix and passed after."
confidence: high
enforcement: "test:tools/adlc/tests/test_test_baseline_select.py"
generalizes: []
supersedes: []
---

## What Happened

REQ-743's test baseline compares failing test IDs between the base and the branch. Its
run-sh parser used a harness line's whole text as the ID, but the harnesses print a
check's name and its diagnostics on one line, with no separator. `check()` prints
`<name> (= <actual>)` on a pass and `<name> (expected '<want>', got '<actual>')` on a
failure. A failure whose `got` held a `mktemp` path therefore had a new ID on every run.
REQ-747's gate reported 33 pre-existing failures as `NEW`. Because a check's pass and
failure lines never matched, a fixed check never read `fixed` either. The parser's unit
test used hand-written lines (`PASS: one`, `FAIL: two`) with no diagnostics, so none of
this showed.

## Lesson

A test ID has to be built from the test's name only, never from what the test printed.
Before trusting an ID rule, run the real suite twice on the same unchanged code and
compare the two runs as if they were base and branch. Every ID that appears in one run
and not the other is a rule bug: `NEW` and `IDs not in both runs` must both be zero, or
explained by the harness itself. Then check that the rule doesn't merge distinct checks,
by counting the names that map to one ID. When the output format has no separator, cut
at a whitelist of diagnostic openers instead of the first `(`. Mask temp paths that
appear inside the name.

## Why It Matters

A per-run ID turns every pre-existing failure into a new one. A gate that sends a run
back for new failures then blocks branches that changed nothing near the test, and the
usual workaround (fixing the environment so the test passes) hides the bug instead of
fixing it.

## Applies When

Writing or changing a parser that turns test-runner output into IDs to compare across
runs: a baseline, a flake tracker, a quarantine list, a "new failures only" gate. This
applies especially to shell harnesses and other free-text formats, where the name and
the message share a line.
