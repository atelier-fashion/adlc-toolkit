"""REQ-726 TASK-302: the exec prompt says what is true for the run it is built for.

Architecture ADR-8, BR-12, BR-22. Where a run's working copy has the commit roots (its
`exec.sandboxCommit` mode is `roots`), a `git commit` runs inside the sandbox whatever the line
holds, so BUG-291's advice to run `git add` and `git commit` each alone is not true there, and
one measured sentence takes its place: the commit can print Git's `packed-refs.lock` or
`AUTO_MERGE.lock` line and still exit 0, and it landed. Where the run fell back (`exits`), and on
Claude, which records no mode, every prompt is byte for byte what it was. The prompt follows the
mode the launch runs under, which the engine decides again before each launch: a branch ref
packed, a commit hook added or signing turned on after the pre-flight is found only then.

On Codex, whose sandbox runs a session's `git fetch` with no network, the engine fetches the
integration branch before each pipeline launch and relaunch, and the four sentences that asked
the session for a fetch say so instead, in either mode. Claude makes no such call, and every
Claude prompt is `main`'s.

No test here launches a real harness. The fake is scripted: it shows which bytes the engine
hands a session, never what a real model does with the new sentence.
"""

import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
CLOSE_BRANCH = "chore/REQ-901-close-out"
WT = "/abs/repo/.worktrees/REQ-901"
STATE = "/abs/repo/.adlc/specs/REQ-901-thing/pipeline-state.json"
#: The note's one sentence: what Git's non-fatal line means, the next action and its bound.
SENTENCE = ("Your `git add` and `git commit` run inside the harness's sandbox in this run, and a "
            "`git commit` there can print `error: Unable to create '…/packed-refs.lock': "
            "Operation not permitted`, or the same line for `'…/AUTO_MERGE.lock'`, and still "
            "exit 0: the commit landed, `git log -1` shows it, and that line is not a blocker, "
            "so go on.")
#: The pipeline notes' sentence for a chained fence call (LESSON-893), which BR-12 keeps.
CHAINED = ("Run each such call as a command of its own, never chained after another command: a "
           "chained call can run inside the harness's sandbox, where it cannot push, fetch or "
           "write `<state>`.")
#: The close-out head's runner sentence: the resumed session read CHAINED in its pipeline.
CLOSEOUT_RUNNER = "call runs only that way, as earlier in this session."
#: Where the measured line is recorded, and its words there (real, hand runs of 2026-12-02).
MANUAL = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes", "codex-exec-manual.md")
EVIDENCE = "EVIDENCE"


def _pipeline(adapter, mode=None, answer=None, **kw):
    if mode is not None:
        kw["commit_mode"] = mode
    return ep.pipeline_prompt(TOOLKIT, TOOLKIT, REQ, BRANCH, "/abs/repo", WT, answer=answer,
                              adapter=adapter, forge_repo="acme/widgets", state=STATE,
                              **kw).decode("utf-8")


def _closeout(adapter, mode=None, state_file=None, **kw):
    if mode is not None:
        kw["commit_mode"] = mode
    return ep.closeout_prompt(TOOLKIT, REQ, CLOSE_BRANCH, "/abs/repo/co", EVIDENCE, "",
                              adapter=adapter, state_file=state_file, **kw).decode("utf-8")


def _prompts(adapter, mode=None):
    """Every prompt shape the engine builds for one run, by name: the first launch, an
    `answer` relaunch, and the close-out with and without a carried state file."""
    return {"first": _pipeline(adapter, mode),
            "answer": _pipeline(adapter, mode, answer="go on"),
            "close-out": _closeout(adapter, mode),
            "close-out+state": _closeout(adapter, mode, state_file="/abs/repo/co/state.json")}


def _folded(text):
    return " ".join(text.split())


