"""REQ-740 TASK-362 — `/proceed`'s Phase-1 skill text for the adversary's spec attack.

`tools/delegate/spec_attack.py` is tested where it lives (`tools/delegate/tests/
test_spec_attack.py`). These tests pin what only the skill text can get wrong: that Phase 1
runs the companion after `/validate` approves and before the spec is marked `approved`, that
the companion's fences, run in order, take a recorded reply through to `done` and resume
from every recorded stage without a second `record`, that the reply files are written with
the file tool, that the report is committed with the spec, that open questions are halt #2
with their own token while the Contract still counts five halts, that the second `/validate`
loop numbers its attempts on from the first, and that Phase 1 cannot end without the record.

Every fence is extracted from the real companion and run against the real CLI, on a real git
checkout, with recorded adversary and arbiter replies, never live ones (LESSON-019, AC-1's
note). Each detector the assertions lean on is shown to fire on a planted input (LESSON-404).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
CHECK = REPO_ROOT / "tools" / "lint-skills" / "check.py"
ADLC_DIR = REPO_ROOT / "tools" / "adlc"

_spec = importlib.util.spec_from_file_location("lint_check_adversary", CHECK)
_check = importlib.util.module_from_spec(_spec)
sys.modules["lint_check_adversary"] = _check
_spec.loader.exec_module(_check)

_sa_spec = importlib.util.spec_from_file_location(
    "spec_attack_skill_text", REPO_ROOT / "tools" / "delegate" / "spec_attack.py")
SA = importlib.util.module_from_spec(_sa_spec)
_sa_spec.loader.exec_module(SA)

if str(ADLC_DIR) not in sys.path:
    sys.path.insert(0, str(ADLC_DIR))
import exec_prompt as ep  # noqa: E402

COMPANION = "proceed/phases-adversary.md"
POINTER = "Read `proceed/phases-adversary.md` and follow it before you continue."
ROOT_LINE = _check.TOOLKIT_ROOT_LINE
TOOL = 'command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/spec_attack.py" '
SKIP = TOOL + "skip --state '<state>' --reason disabled-by-config"
RECORD = (TOOL + "record --state '<state>' --input '<adversary-reply>' --spec '<spec>' "
          "--worktree '<worktree>'")
PROPOSE = TOOL + "propose --state '<state>' --input '<adversary-dispositions>'"
SCOPE = TOOL + "scope --state '<state>'"
JUDGE = TOOL + "judge --state '<state>' --worktree '<worktree>' --input '<adversary-verdicts>'"
REPORT = TOOL + "report --state '<state>' --spec '<spec>'"
SETTLE = TOOL + "settle --state '<state>' --spec '<spec>' --worktree '<worktree>'"
ANSWER = TOOL + "answer --state '<state>'"
DONE = TOOL + "done --state '<state>'"
CHECK_FENCE = TOOL + "check --state '<state>'"
JUDGE_SUBAGENT = TOOL + "judge --state '<state>' --skipped subagent-mode"
JUDGE_NO_SUBAGENTS = TOOL + "judge --state '<state>' --skipped no-subagents"
FENCE_LAST_LINES = [SKIP, RECORD, PROPOSE, SCOPE, JUDGE, REPORT, SETTLE, ANSWER, DONE,
                    CHECK_FENCE, JUDGE_SUBAGENT, JUDGE_NO_SUBAGENTS]
#: The values the fences take. The three reply files are TASK-364's new exec placeholders.
VALUES = {"state", "worktree", "spec", "adversary-reply", "adversary-dispositions",
          "adversary-verdicts"}

SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
REPORT_REL = SPEC_DIR + "/adversary-report.md"
SPEC_TEXT = """---
id: REQ-900
---

## Business Rules

- [ ] BR-1: An operator may delete a record.
- [ ] BR-2: A deleted record is gone.

## Acceptance Criteria

- [ ] A delete removes the record.

## Open Questions

