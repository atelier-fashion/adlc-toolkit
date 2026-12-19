---
id: LESSON-989
title: "A new kind of file under .adlc/specs needs a dataset classifier decision in the same change, or test_current_tree_fully_classified fails"
component: "adlc/tools/dataset"
domain: "adlc"
stack: ["python", "markdown"]
concerns: ["test-failures", "corpus-hygiene"]
tags: ["dataset", "classify", "exclusions", "spec-artifacts", "findings-md", "fully-classified"]
req: REQ-751
created: 2026-12-18
updated: 2026-12-18
kind: domain
evidence: "REQ-751 added .adlc/specs/REQ-751-directory-scan-findings/findings.md, a spec-directory file no kind or exclusion mapped; 35bd48bc adds the 'scan findings' exclusion at tools/dataset/classify.py:43 and its case in tools/dataset/tests/test_dataset_inputs.py; test_current_tree_fully_classified asserts no unmapped path"
confidence: medium
enforcement: test:tools/dataset/tests/test_dataset_inputs.py
generalizes: []
supersedes: []
---

## What Happened

REQ-751 recorded where the directory scan matched in a new spec artifact,
`.adlc/specs/REQ-751-directory-scan-findings/findings.md`. No REQ had used that file name
before. `tools/dataset/classify.py` maps every repository path to an artifact kind or to
an exclusion with a reason, and returns `None` for anything else.
`test_current_tree_fully_classified` walks the real tree and asserts that nothing is
unmapped. With the new file in the tree, the dataset suite failed. The fix added a
`scan findings` exclusion for `findings.md` under a spec directory and a matching row in
the exclusion test.

## Lesson

When a REQ adds a file under `.adlc/specs/<REQ>/` with a name no earlier spec used, such
as a findings record, a probe log or a new report, decide in the same change whether it is
a dataset artifact or an exclusion. Add the pattern to `KINDS` or `EXCLUSIONS` in
`tools/dataset/classify.py`, and add its path to the matching parametrized case in
`tools/dataset/tests/test_dataset_inputs.py`. Run the dataset suite before pushing. Choose
the exclusion when the file is evidence or a run log rather than a requirement,
architecture or task record.

## Why It Matters

The failure appears only when the full suite runs, often in the Phase-5 gate hours after
the file was written. It reads as a dataset bug rather than as the REQ's own new file, so
it costs a diagnosis and another gate run.

## Applies When

A REQ's architecture or tasks plan a new artifact in the spec directory, or an
implementer saves evidence (findings, probe records, captures) next to the spec. It also
applies when `tools/dataset` tests fail with an unmapped path on a branch that added
spec files.
