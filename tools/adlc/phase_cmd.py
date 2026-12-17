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
  with the same atomic, merge-preserving write ``run_outcome.py`` uses.

Verbs (``architecture.md`` holds the table)::

    start N        --state S                       the Gate Protocol check only
    end N          --state S [--run fresh|resume] [--validate-attempts N]
                             [--merge-commit SHA] [--engine E] [--usage FILE|-]
    task-start T   --state S
    task-done T    --state S [--failed yes|no] [--engine E]
    carry          --state S                       R4
    terminal       --terminal T --state S --engine E [--reason R]   R5

Every option takes a value, and an empty value means the option is absent, so a fence
the exec runner routes binds each one through a quoted placeholder (LESSON-972).

``--state`` is the run's state file in the primary worktree. The primary-path copy is
``repos[<primary>].path`` joined with this file's ``.adlc/specs/<dir>/`` path; when it
does not exist, or is this file, every record goes to ``--state``. The Gate Protocol and
``phase4`` writes go to ``--state``; R1, R4, R5, the lessons log-lines and ``end 8``'s
terminal record to the primary-path copy, the copies today's steps write them to (BR-1).

Order inside a call: the already-recorded check (a boundary already in the state is a
no-op that reprints its lines and exits 0, BR-9), then the gate check (a failure prints
the Gate Protocol's STOP message, writes nothing and exits 1, BR-2), then the gate or
``phase4`` write, stamped now (BR-10), then the run-outcome records, then the lessons
log-line. A run-outcome record that fails prints its ``run-outcome:`` line and the call
goes on (BR-4). Every value a later step reads is printed as ``name=<value>`` (BR-6).

``--engine workflow`` is the workflow engine, which keeps no Gate Protocol: ``end N``
there writes the closing phase's ``agentUsage`` entries and its ``phaseHistory`` entry
through the same wrapper, and ``task-done`` the ``phase4.completedTasks`` append, with no
gate check (BR-8). No verb runs the REQ-747 base check (BR-3).

Exit codes: 0 done (or already recorded); 1 the gate refused, or a state file that
cannot be read or written; 2 usage. Stdlib only.
"""

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

#: The phase names a ``phaseHistory`` entry carries, the workflow engine's
#: ``PHASE_NAMES`` with phase 8 added.
PHASE_NAMES = ("Create Worktree", "Validate Spec", "Architect", "Validate Architecture",
               "Implement", "Verify", "Create PR", "PR Cleanup and CI", "Wrapup")
VERBS = ("start", "end", "task-start", "task-done", "carry", "terminal")
TERMINALS = ("merged", "pr-ready", "blocked", "failed")
#: ``solo`` and ``legacy`` keep the Gate Protocol; ``workflow`` does not.
ENGINES = ("solo", "legacy", "workflow", "exec")
#: The engines whose run-outcome line a ``terminal`` call writes (the exec engine's model
#: writes ``blocked`` and ``failed`` lines; its orchestrator writes the rest).
TERMINAL_ENGINES = ("solo", "legacy", "exec")
TASK_RE = re.compile(r"^TASK-[0-9]{3,6}\Z")
SHA_RE = re.compile(r"^[0-9a-f]{4,40}\Z")
REASON_RE = re.compile(r"^[a-z0-9-]{0,40}\Z")
#: A ``phaseHistory`` entry's lessons log-line key, per verb.
PHASE5_KEY = "phase5"


class UsageError(Exception):
    """Exit 2."""


class StateError(Exception):
    """Exit 1: a state file that cannot be read or written."""


class GateRefused(Exception):
    """Exit 1: the Gate Protocol's STOP."""


# --- time, state ----------------------------------------------------------------------

def _iso_now():
    """The stamp, at the moment of the call (BR-10). Tests replace it to fix the clock."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_state(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise StateError(f"state file not found: {path}") from exc
    except (OSError, ValueError) as exc:
        raise StateError(f"cannot read state file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StateError(f"state file {path} is not a JSON object")
    return data


def write_state(path, data):
    """Atomic and merge-preserving: the ``run_outcome.write_state`` layout and rule."""
    directory = os.path.dirname(os.path.abspath(path))
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory,
                                         prefix=".pipeline-state.", suffix=".tmp", delete=False)
    try:
        with handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(handle.name, path)
    except OSError as exc:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise StateError(f"cannot write state file {path}: {exc}") from exc


def _primary_entry(state):
    repos = state.get("repos")
    if not isinstance(repos, dict):
        return {}
    for entry in repos.values():
        if isinstance(entry, dict) and entry.get("primary") is True:
            return entry
    for entry in repos.values():
        if isinstance(entry, dict):
            return entry
    return {}


def primary_path_copy(state_path, state):
    """The primary-path copy of ``state_path`` (``proceed/phases-state.md``), or
    ``state_path`` itself when that copy does not exist or is the same file."""
    path = _primary_entry(state).get("path")
    if not isinstance(path, str) or not os.path.isabs(path):
        return state_path
    spec_dir = os.path.basename(os.path.dirname(os.path.abspath(state_path)))
    other = os.path.join(path, ".adlc", "specs", spec_dir, "pipeline-state.json")
    if not os.path.isfile(other):
        return state_path
    if os.path.realpath(other) == os.path.realpath(state_path):
        return state_path
    return other


def lessons_root(state_path, state):
    """The worktree the lessons corpus is read from: ``repos[<primary>].worktree``, else
    the worktree that holds ``state_path`` (``<wt>/.adlc/specs/<dir>/pipeline-state.json``)."""
    worktree = _primary_entry(state).get("worktree")
    if isinstance(worktree, str) and os.path.isabs(worktree) and os.path.isdir(worktree):
        return worktree
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(state_path)))))


# --- the writers this command calls ---------------------------------------------------

def _toolkit_root():
    """This CLI's own root, never the tree under change (BR-5, LESSON-718)."""
    import toolkit_root  # noqa: E402  (stdlib; lazy like every adlc.py import)

    return toolkit_root.toolkit_root()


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
        proc = subprocess.run(["sh", wrapper, *args], input=stdin, capture_output=True,
                              text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"run-outcome: {args[0] if args else 'emit'} could not run ({exc}) — nothing "
              "recorded; telemetry never halts the pipeline, so carry on", file=sys.stderr)
        return
    _relay(proc)


def lessons_log_line(root, state_path, key, corpus_root):
    """The lessons log-line, as ``adlc_lessons log-line`` prints it. Its failure is one
    ``lessons: unavailable`` line: retrieval never halts a phase."""
    script = os.path.join(root, "tools", "adlc", "lessons.py")
    try:
        proc = subprocess.run([sys.executable, "-E", script, "log-line", "--state", state_path,
                               "--key", key, "--root", corpus_root],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"lessons: unavailable — {exc}")
        return
    if proc.returncode != 0:
        reason = (proc.stderr.strip().splitlines() or [f"lessons.py exited {proc.returncode}"])[-1]
        print(f"lessons: unavailable — {reason}")
        return
    _relay(proc)


# --- the gate -------------------------------------------------------------------------

def _completed(state):
    value = state.get("completedPhases")
    return value if isinstance(value, list) else []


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
    phase4 = state.get("phase4") if isinstance(state.get("phase4"), dict) else {}
    current = phase4.get("currentTask")
    print(f"currentTask={current or ''}")


# --- verbs ----------------------------------------------------------------------------

def cmd_start(opts):
    state = read_state(opts["state"])
    gate_check(state, opts["phase"])
    print(f"gate: phase {opts['phase']} may start")
    print_values(state)
    return 0


def cmd_end(opts):
    phase, state_path = opts["phase"], opts["state"]
    root = _toolkit_root()
    if opts["engine"] == "workflow":
        return _end_workflow(opts, root)
    state = read_state(state_path)
    primary = primary_path_copy(state_path, state)
    if phase == 8:
        return _end_terminal_record(opts, root, primary)
    if opts["run"] is not None and phase != 0:
        raise UsageError("--run goes with end 0 only")
    if phase in _completed(state):
        print(f"phase {phase}: already recorded — no gate field written")
        if phase == 0:
            # R1 is the run's, not the gate's: a lite run's lane read recorded Step 0 before
            # this call, and a resume passes `resume`, which keeps a recorded stamp.
            _r1(opts, root, primary)
        print_values(state)
        return 0
    if opts["run"] is not None and phase != 0:
        raise UsageError("--run goes with end 0 only")
    if opts["validate_attempts"] is not None and phase not in (1, 3):
        raise UsageError("--validate-attempts goes with end 1 or end 3 only")
    gate_check(state, phase)
    now = _iso_now()
    state["completedPhases"] = _completed(state) + [phase]
    history = state.get("phaseHistory")
    state["phaseHistory"] = (history if isinstance(history, list) else []) + [history_entry(phase, now)]
    state["currentPhase"] = phase + 1
    write_state(state_path, state)
    print(f"phase {phase} ({PHASE_NAMES[phase]}) completed at {now}")
    if phase == 0:
        _r1(opts, root, primary)
    if opts["validate_attempts"] is not None:
        run_outcome(root, "record-validate", "--state", primary, "--phase", str(phase),
                    "--attempt", str(opts["validate_attempts"]))
    if phase == 5:
        lessons_log_line(root, primary, PHASE5_KEY, lessons_root(state_path, state))
    print_values(state)
    return 0


def _r1(opts, root, primary):
    """R1 (REQ-648 BR-10): the harness stamp; ``--fresh`` on a fresh run, read by the caller
    from the progress record (LESSON-719)."""
    mode = ["--fresh"] if opts["run"] == "fresh" else []
    run_outcome(root, "record-harness", "--state", primary, "--toolkit-root", root, *mode)


def _end_terminal_record(opts, root, primary):
    """Step 8b item 2: the terminal record, in the primary-path copy, which R4 filled."""
    state = read_state(primary)
    if 8 in _completed(state) and state.get("completed") is True:
        print("phase 8: already recorded — nothing written")
        print_values(state)
        return 0
    gate_check(state, 8)
    now = _iso_now()
    state["completed"] = True
    state["currentPhase"] = 8
    state["completedPhases"] = _completed(state) + [8]
    history = state.get("phaseHistory")
    state["phaseHistory"] = (history if isinstance(history, list) else []) + [
        history_entry(8, now, opts["merge_commit"])]
    repos = state.get("repos")
    if isinstance(repos, dict):
        for entry in repos.values():
            if isinstance(entry, dict) and entry.get("touched", True) is not False:
                entry["merged"] = True
    write_state(primary, state)
    print(f"phase 8 ({PHASE_NAMES[8]}) completed at {now}: completed=true")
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
    state_path, task = opts["state"], opts["task"]
    state = read_state(state_path)
    phase4 = state.get("phase4") if isinstance(state.get("phase4"), dict) else {}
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
    write_state(state_path, state)
    print(f"phase4: {task} started")
    print_values(state)
    return 0


def cmd_task_done(opts):
    state_path, task = opts["state"], opts["task"]
    failed = opts["failed"] == "yes"
    workflow = opts["engine"] == "workflow"
    state = read_state(state_path)
    phase4 = state.get("phase4") if isinstance(state.get("phase4"), dict) else {}
    key = "failedTasks" if failed else "completedTasks"
    if task in (phase4.get(key) or []):
        print(f"{task}: already recorded in phase4.{key} — nothing written")
        print_values(state)
        return 0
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
    write_state(state_path, state)
    print(f"phase4: {task} {'failed' if failed else 'completed'}")
    if not workflow and not failed:
        root = _toolkit_root()
        lessons_log_line(root, primary_path_copy(state_path, state), f"tasks.{task}",
                         lessons_root(state_path, state))
    print_values(state)
    return 0


def cmd_carry(opts):
    """R4 (Step 8b): copy the worktree copy's keys the primary-path copy lacks."""
    state_path = opts["state"]
    state = read_state(state_path)
    primary = primary_path_copy(state_path, state)
    root = _toolkit_root()
    if primary == state_path:
        print("carried: (nothing — the run has one state file)")
        return 0
    run_outcome(root, "record-carry", "--state", primary, "--from", state_path)
    return 0


def cmd_terminal(opts):
    """R5: the run-outcome line, built by run_outcome.py from the primary-path copy."""
    state_path = opts["state"]
    try:
        state = read_state(state_path)
    except StateError:
        state = {}
    primary = primary_path_copy(state_path, state) if state else state_path
    root = _toolkit_root()
    run_outcome(root, "--state", primary, "--terminal", opts["terminal"],
                "--engine", opts["engine"], "--reason", opts["reason"] or "")
    print(f"terminal={opts['terminal']}")
    return 0


COMMANDS = {
    "start": cmd_start, "end": cmd_end, "task-start": cmd_task_start,
    "task-done": cmd_task_done, "carry": cmd_carry, "terminal": cmd_terminal,
}

USAGE = ("usage: adlc phase start N | end N | task-start TASK | task-done TASK | carry | "
         "terminal --terminal T  --state FILE [options]")

#: Each option, the verbs that take it, and its value check. An empty value is absent.
OPTIONS = {
    "--state": None,
    "--run": ("fresh", "resume"),
    "--validate-attempts": "count",
    "--merge-commit": "sha",
    "--engine": ENGINES,
    "--usage": None,
    "--failed": ("yes", "no"),
    "--reason": "reason",
    "--terminal": TERMINALS,
}


def parse(argv):
    if not argv or argv[0] not in VERBS:
        raise UsageError(USAGE)
    verb, rest = argv[0], list(argv[1:])
    opts = {"verb": verb, "phase": None, "task": None, "terminal": None, "state": None,
            "run": None, "validate_attempts": None, "merge_commit": None, "engine": None,
            "usage": None, "failed": None, "reason": None}
    positional = []
    i = 0
    while i < len(rest):
        token = rest[i]
        if token.startswith("--"):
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
            if value == "" and name != "--state":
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
        else:
            positional.append(token)
        i += 1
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
    if opts["terminal"] is not None and verb != "terminal":
        raise UsageError("--terminal goes with the terminal verb only")
    if opts["engine"] is None:
        opts["engine"] = "solo"
    if opts["engine"] == "exec" and verb != "terminal":
        raise UsageError("--engine exec goes with terminal only")
    if opts["engine"] == "workflow" and verb not in ("end", "task-done"):
        raise UsageError("--engine workflow goes with end and task-done only")
    if opts["usage"] is not None and opts["engine"] != "workflow":
        raise UsageError("--usage goes with --engine workflow")
    if opts["merge_commit"] is not None and not (verb == "end" and opts["phase"] == 8):
        raise UsageError("--merge-commit goes with end 8 only")
    if opts["failed"] is not None and verb != "task-done":
        raise UsageError("--failed goes with task-done only")
    if opts["reason"] is not None and verb != "terminal":
        raise UsageError("--reason goes with terminal only")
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
        print(f"adlc phase: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
