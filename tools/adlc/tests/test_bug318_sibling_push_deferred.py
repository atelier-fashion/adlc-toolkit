"""BUG-318: a full-lane cross-repo REQ left a pushed `feat/REQ-xxx` branch on the origin of
every sibling no task touched.

`/proceed` Step 0 item 3 assumes every configured repo is touched on a fresh run (no task
exists yet), and item 8a pushed the feature branch of each touched repo and opened a draft PR
for it. Phase 2's reconcile step then pruned a sibling no task named: its worktree and, since
BUG-317, its local branch. Nothing deleted the branch item 8a had pushed, and Phase 8 deletes
branches only in touched repos, so it stayed on the sibling's origin, with a draft PR where the
forge accepted one. `/sprint --exec` sessions run item 8a as written and `sprint_exec.cleanup`
deletes only local branches, so exec runs left the same stray branch.

The fix defers a sibling's push and draft PR to Phase 2, which opens them once a task names the
sibling, so an untouched sibling never reaches origin. These tests pin the skill text and the
exec view of it, and run the deferral against throwaway repos under ``tmp_path``.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_prompt as ep  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
PHASE0 = "proceed/phase-0-setup.md"
PHASE2 = "proceed/phases-1-3-validation.md"
BRANCH = "feat/REQ-900-two-repos"


def _read(rel):
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        return fh.read()


def _flat(text):
    return " ".join(text.split())


def _item8a(text):
    return text[text.index("8a. **Open a draft PR early"):text.index("9. When the pipeline")]


def _item3(text):
    return text[text.index("3. **Determine touched repos**"):text.index("4. **Determine the")]


def _reconcile(text):
    return text[text.index("3. **Reconcile touched repos**"):text.index("4. **Backfill")]


# ------------------------------------------------------------------- the skill text's contract
def test_item8a_pushes_no_sibling_step0_only_assumed_touched():
    """Before the fix item 8a pushed 'for each touched repo', the assumed siblings included."""
    item8a = _flat(_item8a(_read(PHASE0)))
    assert "BUG-318" in item8a
    assert "for each touched repo push the feature branch" not in item8a
    assert "only assumed touched" in item8a
    assert "Phase 2's reconcile step" in item8a


def test_item3_says_an_assumed_sibling_waits_for_phase2():
    item3 = _flat(_item3(_read(PHASE0)))
    assert "BUG-318" in item3
    assert "item 8a pushes nothing and opens no draft PR for it" in item3


def test_phase2_pushes_a_confirmed_sibling_and_publishes_its_footprint():
    """The deferred push and draft PR land in Phase 2, and the footprint `/architect` Step 5
    skipped for want of a PR is published once the PR exists."""
    item3 = _flat(_reconcile(_read(PHASE2)))
    assert "BUG-318" in item3
    assert "`repos[<id>].prNumber`" in item3
    assert "item 8a's two fences" in item3
    assert "`/architect` Step 5" in item3
    assert "LESSON-390" in item3, "a zero-commit branch defers its PR to Phase 6's fallback"


def test_phase2_names_a_sibling_branch_pushed_before_the_fix():
    """A run whose Step 0 predates the fix may still have pushed a sibling: the prune says so
    rather than leaving it unseen."""
    item3 = _flat(_reconcile(_read(PHASE2)))
    prune = item3[item3.index("For each configured repo with no tasks"):]
    assert "on `origin`" in prune and "end-of-phase log" in prune


def test_phase6_falls_back_to_creating_a_pr_left_unopened():
    """The deferral relies on Phase 6 creating a PR for a touched repo with no prNumber."""
    ship = _flat(_read("proceed/phases-6-8-ship.md"))
    assert "if `prNumber` is absent" in ship and "adlc_forge_pr_create --base" in ship


# ------------------------------------------------------------------------- /sprint --exec
def test_the_exec_view_carries_the_deferral():
    """Exec sessions run item 8a and Phase 2 item 3 from these views, so they defer too; the
    exec rewrites of both files still apply (each anchor matched once)."""
    phase0 = _flat(ep.companion_view(TOOLKIT, PHASE0))
    assert "only assumed touched" in phase0
    phase2 = _flat(ep.companion_view(TOOLKIT, PHASE2))
    assert "item 8a's two fences" in phase2
    assert "the orchestrator removes it and its branch at cleanup" in phase2


# --------------------------------------------------------------- the deferral, run for real
def _git(*args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e.st",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e.st")
    return subprocess.run(["git"] + list(args), env=env, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True).stdout


def _repo(tmp_path, name):
    origin = tmp_path / (name + ".git")
    _git("init", "-q", "--bare", "-b", "main", str(origin))
    repo = tmp_path / name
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


def _push_fence():
    fences = re.findall(r"```(?:sh|bash)\n(.*?)```", _item8a(_read(PHASE0)), re.S)
    push = [f for f in fences if "push -u origin" in f]
    assert len(push) == 1
    return push[0]


def _prune_fence():
    fences = re.findall(r"```(?:sh|bash)\n(.*?)```", _reconcile(_read(PHASE2)), re.S)
    assert len(fences) == 1
    return fences[0]


def _sh(body):
    res = subprocess.run(["sh", "-c", body], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         universal_newlines=True)
    assert res.returncode == 0, res.stdout
    return res.stdout


def _on_origin(repo):
    return _git("-C", str(repo), "ls-remote", "--heads", "origin", BRANCH).strip() != ""


def test_an_untouched_sibling_never_reaches_origin(tmp_path):
    """Step 0 pushes the primary alone; Phase 2 finds no task in the sibling and prunes it.
    Nothing of the REQ is left on the sibling's origin, where before the fix item 8a's push
    left the branch."""
    primary, primary_wt = _repo(tmp_path, "app")
    sibling, sibling_wt = _repo(tmp_path, "infrastructure")
    # Step 0 item 8a: the primary only; the sibling is only assumed touched.
    _sh(_push_fence().replace("<worktree>", str(primary_wt)).replace("<branch-name>", BRANCH))
    assert _on_origin(primary)
    # Phase 2 item 3: no task names the sibling, so it is pruned.
    _sh(_prune_fence().replace("<repo-path>", str(sibling)).replace("<worktree>", str(sibling_wt))
        .replace("<branch>", BRANCH))
    assert not _on_origin(sibling)
    assert _git("-C", str(sibling), "branch", "--list", BRANCH).strip() == ""


def test_a_sibling_phase2_confirms_is_pushed_then(tmp_path):
    """A task names the sibling: Phase 2 runs item 8a's push fence for it."""
    sibling, sibling_wt = _repo(tmp_path, "infrastructure")
    assert not _on_origin(sibling)
    _sh(_push_fence().replace("<worktree>", str(sibling_wt)).replace("<branch-name>", BRANCH))
    assert _on_origin(sibling)
