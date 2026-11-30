---
id: LESSON-918
title: "A hand-written reader held to a real parser only on cases someone wrote has only proven those cases: generate the inputs, and keep the generator in the suite"
component: "adlc/tools/adlc/toml-merge"
domain: "adlc"
stack: ["python", "toml"]
concerns: ["security", "correctness", "testing", "silent-failure"]
tags: ["differential-test", "fuzz", "tomllib", "fail-closed", "validator", "parser", "corpus", "phase-5", "exec-engine"]
req: REQ-721
created: 2026-11-30
updated: 2026-11-30
kind: domain
evidence: "REQ-721, merged as cd81fbb. The recorded corpus (tools/adlc/tests/toml_corpus.py) passed its differential test against tomllib while the reader still read three kinds of file tomllib rejects or reads differently. TASK-295's probing found a name defined two ways (a key for the run's path under [projects], then a [projects.\"<path>\"] header) read as an existing trust entry, and a watched key written as a table read as absent. The Phase-5 reflector's random-token fuzz found a control character in a comment read where tomllib rejects the file. Each was fixed, and a structural fuzz of 300,000 configs then found no disagreement. tools/adlc/tests/test_toml_differential.py::test_a_seeded_structural_fuzz_agrees_with_tomllib fails with either hand-written rule removed (_define_key, _comment) and passes with them."
confidence: high
enforcement: "test:tools/adlc/tests/test_toml_differential.py"
generalizes: [LESSON-716]
supersedes: []
---

## What Happened

REQ-721 taught the exec engine's TOML reader to follow multi-line arrays and strings. The
reader decides whether a sandbox posture took effect and whether a path is already trusted, so
it must never read a file more leniently than the real parser. The design held it to `tomllib`
with a corpus of about 200 recorded configs, one per rule the spec named, and that test passed.

Three disagreements were outside it. Two were found by an implementer writing configs the
spec had not listed; the third by a reviewer who generated configs at random. None was in the
constructs the requirement was about: they were in rules the reader had always had (what
defines a name, what a comment may hold). The most serious read a file a parser rejects as
"this path is already trusted".

## Lesson

A corpus written from a spec covers what the spec's author thought of, and a differential
test over it proves the reader on those files only. When a hand-written reader, validator or
matcher stands in for a real parser on a security decision, also compare the two on inputs
nobody wrote: a small grammar of the structural pieces (headers, dotted keys, quoted parts,
each value form, comments with odd characters), a fixed seed, a few thousand cases, and the
assertion that the reader refuses whenever the parser rejects. Keep that generator in the
suite, with a check that it reached each hand-written rule, so a later edit to those rules is
caught without anyone rerunning a script from a scratch directory. A fuzz whose evidence
lives only in a design document protects nothing after the next change.

## Applies When

Writing or changing code that classifies a format another program parses (config scans,
allowlist matchers, header or path parsers) where reading it wrongly fails open. Also when a
review cites a one-off fuzz run as the reason a rule is right.

## Related

- LESSON-716: a validator must parse the way the consumer does and fail closed. This lesson
  adds how to find out that it does: generated inputs, kept as a test.
