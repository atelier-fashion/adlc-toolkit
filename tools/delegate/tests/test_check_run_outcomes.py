"""Fixture tests for tools/delegate/check-run-outcomes.sh (REQ-648 BR-7, BR-8).

Every case points $ADLC_RUN_OUTCOMES_LOG into tmp_path so the real log under
~/Library/Logs is never read. Lines are built by run_outcome.build_record where
the content matters, so a fixture cannot drift from what the emitter writes, and
by hand where the case is about a malformed or legacy line.
"""

import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DELEGATE_DIR = REPO_ROOT / "tools" / "delegate"
CHECK = str(DELEGATE_DIR / "check-run-outcomes.sh")

sys.path.insert(0, str(DELEGATE_DIR))
import run_outcome as RO  # noqa: E402

NOW = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def line(req, classes=(), terminal="merged", version="5.4.0", when=None, severity="Major",
         loops=0, attempts=None, reason="", engine="legacy"):
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "verify": {"findings": [{"severity": severity, "class": c, "title": c} for c in classes],
                        "loops": loops},
             "validateAttempts": attempts or {}}
    rec = RO.build_record(state, terminal, engine, reason=reason, now=when or NOW)
    rec["req"] = req  # the AC-5 fixture names REQ-1..REQ-3, which the emitter would not
    return RO.encode(rec)


