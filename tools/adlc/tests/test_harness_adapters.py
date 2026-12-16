"""REQ-656: the Copilot CLI adapter on the REQ-657 framework, and the framework features
no shipped adapter uses now (``mode: via:<harness>``, a surface's ``also:`` list, the
command-base granularity), on the test-only ``viafix`` adapter (REQ-739 ADR-4).

Every case that writes runs in a sandbox: HOME and ADLC_HOME point under
``tmp_path``, projects are throwaway git repos, binaries are fakes on a sandbox
PATH. No real copilot binary is run, so nothing here is evidence of what the
harness does: that is BR-13's dogfood, which is owed (spec, Deferred).
"""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

import pytest

import agents_render
import harness
import harness_adapter as ha
import harness_doctor
import harness_render as hr

HERE = os.path.dirname(os.path.abspath(__file__))
ADLC = os.path.join(os.path.dirname(HERE), "adlc.py")
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
COPILOT_YML = os.path.join(TOOLKIT, "harness", "copilot.yml")
#: The test-only adapter that carries `via:claude`, an `also:` file and command-base
#: granularity (REQ-739 ADR-4). It loads only with --adapter-path.
VIAFIX_YML = os.path.join(HERE, "fixtures", "harness", "viafix.yml")
SYSTEM_PATH = "/usr/bin:/bin"
SHAPES = ("prefix", "git-c", "env-prefix", "shell-opener")


# --------------------------------------------------------------------------- helpers
@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ADLC_HOME", str(home / ".claude"))
    return tmp_path


def perms():
    return ha.load_permissions(ha.permissions_path(TOOLKIT))


def copilot():
    return ha.load_adapter(COPILOT_YML, toolkit=TOOLKIT)


def viafix():
    return ha.load_adapter(VIAFIX_YML, toolkit=TOOLKIT)


def variant(tmp_path, src_path, edits):
    """A copy of a shipped adapter with ``(old, new)`` edits, same basename."""
    src = open(src_path, encoding="utf-8").read()
    for old, new in edits:
        assert old in src, old
        src = src.replace(old, new, 1)
    d = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    d.mkdir()
    path = d / os.path.basename(src_path)
    path.write_text(src, encoding="utf-8")
    return str(path)


def run_cli(args, cwd, path=None):
    env = {"HOME": os.environ["HOME"], "ADLC_HOME": os.environ["ADLC_HOME"],
           "PATH": path or SYSTEM_PATH, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, ADLC] + list(args), cwd=str(cwd), env=env,
                          capture_output=True, text=True, timeout=120)


def git_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def fake_bin(bindir, name):
    bindir.mkdir(parents=True, exist_ok=True)
    p = bindir / name
    p.write_text("#!/bin/sh\necho '%s 9.9.9'\n" % name)
    p.chmod(0o755)
    return str(bindir)


def init_fence():
    text = open(os.path.join(TOOLKIT, "init", "SKILL.md"), encoding="utf-8").read()
    section = text[text.index("### Step 8:"):text.index("### Step 9:")]
    body = section[section.index("```bash\n") + 8:]
    return body[:body.index("```")]


