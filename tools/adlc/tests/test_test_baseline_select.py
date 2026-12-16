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


#: A real failing line from ``partials/tests/id-alloc.test.sh`` (BUG-337), with its
#: ``mktemp`` directory as a placeholder.
IDALLOC_FAIL = ("FAIL: recheck collision renumber command (got: WARNING: merged-artifact "
                "scan could not run for REQ in '{tmp}/repos/proj' (forge=other, "
                "url={tmp}/remote.git) — derivation degraded (BR-5).")


def test_bug337_runsh_id_ignores_the_mktemp_path_in_a_failure():
    """BUG-337: the same failing check, run twice with different paths, has one ID."""
    first = tb.parse_run_sh(IDALLOC_FAIL.format(tmp="/tmp/idalloc.j7LYf6") + "\n",
                            shell="bash", harness="id-alloc.test.sh", rc=1)
    second = tb.parse_run_sh(IDALLOC_FAIL.format(tmp="/tmp/idalloc.hodgwH") + "\n",
                             shell="bash", harness="id-alloc.test.sh", rc=1)
    want = {"bash:id-alloc.test.sh:recheck collision renumber command"}
    assert first.failing == want
    assert second.failing == want
    # Base and branch fail alike: nothing is new, the check is still failing.
    assert not (second.failing - first.failing)


@pytest.mark.parametrize("passed, failed, name", [
    # check(): pass "$1 (= $3)" / fail "$1 (expected '$2', got '$3')"
    ("lock dir mode (= /tmp/x.AAA/lock)", "lock dir mode (expected '700', got '/tmp/x.BBB')",
     "lock dir mode"),
    ("two-clone race distinct 100/101", "two-clone race distinct 100/101 (got '100','100')",
     "two-clone race distinct 100/101"),
    (None, "missing req/101 ref (got: req/100 )", None),
    (None, "ASSUME historical high-water (got '1', want >= 41)", None),
    (None, "case marker present (no 'marker' in: /tmp/a.QQ/out)", None),
    (None, "case names the file (missing 'f' in: /tmp/a.QQ/out)", None),
    (None, "veto present and positioned after binary resolution (AC-2) (veto=3 bin=2)", None),
    (None, "case_bug316_unwritable_home: non-zero (rc 0)", None),
    # Values that vary between runs: a timing, a race's order.
    ("case_bug316_sandbox_eperm: fails fast (1s)", "case_bug316_sandbox_eperm: fails fast (0s)",
     "case_bug316_sandbox_eperm: fails fast"),
    ("lock contention yields distinct ids (200, 201)", "lock contention yields distinct ids (201, 200)",
     "lock contention yields distinct ids"),
    (None, "session (rc=1 out=/tmp/s.ZZ err=)", None),
    (None, "BUG-252: the merge removed the REQ worktree (out: /tmp/w.ZZ gone)", None),
    (None, "ethos-include: output differs (first line: '/tmp/e.ZZ')", None),
])
def test_bug337_runsh_check_name_ends_before_the_diagnostics(passed, failed, name):
    """BUG-337: a pass line and a failure line of one check give it one ID."""
    got = tb.runsh_check_name(failed)
    assert "/tmp" not in got and "(" not in got.replace("(AC-2)", "")
    if name:
        assert tb.runsh_check_name(passed) == name == got
        before = tb.parse_run_sh(f"FAIL: {failed}\n", shell="bash", harness="h.test.sh", rc=1)
        after = tb.parse_run_sh(f"PASS: {passed}\n", shell="bash", harness="h.test.sh")
        assert before.failing & after.passing == {f"bash:h.test.sh:{name}"}  # reads FIXED


def test_bug337_runsh_names_keep_their_own_parentheses():
    """BUG-337: a parenthetical that is part of a check's name never merges two checks."""
    names = [
        "auto github (https)", "auto azure-devops (ssh)",
        "case_session_record_harness_arg: an item with no --field is not read (transcript_path)",
        "case_session_record_harness_arg: an item with no --field is not read (cwd)",
        "interpreter rule (REQ-654): ADLC_HOME's venv is the one",
        "interpreter rule (REQ-654): a relative ADLC_HOME means python3",
        "BUG-332 list (Step 0's read): rc", "BUG-332 list (Step 0's read): the open PR for the head",
        "probe '0 ok' (inconsistent pair) -> not delegated, reason NOT ok",
        "detect (a=) path captured", "bracketed [REQ-xxx] in BODY attributes (ADR-3)",
    ]
    for n in names:
        assert tb.runsh_check_name(n) == n
    res = tb.parse_run_sh("".join(f"PASS: {n}\n" for n in names), shell="bash", harness="h.test.sh")
    assert res.ran == len(names)


def test_bug337_a_mktemp_dir_in_the_name_itself_is_masked(monkeypatch):
    """BUG-337: a check that names its mktemp directory has one ID on every run."""
    monkeypatch.delenv("TMPDIR", raising=False)
    line = "case_session_record_transcript_contained: {}/h-contained-31/inner/s.jsonl — recorded"
    a = tb.runsh_check_name(line.format("/tmp/adlc-hooks.kmF1Ht"))
    b = tb.runsh_check_name(line.format("/tmp/adlc-hooks.Q9zzAb"))
    assert a == b == line.format("/tmp/adlc-hooks.XXXXXX")
    assert tb.runsh_check_name("x (absent '/tmp/tmp.9y8BgdcP8e')") == "x (absent '/tmp/tmp.XXXXXX')"
    mac = "/var/folders/ab/cd12/T/idalloc.J4m2QP/repos"
    assert tb.runsh_check_name(f"scan {mac}") == "scan /var/folders/ab/cd12/T/idalloc.XXXXXX/repos"
    monkeypatch.setenv("TMPDIR", "/scratch/me/")
    assert tb.runsh_check_name("in /scratch/me/run.Ab12Cd") == "in /scratch/me/run.XXXXXX"
    # Literal paths are names, not mktemp output: left alone.
    for literal in ("evidence 'BUG-249 see /tmp/home/x'", "'..' out of /tmp refused",
                    "a temp dir made as /tmp/...", "reads /etc/conf.abcdefgh"):
        assert tb.runsh_check_name(literal) == literal


def test_bug337_a_check_that_fails_on_any_line_is_failing():
    """BUG-337: two lines can now share an ID; one failure makes the check failing."""
    res = tb.parse_run_sh("FAIL: c (expected 'a', got 'b')\nPASS: c (= a)\n",
                          shell="bash", harness="h.test.sh", rc=1)
    assert res.failing == {"bash:h.test.sh:c"} and not res.passing and res.ran == 1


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
    assert {"tools/adlc", "tools/delegate", "tools/dataset", "tools/lint-skills",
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
