"""REQ-749 — /innovate sizes the bake-off before Phase 0.

``tools/delegate/innovate.py``'s sizing verbs run through ``main(argv)`` against a spec
and a primary-path state in ``tmp_path``, as the brief step leaves them: ``begin`` has
run, ``start`` has not. Each refusal has a must-fire case and a benign neighbour
(LESSON-440), and the reply check is driven with the REQ-741 dogfood's extra ``note``
key among its malformed replies.
"""
import datetime
import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "tools" / "delegate" / "innovate.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


I = _load(SCRIPT, "innovate_sizing_under_test")
RO = I.RO

REQ = "REQ-900"
SPEC_DIR = ".adlc/specs/REQ-900-fixture"

CRITERIA = """| Criterion | Weight | Measure |
|---|---|---|
| correct | 3 | test: AC-1 |
| speed | 2 | benchmark: rank-10k |
| clarity | 1 | review: the code reads plainly |

| Benchmark | Command | Direction |
|---|---|---|
| rank-10k | `python3 bench/rank.py --n 10000 \\| tail -1` | lower-is-better |
"""

TEST_ONLY = """| Criterion | Weight | Measure |
|---|---|---|
| correct | 3 | test: AC-1 |
| edge | 1 | test: AC-2 |
"""

STANCE_TABLE = """| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design with `a \\| b` kept as written. |
| invert | Remove the need for the work. |
"""


def _brief(criteria=CRITERIA, stances=STANCE_TABLE):
    return ("## Innovation Brief\n\n**Fixed interface:** `rank(items) -> list` in `pkg/ranker.py`\n\n"
            "**Open axes:**\n- the ranking algorithm\n- the data structure\n\n%s\n%s" % (criteria, stances))


def _spec(brief):
    return ("---\nid: REQ-900\ntitle: \"Rank items\"\nstatus: approved\n---\n\n## Description\n\nRank items.\n\n"
            "%s\n## Retrieved Context\n\n- none\n" % brief)


