---
id: BUG-338
title: "The id-alloc test harness assumes `git init --bare` points HEAD at main, so its checks fail wherever git's default branch is master or unset"
status: resolved
severity: low
created: 2026-12-16
updated: 2026-12-16
component: "partials/tests"
domain: "adlc"
stack: ["shell", "git"]
concerns: ["test-reliability", "portability"]
tags: [id-alloc, id-recheck, test-harness, init-defaultbranch, ls-remote, cloud-session]
introduced_by: [REQ-518]
attribution: manual
regression_tests: []
regression_waiver: ""
---

## Description

`partials/tests/id-alloc.test.sh` builds a bare "remote" with `git init --bare`, then
pushes its seed commit with `git push origin HEAD:main`. The bare repository's `HEAD`
points at whatever git's `init.defaultBranch` is: `refs/heads/master` when it is unset
or `master`. `main` then exists but `HEAD` names a branch that does not.

`partials/id-alloc.sh` (line 263 at `4cf9e47`) finds the remote tip with
`git ls-remote origin HEAD`. Against such a remote it prints nothing, so the
git-transport scan finds no tip, falls back, and warns that the merged-artifact scan
could not run. Every check that depends on that scan then fails.

The harness is the defect, not `id-alloc.sh`: a forge remote's `HEAD` always names its
default branch. `partials/tests/exec-engine.test.sh` already pins
`init.defaultBranch = main` in its own `$HOME/.gitconfig`, and
`cross-family-review.test.sh` passes `-c init.defaultBranch=...`; `id-alloc.test.sh`
does neither.

## Reproduction Steps

1. In an environment where `git config --get init.defaultBranch` prints nothing (as in
   Claude Code cloud sessions), run `bash partials/tests/id-alloc.test.sh`.
2. Run it again with
   `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=main`.

## Expected Behavior

The harness's result does not depend on the machine's git defaults.

## Actual Behavior

Step 1 prints 21 `FAIL:` lines, for example `recheck collision returns 1 (expected '1',
got '0')` and `recheck collision renumber command (got: WARNING: merged-artifact scan
could not run ...)`. Step 2 prints 3: the two-clone race checks (`two-clone race
distinct 100/101`, `missing req/101 ref`, `ASSUME two-clone race 1/2`), which fail for
another reason that this report does not cover.

Combined with BUG-337, these failures read as `NEW` in every REQ-743 test gate run in
such an environment.

## Environment

- Platform: any machine whose git default branch is `master` or unset; seen in Claude
  Code cloud sessions
- Version: adlc-toolkit `main` at `4cf9e47`

## Evidence

- Reproduced in this session at `4cf9e47`: 21 failures without the setting, 3 with it.
- REQ-747's session hit the same failures (33 across the id-alloc and id-recheck
  harnesses and both shells), and REQ-746's session reports them failing on a clean
  `origin/main` too.
- Attribution: this checkout is shallow, so `git blame` cannot reach the commit that
  introduced the harness's bare-remote setup. Left `attribution: none`.
- Attribution, re-run in /bugfix Phase 2 on an unshallowed clone at `15c8937`:
  `adlc_attr_blame_reqs` over the bare-remote lines returns three distinct REQs:
  REQ-518 (`id-alloc.test.sh:52`, `make_remote_with_branch`, 5b69837), REQ-523
  (`:383`, `make_remote_with_artifacts`, 3e31cb5) and REQ-546 (`:46`, `:530`, `:711`,
  18fbb36); `id-recheck-rewrite.test.sh:43` (34a0525, BUG-294) and `id-alloc.test.sh:759`
  (ee64205) carry no REQ. With 2+ candidates the operator selects.
- Operator selection (2026-12-16): REQ-518, whose `make_remote_with_branch` set up
  the first bare remote without naming its branch; REQ-523's and REQ-546's remotes
  repeat that pattern. Recorded as `attribution: manual`.

## Root Cause

