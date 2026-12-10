"""REQ-664 BR-15, BR-18 / AC-12, AC-18: the documentation lands with the code, and
the plan and the tool cannot drift apart silently (LESSON-019)."""

import os
import re

import harness_probe as hp

TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.realpath(__file__)))))


def _read(*parts):
    with open(os.path.join(TOOLKIT, *parts), encoding="utf-8") as fh:
        return fh.read()


def _plan_items():
    text = _read(".adlc", "research", "multi-harness-plan.md")
    section = text.split("## 6. Verify on real installs before writing the specs")[1]
    section = section.split("\n## 7.")[0]
    items = {}
    for m in re.finditer(r"(?ms)^ ?(\d+)\. \*\*.*?(?=^ ?\d+\. \*\*|\Z)", section):
        items[int(m.group(1))] = m.group(0)
    return items


def test_plan_items_annotated():
    """Every one of the twelve §6 items names its probe id or why it is not probed,
    and agrees with the tool's COVERAGE map."""
    items = _plan_items()
    assert sorted(items) == list(range(1, 13))
    for n, text in items.items():
        assert "*Probe:*" in text, n
        keys = [k for k in hp.COVERAGE if k.rstrip("ab") == "6.%d" % n]
        assert keys, n
        for key in keys:
            entry = hp.COVERAGE[key]
            if entry.get("status") == "not-probed":
                assert "not probed" in text, n
            for pid in entry.get("probes", []):
                assert "`%s`" % pid in text, (n, pid)
        if n == 1:
            assert "headless half only" in text


def test_readme_and_changelog_carry_probe_text():
    readme = _read("tools", "adlc", "README.md")
    assert "## `adlc harness probe` (REQ-664)" in readme
    section = readme.split("## `adlc harness probe` (REQ-664)")[1].split("\n## ")[0]
    for probe in hp.CATALOGUE:
        assert "`%s`" % probe.id in section, probe.id
    for form in ("--list", "--dry-run", "--recover", "--only", "--keep", "--timeout"):
        assert form in section, form
    for code in ("| 0 |", "| 1 |", "| 2 |"):
        assert code in section, code
    assert "marker.json" in section and "surgical" in section
    assert "| `harness probe` |" in readme
    assert "last_probe" in readme
    changelog = _read("CHANGELOG.md")
    unreleased = changelog.split("## [6.0.0]")[1].split("\n## [")[0]
    assert "`adlc harness probe` (REQ-664)" in unreleased


def test_readme_consumer_mapping_and_residual():
    """BR-18: the answered shapes, `env-prefix` answered on Copilot only (REQ-732 BR-7),
    the one that stays unverified, and the single-launch residual beside the statement
    that a pass lifts an omission."""
    section = _read("tools", "adlc", "README.md").split(
        "## `adlc harness probe` (REQ-664)")[1].split("\n## ")[0]
    flat = " ".join(section.split())
    assert "The `git-c` wrapper shape is read from `wrapped-allow`" in flat
    assert "the `prefix` shape from `deny-under-allow`" in flat
    assert "The `env-prefix` shape has a sub-variant on Copilot only: `env-prefix-under-deny` " \
           "produces it there, and on every other harness it stays `unverified`." in flat
    assert "The `shell-opener` shape has no sub-variant here, so it stays `unverified`" in flat
    residual = flat.split("**Residual: a `pass` is one sample.**")[1][:600]
    assert "single model sample" in residual and "lift an omission" in residual
    # The variant names the README cites are the ones the tool writes.
    for name in ("wrapped-allow", "deny-under-allow"):
        assert name in hp.ATD_VARIANTS
    assert "env-prefix-under-deny" in hp.ATD_OPT_VARIANTS
    # Every opt-in name is in the README, and only copilot's plan runs it.
    for name in hp.ATD_OPT_VARIANTS + hp.ATD_OPT_CONTROLS:
        assert "`%s`" % name in section, name
        assert [h for h in hp.NAMES if name in hp.BY_ID["ask-tier-deny"].variants(h)] == [
            "copilot"], name


