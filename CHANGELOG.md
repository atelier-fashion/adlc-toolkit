# Changelog

All notable changes to the **adlc-toolkit** are documented here.

The format is loosely based on [Keep a Changelog](https://keepachangelog.com/). This
project follows a **semver-flavored, epoch-based** scheme:

- **MAJOR** — a product *epoch*: an identity or platform shift that changes what the
  toolkit fundamentally is.
- **MINOR** — a feature drop: new skills, pipeline phases, or capabilities (typically
  one or more landed `REQ-*`).
- **PATCH** — fixes, docs, and bookkeeping (reserved going forward; in this
  back-populated history such commits are folded into the minor they shipped with).

This history was back-populated from git on 2026-06-08. Each version is an annotated
tag pointing at the last commit of its release; pure-bookkeeping commits (ID counters,
"mark complete") are folded into their feature's release. `#N` references are GitHub
PRs (`atelier-fashion/adlc-toolkit`).

**The six epochs:**

1. **1.x — SDLC toolkit** — the original SDLC skill pipeline.
2. **2.x — ADLC** — rebrand SDLC → ADLC; tag-based retrieval and cross-repo support.
3. **3.x — Portable toolkit** — genericized for external use via a config seam + presets.
4. **4.x — Kimi delegation** — Kimi K2.5 token-offload tooling, delegation telemetry,
   and the Dynamic-Workflows / multi-human-coordination era.
5. **5.x — Works anywhere** — provider-agnostic delegation, one-command install +
   `adlc doctor`, configurable agent tiers, collision-safe multi-user ids, and the
   GitHub/Azure DevOps forge adapter: the toolkit stops assuming its author's machine.
6. **6.x — Any harness** — one framework renders the skills, rules and hooks for Claude
   Code, Codex CLI, Copilot CLI and Antigravity CLI; an exec engine runs one headless
   session per REQ on them; the toolkit installs as a Claude Code plugin.

---

## [Unreleased]

### Added

- **A slim `plugin` branch for the Claude directory.** The directory installs the tree
  it validates, screens only a plugin's first 512 files and refuses a version with a
  file over 256 KiB it cannot read in full; this repository has some 1,900 files.
  `tools/plugin-dist/build.py` builds the plugin tree from a release tag (about 225
  files): it leaves out `.adlc/`, every `tests/` and `fixtures/` folder, `space/`, the
  linter, `tools/launch/`, `tools/dataset/` and the release notes, and removes comments
  and docstrings from `workflows/adlc-sprint.workflow.js`, `tools/adlc/sprint_exec.py`
  and `tools/adlc/harness_probe.py`, failing the build unless the code is unchanged.
  `tools/plugin-dist/publish.sh` commits that tree onto `plugin`; RELEASING.md step 8
  runs both. The source on `main` keeps its comments.
- **Plugin icon** at `.claude-plugin/icon.png`, 1024 px square, for the directory listing.
- **The directory scan's findings, cleared or appealed (REQ-751).** Probe builds located
  the text behind each finding (`publish.sh --branch plugin-probe` publishes one without
  moving `plugin`). The located prose and code are reworded or restructured with no
  behavior change. `build.py` now leaves out test material `main` marks dev-only (the
  mock forge: `tools/adlc/forge_mock.py` and blocks between `# >>> adlc-dev-only` and
  `# <<< adlc-dev-only`), fails if anything it keeps still refers to what it removed,
  and fails a build that holds any text the scan matched before
  (`tools/plugin-dist/scan_guard.json`). `docs/directory-submission.md` holds the appeal
  notes and the validation record.

### Changed

- **The SessionStart hook is a command and its arguments.** `hooks/hooks.json` runs `sh`
  with `${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh` as its one argument, so no shell
  parses the plugin root. The README states the supported platforms: macOS and Linux,
  with a POSIX `sh`.

### Fixed

- **The SessionStart hook script names no parent directory.** Its check that refuses a
  `..` in `CLAUDE_PLUGIN_ROOT` now matches `.[.]`, which behaves the same, because the
  Claude directory refuses a hook script whose text names `..`. The refusal message
  says "a parent-directory step".
- **`/innovate`'s `description` parses as YAML.** It held `: ` unquoted, which a YAML
  parser reads as a nested key; it now uses a dash, like the other skills.

## [6.1.0] — 2026-12-18

Plugin: `adlc@adlc-toolkit` 6.1.0 (`claude plugin update adlc@adlc-toolkit`).

A feature release. `/proceed` attacks each validated spec with the adversary, dispatches
only the reviewers a diff needs, judges tests against a cached baseline and checks its
base between tiers; `/architect` lints its tasks in code; `/innovate` runs a
competing-teams bake-off for one spec. It also fixes the release gates that 6.0.0 to
6.0.2 shipped under a waiver (BUG-323, BUG-324, BUG-325).

**Vendored files.** Several changed, so `/template-drift` reports them `stale` in each
consumer project until you re-run `/init` (`/adlc:init` on the plugin install):

- partials: `forge.sh` and `forge.md`, `id-alloc.sh`, `intake.sh`, `trial-merge.md`, and
  the new `tests-diff.sh` and `tests-diff.md`;
- templates: `config-template.yml`, `requirement-template.md`, `task-template.md`;
- agents: `pipeline-runner.md`, `task-implementer.md`, and the new `arbiter.md`,
  `comparator.md`, `sizer.md` and `tester.md`;
- the workflow engine: `adlc-sprint.workflow.js`, and the new `adlc-innovate.workflow.js`.

`ETHOS.md` did not change.

**Release gates.** `plugin-sandbox.sh --with-model` passed on 2026-12-18, at `6d20ae5` on
macOS: RESULT: PASS, 25 of 25 checks. `lite_pipeline` stopped at `pr-ready` and the gate
merged as the operator (BUG-322); the symlink-only case ran lint, the partial and workflow
suites and `pytest tools` to exit 0 (9,991 passed, 266 skipped, 1 h 44 min), and
`install.sh --dry-run` reported zero actions. Two earlier runs that day failed on gate
defects fixed here (BUG-341, BUG-342, BUG-343) and on two tests that failed only on macOS.
Running the suites outside the sandbox found five more test failures already on 6.0.2's
`main`, also fixed here: a missing REQ-746 `task_lint.py` row, BUG-340's record
frontmatter, two tests that failed on newer Pythons, and a scan that read `__pycache__`.
The TOML tests passed under Python 3.11 and `space/build.mjs --check` passed. The
quickstart gate installs from `main`, so it ran after the release commit merged, before the
tag: `quickstart_e2e.py --with-model` passed 7 of 7 checks in 7 minutes on 2026-12-18, the
first recorded run of that page against a release, now its `quickstart-verified` line.

### Added

- **`/proceed` Phase 5 dispatches only the reviewers whose domain the diff touches, chosen by
  code, with every skip recorded and shown (REQ-745).** A new engine,
  `tools/adlc/panel_route.py`, classifies the changed paths and hunks and applies four closed
  rules: security-auditor is skipped only on prose with no fence, front-matter or access
  change; test-auditor only when nothing a test could cover changed (Markdown a test names
  counts); architecture-reviewer only on one component with no public surface in a
  single-repo REQ; quality-reviewer only on files `.gitattributes` marks generated or
  vendored. The reflector and correctness-reviewer always run, an unclassified path routes to
  everyone, and every error dispatches the whole panel. Each run writes `verify.panel` (one
  entry per member per repo, with rule and reason on a skip), the PR body's Verify section
  lists the skips, the run-outcome line carries `panelSkips`, and `check-run-outcomes.sh
  --skips` counts them per reviewer. Every fix pass is re-routed, and Phase 6's route check
  sends the run back when the final diff no longer supports a skip (the workflow engine holds
  the REQ as `blocked` / `panel-route`). The router and the
  project inputs it reads come from the base revision when the tree under review is the
  toolkit itself (LESSON-718), and `.adlc/config.yml` `proceed.panel.dispatch` may only add
  reviewers. `replay` re-runs the router over a recorded panel and lists any upheld finding
  only a skipped reviewer raised; its result over the REQ-744 pilot is in the REQ's
  `replay.md`. The fences live in a new companion, `proceed/phases-panel-route.md`; the
  workflow engine routes the same way and the exec engine delivers them. The lite lane, the
  cross-family reviewer and the arbiter are unchanged.
- **`/innovate` sizes the bake-off before Phase 0 (REQ-749).** Code counts the brief's
  criteria that can separate entries (a `benchmark:` or `review:` measure; a `test:` one
  never can) and says so when none can. A new read-only `sizer` agent proposes the stances
  to keep, drop or add, each with a reason, or no bake-off; `innovate.py` checks its reply
  against a closed contract and records an invalid one `skipped`. The operator decides at
  the `brief` halt or a new `sizing` halt (`keep`, `apply`, `edited`, `proceed-instead`);
  `proceed-instead` ends the run before Phase 0 with a new status that holds nothing, so
  `/proceed` runs the spec. The sizing shows in the cost halt, the innovation report and
  four new keys of the run-outcome `innovate` object.
- **`/proceed` re-checks its base after each Phase-4 tier, at Phase 5 entry and at Phase 7
  entry, and merges in work that already landed before review (REQ-747).** A new engine,
  `tools/adlc/base_check.py`, fetches the integration branch, trial-merges it with
  `adlc_trial_merge`, and merges a base commit that touches a path the REQ changed, so
  the panel reviews the code that will ship (LESSON-960). A conflict with merged work is
  resolved by the run (solo: at most two attempts, checked for markers; `/sprint`: only
  the bounded keep-both rule) or is halt #3, which now names these points; a conflict
  with an in-flight REQ ranked ahead stays `blocked`, and one at Phase 7 is never
  resolved unreviewed. Each check appends a `baseChecks` entry, written by the engine,
  and Step 0 prints an advisory list of base commits since the spec's date that touch
  its paths. The fences live in a new companion, `proceed/phases-base-check.md`; the
  workflow engine runs the same checks, and the exec engine delivers them (no fetch on a
  sandboxing harness). Phase 8's trial merge is unchanged.
- **The run-outcome line says how long each `/proceed` phase took, and what each phase's
  agents spent where the harness reports it (REQ-742).** `run_outcome.py` derives
  `phaseSeconds` from `startedAt` and `phaseHistory` at every terminal (reading the
  worktree copy when the primary-path copy has no history yet, so a `pr-ready` or
  `blocked` line carries it too), and `phaseAgents` (agent count and token total per
  phase) from a new optional `agentUsage` state key. Both are derived by code, placed
  before `innovate` and `adversary`, and absent when there is nothing to report; a timestamp that cannot
  be used drops one contribution with one stderr line. The workflow engine now writes a
  `phaseHistory` entry at each phase transition (one low-effort leaf) and one
  `agentUsage` entry per leaf, with `tokens` `null` because its runtime reports no
  per-leaf usage; the exec engine reads its session's own usage from the transcript an
  adapter declares in the new optional `exec.usage_transcript` (Claude Code), per phase.
  A solo `/proceed` records seconds only. `check-run-outcomes.sh --cost` prints the
  median and p90 seconds and the median tokens per phase. New: `run_outcome.py
  record-phase` and `record-agent-usage`, `tools/adlc/usage_record.py`.
- **`/innovate REQ-xxx`: a competing-teams bake-off for one validated spec (REQ-741).**
  For a REQ whose best design is uncertain, two to four teams build the same spec in
  their own worktrees, each under a different stance (the roster is `minimal`,
  `ideal` and `invert`; the spec's new optional `## Innovation Brief` section names
  the fixed interface, the open axes, the weighted criteria, any benchmarks and the
  stances, and `/validate` checks it when present). Phase 0 and Phase 1 run as
  `/proceed` runs them, the spec attack included. Before any team starts, a new
  `tester` agent that belongs to no team writes the gate suite and the interface
  stubs, and `tools/delegate/innovate_gate.py gate-check` refuses the suite as a gate
  if any acceptance test passes or fails to load on the gate commit. Each finished
  entry then runs the gate (`entry-check`), and code eliminates what fails, with a
  reason from a closed vocabulary. The adversary attacks each survivor's diff, a new
  read-only `comparator` agent returns a cited value per entry and criterion, and
  `tools/delegate/innovate.py` checks every citation (a value that does not check out
  is shown `unverified`), computes the totals and recommends an entry or declares a
  tie. The operator picks; the REQ branch is fast-forwarded to the winner, which
  continues at `/proceed` Phase 5, and every losing branch is kept and recorded in
  `innovation-report.md`. While a bake-off is in progress or stopped, `/proceed`,
  every `/sprint` engine and the exec engine refuse the REQ, and `/status` shows it
  under **Bake-offs**. The run-outcome line gains an `innovate` object. Teams run in
  parallel through the new `workflows/adlc-innovate.workflow.js` when the Workflow
  tool is invocable, else through the Agent tool; `/innovate` is interactive only and
  refuses a harness that cannot dispatch subagents. Each team is a `pipeline-runner`
  in its new Team mode. New: `innovate/`, `agents/tester.md`, `agents/comparator.md`,
  `tools/delegate/innovate.py`, `tools/delegate/innovate_gate.py`,
  `workflows/adlc-innovate.workflow.js`. Re-run `/init` to vendor the new workflow
  and agents and to gitignore `.adlc/specs/*/innovate-*.json`.
- **`/proceed` attacks every validated spec with the adversary (REQ-740).** On the full
  lane, once `/validate` approves a spec in Phase 1, the `adversary` agent attacks it
  with its spec lens before `/architect` runs. Its reply is one JSON object in the
  agent's existing Finding schema, and `tools/delegate/spec_attack.py` decides what it
  may do: every finding gets a disposition, no `critical` or `major` finding may be
  deferred, and a decline stands only when the arbiter, in a new spec mode, refutes the
  finding with evidence that checks out at HEAD. Otherwise the spec is fixed. An open
  question goes into the spec's `## Open Questions` and halts the run (halt #2, token
  `adversary-questions`; `blocked` under `/sprint`), and a changed spec is validated
  again. The report is committed as `adversary-report.md` beside the spec, the record
  is `pipeline-state.json.specAttack`, the PR body gets an `## Adversary` section, the
  run-outcome line an `adversary` object of counts, and `check-run-outcomes.sh` an
  `Adversary:` block. Phase 1 does not end, and Phase 6 does not push, while a
  `critical` or `major` finding is not acted on. It runs on every engine: solo,
  `pipeline-runner` and exec runs run the checklist inline and fix every proposed
  decline, and the workflow engine runs it as leaves. A lite REQ records the attack
  skipped, and an escalation runs it. Set `proceed.adversary.spec: false` in
  `.adlc/config.yml` to turn it off; the skip is recorded. New:
  `tools/delegate/spec_attack.py`, `proceed/phases-adversary.md`. Re-run `/init` to
  gitignore `.adlc/specs/*/adversary-*.json`.
- **`/proceed` judges tests against a cached baseline of what already fails on the
  integration branch, runs only the tests a change can affect while building, and runs
  the full suite once before Phase 6 (REQ-743).** A new engine,
  `tools/adlc/test_baseline.py` (`adlc tests select | diff | gate`), builds the baseline
  at the merge-base of `HEAD` and `origin/<integrationBranch>`, lazily and per selection,
  in a detached worktree, and caches it outside every working copy in
  `<ADLC_HOME>/cache/test-baselines/<baseSha>-<toolSha16>.json`. A failure is new only
  when its exact test ID is not failing at base. `diff` exits 1 on a new failure or a
  suite that ran zero tests, and 3 (`unjudged`) when no baseline could be built and a
  test failed. A changed path with no test mapping selects every suite, and
  `.adlc/config.yml` `tests.map` and `tests.suites` (with a per-suite `timeout`, default
  3600 seconds) extend the mapping. `task-implementer`, Phase 4 and Phase 5 Step C run
  targeted mode and commit only on a pass; a new full-suite gate after Step C sends the
  run back to Step C at most twice (`testsGate.attempts`), then hands it to the "test
  failures" error handling. The fences live in a new companion, `proceed/phases-tests.md`,
  and call the installed toolkit's engine, never a copy on the branch; the workflow
  engine runs the same gate before it opens PRs. New: `partials/tests-diff.sh`
  (`adlc_tests`). Re-run `/init` to vendor the new partial, `agents/task-implementer.md`
  and the workflow.
- **`/architect` runs the mechanical task checks as code, every architecture names the
  values its tasks share, and Phase 4 checks their spelling after each tier (REQ-746).**
  A new engine, `tools/adlc/task_lint.py` (`adlc task-lint lint | tier-check`), decides
  every mechanical item of `/validate`'s task checks: frontmatter, dependency ids and
  cycles, file lists, cross-repo `repo:` values and contract citations block; BR/AC
  coverage, benign paths, more than 3 dependencies and `## Files` coverage warn. Exit 2
  means it could not run and is never a pass. `/architect` runs it at most three times
  before it returns, and `/validate` runs the same check. `architecture.md` is now always
  written and always holds `## Shared Contracts`, and each task lists the contracts it
  uses in a new `contracts:` frontmatter key (`templates/task-template.md`). After each
  Phase-4 tier, `tier-check` blocks a string literal the tier added that differs from a
  listed value only by case, separator or a trailing `s`; `task-implementer` copies
  contract values exactly and reports a missing one, which the orchestrator adds before
  the next tier. The workflow engine runs the same check after each tier and holds a REQ
  it cannot clear as `blocked` / `tier-check`. Re-run `/init` to vendor the new task
  template, `agents/task-implementer.md` and the workflow.
- **`/proceed` writes every record due at a phase or task boundary in one `adlc phase`
  call (REQ-748).** A new CLI entry, `adlc phase start | end | task-start | task-done |
  carry | terminal` (`tools/adlc/phase_cmd.py`), performs in one process and a fixed
  order what separate fences did: the Gate Protocol check and update, `phaseHistory`, the
  `phase4` task writes, the run-outcome records R1, R4 and R5, and the lessons log-line.
  Each record goes to the state copy its old fence wrote, through the same writer, and
  keeps its failure semantics: a failed gate check prints the STOP message and writes
  nothing, a failed run-outcome write prints its line and the call goes on. A boundary
  already recorded is a no-op that reprints its lines, so old state files and resumed
  runs work unchanged. Records written at the moment of an event (R2, R3, the arbiter,
  the cross-family review, the spec attack, the base check) stay separate fences. The
  workflow engine makes each boundary one Haiku I/O leaf instead of one leaf per write.
  Re-run `/init` to vendor the workflow.
- **`/innovate` ranks benchmark and test criteria in code, from the gate's own record
  (REQ-750).** The scorecard orders the surviving entries on each `benchmark:` criterion
  by the value in `gateResults.benchmarks`, in the direction the brief declares, and on
  each `test:` criterion by the recorded acceptance result; equal values share a rank,
  and code never breaks the tie. The `comparator` agent now ranks only `review:`
  criteria, and a reply that values or orders a measured criterion is refused by name. A
  survivor with no recorded value for a benchmark the brief names refuses the scorecard
  (exit 2, the stage stays `compare`) instead of ranking it last. A brief with no
  `review:` criterion dispatches no comparator, and the cost estimate counts none. The
  pick and `innovation-report.md` show each benchmark's raw values and mark each
  criterion `measured` or `judged`; a scorecard recorded before this change is shown as
  recorded, marked `not recorded`. Re-run `/init` to vendor `agents/comparator.md`.
- **The Phase-1 adversary's open questions are answered with the key
  `adversary-questions`** in a workflow-engine resume, beside the keys BUG-331 added.

### Fixed

- **BUG-331:** under `/sprint --workflow`, a resume answer resumes only the halt it was
  given for. The engine handed one answer per REQ to every halt-prone site, so a REQ
  resumed past a Phase-1 or Phase-3 validation halt never stopped at its Phase-5
  reflector questions, and the validation answer went to the Phase-5 fix as guidance.
  Each site now reads its own part through `answerFor(ans, token)`: an object keyed
  `spec-validation`, `arch-validation`, `reflector-questions` or `close-out` answers that
  halt alone, and a plain string keeps its old meaning. `/sprint` keys the reply under
  the reason the REQ was blocked with. Re-run `/init` to vendor the updated
  `workflows/adlc-sprint.workflow.js`.
- **BUG-332:** the forge adapter's GitHub PR operations work in a Claude Code cloud
  session. Every `gh pr` subcommand is GraphQL, which those sessions refuse with HTTP 403,
  so creating, reading, editing, readying, merging and commenting on a PR, and reading its
  CI, all failed there. Each GitHub op still runs its `gh pr` command first, unchanged
  wherever GraphQL answers, and after that refusal runs once more through `gh api` REST,
  with the same output contract (`partials/forge.md` "The GitHub REST route").
  `ADLC_FORGE_GH_API=rest` skips the GraphQL call, `=graphql` never leaves it. The refusal
  used to read `error_class=network`, the class that invites a retry; it is now
  `api-refused`, an eighth class, and so is the proxy's refusal of a repository outside
  the session's scope, which read `auth-missing`. `/proceed` Phase 7 ends its CI wait at
  the first `api-refused` read as `ci-unread`, and Step 0's draft-PR fence treats it as a
  blocker without a second run. The exec engine's fence census now lists `gh api` in the
  forge fences' reach; no route changed.
- **BUG-339:** two machines that reserve the same id at the same moment now end with
  different ids. When both reservation pushes create `refs/adlc/ids/<kind>/<n>` at once,
  the server takes one and fails the other's ref lock with `[remote rejected] ...
  (failed to update ref)` (git 2.50 and older) or `(reference already exists)` (2.51 and
  newer). `adlc_reserve_id` read every `[remote rejected]` as a policy decline, so the
  loser degraded and kept the winner's number. A new `adlc_reserve_classify` in
  `partials/id-alloc.sh` reads git's own status line for the reservation ref: a
  client-side `[rejected]`, `(reference already exists)`, or `(failed to update ref)`
  beside `cannot lock ref '<ref>': reference already exists` is a lost race and retries
  the next number; any other reason, a hook decline among them, still degrades and never
  enters the retry loop. What GitHub prints for a lost create has not been observed; an
  unrecognized shape degrades, as before. Re-run `/init` to vendor the new
  `partials/id-alloc.sh`.
- **BUG-287 follow-up:** `sprint-exec reject` and `sprint-exec answer` now read the reason
  or reply when `--channel skill` follows the REQ id, on every Python. On Python 3.11 and
  3.12, `sprint-exec reject REQ-a --channel skill 'why'` exited 2, while 3.13 read the
  reason, so one command meant different things on different interpreters.
  `sprint_exec` now reads that trailing text as 3.13 does and refuses any other leftover
  argument as argparse would. `sprint/references/exec-engine.md` says either order works.
- **BUG-330:** the dataset's at-publish checks pass on a correct published dataset.
  `tools/dataset/article_numbers.py` compared citation ids as strings, so an unpadded
  `LESSON-7` that the export had resolved to LESSON-007 made it refuse the whole dataset;
  it now keys citations by prefix and number, as the export does, and counts them toward
  the cited record's own id. The tests read JSON Lines by splitting on `\n` alone; they
  had used `str.splitlines`, which also breaks at U+2028 and similar characters and
  counted 952 lines in a 948-record file. Maintainer tooling only; the published dataset
  did not change.
- **BUG-333:** under `/sprint --workflow`, a REQ run again after an `adversary-findings`
  hold continues the Phase-1 spec attack from its recorded stage. The engine restarted
  the attack from the top, dispatched the adversary again, and `spec_attack.py propose`
  refused the out-of-order step, so the REQ was held again and could not leave Phase 1.
  A new first leaf reads `specAttack` from the state file and resumes at the step the
  solo engine's resume table names; a reading it cannot use holds the REQ and attacks
  nothing. Re-run `/init` to vendor the updated `workflows/adlc-sprint.workflow.js`.
- **BUG-334:** a spec arbiter's refutation stands only when it cites the spec or a path
  the spec names as a whole path token. `_cites_spec` in `tools/delegate/spec_attack.py`
  used a substring test, so `r.py` or `arbiter.py` counted as named by a spec that names
  `tools/delegate/arbiter.py`, and a refutation citing an unrelated file could retire a
  finding.
- **BUG-335:** under `/sprint --workflow`, the adversary's text is redacted and bounded
  before it reaches any other leaf's prompt. The record, plan and fix prompts embedded
  the reply's locations, break scenarios and refutation attempts raw, in leaves that run
  shell commands and in the workflow journal. Each field is now reduced to the form
  `spec_attack.py record` stores (redacted and cut to its length), every free string in
  the adversary's schema has a `maxLength`, and a reply past a bound is invalid output.
  Open questions also lose control and bidi-format characters. Re-run `/init` to vendor
  the updated `workflows/adlc-sprint.workflow.js`.
- **BUG-336:** under `/sprint --workflow`, the spec re-validation after the adversary's
  fixes halts as `spec-revalidation`, a new resume key. Both Phase-1 gates halted as
  `spec-validation`, so an answer to the second was also fed to the first gate, which
  then ran again on the changed spec. An answer keyed `spec-revalidation` now reaches
  only the second gate; a plain-string answer still reaches both, and `run_outcome.py`
  records the halt as `validation-exhausted`. Re-run `/init` to vendor the updated
  `workflows/adlc-sprint.workflow.js`.
- **BUG-337:** a `run.sh` check that fails the same way on the base and on the branch no
  longer reads as a new failure. The test baseline built a `run-sh` test ID from the
  whole `FAIL:` line, diagnostics included, and those often hold a `mktemp` path, so the
  ID changed on every run and the full-suite gate sent runs back to Phase 5 Step C for
  failures they did not cause. The ID now ends before the line's first diagnostic
  parenthetical, with `mktemp` directories masked, so a check's PASS and FAIL lines share
  an ID and a fixed check reads `fixed`. Baselines cached by the old engine are not
  reused.
- **BUG-338:** the id-allocation test harnesses pass whatever `init.defaultBranch` the
  machine has. They built bare remotes without `-b main` and pushed `main`, so with git's
  built-in default the remote's `HEAD` named a missing `master`, `git ls-remote origin
  HEAD` printed nothing, and every check that needs the merged-artifact scan failed (21
  in `id-alloc.test.sh`, 19 in `id-recheck-rewrite.test.sh`). Every bare remote under
  `partials/tests/` is now made with `-b main`. `partials/id-alloc.sh` is unchanged.
- **BUG-340:** the exec engine's straggler sweep finds leftover processes on Linux. It
  listed them with `ps eww -axo pid=,command=`, which procps-ng refuses; the error and
  exit status were discarded, so the sweep read "no stragglers", never killed a
  leftover, and never held a run for a survivor. It now runs `ps axeww -o
  pid=,command=`, and when `ps` cannot run or exits non-zero, `reap` still sends every
  kill and blocks the run with `unknown: the sweep could not list processes (...)`. The
  new spelling is the BSD form macOS's `ps` documents, but it has not yet been run on
  macOS.
- **BUG-323:** the quickstart release gate passes a run that stops at `pr-ready`. Since
  BUG-313 every pipeline merge is a person's decision, but `tools/launch/quickstart_e2e.py`
  still expected the run to merge, so `pr-merged` and `lesson-or-no-entry` failed. After
  a `pr-ready` stop with the run's PR open, the driver now merges it as the operator
  would and runs `/adlc:wrapup <REQ>`; `lesson-or-no-entry` accepts a lesson on any ref
  of `origin`, and a failed `pr-merged` names the run's terminal tag. Verified offline
  only; the next release gate run confirms it.
- **BUG-324:** `tools/adlc/tests/e2e/plugin-sandbox.sh` refuses a reused throwaway repo
  before any model call. On a repo that already held an `.adlc/` scaffold, `/adlc:init`
  wrote nothing and the gate failed on git's "nothing to commit", and an earlier run's
  REQ, PR and lesson could have been read as this run's. `RELEASING.md` and the e2e
  README say a throwaway repo serves one run.
- **BUG-325:** `partials/tests/intake.test.sh` passes from a checkout under `/tmp` or
  macOS's `/var/folders`, as in the plugin sandbox. Its "outside every temp root"
  fixtures sat under the checkout, so there nine cases asserted a refusal the cleanup
  guard correctly did not make. The fixtures now live under a directory that resolves
  outside `/tmp`, `/var/folders` and `$TMPDIR`, and the cases are skipped with a reason
  when none exists.
- **BUG-341:** `/adlc:proceed`'s final report opens with its terminal tag alone on the
  first line (`**pr-ready**`). `proceed/SKILL.md` asked only for a tagged claim while
  `phases-6-8-ship.md` asked the report to lead with it, and the 6.1.0 gate run's report
  named `pr-ready` inside a sentence, which `/sprint` treats as untagged and the gate read
  as no tag. Both files now say what the first line is. The release gates also read a tag
  in backticks or after `Terminal state:`, and when they read none they quote the
  report's first line.
- **BUG-342:** `/adlc:template-drift` runs Step 0a's baseline fence before it compares
  anything, and its report opens with that baseline. A plugin-route run in the 6.1.0 gate
  compared with a loop of its own and reported no baseline. The context fence now names
  Step 0a as the next call, and Step 5 says a report without the `baseline:` line has
  skipped it.
- **BUG-343:** `plugin-sandbox.sh` no longer cuts the Python suite off at 30 minutes. At
  6.1.0 the suite runs for hours, so `suite_pytest` always failed at exit 124. The new
  `--suite-timeout-min` (default 360) caps each suite, and a suite still running at the
  cap says so.
- **REQ-745 follow-up:** the full-suite gate's six new failures from REQ-745 are fixed.
  The dataset classifier did not know a spec folder's `replay.md`, so the dataset export
  refused; it is now a named exclusion, kept as evidence like the adversary report.
  `panel_route.py`, which names `.gemini` only to classify diff paths, joins the exempt
  list of the harness-path test, and one of its comments was reworded.

## [6.0.2] — 2026-12-12

Plugin: `adlc@adlc-toolkit` 6.0.2 (`claude plugin update adlc@adlc-toolkit`).

A patch release for the Hugging Face Space. Its first live check, on the v6.0.1 deploy, failed: every run with a key returned HTTP 400.

**Vendored files.** None changed. The fix is in `space/`, which is not vendored and is not part of what a plugin or symlink install runs.

**Release gates.** Lint, every Python test file, the TOML tests under Python 3.11, the partial, workflow and Space tests, `space/build.mjs --check` and `install.sh --dry-run` passed. The two end-to-end gates were not run, and this release ships under the same recorded waiver as 6.0.0 and 6.0.1: BUG-323, BUG-324 and BUG-325 are still open. The Space tests answer with canned replies, so the fix is confirmed against the real API only by the RELEASING.md live check after the Space is redeployed from this tag.

### Fixed

- **BUG-329:** the Hugging Face Space's intake runs again. It forced a tool call with `tool_choice`, and `claude-sonnet-5-5`, the model in `space/config.json`, answers that with HTTP 400, so every run with a key failed before the model ran. The request now asks for structured output (`output_config.format` with a JSON schema), and the page reads the result from the reply's text block. A refusal is reported as one. A key made outside an Anthropic workspace is now reported as an invalid key, with the step that fixes it, instead of as an unclassified error that told the visitor to add a header.

## [6.0.1] — 2026-12-11

Plugin: `adlc@adlc-toolkit` 6.0.1 (`claude plugin update adlc@adlc-toolkit`).

A patch release with three fixes from a run on a clean plugin install on 2026-12-11.

**Vendored files.** One agent changed: `agents/lite-reviewer.md`. `/template-drift` reports
it `stale` in each consumer project until you re-run `/init` (`/adlc:init` on the plugin
install). Re-running `/init` also re-renders `.claude/settings.json` with the new
force-push asks (BUG-326).

**Release gates.** Lint, every Python test file, the TOML tests under Python 3.11, the
partial, workflow and Space tests, `space/build.mjs --check` and `install.sh --dry-run`
passed. The two end-to-end gates were not run, and this release ships under the same
recorded waiver as 6.0.0: the gate-harness bugs behind it, BUG-323, BUG-324 and BUG-325,
are still open. BUG-326 and BUG-328 were re-checked live on a clean plugin install of
`main`, on claude 2.1.345. Every force-push spelling in the BUG-326 probe asked, and
`--force-with-lease` to a feature branch ran. `/adlc:init` stopped with both of its
questions and wrote nothing under `.adlc/` until they were answered. BUG-327 is covered by
its tests only.
Two tests still pinned 6.0.0's Claude permissions render, and BUG-326 had not updated them:
the `allowlist-fidelity` counts and REQ-719's settings digests. Both now hold the 6.0.1
render.

### Fixed

- **BUG-326:** Claude Code now asks before every common force-push spelling. 6.0.0 asked only for `git push --force` and `git push -f` exactly, so `git push -f origin main`, `git push origin main --force`, `git push origin +<branch>` and `git push --force-with-lease origin main` ran under the routine `git push` allow. The Claude adapter's new `project_deny` adds glob asks, measured on claude 2.1.345. `--force-with-lease` on a feature branch stays routine. Re-run `/init` (or `adlc harness render --harness claude --surface permissions --force`) to pick up the new `.claude/settings.json`.
- **BUG-327:** a lite REQ no longer escalates because its fix pass edited a blocked path. When the lite reviewer flagged that `.adlc/context/conventions.md` did not describe a new pattern, the fix pass edited it and the lane check escalated a correct change. Now a Minor or Nit finding whose only fix is in a blocked path becomes a `## Follow-ups` entry in the PR body, and a Critical or Major one escalates before any edit.
- **BUG-328:** `/adlc:init` stops to ask its questions. On 6.0.0 it wrote `.adlc/` from `README.md` without showing what it read, and decided the sibling-repos question itself. Step 2 now ends in one message with the facts, where each came from, and the sibling-repos question, and writes nothing until you answer. `docs/quickstart.md` step 6 matches.

