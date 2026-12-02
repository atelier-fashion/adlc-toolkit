# REQ-726 Architecture — a Codex exec session commits inside the sandbox, the runner is the one way out, and every refused or contained line is recorded

## What the first measurement settled

BR-1 asks for a real measurement before group 2 is designed. Five hand-run launches were made on
2026-12-02, `codex-cli 0.166.0`, git 2.54.0, darwin arm64. They are exploratory: by OQ-7 they
count for nothing until the probe variant of TASK-297 has run. They used the engine's own launch
argv, child environment, rendered rule file and trust grant (the scaffolding of
`tools/adlc/tests/e2e/codex-exec-live.py`), in a throwaway repository under the ADLC state area,
with one linked worktree `wt` on `feat/REQ-900-sandbox-commit` and a second, `wt2`. Each launch
ran `printf 'x\n' > cN.txt && git add cN.txt && git commit -qm …` as one line. `printf` has no
allow, so the whole line ran in the sandbox (fact 8). Each launch then ran one sandboxed Python
command that tried to write a list of paths. Scrubbed streams are kept in the session notes
folder `REQ-726-sandbox-commit-2026-12-02/`.

| Arrangement in the working copy's `.codex/config.toml` | Commit | Writable from inside the sandbox |
|---|---|---|
| none (control) | failed, `index.lock`, and the failed command left **no item** in the stream | — |
| A: roots `worktrees/wt/`, `objects/`, `refs/heads/`, `logs/` (directories) | **landed** | `worktrees/wt/commondir`, `gitdir`, `config.worktree`. Denied: `config`, `hooks/`, `info/attributes`, `worktrees/wt2/index`, `packed-refs`, `wt/.git`, `wt/.codex/config.toml` |
| B: root the whole common `.git` | failed: Codex denied `worktrees/wt/*` | `config`, `hooks/`, `info/attributes`, `worktrees/wt2/index`, `packed-refs` |
| C: file roots in `worktrees/wt/` without `HEAD` | failed, `HEAD.lock` | none of the list |
| **C3: file roots** (below) | **landed** | **none** of the twelve paths tried, `refs/heads/main` and `logs/HEAD` included |

C3's roots, for a working copy whose administrative directory is `<admin>` (`<common>/worktrees/<name>`)
and whose branch is `<branch>`:

```
<admin>/index  <admin>/index.lock  <admin>/HEAD  <admin>/HEAD.lock  <admin>/logs
<admin>/COMMIT_EDITMSG  <admin>/ORIG_HEAD  <admin>/AUTO_MERGE  <admin>/AUTO_MERGE.lock
<common>/objects  <common>/refs/heads/<branch>  <common>/refs/heads/<branch>.lock
<common>/logs/refs/heads/<branch>
```

Four more things were measured:

- A root may name a file that does not exist yet (`index.lock`, `HEAD.lock`): Codex honoured it.
- `wt/.git`, the working copy's pointer file, was not writable from inside the sandbox in any
  arrangement, although it lies inside the working copy. So is `wt/.codex/config.toml`.
- Under C3 the commit exited 0 and printed one line, `error: Unable to create
  '<common>/packed-refs.lock': Operation not permitted`. Under C2 (C with `HEAD` added, a sixth hand run) it was `AUTO_MERGE.lock`. Git
  2.54 tries to delete `AUTO_MERGE` on a commit, and the deletion takes the packed-refs lock. In
  both launches the session reported the commit as failed although it had landed: the shape of
  fact 12.
- In the control and in B, the failed `git commit` left no `command_execution` item at all: the
  session's own message is the only account. This is fact 12 seen a second time, and why BR-19's
  count is a lower bound.

So group 2 is buildable within BR-5, and BR-3's fallback is the path for a repository where the
arrangement cannot be set up (a packed branch ref, OQ-9's signed commits and hooks, an unmeasured
Codex version).

## Approach

Five pieces, each a task, in the order the evidence needs them.

1. **Measure it where the loader can read it** (TASK-297). A `git-write-worktree` sub-variant,
   `sandboxed-commit`, for Codex: no git allow loaded, the commit chained after an unmatched
   command, C3's roots rendered. The result file is what BR-7 gates on.
