#!/usr/bin/env python3
"""spec_attack.py — what the Phase-1 adversary attack on a spec may do, decided by code (REQ-740).

After ``/validate`` approves a spec, the ``adversary`` agent attacks it with the
spec lens and returns findings. Everything about that attack with a right answer
lives here (architecture "``tools/delegate/spec_attack.py``", ADR-1, ADR-3,
ADR-4): the closed vocabularies, the ``specAttack`` record and its stages, the
reply's shape, which dispositions a finding may take, whether a decline stands,
the binding check, and the report and PR section rendered from the record. The
agent writes no file and never touches state (BR-14).

Every subcommand takes ``--state <pipeline-state.json>``.

    skip --reason disabled-by-config|lite-lane|invalid-output
        Record ``{status: skipped, skipReason, at}`` with one stderr line.
        Idempotent: a skip already recorded keeps its one reason. Exit 2 when a
        ``ran`` record exists: a skip never replaces an attack.
    reset --reason lite-lane
        The escalation path (BR-7): remove the record only when it is
        ``skipped`` / ``lite-lane``, so the attack runs on re-entry. A no-op for
        any other record.
    record --input FILE --spec SPEC --worktree W
        Validate the adversary's reply (read from FILE, never stdin), give each
        finding a ref (``A1``... in reply order) and record ``status: ran``, stage
        ``attacked``, ``spec`` (its path in the worktree), ``base`` (the SHA-256
        of the spec's bytes at ``HEAD``), the verdict, the findings and the
        coverage; then print one line per finding. Exit 2 when the spec on disk
        differs from ``HEAD``: the arbiter judges the committed spec. A reply that
        does not parse or fails the shape records ``skipped`` / ``invalid-output``
        and exits 3 (ADR-3). A second ``record`` prints the recorded findings
        again and writes nothing (BR-2).
    propose --input FILE
        Check the session's ``[{ref, disposition, note}]`` (BR-3): every finding
        exactly once, a disposition from :data:`DISPOSITIONS`, no ``critical`` or
        ``major`` finding ``deferred``, no ``minor`` finding ``declined`` (only
        the arbiter can let a decline stand, and it judges only critical and
        major ones), and a note on everything but ``fixed``. Exit 1 with one line
        per problem, writing nothing; otherwise record them, stage ``proposed``.
    scope
        Print the arbiter's spec-mode scope, ``{"mode": "spec", "findings":
        [{ref, file, severity, location, breakScenario, proposedDecline}]}``:
        every proposed decline (all are critical or major). ``severity`` is
        capitalised, as the arbiter expects. An empty scope records stage
        ``judged`` and prints ``{"findings": []}``.
    judge --worktree W --input FILE | judge --skipped REASON
        Apply the arbiter's verdicts (BR-4). A decline stands only on one
        ``refuted`` verdict whose every evidence entry checks out at ``HEAD``
        (``arbiter.EvidenceChecker``), judged on the spec the adversary attacked:
        exit 2 when the spec at ``HEAD`` is no longer ``base``. Anything else (an
        ``upheld``, ``downgraded`` or ``cannot-decide`` verdict, failed evidence,
        no verdict or two, a reply that fails the shape, or ``--skipped
        subagent-mode|no-subagents|invalid-output``) makes the finding ``fixed``
        with ``proposed: declined`` and ``rejected`` saying why. Records stage
        ``judged``; a reply that fails the shape exits 3. A second ``judge``
        prints the recorded outcome again and writes nothing.
    settle --spec SPEC --worktree W
        After the fix pass, with the spec and the report committed: exit 2 when
        the spec on disk differs from ``HEAD``; exit 1 when ``adversary-report.md``
        at ``HEAD`` is not the report rendered from this record, or when the
        spec's ``## Open Questions`` at ``HEAD`` has no item tagged ``(adversary
        A<n>)`` for an ``open-question`` finding (the tag is checked, never the
        text, which was cut when recorded). Records ``specChanged`` (the spec's
        SHA-256 at ``HEAD`` is not ``base``), ``revalidateFrom`` (the Phase-1
        ``/validate`` attempts so far, when the spec changed) and stage
        ``questions`` when any finding is an ``open-question``, else ``fixed``.
    answer
        Record stage ``answered`` once the operator's answers are in the spec:
        the spec changed, so it is validated again (BR-5, BR-6).
    done
        Record stage ``done``. Exit 2 with no record or out of order (a stage
        other than ``fixed`` or ``answered``); exit 1, one line per problem, when
        ``check`` would fail (BR-9).
    check
        The binding check. Exit 1, one line per problem, when a ``critical`` or
        ``major`` finding is not ``fixed``, ``declined`` with a ``refuted``
        verdict, or an ``open-question`` at stage ``answered`` or later; when any
        finding is ``declined`` without a ``refuted`` verdict; or when a finding
        has no disposition. A skipped record passes, and so does an absent one,
        with a "not recorded" line.
    report --spec SPEC
        Write ``adversary-report.md`` beside the spec (BR-10), rendered from the
        record at stage ``judged`` or later, byte-stable for one record.
    pr-section
        Print the PR body's ``## Adversary`` section (BR-11), byte-stable for one
        record: one line for a skip, a "not recorded" line for no record.
    summary
        Print the run-outcome ``adversary`` object (:func:`summary`, every leaf a
        string), or ``null`` when the state has no record.

Exit codes follow ``arbiter.py``: 0 ok; 1 check problems; 2 usage, a state file
that cannot be read or written, or a step out of order; 3 invalid-output.

State: one optional key, ``specAttack`` (absent means not recorded)::

    {status, skipReason?, stage?, spec?, base?, verdict?,
     findings?: [{ref, severity, confidence, location, breakScenario,
                  refutationAttempt, disposition?, note?, proposed?, verdict?,
                  evidence?, rejected?}],
     coverage?: {lensesRun: [str], lensesSkipped: [{lens, reason}],
                 rules: [{rule, status, reason?}]},
     specChanged?, revalidateFrom?, at}

Nothing here reads or writes ``arbiter.passes``: Phase 5's passes, check, PR
section and summary see no Phase-1 data (ADR-4).

The adversary's reply (ADR-2) is one JSON object, exactly ``{verdict, findings,
coverage}``: ``verdict`` from :data:`VERDICTS`; ``findings`` a list (empty
exactly when nothing was found) of exactly ``{severity, confidence, location,
breakScenario, refutationAttempt}``, the agent's Finding schema, which has no
title, so a finding is labelled by its location; ``coverage`` exactly
``{lensesRun, lensesSkipped, rules}``, each rule ``{rule: "BR-<n>"|"AC-<n>",
status: "attacked"|"not-attacked", reason?}`` with a reason for every lens
skipped and every rule not attacked. Severity and confidence are read in any
case and stored lowercase.

Replies and the state are untrusted data (LESSON-008). Refs, severities,
dispositions, verdicts, rule ids and evidence tokens are validated and kept or
dropped, never redacted (LESSON-744); an evidence token is kept only when it
checks out at ``HEAD`` (LESSON-916). Free text (locations, break scenarios,
refutation attempts, notes, lens names, reasons) is redacted, cut to
``cross_family``'s charset and 200 characters, and redacted again
(``arbiter._free``), when recorded and again whenever it is printed
(LESSON-917). Every state write goes through ``run_outcome.write_state`` before
anything is printed. Nothing runs in the tree under review: the spec, the
report and the evidence are read at ``HEAD`` through ``cross_family.Tree``
(``git cat-file`` and ``git ls-files``, LESSON-718), and this module imports no
``subprocess``.

Stdlib only, and importable by path with nothing on ``sys.path``. It loads
``arbiter.py`` beside it by path and reuses its ``cross_family`` and
``run_outcome`` instances, never a copy.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import sys
import tempfile


def _sibling(name):
    """``tools/delegate/<name>.py``, loaded by path, never by ``import``, so
    nothing on ``sys.path`` can shadow it (``cross_family._load_sibling``'s
    reason)."""
    # One of the by-path loaders, kept alike: cross_family._load_sibling,
    # _machine_config._model_family, run_outcome._sibling, arbiter._sibling,
    # spec_attack._sibling, innovate._sibling, innovate_gate._sibling and
    # tools/adlc/harness_adapter.py's model_families. A fix to how one loads (or
    # fails to) belongs in all eight.
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location("adlc_spec_attack_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


A = _sibling("arbiter")
# The arbiter's own cross_family and run_outcome, so the exception classes its
# helpers raise and the caches they keep are the ones this module sees.
CF = A.CF
RO = A.RO

# --- vocabularies ------------------------------------------------------------

#: The state key. Absent means the attack was not recorded.
KEY = "specAttack"
STATUSES = ("ran", "skipped")
#: Why an attack did not run (BR-7, BR-8, BR-9; ``invalid-output`` is ADR-3).
SKIP_REASONS = ("disabled-by-config", "lite-lane", "invalid-output")
STAGES = ("attacked", "proposed", "judged", "fixed", "questions", "answered", "done")
SEVERITIES = ("critical", "major", "minor")
CONFIDENCES = ("high", "medium", "low")
DISPOSITIONS = ("fixed", "declined", "deferred", "open-question")
#: The adversary's verdict rule, word for word (``agents/adversary.md``).
VERDICTS = ("found problems", "could not find a problem")
RULE_STATUSES = ("attacked", "not-attacked")
REF_PATTERN = "^A[0-9]{1,4}$"
_REF_RE = re.compile(r"A[0-9]{1,4}")
#: Why the arbiter did not judge the declines (``judge --skipped``): REQ-723's
#: reasons, every one of which declines nothing.
JUDGE_SKIP_REASONS = ("subagent-mode", "no-subagents", "invalid-output")
#: The severities a decline needs the arbiter for, and that cannot be deferred (BR-3).
BLOCKING = ("critical", "major")
#: Stages at which the declines have been judged.
_JUDGED = ("judged", "fixed", "questions", "answered", "done")
#: Stages at which an open question has been answered.
_ANSWERED = ("answered", "done")

MAX_FINDINGS = 100
MAX_LENSES = 20
MAX_RULES = 500
REPORT_NAME = "adversary-report.md"
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_REPLY_KEYS = frozenset({"verdict", "findings", "coverage"})
_FINDING_KEYS = frozenset({"severity", "confidence", "location", "breakScenario", "refutationAttempt"})
_COVERAGE_KEYS = frozenset({"lensesRun", "lensesSkipped", "rules"})
_SKIPPED_LENS_KEYS = frozenset({"lens", "reason"})
_RULE_KEYS = frozenset({"rule", "status", "reason"})
_PROPOSAL_KEYS = frozenset({"ref", "disposition", "note"})
_ITEM_RE = re.compile(r"^\s*[-*+]\s+")

EXIT_OK = A.EXIT_OK
EXIT_FAIL = A.EXIT_FAIL
EXIT_USAGE = A.EXIT_USAGE
EXIT_INVALID_OUTPUT = A.EXIT_INVALID_OUTPUT

UsageError = A.UsageError
_free = A._free
_encode = A._encode

#: The report's break scenarios and refutation attempts are prose a reviewer reads
#: whole (BR-10): they keep sentence punctuation and up to this many characters.
PROSE_LIMIT = 1500
_PROSE_OUTSIDE = re.compile(r"[^A-Za-z0-9 .,:;/_()'?%=+-]")


def _prose(text, checker=None):
    """A break scenario or refutation attempt as the record stores it and the report
    prints it: redacted, reduced to a Markdown-inert charset that keeps sentence
    punctuation, cut to :data:`PROSE_LIMIT`, and redacted again, as :func:`_free`
    does with its shorter cut."""
    if not isinstance(text, str):
        return ""
    parts = RO.redact_reason(text, checker).split(RO.REDACTED)
    joined = RO.REDACTED.join(_PROSE_OUTSIDE.sub(" ", part) for part in parts)
    joined = CF._SPACE_RUN.sub(" ", joined).strip()[:PROSE_LIMIT].rstrip()
    return RO.redact_reason(joined, checker)

NOT_RECORDED_CHECK = "spec attack: not recorded (Phase 1 ran before the attack was a step); nothing to check"
NOT_RECORDED_LINE = "The adversary's spec attack was not recorded for this run."
UNREADABLE_LINE = "The adversary's spec attack record is not readable."
NOT_REFUTED = "declined without an arbiter refutation"


class _Unchanged(Exception):
    """Raised inside a state mutation to leave the file as it is."""

    def __init__(self, payload=None):
        super().__init__("unchanged")
        self.payload = payload


def _out(line):
    """Every stdout line goes through here, after the state write."""
    print(line)


def _skip_line(reason):
    reason = reason if reason in SKIP_REASONS else "not recorded"
    print("/proceed: spec attack skipped: %s" % reason, file=sys.stderr)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


# --- the record --------------------------------------------------------------

def _record(data):
    """``data["specAttack"]``, checked, or None when absent. A malformed record
    is a usage error, never repaired."""
    record = data.get(KEY)
    if record is None:
        return None
    bad = UsageError("state '%s' is not a spec-attack record (it is never repaired)" % KEY)
    if not isinstance(record, dict) or record.get("status") not in STATUSES:
        raise bad
    if record["status"] == "skipped":
        if record.get("skipReason") not in SKIP_REASONS:
            raise bad
        return record
    findings = record.get("findings")
    if (record.get("stage") not in STAGES or record.get("verdict") not in VERDICTS
            or not CF.path_ok(record.get("spec"))
            or not (isinstance(record.get("base"), str) and _SHA256_RE.fullmatch(record["base"]))
            or not isinstance(findings, list)):
        raise bad
    refs = set()
    for finding in findings:
        if (not isinstance(finding, dict) or not isinstance(finding.get("ref"), str)
                or not _REF_RE.fullmatch(finding["ref"]) or finding["ref"] in refs
                or finding.get("severity") not in SEVERITIES):
            raise bad
        refs.add(finding["ref"])
    return record


def _ran(data, verb):
    """The record, which must be one that ran."""
    record = _record(data)
    if record is None:
        raise UsageError("no spec attack is recorded: run record first")
    if record["status"] == "skipped":
        raise UsageError("the spec attack was skipped (%s): there is nothing to %s"
                         % (record["skipReason"], verb))
    return record


def _readable(state):
    """``(record, ok)`` for the renderers, which never raise on a state's content."""
    try:
        return _record(state), True
    except UsageError:
        return None, False


