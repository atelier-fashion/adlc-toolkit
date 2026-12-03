---
id: BUG-312
title: "/proceed Step 0 cuts a sibling's worktree from an integration branch the sibling does not have"
status: resolved
severity: medium
created: 2026-12-03
updated: 2026-12-03
component: "proceed/step-0"
domain: "pipeline"
stack: ["markdown", "python"]
concerns: ["correctness", "reliability"]
tags: [proceed, step-0, integration-branch, cross-repo, sibling, worktree, sprint-exec, branches-integration, staging-first]
introduced_by: [REQ-659]
attribution: derived
---

## Description

On a fresh full-lane pipeline, `/proceed` Step 0 assumes every configured repo is touched
and creates a worktree in each one (`proceed/phase-0-setup.md` item 3). Item 5 cuts every
worktree from `origin/<integration-branch>`. Item 4 resolves that branch from config and
signals, and one signal is "`.adlc/config.yml` declares a `gcp.staging_project`". That
signal does not tell you whether the branch exists. The pipeline uses whatever it names
without checking the remote.

During the REQ-656 Copilot CLI dogfood run (2026-12-02), a pipeline started in
`~/GitHub/atelier-fashion` (integration branch `staging`) opened `.worktrees/REQ-731`
worktrees in atelier-fashion, infrastructure, admin-api and atelier-web. It then stalled
because `infrastructure` has no `origin/staging`. The infrastructure config declares
`gcp.staging_project`, and its own comment says why: the block serves cross-repo REQs that
start there and touch the Cloud Run siblings. infrastructure is Terraform-only and has only
`main`. Evidence: `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md`,
"What failed or degraded", item 4, and `dogfood-copilot-REQ-731/pipeline-state.json`
beside it.

`/sprint --exec` has the same fault in code. `SprintExec.integration_branch`
(`tools/adlc/sprint_exec.py`) returns `staging` for any repo whose config has
`gcp.staging_project`, and `_prepare` then runs `exec_gates.fetch_integration` for every
configured repo. That fetch raises `GateError` for infrastructure, so a sprint started in
atelier-fashion is refused before launch.

## Reproduction Steps

1. Set up a cross-repo project: the primary's `.adlc/config.yml` lists a sibling under
   `repos:`. Both configs declare `gcp.staging_project`. The primary has `origin/staging`
   and the sibling has only `origin/main`.
2. Run `/proceed REQ-xxx` from the primary on a fresh full-lane REQ (no tasks yet).
3. Step 0 item 5 runs
   `git -C <sibling> worktree add -b feat/REQ-xxx-<slug> <sibling>/.worktrees/REQ-xxx origin/staging`.
   The command fails with `fatal: invalid reference: origin/staging`, and the pipeline
   stalls in Step 0.
4. Engine form: `adlc sprint-exec run` on the same project is refused at prepare with
   `fetch of origin/staging failed`.

## Expected Behavior

Each repo's worktree is cut from that repo's own integration branch, a branch that exists
on its remote. A signal is an inference, so it can only propose a branch, and the fetched
remote decides. When the remote does not have the proposed branch, the repo integrates
into its remote's default branch, and the run says so in one line. A `branches.integration`
that a repo declares is an instruction, so the pipeline never overrides it. When the
declared branch is missing, Step 0 halts with an error that names the repo and the key.
Each repo's branch is recorded in state, and every phase that uses a repo's base reads it
from there: the PR base, the diff base, the trial merge and the merge target.

## Actual Behavior

All repos use the primary's resolved branch, or a signal-derived `staging` that the
sibling does not have. The worktree add fails, and the pipeline stops in Step 0 with
worktrees left behind in the repos it already processed. `pipeline-state.json` records one
`integrationBranch`, so phases after Step 0 would use the primary's base for every repo
anyway.

## Environment

GitHub Copilot CLI 1.x, `/proceed` from the toolkit at 0622ec9. The defect does not depend
on the harness. Claude Code and Codex read the same Step 0 text, and the `sprint-exec`
engine is shared.

## Root Cause

Prior lessons consulted:
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 5)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks (score 5)
- LESSON-924 — Splitting one shell's steps into fences keeps its one-shell habits: print every handle a later fence needs, drop an EXIT trap that would clear it, and name it in the fence that reads it (score 5)
- LESSON-925 — Before giving an unroutable prose step a route, find what reads its result in that mode: when the reader is excised, drop the step and pin that premise in a test (score 5)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 5)

