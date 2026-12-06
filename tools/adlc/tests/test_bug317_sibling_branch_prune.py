"""BUG-317: a lite REQ in a cross-repo project left an empty `feat/REQ-xxx` branch in every
sibling repo.

`/proceed` Step 0 created a worktree and a branch in every configured repo before any task
existed. The lite setup then removed each sibling's worktree with `git worktree remove` and
never deleted its branch, and Phase 8 deletes branches only in touched repos. Seen in
atelier-fashion's REQ-737: three siblings each kept `feat/REQ-737-...` with no commit of its
own. Phase 2's reconcile step had the same gap for a full-lane sibling no task touches.

The fix has two halves, and these tests pin both:

* Step 0 creates no sibling worktree or branch on a fresh lite run (the touched set is the
  primary alone), and Phase 2 creates a worktree for a repo that gains a task later, so an
  escalated lite REQ still gets one.
* Phase 2's prune fence, which the lite setup also uses for a sibling worktree that exists
  anyway, removes the worktree and then deletes the branch when it holds no commit that an
  origin branch lacks. The fence is run for real, under `sh` and under `zsh` when it is
  installed, against throwaway repos under ``tmp_path``; the only remote is a bare repo.
"""

import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
PHASE0 = "proceed/phase-0-setup.md"
PHASE2 = "proceed/phases-1-3-validation.md"
LITE = "proceed/phases-lite.md"
BRANCH = "feat/REQ-900-snake-case"
SHELLS = ["sh"] + (["zsh"] if shutil.which("zsh") else [])


def _read(rel):
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        return fh.read()


def _git(*args, cwd=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e.st",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e.st")
    return subprocess.run(["git"] + list(args), cwd=cwd, env=env, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True).stdout


def prune_fence():
    """The one shell fence of Phase 2: the untouched-sibling prune."""
    text = _read(PHASE2)
    phase2 = text[text.index("### Phase 2:"):text.index("### Phase 3:")]
    fences = re.findall(r"```(?:sh|bash)\n(.*?)```", phase2, re.S)
    assert len(fences) == 1, "Phase 2 holds exactly one shell fence, the prune (BUG-317)"
    return fences[0]


def _sibling(tmp_path):
    """A sibling clone of a bare origin, with a Step 0 worktree on BRANCH cut from
    origin/main, as `proceed/phase-0-setup.md` item 5 makes it."""
    origin = tmp_path / "infrastructure.git"
    _git("init", "-q", "--bare", "-b", "main", str(origin))
    repo = tmp_path / "infrastructure"
    _git("init", "-q", "-b", "main", str(repo))
    (repo / "README.md").write_text("seed\n")
    _git("-C", str(repo), "add", "-A")
    _git("-C", str(repo), "commit", "-q", "-m", "seed")
    _git("-C", str(repo), "remote", "add", "origin", str(origin))
    _git("-C", str(repo), "push", "-q", "origin", "main")
    _git("-C", str(repo), "fetch", "-q", "origin")
    worktree = repo / ".worktrees" / "REQ-900"
    _git("-C", str(repo), "worktree", "add", "-q", "-b", BRANCH, str(worktree), "origin/main")
    return repo, worktree


def run_prune(shell, repo, worktree):
    body = (prune_fence().replace("<repo-path>", str(repo))
            .replace("<worktree>", str(worktree)).replace("<branch>", BRANCH))
    assert "<" not in re.sub(r"<<|2>|>/dev/null|>&2", "", body), body
    return subprocess.run([shell, "-c", body], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True)


def _has_branch(repo):
    return _git("-C", str(repo), "branch", "--list", BRANCH).strip() != ""


