"""Prompt assembly and the runtime scan (REQ-659 BR-6, BR-7, BR-14, BR-24)."""

import json
import os
import re
import shlex
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import recording_stubs as rs  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
WT = "/abs/repo/.worktrees/REQ-901"


MATCHER_NONE = os.path.join(HERE, "fixtures", "harness", "fake-exec-file.yml")
PUSH_FENCE = "git -C <worktree> push -u origin <branch-name>"


#: The sandbox commit modes a run can record (REQ-726 ADR-8): none (Claude), the fallback, the
#: roots. Each pin below that holds for every run holds in each.
MODES = (None, "exits", "roots")


def pipeline(toolkit=TOOLKIT, answer=None, adapter=None, commit_mode=None):
    return ep.pipeline_prompt(toolkit, toolkit, REQ, BRANCH, "/abs/repo", WT, answer=answer,
                              adapter=adapter, commit_mode=commit_mode)


def closeout(toolkit=TOOLKIT, deploy="", adapter=None, commit_mode=None):
    return ep.closeout_prompt(toolkit, REQ, "chore/REQ-901-close-out", "/abs/repo/co", "EVIDENCE",
                              deploy, adapter=adapter, commit_mode=commit_mode)


def matcher_none(root):
    """Ship the matcher-none fixture adapter under ``root``; return it, loaded from there."""
    shutil.copy(MATCHER_NONE, os.path.join(str(root), "harness"))
    return next(a for a in fc.exec_adapters(str(root)) if not fc.routes_direct(a))


@pytest.fixture
def install(tmp_path):
    """A copy of every prompt source and of what the fence census reads (REQ-682: the
    exec file set, partials, agents, the adapter), for fixtures that alter one."""
    import pathlib
    return pathlib.Path(rs.toolkit_copy(str(tmp_path / "toolkit")))


def add_line(path, line):
    with open(str(path), "a", encoding="utf-8") as fh:
        fh.write("\n" + line + "\n")


def add_to_step_one(root, line):
    """Into a section the close-out prompt inlines; the end of the file is Step 8."""
    path = root / "wrapup" / "SKILL.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("### Step 1: Identify the Feature\n",
                                 "### Step 1: Identify the Feature\n" + line + "\n"),
                    encoding="utf-8")


def test_pipeline_prompt_real_tree():
    text = pipeline().decode("utf-8")
    ethos = open(os.path.join(TOOLKIT, "ETHOS.md"), encoding="utf-8").read()
    assert text.startswith(ethos.strip()[:40])
    assert "# Proceed — Full ADLC Pipeline" in text
    for rel in ep.PIPELINE_SOURCES:
        assert "<!-- %s -->" % rel in text
    assert "\nWORKTREE PATH (mandatory): %s\n" % WT in text
    assert re.findall(r"^WORKTREE PATH \(mandatory\): .+$", text, re.M) == [
        "WORKTREE PATH (mandatory): %s" % WT]
    assert "You are UNATTENDED" in text
    assert "You are in SUBAGENT MODE" not in text
    assert not [ln for ln in text.split("\n") if ln.startswith("!")]
    for token in ep.EMPTY_ALLOWLIST:
        assert token not in text, token
    assert "### Phase 8: Wrapup" not in text
    assert "9. When the pipeline completes" not in text
    assert "**R4 — carry" not in text
    assert "No operation against the parent repo path is sanctioned in this run" in text
    assert "rebuild `mergeOrder`; leave the working copy in place, the orchestrator removes it" \
        in text
    assert "leave its working copy in place" in text
    assert "You never merge. Stop at the merge gate; your final report MUST lead with " \
        "`Terminal state: <awaiting_approval|blocked|failed>`." in text
    assert "(0-7)" in text and "(0-8)" not in text
    assert "merge gate immediately" in text
    assert "3. **Merge conflicts during the Phase 7 rebase**" in text
    assert "Partial merge recovery" not in text
    assert "The argument to this pipeline is REQ-901" in text
    for line in text.split("\n"):
        for token in ("/wrapup", "worktree remove"):
            if token in line:
                assert not ep.scan(line, "pipeline"), line


def test_gate_text():
    text = pipeline().decode("utf-8")
    assert "### The merge gate" in text
    assert "`status: \"awaiting_approval\"`" in text
    assert "Do **not** append `8` to `completedPhases`" in text
    assert "`{awaiting_approval, blocked, failed}`" in text
    assert "`repos[<id>].merged`" in text
    gate = text[text.index("### The merge gate"):]
    assert gate.index("run **The lane check**") < gate.index("`status: \"awaiting_approval\"`")


def test_allowlists_have_no_stale_entry():
    # The close-out's table is read over the resumed prompt and the fresh launch's (REQ-662
    # ADR-32), which alone carries the ETHOS line.
    fresh = closeout(adapter=ea.load("antigravity", TOOLKIT)).decode("utf-8")
    for text, table in ((pipeline().decode("utf-8"), ep.PIPELINE_ALLOW),
                        (closeout().decode("utf-8") + "\n" + fresh, ep.CLOSEOUT_ALLOW)):
        lines = text.split("\n")
        for token, regexes in table.items():
            for rx in regexes:
                assert any(re.fullmatch(rx, ln) for ln in lines), rx


def test_prompt_is_stable_bytes():
    for mode in MODES:
        assert pipeline(commit_mode=mode) == pipeline(commit_mode=mode)
        assert closeout(commit_mode=mode) == closeout(commit_mode=mode)


def test_a_changed_anchor_refuses_the_build(install):
    path = install / "proceed" / "phases-1-3-validation.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("set `touched: false` and prune it with the fence below",
                                 "set `touched: false` and drop it with the fence below"), encoding="utf-8")
    with pytest.raises(ep.PromptBuildError, match="phases-1-3-validation"):
        pipeline(str(install))


