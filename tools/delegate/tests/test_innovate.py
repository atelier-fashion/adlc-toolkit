"""REQ-741 TASK-367 — tools/delegate/innovate.py, the bake-off record and its lifecycle.

Every subcommand runs through ``main(argv)`` (``preflight`` as a child process, so its
environment is the one under test) against a real git repository built in
``tmp_path``: a committed spec with an Innovation Brief on ``main``, the REQ branch
``feat/REQ-900-fixture`` checked out in its own worktree, the worktree's state copy
holding the phase keys and the primary-path copy holding the rest (ADR-2). The gate
the tester would build is a fixture commit. Each refusal has a must-fire case and a
benign neighbour that passes.
"""
import ast
import datetime
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "tools" / "delegate" / "innovate.py"
RUN_OUTCOME = REPO_ROOT / "tools" / "delegate" / "run_outcome.py"
SPRINT_EXEC = REPO_ROOT / "tools" / "adlc" / "sprint_exec.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


I = _load(SCRIPT, "innovate_under_test")
RO = I.RO

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}

REQ = "REQ-900"
SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
FEAT = "feat/REQ-900-fixture"
STANCES = ("minimal", "ideal", "invert")
OLD = "2026-01-01T00:00:00Z"

BRIEF = """## Innovation Brief

**Fixed interface:** `rank(items) -> list` in `pkg/ranker.py`

**Open axes:**
- the ranking algorithm
- the data structure

| Criterion | Weight | Measure |
|---|---|---|
| correct | 3 | test: AC-1 |
| speed | 2 | benchmark: rank-10k |
| clarity | 1 | review: the code reads plainly |

| Benchmark | Command | Direction |
|---|---|---|
| rank-10k | `python3 bench/rank.py --n 10000 \\| tail -1` | lower-is-better |

| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design with no constraint but the brief. |
| invert | Remove the need for the work. |
"""


def _spec(brief=BRIEF, status="approved"):
    return ("---\nid: REQ-900\ntitle: \"Rank items\"\nstatus: %s\n---\n\n## Description\n\nRank items.\n\n"
            "## Business Rules\n\n- [ ] BR-1: Items are ranked by score.\n\n## Acceptance Criteria\n\n"
            "- [ ] rank orders by score.\n\n%s\n## Open Questions\n\n- [ ] None yet.\n" % (status, brief))


def _git(root, *args):
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout


def _commit(root, files, message="files"):
    for rel, body in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


def _write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@pytest.fixture
def ctx(tmp_path):
    """A repository with the spec committed on ``main``, the REQ branch in its own
    worktree, and both state copies as Phase 1 leaves them."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, {".gitignore": ".worktrees/\n.adlc/specs/*/pipeline-state.json\n",
                   SPEC_REL: _spec(), "src/app.py": "VALUE = 1\n"}, "spec")
    wt = root / ".worktrees" / "REQ-900-fixture"
    _git(root, "worktree", "add", "-q", "-b", FEAT, str(wt))
    W = wt / SPEC_DIR / "pipeline-state.json"
    P = root / SPEC_DIR / "pipeline-state.json"
    repo_entry = {"primary": True, "path": str(wt), "worktree": str(wt), "branch": FEAT,
                  "integrationBranch": "main", "touched": True, "prNumber": 12,
                  "prUrl": "https://example.invalid/pr/12", "prCreatedAt": OLD}
    _write_json(W, {
        "req": REQ, "branch": FEAT, "startedAt": OLD, "completed": False, "currentPhase": 2,
        "completedPhases": [0, 1], "integrationBranch": "main", "repos": {"repo": repo_entry},
        "mergeOrder": ["repo"], "phase4": {"currentTask": None, "completedTasks": [], "failedTasks": []},
        "phaseHistory": [{"phase": 0, "name": "Setup", "completedAt": OLD},
                         {"phase": 1, "name": "Validate spec", "completedAt": OLD}],
        "lane": {"initial": "full", "current": "full"}, "prNumber": 12,
        "prUrl": "https://example.invalid/pr/12", "prCreatedAt": OLD,
    })
    _write_json(P, {
        "req": REQ, "repos": {"repo": {"primary": True, "worktree": str(wt)}},
        "harness": {"version": "6.0.3", "sha": "abc1234"},
        "validateAttempts": {"phase1": 2, "phase3": 0},
        "specAttack": {"status": "ran", "stage": "done", "verdict": "could not find a problem",
                       "findings": [], "at": OLD},
        "lessons": {"step0": ["LESSON-001"], "tasks": {"TASK-001": {"query": "q", "cap": 5, "lessons": [{"id": "LESSON-002"}]}}},
    })
    return {"root": root, "wt": wt, "P": P, "W": W, "tmp": tmp_path, "spec": wt / SPEC_REL}


def _main(capsys, *args):
    rc = I.main([str(a) for a in args])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def _do(capsys, ctx, verb, *args):
    return _main(capsys, verb, "--state", ctx["P"], *args)


def _record_of(ctx):
    return _read_json(ctx["P"]).get("innovate")


def _set_record(ctx, **keys):
    data = _read_json(ctx["P"])
    data["innovate"].update(keys)
    _write_json(ctx["P"], data)


def _mark(ctx, status, **keys):
    data = _read_json(ctx["P"])
    record = {"version": 1, "status": status, "stage": "teams", "run": 1, "pending": None,
              "halts": {}, "rewinds": [], "history": []}
    record.update(keys)
    data["innovate"] = record
    _write_json(ctx["P"], data)


def _outside(path):
    """Every key of a state file but ``innovate``, each as its JSON bytes."""
    data = _read_json(path)
    return {k: json.dumps(v, sort_keys=True) for k, v in data.items() if k != "innovate"}


def _ok(result):
    rc, out, err = result
    assert rc == 0, out + err
    return out


def _to_cost(capsys, ctx):
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    return _ok(_do(capsys, ctx, "phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"],
                   "--spec", ctx["spec"]))


def _to_gate(capsys, ctx):
    _to_cost(capsys, ctx)
    _ok(_do(capsys, ctx, "cost"))
    _ok(_do(capsys, ctx, "halt", "--key", "cost", "--question", "Go ahead with 3 teams?"))
    _ok(_do(capsys, ctx, "answer", "--key", "cost", "--value", "go"))
    return _ok(_do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"]))


def _gate_wt(ctx, run=1):
    return ctx["root"] / ".worktrees" / ("REQ-900-r%d-gate" % run)


MANIFEST = {
    "version": 1,
    "acceptance": {"command": ["python3", "-m", "pytest", "tests/acceptance", "-p", "no:cacheprovider",
                               "--junitxml={junit}"],
                   "timeoutSeconds": 1800, "assertionPattern": "^(assert\\b|AssertionError\\b)",
                   "tests": [{"id": "tests.acceptance.test_rank::test_orders", "rule": "AC-1", "guard": False}]},
    "existing": None, "existingWhy": "the fixture has no suite",
    "benchmarks": [{"name": "rank-10k", "command": ["python3", "bench/rank.py"], "timeoutSeconds": 600}],
    "paths": ["tests/acceptance/test_rank.py", "bench/rank.py"],
    "stubs": ["pkg/ranker.py"],
    "untestable": [],
}


def _build_gate(ctx, run=1):
    """What the tester and ``innovate_gate.py gate-check`` leave: a gate commit and its record."""
    gate = _gate_wt(ctx, run)
    _commit(gate, {"tests/acceptance/test_rank.py": "from pkg.ranker import rank\n\n\ndef test_orders():\n"
                                                    "    assert rank([2, 1]) == [1, 2]\n",
                   "bench/rank.py": "print(1.0)\n", "pkg/ranker.py": "def rank(items):\n    return []\n",
                   SPEC_DIR + "/gate-manifest.json": json.dumps(MANIFEST, indent=2)}, "gate")
    commit = _git(gate, "rev-parse", "HEAD").strip()
    record = _record_of(ctx)
    record["gate"].update(commit=commit, paths=MANIFEST["paths"] + [SPEC_DIR + "/gate-manifest.json"],
                          stubs=MANIFEST["stubs"], testCount=1, manifestSha="0" * 64,
                          baseline={"passed": [], "total": 0})
    _set_record(ctx, gate=record["gate"])
    return commit


def _to_teams(capsys, ctx):
    _to_gate(capsys, ctx)
    commit = _build_gate(ctx)
    _ok(_do(capsys, ctx, "prepare-teams", "--phase-state", ctx["W"]))
    return commit


def _team_wt(ctx, stance, run=1):
    return ctx["root"] / ".worktrees" / ("REQ-900-r%d-%s" % (run, stance))


def _branch(stance, run=1):
    return "innovate/REQ-900-fixture/r%d/%s" % (run, stance)


def _branches(root):
    return _git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split()


def _clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ("CI", "ADLC_EXEC_RUN")}
    env.update(extra)
    return env


def _later(hours=3):
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _preflight(ctx, *args, env=None, req=REQ, repo=None, now="later"):
    """``preflight`` as a child process. The benign environment clears CI and
    ADLC_EXEC_RUN, so it passes where CI sets them. ``now`` defaults to three hours
    on, past the quiet window, so only the window test sees a fresh state."""
    argv = [sys.executable, str(SCRIPT), "preflight", "--req", req, "--repo", str(repo or ctx["root"])]
    if not any(a in args for a in ("--workflow", "--agent")):
        argv += ["--agent", "yes"]
    if now == "later":
        argv += ["--now", _later()]
    elif now:
        argv += ["--now", now]
    proc = subprocess.run(argv + [str(a) for a in args], capture_output=True, text=True,
                          env=env if env is not None else _clean_env(), cwd=str(ctx["tmp"]))
    return proc.returncode, proc.stdout, proc.stderr


# --- the module itself --------------------------------------------------------

def test_vocabularies_are_closed():
    assert I.STATUSES == ("drafting", "in-progress", "stopped", "released", "shipped", "proceed-instead")
    assert I.MARK_STATUSES == ("in-progress", "stopped")
    assert I.STAGES == ("brief", "setup", "phase1", "cost", "gate", "teams", "mechanical", "attack",
                        "compare", "pick", "ship", "report", "done")
    assert I.HALT_KEYS == ("brief", "sizing", "cost", "phase1-questions", "gate-refused", "unfinished-teams",
                           "req-branch-moved", "pick")
    assert set(I.ANSWERS) == set(I.HALT_KEYS)
    assert I.ANSWERS["brief"] == ("confirm", "apply", "edited", "proceed-instead")
    assert I.ANSWERS["sizing"] == ("keep", "apply", "edited", "proceed-instead")
    assert I.ANSWERS["cost"] == ("go", "stop")
    assert I.ANSWERS["gate-refused"] == ("retry", "edited", "stop")
    assert I.ANSWERS["req-branch-moved"] == ("retry", "stop")
    assert I.ENTRY_STATES == ("building", "eliminated", "surviving", "winner", "runner-up")
    assert I.ELIMINATION_REASONS == ("build-failed", "acceptance-failed", "existing-tests-failed",
                                     "benchmark-failed", "gate-files-changed", "no-output")
    assert I.PICK_MATCHES == ("matched", "overridden", "no-recommendation")
    assert [name for name, _ in I.ROSTER] == ["minimal", "ideal", "invert"]
    assert I.RESERVED_STANCES == ("gate",)
    assert I.BRIEF_FIELDS == ("fixedInterface", "openAxes", "criteria", "benchmarks", "stances")
    assert set(I.SEED_OPTIONAL) < set(I.SEED_KEYS)
    assert I.IN_FLIGHT_SECONDS == 7200
    assert I.SUMMARY_KEYS == ("run", "stances", "entries", "recommendation", "pick", "match", "outcome",
                              "sizing", "proposedTeams", "confirmedTeams", "sizingAnswer")


def test_exec_terminal_matches_sprint_exec():
    """The exec terminal statuses are sprint_exec.TERMINAL, loaded by path."""
    sys.path.insert(0, str(SPRINT_EXEC.parent))
    try:
        se = _load(SPRINT_EXEC, "sprint_exec_for_innovate_parity")
    finally:
        sys.path.remove(str(SPRINT_EXEC.parent))
    assert I.EXEC_TERMINAL == se.TERMINAL


def test_module_runs_only_git_and_never_a_shell():
    """No command but git, and never a shell: subprocess is touched only inside _git,
    whose one call is an argv list that starts with "git" and passes shell=False."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    uses = []
    for func in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for node in ast.walk(func):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "subprocess":
                uses.append((func.name, node.attr))
    assert {name for name, _ in uses} == {"_git"}
    assert {attr for _, attr in uses} == {"run", "SubprocessError"}
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "shell":
            assert isinstance(node.value, ast.Constant) and node.value.value is False
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
            assert node.attr not in ("system", "popen", "execv", "execvp", "spawnv", "spawnl")
    git = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_git")
    argv = next(n for n in ast.walk(git) if isinstance(n, ast.Assign) and n.targets[0].id == "argv")
    assert isinstance(argv.value.left, ast.List) and argv.value.left.elts[0].value == "git"


