"""REQ-732 TASK-321: Copilot's measured records, its restore entries and its read allow.

- AC-9 (test half): a ``deny_under_allow`` record that reads ``pass`` or ``fail`` must equal
  the REQ-664 result file's sub-result. Only ``unverified`` is skipped (ADR-7).
- AC-10: with every record Copilot could pass reading ``pass``, ``git push``, ``git branch``
  and every ``git -C`` allow stay omitted, and the fidelity report still names them (ADR-8).
- AC-11: the printed line's read grant names each skill directory, ``partials/`` and
  ``templates/`` under ToolkitRoot and nothing else, resolved when it is printed, and the
  golden holds ``<toolkit root>`` (ADR-9).
- The loader takes ``fail`` and ``capabilities.printed_read_roots``, and refuses the key
  wherever no root is resolved at print time.

REQ-736 TASK-328: the grant's mechanism is ``capabilities.printed_read_grant`` (ADR-8).

- BR-10: ``read_grant_problem`` refuses a grant the ``read-root`` rows do not support, and
  the line, ``allowlist-fidelity`` and ``render --check`` follow it. Benign twin: rows that
  support the grant are accepted. These cases run over synthetic rows.
- BR-11, AC-9, AC-10: the shipped line grants by the mechanism the committed rows support,
  or by none, and carries no ``read(`` rule those rows show admits nothing. The skills-view
  spelling (BUG-314) is gone.
- BR-12: a grant moves no shell rule, under either mechanism.

REQ-732 TASK-323: the shipped records and the prose are the committed ``copilot.json``'s.

- AC-9, BR-9: each shipped record's ``result`` and ``harness_version`` equal the committed
  result's mapped sub-result, and the record check fails on a mismatch.
- AC-12, BR-14: the README warns against "Yes, and don't ask again" on a deny-tier base, and
  its Copilot section states the measured results with the version.
- AC-13, BR-15, BR-16: the adapter header names the result file and version, REQ-656's OQ-1
  is answered, and ``dogfood.md``'s ``gh pr merge`` sentence is corrected.

Adapters and result files are built under ``tmp_path`` from the shipped ones, which are
never edited. No copilot binary runs here.
"""

import copy
import inspect
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

import pytest

import harness_adapter as ha
import harness_probe as hp
import harness_render as hr

HERE = os.path.dirname(os.path.abspath(__file__))
ADLC = os.path.join(os.path.dirname(HERE), "adlc.py")
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
COPILOT_YML = os.path.join(TOOLKIT, "harness", "copilot.yml")
#: The test-only adapter whose permissions surface is rendered (REQ-739 ADR-4).
VIAFIX_YML = os.path.join(HERE, "fixtures", "harness", "viafix.yml")
ANTIGRAVITY_YML = os.path.join(TOOLKIT, "harness", "antigravity.yml")
FAKE_PREFIX_YML = os.path.join(HERE, "fixtures", "harness", "fake-prefix.yml")
GOLDEN = os.path.join(TOOLKIT, "harness", "copilot", "rendered", "printed-permissions.txt")
VERSION = "1.0.119"
SHAPES = ("prefix", "git-c", "env-prefix", "shell-opener")
#: The REQ-664 sub-result each shape's record is read from; ``shell-opener`` has none.
VARIANTS = {"prefix": "deny-under-allow", "git-c": "wrapped-allow",
            "env-prefix": "env-prefix-under-deny"}
#: The allows REQ-732 BR-10 keeps omitted, as ``(entry, command)`` findings.
NEVER_RESTORED = (("git.read", "git branch"), ("git.write", "git push"), ("git.read", "git -C"),
                  ("git.write", "git -C"), ("git.config.identity", "git -C"))


# --------------------------------------------------------------------------- helpers
def perms():
    return ha.load_permissions(ha.permissions_path(TOOLKIT))


def copilot():
    return ha.load_adapter(COPILOT_YML, toolkit=TOOLKIT)


def write_variant(tmp_path, src_path, text):
    folder = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    folder.mkdir()
    path = folder / os.path.basename(src_path)
    path.write_text(text, encoding="utf-8")
    return str(path)


def variant(tmp_path, src_path, edits):
    """A copy of ``src_path`` with ``(old, new)`` edits, same basename."""
    text = open(src_path, encoding="utf-8").read()
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new, 1)
    return write_variant(tmp_path, src_path, text)


def with_records(tmp_path, results, drop=()):
    """Copilot with each ``{shape: result}`` record set at :data:`VERSION`, and every other
    record ``unverified``, so the shipped readings play no part, loaded.

    ``drop`` removes ``accepted_fidelity`` lines, so a finding they declared fails."""
    text = open(COPILOT_YML, encoding="utf-8").read()
    for shape in SHAPES:
        rec = re.compile(r"^(    %s: )\{[^}\n]*\}$" % re.escape(shape), re.M)
        assert len(rec.findall(text)) == 1, shape
        value = ("%s, harness_version: \"%s\"" % (results[shape], VERSION) if shape in results
                 else "unverified, harness_version: unverified")
        text = rec.sub(lambda m: m.group(1) + "{mechanism: deny, result: %s, source: probe}"
                       % value, text)
    for line in drop:
        assert line in text, line
        text = text.replace(line, "", 1)
    return ha.load_adapter(write_variant(tmp_path, COPILOT_YML, text), toolkit=TOOLKIT)


#: ``read-root`` rows that support every printed read grant at once (REQ-736 ADR-8). A
#: synthetic reading, so a test that needs a grant kept depends on no committed row.
SUPPORTS_EVERY_GRANT = {"add-dir-two-level": "pass", "add-dir-shell-write": "fail",
                        "add-dir-shell-write-via-link": "fail", "add-dir-file-write": "fail",
                        "read-allow-direct": "pass", "read-allow-via-link": "pass"}


def read_root_entry(rows):
    """A ``read-root`` probe entry whose sub-results read ``{row: status}``. A write row's
    ``fail`` carries the refusal class the probe records beside it (LESSON-847)."""
    def entry(row, status):
        sub = {"status": status}
        if row in hr.ADD_DIR_WRITE_ROWS and status == "fail":
            sub["evidence"] = {"refusal": "denied-no-approval"}
        return sub
    return {"status": "pass", "sub_results": {row: entry(row, s) for row, s in rows.items()}}


