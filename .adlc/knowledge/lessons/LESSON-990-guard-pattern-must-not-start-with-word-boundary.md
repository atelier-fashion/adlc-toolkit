---
id: LESSON-990
title: "A guard pattern run over every shipped file must not start with \\b: a scheme glued to an identifier (x_https://host) slips past it"
component: "adlc/plugin-dist"
domain: "adlc"
stack: ["python", "regex"]
concerns: ["security", "privacy"]
tags: ["scan-guard", "regex", "word-boundary", "remote-host", "claude-directory", "fail-closed"]
req: REQ-752
created: 2026-12-18
updated: 2026-12-18
kind: domain
evidence: "REQ-752 Phase-5 Minor finding on tools/plugin-dist/build.py ('remote-host pattern's word boundary misses a scheme glued to a word (x_https://host)'), fixed before merge 9fde3958; tools/plugin-dist/build.py:142 (_REMOTE_HOST, no leading boundary); test_key_name_with_a_remote_host_fails[x_https://glued.host] in tools/plugin-dist/tests/test_scan_guard.py:219"
confidence: high
enforcement: test:tools/plugin-dist/tests/test_scan_guard.py
generalizes: []
supersedes: []
---

## What Happened

REQ-752 added a build check that refuses a kept file naming both a delegate key name and
a remote host. The first version of the remote-host regular expression started with `\b`.
`_` is a word character, so in `x_https://host` there is no boundary between `_` and `h`.
The pattern never matched there, and a host could sit in a shipped file next to a key name
without the build noticing. The Phase-5 panel raised it as a Minor finding. The fix dropped
the leading boundary, so the scheme matches wherever it starts, and added `x_https://glued.host`
to the parametrized cases that must fail the build.

## Lesson

A pattern that guards what may ship, run over every kept file, should match its target
anywhere in the text. Do not anchor it on `\b` or on `(?<!\w)`. Those anchors fit a
search for a whole word, but a guard needs the opposite: any occurrence counts, including
one glued to an identifier, a string prefix or an escape. Narrow false positives with
what follows the match (for example, a loopback lookahead for `localhost`, `127.x` and
`[::1]`), not with what precedes it. Every guard pattern gets a test case where the target
is glued to a word character.

## Why It Matters

The guard exists to fail closed. A leading boundary turns it into a check that a
careless or adversarial spelling passes without a word of warning, and the build reports
the tree clean. The portal scan this guard stands in for does not need a word boundary
to flag the file.

## Applies When

Writing or reviewing a regular expression that a build, lint or scan applies to every
file to refuse a URL, host, credential name or other forbidden text, and especially when
the pattern starts with `\b` or a negative lookbehind for word characters.
