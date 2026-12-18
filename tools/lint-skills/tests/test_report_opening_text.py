"""BUG-341, BUG-342 — what a skill's final report opens with, pinned in its text.

Two gate failures of the 2026-12-18 release run came from a model that followed the weaker
of two wordings:

- BUG-341: ``proceed/SKILL.md`` said only that the terminal claim "MUST be tagged", while
  ``proceed/phases-6-8-ship.md`` said the report "MUST lead with" the tag. The run named
  ``pr-ready`` inside a sentence, and the gate, which reads a line that opens with the tag,
  found none. Both files now say the tag is the report's first line, alone.
- BUG-342: ``/adlc:template-drift`` ran its context fence, then a comparison loop of its own,
  and never ran Step 0a, so its report had no baseline. The context fence now names Step 0a
  as the next call, and Step 5 says the report opens with the ``baseline:`` line.

The skills' behavior is confirmed only by a live run (``plugin-sandbox.sh --with-model``);
these tests keep the text that asks for it from drifting back.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def read(rel):
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def flat(text):
    return re.sub(r"\s+", " ", text)


def test_bug341_proceed_names_the_bare_tag_as_the_reports_first_line():
    skill = flat(read("proceed/SKILL.md"))
    assert "the tag is the report's **first line, alone**: `**pr-ready**`" in skill
    assert "A tag named inside a sentence" in skill
    ship = flat(read("proceed/phases-6-8-ship.md"))
    assert ("Its first line is the tag alone, in bold (`**merged**`, `**pr-ready**`, "
            "`**blocked**` or `**failed**`)") in ship
    assert "A tag named only inside a sentence is no tag (BUG-341)" in ship


def context_fence(text):
    match = re.search(r"```sh\n# adlc-context\n(.*?)\n```", text, re.S)
    assert match, "template-drift/SKILL.md has no # adlc-context fence"
    return match.group(1)


def test_bug342_template_drift_runs_step_0a_next_and_opens_its_report_with_the_baseline():
    text = read("template-drift/SKILL.md")
    last = context_fence(text).splitlines()[-1]
    assert last.startswith('echo "--- Next: run Step 0a') and "baseline" in last, last
    body = flat(text)
    assert "Your next Bash call is **Step 0a's fence, run as written**" in body
    step5 = flat(text.split("### Step 5: Produce the Drift Report", 1)[1].split("### Step 6", 1)[0])
    assert "The report's first line under its title is the Step 0a `baseline:` line" in step5
    assert "run it now, before you report anything (BUG-342)" in step5


def test_the_detectors_fire_on_the_old_text():
    """LESSON-404: each assertion above fails on the wording it replaced."""
    old_proceed = ("Terminal claim MUST be tagged exactly one of `{merged, pr-ready, blocked, "
                   "failed}` — untagged claims are a protocol violation `/sprint` rejects.")
    assert "**first line, alone**" not in old_proceed
    old_fence = "```sh\n# adlc-context\necho '--- Current directory'\npwd\n```"
    assert not context_fence(old_fence).splitlines()[-1].startswith('echo "--- Next')