def run(tmp_path, lines, *args, shell=None):
    log = tmp_path / "run-outcomes.log"
    if lines is not None:
        log.write_text("".join(entry + "\n" for entry in lines), encoding="utf-8")
    env = dict(os.environ, ADLC_RUN_OUTCOMES_LOG=str(log))
    cmd = [shell, CHECK, *args] if shell else [CHECK, *args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def rows(out):
    return [r.split("\t") for r in out.stdout.splitlines()]


# --- BR-7 / AC-5 / AC-6: Recurrence -------------------------------------------------

def test_recurrence_lesson_tier_and_no_record(tmp_path):
    log = [
        line("REQ-1", ["LESSON-390", "unique-one"]),
        line("REQ-2", ["LESSON-390", "unique-two"]),
    ]
    out = run(tmp_path, log, "--reqs", "REQ-1,REQ-2,REQ-3", "--recurrence")
    assert out.returncode == 0, out.stderr
    got = out.stdout.splitlines()
    assert got[0] == "LESSON-390\t2\t3\tlesson"
    assert got[1:3] == ["unique-one\t1\t3\treviewer", "unique-two\t1\t3\treviewer"]
    assert got[3] == "REQ-3\tno-record"
    assert len(got) == 4


def test_recurrence_reviewer_and_title_slug_tiers(tmp_path):
    legacy = {"req": "REQ-3", "verify": {"findings": [{"severity": "Minor", "title": "Unquoted variable in fence"}]}}
    log = [
        line("REQ-1", ["cross-fence-shell-state"]),
        line("REQ-2", ["cross-fence-shell-state"]),
        RO.encode({**RO.build_record(legacy, "merged", "solo", now=NOW), "req": "REQ-3"}),
    ]
    out = run(tmp_path, log, "--recurrence", "--reqs", "REQ-1,REQ-2,REQ-3")
    got = out.stdout.splitlines()
    assert got[0] == "cross-fence-shell-state\t2\t3\treviewer"
    assert got[1] == "title-slug:unquoted-variable-in-fence\t1\t3\ttitle-slug"
    assert len(got) == 2, "every listed REQ has a line, so no no-record rows"


def test_latest_line_per_req_wins(tmp_path):
    """A resumed run's earlier blocked line is not counted once it merges (BR-2)."""
    log = [
        line("REQ-1", ["early-only-class"], terminal="blocked", reason="merge-conflict"),
        line("REQ-2", ["shared-class"]),
        line("REQ-1", ["shared-class"]),
    ]
    out = run(tmp_path, log, "--recurrence", "--reqs", "REQ-1,REQ-2")
    assert out.stdout.splitlines() == ["shared-class\t2\t2\treviewer"]
    # the summary counts the same REQ once, as merged
    summary = rows(run(tmp_path, log))
    assert summary[1][:6] == ["5.4.0", "2", "2", "0", "0", "0"]


def test_recurrence_counts_a_class_once_per_req(tmp_path):
    log = [line("REQ-1", ["dup-class", "dup-class"])]
    assert run(tmp_path, log, "--recurrence", "--reqs", "REQ-1").stdout.splitlines() == ["dup-class\t1\t1\treviewer"]


def test_recurrence_missing_log_is_all_no_record(tmp_path):
    out = run(tmp_path, None, "--recurrence", "--reqs", "REQ-101,REQ-102,REQ-101")
    assert out.returncode == 0
    assert out.stdout.splitlines() == ["REQ-101\tno-record", "REQ-102\tno-record"]


def test_recurrence_usage(tmp_path):
    assert run(tmp_path, [], "--recurrence").returncode == 2
    assert run(tmp_path, [], "--recurrence", "--reqs", "REQ-1,rm -rf").returncode == 2
    assert run(tmp_path, [], "--bogus").returncode == 2


# --- BR-8 / AC-9: the window summary ---------------------------------------------------

def test_summary_exit_contract(tmp_path):
    # log absent: rc 0, nothing at all (the /analyze silent skip)
    absent = run(tmp_path, None)
    assert (absent.returncode, absent.stdout, absent.stderr) == (0, "", "")
    # present, nothing inside the window
    old = NOW - datetime.timedelta(days=30)
    stale = run(tmp_path, [line("REQ-101", when=old)], "--window", "7d")
    assert (stale.returncode, stale.stdout) == (0, "no runs in 7d window\n")
    empty = run(tmp_path, [])
    assert (empty.returncode, empty.stdout) == (0, "no runs in 7d window\n")
    # corrupt: non-empty lines, none parses
    corrupt = run(tmp_path, ["not json", '{"skill":"wrapup","step":"x"}'])
    assert corrupt.returncode == 1 and corrupt.stdout == ""
    assert corrupt.stderr.startswith("check-run-outcomes:")
    # benign: one good line among garbage is data, not corruption
    mixed = run(tmp_path, ["garbage", line("REQ-101")])
    assert mixed.returncode == 0 and rows(mixed)[1][0] == "5.4.0"
    # a wider window brings the old line back
    assert rows(run(tmp_path, [line("REQ-101", when=old)], "--window", "60d"))[1][1] == "1"


def test_summary_groups_by_toolkit_version(tmp_path):
    log = [
        line("REQ-101", ["LESSON-390", "a-class"], version="5.3.1", attempts={"phase1": 3}, loops=1),
        line("REQ-102", ["LESSON-390"], version="5.3.1", terminal="blocked", reason="merge-conflict"),
        line("REQ-103", [], version="5.4.0", terminal="pr-ready", severity="Nit"),
    ]
    out = run(tmp_path, log, "--window", "7d")
    assert out.returncode == 0, out.stderr
    table = rows(out)
    assert table[0] == OLD_HEADER + ["rejected"]
    v531, v540 = table[1], table[2]
    assert v531[:6] == ["5.3.1", "2", "1", "0", "1", "0"]
    assert v531[6:8] == ["1.00", "0.50"]
    assert v531[8:12] == ["0", "3", "0", "0"]
    assert v531[12] == "LESSON-390=2,a-class=1"
    assert v540[:6] == ["5.4.0", "1", "0", "1", "0", "0"] and v540[12] == "-"
    assert v531[13] == v540[13] == "0"


# REQ-648's header. REQ-719 adds `rejected` after it, so none of these moves.
OLD_HEADER = ["toolkit_version", "runs", "merged", "pr_ready", "blocked", "failed",
              "mean_validate_retries", "verify_loop_rate", "critical", "major", "minor",
              "nit", "top_classes"]


def _legacy_failed_other(req, version):
    """A line exactly as REQ-648 wrote it, by hand: how a run rejected before
    REQ-719 is recorded (`failed` / `other`). No line is ever rewritten."""
    ts = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    return ('{"timestamp":"' + ts + '","skill":"proceed","step":"run-outcome","req":"' + req + '",'
            '"repo":"adlc-toolkit","engine":"exec","toolkit_version":"' + version + '",'
            '"toolkit_sha":"c013262","terminal":"failed","blocked_reason":"other",'
            '"validate_retries":"0","verify_loops":"0","findings_critical":"0",'
            '"findings_major":"0","findings_minor":"0","findings_nit":"0",'
            '"finding_classes":"","lessons_cited":"","lessons_written":"","elapsed_s":"-"}')


def _req719_logs():
    """Lines from before REQ-719, then the same log with the new values added."""
    before = [
        line("REQ-101", ["a-class"], version="5.4.0", attempts={"phase1": 2}, loops=1),
        line("REQ-102", ["a-class"], version="5.4.0", terminal="blocked", reason="merge-conflict"),
        _legacy_failed_other("REQ-103", "5.4.0"),
        line("REQ-104", [], version="5.5.0", terminal="pr-ready"),
    ]
    new = [
        line("REQ-105", ["b-class"], version="5.5.0", terminal="rejected", engine="exec",
             severity="Minor", attempts={"phase3": 3}, loops=1),
        line("REQ-106", [], version="5.5.0", terminal="failed", engine="exec", reason="aborted"),
        # blocked, answered, relaunched, then declined at the gate: the latest line wins
        line("REQ-107", ["c-class"], version="5.5.0", terminal="blocked", engine="exec",
             reason="merge-conflict"),
        line("REQ-107", ["c-class"], version="5.5.0", terminal="rejected", engine="exec"),
    ]
    return before, new


def test_req719_rejected_has_its_own_last_column(tmp_path):
    before, new = _req719_logs()

    # must-not-fire: a log with only older lines parses as before, with 0 in the new column
    old = run(tmp_path, before)
    assert old.returncode == 0, old.stderr
    old_table = rows(old)
    assert old_table[0] == OLD_HEADER + ["rejected"]
    assert old_table[1] == ["5.4.0", "3", "1", "0", "1", "1", "0.33", "0.33", "0", "2", "0", "0",
                            "a-class=2", "0"]
    assert old_table[2] == ["5.5.0", "1", "0", "1", "0", "0", "0.00", "0.00", "0", "0", "0", "0",
                            "-", "0"]

    # the old and new values together: every old column in its old position
    mixed = run(tmp_path, before + new)
    assert mixed.returncode == 0, mixed.stderr
    table = rows(mixed)
    assert table[0][:13] == OLD_HEADER and table[0][13:] == ["rejected"]
    assert all(len(r) == 14 for r in table)
    assert table[1] == old_table[1], "a version with no new line is unchanged, column for column"
    assert table[2] == ["5.5.0", "4", "0", "1", "0", "1", "0.50", "0.25", "0", "1", "1", "0",
                        "b-class=1,c-class=1", "2"]

    # a rejected line adds to `runs` and to no terminal count: not merged, not a failure
    one = run(tmp_path, before + new[:1])
    v550_before, v550_one = old_table[2], rows(one)[2]
    assert int(v550_one[1]) == int(v550_before[1]) + 1
    assert v550_one[13] == "1"
    assert v550_one[2:6] == v550_before[2:6]
    # `aborted` is a failed run like any other: it counts in `failed`, never in `rejected`
    aborted = rows(run(tmp_path, before + new[1:2]))[2]
    assert (aborted[1], aborted[5], aborted[13]) == ("2", "1", "0")


@pytest.mark.parametrize("shell", ["sh", "dash", "bash", "zsh"])
def test_req719_rejected_column_under_each_shell(tmp_path, shell):
    if shutil.which(shell) is None:
        pytest.skip(f"{shell} not installed")
    before, new = _req719_logs()
    table = rows(run(tmp_path, before + new, shell=shell))
    assert table[0] == OLD_HEADER + ["rejected"], shell
    assert [r[13] for r in table[1:]] == ["0", "2"], shell


def test_window_must_be_digits(tmp_path):
    assert run(tmp_path, [], "--window", "abc").returncode == 2
    assert run(tmp_path, [], "--window", "7").returncode == 0


@pytest.mark.parametrize("shell", ["sh", "dash", "bash", "zsh"])
def test_runs_under_each_shell(tmp_path, shell):
    if shutil.which(shell) is None:
        pytest.skip(f"{shell} not installed")
    log = [line("REQ-1", ["LESSON-390"]), line("REQ-2", ["LESSON-390"])]
    out = run(tmp_path, log, "--recurrence", "--reqs", "REQ-1,REQ-2,REQ-3", shell=shell)
    assert out.stdout.splitlines() == ["LESSON-390\t2\t3\tlesson", "REQ-3\tno-record"], out.stderr
    assert rows(run(tmp_path, log, shell=shell))[1][1] == "2"


def test_script_is_posix_shaped():
    code = "\n".join(l for l in Path(CHECK).read_text(encoding="utf-8").splitlines()
                     if not l.lstrip().startswith("#"))
    for banned in ("[[", "local ", "mktemp", " jq", "set -e"):
        assert banned not in code, banned


# --- REQ-722 BR-13 / AC-13 / AC-15: the cross-family block ---------------------------

def _pre_req722(req, version, terminal="merged", reason="", engine="legacy", classes="",
                retries="0", loops="0", counts=("0", "0", "0", "0")):
    """A line exactly as REQ-648 and REQ-719 wrote it, by hand, key for key: no
    `crossFamily` object, because no line before REQ-722 has one."""
    ts = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    return ('{"timestamp":"' + ts + '","skill":"proceed","step":"run-outcome","req":"' + req + '",'
            '"repo":"adlc-toolkit","engine":"' + engine + '","toolkit_version":"' + version + '",'
            '"toolkit_sha":"c013262","terminal":"' + terminal + '","blocked_reason":"' + reason + '",'
            '"validate_retries":"' + retries + '","verify_loops":"' + loops + '",'
            '"findings_critical":"' + counts[0] + '","findings_major":"' + counts[1] + '",'
            '"findings_minor":"' + counts[2] + '","findings_nit":"' + counts[3] + '",'
            '"finding_classes":"' + classes + '","lessons_cited":"LESSON-012",'
            '"lessons_written":"","elapsed_s":"3600"}')


#: A pre-REQ-722 log: REQ-648 and REQ-719 lines, a resumed REQ whose latest line wins, and
#: one line that does not parse.
PRE_REQ722_LOG = [
    _pre_req722("REQ-201", "5.4.0", classes="LESSON-390,a-class", retries="1", loops="1",
                counts=("0", "1", "0", "1")),
    _pre_req722("REQ-202", "5.4.0", terminal="blocked", reason="merge-conflict", classes="a-class",
                counts=("1", "0", "0", "0")),
    "not a run-outcome line",
    _pre_req722("REQ-203", "5.5.0", terminal="blocked", reason="validation-exhausted"),
    _pre_req722("REQ-203", "5.5.0", terminal="merged", classes="b-class", counts=("0", "0", "2", "0")),
    _pre_req722("REQ-204", "5.5.0", terminal="rejected", engine="exec", classes="b-class",
                retries="2", loops="1", counts=("0", "1", "1", "0")),
    _pre_req722("REQ-205", "5.5.0", terminal="failed", reason="other", engine="exec"),
]

#: check-run-outcomes.sh's output for PRE_REQ722_LOG, captured from the script as it stood
#: before REQ-722 (commit 2e99a38). The script must print it byte for byte still (AC-15).
PRE_REQ722_SUMMARY = (
    "toolkit_version\truns\tmerged\tpr_ready\tblocked\tfailed\tmean_validate_retries\t"
    "verify_loop_rate\tcritical\tmajor\tminor\tnit\ttop_classes\trejected\n"
    "5.4.0\t2\t1\t0\t1\t0\t0.50\t0.50\t1\t1\t0\t1\ta-class=2,LESSON-390=1\t0\n"
    "5.5.0\t3\t1\t0\t0\t1\t0.67\t0.33\t0\t1\t3\t0\tb-class=2\t1\n"
)
PRE_REQ722_REQS = "REQ-201,REQ-202,REQ-203,REQ-204,REQ-205,REQ-206"
PRE_REQ722_RECURRENCE = (
    "a-class\t2\t6\treviewer\nb-class\t2\t6\treviewer\nLESSON-390\t1\t6\tlesson\n"
    "REQ-206\tno-record\n"
)


def test_pre_req_log_output_unchanged(tmp_path):
    """AC-15 / BR-13: a log with no `crossFamily` object prints exactly what the
    script printed before REQ-722, in both modes and under every shell."""
    out = run(tmp_path, PRE_REQ722_LOG)
    assert (out.returncode, out.stdout, out.stderr) == (0, PRE_REQ722_SUMMARY, "")
    rec = run(tmp_path, PRE_REQ722_LOG, "--recurrence", "--reqs", PRE_REQ722_REQS)
    assert (rec.returncode, rec.stdout, rec.stderr) == (0, PRE_REQ722_RECURRENCE, "")
    # the emitter's own line for a pre-REQ-722 state carries no object either
    emitted = line("REQ-207", ["a-class"], version="5.5.0")
    assert "crossFamily" not in emitted
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, PRE_REQ722_LOG, shell=shell).stdout == PRE_REQ722_SUMMARY, shell


