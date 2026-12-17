"""adlc phase — every record due at a phase or task boundary, in one process (REQ-748).

A full-lane ``/proceed`` run used to spend a tool round trip on each state write at a
boundary: the Gate Protocol's update, R1, R4, R5, the ``phase4`` task writes and the
lessons log-line, each its own fence and its own model turn. This command performs a
boundary's records in one call, in a fixed order, and changes nothing about any record:

- the run-outcome records go through ``tools/delegate/emit-run-outcome.sh``, the writer
  their fences called, run from this CLI's own toolkit root (REQ-669), so each record's
  bytes, its always-exit-0 rule and its ``run-outcome:`` failure line are today's
  (BR-1, BR-4, BR-5);
- the lessons log-line goes through ``tools/adlc/lessons.py log-line``;
- the Gate Protocol and ``phase4`` fields, which had no code writer, are written here
  through ``run_outcome.py``'s own atomic, merge-preserving ``write_state``.

Verbs (``architecture.md`` holds the table)::

    start N        --state R                        the Gate Protocol check only
    end N          --state R [--outcome-state P] [--run fresh|resume]
                             [--validate-attempts N] [--merge-commit SHA]
                             [--engine workflow --usage FILE|-]
    task-start T   --state R
    task-done T    --state R [--outcome-state P] [--failed yes] [--engine workflow]
    carry          --state R [--outcome-state P]   R4
    terminal       --state R [--outcome-state P] --terminal T --engine E [--reason R]   R5

Every option takes a value, and an empty value means the option is absent, so a fence
the exec runner routes binds each one through a quoted placeholder (LESSON-972).

**Two state copies (BR-1).** ``--state`` is the run's own ``pipeline-state.json`` (in the
primary worktree; under ``--exec``, the session's working copy): the Gate Protocol and
``phase4`` fields live there. ``--outcome-state`` is the primary-path copy, the file R1,
R4, R5, the lessons records and ``end 8``'s terminal record go to. Passed explicitly, it
is used as given, whether or not it exists yet (the wrapper says what a missing one
means). Left out, it is derived: ``repos[<primary>].path`` joined with the run file's
``.adlc/specs/<dir>/`` path when that spec directory exists there, else the run file
itself, the rule ``proceed/phases-telemetry.md`` states.

Order inside a call: the already-recorded check (a boundary already in the state is a
no-op that reprints its lines, its lessons line included, and exits 0, BR-9), then the
gate check (a failure prints the Gate Protocol's STOP message, writes nothing and exits
1, BR-2), then the gate or ``phase4`` write, stamped now (BR-10), then the run-outcome
records, then the lessons log-line. A run-outcome record that fails prints its
``run-outcome:`` line and the call goes on (BR-4). Every value a later step reads is
printed as ``name=<value>`` (BR-6).

Two calls tolerate a run file that is not there, because the text has them run where
that is normal: ``end 0`` before Step 0 item 8 has written it (an early call, BUG-289:
R1 still runs, no gate field is written, exit 0), and ``terminal`` after Step 8b's
teardown has removed it (R5 reads only the primary-path copy).

``--engine workflow`` is the workflow engine, which keeps no Gate Protocol: ``end N``
there writes the closing phase's ``agentUsage`` entries and its ``phaseHistory`` entry
through the same wrapper, and ``task-done`` the ``phase4.completedTasks`` append, with no
gate check (BR-8). No verb runs the REQ-747 base check (BR-3).

Exit codes: 0 done (or already recorded); 1 the gate refused, or a state file that
cannot be read or written; 2 usage. Stdlib only.
"""

import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

#: The phase names a ``phaseHistory`` entry carries, the workflow engine's
#: ``PHASE_NAMES`` with phase 8 added.
PHASE_NAMES = ("Create Worktree", "Validate Spec", "Architect", "Validate Architecture",
               "Implement", "Verify", "Create PR", "PR Cleanup and CI", "Wrapup")