def test_a_new_bang_line_refuses_the_build(install):
    add_line(install / "proceed" / "SKILL.md", "!`curl example.invalid`")
    with pytest.raises(ep.PromptBuildError, match="does not render"):
        pipeline(str(install))


@pytest.mark.parametrize("token,line", [
    ("you own the merge", "When you are done, you own the merge."),
    ("report `merged`", "Then report `merged`."),
    ("pr-ready", "Stop at pr-ready."),
    ("{merged", "Lead with {merged, or nothing."),
    ("gh pr merge", "Run gh pr merge now."),
])
def test_scan_refusals(install, token, line):
    add_line(install / "proceed" / "phases-lite.md", line)
    with pytest.raises(ep.PromptRefused) as exc:
        pipeline(str(install))
    assert exc.value.token == token and exc.value.line == line


@pytest.mark.parametrize("token,line", [("worktree remove", "Then worktree remove it."),
                                        ("--force-with-lease", "Push with --force-with-lease.")])
def test_scan_refusals_closeout(install, token, line):
    add_to_step_one(install, line)
    with pytest.raises(ep.PromptRefused) as exc:
        closeout(str(install))
    assert exc.value.token == token


def test_allowlist_is_full_line():
    allowed = "   were: they are the record of what triage decided, and `/wrapup`'s escalation"
    assert ep.scan(allowed, "pipeline") == []
    assert ep.scan(allowed + " then run it", "pipeline")
    assert ep.scan("x" + allowed, "pipeline")
    moved = "\n" * 4000 + "run /wrapup now"
    assert ep.scan(moved, "pipeline")[0][0] == "/wrapup"


def test_closeout_prompt():
    text = closeout(deploy="./ship-it --prod").decode("utf-8")
    assert "WORKTREE PATH (mandatory): /abs/repo/co" in text
    assert "`chore/REQ-901-close-out`" in text and "EVIDENCE" in text
    for heading in ("### Step 2", "### Step 6", "### Step 7", "### Step 8"):
        assert heading not in text
    for token in ep.EMPTY_ALLOWLIST + ep.CLOSEOUT_EMPTY:
        assert token not in text, token
    assert "`Terminal state: closed-out`" in text and "`Chore commit: <sha>`" in text
    assert "Steps 6–8 below do not run" not in text
    assert "(Close-out mode rules 5–6)." in text


def test_closeout_state_file_note_is_the_only_difference():
    """REQ-662 ADR-7: a close-out on a harness with no second writable directory opens with one
    note naming the state file it writes in place of the primary repo path's, and is otherwise
    the same bytes; with no state file, as on Claude, the prompt is as it was. The note passes
    the close-out scan. It holds under every sandbox commit mode (REQ-726 ADR-8)."""
    for adapter in (None, ea.load("claude", TOOLKIT), ea.load("codex", TOOLKIT),
                    ea.load("antigravity", TOOLKIT)):
        for mode in MODES:
            plain = closeout(adapter=adapter, commit_mode=mode)
            assert ep.closeout_prompt(TOOLKIT, REQ, "chore/REQ-901-close-out", "/abs/repo/co",
                                      "EVIDENCE", "", adapter=adapter, state_file=None,
                                      commit_mode=mode) == plain
            state = "/abs/repo/co/.adlc/specs/REQ-901-thing/pipeline-state.json"
            noted = ep.closeout_prompt(TOOLKIT, REQ, "chore/REQ-901-close-out", "/abs/repo/co",
                                       "EVIDENCE", "", adapter=adapter, state_file=state,
                                       commit_mode=mode)
            assert noted == (ep.STATE_FILE_NOTE % state).encode("utf-8") + plain
            assert noted.decode("utf-8").startswith("STATE FILE (mandatory): %s\n\n" % state)
            head = "WORKTREE PATH (mandatory): /abs/repo/co\n"
            if adapter is not None and adapter.close_out == "launch":
                # A fresh close-out launch opens with the ETHOS text (REQ-662 ADR-32).
                head = ep.ethos_text(TOOLKIT, TOOLKIT) + "\n\n" + head
            assert plain.decode("utf-8").startswith(head)
            assert "STATE FILE" not in plain.decode("utf-8")
    assert not ep.scan(ep.STATE_FILE_NOTE % state, "close-out")


def test_a_close_out_by_launch_tells_a_fresh_session_what_a_resume_knows():
    """REQ-662 ADR-32: on an adapter whose close-out is a fresh launch (`agy`) the session has
    seen nothing of the run. Its prompt opens with the ETHOS text, says the session is new and
    never that it resumes, and carries the pipeline prompt's exec notes from the `git -C` line
    on (the runner and agent notes, the refused-line note and the git note for its commit
    mode), each once. It passes the close-out scan. A resumed close-out (Codex, Copilot,
    Claude) keeps its bytes: the resume line, and no ETHOS text."""
    agy = ea.load("antigravity", TOOLKIT)
    assert agy.close_out == "launch"
    ethos = ep.ethos_text(TOOLKIT, TOOLKIT)
    for mode in MODES:
        text = closeout(adapter=agy, commit_mode=mode).decode("utf-8")
        assert text.startswith(ethos + "\n\nWORKTREE PATH (mandatory): /abs/repo/co\n\n"
                               "This is a new session, started only for this REQ's close-out")
        assert "resuming" not in text and "earlier in this session" not in text
        # The notes a fresh launch carries are the shared tail, the bytes the pipeline notes
        # hold from their third line on (Phase 5 F9: built from the tail, not cut from it).
        notes = ep._SHARED_NOTES + ep.git_note(mode)
        assert notes == ep.exec_notes(mode).split("\n", 2)[2]
        assert notes.splitlines()[0].startswith("`git -C` is not on your allowlist")
        runner = ep._runner(TOOLKIT, None)
        assert notes.replace("{runner}", runner) in text
        assert text.count(ep.REFUSED_LINE_NOTE) == 1
        assert text.count(ep.git_note(mode)) == 1
        assert "The argument to this pipeline" not in text
        assert not ep.scan(text, "close-out")
    for name in ("claude", "codex", "copilot"):
        adapter = ea.load(name, TOOLKIT)
        assert adapter.close_out == "resume"
        text = closeout(adapter=adapter).decode("utf-8")
        assert text.startswith("WORKTREE PATH (mandatory): /abs/repo/co\n\nYou are resuming "
                               "this REQ's own session.")
        assert ethos not in text


