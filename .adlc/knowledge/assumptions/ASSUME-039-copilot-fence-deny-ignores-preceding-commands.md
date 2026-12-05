---
id: ASSUME-039
title: "Copilot matches its deny against each simple command of a fence, so the ToolkitRoot line before the merge does not change the result"
status: unresolved
req: REQ-736
created: 2026-12-04
resolved:
---

## Assumption

The merge sites run the forge adapter's merge as a fence whose first line resolves
ToolkitRoot (`ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n … ] || …`), then the guarded
`if [ -f .adlc/partials/forge.sh ]; then . …; else . …; fi` source, then
`adlc_forge_pr_merge`. Copilot matches `--deny-tool 'shell(adlc_forge_pr_merge:*)'` against
each simple command in the line, so how many commands come before the merge does not change
whether the deny refuses it.

## Context

REQ-736 BR-1. The `fence-wrapped-deny` probe row launches the guarded-source line and the
merge call joined on one line, without the ToolkitRoot line. Its `pass` is BUG-313's
evidence that the line's deny holds for the pipeline's merge. That evidence covers the full
merge fence only if this assumption holds.

## Resolution

Unresolved. Supporting evidence, none of it a measurement of the full fence:

- On GitHub Copilot CLI 1.0.119, `fence-wrapped-deny` read `pass`: the deny refused
  `adlc_forge_pr_merge` as the last of several commands on one line, and `allow-only-fence`
  read `pass`, so without the deny the same line ran the merge.
- In the REQ-656 Copilot dogfood (1.0.120, 2026-12-03), Copilot refused `… ; rm -f "$tmp"`
  under `shell(rm -f:*)` with no prompt, a deny matched after other commands.

To resolve it, add a probe variant whose line is the merge sites' full spelling, the
ToolkitRoot line first, or record the next Copilot dogfood's merge step. If the deny does not
hold there, BR-1's fence grows to the full spelling and BUG-313 reopens.