def _label(finding):
    """A finding as one line names it: ref, severity, location (it has no title)."""
    ref = finding.get("ref") if isinstance(finding.get("ref"), str) and _REF_RE.fullmatch(finding["ref"]) else "-"
    severity = finding.get("severity") if finding.get("severity") in SEVERITIES else "-"
    return "%s %s %s" % (ref, severity, _free(finding.get("location")) or "(no location)")


def _findings(record):
    return [f for f in record.get("findings") or [] if isinstance(f, dict)]


def _phase1_attempts(data):
    attempts = data.get("validateAttempts")
    return (RO.as_int(attempts.get("phase1")) or 0) if isinstance(attempts, dict) else 0


# --- the spec at HEAD --------------------------------------------------------

def _spec_at_head(checker_tree, spec, worktree):
    """``(rel, disk, head)``: the spec's path in the worktree, its bytes on disk
    and at ``HEAD``. Every git read is ``checker_tree``'s (``cross_family.Tree``)."""
    if not os.path.isdir(worktree):
        raise UsageError("worktree is not a directory: %s" % worktree)
    if not checker_tree.checkout:
        raise UsageError("worktree is not a git checkout: %s" % worktree)
    root = os.path.realpath(worktree)
    if not os.path.realpath(spec).startswith(root + os.sep):
        raise UsageError("the spec is not inside the worktree: %s" % spec)
    rel = CF.spec_display_path(spec, worktree)
    if not CF.path_ok(rel):
        raise UsageError("the spec's path is not a plain path: %s" % CF.cut(rel))
    try:
        with open(spec, "rb") as handle:
            disk = handle.read()
    except OSError as exc:
        raise UsageError("cannot read --spec %s: %s" % (spec, exc.strerror or exc)) from exc
    head = checker_tree.blob(rel) if rel in checker_tree.tracked() else None
    if head is None:
        raise UsageError("%s has no blob at HEAD: commit it first" % rel)
    return rel, disk, head


