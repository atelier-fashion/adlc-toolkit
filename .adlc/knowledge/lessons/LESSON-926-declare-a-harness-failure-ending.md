---
id: LESSON-926
title: "A streamed harness can end a turn on a failure event instead of the success one: declare that ending as whole, read is_error from which event came last, and take the harness's message from that event"
component: "adlc/exec-adapter"
domain: "adlc"
stack: ["python", "yaml"]
concerns: ["operability", "harness-agnostic"]
tags: ["exec-adapter", "jsonl-stream", "terminal-event", "turn-failed", "is-error", "parse-result", "codex", "harness-message"]
req: BUG-309
created: 2026-12-02
updated: 2026-12-02
kind: domain
evidence: "BUG-309, commit 621005f (PR #372). On the unfixed tree tools/adlc/tests/test_bug309_codex_turn_failed.py failed 8 of 8: parse_result read the turn.failed stream as 'the stream has no turn.completed event: it was truncated' (exec_adapter._jsonl_events whole only on terminal_event), is_error stayed None, and the close-out reason read 'the resumed session ended None, rc 1' (codex-exec-manual.md fact 16). It passes 8 of 8 once the codex output block declares failed_event: turn.failed and error_message: {event: turn.failed, key: error.message}."
confidence: high
enforcement: test:tools/adlc/tests/test_bug309_codex_turn_failed.py
generalizes: []
supersedes: []
---

## What Happened

REQ-662's jsonl-stream output spec had one way for a stream to be whole, its `terminal_event`, and read `is_error` as a key path to a value. Codex has no such value. When Codex ends a turn itself, for example on a usage limit, the stream's last events are `error` and `turn.failed`, and the event type is itself the failure. The adapter declared only `turn.completed`, so the parser read a whole failed turn as a truncated stream. `is_error` stayed None, BUG-305's branch that names the harness's message never fired, and the operator saw a parse failure and no reason.

Reading the text would not have helped. Under `source: file` the text is the `-o` last-message file, and Codex writes that file empty on a failed turn.

## Lesson

When an adapter reads a streamed harness, ask how the harness ends a turn it refuses, as well as how it ends a turn that succeeds. If the refusal is its own event type, declare it beside the success event as a second whole ending, and take `is_error` from whichever of the two came last. Read the harness's message from that event into its own field, never from the model's final message, which may be empty or may be the model's half-finished account. Every other shape stays strict: a refusal event with no ending, a cut line, or a missing result file is still a parse failure.

## Why It Matters

Without this, the one case where the operator most needs the harness's reason (a quota, a limit, a refusal) shows up as "did not parse". It looks like an engine bug, the run is not blocked on its real cause, and the dashboard gives nothing to act on. A fake harness that prints only the success shape cannot catch it, so the fake needs the failure shape too.

## Applies When

- You are writing or extending an exec adapter's `output` block for a harness that streams events (`format: jsonl-stream`).
- A harness's failure is an event type rather than a boolean field, or its result file is empty on failure.
- You are adding a fake-harness profile: give it the harness's failure ending as well as its success ending.
