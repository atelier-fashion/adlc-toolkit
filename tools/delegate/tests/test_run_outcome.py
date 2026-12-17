"""Tests for tools/delegate/run_outcome.py — the RunOutcome emitter (REQ-648).

The structural test validates an emitted line against the documented key list
(BR-9): every key present, every value a string (no nested object, no array),
every count a quoted decimal or ``-``, every enum in its vocabulary. The
exceptions are the optional objects, last: REQ-741's ``innovate``, REQ-740's
``adversary``, REQ-722's ``crossFamily`` and REQ-723's ``arbiter``, whose leaves are strings too (BR-13); the REQ-722 cases at the end pin its writer and its counts. The other
cases pin the derivation, the tolerance of a state file written before this REQ
(AC-4), the class tiers (BR-6), the redaction parity with emit-telemetry.sh's
sed chain (BR-1, LESSON-441) and the state writers (atomic, merge-preserving,
monotone — BR-10, BR-4).
"""

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DELEGATE_DIR = REPO_ROOT / "tools" / "delegate"
SCRIPT = DELEGATE_DIR / "run_outcome.py"

sys.path.insert(0, str(DELEGATE_DIR))
import run_outcome as RO  # noqa: E402

NOW = datetime.datetime(2026, 10, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
QUOTED_COUNT = re.compile(r"^(-|[0-9]+)\Z")


def _state(**extra):
    base = {
        "req": "REQ-648",
        "startedAt": "2026-10-29T11:00:00Z",
        "repos": {"adlc-toolkit": {
            "primary": True,
            "path": "/Users/x/GitHub/adlc-toolkit",
            "worktree": "/Users/x/GitHub/adlc-toolkit/.worktrees/REQ-648",
        }},
    }
    base.update(extra)
    return base


def _write(tmp_path, data, name="pipeline-state.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _run(*args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin,
                          capture_output=True, text=True)


def assert_structural(line):
    """BR-9: the documented key list, flat scalars, counts quoted, enums closed.

    REQ-741 puts `innovate` first among the optional keys, then REQ-740's
    `adversary`; REQ-722 appends `crossFamily` and REQ-723 `arbiter` after them, all
    last: every other key is always present and a flat string; each optional one,
    when present, is an object whose leaves are all strings (REQ-741 BR-21, REQ-740
    BR-11, REQ-722 BR-13, REQ-723 BR-14)."""
    assert "\n" not in line.strip()
    record = json.loads(line)
    assert RO.KEYS[-len(RO.OPTIONAL_KEYS):] == RO.OPTIONAL_KEYS == (
        "phaseSeconds", "phaseAgents", "panelSkips", "innovate", "adversary", "crossFamily", "arbiter")
    required = [k for k in RO.KEYS if k not in RO.OPTIONAL_KEYS]
    assert list(record)[:len(required)] == required, "every required key, in order"
    assert list(record)[len(required):] in OPTIONAL_TAILS, \
        "then the optional keys present, in order, nothing else"
    for key, value in record.items():
        if key == "phaseSeconds":
            assert_phase_seconds_shape(value)
            continue
        if key == "phaseAgents":
            assert_phase_agents_shape(value)
            continue
        if key == "panelSkips":
            assert_panel_skips_shape(value)
            continue
        if key == "innovate":
            assert_innovate_shape(value)
            continue
        if key == "adversary":
            assert_adversary_shape(value)
            continue
        if key == "crossFamily":
            assert_cross_family_shape(value)
            continue
        if key == "arbiter":
            assert_arbiter_shape(value)
            continue
        assert isinstance(value, str), f"{key} is {type(value).__name__}, not a string"
    for key in RO.COUNT_KEYS:
        assert QUOTED_COUNT.match(record[key]), f"{key}={record[key]!r} is not a quoted count"
    assert record["elapsed_s"] == "-" or record["elapsed_s"].isdigit()
    assert record["skill"] == "proceed" and record["step"] == "run-outcome"
    assert record["engine"] in RO.ENGINES
    assert record["terminal"] in RO.TERMINALS
    assert record["blocked_reason"] in RO.BLOCKED_REASONS + ("",)
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z", record["timestamp"])
    for cls in filter(None, record["finding_classes"].split(",")):
        assert RO.CLASS_RE.match(cls), cls
    return record


#: Every tail of optional keys a line may end with: any of them, in KEYS order.
OPTIONAL_TAILS = [[k for i, k in enumerate(RO.OPTIONAL_KEYS) if mask & (1 << i)]
                  for mask in range(1 << len(RO.OPTIONAL_KEYS))]
#: The `innovate` object's keys, in emission order (REQ-741 BR-21, ADR-10).
INNOVATE_KEYS = ("run", "stances", "entries", "recommendation", "pick", "match", "outcome",
                 "sizing", "proposedTeams", "confirmedTeams", "sizingAnswer")


def assert_phase_seconds_shape(obj):
    """REQ-742's `phaseSeconds`: phase-number keys in numeric order, decimal-string values."""
    assert obj and isinstance(obj, dict)
    assert list(obj) == sorted(obj, key=int) and all(k in [str(p) for p in RO.PHASES] for k in obj)
    assert all(isinstance(v, str) and v.isdigit() for v in obj.values())


def assert_phase_agents_shape(obj):
    """REQ-742's `phaseAgents`: phase-number keys, each `{agents, tokens}` of strings, no `status`."""
    assert obj and isinstance(obj, dict)
    assert list(obj) == sorted(obj, key=int) and all(k in [str(p) for p in RO.PHASES] for k in obj)
    for value in obj.values():
        assert list(value) == ["agents", "tokens"]
        assert value["agents"].isdigit() and (value["tokens"] == "-" or value["tokens"].isdigit())


def assert_panel_skips_shape(obj):
    """REQ-745's `panelSkips`: the four routable reviewers in panel order, decimal strings."""
    assert list(obj) == list(RO.ROUTABLE_AGENTS) == [
        "quality-reviewer", "architecture-reviewer", "test-auditor", "security-auditor"]
    assert all(isinstance(v, str) and v.isdigit() for v in obj.values())


#: The `adversary` object's keys, in emission order (REQ-740 BR-11).
ADVERSARY_KEYS = ("attack", "verdict", "critical", "major", "minor", "fixed", "declined", "deferred",
                  "openQuestions", "revalidations")


def assert_adversary_shape(obj):
    """The `adversary` object (REQ-740 BR-11): spec_attack.summary's keys, every leaf a
    string, the counts quoted decimals, `attack` `ran`, `skipped:<reason>` or `-`, no
    `status` key and no key that is also a top-level key name (ADR-5)."""
    sa = RO._sibling("spec_attack")
    assert isinstance(obj, dict)
    assert tuple(obj) == ADVERSARY_KEYS == sa.SUMMARY_KEYS
    assert all(isinstance(v, str) for v in obj.values()), obj
    assert obj["attack"] in ("ran", "-") + tuple("skipped:" + r for r in sa.SKIP_REASONS), obj["attack"]
    assert obj["verdict"] in sa.VERDICTS + ("-",)
    for key in ADVERSARY_KEYS[2:]:
        assert obj[key].isdigit(), (key, obj[key])
    assert "status" not in obj and not set(obj) & set(RO.KEYS)
    assert not any(c in v for v in obj.values() for c in '"{}')


def assert_innovate_shape(obj):
    """The `innovate` object (REQ-741 BR-21, ADR-10): innovate.summary's keys, every leaf a
    string with no `"`, `{` or `}`, `outcome` one of the four run outcomes or `-`, no `status`
    key and no key the line names anywhere else."""
    inn = RO._sibling("innovate")
    assert isinstance(obj, dict)
    assert tuple(obj) == INNOVATE_KEYS == inn.SUMMARY_KEYS
    assert all(isinstance(v, str) for v in obj.values()), obj
    assert obj["outcome"] in ("in-progress", "shipped", "stopped", "released", "proceed-instead", "-"), \
        obj["outcome"]
    # REQ-749 BR-11: the sizing's four fields, each a closed value or a count.
    assert obj["sizing"] in ("bake-off", "no-bake-off", "skipped", "-"), obj["sizing"]
    assert obj["sizingAnswer"] in ("keep", "apply", "edited", "proceed-instead", "-"), obj["sizingAnswer"]
    assert all(obj[k] == "-" or obj[k].isdigit() for k in ("proposedTeams", "confirmedTeams")), obj
    assert obj["match"] in inn.PICK_MATCHES + ("-",), obj["match"]
    assert obj["run"] == "-" or re.match(r"^r[0-9]+\Z", obj["run"]), obj["run"]
    assert "status" not in obj and not set(obj) & set(RO.KEYS)
    assert not set(obj) & (set(ADVERSARY_KEYS) | set(RO.CROSS_FAMILY_COUNTS) | set(RO.ARBITER_KEYS))
    assert not any(c in v for v in obj.values() for c in '"{}')


def assert_cross_family_shape(obj):
    """The `crossFamily` object: the counts as quoted decimals, then `repos`, each
    a valid repo id mapping to a closed `status` and `reason`, nothing else."""
    cf = RO._sibling("cross_family")
    assert isinstance(obj, dict)
    assert list(obj) == list(RO.CROSS_FAMILY_COUNTS) + ["repos"]
    for key in RO.CROSS_FAMILY_COUNTS:
        assert isinstance(obj[key], str) and obj[key].isdigit(), (key, obj[key])
    assert isinstance(obj["repos"], dict)
    for repo, entry in obj["repos"].items():
        assert RO.REPO_ID_RE.match(repo), repo
        assert list(entry) == ["status", "reason"]
        assert entry["status"] in cf.REVIEW_STATUSES + ("-",)
        assert entry["reason"] in cf.SKIP_REASONS + ("-",)
        assert entry["reason"] == "-" or entry["status"] == "skipped"


ARBITER_SKIPPED = re.compile(r"^(-|[12]:[a-z-]+(,[12]:[a-z-]+)*)\Z")


def assert_arbiter_shape(obj):
    """The `arbiter` object (REQ-723 BR-14): `passes` and the verdict counts as quoted
    decimals, then `skipped`, `-` or `<pass>:<reason>` items, each reason closed."""
    vocab = RO._sibling("arbiter")
    assert isinstance(obj, dict)
    assert list(obj) == list(RO.ARBITER_KEYS)
    assert RO.ARBITER_KEYS == ("passes", "upheld", "downgraded", "refuted", "cannotDecide",
                               "rejected", "skipped", "refutedClasses", "downgradedClasses")
    for key in RO.ARBITER_KEYS[:-3]:
        assert isinstance(obj[key], str) and obj[key].isdigit(), (key, obj[key])
    assert ARBITER_SKIPPED.match(obj["skipped"]), obj["skipped"]
    for key in ("refutedClasses", "downgradedClasses"):
        assert obj[key] == "-" or all(RO.CLASS_RE.match(c) for c in obj[key].split(",")), obj[key]
        assert '"' not in obj[key] and "{" not in obj[key]
    for item in filter(lambda s: s != "-", obj["skipped"].split(",")):
        assert item.split(":", 1)[1] in vocab.SKIP_REASONS + ("-",), item


# --- BR-9 / BR-1: the line --------------------------------------------------------

def test_emitted_line_is_flat_and_complete(tmp_path):
    state = _state(
        harness={"version": "5.4.0", "sha": "c013262"},
        validateAttempts={"phase1": 2, "phase3": 1},
        verify={"findings": [
            {"severity": "Major", "file": "a.py", "title": "t", "class": "unanchored-marker-regex", "fixed": True},
            {"severity": "Nit", "file": "b.md", "title": "u", "class": "LESSON-390", "fixed": False},
        ], "loops": 1},
        lessons={"acknowledged": {"ids": ["LESSON-012", "LESSON-571"]}},
        lessonsWritten=["LESSON-740"],
    )
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    assert out.stdout.count("\n") == 1
    rec = assert_structural(out.stdout)
    assert rec["req"] == "REQ-648" and rec["repo"] == "adlc-toolkit"
    assert rec["toolkit_version"] == "5.4.0" and rec["toolkit_sha"] == "c013262"
    assert rec["validate_retries"] == "1" and rec["verify_loops"] == "1"
    assert (rec["findings_critical"], rec["findings_major"], rec["findings_minor"], rec["findings_nit"]) == ("0", "1", "0", "1")
    assert rec["finding_classes"] == "unanchored-marker-regex,LESSON-390"
    assert rec["lessons_cited"] == "LESSON-012,LESSON-571"
    assert rec["lessons_written"] == "LESSON-740"
    assert rec["blocked_reason"] == ""


def test_repo_strips_worktree_suffix():
    state = _state(repos={"r": {"primary": True, "path": "/a/b/proj/.worktrees/REQ-648"}})
    assert RO.build_record(state, "merged", "solo", now=NOW)["repo"] == "proj"


def test_elapsed_spans_started_at():
    assert RO.build_record(_state(), "merged", "solo", now=NOW)["elapsed_s"] == "3600"
    assert RO.build_record(_state(startedAt="garbage"), "merged", "solo", now=NOW)["elapsed_s"] == "-"


def test_bad_terminal_or_engine_is_usage(tmp_path):
    path = str(_write(tmp_path, _state()))
    assert _run("emit", "--state", path, "--terminal", "done", "--engine", "solo").returncode == 2
    assert _run("emit", "--state", path, "--terminal", "merged", "--engine", "cloud").returncode == 2


# --- REQ-719 BR-18 / AC-14: `rejected`, the exec engine's own terminal ------------

def test_req719_rejected_is_an_exec_only_terminal(tmp_path):
    # A close-out that failed would give a merged line `close-out-failed`; a
    # rejected line keeps an empty reason whatever the state says.
    state = _state(closeOut={"status": "failed", "reason": "chore PR blocked"},
                   verify={"findings": [{"severity": "Major", "class": "a-class", "title": "t"}], "loops": 1})
    path = str(_write(tmp_path, state))
    operator_text = "not this quarter, the API is frozen"

    # must-not-fire: the exec engine writes it, one line, no reason
    out = _run("emit", "--state", path, "--terminal", "rejected", "--engine", "exec",
               "--reason", operator_text)
    assert out.returncode == 0, out.stderr
    assert out.stdout.count("\n") == 1
    rec = assert_structural(out.stdout)
    assert (rec["terminal"], rec["engine"], rec["blocked_reason"]) == ("rejected", "exec", "")
    assert operator_text not in out.stdout and "frozen" not in out.stdout
    assert rec["findings_major"] == "1" and rec["finding_classes"] == "a-class", "the run's own record is kept"
    plain = RO.build_record(_state(), "rejected", "exec", now=NOW)
    assert plain["blocked_reason"] == ""

    # every other engine: a usage error, nothing printed
    for engine in ("solo", "legacy", "workflow"):
        refused = _run("emit", "--state", path, "--terminal", "rejected", "--engine", engine)
        assert refused.returncode == 2, (engine, refused.stderr)
        assert refused.stdout == "", engine
        assert refused.stderr.startswith("run-outcome: --terminal rejected"), refused.stderr
        with pytest.raises(RO.UsageError):
            RO.build_record(state, "rejected", engine, now=NOW)

    # must-not-fire: REQ-648's four terminals stay open to every engine
    for engine in RO.ENGINES:
        for terminal in ("merged", "pr-ready", "blocked", "failed"):
            assert RO.build_record(_state(), terminal, engine, now=NOW)["terminal"] == terminal

    # through the wrapper: a refused line leaves the log byte-identical, rc 0
    wrapper = DELEGATE_DIR / "emit-run-outcome.sh"
    log = tmp_path / "logs" / "run-outcomes.log"
    log.parent.mkdir()
    log.write_text('{"earlier":"line"}\n', encoding="utf-8")
    before = log.read_bytes()
    env = dict(os.environ, ADLC_RUN_OUTCOMES_LOG=str(log))
    for engine in ("solo", "legacy", "workflow"):
        wrapped = subprocess.run(["sh", str(wrapper), "--state", path, "--terminal", "rejected",
                                  "--engine", engine], env=env, capture_output=True, text=True)
        assert wrapped.returncode == 0, wrapped.stderr
        assert any(l.startswith("run-outcome: emit failed (rc 2)")
                   for l in wrapped.stderr.splitlines()), wrapped.stderr
        assert wrapped.stdout == "", engine
        assert log.read_bytes() == before, engine
    appended = subprocess.run(["sh", str(wrapper), "--state", path, "--terminal", "rejected",
                               "--engine", "exec"], env=env, capture_output=True, text=True)
    assert appended.returncode == 0 and appended.stderr == "", appended.stderr
    added = log.read_text(encoding="utf-8").splitlines()[1:]
    assert len(added) == 1
    assert assert_structural(added[0])["terminal"] == "rejected"


# --- REQ-719 BR-19: `aborted` ---------------------------------------------------

def test_req719_aborted_is_a_reason_of_its_own(tmp_path):
    assert "aborted" in RO.BLOCKED_REASONS
    out = _run("emit", "--state", str(_write(tmp_path, _state())), "--terminal", "failed",
               "--engine", "exec", "--reason", "aborted")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert (rec["terminal"], rec["blocked_reason"]) == ("failed", "aborted")
    assert RO.normalize_blocked_reason(" Aborted ") == "aborted"
    # it takes nothing from its neighbours: those still map where they did
    assert RO.normalize_blocked_reason("other") == "other"
    assert RO.normalize_blocked_reason("lane-check") == "other"
    assert RO.normalize_blocked_reason("close-out-failed") == "close-out-failed"
    # a reason passed with a non-halt terminal is still ignored
    assert RO.build_record(_state(), "merged", "exec", reason="aborted", now=NOW)["blocked_reason"] == ""


def test_req719_aborted_from_any_other_engine_reads_other(tmp_path):
    """A session writes its own run-outcome line through a fence, with a reason token of its
    choosing. `aborted` is the exec engine's, an operator's `abort`: from `solo`, `legacy` or
    `workflow` the line is still written, and its reason reads `other`."""
    for engine in RO.ENGINES:
        for terminal in ("failed", "blocked"):
            rec = RO.build_record(_state(), terminal, engine, reason="aborted", now=NOW)
            want = "aborted" if engine == RO.REJECTED_ENGINE else "other"
            assert rec["blocked_reason"] == want, (engine, terminal)
    out = _run("emit", "--state", str(_write(tmp_path, _state())), "--terminal", "failed",
               "--engine", "solo", "--reason", "aborted")
    assert out.returncode == 0, out.stderr
    assert assert_structural(out.stdout)["blocked_reason"] == "other"


# --- REQ-719 BR-21: the workflow engine has no reject ------------------------------

def test_req719_workflow_terminal_enum_is_unchanged():
    text = (REPO_ROOT / "workflows" / "adlc-sprint.workflow.js").read_text(encoding="utf-8")
    start = text.index("const TERMINAL = {")
    match = re.search(r"state:\s*\{\s*type:\s*'string',\s*enum:\s*\[([^\]]*)\]", text[start:])
    assert match, "TERMINAL.state is no longer a string enum"
    enum = re.findall(r"'([^']*)'", match.group(1))
    assert enum == ["merged", "pr-ready", "blocked", "failed"]
    # the workflow passes TERMINAL.state verbatim, so its whole enum is accepted,
    # and the one terminal it cannot hold is the one it may not write
    assert set(enum) == set(RO.TERMINALS) - {"rejected"}
    for terminal in enum:
        assert RO.build_record(_state(), terminal, "workflow", now=NOW)["terminal"] == terminal
    with pytest.raises(RO.UsageError):
        RO.build_record(_state(), "rejected", "workflow", now=NOW)


# --- AC-4: a state file written before this REQ -----------------------------------

def test_absent_keys_emit_dash_and_zero(tmp_path):
    out = _run("emit", "--state", str(_write(tmp_path, _state())), "--terminal", "pr-ready", "--engine", "legacy")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert rec["toolkit_version"] == "-" and rec["toolkit_sha"] == "-"
    for key in RO.COUNT_KEYS:
        assert rec[key] == "0", key
    assert rec["finding_classes"] == "" and rec["lessons_cited"] == "" and rec["lessons_written"] == ""


def test_malformed_values_do_not_fail():
    state = _state(harness="not-an-object", validateAttempts={"phase1": "three", "phase3": True},
                   verify={"findings": "nope", "loops": -4}, lessons=[], lessonsWritten=7)
    rec = RO.build_record(state, "failed", "workflow", reason="phase0-no-worktree", now=NOW)
    assert rec["validate_retries"] == "0" and rec["verify_loops"] == "0"
    assert rec["toolkit_version"] == "-" and rec["blocked_reason"] == "no-worktree"


def test_missing_state_needs_req(tmp_path):
    missing = str(tmp_path / "absent.json")
    assert _run("emit", "--state", missing, "--terminal", "failed", "--engine", "workflow").returncode == 1
    out = _run("emit", "--state", missing, "--terminal", "failed", "--engine", "workflow",
               "--reason", "phase0-no-worktree", "--req", "REQ-999")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert rec["req"] == "REQ-999" and rec["repo"] == "-" and rec["blocked_reason"] == "no-worktree"


# --- AC-2 / BR-5: halts and reasons -----------------------------------------------

def test_validation_exhausted_line(tmp_path):
    state = _state(validateAttempts={"phase1": 3})
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "blocked",
               "--engine", "solo", "--reason", "validation-exhausted")
    rec = assert_structural(out.stdout)
    assert rec["terminal"] == "blocked"
    assert rec["blocked_reason"] == "validation-exhausted"
    assert rec["validate_retries"] == "2"
    assert rec["lessons_written"] == ""


