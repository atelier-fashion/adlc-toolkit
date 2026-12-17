---
parent: proceed
phases: "1-3"
---

# /proceed — Phases 1–3: Validation & Architecture

Companion to `proceed/SKILL.md`. These three phases establish a validated
spec, derive an architecture and task graph, then validate that breakdown
before any implementation begins. SKILL.md keeps a one-paragraph summary of
each; this file holds the step-by-step.

**Lite lane (REQ-652):** none of these three phases runs on a lite run: one whose
state says `lane.current` is `lite`, or, before the state has a `lane` object, whose
spec says `lane: "lite"`. Step 0 records each one as skipped (`"skipped": "lite"`
in `phaseHistory`, and in `lane.skippedPhases`), so the Gate Protocol still
holds at Phase 4. They run in full after an escalation, which resumes at Phase 1.
See `proceed/phases-lite.md`.

---

### Phase 1: Validate the Requirement Spec

**Gate**: `currentPhase` must be `1`. After completion: append `1`, set `currentPhase=2`, in one `adlc phase end 1` call (`proceed/phases-state.md` "The boundary call").

**Goal**: Ensure the requirement is complete and well-formed before designing architecture.

1. Record the attempt (REQ-648): `proceed/phases-telemetry.md` **Run-outcome telemetry** R2 with `--phase 1 --attempt <n>`, `<n>` counting from 1. Then invoke the `/validate` skill with the REQ ID
2. If **APPROVED**: on the full lane, run the adversary's spec attack first (REQ-740): read `proceed/phases-adversary.md` and follow it from the step its resume table names. It records the attack in `specAttack`, fixes the spec, and may halt on open questions. Only when its Step 8 has passed (the record is `skipped` or at stage `done`, and its binding check exits 0), set requirement status to `approved` and move to Phase 2
3. If **NEEDS REVISION**: fix all FAIL items, then re-invoke `/validate` (up to 3 loops), recording each attempt first. When the third fails, emit the run-outcome line (R5, `blocked`, `validation-exhausted`) before halting. A spec the attack's fix pass changed goes through a second loop of up to 3 attempts, numbered on from the first loop's (`proceed/phases-adversary.md` "Step 7"); its third failure is the same halt

**End-of-phase log**: Emit one line — "Spec validated and approved." Continue to Phase 2 immediately; do not wait for user acknowledgment.

---

### Phase 2: Architect & Break Into Tasks

**Gate**: `currentPhase` must be `2`. After completion: append `2`, set `currentPhase=3`, in one `adlc phase end 2` call (`proceed/phases-state.md` "The boundary call").

**Goal**: Design the technical approach and create implementation tasks.

1. Invoke the `/architect` skill with the REQ ID. In cross-repo mode, also pass the configured repo ids (from `pipeline-state.json` `repos`) and require that every generated task's frontmatter include a `repo:` field naming one of those ids.
2. This handles: reading context, designing architecture, creating task files with dependencies, and updating requirement status.
3. **Reconcile touched repos**: after `/architect` returns, scan all task files for distinct `repo:` values. Update `pipeline-state.json`:
   - For each configured repo with at least one task, ensure `touched: true`. A touched repo that has no worktree in state (a REQ that started on the lite lane, whose Step 0 created none, BUG-317) gets one now, exactly as Step 0 items 4, 4b and 5 make one (`proceed/phase-0-setup.md`), and records its `worktree`, `branch` and `integrationBranch` in state. Then a touched sibling with no `repos[<id>].prNumber` in state (Step 0 item 8a left it for this step, BUG-318, or it had no worktree until now) gets its branch pushed and its draft PR opened now: run item 8a's two fences from its worktree and record the PR as item 8a does. `/architect` Step 5 ran before that PR existed and skipped the repo, so run its footprint fence again for this repo alone. A forge that refuses the draft because the branch has no commit yet defers the PR to Phase 6's fallback (LESSON-390); the branch is pushed either way.
   - For each configured repo with no tasks (and not primary), set `touched: false` and prune it with the fence below, which removes its worktree by the absolute path recorded in state and then deletes its branch, unless the branch holds a commit no `origin` branch has (BUG-317). Step 0 cut that branch for this REQ, and Phase 8 deletes branches only in touched repos, so a prune that removes only the worktree leaves an empty `feat/REQ-xxx` branch behind. `<repo-path>` is `repos[<id>].path`, `<worktree>` is `repos[<id>].worktree` and `<branch>` is `repos[<id>].branch`, each substituted inside its single quotes. The worktree remove refuses a worktree with uncommitted changes, and the branch is then left whole. A `kept` line names a branch with work of its own: leave it, and say so in the end-of-phase log. The prune touches no remote, and since BUG-318 an untouched sibling has nothing there. A sibling whose state records a `prNumber`, or whose branch is on `origin`, was pushed by a run whose Step 0 predates BUG-318: its branch and PR stay there, so name both in the end-of-phase log for the operator to delete.
     ```sh
     repo='<repo-path>'; wt='<worktree>'; br='<branch>'
     git -C "${repo}" worktree remove "${wt}" && if ! git -C "${repo}" rev-parse --verify -q "refs/heads/${br}" >/dev/null; then
       printf 'pruned %s: no branch %s to delete\n' "${repo}" "${br}"
     elif own=$(git -C "${repo}" rev-list -n 1 "refs/heads/${br}" --not --remotes=origin) && [ -z "${own}" ]; then
       git -C "${repo}" branch -D "${br}"
     else
       printf 'kept %s in %s: it holds a commit no origin branch has\n' "${br}" "${repo}"
     fi
     ```
   - Rebuild `mergeOrder` filtered to touched repos, preserving the configured order.
4. **Backfill missing `repo:` fields**: if any task omits `repo:`, default it to the primary repo id and write the field into its frontmatter. In single-repo mode this is the only valid value and can be set silently.

5. **After an escalation from the lite lane**, the branch already carries the lite implementation. `/architect` treats that code as the baseline to design around, not something to discard (REQ-652 BR-10).

**End-of-phase log**: Emit a one-paragraph summary of the architecture approach, the task dependency graph, and the final touched-repo set with task counts per repo. Continue to Phase 3 immediately.

---

### Phase 3: Validate Architecture & Tasks

**Gate**: `currentPhase` must be `3`. After completion: append `3`, set `currentPhase=4`, in one `adlc phase end 3` call (`proceed/phases-state.md` "The boundary call").

**Goal**: Ensure the architecture and task breakdown are solid before implementation.

1. Record the attempt (R2, `--phase 3 --attempt <n>`), then invoke the `/validate` skill with the REQ ID (it will auto-detect the architecture+tasks phase)
2. If **APPROVED**: move to Phase 4
3. If **NEEDS REVISION**: fix all FAIL items, then re-invoke `/validate` (up to 3 loops), recording each attempt first. When the third fails, emit the run-outcome line (R5, `blocked`, `validation-exhausted`) before halting

**End-of-phase log**: Emit one line — "Architecture and tasks validated." Continue to Phase 4 immediately.