def test_the_prompt_says_what_is_true_for_the_run():
    """BR-12, AC-9: with the roots, neither Codex prompt holds BUG-291's line, and each holds
    the measured sentence once, right after the refused-line note, which it holds once too. The
    pipeline prompt holds the chained-fence sentence once; the close-out, a resume of the same
    session, holds its runner sentence that points back to it, as it always has. Each prompt
    passes its scan, the sentence passes both, and nothing else in the prompt moved: put
    BUG-291's line back and the bytes are the fallback's."""
    assert ep.SANDBOX_COMMIT_NOTE == SENTENCE + "\n"
    assert ep.scan(ep.SANDBOX_COMMIT_NOTE) == []
    assert ep.scan(ep.SANDBOX_COMMIT_NOTE, "close-out") == []
    for word in ("packed-refs.lock", "AUTO_MERGE.lock", "exit 0", "`git log -1`",
                 "not a blocker"):
        assert word in ep.SANDBOX_COMMIT_NOTE, word
    # The line it explains is the one the record holds (real), not a reading of Git's source.
    manual = _folded(eh.read_text(MANUAL))
    assert "`error: Unable to create '<common>/packed-refs.lock': Operation not permitted`" \
        in manual
    assert "AUTO_MERGE.lock" in manual
    # A solo `/proceed` never reads it: no skill file says it.
    for rel in fc.PIPELINE_FILES + (fc.CLOSEOUT_FILE,):
        assert "packed-refs.lock" not in eh.read_text(os.path.join(TOOLKIT, rel)), rel

    codex = ea.load("codex", TOOLKIT)
    roots = _prompts(codex, "roots")
    fallback = _prompts(codex, "exits")
    for name, text in roots.items():
        assert ep.SANDBOXED_GIT_NOTE not in text, name
        assert text.count(ep.SANDBOX_COMMIT_NOTE) == 1, name
        assert text.count(ep.REFUSED_LINE_NOTE) == 1, name
        assert ep.REFUSED_LINE_NOTE + ep.SANDBOX_COMMIT_NOTE in text, name
        kind = "close-out" if name.startswith("close-out") else "pipeline"
        assert ep.scan(text, kind) == [], name
        if kind == "pipeline":
            assert text.count(CHAINED) == 1, name
        else:
            assert text.count(CLOSEOUT_RUNNER) == 1, name
            assert text.index(ep.SANDBOX_COMMIT_NOTE) < text.index("--- RUN EVIDENCE ---")
        assert text.replace(ep.SANDBOX_COMMIT_NOTE, ep.SANDBOXED_GIT_NOTE) == fallback[name], \
            name
    assert ep.exec_notes("roots").endswith(ep.REFUSED_LINE_NOTE + ep.SANDBOX_COMMIT_NOTE)
    # A mode the builder cannot read stops the build: it cannot say what is true for that run.
    for bad in ("root", "", "ROOTS"):
        with pytest.raises(ep.PromptBuildError, match="unknown sandbox commit mode"):
            _pipeline(codex, bad)
        with pytest.raises(ep.PromptBuildError, match="unknown sandbox commit mode"):
            _closeout(codex, bad)


def _without_fetch_rewrites(monkeypatch, build):
    """``build()`` with ``exec_prompt.SANDBOX_PAIRS`` empty: the bytes `main`'s builder makes,
    since nothing else on its path changed."""
    monkeypatch.setattr(ep, "SANDBOX_PAIRS", {})
    try:
        return build()
    finally:
        monkeypatch.undo()


def _with_fetch_rewrites(text):
    """``text`` with every pipeline file's :data:`exec_prompt.SANDBOX_PAIRS` applied, each
    ``old`` once, as the build applies them."""
    for rel, pairs in ep.SANDBOX_PAIRS.items():
        if rel in fc.PIPELINE_FILES:
            text = ep.rewrite(text, rel, pairs)
    return text


