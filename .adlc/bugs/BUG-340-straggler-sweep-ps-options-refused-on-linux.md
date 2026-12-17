---
id: BUG-340
title: "The /sprint exec straggler sweep runs `ps eww -axo`, which procps-ng (Linux) refuses, and reads the empty output as no stragglers, so a run's leftover processes are never swept on Linux"
status: resolved
severity: medium
created: 2026-12-17
updated: 2026-12-17
component: "tools/adlc/sprint_exec"
domain: "adlc"
stack: ["python", "procps"]
concerns: ["portability", "silent-failure", "process-cleanup"]
tags: [sprint-exec, straggler-sweep, ps, procps-ng, linux, macos, reap]
introduced_by: []
attribution: unknown
regression_tests:
  - tools/adlc/tests/test_exec_launch.py::test_bug340_the_sweep_options_list_processes_here
  - tools/adlc/tests/test_exec_launch.py::test_bug340_a_ps_that_fails_is_not_read_as_no_stragglers
  - tools/adlc/tests/test_exec_launch.py::test_bug340_an_unlisted_sweep_holds_the_run
  - tools/adlc/tests/test_exec_launch.py::test_straggler_sweep_is_scoped_to_its_own_run
regression_waiver: ""
---

## Description

When a `/sprint --exec` launch ends, `Orchestrator.reap` kills the leader's process group
and sweeps stragglers: live processes whose environment carries `ADLC_EXEC_RUN=<req>` and
the run's tag. `sprint_exec.stragglers()` lists them with:

```python
subprocess.run([PS, "eww", "-axo", "pid=,command="], stdout=subprocess.PIPE,
               stderr=subprocess.DEVNULL, ...)
```

macOS's `ps` accepts that mix of BSD letters and dashed options. procps-ng, the `ps` on
Linux (4.0.4 here), refuses it and exits 1:

```
error: must set personality to get -x option
```

Its stderr was discarded and its exit status never read, so the sweep parsed empty output
and answered "no stragglers". On Linux the sweep therefore never killed a leftover process,
and `reap` never reported "stragglers survived the sweep", so a run with a live leftover
was not held for a person.

## How it was found

`test_straggler_sweep_is_scoped_to_its_own_run` failed on Linux, timing out after 60s
"waiting for the three processes to start": the sweep could not see processes it was
meant to find. It failed the same way run alone, so it was not machine load. It turned up
while checking the exec suites after #489. `test_exec_launch.py:657`, which waits for
the sweep to report none left, passed on Linux for the wrong reason.

## Fix

- `PS_ARGS = ("axeww", "-o", "pid=,command=")`: BSD letters with no dash, then `-o`.
  procps-ng accepts it, and macOS's BSD `ps` reads the same letters (`a`, `x`, `e` for
  the environment, `ww` for full width).
- `stragglers()` raises `SweepUnavailable`, naming `ps`'s message, when `ps` cannot run
  or exits non-zero. An empty list would say none are left when none were looked for.
- `reap` treats an unlisted sweep as a survivor: it still sends every kill, then returns
  `unknown: the sweep could not list processes (...)`, so the run is blocked with that
  reason, as a surviving straggler blocks it.

## Verification

- Without the fix, on Linux (procps-ng 4.0.4), four tests fail:
  `test_straggler_sweep_is_scoped_to_its_own_run` and the three `test_bug340_*` tests.
  With the fix all four pass.
- Not run on macOS in this change: `axeww -o pid=,command=` is the BSD spelling macOS's
  `ps` documents, but a Mac run of `test_bug340_the_sweep_options_list_processes_here` and
  the straggler test should confirm it.