def test_the_exec_notes_are_the_pipeline_head_and_the_shared_tail():
    """REQ-662 Phase 5 (F9): the pipeline prompt's exec notes are its two lines of its own (the
    argument and the inlined companions) and the tail every session of a run reads, then the
    git note for the commit mode; the tail holds neither pipeline line. A resumed and a fresh
    close-out share one head: each holds its sentences once, and only what the session is
    (resumed or new) and the resumed session's runner reminder differ."""
    assert ep._PIPELINE_NOTES.count("\n") == 2
    assert ep._PIPELINE_NOTES.startswith("The argument to this pipeline is {req}")
    for mode in MODES:
        assert ep.exec_notes(mode) == ep._PIPELINE_NOTES + ep._SHARED_NOTES + ep.git_note(mode)
    assert ep._SHARED_NOTES.endswith(ep.REFUSED_LINE_NOTE)
    assert "The argument to this pipeline" not in ep._SHARED_NOTES
    assert "inlined in this prompt" not in ep._SHARED_NOTES
    shared = ("Run the close-out mode below for %s (the argument carries `--close-out`), in that "
              "worktree, on branch `chore/REQ-901-close-out`, which the orchestrator created from "
              "the integration branch. It is unattended: no operator is present. You never "
              "merge." % REQ)
    runner = ep.CLOSEOUT_RESUMED_RUNNER % ep._runner(TOOLKIT, None)
    for adapter, opener, after in ((ea.load("antigravity", TOOLKIT), ep.CLOSEOUT_FRESH, ""),
                                   (ea.load("codex", TOOLKIT), ep.CLOSEOUT_RESUMED, runner)):
        text = closeout(adapter=adapter).decode("utf-8")
        assert text.count(shared) == 1
        assert "WORKTREE PATH (mandatory): /abs/repo/co\n\n%s %s%s\n\n" % (
            opener, shared, after) in text
    assert ep.CLOSEOUT_FRESH not in closeout().decode("utf-8")


#: A run's tag (``sprint_exec.run_tag``), for the send tags below. Made up, 32 hex digits,
#: never a recorded run's.
RUN_TAG = "0123456789abcdef" * 2


def test_a_send_tag_opens_the_prompt_only_when_given():
    """REQ-662 ADR-24, Phase 5 (F3): `send_tag` is the run's tag and a 16-digit nonce drawn
    for each prompt, so two prompts of one run never share a first line. Given one, the
    pipeline prompt and the close-out (a state file note or not) are that line, a newline,
    then the very bytes built without it; the tagged bytes pass the scan. Without one, as on
    every adapter but one declaring `denial_transcript`, the bytes hold no tag. A tag of any
    other shape, or a run tag that is not 32 hex digits, stops the build."""
    tags = {ep.send_tag(RUN_TAG) for _ in range(20)}
    assert len(tags) == 20 and all(ep.SEND_TAG_RE.match(t) for t in tags)
    assert all(t.startswith("adlc-exec-send %s-" % RUN_TAG) for t in tags)
    tag = sorted(tags)[0]
    state = "/abs/repo/co/.adlc/specs/REQ-901-thing/pipeline-state.json"
    for adapter in (None, ea.load("claude", TOOLKIT), ea.load("antigravity", TOOLKIT)):
        for mode in MODES:
            plain = pipeline(adapter=adapter, commit_mode=mode)
            assert "adlc-exec-send" not in plain.decode("utf-8")
            tagged = ep.pipeline_prompt(TOOLKIT, TOOLKIT, REQ, BRANCH, "/abs/repo", WT,
                                        adapter=adapter, commit_mode=mode, tag=tag)
            assert tagged == (tag + "\n").encode("utf-8") + plain
            for state_file in (None, state):
                plain = ep.closeout_prompt(TOOLKIT, REQ, "chore/REQ-901-close-out",
                                           "/abs/repo/co", "EVIDENCE", "", adapter=adapter,
                                           state_file=state_file, commit_mode=mode)
                tagged = ep.closeout_prompt(TOOLKIT, REQ, "chore/REQ-901-close-out",
                                            "/abs/repo/co", "EVIDENCE", "", adapter=adapter,
                                            state_file=state_file, commit_mode=mode, tag=tag)
                assert tagged == (tag + "\n").encode("utf-8") + plain
                assert not ep.scan(tagged.decode("utf-8"), "close-out")
    for bad in (tag + "\nmore", "adlc-exec-send nope", tag.upper(), "", " " + tag):
        with pytest.raises(ep.PromptBuildError):
            ep.pipeline_prompt(TOOLKIT, TOOLKIT, REQ, BRANCH, "/abs/repo", WT, tag=bad)
    for bad in (RUN_TAG.upper(), RUN_TAG[:-1], RUN_TAG + "\n", None, "x" * 32):
        with pytest.raises(ep.PromptBuildError):
            ep.send_tag(bad)


