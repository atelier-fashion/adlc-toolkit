"""REQ-748 TASK-446: ``adlc phase``, every record due at a boundary in one call.

Each fixture is a run's two state copies: the primary-path copy (``<primary>/.adlc/specs/
<dir>/pipeline-state.json``, which the lessons and run-outcome records go to) and the run's
own file in the primary worktree (the Gate Protocol and ``phase4`` fields). "Today's
separate writers" are what the skill text did before this command: the Gate Protocol's
update as its item 3 words it, and one ``emit-run-outcome.sh`` / ``lessons.py`` call per
record. The command must leave both copies and the run-outcome log equal to that, ignoring
timestamps (AC-1).
"""

import copy
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.realpath(__file__))
ADLC_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(ADLC_DIR))
sys.path.insert(0, ADLC_DIR)
sys.path.insert(0, os.path.join(ROOT, "tools", "delegate"))

import phase_cmd  # noqa: E402
import run_outcome  # noqa: E402

WRAPPER = os.path.join(ROOT, "tools", "delegate", "emit-run-outcome.sh")
LESSONS = os.path.join(ROOT, "tools", "adlc", "lessons.py")
SPEC_DIR = "REQ-900-fixture"
TS_KEYS = {"completedAt", "retrievedAt", "consolidatedAt", "at", "startedAt"}


class Clock:
    """A fixed clock: each read is one minute after the last."""

    def __init__(self, start=0):
        self.minute = start

    def __call__(self):
        self.minute += 1
        return f"2026-12-17T10:{self.minute:02d}:00Z"


@pytest.fixture(autouse=True)
def runlog(tmp_path, monkeypatch):
    log = tmp_path / "run-outcomes.log"
    monkeypatch.setenv("ADLC_RUN_OUTCOMES_LOG", str(log))
    return log


def make_run(base, started="2026-12-17T10:00:00Z"):
    """A primary repo path and its worktree, each with this REQ's state copy."""
    primary = base / "repo"
    worktree = primary / ".worktrees" / "REQ-900"
    for root in (primary, worktree):
        (root / ".adlc" / "specs" / SPEC_DIR).mkdir(parents=True)
        (root / ".adlc" / "knowledge" / "lessons").mkdir(parents=True)
    run = {
        "req": "REQ-900", "branch": "feat/REQ-900-fixture", "startedAt": started,
        "completed": False, "currentPhase": 0, "completedPhases": [], "phaseHistory": [],
        "integrationBranch": "main",
        "repos": {"repo": {"primary": True, "path": str(primary), "worktree": str(worktree),
                           "branch": "feat/REQ-900-fixture", "integrationBranch": "main",
                           "touched": True, "merged": False}},
        "mergeOrder": ["repo"],
        "phase4": {"currentTask": None, "completedTasks": [], "failedTasks": []},
    }
    lessons = {"lessons": {"step0": {"query": {}, "lessons": [], "cap": 10,
                                     "retrievedAt": started}}}
    wt_state = worktree / ".adlc" / "specs" / SPEC_DIR / "pipeline-state.json"
    pp_state = primary / ".adlc" / "specs" / SPEC_DIR / "pipeline-state.json"
    wt_state.write_text(json.dumps(run, indent=2) + "\n")
    pp_state.write_text(json.dumps(lessons, indent=2) + "\n")
    return str(wt_state), str(pp_state)