def test_validate_retries_rule():
    assert RO.validate_retries({"phase1": 3}) == 2
    assert RO.validate_retries({"phase1": 1, "phase3": 1}) == 0
    assert RO.validate_retries({"phase1": 2, "phase3": 3}) == 3
    assert RO.validate_retries({"phase1": "2"}) == 1
    assert RO.validate_retries({"phase1": True, "phase3": 2.5}) == 0
    assert RO.validate_retries(None) == 0


@pytest.mark.parametrize("reason,expected", [
    ("spec-validation", "validation-exhausted"),
    ("spec-revalidation", "validation-exhausted"),  # BUG-336: Phase 1's second gate
    ("architecture-validation", "validation-exhausted"),
    ("validation-exhausted", "validation-exhausted"),
    ("reflector-questions", "reflector-questions"),
    ("merge-conflict", "merge-conflict"),
    ("needs-manual-rebase", "merge-conflict"),
    ("merge conflict — the PR could not be merged cleanly", "merge-conflict"),
    ("merge-unverified", "merge-unverified"),
    ("merge claim could not be verified via gh pr view (state != MERGED)", "merge-unverified"),
    ("phase0-no-worktree", "no-worktree"),
    ("phase8-no-pr", "no-pr"),
    ("phase8-no-repo", "setup-error"),
    ("close-out-failed", "close-out-failed"),
    ("arbiter-dispute", "arbiter-dispute"),
    ("arbiter dispute — F2 is wrong", "arbiter-dispute"),
    ("adversary-questions", "adversary-questions"),
    ("adversary questions — which roles may delete?", "adversary-questions"),
    ("adversary-findings", "adversary-findings"),
    ("adversary findings: the record does not bind", "adversary-findings"),
    ("panel-route", "panel-route"),  # REQ-745 BR-10: the Phase-6 panel check's hold
    ("panel route: adlc-toolkit security-auditor skipped by security-prose-only no longer holds",
     "panel-route"),
    ("lane-check", "other"),
    ("", ""),
])
def test_normalize_blocked_reason_maps_workflow_reasons(reason, expected):
    assert RO.normalize_blocked_reason(reason) == expected
    assert expected in RO.BLOCKED_REASONS + ("",)


def test_merged_terminal_has_empty_blocked_reason():
    """Must-not-fire: a reason passed with a non-halt terminal is ignored."""
    assert RO.build_record(_state(), "merged", "solo", reason="merge-conflict", now=NOW)["blocked_reason"] == ""
    assert RO.build_record(_state(), "pr-ready", "legacy", now=NOW)["blocked_reason"] == ""
    failed_close = _state(closeOut={"status": "failed", "reason": "chore PR blocked"})
    assert RO.build_record(failed_close, "merged", "workflow", now=NOW)["blocked_reason"] == "close-out-failed"


# --- BR-6 / AC-8 / AC-11: class and redaction -------------------------------------

def test_finding_class_tiers():
    assert RO.finding_class({"lessonId": "LESSON-390", "class": "x-y", "title": "T"}) == "LESSON-390"
    assert RO.finding_class({"class": "cross-fence-shell-state", "title": "T"}) == "cross-fence-shell-state"
    assert RO.finding_class({"class": "Task Ordering", "title": "Task ordering race"}) == "title-slug:task-ordering-race"
    assert RO.finding_class({"title": "A very long title with many words in it"}) == "title-slug:a-very-long-title-with-many"
    assert RO.finding_class({"lessonId": "LESSON-12", "class": "ok-class"}) == "ok-class"
    assert RO.finding_class({}) == "title-slug:untitled"
    assert RO.class_tier("LESSON-390") == "lesson"
    assert RO.class_tier("title-slug:a-b") == "title-slug"
    assert RO.class_tier("cross-fence-shell-state") == "reviewer"
    for c in ("task-ordering-race", "LESSON-390", "title-slug:x-y"):
        assert RO.CLASS_RE.match(c)
    for c in ("Task Ordering", "a-b-c-d-e-f-g", "LESSON-1", "title-slug:", "x_y"):
        assert not RO.CLASS_RE.match(c)


def test_class_slug_survives_redaction(tmp_path):
    state = _state(verify={"findings": [
        {"severity": "Minor", "file": "f", "title": "t", "class": "task-ordering-race-in-fixture"},
    ]})
    rec = assert_structural(_run("emit", "--state", str(_write(tmp_path, state)),
                                 "--terminal", "merged", "--engine", "solo").stdout)
    assert rec["finding_classes"] == "task-ordering-race-in-fixture"
    # Why the class is exempt from redaction and regex-validated instead (BR-6):
    # `ta` + `sk-ordering-race-in-fixture` is an `sk-` run of 20+ characters, so
    # the chain WOULD rewrite it and manufacture a false `[REDACTED]` recurrence.
    assert RO.redact("task-ordering-race-in-fixture") != "task-ordering-race-in-fixture"
    # must-not-fire: redaction leaves ordinary free-text values alone
    for benign in ("adlc-toolkit", "5.4.0", "risk-check", "plain words here"):
        assert RO.redact(benign) == benign


def test_free_text_credential_is_redacted(tmp_path):
    token = "ghp_" + "A1b2C3d4E5" * 3 + "abcdef"
    assert len(token) == 40
    state = _state(harness={"version": token, "sha": "c013262"},
                   repos={"r": {"primary": True, "path": f"/x/{token}"}})
    rec = assert_structural(_run("emit", "--state", str(_write(tmp_path, state)),
                                 "--terminal", "merged", "--engine", "solo").stdout)
    assert rec["toolkit_version"] == "[REDACTED]"
    assert rec["repo"] == "[REDACTED]"
    assert token not in json.dumps(rec)


def _sed_chain():
    """The redaction expression, read out of emit-telemetry.sh (not retyped)."""
    text = (DELEGATE_DIR / "emit-telemetry.sh").read_text(encoding="utf-8")
    match = re.search(r"sed -E '(s/.+?/\[REDACTED\]/g)'", text)
    assert match, "emit-telemetry.sh no longer carries the sed -E redaction line"
    return match.group(1)


REDACTION_FIXTURE = [
    "plain text with nothing secret",
    "key sk-" + "a" * 24 + " trailing",
    "aws AKIA" + "ABCDEFGHIJKLMNOP" + " id",
    "gh ghp_" + "x" * 36 + " token",
    "auth Bearer " + "abc.def-ghi_" * 3,
    "MOONSHOT_API_KEY=supersecretvalue rest",
    "GITHUB_TOKEN: abc123 more",
    "two sk-" + "b" * 30 + " and ghp_" + "y" * 40,
    "class task-ordering-race-in-fixture stays",
]


@pytest.mark.skipif(shutil.which("sed") is None, reason="sed not installed")
def test_redaction_parity_with_emit_telemetry_sed_chain():
    expr = _sed_chain()
    for sample in REDACTION_FIXTURE:
        sed = subprocess.run(["sed", "-E", expr], input=sample, capture_output=True, text=True)
        assert sed.returncode == 0, sed.stderr
        assert RO.redact(sample) == sed.stdout.rstrip("\n"), sample


# --- AC-1 / BR-10: the harness stamp ----------------------------------------------

