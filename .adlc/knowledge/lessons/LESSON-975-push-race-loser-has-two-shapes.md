---
id: LESSON-975
title: "The loser of a git ref-create race is refused in two places, client or server, and the server's wording changed across git versions: classify from git's own status line for the ref, never from one captured run or from remote: text"
component: "partials/id-alloc"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["concurrency", "correctness", "silent-failure"]
tags: ["git-push", "remote-rejected", "ref-lock", "receive-pack", "reservation", "race", "output-classification", "pre-receive-hook", "id-alloc"]
bug: BUG-339
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "BUG-339, fix f6fe92b (PR #475). adlc_reserve_id (partials/id-alloc.sh) matched `[remote rejected]` first as a degrade, from REQ-546's single captured race (`! [rejected] ... (non-fast-forward)`). Two pushes that both start while the ref is absent give the loser `remote: error: cannot lock ref '<ref>': reference already exists` + `! [remote rejected] <obj> -> <ref> (failed to update ref)` on git 2.43 (40/40 file://, 15/15 git daemon, 15/15 smart HTTP); git 2.51-2.53 receive-pack reports `(reference already exists)` with no remote: line, 2.54+ both (builtin/receive-pack.c, refs.c ref_transaction_error_msg). Before the fix the three two-clone race checks in partials/tests/id-alloc.test.sh failed every run (`got '100','100'`); with adlc_reserve_classify they passed in 44 runs under sh and bash. An observed pre-receive hook printing `cannot lock ref ...: reference already exists (failed to update ref)` gets status `(pre-receive hook declined)`: the `BUG-339 classify:` checks pin that it degrades."
confidence: high
enforcement: test:partials/tests/id-alloc.test.sh
generalizes: []
supersedes: []
---

## What Happened

REQ-546 reserves an id by pushing a fresh commit to a new ref and treats the push's
result as won, race lost (retry the next number) or degraded (no reservation). Its
classifier was written from one captured race, where the loser pushed after the winner's
ref existed and git refused it client-side with `[rejected]`. It matched any
`[remote rejected]` as a policy decline. When both allocators push at the same moment,
both see the ref absent and send a create; receive-pack takes one and fails the other's
ref lock, which arrives as `[remote rejected]`. The loser degraded, kept the winner's
number, and two machines held the same id.

## Lesson

- **A push race has two loser shapes.** If the ref is advertised when the push starts,
  the client refuses it: `! [rejected] ... (fetch first)` (or `non-fast-forward`).
  If both pushes saw it absent, the server refuses the second create at lock time:
  `! [remote rejected] ... (failed to update ref)` with
  `remote: error: cannot lock ref '<ref>': reference already exists` on git <= 2.50,
  `(reference already exists)` alone on 2.51-2.53, both on 2.54+. A test that starts
  two allocators together produces the second shape; a design-time capture made one
  push at a time produces only the first.
- **`failed to update ref` is receive-pack's generic reason** (an unwritable ref store
  gives it too). Treat it as a race only beside the ref-exists line for the same ref;
  `reference already exists` as the status reason is git's own CREATE_EXISTS code.
- **Read the reason from git's status line for your ref, never from a `remote:` line.**
  A hook's stderr reaches the client as `remote: ...` and can contain any words,
  including the race strings; the status line a declined push gets is
  `(pre-receive hook declined)`. A substring match over the whole output cannot tell
  the two apart. Split the output into lines, skip `remote:` lines for the reason, and
  match `[remote rejected]` / `[rejected]` followed by ` -> <ref> (`.
- **Put the classification in a function that takes the exit code and output**, so each
  shape can be tested without staging a real race.

## Why It Matters

Misreading a race as a decline is silent: the allocator warns about a degraded
reservation and returns a number another machine already holds. Misreading a decline as
a race is the opposite failure: the retry loop spins against a server that will never
accept the namespace.

## Applies When

- Code decides what to do from `git push` output: retry, degrade, fail.
- Several clients may create the same ref concurrently (reservations, locks, tags).
- A classification rule rests on output captured during design rather than on what the
  server's code can print, or matches substrings anywhere in pushed output.
