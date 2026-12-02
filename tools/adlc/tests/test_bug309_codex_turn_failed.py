"""BUG-309: a Codex turn the harness ends with `turn.failed` shows Codex's message.

`codex-exec-manual.md` fact 16: launch 12's close-out was ended by Codex on the plan's usage
limit. Its stream ends with an `error` event and a `turn.failed` event carrying Codex's words,
the `-o` file is empty, and the process exits 1. The adapter declared only `thread.started`
and `turn.completed`, so the stream parsed as truncated, `is_error` stayed None, and BUG-305's
branch, which names the harness's message, never fired: the close-out read `the resumed
session ended None, rc 1`.

The jsonl-stream spec now has `failed_event`, the event a stream ends with when the harness
ended the turn itself, and `error_message`, where the harness's own message is. A stream that
ends with the failed event is whole (REQ-662 BR-6 still holds for every other shape), its
result is `is_error: true`, and the message is read from the event, never from the model's
last message (LESSON-847).

No test here launches a real harness. The derived fixture is the real launch's stream cut
before `turn.completed`, with an `error` and a `turn.failed` event in its place; the jsonl fake
prints the same shape under ``refuse_turn``.
"""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import harness_adapter as ha  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
OUTPUT = os.path.join(HERE, "fixtures", "exec-output")
FAKE = os.path.join(HERE, "fixtures", "harness", "fake-exec-file.yml")
REQ = "REQ-901"
#: The derived fixture's message (synthetic wording: no raw failed stream was kept).
LIMIT = "You've hit your usage limit. Try again at 3:05 PM."
FAILED = "codex-exec-launch.turn-failed.derived.stdout.jsonl"
REAL_LAUNCH = "codex-exec-launch.0.166.0"
REAL_SESSION = "01a1f041-7762-7d33-9d97-dd6c651a05d4"
THREAD = {"type": "thread.started", "thread_id": REAL_SESSION}
ERROR = {"type": "error", "message": LIMIT}
TURN_FAILED = {"type": "turn.failed", "error": {"message": LIMIT}}
COMPLETED = {"type": "turn.completed"}


def _fixture(name):
    with open(os.path.join(OUTPUT, name), encoding="utf-8") as fh:
        return fh.read()


def _stream(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


@pytest.fixture(scope="module")
def codex():
    return ea.load("codex", TOOLKIT)


# ------------------------------------------------------------------- the parser (exec_adapter)
def test_bug309_the_shipped_codex_block_reads_a_failed_turn(codex):
    """Fact 16's stream: whole, `is_error` true, Codex's message read from `turn.failed`, the
    session id kept so a resume still works. The empty `-o` file is not a parse failure on a
    failed turn, and the model's (empty) last message stays the text."""
    out = codex.parse_result(_fixture(FAILED), "")
    assert out["error"] is None, out["error"]
    assert out["is_error"] is True
    assert out["harness_error"] == LIMIT
    assert out["session_id"] == REAL_SESSION and out["present"] is True
    assert out["text"] == ""
    assert ea.terminal_claim(out["text"]) is None
    assert codex.exit_class(1, out, None) == "error"


def test_bug309_a_completed_turn_reads_no_error(codex):
    """The must-not-fail case: the real launch still parses, now with `is_error` false and no
    harness message."""
    out = codex.parse_result(_fixture(REAL_LAUNCH + ".stdout.jsonl"),
                             _fixture(REAL_LAUNCH + ".last-message.txt"))
    assert out["error"] is None
    assert out["is_error"] is False and out["harness_error"] is None
    assert codex.exit_class(0, out, None) == "ok"


def test_bug309_the_strict_parse_rules_still_hold(codex):
    """REQ-662 BR-6 is unchanged for every shape but a whole failed turn: an `error` event
    with no terminal is still a truncated stream, a cut `turn.failed` line is still a cut
    line, and a missing `-o` file is still a parse failure. A failed turn with a message the
    model left keeps that message as the text and the harness's apart from it."""
    only_error = codex.parse_result(_stream(THREAD, ERROR), "")
    assert "no turn.completed event" in only_error["error"]
    assert only_error["is_error"] is not True
    whole = _stream(THREAD, ERROR, TURN_FAILED)
    cut = codex.parse_result(whole[:-20], "")
    assert "last line is cut" in cut["error"] and cut["is_error"] is not True
    no_file = codex.parse_result(whole, None)
    assert "no last-message file" in no_file["error"]
    assert no_file["is_error"] is True and no_file["harness_error"] == LIMIT
    said = codex.parse_result(whole, "Halfway through Phase 4.\n")
    assert said["error"] is None and said["text"] == "Halfway through Phase 4.\n"
    assert said["harness_error"] == LIMIT


def test_bug309_the_last_turn_decides_and_a_message_is_optional(codex):
    """The last terminal event decides: a turn that failed and a later one that completed is
    not an error, and the other way round is. A `turn.failed` with no message is still the
    harness ending the turn, with no message to show."""
    later_ok = codex.parse_result(_stream(THREAD, TURN_FAILED, COMPLETED), "done\n")
    assert later_ok["is_error"] is False and later_ok["error"] is None
    assert later_ok["harness_error"] is None
    later_failed = codex.parse_result(_stream(THREAD, COMPLETED, TURN_FAILED), "")
    assert later_failed["is_error"] is True and later_failed["error"] is None
    bare = codex.parse_result(_stream(THREAD, {"type": "turn.failed"}), "")
    assert bare["is_error"] is True and bare["harness_error"] is None and bare["error"] is None
    odd = codex.parse_result(_stream(THREAD, {"type": "turn.failed", "error": {"message": 7}}),
                             "")
    assert odd["harness_error"] is None


# ------------------------------------------------------------------- the loader (harness_adapter)
def _load(tmp_path, old, new):
    text = open(FAKE, encoding="utf-8").read()
    assert old in text, old
    d = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    d.mkdir()
    path = d / "fake-exec-file.yml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return ha.load_adapter(str(path), toolkit=TOOLKIT)


TERMINAL = "    terminal_event: turn.completed\n"


def test_bug309_the_loader_takes_the_two_keys_and_refuses_bad_ones(tmp_path):
    """`failed_event` is a jsonl-stream event type other than `terminal_event`;
    `error_message` is a field like any other, `{event, key}` under jsonl-stream."""
    good = TERMINAL + "    failed_event: turn.failed\n" \
        "    error_message: {event: turn.failed, key: error.message}\n"
    loaded = _load(tmp_path, TERMINAL, good)["exec"]["output"]
    assert loaded["failed_event"] == "turn.failed"
    assert loaded["error_message"] == {"event": "turn.failed", "key": "error.message"}
    for new, field in (
            (TERMINAL + "    failed_event: turn failed\n", "exec.output.failed_event"),
            (TERMINAL + "    failed_event: [turn.failed]\n", "exec.output.failed_event"),
            (TERMINAL + "    failed_event: turn.completed\n", "exec.output.failed_event"),
            (TERMINAL + "    error_message: error.message\n", "exec.output.error_message"),
            (TERMINAL + "    error_message: {event: turn.failed}\n",
             "exec.output.error_message.key")):
        with pytest.raises(ha.AdapterError) as exc:
            _load(tmp_path, TERMINAL, new)
        assert exc.value.field == field, new
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_claude_with(tmp_path, "    failed_event: done\n"), toolkit=TOOLKIT)
    assert exc.value.field == "exec.output.failed_event"


