# REQ-741 Architecture — /innovate: competing teams, a gate written first, and an operator pick

## Approach

The bake-off follows the pattern REQ-722, REQ-723 and REQ-740 set: **models build and
judge, and stdlib Python decides what their output may do.** Everything in the spec with a
right answer is code that tests reach with fixtures:

- which REQs may start a bake-off, and which callers may start one;
- whether a brief is complete;
- whether the gate is a gate (nothing passes, nothing fails to load);
- whether an entry survives (diff, counts, baseline, rerun, benchmarks);
- whether a scorecard citation checks out, and each entry's total;
- what state records, so a resume rebuilds nothing finished;
- whether a REQ is held, for `/proceed`, `/sprint` and `/status`.

The models do four things: draft the brief, write the gate suite (`tester`), build the
entries (one `pipeline-runner` per team, in its new Team mode), and judge (the `adversary`
with its diff lens, then the `comparator`). Each reply is a file the session writes with its
file tool and a Python verb validates.

`/innovate REQ-xxx` runs, in BR-2's order:

1. **Refusals.** `innovate.py preflight` (BR-1, BR-7, BR-22) and, once a brief exists,
   `innovate.py brief` (BR-4, BR-5, BR-8). No worktree, branch or PR exists before both
   pass; the only write before Phase 0 is the `drafting` record of the `brief` halt.
2. **Brief.** Missing or incomplete: the session drafts it (the roster sized by
   `innovate.teams`), halts `brief` for the operator, and checks it again.
3. **Phase 0** as `/proceed` Step 0 runs it, with `--full` on a lite spec (BR-9).
   `innovate.py start` sets the mark first (BR-3).
4. **Brief committed** on the REQ branch, then **Phase 1** as `/proceed` runs it,
   REQ-740's attack included. `innovate.py phase1-done` checks that Phase 1 really ran
   on the full lane and records the fingerprint.
5. **Cost.** `innovate.py cost` prints the estimate, halt `cost`, `go` or `stop`.
6. **Gate.** `innovate.py prepare-gate` cuts the gate branch and worktree from the REQ
   head. The `tester` writes tests, stubs, benchmark harnesses and `gate-manifest.json`,
   and commits. `innovate_gate.py gate-check` runs the suite on the gate commit. Three
   refusals in a round halt `gate-refused`.
7. **Teams.** `innovate.py prepare-teams` cuts each entry from the gate commit and seeds
   its state (BR-12). `team-prompt` renders each prompt, and `check-prompts` proves
   isolation. The teams run in parallel through `workflows/adlc-innovate.workflow.js`, or
   one Agent-tool dispatch each. `team-done` records each outcome.
8. **Mechanical gate.** `innovate_gate.py entry-check` runs once per finished entry.
9. **Attack.** One adversary diff-lens dispatch per surviving entry. `innovate.py attack`
   records each reply.
10. **Compare.** One comparator dispatch over every survivor. `innovate.py scorecard`
    checks citations, adjusts ranks and computes totals.
11. **Pick.** Halt `pick`, then `innovate.py pick`.
12. **Ship** (`innovate.py ship`: fast-forward, Phases 2 to 4 recorded) **or stop**
    (`innovate.py stop`). Either way: the footprint (ship only), `innovate.py report`
    committed on the REQ branch, every branch pushed, and `innovate.py cleanup`. On a ship,
    `innovate.py finish` clears the mark and the session continues at `/proceed` Phase 5.

## Components

### `tools/delegate/innovate.py` (new, stdlib only)

It owns the `innovate` record and every git operation on branches and worktrees. It loads
`run_outcome.py` (state I/O), `spec_attack.py` (reply shape, cut and redaction) and
`_machine_config.py` (strict YAML) by path, with the `_sibling` loader, and is the seventh
by-path loader. Its git reads and writes go through one helper that runs `git` with an argv
list, no shell, and `-C <path>`.

**Vocabularies** (closed tuples):

- `STATUSES = ("drafting", "in-progress", "stopped", "released", "shipped")`. The **mark**
  is `in-progress` or `stopped` (`MARK_STATUSES`).
- `STAGES = ("brief", "setup", "phase1", "cost", "gate", "teams", "mechanical", "attack",
  "compare", "pick", "ship", "report", "done")`.
- `HALT_KEYS = ("brief", "cost", "phase1-questions", "gate-refused", "unfinished-teams",
  "req-branch-moved", "pick")`, each with a closed answer grammar (below).
- `ENTRY_STATES = ("building", "eliminated", "surviving", "winner", "runner-up")`.
- `ELIMINATION_REASONS = ("build-failed", "acceptance-failed", "existing-tests-failed",
  "benchmark-failed", "gate-files-changed", "no-output")`.
- `PICK_MATCHES = ("matched", "overridden", "no-recommendation")`.
- `ROSTER`: `minimal`, `ideal` and `invert`, with the spec's directives (BR-8).
- `STANCE_RE = ^[a-z][a-z0-9-]{1,30}$`, `RESERVED_STANCES = ("gate",)`.
- `REQ_RE = ^REQ-[0-9]{3,6}$`.

**Names** (pure, from the REQ id, the slug of its `feat/` branch, the run number and the
stance): branch `innovate/<REQ>-<slug>/r<n>/gate` and `innovate/<REQ>-<slug>/r<n>/<stance>`,
worktree `<repo>/.worktrees/<REQ>-r<n>-gate` and `<repo>/.worktrees/<REQ>-r<n>-<stance>`.
None starts with `feat/` (BR-20, AC-32).

**Subcommands built in TASK-367** (exit codes as `spec_attack.py`: 0 ok, 1 refusal or check
failure with one reason per line, 2 usage or out of order, 3 invalid reply):

- `preflight --req R --repo P [--caller interactive|subagent|workflow-leaf] [--workflow
  yes|no] [--agent yes|no]` refuses, with every reason, on:
  - an id that fails `REQ_RE`, checked before any path is built;
  - a cross-repo config (`repos:` with more than one entry, read through
    `_machine_config.load_machine_config`);
  - spec status `complete`;
  - a REQ in flight (ADR-11);
  - phases past 1 in either state copy (any `completedPhases` entry above 1, or
    `currentPhase` above 2);
  - an `architecture.md` or `tasks/` in the spec directory.

  The phase, `architecture.md` and `tasks/` refusals are lifted when the mark is
  present (`in-progress` is a resume, `stopped` a new run). It also refuses a
  non-interactive caller (ADR-13) and a harness with neither dispatch route (BR-22). It
  prints `mode: workflow|agent` and `run: fresh|resume|new-run`.