Prior lessons consulted:
- LESSON-962 — One CLI can reach a service through more than one API, and a harness can refuse one of them: list which API each wrapped subcommand uses, keep a route through the one every harness allows, and test the adapter where that refusal happens (score 6)
- LESSON-972 — A fence the exec runner routes can vary only through whole-quoted placeholders: give a new CLI its run-mode options as quoted values, not bare flags (score 5)
- LESSON-907 — A git fetch that names a source and no destination still writes refs: the configured refspec maps it to a tracking ref unless --refmap= says otherwise (score 5)
- LESSON-909 — A guard pattern built from a variable and a literal becomes the literal when the variable is empty, and a test that inherits that variable passes wherever it is set (score 5)
- LESSON-910 — A guard that reads a path as text and a deletion that follows the filesystem can name two directories: resolve the path and the root it is checked against, then delete what was resolved (score 5)

None describes this failure. LESSON-909's second half is the nearest kin: a test whose
outcome depends on something it inherits from the machine instead of setting itself.

**The defect is in the harnesses.** Every bare remote in `partials/tests/id-alloc.test.sh`
(9 sites) and `partials/tests/id-recheck-rewrite.test.sh` (1) was made with plain
`git init -q --bare`. The sandbox `HOME` the harnesses set hides the developer's
`~/.gitconfig`, so the bare repository's `HEAD` comes from git's built-in default
(`refs/heads/master` on git 2.x) or from whatever system or `GIT_CONFIG_*` setting
reaches git. The seed is then pushed to `main` (`git push origin HEAD:main`), so `HEAD`
names a branch that does not exist. `adlc_remote_git_artifact_nums` in
`partials/id-alloc.sh` takes the remote tip from `git ls-remote origin HEAD`, which
prints nothing for a dangling `HEAD`; the scan returns 1, `adlc_remote_artifact_nums`
reports that no scan ran, and every case that needs the merged-artifact scan fails (21
checks in id-alloc, 19 in id-recheck-rewrite, under both `sh` and `bash`).
Contrast, with `init.defaultBranch=master` pinned: a bare made without `-b main` has
`HEAD -> refs/heads/master` and `ls-remote origin HEAD` prints nothing; with `-b main`,
`HEAD -> refs/heads/main` and it prints the seed commit.

**Other harnesses.** `partials/tests/forge.test.sh` (1 site) and
`partials/tests/plugin-route.test.sh` (2 sites) build bare remotes the same way and push
`main`. Neither has a check whose outcome changes with the default branch today (their
results are identical with `main` and unset), but the plugin-route id-alloc case runs the
same scan, so they carry the same latent assumption. Under `tools/`, the Python tests
that build bare remotes without `-b` (`test_renumber.py`, `test_checks.py`,
`test_migrate_home.py`, `test_fence_run.py`, the `tools/delegate` and `tools/launch`
tests, `test_bugfix_regression_contract.py`) push named branches and never read the
remote's `HEAD`; `test_renumber.py`, `test_checks.py` and `test_migrate_home.py` give
the same result with the default branch unset, `main` and `master`. The tests of the
other product code that reads a remote `HEAD` (`tools/adlc/sprint_exec.py`'s
`ls-remote --symref origin HEAD`) already build their remotes with `-b main`
(`exec_helpers.py`). `tools/adlc/harness_probe.py` sets the probe remote's `HEAD` with
`symbolic-ref`. The live e2e scripts under `tools/adlc/tests/e2e/` push named branches
and cannot run here; they are left alone.

**Product code: no change.** `partials/id-alloc.sh` could fall back when
`ls-remote origin HEAD` is empty, as on a self-hosted bare remote whose `HEAD` dangles.
Decided against it. A dangling `HEAD` leaves the remote with no way to say which branch
is its default, so any fallback has to guess a name (`main`, `master`, the integration
branch), and a scan of the wrong branch would be reported as authoritative (rc 0). Today
the failure is loud, not silent: the allocation is flagged degraded and the recheck warns
that the merged-artifact scan could not run, which is the right answer for a remote that
cannot name its default branch. Forges always set `HEAD`, and a self-hosted remote is
repaired on the server with `git symbolic-ref HEAD refs/heads/<default>`, which also fixes
`git clone` checking out nothing there.