def result_file(subs, version=VERSION, read_root=SUPPORTS_EVERY_GRANT):
    """A REQ-664 result whose ``ask-tier-deny`` sub-results read ``{variant: status}``, and
    whose ``read-root`` rows read ``read_root`` (none for ``None``)."""
    result = {"harness_version": version, "probes": {"ask-tier-deny": {"sub_results": {
        name: {"status": status, "basis": "allow-necessary"} for name, status in subs.items()}}}}
    if read_root is not None:
        result["probes"]["read-root"] = read_root_entry(read_root)
    return result


def supporting(rows=SUPPORTS_EVERY_GRANT):
    """The committed result with its ``read-root`` rows replaced by ``rows``: the shell
    records read as shipped, the grant as these synthetic rows say."""
    result = copy.deepcopy(committed_result())
    result["probes"]["read-root"] = read_root_entry(rows)
    return result


def record_failures(adapter, result, shape):
    _findings, failures = hr.fidelity(adapter, perms(), result)
    return [m for m in failures if m.startswith("copilot: deny_under_allow.%s " % shape)]


#: The shipped adapter's read keys, whatever value the measurement gave them.
_READ_KEYS = re.compile(r"^  printed_read_(?:roots|grant):.*\n", re.M)


def copilot_text(grant):
    """``harness/copilot.yml`` with its read keys replaced: the three roots granted by
    ``grant``, or no read key at all for ``None``. The shipped value plays no part."""
    text = _READ_KEYS.sub("", read(COPILOT_YML))
    assert text.count("\ncapabilities:\n") == 1
    if grant is not None:
        text = text.replace("\ncapabilities:\n", "\ncapabilities:\n  printed_read_roots: "
                            "[skills, partials, templates]\n  printed_read_grant: %s\n" % grant)
    return text


def with_grant(tmp_path, grant):
    """Copilot, the three roots granted by ``grant`` (none for ``None``), loaded."""
    return ha.load_adapter(write_variant(tmp_path, COPILOT_YML, copilot_text(grant)),
                           toolkit=TOOLKIT)


def is_grant(flag, value):
    """Whether one ``(flag, value)`` pair of the printed line is a read grant."""
    return flag == "--add-dir" or (flag == "--allow-tool" and value.startswith("read("))


def grants(line):
    """The printed line's read grant, as ``(flag, value)`` pairs in order."""
    tokens = shlex.split(line)
    return [(f, v) for f, v in zip(tokens[1::2], tokens[2::2]) if is_grant(f, v)]


def tokens_without_grant(line):
    """The printed line's tokens with every read grant pair removed."""
    tokens = shlex.split(line)
    out = [tokens[0]]
    for flag, value in zip(tokens[1::2], tokens[2::2]):
        if not is_grant(flag, value):
            out += [flag, value]
    return out


def expected_grant(grant, root):
    """The ``(flag, value)`` pairs a line granting by ``grant`` under ``root`` carries: each
    skill, then partials and templates. Derived here from the directories, not from
    ``hr.read_paths``."""
    names = sorted(e for e in os.listdir(TOOLKIT)
                   if os.path.isfile(os.path.join(TOOLKIT, e, "SKILL.md")))
    assert "proceed" in names and "spec" in names
    dirs = ["%s/%s" % (root, n) for n in names + ["partials", "templates"]]
    if grant is None:
        return []
    if grant == "add-dir":
        return [("--add-dir", d) for d in dirs]
    return [("--allow-tool", "read(%s/**)" % d) for d in dirs]


def live_line(tmp_path):
    """``adlc harness render --harness copilot`` as an operator runs it, its printed line."""
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run([sys.executable, ADLC, "harness", "render", "--harness", "copilot",
                           "--dry-run"], cwd=str(proj), env=env, capture_output=True, text=True,
                          timeout=120)
    assert proc.returncode == 0, proc.stderr
    lines = [line for line in proc.stdout.splitlines() if line.startswith("copilot ")]
    assert len(lines) == 1, proc.stdout
    return lines[0]


# --------------------------------------------------------------------------- AC-9
@pytest.mark.parametrize("shape", ["prefix", "git-c", "env-prefix"])
@pytest.mark.parametrize("recorded", ["pass", "fail"])
def test_fail_and_pass_records_need_a_matching_sub_result(tmp_path, shape, recorded):
    """A measured record equals its sub-result or the fidelity check fails, whichever value
    it holds: a `fail` nobody compared would be the hand-set record BR-9 forbids."""
    adapter = with_records(tmp_path, {shape: recorded})
    name = VARIANTS[shape]
    other = "fail" if recorded == "pass" else "pass"

    missing = record_failures(adapter, result_file({}), shape)
    assert missing and "has no ask-tier-deny/%s entry" % name in missing[0], missing
    assert any("no REQ-664 result file" in m for m in record_failures(adapter, None, shape))
    differs = record_failures(adapter, result_file({name: other}), shape)
    assert differs and "record says %r" % recorded in differs[0], differs
    moved = record_failures(adapter, result_file({name: recorded}, version="1.0.120"), shape)
    assert moved and "harness_version" in moved[0], moved

    # The matching sub-result: no failure anywhere, and the never_restore entries still hold.
    _findings, failures = hr.fidelity(adapter, perms(), result_file({name: recorded}))
    assert failures == []


@pytest.mark.parametrize("recorded", ["pass", "fail"])
def test_a_shape_with_no_producer_cannot_be_measured(tmp_path, recorded):
    """`shell-opener` has no REQ-664 producer, so a `pass` or a `fail` on it is refused."""
    adapter = with_records(tmp_path, {"shell-opener": recorded})
    failures = record_failures(adapter, result_file({"deny-under-allow": recorded}),
                               "shell-opener")
    assert failures and "has no REQ-664 producer" in failures[0], failures


def test_unverified_records_are_skipped(tmp_path):
    adapter = with_records(tmp_path, {shape: "unverified" for shape in SHAPES})
    contradicting = result_file({name: "fail" for name in VARIANTS.values()}, version="9.9.9")
    for result in (None, contradicting):
        _findings, failures = hr.fidelity(adapter, perms(), result)
        assert not [m for m in failures if "deny_under_allow" in m], failures


