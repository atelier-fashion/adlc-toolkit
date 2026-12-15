---
title: Making /proceed and /sprint faster and cheaper without weakening their gates
status: proposal
created: 2026-12-15
evidence: one /proceed REQ-740 run (8 tasks, ~70 files), plus a read of proceed/, agents/, partials/, tools/delegate/, workflows/adlc-sprint.workflow.js, ETHOS.md, lessons and CHANGELOG
---

# /proceed efficiency review

This is analysis only. No skill, agent, tool or workflow file is changed here. Each
improvement below names the files it would touch, so it can become a `/spec` requirement.

**Short version.** Most of the cost is in two places: the Phase-5 review panel and the
test runs that surround it. Both grew one requirement at a time (REQ-417 pre-pass,
REQ-647 lessons, REQ-648 run-outcome, REQ-722 cross-family, REQ-723 arbiter). Each addition
was justified on its own, but nothing ever checked the panel as a whole for overlap or
for fit to the diff. The biggest savings come from (1) sending each reviewer only the parts
of the diff in its domain, with one owner per concern, (2) comparing tests against a
cached baseline from main instead of re-running and re-diffing whole suites, and (3)
catching cross-task and cross-branch mismatches in Phase 4, where they cost less to fix
than in Phase 5.

---

## 1. Where the time and tokens go

### 1.0 Fixed overhead that every phase pays

- **Instruction volume.** `proceed/*.md` is about 206 KB (roughly 50k tokens). The
  orchestrator reads `SKILL.md` and then every companion "whole" before continuing
  (`phases-state.md`, `phases-telemetry.md`, `phases-cross-family.md`, `phases-arbiter.md`).
  Sub-skills add more: `/validate` 11 KB, `/architect` 27 KB and `/wrapup` 60 KB. That is
  about 100k tokens of instructions in the orchestrator's context before any code. Each
  context compression reloads part of it.
- **Shell fences.** `proceed/` has 32 fences that open with the 4-line
  `ADLC_TOOLKIT_ROOT` resolver, and each is its own tool call. A full-lane, 8-task run
  fires about **45–55** of them: R1–R5 (R2 once per validate attempt), the Phase-5
  skill-flag/gate/resolve fences, about 20 lessons fences (step0, a select and a
  log-line per task, phase5, ack-check), and the cross-family and arbiter scope,
  record and check fences. Each one is cheap to execute (`emit-run-outcome.sh` always
  exits 0), but each costs a model turn, and together that adds minutes.
- **The `/sprint --workflow` engine spends the same overhead on agents.** The script has
  no filesystem access, so each state write is an `agent()` leaf. Examples are
  `phase4StatePrompt` once per task, `completedTasksPrompt`, `verifyStatePrompt`,
  `crossFamilyStatePrompt` and `emitRunOutcomePrompt`
  (`workflows/adlc-sprint.workflow.js` around lines 3705, 3741, 4861, 4896 and 4935).
  These leaves set no `model`, so they run on the session model (Opus) to write a JSON
  key. The workflow has 28 `await agent(` sites, and about a third of them are I/O leaves.

### 1.1 Phases 1–3: validation loops (2 + 2 attempts on REQ-740)

Each NEEDS REVISION costs a fix pass and a full re-validate, so 2 attempts at Phase 3
read the architecture and tasks about 3 times. Most of what `validate/SKILL.md`
"Validating Tasks" checks can be decided by a script: frontmatter, the dependency graph,
whether dependency IDs exist, BR/AC → `## Verification` coverage, `repo:`, "every file
listed" and "≤3 deps". `/architect`'s own "Quality Checklist" lists the same items, but
the model ticks them itself, which is the honor system LESSON-012 warns about. A second
model pass found the 5 Phase-3 blockers; a script could have caught them while
`/architect` was still writing.

### 1.2 Phase 4: implementation (8 agents in tiers, then orchestrator fix-ups)

