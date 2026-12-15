"""REQ-743 TASK-390: runner parsers, suite discovery, TestMap and targeted selection.

Every fixture is a real git repository under ``tmp_path`` with ``refs/heads/main`` as
the base, so nothing reaches the network and no test depends on this repository's
own branch (LESSON-782).
"""

import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import test_baseline as tb  # noqa: E402

TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
BASE = "refs/heads/main"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


def write(root, rel, text=""):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_repo(tmp_path, files, config=None):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    for rel, text in files.items():
        write(root, rel, text)
    if config is not None:
        write(root, ".adlc/config.yml", config)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "checkout", "-q", "-b", "feat")
    return root


FIXTURE = {
    "pkg/mod_a.py": "A = 1\n",
    "pkg/other.py": "B = 1\n",
    "pkg/gone.py": "C = 1\n",
    "pkg/tests/test_mod_a.py": "def test_a():\n    pass\n",
    "pkg/tests/test_mod_a_extra.py": "def test_b():\n    pass\n",
    "pkg/tests/test_gone.py": "def test_c():\n    pass\n",
    "pkg/tests/conftest.py": "",
    "partials/lane-check.sh": "true\n",
    "partials/tests/run.sh": "#!/bin/sh\n",
    "partials/tests/lane-check.test.sh": "printf 'PASS: one\\n'\n",
    "web/tests/x.test.js": "",
    "tools/lint-skills/check.py": "",
}


def plan_for(root, full=False):
    args = tb._parse("select", ["--root", str(root), "--base", BASE] + (["--full"] if full else []))
    return tb.plan(args)