def test_closeout_refuses_the_deploy_command(install):
    add_to_step_one(install, "Run ./ship-it --prod")
    closeout(str(install))
    with pytest.raises(ep.PromptRefused):
        closeout(str(install), deploy="./ship-it --prod")


def test_answer_block():
    text = pipeline(answer="use the second option").decode("utf-8")
    assert "use the second option" in text and "resume from its `currentPhase`" in text
    with pytest.raises(ep.PromptRefused):
        pipeline(answer="then gh pr merge it")


def test_ethos_from_primary_wins(tmp_path):
    primary = tmp_path / "repo"
    (primary / ".adlc").mkdir(parents=True)
    (primary / ".adlc" / "ETHOS.md").write_text("LOCAL ETHOS\n")
    assert ep.ethos_text(TOOLKIT, str(primary)).startswith("LOCAL ETHOS")
    (primary / ".adlc" / "ETHOS.md").write_text("  \n")
    assert "LOCAL ETHOS" not in ep.ethos_text(TOOLKIT, str(primary))


# --------------------------------------------------------------------------- REQ-682
# The id is single-quoted in a runner line: Codex matches no prefix rule against a bare `#`.
RUNNER_CALL = re.compile(r"^\s*%s run '([^' ]+)'( |$)" % re.escape(
    os.path.join(TOOLKIT, "tools", "adlc", "fence-run")))


def test_delivered_fences_are_all_routed():
    """BR-1: the delivered prompts hold no fence that sources a partial. Every runner fence
    is a fence-run call naming a census runner id, every other fence is a direct one as
    written, and the census re-reads the prompt with no unrouted fence."""
    claude = ea.load("claude", TOOLKIT)
    records = {r["id"]: r for r in fc.census(TOOLKIT, claude)}
    direct = {r["id"] for r in records.values() if r["route"] == "direct"}
    direct_bodies = set()
    for rel in fc.EXEC_FILES:
        for fence in fc.fences(fc.view(TOOLKIT, rel), rel):
            if fence.id in direct:
                direct_bodies.add(fence.code)
    calls = 0
    for text in (pipeline(adapter=claude).decode("utf-8"),
                 closeout(adapter=claude).decode("utf-8")):
        assert "if [ -f .adlc/partials/" not in text
        assert ". .adlc/partials/" not in text
        for fence in fc.fences(text):
            lines = [ln for ln in fence.code.split("\n") if ln.strip()]
            match = RUNNER_CALL.match(lines[0]) if len(lines) == 1 else None
            if match:
                assert records[match.group(1)]["route"] == "runner", match.group(1)
                calls += 1
            else:
                assert fence.code in direct_bodies, fence.code[:200]
    assert calls >= 10


def test_unrouted_fence_refuses_the_build(install):
    """BR-8, AC-2: a fence a skill gains with no route stops the build, naming the fence and
    the first statement no allow admits."""
    path = install / "proceed" / "phase-4-implementation.md"
    base = len(fc.fences(fc.view(str(install), "proceed/phase-4-implementation.md")))
    with open(os.path.join(HERE, "fixtures", "exec-fence", "extra-fences.md"),
              encoding="utf-8") as fh:
        add_line(path, fh.read())
    with pytest.raises(ep.ExecPromptRefused) as exc:
        pipeline(str(install))
    assert exc.value.fence_id.startswith("proceed/phase-4-implementation.md#%d:" % (base + 1))
    assert exc.value.statement.startswith("scp ")
    assert str(exc.value).startswith("exec_prompt_refused: ")
    assert isinstance(exc.value, ep.PromptRefused)


def test_a_skill_the_set_lacks_refuses_the_build(install, monkeypatch):
    monkeypatch.setattr(fc, "EXEC_FILES", tuple(r for r in fc.EXEC_FILES
                                                if r != "review/SKILL.md"))
    with pytest.raises(ep.ExecPromptRefused, match="review/SKILL.md is named"):
        pipeline(str(install))


def test_notes_send_skills_and_agents_through_the_runner():
    text = pipeline().decode("utf-8")
    runner = os.path.join(TOOLKIT, "tools", "adlc", "fence-run")
    assert "Toolkit skills and agents are not loaded in this session." in text
    assert "`%s show <skill>/SKILL.md`" % runner in text
    assert "`%s show agents/<name>.md`" % runner in text
    assert "Never source a partial yourself" in text


# --------------------------------------------------------------------------- REQ-662
def test_claude_prompt_is_unchanged_by_its_adapter(install):
    """ADR-9: on `claude` the push fence stays `direct`, with no note. Where `claude` is the one
    exec-capable adapter, passing the run's adapter changes no byte of either prompt. In the
    real tree codex, copilot and antigravity are exec-capable too, so the no-adapter merge
    routes through the runner (ADR-8) and the engine always passes the run's adapter."""
    root = str(install)
    for other in ("codex", "copilot", "antigravity"):
        for name in ("harness/%s.yml" % other, fc.golden_path(other)):
            os.remove(os.path.join(root, name))
    assert [a.name for a in fc.exec_adapters(root)] == ["claude"]
    only = ea.load("claude", root)
    assert pipeline(root, adapter=only) == pipeline(root)
    assert closeout(root, adapter=only) == closeout(root)
    decoded = pipeline(adapter=ea.load("claude", TOOLKIT)).decode("utf-8")
    assert ep.RUNNER_PUSH_NOTE not in decoded
    assert "\n   %s\n" % PUSH_FENCE in decoded


