---
parent: proceed
section: "Phase 5: Verify — the panel route (REQ-745)"
---

# /proceed — The panel route (REQ-745)

Companion to `proceed/SKILL.md`. Its Phase 5 sends you here after the delegate pre-pass and
before the Phase-5 LessonSet: read this file whole, then return to Phase 5. Phase 5 Step A,
Step C, Step D, its subagent-mode paragraph and Phase 6 each name one section of this file.
Run each section where that step says, and nowhere else. **Full lane only:** the lite lane
runs one `lite-reviewer` and no panel, so nothing here runs on it, and the cross-family
reviewer and the arbiter run exactly as their own files say (BR-11).

The router, `tools/adlc/panel_route.py`, decides from the diff which of the four routable
reviewers (quality-reviewer, architecture-reviewer, test-auditor, security-auditor) Step A
dispatches. The reflector and correctness-reviewer are always dispatched (BR-2). Code decides
every skip: you never decide one, never add one, and never drop a reviewer it prints as
`dispatch` (BR-1). Each skip is written to `verify.panel` in the state file with its rule and
reason (`proceed/phases-state.md`), shown in the PR body, and counted per agent by the
run-outcome report. The fences run the installed toolkit's router, never a copy
in the tree under review; when the tree under review is the toolkit itself, the router runs
the copy committed at `origin/<integrationBranch>`, so a branch cannot route its own review
away (BR-9, LESSON-718). Every project input it reads (`.adlc/config.yml`, `.gitattributes`)
is read at that base too.

**No fence here runs on reading this file.** Each waits for the step that names it. Every
fence reads the primary-path `pipeline-state.json` (`<state>`), which Step 0 item 7's lessons
fence creates.

Values, each written as one single-quoted literal with every `'` in it written `'\''`:
`<worktree>` is `repos[<repo-id>].worktree`, `<base-ref>` is `origin/` followed by that repo's
`repos[<repo-id>].integrationBranch`, `<repo-id>` the repo's id in `pipeline-state.json`
`repos`, `<state>` the primary-path `pipeline-state.json`, and `<touched-repos>` how many
repos `pipeline-state.json` marks `touched: true`. In cross-repo mode run each per-repo fence
once per touched repo, in that repo's worktree, one repo after another: every fence rewrites
the state file, so two run at once can lose one repo's record.

The router reads the committed tree. A work tree with uncommitted or untracked changes
(ignored files aside) routes everyone, and the check refuses it, so commit each fix before
you route or check.

## Step A — route each touched repo

Run it after the delegate pre-pass and before the Phase-5 LessonSet. `<candidate-dim>` takes
one value per dimension (`quality`, `architecture`, `test-coverage`, `security`) for which the
pre-pass forwarded at least one validated candidate to this repo's reviewers; repeat the flag
for each. With no candidates, write the flag once with `''`. A candidate in a dimension the
rules would skip dispatches that reviewer, with the candidate (BR-14).

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" route --root '<worktree>' --base '<base-ref>' --state '<state>' --repo-id '<repo-id>' --touched-repos '<touched-repos>' --candidate-dim '<candidate-dim>'
```

It prints one line per panel member, in panel order: `dispatch <agent> <model>` or
`skip <agent> <rule>: <reason>`. Relay the lines. Step A dispatches exactly the `dispatch`
lines for this repo, each with the prompt Phase 5 gives that agent; a `skip` line's agent gets
no dispatch and no checklist. A `panel route: refused …` line on stderr names a
`.adlc/config.yml` entry that tried to widen the skip rules: relay it; the shipped rule
applied (BR-12).

**Exit 2** (any other exit is the same): nothing was recorded and no route exists. Relay its
stderr line, run the fence below, then dispatch all six for this repo. A failed route never
skips anyone.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" record-all --state '<state>' --repo-id '<repo-id>' --reason 'route-failed'
```

## Subagent mode

A `/sprint` pipeline runner routes too, before its checklists, once per touched repo, with
the fence below: the same route, recorded with model `inline`. Run only the checklists of
the reflector, correctness-reviewer and each `dispatch` line; a `skip` line's checklist is not
run. The subagent mode has no pre-pass, so it passes no candidates.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" route --root '<worktree>' --base '<base-ref>' --state '<state>' --repo-id '<repo-id>' --touched-repos '<touched-repos>' --inline
```

On exit 2 (or any other non-zero exit), relay the stderr line, run this fence, and run all six
checklists:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" record-all --state '<state>' --repo-id '<repo-id>' --reason 'route-failed' --inline
```