- [ ] Should a delete be undoable?
"""
#: A line of the spec at HEAD that exists (BR-1), which a refutation may cite.
SPEC_CITE = SPEC_REL + ":7"
QUESTION = "Nothing says whether a purge can be undone and that is a product choice."


# --- helpers ---------------------------------------------------------------------------

def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _between(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, start
    head = text.index(start)
    return text[head:text.index(end, head)]


def _fences(text: str) -> list[str]:
    """Bodies of the shell fences in ``text``, indentation dropped, in order."""
    out, body, inside = [], [], False
    for line in text.splitlines():
        stripped = line.strip()
        if not inside and re.fullmatch(r"```(sh|bash|shell)", stripped):
            inside, body = True, []
        elif inside and stripped == "```":
            inside = False
            out.append("\n".join(body))
        elif inside:
            body.append(stripped)
    return out


def _fence(last: str, text: str | None = None) -> str:
    text = _read(COMPANION) if text is None else text
    found = [f for f in _fences(text) if f.splitlines()[-1] == last]
    assert len(found) == 1, (last, len(found))
    return found[0]


def _section(heading: str, text: str | None = None) -> str:
    """One `## ` section of the companion, from its heading to the next."""
    text = _read(COMPANION) if text is None else text
    lines = text.split("\n")
    [start] = [i for i, ln in enumerate(lines) if ln.startswith(heading)]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    return "\n".join(lines[start:end])


def _phase1_steps() -> str:
    """Phase 1 of `proceed/phases-1-3-validation.md`, whose item numbers Phase 3 repeats."""
    return _between(_read("proceed/phases-1-3-validation.md"),
                    "### Phase 1: Validate the Requirement Spec", "### Phase 2:")


def _sq(value: str) -> str:
    """A value as one single-quoted shell literal (conventions.md, REQ-666 BR-1)."""
    return "'" + value.replace("'", "'\\''") + "'"


def _run_fence(body: str, values: dict, tmp_path: Path):
    """Run a fence as the model would: each ``'<name>'`` stub replaced by its value, under
    ``sh``, from a directory with no vendored partials, on this checkout."""
    for name, value in values.items():
        body = body.replace("'<%s>'" % name, _sq(str(value)))
    assert not re.search(r"'<[A-Za-z-]+>'", body), body
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    run_dir = tmp_path / "cwd"
    run_dir.mkdir(exist_ok=True)
    env = {"HOME": str(home), "USER": os.environ.get("USER", "adlc"),
           "LOGNAME": os.environ.get("LOGNAME", "adlc"), "PATH": os.environ["PATH"],
           "TMPDIR": str(tmp_path), "CLAUDE_PLUGIN_ROOT": str(REPO_ROOT),
           "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["sh", "-c", body], cwd=run_dir, env=env, capture_output=True,
                          text=True, timeout=120)


def _git(root: Path, *args: str) -> str:
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", HOME=str(root.parent))
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout


class Run:
    """One REQ's primary worktree with its spec committed, and the state file beside the
    spec, as a run has them. ``fence(last)`` runs the companion's fence that ends ``last``."""

    def __init__(self, tmp_path: Path, attempts: int = 1):
        self.tmp = tmp_path
        self.root = tmp_path / "wt"
        self.root.mkdir(parents=True)
        _git(self.root, "init", "-q")
        self.spec = self.root / SPEC_REL
        self.spec.parent.mkdir(parents=True)
        self.spec.write_text(SPEC_TEXT, encoding="utf-8")
        _git(self.root, "add", "--", SPEC_REL)
        _git(self.root, "commit", "-q", "-m", "spec")
        self.dir = self.spec.parent
        self.state = self.dir / "pipeline-state.json"
        self.state.write_text(json.dumps({
            "req": "REQ-900", "currentPhase": 1, "completedPhases": [0],
            "repos": {"wt": {"primary": True, "worktree": str(self.root), "touched": True}},
            "validateAttempts": {"phase1": attempts, "phase3": 0},
        }), encoding="utf-8")
        self.values = {"state": self.state, "worktree": self.root, "spec": self.spec,
                       "adversary-reply": self.dir / "adversary-reply.json",
                       "adversary-dispositions": self.dir / "adversary-dispositions.json",
                       "adversary-verdicts": self.dir / "adversary-verdicts.json"}

    def fence(self, last: str):
        return _run_fence(_fence(last), self.values, self.tmp)

    def ok(self, last: str):
        proc = self.fence(last)
        assert proc.returncode == 0, (last, proc.stdout, proc.stderr)
        return proc

    def write(self, key: str, value) -> None:
        """What the session's file tool writes: the value as it is, never through a shell."""
        text = value if isinstance(value, str) else json.dumps(value)
        Path(self.values[key]).write_text(text, encoding="utf-8")

    def data(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def record(self) -> dict | None:
        return self.data().get("specAttack")

    def edit_spec(self, old: str, new: str) -> None:
        text = self.spec.read_text(encoding="utf-8")
        assert text.count(old) == 1, old
        self.spec.write_text(text.replace(old, new), encoding="utf-8")

    def commit(self, *rels: str) -> None:
        """Stage exactly the named files, as Step 5 item 4 says, and commit them."""
        _git(self.root, "add", "--", *rels)
        _git(self.root, "commit", "-q", "-m", "docs(REQ-900): fix the spec")


def _finding(severity="major", location="BR-1", scenario="Nothing says who may delete.",
             confidence="high"):
    return {"severity": severity, "confidence": confidence, "location": location,
            "breakScenario": scenario, "refutationAttempt": "Looked for a permission rule; none."}


def _reply(*findings) -> dict:
    return {"verdict": "found problems" if findings else "could not find a problem",
            "findings": list(findings),
            "coverage": {"lensesRun": ["omissions"],
                         "lensesSkipped": [{"lens": "contradictory rules", "reason": "two rules"}],
                         "rules": [{"rule": "BR-1", "status": "attacked"},
                                   {"rule": "BR-2", "status": "attacked"},
                                   {"rule": "AC-1", "status": "not-attacked",
                                    "reason": "restates BR-2"}]}}


def _to_judged(run: Run, findings, proposals, verdicts=None) -> None:
    run.write("adversary-reply", _reply(*findings))
    run.ok(RECORD)
    run.write("adversary-dispositions", proposals)
    run.ok(PROPOSE)
    scope = json.loads(run.ok(SCOPE).stdout)
    if scope["findings"]:
        run.write("adversary-verdicts", verdicts)
        run.ok(JUDGE)
    assert run.record()["stage"] == "judged"


def _fix_and_settle(run: Run, old="BR-1: An operator may delete a record.",
                    new="BR-1: Only an admin may delete a record.", question_ref=None):
    """Step 5: fix the spec, write any open question tagged, render, commit both, settle."""
    if old is not None:
        run.edit_spec(old, new)
    if question_ref is not None:
        run.edit_spec("- [ ] Should a delete be undoable?\n",
                      "- [ ] Should a delete be undoable?\n- [ ] %s (adversary %s)\n"
                      % (QUESTION, question_ref))
    run.ok(REPORT)
    run.commit(SPEC_REL, REPORT_REL)
    return run.ok(SETTLE)


def _answer(run: Run) -> None:
    """Step 6 on resume: the answer replaces the tagged question in the spec, then `answer`."""
    run.edit_spec("- [ ] %s (adversary A1)\n" % QUESTION, "")
    run.edit_spec("- [ ] BR-2: A deleted record is gone.",
                  "- [ ] BR-2: A deleted record is gone.\n- [ ] BR-3: A purge cannot be undone.")
    run.commit(SPEC_REL)
    run.ok(ANSWER)


# --- the pointer, the order, and the fences ----------------------------------------------

def test_phase1_runs_attack_after_validate(tmp_path):
    """BR-1: Phase 1 sends the run to the companion when `/validate` returns APPROVED and
    before the spec is marked `approved`; the companion's fences, run in order on a recorded
    reply, take it to `done`. A refuted decline stands, an upheld one is fixed, a minor is
    deferred, and the binding check passes."""
    skill = _read("proceed/SKILL.md")
    assert len(skill.splitlines()) < _check.SKILL_LINE_BUDGET
    assert skill.count(POINTER) == 1
    phase1 = _between(skill, "### Phase 1: Validate the Requirement Spec", "### Phase 2:")
    assert phase1.index("APPROVED →") < phase1.index(POINTER) < phase1.index("NEEDS REVISION")
    assert ("APPROVED → on the full lane the adversary attacks the spec first (REQ-740), then "
            "mark `approved`, advance: " + POINTER) in _flat(phase1)
    assert "Phase 1 ends only when its `specAttack` record is `skipped` or at stage `done`." \
        in _flat(phase1)
    assert "spec_attack.py" not in "".join(_fences(skill)), "the fences live in the companion"
    steps = _phase1_steps()
    item2 = _between(steps, "2. If **APPROVED**", "3. If **NEEDS REVISION**")
    assert item2.index("`proceed/phases-adversary.md`") < item2.index(
        "set requirement status to `approved`")
    assert "Companion to `proceed/SKILL.md`" in _read(COMPANION)
    assert "**Full lane only:**" in _read(COMPANION)

    run = Run(tmp_path)
    run.write("adversary-reply", _reply(
        _finding("major", "BR-1", "Nothing says who may delete."),
        _finding("major", "BR-2", "Gone is not defined."),
        _finding("minor", "AC-1", "The criterion restates BR-2.", "low")))
    proc = run.ok(RECORD)
    assert proc.stdout.splitlines()[0] == "adversary: found problems, 3 findings"
    assert run.record()["stage"] == "attacked"
    run.write("adversary-dispositions", [
        {"ref": "A1", "disposition": "fixed", "note": "BR-1 names who may delete"},
        {"ref": "A2", "disposition": "declined", "note": "BR-2 at %s defines it" % SPEC_CITE},
        {"ref": "A3", "disposition": "deferred", "note": "wording only"}])
    run.ok(PROPOSE)
    scope = json.loads(run.ok(SCOPE).stdout)
    assert scope["mode"] == "spec" and [f["ref"] for f in scope["findings"]] == ["A2"]
    run.write("adversary-verdicts", {"verdicts": [{
        "ref": "A2", "verdict": "refuted", "severity": "Major", "evidence": [SPEC_CITE],
        "reason": "The rule at the cited line covers it."}], "observations": []})
    proc = run.ok(JUDGE)
    assert "A2 major BR-2: declined, refuted" in proc.stdout
    proc = _fix_and_settle(run)
    assert "stage fixed; the spec changed: validate it again, attempts numbered on from 1" \
        in proc.stdout
    assert run.ok(DONE).stdout.strip() == "spec attack: done"
    assert run.ok(CHECK_FENCE).stdout.strip() == "spec attack findings: none outstanding"
    record = run.record()
    assert record["stage"] == "done"
    assert [(f["ref"], f["disposition"]) for f in record["findings"]] == [
        ("A1", "fixed"), ("A2", "declined"), ("A3", "deferred")]


def test_every_fence_says_when_it_runs():
    """LESSON-899: no fence runs on reading the file; each says beside it that it does not
    and what it needs first, starts with the root line, ends with its one call, and takes
    only the companion's values."""
    text = _read(COMPANION)
    assert "**No fence here runs on reading this file.**" in text
    fences = _fences(text)
    assert [f.splitlines()[-1] for f in fences] == FENCE_LAST_LINES
    assert all(f.splitlines()[0] == ROOT_LINE and len(f.splitlines()) == 2 for f in fences)
    used = {m for f in fences for m in re.findall(r"'<([A-Za-z-]+)>'", f)}
    assert used == VALUES
    for name in VALUES:
        assert "- `<%s>` —" % name in text, name
    blocks = re.split(r"```sh\n.*?```", text, flags=re.S)
    missing = [n for n, before in enumerate(blocks[:-1], start=1)
               if "does not run on reading this file" not in _flat(before[-600:])
               or not re.search(r"(?i)\bit needs\b", _flat(before[-600:]))]
    assert missing == []
    # Must fire: the record fence with its sentence removed is named.
    planted = text.replace("5. **Record it.** This fence does not run on reading this file.",
                           "5. **Record it.**", 1)
    assert planted != text
    blocks = re.split(r"```sh\n.*?```", planted, flags=re.S)
    assert [n for n, before in enumerate(blocks[:-1], start=1)
            if "does not run on reading this file" not in _flat(before[-600:])] == [2]


# --- BR-2 / AC-9: resume from each recorded stage ---------------------------------------

def _table_rows() -> dict[str, str]:
    """The resume table, `stage` -> where a resume goes, read from the companion."""
    rows = {}
    for line in _section("## On a resume").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0].startswith("stage "):
            for stage in re.findall(r"`([a-z]+)`", cells[0]):
                rows[stage] = cells[1]
    return rows


