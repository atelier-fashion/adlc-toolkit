"""BUG-327: a lite fix pass edited a blocked path and escalated a correct change.

On the 2026-12-11 plugin-route run (REQ-740 in `brettluelling/adlc-e2e-plugin-20261211`), the
lite reviewer flagged as a Nit that `.adlc/context/conventions.md` did not describe a new test
helper. The fix pass edited that file, the Phase 5 lane check failed on `blocked-path`, and the
REQ re-ran Phases 1-3 and the full panel (LESSON-951). These tests pin both halves of the fix:
the orchestrator's fix pass checks a fix's files against the blocked paths first, and the
reviewer reports context-file drift as a follow-up Nit, not as an edit for the pass.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()


def _read(rel):
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        return fh.read()


def _phase5_lite():
    text = _read("proceed/phases-lite.md")
    return text[text.index("### Phase 5 (lite)"):text.index("### The lane check")]


def test_fix_pass_checks_blocked_paths_before_editing():
    step = _phase5_lite()
    rule = step[step.index("never edits a blocked path"):]
    assert "partials/lane-check.md" in rule and "lanes.lite.blocked_paths" in rule
    assert ".adlc/context/**" in rule


def test_minor_fix_in_a_blocked_path_becomes_a_follow_up():
    rule = _phase5_lite().split("never edits a blocked path", 1)[1]
    minor = rule[rule.index("**Minor or Nit:**"):rule.index("**Critical, Major")]
    assert "leave it unfixed" in minor and "## Follow-ups" in minor and "fixed: false" in minor


def test_major_fix_in_a_blocked_path_escalates_before_editing():
    rule = _phase5_lite().split("never edits a blocked path", 1)[1]
    major = rule[rule.index("**Critical, Major"):]
    assert re.search(r"trigger\s+`blocked-path`", major)
    assert "before editing" in major


def test_lite_reviewer_reports_context_drift_as_a_follow_up():
    text = _read("agents/lite-reviewer.md")
    line = next(l for l in text.splitlines() if "context file that no longer matches" in l)
    assert "**Nit**" in line and "Fix: follow-up" in line and "blocked paths" in line


def test_context_stays_a_blocked_path():
    """The fix routes around the rule; it does not loosen it."""
    defaults = _read("partials/lane-check.md")
    assert "`.adlc/context/**`" in defaults
