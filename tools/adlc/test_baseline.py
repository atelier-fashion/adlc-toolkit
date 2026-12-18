#!/usr/bin/env python3
"""The test baseline and targeted test selection (REQ-743).

Every test question ``/proceed`` asks is decided here, so the model never re-diffs a
log: which suites a repo has, which tests a change can affect, which tests already
fail at the base, and which failures are new. People run it as ``adlc tests``; skill
fences reach it through ``partials/tests-diff.sh``, which runs the installed
toolkit's copy, never the copy in the tree under check (BR-1, LESSON-718)::

    python3 tools/adlc/test_baseline.py select --base REF [--root DIR] [--full]
    python3 tools/adlc/test_baseline.py diff   --base REF [--root DIR] [--full]
    python3 tools/adlc/test_baseline.py gate   --base REF --state FILE [--root DIR]

``REF`` is a full ref, ``refs/remotes/origin/<integrationBranch>`` in the pipeline.
The base commit is ``git merge-base HEAD REF``: the commit the branch's tree is built
on, so a test the integration branch fixed after the branch was cut is never charged
to the branch (BR-1, BR-7). Standard library only, plus the sibling ``harness_yaml.py``
and ``adlc_home.py``.

Runners (BR-8)
--------------
``RUNNERS`` is the one place that knows how a suite of each kind runs and how its
output becomes test IDs:

==============  =========================  ===============================================
runner          selector                   test ID
==============  =========================  ===============================================
``pytest``      a test file, or ``*``      the pytest node ID from ``-rA`` summary lines
``run-sh``      a harness name, or ``*``   ``<shell>:<harness>:<check>`` from ``PASS:``/``FAIL:``
``node-test``   a test file, or ``*``      ``<file>::<test name>`` from TAP ``ok``/``not ok``
``lint-skills`` ``*``                      ``<check>:<file>`` from ``file:line: check: msg``
``command``     ``*``                      the suite name: whole-suite pass/fail
==============  =========================  ===============================================

A runner the registry does not know is ``command``: it has no per-test baseline, and a
failing ``command`` suite is always reported as a new failure (BR-8).

A test ID names the test, never what it printed. A pytest ID stops before `` - ``; a
``run-sh`` ``<check>`` stops before the line's first diagnostic parenthetical, such as
`` (= …)``, `` (expected …``, `` (got …`` or `` (<label>: …``, and a ``mktemp``
directory left in it reads ``<root>/<prefix>.XXXXXX``, so a check's pass and failure
lines share one ID and a temp path never makes it new (BUG-337, ``runsh_check_name``).

Suites and TestMap (BR-4)
-------------------------
Suites are discovered in the tree under check (a ``tests`` directory holding
``test_*.py``, ``*.test.js`` or a ``run.sh``, and ``tools/lint-skills/check.py``), then
extended or replaced by ``tests.suites`` in ``.adlc/config.yml`` **at the base commit**,
so a branch cannot redefine its own gate. ``tests.map`` (also read at the base) adds
path globs to the built-in naming rules. A changed path that no rule covers selects
every suite whole: selection never silently shrinks coverage.

Each suite's run, at the base and on the branch, has a time budget: ``timeout`` on a
``tests.suites`` entry (an entry holding only ``timeout`` sets the budget of a discovered
suite and keeps the rest of it), else ``tests.timeout``, else ``DEFAULT_SUITE_TIMEOUT``.
A suite out of time is killed and reported as an error naming it, so a stuck test
fails the gate rather than stalling it; it never passes.
"""

import argparse
import datetime
import fnmatch
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import adlc_home  # noqa: E402  (sibling, pure stdlib; REQ-654)
import harness_yaml  # noqa: E402  (sibling, pure stdlib; REQ-657 ADR-1)

CONFIG_RELPATH = ".adlc/config.yml"
WHOLE = "*"

#: Directories discovery never enters. A directory under a discovered ``tests``
#: directory belongs to that suite and is not walked for suites of its own.
SKIP_DIRS = frozenset({".git", ".worktrees", ".claude", "node_modules", "__pycache__",
                       "fixtures", ".pytest_cache", ".venv", "venv"})

#: The shells a ``run-sh`` selection runs each harness under, as ``run.sh`` does.
RUN_SH_SHELLS = ("bash", "zsh", "/bin/sh", "dash")

#: Variables ``run.sh`` unsets before any harness runs; a direct harness run does too.
RUN_SH_UNSET = ("ADLC_TOOLKIT_ROOT", "CLAUDE_PLUGIN_ROOT", "ADLC_HOME", "ADLC_CONFIG")

_REF_RE = re.compile(r"^refs/(remotes|heads)/[A-Za-z0-9._/-]+$")


class UsageError(Exception):
    """A usage or environment error: exit 2, never a pass."""


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------

def _git(root, *args):
    """Run git in ``root``; return (rc, stdout). Never raises on a non-zero exit."""
    try:
        proc = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    except OSError as exc:
        return 127, str(exc)
    return proc.returncode, proc.stdout


def check_ref(ref):
    """A full branch ref in branch-name characters, or UsageError."""
    if not ref or not _REF_RE.match(ref):
        raise UsageError(f"--base must be a full ref (refs/remotes/... or refs/heads/...), got {ref!r}")
    parts = ref.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") or p.endswith(".lock") for p in parts):
        raise UsageError(f"--base is not a valid ref name: {ref!r}")
    return ref