@pytest.mark.parametrize("stage", ["attacked", "proposed", "judged", "questions", "answered",
                                   "fixed"])
def test_resume_from_each_stage(tmp_path, stage):
    """BR-2 / AC-9: the resume table names a step for every stage `spec_attack.py` records;
    a run stopped at that stage and resumed there runs the next step and reaches `done`,
    and a `record` run again prints the recorded findings and writes nothing, so the
    adversary is never dispatched a second time."""
    rows = _table_rows()
    assert set(rows) == set(SA.STAGES)
    for recorded, where in (("attacked", "Step 3"), ("proposed", "Step 4"),
                            ("judged", "Step 5"), ("questions", "Step 6"),
                            ("fixed", "Step 7"), ("answered", "Step 7"), ("done", "Phase 1")):
        assert rows[recorded].startswith(where), (recorded, rows[recorded])
    flat = _flat(_section("## On a resume"))
    assert "never from whether a reply, dispositions or verdicts file exists (LESSON-719)" in flat
    assert "the adversary is never dispatched a second time for this REQ" in flat

    run = Run(tmp_path)
    question = stage in ("questions", "answered")
    findings = [_finding("major", "BR-1", QUESTION if question else "Nothing says who may.")]
    proposals = [{"ref": "A1", "disposition": "open-question" if question else "fixed",
                  "note": "the operator decides" if question else "BR-1"}]
    run.write("adversary-reply", _reply(*findings))
    run.ok(RECORD)
    steps = []
    if stage != "attacked":
        run.write("adversary-dispositions", proposals)
        run.ok(PROPOSE)
    if stage not in ("attacked", "proposed"):
        run.ok(SCOPE)
    if stage in ("questions", "answered", "fixed"):
        _fix_and_settle(run, None if question else "BR-1: An operator may delete a record.",
                        "BR-1: Only an admin may delete a record.",
                        question_ref="A1" if question else None)
    if stage == "answered":
        _answer(run)
    assert run.record()["stage"] == stage

    # The resume: `record` again changes nothing (no second attack is applied).
    run.write("adversary-reply", _reply(_finding("critical", "BR-2", "A different attack.")))
    before = run.state.read_bytes()
    proc = run.fence(RECORD)
    assert proc.returncode == 0, proc.stderr
    assert "already recorded" in proc.stderr
    assert run.state.read_bytes() == before

    # The next step from the table, then on to `done`.
    if stage == "attacked":
        run.write("adversary-dispositions", proposals)
        run.ok(PROPOSE)
        stage = "proposed"
    if stage == "proposed":
        assert json.loads(run.ok(SCOPE).stdout) == {"findings": []}
        stage = "judged"
    if stage == "judged":
        _fix_and_settle(run)
    if stage == "questions":
        assert run.fence(DONE).returncode == 2, "an unanswered question never ends Phase 1"
        _answer(run)
    run.ok(DONE)
    run.ok(CHECK_FENCE)
    assert run.record()["stage"] == "done"
    assert [f["breakScenario"] for f in run.record()["findings"]] == [findings[0]["breakScenario"]]


