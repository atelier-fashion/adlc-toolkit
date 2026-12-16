---
id: REQ-741
title: "/innovate: competing teams build one validated spec in isolated worktrees, a shared test suite written first eliminates entries, the adversary attacks survivors, and the operator picks the winner to ship"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-15
component: "adlc/innovate"
domain: "adlc"
stack: ["markdown", "claude-skills", "javascript", "dynamic-workflows", "python"]
concerns: ["orchestration", "concurrency", "verify-quality", "cost", "resumability"]
tags: ["innovate", "competing-designs", "bake-off", "worktree", "arbiter", "adversary", "adversarial-review", "dynamic-workflows", "review-panel", "model-diversity", "acceptance-criteria", "benchmarks"]
lane: "full"
lane_reason: "adds a new skill, two agents, a requirement-template section, a /validate rule and a workflow script, far above max_files"
lane_forced: false
---

## Description

`/proceed` builds one design for each spec: the first one `/architect`
produces. For most REQs that is right. For a REQ where the best approach is
genuinely uncertain, such as a new algorithm, a performance-critical path or an
unfamiliar integration, the first design is a single sample, and nothing in the
pipeline ever shows what a different approach would have produced.

`/innovate REQ-xxx` runs a bake-off for one validated spec. Two to four teams
each build the spec in their own worktree, and each team takes a different
**stance** (for example "the smallest change that works" or "the best design
with no constraints"). The teams do not see each other's work, because shared
ideas make them converge. A neutral tester writes the acceptance tests before
any team starts, from the spec's acceptance criteria and the interface the spec
fixes. Entries that fail the tests are eliminated by code, with no model
judging. The adversary attacks each surviving entry, a comparator builds a
scorecard for each one in which every claim cites evidence, and the operator
picks the winner. The winning entry then continues through the normal
`/proceed` Phases 5 to 8, and the losing entries are kept and recorded.

The rule this design rests on is that **the gate exists before the teams do**.
If a model compares finished code with no shared test, the result is a matter
of taste, and the team that wrote the most persuasive summary wins. A suite
written by someone outside the teams, which no team can change, turns the
comparison into evidence. That is what ETHOS #4 (Verify, Don't Trust) asks for.

The teams therefore share one spec and diverge only after it. Teams that each
wrote their own spec would be solving different problems, and no single suite
could judge them. The spec fixes *what* must be true, including the interface
the tests call, and the teams compete on *how*.

The step that attacks each entry depends on REQ-740, which puts the adversary
into the pipeline first. The bake-off also runs Phase 1 as `/proceed` does, so
the shared spec is attacked before any team builds on it.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| InnovationBrief | fixedInterface | string | required: the entry points, signatures, commands or file formats every entry must expose, named precisely enough that one test suite can call all entries |
| InnovationBrief | openAxes | list of string | required, at least one: where entries may differ |
| InnovationBrief | criteria | list of {name, weight, measure} | required, at least one; weights are positive integers; `measure` names a test, a benchmark or a reviewable property |
| InnovationBrief | benchmarks | list of {name, command, direction} | optional; `direction` is `lower-is-better` or `higher-is-better` |
| InnovationBrief | stances | list of Stance | 2 to 4 entries |
| Stance | name | string | slug, unique in the run, `^[a-z][a-z0-9-]{1,30}$`; `gate` is reserved and refused |
| Stance | directive | string | one paragraph the team is given as its brief |
| Gate | branch | string | `innovate/REQ-xxx-<slug>/r<n>/gate`, where `r<n>` is the run's number for this REQ (`r1` for the first `/innovate` run, one more for each later run, BR-15), cut from the REQ branch (`feat/REQ-xxx-<slug>`, made by Phase 0) at its head after Phase 1, so it carries Phase 1's spec fixes and adversary report. It is outside `feat/`, so `/manifest` and the REQ-id checks, which read `feat/REQ-*` branches, never see it |
| Gate | paths | list of path | the acceptance test and benchmark files the tester wrote; no entry may change them |
| Gate | stubs | list of path | the interface stub files the tester wrote (BR-10); not gate paths, and entries are expected to replace them |
| Gate | testCount | integer | the number of acceptance tests in the gate suite, recorded at `gate_built` |
| Entry | stance | string | a Stance name |
| Entry | branch | string | `innovate/REQ-xxx-<slug>/r<n>/<stance>`, cut from the gate commit; outside `feat/` for the same reason |
| Entry | state | enum | `building` / `eliminated` / `surviving` / `winner` / `runner-up` |
| Entry | eliminationReason | enum | closed vocabulary: `build-failed`, `acceptance-failed`, `existing-tests-failed`, `benchmark-failed`, `gate-files-changed`, `no-output`; present only when `state` is `eliminated` |
| Entry | gateResults | object | per-suite pass/fail with counts, and each benchmark's measured value |
| Entry | attack | object | the adversary's verdict and findings against the entry's diff |
| Scorecard | entries | list | per entry: a value for each criterion, each with a citation |
| Scorecard | recommendation | string or `tie` | a Stance name, or `tie` with the names that tie |
| InnovationReport | path | path | `.adlc/specs/REQ-xxx-*/innovation-report.md` |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| innovate_started | the operator confirms the brief and the cost | stances, team count |
| gate_built | the tester commits the suite to the gate branch and the BR-10 check passes | gate paths, stubs, test count |
| gate_refused | the BR-10 check refuses the tester's suite | attempt, the refusal's reasons |
| entry_finished | a team finishes building | stance, head commit |
| entry_eliminated | the mechanical gate fails an entry | stance, eliminationReason |
| winner_picked | the operator picks | stance, `matched`, `overridden` or `no-recommendation` (BR-18) |
| innovate_finished | the winner reaches the end of `/proceed` Phase 8, or the run stops | outcome, per-stance states |

### Permissions

| Action | Roles Allowed |
|--------|---------------|
| confirm the brief and the cost | operator only |
| pick the winner | operator only |
| change gate paths | the tester, on the gate branch only, before any team starts |

## Business Rules

- [ ] BR-1: `/innovate` takes one REQ id, matched against `^REQ-[0-9]{3,6}$` before it touches any path. It refuses, with the reason, a REQ that is cross-repo, a REQ already in flight under `/proceed` or `/sprint`, a REQ whose status is `complete`, and a REQ whose `completedPhases` holds any phase above 1, or whose `currentPhase` is above 2, or whose spec directory already holds `architecture.md` or `tasks/`, unless the state carries BR-3's in-progress mark (a resume, BR-23) or its stopped mark (a new run, BR-15). A REQ on which single-design work has begun, even one whose run crashed and is no longer in flight, would hand the teams a head that already holds one design.
- [ ] BR-2: The steps run in this order: the refusals (BR-1, BR-7's non-interactive check), the brief drafted and confirmed (BR-4, BR-5), Phase 0, the brief committed, Phase 1 (BR-9), the cost confirmation (BR-7), the gate (BR-10), the teams (BR-11). Every refusal of the run happens before Phase 0, so a refused run leaves no worktree, branch or PR behind.
- [ ] BR-3: From Phase 0 until the pick (BR-19), the REQ's `pipeline-state.json` marks an `/innovate` run in progress, and after a stop (BR-15, BR-18) it marks the run stopped, and `/proceed` and every `/sprint` engine treat that mark as in flight, whatever the REQ's status and however long its phase has not moved. Neither starts or resumes the REQ while either mark is there, and each refuses with the reason and the ways forward; only `/innovate` resumes it or clears it. The mark is cleared at BR-19, after the REQ's state records Phases 2 to 4 and before Phase 5 starts, so the winner's `/proceed` run is not refused. During the bake-off the REQ's own state does not advance, and without this mark `/sprint` would read it as a stale run and take the REQ.
- [ ] BR-4: The spec must carry an `## Innovation Brief` section with every required InnovationBrief field. When the section is missing or incomplete, `/innovate` drafts it from the spec and shows the draft to the operator, who confirms or edits it. It is written into `requirement.md` and committed before Phase 1 runs, so `/validate` and the adversary (REQ-740) see it.
- [ ] BR-5: The brief must name a fixed interface. When the spec cannot name one, because the innovation sought *is* the interface (an API shape, a data model, the user experience), `/innovate` refuses and says why: entries with different interfaces cannot share one test suite, and without a shared suite the gate is a model's opinion. A spec like that goes through `/proceed`.
- [ ] BR-6: The requirement template gains an optional, commented `## Innovation Brief` section, like `## Provenance`. A spec without it is valid and unchanged. `/validate` checks the section only when it is present: a named fixed interface, at least one open axis, at least one weighted criterion each with a measure, and between two and four stances.
- [ ] BR-7: Before any team starts, `/innovate` shows the operator the stances, the team count, and a cost estimate in agent runs (each team runs Phases 2 to 4, and the gate, attack and compare steps add to that), and waits for an explicit go-ahead. `/innovate` is interactive only: it cannot be started under `/sprint` or by any non-interactive caller, and it refuses with the reason when it detects one.
- [ ] BR-8: The team count is the number of stances in the confirmed brief, and it must be two to four. `.adlc/config.yml` may set `innovate.teams` (default three), which only sets how many stances a brief drafted under BR-4 gets: the roster's in order, then stances the draft proposes from the spec when the value exceeds the roster. A value outside 2 to 4 is refused rather than clamped, and so is a confirmed brief, the roster replaced or extended, whose stances number outside 2 to 4. The default stances ship with the toolkit as a roster (`minimal`: the smallest change that meets every criterion; `ideal`: the best design if no constraint but the brief applied; `invert`: remove the need for the work, or attack the problem from the opposite end). The brief may replace or extend the roster.
- [ ] BR-9: Phase 0 and Phase 1 run as `/proceed` runs them, including the REQ-740 attack on the spec, before the gate is built. `/innovate` runs every REQ on the full lane: on a spec whose frontmatter says `lane: "lite"`, Phase 0 runs as `/proceed REQ-xxx --full` does (REQ-652 BR-11, `actor: operator`), so no phase is recorded skipped and the REQ-740 attack is never recorded `skipped` / `lite-lane`. A spec that does not pass Phase 1 stops the run under `/proceed`'s existing halt.
- [ ] BR-10: **The gate comes first.** A tester agent that belongs to no team writes the acceptance tests from the spec's acceptance criteria and the fixed interface, plus a harness for each benchmark the brief names. It commits them on the gate branch. No acceptance test may pass against the gate commit, because a test that passes before anything is built tests nothing. A test of behavior the spec says must be preserved is marked as a regression guard and may pass. Because the fixed interface is usually new code, the tester also commits stubs: each entry point of the fixed interface, present with its fixed signature and doing nothing (returning an empty value of its type, or exiting non-zero for a command), recorded as the gate's stubs. Stubs are not gate paths, and entries replace them. A suite that fails only because it cannot load does not satisfy this rule: each acceptance test must reach the stubbed interface and fail an assertion about the behavior it tests. Code decides this by running the suite on the gate commit: an import, collection or load error refuses the gate, and so does any passing acceptance test. A refused gate goes back to the tester with the refusal's reasons, up to three attempts in all; after the third, the run halts for the operator with every attempt's reasons. The operator may have the tester try again (three more attempts), or stop the run as BR-15 describes. An edit to the spec or the brief at this halt reruns Phase 1 (BR-9) and, if the stances changed, the cost confirmation (BR-7), and the gate branch is then cut again from the REQ branch's new head. Teams branch from the gate commit only after it exists.
- [ ] BR-11: Each team gets its own worktree and its own branch cut from the gate commit, and runs `/proceed` Phases 2 to 4 (architect, validate the architecture, implement) under its stance directive. A team's prompts carry no other team's path, branch, design or output. Teams do not message each other. A team never halts the run: where `/proceed` would halt or return `blocked` in Phases 2 to 4 (validation exhausted at Phase 3, a Phase 4 overlap block, a failed task), the team ends, and its entry is eliminated with `build-failed` and the halt's reason recorded. A halt is `build-failed` whatever the branch holds. A team that did not halt but whose dispatch ends with an error or no result, or whose branch has no commit past the gate commit, is eliminated with `no-output`. When a run is resumed with a team still unfinished, `/innovate` asks the operator, for each such team, whether to re-dispatch it from its worktree and state or abandon it; an abandoned team is eliminated with `no-output`.
- [ ] BR-12: A team writes only to its own worktree, its own branch and its own `pipeline-state.json`. That file lives in the team's worktree, under the REQ's spec directory there; `/innovate` writes it before the team is dispatched, from the REQ's state after Phase 1 (Phases 0 and 1 completed, the spec attack done), with `repos[<primary>].path` and `repos[<primary>].worktree` set to the team's worktree, the top-level `branch` and `repos[<primary>].branch` set to the entry branch, no `prNumber` or `prUrl`, and no `innovate` object. Every state write the team's Phases 2 to 4 make resolves to that file, and none resolves to the REQ's own state file. It does not write to the REQ branch, the REQ's state or the REQ's draft PR. In particular, the footprint `/architect` Step 5 publishes to the draft PR (REQ-484) is not published by any team; it is published once, for the winning entry, at BR-19. Until then other REQs' overlap checks see no footprint for this REQ, which is accepted, because the bake-off ships nothing until the pick.
- [ ] BR-13: A team may run the gate suite while it builds. It may not change it. An entry whose diff against the gate commit touches any gate path is eliminated with `gate-files-changed`. The check is a diff, made by code, and does not depend on any harness's hooks, so it holds on every harness.
- [ ] BR-14: **The mechanical gate.** After every team finishes or fails, code runs on each entry, in its own worktree: the gate suite, the target repo's existing test suite as `/proceed` Phase 4 runs it, and each benchmark. Any failure eliminates the entry with a reason from the closed vocabulary; a benchmark that does not run to completion is `benchmark-failed`. Every gate test must run and pass: the count of acceptance tests that passed must equal the gate's recorded test count, and a gate test that is skipped, deselected or not collected counts as `acceptance-failed`, whatever the entry's test configuration says. The existing suite is first run on the gate commit as a baseline: an entry is eliminated with `existing-tests-failed` only for a test that passed on the gate commit and fails on the entry, and a test that fails is run once more, eliminating only when it fails again. No model decides whether an entry passes. Benchmark values are recorded and eliminate nothing on their own.
- [ ] BR-15: When no entry survives the mechanical gate, the run stops. It reports every entry's elimination reason, keeps every branch (BR-20), and ships nothing. Nothing is retried automatically. A stopped run leaves the REQ's status as it was, its state as Phase 1 left it (`completedPhases` [0, 1], `currentPhase` 2), and BR-3's stopped mark, so neither `/sprint` nor `/proceed` takes the REQ by accident. The operator then chooses: `/innovate REQ-xxx` again starts a new run with the next run number, so its branches never collide with the kept ones (the number is kept in the `innovate` object and never reset, `--release` included); the new run reruns Phase 1 when the spec or the brief has changed since the last Phase 1, and otherwise reuses it; or `/innovate REQ-xxx --release` clears the mark, after which `/proceed REQ-xxx` continues the REQ from Phase 2 on the REQ branch.
- [ ] BR-16: **Debate.** The `adversary` agent attacks each surviving entry's diff against the gate commit with its diff lens: a check of every BR's coverage in the diff, plus a correctness attack. Entries are not fixed before the pick, and the attack's findings go into the scorecard.
- [ ] BR-17: **Compare.** A read-only comparator agent, new in this REQ and belonging to no team, builds the scorecard: for each surviving entry, a value for every criterion in the brief, each citing a test result, a benchmark value, an adversary finding or lines of the entry's diff. Code checks every citation before the scorecard is shown, and a value whose citation does not check out is shown as `unverified`. The comparator ranks the surviving entries on each criterion, from its cited values; an entry whose value on a criterion is `unverified` ranks last on that criterion. Code, not the comparator, computes each entry's total, the sum over criteria of the criterion's weight times the number of entries ranked below it, and recommends the entry with the highest total, or declares a tie among the entries that share it. A tie is never broken arbitrarily.
- [ ] BR-18: **Pick.** The operator sees each entry's scorecard, gate results and attack findings side by side and picks the winner. The recommendation is advice, and the operator may pick any surviving entry. The pick is recorded, and so is whether it matched the recommendation: `matched`, `overridden`, or `no-recommendation` after a tie. When one entry survives, the scorecard is still built and the operator still confirms it. The operator may pick no entry: the run then stops as BR-15 describes, keeping every branch and shipping nothing.
- [ ] BR-19: **Ship.** The REQ branch, whose draft PR Phase 0 opened, is fast-forwarded to the winning entry's head; every entry descends from the gate commit, which descends from the REQ branch's Phase 1 head, so this is a fast-forward unless something else has moved the REQ branch since. If it has, `/innovate` stops and asks the operator rather than merging. The REQ's state then records Phases 2, 3 and 4 as completed, each `phaseHistory` entry naming the winning entry and its head, so the Gate Protocol holds at Phase 5 as REQ-652 ADR-5's skipped entries do for the lite lane. The winner's footprint is published to the draft PR (BR-12), and its spec directory's `architecture.md` and tasks become the REQ's. The run then continues at `/proceed` Phase 5, so the winner gets the full review panel, the arbiter, the PR, CI and `/wrapup`, exactly as any REQ does. The winner's attack findings join the Phase 5 consolidation as findings to address.
- [ ] BR-20: **Keep the losers.** Every entry branch, the winner's included, and the gate branch are pushed, and nothing deletes a losing one automatically. `innovation-report.md` records, for every entry: its stance, branch, head commit, state, elimination reason or gate results, its attack findings and its scorecard. The report is committed on the REQ branch after BR-19's fast-forward, on top of the winning entry's head, so the PR carries it; `phaseHistory` names the entry's head as judged, not the report commit. Once every entry branch is pushed, after the pick or a stop, `/innovate` removes the team and gate worktrees; the branches stay. When no entry wins (BR-15, BR-18), the report is committed on the REQ branch, and the draft PR stays open as the record until the operator closes it.
- [ ] BR-21: The run-outcome line (REQ-648) for an `/innovate` run carries an `innovate` object: the stances, each entry's state and elimination reason, the recommendation, the pick, and whether they matched. Over many runs this is the data for telling which stances win for which kinds of REQ.
- [ ] BR-22: Teams run in parallel through the Workflow tool when it is invocable, and otherwise through the Agent tool. Where neither can dispatch subagents, `/innovate` refuses with the reason. It never runs several teams one after another in a single context, because a context that has seen one team's design cannot build an independent second one.
- [ ] BR-23: A run interrupted at any point and resumed does not rebuild a finished entry, rerun a finished gate on an unchanged head, or rerun a finished attack. Run state is kept in `pipeline-state.json` under an `innovate` object, beside the state `/proceed` keeps, so `/status` can show an `/innovate` run. Each operator halt (the brief, the cost, Phase 1's questions, a refused gate, an unfinished team, a moved REQ branch, the pick) is recorded in the `innovate` object under its own key; a resume asks the recorded halt again, and an answer is applied only to the halt that asked (informed by LESSON-959).
- [ ] BR-24: `/innovate` is added to every site that enumerates the toolkit's skills, found by a census over skills, agents, templates, tools and their tests rather than from memory: at least `AGENTS.md`'s skill list (the `<!-- adlc:skills -->` list rendered from `templates/instructions/AGENTS.md`), the README's skill table, and whatever the parity lints check (`manifest-parity`; `sync-surface-parity` for the two new agents and the requirement-template change, which `/init` and `/template-drift` vendor by glob) (informed by LESSON-712). Every suite that reads skill text passes on the final tree (informed by LESSON-742, LESSON-403).

## Acceptance Criteria

- [ ] Dogfood, once: on a fixture spec with a fixed interface and three stances, `/innovate` builds the gate, runs three teams in separate worktrees, and shows a scorecard in which every value carries a citation, checked or marked `unverified`. The run is recorded in the PR. Teams, the adversary and the comparator are models, so the criteria below use recorded replies and fixture branches, not live runs.
- [ ] Given a recorded comparator reply with one citation that does not resolve, that value is shown as `unverified` and the others are shown as checked (BR-17).
- [ ] On the gate commit, before any team builds, no acceptance test passes, and a suite that fails only at import is refused as a gate (BR-10).
- [ ] An entry whose diff changes a gate file is eliminated with `gate-files-changed`, even when every test passes (BR-13).
- [ ] An entry that fails the gate suite is eliminated with `acceptance-failed` and never reaches the adversary or the comparator (BR-14).
- [ ] Given a team whose Phase 3 validation fails three times, its entry is eliminated with `build-failed`, the other teams carry on, and the run does not halt (BR-11).
- [ ] With every entry eliminated, the run stops, ships nothing, keeps every branch and reports each reason (BR-15).
- [ ] A spec whose brief cannot name a fixed interface is refused with the reason before any agent is dispatched (BR-5).
- [ ] Started from a `/sprint` runner, `/innovate` refuses (BR-7).
- [ ] `innovate.teams: 5` is refused, not clamped (BR-8).
- [ ] After the operator picks, the winning branch reaches `/proceed` Phase 5, its draft PR carries `innovation-report.md`, and every losing branch is on the remote (BR-19, BR-20).
- [ ] No team's dispatch prompt contains another team's worktree path or branch name (BR-11).
- [ ] Interrupting a run after two of three entries finish, then resuming it, builds only the third (BR-23).
- [ ] While a bake-off is between Phase 1 and the pick, `/sprint all` excludes the REQ and `/proceed REQ-xxx` refuses it, however long since its phase last moved (BR-3).
- [ ] No team's run writes to the REQ's draft PR, and after the pick the PR carries exactly the winner's footprint (BR-12, BR-19).
- [ ] After the pick, the REQ's state passes the Gate Protocol check at Phase 5 with Phases 2 to 4 attributed to the winning entry (BR-19).
- [ ] When the operator picks no entry, nothing ships and every branch is kept (BR-18).
- [ ] `/status` shows a bake-off in progress, with each entry's state (BR-23).
- [ ] A spec without `## Innovation Brief` passes `/validate` exactly as before, and a spec with an incomplete brief fails `/validate` naming the missing fields (BR-6).
- [ ] The run-outcome line carries the `innovate` object (BR-21).
- [ ] On a fixture whose fixed interface is a new Python function, the gate commit carries its stub, every acceptance test fails an assertion rather than an import, and an entry that replaces the stub is not eliminated with `gate-files-changed` (BR-10, BR-13).
- [ ] Given three refused gate attempts, the run halts for the operator with each attempt's reasons, and no team is dispatched (BR-10).
- [ ] Two teams running Phases 2 to 4 at once each write only their own state file, and no key of the REQ's state file outside the `innovate` object changes until the pick (BR-12).
- [ ] An entry whose test configuration skips or deselects a gate test is eliminated with `acceptance-failed` (BR-14).
- [ ] A test that already fails on the gate commit eliminates no entry, and a test that fails once on an entry and passes when run again eliminates nothing (BR-14).
- [ ] After a stop, `/proceed REQ-xxx` refuses the REQ until `/innovate REQ-xxx --release`, and a second `/innovate` run uses `r2` branch names (BR-3, BR-15).
- [ ] A REQ whose state records Phase 4 in progress from an earlier `/proceed` run is refused (BR-1).
- [ ] With `innovate.teams: 4` and a confirmed brief of three stances, three teams run; a confirmed brief of five stances is refused (BR-8).
- [ ] Given recorded comparator ranks whose top weighted totals are equal, the scorecard declares a tie and recommends no entry (BR-17).
- [ ] After the pick, no team or gate worktree remains on disk, and every entry branch is on the remote (BR-20).
- [ ] Given a spec with `lane: "lite"`, `/innovate` runs Phase 1 including the adversary's spec attack, and the REQ's state records no phase as skipped (BR-9).
- [ ] After the winner merges, no gate or entry branch makes `/manifest` list the REQ as in flight (BR-20).
- [ ] Given a run halted at the cost confirmation, a resume answered with the pick's answer is refused, and the cost halt is asked again (BR-23).
- [ ] On a harness with no subagent dispatch, `/innovate` refuses rather than running teams one after another in a single context (BR-22).

## External Dependencies

- REQ-740 (the adversary in the pipeline). `/innovate` reuses its Phase 1 step and its adversary dispatch.
- The Workflow tool, where present. It is research-preview and plan-gated, so the Agent tool path is required, not a fallback that may lapse.

## Assumptions

- Most REQs do not need a bake-off. A run costs about the team count times Phases 2 to 4, plus the tester, one attack per surviving entry and the comparator. `/innovate` is therefore a separate, opt-in skill rather than a flag `/proceed` might be tempted to turn on by default.
- Copies of the same model given the same context tend toward the same design. The stance directives are the main counter-measure in this REQ. Whether three stances actually produce three materially different entries is unmeasured, and BR-21's data is what will show it.
- Isolation between teams (BR-11) is enforced by what each team is given, not by a sandbox. A team could in principle read another worktree on disk. That is accepted in this REQ, because the teams are cooperating agents of one operator, not adversaries.
- A spec's acceptance criteria are usually written as behavior an outside test can check. Where one is not (a criterion about readability, say), the tester records it as not mechanically testable and it reaches the comparator as a reviewable property, not a gate.

## Open Questions

- [ ] Should one team run on a model from another family (the REQ-722 cross-family route) to make the entries more different? This REQ leaves the teams on the session's model family; a later REQ can add it once BR-21's data shows whether the stances alone are enough.
- [ ] Should `/spec --innovate` add a cheap concept round before any spec is written, with competing solution concepts, an attack on each and an operator pick, whose losing concepts seed the stances? This REQ leaves it out: the bake-off is where the gate is real, so it ships first.

## Out of Scope

- Bake-offs where the interface itself is under competition (BR-5).
- Cross-repo REQs (BR-1).
- Running `/innovate` unattended, under `/sprint` or under the exec engine (BR-7).
- Merging ideas from losing entries into the winner. A good idea from a losing entry becomes a follow-up REQ, built and gated on its own.
- Teams messaging each other or sharing a task list during the build.
- A `/swarm` skill for convergent problem-solving, such as several agents chasing one bug's competing root causes. That is a separate idea, possibly `/bugfix --swarm`, for its own REQ.

## Retrieved Context

- REQ-474 (spec, score 14): Re-platform /sprint orchestration onto Claude Code Dynamic Workflows
- REQ-723 (spec, score 10): A separate arbiter adjudicates Phase-5 findings on evidence, so the session that must fix them no longer decides which are real
- REQ-659 (spec, score 9): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge gate, and performs every one-way move itself after `/sprint approve`
- REQ-722 (spec, score 8): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can silently drop
- REQ-652 (spec, score 8): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and escalates when the diff says otherwise
- REQ-484 (spec, score 8): Cross-repo footprint publishing — per-repo attribution from tasks, published to each touched repo's draft PR
- REQ-485 (spec, score 8): Auto-rebase and resume a blocked REQ after its blocker merges (/sprint self-healing serialization)
- REQ-483 (spec, score 8): Hard ordering enforcement for concurrent ADLC REQs — draft-PR-early, file footprint, deterministic serialize/halt
- REQ-647 (spec, score 7): Lessons reach every pipeline phase: per-task retrieval in /proceed Phase 4, the full Phase 5 panel, /bugfix Analyze, and the sprint workflow engine
- LESSON-712 (lesson, score 7): A rule phrased 'whoever performs X owns Y' reaches only the sites you edit — take a census of every X site when you write it, and keep the evidence Y will need
- BUG-249 (bug, score 7): Neither sprint engine's orchestrator-owned Phase 8 runs the Step 8b close-out: the workflow engine never does, and the legacy orchestrator skips it for cross-repo and fallback merges — no lessons, status stays approved, terminal record never written
- LESSON-403 (lesson, score 7): Hand-maintained counts and enumerations in shared registry files are sprint conflict magnets — derive them from the registry, and expect parallel REQs that extend the same extensibility point to race at merge
- LESSON-732 (lesson, score 6): Concurrent sprint runners share one session scratchpad — a fixed log filename there is a race, so name every scratch file by REQ before you read a verdict from it
- LESSON-742 (lesson, score 6): A skill-text edit is input to the harnesses that parse skill text — a clean lint is not the gate; run partials/tests/run.sh on the final tree
- REQ-670 (spec, score 6): Hugging Face Space that turns pasted notes into a draft ADLC requirement and gap list, using the visitor's own Anthropic API key