def merge_base(root, ref):
    """``(sha, reason)``: the merge-base of HEAD and ``ref``, or ``(None, why)``.

    An absent ref or a history with no common commit (an unfetched base, a shallow
    clone) is not a usage error: the run proceeds without a baseline (BR-9).
    """
    rc, _ = _git(root, "show-ref", "--verify", "--quiet", ref)
    if rc != 0:
        return None, f"{ref} is not fetched"
    rc, out = _git(root, "merge-base", "HEAD", ref)
    sha = out.strip()
    if rc != 0 or not re.match(r"^[0-9a-f]{40}$", sha):
        return None, f"no merge-base of HEAD and {ref} (unfetched or shallow history)"
    return sha, ""


def repo_root(root):
    """The work tree's top level, or UsageError."""
    rc, out = _git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not out.strip():
        raise UsageError(f"{root!r} is not a git work tree")
    return os.path.realpath(out.strip())


def changed_paths(root, base_sha):
    """``[(path, deleted)]`` changed between ``base_sha`` and the working tree.

    Committed and uncommitted changes, and untracked files. Renames are a deletion
    of the old path and an addition of the new one.
    """
    rc, out = _git(root, "diff", "--name-status", "--no-renames", "-z", base_sha)
    if rc != 0:
        raise UsageError(f"git diff against {base_sha[:12]} failed")
    fields = out.split("\0")
    result = {}
    i = 0
    while i + 1 < len(fields):
        status, path = fields[i], fields[i + 1]
        i += 2
        if status:
            result[path] = status.startswith("D")
    rc, out = _git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if rc == 0:
        for path in out.split("\0"):
            if path:
                result[path] = False
    return sorted(result.items())


# ---------------------------------------------------------------------------
# Runners: how a suite runs, and how its output becomes test IDs (BR-8)
# ---------------------------------------------------------------------------

class Result:
    """One runner invocation: failing and passing IDs, the ran count, an error."""

    def __init__(self, failing=(), passing=(), ran=0, error=""):
        self.failing = set(failing)
        self.passing = set(passing)
        self.ran = ran
        self.error = error

    def merge(self, other):
        self.failing |= other.failing
        self.passing |= other.passing
        self.ran += other.ran
        if other.error and not self.error:
            self.error = other.error
        return self


_PYTEST_LINE = re.compile(r"^(PASSED|FAILED|ERROR|XPASS|XFAIL) (\S.*)$")


def parse_pytest(text, rc):
    """pytest ``-rA`` summary lines → Result. ``FAILED <nodeid> - <message>``."""
    res = Result()
    for line in text.splitlines():
        m = _PYTEST_LINE.match(line)
        if not m:
            continue
        kind, rest = m.group(1), m.group(2)
        nodeid = rest.split(" - ", 1)[0].strip()
        if not nodeid:
            continue
        if kind in ("FAILED", "ERROR"):
            res.failing.add(nodeid)
            res.passing.discard(nodeid)
        elif nodeid not in res.failing:
            res.passing.add(nodeid)
    res.ran = len(res.failing | res.passing)
    if rc not in (0, 1, 5) and not res.failing:
        # Interrupted, internal or usage error with nothing reported: the run as a
        # whole failed, under an ID that cannot hide a real test.
        res.failing.add(f"<pytest exit {rc}>")
        res.ran = max(res.ran, 1)
    return res


_TAP_LINE = re.compile(r"^(not ok|ok) [0-9]+ - (.*)$")


def parse_tap(text, file_label):
    """Top-level TAP lines of one ``node --test`` file → Result (subtests ignored)."""
    res = Result()
    for line in text.splitlines():
        m = _TAP_LINE.match(line)
        if not m:
            continue
        name = m.group(2)
        cut = name.find(" # ")
        if cut >= 0:
            name = name[:cut]
        tid = f"{file_label}::{name.strip()}"
        if m.group(1) == "not ok":
            res.failing.add(tid)
        else:
            res.passing.add(tid)
    res.ran = len(res.failing | res.passing)
    return res


_RUNSH_HEADER = re.compile(r"^--- (\S+): (\S+) ---$")
_RUNSH_LINE = re.compile(r"^(PASS|FAIL): (.*)$")

#: Where a harness line's diagnostics start (BUG-337). Harnesses print a check's name
#: and then, in parentheses, what it saw: ``check()`` prints ``<name> (= <actual>)`` on a
#: pass and ``<name> (expected '<want>', got '<actual>')`` on a failure, and other
#: helpers print ``(got: …)``, ``(no '…' in: …)``, ``(missing '…' in: …)``,
#: ``(found '…')``, ``(rc=…)``, ``(<label>: …)``, or a measured value such as ``(1s)`` or
#: ``(200, 201)``. Those values can hold a ``mktemp`` path or vary between runs, so they
#: never belong in a test ID. A parenthetical that is part of a name,
#: ``(ADR-3)`` or ``(inconsistent pair)``, opens with none of these and is kept.
_RUNSH_DIAG = re.compile(
    r" \((?:[0-9]|= |expected\b|got\b|no '|missing '|found '|rc\b"
    r"|[A-Za-z_][\w-]*(?: [a-z]+)?(?:=(?!\))|: ))")


#: The temp roots ``mktemp`` writes under: ``/tmp`` and macOS's per-user ``T`` directory.
_TMP_ROOTS = r"(?:/private)?/tmp|(?:/private)?/var/folders/[^/\s]+/[^/\s]+/T"


