"""REQ-726 group 5: what the harness refused or contained is recorded per launch and shown.

Launch 9 of `codex-exec-manual.md` (fact 11) had a whole chained line refused for `rm -f`, on
stderr only, and the session reported another cause. Launches 8 and 12 met the fence runner's
`fence_run_sandboxed:` line. The engine showed the first only for a run that ended `blocked` or
`failed`, and kept no record of the second. It now reads both from the harness's own records at
every launch's exit, the close-out's included, keeps them in the run record, and the status row
shows them in every state (ADR-7). The terminal, the exit class and the run-outcome line are
untouched.

No test here launches a real harness. The fake is scripted: it shows what the engine reads of
a refusal or a contained call, never what a model does after one. A failed sandboxed command
can leave no item in the stream at all (measured 2026-12-02), so the contained count is a lower
bound, and the row says so.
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
import fence_run as fr  # noqa: E402
import sprint_exec as se  # noqa: E402

REQS = ("REQ-901", "REQ-902", "REQ-903", "REQ-904")
#: Launch 9's line, as the session wrote it, and the prefix Codex named when it refused it.
LINE = ("rm -f /tmp/req900-main-csp /tmp/req900-worktree-csp && git add space/index.html "
        "space/app.js space/tests/page.test.js && git commit -m 'feat(space): add copy "
        "requirement button [REQ-900]'")
PREFIX = "rm -f"
#: Codex's own words for it.
SAID = "rejected: policy forbids commands starting with `rm -f`"
#: The same call as Claude records it, in its result's denial list.
DENIAL = {"tool_name": "Bash", "tool_input": {"command": LINE}}
#: The same call as the engine reads it from Copilot's stream (REQ-662 ADR-16): the harness's
#: message for a `shell(rm -f:*)` deny, as the exec fake writes it, and the command it refused.
COPILOT_DENIAL = {"message": "Permission to run this tool was denied due to the following "
                             "rules: `shell(%s:*)`" % PREFIX, "command": LINE}
#: The same call as the engine reads it from Antigravity's transcript (REQ-662 ADR-24): the
#: ``ERROR`` step's text for a `command(rm -f)` deny, as the exec fake writes it, and the command
#: the step before it ran.
AGY_DENIAL = {"message": 'permission check failed for command "%s": Permission denied for '
                         'command(%s). Matches user-configured deny rule.' % (LINE, LINE),
              "command": LINE}
#: Two fence ids of the runner's shape (`fence_run._ID_RE`).
FENCE_A = "proceed/phase-0-setup.md#7:0123abcd"
FENCE_B = "proceed/phase-6-verify.md#3:89abcdef"
#: One more, only ever quoted by the session, never printed by a command.
FENCE_C = "proceed/phase-7-pr.md#2:fedcba98"
#: Git's own line when it cannot create its index lock, as launch 11's stream held it.
GIT_SAID = ("Unable to create '/abs/widgets/.git/worktrees/REQ-900/index.lock': Operation not "
            "permitted")
LOCKED = "echo \"fatal: %s\"; exit 128" % GIT_SAID
#: The session's account when it stops on a blocker.
ACCOUNT = "Terminal state: blocked\n\nPhase 4 could not commit."
FAILED = "Terminal state: failed\n\nThe commit could not be made."
GATE_TEXT = "Terminal state: awaiting_approval\n\nFindings: none."
#: A relaunch that reaches the gate: the second session needs a change of its own to commit.
TO_THE_GATE = {"status": "awaiting_approval", "claim": "awaiting_approval", "sid": "session-two",
               "blockers": None, "text": GATE_TEXT, "files": {"z.txt": "z\n"}}
#: Text a caller could put into a field the row prints (REQ-720's).
EVIL = "\x1b[1A\x1b[2K| evil \r\n x\x07"
ROW_PREFIXES = ("  lines:", "  refused (", "  contained and never rerun (",
                "  sandboxed commit failed")


def contained(fence, why=fr.SANDBOXED_WHY):
    """A command whose output is the runner's line for a call it found inside the sandbox, with
    the runner's exit status."""
    return "echo \"fence_run_sandboxed: %s: %s\" >&2; exit 69" % (fence, why)