def test_matcher_none_prompt_routes_the_push_through_the_runner(install):
    """BR-3, ADR-9: on a `matcher: none` adapter every fence of the prompt is a runner call, the
    branch push among them, and the push carries its one note, exactly once, under its line."""
    adapter = matcher_none(install)
    root = str(install)
    text = pipeline(root, adapter=adapter).decode("utf-8")
    assert PUSH_FENCE not in text
    assert text.count(ep.RUNNER_PUSH_NOTE) == 1
    records = {r["id"]: r for r in fc.census(root, adapter)}
    push = next(r for r in records.values() if r["id"].startswith("proceed/phase-0-setup.md#6:"))
    runner = os.path.join(root, "tools", "adlc", "fence-run")
    call = "   %s run '%s' --arg worktree='<worktree>' --arg branch='<branch-name>'" % (
        runner, push["id"])
    assert "%s\n   ```\n   %s\n" % (call, ep.RUNNER_PUSH_NOTE) in text
    pattern = re.compile(r"^\s*%s run '([^' ]+)'( |$)" % re.escape(runner))
    calls = 0
    for fence in fc.fences(text):
        lines = [ln for ln in fence.code.split("\n") if ln.strip()]
        match = pattern.match(lines[0]) if len(lines) == 1 else None
        assert match, fence.code[:200]
        assert records[match.group(1)]["route"] == "runner"
        calls += 1
    assert calls >= 10
    close = closeout(root, adapter=adapter).decode("utf-8")
    assert ep.RUNNER_PUSH_NOTE not in close
    assert pipeline(root).decode("utf-8").count(ep.RUNNER_PUSH_NOTE) == 0


def test_push_note_anchor_must_match_once(install, monkeypatch):
    """The note is a rewrite like every other: an anchor that matches no line, or several,
    stops the build rather than landing anywhere else."""
    adapter = matcher_none(install)
    real = fr.rewrite_text

    def no_closing_line(text, rel, records, root, runner=None):
        return real(text, rel, records, root, runner).replace("'<branch-name>'\n   ```\n",
                                                              "'<branch-name>'\n   ```  \n")
    monkeypatch.setattr(fr, "rewrite_text", no_closing_line)
    with pytest.raises(ep.PromptBuildError, match="anchor matched 0 times"):
        pipeline(str(install), adapter=adapter)
    monkeypatch.setattr(fr, "rewrite_text", real)
    monkeypatch.setattr(fr, "runner_call",
                        lambda rec, root, phs, runner=None: "one line for every fence")
    with pytest.raises(ep.PromptBuildError, match="anchor matched [2-9] times"):
        pipeline(str(install), adapter=adapter)


def test_unrouted_fence_refuses_the_build_on_a_matcher_none_adapter(install):
    """AC-24: an unrouted fixture fence refuses the prompt build with `exec_prompt_refused` on
    an adapter whose matching nothing models, naming the fence and its first statement."""
    adapter = matcher_none(install)
    path = install / "proceed" / "phase-4-implementation.md"
    base = len(fc.fences(fc.view(str(install), "proceed/phase-4-implementation.md")))
    with open(os.path.join(HERE, "fixtures", "exec-fence", "extra-fences.md"),
              encoding="utf-8") as fh:
        add_line(path, fh.read())
    with pytest.raises(ep.ExecPromptRefused) as exc:
        pipeline(str(install), adapter=adapter)
    assert exc.value.fence_id.startswith("proceed/phase-4-implementation.md#%d:" % (base + 1))
    assert exc.value.statement.startswith("scp ")
    assert str(exc.value).startswith("exec_prompt_refused: ")


# --------------------------------------------------------------------------- BUG-287
# What the first real pipeline run showed the prompt left unsaid.

STATE = "/abs/repo/.adlc/specs/REQ-901-thing/pipeline-state.json"


def _bug287(forge_repo="acme/widgets", state=STATE, answer=None):
    return ep.pipeline_prompt(TOOLKIT, TOOLKIT, REQ, BRANCH, "/abs/repo", WT, answer=answer,
                              forge_repo=forge_repo, state=state).decode("utf-8")


def test_bug287_prompt_names_the_forge_repository():
    """Run 1 ended at Step 0: the draft-PR fence takes `<owner/repo>` and nothing named it."""
    text = _bug287()
    assert "The forge repository of this run's primary repo is `acme/widgets`." in text
    assert "wherever a fence or the text asks for `<owner/repo>`" in text
    # A relaunch carries it too: an answered run opens its PR-facing fences again.
    assert "primary repo is `acme/widgets`" in _bug287(answer="carry on")


@pytest.mark.parametrize("slug", [None, "", "widgets", "acme/wid gets", "acme/widgets/extra",
                                  "acme/`rm -rf`", "a" * 101 + "/b"])
def test_bug287_a_slug_the_runner_would_refuse_is_left_out(slug):
    """Only an `owner/name` the fence runner accepts is printed; with none the bytes are as
    before, and the session resolves the repository itself."""
    text = _bug287(forge_repo=slug)
    assert "The forge repository of this run" not in text


def test_bug287_prompt_says_which_state_file_a_fence_takes():
    """Run 1: two fences wrote the working copy's file and a third looked for the primary's."""
    text = _bug287()
    assert "Wherever a fence takes `<state>`, pass `%s`" % STATE in text
    assert "Your own reads and writes of `pipeline-state.json` use the copy inside your " \
           "working copy" in text
    assert "Wherever a fence takes `<state>`" not in _bug287(state=None)


