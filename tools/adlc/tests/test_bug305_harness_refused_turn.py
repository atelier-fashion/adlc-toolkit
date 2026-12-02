"""BUG-305: a launch the harness ends itself, on an error and with no terminal claim, names why.

The first `/sprint --exec` run on Claude (`claude-exec-manual.md`, "One `/sprint --exec` run on
Claude, answered and approved", fact 3): the relaunch after an `answer` exited 1 in 0.4 s with
`is_error: true` and `result: "Failed to authenticate: …"`. The engine read the working copy's
state, still launch 1's `status: blocked`, and re-blocked the run on launch 1's blocker. No line
named the harness's message, so the operator would have answered the same question again. Codex
fact 16 (`codex-exec-manual.md`) is the same gap on a close-out.

No test here launches a real harness. The fake refuses the turn as `claude -p` did: it writes
nothing in the working copy and prints its own error result (``refuse_turn``).
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import sprint_exec as se  # noqa: E402

REQ = "REQ-901"
#: The harness's own message in launch 2 of the Claude run.
AUTH = "Failed to authenticate: OAuth session expired and could not be refreshed"
#: A usage limit, as Codex ended the close-out of launch 12 (fact 16), in the Claude shape.
LIMIT = "You've hit your usage limit. It resets at 3pm."
#: Launch 1's blocker in the Claude run.
GATES = {"phase": 4, "reason": "gates-not-run",
         "detail": "node --test was refused, so the gates did not run"}
#: Launch 1's account, which leads with its terminal claim.
ACCOUNT = "Terminal state: blocked\n\nThe Phase 4 gates were refused, so they did not run."
#: A relaunch that reaches the gate: it needs a change of its own to commit.
TO_THE_GATE = {"status": "awaiting_approval", "claim": "awaiting_approval", "sid": "session-three",
               "blockers": None, "denials": [], "files": {"z.txt": "z\n"},
               "text": "Terminal state: awaiting_approval\n\nFindings: none."}


def _ended_notes(run):
    return [n for n in run.doc.get("notes", []) if "the harness ended the turn itself" in n]


def _blockers(run):
    return run.read_primary_state().get("blockers") or []


def test_bug305_a_relaunch_the_harness_refuses_names_the_harness_message(tmp_path):
    """Launch 1 blocks on its own account, with a refused command beside it. The operator's
    answer relaunches it, and the harness refuses the turn: exit 1, `is_error`, its message
    and no claim. The run is `blocked` again, but on a blocker of launch 2's that quotes the
    harness, last in the list, with a note saying launch 1's blocker may be stale and what to
    do. The row shows both. One `answer` after the cause is put right takes the run on."""
    box = eh.adapter_sandbox(tmp_path, "claude")
    box.blocked(blockers=[GATES], text=ACCOUNT, denials=[{"tool_name": "Bash"}],
                after_answer={"refuse_turn": AUTH, "exit": 1, "denials": []})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked" and run.doc["launches"] == 1
    first_token = box.answer_token()
    box.answer(orch, REQ, "I ran both gates: 60 of 60 pass. Do not run node.")
    box.wait(orch)
    assert run.doc["launches"] == 2
    assert (run.status, run.exec["exitCode"], run.exec["exitClass"]) == ("blocked", 1, "error")
    blockers = _blockers(run)
    assert blockers[0]["reason"] == "gates-not-run", blockers
    assert AUTH in blockers[-1]["reason"], blockers
    assert blockers[-1]["reason"] == se.HARNESS_ENDED % (2, AUTH), blockers
    notes = _ended_notes(run)
    assert len(notes) == 1, run.doc.get("notes")
    assert notes[0].startswith("launch 2: the harness ended the turn itself (exit 1, class "
                               "error, is_error true)"), notes
    assert AUTH in notes[0] and "answer again" in notes[0], notes
    # Launch 1's refused-line note stays, labelled launch 1; launch 2 had no refusal.
    refused = [n for n in run.doc["notes"] if "the harness refused a command" in n]
    assert [n[:9] for n in refused] == ["launch 1:"], refused
    row = se.render_row(run)
    assert any(line.startswith("  blocked: a person must look:") and AUTH in line
               for line in row), row
    assert "  note: %s" % notes[0] in row
    assert [(o["terminal"], o["blocked_reason"]) for o in box.outcomes(REQ)] == \
        [("blocked", "other"), ("blocked", "other")]
    # A fresh token, and the next answer relaunches the run to the gate.
    second_token = box.answer_token()
    assert second_token and second_token != first_token
    box.req(REQ, after_answer=TO_THE_GATE)
    box.answer(orch, REQ, "logged in again; the same reply: 60 of 60 pass")
    box.wait(orch)
    assert run.status == "awaiting_approval" and run.exec["sessionId"] == "session-three"


def test_bug305_a_first_launch_the_harness_refuses_is_blocked_with_its_message(tmp_path):
    """A first launch the harness refuses before the session runs ends `blocked`, not
    `failed`: the working copy holds nothing of the session's, and an `answer` after the cause
    is put right is the way on. The blocker and the note name the harness's message."""
    box = eh.adapter_sandbox(tmp_path, "claude")
    box.req(refuse_turn=AUTH, exit=1)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert (run.status, run.exec["exitCode"], run.exec["exitClass"]) == ("blocked", 1, "error")
    assert [b["reason"] for b in _blockers(run)] == [se.HARNESS_ENDED % (1, AUTH)]
    assert len(_ended_notes(run)) == 1 and AUTH in _ended_notes(run)[0]
    assert any(AUTH in line for line in se.render_row(run))
    assert [o["terminal"] for o in box.outcomes(REQ)] == ["blocked"]
    assert box.answer_token()