def _xfam_line(req, reviews, findings=(), version="5.6.0", when=None):
    """A line built by the emitter from a REQ-722 state."""
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "crossFamilyReview": reviews, "verify": {"findings": list(findings), "loops": 0}}
    rec = RO.build_record(state, "merged", "solo", now=when or NOW)
    rec["req"] = req
    return RO.encode(rec)


CROSS_HEADER = "runs\treviews\tran\tskipped\tfindings\tcross_only\tfixed\tdeclined\tskip_reasons"


def test_cross_family_block_reports_counts(tmp_path):
    """AC-13: with REQ-722 lines in the window, a `Cross-family:` block follows the
    unchanged 14-column table: the reviews ran and skipped, the cross-family
    findings, those the panel did not raise, the fixes and declines, and the skip
    reasons, counted from each REQ's latest line only."""
    xf = lambda f, **kw: dict({"severity": "Major", "file": f, "title": f, "class": "a-b"}, **kw)
    new = [
        # an earlier line for REQ-301 that the later one replaces
        _xfam_line("REQ-301", {"api": {"status": "skipped", "reason": "api-error"}}),
        _xfam_line("REQ-301", {"api": {"status": "ran"}, "web": {"status": "skipped",
                                                                  "reason": "same-family"}},
                   [xf("a", source=["cross-family"], fixed=True),
                    xf("b", source=["cross-family", "panel"], disposition="declined",
                       declineReason="b:1"),
                    xf("c", source=["panel"], fixed=True)]),
        _xfam_line("REQ-302", {"api": {"status": "skipped", "reason": "subagent-mode"}}),
        _xfam_line("REQ-303", {"api": {"status": "ran"}},
                   [xf("d", source=["cross-family"], disposition="fixed"),
                    xf("e", source=["cross-family"], disposition="deferred")]),
        _xfam_line("REQ-304", {"api": {"status": "skipped", "reason": "same-family"}}),
        # outside the window: not counted
        _xfam_line("REQ-305", {"api": {"status": "skipped", "reason": "no-binary"}},
                   when=NOW - datetime.timedelta(days=30)),
    ]
    out = run(tmp_path, PRE_REQ722_LOG + new)
    assert out.returncode == 0, out.stderr
    table, block = out.stdout.split("\n\n")
    assert out.stdout.startswith(PRE_REQ722_SUMMARY), "the table's old rows are unchanged"
    assert all(len(r.split("\t")) == 14 for r in table.splitlines())
    assert table.splitlines()[-1].split("\t")[:3] == ["5.6.0", "4", "4"]
    assert block.splitlines() == [
        "Cross-family:",
        CROSS_HEADER,
        "4\t5\t2\t3\t4\t3\t2\t1\tsame-family=2,subagent-mode=1",
    ]
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, PRE_REQ722_LOG + new, shell=shell).stdout == out.stdout, shell
    # the recurrence report is the class report it always was
    rec = run(tmp_path, PRE_REQ722_LOG + new, "--recurrence", "--reqs", "REQ-301,REQ-303")
    assert rec.stdout == "a-b\t2\t2\treviewer\n"
    # a ran review with nothing found still shows the block; no skip reason reads `-`
    one = run(tmp_path, [_xfam_line("REQ-306", {"api": {"status": "ran"}})])
    assert one.stdout.split("\n\n")[1].splitlines()[2] == "1\t1\t1\t0\t0\t0\t0\t0\t-"


# --- REQ-723 BR-14 / AC-14 / AC-17: the arbiter block --------------------------------

def _xf(f, **kw):
    return dict({"severity": "Major", "file": f, "title": f, "class": "a-b"}, **kw)


#: A REQ-722 log: every pre-REQ-722 line above, and REQ-722 lines with cross-family
#: reviews and findings, one of them a repo named `arbiter`, none with an `arbiter` object.
PRE_REQ723_LOG = PRE_REQ722_LOG + [
    _xfam_line("REQ-311", {"api": {"status": "ran"}, "web": {"status": "skipped", "reason": "same-family"}},
               [_xf("a", source=["cross-family"], fixed=True),
                _xf("b", source=["cross-family", "panel"], disposition="declined", declineReason="b:1")]),
    _xfam_line("REQ-312", {"api": {"status": "skipped", "reason": "subagent-mode"}}),
    _xfam_line("REQ-313", {"alpha": {"status": "ran"}, "arbiter": {"status": "skipped", "reason": "no-binary"}},
               [_xf("c", source=["cross-family"], disposition="deferred")]),
]

