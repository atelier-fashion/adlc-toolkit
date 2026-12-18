---
id: BUG-323
title: "quickstart_e2e.py expects an unattended /adlc:proceed to merge, which BUG-313's deny tier refuses"
status: resolved
severity: medium
created: 2026-12-10
updated: 2026-12-18
component: "adlc/e2e"
domain: "adlc"
stack: ["python"]
concerns: ["testing"]
tags: [quickstart, release-gate, deny-tier, pr-ready, wrapup, follow-up-6.0.1]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

The quickstart gate's twin of BUG-322. In the 6.0.0 release run against `brettluelling/adlc-e2e-quickstart-20261210b`, `/adlc:init` wrote `.claude/settings.json`, whose ask list holds `adlc_forge_pr_merge` (BUG-313). The headless `/adlc:proceed` step stopped at `**pr-ready**` with PR #1 open, as designed. `pr-merged` and `lesson-or-no-entry` then FAILed. An earlier run that day, whose init wrote no settings file, merged by itself and still wrote no lesson or `NO_ENTRY:` line. That transcript was not kept, so the cause is unknown.

## Expected Behavior

As in BUG-322's fix: after a `pr-ready` stop with the PR open, the driver merges as the operator would, runs `/adlc:wrapup <REQ>`, and reads the lesson from any remote ref or a `NO_ENTRY:` line in either transcript.

## Root Cause

`tools/launch/quickstart_e2e.py` and `tools/launch/quickstart_check.py` were written before BUG-313 made every pipeline merge a person's decision.

## Resolution

BUG-322's fix, ported to the Python driver.

- `quickstart_check.terminal_tag()` reads the tag the run's final report leads with, from the stream's result events; the last tagged line wins.
- `quickstart_check.open_pr()` finds the open PR from a branch naming the REQ.
- After the last step, `Driver.close_out()` acts as the operator when the tag is `pr-ready` and that PR is open. It runs `gh pr merge <n> --squash --delete-branch` from the sandbox's work directory, then `/adlc:wrapup <REQ>`, whose transcript is appended to the one `lesson-or-no-entry` reads. If the operator's merge or wrapup fails, `steps` FAILs with the reason.
- `lesson-or-no-entry` accepts a lesson on any ref of `origin` (`git log --remotes=origin`), not only `origin/main`, because the close-out PR's merge is a person's too.
- `pr-merged` says when the driver merged as the operator. When it fails, it names the run's terminal tag, so a PR left open by any other stop is not merged and fails as before.
- `tools/launch/README.md` describes it.

The cause of the earlier run that merged by itself yet wrote no lesson or `NO_ENTRY:` line remains unknown: its transcript was not kept.

Verified offline with the fake `claude` and `gh`:
- a `pr-ready` stop passes every check, both with the wrapup's lesson on an open close-out branch and with its `NO_ENTRY:` line;
- a `blocked` stop with its PR open fails `pr-merged` naming `blocked`, and nothing is merged or wrapped up.

Not run live: the next release gate run is the confirmation.

Confirmed live by the 6.1.0 quickstart gate run of 2026-12-18 (`quickstart_e2e.py --with-model` on `brettluelling/adlc-e2e-quickstart-20261218`, `main` at `cd7b388`, macOS): 7 of 7 checks in 7 minutes. `/adlc:proceed REQ-001` stopped at `pr-ready`, the driver merged PR #1 as the operator and ran `/adlc:wrapup REQ-001`, and `lesson-or-no-entry` passed on its `NO_ENTRY:` line.

## Files Changed

- `tools/launch/quickstart_check.py`: `terminal_tag`, `open_pr`; lessons on any ref of `origin`
- `tools/launch/quickstart_e2e.py`: `Driver.close_out`, the operator's merge and wrapup
- `tools/launch/tests/fakes.py`, `tests/test_quickstart_check.py`, `tests/test_quickstart_e2e.py`: the `pr-ready` and `blocked` stops, `gh pr merge`, and the new checks
- `tools/launch/tests/test_installed_surface.py`: `gh pr merge` joins `quickstart_e2e.py`'s allowed `gh` calls, for the throwaway repo only
- `tools/launch/README.md`