VERBS = ("start", "end", "task-start", "task-done", "carry", "terminal")
TERMINALS = ("merged", "pr-ready", "blocked", "failed")
#: ``solo`` and ``legacy`` keep the Gate Protocol; ``workflow`` does not; ``exec`` is the
#: exec engine's model, which writes only ``blocked`` and ``failed`` lines.
ENGINES = ("solo", "legacy", "workflow", "exec")
TERMINAL_ENGINES = ("solo", "legacy", "exec")
TASK_RE = re.compile(r"^TASK-[0-9]{3,6}\Z")
SHA_RE = re.compile(r"^[0-9a-f]{4,40}\Z")
REASON_RE = re.compile(r"^[a-z0-9-]{0,40}\Z")
#: The ``lessons`` set whose log-line ``end 5`` prints.
PHASE5_LESSONS_KEY = "phase5"
#: How long one writer subprocess may run.
WRITER_TIMEOUT_SECONDS = 120


class UsageError(Exception):
    """Exit 2."""


class StateError(Exception):
    """Exit 1: a state file that cannot be read or written."""


class GateRefused(Exception):
    """Exit 1: the Gate Protocol's STOP."""


# --- time, root, state ----------------------------------------------------------------

def _iso_now():
    """The stamp, at the moment of the call (BR-10). Tests replace it to fix the clock."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _toolkit_root():
    """This CLI's own root, never the tree under change (BR-5, LESSON-718)."""
    import toolkit_root  # noqa: E402  (stdlib; lazy like every adlc.py import)

    return toolkit_root.toolkit_root()


def _state_writer_root():
    """The root ``run_outcome.py`` is loaded from: this CLI's own, as ``_toolkit_root``."""
    import toolkit_root  # noqa: E402

    return toolkit_root.toolkit_root()


_RUN_OUTCOME = None


def _run_outcome_module():
    """``tools/delegate/run_outcome.py`` from this CLI's own root: its ``write_state`` is
    the one writer of a ``pipeline-state.json`` layout (ADR-1)."""
    global _RUN_OUTCOME
    if _RUN_OUTCOME is None:
        try:
            path = os.path.join(_state_writer_root(), "tools", "delegate", "run_outcome.py")
            spec = importlib.util.spec_from_file_location("adlc_phase_run_outcome", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:  # noqa: BLE001 — any load failure is the documented exit 1
            raise StateError(f"adlc phase: cannot load the state writer run_outcome.py from "
                             f"the installed toolkit: {exc}") from exc
        _RUN_OUTCOME = module
    return _RUN_OUTCOME


def not_found_line(path):
    """A missing run file, said as BUG-289 says it: what it means and what to do."""
    return (f"adlc phase: state file not found: {path} (the run's own pipeline-state.json, "
            "which Step 0 item 8 creates; check the path against "
            "`.adlc/specs/REQ-xxx-<slug>/pipeline-state.json` in the primary worktree)")


def read_state(path, missing_ok=False, outcome=False):
    ro = _run_outcome_module()
    try:
        return ro.read_state(path, missing_ok=missing_ok)
    except ro.RunOutcomeError as exc:
        if not os.path.exists(path):
            if outcome:
                raise StateError(
                    f"adlc phase: state file not found: {path} (the primary-path copy, which "
                    "Step 0 item 7's lessons fence creates and R4 fills; run `carry` first, and "
                    "check --outcome-state)") from exc
            raise StateError(not_found_line(path)) from exc
        raise StateError(f"adlc phase: {exc}") from exc


def write_state(path, data):
    ro = _run_outcome_module()
    try:
        ro.write_state(path, data)
    except ro.RunOutcomeError as exc:
        raise StateError(f"adlc phase: {exc}") from exc


def _primary_entry(state):
    repos = state.get("repos") if isinstance(state, dict) else None
    if not isinstance(repos, dict):
        return {}
    for entry in repos.values():
        if isinstance(entry, dict) and entry.get("primary") is True:
            return entry
    for entry in repos.values():
        if isinstance(entry, dict):
            return entry
    return {}


def outcome_copy(opts, state):
    """The primary-path copy: ``--outcome-state`` when given, else derived from the run
    file's ``repos`` block when that spec directory exists on the primary checkout, else
    the run file (``proceed/phases-telemetry.md``)."""
    if opts["outcome_state"]:
        return opts["outcome_state"]
    run_path = opts["state"]
    path = _primary_entry(state).get("path")
    if not isinstance(path, str) or not os.path.isabs(path):
        return run_path
    spec_dir = os.path.basename(os.path.dirname(os.path.abspath(run_path)))
    directory = os.path.join(path, ".adlc", "specs", spec_dir)
    if not os.path.isdir(directory):
        return run_path
    return os.path.join(directory, "pipeline-state.json")


def lessons_root(run_path, state):
    """The worktree the lessons corpus is read from: ``repos[<primary>].worktree``, else
    the worktree that holds the run file (``<wt>/.adlc/specs/<dir>/pipeline-state.json``)."""
    worktree = _primary_entry(state).get("worktree")
    if isinstance(worktree, str) and os.path.isabs(worktree) and os.path.isdir(worktree):
        return worktree
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(run_path)))))