# --------------------------------------------------------------------------- AC-10
def test_no_pass_restores_git_push_branch_or_git_c(tmp_path):
    """Every record Copilot could pass reads a valid pass: the printed line is still the
    golden, and the fidelity report still names each omitted allow as inexpressible."""
    passing = {"prefix": "pass", "git-c": "pass", "env-prefix": "pass"}
    result = result_file({VARIANTS[s]: "pass" for s in passing})
    adapter = with_records(tmp_path, passing)
    assert hr.restore_ok(adapter, "prefix", "printed", result)
    assert hr.restore_ok(adapter, "git-c", "printed", result)

    # The synthetic read-root rows support any grant, so the shipped one stays on the line.
    body = hr.printed_text(adapter, TOOLKIT, result, read_root="<toolkit root>")[0]
    assert body == open(GOLDEN, encoding="utf-8").read()
    allows = [v for f, v in zip(shlex.split(body)[1::2], shlex.split(body)[2::2])
              if f == "--allow-tool"]
    for absent in ("shell(git push:*)", "shell(git branch:*)", "shell(git -C:*)"):
        assert absent not in allows, absent

    findings, failures = hr.fidelity(adapter, perms(), result)
    assert failures == []
    reported = {(f.entry, f.command) for f in findings if f.verdict == "inexpressible"}
    assert set(NEVER_RESTORED) <= reported
    # They are reported, not hidden: with their declarations gone, the check fails on each.
    bare = with_records(tmp_path, passing, drop=(
        '  "git.read:git branch": {user: inexpressible, exec: inexpressible}\n',
        '  "git.write:git push": {user: inexpressible, exec: inexpressible}\n'))
    _findings, failures = hr.fidelity(bare, perms(), result)
    for entry, command in (("git.read", "git branch"), ("git.write", "git push")):
        assert any("%s [%s] is inexpressible" % (entry, command) in m for m in failures), \
            (entry, failures)


# --------------------------------------------------------------------------- AC-11
def test_printed_line_grants_measured_dirs_only(tmp_path):
    """REQ-736 BR-10, BR-11, AC-9, AC-10, over the committed rows and adapter: the line
    grants by a mechanism the committed `read-root` rows support, or by none when they
    support none. On Copilot CLI 1.0.119 they support none: no read rule admits a read
    outside Copilot's allowed directories (read-allow-* fail), and `--add-dir` also lets an
    allowed `cp` write into the granted directory (add-dir-shell-write* pass). So the shipped
    line carries no `read(` allow and no `--add-dir`, and either grant, declared, is refused
    against the committed result. The golden holds no home path."""
    result = committed_result()
    statuses = {row: sub.get("status") for row, sub in
                result["probes"][hr.READ_ROOT_PROBE]["sub_results"].items()}
    assert set(statuses) == set(hp.READROOT_ROWS)
    supported = [g for g in ha.PRINTED_READ_GRANTS
                 if all(statuses.get(row) == want for row, want in hr.READ_GRANT_NEEDS[g])]
    adapter = copilot()
    caps = adapter["capabilities"]
    grant = caps.get("printed_read_grant")
    # The rule: a supported mechanism is the one declared, and none is declared without one.
    if supported:
        assert grant in supported, (grant, supported)
        assert caps["printed_read_roots"] == ["skills", "partials", "templates"]
    else:
        assert grant is None and "printed_read_roots" not in caps, \
            "no mechanism the rows measure admits the read: the line grants nothing"
    assert hr.read_grant_problem(adapter, result) is None

    # The reading on 1.0.119: neither mechanism is supported, each refused by its own row,
    # so a later edit that declares either one fails the fidelity check.
    assert committed_version() == VERSION
    assert supported == [] and grant is None
    for name, row in (("add-dir", "add-dir-shell-write"), ("read-rule", "read-allow-direct")):
        problem = hr.read_grant_problem(with_grant(tmp_path, name), result)
        assert problem and "read-root/%s" % row in problem, (name, problem)
        assert refused(with_grant(tmp_path, name), result), name
    assert statuses["add-dir-two-level"] == "pass", "the residual is the write, not the read"
    assert statuses["shell-write-no-add-dir"] == "fail"

    live = live_line(tmp_path)
    golden = read(GOLDEN)
    assert golden.endswith("\n") and golden.count("\n") == 1
    root = ha.toolkit_dir()
    assert os.path.isabs(root)
    for line, where in ((live, root), (golden.rstrip("\n"), "<toolkit root>")):
        tokens = shlex.split(line)
        assert tokens[0] == "copilot"
        # Allow and deny flags only: no --add-dir, no --allow-all-tools, nothing else.
        assert set(tokens[1::2]) == {"--allow-tool", "--deny-tool"}, line
        values = tokens[2::2]
        assert {v.split("(", 1)[0] for v in values} == {"shell"}, "no read, no write, no url"
        assert grants(line) == expected_grant(grant, where) == []
        # BR-11: nothing named through the skills view, and no toolkit path at all.
        assert "<skills view>" not in line and ".agents/skills" not in line
        assert where not in line and "<toolkit root>" not in line

    # The golden holds no machine's path.
    assert root not in golden
    assert not re.search(r"/(Users|home|root|private)/|~", golden)
    # BR-12: the shell flags are those of an adapter that declares no read root.
    plain = hr.printed_text(with_grant(tmp_path, None), TOOLKIT, result,
                            read_root="<toolkit root>")[0]
    assert shlex.split(golden) == shlex.split(plain) == tokens_without_grant(live)

    # BR-14's adapter half: the comment at the capabilities block cites the rows and the
    # version, and BUG-314's skills-view note is gone.
    text = read(COPILOT_YML)
    for words in ("read-allow-direct", "add-dir-shell-write", "shell-write-no-add-dir",
                  "GitHub Copilot CLI %s" % VERSION):
        assert words in text, words
    assert "<skills view>" not in text and "matches unresolved (BUG-314)" not in text

    # render --check, render-parity and allowlist-fidelity, as the lint runs them.
    assert [r for r in hr.parity(TOOLKIT) if r[3] != "in-parity"] == []
    paths = ha.shipped_adapter_paths(TOOLKIT)
    results = {os.path.splitext(os.path.basename(p))[0]: os.path.join(
        TOOLKIT, ".adlc", "research", "harness-probes",
        os.path.splitext(os.path.basename(p))[0] + ".json") for p in paths}
    _lines, failures = hr.fidelity_report(paths, results, toolkit=TOOLKIT)
    assert failures == []


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_grant_names_skill_dirs_partials_and_templates_only(tmp_path, monkeypatch, grant):
    """REQ-736 ADR-8, REQ-732 ADR-9, over synthetic rows: either mechanism grants each
    skill directory, `partials/` and `templates/` and nothing else, first on the line, and
    names nothing through the skills view (BUG-314's spelling is gone, BR-11)."""
    monkeypatch.setenv("HOME", "/h/op")
    line = hr.printed_text(with_grant(tmp_path, grant), TOOLKIT, supporting(),
                           read_root="/r")[0]
    want = expected_grant(grant, "/r")
    assert grants(line) == want and want
    tokens = shlex.split(line)
    assert list(zip(tokens[1::2], tokens[2::2]))[:len(want)] == want
    values = tokens[2::2]
    assert "/r" not in values and "read(/r/**)" not in values
    for private in (".git", ".claude", "tools", ".adlc", "agents"):
        assert not [v for v in values if v.startswith("/r/%s" % private) or
                    v.startswith("read(/r/%s" % private)], private
    assert "/h/op" not in line and ".agents/skills" not in line
    # Only the grant's own flag is new: --add-dir carries no read rule, and a read rule
    # comes with no --add-dir.
    other = "--allow-tool" if grant == "add-dir" else "--add-dir"
    assert not [f for f, v in grants(line) if f == other]


