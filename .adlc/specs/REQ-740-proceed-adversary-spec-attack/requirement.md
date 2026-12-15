---
id: REQ-740
title: "/proceed attacks every validated spec with the adversary before architecture, and every engine that runs the pipeline does the same"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-15
component: "adlc/proceed"
domain: "adlc"
stack: ["markdown", "claude-skills", "javascript", "python"]
concerns: ["correctness", "verify-quality", "verification", "false-positive", "unattended", "orchestration"]
tags: ["adversary", "adversarial-review", "spec-review", "omissions", "phase-1", "arbiter", "validate", "dynamic-workflows", "exec-engine", "review-panel"]
lane: "full"
lane_reason: "footprint is far above max_files: proceed/SKILL.md, its Phase 1 companion, the workflow engine, the exec prompt build, the arbiter tool, run-outcome telemetry and the PR body renderer all change"
lane_forced: false
---

## Description

`/adversary` (REQ-517) attacks an artifact on the assumption that it is wrong,
and reports only the findings that survive its own attempts to refute them. Its
spec lens looks for what a spec leaves out, which is the gap `/validate` and the
Phase 5 panel do not cover. `/validate` is a pass/fail checklist: it confirms that
the sections are present and the rules are testable, but it does not try to break
the spec. The Phase 5 panel looks at code, which is too late for a rule the spec
never stated. REQ-517 deliberately left wiring the skill into `/proceed` and
`/sprint` as a follow-up "if v1 proves useful".

It has proved useful. It has been run by hand four times, and every run
returned `found problems`. Three runs attacked a spec before architecture
(REQ-593, REQ-594 and REQ-595), and between them one critical, six major and
three minor findings survived self-refutation. REQ-593's critical finding was
that its BR-2 extracted the wrong field with the wrong pattern. The fourth run (REQ-603, its third pass) attacked the
finished implementation diff with the spec as the governing reference, and one
critical and nine major findings survived. No automated step in the pipeline
makes these runs today, so the attack happens only when the maintainer
remembers to ask for it.

