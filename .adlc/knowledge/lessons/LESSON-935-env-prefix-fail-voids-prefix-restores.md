---
id: LESSON-935
title: "A measured env-prefix fail voids every prefix-pass restore: guard the shape with a rule, not a list of protected commands"
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml", "copilot-cli"]
concerns: ["security", "harness-agnostic", "verification"]
tags: ["env-prefix", "deny-under-allow", "restore", "never-restore", "allowlist", "copilot", "fail-open"]
req: REQ-732
created: 2026-12-03
updated: 2026-12-03
kind: domain
evidence: "REQ-732 Phase-5 security Major (class enumerated-never-restore-fails-open), fixed in 03ab29d and confirmed by the security re-verify; test tools/adlc/tests/test_harness_copilot_render.py::test_env_prefix_fail_restores_nothing_over_a_deny, whose control with env-prefix unverified restores rm; .adlc/research/harness-probes/copilot.json (Copilot CLI 1.0.120, env-prefix-under-deny fail)"
confidence: high
enforcement: test:tools/adlc/tests/test_harness_copilot_render.py
generalizes: []
supersedes: []
---

## What Happened

The REQ-732 probe measured, on Copilot CLI 1.0.120, that `X=1 git push --force` ran without a
prompt under a `git push` allow and a `git push --force` deny (`env-prefix-under-deny` reads
`fail`), while `prefix` read `pass`. The first fix added `git push`, `git branch` and `git -C`
to `never_restore`. The Phase-5 security audit showed that list fails open: a routine `rm`,
`git reset`, `git clean` or `gh pr` entry added to `templates/permissions.yml` later would be
restored by the `prefix` pass and printed next to its deny. `restore_ok` in
`tools/adlc/harness_render.py` now refuses every restore over a deny while the adapter's
`env-prefix` record reads `fail`, at every scope, and the re-verify found no remaining path.

## Lesson

When a measured result says a whole class of spelling gets past a deny, guard the class with a
rule keyed on that measurement, not with a list of the commands you know about today. A
`prefix: pass` proves nothing about a deny once `env-prefix` reads `fail`: any allow over any
deny becomes `X=1 <denied command>`. Test the rule with a control that flips the record and
shows the restore come back, so the test proves the rule is what holds.

## Why It Matters

A closed list is correct on the day it is written and silently wrong the day someone adds an
entry to the shared allowlist. The failure is invisible in review, because the new entry is
routine and the list it is missing from lives in another file.

## Applies When

Changing `restore_ok`, `never_restore`, or any `deny_under_allow` record; re-probing a harness
version; adding a routine allow whose base also carries a deny-tier spelling. The rule keys on a
measured `fail`: if a re-probe leaves `env-prefix` `unverified`, a `prefix` pass restores again,
so check that record whenever the result file is regenerated.
