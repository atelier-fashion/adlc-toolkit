---
id: REQ-747
title: "A /proceed run re-fetches and trial-merges its integration branch after each Phase-4 tier and before Phase 5, and merges in work that has already landed before review"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-16
component: "adlc/proceed"
domain: "adlc"
stack: ["shell", "git", "markdown", "javascript"]
concerns: ["concurrency", "reliability", "orchestration"]
tags: ["trial-merge", "merge-conflict", "merge", "rebase", "fetch", "phase-0", "phase-4", "integration-branch", "phase-5"]
lane: "full"
lane_reason: "changes the conflict-handling contract of /proceed and the workflow engine (criterion 1) across proceed SKILL, phase-0, phase-4, trial-merge docs and the workflow (criterion 5)"
lane_forced: false
---

## Description

`/proceed` fetches its integration branch at Step 0 and once more at Phase 4 entry (the REQ-483 "precise overlap gate"), and then not again until Phase 8. The Phase-4 gate acts only on a conflict with an in-flight REQ ranked ahead by `/manifest`. A conflict with work that has already merged has no defined action.

On REQ-740, a sibling bug fix (BUG-331) landed on `main` mid-run and touched the same workflow function. Three Phase-5 reviewers rediscovered the conflict as findings, the fixes needed a re-verify, and the panel had reviewed code that would not ship as reviewed. LESSON-960, captured from that run, says to fetch and trial-merge at each phase boundary and before Phase 5's panel.

This REQ makes the base check rolling:
- `adlc_trial_merge` runs after each Phase-4 tier and at Phase-5 entry.
- Already-merged work that conflicts or overlaps is merged in, between tiers, before review.
- Step 0 gets an advisory warning when the base has moved under the REQ's files since the spec was written.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| BaseCheck | at, phase, tier, baseSha, rc, overlapPaths[], action, fetched | appended to state `baseChecks[]` | `action` ∈ none, merged-base, blocked, setup-error |
| ConflictResolved | (existing) | `conflictsResolved[]` | gets an entry whenever merging the base needed resolution (BUG-212) |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| base_moved | fetched `origin/<integrationBranch>` differs from the last checked SHA | old SHA, new SHA, overlapping paths |
| base_merged | the base is merged into the REQ branch between tiers or before Phase 5 | new SHA, conflict count |

## Business Rules

