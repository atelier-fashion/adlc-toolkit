---
id: LESSON-969
title: "A recorder that redacts what it stores does not cover the prompts built from the same object: hand every leaf the recorder's stored form, through a ported reducer held equal by a parity test"
component: "workflows/sprint"
domain: "adlc"
stack: ["javascript", "python"]
concerns: ["security", "privacy", "prompt-injection"]
tags: ["redaction", "workflow-engine", "adversary", "spec-attack", "prompt", "journal", "parity-test", "idempotence"]
req: BUG-335
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "BUG-335, PR #455 (squash 6f9afc5). workflows/tests/helpers.test.js 'BUG-335: no credential the adversary writes, in any field, reaches another prompt' failed on 9e7e708 with 'REQ-9 phase1-adversary-record carries aaaa…' and passed with attackStoredReply in attackRecordPrompt and attackPlanPrompt. tools/delegate/tests/test_spec_attack.py::test_workflow_prose_parity first failed its idempotence assertion: _prose cut a [REDACTED] marker at 1500 characters, and a second _prose turned '[REDACTED' into 'REDACTED'."
confidence: high
enforcement: "test:workflows/tests/helpers.test.js"
generalizes: [LESSON-917]
supersedes: []
---

## What Happened

`attackReply` kept the adversary's free text whole on purpose, because
`spec_attack.py record` redacts and cuts what it stores. But the workflow engine built
the record, plan and fix leaves' prompts from the same in-memory object, so a credential
the adversary quoted reached three shell-capable prompts and the workflow journal raw.
The record leaf could not simply redact its input: the input had to stay a reply `record`
accepts, and lose nothing `record` keeps. The fix sends every leaf the reply in the form
`record` stores it, through JS ports of `_free` and `_prose` held equal by a Python
parity test.

## Lesson

A redaction at the store protects the store, not every other consumer of the object it
was given. When model-written text feeds both a recorder and other prompts, sanitize at
each prompt boundary too. The safest input to hand the recorder's own leaf is the form
the recorder stores: compute it with a port of the recorder's reducer, pin the port to
the original with a parity test, and check that the recorder accepts the reduced input
and stores the same thing again. That makes "the prompt carries nothing the store does
not" a tested property, not a hope. Test the reducer for idempotence on inputs that
reach the cut: a cut can split a redaction marker, and a second pass then changes it.

## Why It Matters

The journal and the prompts of leaves that run shell commands are a wider path than the
state file. LESSON-917 says to census the whole surface. This lesson adds the case where
another component's sanitizer looks like it covers the surface, and the way to hand data
over without losing what that component needs.

## Applies When

- A workflow or pipeline passes model output to a recording tool that redacts, and also
  embeds the same object in another agent's prompt or a journal.
- Writing a JS (or other-language) port of a Python sanitizer: add the parity test, and
  run the idempotence check with inputs longer than the cut.