def test_claude_and_fallback_prompts_are_unchanged(monkeypatch):
    """BR-22, AC-9: built both ways, the call `main`'s engine makes (no mode) and the call this
    engine makes for a run that fell back (`exits`) or records no mode (Claude), every prompt
    shape is the same bytes, on Claude, on Codex and on the merge over every exec adapter. Those
    bytes hold BUG-291's line once, after the refused-line note, as `main`'s did, and the exec
    notes are `main`'s constant itself. On Claude and on the merge they are `main`'s bytes. On
    Codex, whose sandbox runs a fetch with no network, they are `main`'s bytes except the four
    sentences that ask for a `git fetch`, each replaced by what the engine fetched (TASK-302,
    `exec_prompt.SANDBOX_PAIRS`), and the two steps dropped there because no route serves them
    and nothing reads them, Phase 4's overlap gate and Step 0's `prCreatedAt` (BUG-311); the
    close-out asks for none and is `main`'s. What
    `fence-run show` prints is unchanged unless the engine's sandbox variable is set. Claude's
    census golden is a fresh census, and Codex's too."""
    import fence_run as fr
    adapters = [None] + list(fc.exec_adapters(TOOLKIT))
    assert {a.name for a in adapters[1:]} >= {"claude", "codex"}
    assert ep.exec_notes() is ep._EXEC_NOTES and ep.exec_notes("exits") is ep._EXEC_NOTES
    assert ep._EXEC_NOTES.endswith(ep.REFUSED_LINE_NOTE + ep.SANDBOXED_GIT_NOTE)
    for adapter in adapters:
        name = getattr(adapter, "name", None)
        before = _prompts(adapter)
        for mode in (None, "exits"):
            got = _prompts(adapter, mode)
            for shape in before:
                assert got[shape] == before[shape], (name, mode, shape)
        mains = _without_fetch_rewrites(monkeypatch, lambda: _prompts(adapter))
        for shape, text in before.items():
            assert text.count(ep.SANDBOXED_GIT_NOTE) == 1, (name, shape)
            assert ep.REFUSED_LINE_NOTE + ep.SANDBOXED_GIT_NOTE in text, (name, shape)
            assert ep.SANDBOX_COMMIT_NOTE not in text, (name, shape)
            if ep.sandboxes(adapter) and not shape.startswith("close-out"):
                assert text == _with_fetch_rewrites(mains[shape]) != mains[shape], (name, shape)
                assert text.count(ep.ENGINE_FETCH_NOTE) == 3, (name, shape)
            else:
                assert text == mains[shape], (name, shape)
                assert ep.ENGINE_FETCH_NOTE not in text, (name, shape)
    assert [a.name for a in adapters[1:] if ep.sandboxes(a)] == ["codex"]
    records = fc.census(TOOLKIT)
    plain = fr.show_text("agents/pipeline-runner.md", TOOLKIT, records)
    assert ep.ENGINE_FETCH_NOTE not in plain and "you MUST first `git fetch origin`" in plain
    assert fr.show_text("agents/pipeline-runner.md", TOOLKIT, records, sandboxed=True) == \
        ep.sandbox_rewrite(plain, "agents/pipeline-runner.md")
    for adapter in adapters[1:]:
        with open(os.path.join(TOOLKIT, fc.golden_path(adapter.name)), encoding="utf-8") as fh:
            assert fh.read() == fc.dumps(fc.golden_doc(fc.census(TOOLKIT, adapter))), \
                adapter.name


# ---- the engine hands each launch the prompt for its own mode -------------------------------
def _built(orch, run, adapter, answer=None):
    """The pipeline prompt as `main`'s engine built it for ``run``: its own call, no mode."""
    return ep.pipeline_prompt(orch.toolkit, orch.primary, run.req, run.doc["branch"],
                              orch.primary, run.wc, answer=answer, adapter=adapter,
                              forge_repo=se._forge_repo(run.doc.get("origin")),
                              state=run.primary_state_path(),
                              integration_branches=run.doc.get("integrationBranches"))


def _closeout_built(orch, run, adapter, written):
    """The close-out prompt as `main`'s engine built it for ``run``, with the evidence and the
    state file the written one carries."""
    match = re.search(r"\n--- RUN EVIDENCE ---\n(.*)\n--- END RUN EVIDENCE ---\n\Z", written,
                      re.S)
    assert match, written[-400:]
    state = re.match(r"STATE FILE \(mandatory\): (.+)\n", written)
    return ep.closeout_prompt(orch.toolkit, run.req, "chore/%s-close-out" % run.req,
                              run.doc["closeOutWorkingCopy"], match.group(1), "",
                              adapter=adapter, state_file=state.group(1) if state else None)


