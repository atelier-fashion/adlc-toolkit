# REQ-745 — Architecture

## Approach

One standard-library engine, `tools/adlc/panel_route.py`, decides which Phase-5 reviewers
run, from the diff alone, and is the one writer of the new `verify.panel` state key. The
pipeline text, the `/sprint --workflow` engine and the exec engine only call it and dispatch
what it prints. The model never decides a skip (BR-1): the text gives it no rule to apply,
only a fence to run and a list to follow.

```
Phase 5 entry
   │ delegate pre-pass (candidates by dimension)
   ▼
panel_route.py route  ──► verify.panel[repo] = 6 entries (dispatched | skipped + rule + reason)
   │ prints `dispatch <agent> <model>` / `skip <agent> <rule>: <reason>`
   ▼
Step A dispatches the `dispatch` lines only (reflector + correctness always)
   │
Step C fix pass ─► panel_route.py reroute ─► newly routed reviewers dispatched over the diff
   │ (also after arbiter pass-2's fix and each full-suite-gate return to Step C)
Step D (unchanged trigger) + the rerouted reviewers
   ▼
Phase 6: panel_route.py check (exit 1 = back to Phase 5) ; pr-section → PR body Verify
```

## The engine (`tools/adlc/panel_route.py`)

Verbs: `route`, `reroute`, `check`, `pr-section`, `replay`. Exit 0 on a route, 1 on a check
or replay that lists something, 2 on a usage or I/O error (never a route: a caller with exit 2
dispatches the whole panel, and `record-all` writes that).

**Inputs.** `--root <worktree>`, `--base <rev>` (the fences pass `origin/<integrationBranch>`),
`--state <primary-path pipeline-state.json>`, `--repo-id <id>`, `--touched-repos <n>`,
`--candidate-dim <dim>` (repeatable, BR-14), `--inline` (subagent mode: model `inline`).
The diff is `merge-base(base, HEAD)..HEAD`; `replay` takes `--base` and `--head` revisions.

**Facts per changed path** (from `git diff --raw -z` and `git diff -U0` of the same range):

| class | membership |
|---|---|
| `prose` | `.md`, `.markdown`, `.txt`, `.rst`, `.adoc`, except the BR-4 exclusions: `SKILL.md`, any Markdown in a directory holding a `SKILL.md` (or its `references/`), anything under `agents/`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md` |
| `code` | a closed extension list (`.py .js .mjs .cjs .ts .tsx .jsx .sh .bash .zsh .rb .go .rs .java .kt .swift .c .h .cc .cpp .hpp .php .pl .ps1 .lua`), or mode `100755`, or a first line `#!` |
| `data` | `.yml .yaml .json .toml .ini .cfg .xml .csv .lock` |
| `harness-md` | the excluded Markdown above: never prose |
| `unclassified` | anything else (BR-3), a symlink or submodule mode, or a binary diff |

