---
id: BUG-335
title: "The workflow engine puts the adversary's reply and findings into shell-capable leaf prompts unredacted and unbounded, where the solo path redacts and cuts them"
status: resolved
severity: high
created: 2026-12-16
updated: 2026-12-16
component: "workflows/sprint"
domain: "sprint"
stack: ["javascript"]
concerns: ["security", "privacy", "prompt-injection"]
tags: [workflow-engine, adversary, spec-attack, redaction, credentials, prompt, maxlength, journal, lesson-917]
introduced_by: [REQ-740]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

The adversary's reply is model output about the spec, and it can quote anything the
spec or the repository holds, credentials included. The solo path redacts it and cuts
it to a bound before it reaches another prompt. The workflow engine
(`workflows/adlc-sprint.workflow.js` at `a4220b2`) does not:

- `attackRecordPrompt` (line 3813) embeds the whole reply, `JSON.stringify(reply)`,
  verbatim in the record leaf's prompt. That leaf runs git and the record command.
- `attackPlanPrompt` (line 3862) embeds `JSON.stringify(findings)` with no redaction:
  every finding's `location`, `breakScenario` and `refutationAttempt`.
- `attackFixPrompt` (line 3964) redacts `breakScenario` through `attackRedact`, but
  sends `location` raw. Its leaf is a task-implementer that edits and commits.
- The `ATTACK` schema's string fields (`location`, `breakScenario`,
  `refutationAttempt` and others, around line 2366) carry no `maxLength`, so an
  oversized reply is passed on whole.

Only the open questions go through `attackRedact` and `ATTACK_PROSE_LIMIT` (line 2600).

The unredacted text ends up in more prompts and in the workflow journal. It reaches
leaves that can run shell commands, so an adversary-quoted credential or injected
instruction has a wider path than the solo engine allows. LESSON-917 names this
pattern.

## Reproduction Steps

1. Run `/sprint --workflow` on a REQ whose spec quotes a credential-shaped string, for
   example `GITHUB_TOKEN=ghp_…`, so that the adversary quotes it in a finding's
   `location` or `breakScenario`.
2. Read the record, plan and fix leaves' prompts in the workflow journal.

## Expected Behavior

Every adversary-written field that reaches another leaf's prompt is redacted with the
same chain `arbiter.py` uses, and cut to a documented bound. The schema bounds each
free-text field, as the solo path and REQ-723's `ARBITER_REASON_MAX` do.

## Actual Behavior

The credential appears verbatim in the record and plan prompts, and in the fix prompt's
`location`, and so in the journal.

## Environment

- Platform: `/sprint --workflow` (Dynamic Workflows engine)
- Version: adlc-toolkit `main` at `a4220b2`

## Evidence

Found in the REQ-744 BR-10 pilot on REQ-740's diff. The old panel's security-auditor
raised it as F3 (Major after a LESSON-917 escalation), and the arbiter upheld it. Both
new-panel runs raised it too (N4, and F3 escalated to Major). Re-checked at `a4220b2`
in the four places listed above. `git blame` attributes them to `f626aac` (REQ-740).

## Root Cause

Prior lessons consulted:
- LESSON-916 — An exemption from credential redaction must be checked against what the repository holds, never against a grammar: a credential can always be shaped to fit the grammar (score 6)
- LESSON-949 — A value scrubbed from a fixture comes back through a test that pins it: grep the whole tree for it (score 5)
- LESSON-760 — A transcript parser must allow record types, not sniff for message shape: Claude Code's api-request-blob records looked like Human turns (score 5)
- LESSON-740 — A safety net that reuses the first pass's detectors cannot catch the first pass's blind spots — write the residue check separately, then run both over the real corpus (score 5)
- LESSON-746 — Claude Code session records carry the account email — a credential redaction chain is not enough for a committed transcript (score 5)

Also read: LESSON-917, which the report names and which describes this failure: once one
field on a surface is redacted, every other caller-written field on that surface is the
attack, so the whole surface goes through the one sanitizer.

`attackReply` keeps the adversary's free text whole on purpose ("`record` cuts and redacts
what it stores"). That holds for `spec_attack.py`'s state file, but the engine also builds
prompts from the same object, and REQ-740 sanitized only the two places it thought of:
`attackQuestions` and the fix prompt's `breakScenario` go through `attackRedact`. Every other
adversary-written field reaches a prompt raw:

- `attackRecordPrompt` writes `JSON.stringify(reply)`: every location, break scenario,
  refutation attempt, lens name and reason.
- `attackPlanPrompt` writes `JSON.stringify(findings)`: location, break scenario and
  refutation attempt.
- `attackFixPrompt` writes `location: f.location`.
- `ATTACK` bounds no string, and `attackReply` checks no length, so nothing caps any of
  them (the arbiter's reply has `ARBITER_REASON_MAX`, checked in the schema and in
  `arbiterReply`).

The `propose`, arbiter and judge prompts were already safe: the plan's notes go through
`arbiterFreeText` (`attackPlan`), and the scope through `arbiterFreeText` (`attackScope`).

