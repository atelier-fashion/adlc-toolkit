---
id: LESSON-992
title: "A shipped install can keep a fence's command text and leave out the script it runs: read an absent entry point as reaching nothing, but keep a present script with a missing module refused"
component: "adlc/tools/adlc/fence-census"
domain: "adlc"
stack: ["python", "bash"]
concerns: ["security", "fail-closed"]
tags: ["fence-census", "exec-safety", "optional-executables", "adlc-read", "claude-directory", "plugin-dist"]
req: REQ-752
created: 2026-12-18
updated: 2026-12-18
kind: domain
evidence: "REQ-752 TASK-458 (pipeline-state note: without OPTIONAL_EXECUTABLES the built tree left 4 exec fences unrouted and exec_prompt refused to build); tools/adlc/fence_census.py:1370 (OPTIONAL_EXECUTABLES); test_every_fence_routes_without_the_delegate_files and test_a_read_bin_with_a_missing_module_is_still_unreadable in tools/adlc/tests/test_fence_census.py:853; merged as 9fde3958"
confidence: medium
enforcement: test:tools/adlc/tests/test_fence_census.py
generalizes: []
supersedes: []
---

## What Happened

REQ-752 removed `tools/delegate/` from the Claude directory build. The skills still carry
the fences that call `$ADLC_READ_BIN`, because each one has a fallback when the delegate
gate reports no binary. The fence census reads the files every executable a fence runs
can reach. With the entry point gone it read the `$ADLC_READ_BIN` reach as unreadable, left
four exec fences unrouted, and `exec_prompt` refused to build. The fix added
`OPTIONAL_EXECUTABLES`, which maps an entry point an install may leave out to its file. An
absent entry point now means the fence reaches nothing from that install. A present entry
point with a module missing (an `adlc-read` without `_common.py`) is still unreadable, and
its fences stay unrouted. Tests cover both cases and the symlink route, where the files are
present and the reach is read as before.

## Lesson

When a distribution leaves a script out but keeps the skill text that names it, an audit
of what fences execute must tell "not installed" from "installed and broken". Treat only
an absent entry point as reaching nothing, and only for entry points declared optional,
with the reason. Keep a present entry point whose reach cannot be read refused, so a
partial or tampered install fails closed. Test all three states: absent, present and
complete, and present with a piece missing.

## Why It Matters

Treating every unreadable reach as "absent" would let a broken or tampered install pass
the census unread. Treating every absent script as broken blocks any build that trims
optional tooling. Either mistake shows up only when the trimmed tree is built, late in a
release.

## Applies When

A build or plugin distribution excludes a tool that skills reach through a variable or
gate, or a reach, safety or census check starts failing as "unreadable" after files were
removed from a shipped tree.