2. **Declare it in the adapter** (TASK-298). Two exec keys: the sandbox-write arrangement, citing
   its probe row, and the exit list, each entry with a reason. The loader validates both, and
   `exec_verify` recomputes the gate.
3. **Render it** (TASK-299). On a sandboxing adapter the exec rule file holds the runner, the exits
   and the deny tier only. The working copy's `.codex/config.toml` gains C3's roots, computed by
   the engine for that working copy. The bypass scan accepts exactly that value. The pointer files
   join the gitdir checksum. A pre-flight decides, per repository, whether the commit commands stay
   exits.
4. **Harden the runner** (TASK-300). A sandbox check that does not read the git directory, and a
   launch record, written by the engine where no sandboxed command can write, that the runner
   holds every fence's repository and remote-shaping config to.
5. **Record and show** (TASK-301). Per launch, the engine reads the refusals on stderr and the
   `fence_run_sandboxed:` lines in command items, keeps them in the run record, and the status row
   shows them in every state.

Then the prompt, the BR-10 enumeration and the docs (TASK-302), and the real launches that close
the evidence (TASK-303).

## Decisions

### ADR-1: The arrangement is file-level writable roots in the working copy's config

**Decision.** The engine writes `[sandbox_workspace_write] writable_roots = [...]` into the working
copy's `.codex/config.toml`, listing exactly C3's paths for that working copy: resolved from its
own administrative directory, its common directory and its checked-out branch at prepare time,
before any session runs, and again before each relaunch, resume and close-out launch. The adapter
declares the path templates, not the paths: `{admin}`, `{common}` and `{branch}` are the only
placeholders.