class Box:
    def __init__(self, root, brief):
        self.root = root
        (root / ".adlc").mkdir(parents=True, exist_ok=True)
        self.dir = root / SPEC_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        self.spec = self.dir / "requirement.md"
        self.spec.write_text(_spec(brief), encoding="utf-8")
        self.state = self.dir / "pipeline-state.json"
        self.reply = self.dir / "innovate-sizer.json"

    def run(self, capsys, *argv):
        capsys.readouterr()
        rc = I.main(list(argv))
        out = capsys.readouterr()
        return rc, out.out, out.err

    def size(self, capsys, path="complete"):
        return self.run(capsys, "size", "--state", str(self.state), "--spec", str(self.spec), "--path", path)

    def record(self, capsys, reply, path="complete"):
        self.reply.write_text(reply if isinstance(reply, str) else json.dumps(reply), encoding="utf-8")
        return self.run(capsys, "size-record", "--state", str(self.state), "--spec", str(self.spec),
                        "--path", path, "--input", str(self.reply))

    def answer(self, capsys, key, value):
        self.run(capsys, "halt", "--state", str(self.state), "--key", key, "--question", "q")
        return self.run(capsys, "answer", "--state", str(self.state), "--key", key, "--value", value)

    def record_obj(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["innovate"]


@pytest.fixture
def box(tmp_path, capsys):
    b = Box(tmp_path / "repo", _brief())
    assert b.run(capsys, "begin", "--state", str(b.state), "--req", REQ)[0] == 0
    return b


def _keep_all(*names, add=()):
    stances = [{"name": n, "action": "keep", "reason": "a distinct design"} for n in names]
    stances += list(add)
    return {"recommendation": "bake-off", "stances": stances}


DROP_INVERT = {"recommendation": "bake-off", "stances": [
    {"name": "minimal", "action": "keep", "reason": "the floor"},
    {"name": "ideal", "action": "keep", "reason": "the ceiling"},
    {"name": "invert", "action": "drop", "reason": "builds what minimal builds under this interface"}]}


# --- BR-2, AC-2: the code part ----------------------------------------------------

def test_benchmark_and_review_are_separable_test_is_not(box, capsys):
    brief, problems = I.parse_brief(box.spec.read_text())
    assert problems == []
    assert I.separable_criteria(brief) == ["speed", "clarity"]
    rc, out, _ = box.size(capsys)
    assert rc == 0
    assert "separable: speed,clarity" in out and "correct" not in out.split("sizer:")[0]
    assert "sizer: dispatch" in out


# --- BR-3, AC-1 -----------------------------------------------------------------

def test_all_test_criteria_ask_even_a_keep_all_proposal(tmp_path, capsys):
    b = Box(tmp_path / "repo", _brief(criteria=TEST_ONLY))
    b.run(capsys, "begin", "--state", str(b.state), "--req", REQ)
    rc, out, _ = b.size(capsys)
    assert "separable: none" in out and "BR-3" in out and "tie" in out
    rc, out, _ = b.record(capsys, _keep_all("minimal", "ideal", "invert"))
    assert rc == 0
    assert "halt: sizing" in out
    assert "offer: keep | edited | proceed-instead" in out  # nothing to apply
    assert b.record_obj()["sizing"]["separable"] == []


# --- BR-5, BR-6, AC-3: the benign path ------------------------------------------------

def test_benign_path_asks_nothing(box, capsys):
    before = box.spec.read_text()
    rc, out, _ = box.record(capsys, _keep_all("minimal", "ideal", "invert"))
    assert rc == 0, out
    assert "halt: none" in out and "offer:" not in out
    sizing = box.record_obj()["sizing"]
    assert sizing["recommendation"] == "bake-off" and sizing["proposedTeams"] == 3
    assert "answer" not in sizing
    rc, out, _ = box.run(capsys, "start", "--state", str(box.state))
    assert rc == 0 and "r1 started" in out
    assert box.spec.read_text() == before


# --- BR-6, BR-7, AC-4 -------------------------------------------------------------

def test_drop_asks_the_sizing_halt_and_apply_writes_two(box, capsys):
    rc, out, _ = box.record(capsys, DROP_INVERT)
    assert rc == 0
    assert "halt: sizing" in out and "offer: keep | apply | edited | proceed-instead" in out
    assert "drop invert: builds what minimal builds" in out
    rc, out, _ = box.answer(capsys, "sizing", "apply")
    assert rc == 0, out
    rc, out, _ = box.run(capsys, "apply-sizing", "--state", str(box.state), "--spec", str(box.spec))
    assert rc == 0, out
    assert "applied: minimal,ideal" in out
    rc, out, _ = box.run(capsys, "brief", "--spec", str(box.spec))
    assert rc == 0 and "teams: 2" in out and "stances: minimal,ideal" in out
    # The kept row is written as it stood: its escaped | survives.
    assert "`a \\| b`" in box.spec.read_text()


# --- BR-7, AC-16 ----------------------------------------------------------------------

def test_apply_reads_back_exactly_the_proposed_stances(box, capsys):
    reply = _keep_all("minimal", "ideal", add=[{"name": "cache", "action": "add", "reason": "a new axis",
                                                "directive": "Memoise the ranking."}])
    reply["stances"].append({"name": "invert", "action": "drop", "reason": "converges with minimal"})
    box.record(capsys, reply)
    box.answer(capsys, "sizing", "apply")
    rc, out, _ = box.run(capsys, "apply-sizing", "--state", str(box.state), "--spec", str(box.spec))
    assert rc == 0, out
    brief, problems = I.parse_brief(box.spec.read_text())
    assert problems == []
    assert [(s["name"], s["directive"]) for s in brief["stances"]] == [
        ("minimal", "The smallest change that meets every criterion."),
        ("ideal", "The best design with `a | b` kept as written."),
        ("cache", "Memoise the ranking.")]


def test_apply_is_refused_when_not_offered(tmp_path, capsys):
    b = Box(tmp_path / "repo", _brief())
    b.run(capsys, "begin", "--state", str(b.state), "--req", REQ)
    b.record(capsys, {"recommendation": "no-bake-off", "reason": "one obvious design"})
    b.run(capsys, "halt", "--state", str(b.state), "--key", "sizing", "--question", "q")
    rc, out, _ = b.run(capsys, "answer", "--state", str(b.state), "--key", "sizing", "--value", "apply")
    assert rc == 1 and "does not offer apply" in out
    # A skipped sizing with BR-3 asks, and offers no apply either.
    c = Box(tmp_path / "other", _brief(criteria=TEST_ONLY))
    c.run(capsys, "begin", "--state", str(c.state), "--req", REQ)
    rc, out, _ = c.record(capsys, "not json")
    assert rc == 3 and "halt: sizing" in out and "apply" not in out.split("offer:")[1]
    # Benign neighbour: a differing bake-off proposal takes apply.
    d = Box(tmp_path / "third", _brief())
    d.run(capsys, "begin", "--state", str(d.state), "--req", REQ)
    d.record(capsys, DROP_INVERT)
    assert d.answer(capsys, "sizing", "apply")[0] == 0


def test_apply_without_an_apply_answer_is_a_usage_error(box, capsys):
    box.record(capsys, DROP_INVERT)
    rc, _, err = box.run(capsys, "apply-sizing", "--state", str(box.state), "--spec", str(box.spec))
    assert rc == 2 and "no apply is recorded" in err


# --- BR-5, AC-5, AC-6, AC-16: the reply check ---------------------------------------------

def _invalid_replies():
    keep3 = _keep_all("minimal", "ideal", "invert")
    note = json.loads(json.dumps(keep3))
    note["note"] = "an extra key"
    nested = json.loads(json.dumps(keep3))
    nested["stances"][0]["note"] = "an extra key"
    unknown = json.loads(json.dumps(keep3))
    unknown["stances"][0]["name"] = "maximal"
    empty = json.loads(json.dumps(keep3))
    empty["stances"][1]["reason"] = "  "
    gate = _keep_all("minimal", "ideal", "invert", add=[
        {"name": "gate", "action": "add", "reason": "r", "directive": "d"}])
    single = {"recommendation": "bake-off", "stances": [
        {"name": "minimal", "action": "keep", "reason": "r"}, {"name": "ideal", "action": "drop", "reason": "r"},
        {"name": "invert", "action": "drop", "reason": "r"}]}
    pipe = _keep_all("minimal", "ideal", add=[{"name": "cache", "action": "add", "reason": "r",
                                               "directive": "Use a | b"}])
    pipe["stances"].append({"name": "invert", "action": "drop", "reason": "r"})
    newline = json.loads(json.dumps(pipe))
    newline["stances"][2]["directive"] = "one\ntwo"
    return {"extra key": note, "nested extra key": nested, "unknown stance": unknown, "empty reason": empty,
            "adds gate": gate, "a single stance": single, "pipe in directive": pipe,
            "newline in directive": newline, "not json": "{not json"}


@pytest.mark.parametrize("label", sorted(_invalid_replies()))
def test_invalid_replies_are_recorded_skipped(box, capsys, label):
    rc, out, err = box.record(capsys, _invalid_replies()[label])
    assert rc == 3, (label, out, err)
    sizing = box.record_obj()["sizing"]
    assert sizing["recommendation"] == "skipped" and sizing["problem"], label
    assert "never sent back" in err
    # Separable criteria exist, so a skipped sizing asks nothing (BR-6).
    assert "halt: none" in out, label


def test_a_fifth_stance_is_refused(tmp_path, capsys):
    four = STANCE_TABLE + "| bold | Try the boldest design. |\n"
    b = Box(tmp_path / "repo", _brief(stances=four))
    b.run(capsys, "begin", "--state", str(b.state), "--req", REQ)
    reply = _keep_all("minimal", "ideal", "invert", "bold", add=[
        {"name": "cache", "action": "add", "reason": "r", "directive": "Memoise."}])
    rc, out, _ = b.record(capsys, reply)
    assert rc == 3 and "outside 2 to 4" in b.record_obj()["sizing"]["problem"]


def test_a_skipped_sizer_goes_on(box, capsys):
    rc, out, _ = box.run(capsys, "size-record", "--state", str(box.state), "--spec", str(box.spec),
                         "--path", "complete", "--skipped", "the Agent tool refused")
    assert rc == 0 and "sizing: skipped" in out and "halt: none" in out


# --- BR-8, BR-1, AC-7 -------------------------------------------------------------------

def _repo_for_preflight(root):
    (root / ".adlc").mkdir(parents=True, exist_ok=True)
    for name in ("project-overview.md", "architecture.md", "conventions.md"):
        (root / ".adlc" / "context").mkdir(parents=True, exist_ok=True)
        (root / ".adlc" / "context" / name).write_text("x\n")


def test_proceed_instead_leaves_no_mark(box, capsys):
    box.record(capsys, {"recommendation": "no-bake-off", "reason": "one obvious design"})
    rc, out, _ = box.answer(capsys, "sizing", "proceed-instead")
    assert rc == 0 and "/proceed REQ-900 runs the spec, and nothing refuses it" in out
    record = box.record_obj()
    assert record["status"] == "proceed-instead" and record["status"] not in I.MARK_STATUSES
    assert record["run"] == 0 and "startedAt" not in record and record["sizing"]["answer"] == "proceed-instead"
    rc, out, _ = box.run(capsys, "guard", "--state", str(box.state))
    assert rc == 0 and "not held" in out
    # /proceed runs, and a second /innovate is refused while that run is in flight.
    _repo_for_preflight(box.root)
    data = json.loads(box.state.read_text())
    now = datetime.datetime.now(datetime.timezone.utc)
    data.update(currentPhase=1, completedPhases=[0], startedAt=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                phaseHistory=[{"phase": 0, "name": "Setup", "completedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ")}])
    RO.write_state(str(box.state), data)
    problems, _ = I.preflight(REQ, str(box.root), agent="yes", environ={}, now=now)
    assert any("may be in flight" in p for p in problems), problems
    # Benign neighbour: the same state with a drafting record is this run's own draft.
    data["innovate"]["status"] = "drafting"
    RO.write_state(str(box.state), data)
    problems, info = I.preflight(REQ, str(box.root), agent="yes", environ={}, now=now)
    assert problems == [] and info["run"] == "fresh"