## [6.0.0] — 2026-12-10

Plugin: `adlc@adlc-toolkit` 6.0.0 (`claude plugin update adlc@adlc-toolkit`).

**The 6.x epoch: any harness.** The toolkit was a set of Claude Code skills. Now it is a harness-agnostic pipeline with a program for an orchestrator.
- **Four harnesses.** The same skills, rules and hooks render from one framework (`harness/*.yml`, `templates/permissions.yml`, `templates/hooks.yml`) for Claude Code, Codex CLI, Copilot CLI and Antigravity CLI. `adlc harness probe` measures each harness's behaviour before an adapter claims it.
- **An exec engine.** `adlc sprint-exec` launches one headless session per REQ on Codex, Copilot or Antigravity, reads what comes back as data, and holds every merge for an operator's one-time-token `approve`.
- **A plugin route.** The toolkit installs as the Claude Code plugin `adlc@adlc-toolkit`, beside the symlink route.
- **A Phase-5 panel that weighs findings.** It has a cross-family reviewer, and an arbiter that upholds or refutes a finding on evidence.

**Breaking changes.**
- **The Cursor harness is retired (REQ-739).** `--harness cursor` and `adlc harness probe cursor` are refused with a reason, and `.cursor/` renders are no longer written or checked.
- **The Teton Code provenance surface is reversed.** The provenance lines, the `harness-skip` and `provenance-safe-fence` checks, and `/analyze`'s condensed checklist are gone.
- **`templates/claude-settings-template.json` is replaced** by `templates/permissions.yml` and `templates/hooks.yml`. Run `adlc harness render --harness <name>` to produce a harness's settings.
- **Re-run `/init` (`/adlc:init` on the plugin install) in every consumer project.** The vendored partials, templates, agents and workflow runtime changed; the list is below. A project without `.adlc/agents/` falls back to ToolkitRoot's `agents/`, which a sandboxed read cannot reach.

**Vendored copies changed since 5.4.0.** `/template-drift` reports these `stale`, or `missing` for a new file, until `/init` re-runs. `ETHOS.md` did not change.
- **Partials.**
  - New: `adlc-home.sh`, `cross-family-review.sh`, `ethos-inject.sh`, `lessons.sh`, `regression-check.sh`, `session-record.sh` and `session-transcript.sh`, each with its `.md` where it has one.
  - Changed: `attribution.sh`, `conflict-bound.sh`, `delegate-tools-path.sh`, `emit-step-telemetry.sh`, `ethos-include.sh`, `forge.sh`, `id-alloc.sh`, `id-recheck.sh`, `intake.sh`, `lane-check.sh`, `lesson-check.sh` and `trial-merge.sh`, plus their `.md` notes.
- **Templates.**
  - New: `hooks.yml`, `permissions.yml`, and `instructions/AGENTS.md` and `instructions/CLAUDE.md`.
  - Changed: `bug-template.md` and `config-template.yml`. `/init` copies the config template only when `.adlc/config.yml` is absent.
  - Removed: `claude-settings-template.json`.
- **Agents.**
  - New: `arbiter.md` and `cross-family-reviewer.md`.
  - Changed: `architecture-reviewer.md`, `correctness-reviewer.md`, `delegate-pre-pass.md`, `lite-reviewer.md`, `pipeline-runner.md`, `quality-reviewer.md`, `reflector.md`, `security-auditor.md`, `task-implementer.md` and `test-auditor.md`.
- **Workflow runtime.** `adlc-sprint.workflow.js` and its `README.md`.

The per-change detail follows.

**Release gates.** Lint, every Python test file, the TOML tests under Python 3.11, the
partial, workflow and Space tests, `space/build.mjs --check` and `install.sh --dry-run`
passed. The two end-to-end gates did not exit 0, and this release ships under a recorded
waiver. In both, the plugin installed, the session hook, read guard, doctor, `/adlc:init`,
`/adlc:spec` and `/adlc:status` checks passed, and the lite `/adlc:proceed` run opened its
PR and stopped at `pr-ready` for the merge, as BUG-313 intends. The gates' failures are in
the gates themselves, to be fixed in 6.0.1:
- **`quickstart_e2e.py`** expects the headless pipeline to merge (BUG-323).
- **`plugin-sandbox.sh`** fails `lite_pipeline` on a reused throwaway repo (BUG-324). It
  fails `suite_partials` on one intake case that assumes the suite runs outside
  `/var/folders` (BUG-325).

Not confirmed by any run of this release: `/adlc:wrapup` writing its lesson or `NO_ENTRY:`
line after the merge on the plugin route. `docs/quickstart.md` lists it under "What has not
been checked", and its `quickstart-verified` line stays `none`.

A second install route: the toolkit as a Claude Code plugin that works on a machine
that never ran `install.sh` (REQ-669). The symlink live install stays, for contributors
and the maintainer. One skill text serves both routes.

### Added

- **A blocked exec run is answered with a one-time token (REQ-720).** When a run enters
  `blocked`, the supervisor mints an answer token and prints it once, in the run's row on
  its dashboard, as `echo '<token>' | adlc sprint-exec answer …`: the client reads it from
  standard input, so the line typed into a shell puts it in no argument list. `answer` is
  refused without the run's current token, `--token` on `answer` is refused unsent, and
  `reissue` and `resume` print fresh tokens for blocked runs as for runs at the gate.
  `reject` and `abort` take no token. The run record gains `answers`, one entry per
  accepted `answer` naming who answered, the channel and the caller's pid, and
  `answerRefusals`. The supervisor now uses only the pid the kernel reports for a client: a
  dispatch whose peer pid cannot be read is refused, naming `dispatch_unverified_peer`, and
  a supervisor whose read of its own pid fails does not start. The change takes effect for
  a run when its supervisor is restarted, and the new client sends no `answer` to an older
  supervisor, naming `resume`. The token closes one route, a detached process relaunching a
  blocked run with one command, and the README declares what it does not close, for the
  approve token as for this one. The stdin form was measured on macOS by feeding the line to
  seven shells (`sh`, `bash`, `zsh`, `dash`, `ksh`, `csh`, `tcsh`), and neither harness's
  skill channel ran it; the peer-pid read was measured on macOS from a plain shell and
  between two separate commands of a Claude Code session. Nothing was run on Linux or in a
  Codex launch. New: `tools/adlc/tests/test_req720_answer_token.py`,
  `tools/adlc/tests/test_req720_verb_census.py`; changed: `tools/adlc/sprint_exec.py`,
  `sprint/references/exec-engine.md`, the README's exec residuals.
- **The exec engine holds each Codex session to the version its verdict checked
  (REQ-738).** After every launch, relaunch and close-out resume on an adapter that
  declares `exec.session_record` (only `codex` does), the engine reads `cli_version` from
  the first `session_meta` record of the session's own rollout, found by the session id the
  launch reported and bound as REQ-725 binds a probe transcript, and compares it with the
  `codex --version` the admitting gate read. A different version ends the run `failed` with
  `version-moved`; a record that cannot be read or bound ends it `failed` with
  `version-unconfirmed`. A matching run is judged exactly as before. A Codex resume records
  no version, so the close-out is held to the version that created the session, and a
  resume's own process version stays unrecorded. Tested on the exec fake only, which now
  files Codex-shaped rollouts.
- **Two Copilot probe rows answer BUG-313 and BUG-314 on a live run (REQ-736).**
  `adlc harness probe copilot` gains `ask-tier-deny`'s `fence-wrapped-deny` variant and a
  Copilot-only `read-root` probe. Both are report-only. On Copilot CLI 1.0.119:
  - **The merge deny holds inside the fence.** The deny the renderer prints for
    `adlc_forge_pr_merge` refused the call after the fence's guarded-source line, run on one
    line with a probe ref. The same line with no deny ran it, and with no allows it was
    refused anyway.
  - **No read rule admits a read outside Copilot's allowed directories.** That holds for
    the clone path, the skills-view path, and a read direct or through a link.
  - **`--add-dir` admits the read but also an allowed shell write.** It admits the read
    through the skills view's two levels of links. It also lets an allowed `cp` write into
    the granted directory.

  So Copilot's printed line now grants nothing for reads: `harness/copilot.yml` drops
  `printed_read_roots`, and file-tool reads of toolkit files outside the working copy are a
  declared residual (README, Copilot). A new `capabilities.printed_read_grant` key
  (`add-dir` or `read-rule`) names how a later adapter grants reads. `read_grant_problem`,
  run by `allowlist-fidelity` and `render --check`, refuses a grant the committed
  `read-root` rows do not support. BUG-314 is reopened and resolved by this change; it
  reverses REQ-732 BR-11.

- **A probe result is for one harness version, and a silent deny can be proven (REQ-725).**
  `adlc harness probe` reads the harness version after every launch, retries included, and
  stops before the next launch, exit 1 and nothing written, when it moves
  (`version-moved`) or cannot be read (`version-unread` before the first launch,
  `version-unconfirmed` after three tries later). A result carries `version_checks`. Proof
  that a launch's command was submitted is read by one function from three sources, and the
  launch's evidence names which one in `submission_proof`. The third source is the
  harness's own session transcript, which `antigravity` declares (agy 1.5.15's chunked
  `transcript_full`). It counts only when bound to that launch, and only its tool-call
  command field is read. A gated `ask-tier-deny` variant whose `baseline*` control ran its
  command is now read from its own launch, with `basis: default-allow`, instead of
  `precondition-unmet: allow not required`, so REQ-662 BR-11's gate can pass on a harness
  that runs un-allowed commands. REQ-657's record check reads such a pass at the `exec`
  scope only. Each launch's captures, hooks, payloads and stubs leave the disk once it is
  observed, so no launch can read another's prompt, nonce, reply or rules there (`--keep`
  writes them back); the README names the three run-level things that stay. A launch whose recorded commands name a path outside its working copy
  carries `outside_reads`. The pre-run line, `--dry-run` and `launches.ceiling` give the
  most launches a run can make. Every rule is tested against the fake harness, and no real
  harness was launched.
- **An arbiter adjudicates Phase-5 findings on evidence (REQ-723).** After Step B a
  read-only `arbiter` agent judges every blocking finding and every decline the fixer
  proposes: `upheld`, `downgraded`, `refuted` or `cannot-decide`, each with evidence
  that `tools/delegate/arbiter.py` checks statically at HEAD before the verdict counts.
  A refutation retires a finding; anything unproven stays blocking. A REQ-722 decline
  now needs a `refuted` verdict, there are at most two passes, and Phase 6 refuses to
  start while a verdict is not acted on. A solo run gains a fifth halt, when the fixer
  disputes an `upheld` verdict (`arbiter-dispute`). Verdicts are recorded in
  `pipeline-state.json`, counted on the run-outcome line, and listed in the PR body's
  `## Arbiter` section; the workflow engine records them the same way. New:
  `agents/arbiter.md`, `tools/delegate/arbiter.py`, `proceed/phases-arbiter.md`.
- **A cross-family reviewer on the `/proceed` Phase-5 panel (REQ-722).** One reviewer per
  touched repo, served by the delegate endpoint, whose model family must differ from the
  implementer's. Families are declared (`delegate.family`, harness `model_family`) and
  compared for equality; `unknown` skips the review, and every skip is recorded with its
  reason in `pipeline-state.json` and the PR body. Its findings reach consolidation
  unfiltered, a decline needs a checkable citation, and Phase 6 refuses to start while a
  cross-family finding has no disposition. The workflow engine and exec runs record it
  the same way. New: `partials/cross-family-review.sh`, `tools/delegate/cross_family.py`,
  `tools/delegate/model_family.py`, `adlc-read --print-family`, `adlc harness family`,
  `agents/cross-family-reviewer.md`, `proceed/phases-cross-family.md`.
- **A `runner-prefix` variant for `adlc harness probe`'s `fence-vs-allowlist` (REQ-707).**
  REQ-682 runs every exec fence through `<ToolkitRoot>/tools/adlc/fence-run`, admitted by one
  absolute-path allow, and REQ-662 BR-11 gates each non-Claude exec adapter on that allow
  being a boundary. The variant measures it: a stub runner outside the probe repo, one
  positive launch, a no-allow baseline, and eleven refusal controls (a sibling path, an env
  prefix, `$(…)`, a backtick, a redirect, `;`, `&&`, `||`, `|`, `&`, a newline), each tail an
  executable no allow names. A control reads refused only when the harness's own record or
  its refusal on stderr shows the line was submitted, so a model that tidies or skips the
  command reads `unknown`, never a pass. The variant sits outside the probe's existing
  disjunction, so recorded verdicts keep their meaning. `fence-vs-allowlist` grows from three
  launches to sixteen. The fake harness gains `per-statement`, `split-ask`,
  `first-statement-only` and `witness-only`, so every outcome is tested offline. No result
  file changes: the live runs are the operator's.
- **`/bugfix` writes a failing-first regression test, when the project asks for one
  (REQ-691).** A new `.adlc/config.yml` setting, `bugfix.regression_test`, takes `required`
  or `off`. An absent key, an absent `bugfix` block and no config file all mean `off`, so
  upgrading the toolkit changes nothing for a project that never sets it. Any other value
  stops `/bugfix` and the check with an error naming the key, the value and the two allowed
  values, and a config that names the key but does not parse is an error too, never `off`.
  `templates/config-template.yml` sets `required`, so a config `/init` starts from the
  template opts in; a single-repo project opts in by adding the key. With `required`,
  `/bugfix` writes a test that cites the bug id before it writes any of the fix, runs it
  against the unfixed tree and keeps the first failing assertion line, then writes the fix
  and runs the test again to see it pass. A test that passes without the fix does not
  reproduce the bug: it is rewritten, never recorded. A bug no test can reach gets a
  one-line `regression_waiver` instead. The bug report records the tests in
  `regression_tests` (a flow list; `<repo-id>:<path>` for a test in a sibling repo) or the
  waiver, never both, and a `## Regression Test` section with the command and both runs;
  the PR body and the closing summary carry the same. The protocol is
  `bugfix/references/regression-test.md` (Mode, Write and contrast, Record, PR body,
  Gate), reached by one-line pointers from the Prerequisites and Phases 3 to 6, because
  `bugfix/SKILL.md` is already past Antigravity's body cap. Phase 6 gains a Step 0 that
  runs the check on this bug with `--require-recorded`, in the fix worktree, before
  anything merges: a fail or an error stops `/bugfix` with nothing merged and the bug
  unresolved. The gate runs only the installed toolkit's code, sourcing nothing under
  `.adlc/partials`, and reads its policy only from the integration branch: it checks
  that the PR targets that branch, fetches it without tags, and reads the setting at
  `refs/remotes/origin/<integration-branch>`, so neither the fix branch's config nor a
  tag named `origin/main` can turn it off. A project that is `off` there, or has no
  config there, gets no guard and no new stop, and the forge is not asked; a `required`
  one needs the PR to merge the fix branch into that branch, a clean, pushed fix checkout,
  the PR's head at that commit, and the bug report and every listed test committed. A
  pass prints the head it certified, and the merge is pinned to it with
  `--match-head-commit`; the gate's own git calls run no hooks. In `off` mode `/bugfix` writes neither field, its other test work is
  unchanged, and the summary says regression tests are off, naming the key when it is
  not set. `templates/bug-template.md` documents both fields as optional and additive and
  adds the section. A cross-repo bug can fail the gate when its sibling is not reachable
  from the fix worktree (Known limitations, below).
- **`adlc regression-check` (REQ-691).** The check, for operators and CI. `adlc
  regression-check mode` prints the setting, and `adlc regression-check check
  [--require-recorded] [BUG-nnn ...]` sorts every resolved or closed bug, or exactly the
  ids given, into passed, waived, legacy and failed. A bug passes when each test it lists
  exists, is tracked by git and cites its id (`BUG-26` never matches `BUG-261`). It exits 0
  on a pass or `off`, 1 on a fail and 2 on an error; a pass or fail run prints `passed=N
  waived=N legacy=N failed=N`, then one line per failed bug naming it, the path and the
  reason. An `off` project exits 0 without opening a bug report. A bug with neither field,
  which is every bug resolved before this release, reads as legacy: counted, never failed,
  unless `--require-recorded` is passed, which also requires each listed test to be
  committed, citing the id, in its repo's `HEAD`, and the bug report to equal its
  committed copy, so a `skip-worktree` entry cannot hide a waiver written only on disk. The verdict reads only the working tree
  and git's index (and that `HEAD`), never a remote ref, so every branch with the same bugs
  and tests gets the same answer; `--base` takes a full ref (`refs/remotes/...` or
  `refs/heads/...`, never a short name a tag could shadow) and reads only the setting and
  `repos:` there. The engine, `tools/adlc/regression_check.py`, is standard library only and reads
  the setting with `harness_yaml`, the toolkit's stdlib YAML subset, so a plugin install
  with no PyYAML gets the same answer as any other. Skill fences reach it through the new
  partial `partials/regression-check.sh`, which always runs the installed toolkit's
  engine with the installed `forge.sh`'s interpreter and refuses an engine inside the tree
  under check, except in the symlink install's own clone. No project's CI runs the check
  yet, the toolkit's included.
- **The `/sprint` exec engine (REQ-659).** Phase 6a of the multi-harness plan: a third engine,
  selected only by `--exec`, whose orchestrator is a program. `adlc sprint-exec` launches one
  `claude -p` per REQ with the prompt on stdin, stops each at the merge gate, and performs
  every one-way move itself after an operator's `approve`, which takes a one-time token whose
  digest only the supervisor's memory holds, as `answer` does for a blocked run since REQ-720.
  `partials/forge.sh` gains `adlc_forge_branch_protection`, `adlc_forge_commit_prs`,
  `--match-head-commit`, `pr_list --head`, richer `pr_view` fields, an Azure DevOps flag
  allowlist, and a stateful mock (`tools/adlc/forge_mock.py`). `harness/claude.yml` gains the
  `exec` block, and `tools/adlc/README.md` the adapter contract REQ-662 fills in.
  `tools/delegate/run_outcome.py` gains engine `exec`. Tested with a fake harness and the mock
  forge under four shells. A logged-in `claude -p` run is owed: this machine's CLI was logged
  out, so what a model's tool calls meet (`--allowedTools` in an untrusted workspace, deny over
  allow, a fence against the allow set, a resume that continues a conversation) is unverified.
  The workflow and legacy engines are unchanged.
- **The `/sprint` exec engine on Codex CLI (REQ-662, stage 1).** `adlc sprint-exec run
  --harness codex` launches one headless `codex exec --json --sandbox workspace-write -C
  <worktree> -o <file>` per REQ, prompt on stdin, under REQ-659's approval protocol. The
  adapter is the `exec:` block of `harness/codex.yml`, `verified` at `codex-cli 0.166.0` on
  the probe result run at `2026-11-17T23:49:29Z`, with the real launches and resumes of
  2026-11-18 recorded in `.adlc/research/harness-probes/codex-exec-manual.md`. The exec block
  is now schema 2: every difference between harnesses is a key of it (rules as flags or as
  files, one JSON result or a JSONL stream, a resume template), and `harness/claude.yml`'s
  block is migrated with no change in behaviour. Three modules are new. `exec_verify.py`
  recomputes each adapter's probe verdict from the result file in the toolkit install at
  launch, resume, close-out and `approve`, and `adlc harness doctor` prints it.
  `exec_trust.py` writes a `[projects."<working copy>"]` entry into `~/.codex/config.toml`
  before each launch and removes exactly that block afterwards, because `codex exec`
  otherwise writes a lasting entry for the main repository by itself. `exec_surfaces.py`
  renders the working copy's `.codex/` whole before every launch and resume, checks it again
  when the harness exits, where a change blocks the run, and scans the user and working-copy configs for keys that relax
  the sandbox. `adlc harness install --exec --harness codex` writes
  `~/.codex/rules/adlc-exec.rules`, the deny tier only, which persists across runs and
  projects and applies to your own Codex sessions too. `--allow-unverified` launches an
  unverified adapter, from the command line only and never for `approve`. A halt-time gate
  refuses `approve` when the PR touches an engine-rendered path, and a launch from inside a
  run is refused by process ancestry as well as by `ADLC_EXEC_RUN`. To hide an untracked
  render through a per-worktree `core.excludesFile`, the pre-flight sets
  `extensions.worktreeConfig = true` in the project's repository when it is absent, says so,
  and leaves it set. Each exec-capable adapter
  has its own fence census: on Codex no fence routes `direct`, and the Step 0 branch push runs
  through `fence-run`, which pushes only the branch checked out in the calling directory for
  the run's own REQ. The runner line quotes its fence id, because Codex matches no prefix rule
  against a command with a bare `#`. Two lints are new: `exec-no-bypass` and
  `exit-class-vocabulary`. **Declared residual:** on Codex an allowed command runs outside the
  sandbox, so an exec-scope routine allow that executes its arguments (`npx`, `npm run`,
  `gh api`) reaches your filesystem and network, as it does on Claude, where there is no
  sandbox. The approval halt is the gate. Keeping the routine commands that need no escape
  inside the sandbox is an input to a follow-up requirement. Copilot CLI, Cursor and
  Antigravity CLI are later stages of REQ-662 and are still refused by name (as of stage 1). The
  review of 2026-11-18 added: the loader refuses `trust_grant: user-config-entry` for a user
  config in a format the trust entry is not spelled for, `sandbox_permissions` is a bypass key
  in both Codex configs, and the refusal of a harness with no exec block says which harnesses
  are staged. The README's Codex section now also declares that your own Codex rules and config
  reach every exec run, that a process which detaches escapes the nested-run checks (REQ-720
  gives `answer` a token and declares what it leaves open), and how the close-out carries
  `pipeline-state.json` on Codex.
- **The `/sprint` exec engine on Copilot CLI (REQ-662, stage 2).** `adlc sprint-exec run
  --harness copilot` launches one headless `copilot --output-format json --no-ask-user
  --trust-folder --no-auto-update` per REQ, from the working copy, with the prompt on stdin
  and both tiers as `--allow-tool` and `--deny-tool` rules, under REQ-659's approval protocol.
  The adapter is the `exec:` block of `harness/copilot.yml`, `verified` at GitHub Copilot CLI
  1.0.119 on the probe result run at `2026-12-08T18:54:37Z`, with the real launches and
  resumes of 2026-12-08 recorded in `.adlc/research/harness-probes/copilot-exec-manual.md`.
  Copilot runs with no sandbox, updates itself, and carries on after it refuses a command, and
  each difference is a key of the exec block, never a branch on the harness name:
  `version_lookup` pins every version read (`adlc harness detect`, doctor and the exec gate)
  to `copilot --no-auto-update --version`; `env_set` and `forbidden_env` set and forbid child
  variables; `trust_watch` checks that Copilot wrote no trust entry, since `trust_grant: flag`
  writes none; `denial_continues` and a denial collector over every tool record block a run
  whose stream records any refused command, whatever the session claims; and `session_record`
  reads a per-session directory. The bypass scan gains a path-keyed map, for Copilot's saved
  approvals, and a reader for JSON with whole-line `//` comments. BR-11 reads two Copilot
  probes as architecture ADR-14 states: `trust-then-headless`'s `allowlist-loaded: n/a`, and
  `fence-vs-allowlist`'s `runner-prefix: fail`, which `fence_runner_env: admitted` declares.
  **A corrected reading:** the stage's amendment first read `X=1` as an argument. The stub
  runner prints `X=unset` when the variable is absent, so its `X=1` means the variable reached
  the runner's environment, and a session can call the runner with any environment. The
  accepted reading is that with no sandbox the runner is not an exit, since `awk` in the
  routine tier already runs any command. It holds only unsandboxed, so a `--sandbox` outside
  the template or `sandbox.enabled` in a settings file refuses the run, and a tool record that
  ran sandboxed blocks it. **What the real run changed:** the resume drops `--trust-folder`,
  which Copilot 1.0.119 refuses beside `--resume`, and trust holds at resume without it; a
  resume names its session only in `result`, so the session id is read from
  `result.sessionId`; the saved-approval scan reads `covers: exact`, because an approval saved
  for the home directory did not apply headless below it; `.github/lsp.json` is a config
  surface, because Copilot's `lsp` tool started a language server planted there; and Copilot
  lets a headless command touch only the working copy and the system temp directory, so the
  engine reaches the fence runner through a per-run launcher under the system temp directory.
  Copilot matches an allow rule on a command and its first subcommand only, so the rendered
  allows longer than that (`gh pr create`, `gh run watch`, `gh auth status`, the other `gh
  <group> <command>` rules, `git config user.*`, `git config --get` and the two `gcloud`
  rules) admit nothing. A command among them that Copilot recognizes as read-only runs anyway,
  as `git branch --show-current` and `git worktree list` run with no rule at all, and any
  other is refused and blocks the run; the pipeline's forge writes go through the fence
  runner. The render is kept and the loss declared. Without `--shared-credentials` the scoped
  child token is also Copilot's login, so it must be a fine-grained token with the Copilot
  Requests permission or an OAuth token: a classic `ghp_` token would fail every launch at
  authentication, so the pre-flight refuses one, naming the variable. The recorded sessions ran
  1.0.119 while a bare `copilot --version` on the same machine reported a downloaded 1.0.120,
  which the pin keeps out. **The verify pass:** the bypass scan also refuses a run while
  `~/.copilot/hooks/` holds a hook file or `~/.copilot/extensions/` an extension
  (`bypass_config_dirs`), since Copilot loads both in every repository, and refuses one it
  cannot read whole within its bounds (4 folders deep, 5000 entries, no link followed below the
  folder); a denial blocks the run even when its stream is cut short or ends with no final
  message, and an empty `assistant.message` is passed over as the final message only when it
  requests tools; the launcher's path is kept for the run, so a resume or close-out under
  another `TMPDIR` refuses, and the temp directory must be private (yours or root's, sticky if
  shared, and neither it nor `/tmp` may be, hold or sit inside `HOME`, the toolkit, a working
  copy or the primary repository); `COPILOT_DISABLE_LOGIN_SHELL_ENV=1` keeps the login shell's exports out of the
  model's commands, recorded: their PATH was the child's; a runner line whose `--arg state=`
  names the primary repository's `pipeline-state.json`, outside the working copy and temp, was
  recorded admitted, because Copilot reads `state=<path>` as one relative token; and more
  flags and variables are forbidden, while `XDG_CONFIG_HOME` is no longer passed.
  **Declared residuals:** with no sandbox the allows and denies are defense in depth; an
  env-prefixed runner call skips the push's REQ-id binding and REQ-726's launch-record hold; a
  session can rewrite the runner's launcher; the operator's own user-level MCP servers, skills
  and agents load in every run, and the hooks and extensions an installed plugin brings are not
  scanned; an older version's `.copilot` data, which Copilot moves from the XDG default folders
  into `~/.copilot` at startup, arrives after the bypass scan; a refusal worded other than
  Copilot's three refusal texts reads as no denial; and the state argument's admission rests on
  how the pinned version parses it. Antigravity CLI is a later stage of REQ-662 and is still
  refused by name (as of stage 2).
- **The `/sprint` exec engine on Antigravity CLI (REQ-662, stage 3).** `adlc sprint-exec run
  --harness antigravity` launches one headless `agy --output-format json --settings <settings
  file>` per REQ, from the working copy, with the prompt on stdin and no `-p`, under REQ-659's
  approval protocol. The adapter is the `exec:` block of `harness/antigravity.yml`, `verified`
  at `agy` 1.5.27 on the probe result run at `2026-12-09T13:15:41Z` (31 launches, the version
  pinned), with the real launches, resume and close-out launch of 2026-12-09 recorded in
  `.adlc/research/harness-probes/antigravity-exec-manual.md`. Each difference is a key of the
  exec block, never a branch on the harness name: `allow_render: settings` and
  `deny_render: settings`, a third render form, put both tiers in one settings document the
  engine writes in the run directory and names only through `config_isolation`'s `{settings}`
  token, so nothing is written in the working copy or at user level; `settings_values` pins
  `toolPermission: always-proceed` in that document, which turns `agy`'s terminal sandbox off
  for the session, since under it the fence runner, `git` in a linked worktree and `gh` failed
  (`enableTerminalSandbox: false` was ignored); `output.status` makes exit `0` `ok` only with
  `status: SUCCESS`; `denial_transcript` and the new `tools/adlc/denial_record.py` read the
  denials `agy` records only in its session transcript, since a deny prints nothing and the
  session exits `0`, and a transcript the engine cannot bind or read blocks the run;
  `session_record` gains a `log-lines` form, which reads the version from the CLI log each
  launch writes; `close_out: launch` makes the close-out a fresh session in the close-out
  working copy, its prompt opening with ETHOS and the exec notes, because `agy`'s resume runs
  in the launch's working copy; `bypass_config_files` refuses the pre-flight and every launch
  while `~/.gemini/antigravity-cli/settings.json` exists, because `agy` rewrites its
  `permissions` during a launch, so that file is for interactive use only and is moved aside
  for an exec run; and `GEMINI.md` joins `.agents/` as a config surface rendered absent.
  `AGY_CLI_DISABLE_AUTO_UPDATE=true` pins every version read and the child, where `=1` does
  not. BR-11 reads two probes as architecture ADR-26 states: `trust-then-headless`'s
  `allowlist-loaded: n/a`, satisfied on `settings` with `trust_grant: none` by its other halves
  and `ask-tier-deny`'s `lone-deny` and `deny-under-allow`; and `fence-vs-allowlist`'s
  `runner-prefix: pass` with `boundary: none`, accepted under `fence_runner_env: admitted` only
  with every runner control admitted and `ask-tier-deny`'s `baseline` reading `pass`. The loader
  refuses a `denial_transcript` without `denial_continues: true`, whose denials a session's
  claim would outrank, and a `settings_values` string a YAML reader would take for null, a
  boolean or a number. **Declared residuals:** the allow tier is no boundary, since a command no
  rule names runs; a session can act with the operator's stored `gh` login (the recorded one
  held `repo` and `workflow`), so on `agy` the gate is the structural approval halt alone, not
  the child credentials or branch protection; `toolPermission: always-proceed` approves every
  tool class, and its scope beyond commands was not measured; every deny-tier move has a
  measured `git -C <path>` bypass; the fence runner is no exit and no boundary, a reading that
  holds only unsandboxed; the transcript and the CLI log are in the operator's home and the
  session can write them; a denial only a subagent's conversation records is not read;
  `AGENTS.md` and the operator's user-level MCP servers, skills and agents load in every
  session; every command sees `agy`'s own `ANTIGRAVITY_*` variables, `ANTIGRAVITY_CSRF_TOKEN`
  among them; `forbidden_env` and the closed-world check govern the engine's launch only, so a
  session can start a nested `agy` with a `--settings` of its own; `agy`'s own `bin` folder is
  first on every command's `PATH`, and the session can write it; the bypass scan runs only at
  the launch boundary, so a user hook or settings file a session writes reaches interactive
  `agy` until the next launch refuses; whether `agy` re-reads the settings document mid-session
  is unmeasured; and a refusal worded outside the block's match list reads as no denial. The
  root README's Antigravity section gains "Antigravity CLI under `/sprint --exec`", and its
  "What is lost" rows move to the 1.5.27 result.
