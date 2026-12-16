"""REQ-742: the exec session's own token usage, per phase, from its transcript (ADR-6).

No test launches a real harness. The transcripts are synthetic, in the shape Claude Code
2.1.348 writes (`assistant` records with `timestamp` and `message.usage`, one message's usage
repeated on each of its records under one `message.id`), and the engine's hook is driven
through stubs of the run and the toolbox.
"""

import json
import os
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import harness_adapter as ha  # noqa: E402
import session_record as srec  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402
import usage_record as ur  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
SID = "2552eb5b-5855-4158-974a-7643dda030c4"
CLAUDE = os.path.join(TOOLKIT, "harness", "claude.yml")


def _spec():
    return ha.load_adapter(CLAUDE)["exec"]["usage_transcript"]


def _assistant(mid, ts, inp=10, out=5, cache_w=0, cache_r=100):
    return {"type": "assistant", "timestamp": ts, "sessionId": SID,
            "message": {"id": mid, "role": "assistant",
                        "usage": {"input_tokens": inp, "output_tokens": out,
                                  "cache_creation_input_tokens": cache_w,
                                  "cache_read_input_tokens": cache_r, "service_tier": "standard"}}}


def _write(home, records, project="-home-user-proj", raw_tail=""):
    d = os.path.join(home, ".claude", "projects", project)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, SID + ".jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
        fh.write(raw_tail)
    return path


HISTORY = [{"phase": 0, "completedAt": "2026-12-15T10:01:00Z"},
           {"phase": 1, "completedAt": "2026-12-15T10:10:00Z"},
           {"phase": 2, "completedAt": "2026-12-15T10:10:00Z", "skipped": "lite"},
           {"phase": 4, "completedAt": "2026-12-15T10:30:00Z"}]
STARTED = "2026-12-15T10:00:00Z"