- In main mode each `task-implementer` (Opus, `effort: xhigh`) gets one task file plus
  the context. Nothing gives it the **shared vocabulary** that sibling tasks will produce
  or consume, such as enum spellings, severity casing and the allowed blocked-reason
  tokens. Two tasks in the same tier each invent their own spelling, and the mismatch
  only shows when the orchestrator, or Phase 5, puts them side by side. On REQ-740 that
  gave the severity-casing and unknown-blocked-reason-token fix-up commits.
- "Run the test suite" (`agents/task-implementer.md` step 7, `phase-4-implementation.md`
  step 4) has no scope, so each implementer runs whole suites. In this repo that is
  about 1900 delegate tests, 5000 adlc tests, `partials/tests/run.sh` and lint-skills.
  Those suites have known failures on main (18, 96 and 124 checks), so each implementer
  also has to work out by itself which failures are pre-existing. Across 8 tasks that
  is up to 8 full runs and 8 triage passes.
- The integration-branch check runs **once**, at Phase 4 entry
  (`proceed/SKILL.md` "Precise overlap gate"). It blocks only on a conflict with an
  in-flight REQ that `/manifest` ranks ahead. A conflict with work that has **already
  merged** to main has no action defined, and nothing fetches again until Phase 8. A
  sibling fix that lands while Phase 4 is running can only be found by a reviewer reading
  the code, which is what happened on REQ-740.

### 1.3 Phase 5: verify (the main cost: 6 × ~4–5 min, 6 × ~200–240k tokens)

Before the panel: the delegate pre-pass (gate, diff, redaction, `adlc-read`, resolve),
the Phase-5 LessonSet, and the cross-family fence. After it: consolidate, ack-check, R3,
arbiter scope, arbiter dispatch, record, Step C fixes with test runs, Step D re-verify,
arbiter pass 2, and R3 again.

**Why each of the six costs about 200k tokens.** Each one gets the *whole* diff (about
70 files) and the conventions and architecture docs, then reads "every changed file in
full" (`agents/reflector.md` §1, and the same in the reviewer checklists). Six
independent agents therefore read the same 70 files six times, about 1.2–1.4M tokens of
mostly identical reads.

**Why the reports overlapped.** The checklists overlap by design:

| Concern | Agents whose checklist owns it |
|---|---|
| Logic and edge cases | correctness-reviewer, reflector "Correctness" |
| Security | security-auditor, correctness-reviewer "Security" |
| Test coverage and mocks | test-auditor, architecture-reviewer "Test Coverage" / "Mock Completeness", reflector "Testing" |
| Conventions | quality-reviewer, reflector "Convention Compliance" |
| Architecture | architecture-reviewer, reflector "Architecture" |
| BR/AC completeness | reflector "Completeness" (and, per LESSON-330, test-auditor) |

The reflector is a full second copy of the panel, kept for an independent view
(`SKILL.md`: "the reflector receives no advisory block"). With overlap this large, a
3-way duplicate such as the attempt-numbering finding on REQ-740 is what you should
expect. Step B dedupe happens **after** all six have spent their tokens. Two of the
agents, `test-auditor` and `security-auditor`, are described in their own frontmatter as
whole-*codebase* auditors and are scoped to the diff only by the dispatch sentence.

**Model mix today** (`tools/adlc/agents_render.py` `_SHIPPED_DEFAULTS`): Opus runs
reflector, correctness, security, arbiter and lite-reviewer. Sonnet runs quality,
architecture and test-auditor. The arbiter re-reads the cited files, which is a seventh
Opus pass over part of the diff.

**After the panel.** Step C runs "that repo's test suite after each related cluster of
fixes", so the full suites run again. Step D re-runs the reviewers per (repo, dimension)
pair, and in the worst case that is five more full-diff agents.

### 1.4 Final verification, and Phases 6–8

No step defines "final verification", so the orchestrator runs every suite: no rule says
which ones prove the change, and nothing records what already fails on main. Every
pre-existing failure (18 + 96 + 124) was re-diffed against main in Phase 4, again in
Step C and again at the end. This repo has no `.github/workflows`, so local runs are the
only test gate and the full suite cannot simply be dropped. Phases 6–8 are cheap apart
from loading `/wrapup`'s 60 KB of instructions.

---

## 2. Ranked improvements