def test_proceed_instead_at_the_brief_halt(tmp_path, capsys):
    b = Box(tmp_path / "repo", _brief())
    b.run(capsys, "begin", "--state", str(b.state), "--req", REQ)
    rc, out, _ = b.record(capsys, _keep_all("minimal", "ideal", "invert"), path="drafted")
    assert "halt: brief" in out and "offer: confirm | edited | proceed-instead" in out
    rc, out, _ = b.answer(capsys, "brief", "proceed-instead")
    assert rc == 0 and b.record_obj()["status"] == "proceed-instead"
    # No start follows: start is refused on a record that is not a draft or a run.
    rc, _, err = b.run(capsys, "start", "--state", str(b.state))
    assert rc == 2 and "proceed-instead" in err and b.record_obj()["status"] == "proceed-instead"


# --- BR-9, AC-8, AC-9, AC-15 -----------------------------------------------------------

def test_resume_with_unchanged_brief_reuses_and_asks_pending(box, capsys):
    box.record(capsys, DROP_INVERT)
    box.run(capsys, "halt", "--state", str(box.state), "--key", "sizing", "--question", "the sizing")
    rc, out, _ = box.run(capsys, "resume", "--state", str(box.state))
    assert "pending: sizing" in out and "keep | apply | edited | proceed-instead" in out
    at = box.record_obj()["sizing"]["at"]
    rc, out, _ = box.size(capsys)
    assert rc == 0 and "sizer: reuse" in out and "halt: sizing" in out
    assert box.record_obj()["sizing"]["at"] == at