#: check-run-outcomes.sh's output for PRE_REQ723_LOG, captured from the script as it stood
#: before REQ-723 (commit 5f8db4d). The script must print it byte for byte still (AC-17).
PRE_REQ723_SUMMARY = PRE_REQ722_SUMMARY + (
    "5.6.0\t3\t3\t0\t0\t0\t0.00\t0.00\t0\t3\t0\t0\ta-b=2\t0\n"
    "\nCross-family:\n"
    "runs\treviews\tran\tskipped\tfindings\tcross_only\tfixed\tdeclined\tskip_reasons\n"
    "3\t5\t2\t3\t3\t2\t1\t1\tno-binary=1,same-family=1,subagent-mode=1\n"
)


def test_pre_req723_log_output_unchanged(tmp_path):
    """REQ-723 AC-17: a log with no `arbiter` object, a repo named `arbiter` included,
    prints exactly what the script printed before REQ-723, under every shell."""
    assert not any('"arbiter":{"passes"' in entry for entry in PRE_REQ723_LOG)
    out = run(tmp_path, PRE_REQ723_LOG)
    assert (out.returncode, out.stdout, out.stderr) == (0, PRE_REQ723_SUMMARY, "")
    assert "Arbiter:" not in out.stdout
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, PRE_REQ723_LOG, shell=shell).stdout == PRE_REQ723_SUMMARY, shell


def _arb_line(req, passes, reviews=None, version="5.7.0", when=None):
    """A line built by the emitter from a REQ-723 state: its `arbiter` pass records."""
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "verify": {"findings": [], "loops": 0}, "arbiter": {"passes": passes, "observations": []}}
    if reviews is not None:
        state["crossFamilyReview"] = reviews
    rec = RO.build_record(state, "merged", "solo", now=when or NOW)
    rec["req"] = req
    return RO.encode(rec)


def _ran(n, **counts):
    full = dict({k: 0 for k in ("upheld", "downgraded", "refuted", "cannotDecide", "rejected", "missing",
                                "discarded")}, **counts)
    return {"pass": n, "status": "ran", "arbiterFamily": "anthropic", "scope": [], "counts": full,
            "verdicts": [], "at": "2026-12-02T10:00:00Z"}


def _skip(n, reason):
    return dict(_ran(n), status="skipped", reason=reason)


ARBITER_HEADER = "runs\tpasses\tupheld\tdowngraded\trefuted\tcannot_decide\trejected\tskipped\tskip_reasons"


def test_arbiter_block_reports_counts(tmp_path):
    """REQ-723 BR-14 / AC-14: with REQ-723 lines in the window, an `Arbiter:` block
    follows the unchanged table and the cross-family block: the passes, the verdict
    counts and the skip reasons, from each REQ's latest line only."""
    new = [
        # an earlier line for REQ-401 that the later one replaces
        _arb_line("REQ-401", [_skip(1, "invalid-output")]),
        _arb_line("REQ-401", [_ran(1, upheld=2, refuted=1, cannotDecide=1, missing=1, discarded=3),
                              _skip(2, "no-blocking-findings")], reviews={"api": {"status": "ran"}}),
        _arb_line("REQ-402", [_skip(1, "subagent-mode"), _skip(2, "subagent-mode")]),
        _arb_line("REQ-403", [_ran(1, upheld=1, downgraded=1, rejected=1), _ran(2, refuted=2)]),
        _arb_line("REQ-404", [dict(_ran(1, upheld=5), status="pending")]),
        # outside the window: not counted
        _arb_line("REQ-405", [_ran(1, refuted=9)], when=NOW - datetime.timedelta(days=30)),
    ]
    out = run(tmp_path, PRE_REQ723_LOG + new)
    assert out.returncode == 0, out.stderr
    table, cross, arbiter = out.stdout.split("\n\n")
    assert out.stdout.startswith(PRE_REQ722_SUMMARY), "the table's old rows are unchanged"
    assert all(len(r.split("\t")) == 14 for r in table.splitlines())
    assert table.splitlines()[-1].split("\t")[:3] == ["5.7.0", "4", "4"]
    assert cross.splitlines()[0] == "Cross-family:" and cross.splitlines()[2].startswith("4\t6\t3\t3\t")
    assert arbiter.splitlines() == [
        "Arbiter:",
        ARBITER_HEADER,
        "4\t6\t3\t1\t3\t1\t1\t3\tsubagent-mode=2,no-blocking-findings=1",
    ]
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, PRE_REQ723_LOG + new, shell=shell).stdout == out.stdout, shell
    # the recurrence report is the class report it always was
    rec = run(tmp_path, PRE_REQ723_LOG + new, "--recurrence", "--reqs", "REQ-311,REQ-401")
    assert rec.stdout == "a-b\t1\t2\treviewer\n"


def test_arbiter_block_alone_and_never_from_a_repo_named_arbiter(tmp_path):
    """With no cross-family line the block follows the table directly; nothing ran reads
    zeros and `-`. A cross-family repo named `arbiter` is never read as the object
    (must-not-fire), and beside a real object the real one is read."""
    one = run(tmp_path, [_arb_line("REQ-501", [_skip(1, "no-blocking-findings")])])
    table, block = one.stdout.split("\n\n")
    assert table.splitlines()[0].startswith("toolkit_version\t")
    assert block.splitlines() == ["Arbiter:", ARBITER_HEADER, "1\t1\t0\t0\t0\t0\t0\t1\tno-blocking-findings=1"]
    empty = run(tmp_path, [_arb_line("REQ-502", [])])
    assert empty.stdout.split("\n\n")[1].splitlines()[2] == "1\t0\t0\t0\t0\t0\t0\t0\t-"
    named = {"arbiter": {"status": "ran"}, "zeta": {"status": "skipped", "reason": "same-family"}}
    only_repo = run(tmp_path, [_xfam_line("REQ-503", named),
                               _xfam_line("REQ-504", {"alpha": {"status": "ran"}, "arbiter": {"status": "ran"}})])
    assert "Arbiter:" not in only_repo.stdout and "Cross-family:" in only_repo.stdout
    both = run(tmp_path, [_arb_line("REQ-505", [_ran(1, refuted=1)], reviews=named)])
    assert both.stdout.split("\n\n")[2].splitlines()[2] == "1\t1\t0\t0\t1\t0\t0\t0\t-"


# --- REQ-740 BR-11: the adversary block ----------------------------------------------

def _attack(verdict="found problems", *findings, **extra):
    """A `specAttack` record that ran, as spec_attack.py writes it."""
    record = {"status": "ran", "stage": "done", "spec": ".adlc/specs/REQ-740-x/requirement.md",
              "base": "0" * 64, "verdict": verdict, "at": "2026-12-15T00:00:00Z",
              "findings": [{"ref": "A%d" % n, "severity": sev, "confidence": "high", "location": "BR-1",
                            "breakScenario": "b", "refutationAttempt": "r", "disposition": disp}
                           for n, (sev, disp) in enumerate(findings, 1)]}
    record.update(extra)
    return record


def _skipped(reason):
    return {"status": "skipped", "skipReason": reason, "at": "2026-12-15T00:00:00Z"}


