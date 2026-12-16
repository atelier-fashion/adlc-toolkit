---
id: BUG-334
title: "spec_attack.py's `_cites_spec` treats any substring of the spec text as a file the spec names, so a refutation citing an unrelated file can stand"
status: open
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

(filled during investigation)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)