def _mask_mktemp(name):
    """``<root>/<prefix>.<random>`` → ``<root>/<prefix>.XXXXXX``: a check that names its
    ``mktemp`` directory (``…_contained: /tmp/adlc-hooks.kmF1Ht/…``) keeps one ID."""
    roots = _TMP_ROOTS
    tmpdir = os.environ.get("TMPDIR", "").rstrip("/")
    if tmpdir:
        roots += "|" + re.escape(tmpdir)
    return re.sub(rf"((?:{roots})/[\w-]+(?:\.[\w-]+)*?\.)[A-Za-z0-9]{{6,}}(?![\w.-])",
                  r"\1XXXXXX", name)


def runsh_check_name(text):
    """A ``PASS:``/``FAIL:`` line's check name: its text up to the first diagnostic,
    with any ``mktemp`` directory in it masked.

    A check's pass line and failure line then give it one ID, and a value its failure
    prints (a ``/tmp`` path, a count) cannot make it a new test on every run (BUG-337).
    """
    text = text.strip()
    m = _RUNSH_DIAG.search(text)
    name = text[:m.start()].rstrip() if m else text
    return _mask_mktemp(name or text)


def parse_run_sh(text, shell=None, harness=None, rc=0):
    """``PASS: <check>`` / ``FAIL: <check>`` lines → ``<shell>:<harness>:<check>`` IDs.

    With ``shell`` and ``harness`` the text is one harness's output; without them it
    is ``run.sh``'s, whose ``--- <shell>: <harness> ---`` headers name each block.
    ``<check>`` is the line's text up to its diagnostics (``runsh_check_name``), so the
    same check has the same ID whether it passes or fails, on every run (BUG-337).
    A harness that exits non-zero with no ``FAIL:`` line fails as ``<shell>:<harness>``.
    """
    res = Result()
    cur = (shell, harness)
    failed_blocks = set()
    seen_blocks = set()
    for line in text.splitlines():
        h = _RUNSH_HEADER.match(line)
        if h:
            cur = (h.group(1), h.group(2))
            seen_blocks.add(cur)
            continue
        m = _RUNSH_LINE.match(line)
        if not m or cur[1] is None:
            continue
        tid = f"{cur[0]}:{cur[1]}:{runsh_check_name(m.group(2))}"
        if m.group(1) == "FAIL":
            res.failing.add(tid)
            res.passing.discard(tid)
            failed_blocks.add(cur)
        elif tid not in res.failing:
            res.passing.add(tid)
    res.ran = len(res.failing | res.passing)
    if rc != 0 and harness is not None and (shell, harness) not in failed_blocks:
        res.failing.add(f"{shell}:{harness}")
        res.ran += 1
    if rc != 0 and harness is None and not failed_blocks:
        res.failing.add("run.sh")
        res.ran = max(res.ran, 1)
    if harness is not None and res.ran == 0 and rc == 0:
        # A harness that passed but printed no PASS line still ran: count it once.
        res.passing.add(f"{shell}:{harness}")
        res.ran = 1
    return res


_LINT_LINE = re.compile(r"^([^:\s][^:]*):([0-9]+): ([A-Za-z0-9_.-]+): ")
_LINT_SCANNED = re.compile(r"scanned ([0-9]+) SKILL\.md file")


def parse_lint(stdout, stderr):
    """lint-skills findings ``file:line: check: message`` → ``<check>:<file>`` IDs.

    The line number is dropped, so an edit above a finding does not make it new.
    The ran count is the ``scanned N SKILL.md file(s)`` count on stderr.
    """
    res = Result()
    for line in stdout.splitlines():
        m = _LINT_LINE.match(line)
        if m:
            res.failing.add(f"{m.group(3)}:{m.group(1)}")
    m = _LINT_SCANNED.search(stderr)
    res.ran = int(m.group(1)) if m else 0
    return res


#: Seconds one suite's run may take, base or branch, when the base config names none.
#: The gate is mandatory in every pipeline (BR-6), so a stuck test must end the run,
#: not stall it: a suite out of time is an error naming it, never a pass (BR-3).
DEFAULT_SUITE_TIMEOUT = 3600

#: When the suite running now must end (``time.monotonic()``); set by ``run_suite``.
_deadline = None


class SuiteTimeout(Exception):
    """The running suite used up its time."""


def _run(cmd, cwd, env=None):
    """Run a command; return (rc, stdout, stderr), or raise OSError or SuiteTimeout.

    The command runs in its own process group, and the whole group is killed when the
    suite's time is up, so a child that keeps the pipes open cannot hold the run.
    """
    timeout = None
    if _deadline is not None:
        timeout = _deadline - time.monotonic()
        if timeout <= 0:
            raise SuiteTimeout()
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.communicate()
        raise SuiteTimeout()
    return proc.returncode, out, err


def suite_timeout(suite):
    """The suite's time budget in seconds (``tests.suites.<name>.timeout``, ``tests.timeout``)."""
    return suite.get("timeout") or DEFAULT_SUITE_TIMEOUT


def run_suite(root, suite, selectors):
    """Run ``selectors`` of ``suite`` within its time budget; out of time is an error."""
    global _deadline
    limit = suite_timeout(suite)
    _deadline = time.monotonic() + limit
    try:
        return runner_of(suite)["run"](root, suite, selectors)
    except SuiteTimeout:
        return Result(error=f"suite {suite['name']} timed out after {limit}s")
    finally:
        _deadline = None