def _completed(state):
    value = state.get("completedPhases")
    return value if isinstance(value, list) else []


def _history(state):
    value = state.get("phaseHistory")
    return value if isinstance(value, list) else []


def _phase4(state):
    value = state.get("phase4")
    return value if isinstance(value, dict) else {}


# --- the writers this command calls ---------------------------------------------------

def _relay(proc):
    for line in proc.stdout.splitlines():
        print(line)
    for line in proc.stderr.splitlines():
        print(line, file=sys.stderr)


def run_outcome(root, *args, stdin=None):
    """One run-outcome record through the wrapper its fence called. The wrapper always
    exits 0 and says a failure in one ``run-outcome:`` line, which is relayed, and the
    call goes on (BR-4)."""
    wrapper = os.path.join(root, "tools", "delegate", "emit-run-outcome.sh")
    try:
        # Run by its path, as the fences it replaces ran it (an executable, `#!/bin/sh`).
        proc = subprocess.run([wrapper, *args], input=stdin, capture_output=True,
                              text=True, timeout=WRITER_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"run-outcome: {args[0] if args else 'emit'} could not run ({exc}) — nothing "
              "recorded; telemetry never halts the pipeline, so carry on", file=sys.stderr)
        return
    _relay(proc)


def lessons_log_line(root, outcome_path, key, corpus_root):
    """The lessons log-line, as ``adlc_lessons log-line`` prints it. Its failure is one
    ``lessons: unavailable`` line: retrieval never halts a phase."""
    script = os.path.join(root, "tools", "adlc", "lessons.py")
    try:
        proc = subprocess.run([sys.executable, "-E", script, "log-line", "--state", outcome_path,
                               "--key", key, "--root", corpus_root],
                              capture_output=True, text=True, timeout=WRITER_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"lessons: unavailable — {exc}")
        return
    if proc.returncode != 0:
        reason = (proc.stderr.strip().splitlines() or [f"lessons.py exited {proc.returncode}"])[-1]
        print(f"lessons: unavailable — {reason}")
        return
    _relay(proc)


# --- the gate -------------------------------------------------------------------------

def gate_check(state, phase):
    """Gate Protocol item 2: ``currentPhase`` is ``phase`` and the previous phase is in
    ``completedPhases`` (Phase 8 names 7, as its gate line does)."""
    current = state.get("currentPhase")
    done = _completed(state)
    if current == phase and (phase == 0 or (phase - 1) in done):
        return
    raise GateRefused(
        f"STOP — you skipped a phase: phase {phase} needs currentPhase {phase}"
        + (f" and {phase - 1} in completedPhases" if phase else "")
        + f", but the state holds currentPhase {current!r} and completedPhases {done}. "
        "Go back and complete it (proceed/phases-state.md, Gate Protocol item 2).")