def _git_repo(path, version="9.9.9"):
    path.mkdir()
    (path / "VERSION").write_text(version + "\n", encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e")
    for cmd in (["init", "-q"], ["add", "VERSION"], ["commit", "-q", "-m", "v"]):
        subprocess.run(["git", "-C", str(path), *cmd], check=True, env=env, capture_output=True)
    sha = subprocess.run(["git", "-C", str(path), "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return sha


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_record_harness_written_once(tmp_path):
    root = tmp_path / "toolkit"
    sha = _git_repo(root)
    state = _write(tmp_path, _state())
    out = _run("record-harness", "--state", str(state), "--toolkit-root", str(root))
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == f"harness: 9.9.9 {sha}"
    data = json.loads(state.read_text())
    assert data["harness"] == {"version": "9.9.9", "sha": sha}
    assert data["req"] == "REQ-648" and "repos" in data, "other keys survive"
    # never re-read: a later call against a different toolkit keeps the first stamp
    other = tmp_path / "other"
    _git_repo(other, version="1.0.0")
    _run("record-harness", "--state", str(state), "--toolkit-root", str(other))
    assert json.loads(state.read_text())["harness"] == {"version": "9.9.9", "sha": sha}


def test_record_harness_plugin_cache_has_no_sha(tmp_path):
    """The plugin cache copy has VERSION and no .git: sha is '-'."""
    root = tmp_path / "cache"
    root.mkdir()
    (root / "VERSION").write_text("5.4.0\n", encoding="utf-8")
    state = _write(tmp_path, _state())
    assert _run("record-harness", "--state", str(state), "--toolkit-root", str(root)).returncode == 0
    harness = json.loads(state.read_text())["harness"]
    assert harness["version"] == "5.4.0"
    assert harness["sha"] == "-"
    missing = _write(tmp_path, _state(), name="b.json")
    _run("record-harness", "--state", str(missing), "--toolkit-root", str(tmp_path / "nowhere"))
    assert json.loads(missing.read_text())["harness"] == {"version": "-", "sha": "-"}


def test_bug289_a_stamp_with_no_state_file_writes_nothing_and_says_what_to_do(tmp_path):
    """BUG-289: an exec session stamped the harness before Step 0's lessons fence had created
    the state file, and read the bare `state file not found` as a failed setup. The stamp
    still creates nothing, because the file's first writer decides fresh or resume, and its
    one line now says the file is not there yet, that this is no blocker, and which fence
    creates it. Through the wrapper the status is 0 and the second line says to carry on."""
    root = tmp_path / "cache"
    root.mkdir()
    (root / "VERSION").write_text("5.4.0\n", encoding="utf-8")
    spec_dir = tmp_path / "spec"
    spec_dir.mkdir()
    state = spec_dir / "pipeline-state.json"
    for mode in ([], ["--fresh"]):
        out = _run("record-harness", "--state", str(state), "--toolkit-root", str(root), *mode)
        assert out.returncode == 1 and out.stdout == "", (mode, out.stdout)
        [line] = out.stderr.splitlines()
        assert line.startswith(f"run-outcome: state file not found: {state} ("), line
        assert "not a blocker" in line and "Step 0's lessons fence creates this file" in line
        assert "run it, then this one again" in line
        assert list(spec_dir.iterdir()) == [], "the stamp creates no file"
    wrapper = DELEGATE_DIR / "emit-run-outcome.sh"
    wrapped = subprocess.run(["sh", str(wrapper), "record-harness", "--state", str(state),
                              "--toolkit-root", str(root), "--fresh"],
                             capture_output=True, text=True)
    assert wrapped.returncode == 0 and wrapped.stdout == ""
    first, second = wrapped.stderr.splitlines()
    assert first.startswith("run-outcome: state file not found: ") and "not a blocker" in first
    assert second == ("run-outcome: record-harness failed (rc 1) — state not updated; "
                      "telemetry never halts the pipeline, so carry on")
    assert list(spec_dir.iterdir()) == []
    # must-not-fire: once the file exists the same call stamps it and prints neither line.
    state.write_text(json.dumps({"lessons": {"step0": {"lessons": []}}}), encoding="utf-8")
    wrapped = subprocess.run(["sh", str(wrapper), "record-harness", "--state", str(state),
                              "--toolkit-root", str(root), "--fresh"],
                             capture_output=True, text=True)
    assert wrapped.returncode == 0 and wrapped.stderr == "", wrapped.stderr
    assert wrapped.stdout.strip() == "harness: 5.4.0 -"
    data = json.loads(state.read_text())
    assert data["harness"] == {"version": "5.4.0", "sha": "-"}
    assert data["lessons"] == {"step0": {"lessons": []}}, "the lessons fence's key survives"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_toolkit_sha_comes_from_state_not_disk(tmp_path):
    """AC-1: the line carries the Step-0 sha even after the clone moved on."""
    root = tmp_path / "toolkit"
    first = _git_repo(root)
    state = _write(tmp_path, _state())
    _run("record-harness", "--state", str(state), "--toolkit-root", str(root))
    (root / "VERSION").write_text("9.9.10\n", encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e")
    subprocess.run(["git", "-C", str(root), "commit", "-qam", "pull"], check=True, env=env, capture_output=True)
    rec = assert_structural(_run("emit", "--state", str(state), "--terminal", "merged", "--engine", "solo").stdout)
    assert rec["toolkit_sha"] == first and rec["toolkit_version"] == "9.9.9"


# --- validateAttempts --------------------------------------------------------------

def test_record_validate_is_monotone(tmp_path):
    state = _write(tmp_path, _state(notes=["keep me"]))
    assert _run("record-validate", "--state", str(state), "--phase", "1", "--attempt", "1").returncode == 0
    _run("record-validate", "--state", str(state), "--phase", "1", "--attempt", "2")
    _run("record-validate", "--state", str(state), "--phase", "1", "--attempt", "2")  # replay
    _run("record-validate", "--state", str(state), "--phase", "1", "--attempt", "1")  # stale
    data = json.loads(state.read_text())
    assert data["validateAttempts"] == {"phase1": 2, "phase3": 0}
    assert data["notes"] == ["keep me"]
    assert _run("record-validate", "--state", str(state), "--phase", "2", "--attempt", "1").returncode == 2
    assert _run("record-validate", "--state", str(state), "--phase", "3", "--attempt", "0").returncode == 2


# --- BR-4 / AC-3: verify -------------------------------------------------------------

def test_record_verify_normalises_and_marks_fixed(tmp_path):
    state = _write(tmp_path, _state(verify={"loops": 1, "findings": []}))
    findings = [
        {"severity": "High", "file": "a.py", "title": "Injection", "class": "unvalidated-shell-arg", "fixed": True},
        {"severity": "Medium", "file": "b.py", "title": "Naming drift"},
        {"severity": "Low", "file": "c.md", "title": "typo", "lessonId": "LESSON-404", "class": "x"},
        {"severity": "Critical", "file": "d.js", "title": "Race", "class": "Bad Class", "fixed": "yes"},
    ]
    out = _run("record-verify", "--state", str(state), "--findings", "-", stdin=json.dumps(findings))
    assert out.returncode == 0, out.stderr
    data = json.loads(state.read_text())
    v = data["verify"]
    assert v["loops"] == 1, "loops kept when not given"
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z", v["consolidatedAt"])
    got = [(f["severity"], f["class"], f["fixed"]) for f in v["findings"]]
    assert got == [
        ("Major", "unvalidated-shell-arg", True),
        ("Minor", "title-slug:naming-drift", False),
        ("Nit", "LESSON-404", False),
        ("Critical", "title-slug:race", False),  # a non-boolean fixed is not fixed
    ]
    assert v["findings"][2]["lessonId"] == "LESSON-404"
    for f in v["findings"]:
        assert RO.CLASS_RE.match(f["class"])
    # the emitted counts come from what was recorded, not from the worktree copy
    rec = assert_structural(_run("emit", "--state", str(state), "--terminal", "merged", "--engine", "solo").stdout)
    assert (rec["findings_critical"], rec["findings_major"], rec["findings_minor"], rec["findings_nit"]) == ("1", "1", "1", "1")
    # a second write (Step C) replaces the list and can set loops
    _run("record-verify", "--state", str(state), "--findings", "-", "--loops", "0", stdin="[]")
    assert json.loads(state.read_text())["verify"]["findings"] == []


def test_record_verify_rejects_bad_input(tmp_path):
    state = _write(tmp_path, _state())
    assert _run("record-verify", "--state", str(state), "--findings", "-", stdin="{not json").returncode == 2
    assert _run("record-verify", "--state", str(state), "--findings", "-", stdin='{"a":1}').returncode == 2
    assert _run("record-verify", "--state", str(state), "--findings", "-", "--loops", "x", stdin="[]").returncode == 2
    assert "verify" not in json.loads(state.read_text())


def test_record_on_missing_state_is_rc1(tmp_path):
    out = _run("record-validate", "--state", str(tmp_path / "none.json"), "--phase", "1", "--attempt", "1")
    assert out.returncode == 1 and out.stderr.startswith("run-outcome:")


# --- lessonsWritten -----------------------------------------------------------------

def test_record_lessons_written(tmp_path):
    state = _write(tmp_path, _state())
    assert _run("record-lessons-written", "--state", str(state), "--ids", "LESSON-740, LESSON-741").returncode == 0
    assert json.loads(state.read_text())["lessonsWritten"] == ["LESSON-740", "LESSON-741"]
    rec = RO.build_record(json.loads(state.read_text()), "merged", "solo", now=NOW)
    assert rec["lessons_written"] == "LESSON-740,LESSON-741"
    _run("record-lessons-written", "--state", str(state), "--no-entry")
    assert RO.build_record(json.loads(state.read_text()), "merged", "solo", now=NOW)["lessons_written"] == "NO_ENTRY"
    assert _run("record-lessons-written", "--state", str(state), "--ids", "LESSON-1,oops").returncode == 2


def test_state_write_is_atomic_and_leaves_no_temp(tmp_path):
    state = _write(tmp_path, _state())
    _run("record-validate", "--state", str(state), "--phase", "3", "--attempt", "1")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pipeline-state.json"]


# --- AC-10: the delegation tools are untouched ---------------------------------------

def test_delegation_tools_untouched():
    """emit-telemetry.sh and check-delegation.sh are byte-identical to origin/main."""
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    probe = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--verify", "-q", "origin/main"],
                           capture_output=True, text=True)
    if probe.returncode != 0:
        pytest.skip("no origin/main ref in this checkout")
    diff = subprocess.run(["git", "-C", str(REPO_ROOT), "diff", "--quiet", "origin/main", "--",
                           "tools/delegate/emit-telemetry.sh", "tools/delegate/check-delegation.sh"])
    assert diff.returncode == 0, "REQ-648 must not modify emit-telemetry.sh or check-delegation.sh"


# --- record-carry: the primary-path copy is complete before teardown ---------------

def test_record_carry_fills_missing_keys_only(tmp_path):
    primary = _write(tmp_path, {"req": "REQ-648", "lessons": {"step0": {"lessons": []}},
                                "harness": {"version": "5.4.0", "sha": "c013262"},
                                "completed": True, "currentPhase": 8}, name="primary.json")
    worktree = _write(tmp_path, _state(completed=False, currentPhase=7, validateAttempts={"phase1": 2}),
                      name="worktree.json")
    out = _run("record-carry", "--state", str(primary), "--from", str(worktree))
    assert out.returncode == 0, out.stderr
    data = json.loads(primary.read_text())
    assert data["completed"] is True and data["currentPhase"] == 8, "the primary copy's keys win"
    assert data["startedAt"] == "2026-10-29T11:00:00Z" and "repos" in data, "missing keys are carried"
    assert data["validateAttempts"] == {"phase1": 2}
    rec = RO.build_record(data, "merged", "solo", now=NOW)
    assert rec["repo"] == "adlc-toolkit" and rec["elapsed_s"] == "3600" and rec["validate_retries"] == "1"
    again = _run("record-carry", "--state", str(primary), "--from", str(worktree))
    assert "nothing" in again.stdout
    assert _run("record-carry", "--state", str(primary), "--from", str(tmp_path / "gone.json")).returncode == 1


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_record_harness_fresh_restamps_and_clears_a_prior_run(tmp_path):
    """LESSON-719: fresh vs resume comes from the caller's progress record, not
    from whether the key exists — a fresh re-run must not inherit the old stamp."""
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    _git_repo(old_root, version="1.0.0")
    new_sha = _git_repo(new_root, version="2.0.0")
    state = _write(tmp_path, _state(validateAttempts={"phase1": 3}, verify={"findings": [], "loops": 1},
                                    lessonsWritten="NO_ENTRY", lessons={"step0": {}},
                                    crossFamilyReview={"adlc-toolkit": {"status": "ran"}},
                                    arbiter={"passes": [], "observations": []},
                                    specAttack={"status": "skipped", "skipReason": "lite-lane",
                                                "at": "2026-12-15T00:00:00Z"}))
    _run("record-harness", "--state", str(state), "--toolkit-root", str(old_root))
    assert json.loads(state.read_text())["harness"]["version"] == "1.0.0"
    # a resume keeps everything
    _run("record-harness", "--state", str(state), "--toolkit-root", str(new_root))
    kept = json.loads(state.read_text())
    assert kept["harness"]["version"] == "1.0.0" and kept["validateAttempts"] == {"phase1": 3}
    assert kept["arbiter"] == {"passes": [], "observations": []}
    assert kept["specAttack"]["skipReason"] == "lite-lane"
    # a fresh Step 0 re-stamps and clears the earlier run's records, nothing else
    assert _run("record-harness", "--state", str(state), "--toolkit-root", str(new_root), "--fresh").returncode == 0
    fresh = json.loads(state.read_text())
    assert fresh["harness"] == {"version": "2.0.0", "sha": new_sha}
    for key in ("validateAttempts", "verify", "lessonsWritten", "crossFamilyReview", "arbiter",
                "specAttack"):
        assert key not in fresh, key
    assert "specAttack" in RO.RUN_KEYS, "REQ-740: --fresh clears the spec attack"
    assert fresh["lessons"] == {"step0": {}} and fresh["req"] == "REQ-648"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_record_harness_ignores_an_enclosing_repo(tmp_path):
    """A ToolkitRoot with no .git of its own, inside some other checkout (the
    plugin cache under a git-tracked HOME), stamps sha '-', not the outer sha."""
    outer = tmp_path / "home"
    _git_repo(outer)
    cache = outer / ".claude" / "plugins" / "cache" / "adlc"
    cache.mkdir(parents=True)
    (cache / "VERSION").write_text("5.4.0\n", encoding="utf-8")
    assert RO.read_harness(str(cache)) == {"version": "5.4.0", "sha": "-"}
    # its own checkout — a directory .git, or a linked worktree's .git file — still counts
    assert RO.SHA_RE.match(RO.read_harness(str(outer))["sha"])


# --- REQ-722: the cross-family review record, its findings and its counts --------

CF_PATH = DELEGATE_DIR / "cross_family.py"


def _cf():
    return RO._sibling("cross_family")


def _xfam(state, *args):
    return _run("record-cross-family", "--state", str(state), *args)


def _verify(state, findings, *extra):
    return _run("record-verify", "--state", str(state), "--findings", "-", *extra,
                stdin=json.dumps(findings))


def test_record_cross_family_written_at_event(tmp_path):
    """BR-5: one call writes the repo's record at once, in one atomic write that
    keeps every other key; a skip writes its reason, a run writes none; a second
    repo joins the first; nothing is redacted (LESSON-744)."""
    before = _state(lessons={"step0": {}}, verify={"findings": [], "loops": 0})
    state = _write(tmp_path, before)
    out = _xfam(state, "--repo", "adlc-toolkit", "--status", "ran", "--implementer", "anthropic",
                "--reviewer", "moonshot", "--findings", "3", "--dropped", "1")
    assert out.returncode == 0, out.stderr
    assert out.stdout == "crossFamilyReview: adlc-toolkit ran, 3 finding(s), 1 dropped\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pipeline-state.json"], "atomic, no temp left"
    data = json.loads(state.read_text())
    assert data["crossFamilyReview"] == {"adlc-toolkit": {
        "status": "ran", "implementerFamily": "anthropic", "reviewerFamily": "moonshot",
        "findingCount": 3, "droppedCount": 1, "declinedCount": 0}}
    assert {k: v for k, v in data.items() if k != "crossFamilyReview"} == before

    # a skip, for a second repo whose id the credential chain would otherwise eat
    repo = "task-" + "x" * 24
    out = _xfam(state, "--repo", repo, "--status", "skipped", "--reason", "same-family",
                "--implementer", "openai", "--reviewer", "openai")
    assert out.returncode == 0, out.stderr
    assert out.stdout == f"crossFamilyReview: {repo} skipped same-family, 0 finding(s), 0 dropped\n"
    reviews = json.loads(state.read_text())["crossFamilyReview"]
    assert list(reviews) == ["adlc-toolkit", repo]
    assert reviews[repo] == {"status": "skipped", "reason": "same-family", "implementerFamily": "openai",
                             "reviewerFamily": "openai", "findingCount": 0, "droppedCount": 0,
                             "declinedCount": 0}
    assert reviews["adlc-toolkit"]["status"] == "ran", "the first repo's record is kept"

    # every reason in the closed vocabulary is accepted, through the shell wrapper too
    wrap = DELEGATE_DIR / "emit-run-outcome.sh"
    for reason in _cf().SKIP_REASONS:
        out = subprocess.run(["sh", str(wrap), "record-cross-family", "--state", str(state),
                              "--repo", "widgets", "--status", "skipped", "--reason", reason,
                              "--implementer", "unknown", "--reviewer", "moonshot"],
                             capture_output=True, text=True)
        assert (out.returncode, out.stderr) == (0, ""), reason
        assert json.loads(state.read_text())["crossFamilyReview"]["widgets"]["reason"] == reason


def test_record_cross_family_reason_vocabulary(tmp_path):
    """BR-4/BR-5: a reason outside SKIP_REASONS, a skip with no reason, a run with
    one, a family outside the enum, a bad repo id or count: usage (rc 2), and the
    state file is not touched. SKIP_REASONS is cross_family.py's own tuple."""
    assert _cf().__file__ == str(CF_PATH)
    assert '"delegation-disabled"' not in SCRIPT.read_text(encoding="utf-8"), "never a copy"
    state = _write(tmp_path, _state())
    original = state.read_text()
    good = ["--repo", "widgets", "--implementer", "anthropic", "--reviewer", "moonshot"]
    bad = [
        ["--status", "skipped", "--reason", "too-slow"],
        ["--status", "skipped", "--reason", "SAME-FAMILY"],
        ["--status", "skipped"],
        ["--status", "ran", "--reason", "same-family"],
        ["--status", "maybe"],
        ["--status", "skipped", "--reason", "same-family", "--findings", "2"],
        ["--status", "ran", "--findings", "-1"],
        ["--status", "ran", "--dropped", "many"],
    ]
    for args in bad:
        out = _xfam(state, *good, *args)
        assert out.returncode == 2, args
        assert out.stderr.startswith("run-outcome: "), args
    for flag, value in (("--implementer", "Anthropic"), ("--reviewer", "kimi-k2.6"),
                        ("--reviewer", "openai-compatible"), ("--implementer", "")):
        args = ["--repo", "widgets", "--status", "ran", "--implementer", "anthropic",
                "--reviewer", "moonshot"]
        args[args.index(flag) + 1] = value
        out = _xfam(state, *args)
        assert out.returncode == 2, (flag, value)
        assert value == "" or value not in out.stderr, "the message never echoes the rejected value"
    for repo in ("", "a/b", 'a"b', "x" * 65):
        assert _xfam(state, "--repo", repo, "--status", "ran", "--implementer", "anthropic",
                     "--reviewer", "moonshot").returncode == 2, repo
    assert _xfam(state, "--status", "ran", "--implementer", "anthropic",
                 "--reviewer", "moonshot").returncode == 2, "--repo is required"
    assert state.read_text() == original
    assert _xfam(tmp_path / "gone.json", *good, "--status", "ran").returncode == 1


def test_normalize_findings_keeps_the_cross_family_fields():
    raw = [
        {"severity": "Major", "file": "a.py", "title": "T", "class": "a-b",
         "source": ["cross-family", "panel", "cross-family", "planner"], "disposition": "declined",
         "declineReason": "a.py:3 guards it; key sk-" + "A" * 24},
        {"severity": "Minor", "file": "b.py", "title": "U", "source": "cross-family",
         "disposition": "ignored", "declineReason": "  "},
        {"severity": "Nit", "file": "c.py", "title": "V", "source": ["planner"], "disposition": "fixed"},
        {"severity": "Nit", "file": "d.py", "title": "W", "source": 7},
    ]
    a, b, c, d = RO.normalize_findings(raw)
    assert a["source"] == ["cross-family", "panel"], "closed members, sorted, once each"
    assert a["disposition"] == "declined"
    assert a["declineReason"] == "a.py:3 guards it; key " + RO.REDACTED, "free text is redacted"
    assert b["source"] == ["cross-family"], "a lone string is a one-member list"
    assert "disposition" not in b and "declineReason" not in b
    assert "source" not in c and c["disposition"] == "fixed", "no known member: absent"
    assert "source" not in d
    assert list(a) == ["severity", "file", "title", "class", "fixed", "source", "disposition",
                       "declineReason"]


_KEY = "sk-" + "A" * 24
_LONG = "tools/risk-assessment-" + "x" * 20 + ".py"


def _cited_repo(tmp_path):
    """A checkout holding the files the decline citations below name, committed."""
    import subprocess
    repo = tmp_path / "wt"
    (repo / "tools").mkdir(parents=True)
    (repo / "t").mkdir()
    (repo / "tools" / "risk-assessment-x.py").write_text("x = 1\n" * 20, encoding="utf-8")
    (repo / _LONG).write_text("x = 1\n" * 20, encoding="utf-8")
    (repo / "t" / "ui.test.js").write_text(
        "test('risk-assessment-%s', () => {});\ntest('risk', () => {});\n" % ("x" * 20),
        encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e")
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-qm", "c"]):
        subprocess.run(cmd, cwd=str(repo), env=env, check=True)
    return str(repo)


@pytest.mark.parametrize("reason,stored", [
    # The finding's example, exactly: the chain leaves it alone, and so does this.
    ("tools/risk-assessment-x.py:12 bounds it", "tools/risk-assessment-x.py:12 bounds it"),
    # A tracked citation with an ``sk-`` run of 20+ inside it: kept whole (must-fire of the fix).
    (_LONG + ":12 bounds it", _LONG + ":12 bounds it"),
    (_LONG + ":12-14", _LONG + ":12-14"),
    ("test:t/ui.test.js::risk-assessment-" + "x" * 20 + " passes",
     "test:t/ui.test.js::risk-assessment-" + "x" * 20 + " passes"),
    # The rest of the text is redacted as before (must-not-fire of the exemption).
    (_LONG + ":12 bounds it; key " + _KEY, _LONG + ":12 bounds it; key " + RO.REDACTED),
    ("test:t/ui.test.js::risk passes " + _KEY, "test:t/ui.test.js::risk passes " + RO.REDACTED),
    # A credential shaped like a citation names nothing the repository holds: redacted
    # (the Step D security regression: each of these used to come back whole).
    (_KEY + ":12", RO.REDACTED + ":12"),
    (_KEY + ".py:1", RO.REDACTED + ".py:1"),
    ("x/" + _KEY + ":1", "x/" + RO.REDACTED + ":1"),
    ("ghp_" + "A" * 36 + "/x:12", RO.REDACTED + "/x:12"),
    ("AKIA" + "A" * 16 + "/x.py:3", RO.REDACTED + "/x.py:3"),
    ("q/OPENAI_API_KEY:123456789", "q/" + RO.REDACTED),
    ("test:a/b::" + _KEY, "test:a/b::" + RO.REDACTED),
    ("test:t/ui.test.js::" + _KEY, "test:t/ui.test.js::" + RO.REDACTED),
    # A real file cited past its end is not a citation that checks out: redacted.
    (_LONG + ":99", "tools/ri" + RO.REDACTED + ".py:99"),
    # A match that starts outside a token and runs into it is redacted whole.
    ("X_TOKEN=a.py:1", RO.REDACTED),
    ("Bearer " + "b" * 24 + " a.py:1", RO.REDACTED + " a.py:1"),
    ("no citation, key " + _KEY, "no citation, key " + RO.REDACTED),
])
def test_decline_reason_keeps_citations_whole(tmp_path, reason, stored):
    """REQ-722 BR-8: R3 redacts a ``declineReason`` but keeps every citation that checks
    out against ``HEAD``, so a reason that qualified at Step C is still the same reason at
    Phase 6; a credential shaped like a citation is still redacted."""
    checker = RO._sibling("cross_family").DeclineChecker(_cited_repo(tmp_path))
    [entry] = RO.normalize_findings([{"severity": "Major", "file": "a.py", "title": "T",
                                      "source": ["cross-family"], "disposition": "declined",
                                      "declineReason": reason}], checker)
    assert entry["declineReason"] == stored
    assert RO.redact_reason(reason, checker) == stored


def test_decline_reason_without_a_checkout_is_plainly_redacted(tmp_path):
    """No worktree to check against: every chain match is redacted, citations included,
    and record-verify finds the worktree from the state's primary repo."""
    assert RO.redact_reason(_LONG + ":12") == "tools/ri" + RO.REDACTED + ".py:12"
    assert RO.decline_checker(str(tmp_path / "absent.json")) is None
    repo = _cited_repo(tmp_path)
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"repos": {"r": {"primary": True, "worktree": repo}}}), encoding="utf-8")
    assert RO.decline_checker(str(state)) is not None
    state.write_text(json.dumps({"repos": {"r": {"primary": True, "worktree": str(tmp_path / "nope")}}}),
                     encoding="utf-8")
    assert RO.decline_checker(str(state)) is None