def _python():
    return shutil.which("python3") or sys.executable


def run_pytest(root, suite, selectors):
    targets = [suite["path"]] if WHOLE in selectors else sorted(selectors)
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")  # leave the tree as it was
        rc, out, _ = _run([_python(), "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider",
                           *targets], root, env=env)
    except OSError as exc:
        return Result(error=f"pytest could not start: {exc}")
    return parse_pytest(out, rc)


def _test_files(root, tests_dir, pattern):
    found = []
    base = os.path.join(root, tests_dir)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if fnmatch.fnmatch(name, pattern):
                found.append(os.path.relpath(os.path.join(dirpath, name), root))
    return found


def run_node(root, suite, selectors):
    files = _test_files(root, suite["path"], "*.test.js") if WHOLE in selectors else sorted(selectors)
    node = shutil.which("node")
    if not node:
        return Result(error="node is not on PATH")
    res = Result()
    for rel in files:
        try:
            rc, out, _ = _run([node, "--test", "--test-reporter=tap", rel], root)
        except OSError as exc:
            return Result(error=f"node could not start: {exc}")
        one = parse_tap(out, rel)
        if rc != 0 and not one.failing:
            one.failing.add(f"{rel}::<node exit {rc}>")
            one.ran += 1
        res.merge(one)
    return res


def run_run_sh(root, suite, selectors):
    tests_dir = os.path.join(root, suite["path"])
    if WHOLE in selectors:
        try:
            rc, out, _ = _run(["sh", os.path.join(tests_dir, "run.sh")], root)
        except OSError as exc:
            return Result(error=f"run.sh could not start: {exc}")
        return parse_run_sh(out, rc=rc)
    env = dict(os.environ)
    for name in RUN_SH_UNSET:
        env.pop(name, None)
    res = Result()
    for shell in RUN_SH_SHELLS:
        if not shutil.which(shell):
            continue
        for harness in sorted(selectors):
            env["ADLC_TEST_SHELL"] = shell
            try:
                rc, out, _ = _run([shell, os.path.join(tests_dir, harness)], root, env=env)
            except OSError as exc:
                return Result(error=f"{shell} could not start: {exc}")
            res.merge(parse_run_sh(out, shell=shell, harness=harness, rc=rc))
    return res


def run_lint(root, suite, selectors):
    try:
        rc, out, err = _run([_python(), os.path.join(suite["path"], "check.py"), "--root", "."], root)
    except OSError as exc:
        return Result(error=f"lint-skills could not start: {exc}")
    res = parse_lint(out, err)
    if rc not in (0,) and not res.failing and res.ran:
        res.failing.add(f"<lint-skills exit {rc}>")
    return res


def run_command(root, suite, selectors):
    cmd = suite.get("command") or ""
    if not cmd:
        return Result(error=f"suite {suite['name']} has no command")
    try:
        rc, _, _ = _run(["/bin/sh", "-c", cmd], root)
    except OSError as exc:
        return Result(error=f"command could not start: {exc}")
    if rc == 0:
        return Result(passing={suite["name"]}, ran=1)
    return Result(failing={suite["name"]}, ran=1)


#: The one place that knows each runner (BR-8): how it runs a selection, which
#: file names are its test files, and whether it has per-test IDs.
RUNNERS = {
    "pytest": {"run": run_pytest, "test_glob": "test_*.py", "names": ("test_{stem}.py", "test_{stem}_*.py"), "per_test": True},
    "node-test": {"run": run_node, "test_glob": "*.test.js", "names": ("{stem}.test.js",), "per_test": True},
    "run-sh": {"run": run_run_sh, "test_glob": "*.test.sh", "names": ("{stem}.test.sh",), "per_test": True},
    "lint-skills": {"run": run_lint, "test_glob": None, "names": (), "per_test": True},
    "command": {"run": run_command, "test_glob": None, "names": (), "per_test": False},
}


def runner_of(suite):
    return RUNNERS.get(suite.get("runner")) or RUNNERS["command"]


# ---------------------------------------------------------------------------
# Suites: discovery in the tree, config at the base (BR-4, ADR-5)
# ---------------------------------------------------------------------------

def discover_suites(root):
    """``{name: suite}`` found in the tree under check by the naming conventions."""
    suites = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        if os.path.basename(dirpath) != "tests" or rel == ".":
            continue
        parent = os.path.dirname(rel) or "."
        kind = None
        if "run.sh" in filenames:
            kind = "run-sh"
        elif any(fnmatch.fnmatch(f, "test_*.py") for f in filenames):
            kind = "pytest"
        elif any(fnmatch.fnmatch(f, "*.test.js") for f in filenames):
            kind = "node-test"
        if kind:
            suites[parent] = {"name": parent, "runner": kind, "path": rel}
            dirnames[:] = []  # everything below belongs to this suite
    if os.path.isfile(os.path.join(root, "tools", "lint-skills", "check.py")):
        suites["lint-skills"] = {"name": "lint-skills", "runner": "lint-skills", "path": "tools/lint-skills"}
    return suites


