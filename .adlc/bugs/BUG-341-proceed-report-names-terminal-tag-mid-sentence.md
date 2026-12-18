---
id: BUG-341
title: "/adlc:proceed's final report can name its terminal tag inside a sentence, because proceed/SKILL.md only asks for a tagged claim, so the release gate reads no tag and never acts as the operator"
status: resolved
severity: medium
created: 2026-12-18
updated: 2026-12-18
component: "proceed"
domain: "proceed"
stack: ["markdown", "sh", "python"]
concerns: ["terminal-state-contract", "release-gate"]
tags: [proceed, terminal-tag, pr-ready, plugin-sandbox, quickstart-e2e, release-gate]
introduced_by: []
attribution: none
regression_tests: ["tools/lint-skills/tests/test_report_opening_text.py::test_bug341_proceed_names_the_bare_tag_as_the_reports_first_line", "tools/launch/tests/test_quickstart_check.py::test_bug341_a_tag_in_backticks_or_after_terminal_state_opens_its_line", "tools/launch/tests/test_quickstart_check.py::test_bug341_report_opening_names_the_last_reports_first_line", "tools/launch/tests/test_quickstart_e2e.py::test_bug341_an_untagged_report_fails_naming_its_opening_and_is_not_merged"]
regression_waiver: ""
---

## Description

The 6.1.0 release gate (`plugin-sandbox.sh --with-model`, 2026-12-18) failed
`lite_req_end_to_end_with_read_guard.lite_pipeline` with `PR #1 is OPEN, not MERGED
(terminal: none)`. The pipeline had done what BUG-313 and BUG-322 ask: its merge was
refused, it stopped with PR #1 open, and it handed the merge to the operator. But its
final report opened:

> REQ-752 is built and PR #1 is ready for review, but it isn't merged. The harness refused
> the merge command, so the run ends as `pr-ready`.

The gate reads the tag from a line that opens with it (`proceed/phases-6-8-ship.md`: the
report "MUST lead with" the tag), so it found none, did not merge as the operator, and
did not run `/adlc:wrapup`.

## Reproduction Steps

1. Run `plugin-sandbox.sh --with-model --throwaway-repo OWNER/adlc-e2e-...` on 6.1.0 before
   this fix, with Claude Code's default model.
2. Read `lite_req_end_to_end_with_read_guard-proceed.jsonl`'s last result.

## Expected Behavior

The report's first line is the tag alone (`**pr-ready**`), so `/sprint` and both release
gates read it.

## Actual Behavior

The tag appears only inside a sentence. `/sprint` treats such a report as untagged
(`sprint/SKILL.md` step 4), and the gates read no tag.

## Environment

- toolkit 6.1.0 release branch (`557c619`), plugin route, Claude Code on macOS, the model
  Claude Code defaults to

## Root Cause

The contract was stated twice, differently. `proceed/phases-6-8-ship.md` says the report
"MUST lead with" a tag; `proceed/SKILL.md`, which the model reads first and in full, said
only that the claim "MUST be tagged". A report that names the tag anywhere meets the
weaker wording. Neither said what "lead with" looks like. `agents/pipeline-runner.md`
names a third form, a first line `Terminal state: <tag>`, which neither gate read.

## Resolution

- `proceed/SKILL.md` and `proceed/phases-6-8-ship.md` say the tag is the report's first
  line, alone and in bold, and that a tag inside a sentence is no tag.
- Both gates read a tag that opens its line bare, bold, in backticks, or after
  `Terminal state:`, and still read none inside a sentence
  (`tools/launch/quickstart_check.py` `_TERMINAL_RE`, `plugin-sandbox.sh` `lite_pipeline`).
- When they read none, the failure quotes the report's first line
  (`quickstart_check.report_opening`, the sandbox's `last-result-opening`), so the next
  failure says why without opening the logs.

The wording change is confirmed only by a live gate run; the next `plugin-sandbox.sh
--with-model` run on this branch is that check.

## Regression Test

The four tests in `regression_tests`: the text pin, the tag forms the quickstart check
reads, the report-opening helper, and a quickstart run whose fake `/adlc:proceed` names
`pr-ready` only in a sentence and fails naming its opening without a merge.

## Files Changed

- `proceed/SKILL.md`, `proceed/phases-6-8-ship.md`
- `tools/launch/quickstart_check.py`, `tools/launch/quickstart_e2e.py`
- `tools/adlc/tests/e2e/plugin-sandbox.sh`
- `tools/launch/tests/fakes.py`, `tools/launch/tests/test_quickstart_check.py`,
  `tools/launch/tests/test_quickstart_e2e.py`,
  `tools/lint-skills/tests/test_report_opening_text.py`

## Deployment

Confirmed live by the 6.1.0 release gate run of 2026-12-18 (`plugin-sandbox.sh --with-model` on `brettluelling/adlc-e2e-20261218c`, toolkit at `6d20ae5`, macOS), RESULT: PASS, 25 of 25 checks. `lite_pipeline` passed: the report opened with the tag, so the gate read `pr-ready` and acted as the operator.