def strip_ts(value):
    if isinstance(value, dict):
        return {k: ("<ts>" if k in TS_KEYS else strip_ts(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [strip_ts(v) for v in value]
    return value


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def call(*argv, clock=None, monkeypatch=None):
    if clock is not None:
        monkeypatch.setattr(phase_cmd, "_iso_now", clock)
    return phase_cmd.main(list(argv))


# --- today's separate writers ---------------------------------------------------------

def wrapper(*args, stdin=None):
    return subprocess.run(["sh", WRAPPER, *args], input=stdin, capture_output=True, text=True)


def today_gate(path, phase, now):
    """Gate Protocol item 3, as the model wrote it."""
    data = load(path)
    data["completedPhases"].append(phase)
    data["phaseHistory"].append({"phase": phase, "name": phase_cmd.PHASE_NAMES[phase],
                                 "completedAt": now})
    data["currentPhase"] = phase + 1
    run_outcome.write_state(path, data)


def today_run(wt, pp, clock, tasks=("TASK-901", "TASK-902")):
    """A full-lane run through the separate fences, Phases 0 to 7 and the halt line."""
    today_gate(wt, 0, clock())
    wrapper("record-harness", "--state", pp, "--toolkit-root", ROOT, "--fresh")
    wrapper("record-validate", "--state", pp, "--phase", "1", "--attempt", "1")
    today_gate(wt, 1, clock())
    today_gate(wt, 2, clock())
    wrapper("record-validate", "--state", pp, "--phase", "3", "--attempt", "2")
    today_gate(wt, 3, clock())
    for task in tasks:
        data = load(wt)
        data["phase4"]["currentTask"] = task
        run_outcome.write_state(wt, data)
        data = load(wt)
        data["phase4"]["completedTasks"].append(task)
        data["phase4"]["currentTask"] = None
        run_outcome.write_state(wt, data)
    for phase in (4, 5, 6, 7):
        today_gate(wt, phase, clock())
    wrapper("--state", pp, "--terminal", "pr-ready", "--engine", "solo", "--reason", "")


def phase_run(wt, pp, clock, monkeypatch, tasks=("TASK-901", "TASK-902")):
    """The same run through ``adlc phase``. Returns every call made."""
    monkeypatch.setattr(phase_cmd, "_iso_now", clock)
    calls = []

    def go(*argv):
        calls.append(argv)
        assert phase_cmd.main(list(argv)) == 0, argv

    go("end", "0", "--state", wt, "--run", "fresh")
    wrapper("record-validate", "--state", pp, "--phase", "1", "--attempt", "1")  # R2 stays
    go("end", "1", "--state", wt, "--validate-attempts", "1")
    go("end", "2", "--state", wt)
    wrapper("record-validate", "--state", pp, "--phase", "3", "--attempt", "2")  # R2 stays
    go("end", "3", "--state", wt, "--validate-attempts", "2")
    for task in tasks:
        go("task-start", task, "--state", wt)
        go("task-done", task, "--state", wt)
    for phase in (4, 5, 6, 7):
        go("end", str(phase), "--state", wt)
    go("terminal", "--terminal", "pr-ready", "--state", wt, "--engine", "solo", "--reason", "")
    return calls


def log_lines(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def strip_line(record):
    return {k: v for k, v in record.items() if k not in ("timestamp", "elapsed_s")}


# --- BR-1 / AC-1 ---------------------------------------------------------------------

def test_end_matches_separate_writers(tmp_path, monkeypatch, runlog):
    wt_a, pp_a = make_run(tmp_path / "a")
    wt_b, pp_b = make_run(tmp_path / "b")
    today_run(wt_a, pp_a, Clock())
    lines_a = log_lines(runlog)
    runlog.unlink()
    phase_run(wt_b, pp_b, Clock(), monkeypatch)
    lines_b = log_lines(runlog)

    def norm(path, other_root):
        text = json.dumps(load(path)).replace(str(other_root), "<base>")
        return strip_ts(json.loads(text))

    assert norm(wt_a, tmp_path / "a") == norm(wt_b, tmp_path / "b")
    assert norm(pp_a, tmp_path / "a") == norm(pp_b, tmp_path / "b")
    assert len(lines_a) == len(lines_b) == 1
    assert strip_line(lines_a[0]) == strip_line(lines_b[0])


# --- BR-2 / AC-2 ---------------------------------------------------------------------

def test_gate_violation_writes_nothing(tmp_path, capsys):
    wt, pp = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=4, completedPhases=[0, 1, 2, 3])
    run_outcome.write_state(wt, data)
    before = (open(wt, "rb").read(), open(pp, "rb").read())
    for argv in (("start", "5"), ("end", "5"), ("end", "6")):
        assert phase_cmd.main([*argv, "--state", wt]) == 1
        assert "STOP" in capsys.readouterr().out
        assert (open(wt, "rb").read(), open(pp, "rb").read()) == before
    # Benign path: the phase the state is at starts, and nothing is written.
    assert phase_cmd.main(["start", "4", "--state", wt]) == 0
    assert "gate: phase 4 may start" in capsys.readouterr().out
    assert (open(wt, "rb").read(), open(pp, "rb").read()) == before


def test_task_outside_phase_4_is_refused(tmp_path):
    wt, _ = make_run(tmp_path)
    before = open(wt, "rb").read()
    assert phase_cmd.main(["task-start", "TASK-901", "--state", wt]) == 1
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 1
    assert open(wt, "rb").read() == before


# --- BR-4 / AC-3 ---------------------------------------------------------------------

def test_failed_run_outcome_write_continues(tmp_path, capsys):
    wt, pp = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=3, completedPhases=[0, 1, 2])
    run_outcome.write_state(wt, data)
    with open(pp, "w") as fh:
        fh.write("{ not json")
    assert phase_cmd.main(["end", "3", "--state", wt, "--validate-attempts", "2"]) == 0
    err = capsys.readouterr().err
    assert "run-outcome: record-validate failed" in err
    after = load(wt)
    assert after["currentPhase"] == 4 and after["completedPhases"] == [0, 1, 2, 3]


def test_unreadable_run_state_is_exit_1(tmp_path):
    assert phase_cmd.main(["end", "1", "--state", str(tmp_path / "missing.json")]) == 1


# --- BR-9 / AC-6 ---------------------------------------------------------------------

def test_repeat_is_noop(tmp_path, capsys):
    wt, pp = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=3, completedPhases=[0, 1, 2])
    run_outcome.write_state(wt, data)
    # Benign path: the first call writes.
    assert phase_cmd.main(["end", "3", "--state", wt]) == 0
    assert load(wt)["currentPhase"] == 4
    capsys.readouterr()
    before = (open(wt, "rb").read(), open(pp, "rb").read())
    # The repeat is a no-op, never BR-2's STOP, though currentPhase is no longer 3.
    assert phase_cmd.main(["end", "3", "--state", wt, "--validate-attempts", "2"]) == 0
    out = capsys.readouterr().out
    assert "already recorded" in out and "currentPhase=4" in out and "STOP" not in out
    assert (open(wt, "rb").read(), open(pp, "rb").read()) == before


def test_task_done_repeat_is_noop(tmp_path):
    wt, _ = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=4, completedPhases=[0, 1, 2, 3])
    run_outcome.write_state(wt, data)
    assert phase_cmd.main(["task-start", "TASK-901", "--state", wt]) == 0
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 0
    before = open(wt, "rb").read()
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 0
    assert phase_cmd.main(["task-start", "TASK-901", "--state", wt]) == 0
    assert open(wt, "rb").read() == before
    assert load(wt)["phase4"] == {"currentTask": None, "completedTasks": ["TASK-901"],
                                  "failedTasks": []}


