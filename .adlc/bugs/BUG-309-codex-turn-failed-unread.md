---
id: BUG-309
title: "A Codex turn the harness ends with turn.failed shows a parse failure, not Codex's message"
status: resolved
severity: medium
created: 2026-12-02
updated: 2026-12-02
component: "adlc/exec-adapter"
domain: "exec"
stack: ["python", "yaml"]
concerns: ["operability"]
tags: [exec-adapter, codex, jsonl-stream, turn-failed, is-error, parse-result, close-out, usage-limit]
introduced_by: [REQ-662]
attribution: derived
---

## Description

When `codex exec` ends a turn itself, for example on a plan's usage limit, its `--json`
stream ends with an `error` event and a `turn.failed` event, each carrying Codex's message.
The Codex adapter's `output` block declares only `thread.started` and `turn.completed`, so
the parser reads neither event. The stream has no `turn.completed`, so it parses as
truncated, and the result has no `is_error`. BUG-305's engine branch, which blocks the run on
the harness's own message, never fires for Codex: the operator sees a parse failure and no
reason.

Recorded in `.adlc/research/harness-probes/codex-exec-manual.md`, fact 16 (launch 12's
close-out, `codex-cli 0.166.0`): `REQ-900 close-out: failed — the resumed session ended None,
rc 1`. BUG-305's resolution names this as the Codex follow-up.

## Reproduction Steps

1. Run a REQ with `adlc sprint-exec run --harness codex` (or reach its close-out).
2. Codex ends the turn on the account's usage limit: stdout ends
   `{"type":"error","message":"<why>"}` then `{"type":"turn.failed","error":{"message":"<why>"}}`,
   the `-o` file is empty, and the process exits 1.

## Expected Behavior

As on Claude since BUG-305: a launch ends `blocked` on `launch N: the harness ended the turn
with an error: <Codex's message>`, and a close-out's reason reads `the harness ended the
resumed session with an error, rc 1: <Codex's message>`.

## Actual Behavior

`parse_result` returns `is_error: None`, an empty text and the parse error `the stream has no
turn.completed event: it was truncated`. A launch ends `failed` (`other`) with that parse note
and an empty last message; a close-out reads `the resumed session ended None, rc 1`. Codex's
message is on disk in the stream log and nowhere on the dashboard.

## Environment

- Platform: macOS, `codex-cli 0.166.0`
- Version: `main` at `4547503`, BUG-305 (PR #364) merged

## Root Cause

Prior lessons consulted:
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 3)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks (score 3)
- LESSON-925 — Before giving an unroutable prose step a route, find what reads its result in that mode: when the reader is excised, drop the step and pin that premise in a test (score 3)
- LESSON-887 — On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval: render only what has to leave (score 3)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 2)

None of the five describes this failure. LESSON-847 and LESSON-902, which BUG-305 consulted,
apply to the remedy: the harness's own record is read from what the harness wrote, never from
the model's text, and it is shown beside the session's account.

The jsonl-stream output spec (`harness_adapter._exec_output`, REQ-662 ADR-6) has one way for a
stream to be whole, `terminal_event`, and reads every field as `{event, key}`. `is_error` is a
key path to a value, and Codex's failure has no boolean key: the failure is the event itself.
So nothing in the spec can say "a stream that ends with `turn.failed` is whole, and it means
the harness ended the turn", and nothing names where the harness's message is. With only
`turn.completed` declared, `_jsonl_events` reads a failed turn as a truncated stream
(REQ-662 BR-6), and `parse_result` leaves `is_error` at None.

Under `source: file` the result's `text` is the `-o` file, which Codex writes empty on a
failed turn (`Warning: no last agent message; wrote empty content to`, in the 0.166.0
binary). So even if the engine had taken BUG-305's branch, `_harness_said` reads `text` and
would print `(no message)`. The message has to come from the harness's own event, kept apart
from the model's last message.

The event shapes are codex-cli's exec event schema: `turn.failed` holds `error.message`, and
`error` holds `message` (the serde names `TurnFailed`/`turn.failed` and `error`/`message` are
in the 0.166.0 binary). No raw failed stream was kept from launch 12, so the shape was not
checked against a captured line.