- `brief --spec S [--config C]` parses `## Innovation Brief` (format below) and refuses,
  naming each missing or bad field:
  - no fixed interface, or one that reads `none` (BR-5, with the BR-5 reason);
  - no open axis;
  - a criterion with a non-positive or non-integer weight, or no `measure`;
  - a benchmark with a bad direction;
  - stances outside 2 to 4, a duplicate or reserved name, or a name failing `STANCE_RE`.
- `roster [--config C]` prints the stance count and names a drafted brief gets:
  `innovate.teams` (default 3; outside 2 to 4, or not an integer, refused, never
  clamped), the roster in order, then `draft-<k>` placeholders the session replaces.
- `begin`, `halt --key K --question Q`, `answer --key K --value V`, `resume`: the halt
  record (BR-23). `answer` exits 2 unless `pending == K`, and validates `V` against K's
  grammar. `resume` prints the stage and the pending halt with its question.
- `start --phase-state W`: Phase 0 begins. It sets `in-progress`, assigns the run number
  (`r1` first, one more after a stop or a release, never reset), records the slug, and
  archives a previous run's entries into `history`.
- `phase1-plan` prints `reuse` or `rerun` by the fingerprint (ADR-3). `rewind --reason
  spec-changed|brief-changed` performs the rewind.
- `phase1-done --phase-state W --worktree T --spec S` refuses unless:
  - `completedPhases` is `[0, 1]` and `currentPhase` is 2;
  - no `phaseHistory` entry carries `skipped`;
  - `specAttack` is `ran` at stage `done`, or a `disabled-by-config` skip, and never
    `lite-lane` (BR-9).

  It then records `phase1: {specSha, stancesSha, head, at}`.
- `cost` prints the estimate in agent runs. Each team is one agent, because a team runs
  its phases inline. Range: `teams + tester (1..3 per round) + attacks (0..teams) + 1
  comparator`.
- `prepare-gate [--recut]` creates the gate branch and worktree from the REQ branch head,
  and records `gate.{branch, worktree, base}`. `--recut` (after a rewind) removes the
  unpushed gate worktree and branch first and starts a new attempt round.
- `prepare-teams` refuses unless `gate.commit` is recorded (gate built, AC-22). It creates
  each entry's branch and worktree from `gate.commit`, writes each team's state file
  (ADR-4), and sets every entry `building`. It is idempotent: an existing entry worktree on
  the right branch is kept.
- `team-prompt --stance S` prints the one prompt for that team (ADR-9). `check-prompts`
  exits 1 if any team's prompt contains another team's worktree path or branch (AC-12).
- `teams-todo` prints the stances with no `finishedAt` (AC-13).
- `team-done --stance S --outcome built|halted|error|abandoned [--reason R]` reads the
  entry's head with git:
  - `halted` → eliminated `build-failed`, with the reason kept;
  - `error`, `abandoned`, or no commit past `gate.commit` → `no-output`;
  - `built` → `finishedAt` and `head`, still `building`.
- `guard` exits 1, printing the reason and the ways forward, when the mark is present.
- `stop --reason no-survivors|no-pick|operator` sets `stopped` (BR-15). `release` sets
  `released` (BR-15). The state's phase keys are untouched.
- `status` prints one `/status` row: the REQ, `r<n>`, the stage, and each stance's state
  with its elimination reason (AC-18).
- `branches` prints the gate and entry branch names of the current run, one per line,
  charset-checked, for the push fence.
- `summary(state)` builds the run-outcome object (ADR-10).

**Subcommands built in TASK-371:**

- `attack --stance S --input F --worktree T` validates F with the spec-lens reply shape
  (ADR-5). Refs `A1`… are per entry. The text is cut and redacted with `spec_attack`'s
  helpers. A reply that fails is recorded `skipped` / `invalid-output`. A second record
  reprints and writes nothing. It refuses an entry that is not `surviving` (AC-5).
- `scorecard --input F` records the comparator reply (ADR-12), checks every citation, puts
  each `unverified` value last on its criterion, and computes the totals and the
  recommendation (a stance, or `tie` with the names). `--print` renders the side-by-side
  table: values with `checked`/`unverified`, gate results, benchmark values, and attack
  findings.
- `pick --stance S | --none` requires a pending `pick` halt and a surviving stance. It
  records the pick and its match. The other survivors become `runner-up`, and `--none`
  stops the run with `no-pick` (BR-18).
- `ship --phase-state W` refuses unless the REQ branch head equals `gate.base`, and prints
  `req-branch-moved` (BR-19). Otherwise it runs `git merge --ff-only <winner branch>` in the
  REQ worktree, then appends Phases 2, 3 and 4 to `completedPhases`, each `phaseHistory`
  entry carrying `innovate: {run, stance, head}`, and sets `currentPhase` 5 (Gate Protocol
  rule 3c). It also carries the winner's `phase4`, `validateAttempts.phase3` and
  `lessons.tasks` from the winner's team state into the REQ state.
- `findings --stance S` prints the winner's attack findings in the Phase-5 consolidation
  shape (`severity` capitalised, `file`, `line`, `title` from the location), for Step C
  (BR-19).
- `report --spec S` renders `innovation-report.md` beside the spec. For every entry it gives
  the stance, branch, head, state, elimination reason or gate results, attack findings and
  scorecard row. The bytes are stable for one record.
- `cleanup` checks each gate and entry branch with `git ls-remote origin`: its remote head
  must equal its local head. It then runs `git worktree remove` (never `--force`) for the
  gate and team worktrees. A branch not on the remote, or a dirty worktree, is reported,
  and its worktree is kept (AC-30).
- `finish` refuses unless stage is `report` and the outcome is a ship. It sets `shipped`,
  which clears the mark, after `ship` recorded Phases 2 to 4 and before Phase 5 starts
  (BR-3).

### `tools/delegate/innovate_gate.py` (new, stdlib only)

This is the only module that runs a test or benchmark command (ADR-1). It loads
`run_outcome.py` by path for state writes, and is the eighth by-path loader. It never imports
`innovate.py`: the shape of `innovate.gate` and `innovate.entries` below is the contract
both build to, and a test holds them equal.

- **The manifest** (ADR-6) is `.adlc/specs/<REQ dir>/gate-manifest.json` on the gate
  commit. It is always read with `git cat-file` at `gate.commit`, never from a worktree an
  entry controls (LESSON-718). It is a gate path itself.