def test_end_8_terminal_record_and_repeat(tmp_path):
    wt, pp = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=8, completedPhases=list(range(8)))
    run_outcome.write_state(wt, data)
    assert phase_cmd.main(["carry", "--state", wt]) == 0
    assert phase_cmd.main(["end", "8", "--state", wt, "--merge-commit", "abc1234"]) == 0
    rec = load(pp)
    assert rec["completed"] is True and rec["currentPhase"] == 8 and rec["completedPhases"][-1] == 8
    assert rec["phaseHistory"][-1]["mergeCommit"] == "abc1234"
    assert rec["repos"]["repo"]["merged"] is True
    before = open(pp, "rb").read()
    assert phase_cmd.main(["end", "8", "--state", wt, "--merge-commit", "abc1234"]) == 0
    assert open(pp, "rb").read() == before


# --- BR-10 / AC-7 --------------------------------------------------------------------

def test_phase_seconds_unchanged(tmp_path, monkeypatch, runlog):
    wt_a, pp_a = make_run(tmp_path / "a")
    wt_b, pp_b = make_run(tmp_path / "b")
    today_run(wt_a, pp_a, Clock())
    # The line reads phaseHistory from the primary-path copy once R4 carried it there.
    wrapper("record-carry", "--state", pp_a, "--from", wt_a)
    wrapper("--state", pp_a, "--terminal", "blocked", "--engine", "solo", "--reason", "other")
    a = log_lines(runlog)[-1]
    runlog.unlink()
    phase_run(wt_b, pp_b, Clock(), monkeypatch)
    assert phase_cmd.main(["carry", "--state", wt_b]) == 0
    assert phase_cmd.main(["terminal", "--terminal", "blocked", "--state", wt_b, "--engine", "solo",
                           "--reason", "other"]) == 0
    b = log_lines(runlog)[-1]
    assert a["phaseSeconds"] == b["phaseSeconds"]
    assert b["phaseSeconds"]  # the line carries phase timings at all


# --- BR-6 ----------------------------------------------------------------------------