def _to_the_close_out(box):
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    box.approve(orch)
    assert run.status == "merged", box.out.getvalue()
    return orch, run


@pytest.mark.parametrize("harness", ["claude", "codex-fallback"])
def test_a_claude_or_fallback_run_hands_its_session_mains_bytes(tmp_path, monkeypatch,
                                                                 harness):
    """BR-22 end to end on the fake: the prompt a Claude run, or a Codex run with no
    `exec.sandbox_write` (BR-3), writes for its launch and for its close-out is the bytes of
    `main`'s call for the same run, the Codex launch's with the fetch rewrites alone added.
    Claude records no mode; the fallback records `exits`."""
    box = eh.adapter_sandbox(tmp_path, "claude" if harness == "claude" else "codex")
    if harness != "claude":
        path = os.path.join(box.toolkit, "harness", "codex.yml")
        text = eh.read_text(path)
        start = text.index("  sandbox_write:\n")
        end = text.index("    probe: git-write-worktree/sandboxed-commit\n", start)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text[:start] + text[end + len("    probe: git-write-worktree/"
                                                   "sandboxed-commit\n"):])
    orch, run = _to_the_close_out(box)
    adapter = box.adapter()
    mode = se._commit_mode(run)
    assert mode == (None if harness == "claude" else "exits")
    written = eh.read_text(run.file("prompt.txt"))
    assert written == _built(orch, run, adapter).decode("utf-8")
    mains = _without_fetch_rewrites(
        monkeypatch, lambda: _built(orch, run, adapter).decode("utf-8"))
    assert written == (mains if harness == "claude" else _with_fetch_rewrites(mains))
    closing = eh.read_text(run.file("close-out-prompt.txt"))
    assert closing == _closeout_built(orch, run, adapter, closing).decode("utf-8")
    for text in (written, closing):
        assert text.count(ep.SANDBOXED_GIT_NOTE) == 1 and ep.SANDBOX_COMMIT_NOTE not in text


def test_a_run_with_the_roots_reads_the_measured_sentence(tmp_path):
    """AC-9 end to end on the fake: on the shipped Codex block a run whose working copies take
    the roots writes the measured sentence, and not BUG-291's line, into its launch prompt and
    into its close-out prompt, each decided for that launch's own working copy."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch, run = _to_the_close_out(box)
    commits = [r["detail"] for r in box.log(run) if r["kind"] == "sandbox_commit"]
    assert [(c["where"], c["mode"]) for c in commits] == [("launch", "roots"), ("resume", "roots")]
    for name in ("prompt.txt", "close-out-prompt.txt"):
        text = eh.read_text(run.file(name))
        assert text.count(ep.SANDBOX_COMMIT_NOTE) == 1, name
        assert ep.SANDBOXED_GIT_NOTE not in text, name
    assert eh.read_text(run.file("prompt.txt")) == \
        _built(orch, run, box.adapter()).decode("utf-8").replace(ep.SANDBOXED_GIT_NOTE,
                                                                 ep.SANDBOX_COMMIT_NOTE)


def _hook(box, present):
    """An executable `commit-msg` hook in the effective hooks path of the session's git, or
    none (REQ-726 OQ-9). It is set through `core.hooksPath` in the operator's user config, the
    way an operator sets one: a hook written into the repository's own `hooks/` between the
    pre-flight and the launch is a change to the common gitdir, which REQ-659 BR-23's checksum
    stops as a Rule B violation before the launch decides anything."""
    folder = box.tmp / "my-hooks"
    folder.mkdir(exist_ok=True)
    (folder / "commit-msg").write_text("#!/bin/sh\nexit 0\n")
    (folder / "commit-msg").chmod(0o755)
    gitconfig = box.home / ".gitconfig"
    plain = gitconfig.read_text().split("[core]\n")[0]
    gitconfig.write_text(plain + ("[core]\n\thooksPath = %s\n" % folder if present else ""))


@pytest.mark.parametrize("preflight,launch", [("roots", "exits"), ("exits", "roots")])
def test_the_prompt_follows_the_launch_not_the_preflight(tmp_path, preflight, launch):
    """The pre-flight reads the repository before its working copy exists, and the launch
    reads the working copy again (TASK-299). When a commit hook appears or goes between the
    two, the launch runs under the second decision, and so does its prompt: the engine writes
    it again for that mode. A relaunch whose decision moves the same way gets the same."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.blocked(after_answer=dict(status="awaiting_approval", claim="awaiting_approval",
                                  sid="session-two", blockers=None, text=None,
                                  files={"z.txt": "z\n"}))
    _hook(box, preflight == "exits")
    orch = box.orch()
    spawn = orch.spawn
    decided = []

    def between(run):
        decided.append(se._commit_mode(run))
        _hook(box, launch == "exits")
        return spawn(run)
    orch.spawn = between
    box.wait(box.start(orch=orch, shared=True))
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    assert decided == [preflight] and se._commit_mode(run) == launch
    note = {"roots": ep.SANDBOX_COMMIT_NOTE, "exits": ep.SANDBOXED_GIT_NOTE}
    first = eh.read_text(run.file("prompt.txt"))
    assert first.count(note[launch]) == 1 and note[preflight] not in first
    assert first == _built(orch, run, box.adapter()).decode("utf-8").replace(
        ep.SANDBOXED_GIT_NOTE, note[launch])
    # The relaunch's prompt is built before its surfaces: the decision moves back, and so
    # does the prompt.
    _hook(box, preflight == "exits")
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval", box.out.getvalue()
    assert se._commit_mode(run) == preflight
    again = eh.read_text(run.file("prompt.2.txt"))
    assert run.exec["promptPath"] == "prompt.2.txt"
    assert again.count(note[preflight]) == 1 and note[launch] not in again
    assert again == _built(orch, run, box.adapter(), "go on").decode("utf-8").replace(
        ep.SANDBOXED_GIT_NOTE, note[preflight])