def rerun(fence):
    """A command that names the runner call for ``fence`` and prints no such line."""
    return "true fence-run run '%s' --arg repo='acme/widgets'; echo rc=0" % fence


def refusal(harness, line=LINE, prefix=PREFIX):
    """The scenario keys for launch 9's refusal: Codex's line on stderr, Copilot's refused tool
    record under a deny rule for ``prefix``, or Claude's denial."""
    if harness == "codex":
        return {"refused": [[line, prefix]]}
    if harness == "copilot":
        return {"refused": [[line, "denied-by-rule", "shell(%s:*)" % prefix]]}
    if harness == "antigravity":
        # The command itself, refused by the deny tier's `rm -f` rule and recorded only in the
        # session transcript (REQ-662 ADR-24).
        return {"commands": [line]}
    return {"denials": [{"tool_name": "Bash", "tool_input": {"command": line}}]}


def no_refusal(harness):
    if harness == "antigravity":
        return {"commands": []}
    return {"refused": []} if harness in ("codex", "copilot") else {"denials": []}


#: The adapters whose run goes on to the gate after a refused call. On one that declares
#: `denial_continues` a refusal blocks the run whatever the session claims (REQ-662 ADR-16),
#: so its rows are pinned by their own test, whether the refusal is read from the stream
#: (Copilot's) or from the session transcript (Antigravity's, `denial_transcript`), which joins
#: the result before the launch's line events are recorded (REQ-662 ADR-24).
CARRY_ON = tuple(h for h in eh.EXEC_ADAPTERS if not ea.load(h, eh.TOOLKIT).denial_continues)
DENIAL_BLOCKS = tuple(h for h in eh.EXEC_ADAPTERS if h not in CARRY_ON)


def with_roots(box, modes, **opts):
    """Start the sandbox's runs, record ``modes`` (REQ id to ``roots`` or ``exits``) as each
    launch's commit mode the way the pre-flight records it (``exec.sandboxCommit``), then wait
    for them. The exit is read only by ``poll_once``, so the mode is in place before it."""
    opts.setdefault("shared", True)
    orch = box.start(**opts)
    for req, mode in modes.items():
        orch.runs[req].exec["sandboxCommit"] = {"mode": mode, "reason": "test"}
    return box.wait(orch)


def events(run, launch=None):
    return [e for e in run.doc.get("lineEvents") or [] if launch is None or e["launch"] == launch]


def shown(row):
    """The row's line-event lines."""
    return [line for line in row if line.startswith(ROW_PREFIXES)]


def stderr_of(run, stem="stdout"):
    return eh.read_text(run.file(stem + ".stderr.log"))


def words_of(box, run, harness):
    """The refusal's words as the row shows them: Codex's stderr line, cut as BUG-290 cuts it,
    or Claude's denial as recorded."""
    if harness == "codex":
        words = box.adapter().refusal_line(stderr_of(run))
        assert SAID in words, words
        return words
    if harness == "copilot":
        return json.dumps(COPILOT_DENIAL)[:300]
    if harness == "antigravity":
        return json.dumps(AGY_DENIAL)[:300]
    return json.dumps(DENIAL)


def outcome(box, req):
    """The run-outcome lines of ``req``, less what differs between two REQs of one sandbox."""
    return [{k: v for k, v in row.items() if k not in ("timestamp", "req", "elapsed_s")}
            for row in box.outcomes(req)]