def test_every_command_run_in_a_flow_is_git(capsys, ctx, monkeypatch):
    seen = []
    real = I.subprocess.run

    def spy(argv, **kw):
        # subprocess is shared: record only the calls the module under test makes.
        if sys._getframe(1).f_globals.get("__name__") == I.__name__:
            seen.append((list(argv), kw.get("shell")))
        return real(argv, **kw)

    monkeypatch.setattr(I.subprocess, "run", spy)
    _to_teams(capsys, ctx)
    _ok(_do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "error"))
    assert seen and all(argv[0] == "git" and shell is False for argv, shell in seen)


def test_loads_by_path_with_nothing_on_sys_path(tmp_path):
    probe = ("import importlib.util, sys\n"
             "s = importlib.util.spec_from_file_location('inv', sys.argv[1])\n"
             "m = importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
             "print(m.STAGES[0], m.summary({}))\n")
    proc = subprocess.run([sys.executable, "-I", "-c", probe, str(SCRIPT)], cwd=str(tmp_path),
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["brief", "None"]


def test_unknown_or_missing_subcommand_is_usage(capsys):
    assert _main(capsys)[0] == 2
    assert _main(capsys, "attack")[0] == 2


def test_names_never_start_with_feat():
    assert I.branch_name(REQ, "fixture", 2, "gate") == "innovate/REQ-900-fixture/r2/gate"
    assert I.branch_name(REQ, "fixture", 1, "ideal") == "innovate/REQ-900-fixture/r1/ideal"
    assert I.worktree_path("/r", REQ, 1, "ideal") == "/r/.worktrees/REQ-900-r1-ideal"
    for bad in (("REQ-9", "fixture", 1, "ideal"), (REQ, "Bad Slug", 1, "ideal"), (REQ, "fixture", 0, "ideal"),
                (REQ, "fixture", 1, "../x"), (REQ, "fixture", 1, "Ideal")):
        with pytest.raises(I.UsageError):
            I.branch_name(*bad)


# --- preflight ----------------------------------------------------------------

def test_preflight_refuses_malformed_id_before_any_path(ctx):
    """LESSON-008: the id is checked before a path is built: a missing --repo is never read."""
    for bad in ("REQ-9", "../../etc", "REQ-1234567", "req-900"):
        rc, out, err = _preflight(ctx, req=bad, repo=ctx["tmp"] / "no-such-dir")
        assert rc == 1, err
        assert out.count("\n") == 1 and "does not match ^REQ-[0-9]{3,6}$" in out


def test_preflight_benign_fresh_run(ctx):
    rc, out, err = _preflight(ctx, "--caller", "interactive")
    assert rc == 0, out + err
    assert "mode: agent\n" in out and "run: fresh\n" in out


def test_preflight_refuses_non_interactive_callers(ctx):
    """AC-9 / BR-7, ADR-13: each arm refuses; interactive with no marker passes."""
    cases = [
        ({"ADLC_EXEC_RUN": "1"}, (), "ADLC_EXEC_RUN is set"),
        ({"CI": "true"}, (), "CI is set to a true value"),
        ({}, ("--caller", "subagent"), "the caller is subagent"),
        ({}, ("--caller", "workflow-leaf"), "the caller is workflow-leaf"),
    ]
    for extra, args, reason in cases:
        rc, out, _ = _preflight(ctx, *args, env=_clean_env(**extra))
        assert rc == 1 and reason in out, (extra, args, out)
    for extra in ({}, {"CI": "false"}, {"CI": ""}):
        rc, out, err = _preflight(ctx, "--caller", "interactive", env=_clean_env(**extra))
        assert rc == 0, out + err


def test_preflight_refuses_without_dispatch(ctx):
    """AC-34 / BR-22: no dispatch route refuses; either route passes and names the mode."""
    rc, out, _ = _preflight(ctx, "--workflow", "no", "--agent", "no")
    assert rc == 1 and "neither the Workflow tool nor the Agent tool" in out
    rc, out, _ = _preflight(ctx, "--workflow", "yes", "--agent", "no")
    assert rc == 0 and "mode: workflow\n" in out
    rc, out, _ = _preflight(ctx, "--workflow", "no", "--agent", "yes")
    assert rc == 0 and "mode: agent\n" in out


def test_preflight_refuses_phase_past_one(ctx):
    """AC-27 / BR-1: Phase 4 in progress from an earlier /proceed run is refused,
    whatever its age; a REQ left at Phase 1 passes (benign)."""
    state = _read_json(ctx["W"])
    state.update(currentPhase=4, completedPhases=[0, 1, 2, 3])
    _write_json(ctx["W"], state)
    rc, out, _ = _preflight(ctx, now=_later(hours=24 * 30))
    assert rc == 1
    assert "completedPhases holds 2, 3; currentPhase is 4" in out
    state.update(currentPhase=3, completedPhases=[0, 1, 2])
    _write_json(ctx["W"], state)
    assert _preflight(ctx)[0] == 1
    state.update(currentPhase=2, completedPhases=[0, 1])
    _write_json(ctx["W"], state)
    assert _preflight(ctx)[0] == 0
    # The primary-path copy is read as well.
    data = _read_json(ctx["P"])
    data["currentPhase"] = 3
    _write_json(ctx["P"], data)
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "currentPhase is 3" in out


def test_preflight_in_flight_window(ctx):
    """ADR-11: a state that moved inside the window is in flight; one /proceed left at
    Phase 1 longer ago passes (benign); an exec run not at a terminal is in flight."""
    rc, out, _ = _preflight(ctx, now=None)
    assert rc == 1 and "inside the 120-minute window" in out
    assert _preflight(ctx, now=_later(hours=3))[0] == 0
    data = _read_json(ctx["P"])
    data.update(exec={"pid": 1}, status="running")
    _write_json(ctx["P"], data)
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "in flight under the /sprint exec engine (status 'running')" in out
    for terminal in I.EXEC_TERMINAL:
        data["status"] = terminal
        _write_json(ctx["P"], data)
        assert _preflight(ctx)[0] == 0, terminal
    # With this run's own draft the window does not apply: its own writes are not another's.
    data.pop("exec")
    data.pop("status")
    data["innovate"] = I._new_record()
    _write_json(ctx["P"], data)
    assert _preflight(ctx, now=None)[0] == 0
    # A released REQ may be live under /proceed: the window applies (BR-1).
    data["innovate"]["status"] = "released"
    _write_json(ctx["P"], data)
    rc, out, _ = _preflight(ctx, now=None)
    assert rc == 1 and "inside the 120-minute window" in out


def test_preflight_refuses_cross_repo_complete_and_design_files(ctx):
    pytest.importorskip("yaml")
    config = ctx["root"] / ".adlc" / "config.yml"
    config.write_text("repos:\n  web:\n    primary: true\n  api:\n    path: ../api\n", encoding="utf-8")
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "cross-repo REQ is out of scope" in out
    config.write_text("repos:\n  web:\n    primary: true\n  web:\n    primary: true\n", encoding="utf-8")
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "malformed (duplicate-key)" in out
    config.write_text("repos:\n  web:\n    primary: true\n", encoding="utf-8")
    assert _preflight(ctx)[0] == 0
    (ctx["root"] / SPEC_REL).write_text(_spec(status="complete"), encoding="utf-8")
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "spec status is complete" in out
    (ctx["root"] / SPEC_REL).write_text(_spec(), encoding="utf-8")
    (ctx["root"] / SPEC_DIR / "architecture.md").write_text("# design\n", encoding="utf-8")
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "holds architecture.md" in out
    (ctx["root"] / SPEC_DIR / "architecture.md").unlink()
    (ctx["wt"] / SPEC_DIR / "tasks").mkdir()
    rc, out, _ = _preflight(ctx)
    assert rc == 1 and "holds tasks" in out


def test_preflight_resumes_a_pending_halt(capsys, ctx):
    """A drafting record with a halt still pending is a resume, so the session asks
    the halt again rather than reading 'no bake-off is recorded'."""
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    _ok(_do(capsys, ctx, "halt", "--key", "brief", "--question", "Confirm the brief?"))
    rc, out, err = _preflight(ctx)
    assert rc == 0, out + err
    assert "run: resume\n" in out


def test_preflight_marks_lift_phase_and_design_refusals(ctx):
    """In-progress is a resume and stopped a new run: the phase, architecture.md and
    tasks/ refusals are lifted; any other status is not a mark."""
    state = _read_json(ctx["W"])
    state.update(currentPhase=4, completedPhases=[0, 1, 2, 3])
    _write_json(ctx["W"], state)
    (ctx["root"] / SPEC_DIR / "architecture.md").write_text("# design\n", encoding="utf-8")
    (ctx["root"] / SPEC_DIR / "tasks").mkdir()
    for status, run in (("in-progress", "resume"), ("stopped", "new-run")):
        _mark(ctx, status)
        rc, out, err = _preflight(ctx)
        assert rc == 0, out + err
        assert "run: %s\n" % run in out
    for status in ("released", "shipped", "drafting"):
        _mark(ctx, status)
        assert _preflight(ctx)[0] == 1, status
    # Status complete is never lifted.
    _mark(ctx, "in-progress")
    (ctx["root"] / SPEC_REL).write_text(_spec(status="complete"), encoding="utf-8")
    assert _preflight(ctx)[0] == 1


# --- brief, roster ------------------------------------------------------------

def _brief(capsys, tmp_path, brief, *args):
    spec = tmp_path / "requirement.md"
    spec.write_text(_spec(brief), encoding="utf-8")
    return _main(capsys, "brief", "--spec", spec, *args)


def test_brief_complete_passes(capsys, tmp_path):
    """BR-6 benign: a complete brief passes and its stances set the team count."""
    rc, out, err = _brief(capsys, tmp_path, BRIEF)
    assert rc == 0, out + err
    assert out == "brief: complete\nteams: 3\nstances: minimal,ideal,invert\n"
    brief, problems = I.parse_brief(_spec())
    assert problems == []
    assert brief["benchmarks"] == [{"name": "rank-10k", "command": "python3 bench/rank.py --n 10000 | tail -1",
                                    "direction": "lower-is-better"}]
    assert [c["weight"] for c in brief["criteria"]] == [3, 2, 1]
    assert brief["openAxes"] == ["the ranking algorithm", "the data structure"]


def test_brief_names_missing_fields(capsys, tmp_path):
    """AC-19 / BR-4: every missing or bad field is named, not just the first."""
    rc, out, _ = _brief(capsys, tmp_path, "")
    assert rc == 1 and "no ## Innovation Brief section" in out
    for field in ("fixedInterface", "openAxes", "criteria", "stances"):
        assert "brief field %s: missing" % field in out
    assert "benchmarks: missing" not in out
    broken = (BRIEF.replace("**Open axes:**\n- the ranking algorithm\n- the data structure\n", "")
              .replace("| correct | 3 |", "| correct | 0 |")
              .replace("| clarity | 1 | review: the code reads plainly |", "| clarity | 1 |  |")
              .replace("| speed | 2 | benchmark: rank-10k |", "| speed | x | benchmark: rank-1m |")
              .replace("lower-is-better", "faster"))
    rc, out, _ = _brief(capsys, tmp_path, broken)
    assert rc == 1
    lines = out.splitlines()
    assert any("openAxes: missing" in line for line in lines)
    assert any("'correct') has weight '0', not a positive integer" in line for line in lines)
    assert any("'speed') has weight 'x'" in line for line in lines)
    assert any("'clarity') has no measure" in line for line in lines)
    assert any("direction 'faster'" in line for line in lines)
    assert any("names benchmark 'rank-1m', which the benchmark table does not have" in line for line in lines)
    # A brief inside an HTML comment is no brief.
    rc, out, _ = _brief(capsys, tmp_path, "<!--\n" + BRIEF + "-->\n")
    assert rc == 1 and "no ## Innovation Brief section" in out


def test_brief_refuses_no_fixed_interface(capsys, tmp_path):
    """AC-8 / BR-5: no fixed interface, or one that reads none, refuses with BR-5's reason."""
    for brief in (BRIEF.replace("**Fixed interface:** `rank(items) -> list` in `pkg/ranker.py`\n", ""),
                  BRIEF.replace("`rank(items) -> list` in `pkg/ranker.py`", "none"),
                  BRIEF.replace("`rank(items) -> list` in `pkg/ranker.py`", "**None.**")):
        rc, out, _ = _brief(capsys, tmp_path, brief)
        assert rc == 1
        assert "cannot share one test suite" in out and "goes through /proceed (BR-5)" in out
    assert _brief(capsys, tmp_path, BRIEF.replace("in `pkg/ranker.py`", "in `none.py`"))[0] == 0


def test_brief_refuses_duplicate_names_and_unknown_benchmark():
    """parse_brief's cross-checks: a criterion or a benchmark named twice, and a
    benchmark: measure naming no row of the Benchmarks table."""
    twice = BRIEF.replace("| clarity | 1 |", "| correct | 1 |")
    assert any("correct' appears twice" in p for p in I.parse_brief(_spec(twice))[1])
    bench_twice = BRIEF.replace("| rank-10k | `python3", "| rank-10k | `true` | lower-is-better |\n| rank-10k | `python3")
    assert any("benchmarks: 'rank-10k' appears twice" in p for p in I.parse_brief(_spec(bench_twice))[1])
    unknown = BRIEF.replace("benchmark: rank-10k", "benchmark: rank-1m")
    assert any("names benchmark" in p for p in I.parse_brief(_spec(unknown))[1])
    assert I.parse_brief(_spec())[1] == []


def test_brief_stance_count_sets_team_count(capsys, tmp_path):
    """AC-28 / BR-8: innovate.teams sizes a draft; a confirmed brief's stances set the
    team count, and a five-stance brief is refused, as are reserved, duplicate and bad names."""
    pytest.importorskip("yaml")
    config = tmp_path / "config.yml"
    config.write_text("innovate:\n  teams: 4\n", encoding="utf-8")
    rc, out, _ = _main(capsys, "roster", "--config", config)
    assert rc == 0 and "teams: 4\nstances: minimal,ideal,invert,draft-4\n" in out
    rc, out, _ = _brief(capsys, tmp_path, BRIEF, "--config", config)
    assert rc == 0 and "teams: 3\n" in out and "innovate.teams is 4" in out
    rows = "".join("| s%s | directive %s |\n" % (c, c) for c in "abcde")
    five = BRIEF.split("| Stance | Directive |")[0] + "| Stance | Directive |\n|---|---|\n" + rows
    rc, out, _ = _brief(capsys, tmp_path, five)
    assert rc == 1 and "5 stances, outside 2 to 4" in out
    one = BRIEF.replace("| ideal | The best design with no constraint but the brief. |\n", "").replace(
        "| invert | Remove the need for the work. |\n", "")
    assert "1 stances, outside 2 to 4" in _brief(capsys, tmp_path, one)[1]
    bad = BRIEF.replace("| ideal |", "| gate |").replace("| invert |", "| minimal |")
    rc, out, _ = _brief(capsys, tmp_path, bad)
    assert rc == 1 and "reserved stance gate" in out and "'minimal' appears twice" in out
    for name in ("Ideal", "x", "ideal_x", "9lives"):
        rc, out, _ = _brief(capsys, tmp_path, BRIEF.replace("| ideal |", "| %s |" % name))
        assert rc == 1 and "not a slug" in out, name
    four = BRIEF.replace("| invert | Remove the need for the work. |\n",
                         "| invert | Remove the need for the work. |\n| fast | The fastest. |\n")
    rc, out, _ = _brief(capsys, tmp_path, four)
    assert rc == 0 and "teams: 4\n" in out


def test_roster_refuses_out_of_range_teams(capsys, tmp_path):
    """AC-10 / BR-8: 5, 1 and "three" are refused, never clamped; no config is three."""
    rc, out, _ = _main(capsys, "roster", "--repo", tmp_path)
    assert rc == 0 and out.startswith("teams: 3\nstances: minimal,ideal,invert\n")
    pytest.importorskip("yaml")
    config = tmp_path / "config.yml"
    for value, reason in (("5", "is 5, outside 2 to 4"), ("1", "is 1, outside 2 to 4"),
                          ('"three"', "is 'three', not an integer"), ("true", "is True, not an integer"),
                          ('"3"', "is '3', not an integer")):
        config.write_text("innovate:\n  teams: %s\n" % value, encoding="utf-8")
        rc, out, _ = _main(capsys, "roster", "--config", config)
        assert rc == 1 and reason in out and "never clamped" in out, value
        assert "teams:" not in out.split("refused")[0]
    config.write_text("innovate:\n  teams: 2\n", encoding="utf-8")
    assert _main(capsys, "roster", "--config", config)[1].startswith("teams: 2\nstances: minimal,ideal\n")
    config.write_text("innovate:\n  team: 3\n", encoding="utf-8")
    assert _main(capsys, "roster", "--config", config)[0] == 1
    config.write_text("innovate: [1]\n", encoding="utf-8")
    assert _main(capsys, "roster", "--config", config)[0] == 1


# --- the halt record ----------------------------------------------------------

def test_begin_writes_only_the_drafting_record(capsys, ctx):
    before = _outside(ctx["P"])
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    record = _record_of(ctx)
    assert record["status"] == "drafting" and record["stage"] == "brief" and record["run"] == 0
    assert _outside(ctx["P"]) == before
    raw = ctx["P"].read_bytes()
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    assert ctx["P"].read_bytes() == raw
    assert _do(capsys, ctx, "begin", "--req", "REQ-901")[0] == 2
    # No primary-path copy yet: the record creates it.
    ctx["P"].unlink()
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    assert set(_read_json(ctx["P"])) == {"req", "innovate"}


def test_answer_refuses_other_halt_key(capsys, ctx):
    """AC-33 / BR-23 (LESSON-959): an answer keyed pick to a pending cost halt is
    refused, nothing changes, and resume asks the cost halt again."""
    _to_cost(capsys, ctx)
    _ok(_do(capsys, ctx, "cost"))
    _ok(_do(capsys, ctx, "halt", "--key", "cost", "--question", "Run 3 teams, 5 to 10 agent runs?"))
    before = ctx["P"].read_bytes()
    rc, _, err = _do(capsys, ctx, "answer", "--key", "pick", "--value", "minimal")
    assert rc == 2 and "the cost halt is pending" in err
    assert ctx["P"].read_bytes() == before
    rc, out, _ = _do(capsys, ctx, "resume")
    assert rc == 0
    assert "pending: cost\nquestion: Run 3 teams, 5 to 10 agent runs?\n" in out
    rc, out, _ = _do(capsys, ctx, "answer", "--key", "cost", "--value", "maybe")
    assert rc == 1 and "go | stop" in out
    assert ctx["P"].read_bytes() == before
    # Benign: the answer for the pending key is applied.
    rc, out, _ = _do(capsys, ctx, "answer", "--key", "cost", "--value", "GO")
    assert rc == 0 and out == "answered: cost = go\n"
    record = _record_of(ctx)
    assert record["pending"] is None and record["halts"]["cost"]["answer"] == "go"
    assert record["cost"]["confirmedAt"] and record["stage"] == "gate"
    assert "pending: none" in _do(capsys, ctx, "resume")[1]
    rc, _, err = _do(capsys, ctx, "answer", "--key", "cost", "--value", "go")
    assert rc == 2 and "no halt is pending" in err


def test_halt_refuses_a_second_pending_halt(capsys, ctx):
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    _ok(_do(capsys, ctx, "halt", "--key", "brief", "--question", "Confirm the brief?"))
    raw = ctx["P"].read_bytes()
    assert _ok(_do(capsys, ctx, "halt", "--key", "brief", "--question", "again?")).endswith(
        "question: Confirm the brief?\n")
    assert ctx["P"].read_bytes() == raw
    rc, _, err = _do(capsys, ctx, "halt", "--key", "cost", "--question", "Go?")
    assert rc == 2
    assert _do(capsys, ctx, "answer", "--key", "brief", "--value", "yes")[0] == 1
    assert _ok(_do(capsys, ctx, "answer", "--key", "brief", "--value", "edited")) == "answered: brief = edited\n"
    rc, _, err = _do(capsys, ctx, "halt", "--key", "cost", "--question", "Go?")
    assert rc == 2 and "only while the run is in-progress" in err


def test_answer_grammars(capsys, ctx):
    """Each key's value grammar is enforced; gate-refused retry opens the next round."""
    _to_teams(capsys, ctx)
    secret = "sk-" + "d" * 30
    _ok(_do(capsys, ctx, "halt", "--key", "phase1-questions", "--question", "Who may rank?"))
    _ok(_do(capsys, ctx, "answer", "--key", "phase1-questions", "--value", "Admins only. " + secret + " " + "x" * 3000))
    answer = _record_of(ctx)["halts"]["phase1-questions"]["answer"]
    assert secret not in answer and "[REDACTED]" in answer and len(answer) <= 1500
    _ok(_do(capsys, ctx, "halt", "--key", "gate-refused", "--question", "Retry?"))
    assert _do(capsys, ctx, "answer", "--key", "gate-refused", "--value", "go")[0] == 1
    rc, out, _ = _do(capsys, ctx, "answer", "--key", "gate-refused", "--value", "retry")
    assert rc == 0 and "gate round: 2" in out and _record_of(ctx)["gate"]["round"] == 2
    _ok(_do(capsys, ctx, "halt", "--key", "req-branch-moved", "--question", "Moved?"))
    assert _do(capsys, ctx, "answer", "--key", "req-branch-moved", "--value", "merge")[0] == 1
    _ok(_do(capsys, ctx, "answer", "--key", "req-branch-moved", "--value", "stop"))
    _ok(_do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "error"))
    _ok(_do(capsys, ctx, "halt", "--key", "unfinished-teams", "--question", "Teams ideal, invert?"))
    for bad in ("ideal=redispatch", "ideal=redispatch,invert=keep", "ideal=redispatch,ideal=abandon",
                "ideal=redispatch,invert=abandon,minimal=abandon"):
        assert _do(capsys, ctx, "answer", "--key", "unfinished-teams", "--value", bad)[0] == 1, bad
    out = _ok(_do(capsys, ctx, "answer", "--key", "unfinished-teams", "--value", "invert=abandon, ideal=redispatch"))
    assert out == "answered: unfinished-teams = ideal=redispatch,invert=abandon\n"
    _ok(_do(capsys, ctx, "halt", "--key", "pick", "--question", "Pick?"))
    record = _record_of(ctx)
    record["entries"]["ideal"]["state"] = "surviving"
    _set_record(ctx, entries=record["entries"])
    for value in ("ideal", "none"):
        rc, out, err = _do(capsys, ctx, "answer", "--key", "pick", "--value", value)
        assert rc == 2 and "pick --stance" in out + err, (value, out, err)
    assert _record_of(ctx).get("pending") == "pick"