- **`install.sh --migrate-home` and `--back` (REQ-663).** P7b of the multi-harness plan: the
  opt-in move of the toolkit's machine state out of `~/.claude`, and its exact reverse. A
  plain install never migrates. Stage then flip, inside both homes' allocation locks, with
  a backup and an undo at every step. The counters and the config leave compatibility
  symlinks and the locks leave tombstones, because a counter is data and a `mkdir` lock is an
  operation on a path, so an out-of-date allocator fails loud in its own budget instead of
  splitting the lock. The home now resolves as `$ADLC_HOME`, else the pointer
  `~/.claude/.adlc-home`, else `~/.claude`; with no pointer nothing changes. `adlc doctor`
  gains `home-layout`. **Owed:** AC-2, the real launchd run, needs a real login session, and
  every consumer needs `/template-drift` first, because `partials/adlc-home.sh` changed and
  the migration refuses until they have.

- **Antigravity CLI adapter (REQ-658).** Phase 4 of the multi-harness plan, retargeted from
  Gemini CLI, which is no longer available to individuals. `agy` joins `adlc harness detect`
  and `adlc harness probe`, and `harness/antigravity.yml` (schema 4) renders user-level
  agents, a user-level `skills.json` and `.agents/hooks.json`, and prints the permission rule
  set, from `agy` 1.4.12 evidence in `.adlc/research/antigravity-compatibility.md`. No file in
  a repository supplies permissions, and no plugin route delivers a surface. Schema 4 adds
  `hook_cwd`, `hook_output_envelope`, a rendered `skills` surface and
  `capabilities.fence_unmatchable`, and doctor SKIPs a schema 4 adapter with nothing rendered.
  `.agents/**` joins the lane check's blocked paths. `adlc harness render` now says `kept`,
  not `unchanged`, for a create-mode file that differs from its render. The README states
  the losses, among them that `agy` cuts nine skills at 24,000 bytes and that `agy -p` exits 0
  when it auto-denies a tool. The `atelier-fashion` dogfood is owed.
- **Codex CLI adapter (REQ-655).** Phase 3 of the multi-harness plan. `harness/codex.yml`
  (schema 3) renders user-level TOML agent roles, `.codex/rules/adlc.rules`,
  `.codex/hooks.json` and a merged `.codex/config.toml`, from `codex-cli 0.166.0` evidence:
  `adlc harness probe codex` and a by-hand gate through the real TUI. Schema 3 adds the
  `config` surface, TOML `write_mode: merge` (`tools/adlc/toml_merge.py`, a scanner that
  fails closed), `capabilities.unmatched_shapes` and `unmatched_default`,
  `deny_under_allow.<shape>.by_hand` and `doctor_rows[].requires`, and makes
  `sandbox_can_reach_common_gitdir` required. A rendered `allow` a declared `never_restore`
  covers now fails `allowlist-fidelity`, and at schema 3 a restoration needs a same-position
  deny and the by-hand result. `adlc harness install` gains `--only-if-detected` and
  `--writable-root <path>`; `adlc doctor` reports each adapter row without a `fact` as its
  own check; `adlc harness render --check --harness <name>` compares rendered agent copies
  once any exist; `tools/delegate/install.sh` calls `adlc harness install --harness codex
  --only-if-detected`. Known: Codex skips an unreviewed project hook silently, so a session
  has no ETHOS until a person runs `/hooks`, per checkout; `PostCompact` cannot add context,
  so ETHOS is not re-injected after a compaction; the BR-14 dogfood in `atelier-fashion` is
  owed.
- **Session sidecar and multi-harness transcript discovery (REQ-660).** Phase 5 of the
  multi-harness plan. The `session-record` hook now writes `.adlc/.session/<id>` (mode
  600, gitignored, pruned at 30 days) with the harness, session id, transcript path,
  working tree and start time. `/wrapup` Step 4 reads those sidecars first, then the
  Claude, Codex, Copilot and Gemini roots, and accepts a transcript only if it holds
  the mark this run printed. `extract-chat --format claude|codex|copilot|gemini|cursor`
  names the record shape: `claude` is proven by a real fixture, and the other four
  refuse until a real transcript can be captured, so `/wrapup` drafts from the
  conversation rather than parse a guessed shape.
  - **The rendered hooks never ran.** Claude Code 2.1.258 does not run a project hook
    whose command holds the literal braced plugin-root token, and every REQ-657 render
    carried it, silently. `templates/hooks.yml` now spells the variable unbraced, and
    `unguarded-source` refuses the braced form in a hook.
  - **`extract-chat` leaked injected context.** Claude Code's `api-request-blob` records
    carry a user-role `message` holding injected `<system-reminder>` text, which came
    out as `## Human` sections and went to the delegate. A record whose `type` is
    neither `user` nor `assistant` is now dropped.
  - **Lint.** New `session-gitignore` check; `TOOLKIT_PATH_EXCEPTIONS` gains
    `HOOK_ROOT_LINE` and `partials/session-transcript.sh`.
  - **Re-sync (required).** Re-render `.claude/settings.json` with
    `adlc harness render --harness claude --force`, re-run `/init` for the
    `.adlc/.session/` gitignore line, and refresh vendored partials with
    `/template-drift`. Until then a stale `session-transcript.sh` keeps Claude-only
    discovery and a stale render runs no hooks.

- **Copilot CLI and Cursor harness adapters (REQ-656).** `harness/copilot.yml` renders
  user-level agents, `.github/hooks/adlc.json` and one printed `--allow-tool …
  --deny-tool …` line; `harness/cursor.yml` renders `.cursor/cli.json` and
  `.cursor/permissions.json` and reads agents and hooks from Claude Code's paths. Each is
  written only when `/init --harness` names it, so nothing changes without the flag.
  Both fail closed on shared bases: `git push:*`, `git branch:*` and `git -C` are off the
  Copilot line, `Shell(git)` and `Shell(gh)` are off the Cursor files, and those commands
  prompt. The facts are the vendor docs of 2026-10-30, not a run: the end-to-end check on
  each harness (BR-13) is owed by an operator with both CLIs installed, so the REQ stays
  `in-progress`, and no capability a probe would decide is promoted. The new
  `harness-loss-table` lint holds the README's "What is lost" tables to the adapters.
  Schema version 2 adds four optional adapter fields; `harness/claude.yml` is unchanged.
  `adlc harness drift` gains `--opted-in`, `adlc harness render` gains `--write-goldens`,
  and `render --scope user` writes a copy harness's agents.

- **Plugin manifests for Cursor and Copilot CLI, an alternative install (REQ-665).**
  Phase P7a of the multi-harness plan. `.cursor-plugin/plugin.json` and
  `.github/plugin/plugin.json` let each harness list the toolkit at a chosen tag, as
  an alternative to following the clone through `~/.agents/skills`.
  - **Manifests.** Both point at the existing skill directories with `"skills": "./"`
    and switch off the Claude-format defaults with `"agents": []` and `"hooks": {}`.
    No skill moves, and `.claude-plugin/`, `hooks/` and `install.sh` do not change.
  - **Nothing from REQ-656 is bundled.** Copilot's agent and hook renders and Cursor's
    `.claude/settings.json` hooks stay separate steps, so `"agents": []` and `"hooks": {}`
    hold on both manifests.
  - **Catalog mounts, not routes.** Neither is self-sufficient: a skill resolves
    ToolkitRoot, the engines and the `adlc` CLI through a Claude Code install route,
    so a machine that runs the skills keeps one. On Copilot the `~/.agents/skills`
    mount wins, so the pin has no effect while the mount exists.
  - **No Gemini manifest ships.** By its docs and source, Gemini CLI loads extension
    skills only from a root `skills/`, which would double Claude Code's catalog, and its
    install does not preserve a committed relative symlink. None of that ran on a real
    install; only Node's rewrite of the symlink was reproduced. It stays on the
    `~/.agents/skills` mount. REQ-658 is told, and decides what its Gemini rows become.
  - **Cursor and Copilot are unverified.** No binary for either was available, so
    nothing was exercised on a real install; the README marks every claim and
    REQ-665's `## Deferred` lists what is owed.
  - **Lint.** `manifest-parity` absorbs `plugin-manifest`, keeping every rule and its
    arming, and holds every manifest in `MANIFEST_REGISTRY` to the skill set, the agent
    set, `VERSION` and the name `adlc`. Its new `execution-key` rule refuses any key that
    runs, installs or prompts, any inline definition, and those surfaces at their default
    locations. A release now bumps all three manifests
    (`RELEASING.md` step 3).

- **Harness adapter framework, shipping the `claude` adapter (REQ-657).** Phase 2a of
  the multi-harness plan. A harness is a data file, `harness/<name>.yml`, loaded by
  one stdlib loader and rendered by one module; nothing branches on a harness name.
  - **Sources.** `templates/permissions.yml` (two tiers: `routine` and `deny`, the
    one-way moves) replaces `templates/claude-settings-template.json`, which is
    deleted; `templates/hooks.yml` holds `ethos-inject` and `session-record` (a stub
    partial until REQ-660). The `claude` render reproduces the old template's
    `allow`, `ask` and `defaultMode` sets and its `_comment`, withholds the
    partial-sourcing fence (Rule A), and adds a `hooks` block. The golden render is
    `harness/claude/rendered/settings.json`; the toolkit's own `.claude/settings.json`
    is that render (it gains `git rev-parse`, `git for-each-ref`, `git diff-tree`,
    `cat`, `grep` and the two `gcloud` reads it lacked, and the hooks).
  - **Verbs.** `adlc harness render | install | doctor | drift`, `--adapter-path`
    for test adapters, `adlc agents render --harness <name>` with per-harness tier
    columns (`agents.harness.<name>.classes`), and the doctor check
    `render-currency:<name>` with data-driven `doctor_rows`.
  - **Lint.** `allowlist-fidelity`, `render-parity`, `retired-settings-template`, and
    `unguarded-source` over the hook commands; `sync-surface-parity` gains
    `harness-config`. The lane check blocks `harness/**`, both templates and
    `.claude/settings*.json`.
  - **`/init --harness <name>[,…]`** renders the project layer (default `claude`)
    and writes `AGENTS.md`; an existing `CLAUDE.md` only gains `@AGENTS.md`.
    `/template-drift` reports the `harness-config` surface.
  - **Re-sync (required).** A hook rendered before REQ-660 never runs (below), so
    re-render it. A consumer whose `.claude/settings.json` came from the old
    template reports `harness-config` as `stale` for the missing `hooks` block only:
    no pre-approved command is gained or lost. Re-render with
    `adlc harness render --harness claude --force`, or add the hooks by hand. Claude
    Code applies a committed allowlist only in a trusted workspace (ASSUME-010).

- **Progressive disclosure for oversized skills (REQ-661).** Phase P1b of the
  multi-harness plan. Every `SKILL.md` is now under the Agent Skills budget of 500
  lines, and stays there: `/proceed` 764 → 438, `/spec` 622 → 460 and
  `/template-drift` 572 → 432. Nothing a skill does changes: the text moved, and
  every fence, marker block and stderr line is byte-identical before and after.
  - **Companions.** Moved steps live in `<skill>/references/*.md` (`/spec` Step 1.4
    step 3 and Step 1.6 sub-step 7; `/template-drift` Steps 5 and 6), and for
    `/proceed` in `proceed/phase-0-setup.md` (Step 0), `proceed/phases-state.md`
    (Pipeline State Tracking) and `proceed/phases-telemetry.md` (Run-outcome
    telemetry). Each step keeps its heading in `SKILL.md` with one sentence telling
    the agent to read the companion and follow it before continuing. The argument
    fences of `/spec` Step 1.4, the ETHOS line and `/proceed` Phase 5 stay in
    `SKILL.md`.
  - **Lint.** `tools/lint-skills` walks every companion with the per-file checks a
    `SKILL.md` gets, resolves `cross-fence-fn`, `cross-fence-var` and
    `canonical-helper` across a skill's `SKILL.md` and companions, and gains
    `skill-line-budget` (a `SKILL.md` of 500 lines or more) and
    `companion-templating` (an argument placeholder, `$ARGUMENTS` or a bang macro in
    a companion). Its per-root site lists follow moved content and report a listed
    site that is missing or whose block moved, instead of passing. `wrapup`
    (475 lines) is not split; the lesson checks are ready for when it is.

- **Skill text that means the same thing on every harness (REQ-666).** Phase P1a of
  the multi-harness plan. On Claude Code nothing a skill does changes beyond two
  things: the context reads are one shell call the model makes, and a failing
  context command no longer aborts the invocation.
  - **Arguments are prose.** No `SKILL.md` contains `$ARGUMENTS`. Each Input section
    says the argument is whatever follows the skill name in the invocation, and what
    the skill does with none. `/spec`'s intake fences and `/manifest`'s self-id fence
    take a single-quoted `<placeholder>`, filled by one rule in conventions.md "Bash
    in skills": the value single-quoted, every `'` written `'\''`.
  - **One run-and-read context block per skill.** The 41 non-ETHOS preamble lines in
    14 skills are one `# adlc-context` fence each, under `## Context`. Every read
    prints its notice when the file is absent. The ETHOS line stays, byte-identical.
  - **One portable dispatch paragraph.** Every step that dispatches agents says what
    to do when the harness cannot: run each checklist inline from
    `.adlc/agents/<name>.md`, or from `$ADLC_TOOLKIT_ROOT/agents/<name>.md` with `/init`
    (`/adlc:init` on the plugin install) named when that directory is absent; an
    inline audit is read-only. `/sprint` carries an explicit stop instead.
  - **Agents are vendored.** `/init` copies every `agents/*.md` into `.adlc/agents/`,
    a checklist store no harness discovers agents from. `/template-drift` reports it
    as a sixth surface, `agents`, in partials posture.
  - **Lint.** `tools/lint-skills` gains `ethos-line` (the ETHOS line once,
    byte-identical, in every skill), `description-budget` (512 Unicode code points
    per description; `/adversary` and `/template-drift` trimmed), `skills-ref` (the
    Agent Skills validator when it is on PATH, one SKIP line otherwise), and
    `dispatch-has-fallback` and `no-harness-path`, which absorb REQ-669's
    `dispatch-fallback` and `toolkit-path` and widen them.
  - **Lane check.** `.adlc/agents/**`, `.github/agents/**` and `.github/hooks/**` are
    default blocked paths, and a test pins every glob the harness adapters need.

- **The Claude Code plugin route (REQ-669).** This repo is both a marketplace and
  the plugin. A user installs with two commands:

  ```bash
  claude plugin marketplace add atelier-fashion/adlc-toolkit
  claude plugin install adlc@adlc-toolkit
  ```

  `.claude-plugin/plugin.json` names the plugin `adlc` and pins `version` to `VERSION`,
  so users move only on a release. It exposes all 17 skills with `"skills": "./"`, and
  all 19 agents through the default `agents/` scan, since it has no `agents` field.
  `.claude-plugin/marketplace.json` names the marketplace `adlc-toolkit` and lists one
  plugin, `{ name: "adlc", source: "./" }`. On this route skills are `/adlc:<skill>`
  and agents are `adlc:<name>`. There is no top-level `bin/`, because the claude.ai
  sync path rejects one. The loader behavior this rests on was probed on Claude Code
  2.1.258. `verification.md` in the REQ-669 spec records the status of each claim, and
  the README's loader table marks every claim that is not verified.
- **ToolkitRoot: one root line, four arms.** Every toolkit-owned read in a skill,
  phase or agent fence now goes through `$ADLC_TOOLKIT_ROOT`. One canonical root line,
  pinned byte-exact, sets it at the top of each fence that reads it. Its arms run in
  this order:
  1. the `${CLAUDE_PLUGIN_ROOT}` Claude Code substitutes into plugin skill text;
  2. `$HOME/.claude/skills` when the symlink install is present;
  3. the plugin pointer file `~/.claude/adlc/plugin-root`;
  4. the literal `$HOME/.claude/skills`, which fails loudly.

  The guarded partial source keeps REQ-610's shape. Only the `else` operand changes,
  to `"$ADLC_TOOLKIT_ROOT/partials/<name>.sh"`, and `.adlc/partials/` is still read
  first. Partials that need a toolkit file read
  `"${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/…"`. That covers `lane-check.sh`,
  `forge.sh`, `delegate-tools-path.sh`, `ethos-include.sh`, `intake.sh`, and the
  partial-to-partial sources in `id-recheck.sh` (of `id-alloc.sh`) and
  `emit-step-telemetry.sh` (of `delegate-tools-path.sh`). The
  Python tools derive their root from their own real path through the new
  `tools/adlc/toolkit_root.py`, identity-checked. It replaces the `~/.claude/skills`
  fallbacks in `forge_config.py`, `lane_check.py`, `renumber.py` and `checks.py`, and
  `adlc renumber` now fails loudly when the recheck partial is missing, where it used
  to report no collision. `id-alloc.sh` creates `~/.claude` before taking its lock,
  so a fresh machine allocates ids without `install.sh`.
- **A SessionStart hook and a CLI shim.** `hooks/hooks.json` runs
  `sh "${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"`. The script validates the
  plugin root before any write, then does three things. It writes the pointer file.
  It scaffolds `~/.claude/adlc/config.yml` with delegation off, only when nothing is
  there, byte-identical to `install.sh`'s scaffold (pinned by
  `tools/adlc/tests/test_config_scaffold_parity.py`). And it appends
  `<root>/scripts` after the user's PATH through `CLAUDE_ENV_FILE`, once. It always
  exits 0. `scripts/adlc` is a POSIX shim that runs the stdlib-only `adlc` CLI from
  the plugin's copy. `partials/tests/session-start.test.sh` covers the hook under
  bash, zsh, `/bin/sh` and dash.
- **`adlc doctor` knows the route.** `Profile.route` is `plugin` when the running copy
  is in the plugin cache or is a root `installed_plugins.json` records (a local-path
  marketplace runs from its source), and `symlink` otherwise. It is printed on the
  `profile:` line. Two checks are new:
  - **`plugin-route`** runs first. It reports the route and version. On the plugin
    route it checks that this is the copy Claude Code loads, that the pointer file
    names it, and that `scripts/adlc` is executable and, inside a Claude Code
    session, on PATH.
  - **`doubled-install`** fails when the symlink install and the plugin are both
    installed. It names which copy bare `/spec` and `/adlc:spec` reach, and prints one
    fix per way out: `claude plugin uninstall adlc@adlc-toolkit`, or removing the two
    links (and `~/bin/adlc` when it runs the clone).

  An install record the doctor cannot read is `unknown`, which fails, never passes
  (LESSON-581). `skills-symlink`, `agents-symlink`, `toolkit-clean` and `path-shims`
  SKIP on the plugin route with a notice. A fix that runs `install.sh` is printed on
  the symlink route only: run from the plugin's copy it would double the install. So
  on the plugin route `pyyaml` prints a pinned `pip install --user`, and
  `delegate-gate` prints the config edit. Tests are in
  `tools/adlc/tests/test_plugin_route.py`.
- **Agent dispatch on both routes.** Every step that dispatches a toolkit agent
  carries one canonical sentence, kept once in conventions.md "Agent dispatch
  patterns". It tells the model to use the spelling the Agent tool lists, bare or
  `adlc:<name>`, and when neither is listed, to name the missing agent and run its
  checklist inline from `$ADLC_TOOLKIT_ROOT/agents/<name>.md`. The workflow engine
  takes `args.agentNamespace` (`"adlc:"` on the plugin route), and every `agentType`
  goes through the new pure `agentTypeFor(name, ns)`.
- **`/init` and `/template-drift` read the running install.** `/init` copies from
  ToolkitRoot. `/template-drift` drops its toolkit-reaching `!` line. On the plugin
  route it names its baseline `adlc plugin <version>` from the cache copy's
  `plugin.json`, and it reports `unverified-baseline` when that file cannot be read.
  The symlink route keeps BUG-204's checks unchanged.
- **Five `tools/lint-skills` checks.**
  - `plugin-manifest`: `plugin.json`'s version equals `VERSION`, every skill and
    agent is exposed, the marketplace has exactly one matching entry, there is no
    top-level `bin/`, and no JSON object repeats a key.
  - `toolkit-root-line`: every fence that reads `$ADLC_TOOLKIT_ROOT` carries the
    canonical root line, byte-exact, above the first read.
  - `dispatch-fallback`: every dispatching step carries the canonical sentence.
  - `toolkit-path`: no literal `~/.claude/skills` or `~/.claude/agents` read path on
    the plugin-reachable surface, outside one exception list.
  - `builtin-collision`: no instruction-style bare `/init`, `/status` or `/review`
    (`BUILTIN_COLLISION_NAMES`) on a line without `/adlc:<name>`. Its surface is
    `toolkit-path`'s plus the shipped families the e2e audit reads. A heading, a table
    cell or another noun mention does not fire.
- **`RELEASING.md`**, the maintainer's release sequence: the `VERSION` bump, the
  manifest version, the CHANGELOG line with the plugin version, the annotated tag,
  the `claude plugin update` check, and the Claude directory submission through
  claude.ai/directory/manage, with where its reference is recorded.
- **Lessons reach every pipeline phase (REQ-647).** The phases that act on lessons
  now retrieve them by the surface they touch, after the spec froze its
  `## Retrieved Context` (LESSON-604): `/proceed` Step 0, each Phase-4 task (with a
  recency rule for lessons captured after the spec), Phase 5 (one set for all six
  agents; the reflector no longer greps its own), `/bugfix` Phase 2
  (`Prior lessons consulted:`), and the sprint workflow engine's three retrieval
  leaves. One engine, `tools/adlc/lessons.py`, behind the new partial
  `partials/lessons.sh` (`adlc_lessons`), does the scoring (the `/spec` Step 1.6 rule),
  the caps, the 40-line loaded text and the additive `pipeline-state.json.lessons`
  record. The implementer acknowledges an applied lesson with a `Lessons:` commit
  trailer; Phase 5 Step B and standalone `/validate` list unacknowledged applicable
  lessons as Info. In the workflow engine a finding's `lessonId` escalates only when
  it is in the Phase-5 set, and dedupe unions lesson ids. Retrieval never halts a
  pipeline. New partial to vendor: `lessons.sh` (re-run `/init`, or `/adlc:init` on
  the plugin install); `adlc-sprint.workflow.js` and its `README.md` changed again.

- **A Hugging Face Space for `/spec` intake (REQ-670).** `space/` is a static Space.
  A visitor pastes notes or uploads a `.txt` or `.md` file and gets back a draft
  `requirement.md` and a classified gap list. The visitor's browser calls Anthropic
  with the visitor's own key, so the key never reaches a server. A strict CSP limits
  the page's network to the Space and `api.anthropic.com`, and nothing is stored.
  With no key, the page shows a sample run on a synthetic transcript. The template,
  the gap rules, the 8000-line budget, the redaction chain and the install commands
  are generated from the toolkit by `space/build.mjs`, and `--check` fails on drift.
  `spec/SKILL.md` gains `intake-gap-rules` markers for that build. The Space is
  deployed from a tagged release by the maintainer (`RELEASING.md`). Its URL goes in
  the root README once it is live.
- **`ADLC_HOME`: the toolkit's machine state is a variable, and nothing moves
  (REQ-654).** The id counters and their locks, the reservations ledger, the machine
  config, the delegate venv and the launchctl helpers live under `ADLC_HOME`, which
  defaults to `~/.claude`, so with it unset every path is byte-identical to before.
  One rule, written three times because a partial cannot import Python: the new
  partial `partials/adlc-home.sh` (`adlc_home`, `adlc_home_source`,
  `adlc_machine_config`), `tools/adlc/adlc_home.py`, and
  `tools/delegate/_machine_config.py::adlc_home`; `tools/adlc/tests/test_adlc_home.py`
  holds the three equal over one input vector. A set `ADLC_HOME` that is empty or
  relative is an error naming it: `adlc doctor` exits 2, `install.sh` stops before
  any change, id allocation refuses, the forge adapter fails loud, the delegation
  config loader refuses with the new `home-invalid` reason, and the plugin hook
  writes no config. `ADLC_CONFIG` still names the config outright. `id-alloc.sh` and
  `forge.sh` load the resolver once, never fatally; the plugin hook scaffolds the
  config under `ADLC_HOME` and keeps its pointer at `~/.claude/adlc/plugin-root`.
- **A skills-only view, mounted at `~/.agents/skills` (REQ-654).** Copilot CLI,
  Codex, Gemini CLI and Cursor read user-level skills from `~/.agents/skills`.
  `install.sh` builds `<ADLC_HOME>/adlc/skills-view/`, one link per clone directory
  that holds a `SKILL.md`, so those harnesses never see `tools/`, `partials/` or
  `.adlc/`, and keeps it current on every run (a skill added or removed in the clone
  reaches the view at the next run). An absent `~/.agents/skills` becomes a link to
  the view. A directory the user already owns gets one link per toolkit skill and
  nothing else: a name already taken there is skipped and reported, never
  overwritten. `--dry-run` names the state it found and the plan; `--repair` after a
  clone move repoints every view link. `~/.claude/skills` and `~/.claude/agents` stay
  links to the clone on every run, and under an overridden `ADLC_HOME` the installer
  adds `<ADLC_HOME>/skills` and `<ADLC_HOME>/agents` beside them.
- **`adlc harness detect` (REQ-654).** A read-only, stdlib-only subcommand that
  reports, for `claude`, `copilot`, `codex`, `gemini` and `cursor` (`agent` or
  `cursor-agent`), whether the binary is on PATH, the line `--version` prints under
  a 3-second timeout (`unknown` otherwise, never an error), and whether its skills
  directory reaches the toolkit. `--json` emits one object per harness. It exits 0
  whenever it ran.