# --- BR-5 / ADR-8 ------------------------------------------------------------------------

ITEM_TWO = ("the adversary's open questions in Phase 1", "R5 token `adversary-questions`",
            "`proceed/phases-adversary.md` \"Step 6\"",
            "A `/sprint` runner or an exec run has no operator: it ends `blocked` with the "
            "Phase-1 questions")


def _contract(text: str) -> str:
    start = text.index("## Autonomous Execution Contract\n")
    return text[start:text.index("\n## Ethos\n", start)]


def _item_two_missing(contract: str) -> list[str]:
    [second] = [ln for ln in contract.splitlines() if ln.startswith("2. **")]
    return [words for words in ITEM_TWO if words not in second]


def test_contract_item_two_names_phase1_questions():
    """BR-5 / ADR-8: the adversary's open questions are halt #2, extended in place: the
    Contract still says exactly five and lists items 1 to 5; R5 lists the token and the
    run-outcome enum accepts it; the companion halts a solo run and blocks the unattended
    engines, with the questions verbatim."""
    contract = _contract(_read("proceed/SKILL.md"))
    assert contract.count("exactly **five** legitimate halt points") == 1
    assert re.findall(r"^(\d)\. \*\*", contract, re.M) == ["1", "2", "3", "4", "5"]
    assert _item_two_missing(contract) == []
    [second] = [ln for ln in contract.splitlines() if ln.startswith("2. **")]
    assert second.startswith("2. **Reflector surfaces user-facing questions** (Phase 5, Step C "
                             "item 4)")
    assert "on the lite lane a non-empty `questions:` section from `lite-reviewer`" in second
    telemetry = _flat(_read("proceed/phases-telemetry.md"))
    assert "`adversary-questions` (#2, the adversary's open questions in Phase 1" in telemetry
    sys.path.insert(0, str(REPO_ROOT / "tools" / "delegate"))
    try:
        import run_outcome  # noqa: E402
    finally:
        sys.path.pop(0)
    assert "adversary-questions" in run_outcome.BLOCKED_REASONS
    step6 = _flat(_section("## Step 6"))
    for words in ("**A solo run** stops at legitimate halt #2 (BR-5)",
                  "each one's break scenario verbatim",
                  "`blocked`, `adversary-questions`",
                  "**In subagent mode** (a `/sprint` runner) and **in an exec run** there is "
                  "no operator: end `blocked` with the questions",
                  "Leave `currentPhase` at `1`"):
        assert words in step6, words
    step5 = _flat(_section("## Step 5"))
    assert "the break scenario copied verbatim from `<adversary-reply>`" in step5
    assert "`- [ ] <break scenario> (adversary A<n>)`" in step5
    # Must fire: an item 2 without the Phase-1 questions, or a sixth item, is caught.
    planted = contract.replace("or the adversary's open questions in Phase 1", "or", 1)
    assert planted != contract and _item_two_missing(planted) == [ITEM_TWO[0]]
    six = contract.replace("\nBefore you stop at any of the five",
                           "\n6. **The adversary asks** — wait.\n\nBefore you stop at any of the five")
    assert re.findall(r"^(\d)\. \*\*", six, re.M) == ["1", "2", "3", "4", "5", "6"]


