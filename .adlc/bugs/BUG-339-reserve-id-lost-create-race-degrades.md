---
id: BUG-339
title: "adlc_reserve_id treats a lost ref-create race (`[remote rejected] ... failed to update ref`) as a degrade, so the loser keeps the number and two machines hold the same id"
status: open
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "partials/id-alloc"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["concurrency", "correctness", "silent-failure"]
tags: [id-alloc, reservation, race, remote-rejected, ref-lock, duplicate-id, req-546]
introduced_by: []
attribution: none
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

(filled during investigation; the likely fix is to classify a `[remote rejected]` whose
reason is `failed to update ref` or whose remote error says `reference already exists`
/ `cannot lock ref` as a lost race (return 1), and keep returning 2 for policy declines:
`pre-receive hook declined`, protected refs, `denied`. Confirm GitHub's wording before
relying on the exact strings.)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