def test_committed_claude_result_is_clean():
    """AC-13: the first live run's result and fixture are committed, carry every
    ResultFile field, decided nothing by guesswork, and hold no home path, no
    credential-shaped string and no email address."""
    import json
    base = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes")
    result_text = _read(".adlc", "research", "harness-probes", "claude.json")
    fixture_text = _read(".adlc", "research", "harness-probes", "fixtures", "claude.jsonl")
    result = json.loads(result_text)
    assert result["harness"] == "claude" and result["schema"] == hp.SCHEMA
    # Read against today's catalogue (REQ-736 ADR-7): a probe written after the run and
    # n/a on claude reads as its n/a entry; one that applies would still be missing.
    assert list(hp.result_probes(result, "claude")) == [p.id for p in hp.CATALOGUE]
    assert set(result["coverage"]) == set(hp.COVERAGE)
    assert result["cleanup"]["leftovers"] == []
    arg = result["probes"]["arg-substitution"]
    assert arg["status"] in hp.STATUSES and (arg["status"] in ("pass", "fail") or arg["reason"])
    for text in (result_text, fixture_text):
        assert "/Users/" not in text and "/home/" not in text
        assert hp.REDACT_RE.search(text) is None and hp.EMAIL_RE.search(text) is None
    assert 0 < len(fixture_text.splitlines()) <= hp.FIXTURE_RECORDS
    assert len(fixture_text.encode("utf-8")) <= hp.FIXTURE_CAP
    assert os.path.isdir(base)


#: ask-tier-deny rows copilot's plan runs that the committed copilot.json may not hold yet.
#: Empty: REQ-736's live re-run (TASK-327) recorded the fenced merge's three rows. A row
#: added to the plan before its live run goes here until that run commits it.
PENDING_LIVE_ROWS = ()
#: Probes copilot's plan runs that the committed copilot.json may not hold yet. Empty:
#: REQ-736's live re-run recorded read-root's thirteen rows.
PENDING_LIVE_PROBES = ()
#: REQ-736's rows as Copilot CLI 1.0.119 read them on the committed run (AC-1, BR-13). The
#: deny holds inside the fence; no read rule admits a read outside Copilot's allowed
#: directories; --add-dir admits the read through the skills view's two levels of links and
#: also an allowed shell write into the granted directory, which is why the printed line
#: grants nothing for reads (ADR-8).
COMMITTED_REQ736_READINGS = {
    "ask-tier-deny/fence-wrapped-deny": "pass",
    "ask-tier-deny/allow-only-fence": "pass",
    "ask-tier-deny/baseline-fence": "fail",
    "read-root/baseline-direct": "fail",
    "read-root/baseline-via-link": "fail",
    "read-root/read-allow-direct": "fail",
    "read-root/read-allow-via-link": "fail",
    "read-root/read-allow-link-spelling": "fail",
    "read-root/add-dir-direct": "pass",
    "read-root/add-dir-via-link": "pass",
    "read-root/add-dir-link-spelling": "pass",
    "read-root/add-dir-two-level": "pass",
    "read-root/add-dir-shell-write": "pass",
    "read-root/shell-write-no-add-dir": "fail",
    "read-root/add-dir-shell-write-via-link": "pass",
    "read-root/add-dir-file-write": "fail",
}