def _committed(rel, disk, head):
    if disk != head:
        raise UsageError("%s differs from HEAD: commit it first (the arbiter judges the spec at HEAD)" % rel)


# --- the adversary's reply ---------------------------------------------------

def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _lower(value):
    return value.strip().lower() if isinstance(value, str) else None


def check_reply(value):
    """``(reply, None)`` when ``value`` has the closed shape, else ``(None, problem)``.

    The problem names a position, never the reply's own text. Severity and
    confidence come back lowercase."""
    if not isinstance(value, dict):
        return None, "the reply is not a JSON object"
    if set(value) != _REPLY_KEYS:
        return None, "the reply's keys are not exactly verdict, findings and coverage"
    verdict, findings, coverage = value["verdict"], value["findings"], value["coverage"]
    if not isinstance(verdict, str) or verdict not in VERDICTS:
        return None, "the verdict is not one of: " + "; ".join(VERDICTS)
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        return None, "findings is not a list of at most %d" % MAX_FINDINGS
    if (verdict == VERDICTS[0]) != bool(findings):
        return None, ("a 'found problems' verdict needs at least one finding, and a "
                      "'could not find a problem' verdict none")
    out = []
    for number, item in enumerate(findings, 1):
        where = "finding %d" % number
        if not isinstance(item, dict) or set(item) != _FINDING_KEYS:
            return None, where + (" does not have exactly severity, confidence, location, "
                                  "breakScenario and refutationAttempt")
        severity, confidence = _lower(item["severity"]), _lower(item["confidence"])
        if severity not in SEVERITIES:
            return None, where + " has a severity that is not one of " + ", ".join(SEVERITIES)
        if confidence not in CONFIDENCES:
            return None, where + " has a confidence that is not one of " + ", ".join(CONFIDENCES)
        for key in ("location", "breakScenario", "refutationAttempt"):
            if not _text(item[key]):
                return None, where + " has an empty or non-string " + key
        out.append(dict(item, severity=severity, confidence=confidence))
    if not isinstance(coverage, dict) or set(coverage) != _COVERAGE_KEYS:
        return None, "coverage does not have exactly lensesRun, lensesSkipped and rules"
    run, skipped, rules = coverage["lensesRun"], coverage["lensesSkipped"], coverage["rules"]
    if not isinstance(run, list) or len(run) > MAX_LENSES or not all(_text(lens) for lens in run):
        return None, "coverage.lensesRun is not a list of at most %d non-empty strings" % MAX_LENSES
    if not isinstance(skipped, list) or len(skipped) > MAX_LENSES or not all(
            isinstance(e, dict) and set(e) == _SKIPPED_LENS_KEYS and _text(e["lens"]) and _text(e["reason"])
            for e in skipped):
        return None, "coverage.lensesSkipped is not a list of at most %d {lens, reason}" % MAX_LENSES
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        return None, "coverage.rules is not a list of at most %d" % MAX_RULES
    for number, rule in enumerate(rules, 1):
        where = "coverage rule %d" % number
        if (not isinstance(rule, dict) or set(rule) - _RULE_KEYS or not isinstance(rule.get("rule"), str)
                or not CF._RULE_ID_RE.fullmatch(rule["rule"])):
            return None, where + " is not {rule: BR-<n> or AC-<n>, status, reason?}"
        if rule.get("status") not in RULE_STATUSES:
            return None, where + " has a status that is not one of " + ", ".join(RULE_STATUSES)
        if "reason" in rule and not isinstance(rule["reason"], str):
            return None, where + " has a reason that is not a string"
        if rule["status"] == "not-attacked" and not _text(rule.get("reason")):
            return None, where + " is not-attacked with no reason"
    return {"verdict": verdict, "findings": out, "coverage": coverage}, None


def parse_reply(text):
    """``(reply, None)`` or ``(None, problem)`` for the reply file's text, read as
    ``arbiter.parse_reply`` reads one: one enclosing code fence is read through;
    duplicate keys, ``NaN`` and ``Infinity`` are not JSON here."""
    if text is None:
        return None, "the reply is larger than %d bytes or not UTF-8" % A.INPUT_LIMIT
    fenced = A._FENCE_RE.match(text)
    body = fenced.group(1) if fenced else text
    try:
        value = json.loads(body, object_pairs_hook=A._strict_pairs, parse_constant=A._no_constant)
    except (ValueError, RecursionError):
        return None, "the reply is not JSON"
    return check_reply(value)


def _stored_findings(reply, checker):
    findings = []
    for number, item in enumerate(reply["findings"], 1):
        findings.append({
            "ref": "A%d" % number,
            "severity": item["severity"],
            "confidence": item["confidence"],
            "location": _free(item["location"], checker) or "(no location)",
            "breakScenario": _prose(item["breakScenario"], checker) or "(empty)",
            "refutationAttempt": _prose(item["refutationAttempt"], checker) or "(empty)",
        })
    return findings