def test_no_skills_view_spelling_remains():
    """REQ-736 BR-11: the renderer's skills-view spelling (BUG-314's `skills_mount`, the
    `mount` of `read_paths`, `mount_root` and the `<skills view>` placeholder) is gone."""
    assert not hasattr(hr, "skills_mount")
    assert list(inspect.signature(hr.read_paths).parameters) == ["names", "root", "toolkit"]
    assert "mount_root" not in inspect.signature(hr.printed_text).parameters
    source = inspect.getsource(hr)
    for gone in ("<skills view>", "skills_mount", "mount_root"):
        assert gone not in source, gone
    assert hr.read_paths(["partials"], "/r", TOOLKIT) == ["/r/partials"]
    assert ["read(%s/**)" % p for p in hr.read_paths(["skills", "partials", "templates"], "/r",
                                                     TOOLKIT)] == \
        [v for _f, v in expected_grant("read-rule", "/r")]


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_the_read_root_is_resolved_only_when_printed(tmp_path, grant):
    adapter = with_grant(tmp_path, grant)
    result = supporting()
    first = expected_grant(grant, "/r")[0]
    assert shlex.split(hr.printed_text(adapter, TOOLKIT, result, read_root="/r")[0])[1:3] == \
        list(first)
    resolved = expected_grant(grant, ha.toolkit_dir())[0]
    assert hr.printed_text(adapter, TOOLKIT, result)[0].startswith(
        "copilot %s %s " % (resolved[0], shlex.quote(resolved[1])))
    rules, _findings, extras = hr.render_permissions(adapter, perms(), "printed")
    assert extras["read_roots"] == ["skills", "partials", "templates"]
    assert extras["read_grant"] == grant
    assert "read_paths" not in extras
    # No rule carries it, so the fidelity judge never reads it as a shell entry.
    assert not [r for r in rules if "read(" in hr._cmd(r.spelling) or
                r.spelling[:1] == ("read",) or "--add-dir" in r.spelling]
    name = first[1].split("/r/", 1)[1].rstrip("/*)")
    # A shell-quoted path stays one token.
    spaced = hr.printed_text(adapter, TOOLKIT, result, read_root="/a b/it's")[0]
    assert shlex.split(spaced)[2] == expected_grant(grant, "/a b/it's")[0][1]
    assert name in shlex.split(spaced)[2]
    if grant == "read-rule":
        # Copilot reads `*`, `?` and `[` in a path as globs; bracketed, each names itself only.
        globbed = hr.printed_text(adapter, TOOLKIT, result, read_root="/x*/y?/[z]")[0]
        assert shlex.split(globbed)[2] == "read(/x[*]/y[?]/[[]z]/%s/**)" % name
    else:
        # A directory flag cannot bracket one, and whether it reads one as a pattern is
        # unmeasured, so it is refused.
        for root in ("/x*/tk", "/x/y?", "/x/[z]"):
            with pytest.raises(hr.RenderError, match="clone the toolkit to a path without it"):
                hr.printed_text(adapter, TOOLKIT, result, read_root=root)
    # A character the help does not say how to match is refused, not printed.
    for root in ("/x/{a,b}/tk", "/x/code (old)/tk", "/x/a!b", "/x/a+b", "/x/a@b",
                 "/x/a\\b", "/x/a\\*b"):
        with pytest.raises(hr.RenderError, match="clone the toolkit to a path without it"):
            hr.printed_text(adapter, TOOLKIT, result, read_root=root)


def test_format_refuses_read_paths_with_no_grant():
    """A read root reaching the format with no mechanism is refused, never guessed."""
    extras = {"binary": "copilot", "read_paths": ["/r/partials"]}
    for grant in (None, "read"):
        with pytest.raises(hr.RenderError, match="no capabilities.printed_read_grant"):
            hr.format_copilot_flags([], dict(extras, read_grant=grant), None)
    assert hr.format_copilot_flags([], {"binary": "copilot"}, None) == "copilot\n"


# --------------------------------------------------------------------------- REQ-736 ADR-8
def refused(adapter, result):
    """The grant failures the fidelity check reports for ``adapter`` under ``result``."""
    _findings, failures = hr.fidelity(adapter, perms(), result)
    return [m for m in failures if "capabilities.printed_read_grant" in m]


def test_read_root_probe_name_is_the_probes():
    """The renderer names the probe whose rows decide the grant without importing the
    probe: the two names are one."""
    assert hr.READ_ROOT_PROBE == hp.READ_ROOT_PROBE


def test_read_grant_needs_name_probe_rows():
    """The renderer imports nothing from the probe, so the row names are held equal here:
    each row a grant needs is one the probe runs, and ``add-dir`` needs every row the probe
    asks a write into the granted directory by (``rule`` ``add-dir``, ``ask`` not ``read``)
    to read ``fail``, so a write row added to the probe fails here until the grant reads it
    (LESSON-935)."""
    assert tuple(hr.READ_GRANT_NEEDS) == ha.PRINTED_READ_GRANTS
    for grant, needs in hr.READ_GRANT_NEEDS.items():
        for row, want in needs:
            assert row in hp.READROOT_ROWS, (grant, row)
            assert want in ("pass", "fail")
    probe_writes = tuple(name for name, row in hp.READROOT_SPECS.items()
                         if row.rule == "add-dir" and row.ask != "read")
    assert hr.ADD_DIR_WRITE_ROWS == probe_writes
    assert len(probe_writes) == 3 and "add-dir-file-write" in probe_writes
    assert dict(hr.READ_GRANT_NEEDS["add-dir"]) == dict(
        [("add-dir-two-level", "pass")] + [(row, "fail") for row in probe_writes])
    assert set(SUPPORTS_EVERY_GRANT) == {row for needs in hr.READ_GRANT_NEEDS.values()
                                         for row, _w in needs}