**The three two-clone race failures are a separate issue**, not fixed here. They fail
the same with `HEAD` naming `main`. When both machines push their reservation for the
same number at the same moment against a local bare remote, the loser's push does not
come back as `! [rejected] ... (non-fast-forward)`: both saw the ref absent, both sent a
create, and receive-pack's ref transaction refuses the second with
`remote: error: cannot lock ref 'refs/adlc/ids/req/100': reference already exists` and
`! [remote rejected] ... (failed to update ref)`. `adlc_reserve_id` matches
`[remote rejected]` first and classifies it as a policy decline (rc 2, degraded) instead
of a lost race (rc 1), so the loser keeps 100 with "allocated WITHOUT remote reservation"
and no `req/101` ref is pushed. Two raw concurrent pushes reproduce it every time
(30 of 30 here); the full allocator race hits it about 1 time in 15 in a scratch script
and every time in the harness on this machine. Whether a forge can answer a lost create
race the same way is untested; it needs a bug report of its own.

## Resolution

Every bare remote under `partials/tests/` is now made with `git init -q --bare -b main`,
so its `HEAD` names the branch the harness pushes, as a forge remote's `HEAD` names its
default branch, whatever `init.defaultBranch` the machine has. That keeps the harness
honest about real remotes, where pinning `init.defaultBranch` for the whole harness would
also have changed the clones' local branches. `-b` needs git 2.28; the recheck already
needs git 2.29 (`--no-write-fetch-head`), and `exec-engine.test.sh` already uses
`git init -q --bare -b main`. Each changed site cites BUG-338.

`id-alloc.test.sh` gains one case that builds a remote with `init.defaultBranch=master`
pinned and checks that its `HEAD` names `main` and that `ls-remote origin HEAD` returns
the tip, so the harness's independence from the default branch is checked on every run.

`partials/id-alloc.sh` is unchanged (see Root Cause for why). The two-clone race
failures are a separate defect in `adlc_reserve_id`'s push classification and remain.

Verification, each harness under `sh` and `bash`, with git's default branch unset and
with `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=master`:

| Harness | Before (unset) | After (unset and master, both shells) |
|---|---|---|
| `id-alloc.test.sh` | 21 FAIL | only the two-clone race checks (3 FAIL; one `sh` run hit 1; 3 in each of the four runs after the rename) |
| `id-recheck-rewrite.test.sh` | 19 FAIL | 0 FAIL (42 PASS) |
| `forge.test.sh` | 1 FAIL | the same 1 FAIL (`rm: command not found` with no `gh` on PATH; not this bug) |
| `plugin-route.test.sh` | 2 FAIL | the same 2 FAIL (template-drift plugin baseline; not this bug) |

`tools/lint-skills` passes, and its tests pass (1577 passed, 19 skipped).

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `partials/tests/id-alloc.test.sh` — `-b main` on all 9 bare remotes; new BUG-338 case
  checking the remote's `HEAD` under `init.defaultBranch=master`; the three two-clone race
  checks now print the same name on their PASS and FAIL lines, so both outcomes get one
  test ID under BUG-337's rule (they were `two-clone race distinct 100/101`,
  `missing req/101 ref` and `ASSUME two-clone race 1/2` on failure)
- `partials/tests/id-recheck-rewrite.test.sh` — `-b main` on its bare remote
- `partials/tests/forge.test.sh` — `-b main` on the BUG-252 origin
- `partials/tests/plugin-route.test.sh` — `-b main` on the id-alloc and template-drift
  origins
- `.adlc/bugs/BUG-338-id-alloc-tests-assume-default-branch-main.md` — this report

## Deployment

- Merged: PR #471, squash commit `bec10ca`, 2026-12-16.
- Deploy targets: none. The toolkit has no staging or production deploy and no iOS
  target; the fix is in test harnesses, live once merged.
- Regression tests: off for this project (`bugfix.regression_test` is not set in
  `.adlc/config.yml`; set it to `required` to turn them on).
- Lesson: `.adlc/knowledge/lessons/LESSON-974-bare-test-remote-needs-explicit-head.md`
  — create a bare test remote with `-b <branch>` for the branch the test pushes.
- Follow-up: the two-clone race misclassification described in Root Cause is a separate
  defect, to be filed as its own bug.
