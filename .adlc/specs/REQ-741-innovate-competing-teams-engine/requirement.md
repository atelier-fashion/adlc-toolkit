---
id: REQ-741
title: "/innovate: competing teams build one validated spec in isolated worktrees, a shared test suite written first eliminates entries, the adversary attacks survivors, and the operator picks the winner to ship"
status: draft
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
| Stance | name | string | slug, unique in the run, `^[a-z][a-z0-9-]{1,30}$` |
| Stance | directive | string | one paragraph the team is given as its brief |
| Gate | branch | string | `<REQ branch>-innovate-gate`, cut from the REQ branch (`feat/REQ-xxx-<slug>`, made by Phase 0) at its head after Phase 1, so it carries Phase 1's spec fixes and adversary report |
| Gate | paths | list of path | the acceptance test and benchmark files the tester wrote; no entry may change them |
| Entry | stance | string | a Stance name |
| Entry | branch | string | `<REQ branch>-innovate-<stance>`, cut from the gate commit |
| Entry | state | enum | `building` / `eliminated` / `surviving` / `winner` / `runner-up` |
| Entry | eliminationReason | enum | closed vocabulary: `build-failed`, `acceptance-failed`, `project-gates-failed`, `gate-files-changed`, `no-output`; present only when `state` is `eliminated` |
| Entry | gateResults | object | per-suite pass/fail with counts, and each benchmark's measured value |
| Entry | attack | object | the adversary's verdict and findings against the entry's diff |
| Scorecard | entries | list | per entry: a value for each criterion, each with a citation |
| Scorecard | recommendation | string or `tie` | a Stance name, or `tie` with the names that tie |
| InnovationReport | path | path | `.adlc/specs/REQ-xxx-*/innovation-report.md` |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| innovate_started | the operator confirms the brief and the cost | stances, team count |
| gate_built | the tester commits the suite to the gate branch | gate paths, test count |
| entry_finished | a team finishes building | stance, head commit |
| entry_eliminated | the mechanical gate fails an entry | stance, eliminationReason |
| winner_picked | the operator picks | stance, whether it matched the recommendation |
| innovate_finished | the winner reaches the end of `/proceed` Phase 8, or the run stops | outcome, per-stance states |

### Permissions

| Action | Roles Allowed |
|--------|---------------|
| confirm the brief and the cost | operator only |
| pick the winner | operator only |
| change gate paths | the tester, on the gate branch only, before any team starts |

## Business Rules

