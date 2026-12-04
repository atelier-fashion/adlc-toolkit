"""REQ-732 TASK-321: Copilot's measured records, its restore entries and its read allow.

- AC-9 (test half): a ``deny_under_allow`` record that reads ``pass`` or ``fail`` must equal
  the REQ-664 result file's sub-result. Only ``unverified`` is skipped (ADR-7).
- AC-10: with every record Copilot could pass reading ``pass``, ``git push``, ``git branch``
  and every ``git -C`` allow stay omitted, and the fidelity report still names them (ADR-8).
- AC-11: the printed line's read allows name each skill directory, ``partials/`` and
  ``templates/`` under ToolkitRoot and nothing else, resolved when it is printed, and the
  golden holds ``<toolkit root>`` (ADR-9).
- The loader takes ``fail`` and ``capabilities.printed_read_roots``, and refuses the key
  wherever no root is resolved at print time.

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
import itertools
import json
import os
import re
import shlex
import subprocess
import sys

import pytest

import harness_adapter as ha
import harness_render as hr

HERE = os.path.dirname(os.path.abspath(__file__))
ADLC = os.path.join(os.path.dirname(HERE), "adlc.py")
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
COPILOT_YML = os.path.join(TOOLKIT, "harness", "copilot.yml")
CURSOR_YML = os.path.join(TOOLKIT, "harness", "cursor.yml")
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


def result_file(subs, version=VERSION):
    """A REQ-664 result whose ``ask-tier-deny`` sub-results read ``{variant: status}``."""
    return {"harness_version": version, "probes": {"ask-tier-deny": {"sub_results": {
        name: {"status": status, "basis": "allow-necessary"} for name, status in subs.items()}}}}


def record_failures(adapter, result, shape):
    _findings, failures = hr.fidelity(adapter, perms(), result)
    return [m for m in failures if m.startswith("copilot: deny_under_allow.%s " % shape)]


def tokens_without_reads(line):
    """The printed line's tokens with every ``--allow-tool 'read(...)'`` pair removed."""
    tokens = shlex.split(line)
    out = [tokens[0]]
    for flag, value in zip(tokens[1::2], tokens[2::2]):
        if not (flag == "--allow-tool" and value.startswith("read(")):
            out += [flag, value]
    return out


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

    body = hr.printed_text(adapter, TOOLKIT, result, read_root="<toolkit root>",
                           mount_root="<skills view>")[0]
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
        '  "git.read:git branch": {user: inexpressible}\n',
        '  "git.write:git push": {user: inexpressible}\n'))
    _findings, failures = hr.fidelity(bare, perms(), result)
    for entry, command in (("git.read", "git branch"), ("git.write", "git push")):
        assert any("%s [%s] is inexpressible" % (entry, command) in m for m in failures), \
            (entry, failures)


# --------------------------------------------------------------------------- AC-11
def expected_reads(root, mount=None):
    """The read allows the printed line carries under ``root``: each skill, then partials
    and templates, then each skill again under the skills ``mount`` (BUG-314). Derived here
    from the directories, not from ``hr.read_paths``."""
    names = sorted(e for e in os.listdir(TOOLKIT)
                   if os.path.isfile(os.path.join(TOOLKIT, e, "SKILL.md")))
    assert "proceed" in names and "spec" in names
    reads = ["read(%s/%s/**)" % (root, n) for n in names + ["partials", "templates"]]
    return reads + (["read(%s/%s/**)" % (mount, n) for n in names] if mount else [])


def mount():
    """Where Copilot loads the skills from under this test's ``$HOME``, as the live line
    names it."""
    return ha.expand_user_path("$HOME/.agents/skills")