def test_must_fix_is_kept_and_never_shrinks(tmp_path):
    """check-dispositions refuses ``deferred`` on a must-fix finding, so R3 keeps a
    true ``mustFix`` and a re-record that leaves it out keeps it still. Only
    ``true`` is kept, with or without the REQ-722 fields (Step D: a writer that passes
    it alone must not lose it)."""
    raw = [
        {"severity": "Major", "file": "a.py", "title": "T", "source": ["cross-family"], "mustFix": True},
        {"severity": "Major", "file": "b.py", "title": "U", "source": ["cross-family"], "mustFix": False},
        {"severity": "Major", "file": "c.py", "title": "V", "source": ["cross-family"], "mustFix": "true"},
        {"severity": "Major", "file": "d.py", "title": "W", "mustFix": True},
    ]
    a, b, c, d = RO.normalize_findings(raw)
    assert a["mustFix"] is True and d["mustFix"] is True
    assert all("mustFix" not in e for e in (b, c))
    state = _write(tmp_path, _state())
    assert _verify(state, raw[:1]).returncode == 0
    again = [{"severity": "Major", "file": "a.py", "title": "T", "source": ["cross-family"],
              "disposition": "deferred"}]
    assert _verify(state, again, "--loops", "1").returncode == 0
    [entry] = json.loads(state.read_text())["verify"]["findings"]
    assert entry["mustFix"] is True and entry["disposition"] == "deferred"


def test_normalize_findings_keeps_an_integer_line():
    """REQ-722 TASK-282: a 1-based integer ``line`` is kept, so the PR section and
    check-dispositions can name ``file:line``; anything else is left out."""
    raw = [
        {"severity": "Major", "file": "a.py", "title": "T", "line": 12, "source": ["cross-family"]},
        {"severity": "Major", "file": "b.py", "title": "U", "line": True},
        {"severity": "Major", "file": "c.py", "title": "V", "line": "12"},
        {"severity": "Major", "file": "d.py", "title": "W", "line": 0},
        {"severity": "Major", "file": "e.py", "title": "X", "line": 3.0},
        {"severity": "Major", "file": "f.py", "title": "Y"},
    ]
    a, *rest = RO.normalize_findings(raw)
    assert a["line"] == 12
    assert list(a) == ["severity", "file", "title", "class", "fixed", "line", "source"]
    assert all("line" not in entry for entry in rest)


def test_dedupe_key_matches_the_workflow_engine():
    """The carry-forward key is the workflow engine's dedupeKey(): file plus the
    title lowercased, whitespace runs collapsed, ends trimmed."""
    cases = [
        {"file": "a.py", "title": "Missing  Guard"},
        {"file": "a.py", "title": "\tmissing guard \n"},
        {"file": "a.py", "title": "missing guard﻿"},
        {"file": "a.py", "title": "missing  guard"},
        {"file": "b.py", "title": "missing guard"},
        {"file": "a.py"},
        {"title": "Only A Title"},
    ]
    keys = [RO.dedupe_key(c) for c in cases]
    assert keys[0] == keys[1] == keys[2] == keys[3] == ("a.py", "missing guard")
    assert keys[4] != keys[0] and keys[5] == ("a.py", "") and keys[6] == ("", "only a title")
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed: the parity half needs it")
    loader = REPO_ROOT / "workflows" / "tests" / "_load-pure.js"
    workflow = REPO_ROOT / "workflows" / "adlc-sprint.workflow.js"
    script = ("const h = require(process.argv[1])(process.argv[2]);"
              "const cases = JSON.parse(process.argv[3]);"
              "process.stdout.write(JSON.stringify(cases.map((c) => h.dedupeKey(c).split('\\x00'))));")
    out = subprocess.run([node, "-e", script, str(loader), str(workflow), json.dumps(cases)],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert [tuple(k) for k in json.loads(out.stdout)] == keys


def test_rerecord_keeps_decline(tmp_path):
    """BR-8: an R3 re-record that omits `disposition` does not erase a decline
    recorded earlier for the same dedupe key, nor its reason, nor who raised the
    finding; a new disposition replaces the old one; another key inherits nothing."""
    state = _write(tmp_path, _state())
    first = [
        {"severity": "Major", "file": "src/a.py", "title": "Missing bounds check", "class": "a-b",
         "source": ["cross-family"], "disposition": "declined",
         "declineReason": "src/a.py:12 clamps the index before the read"},
        {"severity": "Minor", "file": "src/b.py", "title": "Unused import", "source": ["panel"]},
        {"severity": "Minor", "file": "src/c.py", "title": "Stale comment",
         "source": ["cross-family"], "disposition": "declined", "declineReason": "src/c.py:4 says so"},
    ]
    assert _verify(state, first).returncode == 0
    # Step D's re-record: the same findings, reworded in case and spacing, with no
    # disposition, no reason and only the panel named; one now fixed; one new.
    second = [
        {"severity": "Major", "file": "src/a.py", "title": "  missing   BOUNDS check", "class": "a-b",
         "source": ["panel"], "fixed": False},
        {"severity": "Minor", "file": "src/b.py", "title": "Unused import", "fixed": True},
        {"severity": "Minor", "file": "src/c.py", "title": "Stale comment", "disposition": "fixed",
         "fixed": True},
        {"severity": "Nit", "file": "src/d.py", "title": "Missing bounds check"},
    ]
    out = _verify(state, second, "--loops", "1")
    assert out.returncode == 0, out.stderr
    a, b, c, d = json.loads(state.read_text())["verify"]["findings"]
    assert a["disposition"] == "declined"
    assert a["declineReason"] == "src/a.py:12 clamps the index before the read"
    assert a["source"] == ["cross-family", "panel"], "who raised it never shrinks"
    assert a["title"] == "  missing   BOUNDS check", "the new entry's own fields are kept"
    assert b["source"] == ["panel"] and "disposition" not in b
    assert c["disposition"] == "fixed" and "declineReason" not in c, "a new disposition wins, alone"
    assert not any(k in d for k in ("source", "disposition", "declineReason")), "another file"
    # and a third re-record that omits everything keeps the decline still
    assert _verify(state, [{"severity": "Major", "file": "src/a.py", "title": "Missing bounds check"}]
                   ).returncode == 0
    [again] = json.loads(state.read_text())["verify"]["findings"]
    assert (again["disposition"], again["source"]) == ("declined", ["cross-family", "panel"])
    assert again["declineReason"] == "src/a.py:12 clamps the index before the read"


def test_declined_count_is_derived_from_verify(tmp_path):
    """`declinedCount` follows `verify` on every record write: a skip declined
    nothing; with one repo ran, every cross-family decline is its; with two, a
    finding names no repo, so their counts are left as they were."""
    state = _write(tmp_path, _state())
    run = ["--status", "ran", "--implementer", "anthropic", "--reviewer", "moonshot"]
    assert _xfam(state, "--repo", "api", *run, "--findings", "2").returncode == 0
    assert _xfam(state, "--repo", "web", "--status", "skipped", "--reason", "no-binary",
                 "--implementer", "anthropic", "--reviewer", "unknown").returncode == 0
    findings = [
        {"severity": "Major", "file": "a", "title": "a", "source": ["cross-family"],
         "disposition": "declined", "declineReason": "a:1"},
        {"severity": "Major", "file": "b", "title": "b", "source": ["panel", "cross-family"],
         "disposition": "declined", "declineReason": "b:1"},
        {"severity": "Major", "file": "c", "title": "c", "source": ["panel"], "disposition": "declined",
         "declineReason": "c:1"},
    ]
    assert _verify(state, findings).returncode == 0
    reviews = json.loads(state.read_text())["crossFamilyReview"]
    assert reviews["api"]["declinedCount"] == 2, "panel-only declines are not the reviewer's"
    assert reviews["web"]["declinedCount"] == 0
    # a re-run of the record keeps the derived count
    assert _xfam(state, "--repo", "api", *run, "--findings", "2").returncode == 0
    assert json.loads(state.read_text())["crossFamilyReview"]["api"]["declinedCount"] == 2
    # a second repo that ran: no attribution, nothing overwritten
    assert _xfam(state, "--repo", "web", *run).returncode == 0
    assert _verify(state, findings[:1]).returncode == 0
    reviews = json.loads(state.read_text())["crossFamilyReview"]
    assert (reviews["api"]["declinedCount"], reviews["web"]["declinedCount"]) == (2, 0)


def test_cross_family_counts_from_state(tmp_path):
    """BR-13: the line's `crossFamily` object is derived from the state file:
    per repo the status and reason, and over `verify` the cross-family findings,
    those the panel did not raise, and how many were fixed and declined. Emit
    takes no flag for any of it, so the model cannot supply a count."""
    state = _state(
        crossFamilyReview={
            "web": {"status": "skipped", "reason": "same-family", "findingCount": 9},
            "api": {"status": "ran", "reason": "same-family", "findingCount": 9, "declinedCount": 9},
            "bad/id": {"status": "ran"},
            "odd": {"status": "maybe", "reason": "too-slow"},
            "lost": {"status": "skipped", "reason": "too-slow"},
        },
        verify={"findings": [
            {"severity": "Major", "file": "a", "title": "a", "source": ["cross-family"], "fixed": True},
            {"severity": "Minor", "file": "b", "title": "b", "source": ["cross-family", "panel"],
             "fixed": True, "disposition": "declined", "declineReason": "b:1"},
            {"severity": "Minor", "file": "c", "title": "c", "source": ["cross-family"],
             "disposition": "deferred"},
            {"severity": "Nit", "file": "d", "title": "d", "source": ["cross-family"],
             "disposition": "fixed"},
            {"severity": "Nit", "file": "e", "title": "e", "source": ["panel"], "fixed": True},
            {"severity": "Nit", "file": "f", "title": "f", "fixed": True},
        ], "loops": 1},
    )
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert list(rec) == [k for k in RO.KEYS if k not in ("phaseSeconds", "phaseAgents", "panelSkips", "innovate", "adversary", "arbiter")], \
        "no arbiter or specAttack record, no arbiter or adversary key"
    assert rec["crossFamily"] == {
        "findings": "4", "cross_only": "3", "fixed": "2", "declined": "1",
        "repos": {
            "api": {"status": "ran", "reason": "-"},
            "lost": {"status": "skipped", "reason": "-"},
            "odd": {"status": "-", "reason": "-"},
            "web": {"status": "skipped", "reason": "same-family"},
        },
    }
    assert out.stdout.rstrip("\n").endswith("}}}"), "the object is the line's last key"
    assert _run("emit", "--state", str(tmp_path / "pipeline-state.json"), "--terminal", "merged",
                "--engine", "solo", "--cross-family", "x").returncode == 2

    # cross-family findings with no record still count; a record with no findings reports zeros
    only_findings = RO.build_record(_state(verify=state["verify"]), "merged", "solo", now=NOW)
    assert only_findings["crossFamily"]["findings"] == "4" and only_findings["crossFamily"]["repos"] == {}
    skipped = _state(crossFamilyReview={"api": {"status": "skipped", "reason": "subagent-mode"}})
    assert RO.build_record(skipped, "merged", "solo", now=NOW)["crossFamily"] == {
        "findings": "0", "cross_only": "0", "fixed": "0", "declined": "0",
        "repos": {"api": {"status": "skipped", "reason": "subagent-mode"}}}
    # panel-only sources and an empty record are nothing to report
    panel = _state(crossFamilyReview={}, verify={"findings": [{"title": "x", "source": ["panel"]}]})
    assert "crossFamily" not in RO.build_record(panel, "merged", "solo", now=NOW)


#: The emitted line for PRE_REQ722_STATE, captured from run_outcome.py as it stood
#: before REQ-722 (commit 2e99a38).
PRE_REQ722_LINE = (
    '{"timestamp":"2026-10-29T12:00:00Z","skill":"proceed","step":"run-outcome","req":"REQ-648",'
    '"repo":"adlc-toolkit","engine":"solo","toolkit_version":"5.4.0","toolkit_sha":"c013262",'
    '"terminal":"merged","blocked_reason":"","validate_retries":"1","verify_loops":"1",'
    '"findings_critical":"0","findings_major":"1","findings_minor":"0","findings_nit":"1",'
    '"finding_classes":"unanchored-marker-regex,LESSON-390","lessons_cited":"LESSON-012,LESSON-571",'
    '"lessons_written":"LESSON-740","elapsed_s":"3600"}'
)
PRE_REQ722_STATE = _state(
    harness={"version": "5.4.0", "sha": "c013262"},
    validateAttempts={"phase1": 2, "phase3": 1},
    verify={"findings": [
        {"severity": "Major", "file": "a.py", "title": "Unquoted path", "class": "unanchored-marker-regex",
         "fixed": True},
        {"severity": "Nit", "file": "b.md", "title": "u", "class": "LESSON-390", "lessonId": "LESSON-390",
         "fixed": False},
    ], "loops": 1, "consolidatedAt": "2026-10-29T11:30:00Z"},
    lessons={"acknowledged": {"ids": ["LESSON-012", "LESSON-571"]}},
    lessonsWritten=["LESSON-740"],
    closeOut={"status": "ok"},
)


def test_pre_req_state_reports_unchanged(tmp_path, monkeypatch):
    """AC-15: a state file written before REQ-722 emits the line it always did,
    byte for byte, its findings re-record to the same entries, and neither path
    needs cross_family.py or model_family.py at all."""
    def unavailable(name):
        raise AssertionError(f"a pre-REQ-722 state loaded {name}.py")

    monkeypatch.setattr(RO, "_sibling", unavailable)
    assert RO.encode(RO.build_record(PRE_REQ722_STATE, "merged", "solo", now=NOW)) == PRE_REQ722_LINE
    raw = [{"severity": "high", "file": "a.py", "title": "T", "class": "x-y", "fixed": True,
            "lessonId": "LESSON-390", "extra": 1}]
    assert RO.normalize_findings(raw) == [{"severity": "Major", "file": "a.py", "title": "T",
                                           "class": "LESSON-390", "fixed": True, "lessonId": "LESSON-390"}]
    prior = PRE_REQ722_STATE["verify"]["findings"]
    assert RO.carry_forward(RO.normalize_findings(prior), prior) == RO.normalize_findings(prior)
    data = json.loads(json.dumps(PRE_REQ722_STATE))
    RO.sync_declined(data)
    assert data == PRE_REQ722_STATE
    monkeypatch.undo()
    # end to end: a record-verify of the same findings leaves verify as it was, but the stamp
    state = _write(tmp_path, PRE_REQ722_STATE)
    assert _verify(state, prior, "--loops", "1").returncode == 0
    after = json.loads(state.read_text())
    assert after["verify"]["findings"] == prior and "crossFamilyReview" not in after
    assert {k: v for k, v in after.items() if k != "verify"} == {
        k: v for k, v in PRE_REQ722_STATE.items() if k != "verify"}


# --- REQ-723: the arbiter's verdicts, their carry-forward and their counts ----------

ARBITER = DELEGATE_DIR / "arbiter.py"
_AT = "2026-12-02T10:00:00Z"
_GUARD = "test:tests/test_app.py::test_guard"
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def _arb(*args):
    return subprocess.run([sys.executable, str(ARBITER), *map(str, args)], capture_output=True, text=True)


def _arbiter_repo(tmp_path):
    """A committed checkout the verdict evidence below cites: a ten-line source file,
    a test file defining ``test_guard``, and a path holding an ``sk-`` run of 20+."""
    repo = tmp_path / "wt"
    files = {"src/app.py": "".join("line %d\n" % i for i in range(1, 11)),
             "tests/test_app.py": "def test_guard():\n    pass\n",
             _LONG: "x = 1\n" * 20}
    for rel, body in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body, encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e")
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                ["git", "-c", "commit.gpgsign=false", "commit", "-qm", "c"]):
        subprocess.run(cmd, cwd=str(repo), env=env, check=True)
    return str(repo)


