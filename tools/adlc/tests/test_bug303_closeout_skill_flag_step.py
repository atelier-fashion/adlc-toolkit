"""BUG-303: an exec close-out is told to mark a skill flag it was never given.

``/wrapup --close-out`` Step 4 tells a close-out to skip transcript discovery and to "Mark the
flag file's ``jsonl`` empty (``"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""``, in a
fence that re-sources ``partials/delegate-tools-path.sh``)". ``exec_prompt.closeout_view`` kept
that sentence. No fence in the close-out view makes the mark, no fence hands the session a flag
path, and no exec allow admits ``.`` or ``source``, so ``$DELEGATE_TOOLS`` cannot be set
either. Codex launch 14 (``.adlc/research/harness-probes/codex-exec-manual.md``, fact 18)
improvised: it created a flag file in its working copy and ran ``tools/delegate/skill-flag.sh
mark`` directly, outside any fence, which REQ-726 BR-10 covers.

Under exec the mark has no reader. Only Step 4's step-2 fence reads ``jsonl`` back, and the
close-out census excises it with discovery (close-out rule 4). So the close-out rewrite now
drops the mark instead of giving the session a route to write a value nothing reads.

The guard lists prose commands by the route the session lacks (LESSON-921), not by name: a
code span outside a fence that expands a variable only a partial exports is a command the
session cannot run, because it cannot source the partial that sets it.
"""

import glob
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402
import toolkit_root  # noqa: E402

REQ = "REQ-901"
TOOLKIT = toolkit_root.toolkit_root()
WRAPUP = "wrapup/SKILL.md"
MARK = '"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""'
_FENCE_LINE = re.compile(r"^\s*```")
_JSONL_READ = re.compile(r'skill-flag\.sh read "\$flag" jsonl\b')


def _partial_exports():
    """Every variable a toolkit partial exports: a session sets none of them, since no exec
    allow admits ``.`` or ``source``."""
    names = set()
    for path in glob.glob(os.path.join(TOOLKIT, "partials", "*.sh")):
        with open(path, encoding="utf-8") as fh:
            names.update(re.findall(r"^\s*export ([A-Z_][A-Z0-9_]*)", fh.read(), re.M))
    return names


def _prose_spans(text):
    """The inline code spans of ``text`` outside its fenced blocks."""
    prose, fenced = [], False
    for line in text.split("\n"):
        if _FENCE_LINE.match(line):
            fenced = not fenced
        elif not fenced:
            prose.append(line)
    return re.findall(r"`([^`\n]+)`", "\n".join(prose))


def _unroutable(text):
    """The prose code spans that expand a variable only a partial sets (LESSON-921)."""
    exported = _partial_exports()
    assert {"DELEGATE_TOOLS", "ADLC_READ_BIN"} <= exported, "the partials moved"
    pat = re.compile(r"\$\{?(%s)\b" % "|".join(sorted(exported)))
    return [s for s in _prose_spans(text) if pat.search(s)]


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug303_the_close_out_prompt_names_no_command_only_a_partial_can_set_up(tmp_path,
                                                                                harness):
    """The close-out the engine launches after a real pinned merge (fake harness, mock forge)
    asks for no ``skill-flag.sh`` mark and names no command outside a fence that needs a
    variable a partial exports, and the close-out still closes out."""
    box = eh.adapter_sandbox(tmp_path, harness)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    box.approve(orch)
    assert run.status == "merged"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    prompt = eh.read_text(run.file("close-out-prompt.txt"))
    assert MARK not in prompt
    assert _unroutable(prompt) == []
    assert "mark nothing in a flag file" in prompt


def test_bug303_nothing_under_exec_reads_the_mark_the_close_out_drops():
    """The dropped mark had no reader: on every exec adapter, each close-out fence that reads
    ``jsonl`` back from the flag is excised, and the telemetry resolver reads no ``jsonl``. If a
    reader ever runs under exec, the close-out needs a route for the mark again."""
    readers = [f.id for f in fc.fences(fc.view(TOOLKIT, WRAPUP), WRAPUP)
               if _JSONL_READ.search(f.code)]
    assert readers, "Step 4's step-2 fence no longer reads jsonl: revisit BUG-303"
    for adapter in fc.exec_adapters(TOOLKIT):
        routes = dict((r["id"], r["route"]) for r in fc.census(TOOLKIT, adapter))
        assert [routes[i] for i in readers] == ["excised"] * len(readers), adapter.name
    with open(os.path.join(TOOLKIT, "partials", "emit-step-telemetry.sh"), encoding="utf-8") as fh:
        assert "jsonl" not in fh.read()


def test_bug303_only_the_exec_view_drops_the_mark():
    """The skill as shipped keeps the mark for an interactive or ``/sprint`` close-out, whose
    session can source the partial; the rewrite anchors on that sentence, so it must match once
    or the view does not build."""
    with open(os.path.join(TOOLKIT, WRAPUP), encoding="utf-8") as fh:
        assert fh.read().count(MARK) == 1
    view = ep.closeout_view(TOOLKIT)
    assert MARK not in view
    assert _unroutable(view) == []
