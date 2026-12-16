"""REQ-741 TASK-372 — the bake-off mark is one set in three places (BR-3, ADR-7).

``/proceed`` and every ``/sprint`` engine treat an ``innovate.status`` of ``in-progress``
or ``stopped`` as in flight. The set is written three times, once per runtime that
cannot import the others: ``innovate.MARK_STATUSES`` (the owner), the exec engine's
``sprint_exec.INNOVATE_MARKS`` and the workflow engine's frozen ``INNOVATE_MARKS``, read
here through ``workflows/tests/_load-pure.js`` under ``node``. The test holds the three
equal, and proves it would fail if any one of them were edited alone, by editing a copy
of each file in turn and reading the copy the same way.
"""
import ast
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
INNOVATE = REPO_ROOT / "tools" / "delegate" / "innovate.py"
SPRINT_EXEC = REPO_ROOT / "tools" / "adlc" / "sprint_exec.py"
WORKFLOW = REPO_ROOT / "workflows" / "adlc-sprint.workflow.js"
LOADER = REPO_ROOT / "workflows" / "tests" / "_load-pure.js"
MARKS = ("in-progress", "stopped")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _py_constant(path, name):
    """The literal a module-level ``name = (...)`` assigns in ``path``, read from its source
    without running it. Exactly one such assignment, or the test fails."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    found = [node.value for node in tree.body if isinstance(node, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]
    assert len(found) == 1, "%s assigns %s %d times" % (path, name, len(found))
    return ast.literal_eval(found[0])


def _js_marks(path):
    """``INNOVATE_MARKS`` from the PURE section of the workflow script at ``path``, as the
    node:test suite loads it."""
    node = shutil.which("node")
    out = subprocess.run([node, "-e", "const h = require(process.argv[1])(process.argv[2]);"
                          "process.stdout.write(JSON.stringify({marks: h.INNOVATE_MARKS,"
                          " frozen: Object.isFrozen(h.INNOVATE_MARKS)}));",
                          str(LOADER), str(path)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["frozen"] is True, "INNOVATE_MARKS is not frozen"
    return tuple(got["marks"])


def _agree(owner, exec_marks, workflow_marks):
    """The three sets, equal as ordered tuples."""
    return tuple(owner) == tuple(exec_marks) == tuple(workflow_marks)


def test_mark_statuses_agree(tmp_path):
    """BR-3 / ADR-7: innovate.MARK_STATUSES, sprint_exec.INNOVATE_MARKS and the workflow's
    INNOVATE_MARKS are one set, and an edit to any one of the three alone breaks the check."""
    innovate = _load(INNOVATE, "innovate_for_mark_parity")
    sys.path.insert(0, str(SPRINT_EXEC.parent))
    try:
        sprint_exec = _load(SPRINT_EXEC, "sprint_exec_for_mark_parity")
    finally:
        sys.path.remove(str(SPRINT_EXEC.parent))
    assert innovate.MARK_STATUSES == MARKS
    assert sprint_exec.INNOVATE_MARKS == innovate.MARK_STATUSES
    assert set(MARKS) < set(innovate.STATUSES)
    # the source reader below reads what the modules hold
    assert _py_constant(INNOVATE, "MARK_STATUSES") == innovate.MARK_STATUSES
    assert _py_constant(SPRINT_EXEC, "INNOVATE_MARKS") == sprint_exec.INNOVATE_MARKS
    if shutil.which("node") is None:
        pytest.skip("node not installed: the workflow engine's INNOVATE_MARKS is read through it")
    assert _agree(innovate.MARK_STATUSES, sprint_exec.INNOVATE_MARKS, _js_marks(WORKFLOW))

    # must-fire: each file edited alone, in a copy, breaks the agreement
    def edited(path, old, new):
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, (path, old)
        copy = tmp_path / path.name
        copy.write_text(text.replace(old, new), encoding="utf-8")
        return copy

    py_old = '("in-progress", "stopped")'
    py_new = '("in-progress", "stopped", "released")'
    js_old = "Object.freeze(['in-progress', 'stopped'])"
    js_new = "Object.freeze(['in-progress'])"
    owner = _py_constant(edited(INNOVATE, "MARK_STATUSES = " + py_old, "MARK_STATUSES = " + py_new),
                         "MARK_STATUSES")
    assert not _agree(owner, sprint_exec.INNOVATE_MARKS, _js_marks(WORKFLOW))
    exec_marks = _py_constant(edited(SPRINT_EXEC, "INNOVATE_MARKS = " + py_old, "INNOVATE_MARKS = " + py_new),
                              "INNOVATE_MARKS")
    assert not _agree(innovate.MARK_STATUSES, exec_marks, _js_marks(WORKFLOW))
    workflow_marks = _js_marks(edited(WORKFLOW, js_old, js_new))
    assert workflow_marks == ("in-progress",)
    assert not _agree(innovate.MARK_STATUSES, sprint_exec.INNOVATE_MARKS, workflow_marks)