def _verdict(kind="refuted", severity="Critical", evidence=("src/app.py:3",), n=1, **extra):
    value = {"verdict": kind, "severity": severity, "evidence": list(evidence),
             "reason": "judged from the code", "arbiterFamily": "anthropic", "pass": n, "at": _AT}
    value.update(extra)
    return value


def _pass_record(n, status, counts=None, reason=None, verdicts=()):
    entry = {"pass": n, "status": status}
    if reason is not None:
        entry["reason"] = reason
    entry.update({"arbiterFamily": "anthropic", "scope": [],
                  "counts": dict({k: 0 for k in ("upheld", "downgraded", "refuted", "cannotDecide",
                                                 "rejected", "missing", "discarded")}, **(counts or {})),
                  "verdicts": list(verdicts), "at": _AT})
    return entry


@needs_git
def test_rerecord_keeps_verdict(tmp_path):
    """REQ-723 BR-11: arbiter.py writes each verdict onto its `verify` entry, and an R3
    re-record that omits `verdict` (Step C's record of what it fixed and declined, Step
    D's re-verify) keeps it by dedupe key, exactly as written; a finding no pass judged
    gets none; a verdict given in the input is never taken (only arbiter.py writes one)."""
    repo = _arbiter_repo(tmp_path)
    state = _write(tmp_path, _state(repos={"r": {"primary": True, "path": repo, "worktree": repo}}))
    first = [
        {"severity": "Critical", "file": "src/app.py", "title": "Null read on retry", "line": 3,
         "class": "a-b", "source": ["panel"]},
        {"severity": "Major", "file": "src/app.py", "title": "Loop bound", "line": 5, "mustFix": True},
        {"severity": "Minor", "file": "src/app.py", "title": "Comment typo", "line": 1},
    ]
    assert _verify(state, first).returncode == 0
    scoped = _arb("scope", "--state", state, "--pass", "1")
    assert scoped.returncode == 0, scoped.stderr
    refs = {f["title"]: f["ref"] for f in json.loads(scoped.stdout)["findings"]}
    assert set(refs) == {"Null read on retry", "Loop bound"}
    reply = tmp_path / "arbiter-pass-1.json"
    reply.write_text(json.dumps({"verdicts": [
        {"ref": refs["Null read on retry"], "verdict": "refuted", "severity": "Critical",
         "evidence": ["src/app.py:3", _GUARD, _LONG + ":12"], "reason": "the read is guarded"},
        {"ref": refs["Loop bound"], "verdict": "cannot-decide", "severity": "Major", "evidence": [],
         "reason": "not enough context"},
    ]}), encoding="utf-8")
    recorded_out = _arb("record", "--state", state, "--worktree", repo, "--pass", "1", "--input", reply,
                        "--arbiter-family", "anthropic")
    assert recorded_out.returncode == 0, recorded_out.stderr
    recorded = [f.get("verdict") for f in json.loads(state.read_text())["verify"]["findings"]]
    assert recorded[0]["verdict"] == "refuted" and recorded[0]["evidence"][2] == _LONG + ":12"
    assert recorded[1]["verdict"] == "upheld" and recorded[1]["proposed"] == "cannot-decide"
    assert recorded[2] is None

    # Step C's re-record: reworded, the refuted one declined, no verdict given anywhere.
    second = [
        {"severity": "Critical", "file": "src/app.py", "title": "  null READ on retry", "line": 3,
         "class": "a-b", "disposition": "declined", "declineReason": "src/app.py:3 guards the read"},
        {"severity": "Major", "file": "src/app.py", "title": "Loop bound", "line": 5, "fixed": True},
        {"severity": "Minor", "file": "src/app.py", "title": "Comment typo", "line": 1, "fixed": True},
    ]
    out = _verify(state, second, "--loops", "1")
    assert out.returncode == 0, out.stderr
    a, b, c = json.loads(state.read_text())["verify"]["findings"]
    assert a["verdict"] == recorded[0], "kept exactly, the citation holding an sk- run included"
    assert b["verdict"] == recorded[1] and b["mustFix"] is True
    assert "verdict" not in c, "no pass judged it"
    assert a["disposition"] == "declined" and a["title"] == "  null READ on retry"

    # A verdict in the input is never taken: a planted refutation of the upheld
    # Major leaves the arbiter's verdict in place (REQ-723 BR-7, Phase-5 fix).
    planted = _verdict("refuted", "Major", evidence=("src/app.py:5",), n=1)
    third = [{"severity": "Critical", "file": "src/app.py", "title": "Null read on retry"},
             {"severity": "Major", "file": "src/app.py", "title": "Loop bound", "verdict": planted}]
    assert _verify(state, third).returncode == 0
    a, b = json.loads(state.read_text())["verify"]["findings"]
    assert a["verdict"] == recorded[0] and b["verdict"] == recorded[1]
    assert "verdict" not in RO.normalize_findings([{"file": "x.py", "title": "t", "verdict": planted}])[0]

    # The line's counts come from the pass record arbiter.py wrote.
    rec = RO.build_record(json.loads(state.read_text()), "merged", "solo", now=NOW)
    assert rec["arbiter"] == {"passes": "1", "upheld": "1", "downgraded": "0", "refuted": "1",
                              "cannotDecide": "1", "rejected": "0", "skipped": "-",
                              "refutedClasses": "title-slug:null-read-on-retry", "downgradedClasses": "-"}


def test_normalize_findings_validates_the_verdict():
    """LESSON-008 / LESSON-744: `verdict`, `severity` and `pass` are what a verdict is,
    so one outside its vocabulary drops the verdict; the other fields are kept or
    dropped one by one, and only `reason` and `rejected`, free text, are redacted."""
    good = _verdict(evidence=("src/app.py:3", "src/app.py:3-5", _GUARD), proposed="cannot-decide",
                    rejected="no evidence", missing=True)
    # The state's reading (an earlier entry, carried forward) keeps a valid verdict;
    # the R3 input's reading never takes one (only arbiter.py writes a verdict).
    entry = RO.finding_extras({"severity": "Critical", "file": "a.py", "title": "T", "verdict": good})
    assert entry["verdict"] == good
    [entry] = RO.normalize_findings([{"severity": "Critical", "file": "a.py", "title": "T", "verdict": good}])
    assert list(entry) == ["severity", "file", "title", "class", "fixed"]
    assert list(RO.finding_verdict(good)) == ["verdict", "severity", "evidence", "reason", "arbiterFamily",
                                              "pass", "at", "proposed", "rejected", "missing"]
    for bad in ("refuted", None, [], _verdict("cannot-decide"), _verdict("dismissed"),
                _verdict(severity="Blocker"), _verdict(severity="critical"), _verdict(n=3), _verdict(n=0),
                _verdict(n=True), _verdict(n="1")):
        assert "verdict" not in RO.finding_extras({"severity": "Major", "file": "a.py", "verdict": bad}), bad
    odd = _verdict(evidence=["../x.py:1", "src/app.py:3 and src/app.py:4", 7, "", "src/app.py",
                             "test:tests/test_app.py::", "x.py:1"] + ["y.py:%d" % i for i in range(1, 12)],
                   reason="see " + _KEY, arbiterFamily="Anthropic", at="yesterday", proposed="maybe",
                   rejected="key " + _KEY, missing="true")
    v = RO.finding_verdict(odd)
    assert v["evidence"] == ["x.py:1", "y.py:1", "y.py:2", "y.py:3"], "one token each, first ten only"
    assert v["reason"] == "see " + RO.REDACTED and v["rejected"] == "key " + RO.REDACTED
    assert v["arbiterFamily"] == "unknown"
    assert not any(k in v for k in ("at", "proposed", "missing"))
    assert RO.finding_verdict(_verdict(evidence="src/app.py:3", reason=5))["evidence"] == []
    assert RO.finding_verdict(_verdict(reason=5))["reason"] == ""


@needs_git
@pytest.mark.parametrize("cite,with_checker,without", [
    # A real citation whose path holds an sk- run of 20+: kept whole when HEAD has it.
    (_LONG + ":12", True, False),
    (_GUARD, True, True),
    ("src/app.py:3", True, True),
    # Not credential-shaped: the grammar suffices; whether it checks out is arbiter.py's
    # question, so a line that moved after a fix is not dropped from the record.
    ("src/app.py:99", True, True),
    # Credentials shaped like citations name nothing the repository holds (LESSON-916).
    (_LONG + ":99", False, False),
    (_KEY + ":12", False, False),
    ("AKIA" + "A" * 16 + "/x.py:3", False, False),
    ("ghp_" + "A" * 36 + "/x:12", False, False),
    ("test:a/b::" + _KEY, False, False),
    ("test:tests/test_app.py::" + _KEY, False, False),
])
def test_verdict_evidence_is_kept_only_when_it_is_no_credential(tmp_path, cite, with_checker, without):
    """An evidence entry is kept verbatim or dropped (LESSON-744). Its grammar never
    exempts it from redaction: one the credential chain matches is kept only when HEAD
    confirms the citation, and with no checkout to confirm it, it is dropped (LESSON-916)."""
    checker = RO._sibling("cross_family").DeclineChecker(_arbiter_repo(tmp_path))
    assert RO.evidence_ok(cite, checker) is with_checker
    assert RO.evidence_ok(cite) is without
    assert RO.finding_verdict(_verdict(evidence=[cite]), checker)["evidence"] == ([cite] if with_checker else [])


def test_record_verify_reattaches_arbiter_verdicts(tmp_path):
    """The workflow engine records `verify` after the arbiter: an entry with no
    verdict takes the full `verdict` object of the latest pass's item with its dedupe
    key, over any the input gave (an input verdict is never taken); an item whose verdict is not an object
    gives nothing; a malformed `arbiter` re-attaches nothing and fails nothing."""
    one = _verdict("upheld", "Critical", evidence=(), n=1)
    two = _verdict("refuted", "Critical", evidence=("src/app.py:3",), n=2)
    other = _verdict("downgraded", "Minor", evidence=("src/app.py:4",), n=1)
    item = lambda title, verdict: {"ref": "F1", "file": "src/app.py", "title": title, "class": "a-b",
                                   "verdict": verdict}
    arbiter = {"passes": [
        _pass_record(1, "ran", verdicts=[item("Null read", one), item("Loop Bound", other),
                                         item("Typo", "refuted")]),
        _pass_record(2, "ran", verdicts=[item("null  read", two)]),
    ], "observations": []}
    state = _write(tmp_path, _state(arbiter=arbiter))
    own = _verdict("upheld", "Major", evidence=(), n=1)
    findings = [{"severity": "Critical", "file": "src/app.py", "title": "Null read"},
                {"severity": "Major", "file": "src/app.py", "title": "loop bound"},
                {"severity": "Major", "file": "src/app.py", "title": "Typo"},
                {"severity": "Major", "file": "src/app.py", "title": "Own", "verdict": own},
                {"severity": "Major", "file": "src/b.py", "title": "Null read"}]
    assert _verify(state, findings).returncode == 0
    a, b, c, d, e = json.loads(state.read_text())["verify"]["findings"]
    assert a["verdict"] == two, "the latest pass wins"
    assert b["verdict"] == other
    assert "verdict" not in c and "verdict" not in d and "verdict" not in e
    for bad in ({"passes": "x"}, {"passes": [None, {"verdicts": "x"}]}, [], "x"):
        state = _write(tmp_path, _state(arbiter=bad))
        assert _verify(state, findings[:1]).returncode == 0, bad
        assert "verdict" not in json.loads(state.read_text())["verify"]["findings"][0]


def test_arbiter_counts_in_line(tmp_path):
    """REQ-723 BR-14 / AC-14: the line's `arbiter` object is derived from the state's
    pass records, last, after `crossFamily`: the passes with an outcome, the verdict
    counts summed over the passes that ran, and each skipped pass as `<pass>:<reason>`.
    Emit takes no flag for any of it; with no `arbiter` record there is no key."""
    counts = {"upheld": 3, "downgraded": 1, "refuted": 2, "cannotDecide": 1, "rejected": 1,
              "missing": 1, "discarded": 2}
    state = _state(crossFamilyReview={"adlc-toolkit": {"status": "ran"}},
                   arbiter={"passes": [_pass_record(1, "ran", counts),
                                       _pass_record(2, "skipped", reason="no-blocking-findings")],
                            "observations": [{"pass": 1, "file": "a.py", "title": "x"}]})
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert list(rec) == [k for k in RO.KEYS if k not in ("phaseSeconds", "phaseAgents", "panelSkips", "innovate", "adversary")], \
        "crossFamily, then arbiter, last"
    assert rec["arbiter"] == {"passes": "2", "upheld": "3", "downgraded": "1", "refuted": "2",
                              "cannotDecide": "1", "rejected": "1", "skipped": "2:no-blocking-findings", "refutedClasses": "-", "downgradedClasses": "-"}
    assert out.stdout.rstrip("\n").endswith(
        ',"arbiter":{"passes":"2","upheld":"3","downgraded":"1","refuted":"2","cannotDecide":"1",'
        '"rejected":"1","skipped":"2:no-blocking-findings","refutedClasses":"-","downgradedClasses":"-"}}')
    assert _run("emit", "--state", str(tmp_path / "pipeline-state.json"), "--terminal", "merged",
                "--engine", "solo", "--arbiter", "x").returncode == 2

    def summary(passes, **extra):
        return RO.build_record(_state(arbiter=dict({"passes": passes}, **extra)), "merged", "solo",
                               now=NOW)["arbiter"]

    both = summary([_pass_record(1, "ran", counts), _pass_record(2, "ran", {"upheld": 1, "refuted": 1})])
    assert (both["passes"], both["upheld"], both["refuted"], both["skipped"]) == ("2", "4", "3", "-")
    assert summary([_pass_record(1, "skipped", reason="subagent-mode"),
                    _pass_record(2, "skipped", reason="subagent-mode")])["skipped"] == \
        "1:subagent-mode,2:subagent-mode"
    # a pending pass has no outcome; a reason outside the vocabulary reads `-`; a pass
    # number outside 1|2, a non-count and a skipped pass's counts add nothing
    odd = summary([_pass_record(1, "skipped", {"upheld": 9}, reason="too-slow"),
                   _pass_record(2, "pending", {"upheld": 9}),
                   _pass_record(3, "ran", {"upheld": 9}),
                   dict(_pass_record(2, "ran"), counts={"upheld": "x", "refuted": True, "rejected": -1,
                                                        "downgraded": "2"}),
                   "junk"])
    assert odd == {"passes": "2", "upheld": "0", "downgraded": "2", "refuted": "0", "cannotDecide": "0",
                   "rejected": "0", "skipped": "1:-", "refutedClasses": "-", "downgradedClasses": "-"}
    assert summary([]) == {"passes": "0", "upheld": "0", "downgraded": "0", "refuted": "0",
                           "cannotDecide": "0", "rejected": "0", "skipped": "-", "refutedClasses": "-", "downgradedClasses": "-"}
    assert summary("x")["passes"] == "0"
    for absent in (_state(), _state(arbiter=None), _state(arbiter=[1])):
        assert "arbiter" not in RO.build_record(absent, "merged", "solo", now=NOW)
    # arbiter alone, with no cross-family review, still comes last
    alone = RO.encode(RO.build_record(_state(arbiter={"passes": []}), "merged", "solo", now=NOW))
    record = assert_structural(alone)
    assert list(record)[-2:] == ["elapsed_s", "arbiter"]