**The record leaf's input (decision).** The record leaf must still give `record` a reply
it accepts, and must lose nothing `record` keeps. `record` keeps no free text whole: it
stores `location`, lens names and reasons through `arbiter._free` (redacted, charset, 200
characters, redacted again) and break scenarios and refutation attempts through
`spec_attack._prose` (the same with the prose charset and 1500 characters). So the engine
hands the record leaf the reply **in the form `record` stores it**: each free-text field
already reduced by the same rule, with no checker (`arbiterFreeText`, and a new
`attackProse`, a port of `_prose`). Both rules are idempotent, so `record` stores the same
text from the reduced reply as from the raw one, and the prompt, the reply file and the
journal carry nothing the state file does not. Three edges differ, each toward redaction or cosmetic:
(1) with no worktree the engine cannot run `_free`'s checker, so a credential-shaped run
inside a citation that `HEAD` confirms is redacted rather than kept (LESSON-916: with no
ground truth, fail toward redaction); (2) a field that reduces to nothing is sent as
`record`'s own placeholder (`(no location)`, `(empty)`, `(unnamed)`, `(no reason)`), which
`record` stores without its parentheses, rather than as an empty string `record` would
refuse; (3) when the cut lands inside a `[REDACTED]` marker, `record`'s second reduction
turns the cut-off `[REDACTED` into `REDACTED`. None of the three loses text the spec or the
operator needs. Nothing else is handed over another way; there is no other channel the engine
can write a file through.

The plan prompt gets the same reduced findings, which is what the solo path's plan step
reads from the record. The fix prompt's `location` goes through `arbiterFreeText`; its
`breakScenario` stays `attackRedact`, because the open question it is copied into must
match `attackQuestions` and pass `settle`. The schema and `attackReply` bound every string
the adversary writes, as `ARBITER_REASON_MAX` does: severity and confidence at 40
characters, location, lens names and reasons at 2000 (ten times `_free`'s cut), break
scenarios and refutation attempts at 6000 (four times `PROSE_LIMIT`). A reply past a bound
is invalid-output, the record leaf writes `null`, and `record` records the skip.

## Resolution

Every adversary-written field now reaches another leaf's prompt redacted with the
`arbiter.py` chain and cut to `record`'s bound, and the schema bounds every string the
adversary writes:

- `attackProse` ports `spec_attack._prose` (no checker), as `arbiterFreeText` ports
  `_free`. `attackStoredFindings` / `attackStoredReply` reduce the reply to the form
  `record` stores (`_stored_findings`, `_stored_coverage`): locations, lens names and
  reasons through `arbiterFreeText`, break scenarios and refutation attempts through
  `attackProse`, with `record`'s placeholders for a field that reduces to nothing.
- `attackRecordPrompt` writes `attackStoredReply(reply)` to `adversary-reply.json`, not
  the raw reply. `record` accepts it and stores the same text (see Root Cause for the
  decision and its three cosmetic edges).
- `attackPlanPrompt` gets `attackStoredFindings(findings)`.
- `attackFixPrompt` sends `location` through `arbiterFreeText`; `breakScenario` keeps
  `attackRedact`, so the open question still matches `attackQuestions` and `settle`.
- `ATTACK` gains `maxLength` on every free string (`ATTACK_WORD_MAX` 40,
  `ATTACK_FIELD_MAX` 2000, `ATTACK_TEXT_MAX` 6000), and `attackReply` checks the same
  bounds, as `arbiterReply` checks `ARBITER_REASON_MAX`. A reply past one is
  invalid-output.
- Review fix (security-auditor checklist, run inline on the diff; class
  `unsanitized-control-chars-in-prompt`, Minor): `attackRedact` kept control and
  bidi-format characters, which an open question carried into the fix and answer prompts,
  the spec and the operator's `blocked` terminal. It now turns them into spaces, as
  `arbiterFreeText` and `attackProse` already did through their charsets.

Tests citing BUG-335: `workflows/tests/helpers.test.js` drives a whole Phase-1 attack
(record, plan, propose, arbiter, judge, fix, blocked) with a different made-up credential
in each of the 13 free-text fields and asserts none reaches any prompt, the terminal or
the log; it also pins every bound in the schema and in `attackReply`. Both tests fail on
`main` at `9e7e708` (`REQ-9 phase1-adversary-record carries aaaa…`) and pass with the fix.
`tools/delegate/tests/test_spec_attack.py` holds `attackProse` equal to `_prose` and the
reduced reply equal to what `record` stores, accepted by `check_reply` and stored again
unchanged.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `workflows/adlc-sprint.workflow.js` — `ATTACK` bounds, `attackReply` bound checks,
  `attackProse`, `attackStoredFindings`, `attackStoredReply`, and the record, plan and fix
  prompt builders.
- `workflows/tests/helpers.test.js` — the two BUG-335 tests.
- `tools/delegate/tests/test_spec_attack.py` — the prose and stored-reply parity tests.
- `.adlc/bugs/BUG-335-workflow-adversary-text-unredacted-in-prompts.md` — this report.

## Deployment

- Merged as #455, squash `6f9afc5`, on 2026-12-16.
- No deploy target: the toolkit ships through its checkout and plugin install, with no
  staging or production service.
- Lesson captured: `.adlc/knowledge/lessons/LESSON-969-redact-at-the-prompt-not-only-the-store.md`.
