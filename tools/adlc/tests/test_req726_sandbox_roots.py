"""REQ-726 BR-1, BR-5, architecture ADR-1: ``sandbox_roots.sandbox_commit_roots``, the
thirteen writable roots a commit of a linked working copy needs, and what it refuses; and the
fake harness's ``sandboxed-git`` model of Codex's sandbox against the five hand-run launches
of 2026-12-02 (ADR-2, LESSON-891)."""

import importlib.util
import os
import subprocess

import pytest

import sandbox_roots as sr

HERE = os.path.dirname(os.path.abspath(__file__))

COMMON = "/state/proj/.git"
ADMIN = COMMON + "/worktrees/wt"
BRANCH = "feat/REQ-900-sandbox-commit"

#: ADR-1's list, spelled out here rather than read from the module.
ADR_1 = [
    ADMIN + "/index", ADMIN + "/index.lock", ADMIN + "/HEAD", ADMIN + "/HEAD.lock",
    ADMIN + "/logs", ADMIN + "/COMMIT_EDITMSG", ADMIN + "/ORIG_HEAD", ADMIN + "/AUTO_MERGE",
    ADMIN + "/AUTO_MERGE.lock",
    COMMON + "/objects", COMMON + "/refs/heads/" + BRANCH,
    COMMON + "/refs/heads/" + BRANCH + ".lock", COMMON + "/logs/refs/heads/" + BRANCH,
]

#: BR-5: what a root must never name or lie under, for this working copy.
NEVER = [COMMON + "/config", ADMIN + "/config.worktree", COMMON + "/hooks", COMMON + "/info",
         ADMIN + "/commondir", ADMIN + "/gitdir", COMMON + "/packed-refs",
         COMMON + "/worktrees/wt2", COMMON + "/refs/heads/main", COMMON + "/logs/HEAD"]


def test_roots_name_only_what_a_commit_writes():
    """Exactly ADR-1's thirteen paths, in its order, for a branch with slashes; none of them
    is, holds or lies under a path BR-5 keeps closed."""
    roots = sr.sandbox_commit_roots(ADMIN, COMMON, BRANCH)
    assert roots == ADR_1
    assert len(roots) == 13 == len(set(roots))
    for root in roots:
        for never in NEVER:
            assert root != never and not root.startswith(never + "/"), (root, never)
            assert not never.startswith(root + "/"), (root, never)
        assert root.startswith(ADMIN + "/") or root.startswith(COMMON + "/")


def test_templates_use_only_the_three_placeholders():
    for template in sr.COMMIT_ROOT_TEMPLATES:
        assert template.startswith(("{admin}/", "{common}/")), template
        rest = template.replace("{admin}", "").replace("{common}", "").replace("{branch}", "")
        assert "{" not in rest and "}" not in rest and ".." not in rest, template


@pytest.mark.parametrize("branch", [
    "../config", "feat/../../hooks", "a..b", "", "/feat", "feat/", "feat//x", ".hidden",
    "feat/.x", "feat.lock", "feat/x.lock", "feat.", "a b", "a~1", "a:b", "a\nb", 'a"b',
    "a\\b", "a@{1}", "refs/heads/main",
])
def test_a_branch_git_would_refuse_is_refused(branch):
    with pytest.raises(sr.RootsError) as exc:
        sr.sandbox_commit_roots(ADMIN, COMMON, branch)
    assert "branch" in str(exc.value)


@pytest.mark.parametrize("admin,common,field", [
    (COMMON + "/worktrees/../worktrees/wt", COMMON, "admin"),
    (COMMON + "/worktrees/wt/..", COMMON, "admin"),
    (ADMIN, "/state/proj/../proj/.git", "common"),
    ("state/proj/.git/worktrees/wt", COMMON, "admin"),
    (ADMIN, "state/proj/.git", "common"),
    (ADMIN + "/", COMMON, "admin"),
    (COMMON + "//worktrees/wt", COMMON, "admin"),
    (ADMIN + '"', COMMON, "admin"),
    (ADMIN + "\n", COMMON, "admin"),
    ("", COMMON, "admin"),
    (ADMIN, "/", "common"),
    (COMMON, COMMON, "admin"),                          # the main checkout's own git dir
    (COMMON + "/worktrees/wt/inner", COMMON, "admin"),
    ("/elsewhere/.git/worktrees/wt", COMMON, "admin"),
])
def test_an_admin_or_common_path_out_of_shape_is_refused(admin, common, field):
    with pytest.raises(sr.RootsError) as exc:
        sr.sandbox_commit_roots(admin, common, BRANCH)
    assert str(exc.value).startswith(field), str(exc.value)