# ---- TASK-302: the engine fetches the base in the session's place --------------------------
def _fetch_and_launch(box, run):
    """In order: each engine fetch of the integration branch (``("fetch", argv, cwd, rc)``) and
    each harness launch (``("launch",)``) in the run's box log."""
    out = []
    for rec in box.log(run):
        argv = rec["argv"]
        if rec["kind"] == "git" and "fetch" in argv and \
                any(a.startswith("+refs/heads/") for a in argv):
            out.append(("fetch", argv[argv.index("fetch"):], rec["cwd"], rec["rc"]))
        elif rec["kind"] == "exec_launch":
            out.append(("launch",))
    return out


def _blocked_then_gate(box):
    box.blocked(dump_env=True, after_answer=dict(
        status="awaiting_approval", claim="awaiting_approval", sid="session-two",
        blockers=None, text=None, files={"z.txt": "z\n"}))
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval", box.out.getvalue()
    return orch, run


@pytest.mark.parametrize("harness", ["codex", "claude"])
def test_the_engine_fetches_the_base_before_each_codex_launch(tmp_path, harness):
    """TASK-302, BR-10: on Codex, whose sandbox runs a session's `git fetch` with no network,
    the engine fetches `+refs/heads/<integrationBranch>:refs/remotes/origin/<integrationBranch>`
    from the primary path, through its own toolbox, before launch 1 and before the relaunch,
    and the child's environment carries the sandbox variable `fence-run show` reads. A Claude
    run makes no such call and carries no such variable: its box log is as before."""
    box = eh.adapter_sandbox(tmp_path, harness)
    _orch, run = _blocked_then_gate(box)
    seen = _fetch_and_launch(box, run)
    env = json.loads(eh.read_text(box.home / ("env-%s.json" % REQ)))
    if harness == "claude":
        assert seen == [("launch",), ("launch",)]
        assert ep.SANDBOX_ENV not in env
        return
    fetch = ("fetch", ["fetch", "origin", "+refs/heads/main:refs/remotes/origin/main"],
             run.primary_path, 0)
    assert seen == [fetch, ("launch",), fetch, ("launch",)]
    assert env[ep.SANDBOX_ENV] == "sandbox"
    assert not [r for r in box.log(run) if r["kind"] == "integration_fetch_failed"]


