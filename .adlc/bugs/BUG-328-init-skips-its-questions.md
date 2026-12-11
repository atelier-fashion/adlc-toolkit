---
id: BUG-328
title: "/adlc:init asks neither question: it takes README.md unconfirmed and decides the sibling-repos answer itself"
status: resolved
severity: medium
created: 2026-12-11
updated: 2026-12-11
component: "adlc/init"
domain: "adlc"
stack: ["markdown"]
concerns: ["onboarding"]
tags: [init, quickstart, confirmation, sibling-repos, follow-up-6.0.1]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

On the 2026-12-11 plugin-route run (6.0.0, test repo `brettluelling/adlc-e2e-plugin-20261211`), `/adlc:init` read `README.md`, wrote `.adlc/` from it without showing the facts for confirmation, and decided on its own that the repo had no sibling repos. It did not commit; when the user asked, it committed on a `chore/adlc-init` branch. `docs/quickstart.md` step 6 tells the reader to wait for that confirmation and gives the reply to send, so a reader following the page waits for a question that never comes.

## Expected Behavior

`/adlc:init` stops once, before writing `.adlc/`, shows the facts it extracted and where each came from, and asks the sibling-repos question in the same message. It never answers that question itself. A non-interactive run uses what it read, takes the sibling answer as no, and says so.

## Root Cause

Prior lessons consulted:
- LESSON-945 — A preflight that re-filters its list with a different tool than the loop it guards can wave a name through: hand the checker the raw input instead (score 6)
- LESSON-754 — A harness that runs a skill's fence must substitute its argument placeholders and copy every directory the fence reads, or a fence that skips bad input passes while doing nothing (score 4)
- LESSON-728 — A host's built-in command shadows a plugin skill of the same bare name — check skill names against the host's built-ins before trusting bare invocations (score 4)
- LESSON-395 — A bootstrap diagnostic cannot depend on anything it diagnoses — adlc doctor is pure stdlib because it runs before the machine is set up (score 4)
- LESSON-940 — A setup step that creates a pair (worktree and branch) needs every early teardown site to undo both — the final cleanup covers only what survives to it — and scope should be read before per-repo resources are made (score 3)

None describes a skipped confirmation.

`init/SKILL.md` Step 2 said "extract this info automatically and confirm with the user instead of asking": an instruction with no stop and no "wait", which a model reads as permission to proceed with what it extracted. The sibling question sat in Step 9, after Steps 3–8 had written everything, phrased "Ask the user", and with a README that names no siblings the model answered it from the repo. Step 8's `CLAUDE.md` confirmation, which says "wait for their answer", is the one instruction in the skill written as a stop.

Attribution: `git blame` of both lines reaches the toolkit's initial commit, `a2f1a12`, which carries no REQ trailer, so `attribution: none`.

## Resolution

- `init/SKILL.md` Step 2 ends in an explicit stop: one message with the five facts, the file each came from, and the sibling-repos question; nothing is written under `.adlc/` until the answer. It has a non-interactive arm.
- Step 9 uses the Step 2 answer, asks again only when the reply skipped it, and never answers it from the repo's contents.
- `docs/quickstart.md` describes the one stop, records the 2026-12-11 run under "What has not been checked", and records that `/adlc:wrapup` wrote its lessons on that run.

## Files Changed

- `init/SKILL.md`
- `docs/quickstart.md`
- `tools/adlc/tests/test_bug328_init_asks_its_questions.py`
- `CHANGELOG.md`

## Deployment

- PR: #429, merged as ff32e3b (2026-12-11).
- The toolkit has no deploy targets; the fix ships to plugin users in the next release (6.0.1). Until then the marketplace serves it from `main` only to a fresh install, because the plugin cache is keyed by version.
- Re-tested on the Mac mini plugin route (current main reinstalled): headless `/adlc:init` ended turn 1 with both questions and no `.adlc/`, and wrote the setup, without `config.yml`, after the turn-2 answer.

## Regression Test

Regression tests: off for this project. The new test failed on `57aaf02` and passes with the fix.

## Lessons

- LESSON-956