- [ ] BR-1: `/innovate` takes one REQ id, matched against `^REQ-[0-9]{3,6}$` before it touches any path. It refuses, with the reason, a REQ that is cross-repo, a REQ already in flight under `/proceed` or `/sprint`, and a REQ whose status is `complete`.
- [ ] BR-2: The spec must carry an `## Innovation Brief` section with every required InnovationBrief field. When the section is missing or incomplete, `/innovate` drafts it from the spec and shows the draft to the operator, who confirms or edits it. It is written into `requirement.md` and committed before Phase 1 runs, so `/validate` and the adversary (REQ-740) see it.
- [ ] BR-3: The brief must name a fixed interface. When the spec cannot name one, because the innovation sought *is* the interface (an API shape, a data model, the user experience), `/innovate` refuses and says why: entries with different interfaces cannot share one test suite, and without a shared suite the gate is a model's opinion. A spec like that goes through `/proceed`.
- [ ] BR-4: The requirement template gains an optional, commented `## Innovation Brief` section, like `## Provenance`. A spec without it is valid and unchanged. `/validate` checks the section only when it is present: a named fixed interface, at least one open axis, at least one weighted criterion each with a measure, and between two and four stances.
- [ ] BR-5: Before any team starts, `/innovate` shows the operator the stances, the team count, and a cost estimate in agent runs (each team runs Phases 2 to 4, and the gate, attack and compare steps add to that), and waits for an explicit go-ahead. `/innovate` is interactive only: it cannot be started under `/sprint` or by any non-interactive caller, and it refuses with the reason when it detects one.
- [ ] BR-6: The team count is two to four. The default is three, `.adlc/config.yml` may set `innovate.teams`, and a value outside 2 to 4 is refused rather than clamped. The default stances ship with the toolkit as a roster (`minimal`: the smallest change that meets every criterion; `ideal`: the best design if no constraint but the brief applied; `invert`: remove the need for the work, or attack the problem from the opposite end). The brief may replace or extend the roster.
- [ ] BR-7: Phase 0 and Phase 1 run as `/proceed` runs them, including the REQ-740 attack on the spec, before the gate is built. A spec that does not pass Phase 1 stops the run under `/proceed`'s existing halt.
- [ ] BR-8: **The gate comes first.** A tester agent that belongs to no team writes the acceptance tests from the spec's acceptance criteria and the fixed interface, plus a harness for each benchmark the brief names. It commits them on the gate branch, and the suite must fail against the unchanged tree, because a suite that passes before anything is built tests nothing. Teams branch from the gate commit only after it exists.
- [ ] BR-9: Each team gets its own worktree and its own branch cut from the gate commit, and runs `/proceed` Phases 2 to 4 (architect, validate the architecture, implement) under its stance directive. A team's prompts carry no other team's path, branch, design or output. Teams do not message each other.
- [ ] BR-10: A team may run the gate suite while it builds. It may not change it. An entry whose diff against the gate commit touches any gate path is eliminated with `gate-files-changed`. The check is a diff, made by code, and does not depend on any harness's hooks, so it holds on every harness.
- [ ] BR-11: **The mechanical gate.** After every team finishes or fails, code runs on each entry, in its own worktree: the gate suite, the project's existing tests and lint (the same gates `/proceed` Phase 4 runs), and each benchmark. Any failure eliminates the entry with a reason from the closed vocabulary. No model decides whether an entry passes. Benchmark values are recorded and eliminate nothing on their own.
- [ ] BR-12: When no entry survives the mechanical gate, the run stops. It reports every entry's elimination reason, keeps every branch (BR-17), and ships nothing. Nothing is retried automatically.
- [ ] BR-13: **Debate.** The `adversary` agent attacks each surviving entry's diff against the gate commit with its diff lens: a check of every BR's coverage in the diff, plus a correctness attack. Entries are not fixed before the pick, and the attack's findings go into the scorecard.
- [ ] BR-14: **Compare.** A read-only comparator agent, new in this REQ and belonging to no team, builds the scorecard: for each surviving entry, a value for every criterion in the brief, each citing a test result, a benchmark value, an adversary finding or lines of the entry's diff. Code checks every citation before the scorecard is shown, and a value whose citation does not check out is shown as `unverified`. The comparator recommends one entry or declares a tie, and never breaks a tie arbitrarily.
- [ ] BR-15: **Pick.** The operator sees each entry's scorecard, gate results and attack findings side by side and picks the winner. The recommendation is advice, and the operator may pick any surviving entry. The pick is recorded, and so is whether it matched the recommendation.
- [ ] BR-16: **Ship.** The REQ branch, whose draft PR Phase 0 opened, is fast-forwarded to the winning entry's head; this is always a fast-forward, because every entry descends from the gate commit, which descends from the REQ branch. The run then continues at `/proceed` Phase 5, so the winner gets the full review panel, the arbiter, the PR, CI and `/wrapup`, exactly as any REQ does. The winner's attack findings join the Phase 5 consolidation as findings to address.
- [ ] BR-17: **Keep the losers.** Every entry branch that did not win is pushed, and nothing deletes it automatically. `innovation-report.md` records, for every entry: its stance, branch, head commit, state, elimination reason or gate results, its attack findings and its scorecard. The report is committed on the winning branch, so the PR carries it.
- [ ] BR-18: The run-outcome line (REQ-648) for an `/innovate` run carries an `innovate` object: the stances, each entry's state and elimination reason, the recommendation, the pick, and whether they matched. Over many runs this is the data for telling which stances win for which kinds of REQ.
- [ ] BR-19: Teams run in parallel through the Workflow tool when it is invocable, and otherwise through the Agent tool. Where neither can dispatch subagents, `/innovate` refuses with the reason. It never runs several teams one after another in a single context, because a context that has seen one team's design cannot build an independent second one.
- [ ] BR-20: A run interrupted at any point and resumed does not rebuild a finished entry, rerun a finished gate on an unchanged head, or rerun a finished attack. Run state is kept in `pipeline-state.json` under an `innovate` object, beside the state `/proceed` keeps, so `/status` can show an `/innovate` run.
- [ ] BR-21: `/innovate` is added to `AGENTS.md`'s skill list, to the README's skill table, and to every place the toolkit lists its skills for a harness to render, so every harness that renders skills sees it. Every suite that reads skill text passes on the final tree (informed by LESSON-742, LESSON-403).

