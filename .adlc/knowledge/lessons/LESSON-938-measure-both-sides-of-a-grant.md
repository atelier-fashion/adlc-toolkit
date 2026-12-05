---
id: LESSON-938
title: "Measure both sides of a permission grant before shipping it: that it admits what you want, and what else it opens"
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml", "copilot-cli"]
concerns: ["security", "verification", "usability"]
tags: ["read-grant", "add-dir", "read-allow", "copilot", "probe", "grant-widening", "no-op-allow"]
req: REQ-736
created: 2026-12-04
updated: 2026-12-04
kind: domain
evidence: "BUG-314 (read allows shipped resolved without a live run, reopened when REQ-736 measured them a no-op); REQ-736 read-root rows in .adlc/research/harness-probes/copilot.json, Copilot CLI 1.0.119: add-dir-shell-write pass against its control shell-write-no-add-dir fail; merged in 61de681; test tools/adlc/tests/test_harness_copilot_render.py::test_add_dir_grant_needs_the_file_write_refused"
confidence: high
enforcement: test:tools/adlc/tests/test_harness_copilot_render.py
generalizes: []
supersedes: []
---

## What Happened

To stop Copilot's read prompts for skill companion files, REQ-732 put `read(<dir>/**)` allows
on the printed line, and BUG-314 added a second spelling through the skills view. Both shipped
on reasoning about path spellings, marked "not verified on a live run". REQ-736 measured them:
no read rule admitted any read outside Copilot's allowed directories, so every allow was a
no-op. The one mechanism that did admit the reads, `--add-dir`, also let the line's `cp`
allow write into the granted directory (`add-dir-shell-write` `pass`), and without the grant
the same `cp` was refused (`shell-write-no-add-dir` `fail`). The line now grants no reads.

## Lesson

A grant has two sides, and each needs its own measured row before the grant ships:

- **Admits:** a row that asks the exact access the grant is for, by the spelling the harness
  will see, against a baseline with no grant that reads `fail`. A grant nobody has seen admit
  anything is a guess, however sound the path reasoning.
- **Opens:** a row per thing the grant must not widen, here a write by each allowed writer
  into the granted place, each with a no-grant control. A directory grant on a harness that
  gates shell writes by path is a write grant for every path-gated allow.

Make the renderer refuse the grant unless the committed rows read that way
(`read_grant_problem`), so a re-probe that flips a row takes the grant off by itself.

## Why It Matters

The no-op allows cost two releases of "fixed" prompts that never stopped. The working grant
would have made the toolkit clone writable to every allowed shell command, a fail-open hidden
inside a usability fix, and invisible to tests, because a read that works is the expected
result.

## Applies When

Adding any allow, directory grant or trust setting to a harness line to quiet prompts or admit
an access: read rules, `--add-dir`, trusted folders, sandbox exemptions. Above all, when the
fix is argued from documentation or path spelling rather than a probe row, or when the grant
names a directory that other allows can also reach.
