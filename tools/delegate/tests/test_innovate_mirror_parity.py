"""REQ-741 — the bake-off's vocabulary written more than once (LESSON-712).

``innovate_gate.py`` never imports ``innovate.py``, and the workflow script cannot, so
each writes some of innovate's constants again. This test holds every copy to its owner,
reading the workflow's PURE section through ``workflows/tests/_load-pure.js`` under
``node`` as the node:test suite does.
"""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DELEGATE = REPO_ROOT / "tools" / "delegate"
WORKFLOW = REPO_ROOT / "workflows" / "adlc-innovate.workflow.js"
LOADER = REPO_ROOT / "workflows" / "tests" / "_load-pure.js"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_for_mirror_parity", DELEGATE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


I = _load("innovate")
G = _load("innovate_gate")


def test_gate_patterns_are_innovates():
    assert G._STANCE_RE.pattern == I.STANCE_RE.pattern
    assert G._SPEC_DIR_RE.pattern == I._SPEC_DIR_RE.pattern
    assert G._RESERVED_STANCES == I.RESERVED_STANCES


def test_gate_elimination_reasons_are_innovates():
    """The gate writes only reasons innovate.py knows; innovate adds build-failed and
    no-output, which only the team outcomes give."""
    assert set(G.ENTRY_REASONS) <= set(I.ELIMINATION_REASONS)
    assert set(I.ELIMINATION_REASONS) - set(G.ENTRY_REASONS) == {"build-failed", "no-output"}


def _workflow():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = ("const h = require(process.argv[1])(process.argv[2]);"
              "process.stdout.write(JSON.stringify({stance: h.TEAM_STANCE_PATTERN,"
              " reserved: h.RESERVED_STANCES, max: h.MAX_TEAMS, outcomes: h.TEAM_OUTCOMES,"
              " trailing: h.namesAt('see /r/wt/src', '/r/wt/'), bare: h.namesAt('see /r/wtx', '/r/wt')}));")
    out = subprocess.run([node, "-e", script, str(LOADER), str(WORKFLOW)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_workflow_constants_are_innovates():
    js = _workflow()
    assert js["stance"] == I.STANCE_RE.pattern
    assert tuple(js["reserved"]) == I.RESERVED_STANCES
    assert js["max"] == I.MAX_TEAMS
    assert set(js["outcomes"]) <= set(I.TEAM_OUTCOMES)


def test_names_at_boundary_matches_namesAt():
    js = _workflow()
    assert js["trailing"] is I.names_at_boundary("see /r/wt/src", "/r/wt/") is True
    assert js["bare"] is I.names_at_boundary("see /r/wtx", "/r/wt") is False
