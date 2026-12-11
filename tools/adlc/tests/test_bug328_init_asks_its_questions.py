"""BUG-328: `/adlc:init` asked neither of its questions on the 2026-12-11 plugin-route run.

It took the project facts from `README.md` without showing them for confirmation, and decided
the sibling-repos question itself. Its instructions said "confirm with the user" in Step 2 and
asked the sibling question only in Step 9, after everything was written. The fix makes Step 2
one explicit stop that carries both questions, and Step 9 reuse that answer. These tests pin
the stop, its non-interactive arm, and the quickstart that describes it.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()


def _read(rel):
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        return fh.read()


def _step(text, n):
    start = text.index("### Step %d:" % n)
    end = text.index("### Step %d:" % (n + 1))
    return text[start:end]


def test_step2_stops_for_facts_and_siblings_in_one_message():
    step = _step(_read("init/SKILL.md"), 2)
    assert "Then stop and ask, in one message" in step
    assert "sibling" in step and "Wait for the user's answer before Step 3" in step
    assert "write nothing under `.adlc/` until it comes" in step
    assert "a README that names no siblings is not a no" in step


def test_step2_has_a_non_interactive_arm():
    step = _step(_read("init/SKILL.md"), 2)
    assert "In a non-interactive run" in step and "say both in the Step 10 summary" in step


def test_step9_reuses_the_answer_and_never_decides_it():
    step = _step(_read("init/SKILL.md"), 9)
    assert "answer to the sibling question from Step 2" in step
    assert "ask it now and wait for the answer" in step
    assert "Never answer it yourself" in step


def test_quickstart_describes_one_stop_and_the_recorded_run():
    text = _read("docs/quickstart.md")
    assert "stops and asks you, in one message" in text
    assert "answers the sibling-repos question before it" not in text
    assert "BUG-328" in text
