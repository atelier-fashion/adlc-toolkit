---
id: LESSON-962
title: "One CLI can reach a service through more than one API, and a harness can refuse one of them: list which API each wrapped subcommand uses, keep a route through the one every harness allows, and test the adapter where that refusal happens"
component: "adlc/partials/forge"
domain: "adlc"
stack: ["shell", "github"]
concerns: ["portability", "harness-agnostic", "silent-failure", "testing"]
tags: ["forge-adapter", "graphql", "rest", "gh-pr", "gh-api", "cloud-session", "error-classification", "api-refused", "sandbox"]
bug: BUG-332
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "BUG-332, fix e6b1779 (PR #449). In a Claude Code cloud session on bb7b43f..dfcd8d4, adlc_forge_pr_view, adlc_forge_pr_list and adlc_forge_pr_checks each printed error_class=network with raw=HTTP 403: GitHub GraphQL is not available from Claude Code sessions, while gh api repos/atelier-fashion/adlc-toolkit/pulls/445 returned the PR. partials/tests/forge.test.sh section 13 (53 cases citing BUG-332) failed first at `FAIL: BUG-332 classify the GraphQL refusal (expected 'api-refused', got 'network')` without the fix and passes with it. The wave-1 /proceed runs for REQ-742, REQ-743 and REQ-744 each replaced the adapter by hand with REST calls."
confidence: high
enforcement: test:partials/tests/forge.test.sh
generalizes: []
supersedes: []
---

## What Happened

`partials/forge.sh` wrapped every GitHub PR operation in `gh pr …`: create, ready, edit,
view, list, merge, comment and checks. Its REST calls (`gh api repos/...`) were limited to
branch protection and `commit_prs`. Every developer machine ran `gh` with full access, so
nothing showed that the two families use different GitHub APIs: `gh pr` uses GraphQL, and
`gh api repos/...` uses REST.

A Claude Code cloud session's proxy refuses GitHub GraphQL with an HTTP 403 and allows
REST. Every PR step of `/proceed`, `/architect`, `/wrapup`, `/bugfix`, `/manifest` and
`/sprint` failed there.

The classifier had no arm for the refusal, so it fell to the `network` default, the class
that invites a retry. LESSON-581 warned about that default after BUG-201. BUG-150 and
BUG-292 had each already added an arm for a refusal that fell through to it. The fix
(e6b1779) keeps `gh pr` first and runs each operation once through REST after the refusal.
It also adds the class `api-refused`, which callers stop on instead of retrying.

## Lesson

1. **Know which API each wrapped command uses.** For an adapter over a vendor CLI, write
   down, per operation, the API it reaches (`gh pr` uses GraphQL; `gh api repos/...` uses
   REST). Do the same for any other CLI whose subcommands split across backends. That list
   is the adapter's real dependency surface. "We need `gh`" is not.
2. **Keep one route through the API every harness the toolkit supports allows.** A
   sandbox, a corporate proxy or a fine-grained token can allow one API and refuse the
   other. When the routes differ, try the preferred one and fall back once on the
   refusal's own signature. Never fall back on any error: that turns a real failure into
   a silent second attempt.
3. **A policy refusal gets a class of its own, matched first.** "This environment will
   never allow this" is neither transient nor an auth problem. If it falls through to a
   retryable default, every unattended run loops or stalls at a wait that cannot end. This
   is LESSON-581's rule meeting its fourth new message.
4. **Test the adapter where the refusal happens.** A test `gh` that refuses the preferred
   route with the real message, and answers the other route from fixtures, reproduced
   this. A suite that only ever runs where everything is allowed cannot.

## Why It Matters

The failure only shows in the most restricted environment, and that environment is the
one that runs unattended: cloud sessions and `/sprint` runners. Nobody there sees a stalled
retry. On 2026-12-15, three parallel pipelines each hand-rolled their own REST calls to
open, ready and read their PRs. Each also hit a `network` error that, in Phase 7's CI
wait, would have ended the run `blocked` after two reads.

## Applies When

- Wrapping a vendor CLI (`gh`, `az`, `glab`, cloud SDK CLIs) in a partial or tool that
  skills call.
- Adding an operation to `partials/forge.sh` or any adapter with more than one backend.
- A skill or tool will run under a harness with a network proxy or reduced token scope
  (Claude Code cloud sessions, `/sprint --exec`, CI).
- Adding an arm to an error classifier whose default is a retryable class.
