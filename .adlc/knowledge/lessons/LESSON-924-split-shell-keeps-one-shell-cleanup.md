---
id: LESSON-924
title: "Splitting one shell's steps into fences keeps its one-shell habits: print every handle a later fence needs, drop an EXIT trap that would clear it, and name it in the fence that reads it"
component: "adlc/partials/emit-step-telemetry"
domain: "adlc"
stack: ["sh", "markdown", "python"]
concerns: ["reliability", "observability"]
tags: ["cross-fence-state", "exit-trap", "skill-flag", "telemetry", "fence-census", "sprint-exec", "fence-run", "split-shell"]
req: BUG-307
created: 2026-12-01
updated: 2026-12-01
kind: process
evidence: "BUG-307. proceed/SKILL.md Phase 5 and wrapup/SKILL.md Step 4 create fences (census ids #1 and #3, b9a5cf7b) ran flag=$(skill-flag.sh create) under trap '... skill-flag.sh clear \"$flag\" ...' EXIT and printed nothing. tools/adlc/tests/test_bug307_skill_flag_threaded_under_exec.py failed 9 of 10 cases on the unfixed tree, first 'the create fence printed no flag path: create_rc=0 ... fence_run_bad_value: proceed/SKILL.md#2:901fb63a: value for flag does not match', and the resolution fence answered 'flag is not a value this fence takes (it takes: none)'. It passes 10 of 10 once the create fence prints flag=<path> with no trap and the resolution fence passes \"$flag\" as $3."
confidence: high
enforcement: test:tools/adlc/tests/test_bug307_skill_flag_threaded_under_exec.py
generalizes: []
supersedes: []
---

## What Happened

REQ-424 wrote its skill telemetry for one shell: create a flag, `trap` its removal on `EXIT`,
mark, call, resolve. REQ-522 split those steps into separate fences, since fences share no shell
state, and kept the state in the flag's sidecar. Its design says the flag path is "a literal the
skill threads through". Two one-shell habits came along unchanged:

- the create fence captured the path in a variable and printed nothing, so nothing could
  thread it;
- the `trap … EXIT`, once cleanup on abort, now removed the flag and its `start_s` mark
  whenever the create fence ended.

The resolution fence relied on `$flag` being set, but only the partial it sources reads it. The
exec census finds a fence's values only in the fence's own text, so the runner had no `flag` to
bind. Every exec record said `no-flag`, and a Codex session invented a flag file to get past
the gate fence (LESSON-914 is the same split, seen from the tests).

## Lesson

When steps that ran in one shell move into separate fences, reread every construct whose
lifetime was that shell:

- A value a later fence needs (a temp path, an id, a flag) must be printed by the fence that
  makes it, as `name=<value>`, with prose saying where it goes. A variable assignment alone
  reaches no one.
- An `EXIT` trap that cleans up that value fires at the end of the first fence. Drop it, and
  let the last fence that uses the value clean it up. Accept that an aborted run leaves the
  value behind.
- A fence that needs the value must name it in its own text, for example by passing it as an
  argument to a sourced function. A variable that only a sourced partial reads is invisible
  to anything that reads the fence, the exec census included.

## Why It Matters

Each piece fails silently. The resolver records `fallback` / `no-flag`, which looks like a
plausible outcome, not a broken protocol. Under an unattended runner, a
session that cannot get the value improvises one, outside any route the toolkit audited.

## Applies When

- Moving shell steps from one fenced block into several, or reviewing a skill that already did.
- A fence uses `trap … EXIT`, `mktemp`, or `x=$(…)` for something a later fence reads.
- A fence sources a partial whose function reads a caller variable, and the fence runs under
  `fence-run` (`adlc sprint-exec`).
