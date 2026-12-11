---
id: LESSON-954
title: "A permission source shared across harnesses is the lowest common denominator: let each adapter add the deny spellings its own format can express"
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml"]
concerns: ["security", "permissions"]
tags: [permissions, deny-tier, ask-rules, glob, force-push, claude-adapter, harness-render, bug-326]
req: REQ-657
created: 2026-12-11
updated: 2026-12-11
kind: domain
evidence: "BUG-326: tools/adlc/tests/test_bug326_force_push_asks.py failed 18 of 29 on 57aaf02 ('no ask catches git push -f origin main') and passed 29 of 29 with harness/claude.yml project_deny; the live probe .adlc/research/harness-probes/bug-326-force-push-asks.md read 'ran' for rows A-D and F under the old asks and 'refused, 1 denial' under the new ones on claude 2.1.345"
confidence: high
enforcement: test:tools/adlc/tests/test_bug326_force_push_asks.py
generalizes: []
supersedes: []
---

## What Happened

`templates/permissions.yml` feeds four harnesses, three of which match literal tokens, so its deny tier carries no glob and spelled the force-push deny as two exact commands. On Claude Code that rendered `Bash(git push --force)` and `Bash(git push -f)` beside the routine `Bash(git push:*)`, and `git push -f origin main` ran with no prompt. The gap was declared (`residual:exact-deny`) and grandfathered, so every render reported it and nobody closed it, although Claude reads a `*` inside an exact-form rule as a glob over spaces (BUG-269). BUG-326 added an adapter-level `project_deny` list rendered in Claude's exact form.

## Lesson

When one source renders permissions for several harnesses, its deny tier is limited to what the weakest format can say. Give each adapter a place to add deny spellings its own format can express, validated against that format (refuse it where there is no exact or glob form), and count a rendered deny that catches a spelling as closing the residual. Probe both sides before shipping: the spellings that must now ask, and the routine ones that must still run.

## Why It Matters

A declared residual that a harness could close reads as a settled limit. Users read "force-pushing always reaches a person" in the docs, while the common spellings ran unasked.

## Applies When

Adding or reviewing a deny-tier entry in a template shared across harnesses, or accepting a `residual:*` or `deny-unsupported` verdict for one harness: check whether that harness's own format can express the missing spellings.
