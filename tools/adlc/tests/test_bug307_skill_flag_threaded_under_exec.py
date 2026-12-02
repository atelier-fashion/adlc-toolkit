"""BUG-307: no fence hands an exec session the skill flag its telemetry fences take.

The skill-flag telemetry protocol (REQ-522) keeps a step's telemetry facts in a flag file's
sidecar, and threads the flag's PATH from fence to fence as a literal. Under ``adlc
sprint-exec`` that literal had no way to reach the session:

* the create fence (``proceed/SKILL.md#1``, ``wrapup/SKILL.md#3``) ran ``flag=$(skill-flag.sh
  create)`` and printed nothing, and its ``trap … EXIT`` removed the flag and its ``start_s``
  when the fence's shell ended;
* the gate fence (``proceed/SKILL.md#2``, ``wrapup/SKILL.md#4``) takes ``--arg flag='<flag>'``,
  which the session could only fill by making a flag file of its own, as Codex launch 14 did
  (``codex-exec-manual.md``, fact 18);
* the resolution fence (``proceed/SKILL.md#4``, ``wrapup/SKILL.md#11``) named no ``$flag`` in
  its text, so the census gave it no ``flag`` placeholder, and the resolver read an unset
  ``$flag``: every exec telemetry record said ``no-flag``.

The create fence now prints ``flag=<path>`` and leaves the flag for the resolution fence to
clear, and the resolution fence passes ``"$flag"`` to the resolver, which takes it as ``$3``.

The end-to-end cases run the three fences through the fence runner from the fake harness's
session, on each exec adapter with the mock forge, threading the printed path as a model would.
"""

import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import fence_census as fc  # noqa: E402
import toolkit_root  # noqa: E402

REQ = "REQ-901"
TOOLKIT = toolkit_root.toolkit_root()
FLAG_LINE = re.compile(r"^flag=(.+)$", re.M)

#: Per skill: (file, create fence #, gate fence #, resolution fence #, telemetry skill name).
POINTS = {
    "proceed": ("proceed/SKILL.md", 1, 2, 4, "proceed-phase-5"),
    "wrapup": ("wrapup/SKILL.md", 3, 4, 11, "wrapup"),
}


def _ids(toolkit, adapter, point):
    rel, *nums, _skill = POINTS[point]
    records = fc.census(toolkit, adapter)
    out = []
    for n in nums:
        (rid,) = [r["id"] for r in records if r["id"].startswith("%s#%d:" % (rel, n))]
        out.append(rid)
    return out


def _session_line(box, point, out_name):
    """What a session runs, as one shell line: the create fence, then the gate and resolution
    fences with the path the create fence printed (BUG-307)."""
    create, gate, resolve = _ids(box.toolkit, box.adapter(), point)
    runner = os.path.join(os.path.realpath(str(box.toolkit)), "tools", "adlc", "fence-run")
    return (
        '{ R="%(r)s"\n'
        "out=$(\"$R\" run '%(c)s'); echo \"create_rc=$?\"; printf '%%s\\n' \"$out\"\n"
        "f=$(printf '%%s\\n' \"$out\" | sed -n 's/^flag=//p')\n"
        "\"$R\" run '%(g)s' --arg flag=\"$f\"; echo \"gate_rc=$?\"\n"
        "\"$R\" run '%(e)s' --arg flag=\"$f\"; echo \"resolve_rc=$?\"\n"
        "} > \"$HOME/%(o)s\" 2>&1" % {"r": runner, "c": create, "g": gate, "e": resolve,
                                      "o": out_name})


def _records(box, skill):
    path = box.tmp / "telemetry.log"
    if not path.exists():
        return []
    lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [r for r in lines if r.get("skill") == skill]