Ranked by expected saving relative to the risk to the gates. The savings are estimates
from the REQ-740 numbers above, not measurements; #8 adds the per-phase timing that would
measure them. Each entry gives **What**, **Saving**, **Gate** (what it could weaken, and
how to keep it) and **Files**.

### #1 Shared-read panel: one diff digest, domain slices, one owner per concern

**What.** Before Step A, build a **diff digest** once: the changed files grouped by
component, with hunks, the public surfaces touched (functions, CLI flags, state keys,
vocabulary tokens), and the BR/AC → file map from the tasks' `## Verification` blocks.
Each reviewer gets the digest plus *its own slice*:
- security: files that handle input, subprocesses, paths, credentials or the network;
- test-auditor: changed source paired with its test files;
- architecture: cross-module and cross-repo edges and contract files;
- quality and correctness: every hunk with the context it needs, but no standing order
  to "read every changed file in full".

Then remove the overlapping checklist sections so each concern has **one owner**: drop
"Security" from correctness-reviewer, and "Test Coverage" and "Mock Completeness" from
architecture-reviewer. Narrow the reflector to *completeness and intent*: the BR/AC
met/partial/unmet table and "what did I leave out", which is the job LESSON-330 credits
it with. Reviewers can still open any file; reading everything just stops being the
default.

**Saving.** About 40–60% of panel tokens (each agent ~200k → ~80–120k) and about 2 min
of wall clock. Far fewer duplicate findings, so Step B, the arbiter scope and Step C all
shrink.