## Acceptance Criteria

- [ ] On a fixture spec with a fixed interface and three stances, `/innovate` builds the gate, runs three teams in separate worktrees, and shows a scorecard whose every value carries a citation that checks out.
- [ ] The gate suite fails on the gate commit before any team builds (BR-8).
- [ ] An entry whose diff changes a gate file is eliminated with `gate-files-changed`, even when every test passes (BR-10).
- [ ] An entry that fails the gate suite is eliminated with `acceptance-failed` and never reaches the adversary or the comparator (BR-11).
- [ ] With every entry eliminated, the run stops, ships nothing, keeps every branch and reports each reason (BR-12).
- [ ] A spec whose brief cannot name a fixed interface is refused with the reason before any agent is dispatched (BR-3).
- [ ] Started from a `/sprint` runner, `/innovate` refuses (BR-5).
- [ ] `innovate.teams: 5` is refused, not clamped (BR-6).
- [ ] After the operator picks, the winning branch reaches `/proceed` Phase 5, its draft PR carries `innovation-report.md`, and every losing branch is on the remote (BR-16, BR-17).
- [ ] No team's dispatch prompt contains another team's worktree path or branch name (BR-9).
- [ ] Interrupting a run after two of three entries finish, then resuming it, builds only the third (BR-20).
- [ ] A spec without `## Innovation Brief` passes `/validate` exactly as before, and a spec with an incomplete brief fails `/validate` naming the missing fields (BR-4).
- [ ] The run-outcome line carries the `innovate` object (BR-18).
- [ ] On a harness with no subagent dispatch, `/innovate` refuses rather than running teams one after another in a single context (BR-19).

## External Dependencies

- REQ-740 (the adversary in the pipeline). `/innovate` reuses its Phase 1 step and its adversary dispatch.
- The Workflow tool, where present. It is research-preview and plan-gated, so the Agent tool path is required, not a fallback that may lapse.

## Assumptions

- Most REQs do not need a bake-off. A run costs about the team count times Phases 2 to 4, plus the tester, one attack per surviving entry and the comparator. `/innovate` is therefore a separate, opt-in skill rather than a flag `/proceed` might be tempted to turn on by default.
- Copies of the same model given the same context tend toward the same design. The stance directives are the main counter-measure in this REQ. Whether three stances actually produce three materially different entries is unmeasured, and BR-18's data is what will show it.
- Isolation between teams (BR-9) is enforced by what each team is given, not by a sandbox. A team could in principle read another worktree on disk. That is accepted in this REQ, because the teams are cooperating agents of one operator, not adversaries.
- A spec's acceptance criteria are usually written as behavior an outside test can check. Where one is not (a criterion about readability, say), the tester records it as not mechanically testable and it reaches the comparator as a reviewable property, not a gate.

## Open Questions

- [ ] Should one team run on a model from another family (the REQ-722 cross-family route) to make the entries more different? This REQ leaves the teams on the session's model family; a later REQ can add it once BR-18's data shows whether the stances alone are enough.
- [ ] Should `/spec --innovate` add a cheap concept round before any spec is written, with competing solution concepts, an attack on each and an operator pick, whose losing concepts seed the stances? This REQ leaves it out: the bake-off is where the gate is real, so it ships first.

## Out of Scope

- Bake-offs where the interface itself is under competition (BR-3).
- Cross-repo REQs (BR-1).
- Running `/innovate` unattended, under `/sprint` or under the exec engine (BR-5).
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