# --- start, the run number, the mark ------------------------------------------

def test_start_assigns_r1_and_sets_the_mark(capsys, ctx):
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    out = _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    assert out == "innovate: r1 started (stage setup)\n"
    record = _record_of(ctx)
    assert record["status"] == "in-progress" and record["run"] == 1
    assert record["slug"] == "fixture" and record["reqBranch"] == FEAT
    raw = ctx["P"].read_bytes()
    assert "already in progress" in _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    assert ctx["P"].read_bytes() == raw


def test_new_run_after_stop_uses_r2(capsys, ctx):
    """AC-26 / BR-15: after a stop, the next run is r2, the r1 entries go to history,
    every name carries /r2/, and the r1 branches are kept. No name is under feat/."""
    _to_teams(capsys, ctx)
    _ok(_do(capsys, ctx, "stop", "--reason", "no-survivors"))
    r1 = set(_branches(ctx["root"]))
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    assert _record_of(ctx)["status"] == "stopped", "the mark holds until the next run starts (BR-3)"
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    record = _record_of(ctx)
    assert record["run"] == 2 and record["status"] == "in-progress"
    assert record["history"][0]["run"] == 1 and record["history"][0]["outcome"] == "stopped"
    assert set(record["history"][0]["entries"]) == set(STANCES)
    for key in ("entries", "gate", "cost"):
        assert key not in record
    assert _ok(_do(capsys, ctx, "phase1-plan", "--phase-state", ctx["W"])) == "reuse\n"
    _ok(_do(capsys, ctx, "phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"], "--spec", ctx["spec"]))
    assert "cost" not in _record_of(ctx), "a new run always asks the cost halt"
    _ok(_do(capsys, ctx, "cost"))
    _ok(_do(capsys, ctx, "halt", "--key", "cost", "--question", "Go?"))
    _ok(_do(capsys, ctx, "answer", "--key", "cost", "--value", "go"))
    out = _ok(_do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"]))
    assert "innovate/REQ-900-fixture/r2/gate" in out
    _build_gate(ctx, run=2)
    _ok(_do(capsys, ctx, "prepare-teams", "--phase-state", ctx["W"]))
    names = _ok(_do(capsys, ctx, "branches")).split()
    assert names == ["innovate/REQ-900-fixture/r2/gate"] + [_branch(s, 2) for s in STANCES]
    assert all("/r2/" in n and not n.startswith("feat/") for n in names)
    assert r1 <= set(_branches(ctx["root"]))
    assert all(_team_wt(ctx, s, 2).is_dir() for s in STANCES)
    # Released, then a third run: r3.
    _ok(_do(capsys, ctx, "stop", "--reason", "operator"))
    _ok(_do(capsys, ctx, "release"))
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    assert _record_of(ctx)["status"] == "drafting"
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    record = _record_of(ctx)
    assert record["run"] == 3 and [h["outcome"] for h in record["history"]] == ["stopped", "released"]


def test_guard_holds_under_both_marks(capsys, ctx):
    """AC-14, AC-26 / BR-3: guard exits 1 under in-progress and stopped, however old
    the phase, naming the ways forward; 0 under released, shipped, drafting, or none."""
    rc, out, _ = _do(capsys, ctx, "guard")
    assert rc == 0 and "not held (no bake-off)" in out
    _mark(ctx, "in-progress")
    rc, out, _ = _do(capsys, ctx, "guard")
    assert rc == 1 and "held by an innovate run, in-progress" in out and "resume it with /innovate REQ-900" in out
    _mark(ctx, "stopped")
    rc, out, _ = _do(capsys, ctx, "guard")
    assert rc == 1 and "/innovate REQ-900 --release" in out and "/proceed REQ-900 continues from Phase 2" in out
    for status in ("released", "shipped", "drafting"):
        _mark(ctx, status)
        rc, out, _ = _do(capsys, ctx, "guard")
        assert rc == 0 and "not held (%s)" % status in out
    data = _read_json(ctx["P"])
    data["innovate"] = {"status": "running"}
    _write_json(ctx["P"], data)
    assert _do(capsys, ctx, "guard")[0] == 1, "an unreadable record holds the REQ (fail closed)"
    ctx["P"].unlink()
    assert _do(capsys, ctx, "guard")[0] == 0


def test_stop_keeps_entries_and_phase_one_state(capsys, ctx):
    """AC-7 / BR-15: a stop sets stopped and touches no phase key, entry or branch."""
    _to_teams(capsys, ctx)
    w_before = ctx["W"].read_bytes()
    p_before = _outside(ctx["P"])
    entries = _record_of(ctx)["entries"]
    out = _ok(_do(capsys, ctx, "stop", "--reason", "no-survivors"))
    assert "stopped (no-survivors)" in out
    record = _record_of(ctx)
    assert record["status"] == "stopped" and record["stopReason"] == "no-survivors"
    assert record["entries"] == entries
    assert ctx["W"].read_bytes() == w_before and _outside(ctx["P"]) == p_before
    state = _read_json(ctx["W"])
    assert state["completedPhases"] == [0, 1] and state["currentPhase"] == 2
    assert {_branch(s) for s in STANCES} | {_branch("gate")} <= set(_branches(ctx["root"]))
    raw = ctx["P"].read_bytes()
    _ok(_do(capsys, ctx, "stop", "--reason", "operator"))
    assert ctx["P"].read_bytes() == raw
    assert _do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"])[0] == 2
    _ok(_do(capsys, ctx, "release"))
    assert _record_of(ctx)["status"] == "released" and _do(capsys, ctx, "guard")[0] == 0


def test_stop_and_release_order(capsys, ctx):
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    assert _do(capsys, ctx, "stop", "--reason", "operator")[0] == 2
    assert _do(capsys, ctx, "release")[0] == 2
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    assert _do(capsys, ctx, "release")[0] == 2
    _ok(_do(capsys, ctx, "halt", "--key", "phase1-questions", "--question", "Q?"))
    assert _do(capsys, ctx, "stop", "--reason", "operator")[0] == 2


# --- Phase 1: the plan, the rewind and the record -----------------------------

def test_phase1_plan_reuse_or_rerun(capsys, ctx):
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    assert _ok(_do(capsys, ctx, "phase1-plan", "--phase-state", ctx["W"])) == "rerun\n"
    _ok(_do(capsys, ctx, "phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"], "--spec", ctx["spec"]))
    assert _ok(_do(capsys, ctx, "phase1-plan", "--phase-state", ctx["W"])) == "reuse\n"
    # The worktree is found from the primary-path copy's repos when --phase-state is omitted.
    assert _ok(_do(capsys, ctx, "phase1-plan")) == "reuse\n"
    _commit(ctx["wt"], {SPEC_REL: _spec(BRIEF.replace("The smallest change", "The tiniest change"))}, "edit brief")
    assert _ok(_do(capsys, ctx, "phase1-plan", "--phase-state", ctx["W"])) == "rerun\n"