None of them describes this failure. LESSON-920 and LESSON-899 shaped the fix: the new
remote check is part of the existing fetch fence, which the exec census already routes to
the engine. It is not a new prose command, and the outcomes are listed next to the fence
that prints them.

Two assumptions meet in Step 0, and neither holds in a cross-repo project.

1. **A signal is treated as a fact.** `proceed/phase-0-setup.md` item 4 rule 2 maps
   `gcp.staging_project`, a `verify-head-ref` workflow or staging-first wording in
   `CLAUDE.md` to `staging`. Rule 1 already said to read each repo's own config. But a
   sibling's config is usually copied from the primary, gcp block and all: infrastructure's
   config says the block is there for cross-repo REQs that start in infrastructure. So the
   sibling resolves `staging` too. Nothing compared the answer with the remote, although
   the same item fetches it two lines later. Item 5 then runs
   `git worktree add … origin/<integration-branch>`, and git refuses the ref.
2. **The run has one integration branch.** The text says "the integration branch"
   throughout, and item 8 records a single `integrationBranch` in `pipeline-state.json`.
   Phases 4 to 8 read `<integrationBranch>` "from state", so a sibling that integrates
   elsewhere would get the primary's PR base, diff base, trial-merge base and merge
   target, even if its worktree had been created.

The `sprint-exec` engine already records per-repo `integrationBranches`, so only
assumption 1 applies to it. `Orchestrator.integration_branch` maps the same signals with
no remote check. `_prepare` then calls `exec_gates.fetch_integration` for every repo, which
raises `GateError` for a branch the origin lacks. A run is refused before launch.

The fresh-pipeline rule (item 3: every configured repo is assumed touched until Phase 2
prunes) is why a single-repo REQ like REQ-731 reached the sibling at all. That rule is
deliberate and is not changed here. Deferring sibling worktrees to Phase 2 would only move
the stall. A REQ that does touch infrastructure would hit the same missing ref in Phase 2
or Phase 4.

### Options considered (against `.adlc/ETHOS.md`)

- **Fall back to each sibling's default branch, always.** This is wrong for admin-api and
  atelier-web, which have `origin/staging` and deploy staging-first. Their PRs would go to
  `main` and skip staging, the failure LESSON-036 records. (ETHOS 4)
- **Skip or defer sibling worktrees until Phase 2.** This treats the symptom on
  single-repo REQs only, and the root cause stays. (ETHOS 6, "fix the root cause")
- **Chosen: resolve each repo's own branch, and let its fetched remote confirm an
  inferred one.** A signal is an inference, and the remote is the evidence (ETHOS 4,
  "Verify, Don't Trust"). A branch the remote lacks cannot be an integration branch, so
  the repo integrates into the branch its origin names as default, and the run says so in
  one line rather than silently (ETHOS 5). A `branches.integration` the operator declared
  is an instruction and is never overridden. A declared branch the remote lacks halts
  Step 0 before any worktree is made, because only the operator knows whether the key or
  the remote is wrong (ETHOS 1, "stop and clarify — don't guess"). Each repo's branch is
  recorded per repo, so later phases use the right base for each.

### Attribution

`partials/attribution.sh` returned two candidates, and per `/bugfix` Phase 2 nothing was
written until the operator chose (BR-3):

