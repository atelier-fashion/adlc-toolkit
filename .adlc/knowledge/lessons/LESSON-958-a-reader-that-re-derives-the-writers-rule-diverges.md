---
id: LESSON-958
title: "A checker that re-derives its writer's rule diverges on the first real input the fixture lacks: share the writer's key function, and read JSON Lines by splitting on \\n, never splitlines"
component: "tools/dataset"
domain: "dataset"
stack: ["python"]
concerns: ["testing", "release-gates", "correctness"]
tags: ["writer-reader-parity", "shared-key", "zero-padding", "jsonl", "splitlines", "unicode-line-separator", "fixture-coverage", "at-publish"]
req: BUG-330
created: 2026-12-12
updated: 2026-12-12
kind: domain
evidence: "BUG-330: tools/dataset/article_numbers.py _check_agreement compared citation ids as strings while export.py add_references resolves by _ref_key (prefix, int), so TASK-105's `LESSON-7` made article_numbers refuse the published 6.0.2 dataset; test_bug330_unpadded_citation_agrees_with_the_export failed before 1c3719c ('BUG-006 cites TASK-2 as resolved, but it is not in data/train.jsonl') and passes after. test_local_export_loads_with_datasets counted 952 splitlines() lines in a 948-record train.jsonl holding four U+2028/U+2029 characters; test_bug330_jsonl_records_counts_newlines_only pins the \\n-only reader."
confidence: high
enforcement: "test:tools/dataset/tests/test_dataset_article.py"
generalizes: []
supersedes: []
---

## What Happened

The dataset's at-publish checks passed for months on REQ-671's small fixture tree. The first time they read the real corpus, the published 6.0.2 dataset, two failed on correct data. `article_numbers.py` had re-implemented the export's citation rule from its prose ("a bare TASK id resolves when any task with that number is present") and kept the string comparison, missing that the export compares by prefix and number, whatever the padding. A load test counted records with `str.splitlines()`, which also breaks at U+2028 and U+2029 inside JSON strings. The fixture held neither an unpadded citation nor a Unicode line separator, so neither difference could show.

## Lesson

- When one tool checks what another wrote, have it call the writer's key or normalisation function, or a shared module both import, rather than restate the rule. A restated rule matches the writer only on the inputs its author thought of.
- If the checker must stay separate (for example, to read only the published files), give it a test that runs the writer on a fixture containing each normalisation the writer performs (padding, case, aliases) and asserts the checker agrees.
- JSON Lines separates records with `\n` alone. Read it with `text.split("\n")` and skip empty lines. `splitlines()` also splits at `\r`, `\v`, `\f`, `\x1c`-`\x1e`, `\x85`, U+2028 and U+2029, and JSON leaves the last two unescaped, so any real text corpus will eventually hold one.

## Why It Matters

A check that fails on correct data blocks the release step it guards. Here it blocked the article's numbers after the dataset was already public. The habit it trains, "the check is flaky, skip it", is worse than the bug.

## Applies When

A validator, counter or second reader consumes artifacts another tool in the repo produced (exports, manifests, IDs, references), or any code reads a `.jsonl` file, especially when the tests use a small hand-written fixture instead of the real corpus.
