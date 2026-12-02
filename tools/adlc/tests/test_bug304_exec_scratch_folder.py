"""BUG-304: on Claude an exec session cannot delete a scratch file, and a lite run escalates.

The exec prompt said to remove each scratch file "with a plain `rm <path>` on a line of its
own". Claude's exec tier holds no `rm` allow, and `rm -f`, `-r`, `-fr` and `-rf` are denies. In
the first real Claude run (`claude-exec-manual.md`, "One `/sprint --exec` run on Claude", fact
2) the session could not remove the PR body it had passed with `--arg-file`, the lite lane
check's clean-tree guard answered `check-error: the worktree has uncommitted changes`, and the
unattended rule sent the REQ to the full lane.

The engine now makes `.adlc-scratch/` in every working copy before each launch, relaunch and
close-out, with a `.gitignore` that ignores everything in it, itself included. The prompt sends
every scratch file there and asks for no delete; cleanup's `git worktree remove --force` takes
the folder. No allow is added and the deny tier is unchanged.

No test here launches a real harness: the fake writes where the prompt says, which shows the
engine's side, not that a real model follows the sentence.
"""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import fence_census as fc  # noqa: E402
import lane_check  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
REQ = "REQ-901"
BODY = os.path.join(esf.SCRATCH_DIR, "pr-body.md")


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd)] + list(args), check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True).stdout


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
         "--allow-empty", "-m", "base")
    return repo


def test_bug304_the_prompt_names_the_folder_and_asks_for_no_delete():
    """Every exec adapter's pipeline and close-out prompt sends scratch files to the folder
    the engine makes, and no longer tells the session to `rm` one."""
    assert "`%s/`" % esf.SCRATCH_DIR in ep.REFUSED_LINE_NOTE
    assert "do not delete a scratch file" in ep.REFUSED_LINE_NOTE
    assert "rm <path>" not in ep.REFUSED_LINE_NOTE
    assert "`%s/` folder, and never commit it." % esf.SCRATCH_DIR in ep._EXEC_NOTES
    assert "delete it afterwards" not in ep._EXEC_NOTES
    adapters = [None] + list(fc.exec_adapters(TOOLKIT))
    assert {a.name for a in adapters[1:]} >= {"claude", "codex"}
    for adapter in adapters:
        name = getattr(adapter, "name", None)
        prompt = ep.pipeline_prompt(
            TOOLKIT, TOOLKIT, REQ, "feat/REQ-901-thing", "/abs/repo",
            "/abs/repo/.worktrees/REQ-901", adapter=adapter).decode("utf-8")
        close = ep.closeout_prompt(TOOLKIT, REQ, "chore/REQ-901-close-out", "/abs/repo/co",
                                   "EVIDENCE", "", adapter=adapter).decode("utf-8")
        for text in (prompt, close):
            assert "plain `rm <path>`" not in text, name
            assert "`%s/`" % esf.SCRATCH_DIR in text, name


def test_bug304_claudes_tier_still_admits_no_rm():
    """The fix adds no allow: Claude's exec tier has no `rm` rule to admit, and the `rm`
    denies stand."""
    claude = ea.load("claude", TOOLKIT)
    assert ["rm", "-r"] in claude.block["engine_deny"]
    assert ["rm", "-fr"] in claude.block["engine_deny"]
    for rule in claude.block.get("allow_extra_exact") or []:
        assert rule[0] != "rm", rule


def test_bug304_a_scratch_file_in_the_folder_passes_the_lane_checks_guard(tmp_path):
    """The guard that sent the first Claude run to the full lane: a body file left at the
    working copy's root is `uncommitted changes`; the same file in the scratch folder is
    not, and git lists nothing there, the ignore file included."""
    repo = _repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD").strip()
    (repo / ".req900-pr-body.md").write_text("body\n", encoding="utf-8")
    with pytest.raises(lane_check.LaneCheckError, match="uncommitted changes"):
        lane_check.resolve_base(str(repo), "HEAD")
    (repo / ".req900-pr-body.md").unlink()
    esf.make_scratch(str(repo))
    (repo / BODY).write_text("body\n", encoding="utf-8")
    assert lane_check.resolve_base(str(repo), "HEAD") == head
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""
    assert _git(repo, "ls-files", "--cached", "--others", "--exclude-standard") == ""
    with open(str(repo / esf.SCRATCH_DIR / ".gitignore"), encoding="utf-8") as fh:
        assert fh.read() == esf.SCRATCH_IGNORE


def test_bug304_make_scratch_rewrites_an_edited_ignore_file_and_follows_no_link(tmp_path):
    """The ignore file is written whole each time, so a session's edit to it does not last
    past the next launch; a symlink or a file in the folder's place refuses."""
    root = tmp_path / "wc"
    root.mkdir()
    esf.make_scratch(str(root))
    ignore = root / esf.SCRATCH_DIR / ".gitignore"
    ignore.write_text("!*\n", encoding="utf-8")
    esf.make_scratch(str(root))
    assert ignore.read_text(encoding="utf-8") == esf.SCRATCH_IGNORE
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.mkdir()
    os.symlink(str(outside), str(linked / esf.SCRATCH_DIR))
    with pytest.raises(esf.SurfaceRefused, match="symlink"):
        esf.make_scratch(str(linked))
    assert os.listdir(str(outside)) == []
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / esf.SCRATCH_DIR).write_text("x\n", encoding="utf-8")
    with pytest.raises(esf.SurfaceRefused, match="not a directory"):
        esf.make_scratch(str(plain))


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug304_a_session_writing_scratch_files_commits_none_of_them(tmp_path, harness):
    """The engine makes the folder before the launch and before the close-out. A session that
    writes its PR body there and runs `git add -A`, as the fake does, commits only its change:
    neither the feature branch nor the chore branch carries the folder, and the run merges."""
    box = eh.adapter_sandbox(tmp_path, harness)
    lesson = os.path.join(".adlc", "knowledge", "lessons", "LESSON-9001-thing.md")
    box.req(files={"src/%s.txt" % REQ: REQ + "\n", BODY: "pr body\n"},
            closeout={"files": {lesson: eh.LESSON, BODY: "chore body\n"}})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", run.doc.get("notes")
    branch = run.doc["branch"]
    tree = _git(box.bare, "ls-tree", "-r", "--name-only", branch)
    assert "src/%s.txt" % REQ in tree.split("\n")
    assert esf.SCRATCH_DIR not in tree
    box.approve(orch)
    assert run.status == "merged"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    main = _git(box.bare, "ls-tree", "-r", "--name-only", "main")
    assert "src/%s.txt" % REQ in main.split("\n")
    assert esf.SCRATCH_DIR not in main


def test_bug304_a_tracked_path_in_the_folder_refuses_the_launch(tmp_path):
    """A project that tracks a file under the folder would see a session's write there as a
    change, so the launch is refused before the harness starts."""
    box = eh.adapter_sandbox(tmp_path, "claude")
    eh.commit_on_main(box, {os.path.join(esf.SCRATCH_DIR, "keep.txt"): "kept\n"})
    box.req()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "failed" and not box.launches(REQ)
    notes = json.dumps(run.read_primary_state()["notes"])
    assert "scratch folder %s" % esf.SCRATCH_DIR in notes, notes
    assert "is not hidden from git" in notes and "keep.txt" in notes, notes
