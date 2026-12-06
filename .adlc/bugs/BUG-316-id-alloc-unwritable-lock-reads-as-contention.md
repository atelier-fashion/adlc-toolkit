---
id: BUG-316
title: "adlc_alloc_id reports an unwritable lock directory as 50 retries of lock contention"
status: resolved
severity: medium
created: 2026-12-05
updated: 2026-12-06
component: "partials/id-alloc"
domain: "adlc"
stack: ["posix-sh"]
concerns: ["concurrency", "error-reporting"]
tags: ["id-alloc", "mkdir-lock", "sandbox", "codex", "permissions"]
introduced_by: [REQ-518]
attribution: derived
---

## Description

`adlc_alloc_id` (`partials/id-alloc.sh`) takes a `mkdir` lock before it reads and
advances a machine-global counter. When the lock directory's parent is not writable
(Codex's workspace-write sandbox keeps `~/.claude` outside the writable area), every
`mkdir` fails, the loop spends its whole 50 × 0.1s budget, and the allocator prints
`ERROR: failed to acquire …/.global-next-req.lock.d after 50 retries — aborting to avoid
duplicate id`. That reads as lock contention, so the operator goes looking for another
allocator instead of the permission problem. Seen twice in a row in the 2026-12-05 Codex
dogfood (REQ-655 `dogfood.md`, finding 3) before Codex asked to run the fence outside
the sandbox.

Investigation found the inverse defect on the same lines: when the lock really is held
by another allocator for the whole budget, the guard `[ -d "$LOCK" ]` is true (the
holder's directory exists), so the allocator enters the critical section without the
lock, allocates, and `rmdir`s the holder's lock on the way out.

## Reproduction Steps

1. Sandbox `HOME`, `echo 500 > $HOME/.claude/.global-next-req`, `chmod 555 $HOME/.claude`.
2. `. partials/id-alloc.sh; adlc_alloc_id req` — ~5.6s, then the "after 50 retries"
   contention message, which never names the permission problem.
3. Restore the mode, `mkdir $HOME/.claude/.global-next-req.lock.d` (a held lock), run
   again — after ~5.5s it prints `500`, exits 0, advances the counter to 501, and the
   holder's lock directory is gone.

## Expected Behavior

- An unwritable lock parent, or a lock `mkdir` that fails while no lock exists
  (EACCES, EPERM, EROFS), fails at once with a message naming the unwritable path and
  saying it is not contention.
- Only an existing lock directory is retried; if it is still held after the budget, the
  allocator aborts without allocating and without removing the holder's lock.

## Actual Behavior

- Permission failure: the full ~5s retry budget, then the contention message.
- Real contention past the budget: allocation proceeds unlocked and deletes the
  holder's lock — the duplicate-id hazard the guard's comment says it prevents.

## Environment

- Platform: macOS (zsh), Codex CLI workspace-write sandbox; any POSIX shell
- Version: adlc-toolkit main at ad6733c

## Root Cause

Prior lessons consulted:
- LESSON-437 — Network operations inside a lock must be forced non-interactive — a credential prompt while holding a mkdir lock hangs every allocator on the machine (score 5)
- LESSON-402 — A status/degraded flag from a function invoked via $(...) must travel on stdout or the return code — an env-var write inside command substitution can never reach the caller (score 5)
- LESSON-014 — POSIX mkdir-locks need a symlink pre-check to defend against TOCTOU swap (score 5)
- LESSON-893 — Codex runs a chained line outside the sandbox only when every command on it has an allow: a tool that needs to leave the sandbox must check that it has (score 4)
- LESSON-887 — On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval: render only what has to leave (score 4)

`partials/id-alloc.sh:690-694` (from REQ-518, ported from LESSON-014's idiom):

```sh
for _ in $(seq 50); do mkdir "$LOCK" 2>/dev/null && break; sleep 0.1; done
[ -d "$LOCK" ] || { echo "ERROR: failed to acquire $LOCK after 50 retries — aborting to avoid duplicate id" >&2; exit 1; }
```

The loop discards why `mkdir` failed (`2>/dev/null`), so it cannot tell EEXIST (a held
lock) from EACCES/EPERM/EROFS (nothing can ever be created there) and retries both. The
guard then tests whether the lock *exists*, not whether *this* allocator created it.
The two outcomes are swapped: the "after 50 retries" message is reachable only when no
lock exists — which is exactly the permission case — while a lock that is held for the
whole budget passes the guard and the critical section runs unlocked. LESSON-014's
canonical idiom has no acquisition check at all; REQ-518 added one keyed on existence.

None of the consulted lessons describes this failure; LESSON-014 and LESSON-437 bound
the fix (keep the symlink pre-check and guard the release; keep the lock region small).

## Resolution

The lock loop in `adlc_alloc_id` now classifies each failed `mkdir` instead of retrying
blind, and the acquisition guard records ownership instead of existence:

- Before the loop, a lock parent that is not writable (`[ ! -w ]`) fails at once with
  `cannot create the <kind> id lock <lock>: <parent> is not writable. This is a
  permission failure, not lock contention …`. A seatbelt denial on macOS is caught here
  (verified with `sandbox-exec` denying writes under the home: 0.07s, path named).
- In the loop, `mkdir`'s error is captured under `LC_ALL=C`. A symlink at the lock path is
  refused (the pre-check, repeated for a swap during the wait); a non-directory at the
  lock path (a REQ-663 tombstone) is refused at once; an existing lock directory is
  contention and is retried. With no lock there, `File exists` means the holder released
  between our `mkdir` and the look, so the loop retries; any other error (EACCES, EPERM,
  EROFS — a sandbox whose `access(2)` says writable but whose `mkdir` is denied) fails at
  once with the same permission message plus `mkdir`'s reason.
- `LOCKED=1` is set only when this allocator's `mkdir` succeeds. A lock still held after
  the 50 × 0.1s budget aborts with `failed to acquire <lock> after 50 retries — another
  allocator holds it; aborting to avoid duplicate id`, allocating nothing and leaving the
  holder's lock in place (it says how to clear a stale one). The text match only chooses
  the message; `LOCKED` alone guards the critical section, so no misread error can let an
  allocator in unlocked.
- The `case` patterns use the leading-paren form: macOS bash 3.2 (`/bin/sh`) reads a bare
  pattern's `)` inside the allocator's `$( … )` as the end of the substitution.

Tests (`partials/tests/id-alloc.test.sh`, the `case_bug316_*` cases) cover a read-only
home, a sandbox-style EPERM with a writable mode (a `mkdir` shim on `PATH`), the EEXIST
release race, a lock held for the whole budget, and a tombstone file. Against the
unfixed allocator 15 assertions failed (the permission cases took 5–6s and printed the
contention message; the held-lock case allocated `300`, advanced the counter and removed
the holder's lock); with the fix all pass under bash, zsh, `/bin/sh` and dash.

## Regression Test

Regression tests: off for this project (no `.adlc/config.yml`). Tests were added anyway;
see Resolution.

## Files Changed

- `partials/id-alloc.sh` — classify lock `mkdir` failures; fail fast on an unwritable
  parent or a non-EEXIST error with no lock present; refuse a non-directory at the lock
  path; guard the critical section on `LOCKED`, not on the lock existing.
- `partials/tests/id-alloc.test.sh` — the five `case_bug316_*` cases.
- `CHANGELOG.md` — Fixed entry; consumers re-sync with `/template-drift`.

## Deployment

Merged as 8ba91e4 (PR #401) on 2026-12-06. No deploy targets: the toolkit ships through
its install and the consumers' `/template-drift` re-sync of `.adlc/partials/id-alloc.sh`.
Lesson captured: LESSON-939.