def test_add_dir_grant_needs_the_file_write_refused(tmp_path):
    """LESSON-935, REQ-736 ADR-8: a re-probe in which the file-creation tool writes into the
    granted directory unprompted takes ``add-dir`` off, with both shell writes still
    refused. Benign twin: the same rows with the file write refused keep it."""
    adapter = with_grant(tmp_path, "add-dir")
    assert hr.read_grant_problem(adapter, supporting()) is None
    rows = dict(SUPPORTS_EVERY_GRANT, **{"add-dir-file-write": "pass"})
    assert rows["add-dir-shell-write"] == rows["add-dir-shell-write-via-link"] == "fail"
    problem = hr.read_grant_problem(adapter, supporting(rows))
    assert problem and "read-root/add-dir-file-write" in problem and "'pass'" in problem
    assert grants(hr.printed_text(adapter, TOOLKIT, supporting(rows), read_root="/r")[0]) == []


@pytest.mark.parametrize("row", hr.ADD_DIR_WRITE_ROWS)
def test_add_dir_grant_needs_a_refusal_behind_each_write_fail(tmp_path, row):
    """LESSON-847, REQ-736 ADR-8: a write row's ``fail`` supports ``add-dir`` only with the
    refusal class the probe records beside it. The same row reading ``fail`` with no
    ``evidence.refusal``, or an empty one, refuses the grant and takes it off the line.
    Benign twin: with the class on record the grant stands."""
    adapter = with_grant(tmp_path, "add-dir")
    ok = supporting()
    assert ok["probes"]["read-root"]["sub_results"][row]["evidence"]["refusal"]
    assert hr.read_grant_problem(adapter, ok) is None
    for evidence in (None, {}, {"refusal": ""}, {"refusal": None}):
        bad = supporting()
        sub = bad["probes"]["read-root"]["sub_results"][row]
        if evidence is None:
            del sub["evidence"]
        else:
            sub["evidence"] = evidence
        problem = hr.read_grant_problem(adapter, bad)
        assert problem and "read-root/%s" % row in problem and "evidence.refusal" in problem
        assert grants(hr.printed_text(adapter, TOOLKIT, bad, read_root="/r")[0]) == []


#: Every row each grant needs, flipped to each reading it must not have: ``pass``, ``fail``
#: and ``unknown``, the one it needs left out.
GRANT_FLIPS = [(grant, row, status) for grant, needs in hr.READ_GRANT_NEEDS.items()
               for row, want in needs for status in ("pass", "fail", "unknown")
               if status != want]


@pytest.mark.parametrize("grant, row, status", GRANT_FLIPS)
def test_read_grant_problem_refuses_unsupported_grant(tmp_path, grant, row, status):
    """REQ-736 BR-10, ADR-8, LESSON-887: a row that does not read what the grant needs
    refuses it, for every row of both mechanisms and every reading but the needed one, and
    the line, `allowlist-fidelity` and the remedy follow. Benign twin: the same rows,
    unflipped, are accepted and the grant is on the line."""
    assert len(GRANT_FLIPS) == 2 * sum(len(n) for n in hr.READ_GRANT_NEEDS.values())
    adapter = with_grant(tmp_path, grant)
    rows = dict(SUPPORTS_EVERY_GRANT)
    ok = supporting(rows)
    assert hr.read_grant_problem(adapter, ok) is None
    assert refused(adapter, ok) == []
    body, _findings, remedies = hr.printed_text(adapter, TOOLKIT, ok, read_root="/r")
    assert grants(body) == expected_grant(grant, "/r")
    assert not [r for r in remedies if "printed_read_grant" in r]

    rows[row] = status
    bad = supporting(rows)
    problem = hr.read_grant_problem(adapter, bad)
    assert problem and "read-root/%s" % row in problem and repr(status) in problem, problem
    assert [m for m in refused(adapter, bad) if problem in m], refused(adapter, bad)
    # Refusing takes the grant off the line and adds nothing; the remedy says so.
    body, _findings, remedies = hr.printed_text(adapter, TOOLKIT, bad, read_root="/r")
    assert grants(body) == []
    assert tokens_without_grant(body) == shlex.split(
        hr.printed_text(with_grant(tmp_path, None), TOOLKIT, bad, read_root="/r")[0])
    assert [r for r in remedies if problem in r and "grants no toolkit reads" in r], remedies


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_read_grant_problem_refuses_a_missing_row_or_probe(tmp_path, grant):
    """A grant no committed row measured is refused: no result, no `read-root` probe, its
    probe entry carried as `not-run-this-version`, or one row it needs missing."""
    adapter = with_grant(tmp_path, grant)
    no_probe = copy.deepcopy(committed_result())
    no_probe["probes"].pop(hr.READ_ROOT_PROBE, None)
    not_run = copy.deepcopy(no_probe)
    not_run["probes"][hr.READ_ROOT_PROBE] = {"status": "unknown",
                                            "reason": "not-run-this-version"}
    cases = [(None, "no REQ-664 result file"), (no_probe, "has no read-root probe"),
             (not_run, "has no read-root probe")]
    for row, _want in hr.READ_GRANT_NEEDS[grant]:
        rows = dict(SUPPORTS_EVERY_GRANT)
        del rows[row]
        cases.append((supporting(rows), "read-root/%s" % row))
    for result, words in cases:
        problem = hr.read_grant_problem(adapter, result)
        assert problem and words in problem, (words, problem)
        assert refused(adapter, result), words
        assert grants(hr.printed_text(adapter, TOOLKIT, result, read_root="/r")[0]) == []


def test_no_declared_grant_is_no_problem(tmp_path):
    """An adapter that grants no reads needs no row, and gains nothing from rows that would
    support a grant (ADR-9: the check never puts anything on the line)."""
    adapter = with_grant(tmp_path, None)
    for result in (None, supporting(), result_file({}, read_root=None)):
        assert hr.read_grant_problem(adapter, result) is None
        assert refused(adapter, result) == []
        assert grants(hr.printed_text(adapter, TOOLKIT, result, read_root="/r")[0]) == []


