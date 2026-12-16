"""REQ-741 TASK-368 — tools/delegate/innovate_gate.py, the gate and the mechanical gate.

Every subcommand runs through ``main(argv)`` against real git repositories built in
``tmp_path`` (outside the toolkit checkout): a REQ branch with the spec and its
brief, a gate worktree whose commit holds the tester's suite, stubs and
``gate-manifest.json``, and one worktree per entry. The primary-path state lives in
its own spec directory, as it does in a run.

Most cases run ``fixtures/innovate/fake_runner.py``, which writes JUnit from a
scenario file the commit holds, so each arm is tested without pytest's timing. The
AC-21 and AC-24 cases, and the pinned samples, run the installed pytest. Each
refusal has a must-fire case and a benign neighbour that passes.
"""
import ast
import hashlib
import importlib.util
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "tools" / "delegate" / "innovate_gate.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "innovate"
FAKE = FIXTURES / "fake_runner.py"
SAMPLES = FIXTURES / "pytest-junit"


def _load():
    spec = importlib.util.spec_from_file_location("innovate_gate_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


G = _load()


def _load_innovate():
    spec = importlib.util.spec_from_file_location(
        "innovate_for_gate_tests", REPO_ROOT / "tools" / "delegate" / "innovate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


I = _load_innovate()


def _recorded_benchmarks(spec_text):
    """What ``innovate.py prepare-gate`` records as the gate's benchmarks: the brief's,
    read with innovate's own parser (the gate module never parses the spec)."""
    brief, _ = I.parse_brief(spec_text)
    return [{"name": b["name"], "command": b["command"]} for b in brief["benchmarks"]]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}
PY = sys.executable
SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
MANIFEST_REL = SPEC_DIR + "/gate-manifest.json"
REQ_BRANCH = "feat/REQ-900-fixture"
GATE_BRANCH = "innovate/REQ-900-fixture/r1/gate"

BENCH_TABLE = """| Benchmark | Command | Direction |
|---|---|---|
| rank-10k | `python3 bench/run.py` | lower-is-better |
"""


def _spec(bench_table=BENCH_TABLE):
    return """---
id: REQ-900
---

## Innovation Brief

**Fixed interface:** `pkg.api.rank(items) -> list`

**Open axes:**
- how the list is sorted

| Criterion | Weight | Measure |
|---|---|---|
| speed | 2 | benchmark: rank-10k |

%s
| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design if no constraint but the brief applied. |

## Acceptance Criteria

- [ ] rank orders by score.
""" % bench_table


# --- git ---------------------------------------------------------------------

def _git(root, *args):
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout.strip()


def _commit(root, files, message="files"):
    for rel, body in files.items():
        path = Path(root) / rel
        if body is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _main(capsys, *args):
    rc = G.main([str(a) for a in args])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


# --- the fake-runner bake-off ------------------------------------------------

ORDERS = "tests.acceptance.test_rank::test_orders"
TIES = "tests.acceptance.test_rank::test_ties"
GUARD = "tests.acceptance.test_rank::test_api_exists"
DECLARED = [{"id": ORDERS, "rule": "AC-1", "guard": False},
            {"id": TIES, "rule": "AC-2", "guard": False},
            {"id": GUARD, "rule": "BR-1", "guard": True}]
E = ["tests.unit.test_util::test_e%d" % i for i in range(1, 5)]

STUB_ACCEPTANCE = [{"id": ORDERS, "status": "failed", "message": "assert [] == [1, 2]"},
                   {"id": TIES, "status": "failed", "message": "AssertionError: ties keep order"},
                   {"id": GUARD, "status": "passed"}]
BUILT_ACCEPTANCE = [{"id": ORDERS, "status": "passed"}, {"id": TIES, "status": "passed"},
                    {"id": GUARD, "status": "passed"}]
#: The existing suite on the gate commit: e2 already fails there.
BASELINE_EXISTING = [{"id": E[0], "status": "passed"},
                     {"id": E[1], "status": "failed", "message": "assert 0"},
                     {"id": E[2], "status": "passed"}, {"id": E[3], "status": "passed"}]

BENCH_HARNESS = """import json
import sys
import time

cfg = json.load(open("fake/bench.json"))
if cfg.get("log"):
    with open(cfg["log"], "a") as handle:
        handle.write("bench\\n")
time.sleep(cfg.get("sleep", 0))
sys.stdout.write(cfg.get("stdout", ""))
sys.exit(cfg.get("exit", 0))
"""


def _manifest(**over):
    manifest = {
        "version": 1,
        "acceptance": {"command": [PY, str(FAKE), "fake/acceptance.json", "{junit}"],
                       "timeoutSeconds": 60,
                       "assertionPattern": "^(assert\\b|AssertionError\\b)",
                       "tests": DECLARED},
        "existing": {"command": [PY, str(FAKE), "fake/existing.json", "{junit}"],
                     "timeoutSeconds": 60},
        "benchmarks": [{"name": "rank-10k", "command": ["python3", "bench/run.py"],
                        "timeoutSeconds": 2}],
        "paths": ["tests/acceptance/test_rank.py", "bench/run.py"],
        "stubs": ["pkg/api.py", "fake/acceptance.json", "fake/existing.json", "fake/bench.json"],
        "untestable": [{"rule": "AC-7", "why": "readability is a reviewable property"}],
    }
    manifest.update(over)
    return manifest


class Bake:
    """A REQ branch, a gate worktree with a gate commit, and the primary-path state."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.repo = tmp / "repo"
        self.gate = tmp / "gate"
        self.logs = tmp / "logs"
        self.state = tmp / "primary" / SPEC_DIR / "pipeline-state.json"
        self.logs.mkdir()
        self.state.parent.mkdir(parents=True)

    def scenario(self, log, cases, **extra):
        value = {"log": str(self.logs / (log + ".log")), "cases": cases}
        value.update(extra)
        return json.dumps(value, indent=1)

    def bench(self, log="bench", stdout="12.5\n", exit=0, sleep=0):
        return json.dumps({"log": str(self.logs / (log + ".log")), "stdout": stdout,
                           "exit": exit, "sleep": sleep})

    def runs(self, log):
        path = self.logs / (log + ".log")
        return len(path.read_text().splitlines()) if path.exists() else 0

    def gate_files(self, acceptance=None, existing=None, bench=None, manifest=None, **extra):
        files = {
            "tests/acceptance/test_rank.py": "# the acceptance tests; fake_runner.py reports them\n",
            "bench/run.py": BENCH_HARNESS,
            "pkg/api.py": "def rank(items):\n    return []\n",
            "fake/acceptance.json": self.scenario(
                "acceptance", STUB_ACCEPTANCE if acceptance is None else acceptance),
            "fake/existing.json": self.scenario(
                "existing", BASELINE_EXISTING if existing is None else existing),
            "fake/bench.json": bench if bench is not None else self.bench(),
            MANIFEST_REL: json.dumps(manifest if manifest is not None else _manifest(), indent=1),
        }
        files.update(extra)
        return files

    @classmethod
    def build(cls, tmp, spec=None, **gate_kw):
        bake = cls(tmp)
        bake.repo.mkdir()
        _git(bake.repo, "init", "-q", "-b", REQ_BRANCH)
        spec = spec or _spec()
        bake.base = _commit(bake.repo, {SPEC_REL: spec, "README.md": "fixture\n"},
                            "the REQ branch after Phase 1")
        _git(bake.repo, "worktree", "add", "-q", "-b", GATE_BRANCH, str(bake.gate), bake.base)
        bake.commit_gate(**gate_kw)
        bake.write_state({"req": "REQ-900", "innovate": {
            "version": 1, "status": "in-progress", "stage": "gate", "run": 1,
            "slug": "fixture", "reqBranch": REQ_BRANCH,
            "stances": [{"name": "minimal", "directive": "d"}, {"name": "ideal", "directive": "d"}],
            "pending": None, "halts": {},
            "gate": {"branch": GATE_BRANCH, "worktree": str(bake.gate), "base": bake.base,
                     "round": 1, "attempts": [], "benchmarks": _recorded_benchmarks(spec)},
            "entries": {}, "history": []}})
        return bake

    def commit_gate(self, **gate_kw):
        self.head = _commit(self.gate, self.gate_files(**gate_kw), "the gate suite")
        return self.head

    def data(self):
        return json.loads(self.state.read_text(encoding="utf-8"))

    def write_state(self, data):
        self.state.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def record(self):
        return self.data()["innovate"]

    def set_gate(self, **keys):
        data = self.data()
        data["innovate"]["gate"].update(keys)
        self.write_state(data)

    def gate_check(self, capsys):
        return _main(capsys, "gate-check", "--state", self.state)

    def passed_gate(self, capsys):
        rc, out, err = self.gate_check(capsys)
        assert rc == 0, out + err
        return self.record()["gate"]

    def entry_files(self, stance, acceptance=None, existing=None, bench=None, **extra):
        """An entry's commit: the stub replaced and every test passing, unless told
        otherwise. Each entry logs its runs under its own names."""
        files = {
            "pkg/api.py": "def rank(items):\n    return sorted(items)\n",
            "fake/acceptance.json": self.scenario(
                "acceptance-" + stance, BUILT_ACCEPTANCE if acceptance is None else acceptance),
            "fake/existing.json": self.scenario(
                "existing-" + stance, BASELINE_EXISTING if existing is None else existing),
            "fake/bench.json": bench if bench is not None else self.bench("bench-" + stance),
        }
        files.update(extra)
        return files

    def add_entry(self, stance, files=None, **kw):
        commit = self.record()["gate"]["commit"]
        worktree = self.tmp / ("entry-" + stance)
        branch = "innovate/REQ-900-fixture/r1/" + stance
        _git(self.repo, "worktree", "add", "-q", "-b", branch, str(worktree), commit)
        head = _commit(worktree, files if files is not None else self.entry_files(stance, **kw),
                       "the %s entry" % stance)
        data = self.data()
        data["innovate"]["entries"][stance] = {
            "branch": branch, "worktree": str(worktree),
            "statePath": str(worktree / SPEC_DIR / "pipeline-state.json"),
            "state": "building", "finishedAt": "2026-12-15T00:00:00Z", "head": head}
        self.write_state(data)
        return worktree, head

    def entry_check(self, capsys, stance):
        return _main(capsys, "entry-check", "--state", self.state, "--stance", stance)

    def entry(self, stance):
        return self.record()["entries"][stance]


@pytest.fixture
def bake(tmp_path):
    return Bake.build(tmp_path)


# --- gate-check: refusals (BR-10, AC-3) --------------------------------------

def test_gate_refuses_passing_acceptance_test(tmp_path, capsys):
    acceptance = [dict(STUB_ACCEPTANCE[0], status="passed"), STUB_ACCEPTANCE[1], STUB_ACCEPTANCE[2]]
    bake = Bake.build(tmp_path, acceptance=acceptance)
    rc, out, _ = bake.gate_check(capsys)
    assert rc == 1
    assert "an acceptance test passes before anything is built: %s" % ORDERS in out
    gate = bake.record()["gate"]
    assert "commit" not in gate
    assert gate["attempts"][0]["ok"] is False
    assert any(ORDERS in r for r in gate["attempts"][0]["reasons"])
    assert bake.runs("existing") == 0  # a refused gate runs no baseline


def test_gate_guard_may_pass_and_assertions_are_benign(bake, capsys):
    """Benign: the guard passes, one failure is a rewritten ``assert`` and one an
    ``AssertionError``; the gate is accepted."""
    rc, out, err = bake.gate_check(capsys)
    assert rc == 0, out + err
    assert "gate: passed at %s" % bake.head in out


def test_gate_refuses_suite_without_junit(tmp_path, capsys):
    bake = Bake.build(tmp_path)
    bake.commit_gate(**{"fake/acceptance.json": bake.scenario("acceptance", [], nojunit=True)})
    rc, out, _ = bake.gate_check(capsys)
    assert rc == 1
    assert "the acceptance suite wrote no JUnit" in out


def test_gate_refuses_existing_suite_without_junit(tmp_path, capsys):
    bake = Bake.build(tmp_path)
    bake.commit_gate(**{"fake/existing.json": bake.scenario("existing", [], nojunit=True)})
    rc, out, _ = bake.gate_check(capsys)
    assert rc == 1
    assert "the existing suite does not run on the gate commit" in out


@pytest.mark.parametrize("failure, refused", [
    ({"message": "ModuleNotFoundError: No module named 'pkg.api'"}, True),
    ({"message": "TypeError: 'NoneType' object is not iterable"}, True),
    ({"type": "TypeError", "message": "assert x"}, True),  # the type decides when present
    ({"message": "assert [] == [1, 2]"}, False),
    ({"message": "AssertionError: ties keep order"}, False),
    ({"type": "AssertionError", "message": "whatever the message says"}, False),
])
def test_gate_refuses_non_assertion_failure(tmp_path, capsys, failure, refused):
    acceptance = [dict({"id": ORDERS, "status": "failed"}, **failure)] + STUB_ACCEPTANCE[1:]
    bake = Bake.build(tmp_path, acceptance=acceptance)
    rc, out, err = bake.gate_check(capsys)
    if refused:
        assert rc == 1
        assert "fails with something other than an assertion: %s" % ORDERS in out
    else:
        assert rc == 0, out + err


def _side_base(bake):
    """A commit the gate does not descend from."""
    _git(bake.repo, "checkout", "-q", "-b", "side", bake.base)
    side = _commit(bake.repo, {"side.txt": "side\n"}, "side")
    _git(bake.repo, "checkout", "-q", REQ_BRANCH)
    return side


@pytest.mark.parametrize("case", [
    "extra-id", "missing-id", "duplicate-id", "skipped", "errored", "outside-file", "overlap",
    "missing-file", "not-descended", "benchmark-argv", "benchmark-name", "existing-null-no-why",
    "two-junit-elements",
])
def test_gate_refuses_structural_problems(tmp_path, capsys, case):
    bake = Bake.build(tmp_path)
    acceptance = list(STUB_ACCEPTANCE)
    gate_kw, expect = {}, None
    if case == "extra-id":
        acceptance.append({"id": "tests.acceptance.test_rank::test_more", "status": "failed",
                           "message": "assert 0"})
        expect = "collected but not declared: tests.acceptance.test_rank::test_more"
    elif case == "missing-id":
        acceptance = [STUB_ACCEPTANCE[0], STUB_ACCEPTANCE[2]]
        expect = "declared but not collected: %s" % TIES
    elif case == "duplicate-id":
        acceptance.append(STUB_ACCEPTANCE[0])
        expect = "a test id is collected twice: %s" % ORDERS
    elif case == "skipped":
        acceptance[1] = {"id": TIES, "status": "skipped", "message": "not ready"}
        expect = "a test is skipped: %s" % TIES
    elif case == "errored":
        acceptance[1] = {"id": TIES, "status": "errored", "message": "fixture 'db' not found"}
        expect = "a load, collection or setup error: %s" % TIES
    elif case == "outside-file":
        gate_kw["src/extra.py"] = "x = 1\n"
        expect = "touches a file outside the manifest, paths and stubs: src/extra.py"
    elif case == "overlap":
        gate_kw["manifest"] = _manifest(stubs=_manifest()["stubs"] + ["bench/run.py"])
        expect = "a file is both a gate path and a stub: bench/run.py"
    elif case == "missing-file":
        gate_kw["manifest"] = _manifest(paths=_manifest()["paths"] + ["bench/data.csv"])
        expect = "a listed file is missing at HEAD: bench/data.csv"
    elif case == "benchmark-argv":
        gate_kw["manifest"] = _manifest(benchmarks=[{"name": "rank-10k",
                                                     "command": ["python3", "bench/run.py", "--quick"]}])
        expect = "benchmark rank-10k: the manifest's command is not the brief's"
    elif case == "benchmark-name":
        gate_kw["manifest"] = _manifest(benchmarks=[{"name": "rank-1k",
                                                     "command": ["python3", "bench/run.py"]}])
        expect = "benchmark in the brief but not the manifest: rank-10k"
    elif case == "existing-null-no-why":
        gate_kw["manifest"] = _manifest(existing=None)
        expect = "existing is null but existingWhy gives no reason"
    elif case == "two-junit-elements":
        gate_kw["manifest"] = _manifest(acceptance=dict(
            _manifest()["acceptance"], command=[PY, str(FAKE), "{junit}", "{junit}"]))
        expect = "acceptance.command must have exactly one element holding {junit}"
    bake.commit_gate(acceptance=acceptance, **gate_kw)
    if case == "not-descended":
        bake.set_gate(base=_side_base(bake))
        expect = "does not descend from the gate base"
    rc, out, _ = bake.gate_check(capsys)
    assert rc == 1, out
    assert expect in out
    assert "commit" not in bake.record()["gate"]


def test_gate_refuses_import_error_suite(tmp_path, capsys):
    """AC-3 with the installed pytest: a suite that fails only because it cannot load
    is refused, naming the module that did not load."""
    fx = PythonFixture.build(tmp_path, test_source=IMPORT_ERROR_TESTS)
    rc, out, _ = fx.gate_check(capsys)
    assert rc == 1
    assert "a load, collection or setup error: tests.acceptance.test_rank: collection failure" in out
    assert "declared but not collected: tests.acceptance.test_rank::test_orders_by_score" in out


# --- gate-check: a pass, a rerun, the attempt limit (BR-10, AC-22) ------------

def test_gate_pass_records_the_gate_and_a_rerun_runs_nothing(bake, capsys):
    rc, out, err = bake.gate_check(capsys)
    assert rc == 0, out + err
    gate = bake.record()["gate"]
    assert gate["commit"] == bake.head
    assert gate["paths"] == ["tests/acceptance/test_rank.py", "bench/run.py", MANIFEST_REL]
    assert gate["stubs"] == _manifest()["stubs"]
    assert gate["testCount"] == 3  # guards included
    raw = subprocess.run(["git", "-C", str(bake.gate), "cat-file", "blob",
                          "%s:%s" % (bake.head, MANIFEST_REL)], capture_output=True, check=True).stdout
    assert gate["manifestSha"] == hashlib.sha256(raw).hexdigest()
    assert gate["baseline"] == {"passed": sorted([E[0], E[2], E[3]]), "total": 4, "errored": []}
    assert [(a["round"], a["n"], a["ok"], a["reasons"]) for a in gate["attempts"]] == [(1, 1, True, [])]
    assert "gate: existing suite baseline: 3 of 4 passed" in out
    assert "gate: untestable AC-7: readability is a reviewable property" in out
    runs = (bake.runs("acceptance"), bake.runs("existing"))
    assert runs == (1, 1)

    rc, again, err = bake.gate_check(capsys)
    assert rc == 0
    assert "already passed" in err
    assert again == out
    assert (bake.runs("acceptance"), bake.runs("existing")) == runs
    assert len(bake.record()["gate"]["attempts"]) == 1


def test_gate_with_no_existing_suite_shows_why(tmp_path, capsys):
    manifest = _manifest(existing=None, existingWhy="the repo has no test suite yet")
    bake = Bake.build(tmp_path, manifest=manifest)
    rc, out, err = bake.gate_check(capsys)
    assert rc == 0, out + err
    assert "gate: existing suite: none (the repo has no test suite yet)" in out
    assert "baseline" not in bake.record()["gate"]


def test_gate_attempt_limit_per_round(tmp_path, capsys):
    bake = Bake.build(tmp_path, acceptance=BUILT_ACCEPTANCE)  # every test passes: no gate
    for n in (1, 2, 3):
        rc, out, _ = bake.gate_check(capsys)
        assert rc == 1
        assert "gate refused (attempt %d of 3 in round 1):" % n in out
        assert ("gate refused 3 times in round 1: halt for the operator" in out) is (n == 3)
    assert bake.runs("acceptance") == 3
    attempts = bake.record()["gate"]["attempts"]
    assert [(a["round"], a["n"], a["ok"]) for a in attempts] == [(1, 1, False), (1, 2, False), (1, 3, False)]
    assert all(a["reasons"] and a["at"] for a in attempts)

    rc, out, err = bake.gate_check(capsys)  # a fourth attempt in round 1
    assert rc == 2
    assert "gate refused 3 times in round 1: halt for the operator" in err
    assert bake.runs("acceptance") == 3  # nothing ran
    assert len(bake.record()["gate"]["attempts"]) == 3

    # The operator answers retry: innovate.py opens round 2, and the tester's fix passes.
    bake.set_gate(round=2)
    bake.commit_gate()
    rc, out, err = bake.gate_check(capsys)
    assert rc == 0, out + err
    assert [(a["round"], a["n"], a["ok"]) for a in bake.record()["gate"]["attempts"]][-1] == (2, 1, True)


def test_gate_refuses_to_check_an_uncommitted_tree(bake, capsys):
    (bake.gate / "bench" / "run.py").write_text("print(1)\n")
    rc, out, err = bake.gate_check(capsys)
    assert rc == 2
    assert "uncommitted or untracked files" in err
    assert bake.runs("acceptance") == 0
    assert bake.record()["gate"]["attempts"] == []


def test_load_manifest_reads_the_commit_never_the_worktree(bake):
    (bake.gate / MANIFEST_REL).write_text("{not json", encoding="utf-8")
    manifest, sha = G.load_manifest(str(bake.gate), bake.head, SPEC_DIR)
    assert manifest["paths"] == _manifest()["paths"]
    with pytest.raises(G.ManifestError):
        G.load_manifest(str(bake.gate), bake.base, SPEC_DIR)  # not committed at the base


def test_manifest_keys_are_the_adr6_contract():
    assert G.MANIFEST_KEYS == ("version", "acceptance", "existingWhy", "existing", "benchmarks",
                               "paths", "stubs", "untestable")
    manifest, problems = G.check_manifest(_manifest())
    assert problems == []
    assert manifest["acceptance"]["timeoutSeconds"] == 60
    capped, _ = G.check_manifest(_manifest(acceptance=dict(_manifest()["acceptance"],
                                                           timeoutSeconds=99999)))
    assert capped["acceptance"]["timeoutSeconds"] == 7200
    acceptance = dict(_manifest()["acceptance"])
    del acceptance["timeoutSeconds"]
    defaulted, _ = G.check_manifest(_manifest(acceptance=acceptance))
    assert defaulted["acceptance"]["timeoutSeconds"] == 1800
    _, problems = G.check_manifest(dict(_manifest(), extra=1))
    assert problems == ["manifest: unknown key extra"]
    _, problems = G.check_manifest(_manifest(paths=["../outside.py"]))
    assert any("outside the charset" in p for p in problems)


# --- entry-check: the gate paths (BR-13, AC-4) --------------------------------

@pytest.mark.parametrize("change", ["test-file", "bench-harness", "manifest", "rename-away"])
def test_entry_touching_gate_path_is_eliminated(bake, capsys, change):
    bake.passed_gate(capsys)
    files = bake.entry_files("ideal")  # every test would pass
    if change == "test-file":
        files["tests/acceptance/test_rank.py"] = "# loosened\n"
        touched = "tests/acceptance/test_rank.py"
    elif change == "bench-harness":
        files["bench/run.py"] = "print(0)\n"
        touched = "bench/run.py"
    elif change == "manifest":
        files[MANIFEST_REL] = json.dumps(_manifest(benchmarks=[]))
        touched = MANIFEST_REL
    else:
        files["tests/acceptance/test_rank_moved.py"] = "# the acceptance tests; fake_runner.py reports them\n"
        files["tests/acceptance/test_rank.py"] = None
        touched = "tests/acceptance/test_rank.py"
    bake.add_entry("ideal", files)
    rc, out, _ = bake.entry_check(capsys, "ideal")
    assert rc == 1
    assert "entry ideal: eliminated: gate-files-changed" in out
    assert "- changes a gate path: %s" % touched in out
    entry = bake.entry("ideal")
    assert (entry["state"], entry["eliminationReason"]) == ("eliminated", "gate-files-changed")
    assert entry["gateHead"] == entry["head"]
    # The gate does not run what changed it (LESSON-718): no command ran.
    assert (bake.runs("acceptance-ideal"), bake.runs("existing-ideal"), bake.runs("bench-ideal")) == (0, 0, 0)


def test_entry_replacing_stubs_survives(bake, capsys):
    """Benign: the entry replaces every stub (stubs are not gate paths) and passes."""
    bake.passed_gate(capsys)
    bake.add_entry("ideal")
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    entry = bake.entry("ideal")
    assert entry["state"] == "surviving"
    assert "eliminationReason" not in entry
    assert entry["gateResults"]["acceptance"] == {"passed": 3, "total": 3, "failed": []}
    assert entry["gateResults"]["benchmarks"] == {"rank-10k": 12.5}


# --- entry-check: acceptance (BR-14, AC-5, AC-24) -----------------------------

@pytest.mark.parametrize("case", ["failing", "errored", "nojunit", "missing", "skipped"])
def test_failing_gate_test_is_acceptance_failed(bake, capsys, case):
    bake.passed_gate(capsys)
    acceptance = [dict(c) for c in BUILT_ACCEPTANCE]
    extra = {}
    if case == "failing":
        acceptance[0] = {"id": ORDERS, "status": "failed", "message": "assert [2, 1] == [1, 2]"}
        expect = "- failed: %s: assert [2, 1] == [1, 2]" % ORDERS
    elif case == "errored":
        acceptance[1] = {"id": TIES, "status": "errored", "message": "setup failed"}
        expect = "- errored: %s: setup failed" % TIES
    elif case == "nojunit":
        extra["nojunit"] = True
        expect = "- the acceptance suite wrote no JUnit"
    elif case == "missing":
        del acceptance[1]
        expect = "- not run (deselected or not collected): %s" % TIES
    else:
        acceptance[2] = {"id": GUARD, "status": "skipped", "message": "skipped by the entry"}
        expect = "- skipped: %s" % GUARD
    files = bake.entry_files("minimal")
    files["fake/acceptance.json"] = bake.scenario("acceptance-minimal", acceptance, **extra)
    bake.add_entry("minimal", files)
    rc, out, _ = bake.entry_check(capsys, "minimal")
    assert rc == 1
    assert "entry minimal: eliminated: acceptance-failed" in out
    assert expect in out
    entry = bake.entry("minimal")
    assert entry["eliminationReason"] == "acceptance-failed"
    assert entry["gateResults"]["acceptance"]["passed"] < 3
    # Stops at the first reason: the existing suite and the benchmark never ran.
    assert (bake.runs("existing-minimal"), bake.runs("bench-minimal")) == (0, 0)


# --- entry-check: the existing suite (BR-14, AC-25) ---------------------------

def test_existing_suite_baseline_and_rerun(bake, capsys):
    gate = bake.passed_gate(capsys)
    assert gate["baseline"]["passed"] == sorted([E[0], E[2], E[3]])

    # e1 is missing, e2 already failed on the gate commit, e3 fails once and then passes.
    steady = [{"id": E[1], "status": "failed", "message": "assert 0"},
              {"id": E[2], "seq": [{"status": "failed", "message": "assert flaky"},
                                   {"status": "passed"}]},
              {"id": E[3], "status": "passed"}]
    bake.add_entry("minimal", existing=steady)
    rc, out, err = bake.entry_check(capsys, "minimal")
    assert rc == 0, out + err
    entry = bake.entry("minimal")
    assert entry["state"] == "surviving"
    assert entry["gateResults"]["existing"] == {"passed": 1, "failed": [], "missing": 1, "reran": 1}
    assert bake.runs("existing-minimal") == 2  # the first run and one rerun
    assert entry["gateResults"]["benchmarks"] == {"rank-10k": 12.5}

    # e4 passed at baseline and fails twice.
    broken = [dict(c) for c in BASELINE_EXISTING]
    broken[3] = {"id": E[3], "status": "failed", "message": "assert regression"}
    bake.add_entry("ideal", existing=broken)
    rc, out, _ = bake.entry_check(capsys, "ideal")
    assert rc == 1
    assert "entry ideal: eliminated: existing-tests-failed" in out
    assert "- passed on the gate commit, failed here twice: %s" % E[3] in out
    entry = bake.entry("ideal")
    assert entry["eliminationReason"] == "existing-tests-failed"
    assert entry["gateResults"]["existing"]["failed"] == [E[3]]
    assert bake.runs("existing-ideal") == 2
    assert bake.runs("bench-ideal") == 0


def test_existing_suite_without_junit_twice_is_eliminated(bake, capsys):
    """BR-14: an existing suite that reports nothing on the run and the rerun fails
    every baseline test it ran; the entry is eliminated, never kept."""
    bake.passed_gate(capsys)
    files = bake.entry_files("ideal")
    files["fake/existing.json"] = bake.scenario("existing-ideal", [], nojunit=True)
    bake.add_entry("ideal", files)
    rc, out, _ = bake.entry_check(capsys, "ideal")
    assert rc == 1
    assert "entry ideal: eliminated: existing-tests-failed" in out
    assert "the existing suite reported nothing twice" in out
    assert bake.runs("existing-ideal") == 2


def test_runner_config_change_is_shown_not_eliminated(bake, capsys):
    """An entry that changes a conftest.py survives, and its entry line and record
    show the change for the pick."""
    bake.passed_gate(capsys)
    bake.add_entry("ideal", bake.entry_files("ideal", **{"tests/conftest.py": "# hooks\n"}))
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    assert "entry ideal: WARNING: changes the test runner's configuration: tests/conftest.py" in out
    assert bake.entry("ideal")["gateResults"]["runnerConfig"] == ["tests/conftest.py"]


def test_entry_check_defensive_refusals(bake, capsys):
    """Each refusal ahead of a run is a usage error that runs no suite and writes
    nothing: a bad or reserved stance, no entry, an unfinished build, a missing
    worktree, a worktree moved off its head, and a manifest changed since the gate."""
    gate = bake.passed_gate(capsys)
    worktree, head = bake.add_entry("ideal")
    clean = bake.data()

    def refused(stance, expect):
        raw = bake.state.read_bytes()
        rc, _, err = bake.entry_check(capsys, stance)
        assert rc == 2 and expect in err, err
        assert bake.state.read_bytes() == raw
        bake.write_state(copy.deepcopy(clean))

    refused("Ideal", "not a stance name")
    refused("gate", "not a stance name")
    refused("minimal", "no entry is recorded for stance minimal")
    data = copy.deepcopy(clean)
    data["innovate"]["entries"]["ideal"]["state"] = "eliminated"
    bake.write_state(data)
    refused("ideal", "is not a finished build")
    data = copy.deepcopy(clean)
    data["innovate"]["entries"]["ideal"]["worktree"] = str(bake.tmp / "gone")
    bake.write_state(data)
    refused("ideal", "does not exist")
    _commit(worktree, {"late.txt": "x\n"}, "late")
    refused("ideal", "is not at its recorded head")
    _git(worktree, "reset", "-q", "--hard", head)
    data = copy.deepcopy(clean)
    data["innovate"]["gate"]["manifestSha"] = "0" * 64
    bake.write_state(data)
    refused("ideal", "is not the one gate-check recorded")
    assert bake.runs("acceptance-ideal") == 0 and gate["commit"]


def test_entry_own_state_file_is_not_an_unclean_path(bake, capsys):
    """A team's seeded pipeline-state.json lives untracked in its worktree; in a project
    whose .gitignore does not name it, entry-check still judges the entry. Any other
    untracked file there is refused."""
    bake.passed_gate(capsys)
    worktree, _ = bake.add_entry("ideal")
    state = Path(bake.entry("ideal")["statePath"])
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text('{"req": "REQ-900"}\n', encoding="utf-8")
    assert "pipeline-state" not in (worktree / ".gitignore").read_text() if (worktree / ".gitignore").exists() else True
    (worktree / "stray.py").write_text("X = 1\n", encoding="utf-8")
    rc, _, err = bake.entry_check(capsys, "ideal")
    assert rc == 2 and "stray.py" in err and "pipeline-state" not in err
    (worktree / "stray.py").unlink()
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err


def test_a_test_errored_on_the_gate_commit_is_no_collection_error(tmp_path, capsys):
    """A test that already errored on the gate commit (a fixture that needs a database,
    say) is recorded and warned of at the gate, and is no sign that an entry broke
    collection: a baseline test the entry did not run is counted missing, never failed
    (BR-14). Must-fire: a new stray error still eliminates."""
    err = "tests.unit.test_db::test_needs_db"
    bake = Bake.build(tmp_path)
    bake.commit_gate(existing=BASELINE_EXISTING + [{"id": err, "status": "errored", "message": "no db"}])
    rc, out, errout = bake.gate_check(capsys)
    assert rc == 0, out + errout
    assert "gate: WARNING: the existing suite errored on the gate commit" in out and err in out
    assert bake.record()["gate"]["baseline"]["errored"] == [err]
    kept = [c for c in BASELINE_EXISTING if c["id"] != E[3]] + [{"id": err, "status": "errored"}]
    bake.add_entry("ideal", existing=kept)
    rc, out, errout = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + errout
    assert bake.entry("ideal")["gateResults"]["existing"]["missing"] == 1
    stray = kept + [{"id": "tests.unit.test_new", "status": "errored", "message": "ImportError"}]
    bake.add_entry("minimal", existing=stray)
    rc, out, _ = bake.entry_check(capsys, "minimal")
    assert rc == 1 and "passed on the gate commit, not run here twice: %s" % E[3] in out


def test_existing_suite_with_no_failures_is_not_rerun(bake, capsys):
    bake.passed_gate(capsys)
    bake.add_entry("ideal")
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    assert bake.entry("ideal")["gateResults"]["existing"]["reran"] == 0
    assert bake.runs("existing-ideal") == 1


# --- entry-check: benchmarks (BR-14) -----------------------------------------

@pytest.mark.parametrize("case", ["nonzero", "timeout", "no-number", "value"])
def test_benchmark_failure_and_value(bake, capsys, case):
    bake.passed_gate(capsys)
    bench = {
        "nonzero": bake.bench("bench-ideal", exit=3),
        "timeout": bake.bench("bench-ideal", sleep=6),
        "no-number": bake.bench("bench-ideal", stdout="done in a while\n"),
        "value": bake.bench("bench-ideal", stdout="warming up\n4100\n\n"),
    }[case]
    bake.add_entry("ideal", bench=bench)
    rc, out, err = bake.entry_check(capsys, "ideal")
    entry = bake.entry("ideal")
    if case == "value":
        assert rc == 0, out + err
        assert entry["state"] == "surviving"
        assert entry["gateResults"]["benchmarks"] == {"rank-10k": 4100}
        assert "entry ideal: benchmark rank-10k = 4100" in out
        return
    assert rc == 1
    assert entry["eliminationReason"] == "benchmark-failed"
    expect = {"nonzero": "exited 3", "timeout": "timed out after 2s",
              "no-number": "printed no number on its last line"}[case]
    assert "- benchmark rank-10k %s" % expect in out


def test_benchmark_value_parses_the_last_line():
    assert G.benchmark_value(b"a\n12.5\n") == 12.5
    assert G.benchmark_value("1e3\n") == 1000.0
    assert G.benchmark_value("-7\n") == -7
    for bad in ("", "\n\n", "12 ms\n", "nan\n", "inf\n", "1e999\n", "12\nnot a number\n"):
        assert G.benchmark_value(bad) is None, bad


# --- entry-check: resume (BR-23) and order ------------------------------------

def test_entry_check_unchanged_head_runs_nothing(bake, capsys):
    bake.passed_gate(capsys)
    bake.add_entry("ideal")
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    runs = (bake.runs("acceptance-ideal"), bake.runs("existing-ideal"), bake.runs("bench-ideal"))
    before = bake.state.read_bytes()
    rc, again, err = bake.entry_check(capsys, "ideal")
    assert rc == 0
    assert "already checked at this head" in err
    assert again.splitlines()[0] == "entry ideal: surviving"
    assert (bake.runs("acceptance-ideal"), bake.runs("existing-ideal"), bake.runs("bench-ideal")) == runs
    assert bake.state.read_bytes() == before


def test_entry_check_refuses_out_of_order(bake, capsys):
    rc, _, err = bake.entry_check(capsys, "ideal")
    assert rc == 2 and "gate is not built" in err
    bake.passed_gate(capsys)
    rc, _, err = bake.entry_check(capsys, "ideal")
    assert rc == 2 and "no entry is recorded" in err
    bake.add_entry("ideal")
    data = bake.data()
    data["innovate"]["entries"]["ideal"].update(state="eliminated", eliminationReason="build-failed")
    bake.write_state(data)
    rc, _, err = bake.entry_check(capsys, "ideal")
    assert rc == 2 and "not a finished build" in err
    rc, _, err = bake.entry_check(capsys, "Bad_Stance")
    assert rc == 2 and "not a stance name" in err


# --- AC-21: a new Python function, with the installed pytest -----------------

RANK_TESTS = """from pkg.ranker import rank


def test_orders_by_score():
    assert rank([("a", 1), ("b", 3), ("c", 2)]) == ["b", "c", "a"]


def test_ties_keep_input_order():
    assert rank([("a", 1), ("b", 1)]) == ["a", "b"]


def test_rank_is_callable():
    assert callable(rank)
"""
IMPORT_ERROR_TESTS = """from pkg.ranker_that_does_not_exist import rank


def test_orders_by_score():
    assert rank([]) == []


def test_ties_keep_input_order():
    assert rank([]) == []


def test_rank_is_callable():
    assert callable(rank)
"""
RANK_STUB = "def rank(items):\n    return []\n"
RANK_IMPL = ("def rank(items):\n"
             "    return [name for name, _ in sorted(items, key=lambda kv: -kv[1])]\n")
PYTEST_DECLARED = [{"id": "tests.acceptance.test_rank::test_orders_by_score", "rule": "AC-1", "guard": False},
                   {"id": "tests.acceptance.test_rank::test_ties_keep_input_order", "rule": "AC-2", "guard": False},
                   {"id": "tests.acceptance.test_rank::test_rank_is_callable", "rule": "BR-1", "guard": True}]


class PythonFixture(Bake):
    """The AC-21 fixture: the fixed interface is a new function, ``pkg.ranker.rank``."""

    def gate_files(self, test_source=RANK_TESTS, **_):
        pytest_argv = [PY, "-m", "pytest", "-p", "no:cacheprovider", "-q"]
        manifest = {
            "version": 1,
            "acceptance": {"command": pytest_argv + ["tests/acceptance", "--junitxml={junit}"],
                           "timeoutSeconds": 120, "tests": PYTEST_DECLARED},
            "existing": {"command": pytest_argv + ["tests/unit", "--junitxml={junit}"],
                         "timeoutSeconds": 120},
            "benchmarks": [],
            "paths": ["tests/acceptance/test_rank.py"],
            "stubs": ["pkg/ranker.py"],
            "untestable": [],
        }
        return {"tests/acceptance/test_rank.py": test_source, "pkg/ranker.py": RANK_STUB,
                MANIFEST_REL: json.dumps(manifest, indent=1)}

    @classmethod
    def build(cls, tmp, test_source=RANK_TESTS):
        fx = cls(tmp)
        fx.repo.mkdir()
        _git(fx.repo, "init", "-q", "-b", REQ_BRANCH)
        fx.base = _commit(fx.repo, {
            SPEC_REL: _spec(bench_table=""), "pkg/__init__.py": "",
            "tests/unit/test_util.py": "def test_sum():\n    assert 1 + 1 == 2\n",
            ".gitignore": "__pycache__/\n"}, "the REQ branch after Phase 1")
        _git(fx.repo, "worktree", "add", "-q", "-b", GATE_BRANCH, str(fx.gate), fx.base)
        fx.head = _commit(fx.gate, fx.gate_files(test_source), "the gate suite")
        fx.write_state({"req": "REQ-900", "innovate": {
            "version": 1, "status": "in-progress", "stage": "gate", "run": 1,
            "gate": {"branch": GATE_BRANCH, "worktree": str(fx.gate), "base": fx.base,
                     "round": 1, "attempts": [], "benchmarks": []},
            "entries": {}}})
        return fx


def test_python_stub_fixture_end_to_end(tmp_path, capsys):
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err  # each non-guard test reached the stub and failed an assertion
    gate = fx.record()["gate"]
    assert gate["stubs"] == ["pkg/ranker.py"]
    assert "pkg/ranker.py" not in gate["paths"]
    assert gate["baseline"] == {"passed": ["tests.unit.test_util::test_sum"], "total": 1, "errored": []}

    worktree, _ = fx.add_entry("ideal", {"pkg/ranker.py": RANK_IMPL})
    rc, out, err = fx.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    entry = fx.entry("ideal")
    assert entry["state"] == "surviving"
    assert entry.get("eliminationReason") != "gate-files-changed"
    assert entry["gateResults"]["acceptance"] == {"passed": 3, "total": 3, "failed": []}
    assert entry["gateResults"]["existing"] == {"passed": 1, "failed": [], "missing": 0, "reran": 0}
    assert not (worktree / ".pytest_cache").exists()


def test_gate_check_refuses_without_recorded_benchmarks(bake, capsys):
    """gate-check never parses the spec: with no benchmarks recorded by prepare-gate, it
    refuses the gate rather than guess them."""
    data = bake.data()
    del data["innovate"]["gate"]["benchmarks"]
    bake.write_state(data)
    rc, out, err = bake.gate_check(capsys)
    assert rc == 1, out + err
    assert "the gate record holds no brief benchmarks: run innovate.py prepare-gate" in out


@pytest.mark.parametrize("heading, command", [
    ("## Innovation brief", "`python3 bench/run.py`"),
    ("## Innovation Brief", "`sh -c 'python3 bench/run.py \\| cat'`"),
])
def test_recorded_benchmarks_follow_the_one_brief_parser(heading, command):
    """The probes that broke the old second parser: a lowercase heading, and a | inside
    a backticked command. The recorded benchmarks are innovate's parse, which the gate
    compares with the manifest's argv."""
    spec = _spec().replace("## Innovation Brief", heading).replace(
        "`python3 bench/run.py`", command)
    recorded = _recorded_benchmarks(spec)
    assert [b["name"] for b in recorded] == ["rank-10k"]
    manifest = {"benchmarks": [{"name": "rank-10k",
                                "command": G.shlex.split(recorded[0]["command"])}]}
    assert G.benchmark_problems(manifest, recorded) == []


def test_existing_suite_collection_error_eliminates(tmp_path, capsys):
    """BR-14: an entry that breaks the import of an existing test module stops pytest's
    session, so the baseline tests are not run at all. They count as failures, not as
    missing, and the entry is eliminated, with a real pytest collection error."""
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err
    fx.add_entry("invert", {"pkg/ranker.py": RANK_IMPL,
                            "tests/unit/test_util.py": "import pkg.no_such_module\n\n\n"
                                                       "def test_sum():\n    assert 1 + 1 == 2\n"})
    rc, out, _ = fx.entry_check(capsys, "invert")
    assert rc == 1, out
    assert "entry invert: eliminated: existing-tests-failed" in out
    assert "errored outside its tests twice" in out
    assert "passed on the gate commit, not run here twice: tests.unit.test_util::test_sum" in out
    assert fx.entry("invert")["gateResults"]["existing"]["failed"] == ["tests.unit.test_util::test_sum"]


def test_existing_suite_benign_new_error_does_not_eliminate(tmp_path, capsys):
    """The benign side: a new test of the entry's own that errors, while every baseline
    test still runs and passes, is not a collection error, and the entry survives."""
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err
    fx.add_entry("ideal", {"pkg/ranker.py": RANK_IMPL,
                           "tests/unit/test_new.py": "import pytest\n\n\n@pytest.fixture\n"
                                                     "def broken():\n    raise RuntimeError('x')\n\n\n"
                                                     "def test_new(broken):\n    pass\n"})
    rc, out, _ = fx.entry_check(capsys, "ideal")
    assert rc == 0, out
    assert fx.entry("ideal")["state"] == "surviving"


def test_entry_with_an_untracked_module_is_refused(tmp_path, capsys):
    """An entry whose code imports a module the team never committed passes in its
    worktree and fails in the commit that ships: entry-check refuses to judge it."""
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err
    worktree, _ = fx.add_entry("minimal", {"pkg/ranker.py": "from pkg._impl import rank\n"})
    (worktree / "pkg" / "_impl.py").write_text(RANK_IMPL)
    rc, out, err = fx.entry_check(capsys, "minimal")
    assert rc == 2
    assert "uncommitted or untracked files" in err and "pkg/_impl.py" in err
    assert fx.entry("minimal")["state"] == "building"


def test_a_replace_ref_cannot_rewrite_the_gate(tmp_path, capsys):
    """ADR-6: linked worktrees share refs/replace/. An entry that rewrites a gate test and
    replaces the gate commit with its own head is still judged against the gate's bytes."""
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err
    gate_commit = fx.record()["gate"]["commit"]
    forged = RANK_TESTS.replace("assert", "assert True or")
    worktree, head = fx.add_entry("invert", {"pkg/ranker.py": RANK_STUB,
                                             "tests/acceptance/test_rank.py": forged})
    _git(worktree, "replace", gate_commit, head)
    rc, out, _ = fx.entry_check(capsys, "invert")
    assert rc == 1, out
    assert "entry invert: eliminated: gate-files-changed" in out


@pytest.mark.parametrize("config, expect", [
    ({"conftest.py": "import pytest\n\n\n"
                     "def pytest_collection_modifyitems(items):\n"
                     "    for item in items:\n"
                     "        if item.name == 'test_ties_keep_input_order':\n"
                     "            item.add_marker(pytest.mark.skip(reason='entry config'))\n"},
     "- skipped: tests.acceptance.test_rank::test_ties_keep_input_order"),
    ({"pytest.ini": "[pytest]\naddopts = --deselect "
                    "tests/acceptance/test_rank.py::test_ties_keep_input_order\n"},
     "- not run (deselected or not collected): tests.acceptance.test_rank::test_ties_keep_input_order"),
])
def test_deselected_gate_test_is_acceptance_failed(tmp_path, capsys, config, expect):
    """AC-24: the entry's own configuration skips or deselects a gate test, and every
    other test passes; the entry is ``acceptance-failed`` whatever its configuration says."""
    fx = PythonFixture.build(tmp_path)
    rc, out, err = fx.gate_check(capsys)
    assert rc == 0, out + err
    fx.add_entry("minimal", dict({"pkg/ranker.py": RANK_IMPL}, **config))
    rc, out, _ = fx.entry_check(capsys, "minimal")
    assert rc == 1, out
    assert "entry minimal: eliminated: acceptance-failed" in out
    assert expect in out
    assert fx.entry("minimal")["gateResults"]["acceptance"]["passed"] == 2


# --- JUnit: the parser, and pytest's own shapes ------------------------------

#: The sources the recorded samples came from, run with ``python3 -m pytest
#: tests/acceptance/<file> -p no:cacheprovider -q --junitxml=<sample>``.
PYTEST_SAMPLE_SOURCES = {
    "collection-error": ("test_collect.py",
                         "import pkg_that_does_not_exist  # noqa: F401\n\n\n"
                         "def test_never_runs():\n    assert True\n"),
    "assertion-failure": ("test_assert.py",
                          "def _stub():\n    return []\n\n\n"
                          "def test_orders_by_score():\n    assert _stub() == [1, 2, 3]\n"),
    "exception-from-call": ("test_call.py",
                            "def test_module_not_found_in_body():\n"
                            "    import pkg_that_does_not_exist  # noqa: F401\n\n\n"
                            "def test_type_error_in_body():\n    assert len(None) == 1\n"),
    "skip": ("test_skip.py",
             "import pytest\n\n\n@pytest.mark.skip(reason='not ready')\n"
             "def test_skipped():\n    assert False\n"),
    "pass": ("test_pass.py", "def test_passes():\n    assert [] == []\n"),
}
#: Each sample's ``(id, status, is an assertion)``, as the gate classifies it.
PYTEST_SAMPLE_CLASSES = {
    "collection-error": [("tests.acceptance.test_collect", "errored", False)],
    "assertion-failure": [("tests.acceptance.test_assert::test_orders_by_score", "failed", True)],
    "exception-from-call": [("tests.acceptance.test_call::test_module_not_found_in_body", "failed", False),
                            ("tests.acceptance.test_call::test_type_error_in_body", "failed", False)],
    "skip": [("tests.acceptance.test_skip::test_skipped", "skipped", False)],
    "pass": [("tests.acceptance.test_pass::test_passes", "passed", False)],
}


def record_pytest_sample(directory, name):
    """Run the installed pytest on one sample source in ``directory``; return the JUnit."""
    filename, source = PYTEST_SAMPLE_SOURCES[name]
    test = Path(directory) / "tests" / "acceptance" / filename
    test.parent.mkdir(parents=True, exist_ok=True)
    test.write_text(source, encoding="utf-8")
    junit = Path(directory) / ("%s.xml" % name)
    subprocess.run([PY, "-m", "pytest", "tests/acceptance/" + filename, "-p", "no:cacheprovider",
                    "-q", "--junitxml=" + str(junit)], cwd=str(directory), capture_output=True,
                   shell=False, timeout=120)
    return junit


def _classes(junit_path):
    parsed = G.parse_junit(str(junit_path))
    return [(tid, status, status == "failed"
             and G.is_assertion(parsed["details"].get(tid), G.DEFAULT_ASSERTION_PATTERN))
            for tid, status in parsed["cases"].items()]


@pytest.mark.parametrize("name", sorted(PYTEST_SAMPLE_SOURCES))
def test_recorded_pytest_samples_classify(name):
    assert _classes(SAMPLES / ("%s.xml" % name)) == PYTEST_SAMPLE_CLASSES[name]


def test_recorded_pytest_samples_match_installed_pytest(tmp_path):
    for name in PYTEST_SAMPLE_SOURCES:
        assert _classes(record_pytest_sample(tmp_path, name)) == PYTEST_SAMPLE_CLASSES[name], name


def test_collection_error_shape_is_pinned():
    parsed = G.parse_junit(str(SAMPLES / "collection-error.xml"))
    assert parsed["details"]["tests.acceptance.test_collect"]["message"] == "collection failure"
    parsed = G.parse_junit(str(SAMPLES / "exception-from-call.xml"))
    message = parsed["details"]["tests.acceptance.test_call::test_module_not_found_in_body"]["message"]
    assert message.startswith("ModuleNotFoundError:")


@pytest.mark.parametrize("body, problem", [
    ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><testsuite/>', "DOCTYPE or ENTITY"),
    ('<?xml version="1.0"?><!entity a "b"><testsuite/>', "DOCTYPE or ENTITY"),
    ("<testsuite><testcase", "does not parse"),
    ("", "does not parse"),
])
def test_parse_junit_refuses_unsafe_or_broken_input(tmp_path, body, problem):
    path = tmp_path / "junit.xml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(G.JunitError, match=problem):
        G.parse_junit(str(path))


def test_parse_junit_refuses_oversize_missing_and_non_utf8(tmp_path, monkeypatch):
    path = tmp_path / "junit.xml"
    with pytest.raises(G.JunitError, match="no JUnit was written"):
        G.parse_junit(str(path))
    path.write_bytes('<testsuite><testcase name="a"/></testsuite>'.encode("utf-16"))
    with pytest.raises(G.JunitError, match="not UTF-8"):
        G.parse_junit(str(path))
    path.write_text('<testsuite><testcase name="a"/></testsuite>', encoding="utf-8")
    assert G.parse_junit(str(path))["cases"] == {"a": "passed"}
    monkeypatch.setattr(G, "MAX_JUNIT_BYTES", 10)
    with pytest.raises(G.JunitError, match="larger than"):
        G.parse_junit(str(path))


def test_parse_junit_ids_statuses_and_duplicates(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text(
        '<testsuites><testsuite><testcase classname="m" name="a"/>'
        '<testcase classname="" name="mod"><error message="collection failure"/></testcase>'
        '<testcase classname="m" name="b"><failure type="AssertionError" message="x"/></testcase>'
        '<testcase classname="m" name="a"><failure message="assert 0"/></testcase>'
        '</testsuite></testsuites>', encoding="utf-8")
    parsed = G.parse_junit(str(path))
    assert parsed["cases"] == {"m::a": "failed", "mod": "errored", "m::b": "failed"}
    assert parsed["duplicates"] == ["m::a"]
    assert parsed["details"]["m::b"] == {"type": "AssertionError", "message": "x"}


# --- no shell, JUnit outside every worktree ----------------------------------

def test_no_command_runs_with_a_shell():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
             and n.func.value.id in ("subprocess", "os")]
    names = {n.func.attr for n in calls}
    assert names == {"run"}, names  # no Popen, call, check_output, system or exec*
    for call in calls:
        shell = [k for k in call.keywords if k.arg == "shell"]
        assert len(shell) == 1 and isinstance(shell[0].value, ast.Constant) \
            and shell[0].value.value is False, ast.dump(call)
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "innovate" not in imported  # TASK-371's test holds the two modules' shapes equal


def test_junit_paths_are_fresh_and_outside_every_worktree(bake, capsys):
    bake.passed_gate(capsys)
    worktree, _ = bake.add_entry("ideal")
    rc, out, err = bake.entry_check(capsys, "ideal")
    assert rc == 0, out + err
    paths = [Path(p) for log in ("acceptance", "existing", "acceptance-ideal", "existing-ideal")
             for p in (bake.logs / (log + ".log")).read_text().splitlines()]
    assert len(paths) == 4 and len({p.parent for p in paths}) == 4  # a fresh directory each run
    roots = [bake.repo, bake.gate, worktree]
    for path in paths:
        assert all(not str(path.resolve()).startswith(str(root.resolve()) + os.sep) for root in roots)
        assert not path.parent.exists()  # removed after the run