- **`gate-check`** runs in the gate worktree on its `HEAD`. It refuses, with every reason, a
  gate where:
  - `HEAD` does not descend from `gate.base`;
  - the diff `base..HEAD` touches a file outside the manifest, `paths` and `stubs`;
  - `paths` and `stubs` overlap;
  - a listed file is missing at `HEAD`;
  - the manifest's benchmark names and argv differ from the brief's (`shlex.split` of each
    command);
  - the acceptance command writes no JUnit, or JUnit that does not parse;
  - any testcase has `<error>` (a load, collection or setup error);
  - a testcase is skipped;
  - the collected ids differ from the declared ids in either direction;
  - a non-guard test passes;
  - a non-guard failure is not an assertion (`assertionPattern`).

  On a pass it records `gate.commit`, `paths` (the manifest added), `stubs`, `testCount` (the
  declared ids, guards included) and `manifestSha`. It also runs the existing suite once and
  records `gate.baseline` (the ids that passed). Each run appends to `gate.attempts`:
  `{round, n, at, ok, reasons}`. A fourth attempt in one round exits 2, and the third
  refusal prints `gate refused 3 times in round <r>: halt for the operator` (AC-22).
  `innovate.py answer --key gate-refused --value retry` opens the next round.
- **`entry-check --stance S`** runs in the entry worktree at its recorded `head`. When the
  recorded `gateHead` equals `head`, it reprints the recorded result and runs nothing
  (BR-23). It runs in this order and stops at the first elimination:
  1. `git diff --name-only --no-renames <gate.commit> <head>` against the gate paths →
     `gate-files-changed`. Stubs are not gate paths (BR-13, AC-21).
  2. The acceptance command. Every declared id must be present and passed, and the passed
     count must equal `testCount`. Anything else is `acceptance-failed`: a skip, a missing
     id (deselected or not collected), an error, a failure, or no JUnit (BR-14, AC-24).
  3. The existing command. The failing ids that passed at baseline are rerun once with the
     whole command. Only an id that fails both runs and passed at baseline gives
     `existing-tests-failed`. Ids missing on the entry are counted, not eliminated (AC-25).
  4. Each benchmark: a non-zero exit, a timeout, or a last stdout line that is not a number
     gives `benchmark-failed`. Otherwise the value is recorded.

  It writes `entries[S].{state, eliminationReason, gateResults, gateHead}`, with state
  `surviving` or `eliminated`.

Commands run with `subprocess.run(argv, cwd=<worktree>, shell=False, timeout=…)`. The
environment is the session's. JUnit goes to a fresh `tempfile.mkdtemp()` path outside every
worktree. JUnit larger than 16 MiB, or holding `<!DOCTYPE` or `<!ENTITY`, is refused before
it is parsed. Entry checks run one at a time, never in parallel, because all of them write
the one state file.

### Agents

- **`agents/tester.md`** (new, `tier: implementer`, tools `Read, Grep, Glob, Bash, Edit,
  Write`). It belongs to no team. In the gate worktree only, it writes:
  - an acceptance test per mechanically testable AC, plus the regression guards it marks;
  - a stub per fixed-interface entry point, with the fixed signature and an empty return,
    or a non-zero exit for a command;
  - a harness for each brief benchmark;
  - `gate-manifest.json`, by the contract below.

  It lists each untestable AC under `untestable` with a reason, and commits on the gate
  branch. It never writes behaviour into a stub. Each test must fail an assertion against
  the stub, so it asserts on the returned value and does not dereference it first. On a
  retry it is given the refusal's reasons.