def test_printed_line_reads_skills_partials_and_templates_only(tmp_path):
    live = live_line(tmp_path)
    golden = open(GOLDEN, encoding="utf-8").read()
    assert golden.endswith("\n") and golden.count("\n") == 1
    root = ha.toolkit_dir()
    assert os.path.isabs(root)
    for line, where, view in ((live, root, mount()),
                              (golden.rstrip("\n"), "<toolkit root>", "<skills view>")):
        tokens = shlex.split(line)
        assert tokens[0] == "copilot"
        # Only allow and deny flags: no --add-dir, no --allow-all-tools, nothing else.
        assert set(tokens[1::2]) == {"--allow-tool", "--deny-tool"}, line
        values = tokens[2::2]
        assert {v.split("(", 1)[0] for v in values} == {"read", "shell"}, "no write, no url"
        reads = expected_reads(where, view)
        assert [v for v in values if v.startswith("read")] == reads
        assert tokens[1:1 + 2 * len(reads)] == [t for r in reads for t in ("--allow-tool", r)], \
            "the read flags come first"
        # Never the whole clone, so .git/, .claude/, tools/ and .adlc/ still prompt.
        assert "read(%s/**)" % where not in values
        for private in (".git", ".claude", "tools", ".adlc"):
            assert not [v for v in values if v.startswith("read(%s/%s" % (where, private))]
        # Never the whole view either, and no partials or templates through it.
        assert "read(%s/**)" % view not in values
        for other in ("partials", "templates"):
            assert "read(%s/%s/**)" % (view, other) not in values

    # The golden holds the placeholder and no machine's path.
    assert root not in golden
    assert not re.search(r"/(Users|home|root|private)/|~", golden)
    # The shell flags are what they were: the same line with the read allow removed is the
    # render of an adapter that declares no read root.
    no_root = ha.load_adapter(variant(tmp_path, COPILOT_YML, [
        ("  printed_read_roots: [skills, partials, templates]\n", "")]), toolkit=TOOLKIT)
    plain = hr.printed_text(no_root, TOOLKIT, read_root="<toolkit root>")[0]
    assert "read(" not in plain
    assert tokens_without_reads(golden) == shlex.split(plain)
    assert tokens_without_reads(live) == shlex.split(plain)

    # render --check, render-parity and allowlist-fidelity, as the lint runs them.
    assert [r for r in hr.parity(TOOLKIT) if r[3] != "in-parity"] == []
    paths = ha.shipped_adapter_paths(TOOLKIT)
    results = {os.path.splitext(os.path.basename(p))[0]: os.path.join(
        TOOLKIT, ".adlc", "research", "harness-probes",
        os.path.splitext(os.path.basename(p))[0] + ".json") for p in paths}
    _lines, failures = hr.fidelity_report(paths, results, toolkit=TOOLKIT)
    assert failures == []


def test_the_read_root_is_resolved_only_when_printed():
    adapter = copilot()
    first = expected_reads("")[0][len("read(/"):-len("/**)")]
    assert shlex.split(hr.printed_text(adapter, TOOLKIT, read_root="/r")[0])[1:3] == [
        "--allow-tool", "read(/r/%s/**)" % first]
    assert hr.printed_text(adapter, TOOLKIT)[0].startswith(
        "copilot --allow-tool %s " % shlex.quote("read(%s/%s/**)" % (ha.toolkit_dir(), first)))
    rules, _findings, extras = hr.render_permissions(adapter, perms(), "printed")
    assert extras["read_roots"] == ["skills", "partials", "templates"]
    assert "read_paths" not in extras
    # No rule carries it, so the fidelity judge never reads it as a shell entry.
    assert not [r for r in rules if "read(" in hr._cmd(r.spelling) or
                r.spelling[:1] == ("read",)]
    # A shell-quoted path stays one token.
    spaced = hr.printed_text(adapter, TOOLKIT, read_root="/a b/it's")[0]
    assert shlex.split(spaced)[2] == "read(/a b/it's/%s/**)" % first
    # Copilot reads `*`, `?` and `[` in a path as globs; bracketed, each names itself only.
    globbed = hr.printed_text(adapter, TOOLKIT, read_root="/x*/y?/[z]")[0]
    assert shlex.split(globbed)[2] == "read(/x[*]/y[?]/[[]z]/%s/**)" % first
    # A character the help does not say how to match is refused, not printed.
    for root in ("/x/{a,b}/tk", "/x/code (old)/tk", "/x/a!b", "/x/a+b", "/x/a@b",
                 "/x/a\\b", "/x/a\\*b"):
        with pytest.raises(hr.RenderError, match="clone the toolkit to a path without it"):
            hr.printed_text(adapter, TOOLKIT, read_root=root)


