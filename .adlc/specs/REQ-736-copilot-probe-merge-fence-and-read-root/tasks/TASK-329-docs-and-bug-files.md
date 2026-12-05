---
id: TASK-329
title: "README, CHANGELOG, tools/adlc/README, BUG-313, BUG-314 and LESSON-937 state the observed results"
status: complete
parent: REQ-736
created: 2026-12-04
updated: 2026-12-04
dependencies: [TASK-328]
repo: adlc-toolkit
---

## Description

BR-14 and BR-15.

## Files to Create/Modify

- `README.md`, Copilot section (~597-615):
  - The alias example and the read-grant paragraph say what the line now grants, or the residual, citing the `read-root` rows and Copilot 1.0.119.
  - Drop "No probe checks a read rule yet", the `<skills view>` sentence and the second-spelling paragraph.
  - Add a sentence that the merge deny was observed to refuse the fenced `adlc_forge_pr_merge` (`fence-wrapped-deny`).
- `CHANGELOG.md`:
  - A `## [Unreleased]` entry for REQ-736.
  - Correct the BUG-314 entry's "Not yet confirmed on a live run" in place: say the second spelling admitted nothing and REQ-736 replaced it.
- `tools/adlc/README.md`: the Copilot notes and the `copilot.json` reference match the re-run. The probe table came in TASK-326.
- `.adlc/bugs/BUG-314-copilot-read-allows-miss-skills-view-path.md`: reopened, with a dated Resolution addendum recording the spike and the `read-root` rows, then resolved by REQ-736. Its `updated` date changes.
- `.adlc/bugs/BUG-313-copilot-merge-deny-bypassed-by-forge-adapter.md`: the live result (the `fence-wrapped-deny` row on 1.0.119) in its verification or deployment section.
- `.adlc/knowledge/lessons/LESSON-937-deny-tier-must-name-the-wrapper.md`: `confidence` stays `medium` unless the lesson template's criteria let one observed refusal raise it. Its evidence gains the probe row either way.

## Acceptance Criteria

- [ ] No "not yet confirmed" hedge about the skills-view spelling remains in README, CHANGELOG or `harness/copilot.yml` (grep).
- [ ] README states the merge deny's live result and the read grant or residual, each with the Copilot version.
- [ ] BUG-314 records the reopen and the new resolution, and BUG-313 records the live refusal.
- [ ] `test_harness_probe_docs.py`, `test_harness_copilot_render.py`'s README pins and `tools/lint-skills` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-14 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_readme_states_read_grant_and_merge_deny` | no |
| BR-15 | structural-check | `tools/lint-skills`: frontmatter checks over `.adlc/bugs/` and `.adlc/knowledge/lessons/` | no |
| AC-12 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_readme_states_read_grant_and_merge_deny` | no |

## Technical Notes

- One commit per PR at merge (squash). Write the docs in the project's plain register.
- No home paths in committed files.