def test_rewind_trims_to_phase_zero(capsys, ctx):
    """ADR-3 rule 3b: the history event, completedPhases [0], currentPhase 1, and the
    attack and the Phase-1 attempts moved into innovate.rewinds; only while in-progress."""
    _to_cost(capsys, ctx)
    attack = _read_json(ctx["P"])["specAttack"]
    out = _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    assert "completedPhases [0], currentPhase 1" in out
    state = _read_json(ctx["W"])
    assert state["completedPhases"] == [0] and state["currentPhase"] == 1
    event = state["phaseHistory"][-1]
    assert event["event"] == "innovate-rewind" and event["run"] == 1 and event["reason"] == "spec-changed"
    assert len(state["phaseHistory"]) == 3, "phaseHistory stays append-only"
    primary = _read_json(ctx["P"])
    assert "specAttack" not in primary and "phase1" not in primary["validateAttempts"]
    rewind = primary["innovate"]["rewinds"][0]
    assert rewind["specAttack"] == attack and rewind["validatePhase1"] == 2
    assert "phase1" not in primary["innovate"] and primary["innovate"]["stage"] == "phase1"
    assert _ok(_do(capsys, ctx, "phase1-plan", "--phase-state", ctx["W"])) == "rerun\n"
    # Refused unless in-progress.
    for status in ("stopped", "drafting", "released"):
        _set_record(ctx, status=status)
        before = (ctx["P"].read_bytes(), ctx["W"].read_bytes())
        rc, _, err = _do(capsys, ctx, "rewind", "--reason", "brief-changed", "--phase-state", ctx["W"])
        assert rc == 2 and "only while the run is in-progress" in err
        assert (ctx["P"].read_bytes(), ctx["W"].read_bytes()) == before