def read_base_config(root, base_sha):
    """The ``tests`` block of ``.adlc/config.yml`` at ``base_sha`` (``{}`` when absent).

    Read with ``git show``, never from the disk: a branch cannot map its own changes
    away from tests or redefine its gate (ADR-5).
    """
    if not base_sha:
        return {}
    rc, text = _git(root, "show", f"{base_sha}:{CONFIG_RELPATH}")
    if rc != 0:
        return {}
    try:
        data = harness_yaml.loads(text, CONFIG_RELPATH)
    except harness_yaml.YamlError as exc:
        raise UsageError(f"{CONFIG_RELPATH} at {base_sha[:12]} does not parse: {exc}")
    tests = data.get("tests") if isinstance(data, dict) else None
    return tests if isinstance(tests, dict) else {}


def suites_for(root, config):
    """Discovered suites, extended or replaced by ``tests.suites`` from the base config."""
    suites = discover_suites(root)
    default = _timeout_of(config.get("timeout"), "tests.timeout") or DEFAULT_SUITE_TIMEOUT
    declared = config.get("suites")
    if isinstance(declared, dict):
        for name, spec in declared.items():
            if not isinstance(spec, dict):
                raise UsageError(f"tests.suites.{name} must be a mapping")
            if str(spec.get("skip", "")).lower() == "true":
                suites.pop(name, None)
                continue
            if set(spec) == {"timeout"} and name in suites:
                # Only a budget: the discovered suite keeps its runner and path.
                suites[name]["timeout"] = _timeout_of(spec["timeout"], f"tests.suites.{name}.timeout")
                continue
            suite = {"name": name, "runner": str(spec.get("runner", "command")),
                     "path": str(spec.get("path", "")), "command": str(spec.get("command", ""))}
            if suite["runner"] not in RUNNERS:
                suite["runner"] = "command"  # BR-8: unknown runner → whole-suite pass/fail
            if suite["runner"] != "command" and not suite["path"]:
                raise UsageError(f"tests.suites.{name} needs a path for runner {suite['runner']}")
            suite["timeout"] = _timeout_of(spec.get("timeout"), f"tests.suites.{name}.timeout")
            suites[name] = suite
    for suite in suites.values():
        suite["timeout"] = suite.get("timeout") or default
    return suites


def _timeout_of(value, where):
    """A positive whole number of seconds, or None when unset."""
    if value is None or value == "":
        return None
    try:
        secs = int(str(value))
    except ValueError:
        secs = 0
    if secs <= 0:
        raise UsageError(f"{where} must be a positive whole number of seconds")
    return secs


# ---------------------------------------------------------------------------
# TestMap and selection (BR-4)
# ---------------------------------------------------------------------------

def _norm(stem):
    return stem.replace("-", "_").lower()


def _under(path, directory):
    return directory not in ("", ".") and (path == directory or path.startswith(directory.rstrip("/") + "/"))


def _selector_for(suite, path):
    """The selector a test file is run by: its path, or a run-sh harness's name."""
    return os.path.basename(path) if suite["runner"] == "run-sh" else path


def _selector_exists(root, suite, selector):
    if selector == WHOLE:
        return True
    if suite["runner"] == "run-sh":
        return os.path.isfile(os.path.join(root, suite["path"], selector))
    return os.path.isfile(os.path.join(root, selector))


def _named_tests(root, suite, stem):
    """Test files in ``suite`` named after module ``stem`` (``-`` and ``_`` are one)."""
    runner = runner_of(suite)
    want = _norm(stem)
    found = []
    tests_dir = os.path.join(root, suite["path"])
    if not os.path.isdir(tests_dir):
        return found
    for name in sorted(os.listdir(tests_dir)):
        for pattern in runner["names"]:
            if fnmatch.fnmatch(_norm(name), pattern.format(stem=want)):
                found.append(os.path.join(suite["path"], name))
                break
    return found


def _map_entries(config):
    entries = config.get("map")
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise UsageError("tests.map must be a list")
    out = []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or "path" not in entry or "select" not in entry:
            raise UsageError(f"tests.map[{i}] needs path and select")
        select = entry["select"]
        if isinstance(select, str):
            select = [select]
        targets = [str(s) for s in select]
        for target in targets:
            sel = target.partition(":")[2]
            if sel.startswith("/") or ".." in sel.split("/"):
                raise UsageError(f"tests.map[{i}] selector {target!r} must be a path inside the repository")
        out.append((str(entry["path"]), targets))
    return out


def select(root, suites, config, changed, full=False):
    """``(selection, unmapped)``: ``{suite: set(selectors)}`` and the uncovered paths.

    ``changed`` is ``[(path, deleted)]``, or None when there is no base to diff
    against, which selects every suite whole. A path no rule covers selects every
    suite whole (BR-4). A selector naming a test file absent from the tree is dropped,
    and a suite a changed path maps to that is left with nothing runs whole.
    """
    if full or changed is None:
        return {name: {WHOLE} for name in suites}, []
    selection = {name: set() for name in suites}
    mapped = set()
    unmapped = []
    entries = _map_entries(config)
    for path, deleted in changed:
        covered = False
        for glob, targets in entries:
            if fnmatch.fnmatch(path, glob):
                covered = True
                for target in targets:
                    name, _, sel = target.partition(":")
                    if name in suites:
                        mapped.add(name)
                        selection[name].add(sel or WHOLE)
        for name, suite in suites.items():
            runner = runner_of(suite)
            if not runner["test_glob"] or not suite.get("path"):
                continue
            tests_dir = suite["path"]
            if _under(path, tests_dir):
                covered = True
                mapped.add(name)
                base = os.path.basename(path)
                is_test = fnmatch.fnmatch(base, runner["test_glob"]) and (
                    suite["runner"] != "run-sh" or os.path.dirname(path) == tests_dir)
                if is_test:
                    if not deleted:
                        selection[name].add(_selector_for(suite, path))
                else:
                    selection[name].add(WHOLE)  # a helper, conftest or fixture: the whole suite
                continue
            if os.path.dirname(path) == (os.path.dirname(tests_dir) or "."):
                stem = os.path.basename(path).split(".", 1)[0]
                named = _named_tests(root, suite, stem) if stem else []
                if named:
                    covered = True
                    mapped.add(name)
                    selection[name].update(_selector_for(suite, t) for t in named)
                elif deleted:
                    covered = True  # a deleted module with no test left selects nothing (BR-4)
                    mapped.add(name)
        if not covered:
            unmapped.append(path)
    if unmapped:
        return {name: {WHOLE} for name in suites}, unmapped
    for name, suite in suites.items():
        if WHOLE in selection[name]:
            selection[name] = {WHOLE}
            continue
        selection[name] = {s for s in selection[name] if _selector_exists(root, suite, s)}
        if name in mapped and not selection[name]:
            selection[name] = {WHOLE}
    for name, suite in suites.items():
        if suite["runner"] == "lint-skills":
            selection[name] = {WHOLE}  # cheap, always run, covers no path (LESSON-742)
    return {n: s for n, s in selection.items() if s}, []