def _adv_line(req, attack, reviews=None, passes=None, phase1=0, version="5.8.0", when=None):
    """A line built by the emitter from a REQ-740 state: its `specAttack` record (or none,
    when ``attack`` is None), and a cross-family review and arbiter passes when given."""
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "verify": {"findings": [], "loops": 0}, "validateAttempts": {"phase1": phase1}}
    if attack is not None:
        state["specAttack"] = attack
    if reviews is not None:
        state["crossFamilyReview"] = reviews
    if passes is not None:
        state["arbiter"] = {"passes": passes, "observations": []}
    rec = RO.build_record(state, "merged", "solo", now=when or NOW)
    rec["req"] = req
    return RO.encode(rec)


ADVERSARY_HEADER = ("runs\tran\tskipped\tfound_problems\tcritical\tmajor\tminor\tfixed\tdeclined\t"
                    "deferred\topen_questions\trevalidations\tskip_reasons")


def test_adversary_block_reports_counts(tmp_path):
    """REQ-740 BR-11 / ADR-5: with REQ-740 lines in the window, an `Adversary:` block
    follows the unchanged table, before `Cross-family:` and `Arbiter:`: the attacks that
    ran and were skipped, those that found problems, the summed counts by severity and by
    disposition, the revalidations and the skip reasons, from each REQ's latest line only.
    The cross-family and arbiter blocks read exactly what they read from the same lines
    with no `adversary` object."""
    reviews = {"api": {"status": "ran"}, "web": {"status": "skipped", "reason": "same-family"}}
    passes = [_ran(1, upheld=1, refuted=2), _skip(2, "no-blocking-findings")]
    big = _attack("found problems", ("critical", "fixed"), ("major", "declined"), ("minor", "deferred"),
                  ("major", "open-question"), revalidateFrom=2)

    def lines(with_attack):
        a = (lambda value: value) if with_attack else (lambda value: None)
        return [
            # an earlier line for REQ-601 that the later one replaces
            _adv_line("REQ-601", a(_skipped("invalid-output"))),
            _adv_line("REQ-601", a(big), reviews=reviews, passes=passes, phase1=5),
            _adv_line("REQ-602", a(_attack("could not find a problem")), passes=[_ran(1, upheld=3)]),
            _adv_line("REQ-603", a(_skipped("lite-lane")), reviews={"api": {"status": "ran"}}),
            _adv_line("REQ-604", a(_skipped("lite-lane"))),
            _adv_line("REQ-605", a(_attack("found problems", ("minor", "fixed"), ("minor", "fixed")))),
            # outside the window: not counted
            _adv_line("REQ-606", a(_attack("found problems", ("critical", "fixed"))),
                      when=NOW - datetime.timedelta(days=30)),
        ]

    out = run(tmp_path, PRE_REQ723_LOG + lines(True))
    assert out.returncode == 0, out.stderr
    table, adversary, cross, arbiter = out.stdout.split("\n\n")
    assert out.stdout.startswith(PRE_REQ722_SUMMARY), "the table's old rows are unchanged"
    assert all(len(r.split("\t")) == 14 for r in table.splitlines())
    assert adversary.splitlines() == [
        "Adversary:",
        ADVERSARY_HEADER,
        "5\t3\t2\t2\t1\t2\t3\t3\t1\t1\t1\t3\tlite-lane=2",
    ]
    without = run(tmp_path, PRE_REQ723_LOG + lines(False))
    assert without.returncode == 0 and "Adversary:" not in without.stdout
    assert out.stdout == without.stdout.replace("\n\nCross-family:", "\n\n" + adversary + "\n\nCross-family:", 1)
    assert (table, cross, arbiter) == tuple(without.stdout.split("\n\n"))
    assert cross.splitlines()[0] == "Cross-family:" and arbiter.splitlines()[0] == "Arbiter:"
    assert arbiter.splitlines()[2] == "2\t3\t4\t0\t2\t0\t0\t1\tno-blocking-findings=1"
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, PRE_REQ723_LOG + lines(True), shell=shell).stdout == out.stdout, shell
    # the recurrence report is the class report it always was
    rec = run(tmp_path, PRE_REQ723_LOG + lines(True), "--recurrence", "--reqs", "REQ-311,REQ-601")
    assert rec.stdout == "a-b\t1\t2\treviewer\n"


def test_adversary_block_alone_and_never_from_a_repo_named_adversary(tmp_path):
    """With no other object the block follows the table directly. A cross-family repo
    named `adversary` is never read as the object (must-not-fire), and beside a real
    object the real one is read; an `arbiter` object after it is still found."""
    one = run(tmp_path, [_adv_line("REQ-701", _skipped("disabled-by-config"))])
    table, block = one.stdout.split("\n\n")
    assert table.splitlines()[0].startswith("toolkit_version\t")
    assert block.splitlines() == ["Adversary:", ADVERSARY_HEADER,
                                  "1\t0\t1\t0\t0\t0\t0\t0\t0\t0\t0\t0\tdisabled-by-config=1"]
    named = {"adversary": {"status": "ran"}, "zeta": {"status": "skipped", "reason": "same-family"}}
    only_repo = run(tmp_path, [_adv_line("REQ-702", None, reviews=named),
                               _adv_line("REQ-703", None, reviews={"adversary": {"status": "skipped",
                                                                                 "reason": "no-binary"}},
                                         passes=[_ran(1, refuted=1)])])
    assert '"adversary":{"status"' in (tmp_path / "run-outcomes.log").read_text(encoding="utf-8")
    assert "Adversary:" not in only_repo.stdout
    assert "Cross-family:" in only_repo.stdout and "Arbiter:" in only_repo.stdout
    both = run(tmp_path, [_adv_line("REQ-704", _attack("found problems", ("major", "fixed")),
                                    reviews=named, passes=[_ran(1, refuted=1)])])
    _, adversary, cross, arbiter = both.stdout.split("\n\n")
    assert adversary.splitlines()[2] == "1\t1\t0\t1\t0\t1\t0\t1\t0\t0\t0\t0\t-"
    assert cross.splitlines()[2] == "1\t2\t1\t1\t0\t0\t0\t0\tsame-family=1"
    assert arbiter.splitlines()[2] == "1\t1\t0\t0\t1\t0\t0\t0\t-"
    # a record spec_attack.py would not have written still counts as a run, and nothing else
    odd = run(tmp_path, [_adv_line("REQ-705", {"status": "ran"})])
    assert odd.stdout.split("\n\n")[1].splitlines()[2] == "1\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t-"


# --- REQ-742: --cost ----------------------------------------------------------------

def _hist_line(req, seconds_by_phase, usage=None, when=None, crossfamily=None, arbiter=None,
               attack=None):
    """A line built by the emitter from a phaseHistory whose phase p took seconds_by_phase[p]."""
    start = (when or NOW) - datetime.timedelta(hours=5)
    history, t = [], start
    for phase in sorted(seconds_by_phase):
        t = t + datetime.timedelta(seconds=seconds_by_phase[phase])
        history.append({"phase": phase, "name": f"p{phase}", "completedAt": t.strftime("%Y-%m-%dT%H:%M:%SZ")})
    state = {"req": req, "harness": {"version": "6.0.2", "sha": "c013262"},
             "startedAt": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "phaseHistory": history,
             "verify": {"findings": [{"severity": "Major", "class": "x-y", "title": "x"}], "loops": 1}}
    if usage is not None:
        state["agentUsage"] = usage
    if crossfamily:
        state["crossFamilyReview"] = crossfamily
    if arbiter:
        state["arbiter"] = arbiter
    if attack:
        state["specAttack"] = attack
    return RO.encode(RO.build_record(state, "merged", "workflow", now=when or NOW))


