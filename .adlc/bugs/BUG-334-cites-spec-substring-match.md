---
id: BUG-334
title: "spec_attack.py's `_cites_spec` treats any substring of the spec text as a file the spec names, so a refutation citing an unrelated file can stand"
status: resolved
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "tools/delegate"
domain: "adlc"
stack: ["python"]
concerns: ["correctness", "verification", "silent-failure"]
tags: [spec-attack, arbiter, refutation, evidence, substring-match, br-4, adversary]
introduced_by: [REQ-740]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

REQ-740 BR-4 lets the spec arbiter's refutation of an adversary finding stand only
when its evidence cites "lines it read in the spec or the files the spec names".
`_cites_spec` in `tools/delegate/spec_attack.py` (line 778 at `a4220b2`) checks that
rule like this:

```python
if path and (path == spec or path in spec_text):
```

`path in spec_text` is a plain substring test. A cited path counts as named by the
spec whenever its text appears anywhere in the spec: inside a longer path, inside a
word, or in prose. `a.py`, `README.md` and `run.sh` each match a spec that names
`data.py`, `docs/README.md` or `partials/tests/run.sh`. A refutation whose evidence is
an unrelated file therefore passes the BR-4 check and retires a finding.

## Reproduction Steps

1. Take a spec whose text contains `tools/delegate/arbiter.py`.
2. Judge a decline whose refutation cites `r.py:10` (or `arbiter.py:5` from another
   directory) through `judge_finding(..., spec=<spec>, spec_text=<text>)`.

## Expected Behavior

Only the spec itself, or a path the spec names as a whole path token, counts. A
substring of another path or word does not.

## Actual Behavior

`_cites_spec` returns `True`, and the refutation stands.

## Environment

- Platform: every engine (the solo path and the workflow engine both call `spec_attack.py`)
- Version: adlc-toolkit `main` at `a4220b2`

## Evidence

Found in the REQ-744 BR-10 pilot on REQ-740's diff. The old panel's reflector,
correctness-reviewer and security-auditor raised it as F2 (Major after a LESSON-906
escalation), and the arbiter upheld it. Both new-panel runs raised it too (N3 and F4,
Minor). Re-checked at `a4220b2`, `tools/delegate/spec_attack.py:783`. `git blame`
attributes it to `f626aac` (REQ-740).

## Root Cause

Prior lessons consulted:
- LESSON-961 — A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate (score 13)
- LESSON-963 — A check on another module's output must be tested against that module's writer, not a shape remembered from reading it (score 12)
- LESSON-964 — A clean-worktree check must exclude the files the tool itself keeps in that worktree (score 8)
- LESSON-904 — A message that quotes a name the project chose can be moved to any class by that name: match the part no name can hold, and try that arm before the arms a name can reach (score 8)
- LESSON-614 — A governance config needs a recognizer, not a reader — and a differential oracle, not one author's corpus (score 8)

`_cites_spec` (`tools/delegate/spec_attack.py:778-785` at `885a200`) decided whether a
cited path is "a file the spec names" with `path in spec_text`, a substring test over the
whole spec. The spec has no notion of a path token there: any cited path whose text
occurs inside a longer path (`arbiter.py` in `tools/delegate/arbiter.py`), inside a word
(`a.py` in `data.py`), or in prose counted as named. `judge_finding` then let the
refutation stand and the finding was declined.

The rule exists only here. `cmd_judge` is its one caller, and the workflow engine
(`workflows/adlc-sprint.workflow.js`) judges spec-mode declines through a shell leaf that
runs `spec_attack.py judge`, so it holds no copy. `arbiter.py` checks citations against
the tree (`CF._PATH_CITE_RE` / `CF._TEST_CITE_RE` plus membership), never against spec
text, so it has no such rule either.

LESSON-963 applies to the test: the regression case runs the real `record` → `propose`
→ `judge` path, so the cited path is the one `_cited_path` extracts from the checker's
evidence, not a hand-made string.

## Resolution

A path the spec names is now a whole path token. `_named_paths` splits the spec text
into maximal runs of the characters a cited path may hold (`[A-Za-z0-9_./-]`, the
charset of `CF._PATH_CITE_RE`), so whitespace, backticks, brackets, quotes, commas and a
`:line` suffix all end a token. Each token drops a leading `./` (as `_cited_path` does for
the cited side) and a trailing sentence period, and nothing else. `_cites_spec` accepts a
cited path only when it equals the spec's own path or one of those tokens exactly, so
`dir/file` and `other/dir/file` are different paths in both directions. The
`test:<path>::<name>` form still works: its path is extracted first, as before.

Tests citing BUG-334 were added in `tools/delegate/tests/test_spec_attack.py`: the
report's reproduction through `record`/`propose`/`judge` (`r.py:10` and `arbiter.py:5`
overturned, `tools/delegate/arbiter.py:5` stands, against a spec naming
`tools/delegate/arbiter.py`), and a table of token boundaries. Both failed before the fix
(`assert ['declined', ...] == ['fixed', 'fixed', 'declined']`; `AssertionError: r.py:10`)
and pass after it. Regression tests are off for this project, so they are not recorded
in `regression_tests`.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `tools/delegate/spec_attack.py` — `_NAMED_PATH_RE`, `_named_paths`; `_cites_spec` matches whole path tokens
- `tools/delegate/tests/test_spec_attack.py` — two BUG-334 tests
- `.adlc/bugs/BUG-334-cites-spec-substring-match.md` — root cause and resolution

## Deployment

- Merged: #462, squash `f6ccb1b`, 2026-12-16.
- No deploy target: the toolkit has no staging, production or iOS deploy. It ships when
  `main` moves.
- Regression tests: off for this project. Set `bugfix.regression_test: required` in
  `.adlc/config.yml` to turn them on. The BUG-334 tests in
  `tools/delegate/tests/test_spec_attack.py` were added anyway.
- Lesson: `.adlc/knowledge/lessons/LESSON-971-a-named-path-is-a-whole-token-not-a-substring.md`.
  A check that free text names a path must match whole path tokens, not substrings.
