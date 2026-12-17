---
id: BUG-339
title: "adlc_reserve_id treats a lost ref-create race (`[remote rejected] ... failed to update ref`) as a degrade, so the loser keeps the number and two machines hold the same id"
status: resolved
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "partials/id-alloc"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["concurrency", "correctness", "silent-failure"]
tags: [id-alloc, reservation, race, remote-rejected, ref-lock, duplicate-id, req-546]
introduced_by: [REQ-546]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

REQ-546 reserves an id by pushing a fresh root commit to
`refs/adlc/ids/<kind>/<num>`. `adlc_reserve_id` in `partials/id-alloc.sh` (around line
401 at `773db8d`) sorts the push result into won (0), race lost (1, retry at the next
number) and degraded (2, allocate without a remote reservation). Its comment says the
classification is empirical: a lost race exits with `! [rejected] ... (non-fast-forward)`,
and a server-policy decline with `! [remote rejected] ... (pre-receive hook declined)`.
So it matches `[remote rejected]` first and returns 2:

```sh
case "$adlc_ri_out" in
  *"[remote rejected]"*|*"pre-receive hook declined"*|*"protected branch"*|*"denied"*) return 2 ;;
esac
case "$adlc_ri_out" in
  *"[rejected]"*) return 1 ;;
esac
```

A non-fast-forward rejection only happens when the ref already exists when the push
starts. When two allocators push at the same moment, both see the ref absent and both
send a create. The server accepts one, and the other fails to take the ref lock:

```
! [remote rejected] <obj> -> refs/adlc/ids/req/100 (failed to update ref)
remote: error: cannot lock ref 'refs/adlc/ids/req/100': reference already exists
```

That output matches the first case, so the loser returns 2, reports the id as
"allocated WITHOUT remote reservation", and keeps the number the winner reserved. Two
machines now hold the same id. `adlc_recheck_id` may catch the collision later, but
only if it runs before the id is used in a branch, a PR or a commit.

## Reproduction Steps

1. Run `partials/tests/id-alloc.test.sh` (after BUG-338, under any `init.defaultBranch`).
2. Or push two different objects to the same new ref of one local bare remote at the
   same moment: `git push origin <objA>:refs/adlc/ids/req/100 & git push origin
   <objB>:refs/adlc/ids/req/100 & wait`.

## Expected Behavior

The loser of a create race returns 1 and retries at the next number, so the two
allocators end with distinct ids (100 and 101), each with its reservation ref on the
remote.

## Actual Behavior

The three two-clone race checks fail every run: both clones get `100` (and both
`ASSUME` clones get `1`), and only `req/100` exists on the remote. The raw two-push
experiment showed the `[remote rejected] (failed to update ref)` output 30 of 30 times in the
BUG-338 session, and 5 of 5 in a separate rerun.

## Environment

- Platform: any; reproduced against a local bare remote in a Claude Code cloud session
- Version: adlc-toolkit `main` at `773db8d`
- Not yet checked: what GitHub's receive-pack prints for a lost create race. If it also
  answers `[remote rejected] ... failed to update ref` / `reference already exists`, the
  defect affects real parallel `/sprint` runs, not only the local harness.

## Evidence

- Found while fixing BUG-338 (session report; recorded in BUG-338's Root Cause): with the
  bare-remote HEAD fixed, the only id-alloc failures left were these three race checks.
- `adlc_reserve_id`'s own comment documents the assumption that a lost race is a
  non-fast-forward rejection; the observed output contradicts it.
- Attribution: the reservation push is REQ-546's (its comment cites REQ-546 BR-1 to
  BR-6), but this checkout is shallow and `git blame` cannot confirm the commit, so
  `attribution: none` until `/bugfix` derives it.

## Root Cause

Prior lessons consulted:
- LESSON-939 — A mkdir lock's acquisition guard must record that THIS process created the lock, and the loop must read mkdir's error: an existence check passes on someone else's lock and blind retries hide a permission failure as contention (score 10)
- LESSON-402 — A status/degraded flag from a function invoked via $(...) must travel on stdout or the return code — an env-var write inside command substitution can never reach the caller (score 7)
- LESSON-963 — A check on another module's output must be tested against that module's writer, not a shape remembered from reading it (score 6)
- LESSON-971 — A check that free text names a path must match whole path tokens, not substrings: a short cited path is inside almost any longer one (score 6)
- LESSON-961 — A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate (score 6)