class TestUsageRecord:
    def test_dedupes_message_ids_and_sums_the_declared_fields(self, tmp_path):
        """One message's usage repeated on several records counts once (its last record);
        the four declared counts are summed, and any other key is ignored."""
        home = str(tmp_path)
        _write(home, [
            {"type": "user", "timestamp": "2026-12-15T10:00:30Z", "message": {"role": "user"}},
            _assistant("m1", "2026-12-15T10:00:40Z", 1, 1, 1, 1),
            _assistant("m1", "2026-12-15T10:00:41Z", 1, 1, 1, 1),
            _assistant("m1", "2026-12-15T10:00:42Z", 10, 5, 0, 100),
            _assistant("m2", "2026-12-15T10:05:00Z", 2, 3, 4, 5),
            "not json",
            {"type": "assistant", "timestamp": "2026-12-15T10:06:00Z", "message": {"id": "m3"}},
        ], raw_tail='{"type": "assistant", "partial')
        read = ur.read(_spec(), SID, home, None)
        assert read["result"] == ur.READ, read
        assert read["records"] == [("2026-12-15T10:00:42Z", 115), ("2026-12-15T10:05:00Z", 14)]
        assert read["skipped"] == 2  # the bad line and the record without usage
        assert read["path"].startswith("~/.claude/projects/")

    def test_attributes_by_phase_interval(self, tmp_path):
        """BR-4: each record goes to the phase whose interval holds its time; a lite skip owns
        nothing; a record in the phase still running (after the last completion) or before
        startedAt is unattributed, never guessed. Must-not-fire: a record at an interval's
        exact end belongs to that phase, not the next."""
        ro = ur.load_run_outcome(TOOLKIT)
        records = [("2026-12-15T10:00:30Z", 1), ("2026-12-15T10:01:00Z", 2),
                   ("2026-12-15T10:05:00Z", 10), ("2026-12-15T10:20:00Z", 100),
                   ("2026-12-15T10:45:00Z", 1000), ("2026-12-15T09:00:00Z", 5000), ("bad", 7)]
        by_phase, unattributed = ur.attribute(records, STARTED, HISTORY, ro)
        assert by_phase == {0: 3, 1: 10, 4: 100}
        assert unattributed == 3
        assert ur.entries(by_phase) == [{"phase": 0, "agent": "session", "tokens": 3},
                                        {"phase": 1, "agent": "session", "tokens": 10},
                                        {"phase": 4, "agent": "session", "tokens": 100}]
        # No startedAt: only phase 0's interval is lost (BR-6); later phases still attribute.
        assert ur.attribute(records, None, HISTORY, ro) == ({1: 10, 4: 100}, 5)
        # A record in an interval's last second, sub-second, stays in that interval.
        assert ur.attribute([("2026-12-15T10:10:00.700Z", 1)], STARTED, HISTORY, ro) == ({1: 1}, 0)

    def test_binding_refuses_what_is_not_the_launch_s_own_transcript(self, tmp_path):
        """Nothing is read for a bad session id, no home, no file, two candidate files, a link,
        a directory linked out of the root, or a file last written before the launch."""
        spec = _spec()
        home = str(tmp_path / "h")
        assert ur.read(spec, "../x", home, None)["result"] == ur.UNREAD
        assert ur.read(spec, SID, "relative", None)["result"] == ur.UNREAD
        assert ur.read(spec, SID, home, None)["result"] == ur.UNREAD  # no root at all
        path = _write(home, [_assistant("m1", "2026-12-15T10:00:40Z")])
        assert ur.read(spec, SID, home, None)["result"] == ur.READ
        assert ur.read(spec, SID, home, time.time() + 3600)["result"] == ur.UNREAD
        _write(home, [_assistant("m1", "2026-12-15T10:00:40Z")], project="-other")
        two = ur.read(spec, SID, home, None)
        assert two["result"] == ur.UNREAD and "2 transcripts" in two["reason"]
        os.remove(os.path.join(home, ".claude", "projects", "-other", SID + ".jsonl"))
        os.remove(path)
        target = tmp_path / "elsewhere.jsonl"
        target.write_text(json.dumps(_assistant("m1", "2026-12-15T10:00:40Z")) + "\n")
        os.symlink(str(target), path)
        assert ur.read(spec, SID, home, None)["result"] == ur.UNREAD
        os.remove(path)
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / (SID + ".jsonl")).write_text(json.dumps(_assistant("m", "2026-12-15T10:00:40Z")) + "\n")
        os.symlink(str(outside), os.path.join(home, ".claude", "projects", "-linked"))
        assert ur.read(spec, SID, home, None)["result"] == ur.UNREAD

    def test_star_is_session_record_s(self):
        assert ur._STAR == srec._STAR

    def test_adapter_validator(self, tmp_path):
        """claude.yml's block loads; a malformed block is refused as itself."""
        assert _spec()["fields"][0] == "input_tokens"
        good = dict(_spec())
        cases = [
            ({"root": "/abs"}, "root"), ({"dir": "a/b"}, "dir"), ({"dir": "**"}, "dir"),
            ({"name": "x.jsonl"}, "name"), ({"name": "{session_id}{other}.jsonl"}, "name"),
            ({"record": {"key": "type"}}, "record"), ({"id": "a..b"}, "id"),
            ({"fields": []}, "fields"), ({"fields": ["Bad-Name"]}, "fields"), ({"extra": 1}, "extra"),
        ]
        for change, where in cases:
            block = {"usage_transcript": dict(good, **change)}
            with pytest.raises(ha.AdapterError) as err:
                ha._exec_usage_transcript("t.yml", block)
            assert "usage_transcript" in str(err.value) and where in str(err.value), (change, str(err.value))
        missing = dict(good)
        del missing["usage"]
        with pytest.raises(ha.AdapterError):
            ha._exec_usage_transcript("t.yml", {"usage_transcript": missing})
        ha._exec_usage_transcript("t.yml", {"usage_transcript": good})
        ha._exec_usage_transcript("t.yml", {})

    def test_engine_records_session_usage_at_terminal(self, tmp_path):
        """BR-4, BR-9: at a terminal the engine writes one `session` entry per phase into the
        primary-path state through record-agent-usage --replace, so a second terminal of the
        same run replaces the first's entries. A run whose transcript cannot be read writes
        nothing and logs one usage_record_read line."""
        home = str(tmp_path / "h")
        _write(home, [_assistant("m1", "2026-12-15T10:00:40Z"), _assistant("m2", "2026-12-15T10:20:00Z")])
        state_path = tmp_path / "primary" / "pipeline-state.json"
        state_path.parent.mkdir()
        state_path.write_text(json.dumps({"req": "REQ-901", "startedAt": STARTED, "phaseHistory": HISTORY,
                                          "agentUsage": [{"phase": 9, "agent": "session", "tokens": 1}]}))
        logs = []
        import subprocess

        class Box(object):
            tools = {"sh": "sh"}

            def tool(self, argv, cwd):
                return subprocess.run(argv, capture_output=True, text=True, cwd=cwd)

            def log(self, kind, argv, cwd, rc, env=None, detail=None):
                logs.append((kind, argv, detail))

        run = types.SimpleNamespace(
            req="REQ-901", path=str(tmp_path),
            exec={"sessionId": SID, "launchStarted": None},
            file=lambda name: str(tmp_path / name),
            primary_state_path=lambda: str(state_path),
            read_primary_state=lambda: json.loads(state_path.read_text()),
            read_wc_state=lambda: {})
        orch = types.SimpleNamespace(
            adapter=lambda r: types.SimpleNamespace(block={"usage_transcript": _spec()}),
            environ={"HOME": home}, toolkit=TOOLKIT, box=lambda r: Box())
        tool = os.path.join(TOOLKIT, "tools", "delegate", "emit-run-outcome.sh")
        se.Orchestrator._record_usage(orch, run, tool)
        se.Orchestrator._record_usage(orch, run, tool)  # a second terminal replaces, never doubles
        usage = json.loads(state_path.read_text())["agentUsage"]
        assert [(u["phase"], u["agent"], u["tokens"]) for u in usage] == [(0, "session", 115), (4, "session", 115)]
        assert [l[0] for l in logs] == ["usage_record_read", "usage_record_read"]
        assert logs[0][2]["result"] == "read" and logs[0][2]["phases"] == 2
        # Unreadable: nothing written, one line, and no exception reaches the engine.
        run.exec["sessionId"] = "not-the-session"
        state_path.write_text(json.dumps({"req": "REQ-901"}))
        se.Orchestrator._record_usage(orch, run, tool)
        assert "agentUsage" not in json.loads(state_path.read_text())
        assert logs[-1][2]["result"] == "unread"
        # An adapter without the block reads nothing and logs nothing.
        orch.adapter = lambda r: types.SimpleNamespace(block={})
        se.Orchestrator._record_usage(orch, run, tool)
        assert len(logs) == 3


def test_emit_records_usage_before_it_emits(tmp_path):
    """Phase-5 fix: every terminal goes through _emit, and _emit reads the session's usage first,
    so the line it emits carries the phaseAgents written for that terminal."""
    order = []
    run = types.SimpleNamespace(req="REQ-901", path=str(tmp_path),
                                primary_state_path=lambda: str(tmp_path / "s.json"))

    class Box(object):
        tools = {"sh": "sh"}

        def tool(self, argv, cwd):
            order.append("emit")
            return types.SimpleNamespace(stdout="")

    orch = types.SimpleNamespace(toolkit=TOOLKIT, box=lambda r: Box(), say=lambda m: None,
                                 _record_usage=lambda r, tool: order.append("usage"))
    se.Orchestrator._emit(orch, run, "merged")
    assert order == ["usage", "emit"]