def test_rewind_interrupted_between_its_writes_resumes(capsys, ctx, monkeypatch):
    """The phase state is written first; a crash before the primary write is finished
    by a second rewind, which adds no second history event."""
    _to_cost(capsys, ctx)
    real = I._update
    calls = []

    def crash(path, mutate):
        calls.append(path)
        if len(calls) == 2:
            raise KeyboardInterrupt("crash between the writes")
        return real(path, mutate)

    monkeypatch.setattr(I, "_update", crash)
    with pytest.raises(KeyboardInterrupt):
        _do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"])
    monkeypatch.setattr(I, "_update", real)
    assert _read_json(ctx["W"])["currentPhase"] == 1 and "specAttack" in _read_json(ctx["P"])
    _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    history = _read_json(ctx["W"])["phaseHistory"]
    assert sum(1 for h in history if h.get("event") == "innovate-rewind") == 1
    primary = _read_json(ctx["P"])
    assert "specAttack" not in primary and len(primary["innovate"]["rewinds"]) == 1


def test_rewind_keeps_the_cost_unless_the_stances_changed(capsys, ctx):
    """BR-10: a rewind and a new Phase 1 drop the confirmed cost only if the stances
    changed; the fingerprint survives the rewind on its rewinds entry."""
    _to_cost(capsys, ctx)
    _ok(_do(capsys, ctx, "cost"))
    _ok(_do(capsys, ctx, "halt", "--key", "cost", "--question", "Go?"))
    _ok(_do(capsys, ctx, "answer", "--key", "cost", "--value", "go"))
    attack = _read_json(ctx["P"])["specAttack"]

    def redo_phase1():
        state = _read_json(ctx["W"])
        state.update(completedPhases=[0, 1], currentPhase=2)
        _write_json(ctx["W"], state)
        data = _read_json(ctx["P"])
        data["specAttack"] = attack
        _write_json(ctx["P"], data)
        _ok(_do(capsys, ctx, "phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"],
                "--spec", ctx["spec"]))

    _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    assert _record_of(ctx)["rewinds"][-1]["stancesSha"]
    redo_phase1()
    assert "cost" in _record_of(ctx), "the same stances keep the confirmed cost"
    # Two rewinds with no phase1-done between them carry the fingerprint forward.
    _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    redo_phase1()
    assert "cost" in _record_of(ctx)
    _ok(_do(capsys, ctx, "rewind", "--reason", "brief-changed", "--phase-state", ctx["W"]))
    _commit(ctx["wt"], {SPEC_REL: _spec(BRIEF.replace("The smallest change", "The least change"))}, "stance")
    redo_phase1()
    assert "cost" not in _record_of(ctx), "changed stances ask the cost halt again"


