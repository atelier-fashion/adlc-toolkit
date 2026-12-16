---
id: LESSON-971
title: "A check that free text names a path must match whole path tokens, not substrings: a short cited path is inside almost any longer one"
component: "tools/delegate"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "verification", "silent-failure"]
tags: ["spec-attack", "arbiter", "evidence", "citation", "substring-match", "tokenize", "br-4", "bug-334"]
req: BUG-334
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "BUG-334 (f6ccb1b, #462): _cites_spec in tools/delegate/spec_attack.py tested `path in spec_text`, so a refutation citing r.py:10 or arbiter.py:5 counted as citing a spec that names tools/delegate/arbiter.py. tools/delegate/tests/test_spec_attack.py::test_bug_334_a_refutation_citing_part_of_a_named_path_does_not_stand failed on 885a200 (assert ['declined', ...] == ['fixed', 'fixed', 'declined']) and test_bug_334_a_named_path_is_a_whole_path_token failed (AssertionError: r.py:10); both pass after _named_paths tokenized the spec text."
confidence: high
enforcement: "test:tools/delegate/tests/test_spec_attack.py"
generalizes: []
supersedes: []
---

## What Happened

REQ-740 BR-4 lets a spec-mode refutation stand only when its evidence cites the spec or a
file the spec names. `_cites_spec` checked the second half with `path in spec_text`. Short
cited paths such as `r.py`, `a.py` and `README.md` occur inside longer paths and words, so
evidence from an unrelated file passed and retired an adversary finding. Three review
panels raised it in the REQ-744 pilot before it was filed.

## Lesson

When a gate asks whether a document "names" a path, id or other reference, split the
document into whole tokens using the same character set the reference is parsed with
(here `[A-Za-z0-9_./-]`, `CF._PATH_CITE_RE`'s). Normalize both sides the same way, for
example by dropping a leading `./` and a sentence's closing period. Then compare for
equality. Never use `in` on the raw text. Test that the shortest suffixes of a named path
(`r.py`, `arbiter.py`, `delegate/arbiter.py`) are refused, and that the usual Markdown
wrappers (backticks, brackets, `:line`, a trailing period) are still accepted.

## Why It Matters

A substring test fails open. It never refuses a real citation, so the happy-path tests stay
green. It accepts the very evidence the gate exists to reject, and the decline it lets
through removes a finding with no further review.

## Applies When

Writing or reviewing any check that decides whether a cited path, file, id or name appears
in a spec, report, diff or other free text, especially an evidence or citation rule in
`tools/delegate` (spec_attack, arbiter, cross_family) or a workflow leaf.