def test_skills_are_also_allowed_through_the_skills_view(monkeypatch):
    """BUG-314: Copilot opens a skill's companion files through ``$HOME/.agents/skills``,
    the link it loads skills from, and matches its read rules against that path
    unresolved. The 2026-12-03 dogfood paid 16 read prompts on files such as
    ``~/.agents/skills/proceed/phases-lite.md`` because the line named only the clone."""
    adapter = copilot()
    assert hr.skills_mount(adapter) == "$HOME/.agents/skills"
    monkeypatch.setenv("HOME", "/h/op")
    values = shlex.split(hr.printed_text(adapter, TOOLKIT, read_root="/r")[0])[2::2]
    reads = [v for v in values if v.startswith("read(")]
    assert "read(/h/op/.agents/skills/proceed/**)" in reads
    assert "read(/r/proceed/**)" in reads
    assert reads == expected_reads("/r", "/h/op/.agents/skills")
    # The view links skills only: no partials or templates through it, never the view itself.
    assert "read(/h/op/.agents/skills/**)" not in reads
    assert not [v for v in reads if v.startswith("read(/h/op/.agents/skills/partials")]
    # A home holding a pattern character is refused like a clone path that holds one.
    monkeypatch.setenv("HOME", "/h/{a,b}")
    with pytest.raises(hr.RenderError, match="clone the toolkit to a path without it"):
        hr.printed_text(adapter, TOOLKIT, read_root="/r")
    # An adapter that renders its skills, or declares none, mounts nothing, and without a
    # mount the read roots are the clone's paths only.
    for paths in ({"skills": {"user": "$HOME/.x/skills", "mode": "rendered"}}, {}):
        assert hr.skills_mount({"paths": paths}) is None
    assert ["read(%s/**)" % p for p in hr.read_paths(
        ["skills", "partials", "templates"], "/r", TOOLKIT)] == expected_reads("/r")
    assert hr.read_paths(["partials"], "/r", TOOLKIT, "/v") == ["/r/partials"]


# --------------------------------------------------------------------------- loader
def test_loader_takes_printed_read_roots_and_fail():
    assert copilot()["capabilities"]["printed_read_roots"] == ["skills", "partials", "templates"]
    assert ha.PRINTED_READ_ROOTS == ("skills", "partials", "templates")
    assert ha.DUA_RESULTS == ("pass", "fail", "unverified")


def test_loader_takes_a_fail_record(tmp_path):
    adapter = with_records(tmp_path, {"prefix": "fail"})
    assert adapter["capabilities"]["deny_under_allow"]["prefix"]["result"] == "fail"
    assert not hr.restore_ok(adapter, "prefix", "printed",
                             result_file({"deny-under-allow": "fail"}))
    with pytest.raises(ha.AdapterError) as exc:
        with_records(tmp_path, {"prefix": "failed"})
    assert "capabilities.deny_under_allow.prefix.result" in str(exc.value)


@pytest.mark.parametrize("src, edits, needle", [
    # Cursor's permissions surface is rendered, so no root is resolved at print time.
    (CURSOR_YML, [("  never_restore: [env-prefix, shell-opener]\n",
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
    (COPILOT_YML, [("printed_read_roots: [skills, partials, templates]",
                    "printed_read_roots: [home]")],
     "'home' is not one of skills, partials, templates"),
    # The whole clone holds .git/config and .claude/settings.local.json: not nameable.
    (COPILOT_YML, [("printed_read_roots: [skills, partials, templates]",
                    "printed_read_roots: [toolkit]")],
     "'toolkit' is not one of skills, partials, templates"),
    (COPILOT_YML, [("printed_read_roots: [skills, partials, templates]",
                    "printed_read_roots: [skills, skills]")],
     "is given twice"),
    (COPILOT_YML, [("printed_read_roots: [skills, partials, templates]",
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
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(variant(tmp_path, src, edits), toolkit=TOOLKIT)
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
    # The printed line's read allows are named where the line is described (BR-11), with
    # what they leave out and the clone they name.
    assert "`read(<ToolkitRoot>/<skill>/**)`" in section
    assert "`read(<ToolkitRoot>/partials/**)`" in section
    assert "`read(<ToolkitRoot>/templates/**)`" in section
    assert "read(<toolkit root>/**)" not in section and "`read(<ToolkitRoot>/**)`" not in section
    assert "a read of `.git/`, `.claude/`, `tools/`" in section
    assert "the clone `~/.agents/skills` links into" in section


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


def test_read_roots_reach_the_printed_line_only():
    """REQ-732 BR-11, ADR-9, LESSON-769: the toolkit read allow is resolved for the printed
    line alone. Every other scope a Copilot render can be asked for carries no read root and
    no `read(` rule, so the grant can never reach a project, user or exec render."""
    adapter = copilot()
    result = hr.result_for(adapter, TOOLKIT)
    for scope in ha.RENDER_SCOPES:
        rules, _findings, extras = hr.render_permissions(adapter, perms(), scope, result)
        assert not any("read(" in " ".join(r.spelling) for r in rules), scope
        if scope == "printed":
            assert extras["read_roots"] == ["skills", "partials", "templates"]
        else:
            assert extras["read_roots"] == [], scope