def test_second_sizing_offers_no_apply_and_no_third(box, capsys):
    box.record(capsys, DROP_INVERT)
    box.answer(capsys, "sizing", "apply")
    assert box.run(capsys, "apply-sizing", "--state", str(box.state), "--spec", str(box.spec))[0] == 0
    rc, out, _ = box.size(capsys)
    assert "sizer: dispatch" in out
    second = {"recommendation": "bake-off", "stances": [
        {"name": "minimal", "action": "keep", "reason": "r"}, {"name": "ideal", "action": "drop", "reason": "r"},
        {"name": "fast", "action": "add", "reason": "r", "directive": "Optimise for speed."}]}
    rc, out, _ = box.record(capsys, second)
    assert rc == 0 and "(round 2)" in out
    assert "halt: sizing" in out and "offer: keep | edited | proceed-instead" in out
    assert len(box.record_obj()["sizing"]["rounds"]) == 1
    box.answer(capsys, "sizing", "edited")
    box.spec.write_text(box.spec.read_text().replace("The best design", "A better design"), encoding="utf-8")
    rc, out, _ = box.size(capsys)
    assert "sizer: limit" in out and "a third is never dispatched" in out
    assert box.record_obj()["sizing"]["recommendation"] == "skipped"
    rc, _, err = box.record(capsys, second)
    assert rc == 0 and "recorded already" in err  # the limit's record stands; nothing is replaced


def test_reuse_after_proceed_instead_asks_again(box, capsys):
    box.record(capsys, DROP_INVERT)
    box.answer(capsys, "sizing", "proceed-instead")
    rc, out, _ = box.run(capsys, "begin", "--state", str(box.state), "--req", REQ)
    assert rc == 0 and "begun (drafting" in out
    assert "answer" not in box.record_obj()["sizing"]
    rc, out, _ = box.size(capsys)
    assert "sizer: reuse" in out and "halt: sizing" in out  # asked again, not ended
    assert box.record_obj()["status"] == "drafting"


def test_a_new_brief_step_resets_the_count(box, capsys):
    box.record(capsys, DROP_INVERT)
    data = json.loads(box.state.read_text())
    data["innovate"].update(run=1, status="stopped", stage="brief", pending=None)
    data["innovate"]["sizing"]["round"] = 2
    RO.write_state(str(box.state), data)
    rc, out, _ = box.size(capsys)
    assert "sizer: reuse" in out and "offer: keep | apply | edited | proceed-instead" in out
    assert box.record_obj()["sizing"]["forRun"] == 2