Attribution: `git blame` on the root-cause lines (`harness/codex.yml`'s `output` block,
`exec_adapter.parse_result` and `_jsonl_events`) names two REQs, REQ-659 and REQ-662. The operator picked
REQ-662, whose output spec (ADR-6, BR-6) gave a stream only one whole ending.

## Resolution

- The jsonl-stream output spec gains two keys (`harness_adapter._exec_output`). The optional
  `failed_event`, `jsonl-stream` only, is the event type a stream ends with when the harness
  ended the turn itself; the loader refuses it under `json`, as a non-event-type, or equal to
  `terminal_event`. `error_message` is a field like the others (`{event, key}` under
  `jsonl-stream`, a key path under `json`): where the harness's own message is.
- `ExecAdapter.parse_result` reads a stream that ends on either event as whole. The last of
  the two decides `is_error`, true on the failed one and false on the terminal one, so a
  Codex result now always carries `is_error`. A failed turn's empty final message is not a
  parse failure, since the agent left none. A missing last-message file, an `error` event
  with no terminal, and a cut `turn.failed` line all still are (REQ-662 BR-6). The new
  `harness_error` result field is `error_message`'s text, read from the harness's event and
  never from the model's last message (LESSON-847).
- `harness/codex.yml` declares `failed_event: turn.failed` and `error_message: {event:
  turn.failed, key: error.message}`.
- `Orchestrator._harness_said` reads `harness_error` first, then the final message, as before
  for Claude. With that, BUG-305's branches fire for Codex. A launch ends `blocked` on
  `launch N: the harness ended the turn with an error: <Codex's message>`, with no parse
  note. A close-out reads `the harness ended the resumed session with an error, rc 1:
  <Codex's message>`.
- The jsonl fake's `refuse_turn` now prints Codex's shape: an `error` and a `turn.failed`
  event in place of `turn.completed`, and an empty `-o` file.
- Not changed: there is still no command that reruns a failed close-out (fact 16's other
  half), and the event shape was not checked against a captured failed stream.

## Regression Test

(regression tests are off for this project; the tests below were still written failing-first)

- Test path(s): `tools/adlc/tests/test_bug309_codex_turn_failed.py`
- Command run: `cd tools/adlc && python3 -m pytest -q tests/test_bug309_codex_turn_failed.py`
- Without the fix: 8 of 8 fail. The first failing assertion is `assert out["error"] is None`
  with `the stream has no turn.completed event: it was truncated`. The close-out case reads
  `'the resumed session ended None, rc 1'`, which is fact 16 itself, and the launch case
  ends `failed` where `blocked` is expected.
- With the fix: 8 passed

## Files Changed

- `harness/codex.yml`: `failed_event` and `error_message` in `exec.output`
- `harness/claude.yml`: the `output` comment names the two keys
- `tools/adlc/harness_adapter.py`: `error_message` among the output fields, and
  `failed_event` validated
- `tools/adlc/exec_adapter.py`: `parse_result` and `_jsonl_events` read the failed event,
  `is_error` and `harness_error`
- `tools/adlc/sprint_exec.py`: `_harness_said` reads `harness_error` first
- `tools/adlc/tests/fake_harness/exec_harness.py`: `refuse_turn` on the jsonl profile prints
  `error` and `turn.failed`
- `tools/adlc/tests/fixtures/exec-output/codex-exec-launch.turn-failed.derived.stdout.jsonl`
  and that folder's README: the derived failed stream
- `tools/adlc/tests/test_bug309_codex_turn_failed.py`: new
- `tools/adlc/README.md`: the `output` row names the two keys

## Deployment

Merged as `621005f` (PR #372, squash, pinned to the tested head `9037ff7`) on 2026-12-02,
with `main` unchanged since the branch was cut (`4547503`). The toolkit has no deploy target.
The regression gate read `off` (no `.adlc/config.yml` on `origin/main`). No live `codex`
launch has run against the fix, and no raw failed Codex stream has been captured to check the
event shape against.

## Lessons

- LESSON-926: a streamed harness can end a turn on a failure event: declare that ending as
  whole, read `is_error` from which event came last, and take the harness's message from that
  event, never from the model's final message.

## Follow-ups

- There is still no command to rerun a failed close-out, the other half of fact 16.