def _claude_with(tmp_path, line):
    src = os.path.join(TOOLKIT, "harness", "claude.yml")
    text = open(src, encoding="utf-8").read()
    anchor = "    final_message: result\n"
    assert anchor in text
    d = tmp_path / "claude"
    d.mkdir(exist_ok=True)
    path = d / "claude.yml"
    path.write_text(text.replace(anchor, anchor + line), encoding="utf-8")
    return str(path)


def test_bug309_the_shipped_codex_block_declares_the_failed_turn():
    output = ha.resolve_adapter("codex", None, TOOLKIT)["exec"]["output"]
    assert output["failed_event"] == "turn.failed"
    assert output["error_message"] == {"event": "turn.failed", "key": "error.message"}


# ------------------------------------------------------------------- the engine, on the jsonl fake
def _ended_notes(run):
    return [n for n in run.doc.get("notes", []) if "the harness ended the turn itself" in n]


def test_bug309_a_codex_launch_ended_with_turn_failed_is_blocked_on_its_message(tmp_path):
    """On the shipped Codex block, a launch Codex ends with `turn.failed` is `blocked` on
    BUG-305's blocker quoting Codex's message, with no parse-failure note, and the dashboard
    row shows the message."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(refuse_turn=LIMIT, exit=1)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert (run.status, run.exec["exitCode"], run.exec["exitClass"]) == ("blocked", 1, "error")
    blockers = run.read_primary_state().get("blockers") or []
    assert [b["reason"] for b in blockers] == [se.HARNESS_ENDED % (1, LIMIT)], blockers
    assert len(_ended_notes(run)) == 1 and LIMIT in _ended_notes(run)[0]
    assert not [n for n in run.doc.get("notes", []) if "did not parse" in n], run.doc["notes"]
    assert any(LIMIT in line for line in se.render_row(run))
    assert box.answer_token()


def test_bug309_a_codex_close_out_ended_with_turn_failed_names_the_message(tmp_path):
    """Fact 16 itself: the resumed close-out is ended on a usage limit. The merge stands, the
    close-out is `failed`, and its reason quotes Codex in place of `ended None, rc 1`."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(closeout={"refuse_turn": LIMIT})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert box.approve(orch) == "approved" and run.status == "merged"
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed"
    assert closing["reason"] == ("the harness ended the resumed session with an error, rc 1: %s"
                                 % LIMIT), closing
    assert any(LIMIT in line for line in se.render_row(run))