LESSON-963 describes this failure: the classifier was written against the output of one
race shape captured during REQ-546's design, not against what receive-pack writes for a
race in general. LESSON-971's rule applies to the fix: a substring match over the whole
output lets a hook's text (`remote: ...`) pass for git's status line. LESSON-939 is the
same family (a retry loop must read why an attempt failed) on the lock side.

**The defect.** `adlc_reserve_id` (`partials/id-alloc.sh`, REQ-546) classified a failed
reservation push by substring, `[remote rejected]` first as a degrade, then `[rejected]`
as a race. A lost race comes in two shapes, and only one is a client-side `[rejected]`:

- The ref already exists when the loser's push starts. The client refuses the push
  itself: `! [rejected] <obj> -> <ref> (fetch first)` (the loser lacks the winner's
  object, so `fetch first` is the usual reason, not the `non-fast-forward` the comment
  named). This shape was classified correctly.
- Both pushes start while the ref is absent and both send a create. receive-pack takes
  one; the other's ref transaction fails the lock. That is a `[remote rejected]`, so the
  loser returned 2 (degraded), warned "allocated WITHOUT remote reservation", and kept
  the winner's number. This is the shape the two-clone race checks produce every run,
  because their two allocators start together.

**What a lost create race prints**, by server version:

| Server git | `remote:` line | status line reason |
|---|---|---|
| ≤ 2.50 | `remote: error: cannot lock ref '<ref>': reference already exists` | `(failed to update ref)` |
| 2.51 – 2.53 | none | `(reference already exists)` |
| ≥ 2.54 | `remote: error: cannot lock ref '<ref>': reference already exists` | `(reference already exists)` |