def test_prints_name_value_lines(tmp_path, capsys):
    wt, _ = make_run(tmp_path)
    assert phase_cmd.main(["end", "0", "--state", wt, "--run", "fresh"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "currentPhase=1" in out and "completedPhases=0" in out and "currentTask=" in out
    assert any(line.startswith("harness: ") for line in out)


# --- BR-5 ----------------------------------------------------------------------------

def test_runs_installed_writers(tmp_path, monkeypatch):
    """Every record runs the writer under the CLI's own toolkit root, never the tree's."""
    fake = tmp_path / "installed"
    (fake / "tools" / "delegate").mkdir(parents=True)
    seen = tmp_path / "seen"
    (fake / "tools" / "delegate" / "emit-run-outcome.sh").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{seen}"\necho "stub: $1"\n')
    os.chmod(fake / "tools" / "delegate" / "emit-run-outcome.sh", 0o755)
    monkeypatch.setattr(phase_cmd, "_toolkit_root", lambda: str(fake))
    wt, pp = make_run(tmp_path / "run")
    assert phase_cmd.main(["end", "0", "--state", wt, "--run", "fresh"]) == 0
    assert phase_cmd.main(["terminal", "--terminal", "blocked", "--state", wt, "--engine", "solo",
                           "--reason", "other"]) == 0
    lines = seen.read_text().splitlines()
    assert lines[0] == f"record-harness --state {pp} --toolkit-root {fake} --fresh"
    assert lines[1] == f"--state {pp} --terminal blocked --engine solo --reason other"


def test_adlc_dispatches_phase():
    proc = subprocess.run([sys.executable, os.path.join(ADLC_DIR, "adlc.py"), "phase"],
                          capture_output=True, text=True)
    assert proc.returncode == 2 and "adlc phase" in proc.stderr
    proc = subprocess.run([sys.executable, os.path.join(ADLC_DIR, "adlc.py"), "--help"],
                          capture_output=True, text=True)
    assert "phase" in proc.stdout


@pytest.mark.parametrize("argv", [
    ["end", "9", "--state", "x"], ["end", "1"], ["task-done", "T-1", "--state", "x"],
    ["terminal", "--terminal", "done", "--state", "x", "--engine", "solo"],
    ["terminal", "--terminal", "merged", "--state", "x"], ["end", "1", "--state", "x", "--bogus", "1"],
    ["start", "1", "--state", "x", "--engine", "workflow"],
    ["end", "2", "--state", "x", "--usage", "-"],
])
def test_usage_errors_exit_2(argv):
    assert phase_cmd.main(argv) == 2


def test_empty_value_means_absent(tmp_path):
    wt, pp = make_run(tmp_path)
    assert phase_cmd.main(["end", "0", "--state", wt, "--run", "", "--validate-attempts", "",
                           "--engine", ""]) == 0
    assert load(wt)["currentPhase"] == 1


# --- BR-8: the workflow engine -------------------------------------------------------

def test_workflow_end_writes_usage_then_history_without_gate(tmp_path):
    wt, pp = make_run(tmp_path)
    data = load(pp)  # the engine passes the primary-path copy, which has no gate fields
    before_keys = set(data)
    usage = tmp_path / "usage.json"
    usage.write_text(json.dumps([{"phase": 2, "agent": "architect", "tokens": None}]))
    assert phase_cmd.main(["end", "2", "--state", pp, "--engine", "workflow",
                           "--usage", str(usage)]) == 0
    after = load(pp)
    assert set(after) == before_keys | {"agentUsage", "phaseHistory"}
    assert after["agentUsage"][0]["agent"] == "architect"
    assert after["phaseHistory"][-1]["phase"] == 2
    assert after["phaseHistory"][-1]["name"] == "Architect"


def test_workflow_task_done_appends_without_gate(tmp_path):
    wt, pp = make_run(tmp_path)
    data = load(pp)
    data["phase4"] = {"failedTasks": ["TASK-901"]}
    run_outcome.write_state(pp, data)
    assert phase_cmd.main(["task-done", "TASK-901", "--state", pp, "--engine", "workflow"]) == 0
    assert load(pp)["phase4"]["completedTasks"] == ["TASK-901"]
    assert load(pp)["phase4"]["failedTasks"] == []


# --- AC-4: one call per transition and per task --------------------------------------

def test_eight_task_run_call_count(tmp_path, monkeypatch, runlog):
    wt, pp = make_run(tmp_path)
    tasks = [f"TASK-9{n:02d}" for n in range(1, 9)]
    calls = phase_run(wt, pp, Clock(), monkeypatch, tasks=tasks)
    # The Phase-8 close-out, after the merge, before and after /wrapup.
    monkeypatch.setattr(phase_cmd, "_iso_now", Clock(50))
    for argv in (("carry", "--state", wt), ("end", "8", "--state", wt, "--merge-commit", "abcdef1"),
                 ("terminal", "--terminal", "merged", "--state", wt, "--engine", "solo")):
        calls.append(argv)
        assert phase_cmd.main(list(argv)) == 0
    ends = [c for c in calls if c[0] == "end"]
    assert [int(c[1]) for c in ends] == list(range(9))  # one call per transition
    assert sum(1 for c in calls if c[0] == "task-start") == 8
    assert sum(1 for c in calls if c[0] == "task-done") == 8
    assert sum(1 for c in calls if c[0] in ("carry", "terminal")) == 3
    assert len(calls) == 9 + 16 + 3
    final = load(pp)
    assert final["completed"] is True and final["completedPhases"] == list(range(9))
    assert final["phase4"]["completedTasks"] == tasks
    assert len(log_lines(runlog)) == 2  # pr-ready from phase_run's fixture, then merged


@pytest.mark.parametrize("argv", [
    ["terminal", "--state", "x", "--engine", "solo"],
    ["end", "1", "--state", "x", "--terminal", "merged"],
    ["end", "1", "--state", "x", "--engine", "exec"],
    ["terminal", "--terminal", "blocked", "--state", "x", "--engine", "workflow"],
])
def test_terminal_option_usage_errors(argv):
    assert phase_cmd.main(argv) == 2


def test_end_0_on_a_lite_run_still_stamps(tmp_path):
    """A lite run's lane read records Step 0 before the call: no gate field is written
    again, and R1 still stamps the harness, as it did at Step 0 item 8."""
    wt, pp = make_run(tmp_path)
    data = load(wt)
    data.update(currentPhase=4, completedPhases=[0, 1, 2, 3])
    run_outcome.write_state(wt, data)
    before = open(wt, "rb").read()
    assert phase_cmd.main(["end", "0", "--state", wt, "--run", "fresh"]) == 0
    assert open(wt, "rb").read() == before
    assert "harness" in load(pp)
    # A resume keeps the recorded stamp.
    stamp = load(pp)["harness"]
    assert phase_cmd.main(["end", "0", "--state", wt, "--run", "resume"]) == 0
    assert load(pp)["harness"] == stamp


# --- Phase-5 review fixes ------------------------------------------------------------

def _at(wt, phase, done=None):
    data = load(wt)
    data.update(currentPhase=phase, completedPhases=list(range(phase)) if done is None else done)
    run_outcome.write_state(wt, data)


def test_terminal_after_teardown_reads_the_outcome_copy(tmp_path, runlog):
    """Step 8b runs R5 after the worktree is removed: the call reads only --outcome-state."""
    wt, pp = make_run(tmp_path)
    _at(wt, 8)
    assert phase_cmd.main(["carry", "--state", wt, "--outcome-state", pp]) == 0
    os.remove(wt)
    assert phase_cmd.main(["terminal", "--state", wt, "--outcome-state", pp, "--terminal", "merged",
                           "--engine", "solo"]) == 0
    line = log_lines(runlog)[-1]
    assert line["terminal"] == "merged" and line["req"] == "REQ-900"


def test_early_end_0_is_not_a_blocker(tmp_path, capsys):
    """BUG-289: R1 run before Step 0 item 8 has written the run file exits 0, writes no gate
    field, says it is not a blocker, and still stamps the outcome copy that exists."""
    wt, pp = make_run(tmp_path)
    os.remove(wt)
    assert phase_cmd.main(["end", "0", "--state", wt, "--outcome-state", pp, "--run", "fresh"]) == 0
    out = capsys.readouterr().out
    assert "state file not found" in out and "not a blocker" in out
    assert not os.path.exists(wt)
    assert "harness" in load(pp)


def test_missing_run_file_elsewhere_says_what_it_is(tmp_path, capsys):
    assert phase_cmd.main(["end", "2", "--state", str(tmp_path / "x" / "pipeline-state.json")]) == 1
    err = capsys.readouterr().err
    assert "state file not found" in err and "Step 0 item 8 creates" in err


def _terminal_ready(tmp_path):
    wt, pp = make_run(tmp_path)
    _at(wt, 8)
    assert phase_cmd.main(["carry", "--state", wt, "--outcome-state", pp]) == 0
    return wt, pp


def test_end_8_fills_only_what_wrapup_left_out(tmp_path):
    wt, pp = _terminal_ready(tmp_path)
    data = load(pp)
    data.update(completed=True, currentPhase=8, completedPhases=list(range(9)))
    run_outcome.write_state(pp, data)  # /wrapup wrote three fields, not merged or the entry
    assert phase_cmd.main(["end", "8", "--state", wt, "--outcome-state", pp,
                           "--merge-commit", "abc1234"]) == 0
    rec = load(pp)
    assert rec["completedPhases"] == list(range(9))  # no second 8
    assert [h["phase"] for h in rec["phaseHistory"]].count(8) == 1
    assert rec["phaseHistory"][-1]["mergeCommit"] == "abc1234"
    assert rec["repos"]["repo"]["merged"] is True


def test_end_8_with_8_appended_but_not_completed(tmp_path):
    wt, pp = _terminal_ready(tmp_path)
    data = load(pp)
    data.update(completedPhases=list(range(9)), completed=False)
    run_outcome.write_state(pp, data)
    assert phase_cmd.main(["end", "8", "--state", wt, "--outcome-state", pp]) == 0
    rec = load(pp)
    assert rec["completed"] is True and rec["completedPhases"].count(8) == 1


def test_end_8_matches_the_hand_written_record(tmp_path, monkeypatch):
    """AC-1 for Phase 8: R4 then the terminal record, against record-carry and Step 8b
    item 2's five fields written by hand."""
    wt_a, pp_a = _terminal_ready(tmp_path / "a")
    wt_b, pp_b = make_run(tmp_path / "b")
    _at(wt_b, 8)
    wrapper("record-carry", "--state", pp_b, "--from", wt_b)
    data = load(pp_b)
    data.update(completed=True, currentPhase=8, completedPhases=list(range(9)))
    data["phaseHistory"].append({"phase": 8, "name": "Wrapup", "completedAt": "x",
                                 "mergeCommit": "abc1234"})
    data["repos"]["repo"]["merged"] = True
    run_outcome.write_state(pp_b, data)
    assert phase_cmd.main(["end", "8", "--state", wt_a, "--outcome-state", pp_a,
                           "--merge-commit", "abc1234"]) == 0

    def norm(path, base):
        return strip_ts(json.loads(json.dumps(load(path)).replace(str(base), "<base>")))

    assert norm(pp_a, tmp_path / "a") == norm(pp_b, tmp_path / "b")


def test_outcome_copy_routing(tmp_path):
    wt, pp = make_run(tmp_path)
    state = load(wt)
    opts = {"state": wt, "outcome_state": None}
    assert phase_cmd.outcome_copy(opts, state) == pp
    assert phase_cmd.outcome_copy({"state": wt, "outcome_state": "/given"}, state) == "/given"
    # The spec directory not on the primary checkout: the run file is the one copy.
    os.remove(pp)
    os.rmdir(os.path.dirname(pp))
    assert phase_cmd.outcome_copy(opts, state) == wt
    # A run whose state names no primary path: one copy.
    assert phase_cmd.outcome_copy(opts, {}) == wt


def test_workflow_usage_from_stdin(tmp_path, monkeypatch):
    import io
    wt, pp = make_run(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        [{"phase": 3, "agent": "phase3-validate-arch", "tokens": None}])))
    assert phase_cmd.main(["end", "3", "--state", pp, "--engine", "workflow", "--usage", "-"]) == 0
    rec = load(pp)
    assert rec["agentUsage"][0]["agent"] == "phase3-validate-arch"
    assert rec["phaseHistory"][-1]["phase"] == 3