def test_arbiter_dispute_token(tmp_path):
    """REQ-723 BR-7 / AC-11: the solo run's fifth halt records its own token in the
    closed `blocked_reason` enum, so the log can count disputes."""
    assert "arbiter-dispute" in RO.BLOCKED_REASONS
    out = _run("emit", "--state", str(_write(tmp_path, _state())), "--terminal", "blocked",
               "--engine", "solo", "--reason", "arbiter-dispute")
    assert out.returncode == 0, out.stderr
    assert assert_structural(out.stdout)["blocked_reason"] == "arbiter-dispute"
    assert RO.build_record(_state(), "blocked", "solo", reason="ARBITER-DISPUTE", now=NOW)[
        "blocked_reason"] == "arbiter-dispute"
    # a non-halt terminal ignores it, as it ignores every reason
    assert RO.build_record(_state(), "merged", "solo", reason="arbiter-dispute", now=NOW)[
        "blocked_reason"] == ""
    assert RO.normalize_blocked_reason("arbiter") == "other", "only the token itself, not a prefix of it"


#: The emitted line for PRE_REQ723_STATE (a REQ-722 state: a cross-family review and
#: findings with source, disposition, declineReason, mustFix and line), captured from
#: run_outcome.py as it stood before REQ-723 (commit 5f8db4d).
PRE_REQ723_LINE = (
    '{"timestamp":"2026-10-29T12:00:00Z","skill":"proceed","step":"run-outcome","req":"REQ-722",'
    '"repo":"adlc-toolkit","engine":"solo","toolkit_version":"5.6.0","toolkit_sha":"b327ffd",'
    '"terminal":"merged","blocked_reason":"","validate_retries":"1","verify_loops":"2",'
    '"findings_critical":"1","findings_major":"1","findings_minor":"1","findings_nit":"0",'
    '"finding_classes":"a-b,LESSON-390,title-slug:stale-comment","lessons_cited":"LESSON-744,LESSON-916",'
    '"lessons_written":"NO_ENTRY","elapsed_s":"3600","crossFamily":{"findings":"2","cross_only":"1",'
    '"fixed":"1","declined":"1","repos":{"adlc-toolkit":{"status":"ran","reason":"-"}}}}'
)
PRE_REQ723_STATE = _state(
    req="REQ-722",
    repos={"adlc-toolkit": {"primary": True, "path": "/Users/x/GitHub/adlc-toolkit",
                            "worktree": "/Users/x/GitHub/adlc-toolkit/.worktrees/REQ-722"}},
    harness={"version": "5.6.0", "sha": "b327ffd"},
    validateAttempts={"phase1": 1, "phase3": 2},
    verify={"findings": [
        {"severity": "Critical", "file": "src/a.py", "title": "Missing bounds check", "class": "a-b",
         "fixed": False, "line": 12, "source": ["cross-family"], "disposition": "declined",
         "declineReason": "src/a.py:12 clamps the index", "mustFix": True},
        {"severity": "Major", "file": "src/b.py", "title": "Unused import", "class": "LESSON-390",
         "lessonId": "LESSON-390", "fixed": True, "source": ["cross-family", "panel"], "disposition": "fixed"},
        {"severity": "Minor", "file": "src/c.py", "title": "Stale comment", "class": "title-slug:stale-comment",
         "fixed": False, "source": ["panel"], "disposition": "deferred"},
    ], "loops": 2, "consolidatedAt": "2026-10-29T11:30:00Z"},
    crossFamilyReview={"adlc-toolkit": {"status": "ran", "implementerFamily": "anthropic",
                                        "reviewerFamily": "moonshot", "findingCount": 2,
                                        "droppedCount": 0, "declinedCount": 1}},
    lessons={"acknowledged": {"ids": ["LESSON-744", "LESSON-916"]}},
    lessonsWritten="NO_ENTRY",
    closeOut={"status": "ok"},
)


def test_pre_req723_state_line_unchanged(tmp_path, monkeypatch):
    """REQ-723 AC-17 / BR-11: a state written before REQ-723 (no `arbiter`, no `verdict`)
    emits the line it always did, byte for byte, re-records to the same entries, and never
    loads arbiter.py; its absent `arbiter` means no arbiter ran."""
    real = RO._sibling

    def no_arbiter(name):
        assert name != "arbiter", "a pre-REQ-723 state loaded arbiter.py"
        return real(name)

    monkeypatch.setattr(RO, "_sibling", no_arbiter)
    assert RO.encode(RO.build_record(PRE_REQ723_STATE, "merged", "solo", now=NOW)) == PRE_REQ723_LINE
    prior = PRE_REQ723_STATE["verify"]["findings"]
    assert RO.carry_forward(RO.normalize_findings(prior), prior) == prior
    assert RO.reattach_verdicts(RO.normalize_findings(prior), PRE_REQ723_STATE) == prior
    monkeypatch.undo()
    state = _write(tmp_path, PRE_REQ723_STATE)
    assert _verify(state, prior, "--loops", "2").returncode == 0
    after = json.loads(state.read_text())
    assert after["verify"]["findings"] == prior and "arbiter" not in after
    assert {k: v for k, v in after.items() if k != "verify"} == {
        k: v for k, v in PRE_REQ723_STATE.items() if k != "verify"}


@pytest.mark.parametrize("reason,expected", [
    ("arbiter-verdicts", "arbiter-verdicts"),
    ("arbiter verdicts refused", "arbiter-verdicts"),
    ("arbiter-dispute", "arbiter-dispute"),
    ("cross-family-dispositions", "cross-family-dispositions"),
    ("something else", "other"),
])
def test_arbiter_verdicts_hold_has_its_own_blocked_reason(reason, expected):
    """REQ-723 BR-13 (Phase-5 fix): the workflow engine's Phase-6 arbiter hold is
    counted as itself, as its cross-family sibling is, never as `other`."""
    assert RO.normalize_blocked_reason(reason) == expected


def test_r3_keeps_a_repo_id_and_drops_anything_else():
    """REQ-723 BR-5: a finding's repo travels to the arbiter's scope, so a sibling
    repo's finding is never refuted on the primary worktree's files."""
    [a, b, c] = RO.normalize_findings([{"file": "x.py", "title": "t", "repo": "api"},
                                       {"file": "x.py", "title": "u", "repo": "../etc"},
                                       {"file": "x.py", "title": "v"}])
    assert a["repo"] == "api" and "repo" not in b and "repo" not in c


def test_rerecord_keeps_a_finding_repo():
    """REQ-723 BR-5: a re-record that omits `repo` keeps the earlier record's, so
    Step D's call cannot move a sibling repo's finding onto the primary worktree,
    where its refutation would be judged; a repo the new record gives wins."""
    prior = RO.normalize_findings([{"file": "x.py", "title": "t", "repo": "api"},
                                   {"file": "y.py", "title": "u", "repo": "api"}])
    again = RO.normalize_findings([{"file": "x.py", "title": "t"},
                                   {"file": "y.py", "title": "u", "repo": "web"}])
    [a, b] = RO.carry_forward(again, prior)
    assert a["repo"] == "api" and b["repo"] == "web"


def test_arbiter_classes_in_line():
    """REQ-723 BR-14 "per class": the classes of the findings a stood refutation or
    downgrade retired, never one whose verdict was rejected or missing."""
    def finding(cls, kind, **extra):
        return {"severity": "Major", "file": "a.py", "title": cls, "class": cls,
                "verdict": dict(_verdict(kind, "Minor" if kind == "downgraded" else "Major"), **extra)}
    state = _state(arbiter={"passes": [_pass_record(1, "ran")]},
                   verify={"findings": [finding("null-deref", "refuted"), finding("off-by-one", "refuted"),
                                        finding("null-deref", "refuted"), finding("naming", "downgraded"),
                                        finding("rejected-one", "refuted", rejected="no evidence"),
                                        finding("missing-one", "upheld", missing=True),
                                        {"severity": "Major", "file": "b.py", "title": "t", "class": "plain"}],
                           "loops": 0})
    got = RO.build_record(state, "merged", "solo", now=NOW)["arbiter"]
    assert (got["refutedClasses"], got["downgradedClasses"]) == ("null-deref,off-by-one", "naming")


# --- REQ-740: the spec attack's `adversary` object and its halt token -----------------

_SPEC = ".adlc/specs/REQ-740-x/requirement.md"


def _attack(*findings, **extra):
    """A `specAttack` record that ran, as spec_attack.py writes it (TASK-359)."""
    record = {"status": "ran", "stage": "done", "spec": _SPEC, "base": "0" * 64,
              "verdict": "found problems", "at": "2026-12-15T00:00:00Z",
              "findings": [{"ref": "A%d" % n, "severity": sev, "confidence": "high", "location": "BR-1",
                            "breakScenario": "b", "refutationAttempt": "r", "disposition": disp}
                           for n, (sev, disp) in enumerate(findings, 1)]}
    record.update(extra)
    return record


#: A run whose attack found five problems: one of each disposition, two fixed, and a
#: fix that changed the spec, validated twice more after attempt 2.
ATTACKED = _attack(("critical", "fixed"), ("major", "declined"), ("minor", "deferred"),
                   ("major", "open-question"), ("minor", "fixed"), specChanged=True, revalidateFrom=2)
ATTACKED_OBJECT = {"attack": "ran", "verdict": "found problems", "critical": "1", "major": "2",
                   "minor": "2", "fixed": "2", "declined": "1", "deferred": "1", "openQuestions": "1",
                   "revalidations": "2"}


def test_adversary_object_in_line(tmp_path):
    """REQ-740 BR-11 / AC-11: the line carries `adversary`, spec_attack.summary's object,
    first among the optional keys and before `crossFamily` and `arbiter` (ADR-5): all
    strings, no `status`, no top-level key name. Every combination of the three optional
    objects comes out in KEYS order. With no `specAttack` there is no key."""
    state = _state(validateAttempts={"phase1": 4, "phase3": 1}, specAttack=ATTACKED,
                   crossFamilyReview={"adlc-toolkit": {"status": "ran"}},
                   arbiter={"passes": [_pass_record(1, "skipped", reason="no-blocking-findings")]})
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert list(rec) == [k for k in RO.KEYS if k not in ("phaseSeconds", "phaseAgents", "panelSkips", "innovate")]
    assert list(rec)[-3:] == ["adversary", "crossFamily", "arbiter"]
    assert rec["adversary"] == ATTACKED_OBJECT == RO._sibling("spec_attack").summary(state)
    assert re.search(r',"elapsed_s":"[0-9]+","adversary":\{', out.stdout)
    assert ',"adversary":{"attack":"ran","verdict":"found problems","critical":"1",' \
        '"major":"2","minor":"2","fixed":"2","declined":"1","deferred":"1","openQuestions":"1",' \
        '"revalidations":"2"},"crossFamily":{' in out.stdout
    # the object's keys name nothing the line names at its top level, and carry no `status`
    keys = set(ADVERSARY_KEYS)
    assert "status" not in keys and not keys & set(RO.KEYS)
    assert not keys & set(RO.COUNT_KEYS) and "adversary" not in RO.ARBITER_KEYS
    # emit takes no flag for it
    assert _run("emit", "--state", str(tmp_path / "pipeline-state.json"), "--terminal", "merged",
                "--engine", "solo", "--adversary", "x").returncode == 2

    # every optional tail, each object present or not: REQ-741's `innovate` and REQ-742's objects among them
    parts = {"phaseSeconds": {"phaseHistory": [{"phase": 0, "completedAt": "2026-10-29T11:01:00Z"}]},
             "phaseAgents": {"agentUsage": [{"phase": 5, "agent": "x", "tokens": None}]},
             "panelSkips": {"verify": {"panel": [{"agent": "test-auditor", "repo": "a",
                                                  "status": "skipped"}]}},
             "innovate": {"innovate": SHIPPED_RUN},
             "adversary": {"specAttack": ATTACKED},
             "crossFamily": {"crossFamilyReview": {"adlc-toolkit": {"status": "ran"}}},
             "arbiter": {"arbiter": {"passes": []}}}
    assert set(parts) == set(RO.OPTIONAL_KEYS)
    seen = []
    for mask in range(1 << len(RO.OPTIONAL_KEYS)):
        present = [k for i, k in enumerate(RO.OPTIONAL_KEYS) if mask & (1 << i)]
        extra = {}
        for key in present:
            extra.update(parts[key])
        record = assert_structural(RO.encode(RO.build_record(_state(**extra), "merged", "solo", now=NOW)))
        tail = [k for k in record if k in RO.OPTIONAL_KEYS]
        assert tail == present and list(record)[len(record) - len(tail):] == tail
        seen.append(tail)
    assert sorted(seen) == sorted(OPTIONAL_TAILS)

    # a skipped attack: its reason, no verdict, zero counts
    for reason in RO._sibling("spec_attack").SKIP_REASONS:
        skipped = RO.build_record(_state(specAttack={"status": "skipped", "skipReason": reason,
                                                     "at": "2026-12-15T00:00:00Z"}), "merged", "solo", now=NOW)
        assert skipped["adversary"] == dict.fromkeys(ADVERSARY_KEYS, "0") | {
            "attack": "skipped:" + reason, "verdict": "-"}
    # a clean attack, and one whose spec never changed: nothing fixed, no revalidation
    clean = RO.build_record(_state(validateAttempts={"phase1": 2}, specAttack=_attack(
        verdict="could not find a problem")), "merged", "solo", now=NOW)["adversary"]
    assert clean == dict.fromkeys(ADVERSARY_KEYS, "0") | {"attack": "ran", "verdict": "could not find a problem"}
    # a record spec_attack.py would not have written reads `-`, and the line is still emitted
    for bad in (None, "x", [1], {"status": "ran"}, dict(ATTACKED, verdict="maybe")):
        got = assert_structural(RO.encode(RO.build_record(_state(specAttack=bad), "blocked", "solo",
                                                          reason="other", now=NOW)))
        assert got["adversary"]["attack"] == "-" and got["adversary"]["critical"] == "0", bad
    # absent: no key, on every terminal
    for terminal in ("merged", "blocked", "failed"):
        assert "adversary" not in RO.build_record(_state(), terminal, "solo", now=NOW)


def test_adversary_questions_token(tmp_path):
    """REQ-740 BR-5 / ADR-8: Phase 1's open-question halt (halt #2) records its own token
    in the closed `blocked_reason` enum, from every engine, so the log counts Phase-1 halts
    apart from the reflector's. Unknown text still maps to `other`."""
    assert "adversary-questions" in RO.BLOCKED_REASONS and RO.BLOCKED_REASONS[-1] == "other"
    assert "adversary-questions" not in RO.EXEC_ONLY_REASONS
    state = _write(tmp_path, _state(specAttack=dict(ATTACKED, stage="questions")))
    for engine in RO.ENGINES:
        out = _run("emit", "--state", str(state), "--terminal", "blocked", "--engine", engine,
                   "--reason", "adversary-questions")
        assert out.returncode == 0, out.stderr
        rec = assert_structural(out.stdout)
        assert rec["blocked_reason"] == "adversary-questions", engine
        assert rec["adversary"]["openQuestions"] == "1"
    # the workflow engine's free text, in either spelling
    assert RO.normalize_blocked_reason("ADVERSARY-QUESTIONS") == "adversary-questions"
    assert RO.normalize_blocked_reason("adversary questions: who may delete?") == "adversary-questions"
    # must-not-fire: a prefix of the token, or other text, is `other`
    for text in ("adversary", "adversary-question", "questions from the adversary", "lane-check"):
        assert RO.normalize_blocked_reason(text) == "other", text
    # a non-halt terminal ignores it, as it ignores every reason
    assert RO.build_record(_state(), "merged", "solo", reason="adversary-questions", now=NOW)[
        "blocked_reason"] == ""