def history_entry(phase, now, merge_commit=None):
    entry = {"phase": phase, "name": PHASE_NAMES[phase], "completedAt": now}
    if merge_commit:
        entry["mergeCommit"] = merge_commit
    return entry


def print_values(state):
    print(f"currentPhase={state.get('currentPhase', '')}")
    print("completedPhases=" + ",".join(str(p) for p in _completed(state)))
    print(f"currentTask={_phase4(state).get('currentTask') or ''}")


# --- verbs ----------------------------------------------------------------------------

def cmd_start(opts):
    state = read_state(opts["state"])
    gate_check(state, opts["phase"])
    print(f"gate: phase {opts['phase']} may start")
    print_values(state)
    return 0


def cmd_end(opts):
    phase, run_path = opts["phase"], opts["state"]
    root = _toolkit_root()
    if opts["engine"] == "workflow":
        return _end_workflow(opts, root)
    if phase == 0:
        return _end_0(opts, root)
    state = read_state(run_path)
    outcome = outcome_copy(opts, state)
    if phase == 8:
        return _end_terminal_record(opts, state, outcome)
    if phase in _completed(state):
        print(f"phase {phase}: already recorded — nothing written")
    else:
        gate_check(state, phase)
        now = _iso_now()
        state["completedPhases"] = _completed(state) + [phase]
        state["phaseHistory"] = _history(state) + [history_entry(phase, now)]
        state["currentPhase"] = phase + 1
        write_state(run_path, state)
        print(f"phase {phase} ({PHASE_NAMES[phase]}) completed at {now}")
        if opts["validate_attempts"] is not None:
            run_outcome(root, "record-validate", "--state", outcome, "--phase", str(phase),
                        "--attempt", str(opts["validate_attempts"]))
    if phase == 5:
        lessons_log_line(root, outcome, PHASE5_LESSONS_KEY, lessons_root(run_path, state))
    print_values(state)
    return 0


def _r1(opts, root, outcome):
    """R1 (REQ-648 BR-10): the harness stamp; ``--fresh`` on a fresh run, read by the caller
    from the progress record (LESSON-719)."""
    mode = ["--fresh"] if opts["run"] == "fresh" else []
    run_outcome(root, "record-harness", "--state", outcome, "--toolkit-root", root, *mode)


def _end_0(opts, root):
    """Step 0's boundary: the gate update, then R1. R1 is the run's, not the gate's: it
    runs when Step 0 is already recorded (a lite run's lane read records it first; a
    resume passes ``resume``, which keeps a stamp), and when the run file is not there
    yet (an early call, BUG-289), in which case no gate field is written and the call
    exits 0."""
    run_path = opts["state"]
    state = read_state(run_path, missing_ok=True)
    if state is None:
        print(not_found_line(run_path) + " — not a blocker: no gate field is written; "
              "run this call again at the end of Step 0")
        _r1(opts, root, outcome_copy(opts, {}))
        return 0
    outcome = outcome_copy(opts, state)
    if 0 in _completed(state):
        print("phase 0: already recorded — no gate field written")
    else:
        gate_check(state, 0)
        now = _iso_now()
        state["completedPhases"] = _completed(state) + [0]
        state["phaseHistory"] = _history(state) + [history_entry(0, now)]
        state["currentPhase"] = 1
        write_state(run_path, state)
        print(f"phase 0 ({PHASE_NAMES[0]}) completed at {now}")
    _r1(opts, root, outcome)
    try:
        stamp = read_state(outcome, missing_ok=True) or {}
    except StateError:
        stamp = {}
    harness = stamp.get("harness") if isinstance(stamp.get("harness"), dict) else {}
    print(f"harness={harness.get('version', '')} {harness.get('sha', '')}".rstrip())
    print_values(state)
    return 0