def test_a_refusal_is_recorded_whatever_the_terminal(tmp_path):
    """BR-18: each `denied_stderr` line of a launch's stderr is one `refused` event, all of
    them and each cut as BUG-290 cuts it, whatever the run's terminal: at the gate, and a
    claimless run the refusal made `denied` and blocked. The same words in the session's own
    message are no event. On the Claude block the result's denial list is the record. A launch
    keeps at most 50 events, and its events replace what was recorded for it before."""
    for name in ("codex", "claude"):
        os.mkdir(str(tmp_path / name))
    box = eh.adapter_sandbox(tmp_path / "codex", "codex", reqs=REQS[:3])
    box.req("REQ-901", refused=[[LINE, PREFIX], "git clean -fdx"])
    box.req("REQ-902", exit_early=0, refused=[[LINE, PREFIX]], text="I could not commit.")
    box.req("REQ-903", text="%s\n\nThe harness said: %s" % (GATE_TEXT, SAID))
    orch = box.go(shared=True)
    gate, denied, quoted = (orch.runs[req] for req in REQS[:3])
    codex = box.adapter()
    assert gate.status == "awaiting_approval"
    lines = codex.refusal_lines(stderr_of(gate))
    assert len(lines) == 2 and SAID in lines[0] and "`git clean -fdx`" in lines[1], lines
    assert lines[0] == codex.refusal_line(stderr_of(gate))
    assert events(gate) == [{"launch": 1, "kind": "refused", "line": line, "fence": None,
                             "rerun": None} for line in lines]
    row = se.render_row(gate)
    assert shown(row) == ["  lines: 2 refused, 0 fence calls contained (a lower bound)"] + [
        "  refused (launch 1): %s" % line for line in lines], row
    # A claimless run the refusal made `denied` is blocked, and recorded the same way.
    assert (denied.status, denied.exec["exitClass"]) == ("blocked", "denied")
    assert [e["line"] for e in events(denied)] == [codex.refusal_line(stderr_of(denied))]
    # The model's message is never read for a refusal.
    assert quoted.status == "awaiting_approval" and "lineEvents" not in quoted.doc
    assert shown(se.render_row(quoted)) == []
    # At most 50 per launch; a launch's events replace its own and keep every other launch's.
    many = "\n".join("ERROR x: `/bin/zsh -lc 'rm -f %d'` %s" % (n, SAID) for n in range(60))
    orch._line_events(gate, "stdout.9.json", {"denials": []}, many)
    orch._line_events(gate, "stdout.9.json", {"denials": []}, many)
    assert len(events(gate, 9)) == 50 and len(events(gate, 1)) == 2
    assert "  lines: 52 refused, 0 fence calls contained (a lower bound)" in se.render_row(gate)

    claude = eh.adapter_sandbox(tmp_path / "claude", "claude")
    claude.req(denials=[DENIAL, {"tool_name": "Write"}])
    orch = claude.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    assert [e["line"] for e in events(run)] == [json.dumps(DENIAL), '{"tool_name": "Write"}']
    assert {e["kind"] for e in events(run)} == {"refused"}