# ---------------------------------------------------------------------------
# The baseline cache (BR-1, BR-10)
# ---------------------------------------------------------------------------

#: The engine's own files. Their hash is part of every cache key, read from the
#: copy that runs, so an engine change never reads an older engine's baseline.
TOOL_FILES = ("test_baseline.py", "harness_yaml.py", "adlc_home.py")
LOCK_STALE_S = 1800
LOCK_WAIT_S = 120


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tool_sha():
    """SHA-256 over the running engine's own files."""
    digest = hashlib.sha256()
    for name in TOOL_FILES:
        with open(os.path.join(HERE, name), "rb") as fh:
            digest.update(name.encode() + b"\0" + fh.read() + b"\0")
    return digest.hexdigest()


def cache_path(base_sha, tsha):
    """``<ADLC_HOME>/cache/test-baselines/<baseSha>-<toolSha[:16]>.json``: outside every working copy."""
    return os.path.join(adlc_home.adlc_home(), "cache", "test-baselines", f"{base_sha}-{tsha[:16]}.json")


def load_cache(path, base_sha, tsha):
    """The cached record, or a new empty one (an unreadable file is rebuilt, never trusted)."""
    empty = {"baseSha": base_sha, "toolSha": tsha, "suites": {}}
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return empty
    if (not isinstance(rec, dict) or rec.get("baseSha") != base_sha or rec.get("toolSha") != tsha
            or not isinstance(rec.get("suites"), dict)):
        return empty
    return rec


def missing(entry, runner, selectors):
    """The selectors an entry does not cover: a test outside them is never read as passing at base."""
    if not isinstance(entry, dict) or entry.get("runner") != runner:
        return set(selectors)
    covered = set(entry.get("covered") or ())
    if WHOLE in covered:
        return set()
    if WHOLE in selectors:
        return {WHOLE}
    return set(selectors) - covered


def merge_entry(entry, runner, selectors, result):
    """An entry covering ``selectors`` too. Coverage and failures only grow, except that a
    whole-suite build replaces a partial one, which it contains."""
    fresh = {"runner": runner, "covered": sorted(selectors), "failing": sorted(result.failing),
             "ran": result.ran, "builtAt": _now()}
    if WHOLE in selectors or not isinstance(entry, dict) or entry.get("runner") != runner:
        return fresh
    if WHOLE in (entry.get("covered") or ()):
        return entry
    return {"runner": runner,
            "covered": sorted(set(entry.get("covered") or ()) | set(selectors)),
            "failing": sorted(set(entry.get("failing") or ()) | result.failing),
            "ran": int(entry.get("ran") or 0) + result.ran, "builtAt": _now()}


def _lock(path):
    lock = path + ".lock"
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            os.mkdir(lock)
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) > LOCK_STALE_S:
                    os.rmdir(lock)
                    continue
            except OSError:
                pass
        if time.monotonic() > deadline:
            return False
        time.sleep(0.2)


