"""Test the architect-preflight check (REQ-746 BR-2, BR-3, BR-5, BR-7, BR-8, BR-10; AC-2, AC-3).

`check_architect_preflight` holds the pipeline to running the task lint as code:
`/architect` runs `task_lint.py lint` before Steps 5 and 6, gated on the exit code with
at most three runs; `/validate`'s "Validating Tasks" runs the same fence; and Phase 3
still invokes `/validate` in full. Each case copies the real files into a tmp root and
breaks one thing, so the check is proven on the shipped text and on its negation
(LESSON-019).
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "lint-skills"))
import check  # noqa: E402

FILES = ("architect/SKILL.md", "validate/SKILL.md", "proceed/phases-1-3-validation.md",
         "proceed/phase-4-implementation.md")


def _copy(tmp_path: Path) -> Path:
    for rel in FILES:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, dest)
    return tmp_path


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, (rel, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _messages(root: Path) -> list[str]:
    return [f.message for f in check.check_architect_preflight(root)]


def _lint_fence(rel: str) -> str:
    """The real fence that runs the lint in ``rel``, opening and closing lines included."""
    lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
    for start, body in check._sh_fences(lines):
        if check.TASK_LINT_CALL in body:
            return "```sh\n" + body + "\n```\n"
    raise AssertionError("no lint fence in %s" % rel)


def test_real_tree_passes():
    assert check.check_architect_preflight(REPO_ROOT) == []


def test_inert_outside_the_toolkit(tmp_path):
    assert check.check_architect_preflight(tmp_path) == []


def test_fence_after_step6_fails(tmp_path):
    """AC-3: a preflight fence moved after Step 6 no longer gates the return."""
    root = _copy(tmp_path)
    fence = _lint_fence("architect/SKILL.md")
    _edit(root, "architect/SKILL.md", fence, "")
    _edit(root, "architect/SKILL.md", "## Quality Checklist", fence + "\n## Quality Checklist")
    assert any("must come before `### Step 5:`" in m for m in _messages(root))


def test_removed_fence_or_gate_fails(tmp_path):
    root = _copy(tmp_path)
    _edit(root, "architect/SKILL.md", "Run it **at most three times** in all.", "Run it again.")
    assert any("bounds the runs at three" in m for m in _messages(root))
    root2 = _copy(tmp_path / "two")
    _edit(root2, "architect/SKILL.md", _lint_fence("architect/SKILL.md"), "")
    assert any("no fence runs `task_lint.py lint`" in m for m in _messages(root2))


def test_prose_mention_is_not_a_fence(tmp_path):
    """LESSON-404: the call quoted in prose does not satisfy the check."""
    root = _copy(tmp_path)
    fence = _lint_fence("architect/SKILL.md")
    _edit(root, "architect/SKILL.md", fence,
          "Run `python3 -E \"$ADLC_TOOLKIT_ROOT/tools/adlc/task_lint.py\" lint --spec` yourself.\n")
    assert any("no fence runs `task_lint.py lint`" in m for m in _messages(root))


def test_validate_runs_the_same_fence(tmp_path):
    """BR-3, AC-2: /validate decides the mechanical items with the same engine call."""
    root = _copy(tmp_path)
    _edit(root, "validate/SKILL.md", _lint_fence("validate/SKILL.md"), "")
    assert any("does not run the same `task_lint.py lint`" in m for m in _messages(root))


def test_architect_writes_shared_contracts(tmp_path):
    """BR-5: Step 3 always writes the section, with the None line for a REQ without one."""
    root = _copy(tmp_path)
    _edit(root, "architect/SKILL.md", "None — no value crosses a task boundary.", "nothing.")
    assert any("BR-5" in m for m in _messages(root))


def test_phase3_still_runs_validate(tmp_path):
    """BR-10: no way to skip /validate at Phase 3."""
    root = _copy(tmp_path)
    _edit(root, "proceed/phases-1-3-validation.md",
          "then invoke the `/validate` skill with the REQ ID (it will auto-detect",
          "then trust the task lint (it will auto-detect")
    assert any("Phase 3 no longer invokes `/validate`" in m for m in _messages(root))


def _tier_fence() -> str:
    lines = (REPO_ROOT / "proceed/phase-4-implementation.md").read_text(encoding="utf-8").splitlines()
    for start, body in check._sh_fences(lines):
        if check.TIER_CHECK_CALL in body:
            return body
    raise AssertionError("no tier-check fence in the Phase-4 companion")


def test_phase4_runs_the_tier_check(tmp_path):
    """BR-8: the companion runs the tier-check fence after each tier, gated on its exit code."""
    root = _copy(tmp_path)
    _edit(root, "proceed/phase-4-implementation.md", _tier_fence(), "# the scan was here")
    assert any("no fence runs `task_lint.py tier-check`" in m for m in _messages(root))
    root2 = _copy(tmp_path / "two")
    _edit(root2, "proceed/phase-4-implementation.md", "Decide by the exit codes,",
          "Decide by reading the lines,")
    assert any("gates the next tier on the exit code" in m for m in _messages(root2))


def test_phase4_amends_contracts_without_halting(tmp_path):
    """BR-7: a value Shared Contracts lacks is added and committed as a log step, never a halt."""
    root = _copy(tmp_path)
    _edit(root, "proceed/phase-4-implementation.md", "this is a log step, not a halt point.",
          "stop and ask the user.")
    assert any("stay a log step, not a halt point" in m for m in _messages(root))
    root2 = _copy(tmp_path / "two")
    _edit(root2, "proceed/phase-4-implementation.md", "(REQ-746 BR-7)", "(later)")
    assert any("no step adds a missing Shared Contracts entry" in m for m in _messages(root2))
