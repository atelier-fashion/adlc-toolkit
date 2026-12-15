---
id: LESSON-961
title: "A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate"
component: "tools/delegate"
domain: "adlc"
stack: ["python", "javascript"]
concerns: ["correctness", "verification", "silent-failure"]
tags: ["spec-attack", "settle", "done", "record", "self-report", "state-machine"]
req: REQ-740
created: 2026-12-15
updated: 2026-12-15
kind: process
evidence: "3f3a082: REQ-740's Phase-5 panel found that tools/delegate/spec_attack.py settle moved findings to `fixed` while the spec at HEAD was still the attacked one, and done ended Phase 1 on a changed spec with no /validate attempt after revalidateFrom; both now refuse, pinned by test_settle_refuses_fixed_findings_on_an_unchanged_spec and test_done_refuses_a_changed_spec_not_validated_again in tools/delegate/tests/test_spec_attack.py."
confidence: high
enforcement: "test:tools/delegate/tests/test_spec_attack.py"
generalizes: []
supersedes: []
---

## What Happened

REQ-740's design rule was "stdlib Python decides, the session proposes". The state
machine in `spec_attack.py` still took two facts on the session's word. `settle`
recorded critical and major findings as `fixed` without checking whether the spec
had changed since the attack. `done` ended Phase 1 on a spec the fix pass had changed
without checking that `/validate` had run again. `check`, the PR section and
telemetry all read the record, so a session that edited nothing would have shipped
with every check green. Three Phase-5 reviewers found it independently. The arbiter
upheld it.

## Lesson

When a step writes a state transition that claims something about an artifact
("fixed in the spec", "validated again", "item removed"), the step must test the
artifact itself before it writes. Compare the spec's hash at `HEAD` with the recorded
base. Compare the recorded attempt count with the base the record set. Check the
section for the item. Keep the claim as proposal input, and refuse with a line that
names the missing evidence, so the session knows what to do.

## Why It Matters

A binding check that reads only the record proves that the record is consistent with
itself, not that the work happened. Every later gate inherits the gap, and it is
invisible in a green run.

## Applies When

Writing or reviewing a `tools/delegate` subcommand, a workflow leaf's status handling,
or any gate that advances a stage from a session's or a model leaf's report.
