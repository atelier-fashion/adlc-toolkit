---
id: BUG-344
title: "The exec sandbox re-hashes the resolved gh, python3 and git binaries on every manifest verification, about 7.6 GB of SHA-256 in one exec test, which makes the Python suite take hours"
status: open
severity: low
created: 2026-12-18
updated: 2026-12-18
component: "tools/adlc/exec_safety"
domain: "adlc"
stack: ["python"]
concerns: ["performance", "security"]
tags: [exec-safety, sha256, manifest, rule-b, test-suite-duration]
introduced_by: []
attribution: none
regression_tests: []
regression_waiver: ""
---

## Description

`python3 -m pytest tools` runs for hours (10,203 tests; 11% after 30 minutes on macOS and
on Linux), which is BUG-343's cause. The exec tests are most of it.
`test_exec_launch.py::test_exit_classification` takes about 10 seconds, the same at v6.0.2,
and a profile puts 4.4 of them in `hashlib` update calls, all from
`exec_safety.sha256_file`.

Counting the calls in that one test: 15,032 hashes of 200 files, 7,629 MB in all.
`/usr/local/bin/gh` (37 MB), `python3.13` (29 MB) and `git` (3 MB) are each hashed 101
times, by `_compute_manifest` and by `verify_manifest`, which runs at three points per
operation (`exec_safety.py` lines 1043, 1062, 1085) and re-hashes every resolved binary
and install file each time.

## Reproduction Steps

1. Wrap `exec_safety.sha256_file` to count calls and bytes, then run
   `pytest tools/adlc/tests/test_exec_launch.py::test_exit_classification`.
2. About 15,000 calls and 7.6 GB.

## Expected Behavior

A verification costs about one hash of each file that changed since it was last hashed.

## Actual Behavior

Every verification hashes everything again.

## Environment

- toolkit 6.1.0, Linux container (4 cores) and macOS; same at v6.0.2

## Root Cause

`verify_manifest` is Rule B's tamper check, and it recomputes every digest because nothing
records what was already hashed.

## Resolution

Open. The check is a safety control, so a cache has to be one a tamperer cannot satisfy
while changing the file. One candidate: reuse a digest while the file's `st_dev`,
`st_ino`, `st_size`, `st_mtime_ns` and `st_ctime_ns` are all unchanged. `ctime` cannot
be set back by an unprivileged writer, so a rewrite in place shows. Whether that is
strong enough for Rule B needs its own design and review.

## Regression Test

To come with the fix: a count of `sha256_file` calls across repeated verifications of an
unchanged manifest, and a changed file still caught.

## Files Changed

None yet.