def _strip_new(entry):
    """The same line with REQ-742's objects removed: what the emitter wrote before it."""
    import json as _json
    rec = _json.loads(entry)
    rec.pop("phaseSeconds", None)
    rec.pop("phaseAgents", None)
    return RO.encode(rec)


class TestCost:
    def test_median_and_p90_per_phase(self, tmp_path):
        """AC-9, BR-7: 3 REQs with 10, 20 and 40 seconds in phase 0 give median 20, p90 40;
        a phase no line recorded prints `no data`, never 0; the latest line per REQ counts."""
        older = _hist_line("REQ-001", {0: 999}, when=NOW - datetime.timedelta(minutes=5))
        log = [older,
               _hist_line("REQ-001", {0: 10, 4: 100}, usage=[{"phase": 5, "agent": "a", "tokens": 30}]),
               _hist_line("REQ-002", {0: 20, 4: 300}, usage=[{"phase": 5, "agent": "a", "tokens": 10},
                                                            {"phase": 5, "agent": "b", "tokens": 10}]),
               _hist_line("REQ-003", {0: 40, 4: 200}, usage=[{"phase": 5, "agent": "a", "tokens": None}])]
        out = run(tmp_path, log, "--cost")
        assert out.returncode == 0, out.stderr
        table = rows(out)
        assert table[0] == ["phase", "runs", "median_s", "p90_s", "median_tokens"]
        by_phase = {r[0]: r[1:] for r in table[1:]}
        assert by_phase["0"] == ["3", "20", "40", "-"]
        assert by_phase["4"] == ["3", "200", "300", "-"]
        assert by_phase["5"] == ["0", "-", "-", "25"]  # known totals 30 and 20; REQ-003's is "-"
        for ph in ("1", "2", "3", "6", "7", "8"):
            assert by_phase[ph] == ["no data"]

    def test_even_count_median_floors_and_small_p90(self, tmp_path):
        """BR-7's definitions on an even count and on one run."""
        log = [_hist_line("REQ-001", {0: 10}), _hist_line("REQ-002", {0: 15})]
        by_phase = {r[0]: r[1:] for r in rows(run(tmp_path, log, "--cost"))[1:]}
        assert by_phase["0"] == ["2", "12", "15", "-"]
        one = {r[0]: r[1:] for r in rows(run(tmp_path, [_hist_line("REQ-001", {2: 7})], "--cost"))[1:]}
        assert one["2"] == ["1", "7", "7", "-"]

    def test_cost_exit_contract(self, tmp_path):
        """No log: rc 0, nothing; only lines outside the window: the summary's message; a
        corrupt log: rc 1. A line with no phaseSeconds gives `no data` everywhere."""
        missing = run(tmp_path, None, "--cost")
        assert missing.returncode == 0 and missing.stdout == ""
        old = _hist_line("REQ-001", {0: 5}, when=NOW - datetime.timedelta(days=30))
        assert run(tmp_path, [old], "--cost").stdout.strip() == "no runs in 7d window"
        assert run(tmp_path, ["not json"], "--cost").returncode == 1
        bare = {r[0]: r[1:] for r in rows(run(tmp_path, [line("REQ-001")], "--cost"))[1:]}
        assert all(v == ["no data"] for v in bare.values()) and len(bare) == 9

    def test_existing_reports_ignore_the_new_objects(self, tmp_path):
        """AC-7, BR-11: summary and --recurrence print byte-identical output for a log whose lines
        carry phaseSeconds and phaseAgents and for the same log with them removed, with the
        adversary, cross-family and arbiter blocks present. Must-not-fire: a cross-family repo
        named `phaseSeconds` is never read by --cost."""
        cf = {"phaseSeconds": {"status": "ran"}, "adlc-toolkit": {"status": "skipped", "reason": "no-delegate"}}
        arb = {"passes": [{"pass": 1, "status": "skipped", "reason": "no-blocking-findings"}]}
        attack = {"status": "skipped", "skipReason": "disabled-by-config", "at": "2026-12-15T00:00:00Z"}
        new = [_hist_line(f"REQ-00{i}", {0: 10 * i, 5: 100 * i},
                          usage=[{"phase": 5, "agent": "a", "tokens": i}], crossfamily=cf, arbiter=arb,
                          attack=attack) for i in (1, 2, 3)]
        old = [_strip_new(entry) for entry in new]
        assert new != old and all("phaseSeconds" in e and "phaseAgents" in e for e in new)
        for args in ((), ("--recurrence", "--reqs", "REQ-001,REQ-002,REQ-003,REQ-009")):
            with_new = run(tmp_path, new, *args)
            without = run(tmp_path, old, *args)
            assert with_new.returncode == without.returncode == 0
            assert with_new.stdout == without.stdout and with_new.stdout
        summary = run(tmp_path, new).stdout
        assert "Adversary:" in summary and "Cross-family:" in summary and "Arbiter:" in summary
        no_objects = [_hist_line("REQ-001", {}, crossfamily=cf)]
        assert '"phaseSeconds":{"status"' in no_objects[0]
        assert all(r[1:] == ["no data"] for r in rows(run(tmp_path, no_objects, "--cost"))[1:])

    @pytest.mark.parametrize("shell", ["sh", "bash", "dash"])
    def test_cost_under_each_shell(self, tmp_path, shell):
        """POSIX: the mode reads the same under each shell that is installed."""
        if not shutil.which(shell):
            pytest.skip(f"{shell} not installed")
        log = [_hist_line("REQ-001", {0: 10}), _hist_line("REQ-002", {0: 30})]
        out = run(tmp_path, log, "--cost", shell=shell)
        assert out.returncode == 0, out.stderr
        assert rows(out)[1] == ["0", "2", "20", "30", "-"]


# --- REQ-741 BR-21 / ADR-10: the innovate object, read by nothing ---------------------

def _innovate(status, stances=("minimal", "ideal", "invert"), entries=None, **extra):
    """An `innovate` record as innovate.py writes it."""
    record = {"version": 1, "status": status, "stage": "done", "run": 1, "pending": None, "halts": {},
              "stances": [{"name": name, "directive": "d"} for name in stances],
              "entries": entries or {}, "history": []}
    record.update(extra)
    return record


def _inn_line(req, innovate, attack=None, reviews=None, passes=None, terminal="merged", reason="",
              classes=(), version="5.9.0", when=None):
    """A line built by the emitter from a REQ-741 state: its `innovate` record (or none, when
    ``innovate`` is None) beside a spec attack, a cross-family review and arbiter passes."""
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "verify": {"findings": [{"severity": "Major", "class": c, "title": c} for c in classes],
                        "loops": 1 if classes else 0},
             "validateAttempts": {"phase1": 2}}
    if innovate is not None:
        state["innovate"] = innovate
    if attack is not None:
        state["specAttack"] = attack
    if reviews is not None:
        state["crossFamilyReview"] = reviews
    if passes is not None:
        state["arbiter"] = {"passes": passes, "observations": []}
    rec = RO.build_record(state, terminal, "solo", reason=reason, now=when or NOW)
    rec["req"] = req
    return RO.encode(rec)


