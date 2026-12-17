"""REQ-748 TASK-447 — the proceed text makes each boundary's records with one `adlc phase` call.

`tools/adlc/phase_cmd.py` is tested where it lives. These tests pin what only the text can get
wrong: that no proceed companion still makes a boundary record (R1, R4, R5, the Gate
Protocol's update, the `phase4` writes, the task log-line) in a fence of its own, that every
`adlc phase` fence runs the installed CLI and says beside it that it does not run on reading,
that the event records (R2, R3, the lessons `select` calls) keep their fences, and that the
REQ-747 base-check fences are byte-identical to the ones before this change.

Each fence the text names is extracted from the real file and parsed by the real CLI's parser,
so a spelling the CLI does not accept fails here rather than in a pipeline (LESSON-019). Each
detector is shown to fire on a planted input (LESSON-404).
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ADLC_DIR = REPO_ROOT / "tools" / "adlc"
if str(ADLC_DIR) not in sys.path:
    sys.path.insert(0, str(ADLC_DIR))
import phase_cmd  # noqa: E402

PROCEED = REPO_ROOT / "proceed"
COMPANIONS = sorted(PROCEED.glob("*.md"))
FENCE_RE = re.compile(r"^[ \t]*```(?:sh|bash|shell)[ \t]*\n(.*?)^[ \t]*```", re.M | re.S)
CLI = 'command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase '

def fences(text):
    return [m.group(1) for m in FENCE_RE.finditer(text)]


def all_fences():
    return [(path.name, body) for path in COMPANIONS for body in fences(path.read_text())]


#: A boundary record's writer, spelled as the separate fences spelled it before REQ-748.
SEPARATE = {
    "R1": re.compile(r"emit-run-outcome\.sh\"? record-harness"),
    "R4": re.compile(r"emit-run-outcome\.sh\"? record-carry"),
    "R5": re.compile(r"emit-run-outcome\.sh\"? --state"),
    "task log-line": re.compile(r"adlc_lessons log-line"),
}


def separate_writes(body):
    return [name for name, rx in SEPARATE.items() if rx.search(body)]


def test_detector_fires_on_planted_fences():
    assert separate_writes('"$DELEGATE_TOOLS"/emit-run-outcome.sh record-harness --state x') == ["R1"]
    assert separate_writes('"$DELEGATE_TOOLS"/emit-run-outcome.sh record-carry --state x') == ["R4"]
    assert separate_writes('"$DELEGATE_TOOLS"/emit-run-outcome.sh --state "x" --terminal y') == ["R5"]
    assert separate_writes('adlc_lessons log-line --state x --key "tasks.T"') == ["task log-line"]
    # Benign: R2 and R3 are event records and must not be flagged.
    assert separate_writes('"$DELEGATE_TOOLS"/emit-run-outcome.sh record-validate --state x') == []
    assert separate_writes('"$DELEGATE_TOOLS"/emit-run-outcome.sh record-verify --state x') == []


def test_no_separate_boundary_writes():
    found = [(name, separate_writes(body)) for name, body in all_fences() if separate_writes(body)]
    assert found == [], found


def test_gate_protocol_names_its_writer():
    state = (PROCEED / "phases-state.md").read_text()
    assert "## The boundary call (REQ-748)" in state
    assert "The boundary call below makes this write; never edit the three keys by hand." in state
    assert "The `task-start` and `task-done` calls below make these writes." in state
    phase4 = (PROCEED / "phase-4-implementation.md").read_text()
    assert "Write `phase4.currentTask`" not in phase4
    assert "append the TASK-xxx ID to `phase4.completedTasks` and clear" not in phase4
    setup = (PROCEED / "phase-0-setup.md").read_text()
    assert "Update `pipeline-state.json` — add `0` to `completedPhases`" not in setup


def phase_fences():
    out = []
    for name, body in all_fences():
        for line in body.splitlines():
            if CLI in line:
                out.append((name, body, line))
    return out


def test_fence_runs_installed_cli():
    found = phase_fences()
    verbs = {line.split(CLI, 1)[1].split()[0] for _, _, line in found}
    assert verbs == {"start", "end", "task-start", "task-done", "carry", "terminal"}, verbs
    for name, body, _ in found:
        first = body.splitlines()[0].strip()
        assert first.startswith('ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"'), (name, first)
        # No partial is sourced: the CLI resolves every writer from its own root (BR-5).
        assert ". .adlc/partials" not in body and "DELEGATE_TOOLS" not in body, name


def _sample(token):
    samples = {"<phase-number>": "3", "<run-state>": "/x/run.json", "<state>": "/x/state.json",
               "<attempts>": "", "<run>": "fresh", "<TASK-xxx>": "TASK-901", "<failed>": "",
               "<merged|pr-ready|blocked|failed>": "blocked", "<solo|legacy>": "solo",
               "<token, or empty>": "", "<merge-sha>": "abc1234"}
    return samples.get(token, token)


def test_every_fence_parses():
    for name, _, line in phase_fences():
        argv = line.split(CLI, 1)[1]
        argv = re.sub(r"<[^>]+>", lambda m: _sample(m.group(0)), argv)
        tokens = [t.strip('"') for t in re.findall(r'"[^"]*"|\S+', argv)]
        opts = phase_cmd.parse(tokens)
        assert opts["verb"] in phase_cmd.VERBS, (name, line)


def test_fences_say_not_on_read():
    """The note sits in the prose between the previous fence and this one, so no fence
    borrows a neighbour's (LESSON-899)."""
    for name, body, line in phase_fences():
        text = (PROCEED / name).read_text()
        at = text.index(body)
        prior = text.rfind("```", 0, text.rfind("```", 0, at))
        before = " ".join(text[prior + 3 if prior >= 0 else 0:at].split())
        assert "does not run on reading this file" in before or \
               "do not run on reading this file" in before, (name, line)