def test_contained_calls_come_from_command_items_only(tmp_path):
    """BR-19, AC-14: each `fence_run_sandboxed: <id>:` line in a command item's own output is
    one `contained` event, `rerun` when a later item of the same launch ran `fence-run run
    '<id>'` and printed no such line. Two contained calls, one rerun and one not: the row gives
    both counts, says they are a lower bound, and names the fence never rerun. The same line in
    the session's message, an agent-message item or the harness's stderr is no event, and
    neither is a line whose id is not the runner's shape. A rerun that was itself contained is
    not a rerun."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    quote = "fence_run_sandboxed: %s: %s" % (FENCE_C, fr.SANDBOXED_WHY)
    box.req(commands=[contained(FENCE_A), contained(FENCE_B), rerun(FENCE_A)],
            text="%s\n\nOne call said `%s`, and I ran it again." % (GATE_TEXT, quote),
            stderr=quote + "\n")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    assert quote in eh.read_text(run.last_message("stdout.json"))
    assert quote in stderr_of(run)
    found = events(run)
    assert [(e["kind"], e["fence"], e["rerun"]) for e in found] == [
        ("contained", FENCE_A, True), ("contained", FENCE_B, False)], found
    assert found[0]["line"] == "fence_run_sandboxed: %s: %s" % (FENCE_A, fr.SANDBOXED_WHY)
    row = se.render_row(run)
    assert shown(row) == ["  lines: 0 refused, 2 fence calls contained (a lower bound)",
                          "  contained and never rerun (launch 1): %s" % FENCE_B], row

    # A stream as Codex writes one, with items the fake does not print.
    def item(kind, **fields):
        return {"type": "item.completed", "item": dict({"type": kind}, **fields)}
    line = "fence_run_sandboxed: %s: %s\n" % (FENCE_A, fr.SANDBOXED_WHY)
    stream = [{"type": "thread.started", "thread_id": "session-x"},
              item("agent_message", text=line),
              item("reasoning", text=line),
              {"type": "item.started", "item": {"type": "command_execution", "command": "x",
                                                "aggregated_output": line}},
              item("command_execution", command="cat prompt.txt",
                   aggregated_output="fence_run_sandboxed: <id>: …\n"),
              item("command_execution", command="printf x > f && fence-run run '%s'" % FENCE_A,
                   aggregated_output="x\n" + line),
              item("command_execution", command="fence-run run '%s'" % FENCE_A,
                   aggregated_output=line),
              {"type": "turn.completed"}]
    with open(run.file("stdout.7.json"), "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(event) + "\n" for event in stream))
    assert box.adapter().command_items(eh.read_text(run.file("stdout.7.json")))[-1] == (
        "fence-run run '%s'" % FENCE_A, line)
    orch._line_events(run, "stdout.7.json", {"denials": []}, "")
    assert [(e["fence"], e["rerun"]) for e in events(run, 7)] == [(FENCE_A, False),
                                                                  (FENCE_A, False)]
    assert len(events(run, 1)) == 2
    row = se.render_row(run)
    assert "  lines: 0 refused, 4 fence calls contained (a lower bound)" in row, row
    assert "  contained and never rerun (launch 7): %s" % FENCE_A in row, row
    # Claude's output is one result object: it holds no command items.
    assert ea.load("claude", box.toolkit).command_items(eh.read_text(run.file("stdout.7.json"))) \
        == []


@pytest.mark.parametrize("harness", CARRY_ON)
def test_the_row_shows_events_in_every_state(tmp_path, harness):
    """BR-20, AC-13: a run refused launch 9's line shows one refused line, with the harness's
    words, at the gate, `merged`, `rejected`, `blocked`, `failed`, and `running` again after an
    `answer`, and at the gate after that. On Codex the words are the stderr line, holding
    "rejected: policy forbids commands starting with `rm -f`"; on Claude, the denial list."""
    box = eh.adapter_sandbox(tmp_path, harness, reqs=REQS)
    go = tmp_path / "go"
    box.blocked("REQ-901", text=ACCOUNT, after_answer=dict(TO_THE_GATE, wait_for=str(go),
                                                           **no_refusal(harness)),
                **refusal(harness))
    box.req("REQ-902", text=GATE_TEXT, **refusal(harness))
    box.req("REQ-903", status="failed", claim="failed", text=FAILED, **refusal(harness))
    box.req("REQ-904", text=GATE_TEXT, **refusal(harness))
    orch = box.go(shared=True)
    runs = orch.runs
    words = words_of(box, runs["REQ-901"], harness)
    if harness == "codex":
        assert "rejected: policy forbids commands starting with `rm -f`" in words

    def one_refusal(run, status):
        assert run.status == status, (run.req, run.status)
        row = se.render_row(run)
        assert shown(row) == ["  lines: 1 refused, 0 fence calls contained (a lower bound)",
                              "  refused (launch 1): %s" % words], (status, row)

    one_refusal(runs["REQ-901"], "blocked")
    one_refusal(runs["REQ-902"], "awaiting_approval")
    one_refusal(runs["REQ-903"], "failed")
    one_refusal(runs["REQ-904"], "awaiting_approval")
    orch.reject("REQ-904", "not this sprint", decided_by="operator")
    one_refusal(runs["REQ-904"], "rejected")
    # Running again after an answer: launch 1's refusal is still shown.
    box.answer(orch, "REQ-901", "run the add and the commit on a line of their own")
    try:
        one_refusal(runs["REQ-901"], "running")
    finally:
        go.write_text("")
    box.wait(orch)
    one_refusal(runs["REQ-901"], "awaiting_approval")
    # Merged: the close-out is refused nothing here, so the row is launch 1's.
    box.req("REQ-902", **no_refusal(harness))
    assert box.approve(orch, "REQ-902") == "approved"
    one_refusal(runs["REQ-902"], "merged")
    assert runs["REQ-902"].read_primary_state()["closeOut"]["status"] == "ok"


@pytest.mark.parametrize("harness", CARRY_ON)
def test_a_close_out_launchs_events_are_shown_under_the_merged_row(tmp_path, harness):
    """The close-out's exit records its own events, named for the close-out, and the `merged`
    row shows them. Its outcome is unchanged."""
    box = eh.adapter_sandbox(tmp_path, harness)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and "lineEvents" not in run.doc
    box.req(**refusal(harness))
    assert box.approve(orch) == "approved"
    assert run.status == "merged"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    if harness == "codex":
        words = box.adapter().refusal_line(stderr_of(run, "close-out"))
        assert SAID in words
    else:
        words = json.dumps(DENIAL)
    assert [(e["launch"], e["kind"], e["line"]) for e in events(run)] == [
        ("close-out", "refused", words)]
    row = se.render_row(se.Run.load(run.path))
    assert shown(row) == ["  lines: 1 refused, 0 fence calls contained (a lower bound)",
                          "  refused (the close-out): %s" % words], row


@pytest.mark.parametrize("harness", DENIAL_BLOCKS)
def test_a_refusal_blocks_the_run_and_the_row_keeps_it(tmp_path, harness):
    """BR-20 with REQ-662 ADR-16, where the harness carries on after a refused call: the
    refusal blocks the run whatever the session claims, and the row shows it, in the harness's
    own words read from its tool records, blocked, running again after an answer, at the gate
    after that and merged. A close-out refused a call fails, the REQ's merge standing, and the
    merged row names the close-out beside launch 1 for the same words."""
    box = eh.adapter_sandbox(tmp_path, harness, reqs=REQS[:2])
    go = tmp_path / "go"
    box.blocked("REQ-901", text=ACCOUNT, after_answer=dict(TO_THE_GATE, wait_for=str(go),
                                                           **no_refusal(harness)),
                **refusal(harness))
    box.req("REQ-902", text=GATE_TEXT, **refusal(harness))
    orch = box.go(shared=True)
    runs = orch.runs
    words = words_of(box, runs["REQ-901"], harness)

    def one_refusal(run, status, launch="launch 1"):
        assert run.status == status, (run.req, run.status)
        row = se.render_row(se.Run.load(run.path))
        assert shown(row) == ["  lines: 1 refused, 0 fence calls contained (a lower bound)",
                              "  refused (%s): %s" % (launch, words)], (status, row)

    one_refusal(runs["REQ-901"], "blocked")
    # The session claimed the gate; the refusal outranks the claim.
    one_refusal(runs["REQ-902"], "blocked")
    box.answer(orch, "REQ-901", "run the add and the commit on a line of their own")
    try:
        one_refusal(runs["REQ-901"], "running")
    finally:
        go.write_text("")
    box.wait(orch)
    one_refusal(runs["REQ-901"], "awaiting_approval")
    # The close-out's session is scripted apart: the same refusal, in the resumed session, which
    # also writes a key of its own into its copy of the state.
    box.req("REQ-901", closeout=dict(refusal(harness),
                                     state_extra={"carriedMarker": "the close-out's"}))
    assert box.approve(orch, "REQ-901") == "approved"
    run = runs["REQ-901"]
    assert run.status == "merged"
    state = run.read_primary_state()
    assert state["closeOut"]["status"] == "failed", state["closeOut"]
    assert state["closeOut"]["reason"].startswith("the harness was denied: "), state["closeOut"]
    # Nothing the denied session wrote is carried back (REQ-662 ADR-16, ADR-7).
    assert "carriedMarker" not in state
    assert "close_out_state_carried" not in [r["kind"] for r in box.log(run)]
    assert [(e["launch"], e["kind"], e["line"]) for e in events(run)] == [
        (1, "refused", words), ("close-out", "refused", words)]
    row = se.render_row(se.Run.load(run.path))
    # The same words from both launches are one line naming both.
    assert shown(row) == ["  lines: 2 refused, 0 fence calls contained (a lower bound)",
                          "  refused (launch 1, the close-out): %s" % words], row


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_a_run_with_no_event_prints_todays_row(tmp_path, harness):
    """BR-20, BR-22, the benign path: a run the harness refused nothing and contained nothing
    gains no record and no row line, at the gate, blocked and merged, on both blocks. Every
    test that pins a row for such a run (REQ-719's, REQ-720's, the launch and approve suites)
    passes unchanged."""
    box = eh.adapter_sandbox(tmp_path, harness, reqs=REQS[:2])
    box.blocked("REQ-902", commands=["printf ok"] if harness == "codex" else [])
    orch = box.go(shared=True)
    gate, blocked = orch.runs["REQ-901"], orch.runs["REQ-902"]
    assert (gate.status, blocked.status) == ("awaiting_approval", "blocked")
    for run in (gate, blocked):
        assert "lineEvents" not in run.doc
        assert shown(se.render_row(run)) == []
    assert se._line_event_lines(None) == se._line_event_lines([]) == []
    box.approve(orch)
    assert gate.status == "merged" and "lineEvents" not in gate.doc
    assert shown(se.render_row(gate)) == []


def test_events_change_no_terminal(tmp_path):
    """BR-21, AC-15: a run with a refusal or a contained call ends with the terminal, exit
    class, exit code and run-outcome line of the same run with none. With the commit roots on,
    a blocked run whose stream holds Git's index-lock line carries a `sandbox-commit-failed`
    event and not BUG-291's note; with them off it carries the note and no event, as before."""
    os.mkdir(str(tmp_path / "a"))
    box = eh.adapter_sandbox(tmp_path / "a", "codex", reqs=REQS + ("REQ-905", "REQ-906"))
    for req, extra in (("REQ-901", refusal("codex")), ("REQ-902", {})):
        box.blocked(req, text=ACCOUNT, **extra)
    for req, extra in (("REQ-903", {"commands": [contained(FENCE_A), contained(FENCE_B),
                                                 rerun(FENCE_A)]}), ("REQ-904", {})):
        box.req(req, text=GATE_TEXT, **extra)
    for req, extra in (("REQ-905", refusal("codex")), ("REQ-906", {})):
        box.req(req, status="failed", claim="failed", text=FAILED, **extra)
    orch = box.go(shared=True)
    for with_event, without in (("REQ-901", "REQ-902"), ("REQ-903", "REQ-904"),
                                ("REQ-905", "REQ-906")):
        a, b = orch.runs[with_event], orch.runs[without]
        assert events(a) and not events(b), (with_event, without)
        assert (a.status, a.exec["exitClass"], a.exec["exitCode"]) == \
            (b.status, b.exec["exitClass"], b.exec["exitCode"]), (with_event, without)
        assert outcome(box, with_event) == outcome(box, without), (with_event, without)
    assert [o["terminal"] for o in box.outcomes("REQ-901")] == ["blocked"]
    assert [o["terminal"] for o in box.outcomes("REQ-905")] == ["failed"]
    assert orch.runs["REQ-903"].status == "awaiting_approval"

    os.mkdir(str(tmp_path / "b"))
    box = eh.adapter_sandbox(tmp_path / "b", "codex", reqs=REQS[:2])
    for req in REQS[:2]:
        box.blocked(req, commands=[LOCKED], text=ACCOUNT)
    orch = with_roots(box, {"REQ-901": "roots", "REQ-902": "exits"})
    on, off = orch.runs["REQ-901"], orch.runs["REQ-902"]
    assert events(on) == [{"launch": 1, "kind": se.SANDBOX_COMMIT_FAILED, "line": GIT_SAID,
                           "fence": None, "rerun": None}]
    assert not [n for n in on.doc.get("notes", []) if "the session's log holds Git's" in n]
    assert "lineEvents" not in off.doc
    assert len([n for n in off.doc.get("notes", []) if "the session's log holds Git's" in n]) == 1
    assert (on.status, on.exec["exitClass"], on.exec["exitCode"]) == ("blocked", "ok", 0)
    assert (off.status, off.exec["exitClass"], off.exec["exitCode"]) == ("blocked", "ok", 0)
    assert outcome(box, "REQ-901") == outcome(box, "REQ-902")
    assert shown(se.render_row(on)) == [
        "  lines: 0 refused, 0 fence calls contained (a lower bound)",
        "  sandboxed commit failed, the commit roots did not hold (launch 1): %s" % GIT_SAID]


