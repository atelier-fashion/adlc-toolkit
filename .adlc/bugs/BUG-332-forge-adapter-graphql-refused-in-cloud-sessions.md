---
id: BUG-332
title: "The forge adapter's GitHub backend runs every PR operation through GraphQL, which Claude Code cloud sessions refuse, and it reports the refusal as a transient `network` error"
status: resolved
severity: high
created: 2026-12-16
updated: 2026-12-16
component: "adlc/partials/forge"
domain: "adlc"
stack: ["shell", "github"]
concerns: ["portability", "harness-agnostic", "silent-failure", "unattended"]
tags: ["forge-adapter", "graphql", "rest", "gh-pr", "cloud-session", "error-class", "classifier", "draft-pr", "pr-ready", "pr-checks", "pr-merge"]
introduced_by: [REQ-520]
attribution: manual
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

Prior lessons consulted:
- LESSON-717 — The executor shell can replace a coreutil with a function whose exit codes differ — a partial that branches on grep's status must call command grep, and the dogfood must run in that shell (score 9)
- LESSON-582 — bash 3.2 cannot parse a `case` statement inside `$( )` — the shell that rejects your script is the oldest one a user has, not the newest one CI runs (score 9)
- LESSON-904 — A message that quotes a name the project chose can be moved to any class by that name: match the part no name can hold, and try that arm before the arms a name can reach (score 8)
- LESSON-765 — A hook can be well-formed and still never run — read the harness's own hook inventory before treating a failed hook probe as a format defect (score 8)
- LESSON-757 — A rendered config can parse, pass every gate and do nothing — read how the consumer treats unknown keys and output before you render for it (score 8)

Two defects, one per symptom.

1. **Every GitHub PR operation has exactly one backend, and it is GraphQL.** The
   `github)` arms of `adlc_forge_pr_create`, `_ready`, `_edit`, `_view` (both modes),
   `_list`, `_merge` (and its two `gh pr view` re-reads at `partials/forge.sh:713`
   and `:732`), `_comment` and `_checks` each run one `gh pr <op>` command, and every
   `gh pr` subcommand speaks GraphQL. Nothing in the adapter can answer when GraphQL
   is refused, although `gh api` REST works in the same session for every operation
   (reproduced here on 2026-12-16: `adlc_forge_pr_view 448 --json state`,
   `adlc_forge_pr_list … --json number` and `adlc_forge_pr_checks 448` each print
   the 403 below; `gh api repos/atelier-fashion/adlc-toolkit/pulls/448 --jq .state`
   prints `closed`).
2. **`_adlc_forge_classify` has no arm for a policy refusal.** The 403 text
   (`HTTP 403: GitHub GraphQL is not available from Claude Code sessions; …`) holds
   none of the substrings its arms match, so it reaches `*) echo "network"`, the
   default that BUG-150, BUG-201 and BUG-292 each document as "transient, retry".
   Phase 7 reads `network` twice and ends `ci-unread`; Step 0 item 8a runs its fence a
   second time before calling it a blocker. Neither retry can succeed: the refusal is
   the session's policy, not the network. This is LESSON-904's failure in another
   form: an unknown refusal silently acquires the retry class.

Attribution: blame over the root-cause ranges (after unshallowing the clone; on the
shallow clone every line blamed to the boundary commit, REQ-736) names three REQs:
REQ-520 (the `gh pr` arms and the classifier's default), REQ-659 (the `--head` list,
the `--fields` additions and the merge re-reads) and REQ-719 (`pr_checks`). With more
than one candidate `/bugfix` records nothing and the operator selects; `introduced_by`
is left as reported until then.

### Fix shape (decided in Phase 2)

**GraphQL first, REST on a policy refusal.** Each GitHub arm still runs its `gh pr`
command first. When that call fails with the new class `api-refused`, the arm runs the
same operation once through `gh api` REST, and the caller sees the REST answer in the
same normalised shape. `ADLC_FORGE_GH_API=rest` skips the GraphQL attempt.

Why this shape and not the others the report lists:

- **REQ-520 BR-3 stays true where it was true.** Wherever GraphQL works (a developer
  machine, CI), the command, flags and bytes are exactly the pre-fix `gh pr` call. A
  REST-only backend would have changed every op's output on every install to fix the
  cloud session.
- **The REST path is reached only after a refusal that happened before GitHub did
  anything**, so running the operation again through REST cannot double a create, a
  merge or a comment.
- **The contracts hold on the REST path.** `url=`/`state=` normalisation, the
  `--fields` key=value output and `pr_checks`'s `checks=` contract and exit statuses
  (ASSUME-034) are produced by the same code that produces them today
  (`_adlc_forge_json_to_kv`, `_adlc_forge_checks_norm`). `pr_view`'s raw passthrough
  and `pr_list --json/--jq` are emulated with `gh api --jq` over a mapping from the
  REST pull object to `gh`'s JSON field names, so a caller's `--jq` expression runs
  unchanged. That output is shape-compatible, not byte-identical: `gh api` HTML-escapes
  `<`, `>` and `&` inside JSON strings. A field or flag the REST path cannot map is
  refused with `feature-unsupported`, never dropped.
- **`forge_mock.py`, the fence census and the exec matcher need no change of
  spelling.** The mock short-circuits before any backend; the census reads the
  adapter's own option set (`PR_OP_VALUE_OPTIONS`), which the REST path parses the
  same way; the switch is an `ADLC_FORGE_*` name, which the census already refuses a
  fence to set.
- **Draft to ready has no public REST route.** The REST path uses the session's CCR
  route `POST …/pulls/{n}/ccr/ready_for_review`, which is exactly where a GraphQL
  refusal comes from; elsewhere that route answers 404, which the adapter reports as
  `feature-unsupported`, not `pr-not-found`.