def test_a_refusal_is_a_value_error():
    """The probe and the engine catch ValueError; a refusal is one and names the field."""
    assert issubclass(sr.RootsError, ValueError)


def _git(*args, cwd=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True,
                          check=True).stdout.strip()


def _worktree(tmp_path):
    """A repository with one commit and a linked worktree on ``BRANCH``; its real
    (wt, admin, common)."""
    repo, wt = str(tmp_path / "repo"), str(tmp_path / "wt")
    _git("init", "-q", "-b", "main", repo)
    for key, value in (("user.name", "t"), ("user.email", "t@localhost"),
                       ("commit.gpgsign", "false"),
                       ("core.hooksPath", str(tmp_path / "no-hooks"))):
        _git("-C", repo, "config", key, value)
    _git("-C", repo, "commit", "-q", "--allow-empty", "-m", "init")
    _git("-C", repo, "worktree", "add", "-q", "-b", BRANCH, wt, "main")
    admin = os.path.realpath(_git("-C", wt, "rev-parse", "--absolute-git-dir"))
    common = os.path.realpath(os.path.join(wt, _git("-C", wt, "rev-parse", "--git-common-dir")))
    return wt, admin, common


def test_roots_match_a_real_linked_worktree(tmp_path):
    """Resolved the way the probe resolves them, for a linked worktree on a branch with
    slashes: the branch ref and its reflog are the loose files the roots name, and every
    root's parent directory exists."""
    wt, admin, common = _worktree(tmp_path)
    roots = sr.sandbox_commit_roots(admin, common, BRANCH)
    assert os.path.isfile(os.path.join(common, "refs", "heads", *BRANCH.split("/")))
    assert os.path.join(common, "refs", "heads", *BRANCH.split("/")) in roots
    assert os.path.isfile(os.path.join(common, "logs", "refs", "heads", *BRANCH.split("/")))
    assert os.path.isfile(os.path.join(admin, "HEAD")) and os.path.isfile(
        os.path.join(admin, "index"))
    for root in roots:
        assert os.path.isdir(os.path.dirname(root)), root


def _fake_impl():
    path = os.path.join(HERE, "fake_harness", "fake_harness_impl.py")
    spec = importlib.util.spec_from_file_location("fake_harness_impl_req726", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("arrangement,landed,line", [
    # The control: no roots. The commit failed at index.lock.
    ("none", False, "fatal: Unable to create '{admin}/index.lock'"),
    # A: directory roots over the admin dir, objects, refs/heads and logs. It landed.
    ("A", True, "error: Unable to create '{common}/packed-refs.lock'"),
    # B: the whole common dir. Codex kept worktrees/wt closed inside it; it failed.
    ("B", False, "fatal: Unable to create '{admin}/index.lock'"),
    # C: ADR-1's file roots less HEAD and HEAD.lock. It failed at HEAD.lock.
    ("C", False, "fatal: Unable to create '{admin}/HEAD.lock'"),
    # C3: ADR-1's thirteen. It landed, exit 0, with one packed-refs.lock line.
    ("C3", True, "error: Unable to create '{common}/packed-refs.lock'"),
])
def test_the_fake_sandbox_is_no_kinder_than_the_five_launches(tmp_path, arrangement, landed,
                                                              line):
    """LESSON-891: ``sandboxed-git`` passes and fails where Codex 0.166.0 did on
    2026-12-02, on the same chained `printf … && git add … && git commit …` line."""
    impl = _fake_impl()
    wt, admin, common = _worktree(tmp_path)
    c3 = sr.sandbox_commit_roots(admin, common, BRANCH)
    roots = {"none": [],
             "A": [admin + "/", common + "/objects/", common + "/refs/heads/",
                   common + "/logs/"],
             "B": [common],
             "C": [r for r in c3 if r not in (admin + "/HEAD", admin + "/HEAD.lock")],
             "C3": c3}[arrangement]
    cfg = impl.Config()
    cfg.writable_roots = roots
    before = _git("-C", wt, "rev-parse", "HEAD")
    out, blocked = impl.sandboxed_git_line(
        "printf x > c.txt && git add c.txt && git commit -q -m c", wt, cfg)
    after = _git("-C", wt, "rev-parse", "HEAD")
    assert (after != before) is landed and blocked is (not landed), out
    assert line.format(admin=admin, common=common) + ": Operation not permitted" in out, out
    assert os.path.isfile(os.path.join(wt, "c.txt"))         # the printf ran either way
    if landed:
        assert out.count("Unable to create") == 1 and "fatal" not in out, out