def _toolkit_copy(tmp_path, grant, rows):
    """A toolkit copy whose Copilot adapter grants by ``grant`` and whose committed result
    carries ``rows`` as its read-root rows, goldens rewritten."""
    tk = tmp_path / "tk"
    for d in ("harness", "templates", "agents", ".claude", "partials", *hr.skill_names(TOOLKIT),
              os.path.join("tools", "adlc")):
        shutil.copytree(os.path.join(TOOLKIT, d), str(tk / d),
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
    (tk / "harness" / "copilot.yml").write_text(copilot_text(grant), encoding="utf-8")
    probes = tk / ".adlc" / "research" / "harness-probes"
    probes.mkdir(parents=True)
    (probes / "copilot.json").write_text(json.dumps(supporting(rows)), encoding="utf-8")
    hr.write_goldens(str(tk))
    return tk


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_render_check_and_lint_report_a_refused_grant(tmp_path, grant):
    """ADR-8: `render --check` (`parity`) and the `render-parity` lint fail on a grant the
    rows refuse, and keep failing once the goldens are rewritten without it, so a re-probe
    that flips a row takes the grant off without anyone having to remember to. Benign twin:
    rows that support it leave every golden in parity."""
    sys.path.insert(0, os.path.join(TOOLKIT, "tools", "lint-skills"))
    import check
    tk = _toolkit_copy(tmp_path, grant, SUPPORTS_EVERY_GRANT)
    golden = tk / "harness" / "copilot" / "rendered" / "printed-permissions.txt"
    assert grants(golden.read_text(encoding="utf-8")) == expected_grant(grant, "<toolkit root>")
    assert [r for r in hr.parity(str(tk)) if r[3] != "in-parity"] == []
    assert check.check_render_parity(tk) == []

    rows = dict(SUPPORTS_EVERY_GRANT)
    row, want = hr.READ_GRANT_NEEDS[grant][-1]
    rows[row] = {"pass": "fail", "fail": "pass"}[want]
    (tk / ".adlc" / "research" / "harness-probes" / "copilot.json").write_text(
        json.dumps(supporting(rows)), encoding="utf-8")
    for rewritten in (False, True):
        if rewritten:
            assert hr.write_goldens(str(tk)) == [os.path.join(
                "harness", "copilot", "rendered", "printed-permissions.txt")]
            assert grants(golden.read_text(encoding="utf-8")) == []
        bad = [r for r in hr.parity(str(tk)) if r[3] != "in-parity"]
        flagged = [r for r in bad if r[3] == hr.GRANT_REFUSED]
        assert [(r[0], r[2]) for r in flagged] == [("copilot", "harness/copilot.yml")], bad
        assert "read-root/%s" % row in flagged[0][4]
        drifted = [r[2] for r in bad if r[3] == "drifted"]
        assert drifted == ([] if rewritten else [
            "harness/copilot/rendered/printed-permissions.txt"]), bad
        lint = [f for f in check.check_render_parity(tk) if hr.GRANT_REFUSED in f.message]
        assert [f.file for f in lint] == ["harness/copilot.yml"]
        assert "read-root/%s" % row in lint[0].message and "drop printed_read_grant" in \
            lint[0].message


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_read_grant_widens_no_shell_rule(tmp_path, grant):
    """REQ-736 BR-12: a directory grant adds no `--allow-tool 'shell(...)'` and moves no
    shell allow or deny: the line with it, its grant removed, is the line without it, and
    the fidelity findings are the same. Only the grant's own pairs are new."""
    result = supporting()
    granted = with_grant(tmp_path, grant)
    plain = with_grant(tmp_path, None)
    with_line = hr.printed_text(granted, TOOLKIT, result, read_root="/r")[0]
    without = hr.printed_text(plain, TOOLKIT, result, read_root="/r")[0]
    new = grants(with_line)
    assert new == expected_grant(grant, "/r") and grants(without) == []
    assert not [v for _f, v in new if "shell(" in v or "write(" in v or "url(" in v]
    assert tokens_without_grant(with_line) == shlex.split(without)

    def shell_pairs(line):
        tokens = shlex.split(line)
        return sorted((f, v) for f, v in zip(tokens[1::2], tokens[2::2])
                      if v.startswith("shell("))
    assert shell_pairs(with_line) == shell_pairs(without)
    assert "--allow-all-tools" not in with_line and "--yolo" not in with_line
    for scope in ha.RENDER_SCOPES:
        a_rules, a_findings, _x = hr.render_permissions(granted, perms(), scope, result)
        b_rules, b_findings, _y = hr.render_permissions(plain, perms(), scope, result)
        assert [r.as_dict() for r in a_rules] == [r.as_dict() for r in b_rules], scope
        assert [f.format() for f in a_findings] == [f.format() for f in b_findings], scope


# --------------------------------------------------------------------------- loader
@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_loader_takes_printed_read_roots_and_fail(tmp_path, grant):
    assert ha.PRINTED_READ_ROOTS == ("skills", "partials", "templates")
    assert ha.PRINTED_READ_GRANTS == ("add-dir", "read-rule")
    assert ha.DUA_RESULTS == ("pass", "fail", "unverified")
    caps = with_grant(tmp_path, grant)["capabilities"]
    assert caps["printed_read_roots"] == ["skills", "partials", "templates"]
    assert caps["printed_read_grant"] == grant


def test_loader_takes_a_fail_record(tmp_path):
    adapter = with_records(tmp_path, {"prefix": "fail"})
    assert adapter["capabilities"]["deny_under_allow"]["prefix"]["result"] == "fail"
    assert not hr.restore_ok(adapter, "prefix", "printed",
                             result_file({"deny-under-allow": "fail"}))
    with pytest.raises(ha.AdapterError) as exc:
        with_records(tmp_path, {"prefix": "failed"})
    assert "capabilities.deny_under_allow.prefix.result" in str(exc.value)


#: The base of a loader case: Copilot's adapter with the roots granted, whatever the shipped
#: value is.
GRANTED = "copilot-granted"


@pytest.mark.parametrize("src, edits, needle", [
    # A rendered permissions surface resolves no root at print time.
    (VIAFIX_YML, [("  never_restore: [env-prefix, shell-opener]\n",
                   "  never_restore: [env-prefix, shell-opener]\n"
                   "  printed_read_roots: [skills]\n")],
     "needs paths.permissions.mode: printed"),
    # Antigravity prints its line too, but its format carries no read allow: the key would
    # load, render and pass every check while granting nothing (LESSON-757).
    (ANTIGRAVITY_YML, [("  never_restore: [[git, push], [git, branch], [git, -C], git-c, "
                        "env-prefix, shell-opener]\n",
                        "  never_restore: [[git, push], [git, branch], [git, -C], git-c, "
                        "env-prefix, shell-opener]\n  printed_read_roots: [skills]\n")],
     "prints no read allow"),
    (GRANTED, [("printed_read_roots: [skills, partials, templates]",
                "printed_read_roots: [home]")],
     "'home' is not one of skills, partials, templates"),
    # The whole clone holds .git/config and .claude/settings.local.json: not nameable.
    (GRANTED, [("printed_read_roots: [skills, partials, templates]",
                "printed_read_roots: [toolkit]")],
     "'toolkit' is not one of skills, partials, templates"),
    (GRANTED, [("printed_read_roots: [skills, partials, templates]",
                "printed_read_roots: [skills, skills]")],
     "is given twice"),
    (GRANTED, [("printed_read_roots: [skills, partials, templates]",
                "printed_read_roots: skills")],
     "must be a list"),
    # A schema 1 adapter with a printed surface is refused on the version first.
    (FAKE_PREFIX_YML, [("    project: .fake-prefix/permissions.json\n    mode: rendered",
                        "    mode: printed"),
                       ("deny_under_allow: {}",
                        "deny_under_allow: {}\n  printed_read_roots: [skills]")],
     "needs schema_version 2"),
])
def test_loader_refuses_printed_read_roots(tmp_path, src, edits, needle):
    text = copilot_text("add-dir") if src == GRANTED else read(src)
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new, 1)
    path = write_variant(tmp_path, COPILOT_YML if src == GRANTED else src, text)
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert "capabilities.printed_read_roots" in str(exc.value)
    assert needle in str(exc.value)