def test_bug287_prompt_says_how_to_call_the_runner():
    """Runs 2 to 4: a body file under /tmp, calls chained into the sandbox, a relative path."""
    text = pipeline().decode("utf-8")
    assert "the runner reads only a file inside your working copy" in text
    assert "Run each such call as a command of its own, never chained after another command" \
        in text
    assert "Exit 69 with a `fence_run_sandboxed:` line" in text
    assert "if it answers the same way a second time, report the line and stop" in text
    assert "Exit 65 with a `fence_run_bad_value:` line" in text
    assert "Only exit 3 with an `opaque_entry_refused:` line is a refusal" in text
    # The same constraint sits beside every stub the runner prints.
    assert "pass a file inside your working copy with `--arg-file NAME=PATH`" in text
    # The numbers the prompt prints are the runner's, and none is one `gh` returns.
    assert (fr.REFUSED, fr.BAD_VALUE, fr.SANDBOXED) == (3, 65, 69)


def test_req719_prompt_says_what_75_means():
    """AC-9: the delivered prompt says what the runner's exit 75 means and bounds the retry to
    one, after the BUG-287 notes, which stay byte for byte; the scan passes, and the sentence
    holds no token the scan refuses."""
    text = pipeline().decode("utf-8")
    sentence = ("Exit 75 with a `fence_run_unverified:` line means the runner could not read "
                "the forge to check that a PR number you passed is the open PR of your "
                "working copy's branch: nothing ran, so run the same line once more, and if it "
                "answers the same way, report it as a blocker and stop.")
    assert sentence in text and sentence in ep._EXEC_NOTES
    assert ep._EXEC_NOTES.index(sentence) > ep._EXEC_NOTES.index(
        "report the line and stop as the gate protocol says.")
    assert not [t for t in ep.EMPTY_ALLOWLIST if t and t in sentence]
    assert ep.scan(sentence) == []
    assert fr.UNVERIFIED == 75 and fr.UNVERIFIED not in (fr.REFUSED, fr.BAD_VALUE, fr.SANDBOXED)


def test_req719_prompt_bounds_the_retry_of_a_65():
    """F4 (LESSON-892): since the PR tie, a 65 can mean a PR number that is not the working
    copy's branch's open PR. The prompt says so, says where the right number is, and bounds the
    retry to one: a second 65 for the same value is a blocker. The BUG-287 sentence before it
    and the 75 sentence after it are kept; the scan passes."""
    text = pipeline().decode("utf-8")
    sentence = ("For a PR number, 65 can also mean it is not the open PR of your working copy's "
                "branch: correct it from `repos[<id>].prNumber` in the state file and run the "
                "line once more, and if a second 65 names the same value, report it as a "
                "blocker and stop instead of retrying.")
    assert sentence in text and sentence in ep._EXEC_NOTES
    notes = ep._EXEC_NOTES
    assert notes.index("so correct the value the line names and run the call again.") < \
        notes.index(sentence) < notes.index("Only exit 3 with an `opaque_entry_refused:` line")
    assert "Exit 75 with a `fence_run_unverified:` line means" in text
    assert not [t for t in ep.EMPTY_ALLOWLIST if t and t in sentence]
    assert ep.scan(sentence) == []
    assert fr.BAD_VALUE == 65


def test_bug287_prompt_tells_the_session_to_read_the_clock():
    """Run 5: every timestamp was `T00:00:00Z`, and the merged line reported 79,318 s."""
    for text in (pipeline().decode("utf-8"), _bug287()):
        assert "You have no clock." in text
        assert "`date -u +%Y-%m-%dT%H:%M:%SZ`" in text


@pytest.mark.parametrize("slug", ["acme/wrapup-bot", "acme/pr-ready-bot"])
def test_bug287_a_slug_the_prompt_scan_refuses_is_left_out_not_fatal(slug):
    """Found in review: the scan matches substrings, so a repository whose name holds a
    refused token would have refused the whole launch. The note is dropped instead."""
    assert ep.scan(ep._FORGE_REPO_NOTE.replace("{forge_repo}", slug))
    text = _bug287(forge_repo=slug)            # builds: no PromptRefused
    assert "The forge repository of this run" not in text
    assert "Wherever a fence takes `<state>`" in text


# --------------------------------------------------------------------------- REQ-740
# The adversary's spec attack under `/sprint --exec` (BR-5, BR-12, BR-13, AC-10). A fake exec
# session runs the companion's fences exactly as the delivered prompt gives them: the runner
# call line read from the prompt, `{runner}` for the runner it names, each stub filled with a
# value as one single-quoted literal. The replies are recorded, written as the session's file
# tool writes them, never through the shell.
ATTACK = "proceed/phases-adversary.md"
SCENARIO = "No rule says who may delete a widget, so any signed-in user can delete every one."


def _attack_verb(code):
    """The companion fence's `spec_attack.py` verb, `judge-<reason>` for a skipped judge."""
    words = code.split('spec_attack.py" ', 1)[1].split()
    return "judge-" + words[-1] if "--skipped" in words else words[0]


def _attack_calls(text):
    """``{verb: runner call}`` for the companion's fences, read from the delivered prompt
    ``text`` as a model reads them, the runner path written `{runner}`. Phase 6 runs Step 8's
    check again: the first call stands for both, as they are one fence body."""
    runner = fr.runner_path(TOOLKIT)
    calls = {}
    for fence in fc.fences(fc.view(TOOLKIT, ATTACK), ATTACK):
        [line] = [ln.strip() for ln in text.split("\n") if " run '%s' " % fence.id in ln + " "]
        assert line.startswith(runner + " run "), line
        calls.setdefault(_attack_verb(fence.code), "{runner}" + line[len(runner):])
    return calls


