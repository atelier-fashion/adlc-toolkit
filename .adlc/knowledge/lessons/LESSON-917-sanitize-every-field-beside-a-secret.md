---
id: LESSON-917
title: "Printing a secret on a surface makes every caller-supplied field on that surface attack surface: sanitize the whole surface, not the lines you added"
component: "adlc/sprint"
domain: "adlc"
stack: ["python"]
concerns: ["security", "unattended", "correctness"]
tags: ["exec-engine", "dashboard", "token", "terminal-escape", "sanitize", "render-row", "phase-5", "same-uid"]
req: REQ-720
created: 2026-11-30
updated: 2026-11-30
kind: domain
evidence: "REQ-720 Phase 5, merged as 8be1d5c: the security auditor found that render_row printed Rule B evidence and notes raw, and caller_guard wrote the request's own execRun text into that evidence, so a request could put ESC sequences into the dashboard row right after the new answer line holding a live token, and reissue reprinted the row on demand. REQ-719 had sanitized state fields but not evidence or notes. Fixed by passing every row field through _one_line and recording the marker as its repr; tools/adlc/tests/test_req720_answer_token.py::test_a_row_shows_what_a_caller_sent_on_one_printable_line failed with the fix reverted and passed with it, and the Step D re-check found reject's reason and abort's decidedBy still raw, fixed and pinned by test_the_text_an_abort_or_reject_carries_is_printed_on_one_line."
confidence: high
enforcement: "test:tools/adlc/tests/test_req720_answer_token.py"
generalizes: [LESSON-781]
supersedes: []
---

## What Happened

REQ-720 added a one-time answer token to the exec supervisor's dashboard row for a blocked
run. The new lines were built carefully. The row's older lines were not: Rule B evidence and
notes were printed as recorded, and one evidence line was built from a field of the request
itself. Before REQ-720 that was a cosmetic defect. With a token on the next line, a request
could move the cursor and overwrite the operator's copy of the `answer` line, and `reissue`,
newly accepted for blocked runs, reprinted the row whenever the attacker asked. A review of the
diff alone would have missed it: the unsafe lines were not in the diff. The Phase-5 security
auditor read the whole function. Its Step D re-check then found two more caller-text lines on
the same terminal, `reject`'s reason and `abort`'s "aborted by".

## Lesson

When a change starts printing a secret on a surface (a dashboard, a log line, a status row),
the threat model of that surface changes, not just of the new lines. Every field rendered there
that a caller can influence can now be used to hide, overwrite or redirect the secret. Census
the whole surface when the secret is added: each line of it, where each value comes from, and
whether it passes through the one sanitizer. Treat a verb that reprints the surface on demand
as part of the attack. Pin it with a test that sends control characters through every
caller-reachable field and asserts the printed output holds none.

## Applies When

Adding a token, digest, URL with a credential, or any secret to output a person reads or
copies from, especially a terminal another process can write to through a request, a state
file or a log. Also when making an existing verb reprint such output.

## Related

- LESSON-781: a verb that mints or prints a secret is approval surface; this lesson extends it
  from the verb to the surface it prints on.