**The classifier.** A new eighth class, `api-refused`: "the backend refused this API by
policy; no retry gets past it". Its arm is tried first and matches
`GraphQL is not available`, words no branch, repository or URL can hold (a ref holds no
space, LESSON-904), so the proxy's long sentence, which names merges, drafts and pull
requests, cannot be moved into another class by a later arm. The mock and its scenario
list learn the class; Phase 7 ends its wait at the first `api-refused` read as
`ci-unread`, and Step 0 item 8a treats `api-refused` from its fence as a blocker at
once, without the second run.

## Resolution

Fixed in the shape Root Cause records: GraphQL first, REST once after a policy refusal,
and a class of its own for the refusal.

- **`partials/forge.sh`.** A GitHub REST route (`_adlc_forge_gh_api` and one
  `_adlc_forge_rest_<op>` per op). Each GitHub arm runs its `gh pr` command as before;
  when it fails with the GraphQL refusal (`_adlc_forge_gh_refused`) the arm runs the op
  once through `gh api`: `POST/PATCH/GET …/pulls[/{n}]`, `PUT …/merge` (pinned with
  `sha`), `POST …/issues/{n}/comments`, the head commit's `check-runs` and `status`, and
  the session's CCR route for draft to ready. `pr_view --json/-q` and `pr_list --json/--jq`
  build gh's field names from the REST object with `gh api --jq` and run the caller's own
  program after it; `--fields` and `pr_checks` go through the existing
  `_adlc_forge_json_to_kv` and `_adlc_forge_checks_norm`. `pr_merge`'s two `gh pr view`
  re-reads now go through `adlc_forge_pr_view`, so they take the route too (same `gh`
  argv where GraphQL answers). A field, flag or form the route cannot map is
  `feature-unsupported`. `ADLC_FORGE_GH_API=rest|graphql` overrides the order.
- **Classifier.** `api-refused`, an eighth class, tried first: `GraphQL is not available`
  (was `network`) and `is not enabled for this session`, the proxy's refusal of an
  out-of-scope repository (was `auth-missing`, by its word "credentials").
- **Callers.** `/proceed` Phase 7 ends its CI wait at the first `api-refused` read as
  `ci-unread` (`proceed/phases-6-8-ship.md`, `proceed/SKILL.md`); Step 0 item 8a treats
  `api-refused` as a blocker without its second run (`proceed/phase-0-setup.md`).
  `sprint_exec` reads only `merge-blocked-by-policy` and `fence_run` treats every class
  but `pr-not-found` as unverified, so neither changes. The mock (`forge.sh`'s fixed
  scenarios, `forge_mock.py`'s `ERROR_CLASSES`) knows the class.
- **Contracts and generated files.** `partials/forge.md` (class list, "The GitHub REST
  route", the `api-refused` paragraph), `.adlc/context/conventions.md` (class
  vocabulary), `CHANGELOG.md`. The fence census goldens gain `gh api`, `git rev-parse`
  and `sed` in the forge fences' reach; no route changed (`fence_census.py --check`).

Regression tests (`partials/tests/forge.test.sh` section 13, 53 cases, each citing
BUG-332): the two refusals classify `api-refused`; the mock scenario; with
`ADLC_FORGE_GH_API=graphql` the refusal reaches the caller; where GraphQL answers there is
one `gh pr` call and its bytes; and, through a `gh` stub that refuses every `gh pr` call
with the measured 403 and answers `gh api` from REST fixtures, every op on the REST route.
Without the fix the first failing assertion is
`FAIL: BUG-332 classify the GraphQL refusal (expected 'api-refused', got 'network')`, and
every REST-route case fails with `error_class=network`; with it all 53 pass.

Verified live in this session (read-only): `adlc_forge_pr_view` in both modes and with
`files`, `adlc_forge_pr_list` with `--jq` and `--limit`, and `adlc_forge_pr_checks`
answered through REST on PRs #447 and #448; an unknown PR read `pr-not-found`.

Not changed, follow-ups: `/bugfix` Phase 5, `/wrapup` and the workflow engine's Phase 7
prompt still call `gh pr checks` directly (conventions.md documents them as kept on
purpose); in a cloud session they meet the same refusal. REST's `Head branch was
modified` (a `--match-head-commit` mismatch) still reads `network`.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `partials/forge.sh` — the GitHub REST route, the `api-refused` arm, the mock scenario
- `partials/tests/forge.test.sh` — section 13, the BUG-332 regression tests
- `partials/forge.md` — class list, "The GitHub REST route", the `api-refused` paragraph
- `tools/adlc/forge_mock.py` — `api-refused` in `ERROR_CLASSES`
- `proceed/phases-6-8-ship.md`, `proceed/SKILL.md` — Phase 7 ends at the first `api-refused`
- `proceed/phase-0-setup.md` — Step 0 item 8a: `api-refused` is a blocker at once
- `.adlc/context/conventions.md` — class vocabulary and the REST route
- `harness/{antigravity,claude,codex,copilot}/exec-fence-census.json` — regenerated reach
- `CHANGELOG.md` — Unreleased, Fixed
- `.adlc/bugs/BUG-332-forge-adapter-graphql-refused-in-cloud-sessions.md` — this report

## Deployment

- Merged as #449 (`e6b1779`). The fix is in `partials/forge.sh` and the `/proceed` companions, which ship with the toolkit, so there is no deploy target. It reaches users with the next release, and vendored copies reach them through `/template-drift`.
- Regression tests: off for this project (no `.adlc/config.yml`). Section 13 of `partials/tests/forge.test.sh` covers the bug anyway, with 53 cases that cite BUG-332.
- Lesson: LESSON-962.