def _write_json(path, data):
    """Write a temporary file beside ``path`` and rename it: a reader never sees half a file."""
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def store(path, base_sha, tsha, name, runner, selectors, result):
    """Merge one build into the cache file under its lock. False when the lock was not had."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not _lock(path):
        return False
    try:
        rec = load_cache(path, base_sha, tsha)
        rec["suites"][name] = merge_entry(rec["suites"].get(name), runner, selectors, result)
        _write_json(path, rec)
        return True
    finally:
        try:
            os.rmdir(path + ".lock")
        except OSError:
            pass


def build_at_base(root, base_sha, suite, selectors):
    """Run ``selectors`` of ``suite`` in a detached worktree at ``base_sha``, never the REQ's.

    A selector whose test file is absent at base is covered with no failures: every
    failure in it on the branch is new.
    """
    work = tempfile.mkdtemp(prefix="adlc-test-baseline-")
    rc, _ = _git(root, "worktree", "add", "--detach", "--quiet", work, base_sha)
    if rc != 0:
        shutil.rmtree(work, ignore_errors=True)
        return Result(error=f"could not check out {base_sha[:12]} in a worktree")
    try:
        if WHOLE in selectors:
            if suite.get("path") and not os.path.exists(os.path.join(work, suite["path"])):
                return Result()  # the suite is new on the branch
            present = {WHOLE}
        else:
            present = {s for s in selectors if _selector_exists(work, suite, s)}
        if not present:
            return Result()
        return run_suite(work, suite, present)
    finally:
        # Only the directory mkdtemp made above, never the REQ's worktree (fence_census
        # DECLARED_REACH names this one removal).
        _git(root, "worktree", "remove", "--force", work)
        shutil.rmtree(work, ignore_errors=True)


def ensure_baseline(root, base_sha, tsha, suites, selection):
    """``(record, built, unavailable)``: the baseline covering ``selection``, built lazily."""
    path = cache_path(base_sha, tsha)
    rec = load_cache(path, base_sha, tsha)
    built, unavailable, overlay = [], {}, {}
    for name in sorted(selection):
        suite = suites[name]
        need = missing(rec["suites"].get(name), suite["runner"], selection[name])
        if not need:
            continue
        result = build_at_base(root, base_sha, suite, need)
        if result.error:
            unavailable[name] = result.error
            continue
        built.append(name)
        if not store(path, base_sha, tsha, name, suite["runner"], need, result):
            # The lock was held too long: use this build now; the next run builds again.
            overlay[name] = merge_entry(rec["suites"].get(name), suite["runner"], need, result)
    if built:
        rec = load_cache(path, base_sha, tsha)
        rec["suites"].update(overlay)
    return rec, built, unavailable


# ---------------------------------------------------------------------------
# Diff (BR-2, BR-3, BR-8, BR-9) and the gate (BR-6, BR-11)
# ---------------------------------------------------------------------------

EXIT_PASS, EXIT_FAIL, EXIT_ERROR, EXIT_UNJUDGED = 0, 1, 2, 3
MAX_ID_LINES = 200


def diff(p):
    """Run the selection on the branch and compare it with the baseline, by exact ID."""
    root, base_sha = p["root"], p["base_sha"]
    tsha = tool_sha()
    if base_sha:
        rec, built, unavailable = ensure_baseline(root, base_sha, tsha, p["suites"], p["selection"])
    else:
        rec, built = {"suites": {}}, []
        unavailable = {name: p["base_why"] for name in p["selection"]}
    suites_out = []
    for name in sorted(p["selection"]):
        suite = p["suites"][name]
        result = run_suite(root, suite, p["selection"][name])
        row = {"name": name, "ran": result.ran, "new": set(), "fixed": set(), "still": set(),
               "unjudged": set(), "vacuous": False, "error": result.error}
        if result.error:
            row["new"] = {f"<{result.error}>"}
        elif result.ran == 0:
            row["vacuous"] = True
        elif not runner_of(suite)["per_test"]:
            row["new"] = set(result.failing)  # BR-8: a whole-suite failure is never pre-existing
        elif name in unavailable:
            row["unjudged"] = set(result.failing)
        else:
            base_failing = set((rec["suites"].get(name) or {}).get("failing") or ())
            row["new"] = result.failing - base_failing
            row["still"] = result.failing & base_failing
            row["fixed"] = base_failing & result.passing
        suites_out.append(row)
    if any(r["new"] or r["vacuous"] for r in suites_out):
        verdict, code = "fail", EXIT_FAIL
    elif any(r["unjudged"] for r in suites_out):
        verdict, code = "unjudged", EXIT_UNJUDGED
    else:
        verdict, code = "pass", EXIT_PASS
    if not base_sha:
        base_line = f"base unknown: {p['base_why']}; baseline unavailable"
    else:
        where = f"built {len(built)} suite(s)" if built else "cached"
        if unavailable:
            where += "; unavailable for " + ", ".join(
                f"{n} ({unavailable[n]})" for n in sorted(unavailable))
        base_line = f"base {base_sha[:12]} (merge-base with {p['ref']}); baseline {where}"
    lines = [base_line]
    for r in suites_out:
        lines.append(f"suite {r['name']}: ran={r['ran']} new={len(r['new'])} fixed={len(r['fixed'])} "
                     f"still={len(r['still'])}" + (f" unjudged={len(r['unjudged'])}" if r["unjudged"] else "")
                     + (" vacuous" if r["vacuous"] else ""))
    ids = []
    for kind, key in (("NEW", "new"), ("UNJUDGED", "unjudged"), ("FIXED", "fixed")):
        for r in suites_out:
            ids.extend(f"{kind} {r['name']} {tid}" for tid in sorted(r[key]))
    for r in suites_out:
        if r["vacuous"]:
            ids.append(f"VACUOUS {r['name']} ran zero tests")
    lines.extend(ids[:MAX_ID_LINES])
    if len(ids) > MAX_ID_LINES:
        lines.append(f"(+{len(ids) - MAX_ID_LINES} more)")
    new_count = sum(len(r["new"]) for r in suites_out) + sum(1 for r in suites_out if r["vacuous"])
    return {"verdict": verdict, "code": code, "lines": lines, "new": new_count}


def cmd_diff(argv):
    args = _parse("diff", argv)
    p = plan(args)
    rep = diff(p)
    print(f"tests-diff: {rep['verdict']}")
    for line in rep["lines"]:
        print(line)
    return rep["code"]


#: How many times the full-suite gate sends the run back to Step C (BR-11).
GATE_RETURNS = 2


def cmd_gate(argv):
    args = _parse("gate", argv)
    try:
        with open(args.state, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UsageError(f"the state file could not be read: {exc}")
    if not isinstance(state, dict):
        raise UsageError("the state file is not a JSON object")
    root = repo_root(args.root)
    rc, out = _git(root, "status", "--porcelain")
    if rc != 0 or out.strip():
        raise UsageError("the gate runs on the committed tree: commit every change first (LESSON-947)")
    args.full = True
    p = plan(args)
    rep = diff(p)
    record = state.get("testsGate") if isinstance(state.get("testsGate"), dict) else {}
    attempts = record.get("attempts") if isinstance(record.get("attempts"), list) else []
    failures = sum(1 for a in attempts if isinstance(a, dict) and a.get("verdict") == "fail")
    attempts.append({"at": _now(), "baseSha": p["base_sha"], "verdict": rep["verdict"],
                     "newFailures": rep["new"]})
    record["attempts"] = attempts
    state["testsGate"] = record
    _write_json(os.path.abspath(args.state), state)
    if rep["verdict"] == "pass":
        head, code = "tests-gate: pass", EXIT_PASS
    elif rep["verdict"] == "unjudged":
        head, code = ("tests-gate: test failures — no baseline to judge them; ask the operator "
                      "(solo) or end blocked (/sprint)"), EXIT_UNJUDGED
    elif failures + 1 <= GATE_RETURNS:
        head, code = f"tests-gate: back to Step C (failure {failures + 1} of {GATE_RETURNS})", EXIT_FAIL
    else:
        head, code = (f"tests-gate: test failures — the gate failed {failures + 1} times; ask the "
                      "operator (solo) or end blocked (/sprint)"), EXIT_UNJUDGED
    print(head)
    print(f"tests-diff: {rep['verdict']}")
    for line in rep["lines"]:
        print(line)
    return code


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parser(verb):
    p = argparse.ArgumentParser(prog=f"adlc tests {verb}", add_help=False)
    p.add_argument("--root", default=".")
    p.add_argument("--base", required=False)
    p.add_argument("--integration-branch", required=False)
    p.add_argument("--full", action="store_true")
    if verb == "gate":
        p.add_argument("--state", required=True)
    return p


def _parse(verb, argv):
    parser = _parser(verb)
    try:
        args, extra = parser.parse_known_args(argv)
    except SystemExit:
        raise UsageError(f"usage: adlc tests {verb} --base REF [--root DIR] [--full]")
    if extra:
        raise UsageError(f"unexpected arguments: {' '.join(extra)}")
    if args.integration_branch is not None:
        # The pipeline's fences pass the branch name whole, so a runner never splices a
        # value into a string an interpreter reads; the ref is built here.
        if args.base:
            raise UsageError("give --base or --integration-branch, not both")
        args.base = f"refs/remotes/origin/{args.integration_branch}"
    if not args.base:
        raise UsageError("--base REF or --integration-branch NAME is required")
    check_ref(args.base)
    return args


def _selection_lines(suites, selection, unmapped, limit=10):
    lines = []
    for name in sorted(selection):
        sels = selection[name]
        shown = WHOLE if WHOLE in sels else " ".join(sorted(sels))
        lines.append(f"suite {name} ({suites[name]['runner']}): {shown}")
    for path in unmapped[:limit]:
        lines.append(f"unmapped: {path}")
    if len(unmapped) > limit:
        lines.append(f"(+{len(unmapped) - limit} more unmapped paths)")
    return lines


def plan(args):
    """Resolve the root, base, config, suites, changed paths and selection."""
    root = repo_root(args.root)
    engine = os.path.realpath(HERE)
    if engine == root or engine.startswith(root.rstrip("/") + "/"):
        raise UsageError("the engine is inside the tree under check; it would judge itself — run the "
                         "installed toolkit's copy (ToolkitRoot), never the branch's (LESSON-718)")
    base_sha, why = merge_base(root, args.base)
    config = read_base_config(root, base_sha)
    suites = suites_for(root, config)
    changed = changed_paths(root, base_sha) if base_sha else None
    selection, unmapped = select(root, suites, config, changed, full=args.full)
    return {"root": root, "ref": args.base, "base_sha": base_sha, "base_why": why, "config": config,
            "suites": suites, "changed": changed, "selection": selection, "unmapped": unmapped}


def cmd_select(argv):
    args = _parse("select", argv)
    p = plan(args)
    whole = args.full or p["changed"] is None or bool(p["unmapped"])
    print(f"tests-select: {'whole' if whole else 'targeted'}")
    if p["base_sha"]:
        print(f"base {p['base_sha'][:12]} (merge-base with {args.base})")
    else:
        print(f"base unknown: {p['base_why']}; every suite runs")
    for line in _selection_lines(p["suites"], p["selection"], p["unmapped"]):
        print(line)
    return 0


VERBS = {"select": cmd_select, "diff": cmd_diff, "gate": cmd_gate}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    prefix = "tests-gate" if verb == "gate" else ("tests-select" if verb == "select" else "tests-diff")
    try:
        if verb not in VERBS:
            raise UsageError(f"usage: adlc tests <{'|'.join(VERBS)}> --base REF [--root DIR]")
        return VERBS[verb](argv[1:])
    except UsageError as exc:
        print(f"{prefix}: error")
        print(str(exc))
        return 2
    except Exception as exc:  # an error nobody planned for is never a pass
        print(f"{prefix}: error")
        print(f"{type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
