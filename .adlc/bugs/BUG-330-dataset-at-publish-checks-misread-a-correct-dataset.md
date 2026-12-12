---
id: BUG-330
title: "Two dataset at-publish checks fail on a correct published dataset: article_numbers matches citations by text, a test counts records with splitlines"
status: resolved
severity: medium
created: 2026-12-12
updated: 2026-12-12
component: "tools/dataset"
domain: "dataset"
stack: ["python"]
concerns: ["launch", "release-gates"]
tags: [dataset, hugging-face, article-numbers, references, zero-padding, jsonl, splitlines, unicode-line-separator, at-publish]
introduced_by: [REQ-671]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

After the 6.0.2 dataset was published as `luelling/adlc-artifacts` (tag `v6.0.2-a9a778f445b4`, an export of `a9a778f`), the at-publish checks in `tools/dataset/README.md` ran against the cloned tag. The three published files were byte-identical to the export. Two checks still failed, both on a correct dataset:

1. `tools/dataset/article_numbers.py` refused to print the article's numbers: `REQ-646/TASK-105 cites LESSON-7 as resolved, but it is not in data/train.jsonl`. `test_dataset_article.py::test_published_revision_reproduces_article` fails with it.
2. `test_dataset_export.py::test_local_export_loads_with_datasets` failed `assert 948 == 952`: the `datasets` library loaded 948 rows, and the test expected 952.

The third failure that run, `test_readme_records_urls_after_publish`, is the expected one before the README links the dataset.

## Reproduction

```bash
git clone https://huggingface.co/datasets/luelling/adlc-artifacts ~/adlc-dataset/published
git -C ~/adlc-dataset/published checkout v6.0.2-a9a778f445b4
python3 tools/dataset/article_numbers.py ~/adlc-dataset/published
ADLC_DATASET_PUBLISHED=1 ADLC_DATASET_PUBLISHED_DIR=~/adlc-dataset/published python3 -m pytest tools/dataset -q   # with datasets installed
```

## Expected vs Actual

- Expected: `article_numbers.py` reads the published revision and prints the numbers; the load test compares 948 with 948.
- Actual: `article_numbers.py` exits with the MismatchError above; the load test expects 952.

## Environment

macOS, Python 3.9 (system) and 3.11 (uv, for `datasets`), toolkit 6.0.2.

## Root Cause

Prior lessons consulted:
- LESSON-957 — A provider request tested only against canned replies can be one the configured model rejects (score 2)
- LESSON-736 — An ES-module 'run when invoked directly' guard that compares path strings silently does nothing under a symlinked path (score 2)
- LESSON-752 — Before moving text out of a SKILL.md, list every harness that reads it by path (score 2)
- LESSON-954 — A permission source shared across harnesses is the lowest common denominator (score 1)
- LESSON-949 — A value scrubbed from a fixture comes back through a test that pins it (score 1)

None describes this failure. LESSON-957 is its cousin: fixtures that never held the real data's shapes.

Both checks pass on REQ-671's small fixture tree and fail only on the real corpus, because the fixture holds neither shape:

1. **Two readings of one rule.** `export.py` `add_references` resolves a citation by `(prefix, number)` through `_ref_key`, "whatever its zero padding", so the unpadded `LESSON-7` that TASK-105 writes in a code span (a test name's example of a bad id) is written `resolved`: LESSON-007 is present. `article_numbers.py` `_check_agreement` re-derived the rule by comparing id strings, so `LESSON-7` was absent and the reader refused the whole dataset. Its in-degree count used the same string key, so an unpadded citation would also have been counted as a second id rather than toward its lesson.
2. **`str.splitlines` is not a JSON Lines reader.** It also breaks at U+2028, U+2029, `\x1c` to `\x1e`, `\x85`, `\v` and `\f`. JSON encodes none of them as escapes, and four occur in 6.0.2 record bodies, so `test_local_export_loads_with_datasets` counted 952 lines in a 948-record file. `test_dataset_publish.py`'s `_rewrite_records` read the same way; its fixture has no such character, so it had not failed.

The export, the published files and `publish.py`, which splits on `\n`, were correct.

## Resolution

- `article_numbers.py` keys citations as the export does: `_ref_key` gives `(prefix, number)`, `_present` maps each key to the record's own id, `_check_agreement` compares keys, and a new `indegree()` counts a resolved citation under the cited record's own id, so `LESSON-7` counts toward LESSON-007.
- The tests read JSON Lines through one helper, `dataset_helpers.jsonl_records`, which splits on `\n` alone; the load test and `_rewrite_records` use it.
- Three regression tests, named `bug330`: an unpadded citation in an exported fixture is resolved by the export and accepted by the reader, and counts toward the lesson's own id; a citation marked resolved that no record answers still refuses (the benign path's twin); the helper counts records holding U+2028, U+2029 and `\x1c` as one each. On the unfixed tree the first fails (`BUG-006 cites TASK-2 as resolved, but it is not in data/train.jsonl`) and the third fails (no helper); all three pass after the fix.

## Files Changed

- `tools/dataset/article_numbers.py`
- `tools/dataset/tests/dataset_helpers.py`
- `tools/dataset/tests/test_dataset_article.py`
- `tools/dataset/tests/test_dataset_export.py`
- `tools/dataset/tests/test_dataset_publish.py`

## Deployment

- Merged as #437 (`1c3719c`). The fix is in maintainer tooling only, so there is no deploy target; the published dataset did not change.
- Re-run on 2026-12-12 against the cloned tag `v6.0.2-a9a778f445b4` with `ADLC_DATASET_PUBLISHED=1` and `datasets` installed: 462 passed. The one failure, `test_readme_records_urls_after_publish`, also needs the article's URL in the README and waits for the article. `article_numbers.py` prints every number for the published revision.

## Lessons

- LESSON-958 — a checker that re-derives its writer's rule diverges on the first real input the fixture lacks; read JSON Lines by splitting on `\n`.