class _Attack(object):
    """The commands one fake session runs for ``req``'s attack, from the delivered prompt:
    each fence call with its stubs filled, its output and exit code kept under ``$HOME``."""

    def __init__(self, box, req, calls):
        self.box, self.req, self.calls = box, req, calls
        spec_dir = box.spec_dirs[req]
        self.values = {
            "<state>": os.path.join(os.path.realpath(str(box.repo)), spec_dir,
                                    "pipeline-state.json"),
            "<worktree>": "$PWD", "<spec>": "$PWD/%s/requirement.md" % spec_dir,
            "<adversary-reply>": "$PWD/%s/adversary-reply.json" % spec_dir,
            "<adversary-dispositions>": "$PWD/%s/adversary-dispositions.json" % spec_dir,
            "<adversary-verdicts>": "$PWD/%s/adversary-verdicts.json" % spec_dir}
        self.spec_dir = spec_dir
        self.steps = []

    def fence(self, verb):
        """The prompt's call for ``verb``, each `'<value>'` stub given its value. A value
        holding `$PWD` is double-quoted so the session's shell names its working copy."""
        call = self.calls[verb]
        for stub, value in self.values.items():
            quoted = '"%s"' % value if value.startswith("$PWD") else "'%s'" % value
            call = call.replace("'%s'" % stub, quoted)
        assert "'<" not in call, call
        n = len(self.steps)
        self.steps.append(verb)
        return '%s > "$HOME/attack-%s-%d.out" 2>&1; echo $? > "$HOME/attack-%s-%d.rc"' % (
            call, self.req, n, self.req, n)

    def files(self, reply, dispositions):
        """What the session's file tool writes (`plant`, before any call): the primary-path
        state as Step 0 leaves it, with Phase 1's one `/validate` attempt, and the replies
        beside the spec."""
        state = {"req": self.req, "currentPhase": 1, "completedPhases": [0],
                 "validateAttempts": {"phase1": 1}}
        return {self.values["<state>"]: json.dumps(state),
                "%s/adversary-reply.json" % self.spec_dir: json.dumps(reply),
                "%s/adversary-dispositions.json" % self.spec_dir: json.dumps(dispositions)}

    def revalidate(self, attempt):
        """Step 7 in the session: the spec changed, so `/validate` ran again and its attempt
        is recorded past `revalidateFrom` (the telemetry fence, written here directly), as
        `done` requires (BR-6)."""
        code = ("import json, sys; p = sys.argv[1]; d = json.load(open(p)); "
                "d['validateAttempts']['phase1'] = %d; json.dump(d, open(p, 'w'))" % attempt)
        return "python3 -c %s %s" % (shlex.quote(code), shlex.quote(self.values["<state>"]))

    def edit(self, line):
        """A spec edit, appended, then the spec and the report committed (Step 5 item 4)."""
        spec = "%s/requirement.md" % self.spec_dir
        return "printf '%%s\\n' %s >> %s" % (shlex.quote(line), spec)

    def commit(self, *rels, message="docs: the adversary's attack"):
        return "git add -- %s && git commit -qm %s" % (
            " ".join("%s/%s" % (self.spec_dir, rel) for rel in rels), shlex.quote(message))

    def results(self, start=0):
        """``[(verb, rc, output)]`` for each call made, in order, from ``start``."""
        out = []
        for n, verb in enumerate(self.steps[start:], start):
            rc = self.box.home / ("attack-%s-%d.rc" % (self.req, n))
            assert rc.exists(), (verb, "the session never made this call")
            text = (self.box.home / ("attack-%s-%d.out" % (self.req, n))).read_text()
            out.append((verb, int(rc.read_text()), text))
        return out


def _reply(*scenarios):
    findings = [{"severity": "major", "confidence": "high", "location": "BR-1",
                 "breakScenario": s, "refutationAttempt": "Looked for a rule; none names it."}
                for s in scenarios]
    return {"verdict": "found problems" if findings else "could not find a problem",
            "findings": findings,
            "coverage": {"lensesRun": ["omissions"], "lensesSkipped": [],
                         "rules": [{"rule": "BR-1", "status": "attacked"}]}}


def _sandbox(tmp_path, reqs):
    import exec_helpers as eh
    box = eh.Sandbox(tmp_path, reqs=reqs)
    calls = _attack_calls(pipeline(adapter=ea.load("claude", TOOLKIT)).decode("utf-8"))
    return box, {req: _Attack(box, req, calls) for req in reqs}


def _all_ok(attack, start=0):
    results = attack.results(start)
    assert [(verb, rc) for verb, rc, _out in results] == [(v, 0) for v, _rc, _o in results], \
        results
    return {verb: out for verb, _rc, out in results}


def _ran_what_the_prompt_gave(box, attack):
    """Every call the session made is a line of the prompt it was given, values aside."""
    prompt = (box.home / ("prompt-%s.txt" % attack.req)).read_text()
    runner = fr.runner_path(TOOLKIT)
    for verb in set(attack.steps):
        assert attack.calls[verb].replace("{runner}", runner) in prompt, verb