- **REQ-661**: blamed for `proceed/phase-0-setup.md` line 24. This is a blame artifact.
  REQ-661 (`e51b457`) moved Step 0 out of `proceed/SKILL.md` unchanged. `git blame -C -C -M`
  traces the text to `ab21570`, "cross-repo REQ support" (PR #18), which has no REQ trailer.
- **REQ-659**: `Orchestrator.integration_branch` in `tools/adlc/sprint_exec.py`
  (`cdca924`), the engine's copy of the signal rule with no remote check.

REQ-659 is the honest candidate for the engine half. The skill-text half predates the
trailer convention. The operator picked REQ-659 (2026-12-03), recorded as
`introduced_by: [REQ-659]` with `attribution: derived`.

## Resolution

- `proceed/phase-0-setup.md` item 4: the integration branch is resolved per touched repo,
  from that repo's config, before item 5 makes any worktree. The fetch fence also prints
  `integration_ref=present|absent` and origin's `default_branch=`. The text after the fence
  gives each outcome: present is used; a signal-derived branch the remote lacks becomes the
  default branch, with a one-line note; a declared branch the remote lacks halts as a
  precondition. Items 5, 8 and 8a cut, record and open each repo's PR against its own
  branch (`repos[<id>].integrationBranch`).
- `proceed/phases-state.md`: documents the top-level `integrationBranch` (the primary's) and
  `repos[<id>].integrationBranch`. Every `<integrationBranch>` a phase uses for a repo reads
  the repo's entry, and state written before this fix falls back to the top level.
  `proceed/SKILL.md` (the Phase 6 PR-create fallback) and `wrapup/SKILL.md` (the pre-merge
  rebase) read the per-repo key.
- `tools/adlc/sprint_exec.py`: `integration_branch(repo, box)` makes one
  `git ls-remote --symref origin HEAD refs/heads/<candidate>` read. It returns the candidate
  when origin has it, refuses a declared branch origin lacks, falls back to a signal-derived
  branch's default branch with a `NOTE` line, and refuses an origin it cannot read rather
  than calling the branch absent. Origin's HEAD passes `valid_branch` before it becomes a
  refspec.
- `tools/adlc/exec_prompt.py`: under exec, Step 0's fetch fence is the engine's, so the
  session cannot see what the remote check found. The pipeline prompt now states each
  repo's resolved branch (`INTEGRATION_BRANCHES_NOTE`, from the run's
  `integrationBranches`), and the session records those values rather than re-deriving
  them from signals (LESSON-920). The scanner's allowed line for item 4's heading follows
  the heading's new wording.
- `workflows/adlc-sprint.workflow.js`: the Phase 0 prompt says the same: one branch per
  repo, confirmed on its origin.
- `tools/adlc/fence_census.py`: the engine route's reason for Phase 0 fence 1 now says the
  orchestrator confirmed each repo's branch. Both census goldens are regenerated, since the
  fence's text hash changed. Its route is still `engine`.

## Regression Test

`bugfix.regression_test` is `off` for this repo (no `.adlc/config.yml`). Tests were still
written first and run against the unfixed tree:

- `python3 -m pytest -q tools/adlc/tests/test_bug312_sibling_integration_branch.py`. Against
  `origin/main`'s `sprint_exec.py` all 7 fail. The failure is the new call shape
  `integration_branch(repo, box)`, a load-type contrast; the old resolver returns `staging`
  for the dogfood sibling. With the fix, these 7 pass, along with an eighth test for the
  exec prompt note.
- `python3 -m pytest -q tools/lint-skills/tests/test_integration_branch_key.py`: 5 new
  structural tests pin the per-repo rule, the remote check's three outcomes, the per-repo
  state key and its readers, and the workflow prompt.

## Files Changed

- `proceed/phase-0-setup.md`, `proceed/phases-state.md`, `proceed/SKILL.md`, `wrapup/SKILL.md`
- `README.md`, `templates/config-template.yml`: say that each repo's branch is confirmed on its own origin
- `tools/adlc/sprint_exec.py`, `tools/adlc/exec_prompt.py`, `tools/adlc/fence_census.py`
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json`
- `workflows/adlc-sprint.workflow.js`
- `tools/adlc/tests/test_bug312_sibling_integration_branch.py` (new)
- `tools/lint-skills/tests/test_integration_branch_key.py`
- `.adlc/bugs/BUG-312-sibling-integration-branch-assumed-from-signals.md` (new)

## Follow-ups (not in this fix)

- Item 3 still creates a worktree in every configured repo on a fresh full-lane run, and
  item 8a pushes each one and tries a draft PR, before Phase 2 knows which repos the REQ
  touches. Deferring sibling worktrees and draft PRs until Phase 2 would cut that noise. It
  is a separate design change.
- infrastructure's `.adlc/config.yml` could declare `branches.integration: main` to state
  its model outright. After this fix it no longer needs to.

## Deployment

n/a: the toolkit has no deploy target. The fix merged to `main` as 8fcf059 (PR #383, 2026-12-03).

## Lessons Captured

LESSON-934: a per-repo value inferred from config signals may be a sibling's echo of the
primary's mirrored config, so confirm it against that repo's own remote. An inferred value
falls back with a note; a declared one halts.