def test_readers_unchanged_with_innovate_object(tmp_path):
    """REQ-741 AC-20 / ADR-10: check-run-outcomes.sh, unchanged, reads the same table, the
    same adversary, cross-family and arbiter blocks and the same recurrence report from lines
    that carry the `innovate` object beside `adversary` and `arbiter` as from the same lines
    without it. Its stances are named `status`, `adversary` and `arbiter` on purpose, and a
    stop is a `failed` solo line: none of it is read as anything else (must-not-fire)."""
    reviews = {"api": {"status": "ran"}, "web": {"status": "skipped", "reason": "same-family"}}
    passes = [_ran(1, upheld=1, refuted=2), _skip(2, "no-blocking-findings")]
    odd = ("status", "adversary", "arbiter")
    shipped = _innovate("shipped", stances=odd,
                        entries={"status": {"state": "runner-up"}, "adversary": {"state": "winner"},
                                 "arbiter": {"state": "eliminated", "eliminationReason": "no-output"}},
                        scorecard={"recommendation": "tie", "tie": ["status", "adversary"]},
                        pick={"stance": "adversary", "match": "overridden"})
    stopped = _innovate("stopped", entries={"minimal": {"state": "eliminated",
                                                        "eliminationReason": "build-failed"}},
                        stopReason="no-survivors", outcome="stopped")
    held = _innovate("in-progress", stances=odd)
    assert RO.build_record({"innovate": shipped}, "merged", "solo", now=NOW)["innovate"] == {
        "run": "r1", "stances": "status,adversary,arbiter",
        "entries": "status:runner-up;adversary:winner;arbiter:eliminated:no-output",
        "recommendation": "tie:status,adversary", "pick": "adversary", "match": "overridden",
        "outcome": "shipped", "sizing": "-", "proposedTeams": "-", "confirmedTeams": "3", "sizingAnswer": "-"}

    def lines(with_innovate):
        i = (lambda value: value) if with_innovate else (lambda value: None)
        return [
            # an earlier line for REQ-801 that the later one replaces
            _inn_line("REQ-801", i(held), attack=_skipped("invalid-output"), terminal="blocked",
                      reason="other"),
            _inn_line("REQ-801", i(shipped), attack=_attack("found problems", ("major", "fixed")),
                      reviews=reviews, passes=passes, classes=("a-class",)),
            _inn_line("REQ-802", i(stopped), attack=_attack("could not find a problem"),
                      passes=[_ran(1, upheld=3)], terminal="failed", reason="other"),
            _inn_line("REQ-803", i(held), reviews={"arbiter": {"status": "ran"}},
                      passes=[_skip(1, "subagent-mode")]),
            _inn_line("REQ-804", i(shipped), terminal="blocked", reason="merge-conflict",
                      classes=("a-class", "b-class")),
            # outside the window: not counted
            _inn_line("REQ-805", i(shipped), attack=_attack("found problems", ("critical", "fixed")),
                      when=NOW - datetime.timedelta(days=30)),
        ]

    log = PRE_REQ723_LOG + lines(True)
    assert sum('"innovate":{' in entry for entry in log) == 6
    assert all(entry.index('"innovate":{') < entry.index('"adversary":{')
               for entry in log if '"innovate":{' in entry and '"adversary":{' in entry)
    out = run(tmp_path, log)
    without = run(tmp_path, PRE_REQ723_LOG + lines(False))
    assert out.returncode == 0 and without.returncode == 0, (out.stderr, without.stderr)
    assert (out.stdout, out.stderr) == (without.stdout, without.stderr)
    table, adversary, cross, arbiter = out.stdout.split("\n\n")
    assert out.stdout.startswith(PRE_REQ722_SUMMARY), "the table's old rows are unchanged"
    # the status fields: REQ-802's stop is the one failed line, REQ-804 the one blocked
    assert table.splitlines()[-1] == "5.9.0\t4\t2\t0\t1\t1\t1.00\t0.50\t0\t3\t0\t0\ta-class=2,b-class=1\t0"
    assert adversary.splitlines() == ["Adversary:", ADVERSARY_HEADER,
                                      "2\t2\t0\t1\t0\t1\t0\t1\t0\t0\t0\t0\t-"]
    assert cross.splitlines() == ["Cross-family:", CROSS_HEADER,
                                  "5\t8\t4\t4\t3\t2\t1\t1\tsame-family=2,no-binary=1,subagent-mode=1"]
    assert arbiter.splitlines() == ["Arbiter:", ARBITER_HEADER,
                                    "3\t4\t4\t0\t2\t0\t0\t2\tno-blocking-findings=1,subagent-mode=1"]
    for shell in ("sh", "dash", "bash", "zsh"):
        if shutil.which(shell) is not None:
            assert run(tmp_path, log, shell=shell).stdout == out.stdout, shell
    # the recurrence report is the class report it always was
    rec = run(tmp_path, log, "--recurrence", "--reqs", "REQ-801,REQ-804,REQ-806")
    assert rec.stdout == run(tmp_path, PRE_REQ723_LOG + lines(False), "--recurrence", "--reqs",
                             "REQ-801,REQ-804,REQ-806").stdout
    assert rec.stdout.splitlines()[0] == "a-class\t2\t3\treviewer"
    # a line whose only object is `innovate` adds no block at all
    alone = run(tmp_path, [_inn_line("REQ-806", stopped, terminal="failed", reason="other")])
    assert "\n\n" not in alone.stdout and alone.stdout == run(
        tmp_path, [_inn_line("REQ-806", None, terminal="failed", reason="other")]).stdout


# --- REQ-745 BR-8 / AC-7: --skips ------------------------------------------------------

PANEL_ORDER = ("reflector", "correctness-reviewer", "quality-reviewer", "architecture-reviewer",
               "test-auditor", "security-auditor")
ROUTABLE = ("quality-reviewer", "architecture-reviewer", "test-auditor", "security-auditor")


def _panel(repo, skipped):
    """One repo's `verify.panel` entries as panel_route.py writes them."""
    out = []
    for agent in PANEL_ORDER:
        entry = {"agent": agent, "repo": repo, "at": "2026-12-17T00:00:00Z"}
        if agent in skipped:
            entry.update(status="skipped", rule="security-prose-only", reason="prose only")
        else:
            entry.update(status="dispatched", model="inherit")
        out.append(entry)
    return out


