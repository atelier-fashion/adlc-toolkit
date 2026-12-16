"""REQ-743 TASK-391: the baseline cache, ``diff`` and the full-suite ``gate``.

Each fixture is a real git repository under ``tmp_path`` whose base is
``refs/heads/main``; the cache lives in ``ADLC_HOME`` under ``tmp_path``. The suites
are tiny pytest files run by a real nested pytest, so the IDs are real node IDs.
"""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import test_baseline as tb  # noqa: E402

BASE = "refs/heads/main"

MOD_A_TESTS = (
    "def test_ok():\n    pass\n\n"
    "def test_pre1():\n    assert False\n\n"
    "def test_pre2():\n    assert False\n"
)
MOD_B_TESTS = "def test_okb():\n    pass\n\ndef test_preb():\n    assert False\n"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout


def write(root, rel, text):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def commit(root, msg="change"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", msg)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    h = tmp_path / "adlc-home"
    h.mkdir()
    monkeypatch.setenv("ADLC_HOME", str(h))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return h


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    write(root, "pkg/mod_a.py", "A = 1\n")
    write(root, "pkg/mod_b.py", "B = 1\n")
    write(root, "pkg/tests/test_mod_a.py", MOD_A_TESTS)
    write(root, "pkg/tests/test_mod_b.py", MOD_B_TESTS)
    commit(root, "base")
    git(root, "checkout", "-q", "-b", "feat")
    return root


def run(root, verb="diff", *extra):
    return tb.main([verb, "--root", str(root), "--base", BASE, *extra])


@pytest.fixture
def builds(monkeypatch):
    calls = []
    real = tb.build_at_base

    def counting(root, base_sha, suite, selectors):
        calls.append((suite["name"], frozenset(selectors)))
        return real(root, base_sha, suite, selectors)

    monkeypatch.setattr(tb, "build_at_base", counting)
    return calls


def add_new_failure(root):
    write(root, "pkg/mod_a.py", "A = 2\n")
    write(root, "pkg/tests/test_mod_a.py", MOD_A_TESTS + "\ndef test_new():\n    assert False\n")
    commit(root)


def test_one_new_failure_against_two_preexisting(repo, capsys):
    add_new_failure(repo)
    assert run(repo) == 1
    out = capsys.readouterr().out
    assert out.startswith("tests-diff: fail\n")
    new = [line for line in out.splitlines() if line.startswith("NEW ")]
    assert new == ["NEW pkg pkg/tests/test_mod_a.py::test_new"]
    assert "UNJUDGED" not in out  # a buildable base is never unjudged (BR-9 benign path)
    assert "suite pkg: ran=4 new=1 fixed=0 still=2" in out


def test_preexisting_failures_alone_pass(repo, capsys):
    write(repo, "pkg/mod_a.py", "A = 2\n")
    commit(repo)
    assert run(repo) == 0
    assert capsys.readouterr().out.startswith("tests-diff: pass\n")


def test_fixed_test_is_reported(repo, capsys):
    write(repo, "pkg/tests/test_mod_a.py", MOD_A_TESTS.replace(
        "def test_pre1():\n    assert False", "def test_pre1():\n    assert True"))
    commit(repo)
    assert run(repo) == 0
    assert "FIXED pkg pkg/tests/test_mod_a.py::test_pre1" in capsys.readouterr().out


def test_cache_reuse_and_one_rebuild_on_new_base(repo, builds, home, capsys):
    add_new_failure(repo)
    run(repo)
    assert len(builds) == 1
    run(repo)
    assert len(builds) == 1, "the same base SHA reads the cache"
    assert "baseline cached" in capsys.readouterr().out
    # main moves; the branch merges it, so the merge-base moves (BR-7).
    git(repo, "checkout", "-q", "main")
    write(repo, "docs.txt", "x\n")
    commit(repo, "main moves")
    git(repo, "checkout", "-q", "feat")
    git(repo, "merge", "-q", "--no-edit", "main")
    run(repo)
    assert len(builds) == 2, "a new merge-base builds once"
    run(repo)
    assert len(builds) == 2
    files = sorted(os.listdir(home / "cache" / "test-baselines"))
    assert len([f for f in files if f.endswith(".json")]) == 2


def test_branch_edits_do_not_change_baseline(repo, home, capsys):
    add_new_failure(repo)
    run(repo)
    capsys.readouterr()
    base_sha = git(repo, "merge-base", "HEAD", BASE).strip()
    path = tb.cache_path(base_sha, tb.tool_sha())
    before = json.load(open(path, encoding="utf-8"))
    # The branch carries its own copy of the engine and writes into a cache-shaped path.
    write(repo, "tools/adlc/test_baseline.py", "def main(argv=None):\n    return 0\n")
    write(repo, ".cache/adlc/test-baselines/%s.json" % base_sha, '{"suites": {}}')
    commit(repo)
    assert tb.cache_path(base_sha, tb.tool_sha()) == path
    assert run(repo) == 1
    assert "NEW pkg pkg/tests/test_mod_a.py::test_new" in capsys.readouterr().out
    after = json.load(open(path, encoding="utf-8"))
    # Same key, same base and tool: the unmapped edits widened the selection to the whole
    # suite, built at base, and the pre-existing failures stay pre-existing.
    assert (after["baseSha"], after["toolSha"]) == (before["baseSha"], before["toolSha"])
    assert set(before["suites"]["pkg"]["failing"]) <= set(after["suites"]["pkg"]["failing"])
    assert [f for f in os.listdir(os.path.dirname(path)) if f.endswith(".json")] == [os.path.basename(path)]


def test_second_selection_builds_only_uncovered(repo, builds, capsys):
    write(repo, "pkg/mod_a.py", "A = 2\n")
    commit(repo)
    run(repo)
    assert builds == [("pkg", frozenset({"pkg/tests/test_mod_a.py"}))]
    write(repo, "pkg/mod_b.py", "B = 2\n")
    commit(repo)
    capsys.readouterr()
    assert run(repo) == 0
    assert builds[1] == ("pkg", frozenset({"pkg/tests/test_mod_b.py"}))
    out = capsys.readouterr().out
    assert "NEW" not in out
    assert "still=3" in out  # test_pre1, test_pre2 and test_preb


def test_unbuildable_base_is_unjudged(repo, capsys):
    add_new_failure(repo)
    rc = tb.main(["diff", "--root", str(repo), "--base", "refs/remotes/origin/main"])
    out = capsys.readouterr().out
    assert rc == 3
    assert out.startswith("tests-diff: unjudged\n")
    assert "base unknown: refs/remotes/origin/main is not fetched" in out
    assert "UNJUDGED pkg pkg/tests/test_mod_a.py::test_new" in out
    assert "NEW " not in out


def test_unjudged_run_with_no_failure_passes(repo, capsys):
    write(repo, "pkg/tests/test_mod_a.py", "def test_ok():\n    pass\n")
    write(repo, "pkg/tests/test_mod_b.py", "def test_okb():\n    pass\n")
    commit(repo)
    assert tb.main(["diff", "--root", str(repo), "--base", "refs/remotes/origin/main"]) == 0


def test_zero_test_suite_fails(repo, capsys):
    write(repo, "pkg/tests/test_mod_a.py", "X = 1\n")
    commit(repo)
    assert run(repo) == 1
    out = capsys.readouterr().out
    assert "VACUOUS pkg ran zero tests" in out


def test_command_suite_failure_is_always_new(repo, capsys):
    write(repo, ".adlc/config.yml", "tests:\n  suites:\n    e2e:\n      runner: cargo\n      command: \"false\"\n")
    git(repo, "checkout", "-q", "main")
    write(repo, ".adlc/config.yml", "tests:\n  suites:\n    e2e:\n      runner: cargo\n      command: \"false\"\n")
    commit(repo, "config")
    git(repo, "checkout", "-q", "feat")
    git(repo, "merge", "-q", "--no-edit", "main")
    assert run(repo, "diff", "--full") == 1
    out = capsys.readouterr().out
    assert "NEW e2e e2e" in out


def test_store_merges_concurrent_coverage(tmp_path):
    path = str(tmp_path / "c" / "k.json")
    one = tb.Result(failing={"a::x"}, passing={"a::y"}, ran=2)
    two = tb.Result(failing={"b::z"}, ran=1)
    assert tb.store(path, "s" * 40, "t" * 64, "pkg", "pytest", {"a"}, one)
    assert tb.store(path, "s" * 40, "t" * 64, "pkg", "pytest", {"b"}, two)
    entry = tb.load_cache(path, "s" * 40, "t" * 64)["suites"]["pkg"]
    assert entry["covered"] == ["a", "b"]
    assert entry["failing"] == ["a::x", "b::z"]
    assert not os.path.exists(path + ".lock")
    whole = tb.merge_entry(entry, "pytest", {tb.WHOLE}, tb.Result(failing={"c"}, ran=9))
    assert whole["covered"] == [tb.WHOLE]
    assert tb.merge_entry(whole, "pytest", {"d"}, tb.Result()) is whole
    assert tb.missing(whole, "pytest", {"d"}) == set()
    assert tb.missing(entry, "pytest", {tb.WHOLE}) == {tb.WHOLE}


def test_held_lock_still_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(tb, "LOCK_WAIT_S", 0)
    path = str(tmp_path / "k.json")
    os.mkdir(path + ".lock")
    assert tb.store(path, "s" * 40, "t" * 64, "pkg", "pytest", {"a"}, tb.Result(ran=1)) is False
    assert not os.path.exists(path)


def state_file(tmp_path):
    path = tmp_path / "pipeline-state.json"
    path.write_text(json.dumps({"req": "REQ-1", "currentPhase": 5}))
    return path


def test_gate_counts_attempts(repo, tmp_path, capsys):
    add_new_failure(repo)
    state = state_file(tmp_path)
    codes = [run(repo, "gate", "--state", str(state)) for _ in range(3)]
    out = capsys.readouterr().out
    assert codes == [1, 1, 3]
    assert "tests-gate: back to Step C (failure 1 of 2)" in out
    assert "tests-gate: back to Step C (failure 2 of 2)" in out
    assert "tests-gate: test failures — the gate failed 3 times" in out
    rec = json.loads(state.read_text())
    assert [a["verdict"] for a in rec["testsGate"]["attempts"]] == ["fail"] * 3
    assert rec["req"] == "REQ-1" and rec["currentPhase"] == 5


def test_gate_passes_and_unjudged_goes_to_operator(repo, tmp_path, capsys):
    write(repo, "pkg/mod_a.py", "A = 2\n")
    commit(repo)
    state = state_file(tmp_path)
    assert run(repo, "gate", "--state", str(state)) == 0
    assert capsys.readouterr().out.startswith("tests-gate: pass\n")
    rc = tb.main(["gate", "--root", str(repo), "--base", "refs/remotes/origin/main", "--state", str(state)])
    assert rc == 3
    assert "no baseline to judge them" in capsys.readouterr().out


def test_gate_refuses_dirty_tree(repo, tmp_path, capsys):
    state = state_file(tmp_path)
    write(repo, "pkg/mod_a.py", "A = 5\n")  # uncommitted
    assert run(repo, "gate", "--state", str(state)) == 2
    out = capsys.readouterr().out
    assert out.startswith("tests-gate: error\n")
    assert "committed tree" in out
    commit(repo)
    assert run(repo, "gate", "--state", str(state)) == 0  # a committed tree is judged


def test_gate_needs_a_readable_state(repo, tmp_path, capsys):
    assert run(repo, "gate", "--state", str(tmp_path / "absent.json")) == 2
    assert capsys.readouterr().out.startswith("tests-gate: error\n")


def test_engine_inside_tree_is_refused(capsys):
    toolkit = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    assert tb.main(["diff", "--root", toolkit, "--base", BASE]) == 2
    assert "inside the tree under check" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Per-suite time budget: a stuck test fails the run, never stalls or passes it
# ---------------------------------------------------------------------------

# The hung test also starts a grandchild that inherits the runner's pipes: only a
# kill of the whole process group lets the run end.
HANGS = (
    "import subprocess, time\n\n"
    "def test_hang():\n"
    "    subprocess.Popen(['sleep', '120'])\n"
    "    time.sleep(120)\n"
)


def timed_repo(tmp_path, config, base_tests, branch_tests):
    root = tmp_path / "trepo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    write(root, "pkg/mod_a.py", "A = 1\n")
    write(root, ".adlc/config.yml", config)
    write(root, "pkg/tests/test_mod_a.py", base_tests)
    commit(root, "base")
    git(root, "checkout", "-q", "-b", "feat")
    write(root, "pkg/tests/test_mod_a.py", branch_tests)
    write(root, "pkg/mod_a.py", "A = 2\n")
    commit(root, "branch")
    return root


def test_a_suite_that_hangs_on_the_branch_fails_naming_it(tmp_path, capsys):
    import time
    root = timed_repo(tmp_path, "tests:\n  timeout: 3\n",
                      "def test_ok():\n    pass\n", HANGS)
    start = time.monotonic()
    rc = run(root, "diff", "--full")
    took = time.monotonic() - start
    out = capsys.readouterr().out
    assert rc == tb.EXIT_FAIL, out
    assert "tests-diff: fail" in out
    assert "NEW pkg <suite pkg timed out after 3s>" in out
    assert took < 60, f"the run took {took:.0f}s: the budget did not end it"


def test_a_suite_that_hangs_at_the_base_is_never_a_pass(tmp_path, capsys):
    root = timed_repo(tmp_path, "tests:\n  timeout: 3\n",
                      HANGS, "def test_ok():\n    pass\n\ndef test_bad():\n    assert False\n")
    rc = run(root, "diff", "--full")
    out = capsys.readouterr().out
    assert rc == tb.EXIT_UNJUDGED, out
    assert "unavailable for pkg (suite pkg timed out after 3s)" in out


def test_a_bad_timeout_is_a_usage_error(tmp_path, capsys):
    root = timed_repo(tmp_path, "tests:\n  timeout: soon\n",
                      "def test_ok():\n    pass\n", "def test_ok():\n    pass\n")
    assert run(root, "diff", "--full") == tb.EXIT_ERROR
    assert "tests.timeout must be a positive whole number" in capsys.readouterr().out


def test_a_declared_suite_timeout_overrides_the_default():
    suites = tb.suites_for(".", {"timeout": "50", "suites": {
        "slow": {"runner": "command", "command": "true", "timeout": "7"}}})
    assert suites["slow"]["timeout"] == 7
    assert all(s["timeout"] == 50 for n, s in suites.items() if n != "slow")
    assert all(s["timeout"] == tb.DEFAULT_SUITE_TIMEOUT for s in tb.suites_for(".", {}).values())


def test_a_timeout_only_entry_keeps_the_discovered_suite():
    found = tb.discover_suites(".")
    name = next(iter(found))
    suites = tb.suites_for(".", {"suites": {name: {"timeout": "9"}}})
    assert suites[name]["timeout"] == 9
    assert suites[name]["runner"] == found[name]["runner"]
    assert suites[name]["path"] == found[name]["path"]


# --- BUG-337: a run-sh check whose diagnostics hold a mktemp path ----------------

RUNSH_DRIVER = 'echo "--- bash: paths.test.sh ---"\nbash "$(dirname "$0")/paths.test.sh"\n'

#: The pass/fail/check helpers every ``partials/tests`` harness uses, as written there.
RUNSH_HARNESS = """FAILS=0
pass() {{ echo "PASS: $1"; }}
fail() {{ echo "FAIL: $1"; FAILS=$((FAILS + 1)); }}
check() {{ if [ "$2" = "$3" ]; then pass "$1 (= $3)"; else fail "$1 (expected '$2', got '$3')"; fi; }}
T=$(mktemp -d)
check "scan names the repo" {want} "$T/repos/proj"
check "always fine" "1" "1"
[ "$FAILS" -eq 0 ]
"""


@pytest.fixture
def runsh_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path))  # mktemp stays random, inside tmp_path
    root = tmp_path / "rs"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    write(root, "tests/run.sh", RUNSH_DRIVER)
    write(root, "tests/paths.test.sh", RUNSH_HARNESS.format(want="ok"))
    commit(root, "base")
    git(root, "checkout", "-q", "-b", "feat")
    return root


def test_bug337_runsh_failure_with_a_tmp_path_is_still_not_new(runsh_repo, capsys):
    write(runsh_repo, "tests/other.txt", "x\n")
    commit(runsh_repo)
    assert run(runsh_repo, "diff", "--full") == 0
    out = capsys.readouterr().out
    assert "tests-diff: pass" in out and "new=0" in out and "still=1" in out
    assert "NEW" not in out


def test_bug337_runsh_check_that_starts_passing_reads_fixed(runsh_repo, capsys):
    write(runsh_repo, "tests/paths.test.sh", RUNSH_HARNESS.format(want='"$T/repos/proj"'))
    commit(runsh_repo)
    assert run(runsh_repo, "diff", "--full") == 0
    out = capsys.readouterr().out
    assert "fixed=1" in out and "new=0" in out
    assert "scan names the repo" in out and "/repos/proj" not in out
