"""REQ-747 TASK-422: the rolling base check reaches exec runs (BR-11).

The companion is in the closed pipeline file set, so an exec session reads it with the
rest of ``/proceed``; its check, resolved and abort fences are runner-routed, the bounded
keep-both fence (which sources a partial) is excised, and on a sandboxing harness the
check's ``<context>`` is ``exec-sandboxed``, so the engine fetches nothing.
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402

TOOLKIT = os.path.realpath(os.path.join(HERE, "..", "..", ".."))
REL = "proceed/phases-base-check.md"
SOLO_LINE = "`<context>` is `solo` in a solo run, and `unattended` in subagent mode or an exec run."


def _parts(adapter):
    return dict(ep.pipeline_parts(TOOLKIT, adapter))


def test_companion_delivered():
    assert REL in ep.PIPELINE_SOURCES
    assert REL in fc.PIPELINE_FILES
    routes = {r["id"].split(":")[0]: r["route"] for r in fc.census(TOOLKIT)
              if r["id"].startswith(REL)}
    assert routes == {REL + "#1": "runner", REL + "#2": "runner", REL + "#3": "runner",
                      REL + "#4": "excised", REL + "#5": "runner"}
    text = _parts(ea.load("claude", TOOLKIT))[REL]
    # Each runner-routed fence is delivered as its census id, and the excised one as its reason.
    for n in (1, 2, 3, 5):
        assert REL + "#%d" % n in text, n
    assert "conflict-bound.sh`, which no exec allow admits" in text


def test_sandbox_rewrite_adds_no_fetch():
    codex = ea.load("codex", TOOLKIT)
    assert ep.sandboxes(codex)
    text = _parts(codex)[REL]
    assert text.count(ep.BASE_CHECK_SANDBOX_NOTE) == 1
    assert SOLO_LINE not in text
    assert "`exec-sandboxed`" in text
    # The engine maps the value to --no-fetch (and --unattended).
    import base_check as bc
    args = bc._parser("check").parse_args(["--integration-branch", "main", "--state", "s",
                                           "--phase", "5", "--tier", "", "--context",
                                           "exec-sandboxed"])
    assert args.context == "exec-sandboxed" and args.tier is None


def test_plain_harness_keeps_fetch():
    claude = ea.load("claude", TOOLKIT)
    assert not ep.sandboxes(claude)
    text = _parts(claude)[REL]
    assert SOLO_LINE in text
    assert ep.BASE_CHECK_SANDBOX_NOTE not in text


def test_reach_declares_the_engine():
    assert fc.TOOLKIT_SCRIPTS_BY_PATH["tools/adlc/base_check.py"] == (
        "tools/adlc/base_check.py", "partials/trial-merge.sh")