**Gate.** Independence (ETHOS #4, #7): a reviewer that sees less can miss a
cross-cutting bug, and the reflector loses its second look at correctness. *Keep it:*
slices are minimums, and every agent keeps Read/Grep. correctness-reviewer keeps a
full-diff mandate as the generalist. The cross-family reviewer stays as an independent
full-diff read by another model family. Accept the change only after running both
panels on 3–5 REQs, using `verify.findings[].source` and `class` (REQ-648), shows no
Critical or must-fix finding is lost.

**Files.** `proceed/SKILL.md` (Step A inputs); `agents/reflector.md`,
`correctness-reviewer.md`, `architecture-reviewer.md`, `test-auditor.md`,
`security-auditor.md`; the workflow's `reviewPrompt`/`panelMembers`; conventions.md
"Parallel review".

### #2 Diff-scoped routing: skip a reviewer whose domain the diff does not touch

**What.** A deterministic router written in Python (not left to the model) maps the
changed-file list to the reviewers to dispatch. Examples: no tests and no testable
source → no test-auditor; docs or skill prose with no changed fence → no
security-auditor; one module with no new public surface → no architecture-reviewer. It
records `verify.panel: [{agent, ran|skipped, reason}]` in state, and the PR body shows it.

**Saving.** Roughly 0–1 agents on a 70-file REQ like REQ-740, and 2–3 of the 6 on the
far more common small and medium REQs (30–50% of Phase 5).

**Gate.** A wrong rule silently drops a dimension: LESSON-012's ghost-skip. *Keep it:*
every skip is recorded and visible. Unknown file types route to *all* reviewers, and
correctness is never skipped. `check-run-outcomes.sh` counts skips per dimension, so an
over-eager rule shows up across runs. The lite lane already accepts one reviewer on
low-risk diffs; this applies the same idea one dimension at a time.

**Files.** New `tools/delegate/panel_route.py` + tests; `proceed/SKILL.md` Step A;
`run_outcome.py` (record and emit `panel`); the workflow's `panelMembers()`.

### #3 Test baseline from main, and targeted test selection

**What.** (1) **Baseline:** a cached `test-baseline.json` keyed by the
`origin/<integrationBranch>` SHA, holding the failing test **IDs** for each suite (pytest
node IDs, `run.sh` check names, lint-skills rule/file pairs). The first REQ that needs
it builds it, once per base SHA, outside the branch (`~/.cache/adlc/`).
`adlc tests diff` prints only **new** failures and **newly passing** tests, so "is this
pre-existing?" becomes a set difference rather than a model re-diffing logs.
(2) **Selection:** Phase 4 and Step C run only the tests mapped to the changed paths
(test files named after their modules, plus a small map for the cross-cutting suites).
The **full** suite runs once, after Step C and before Phase 6, compared with the
baseline.

**Saving.** On REQ-740, about 7 of 8+ full-suite runs become targeted runs (seconds, not
minutes). Model triage of about 3 × 238 pre-existing failures drops to zero. After #1,
this is probably the largest wall-clock saving.

**Gate.** A targeted run can miss a regression in an unmapped test, and a stale baseline
can hide a new failure. *Keep it:* the full suite still runs once as the gate before
Phase 6. A failure counts as pre-existing only if that exact ID fails at the base SHA,
and the baseline is rebuilt when the base moves (#4) or when the helper itself changes.
A branch never writes its own baseline, the LESSON-718 rule `regression-check.sh --base`
already follows. An unmapped changed path falls back to the full suite.

**Files.** New `tools/adlc/test_baseline.py` + `adlc tests` subcommand + tests;
`agents/task-implementer.md` step 7; `proceed/phase-4-implementation.md` step 4;
`proceed/SKILL.md` Step C and a full-suite gate before Phase 6; conventions.md (test
mapping); the `/sprint` runner prompts.

### #4 Keep checking the base: trial-merge after each Phase-4 tier and at Phase 5

**What.** Run the existing `adlc_trial_merge` (it changes nothing in the worktree and
takes about a second) after **each Phase-4 tier** and at **Phase 5 entry**, not only at
Phase 4 entry. Add the missing action: rc=1 against a freshly fetched
`origin/<integrationBranch>` because of **already-merged** work means *rebase now*,
between tiers, then re-run the targeted tests. Today the gate only blocks behind
in-flight REQs. At Step 0, also warn when `git log origin/<base> --since=<spec created>`
touches the paths the tasks list. A moved base re-keys the #3 baseline.

**Saving.** On REQ-740 the sibling-fix conflict would have surfaced before review, not
been rediscovered by three reviewers and then re-verified. More generally, rebases move
from Phase 5/8 (with re-review) to Phase 4 (with targeted tests only).

**Gate.** Nothing is weakened; this adds a check. *Keep it safe:* rebase only between
tiers, never while agents run. Record each resolution in `conflictsResolved`. Phase 8's
trial merge stays authoritative.

**Files.** `proceed/SKILL.md` (Phase 4 gate, Phase 5 prerequisite);
`proceed/phase-4-implementation.md`; `proceed/phase-0-setup.md` item 4;
`partials/trial-merge.md`; the workflow's Phase 4/5.

### #5 Architecture preflight, shared contracts, and a per-tier integration check

**What.** (1) Move the mechanically decidable checks from `/validate` "Validating Tasks"
into `tools/adlc/task_lint.py`: frontmatter, no dependency cycles, dependency IDs exist,
BR/AC → Verification coverage, `repo:` validity, every file covered, ≤3 dependencies,
benign-path stems. `/architect` must run it clean before it returns. `/validate` calls
the same code, so the two cannot drift, and keeps only its *judgement* items.
(2) `/architect` writes a **`## Shared Contracts`** section in `architecture.md`: every
token, enum, schema key, severity scale and CLI flag that more than one task produces or
consumes, spelled exactly. Tasks cite the entries they use, and implementers copy them
verbatim. (3) After each Phase-4 tier, run that tier's targeted tests together (#3) and
grep the new code for tokens missing from Shared Contracts, before later tiers build on
the code.

**Saving.** Phase 3 usually passes on the first attempt (REQ-740 needed 2 attempts and
had 5 blockers), saving one `/validate` cycle (minutes, ~50–100k tokens). The
severity-casing and blocked-reason-token fix-ups are caught between 2 tasks, not 8, and
stop reaching Phase 5 as findings.

**Gate.** None is weakened: Phase 3 still runs `/validate`, and the script exits
non-zero on a blocker, so `/architect` cannot ignore it.

**Files.** New `tools/adlc/task_lint.py` + tests; `architect/SKILL.md`;
`validate/SKILL.md`; the task and architecture templates; `agents/task-implementer.md`;
`proceed/phase-4-implementation.md` (tier loop); the workflow's Phase-4 loop.

### #6 Cheaper models where the work is reading, not judging

**What.** `agents_render.py` already supports per-agent overrides, so these are changes
to the shipped defaults. Use Sonnet for `security-auditor` when the router (#2) finds no
security-sensitive surface, and Opus otherwise. Use Sonnet for the reflector once #1
narrows it to completeness. Set `model: 'haiku'` on every I/O-only workflow leaf: state
reads and writes and run-outcome emits, which run a fixed command and return JSON. Keep
correctness, the arbiter and task-implementer on Opus.

**Saving.** Opus costs several times what Sonnet does per token, so moving 2 of the
panel's 4 Opus seats roughly halves their cost, on top of #1. The Haiku leaves replace
10–15 Opus agent runs per REQ under `/sprint --workflow`.

**Gate.** Lower recall on subtle findings. *Keep it:* the Opus arbiter still judges
every blocking finding, correctness stays on Opus with the full diff, and the
cross-family read adds model diversity. Measure with #1's side-by-side runs.

**Files.** `tools/adlc/agents_render.py` `_SHIPPED_DEFAULTS` + tests; re-rendered
`agents/*.md`; the workflow's I/O leaves; CHANGELOG and docs model table.

### #7 Batch telemetry and state writes: one call per phase boundary

**What.** Replace the ~45–55 single-purpose fences with one **`adlc phase`** call per
transition. That one call does the gate check, appends `phaseHistory`, writes the
phase's R-record and prints the lessons log-line. For example: `adlc phase end 3
--validate-attempts 2` and `adlc phase task-done TASK-004`. The `ADLC_TOOLKIT_ROOT`
resolver moves into the CLI entry point. Under `--workflow`, there is one I/O leaf per
phase, not one per write.

**Saving.** About 30–40 tool round trips per REQ (roughly 3–6 min of turn latency), and
the R1–R5 prose shrinks to one table.

**Gate.** LESSON-012: telemetry is worth having because code writes it at the moment
things happen. *Keep it:* the batched call is still code, it runs at the boundary, and
the emitter still derives every field from state (REQ-648 BR-1). Event-time markers stay
per event, such as the Phase-5 pre-pass `invoked`/`exit` marks. Batch only the records
that are already written at a boundary.

**Files.** `tools/adlc/` (new `phase` subcommand over `run_outcome.py` and
`partials/lessons.sh`); `proceed/phases-telemetry.md`, `phases-state.md`,
`phase-4-implementation.md`, `SKILL.md`; the workflow.

### #8 Measure first: per-phase duration and tokens on the run-outcome line

**What.** `phaseHistory` already timestamps every phase. Have `run_outcome.py emit`
derive `phaseSeconds`, plus the Phase-5 agent token totals where the harness reports
them, and add `check-run-outcomes.sh --cost` (median and p90 per phase).

**Saving.** Nothing directly. It is what lets #1, #2 and #6 be accepted on evidence, and
it lets the next "miserably slow" run be diagnosed from the log. **Gate.** None.

**Files.** `tools/delegate/run_outcome.py`, `check-run-outcomes.sh` + tests;
`proceed/phases-state.md`.

### #9 Smaller instructions, loaded only when needed

**What.** Load `phases-arbiter.md` and `phases-cross-family.md` at Phase 5, not before
Step 0. Give `/wrapup` a short close-out path for `/proceed`. Move the BUG-/LESSON-
history paragraphs out of executable steps into "why" notes.

**Saving.** About 20–40k tokens of standing context per REQ, and fewer compressions and
resume re-reads on long runs.

**Gate.** A run that never loads the arbiter rules could skip them. *Keep it:* the
Phase-6 checks (`arbiter.py`, `cross_family.py check-dispositions`) are code and refuse
to pass without the records. `lint-skills` can check that every "Read X and follow it"
pointer resolves.

**Files.** `proceed/SKILL.md`, `proceed/phases-*.md`, `wrapup/SKILL.md`,
`tools/lint-skills`.

### Not recommended

- **Dropping the arbiter or Step D.** They are what make a decline or a fix
  trustworthy, and they get cheap once #1 shrinks the finding list.
- **An LLM "dedupe before fan-out".** Findings cannot be deduped before they exist; one
  owner per concern (#1) is the real fix. An extra model pass adds cost and removes no
  reads.
- **Skipping the full suite.** It is this repo's only test gate (there is no CI). #3 runs
  it once instead of many times.

---

## 3. Candidates for `/spec` requirements

Recommended order: A (measure), then B and C (largest safe savings), then D, E and F.

These are now drafted as specs: A = REQ-742, B = REQ-743, C = REQ-744, D = REQ-745,
E = REQ-746, F = REQ-747, and the `adlc phase` batch (#7) = REQ-748, under `.adlc/specs/`.

**REQ-A (REQ-742): per-phase cost on the run-outcome line (#8).** `run_outcome.py emit` derives
`phaseSeconds` from `phaseHistory`, adds Phase-5 agent token totals when the harness
reports them, and appends both to the run-outcome line. `check-run-outcomes.sh --cost`
reports median and p90 per phase across REQs. Like every other run-outcome key it is
optional: absent means not recorded, and nothing reads it for control flow. ACs: a state
file without these fields still emits; phases 0–8 give 9 durations; a resumed run does
not count anything twice. Every other REQ here is judged against this baseline.

**REQ-B (REQ-743): test baseline and targeted selection (#3).** Adds `adlc tests baseline|diff`.
The baseline is the failing test IDs for each suite at the `origin/<integrationBranch>`
SHA, stored outside the branch. `diff` runs the suites, or the subset mapped to the
changed paths, and reports only new failures and new passes. `task-implementer` and
Step C use the targeted mode. A new Phase-5 exit gate runs the full suite in diff mode
and blocks on any new failure. BRs: the baseline is keyed by SHA and rebuilt when the
base moves; a branch cannot write its own; an unmapped path falls back to the full
suite; an empty run is a failure (the `/validate` vacuous-run rule).

**REQ-C (REQ-744): diff digest, domain slices, one owner per concern (#1, with #6's reflector and
security model changes).** Phase 5 builds the digest once and dispatches each reviewer
with its slice. The checklists are edited so each concern has one owner, the reflector
becomes the completeness auditor (LESSON-330's BR/AC table), and correctness keeps a
full-diff mandate. The workflow engine gets the same change. Acceptance is empirical:
3–5 recorded REQs are replayed through both panels, and the change is accepted only if
the new panel misses no Critical or must-fix finding the old one found and uses at least
35% fewer tokens. The digest and the dispatched set are kept in state for audit.

**REQ-D (REQ-745): deterministic panel routing (#2).** `panel_route.py` maps changed paths to the
reviewers to dispatch, with a reason for each skip in `verify.panel` and in the PR body.
Unknown paths route to every reviewer, correctness is never skipped, and the lite lane
is unchanged. `check-run-outcomes.sh` counts skips per dimension. It needs a benign-path
obligation: a docs-only diff does skip security, and a diff that touches a fence or a
`.sh` file does not.

**REQ-E (REQ-746): architecture preflight and shared contracts (#5).** `task_lint.py` mechanizes
the `/validate` task checks; `/architect` must run it clean before it returns, and
`/validate` calls the same code. `architecture.md` gains `## Shared Contracts`, which
tasks cite, and a per-tier contract check plus targeted tests run before the next tier.
Success means the median `validateAttempts.phase3` falls from 2 to 1 and orchestrator
fix-up commits in Phase 4 fall too.

**REQ-F (REQ-747): rolling base check (#4).** Trial-merge against a freshly fetched base after
each Phase-4 tier and at Phase-5 entry. A conflict with already-merged work triggers a
rebase, between tiers only, followed by the targeted tests. Step 0 warns when base
commits since the spec was created touch the REQ's files. A moved base re-keys REQ-B's
baseline. Phase 8's trial merge stays authoritative.

**Without a full REQ:** the Haiku I/O leaves (part of #6) and lazy loading of the
Phase-5 companions (#9). The `adlc phase` batch (#7) needs a short `/spec` of its own,
because it touches the REQ-648 BR-1 contract.