# --- BR-6 / AC-5 -------------------------------------------------------------------------

def _r2(n: int) -> str:
    """Telemetry's R2 fence with the phase and attempt filled in, as the model fills them."""
    telemetry = _read("proceed/phases-telemetry.md")
    [fence] = [f for f in _fences(telemetry) if "record-validate" in f]
    return fence.replace("<1|3>", "1").replace("<n>", str(n)).replace('"<state>"', "'<state>'")


def test_revalidation_numbers_continue(tmp_path):
    """BR-6 / AC-5: a spec that used three `/validate` attempts before the attack and whose
    fix pass changed it gets up to three more, numbered 4 to 6 in R2, in a loop of its own
    whose third failure is halt #1; an unchanged spec is not validated again."""
    step7 = _flat(_section("## Step 7"))
    for words in ("`/validate` runs again in a new loop of up to three attempts (BR-6)",
                  "The loop does not inherit the attempts the spec used before the attack",
                  "its numbers never repeat theirs",
                  "on from `validateAttempts.phase1` as `settle` or `answer` printed it "
                  "(`revalidateFrom` in the record)",
                  "After three attempts before the attack, the new loop's are 4, 5 and 6.",
                  "`--phase 1 --attempt <n>`",
                  "When the third attempt of this loop fails, that is legitimate halt #1",
                  "(R5, `blocked`, `validation-exhausted`)",
                  "The adversary does not attack the fixed spec a second time.",
                  "When `specChanged` is `false`, `/validate` does not run again",
                  "run that attempt again under its own number (R2 counts it once)"):
        assert words in step7, words
    item3 = _flat(_between(_phase1_steps(), "3. If **NEEDS REVISION**", "**End-of-phase log**"))
    assert ("A spec the attack's fix pass changed goes through a second loop of up to 3 "
            "attempts, numbered on from the first loop's") in item3
    assert "its third failure is the same halt" in item3

    run = Run(tmp_path, attempts=3)
    _to_judged(run, [_finding()], [{"ref": "A1", "disposition": "fixed", "note": "BR-1"}])
    proc = _fix_and_settle(run)
    assert "attempts numbered on from 3" in proc.stdout
    assert (run.record()["specChanged"], run.record()["revalidateFrom"]) == (True, 3)
    assert SA.summary(run.data())["revalidations"] == "0"
    for n in (4, 5, 6):
        proc = _run_fence(_r2(n), {"state": run.state}, tmp_path)
        assert proc.returncode == 0, proc.stderr
        assert "validateAttempts: phase1=%d" % n in proc.stdout
    assert SA.summary(run.data())["revalidations"] == "3"
    # The numbers never repeat: running attempt 5 again (a resume) counts nothing twice.
    _run_fence(_r2(5), {"state": run.state}, tmp_path)
    assert run.data()["validateAttempts"]["phase1"] == 6