## After every fix pass — re-route

A fix is new code (LESSON-906). Commit the fix, then run this fence after **every** fix pass,
once per touched repo whose worktree it changed: Step C's (whatever the severity of what it
fixed), the arbiter's pass-2 fix, and each Step C that the full-suite gate sends you back to
(BR-10).

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" reroute --root '<worktree>' --base '<base-ref>' --state '<state>' --repo-id '<repo-id>' --touched-repos '<touched-repos>'
```

In subagent mode run this one instead:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" reroute --root '<worktree>' --base '<base-ref>' --state '<state>' --repo-id '<repo-id>' --touched-repos '<touched-repos>' --inline
```

**Exit 2** (any other exit is the same): relay its stderr line, run this fence, then dispatch
every reviewer this repo's route had skipped. It turns those skips into re-routed dispatches
and keeps them on record, so the `ran` fence below still applies to them:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" record-all --state '<state>' --repo-id '<repo-id>' --reason 'route-failed' --rerouted
```

In subagent mode, the same with `--inline`:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" record-all --state '<state>' --repo-id '<repo-id>' --reason 'route-failed' --rerouted --inline
```

`reroute: none` changes nothing. Each `dispatch <agent> <model>` line is a reviewer the
original route skipped and the fixed diff now routes to. A repo the fix touched for the first
time has no route yet: the re-route routes it, and its reflector and correctness-reviewer run
too, with every reviewer it prints. Dispatch it over this repo's whole
diff (not only the fix), with the prompt Phase 5 gives it. After Step C it runs in Step D
beside the reviewers Step D re-runs, even when nothing Critical or must-fix was fixed and
Step D would otherwise not run; after the arbiter's pass-2 fix, or a later return from the
full-suite gate, it runs once on its own. Its findings join the consolidated list as Step D's
do, and a blocking one is fixed in one more fix pass, which is re-routed like any other. A
reroute never skips a reviewer that was dispatched.

Once those reviewers have returned (or their checklists have run), record that they ran, one
`--agent` per reviewer the re-route printed. `ran` is your attestation: the router cannot see a
dispatch, so run it only for a reviewer whose findings you have:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" ran --state '<state>' --repo-id '<repo-id>' --agent '<rerouted-agent>'
```

Until it runs, the route check below refuses the repo: a re-routed reviewer counts only once
it has run.

## Phase 6 — the route check, then the PR section

**Before any PR is readied**, beside the cross-family, arbiter and spec-attack binding checks
(`proceed/phases-6-8-ship.md` Phase 6), commit everything, then run the route check once per
touched repo. It routes the final diff again and writes nothing.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" check --root '<worktree>' --base '<base-ref>' --state '<state>' --repo-id '<repo-id>' --touched-repos '<touched-repos>'
```

- **Exit 0** (`panel check: ok`): continue with Phase 6.
- **Exit 1**: one `panel check: <repo> …` line per problem: a skip the final diff no longer
  supports (`… <agent> skipped by <rule> no longer holds`), a re-routed reviewer with no `ran`
  record, uncommitted changes, or a base that does not resolve to one ref. Do not push. Commit
  what is uncommitted; otherwise go back to Phase 5, run the re-route fence above for that
  repo, dispatch what it prints, record `ran`, fix what it finds, and run this check again.
  It is not a halt point; leave `currentPhase` and `completedPhases` as they are.
- **Exit 2**: a usage error, or a state file that cannot be read. That is never a pass:
  correct the value and run it again. (A diff that cannot be read routes everyone, so it
  shows as exit 1.)

Then render the skips for the PR body. This fence needs the check above to have exited 0
for every touched repo.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py" pr-section --state '<state>'
```

Put what it prints, verbatim, into every touched repo's PR body under `## Verify`
(`proceed/phases-6-8-ship.md` Phase 6 step 3). Never write or edit it by hand: it lists every
skipped and re-routed reviewer with its repo, rule and reason, or says the whole panel was
dispatched (BR-8).