# ------------------------------------------------------------------ the prune, run for real
@pytest.mark.parametrize("shell", SHELLS)
def test_an_empty_sibling_branch_is_deleted_with_its_worktree(tmp_path, shell):
    """The REQ-737 shape: the sibling branch is origin/main and nothing more. Before the fix
    the prune removed the worktree and left the branch."""
    repo, worktree = _sibling(tmp_path)
    res = run_prune(shell, repo, worktree)
    assert res.returncode == 0, res.stdout
    assert not worktree.exists()
    assert not _has_branch(repo), res.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_a_branch_whose_commits_origin_has_is_deleted(tmp_path, shell):
    """A full-lane sibling whose branch Step 0 pushed: deleting the local branch loses
    nothing, since origin keeps every commit."""
    repo, worktree = _sibling(tmp_path)
    (worktree / "note.txt").write_text("pushed\n")
    _git("-C", str(worktree), "add", "-A")
    _git("-C", str(worktree), "commit", "-q", "-m", "pushed work")
    _git("-C", str(worktree), "push", "-q", "origin", BRANCH)
    res = run_prune(shell, repo, worktree)
    assert res.returncode == 0, res.stdout
    assert not _has_branch(repo), res.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_a_branch_with_a_commit_origin_lacks_is_kept_and_named(tmp_path, shell):
    repo, worktree = _sibling(tmp_path)
    (worktree / "note.txt").write_text("local only\n")
    _git("-C", str(worktree), "add", "-A")
    _git("-C", str(worktree), "commit", "-q", "-m", "local work")
    res = run_prune(shell, repo, worktree)
    assert res.returncode == 0, res.stdout
    assert not worktree.exists()
    assert _has_branch(repo)
    assert "kept %s" % BRANCH in res.stdout, res.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_a_worktree_with_uncommitted_work_is_left_whole(tmp_path, shell):
    """`git worktree remove` refuses a dirty worktree; the branch delete is gated on it."""
    repo, worktree = _sibling(tmp_path)
    (worktree / "README.md").write_text("edited\n")
    res = run_prune(shell, repo, worktree)
    assert res.returncode != 0
    assert worktree.exists() and _has_branch(repo)


@pytest.mark.parametrize("shell", SHELLS)
def test_a_branch_already_gone_is_not_an_error(tmp_path, shell):
    repo, worktree = _sibling(tmp_path)
    _git("-C", str(repo), "worktree", "remove", str(worktree))
    _git("-C", str(repo), "branch", "-D", BRANCH)
    _git("-C", str(repo), "worktree", "add", "-q", "--detach", str(worktree), "origin/main")
    res = run_prune(shell, repo, worktree)
    assert res.returncode == 0, res.stdout
    assert not worktree.exists()


# ------------------------------------------------------------------- the skill text's contract
def test_step0_creates_no_sibling_worktree_on_a_fresh_lite_run():
    text = _read(PHASE0)
    item3 = text[text.index("3. **Determine touched repos**"):text.index("**Always fetch")]
    assert "BUG-317" in item3
    assert '`lane: "lite"`' in item3
    assert "the primary alone" in item3
    assert "`--full`" in item3
    assert "pipeline-state.json" in item3, "fresh vs resume comes from the progress record"
    assert "no worktree and no branch" in item3


def test_the_lite_setup_prunes_through_phase2s_fence():
    text = _read(LITE)
    item6 = text[text.index("6. **Lite setup: one repo.**"):text.index("### Phase 4 (lite)")]
    # The old instruction removed the worktree and said nothing of the branch.
    assert "remove its worktree with the absolute\n   path from state, and skip" not in item6
    item6 = " ".join(item6.split())
    assert "BUG-317" in item6
    assert "Step 0 item 3" in item6 and "creates none" in item6
    assert "Phase 2's prune fence" in item6


def test_phase2_reconcile_prunes_the_branch_and_creates_late_worktrees():
    text = _read(PHASE2)
    item3 = text[text.index("3. **Reconcile touched repos**"):text.index("4. **Backfill")]
    assert "BUG-317" in item3
    assert "deletes its branch" in item3
    assert "has no worktree in state" in item3
    assert "items 4, 4b and 5" in item3
