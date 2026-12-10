---
id: LESSON-950
title: "A \"nothing exists\" check needs something to look for: over an empty list it answers yes for ever"
component: "adlc/doctor"
domain: "adlc"
stack: ["python"]
concerns: ["correctness"]
tags: [doctor, nothing-rendered, vacuous-truth, empty-set, skip-rule, render-currency, bug-320]
req: REQ-658
created: 2026-12-10
updated: 2026-12-10
kind: domain
evidence: "BUG-320: tools/adlc/tests/test_harness_framework.py::test_doctor_render_currency read [SKIP] render-currency:claude instead of [PASS] once harness_doctor.nothing_rendered lost its schema gate, and passed again with the bool(paths) guard"
confidence: high
enforcement: test:tools/adlc/tests/test_harness_framework.py
generalizes: []
supersedes: []
---

## What Happened

BUG-320 extended the doctor's "nothing rendered" SKIP from schema 4 adapters to every adapter. `nothing_rendered` was `not any(os.path.exists(p) for p in paths)`. Claude Code's adapter renders no user-level file, because its agents and skills are mounts, so `paths` was empty, `any([])` was False, and the function answered "nothing rendered" on every machine. `render-currency:claude` turned from PASS into a permanent SKIP: a check that could never fail again. The schema gate had been hiding this, because Claude's adapter is schema 1. The fix answers yes only when there is at least one path: `bool(paths) and not any(...)`.

## Lesson

When a check skips because "none of X exists", require X to be non-empty first. Over an empty list, "none exists" is vacuously true, so the check skips for ever and silently stops judging anything. Whenever a gate that kept some cases out of such a rule is widened, list the cases it now reaches and ask which of them has nothing to look for.

## Why It Matters

A skip reads as benign in a verdict line: `OK (1 pass, 0 fail, 1 skip)` gives no hint that one check can no longer fail. Only a test that pinned PASS for the empty case caught it.

## Applies When

Writing or widening a SKIP, short-circuit or "not set up yet" rule computed from the absence of files, rows, records or entries. Above all when the rule is extended to inputs it was not written for, such as another adapter, tenant or platform, where the list of things to check can be empty.
