#!/usr/bin/env python3
"""arbiter.py — what the Phase-5 arbiter's verdicts may do, decided by code (REQ-723).

The arbiter is a read-only subagent that judges whether each blocking finding is
real. Everything about that judgement with a right answer lives here
(architecture "``tools/delegate/arbiter.py``", ADR-1 to ADR-5): which findings it
sees, whether a verdict's evidence exists at ``HEAD``, what a verdict does to a
finding, and the record, written to the primary-path ``pipeline-state.json`` at
the moment each verdict is decided (BR-11). The agent never writes state and
never checks its own evidence.

    scope --state S --pass 1|2 [--declines FILE]
        Give every in-scope ``verify`` finding a ref (``F1``...) and record the
        scope as ``arbiter.passes[pass-1]`` (status ``pending``) before printing
        ``{"pass", "findings": [...]}``. In scope: a finding that blocks
        (``Critical``, or a JS-truthy ``mustFix``: the engine's predicate,
        ADR-5) and each ``--declines`` entry, a JSON list of
        ``{"file", "title", "reason"}`` matched by ``run_outcome.dedupe_key``;
        an entry that matches no finding is exit 2. Pass 2 needs pass 1
        recorded (``ran`` or ``skipped``) and takes only findings that still
        block under their pass-1 verdict: new since pass 1, or upheld there and
        still present (BR-10). An empty scope records ``skipped`` /
        ``no-blocking-findings``, prints one stderr line and
        ``{"findings": []}``, and exits 0. A pass already ``skipped`` prints the
        same again and writes nothing; one that ``ran`` is exit 2.
    record --state S --worktree W --pass 1|2 --input FILE [--arbiter-family F]
        Read the arbiter's reply from FILE (never stdin, ADR-2) and apply every
        rule: the closed shape, one verdict per scoped ref (BR-3), BR-4 to BR-8.
        One atomic write puts each verdict on its ``verify`` entry (matched by
        dedupe key), the pass record (status ``ran``) and the pass's
        observations; then it prints one line per scoped ref and one per
        observation. A reply that is not JSON or fails the shape records
        ``skipped`` / ``invalid-output``, applies nothing, and exits 3. A pass
        that already ran prints its recorded lines again and writes nothing.
    skip --state S --pass 1|2 --reason subagent-mode|no-subagents
        Record a skip with one stderr line. Idempotent: a pass already skipped
        keeps its one recorded reason. ``no-blocking-findings`` and
        ``invalid-output`` are written by ``scope`` and ``record`` themselves.
    check-evidence --worktree W --cite C [--cite C ...]
        Print ``{"<cite>": true|false}``, by the check ``record`` applies to
        each evidence entry. The workflow engine's shell leaf calls it (BR-13).
    check --state S
        The Phase-6 binding check (BR-7, BR-9, BR-10), over every ``verify``
        finding, panel and cross-family. Exit 1, one line per problem, when a
        finding is ``declined`` without a ``refuted`` verdict (a skipped
        arbiter declines nothing), ``unresolved`` without a pass-2 verdict
        that held it, or blocking at the severity its final verdict leaves
        (:func:`effective`) yet ``deferred`` or not fixed. A finding with no
        verdict is held only to the first two, so a state with no arbiter
        record passes unless something is declined or unresolved.
    pr-section --state S
        Print the PR body's ``## Arbiter`` section (BR-12), rendered from the
        state alone, byte-stable for one state.

Exit codes: 0 ok; 1 ``check`` found problems (the ``check-dispositions``
convention); 2 usage, a state file that cannot be read or written, or a step
out of order; 3 ``record`` recorded ``invalid-output``.

State (both keys additive and optional; absent means no arbiter ran):

- ``verify.findings[i].verdict``: ``{verdict, severity, evidence, reason,
  arbiterFamily, pass, at, proposed?, rejected?, missing?}``. ``verdict`` is the
  final one, ``upheld``, ``downgraded`` or ``refuted``; ``proposed`` is what the
  arbiter said when that differs (a rejection, or ``cannot-decide``).
- ``arbiter``: ``{passes: [{pass, status, reason?, arbiterFamily, scope,
  counts, verdicts, at}], observations: [{pass, file, line?, title}]}``.
  ``counts`` is ``{upheld, downgraded, refuted, cannotDecide, rejected,
  missing, discarded}``: the first three add up to the scope; ``cannotDecide``,
  ``rejected`` and ``missing`` count how an ``upheld`` came about;
  ``discarded`` counts verdicts for refs outside the scope, and extra ones.
  ``verdicts`` is ``[{ref, file, title, line?, class, verdict}]``, so
  ``record-verify`` can re-attach a verdict by dedupe key.

The reply is untrusted data (LESSON-008). ``ref``, ``verdict``, ``severity`` and
evidence tokens are validated and kept or dropped, never edited or redacted
(LESSON-744); an evidence token is kept only when it checks out at ``HEAD``, so
a credential shaped like a citation is never kept (LESSON-916). ``reason`` and
titles are free text: ``cross_family.cut``, then ``run_outcome.redact_reason``,
the ``declineReason`` redaction. Nothing runs in the tree under review: it is
read at ``HEAD`` with ``git cat-file`` through ``cross_family.Tree``
(LESSON-718), and this module imports no ``subprocess``.

Stdlib only, and importable by path with nothing on ``sys.path``. It loads
``cross_family.py``, ``run_outcome.py`` and ``model_family.py`` beside it by
path and reuses their code, never a copy.
"""
import argparse
import importlib.util
import json
import os
import re
import sys