def _end_terminal_record(opts, run_state, outcome):
    """Step 8b item 2: the terminal record, in the primary-path copy. ``/wrapup`` writes
    it; this call writes each of its five fields only where it is missing, so a partial
    record is completed and a whole one is left byte for byte (BUG-193, LESSON-719). The
    gate is the run file's, the copy the Gate Protocol keeps."""
    state = read_state(outcome, outcome=True)
    gate_state = run_state if "currentPhase" in run_state else state
    repos = state.get("repos")
    if not isinstance(repos, dict):
        repos = run_state.get("repos") if isinstance(run_state.get("repos"), dict) else {}
    touched = [e for e in repos.values() if isinstance(e, dict) and e.get("touched", True) is not False]
    has_entry = any(isinstance(h, dict) and h.get("phase") == 8 for h in _history(state))
    done = (state.get("completed") is True and state.get("currentPhase") == 8
            and 8 in _completed(state) and has_entry
            and all(e.get("merged") is True for e in touched))
    if done:
        print("phase 8: already recorded — nothing written")
        print_values(state)
        return 0
    if 8 not in _completed(gate_state) and 8 not in _completed(state):
        gate_check(gate_state, 8)
    now = _iso_now()
    filled = []
    if state.get("completed") is not True:
        state["completed"] = True
        filled.append("completed")
    if state.get("currentPhase") != 8:
        state["currentPhase"] = 8
        filled.append("currentPhase")
    if 8 not in _completed(state):
        base = _completed(state) or [p for p in _completed(gate_state) if p != 8]
        state["completedPhases"] = list(base) + [8]
        filled.append("completedPhases")
    if not has_entry:
        state["phaseHistory"] = _history(state) + [history_entry(8, now, opts["merge_commit"])]
        filled.append("phaseHistory")
    if not isinstance(state.get("repos"), dict) and repos:
        state["repos"] = json.loads(json.dumps(repos))
    for entry in (state.get("repos") or {}).values():
        if isinstance(entry, dict) and entry.get("touched", True) is not False \
                and entry.get("merged") is not True:
            entry["merged"] = True
            if "merged" not in filled:
                filled.append("merged")
    write_state(outcome, state)
    print(f"phase 8 ({PHASE_NAMES[8]}) terminal record: wrote {', '.join(filled)}")
    print_values(state)
    return 0


def _end_workflow(opts, root):
    """The workflow engine's boundary (REQ-742 BR-4, BR-9): its leaves' ``agentUsage``,
    then the ``phaseHistory`` entry, both stamped by ``run_outcome.py``. No gate."""
    phase, state_path = opts["phase"], opts["state"]
    usage = opts["usage"]
    if usage is not None:
        if usage == "-":
            text = sys.stdin.read()
        else:
            try:
                with open(usage, encoding="utf-8") as handle:
                    text = handle.read()
            except OSError as exc:
                raise UsageError(f"--usage is not readable: {exc}") from exc
        try:
            entries = json.loads(text) if text.strip() else []
        except ValueError as exc:
            raise UsageError(f"--usage is not JSON: {exc}") from exc
        if not isinstance(entries, list):
            raise UsageError("--usage must be a JSON array")
        if entries:
            run_outcome(root, "record-agent-usage", "--entries", "-", "--state", state_path,
                        stdin=json.dumps(entries))
    run_outcome(root, "record-phase", "--phase", str(phase), "--name", PHASE_NAMES[phase],
                "--state", state_path)
    return 0


def cmd_task_start(opts):
    run_path, task = opts["state"], opts["task"]
    state = read_state(run_path)
    phase4 = _phase4(state)
    if task in (phase4.get("completedTasks") or []):
        print(f"{task}: already completed — nothing written")
        print_values(state)
        return 0
    gate_check(state, 4)
    phase4 = dict(phase4)
    phase4.setdefault("completedTasks", [])
    phase4.setdefault("failedTasks", [])
    phase4["currentTask"] = task
    state["phase4"] = phase4
    write_state(run_path, state)
    print(f"phase4: {task} started")
    print_values(state)
    return 0