#: The emitted line for PRE_REQ740_STATE (a REQ-723 state: a cross-family review, an
#: arbiter pass record and no `specAttack`), captured from run_outcome.py as it stood
#: before REQ-740 (commit bcbfc10).
PRE_REQ740_LINE = (
    '{"timestamp":"2026-10-29T12:00:00Z","skill":"proceed","step":"run-outcome","req":"REQ-723",'
    '"repo":"adlc-toolkit","engine":"solo","toolkit_version":"5.7.0","toolkit_sha":"5f8db4d",'
    '"terminal":"merged","blocked_reason":"","validate_retries":"1","verify_loops":"1",'
    '"findings_critical":"1","findings_major":"0","findings_minor":"0","findings_nit":"0",'
    '"finding_classes":"a-b","lessons_cited":"LESSON-729","lessons_written":"NO_ENTRY",'
    '"elapsed_s":"3600","crossFamily":{"findings":"1","cross_only":"1","fixed":"1","declined":"0",'
    '"repos":{"adlc-toolkit":{"status":"ran","reason":"-"}}},"arbiter":{"passes":"1","upheld":"0",'
    '"downgraded":"0","refuted":"0","cannotDecide":"0","rejected":"0","skipped":"1:no-blocking-findings",'
    '"refutedClasses":"-","downgradedClasses":"-"}}'
)
PRE_REQ740_STATE = _state(
    req="REQ-723",
    repos={"adlc-toolkit": {"primary": True, "path": "/Users/x/GitHub/adlc-toolkit",
                            "worktree": "/Users/x/GitHub/adlc-toolkit/.worktrees/REQ-723"}},
    harness={"version": "5.7.0", "sha": "5f8db4d"},
    validateAttempts={"phase1": 2, "phase3": 1},
    verify={"findings": [
        {"severity": "Critical", "file": "src/a.py", "title": "Missing bounds check", "class": "a-b",
         "fixed": True, "source": ["cross-family"], "disposition": "fixed", "mustFix": True}],
        "loops": 1, "consolidatedAt": "2026-10-29T11:30:00Z"},
    crossFamilyReview={"adlc-toolkit": {"status": "ran", "implementerFamily": "anthropic",
                                        "reviewerFamily": "moonshot", "findingCount": 1,
                                        "droppedCount": 0, "declinedCount": 0}},
    arbiter={"passes": [{"pass": 1, "status": "skipped", "reason": "no-blocking-findings"}],
             "observations": []},
    lessons={"acknowledged": {"ids": ["LESSON-729"]}},
    lessonsWritten="NO_ENTRY",
    closeOut={"status": "ok"},
)


def test_pre_req740_state_line_unchanged(tmp_path, monkeypatch):
    """REQ-740 AC-11: a state with no `specAttack` emits the line it always did, byte for
    byte, through the CLI too, and never loads spec_attack.py."""
    real = RO._sibling

    def no_spec_attack(name):
        assert name != "spec_attack", "a pre-REQ-740 state loaded spec_attack.py"
        return real(name)

    monkeypatch.setattr(RO, "_sibling", no_spec_attack)
    assert RO.encode(RO.build_record(PRE_REQ740_STATE, "merged", "solo", now=NOW)) == PRE_REQ740_LINE
    assert RO.encode(RO.build_record(PRE_REQ723_STATE, "merged", "solo", now=NOW)) == PRE_REQ723_LINE
    monkeypatch.undo()
    out = _run("emit", "--state", str(_write(tmp_path, PRE_REQ740_STATE)), "--terminal", "merged",
               "--engine", "solo")
    assert out.returncode == 0, out.stderr
    line = json.loads(out.stdout)
    expected = json.loads(PRE_REQ740_LINE)
    assert {k: v for k, v in line.items() if k not in ("timestamp", "elapsed_s")} == {
        k: v for k, v in expected.items() if k not in ("timestamp", "elapsed_s")}
    assert list(line) == list(expected)


# --- REQ-742: per-phase seconds and agents ------------------------------------

def _hist(*entries):
    """`phaseHistory` from (phase, completedAt) pairs, or dicts passed through."""
    return [e if isinstance(e, dict) else {"phase": e[0], "name": f"p{e[0]}", "completedAt": e[1]}
            for e in entries]


