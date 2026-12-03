"""BUG-312: the exec engine resolves each repo's integration branch from that repo's own
config and confirms it on that repo's own origin.

The REQ-656 Copilot dogfood run stalled in `/proceed` Step 0 because the `infrastructure`
sibling has no `origin/staging`. Its `.adlc/config.yml` repeats the primary's
`gcp.staging_project` (for the cross-repo REQs that start there), so the signal rule picked
`staging` for it. The engine has the same rule in `Orchestrator.integration_branch`, and
`_prepare` fetched that branch in every repo of the run, so the same layout refused a
`sprint-exec` run before launch.

These tests drive `integration_branch` against real bare origins:

* a signal names a branch origin has: it is used, as before;
* a signal names a branch origin lacks: origin's default branch is used, and the engine
  says so in one line;
* a declared `branches.integration` origin lacks: a refusal naming the key, never the
  default branch;
* an origin that cannot be read: a refusal, never "branch absent".

Under exec, Step 0's fetch fence is the engine's, so the session cannot see what the remote
check found: the pipeline prompt states each repo's resolved branch (LESSON-920).
"""

import io
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_prompt as ep  # noqa: E402
import exec_safety as es  # noqa: E402
import fence_census as fc  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
STAGING_SIGNAL = "gcp:\n  staging_project: acme-staging\n"


def _git(cwd, *args):
    subprocess.check_call(["git", "-C", str(cwd)] + list(args),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _repo(tmp_path, name, branches, config, default=None):
    """A checkout whose origin holds ``branches``, HEAD on ``default`` (the first by default),
    and whose `.adlc/config.yml` is ``config``."""
    default = default or branches[0]
    bare = tmp_path / (name + ".git")
    subprocess.check_call(["git", "init", "-q", "--bare", "-b", default, str(bare)])
    work = tmp_path / name
    subprocess.check_call(["git", "init", "-q", "-b", default, str(work)])
    (work / ".adlc").mkdir()
    (work / ".adlc" / "config.yml").write_text(config)
    _git(work, "add", "-A")
    _git(work, "-c", "user.email=t@e.st", "-c", "user.name=t", "commit", "-qm", "seed")
    _git(work, "remote", "add", "origin", str(bare))
    for branch in branches:
        _git(work, "push", "-q", "origin", "HEAD:refs/heads/%s" % branch)
    return str(work)


@pytest.fixture
def engine(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    environ = {"HOME": os.environ["HOME"], "PATH": os.environ["PATH"]}
    box = se.Toolbox(str(run_dir), TOOLKIT, environ)
    box.prepare()
    out = io.StringIO()
    orch = se.Orchestrator(str(tmp_path), environ, out, TOOLKIT)
    return orch, box, out


def test_a_signalled_branch_origin_has_is_used(tmp_path, engine):
    orch, box, out = engine
    repo = _repo(tmp_path, "web", ["main", "staging"], STAGING_SIGNAL)
    assert orch.integration_branch(repo, box) == "staging"
    assert "BUG-312" not in out.getvalue()


def test_a_sibling_without_the_signalled_branch_takes_origins_default(tmp_path, engine):
    """The dogfood layout: the sibling's config carries the staging signal, its origin has
    only `main`. Before the fix the engine returned `staging`, and the fetch refused the
    run."""
    orch, box, out = engine
    primary = _repo(tmp_path, "atelier", ["main", "staging"], STAGING_SIGNAL)
    sibling = _repo(tmp_path, "infrastructure", ["main"], STAGING_SIGNAL)
    assert orch.integration_branch(primary, box) == "staging"
    assert orch.integration_branch(sibling, box) == "main"
    said = out.getvalue()
    assert "origin has no staging" in said and "default branch, main" in said
    assert sibling in said and primary not in said


def test_the_fallback_is_origins_default_not_main(tmp_path, engine):
    """No signal proposes `main`; origin's HEAD names `trunk`. The fallback is what origin
    says, not another hardcoded name (LESSON-036)."""
    orch, box, _ = engine
    repo = _repo(tmp_path, "legacy", ["trunk"], "project:\n  name: x\n")
    assert orch.integration_branch(repo, box) == "trunk"


def test_a_declared_branch_origin_lacks_is_a_refusal(tmp_path, engine):
    """A declared key is an instruction: the engine never swaps in the default branch."""
    orch, box, out = engine
    repo = _repo(tmp_path, "api", ["main"], "branches:\n  integration: dev\n" + STAGING_SIGNAL)
    with pytest.raises(se.Refused) as exc:
        orch.integration_branch(repo, box)
    assert "branches.integration: dev" in str(exc.value)
    assert "BUG-312" in str(exc.value)
    assert out.getvalue() == ""


def test_a_declared_branch_origin_has_is_used(tmp_path, engine):
    orch, box, _ = engine
    repo = _repo(tmp_path, "api", ["main", "dev", "staging"],
                 "branches:\n  integration: dev\n" + STAGING_SIGNAL)
    assert orch.integration_branch(repo, box) == "dev"


def test_an_unreadable_origin_is_a_refusal_not_an_absent_branch(tmp_path, engine):
    orch, box, _ = engine
    repo = _repo(tmp_path, "gone", ["main"], STAGING_SIGNAL)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    with pytest.raises(se.Refused) as exc:
        orch.integration_branch(repo, box)
    assert "could not be read" in str(exc.value)


def test_a_hostile_default_branch_name_is_refused(tmp_path, engine, monkeypatch):
    """Origin's HEAD is remote data: it passes the same branch validator as a config value
    before it becomes a refspec."""
    orch, box, _ = engine
    repo = _repo(tmp_path, "odd", ["main"], STAGING_SIGNAL)
    monkeypatch.setattr(se.Orchestrator, "_remote_heads",
                        staticmethod(lambda box, repo, branch: (False, "x; rm -rf ~")))
    with pytest.raises(es.SafetyError):
        orch.integration_branch(repo, box)


def test_the_exec_prompt_states_each_repos_resolved_branch():
    branches = {"atelier": "staging", "infrastructure": "main"}
    for adapter in [None] + list(fc.exec_adapters(TOOLKIT)):
        name = getattr(adapter, "name", None)
        prompt = ep.pipeline_prompt(
            TOOLKIT, TOOLKIT, "REQ-901", "feat/REQ-901-thing", "/abs/repo",
            "/abs/repo/.worktrees/REQ-901", adapter=adapter,
            integration_branches=branches).decode("utf-8")
        note = ep.integration_branches_note(branches)
        assert prompt.count(note) == 1, name
        assert "`atelier`: `staging`, `infrastructure`: `main`" in note
        # The note asks for no command a session would need a route for.
        assert ep.scan(note, "pipeline") == [], name
        without = ep.pipeline_prompt(
            TOOLKIT, TOOLKIT, "REQ-901", "feat/REQ-901-thing", "/abs/repo",
            "/abs/repo/.worktrees/REQ-901", adapter=adapter).decode("utf-8")
        assert ep.INTEGRATION_BRANCHES_NOTE.split("{pairs}")[0] not in without, name