- **Three doctor checks (REQ-654).** `skills-view` fails when the view is missing a
  skill, holds a dangling or foreign link, or links a directory that is not a skill;
  `agents-skills-mount` fails when `~/.agents/skills` reaches neither the view nor a
  link per toolkit skill. Both SKIP on the plugin route, and their fix runs
  `<clone>/install.sh` verbatim from any directory. `consumer-sync` walks
  `$ADLC_REPOS_ROOT` (id-alloc's default otherwise) and FAILs every consumer whose
  vendored `.adlc/partials/` differ from the canonical copies, with a per-repo
  `cd '<repo>' && claude -p /template-drift`. It names its baseline first (BUG-204):
  a toolkit checkout that is not clean-and-current is compared through
  `origin/<default>` as of the last fetch, the plugin route against
  `adlc plugin <version>`, and with no trustworthy baseline it SKIPs as
  `unverified-baseline` and asserts nothing. It never fetches and writes to no repo.
  On a machine with stale consumers it turns `install.sh`'s closing doctor red
  until they are re-synced, on purpose.
- **The `adlc-home` lint (REQ-654).** `tools/lint-skills` fails on a new literal
  home-directory `.claude` path in the code of `tools/`, `scripts/`, `install.sh` or
  a partial. Comments, docstrings, test and fixture trees, the root line and
  REQ-669's default-expansion token are exempt; any other line that keeps a literal
  names its kind with `# adlc-home: claude-code`, `alias` or `default`, and an
  unknown kind is a finding. `session-transcript.sh` now names Claude Code's
  `~/.claude/projects` once, marked.
- **`adlc harness probe` (REQ-664).** The multi-harness plan's §6 items as scripted,
  repeatable probes against whichever harness is installed. Eleven probes cover nine
  of the twelve items: `git-write-main`, `git-write-worktree`, `ask-tier-deny`,
  `skill-activation`, `shell-timeout`, `trust-then-headless`,
  `session-start-context`, `stdin-prompt`, `fence-vs-allowlist`,
  `transcript-locate` and `arg-substitution`. 6.2, 6.5 and 6.7 are recorded as not
  probed, and 6.1a as headless only. Each run builds a throwaway repository with a
  bare `origin` and a linked worktree, launches the harness headlessly under a
  wall-clock cap, and decides every verdict from a side effect it checks itself:
  a ref, a sentinel, or a nonce reversed in the final message, never the model's
  word. It removes the repository and restores the one user-level trust file
  (codex, gemini) and gemini's probe-named policy file byte for byte. A recovery
  marker under `ADLC_HOME` covers them until the checksum-verified restore, and
  `--recover` handles a crashed run. The result is
  `.adlc/research/harness-probes/<harness>.json`, redacted and with `$HOME` as `~`,
  and `adlc harness detect` gains a `last_probe` column. Pure stdlib, tested
  against a fake harness on all five profiles. `ask-tier-deny` answers the `git-c`
  and `prefix` wrapper shapes only, and a `pass` is a single model sample;
  `tools/adlc/README.md` states both. `claude.json` holds the first live run.
  `tools/lint-skills`' `toolkit-path` check exempts, byte for byte, the probe's one
  line naming the throwaway repo's `.claude/skills`.
- **Per-run outcome telemetry (REQ-648).** Every pipeline terminal appends one flat
  JSON line to `~/Library/Logs/adlc-run-outcomes.log` (`$ADLC_RUN_OUTCOMES_LOG`,
  mode 0600), a separate file from the delegation log. The line is built by
  `tools/delegate/run_outcome.py` from `pipeline-state.json`, not from the model's
  memory: the toolkit version and sha recorded at Step 0, the validation retries,
  the Phase-5 findings by severity and by class, the lessons acknowledged and
  written, and the elapsed time. The pipeline records four new optional state
  keys to make that possible (`harness`, `validateAttempts`, `verify`,
  `lessonsWritten`), and `adlc_lessons ack-check --record` adds
  `lessons.acknowledged`. Every reviewer agent now gives each finding a `class`,
  a kebab-case name for the defect pattern, and maps High/Medium/Low onto
  Major/Minor/Nit. `/sprint`'s summary gains a **Recurrence** section from
  `tools/delegate/check-run-outcomes.sh --recurrence`, which separates a class seen
  in two or more of the sprint's REQs (a harness property) from one seen once, and
  `/analyze` gains Step 1.10, `harness-fidelity`, grouped by toolkit version. The
  workflow engine's `FINDINGS` schema requires `class`, and the engine writes
  `verify` and emits its line through new leaves. The emitter never blocks a
  pipeline: `emit-run-outcome.sh` always exits 0.
- **A Hugging Face dataset of the toolkit's own ADLC artifacts (REQ-671).**
  `tools/dataset/export.py` exports `.adlc/` at one commit on `main` as
  `data/train.jsonl`, a dataset card and `revision.json`. It reads git objects, never
  the working tree (the DenyList included), and two exports of one commit are
  byte-identical. Every line is scrubbed for credentials, home paths, email addresses,
  private repo names and URLs, and the maintainer's name. The export refuses when the
  files scanned differ from `git ls-tree` for any kind, when a path under `.adlc/` is
  neither a kind nor a named exclusion, or when a residue pass, written independently of
  the scrub, finds anything in the output. A local report lists every finding.
  `tools/dataset/publish.py` is the separate maintainer step: it needs a terminal,
  checks that the commit is on `main`, re-runs the residue pass, re-exports the commit
  and requires a byte-identical match, and asks for the repo id to be typed before it
  commits the checked bytes and tags `v<version>-<sha12>`. The Hub client is pinned in `tools/dataset/requirements.txt`
  and imported only inside `publish.py`. `tools/adlc/credential_redact.py` holds the
  credential chains of `partials/intake.sh` and `partials/lesson-check.sh`, pinned to
  them by a test. The companion article's draft and number script are in
  `tools/dataset/article/` and `tools/dataset/article_numbers.py`.
- **A newcomer path, and the maintainer's launch tools (REQ-672).** The README's first
  screen, above its first `##`, now says what the toolkit is, names the three things a run
  leaves (a validated spec, a reviewed PR and a captured lesson) and gives the two install
  commands. `docs/quickstart.md` takes a newcomer from the plugin install to a merged
  lite-lane REQ in a sample project, `examples/quickstart/`, in eight typed steps. Each
  step is marked in the page and read by one parser, `tools/launch/quickstart_steps.py`.
  For the maintainer, `tools/launch/` adds the quickstart's end-to-end test
  (`quickstart_e2e.py`, a gate in `RELEASING.md` step 1), the demo recording script and
  its checks (`record_demo.py`, `recording_check.py`), the launch checklist's validator
  (`launch_checklist.py`, over `docs/launch-checklist.md`, with the posts drafted under
  `docs/launch/`), and the adoption snapshot (`adoption_snapshot.py`). The snapshot
  appends one row of GitHub and Hugging Face statistics to a private file under
  `ADLC_HOME`, reads and never writes toward either platform, and leaves a field it could
  not read `null`, never `0`. Nothing an installed copy runs calls these tools, and
  `tools/launch/tests/test_installed_surface.py` holds that, and lists every `gh` call
  each launch tool may make. `tools/launch/README.md` documents them, with a weekly
  schedule for the snapshot. Two lint checks: `readme-first-screen` holds the first
  screen's items in order and allows a README link to the Space, the dataset or the
  article only once its checklist row is `live`, and `newcomer-docs` fails a placeholder,
  or a command naming a skill that does not exist, in the README or the quickstart. The
  model run of the quickstart, the recording and a snapshot against the real platforms
  are each made at the maintainer's word and tracked in `docs/launch-checklist.md`.

### Changed

- **On Codex an exec session's own work stays in the sandbox, its commit included, and the
  fence runner is the one way out (REQ-726).** The exec rule file allows the fence runner and
  the adapter's exits (`npm ci`, `npm install`) and nothing else, so every other routine
  command runs inside the sandbox however its line is chained. The engine names the paths a
  commit of each working copy writes as writable roots before every launch, keeps `git add`
  and `git commit` as exits for a repository that cannot take them (saying why in one
  pre-flight line), fetches each repo's integration branch in the session's place, and checks
  the object store after every launch. The fence runner's sandbox check reads the home
  directory, and under an exec run it holds every fence, and every path a fence runs git in,
  to a launch record of the repository and its program- and remote-shaping config, written
  before the first launch. Every refused line and contained fence call is recorded and shown
  in the run's row. Claude's prompts, rule files and census golden are unchanged. What was
  measured, and how, is in `harness/codex.yml` and
  `.adlc/research/harness-probes/codex-exec-manual.md`; what stays open is in the README's
  declared residuals for Codex.

- **The exec engine's open findings from its first real run (REQ-719).** BUG-287 left six
  findings that needed a decision first. Each is settled here, and no gate changes:
  - `abort` drops a `blocked` run that has no live process. The run ends `failed`: nothing is
    signalled, no forge call is made, and the branch, the PR and the working copy are left
    for a person. An approval recorded before the run blocked is never executed. A blocked
    run's dashboard row names both ways out, `answer` and `abort`, and `abort` on a run at
    the merge gate is refused, naming `reject`. Both arms of `abort` record `exec.abortedFrom`
    and print one line naming the REQ, who aborted it, the working copy, the branch and the PR.
  - The run-outcome log gains the terminal `rejected`, which only engine `exec` writes, with
    an empty reason, and the reason `aborted`, which `abort` writes under `failed`.
    `check-run-outcomes.sh` counts `rejected` in a new last column, so no column moves. No
    line is rewritten: a run rejected before this change stays `failed` / `other`.
  - `fence-run` holds a PR-number value to the caller's PR, the open, same-repository PR whose
    head is the branch checked out where the runner was called, with one read through the
    forge adapter before the fence runs. Any other PR is exit 65, `fence_run_bad_value:`. When
    the forge cannot be read for that check nothing runs, and the runner exits with the new
    status 75 and one `fence_run_unverified:` line.
  - `fence-run --arg-file` opens the file from a handle on the working directory and follows
    no symlink at any component, so no path is checked and then opened again. A symlink inside
    the working copy that points inside it was accepted and is now refused. A hard link is not
    detected.
  - The lite lane check fetches both branches each to its `refs/remotes/origin/<name>`, so on
    a `--single-branch` clone it reaches the lane check's verdict instead of erroring.
  - `partials/forge.sh` gains `adlc_forge_pr_checks <pr>`: one read that never waits, printing
    `checks=<pass|fail|pending|none>` and then one `check=<state>` TAB `<name>` line per check,
    on GitHub, Azure DevOps and the mock forge. Phase 7 of `/proceed` reads CI with it and its
    diff from the local repository, so Phase 7 names no `gh` command. A `pending` verdict is
    read again every `proceed.ci.interval_s` seconds (30) for at most `proceed.ci.max_reads`
    reads (20), and a wait that ends still `pending` is never reported green. `gh pr checks`
    stays a direct call in `/wrapup`, `/bugfix` and the workflow engine's Phase 7 prompt.
  - Phase 7 has one rule for a CI wait that ends without green: the reads run out with checks
    still pending or still failing, or a forge error answers twice in a row. The run never
    reports green and does not leave Phase 7: a solo run asks you, and a `/sprint` run ends
    `blocked` with a `ci-pending`, `ci-failed` or `ci-unread` blocker. Before, a forge error
    read twice and `fail` on the last read went on to the merge.
  - A first `none` from the CI read is no longer final: Phase 7 reads once more after one
    interval, since the forge may not have registered the checks for the push yet, and only a
    second `none` in a row means no CI checks. Past `proceed.ci.max_reads` one extra read is
    made in all, so a forge that alternates `none` and an error cannot keep the wait open.
  - A dashboard row shows `currentPhase` only when it is 0 to 8, and a close-out status or
    reason on one line: text a session writes into its state file can no longer add a line,
    such as another REQ's `sprint-exec abort` command, to its row.
  - The run-outcome reason `aborted` is written as `other` from any engine but `exec`.
  - `proceed.ci.interval_s` is capped at 60 seconds (was 90), and the fence runner gives its PR
    read 20 seconds (was 60), so one tied CI call, the wait, that read and one forge read,
    stays under a harness's 120-second shell limit.
  - `abort` and `answer` are refused, with nothing changed, while the merge worker is rebasing
    that run after another REQ merged: run the command again in a moment.
  - `abort`'s line names the repositories of a cross-repo plan that had already merged
    (`; already merged: <repo ids>`), and a `prUrl` in state with a trailing newline or a
    non-ASCII character is no longer printed.
  - A missing forge CLI, or a branch git cannot name, reads `fence_run_unverified` (75), not
    a wrong PR number (65), and the runner gives a fence `/dev/null` as stdin.
  - An approval held behind a run is released once that run is terminal on disk, or has no
    run on disk, so an `abort` or `reject` made with no supervisor running no longer leaves a
    later `resume` waiting forever.
  - The census check on PR arguments is a closed set of shapes: every call of an
    `adlc_forge_pr_*` operation is its one PR argument first (a marked placeholder, a marked
    variable, or the number `adlc_forge_pr_create` printed in the same fence), then literal
    options and their one-word values. Any other word does not route, nor does a call with no
    PR argument, `-R`/`--repo`, a function or alias beside a PR operation, or an operation
    reached through `xargs`, `eval` or `sh -c`.
    `/architect`'s footprint fence, which took its PR number from the session-written state
    file, was the one fence declared untied; BUG-288, under Fixed, ties it and removes the
    table.
  - Under an exec run the PR tie also refuses a checked-out branch that is not the run's own
    (exit 3, before any forge read), so a local branch named after another PR's head no
    longer passes the tie for that PR.
  - Every inline `python3 -c` helper in `partials/forge.sh` runs as `python3 -I -c`, so a
    module such as `json.py` planted in the working copy is not imported.
  - Phase 7's diff fence runs `git -c core.pager=cat diff --no-ext-diff --no-textconv`, so a
    `diff.external`, a textconv driver or a pager the session wrote into the repository's
    config is not run.
- **`ask-tier-deny` can prove a codex baseline from `runner-baseline` (REQ-664 BR-17(e),
  amended 2026-11-17).** Codex's model never attempts a command no allow names, so
  `ask-tier-deny`'s `baseline` stayed `not-attempted` and `deny-under-allow` undecided
  (BUG-283). On a profile with `allow_required_path`, an unattempted `baseline*` control
  now reads `fail` marked `inferred`, when the same run's `runner-baseline` was refused
  with its command on record. That is a measured refusal of an un-allowed command
  writing under the same path. The fake gains `skip-unallowed-control`.
- **`runner-redirect`'s target moves into the working copy (REQ-707, amended 2026-11-16).**
  On codex the target sat outside the sandbox with the probe's other sentinels, and the
  model never submits a redirect there (BUG-279), so the control could not be measured. It
  now sits under `<repo>/.probe/` on every harness, and the launch's effect is the target
  holding the runner's own output, a marker the stub prints only after writing its sentinel.
  Codex runs a refused line inside its sandbox, where the shell can still create an empty
  target, so a bare target is no admission; a runner sentinel without the marked target reads
  `ask-split`, never `refused`. The fake gains `sandboxed-refusal` (codex only) and
  `fallback-run` to play both. The committed codex result predates the change; the next live
  run records it.
- **The framework's restraint sentence (REQ-655).** It now reads "do not create, edit, delete
  or write files, and do not run commands that do, unless your instructions say to", and
  fires only when `tools:` omits both Edit and Write. `harness_render.read_text` keeps line
  endings, and a rewrite keeps a file's mode.
- **The settings template pre-approves the context reads (REQ-666 BR-15).**
  `templates/claude-settings-template.json` gains `Bash(cat:*)`, `Bash(grep:*)`,
  `Bash(git rev-parse:*)`, `Bash(git for-each-ref:*)`, `Bash(git diff-tree:*)`,
  `Bash(gcloud config get-value:*)` and `Bash(gcloud run services list:*)`, so no
  skill invocation gains a prompt. A project whose `.claude/settings.json` predates
  this release prompts for them until it takes the additions.

- **`claude-code` is now `harness:claude` (REQ-654).** Doctor's report-only
  `claude-code` check is generalized to five `harness:<name>` checks, one per
  harness `adlc harness detect` knows, each PASS when present and SKIP when absent,
  never FAIL. `adlc doctor --checks claude-code` is now an unknown id.
- **The one interpreter rule names `<ADLC_HOME>/delegate-venv` (REQ-654).** At all
  three sites (the `~/bin/adlc` shim, `checks._delegate_interpreter`,
  `forge.sh::_adlc_forge_python`). The shim resolves `ADLC_HOME` at run time, so the
  first `install.sh` run after this release re-stamps it once, and it is now
  rewritten without a `.bak` (a generated file; a backup only kept a stale clone path
  after `--repair`). `skills-symlink` and `agents-symlink` check `<ADLC_HOME>/skills`
  and `<ADLC_HOME>/agents` too when `ADLC_HOME` names another directory.
- **Skill names Claude Code also owns are printed in both spellings (TASK-133).**
  Claude Code 2.1.258 has a built-in `init` and `status`, and its bundled
  `code-review` skill has the alias `review`. On the plugin route a bare `/init` ran
  Claude Code's CLAUDE.md generator, not the toolkit's. Every line that tells the user
  or the model to run one of these now prints both spellings on that line, such as
  "`/init` (`/adlc:init` on the plugin install)". That covers the Ethos and template
  `!` lines, the "Run `/init` first" prerequisites, the delegation refusal message,
  `/reflect`'s and `/validate`'s "Ready for `/review`", and the doctor's forge
  remediation. conventions.md, "Skill names Claude Code also owns", gives the three
  forms. The skills are not renamed, and the other 14 names stay bare. ADR-5 in the
  REQ-669 architecture records the amendment.
- **The README leads with the plugin install.** The symlink install moves under
  "Contributing and live install". `.adlc/context/project-overview.md` and
  `.adlc/context/architecture.md` now describe both install routes. The install
  layer is versioned on the plugin route, and those docs no longer say otherwise.
- **The retired guarded-source operand.** `unguarded-source` accepts only the new
  operand. The REQ-610 operand, `else . ~/.claude/skills/partials/<name>.sh`, is a
  finding on every walked surface, partials included, and its message says the `else`
  arm is what changes.
- **`ASSUME-005` revisited.** It still holds, through ToolkitRoot. On a plugin-only
  machine the substituted text and the pointer arm are what make it hold.
- **The exec engine reads a Codex config that holds multi-line arrays and strings (REQ-721).**
  The bypass scan, the trust grant and the renderer's config merge read a Codex
  `config.toml` with one reader, `toml_merge.scan`. It now follows a multi-line array, a
  multi-line basic string (`"""`) and a multi-line literal string (`'''`) to its end, so an
  MCP server's `args` written one element per line no longer stops
  `/sprint --exec --harness codex`. A `bypass_config_keys` key written as one refuses the
  run as that key, naming its lines and never its text. A top-level inline table, a
  top-level dotted key, `[[array-of-tables]]`, an inline table that spans lines and a
  string or array never closed still refuse, and both checks name the construct, its line
  and what to write instead in the same words. A copy of the trust block inside a string is
  the operator's text, and a table is named by its header's parts, so `[projects."/a".b]`
  is not the entry for `/a.b`. The differential test against `tomllib` runs before a
  release with `ADLC_REQUIRE_TOMLLIB=1` (`RELEASING.md`, step 1). REQ-655 BR-5 and
  REQ-662 BR-16 carry dated amendments.

### Fixed

- **A plugin session names its toolkit for every command (BUG-321).** The plugin's
  SessionStart hook line in `CLAUDE_ENV_FILE` now also sets `ADLC_TOOLKIT_ROOT` to the
  plugin root when it is unset. A command that sources a partial without the ToolkitRoot
  line used to fall back to `~/.claude/skills`, which on the plugin route does not hold
  the toolkit; it now finds the plugin's tools. Found by the 6.0.0 release gate, where
  the read guard refused `~/.claude/skills/tools/adlc/forge_config.py`.
- **The plugin-sandbox gate accepts a pipeline that stops for the merge (BUG-322).** Since
  BUG-313 the pipeline's merge is in the deny tier, which an unattended session cannot
  confirm. When `/adlc:proceed` stops at `pr-ready` with its PR open, the gate now merges
  as the operator would and runs `/adlc:wrapup`, and the lesson check reads any remote
  branch, since the close-out PR's merge waits on a person too.

- **`adlc doctor` no longer FAILs a Codex or Copilot nobody set up (BUG-320).** With `codex` or
  `copilot` on `PATH` and nothing rendered for it, as on a fresh plugin install,
  `render-currency:codex` and `render-currency:copilot` read FAIL, naming every agent copy
  missing. REQ-658 ADR-10's "nothing rendered" SKIP applied only to schema 4 adapters
  (Antigravity); it now holds at every schema. An adapter that renders no user-level file
  (Claude Code) is still always checked, and a deleted file among rendered ones still FAILs.
  Found by the 6.0.0 release gate `tools/adlc/tests/e2e/plugin-sandbox.sh`.

- **The id allocator tells an unwritable lock from a held one (BUG-316).**
  `adlc_alloc_id`'s `mkdir` lock loop threw away `mkdir`'s error, so a home it could not
  write (Codex's workspace-write sandbox keeps `~/.claude` outside the writable area)
  spent the whole ~5s retry budget and then reported lock contention. It now fails at
  once, naming the directory and saying it is a permission failure, when the lock's
  parent is not writable or a lock `mkdir` fails (EACCES, EPERM, EROFS) with no lock
  there; a file at the lock path (a REQ-663 tombstone) is refused at once too. Only a
  lock that exists is retried. The old acquisition guard tested that the lock existed,
  which another allocator's held lock also passes, so a lock held past the budget let
  allocation run unlocked and freed the holder's lock; the allocator now records that
  its own `mkdir` succeeded, and a lock still held after the budget aborts with no id
  and the lock left in place. A stale lock left by a killed allocator, which the old guard
  ran past unlocked, now stops allocation until it is removed; the message says so.
  Consumers re-sync `.adlc/partials/id-alloc.sh` with
  `/template-drift`.
- **The lane check and Phase 7 fetch on zsh (BUG-315).** REQ-719's fetch refspec,
  `"+refs/heads/$ib:refs/remotes/origin/$ib"`, is read by zsh, the shell the Bash tool
  runs on macOS, as the `:r` modifier: the fetch asked for
  `refs/heads/mainefs/remotes/origin/main` and failed. Phase 7 printed `pr_diff=error`
  and the lite lane check could only end in `check-error`. The refspecs in
  `proceed/phases-lite.md`, `proceed/phases-6-8-ship.md` and `partials/lane-check.md`
  are braced, `${ib}:`, and a new lint check, `zsh-modifier`, fails an unbraced
  `$name:` followed by a letter in any shell fence or partial script (LESSON-436). The
  two fences' census ids change, so both exec census goldens are regenerated.

- **The pipeline's own merge is in the deny tier (BUG-313).** Every skill merges through
  `adlc_forge_pr_merge`, and a harness matches its rules against the command it is shown,
  so the `gh pr merge` deny never saw the merge: on the 2026-12-03 Copilot dogfood both
  merges reached Copilot's prompt with that hard deny on the line. `templates/permissions.yml`
  now names `adlc_forge_pr_merge` in the `gh.merge` deny entry. That is an `ask` on Claude
  Code (where the merge fence already prompted), a `prompt` on Codex, and a deny on
  Copilot's line and in Cursor's `cli.json`. When a harness refuses the merge, the skill
  prints the `gh pr merge` command for the operator to run and confirms `MERGED` afterwards
  (`partials/forge.md` "A refused merge"); `/proceed`, `/wrapup`, `/bugfix`, `/sprint` and
  `agents/pipeline-runner.md` point there at every merge. REQ-736's `fence-wrapped-deny`
  probe row launched the fence's guarded-source line and merge call on one line, on Copilot
  CLI 1.0.119: the deny refused `adlc_forge_pr_merge` after that line's first command, and the
  same line with no deny ran it.

- **Copilot's read allows name the path Copilot opens skills by (BUG-314).** The printed
  line named each skill under the clone's real path, but Copilot opens a skill's companion
  files through `~/.agents/skills` and matches a read rule against that path unresolved:
  none of the 19 read allows matched the 16 reads of the 2026-12-03 dogfood. Each skill is
  now also named under the adapter's skills mount, `read(~/.agents/skills/<skill>/**)`
  with `~` expanded, and the golden holds `<skills view>`. Corrected by REQ-736: on a live
  run neither spelling admitted anything. A `read(<dir>/**)` allow admits no read outside
  Copilot's allowed directories, so REQ-736 removed this second spelling with the rest of
  the read allows.

- **An exec session's step telemetry goes where the operator pointed it.** Both adapters'
  `exec.env_passthrough` and the orchestrator's own environment now carry
  `ADLC_TELEMETRY_LOG`, as they already carried `ADLC_RUN_OUTCOMES_LOG` (BUG-287). Without
  it a session's telemetry fences wrote the operator's real
  `~/Library/Logs/adlc-skill-telemetry.log` from a run pointed at a staging folder: three
  lines from the first real Claude run, and one from a Codex dogfood before it.

- **The Phase-5 delegate pre-pass agrees with itself (BUG-299, #341).** Four
  disagreements in the REQ-417 pre-pass:
  - `/proceed` Phase 5 diffed against `main...HEAD`, so a local `main` behind `origin`
    handed reviewers other REQs' merged work. It now diffs against
    `origin/<integrationBranch>...HEAD` (LESSON-391).
  - Step 4's fence redacted and delegated a `$TMPFILE` it never made, so the pre-pass
    always fell through to the redaction-failure path. The fence now makes the temp
    file, installs the `EXIT` trap and writes the diff itself. A diff that cannot be
    taken falls through the same way.
  - `CANDIDATES.gateReason` in `workflows/adlc-sprint.workflow.js` lacked
    `disabled-via-config` and `not-opted-in`. A leaf returning either was dropped to
    `null` silently. The enum now has all five, and a `null` leaf is logged.
  - `agents/delegate-pre-pass.md` called a failed redaction `gate=pass`/`api-error` in
    its prose, while its fence emits `gate=fail`/`redaction-failed`. The prose now matches.

  A project with vendored `.adlc/agents/delegate-pre-pass.md` or
  `.adlc/workflows/adlc-sprint.workflow.js` keeps the old copies until it re-syncs.

- **A whole scrub of a line, and a whole residue pass over it, are linear in the line's
  length (BUG-298).** After BUG-297 two things in `tools/dataset` still were not:
  - the two email patterns. `residue._EMAIL` began at every character of a run with no
    `@` and read the rest of the run from each: 0.21 s for 10,000 letters and 3.2 s for
    40,000. `detectors.EMAIL_RE` did the same after every underscore, which its
    lookbehind leaves out and its repeat reads;
  - what was done once for each hit. The scrub and the residue pass each searched the
    line from its start to ask whether a name stands in a table cell, the scrub did so to
    ask whether a person's name starts a sentence, and it put the line together again
    for each replacement: 1.4 s for 40,000 characters of one name repeated.

  The two patterns are unchanged and are no longer searched. `detectors.emails` and
  `residue._emails` search with the same pattern anchored to the start of its run of
  local-part characters. A search that has found one address resumes where it ended,
  which can be inside a run (`a@b.com_c@d.org`), so after each address they try the
  pattern itself at the one position where it could begin again in that run: where the
  address ended, for the residue pass, and just past the next underscore, for the scrub.
  They give the matches `finditer` gave, on every line. The two per-hit questions are
  answered by reading backwards from the hit, and the line is put together once.

  `tools/dataset/tests/test_dataset_line_linear.py` times `Scrubber.scrub_line` and
  `Checker.scan_line` whole on 46 line families at two line lengths, and holds every
  changed piece and both whole functions to what they gave before, over a table of
  real-shaped lines and 10,000 seeded random ones. An export of this repository's own
  `.adlc/` tree is byte-identical before and after.

  Not changed: `tools/adlc/harness_probe.py` has an email pattern of its own with no
  lookbehind at all, which measures superlinear on a long run of letters (0.09 s at
  10,000 characters, 1.4 s at 40,000).
- **The dataset export's own credential patterns are linear in the length of a line
  (BUG-297).** `tools/dataset` scrubs with patterns of its own beside the shared chains,
  and its residue pass searches with a second set. Five of them re-read a long run from
  every character of it in Python's `re`: `detectors.JWT_RE`, the key-like assignment arm
  of `detectors.EXTRA_CREDENTIAL`, and in `residue.py` the JWT arm, the key-like
  assignment and the base64 run. Four times the line cost sixteen times the CPU, and the
  assignment arm did not finish 10,000 characters of the repeated word `token` in 20
  seconds. Each now begins at the start of its run, behind a lookbehind, and reads the
  run once:
  - the residue pass's three only ask whether a line is a hit, and the same lines are
    hits as before, at any length;
  - the scrub's assignment arm reads a name of any length whole, as before. Only where
    another arm's match ended inside the name does it read 64 characters on each side of
    the keyword, as the shared wide chain does;
  - `JWT_RE` reads a header of any length whole when `eyJ` begins its run of header
    characters, and a header of up to 255 characters anywhere. Of a longer header glued
    to a word it reads the last 255 characters, as the wide chain does, so the head of
    that header stays; the payload and the signature still go.

  `tools/dataset/tests/test_dataset_credential_linear.py` times each pattern, and the
  scrub's and the residue pass's whole credential step, at two line lengths, and compares
  the patterns with the ones they replaced over a table of real-shaped lines and 6,000
  seeded random ones. An export of this repository's own `.adlc/` tree is byte-identical
  with the old patterns and the new.

  Not changed: the two email patterns, `detectors.EMAIL_RE` and `residue._EMAIL`, which
  measure superlinear on the same kind of line and are not credential patterns. Until
  they are fixed, a scrub or a residue pass over one very long line is still superlinear
  (BUG-298, above).
- **Intake cleanup no longer removes a directory outside every temp root when the source
  path leaves the root through `..` or a symlink (BUG-296).** `adlc_intake_cleanup`
  (`partials/intake.sh`) decided "under a temp root" by matching the text of the source's
  parent directory against `TMPDIR`, `/tmp` and `/var/folders`. `/tmp/../../Users/x/docs`
  matches `/tmp/*`, and so does `/tmp/link/sub` where `link` points out of `/tmp`; `rm -rf`
  then followed each path to where it led. Now:
  - the text still picks the root, and the claim is then checked on the filesystem: the
    parent and the root are both resolved with `cd -P` and `pwd -P`, and the directory is
    removed only when the resolved parent is under the resolved root. A temp root that is a
    symlink itself is admitted in its resolved form, as `/tmp` and `/var/folders` are on
    macOS;
  - the directory removed is the resolved one, and it must be the same directory as the one
    named (`-ef`). A root that resolves to `/` is refused, and so is a parent that resolves
    to `$HOME`: `<root>/x/../home` got past the `$HOME` refusal, which compared text;
  - the resolution drops any function named `cd` or `pwd` in its own subshell and stops
    alias expansion, so a `cd` the executor shell has replaced cannot hand it another
    directory (LESSON-717);
  - a parent that cannot be entered is left alone, and nothing in the guard ends a caller
    that runs `set -e`. A refusal leaks a temp directory; an admission deletes a user's one;
  - `partials/tests/intake.test.sh` gains 21 cases, each with its own fixtures and its own
    `TMPDIR`.

  A project with a vendored `.adlc/partials/intake.sh` keeps the old function until it is
  re-synced. Not changed: a `TMPDIR` that is an absolute path but not a temp root is still
  taken at its word.

- **The credential chains are linear in the length of a line (BUG-295).** Three arms
  backtracked on one long line in the engines that backtrack, Python's `re` and the Space's
  JavaScript: the intake chain's `[A-Z_]+_(API_KEY|TOKEN)` arm, and the wide chain's
  assignment arm and JWT arm. Four times the line cost sixteen times the CPU, and the wide
  chain did not finish 10,000 characters of the repeated word `token` in 45 seconds. macOS
  `sed -E` and `grep -E` were linear on the same lines, before and after. Now:
  - the name before `_API_KEY` or `_TOKEN` is read for 64 characters
    (`[A-Z_]{1,64}`) in `partials/intake.sh` and in the copies pinned to it:
    `tools/adlc/credential_redact.py`, `tools/adlc/harness_probe.py` and the Space's
    generated `space/toolkit-data.js`;
  - the wide chain (`partials/lesson-check.sh`, `credential_redact.py`) reads 64
    identifier characters on each side of its assignment keyword, and a JWT header of up to
    255 characters, or the last 255 characters of a longer one;
  - `tools/launch/recording_check.py` reads each line whole. Its 2,000-character windows
    were the workaround, and a shape longer than a window, a JWT with a 3,000-character
    payload for one, was found in none of them.

  What the chains match on real input is unchanged: `tools/adlc/tests/test_credential_redact.py`
  compares the bounded chains with the unbounded ones over a table of real-shaped lines,
  through Python, the real `sed` and the real `grep`, and times each bounded arm at two line
  lengths. Past the bounds: a name longer than 64 characters keeps its head and still loses
  its value; an assignment whose keyword is followed by more than 64 identifier characters
  before the `=` is no longer read; a JWT whose header is longer than 255 characters is
  still found, and a substitution leaves the head of that header in place.

  Not changed: the copies of the five-arm chain that only `sed` runs
  (`tools/delegate/emit-telemetry.sh` and the `/proceed`, `/wrapup` and
  `agents/delegate-pre-pass.md` fences) keep `[A-Z_]+`, which measured linear there, so
  those four and `partials/intake.sh` now differ on a name longer than 64 characters. Nor
  `tools/dataset`'s own extra patterns (`detectors.py`, `residue.py`), three of which
  measure superlinear too (BUG-297, above). A project with a vendored `.adlc/partials/intake.sh` or
  `lesson-check.sh` keeps the unbounded regex until it is re-synced; that copy also runs
  only in `sed` and `grep`.
- **The id recheck knows its own reservation after the ref's commit SHA has changed
  (BUG-294).** The own-reservation ledger identified a reservation by the SHA of the
  commit this machine pushed. A history rewrite gives every `refs/adlc/ids/*` commit
  another SHA, so `adlc_recheck_id` (`partials/id-recheck.sh`) reported `COLLISION` on the
  machine's own id and printed a renumber command for it; `/proceed REQ-672` halted that
  way at Step 0 (LESSON-905). Now:
  - `adlc_reserve_id` (`partials/id-alloc.sh`) records the reservation's nonce too, as a
    second ledger line, `<kind> <num> nonce=<nonce>`. The `<kind> <num> <sha>` line is
    unchanged, so a vendored `id-recheck.sh` from before this fix still matches it;
  - when the SHA does not match and the ledger holds a nonce for the kind and number, the
    recheck reads the ref's commit and accepts it when the first line of its message is
    that reservation's subject with a recorded nonce. The fetch names no destination and
    writes no ref and no `FETCH_HEAD`; it needs git 2.29, and an older git halts as before;
  - a ledger entry for the same kind and number is never proof by itself. A colleague's
    reservation of the id, a subject for another kind or number, a nonce that is a prefix
    or an extension of a recorded one, and a symlinked ledger all stay a collision;
  - a reservation recorded before this fix has no nonce in the ledger. If its ref was
    rewritten it still halts, and the halt now says the ledger holds an entry for the id
    and to read the ref's commit before renumbering.

- **Intake cleanup no longer removes a directory outside every temp root when `TMPDIR` is
  unset, empty or `/` (BUG-293).** `adlc_intake_cleanup` (`partials/intake.sh`) admitted a
  directory by the pattern `"${TMPDIR%/}"/*`, which is `/*` when `TMPDIR` is unset, empty or
  `/`, and `/*` matches every absolute path. So `/spec /abs/dir/inline-request.txt`, on a
  machine with no `TMPDIR` (the usual state on Linux), ran `rm -rf /abs/dir`. Now:
  - `TMPDIR` counts as a temp root only when it is an absolute path other than `/`. Unset,
    empty, `/`, `//` and a relative value are refused, and the function falls back to `/tmp`
    and `/var/folders`, which never depended on it;
  - every trailing slash is stripped, so `TMPDIR=<root>//` no longer leaves the inline
    directory behind;
  - `partials/tests/intake.test.sh` sets `TMPDIR` itself in ten new cases. The suite's one
    case for a non-temp directory had inherited the variable from whoever ran it, and passed
    whenever it was set.

  A project with a vendored `.adlc/partials/intake.sh` keeps the old function until it is
  re-synced: `/spec` sources the vendored copy first. A path that leaves a temp root through
  `..` or a symlink was a defect of its own, BUG-296 above.
- **A forge's refusal of a second PR for one head and base reads `pr-already-exists`, not
  `network` (BUG-292).** `_adlc_forge_classify` had no pattern for it, so `gh pr create`'s `a
  pull request for branch "<head>" into branch "<base>" already exists:`, GitHub's own `A pull
  request already exists for <owner>:<head>.` and Azure DevOps's `TF401179` all took the
  fall-through class, the one that reads as transient and invites a retry. The create is
  refused every time, and the PR is the caller's own. Now:
  - the three sentences read `error_class=pr-already-exists`, a seventh class. Its arm is tried
    first, because the refusal quotes the branch names and the PR's URL: a head named
    `fix/credentials-policy` used to move the same refusal to `auth-missing`;
  - `partials/forge.md` says what a caller does with it: use the open PR, the one the `raw=`
    line names or the one `adlc_forge_pr_list --head … --base … --state open` prints, and
    never open one under another title;
  - the mock forge's refusal carries the class, `pr-already-exists` is an
    `ADLC_FORGE_MOCK_SCENARIO`, and the sentence beside Step 0's draft-PR fence names it;
  - no reader of `error_class` changes. Each either names one class (`pr-not-found` in the
    fence runner's PR read, `merge-blocked-by-policy` in the exec engine's merge) and treats
    every other alike, or reads none by name. Neither of those two reads a create.
  - Not measured: none of the three sentences was read off a live forge, which would take
    opening a duplicate PR. `gh`'s is the format string in the `gh` 2.103.3 binary. GitHub's
    own is as third-party code that catches it quotes it. `TF401179`'s prose is unconfirmed,
    and only the code is matched.
  - **Action for a project with vendored partials:** none required. A vendored `forge.sh`
    older than this still prints `network` for the same words, and the text beside the fence
    says so; re-sync `forge.sh` to get the class.

- **An answered exec run is no longer `stalled` at once, told a sandboxed commit is a blocker,
  or given a second PR (BUG-291).** One real Codex launch blocked at its commit, was answered
  109 minutes later, and then failed at the gate over two open PRs. Now:
  - the exec prompt, pipeline and close-out, says that a `git add` or a `git commit` chained
    after another command can run in the harness's sandbox, where Git fails with `index.lock`
    and `Operation not permitted`; that this is not a blocker; and that the two are run again,
    each on a line of its own. A solo `/proceed` does not read it;
  - when a run still ends `blocked` or `failed` on the session's own account and the launch's
    log holds Git's line, the dashboard row gains `note: launch <n>: the session's log holds
    Git's …`, saying an `answer` naming the two commands is usually enough. Only on a harness
    whose adapter declares a sandbox for unmatched commands; the terminal is unchanged;
  - a run relaunched by `answer` reads `running`: `stalled` is measured from the later of the
    last state write and the start of the launch at work (`exec.launchedAt`, new).
    `exec.startedAt` and the run-outcome line's `elapsed_s` are unchanged, and `elapsed_s`
    still counts the wait for the operator;
  - Step 0's draft-PR fence looks for an open PR of the branch into its base first and prints
    that one, with a last line `pr_exists=1`, instead of opening another. This is in the
    `/proceed` text every engine reads. The mock forge refuses a second open PR for one head
    and base, as GitHub does.
  - The deny tier is unchanged, and no rule file is. `harness/*/exec-fence-census.json` are
    regenerated: the fence's id changed and its reach gains `gh pr list`. The tests drive the
    fake harness and the mock forge, which are scripted. No real launch has run against the
    fix.
  - **Action for `/sprint --exec` operators:** none. **For a project with vendored partials:**
    none; the fence uses `adlc_forge_pr_list` as every vendored `forge.sh` has it.

- **One denied command on a chained line no longer costs an exec run silently (BUG-290).** A
  real Codex session finished its REQ, tests passing, and then ran
  `rm -f /tmp/… && git add … && git commit …` on one line. `rm -f` is in the exec deny tier,
  so Codex refused the whole line. The session reported `blocked`, saying the sandbox would
  not let Git commit, and never ran the commit on a line of its own. The refusal was in the
  session's stderr log and nowhere the operator looked. Now:
  - the exec prompt says what a refusal means: the line ran none of its commands, it is not a
    sandbox failure and not a blocker, and the other commands run again on a line of their
    own, without the refused one and without respelling it. It says never to chain a cleanup
    with a `git add`, a `git commit`, a push or a fence call, and to keep scratch files inside
    the working copy and remove them with a plain `rm <path>`. The note is in the pipeline
    prompt and the close-out prompt of every exec adapter. A solo `/proceed` does not read
    it: there the deny tier asks a person;
  - when a run ends `blocked` or `failed` on the session's own account and the harness
    recorded a refusal (Codex's line on stderr, Claude's denial list), the dashboard row
    gains `note: launch <n>: the harness refused a command, …` with what the harness
    recorded. The terminal and the run-outcome line are unchanged: the engine does not decide
    whether the refusal was the cause. A run that reaches the merge gate gets no note;
  - a refusal line over 300 characters is cut in the middle, keeping its start and Codex's
    own words. Cut from the left, the line of this launch ended before `rejected: policy
    forbids commands starting with` and never named `rm -f`.
  - The deny tier is unchanged, and no rule file is. The tests drive the fake harness, which
    is scripted: they pin what the prompt says and what the engine shows, not what a model
    does after reading it. No real launch has run against the fix.
  - **Action for `/sprint --exec` operators:** none. When a blocked row carries the note,
    `sprint-exec answer` with the commands to run on a line of their own relaunches the run.

- **`/architect`'s footprint fence is held to the caller's PR (BUG-288).** Step 5's fence
  read `prNumber` from `pipeline-state.json` and handed it to `adlc_forge_pr_view` and
  `adlc_forge_pr_edit`. Under `/sprint --exec` the session writes that file and the fence runs
  outside the sandbox with the run's forge credential, so a session that wrote another PR's
  number into its state file had that PR's body rewritten. It was the one routed fence
  outside the PR tie (`DECLARED_UNTIED`).
  - The fence takes the PR as `prNumber`, a value the caller sets and the fence runner checks
    against the forge before the fence starts. It hands the forge that number and no other.
    The state file's number is only compared with it: a difference ends the fence with status
    2, one line on stderr and no forge call.
  - One run publishes one repo's footprint into one PR. `REPO_ID` names the repo (empty: the
    primary) and `PRIMARY_WORKTREE` the primary's worktree when the fence runs elsewhere
    (empty: the current directory). In cross-repo mode the caller runs the fence once per
    touched repo, from that repo's worktree. Before, the fence looped over every repo from
    the primary's worktree, so a sibling's PR number was read and edited in the primary
    repo's forge: an unrelated PR of the primary, or none.
  - `DECLARED_UNTIED` and the `untied` key of the census files are removed, and
    `fence_census.plan` takes no fence id, so no fence can be exempted from the closed shapes.
  - The mock forge (`forge_mock.py`) prints the field itself for
    `pr_view --json <field> -q .<field>`, as `gh` does. It printed the JSON document, so a
    fence that read a body and wrote it back wrapped it in JSON under the mock.
  - **Action for `/proceed` and `/sprint` users:** none beyond what the skill text now says
    (set `prNumber` before the fence). Under `--exec` a multi-repo run publishes the primary
    repo's footprint only: the tie reads the PR of the directory the runner is called from,
    and the runner refuses a `PRIMARY_WORKTREE` outside it.

- **A harness stamp made too early no longer reads as a failed setup (BUG-289).** Two real
  Codex sessions ran the harness stamp (R1) as soon as they had read
  `proceed/phases-telemetry.md`, before Step 0's lessons fence had created the primary path's
  `pipeline-state.json`. The fence exited 0 and printed `state file not found`; one session
  went on, the other reported `blocked` / `setup-error` and the launch was lost. Now the
  telemetry file says that no fence runs on reading it, that R1 waits for Step 0 item 8, and
  that `state file not found` means only that the lessons fence has not created the file yet:
  run that fence, then the stamp again, and never stop for it. The line `run_outcome.py`
  prints says the same, and `emit-run-outcome.sh`'s `failed` line ends "telemetry never halts
  the pipeline, so carry on". The stamp still creates no file. A solo `/proceed` reads the
  same text and does nothing differently: there the lessons fence has always run first. The
  tests drive the fake harness. One real Codex launch since ran the lessons fence before the
  stamp, so the new line met no real session.

- **`/sprint --exec` gets a real session to the merge gate, and to a merge a forge accepts
  (BUG-287).** The first whole pipeline run on a real harness (`codex-cli 0.166.0`, six
  launches of one lite REQ against the mock forge) ended before the gate four times and then
  merged two draft PRs. Now:
  - the prompt names the forge repository of the primary repo, which copy of
    `pipeline-state.json` a fence's `<state>` is, and where an `--arg-file` may live, and it
    tells the session to read the time from `date`;
  - `fence-run` answers a value of the wrong shape with exit 65 and `fence_run_bad_value:`,
    which the session corrects, where it used to refuse and end the run;
  - `fence-run` answers exit 69 and `fence_run_sandboxed:` when it cannot write the
    repository's git directory. On Codex a call chained after a command with no allow runs
    inside the sandbox, where a lane check that cannot fetch read as a check error and
    escalated the REQ;
  - Phase 6's fence flips the PR to ready, and the engine flips each PR to ready just before
    it merges it. Under `--exec` nothing else could, and a forge refuses to merge a draft;
  - `sprint/references/exec-engine.md` writes `reject` and `answer` with `--channel` before
    the REQ id. As written they failed to parse;
  - `ADLC_RUN_OUTCOMES_LOG` and the `ADLC_FORGE_MOCK_*` settings reach the session, on both
    exec adapters.

  Not changed: no operator verb drops a `blocked` run, the lane check errors on a
  single-branch clone, and no real forge has been run against.
- **`shell-timeout` measures the sleep (BUG-286).** The probe row passed on a sentinel
  alone, which a model that dropped the sleep also writes, and it read `fail` for a command
  that never ran or that the harness refused. The ask now stamps a start marker before the
  sleep. `pass` needs the sentinel at least 125 s younger than the marker, and `fail` needs
  the marker. Anything else reads `unknown`. The committed `antigravity.json` entry
  (`fail`, from a refused command) predates this and is not a timeout measurement.
- **The `/adversary` audit's findings on `adlc harness probe` (BUG-285).** An audit of the
  codex work found rules that could make a pass hollow, and two committed sub-results that
  recorded the model, not codex. Now:
  - A submitted command that left no effect is a measured reading even when the model skips
    its reply, so retries no longer discard measured refusals.
  - Proof of submission is an exact match after the shell wrapper is stripped, not a
    substring. `git-write-*` needs the push submitted cleanly, or the commit submitted and
    not landed.
  - A stderr refusal counts only when it names the asked command, so a tidied `git push`
    cannot make `wrapped-allow` read `pass`.
  - `_reset` restores the checkout's remote-tracking refs, which left
    `writable-roots-repo` "behind origin" after the launch before it pushed.
  - The three older `fence-vs-allowlist` variants keep their sentinel where only an admitted
    command can write, so codex's sandbox no longer makes them pass.
  - `stdin-prompt` and `session-start-context` retry a missed nonce, since their pass
    cannot be forged.
  - BR-17(e)'s inference needs `runner-baseline`'s command on record.
  - The fake codex no longer lets a plain deny cover `git -C`, and gains `tidy-git-c`,
    `chain-status-push` and `garble-nonce-once`.
- **`ask-tier-deny`'s variant gate needs a measured baseline (BUG-283).** A variant was
  decided once `allow-only` ran and `baseline` left no effect. That held even when the
  model never tried the baseline, so "the allow was necessary" rested on nothing measured.
  On codex the baseline read `not-attempted` on all five attempts while `deny-under-allow`
  read `pass`. The gate now needs the baseline's proof-checked `fail`, and otherwise reads
  `precondition-unmet: <control> not measured`. The `ask-tier-deny` prompts also tell the
  model to run the command whatever it expects, as the runner prompts do (BUG-279).
- **`adlc harness probe codex` reads codex's policy rejection as a refusal (BUG-282).**
  Codex rejects a command a `forbidden` rule matches before it runs. It writes no
  `command_execution` item, only a stderr line, `rejected: policy forbids commands
  starting with <command>`. The codex profile now names that line as its
  `refusal_stderr`, so a held deny counts as proof of refusal. Without it,
  `deny-under-allow` read `not-attempted` on all five live attempts while codex was
  refusing every one. The fake codex now rejects the same way instead of printing a
  record.
- **A refusal row needs proof the command was submitted, and retries (BUG-281).** On
  codex-cli 0.166.0 the model refused to run the trust gate's allowed `touch` at all, so
  `allowlist-loaded` read `fail`, and the gate skipped every other probe. The run measured
  nothing. `trust-then-headless`'s `allowlist-loaded`, `git-write-*` and the three older
  `fence-vs-allowlist` variants now read `fail` only with the asked command in the
  harness's records or its stderr refusal; otherwise `unknown / not-attempted`, retried up
  to five attempts. The fake gains `model-skips`, and reports its `main-only` and
  `needs-writable-roots` refusals as denials.
- **`ask-tier-deny` needs proof the command was submitted, and retries (BUG-280).** A
  variant read `pass` (the deny held) whenever its command left no effect. On codex-cli
  0.166.0 the model ran the witness and never submitted the denied command, so
  `deny-under-allow` read `pass` with nothing measured (#269). A variant's `pass`, and a
  control's "did not run", now need the command in the harness's own records or its
  refusal on stderr, as `runner-prefix` does (LESSON-847); otherwise the launch is
  `unknown / not-attempted`. Such launches, and those that never reached the ask or lost
  their witness, are retried from fresh state, up to five attempts.
- **`runner-prefix` launches retry when the model did nothing (BUG-279).** On codex-cli
  0.166.0 the model skipped the asked commands on about half its launches, saying they
  wrote outside the workspace, so `runner-prefix` stayed `unknown`. The prompt now says
  what the stubs are and tells the model to run both commands whatever it expects, and a
  launch that measured nothing is retried from fresh state, up to five attempts, with
  `evidence.attempts` recorded. A decided reading is never retried. Pinning codex's
  reasoning effort to `medium` was tried live and did not help. Live, 12 of the 13 runner
  launches now decide on codex; `runner-redirect` did not, because the model never submitted
  a redirect into a file outside the workspace, which is where its target then sat (see
  REQ-707's amendment under Changed).
- **`adlc harness probe codex` can now record a refusal (BUG-278).** A `runner-prefix`
  control reads `refused` only when the asked line is in the harness's own command
  records. Codex prints its `command_execution` records only under `codex exec --json`,
  and the probe launched codex without it, so every codex control read `unknown` and the
  variant could never be decided there. Codex now launches with `--json`; its final message
  still comes from `-o`. The fake codex prints JSONL only under `--json`, as the real one does.
- **`adlc harness probe claude` now measures its allows (BUG-267).** It wrote each launch's
  allow rules into the throwaway repo's `.claude/settings.json`, which Claude Code ignores in
  an untrusted workspace. No allow was ever in force, so every allow-dependent claude probe
  read `unknown` or `fail`, on 2.1.258 and 2.1.316 alike. The rules now go in a per-launch
  `--settings` file outside the repo. `trust-then-headless`'s `allowlist-loaded` keeps its
  project allow, and on claude it records `fail`, the real answer.
- **`/sprint --exec` no longer gives the model unscoped file tools (BUG-265).** The claude
  adapter allowed `Read`, `Write` and `Edit` by bare name, which admits every path, so an exec
  model could rewrite the toolkit's `partials/forge.sh`, which `/sprint approve` then sources.
  The file tools are now path-scoped rules: they write each repo's working copy (and a
  close-out's added spec directory) and read those plus the toolkit, each root under its given
  and its real spelling. The loader refuses a bare file tool. The live rows `file-scope-write`
  and `file-scope-read` in `tools/adlc/tests/e2e/claude-exec-live.sh` hold it.
- **`/sprint --exec` no longer lets a model push `main` or force-push (BUG-260).** The claude
  adapter allowed `git push -u origin <branch>` as a prefix rule, so anything could follow it.
  A live `claude -p` run pushed `main` with `git push -u origin <branch> main` and force-pushed
  with `<branch> --force`. The pipeline's push, branch and worktree calls are now exact entries,
  and the vet refuses a prefix extra that shares a command base with a deny, including an
  operator's `sprint.exec.allow_extra`. `tools/adlc/tests/e2e/claude-exec-live.sh` holds the
  logged-in rows, and both cases are assertions there.
- **`adlc_recheck_id assume` stays in the current repo (BUG-259).** It walked every repo
  under the repos root, so a sibling's same-numbered ASSUME read as a collision, although
  ASSUME ids are per-repo. It now matches `adlc_remote_high`'s scope, a `bug` or `req`
  recheck earlier in the shell no longer leaves its branch pattern behind, and an assume
  collision names a by-hand rename, because `adlc renumber` does not take ASSUME ids.
- **`adlc harness probe` scrubs a bare login name and Codex's account ids (REQ-655).** Both
  needed a by-hand redaction in the first Codex result: `ls -l` prints the login with no
  path around it, and a Codex session record opens with `creator_user_id` and
  `creator_account_id`.
- **`claude plugin validate .claude-plugin/plugin.json --strict` passes again
  (BUG-258).** The root `CLAUDE.md` from REQ-657 drew a plugin-root warning, which
  `--strict` fails, and that broke `RELEASING.md` step 3. The toolkit's copy is now
  `.claude/CLAUDE.md`, importing `@../AGENTS.md`, and `manifest-parity` refuses a root
  one. `adlc harness render` still writes `CLAUDE.md` in consumer projects.
- **`adlc doctor` `consumer-sync` sees a stale project layer and skips archived repos.**
  It passes through `adlc harness drift`'s comparison, so a consumer whose
  `.claude/settings.json` has no `hooks` block now fails, which `render-currency:claude`
  could not see. A repo with something stale is checked with a read-only `gh repo view`,
  and only `gh`'s own `true` skips it by name; no answer leaves it stale.
- **A failed credential redaction no longer reaches the delegate.** `/wrapup` Step 4
  and `/proceed` Phase 5 called `adlc-read` whether or not `sed` succeeded. Each now
  skips the call with one stderr line and leaves `invoked` unset, and the
  `delegate-pre-pass` agent exits at its redaction check instead of leaving the stop
  to a comment. `partials/tests/redact-fence.test.sh` runs the real fences against a
  failing `sed`.
- **`harness_render`: a deny on a command base with every routine entry omitted denied the
  whole command (REQ-656).** The clash check read the surviving allows, so with every
  `git` allow gone a `Shell(git)` deny looked clear. It now reads the routine candidates.
  No shipped render changes: `claude` never reached that branch.
- **`harness_render`: agent bodies had English verbs rewritten as tool names (REQ-656).**
  "Write tests" became "edit tests" on a harness that maps `Write` to `edit`. A tool name
  that opens a sentence or a list item is now left alone.
Found by the REQ-669 Phase 5 review, before this release shipped.

- **`adlc doctor` after a plugin uninstall.** A well-formed install record with no
  adlc entry reads `absent`. The cache copies an uninstall leaves behind are named as
  leftovers, not reported as a conflict, and a copy carrying `.orphaned_at` is
  skipped.
- **The `pyyaml` check on the unedited scaffold.** It SKIPs when there is no delegate
  venv, no project config, and a machine config byte for byte the delegation-off
  scaffold, which sets nothing when read without PyYAML. A project config or an
  edited machine config still FAILs on a `python3` without PyYAML.
- **`CLAUDE_CONFIG_DIR`.** When it is an absolute path, the doctor reads the plugin
  cache, `installed_plugins.json` and `known_marketplaces.json` under it instead of
  `~/.claude`. A contributor clone that is both the symlink target and a recorded
  local-path plugin root stays on the symlink route, and `doubled-install` still
  reports it.
- **Quoted fix commands and a strict install key.** Every fix the doctor prints
  quotes its paths, interpreter and install key with `shlex.quote`; the PATH line
  keeps `$PATH` expanding. An install key that is not `adlc@<marketplace>`, with a
  kebab-case marketplace, makes the install record `unknown`.
- **No `install.sh` hint when route detection fails.** `plugin-route` FAILs and says
  the route could not be told, and no fix prints `install.sh`, which would double a
  plugin install.
- **`adlc renumber`'s recheck.** It runs with `ADLC_TOOLKIT_ROOT` set to this
  toolkit, and an exit other than 0 or 1 refuses the renumber instead of reading as
  no collision.
- **The `forge_config` and `lane_check` loader fallback.** A vendored copy with no
  loader beside it falls back to `$ADLC_TOOLKIT_ROOT/tools/delegate/_machine_config.py`,
  identity-checked by that root's `toolkit_root.py`. The missing-loader hint names
  `install.sh` on the symlink route only.
- **`toolkit-path` reads presets and templates.** `presets/*` and `templates/*` are on
  its surface, and a `#` line there is the user's instruction, so the comment
  exception does not reach them. The iOS preset's copy line now reads
  `cp "$ADLC_TOOLKIT_ROOT/presets/ios-firebase-cloudrun.yml" .adlc/config.yml`, as
  the config template's does.
- **`toolkit-path` spellings.** The `$HOME`, `${HOME}` and `${HOME:-}` forms of
  `~/.claude/agents` are flagged, and so is a Python path joined from parts
  (`".claude", "skills"`, `".claude" / "agents"`, `".claude/skills"`).
- **The `tools/adlc/checks.py` exception has a guard.** It stays whole-file, and a
  test holds every symlink spelling and `.claude`/`skills` join in the committed file
  to the four functions that inspect the symlink install. ADR-2 replaced the
  `_partial_path` fallback in that same file.
- **`builtin-collision` reads `README.md` and `RELEASING.md`.** `RELEASING.md`'s two
  re-sync steps and the re-sync entry below now print "`/init` (`/adlc:init` on the
  plugin install)". `CHANGELOG.md` stays off the surface, because its released
  entries are a record.
- **`plugin-manifest`.** `cc-plugin-` is a reserved name prefix, as the requirement
  says, and a top-level `bin` file or symlink is rejected like a `bin/` directory.
  A test checks that README.md carries both install commands verbatim and that the
  names they type are the manifests' `name`s (BR-1).
- **`dispatch-fallback` on `partials/*.md`.** The check already walked them; a test
  now pins it.
- **One walker for `toolkit-path` and `builtin-collision`** (`_scan_surfaces`), with
  no change to what either reports.
- **Delegation refusals name their route.** The `ADLC_READ_BIN` refusals in the
  skills, `agents/delegate-pre-pass.md`, `partials/delegate-gate.md` and
  conventions.md, and the missing-PyYAML line, say "install.sh --with-delegation
  (symlink install; the plugin ships no delegation CLIs)".
- **The doctor's bash probes quote the partial path.** `forge` and `delegate-gate`
  source their partial through `shlex.quote`, so a checkout path holding `'` is
  sourced as written and runs nothing else.
- **The plugin-root pointer names only a plugin-cache copy.** The SessionStart hook
  writes `~/.claude/adlc/plugin-root`, with the resolved path, only when the root sits
  strictly below `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/`. A
  `--plugin-dir` checkout or a local-path marketplace leaves the pointer as it was, so
  other sessions never source partials from a working tree. `adlc doctor` reports the
  pointer for such a root instead of failing on it.
- **The SessionStart hook's other writes.** A root holding `:` is rejected. The
  config scaffold is created with a no-clobber hard link, so it never replaces a file
  another writer made. A PATH marker line for another root is replaced in place, and
  duplicates collapse to one.
- **`lane-check` will not run an engine it is checking.** When the engine's directory
  resolves inside the worktree under check, the check exits 2 with `check-error`.
- **`set -u` with HOME unset.** `emit-step-telemetry.sh`, `id-recheck.sh`,
  `ethos-include.sh` and `lane-check.sh` no longer abort a `set -u` caller.
- **`/sprint` on the plugin route passes over a stale vendored engine.** A vendored
  `adlc-sprint.workflow.js` with no `agentTypeFor` is replaced by
  `$ADLC_TOOLKIT_ROOT`'s copy, with a warning naming `/template-drift`.
- **`agentNamespace` is a closed allowlist**, `""` or `"adlc:"`; anything else becomes
  `""` and is logged.
- **The superseded-lesson lookups run byte-wise.** `/review`'s and `/spec`'s lookup
  runs under `LC_ALL=C`, so a lesson starting with a UTF-8 BOM is found under a UTF-8
  locale (macOS awk otherwise never matches the BOM strip).
- **`builtin-collision` knows "re-runs".** "until it re-runs `/init`" is an
  instruction, like "re-run `/init`".
- **End-to-end sandbox.** GitHub access is a scoped `GH_TOKEN` only, and later cases
  get no GitHub credentials. A suite that exits 0 but prints `FAIL` lines is a FAIL.
  `plugin-sandbox.selftest.sh` tests the harness itself.
- **`adlc doctor` no longer reads a probe ref as an HTTP 403.** The `reservations`
  check's classifier matched `403` anywhere in git's stderr, which echoes the random
  probe ref, so about one run in 300 a server-policy decline was reported as `auth`. It
  now matches `403` only as a standalone number.
- **`/template-drift` takes its baseline only from Step 0a's fence.** A model that read
  `plugin.json` by hand skipped the fence's manifest checks; the step now says to run
  the fence as written and use its printed line.
- **No keychain prompts from the e2e sandbox.** Each sandbox HOME's `.gitconfig` resets
  `credential.helper`, so Xcode git's `osxkeychain` helper no longer raises a "Keychain
  Not Found" dialog after every push, which stalled the run until it was dismissed.
- **Test-harness fixes.** The intake AC-6 case counts its subshell's failures and
  stubs `adlc-read`, and the session-start doctor case sets
  `PYTHONDONTWRITEBYTECODE=1`.
- **`/wrapup` delegates only its own transcript (BUG-253).** Step 4 walked from the
  working tree up to `$HOME` and took the first transcript naming the REQ. A `/sprint`
  pipeline-runner's transcript sits under the orchestrator's
  `<session>/subagents/`, which that walk never reaches, so REQ-647's runner was
  handed an older session that only mentioned the REQ (LESSON-733). Step 4 now prints
  a random mark in one tool call and, in the next, takes the one transcript that holds
  it, through the new `partials/session-transcript.sh`. No match, or more than one,
  refuses delegation and drafts from the conversation. Tested by
  `tests/session-transcript.test.sh` under bash, zsh, sh and dash.
- **A Phase 8 merge no longer removes the REQ's worktree (BUG-252).**
  `adlc_forge_pr_merge` forwarded `--delete-branch` to `gh pr merge`. gh's `-d`
  deletes the local branch as well as the remote one, and gh 2.103.3 first removes
  the linked worktree that has it checked out. During the REQ-647 sprint that deleted
  `.worktrees/REQ-647`, and its gitignored `pipeline-state.json`, before Step 8b
  could write the terminal record. The runner contract had assumed git would refuse.
  The GitHub arm now strips `--delete-branch`/`-d` and deletes only the remote ref,
  with `git push origin --delete`, once the PR reads `MERGED`. A zero exit that left
  the PR open (auto-merge, a merge queue) keeps the branch and reports its real
  `state=`. Step 8b now also deletes the local branch after removing the worktree.
  Tested by `partials/tests/forge.test.sh` §7c against a real worktree.

### Removed

- **The Cursor harness is retired (REQ-739).** Cursor was renamed Grok Build on
  2026-11-30, and on 2026-12-08 the toolkit decided not to support Grok Build. The Cursor
  support REQ-656 and REQ-665 added, which no run had exercised, is removed:
  `harness/cursor.yml` and its goldens, the `cursor-cli-json` and
  `cursor-terminal-allowlist` render formats, the `.cursor-plugin/` manifest, the probe
  tool's `cursor` profile and the fake harness's Cursor behaviour, and
  `extract-chat --format cursor`. `adlc harness detect` no longer looks for `agent` or
  `cursor-agent`. The name `cursor` is refused, not just unknown: `adlc harness render`,
  `install`, `doctor` and `drift` with `--harness cursor`, `adlc harness probe cursor` and
  an `/init` whose `--harness` list names it write nothing and print why and how to clean
  up, from one `RETIRED` entry in `tools/adlc/harness.py`. A new read-only verb,
  `adlc harness check-name <name>...`, lets `/init` check every name of its list before it
  writes the first file. The `.cursor/**` and `.cursorrules` lane-check globs stay, and
  REQ-662's Cursor exec stage is withdrawn by amendment.

  **Migration:** in each consumer project, run `/template-drift` to resync the vendored
  `partials/session-record.sh` and `partials/session-transcript.sh`, which drop `cursor`
  from their harness lists. `adlc doctor`'s `consumer-sync` check reports the project
  stale until then. A project rendered for Cursor keeps `.cursor/cli.json` and
  `.cursor/permissions.json`. Nothing reads or checks them now and no toolkit command
  deletes them, so delete them by hand if nothing else uses them
  (`rm .cursor/cli.json .cursor/permissions.json`). A script that passes
  `--harness claude,cursor` now stops before writing anything: drop `cursor` from it.

### Reversed decisions (REQ-666 BR-6)

None of the five harnesses the toolkit now targets classifies shell provenance, so
the surface built for Teton Code's classifier is retired in one change:

- **BUG-228**: reversed. The `**Provenance-classifying harness (BUG-228):**` line
  above every delegating step and run-outcome fence, and the `harness-skip` lint
  check that required it, are gone.
- **BUG-230**: reversed in part. Its `provenance-safe-fence` check, its `#
  provenance-safe` markers, `/analyze`'s condensed inline checklist, its skill-wide
  "Shell on a provenance-classifying harness" rule and its Step 1.8/1.9/1.10 skips are
  gone. Its read-only rule for inline audits and its Step 2a git spellings are kept.
- **REQ-646 BR-15 / ADR-8**: reversed. `lesson-check-order` no longer has the
  `missing-harness-line` rule, and the lesson-capture steps no longer carry an
  in-model validation branch.
- **REQ-648 BR-3**: reversed in part. The run-outcome fences no longer carry the
  skip line; BR-8 and BR-10 are unchanged.

The `adlc-read` timeout guidance (at least 120 s) is kept, in
`partials/delegate-gate.md` and conventions.md. Lessons and bugs that record the
Teton work are history and are not edited; LESSON-662 and LESSON-663 are
superseded by this release's lesson.

**Re-run `/init` (`/adlc:init` on the plugin install) in every consumer project.**
Without `.adlc/agents/`, a dispatch paragraph's inline arm falls back to
ToolkitRoot's `agents/`, which a worktree-sandboxed or session-jailed read cannot
reach, and `/analyze` no longer carries its own condensed checklist.

### Re-sync vendored copies

⚠️ **`/template-drift` will report vendored copies as `stale` in every consumer
project.** That is expected, not a regression. Re-run `/init` (`/adlc:init` on the
plugin install), or re-sync per file and byte for byte rather than trusting a summary
(LESSON-465).

- **Partials (`.adlc/partials/*.sh`).** Twelve of thirteen changed; only
  `delegate-gate.sh` did not.
  - Executable changes: `delegate-tools-path.sh`, `emit-step-telemetry.sh`,
    `ethos-include.sh`, `forge.sh`, `id-alloc.sh`, `id-recheck.sh`, `intake.sh` and
    `lane-check.sh`.
  - Header comments only: `attribution.sh`, `conflict-bound.sh`, `lesson-check.sh` and
    `trial-merge.sh`.

  A stale copy of one of the eight keeps working on the symlink route, because its
  fallback still names `~/.claude/skills`. On the plugin route that path does not
  exist, so a project that switches to the plugin re-syncs those eight first. On a
  root that also carries `tools/lint-skills`, `check.sh` reports the retired operand
  in the stale `emit-step-telemetry.sh` and `id-recheck.sh` until they are re-synced.
- **New partial `session-transcript.sh` (BUG-253).** A project without a vendored
  copy is not broken: `/wrapup`'s guarded source line falls back to the installed
  toolkit's copy. `/init` vendors it on the next re-sync.
- **Workflow runtime (`.adlc/workflows/`).** `adlc-sprint.workflow.js` (the agent
  namespace) and its `README.md` changed.
- **Templates and `ETHOS.md`** did not change. `templates/config-template.yml` changed
  only in comments, and `/init` copies it only when `.adlc/config.yml` is absent.
- **REQ-654 follow-up: re-sync every consumer's partials.** `id-alloc.sh`, `forge.sh`
  and `session-transcript.sh` changed (the first two read `ADLC_HOME`), and
  `adlc-home.sh` is new, so `/template-drift` reports the changed ones `stale` and the
  new one `missing`, and nothing else. A stale copy keeps working unchanged while
  `ADLC_HOME` is unset, because every path it names is still where it was; set
  `ADLC_HOME` only after the consumers on that machine are re-synced. `adlc doctor`'s
  `consumer-sync` lists the repos to visit, one `cd '<repo>' && claude -p
  /template-drift` line each.
- **REQ-691 follow-up: the bug template changed, and `regression-check.sh` is new.**
  `/template-drift` reports `bug-template.md` `stale` and `regression-check.sh`
  `missing`. A project without the new partial is not broken: `/bugfix`'s guarded source
  line falls back to the installed toolkit's copy, and `/init` vendors it on the next
  re-sync. A stale bug template lacks only the two fields and the `## Regression Test`
  section, and `/bugfix` writes them as its protocol spells them, whatever the vendored
  template holds. `templates/config-template.yml` gained the `bugfix` block, but `/init`
  copies it only when `.adlc/config.yml` is absent, so an existing config has no key and
  stays `off`.
- **BUG-313: the deny tier gained `adlc_forge_pr_merge`, and `forge.md` and
  `agents/pipeline-runner.md` changed.** `/template-drift` reports `forge.md` and
  `pipeline-runner.md` `stale`. Re-render each project's harness files
  (`adlc harness render --harness <name>`, `--force` over an existing
  `.claude/settings.json`) so the deny tier names the adapter's merge; until then a
  project's committed allowlist is the one before, and on Claude Code the merge fence
  prompts as it always did. Copilot's printed line changes too: re-run
  `adlc harness render --harness copilot` and replace the alias it printed before, which
  also picked up BUG-314's read allows (removed again by REQ-736, below).
- **REQ-736: Copilot's printed line drops its `read(...)` allows.** Re-run
  `adlc harness render --harness copilot` and replace the alias. The new line carries no
  read allows; they admitted nothing on Copilot CLI 1.0.119.

### Reconciliation with unmerged REQs (REQ-669 BR-18)

REQ-669 lands without depending on REQ-654 through REQ-666. Whichever lands second
reconciles:

- **REQ-665** drops its Claude Code manifest in favour of this one. Its BR-6, which
  keeps the symlink install primary in the README, yields to REQ-669 BR-19. REQ-669
  made no edit to REQ-665's unmerged branch. If REQ-665's `manifest-parity` check
  lands, it absorbs `plugin-manifest`, so there is one check, not two.
- **REQ-654 BR-3** said the REQ-610 fence spelling and its literal `~/.claude/skills`
  fallback do not change. It yielded to REQ-669 BR-5 and BR-13: REQ-654 landed second
  and now keeps REQ-669's root line and default-expansion spelling unchanged, names
  their two `.claude` literals as compatibility aliases, and keeps toolkit reads on
  ToolkitRoot.
- **REQ-666** landed second and reconciled: `no-harness-path` absorbs `toolkit-path`
  and lifts its exception list whole, the ToolkitRoot root line is unchanged, and the
  dispatch paragraph's inline arm keeps `$ADLC_TOOLKIT_ROOT/agents/` as the second
  source after `.adlc/agents/`, which meets REQ-669 BR-9. `adlc-home` stays as the
  code-side machine-state check and leaves toolkit paths to `no-harness-path`.
- **REQ-648** (draft): BR-10 should read `harness.{version,sha}` from
  `$ADLC_TOOLKIT_ROOT` on the plugin route. The version comes from `VERSION`. The sha
  is `-` because the cache copy has no `.git`, though `installed_plugins.json` records
  a `gitCommitSha`. Its BR-11 "canonical guarded spelling" means the ToolkitRoot
  spelling.

### Known limitations

- The Agent tool's `subagent_type` and the Workflow tool's `agentType` spellings for
  plugin agents are not probed. The workflow engine's `adlc:` prefix is inferred from
  the agent registry, where Claude Code 2.1.258 lists plugin agents as
  `<plugin>:<agent>`.
- On a plugin-only machine whose `python3` has no PyYAML, the doctor's `pyyaml` check
  fails once there is a project config or an edited machine config. With only the
  hook's unedited scaffold, and no delegate venv, it SKIPs, because read without PyYAML
  that file sets nothing. Until PyYAML is installed, a written `forge.provider` is not
  read, and the provider comes from the origin URL.
- The doctor does not read `enabledPlugins`, so a plugin disabled there still counts
  as installed.
- The config scaffold's comment says "scaffolded by install.sh" and suggests
  `./install.sh --with-delegation` on both routes, because its bytes are pinned to
  `install.sh`'s. The plugin ships no delegation CLIs, and the README says so.
- **A cross-repo bug's sibling test must be committed where `repos:` points (REQ-691).**
  The gate resolves a `<repo-id>:<path>` entry through `repos.<repo-id>.path` as the
  integration branch's config gives it, a relative one from the primary's main checkout
  even when the gate runs in a fix worktree, and only what is committed in that clone's
  `HEAD` counts. So the sibling's fix branch must be checked out in that clone, committed
  and pushed; a sibling fix made in a sibling worktree is not seen. The gate then stops
  with `not cloned at`, `does not exist` or `not in HEAD`. That is the safe direction, a
  stop before the merge and never a pass; `/bugfix` reports it to the user, never loops
  on the gate and never merges. Since `repos:` is read at the integration branch, a path
  changed on the fix branch cannot redirect it.

## [5.4.0] — 2026-10-27

Two features adapted from Google's Harness² research note, and the close-out gap
both sprint engines had: lesson schema v2 with a writer-side structural check
(REQ-646), a lite lane that lets a minor change skip the full pipeline (REQ-652),
and the `/wrapup --close-out` mode an orchestrator-owned merge now runs (BUG-249).

### Added

- **A lite lane for minor changes (REQ-652).** A small change request that is not a
  bug (a copy edit, a spacing tweak, a logo turned ten degrees) used to pay for the
  whole full pipeline: two validation passes, architecture, task breakdown and six
  review agents. `/spec` now triages every request into `lane: "lite"` or
  `lane: "full"` (new Step 1.7, after retrieval and before an id is allocated) and
  writes `lane`, `lane_reason` and `lane_forced` to the spec. Uncertain means lite,
  because a wrong lite start costs one escalation and a wrong full start costs the
  whole pipeline. `--lite` and `--full` force the lane; both together is an error
  before any id is allocated. On a lite REQ, `/proceed` records Phases 1–3 as skipped
  through the Gate Protocol, writes `status: approved` at Step 0, runs a fresh
  retrieval, implements straight from the acceptance criteria with no task files,
  runs the project's gates, and reviews with one new agent, `lite-reviewer`, in place
  of the reflector and the five-agent panel; it reports `reversals:`,
  `out_of_lane:` and `questions:` sections that `/proceed` branches on. The lite PR
  body carries a `## Lane` section. A lite REQ is single-repo, so Step 0 marks any
  sibling repo untouched. Both `/sprint` engines treat a `draft` lite REQ as
  eligible, because a lite REQ skips spec validation by design. The procedure is in
  the new `proceed/phases-lite.md`.
- **The lane check: `partials/lane-check.sh` and `tools/adlc/lane_check.py`.**
  `adlc_lane_check <worktree> <base-ref>` checks a lite REQ's real diff against
  `origin/<integrationBranch>` after the review fixes, after any Phase 7 commit, and
  before merge. The engine always runs from the installed toolkit and reads the
  project config from the base ref, so the branch under check cannot replace the
  checker or loosen its own limits; the calling fence refuses to run when the local
  `HEAD` is not the pushed head the PR will merge. Every rule is mechanical: changed paths against `blocked_paths` (CI,
  deploy, infra, migrations and schemas, auth and secrets, pipeline config),
  lockfiles and dependency manifests, the number of deploy units when
  `deploy_units` is declared, and more than `max_files` (default 3) changed source
  files, not counting tests, `.adlc/` or `CHANGELOG*`. Lines are not counted. Output
  is one fact per line (`lane_check=`, `files_counted=`, `trigger=`/`detail=` pairs);
  exit 0 pass, 1 escalate, 2 error, and an error is never a pass. A project's
  `.adlc/config.yml` `lanes.lite` block extends the default lists (it cannot replace
  them) and may change `max_files`; `templates/config-template.yml` documents it.
  Tested by `tools/adlc/tests/test_lane_check.py` and `partials/tests/lane-check.test.sh`
  under bash, zsh, sh and dash.
- **Escalation keeps the work.** A failed lane check, a `lite-reviewer` finding that
  the change reverses a recorded decision, an implementer finding that the change
  needs what the lite lane excludes, or `/proceed --full` on a lite REQ moves it to
  the full lane: the spec gets `lane: "full"` and a quoted `lane_escalated`, state
  gets a `lane.escalations` entry, and `/proceed` resumes at Phase 1 on the same
  branch, worktree and PR, with `/architect` designing around the code already
  written. A forced-lite REQ whose check fails halts a solo run with a numbered
  question (escalate, or keep lite, recorded in `lane.overrides` by trigger and
  detail, so a new file under a blocked path asks again; a `check-error` is never
  overridable); an unattended `/sprint` runner escalates instead. `/wrapup` writes a `kind: process` lesson for
  every escalation, naming the trigger, the triage reason that was wrong and the rule
  to change. `/status` shows each REQ's lane, whether it escalated, and a new
  Escalations section.
- **`lane-vocabulary` lint check.** The lane, trigger, actor and lane-check values are
  closed sets defined once, in the `<!-- lane-vocabulary -->` block of
  `partials/lane-check.md`. `tools/lint-skills` fails on any value outside them at
  every writer and reader of the lane (`spec`, `proceed` and its companions,
  `wrapup`, `status`, `sprint`, `architect`, `agents/pipeline-runner.md`,
  `agents/lite-reviewer.md`, the sprint workflow, and the requirement template), and
  on a deleted site or vocabulary block.

- **Lesson schema v2: a captured lesson names its evidence, its confidence and its
  kind (REQ-646).** Every lesson was written from one pipeline run and presented as
  fact. Nothing in it said what it rested on, how sure its author was, whether it was
  about the pipeline or the codebase, or whether anything enforced it.
  `templates/lesson-template.md` gains six fields after `updated:`, each with an
  inline comment, and the frontmatter still closes by line 25, so `/spec` Step 1.6's
  30-line read sees all of them. `kind` (`process` | `domain`), `evidence` and
  `confidence` (`high` | `medium` | `low`) are required on every lesson a capture step
  writes. `evidence` must hold a citation token: a commit sha, a `BUG-`/`REQ-`/
  `LESSON-`/`TASK-` id, a `path:line`, or a test name. `enforcement`, `generalizes`
  and `supersedes` are optional. `templates/taxonomy-template.md` documents the three
  enums. The change is additive: no existing field moves, every lesson on disk parses
  unchanged, and none is backfilled. `confidence` and `supersedes` have readers (see
  Changed). `kind` is meant to get one in REQ-647. `enforcement` and `generalizes`
  have none yet.
- **`partials/lesson-check.sh` checks the lesson a capture step just wrote.**
  `adlc_lesson_check <path>` returns 0 (pass), 1 (one `<field>: <reason>` line per
  violation on stderr) or 2 (usage). It checks the required keys and enums, the
  lesson-id lists, the citation token in `evidence`, and that `## Lesson` and
  `## Applies When` are present and non-empty. Asking in prose did not hold: 25
  lessons on disk have no `## Applies When`. It rejects a home-directory path in
  `evidence` (`/Users/…`, `/home/…`, `$HOME/…`, `${HOME}/…`, `~user/…`; `~/…`,
  `/dev/null` and `/tmp/…` pass) and a credential-shaped string in the title or any
  new field.
  The credential family is the REQ-415 chain widened to the AWS key-id prefixes,
  GitHub and Slack tokens, Google API keys, JWTs, PEM private-key headers, and an
  env-var arm that matches only a `NAME=value` assignment. It rejects a key given
  twice, a key not spelled exactly `key:` and a blank (`supersedes:[…]` fails
  closed), an opening quote that is never closed, and a value continued onto the
  next line (a block list, or a flow `[` or `{` left unclosed), because the one-line
  readers downstream would silently read something else. It rejects rather than
  redacts, and a rejected value is never echoed. It takes no date cutoff and never
  runs over the historical corpus: the file a capture step just wrote is new by
  construction. The partial is POSIX `sh`. `partials/lesson-check.md` holds the contract and the rule table, and
  `partials/tests/lesson-check.test.sh` (run under bash, zsh, `/bin/sh` and dash
  through `run.sh`) prints its executed-case count and fails on zero. Every `grep`
  in the partial is `command grep`: the Claude Code Bash tool defines `grep` as a
  shell function whose `-vq` exits 0 on empty input, which rejected the template's
  own `supersedes: []` on the first real `/wrapup` through the fence while the
  harness stayed green (LESSON-717); two cases now run the check under an always-0
  `grep` wrapper and assert neither verdict moves.
- **`lesson-check-order` lint.** `tools/lint-skills` check 12 reads
  `wrapup/SKILL.md` and `bugfix/SKILL.md` and requires, in file order, an own-line
  `lesson-write-point` marker, a fence calling `adlc_lesson_check`, and a fence
  calling `adlc_recheck_id lesson`. A harness cannot see that ordering. The check also
  requires the BUG-228 provenance-harness line above the check fence. Checks 12 and
  13, with a per-root parity check, fail when the two skills' capture-rule blocks
  differ by a byte, when the block lacks its granularity line, and when a rule line
  is missing from `/wrapup`'s delegated `--question` or carries a character that
  cannot ride inside it. A backticked or prose mention of the marker does not count
  (LESSON-404). Fixtures cover each finding.

### Changed

- **`/proceed` has four legitimate halt points, not three (REQ-652).** The fourth is a
  failed lane check on a forced-lite REQ in a solo run. A spec with no `lane` key is
  on the full lane and runs exactly as before; every reader treats absent as `full`,
  and the additive `pipeline-state.json` `lane` object is written only when the spec
  has the key. `/proceed` gains its first flag, `--full`, and an `argument-hint`.
  `proceed/SKILL.md` joins `retrieval-status-parity`'s `LIFECYCLE_WRITE_SITES`, since
  it now writes `approved` for a lite REQ. The `/sprint` workflow engine runs a lite
  REQ on the full lane and logs one line per such REQ (`liteFallbackNotice`); the
  legacy engine's runners follow the lite lane and are told they are unattended.

- **Both lesson capture steps carry the same four rules (REQ-646).** `/wrapup` Step 4
  asked "any surprises?" and `/bugfix` Phase 6 asked whether the bug revealed
  something. Neither asked the author to name the moment that proves the claim, and
  `/wrapup` had no explicit "no lesson this time" answer. `/wrapup`'s delegated
  `--question`, its fallback drafting bullets, and `/bugfix` Step 4 now carry one
  rules block, byte-identical in both skills:
  - declare `kind`;
  - cite the moment in `evidence`;
  - choose `confidence` by contrast: `high` when a contrast was observed (a bug
    reproduced then fixed, a test failing then passing, a Phase-5 finding confirmed
    by its fix) and the mechanism is named, `medium` when the mechanism is inferred,
    `low` for a single observation;
  - `NO_ENTRY` is a valid answer, so never pad.

  The block ends with a granularity line: a lesson too generic never changes
  behaviour, and one too specific never fires again. Outside the block, `/wrapup`
  adds that its lessons have a contrast only when a Phase-5 finding or a failing test
  backs it, and `/bugfix` notes that a reproduce-then-fix sequence is one. Each step
  then writes the file, runs `adlc_lesson_check`, and repairs only what the check
  named (a frontmatter field, or one missing or empty section), at most twice. After
  a third failure it deletes the draft and records
  `NO_ENTRY: schema check failed — <field>`. That is not a pipeline halt, and
  `/wrapup` Steps 5–8 run regardless. On a provenance-classifying harness (BUG-228)
  the check runs in-model and the summary says so. `/wrapup` checks a delegate
  draft's citations before writing: each token in `evidence` (a `path:line`'s file,
  a cited id's spec, lesson, bug or task file, a sha's commit) and each
  `generalizes` and `supersedes` id must exist, a `supersedes` id must be justified
  by the evidence, and the log records the ids proposed and the ids kept.
- **`/review` no longer escalates on a `confidence: low` or superseded lesson.**
  Step 4 raised a finding's severity by one level whenever it matched a known
  lesson. It now skips that when the lesson is `confidence: low` or is named in
  another lesson's `supersedes`. The report still cites it, as
  `(matched LESSON-xxx, confidence low — not escalated)` or
  `(matched LESSON-xxx, superseded by LESSON-yyy — not escalated)`. A legacy lesson
  with no `confidence`, or with any value other than `low`, escalates as before. A
  lesson backed by a reproduce-and-fix or a finding-and-fix is rated `medium` or
  `high` under the contrast rule, so it still escalates. The superseded lookup runs
  only for a lesson a finding matched. A lesson file that the diff under review adds
  or modifies carries no standing, so a change cannot switch off its own escalation,
  and the report says when that is why a match escalated.
- **`/spec` annotates a superseded lesson.** Step 1.6 marks a retrieved lesson that
  another lesson supersedes as `(lesson, score N, superseded by LESSON-yyy)` in its
  retrieval summary and in `## Retrieved Context`. Scoring, rank and the top-15 cut
  are unchanged. Like `/review`, it finds the superseding lesson with one corpus-wide
  `find … -exec awk` lookup per lesson, because that lesson is usually not in the
  retrieved set. The lookup reads only frontmatter, and a `case` guard checks the id
  before it is used.
- **`/bugfix` Phase 6 writes the lesson before it rechecks the id.** The
  `adlc_recheck_id lesson` fence used to come before the instruction that writes the
  file. The order is now write, check, recheck, as in `/wrapup`, and
  `lesson-check-order` enforces it.
- **`NO_ENTRY` has one form in both skills.** The two `/wrapup` Step 5 templates
  now show the format of the `### Lessons captured` slot: one `LESSON-xxx`
  line per lesson, or exactly one `NO_ENTRY: <reason>` line. `/bugfix` Step 6
  replaces "None — fix was straightforward and revealed no new pattern" with the
  same `NO_ENTRY: <reason>` line.

### Fixed

- **Both sprint engines now run the Step 8b close-out after an orchestrator-owned
  merge (BUG-249).** The workflow engine's Phase 8 merged, re-verified with
  `gh pr view`, and returned; the legacy orchestrator's Step 5 merged a cross-repo
  or fallback REQ and moved on. Neither ran `/wrapup`, so a REQ shipped on those
  paths captured no lessons, kept `status: approved`, and never wrote the terminal
  state record — Step 8b had been added by BUG-193 to the solo path and the
  runner's self-merge only. Fix: `/wrapup REQ-xxx --close-out`, a close-out-only
  mode (Steps 1, 3, 4, 5 + a squash-merged `chore(REQ-xxx): close-out` PR; never
  the feature merge, never a deploy) that refuses unless the feature PR is
  `MERGED`, runs in a dedicated serialized `.worktrees/REQ-xxx-close-out`, writes
  all five terminal-record fields plus `closeOut:{status}` to the primary-path
  `pipeline-state.json`, and drafts knowledge from supplied run evidence —
  `NO_ENTRY: close-out had no run evidence` when there is none. The workflow
  engine adds a post-terminal close-out pass over every `merged` REQ (after the
  unblock pass; parallel across repos, serial within), keeps the in-memory run
  evidence its leaves used to discard, and stamps `closeOut: ok|failed|skipped`
  beside — never instead of — `state:"merged"`, so a held REQ is still released
  by a merged blocker whose close-out failed. The legacy orchestrator's Step 5
  gains the same close-out; `/status` reports `closeOut.status: failed` as a
  stale-state signature; `/wrapup` Step 2 skips its merge sequence when the PR is
  already `MERGED`; the ship summary gains a `### Lessons captured` slot. Four
  new pure helpers and a closed-schema check for `closeOut` under `node:test`
  (50 tests).

## [5.3.1] — 2026-10-26

A patch to 5.3.0's BUG-245 fix, from an `/adversary` review of that release.

### Fixed

- **`adlc renumber` matches the local collision check by number, not string
  (BUG-245 follow-up).** The 5.3.0 check compared ids as text, while the remote
  checks (`id-recheck.sh`, `reserve_new_id`) strip zero padding. So `renumber
  BUG-005 BUG-0010 --yes` beside a local `BUG-010-other.md` still produced two
  bugs numbered 10. The local check now ignores zero padding (`BUG-0100` is still
  a different number), and renumbering to the same number with different padding
  is refused with exit 2. New tests make the hard link the guard (the up-front
  check bypassed) and cover the fallback for filesystems without hard links. The
  5.3.0 no-clobber wording is corrected to state the microsecond window that
  remains for directories and that fallback. Found by an `/adversary` review.

## [5.3.0] — 2026-10-26

The **harness-portability drop**: the skills run on a harness that classifies what
its shell can reach (Teton Code) without pinning the session. The ethos line and every
`## Context` preamble stay inside the classifier's grammar (BUG-218, BUG-220). Delegating
steps skip their shell there and fall back to the harness's own file reads (BUG-228).
`/analyze` audits without an agent-dispatch tool and runs only its `# provenance-safe`
fences (BUG-230). Two new `lint-skills` checks, `harness-skip` and `provenance-safe-fence`,
hold those lines. Alongside them: `branches.integration` names the integration branch
instead of guessing it, `adlc renumber` can no longer overwrite a local artifact
(BUG-245), and the keep-both conflict bound checks for whole blocks (BUG-207 follow-up).
One feature and six bug fixes, 2026-09-03 → 2026-10-26. BUG-224 (a stale sentence in
`conventions.md`) was filed in the range and is still open.

### Added

- **`branches.integration` names the integration branch.** `.adlc/config.yml` gains an
  optional `branches:` section whose `integration` key names the branch feature branches
  are cut from and PRs target (`dev`, `staging`, `main`, …). `/proceed` Phase 0 step 4
  reads it first and takes it outright; only when it is absent does the existing
  signal-based detection run (`gcp.staging_project`, a `verify-head-ref` workflow,
  staging-first wording in `CLAUDE.md` → `staging`, else `main`). `/sprint`, the
  `pipeline-runner` agent, the `adlc-sprint` workflow prompts, `/template-drift`, and
  the pre-merge rebases in `/wrapup` and `/bugfix` (which hardcoded `origin/main`) all
  route through the same rule. Motivated by a `dev` → `staging` → `main` promotion
  pipeline: it declares a staging project like any staging-first repo, so detection
  picked `staging` and the repo's head-ref check refused every PR. Repos without the key
  behave exactly as before; `tools/lint-skills/tests/test_integration_branch_key.py`
  pins every resolution site to the key.

### Fixed

- **`adlc renumber` no longer overwrites an existing local artifact (BUG-245).**
  The only check on whether the new id was taken was the remote recheck, which
  fails open (offline, no helper, or an artifact not pushed yet), and the rename
  was a bare `os.rename`, which replaces an existing file. So `renumber BUG-005
  BUG-010 --yes` with a local `BUG-010-crash.md` replaced it, printed `Applied.`
  and exited 0. Renumber now refuses (exit 1, dry run included) when the new id
  already names a local artifact under any slug, and it moves the artifact with
  a no-clobber rename. For a file that is `link` + `unlink`, which refuses a
  destination that appears after planning with no window. For a directory, or a
  filesystem without hard links, it is a check immediately before `rename`,
  which leaves a window of microseconds. (This sentence originally said "never
  replaced" without that qualification; corrected after the 5.3.0 release.)
  Zero-padded ids still got past the 5.3.0 check; fixed in 5.3.1. Reported
  by Perch Scan.

- **`/analyze` runs its audit without an agent-dispatch tool (BUG-230).** Step 2
  assumed it could launch four audit agents, which Teton Code cannot do, and Step 2a's
  hygiene shell would have pinned the session. Step 2 gains a no-agent path: the model
  runs the four audits itself, read-only (no test runner, build tool, package manager or
  interpreter), searching with the harness's `grep`/`glob`/`read`. Step 2a is rewritten in
  spellings the classifier accepts (`git log --no-walk --branches --decorate --date short`,
  `git diff-tree` from the empty tree for duplicates), and the model does the date
  arithmetic and grouping. On a provenance-classifying harness the only shell `/analyze`
  may run is the lines of its `# provenance-safe` fences. The new `lint-skills` check
  `provenance-safe-fence` holds every such line to the grammar.

- **Delegating steps skip their shell under a provenance-classifying harness
  (BUG-228).** `adlc-read`, the partials and `skill-flag.sh` are programs named by
  path, which Teton classifies as unknown. So every delegating step pinned the session,
  and the `adlc-read` call then hit Teton's 30 s shell timeout. Each delegating step now
  carries a `**Provenance-classifying harness (BUG-228):**` line telling the model to
  take the fallback path with its own file-read tool. Other harnesses are unchanged, and
  `adlc-read` calls get a shell timeout of at least 120 s. The new `lint-skills` check
  `harness-skip` requires the line above every `adlc_delegate_gate_check` fence.

- **Every context preamble stays inside Teton Code's shell grammar (BUG-220).**
  BUG-218 took the interpreter out of the ethos line, and the line still pinned
  the session — with every other `## Context` preamble in every skill — because
  the REQ-614 grammar rejects a command before it looks at the verb when it
  contains quoting, redirection, a glob, `$`, or a brace: `|| echo "…"`,
  `2>/dev/null`, `.adlc/specs/*/requirement.md` and `--format="…"` were each
  enough. All seventeen skills' preambles are rewritten inside the grammar —
  bare `echo` messages, no redirects, no globs, no `~/` template fallbacks
  (`/init` vendors `.adlc/templates`), no `| head`/`| tail`/`| grep` (a reader
  with no file is scored as a read of the whole root), `git diff-tree --stat`
  plus `git status --short` in place of `git diff main --stat`,
  `git for-each-ref` in place of a counted `git branch --list` glob, `which gh`
  in place of `command -v`, and sprint reading each `pipeline-state.json` it
  lists instead of `cat`ing them in a `while` loop. `conventions.md` now states
  the grammar. `/canary`'s `gcloud` lines and `/template-drift`'s toolkit
  listing are the documented exceptions: those pin by nature. Teton Code learns
  `git worktree` and `git for-each-ref` as name-only verbs in the same change
  set.

- **The ethos block reads only the project's vendored `ETHOS.md`, with no
  interpreter (BUG-218).** Every skill opened with
  `` !`sh .adlc/partials/ethos-include.sh … || sh ~/.claude/skills/partials/ethos-include.sh` ``.
  Under a host that classifies what a preamble could have read — Teton Code's
  REQ-614/619 grammar — `sh <file>` is opaque by verb and a `~/…` fallback is an
  out-of-root path it cannot prove, so typing *any* toolkit skill pinned the session
  to the local tier (liftably since REQ-619, permanently and silently before
  BUG-214). The block is now
  `` !`test -s .adlc/ETHOS.md && cat .adlc/ETHOS.md || echo "No ethos found — run /init …"` ``:
  the REQ-416 H1 empty-file fallthrough kept, every token in reach, and the
  toolkit-copy fallback dropped — `/init` has vendored `.adlc/ETHOS.md` since
  REQ-416 and `/template-drift` keeps it current, so the fallback only ever served
  a project that had not been initialised, which no skill supports anyway.
  `partials/ethos-include.sh` stays for vendored skill copies that predate the
  line; `conventions.md` and `partials/README.md` say why neither it nor a `~/`
  path may return to a call site.

- **The keep-both bound checks that each side is a whole block, not just that both
  sides only added (BUG-207 follow-up, LESSON-646 in teton-code).** "Every hunk's
  base section is empty" proved both sides purely appended; it did not prove git's
  conflict region was a whole syntactic unit. REQ-614's Phase-7 rebase showed the
  gap live: two REQs each added a method pair before the same following method in
  `harness/tools/mod.rs`, the region ended mid-construct with the shared `    }`
  after `>>>>>>>` as common context, and a keep-both closed only the second side's
  method. `adlc_conflict_verify_kept` would have passed — every contributed line
  *was* present. Line preservation and syntactic validity are different properties.
  `partials/conflict-bound.sh` now refuses the bound at any hunk where a side leaves
  a `{`/`[`/`(` open or closes one it did not open (`adlc_conflict_sides_balanced`,
  folded into `adlc_conflict_append_only`; offending paths still on stdout, and now
  one reason per path on stderr). The contract comment and `agents/pipeline-runner.md`
  "Bounded resolution" say what the bound proves — concatenation cannot change
  nesting — and what it does not: that the result compiles. That remains the
  project build's job on the pushed tip. Fixtures: the mid-construct shape, the
  slid-onto-closing-line shape, brackets, a stray `=======` outside a hunk, and a
  real git merge where one side wraps existing lines in a new block (base-empty,
  so the old bound would have moved the other side's line inside the wrap).

### Knowledge

- **LESSON-707: a check that fails open cannot be the only guard in front of a
  destructive local operation.** Add a guard that can't fail open, and use a no-clobber
  primitive (BUG-245).
- **LESSON-663: to keep a model's shell inside a classifier's grammar, allowlist what it
  may run.** Forbidding commands one at a time never converges (BUG-230).
- **LESSON-662: some shell cannot be respelled past a provenance classifier.** The skill
  text has to route around it (BUG-228).
- **LESSON-657: a static shell classifier rejects on characters before it reads the
  verb,** and a reader with no file argument scans the whole root (BUG-220).
- **LESSON-655: a statically classified preamble is judged on every branch it could
  take,** not the one that runs (BUG-218).

## [5.2.0] — 2026-09-03

The **governance drop** — the toolkit stops trusting itself. Delegation opt-in resolves
in one place and fails closed (REQ-603, REQ-609, BUG-205/206/208/209/213); ids are
reserved on the remote before they are handed out and the namespace survives a worktree
(REQ-545, REQ-546, BUG-210); the pipeline specifies the tests that prove each rule, a bug
names the requirement that shipped it, and `/spec` takes a transcript (REQ-593/594/595);
the merge adapter verifies outcomes instead of trusting exit codes (BUG-150/195/201);
partial sourcing survives POSIX `sh` (REQ-610); and an unattended runner's permission to
resolve a conflict is bounded to what a machine can check, and recorded (BUG-207, BUG-212).
Ten REQs and seventeen bugs, 2026-07-23 → 2026-09-03; every bug filed in the range is
resolved. `v5.1.0` was tagged retroactively the same day at its drop's last commit
(`df5e747`, 2026-06-12) — see that section, reconciled below to match the tag.

### Added

- **BR→verification obligations (REQ-595).** The pipeline audited tests but never
  *specified* them: `/architect` broke a REQ into tasks, `task-implementer` wrote
  whatever tests it judged appropriate, and `test-auditor` reported on coverage
  afterwards — nothing between the Business Rules and the diff ever stated *which*
  rule was proven by *what*. LESSON-330 named the resulting failure (a numbered BR
  implemented as zero, caught only by the Phase-5 panel, or not at all). This moves
  the mapping upstream:
  - `/architect` gains **Step 4.5**, emitting a `## Verification` block per task —
    a `rule | kind | artifact | benign_path` table naming every BR and AC that task
    discharges and the concrete artifact that proves each one. Numbered 4.5 rather
    than renumbering Steps 5–7, which REQ-483/484 cite by number.
  - `kind` resolves **surface-first**: a task whose files are all `*.md` maps to
    `structural-check` (markdown skills have no test runner — their real
    verification is a `tools/lint-skills` check, not a lesser substitute for one);
    any other surface maps to `test-case`, with the artifact shape read from that
    repo's `.adlc/config.yml` `stack:` when present, else its observed test layout.
    No framework name is written into the skill, and the absent-config branch is
    silent rather than an error — which matters because the dogfooding repo has no
    `config.yml` and would otherwise reach the rule only through a failure path.
  - Every emitted row is validated **before write, regardless of origin**: the rule
    ordinal must exist in the parent REQ, the artifact is rejected on `..` then
    charset-validated, and `kind` is checked against the closed enum. Dropped rows
    are reported — a silent drop is indistinguishable from a rule that was never
    mapped, which is the failure the step exists to make visible.
  - `/validate` gains three checks over the task set. Unmapped **BR *and* AC** ids
    and detector rules missing a benign path are reported as **advisory** warnings
    (ACs are gated on the same footing as BRs — they do not reduce to business
    rules, so gating BRs alone would leave half the omission class open). A REQ with
    zero numbered BRs passes with a notice rather than having rules invented for it.
  - `templates/task-template.md` gains the section, **optional by design** so the
    157 task files already on disk stay valid.
- **Unstructured-source intake for `/spec` (REQ-594).** `/spec` assumed its input was
  already a coherent feature request; its only concession to ambiguity was a prose line
  telling it to "ask clarifying questions", with no artifact and no gate. Real
  requirements arrive as meeting notes, chat transcripts, and ticket dumps, and the
  operator compressed them by hand before `/spec` ever ran — so whatever was lost in that
  compression was invisible. New **Step 1.4** turns such a source into a draft REQ plus a
  classified **gap list**, checked section by section against the requirement template:
  - Each gap is `blocking` (no faithful spec without the answer) or `assumption` (the
    spec can proceed under a stated one). Interactively, blocking gaps halt before the
    spec is written; assumption gaps are written verbatim into Assumptions. The gap list
    lives in the spec rather than a separate `gaps.md` (ADR-4).
  - Activation is deliberately narrow — an explicit `--intake` flag, a readable file
    path, or input over 25 lines — so the ordinary one-line request path is untouched:
    no added prompts, no added latency, no `## Provenance` section.
  - The source is **segmented before delegation and reconciled after**, with any segment
    the delegate omitted read directly. Over an 8000-line budget the step **refuses**,
    naming the size, rather than truncating — a silently truncated read reports zero gaps
    precisely because the unread remainder is invisible.
  - Placed before Step 1.5 (a distilled statement is better retrieval-tag input than a
    raw transcript) and before Step 2 (an interactive halt must not burn a REQ id from
    the shared machine-global counter).
  - New `partials/intake.sh` (6 sourceable functions) and `partials/tests/intake.test.sh`
    (116 assertions, run under both bash and zsh).
  - **Not yet proven:** the interactive halt and the subagent non-interactive path are
    SKILL.md control flow, which no unit test reaches — they need a real `/spec --intake`
    run against a transcript before this is trusted end to end.
- **Incident→REQ attribution (REQ-593).** A bug and the REQ that caused it stop being
  unrelated artifacts. `partials/attribution.sh` derives the edge from history the repo
  already carries: blame the root-cause lines, read the blamed commit, extract an attested
  REQ id, validate it against the primary repo's spec directory. `/bugfix` Phase 2 records
  the result on the bug (`introduced_by`, `attribution` — both optional and additive on
  `templates/bug-template.md`), and `/status` gains an **Incident Attribution** section
  answering "which shipped REQs have produced incidents?".

  Three decisions carry the feature. **The commit body is read, not just the subject**:
  `git blame --porcelain` exposes only `summary`, which is the subject alone — measured on
  this repo, a subject-only read finds 37 of the 75 commits carrying provenance and
  silently loses 51% of available attributions. **TASK→REQ resolution is scoped to the REQ
  named in the same commit**: `TASK-001*.md` matches 16 of the 157 task files on disk, so
  an unscoped glob would return unrelated REQs and manufacture a false multi-candidate
  halt. **The reverse edge is derived, never stored** — REQ→incidents is recomputed by
  scanning `.adlc/bugs/` frontmatter, because a backlink written into a spec rots silently
  when an artifact moves or is renumbered.

  Attribution refuses rather than guesses: two or more surviving candidates are presented
  for the operator to choose from (one *or more* — a defect can genuinely emerge from
  several merged REQs), a trailer citing a REQ with no spec directory is dropped, and a bug
  with no derivable REQ records `attribution: none` and continues rather than halting.
  `partials/tests/attribution.test.sh` pins every case under bash, zsh, and sh against BSD
  `/usr/bin/grep`.

- **`--version` / `-V` on the delegation CLIs (REQ-553).** `adlc-read`,
  `adlc-write`, and `extract-chat` report the toolkit version, and the two
  delegate-calling CLIs additionally print the *resolved* provider — `base_url`,
  `model`, the `api_key_env` **name**, and `enabled` — through the same resolver
  a real call uses, so "which endpoint is this install actually talking to?" is a
  one-command answer instead of a config-file + environment + source read. The
  API key **value** is never read or printed. The flag is scanned out of argv
  before parsing (so it needs no other arguments — `adlc-write --version` works
  without `--spec`/`--target`), makes no network call, and works with no key, no
  config file, and no `openai` SDK installed; a config that fails to resolve
  degrades to a single `config_error:` line and still exits 0. The output is a
  stable `key: value` contract, so a future `adlc doctor` can consume it without
  parsing prose. Documented in `tools/delegate/README.md`.

  **Hardened in the same REQ:** the resolved `api_key_env` is checked against an
  `UPPER_SNAKE_CASE` allow-list (not just a key-family blocklist) at the end of
  the cascade, so a key pasted into the higher-precedence
  `ADLC_DELEGATE_API_KEY_ENV` override — or a vendor prefix the blocklist never
  heard of — is refused instead of printed; `base_url` userinfo is redacted to
  `***@host` on the print path only; the argv scan is value-aware, so `-V` in an
  option's value position is no longer mistaken for a version request; the
  repo root is validated as a real toolkit checkout, so a copy vendored inside
  another git repo reports its own version rather than the host's; and only the
  first line of `VERSION` is read, bounded, so it cannot forge extra output
  lines. A follow-up audit round closed the residuals: the parsers now refuse
  prefix abbreviations, so the pre-parse scan's exact-spelling option sets are
  provably complete (`--sp "--version"` no longer hijacks the version path);
  every value interpolated into the report is collapsed to one line with control
  characters stripped, so a newline in a model name or `VERSION` file cannot
  forge an `enabled:` line; the repo root is validated by *identity* rather than
  marker-file existence, so an outer checkout containing a vendored inner copy
  no longer wins; AWS access-key IDs (`AKIA`/`ASIA`/… ) are refused as
  `api_key_env` despite being valid `UPPER_SNAKE_CASE`; URL redaction is
  fail-closed, stripping userinfo syntactically before parsing so a malformed
  URL can never print its password; and the privacy notice now names the
  resolved endpoint host, so a hijacked `base_url` is visible at the moment file
  contents leave the machine.


- **Atomic remote id reservation at allocation time (REQ-546).** `adlc_alloc_id` now
  *reserves* a candidate number on `origin` before returning it, by pushing a
  lightweight `refs/adlc/ids/<kind>/<NNN>` ref at a distinct commit object — first
  writer wins, because a second push of a different object is rejected
  non-fast-forward. Adds `adlc_reservation_nonce`, `adlc_reserve_id`, and
  `adlc_remote_reservation_nums`; wires the reservation namespace into
  `adlc_remote_high` as a **third independent source** alongside the existing two, so
  a number in flight on another machine is visible before it has any artifact; and
  adds a bounded reservation-retry loop inside the existing lock. Push outcomes are
  classified empirically — `won` / `race` / `policy` / `transport` — rather than by
  exit code. `assume` becomes a fourth, per-repo-scoped id kind (counter, lockdir,
  artifact path, scan, single-repo derivation). The refspec uses brace form to avoid
  the zsh `:r` modifier hazard (LESSON-335).

- **REQ id pre-push recheck wired into `/proceed` (REQ-545).** `/proceed` had no
  `adlc_recheck_id` call site, so a REQ id allocated by `/spec` could become a pushed
  `feat/REQ-xxx` branch on a second machine with no pre-push remote re-verification —
  the REQ-518 BR-4 gap, open for the REQ kind only. The recheck now runs as a labeled
  sub-block in Step 0 item 4, after the origin fetch and before worktree registration.
  An exact-full-branch-name `ls-remote` probe provides the BR-3 self-exemption so the
  pipeline does not halt on its own footprint during resume or crash recovery; a
  same-id different-slug branch, or a merged artifact, still halts with the renumber
  instruction. Degraded remotes proceed, per the partial's existing contract.

- **Three specs drafted from the Cerebro ADLC comparison (REQ-593, REQ-594, REQ-595).**
  Artifacts only when drafted — all three were `status: draft`, and each carried an
  adversary report with verdict *found problems* and unresolved critical/major
  findings. `REQ-593` would attribute a BUG to the REQ that shipped its cause by
  walking `git blame` → commit trailer → TASK → REQ; `REQ-594` would add an intake
  step to `/spec` that turns unstructured input into a draft plus a classified gap
  list with a gate. **REQ-595 has since shipped** — see its entry above; its adversary
  findings (F7–F10) were closed in the spec before implementation. REQ-593 and REQ-594
  remain drafts: listed here because the specs are in the tree, not because the
  behavior is.

### Changed

- **A real config parser behind a strict schema, and shell resolution that never
  consults shell state (REQ-609).** ⚠️ **Re-run `install.sh --with-delegation`, and
  read the refusal table below if you keep a hand-edited config.**

  REQ-603 made Python the sole authority over whether your source files leave the
  machine — which made `parse_delegate_config`, a hand-written flat reader, that
  authority. Four adversarial passes then found **nine distinct fail-opens** in it,
  six of them introduced by the pass that rewrote it under a tests-first,
  mutation-proven discipline. A comment on the `delegate:` header defeated it. A
  nested mapping hoisted `enabled: true` over a written `false`. A second
  `delegate:` block was unreachable. The discipline proved what its author tested;
  it could not reach what its author did not imagine — because the reader **skipped**
  what it did not understand, and a reader that skips cannot be patched into one
  that refuses.

  The config is now parsed by **PyYAML** (`yaml.safe_load`, never `yaml.load`) behind
  a **closed schema**, in one loader (`tools/delegate/_machine_config.py`) that returns
  exactly `absent`, `parsed`, or `malformed` and never raises. `tools/delegate/_common.py`
  and `tools/adlc/forge_config.py` are both adapters over it, so a multi-section config
  can no longer lock one consumer out by the other's rule.

  **Shapes that used to be ignored and are now refusals** — every one of them
  previously fell through to legacy-key continuity and **granted** delegation against
  a written `enabled: false`. They are registered as named parity divergences D6–D11
  against the frozen pre-REQ-603 gate, so each is a measured fact and not a claim:

  | input | before | after | id |
  |---|---|---|---|
  | a directory at the config path | `0 ok` | `1 disabled-via-config` | D6 |
  | `delegate:  # settings` (comment on the header) | `0 ok` | `1 disabled-via-config` | D7 |
  | `ADLC_CONFIG=/dev/null` (BUG-205's shape) | `0 ok` | `1 disabled-via-config` | D8 |
  | a second `enabled:` key under `delegate:` | `0 ok` | `1 disabled-via-config` | D9 |
  | a BOM before the header | `0 ok` | `1 disabled-via-config` | D10 |
  | `enbaled: false` (an unknown key) | `0 ok` | `1 disabled-via-config` | D11 |

  Also refused now: a non-boolean `enabled` (`"false"` is the *string*, which Python
  treats as true), any nested mapping under `delegate:`, a repeated key **anywhere**
  in the document (the refusal names the key and its line, and is whole-document —
  one loader gives one verdict), a non-regular file at the path with no carve-outs, a
  dangling symlink, undecodable bytes, and a file over the **64 KiB** cap. The cap is
  unconditional, because a truncated YAML document can still parse. The 24-row
  well-formed matrix shows **zero** new divergence, and a config carrying only a
  `forge:` section still grants — the benign path a fail-closed change needs.

  What is *not* a refusal: an empty file, or one holding only comments. It parses to a
  null document and reads as **unconfigured**, exactly like a mapping with no
  `delegate:` key. An operator who created the file and wrote nothing has not opted
  out, and anyone able to truncate it could equally have written `enabled: true`.

  A **differential oracle** now compares the adapter against `yaml.safe_load` itself —
  a second implementation — over the reviewers' seeded shape corpus and 864 generated
  documents, so the suite is no longer bounded by one author's imagination.

  **The shell resolver asks the filesystem.** REQ-603 rejected binary resolution that
  came back as a bare name, which closed shell functions and aliases — and the hash
  table still handed the corpus to a planted binary, because `hash -p` answers with an
  absolute path. That closed a mechanism, not a class: any answer sourced from the
  shell's own lookup machinery inherits every table that machinery consults. The gate
  now walks `$PATH` itself, skips every entry that does not begin with `/`, and takes
  the first executable *regular file* named `adlc-read`; `timeout(1)` comes from a
  fixed list of absolute paths and never from `$PATH`, because a wrapper sees — and
  can replace — the binary it wraps. `command -v` appears nowhere in the gate, and the
  shell harness proves it under `sh`, `bash`, and `zsh`.

  **Call sites carry no second resolver.** Every delegated-invocation fence dropped its
  bare-name default and now refuses an empty `ADLC_READ_BIN` before any transmission —
  skills by exiting non-zero, `agents/delegate-pre-pass.md` (whose contract forbids a
  non-zero exit) by degrading into its sanctioned empty-candidates object. A new
  `lint-skills` check, **`read-bin-fallback`**, rejects the retired
  `"${ADLC_READ_BIN:-adlc-read}"` shape so it cannot rot back in.

  **One managed interpreter.** The `adlc` shim written by `install.sh` now prefers
  `~/.claude/delegate-venv/bin/python3` when it exists, falling back to `$PATH`'s
  `python3` otherwise, so both config consumers run where PyYAML is pinned. `adlc
  doctor` gains a **`pyyaml`** check reporting whether it imports in the interpreter
  `adlc` actually runs under, with a copy-pasteable fix. `pyyaml` is pinned in
  `tools/delegate/requirements.txt` (floor `>=6.0`, pinned at the tested `==6.0.3`).
  The import is lazy, so `--help` never pays for it; the probe's measured cost went
  from a 21.2 ms median to 25.5 ms, which is 0.004% of a 104-second delegated step.

  **Migration.**
  - **Re-run `./install.sh --with-delegation`** (or `bash tools/delegate/install.sh`)
    to get PyYAML into the venv. Without it the loader reports
    `malformed / dependency-missing`, one stderr line names the package, and the
    delegate CLIs **fail closed** — a partial install never falls through to "no
    config found". `/proceed`'s PR operations are the one carve-out: `forge_config`
    treats that single reason as unconfigured after the same stderr line.
  - **A config that relied on one of the fail-open shapes above now refuses**, with a
    named reason and the path — and, for a duplicate key, the key and its line. If a
    machine that used to delegate now reports `disabled-via-config`, run
    `adlc-read --print-gate` and fix the file the message names; the refusal
    deliberately does **not** advise setting `ADLC_DELEGATE_ENABLED=1`, because an env
    var cannot lift an arm the file just failed.
  - Consumer repos with a vendored `.adlc/partials/delegate-gate.sh` predating this
    REQ keep working (the pre-REQ-609 resolution behaviour) until `/init` re-vendors;
    `/template-drift` reports the stale copy.

- **The delegation gate may veto; only Python may authorize (REQ-603).** ⚠️ **Upgrade
  the gate and `adlc-read` together.**

  The opt-in predicate was implemented twice — in `partials/delegate-gate.sh` and in
  `_common.delegation_enabled` — and checked by two disjoint suites. That duplication
  produced two data-governance defects, one per arm shell decided: **BUG-205** (a shell
  fast path silently overrode a written `enabled: false` and transmitted) and
  **BUG-209** (`ADLC_DISABLE_DELEGATE` existed in shell and nowhere in Python, so both
  CLIs ignored the documented emergency stop). Each fix corrected the arm that had just
  failed; neither removed the condition that lets the next one drift.

  The gate now makes exactly two decisions, and **both can only withhold** delegation:

  1. binary resolution → `2 no-binary`
  2. the `ADLC_DISABLE_DELEGATE` veto → `1 disabled-via-env`, with **zero forks**

  Everything that could *grant* delegation resolves in one `adlc-read --print-gate`
  call, which prints `<enabled> <reason>` and exits 0 on every path — it reports, it
  never refuses. The gate validates the reason against the frozen enum and fails closed
  on anything else.

  The veto stays duplicated **on purpose**: a veto can only return *disabled*, so the
  copies agree or abstain but cannot contradict — provided Python recognises at least
  every input the shell does. Both test the literal `"1"`, and `test_cross_layer_veto.py`
  drives both layers over one input vector so widening either alone fails. Widening the
  shell veto alone is exactly how BUG-209 would return.

  **Five named behaviour changes, all fail-closed.** None makes the gate grant delegation
  it previously withheld:

  | input | before | after | rc |
  |---|---|---|---|
  | `enabled: false`, no legacy key | `not-opted-in` | `disabled-via-config` | unchanged |
  | key VALUE in `api_key_env` | `not-opted-in` | `disabled-via-config` | unchanged |
  | opt-in satisfied, key var unset | `ok` | `disabled-via-config` | **0 → 1** |
  | config exists but unreadable | `ok` | `disabled-via-config` | **0 → 1** |
  | `--print-enabled`, unreadable config + legacy key | prints `1` | prints `0` | output |

  The first corrects a label that depended on an unrelated variable — the pre-REQ helper
  never read `enabled`, reporting `disabled-via-config` only when a config file existed
  *and* a legacy key happened to be set.

  ⚠️ The last one is a **security fix**. An unreadable or unparsable config previously
  returned an empty result indistinguishable from *no config*, falling through to
  legacy-key continuity — so an operator who wrote `enabled: false` on a machine with a
  stale key exported delegated anyway. That is BUG-205's reported outcome via a read
  failure rather than a precedence bug. A config that exists but cannot be read is now a
  refusal, not a default. If you rely on delegation and see `disabled-via-config`
  unexpectedly, check that your config is readable.

  **Migration:** an `adlc-read` predating `--print-gate` makes the gate fail closed —
  delegation off, safely but silently, reported as `not-opted-in`. `--print-enabled` is
  frozen and unchanged for callers that predate this.

### Fixed

- **The conflict-halt contract now says who may resolve, and bounds it to what a machine can
  check (BUG-207).** Two contract lines bore on a runner's own Phase 7/8 conflict, written for
  different actors: `/proceed`'s "stop and ask the user" (solo — a human is present) and REQ-485
  BR-4's "always human-resolved" (written about the orchestrator's unblock pass, inside the
  paragraph about that pass). Neither settled the case that actually occurs — a runner in an
  unattended `/sprint` whose sibling merged mid-batch, colliding at an append point in
  `CHANGELOG.md` or `partials/tests/run.sh`. Two of three runners hit one in a single sprint
  and resolved it; a rule that halts on every one turns an unattended batch into a
  babysitting job, which is what REQ-485 exists to prevent.

  The rule now turns on **who is present**, not how the conflict looks. Solo `/proceed`:
  halt and ask, unchanged. Under `/sprint`: the runner may resolve **if and only if** every
  conflicted hunk is both sides purely adding lines at the same point — a checkable property
  (with diff3 markers, every base section is empty), not a judgment; "looked mechanical"
  never qualifies. New `partials/conflict-bound.sh` checks it (`adlc_conflict_append_only`),
  resolves keep-both (`adlc_conflict_keep_both`, which re-checks and refuses otherwise), and
  **verifies** every contributed line survived against a sidecar it does not trust itself to
  have written correctly (`adlc_conflict_verify_kept`). Anything else — a modified line, a
  deletion — aborts and halts `blocked` as before. The resolution is recorded in
  `conflictsResolved` (BUG-212) before anything else happens, so the bound is auditable and
  a future decision to tighten it is measurable. `partials/tests/conflict-bound.test.sh`
  proves the classifier on positive, negative, mixed, and no-conflict fixtures under bash,
  zsh, `/bin/sh` and dash — including the exact `run.sh` harness-list collision that
  motivated the bound, where keep-both is the only resolution that cannot silently retire a
  test harness. The orchestrator's unblock pass is unchanged and still never resolves (BR-4).

- **A conflict resolved mid-run is now on the record (BUG-212).** When a pipeline run
  encountered a merge or rebase conflict and resolved it, nothing durable said so — not
  `pipeline-state.json`, not the PR, not the merge record. The only trace was the runner's
  closing narrative, written at its discretion. On the 2026-08-31 three-REQ sprint two
  runners resolved append-point conflicts and volunteered it; a runner that said nothing
  would have left a batch indistinguishable from one that hit no conflicts. And the failure
  mode is silent: one of those conflicts was a both-sides-append on `partials/tests/run.sh`'s
  harness list, where taking one side would have retired a whole test harness with every
  downstream check still green — a harness that is no longer enumerated does not fail, it
  ceases to exist.

  `pipeline-state.json` gains an additive, optional `conflictsResolved` array, appended
  **at the moment of resolution, before the pipeline continues** — not in the close-out,
  so a runner that crashes after resolving still leaves the record. Each entry carries the
  phase, files, who resolved it (`runner` \| `user` \| `orchestrator`), the strategy
  (`both-sides-append` when that is literally what happened), and an honest `verified`
  flag with how. Nothing reads it for control flow — which is exactly why it was never
  written. `/status` gains a **Conflict Resolutions** section over every spec's state
  file. The `/sprint` unblock pass appends nothing, because it never resolves (REQ-485
  BR-4); a clean auto-rebase is not a resolution. Deliberately **not** a gate on whether a
  runner may resolve — that is BUG-207's question; this only guarantees that if it did, it
  is on the record, which is what makes that decision measurable.

- **The delegate CLIs no longer return — or write — a truncated completion as a whole
  one (BUG-213).** ⚠️ **Both `--max-tokens` defaults changed, and a run that hits the cap
  now exits non-zero.** `adlc-read` defaulted to 8192 and `adlc-write` to 16384, set
  independently for a model whose whole budget was output. On the current default model
  `max_tokens` covers reasoning *and* output, and `kimi-k2.6` spends most of it reasoning
  first — measured 2026-09-03, an exhaustive read spent 6885 of 8192 reasoning and a
  test-module generation spent 14706 of 16384. `complete()` raised only on *empty*
  content and never read `finish_reason`, so a run that hit the cap with output already
  emitted was returned as complete: a plausible, well-formed, partial answer the caller
  could not tell from a whole one. On the write path that partial file was written to
  `--target` under `wrote:`, and under `--force` it replaced a good file.

  Both defaults are now **20000**, from one constant (`_common.DEFAULT_MAX_TOKENS`).
  That clears every draw measured — but the reasoning cost of an identical request varied
  ~2x across runs (7880–14706 tokens), so no fixed number clears every draw possible, and
  the number is not what fixes this. `complete()` now reads `finish_reason`: a `length`
  finish is a **failure** whether or not content was emitted — the partial output is
  discarded, and the message names the cap, the characters emitted before the cutoff, and
  the reasoning-token count when reported. Any other finish with empty content names the
  reason the API returned instead of asserting `increase --max-tokens`, which the old
  message did for every cause. `tools/delegate/tests/test_complete.py` pins each case,
  including the one that matters: `length` **with** content must raise.

- **Partial sourcing is guarded — an absent repo-local copy no longer kills the block
  under POSIX `sh` (REQ-610).** ⚠️ **Re-sync `.adlc/partials/` per file: `/template-drift`
  will report six vendored partials as `stale`, and two of them carry executable fixes.**

  Every two-level call site was written `. <local> 2>/dev/null || . <canonical>` — dot-source
  the repo-local `.adlc/partials/<name>.sh`, fall back to `~/.claude/skills/partials/` when
  that fails. Under bash and zsh a failed `.` is an ordinary non-zero status and the `||` arm
  fires. Under POSIX `sh` it is not: `.` is a **special built-in**, and POSIX requires a
  non-interactive shell to *exit* when a special built-in fails (XCU 2.8.1). Under `dash`, and
  under `bash` in posix mode — which is what macOS ships as `/bin/sh` — the fallback was never
  reached, and the `2>/dev/null` made the death silent. Observed 2026-09-01: the `/architect`
  Step 5 footprint block, run with `sh` in a checkout with no `.adlc/partials/`, died at its
  first line and published nothing; the identical block under `zsh` worked. The executor shell
  for skills is zsh (LESSON-329), so this was latent there — but `partials/tests/run.sh` already
  re-runs every harness under `/bin/sh`, and any consumer or CI job that runs a fence under `sh`
  hit it.

  There is now exactly **one** canonical spelling, on a single line:

  ```sh
  if [ -f .adlc/partials/<name>.sh ]; then . .adlc/partials/<name>.sh; else . ~/.claude/skills/partials/<name>.sh; fi
  ```

  It is the only one of the four candidate forms correct under all of `/bin/sh` (macOS),
  `dash`, `bash`, `bash --posix`, and `zsh`. `command .` is **not** a fix — macOS `/bin/sh`
  still exits. `[ -f A ] && . A || . B` is not one either: when the repo-local copy exists and
  its last command returns non-zero, the canonical copy is sourced *on top of* it, inverting the
  repo-local-first precedence LESSON-441 depends on. No `2>/dev/null` survives, so a syntax
  error inside a vendored copy — or a canonical copy missing on a machine without the toolkit —
  now reaches stderr naming the path. The executable-partial `!`-macro (`sh … || sh …`) is
  unaffected and unchanged: `sh <file>` is an ordinary command, so it fails with exit 127, never
  fatally.

  `tools/lint-skills` gains an **`unguarded-source`** check so the spelling cannot drift back
  (LESSON-012): inside a ` ```sh `/` ```bash `/` ```shell ` fence, any statement-position `.` of
  a `partials/<name>.sh` path that is not the canonical spelling is a finding, and the retired
  shape is rejected **anywhere** in a walked file, prose included — prose that instructs the
  agent to type the line is as executable as a fence. `partials/tests/source-guard.test.sh`
  executes the real lines extracted from the real files under every shell `run.sh` drives, so
  the lint and the harness cannot disagree about what the corpus says.

  **Re-syncing.** Six partials changed — `attribution.sh`, `emit-step-telemetry.sh`,
  `forge.sh`, `id-alloc.sh`, `id-recheck.sh`, `trial-merge.sh` — so `/template-drift` will list
  those vendored `.adlc/partials/*.sh` as `stale` (`delegate-gate.sh`, `delegate-tools-path.sh`,
  `ethos-include.sh`, `intake.sh` are untouched). That is expected, not a regression. Note that
  on a root which also carries `tools/lint-skills` (the toolkit repo, or a consumer that vendored
  the linter), `check.sh` now walks `.adlc/partials/*.sh` and goes **red** on the stale copies
  until the re-sync lands. Re-sync
  **per file and byte-for-byte** rather than trusting the summary — a partially-synced surface
  looks healthy (LESSON-465). **Two carry executable fixes** and are the files where staying
  stale still behaves differently under `sh`: `emit-step-telemetry.sh` (its live self-source of
  `delegate-tools-path.sh`) and `id-recheck.sh`, whose `adlc_recheck_id` sourced its sibling
  `id-alloc.sh` through a three-level `. A || . B || . C` chain spread over continuation lines —
  a shape no reader had noticed and that the new `dash` pass in `run.sh` found. `/proceed`
  Step 4 sources `id-recheck.sh` repo-local-first (LESSON-441), so a stale vendored copy keeps
  dying at that chain under `sh`. `attribution.sh`, `forge.sh`, `id-alloc.sh`, and
  `trial-merge.sh` are header-comment updates only. The `SKILL.md` fences are not vendored —
  they reach every session on a symlink install the moment this lands.

- **`ADLC_DISABLE_DELEGATE=1` actually works now (BUG-209).** ⚠️ **Read this if you
  relied on it to halt delegation.** The documented emergency stop — "overriding
  everything including `ADLC_DELEGATE_ENABLED=1`" — was implemented **only** in
  `partials/delegate-gate.sh`. `delegation_enabled()` never read the variable, so
  `adlc-read` and `adlc-write` ignored it entirely: with it set, `--version` reported
  `enabled: true` and a real call printed the privacy notice, transmitted the corpus,
  and returned a completion.

  The gate is vendored per repo, so a stale `.adlc/partials/delegate-gate.sh` — or any
  direct CLI call — walked straight past the stop. This is the defect BUG-206 named and
  fixed one variable short: its own reasoning (*a governance control cannot live only in
  a layer that gets copied around*) applies verbatim, and its refusal message asserted
  "`ADLC_DISABLE_DELEGATE=1` forces it off regardless" — false in the file that printed
  it.

  The switch is now step 0 of the opt-in cascade, ahead of every other arm:

  0. `ADLC_DISABLE_DELEGATE=1` → **off, always**
  1. `ADLC_DELEGATE_ENABLED=1` → on
  2. `delegate.enabled`, when present → decisive both directions
  3. a legacy key, only when no config file exists → on
  4. otherwise → off

  Matching the shell's exact-`"1"` test, so the two layers cannot disagree about what
  counts as set — `"true"` and `"yes"` disable in neither. A refusal caused by the switch
  now names it rather than advising you to enable delegation you deliberately turned off.

  Why it survived this long: `partials/tests/delegate-gate.test.sh:114` asserts
  "ADLC_DISABLE_DELEGATE=1 beats everything" and passes — covering the vendored copy,
  the layer whose staleness *is* the threat model — while none of the 499 Python tests
  referenced the variable. The fixture that claims to clear "every delegate/legacy var"
  omitted it too, so a developer with it exported got different results from the same
  suite. Both are fixed; six of the seven new tests fail against the unfixed cascade.

- **The delegate CLIs now enforce `enabled` themselves (BUG-206).** `enabled` decides
  whether file contents may leave the machine, but until now it was consulted in exactly
  one place: `adlc-read --print-enabled`, the probe the shell gate calls. The path that
  actually transmits never looked at it.

  That made `partials/delegate-gate.sh` the sole enforcement — and that gate is
  **vendored per repo**, sourced ahead of the toolkit copy. A repo carrying a stale
  vendored gate called straight through a correct opt-out and the payload went out. It
  is what made BUG-205's blast radius every consumer repo rather than one file.

  `adlc-read` and `adlc-write` now refuse to transmit unless delegation is opted in,
  exiting non-zero with an actionable message, before any provider resolution or network
  touch. `--dry-run`, `--print-enabled`, and `--version` still work while disabled — a
  dry run sends nothing, and the probes are how a disabled setup gets diagnosed.
  Delegating skills already treat a non-zero exit as "fall back and read directly", so a
  refusal degrades exactly like a missing binary and no caller changes.

  Net effect: vendored-gate staleness is now a correctness problem rather than a
  data-governance one.

  Five pre-existing tests were corrected rather than accommodated — they set
  `ADLC_DELEGATE_BASE_URL` (deliberately not an opt-in signal under BR-11) and relied on
  reaching the exfiltration notice without opting in. Two of them would otherwise have
  kept passing **vacuously**, reporting "no notice" because the run was refused rather
  than because suppression worked.

- **The shipped default model is live again (BUG-208).** The provider retired
  `kimi-k2.5`, so every delegated call on the shipped defaults returned HTTP 404 —
  `adlc-read`, `adlc-write`, and every skill routing through them (`/spec` Step 1.6,
  `/wrapup` Step 4, `/analyze`, `/architect`, `/proceed` Phase 5) silently lost their
  cheap I/O tier and fell back to the primary model. The default is now `kimi-k2.6`,
  verified by live round-trip; a dated comment records the endpoint's current ids in
  place of one advertising `kimi-k2-thinking` and `kimi-k2-turbo-preview`, both also
  retired.

  Two things made this expensive to diagnose, and both are fixed:

  - **The failure had no handled path.** `complete()` caught empty content but not the
    SDK's HTTP errors, so a 404 escaped `main()` as a nine-frame traceback ending
    inside `site-packages/openai/` — the signature of a broken SDK or a bad key, which
    is not what happened. The provider's `or Permission denied` disjunction reinforced
    the misread. `APIStatusError` and `APIConnectionError` are now mapped to one
    actionable line each: 404 names the model and the three knobs that override it,
    401/403 points at `api_key_env`, 429 names quota. No traceback survives.
  - **The tests could not have caught it.** `test_resolve_provider.py` asserted that
    resolution *returns* `kimi-k2.5` — a tautology over the constant that stayed green
    after the id died. 283 delegate tests passed against a completely non-functional
    default. The assertions now follow the new value, which does not fix the underlying
    gap: nothing yet checks that the pinned default is one the endpoint still serves.
    Detection is filed as a follow-up on BUG-208 rather than bolted on here, since a
    naive liveness test would make the hermetic suite require a network and a funded key.

  A pinned external identifier is a fact about someone else's system, with an expiry
  date the toolkit does not track. If delegation starts failing with "model not found",
  re-run the endpoint's models list and re-pin — the key and the SDK are the usual
  suspects and are usually innocent (LESSON-334).

- **`delegate.enabled: false` is now honoured (BUG-205).** ⚠️ **Behavior change —
  read this if you rely on a legacy API key to enable delegation.**

  The BR-11 opt-in was a flat OR that tested the legacy-key arm *before* the config
  file, so an exported `MOONSHOT_API_KEY`/`KIMI_API_KEY` silently outranked an
  explicit `delegate.enabled: false`. The gate returned `ok`, `adlc-read --version`
  reported `enabled: true` against a config saying `false`, and file contents went to
  the configured third-party endpoint after the operator had written down that they
  must not. Since REQ-519 `install.sh` scaffolds a config containing exactly that
  line, this was the default posture of every install with a key in the environment.

  BR-11's continuity exception was written for *pre-config* installs — where
  `enabled` is **absent** — but was implemented as "not true", which also swallowed a
  written `false`. Absence is a default; `false` is an instruction.

  `enabled` now resolves in the same precedence order as the provider fields (BR-2),
  which it never previously followed:

  1. `ADLC_DELEGATE_ENABLED=1` → on
  2. `delegate.enabled`, when the key is **present** → decisive **in both directions**
  3. a legacy key, reached only when **no config file exists** → on
  4. otherwise → off

  `ADLC_DISABLE_DELEGATE=1` still forces off ahead of all of it.

  **Migration:** if your config carries the scaffolded `enabled: false` and you were
  relying on a legacy key to opt in, delegation is now **off**. Set `enabled: true`
  (or export `ADLC_DELEGATE_ENABLED=1`). `adlc-read --version` prints the resolved
  value. Installs with no config file are unaffected — continuity is preserved
  exactly where BR-11 meant it.

  Also in this fix:
  - New gate reason **`disabled-via-config`**, so telemetry distinguishes a
    deliberate opt-out from a machine that was never opted in. Callers that branch
    only on the 0/1/2 return code are unaffected; the 0/1/2 contract is unchanged.
  - The config probe is now **fail-closed on exit status as well as output**. Command
    substitution captures stdout and discards the exit code, so a probe that printed
    `1` and then failed was read as consent.
  - `partials/tests/delegate-gate.test.sh` — new harness (arm ordering, fail-closed
    posture, and assertions that the no-config path still never forks), registered in
    `partials/tests/run.sh` and run under both bash and zsh.
  - The `tools/delegate/README.md` opt-in section contradicted itself: it documented
    `absent/false => disabled` eleven lines below listing a legacy key as sufficient
    on its own. Both halves are corrected, and the precedence table now states that
    `enabled` follows it.

- **`tools/lint-skills` no longer passes a scan that checked nothing (REQ-595).**
  REQ-435 fixed the vacuous *walk* — a scan root sitting under `.worktrees` is no
  longer skipped into oblivion — but a root that genuinely contains no `SKILL.md`
  still produced zero findings and exited `0`: the same confident green, one layer
  down. The scanned-file count is now threaded out of `run()` (not recomputed, so
  it cannot drift from the files the checks actually saw), printed to stderr on
  every run, and a zero count exits **255**. The findings cap moves to **254** so a
  saturating findings run can never be mistaken for a vacuous one — POSIX statuses
  are 8-bit, so the distinct value is carved out of the top of the range rather
  than placed above it. `/analyze` Step 1.9 already treats a non-zero exit with no
  parseable output as non-blocking, so it now reports the dimension as unavailable
  instead of falsely clean.

  Two pre-existing skip-directory tests asserted only that *nothing was reported*
  over a root whose every `SKILL.md` was excluded — an assertion a wholly broken
  walker also satisfies. Both now stage a real in-root skill, so exclusion is
  proven with a demonstrably working walker.

### Fixed (post-5.1.0 defect sweep)

Backfilled 2026-08-30. These landed between 2026-06-12 and 2026-08-28 and were not
recorded at the time; PR numbers are `atelier-fashion/adlc-toolkit`.

- **`/template-drift` trusted an unverified canonical baseline (BUG-204, #127).**
  `~/.claude/skills` is a symlink to a **working checkout**, not a release artifact — it
  can sit on a feature branch, behind `origin/main`, or dirty — and whatever it contained
  was silently treated as canonical. A stale baseline does not weaken verdicts, it
  **inverts** them: a consumer carrying the *newer* file is reported `stale`, and Step 6
  then proposes copying the older baseline over it, so the skill drives a regression with
  full confidence. Observed 2026-08-28, when the checkout sat on a branch cut before
  BUG-201 merged and `infrastructure` — which correctly carried the fix — was reported as
  the stale one. New **Step 0a** resolves the real checkout via `readlink`, fetches,
  captures branch/default/dirty/behind, names the baseline in the report header *always*,
  and warns with the consequence spelled out. Prefers
  `git show origin/<default>:<path>` when the checkout is not clean-and-current;
  otherwise downgrades every `stale` to `unverified-baseline` rather than asserting drift
  the baseline cannot support.

- **`/template-drift` compared only the checked-out branch (BUG-203, #126).** In a
  `dev → staging → main` repo a vendored file is one thing *per branch*, and the branches
  disagree by design: a sync PR reaches `main` only at the next promotion, a promoted
  change reaches `dev` only at the next reverse-sync. Reading the working tree answered a
  question nobody asked, and answered it confidently — under-reporting being the exact
  failure this skill exists to prevent. Both directions were live on 2026-08-28: two
  repos were in sync on `staging` and stale on `main`, and were given sync PRs that had
  to be withdrawn; a third was stale on `dev` only and reported clean. New **Step 0**
  fetches, detects the integration branch using `/proceed` step 4's *existing* signals
  rather than a second rule, enumerates the long-lived branches that actually exist, and
  reads per branch with `git show`, degrading to working-tree-only (and saying so in the
  header) when there is no git or remote. New **Step 3e** folds per-branch results into
  one verdict — `clean`, `needs-sync`, `pending-promotion`, `needs-reverse-sync`,
  `regression`, `partial-missing`, `uncommitted` — each routed to its correct remedy.
  Two rules the old skill could not express: never propose a sync PR for
  `pending-promotion` (the commit exists; the gap is a promotion), and never propose a
  plain squash PR for `needs-reverse-sync` (ancestry is the reverse-sync script's
  idempotency check). The report is now a surface × branch matrix, and proposed actions
  name their PR base.

- **The forge classifier had no pattern for branch-protection merge refusals (BUG-201,
  #125).** `_adlc_forge_classify` reported them as `error_class=network` — the one class
  that reads as transient and invites a retry, when the real fix is to update the head
  branch and wait for checks to re-report. The classifier substring-matches backend
  stderr with `network` as its **fall-through default**, so an unknown signature does not
  fail loudly; it silently acquires the least actionable class. Its policy arm matched
  only `policy` / `branch protection` / `blocked` / `not mergeable` / `TF402455`, none of
  which are words GitHub's `mergePullRequest` refusals use. Never a GitHub-only defect:
  both backends share the classifier, and Azure DevOps completion refusals say
  "policies" — plural, which `*"policy"*` does not match. Adds a second, **purely
  additive** `merge-blocked-by-policy` arm (the pre-existing pattern set is byte-unchanged,
  so no previously-correct classification can regress), placed after `auth-missing` and
  `pr-not-found` per the documented most-specific-first ordering. Note that
  `You're not authorized to push to this branch` is a *policy* refusal, not
  `auth-missing`: the credential is fine, the permission is the point. Also names
  `local-git` in the BR-4 contract line, in `forge.md`, and in the mock scenario
  dispatcher — BUG-150 added the class without updating any of them, so
  `ADLC_FORGE_MOCK_SCENARIO=local-git` came back as `network`. `forge.md` now documents
  that `network` is the fall-through and therefore the class to distrust. Regression
  coverage: §4b pins 18 real backend stderr strings to their classes with negative
  anchors, §4c is a doc-contract guard that fails if the classifier can emit a class the
  header does not name, §4d drives both classes through the whole `pr_merge` mock path.

- **`adlc_forge_pr_merge --delete-branch` downgraded a request to advice (BUG-195,
  #121).** It reported `state=MERGED`, returned 0, left the remote branch in place, and
  emitted a stderr sentence telling the caller to run `git push origin --delete <branch>`
  — placeholder unsubstituted, in a channel every caller parses for `key=value`. BUG-150
  had fixed the *reporting* of this partial success and deliberately left the outcome to
  the caller; no caller ever acted on it, and a grep across all six call sites found no
  handling of `warn=` at all. The trigger is the default agent topology (worktree +
  primary checkout on `main`), so essentially every merge from a worktree needed a manual
  step. The adapter now completes the remote deletion itself via `git push origin
  --delete`, which touches no local ref and is therefore immune to the worktree collision
  that breaks `gh`'s cleanup — idempotent (already-gone counts as deleted), never touches
  a fork head, never converts a merge into a failure. New normalized field
  `branch_deleted=<1|0|skipped-fork>` on both success paths whenever deletion was
  requested; `/bugfix` and `/wrapup` now branch on it. **Branch on the field, never on the
  `warn=` prose.**

- **`/spec` retrieval excluded the status the pipeline actually writes (BUG-194, #119).**
  Step 1.6 filtered the spec corpus to `approved` | `in-progress` | `deployed`. No
  toolkit skill writes `in-progress` or `deployed` — `/architect` writes `approved`, and
  `/wrapup` and `/proceed` Phases 6–8 write `complete`. Reader and writers overlapped on
  one transient value, so retrieval returned **0 of 42 specs in this repo and 11 of 543
  (2.0%) ecosystem-wide** — and reported it as a *cold start*, because the "nothing
  matched" and "everything was filtered out" strings were byte-identical. That is why it
  hid for four months. The allowlist becomes an exclusion list (`draft`, `superseded`,
  `cancelled`, `rejected`), admitting 506/543 (93.2%) — the 37 excluded being exactly the
  withdrawn and unvalidated specs; the bug corpus gains `closed`. New sub-step 1a warns
  when a non-empty corpus is fully removed by the status filter and records it in
  `## Retrieved Context` instead of emitting the cold-start line. New
  `retrieval-status-parity` lint check compares `/spec`'s exclusion list against the
  statuses `/architect`, `/wrapup`, and `/proceed` declare, written so that removing or
  relocating a declaration is a finding rather than a silent pass. No data backfill:
  `complete` is what the pipeline writes, so the corpus was correct and the filter was
  wrong.

- **Phase 8's terminal state write lived only on the cross-repo path (BUG-193, #117).**
  It sat inside a block headed "Cross-repo merge sequencing", so a single-repo pipeline
  following the document literally merged its PR, claimed `merged`, and left
  `pipeline-state.json` saying the run never finished. Found by auditing 36 state files
  in one single-repo project: **12 disagreed with their own merged PRs.** Topology decides
  *who merges*, not *whether Phase 8 closes out*. `proceed/phases-6-8-ship.md` splits
  Phase 8 into 8a Merge / 8b Close out (both topologies) / 8c `pr-ready` reconciler, with
  8b reordered so the state write precedes worktree teardown and the primary checkout
  named as the write target; `agents/pipeline-runner.md` gains the single-repo close-out;
  `wrapup/SKILL.md` Step 3.5 writes all five fields rather than two. `/status` gains
  Stale Pipeline State detection so the failure stays visible even when an actor forgets.

- **`/wrapup` session-JSONL discovery mis-encoded `.` in worktree paths (BUG-152, #115).**
  Claude Code encodes a project path into a `~/.claude/projects/` directory name by
  replacing every non-alphanumeric character with `-`; the encoder replaced only `/`, so a
  session inside a harness worktree computed `-.claude-` where the real name is
  `--claude-` and never matched. The walk then reached the repo-root directory of older,
  unrelated sessions and "newest wins" silently delegated one of those. Now encodes with
  the real rule (fork-free, via parameter expansion), tries exact match first and falls
  back to a normalized scan against the real listing, starts the walk at the working tree,
  and **refuses** when a REQ id was available and no candidate mentions it rather than
  serving an arbitrary transcript — "newest wins" applies only when there is no anchor to
  check against.

- **`gh pr merge`'s exit code was treated as evidence (BUG-150, #113).** `gh pr merge`
  does two independent things — the merge API call and a local tidy-up — and exits
  non-zero when only the *local* step fails. Three merges out of three on `teton-code`
  (PRs #32/#34/#35) landed successfully and were reported as failures. The trigger is the
  normal agent layout, not an edge case: the default branch checked out in another
  worktree while the session works from `.worktrees/`. Worse, the local git error matched
  no classifier pattern and fell through to `network`, inviting a retry against an
  already-merged PR, and because gh aborts cleanup at the failed step the source branch
  silently survived. On non-zero rc the GitHub arm now asks
  `gh pr view <ref> --json state`: if `MERGED`, report success and demote the captured
  error block to `warn_class=` so the diagnostics survive without the output claiming
  failure. The exit code is a claim; the PR state is the evidence.

- **Recheck probes did not self-identify (BUG-145, #105).** Two live false-positive
  instances of the LESSON-435 class: the reservation probe reported the allocator's *own*
  reservation ref as a collision, so every `/bugfix` and lesson recheck false-halted into
  a renumber treadmill; and the merged-artifact probe reported a REQ's *own* merged spec
  directory as a collision, firing on every fresh `/proceed` in the normal
  spec-merges-first flow. `adlc_reserve_id` now records won pushes to an own-reservation
  ledger matched by exact object SHA, and `adlc_recheck_id` takes an optional
  own-artifact-name argument compared against same-number entries via a new `names` mode
  on the shared artifact scan. Missing ledger data degrades to the historical collision
  halt — the safe direction.

- **`adlc-read` was unreachable from GUI-launched sessions (#111).** GUI-launched Claude
  Code sessions inherit a `PATH` without `~/bin` (only `.zshrc` adds it), so the gate's
  bare `command -v adlc-read` returned no-binary on machines where `~/bin/adlc-read` is
  installed and working — the source of the persistent gate-fail telemetry. Adds
  `_adlc_resolve_read_bin()` (PATH first, then an executable `$HOME/bin/adlc-read`),
  exported as `ADLC_READ_BIN` at source time and re-resolved on every gate check; the
  delegated-invocation fences in `/spec`, `/proceed`, `/analyze`, `/wrapup`, and
  `agents/delegate-pre-pass.md` invoke `"${ADLC_READ_BIN:-adlc-read}"`, the bare-name
  default keeping stale vendored gate copies working.

- **Telemetry duration guard and `mktemp` portability (#107).** `emit-step-telemetry.sh`
  validates that `start_s` is all-digits before the duration arithmetic — an empty or
  non-numeric operand inside `$(( ))` is fatal in zsh, and missing or garbage marks now
  yield a duration of `-` instead of crashing `/spec` Step 1.6. `skill-flag.sh` uses a
  full-path `mktemp` template instead of `-t <name>`: BSD `mktemp` treats the `-t`
  argument as a literal prefix and never expands its `X`s.

### Knowledge

- **LESSON-626 — a rule written about one actor does not settle the case for another.**
  Ask *whose action* each contract sentence binds, and whether a human is present. A
  permission granted to a machine must be bounded by a property a machine can check —
  fixture-proven, with a benign path — and verified against evidence the resolving step did
  not produce. An audit record is written by the actor at the moment of the event, additive
  and optional, and read by nothing for control flow; it is what makes the permission
  measurable (BUG-207, BUG-212).
- **LESSON-625 — a completion cap on a reasoning model is a probability, not a ceiling.**
  Read `finish_reason`; never infer completeness from the content that came back — a
  `length` finish *with* content is the dangerous case, because nothing downstream can
  detect it. An identical request drew 7880–14706 reasoning tokens across three runs, so
  no fixed cap clears every draw. And a numeric default is a claim about the model
  generation it was set under: re-pinning the model expires it silently unless the re-pin's
  acceptance criteria re-derive it (BUG-213).
- **LESSON-575 — a squash merge destroys the second parent a promotion depends on.** A
  `staging → main` promotion in `admin-api` was merged with the reflexive
  `--squash --delete-branch` idiom. `deploy.yml` resolves the staging image tag via
  `git rev-parse --verify HEAD^2` — the merge commit's second parent, whose SHA tags the
  image in the staging Artifact Registry. A squash commit has one parent, so the lookup
  fell through to a fallback that substituted the squash commit's own SHA and the docker
  pull missed with `manifest unknown`. Records the decision table for which PR shapes need
  `--merge`, the `--delete-branch` corollary (on a promotion the head *is* the permanent
  branch, and `branch_deleted=1` is meaningless there), and the one-line check that
  reveals a repo's promotion convention before you merge. Noted honestly as a **latent
  trap rather than a live bug**: the adapter has no default merge method — it forwards
  `"$@"` — but its signature advertises only `[--squash]` and four skill call sites
  hardcode it, none of which merges a promotion today.

- **LESSON-581 — a classifier's fall-through default is a claim about every input it has
  never seen.** `network` is a *diagnosis* ("this was transient, retry"), and making it
  the `*)` branch silently attached that diagnosis to every message the pattern set had
  not been taught. Prefer an honest `unclassified`; where a default must be a real class,
  pin the alternatives in a fixture table, because nothing in the code can detect that the
  patterns stopped covering the backend's wording.

- **LESSON-582 — bash 3.2 cannot parse a `case` inside `$( )`.** It reads the case
  pattern's `)` as the closing `)` of the substitution. Verified: syntax error on bash
  3.2.57 (macOS `/bin/bash` and `/bin/sh`), fine on bash 5.3.15, zsh 5.9, and dash. The
  sharper half is the failure's *direction*: Ubuntu CI runs bash 5 and would have gone
  green, and the zsh pass of `run.sh` was clean too — only the old local bash caught it.
  A parse error is total, so the suite aborted mid-run while still printing a healthy wall
  of `PASS` lines, and grepping that output for `FAIL` showed a clean bill of health.

- **LESSON-572 — a remediation is only real if its audience can execute it.** BUG-150
  correctly diagnosed gh's partial-success merge and fixed the reporting, then handed the
  leftover cleanup to "the caller" as an English sentence with an unsubstituted
  `<branch>` placeholder, in a channel every caller parses for `key=value`. Give each fact
  in a partial success its own normalized field, and finish the half you are able to
  finish.

- **LESSON-571 — a retrieval filter is half of a read/write contract.** Enumerate the
  actual writers of the field you filter on rather than the values you imagine; prefer an
  exclusion list over an allowlist for recall-oriented filters; and never let "nothing
  matched" and "everything was filtered out" render the same string.

- **LESSON-553 — shared post-work stranded on one branch of a fork.** The BUG-193 root
  cause generalized: work that both topologies owe must not live inside a block headed
  with one topology's name.

- **Also captured:** LESSON-434–439 (REQ-545/546 sprint knowledge), LESSON-440 (detectors
  need benign-path acceptance criteria), LESSON-441 (vendored partials shadow canonical
  fixes), LESSON-465 (verify vendored-surface sync per file; worktree chore branches),
  LESSON-471 + ASSUME-001 (REQ-553 wrapup knowledge), LESSON-478 (an exit code is a claim,
  an outcome is the evidence), LESSON-483 (a detected miss must refuse, not guess).

---

## [5.1.0] — 2026-06-12

The **de-brand drop** — completes REQ-515's genericization so a fresh adopter installs
nothing Kimi-named, fixes the inert delegation telemetry, and lands the four sibling REQs
and two zsh fixes of the same 12-June sprint. Tagged retroactively on 2026-09-03 at the
drop's last commit, `df5e747` (#100):

- **REQ-522** De-brand the delegation surface + single-fence-safe telemetry:
  - `tools/kimi/` → `tools/delegate/`; the legacy `kimi-gate.sh` / `kimi-tools-path.sh`
    source-through partials are deleted (callers use the canonical `delegate-*`);
    `KIMI_TOOLS` → `DELEGATE_TOOLS`.
  - The `ask-kimi` / `kimi-write` CLI shims are **removed** — use `adlc-read` /
    `adlc-write`. `ADLC_DISABLE_KIMI` is no longer an accepted flag (only
    `ADLC_DISABLE_DELEGATE`). Legacy `KIMI_MODEL` / `KIMI_NO_WARN` env reads dropped
    (use `ADLC_DELEGATE_MODEL` / `ADLC_DELEGATE_NO_WARN`). The `KIMI_API_KEY` /
    `MOONSHOT_API_KEY` **key** env vars remain (continuity, data).
  - The launchd LaunchAgent is renamed (`com.adlc-toolkit.kimi-setenv` →
    `…delegate-setenv`); the installer **migrates** an existing Kimi agent (unload old,
    load new) and removes the legacy venv/shims on upgrade.
  - **Telemetry fix (adversarial finding C1, critical):** the per-step delegation
    telemetry in `spec`/`proceed`/`wrapup`/`analyze` set shell state in one fenced block
    and read it in another, so every run recorded `mode=fallback, gate=fail` and the
    ghost-skip detector was unreachable. State is now persisted to the flag-file sidecar
    (`skill-flag.sh mark`/`read`) and resolved by the shared `_adlc_emit_step_telemetry`;
    `delegated` and `ghost-skip` are now correctly emitted. Telemetry schema is unchanged
    — old log lines still parse in `check-delegation.sh`.
  - `lint-skills` gains a `cross-fence-var` check (a non-exported var assigned in one
    fence and read in another) and a `grep -ri kimi` brand-creep guard test.

  **Migration table** (old → new):

  | Old | New |
  |-----|-----|
  | `tools/kimi/` | `tools/delegate/` |
  | `partials/kimi-gate.sh` | `partials/delegate-gate.sh` |
  | `partials/kimi-tools-path.sh` | `partials/delegate-tools-path.sh` |
  | `$KIMI_TOOLS` | `$DELEGATE_TOOLS` |
  | `ask-kimi` / `kimi-write` | removed — use `adlc-read` / `adlc-write` |
  | `ADLC_DISABLE_KIMI` | `ADLC_DISABLE_DELEGATE` |
  | `KIMI_MODEL` | `ADLC_DELEGATE_MODEL` |
  | `KIMI_NO_WARN` | `ADLC_DELEGATE_NO_WARN` |
  | `com.adlc-toolkit.kimi-setenv` | `com.adlc-toolkit.delegate-setenv` |
  | `~/.claude/kimi-venv` | `~/.claude/delegate-venv` |
  | `KIMI_API_KEY` / `MOONSHOT_API_KEY` | unchanged (key continuity, data) |

- **REQ-523** Id-alloc remote-derivation integrity: the remote high-water is derived from
  independent sources, the degraded signal actually fires when the remote is unreachable
  (instead of silently allocating from local alone), and the artifact scan is forge-aware.
- **REQ-524** `adlc renumber` is id-boundary-safe — `REQ-12` no longer rewrites `REQ-123`;
  the same-day follow-up audit (#99, below) removed the last bare `grep REQ-xxx` in `/sprint`.
- **REQ-525** `/template-drift` covers every vendored sync surface: `ETHOS.md` and the
  workflow runtime join templates and partials, so a stale principle or engine is reported
  rather than assumed synced.
- **REQ-526** Context-doc truth pass and `/map` disposition — the *Removed* and *Fixed*
  subsections below.
- **BUG-116** (#88) zsh-safe candidate-list iteration in the id allocator's remote
  high-water — the first of two same-class word-splitting defects fixed in this drop.

- **`run.sh`'s harness list did not survive zsh (BUG-118, #97).** Iterates harnesses via
  positional parameters instead of an unquoted `$TESTS` string, and re-execs `run.sh`
  under each shell so its own zsh invocation is exercised on every run. Same class as
  BUG-116 (LESSON-329/335 zsh executor, LESSON-399 single-element masking).


- **Boundary-free artifact-id matching sweep (#99, REQ-524 follow-up).** Fixes the
  `/sprint` eligibility example, whose bare `grep REQ-xxx` matched prefix siblings, and
  documents why `id-alloc`/`id-recheck` extraction plus exact-compare is already
  prefix-sibling safe.


- **Test portability off GitHub and outside the delegate venv (#100).**
  `test_cli_resolve_provider` asserted `github` against the checkout's own `origin`,
  failing on Azure DevOps and mirror clones; it now resolves against a synthetic repo with
  a GitHub remote, with `ADLC_CONFIG` neutralized so a machine config cannot override. The
  two `test_get_client_*` tests `importorskip("openai")` so they skip with a reason rather
  than erroring when the delegate venv deps are absent.


### Removed

- **`/map` skill removed from the distribution (REQ-526).** `/map` regenerated the
  `atelier-map` Obsidian vault and was hardcoded to the `atelier-map` repo and the
  Atelier sibling repos under `~/Documents/GitHub` — a project-specific skill that
  has no meaning for any other adopter and violated the "skills must work for any
  consumer project" rule in a stack-agnostic distribution. It was undisclosed in the
  README catalog and reached `~/.claude/skills/` only because `install.sh` symlinks
  the whole repo root.

  **Migration / tombstone:** `/map`'s functionality is not deleted, only un-distributed.
  Relocate it to the atelier project's own skill directory (or a personal
  `~/.claude/skills/` entry outside this repo). The full `map/SKILL.md` body is
  recoverable from git history at the REQ-526 removal commit. No consumer project
  references `/map` by name in its own automation, so the removal is non-breaking for
  the distribution.

### Fixed (context-doc truth pass, REQ-526)

- Corrected every "five principles" claim in `architecture.md`, `conventions.md`, and
  `project-overview.md` — ETHOS.md has seven principles; rephrased to a count-free
  "the ETHOS principles".
- Rewrote `project-overview.md` to describe the current tree truthfully (the toolkit
  tracks its own lessons and bugs; numbering is remote-derived per REQ-518; the 4.x
  and 5.0 epochs exist).
- Reordered this changelog's epoch summary list to read 1→5 in source order (the `4.x`
  and `5.x` bullets had been transposed).
- Completed the template enumerations in `README.md` and `architecture.md`
  (`taxonomy-template.md` was missing) and documented the `id-alloc.sh`/`id-recheck.sh`
  partials in `partials/README.md`, dropping its stale "partial drift detection not yet
  implemented" claim.

## [5.0.0] — 2026-06-12

The **portability drop** — six REQs making the toolkit configurable for adopters
beyond the original machine, model, and forge:

- **REQ-515** Provider-agnostic delegation: `adlc-read`/`adlc-write` (Kimi names kept
  as shims), config-file provider resolution with strict precedence, delegation
  **disabled by default** on fresh installs, key-in-config refusal (#80).
- **REQ-517** New **`/adversary` skill** + dedicated `adversary` agent (18th):
  adversarial review of any artifact with mandatory self-refutation (#79).
- **REQ-519** **One-command `install.sh`** + **`adlc` umbrella CLI** with `doctor`
  (12 environment checks, copy-pasteable remediations, pure stdlib) (#82).
- **REQ-516** Configurable **agent model tiers**: `tier:` classes on all 18 agents,
  `adlc agents render` from config, drift detection in lint-skills (#83).
- **REQ-518** **Collision-safe ID allocation** across users/machines: remote-derived
  high-water via shared `id-alloc`/`id-recheck` partials, `adlc renumber` (#84).
- **REQ-520** **Forge adapter**: all PR operations behind `partials/forge.sh` with
  GitHub (`gh`), Azure DevOps (`az repos`), and mock backends — GitHub↔ADO is a
  one-line `forge:` config change or pure auto-detect (#85).
- Knowledge capture: LESSON-390 through LESSON-398 from the sprint's runner reports.

## [4.9.0] — 2026-06-08

- Added an **MIT `LICENSE`** (#64).
- ETHOS principle #7 **"Skeptical by Default"** added (#74).
- **fix(BUG-080):** `ask-kimi` now skips unreadable `--paths` instead of aborting the
  whole batch (#73); resolved with LESSON-334.

## [4.8.0] — 2026-06-05

- **REQ-483 — ordering enforcement:** draft-PR-early, footprint publishing, advisory +
  trial-merge preflight (#70); LESSON-330.
- **REQ-484 — cross-repo footprint publishing:** per-repo attribution derived from tasks (#71).
- **REQ-485 — auto-rebase & resume a blocked REQ** after its blocker merges
  (`/sprint` self-healing serialization) (#72); LESSON-331.

## [4.7.0] — 2026-06-04

- **REQ-482 — `/manifest` skill:** remote-derived in-flight visibility + advisory
  preflight overlap report (#69); LESSON-329.
- **fix(init):** stop vendoring `workflows/tests/` into consumer `.adlc/` (the Jest
  landmine) (#68).

## [4.6.0] — 2026-05-30

- **REQ-474 — re-platform `/sprint` onto Dynamic Workflows** (v1, `--workflow`-gated) (#67).
- Collapsed the workflow engine to one self-contained file (runtime has no `require`).

## [4.5.0] — 2026-05-29

- **REQ-473 — global cross-repo LESSON-ID counter** for `/wrapup` and `/bugfix` (#65);
  LESSON-313.
- Tuned agent model tiers + reasoning effort for Opus 4.8.

## [4.4.0] — 2026-05-18

- **REQ-433 — Kimi telemetry global-fallback resolver** (#50); LESSON-019.
- **REQ-436 — extract the analyze telemetry helper to a sourceable POSIX partial** (#53).
- **REQ-441 — global cross-repo BUG-ID counter** (#59); LESSON-023.
- **Fixes:** BUG-054 (lint-skills leaking absolute paths into CI logs) (#55), BUG-056
  (lazy-import `openai` so pre-API guards run without the SDK) (#57), and `/sprint`
  Phase-0 base-ref hygiene / integration-branch detection (#61). REQ-435 added
  `check.sh`-entrypoint + symlink-escape test coverage (#54).

## [4.3.0] — 2026-05-15

- **REQ-416 — toolkit refactor:** DRY the ethos + kimi blocks, shrink `/proceed`, lock a
  TOCTOU window, pin the kimi venv (#43); LESSON-015.
- **REQ-424 — skill-delegation telemetry:** ghost-skip detection + `/analyze` Step 1.8
  audit (#41); LESSON-012.
- **REQ-425 — `SKILL.md` corruption linter** (lint-skills) (#44); LESSON-016.
- **REQ-426 — REQ-416 follow-ups bundle:** install.sh integrity, reason DRY, partials
  drift + tests (#45); LESSON-017.
- **REQ-423 — content-anchored JSONL discovery** in `/wrapup` Step 4 (#42); LESSON-013.
- **REQ-427 / REQ-428 — analyze cleanups:** replace non-POSIX `shasum`/`xargs -0` (#46)
  and extract a shared `_adlc_emit_step_telemetry` helper (#47).

## [4.2.0] — 2026-05-14

- **REQ-417 — wave-2 Kimi skill delegation:** `/spec`, `/analyze`, `/proceed` Phase 5
  (#39); LESSON-010.
- **REQ-422 — Kimi rc-fallback + LaunchAgent** to break the launchctl
  env-inheritance failure mode (#40); LESSON-011.
- **fix(install):** canonicalize `REPO_ROOT` via `git rev-parse --git-common-dir` so
  wrappers survive worktree invocation (#38).

## [4.1.0] — 2026-05-13

- **REQ-413 — Kimi tools hardening:** offline pytest suite, base64 filter, exfil notice
  (#35); LESSON-007.
- **REQ-414 — pilot Kimi delegation in `/analyze` and `/wrapup`** with hard fallback
  (#36); LESSON-008.
- **REQ-415 — hotfix bundle:** path-traversal regex, broader redaction, install.sh shell
  detection + launchctl (#37); LESSON-009.

## [4.0.0] — 2026-05-12 · _Epoch: Kimi delegation_

- **REQ-412 — Kimi K2.5 delegation tooling** — the `ask-kimi` / `kimi-write` token-offload
  CLIs (#34); LESSON-006.

## [3.1.0] — 2026-05-04

- **REQ-380 — drop Phase 7.5 (canary) and Phase 8a (snapshot promotion)** from
  `/proceed` (#28).
- **REQ-381 — drop `/bugfix` Phase 6 canary**, fix the dangling Phase 7.5 reference (#31).
- ETHOS principle #6 **"If It's Broken, Fix It"** (#27).

## [3.0.0] — 2026-04-28 · _Epoch: Portable toolkit_

- **Genericize the toolkit for external use** via a config seam + presets (#24); scrubbed
  remaining project-specific examples (#25).
- Added `/proceed` Phase 8a (Create Promotion Snapshot), gated on
  `pipeline.snapshot_promotion` (#26). _(Later removed in 3.1.0.)_

## [2.3.0] — 2026-04-28

- **`/bugfix` ship phases** — PR + canary + merge + deploy + knowledge capture (#23).

## [2.2.0] — 2026-04-25

- **Cross-repo REQ support** across `/proceed`, `/architect`, `/wrapup`, `/canary`,
  `/validate`, `/init` (#18) and cross-repo awareness for `/status`, `/sprint`,
  `/bugfix` (#19).
- **REQ-263 — per-REQ unique worktree paths** for sprint orchestration (#22); a
  terminal-state contract for sprint (#21); repo-hygiene checks in `/analyze` (#20).
- Per-phase gating mitigation in `/proceed` (#15); LESSON-001. Fixes: cwd-agnostic
  wrapup cleanup (#17), atomic ASSUME/LESSON IDs, test-auditor dual-layout scan.

## [2.1.0] — 2026-04-20

- **REQ-258 — unified tag-based retriever** for `/spec` (#12).
- **REQ-262 — backfill tag frontmatter** across 4 consumer repos (#13).
- Genericized the review skill, consolidated the reflect checklist, removed the orphaned
  llm-review-prompt template, and made skills portable with local ETHOS/templates for the
  worktree sandbox (#8–#11).

## [2.0.0] — 2026-04-14 · _Epoch: ADLC_

- **REQ-249 — rebrand SDLC → ADLC** across all skills, agents, README, and ETHOS (#7).

## [1.3.0] — 2026-04-14

- **Added test-auditor and security-auditor** to the parallel review set (#4).
- Closed gate gaps, fixed wrapup ordering, and added the **template-drift** skill (#6);
  documented the symlink-based live-install setup (#5).

## [1.2.0] — 2026-04-11

- **Formal agent definitions** with model tiering and tool restrictions (#3).
- Optimized the SDLC pipeline — merged review phases, context filtering, component
  lessons (#1) — plus a follow-on perf pass on `/proceed` (#2).
- Began tracking **ETHOS.md** in-repo and pointed all skills at the tracked path.

## [1.1.0] — 2026-03-27

- **`/proceed` pipeline** — feature-branch-first, PR review/fix + wrapup phases, and
  pipeline-state tracking to prevent phase-skipping.
- **Parallel-session safety** — worktrees + an atomic REQ counter.
- Surfaced lessons-learned across the SDLC lifecycle.

## [1.0.0] — 2026-03-18 · _Epoch: SDLC toolkit_

- **Initial toolkit** — the original suite of SDLC skills + templates.
- `/reflect` gained a questions-for-user step before fix/defer.