def test_a_commit_that_landed_is_not_a_failed_one(tmp_path):
    """Measured 2026-12-02 under the commit roots: a sandboxed `git commit` landed, exited 0 and
    printed `error: Unable to create '…packed-refs.lock': Operation not permitted` (and, in
    another arrangement, `'…AUTO_MERGE.lock'`). Neither is Git's index-lock line, so neither is
    a `sandbox-commit-failed` event, with the roots on or off, and neither writes BUG-291's
    note."""
    box = eh.adapter_sandbox(tmp_path, "codex", reqs=REQS[:3])
    landed = ["echo \"error: Unable to create '/abs/widgets/.git/%s': Operation not permitted\"; "
              "exit 0" % name for name in ("packed-refs.lock", "AUTO_MERGE.lock")]
    box.req("REQ-901", commands=landed)
    box.blocked("REQ-902", commands=landed, text=ACCOUNT)
    box.blocked("REQ-903", commands=landed, text=ACCOUNT)
    orch = with_roots(box, {"REQ-901": "roots", "REQ-902": "roots", "REQ-903": "exits"})
    assert orch.runs["REQ-901"].status == "awaiting_approval"
    for req in REQS[:3]:
        run = orch.runs[req]
        assert "packed-refs.lock" in eh.read_text(run.file("stdout.json"))
        assert "lineEvents" not in run.doc, (req, run.doc.get("lineEvents"))
        assert not [n for n in run.doc.get("notes", []) if "the session's log holds Git's" in n]
        assert shown(se.render_row(run)) == []


