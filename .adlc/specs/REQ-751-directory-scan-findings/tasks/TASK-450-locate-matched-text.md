---
id: TASK-450
title: "Locate each portal match by bisecting probe builds and record it"
status: complete
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-449]
contracts: [publish-branch-flag, findings-record]
---

## Description

Find the exact text behind F1 to F5, and classify every F4 file, by validating probe builds in the portal (ADR-1). Record the result in `findings.md`. The exploration's leading candidates are listed in `architecture.md` under Approach.

## Files to Create/Modify

- `.adlc/specs/REQ-751-directory-scan-findings/findings.md` — new: per finding, the probes run (branch, commit, change, result), the matched file:line and text, and for F4 the classification never-sends / sends-to-user-configured-host / sends-elsewhere with evidence
- `tools/plugin-dist/tests/test_findings_record.py` — new: parses `findings.md` and fails if F1–F5 lack a located file:line, or an F4 file lacks a classification

## Acceptance Criteria

- [ ] Each of F1, F2, F3 and F5 has a recorded file:line whose change alone clears the finding in a probe validation, or is recorded as not locatable with the probes tried
- [ ] Every F4 file listed in the REQ has a classification with the lines that justify it
- [ ] No probe moved `refs/heads/plugin`, and the portal's draft submission tracks `plugin` again at the end
- [ ] `findings.md` paths pass reject-`..`-then-charset validation (LESSON-008)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_finding_located` | no |
| BR-4 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_f4_file_classified` | no |
| BR-6 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_finding_located` | no |
| AC-3 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_finding_located` | no |

## Technical Notes

Bisect on a throwaway branch from main: change half the candidate lines, `publish.sh <ref> --branch plugin-probe --push`, set the draft submission's Branch to `plugin-probe`, Re-validate, read the finding list, halve again. Start with the leading candidates: `base_check.py:118`, `architect/SKILL.md:339` and `:361`, `intake.sh:263-265`, the top-level `return` in `adlc-innovate.workflow.js`. A change that only deletes a line is enough for locating; the real fix comes later in TASK-451–453. Delete `plugin-probe` on the remote when done. Portal steps are browser work on the maintainer's signed-in account.