# --- BR-8 / ADR-7 ------------------------------------------------------------------------

def test_config_off_records_skip(tmp_path):
    """BR-8 / ADR-7: the switch is read with the file tool, only the literal `false` turns
    the attack off, and the skip fence records `skipped` / `disabled-by-config`, after which
    Phase 1 ends through `done` and `check`. A skip never replaces an attack that ran."""
    step1 = _flat(_section("## Step 1"))
    for words in ("with your file tool, never with a shell YAML parse (BR-8)",
                  "**The literal value `false`** turns the attack off",
                  "**Anything else** runs the attack: the file, the key or its parents absent, "
                  "`true`, or any other value",
                  "a typo would then skip the attack silently (ADR-7)", "go to Step 8"):
        assert words in step1, words
    assert not [f for f in _fences(_read(COMPANION)) if "config.yml" in f], \
        "the config is never read by a fence"

    run = Run(tmp_path)
    proc = run.ok(SKIP)
    assert proc.stderr.splitlines() == ["/proceed: spec attack skipped: disabled-by-config"]
    assert run.record()["status"] == "skipped"
    assert run.record()["skipReason"] == "disabled-by-config"
    before = run.state.read_bytes()
    assert run.ok(SKIP) and run.state.read_bytes() == before, "one recorded reason"
    assert run.ok(DONE).stdout.strip() == "spec attack: skipped (disabled-by-config); nothing to finish"
    assert run.ok(CHECK_FENCE).returncode == 0
    assert _table_rows() and "| `status: skipped` (any reason) | Step 8 |" in _read(COMPANION)

    # Must fire: a skip on an attack that ran is refused, and the record stands.
    ran = Run(tmp_path / "ran")
    ran.write("adversary-reply", _reply())
    ran.ok(RECORD)
    before = ran.state.read_bytes()
    proc = ran.fence(SKIP)
    assert proc.returncode == 2 and "a skip never replaces it" in proc.stderr
    assert ran.state.read_bytes() == before


# --- BR-9 --------------------------------------------------------------------------------

def test_phase1_end_requires_check(tmp_path):
    """BR-9: the Gate Protocol ends Phase 1 only on a record that is `skipped` or at `done`
    and a `check` that exits 0; `done` refuses with no record or mid-attack, and `check`
    refuses a decline the arbiter did not refute."""
    state_doc = _flat(_read("proceed/phases-state.md"))
    rule = ("9. **Phase 1 ends on the spec attack's record (REQ-740)**: on the full lane, do "
            "not append `1` to `completedPhases` until `specAttack` is `skipped` or at stage "
            "`done` and the attack's binding check exits 0")
    assert rule in state_doc
    assert state_doc.index("8. **On completion**") < state_doc.index(rule)
    for words in ("`specAttack` is optional and additive (REQ-740)",
                  "Absent means the attack was not recorded",
                  "a resume deciding from `stage` and never from whether a reply file exists",
                  "`record-harness --fresh` clears `specAttack`"):
        assert words in state_doc, words
    for key in ("status", "skipReason", "stage", "spec", "base", "verdict", "findings",
                "coverage", "specChanged", "revalidateFrom", "lensesRun", "lensesSkipped"):
        assert re.search(r"[{,] %s[,: ]" % key, state_doc), key
    telemetry = _flat(_read("proceed/phases-telemetry.md"))
    assert "`crossFamilyReview`, `arbiter` and `specAttack` an earlier run" in telemetry
    step8 = _section("## Step 8")
    assert step8.index(DONE) < step8.index(CHECK_FENCE)
    flat8 = _flat(step8)
    for words in ("Phase 1 ends only when the record is `skipped` or at stage `done`, and "
                  "`check` exits 0", "Phase 1 cannot end (BR-9)", "That is never a pass",
                  "return to Phase 1, mark the spec `approved` and advance"):
        assert words in flat8, words

    run = Run(tmp_path)
    proc = run.fence(DONE)
    assert proc.returncode == 2 and "Phase 1 cannot end without one (BR-9)" in proc.stderr
    run.write("adversary-reply", _reply(_finding()))
    run.ok(RECORD)
    assert run.fence(DONE).returncode == 2, "an attack mid-way never ends Phase 1"
    run.write("adversary-dispositions", [{"ref": "A1", "disposition": "fixed", "note": "BR-1"}])
    run.ok(PROPOSE)
    run.ok(SCOPE)
    _fix_and_settle(run)
    # Must fire: a decline written into the record by hand, with no refutation, binds nothing.
    data = run.data()
    data["specAttack"]["findings"][0].update(disposition="declined", note="not real")
    run.state.write_text(json.dumps(data), encoding="utf-8")
    proc = run.fence(DONE)
    assert proc.returncode == 1 and "declined without an arbiter refutation" in proc.stdout
    assert run.record()["stage"] == "fixed"
    proc = run.fence(CHECK_FENCE)
    assert proc.returncode == 1 and "declined without an arbiter refutation" in proc.stdout
    # A state file that cannot be read is never a pass.
    proc = _run_fence(_fence(CHECK_FENCE), {"state": tmp_path / "missing.json"}, tmp_path)
    assert proc.returncode == 2