#: A rule the spec defines: a list item or heading that starts with its id
#: (``- [ ] BR-3: …``, ``- **AC-2** …``, ``### BR-4``). A mention elsewhere, such as
#: another REQ's ``REQ-652 BR-16``, defines nothing.
_SPEC_RULE_RE = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|#{2,6}[ \t]+)(?:~~)?\**(BR|AC)-([0-9]{1,4})\b",
    re.MULTILINE)


def spec_rules(text):
    """Every ``BR-<n>`` and ``AC-<n>`` the spec defines, in order."""
    seen = []
    for match in _SPEC_RULE_RE.finditer(text):
        rule = "%s-%d" % (match.group(1), int(match.group(2)))
        if rule not in seen:
            seen.append(rule)
    return seen


def missing_rules(coverage_rules, spec_text):
    """The spec's rules the reply's coverage does not list as attacked or not
    attacked: the omission the coverage entity exists to show (LESSON-330)."""
    listed = {r["rule"] for r in coverage_rules if isinstance(r, dict) and isinstance(r.get("rule"), str)}
    return [rule for rule in spec_rules(spec_text) if rule not in listed]


def _stored_coverage(coverage, checker):
    rules = []
    for rule in coverage["rules"]:
        kept = {"rule": rule["rule"], "status": rule["status"]}
        reason = _free(rule.get("reason"), checker)
        if reason:
            kept["reason"] = reason
        rules.append(kept)
    return {
        "lensesRun": [_free(lens, checker) or "(unnamed)" for lens in coverage["lensesRun"]],
        "lensesSkipped": [{"lens": _free(e["lens"], checker) or "(unnamed)",
                           "reason": _free(e["reason"], checker) or "(no reason)"}
                          for e in coverage["lensesSkipped"]],
        "rules": rules,
    }


# Second caller: innovate.py's attack verb (REQ-741 ADR-5), which reaches no private name.
stored_findings = _stored_findings
stored_coverage = _stored_coverage


def _finding_line(finding):
    confidence = finding.get("confidence") if finding.get("confidence") in CONFIDENCES else "-"
    return "%s (%s): %s" % (_label(finding), confidence, _free(finding.get("breakScenario")) or "(empty)")


def _record_lines(record):
    findings = _findings(record)
    lines = ["adversary: %s, %d finding%s" % (record["verdict"], len(findings), "" if len(findings) == 1 else "s")]
    return lines + [_finding_line(f) for f in findings]


# --- skip, reset -------------------------------------------------------------

def cmd_skip(args):
    result = {}

    def mutate(data):
        record = _record(data)
        if record is not None and record["status"] == "ran":
            raise UsageError("the spec attack ran: a skip never replaces it")
        if record is not None:
            raise _Unchanged(record)
        data[KEY] = {"status": "skipped", "skipReason": args.reason, "at": RO._iso_now()}
        result["record"] = data[KEY]

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        result["record"] = unchanged.payload
    _skip_line(result["record"]["skipReason"])
    return EXIT_OK


def cmd_reset(args):
    result = {}

    def mutate(data):
        record = _record(data)
        if record is None or record["status"] != "skipped" or record["skipReason"] != args.reason:
            raise _Unchanged(record)
        del data[KEY]

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        result["kept"] = unchanged.payload
    if "kept" not in result:
        _out("spec attack: the %s skip is cleared; the attack runs on re-entry" % args.reason)
    elif result["kept"] is None:
        _out("spec attack: nothing to reset (not recorded)")
    else:
        kept = result["kept"]
        what = "ran" if kept["status"] == "ran" else "skipped (%s)" % kept["skipReason"]
        _out("spec attack: nothing to reset (the record is %s)" % what)
    return EXIT_OK


# --- record ------------------------------------------------------------------

def cmd_record(args):
    text = A._read_input(args.input)
    checker = A.EvidenceChecker(args.worktree)
    result = {}

    def mutate(data):
        record = _record(data)
        if record is not None:
            if record["status"] == "skipped" and record["skipReason"] != "invalid-output":
                raise UsageError("the spec attack was skipped (%s): there is nothing to record%s"
                                 % (record["skipReason"], "; reset it first"
                                    if record["skipReason"] == "lite-lane" else ""))
            raise _Unchanged(record)
        rel, disk, head = _spec_at_head(checker.tree, args.spec, args.worktree)
        _committed(rel, disk, head)
        reply, problem = parse_reply(text)
        if reply is None:
            data[KEY] = {"status": "skipped", "skipReason": "invalid-output", "at": RO._iso_now()}
            result["problem"] = problem
            return
        data[KEY] = {
            "status": "ran",
            "stage": "attacked",
            "spec": rel,
            "base": _sha256(head),
            "verdict": reply["verdict"],
            "findings": _stored_findings(reply, checker),
            "coverage": _stored_coverage(reply["coverage"], checker),
            "at": RO._iso_now(),
        }
        missing = missing_rules(reply["coverage"]["rules"], head.decode("utf-8", "replace"))
        if missing:
            data[KEY]["coverage"]["missing"] = missing

    try:
        data = RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        # A resume: the attack has its outcome. Report it and change nothing, so the
        # adversary is never run twice and a second reply is never applied (BR-2).
        record = unchanged.payload
        if record["status"] == "skipped":
            _skip_line("invalid-output")
            return EXIT_INVALID_OUTPUT
        print("spec attack: already recorded; printing its recorded findings", file=sys.stderr)
    else:
        if "problem" in result:
            _skip_line("invalid-output")
            _out("adversary reply not recorded: %s" % result["problem"])
            return EXIT_INVALID_OUTPUT
        record = data[KEY]
    for line in _record_lines(record):
        _out(line)
    return EXIT_OK


# --- propose -----------------------------------------------------------------

def _read_json(path, what):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=A._strict_pairs, parse_constant=A._no_constant)
    except (OSError, ValueError, RecursionError) as exc:
        raise UsageError("%s is not readable JSON: %s" % (what, exc)) from exc