Per path the engine also records: `fence_edit` (a hunk line inside a fenced block, or a fence
delimiter, in the old or new text: fences computed from each side's whole file at its
revision), `frontmatter_edit`, `test_file` (a `tests/`, `test/`, `__tests__/` segment, or
`test_*.py`, `*_test.*`, `*.test.*`, `*.spec.*`), `access` (the BR-4 list, plus
`lane_check.DEFAULT_BLOCKED_PATHS` and the base's `lanes.lite.blocked_paths`), `named_by_test`
(BR-5: `git grep -F` at the base over test files for the path, or for its file name in a test
file that also holds its parent directory's name), `generated` (BR-7: `git check-attr
--source=<base>` reports `linguist-generated` or `linguist-vendored` `set`/`true`),
`component` (first segment) and `surface` (BR-6's path list and line patterns).

**The rules** (`RULES`, a closed tuple, `RULES_VERSION = 1`):

| rule id | reviewer | skips when |
|---|---|---|
| `security-prose-only` | security-auditor | every path `prose`, no fence or front-matter edit, none `access` |
| `tests-no-testable-source` | test-auditor | no `code`, no `test_file`, no `harness-md`, no fence edit, no Markdown `named_by_test`; every path `prose` |
| `architecture-single-component` | architecture-reviewer | one `component`, no `surface`, `--touched-repos` is 1 |
| `quality-generated-only` | quality-reviewer | every path `generated` |

Precedence, checked before any rule: an `unclassified` path, or a change to
`.adlc/config.yml` or `.gitattributes` (BR-9), dispatches everyone with no rule fired.
After the rules: the config's `proceed.panel.dispatch` list (BR-12) and a `--candidate-dim`
in a reviewer's dimension (BR-14) turn that reviewer's skip back into a dispatch. reflector
and correctness-reviewer are never in `RULES` and are always dispatched (BR-2).

**Config (BR-12).** `.adlc/config.yml` is read at the base revision only (`git cat-file`),
parsed with `harness_yaml` from the installed toolkit. The one key is
`proceed.panel.dispatch: [<agent>, …]`. Any other key under `proceed.panel` is a widening
entry: one stderr line `panel route: refused proceed.panel.<key>: the config may only add
reviewers (BR-12); the shipped rules apply`. An agent name outside the four routable ones is
refused the same way. A config that does not parse dispatches everyone (a narrowing entry
it may hold is never lost).

**Where its code comes from (BR-9, LESSON-718).** The fence runs the installed toolkit's copy
(`$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py`). Before anything else it asks whether the tree
under review is itself a toolkit: `git -C <root> cat-file -e HEAD:tools/adlc/panel_route.py`.
When it is (this repository, or a symlink install's own clone), the engine reads
`tools/adlc/panel_route.py` from the base revision with `git show`, executes that text as a
fresh module, and hands it the arguments. Only one hop happens: the `_ADLC_BASE_LOADED`
global placed in that module's namespace stops a second. `ADLC_PANEL_ROUTE_BASE_LOADED=1` is set
only while the base copy runs, for an older base that knows only that guard, and an inherited
value is never honoured, so a caller's environment cannot turn the hop off. A base without
the router (this REQ's own run) dispatches everyone with reason `no router at <base>`. A
branch's edit to the router therefore never routes its own review.

**State (`verify.panel`).** The engine replaces the given repo's entries in one atomic write
(temp file + `os.replace`, the `run_outcome.write_state` pattern) to the primary-path copy:
`{agent, repo, status, rule?, reason?, model?, at}`; `model` is the agent file's `model:`
front-matter value read from the installed toolkit's `agents/<name>.md` (`inherit` when it has
none), or `inline`. `run_outcome.py record-verify` keeps an existing `verify.panel` (it
rebuilds `verify` today and would drop it).

**reroute / check.** `reroute` routes the current diff again and, for each entry recorded
`skipped` whose reviewer the new route dispatches, rewrites the entry `dispatched` with
`rerouted: true` and prints `dispatch <agent> <model>`; it never turns a dispatch into a skip.
`check` routes the final diff and exits 1 with one `panel check: <repo> <agent> skipped by
<rule> no longer holds` line per such entry, without writing.

**replay (BR-13).** `replay --panel <file> --root <repo> --base <rev> --head <rev>` routes
that diff, then lists every finding with `verdict: upheld` whose `raisedBy` holds only
skipped reviewers (`lost <ref> <rule> …`), prints `rule <id> fired <n>` for every rule and
`rule <id> not exercised` for each that fired on no replayed run. Exit 1 when it lists a lost
finding.

**pr-section.** Prints the `### Panel route` block for the PR body's Verify section: one
`- <agent> skipped in <repo>: <rule> — <reason>` line per skip, or `All six reviewers
dispatched.`

## Run outcome and the skip report

`run_outcome.build_record` adds `panelSkips` (`{agent: "<n>"}`, the four routable agents,
strings, summed over repos) right after `phaseAgents` when `verify.panel` exists; it has no
`status` key and no inner key a flat reader names (the REQ-742 ADR-1 placement rule).
`check-run-outcomes.sh --skips [--window <N>d]` prints `<agent>\t<skips>\t<runs>` per
reviewer over the latest line per REQ that carries `panelSkips`, with the `--cost` exit
contract (absent log → rc 0 silent, nothing in window → `no runs in <N>d window`, corrupt → rc 1).

## Pipeline text

A new read-and-follow companion, `proceed/phases-panel-route.md`, holds the fences: Step A's
route (once per touched repo, after the pre-pass and before the LessonSet), the reroute
after each fix pass, the subagent-mode form (`--inline`), and Phase 6's check and
pr-section. `proceed/SKILL.md` Phase 5 gets one pointer sentence (the companion pattern of
REQ-722/723/747) and its Step A/D sentences say "the routed reviewers". The skill budget is
tight (492 of 500 lines) and REQ-746 edits the same file, so the pointer replaces wording in
existing lines rather than adding many. `phases-6-8-ship.md` Phase 6 runs the check with the
other binding checks and puts `pr-section`'s output in the Verify section;
`phases-state.md` documents `verify.panel`; `agents/pipeline-runner.md` names the
subagent-mode fence. `exec_prompt.PIPELINE_SOURCES` delivers the companion; `fence_census`
gets the placeholders it needs and the engine's reach; the goldens are regenerated.

## Workflow engine

`verify()` runs one `panel-route` leaf per touched repo after the pre-pass (it runs the route
fence and returns a `PANEL_ROUTE` object). Pure helpers, tested: `routeOutcome(value)` (a
value it cannot trust is the full panel, and the caller then runs a `record-all` leaf, as
`crossFamilyOutcome` does for its record) and `routedMembers(PANEL, outcome)` (reflector and
correctness always kept). After the pass-1 fix, a `reroute` leaf per repo adds its newly
dispatched members to the Step D fan-out for that repo, whether or not `fixedPairs` names
them. The PR-body leaf gets the `pr-section` text.

Added at Phase 5 (Step C and Step D of this REQ's own review):

- **Every fix pass re-routes.** After the pass-1 fix, the pass-2 fix and a full-suite-gate fix,
  `runPanelReroute` runs per repo with a skip left, `dispatchRerouted` runs each reviewer it
  flips over the whole diff, and one `panel-ran` leaf per repo runs `ran` for the reviewers
  that returned. An untrusted re-route records with `record-all --rerouted`, which keeps the
  Step A skips on record as re-routed dispatches.
- **Late findings hold (ADR-6).** A blocking finding from a reviewer dispatched after the
  pass-2 fix or the gate fix holds the REQ as `blocked` / `panel-route`, its detail lines
  prefixed `late: `; the gate's late findings are recorded with `recordVerify` first.
- **Phase 6.** The PR leaf runs `check` per repo beside the other binding checks and puts
  `pr-section` under `## Verify`; `panelHold` holds a refused or unreported check as
  `blocked` / `panel-route`. Repo records (id, branch, worktree) are validated before any
  panel fence is built; an invalid one records the whole panel.

The engine verbs grew with them: `ran --state S --repo-id ID --agent A...` records that a
re-routed reviewer ran, and `check` also refuses a re-routed reviewer with no `ran`, a dirty
work tree, an ambiguous base and a failed base router.

## Key decisions

- **ADR-1: one engine owns routing and the record.** The rules, the record and the replay
  share one classifier, so what the replay judges is exactly what runs (LESSON-718's
  "what judges is what runs").
- **ADR-2: route per repo; entries carry `repo`.** The architecture rule needs the touched
  repo count, passed in, so a cross-repo REQ never skips it (adversary A5, A8).
- **ADR-3: base-ref loading by the installed copy.** The installed copy always runs first and
  is not writable by the branch; it alone decides whether to defer to the base revision's
  copy. A consumer project, whose tree holds no router, is never affected.
- **ADR-4: fail toward dispatch.** Every error path (no base router, unparseable config,
  unreadable diff, an untrusted leaf result) dispatches the whole panel. A skip happens only
  on a successful, recorded route. *Amended at Phase 5:* two more inputs fail toward
  dispatch. A work tree with uncommitted or untracked changes routes everyone and the check
  refuses it, because the router reads the committed tree and a fix left uncommitted would
  otherwise never be routed; the toolkit's own run files under `.adlc/specs/*/`
  (`pipeline-state.json`, `arbiter-*`, `adversary-*`, `innovate-*` json) and `.adlc/.session/`
  do not count, because the pipeline rewrites them during the run. A `--base` that does not
  resolve to one ref (a local branch or tag shadowing `origin/<branch>`) routes everyone, so a
  look-alike ref cannot stand in for the base the rules are read from. The re-entry guard for
  the base hop is a namespace global, not an inherited environment variable.
- **ADR-5: a re-routed reviewer counts once it has run.** `reroute` records the flip, but the
  router cannot see a dispatch, so the caller attests it with `ran` after the reviewer
  returns, and `check` refuses a re-routed entry without it. In the workflow engine the
  attestation is the engine's own (it passes only reviewers whose leaf returned a result); in
  `/proceed` it is the model's, which `check` holds to the claim but cannot verify. No rewrite
  of a repo's entries (`route`, `record-all`) erases a re-route or its `ran` state, and a
  re-route is never undone.
- **ADR-6: a blocking finding after the last fix pass holds the workflow engine; `/proceed`
  fixes it.** BR-10 dispatches a re-routed reviewer after every fix pass, including the pass-2
  fix and a full-suite-gate fix. In `/proceed` its blocking finding is fixed in one more fix
  pass, re-routed like any other, because a person is present to stop a loop. The workflow
  engine runs unattended and its fix loop is bounded at pass 2, so it holds the REQ as
  `blocked` / `panel-route` (detail lines prefixed `late: `) instead of starting a third pass.
  The hold has no answer site, like the other Phase-6 holds: fix what the detail names in the
  worktree and run the REQ again. The two engines therefore differ on purpose here, and both
  fail closed. The same reason token covers the Phase-6 check's hold; its detail lines
  (`panel check: …` versus `late: …`) tell them apart.

## Lessons applied

LESSON-718 (base-ref code and config), LESSON-906 (every narrowing rule gets must-fire
neighbours; fix passes are rerouted), LESSON-965 (replay over recorded evidence; unexercised
rules named), LESSON-571 (distinct output for "no skips" and "no record"), LESSON-019 (tests
run against real post-change inputs), LESSON-729 (the `verify.panel` writer and its readers
in one task where possible), LESSON-960 (base check at Phase 5 entry unchanged).
