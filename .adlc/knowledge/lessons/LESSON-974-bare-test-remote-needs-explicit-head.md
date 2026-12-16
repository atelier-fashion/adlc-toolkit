---
id: LESSON-974
title: "A bare test remote's HEAD comes from the machine's init.defaultBranch: create it with -b <branch> for the branch the test pushes, or code that reads the remote's HEAD sees nothing"
component: "adlc/partials/tests"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["testing", "portability", "test-reliability"]
tags: ["git-init-bare", "init-defaultbranch", "ls-remote", "remote-head", "test-harness", "bare-remote", "cloud-session", "id-alloc"]
bug: BUG-338
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "BUG-338, fix bec10ca (PR #471). partials/tests/id-alloc.test.sh built its remotes with `git init -q --bare` and pushed `HEAD:main`; with init.defaultBranch unset (git 2.x default master) the remote's HEAD named refs/heads/master, `git ls-remote origin HEAD` in adlc_remote_git_artifact_nums (partials/id-alloc.sh) printed nothing, and 21 id-alloc and 19 id-recheck-rewrite checks failed, first `recheck collision returns 1 (expected '1', got '0')`. With `git init -q --bare -b main` the same runs, under sh and bash with the default branch unset and master, leave only the unrelated two-clone race checks; the new case `BUG-338: bare remote HEAD names main under init.defaultBranch=master` checks it."
confidence: high
enforcement: test:partials/tests/id-alloc.test.sh
generalizes: []
supersedes: []
---

## What Happened

The id-alloc and id-recheck-rewrite harnesses stood a local bare repository in for the
forge remote and pushed their seed commit to `main`. `git init --bare` points the new
repository's `HEAD` at `init.defaultBranch`, and the harnesses' sandbox `HOME` hides the
developer's gitconfig, so on git 2.x `HEAD` named `master`, a branch that never existed.
The allocator reads the remote tip with `git ls-remote origin HEAD`, which prints nothing
for a dangling `HEAD`, so every check that needed the merged-artifact scan failed. The
harnesses passed wherever something (a system gitconfig, a newer git, an environment
variable) made the default `main`, and failed in Claude Code cloud sessions, where it is
unset.

## Lesson

1. **Name the branch when you create a bare test remote.** Write
   `git init --bare -b <branch>` (git 2.28) for the branch the test pushes, or run
   `git -C <bare> symbolic-ref HEAD refs/heads/<branch>` after it. A forge remote's `HEAD`
   always names its default branch; a bare repository's only does if you say so.
2. **Prefer that to pinning `init.defaultBranch` for the whole harness.** Pinning also
   changes every clone's local branch, so it hides the same assumption one level down;
   naming the remote's `HEAD` models the real remote and leaves the rest of the machine's
   defaults alone.
3. **Run the harness with the default branch set both ways before trusting it.**
   `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=master`
   (and `main`) overrides every config file for one run. A result that changes between
   the two depends on the machine, not on the code under test.
4. **Product code that reads a remote's `HEAD` should not guess when it dangles.** A
   dangling `HEAD` cannot name the default branch; degrade loudly instead of scanning a
   guessed branch and calling the result authoritative (BUG-338's decision for
   `partials/id-alloc.sh`).

## Why It Matters

A harness whose outcome depends on the machine's git defaults reads as a product
regression wherever those defaults differ: BUG-338's failures showed up as `NEW` in the
REQ-743 test gate of every cloud session, and REQ-746's and REQ-747's sessions each
stopped to diagnose them on a clean `origin/main`.

## Applies When

A test, probe or e2e script creates a bare repository as a stand-in remote, especially
when the code under test reads the remote's default branch: `git ls-remote origin HEAD`,
`ls-remote --symref`, `refs/remotes/origin/HEAD`, `git remote set-head -a`, or a
`git clone` that should check something out.