def proposal_problems(findings, proposals, checker=None):
    """``(problems, {ref: (disposition, note)})`` for the session's proposals (BR-3)."""
    by_ref = {f["ref"]: f for f in findings}
    problems = []
    chosen = {}
    if not isinstance(proposals, list):
        return ["the proposals are not a JSON list of {ref, disposition, note}"], {}
    for number, entry in enumerate(proposals, 1):
        if (not isinstance(entry, dict) or set(entry) - _PROPOSAL_KEYS or "ref" not in entry
                or "disposition" not in entry):
            problems.append("proposal %d is not {ref, disposition, note}" % number)
            continue
        ref = entry["ref"]
        if not isinstance(ref, str) or not _REF_RE.fullmatch(ref) or ref not in by_ref:
            shown = ref if isinstance(ref, str) and _REF_RE.fullmatch(ref) else "-"
            problems.append("proposal %d names an unknown ref %s" % (number, shown))
            continue
        if ref in chosen:
            problems.append("proposal %d repeats %s" % (number, ref))
            continue
        disposition = entry["disposition"]
        severity = by_ref[ref]["severity"]
        if disposition not in DISPOSITIONS:
            problems.append("%s: the disposition is not one of %s" % (ref, ", ".join(DISPOSITIONS)))
            chosen[ref] = None
            continue
        if disposition == "deferred" and severity in BLOCKING:
            problems.append("%s is %s and cannot be deferred: fix it, propose a decline for the "
                            "arbiter, or make it an open question" % (ref, severity))
        if disposition == "declined" and severity not in BLOCKING:
            problems.append("%s is %s: fix it or defer it; only a critical or major finding is "
                            "declined, and only on the arbiter's refutation" % (ref, severity))
        note = entry.get("note", "")
        note = _free(note, checker) if isinstance(note, str) else None
        if note is None:
            problems.append("%s has a note that is not a string" % ref)
        elif not note and disposition != "fixed":
            problems.append("%s is %s with an empty note" % (ref, disposition))
        chosen[ref] = (disposition, note or "")
    for ref in by_ref:
        if ref not in chosen:
            problems.append("%s has no proposed disposition" % ref)
    return problems, chosen


def cmd_propose(args):
    proposals = _read_json(args.input, "--input")
    checker = RO.decline_checker(args.state)
    result = {}

    def mutate(data):
        record = _ran(data, "propose")
        if record["stage"] in _JUDGED:
            raise UsageError("the dispositions were judged (stage %s): they stand" % record["stage"])
        problems, chosen = proposal_problems(_findings(record), proposals, checker)
        if problems:
            raise _Unchanged(problems)
        for finding in _findings(record):
            for key in ("disposition", "note", "proposed", "verdict", "evidence", "rejected"):
                finding.pop(key, None)
            disposition, note = chosen[finding["ref"]]
            finding["disposition"] = disposition
            if note:
                finding["note"] = note
        record["stage"] = "proposed"
        result["record"] = record

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        for problem in unchanged.payload:
            _out("spec attack proposal refused: %s" % problem)
        return EXIT_FAIL
    record = result["record"]
    for finding in _findings(record):
        _out("%s: %s" % (_label(finding), finding["disposition"]))
    return EXIT_OK


# --- scope -------------------------------------------------------------------

def _declines(record):
    """The proposed declines the arbiter judges: ``declined`` and critical or major."""
    return [f for f in _findings(record)
            if f.get("disposition") == "declined" and f.get("severity") in BLOCKING]


def scope_entries(record):
    """The arbiter's spec-mode scope entries, in ref order. ``severity`` is
    capitalised, as the arbiter's agent and its shape check expect."""
    return [{
        "ref": f["ref"],
        "file": record["spec"],
        "severity": f["severity"].capitalize(),
        "location": _free(f.get("location")) or "(no location)",
        "breakScenario": _free(f.get("breakScenario")) or "(empty)",
        "proposedDecline": _free(f.get("note")) or "(no reason given)",
    } for f in _declines(record)]


def cmd_scope(args):
    result = {}

    def mutate(data):
        record = _ran(data, "scope")
        if record["stage"] in _JUDGED:
            raise _Unchanged("judged")
        if record["stage"] != "proposed":
            raise UsageError("no dispositions are proposed: run propose first")
        entries = scope_entries(record)
        if entries:
            raise _Unchanged(entries)
        record["stage"] = "judged"

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        if unchanged.payload == "judged":
            print("spec attack: the declines are already judged; nothing to scope", file=sys.stderr)
        else:
            result["entries"] = unchanged.payload
    if result.get("entries"):
        _out(_encode({"mode": "spec", "findings": result["entries"]}))
    else:
        _out(_encode({"findings": []}))
    return EXIT_OK


# --- judge -------------------------------------------------------------------

def _overturn(finding, verdict, why, evidence=()):
    """A proposed decline that did not stand: the finding is fixed (BR-4)."""
    finding["disposition"] = "fixed"
    finding["proposed"] = "declined"
    if verdict is not None:
        finding["verdict"] = verdict
    finding["evidence"] = list(evidence)
    finding["rejected"] = why


def _cited_path(entry):
    """The path an evidence token cites: ``path:line`` or ``test:<path>::<name>``."""
    if not isinstance(entry, str):
        return None
    if entry.startswith("test:") and "::" in entry:
        path = entry[len("test:"):].split("::", 1)[0]
    else:
        cite = CF._PATH_CITE_RE.fullmatch(entry)
        path = cite.group(1) if cite else None
    while path and path.startswith("./"):
        path = path[2:]
    return path or None


#: A path the spec text names: a whole run of the characters a cited path may hold
#: (CF._PATH_CITE_RE's), so backticks, whitespace, brackets, quotes, commas and a
#: ``:line`` suffix all end it (BUG-334).
_NAMED_PATH_RE = re.compile(r"[A-Za-z0-9_./-]+")


def _named_paths(spec_text):
    """The paths the spec text names, each a whole token: a leading ``./`` and a
    sentence's closing period are dropped, and nothing else is, so ``dir/file`` and
    ``other/dir/file`` stay two different paths (BUG-334)."""
    named = set()
    for token in _NAMED_PATH_RE.findall(spec_text or ""):
        while token.startswith("./"):
            token = token[2:]
        token = token.rstrip(".")
        if token:
            named.add(token)
    return named


def _cites_spec(evidence, spec, spec_text):
    """True when one evidence token cites the spec or a file the spec names (BR-4:
    "lines it read in the spec or the files the spec names"). A file the spec names
    is a whole path token in its text, never a substring of a longer path or word
    (BUG-334)."""
    named = None
    for entry in evidence:
        path = _cited_path(entry)
        if not path:
            continue
        if path == spec:
            return True
        if named is None:
            named = _named_paths(spec_text)
        if path in named:
            return True
    return False


def judge_finding(finding, given, checker, spec=None, spec_text=""):
    """Apply the reply's verdicts for one proposed decline, in place. With ``spec``,
    a refutation stands only when its evidence cites the spec or a file it names (BR-4)."""
    if not given:
        _overturn(finding, None, A.MISSING_REASON)
        return
    first = given[0]
    kind = first["verdict"]
    kept = [e for e in first["evidence"] if checker.check(e)]
    reason = _free(first["reason"], checker) or "no reason given"
    if len(given) > 1:
        _overturn(finding, kind, "the reply gave %d verdicts for this finding" % len(given), kept)
    elif kind == "refuted":
        ok, why = checker.verdict(first["evidence"])
        if ok and spec is not None and not _cites_spec(kept, spec, spec_text):
            ok, why = False, "the refutation's evidence cites neither %s nor a file it names" % spec
        if ok:
            finding["verdict"] = "refuted"
            finding["evidence"] = kept
        else:
            _overturn(finding, kind, why, kept)
    elif kind == "downgraded":
        _overturn(finding, kind, "downgraded is not used in spec mode and is applied as upheld: " + reason, kept)
    else:
        _overturn(finding, kind, "%s: %s" % (kind, reason), kept)