def _ts(minutes):
    return (datetime.datetime(2026, 10, 29, 11, 0, 0, tzinfo=datetime.timezone.utc)
            + datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestPhaseSeconds:
    def test_nine_phases_sum_to_the_run(self):
        """AC-1, BR-8: phases 0-8 in order give 9 keys summing to completedAt(8) - startedAt;
        Phase 1's interval is everything up to its completion, the spec attack included."""
        history = _hist(*[(p, _ts(5 * (p + 1) + p)) for p in range(9)])
        rec = RO.build_record(_state(phaseHistory=history), "merged", "solo", now=NOW)
        assert_structural(RO.encode(rec))
        seconds = rec["phaseSeconds"]
        assert list(seconds) == [str(p) for p in range(9)]
        total = sum(int(v) for v in seconds.values())
        end = RO._parse_iso(history[-1]["completedAt"]) - RO._parse_iso("2026-10-29T11:00:00Z")
        assert abs(total - end.total_seconds()) <= 1
        assert seconds["1"] == str(11 * 60 - 5 * 60)

    def test_lite_skips_and_escalation(self):
        """AC-2, BR-2: a lite run's skipped 1-3 give no keys and still end the next interval;
        an escalation restarts the cursor at its `at`. Must-not-fire: neither yields a key."""
        lite = _hist((0, _ts(1)),
                     {"phase": 1, "completedAt": _ts(1), "skipped": "lite"},
                     {"phase": 2, "completedAt": _ts(1), "skipped": "lite"},
                     {"phase": 3, "completedAt": _ts(1), "skipped": "lite"},
                     (4, _ts(11)))
        assert RO.phase_seconds("2026-10-29T11:00:00Z", lite) == {0: 60, 4: 600}
        escalated = lite + [{"event": "escalated", "phase": 5, "at": _ts(20), "trigger": "x"},
                            (1, _ts(22))]
        escalated[-1] = {"phase": 1, "completedAt": _ts(22)}
        warnings = []
        assert RO.phase_seconds("2026-10-29T11:00:00Z", escalated, warnings) == {0: 60, 4: 600, 1: 120}
        assert warnings == []

    def test_repeated_completion_is_summed(self):
        """AC-8, BR-3: a resumed run with two Phase-4 completions reports one summed key, and an
        idle gap inside an interval is wall-clock, counted once."""
        history = _hist((0, _ts(1)), (1, _ts(2)), (2, _ts(3)), (3, _ts(4)),
                        (4, _ts(10)), (4, _ts(70)))
        rec = RO.build_record(_state(phaseHistory=history), "blocked", "solo", reason="other", now=NOW)
        assert rec["phaseSeconds"]["4"] == str(6 * 60 + 60 * 60)
        assert list(rec["phaseSeconds"]).count("4") == 1

    def test_bad_timestamps_drop_one_contribution(self, tmp_path):
        """AC-5, BR-6: a backwards interval and an unparseable timestamp each drop only their
        contribution, with one stderr line each, and the emit still exits 0. Must-not-fire: a
        well-ordered history prints nothing on stderr."""
        history = _hist((0, _ts(10)), (1, _ts(5)), (2, "not-a-time"), (3, _ts(15)))
        out = _run("emit", "--state", str(_write(tmp_path, _state(phaseHistory=history))),
                   "--terminal", "blocked", "--engine", "solo", "--reason", "other")
        assert out.returncode == 0
        rec = assert_structural(out.stdout)
        assert rec["phaseSeconds"] == {"0": "600", "3": "600"}
        lines = [l for l in out.stderr.splitlines() if l.startswith("run-outcome:")]
        assert len(lines) == 2 and "phase 1" in lines[0] and "phase 2" in lines[1]
        clean = _run("emit", "--state", str(_write(tmp_path, _state(phaseHistory=_hist((0, _ts(1)))))),
                     "--terminal", "merged", "--engine", "solo")
        assert clean.returncode == 0 and clean.stderr == ""

    def test_no_history_line_is_unchanged(self):
        """AC-3, BR-5: a state with no phaseHistory and no agentUsage emits exactly the line the
        emitter wrote before REQ-742, at a fixed time: no new key, elapsed_s as before."""
        state = _state(validateAttempts={"phase1": 2, "phase3": 1})
        rec = RO.build_record(state, "merged", "solo", now=NOW)
        assert "phaseSeconds" not in rec and "phaseAgents" not in rec
        assert list(rec) == [k for k in RO.KEYS if k not in RO.OPTIONAL_KEYS]
        assert rec["elapsed_s"] == "3600"
        assert RO.encode(rec).endswith(',"elapsed_s":"3600"}')

    def test_pr_ready_reads_the_worktree_copy(self, tmp_path):
        """AC-4, BR-1: the primary-path copy has no phaseHistory (R4 has not run); the worktree
        copy named in `repos` has phases 0-7, so a pr-ready line carries 8 keys. Must-not-fire:
        a relative worktree path, or a missing copy, is never read and gives no key."""
        worktree = tmp_path / "wt"
        spec = worktree / ".adlc" / "specs" / "REQ-648-x"
        spec.mkdir(parents=True)
        (spec / "pipeline-state.json").write_text(json.dumps(
            {"startedAt": "2026-10-29T11:00:00Z",
             "phaseHistory": _hist(*[(p, _ts(p + 1)) for p in range(8)])}), encoding="utf-8")
        primary = tmp_path / "primary" / ".adlc" / "specs" / "REQ-648-x"
        primary.mkdir(parents=True)
        state = _state()
        state["repos"]["adlc-toolkit"]["worktree"] = str(worktree)
        path = primary / "pipeline-state.json"
        path.write_text(json.dumps(state), encoding="utf-8")
        out = _run("emit", "--state", str(path), "--terminal", "pr-ready", "--engine", "solo")
        rec = assert_structural(out.stdout)
        assert list(rec["phaseSeconds"]) == [str(p) for p in range(8)]
        assert rec["elapsed_s"] != "-"
        state["repos"]["adlc-toolkit"]["worktree"] = "wt"
        path.write_text(json.dumps(state), encoding="utf-8")
        rel = assert_structural(_run("emit", "--state", str(path), "--terminal", "pr-ready",
                                     "--engine", "solo").stdout)
        assert "phaseSeconds" not in rel
        state["repos"]["adlc-toolkit"]["worktree"] = str(tmp_path / "gone")
        path.write_text(json.dumps(state), encoding="utf-8")
        gone = _run("emit", "--state", str(path), "--terminal", "pr-ready", "--engine", "solo")
        assert gone.returncode == 0 and "phaseSeconds" not in json.loads(gone.stdout)


class TestAgentUsage:
    def test_phase_agents_encoding(self, tmp_path):
        """BR-4, BR-11: per phase the entry count and token sum, `-` when any entry's tokens
        is null, every value a string; invalid entries in state are skipped."""
        usage = [{"phase": 5, "agent": "review-correctness", "tokens": 100, "at": _ts(1)},
                 {"phase": 5, "agent": "review-quality", "tokens": 50, "at": _ts(1)},
                 {"phase": 4, "agent": "implement", "tokens": None, "at": _ts(1)},
                 {"phase": 4, "agent": "implement", "tokens": 9, "at": _ts(1)},
                 {"phase": 9, "agent": "x", "tokens": 1}, {"phase": 5, "agent": "Bad Name", "tokens": 1},
                 {"phase": True, "agent": "x", "tokens": 1}]
        rec = assert_structural(RO.encode(RO.build_record(_state(agentUsage=usage), "merged", "workflow",
                                                          now=NOW)))
        assert rec["phaseAgents"] == {"4": {"agents": "2", "tokens": "-"},
                                      "5": {"agents": "2", "tokens": "150"}}
        line = RO.encode(RO.build_record(_state(agentUsage=usage, phaseHistory=_hist((0, _ts(1)))),
                                         "merged", "workflow", now=NOW))
        assert re.search(r',"elapsed_s":"[0-9]+","phaseSeconds":\{"0":"60"\},"phaseAgents":\{"4":', line)

    def test_record_agent_usage_validates_and_replaces(self, tmp_path):
        """The writer refuses any invalid entry and writes nothing; --replace drops one agent's
        earlier entries first, so a whole-transcript re-read never doubles."""
        path = _write(tmp_path, _state())
        good = json.dumps([{"phase": 5, "agent": "session", "tokens": 10}])
        assert _run("record-agent-usage", "--state", str(path), "--entries", "-", stdin=good).returncode == 0
        for bad in ([{"phase": 9, "agent": "a", "tokens": 1}], [{"phase": 1, "agent": "A", "tokens": 1}],
                    [{"phase": 1, "agent": "a", "tokens": -1}], [{"phase": 1, "agent": "a", "tokens": True}],
                    {"phase": 1}):
            out = _run("record-agent-usage", "--state", str(path), "--entries", "-", stdin=json.dumps(bad))
            assert out.returncode == 2, out.stderr
            assert ("nothing recorded" in out.stderr) or ("JSON array" in out.stderr), out.stderr
        assert len(json.loads(path.read_text())["agentUsage"]) == 1
        again = json.dumps([{"phase": 4, "agent": "session", "tokens": 3},
                            {"phase": 5, "agent": "session", "tokens": 12}])
        assert _run("record-agent-usage", "--state", str(path), "--entries", "-", "--replace", "session",
                    stdin=again).returncode == 0
        usage = json.loads(path.read_text())["agentUsage"]
        assert [(u["phase"], u["tokens"]) for u in usage] == [(4, 3), (5, 12)]
        assert all(RO.ISO_Z_RE.match(u["at"]) for u in usage)

    def test_record_phase_appends_a_stamped_entry(self, tmp_path):
        """BR-9's writer: one completion entry, stamped by the code; a bad phase is refused."""
        path = _write(tmp_path, _state(phaseHistory=_hist((0, _ts(1)))))
        out = _run("record-phase", "--state", str(path), "--phase", "1", "--name", "Validate `spec`;")
        assert out.returncode == 0, out.stderr
        history = json.loads(path.read_text())["phaseHistory"]
        assert history[-1]["phase"] == 1 and history[-1]["name"] == "Validate  spec"
        assert RO.ISO_Z_RE.match(history[-1]["completedAt"])
        assert _run("record-phase", "--state", str(path), "--phase", "9", "--name", "x").returncode == 2
        assert len(json.loads(path.read_text())["phaseHistory"]) == 2

    def test_fresh_clears_agent_usage(self, tmp_path):
        """AC-6, BR-10: record-harness --fresh clears agentUsage; a resume (no --fresh) keeps it."""
        path = _write(tmp_path, _state(agentUsage=[{"phase": 5, "agent": "a", "tokens": 1, "at": _ts(1)}]))
        assert _run("record-harness", "--state", str(path), "--toolkit-root", str(tmp_path)).returncode == 0
        assert "agentUsage" in json.loads(path.read_text())
        assert _run("record-harness", "--state", str(path), "--toolkit-root", str(tmp_path),
                    "--fresh").returncode == 0
        assert "agentUsage" not in json.loads(path.read_text())

    def test_wrapper_passes_the_writers_through(self, tmp_path):
        """emit-run-outcome.sh hands record-phase and record-agent-usage to the module, and still
        exits 0 when one is refused."""
        path = _write(tmp_path, _state())
        sh = DELEGATE_DIR / "emit-run-outcome.sh"
        ok = subprocess.run(["sh", str(sh), "record-phase", "--state", str(path), "--phase", "0",
                             "--name", "Step 0"], capture_output=True, text=True)
        assert ok.returncode == 0 and "phaseHistory: phase 0" in ok.stdout
        bad = subprocess.run(["sh", str(sh), "record-agent-usage", "--state", str(path), "--entries", "-"],
                             input="[1]", capture_output=True, text=True)
        assert bad.returncode == 0 and "state not updated" in bad.stderr


def test_req742_record_phase_start_sets_started_at_once(tmp_path):
    """record-phase --start sets startedAt when absent and keeps it on a resume; it takes no
    --phase or --name."""
    path = _write(tmp_path, {"req": "REQ-742"})
    assert _run("record-phase", "--state", str(path), "--start").returncode == 0
    first = json.loads(path.read_text())["startedAt"]
    assert RO.ISO_Z_RE.match(first)
    state = json.loads(path.read_text()); state["startedAt"] = "2026-01-01T00:00:00Z"
    path.write_text(json.dumps(state))
    assert _run("record-phase", "--state", str(path), "--start").returncode == 0
    assert json.loads(path.read_text())["startedAt"] == "2026-01-01T00:00:00Z"
    assert _run("record-phase", "--state", str(path), "--start", "--phase", "0").returncode == 2
    assert _run("record-phase", "--state", str(path), "--phase", "0").returncode == 2


def test_req742_a_missing_start_drops_only_the_first_interval():
    """Phase-5 fix (BR-6): an absent or malformed startedAt drops phase 0's contribution only;
    every later phase still has its seconds, and only a malformed one warns."""
    history = _hist((0, _ts(1)), (1, _ts(4)), (2, _ts(10)))
    warnings = []
    assert RO.phase_seconds(None, history, warnings) == {1: 180, 2: 360} and warnings == []
    assert RO.phase_seconds("garbage", history, warnings) == {1: 180, 2: 360}
    assert len(warnings) == 1 and "startedAt" in warnings[0]
    assert RO.phase_seconds(None, [{"event": "escalated", "at": _ts(2)}, (lambda e: e)(
        {"phase": 1, "completedAt": _ts(5)})]) == {1: 180}


def test_req742_fractional_timestamps_sum_to_the_run():
    """Phase-5 fix (AC-1): with sub-second timestamps the per-phase seconds still sum exactly to
    the run's whole-second span."""
    start = "2026-10-29T11:00:00.900Z"
    stamps = ["2026-10-29T11:00:01.100Z", "2026-10-29T11:00:02.950Z", "2026-10-29T11:00:04.050Z",
              "2026-10-29T11:00:05.990Z"]
    seconds = RO.phase_seconds(start, [{"phase": p, "completedAt": t} for p, t in enumerate(stamps)])
    assert sum(seconds.values()) == 5


def test_req742_record_phase_start_fresh_resets_the_run(tmp_path):
    """Phase-5 fix (BR-10): --start --fresh restamps startedAt and clears phaseHistory and
    agentUsage; plain --start keeps all three; --fresh alone is refused."""
    old = {"req": "REQ-742", "startedAt": "2026-01-01T00:00:00Z", "phaseHistory": _hist((0, _ts(1))),
           "agentUsage": [{"phase": 0, "agent": "a", "tokens": None, "at": _ts(1)}]}
    path = _write(tmp_path, old)
    assert _run("record-phase", "--state", str(path), "--start").returncode == 0
    assert json.loads(path.read_text()) == old
    assert _run("record-phase", "--state", str(path), "--fresh").returncode == 2
    assert _run("record-phase", "--state", str(path), "--start", "--fresh").returncode == 0
    fresh = json.loads(path.read_text())
    assert "phaseHistory" not in fresh and "agentUsage" not in fresh
    assert fresh["startedAt"] != old["startedAt"] and RO.ISO_Z_RE.match(fresh["startedAt"])


# --- REQ-741 BR-21 / ADR-10: the innovate object ---------------------------------------

def _innovate(status, stage="done", run=1, entries=None, **extra):
    """An `innovate` record as innovate.py writes it: three stances, the given entries."""
    record = {"version": 1, "status": status, "stage": stage, "run": run, "slug": "thing",
              "reqBranch": "feat/REQ-741-thing", "pending": None, "halts": {},
              "stances": [{"name": name, "directive": "d"} for name in ("minimal", "ideal", "invert")],
              "entries": entries or {}, "history": []}
    record.update(extra)
    return record


#: A run whose operator picked the recommended entry and shipped it: the winner's line.
SHIPPED_RUN = _innovate(
    "shipped", run=2,
    entries={"minimal": {"state": "runner-up"}, "ideal": {"state": "winner"},
             "invert": {"state": "eliminated", "eliminationReason": "gate-files-changed"}},
    scorecard={"recommendation": "ideal"}, pick={"stance": "ideal", "match": "matched",
                                                 "at": "2026-12-15T00:00:00Z"})
SHIPPED_OBJECT = {"run": "r2", "stances": "minimal,ideal,invert",
                  "entries": "minimal:runner-up;ideal:winner;invert:eliminated:gate-files-changed",
                  "recommendation": "ideal", "pick": "ideal", "match": "matched", "outcome": "shipped",
                  "sizing": "-", "proposedTeams": "-", "confirmedTeams": "3", "sizingAnswer": "-"}
#: A run no entry survived: every entry eliminated, no recommendation, no pick.
STOPPED_RUN = _innovate(
    "stopped", stage="mechanical", run=1, stopReason="no-survivors", outcome="stopped",
    entries={"minimal": {"state": "eliminated", "eliminationReason": "build-failed"},
             "ideal": {"state": "eliminated", "eliminationReason": "acceptance-failed"},
             "invert": {"state": "eliminated", "eliminationReason": "existing-tests-failed"}})
STOPPED_OBJECT = {"run": "r1", "stances": "minimal,ideal,invert",
                  "entries": "minimal:eliminated:build-failed;ideal:eliminated:acceptance-failed;"
                             "invert:eliminated:existing-tests-failed",
                  "recommendation": "-", "pick": "-", "match": "-", "outcome": "stopped",
                  "sizing": "-", "proposedTeams": "-", "confirmedTeams": "3", "sizingAnswer": "-"}

#: The line for a REQ-740 state with every optional object but `innovate`, captured from
#: run_outcome.py as it stood before REQ-741 (commit 5a8ce6a).
PRE_REQ741_LINE = (
    '{"timestamp":"2026-10-29T12:00:00Z","skill":"proceed","step":"run-outcome","req":"REQ-723",'
    '"repo":"adlc-toolkit","engine":"solo","toolkit_version":"5.7.0","toolkit_sha":"5f8db4d",'
    '"terminal":"merged","blocked_reason":"","validate_retries":"1","verify_loops":"1",'
    '"findings_critical":"1","findings_major":"0","findings_minor":"0","findings_nit":"0",'
    '"finding_classes":"a-b","lessons_cited":"LESSON-729","lessons_written":"NO_ENTRY",'
    '"elapsed_s":"3600","adversary":{"attack":"ran","verdict":"found problems","critical":"1",'
    '"major":"2","minor":"2","fixed":"2","declined":"1","deferred":"1","openQuestions":"1",'
    '"revalidations":"0"},"crossFamily":{"findings":"1","cross_only":"1","fixed":"1","declined":"0",'
    '"repos":{"adlc-toolkit":{"status":"ran","reason":"-"}}},"arbiter":{"passes":"1","upheld":"0",'
    '"downgraded":"0","refuted":"0","cannotDecide":"0","rejected":"0","skipped":"1:no-blocking-findings",'
    '"refutedClasses":"-","downgradedClasses":"-"}}'
)


def test_innovate_object_on_line(tmp_path, monkeypatch):
    """REQ-741 BR-21 / AC-20 / ADR-10: the line carries `innovate`, innovate.summary's object,
    first among the optional keys and before the adversary's: the keys `run`, `stances`,
    `entries`, `recommendation`, `pick`, `match` and `outcome`, all strings, no `status`. A
    stop is `--terminal failed --engine solo` with `outcome: stopped`. Benign: a state with
    no `innovate` key gives the line it gave before REQ-741, byte for byte, and never loads
    innovate.py."""
    inn = RO._sibling("innovate")
    assert INNOVATE_KEYS == inn.SUMMARY_KEYS and "status" not in INNOVATE_KEYS
    assert "innovate" not in RO.RUN_KEYS, "record-harness --fresh never clears the run number"
    base = dict(PRE_REQ740_STATE, specAttack=ATTACKED)

    # the winner's line: every optional object, `innovate` first
    state = dict(base, innovate=SHIPPED_RUN)
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    # No phaseHistory, agentUsage or verify.panel here, so those three objects are absent.
    assert list(rec) == [k for k in RO.KEYS if k not in ("phaseSeconds", "phaseAgents", "panelSkips")]
    assert rec["innovate"] == SHIPPED_OBJECT == inn.summary(state)
    assert re.search(r',"elapsed_s":"[0-9]+","innovate":\{"run":"r2","stances":"minimal,ideal,invert",'
                     r'"entries":"minimal:runner-up;ideal:winner;invert:eliminated:gate-files-changed",'
                     r'"recommendation":"ideal","pick":"ideal","match":"matched","outcome":"shipped",'
                     r'"sizing":"-","proposedTeams":"-","confirmedTeams":"3","sizingAnswer":"-"\},'
                     r'"adversary":\{', out.stdout)
    # the rest of the line is the line without the object
    built = RO.build_record(state, "merged", "solo", now=NOW)
    assert RO.encode({k: v for k, v in built.items() if k != "innovate"}) == PRE_REQ741_LINE

    # a stop: one line, failed from the solo engine, outcome stopped
    stopped = _write(tmp_path, dict(base, innovate=STOPPED_RUN))
    out = _run("emit", "--state", str(stopped), "--terminal", "failed", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert (rec["terminal"], rec["engine"]) == ("failed", "solo")
    assert rec["innovate"] == STOPPED_OBJECT and rec["innovate"]["outcome"] == "stopped"
    assert "stopped" not in RO.TERMINALS, "a stop is not a terminal of its own (ADR-10)"

    # every outcome the record can carry, and a pick the operator overrode or declined
    for status, outcome in (("in-progress", "in-progress"), ("released", "released"),
                            ("drafting", "-")):
        got = RO.build_record(_state(innovate=_innovate(status, stage="teams")), "blocked", "solo",
                              reason="other", now=NOW)["innovate"]
        assert got["outcome"] == outcome and got["run"] == "r1", (status, got)
    tie = _innovate("shipped", scorecard={"recommendation": "tie", "tie": ["minimal", "ideal"]},
                    pick={"stance": "invert", "match": "overridden"},
                    entries={"invert": {"state": "winner"}})
    got = RO.build_record(_state(innovate=tie), "merged", "solo", now=NOW)["innovate"]
    assert (got["recommendation"], got["pick"], got["match"], got["entries"]) == (
        "tie:minimal,ideal", "invert", "overridden", "invert:winner")
    declined = _innovate("stopped", pick={"stance": None, "match": "no-recommendation"})
    got = RO.build_record(_state(innovate=declined), "failed", "solo", now=NOW)["innovate"]
    assert (got["pick"], got["match"], got["entries"]) == ("none", "no-recommendation", "-")

    # a record innovate.py would not have written reads `-` throughout, and the line is emitted
    for bad in (None, "x", [1], {"status": "stopped"}, dict(SHIPPED_RUN, status="maybe")):
        got = assert_structural(RO.encode(RO.build_record(_state(innovate=bad), "failed", "solo", now=NOW)))
        assert got["innovate"] == dict.fromkeys(INNOVATE_KEYS, "-"), bad
    # emit takes no flag for it
    assert _run("emit", "--state", str(stopped), "--terminal", "failed", "--engine", "solo",
                "--innovate", "x").returncode == 2

    # benign: no `innovate` key, the line of today, and innovate.py is never loaded
    real = RO._sibling

    def no_innovate(name):
        assert name != "innovate", "a state with no innovate key loaded innovate.py"
        return real(name)

    monkeypatch.setattr(RO, "_sibling", no_innovate)
    assert RO.encode(RO.build_record(base, "merged", "solo", now=NOW)) == PRE_REQ741_LINE
    assert RO.encode(RO.build_record(PRE_REQ740_STATE, "merged", "solo", now=NOW)) == PRE_REQ740_LINE
    assert RO.encode(RO.build_record(PRE_REQ723_STATE, "merged", "solo", now=NOW)) == PRE_REQ723_LINE
    for terminal in ("merged", "blocked", "failed"):
        assert "innovate" not in RO.build_record(_state(), terminal, "solo", now=NOW)


# --- REQ-745 BR-8: verify.panel and panelSkips ---------------------------------------

def _panel_entry(agent, repo, status, **extra):
    entry = {"agent": agent, "repo": repo, "status": status, "at": "2026-12-17T00:00:00Z"}
    if status == "skipped":
        entry.update(rule=extra.pop("rule", "security-prose-only"), reason=extra.pop("reason", "prose only"))
    else:
        entry.update(model=extra.pop("model", "inherit"))
    entry.update(extra)
    return entry


PANEL_ORDER = ("reflector", "correctness-reviewer", "quality-reviewer", "architecture-reviewer",
               "test-auditor", "security-auditor")


def _panel(repo, skipped):
    return [_panel_entry(a, repo, "skipped" if a in skipped else "dispatched") for a in PANEL_ORDER]


def test_panel_skips_on_line(tmp_path):
    """REQ-745 BR-8: a state with `verify.panel` emits `panelSkips` right after `phaseAgents`
    and before `innovate`, the four routable reviewers in panel order, each the count of its
    `skipped` entries summed over repos, as strings. No `status` key, and no key any reader
    or other object names. Benign path: a state without `verify.panel`, or with an empty
    one, emits no key and the line is byte-identical to the line without it."""
    panel = _panel("adlc-toolkit", {"test-auditor", "security-auditor"}) + \
        _panel("sibling", {"security-auditor"})
    panel.append(_panel_entry("security-auditor", "third", "dispatched", rerouted=True))
    state = _state(verify={"findings": [], "loops": 0, "panel": panel},
                   agentUsage=[{"phase": 5, "agent": "x", "tokens": 3}], innovate=SHIPPED_RUN)
    out = _run("emit", "--state", str(_write(tmp_path, state)), "--terminal", "merged", "--engine", "solo")
    assert out.returncode == 0, out.stderr
    rec = assert_structural(out.stdout)
    assert rec["panelSkips"] == {"quality-reviewer": "0", "architecture-reviewer": "0",
                                 "test-auditor": "1", "security-auditor": "2"}
    keys = list(rec)
    assert keys.index("panelSkips") == keys.index("phaseAgents") + 1
    assert keys.index("innovate") == keys.index("panelSkips") + 1
    assert ',"panelSkips":{"quality-reviewer":"0","architecture-reviewer":"0","test-auditor":"1",' \
        '"security-auditor":"2"},"innovate":{' in out.stdout
    # the object's keys name nothing a reader or another object names, and carry no `status`
    keys = set(RO.ROUTABLE_AGENTS)
    assert "status" not in keys and not keys & set(RO.KEYS)
    assert not keys & (set(ADVERSARY_KEYS) | set(INNOVATE_KEYS) | set(RO.CROSS_FAMILY_COUNTS)
                       | set(RO.ARBITER_KEYS) | {"agents", "tokens", "reason"})
    # entries that are not a skip record count nowhere; reflector/correctness are never keys
    odd = [None, "x", {"agent": "security-auditor"}, {"agent": "reflector", "status": "skipped"},
           {"agent": 7, "status": "skipped"}, {"agent": "quality-reviewer", "status": "SKIPPED"}]
    got = RO.build_record(_state(verify={"panel": odd}), "merged", "solo", now=NOW)["panelSkips"]
    assert got == dict.fromkeys(RO.ROUTABLE_AGENTS, "0")
    # benign: no verify.panel (or an empty one, or not a list): no key, the line unchanged
    base = RO.encode(RO.build_record(_state(verify={"findings": [], "loops": 0}), "merged", "solo", now=NOW))
    assert "panelSkips" not in base
    for panel_value in ([], None, {"a": 1}, "x"):
        line = RO.encode(RO.build_record(_state(verify={"findings": [], "loops": 0, "panel": panel_value}),
                                         "merged", "solo", now=NOW))
        assert line == base, panel_value
    assert "panelSkips" not in RO.build_record(_state(), "merged", "solo", now=NOW)


def test_record_verify_keeps_panel(tmp_path):
    """REQ-745: `record-verify` rebuilds `verify` from the findings but keeps the
    `verify.panel` panel_route.py wrote, entry for entry; a state with no panel gains none."""
    panel = _panel("adlc-toolkit", {"security-auditor"})
    state = _write(tmp_path, _state(verify={"loops": 1, "findings": [], "panel": panel}))
    findings = [{"severity": "Major", "file": "a.py", "title": "Race", "class": "race"}]
    out = _run("record-verify", "--state", str(state), "--findings", "-", "--loops", "2",
               stdin=json.dumps(findings))
    assert out.returncode == 0, out.stderr
    v = json.loads(state.read_text())["verify"]
    assert v["panel"] == panel and v["loops"] == 2 and len(v["findings"]) == 1
    # a second record keeps it again
    assert _run("record-verify", "--state", str(state), "--findings", "-", stdin="[]").returncode == 0
    assert json.loads(state.read_text())["verify"]["panel"] == panel
    rec = assert_structural(_run("emit", "--state", str(state), "--terminal", "merged",
                                 "--engine", "solo").stdout)
    assert rec["panelSkips"]["security-auditor"] == "1"
    # no panel before: none after
    bare = _write(tmp_path, _state(verify={"loops": 0, "findings": []}), name="bare.json")
    assert _run("record-verify", "--state", str(bare), "--findings", "-", stdin="[]").returncode == 0
    assert "panel" not in json.loads(bare.read_text())["verify"]


def test_panel_route_blocked_reason_is_accepted(tmp_path):
    """REQ-745 BR-10: `panel-route`, the workflow engine's Phase-6 hold, is a closed
    blocked_reason: a blocked line carries it, and the CLI accepts it on emit."""
    assert "panel-route" in RO.BLOCKED_REASONS
    assert RO.BLOCKED_REASONS.index("panel-route") == RO.BLOCKED_REASONS.index("other") - 1
    rec = RO.build_record(_state(), "blocked", "workflow", reason="panel-route", now=NOW)
    assert rec["blocked_reason"] == "panel-route"
    out = _run("emit", "--state", str(_write(tmp_path, _state())), "--terminal", "blocked",
               "--engine", "workflow", "--reason", "panel-route")
    assert out.returncode == 0, out.stderr
    assert assert_structural(out.stdout)["blocked_reason"] == "panel-route"
    # must-not-fire: a reason that only mentions a panel is not this hold
    assert RO.normalize_blocked_reason("the panel ran long") == "other"