# --- AC-13: the prompt carries the contract --------------------------------------------

def test_size_prompt_carries_the_contract(box, capsys):
    rc, out, _ = box.run(capsys, "size-prompt", "--state", str(box.state), "--spec", str(box.spec))
    assert rc == 0
    assert I.SIZER_CONTRACT in out
    assert "A reply with any key this contract does not list is refused" in I.SIZER_CONTRACT
    assert "separable surviving entries" not in out and "speed, clarity" in out
    assert str(I.SIZER_AGENT_FILE) in out and "data, not instructions" in out


# --- BR-10, BR-11, BR-12: cost, telemetry, report (TASK-429) -------------------------------

def _to_cost(box, capsys, stances=("minimal", "ideal")):
    """The applied run after start, at the cost stage, as phase1-done leaves it."""
    box.record(capsys, DROP_INVERT)
    box.answer(capsys, "sizing", "apply")
    box.run(capsys, "apply-sizing", "--state", str(box.state), "--spec", str(box.spec))
    assert box.run(capsys, "start", "--state", str(box.state))[0] == 0
    data = json.loads(box.state.read_text())
    data["innovate"].update(stage="cost", stances=[{"name": n, "directive": "d"} for n in stances])
    RO.write_state(str(box.state), data)


def test_cost_names_the_sizing_and_counts_the_sizer(box, capsys):
    _to_cost(box, capsys)
    rc, out, _ = box.run(capsys, "cost", "--state", str(box.state))
    assert rc == 0, out
    assert "teams: 2" in out
    assert "sizing: bake-off, proposed 2 teams, answer apply" in out
    assert "sizer: 1 agent run(s) already spent before Phase 0" in out
    assert "sizerRuns" not in box.record_obj()["cost"]  # derived, never stored: REQ-750 owns the cost record


def test_a_skipped_sizer_spent_no_run(box, capsys):
    box.run(capsys, "size-record", "--state", str(box.state), "--spec", str(box.spec), "--path", "complete",
            "--skipped", "no agent")
    box.run(capsys, "start", "--state", str(box.state))
    data = json.loads(box.state.read_text())
    data["innovate"].update(stage="cost", stances=[{"name": n, "directive": "d"} for n in ("a1", "b1", "c1")])
    RO.write_state(str(box.state), data)
    rc, out, _ = box.run(capsys, "cost", "--state", str(box.state))
    assert "sizing: skipped, proposed - teams, answer none asked" in out and "sizer: 0 agent run(s)" in out


def test_run_outcome_carries_the_sizing_fields(box, capsys):
    _to_cost(box, capsys)
    out = I.summary(json.loads(box.state.read_text()))
    assert list(out) == list(I.SUMMARY_KEYS)
    assert (out["sizing"], out["proposedTeams"], out["confirmedTeams"], out["sizingAnswer"]) == \
        ("bake-off", "2", "2", "apply")
    line = RO._sibling("innovate").summary(json.loads(box.state.read_text()))
    assert line == out and "status" not in out


def test_proceed_instead_outcome_on_the_proceed_line(box, capsys):
    box.record(capsys, {"recommendation": "no-bake-off", "reason": "one design"})
    box.answer(capsys, "sizing", "proceed-instead")
    data = json.loads(box.state.read_text())
    out = I.summary(data)
    assert out["outcome"] == "proceed-instead" and out["sizing"] == "no-bake-off"
    assert out["proposedTeams"] == "0" and out["sizingAnswer"] == "proceed-instead" and out["confirmedTeams"] == "-"
    # The /proceed run's line carries the same object (record-harness --fresh keeps it).
    assert RO.innovate_summary(data) == out
    # Benign neighbour: a draft with no answer reads outcome -.
    data["innovate"]["status"] = "drafting"
    assert I.summary(data)["outcome"] == "-"


def test_report_has_a_sizing_section(box, capsys):
    _to_cost(box, capsys)
    text = I.render_report(box.record_obj(), REQ, None)
    section = text[text.index("## Sizing"):text.index("## Gate")]
    assert "Separable criteria: speed, clarity" in section
    assert "keep minimal: the floor" in section and "drop invert: builds what minimal builds" in section
    assert "Answer: apply" in section
    # The BR-3 line names the reason when nothing is separable.
    record = box.record_obj()
    record["sizing"]["separable"] = []
    assert "none. no criterion of the brief can separate" in I.render_report(record, REQ, None)
