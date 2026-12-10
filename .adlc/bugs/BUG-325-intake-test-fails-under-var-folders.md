---
id: BUG-325
title: "intake.test.sh's BUG-296 '/var/folders' case fails when the suite itself runs under /var/folders"
status: open
severity: low
created: 2026-12-10
updated: 2026-12-10
component: "adlc/intake"
domain: "adlc"
stack: ["sh"]
concerns: ["testing", "portability"]
tags: [intake, bug-296, tmpdir, var-folders, plugin-sandbox, follow-up-6.0.1]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

`partials/tests/intake.test.sh` (line 394) asserts that `adlc_intake_cleanup` keeps a path reached as `/var/folders/../<root>/…`, which it means as a path outside the temp roots. When the suite runs from a sandbox under macOS's `/var/folders` (`plugin-sandbox.sh`'s `suite_partials`, in every release-gate run on 2026-12-10), `<root>` is itself under `/var/folders`. The path then resolves inside a temp root, the cleanup correctly removes it, and the case reads `removed`. It passes from a checkout outside `/var/folders`.

## Expected Behavior

The case builds its "outside every temp root" path from a directory that is outside them wherever the suite runs, or it skips with a reason when it cannot.

## Resolution

(open: 6.0.1)

## Files Changed

(open)
