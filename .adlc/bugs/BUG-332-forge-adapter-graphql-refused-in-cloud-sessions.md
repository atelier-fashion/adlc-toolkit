---
id: BUG-332
title: "The forge adapter's GitHub backend runs every PR operation through GraphQL, which Claude Code cloud sessions refuse, and it reports the refusal as a transient `network` error"
status: open
severity: high
created: 2026-12-16
updated: 2026-12-16
component: "adlc/partials/forge"
domain: "adlc"
stack: ["shell", "github"]
concerns: ["portability", "harness-agnostic", "silent-failure", "unattended"]
tags: ["forge-adapter", "graphql", "rest", "gh-pr", "cloud-session", "error-class", "classifier", "draft-pr", "pr-ready", "pr-checks", "pr-merge"]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

On GitHub, `partials/forge.sh` (REQ-520) implements each PR operation with `gh pr …`:
- `adlc_forge_pr_create` → `gh pr create`
- `adlc_forge_pr_ready` → `gh pr ready`
- `adlc_forge_pr_edit` → `gh pr edit`
- `adlc_forge_pr_view` → `gh pr view`
- `adlc_forge_pr_list` → `gh pr list`
- `adlc_forge_pr_merge` → `gh pr merge`, plus its `gh pr view` re-read
- `adlc_forge_pr_comment` → `gh pr comment`
- `adlc_forge_pr_checks` → `gh pr checks`

Every one of these `gh pr` subcommands uses GitHub's GraphQL API. Only `adlc_forge_commit_prs` and `adlc_forge_branch_protection` use REST (`gh api repos/...`).

Claude Code cloud sessions refuse GitHub GraphQL with HTTP 403. The refusal names the REST and CCR routes to use instead: `repos/{owner}/{repo}/pulls`, and `.../pulls/{n}/ccr/ready_for_review`, `.../ccr/convert_to_draft` and `.../ccr/auto_merge`.

So every skill step that goes through the adapter fails in a cloud session. That covers 48 references in skill and agent text, across `proceed` (Step 0 draft PR, Phase 6 ready and body, Phase 7 CI read, Phase 8 merge), `architect` (footprint publish), `wrapup`, `bugfix`, `manifest`, `sprint` and the `pipeline-runner` agent. It also covers the callers in the workflow engine and the exec engine's tools.

Second defect: `_adlc_forge_classify` matches none of its patterns against the refusal, so it falls to the default `network`. The adapter header and BUG-150, BUG-201 and BUG-292 all say `network` is the one class that reads as transient and invites a retry. This refusal is permanent for the session, and it says what to do instead.

## Reproduction Steps

1. In a Claude Code cloud session on this repository, source the adapter: `export ADLC_TOOLKIT_ROOT=$PWD; . partials/forge.sh`.
2. Run `adlc_forge_pr_view <any open PR> --json state`, `adlc_forge_pr_list -R atelier-fashion/adlc-toolkit --state open --json number` or `adlc_forge_pr_checks <n>`.
3. Run `gh api repos/atelier-fashion/adlc-toolkit/pulls/<n> --jq .state` for the same PR.

## Expected Behavior

The adapter completes each PR operation in a session where GitHub's REST API works. Where it cannot, it fails with a class that says the backend refused the operation by policy and that a retry will not help, never `network`.

## Actual Behavior

Steps 2's calls each print:

```
error_class=network
raw=HTTP 403: GitHub GraphQL is not available from Claude Code sessions; use the REST API (gh api repos/{owner}/{repo}/...). To open a pull request, ... gh api repos/<owner>/<repo>/pulls -f title='<title>' -f head='<branch>' -f base='<base branch>' ... For review threads, auto-merge, and draft/ready-for-review use the CCR routes on api.github.com: ... /pulls/{n}/ccr/ready_for_review, /pulls/{n}/ccr/convert_to_draft. (https://api.github.com/graphql)
```

Step 3's REST call returns `open`.

Observed in the wild on 2026-12-15. The wave-1 cloud sessions for REQ-742, REQ-743 and REQ-744 ran `/proceed` by hand. Each had to replace the adapter with raw `gh api` REST calls to open its draft PR (Step 0 item 8a), write its PR body, flip it to ready (Phase 6) and read CI (Phase 7). The REQ-744 session reported: "the forge adapter's PR/CI ops use GraphQL, which is refused here, so I used REST".

Following the skill text literally makes it worse:
- **Step 0 item 8a.** Its list-then-create fence sees no `url=` line, so it calls `adlc_forge_pr_create`, which fails too. BUG-292's rule makes that a blocker only after a second run also prints nothing, and that second run fails the same way.
- **Phase 7.** It treats two forge errors in a row as "CI unread" (`ci-unread`), so an unattended run ends `blocked`.

## Environment

- Platform: Claude Code cloud session (Default environment), Linux container, `gh` authenticated through the session's GitHub proxy
- Version: adlc-toolkit `main` at `dfcd8d4` (6.0.2 plus REQ-740)
- Not reproducible on a developer machine with a normal `gh auth login`, where GraphQL works.

## Root Cause

(filled during investigation)

Starting points:
- The GitHub backend's `case` arms in `adlc_forge_pr_create`, `_ready`, `_edit`, `_view`, `_list`, `_merge`, `_comment` and `_checks` (`partials/forge.sh`) call `gh pr …` with no REST path.
- `_adlc_forge_classify` has no arm for a GraphQL policy refusal, so it reaches the `*) echo "network"` default.

Points to weigh in the fix (ideas, not decisions):
- The REST routes cover each operation:
  - create, edit, view and list: `repos/{o}/{r}/pulls`
  - merge: `PUT .../pulls/{n}/merge`
  - comment: `.../issues/{n}/comments`
  - checks: `.../commits/{sha}/check-runs`
  - ready and draft: no REST route on public GitHub; the cloud session's CCR routes cover them.
- A REST-only backend would remove the dependency everywhere, but the byte-compatibility contracts are written against `gh pr` output: REQ-520 BR-3, the `url=`/`state=` normalisation, `pr_view`'s raw passthrough and `pr_checks`'s exit statuses (ASSUME-034). `forge_mock.py` and the exec engine's fence census (`tools/adlc/fence_census.py`, `exec_matcher.py`) also know the current spellings.
- The new error class (or a reuse of `feature-unsupported`) has to reach every caller's handling. Phase 7's `ci-unread` and Step 0's BUG-292 rule both read error classes (informed by LESSON-712, LESSON-937).

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