def cmd_task_done(opts):
    run_path, task = opts["state"], opts["task"]
    failed = opts["failed"] == "yes"
    workflow = opts["engine"] == "workflow"
    state = read_state(run_path)
    phase4 = _phase4(state)
    key = "failedTasks" if failed else "completedTasks"
    lessons = not workflow and not failed
    if task in (phase4.get(key) or []):
        print(f"{task}: already recorded in phase4.{key} — nothing written")
    elif failed and task in (phase4.get("completedTasks") or []):
        # A completed task's commit has landed: a later failure belongs to another task.
        print(f"{task}: already completed — not recorded as failed")
        lessons = True
    else:
        if not workflow:
            gate_check(state, 4)
        phase4 = dict(phase4)
        phase4["completedTasks"] = list(phase4.get("completedTasks") or [])
        phase4["failedTasks"] = list(phase4.get("failedTasks") or [])
        phase4[key].append(task)
        if not failed:
            phase4["failedTasks"] = [t for t in phase4["failedTasks"] if t != task]
        if workflow:
            phase4.setdefault("currentTask", None)
        elif phase4.get("currentTask") in (task, None):
            phase4["currentTask"] = None
        state["phase4"] = phase4
        write_state(run_path, state)
        print(f"phase4: {task} {'failed' if failed else 'completed'}")
    if lessons and not workflow:
        lessons_log_line(_toolkit_root(), outcome_copy(opts, state), f"tasks.{task}",
                         lessons_root(run_path, state))
    print_values(state)
    return 0


def cmd_carry(opts):
    """R4 (Step 8b): copy the run file's keys the primary-path copy lacks."""
    run_path = opts["state"]
    state = read_state(run_path)
    outcome = outcome_copy(opts, state)
    if os.path.realpath(outcome) == os.path.realpath(run_path):
        print("carried: (nothing — the run has one state file)")
        print(f"outcomeState={outcome}")
        return 0
    run_outcome(_toolkit_root(), "record-carry", "--state", outcome, "--from", run_path)
    print(f"outcomeState={outcome}")
    return 0


def cmd_terminal(opts):
    """R5: the run-outcome line, built by run_outcome.py from the primary-path copy. The
    run file may be gone (Step 8b's teardown ran first): R5 reads only the other copy."""
    run_path = opts["state"]
    try:
        state = read_state(run_path, missing_ok=True) or {}
    except StateError:
        state = {}
    outcome = outcome_copy(opts, state)
    run_outcome(_toolkit_root(), "--state", outcome, "--terminal", opts["terminal"],
                "--engine", opts["engine"], "--reason", opts["reason"] or "")
    print(f"terminal={opts['terminal']}")
    return 0


COMMANDS = {
    "start": cmd_start, "end": cmd_end, "task-start": cmd_task_start,
    "task-done": cmd_task_done, "carry": cmd_carry, "terminal": cmd_terminal,
}

USAGE = ("usage: adlc phase start N | end N | task-start TASK | task-done TASK | carry | "
         "terminal --terminal T  --state FILE [options]")

#: Each option's value check. An empty value is absent.
OPTIONS = {
    "--state": None,
    "--outcome-state": None,
    "--run": ("fresh", "resume"),
    "--validate-attempts": "count",
    "--merge-commit": "sha",
    "--engine": ENGINES,
    "--usage": None,
    "--failed": ("yes",),
    "--reason": "reason",
    "--terminal": TERMINALS,
}


