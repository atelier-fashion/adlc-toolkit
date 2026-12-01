"""BUG-301: an exec close-out is told to push and open its chore PR with no route for either.

``/wrapup --close-out`` rule 5, as ``exec_prompt._CLOSEOUT_PAIRS`` rewrote it, told the resumed
session to commit, push, and "open the chore PR via ``adlc_forge_pr_create``". Neither is a
fence: the close-out view holds no push fence and no fence that calls ``adlc_forge_pr_create``,
and the exec notes forbid sourcing a partial. On Codex a plain ``git push`` has no exec allow and
an improvised forge call runs in the sandbox, which has no network; on Claude ``git push`` is
admitted but no ``.`` or ``source`` is. The fake harness pushed and opened the PR itself, so
every fake close-out passed where a real one had no way through (LESSON-891).

The session now commits and reports its commit; the engine checks that commit is the chore
branch's tip and descends from the integration branch the close-out was cut from, pushes that
oid, opens the chore PR, then gates and merges it as before.
"""

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import toolkit_root  # noqa: E402

REQ = "REQ-901"
BRANCH = "chore/%s-close-out" % REQ
TOOLKIT = toolkit_root.toolkit_root()


def _approved(tmp_path, harness="claude", closeout=None):
    box = eh.adapter_sandbox(tmp_path, harness)
    if closeout is not None:
        box.req(closeout=closeout)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    box.approve(orch)
    return box, run


def _chore_creates(box):
    return [c for c in box.calls("pr_create") if "--head" in c["argv"] and
            c["argv"][c["argv"].index("--head") + 1] == BRANCH]


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug301_the_close_out_prompt_asks_for_no_push_and_no_forge_call(tmp_path, harness):
    """The close-out the engine launches after a real pinned merge (fake harness, mock forge)
    names no forge operation at all, tells the session to push nothing and open no PR, and asks
    for the commit it made on line 2."""
    box, run = _approved(tmp_path, harness)
    prompt = eh.read_text(run.file("close-out-prompt.txt"))
    assert re.findall(r"adlc_forge_\w+", prompt) == []
    assert "partials/forge.sh" not in prompt
    assert "Push nothing and open no PR" in prompt
    assert "`Chore commit: <sha>`" in prompt and "Chore PR:" not in prompt


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug301_the_engine_pushes_and_opens_the_chore_pr(tmp_path, harness):
    """A session that only commits, as rule 5 now says, closes out: the engine pushes the
    commit the session reported, opens the chore PR from the primary repo, and merges it."""
    box, run = _approved(tmp_path, harness)
    assert run.status == "merged"
    state = run.read_primary_state()
    assert state["closeOut"]["status"] == "ok", state["closeOut"]
    [create] = _chore_creates(box)
    assert create["repo"] == str(box.repo), "the engine opened it, not the session"
    argv = create["argv"]
    assert argv[argv.index("--base") + 1] == "main"
    assert argv[argv.index("--title") + 1] == "chore(%s): close-out" % REQ
    assert len(box.calls("pr_merge")) == 2, "the feature PR, then the chore PR"
    [pushed] = [e for e in _log(run) if e["kind"] == "chore_pushed"]
    assert pushed["argv"][0] == BRANCH and pushed["argv"][2] == "0"
    assert re.fullmatch(r"[0-9a-f]{40}", pushed["argv"][1])
    assert [e["kind"] for e in _log(run) if e["kind"].startswith("chore_")] == [
        "chore_pushed", "chore_pr_opened"]


def _log(run):
    path = run.file("orchestrator.log")
    return [json.loads(ln) for ln in eh.read_text(path).splitlines()] if os.path.exists(path) \
        else []


@pytest.mark.parametrize("closeout,reason", [
    ({"report_commit": "f" * 40},
     "the close-out reported commit %s, but %s is at " % ("f" * 40, BRANCH)),
    ({"no_commit": True}, "the close-out committed nothing on %s" % BRANCH),
])
def test_bug301_no_push_and_no_pr_for_a_commit_the_engine_cannot_vouch_for(tmp_path, closeout,
                                                                         reason):
    """A reported commit that is not the branch's tip, or a branch the session never moved,
    fails the close-out before anything is pushed or opened; the REQ's merge stands."""
    box, run = _approved(tmp_path, closeout=closeout)
    assert run.status == "merged"
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed" and closing["reason"].startswith(reason), closing
    assert _chore_creates(box) == []
    assert len(box.calls("pr_merge")) == 1
    assert eh.git(box.bare, "branch", "--list", BRANCH).strip() == ""


def test_bug301_rule_5_holds_on_the_skill_as_shipped():
    """Rule 5's rewrite anchors on the skill's own sentence (it must match once, or the view
    does not build), and the view names no forge operation and no push for the session."""
    view = ep.closeout_view(TOOLKIT)
    assert re.findall(r"adlc_forge_\w+", view) == []
    assert "Push nothing and open no PR" in view
    assert "line 2 `Chore commit: <sha>`" in view