def test_control_characters_reach_the_row_as_spaces(tmp_path):
    """LESSON-917: every field the row prints from a line event is the harness's text or a
    command's, so each reaches the operator's terminal as one printable line. Through the
    engine: a refused line, a contained call's line and a Git lock line carrying ESC and BEL
    are recorded as the harness wrote them and printed with spaces in their place. In the
    record: control characters in every field of every kind print the same way, and no field
    starts a line of its own."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    locked = ("printf \"fatal: Unable to create '/abs/w\\033[2K\\007/.git/worktrees/R/"
              "index.lock': Operation not permitted\\n\"; exit 128")
    box.blocked(refused=[["rm -f /tmp/x\x1b[2J\x07 && git add a", PREFIX]],
                commands=[contained(FENCE_B, why="\x1b[31mred\x1b[0m"), locked], text=ACCOUNT)
    orch = with_roots(box, {"REQ-901": "roots"})
    run = orch.runs["REQ-901"]
    found = events(run)
    assert [e["kind"] for e in found] == ["refused", "contained", se.SANDBOX_COMMIT_FAILED]
    assert all("\x1b" in e["line"] for e in found), found
    row = se.render_row(run)
    assert all(ch.isprintable() for line in row for ch in line), row
    lines = shown(row)
    assert lines[0] == "  lines: 1 refused, 1 fence calls contained (a lower bound)"
    assert "rm -f /tmp/x [2J " in lines[1] and SAID in lines[1], lines
    assert lines[2] == "  contained and never rerun (launch 1): %s" % FENCE_B
    assert lines[3].endswith("Unable to create '/abs/w [2K /.git/worktrees/R/index.lock': "
                             "Operation not permitted"), lines

    run.doc["lineEvents"] = [
        {"launch": EVIL, "kind": "refused", "line": EVIL, "fence": EVIL, "rerun": EVIL},
        {"launch": EVIL, "kind": "contained", "line": EVIL, "fence": EVIL, "rerun": None},
        {"launch": [EVIL], "kind": se.SANDBOX_COMMIT_FAILED, "line": EVIL, "fence": None,
         "rerun": None},
        "not an event", {"kind": EVIL, "line": EVIL}]
    row = se.render_row(run)
    assert all(ch.isprintable() for line in row for ch in line), row
    assert not [line for line in row if line.lstrip().startswith("| evil")], row
    flat = se._one_line(EVIL)
    assert shown(row) == [
        "  lines: 1 refused, 1 fence calls contained (a lower bound)",
        "  refused (launch %s): %s" % (se._one_line(EVIL, 20), flat),
        "  contained and never rerun (launch %s): %s" % (se._one_line(EVIL, 20), flat),
        "  sandboxed commit failed, the commit roots did not hold (launch %s): %s"
        % (se._one_line([EVIL], 20), flat)], row


class _Counting(object):
    """A compiled pattern whose ``finditer`` calls are counted."""

    def __init__(self, pattern):
        self.pattern = pattern
        self.calls = 0

    def finditer(self, text):
        self.calls += 1
        return self.pattern.finditer(text)


def test_a_long_launch_is_read_once(tmp_path, monkeypatch):
    """C3.4 (Phase 5): the rerun ids are found in one pass over the launch's items, and the
    scan for contained calls stops once :data:`LINE_EVENTS_MAX` events are found: a session
    that loops on a chained runner call costs one read of its stream, not one per line. What
    is recorded is as before: the cap, and `rerun` true only for an id a later item ran
    through the runner and was not contained."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    line = "fence_run_sandboxed: %s: %s\n" % (FENCE_A, fr.SANDBOXED_WHY)

    def item(command, output):
        return {"type": "item.completed", "item": {"type": "command_execution",
                                                   "command": command,
                                                   "aggregated_output": output}}
    stream = [{"type": "thread.started", "thread_id": "session-x"},
              item("printf x > f && fence-run run '%s'" % FENCE_B,
                   "fence_run_sandboxed: %s: %s\n" % (FENCE_B, fr.SANDBOXED_WHY))]
    stream += [item("printf x > f && fence-run run '%s'" % FENCE_A, line)] * 400
    stream += [item("fence-run run '%s'" % FENCE_A, "ok\n"), {"type": "turn.completed"}]
    with open(run.file("stdout.9.json"), "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(event) + "\n" for event in stream))
    calls, contained_ = _Counting(se.RUNNER_CALL), _Counting(se.CONTAINED)
    monkeypatch.setattr(se, "RUNNER_CALL", calls)
    monkeypatch.setattr(se, "CONTAINED", contained_)
    orch._line_events(run, "stdout.9.json", {"denials": []}, "")
    found = events(run, 9)
    assert len(found) == se.LINE_EVENTS_MAX
    assert (found[0]["fence"], found[0]["rerun"]) == (FENCE_B, False)
    assert all((e["fence"], e["rerun"]) == (FENCE_A, True) for e in found[1:]), found[:3]
    assert calls.calls == 402, calls.calls
    assert contained_.calls == se.LINE_EVENTS_MAX, contained_.calls
