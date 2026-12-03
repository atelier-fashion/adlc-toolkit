---
id: ASSUME-014
title: "Copilot CLI matches a multi-token `shell(<argv>:*)` pattern, on both --allow-tool and --deny-tool"
status: validated
req: REQ-656
created: 2026-10-30
resolved: 2026-12-03
---

## Assumption

The printed line spells `--allow-tool 'shell(gh pr view:*)'` and
`--deny-tool 'shell(git push --force:*)'`, assuming Copilot treats a multi-word stem
as a prefix, with `:*` meaning "the stem followed by a space". The page documents `:*`
with a one-word stem (`shell(git:*)`) and shows `shell(git push)` as a deny, but states
no rule for several words, and does not say whether a bare `shell(git push)` takes
trailing arguments.

## Context

`harness/copilot.yml` declares `token-prefix` on this reading (REQ-656 ADR-1, ADR-2). A
pattern that fails to match costs a prompt on an allow. On a deny it loses the hard deny,
but the command still prompts, because BR-6 omits the routine prefix that would have
allowed it. So a wrong assumption fails closed on every command the line names. It would
not hold for a deny the operator relies on while also allowing the base by hand, which is
why the README does not call the allowlist a gate.

## Resolution

Holds on GitHub Copilot CLI 1.0.120, read from `adlc harness probe copilot`, committed as
`.adlc/research/harness-probes/copilot.json` (REQ-732), for the stems the probe tried:

- `--deny-tool`: `multi-token-deny-under-allow` reads `pass`, basis `allow-necessary`. A
  `shell(git push --force:*)` deny refused `git push --force origin HEAD:<ref>` by rule
  under a `shell(git push:*)` allow, and the ref never reached the remote. So a
  three-token stem with `:*` matches the stem followed by further arguments.
- `--allow-tool`: two-token stems with `:*` admit trailing arguments. `shell(git push:*)`
  ran `git push --force origin HEAD:<ref>` (`allow-only-push` reads `pass`), and
  `shell(git -C:*)` ran `git -C <path> push --force …` (`allow-only-git-c` reads `pass`).

Not covered: no three-token allow such as `shell(gh pr view:*)` and no `gh` deny was
launched, and no run tried whether a bare `shell(git push)` takes trailing arguments.

Two limits are about spelling, not stem length. A deny on the plain spelling matches
neither `git -C <path> push --force` (`wrapped-allow` reads `fail`) nor
`X=1 git push --force` (`env-prefix-under-deny` reads `fail`), although the allow matched
past the assignment (`allow-only-env` reads `pass`). `harness/copilot.yml` records both in
`deny_under_allow`, and `never_restore` keeps the allows they would open omitted. The
spellings and goldens are unchanged.