def _read_options(rest):
    opts, positional, i = {}, [], 0
    while i < len(rest):
        token = rest[i]
        if not token.startswith("--"):
            positional.append(token)
            i += 1
            continue
        name, eq, value = token.partition("=")
        if name not in OPTIONS:
            raise UsageError(f"unknown option {name}; {USAGE}")
        if not eq:
            if i + 1 >= len(rest):
                raise UsageError(f"{name} needs a value")
            i += 1
            value = rest[i]
        rule = OPTIONS[name]
        key = name[2:].replace("-", "_")
        if value == "":
            opts[key] = None
        elif isinstance(rule, tuple) and value not in rule:
            raise UsageError(f"{name} must be one of {', '.join(rule)}")
        elif rule == "count" and not (value.isdigit() and int(value) > 0):
            raise UsageError(f"{name} must be a positive integer")
        elif rule == "sha" and not SHA_RE.match(value):
            raise UsageError(f"{name} must be a commit sha")
        elif rule == "reason" and not REASON_RE.match(value):
            raise UsageError(f"{name} must be a halt token")
        else:
            opts[key] = int(value) if rule == "count" else value
        i += 1
    return opts, positional


def parse(argv):
    if not argv or argv[0] not in VERBS:
        raise UsageError(USAGE)
    verb = argv[0]
    given, positional = _read_options(list(argv[1:]))
    opts = {"verb": verb, "phase": None, "task": None}
    for name in OPTIONS:
        opts[name[2:].replace("-", "_")] = given.get(name[2:].replace("-", "_"))
    if not opts["state"]:
        raise UsageError("--state is required: the run's pipeline-state.json")
    wanted = 1 if verb in ("start", "end", "task-start", "task-done") else 0
    if len(positional) != wanted:
        raise UsageError(USAGE)
    if verb in ("start", "end"):
        if not (positional[0].isdigit() and 0 <= int(positional[0]) <= 8):
            raise UsageError("the phase must be a number, 0 to 8")
        opts["phase"] = int(positional[0])
    elif verb in ("task-start", "task-done"):
        if not TASK_RE.match(positional[0]):
            raise UsageError("the task must be a TASK-nnn id")
        opts["task"] = positional[0]
    elif verb == "terminal":
        if opts["terminal"] is None:
            raise UsageError(f"terminal needs --terminal, one of {', '.join(TERMINALS)}")
        if opts["engine"] not in TERMINAL_ENGINES:
            raise UsageError(f"terminal needs --engine, one of {', '.join(TERMINAL_ENGINES)}")
    # Every option belongs to the verbs that read it; checked here, from argv alone, so a
    # replay and a first call refuse the same misuse.
    phase = opts["phase"]
    rules = (
        ("terminal", verb == "terminal"),
        ("reason", verb == "terminal"),
        ("run", verb == "end" and phase == 0),
        ("validate_attempts", verb == "end" and phase in (1, 3)),
        ("merge_commit", verb == "end" and phase == 8),
        ("failed", verb == "task-done"),
        ("usage", opts["engine"] == "workflow"),
        ("outcome_state", verb in ("end", "task-done", "carry", "terminal")
         and opts["engine"] != "workflow"),
    )
    for key, allowed in rules:
        if opts[key] is not None and not allowed:
            raise UsageError(f"--{key.replace('_', '-')} does not go with this call")
    if opts["engine"] is None:
        opts["engine"] = "solo"
    if opts["engine"] == "exec" and verb != "terminal":
        raise UsageError("--engine exec goes with terminal only")
    if opts["engine"] == "workflow" and verb not in ("end", "task-done"):
        raise UsageError("--engine workflow goes with end and task-done only")
    if opts["engine"] == "workflow" and verb == "end" and phase == 8:
        raise UsageError("--engine workflow has no end 8: its merge is its own")
    return opts


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        opts = parse(argv)
        return COMMANDS[opts["verb"]](opts)
    except UsageError as exc:
        print(f"adlc phase: {exc}", file=sys.stderr)
        return 2
    except GateRefused as exc:
        print(str(exc))
        return 1
    except StateError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