def test_a_failed_engine_fetch_is_logged_and_the_launch_goes_on(tmp_path, monkeypatch):
    """A fetch that fails is logged `integration_fetch_failed`, with git's words, and blocks
    nothing: the run launches on the ref as it stands and reaches the gate, as a stale ref did
    before."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    real = se.Toolbox.git

    def git(self, repo, args, *a, **kw):
        if args[:1] == ["fetch"] and any(x.startswith("+refs/heads/") for x in args):
            return subprocess.CompletedProcess(args, 128, "", "fatal: unable to access it\n")
        return real(self, repo, args, *a, **kw)
    monkeypatch.setattr(se.Toolbox, "git", git)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    [failed] = [r for r in box.log(run) if r["kind"] == "integration_fetch_failed"]
    assert (failed["argv"], failed["cwd"], failed["rc"]) == (["main"], run.primary_path, 128)
    assert failed["detail"]["stderr"] == "fatal: unable to access it"


# ---- REQ-726 Phase 5 (C2): the engine's fetch, per repo and as the prompt says it -----------
def _fail_fetch(monkeypatch, until=None):
    """Every engine fetch of an integration branch fails, as one with no network does; with
    ``until``, only while ``until()`` is true."""
    real = se.Toolbox.git

    def git(self, repo, args, *a, **kw):
        if args[:1] == ["fetch"] and any(x.startswith("+refs/heads/") for x in args) \
                and (until is None or until()):
            return subprocess.CompletedProcess(args, 128, "", "fatal: unable to access it\n")
        return real(self, repo, args, *a, **kw)
    monkeypatch.setattr(se.Toolbox, "git", git)


def test_a_failed_fetch_is_what_the_prompt_says(tmp_path, monkeypatch):
    """C2.2, LESSON-920: the fetch runs before the launch's prompt is final. When it fails the
    prompt the session reads says so in each place the fetch note stands, that the ref may be
    stale and that `git fetch` is still not the session's to run, and never that the
    orchestrator fetched; when the relaunch's fetch succeeds, its prompt says the orchestrator
    fetched (both outcomes, through `_prompt_follows_launch`). Both pass the prompt scans."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    failing = [True]
    _fail_fetch(monkeypatch, until=lambda: failing[0])
    box.blocked(after_answer=dict(status="awaiting_approval", claim="awaiting_approval",
                                  sid="session-two", blockers=None, text=None,
                                  files={"z.txt": "z\n"}))
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    assert run.doc["integrationFetch"] == "failed"
    first = eh.read_text(run.file("prompt.txt"))
    assert first.count(ep.ENGINE_FETCH_FAILED_NOTE) == 3, first.count(ep.ENGINE_FETCH_FAILED_NOTE)
    assert ep.ENGINE_FETCH_NOTE not in first
    assert ep.scan(first, "pipeline") == []
    failing[0] = False
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval", box.out.getvalue()
    assert run.doc["integrationFetch"] == "ok"
    again = eh.read_text(run.file("prompt.2.txt"))
    assert again.count(ep.ENGINE_FETCH_NOTE) == 3 and ep.ENGINE_FETCH_FAILED_NOTE not in again
    assert "may be stale" in ep.ENGINE_FETCH_FAILED_NOTE and \
        "do not run `git fetch`" in ep.ENGINE_FETCH_FAILED_NOTE