- **`agents/comparator.md`** (new, `tier: reviewer`, tools `Read, Grep, Glob, Bash`, with
  Bash read-only, like the adversary's). It belongs to no team. It returns the JSON reply in
  ADR-12: a value and citations per surviving entry and criterion, and an order per
  criterion. It never totals or recommends: code does both.
- **`agents/pipeline-runner.md`** gains a **Team mode (REQ-741)** section (ADR-9).
- **`agents/adversary.md` does not change** (ADR-5).

### The Innovation Brief (`templates/requirement-template.md`, `validate/SKILL.md`)

There is one optional section, commented in the template like `## Provenance`. Its format is
fixed so code parses it:

```
## Innovation Brief

**Fixed interface:** <the entry points, signatures, commands or file formats>

**Open axes:**
- <axis>

| Criterion | Weight | Measure |
|---|---|---|
| <name> | <positive integer> | test: <AC-n or test id> / benchmark: <name> / review: <property> |

| Benchmark | Command | Direction |
|---|---|---|
| <name> | `<command>` | lower-is-better / higher-is-better |

| Stance | Directive |
|---|---|
| <slug> | <one paragraph> |
```

The benchmark table is optional. `/validate`'s spec checklist gains a block that applies
only when the section is present, naming the same required fields `innovate.py brief`
checks (ADR-8).

### Skill text

- **`innovate/SKILL.md`** (new, under the 500-line budget). It holds the frontmatter, the
  ETHOS line, the context fence, the input (`REQ-xxx`, `--release`), the BR-2 order, the
  refusals, the resume table (below), and two read-and-follow pointers.
- **`innovate/references/setup-and-gate.md`**: the brief (draft, `brief` halt, check),
  Phase 0 and Phase 1 as `/proceed` runs them (the `--full` rule; Step 0 item 1's bake-off
  refusal does not apply to `/innovate`'s own run), the brief commit, `phase1-done`, the
  cost halt, the gate (tester dispatch, `gate-check`, the `gate-refused` halt and its three
  answers, the rewind and recut).
- **`innovate/references/teams-and-pick.md`**: the teams (`prepare-teams`, prompts,
  Workflow or Agent dispatch, `team-done`, the `unfinished-teams` halt), the mechanical
  gate, the attack (diff-lens dispatch, the JSON contract, `attack`), the comparator
  (`scorecard`), the pick, the ship (`ship`, the `req-branch-moved` halt, the footprint by
  `/architect` Step 5's fence with the REQ's `prNumber`, `report`, push, `cleanup`,
  `finish`, and the hand-off to `/proceed` Phase 5 with `innovate.py findings`), the stop,
  and `--release`.
- Every step that dispatches carries the `<!-- dispatch-requires-subagents -->` block (BR-22:
  no inline arm). Reply files go beside the primary-path state as
  `innovate-tester-notes.json`, `innovate-attack-<stance>.json` and
  `innovate-comparator.json`, and are gitignored.

**Resume table** (BR-23, LESSON-719: from `innovate.stage` and `pending`, never from a file's
existence):

| Recorded | A resume does |
|---|---|
| `pending` set | asks that halt again (`innovate.py resume` prints it); an answer is applied only through `answer --key <pending>` |
| `setup` / `phase1` | continues Phase 0 / Phase 1 by `/proceed`'s own resume rules (Gate Protocol rule 5b, REQ-740 rule 9) |
| `cost` | asks the cost halt |
| `gate` | `gate-check` on the gate worktree's `HEAD`; a recorded pass on the same commit is not rerun |
| `teams` | `teams-todo`; if any, the `unfinished-teams` halt, then dispatch only those (AC-13) |
| `mechanical` | `entry-check` for each finished entry; a recorded `gateHead` equal to `head` is not rerun |
| `attack` | dispatches only survivors with no `attack` record |
| `compare` | dispatches the comparator only when no `scorecard` is recorded |
| `pick` | asks the pick halt |
| `ship` / `report` | resumes from the first of ff, footprint, report commit, push, cleanup, finish whose effect is not on disk or remote |

### Mark readers (BR-3, ADR-7)

| Site | Change |
|---|---|
| `proceed/phase-0-setup.md` item 1 (Preflight) | a bullet: read the primary-path `pipeline-state.json`; an `innovate` object whose `status` is `in-progress` or `stopped` refuses the REQ, naming the status and the ways forward (`/innovate REQ-xxx` resumes or starts the next run, `/innovate REQ-xxx --release` clears a stopped one). Prose, no fence; the sentence never says "run `/innovate`" |
| `sprint/SKILL.md` legacy Step 1 | a new exclusion item, the same rule, whatever the phase age; Step 2's pre-flight table shows the reason |
| `sprint/SKILL.md` workflow-engine section | one sentence: its preflight excludes a held REQ |
| `workflows/adlc-sprint.workflow.js` | `ELIGIBILITY_SCHEMA` gains an optional `innovate` (`"in-progress"`, `"stopped"` or absent); `preflightPrompt` tells the agent to copy it from the primary-path state; the pure `selectEligible` forces such a record ineligible with the reason, whatever `eligible` says |
| `tools/adlc/sprint_exec.py` `_prepare` | reads `<primary>/<spec dir>/pipeline-state.json` from disk; the mark raises `Refused`. `innovate` joins `PRIMARY_OWNED` |
| `sprint/references/exec-engine.md` | one sentence: the exec engine refuses a held REQ before launch |
| `status/SKILL.md` | a **Bake-offs** subsection: a fence that runs `innovate.py status` per state file with an `innovate` object |
| `proceed/phases-state.md` | the `innovate` schema paragraph; Gate Protocol rules 3b and 3c |

### State

`innovate` is one new optional key in the **primary-path copy** (ADR-2). Absent means no
bake-off. It is not in `run_outcome.RUN_KEYS`, so `record-harness --fresh` never clears it:
the run number is never reset.

```
innovate: {
  version: 1, status, stage, run, slug, reqBranch,
  stances: [{name, directive}], briefSha,
  pending, halts: {<key>: {question, at, answer?, answeredAt?}},
  phase1: {specSha, stancesSha, head, at}?, rewinds: [{run, reason, at, specAttack?, validatePhase1?}],
  cost: {teams, low, high, confirmedAt}?,
  gate: {branch, worktree, base, commit?, paths?, stubs?, testCount?, manifestSha?,
         baseline?: {passed: [id], total}, round, attempts: [{round, n, at, ok, reasons}]},
  entries: {<stance>: {branch, worktree, statePath, state, finishedAt?, head?, haltReason?,
            eliminationReason?, gateHead?,
            gateResults?: {acceptance: {passed, total, failed: [id]}, existing: {passed, failed: [id], missing, reran},
                           benchmarks: {<name>: value}},
            attack?: {status, skipReason?, verdict?, findings?, coverage?}}},
  scorecard?: {criteria: [{name, weight}], values: {<stance>: {<criterion>: {value, citations, checked}}},
               order: {<criterion>: [[stance]]}, totals: {<stance>: int}, recommendation, tie?},
  pick?: {stance | null, match, at}, ship?: {head, at},
  history: [{run, outcome, entries: {<stance>: {state, reason?}}, at}], outcome?
}
```

## Key decisions

**ADR-1: Two modules, split by what they execute.** `innovate.py` holds the record, the
lifecycle, the judging and the git plumbing. `innovate_gate.py` is the only code that runs a
test or benchmark, which means it runs team-written code. Keeping it apart keeps the
record's verbs free of a process runner, so they are testable on recorded data. It also
gives the gate one reviewable trust boundary, and lets the two be built in parallel against
the state contract above. Both are stdlib. Unlike `spec_attack.py`, both run `git` through
`subprocess`, because branches, worktrees, a fast-forward and a remote check are the work.
Each call is an argv list with no shell.

**ADR-2: The `innovate` object lives in the primary-path copy.** `/status`, the legacy
`/sprint` scan, the workflow preflight and the exec engine all read
`.adlc/specs/REQ-*/pipeline-state.json` in the primary checkout. `/proceed` Step 0 runs from
there too. That is also where REQ-648's telemetry keys and REQ-740's `specAttack` live. The
phase keys (`currentPhase`, `completedPhases`, `phaseHistory`, `repos`) stay in the REQ
worktree's copy, where `/proceed` keeps them. `preflight` reads both copies. Verbs that
touch phase keys (`start`, `rewind`, `phase1-done`, `ship`) take `--phase-state <worktree
copy>` as well as `--state <primary-path copy>`.

**ADR-3: The Phase-1 rewind, modelled on rule 3a.** Phase 1 runs again for a new run after a
stop (BR-15) when the spec changed, and after an edit at the `gate-refused` halt (BR-10).
Gate Protocol rule 2 would refuse that run, so `proceed/phases-state.md` gains **rule 3b**.
The rewind, written only by `innovate.py rewind` and only while the status is `in-progress`:

- appends `{event: "innovate-rewind", run, reason, at}` to `phaseHistory`, which stays
  append-only;
- trims `completedPhases` to `[0]` and sets `currentPhase` 1;
- moves `specAttack` and `validateAttempts.phase1` from the primary-path copy into the
  `innovate.rewinds` entry, so REQ-740's attack runs again from an empty record (rule 9)
  and `/validate` numbers attempts from 1.

The fingerprint is `phase1.specSha`: the SHA-256 of `requirement.md`'s bytes at the REQ
branch head, read with `git cat-file` when `phase1-done` runs. The brief is a section of
`requirement.md`, so one hash covers "the spec or the brief". `phase1.stancesSha` is the hash
of the stance list, and decides whether a rerun also asks the cost halt again (BR-10: "if
the stances changed"). A new run always asks the cost halt, because a new run is a new
go-ahead. A rewind at the `gate-refused` halt is followed by `prepare-gate --recut`, which
cuts the gate again from the REQ branch's new head. A reused Phase 1 changes nothing.

**ADR-4: The seeded team state, and the Gate Protocol.** `prepare-teams` writes each team's
`pipeline-state.json` under the spec directory in the team's worktree. The keys are
`SEED_KEYS`, copied from the REQ's state after Phase 1:

- `req`, `integrationBranch`, `harness`, `lane`, `specAttack`, `validateAttempts` and
  `lessons.step0`, as they are;
- `branch` set to the entry branch, and `startedAt` set to now;
- `completed: false`, `currentPhase: 2`, `completedPhases: [0, 1]`;
- the REQ's `phaseHistory`, plus `{event: "innovate-seeded", run, stance, gateCommit}`;
- `repos: {<primary>: {primary: true, touched: true, path: <team wt>, worktree: <team wt>,
  branch: <entry branch>, integrationBranch, merged: false}}`;
- `mergeOrder: [<primary>]`, and a fresh `phase4`.

There is no `prNumber`, `prUrl`, `prCreatedAt` or `innovate`. A test holds the key set
exactly.

- **Rule 2** holds at Phase 2 unchanged: `currentPhase` is 2 and 1 is in
  `completedPhases`.
- **Rule 5** (worktree immutable after Step 0) holds: seeding is the team's Step 0.
- **Rule 9** holds: Phase 1 is complete and `specAttack` is at `done`.
- Every state write of the team's Phases 2 to 4 goes to `<repos[<primary>].path>/.adlc/specs/…`.
  That covers R2's `record-validate --phase 3`, Phase 4's `lessons.tasks` and task writes,
  and `/architect`. With `path` set to the team's worktree, each resolves to the team's own
  file (BR-12).
- `/architect` Step 5 finds no `prNumber` and skips with its existing "no draft PR" line, so
  no team publishes a footprint.

**Rule 3c** documents the seeded state, and the ship's Phases 2 to 4 entries with their
`innovate` attribution, the way rule 3a documents the lite lane's skipped entries.

**ADR-5: The adversary's diff-mode reply is the spec-lens JSON shape.** REQ-740 ADR-2 asked
the adversary for JSON in the dispatch prompt and left `agents/adversary.md` unchanged. The
diff lens does the same:

- The reply is `{verdict, findings: [{severity, confidence, location, breakScenario,
  refutationAttempt}], coverage: {lensesRun, lensesSkipped, rules}}`.
- `coverage.rules` lists every BR and AC as `attacked` or `not-attacked`, from the lens's
  BR→diff cross-check. A rule implemented as zero is a finding.
- `location` is `path:line`, `path`, or a rule id.
- `innovate.py attack` validates it with `spec_attack.parse_reply`, and cuts and redacts it
  with the same helpers. `spec_attack.py` gains two public aliases, `stored_findings` and
  `stored_coverage`, so nothing reaches a private name.
- Refs are `A1`… within each entry. The comparator and the report cite them as
  `attack:A<n>` within the entry being scored.
- A reply that does not parse is `skipped` / `invalid-output`, as in REQ-740 ADR-3. The
  entry still reaches the comparator, with no findings and the skip shown.

**ADR-6: The gate's runner contract is JUnit XML.** It is the smallest contract that makes
BR-10 and BR-14 decidable by code: one result format that many runners emit, with an id per
test and a status per test. `gate-manifest.json`:

```
{ "version": 1,
  "acceptance": { "command": ["python3", "-m", "pytest", "tests/acceptance", "-p", "no:cacheprovider", "--junitxml={junit}"],
                  "timeoutSeconds": 1800, "assertionPattern": "^(assert\\b|AssertionError\\b)",
                  "tests": [ { "id": "tests.acceptance.test_rank::test_orders_by_score", "rule": "AC-3", "guard": false } ] },
  "existingWhy": "<reason, required when existing is null>",
  "existing":   { "command": ["python3", "-m", "pytest", "-p", "no:cacheprovider", "--junitxml={junit}"], "timeoutSeconds": 3600 } | null,
  "benchmarks": [ { "name": "rank-10k", "command": ["python3", "bench/rank.py"], "timeoutSeconds": 600 } ],
  "paths": ["tests/acceptance/test_rank.py", "bench/rank.py"],
  "stubs": ["pkg/ranker.py"],
  "untestable": [ { "rule": "AC-7", "why": "readability is a reviewable property" } ] }
```

- **Commands.** Each `command` is an argv array in which exactly one element contains
  `{junit}`. It runs with no shell.
- **Test ids.** A test id is `classname::name` from each `<testcase>`, or `name` when the
  classname is empty. A duplicate id refuses the gate.
- **Status.** A testcase's status is its child element: `<failure>` failed, `<error>`
  errored, `<skipped>` skipped, none passed.
- **Assertion or not.** For a `<failure>`, the `type` attribute is matched against
  `assertionPattern` when present, otherwise the `message`. pytest writes a collection error
  as `<error>`, a rewritten `assert` as a failure whose message starts `assert`, and an
  exception from the call as a failure whose message starts with the exception's name. So
  an import failure in a test body is told apart from an assertion.
- **Benchmarks.** A benchmark prints its value as the last non-empty stdout line.
- **`existing: null`** means the repo has no suite. The tester sets it with a reason in the manifest's `existingWhy` key, and
  `gate-check`'s pass line, the pick view and the report all show it to the operator.

The first version claims **pytest** only: the fixtures prove the contract with pytest's own
JUnit output, and the AC-21 fixture is a real pytest run. Another runner whose JUnit marks
load errors as `<error>` works without a code change. The tester sets `assertionPattern` for
it, but the toolkit does not claim that runner until a fixture proves it. The "existing test
suite as `/proceed` Phase 4 runs it" has no declared command anywhere in the toolkit, so the
tester declares it here, and the baseline run on the gate commit proves it runs.

**ADR-7: The mark readers.** The exec engine reads the mark in code before launch, which is
deterministic and costs no prompt change. The workflow engine's preflight is an agent leaf
whose JS runtime has no filesystem, so the agent reports the field and pure JS enforces it. `/proceed` and the
legacy `/sprint` read it by prose, beside the existing prose eligibility rules. A fence in
`proceed/phase-0-setup.md` would shift every later fence id in that file and every exec
census golden. The prose avoids "run `/innovate`" and backticked agent names, so
`fence_census.invoked_files` does not pull `innovate/SKILL.md`, `agents/tester.md` or
`agents/comparator.md` into the exec file set. `/status` gets a fence, because `/status` is
not delivered to exec.

**ADR-8: `/validate` checks the brief in prose, and `/innovate` checks it in code.**
`/validate`'s spec checklist is prose throughout, and `validate/SKILL.md` is an exec file
whose fences are in the census goldens. The block lists the brief's required fields and
bounds, and a test holds the list equal to `innovate.BRIEF_FIELDS`. The bake-off never runs on
a brief only a model checked: `innovate.py brief` refuses before Phase 0 and again before the
gate.

**ADR-9: A team is one `pipeline-runner` in Team mode, and isolation is the prompt.** A team
runs `/proceed` Phases 2 to 4 in its own context. That is subagent mode, which the runner
already is. Its Team mode section says:

- The launch prompt carries `INNOVATE TEAM (mandatory): <stance>`, `WORKTREE PATH
  (mandatory): <team worktree>` and the state path.
- Step 0 does not run. The state is seeded, so there is no worktree add, no fetch, no draft
  PR, no manifest and no Step-0 lessons.
- It starts at Phase 2 by rule 2, and applies the stance directive to Phase 2's design and
  Phase 4's implementation.
- It may run the gate suite, never edits a gate path, commits only on the entry branch,
  never pushes, and never writes outside its worktree.
- It stops after Phase 4. Where `/proceed` would halt or return `blocked` in Phases 2 to 4,
  it stops and returns `halted` with the reason. It never asks the operator.
- Its last line is `TEAM RESULT: {"stance": …, "outcome": "built"|"halted", "reason": …}`.

`innovate.py team-prompt` is the one prompt builder. The prompt names only that team's
stance, directive, worktree, branch and state file, the spec path and the gate run command.
The Workflow path passes the rendered prompts in `args.teams`, and the script's pure
`checkIsolation` checks them again before any `agent()`. The Workflow tool is used when
invocable (BR-22). The script fans out one `pipeline-runner` leaf per team (`agentTypeFor`)
with a `TEAM_RESULT` schema, and a leaf that throws or returns null is reported as `error`
(`no-output`). One team's `halted` result never stops another.

**ADR-10: The run-outcome object.** `run_outcome.build_record` adds `innovate` from
`innovate.summary(state)`, and only when the state has the key. That keeps every
pre-REQ line byte-identical. It is placed **first** among the optional keys, before
`adversary`. All its leaves are strings, and it has no `status` key and no key that is also
a top-level or optional key name: `check-run-outcomes.sh` reads the first `"adversary":{`,
the last `"arbiter":{` and `"status":"` to the end of the line, and none of those can then
match inside it. The keys are:

- `run`, `stances`;
- `entries` (`<stance>:<state>[:<reason>]`, `;`-joined);
- `recommendation` (a stance, `tie:<a>,<b>`, or `-`);
- `pick` (a stance, `none`, or `-`), `match`;
- `outcome` (`in-progress`, `shipped`, `stopped` or `released`).

The winner's line is `/proceed`'s own Phase-8 line, so `innovate.outcome` reads `shipped`
there. A stop emits one line, `--terminal failed --engine solo` with `outcome: stopped`:
`TERMINALS` has no `stopped`, and adding one would reach every engine's reader for one
solo-only skill. `check-run-outcomes.sh` gains no block. Its readers are tested unchanged
with the object present.

**ADR-11: "In flight" (BR-1) is decided by code, on recorded facts.** A REQ is in flight
when its state:

- has an `exec` object and a top-level `status` not in `sprint_exec.TERMINAL`; or
- has phase keys, no `innovate` object, `completed: false`, and a newest timestamp
  (`phaseHistory[].completedAt`, `startedAt`, or the state file's mtime) less than
  `IN_FLIGHT_SECONDS` (7200) old.

Any run that reached Phase 2 is refused by the phase rule whatever its age, which is BR-1's
real protection. The window covers only a `/proceed` or `/sprint` run still in Phase 0 or 1
in another session. Nothing in the toolkit records a live solo run, so a window is the only
deterministic reading, and the refusal names it.

**ADR-12: Scorecard citations, ranks and totals.** The comparator reply is:

```
{ "values": [ { "stance": "ideal", "criterion": "speed", "value": "412 ms", "citations": ["bench:rank-10k"] } ],
  "order":  [ { "criterion": "speed", "groups": [["ideal"], ["minimal", "invert"]] } ] }
```

The citation grammar is closed, and each token is checked against that entry's record:

- `test:acceptance:<id>` — the id is declared, and its result is recorded for the entry;
- `test:existing` — the entry's recorded existing-suite counts;
- `bench:<name>` — a recorded value;
- `attack:A<n>` — a recorded finding of that entry;
- `attack:verdict` — the entry's recorded attack;
- `diff:<path>:<start>[-<end>]` — the range intersects the new-side lines of
  `git diff -U0 <gate.commit> <head> -- <path>`, and `..` or a path outside the charset
  fails.

A value checks out when it has at least one citation and all of them pass. Otherwise it is
shown `unverified`, and so is a missing value. Each criterion's `groups` must partition the
survivors, or the criterion's order is rebuilt as one group, a tie. Code then removes every
`unverified` entry from its group and appends one last group of them. An entry's total is
Σ weight × (the number of entries in later groups). The recommendation is the unique highest
total, or `tie` with every name at the top. A tie is never broken.

**ADR-13: Non-interactive callers.** `preflight` refuses when:

- `ADLC_EXEC_RUN` is set (the exec engine's child environment);
- `CI` is a true value;
- `--caller` is `subagent` or `workflow-leaf`.

The skill passes `--caller subagent` when its launch prompt says subagent mode (every
`/sprint` runner's does). `agents/pipeline-runner.md`'s Team mode says a team never starts
`/innovate`. A test covers each arm and the benign `interactive` case (AC-9).

## BR-24 census: every site that enumerates skills or agents

The census was a grep over skills, agents, templates, tools, partials, workflows, harness,
docs and their tests. It looked for lists naming six or more skill directories, for
`template-drift`, for `adlc:skills`, for `DISPATCHING_FILES` and `LANE_SITES`, and for
`agents.json`.

| Site | Enumerates | Change |
|---|---|---|
| `AGENTS.md` | the skill list (rendered once, `create` mode) | add `- /innovate` in sorted position |
| `templates/instructions/AGENTS.md` | `<!-- adlc:skills -->`, filled from the skill directories by `harness_render.skill_names` | none: the new directory is picked up |
| `README.md` "Skills" table | every skill | an `/innovate` row; the Workflows paragraph names `adlc-innovate.workflow.js` |
| `README.md` Codex budget row ("All 17 skills listed … 6,107 characters") | a hand-kept count (LESSON-403) | re-measure, or reword so it states when the count was measured |
| `README.md` line 67 ("exposes all 17 root-level `<skill>/SKILL.md` directories") | a hand-kept count (LESSON-403) | re-measure or reword |
| `.claude-plugin/plugin.json`, `.github/plugin/plugin.json` (`manifest-parity`) | `skills: "./"`, `agents` absent or `[]` | none: glob; the lint must pass |
| `init/SKILL.md` and `template-drift/SKILL.md` sync-surface blocks (`sync-surface-parity`) | surfaces, copied by glob (`agents/*.md`, `templates/*.md`, `workflows/*.workflow.js`) | none to the blocks; the lint must pass |
| `template-drift/SKILL.md` Step 3d | `for wf in adlc-sprint.workflow.js README.md` | iterate every toolkit `*.workflow.js`, so `adlc-innovate.workflow.js` is checked; the surface line at the top names the glob |
| `init/SKILL.md` directory sketch | `adlc-sprint.workflow.js` | add `adlc-innovate.workflow.js` |
| `harness/codex/rendered/agents.json`, `harness/copilot/rendered/agents.json`, `harness/antigravity/rendered/agents.json` (`render-parity`) | every agent | regenerate with `harness_render.write_goldens` |
| `tools/lint-skills/tests/test_check.py` `DISPATCHING_FILES`, `STOP_FILES` | files that dispatch | add `innovate/SKILL.md` and both companions |
| `tools/lint-skills/tests/test_dispatch_has_fallback.py` repo-clean list | dispatching files | add the three, owed the stop block |
| `tools/lint-skills/check.py` `LANE_SITES` | lane readers and writers | add `innovate/SKILL.md` (its companions follow) |
| `tools/lint-skills/tests/test_description_budget.py`, `test_ethos_line.py`, `test_builtin_collision.py`, `test_toolkit_path.py` | floors (≥ 17 skills, ≥ 19 agents) | none; `/innovate` is no Claude Code built-in name |
| `tools/adlc/fence_census.py` `EXEC_FILES`, `EXEC_AGENTS`; `tools/adlc/tests/recording_stubs.py` `COPY_TREES` | the exec set | none: `/innovate` is never delivered to exec, and ADR-7's prose keeps it out |
| `tools/dataset/classify.py` | every `.adlc/` file kind | exclusions for `innovation-report.md` and `gate-manifest.json` (a bake-off record, and an input whose tests ship with the code) |
| `.gitignore`, `init/SKILL.md` gitignore block | reply files | `.adlc/specs/*/innovate-*.json` |
| loader comments ("one of six by-path loaders") in `run_outcome.py`, `_machine_config.py`, `arbiter.py`, `cross_family.py`, `spec_attack.py` | the loaders | say eight, naming `innovate._sibling` and `innovate_gate._sibling` |
| `tools/delegate/README.md` | the tools | `innovate.py` and `innovate_gate.py` |
| `workflows/README.md`, `workflows/tests/README.md` | the scripts and their tests | `adlc-innovate.workflow.js` |
| `.adlc/context/architecture.md`, `CHANGELOG.md` | the skills, pipeline shape, tools | the bake-off, its two tools, the agents |

The census also confirmed that `/manifest` reads only `feat/REQ-*` branches. The
`innovate/` names therefore never make it list a REQ (AC-32), which a test pins.

## Lessons applied

- **LESSON-712:** the mark-reader table and the BR-24 census above are taken by grep, not
  from memory. Every mirrored vocabulary has a parity test.
- **LESSON-718:** the gate manifest is read at `gate.commit` with `git cat-file`, never
  from an entry's worktree. `innovate_gate.py` runs from the toolkit, never from a worktree
  being judged.
- **LESSON-719:** a resume decides from `innovate.stage`, `pending`, `finishedAt` and
  `gateHead`, never from whether a worktree or a reply file exists.
- **LESSON-729:** the run-outcome object's builder (`innovate.summary`) and its readers
  (`run_outcome.py`, `check-run-outcomes.sh`) land in tasks joined by a dependency, and its
  reader test is in the same task as the writer change to `run_outcome.py`.
- **LESSON-742, LESSON-403:** the last task runs `partials/tests/run.sh`, `tools/lint-skills`,
  every `tools/*/tests`, the workflow tests and the census goldens on the final tree. The
  README's hand-kept count is reworded or re-measured.
- **LESSON-899:** each fence in the companions sits beside the precondition it needs and the
  meaning of its failure line.
- **LESSON-959:** every halt has its own key, and `answer` refuses a key that is not pending
  (AC-33).

## Open questions resolved here

- Teams allocate TASK ids by scanning, as `/architect` Step 4 does, and may collide with
  each other. Only the winner's tasks reach the REQ branch, so the collision never lands.
- `existing: null` is allowed only with a reason, which `gate-check`'s pass line, the pick
  view and the report show.

## Implementation notes

Recorded by TASK-375 on the final tree (TASK-367 to TASK-374 committed, the AC-1 dogfood
evidence committed at cf83279).

**BR-24 census.** Every row of the census table above is applied or confirmed:

- Applied: `AGENTS.md` (`- /innovate` in sorted position); `README.md` (an `/innovate`
  row in the Skills table, the Workflows paragraph naming both workflow scripts); the
  README's two hand-kept counts, reworded rather than re-measured (LESSON-403): the plugin
  loader row now says "every root-level `<skill>/SKILL.md` directory (17 when this was
  verified)", and the Codex catalog-budget row says the 17-skill, 6,107-character figure was
  measured on 2026-10-31 and that later skills are not in it. No `codex` binary is on this
  machine, so no sandbox re-measure was possible. `template-drift/SKILL.md` Step 3d now
  iterates every toolkit `workflows/*.workflow.js` with `find`, plus `README.md`, and its
  surface bullet and Step 3b's line name the glob. `init/SKILL.md`: the directory sketch adds
  `adlc-innovate.workflow.js`, the customization line names `.adlc/workflows/*.workflow.js`,
  and Step 5 adds `.adlc/specs/*/innovate-*.json`. `.gitignore` carries the same line.
  `tools/dataset/classify.py` excludes `innovation-report.md` and `gate-manifest.json`; the
  dogfood evidence is already excluded as a `dogfood-*/` capture. The loader comments in
  `run_outcome.py`, `_machine_config.py`, `arbiter.py`, `cross_family.py` and
  `spec_attack.py` say eight and name `innovate._sibling` and `innovate_gate._sibling`, as
  the two new modules already did. `tools/delegate/README.md` gains a "Bake-off tools"
  section. `.adlc/context/architecture.md` gains the bake-off's pipeline shape and a
  cross-cutting bullet. `CHANGELOG.md` gains the REQ-741 entry.
- Confirmed with no change, by the lints and suites passing: `templates/instructions/AGENTS.md`,
  both plugin manifests (`manifest-parity`), the `/init` and `/template-drift`
  sync-surface blocks (`sync-surface-parity`), the floors in the lint-skills tests, and
  `fence_census.py --check` (the exec set is unchanged). Owned by earlier tasks and verified
  here: the harness `agents.json` goldens (`adlc harness render --check`: 14 in parity),
  `DISPATCHING_FILES`, `STOP_FILES` and `LANE_SITES` (lint-skills green), and
  `workflows/README.md` and `workflows/tests/README.md`.
- `/manifest` reads only `feat/REQ-*` branches. `test_innovate_census.py` runs its Step 2b
  block as written on real remote-tracking refs and greps every name `innovate.branch_name`
  can make with its pattern (AC-32).

**Dogfood (AC-1).** The orchestrator ran it interactively on Claude Code, through the
Agent route, on a fixture repo, and committed the evidence under `dogfood-innovate/`. The
gate passed on the first attempt, all three entries survived, every scorecard value was
checked, and the operator's pick matched the recommendation. The fixture's config disabled
the spec attack (`skipped` / `disabled-by-config`, which `phase1-done` accepts), so the
dogfood does not exercise REQ-740's attack inside a bake-off. Phase 5 onward was not run on
the fixture; the evidence ends at the hand-off. `test_dogfood_evidence_scorecard_is_cited`
replays the recorded comparator reply through `check_score_reply` and `build_scorecard` and
`innovate.py scorecard --print` over the recorded state, and passes.

**Deviations.**

- The dogfood test's replay does not re-check citations against git: the fixture repo is
  not in the evidence. It rebuilds values, order, totals and the recommendation from the
  recorded reply, with each citation's result taken from the recorded scorecard. That is
  exact when the record is self-consistent, because the real checker is deterministic per
  (stance, token).
- Merging `origin/main` (dfcd8d4) brought `.adlc/knowledge/proposals/proceed-efficiency.md`,
  which `classify.py` did not map, so `test_current_tree_fully_classified` failed on the
  merged tree. That was main's gap, fixed here with one `EXCLUSIONS` row for
  `^\.adlc/knowledge/proposals/` (a process proposal is a design note ahead of any REQ).
- Fixed after the dogfood: the team prompt now names the toolkit's
  `agents/pipeline-runner.md` by absolute path on an `AGENT FILE:` line
  (`innovate.TEAM_AGENT_FILE`), and the attack's reply contract in
  `innovate/references/teams-and-pick.md` says that a reply with any unlisted key is
  refused and never sent again.
- `agents/tester.md` declares no `tools:` line, where ADR "Agents" names Read, Grep, Glob,
  Bash, Edit and Write. The harness adapters' `tool_map` fixtures map no Edit or Write, so
  a list could not render for every harness; `task-implementer` omits it for the same
  reason. The tester's body holds the limits instead: it never dispatches an agent, and
  writes only in the gate worktree.

**Final-tree suites**, on the tree with `origin/main` (dfcd8d4) merged:

| Suite | Result |
|---|---|
| `python3 tools/lint-skills/check.py` | pass (rc 0) |
| `pytest tools/lint-skills/tests` | 1574 passed, 19 skipped |
| `pytest tools/dataset/tests` | 460 passed, 4 skipped |
| `pytest tools/delegate/tests` | 2050 passed, 18 failed, 5 skipped. The 18 are in `test_complete.py` (12), `test_differential_oracle.py`, `test_pre_req_gate_parity.py` and `test_print_gate.py` (2 each), and fail the same way on `main` in this container; none touches REQ-741 code |
| `pytest tools/launch/tests` | 516 passed, 1 failed (`test_quickstart_e2e::test_child_environment_holds_only_the_allowlist`, the container's locale variables, failing on `main` too) |
| `pytest tools/adlc/tests` | the files REQ-741 touches or that render its agents (`test_agents_render`, `test_exec_docs`, `test_exec_launch`, `test_harness`, `test_harness_adapters`, `test_harness_codex`, `test_harness_framework`, `test_harness_copilot_render`): 511 passed, 9 failed. All 9 fail on `main` too: the six `test_exec_launch` `[copilot]` cases, `test_straggler_sweep_is_scoped_to_its_own_run`, `test_bug287_the_old_line_is_the_one_that_fails` and `test_template_deleted_and_unreferenced` (a stale `__pycache__`). The whole 5,096-test suite runs about two hours single-threaded here, so it was not run end to end |
| `node --test workflows/tests/*.test.js` | 174 passed |
| `bash partials/tests/run.sh` | 127 FAIL lines, all in cases that fail on `main` in this container: the id-allocation race and reservation-recheck cases (timing- and remote-dependent) and two `plugin-route` cases, `case_template_drift_names_plugin_version` and `case_no_skills_symlink_reads`, which fail identically on `main`; `intake.test.sh` and `cross-family-review.test.sh` pass |
| `python3 tools/adlc/fence_census.py --check` (exec census goldens) | pass (rc 0) |
| `claude plugin validate .claude-plugin/plugin.json --strict` and `claude plugin validate . --strict` | both pass |
