#!/usr/bin/env python3
"""innovate_gate.py — the bake-off's gate, decided by running it (REQ-741).

``/innovate`` has a neutral tester write the acceptance suite before any team
builds, and eliminates entries by code. This module is that code, and the only
toolkit code that runs a test or benchmark command (architecture ADR-1, ADR-6).
It reads ``gate-manifest.json`` at the gate commit, runs the commands it names
with no shell, parses the JUnit XML they write, and records the outcome in the
``innovate`` object of the primary-path ``pipeline-state.json``, in the shape the
architecture's "State" section fixes. It never imports ``innovate.py``: the two
modules build to that shape, and a test holds them equal (TASK-371).

Every subcommand takes ``--state <primary-path pipeline-state.json>``, which
lives in the REQ's spec directory; that directory's name locates the manifest
(``.adlc/specs/<dir>/gate-manifest.json``) and the spec in each commit.

    gate-check
        BR-10: run the gate suite on the gate worktree's ``HEAD`` and decide
        whether it is a gate. It refuses, one reason per line, when ``HEAD``
        does not descend from ``gate.base``; the diff ``base..HEAD`` touches a
        file outside the manifest, ``paths`` and ``stubs``; ``paths`` and
        ``stubs`` overlap; a listed file is missing at ``HEAD``; the manifest's
        benchmarks differ from the brief's (``shlex.split`` of each command);
        the acceptance command writes no JUnit, or JUnit that does not parse; a
        testcase has an ``<error>`` (a load, collection or setup error) or is
        skipped; an id is collected twice; the collected ids differ from the
        declared ids in either direction; a non-guard test passes; or a
        non-guard failure is not an assertion (``assertionPattern``). On a pass
        it runs the existing suite once on the gate commit and records
        ``gate.{commit, paths (the manifest added), stubs, testCount,
        manifestSha, baseline}``. Every run appends ``{round, n, at, ok,
        reasons}`` to ``gate.attempts``. The third refusal in a round prints
        the halt line; a fourth attempt in the round exits 2 and runs nothing.
        A recorded pass on the same commit is reprinted and nothing runs.
    entry-check --stance N
        BR-13, BR-14: the mechanical gate on one finished entry, in its
        worktree at its recorded ``head``. In this order, stopping at the first
        elimination (the gate does not run what changed it, LESSON-718):
        ``gate-files-changed`` (the diff against the gate commit touches a gate
        path; stubs are not gate paths), ``acceptance-failed`` (a declared id
        missing, skipped, errored or failed, the passed count not
        ``testCount``, an ``<error>``, or no JUnit), ``existing-tests-failed``
        (a test that passed at baseline fails, and fails again when the whole
        command runs once more), ``benchmark-failed`` (a non-zero exit, a
        timeout, or no number on the last stdout line). Records
        ``entries[N].{state, eliminationReason, gateResults, gateHead}``. When
        ``gateHead`` already equals ``head`` it reprints the recorded result and
        runs nothing (BR-23). Exit 0 for a surviving entry, 1 for an eliminated
        one.

Exit codes follow ``spec_attack.py``: 0 ok; 1 a refusal or an elimination, one
reason per line; 2 usage, a state file that cannot be read or written, or a
step out of order.

The manifest (ADR-6) is read with ``git cat-file`` at a commit, never from a
worktree's file (LESSON-718). Commands are argv lists run with
``subprocess.run(..., shell=False)``; the one element holding ``{junit}`` gets a
path under a fresh ``tempfile.mkdtemp()`` directory outside every worktree,
removed after the run. JUnit over 16 MiB, or holding ``<!DOCTYPE`` or
``<!ENTITY``, is refused before it is parsed. Text a suite wrote (failure
messages) is redacted and cut before it is printed.

Stdlib only, and importable by path with nothing on ``sys.path``. It loads
``run_outcome.py`` beside it by path, and every state write goes through
``run_outcome._update`` before anything is printed.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def _sibling(name):
    """``tools/delegate/<name>.py``, loaded by path, never by ``import``, so
    nothing on ``sys.path`` can shadow it (``cross_family._load_sibling``'s
    reason)."""
    # One of the by-path loaders, kept alike: cross_family._load_sibling,
    # _machine_config._model_family, run_outcome._sibling, arbiter._sibling,
    # spec_attack._sibling, innovate._sibling, innovate_gate._sibling and
    # tools/adlc/harness_adapter.py's model_families. A fix to how one loads (or
    # fails to) belongs in all eight.
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location("adlc_innovate_gate_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RO = _sibling("run_outcome")

# --- vocabularies ------------------------------------------------------------

#: The state key ``innovate.py`` owns; this module writes ``gate`` and ``entries``.
KEY = "innovate"
MANIFEST_NAME = "gate-manifest.json"
#: The manifest's top-level keys (ADR-6), the contract ``agents/tester.md`` names.
MANIFEST_KEYS = ("version", "acceptance", "existingWhy", "existing", "benchmarks", "paths",
                 "stubs", "untestable")
ACCEPTANCE_KEYS = ("command", "timeoutSeconds", "assertionPattern", "tests")
TEST_KEYS = ("id", "rule", "guard")
EXISTING_KEYS = ("command", "timeoutSeconds")
BENCHMARK_KEYS = ("name", "command", "timeoutSeconds")
UNTESTABLE_KEYS = ("rule", "why")
MANIFEST_VERSION = 1
#: A testcase's status, from its child element.
STATUSES = ("passed", "failed", "errored", "skipped")
#: The reasons this module eliminates with, in the order they are tried.
ENTRY_REASONS = ("gate-files-changed", "acceptance-failed", "existing-tests-failed",
                 "benchmark-failed")
DEFAULT_ASSERTION_PATTERN = r"^(assert\b|AssertionError\b)"
DEFAULT_TIMEOUT = 1800
MAX_TIMEOUT = 7200
MAX_JUNIT_BYTES = 16 * 1024 * 1024
ATTEMPTS_PER_ROUND = 3
JUNIT_TOKEN = "{junit}"
GIT_TIMEOUT = 120
HALT_LINE = "gate refused %d times in round %d: halt for the operator"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

_SHA_RE = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
#: innovate.py's STANCE_RE, RESERVED_STANCES and _SPEC_DIR_RE, written again because
#: this module never imports innovate.py; test_innovate_mirror_parity holds them equal.
_STANCE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_RESERVED_STANCES = ("gate",)
_SPEC_DIR_RE = re.compile(r"^(REQ-[0-9]{3,6})(?:-([A-Za-z0-9][A-Za-z0-9._-]*))?$")
_PATH_RE = re.compile(r"[A-Za-z0-9._@+-][A-Za-z0-9._@+/-]{0,299}")
_RULE_RE = re.compile(r"[A-Z]{1,8}-[0-9]{1,5}")
_BENCH_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_NUMBER_RE = re.compile(r"[-+]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][-+]?[0-9]+)?")
_INTEGER_RE = re.compile(r"[-+]?[0-9]{1,18}")
_PRINTABLE_OUTSIDE = re.compile(r"[^\x20-\x7e]")
#: How a duplicate id's statuses merge in an entry's run: the worst one wins.
_WORST = {"errored": 3, "failed": 2, "skipped": 1, "passed": 0}
assert set(_WORST) == set(STATUSES)
TEXT_LIMIT = 200


class UsageError(Exception):
    """A bad argument, an unreadable state or a step out of order (rc 2)."""


class GitError(UsageError):
    """A git read that failed."""


class JunitError(Exception):
    """JUnit that was not written, is too large, is unsafe, or does not parse."""


class ManifestError(Exception):
    """A manifest that cannot be read or fails the contract; ``reasons`` lists why."""

    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


def _out(line):
    """Every stdout line goes through here, after the state write."""
    print(line)


def _clip(text):
    """Text a suite or the tester wrote, fit to print: first line, redacted,
    printable ASCII, cut to :data:`TEXT_LIMIT`."""
    if not isinstance(text, str):
        return ""
    line = text.strip().splitlines()[0] if text.strip() else ""
    line = _PRINTABLE_OUTSIDE.sub(" ", RO.redact(line)).strip()
    return RO.redact(line[:TEXT_LIMIT].rstrip())


def _iso_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- git ---------------------------------------------------------------------

def _git(cwd, *args, check=True):
    """``git -C <cwd> <args>``: an argv list, no shell. Returns the process.

    Replace refs are ignored: linked worktrees share ``refs/replace/``, so an entry could
    otherwise make the gate commit read as its own bytes (ADR-6)."""
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0",
               GIT_GRAFT_FILE=os.devnull + ".no-grafts")
    try:
        proc = subprocess.run(["git", "-C", cwd, *args], shell=False, capture_output=True,
                              timeout=GIT_TIMEOUT, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError("git %s failed: %s" % (args[0], exc))
    if check and proc.returncode != 0:
        raise GitError("git %s failed: %s" % (args[0], _clip(proc.stderr.decode("utf-8", "replace"))))
    return proc


def _head(worktree):
    return _git(worktree, "rev-parse", "--verify", "HEAD^{commit}").stdout.decode().strip()


def _unclean_paths(worktree, own=()):
    """Files that differ from ``HEAD``, and untracked files git does not ignore: a run
    there would not judge ``HEAD``, and a module left uncommitted would pass here and be
    missing from the commit that ships. ``own`` holds worktree-relative paths the toolkit
    itself writes there (a team's seeded ``pipeline-state.json``), which are left out."""
    spec = ["--", "."] + [":(exclude,literal)" + rel for rel in own]
    out = _git(worktree, "status", "--porcelain", "--untracked-files=normal", *spec).stdout
    return [line for line in out.decode("utf-8", "replace").splitlines() if line.strip()]


def _worktrees(worktree):
    out = _git(worktree, "worktree", "list", "--porcelain").stdout.decode("utf-8", "replace")
    return [line[len("worktree "):] for line in out.splitlines() if line.startswith("worktree ")]


def _blob(worktree, commit, rel):
    """The bytes of ``rel`` at ``commit``, or None when it is not a file there."""
    kind = _git(worktree, "cat-file", "-t", "%s:%s" % (commit, rel), check=False)
    if kind.returncode != 0 or kind.stdout.decode().strip() != "blob":
        return None
    return _git(worktree, "cat-file", "blob", "%s:%s" % (commit, rel)).stdout


def changed_paths(worktree, a, b):
    """Paths the diff ``a..b`` touches, renames split into a delete and an add."""
    out = _git(worktree, "diff", "--name-only", "--no-renames", "-z", a, b).stdout
    return [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p]


def _descends(worktree, base, head):
    proc = _git(worktree, "merge-base", "--is-ancestor", base, head, check=False)
    if proc.returncode not in (0, 1):
        raise GitError("git merge-base failed: %s" % _clip(proc.stderr.decode("utf-8", "replace")))
    return proc.returncode == 0


# --- the manifest ------------------------------------------------------------

def _path_ok(value):
    return (isinstance(value, str) and _PATH_RE.fullmatch(value) is not None
            and all(part not in ("", ".", "..") for part in value.split("/")))


def _timeout(section, where, problems):
    value = section.get("timeoutSeconds", DEFAULT_TIMEOUT)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        problems.append("manifest: %s.timeoutSeconds is not a positive integer" % where)
        return DEFAULT_TIMEOUT
    return min(value, MAX_TIMEOUT)


def _command(value, where, problems, junit):
    if (not isinstance(value, list) or not value or len(value) > 200
            or not all(isinstance(part, str) and part for part in value)):
        problems.append("manifest: %s.command is not a non-empty argv list of strings" % where)
        return None
    holding = [part for part in value if JUNIT_TOKEN in part]
    if junit and (len(holding) != 1 or holding[0].count(JUNIT_TOKEN) != 1):
        problems.append("manifest: %s.command must have exactly one element holding %s"
                        % (where, JUNIT_TOKEN))
        return None
    if not junit and holding:
        problems.append("manifest: %s.command takes no %s" % (where, JUNIT_TOKEN))
        return None
    return list(value)


def _unknown(section, allowed, where, problems):
    for key in sorted(set(section) - set(allowed)):
        problems.append("manifest: unknown key %s%s" % (where, _clip(str(key))))


def check_manifest(value):
    """``(manifest, problems)``: the manifest with its defaults filled in, or None,
    and every way it fails the ADR-6 contract."""
    problems = []
    if not isinstance(value, dict):
        return None, ["manifest: not a JSON object"]
    _unknown(value, MANIFEST_KEYS, "", problems)
    if value.get("version") != MANIFEST_VERSION:
        problems.append("manifest: version is not %d" % MANIFEST_VERSION)
    out = {"version": MANIFEST_VERSION}

    acceptance = value.get("acceptance")
    if not isinstance(acceptance, dict):
        problems.append("manifest: acceptance is not an object")
    else:
        _unknown(acceptance, ACCEPTANCE_KEYS, "acceptance.", problems)
        pattern = acceptance.get("assertionPattern", DEFAULT_ASSERTION_PATTERN)
        if not isinstance(pattern, str) or not pattern or len(pattern) > 500:
            problems.append("manifest: acceptance.assertionPattern is not a pattern")
            pattern = DEFAULT_ASSERTION_PATTERN
        else:
            try:
                re.compile(pattern)
            except re.error:
                problems.append("manifest: acceptance.assertionPattern does not compile")
                pattern = DEFAULT_ASSERTION_PATTERN
        tests = acceptance.get("tests")
        declared = []
        if not isinstance(tests, list) or not tests:
            problems.append("manifest: acceptance.tests is not a non-empty list")
        else:
            seen = set()
            for i, test in enumerate(tests):
                if not isinstance(test, dict) or set(test) != set(TEST_KEYS):
                    problems.append("manifest: acceptance.tests[%d] is not {id, rule, guard}" % i)
                    continue
                tid, rule, guard = test["id"], test["rule"], test["guard"]
                if not isinstance(tid, str) or not tid or len(tid) > 500 or "\n" in tid:
                    problems.append("manifest: acceptance.tests[%d].id is not a test id" % i)
                    continue
                if not isinstance(rule, str) or not _RULE_RE.fullmatch(rule):
                    problems.append("manifest: acceptance.tests[%d].rule is not a rule id" % i)
                if not isinstance(guard, bool):
                    problems.append("manifest: acceptance.tests[%d].guard is not a boolean" % i)
                if tid in seen:
                    problems.append("manifest: duplicate declared test id: %s" % _clip(tid))
                seen.add(tid)
                declared.append({"id": tid, "rule": rule, "guard": guard is True})
        out["acceptance"] = {
            "command": _command(acceptance.get("command"), "acceptance", problems, True),
            "timeoutSeconds": _timeout(acceptance, "acceptance", problems),
            "assertionPattern": pattern,
            "tests": declared,
        }

    existing = value.get("existing", "absent")
    if existing == "absent":
        problems.append("manifest: existing is missing (an object, or null with existingWhy)")
        existing = None
    why = value.get("existingWhy")
    if existing is None:
        if not isinstance(why, str) or not why.strip():
            problems.append("manifest: existing is null but existingWhy gives no reason")
        out["existing"] = None
        out["existingWhy"] = why if isinstance(why, str) else ""
    elif not isinstance(existing, dict):
        problems.append("manifest: existing is neither an object nor null")
        out["existing"] = None
    else:
        _unknown(existing, EXISTING_KEYS, "existing.", problems)
        out["existing"] = {"command": _command(existing.get("command"), "existing", problems, True),
                           "timeoutSeconds": _timeout(existing, "existing", problems)}

    benchmarks = value.get("benchmarks", [])
    out["benchmarks"] = []
    if not isinstance(benchmarks, list):
        problems.append("manifest: benchmarks is not a list")
    else:
        names = set()
        for i, bench in enumerate(benchmarks):
            if not isinstance(bench, dict):
                problems.append("manifest: benchmarks[%d] is not an object" % i)
                continue
            _unknown(bench, BENCHMARK_KEYS, "benchmarks[%d]." % i, problems)
            name = bench.get("name")
            if not isinstance(name, str) or not _BENCH_NAME_RE.fullmatch(name):
                problems.append("manifest: benchmarks[%d].name is not a benchmark name" % i)
                continue
            if name in names:
                problems.append("manifest: duplicate benchmark name: %s" % name)
            names.add(name)
            out["benchmarks"].append({
                "name": name,
                "command": _command(bench.get("command"), "benchmarks[%d]" % i, problems, False),
                "timeoutSeconds": _timeout(bench, "benchmarks[%d]" % i, problems),
            })

    for key in ("paths", "stubs"):
        listed = value.get(key)
        if not isinstance(listed, list) or (key == "paths" and not listed):
            problems.append("manifest: %s is not a %slist of paths"
                            % (key, "non-empty " if key == "paths" else ""))
            out[key] = []
            continue
        bad = [p for p in listed if not _path_ok(p)]
        for p in bad:
            problems.append("manifest: %s holds a path outside the charset: %s" % (key, _clip(str(p))))
        out[key] = list(dict.fromkeys(p for p in listed if _path_ok(p)))

    untestable = value.get("untestable", [])
    out["untestable"] = []
    if not isinstance(untestable, list):
        problems.append("manifest: untestable is not a list")
    else:
        for i, item in enumerate(untestable):
            if (not isinstance(item, dict) or set(item) != set(UNTESTABLE_KEYS)
                    or not isinstance(item["rule"], str) or not _RULE_RE.fullmatch(item["rule"])
                    or not isinstance(item["why"], str) or not item["why"].strip()):
                problems.append("manifest: untestable[%d] is not {rule, why}" % i)
                continue
            out["untestable"].append({"rule": item["rule"], "why": item["why"]})
    return (None if problems else out), problems


def manifest_rel(spec_dir):
    return spec_dir.rstrip("/") + "/" + MANIFEST_NAME


def load_manifest(worktree, commit, spec_dir):
    """``(manifest, sha256)`` of ``<spec_dir>/gate-manifest.json`` at ``commit``,
    read with ``git cat-file`` and never from a worktree's file (LESSON-718).
    Raises :class:`ManifestError` with every reason it fails the contract."""
    if not isinstance(commit, str) or not _SHA_RE.fullmatch(commit):
        raise UsageError("not a commit id: %s" % _clip(str(commit)))
    rel = manifest_rel(spec_dir)
    if not _path_ok(rel):
        raise UsageError("not a spec directory: %s" % _clip(spec_dir))
    raw = _blob(worktree, commit, rel)
    if raw is None:
        raise ManifestError(["manifest: %s is not committed at %s" % (rel, commit[:12])])
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ManifestError(["manifest: %s does not parse: %s" % (rel, _clip(str(exc)))])
    manifest, problems = check_manifest(value)
    if problems:
        raise ManifestError(problems)
    return manifest, hashlib.sha256(raw).hexdigest()


# --- the brief's benchmarks --------------------------------------------------

def benchmark_problems(manifest, recorded):
    """Every way the manifest's benchmarks differ from the brief's: names, and each argv
    against ``shlex.split`` of the brief's command. ``recorded`` is the gate record's
    ``benchmarks``, which ``innovate.py prepare-gate`` reads from the brief with the one
    brief parser: this module never parses the spec itself."""
    if not (isinstance(recorded, list) and all(
            isinstance(b, dict) and isinstance(b.get("name"), str) and isinstance(b.get("command"), str)
            for b in recorded)):
        return ["the gate record holds no brief benchmarks: run innovate.py prepare-gate --recut"]
    brief = {b["name"]: b["command"] for b in recorded}
    problems = []
    declared = {b["name"]: b["command"] for b in manifest["benchmarks"]}
    for name in sorted(set(brief) - set(declared)):
        problems.append("benchmark in the brief but not the manifest: %s" % _clip(name))
    for name in sorted(set(declared) - set(brief)):
        problems.append("benchmark in the manifest but not the brief: %s" % name)
    for name in sorted(set(brief) & set(declared)):
        try:
            argv = shlex.split(brief[name])
        except ValueError:
            problems.append("benchmark %s: the brief's command does not split" % name)
            continue
        if argv != declared[name]:
            problems.append("benchmark %s: the manifest's command is not the brief's" % name)
    return problems


# --- JUnit -------------------------------------------------------------------

def parse_junit(path):
    """Parse a JUnit XML file: ``{"cases": {id: status}, "details": {id: {"type",
    "message"}}, "duplicates": [id]}``. The id is ``classname::name``, or ``name``
    when the classname is empty; the status is the child element (``failure``,
    ``error``, ``skipped``, or none). A duplicate keeps its worst status.

    Raises :class:`JunitError` for no file, more than 16 MiB, anything but UTF-8,
    ``<!DOCTYPE`` or ``<!ENTITY``, or XML that does not parse."""
    try:
        size = os.path.getsize(path)
    except OSError:
        raise JunitError("no JUnit was written")
    if size > MAX_JUNIT_BYTES:
        raise JunitError("the JUnit is larger than %d bytes" % MAX_JUNIT_BYTES)
    with open(path, "rb") as handle:
        data = handle.read(MAX_JUNIT_BYTES + 1)
    if len(data) > MAX_JUNIT_BYTES:
        raise JunitError("the JUnit is larger than %d bytes" % MAX_JUNIT_BYTES)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise JunitError("the JUnit is not UTF-8")
    if "\0" in text or text.startswith("﻿\0"):
        raise JunitError("the JUnit is not UTF-8")
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise JunitError("the JUnit holds a DOCTYPE or ENTITY declaration")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise JunitError("the JUnit does not parse: %s" % _clip(str(exc)))
    cases, details, duplicates = {}, {}, []
    for case in root.iter("testcase"):
        classname = case.get("classname") or ""
        name = case.get("name") or ""
        tid = classname + "::" + name if classname else name
        status, detail = "passed", None
        for tag, kind in (("error", "errored"), ("failure", "failed"), ("skipped", "skipped")):
            child = case.find(tag)
            if child is not None:
                status = kind
                detail = {"type": child.get("type") or "", "message": child.get("message") or ""}
                break
        if tid in cases:
            if tid not in duplicates:
                duplicates.append(tid)
            if _WORST[status] <= _WORST[cases[tid]]:
                continue
        cases[tid] = status
        if detail is not None:
            details[tid] = detail
    return {"cases": cases, "details": details, "duplicates": duplicates}


def is_assertion(detail, pattern):
    """A failure is an assertion when ``pattern`` matches its ``type`` when it has
    one, else its ``message``."""
    detail = detail or {}
    text = detail.get("type") or detail.get("message") or ""
    return re.search(pattern, text) is not None


# --- running -----------------------------------------------------------------

def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _scratch(worktree):
    """A fresh temporary directory outside every worktree of ``worktree``'s repo."""
    directory = tempfile.mkdtemp(prefix="adlc-innovate-gate-")
    roots = [worktree] + _worktrees(worktree)
    if any(_inside(directory, root) for root in roots):
        shutil.rmtree(directory, ignore_errors=True)
        raise UsageError("the temporary directory %s is inside a worktree: set TMPDIR "
                         "outside the repository" % directory)
    return directory


def _run_env():
    """The environment a suite or benchmark runs in: the caller's, with Python told to
    write no bytecode, so a run leaves no untracked ``__pycache__`` behind for the next
    clean check to refuse."""
    return dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def run_suite(command, cwd, timeout):
    """Run one suite: ``command`` with its ``{junit}`` element pointed at a fresh
    temporary file, in ``cwd``, with no shell. Returns ``{"returncode", "junit",
    "problem"}``: ``junit`` is :func:`parse_junit`'s result, or None with
    ``problem`` saying why (a timeout, a command that cannot start, no JUnit)."""
    directory = _scratch(cwd)
    try:
        path = os.path.join(directory, "junit.xml")
        argv = [part.replace(JUNIT_TOKEN, path) for part in command]
        result = {"returncode": None, "junit": None, "problem": None}
        try:
            proc = subprocess.run(argv, cwd=cwd, shell=False, timeout=timeout,
                                  capture_output=True, env=_run_env())
        except subprocess.TimeoutExpired:
            result["problem"] = "timed out after %ds" % timeout
            return result
        except OSError as exc:
            result["problem"] = "cannot run: %s" % _clip(str(exc))
            return result
        result["returncode"] = proc.returncode
        try:
            result["junit"] = parse_junit(path)
        except JunitError as exc:
            result["problem"] = str(exc)
        return result
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def benchmark_value(stdout):
    """The number on the last non-empty line of ``stdout``, or None."""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", "replace")
    lines = [line.strip() for line in (stdout or "").splitlines() if line.strip()]
    if not lines or not _NUMBER_RE.fullmatch(lines[-1]):
        return None
    value = float(lines[-1])
    if not math.isfinite(value):
        return None
    return int(lines[-1]) if _INTEGER_RE.fullmatch(lines[-1]) else value


def run_benchmark(command, cwd, timeout):
    """``(value, problem)`` for one benchmark run with no shell."""
    try:
        proc = subprocess.run(command, cwd=cwd, shell=False, timeout=timeout,
                              capture_output=True, env=_run_env())
    except subprocess.TimeoutExpired:
        return None, "timed out after %ds" % timeout
    except OSError as exc:
        return None, "cannot run: %s" % _clip(str(exc))
    if proc.returncode != 0:
        return None, "exited %d" % proc.returncode
    value = benchmark_value(proc.stdout)
    if value is None:
        return None, "printed no number on its last line"
    return value, None


# --- the record --------------------------------------------------------------

def _spec_dir(state_path):
    """``.adlc/specs/<dir>``, from the directory the primary-path state lives in."""
    name = os.path.basename(os.path.dirname(os.path.abspath(state_path)))
    if not _SPEC_DIR_RE.fullmatch(name):
        raise UsageError("the state file is not in a REQ spec directory: %s" % _clip(name))
    return ".adlc/specs/" + name


def _record(data):
    record = data.get(KEY)
    if not isinstance(record, dict):
        raise UsageError("no bake-off is recorded (state has no '%s' object)" % KEY)
    if record.get("status") != "in-progress":
        raise UsageError("the bake-off is %s, not in-progress" % _clip(str(record.get("status"))))
    return record


def _gate(record):
    gate = record.get("gate")
    if (not isinstance(gate, dict) or not isinstance(gate.get("worktree"), str)
            or not isinstance(gate.get("base"), str) or not _SHA_RE.fullmatch(gate["base"])):
        raise UsageError("no gate is prepared (innovate.gate needs worktree and base): "
                         "run innovate.py prepare-gate first")
    return gate


def _round(gate):
    value = gate.get("round", 1)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else 1


def _attempts(gate):
    attempts = gate.get("attempts", [])
    return attempts if isinstance(attempts, list) else []


def _in_round(gate):
    r = _round(gate)
    return [a for a in _attempts(gate) if isinstance(a, dict) and a.get("round") == r]


def _clean_worktree(worktree, what, own=()):
    if not os.path.isdir(worktree):
        raise UsageError("the %s worktree does not exist: %s" % (what, worktree))
    changed = _unclean_paths(worktree, own)
    if changed:
        raise UsageError("the %s worktree has uncommitted or untracked files, so a run "
                         "there would not judge HEAD: commit, discard or ignore them (%s)"
                         % (what, _clip(changed[0])))


# --- gate-check --------------------------------------------------------------

def gate_problems(worktree, head, base, spec_dir, recorded_benchmarks):
    """``(reasons, facts)`` for the gate at ``head``. ``facts`` carries what a pass
    records: the manifest, its SHA-256 and the gate paths."""
    reasons = []
    facts = {}
    try:
        manifest, sha = load_manifest(worktree, head, spec_dir)
    except ManifestError as exc:
        reasons.extend(exc.reasons)
        manifest = None
    if not _descends(worktree, base, head):
        reasons.append("HEAD %s does not descend from the gate base %s" % (head[:12], base[:12]))
    if manifest is None:
        return reasons, facts
    rel = manifest_rel(spec_dir)
    paths, stubs = manifest["paths"], manifest["stubs"]
    allowed = set(paths) | set(stubs) | {rel}
    for path in changed_paths(worktree, base, head):
        if path not in allowed:
            reasons.append("the gate commit touches a file outside the manifest, paths and "
                           "stubs: %s" % _clip(path))
    for path in sorted(set(paths) & set(stubs)):
        reasons.append("a file is both a gate path and a stub: %s" % path)
    if rel in stubs:
        reasons.append("the manifest is listed as a stub: %s" % rel)
    for path in list(paths) + list(stubs):
        if _blob(worktree, head, path) is None:
            reasons.append("a listed file is missing at HEAD: %s" % path)
    reasons.extend(benchmark_problems(manifest, recorded_benchmarks))

    acceptance = manifest["acceptance"]
    if acceptance["command"] is not None:
        run = run_suite(acceptance["command"], worktree, acceptance["timeoutSeconds"])
        reasons.extend(_suite_reasons(run, acceptance))
    facts.update({"manifest": manifest, "manifestSha": sha,
                  "paths": list(paths) + ([rel] if rel not in paths else [])})
    return reasons, facts


def _suite_reasons(run, acceptance):
    """BR-10's checks on the acceptance run at the gate commit."""
    if run["junit"] is None:
        return ["the acceptance suite %s" % ("wrote no JUnit" if run["problem"] == "no JUnit was written"
                                             else "failed to report: %s" % run["problem"])]
    junit = run["junit"]
    cases, details = junit["cases"], junit["details"]
    declared = {t["id"]: t for t in acceptance["tests"]}
    reasons = []
    for tid in junit["duplicates"]:
        reasons.append("a test id is collected twice: %s" % _clip(tid))
    for tid, status in cases.items():
        if status == "errored":
            reasons.append("a load, collection or setup error: %s: %s"
                           % (_clip(tid), _clip(details.get(tid, {}).get("message", ""))))
        elif status == "skipped":
            reasons.append("a test is skipped: %s" % _clip(tid))
    for tid in sorted(set(declared) - set(cases)):
        reasons.append("declared but not collected: %s" % _clip(tid))
    for tid in sorted(set(cases) - set(declared)):
        reasons.append("collected but not declared: %s" % _clip(tid))
    for tid, test in declared.items():
        if test["guard"] or tid not in cases:
            continue
        if cases[tid] == "passed":
            reasons.append("an acceptance test passes before anything is built: %s" % _clip(tid))
        elif cases[tid] == "failed" and not is_assertion(details.get(tid), acceptance["assertionPattern"]):
            detail = details.get(tid, {})
            reasons.append("an acceptance test fails with something other than an assertion: "
                           "%s: %s" % (_clip(tid), _clip(detail.get("type") or detail.get("message", ""))))
    return reasons


def _passed_ids(junit):
    return sorted(tid for tid, status in junit["cases"].items() if status == "passed")


def _gate_lines(gate, manifest):
    lines = ["gate: passed at %s" % gate["commit"]]
    guards = sum(1 for t in manifest["acceptance"]["tests"] if t["guard"]) if manifest else 0
    lines.append("gate: %d acceptance tests (%d regression guards), %d stubs, %d gate paths"
                 % (gate.get("testCount", 0), guards, len(gate.get("stubs", [])),
                    len(gate.get("paths", []))))
    baseline = gate.get("baseline")
    if isinstance(baseline, dict):
        lines.append("gate: existing suite baseline: %d of %d passed"
                     % (len(baseline.get("passed", [])), baseline.get("total", 0)))
        errored = baseline.get("errored") or []
        if errored:
            # A baseline whose run errored (a collection error stops the session) may be
            # nearly empty, and every entry then passes the existing check: say so.
            lines.append("gate: WARNING: the existing suite errored on the gate commit, so its "
                         "baseline may be incomplete: %s%s" % (_clip(errored[0]),
                         " (+%d more)" % (len(errored) - 1) if len(errored) > 1 else ""))
    else:
        why = manifest.get("existingWhy", "") if manifest else ""
        lines.append("gate: existing suite: none (%s)" % (_clip(why) or "no reason recorded"))
    for item in (manifest or {}).get("untestable", []):
        lines.append("gate: untestable %s: %s" % (item["rule"], _clip(item["why"])))
    return lines


def cmd_gate_check(args):
    spec_dir = _spec_dir(args.state)
    data = RO.read_state(args.state)
    record = _record(data)
    gate = _gate(record)
    worktree = gate["worktree"]
    if not os.path.isdir(worktree):
        raise UsageError("the gate worktree does not exist: %s" % worktree)
    head = _head(worktree)
    if gate.get("commit"):
        if gate["commit"] != head:
            raise UsageError("the gate passed at %s and its worktree's HEAD is now %s: a built "
                             "gate is never checked again" % (gate["commit"][:12], head[:12]))
        print("gate-check: already passed at this commit; printing the recorded result",
              file=sys.stderr)
        try:
            manifest, _ = load_manifest(worktree, head, spec_dir)
        except ManifestError:
            manifest = None
        for line in _gate_lines(gate, manifest):
            _out(line)
        return EXIT_OK
    round_ = _round(gate)
    if len(_in_round(gate)) >= ATTEMPTS_PER_ROUND:
        raise UsageError((HALT_LINE % (ATTEMPTS_PER_ROUND, round_)) + ": nothing was run; "
                         "answer the gate-refused halt (retry opens the next round)")
    _clean_worktree(worktree, "gate")

    reasons, facts = gate_problems(worktree, head, gate["base"], spec_dir, gate.get("benchmarks"))
    baseline = None
    manifest = facts.get("manifest")
    if not reasons and manifest["existing"] is not None:
        existing = manifest["existing"]
        run = run_suite(existing["command"], worktree, existing["timeoutSeconds"])
        if run["junit"] is None:
            reasons.append("the existing suite does not run on the gate commit: %s" % run["problem"])
        else:
            baseline = {"passed": _passed_ids(run["junit"]), "total": len(run["junit"]["cases"]),
                        "errored": _stray_errors(run["junit"]["cases"], set())}
    ok = not reasons
    result = {}

    def mutate(fresh):
        g = _gate(_record(fresh))
        if g.get("commit") or len(_in_round(g)) >= ATTEMPTS_PER_ROUND or _round(g) != round_:
            raise UsageError("the gate record changed while the suite ran: run gate-check again")
        attempts = _attempts(g)
        n = len(_in_round(g)) + 1
        attempts.append({"round": round_, "n": n, "at": _iso_now(), "ok": ok, "reasons": reasons})
        g["attempts"] = attempts
        if ok:
            g["commit"] = head
            g["paths"] = facts["paths"]
            g["stubs"] = list(manifest["stubs"])
            g["testCount"] = len(manifest["acceptance"]["tests"])
            g["manifestSha"] = facts["manifestSha"]
            if baseline is not None:
                g["baseline"] = baseline
            else:
                g.pop("baseline", None)
        result["gate"] = dict(g)
        result["n"] = n

    RO._update(args.state, mutate)
    if ok:
        for line in _gate_lines(result["gate"], manifest):
            _out(line)
        return EXIT_OK
    _out("gate refused (attempt %d of %d in round %d):" % (result["n"], ATTEMPTS_PER_ROUND, round_))
    for reason in reasons:
        _out("- %s" % reason)
    if result["n"] >= ATTEMPTS_PER_ROUND:
        _out(HALT_LINE % (result["n"], round_))
    return EXIT_FAIL


# --- entry-check -------------------------------------------------------------

def _acceptance_results(run, acceptance, test_count):
    """``(results, lines)``: ``results`` is ``{passed, total, failed}``; ``lines``
    is empty when every declared id ran and passed."""
    declared = [t["id"] for t in acceptance["tests"]]
    if run["junit"] is None:
        return ({"passed": 0, "total": test_count, "failed": declared},
                ["the acceptance suite %s" % ("wrote no JUnit" if run["problem"] == "no JUnit was written"
                                              else "failed to report: %s" % run["problem"])])
    cases, details = run["junit"]["cases"], run["junit"]["details"]
    lines = []
    failed = []
    for tid in declared:
        status = cases.get(tid)
        if status == "passed":
            continue
        failed.append(tid)
        if status is None:
            lines.append("not run (deselected or not collected): %s" % _clip(tid))
        else:
            detail = details.get(tid, {})
            lines.append("%s: %s%s" % (status, _clip(tid),
                                       (": " + _clip(detail.get("message") or detail.get("type")))
                                       if detail.get("message") or detail.get("type") else ""))
    for tid, status in cases.items():
        if status == "errored" and tid not in declared:
            lines.append("errored: %s: %s" % (_clip(tid), _clip(details.get(tid, {}).get("message", ""))))
    passed = len(declared) - len(failed)
    if passed != test_count and not lines:
        lines.append("passed %d of the gate's %d tests" % (passed, test_count))
    return {"passed": passed, "total": test_count, "failed": failed}, lines


def _stray_errors(cases, known):
    """Errored testcases the gate commit did not already have: a collection or import
    error, which pytest reports as one errored testcase named for the module before it
    stops. ``known`` is the baseline's passing ids and the ids that already errored on
    the gate commit, which are no sign of this entry breaking collection."""
    return sorted(tid for tid, status in cases.items()
                  if status == "errored" and tid not in known)


def _baseline_failing(cases, baseline, gate_errored=frozenset()):
    """The baseline-passing ids this run counts as failing: failed or errored, or, when
    the run also errored where the gate commit did not, not run at all. A collection
    error stops the session, so the tests it hid are failures, not ``missing`` (BR-14)."""
    if cases is None:
        return sorted(baseline)
    bad = ("failed", "errored")
    stray = bool(_stray_errors(cases, set(baseline) | set(gate_errored)))
    return sorted(tid for tid in baseline
                  if cases.get(tid) in bad or (stray and cases.get(tid) is None))


def _existing_results(manifest, gate, worktree):
    """``(results, lines)`` for the existing suite (AC-25): only a test that passed
    at baseline, failed here, and failed again on one rerun of the whole command
    eliminates. Missing ids are counted, never eliminated."""
    existing = manifest["existing"]
    baseline = set((gate.get("baseline") or {}).get("passed", []))
    gate_errored = set((gate.get("baseline") or {}).get("errored", []))
    first = run_suite(existing["command"], worktree, existing["timeoutSeconds"])
    cases1 = first["junit"]["cases"] if first["junit"] is not None else None
    failing = _baseline_failing(cases1, baseline, gate_errored)
    rerun = None
    if failing:
        rerun = run_suite(existing["command"], worktree, existing["timeoutSeconds"])
    cases2 = rerun["junit"]["cases"] if rerun is not None and rerun["junit"] is not None else None
    if rerun is None:
        again = []
    elif cases2 is None:
        again = list(failing)
    else:
        failing_again = set(_baseline_failing(cases2, baseline, gate_errored))
        again = [tid for tid in failing if tid in failing_again]
    seen = cases1 if cases1 is not None else (cases2 or {})
    missing = sum(1 for tid in baseline
                  if tid not in again and seen.get(tid) in (None, "skipped"))
    results = {"passed": sum(1 for s in seen.values() if s == "passed"), "failed": again,
               "missing": missing, "reran": len(failing)}
    lines = []
    if again:
        if cases2 is None:
            lines.append("the existing suite reported nothing twice: %s"
                         % ((rerun or first)["problem"] or "no JUnit"))
        else:
            for tid in _stray_errors(cases2, baseline | gate_errored):
                detail = (rerun["junit"]["details"].get(tid) or {}).get("message", "")
                lines.append("the existing suite errored outside its tests twice: %s%s"
                             % (_clip(tid), (": " + _clip(detail)) if detail else ""))
        for tid in again:
            if cases2 is not None and cases2.get(tid) is None:
                lines.append("passed on the gate commit, not run here twice: %s" % _clip(tid))
            else:
                lines.append("passed on the gate commit, failed here twice: %s" % _clip(tid))
    return results, lines


#: Files that change how a test runner runs the gate's unchanged tests. An entry may
#: need to change one, so a change is shown at the pick, never an elimination.
RUNNER_CONFIG_FILES = ("conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml",
                       "pyproject.toml", "setup.cfg", "tox.ini", "sitecustomize.py",
                       "usercustomize.py")


def judge_entry(worktree, gate, manifest, head):
    """``(state, reason, gateResults, lines)`` for one entry, in BR-13 and BR-14's
    order, stopping at the first elimination."""
    gate_paths = set(gate.get("paths") or [])
    changed = changed_paths(worktree, gate["commit"], head)
    touched = [p for p in changed if p in gate_paths]
    if touched:
        return ("eliminated", "gate-files-changed", {},
                ["changes a gate path: %s" % _clip(p) for p in touched])
    results = {}
    runner = sorted(p for p in changed if p.rsplit("/", 1)[-1] in RUNNER_CONFIG_FILES)
    if runner:
        results["runnerConfig"] = [_clip(p) for p in runner[:20]]
    acceptance = manifest["acceptance"]
    run = run_suite(acceptance["command"], worktree, acceptance["timeoutSeconds"])
    results["acceptance"], lines = _acceptance_results(run, acceptance, gate["testCount"])
    if lines:
        return "eliminated", "acceptance-failed", results, lines
    if manifest["existing"] is not None:
        results["existing"], lines = _existing_results(manifest, gate, worktree)
        if lines:
            return "eliminated", "existing-tests-failed", results, lines
    results["benchmarks"] = {}
    for bench in manifest["benchmarks"]:
        value, problem = run_benchmark(bench["command"], worktree, bench["timeoutSeconds"])
        if problem is not None:
            return ("eliminated", "benchmark-failed", results,
                    ["benchmark %s %s" % (bench["name"], problem)])
        results["benchmarks"][bench["name"]] = value
    return "surviving", None, results, []


def _entry_lines(stance, entry):
    results = entry.get("gateResults") or {}
    if entry.get("state") == "eliminated":
        head = "entry %s: eliminated: %s" % (stance, entry.get("eliminationReason"))
    else:
        head = "entry %s: surviving" % stance
    lines = [head]
    acceptance = results.get("acceptance")
    if isinstance(acceptance, dict):
        lines.append("entry %s: acceptance %d of %d passed" % (stance, acceptance.get("passed", 0),
                                                              acceptance.get("total", 0)))
    existing = results.get("existing")
    if isinstance(existing, dict):
        lines.append("entry %s: existing %d passed, %d failed twice, %d missing, %d rerun"
                     % (stance, existing.get("passed", 0), len(existing.get("failed", [])),
                        existing.get("missing", 0), existing.get("reran", 0)))
    for name, value in sorted((results.get("benchmarks") or {}).items()):
        lines.append("entry %s: benchmark %s = %s" % (stance, name, value))
    for path in results.get("runnerConfig") or []:
        lines.append("entry %s: WARNING: changes the test runner's configuration: %s" % (stance, _clip(path)))
    return lines


def cmd_entry_check(args):
    if not _STANCE_RE.fullmatch(args.stance) or args.stance in _RESERVED_STANCES:
        raise UsageError("not a stance name: %s" % _clip(args.stance))
    spec_dir = _spec_dir(args.state)
    data = RO.read_state(args.state)
    record = _record(data)
    gate = _gate(record)
    if (not gate.get("commit") or not isinstance(gate.get("testCount"), int)
            or not isinstance(gate.get("paths"), list) or not gate.get("manifestSha")):
        raise UsageError("the gate is not built (no gate.commit recorded): run gate-check first")
    entries = record.get("entries")
    entry = entries.get(args.stance) if isinstance(entries, dict) else None
    if not isinstance(entry, dict):
        raise UsageError("no entry is recorded for stance %s" % args.stance)
    head = entry.get("head")
    if head and entry.get("gateHead") == head:
        print("entry-check: already checked at this head; printing the recorded result",
              file=sys.stderr)
        for line in _entry_lines(args.stance, entry):
            _out(line)
        return EXIT_OK if entry.get("state") == "surviving" else EXIT_FAIL
    if entry.get("state") != "building" or not isinstance(head, str) or not _SHA_RE.fullmatch(head):
        raise UsageError("entry %s is not a finished build (state %s, no head): only an entry "
                         "team-done recorded as built is checked"
                         % (args.stance, _clip(str(entry.get("state")))))
    worktree = entry.get("worktree")
    if not isinstance(worktree, str) or not os.path.isdir(worktree):
        raise UsageError("the worktree of entry %s does not exist" % args.stance)
    if _head(worktree) != head:
        raise UsageError("the worktree of entry %s is not at its recorded head %s"
                         % (args.stance, head[:12]))
    own = []
    state_path = entry.get("statePath")
    if isinstance(state_path, str):
        rel = os.path.relpath(os.path.realpath(state_path), os.path.realpath(worktree))
        if not rel.startswith(".." + os.sep) and rel != ".." and not os.path.isabs(rel):
            own.append(rel.replace(os.sep, "/"))
    _clean_worktree(worktree, "entry %s" % args.stance, own)
    try:
        manifest, sha = load_manifest(worktree, gate["commit"], spec_dir)
    except ManifestError as exc:
        raise UsageError("the gate manifest no longer reads at the gate commit: %s" % exc)
    if sha != gate["manifestSha"]:
        raise UsageError("the manifest at the gate commit is not the one gate-check recorded")

    state, reason, results, detail = judge_entry(worktree, gate, manifest, head)

    def mutate(fresh):
        fresh_entry = (_record(fresh).get("entries") or {}).get(args.stance)
        if not isinstance(fresh_entry, dict) or fresh_entry.get("head") != head:
            raise UsageError("entry %s changed while it was checked: run entry-check again"
                             % args.stance)
        fresh_entry["state"] = state
        if reason is None:
            fresh_entry.pop("eliminationReason", None)
        else:
            fresh_entry["eliminationReason"] = reason
        fresh_entry["gateResults"] = results
        fresh_entry["gateHead"] = head

    data = RO._update(args.state, mutate)
    for line in _entry_lines(args.stance, data[KEY]["entries"][args.stance]):
        _out(line)
    for line in detail:
        _out("- %s" % line)
    return EXIT_OK if state == "surviving" else EXIT_FAIL


# --- CLI ---------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser():
    p = _Parser(prog="innovate_gate.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)
    sub.add_parser("gate-check", add_help=False).add_argument("--state", required=True)
    e = sub.add_parser("entry-check", add_help=False)
    e.add_argument("--state", required=True)
    e.add_argument("--stance", required=True)
    return p


COMMANDS = {
    "gate-check": cmd_gate_check,
    "entry-check": cmd_entry_check,
}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: innovate_gate.py %s --state S ..." % "|".join(COMMANDS))
        return COMMANDS[args.command](args)
    except (UsageError, RO.UsageError, RO.RunOutcomeError) as exc:
        print("innovate_gate: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
