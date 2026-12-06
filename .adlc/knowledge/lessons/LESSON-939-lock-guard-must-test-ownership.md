---
id: LESSON-939
title: "A mkdir lock's acquisition guard must record that THIS process created the lock, and the loop must read mkdir's error: an existence check passes on someone else's lock and blind retries hide a permission failure as contention"
component: "partials/id-alloc"
domain: "adlc"
stack: ["posix-sh", "bash", "zsh"]
concerns: ["concurrency", "correctness", "error-reporting"]
tags: ["mkdir-lock", "acquisition-guard", "ownership", "eexist", "eacces", "eperm", "sandbox", "codex", "retry-loop", "duplicate-id", "bash-3.2", "case-in-command-substitution"]
req: BUG-316
created: 2026-12-06
updated: 2026-12-06
kind: domain
evidence: "BUG-316, fixed in 8ba91e4 (PR #401). partials/id-alloc.sh:690-694 before the fix: `for _ in $(seq 50); do mkdir \"$LOCK\" 2>/dev/null && break; sleep 0.1; done` then `[ -d \"$LOCK\" ] || { … failed to acquire … after 50 retries … }`. partials/tests/id-alloc.test.sh case_bug316_held_lock: on the unfixed tree a pre-created lock dir let adlc_alloc_id print 300, advance the counter to 301 and remove the lock; case_bug316_unwritable_home and case_bug316_sandbox_eperm took 5-6s and printed the contention message (15 assertions failed). With LOCKED set only on a successful mkdir and mkdir's error classified, all pass under bash, zsh, /bin/sh and dash."
confidence: high
enforcement: "test:partials/tests/id-alloc.test.sh"
generalizes: []
supersedes: []
---

## What Happened

The id allocator's lock loop (LESSON-014's idiom plus REQ-518's guard) retried `mkdir`
50 times with its error sent to `/dev/null`, then checked `[ -d "$LOCK" ]`. In Codex's
workspace-write sandbox the home is read-only: every `mkdir` failed with EPERM, the loop
spent ~5s, and since no lock existed the guard fired with "failed to acquire … after 50
retries", which reads as contention. Tracing it showed the guard had the cases swapped:
when another allocator really held the lock past the budget, the directory existed, the
guard passed, the critical section ran unlocked, and its `rmdir` freed the holder's lock.

## Lesson

- **Guard on ownership, not existence.** Set a flag only when this process's `mkdir`
  succeeds (`LOCKED=1`) and enter the critical section only on that flag. `[ -d "$LOCK" ]`
  after the loop is true for any holder's lock, so it lets a waiter in exactly when
  mutual exclusion matters; and the release path then deletes a lock it never took.
- **Read why `mkdir` failed before retrying.** Only EEXIST with the lock present is
  contention. With no lock there, EEXIST is a release race (retry); anything else —
  EACCES, EPERM, EROFS — will never succeed, so fail at once naming the directory.
  Capture the error under `LC_ALL=C` so the text is matchable, and let the match pick only
  the message, never the guard. Check `[ -w parent ]` first as a cheap fast path, but do
  not rely on it alone: a sandbox can deny `mkdir` while `access(2)` says writable.
- **Refuse a non-directory at the lock path** (a tombstone or stray file) at once rather
  than retrying it as if it were held.
- **Inside `$( … )`, write `case` patterns with the leading paren**, `(*"x"*) ;;`:
  macOS bash 3.2 (`/bin/sh`) ends the command substitution at a bare pattern's `)`. zsh
  and dash parse it fine, so only a bash/sh pass catches it.

## Why It Matters

The guard is what keeps two allocators from issuing the same id; an existence check
silently voids it under exactly the contention it was written for. And a permission
failure reported as contention sends the operator hunting for a phantom concurrent run
instead of the sandbox or mode problem, after a 5s stall on every attempt.

## Applies When

- Writing or reviewing any `mkdir`-, `ln`- or `noclobber`-style lock in shell, and the
  check that decides whether the lock was acquired.
- A retry loop that discards the failing command's stderr or errno.
- Running toolkit fences under a sandboxed harness (Codex workspace-write, seatbelt,
  Landlock), where writes outside the workspace fail with EPERM or EACCES.
- Adding a `case` statement inside a `$( … )` in a partial that must run under
  `/bin/sh` on macOS.
