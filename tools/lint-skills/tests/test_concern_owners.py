"""Tests for the concern-owners lint and the reflector's coverage table (REQ-744 BR-4/5/6, AC-3/4)."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "lint-skills"))

import check  # noqa: E402

AGENTS = check.CONCERN_PANEL_AGENTS


def _tree(tmp_path):
    """A copy of the six panel agents and conventions.md, to mutate."""
    (tmp_path / "agents").mkdir()
    for agent in AGENTS:
        shutil.copy(ROOT / "agents" / f"{agent}.md", tmp_path / "agents" / f"{agent}.md")
    (tmp_path / ".adlc" / "context").mkdir(parents=True)
    shutil.copy(ROOT / ".adlc" / "context" / "conventions.md", tmp_path / ".adlc" / "context" / "conventions.md")
    return tmp_path


def _edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _messages(root):
    return [f.message for f in check.check_concern_owners(root)]


def test_the_tree_passes():
    assert check.check_concern_owners(ROOT) == []


def test_a_copy_of_the_tree_passes(tmp_path):
    assert _messages(_tree(tmp_path)) == []


def test_every_panel_agent_owns_a_concern():
    rows = check.parse_concern_owners((ROOT / ".adlc/context/conventions.md").read_text())
    owners = [r for r in rows if not r[1].startswith(check.CONCERN_SECOND_LOOK_PREFIX)]
    assert {owner for _l, _c, owner, _h in owners} == set(AGENTS)
    assert len({concern for _l, concern, _o, _h in rows}) == len(rows) == 7
    second = [r for r in rows if r[1].startswith(check.CONCERN_SECOND_LOOK_PREFIX)]
    assert [(c, o, h) for _l, c, o, h in second] == [
        ("second look: logic and edge cases", "reflector", ["Correctness (Second Look)"])]


def test_a_second_look_by_another_agent_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    conv = root / ".adlc" / "context" / "conventions.md"
    _edit(conv, "| second look: logic and edge cases | `reflector` |",
          "| second look: logic and edge cases | `quality-reviewer` |")
    msgs = _messages(root)
    assert any("only reflector is the panel's second reader" in m for m in msgs), msgs


def test_a_second_look_at_an_unowned_concern_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _edit(root / ".adlc" / "context" / "conventions.md", "| second look: logic and edge cases |",
          "| second look: performance |")
    msgs = _messages(root)
    assert any("second look at 'performance', which no row owns" in m for m in msgs), msgs


def test_a_second_look_at_its_own_concern_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _edit(root / ".adlc" / "context" / "conventions.md", "| second look: logic and edge cases |",
          "| second look: BR/AC completeness and intent |")
    msgs = _messages(root)
    assert any("a concern reflector already owns" in m for m in msgs), msgs


def test_the_reflector_keeps_its_second_look_at_correctness():
    """REQ-740 pilot: the reflector's correctness pass caught an upheld blocking defect."""
    headings = [h for _n, h in check.agent_checklist_headings(
        (ROOT / "agents" / "reflector.md").read_text(), "reflector")]
    assert headings == ["BR/AC Coverage", "Correctness (Second Look)", "What the Change Leaves Out", "Completeness"]


def test_a_heading_kept_by_another_agent_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    # correctness-reviewer gets its Security section back: security-auditor owns that concern.
    _edit(root / "agents" / "correctness-reviewer.md", "### Edge Cases",
          "### Input Validation\n- unsanitized input\n\n### Edge Cases")
    msgs = _messages(root)
    assert any("'Input Validation' belongs to security-auditor" in m for m in msgs), msgs


def test_a_heading_in_no_row_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _edit(root / "agents" / "architecture-reviewer.md", "### Backward Compatibility",
          "### Test Coverage\n- new code has tests\n\n### Backward Compatibility")
    msgs = _messages(root)
    assert any("'Test Coverage' is in no row" in m for m in msgs), msgs


def test_a_heading_in_two_rows_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    conv = root / ".adlc" / "context" / "conventions.md"
    _edit(conv, "`Logic Errors`, `Async & Concurrency`", "`Logic Errors`, `Logging`, `Async & Concurrency`")
    msgs = _messages(root)
    assert any("heading 'Logging' sits in two rows" in m for m in msgs), msgs


def test_a_row_heading_the_agent_lacks_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _edit(root / "agents" / "test-auditor.md", "### Integration Tests", "### Integration Checks")
    msgs = _messages(root)
    assert any("gives test-auditor the heading 'Integration Tests'" in m for m in msgs), msgs


def test_a_reflector_heading_outside_its_checklist_step_is_ignored(tmp_path):
    """Must not fire: an Output Format heading or a fenced example is not a checklist heading."""
    root = _tree(tmp_path)
    _edit(root / "agents" / "reflector.md", "## Output Format", "## Output Format\n\n#### Correctness\nnot a checklist item")
    assert _messages(root) == []


def test_a_missing_table_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    conv = root / ".adlc" / "context" / "conventions.md"
    conv.write_text(conv.read_text().replace("<!-- concern-owners -->", "<!-- removed -->"))
    assert any("no <!-- concern-owners --> table" in m for m in _messages(root))


def test_a_marker_mentioned_in_prose_is_not_the_table(tmp_path):
    """LESSON-404: the open marker counts only at a line start."""
    rows = check.parse_concern_owners("Prose names <!-- concern-owners --> inline.\n| a | `reflector` | `X` |\n")
    assert rows is None


def test_a_tree_without_the_panel_agents_is_skipped(tmp_path):
    assert check.check_concern_owners(tmp_path) == []


# --- BR-5 / AC-4: the reflector's coverage table is lite-reviewer's row format -------------
def _coverage_header(text):
    lines = text.splitlines()
    i = lines.index("coverage:")
    return [line for line in lines[i + 1:i + 4] if line.startswith("|")][:2]


def test_reflector_coverage_table_matches_lite_reviewer():
    reflector = (ROOT / "agents" / "reflector.md").read_text()
    lite = (ROOT / "agents" / "lite-reviewer.md").read_text()
    assert _coverage_header(reflector) == _coverage_header(lite) == ["| id | status | evidence |",
                                                                       "|----|--------|----------|"]
    assert "every numbered `BR-n` and every acceptance criterion" in reflector
    assert "1-based ordinal" in reflector
    assert "Every `unmet` row is also a **Critical** finding and every `partial` row a **Major** finding" in reflector


def test_reflector_gets_no_advisory_block():
    reflector = (ROOT / "agents" / "reflector.md").read_text()
    assert "You never receive the delegate pre-pass's advisory candidates" in reflector
    proceed = (ROOT / "proceed" / "SKILL.md").read_text()
    assert "**the reflector receives no advisory block**" in proceed


def test_reflect_skill_says_what_the_reflector_owns():
    text = (ROOT / "reflect" / "SKILL.md").read_text()
    assert "**completeness and intent**" in text
    assert "run `/review` (`/adlc:review` on the plugin install)" in text