# --------------------------------------------------------------------------- TASK-323
RESULT_JSON = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes", "copilot.json")
README = os.path.join(TOOLKIT, "README.md")
REQ_656 = os.path.join(TOOLKIT, ".adlc", "specs", "REQ-656-copilot-and-cursor-harness-adapters")
#: BR-14's deny-tier bases, each covering a deny-tier spelling.
DENY_TIER_BASES = ("git push", "git reset", "git clean", "git branch", "gh pr", "gh release",
                   "rm", "terraform")


def committed_result():
    with open(RESULT_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def committed_version():
    """The dotted version in the committed result's ``harness_version``."""
    return re.search(r"\d+(?:\.\d+)+", committed_result()["harness_version"]).group(0)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def copilot_section():
    text = read(README)
    start = text.index("\n### Copilot CLI\n")
    return text[start:text.index("\n### ", start + 1)]


def test_copilot_records_equal_committed_result(tmp_path):
    """AC-9, BR-9: every shipped record is the committed result's mapped sub-result, the
    version copied verbatim; a shape it does not decide stays unverified."""
    result = committed_result()
    subs = result["probes"]["ask-tier-deny"]["sub_results"]
    records = copilot()["capabilities"]["deny_under_allow"]
    assert sorted(records) == sorted(SHAPES)
    measured = []
    for shape in SHAPES:
        rec = records[shape]
        assert (rec["mechanism"], rec["source"]) == ("deny", "probe"), shape
        status = subs.get(VARIANTS.get(shape), {}).get("status")
        if status in ("pass", "fail"):
            assert (rec["result"], rec["harness_version"]) == \
                (status, result["harness_version"]), shape
            measured.append(shape)
        else:
            assert (rec["result"], rec["harness_version"]) == ("unverified", "unverified"), shape
        # A pass is read as one at the printed scope only on an allow-necessary basis.
        if rec["result"] == "pass":
            assert subs[VARIANTS[shape]]["basis"] == "allow-necessary", shape
    assert measured, "the committed result decides at least one shape"
    _f, failures = hr.fidelity(copilot(), perms(), result)
    assert failures == []

    # The check fails on a mismatch: each measured record flipped, one at a time.
    text = read(COPILOT_YML)
    for shape in measured:
        flip = {"pass": "fail", "fail": "pass"}[records[shape]["result"]]
        line = re.compile(r"^(    %s: \{mechanism: deny, result: )(?:pass|fail)," %
                          re.escape(shape), re.M)
        assert len(line.findall(text)) == 1, shape
        bad = ha.load_adapter(write_variant(tmp_path, COPILOT_YML, line.sub(
            lambda m: m.group(1) + flip + ",", text)), toolkit=TOOLKIT)
        _f, failures = hr.fidelity(bad, perms(), result)
        assert any("deny_under_allow.%s " % shape in m and "record says %r" % flip in m
                   for m in failures), (shape, failures)
    # And on a measured record whose sub-result is gone (TASK-321's check).
    for shape in measured:
        gone = copy.deepcopy(result)
        del gone["probes"]["ask-tier-deny"]["sub_results"][VARIANTS[shape]]
        _f, failures = hr.fidelity(copilot(), perms(), gone)
        assert any("deny_under_allow.%s " % shape in m and "has no ask-tier-deny/%s entry"
                   % VARIANTS[shape] in m for m in failures), (shape, failures)


def test_readme_warns_against_dont_ask_again():
    """BR-14: never "Yes, and don't ask again" for a deny-tier base, with the reason."""
    section = copilot_section()
    start = section.index('**Never answer "Yes, and don\'t ask again"')
    warning = section[start:section.index("\n\n", start)]
    for base in DENY_TIER_BASES:
        assert "`%s`" % base in warning, base
    assert "outside the toolkit's render" in warning
    assert "`X=1 git push --force`" in warning and committed_version() in warning


def test_readme_states_read_grant_and_merge_deny():
    """REQ-736 BR-14, AC-12: the README states what the printed line grants for reads (on
    1.0.119, nothing) with the read-root rows that decide it, and the merge deny's live
    result inside the fence, each with the Copilot version. The old read-allow text, its
    second spelling and its "no probe yet" hedge are gone."""
    section = copilot_section()
    version = committed_version()
    start = section.index("Every flag on the line is a `shell(…)` allow or deny.")
    grant = section[start:section.index("The full line and its fidelity report", start)]
    assert "The line grants nothing for reads." in grant and version in grant
    for row in ("`read-root`", "`add-dir-two-level`", "`add-dir-shell-write`",
                "`shell-write-no-add-dir`", "`--add-dir`"):
        assert row in grant, row
    assert "`capabilities.printed_read_grant`" in grant
    alias = section[section.index('alias copilot="'):]
    alias = alias[:alias.index("\n")]
    assert "read(" not in alias and "--add-dir" not in alias
    assert "--deny-tool 'shell(adlc_forge_pr_merge:*)'" in alias
    residuals = section[section.index("**Declared residuals.**"):]
    merge = next(line for line in residuals.splitlines() if "`adlc_forge_pr_merge`" in line)
    assert "`fence-wrapped-deny` reads `pass`" in merge and version in merge
    assert "`allow-only-fence` reads `pass`" in merge
    assert "no probe has launched the merge fence" not in section
    assert any("File-tool reads of toolkit files" in line and version in line
               for line in residuals.splitlines())
    for gone in ("<skills view>", "No probe checks a read rule", "`read(<ToolkitRoot>/",
                 "The second spelling is there"):
        assert gone not in section, gone


def test_readme_loss_block_states_the_measured_results():
    """BR-13: the loss table and residuals state each result with its version, and none of
    them is still called unverified; chained matching is never called verified."""
    section = copilot_section()
    start = section.index("<!-- harness-loss: copilot -->")
    block = section[start:section.index("<!-- /harness-loss: copilot -->")]
    version = committed_version()
    residuals = block[block.index("**Declared residuals.**"):]
    chains = next(line for line in residuals.splitlines() if "`$()`" in line)
    for words in ("`;`", "`&&`", "`$()`", "redirect", "prompts", "backtick", "blocked",
                  version):
        assert words in chains, words
    assert "unverified" not in chains
    env = next(line for line in residuals.splitlines() if line.startswith("- An env prefix"))
    assert "gets past a deny that sits under an allow" in env and version in env
    rows = dict(re.findall(r"^\| ([^|]+?) \| (.+) \|$", block, re.M))
    fences = rows["Fences, not commands"]
    assert "every spelling the probe tried" in fences and "ineffective on Copilot" in fences
    assert version in fences and "unverified" not in fences
    assert version in rows["Headless deny status"]
    assert "unverified" not in rows["Headless deny status"]
    # A row the committed result does not decide keeps its marking.
    assert "unverified" in rows["Read-only reviewers"]
    assert not re.search(r"chained[- ]commands?(?:\s+matching)?\s+(?:is|are)\s+verified", block,
                         re.I)


def test_copilot_header_names_probe_result():
    """BR-15, AC-13: the header names the version and the result file, REQ-656's OQ-1 is
    answered, and subagent_start_hook stays "no"."""
    header = "\n".join(itertools.takewhile(lambda line: line.startswith("#"),
                                           read(COPILOT_YML).splitlines()))
    assert "no copilot binary was available" not in header
    assert ".adlc/research/harness-probes/copilot.json" in header
    assert "GitHub Copilot CLI %s" % committed_version() in header
    assert copilot()["capabilities"]["subagent_start_hook"] == "no"

    req = read(os.path.join(REQ_656, "requirement.md"))
    oq1 = [line for line in req.splitlines() if line.startswith("- [") and "OQ-1:" in line]
    assert len(oq1) == 1 and oq1[0].startswith("- [x] ~~OQ-1:"), oq1
    answer = oq1[0].rsplit("~~", 1)[1]
    for words in ("`sessionStart` injects ETHOS once", "`additionalContext`",
                  "session-start-context", committed_version()):
        assert words in answer, words
    assert "OQ-1 and OQ-2 stay open" not in req


def test_dogfood_gh_sentence_corrected():
    """BR-16, AC-13: the one-way-moves sentence says what was observed, with the version,
    and that `gh` was not tested."""
    text = read(os.path.join(REQ_656, "dogfood.md"))
    start = text.index("### One-way moves\n")
    moves = text[start:text.index("\n### ", start + 1)]
    assert "would have been hard-denied by the line" not in text
    assert "multi-token deny was" in moves and "observed to hold for `git push --force`" in moves
    assert "Copilot CLI %s" % committed_version() in moves
    assert "`gh` was not tested" in moves
    assert not re.search(r"/(Users|home)/[^/\s]+/", text), "no home path in the record"


def _allows_with_routine(adapter, result, argv):
    """The printed render's allow spellings with one extra routine entry ``argv``."""
    p = copy.deepcopy(perms())
    p["entries"].append({"id": "probe.extra", "tier": "routine", "match": "prefix",
                         "note": "a routine entry that shares a base with a deny",
                         "commands": [list(argv)]})
    rules, _findings, _extras = hr.render_permissions(adapter, p, "printed", result)
    return {r.spelling for r in rules if r.kind == "allow"}


def test_env_prefix_fail_restores_nothing_over_a_deny():
    """REQ-732 BR-10: Copilot's committed records read `prefix: pass` and `env-prefix: fail`.
    A failed env-prefix means an allow matches past `X=1` while a deny does not, so no pass
    may put an allow over a deny back on the printed line. The guard is a rule, not the
    `never_restore` list: a routine entry that list does not name (`rm`, beside the
    `rm -rf` and `rm -f` denies) stays off. The control shows the rule is what holds it:
    with `env-prefix` not `fail`, the same entry is restored."""
    adapter = ha.load_adapter(COPILOT_YML, toolkit=TOOLKIT)
    result = hr.result_for(adapter, TOOLKIT)
    dua = adapter["capabilities"]["deny_under_allow"]
    assert (dua["prefix"]["result"], dua["env-prefix"]["result"]) == ("pass", "fail")
    assert not hr.restore_ok(adapter, "prefix", "printed", result)
    for argv in (("rm",), ("git", "reset"), ("git", "clean"), ("gh", "pr")):
        assert argv not in _allows_with_routine(adapter, result, argv), argv

    control = copy.deepcopy(adapter)
    control["capabilities"]["deny_under_allow"]["env-prefix"]["result"] = "unverified"
    control["capabilities"]["never_restore"] = [
        s for s in control["capabilities"]["never_restore"] if s != "env-prefix"]
    assert hr.restore_ok(control, "prefix", "printed", result)
    assert ("rm",) in _allows_with_routine(control, result, ("rm",))


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_read_roots_reach_the_printed_line_only(tmp_path, grant):
    """REQ-732 BR-11, ADR-9, LESSON-769: the toolkit read grant is resolved for the printed
    line alone. Every other scope a Copilot render can be asked for carries no read root, no
    grant and no `read(` or `--add-dir` rule, so the grant can never reach a project, user or
    exec render."""
    adapter = with_grant(tmp_path, grant)
    result = supporting()
    for scope in ha.RENDER_SCOPES:
        rules, _findings, extras = hr.render_permissions(adapter, perms(), scope, result)
        assert not any("read(" in " ".join(r.spelling) or "--add-dir" in r.spelling
                       for r in rules), scope
        if scope == "printed":
            assert extras["read_roots"] == ["skills", "partials", "templates"]
            assert extras["read_grant"] == grant
        else:
            assert (extras["read_roots"], extras["read_grant"]) == ([], None), scope
