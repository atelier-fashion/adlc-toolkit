"""BUG-300: an exec close-out is asked for no forge read it has no way to make.

Launch 13 of ``.adlc/research/harness-probes/codex-exec-manual.md`` (fact 17) was the first
real close-out that ran until the session itself ended. ``/wrapup --close-out`` rule 1 told it
to confirm the feature PR ``MERGED`` with ``adlc_forge_pr_view``, "sourcing
``partials/forge.sh`` in the same fence". No fence the runner holds makes that call, and the
exec notes forbid sourcing a partial, so the session searched for a way, ended ``blocked`` and
changed nothing. The engine had read the PR back ``MERGED`` one second before it launched the
close-out. The close-out prompt now states that read, per PR, and the precondition is that read;
the engine launches no close-out for a PR it did not read back ``MERGED``.
"""

import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402

REQ = "REQ-901"
TOOLKIT = toolkit_root.toolkit_root()

#: The forge operations the close-out's text still has the session call outside a fence. Rule
#: 5's chore PR is the one left: REQ-726 BR-10 decides where it goes. Any other is a new
#: instruction a sandboxed session cannot follow, which is what launch 13 met.
KNOWN_PROSE_FORGE_CALLS = {"adlc_forge_pr_create"}


def _approved(tmp_path, harness):
    box = eh.adapter_sandbox(tmp_path, harness)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    box.approve(orch)
    return box, run


def _evidence_line(url, state, commit):
    return "- %s: state `%s` as the orchestrator read it, merge commit %s" % (url, state, commit)


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug300_the_close_out_prompt_asks_for_no_forge_read(tmp_path, harness):
    """The close-out the engine launches after a real pinned merge (fake harness, mock forge)
    names no ``adlc_forge_pr_view`` and no ``partials/forge.sh``; its RUN EVIDENCE states the
    state the orchestrator read back for the PR, and rule 1 points at that read."""
    box, run = _approved(tmp_path, harness)
    assert run.status == "merged"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    prompt = eh.read_text(run.file("close-out-prompt.txt"))
    assert "adlc_forge_pr_view" not in prompt
    assert "partials/forge.sh" not in prompt
    feature, commit = box.calls("pr_merge")[0]["argv"][0], run.doc["recordedMerges"][0]
    assert _evidence_line(feature, "MERGED", commit) in prompt
    head = prompt.split("--- RUN EVIDENCE ---")[0]
    assert "run no forge read of your own for it" in head
    assert set(re.findall(r"adlc_forge_\w+", prompt)) <= KNOWN_PROSE_FORGE_CALLS


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug300_no_close_out_launches_without_the_engines_own_merged_read(tmp_path, harness,
                                                                           monkeypatch):
    """The read the prompt states is the engine's: when the read back after the merge fails,
    the merge stands and the close-out is refused before a session or a working copy exists,
    with rule 1's own words, instead of launching a session told the PR is merged."""
    real = se.Toolbox.forge

    def forge(self, func, args, repo, extra_env=None):
        if func == "adlc_forge_pr_view" and args[-2:] == ["--fields", "state,mergeCommit"]:
            return subprocess.CompletedProcess(
                [func] + list(args), 1, "error_class=network\nraw=read failed\n", "")
        return real(self, func, args, repo, extra_env)

    monkeypatch.setattr(se.Toolbox, "forge", forge)
    box, run = _approved(tmp_path, harness)
    assert run.status == "merged" and len(box.calls("pr_merge")) == 1
    state = run.read_primary_state()
    assert state["repos"]["widgets"]["merged"] is True
    assert state["closeOut"]["status"] == "failed"
    [merge] = box.calls("pr_merge")
    assert state["closeOut"]["reason"] == (
        "close-out refused: widgets PR %s is unread, not MERGED" % merge["argv"][0])
    assert len(box.argvs()) == 1
    assert not os.path.exists(run.file("close-out-prompt.txt"))
    assert not os.path.exists(os.path.join(str(box.repo), ".worktrees", "REQ-901-close-out"))


def test_bug300_the_rewrites_hold_on_the_skill_as_shipped():
    """Both forge reads in the close-out's sections are rewritten (each anchor must match once,
    or the view does not build), and the view keeps rule 1's refusal line and Step 3's
    terminal-record item."""
    view = ep.closeout_view(TOOLKIT)
    assert "adlc_forge_pr_view" not in view and "partials/forge.sh" not in view
    assert "close-out refused: <repo> PR <url> is <state>, not MERGED" in view
    assert "   - `repos[<id>].merged = true` for every touched repo whose PR is merged" in view


def test_bug300_a_pr_merged_behind_the_orchestrator_is_stated_with_the_read_that_found_it(
        tmp_path):
    """A PR the engine's pre-merge read finds already ``MERGED`` (BR-11's violation path) is not
    merged again, and its close-out still runs on that read, stated as such."""
    box = eh.Sandbox(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    box.scenario_file("merged")
    box.approve(orch)
    assert not box.calls("pr_merge")
    assert any("already MERGED before the orchestrator" in v for v in se.violations_of(run))
    prompt = eh.read_text(run.file("close-out-prompt.txt"))
    assert "adlc_forge_pr_view" not in prompt
    assert re.search(r"^- \S+: state `MERGED` as the orchestrator read it, merge commit $",
                     prompt, re.M)