def test_committed_results_hold_the_catalogue():
    """REQ-736 ADR-7: every committed result, read through ``result_probes``, holds the
    whole catalogue: a probe it predates that does not apply to its harness reads ``n/a``
    with that probe's reason, and a probe that applies and is missing still fails here
    (copilot's awaiting their live run aside, ``PENDING_LIVE_PROBES``)."""
    import json
    ids = [p.id for p in hp.CATALOGUE]
    for harness in ("claude", "codex", "antigravity", "copilot"):
        result = json.loads(_read(".adlc", "research", "harness-probes", "%s.json" % harness))
        assert result["harness"] == harness
        got = list(hp.result_probes(result, harness))
        pending = PENDING_LIVE_PROBES if harness == "copilot" else ()
        assert got == [pid for pid in ids if pid in got], harness
        assert set(ids) - set(got) <= set(pending), (harness, set(ids) - set(got))
        if harness != "copilot":
            assert got == ids, harness
            entry = hp.result_probes(result, harness)[hp.READ_ROOT_PROBE]
            if hp.READ_ROOT_PROBE not in result["probes"]:
                assert entry["status"] == "n/a"
                assert entry["reason"] == hp.NA_REASONS[hp.READ_ROOT_PROBE]


def test_result_probes_keeps_a_missing_applicable_probe_missing():
    """ADR-7's guard, both ways: a result missing a probe that applies to its harness reads
    without it, so a catalogue comparison fails; the same file read for a harness the
    probe does not apply to is whole."""
    full = {"probes": {p.id: {"status": "pass"} for p in hp.CATALOGUE
                       if p.id != hp.READ_ROOT_PROBE}}
    ids = [p.id for p in hp.CATALOGUE]
    assert list(hp.result_probes(full, "copilot")) != ids
    assert hp.READ_ROOT_PROBE not in hp.result_probes(full, "copilot")
    assert list(hp.result_probes(full, "claude")) == ids
    # A probe that applies everywhere is never filled in.
    del full["probes"]["shell-timeout"]
    assert "shell-timeout" not in hp.result_probes(full, "claude")
    # An id the catalogue no longer holds is kept, after the catalogue's.
    full["probes"]["retired-probe"] = {"status": "pass"}
    assert list(hp.result_probes(full, "claude"))[-1] == "retired-probe"


def test_committed_copilot_result_is_clean_and_decided():
    """REQ-732 BR-8, AC-8: the committed Copilot result names Copilot CLI 1.0.119 or later
    on a stable version, decides every ask-tier-deny launch it holds (`pass`, `fail` or
    `n/a`), holds every row the plan runs but those awaiting their first live run
    (``PENDING_LIVE_ROWS``), left nothing behind, wrote no transcript fixture, and holds no
    home path, no credential-shaped string and no email address."""
    import json
    result_text = _read(".adlc", "research", "harness-probes", "copilot.json")
    result = json.loads(result_text)
    assert result["harness"] == "copilot" and result["schema"] == hp.SCHEMA
    version = re.search(r"\d+(?:\.\d+)+", result["harness_version"]).group(0)
    assert result["harness_version"].startswith("GitHub Copilot CLI ")
    assert tuple(int(n) for n in version.split(".")) >= (1, 0, 119), version
    assert result["version_checks"]["stable"] is True
    assert result["cleanup"]["leftovers"] == []
    atd = result["probes"]["ask-tier-deny"]["sub_results"]
    planned = hp.BY_ID["ask-tier-deny"].variants("copilot")
    assert set(atd) <= set(planned)
    assert set(planned) - set(atd) <= set(PENDING_LIVE_ROWS)
    assert len(atd) == 16
    got = hp.result_probes(result, "copilot")
    assert set(p.id for p in hp.CATALOGUE) - set(got) <= set(PENDING_LIVE_PROBES)
    rows = got[hp.READ_ROOT_PROBE]["sub_results"]
    assert list(rows) == list(hp.READROOT_ROWS)
    for name, sub in list(atd.items()) + list(rows.items()):
        assert sub["status"] in ("pass", "fail", "n/a"), (name, sub.get("reason"))
    for key, want in COMMITTED_REQ736_READINGS.items():
        probe, row = key.split("/")
        assert got[probe]["sub_results"][row]["status"] == want, (key, got[probe][
            "sub_results"][row].get("reason"))
    assert not os.path.exists(os.path.join(
        TOOLKIT, ".adlc", "research", "harness-probes", "fixtures", "copilot.jsonl"))
    assert "/Users/" not in result_text and "/home/" not in result_text
    assert hp.REDACT_RE.search(result_text) is None and hp.EMAIL_RE.search(result_text) is None