def _check_point(box, point, out_name):
    text = eh.read_text(str(box.home / out_name))
    assert "create_rc=0" in text, text
    flags = FLAG_LINE.findall(text)
    assert len(flags) == 1, "the create fence printed no flag path: %r" % text
    flag = flags[0]
    assert fc.VAR_PLACEHOLDERS["flag"].check(flag) is None, flag
    assert "gate_rc=0" in text and "resolve_rc=0" in text, text
    (rec,) = _records(box, POINTS[point][-1])
    assert rec["reason"] != "no-flag", rec
    assert re.match(r"^[0-9]+$", rec["duration_ms"]), rec
    # The resolution fence clears the flag and its sidecar; nothing else is left.
    assert not os.path.exists(flag) and not os.path.exists(flag + ".state")
    assert not [n for n in os.listdir(str(box.tmp / "tmp")) if "adlc-skill-flag" in n]


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug307_a_pipeline_session_threads_the_flag_from_the_create_fence(tmp_path, harness):
    """Phase 5's three telemetry fences, run through the runner by the pipeline session, record
    the gate's reason and a duration, not ``no-flag``."""
    box = eh.adapter_sandbox(tmp_path, harness)
    (tmp_path / "tmp").mkdir()
    box.environ["TMPDIR"] = str(tmp_path / "tmp")
    box.req(REQ, commands=[_session_line(box, "proceed", "proceed-fences.txt")])
    orch = box.go(shared=True)
    assert orch.runs[REQ].status == "awaiting_approval", orch.runs[REQ].doc.get("notes")
    _check_point(box, "proceed", "proceed-fences.txt")


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_bug307_a_close_out_threads_the_flag_from_the_create_fence(tmp_path, harness):
    """Step 4's three telemetry fences, run through the runner by the close-out, record the
    gate's reason and a duration, and the close-out still closes out."""
    box = eh.adapter_sandbox(tmp_path, harness)
    (tmp_path / "tmp").mkdir()
    box.environ["TMPDIR"] = str(tmp_path / "tmp")
    box.req(REQ, closeout={"commands": [_session_line(box, "wrapup", "wrapup-fences.txt")]})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", run.doc.get("notes")
    box.approve(orch)
    assert run.status == "merged"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    _check_point(box, "wrapup", "wrapup-fences.txt")


@pytest.mark.parametrize("point", sorted(POINTS))
def test_bug307_the_census_routes_the_flag_to_every_fence_that_reads_it(point):
    """On every exec adapter: the create fence takes no value (it makes the flag), and the gate
    and resolution fences both take ``flag``, so the runner stub for each asks for it."""
    for adapter in fc.exec_adapters(TOOLKIT):
        create, gate, resolve = _ids(TOOLKIT, adapter, point)
        recs = dict((r["id"], r) for r in fc.census(TOOLKIT, adapter))
        assert [recs[i]["route"] for i in (create, gate, resolve)] == ["runner"] * 3
        assert "flag" not in recs[create].get("placeholders", []), adapter.name
        assert "flag" in recs[gate].get("placeholders", []), adapter.name
        assert "flag" in recs[resolve].get("placeholders", []), (adapter.name, resolve)


@pytest.mark.parametrize("point", sorted(POINTS))
def test_bug307_the_create_fence_prints_the_flag_and_leaves_it(point):
    """The skill as shipped: the create fence prints the path and sets no ``trap`` that would
    remove the flag when its own shell ends."""
    rel = POINTS[point][0]
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        fences = fc.fences(fh.read(), rel)
    (create,) = [f for f in fences if "skill-flag.sh create" in f.code]
    assert "trap " not in create.code
    assert re.search(r"""printf 'flag=%s\\n' "\$flag"\s*$""", create.code), create.code


def _resolver(tmp_path, call):
    """``_adlc_emit_step_telemetry`` from the shipped partial, with ``emit-telemetry.sh``
    writing to a log under ``tmp_path``. Returns the record it wrote."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "TMPDIR": str(tmp_path),
           "ADLC_TOOLKIT_ROOT": TOOLKIT, "ADLC_FENCE_TOOLKIT_ONLY": "1",
           "ADLC_TELEMETRY_LOG": str(tmp_path / "t.log")}
    flag = subprocess.run([os.path.join(TOOLKIT, "tools", "delegate", "skill-flag.sh"), "create"],
                          env=env, stdout=subprocess.PIPE, universal_newlines=True,
                          check=True).stdout.strip()
    subprocess.run([os.path.join(TOOLKIT, "tools", "delegate", "skill-flag.sh"), "mark", flag,
                    "reason", "disabled"], env=env, check=True)
    script = ('. "%s/partials/emit-step-telemetry.sh"\n%s\n'
              % (TOOLKIT, call.replace("<flag>", flag)))
    subprocess.run(["sh", "-c", script], env=env, cwd=str(tmp_path), check=True)
    (line,) = (tmp_path / "t.log").read_text().splitlines()
    return json.loads(line), flag


def test_bug307_the_resolver_takes_the_flag_as_its_third_argument(tmp_path):
    """``$3`` is the flag: the record carries the marked reason, and the flag is cleared."""
    rec, flag = _resolver(tmp_path, "_adlc_emit_step_telemetry wrapup Step-4 '<flag>'")
    assert (rec["mode"], rec["reason"]) == ("fallback", "disabled"), rec
    assert not os.path.exists(flag + ".state")


def test_bug307_the_resolver_still_reads_a_caller_flag_without_a_third_argument(tmp_path):
    """A call site that sets ``flag`` and passes two arguments (``/analyze``, ``/spec``, a
    vendored skill) resolves as before."""
    rec, _flag = _resolver(tmp_path, "flag='<flag>'; _adlc_emit_step_telemetry spec Step-1.6")
    assert (rec["mode"], rec["reason"]) == ("fallback", "disabled"), rec