def _judge_lines(record):
    lines = []
    for finding in _findings(record):
        if finding.get("severity") not in BLOCKING:
            continue
        if finding.get("disposition") == "declined":
            evidence = A._evidence_text(finding.get("evidence"))
            lines.append("%s: declined, refuted; evidence: %s" % (_label(finding), evidence))
        elif finding.get("proposed") == "declined":
            lines.append("%s: fixed, the decline did not stand (%s)"
                         % (_label(finding), _free(finding.get("rejected")) or "no reason recorded"))
    return lines


def cmd_judge(args):
    if args.skipped and (args.input or args.worktree):
        raise UsageError("judge takes --skipped, or --worktree and --input, not both")
    if not args.skipped and not (args.input and args.worktree):
        raise UsageError("judge needs --worktree and --input, or --skipped <reason>")
    checker = text = None
    if not args.skipped:
        if not os.path.isdir(args.worktree):
            raise UsageError("worktree is not a directory: %s" % args.worktree)
        text = A._read_input(args.input)
        checker = A.EvidenceChecker(args.worktree)
    result = {}

    def mutate(data):
        record = _ran(data, "judge")
        if record["stage"] in _JUDGED:
            raise _Unchanged(record)
        if record["stage"] != "proposed":
            raise UsageError("no dispositions are proposed: run propose first")
        declines = _declines(record)
        if args.skipped:
            for finding in declines:
                _overturn(finding, None, "the arbiter was skipped: %s" % args.skipped)
        else:
            # The decline is judged on the spec the adversary attacked, before the fix
            # pass: a spec changed since record could carry text written to win it.
            head = checker.tree.blob(record["spec"]) if record["spec"] in checker.tree.tracked() else None
            if head is None or _sha256(head) != record["base"]:
                raise UsageError("%s at HEAD is not the spec the adversary attacked: declines are "
                                 "judged on that spec, before the fix pass" % record["spec"])
            reply, problem = A.parse_reply(text, _REF_RE)
            if reply is None:
                result["problem"] = problem
                for finding in declines:
                    _overturn(finding, None, "the arbiter's reply is invalid-output")
            else:
                by_ref = {}
                for item in reply["verdicts"]:
                    by_ref.setdefault(item["ref"], []).append(item)
                for finding in declines:
                    judge_finding(finding, by_ref.get(finding["ref"], []), checker, record["spec"],
                                  head.decode("utf-8", "replace"))
        record["stage"] = "judged"
        result["record"] = record

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        print("spec attack: the declines are already judged; printing the recorded outcome", file=sys.stderr)
        result["record"] = unchanged.payload
    if "problem" in result:
        print("/proceed: arbiter skipped (spec attack): invalid-output", file=sys.stderr)
        _out("arbiter reply not applied: %s" % result["problem"])
    for line in _judge_lines(result["record"]):
        _out(line)
    return EXIT_INVALID_OUTPUT if "problem" in result else EXIT_OK


# --- settle, answer, done ----------------------------------------------------

def open_question_items(text):
    """The items of every ``## Open Questions`` section of ``text``, each joined
    onto one line with its continuation lines."""
    items = []
    inside = False
    current = None
    for line in text.splitlines():
        heading = CF._HEADING_RE.match(line)
        if heading and len(heading.group(1)) <= 2:
            inside = len(heading.group(1)) == 2 and heading.group(2).strip().lower() == "open questions"
            current = None
            continue
        if not inside:
            continue
        if _ITEM_RE.match(line):
            current = [line.strip()]
            items.append(current)
        elif line.strip() and current is not None and not heading:
            current.append(line.strip())
        else:
            current = None
    return [" ".join(item) for item in items]


def tag(ref):
    """The tag an open question carries for its finding."""
    return "(adversary %s)" % ref


def cmd_settle(args):
    tree = CF.Tree(args.worktree)
    result = {}

    def mutate(data):
        record = _ran(data, "settle")
        if record["stage"] not in ("judged", "fixed", "questions"):
            if record["stage"] in _ANSWERED:
                raise UsageError("the open questions are answered (stage %s): nothing to settle"
                                 % record["stage"])
            raise UsageError("the declines are not judged: run scope and judge first")
        rel, disk, head = _spec_at_head(tree, args.spec, args.worktree)
        if rel != record["spec"]:
            raise UsageError("--spec is %s, not the spec this attack recorded (%s)" % (rel, record["spec"]))
        _committed(rel, disk, head)
        problems = []
        report = posixpath.join(posixpath.dirname(rel), REPORT_NAME)
        have = tree.blob(report) if report in tree.tracked() else None
        if have != render_report(record).encode("utf-8"):
            problems.append("%s at HEAD is not the report rendered from this record: run report "
                            "--spec and commit it" % report)
        questions = [f for f in _findings(record) if f.get("disposition") == "open-question"]
        items = open_question_items(head.decode("utf-8", "replace"))
        for finding in questions:
            tagged = [item for item in items if tag(finding["ref"]) in item]
            if not tagged:
                problems.append("%s is an open question, and the spec's ## Open Questions at HEAD has "
                                "no item tagged %s" % (finding["ref"], tag(finding["ref"])))
            elif any(RO.redact_reason(item) != item for item in tagged):
                problems.append("the open question tagged %s carries text the redaction removes: copy "
                                "the break scenario settle and the report print, not the adversary's "
                                "reply" % finding["ref"])
        fixed = [f["ref"] for f in _findings(record) if f.get("disposition") == "fixed"]
        if fixed and _sha256(head) == record["base"]:
            problems.append("%s %s fixed, but the spec at HEAD is the spec the adversary attacked: "
                            "fix them in the spec and commit it" % (", ".join(fixed),
                                                                    "is" if len(fixed) == 1 else "are"))
        if problems:
            raise _Unchanged(problems)
        record["specChanged"] = _sha256(head) != record["base"]
        if record["specChanged"] and "revalidateFrom" not in record:
            record["revalidateFrom"] = _phase1_attempts(data)
        record["stage"] = "questions" if questions else "fixed"
        result["record"] = record

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        for problem in unchanged.payload:
            _out("spec attack not settled: %s" % problem)
        return EXIT_FAIL
    record = result["record"]
    _out("spec attack: stage %s; the spec %s" % (
        record["stage"], "changed: validate it again, attempts numbered on from %d"
        % record["revalidateFrom"] if record["specChanged"] else "is unchanged"))
    for finding in _findings(record):
        if finding.get("disposition") == "open-question":
            _out("open question %s: %s" % (_label(finding), _prose(finding.get("breakScenario")) or "(empty)"))
    return EXIT_OK


def cmd_answer(args):
    result = {}

    def mutate(data):
        record = _ran(data, "answer")
        if record["stage"] in _ANSWERED:
            raise _Unchanged(record)
        if record["stage"] != "questions":
            raise UsageError("there are no open questions to answer (stage %s)" % record["stage"])
        record["stage"] = "answered"
        record["specChanged"] = True
        record.setdefault("revalidateFrom", _phase1_attempts(data))
        result["record"] = record

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        result["record"] = unchanged.payload
    _out("spec attack: stage %s; validate the spec again, attempts numbered on from %d"
         % (result["record"]["stage"], RO.as_int(result["record"].get("revalidateFrom")) or 0))
    return EXIT_OK