def test_phase1_done_refuses_skipped_phase(capsys, ctx):
    """AC-31 / BR-9: a skipped phase or a lite-lane attack skip is refused; a
    full-lane Phase 1 whose attack is done is recorded (benign)."""
    _ok(_do(capsys, ctx, "begin", "--req", REQ))
    _ok(_do(capsys, ctx, "start", "--phase-state", ctx["W"]))
    done = ("phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"], "--spec", ctx["spec"])
    state = _read_json(ctx["W"])
    state["phaseHistory"].append({"phase": 2, "name": "Architect", "skipped": "lite", "completedAt": OLD})
    _write_json(ctx["W"], state)
    raw = ctx["P"].read_bytes()
    rc, out, _ = _do(capsys, ctx, *done)
    assert rc == 1 and "records phase 2 as skipped" in out
    assert ctx["P"].read_bytes() == raw
    # A skip before an escalation is history, not this Phase 1's lane.
    state["phaseHistory"].append({"event": "escalated", "phase": 5, "at": OLD, "trigger": "reversal"})
    _write_json(ctx["W"], state)
    assert _do(capsys, ctx, *done)[0] == 0
    _set_record(ctx, stage="phase1")
    state["phaseHistory"] = state["phaseHistory"][:-2]
    _write_json(ctx["W"], state)
    data = _read_json(ctx["P"])
    data["specAttack"] = {"status": "skipped", "skipReason": "lite-lane", "at": OLD}
    _write_json(ctx["P"], data)
    rc, out, _ = _do(capsys, ctx, *done)
    assert rc == 1 and "skipped / lite-lane" in out
    for attack, reason in (({"status": "skipped", "skipReason": "invalid-output", "at": OLD}, "invalid-output"),
                           ({"status": "ran", "stage": "fixed", "at": OLD}, "stage 'fixed', not done"),
                           (None, "no spec attack is recorded")):
        if attack is None:
            data.pop("specAttack")
        else:
            data["specAttack"] = attack
        _write_json(ctx["P"], data)
        rc, out, _ = _do(capsys, ctx, *done)
        assert rc == 1 and reason in out, reason
    state.update(completedPhases=[0])
    _write_json(ctx["W"], state)
    data["specAttack"] = {"status": "skipped", "skipReason": "disabled-by-config", "at": OLD}
    _write_json(ctx["P"], data)
    rc, out, _ = _do(capsys, ctx, *done)
    assert rc == 1 and "not [0, 1] and 2" in out
    state.update(completedPhases=[0, 1])
    _write_json(ctx["W"], state)
    rc, out, err = _do(capsys, ctx, *done)
    assert rc == 0, out + err
    phase1 = _record_of(ctx)["phase1"]
    assert phase1["specSha"] == hashlib.sha256(ctx["spec"].read_bytes()).hexdigest()
    assert phase1["head"] == _git(ctx["wt"], "rev-parse", "HEAD").strip()
    record = _record_of(ctx)
    assert [s["name"] for s in record["stances"]] == list(STANCES)
    assert phase1["stancesSha"] == I.stances_sha(record["stances"]) and record["stage"] == "cost"
    # An uncommitted spec is never fingerprinted.
    _set_record(ctx, stage="phase1")
    ctx["spec"].write_text(_spec() + "\nmore\n", encoding="utf-8")
    rc, _, err = _do(capsys, ctx, *done)
    assert rc == 2 and "differs from HEAD" in err


def test_cost_estimate(capsys, ctx):
    _to_cost(capsys, ctx)
    out = _ok(_do(capsys, ctx, "cost"))
    assert "teams: 3\ncost: 5 to 10 agent runs" in out
    assert _record_of(ctx)["cost"] == {"teams": 3, "low": 5, "high": 10}
    assert I.cost_estimate(2) == (4, 8) and I.cost_estimate(4) == (6, 12)


def test_cost_counts_no_comparator_without_a_review_criterion(capsys, ctx):
    """REQ-750 BR-10 / AC-6: a brief whose criteria are all test: or benchmark: needs no
    comparator, so the estimate counts none. The command-level case with a review:
    criterion is test_cost_estimate; here only cost_estimate itself is checked both ways."""
    assert I.cost_estimate(3, comparator=False) == (4, 9)
    assert I.cost_estimate(3, comparator=True) == I.cost_estimate(3) == (5, 10)
    brief = BRIEF.replace("| clarity | 1 | review: the code reads plainly |\n", "")
    assert "review:" not in brief
    _commit(ctx["wt"], {SPEC_REL: _spec(brief)}, "no review criterion")
    _to_cost(capsys, ctx)
    out = _ok(_do(capsys, ctx, "cost"))
    assert "teams: 3\ncost: 4 to 9 agent runs" in out
    assert "no comparator: no criterion needs judgement" in out and "one comparator" not in out
    assert _record_of(ctx)["cost"] == {"teams": 3, "low": 4, "high": 9}


def test_cost_counts_the_comparator_when_the_brief_cannot_be_read(ctx):
    """REQ-750 BR-10: the estimate errs high. No phase1.head, a head that is not a
    SHA, a SHA of no commit, a commit with no spec, and a spec whose brief does not
    parse each count the comparator; the readable brief with a review: criterion
    counts it too."""
    repo = str(ctx["root"])
    rel = SPEC_DIR
    head = _git(ctx["wt"], "rev-parse", "HEAD").strip()
    assert I.needs_comparator(None) is True
    for phase1 in ({}, {"head": "nope"}, {"head": "0" * 40}):
        assert I.phase1_criteria(repo, {"phase1": phase1}, rel) is None
    criteria = I.phase1_criteria(repo, {"phase1": {"head": head}}, rel)
    assert [c["source"] for c in criteria] == ["measured", "measured", "judged"]
    assert I.needs_comparator(criteria) is True
    assert I.needs_comparator([c for c in criteria if c["source"] == "measured"]) is False
    _commit(ctx["wt"], {"other.txt": "x\n"}, "unrelated")
    _git(ctx["wt"], "rm", "-q", SPEC_REL)
    _git(ctx["wt"], "commit", "-q", "-m", "no spec")
    nospec = _git(ctx["wt"], "rev-parse", "HEAD").strip()
    assert I.phase1_criteria(repo, {"phase1": {"head": nospec}}, rel) is None
    _commit(ctx["wt"], {SPEC_REL: _spec("## Innovation Brief\n\nnothing here\n")}, "broken brief")
    broken = _git(ctx["wt"], "rev-parse", "HEAD").strip()
    assert I.phase1_criteria(repo, {"phase1": {"head": broken}}, rel) is None


# --- the gate and the teams -----------------------------------------------------

