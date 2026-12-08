---
id: LESSON-945
title: "A preflight that re-filters its list with a different tool than the loop it guards can wave a name through: hand the checker the raw input instead"
component: "adlc/init"
domain: "adlc"
stack: ["sh", "bash", "python", "markdown"]
concerns: ["portability", "correctness"]
tags: ["preflight", "locale", "character-class", "case-glob", "grep", "skill-fence", "harness"]
req: REQ-739
created: 2026-12-08
updated: 2026-12-08
kind: domain
evidence: "REQ-739 Phase-5 re-verify, upheld by arbiter pass 2: init/SKILL.md Step 1 built its check list with grep -x '[a-z][a-z]*' while Step 8 skipped names with case ''|*[!a-z]*); under LC_ALL=en_US.UTF-8 macOS /bin/bash 3.2 matched Cursor as [a-z]* while BSD grep dropped it, so --harness claude,Cursor passed the check and failed only at render after Steps 3-7 had written. Fixed in f876df9 (check-name splits the raw --harness value itself); test_a_utf8_locale_cannot_let_a_name_past_the_check in tools/adlc/tests/test_init_harness_preflight.py fails on the old fence and passes on the new one."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-739 moved `/init`'s harness-name check ahead of the first write. The new Step 1 fence rebuilt "the names Step 8 renders" with `grep`, while Step 8 kept its own `case` glob. Both say `[a-z]`, and in the C locale they agree. Under a UTF-8 locale on macOS, bash 3.2 reads a glob's `[a-z]` as a collation range that takes uppercase letters, and BSD grep does not. zsh and dash agreed with grep. So `Cursor` was dropped from the check and then rendered. The preflight tests all passed, because the test helper ran every fence with no `LANG` or `LC_ALL`, which is the C locale.

## Lesson

When a gate must cover what a later loop acts on, do not re-implement the loop's filter in the gate, even with the "same" pattern. Two tools reading `[a-z]` are two implementations. Give the checker the raw input and let it decide every entry, here by `check-name` splitting the comma list in Python. Then the loop's filter only ever meets input the checker already accepted. If both must stay in shell, spell the class out (`[abcdefghijklmnopqrstuvwxyz]`) or pin `LC_ALL=C` in both places. Run fence tests under a UTF-8 locale as well as C: a test environment that sets no locale hides every collation difference.

## Why It Matters

The gate exists to stop before side effects. A divergence passes the gate and fails afterwards, which is the exact failure the gate was added to prevent. The divergence also appears only on some shells and locales, so it passes CI-like test runs.

## Applies When

A skill fence, script or CI step checks a list (names, ids, paths) before a later step filters and acts on the same list, especially with a bracket range in a `case` glob, `grep` or `tr`. Also when writing tests that run shell fences through `subprocess` with a hand-built `env`, which leaves the locale unset.