def run_init(proj, harnesses, path=SYSTEM_PATH):
    """`/init` Step 8 exactly as the skill carries it."""
    literal = "''" if harnesses is None else shlex.quote(harnesses)
    fence = init_fence().replace("'<harnesses>'", literal)
    env = {"HOME": os.environ["HOME"], "ADLC_HOME": os.environ["ADLC_HOME"], "PATH": path,
           "CLAUDE_PLUGIN_ROOT": TOOLKIT}
    proc = subprocess.run(["/bin/sh", "-c", fence], cwd=str(proj), env=env, capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return proc


def printed(adapter=None):
    """The printed line as ``adlc harness render`` prints it: under the committed result,
    which decides whether the read grant stays on it (REQ-736 ADR-8)."""
    adapter = adapter or copilot()
    return hr.printed_text(adapter, TOOLKIT, hr.result_for(adapter, TOOLKIT))


#: A printed read allow: one recursive read under one root (REQ-732 ADR-9).
READ_RE = re.compile(r"read\([^()]+/\*\*\)")


def flags(line):
    """``(allow, deny)`` lists of the printed line's ``shell(...)`` patterns.

    The read grant, an ``--add-dir <root>`` or a ``read(<root>/**)`` allow, is no shell
    pattern, so it is left out here and :func:`grants` returns it. Any other allow stays,
    and :func:`inner` refuses it.
    """
    tokens = shlex.split(line)
    assert tokens[0] == "copilot"
    allow = [tokens[i + 1] for i, t in enumerate(tokens) if t == "--allow-tool"]
    deny = [tokens[i + 1] for i, t in enumerate(tokens) if t == "--deny-tool"]
    dirs = [tokens[i + 1] for i, t in enumerate(tokens) if t == "--add-dir"]
    assert len(allow) + len(deny) + len(dirs) == (len(tokens) - 1) / 2, line
    return [p for p in allow if not READ_RE.fullmatch(p)], deny


def grants(line):
    """The printed line's read grant, as ``(flag, value)`` pairs: each ``--add-dir <root>``
    and each ``--allow-tool 'read(<root>/**)'`` (REQ-736 ADR-8)."""
    tokens = shlex.split(line)
    return [(t, tokens[i + 1]) for i, t in enumerate(tokens)
            if t == "--add-dir" or (t == "--allow-tool" and READ_RE.fullmatch(tokens[i + 1]))]


def copy_results(tk):
    """The committed REQ-664 result files into the toolkit copy ``tk``: the printed Copilot
    line keeps its read grant only where they support it (REQ-736 ADR-8)."""
    src = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes")
    dest = tk / ".adlc" / "research" / "harness-probes"
    dest.mkdir(parents=True, exist_ok=True)
    for name in os.listdir(src):
        if name.endswith(".json"):
            shutil.copy(os.path.join(src, name), str(dest / name))


def inner(pattern):
    """A ``shell(...)`` or ``Shell(...)`` pattern's text, ``:*`` removed."""
    m = re.fullmatch(r"[Ss]hell\((.*?)(:\*)?\)", pattern)
    assert m, pattern
    return m.group(1)


def deny_commands():
    return [(e["id"], tuple(c)) for e in perms()["entries"] if e["tier"] == "deny"
            for c in e["commands"]]


def viafix_files():
    """The fixture's project permissions files: the main one, then its `also:` file."""
    plans, _p = hr.plan_surfaces(viafix(), "project", TOOLKIT, TOOLKIT,
                                 surfaces=("permissions", "hooks"))
    return {os.path.basename(p.rel): json.loads(p.content) for p in plans}


def command_inner(pattern):
    """A ``command(...)`` rule's text (the fixture's main file)."""
    m = re.fullmatch(r"command\((.*)\)", pattern)
    assert m, pattern
    return m.group(1)


def bash_inner(pattern):
    """A ``Bash(...)`` rule's text, ``:*`` removed (the fixture's `also:` file)."""
    m = re.fullmatch(r"Bash\((.*?)(:\*)?\)", pattern)
    assert m, pattern
    return m.group(1)


def render_viafix(proj):
    return run_cli(["harness", "render", "--harness", "viafix", "--adapter-path", VIAFIX_YML],
                   proj)


# --------------------------------------------------------------------------- BR-1 / AC-1
def test_adapters_load():
    # REQ-739 BR-1: four shipped adapters, whatever else the directory holds.
    shipped_names = ["claude.yml", "copilot.yml", "codex.yml", "antigravity.yml"]
    assert [os.path.basename(p) for p in ha.shipped_adapter_paths(TOOLKIT)] == shipped_names
    assert sorted(f for f in os.listdir(os.path.join(TOOLKIT, "harness"))
                  if f.endswith(".yml")) == sorted(shipped_names)
    for adapter in (copilot(), viafix()):
        assert adapter["schema_version"] == 2
        assert adapter["trust"]["mechanism"] == "flag"
        assert adapter["paths"]["skills"]["user"] == "$HOME/.agents/skills"
        assert adapter["paths"]["instructions"]["project"] == "AGENTS.md"
        assert list(adapter["tier_map"].values()) == ["unverified"] * 3
        assert list(adapter["hook_payload"].values()) == ["unsupported"] * 3
        dua = adapter["capabilities"]["deny_under_allow"]
        assert sorted(dua) == sorted(SHAPES)
        assert adapter["capabilities"]["subagent_start_hook"] == "no"
    assert {r["result"] for r in viafix()["capabilities"]["deny_under_allow"].values()} == \
        {"unverified"}
    # Copilot's records are copilot.json's readings (REQ-732 BR-9); shell-opener has no producer.
    assert {s: r["result"] for s, r in copilot()["capabilities"]["deny_under_allow"].items()} \
        == {"prefix": "pass", "git-c": "fail", "env-prefix": "fail", "shell-opener": "unverified"}
    assert copilot()["deny_tier_render"] == {"user": "deny"}
    assert viafix()["deny_tier_render"] == {"project": "deny"}
    assert copilot()["capabilities"]["git_c_spelling"] == [["git", "-C"]]
    assert viafix()["capabilities"]["git_c_spelling"] == []
    assert copilot()["binary"] == "copilot" and viafix()["binary"] == "viafix"
    # The fixture is what keeps via: and also: loaded (REQ-739 ADR-4).
    paths = viafix()["paths"]
    assert paths["agents"]["mode"] == paths["hooks"]["mode"] == "via:claude"
    assert paths["permissions"]["also"] == [{"project": ".viafix/also.json",
                                             "format": "claude-settings-json"}]


def test_claude_adapter_is_untouched():
    claude = ha.load_adapter(os.path.join(TOOLKIT, "harness", "claude.yml"), toolkit=TOOLKIT)
    assert claude["schema_version"] == 1
    assert not {"hook_output", "fidelity_notes"} & set(claude)


REQUIRED_LINES = [
    (COPILOT_YML, "name: copilot\n", "name"), (COPILOT_YML, "binary: copilot\n", "binary"),
    (COPILOT_YML, "schema_version: 2\n", "schema_version"),
    (COPILOT_YML, "  Grep: search\n", "tool_map.Grep"),
    (COPILOT_YML, "  session-compact: unsupported\n", "hook_events.session-compact"),
    (COPILOT_YML, "  session_id: unsupported\n", "hook_payload.session_id"),
    (COPILOT_YML, "  deny: \"yes\"\n", "capabilities.deny"),
    (VIAFIX_YML, "name: viafix\n", "name"), (VIAFIX_YML, "binary: viafix\n", "binary"),
    (VIAFIX_YML, "  Grep: unsupported\n", "tool_map.Grep"),
    (VIAFIX_YML, "  allowlist_granularity: command-base\n", "capabilities.allowlist_granularity"),
]


@pytest.mark.parametrize("src, line, field", REQUIRED_LINES)
def test_loader_rejects_a_missing_field(tmp_path, src, line, field):
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(variant(tmp_path, src, [(line, "")]), toolkit=TOOLKIT)
    assert field in str(exc.value) or "name" in field and "basename" in str(exc.value)


@pytest.mark.parametrize("src, edit, field", [
    (COPILOT_YML, ("user: $HOME/.copilot/agents", "user: ~/.copilot/agents"), "paths.agents.user"),
    (VIAFIX_YML, ("target: $HOME/.claude/agents", "target: ~/.claude/agents"),
     "doctor_rows[2].target"),
    (VIAFIX_YML, ("schema_version: 2", "schema_version: 1"), "needs schema_version 2"),
    (COPILOT_YML, ("schema_version: 2", "schema_version: 1"), "needs schema_version 2"),
    # The `also:` refusals, on the one adapter that carries the key (REQ-739 ADR-4).
    (VIAFIX_YML, ("format: claude-settings-json}", "format: agents-md}"), "also[0].format"),
    (VIAFIX_YML, ("project: .viafix/also.json", "project: /etc/x.json"),
     "also[0].project"),
    (VIAFIX_YML, ("  hooks:\n    mode: via:claude\n", "  hooks:\n    mode: via:claude\n"
                  "    also:\n      - {project: .viafix/h.json, format: claude-settings-json}\n"),
     "paths.hooks.also"),
    (VIAFIX_YML, ("  agents:\n    mode: via:claude\n", "  agents:\n    mode: via:nosuch\n"),
     "paths.agents.mode"),
    (COPILOT_YML, ("ethos-inject: json:additionalContext", "ethos-inject: plain"),
     "hook_output.ethos-inject"),
    (COPILOT_YML, ("ethos-inject: json:additionalContext", "bogus-hook: json:x"),
     "hook_output.bogus-hook"),
])
def test_loader_refuses_bad_schema_2_fields(tmp_path, src, edit, field):
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(variant(tmp_path, src, [edit]), toolkit=TOOLKIT)
    assert field in str(exc.value)


# --------------------------------------------------------------------------- REQ-736 ADR-8
ANTIGRAVITY_YML = os.path.join(TOOLKIT, "harness", "antigravity.yml")
FAKE_PREFIX_YML = os.path.join(HERE, "fixtures", "harness", "fake-prefix.yml")
#: The shipped Copilot adapter's read keys, whatever value the measurement gave them.
_READ_KEYS = re.compile(r"^  printed_read_(?:roots|grant):.*\n", re.M)
ROOTS = "printed_read_roots: [skills, partials, templates]"


def copilot_read_keys(tmp_path, *lines):
    """Copilot's adapter with its read keys replaced by ``lines`` under ``capabilities:``,
    written under ``tmp_path``. The shipped value plays no part."""
    text = _READ_KEYS.sub("", open(COPILOT_YML, encoding="utf-8").read())
    assert text.count("\ncapabilities:\n") == 1
    text = text.replace("\ncapabilities:\n", "\ncapabilities:\n" + "".join(
        "  %s\n" % line for line in lines))
    folder = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    folder.mkdir()
    path = folder / "copilot.yml"
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("grant", ha.PRINTED_READ_GRANTS)
def test_loader_takes_printed_read_grant(tmp_path, grant):
    """REQ-736 ADR-8: either mechanism loads beside the roots it grants."""
    assert ha.PRINTED_READ_GRANTS == ("add-dir", "read-rule")
    caps = ha.load_adapter(copilot_read_keys(tmp_path, ROOTS, "printed_read_grant: " + grant),
                           toolkit=TOOLKIT)["capabilities"]
    assert (caps["printed_read_roots"], caps["printed_read_grant"]) == (
        ["skills", "partials", "templates"], grant)
    # No read key at all loads too: the line then grants no reads.
    caps = ha.load_adapter(copilot_read_keys(tmp_path), toolkit=TOOLKIT)["capabilities"]
    assert "printed_read_roots" not in caps and "printed_read_grant" not in caps


@pytest.mark.parametrize("lines, needle", [
    # The roots say what is granted, the grant how: neither stands alone (LESSON-757).
    ((ROOTS,), "required with printed_read_roots"),
    (("printed_read_grant: add-dir",), "there are none: it would grant nothing"),
    ((ROOTS, "printed_read_grant: read"), "'read' is not one of add-dir, read-rule"),
    ((ROOTS, "printed_read_grant: allow-all-tools"),
     "'allow-all-tools' is not one of add-dir, read-rule"),
])
def test_loader_refuses_printed_read_grant(tmp_path, lines, needle):
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(copilot_read_keys(tmp_path, *lines), toolkit=TOOLKIT)
    assert "capabilities.printed_read_grant" in str(exc.value)
    assert needle in str(exc.value)


@pytest.mark.parametrize("src, anchor, needle", [
    # A rendered permissions file's format prints no grant.
    (VIAFIX_YML, "  never_restore: [env-prefix, shell-opener]\n", "prints no read grant"),
    # Antigravity prints a line, but its format carries no read grant.
    (ANTIGRAVITY_YML, "  never_restore: [[git, push], [git, branch], [git, -C], git-c, "
                      "env-prefix, shell-opener]\n", "prints no read grant"),
    # A schema 1 adapter is refused on the version first.
    (FAKE_PREFIX_YML, "  deny_under_allow: {}\n", "needs schema_version 2"),
])
def test_loader_refuses_printed_read_grant_elsewhere(tmp_path, src, anchor, needle):
    path = variant(tmp_path, src, [(anchor, anchor + "  printed_read_grant: add-dir\n")])
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert "capabilities.printed_read_grant" in str(exc.value)
    assert needle in str(exc.value)


def test_no_literal_home_in_harness():
    pat = re.compile(r"~/\.claude|~/\.copilot")
    hits = []
    for dirpath, _dirs, files in os.walk(os.path.join(TOOLKIT, "harness")):
        for fn in files:
            path = os.path.join(dirpath, fn)
            if pat.search(open(path, encoding="utf-8").read()):
                hits.append(path)
    assert hits == []


# --------------------------------------------------------------------------- BR-2 / AC-2
def test_rule_b_over_every_render(sandbox):
    body, findings, remedies = printed()
    assert body.count("\n") == 1, "the printed render is one line"
    # The line's flags, not the text inside a deny's pattern (`git push --force` is
    # meant to be there): no --allow-all-tools, --force, --yolo or anything else.
    assert {"--allow-tool", "--deny-tool"} <= set(shlex.split(body)[1::2]) <= {
        "--allow-tool", "--deny-tool", "--add-dir"}
    allow, deny = flags(body)
    assert not [p for p in allow if inner(p) in ("", "*") or "*" in inner(p)], allow
    # The read grant (REQ-736 ADR-8): on Copilot CLI 1.0.119 the committed read-root rows
    # support no mechanism, so the adapter declares none and the line carries no
    # `--add-dir` and no `read(...)` allow, the whole clone least of all. A re-probe that
    # supports one changes this assertion with the adapter; test_harness_copilot_render
    # holds a declared grant to the rows.
    caps = copilot()["capabilities"]
    assert "printed_read_grant" not in caps and "printed_read_roots" not in caps
    assert grants(body) == []
    assert "--add-dir" not in shlex.split(body)
    assert not [t for t in shlex.split(body) if t.startswith("read(")]
    gran = copilot()["capabilities"]["allowlist_granularity"]
    allow_spellings = [(tuple(inner(p).split()), not p.endswith(":*)")) for p in allow]

    # A command-base render (the fixture), and its `also:` file, which carries the same set.
    files = viafix_files()
    main = files["settings.json"]["permissions"]
    also = files["also.json"]["permissions"]
    assert "*" not in json.dumps(main) and "--" not in json.dumps(main)
    base_allow = [command_inner(p) for p in main["allow"]]
    also_allow = [bash_inner(p) for p in also["allow"]]
    assert sorted(set(also_allow)) == sorted(set(base_allow))
    assert sorted(set(bash_inner(p) for p in also["deny"])) == \
        sorted(set(command_inner(p) for p in main["deny"]))

    for _id, dcmd in deny_commands():
        forms = [form for _s, form in hr.deny_forms(dcmd)]
        if dcmd[0] == "git":
            forms.append(("git", "-C", "/some/path") + dcmd[1:])
        for form in forms:
            for spelling, exact in allow_spellings:
                assert not hr.allow_matches(spelling, exact, gran, form, True), (spelling, form)
            for base in base_allow + also_allow:
                assert not hr.allow_matches((base,), False, "command-base", form, False), \
                    (base, form)

    # Every deny-tier entry is denied, or declared deny-unsupported and in the report.
    for name, adapter, denied in (("copilot", copilot(), {inner(p) for p in deny}),
                                  ("viafix", viafix(), {command_inner(p) for p in main["deny"]})):
        scope = hr.gated_scope(adapter)
        _f, failures = hr.fidelity(adapter, perms(), hr.result_for(adapter, TOOLKIT))
        assert failures == [], failures
        rules, find, _x = hr.render_permissions(adapter, perms(), scope)
        for did, dcmd in deny_commands():
            spelled = [r for r in rules if r.kind == "deny" and r.argv == dcmd]
            if spelled:
                assert hr._cmd(spelled[0].spelling) in denied
            else:
                assert hr.accepted(adapter, did, hr._cmd(dcmd), scope) == "deny-unsupported"
                assert [f for f in find if f.entry == did and f.command == hr._cmd(dcmd) and
                        f.verdict == "deny-unsupported"]

    # Exactly one --deny-tool per argv prefix, counted per prefix (no entry is dropped).
    assert sorted(inner(p) for p in deny) == sorted(hr._cmd(d) for _i, d in deny_commands())
    assert all(p.endswith(":*)") for p in deny)

    # No rendered allow has a first token in BR-2's set.
    firsts = [s[0] for s, _e in allow_spellings] + base_allow + also_allow
    for token in firsts:
        assert not hr.forbidden_first_token((token,)), token
    for token in ("if", "sh", "bash", "zsh", "env", "xargs", "eval", "exec", "sudo", "time",
                  "command", "nohup", "python", "python3", "node"):
        assert hr.forbidden_first_token((token, "x"))
    assert not hr.forbidden_first_token(("git", "status"))

    # The broad fence spelling exists only as a labelled, separate remedy.
    broad = hr._cmd(copilot()["capabilities"]["fence_broad_spelling"])
    assert broad not in body
    labelled = [r for r in remedies if broad in r]
    assert labelled and all(r.startswith("WIDENING, not applied") for r in labelled)


def test_a_forbidden_first_token_is_omitted_and_reported(tmp_path):
    src = open(ha.permissions_path(TOOLKIT), encoding="utf-8").read()
    extra = src.replace("  - id: shell.pwd\n",
                        "  - id: shell.run\n    tier: routine\n    note: nope\n"
                        "    commands:\n      - [env, FOO=1]\n      - [python3, -c]\n"
                        "  - id: shell.pwd\n", 1)
    path = tmp_path / "permissions.yml"
    path.write_text(extra, encoding="utf-8")
    p = ha.load_permissions(str(path))
    for adapter in (copilot(), viafix()):
        rules, findings, _x = hr.render_permissions(adapter, p, hr.gated_scope(adapter))
        assert not any(r.entry == "shell.run" for r in rules)
        verdicts = [f.verdict for f in findings if f.entry == "shell.run"]
        assert verdicts == ["inexpressible", "inexpressible"]
    hand = [hr.Rule("shell.run", ("env", "x"), "routine", "allow", ("env", "x"), False)]
    assert any("runs its arguments" in m for m in hr.evaluate_rules(copilot(), perms(), hand,
                                                                    "printed"))


def test_clash_reads_candidates_not_survivors():
    """REQ-656 ADR-4: `Shell(git)` must read as shared, not deny all of git."""
    rules, findings, _x = hr.render_permissions(viafix(), perms(), "project")
    assert ("git",) not in {r.spelling for r in rules}
    assert ("gh",) not in {r.spelling for r in rules}
    merge = {f.command: f.verdict for f in findings if f.entry == "gh.merge"}
    # A command-base adapter matches on the command word, so `gh pr merge` cannot be denied
    # without all of `gh`; the forge adapter's entry point is a command word of its own
    # (BUG-313).
    assert merge == {"gh pr merge": "deny-unsupported", "adlc_forge_pr_merge": "exact"}


# --------------------------------------------------------------------------- BR-3 / AC-3
def test_copilot_agents(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    first = run_cli(["agents", "render", "--harness", "copilot"], proj)
    assert first.returncode == 0, first.stderr
    dest = os.path.join(os.environ["HOME"], ".copilot", "agents")
    names = sorted(os.listdir(dest))
    canon = sorted(f[:-3] for f in os.listdir(os.path.join(TOOLKIT, "agents"))
                   if f.endswith(".md"))
    assert names == ["%s.agent.md" % n for n in canon]
    review = open(os.path.join(dest, "correctness-reviewer.agent.md"), encoding="utf-8").read()
    fm, _body = hr.split_agent(review)
    assert "tools: read, search, execute" in fm
    impl = open(os.path.join(dest, "task-implementer.agent.md"), encoding="utf-8").read()
    assert not any(l.startswith("tools:") for l in hr.split_agent(impl)[0])
    assert not (proj / ".github").exists() and os.listdir(str(proj)) == [".git"]
    second = run_cli(["agents", "render", "--harness", "copilot"], proj)
    assert ", 0 changed" in second.stdout
    bad = variant(tmp_path, COPILOT_YML, [("  Grep: search\n", "")])
    proc = run_cli(["agents", "render", "--adapter-path", bad, "--harness", "copilot"], proj)
    assert proc.returncode == 2 and "tool_map" in proc.stderr
    assert run_cli(["harness", "render", "--check"], proj).returncode == 0


def test_agent_body_rewrites_tool_names_only():
    a = copilot()
    text = ("---\nname: x\ntools: Read, Bash\n---\n\n"
            "Write tests first.\n1. Write down the plan.\n- Read the file.\n"
            "Do not use the Edit or Write tools. Use Grep, then Read to verify.\n")
    body = hr.split_agent(hr.render_agent_copy(a, "x", text, None, []))[1]
    assert "Write tests first." in body and "1. Write down the plan." in body
    assert "- Read the file." in body
    assert "Do not use the edit or edit tools. Use search, then read to verify." in body


def test_harness_render_user_scope_writes_copies_project_scope_does_not(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    proc = run_cli(["harness", "render", "--harness", "copilot"], proj)
    assert proc.returncode == 0 and "adlc harness install --harness copilot" in proc.stdout
    assert not os.path.exists(os.path.join(os.environ["HOME"], ".copilot"))
    proc = run_cli(["harness", "render", "--harness", "copilot", "--scope", "user", "--dry-run"],
                   proj)
    assert proc.returncode == 0 and not os.path.exists(
        os.path.join(os.environ["HOME"], ".copilot"))
    proc = run_cli(["harness", "render", "--harness", "copilot", "--scope", "user"], proj)
    assert proc.returncode == 0, proc.stderr
    assert len(os.listdir(os.path.join(os.environ["HOME"], ".copilot", "agents"))) == len(agents_render._SHIPPED_DEFAULTS)


def test_install_writes_user_surfaces_only(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    proc = run_cli(["harness", "install", "--harness", "copilot"], proj)
    assert proc.returncode == 0, proc.stderr
    assert len(os.listdir(os.path.join(os.environ["HOME"], ".copilot", "agents"))) == len(agents_render._SHIPPED_DEFAULTS)
    assert sorted(os.listdir(os.path.join(os.environ["HOME"], ".copilot"))) == ["agents"]
    assert os.listdir(str(proj)) == [".git"]
    # A via: adapter has no user surface of its own: nothing to write.
    home_before = sorted(os.listdir(os.environ["HOME"]))
    proc = run_cli(["harness", "install", "--harness", "viafix", "--adapter-path", VIAFIX_YML],
                   proj)
    assert proc.returncode == 0 and "nothing to write" in proc.stdout, proc.stderr
    assert sorted(os.listdir(os.environ["HOME"])) == home_before
    # A retired name is refused before anything is written (REQ-739 BR-3).
    proc = run_cli(["harness", "install", "--harness", "cursor"], proj)
    assert proc.returncode == 2 and harness.retired_message("cursor") in proc.stderr
    assert sorted(os.listdir(os.environ["HOME"])) == home_before
    assert os.listdir(str(proj)) == [".git"]


# --------------------------------------------------------------------------- BR-4 / AC-4
def test_tier_map_omits_model(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    proc = run_cli(["agents", "render", "--harness", "copilot"], proj)
    dest = os.path.join(os.environ["HOME"], ".copilot", "agents")
    for fn in os.listdir(dest):
        assert not any(l.startswith("model:") for l in hr.split_agent(
            open(os.path.join(dest, fn), encoding="utf-8").read())[0])
    notices = [l for l in proc.stderr.splitlines() if "tier_map" in l]
    assert len(notices) == len(set(notices)) and notices
    path = variant(tmp_path, COPILOT_YML, [("  opus: unverified", "  opus: copilot-opus-x")])
    a = ha.load_adapter(path, toolkit=TOOLKIT)
    cfg = {"classes": {}, "overrides": {}}
    plans, _n = agents_render.plan_copies(a, TOOLKIT, cfg)
    with_model = [n for n, _p, t in plans if "model: copilot-opus-x" in hr.split_agent(t)[0]]
    resolved = [n for n, _p, _t in plans if agents_render.resolve_model(n, cfg, "copilot") == "opus"]
    assert with_model and sorted(with_model) == sorted(resolved)
    assert agents_render.check_drift(TOOLKIT, cfg) == []    # the claude render is unchanged


# --------------------------------------------------------------------------- BR-5 / AC-5
def _hook_doc(proj):
    return json.load(open(proj / ".github" / "hooks" / "adlc.json", encoding="utf-8"))


def _run_hook(cmd, cwd, plugin_root=None):
    env = {"HOME": os.environ["HOME"], "PATH": SYSTEM_PATH}
    if plugin_root:
        env["CLAUDE_PLUGIN_ROOT"] = plugin_root
    return subprocess.run(["/bin/sh", "-c", cmd], cwd=str(cwd), env=env, input="",
                          capture_output=True, text=True, timeout=30)


def test_copilot_hooks(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    (proj / ".adlc").mkdir()
    ethos = "Principle \"one\"\n\tindented \\ backslash\n"
    (proj / ".adlc" / "ETHOS.md").write_text(ethos, encoding="utf-8")
    run_init(proj, "copilot")
    doc = _hook_doc(proj)
    assert doc["version"] == 1 and sorted(doc["hooks"]) == ["sessionStart", "subagentStart"]
    start, sub = doc["hooks"]["sessionStart"], doc["hooks"]["subagentStart"]
    assert [h["bash"].splitlines()[-1].split()[0] for h in start] == \
        ["adlc_ethos_inject", "adlc_session_record"]
    assert [h["bash"].splitlines()[-1].split()[0] for h in sub] == ["adlc_ethos_inject"]
    assert {h["timeoutSec"] for h in start + sub} == {10}
    assert {h["type"] for h in start + sub} == {"command"}

    ran = _run_hook(start[0]["bash"], proj, TOOLKIT)
    assert ran.returncode == 0 and ran.stderr == ""
    assert json.loads(ran.stdout) == {"additionalContext": ethos}

    (proj / ".adlc" / "ETHOS.md").unlink()
    ran = _run_hook(start[0]["bash"], proj, TOOLKIT)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")

    record = start[1]["bash"]
    assert record.endswith("adlc_session_record --harness copilot")
    assert "--context-key" not in record
    claude = json.load(open(os.path.join(TOOLKIT, "harness", "claude", "rendered",
                                         "settings.json"), encoding="utf-8"))
    claude_record = claude["hooks"]["SessionStart"][0]["hooks"][1]["command"]
    assert claude_record.endswith("adlc_session_record") and "--harness" not in claude_record
    assert ". .adlc/partials/session-record.sh; else" in record

    bare = tmp_path / "bare"
    bare.mkdir()
    for hook in start:
        ran = _run_hook(hook["bash"], bare)
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")

    text = (proj / ".github" / "hooks" / "adlc.json").read_text(encoding="utf-8")
    assert os.environ["HOME"] not in text
    before = text
    run_init(proj, "copilot")
    assert (proj / ".github" / "hooks" / "adlc.json").read_text(encoding="utf-8") == before


def test_plain_stdout_is_kept_for_claude(tmp_path):
    """The `claude` render stays plain stdout: hook_output is the adapter's, not global."""
    block, _f = hr.render_hooks(ha.load_adapter(os.path.join(TOOLKIT, "harness", "claude.yml"),
                                                toolkit=TOOLKIT),
                                ha.load_hooks(ha.hooks_path(TOOLKIT)))
    text = json.dumps(block)
    assert "--context-key" not in text


def test_template_drift_reports_the_opted_in_layers(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    plain = run_cli(["harness", "drift", "--harness", "claude", "--opted-in"], proj)
    assert "copilot" not in plain.stdout
    run_init(proj, "claude,copilot")
    proc = run_cli(["harness", "drift", "--harness", "claude", "--opted-in"], proj)
    assert proc.returncode == 0, proc.stdout
    for line in ("harness-config claude .claude/settings.json: synced",
                 "harness-config copilot .github/hooks/adlc.json: synced"):
        assert line in proc.stdout
    # A dropped deny, a dropped routine rule and a dropped hook are named, whatever the
    # rest of the file says.
    settings = proj / ".claude" / "settings.json"
    doc = json.loads(settings.read_text())
    ask = doc["permissions"]["ask"].pop(0)
    allow = doc["permissions"]["allow"].pop(0)
    settings.write_text(json.dumps(doc))
    hooks = proj / ".github" / "hooks" / "adlc.json"
    doc = json.loads(hooks.read_text())
    del doc["hooks"]["subagentStart"]
    hooks.write_text(json.dumps(doc))
    proc = run_cli(["harness", "drift", "--harness", "claude", "--opted-in"], proj)
    assert proc.returncode == 1
    assert "missing deny-tier rule (ask): %s" % ask in proc.stdout
    assert "missing routine rule: %s" % allow in proc.stdout
    assert "missing or changed hook: subagentStart" in proc.stdout


def test_drift_reads_an_also_file(tmp_path, sandbox):
    """REQ-739 ADR-4: an `also:` file is compared like the main one, each row its own."""
    proj = git_repo(tmp_path / "proj")
    assert render_viafix(proj).returncode == 0
    drift = ["harness", "drift", "--harness", "viafix", "--adapter-path", VIAFIX_YML]
    proc = run_cli(drift, proj)
    assert proc.returncode == 0, proc.stdout
    for line in ("harness-config viafix .viafix/settings.json: synced",
                 "harness-config viafix .viafix/also.json: synced"):
        assert line in proc.stdout
    main = proj / ".viafix" / "settings.json"
    doc = json.loads(main.read_text())
    doc["permissions"]["deny"].remove("command(rm)")
    main.write_text(json.dumps(doc))
    also = proj / ".viafix" / "also.json"
    doc = json.loads(also.read_text())
    doc["permissions"]["allow"].remove("Bash(npm:*)")
    also.write_text(json.dumps(doc))
    proc = run_cli(drift, proj)
    assert proc.returncode == 1
    assert "harness-config viafix .viafix/settings.json: stale" in proc.stdout
    assert "harness-config viafix .viafix/also.json: stale" in proc.stdout
    assert "missing deny-tier rule (deny): command(rm)" in proc.stdout
    assert "missing routine rule: Bash(npm:*)" in proc.stdout


# --------------------------------------------------------------------------- BR-6 / AC-6
def test_printed_line(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    proc = run_init(proj, "copilot")
    line = [l for l in proc.stdout.splitlines() if l.startswith("copilot --")]
    assert len(line) == 1
    render = run_cli(["harness", "render", "--harness", "copilot"], proj)
    assert render.returncode == 0 and line[0] in render.stdout
    allow, deny = flags(line[0])
    for want in ("shell(git status:*)", "shell(gh pr view:*)", "shell(gh pr create:*)",
                 "shell(npm test:*)", "shell(gh api:*)", "shell(git worktree:*)",
                 "shell(npm ci)", "shell(pwd)", "shell(git config user.email)"):
        assert want in allow, want
    for absent in ("git push", "git branch", "git -C", "if [ -f .adlc/partials/"):
        assert not [p for p in allow if inner(p) == absent], absent
    for want in ("git push --force", "git branch -D", "gh pr merge", "terraform apply",
                 "rm -rf", "./deploy.sh", "gh release"):
        assert [p for p in deny if inner(p) == want], want
    assert copilot()["deny_tier_render"] == {"user": "deny"}

    for needle in ("git.read [git branch] inexpressible", "git.write [git push] inexpressible",
                   "git.read [git -C] inexpressible", "git.write [git -C] inexpressible",
                   "git.config.identity [git -C] inexpressible",
                   "fence.partial-source [if [ -f .adlc/partials/] inexpressible",
                   "will prompt", "every `git -C ...` call will prompt",
                   "subcommand granularity admits"):
        assert needle in render.stderr, needle
    _findings, failures = hr.fidelity(copilot(), perms(), hr.result_for(copilot(), TOOLKIT))
    assert failures == []
    table = copilot()["accepted_fidelity"]
    assert sum(1 for k in table if k.endswith(":git -C")) == 3
    assert not os.path.exists(os.path.join(os.environ["HOME"], ".copilot"))


def test_unverified_records_are_not_checked_but_a_pass_is(tmp_path):
    """Only an `unverified` record is skipped: the shipped adapter's measured records lint
    clean against the committed result file, and each fails with no file to compare with."""
    assert hr.fidelity(copilot(), perms(), hr.result_for(copilot(), TOOLKIT))[1] == []
    _f, failures = hr.fidelity(copilot(), perms(), None)
    assert sorted(m.split()[1] for m in failures if "no REQ-664 result file" in m) == [
        "deny_under_allow.env-prefix", "deny_under_allow.git-c", "deny_under_allow.prefix"]
    path = variant(tmp_path, COPILOT_YML, [(
        "shell-opener: {mechanism: deny, result: unverified",
        "shell-opener: {mechanism: deny, result: pass")])
    _f, failures = hr.fidelity(ha.load_adapter(path, toolkit=TOOLKIT), perms(),
                               hr.result_for(copilot(), TOOLKIT))
    assert any("deny_under_allow.shell-opener" in m and "no REQ-664 producer" in m
               for m in failures), failures


# --------------------------------------------------------------------------- BR-7 / AC-7
def test_one_instruction_file(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    run_init(proj, "copilot")
    assert render_viafix(proj).returncode == 0
    assert (proj / "AGENTS.md").is_file()
    assert not (proj / ".github" / "copilot-instructions.md").exists()
    md = sorted(p.name for p in proj.iterdir() if p.suffix == ".md")
    assert md == ["AGENTS.md"]


# --------------------------------------------------------------------------- BR-8 / AC-8
def test_command_base_render(tmp_path, sandbox):
    """A command-base render denies whole commands and names every widening (REQ-656 BR-8),
    on the fixture, the one adapter at that granularity (REQ-739 ADR-4)."""
    proj = git_repo(tmp_path / "proj")
    proc = render_viafix(proj)
    assert proc.returncode == 0, proc.stderr
    main = json.loads((proj / ".viafix" / "settings.json").read_text())["permissions"]
    allow, deny = main["allow"], main["deny"]
    for want in ("command(terraform)", "command(rm)", "command(./deploy.sh)"):
        assert deny.count(want) == 1, want
    for absent in ("command(git)", "command(gh)", "command(if)", "command(sh)",
                   "command(bash)", "command(gcloud)"):
        assert absent not in allow and absent not in deny
    assert allow.count("command(npm)") == 1
    assert not [e for e in allow + deny if " " in e], "no entry names a subcommand"
    for needle in ("git.read [git status] inexpressible",
                   "gh.merge [gh pr merge] deny-unsupported",
                   "widened to the whole command: `npm`, `pwd`, `rm`, `terraform`",
                   "fence.partial-source is not committed"):
        assert needle in proc.stderr, needle
    home = os.environ["HOME"]
    for rel in ("settings.json", "also.json"):
        assert home not in (proj / ".viafix" / rel).read_text()


# --------------------------------------------------------------------------- BR-9 / AC-9
def test_via_agents_render_is_a_noop(tmp_path, sandbox):
    """A `via:claude` surface renders nothing of its own (REQ-739 ADR-4)."""
    proj = git_repo(tmp_path / "proj")
    home_before = sorted(os.listdir(os.environ["HOME"]))
    proc = run_cli(["agents", "render", "--harness", "viafix", "--adapter-path", VIAFIX_YML],
                   proj)
    assert proc.returncode == 0, proc.stderr
    assert len(proc.stdout.strip().splitlines()) == 1
    assert "~/.claude/agents" in proc.stdout
    assert sorted(os.listdir(os.environ["HOME"])) == home_before
    assert os.listdir(str(proj)) == [".git"]
    render = render_viafix(proj)
    assert render.returncode == 0
    wrote = {os.path.relpath(os.path.join(d, f), str(proj))
             for d, _dirs, fs in os.walk(str(proj)) if ".git" not in d.split(os.sep) for f in fs}
    assert wrote == {".viafix/settings.json", ".viafix/also.json", "AGENTS.md"}
    assert sorted(os.listdir(os.environ["HOME"])) == home_before


# --------------------------------------------------------------------------- BR-10 / AC-10
def _checksum(root):
    h = hashlib.sha256()
    for dirpath, dirs, files in sorted(os.walk(root)):
        dirs.sort()
        for fn in sorted(files):
            path = os.path.join(dirpath, fn)
            h.update(path.encode())
            with open(path, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def test_doctor_rows_and_currency(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    checks = "harness:copilot,render-currency:copilot"
    nobin = run_cli(["doctor", "--checks", checks], proj)
    for cid in checks.split(","):
        assert "[SKIP] %s" % cid in nobin.stdout, nobin.stdout
    bindir = tmp_path / "bin"
    path = fake_bin(bindir, "copilot") + ":" + SYSTEM_PATH
    assert run_cli(["agents", "render", "--harness", "copilot"], proj).returncode == 0
    os.unlink(os.path.join(os.environ["HOME"], ".copilot", "agents", "reflector.agent.md"))
    before = _checksum(os.environ["HOME"])
    bad = run_cli(["doctor", "--checks", "harness:copilot,render-currency:copilot"], proj,
                  path=path)
    assert _checksum(os.environ["HOME"]) == before, "doctor writes nothing"
    assert "[FAIL] render-currency:copilot" in bad.stdout, bad.stdout
    assert "[FAIL] harness:copilot" not in bad.stdout
    assert "report-only" in bad.stdout
    fix = re.search(r"-> fix: (.*)", bad.stdout).group(1)
    assert fix == "adlc agents render --harness copilot"
    assert run_cli(fix.split()[1:], proj).returncode == 0
    good = run_cli(["doctor", "--checks", "render-currency:copilot"], proj, path=path)
    assert "[PASS] render-currency:copilot" in good.stdout, good.stdout
    # The committed copilot.json's readings, each recomputed: a fail reads fail, not unverified.
    detail = harness_doctor._deny_under_allow_detail(copilot(), TOOLKIT)
    assert detail == ("deny_under_allow: prefix=pass, git-c=fail, env-prefix=fail, "
                      "shell-opener=unverified")
    assert detail in good.stdout

    # Fact rows, on the fixture: every one of its rows carries a fact (REQ-739 ADR-4).
    path = fake_bin(bindir, "viafix") + ":" + SYSTEM_PATH
    facts = "\n".join(harness_doctor.fact_lines(viafix()))
    for fact in ("~/.claude/skills", "~/.claude/agents", "~/.agents/skills",
                 "agents and hooks come from Claude's paths"):
        assert fact in facts, fact
    rows = viafix()["doctor_rows"]
    assert {r["kind"] for r in rows} == {"path-exists"}
    assert {r["target"] for r in rows} == {"$HOME/.agents/skills", "$HOME/.claude/skills",
                                           "$HOME/.claude/agents"}
    assert all("fact" in r for r in rows)
    assert harness_doctor.row_outcomes(viafix(), TOOLKIT, str(proj)) == [], \
        "a fact row is never judged, so an absent path cannot fail render-currency"
    # A fact row on a machine with nothing mounted reports, and render-currency passes.
    # The fixture renders no user-level file, so BUG-320's nothing-rendered SKIP never
    # answers for it and the check runs.
    out = run_cli(["harness", "doctor", "--harness", "viafix", "--adapter-path", VIAFIX_YML],
                  proj, path=path).stdout
    assert "[PASS] render-currency:viafix" in out, out
    assert "[FAIL]" not in out

    grep = subprocess.run(["grep", "-rnE", "def check_harness_(copilot|codex|antigravity)",
                           os.path.dirname(ADLC), "--include=*.py"],
                          capture_output=True, text=True)
    assert grep.stdout == ""


def test_deny_under_allow_recompute(tmp_path):
    for adapter in (copilot(), viafix()):
        assert [(s, st) for s, st, _w in harness_doctor.deny_under_allow_status(adapter, None)] \
            == [(s, "unverified") for s in SHAPES]
    rec = ('prefix: {mechanism: deny, result: pass, harness_version: "GitHub Copilot CLI '
           '1.0.119.", source: probe}')
    path = variant(tmp_path, COPILOT_YML, [(rec, rec.replace(
        '"GitHub Copilot CLI 1.0.119."', "1.2.3"))])
    a = ha.load_adapter(path, toolkit=TOOLKIT)
    def status(result):
        return dict((s, st) for s, st, _w in harness_doctor.deny_under_allow_status(a, result))
    assert status(None)["prefix"] == "unverified"
    def result(version, verdict):
        return {"harness_version": version, "probes": {"ask-tier-deny": {"sub_results": {
            "deny-under-allow": {"status": verdict}}}}}
    assert status(result("9.9.9", "pass"))["prefix"] == "unverified"
    assert status(result("1.2.3", "fail"))["prefix"] == "unverified"
    assert status(result("1.2.3", "pass"))["prefix"] == "pass"


def test_deny_under_allow_reports_a_matching_fail_as_fail():
    """REQ-732 ADR-7: a `fail` record is a measured result. It reads `fail` when the result
    file agrees, and `unverified` with the reason when it does not, as a `pass` does."""
    a = copilot()
    version = a["capabilities"]["deny_under_allow"]["git-c"]["harness_version"]
    def readings(version, status):
        result = {"harness_version": version, "probes": {"ask-tier-deny": {"sub_results": {
            "wrapped-allow": {"status": status, "basis": "allow-necessary"}}}}}
        return dict((s, (st, why)) for s, st, why
                    in harness_doctor.deny_under_allow_status(a, result))
    assert a["capabilities"]["deny_under_allow"]["git-c"]["result"] == "fail"
    assert readings(version, "fail")["git-c"] == ("fail", "")
    st, why = readings(version, "pass")["git-c"]
    assert st == "unverified" and "record says 'fail'" in why
    st, why = readings("9.9.9", "fail")["git-c"]
    assert st == "unverified" and "harness_version" in why
    st, why = dict((s, (st, w)) for s, st, w
                   in harness_doctor.deny_under_allow_status(a, None))["git-c"]
    assert st == "unverified" and "no REQ-664 result file" in why
    # The committed result: each measured record reads as recorded.
    committed = hr.result_for(a, TOOLKIT)
    assert [(s, st) for s, st, _w in harness_doctor.deny_under_allow_status(a, committed)] == [
        ("prefix", "pass"), ("git-c", "fail"), ("env-prefix", "fail"),
        ("shell-opener", "unverified")]


def test_adapters_declare_data_not_code():
    for fn in os.listdir(os.path.dirname(ADLC)):
        if fn.startswith("harness_") and fn.endswith(".py") and fn != "harness_probe.py":
            text = open(os.path.join(os.path.dirname(ADLC), fn), encoding="utf-8").read()
            assert not re.search(r"""==\s*["'](copilot|codex|antigravity)["']""", text), fn


# --------------------------------------------------------------------------- BR-14 / AC-14
def test_no_flag_writes_nothing_new(tmp_path, sandbox):
    def tree(root):
        return sorted(os.path.relpath(os.path.join(d, f), str(root))
                      for d, _dirs, fs in os.walk(str(root)) if ".git" not in d.split(os.sep)
                      for f in fs)
    plain = git_repo(tmp_path / "plain")
    run_init(plain, None)
    assert tree(plain) == [".claude/settings.json", "AGENTS.md", "CLAUDE.md"]
    bindir = tmp_path / "bin"
    fake_bin(bindir, "copilot")
    path = fake_bin(bindir, "codex") + ":" + SYSTEM_PATH
    detected = git_repo(tmp_path / "detected")
    run_init(detected, None, path=path)
    assert tree(detected) == tree(plain)
    for rel in tree(plain):
        assert (plain / rel).read_bytes() == (detected / rel).read_bytes()
    home = os.environ["HOME"]
    assert not os.path.exists(os.path.join(home, ".copilot"))
    assert not os.path.exists(os.path.join(home, ".codex"))
    assert not os.path.exists(os.path.join(home, ".claude"))
    assert (plain / ".claude" / "settings.json").read_text() == open(
        os.path.join(TOOLKIT, "harness", "claude", "rendered", "settings.json"),
        encoding="utf-8").read()


# --------------------------------------------------------------------------- Phase 5
def _lint():
    sys.path.insert(0, os.path.join(TOOLKIT, "tools", "lint-skills"))
    import check
    return check


def test_a_local_tool_dir_does_not_fail_parity(tmp_path):
    """A contributor's own `.github/hooks/`, or the `.cursor/` a retired harness left
    behind (REQ-739 BR-9), is theirs, not a render."""
    tk = tmp_path / "tk"
    for d in ("harness", "templates", "agents", ".claude", "partials", *hr.skill_names(TOOLKIT)):
        shutil.copytree(os.path.join(TOOLKIT, d), str(tk / d),
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
    copy_results(tk)
    (tk / ".cursor").mkdir()
    (tk / ".cursor" / "cli.json").write_text('{"permissions": {"allow": ["Shell(make)"]}}\n')
    (tk / ".github" / "hooks").mkdir(parents=True)
    assert all(r[3] == "in-parity" for r in hr.parity(str(tk)))
    (tk / ".claude" / "settings.json").write_text("{}\n")
    assert [r[2] for r in hr.parity(str(tk)) if r[3] != "in-parity"] == [".claude/settings.json"]


def test_goldens_read_the_result_a_real_render_reads(tmp_path):
    """REQ-732 BR-10, AC-10: a valid `prefix` pass (`basis: allow-necessary`) restores none
    of Copilot's `git push`, `git branch` or `git -C` allows, because each is in
    never_restore: an env prefix gets past a deny under an allow. The golden a real render
    writes from that result does not move, and allowlist-fidelity still reports all three."""
    tk = tmp_path / "tk"
    for d in ("harness", "templates", "agents", ".claude", "partials", *hr.skill_names(TOOLKIT)):
        shutil.copytree(os.path.join(TOOLKIT, d), str(tk / d),
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
    yml = tk / "harness" / "copilot.yml"
    text = yml.read_text(encoding="utf-8")
    # A `prefix` pass alone: the other measured shapes read unverified here.
    for shape, value in (("prefix", "pass, harness_version: 1.2.3"),
                         ("git-c", "unverified, harness_version: unverified"),
                         ("env-prefix", "unverified, harness_version: unverified")):
        rec = re.compile(r"^(    %s: )\{[^}\n]*\}$" % re.escape(shape), re.M)
        assert len(rec.findall(text)) == 1, shape
        text = rec.sub(lambda m: m.group(1) + "{mechanism: deny, result: %s, source: probe}"
                       % value, text)
    yml.write_text(text, encoding="utf-8")
    probes = tk / ".adlc" / "research" / "harness-probes"
    probes.mkdir(parents=True)
    # Read-root rows that support either read grant, so the declared one stays on the line
    # whichever the measurement chose (REQ-736 ADR-8).
    (probes / "copilot.json").write_text(json.dumps({
        "harness_version": "1.2.3", "probes": {"ask-tier-deny": {"sub_results": {
            "deny-under-allow": {"status": "pass", "basis": "allow-necessary"}}},
            "read-root": {"status": "pass", "sub_results": {
                row: {"status": status} for row, status in (
                    ("add-dir-two-level", "pass"), ("add-dir-shell-write", "fail"),
                    ("add-dir-shell-write-via-link", "fail"), ("read-allow-direct", "pass"),
                    ("read-allow-via-link", "pass"))}}}}))
    adapter = ha.load_adapter(str(yml), toolkit=str(tk))
    result = hr.result_for(adapter, str(tk))
    assert hr.restore_ok(adapter, "prefix", "printed", result), "the record is a valid pass"

    hr.write_goldens(str(tk))
    golden = os.path.join("harness", "copilot", "rendered", "printed-permissions.txt")
    line = (tk / golden).read_text(encoding="utf-8")
    assert line == open(os.path.join(TOOLKIT, golden), encoding="utf-8").read(), \
        "a prefix pass moves no Copilot golden"
    allow, _deny = flags(line)
    for absent in ("git push", "git branch", "git -C"):
        assert not [p for p in allow if inner(p) == absent], absent
    assert all(r[3] == "in-parity" for r in hr.parity(str(tk)))

    findings, failures = hr.fidelity(adapter, perms(), result)
    assert failures == []
    reported = {(f.entry, f.command) for f in findings if f.verdict == "inexpressible"}
    for key in (("git.read", "git branch"), ("git.write", "git push"), ("git.read", "git -C"),
                ("git.write", "git -C"), ("git.config.identity", "git -C")):
        assert key in reported, key


def test_opted_in_needs_the_main_file(tmp_path, sandbox, monkeypatch):
    """REQ-656 BR-14, on the fixture: its `also:` file alone has not asked for the layer
    (another tool may keep that file as its own); its main file has."""
    proj = git_repo(tmp_path / "proj")
    shipped = ha.shipped_adapter_paths
    monkeypatch.setattr(ha, "shipped_adapter_paths",
                        lambda toolkit=None: shipped(toolkit) + [VIAFIX_YML])
    claude = ha.resolve_adapter("claude", toolkit=TOOLKIT)

    def opted():
        return [a["name"] for a in hr.opted_in_adapters(claude, str(proj), TOOLKIT)]

    (proj / ".viafix").mkdir()
    (proj / ".viafix" / "also.json").write_text('{"permissions": {"allow": ["Bash(make)"]}}\n')
    assert not hr.opted_in(viafix(), str(proj), TOOLKIT)
    assert opted() == ["claude"], "a project's own copy of the also: file has not opted in"
    (proj / ".viafix" / "settings.json").write_text("{}\n")
    assert hr.opted_in(viafix(), str(proj), TOOLKIT)
    assert opted() == ["claude", "viafix"]


def test_template_drift_fence_runs_opted_in():
    text = open(os.path.join(TOOLKIT, "template-drift", "SKILL.md"), encoding="utf-8").read()
    assert "harness drift --harness claude --opted-in" in text
    block = _lint().parse_sync_surface_block(text, "template-drift")
    assert "harness-config" in block
    for rel in (".github/hooks/adlc.json",):
        assert rel in text


def test_unguarded_source_walks_the_copilot_render(tmp_path):
    check = _lint()
    assert check.check_hook_sources(_root_with_hook("adlc_ethos_inject\n", tmp_path)) == []
    bad = _root_with_hook(". .adlc/partials/ethos-inject.sh 2>/dev/null || . x\n", tmp_path)
    assert [f.check for f in check.check_hook_sources(bad)] == ["unguarded-source"]


def _root_with_hook(command, tmp_path):
    root = tmp_path / ("r%d" % len(list(tmp_path.glob("r*"))))
    rendered = root / "harness" / "copilot" / "rendered"
    rendered.mkdir(parents=True)
    (rendered / "adlc.json").write_text(json.dumps({
        "version": 1, "hooks": {"sessionStart": [{"type": "command", "bash": command}]}}))
    return root


def test_a_fact_needs_a_path_exists_row(tmp_path):
    path = variant(tmp_path, COPILOT_YML, [(
        "    kind: path-exists\n    target: $HOME/.agents/skills\n",
        "    kind: marker-present\n    target: {path: $HOME/.agents/skills, marker: x}\n")])
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert "doctor_rows[0].fact" in str(exc.value)


def test_summary_stays_on_the_rendered_scope(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    claude_project = run_cli(["harness", "render", "--harness", "claude", "--dry-run"], proj)
    assert "will prompt" not in claude_project.stderr
    for scope in ("exec", "user"):
        proc = run_cli(["harness", "render", "--harness", "claude", "--scope", scope], proj)
        assert "will prompt" not in proc.stderr and "no hard deny" not in proc.stderr, scope


def test_a_printed_render_with_no_broad_spelling_keeps_the_plain_remedy(tmp_path):
    path = variant(tmp_path, VIAFIX_YML, [])
    adapter = ha.load_adapter(path, toolkit=TOOLKIT)
    assert hr.printed_fence_remedy(adapter) == hr.fence_remedy(adapter)
    assert "WIDENING" in hr.printed_fence_remedy(copilot())


def test_failing_currency_still_reports_deny_under_allow(tmp_path, sandbox):
    proj = git_repo(tmp_path / "proj")
    path = fake_bin(tmp_path / "bin", "copilot") + ":" + SYSTEM_PATH
    # A render, then one copy gone: a FAIL, not BUG-320's nothing-rendered SKIP.
    assert run_cli(["agents", "render", "--harness", "copilot"], proj).returncode == 0
    os.unlink(os.path.join(os.environ["HOME"], ".copilot", "agents", "reflector.agent.md"))
    out = run_cli(["doctor", "--checks", "render-currency:copilot"], proj, path=path).stdout
    assert "[FAIL] render-currency:copilot" in out and "deny_under_allow: prefix=pass" in out


# --------------------------------------------------------------------------- goldens
def test_goldens_round_trip(tmp_path):
    tk = tmp_path / "tk"
    for d in ("harness", "templates", "agents", ".claude", "partials", *hr.skill_names(TOOLKIT)):
        shutil.copytree(os.path.join(TOOLKIT, d), str(tk / d),
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
    copy_results(tk)
    assert hr.write_goldens(str(tk)) == []
    golden = tk / "harness" / "copilot" / "rendered" / "printed-permissions.txt"
    golden.write_text(golden.read_text().replace("git status", "git statuz"))
    bad = [r for r in hr.parity(str(tk)) if r[3] != "in-parity"]
    assert [r[2] for r in bad] == ["harness/copilot/rendered/printed-permissions.txt"]
    agents = tk / "agents" / "reflector.md"
    agents.write_text(agents.read_text().replace("tools: Read, Grep, Glob", "tools: Read, Write"))
    assert "harness/copilot/rendered/agents.json" in [
        r[2] for r in hr.parity(str(tk)) if r[3] != "in-parity"]
    assert sorted(hr.write_goldens(str(tk))) == ["harness/antigravity/rendered/agents.json",
                                                 "harness/codex/rendered/agents.json",
                                                 "harness/copilot/rendered/agents.json",
                                                 "harness/copilot/rendered/printed-permissions.txt"]
    assert all(r[3] == "in-parity" for r in hr.parity(str(tk)))


def test_shipped_goldens_name_the_rendered_files():
    root = os.path.join(TOOLKIT, "harness")
    assert sorted(os.listdir(os.path.join(root, "copilot", "rendered"))) == [
        "adlc.json", "agents.json", "printed-permissions.txt"]
    # One directory per shipped adapter, and no other (REQ-739 BR-1).
    assert sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))) == [
        "antigravity", "claude", "codex", "copilot"]
    manifest = json.load(open(os.path.join(root, "copilot", "rendered", "agents.json"),
                              encoding="utf-8"))
    assert manifest["task-implementer.agent.md"] is None
    assert manifest["correctness-reviewer.agent.md"] == "read, search, execute"


# --------------------------------------------------------------------------- REQ-722 model_family
#: The architecture's table (REQ-722 "Harness adapter `model_family` key"), and the schema
#: version each adapter declared before the key existed: the key needs no bump.
MODEL_FAMILIES = {"claude": ("anthropic", 1), "codex": ("openai", 3),
                  "copilot": ("unknown", 2), "antigravity": ("unknown", 4)}


def shipped(name):
    return os.path.join(TOOLKIT, "harness", name + ".yml")


@pytest.mark.parametrize("name", sorted(MODEL_FAMILIES))
def test_shipped_adapters_declare_model_family(name):
    """AC: every shipped adapter loads and declares the value in the architecture's table."""
    adapter = ha.load_adapter(shipped(name), toolkit=TOOLKIT)
    family, version = MODEL_FAMILIES[name]
    assert adapter["model_family"] == family
    assert ha.model_family(adapter) == family
    assert adapter["schema_version"] == version


def test_multi_family_adapters_declare_unknown():
    """BR-3: a harness that can run more than one family says `unknown` out loud rather than
    leaving the key out, so no later edit reads its silence as a family."""
    for name in ("copilot", "antigravity"):
        lines = open(shipped(name), encoding="utf-8").read().split("\n")
        assert lines.count("model_family: unknown") == 1, name
        assert ha.model_family(ha.load_adapter(shipped(name), toolkit=TOOLKIT)) == "unknown"


@pytest.mark.parametrize("value", ["gpt-5", "Anthropic", "openai-compatible", "\"\"",
                                   "\" openai\"", "[openai]", "1"])
def test_model_family_outside_the_enum_is_refused(tmp_path, value):
    """AC: `model_family: gpt-5` fails to load with the field named. A model name, a case
    variant, a substring and a non-string are each refused, never folded (BR-2)."""
    path = variant(tmp_path, shipped("codex"), [("model_family: openai",
                                                 "model_family: %s" % value)])
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert exc.value.field == "model_family"
    assert "anthropic, openai" in str(exc.value)


def test_absent_model_family_reads_unknown(tmp_path):
    path = variant(tmp_path, shipped("claude"), [("model_family: anthropic\n", "")])
    adapter = ha.load_adapter(path, toolkit=TOOLKIT)
    assert "model_family" not in adapter
    assert ha.model_family(adapter) == "unknown"


@pytest.mark.parametrize("name", sorted(MODEL_FAMILIES))
def test_model_family_needs_no_schema_bump(tmp_path, name):
    """The version gate: the key is read at every known version, and no fifth version
    exists. A bump would move claude, codex and copilot across the schema-3 render
    rule; each adapter keeps its version. The doctor's nothing-rendered SKIP no longer
    depends on the version (BUG-320)."""
    assert ha.KNOWN_SCHEMA_VERSIONS == (1, 2, 3, 4)
    adapter = ha.load_adapter(shipped(name), toolkit=TOOLKIT)
    family, version = MODEL_FAMILIES[name]
    assert (adapter["schema_version"], adapter["model_family"]) == (version, family)
    path = variant(tmp_path, shipped(name), [("schema_version: %d" % version,
                                              "schema_version: 5")])
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert exc.value.field == "schema_version"


def test_an_enum_that_will_not_load_refuses_the_adapter(tmp_path, monkeypatch):
    """Fail closed: with no enum to check against, a declared family is not taken on trust."""
    def missing():
        raise OSError("no model_family.py")
    monkeypatch.setattr(ha, "model_families", missing)
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(shipped("claude"), toolkit=TOOLKIT)
    assert exc.value.field == "model_family"


# --------------------------------------------------------------------------- BUG-313
#: A line that runs the forge adapter's merge: the function name, then an argument.
MERGE_CALL = re.compile(r"adlc_forge_pr_merge [<-]")


def test_bug_313_the_forge_merge_entry_point_is_in_the_deny_tier():
    """BUG-313: every skill merges through ``adlc_forge_pr_merge``, and a harness matches
    its rules against the command text it is shown, never what a shell function runs. On
    the 2026-12-03 Copilot dogfood the pipeline's two merges reached Copilot's prompt with
    the ``gh pr merge`` hard deny on the line, because no deny named the adapter."""
    entry = [e for e in perms()["entries"] if e["id"] == "gh.merge"][0]
    assert entry["tier"] == "deny"
    assert ["adlc_forge_pr_merge"] in entry["commands"]
    assert "--deny-tool 'shell(adlc_forge_pr_merge:*)'" in printed()[0]
    rendered = os.path.join(TOOLKIT, "harness")
    claude = json.load(open(os.path.join(rendered, "claude", "rendered", "settings.json")))
    assert "Bash(adlc_forge_pr_merge:*)" in claude["permissions"]["ask"]
    assert "Bash(adlc_forge_pr_merge:*)" not in claude["permissions"]["allow"]
    assert "command(adlc_forge_pr_merge)" in \
        viafix_files()["settings.json"]["permissions"]["deny"]
    codex = open(os.path.join(rendered, "codex", "rendered", "adlc.rules")).read()
    assert 'prefix_rule(pattern=["adlc_forge_pr_merge"], decision="prompt")' in codex


def test_bug_313_every_merge_site_hands_a_refused_merge_to_the_operator():
    """A harness that renders the deny tier hard refuses the merge fence, so each site that
    runs the merge says what to do then, and the rule lives once, in ``partials/forge.md``
    (LESSON-712: a rule about who does X needs a census of every site that does X)."""
    skills = [d for d in sorted(os.listdir(TOOLKIT))
              if os.path.isfile(os.path.join(TOOLKIT, d, "SKILL.md"))]
    files = []
    for top in skills + ["agents"]:
        for base, _dirs, names in os.walk(os.path.join(TOOLKIT, top)):
            files += [os.path.join(base, n) for n in names if n.endswith(".md")]
    sites, bare = [], []
    for path in files:
        for no, line in enumerate(open(path, encoding="utf-8"), 1):
            if MERGE_CALL.search(line):
                where = "%s:%d" % (os.path.relpath(path, TOOLKIT), no)
                sites.append(where)
                if '`partials/forge.md` "A refused merge"' not in line:
                    bare.append(where)
    assert len(sites) >= 7, sites
    assert bare == []
    forge = open(os.path.join(TOOLKIT, "partials", "forge.md"), encoding="utf-8").read()
    section = forge.split("### A refused merge (BUG-313)", 1)[1].split("\n## ", 1)[0]
    assert "do not retry it in another spelling" in section
    assert "adlc_forge_pr_view <prUrl> --json state,mergeCommit" in section


# ---- REQ-662 ADR-21: exec.child_token_login ---------------------------------------------------
CHILD_TOKEN_LOGIN = ('  child_token_login:\n    refused_prefixes: [ghp_]\n'
                     '    refused: "a classic personal access token"\n'
                     '    accepted: "a fine-grained personal access token with the Copilot '
                     'Requests permission, or an OAuth token"\n')


def _copilot_with(tmp_path, old, new):
    text = open(COPILOT_YML, encoding="utf-8").read()
    assert text.count(old) == 1, old
    path = tmp_path / "copilot.yml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return str(path)


def test_child_token_login_loads_and_each_malformed_spelling_refuses(tmp_path):
    """REQ-662 ADR-21: `exec.child_token_login` is `{refused_prefixes, refused, accepted}`,
    every key required, `refused_prefixes` a non-empty list of non-empty strings and the other
    two non-empty strings; an unknown key refuses. The shipped Copilot block declares it, and a
    block without it loads (no check)."""
    shipped = ha.load_adapter(COPILOT_YML, toolkit=TOOLKIT)["exec"]["child_token_login"]
    assert shipped == {"refused_prefixes": ["ghp_"], "refused": "a classic personal access token",
                       "accepted": "a fine-grained personal access token with the Copilot "
                                   "Requests permission, or an OAuth token"}
    absent = ha.load_adapter(_copilot_with(tmp_path, CHILD_TOKEN_LOGIN, ""), toolkit=TOOLKIT)
    assert "child_token_login" not in absent["exec"]
    assert "child_token_login" not in ha.resolve_adapter("claude", None, TOOLKIT)["exec"]
    field = "exec.child_token_login"
    cases = [
        ("  child_token_login: [ghp_]\n", field, "must be a mapping"),
        ("  child_token_login: {refused_prefixes: [ghp_], refused: a, accepted: b, why: c}\n",
         field + ".why", "unknown key"),
        ("  child_token_login: {refused_prefixes: [ghp_], refused: a}\n", field + ".accepted",
         "is required"),
        ("  child_token_login: {refused: a, accepted: b}\n", field + ".refused_prefixes",
         "is required"),
        ("  child_token_login: {refused_prefixes: [], refused: a, accepted: b}\n",
         field + ".refused_prefixes", "must not be empty"),
        ("  child_token_login: {refused_prefixes: ghp_, refused: a, accepted: b}\n",
         field + ".refused_prefixes", "must be a list"),
        ('  child_token_login: {refused_prefixes: [ghp_, ""], refused: a, accepted: b}\n',
         field + ".refused_prefixes[1]", "non-empty string"),
        ('  child_token_login: {refused_prefixes: [ghp_], refused: "", accepted: b}\n',
         field + ".refused", "non-empty string"),
        ("  child_token_login: {refused_prefixes: [ghp_], refused: a, accepted: [b]}\n",
         field + ".accepted", "non-empty string"),
    ]
    for i, (spelled, want, reason) in enumerate(cases):
        folder = tmp_path / str(i)
        folder.mkdir()
        with pytest.raises(ha.AdapterError) as caught:
            ha.load_adapter(_copilot_with(folder, CHILD_TOKEN_LOGIN, spelled), toolkit=TOOLKIT)
        assert caught.value.field == want, (spelled, str(caught.value))
        assert reason in str(caught.value), (spelled, str(caught.value))
