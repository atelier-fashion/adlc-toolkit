---
id: REQ-745
title: "Phase 5 dispatches only the reviewers whose domain the diff touches, chosen by code and recorded with a reason for every skip"
status: approved
deployable: false
created: 2026-12-15
updated: 2026-12-17
component: "adlc/proceed"
domain: "adlc"
stack: ["python", "markdown", "javascript"]
concerns: ["verify-quality", "cost", "structural-enforcement", "silent-failure"]
tags: ["phase-5", "review-panel", "review-agents", "routing", "ghost-skip", "telemetry"]
lane: "full"
lane_reason: "adds a verify.panel state key and run-outcome field (criterion 1) and touches a new router, proceed Phase 5, run_outcome.py and the workflow engine (criterion 5)"
lane_forced: false
---

## Description

Every full-lane REQ dispatches all six Phase-5 agents, whatever the diff contains:
- A docs-only change still gets a security audit.
- A change with no testable code still gets a test-coverage audit.
- A single-module change still gets an architecture review.

On small and medium REQs this is where half the panel's cost goes. Today the only way to get a smaller panel is the lite lane, which is all or nothing.

This REQ adds a deterministic router: code that maps the changed paths to the reviewers to dispatch. Each skip is written to state with its reason and shown in the PR body. The router is conservative by construction: an unknown path routes to everyone, and correctness is never skipped. A skip is visible after the fact, which is the structural signal LESSON-012 requires rather than a prose promise.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| RouteRule | id, reviewer, skipWhen | data in the router | a closed, versioned rule list, each with a benign-path test |
| PanelRoute | verify.panel[] | see BR-8 | one entry per panel member, every run |
| RunOutcome | panelSkips | { agent: int } | derived from verify.panel |

## Business Rules

- [ ] BR-1: The router is Python, reads the changed-file list and the diff's hunks, and returns the dispatch set. The model never decides a skip.
- [ ] BR-2: correctness-reviewer and the reflector are always dispatched.
- [ ] BR-3: A changed path that no rule classifies routes to every reviewer.
- [ ] BR-4: security-auditor is skipped only when every changed path is prose and no hunk adds, removes or edits a line inside a fenced code block, no executable, no file that grants or configures access (`templates/permissions.yml`, `templates/hooks.yml`, `harness/*.yml`, `.claude/settings*.json`, any CI or deploy config), and no file under `lanes.lite.blocked_paths`. Any `.sh`, `.py`, `.js`, fence edit, permissions or hooks template, or workflow file keeps it.
- [ ] BR-5: test-auditor is skipped only when the diff contains no source a test could cover and no test file.
- [ ] BR-6: architecture-reviewer is skipped only when one component is touched, no cross-repo path changes, and no public surface (CLI flag, state key, exported function, agent contract) is added or changed.
- [ ] BR-7: quality-reviewer is skipped only when the diff is limited to generated or vendored files that the project marks as such.
- [ ] BR-8: Every panel member gets an entry each run in a new `verify.panel` state key, which this REQ creates: `[{ agent, status: "dispatched" | "skipped", rule, reason, model }]`, one entry per panel member per run. `rule` and `reason` are set only on a skip, and `model` only on a dispatch. The key is optional and additive: a state without it is read as a run that dispatched the whole panel. The PR body's Verify section lists skipped reviewers with their rule and reason, and `check-run-outcomes.sh` counts skips per reviewer across runs (informed by REQ-648).
- [ ] BR-9: The router's code and rules are taken from somewhere the change cannot write: the installed toolkit, or, when the toolkit root is the tree under review (a symlink install or this repository), the router file as committed at `origin/<integrationBranch>`. A branch cannot route its own review away (informed by LESSON-718).
- [ ] BR-10: Step D re-verify honours the original route: a reviewer skipped in Step A is dispatched in Step D if a Step C fix touched a path that would have routed to it.
- [ ] BR-11: The lite lane, the cross-family reviewer and the arbiter are unaffected.
- [ ] BR-12: A project's `.adlc/config.yml` may only narrow the skip rules (dispatch a reviewer a rule would skip), never widen them. A widening entry is refused with a line that names it, and the shipped rule applies.

