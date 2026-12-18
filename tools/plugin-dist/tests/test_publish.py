"""Tests for tools/plugin-dist/publish.sh and its --branch option (REQ-751 TASK-449)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PUBLISH = REPO_ROOT / "tools" / "plugin-dist" / "publish.sh"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _ref(cwd: Path, ref: str) -> str | None:
    out = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "-q", "--verify", ref],
        capture_output=True, text=True,
    )
    return out.stdout.strip() or None


@pytest.fixture()
def clone(tmp_path: Path) -> Path:
    """A throwaway clone at this checkout's HEAD, with a `plugin` branch at HEAD."""
    head = _git(REPO_ROOT, "rev-parse", "HEAD")
    dest = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(REPO_ROOT), str(dest)],
                   check=True)
    _git(dest, "checkout", "-q", "--detach", head)
    _git(dest, "update-ref", "refs/heads/plugin", head)
    for ref in _git(dest, "for-each-ref", "--format=%(refname)", "refs/heads/plugin-probe").splitlines():
        _git(dest, "update-ref", "-d", ref)
    return dest


def _publish(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(PUBLISH), *args], cwd=cwd, capture_output=True, text=True)


def test_branch_flag_targets_named_ref(clone: Path):
    before = _ref(clone, "refs/heads/plugin")
    res = _publish(clone, "HEAD", "--branch", "plugin-probe")
    assert res.returncode == 0, res.stderr
    assert "refs/heads/plugin-probe is now" in res.stdout
    probe = _ref(clone, "refs/heads/plugin-probe")
    assert probe is not None
    assert _ref(clone, "refs/heads/plugin") == before
    assert (_git(clone, "show", f"{probe}:.claude-plugin/plugin.json"))


def test_default_branch_unchanged(clone: Path):
    before = _ref(clone, "refs/heads/plugin")
    res = _publish(clone, "HEAD")
    assert res.returncode == 0, res.stderr
    after = _ref(clone, "refs/heads/plugin")
    assert after != before
    assert _git(clone, "rev-parse", f"{after}^") == before
    assert _ref(clone, "refs/heads/plugin-probe") is None


@pytest.mark.parametrize("name", ["a..b", "-x", "a b", "", "x/", "/x", "a//b", "a;b", "a$b", "x.lock"])
def test_bad_branch_name_refused(clone: Path, name: str):
    refs_before = _git(clone, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")
    res = _publish(clone, "HEAD", "--branch", name)
    assert res.returncode == 2
    assert "refusing branch name" in res.stderr
    assert _git(clone, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads") == refs_before


def test_branch_flag_needs_a_name(clone: Path):
    res = _publish(clone, "HEAD", "--branch")
    assert res.returncode == 2
    assert "--branch needs a name" in res.stderr


def test_unknown_option_refused(clone: Path):
    res = _publish(clone, "HEAD", "--force")
    assert res.returncode == 2
    assert "unknown option --force" in res.stderr