def test_bug305_the_harness_message_reaches_the_row_on_one_line(tmp_path):
    """The harness's message is data: an empty one reads `(no message)`, and a control
    character in it never reaches the operator's terminal (LESSON-917)."""
    box = eh.adapter_sandbox(tmp_path, "claude", reqs=(REQ, "REQ-902"))
    box.req(REQ, refuse_turn="", exit=1)
    box.req("REQ-902", refuse_turn="bad\x1b[2Jlogin\nsecond line", exit=1)
    orch = box.go(shared=True)
    empty = orch.runs[REQ]
    assert empty.status == "blocked"
    assert _blockers(empty)[-1]["reason"] == se.HARNESS_ENDED % (1, "(no message)")
    odd = orch.runs["REQ-902"]
    assert odd.status == "blocked"
    for line in se.render_row(odd):
        assert "\x1b" not in line and "\n" not in line, line
    assert "bad [2Jlogin second line" in _blockers(odd)[-1]["reason"]


def test_bug305_a_claim_or_no_error_flag_keeps_the_old_reading(tmp_path):
    """The new reading is narrow. An error result that leads with a terminal claim goes by the
    session's account, and a non-zero exit with no error flag still fails the run."""
    box = eh.Sandbox(tmp_path, reqs=(REQ, "REQ-902"))
    box.blocked(REQ, blockers=[GATES], is_error=True, text=ACCOUNT)
    box.req("REQ-902", exit_early=1, text="it broke")
    orch = box.go(shared=True)
    claimed = orch.runs[REQ]
    assert claimed.status == "blocked" and _ended_notes(claimed) == []
    assert [b["reason"] for b in _blockers(claimed)] == ["gates-not-run"]
    flagless = orch.runs["REQ-902"]
    assert flagless.status == "failed" and _ended_notes(flagless) == []


def test_bug305_a_close_out_the_harness_refuses_names_the_harness_message(tmp_path):
    """Codex fact 16's ending, on the Claude shape: the resumed close-out is refused on a usage
    limit. The merge stands and the close-out is `failed`, as before, and its reason now quotes
    the harness in place of `ended None, rc 1`."""
    box = eh.Sandbox(tmp_path)
    box.req(closeout={"refuse_turn": LIMIT})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    box.approve(orch)
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed"
    assert closing["reason"] == ("the harness ended the resumed session with an error, rc 1: %s"
                                 % LIMIT), closing
    assert run.status == "merged"
    assert any(LIMIT in line for line in se.render_row(run))
    assert json.dumps(closing).count("None") == 0