def test_task_done_failed_on_the_solo_engine(tmp_path, capsys):
    wt, pp = make_run(tmp_path)
    _at(wt, 4)
    assert phase_cmd.main(["task-start", "TASK-901", "--state", wt]) == 0
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt, "--failed", "yes"]) == 0
    assert load(wt)["phase4"] == {"currentTask": None, "completedTasks": [], "failedTasks": ["TASK-901"]}
    before = open(wt, "rb").read()
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt, "--failed", "yes"]) == 0
    assert open(wt, "rb").read() == before
    # A completed task is never also recorded as failed.
    assert phase_cmd.main(["task-start", "TASK-902", "--state", wt]) == 0
    assert phase_cmd.main(["task-done", "TASK-902", "--state", wt]) == 0
    assert phase_cmd.main(["task-done", "TASK-902", "--state", wt, "--failed", "yes"]) == 0
    p4 = load(wt)["phase4"]
    assert "TASK-902" in p4["completedTasks"] and "TASK-902" not in p4["failedTasks"]


def _record_task_lessons(pp, task):
    data = load(pp)
    data["lessons"]["tasks"] = {task: {"query": {"components": ["adlc/x"]}, "lessons": [
        {"id": "LESSON-901", "title": "t", "path": ".adlc/knowledge/lessons/LESSON-901-t.md",
         "component": "adlc/x", "score": 5}], "cap": 15, "retrievedAt": "2026-12-17T10:00:00Z"}}
    data["lessons"]["phase5"] = dict(data["lessons"]["tasks"][task])
    run_outcome.write_state(pp, data)