- [ ] BR-1: After each Phase-4 tier completes (in a serial engine, which has no tiers, after each task), once at Phase-5 entry before the digest or panel, and once at Phase-7 entry before the CI wait, the orchestrator runs `git fetch origin <integrationBranch>` followed by `adlc_trial_merge` (informed by LESSON-960, REQ-483 BR-16).
- [ ] BR-2: When the trial merge is clean, the check computes the overlap from the fetched base alone, with no earlier check needed: the paths changed by `git diff --name-only <mb> origin/<integrationBranch>` intersected with the paths changed by `git diff --name-only <mb> HEAD`, where `<mb>` is `git merge-base HEAD origin/<integrationBranch>`. A non-empty overlap means the base is merged in before continuing, so the panel reviews the code that will ship. An empty overlap merges nothing and records `action: none`.
- [ ] BR-3: When rc=1 is caused by work already on the base (no in-flight REQ involved), the base is merged in and the conflict resolved, with a `conflictsResolved` entry. Under `/sprint` the bounded append-point rule applies, else `blocked` (informed by BUG-207, LESSON-626).
- [ ] BR-4: Halt #3 in the Autonomous Execution Contract (`proceed/SKILL.md`), today "Merge conflicts during rebase (Phase 8 / wrapup)", is amended to cover a conflict merging the integration branch at a Phase-4 tier boundary, at Phase 5 entry or at Phase 7 entry, with the same R5 token `merge-conflict`. The count stays at five halt points. No new halt is added. A solo run resolves a Phase-4 or Phase-5 conflict itself and halts there only when the conflict cannot be resolved, which means: after two attempts, a conflict marker (`<<<<<<<`, `=======`, `>>>>>>>` at line start) is still in a resolved file, or the targeted tests of BR-7 still report a new failure.
- [ ] BR-5: An rc=1 conflict is an in-flight conflict when at least one conflicting path is in the file footprint of an in-flight REQ ranked ahead of this one in `/manifest`'s verdict; it keeps REQ-483 BR-9's `blocked` behavior unchanged. Every other rc=1 is a conflict with already-merged work and follows BR-3.
- [ ] BR-6: A base is only merged between tiers, at Phase-5 entry or at Phase-7 entry, never while a task-implementer is running in the worktree (informed by LESSON-947). At Phase-7 entry, after the panel has reviewed the branch, a clean overlap (BR-2) is merged and pushed before the CI wait, but a conflict is not resolved by the run, because its resolution would be code no reviewer saw (LESSON-906): a solo run halts at halt #3, and a `/sprint` runner applies the bounded append-point rule, else `blocked`.
- [ ] BR-7: After a base merge, the targeted tests of the changed paths run (REQ-743 when present), and the REQ-743 baseline is re-keyed to the new base SHA.
- [ ] BR-8: rc=2 and rc=3 remain setup errors, never conflicts (`partials/trial-merge.md`). A failed `git fetch` is a setup error too. Each records a `baseChecks` entry with `action: setup-error`, and the run continues: no halt is added, and Phase 8's trial merge remains the authoritative gate.
- [ ] BR-9: Step 0 runs an advisory footprint check: base commits since the spec's `created` date that touch the REQ's paths are listed. The REQ's paths are the `## Files to Create/Modify` entries of its task files when any exist, and otherwise every backticked token in the spec that names a file or directory present at `origin/<integrationBranch>`. With no such path, it prints nothing. It never halts.
- [ ] BR-10: Each check appends a `baseChecks` entry to state, written by the fence, not by the model's account. The Phase-8 pre-merge trial merge stays authoritative and unchanged.
- [ ] BR-11: The workflow engine and the exec engine run the same checks at the same points. On a harness whose sandbox has no network and admits no `source` (exec_prompt's `ENGINE_FETCH_NOTE`, BUG-311), the session does not fetch: the check runs through the toolkit's fence runner against the ref the engine fetched before the launch, and its entry records `fetched: false`.

## Acceptance Criteria

- [ ] A fixture where a base commit lands between tiers 0 and 1 and touches a REQ file: the run merges the base before tier 1, re-runs the targeted tests, and records `baseChecks` with `action: merged-base`.
- [ ] A fixture where the base moved but touches no REQ file: no merge, and `action: none`.
- [ ] A fixture conflict with already-merged work is resolved before Phase 5 and recorded in `conflictsResolved`. With an unresolvable conflict, a solo run halts with halt #3 and R5 `merge-conflict`, and the contract text in `proceed/SKILL.md` names Phases 4–5 under halt #3.
- [ ] A conflict with an in-flight REQ ahead still returns `blocked`, as today.
- [ ] Step 0 prints the footprint advisory for a fixture base commit after the spec date, and continues.
- [ ] Phase 5 never starts with `origin/<integrationBranch>` older than the fetch at its entry, unless that fetch failed and a `setup-error` entry records it, and Phase 7 runs one check at its entry.
- [ ] At Phase-7 entry, a fixture conflict with already-merged work is not resolved by the run: a solo run halts with halt #3, R5 `merge-conflict`.

## External Dependencies

- None. It uses `partials/trial-merge.sh` and git.

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/747` on `origin`; REQ-740 and REQ-741 were checked as taken).
- A base merge (rather than a rebase) is the right integration move mid-run, because the branch is already pushed with a draft PR, and rewriting it would break the draft PR's history and any reviewer links.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: the check also runs at Phase-7 entry, because CI waits can be long; Phase 6 has none (BR-1).

## Out of Scope

- Changing `/manifest` ordering or REQ-483's in-flight serialization.

## Retrieved Context

- LESSON-960 (lesson, score 11): A long /proceed run should fetch its integration branch at each phase boundary, not only at the merge gate
- LESSON-626 (lesson, score 10): A rule written about one actor does not settle the case for another — bound machine conflict-resolution to a p
- LESSON-934 (lesson, score 9): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: conf
- REQ-483 (spec, score 9): Hard ordering enforcement for concurrent ADLC REQs — draft-PR-early, file footprint, deterministic serialize/h
- REQ-659 (spec, score 8): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge
- LESSON-729 (lesson, score 8): Split parallel fix groups so a contract's writer and its readers land in the same group — file ownership alone
- REQ-647 (spec, score 8): Lessons reach every pipeline phase: per-task retrieval in /proceed Phase 4, the full Phase 5 panel, /bugfix An
- BUG-207 (bug, score 8): The conflict-halt contract does not distinguish solo /proceed from an unattended /sprint
- BUG-212 (bug, score 8): A conflict resolved during a pipeline run leaves no machine-readable trace — the only record is the runner's c
- LESSON-616 (lesson, score 8): Gate commits on the runner's exit code, and keep agent verification runs targeted
- LESSON-390 (lesson, score 8): Draft-PR-early cannot open on a zero-commit branch — defer to the first commit, by design
- LESSON-398 (lesson, score 8): Concurrent additive registrations conflict textually even when logically independent — data-driven registries
- REQ-740 (spec, score 7): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- BUG-299 (bug, score 7): The Phase-5 delegate pre-pass disagrees with itself in four places: a local-main diff base, a temp file the fe
- LESSON-437 (lesson, score 7): Network operations inside a lock must be forced non-interactive — a credential prompt while holding a mkdir lo