- [ ] BR-13: **Replay before merge.** Before this REQ merges, the router is replayed over every recorded panel run that names which reviewers raised each finding: at least the REQ-744 pilot's `old-panel.json` on REQ-740's diff (`raisedBy` per finding, with the arbiter's verdicts). For each run, it lists every upheld finding whose `raisedBy` holds only reviewers the router would have skipped on that diff. Any such finding blocks the skip rule that dropped it: the rule is narrowed, or removed, until the replay lists none. The replay's result goes in the PR body (informed by LESSON-965).

## Acceptance Criteria

- [ ] A docs-only diff (`*.md` with no fence changes) skips security-auditor and test-auditor, and `verify.panel` gives the rule for each. This is the benign path.
- [ ] A diff that edits one shell fence inside a `SKILL.md` dispatches security-auditor (must-fire).
- [ ] A diff that adds a `.py` file and its test dispatches test-auditor (must-fire).
- [ ] A diff with an unclassified extension dispatches all six.
- [ ] A router edit on the branch under review does not change that branch's own route.
- [ ] A Step C fix that adds a `.sh` file after security was skipped dispatches security-auditor in Step D.
- [ ] `check-run-outcomes.sh --skips` reports per-reviewer skip counts over a fixture log.
- [ ] Every routed diff, docs-only included, dispatches correctness-reviewer and the reflector (BR-2).
- [ ] A diff confined to one component with no new public surface skips architecture-reviewer; the same diff adding a CLI flag or a state key dispatches it (BR-6).
- [ ] A diff confined to files the project marks generated or vendored skips quality-reviewer; one hand-written file in it dispatches quality-reviewer (BR-7).
- [ ] The PR body's Verify section lists each skipped reviewer with its rule and reason (BR-8).
- [ ] A `.adlc/config.yml` entry that dispatches a reviewer a rule would skip is honoured; an entry that would skip a reviewer the shipped rules dispatch is refused with a line naming it, and the shipped rule applies (BR-12).
- [ ] The BR-13 replay over the REQ-744 pilot's `old-panel.json` lists no upheld finding raised only by a reviewer the router skips on REQ-740's diff, and the PR body carries its result. A fixture run whose only upheld finding comes from a skipped reviewer makes the replay list it (must-fire).
- [ ] A lite-lane run dispatches exactly what it does today, and the cross-family reviewer and the arbiter run as they do today (BR-11).

## External Dependencies

- None. REQ-744, which this REQ was first written to compose with, was cancelled on 2026-12-16 (its pilot lost an upheld finding; LESSON-965), so this REQ stands alone and owns `verify.panel`.

## Assumptions

- The REQ id is settled: this spec merged to `main` as REQ-745 on 2026-12-15.
- Path class is a reliable enough signal for these four reviewers. BR-13's replay checks that against recorded evidence before merge, and BR-8's skip counts show a too-eager rule after it.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: projects may only narrow the skip rules (BR-12).

## Out of Scope

- Changing what any reviewer checks, or which reviewer owns a concern.
- Routing on the lite lane.

## Retrieved Context

- REQ-652 (spec, score 13): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and
- REQ-722 (spec, score 11): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can
- REQ-740 (spec, score 10): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- REQ-723 (spec, score 10): A separate arbiter adjudicates Phase-5 findings on evidence, so the session that must fix them no longer decid
- LESSON-906 (lesson, score 10): A fix pass is new code: narrowing a detector to drop one false positive opened false negatives that only the c
- LESSON-718 (lesson, score 10): A gate that judges a change must not load anything the change can edit — not its code, its config, its partial
- LESSON-571 (lesson, score 10): A retrieval filter is half of a read/write contract with whatever writes the field it filters on. Enumerate th
- BUG-194 (bug, score 10): /spec Step 1.6 spec-corpus status filter admits no status the pipeline ever writes — spec retrieval silently r
- LESSON-019 (lesson, score 9): A literal-presence guard silently rots when the thing it guards moves behind indirection; and a directory-walk
- LESSON-754 (lesson, score 8): A harness that runs a skill's fence must substitute its argument placeholders and copy every directory the fen
- LESSON-729 (lesson, score 8): Split parallel fix groups so a contract's writer and its readers land in the same group — file ownership alone
- LESSON-751 (lesson, score 8): A spec's measured figures go stale while sibling REQs land — re-measure at Phase 1, and treat any rule conditi
- REQ-648 (spec, score 8): Per-run outcome telemetry: one record per pipeline run, sprint recurrence report, and an /analyze harness-fide
- LESSON-960 (lesson, score 7): A long /proceed run should fetch its integration branch at each phase boundary, not only at the merge gate
- LESSON-934 (lesson, score 7): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: conf