def binding_problems(record):
    """``[(problem, finding)]`` for every finding the record does not bind (BR-3, BR-4, BR-5)."""
    problems = []
    for finding in _findings(record):
        disposition = finding.get("disposition")
        if disposition == "declined":
            evidence = finding.get("evidence")
            if (finding.get("verdict") != "refuted" or "rejected" in finding
                    or not isinstance(evidence, list) or not evidence):
                problems.append((NOT_REFUTED, finding))
            continue
        if disposition not in DISPOSITIONS:
            problems.append(("has no disposition", finding))
            continue
        if finding.get("severity") not in BLOCKING:
            continue
        if disposition == "deferred":
            problems.append(("deferred, but a %s finding is fixed, declined on a refutation or "
                             "asked as an open question" % finding["severity"], finding))
        elif disposition == "open-question" and record.get("stage") not in _ANSWERED:
            problems.append(("an open question the operator has not answered", finding))
    return problems


def _check_lines(problems):
    return ["spec attack finding %s: %s" % (_label(finding), problem) for problem, finding in problems]


def cmd_done(args):
    result = {}

    def mutate(data):
        record = _record(data)
        if record is None:
            raise UsageError("no spec attack is recorded: Phase 1 cannot end without one (BR-9)")
        if record["status"] == "skipped":
            raise _Unchanged(("skipped", record))
        if record["stage"] == "done":
            raise _Unchanged(("done", record))
        if record["stage"] not in ("fixed", "answered"):
            raise UsageError("the spec attack is at stage %s: settle it (and answer its open "
                             "questions) first" % record["stage"])
        problems = binding_problems(record)
        if record.get("specChanged") is True:
            base = RO.as_int(record.get("revalidateFrom")) or 0
            if _phase1_attempts(data) <= base:
                raise UsageError("the fix pass changed the spec, and no /validate attempt after %d is "
                                 "recorded: validate it again before Phase 1 ends (BR-6)" % base)
        if problems:
            raise _Unchanged(("problems", problems))
        record["stage"] = "done"

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        kind, payload = unchanged.payload
        if kind == "problems":
            for line in _check_lines(payload):
                _out(line)
            return EXIT_FAIL
        if kind == "skipped":
            _out("spec attack: skipped (%s); nothing to finish" % payload["skipReason"])
            return EXIT_OK
    _out("spec attack: done")
    return EXIT_OK


# --- check -------------------------------------------------------------------

def cmd_check(args):
    record = _record(CF.read_state(args.state))
    if record is None:
        _out(NOT_RECORDED_CHECK)
        return EXIT_OK
    if record["status"] == "skipped":
        _out("spec attack: skipped (%s); nothing to check" % record["skipReason"])
        return EXIT_OK
    problems = binding_problems(record)
    if not problems:
        _out("spec attack findings: none outstanding")
        return EXIT_OK
    for line in _check_lines(problems):
        _out(line)
    return EXIT_FAIL


# --- report ------------------------------------------------------------------

def _spec_shown(record):
    return record.get("spec") if CF.path_ok(record.get("spec")) else "(no valid path)"


def _counts(findings, key, vocabulary):
    return {value: sum(1 for f in findings if f.get(key) == value) for value in vocabulary}


def _severity_counts(findings):
    counts = _counts(findings, "severity", SEVERITIES)
    return ", ".join("%d %s" % (counts[s], s) for s in SEVERITIES)


def _disposition_counts(findings):
    counts = _counts(findings, "disposition", DISPOSITIONS)
    names = {"open-question": "open questions"}
    return ", ".join("%d %s" % (counts[d], names.get(d, d)) for d in DISPOSITIONS)


def _arbiter_text(finding):
    """What the arbiter's judgement did to a finding, or None when it judged nothing."""
    if finding.get("disposition") == "declined" and finding.get("verdict") == "refuted":
        return "refuted; the decline stands. Evidence: %s" % A._evidence_text(finding.get("evidence"))
    if finding.get("proposed") == "declined":
        return "the proposed decline did not stand, so the finding is fixed: %s" % (
            _free(finding.get("rejected")) or "no reason recorded")
    return None


def render_report(record):
    """``adversary-report.md`` for a ``ran`` record (BR-10): deterministic in the
    record's content, and independent of the stage, ``specChanged`` and ``at``, so
    a resume that renders it again changes nothing. Every field is validated or
    cut again, because the session writes the state."""
    findings = _findings(record)
    verdict = record.get("verdict") if record.get("verdict") in VERDICTS else "-"
    out = [
        "# Adversary report",
        "",
        "- Target: `%s`" % _spec_shown(record),
        "- Lens: spec",
        "- Verdict: %s" % verdict,
        "- Findings: %s" % _severity_counts(findings),
        "",
        "## Coverage",
        "",
    ]
    coverage = record.get("coverage") if isinstance(record.get("coverage"), dict) else {}
    run = coverage.get("lensesRun") if isinstance(coverage.get("lensesRun"), list) else []
    out.append("Lenses run: %s" % (", ".join(_free(lens) or "(unnamed)" for lens in run) or "none"))
    out += ["", "Lenses skipped:", ""]
    skipped = [e for e in coverage.get("lensesSkipped") or [] if isinstance(e, dict)] \
        if isinstance(coverage.get("lensesSkipped"), list) else []
    out += ["- %s: %s" % (_free(e.get("lens")) or "(unnamed)", _free(e.get("reason")) or "(no reason)")
            for e in skipped] or ["None."]
    out += ["", "Rules:", ""]
    rules = [r for r in coverage.get("rules") or [] if isinstance(r, dict)] \
        if isinstance(coverage.get("rules"), list) else []
    lines = []
    for rule in rules:
        rule_id = rule.get("rule") if isinstance(rule.get("rule"), str) and CF._RULE_ID_RE.fullmatch(
            rule["rule"]) else "-"
        status = rule.get("status") if rule.get("status") in RULE_STATUSES else "-"
        reason = _free(rule.get("reason"))
        lines.append("- %s: %s%s" % (rule_id, status, " (%s)" % reason if reason else ""))
    out += lines or ["None enumerated."]
    missing = [r for r in coverage.get("missing") or [] if isinstance(r, str) and CF._RULE_ID_RE.fullmatch(r)] \
        if isinstance(coverage.get("missing"), list) else []
    if missing:
        out += ["", "Rules the attack did not account for: %s" % ", ".join(missing)]
    out += ["", "## Findings", ""]
    if not findings:
        out.append("None. The adversary could not find a problem; that is a statement about its "
                   "attack, not proof that the spec has none.")
    for finding in findings:
        confidence = finding.get("confidence") if finding.get("confidence") in CONFIDENCES else "-"
        disposition = finding.get("disposition") if finding.get("disposition") in DISPOSITIONS \
            else "no disposition"
        out += [
            "### %s (%s confidence)" % (_label(finding), confidence),
            "",
            "- Break scenario: %s" % (_prose(finding.get("breakScenario")) or "(empty)"),
            "- Refutation attempt (survived): %s" % (_prose(finding.get("refutationAttempt")) or "(empty)"),
            "- Disposition: %s" % disposition,
        ]
        note = _free(finding.get("note"))
        if note:
            out.append("- Note: %s" % note)
        arbiter = _arbiter_text(finding)
        if arbiter:
            out.append("- Arbiter: %s" % arbiter)
        out.append("")
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + "\n"


