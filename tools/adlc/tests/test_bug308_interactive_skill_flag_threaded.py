"""BUG-308: /analyze and /spec lose the skill flag between their telemetry fences.

BUG-307 fixed ``/proceed`` Phase 5 and ``/wrapup`` Step 4. The same create fence sits in
``/analyze`` (Steps 1.5 and 1.6) and in ``/spec``'s two read references
(``spec/references/intake-source-read.md``, ``spec/references/retrieval-body-read.md``):

* the create fence ran ``flag=$(skill-flag.sh create)`` under ``trap '… clear "$flag" …'
  EXIT`` and printed nothing, so the flag and its ``start_s`` mark were gone when the fence's
  own shell ended, and no later fence could be told the path;
* the resolution fence called ``_adlc_emit_step_telemetry <skill> <step>`` with no flag, so
  the resolver read an unset ``$flag`` and recorded ``fallback`` / ``no-flag``.

Fenced blocks share no shell state, so these cases run each fence in a shell of its own, as
an interactive harness does, threading the path the create fence printed the way the prose
beside it says to: ``flag='<path>'`` at the top of each later fence.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import fence_census as fc  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
FLAG_LINE = re.compile(r"^flag=(.+)$", re.M)

#: Per telemetry point: (file, which create fence of the file (1-based), skill, step).
POINTS = {
    "analyze-1.5": ("analyze/SKILL.md", 1, "analyze", "Step-1.5"),
    "analyze-1.6": ("analyze/SKILL.md", 2, "analyze", "Step-1.6"),
    "spec-intake": ("spec/references/intake-source-read.md", 1, "spec", "Step-1.4"),
    "spec-retrieval": ("spec/references/retrieval-body-read.md", 1, "spec", "Step-1.6"),
}

SHELLS = [s for s in ("sh", "bash", "zsh") if shutil.which(s)]


def _fences(point):
    """The point's create, gate and resolution fences, and the text between the create fence
    and the next fence (the prose that says where the path goes)."""
    rel, nth, skill, step = POINTS[point]
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        text = fh.read()
    fences = fc.fences(text, rel)
    creates = [i for i, f in enumerate(fences) if "skill-flag.sh create" in f.code]
    ci = creates[nth - 1]
    gi = next(i for i in range(ci + 1, len(fences)) if "adlc_delegate_gate_check" in fences[i].code)
    call = "_adlc_emit_step_telemetry %s %s" % (skill, step)
    (ri,) = [i for i, f in enumerate(fences) if call in f.code]
    assert ci < gi < ri, (point, ci, gi, ri)
    lines = text.split("\n")
    after = "\n".join(lines[fences[ci].end + 1:fences[ci + 1].start])
    return fences[ci].code, fences[gi].code, fences[ri].code, after


def _env(tmp_path):
    for d in ("home", "tmp", "work"):
        (tmp_path / d).mkdir(exist_ok=True)
    return {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"),
            "TMPDIR": str(tmp_path / "tmp"), "CLAUDE_PLUGIN_ROOT": TOOLKIT,
            "ADLC_DISABLE_DELEGATE": "1", "ADLC_TELEMETRY_LOG": str(tmp_path / "t.log")}


def _run(shell, code, env, cwd):
    return subprocess.run([shell, "-c", code], env=env, cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("point", sorted(POINTS))
def test_bug308_each_fence_in_its_own_shell_records_the_gate_reason(tmp_path, point, shell):
    """Create, gate and resolution fences, each in its own shell: the create fence prints the
    path, the flag outlives it, and the record carries the gate's reason and a duration, not
    ``no-flag`` (BUG-308)."""
    create, gate, resolve, _after = _fences(point)
    env = _env(tmp_path)
    cwd = str(tmp_path / "work")

    proc = _run(shell, create, env, cwd)
    assert proc.returncode == 0, proc.stderr
    flags = FLAG_LINE.findall(proc.stdout)
    assert len(flags) == 1, "the create fence printed no flag path: %r" % proc.stdout
    flag = flags[0]
    assert os.path.exists(flag + ".state"), "the flag's start_s did not outlive its fence"

    prefix = "flag='%s'\n" % flag
    for code in (gate, resolve):
        proc = _run(shell, prefix + code, env, cwd)
        assert proc.returncode == 0, proc.stderr

    lines = (tmp_path / "t.log").read_text().splitlines()
    (rec,) = [json.loads(line) for line in lines if line.strip()]
    skill, step = POINTS[point][2:]
    assert (rec["skill"], rec["step"]) == (skill, step), rec
    # The gate fence marked its reason (the delegate is off here, so the record is a
    # fallback); without the flag the resolver says no-flag, and without the mark not-invoked.
    assert rec["mode"] == "fallback", rec
    assert rec["reason"] not in ("no-flag", "not-invoked", ""), rec
    assert re.match(r"^[0-9]+$", rec["duration_ms"]), rec
    # The resolution fence clears the flag and its sidecar; nothing else is left.
    assert not [n for n in os.listdir(env["TMPDIR"]) if "adlc-skill-flag" in n]


@pytest.mark.parametrize("point", sorted(POINTS))
def test_bug308_the_create_fence_prints_the_flag_and_the_resolution_fence_takes_it(point):
    """The skill as shipped: no ``trap`` in the create fence, which ends by printing the path;
    the prose beside it says where the path goes; the resolution fence passes ``"$flag"``."""
    create, _gate, resolve, after = _fences(point)
    assert "trap " not in create, create
    assert re.search(r"""printf 'flag=%s\\n' "\$flag"\s*$""", create), create
    assert "flag='<path>'" in after and "BUG-307" in after, after
    skill, step = POINTS[point][2:]
    assert '_adlc_emit_step_telemetry %s %s "$flag"' % (skill, step) in resolve, resolve


def test_bug308_these_points_stay_outside_the_exec_runner():
    """The premise that leaves the exec census alone: ``/analyze`` is not in the exec file set,
    and every fence of ``/spec``'s two read references is excised on every exec adapter."""
    assert "analyze/SKILL.md" not in fc.EXEC_FILES
    for adapter in fc.exec_adapters(TOOLKIT):
        recs = [r for r in fc.census(TOOLKIT, adapter)
                if r["id"].startswith("spec/references/")
                and ("-source-read.md#" in r["id"] or "-body-read.md#" in r["id"])]
        assert len(recs) == 9, (adapter.name, [r["id"] for r in recs])
        assert set(r["route"] for r in recs) == {"excised"}, adapter.name
