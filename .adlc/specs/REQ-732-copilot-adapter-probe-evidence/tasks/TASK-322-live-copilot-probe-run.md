---
id: TASK-322
title: "Re-run adlc harness probe copilot on 1.0.119 and commit copilot.json"
status: complete
parent: REQ-732
created: 2026-12-03
updated: 2026-12-03
dependencies: [TASK-319, TASK-320]
repo: adlc-toolkit
---

## Description

Run `adlc harness probe copilot` live against the installed Copilot CLI with the TASK-319 and TASK-320 code, then commit the resulting `.adlc/research/harness-probes/copilot.json` (BR-8). This is the only task that spends model sessions on the operator's Copilot plan.

## Files to Create/Modify

- `.adlc/research/harness-probes/copilot.json`: written by the probe, then committed.
- `.adlc/research/harness-probes/fixtures/copilot.jsonl`:
  - delete the untracked file from the first run;
  - confirm the new run writes none (ADR-1).

## Acceptance Criteria

- [ ] AC-8: the committed `copilot.json` meets all of these:
  - `harness_version` names Copilot CLI 1.0.119 or later.
  - `version_checks.stable` is true.
  - `probes.ask-tier-deny.sub_results` holds all 13 entries.
  - Every `ask-tier-deny` control and variant reads `pass`, `fail` or `n/a`. None reads `unknown` with a reason about the absence of submission proof (`not-attempted`, `no proof of submission`) where that launch's stdout shows the asked command.
  - `cleanup.leftovers` is `[]`.
- [ ] The result file passes the committed-result hygiene check that claude's passes (`test_harness_probe_docs.py::test_committed_claude_result_is_clean` or a copilot twin): no home path, email or credential-shaped string.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_harness_probe_docs.py::test_committed_copilot_result_is_clean_and_decided` | no |
| AC-8 | test-case | `tools/adlc/tests/test_harness_probe_docs.py::test_committed_copilot_result_is_clean_and_decided` | no |

## Technical Notes

**Before the run.**
- Run `copilot --version` and `adlc harness probe copilot --dry-run`.
- Confirm the plan is 36 launches, and note the printed launch ceiling.
- Run in the session worktree, not a `.worktrees/` path.

**Run time.** The first run took 102 actual launches with retries. Run the probe in the background with a generous timeout, and do not poll its output.

**If any `ask-tier-deny` launch reads `unknown`:**
- Read that launch's evidence in the result file.
- If the cause is a probe defect (the asked command is on stdout, but the probe did not see it), fix it in `harness_probe.py` with a test, and re-run.
- If the cause is the model (it never submitted the command after all retries), the reading is a legitimate `unknown`. Record it, and BR-9 leaves the matching record `unverified`.
- Do not hand-edit the result file.

**Add the copilot hygiene test** to `tools/adlc/tests/test_harness_probe_docs.py`: no home path or email, the `ask-tier-deny` entries are decided as in AC-8, and `cleanup.leftovers` is empty.