# --- BR-10 -------------------------------------------------------------------------------

def test_report_committed_with_spec(tmp_path):
    """BR-10: the report is rendered by the fence beside the spec, never by hand, committed
    with the spec fixes (and alone when nothing changed), and `settle` refuses until it is
    at `HEAD`; the reply files are never committed."""
    step5 = _section("## Step 5")
    assert step5.index(REPORT) < step5.index("**Commit the spec and the report together**") \
        < step5.index(SETTLE)
    flat = _flat(step5)
    for words in ("Never write or edit the report by hand (BR-10)",
                  "replacing a report a manual `/adversary` run left there",
                  "stage exactly `<spec>` and the `adversary-report.md` beside it, never the "
                  "JSON files",
                  "With no spec edit the commit holds the report alone, and it is still made"):
        assert words in flat, words
    assert "never stage or commit them" in _flat(_read(COMPANION))

    run = Run(tmp_path)
    _to_judged(run, [_finding()], [{"ref": "A1", "disposition": "fixed", "note": "BR-1"}])
    run.edit_spec("BR-1: An operator may delete a record.", "BR-1: Only an admin may delete.")
    proc = run.ok(REPORT)
    report = run.dir / "adversary-report.md"
    assert proc.stdout.strip() == "adversary report: %s" % report
    assert report.read_text(encoding="utf-8").startswith("# Adversary report\n")
    # Must fire: the spec committed without the report does not settle.
    run.commit(SPEC_REL)
    proc = run.fence(SETTLE)
    assert proc.returncode == 1 and "is not the report rendered from this record" in proc.stdout
    assert run.record()["stage"] == "judged"
    run.commit(REPORT_REL)
    run.ok(SETTLE)
    tracked = _git(run.root, "ls-files").split()
    assert SPEC_REL in tracked and REPORT_REL in tracked
    assert not [p for p in tracked if p.endswith(".json")]


# --- BR-14 / ADR-2 -----------------------------------------------------------------------

def test_session_writes_reply_with_file_tool(tmp_path):
    """BR-14 / ADR-2: the adversary writes nothing; the session writes each reply as it is
    to its file with the file tool, never through a heredoc, and Python reads it with
    `--input`. A reply that does not parse is recorded `invalid-output`, once."""
    text = _read(COMPANION)
    assert all("<<" not in f for f in _fences(text)), "no fence reads a here-document"
    item4 = _flat(_between(_section("## Step 2"), "4. **Write the reply", "5. **Record it.**"))
    for words in ("to `<adversary-reply>`** with your file tool",
                  "Do not trim it, repair its JSON or quote it",
                  "Never pass the reply through a heredoc or any other shell text"):
        assert words in item4, words
    step2 = _flat(_section("## Step 2"))
    for words in ("Edit nothing and write no file.",
                  "An inline attack is read-only too: write nothing while you attack, the spec "
                  "included", "**The inline arm applies to the adversary (BR-13).**"):
        assert words in step2, words
    assert ("Write them with your file tool to `<adversary-dispositions>`"
            in _flat(_section("## Step 3")))
    assert "to `<adversary-verdicts>`** with your file tool" in _flat(_section("## Step 4"))
    assert "The adversary writes no file, the spec included (BR-14)" in _flat(text)

    run = Run(tmp_path)
    run.write("adversary-reply", "The spec looks fine to me.")
    before = _git(run.root, "status", "--porcelain", "--", SPEC_REL)
    proc = run.fence(RECORD)
    assert proc.returncode == 3
    assert proc.stderr.splitlines() == ["/proceed: spec attack skipped: invalid-output"]
    assert run.record()["skipReason"] == "invalid-output"
    run.write("adversary-reply", _reply(_finding()))
    proc = run.fence(RECORD)
    assert proc.returncode == 3, "never a second attack to get a reply that parses"
    assert run.record()["skipReason"] == "invalid-output"
    assert _git(run.root, "status", "--porcelain", "--", SPEC_REL) == before
    run.ok(DONE)
    run.ok(CHECK_FENCE)

    # A reply in a code fence, as an agent may send it, is read as it is.
    fenced = Run(tmp_path / "fenced")
    fenced.write("adversary-reply", "```json\n%s\n```\n" % json.dumps(_reply(_finding())))
    assert fenced.ok(RECORD).stdout.startswith("adversary: found problems, 1 finding\n")


# --- AC-6 / AC-2 -------------------------------------------------------------------------

