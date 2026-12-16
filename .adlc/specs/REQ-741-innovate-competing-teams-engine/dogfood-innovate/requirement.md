---
id: REQ-001
title: "top_words: the n most frequent words in a text"
status: approved
deployable: true
created: 2026-12-15
updated: 2026-12-15
component: "textstats/ranker"
domain: "text"
stack: ["python"]
concerns: ["performance"]
tags: ["frequency", "ranking"]
lane: "full"
lane_reason: "dogfood fixture for the REQ-741 bake-off"
lane_forced: true
---

## Description

Callers want the most frequent words in a text, with their counts, without writing the
counting and tie-breaking themselves. Add `top_words(text, n)` to the library.

## Business Rules

- [ ] BR-1: `top_words(text, n)` returns a list of `(word, count)` tuples for the `n` most frequent words of `text`, where words are those `textstats.basic.words` yields.
- [ ] BR-2: The list is ordered by count, highest first; words with equal counts are ordered alphabetically.
- [ ] BR-3: When `n` is larger than the number of distinct words, every distinct word is returned. When `n` is 0 or negative, the result is an empty list.
- [ ] BR-4: A `text` that is not a `str` raises `TypeError`, and an `n` that is not an `int` (a `bool` included) raises `TypeError`.
- [ ] BR-5: The existing `textstats.basic` behaviour is unchanged.

## Acceptance Criteria

- [ ] AC-1: `top_words("b a b c a b", 2)` returns `[("b", 3), ("a", 2)]`.
- [ ] AC-2: `top_words("x y z", 3)` returns `[("x", 1), ("y", 1), ("z", 1)]` (ties alphabetical).
- [ ] AC-3: `top_words("one two", 10)` returns both words, and `top_words("one two", 0)` and `top_words("one two", -1)` return `[]`.
- [ ] AC-4: `top_words(3, 1)`, `top_words("a", "1")` and `top_words("a", True)` each raise `TypeError`.
- [ ] AC-5: `words` and `word_count` in `textstats.basic` behave as before (regression guard).

## Assumptions

- Texts fit in memory.

## Out of Scope

- Stop-word removal, stemming, and languages beyond a-z.

## Innovation Brief

**Fixed interface:** `top_words(text: str, n: int) -> list[tuple[str, int]]` in `textstats/ranker.py`

**Open axes:**
- the counting and selection algorithm
- the module's internal structure

| Criterion | Weight | Measure |
|---|---|---|
| correctness | 3 | test: AC-1 |
| speed | 2 | benchmark: top-200k |
| clarity | 1 | review: one obvious place to change the tie-break rule |

| Benchmark | Command | Direction |
|---|---|---|
| top-200k | `python3 bench/top_words.py` | lower-is-better |

| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design if no constraint but the brief applied. |
| invert | Remove the need for the work, or attack the problem from the opposite end. |
