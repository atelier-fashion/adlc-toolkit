"""Tests for verify_panel.py — the verify.panel schema shared with REQ-745 (REQ-744 BR-8)."""
import json

import verify_panel


def _dispatched(agent="test-auditor", **extra):
    entry = {"agent": agent, "status": "dispatched", "slicePaths": ["a/b.py"], "model": "sonnet"}
    entry.update(extra)
    return entry


def test_dispatched_entry_validates():
    assert verify_panel.validate_entries([_dispatched()]) == []


def test_skipped_entry_validates():
    entry = {"agent": "security-auditor", "status": "skipped", "rule": "docs-only", "reason": "no fence changed"}
    assert verify_panel.validate_entries([entry]) == []


def test_panel_output_validates():
    entries = [_dispatched(a) for a in ("reflector", "correctness-reviewer", "quality-reviewer")]
    entries.append(_dispatched("architecture-reviewer", digest="failed", digestReason="git failed"))
    assert verify_panel.validate_entries(entries) == []


def test_each_schema_break_is_named():
    cases = [
        ({"agent": "x", "status": "ran"}, "status must be one of"),
        (_dispatched(rule="r"), "rule is set only on a skip"),
        ({"agent": "x", "status": "skipped", "model": "opus"}, "model is set only on a dispatch"),
        (_dispatched(extra=1), "unknown key 'extra'"),
        (_dispatched(slicePaths=["../etc/passwd"]), "slicePaths is not a list of relative paths"),
        (_dispatched(slicePaths=["/abs"]), "slicePaths is not a list of relative paths"),
        (_dispatched(digest="ok", digestReason="r"), "digest must be 'failed'"),
        (_dispatched(digest="failed"), "a failed digest needs a digestReason"),
        (_dispatched(digestReason="r"), "digestReason is set only with digest"),
        ({"agent": "Bad Name", "status": "dispatched"}, "agent is not an agent name"),
    ]
    for entry, words in cases:
        problems = verify_panel.validate_entries([entry])
        assert any(words in p for p in problems), (entry, problems)


def test_a_repeated_agent_is_refused():
    problems = verify_panel.validate_entries([_dispatched(), _dispatched()])
    assert any("second entry" in p for p in problems)


def test_record_keeps_every_other_key(tmp_path):
    state = tmp_path / "s.json"
    state.write_text(json.dumps({"req": "REQ-1", "verify": {"findings": [{"x": 1}], "loops": 1}}))
    verify_panel.record(str(state), [_dispatched()])
    data = json.loads(state.read_text())
    assert data["req"] == "REQ-1"
    assert data["verify"]["findings"] == [{"x": 1}] and data["verify"]["loops"] == 1
    assert data["verify"]["panel"] == [_dispatched()]


def test_record_refuses_entries_that_fail_the_schema(tmp_path):
    state = tmp_path / "s.json"
    state.write_text("{}")
    try:
        verify_panel.record(str(state), [{"agent": "x", "status": "nope"}])
    except verify_panel.StateError as exc:
        assert "status must be one of" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("record accepted an invalid entry")
    assert json.loads(state.read_text()) == {}


def test_check_cli(tmp_path, capsys):
    state = tmp_path / "s.json"
    state.write_text(json.dumps({"verify": {}}))
    assert verify_panel.main(["check", "--state", str(state)]) == 0
    assert "not recorded" in capsys.readouterr().out
    state.write_text(json.dumps({"verify": {"panel": [{"agent": "x", "status": "bad"}]}}))
    assert verify_panel.main(["check", "--state", str(state)]) == 1
    assert verify_panel.main(["check", "--state", str(tmp_path / "missing.json")]) == 1


def test_record_cli_writes_the_panel_and_refuses_a_bad_one(tmp_path, capsys):
    state = tmp_path / "s.json"
    state.write_text(json.dumps({"req": "REQ-1"}))
    good = tmp_path / "good.json"
    good.write_text(json.dumps([_dispatched()]))
    assert verify_panel.main(["record", "--state", str(state), "--input", str(good)]) == 0
    assert "verify.panel: test-auditor dispatched (1 path(s), sonnet)" in capsys.readouterr().out
    assert json.loads(state.read_text())["verify"]["panel"] == [_dispatched()]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"agent": "x", "status": "nope"}]))
    assert verify_panel.main(["record", "--state", str(state), "--input", str(bad)]) == 1
    assert json.loads(state.read_text())["verify"]["panel"] == [_dispatched()]  # unchanged
    notjson = tmp_path / "n.json"
    notjson.write_text("{")
    assert verify_panel.main(["record", "--state", str(state), "--input", str(notjson)]) == 2
    assert verify_panel.main(["nope"]) == 2
