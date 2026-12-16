---
id: BUG-335
title: "The workflow engine puts the adversary's reply and findings into shell-capable leaf prompts unredacted and unbounded, where the solo path redacts and cuts them"
status: open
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

(filled during investigation)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