def test_a_fetch_that_works_is_what_the_prompt_says(tmp_path):
    """C2.2, the benign path: the fetch succeeds, the record says `ok`, and the prompt says
    the orchestrator fetched, as before this change."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    assert run.doc["integrationFetch"] == "ok"
    prompt = eh.read_text(run.file("prompt.txt"))
    assert prompt.count(ep.ENGINE_FETCH_NOTE) == 3 and ep.ENGINE_FETCH_FAILED_NOTE not in prompt


def test_every_repo_fetches_its_own_integration_branch(tmp_path, monkeypatch):
    """C2.1: the engine fetches in each repo of the run, from that repo's own path, that repo's
    own integration branch (`integrationBranches[<id>]`), not the primary's alone. A repo with
    no entry there takes the run's `integrationBranch`. (A multi-repo run cannot launch on
    Codex, which has no `add_dir_flag`, so the run record gains a sibling here.)"""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    sibling, third = tmp_path / "sibling", tmp_path / "third"
    for repo, branch in ((sibling, "develop"), (third, "main")):
        origin = str(repo) + ".git"
        subprocess.check_call(["git", "init", "-q", "--bare", "-b", branch, origin])
        subprocess.check_call(["git", "init", "-q", "-b", branch, str(repo)])
        subprocess.check_call(["git", "-C", str(repo), "-c", "user.name=a", "-c",
                               "user.email=a@example.invalid", "commit", "-q", "--allow-empty",
                               "-m", "s"])
        subprocess.check_call(["git", "-C", str(repo), "remote", "add", "origin", origin])
        subprocess.check_call(["git", "-C", str(repo), "push", "-q", "origin", branch],
                              stderr=subprocess.DEVNULL)
    run.doc["repos"]["sibling"] = {"path": str(sibling), "primary": False,
                                   "workingCopy": str(sibling / ".worktrees" / REQ)}
    run.doc["repos"]["third"] = {"path": str(third), "primary": False,
                                 "workingCopy": str(third / ".worktrees" / REQ)}
    run.doc["integrationBranches"]["sibling"] = "develop"
    calls = []
    real = se.Toolbox.git

    def git(self, repo, args, *a, **kw):
        if args[:1] == ["fetch"]:
            calls.append((repo, args[2]))
        return real(self, repo, args, *a, **kw)
    monkeypatch.setattr(se.Toolbox, "git", git)
    orch._fetch_for_launch(run)
    assert calls == [(run.primary_path, "+refs/heads/main:refs/remotes/origin/main"),
                     (str(sibling), "+refs/heads/develop:refs/remotes/origin/develop"),
                     (str(third), "+refs/heads/main:refs/remotes/origin/main")], calls
    assert run.doc["integrationFetch"] == "ok"
    for repo, branch in ((sibling, "develop"), (third, "main")):
        assert subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q",
                               "refs/remotes/origin/%s" % branch]).returncode == 0


@pytest.mark.parametrize("where", ["fetch", "commit pre-flight"])
def test_a_toolbox_violation_in_a_launchs_git_is_a_refusal(tmp_path, monkeypatch, where):
    """C2.3: `Toolbox.git` raises `RuleBViolation` when a check before a git call fails. In the
    engine's fetch and in the commit pre-flight's git reads it escaped the supervisor; now it
    is recorded as the violation it is and the run ends `failed` before any harness starts,
    as the launch record's own git reads already did, and the supervisor goes on."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.orch()
    batch = orch.preflight([REQ], harness="codex", shared=True)
    real = se.Toolbox.git

    def git(self, repo, args, *a, **kw):
        if where == "fetch":
            hit = args[:1] == ["fetch"] and any(x.startswith("+refs/heads/") for x in args)
        else:
            # The launch's own read, from the working copy: the pre-flight's, from the
            # repository before the working copy exists, is not this one.
            hit = args[:3] == ["rev-parse", "--path-format=absolute", "--git-dir"] and \
                str(kw.get("cwd") or "").endswith(os.path.join(".worktrees", REQ))
        if hit:
            raise se.es.RuleBViolation("common gitdir checksum mismatch in %s: hooks/x" % repo)
        return real(self, repo, args, *a, **kw)
    monkeypatch.setattr(se.Toolbox, "git", git)
    orch.launch_batch([REQ], batch)
    box.wait(orch)
    run = orch.runs[REQ]
    assert run.status == "failed", run.status
    assert any("common gitdir checksum mismatch" in v for v in se.violations_of(run))
    assert not [r for r in box.log(run) if r["kind"] == "exec_launch"]
    assert "%s refused before launch: %s" % (REQ, se.PROTOCOL) in box.out.getvalue()