def _sibling(name):
    """``tools/delegate/<name>.py``, loaded by path, never by ``import``, so
    nothing on ``sys.path`` can shadow it (``cross_family._load_sibling``'s
    reason). One of eight by-path loaders, kept alike: cross_family._load_sibling,
    _machine_config._model_family, run_outcome._sibling, this one,
    spec_attack._sibling, innovate._sibling, innovate_gate._sibling and
    tools/adlc/harness_adapter.py's model_families."""
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location("adlc_arbiter_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CF = _sibling("cross_family")
RO = _sibling("run_outcome")
MF = _sibling("model_family")

# --- vocabularies ------------------------------------------------------------

#: What the arbiter may answer for one finding (REQ-723 Entities). Mirrored by
#: the workflow engine's ``ARBITER_VERDICTS`` with a parity test.
VERDICTS = ("upheld", "downgraded", "refuted", "cannot-decide")
#: Every reason a pass is skipped for (BR-2, BR-9). Mirrored by the workflow
#: engine's ``ARBITER_SKIP_REASONS``. ``no-consolidation``: ``scope`` found no R3
#: record of the consolidation (an exec run excises R3), so it cannot say that
#: nothing blocks, and records that it does not know instead.
SKIP_REASONS = ("subagent-mode", "no-subagents", "no-blocking-findings", "invalid-output",
                "no-consolidation")
#: The reasons ``skip`` records; ``scope`` and ``record`` write the others.
SKIP_COMMAND_REASONS = SKIP_REASONS[:2]
#: There is no pass 3 (BR-10).
PASSES = (1, 2)
PASS_STATUSES = ("pending", "ran", "skipped")
COUNT_KEYS = ("upheld", "downgraded", "refuted", "cannotDecide", "rejected", "missing", "discarded")
SEVERITIES = CF.SEVERITIES
#: A severity is lower than another when its index is greater.
_RANK = {severity: index for index, severity in enumerate(SEVERITIES)}
#: A ``mustFix`` survives a downgrade only to one of these.
MUST_FIX_SEVERITIES = ("Critical", "Major")

#: The closed reply shape (TASK-304 Technical Notes).
MAX_VERDICTS = 200
MAX_OBSERVATIONS = 50
MAX_EVIDENCE = 10
#: A reply file larger than this is not read: it is ``invalid-output``.
INPUT_LIMIT = 1024 * 1024
REF_PATTERN = "^F[0-9]{1,4}$"
_REF_RE = re.compile(r"F[0-9]{1,4}")
_REPLY_KEYS = frozenset({"verdicts", "observations"})
_VERDICT_KEYS = frozenset({"ref", "verdict", "severity", "evidence", "reason"})
_OBSERVATION_KEYS = frozenset({"file", "line", "title"})
#: A reply wrapped in one Markdown code fence is read inside the fence.
_FENCE_RE = re.compile(r"\A\s*```(?:json)?[ \t]*\n(.*)\n[ \t]*```\s*\Z", re.S)

MISSING_REASON = "no verdict for this finding in the reply"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_INVALID_OUTPUT = 3


class UsageError(Exception):
    """A bad argument, an unreadable input or state, or a step out of order (rc 2)."""


class _Unchanged(Exception):
    """Raised inside a state mutation to leave the file as it is: ``run_outcome._update``
    writes only when the mutation returns."""

    def __init__(self, payload):
        super().__init__("unchanged")
        self.payload = payload


def _out(line):
    """Every stdout line goes through here, after the state write (BR-11)."""
    print(line)


def _skip_line(n, reason):
    reason = reason if reason in SKIP_REASONS else "not recorded"
    print("/proceed: arbiter skipped (pass %d): %s" % (n, reason), file=sys.stderr)


# --- the verdict-to-finding rule ---------------------------------------------

def _lower(severity, than):
    """True when ``severity`` is strictly below ``than`` (Critical > Major > Minor > Nit)."""
    return severity in _RANK and than in _RANK and _RANK[severity] > _RANK[than]


def blocking(finding):
    """The engines' blocking predicate (ADR-5): Critical, or a JS-truthy ``mustFix``."""
    return finding.get("severity") == "Critical" or CF._js_truthy(finding.get("mustFix"))


def effective(finding, verdict=None):
    """What a recorded verdict does to a finding: ``{severity, mustFix, blocking, declined}``.

    ``refuted`` → not blocking, declined. ``downgraded`` → the verdict's
    severity when it is strictly lower, and ``mustFix`` survives only at
    Critical or Major; blocking is then the usual predicate. Anything else
    (``upheld``, ``cannot-decide``, a verdict carrying ``rejected`` or
    ``missing``, no verdict, a value that is not an object) leaves the finding
    unchanged. The workflow engine's ``effectiveFinding`` is the same rule, run
    over :data:`EFFECTIVE_FIXTURE` by a parity test.
    """
    finding = finding if isinstance(finding, dict) else {}
    severity = finding.get("severity")
    must_fix = CF._js_truthy(finding.get("mustFix"))
    declined = False
    if isinstance(verdict, dict) and "rejected" not in verdict and "missing" not in verdict:
        kind = verdict.get("verdict")
        if kind == "refuted":
            declined = True
        elif kind == "downgraded" and _lower(verdict.get("severity"), severity):
            severity = verdict["severity"]
            must_fix = must_fix and severity in MUST_FIX_SEVERITIES
    return {
        "severity": severity,
        "mustFix": must_fix,
        "blocking": not declined and (severity == "Critical" or must_fix),
        "declined": declined,
    }


def _row(severity, must_fix, verdict, expect):
    finding = {"severity": severity}
    if must_fix is not None:
        finding["mustFix"] = must_fix
    keys = ("severity", "mustFix", "blocking", "declined")
    return {"finding": finding, "verdict": verdict, "expect": dict(zip(keys, expect))}


#: The one table both engines' rule is held to: ``{finding, verdict, expect}``,
#: JSON-safe, so a JavaScript test can read it from :func:`effective_rows`.
EFFECTIVE_FIXTURE = (
    _row("Critical", None, None, ("Critical", False, True, False)),
    _row("Major", True, None, ("Major", True, True, False)),
    _row("Major", None, None, ("Major", False, False, False)),
    _row("Minor", "yes", None, ("Minor", True, True, False)),
    _row("Minor", 0, None, ("Minor", False, False, False)),
    _row("Critical", None, {"verdict": "upheld", "severity": "Critical"},
         ("Critical", False, True, False)),
    _row("Critical", None, {"verdict": "cannot-decide", "severity": "Critical"},
         ("Critical", False, True, False)),
    _row("Critical", True, {"verdict": "refuted", "severity": "Critical"},
         ("Critical", True, False, True)),
    _row("Critical", True, {"verdict": "downgraded", "severity": "Major"},
         ("Major", True, True, False)),
    _row("Critical", None, {"verdict": "downgraded", "severity": "Major"},
         ("Major", False, False, False)),
    _row("Major", True, {"verdict": "downgraded", "severity": "Minor"},
         ("Minor", False, False, False)),
    _row("Minor", True, {"verdict": "downgraded", "severity": "Nit"},
         ("Nit", False, False, False)),
    _row("Major", True, {"verdict": "downgraded", "severity": "Major"},
         ("Major", True, True, False)),
    _row("Major", True, {"verdict": "downgraded", "severity": "Critical"},
         ("Major", True, True, False)),
    _row("Critical", None, {"verdict": "downgraded", "severity": "High"},
         ("Critical", False, True, False)),
    _row("Critical", True, {"verdict": "upheld", "severity": "Critical", "proposed": "refuted",
                            "rejected": "no evidence"}, ("Critical", True, True, False)),
    _row("Critical", True, {"verdict": "refuted", "severity": "Critical", "rejected": "no evidence"},
         ("Critical", True, True, False)),
    _row("Critical", None, {"verdict": "refuted", "severity": "Critical", "missing": True},
         ("Critical", False, True, False)),
    _row("Critical", None, "refuted", ("Critical", False, True, False)),
)


def effective_rows(rows=EFFECTIVE_FIXTURE):
    """:func:`effective` over ``[{finding, verdict}]`` rows, in order (JSON in, JSON out)."""
    return [effective(row.get("finding"), row.get("verdict")) for row in rows]


# --- the evidence check (BR-5, BR-8) -----------------------------------------

class EvidenceChecker:
    """Whether a verdict's evidence exists at ``HEAD`` in one worktree.

    Unlike ``cross_family.DeclineChecker.verdict``, which passes a reason when
    any one citation checks out, a verdict passes only when there is at least
    one entry and every entry checks out (ADR-3). An entry is exactly one
    token, matched with ``fullmatch``: ``path:line``, ``path:start-end`` or
    ``test:<path>::<name>``. A ``..`` anywhere, a path outside the pre-pass
    charset, an untracked file, a line outside the file at ``HEAD``, a test
    file ``test_file_kind`` cannot read, or a name it does not define fails the
    entry. Every read is ``cross_family.Tree``'s: ``git cat-file`` and
    ``git ls-files`` at ``HEAD``, so nothing in the tree runs (LESSON-718), and
    a directory with no ``.git`` of its own checks out nothing (LESSON-743).
    """

    def __init__(self, worktree):
        # The DeclineChecker's tree is this checker's tree, so redact_reason's
        # confirmed spans and the evidence check read HEAD once.
        self._decline = CF.DeclineChecker(worktree)
        self.tree = self._decline.tree
        self._defined = {}

    def _defined_tests(self, path):
        if path not in self._defined:
            data = self.tree.blob(path) if path in self.tree.tracked() else None
            self._defined[path] = frozenset() if data is None else CF.defined_tests(path, data)
        return self._defined[path]

    @staticmethod
    def is_test(entry):
        """True when ``entry`` is, by grammar alone, one ``test:<path>::<name>`` token."""
        return isinstance(entry, str) and CF._TEST_CITE_RE.fullmatch(entry) is not None

    def check(self, entry):
        """True when ``entry`` is exactly one citation token that checks out at ``HEAD``."""
        if not isinstance(entry, str) or not entry or ".." in entry:
            return False
        cite = CF._PATH_CITE_RE.fullmatch(entry)
        test = CF._TEST_CITE_RE.fullmatch(entry)
        if (cite is None) == (test is None):
            return False
        if cite is not None:
            path, start = cite.group(1), int(cite.group(2))
            end = int(cite.group(3) or cite.group(2))
            return (CF.path_ok(path) and path in self.tree.tracked()
                    and self.tree.line_in_range(path, start, end))
        path, name = test.group(1), test.group(2)
        if not (CF.path_ok(path) and CF.test_file_kind(path)):
            return False
        # The whole name must be one the file defines: _cites returns the
        # longest defined prefix, which equals the name only when it is defined.
        return CF._cites(name, self._defined_tests(path)) == name

    def verdict(self, evidence, cross_only=False):
        """``(ok, why)`` for a ``refuted`` or ``downgraded`` verdict's evidence.

        With ``cross_only`` (a finding only the cross-family reviewer raised),
        one entry must also be a test citation (BR-8, ADR-4)."""
        if not isinstance(evidence, list) or not evidence:
            return False, "no evidence"
        for index, entry in enumerate(evidence, 1):
            if not self.check(entry):
                return False, "evidence entry %d of %d does not check out at HEAD" % (index, len(evidence))
        if cross_only and not any(self.is_test(entry) for entry in evidence):
            return False, "a finding only the cross-family reviewer raised needs a test citation"
        return True, ""

    def confirmed_spans(self, text):
        """``cross_family.DeclineChecker.confirmed_spans``, so this checker can be
        handed to ``run_outcome.redact_reason``."""
        return self._decline.confirmed_spans(text)


# --- shared field rules ------------------------------------------------------

def _free(text, checker=None):
    """Free text as it is stored and printed: redacted, then cut, then redacted again.

    The ``declineReason`` redaction runs on the raw text first, because the cut
    turns ``=`` and quotes into spaces and the chain's assignment arm needs them:
    cut first, ``NAME_API_KEY=value`` would pass as ``NAME_API_KEY value``
    (REQ-723 Phase 5, LESSON-916). The cut keeps each ``[REDACTED]`` whole, and a
    second redaction catches a run the cut joined into a credential shape. The
    workflow engine's ``arbiterFreeText`` is the same rule with no ``checker``,
    pinned by a parity test, so both engines print one scope title.
    """
    if not isinstance(text, str):
        return ""
    parts = RO.redact_reason(text, checker).split(RO.REDACTED)
    joined = RO.REDACTED.join(CF._FREE_TEXT_OUTSIDE.sub(" ", part) for part in parts)
    joined = CF._SPACE_RUN.sub(" ", joined).strip()[:CF.FREE_TEXT_LIMIT].rstrip()
    return RO.redact_reason(joined, checker)


def _family(value):
    """``--arbiter-family`` as a ``ModelFamily`` member; any doubt is ``unknown``."""
    try:
        return MF.parse_family(value)
    except ValueError:
        return MF.UNKNOWN


def _line(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _where(path, line):
    where = path if CF.path_ok(path) else "(no valid path)"
    line = _line(line)
    return where if line is None else "%s:%d" % (where, line)


def _cross_only(entry):
    """BR-8: the finding's ``source`` is exactly the cross-family reviewer. An
    unknown member is dropped first, so it cannot hide a cross-family-only finding."""
    return RO.finding_sources(entry.get("source")) == [CF.SOURCE]


# --- state -------------------------------------------------------------------

def _arbiter(data):
    """``data["arbiter"]``, created when absent and checked when present. A
    malformed record is a usage error, never repaired."""
    record = data.get("arbiter")
    if record is None:
        record = data["arbiter"] = {"passes": [], "observations": []}
    if not isinstance(record, dict):
        raise UsageError("state 'arbiter' is not a JSON object")
    passes = record.setdefault("passes", [])
    observations = record.setdefault("observations", [])
    if not isinstance(passes, list) or not isinstance(observations, list) or len(passes) > len(PASSES):
        raise UsageError("state 'arbiter' does not hold a passes list of at most %d and an "
                         "observations list" % len(PASSES))
    for index, entry in enumerate(passes):
        if (not isinstance(entry, dict) or type(entry.get("pass")) is not int
                or entry["pass"] != index + 1 or entry.get("status") not in PASS_STATUSES):
            raise UsageError("state 'arbiter.passes[%d]' is not a pass %d record" % (index, index + 1))
    return record


def _get_pass(record, n):
    passes = record["passes"]
    return passes[n - 1] if len(passes) >= n else None


def _put_pass(record, n, entry):
    passes = record["passes"]
    if len(passes) >= n:
        passes[n - 1] = entry
    else:
        passes.append(entry)


def _require_pass_one(record):
    """Pass 2 reads pass 1's outcome, so pass 1 must have one (LESSON-719)."""
    first = _get_pass(record, 1)
    if first is None:
        raise UsageError("pass 2 needs a recorded pass 1 (and there is no pass 3)")
    if first["status"] == "pending":
        raise UsageError("pass 1 is still pending: record or skip it before pass 2")
    return first


def _pass_record(n, status, scope, reason=None, family=MF.UNKNOWN, counts=None, verdicts=None):
    entry = {"pass": n, "status": status}
    if reason is not None:
        entry["reason"] = reason
    entry.update({
        "arbiterFamily": family,
        "scope": scope,
        "counts": counts or dict.fromkeys(COUNT_KEYS, 0),
        "verdicts": verdicts or [],
        "at": RO._iso_now(),
    })
    return entry


def _verdicts_by_key(pass_record):
    """``{dedupe_key: verdict}`` from a pass record's ``verdicts``."""
    found = {}
    for item in pass_record.get("verdicts") or []:
        if isinstance(item, dict) and isinstance(item.get("verdict"), dict):
            found.setdefault(RO.dedupe_key(item), item["verdict"])
    return found


def _stored_scope(pass_record):
    scope = pass_record.get("scope")
    if not isinstance(scope, list) or not all(
            isinstance(e, dict) and isinstance(e.get("ref"), str) and _REF_RE.fullmatch(e["ref"])
            for e in scope):
        raise UsageError("state 'arbiter.passes[%d].scope' is not a list of scoped findings"
                         % (pass_record["pass"] - 1))
    return scope


# --- scope -------------------------------------------------------------------

def _read_declines(path):
    """``{dedupe_key: (reason, entry number)}`` from a ``--declines`` file."""
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise UsageError("--declines is not readable JSON: %s" % exc) from exc
    if not isinstance(raw, list):
        raise UsageError("--declines must be a JSON list of {file, title, reason} objects")
    declines = {}
    for number, entry in enumerate(raw, 1):
        if (not isinstance(entry, dict) or not isinstance(entry.get("file"), str)
                or not isinstance(entry.get("title"), str)
                or not isinstance(entry.get("reason", ""), str)):
            raise UsageError("--declines entry %d needs a string file, title and reason" % number)
        declines.setdefault(RO.dedupe_key(entry), (entry.get("reason", ""), number))
    return declines


def _scope_entry(n, finding, proposed):
    severity = finding.get("severity")
    entry = {
        "ref": "F%d" % n,
        "file": finding.get("file") if isinstance(finding.get("file"), str) else "",
        "title": finding.get("title") if isinstance(finding.get("title"), str) else "",
    }
    line = _line(finding.get("line"))
    if line is not None:
        entry["line"] = line
    entry["class"] = RO.finding_class(finding)
    entry["severity"] = severity if severity in SEVERITIES else RO.normalize_severity(severity)
    entry["mustFix"] = CF._js_truthy(finding.get("mustFix"))
    sources = RO.finding_sources(finding.get("source")) if "source" in finding else None
    if sources:
        entry["source"] = sources
    repo = RO.finding_repo(finding)
    if repo is not None:
        entry["repo"] = repo
    if proposed is not None:
        entry["proposedDecline"] = proposed
    return entry


def compute_scope(findings, prior=None, declines=None):
    """The scoped findings, ``F1``... in ``verify`` order, one per dedupe key.

    ``prior`` is pass 1's ``{dedupe_key: verdict}`` for pass 2, ``None`` for
    pass 1. A finding is in scope when it blocks (pass 2: under its pass-1
    verdict, by :func:`effective`, so a refuted finding or one downgraded out of
    blocking is out, and a new or upheld one stays in) or when ``declines``
    (``{dedupe_key: reason}``) proposes to decline it."""
    declines = declines or {}
    entries = []
    seen = set()
    for finding in findings:
        key = RO.dedupe_key(finding)
        if key in seen:
            continue
        if prior is None:
            blocks = blocking(finding)
        else:
            blocks = effective(finding, prior.get(key))["blocking"]
        if not blocks and key not in declines:
            continue
        seen.add(key)
        entries.append(_scope_entry(len(entries) + 1, finding, declines.get(key)))
    return entries


def _public(entry):
    """A scoped finding as printed: constrained fields validated, free text cut."""
    out = {"ref": entry["ref"], "file": entry["file"] if CF.path_ok(entry["file"]) else "(no valid path)"}
    if "line" in entry:
        out["line"] = entry["line"]
    out.update({"class": entry["class"], "severity": entry["severity"], "mustFix": entry["mustFix"],
                "title": _free(entry["title"]) or "(untitled)"})
    if "source" in entry:
        out["source"] = entry["source"]
    if "proposedDecline" in entry:
        out["proposedDecline"] = entry["proposedDecline"]
    return out


def _encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def cmd_scope(args):
    n = int(args.pass_no)
    declines = _read_declines(args.declines) if args.declines else {}
    checker = RO.decline_checker(args.state) if declines else None
    result = {}

    def mutate(data):
        record = _arbiter(data)
        if n == 2:
            prior = _verdicts_by_key(_require_pass_one(record))
        else:
            prior = None
        current = _get_pass(record, n)
        if current is not None and current["status"] == "ran":
            raise UsageError("pass %d already ran: its verdicts stand" % n)
        if current is not None and current["status"] == "skipped":
            raise _Unchanged(current)
        if not RO.consolidation_recorded(data):
            # No R3 record of the consolidation is not "nothing blocks": an exec run
            # excises R3, and its panel may have found Criticals. Say so (BR-9).
            _put_pass(record, n, _pass_record(n, "skipped", [], reason="no-consolidation"))
            result["entry"] = _get_pass(record, n)
            return
        findings = RO._findings(data)
        keys = {RO.dedupe_key(f) for f in findings}
        unmatched = sorted(number for key, (_, number) in declines.items() if key not in keys)
        if unmatched:
            raise UsageError("--declines entry %d matches no verify finding by file and title"
                             % unmatched[0])
        reasons = {key: _free(reason, checker) or "(no reason given)"
                   for key, (reason, _) in declines.items()}
        scope = compute_scope(findings, prior, reasons)
        if scope:
            entry = _pass_record(n, "pending", scope)
        else:
            entry = _pass_record(n, "skipped", [], reason="no-blocking-findings")
        _put_pass(record, n, entry)
        result["entry"] = entry

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        result["entry"] = unchanged.payload
    entry = result["entry"]
    if entry["status"] == "skipped":
        _skip_line(n, entry.get("reason"))
        _out(_encode({"findings": []}))
    else:
        _out(_encode({"pass": n, "findings": [_public(e) for e in entry["scope"]]}))
    return EXIT_OK


# --- record ------------------------------------------------------------------

def _strict_pairs(pairs):
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _no_constant(name):
    raise ValueError("not JSON: %s" % name)


def _read_input(path):
    """The reply as text, or ``None`` when it is too large or not UTF-8 (both
    ``invalid-output``). A file that cannot be opened is a usage error."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(INPUT_LIMIT + 1)
    except OSError as exc:
        raise UsageError("cannot read --input %s: %s" % (path, exc.strerror or exc)) from exc
    if len(data) > INPUT_LIMIT:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def check_shape(value, ref_re=_REF_RE):
    """``(reply, None)`` when ``value`` has the closed shape, else ``(None, problem)``.

    Top level exactly ``verdicts`` (a list of at most :data:`MAX_VERDICTS`) and
    optionally ``observations`` (at most :data:`MAX_OBSERVATIONS`). A verdict
    has exactly ``ref`` (``ref_re``, by default :data:`REF_PATTERN`; the spec
    attack passes its ``A…`` pattern, REQ-740), ``verdict`` (:data:`VERDICTS`),
    ``severity``, ``evidence`` (at most :data:`MAX_EVIDENCE` strings) and
    ``reason`` (a string). An observation has ``file`` and ``title`` strings and
    may have a ``line`` of at least 1. The problem names a position, never the
    reply's own text."""
    if not isinstance(value, dict):
        return None, "the reply is not a JSON object"
    if set(value) - _REPLY_KEYS or "verdicts" not in value:
        return None, "the reply's keys are not verdicts and an optional observations"
    verdicts = value["verdicts"]
    observations = value.get("observations", [])
    if not isinstance(verdicts, list) or len(verdicts) > MAX_VERDICTS:
        return None, "verdicts is not a list of at most %d" % MAX_VERDICTS
    if not isinstance(observations, list) or len(observations) > MAX_OBSERVATIONS:
        return None, "observations is not a list of at most %d" % MAX_OBSERVATIONS
    for number, item in enumerate(verdicts, 1):
        where = "verdict %d" % number
        if not isinstance(item, dict) or set(item) != _VERDICT_KEYS:
            return None, where + " does not have exactly ref, verdict, severity, evidence and reason"
        if not isinstance(item["ref"], str) or not ref_re.fullmatch(item["ref"]):
            return None, where + " has a ref that is not %s<number>" % ref_re.pattern.lstrip("^")[:1]
        if not isinstance(item["verdict"], str) or item["verdict"] not in VERDICTS:
            return None, where + " is not one of " + ", ".join(VERDICTS)
        if not isinstance(item["severity"], str) or item["severity"] not in SEVERITIES:
            return None, where + " has a severity that is not one of " + ", ".join(SEVERITIES)
        evidence = item["evidence"]
        if (not isinstance(evidence, list) or len(evidence) > MAX_EVIDENCE
                or not all(isinstance(e, str) for e in evidence)):
            return None, where + " has evidence that is not a list of at most %d strings" % MAX_EVIDENCE
        if not isinstance(item["reason"], str):
            return None, where + " has a reason that is not a string"
    for number, item in enumerate(observations, 1):
        where = "observation %d" % number
        if (not isinstance(item, dict) or set(item) - _OBSERVATION_KEYS
                or not isinstance(item.get("file"), str) or not isinstance(item.get("title"), str)):
            return None, where + " is not {file, line?, title} with string file and title"
        if "line" in item and _line(item["line"]) is None:
            return None, where + " has a line that is not a whole number of at least 1"
    return {"verdicts": verdicts, "observations": observations}, None


def parse_reply(text, ref_re=_REF_RE):
    """``(reply, None)`` or ``(None, problem)`` for the reply file's text. One
    enclosing code fence is read through; duplicate keys, ``NaN`` and
    ``Infinity`` are not JSON here. ``ref_re`` is :func:`check_shape`'s."""
    value, problem = parse_json(text)
    if problem is not None:
        return None, problem
    return check_shape(value, ref_re)


def parse_json(text):
    """``(value, None)`` or ``(None, problem)``: one JSON value of any shape, read
    through one enclosing code fence; duplicate keys, ``NaN`` and ``Infinity`` are not
    JSON here. :func:`parse_reply` and ``innovate.py``'s comparator reply share it."""
    if text is None:
        return None, "the reply is larger than %d bytes or not UTF-8" % INPUT_LIMIT
    fenced = _FENCE_RE.match(text)
    body = fenced.group(1) if fenced else text
    try:
        return json.loads(body, object_pairs_hook=_strict_pairs, parse_constant=_no_constant), None
    except (ValueError, RecursionError):
        return None, "the reply is not JSON"


def primary_repo(state):
    """The primary repo's id from ``state["repos"]`` in cross-repo mode: the one
    marked ``primary``, or ``""`` when no single repo is marked (LESSON-002), which
    matches no repo id. None when the state lists at most one repo: a single-repo
    run has no sibling tree, so every finding is the primary's, whatever id the
    recorder spelled its repo with."""
    repos = state.get("repos") if isinstance(state, dict) else None
    if not isinstance(repos, dict) or len(repos) <= 1:
        return None
    marked = [k for k, v in repos.items() if isinstance(v, dict) and v.get("primary") is True]
    return marked[0] if len(marked) == 1 else ""


def _outside_primary(entry, primary):
    """A scoped finding in a repo other than the primary one, whose evidence the
    primary worktree cannot show (BR-5). No ``repo``, or a single-repo run
    (``primary`` None), means the primary repo; in cross-repo mode with no marked
    primary every ``repo`` is outside, so it is never refuted on a tree that may
    not be its own."""
    repo = entry.get("repo")
    return primary is not None and isinstance(repo, str) and repo != primary


def _shared_key_repo(entry, findings, primary):
    """``entry``, or a copy naming a sibling repo, when a ``verify`` finding of a
    sibling repo shares its dedupe key. ``record`` writes the verdict onto every
    finding with that key, so a refutation judged on the primary tree would retire
    the sibling's finding too; naming the sibling makes it outside (BR-5)."""
    if primary is None:
        return entry
    key = RO.dedupe_key(entry)
    others = sorted({repo for repo in (RO.finding_repo(f) for f in findings if RO.dedupe_key(f) == key)
                     if repo is not None and repo != primary})
    if not others or _outside_primary(entry, primary):
        return entry
    return dict(entry, repo=others[0])


def judge(entry, given, checker, primary=None):
    """``(fields, extra)`` of the final verdict for one scoped finding.

    ``given`` is every reply verdict with its ref. None is ``upheld`` and
    ``missing`` (BR-3); more than one is rejected. ``cannot-decide`` is
    ``upheld`` (BR-6). ``downgraded`` must be strictly lower (BR-4), and
    ``refuted`` or ``downgraded`` evidence must check out entry by entry, with
    a test citation for a cross-family-only finding (BR-5, BR-8). A rejection
    is ``upheld`` at the finding's own severity, with ``proposed`` and
    ``rejected``. Severity is the finding's own except for an accepted
    downgrade, so an ``upheld`` can never raise it."""
    own = entry["severity"]
    if not given:
        return {"verdict": "upheld", "severity": own, "evidence": [], "reason": MISSING_REASON}, \
            {"missing": True}
    first = given[0]
    kind = first["verdict"]
    fields = {"verdict": "upheld", "severity": own,
              "evidence": [e for e in first["evidence"] if checker.check(e)],
              "reason": _free(first["reason"], checker)}
    if len(given) > 1:
        return fields, {"proposed": kind, "rejected": "the reply gave %d verdicts for this finding" % len(given)}
    if kind == "upheld":
        return fields, {}
    if kind == "cannot-decide":
        return fields, {"proposed": kind}
    if kind == "downgraded" and not _lower(first["severity"], own):
        return fields, {"proposed": kind,
                        "rejected": "downgraded to %s, which is not below %s" % (first["severity"], own)}
    if _outside_primary(entry, primary):
        return fields, {"proposed": kind,
                        "rejected": "evidence is checked only in the primary worktree, not repo %s"
                                    % CF.cut(entry["repo"])[:64]}
    ok, why = checker.verdict(first["evidence"], cross_only=_cross_only(entry))
    if not ok:
        return fields, {"proposed": kind, "rejected": why}
    fields["verdict"] = kind
    if kind == "downgraded":
        fields["severity"] = first["severity"]
    return fields, {}


def adjudicate(scope, reply, checker, family, n, at=None, primary=None):
    """``(items, counts, observations)`` for a reply that passed the shape."""
    at = at or RO._iso_now()
    refs = {entry["ref"] for entry in scope}
    by_ref = {}
    discarded = 0
    for item in reply["verdicts"]:
        if item["ref"] in refs:
            by_ref.setdefault(item["ref"], []).append(item)
        else:
            discarded += 1
    counts = dict.fromkeys(COUNT_KEYS, 0)
    items = []
    for entry in scope:
        given = by_ref.get(entry["ref"], [])
        discarded += max(len(given) - 1, 0)
        fields, extra = judge(entry, given, checker, primary)
        verdict = dict(fields)
        verdict.update({"arbiterFamily": family, "pass": n, "at": at})
        verdict.update(extra)
        counts[verdict["verdict"]] += 1
        if "rejected" in verdict:
            counts["rejected"] += 1
        elif verdict.get("proposed") == "cannot-decide":
            counts["cannotDecide"] += 1
        if verdict.get("missing"):
            counts["missing"] += 1
        item = {"ref": entry["ref"], "file": entry.get("file", ""), "title": entry.get("title", "")}
        if _line(entry.get("line")) is not None:
            item["line"] = entry["line"]
        item["class"] = entry.get("class")
        item["verdict"] = verdict
        items.append(item)
    counts["discarded"] = discarded
    observations = []
    for item in reply["observations"]:
        path = item["file"]
        # The file is a constrained field: kept only when the repository holds it,
        # so a credential shaped like a path is never stored (LESSON-916).
        if not CF.path_ok(path) or path not in checker.tree.tracked():
            continue
        title = _free(item["title"], checker)
        if not title:
            continue
        kept = {"pass": n, "file": path}
        line = _line(item.get("line"))
        if line is not None and checker.tree.line_in_range(path, line):
            kept["line"] = line
        kept["title"] = title
        observations.append(kept)
    return items, counts, observations


def _verdict_line(item, checker):
    """One stdout line for a scoped finding's verdict, every field validated or cut."""
    verdict = item.get("verdict") if isinstance(item.get("verdict"), dict) else {}
    ref = item.get("ref") if isinstance(item.get("ref"), str) and _REF_RE.fullmatch(item["ref"]) else "-"
    kind = verdict.get("verdict") if verdict.get("verdict") in VERDICTS else "-"
    severity = verdict.get("severity") if verdict.get("severity") in SEVERITIES else "-"
    text = "%s %s %s %s %s" % (ref, kind, severity, _where(item.get("file"), item.get("line")),
                               _free(item.get("title"), checker) or "(untitled)")
    if "rejected" in verdict:
        proposed = verdict.get("proposed") if verdict.get("proposed") in VERDICTS else "-"
        text += " (rejected: %s, %s)" % (proposed, CF.cut(verdict.get("rejected")))
    elif "missing" in verdict:
        text += " (missing: %s)" % MISSING_REASON
    elif verdict.get("proposed") == "cannot-decide":
        text += " (cannot-decide)"
    evidence = verdict.get("evidence") if isinstance(verdict.get("evidence"), list) else []
    # The evidence ``record`` stored, as stored: each entry was checked at HEAD when
    # the verdict was made, and a resume after Step C's commits must not print a
    # shorter list than the state holds (Step C builds the declineReason from it).
    kept = [e for e in evidence if RO.evidence_ok(e, checker)]
    if kind in ("refuted", "downgraded") and kept:
        # A JavaScript test name may hold spaces; neither token charset holds a comma.
        text += " evidence: " + ", ".join(kept)
    return text


def _observation_line(item):
    return "observation: %s %s" % (_where(item.get("file"), item.get("line")),
                                   _free(item.get("title")) or "(untitled)")


def _observations_of(record, n):
    return [o for o in record["observations"] if isinstance(o, dict) and o.get("pass") == n]


def cmd_record(args):
    n = int(args.pass_no)
    if not os.path.isdir(args.worktree):
        raise UsageError("worktree is not a directory: %s" % args.worktree)
    family = _family(args.arbiter_family)
    text = _read_input(args.input)
    checker = EvidenceChecker(args.worktree)
    result = {}

    def mutate(data):
        record = _arbiter(data)
        if n == 2:
            _require_pass_one(record)
        current = _get_pass(record, n)
        if current is None:
            raise UsageError("pass %d has no recorded scope: run scope first" % n)
        if current["status"] != "pending":
            raise _Unchanged((current, _observations_of(record, n)))
        scope = _stored_scope(current)
        reply, problem = parse_reply(text)
        if reply is None:
            _put_pass(record, n, _pass_record(n, "skipped", scope, reason="invalid-output", family=family))
            result["problem"] = problem
            return
        primary = primary_repo(data)
        judged = [_shared_key_repo(e, RO._findings(data), primary) for e in scope]
        items, counts, observations = adjudicate(judged, reply, checker, family, n, primary=primary)
        by_key = {RO.dedupe_key(item): item["verdict"] for item in items}
        for finding in RO._findings(data):
            verdict = by_key.get(RO.dedupe_key(finding))
            if verdict is not None:
                finding["verdict"] = dict(verdict, evidence=list(verdict["evidence"]))
        _put_pass(record, n, _pass_record(n, "ran", scope, family=family, counts=counts, verdicts=items))
        record["observations"] = [o for o in record["observations"]
                                  if not (isinstance(o, dict) and o.get("pass") == n)] + observations

    try:
        data = RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        # A resume: the pass already has its outcome. Report it, change nothing,
        # and never re-apply a second reply (no retry until a verdict suits).
        current, observations = unchanged.payload
        if current["status"] == "skipped":
            if current.get("reason") == "invalid-output":
                _skip_line(n, "invalid-output")
                return EXIT_INVALID_OUTPUT
            raise UsageError("pass %d was skipped (%s): there is nothing to record"
                             % (n, current.get("reason") if current.get("reason") in SKIP_REASONS
                                else "no recorded reason")) from None
        print("arbiter: pass %d is already recorded; printing its recorded verdicts" % n, file=sys.stderr)
    else:
        if "problem" in result:
            _skip_line(n, "invalid-output")
            _out("arbiter reply not applied: %s" % result["problem"])
            return EXIT_INVALID_OUTPUT
        current = _get_pass(data["arbiter"], n)
        observations = _observations_of(data["arbiter"], n)
    for item in current.get("verdicts") or []:
        if isinstance(item, dict):
            _out(_verdict_line(item, checker))
    for item in observations:
        _out(_observation_line(item))
    return EXIT_OK


# --- skip --------------------------------------------------------------------

def cmd_skip(args):
    n = int(args.pass_no)
    result = {}

    def mutate(data):
        record = _arbiter(data)
        if n == 2:
            _require_pass_one(record)
        current = _get_pass(record, n)
        if current is not None and current["status"] == "ran":
            raise UsageError("pass %d already ran: its verdicts stand" % n)
        if current is not None and current["status"] == "skipped":
            raise _Unchanged(current)
        scope = current.get("scope") if current is not None and isinstance(current.get("scope"), list) else []
        entry = _pass_record(n, "skipped", scope, reason=args.reason)
        _put_pass(record, n, entry)
        result["entry"] = entry

    try:
        RO._update(args.state, mutate)
    except _Unchanged as unchanged:
        result["entry"] = unchanged.payload
    _skip_line(n, result["entry"].get("reason"))
    return EXIT_OK


# --- check-evidence ----------------------------------------------------------

def cmd_check_evidence(args):
    if not os.path.isdir(args.worktree):
        raise UsageError("worktree is not a directory: %s" % args.worktree)
    checker = EvidenceChecker(args.worktree)
    _out(_encode({cite: checker.check(cite) for cite in args.cite}))
    return EXIT_OK


# --- check -------------------------------------------------------------------

def _describe(finding):
    """``cross_family.describe``'s safe line, with the title also redacted: the
    fields come from a state file the session writes, and this line can reach a
    PR body."""
    severity = finding.get("severity") if finding.get("severity") in SEVERITIES else "-"
    return "%s %s %s" % (severity, _where(finding.get("file"), finding.get("line")),
                         _free(finding.get("title")) or "(untitled)")


#: ``check``'s problem for a verdict the arbiter's pass record does not hold.
NOT_RECORDED_VERDICT = "verdict is not the one the arbiter recorded"


def _matches_record(verdict, recorded):
    """True when an entry's verdict is the arbiter's record for its key: the same
    ``verdict``, ``severity`` and ``pass``. Evidence and reason may have been cut
    since (``run_outcome`` re-validates on every re-record), so they are not compared."""
    if not isinstance(verdict, dict) or not isinstance(recorded, dict):
        return False
    return all(verdict.get(k) == recorded.get(k) for k in ("verdict", "severity", "pass"))


def binding_problems(state):
    """``[(problem, finding)]`` for every ``verify`` finding Step C did not bind
    to its verdict (BR-7, BR-9, BR-10).

    The final verdict is the one on the entry: ``record`` writes pass 2's over
    pass 1's. It must be the arbiter's own: an entry whose verdict is not the one
    ``arbiter.passes`` recorded for its dedupe key (a verdict written by hand, or
    passed in an R3 input) is refused, whatever its disposition (BR-7, BR-11). A
    disposition decides as ``cross_family.outstanding`` reads it; without one,
    ``fixed: true`` counts as fixed. ``declined`` needs ``cross_family.refuted``
    and ``unresolved`` needs ``cross_family.held_in_pass_two``, whatever the
    verdict, so a skipped arbiter declines nothing. A finding with a verdict that
    still blocks at its resulting severity must be fixed: ``deferred`` and no
    disposition both fail.
    """
    problems = []
    recorded = RO.arbiter_verdicts(state)
    for finding in RO._findings(state):
        verdict = finding.get("verdict")
        if verdict is not None and not _matches_record(verdict, recorded.get(RO.dedupe_key(finding))):
            problems.append((NOT_RECORDED_VERDICT, finding))
            continue
        disposition = finding.get("disposition")
        if disposition == "declined":
            if not CF.refuted(finding):
                problems.append((CF.NOT_REFUTED, finding))
            continue
        if disposition == "unresolved":
            if not CF.held_in_pass_two(finding, state):
                problems.append((CF.NOT_HELD_IN_PASS_TWO, finding))
            continue
        if not isinstance(verdict, dict):
            continue
        after = effective(finding, verdict)
        if not after["blocking"]:
            continue
        if disposition == "deferred":
            how = "deferred"
        elif disposition == "fixed" or finding.get("fixed") is True:
            continue
        else:
            how = "not fixed"
        kind = verdict.get("verdict") if verdict.get("verdict") in ("upheld", "downgraded") else "upheld"
        severity = after["severity"] if after["severity"] in SEVERITIES else "-"
        problems.append(("%s and blocking at %s, but %s" % (kind, severity, how), finding))
    return problems


def cmd_check(args):
    problems = binding_problems(CF.read_state(args.state))
    if not problems:
        _out("arbiter verdicts: none outstanding")
        return EXIT_OK
    for problem, finding in problems:
        _out("arbiter finding %s: %s" % (problem, _describe(finding)))
    return EXIT_FAIL


# --- pr-section --------------------------------------------------------------

_COUNT_HEADS = ("Upheld", "Downgraded", "Refuted", "Cannot decide", "Rejected", "Missing", "Discarded")
NOT_RECORDED_LINE = "The arbiter did not run for this run (not recorded)."
TEST_EVIDENCE_NOTE = ("The arbiter cited a test the tracked test file defines at HEAD; that the test "
                      "exercises the failure and passes is the arbiter's claim.")


def _pass_no(value):
    return value if type(value) is int and value in PASSES else None


def _pass_row(entry):
    entry = entry if isinstance(entry, dict) else {}
    n = _pass_no(entry.get("pass"))
    status = entry.get("status") if entry.get("status") in PASS_STATUSES else "not recorded"
    reason = "-"
    if status == "skipped":
        reason = entry.get("reason") if entry.get("reason") in SKIP_REASONS else "not recorded"
    counts = entry.get("counts") if isinstance(entry.get("counts"), dict) else {}
    return "| %s | %s | %s | %s | %s |" % (
        "-" if n is None else n, status, reason, CF._family(entry.get("arbiterFamily")),
        " | ".join(CF._count(counts.get(key)) for key in COUNT_KEYS))


def _evidence_text(evidence):
    """The evidence as the PR shows it. An entry is a constrained token, kept
    whole or dropped, never edited (LESSON-744): kept when it is exactly one
    citation by grammar and the credential chain leaves it whole. The grammar
    alone never exempts it, and this command has no tree to confirm it
    against, so it fails toward dropping (LESSON-916)."""
    entries = evidence if isinstance(evidence, list) else []
    shown = []
    for entry in entries[:MAX_EVIDENCE]:
        if not isinstance(entry, str) or ".." in entry:
            continue
        match = CF._PATH_CITE_RE.fullmatch(entry) or CF._TEST_CITE_RE.fullmatch(entry)
        if match is not None and CF.path_ok(match.group(1)) and RO.redact(entry) == entry:
            shown.append(entry)
    text = ", ".join(shown) if shown else "none that can be shown"
    hidden = len(entries) - len(shown)
    return text if hidden <= 0 else "%s (%d not shown)" % (text, hidden)


def _reason_text(verdict):
    return _free(verdict.get("reason")) or "(no reason)"


def _judged(finding, verdict, label):
    """One refuted or downgraded finding: what, which pass, evidence, reason."""
    n = _pass_no(verdict.get("pass"))
    return "- %s. %s in pass %s. Evidence: %s. Reason: %s" % (
        _describe(finding), label, "-" if n is None else n,
        _evidence_text(verdict.get("evidence")), _reason_text(verdict))


def _rejected_lines(passes):
    lines = []
    for entry in passes:
        if not isinstance(entry, dict) or not isinstance(entry.get("verdicts"), list):
            continue
        n = _pass_no(entry.get("pass"))
        for item in entry["verdicts"]:
            verdict = item.get("verdict") if isinstance(item, dict) else None
            if not isinstance(verdict, dict) or "rejected" not in verdict:
                continue
            ref = item["ref"] if isinstance(item.get("ref"), str) and _REF_RE.fullmatch(item["ref"]) else "-"
            severity = verdict.get("severity") if verdict.get("severity") in SEVERITIES else "-"
            proposed = verdict.get("proposed") if verdict.get("proposed") in VERDICTS else "-"
            lines.append("- Pass %s %s: %s %s %s. Proposed %s, rejected: %s. Upheld at %s." % (
                "-" if n is None else n, ref, severity, _where(item.get("file"), item.get("line")),
                _free(item.get("title")) or "(untitled)", proposed,
                _free(verdict.get("rejected")) or "(no reason)", severity))
    return lines


def _unresolved_line(finding):
    verdict = finding.get("verdict") if isinstance(finding.get("verdict"), dict) else None
    if verdict is None:
        return "- %s. No arbiter verdict; not fixed." % _describe(finding)
    kind = verdict.get("verdict") if verdict.get("verdict") in ("upheld", "downgraded", "refuted") else "judged"
    n = _pass_no(verdict.get("pass"))
    return "- %s. %s in pass %s; not fixed. Reason: %s" % (
        _describe(finding), kind.capitalize(), "-" if n is None else n, _reason_text(verdict))


def _observation_item(item):
    n = _pass_no(item.get("pass"))
    return "- Pass %s: %s %s" % ("-" if n is None else n, _where(item.get("file"), item.get("line")),
                                 _free(item.get("title")) or "(untitled)")


def _block(out, heading, lines, note=None):
    out += ["", "### " + heading, ""]
    if not lines:
        out.append("None.")
        return
    if note:
        out += [note, ""]
    out += lines


def pr_section(state):
    """The ``## Arbiter`` PR body section (BR-12), deterministic in the state's
    content: passes and observations in recorded order, findings in ``verify``
    order. Every field read from the state is validated or cut, because the
    session writes that file. Findings are listed by their final verdict, on
    the ``verify`` entry; rejections by pass, from each pass record, so one a
    later pass overtook still shows."""
    out = ["## Arbiter", ""]
    record = state.get("arbiter")
    if not (isinstance(record, dict) and record):
        out.append(NOT_RECORDED_LINE)
        return "\n".join(out) + "\n"
    passes = record.get("passes") if isinstance(record.get("passes"), list) else []
    passes = passes[:len(PASSES)]
    if passes:
        out += [
            "| Pass | Status | Skip reason | Arbiter family | " + " | ".join(_COUNT_HEADS) + " |",
            "|------|--------|-------------|----------------|" + "|".join(
                "-" * (len(head) + 2) for head in _COUNT_HEADS) + "|",
        ]
        out += [_pass_row(entry) for entry in passes]
    else:
        out.append("No arbiter pass was recorded.")
    refuted, cross_only, downgraded, unresolved = [], [], [], []
    for finding in RO._findings(state):
        verdict = finding.get("verdict") if isinstance(finding.get("verdict"), dict) else None
        if finding.get("disposition") == "unresolved":
            unresolved.append(_unresolved_line(finding))
        if verdict is None or "rejected" in verdict or "missing" in verdict:
            continue
        if CF.refuted(finding):
            target = cross_only if _cross_only(finding) else refuted
            target.append(_judged(finding, verdict, "Refuted"))
        elif verdict.get("verdict") == "downgraded" and _lower(verdict.get("severity"), finding.get("severity")):
            downgraded.append(_judged(finding, verdict, "Downgraded to %s" % verdict["severity"]))
    observations = record.get("observations") if isinstance(record.get("observations"), list) else []
    _block(out, "Refuted findings", refuted)
    _block(out, "Cross-family findings refuted on test evidence", cross_only, TEST_EVIDENCE_NOTE)
    _block(out, "Downgraded findings", downgraded)
    _block(out, "Rejected verdicts", _rejected_lines(passes))
    _block(out, "Unresolved after pass 2", unresolved)
    _block(out, "Observations", [_observation_item(o) for o in observations if isinstance(o, dict)])
    return "\n".join(out) + "\n"


def cmd_pr_section(args):
    sys.stdout.write(pr_section(CF.read_state(args.state)))
    return EXIT_OK


# --- CLI ---------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _pass_arg(parser):
    parser.add_argument("--pass", dest="pass_no", required=True, choices=[str(p) for p in PASSES])


def _parser():
    p = _Parser(prog="arbiter.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)
    s = sub.add_parser("scope", add_help=False)
    s.add_argument("--state", required=True)
    _pass_arg(s)
    s.add_argument("--declines")
    r = sub.add_parser("record", add_help=False)
    r.add_argument("--state", required=True)
    r.add_argument("--worktree", required=True)
    _pass_arg(r)
    r.add_argument("--input", required=True)
    r.add_argument("--arbiter-family")
    k = sub.add_parser("skip", add_help=False)
    k.add_argument("--state", required=True)
    _pass_arg(k)
    k.add_argument("--reason", required=True, choices=SKIP_COMMAND_REASONS)
    e = sub.add_parser("check-evidence", add_help=False)
    e.add_argument("--worktree", required=True)
    e.add_argument("--cite", required=True, action="append")
    c = sub.add_parser("check", add_help=False)
    c.add_argument("--state", required=True)
    g = sub.add_parser("pr-section", add_help=False)
    g.add_argument("--state", required=True)
    return p


COMMANDS = {
    "scope": cmd_scope,
    "record": cmd_record,
    "skip": cmd_skip,
    "check-evidence": cmd_check_evidence,
    "check": cmd_check,
    "pr-section": cmd_pr_section,
}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: arbiter.py %s ..." % "|".join(COMMANDS))
        return COMMANDS[args.command](args)
    except (UsageError, CF.UsageError) as exc:
        print("arbiter: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    except RO.RunOutcomeError as exc:
        print("arbiter: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