def test_lessons_lines_match_the_log_line_engine(tmp_path, capsys):
    """BR-1: task-done and end 5 print the line `adlc_lessons log-line` prints, from the
    outcome copy, and an already-recorded call prints it again (BR-9)."""
    wt, pp = make_run(tmp_path)
    _record_task_lessons(pp, "TASK-901")
    wt_root = load(wt)["repos"]["repo"]["worktree"]

    def engine(key):
        return subprocess.run([sys.executable, "-E", LESSONS, "log-line", "--state", pp, "--key", key,
                               "--root", wt_root], capture_output=True, text=True).stdout.strip()

    _at(wt, 4)
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 0
    out = capsys.readouterr().out
    assert engine("tasks.TASK-901") in out and "LESSON-901" in out
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 0
    assert engine("tasks.TASK-901") in capsys.readouterr().out
    _at(wt, 5)
    assert phase_cmd.main(["end", "5", "--state", wt]) == 0
    assert engine("phase5") in capsys.readouterr().out
    assert phase_cmd.main(["end", "5", "--state", wt]) == 0
    assert engine("phase5") in capsys.readouterr().out


def test_runs_installed_lessons_engine(tmp_path, monkeypatch, capsys):
    fake = tmp_path / "installed"
    (fake / "tools" / "adlc").mkdir(parents=True)
    (fake / "tools" / "adlc" / "lessons.py").write_text("import sys\nprint('stub lessons ' + ' '.join(sys.argv[1:3]))\n")
    monkeypatch.setattr(phase_cmd, "_toolkit_root", lambda: str(fake))
    wt, pp = make_run(tmp_path / "run")
    _at(wt, 4)
    assert phase_cmd.main(["task-done", "TASK-901", "--state", wt]) == 0
    assert "stub lessons log-line --state" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [
    ["end", "1", "--state", "x", "--run", "fresh"],
    ["end", "2", "--state", "x", "--validate-attempts", "2"],
    ["end", "8", "--state", "x", "--run", "fresh"],
    ["end", "3", "--state", "x", "--merge-commit", "abc1234"],
    ["start", "3", "--state", "x", "--outcome-state", "y"],
    ["end", "8", "--state", "x", "--engine", "workflow"],
])
def test_misplaced_options_refused_before_any_read(argv):
    """The checks read argv alone, so a replay and a first call refuse alike."""
    assert phase_cmd.main(argv) == 2


def test_a_missing_state_writer_is_exit_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(phase_cmd, "_RUN_OUTCOME", None)
    monkeypatch.setattr(phase_cmd, "_state_writer_root", lambda: str(tmp_path / "no-toolkit"))
    assert phase_cmd.main(["start", "1", "--state", str(tmp_path / "s.json")]) == 1
    assert "cannot load the state writer" in capsys.readouterr().err
    monkeypatch.setattr(phase_cmd, "_RUN_OUTCOME", None)


def test_end_8_names_a_missing_outcome_copy(tmp_path, capsys):
    wt, pp = make_run(tmp_path)
    _at(wt, 8)
    assert phase_cmd.main(["end", "8", "--state", wt, "--outcome-state", str(tmp_path / "none.json")]) == 1
    assert "the primary-path copy" in capsys.readouterr().err