def test_prepare_gate_cuts_from_the_req_head(capsys, ctx):
    rc, _, err = _do(capsys, ctx, "prepare-gate")
    assert rc == 2
    _to_cost(capsys, ctx)
    rc, _, err = _do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"])
    assert rc == 2 and "the cost is not confirmed" in err
    _ok(_do(capsys, ctx, "cost"))
    _ok(_do(capsys, ctx, "halt", "--key", "cost", "--question", "Go?"))
    _ok(_do(capsys, ctx, "answer", "--key", "cost", "--value", "go"))
    out = _ok(_do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"]))
    head = _git(ctx["wt"], "rev-parse", "HEAD").strip()
    gate = _record_of(ctx)["gate"]
    assert gate["branch"] == _branch("gate") and gate["base"] == head and gate["round"] == 1
    assert gate["worktree"] == str(_gate_wt(ctx)) and gate["attempts"] == []
    # The brief's benchmarks are recorded once, by the one brief parser, for gate-check to
    # compare the manifest with: the escaped | inside the backticked command is kept.
    assert gate["benchmarks"] == [{"name": "rank-10k",
                                   "command": "python3 bench/rank.py --n 10000 | tail -1"}]
    assert _git(_gate_wt(ctx), "symbolic-ref", "--short", "HEAD").strip() == _branch("gate")
    assert _git(_gate_wt(ctx), "rev-parse", "HEAD").strip() == head
    assert "(created)" in out
    raw = ctx["P"].read_bytes()
    assert "(kept)" in _ok(_do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"]))
    assert ctx["P"].read_bytes() == raw


def test_prepare_gate_recut_opens_a_new_round(capsys, ctx):
    """BR-10: after an edit at the gate-refused halt, the unpushed gate is removed and
    cut again from the REQ branch's new head; a pushed gate is never recut."""
    _to_gate(capsys, ctx)
    _commit(_gate_wt(ctx), {"tests/acceptance/test_rank.py": "def test_x():\n    assert 0\n"}, "tester")
    _commit(ctx["wt"], {SPEC_REL: _spec(BRIEF.replace("the data structure", "the storage"))}, "spec edit")
    new_head = _git(ctx["wt"], "rev-parse", "HEAD").strip()
    # Phase 1 never saw the edit: neither a resume nor a recut cuts a gate there (BR-9).
    raw = ctx["P"].read_bytes()
    for flags in ((), ("--recut",)):
        rc, _, err = _do(capsys, ctx, "prepare-gate", *flags, "--phase-state", ctx["W"])
        assert rc == 2 and "run innovate.py rewind and Phase 1 again" in err, flags
    assert ctx["P"].read_bytes() == raw and (_gate_wt(ctx) / "tests").is_dir()
    attack = _read_json(ctx["P"])["specAttack"]
    _ok(_do(capsys, ctx, "rewind", "--reason", "spec-changed", "--phase-state", ctx["W"]))
    state = _read_json(ctx["W"])
    state.update(completedPhases=[0, 1], currentPhase=2)
    _write_json(ctx["W"], state)
    data = _read_json(ctx["P"])
    data["specAttack"] = attack
    _write_json(ctx["P"], data)
    _ok(_do(capsys, ctx, "phase1-done", "--phase-state", ctx["W"], "--worktree", ctx["wt"], "--spec", ctx["spec"]))
    # The owed recut is not lost on a resume: a plain prepare-gate refuses to re-add the
    # gate from the old base while no gate has passed (LESSON-719).
    rc, _, err = _do(capsys, ctx, "prepare-gate", "--phase-state", ctx["W"])
    assert rc == 2 and "run prepare-gate --recut" in err
    # A recut that refuses removes nothing: off the REQ branch, the old gate stands.
    _git(ctx["wt"], "checkout", "-q", "--detach")
    rc, _, err = _do(capsys, ctx, "prepare-gate", "--recut", "--phase-state", ctx["W"])
    assert rc == 2 and "is not on" in err
    assert (_gate_wt(ctx) / "tests").is_dir() and _record_of(ctx)["gate"]["round"] == 1
    _git(ctx["wt"], "checkout", "-q", FEAT)
    out = _ok(_do(capsys, ctx, "prepare-gate", "--recut", "--phase-state", ctx["W"]))
    assert "recut, round 2" in out
    gate = _record_of(ctx)["gate"]
    assert gate["base"] == new_head and gate["round"] == 2
    assert _git(_gate_wt(ctx), "rev-parse", "HEAD").strip() == new_head
    assert not (_gate_wt(ctx) / "tests").exists()
    origin = ctx["tmp"] / "origin.git"
    _git(ctx["tmp"], "init", "-q", "--bare", str(origin))
    _git(ctx["root"], "remote", "add", "origin", str(origin))
    _git(ctx["root"], "push", "-q", "origin", _branch("gate"))
    raw = ctx["P"].read_bytes()
    rc, _, err = _do(capsys, ctx, "prepare-gate", "--recut", "--phase-state", ctx["W"])
    assert rc == 2 and "a pushed gate is never recut" in err
    assert ctx["P"].read_bytes() == raw and _gate_wt(ctx).is_dir()


def test_prepare_teams_refuses_unbuilt_gate(capsys, ctx):
    """AC-22 / BR-10: no gate commit, no team; a built gate cuts every entry from it,
    and a rerun keeps what exists."""
    _to_gate(capsys, ctx)
    raw = ctx["P"].read_bytes()
    rc, out, _ = _do(capsys, ctx, "prepare-teams", "--phase-state", ctx["W"])
    assert rc == 1 and "no gate commit is recorded" in out
    assert ctx["P"].read_bytes() == raw
    assert not any(b.endswith(s) for b in _branches(ctx["root"]) for s in STANCES)
    assert not any(_team_wt(ctx, s).exists() for s in STANCES)
    commit = _build_gate(ctx)
    out = _ok(_do(capsys, ctx, "prepare-teams", "--phase-state", ctx["W"]))
    record = _record_of(ctx)
    assert record["stage"] == "teams" and list(record["entries"]) == list(STANCES)
    for stance in STANCES:
        entry = record["entries"][stance]
        assert entry["branch"] == _branch(stance) and entry["state"] == "building"
        assert entry["worktree"] == str(_team_wt(ctx, stance))
        assert entry["statePath"] == str(_team_wt(ctx, stance) / SPEC_DIR / "pipeline-state.json")
        assert _git(ctx["root"], "rev-parse", _branch(stance)).strip() == commit
        assert "created, seeded" in out
    team_state = Path(record["entries"]["ideal"]["statePath"])
    progressed = _read_json(team_state)
    progressed.update(currentPhase=3, completedPhases=[0, 1, 2])
    _write_json(team_state, progressed)
    _commit(_team_wt(ctx, "ideal"), {"pkg/ranker.py": "def rank(items):\n    return sorted(items)\n"}, "build")
    raw = ctx["P"].read_bytes()
    out = _ok(_do(capsys, ctx, "prepare-teams", "--phase-state", ctx["W"]))
    assert ctx["P"].read_bytes() == raw and "(kept)" in out
    assert _read_json(team_state)["currentPhase"] == 3, "a rerun never reseeds a team's state"


def test_seeded_state_has_exactly_seed_keys(capsys, ctx):
    """BR-12 / ADR-4: exactly SEED_KEYS; Phase 2 with 0 and 1 done; the team's own
    worktree as path and worktree; the entry branch; no PR keys and no innovate."""
    commit = _to_teams(capsys, ctx)
    record = _record_of(ctx)
    for stance in STANCES:
        entry = record["entries"][stance]
        seed = _read_json(entry["statePath"])
        assert list(seed) == list(I.SEED_KEYS)
        assert seed["currentPhase"] == 2 and seed["completedPhases"] == [0, 1] and seed["completed"] is False
        assert seed["branch"] == entry["branch"] and seed["req"] == REQ
        repo = seed["repos"]["repo"]
        assert repo == {"primary": True, "touched": True, "path": entry["worktree"], "worktree": entry["worktree"],
                        "branch": entry["branch"], "integrationBranch": "main", "merged": False}
        assert seed["mergeOrder"] == ["repo"] and seed["integrationBranch"] == "main"
        assert seed["phase4"] == {"currentTask": None, "completedTasks": [], "failedTasks": []}
        assert seed["lessons"] == {"step0": ["LESSON-001"]}
        assert seed["specAttack"]["stage"] == "done" and seed["validateAttempts"] == {"phase1": 2, "phase3": 0}
        assert seed["lane"] == {"initial": "full", "current": "full"}
        assert seed["phaseHistory"][:2] == _read_json(ctx["W"])["phaseHistory"]
        assert {k: seed["phaseHistory"][-1][k] for k in ("event", "run", "stance", "gateCommit")} == {
            "event": "innovate-seeded", "run": 1, "stance": stance, "gateCommit": commit}
        text = json.dumps(seed)
        for key in ("prNumber", "prUrl", "prCreatedAt", "innovate"):
            assert '"%s"' % key not in text
    # A REQ state without the optional keys seeds the always-written ones only.
    minimal = I.seed_state({"integrationBranch": "main", "repos": {"r": {"primary": True}}}, REQ, 1, "ideal",
                           _branch("ideal"), "/x", "a" * 40)
    assert set(minimal) == set(I.SEED_KEYS) - set(I.SEED_OPTIONAL)


def test_two_teams_write_only_their_state(capsys, ctx):
    """AC-23 / BR-12: each team's Phase-3 and Phase-4 writes, resolved the way
    /proceed resolves them, land in its own file; the REQ's two state files keep every
    key outside innovate."""
    p_before = _outside(ctx["P"])
    w_before = ctx["W"].read_bytes()
    _to_teams(capsys, ctx)
    record = _record_of(ctx)
    for stance, attempt in (("minimal", 2), ("ideal", 3)):
        seed = _read_json(record["entries"][stance]["statePath"])
        primary = next(r for r in seed["repos"].values() if r["primary"])
        resolved = os.path.join(primary["path"], SPEC_DIR, "pipeline-state.json")
        assert os.path.realpath(resolved) == os.path.realpath(record["entries"][stance]["statePath"])
        proc = subprocess.run([sys.executable, str(RUN_OUTCOME), "record-validate", "--state", resolved,
                               "--phase", "3", "--attempt", str(attempt)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr

        def lessons(data, stance=stance):
            data.setdefault("lessons", {}).setdefault("tasks", {})["TASK-%s" % stance] = ["LESSON-003"]

        RO._update(resolved, lessons)
    minimal = _read_json(record["entries"]["minimal"]["statePath"])
    ideal = _read_json(record["entries"]["ideal"]["statePath"])
    assert minimal["validateAttempts"]["phase3"] == 2 and ideal["validateAttempts"]["phase3"] == 3
    assert list(minimal["lessons"]["tasks"]) == ["TASK-minimal"] and list(ideal["lessons"]["tasks"]) == ["TASK-ideal"]
    assert _outside(ctx["P"]) == p_before
    assert ctx["W"].read_bytes() == w_before


# --- prompts --------------------------------------------------------------------

def test_team_prompt_names_only_its_own_team(capsys, ctx):
    _to_teams(capsys, ctx)
    record = _record_of(ctx)
    for stance in STANCES:
        prompt = _ok(_do(capsys, ctx, "team-prompt", "--stance", stance))
        entry = record["entries"][stance]
        assert "INNOVATE TEAM (mandatory): %s\n" % stance in prompt
        assert "WORKTREE PATH (mandatory): %s\n" % entry["worktree"] in prompt
        assert "BRANCH (mandatory): %s\n" % entry["branch"] in prompt
        assert "STATE FILE (mandatory): %s\n" % entry["statePath"] in prompt
        assert 'Team mode (REQ-741)' in prompt
        # The JUnit goes to the team worktree's own git directory, never a shared /tmp name.
        git_dir = _git(entry["worktree"], "rev-parse", "--absolute-git-dir").strip()
        assert os.path.join(git_dir, "innovate-junit.xml") in prompt and "adlc-innovate-" not in prompt
        # The agent file is named by its absolute path, on a line of its own, and exists.
        assert "AGENT FILE: %s\n" % I.TEAM_AGENT_FILE in prompt
        assert os.path.isabs(I.TEAM_AGENT_FILE) and os.path.isfile(I.TEAM_AGENT_FILE)
        assert "python3 -m pytest tests/acceptance -p no:cacheprovider --junitxml=" in prompt
        assert "{junit}" not in prompt and "- tests/acceptance/test_rank.py\n" in prompt
        directive = next(s["directive"] for s in record["stances"] if s["name"] == stance)
        assert directive in prompt
        for other in STANCES:
            if other == stance:
                continue
            other_entry = record["entries"][other]
            assert other_entry["worktree"] not in prompt and other_entry["branch"] not in prompt
            assert next(s["directive"] for s in record["stances"] if s["name"] == other) not in prompt
    assert _do(capsys, ctx, "team-prompt", "--stance", "fast")[0] == 2


def test_check_prompts_isolation(capsys, ctx):
    """AC-12 / BR-11: the real prompts pass; a crafted prompt holding another team's
    worktree or branch fails; a match counts only at a boundary, so ideal and ideal-x pass."""
    _to_teams(capsys, ctx)
    assert _ok(_do(capsys, ctx, "check-prompts")) == "prompts: 3 isolated\n"
    record = _record_of(ctx)
    real = _ok(_do(capsys, ctx, "team-prompt", "--stance", "minimal"))
    for leak in (record["entries"]["ideal"]["worktree"] + "/src", '"%s"' % record["entries"]["invert"]["branch"],
                 record["entries"]["ideal"]["branch"]):
        crafted = ctx["tmp"] / "crafted.txt"
        crafted.write_text(real + "\nSee also " + leak, encoding="utf-8")
        rc, out, _ = _do(capsys, ctx, "check-prompts", "--prompt", "minimal=%s" % crafted)
        assert rc == 1 and "team minimal's prompt names team" in out, leak
    teams = [{"stance": s, "worktree": "/r/.worktrees/REQ-900-r1-%s" % s, "branch": _branch(s),
              "prompt": "WORKTREE PATH (mandatory): /r/.worktrees/REQ-900-r1-%s\nBRANCH (mandatory): %s\n"
                        "STATE FILE (mandatory): /r/.worktrees/REQ-900-r1-%s/.adlc/specs/x/pipeline-state.json\n"
                        % (s, _branch(s), s)} for s in ("ideal", "ideal-x")]
    assert I.isolation_problems(teams) == []
    teams[1]["prompt"] += "compare with %s/\n" % _branch("ideal")
    assert I.isolation_problems(teams) == ["team ideal-x's prompt names team ideal's branch %s" % _branch("ideal")]
    for follow, named in (("", True), (" ", True), ("/", True), ("'", True), ("`", True), ("-x", False),
                          ("x", False), ("2", False)):
        assert I.names_at_boundary("at /r/wt%s" % follow, "/r/wt") is named, follow


# --- team outcomes --------------------------------------------------------------

def test_team_done_halt_is_build_failed(capsys, ctx):
    """AC-6 / BR-11: a halt eliminates that entry build-failed and changes no other;
    error, abandoned or no commit past the gate is no-output; built records head."""
    _to_teams(capsys, ctx)
    before = _record_of(ctx)["entries"]
    # A halt is build-failed whatever the branch holds: here a commit past the gate.
    _commit(_team_wt(ctx, "ideal"), {"pkg/ranker.py": "def rank(items):\n    return items\n"}, "half built")
    out = _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "halted", "--reason",
                  "validation failed 3 times at Phase 3"))
    assert out == "team ideal: eliminated (build-failed): validation failed 3 times at Phase 3\n"
    after = _record_of(ctx)["entries"]
    assert after["ideal"]["state"] == "eliminated" and after["ideal"]["eliminationReason"] == "build-failed"
    assert after["ideal"]["haltReason"] == "validation failed 3 times at Phase 3" and after["ideal"]["finishedAt"]
    assert {s: after[s] for s in ("minimal", "invert")} == {s: before[s] for s in ("minimal", "invert")}
    _commit(_team_wt(ctx, "minimal"), {"pkg/ranker.py": "def rank(items):\n    return sorted(items)\n"}, "build")
    head = _git(_team_wt(ctx, "minimal"), "rev-parse", "HEAD").strip()
    out = _ok(_do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "built"))
    entry = _record_of(ctx)["entries"]["minimal"]
    assert out == "team minimal: built at %s\n" % head
    assert entry["state"] == "building" and entry["head"] == head and entry["finishedAt"]
    assert "eliminationReason" not in entry
    # built with no commit past the gate is no-output, and the last team moves the stage on.
    out = _ok(_do(capsys, ctx, "team-done", "--stance", "invert", "--outcome", "built"))
    assert out == "team invert: eliminated (no-output)\n"
    assert _record_of(ctx)["stage"] == "mechanical"
    raw = ctx["P"].read_bytes()
    rc, _, err = _do(capsys, ctx, "team-done", "--stance", "invert", "--outcome", "halted", "--reason", "x")
    assert rc == 0 and "its outcome stands" in err and ctx["P"].read_bytes() == raw
    assert _do(capsys, ctx, "team-done", "--stance", "fast", "--outcome", "built")[0] == 2


def test_agent_text_arguments_read_from_files(capsys, ctx):
    """--question-file and --reason-file carry agent-written text past shell quoting."""
    _to_teams(capsys, ctx)
    reason = ctx["tmp"] / "reason.txt"
    reason.write_text("it's 'quoted' $(not run)\n", encoding="utf-8")
    out = _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "halted", "--reason-file", reason))
    assert out == "team ideal: eliminated (build-failed): it's 'quoted' $(not run)\n"
    assert _do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "built", "--reason-file", reason)[0] == 2
    question = ctx["tmp"] / "question.txt"
    question.write_text("1. Who ranks?\n2. What ties?\n", encoding="utf-8")
    _ok(_do(capsys, ctx, "halt", "--key", "unfinished-teams", "--question-file", question))
    assert _record_of(ctx)["halts"]["unfinished-teams"]["question"] == "1. Who ranks?\n2. What ties?"
    assert _main(capsys, "halt", "--state", ctx["P"], "--key", "pick", "--question", "x",
                 "--question-file", question)[0] == 2
    code, _, err = _main(capsys, "halt", "--state", ctx["P"], "--key", "pick",
                          "--question-file", ctx["tmp"] / "missing.txt")
    assert code == 2 and "--question-file" in err