def test_no_open_question_no_halt(tmp_path):
    """AC-6's benign side, and AC-2: with no `open-question` finding the attack settles at
    `fixed` and Phase 1 ends without a halt or an answer; a `could not find a problem`
    verdict edits nothing and runs no second `/validate`. With one, `settle` stops at
    `questions` and Phase 1 cannot end until it is answered."""
    step5 = _flat(_section("## Step 5"))
    assert ("Stage `questions` goes to Step 6; stage `fixed` goes to Step 7 when the spec "
            "changed, else to Step 8") in step5
    assert "An `open-question` finding is a decision the spec cannot make without the operator." \
        in _flat(_section("## Step 6"))

    clean = Run(tmp_path / "clean")
    _to_judged(clean, [], [])
    proc = _fix_and_settle(clean, old=None)
    assert proc.stdout.strip() == "spec attack: stage fixed; the spec is unchanged"
    assert clean.record()["specChanged"] is False and "revalidateFrom" not in clean.record()
    assert _git(clean.root, "diff", "HEAD~1", "--name-only").split() == [REPORT_REL]
    assert clean.fence(ANSWER).returncode == 2, "there is nothing to answer"
    clean.ok(DONE)
    clean.ok(CHECK_FENCE)
    assert clean.data()["validateAttempts"]["phase1"] == 1
    assert SA.summary(clean.data())["openQuestions"] == "0"

    asked = Run(tmp_path / "asked")
    _to_judged(asked, [_finding("major", "BR-1", QUESTION)],
               [{"ref": "A1", "disposition": "open-question", "note": "the operator decides"}])
    proc = _fix_and_settle(asked, old=None, question_ref="A1")
    assert "stage questions" in proc.stdout
    assert "open question A1 major BR-1: %s" % QUESTION in proc.stdout
    assert asked.fence(DONE).returncode == 2
    assert asked.fence(CHECK_FENCE).returncode == 1
    _answer(asked)
    asked.ok(DONE)
    assert asked.record()["stage"] == "done"
    # Must fire: an open question with no tagged item in the spec does not settle.
    untagged = Run(tmp_path / "untagged")
    _to_judged(untagged, [_finding("major", "BR-1", QUESTION)],
               [{"ref": "A1", "disposition": "open-question", "note": "the operator decides"}])
    untagged.ok(REPORT)
    untagged.commit(REPORT_REL)
    proc = untagged.fence(SETTLE)
    assert proc.returncode == 1 and "no item tagged (adversary A1)" in proc.stdout


# --- subagent mode and a harness with no subagents --------------------------------------

@pytest.mark.parametrize("last,reason", [(JUDGE_SUBAGENT, "subagent-mode"),
                                         (JUDGE_NO_SUBAGENTS, "no-subagents")])
def test_skipped_arbiter_fixes_every_proposed_decline(tmp_path, last, reason):
    """BR-4: where the arbiter cannot run, a proposed decline of a `major` finding becomes
    `fixed`, the run does not halt, and the inline arm never judges the declines."""
    step4 = _flat(_section("## Step 4"))
    for words in ("**For the arbiter, the paragraph's inline arm never applies**",
                  "do not judge your own declines",
                  "In subagent mode and in an exec run there is no operator: fix the finding "
                  "and continue."):
        assert words in step4, words
    run = Run(tmp_path)
    run.write("adversary-reply", _reply(_finding()))
    run.ok(RECORD)
    run.write("adversary-dispositions",
              [{"ref": "A1", "disposition": "declined", "note": "BR-1 covers it"}])
    run.ok(PROPOSE)
    assert json.loads(run.ok(SCOPE).stdout)["findings"]
    proc = run.ok(last)
    assert "fixed, the decline did not stand (the arbiter was skipped: %s)" % reason in proc.stdout
    [finding] = run.record()["findings"]
    assert (finding["disposition"], finding["proposed"]) == ("fixed", "declined")
    _fix_and_settle(run)
    run.ok(DONE)
    run.ok(CHECK_FENCE)


# --- the exec build is untouched ---------------------------------------------------------

def test_exec_anchors_and_fences_unchanged():
    """No fence is added to `proceed/SKILL.md`, to `phases-telemetry.md` before R3, or to the
    validation and state companions; every `exec_prompt` anchor in these files still matches
    exactly once."""
    telemetry = _read("proceed/phases-telemetry.md")
    assert len(_fences(telemetry[:telemetry.index("**R3 — the Phase-5 findings**")])) == 2
    for rel in ("proceed/SKILL.md", "proceed/phases-telemetry.md",
                "proceed/phases-1-3-validation.md", "proceed/phases-state.md"):
        assert "spec_attack.py" not in "".join(_fences(_read(rel))), rel
    for rel, pairs in (("proceed/SKILL.md", ep._SKILL_PAIRS),
                       ("proceed/phases-state.md", ep._STATE_PAIRS),
                       ("proceed/phases-telemetry.md", ep._TELEMETRY_PAIRS),
                       ("proceed/phases-1-3-validation.md", ep._VALIDATION_PAIRS)):
        ep.rewrite(_read(rel), rel, pairs)