This REQ makes the attack a step of the pipeline. After `/validate` approves a
spec in Phase 1, the `adversary` agent attacks it with the spec lens, and the
pipeline fixes what survives before Phase 2 designs anything. A missing rule
costs least to fix in the spec (ETHOS #1), so the step goes there. It also has to
run on every engine that runs the pipeline. A step that runs under `/proceed`
but not under `/sprint --workflow` or `/sprint --exec` holds only where it was
written (informed by LESSON-712).

The step is also the first automated use of the adversary, which REQ-741 (the
innovation engine) depends on for its Debate step. Shipping it on its own first
means REQ-741 reuses a step with a track record instead of introducing one.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| SpecAttack | status | enum | `ran` / `skipped`; always recorded, never absent once Phase 1 completes |
| SpecAttack | skipReason | enum | closed vocabulary: `disabled-by-config`, `lite-lane`, `invalid-output`; present only when `status` is `skipped` |
| SpecAttack | verdict | enum | `found problems` / `could not find a problem`, as the adversary reports it |
| SpecAttack | findings | list of AttackFinding | empty when the verdict is `could not find a problem` |
| SpecAttack | coverage | object | the adversary's coverage statement: lenses run, lenses skipped with reasons, and every numbered BR and AC marked attacked or not attacked |
| SpecAttack | report | path | `.adlc/specs/REQ-xxx-*/adversary-report.md` |
| AttackFinding | ref | string | `A1`, `A2`, … unique within the attack |
| AttackFinding | severity | enum | `critical` / `major` / `minor` |
| AttackFinding | confidence | enum | `high` / `medium` / `low` |
| AttackFinding | breakScenario | string | required |
| AttackFinding | refutationAttempt | string | required |
| AttackFinding | disposition | enum | `fixed` / `declined` / `deferred` / `open-question` |
| AttackFinding | dispositionNote | string | required for every disposition except `fixed`; for `fixed`, the spec section that changed |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| spec_attack_ran | the adversary returns its report in Phase 1 | verdict, finding counts by severity, coverage |
| spec_attack_skipped | Phase 1 completes without an attack | skipReason |
| spec_attack_fixed | the fix pass finishes and `/validate` approves the fixed spec | counts by disposition |

## Business Rules

- [ ] BR-1: On the full lane, Phase 1 runs the attack after `/validate` returns APPROVED and before the spec is marked `approved` and Phase 2 starts. The attack is the `adversary` agent (`agents/adversary.md`) with the spec lens, run against the REQ's `requirement.md` in the worktree. `/validate` runs first because it is cheaper and catches structural gaps the adversary would otherwise spend findings on.
- [ ] BR-2: The attack is part of Phase 1. It is not a new phase: phase numbers, the Gate Protocol's `currentPhase` values, `/status`'s phase column and the run-outcome `phase` field keep their current meaning. A run resumed after compaction can tell from state whether the attack has run, so it neither repeats a finished attack nor skips an unfinished one.
- [ ] BR-3: Every `critical` and `major` finding must be fixed in the spec, declined with an arbiter verdict, or turned into an open question (BR-5). A `minor` finding may be fixed or deferred. A deferral is recorded with a one-line reason, and nothing else is required.
- [ ] BR-4: The session that fixes the spec cannot decline a `critical` or `major` finding on its own judgment. A proposed decline goes to the `arbiter` agent, and only a `refuted` verdict allows `declined`; any other verdict means the finding is fixed. This is the rule REQ-723 set for Phase 5 findings, applied here to spec findings, and the arbiter's evidence for a refutation must cite lines it read in the spec or the files the spec names. Every other REQ-723 rule applies unchanged: an arbiter that is skipped for any reason, subagent mode included, declines nothing, so every `critical` and `major` finding is fixed; and on a solo run, a fixer convinced an `upheld` verdict is wrong stops at legitimate halt #5 (informed by REQ-723).
- [ ] BR-5: A finding whose fix needs a decision only the operator can make, such as a product choice the spec leaves open, gets the disposition `open-question`. It is written into the spec's `## Open Questions`, verbatim from the finding's break scenario. On a solo run, `open-question` findings halt the run under legitimate halt #2, the questions halt that the reflector raises in Phase 5 today, extended here to Phase 1: they are shown as a numbered list, and the run waits. The Autonomous Execution Contract still has exactly five halts. A `/sprint` runner or an exec run has no operator, so it returns its existing `blocked` terminal with the questions as the blocker. On every engine, the operator's answer resumes the run: the answer is written into the spec in place of the open question, and the spec goes through BR-6's re-validation.
- [ ] BR-6: After the fix pass, the fixed spec goes back through `/validate` in a new loop of up to three attempts. It does not inherit the attempts the spec used before the attack. Each attempt is recorded as R2 telemetry is today, with attempt numbers continuing from the last pre-attack attempt so a run's numbers never repeat, and a third failure in the new loop is legitimate halt #1 as it is today. When the fix pass changed nothing, `/validate` does not run again. A fix pass is new text and can break a rule that passed before (informed by LESSON-906). The adversary does not attack the fixed spec a second time in this REQ.
- [ ] BR-7: The attack runs once per REQ per lane entry. On the lite lane it does not run, and the attack is recorded as `skipped` with `lite-lane`, because Phases 1 to 3 are skipped there (informed by REQ-652). When a lite REQ escalates to the full lane and resumes at Phase 1, the attack runs.
- [ ] BR-8: `.adlc/config.yml` may turn the step off with `proceed.adversary.spec: false`. The default, with the key absent or the file absent, is on. When off, the attack is recorded as `skipped` with `disabled-by-config`. The skill reads the key with the file tool, never with a shell YAML parse.
- [ ] BR-9: A skipped attack is always recorded. Every run that completes Phase 1 has a `SpecAttack` record in `pipeline-state.json` with `status` `ran` or `skipped`, so a missing attack is visible rather than silent (informed by LESSON-712). An adversary reply that cannot be read as findings is recorded `skipped` with `invalid-output`, and the run continues, as REQ-722 and REQ-723 record theirs (amended at architecture, ADR-3).
- [ ] BR-10: The orchestrating session writes the adversary's report, from the agent's reply, to `.adlc/specs/REQ-xxx-*/adversary-report.md`, and commits it on the REQ branch with the spec fixes, so the PR carries it. When a report from a manual `/adversary` run is already there, the pipeline's report replaces it; the earlier report stays in git history. Each finding's disposition and note are added to the report after the fix pass.
- [ ] BR-11: The PR body carries an `## Adversary` section rendered from the state record: verdict, counts by severity and by disposition, and one line for each finding that was not `fixed`. A skipped attack renders as one line naming the skip reason. The run-outcome line (REQ-648) carries an `adversary` object of counts.
- [ ] BR-12: The step runs on every engine that runs the pipeline: `/proceed` solo (main mode), `/proceed` as a `pipeline-runner` under the legacy `/sprint` engine (subagent mode), the `/sprint --workflow` engine, and the `/sprint --exec` engine. A census of every site that runs Phase 1 is part of the change, and each site either runs the step or is recorded in the architecture as not applicable, with the reason (informed by LESSON-712).
- [ ] BR-13: Where subagents can be dispatched, the adversary runs as its own agent, under the bare or `adlc:`-prefixed name the Agent tool lists. Where they cannot (subagent mode, or a harness without subagents), the session runs the adversary checklist inline from `.adlc/agents/adversary.md`, falling back to the toolkit copy, as `/adversary` Step 3 already allows. Running it inline is allowed here, unlike for the arbiter, because the session attacking the spec did not write it.
- [ ] BR-14: The attack is read-only. The `adversary` agent writes no file, the spec included: the orchestrating session writes its report (BR-10), and only the fix pass edits `requirement.md`. This holds when the checklist runs inline too (BR-13).
- [ ] BR-15: Every suite that reads the edited skill text passes on the final tree: `tools/lint-skills`, `partials/tests/run.sh`, the workflow engine's tests and `tools/adlc/tests`, including the exec prompt build's anchored excisions and the fence census (informed by LESSON-742).

## Acceptance Criteria

- [ ] Dogfood, once: a full-lane `/proceed` run on a fixture spec with a deliberately omitted rule (its BRs never say who may perform its one destructive action) produces an `adversary-report.md` with a finding naming the omission, and the spec on the branch gains a rule, or an open question, for it before Phase 2 starts. The run is recorded in the PR. The adversary is a model, so this criterion is evidence that the step works end to end; the criteria below that test recording, dispositions and halts use recorded adversary replies, not live ones.
- [ ] Given a recorded adversary reply whose verdict is `could not find a problem`, the step records that verdict, makes no spec edits, does not run `/validate` again, and reaches Phase 2, and the `## Adversary` PR section says so (BR-6, BR-11).
- [ ] A proposed decline of a `major` finding with no arbiter `refuted` verdict is refused, and the finding is fixed instead (BR-4).
- [ ] In subagent mode, where the arbiter is skipped, a proposed decline of a `major` finding is refused and the finding is fixed, and the run does not halt (BR-4).
- [ ] A spec that needed three `/validate` attempts before the attack, and whose fix pass then changes it, gets up to three more attempts, numbered 4 to 6 in its R2 records (BR-6).
- [ ] Given a recorded reply with one finding marked `open-question`, a solo run halts the run under halt #2 with the question shown verbatim, and the contract still lists five halts; under `/sprint --workflow` the same input returns a `blocked` terminal carrying the question (BR-5).
- [ ] A lite-lane run records the attack as `skipped`/`lite-lane`; the same REQ after escalation records `ran` (BR-7).
- [ ] With `proceed.adversary.spec: false`, the attack is recorded as `skipped`/`disabled-by-config`, and the PR body's `## Adversary` section says so in one line (BR-8, BR-11).
- [ ] Interrupting a run after the attack and before the fix pass, then resuming it, does not dispatch the adversary a second time (BR-2).
- [ ] `pipeline-state.json` holds a `SpecAttack` record for every run that completed Phase 1, on every engine (BR-9, BR-12).
- [ ] The run-outcome line for a completed run carries `adversary` counts (BR-11).
- [ ] The architecture's census lists every site that runs Phase 1, and the change touches each one or records why it does not apply (BR-12).
- [ ] All suites named in BR-15 pass on the final tree.

## External Dependencies

- None. The `adversary` and `arbiter` agents, `/validate`, the workflow engine and the exec engine already exist.

## Assumptions

- The attack costs one reviewer-tier agent run per full-lane REQ, plus at most one arbiter run when a decline is proposed. That is small next to the six-agent Phase 5 panel, so the step defaults to on.
- `tools/delegate/arbiter.py`'s evidence check can be pointed at spec findings, whose citations are lines in markdown files rather than code. If it cannot, the architecture extends it rather than letting spec declines through unchecked.
- Three spec attacks are a small sample, all on REQs about the toolkit itself. Whether consumer projects' specs see the same hit rate is unmeasured; the run-outcome counts (BR-11) are what will measure it.
- REQ ids 740 and 741 were allocated without a remote reservation, because this session could not push to the reservation namespace. On 2026-12-15 the remote's highest REQ reservation was `req/739`, so both were free then. Verify before the PR.

## Open Questions

- [ ] Should a later REQ also attack the architecture and task breakdown after Phase 3 (the adversary's plan lens), and the diff in Phase 5 (its diff lens)? This REQ leaves both out. There is no run of the plan lens yet. The diff lens has one run, REQ-603's, which found one critical and nine major problems in a finished diff, so a Phase 5 attack has evidence behind it. But Phase 5 already runs six reviewers, the cross-family reviewer and the arbiter, so where an attack fits there, and what it replaces, is a design question of its own.

## Out of Scope

- Attacking the architecture, the tasks or the diff. See Open Questions.
- A second adversary pass over the fixed spec.
- Changing the adversary's own protocol, lenses or report schema (`adversary/SKILL.md`, `agents/adversary.md`).
- Running the attack from `/spec` at authoring time.
- The innovation engine (REQ-741).

## Retrieved Context

- REQ-723 (spec, score 15): A separate arbiter adjudicates Phase-5 findings on evidence, so the session that must fix them no longer decides which are real
- REQ-722 (spec, score 13): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can silently drop
- LESSON-751 (lesson, score 11): A spec's measured figures go stale while sibling REQs land — re-measure at Phase 1, and treat any rule conditioned on a measurement as void once the measurement no longer holds
- REQ-647 (spec, score 11): Lessons reach every pipeline phase: per-task retrieval in /proceed Phase 4, the full Phase 5 panel, /bugfix Analyze, and the sprint workflow engine
- REQ-659 (spec, score 10): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge gate, and performs every one-way move itself after `/sprint approve`
- LESSON-934 (lesson, score 10): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: confirm it against that repo's own remote before acting on it
- REQ-726 (spec, score 9): On Codex an exec session's own work stays inside the sandbox and works there, the fence runner is the one way out, and every line the harness refused or contained is recorded and shown
- REQ-720 (spec, score 9): A blocked exec run is answered with a one-time token from the operator's dashboard, and a dispatch whose caller the kernel cannot name is refused
- BUG-299 (bug, score 9): The Phase-5 delegate pre-pass disagrees with itself in four places: a local-main diff base, a temp file the fence never makes, a gateReason enum short of two reasons, and two names for a redaction failure
- LESSON-906 (lesson, score 9): A fix pass is new code: narrowing a detector to drop one false positive opened false negatives that only the confirmation review saw
- REQ-719 (spec, score 9): The exec engine's open findings from its first real run: `abort` drops a blocked run, the lane check works on a single-branch clone, a fence is held to its caller's PR, an arg file is opened without a window, a rejected run records `rejected`, and Phase 7 reads CI through the forge adapter
- LESSON-891 (lesson, score 9): A test double written from the system's side supplies what the real actor cannot: run the whole flow once with the real actor, against a double no kinder than the real service
- REQ-682 (spec, score 9): Skill fences run under `/sprint --exec` without widening what the model can run
- REQ-652 (spec, score 9): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and escalates when the diff says otherwise
- LESSON-330 (lesson, score 9): The Phase-5 review catches OMITTED requirements, not just bugs — cross-check every BR against the diff