def test_team_done_error_and_abandoned_are_no_output(capsys, ctx):
    _to_teams(capsys, ctx)
    for stance in ("minimal", "ideal"):
        _commit(_team_wt(ctx, stance), {"pkg/ranker.py": "def rank(items):\n    return items\n"}, "build")
    _ok(_do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "error"))
    _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "abandoned"))
    entries = _record_of(ctx)["entries"]
    assert entries["minimal"]["eliminationReason"] == entries["ideal"]["eliminationReason"] == "no-output"
    assert _do(capsys, ctx, "team-done", "--stance", "invert", "--outcome", "built", "--reason", "x")[0] == 2


def test_teams_todo_after_two_finished(capsys, ctx):
    """AC-13 / BR-23: after two of three teams finish, only the third is left to build."""
    _to_teams(capsys, ctx)
    assert _ok(_do(capsys, ctx, "teams-todo")) == "minimal\nideal\ninvert\n"
    _commit(_team_wt(ctx, "minimal"), {"pkg/ranker.py": "def rank(items):\n    return sorted(items)\n"}, "build")
    _ok(_do(capsys, ctx, "team-done", "--stance", "minimal", "--outcome", "built"))
    _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "halted", "--reason", "blocked"))
    assert _ok(_do(capsys, ctx, "teams-todo")) == "invert\n"
    _ok(_do(capsys, ctx, "team-done", "--stance", "invert", "--outcome", "error"))
    rc, out, err = _do(capsys, ctx, "teams-todo")
    assert (rc, out) == (0, "") and "every team has finished" in err


# --- status, branches, summary --------------------------------------------------

def test_status_line_lists_entries(capsys, ctx):
    """AC-18: the run, the stage, and each stance's state with its elimination reason."""
    _to_teams(capsys, ctx)
    _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "halted", "--reason", "blocked"))
    out = _ok(_do(capsys, ctx, "status"))
    assert out == ("REQ-900 r1 in-progress, stage teams\n  minimal: building\n"
                   "  ideal: eliminated (build-failed)\n  invert: building\n")
    _ok(_do(capsys, ctx, "halt", "--key", "unfinished-teams", "--question", "?"))
    assert _ok(_do(capsys, ctx, "status")).startswith("REQ-900 r1 in-progress, stage teams, pending unfinished-teams\n")
    data = _read_json(ctx["P"])
    data.pop("innovate")
    _write_json(ctx["P"], data)
    assert _ok(_do(capsys, ctx, "status")) == "REQ-900: no bake-off recorded\n"


def test_branches_lists_the_current_run(capsys, ctx):
    _to_teams(capsys, ctx)
    assert _ok(_do(capsys, ctx, "branches")).split() == [_branch("gate")] + [_branch(s) for s in STANCES]
    record = _record_of(ctx)
    record["entries"]["ideal"]["branch"] = "feat/REQ-900-x"
    _set_record(ctx, entries=record["entries"])
    rc, out, _ = _do(capsys, ctx, "branches")
    assert rc == 1 and "not an innovate branch name" in out


def test_summary_strings_only(capsys, ctx):
    """AC-20 / BR-21 / ADR-10: string leaves only, the keys in order, no status key and
    no run-outcome top-level or optional key name; None with no object."""
    assert I.summary({}) is None and I.summary({"req": REQ}) is None and I.summary("x") is None
    assert I.summary({"innovate": {"status": "bogus"}}) == dict.fromkeys(I.SUMMARY_KEYS, "-")
    _to_teams(capsys, ctx)
    _ok(_do(capsys, ctx, "team-done", "--stance", "ideal", "--outcome", "halted", "--reason", "blocked"))
    out = I.summary(_read_json(ctx["P"]))
    assert out == {"run": "r1", "stances": "minimal,ideal,invert",
                   "entries": "minimal:building;ideal:eliminated:build-failed;invert:building",
                   "recommendation": "-", "pick": "-", "match": "-", "outcome": "in-progress",
                   "sizing": "-", "proposedTeams": "-", "confirmedTeams": "3", "sizingAnswer": "-"}
    record = _record_of(ctx)
    record["entries"]["minimal"]["state"] = "winner"
    record["entries"]["invert"]["state"] = "runner-up"
    _set_record(ctx, entries=record["entries"], scorecard={"recommendation": "tie", "tie": ["minimal", "invert"]},
                pick={"stance": "minimal", "match": "no-recommendation", "at": OLD}, status="shipped")
    out = I.summary(_read_json(ctx["P"]))
    assert out["recommendation"] == "tie:minimal,invert" and out["pick"] == "minimal"
    assert out["match"] == "no-recommendation" and out["outcome"] == "shipped"
    _set_record(ctx, pick={"stance": None, "match": "matched", "at": OLD}, scorecard={"recommendation": "ideal"},
                status="stopped")
    out = I.summary(_read_json(ctx["P"]))
    assert out["pick"] == "none" and out["recommendation"] == "ideal" and out["outcome"] == "stopped"
    assert list(out) == list(I.SUMMARY_KEYS)
    assert all(isinstance(v, str) for v in out.values())
    assert "status" not in out
    assert not set(out) & (set(RO.KEYS) | set(RO.OPTIONAL_KEYS))
    encoded = RO.encode({"innovate": out})
    assert '"status":"' not in encoded and '"adversary":{' not in encoded and '"arbiter":{' not in encoded