def commit(root, msg="change"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", msg)


# --- parsers (BR-8) ----------------------------------------------------------

def test_parsers_on_recorded_output():
    py = tb.parse_pytest(
        "....F\nPASSED t/test_a.py::test_ok\nPASSED t/test_a.py::test_p[a b]\n"
        "SKIPPED [1] t/test_a.py:6: no\nFAILED t/test_a.py::test_bad - assert False\n"
        "ERROR t/test_b.py - ImportError: x\n", 1)
    assert py.failing == {"t/test_a.py::test_bad", "t/test_b.py"}
    assert py.passing == {"t/test_a.py::test_ok", "t/test_a.py::test_p[a b]"}
    assert py.ran == 4

    empty = tb.parse_pytest("no tests ran\n", 5)
    assert empty.ran == 0 and not empty.failing

    crashed = tb.parse_pytest("internal error\n", 3)
    assert crashed.failing == {"<pytest exit 3>"}

    tap = tb.parse_tap("TAP version 13\nok 1 - passes one\nnot ok 2 - fails two\n"
                       "    ok 1 - inner\nok 3 - group # SKIP later\n", "web/tests/x.test.js")
    assert tap.failing == {"web/tests/x.test.js::fails two"}
    assert tap.passing == {"web/tests/x.test.js::passes one", "web/tests/x.test.js::group"}
    assert tap.ran == 3

    runsh = tb.parse_run_sh("=== bash ===\n--- bash: a.test.sh ---\nPASS: one\nFAIL: two\n"
                            "--- bash: b.test.sh ---\nPASS: three\n", rc=1)
    assert runsh.failing == {"bash:a.test.sh:two"}
    assert runsh.passing == {"bash:a.test.sh:one", "bash:b.test.sh:three"}

    silent = tb.parse_run_sh("boom\n", shell="dash", harness="c.test.sh", rc=2)
    assert silent.failing == {"dash:c.test.sh"}

    lint = tb.parse_lint("proceed/SKILL.md:12: skill-line-budget: too long\n",
                         "x: scanned 3 file(s)\nskill-md-corruption: scanned 17 SKILL.md file(s)\n")
    assert lint.failing == {"skill-line-budget:proceed/SKILL.md"}
    assert lint.ran == 17


def test_command_runner_is_whole_suite(tmp_path):
    ok = tb.run_command(str(tmp_path), {"name": "e2e", "command": "true"}, {tb.WHOLE})
    bad = tb.run_command(str(tmp_path), {"name": "e2e", "command": "false"}, {tb.WHOLE})
    assert ok.passing == {"e2e"} and ok.ran == 1
    assert bad.failing == {"e2e"} and bad.ran == 1


def test_unknown_runner_in_config_is_command(tmp_path):
    root = make_repo(tmp_path, FIXTURE, config="tests:\n  suites:\n    e2e:\n      runner: cargo\n      command: true\n")
    suites = plan_for(root)["suites"]
    assert suites["e2e"]["runner"] == "command"


# --- discovery -----------------------------------------------------------------

def test_discovery_on_fixture(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    suites = tb.discover_suites(str(root))
    assert {n: s["runner"] for n, s in suites.items()} == {
        "pkg": "pytest", "partials": "run-sh", "web": "node-test", "lint-skills": "lint-skills"}


def test_discovery_on_this_toolkit():
    names = set(tb.discover_suites(TOOLKIT))
    assert {"tools/adlc", "tools/delegate", "tools/dataset", "tools/launch", "tools/lint-skills",
            "workflows", "space", "partials", "lint-skills"} <= names


# --- TestMap and selection (BR-4) -----------------------------------------------

def test_named_module_selects_its_tests(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    write(root, "pkg/mod_a.py", "A = 2\n")
    write(root, "partials/lane-check.sh", "false\n")
    commit(root)
    p = plan_for(root)
    assert p["unmapped"] == []
    assert p["selection"]["pkg"] == {"pkg/tests/test_mod_a.py", "pkg/tests/test_mod_a_extra.py"}
    assert p["selection"]["partials"] == {"lane-check.test.sh"}
    assert p["selection"]["lint-skills"] == {tb.WHOLE}
    assert "web" not in p["selection"]


def test_helper_in_tests_selects_whole_suite(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    write(root, "pkg/tests/conftest.py", "X = 1\n")
    commit(root)
    p = plan_for(root)
    assert p["selection"]["pkg"] == {tb.WHOLE}
    assert "web" not in p["selection"]


def test_changed_test_file_selects_itself(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    write(root, "pkg/tests/test_mod_a.py", "def test_a():\n    assert 1\n")
    p = plan_for(root)  # an uncommitted change counts too
    assert p["selection"]["pkg"] == {"pkg/tests/test_mod_a.py"}


def test_unmapped_path_selects_every_suite(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    write(root, "pkg/other.py", "B = 2\n")
    commit(root)
    p = plan_for(root)
    assert p["unmapped"] == ["pkg/other.py"]
    assert p["selection"] == {name: {tb.WHOLE} for name in p["suites"]}


def test_no_change_selects_only_lint(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    p = plan_for(root)
    assert p["selection"] == {"lint-skills": {tb.WHOLE}}


def test_deleted_module_and_test_select_nothing_empty(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    os.remove(os.path.join(root, "pkg/gone.py"))
    os.remove(os.path.join(root, "pkg/tests/test_gone.py"))
    commit(root)
    p = plan_for(root)
    assert p["unmapped"] == []
    sel = p["selection"]["pkg"]
    assert sel, "a suite a changed path maps to is never left with an empty selection"
    assert "pkg/tests/test_gone.py" not in sel
    assert sel == {tb.WHOLE}


def test_selector_for_missing_file_is_dropped(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    os.remove(os.path.join(root, "pkg/tests/test_gone.py"))
    write(root, "pkg/mod_a.py", "A = 3\n")
    commit(root)
    p = plan_for(root)
    assert p["selection"]["pkg"] == {"pkg/tests/test_mod_a.py", "pkg/tests/test_mod_a_extra.py"}


def test_full_selects_every_suite(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    p = plan_for(root, full=True)
    assert p["selection"] == {name: {tb.WHOLE} for name in p["suites"]}


def test_config_map_extends_naming(tmp_path):
    cfg = "tests:\n  map:\n    - path: pkg/other.py\n      select: [pkg]\n"
    root = make_repo(tmp_path, FIXTURE, config=cfg)
    write(root, "pkg/other.py", "B = 9\n")
    commit(root)
    p = plan_for(root)
    assert p["unmapped"] == []
    assert p["selection"]["pkg"] == {tb.WHOLE}


def test_config_is_read_at_base_not_branch(tmp_path):
    root = make_repo(tmp_path, FIXTURE)
    # The branch maps its own unmapped change to lint alone; the base has no map.
    write(root, ".adlc/config.yml", "tests:\n  map:\n    - path: pkg/other.py\n      select: [lint-skills]\n")
    write(root, "pkg/other.py", "B = 9\n")
    commit(root)
    p = plan_for(root)
    assert "pkg/other.py" in p["unmapped"]
    assert p["selection"]["pkg"] == {tb.WHOLE}


def test_base_ref_must_be_full():
    for bad in ("main", "HEAD", "origin/main", "refs/heads/../x", "refs/heads/a.lock", ""):
        with pytest.raises(tb.UsageError):
            tb.check_ref(bad)
    assert tb.check_ref("refs/remotes/origin/main")


def test_select_cli_exit_codes(tmp_path, capsys):
    root = make_repo(tmp_path, FIXTURE)
    assert tb.main(["select", "--root", str(root), "--base", "main"]) == 2
    assert capsys.readouterr().out.startswith("tests-select: error\n")
    assert tb.main(["select", "--root", str(root), "--base", BASE]) == 0
    assert capsys.readouterr().out.startswith("tests-select: targeted\n")
    assert tb.main(["bogus"]) == 2


def test_unfetched_base_selects_every_suite(tmp_path, capsys):
    root = make_repo(tmp_path, FIXTURE)
    assert tb.main(["select", "--root", str(root), "--base", "refs/remotes/origin/main"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("tests-select: whole\n")
    assert "base unknown: refs/remotes/origin/main is not fetched" in out


def test_adlc_cli_registers_tests(tmp_path):
    import adlc
    assert "tests" in adlc.SUBCOMMANDS
    root = make_repo(tmp_path, FIXTURE)
    proc = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "adlc.py"), "tests",
                           "select", "--root", str(root), "--base", BASE], capture_output=True, text=True)
    assert proc.returncode == 0 and proc.stdout.startswith("tests-select: targeted\n")


# --- runner execution (Phase 5 finding: parsers alone were tested) -------------

def test_run_sh_runs_each_selected_harness_under_each_shell(tmp_path):
    tests = tmp_path / "partials" / "tests"
    tests.mkdir(parents=True)
    (tests / "a.test.sh").write_text("echo 'PASS: one'\necho 'FAIL: two'\nexit 1\n")
    (tests / "b.test.sh").write_text("exit 3\n")
    suite = {"name": "partials", "runner": "run-sh", "path": "partials/tests"}
    res = tb.run_run_sh(str(tmp_path), suite, {"a.test.sh", "b.test.sh"})
    shells = [s for s in tb.RUN_SH_SHELLS if tb.shutil.which(s)]
    assert shells, "no shell to run harnesses under"
    assert res.failing == {f"{s}:a.test.sh:two" for s in shells} | {f"{s}:b.test.sh" for s in shells}
    assert res.passing == {f"{s}:a.test.sh:one" for s in shells}
    assert not res.error


@pytest.mark.skipif(not tb.shutil.which("node"), reason="node is not on PATH")
def test_node_runs_each_file_and_names_its_tests(tmp_path):
    tests = tmp_path / "web" / "tests"
    tests.mkdir(parents=True)
    (tests / "x.test.js").write_text(
        "const test = require('node:test');\n"
        "test('ok one', () => {});\n"
        "test('bad two', () => { throw new Error('no'); });\n")
    suite = {"name": "web", "runner": "node-test", "path": "web/tests"}
    res = tb.run_node(str(tmp_path), suite, {tb.WHOLE})
    assert res.failing == {"web/tests/x.test.js::bad two"}
    assert res.passing == {"web/tests/x.test.js::ok one"}
    assert res.ran == 2


def test_map_selector_must_stay_inside_the_repository():
    for bad in ("pkg:../../etc/x.py", "pkg:/abs/test_x.py"):
        with pytest.raises(tb.UsageError):
            tb._map_entries({"map": [{"path": "x/*", "select": [bad]}]})
    assert tb._map_entries({"map": [{"path": "x/*", "select": "pkg:pkg/tests/test_x.py"}]}) == [
        ("x/*", ["pkg:pkg/tests/test_x.py"])]


def test_integration_branch_names_the_origin_ref(tmp_path):
    args = tb._parse("select", ["--integration-branch", "main"])
    assert args.base == "refs/remotes/origin/main"
    for bad in (["--integration-branch", "../x"], ["--integration-branch", "main", "--base", BASE], []):
        with pytest.raises(tb.UsageError):
            tb._parse("select", bad)
