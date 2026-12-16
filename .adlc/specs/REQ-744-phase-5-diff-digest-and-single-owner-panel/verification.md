---
id: REQ-744
title: "Verification — Phase 5 diff digest and single-owner panel"
created: 2026-12-15
updated: 2026-12-16
---

# Verification — REQ-744

What this REQ proves on its own branch, and what stays open until REQ-742 lands.
**BR-10 and AC-6 are not met.** The PR is held from merge until the comparison
below has run and met both thresholds.

## Rules and criteria

| rule | status | artifact |
|---|---|---|
| BR-1 | met | `tools/delegate/diff_digest.py` `build`/`validate`/`surfaces`; `test_diff_digest.py::test_validate_fails_when_a_file_is_missing`, `::test_skipped_surfaces_keep_every_file`, `::test_surfaces_keep_only_names_found_in_a_changed_line`, `::test_failed_build_is_recorded_on_every_entry`; `proceed/phases-digest.md` "A failed build" |
| BR-2 | met | `diff_digest.py` `render`; `test_diff_digest.py::test_render_a_sliced_member_holds_its_slice_and_says_it_is_a_starting_set`; `proceed/SKILL.md` Step A; `test_digest_skill_text.py::test_step_a_items_carry_digest_and_slice` |
| BR-3 | met | `test_diff_digest.py::test_render_correctness_holds_every_hunk`, `::test_render_reflector_holds_every_hunk_and_the_coverage_map`; `test_digest_skill_text.py::test_the_reflector_reads_every_hunk_for_its_second_look`; `test_digest_skill_text.py::test_correctness_gets_every_hunk` |
| BR-4 | met | the concern-owner table in `.adlc/context/conventions.md`, with the reflector's `second look:` row; `tools/lint-skills` `concern-owners`; `test_concern_owners.py::test_a_second_look_by_another_agent_is_a_finding`, `::test_the_reflector_keeps_its_second_look_at_correctness`; `test_concern_owners.py`; `reflect/SKILL.md` |
| BR-5 | met | `agents/reflector.md` checklist and `coverage:` table; `test_concern_owners.py::test_reflector_coverage_table_matches_lite_reviewer` |
| BR-6 | met | `agents/reflector.md` Input; `proceed/SKILL.md` pre-pass text unchanged; `test_concern_owners.py::test_reflector_gets_no_advisory_block` |
| BR-7 | met | `tools/adlc/agents_render.py` `_SHIPPED_DEFAULTS`; `agents/reflector.md` `model: sonnet`; `test_agents_render.py::test_reflector_ships_on_sonnet_and_others_are_unchanged` |
| BR-8 | met | `tools/delegate/verify_panel.py`; `run_outcome.py record-verify` keeps `verify.panel`; `test_verify_panel.py`, `test_run_outcome.py::test_record_verify_keeps_verify_panel` |
| BR-9 | met | `workflows/adlc-sprint.workflow.js` `runDigest`, `digestBlockFor`; `proceed/phases-digest.md` "Subagent mode"; `helpers.test.js` "REQ-744 …" cases |
| BR-10 | **open** | waits for REQ-742: see "BR-10 — what remains to run" |
| BR-11 | met | `diff_digest.py` `slices`; `test_diff_digest.py` slice cases |
| AC-1 | met | `test_diff_digest.py::test_validate_fails_when_a_file_is_missing`, `::test_validate_cli_exits_one_naming_the_missing_file` |
| AC-2 | met | `test_digest_skill_text.py::test_step_a_items_carry_digest_and_slice`; `helpers.test.js` "REQ-744 reviewPrompt carries the digest block" (see the note below) |
| AC-3 | met | `test_concern_owners.py` (the tree passes; two-row, foreign and unnamed headings fail) |
| AC-4 | met | `test_concern_owners.py::test_reflector_coverage_table_matches_lite_reviewer` |
| AC-5 | met | `test_verify_panel.py::test_panel_output_validates`; `test_diff_digest.py::test_panel_entries_validate_and_carry_slices_and_models` |
| AC-6 | **open** | waits for REQ-742: see "BR-10 — what remains to run" |
| AC-7 | met | `python3 tools/adlc/adlc.py agents render --check --root . --config <none>` prints `No agent model drift`; `test_agents_render.py` |
| AC-8 | met | `test_diff_digest.py::test_docs_only_security_slice_falls_back`, `::test_security_slice_takes_subprocess_file` |
| AC-9 | met | `test_diff_digest.py::test_skipped_surfaces_keep_every_file`, `::test_failed_build_is_recorded_on_every_entry`; `test_digest_skill_text.py::test_failed_build_is_not_a_halt` |

**AC-2 on the workflow engine.** In `/proceed` the orchestrator pastes each member's
rendered block into its prompt. The workflow script cannot read a file, and a leaf
relaying every hunk six times would be lossy, so each engine prompt carries the
digest's path and the one `render` command that prints that member's block. The
block itself is the same text on both engines.

## BR-10 — the pilot so far

The pilot on REQ-740 (`pilot/README.md`) passed the cost threshold (−38.9% over the six
reviewers) and failed no-loss: F1, an upheld blocking finding the old reflector and old
correctness-reviewer raised, had no counterpart. The reflector now reads every hunk and
takes a second look at correctness (BR-3, BR-4, BR-5 amended). The new-panel half of the
pilot is re-run against this revision, and its cost is measured again.

## BR-10 — what remains to run

Run this once REQ-742 has merged, on `/sprint --workflow` (the engine whose
`agentUsage` REQ-742 records per Phase-5 panel leaf; a solo `/proceed` records no
tokens, REQ-742 BR-4).

1. **REQs.** Three to five recorded full-lane REQs with a Phase-5 panel and an arbiter
   record, chosen to span sizes: REQ-740 (about 70 files), REQ-723, REQ-722, and up to
   two smaller ones (for example REQ-672 and REQ-669). For each, the diff is
   `<its merge commit>^1..<its merge commit>`, replayed on a branch cut from
   `<its merge commit>^1`.
2. **Old panel.** The six agent files and `proceed/SKILL.md` Phase 5 as they stand at
   this REQ's merge base (`git merge-base origin/main feat/REQ-744-…` when the PR
   merges; `dfcd8d4` at the time of writing), read with
   `git show <merge-base>:agents/<name>.md`. Nothing ships a second copy (ADR-4).
3. **New panel.** This REQ's agents, digest and slices.
4. **Run.** For each REQ, run Phase 5 Step A through arbiter pass 1 twice, once per
   panel, with the same model tiers apart from BR-7's reflector change, and keep each
   run's `verify.findings` (with `verdict`) and `phaseAgents["5"]` / `agentUsage`.
5. **Pass when both hold**, over all REQs together:
   - **No loss.** Every finding the old panel raised that is Critical or `mustFix` and
     the arbiter upheld has a counterpart in the new panel's findings (same file, and
     the same `class` or a title a reviewer agrees names the same defect).
   - **Cost.** The new panel's Phase-5 panel tokens are at least 35% lower than the
     old panel's, summed over the six panel leaves (not the arbiter, the cross-family
     reviewer or the digest leaves, which are reported beside them).
6. **Record.** Commit the side-by-side report as `panel-comparison.md` in this spec
   directory: per REQ, each panel's tokens, finding counts by severity, the upheld
   blocking findings and their counterparts; then mark BR-10 and AC-6 met here and in
   the spec. If either threshold fails, the PR does not merge: the slices or owners
   change and the comparison runs again.
