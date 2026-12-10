---
id: LESSON-949
title: "A value scrubbed from a fixture comes back through a test that pins it: grep the whole tree for it"
component: "adlc/tests"
domain: "adlc"
stack: ["python", "git"]
concerns: ["security", "privacy", "testing"]
tags: ["scrub", "fixture", "redaction", "run-tag", "test-literal", "capture", "leak", "e2e"]
req: REQ-662
created: 2026-12-10
updated: 2026-12-10
kind: domain
evidence: "REQ-662 stage 3, PR #423. The live script's scrub replaced the recorded run's tag (a hash of the run directory's path, which names the operator) with <run-tag> in tools/adlc/tests/fixtures/exec-output/antigravity-exec-transcript.1.5.27.jsonl. The Phase-5 fix pass that added the send tag then wrote the same 32-hex value as RUN_TAG in tools/adlc/tests/test_denial_record.py:31 and tools/adlc/tests/test_exec_prompt.py:288. The security re-verify found it (finding class scrubbed-value-recommitted-in-test), and the final fix pass replaced it with a made-up value; the squashed commit dad6c92 carries no copy."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

A real `agy` run's captures were committed as fixtures. The run tag in them is a hash of a path under the operator's home, so the live script's scrub swapped it for a placeholder. A later fix pass needed a 32-hex tag in two unit tests and copied the one it had at hand, the real one from the run, as a literal. The fixture was clean and the tree was not. A security re-verify caught it before merge.

## Lesson

A scrub covers the files it runs on, not the repository. When a value is scrubbed because it identifies someone, search the whole tree for it (`git grep -F '<value>'`), on the branch, before the branch merges, and again after any later pass that touched tests. A test that needs a value of that shape gets a made-up one (`"0123456789abcdef" * 2`), never one copied from a capture. Where a squash merge is the rule, a copy that lived only in branch commits is dropped from main, but the branch itself keeps it until it is deleted.

## Why It Matters

The scrub's own leak check passes, because it only reads the outputs it kept. Nothing else in the suite looks for the value, so a test literal carries it to main unnoticed, and from there to every clone.

## Applies When

Committing captures from a real run (transcripts, logs, recorded stdout), scrubbing a token, path, hash or account name out of them, or writing a test that needs a value shaped like one of those.