def _skips_line(req, panels, when=None, crossfamily=None, arbiter=None, attack=None, version="6.1.0"):
    """A line built by the emitter from a state whose `verify.panel` holds ``panels``
    (a list of (repo, skipped-set)), with REQ-742's objects and, optionally, the later ones."""
    start = (when or NOW) - datetime.timedelta(hours=2)
    state = {"req": req, "harness": {"version": version, "sha": "c013262"},
             "startedAt": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "phaseHistory": [{"phase": 0, "name": "p0",
                               "completedAt": (start + datetime.timedelta(seconds=30)).strftime(
                                   "%Y-%m-%dT%H:%M:%SZ")}],
             "agentUsage": [{"phase": 5, "agent": "a", "tokens": 7}],
             "verify": {"findings": [{"severity": "Minor", "class": "x-y", "title": "x"}], "loops": 1}}
    if panels is not None:
        state["verify"]["panel"] = [e for repo, skipped in panels for e in _panel(repo, skipped)]
    if crossfamily:
        state["crossFamilyReview"] = crossfamily
    if arbiter:
        state["arbiter"] = arbiter
    if attack:
        state["specAttack"] = attack
    return RO.encode(RO.build_record(state, "merged", "workflow", now=when or NOW))


def _strip_skips(entry):
    """The same line without `panelSkips`: what the emitter wrote before REQ-745."""
    import json as _json
    rec = _json.loads(entry)
    rec.pop("panelSkips", None)
    return RO.encode(rec)


def test_skips_mode(tmp_path):
    """AC-7, BR-8: `<agent>\\t<skips>\\t<runs>` per routable reviewer, in panel order, summed
    over repos and over the latest line per REQ inside the window that carries
    `panelSkips`. An older line of the same REQ, a line outside the window and a line
    with no object add nothing; a line with no object is not a run here."""
    log = [
        _skips_line("REQ-001", [("a", {"security-auditor", "test-auditor", "quality-reviewer"})],
                    when=NOW - datetime.timedelta(minutes=10)),  # superseded below
        _skips_line("REQ-001", [("a", {"security-auditor", "test-auditor"}), ("b", {"security-auditor"})]),
        _skips_line("REQ-002", [("a", {"architecture-reviewer", "security-auditor"})]),
        _skips_line("REQ-003", [("a", set())]),
        _skips_line("REQ-004", None),  # before REQ-745: no panelSkips
        _skips_line("REQ-005", [("a", set(ROUTABLE))], when=NOW - datetime.timedelta(days=30)),
    ]
    assert '"panelSkips":{' not in log[4] and '"panelSkips":{' in log[3]
    out = run(tmp_path, log, "--skips")
    assert out.returncode == 0 and out.stderr == "", out.stderr
    assert out.stdout.splitlines() == [
        "quality-reviewer\t0\t3",
        "architecture-reviewer\t1\t3",
        "test-auditor\t1\t3",
        "security-auditor\t3\t3",
    ]
    # a wider window takes REQ-005 in
    wide = rows(run(tmp_path, log, "--skips", "--window", "60d"))
    assert wide == [["quality-reviewer", "1", "4"], ["architecture-reviewer", "2", "4"],
                    ["test-auditor", "2", "4"], ["security-auditor", "4", "4"]]


class TestSkips:
    def test_skips_exit_contract(self, tmp_path):
        """--cost's contract (LESSON-571's distinct empties): no log -> rc 0, nothing; nothing
        in the window -> `no runs in <N>d window`; a corrupt log -> rc 1; lines in the window
        with no `panelSkips` -> every row `0\\t0`, which is not the empty window's message."""
        missing = run(tmp_path, None, "--skips")
        assert missing.returncode == 0 and missing.stdout == "" and missing.stderr == ""
        old = _skips_line("REQ-001", [("a", {"security-auditor"})], when=NOW - datetime.timedelta(days=30))
        empty = run(tmp_path, [old], "--skips", "--window", "7d")
        assert empty.returncode == 0 and empty.stdout == "no runs in 7d window\n"
        corrupt = run(tmp_path, ["not json", "{}"], "--skips")
        assert corrupt.returncode == 1 and corrupt.stdout == "" and "no parseable" in corrupt.stderr
        none = run(tmp_path, [line("REQ-001"), _skips_line("REQ-002", None)], "--skips")
        assert none.returncode == 0
        assert none.stdout.splitlines() == [f"{a}\t0\t0" for a in ROUTABLE]
        assert run(tmp_path, [old], "--skips", "--window", "x").returncode == 2

    def test_skips_never_reads_a_repo_named_panel_skips(self, tmp_path):
        """Must-not-fire: a cross-family repo named `panelSkips` comes after the object, and on
        a line without the object it does not open with `"quality-reviewer":"`, so it is never
        counted."""
        cf = {"panelSkips": {"status": "skipped", "reason": "no-delegate"}}
        bare = _skips_line("REQ-001", None, crossfamily=cf)
        assert '"panelSkips":{"status"' in bare
        assert run(tmp_path, [bare], "--skips").stdout.splitlines() == [f"{a}\t0\t0" for a in ROUTABLE]
        both = _skips_line("REQ-001", [("a", {"test-auditor"})], crossfamily=cf)
        assert rows(run(tmp_path, [both], "--skips"))[2] == ["test-auditor", "1", "1"]

    def test_other_modes_ignore_panel_skips(self, tmp_path):
        """AC-7: summary (with its adversary, cross-family and arbiter blocks), --recurrence and
        --cost print byte-identical output for a log whose lines carry `panelSkips` and for the
        same log with it removed."""
        cf = {"adlc-toolkit": {"status": "skipped", "reason": "no-delegate"}}
        arb = {"passes": [{"pass": 1, "status": "skipped", "reason": "no-blocking-findings"}]}
        attack = {"status": "skipped", "skipReason": "disabled-by-config", "at": "2026-12-15T00:00:00Z"}
        new = [_skips_line(f"REQ-00{i}", [("a", set(ROUTABLE[:i])), ("b", {"security-auditor"})],
                           crossfamily=cf, arbiter=arb, attack=attack) for i in (1, 2, 3)]
        old = [_strip_skips(entry) for entry in new]
        assert new != old and all('"panelSkips":{' in e for e in new)
        assert not any("panelSkips" in e for e in old)
        for args in ((), ("--window", "30d"), ("--cost",),
                     ("--recurrence", "--reqs", "REQ-001,REQ-002,REQ-003,REQ-009")):
            with_new = run(tmp_path, new, *args)
            without = run(tmp_path, old, *args)
            assert with_new.returncode == without.returncode == 0, args
            assert with_new.stdout == without.stdout and with_new.stdout, args
        summary = run(tmp_path, new).stdout
        assert "Adversary:" in summary and "Cross-family:" in summary and "Arbiter:" in summary
        cost = {r[0]: r[1:] for r in rows(run(tmp_path, new, "--cost"))[1:]}
        assert cost["0"] == ["3", "30", "30", "-"] and cost["5"] == ["0", "-", "-", "7"]

    @pytest.mark.parametrize("shell", ["sh", "bash", "dash"])
    def test_skips_under_each_shell(self, tmp_path, shell):
        """POSIX: the mode reads the same under each shell that is installed."""
        if not shutil.which(shell):
            pytest.skip(f"{shell} not installed")
        log = [_skips_line("REQ-001", [("a", {"security-auditor"})]),
               _skips_line("REQ-002", [("a", {"security-auditor", "test-auditor"})])]
        out = run(tmp_path, log, "--skips", shell=shell)
        assert out.returncode == 0, out.stderr
        assert rows(out) == [["quality-reviewer", "0", "2"], ["architecture-reviewer", "0", "2"],
                             ["test-auditor", "1", "2"], ["security-auditor", "2", "2"]]
