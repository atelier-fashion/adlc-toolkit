"""Skill-text pins for the Phase-5 diff digest wiring (REQ-744 BR-1/2/3/6/9, AC-2)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILL = (ROOT / "proceed" / "SKILL.md").read_text(encoding="utf-8")
DIGEST = (ROOT / "proceed" / "phases-digest.md").read_text(encoding="utf-8")


def _step_a_items():
    start = SKILL.index("**Step A — Single-gate parallel dispatch**")
    end = SKILL.index("**Cross-family reviewer (REQ-722), in Step A.**")
    items = {}
    for line in SKILL[start:end].splitlines():
        m = re.match(r"^([1-6])\. \*\*([a-z-]+)\*\* agent — (.*)$", line)
        if m:
            items[m.group(2)] = m.group(3)
    return SKILL[start:end], items


def _section(text, heading):
    start = text.index(heading)
    nxt = text.find("\n## ", start + len(heading))
    return text[start:nxt if nxt >= 0 else len(text)]


def test_phase_5_reads_the_digest_companion_before_step_a():
    pointer = SKILL.index("Read `proceed/phases-digest.md` and follow it before you continue.")
    assert SKILL.index("**Phase-5 LessonSet (REQ-647 BR-3)") < pointer
    assert pointer < SKILL.index("**Step A — Single-gate parallel dispatch**")


def test_step_a_items_carry_digest_and_slice():
    text, items = _step_a_items()
    assert set(items) == {"reflector", "correctness-reviewer", "quality-reviewer",
                          "architecture-reviewer", "test-auditor", "security-auditor"}
    assert "Each of the six receives its **digest block**" in text
    for agent, line in items.items():
        assert "digest block" in line, agent
        if agent in ("correctness-reviewer", "reflector"):
            assert "**every hunk**" in line, agent
        else:
            assert "slice" in line, agent
    assert "The slice is where you start, never a limit" in text


def test_correctness_gets_every_hunk():
    _text, items = _step_a_items()
    assert "**every hunk**" in items["correctness-reviewer"]
    assert "no routing or slicing narrows it" in items["correctness-reviewer"]
    assert "correctness-reviewer's\nblock and the reflector's hold every hunk" in DIGEST


def test_the_reflector_reads_every_hunk_for_its_second_look():
    """REQ-740 pilot: the reflector's second look at correctness gets the whole diff."""
    _text, items = _step_a_items()
    assert "independent second look at correctness" in items["reflector"]
    assert "correctness-reviewer and the reflector get every hunk and no slice" in DIGEST


def test_reflector_still_gets_no_advisory_block():
    assert "**the reflector receives no advisory block**" in SKILL
    _text, items = _step_a_items()
    assert "advisory" not in items["reflector"]


def test_failed_build_is_not_a_halt():
    failed = _section(DIGEST, "## A failed build")
    assert "Phase 5 does not halt" in failed
    assert "panel --failed" in failed
    assert "digest: \"failed\"" in failed
    step1 = _section(DIGEST, "## Step 1 — build the digest")
    assert "It is not a halt." in step1


def test_explorer_skip_keeps_every_file():
    step2 = _section(DIGEST, "## Step 2 — the explorer names the public surfaces")
    assert "surfaces --digest '<digest>' --skipped '<reason>'" in step2
    for reason in ("subagent-mode", "no-subagents", "explorer-failed"):
        assert f"`{reason}`" in step2
    assert "never through a heredoc" in step2


def test_subagent_mode_uses_the_digest():
    sub = _section(DIGEST, "## Subagent mode")
    assert "Steps 1 and 3 run as written" in sub
    assert "`subagent-mode`" in sub
    assert "proceed/phases-digest.md` \"Subagent mode\"" in SKILL


def test_panel_is_recorded_before_dispatch():
    step3 = _section(DIGEST, "## Step 3 — record the panel, then render each member's block")
    assert step3.index("panel --digest") < step3.index("render --digest")
    assert "--state '<state>'" in step3


def test_step_d_never_uses_the_digest():
    assert "Step D's re-verify never uses the digest" in DIGEST


def test_skill_stays_inside_its_line_budget():
    assert len(SKILL.splitlines()) < 500


def test_pipeline_runner_runs_the_digest_and_the_owner_checklists():
    """BR-9: the /sprint runner's inline review uses the same digest and owners."""
    runner = (ROOT / "agents" / "pipeline-runner.md").read_text(encoding="utf-8")
    section = runner[runner.index("## Phase 5 Inline Review Checklists"):runner.index("## Phase 8")]
    assert "`proceed/phases-digest.md`" in section and "`subagent-mode`" in section
    assert "one owner per concern" in section
    for agent in ("reflector", "correctness-reviewer", "quality-reviewer",
                  "architecture-reviewer", "test-auditor", "security-auditor"):
        assert f"**{agent}**" in section, agent
    # the old overlapping summary is gone: security only under security-auditor
    assert "Security issues (injection" not in section
    assert "Test coverage for new code" not in section