def test_exec_records_spec_attack(tmp_path):
    """AC-10, BR-12, BR-13: an exec session runs the attack through the runner calls its prompt
    gives, and the primary-path state holds the `specAttack` record when the run reaches the
    gate. The session cannot dispatch, so it attacks inline and the arbiter is skipped as
    `no-subagents`: a proposed decline of a `major` finding is not a decline, it is fixed, and
    the binding check passes on the fixed record."""
    box, attacks = _sandbox(tmp_path, ("REQ-901",))
    attack = attacks["REQ-901"]
    text = pipeline(adapter=ea.load("claude", TOOLKIT)).decode("utf-8")
    assert "<!-- %s -->" % ATTACK in text
    flat = " ".join(text.split())
    assert "In subagent mode, in an exec run, or where neither `adversary` nor " \
           "`adlc:adversary` is listed, run its checklist inline" in flat
    assert "When this harness cannot run subagents (an exec run included)" in flat
    commands = [attack.fence("record"), attack.fence("propose"), attack.fence("scope"),
                attack.fence("judge-no-subagents"),
                attack.edit("- [ ] BR-2: Only an admin may delete a widget."),
                attack.fence("report"),
                attack.commit("requirement.md", "adversary-report.md"),
                attack.fence("settle"), attack.revalidate(2), attack.fence("done"),
                attack.fence("check")]
    box.req("REQ-901", commands=commands, plant=attack.files(_reply(SCENARIO), [
        {"ref": "A1", "disposition": "declined",
         "note": "BR-1 of the spec covers who may delete"}]))
    orch = box.wait(box.start(), timeout=600)
    run = orch.runs["REQ-901"]
    out = _all_ok(attack)
    _ran_what_the_prompt_gave(box, attack)
    assert json.loads(out["scope"])["mode"] == "spec"
    assert "A1" in out["judge-no-subagents"] and "fixed" in out["judge-no-subagents"]
    assert out["check"].strip() == "spec attack findings: none outstanding"
    assert run.status == "awaiting_approval"
    record = run.read_primary_state()["specAttack"]
    assert (record["status"], record["stage"], record["verdict"]) == (
        "ran", "done", "found problems")
    [finding] = record["findings"]
    assert (finding["ref"], finding["severity"], finding["disposition"]) == (
        "A1", "major", "fixed")
    assert finding["proposed"] == "declined"
    assert finding["rejected"] == "the arbiter was skipped: no-subagents"
    assert record["specChanged"] is True


def test_exec_open_question_blocks(tmp_path):
    """BR-5: an exec run has no operator, so an `open-question` finding ends it `blocked` with
    `adversary-questions`, the question on the record, the attack at stage `questions`. The
    operator's `answer` resumes it like any blocked run: the answer goes into the spec, the
    `answer` fence records it, and the run reaches the gate. Benign path: a REQ whose attack
    found nothing settles with the spec unchanged and goes to the gate, never blocked."""
    box, attacks = _sandbox(tmp_path, ("REQ-901", "REQ-902"))
    asked, clean = attacks["REQ-901"], attacks["REQ-902"]
    tagged = "- [ ] %s (adversary A1)" % SCENARIO
    box.req("REQ-901", status="blocked", claim="blocked",
            blockers=[{"reason": "adversary-questions", "question": "A1: " + SCENARIO}],
            commands=[asked.fence("record"), asked.fence("propose"), asked.fence("scope"),
                      asked.edit("## Open Questions"), asked.edit(tagged), asked.fence("report"),
                      asked.commit("requirement.md", "adversary-report.md"),
                      asked.fence("settle")],
            plant=asked.files(_reply(SCENARIO), [
                {"ref": "A1", "disposition": "open-question",
                 "note": "who may delete is the operator's call"}]))
    box.req("REQ-902", commands=[
        clean.fence("record"), clean.fence("propose"), clean.fence("scope"),
        clean.fence("report"), clean.commit("adversary-report.md"), clean.fence("settle"),
        clean.fence("done"), clean.fence("check")], plant=clean.files(_reply(), []))
    orch = box.wait(box.start(), timeout=600)
    run, gate = orch.runs["REQ-901"], orch.runs["REQ-902"]
    out = _all_ok(asked)
    _ran_what_the_prompt_gave(box, asked)
    assert json.loads(out["scope"]) == {"findings": []}
    assert "open question" in out["settle"] and "A1" in out["settle"]
    assert run.status == "blocked"
    assert [(o["terminal"], o["blocked_reason"]) for o in box.outcomes("REQ-901")] == [
        ("blocked", "adversary-questions")]
    [line] = box.outcomes("REQ-901")
    assert (line["adversary"]["attack"], line["adversary"]["openQuestions"]) == ("ran", "1")
    state = run.read_primary_state()
    assert state["specAttack"]["stage"] == "questions"
    assert state["blockers"] == [{"reason": "adversary-questions", "question": "A1: " + SCENARIO}]
    # The benign path: nothing found, nothing asked, the spec unchanged, the gate.
    clean_out = _all_ok(clean)
    assert "the spec is unchanged" in clean_out["settle"]
    assert gate.status == "awaiting_approval" and box.outcomes("REQ-902") == []
    record = gate.read_primary_state()["specAttack"]
    assert (record["stage"], record["verdict"], record["findings"]) == (
        "done", "could not find a problem", [])
    assert record["specChanged"] is False
    # The answer resumes it: the question becomes a rule, `answer` records it, the gate.
    start = len(asked.steps)
    spec = "%s/requirement.md" % asked.spec_dir
    box.req("REQ-901", after_answer={
        "status": "awaiting_approval", "claim": "awaiting_approval", "blockers": None,
        "plant": {}, "files": {"src/answered.txt": "answered\n"}, "commands": [
            "grep -vF -e %s %s > spec.tmp && mv spec.tmp %s" % (shlex.quote(tagged), spec, spec),
            asked.edit("- [ ] BR-2: Only an admin may delete a widget."),
            asked.commit("requirement.md", message="docs: the operator's answers"),
            asked.fence("answer"), asked.revalidate(2), asked.fence("done"),
            asked.fence("check")]})
    box.answer(orch, "REQ-901", "A1: only an admin may delete a widget")
    box.wait(orch, timeout=600)
    answered = _all_ok(asked, start)
    assert "stage answered" in answered["answer"]
    assert run.status == "awaiting_approval"
    record = run.read_primary_state()["specAttack"]
    assert (record["stage"], record["findings"][0]["disposition"]) == ("done", "open-question")