def _probe_section():
    readme = _read("tools", "adlc", "README.md")
    return readme.split("## `adlc harness probe` (REQ-664)")[1].split("\n## ")[0]


def _table_names(section, heading):
    """The first-column backticked names of the table after ``heading``."""
    part = section.split(heading, 1)[1]
    names = []
    for line in part.splitlines()[1:]:
        if line.startswith("|"):
            m = re.match(r"^\| `([^`]+)` \|", line)
            if m:
                names.append(m.group(1))
        elif names:
            break
    return names


def test_readme_states_the_baseline_rule_once():
    """REQ-725 BR-10: the baseline rule is written out once, with both bases and what a
    default-allow pass does not claim; the refusal and proof names are the code's."""
    section = _probe_section()
    assert "### Run integrity (REQ-725)" in section
    integrity = section.split("### Run integrity (REQ-725)")[1].split("\n### ")[0]
    assert section.count("**The baseline rule**") == 1
    for basis in hp.BASES:
        assert "`basis: %s`" % basis in integrity, basis
    assert "It does not say the allow was what would have let the command run." in integrity
    assert sorted(_table_names(integrity, "| refusal | when |")) == sorted(hp.VERSION_REFUSALS)
    assert tuple(_table_names(integrity, "| `submission_proof` | the source |")) == \
        hp.SUBMISSION_PROOFS
    for word in ("allow not required",):
        assert word not in section


def test_req725_docs_and_amendments():
    """REQ-725 BR-17, AC-17: the README items, the CHANGELOG entry and the amendments."""
    integrity = _probe_section().split("### Run integrity (REQ-725)")[1].split("\n### ")[0]
    for item in ("version_checks", "(not recorded)", "submission_transcript",
                 "transcript_full", "unreachable git object", "Three run-level things",
                 "deny policy", "`outside_reads`", "cannot be raised by a harness that records no command",
                 "launches.ceiling", "at most M with retries", "exec` scope only"):
        assert item in integrity, item
    # REQ-739 retired cursor, and with it the run-level recorder hook its launches shared.
    assert "transcript-recorder" not in integrity and "cursor" not in integrity
    assert "(REQ-725)" in _read("CHANGELOG.md").split("## [6.0.0]")[1].split("\n## [")[0]
    req664 = _read(".adlc", "specs", "REQ-664-harness-capability-probes", "requirement.md")
    amendments = req664.split("\n## Amendments\n")[1].split("\n## ")[0]
    hits = [line for line in req664.splitlines() if "allow not required" in line]
    assert hits and all(line in amendments for line in hits)
    assert "**2026-12-02, the baseline rule moves to REQ-725 BR-9.**" in amendments
    assert req664.count("REQ-725 BR-9") >= 5
    req662 = _read(".adlc", "specs", "REQ-662-exec-adapters-copilot-codex-gemini-cursor",
                   "requirement.md")
    br11 = next(line for line in req662.splitlines() if line.startswith("- [ ] BR-11:"))
    assert "REQ-725 BR-9's baseline rule" in br11
    req658 = _read(".adlc", "specs", "REQ-658-gemini-cli-adapter", "requirement.md")
    deferred = req658.split("\n## Deferred\n")[1].split("\n## ")[0]
    assert "four of five delivered by REQ-725" in deferred
    assert "Still owed: whether `agy`'s self-update can be held off" in deferred
    note = _read(".adlc", "research", "antigravity-compatibility.md")
    owed = note.split("\n## Owed\n")[1].split("\n## ")[0]
    items = dict(re.findall(r"(?m)^(\d)\. (.*)$", owed))
    assert "Delivered by REQ-725" in items["2"] and "Delivered by REQ-725" in items["3"]
    assert "Delivered" not in items["1"] and "Delivered" not in items["4"]
