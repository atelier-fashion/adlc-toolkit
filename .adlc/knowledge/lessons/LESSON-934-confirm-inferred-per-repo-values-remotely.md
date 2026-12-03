---
id: LESSON-934
title: "In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: confirm it against that repo's own remote before acting on it"
component: "adlc/proceed"
domain: "adlc"
stack: ["git", "python", "markdown", "claude-skills"]
concerns: ["correctness", "reliability"]
tags: ["cross-repo", "sibling", "integration-branch", "config-signals", "inference", "remote-check", "declared-vs-inferred", "step-0", "sprint-exec", "bug-312"]
req: BUG-312
created: 2026-12-03
updated: 2026-12-03
kind: process
evidence: "BUG-312: tools/adlc/tests/test_bug312_sibling_integration_branch.py::test_a_sibling_without_the_signalled_branch_takes_origins_default fails against sprint_exec.py before 8fcf059 (integration_branch returned staging for a sibling whose origin has only main) and passes after it"
confidence: high
enforcement: "test:tools/adlc/tests/test_bug312_sibling_integration_branch.py"
generalizes: []
supersedes: []
---

## What Happened

`/proceed` Step 0 inferred each repo's integration branch from config signals, one of which
is "`.adlc/config.yml` declares `gcp.staging_project`". Configs across participating repos
are mirrors of each other (LESSON-002), so the `infrastructure` sibling repeated the
primary's `gcp` block and the rule picked `staging` for it, but its origin has only `main`.
The REQ-656 Copilot dogfood run stalled after opening worktrees in four repos. The
`sprint-exec` engine had the same rule (REQ-659) and would have refused the run before it
launched.

## Lesson

- Read a signal as a proposal, not a fact. When a value is inferred from config contents
  rather than declared, confirm it against the source that decides it before acting (here,
  the repo's own `origin`, read once with `git ls-remote --symref origin HEAD
  refs/heads/<candidate>`).
- Treat declared and inferred values differently when the check fails. An inferred value
  falls back to what the source says (origin's default branch), and the run reports that
  in one line. A declared value is an instruction: halt and name the key, and never
  substitute anything for it.
- Resolve the value per repo, from that repo's config alone, and record it per repo. A
  sibling never inherits the primary's.
- A source that cannot be read is a refusal, never "value absent": an unreadable remote
  must not quietly trigger the fallback.
- Validate remote-supplied names (origin's HEAD) with the same validator as config values
  before they become a refspec.

## Why It Matters

An inferred value that is wrong fails late and in many places at once. Step 0 had already
created worktrees and branches in every repo before the fetch stalled, so cleaning up meant
work in four repos. Falling back silently for a declared value would have sent a PR to a
branch the operator never chose.

## Applies When

A skill or engine derives a per-repo setting (a branch, project, region or service name)
from config heuristics in a multi-repo setup where sibling configs mirror each other, or
acts on any inferred value whose truth lives in an external system it can cheaply query.