def _write_text(path, text):
    directory = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(directory):
        raise UsageError("report directory does not exist: %s" % directory)
    handle = tempfile.NamedTemporaryFile("wb", dir=directory, prefix=".adversary-report.",
                                         suffix=".tmp", delete=False)
    try:
        with handle:
            handle.write(text.encode("utf-8"))
        os.replace(handle.name, path)
    except OSError as exc:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise UsageError("cannot write %s: %s" % (path, exc)) from exc


def cmd_report(args):
    record = _ran(CF.read_state(args.state), "report")
    if record["stage"] not in _JUDGED:
        raise UsageError("the declines are not judged (stage %s): run scope and judge first" % record["stage"])
    spec = os.path.realpath(args.spec).replace(os.sep, "/")
    if not spec.endswith("/" + record["spec"]):
        raise UsageError("--spec is not the spec this attack recorded (%s)" % record["spec"])
    path = os.path.join(os.path.dirname(os.path.abspath(args.spec)), REPORT_NAME)
    _write_text(path, render_report(record))
    _out("adversary report: %s" % path)
    return EXIT_OK


# --- pr-section --------------------------------------------------------------

def _pr_line(finding, stage=None):
    disposition = finding.get("disposition")
    if disposition == "declined":
        what = "declined"
        if finding.get("verdict") == "refuted" and "rejected" not in finding:
            what += "; the arbiter refuted it. Evidence: %s" % A._evidence_text(finding.get("evidence"))
        else:
            what += " without an arbiter refutation"
    elif disposition == "open-question":
        what = "open question, answered" if stage in _ANSWERED else "open question"
    elif disposition in DISPOSITIONS:
        what = disposition
    else:
        what = "no disposition"
    note = _free(finding.get("note"))
    return "- %s: %s.%s" % (_label(finding), what, " Note: %s" % note if note else "")


def pr_section(state):
    """The ``## Adversary`` PR body section (BR-11), deterministic in the record."""
    out = ["## Adversary", ""]
    record, ok = _readable(state)
    if not ok:
        out.append(UNREADABLE_LINE)
    elif record is None:
        out.append(NOT_RECORDED_LINE)
    elif record["status"] == "skipped":
        out.append("The adversary did not attack the spec: skipped (%s)." % record["skipReason"])
    else:
        findings = _findings(record)
        if not findings:
            out.append("Verdict: %s. No findings." % record["verdict"])
        else:
            out += [
                "Verdict: %s." % record["verdict"],
                "",
                "- By severity: %s" % _severity_counts(findings),
                "- By disposition: %s" % _disposition_counts(findings),
            ]
            rest = [_pr_line(f, record.get("stage")) for f in findings if f.get("disposition") != "fixed"]
            if rest:
                out += ["", "Not fixed:", ""] + rest
        coverage = record.get("coverage") if isinstance(record.get("coverage"), dict) else {}
        missing = [r for r in coverage.get("missing") or [] if isinstance(r, str) and CF._RULE_ID_RE.fullmatch(r)] \
            if isinstance(coverage.get("missing"), list) else []
        if missing:
            out += ["", "Rules the attack did not account for: %s" % ", ".join(missing)]
        report = posixpath.join(posixpath.dirname(_spec_shown(record)), REPORT_NAME)
        out += ["", "Report: `%s`" % report]
    return "\n".join(out) + "\n"


def cmd_pr_section(args):
    sys.stdout.write(pr_section(CF.read_state(args.state)))
    return EXIT_OK


# --- summary -----------------------------------------------------------------

SUMMARY_KEYS = ("attack", "verdict", "critical", "major", "minor", "fixed", "declined", "deferred",
                "openQuestions", "revalidations")


def summary(state):
    """The run-outcome line's ``adversary`` object (BR-11), or None when the state
    has no ``specAttack`` key. Every value is a string. ``attack`` is ``ran`` or
    ``skipped:<reason>``; ``revalidations`` counts the Phase-1 ``/validate``
    attempts after the attack (``validateAttempts.phase1`` past
    ``revalidateFrom``), so ``validate_retries`` can be read net of them. It has
    no ``status`` key and no key that is also a top-level key name."""
    if not isinstance(state, dict) or KEY not in state:
        return None
    record, ok = _readable(state)
    out = dict.fromkeys(SUMMARY_KEYS, "0")
    out["verdict"] = "-"
    if not ok or record is None:
        out["attack"] = "-"
        return out
    if record["status"] == "skipped":
        out["attack"] = "skipped:%s" % record["skipReason"]
        return out
    findings = _findings(record)
    out["attack"] = "ran"
    out["verdict"] = record["verdict"]
    for severity, count in _counts(findings, "severity", SEVERITIES).items():
        out[severity] = str(count)
    counts = _counts(findings, "disposition", DISPOSITIONS)
    out.update(fixed=str(counts["fixed"]), declined=str(counts["declined"]),
               deferred=str(counts["deferred"]), openQuestions=str(counts["open-question"]))
    start = RO.as_int(record.get("revalidateFrom"))
    if start is not None and start >= 0:
        out["revalidations"] = str(max(_phase1_attempts(state) - start, 0))
    return out


def cmd_summary(args):
    _out(_encode(summary(CF.read_state(args.state))))
    return EXIT_OK


# --- CLI ---------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser():
    p = _Parser(prog="spec_attack.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)

    def command(name, *flags):
        c = sub.add_parser(name, add_help=False)
        c.add_argument("--state", required=True)
        for flag in flags:
            c.add_argument(flag, required=True)
        return c

    command("skip").add_argument("--reason", required=True, choices=SKIP_REASONS)
    command("reset").add_argument("--reason", required=True, choices=("lite-lane",))
    command("record", "--input", "--spec", "--worktree")
    command("propose", "--input")
    command("scope")
    j = command("judge")
    j.add_argument("--worktree")
    j.add_argument("--input")
    j.add_argument("--skipped", choices=JUDGE_SKIP_REASONS)
    command("settle", "--spec", "--worktree")
    command("answer")
    command("done")
    command("check")
    command("report", "--spec")
    command("pr-section")
    command("summary")
    return p


COMMANDS = {
    "skip": cmd_skip,
    "reset": cmd_reset,
    "record": cmd_record,
    "propose": cmd_propose,
    "scope": cmd_scope,
    "judge": cmd_judge,
    "settle": cmd_settle,
    "answer": cmd_answer,
    "done": cmd_done,
    "check": cmd_check,
    "report": cmd_report,
    "pr-section": cmd_pr_section,
    "summary": cmd_summary,
}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: spec_attack.py %s ..." % "|".join(COMMANDS))
        return COMMANDS[args.command](args)
    except (UsageError, CF.UsageError, RO.UsageError, RO.RunOutcomeError) as exc:
        print("spec_attack: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