Evidence for each row:
- ≤ 2.50, observed: two pushes of different objects to the same new ref, at the same
  moment, against a local bare remote on git 2.43.0: 40 of 40 over file://, 15 of 15 over
  `git daemon` (git://) and 15 of 15 over smart HTTP (`git http-backend`) printed exactly
  the first row. Read in source: git 2.48.1's `builtin/receive-pack.c` `update()` sets
  `ret = "failed to update ref"` after `rp_error("%s", err.buf)`.
- 2.51 and later, read in source only (building git 2.55 here was refused): receive-pack
  runs non-atomic pushes as one batched transaction with `REF_TRANSACTION_ALLOW_FAILURE`;
  a rejected update's reason is `ref_transaction_error_msg(err)`, which is `reference
  already exists` for `REF_TRANSACTION_ERROR_CREATE_EXISTS` (`refs.c`), the code both
  `refs/files-backend.c` and `refs/reftable-backend.c` return with `cannot lock ref '%s':
  reference already exists`. In 2.51.0 `ref_transaction_rejection_handler` drops the
  details; 2.54's release notes record the fix ("lost detailed error output"), and in
  2.55.0 the handler calls `rp_error("%s", details)`. `failed to update ref` remains
  receive-pack's reason for `REF_TRANSACTION_ERROR_GENERIC`.
- Unverified: what GitHub's and Azure DevOps's receive-pack print for a lost create. Both
  run their own ref-update layer, and neither can be raced from this session (pushing
  `refs/adlc/ids/*` to GitHub is refused with HTTP 403 here). The fix degrades on any
  shape it does not recognize, as the code did before, and `adlc_recheck_id` still
  catches a duplicate before push.

**Policy declines and other failures** (all degrade, never retry, BR-4):
- `pre-receive hook declined`, `hook declined`, `deny updating a hidden ref`, and a
  forge's own reasons, on git's status line.
- `failed to update ref` without the ref-exists line: an unwritable or full ref store
  gives it, with `cannot lock ref '<ref>': Unable to create '...lock': Permission denied`
  or similar.
- Transport and auth failures, exit 128.

A hook's stderr reaches the client as `remote: ...` and can say anything. Observed: a
pre-receive hook that prints `cannot lock ref 'refs/adlc/ids/req/7': reference already
exists (failed to update ref)` yields `remote: cannot lock ref ... (failed to update ref)`
and the status line `(pre-receive hook declined)`. A substring match over the whole output
(both strings present) would call that a race and spin the retry loop. So the reason has
to come from git's status line for the reservation ref, which a hook cannot write.

Secondary: the old match also degraded any output containing `denied` anywhere, and raced
on `[rejected]` for any ref. Both are gone with the line-based read.

## Resolution

New function `adlc_reserve_classify <ref> <push-exit-code> <push-output>` in
`partials/id-alloc.sh`; `adlc_reserve_id` calls it and records its own reservation only
when it returns 0. It returns:
- 0 when the push exited 0 (the exit code alone says won, never the output);
- 1 (race lost, retry the next number) when git's own status line for `<ref>` is a
  client-side `[rejected]`, or a `[remote rejected]` whose reason is `reference already
  exists`, or one whose reason is `failed to update ref` and the output also carries
  `remote: ... cannot lock ref '<ref>': reference already exists` for the same ref;
- 2 (degraded) otherwise.

It reads the output line by line, strips a trailing CR, tolerates a color reset after
the `[remote rejected]` tag, and never takes the reason from a
`remote:` line. Requiring the ref-exists line beside `failed to update ref` keeps a
generic ref-store failure a degrade; `reference already exists` as the status reason is
enough alone because git 2.51 to 2.53 print no `remote:` line, and it is git's own code,
never a hook's.

The comment above `adlc_reserve_id` no longer claims a lost race is always
`non-fast-forward`; the classification rationale now sits above
`adlc_reserve_classify`. REQ-546's architecture table lists both race shapes and the
version split, with a "Corrected by BUG-339" note. `partials/id-alloc.md` does not exist.

`partials/tests/id-alloc.test.sh` gains 15 `BUG-339 classify:` checks that feed the
classifier each output shape with no real race: won; the lost create race in all three
server-version shapes, with CRLF line ends and with a colored (`color.push=always`) status line; the client `fetch first` and
`non-fast-forward` rejections; and, as degrades, a pre-receive decline, a decline whose
hook message mentions the lock and `(failed to update ref)`, a `failed to update ref`
from an unwritable store, one whose ref-exists line names another ref, a hidden-ref
decline, a transport failure and an HTTP 403.

Verification: before the fix, the three two-clone race checks failed under `sh` and `bash`
(`got '100','100'`, `req/100` only, `got '1','1'`). After it, on the final tree, `id-alloc.test.sh` (126
checks) and `id-recheck-rewrite.test.sh` (42) pass under `sh` (dash) and `bash`, with
`init.defaultBranch` unset and set to `master`; 10 further runs under each shell (20 runs,
60 race checks) all passed, with each machine winning in some runs (an earlier round of
24 runs on the fix before the color hardening also passed); `tools/lint-skills` passes.
zsh is not installed in this environment.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `partials/id-alloc.sh` — `adlc_reserve_classify` added; `adlc_reserve_id` calls it;
  header comment corrected.
- `partials/tests/id-alloc.test.sh` — 15 `BUG-339 classify:` checks.
- `.adlc/specs/REQ-546-atomic-remote-id-reservation/architecture.md` — the empirical
  table and the classifier rule, corrected.
- `CHANGELOG.md` — `[Unreleased]` `### Fixed` entry.
- `.adlc/bugs/BUG-339-reserve-id-lost-create-race-degrades.md` — this report.

## Deployment

- Merged: PR #475, squash `f6fe92b`, 2026-12-16.
- No deploy target: the toolkit has no services or app builds. Consumer projects pick up
  the fixed `partials/id-alloc.sh` when they re-run `/init` (`/adlc:init` on the plugin
  install).
- Lesson: `.adlc/knowledge/lessons/LESSON-975-push-race-loser-has-two-shapes.md`.
- Still unverified:
  - what GitHub's and Azure DevOps's receive-pack print for a lost create race (pushing
    `refs/adlc/ids/*` is refused with HTTP 403 in cloud sessions); an unrecognized shape
    degrades, and `adlc_recheck_id` still catches a duplicate before push;
  - git 2.51 and later: their output was read in git's source, not run;
  - zsh: the tests ran under `sh` (dash) and `bash` only.
