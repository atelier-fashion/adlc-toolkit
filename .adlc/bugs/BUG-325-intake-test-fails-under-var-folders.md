---
id: BUG-325
title: "intake.test.sh's BUG-296 '/var/folders' case fails when the suite itself runs under /var/folders"
status: resolved
severity: low
created: 2026-12-10
updated: 2026-12-17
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

## Root Cause

The cleanup-guard cases built their "outside every temp root" fixtures (`NONTMP`, `TROOT`) under the checkout, `$ROOT`. Wherever the checkout itself sits in a temp root, so do they: under `/var/folders` on macOS (the sandbox's `suite_partials`), and under `/tmp` too. From a checkout under `/tmp` nine cases failed, all asserting a refusal that the guard correctly did not make. `adlc_intake_cleanup` was right; the fixtures were not outside a temp root.

## Resolution

`partials/tests/intake.test.sh` picks `FIXBASE`, a fresh directory under the first of the checkout, `$HOME` and `/var/tmp` that resolves (`cd -P`) outside `/tmp`, `/var/folders` and `$TMPDIR`, each also compared by its resolved path (`/private/tmp`, `/private/var/folders`). `NONTMP`, `TROOT` and the three `..`/symlink paths that named `$ROOT` now use it. With no such directory the guard cases print one `SKIP:` line with the reason. The trap removes `FIXBASE`.

Verified: from a checkout under `/tmp`, 9 failures before and `ALL PASS` after. From `/home`, `ALL PASS` before and after. With the checkout and `$HOME` under `/tmp` and `TMPDIR=/var/tmp`, the SKIP line prints. No `.adlc-intake-guard.*` directory is left behind.

## Files Changed

- `partials/tests/intake.test.sh`: the guard fixtures live under `FIXBASE`, outside every temp root wherever the suite runs