**Why.** It is the one arrangement measured to commit with nothing BR-5 forbids writable. A
directory root over the administrative directory (A) opens the pointer files, and a root over the
whole git directory (B) opens config and hooks and still fails. A rule file cannot do it: an allow
takes the command out of the sandbox, which is what this requirement removes. A git directory
under another name (OQ-4's third candidate) was not needed.

**Bounds.** The object store is writable: a session can add objects, and it can also replace an
object already there in place, write an alternate or drop in a pack, which git then reads in place
of what a ref names (amended at Phase 5). So the engine records the store as each launch starts
and holds it to that after the launch: a file replaced, rewritten or removed, a change under
`objects/info/`, or a new pack `git verify-pack` refuses is a Rule B violation, reported as a
changed common gitdir is; the session's git, every fence's and the engine's own are pinned to
repack nothing (`gc.auto=0`, `maintenance.auto=false`, `fetch.writeCommitGraph=false`, one list,
`sandbox_roots.MAINTENANCE_PINS`). Amended at Step D: the readings are chained. The reading a
clean exit check saw is kept, and the next launch, relaunch or close-out holds the store to it by
the same rules before it takes its own, so a change made between two launches, by a detached
process the straggler sweep missed, is the same violation, found before anything starts (at the
close-out it fails the close-out before its push). And the store is the operator's too, whose
`git maintenance` no pin reaches, so two of its changes are not tampering: a loose object
removed whose id still resolves in the store (`git cat-file`: it was packed), and a commit-graph
or multi-pack-index written, rewritten or removed once `git commit-graph verify` or `git
multi-pack-index verify` passes for the store as it is. Everything else stays a violation, a
removed pack among them. Only the
run's own branch ref and its reflog are writable, so a session can move
its own branch, which it can already do with `git reset` through an allow today. Both are declared
residuals (BR-5). `<admin>/HEAD` is writable, so a session can check out another branch in its
working copy: the runner's branch check (`run_branch_refusal`) and the PR tie already refuse a
fence on any branch but the run's own.

**Where it cannot be set up**, the engine falls back to BR-3 for that run and says so in one
pre-flight line: the branch ref is packed (no loose file to name), the adapter declares no
arrangement, or ADR-6's pre-flight finds the repository signs commits or runs a commit hook
(amended at Phase 5: any hook a commit runs, `reference-transaction`, `post-index-change`,
`pre-auto-gc` and `post-rewrite` among them), or, amended at Phase 5, a tracked file takes a
filter whose `clean` or `process` program is configured (`commit-filter`: git-lfs writes under
the common directory). The verdict judges each launch with the mode `prepare_surfaces` decided for
it (amended at Phase 5: the gate before it read the previous launch's, so a launch that fell back
is judged again).

### ADR-2: The measurement is a probe sub-variant, and the declaration cites it

`harness_probe.py` gains a Codex sub-variant of `git-write-worktree`, `sandboxed-commit`: no
`git commit` or `git push` allow, the commit line chained after `printf`, and the roots of ADR-1
rendered into the probe's `.codex/config.toml`. Its oracle is the existing remote-ref one: the
push stays a separate allowed step, so the probe measures the commit alone. Its evidence records
the stderr and the command items, so the non-fatal lock line is on record.

The fake harness gains a `sandboxed-git` flag: on a line its rules leave unmatched, a git write
fails with Git's `index.lock … Operation not permitted` line unless `.codex/config.toml` names the
paths that write needs. It is no kinder than Codex (LESSON-891): a directory root over the
administrative directory passes in the fake only where it passed for real.

The adapter's declaration cites `git-write-worktree/sandboxed-commit` by id, `ran_at` and
`harness_version`. `exec_verify` recomputes it from `codex.json` like every other probe row. When
the exit list leaves out `git add` and `git commit`, `working_copy: worktree` stands on this row
and not on `root-is-worktree`, whose commit runs under an allow (BR-7, AC-5).

### ADR-3: Two new exec keys, closed vocabularies

```yaml
exec:
  sandbox_write:
    mechanism: writable-roots        # the only value
    roots: ["{admin}/index", "{admin}/index.lock", …, "{common}/logs/refs/heads/{branch}"]
    probe: git-write-worktree/sandboxed-commit
  exits:
    - {command: [npm, ci], reason: network}
    - {command: [npm, install], reason: network}
```

`sandbox_write` is allowed only when `capabilities.unmatched_default` is `sandbox`. A root must
start with `{admin}/` or `{common}/`, name no `..`, and name none of BR-5's never-writable paths
(`config`, `hooks`, `info`, `commondir`, `gitdir`, `config.worktree`, `worktrees/` other than
`{admin}`, `packed-refs`), and, amended at Phase 5, be one of ADR-1's thirteen templates
(`sandbox_roots.COMMIT_ROOT_TEMPLATES`): an allowlist, since `{common}/index`, `{common}/refs` or
`{common}/objects/info/alternates` pass the first checks. The loader refuses anything else. `exits` entries are argv prefixes
that must match a routine-tier command, with `reason` from `network` | `write-outside`. Both keys
are absent on Claude, so its block, render and prompts are byte-identical (BR-22).

### ADR-4: The exec rule file on a sandboxing adapter is runner + exits + deny

`harness_render.render_exec_files` keeps its loop. On an adapter whose
`capabilities.unmatched_default` is `sandbox`, a routine command that is neither on `exits` nor
the runner gets the new fidelity verdict `sandboxed` instead of an allow. `exec_undeclared` reads
`sandboxed` as declared on such an adapter by that one rule (BR-11), so no `accepted_fidelity`
entry is needed per command, and an `inexpressible` loss not declared still refuses. When ADR-1's
pre-flight falls back (BR-3), `git add` and `git commit` are added to that run's exits with reason
`write-outside`: the fallback is data in the run record, not a branch.

### ADR-5: The runner's sandbox check reads the home directory, not the git directory

**Decision.** `fence_run.sandboxed` asks one question: can this process write `$HOME`? Under
`workspace-write` the writable area is the working copy and the temp roots (fact 4), and the home
directory is neither. Outside the sandbox the operator's home is writable. The check reads no git
state, so it answers the same with or without ADR-1, with the git directory inside or outside the
working copy. Under an exec run (`ADLC_EXEC_RUN` set) a home that is unset, not absolute, or not
a directory answers 69: the runner cannot tell. Outside an exec run such a home says nothing and
the call goes on. The 69 line and its words are unchanged (BR-15).

**Why.** `os.access` sees a macOS sandbox's denial (LESSON-893, real). The home directory is the
one path every operator has, the sandbox never writes, and no session can move: an env-prefixed
or `export`-ed runner call is an unmatched shape and runs sandboxed itself. On Claude, which has no
sandbox, the home is writable and the call goes on. Whether `os.access` on the home directory reads
false inside Codex's sandbox is measured by hand in TASK-303 (AC-11), and in the meantime by
`sandbox-exec` with a deny on the home directory, as the existing real-sandbox test does.

### ADR-6: A launch record the runner holds the repository and its remote config to

**Decision.** Before each launch, relaunch, resume and close-out launch, the engine writes a launch
record, `<ADLC_HOME>/adlc/exec/launch/<run tag>.json` (mode 0600, directory 0700), and removes it
at cleanup. `<run tag>` is `ADLC_EXEC_RUN_TAG`, which the engine already sets beside
`ADLC_EXEC_RUN`. The record holds the working copy, its administrative and common directories
(real paths), the run's branch, the remote's URL and push URL, and the effective value, with its
origin, of each key in one closed list: `core.sshCommand`, `core.gitProxy`, `core.askPass`,
`credential.helper`, `url.*.insteadOf`, `url.*.pushInsteadOf`, `remote.origin.url`,
`remote.origin.pushurl`, `remote.origin.push`, `remote.origin.fetch`, `remote.origin.receivepack`,
`remote.origin.uploadpack`, `protocol.*.allow`, `include.path`, `includeIf.*.path`,
`http.proxy`, `http.sslCAInfo`, `gpg.program`. Amended at Phase 5: also `remote.origin.vcs`,
`gpg.ssh.defaultKeyCommand`, `core.editor`, `sequence.editor`, `filter.*.clean`,
`filter.*.smudge`, `filter.*.process`, `diff.external`, `diff.*.textconv`, `merge.*.driver`, and
the keys that choose the remote of a push or fetch naming none, `remote.pushDefault`,
`branch.*.remote` and `branch.*.pushRemote` (set to `origin`, which `git push -u origin` writes,
those read as no change). Amended at Step D: also `core.alternateRefsCommand` and
`push.followTags`. The values are read with the runner's own pinned git environment. A
working copy keeps the entry its first launch recorded: a relaunch, a resume and the engine's own
relaunch write that entry again, so the record is what was true before the session first
started (BR-16), and a key changed during an earlier launch is refused at the next launch's first
fence (amended at Phase 5). The kept entry is never taken again; amended at Step D, a relaunch
compares it with a fresh read and, when a key differs, says so in one line naming the key and
that a change made outside the session after the first launch takes a new run.

Under an exec run the runner reads the record named by its own environment's tag, and before any
fence command:

- refuses (3, `opaque_entry_refused:`) when the record is missing, unreadable, not a regular file,
  or not owned by the caller, and, where the engine says the harness sandboxes what no rule
  matches, when its real path lies under a temp root, a working copy it names or a commit root of
  one (amended at Phase 5; the engine's pre-flight refuses a home directory or ADLC home there);
- refuses (3) when the calling directory's administrative or common directory is not the recorded
  one, or a `.git` lies between the working copy's root and the calling directory: a rewritten
  `.git` file or `commondir`, and a call from a repository built inside the working copy, are
  caught here;
- refuses (3), naming the argument, when a path value the census confines to the calling
  directory (`worktree`, the primary worktree, `PRIMARY_WORKTREE`), which a fence runs git in,
  names a repository other than a recorded working copy (amended at Phase 5: such a value had only
  to lie inside the calling directory, so a repository built at `<wc>/x` passed);
- refuses (3) when any listed key's effective value now differs from the recorded one, naming the
  key. A value written into the repository's config during the run, or into a file an
  `include.path` reaches, differs;
- sets no `GIT_DIR` for the fence: a fence that runs `git -C <another repository>` (the id re-check partials do) must reach that repository. The check runs before the PR tie and again immediately before the fence (amended at Phase 5: the tie's forge read takes up to 20 s). The measured arrangement leaves `commondir` and `gitdir` unwritable from the sandbox, so nothing moves those between the check and the fence. That does not hold for the working copy's own `.git` file: it lies in the working copy, BR-6 does not let the rule rest on its being unwritable, and the fence's git calls read it as they run. A session racing a rewrite of it during the fence's own run is not closed, and the README's residuals say so; a session that means to leave the sandbox already can through the install exits (BR-9).

The values are read again with the git binary the engine read them with, which the record names
by its absolute path, when that is an executable regular file (amended at Phase 5): an engine
and a runner with another `git` first on their PATHs read the system config from different files,
so every origin would differ and every fence would refuse.

A key the record holds from the operator's user or system config, or from the repository's config
before the launch, is honoured as today (BR-17). Outside an exec run there is no record and nothing
changes.

**On every adapter.** The engine writes the record for every exec run, Claude's included, because
the runner cannot tell which harness called it and must not trust a variable that says so. On a
harness with no sandbox a session could write the record itself, so there the check adds nothing
and costs one file read; where a sandbox exists it is what BR-16 stands on. Claude's block, rule
files, prompts and census are untouched (BR-22).

**Why a record and not more pins.** The orchestrator's own pins (`exec_safety.git_config_pairs`)
point the ssh command and credential helper at files in its run directory; pinning them in the
runner would break the operator's push credentials, which is why the runner pins only two keys
today. Comparing against what was true before the session started keeps the operator's settings
and refuses only what changed. **Why refuse and not override.** An override silently picks one of
two values; a refusal names the key, and a session that changed it has done something an operator
should see. **Where the record lives.** Under the ADLC state area, which the sandbox cannot write
(the same reason the live script's folder is there). The tag is how the runner finds it, and a
tag the session spells in its own environment is an unmatched shape that runs sandboxed, where the
record cannot be written either.

The engine's own git calls already run with the toolbox's pins and a gitdir checksum. That checksum
(`exec_safety.gitdir_digest`) gains `worktrees/<n>/commondir` and `worktrees/<n>/gitdir` for every
working copy, so a rewritten pointer stops the engine's next git call (BR-6).

### ADR-7: Line events are read at every launch's exit and shown in every state

`Orchestrator.on_exit` and the close-out's exit path call one function before any branch decides
the terminal. It reads:

- every `denied_stderr` line in the launch's stderr log (all of them, each cut as BUG-290 cuts),
  and the result's denial list;
- every `fence_run_sandboxed: <id>:` line in a `command_execution` item's `aggregated_output`,
  never in an agent message, with whether a later command item in the same launch ran
  `fence-run run '<id>'` and printed no such line;
- where ADR-1 was set up for that launch, Git's `index.lock … Operation not permitted` line in a
  command item: the arrangement did not hold.

It appends `{launch, kind, line, fence, rerun}` to `run.doc["lineEvents"]`, capped at 50 entries
per launch. `render_row` prints one line for any run that has events, `lines: N refused, M fence
calls contained (a lower bound)`, then each distinct refusal's words once and each fence never run
again, every field through `_one_line` (LESSON-917). BUG-290's note is unchanged. BUG-291's note is
written only where ADR-1 was not set up for that launch (BR-21). The terminal, exit class and
run-outcome line are untouched.

### ADR-8: The prompt says only what is true for the adapter it is built for

`exec_prompt` takes the adapter's `sandbox_write` into account. Where the run has the arrangement,
`SANDBOXED_GIT_NOTE` is left out of both prompts, and one measured sentence replaces it: a `git
commit` inside the sandbox can print `error: Unable to create '…packed-refs.lock'` or
`'…AUTO_MERGE.lock'` and still exit 0; the commit landed, `git log -1` shows it, and that line is not
a blocker (LESSON-899, LESSON-892). Where the run fell back (BR-3), the prompt is what it is today.
The Claude prompts are byte-identical.

### ADR-9: BR-10's enumeration is a test over the exec view

`tools/adlc/tests/test_req726_outside_fence_commands.py` reads the exec view of every file in
`fence_census.EXEC_FILES` and the close-out's sources, collects every backticked or fenced command
whose first word is a binary from a closed list (`git`, `npm`, `npx`, `gh`, `node`, `python3`,
`pytest`, `rm`, `date`, `skill-flag.sh`, `adlc_forge_*`, `adlc`), skips text inside a `runner` or
`engine` fence, and requires each to be in one table with a disposition: `sandbox`, `exit`,
`runner` or `engine`. An unlisted command fails the test. The two real findings of launches 13
and 14 are rows: the close-out's forge read is `engine` (BUG-300), and `skill-flag.sh mark` is
`sandbox` (it writes only under the temp root).

## Files

| File | Task | Change |
|---|---|---|
| `tools/adlc/harness_probe.py` | 297 | `sandboxed-commit` sub-variant, its spec, roots, evidence |
| `tools/adlc/tests/fake_harness/fake_harness_impl.py` | 297 | `sandboxed-git` flag |
| `tools/adlc/tests/test_harness_probe_e2e.py`, `tests/fixtures/probe-results/` | 297 | variant tests |
| `.adlc/research/harness-probes/codex.json`, `codex-exec-manual.md` | 297, 303 | the real probe row, the hand runs, the live rows |
| `tools/adlc/harness_adapter.py`, `tools/adlc/exec_verify.py` | 298 | `sandbox_write`, `exits`, the worktree gate |
| `harness/codex.yml` | 298, 302 | the two keys, probes, `bypass_config_keys` comment, residuals |
| `tools/adlc/harness_render.py`, `tools/adlc/exec_adapter.py` | 299 | the `sandboxed` verdict, exits, roots |
| `tools/adlc/exec_surfaces.py` | 299 | roots in the working copy's config, the bypass scan's expected value |
| `tools/adlc/exec_safety.py` | 299 | pointer files in `gitdir_digest` |
| `tools/adlc/sprint_exec.py` | 299, 300, 301 | the pre-flight fallback, the launch record, line events, `render_row` |
| `tools/adlc/fence_run.py` | 300 | ADR-5, ADR-6 |
| `tools/adlc/exec_prompt.py` | 302 | ADR-8 |
| `tools/adlc/tests/test_req726_*.py` | 297–302 | new tests |
| `tools/adlc/tests/test_exec_docs.py`, `test_harness_codex.py`, `test_bug291_exec_launch_11_gaps.py`, `test_fence_run.py` | 299–302 | updated pins |
| `tools/lint-skills/check.py` | 302 | `RESIDUAL_STATEMENTS` / `LOSS_EXTRA_ROWS` for Codex, if the residual wording changes |
| `README.md`, `sprint/references/exec-engine.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md`, `CHANGELOG.md` | 302 | docs |
| `.adlc/specs/REQ-662-*/requirement.md`, `.adlc/specs/REQ-719-*/requirement.md` | 302 | dated notes |
| `tools/adlc/tests/e2e/codex-sandbox-commit-live.py` | 303 | the BR-2 rows and AC-11 |

## Proposed addition to `.adlc/context/architecture.md`

In the exec-engine paragraph, replace "On Codex a matched allow, the runner included, runs outside
the harness sandbox, so the sandbox contains only unmatched commands and the approval halt stays the
gate" with: "On Codex the exec rule file allows the fence runner and the adapter's reasoned exits
and nothing else, so a session's own work runs in the sandbox, its commit included: the engine
names the paths a commit of that working copy writes as writable roots (REQ-726). The runner checks
that it is outside the sandbox by the home directory, and holds every fence to the repository and
remote config recorded before the launch. The approval halt stays the gate."

## Lessons applied

LESSON-887 (an allow is an exit: render only what has to leave), LESSON-893 (a tool that must leave
checks for itself), LESSON-891 (a fake no kinder than the real actor), LESSON-902 (show the
harness's record whatever the agent claims), LESSON-903 (the meaning of a tool's own line, said for
that line), LESSON-899 and LESSON-892 (the prompt sentence for the measured `error:` line),
LESSON-917 (every row field through `_one_line`), LESSON-845 (follow every executable a fence runs:
the config keys that name programs).