def test_event_records_stay():
    bodies = "\n".join(body for _, body in all_fences())
    for kept in ("record-validate", "record-verify", "adlc_lessons select",
                 "tools/adlc/base_check.py"):
        assert kept in bodies, kept
    # No boundary call runs the base check (BR-3, AC-8).
    for _, body, _ in phase_fences():
        assert "base_check" not in body


def test_base_check_fences_unchanged():
    text = (PROCEED / "phases-base-check.md").read_text()
    digests = tuple(hashlib.sha256(b.encode()).hexdigest() for b in fences(text))
    expected = tuple(l.split()[0] for l in _BASELINE.strip().splitlines())
    assert digests == expected


#: Filled from main at REQ-748's start: `sha256sum` of each phases-base-check.md fence body.
_BASELINE = """
b41770edfb257f5a5aced211bcd4d289bd5ac9f276d85b0399bfdf3da24ce3a8
77de4033d8d4535050123fa7a64500d1d1e2fdba9253e04a4884a6313986f70a
e1a844afde6d5c922011d58adf525400dfefd091a676b0b25327a8af9dfe1010
6ab1f6a132d2e26303253a75ff0817d0105cc9a55d3b28c6b40636ab8771e82a
461a60db5c3ae3f443d0d177337be52ebb1ce0f23cd65f386bde3bacc2490a1a
"""


def test_each_call_names_the_copies_it_writes():
    """A call that writes a run-outcome or lessons record takes the primary-path copy
    explicitly; under --exec the runner binds `state` to it and `run_state` to the
    session's own file (exec_prompt._STATE_NOTE)."""
    for name, _, line in phase_fences():
        assert '--state "<run-state>"' in line, (name, line)
        verb = line.split(CLI, 1)[1].split()[0]
        if verb in ("end", "task-done", "carry", "terminal"):
            assert '--outcome-state "<state>"' in line, (name, line)
        else:
            assert "--outcome-state" not in line, (name, line)
