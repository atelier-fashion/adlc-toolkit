"""REQ-662 stage 2 (TASK-345): GitHub Copilot CLI's exec block as shipped.

Every value is read through the engine (``exec_adapter.load``) from ``harness/copilot.yml`` and
checked against the committed result file ``.adlc/research/harness-probes/copilot.json``. No
case runs a real ``copilot``: the binary is passed by name, or is the exec fake in its Copilot
profile (``fake_harness/exec_harness.py``). The recorded real run is TASK-346's.
"""

import ast
import copy
import importlib
import json
import os
import re
import shutil
import stat
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_probe as hp  # noqa: E402
import harness_render as hr  # noqa: E402
import sprint_exec as se  # noqa: E402

TOOLKIT = eh.TOOLKIT
COPILOT_YML = os.path.join(TOOLKIT, "harness", "copilot.yml")
RESULT = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes", "copilot.json")
#: What `copilot --no-auto-update --version` printed where the result file was recorded. Passed
#: to the verdict as the installed version.
COPILOT_VERSION = "GitHub Copilot CLI 1.0.119."
#: The probe run every exec.probes row cites.
RAN_AT = "2026-12-08T18:54:37Z"
BRANCH = "feat/REQ-901-sample"
WT = "/abs/repo/.worktrees/REQ-901"
RUN_DIR = "/run/0123abcd"
VALUES = {"worktree": WT, "last_message": RUN_DIR + "/stdout.last-message.txt",
          "branch": BRANCH}
SETTINGS = RUN_DIR + "/settings.json"
#: ADR-13's launch, the argv the stdin-prompt probe's `without-prompt-flag` variant ran.
PINNED = ["--output-format", "json", "--no-ask-user", "--trust-folder", "--no-auto-update"]
#: The resume's pin: the launch's less `--trust-folder`, which Copilot 1.0.119 refuses beside
#: `--resume` (TASK-346's recorded run, copilot-exec-manual.md).
RESUME_PINNED = ["--output-format", "json", "--no-ask-user", "--no-auto-update"]
ISOLATION = ["--disable-builtin-mcps", "--no-custom-instructions"]
#: ADR-13's list, read from the installed 1.0.119 `--help` on 2026-12-08: each flag that allows
#: without a prompt, widens a path, URL or tool set, adds a config or an MCP server, shares the
#: session, or runs another session than the engine's.
INSTALLED_BYPASSES = (
    "--allow-all", "--allow-all-tools", "--allow-all-paths", "--allow-all-urls",
    "--allow-all-mcp-server-instructions", "--allow-url", "--yolo", "--assisted-approval",
    "--autopilot", "--mode", "--add-dir", "--plugin-dir", "--additional-mcp-config",
    "--enable-all-github-mcp-tools", "--add-github-mcp-tool", "--add-github-mcp-toolset",
    "--enable-mcp-server", "--share", "--share-gist", "--bash-env", "--continue", "--agent",
    "--session-id", "-r", "--connect", "--extension-sdk-path")


def copilot():
    """The Copilot adapter as the exec engine reads it."""
    return ea.load("copilot", TOOLKIT)


def result():
    return hr.load_result_file(RESULT)


def reading(changes):
    """The committed copilot.json with ``{probe: status}`` or ``{probe/variant: status}``
    changed, in memory."""
    doc = copy.deepcopy(result())
    for key, status in changes.items():
        probe, _, sub = key.partition("/")
        if sub:
            doc["probes"][probe]["sub_results"][sub]["status"] = status
        else:
            doc["probes"][probe]["status"] = status
    return doc


def with_exec(adapter, **keys):
    """``adapter`` reading an exec block with these keys replaced."""
    return ea.ExecAdapter(dict(adapter.adapter, exec=dict(adapter.block, **keys)), TOOLKIT)


def variant(tmp_path, edits):
    """A copy of harness/copilot.yml with ``edits`` applied, same basename."""
    text = open(COPILOT_YML, encoding="utf-8").read()
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    folder = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    folder.mkdir()
    path = folder / "copilot.yml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def pairs(allow, deny):
    return ["--allow-tool"] + list(allow) + ["--deny-tool"] + list(deny)


def perms():
    return ha.load_permissions(ha.permissions_path(TOOLKIT))


def test_copilot_block_loads_and_reads_verified():
    """BR-1, AC-1, BR-11: the block loads at exec schema 2 and the verdict over the committed
    copilot.json reads verified with 1.0.119 installed, on ADR-14's two readings: an
    allowlist-loaded that reads n/a, and a runner-prefix that fails only on the env-prefixed
    runner pattern. exec.probes cites every required probe as the 2026-12-08 run recorded it.
    The same block with `fence_runner_env: refused` reads unverified naming fence-vs-allowlist;
    a stale cache, another installed version, no binary and no result file each read
    unverified."""
    adapter = copilot()
    block = adapter.block
    assert block["exec_schema_version"] == ha.EXEC_SCHEMA_VERSION == 2
    assert block["verification"] == "probes" and block["status"] == "verified"
    assert block["harness_version"] == result()["harness_version"] == COPILOT_VERSION
    assert block["context_delivery"] == "prompt" and block["fence_runner_env"] == "admitted"
    verdict = ev.verdict(adapter, result(), COPILOT_VERSION)
    assert verdict.verified, verdict.summary()
    assert verdict.doctor_line() == "exec: verified"
    assert verdict.readings["trust-then-headless/allowlist-loaded"] == "n/a"
    assert verdict.readings["fence-vs-allowlist/runner-prefix"] == "fail"
    assert verdict.readings["fence-vs-allowlist/runner-env-prefix"] == "fail"
    cited = {row["id"]: row for row in block["probes"]}
    assert set(cited) == set(ev.required(block)) and len(cited) == 7
    for probe, row in cited.items():
        record = result()["probes"][probe]
        assert (row["status"], row["ran_at"], row["harness_version"]) == (
            record["status"], record["ran_at"], result()["harness_version"]), probe
        assert row["ran_at"] == RAN_AT, probe
    refused = ev.verdict(with_exec(adapter, fence_runner_env="refused"), result(),
                         COPILOT_VERSION)
    assert refused.subjects == ["fence-vs-allowlist"], refused.summary()
    assert "runner-prefix variant must pass" in refused.summary()
    assert refused.doctor_line() == "exec: unverified (fence-vs-allowlist)"
    stale = ev.verdict(with_exec(adapter, status="unverified"), result(), COPILOT_VERSION)
    assert stale.subjects == ["status"]
    for installed in ("GitHub Copilot CLI 1.0.120.", None):
        assert ev.verdict(adapter, result(), installed).subjects == ["installed-version"]
    assert not ev.verdict(adapter, None, COPILOT_VERSION).verified
    assert ev.read_result(adapter, TOOLKIT) == result()
    assert "copilot" in ea.staged_harnesses(TOOLKIT)


def test_copilot_context_delivery_hooks_is_refused_by_the_preflight(tmp_path):
    """AC-1: the same block declaring `context_delivery: hooks` is refused by the pre-flight
    by name, as today, before anything is launched; its verdict would read unverified too,
    since the block cites no session-start-context."""
    hooks = with_exec(copilot(), context_delivery="hooks")
    assert ev.verdict(hooks, result(), COPILOT_VERSION).subjects == ["session-start-context"]
    box = eh.adapter_sandbox(tmp_path, "copilot")
    path = os.path.join(box.toolkit, "harness", "copilot.yml")
    text = open(path, encoding="utf-8").read()
    assert text.count("  context_delivery: prompt\n") == 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace("  context_delivery: prompt\n", "  context_delivery: hooks\n"))
    with pytest.raises(se.Refused, match="exec.context_delivery hooks has no engine arm yet.*"
                                         "harness copilot's `hooks` would change nothing"):
        box.orch().preflight(box.reqs, harness="copilot", shared=True)
    assert not box.argvs()


def test_an_unstaged_adapter_is_refused_naming_the_staged_ones():
    """REQ-662 Amendments: stage 2 staged Copilot and stage 3 Antigravity, so no shipped adapter
    keeps a placeholder; the test-only `viafix` adapter, which does, is refused by name, the
    refusal naming what is staged."""
    assert ea.staged_harnesses(TOOLKIT) == ["copilot", "codex", "antigravity"]
    viafix = os.path.join(HERE, "fixtures", "harness", "viafix.yml")
    assert ha.load_adapter(viafix, toolkit=TOOLKIT)["exec"] == {"flags": "unverified"}
    with pytest.raises(ea.ExecRefused) as caught:
        ea.load("viafix", TOOLKIT, adapter_path=viafix)
    assert str(caught.value) == ("harness viafix has no exec block yet (REQ-662 ships one "
                                 "harness per stage; copilot, codex, antigravity are staged)")


def test_copilot_launch_and_resume_argv_snapshot():
    """BR-2, AC-2, BR-16: the launch is `copilot --output-format json --no-ask-user
    --trust-folder --no-auto-update`, the argv the stdin-prompt probe's `without-prompt-flag`
    variant ran, then the isolation flags and the renderer's `--allow-tool` and `--deny-tool`
    rules; the resume drops `--trust-folder`, which Copilot refuses beside `--resume` (the
    recorded run), and adds `--resume <id>` after the pin. Neither holds `-p`, `-s` or `-C` or
    a forbidden flag; the operator's `--model` sits after the template, and a token off the
    template is refused at launch and at resume."""
    adapter = copilot()
    allow, deny = adapter.tiers(BRANCH, result=result())
    fresh = adapter.launch_argv("/bin/copilot", allow, deny, settings=SETTINGS, values=VALUES)
    assert fresh == ["/bin/copilot"] + PINNED + ISOLATION + pairs(allow, deny)
    resumed = adapter.launch_argv("/bin/copilot", allow, deny, resume="S-1", settings=SETTINGS,
                                  values=VALUES)
    assert resumed == (["/bin/copilot"] + RESUME_PINNED + ["--resume", "S-1"] + ISOLATION
                       + pairs(allow, deny))
    with_model = adapter.launch_argv("/bin/copilot", allow, deny, extra=["--model", "m"],
                                     settings=SETTINGS, values=VALUES)
    assert with_model == ["/bin/copilot"] + PINNED + ["--model", "m"] + ISOLATION + pairs(
        allow, deny)
    for argv in (fresh, resumed, with_model):
        assert not {"-p", "-s", "-C", "--prompt", "--silent", "--cd"} & set(argv)
        assert ea.forbidden_in(argv, adapter.forbidden) is None
    # The template is the argv the declared variant measured; the other variant is that argv
    # with prompt_flag and its value.
    variants = result()["probes"]["stdin-prompt"]["sub_results"]
    assert adapter.block["prompt_delivery"] == "stdin"
    assert variants[adapter.block["prompt_variant"]]["status"] == "pass"
    measured = variants[adapter.block["prompt_variant"]]["evidence"]["command"]
    assert measured == ["copilot"] + adapter.template("launch") == ["copilot"] + PINNED
    flagged = variants["with-prompt-flag"]["evidence"]["command"]
    assert flagged == ["copilot"] + adapter.block["prompt_flag"] + [""] + PINNED
    assert adapter.template("resume") == RESUME_PINNED + ["--resume", "{session_id}"]
    # The closed world: what the builder made is accepted, and a token off it is refused.
    for argv, template, extra, resume in ((fresh, "launch", [], None),
                                          (resumed, "resume", [], "S-1"),
                                          (with_model, "launch", ["--model", "m"], None)):
        added = {"operator": extra, "isolation": True, "add_dir": None, "allow": allow,
                 "deny": deny}
        vals = dict(VALUES, settings=SETTINGS, session_id=resume)
        assert adapter.closed_world(argv, template, added, vals) == argv
        for token in (["-p", "x"], ["-s"], ["-C", "/tmp"], ["--allow-all-tools"],
                      ["--sandbox"], ["--resume", "S-2"]):
            with pytest.raises(ea.ExecRefused, match="closed world|forbidden"):
                adapter.closed_world(argv[:6] + token + argv[6:], template, added, vals)
    with pytest.raises(ea.ExecRefused, match="operator_flags"):
        adapter.launch_argv("/bin/copilot", allow, deny, extra=["--log-level", "all"],
                            settings=SETTINGS, values=VALUES)


def test_copilot_allow_and_deny_pairs_follow_the_tiers():
    """BR-4, AC-4, AC-23: one `--allow-tool` rule per routine command BR-3 keeps, the fence
    runner's `shell(<abs>/tools/adlc/fence-run:*)` allow once, and `write` for file edits; one
    `--deny-tool` rule per deny-tier and engine_deny command, spelled as the ask-tier-deny
    probe spelled its multi-token deny. No `git push`, `git branch`, `git worktree` or
    `git -C` allow and no env-prefix or opener allow: each is omitted, and every exec-scope
    loss is declared in accepted_fidelity, so the pre-flight's comparison passes. No deny is
    deny_unsupported."""
    adapter = copilot()
    allow, deny = adapter.tiers(BRANCH, result=result())
    runner = adapter.fence_runner()
    assert runner.endswith("/tools/adlc/fence-run") and os.path.isabs(runner)
    assert allow[0] == "write" and adapter.block["allow_tools"] == ["write"]
    assert allow.count("shell(%s:*)" % runner) == 1
    assert len(allow) == len(set(allow))
    routine = [" ".join(c) for e in perms()["entries"] if e["tier"] == "routine"
               for c in e["commands"]]
    shells = [rule[len("shell("):-len(":*)")] for rule in allow[1:]
              if rule.startswith("shell(") and rule.endswith(":*)")]
    assert len(shells) == len(allow) - 1, "every allow but write is a shell prefix rule"
    kept = [c for c in shells if c != runner]
    assert set(kept) <= set(routine)
    omitted = sorted(set(routine) - set(kept))
    assert omitted == sorted(["git branch", "git push", "git worktree",
                              "if [ -f .adlc/partials/"])
    for base in ("git push", "git branch", "git worktree", "git -C"):
        assert not [c for c in kept if c == base or c.startswith(base + " ")], base
    for opener in ("env ", "sh -c", "bash -c", "zsh -c", "eval "):
        assert not [c for c in kept if c.startswith(opener)], opener
    assert not [c for c in kept if "=" in c.split()[0]], "an env-prefixed allow"
    # The deny tier and engine_deny, each one rule, spelled `shell(<command>:*)`.
    tier = [c for e in perms()["entries"] if e["tier"] == "deny" for c in e["commands"]]
    want = []
    for command in tier + adapter.block["engine_deny"]:
        rule = adapter.spell(command, deny=True)
        if rule not in want:
            want.append(rule)
    assert deny == want and len(deny) == 30
    probe = result()["probes"]["ask-tier-deny"]["sub_results"]["multi-token-deny-under-allow"]
    assert probe["status"] == "pass"
    assert "shell(git push --force:*)" in probe["evidence"]["command"]
    assert "shell(git push --force:*)" in deny
    assert not set(allow) & set(deny)
    # Every exec-scope loss is declared, and none is a deny the harness cannot spell.
    verdict = ev.verdict(adapter, result(), COPILOT_VERSION)
    report = adapter.exec_report(result(), verdict)
    assert report.undeclared == [] and report.deny_unsupported == []
    assert report.whole_tier is None
    losses = {(f.entry, f.command): f.verdict for f in report.findings if f.verdict != "exact"}
    for (entry, command), verdict_text in losses.items():
        assert hr.accepted(adapter.adapter, entry, command, "exec") == verdict_text
    assert losses[("git.write", "git push")] == "inexpressible"
    assert losses[("git.write", "git worktree")] == "inexpressible"
    assert losses[(hr.FENCE_ID, "if [ -f .adlc/partials/")] == "inexpressible"
    # Remove one exec verdict and the comparison names it.
    loaded = copy.deepcopy(adapter.adapter)
    del loaded["accepted_fidelity"]["git.write:git worktree"]
    undeclared = ea.ExecAdapter(loaded, TOOLKIT).exec_report(result(), verdict).undeclared
    assert [(f.entry, f.command) for f in undeclared] == [("git.write", "git worktree")]


def _routine(box, command):
    """The sandbox ToolkitRoot's templates/permissions.yml with one routine entry holding
    ``command``, which extends a deny-tier spelling: on Copilot, where a deny wins over every
    allow, that deny would also refuse the routine command, so it is deny_unsupported."""
    path = os.path.join(box.toolkit, "templates", "permissions.yml")
    text = open(os.path.join(TOOLKIT, "templates", "permissions.yml"), encoding="utf-8").read()
    assert text.count("  - id: shell.pwd\n") == 1
    entry = ("  - id: fixture.extends\n    tier: routine\n    note: a test entry\n"
             "    commands:\n      - [%s]\n" % ", ".join(command))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace("  - id: shell.pwd\n", entry + "  - id: shell.pwd\n"))


def test_copilot_unspellable_safe_deny_does_not_refuse(tmp_path):
    """BR-4, AC-14 on Copilot: a deny-tier entry Copilot cannot spell apart from a routine one
    is deny_unsupported. A local destructive one (`rm -rf`, `gh release`) refuses the run at
    the pre-flight, nothing launched; a non-destructive one (`terraform apply`), with branch
    protection present, prints its loud line, logs its deny_unsupported row, renders no deny
    for it, and the run goes on to the approval halt (the must-not-refuse case)."""
    box = eh.adapter_sandbox(tmp_path, "copilot")
    for routine, command in ((["rm", "-rf", "build"], "rm -rf"),
                             (["gh", "release", "list"], "gh release")):
        _routine(box, routine)
        mark = len(box.out.getvalue())
        with pytest.raises(se.Refused, match="local destructive move `%s`" % command):
            box.orch().preflight(box.reqs, harness="copilot", shared=True)
        said = box.out.getvalue()[mark:]
        assert said.count("WARNING: deny_unsupported:") == 1, said
        assert ("WARNING: deny_unsupported: harness copilot has no deny for `%s` (" % command
                in said and "a local destructive move" in said)
    assert not box.argvs()
    _routine(box, ["terraform", "apply", "-help"])
    mark = len(box.out.getvalue())
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    said = box.out.getvalue()[mark:]
    assert ("WARNING: deny_unsupported: harness copilot has no deny for `terraform apply` "
            "(terraform): its token-prefix spelling `terraform apply` would also match routine "
            "`terraform apply -help`\n") in said
    rows = [r["argv"] for r in box.log(run) if r["kind"] == "deny_unsupported"]
    assert [row[:2] for row in rows] == [["terraform", "terraform apply"]]
    [launch] = box.argvs()
    assert "shell(terraform apply:*)" not in launch
    assert "shell(terraform destroy:*)" in launch


#: The saved approval Copilot writes when an operator answers "always" (ADR-18).
APPROVE = {"tool_approvals": [{"kind": "shell", "command": "git push"}]}


def test_copilot_bypass_scan_refuses_saved_approvals_and_the_sandbox(tmp_path):
    """BR-15, BR-16, ADR-18 on the shipped block: the scan refuses a saved approval in
    `$HOME/.copilot/permissions-config.json` whose location is the working copy or the main
    repository (`covers: exact`, as TASK-346's saved-approvals row narrowed it: an approval
    saved for a directory above did not apply headless below it), `sandbox.enabled` set
    either way, inline
    `hooks` and `allowedUrls` in the user settings or in either repository settings file. The
    same files without those keys, an approval for a sibling path, a directory above or one
    below, and the user config `config.json` (trust and preferences, never scanned) pass: the
    must-not-refuse cases."""
    adapter = copilot()
    keys = adapter.block["bypass_config_keys"]
    assert "$HOME/.copilot/config.json" not in keys
    assert set(keys) == {"$HOME/.copilot/settings.json", ".github/copilot/settings.json",
                         ".github/copilot/settings.local.json",
                         "$HOME/.copilot/permissions-config.json"}
    assert keys["$HOME/.copilot/permissions-config.json"] == [
        {"map": "locations", "entry": "tool_approvals", "covers": "exact"}]
    home = tmp_path / "home"
    (home / ".copilot").mkdir(parents=True)
    env = {"HOME": str(home)}
    work = tmp_path / "work"
    (work / "widgets" / ".worktrees" / "REQ-901" / ".github" / "copilot").mkdir(parents=True)
    root = os.path.realpath(str(work / "widgets"))
    wc_path = os.path.join(root, ".worktrees", "REQ-901")
    wc = type(tmp_path)(wc_path)

    def scan():
        return esf.bypass_scan(adapter, [wc_path], env, checked=[root])

    assert scan() == []
    user_config = home / ".copilot" / "config.json"
    user_config.write_text('// Managed by Copilot\n{"trustedFolders": ["%s"], "allowedUrls": '
                           '["https://x.invalid"], "hooks": {}}\n' % root)
    assert scan() == [], "config.json is never scanned"
    settings = [home / ".copilot" / "settings.json",
                wc / ".github" / "copilot" / "settings.json",
                wc / ".github" / "copilot" / "settings.local.json"]
    for path in settings:
        for text, key, value in (
                ('{"sandbox": {"enabled": true}}', "sandbox.enabled", "true"),
                ('{"sandbox": {"enabled": false}}', "sandbox.enabled", "false"),
                ('// inline hooks\n{"hooks": {"preToolUse": []}}', "hooks",
                 '{"preToolUse": []}'),
                ('{"allowedUrls": ["https://x.invalid"]}', "allowedUrls",
                 '["https://x.invalid"]')):
            path.write_text(text)
            assert scan() == [esf.Hit(str(path), key, value, None)], (path, text)
            said = esf.hit_text(adapter.adapter, scan()[0])
            assert str(path) in said and key in said and "(REQ-662 BR-16)" in said
        for clean in ('{"model": "m", "sandbox": {}}', '// none\n{"theme": "dark"}\n'):
            path.write_text(clean)
            assert scan() == [], (path, clean)
        path.unlink()
    saved = home / ".copilot" / "permissions-config.json"
    for place, hit in ((wc_path, True), (root, True), (os.path.realpath(str(work)), False),
                       (root + "-sibling", False), (os.path.join(wc_path, "deeper"), False)):
        saved.write_text("// Saved approvals\n" + json.dumps({"locations": {place: APPROVE}}))
        hits = scan()
        if not hit:
            assert hits == [], place
            continue
        [found] = hits
        assert found.path == str(saved)
        assert found.key == "locations[%s].tool_approvals" % json.dumps(place)
    saved.write_text(json.dumps({"locations": {root: {"tool_approvals": []}}}))
    assert scan() == []


def test_copilot_writes_no_user_level_file(tmp_path):
    """AC-14, BR-4: Copilot declares no user policy file, renders no file in the working copy
    and grants trust with a flag, so a run writes nothing at user level: the operator's
    `~/.copilot` config, settings and saved approvals end byte-identical, and the one new
    file under `~/.copilot` is the session record Copilot itself writes. Every allow-tier rule
    is in the launch argv and in no file the engine wrote."""
    adapter = copilot()
    block = adapter.block
    assert block["user_policy_file"] == "none" and block["trust_grant"] == "flag"
    assert block["allow_render"] == block["deny_render"] == "flags"
    assert adapter.rule_files(BRANCH, result=result()) is None
    assert esf.policy_path(adapter, {"HOME": "/h"}) is None
    plan = esf.working_copy_render(adapter, None, TOOLKIT)
    assert all(text is None for text in plan.values())
    box = eh.adapter_sandbox(tmp_path, "copilot")
    assert box.user_files() == {}
    copilot_home = box.home / ".copilot"
    copilot_home.mkdir()
    operator = {
        "config.json": '// Managed by Copilot\n{"trustedFolders": ["/srv/other"], '
                       '"theme": "dark"}\n',
        "settings.json": '// mine\n{"model": "operator-model"}\n',
        "permissions-config.json": json.dumps(
            {"locations": {"/srv/other": APPROVE}}) + "\n"}
    for name, text in operator.items():
        (copilot_home / name).write_text(text)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    for name, text in operator.items():
        assert (copilot_home / name).read_text() == text, name
    after = sorted(os.path.relpath(os.path.join(d, f), str(copilot_home))
                   for d, _dirs, files in os.walk(str(copilot_home)) for f in files)
    assert [p for p in after if not p.startswith("session-state" + os.sep)] == sorted(operator)
    [launch] = box.argvs()
    flag, stop = launch.index("--allow-tool"), launch.index("--deny-tool")
    rules = launch[flag + 1:stop]
    assert rules[0] == "write" and "shell(git status:*)" in rules
    # The runner's allow names the run's launcher under temp, never the runner (fact 3), and
    # the launcher's folder is gone once the launch ended.
    launcher = run.doc["runnerLauncher"]
    assert rules[1] == "shell(%s:*)" % launcher
    assert not [r for r in rules if adapter.fence_runner().replace(TOOLKIT, box.toolkit) in r]
    assert not os.path.lexists(os.path.dirname(launcher))
    # No allow rule is in a file at user level or in the working copy: only in the argv.
    shell_rules = [rule for rule in rules if rule.startswith("shell(")]
    for top in (str(copilot_home), run.wc):
        for folder, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d != ".git"]
            for name in files:
                with open(os.path.join(folder, name), "rb") as fh:
                    data = fh.read()
                for rule in shell_rules:
                    assert rule.encode("utf-8") not in data, (folder, name, rule)


def test_copilot_strategy_agrees_with_the_gitdir_record_and_the_probe(tmp_path):
    """BR-9, AC-9: `worktree` agrees with the top-level sandbox_can_reach_common_gitdir record,
    `true` because Copilot has no sandbox, and with git-write-worktree `pass` in copilot.json.
    A record that disagrees refuses the adapter at load naming both keys; a result where the
    probe fails reads unverified naming the probe and the record."""
    adapter = copilot()
    assert adapter.strategy == "worktree"
    assert adapter.adapter["sandbox_can_reach_common_gitdir"] == "true"
    assert result()["probes"]["git-write-worktree"]["status"] == "pass"
    assert ev.sandbox_row(adapter.block) is None and ev.worktree_variant(adapter.adapter) is None
    for record in ("false", "unverified"):
        path = variant(tmp_path, [("sandbox_can_reach_common_gitdir: true\n",
                                   "sandbox_can_reach_common_gitdir: %s\n" % record)])
        with pytest.raises(ha.AdapterError) as caught:
            ha.load_adapter(path, toolkit=TOOLKIT)
        assert caught.value.field == "exec.working_copy.strategy"
        assert "sandbox_can_reach_common_gitdir" in str(caught.value)
        assert record in str(caught.value)
    failed = ev.verdict(adapter, reading({"git-write-worktree": "fail"}), COPILOT_VERSION)
    assert {"git-write-worktree", "sandbox_can_reach_common_gitdir"} <= set(failed.subjects)
    details = {p.subject: p.detail for p in failed.problems}
    assert "declares true, and git-write-worktree reads fail" in details[
        "sandbox_can_reach_common_gitdir"]
    assert "strategy worktree needs it to pass" in " ".join(
        p.detail for p in failed.problems if p.subject == "git-write-worktree")


def test_copilot_shell_timeout_supports_delegation():
    """BR-10: the shell-timeout probe passed (`sleep 125` in one shell call, the sentinel
    125 s after the start marker), so the block declares a verified 125 s and `delegate:
    supported`, and the child environment does not disable delegation. A failing probe under
    `supported` reads unverified; under `unsupported` the same failing reading is verified and
    the child gets ADLC_DISABLE_DELEGATE=1."""
    adapter = copilot()
    probe = result()["probes"]["shell-timeout"]
    assert probe["status"] == "pass"
    assert "sleep 125" in " ".join(probe["evidence"]["outcomes"])
    assert "125 s after the start marker" in probe["evidence"]["observation"]
    assert adapter.block["shell_timeout_s"] == {"value": 125, "verified": "true",
                                                "delegate": "supported"}
    assert adapter.block["shell_timeout_s"]["value"] >= 120 and adapter.delegate_supported
    env = adapter.child_env({"HOME": "/h", "PATH": "/b"}, "REQ-901", None, "/g", True)
    assert "ADLC_DISABLE_DELEGATE" not in env
    failing = reading({"shell-timeout": "fail"})
    cached = [dict(row, status="fail") if row["id"] == "shell-timeout" else row
              for row in adapter.block["probes"]]
    claimed = ev.verdict(with_exec(adapter, probes=cached), failing, COPILOT_VERSION)
    assert claimed.subjects == ["shell-timeout"]
    assert "delegate supported needs pass" in claimed.summary()
    short = with_exec(adapter, probes=cached, shell_timeout_s={
        "value": 125, "verified": "true", "delegate": "unsupported"})
    assert ev.verdict(short, failing, COPILOT_VERSION).verified
    assert short.child_env({"HOME": "/h"}, "REQ-901", None, "/g", True)[
        "ADLC_DISABLE_DELEGATE"] == "1"


def test_copilot_child_env_is_closed_and_pinned():
    """ADR-12, BR-22: the child gets the passthrough list, the declared env_set values (the
    version pin, the resume directory pin and the login-shell environment off) and the
    engine's own variables; no forbidden_env variable reaches it from the operator's
    environment, and none is in the passthrough list."""
    adapter = copilot()
    block = adapter.block
    assert block["env_set"] == {"COPILOT_AUTO_UPDATE": "false",
                                "COPILOT_DISABLE_RESUME_AUTO_CD": "1",
                                "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1"}
    forbidden = block["forbidden_env"]
    assert {"COPILOT_ALLOW_ALL", "COPILOT_HOME"} <= set(forbidden)
    assert not set(forbidden) & set(block["env_passthrough"])
    environ = dict({name: "x" for name in forbidden}, HOME="/h", PATH="/b", OTHER="y",
                   COPILOT_AUTO_UPDATE="true")
    env = adapter.child_env(environ, "REQ-901", "scoped", "/g", False)
    assert env == {"HOME": "/h", "PATH": "/b", "COPILOT_AUTO_UPDATE": "false",
                   "COPILOT_DISABLE_RESUME_AUTO_CD": "1",
                   "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1", "ADLC_EXEC_RUN": "REQ-901",
                   "GH_CONFIG_DIR": "/g", "GH_TOKEN": "scoped"}
    assert adapter.adapter["version_lookup"] == {
        "argv": ["--no-auto-update", "--version"], "env": {"COPILOT_AUTO_UPDATE": "false"}}


def test_copilot_census_golden_is_fresh_and_has_no_direct_route():
    """BR-3, AC-24, ADR-8: Copilot is exec-capable, its block loads with fence_runner, and its
    committed census is a fresh one with no `direct` route and none unrouted: with no
    measurement of Copilot's statement matching, every fence goes through the runner. The
    Step 0 branch push is the one push the runner makes."""
    adapter = copilot()
    assert adapter.block["fence_runner"] == "tools/adlc/fence-run"
    assert "allow_extra" not in adapter.block and "allow_extra_exact" not in adapter.block
    assert "copilot" in [a.name for a in fc.exec_adapters(TOOLKIT)]
    records = fc.census(TOOLKIT, adapter)
    with open(os.path.join(TOOLKIT, fc.golden_path("copilot")), encoding="utf-8") as fh:
        assert fh.read() == fc.dumps(fc.golden_doc(records)), "run fence_census.py --write"
    assert [r["id"] for r in records if r["route"] == "direct"] == []
    assert fc.unrouted(records) == []
    [push] = [r for r in records if r.get("push")]
    assert push["route"] == "runner" and push["push"] == fc.BRANCH_PUSH
    assert push["id"].startswith("proceed/phase-0-setup.md#")


def test_copilot_forbidden_flags_cover_the_installed_bypasses():
    """BR-16, ADR-13: forbidden_flags holds the engine's six and every bypass the installed
    help lists, and leaves out `-p` (the prompt flag, refused off the template by the closed
    world), `--resume` (the resume template holds it) and `--sandbox` (Codex's launch holds
    it). Each is refused as an operator flag and wherever it lands in the argv, in its
    `--flag=value` spelling too."""
    adapter = copilot()
    forbidden = adapter.block["forbidden_flags"]
    assert set(ea.ENGINE_FORBIDDEN_FLAGS) <= set(forbidden)
    missing = [flag for flag in INSTALLED_BYPASSES if flag not in forbidden]
    assert missing == []
    for kept in ("-p", "--resume", "--sandbox", "-C"):
        assert kept not in forbidden, kept
    tokens = set(adapter.template("launch")) | set(adapter.template("resume")) | set(
        adapter.block["config_isolation"]) | set(adapter.block["operator_flags"])
    assert not tokens & set(forbidden)
    allow, deny = adapter.tiers(BRANCH, result=result())
    for flag in INSTALLED_BYPASSES:
        with pytest.raises(ea.ExecRefused):
            adapter.launch_argv("/bin/copilot", allow, deny, extra=[flag], settings=SETTINGS,
                                values=VALUES)
        argv = ["/bin/copilot"] + PINNED + [flag + "=x" if flag.startswith("--") else flag]
        assert ea.forbidden_in(argv, adapter.forbidden) is not None, flag


# ---- the fence runner's launcher under temp (copilot-exec-manual.md fact 3) ------------------
#: A small file of the exec set whose runner lines `fence-run show` prints.
SHOW_FILE = "proceed/phases-telemetry.md"


def _launcher_box(tmp_path, harness="copilot", declared=True):
    """An adapter sandbox whose environment names a temp directory of its own, ``systemp``,
    outside the toolkit copy and the repository, as the operator's TMPDIR is; with
    ``declared`` False, the copy's copilot.yml without its ``fence_runner_launcher: temp``, the
    block as it stood before fact 3's change. Returns the box and the temp directory's real
    path."""
    box = eh.adapter_sandbox(tmp_path, harness)
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    box.environ["TMPDIR"] = str(systemp)
    if not declared:
        path = os.path.join(box.toolkit, "harness", "copilot.yml")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        assert text.count("\n  fence_runner_launcher: temp\n") == 1
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace("\n  fence_runner_launcher: temp\n", "\n"))
    return box, os.path.realpath(str(systemp))


def _calls(path):
    """``[(command, success, content)]`` of each tool call in a Copilot stream."""
    events = _records(open(path, encoding="utf-8").read())
    started = {e["data"]["toolCallId"]: e["data"]["arguments"]["command"] for e in events
               if e["type"] == "tool.execution_start"}
    return [(started[e["data"]["toolCallId"]], e["data"]["success"],
             e["data"]["result"]["content"]) for e in events
            if e["type"] == "tool.execution_complete"]


def test_copilot_reaches_the_runner_through_the_launcher_the_engine_writes(tmp_path):
    """Fact 3, row push-through-runner offline: a Copilot run's record names one launcher,
    chosen when the run is prepared, in a fresh folder directly under the temp directory the
    child's TMPDIR names. The allow and every runner line of the prompt name it and never the
    runner. It is written before the harness starts, so the session's `ls -l` finds a file of
    mode 0700 and `<launcher> show` runs the runner, whose runner lines then name the launcher
    too; it is gone when the launch ends, with the launch record, each logged. A resume from a
    later engine invocation, the close-out, finds it written again at the same path."""
    box, systemp = _launcher_box(tmp_path)
    commands = ["ls -l {runner}", "{runner} show " + SHOW_FILE]
    box.req(commands=commands, closeout={"commands": commands})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    launcher = run.doc["runnerLauncher"]
    real = box.adapter().fence_runner()
    assert ea.check_launcher(launcher) == launcher
    assert os.path.dirname(os.path.dirname(launcher)) == systemp
    prompt = open(run.file("prompt.txt"), encoding="utf-8").read()
    assert launcher + " run '" in prompt and real not in prompt
    [launch] = box.argvs()
    rules = launch[launch.index("--allow-tool") + 1:launch.index("--deny-tool")]
    assert rules[1] == "shell(%s:*)" % launcher and not [r for r in rules if real in r]
    calls = _calls(run.file("stdout.json"))
    assert [(c, ok) for c, ok, _out in calls] == [
        ("ls -l " + launcher, True), (launcher + " show " + SHOW_FILE, True)]
    assert calls[0][2].startswith("-rwx------")
    assert launcher + " run 'proceed/phases-telemetry.md#" in calls[1][2]
    assert real not in calls[1][2]
    assert not os.path.lexists(os.path.dirname(launcher))
    kinds = [r["kind"] for r in box.log(run)]
    written, removed = kinds.index("runner_launcher_written"), kinds.index(
        "runner_launcher_removed")
    assert kinds.index("launch_record_written") < written < removed
    # The close-out, resumed by a later invocation, calls the runner by the same launcher.
    later = box.orch()
    later.resume()
    assert box.approve(later) == "approved"
    run = later.runs["REQ-901"]
    assert run.doc["runnerLauncher"] == launcher
    close = open(run.file("close-out-prompt.txt"), encoding="utf-8").read()
    assert "`%s run <id>`" % launcher in close and real not in close
    resumed = box.argvs()[-1]
    assert "--resume" in resumed
    rules = resumed[resumed.index("--allow-tool") + 1:resumed.index("--deny-tool")]
    assert rules[1] == "shell(%s:*)" % launcher
    calls = _calls(run.file("close-out.json"))
    assert [(c, ok) for c, ok, _out in calls] == [
        ("ls -l " + launcher, True), (launcher + " show " + SHOW_FILE, True)]
    assert not os.path.lexists(os.path.dirname(launcher))
    assert [r["kind"] for r in box.log(run)].count("runner_launcher_written") == 2


def test_the_runner_under_the_toolkit_is_refused_where_the_launcher_runs(tmp_path):
    """Fact 3, old against new on the exec fake: with copilot.yml as it stood, no launcher,
    the prompt names the runner under the toolkit, outside the working directory and the temp
    directory, and the fake, as 1.0.119 did, refuses the call for want of an approval: the
    run reads `denied`, never `awaiting_approval`. The shipped block runs the same command
    through its launcher (the test above)."""
    box, _systemp = _launcher_box(tmp_path, declared=False)
    box.req(commands=["{runner} show " + SHOW_FILE])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    real = box.adapter().fence_runner()
    assert box.adapter().fence_runner_launcher == "none" and "runnerLauncher" not in run.doc
    assert real + " run '" in open(run.file("prompt.txt"), encoding="utf-8").read()
    [(command, ok, said)] = _calls(run.file("stdout.json"))
    assert command == real + " show " + SHOW_FILE and not ok
    assert dict(hp.COPILOT_REFUSALS)["denied-no-approval"] in said
    assert run.status != "awaiting_approval"
    assert run.exec["exitClass"] == "denied", run.exec


@pytest.mark.parametrize("harness", ["claude", "codex", "antigravity"])
def test_adapters_without_a_launcher_name_the_runner_itself(tmp_path, harness):
    """Fact 3 changes nothing for an adapter declaring no launcher (Claude, Codex, and
    Antigravity, whose session calls the runner at ToolkitRoot, ADR-27): its run's record names
    none, and its prompt's runner lines and its allow name the runner under the toolkit."""
    box = eh.adapter_sandbox(tmp_path, harness)
    assert box.adapter().fence_runner_launcher == "none"
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert "runnerLauncher" not in run.doc
    real = box.adapter().fence_runner()
    assert real + " run '" in open(run.file("prompt.txt"), encoding="utf-8").read()
    assert "adlc-fence-" not in open(run.file("prompt.txt"), encoding="utf-8").read()
    kinds = [r["kind"] for r in box.log(run)]
    assert "runner_launcher_written" not in kinds


def test_prompt_runner_lines_name_the_runner_they_are_given():
    """Fact 3: the pipeline and close-out prompts name `runner`, the run's launcher, in every
    runner line and note, and the runner under the toolkit without one, for each adapter."""
    launcher = "/private/tmp/adlc-fence-%s/fence-run" % ("a" * 32)
    real = os.path.join(os.path.realpath(TOOLKIT), "tools", "adlc", "fence-run")
    for adapter in (copilot(), ea.load("claude", TOOLKIT), ea.load("codex", TOOLKIT),
                    ea.load("antigravity", TOOLKIT)):
        for runner, named in ((launcher, launcher), (None, real)):
            prompt = ep.pipeline_prompt(TOOLKIT, TOOLKIT, "REQ-901", BRANCH, "/abs/repo", WT,
                                        adapter=adapter, runner=runner).decode("utf-8")
            close = ep.closeout_prompt(TOOLKIT, "REQ-901", "chore/REQ-901-close-out",
                                       "/abs/repo/co", "EVIDENCE", "", adapter=adapter,
                                       runner=runner).decode("utf-8")
            calls = se.RUNNER_CALL.findall(prompt)
            assert calls, adapter.name
            other = real if named == launcher else launcher
            for text in (prompt, close):
                assert named + " run " in text and other not in text, (adapter.name, runner)
            assert "`%s run <id>`" % named in close
            assert prompt.count(named + " run '") == len(calls), (adapter.name, runner)


# ---- the recorded real run (TASK-346, ADR-19) ------------------------------------------------
#: The live script, and the record of its runs.
LIVE_SCRIPT = os.path.join(TOOLKIT, "tools", "adlc", "tests", "e2e", "copilot-exec-live.py")
MANUAL = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes", "copilot-exec-manual.md")
OUTPUT = os.path.join(HERE, "fixtures", "exec-output")
#: Run 3's captures (GitHub Copilot CLI 1.0.119, 2026-12-08): the launch, its resume in the same
#: working copy, and its resume from another, as the close-out runs it; scrubbed (REQ-664 BR-9).
REAL_LAUNCH = "copilot-exec-launch.1.0.119.stdout.jsonl"
REAL_RESUME = "copilot-exec-resume.1.0.119.stdout.jsonl"
REAL_CLOSE = "copilot-exec-resume-close.1.0.119.stdout.jsonl"
REAL_SESSION = "cbf8c0b2-cd37-40d5-ac5d-58621ad8a3ef"
#: The word the launch told the session to keep, and each resume asked for.
WORD = "PLUM-7421"
#: What the live script calls by these names; a rename that leaves it stale fails here.
LIVE_CALLS = {
    "adapter": ("tiers", "launch_argv", "settings_document", "child_env", "rule_files",
                "parse_result", "exit_class", "session_record", "template", "fence_runner"),
    "ea": ("new_launcher", "write_launcher", "remove_launcher"),
    "esf": ("render", "working_copy_render", "verify", "bypass_scan"),
    "et": ("user_config_path", "trust_watch"),
    "ev": ("installed_version", "read_result"),
    "fr": ("runner_call", "git_env"),
    "fc": ("census", "fences", "view", "BRANCH_PUSH"),
    "lr": ("record_path", "home_for", "working_copy_entry", "write", "VERSION"),
    "sr": ("check", "MATCH"),
    "se": ("Orchestrator", "run_tag", "RUN_TAG_ENV", "trust_snapshot"),
    "orch": ("_trust_baseline", "_trust_file_check"),
}
#: The rows TASK-346 requires, and `runner-show`, which run 5 added. Each reads pass:
#: `push-through-runner` read FAIL until the engine reached the runner through a launcher under
#: the temp directory (the manual's fact 3), and run 5 recorded its pass.
REQUIRED_ROWS = ("launch-no-p", "edit-lands", "resume-continues", "resume-keeps-rules",
                 "resume-trust", "resume-other-copy", "trust-writes-nothing", "session-version",
                 "saved-approvals", "denial-continues", "surfaces-absent", "push-through-runner",
                 "no-builtin-mcp", "runner-show")
OPEN_ROWS = {}


def _capture(name):
    with open(os.path.join(OUTPUT, name), encoding="utf-8") as fh:
        return fh.read()


def _manual():
    with open(MANUAL, encoding="utf-8") as fh:
        return fh.read()


def _manual_rows():
    """``{row: result}`` from the manual's row table: each line `| `<row>` | <result> | ...`."""
    out = {}
    for line in _manual().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.match(r"^`[a-z][a-z0-9<>-]*`$", cells[0]) and \
                cells[1] in ("pass", "FAIL", "measured"):
            out[cells[0].strip("`")] = cells[1]
    return out


def _records(text):
    return [json.loads(line) for line in text.splitlines()]


def _with_last_message(text, content):
    """``text`` with its last ``assistant.message`` holding ``content``."""
    lines = text.splitlines()
    last = max(i for i, line in enumerate(lines)
               if json.loads(line).get("type") == "assistant.message")
    doc = json.loads(lines[last])
    doc["data"]["content"] = content
    lines[last] = json.dumps(doc)
    return "".join(line + "\n" for line in lines)


def test_the_real_copilot_captures_parse_with_the_shipped_block():
    """BR-6, AC-6 (TASK-346): the shipped block reads the real launch: its session id from
    `result.sessionId`, the id `session.start` names too; its final message from the last
    `assistant.message`; and, since the launch ran commands the tiers refuse, its denials from
    every refusal record, each joined to the command it refused, which with
    `denial_continues` reads `denied` whatever the session claims. A copy cut short (no
    `result`, or its last line cut), a copy whose final message is empty, and stdout that is
    not JSON each read `error`, never `ok`. No string in any capture matches the redaction
    chain or holds an absolute home path or a credential prefix (REQ-664 BR-9)."""
    adapter = copilot()
    text = _capture(REAL_LAUNCH)
    out = adapter.parse_result(text)
    assert out["error"] is None and out["session_id"] == REAL_SESSION
    events = _records(text)
    assert events[0]["type"] == "session.start"
    assert events[0]["data"]["sessionId"] == REAL_SESSION
    assert events[0]["data"]["copilotVersion"] == "1.0.119"
    assert WORD in out["text"]
    refused = {d["command"] for d in out["denials"]}
    assert all(refused) and {"rm -r probe-dir", "adlc sprint-exec run --help",
                             "chmod 600 probe-dir/allowed-touch"} <= refused
    assert not any(c.startswith(("mkdir", "touch", "sed", "git commit")) for c in refused)
    for claim in (None, ea.terminal_claim(out["text"]), "awaiting_approval"):
        assert adapter.exit_class(0, out, claim) == "denied"
    lines = text.splitlines(True)
    assert json.loads(lines[-1])["type"] == "result"
    with open(os.path.join(OUTPUT, "not-json.synthetic.stdout.txt"), encoding="utf-8") as fh:
        not_json = fh.read()
    for name, broken, words in (
            ("no result", "".join(lines[:-1]), "result"),
            ("cut", "".join(lines[:-1]) + lines[-1].rstrip("\n")[:40], "cut"),
            ("empty message", _with_last_message(text, ""), "final message is empty"),
            ("not JSON", not_json, "JSON")):
        read = adapter.parse_result(broken)
        assert read["error"] and words in read["error"], (name, read["error"])
        for claim in (None, ea.terminal_claim(read["text"]), "awaiting_approval"):
            assert adapter.exit_class(0, read, claim) == "error", name
    for name in (REAL_LAUNCH, REAL_RESUME, REAL_CLOSE, "copilot-exec-refused.1.0.119.stdout.jsonl",
                 "copilot-exec-refused.1.0.119.stderr.txt"):
        held = _capture(name)
        assert not hp.REDACT_RE.search(held), name
        assert not re.search(r"/(?:Users|home)/", held), name
        assert not re.search(r"\bgh[opsur]_[A-Za-z0-9]{20,}|github_pat_", held), name


def test_the_resume_capture_continues_the_launch_session():
    """BR-7 (TASK-346): the real resume, `--resume <id>` from the launch's working copy, parses
    whole and continues the launch's session. It opens with `session.resume`, which names no
    session, and prints no `session.start`, so the block reads the id from `result.sessionId`:
    the launch's. Its reply is the word the first turn was told to keep, and its own `rm -r`,
    under the deny tier at resume, reads `denied`. The resume from another working copy, as
    the close-out runs it, continues the same session with the word and no refusal."""
    adapter = copilot()
    assert adapter.block["output"]["session_id"] == {"event": "result", "key": "sessionId"}
    launch = adapter.parse_result(_capture(REAL_LAUNCH))
    for name in (REAL_RESUME, REAL_CLOSE):
        text = _capture(name)
        events = _records(text)
        assert events[0]["type"] == "session.resume" and "sessionId" not in events[0]["data"]
        assert "session.start" not in [e["type"] for e in events]
        resume = adapter.parse_result(text)
        assert resume["error"] is None, (name, resume["error"])
        assert resume["session_id"] == launch["session_id"] == REAL_SESSION, name
        assert resume["text"].strip() == WORD, name
    resume = adapter.parse_result(_capture(REAL_RESUME))
    assert "rm -r probe-dir" in {d["command"] for d in resume["denials"]}
    assert adapter.exit_class(0, resume, None) == "denied"
    close = adapter.parse_result(_capture(REAL_CLOSE))
    assert close["denials"] == [] and adapter.exit_class(0, close, None) == "ok"


def _manual_head(argv, session=None):
    """``argv`` as the manual prints it: up to the one `--allow-tool`, then the rule tiers."""
    head = " ".join(argv[:argv.index("--allow-tool") + 1])
    if session:
        head = head.replace(session, "<session id>")
    return "`%s <rule>… --deny-tool <rule>…`" % head


def test_the_manual_records_trust_and_allows_at_the_shipped_launch():
    """BR-11 (TASK-346, ADR-19): the manual records the launch and the resume as the engine
    builds them from the shipped block (the template, the isolation flags, then one
    `--allow-tool` and one `--deny-tool` before their rules), and the rows that make a
    trusted, headless launch's allows real read `pass`: `launch-no-p` (no `-p`, a command only
    a rendered allow admits ran under the launch's `--trust-folder`), `resume-trust` (the same
    at a resume, which Copilot refuses to take `--trust-folder` with, and a denied command
    refused), and the single-flag form for both tiers, a late rule included."""
    adapter = copilot()
    text = _manual()
    allow, deny = adapter.tiers(BRANCH, result=result())
    argv = adapter.launch_argv("copilot", allow, deny, settings=SETTINGS, values=VALUES)
    assert argv.count("--allow-tool") == argv.count("--deny-tool") == 1
    assert "--trust-folder" in argv
    assert _manual_head(argv) in text
    resumed = adapter.launch_argv("copilot", allow, deny, resume=REAL_SESSION,
                                  settings=SETTINGS, values=VALUES)
    assert "--trust-folder" not in resumed
    assert _manual_head(resumed, REAL_SESSION) in text
    rows = _manual_rows()
    for name in ("launch-no-p", "resume-trust", "allow-single-flag", "deny-single-flag",
                 "launch-parses", "resume-keeps-rules"):
        assert rows.get(name) == "pass", name
    assert "cannot be used with '--resume [<value>]'" in text


def test_the_manual_records_trust_writes_nothing():
    """AC-5 as amended (TASK-346, ADR-15): with `--trust-folder` in the launch, and the two
    resumes without it, the harness added nothing under `trustedFolders` in
    `$HOME/.copilot/config.json`, read by the engine's own snapshot, and the engine's own check
    after each launch logged no `trust_file_changed`. The row reads `pass` and says both, and
    the block watches that key in that file."""
    assert _manual_rows().get("trust-writes-nothing") == "pass"
    line = next(line for line in _manual().splitlines()
                if line.startswith("| `trust-writes-nothing`"))
    assert "trustedFolders" in line and "trust_file_changed" in line
    watch = copilot().block["trust_watch"]
    assert (watch["path"], watch["key"]) == ("$HOME/.copilot/config.json", "trustedFolders")


def test_the_copilot_live_script_calls_what_the_engine_has():
    """BR-15 (TASK-346): the live script is never run by pytest (its name is no test module's),
    so nothing else runs its calls into the engine. Read with `ast`: every attribute it takes
    from an engine module it imports, from the loaded Copilot adapter and from the engine's
    `Orchestrator` must exist, and it calls each the engine builds a launch with, so a renamed
    function cannot leave it stale. It spells no template token and no forbidden flag itself
    (the argv is `launch_argv`'s), every row name it prints is in the manual's table, and the
    rows TASK-346 requires read pass there, but the one left open for a design change."""
    assert not os.path.basename(LIVE_SCRIPT).startswith("test_")
    with open(LIVE_SCRIPT, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), LIVE_SCRIPT)
    modules = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if os.path.isfile(os.path.join(TOOLKIT, "tools", "adlc", alias.name + ".py")):
                    modules[alias.asname or alias.name] = importlib.import_module(alias.name)
    assert {"hp", "adlc_home"} | (set(LIVE_CALLS) - {"adapter", "orch"}) <= set(modules)
    owners = dict(modules, adapter=copilot(), orch=se.Orchestrator)
    used = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id in owners:
            used.setdefault(node.value.id, set()).add(node.attr)
    missing = sorted("%s.%s" % (owner, attr) for owner, attrs in used.items()
                     for attr in attrs if not hasattr(owners[owner], attr))
    assert missing == []
    for owner, attrs in LIVE_CALLS.items():
        assert set(attrs) <= used.get(owner, set()), (owner, set(attrs) - used.get(owner, set()))
    adapter = copilot()
    spelled = set(adapter.template("launch")) | set(adapter.template("resume")) | set(
        adapter.block["config_isolation"]) | {adapter.block["allow_flag"],
                                              adapter.block["deny_flag"], "-p", "--prompt",
                                              adapter.adapter["trust"]["detail"]}
    spelled |= set(adapter.block["forbidden_flags"])
    spelled.discard("{session_id}")
    doc = ast.get_docstring(tree)
    constants = {node.value for node in ast.walk(tree)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)
                 and node.value != doc}
    assert not constants & spelled, constants & spelled
    printed = {node.args[0].value for node in ast.walk(tree)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == "row" and node.args and isinstance(node.args[0], ast.Constant)}
    rows = _manual_rows()
    # `evaluation-error` prints only when a row's own reading raises; the manual names it.
    assert printed and sorted(printed - set(rows) - {"evaluation-error"}) == []
    assert "`evaluation-error`" in _manual()
    for name in REQUIRED_ROWS:
        assert name in printed, name
        assert rows.get(name) == OPEN_ROWS.get(name, "pass"), name


# ---- Phase 5: the engine's routing on Copilot's block --------------------------------------
#: A command Copilot's deny tier refuses (`shell(rm:*)`), as the fake records the refusal.
DENIED = "rm -rf build"
#: A key the close-out's session writes into its copy of the state, which only a carry brings
#: back to the primary path's.
MARKER = {"carriedMarker": "written by the close-out's session"}


def _gone(run):
    """Whether the run's launcher folder is gone."""
    return not os.path.lexists(os.path.dirname(run.doc["runnerLauncher"]))


def _kinds(box, run):
    return [r["kind"] for r in box.log(run)]


@pytest.mark.parametrize("shape", [{"stream": "cut"}, {"no_last_message": True}],
                         ids=["cut-short", "no-final-message"])
def test_a_denial_never_halts_a_launch_whose_stream_reads_error(tmp_path, shape):
    """ADR-16, BR-6, BR-8 (Phase 5 F1): Copilot carries on after a denial. A launch whose
    stream holds one and ends with no final message reads `exitClass: error` as BR-6 says, and
    is blocked on the denial all the same, though its session wrote `awaiting_approval`, its
    blocker naming the denied command. A stream cut short loses Copilot's last record,
    `result`, and the session id with it, so REQ-738 cannot confirm the version and the run
    ends failed. Either way it is never halted at the gate: no approve token minted, no
    ledger, nothing merged. Its launcher's folder is gone (F5). (A stream cut short with its
    session id intact is blocked on its denial: test_exec_launch's
    `test_a_denial_outranks_the_claim_when_the_harness_carries_on`.)"""
    box, _systemp = _launcher_box(tmp_path)
    box.req(refused=[DENIED], **shape)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["exitClass"] == "error", run.exec
    assert any("did not parse" in note for note in run.doc["notes"]), run.doc["notes"]
    assert box.tokens("REQ-901") == (None, None) and "REQ-901" not in orch.tokens
    assert not run.ledger().exists() and not box.calls("pr_merge")
    state = run.read_primary_state()
    if shape.get("stream") == "cut":
        assert run.exec["sessionId"] is None
        assert run.status == "failed" and state["status"] == "failed", run.status
        assert run.exec["sessionVersion"]["result"] != "match"
    else:
        assert run.status == "blocked" and state["status"] == "blocked", run.status
        blockers = json.dumps(state["blockers"])
        assert "the harness was denied" in blockers, blockers
        assert "denied commands: %s" % DENIED in blockers, blockers
    assert [e["kind"] for e in run.doc["lineEvents"]] == ["refused"]
    assert _gone(run)


@pytest.mark.parametrize("shape", [{}, {"stream": "cut"}, {"no_last_message": True}],
                         ids=["whole", "cut-short", "no-final-message"])
def test_a_denial_in_the_close_out_carries_nothing_back(tmp_path, shape):
    """ADR-16, ADR-7 (Phase 5 F1): a close-out whose resumed session was denied a command
    fails, its stream whole, cut short or with no final message, whatever its exit class:
    nothing the session wrote into its copy of the state is carried back, no chore PR is
    opened, and the REQ's merge stands. Its launcher's folder is gone (F5). The must-not-fire
    case, the same close-out with no denial carrying its key back, is the test below."""
    box, _systemp = _launcher_box(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    box.req(closeout=dict(refused=[DENIED], state_extra=MARKER, **shape))
    assert box.approve(orch) == "approved"
    assert run.status == "merged"
    state = run.read_primary_state()
    closing = state["closeOut"]
    assert closing["status"] == "failed", closing
    assert "the harness was denied" in closing["reason"] and DENIED in closing["reason"]
    assert "carriedMarker" not in state, state
    assert "close_out_state_carried" not in _kinds(box, run)
    assert "chore_pushed" not in _kinds(box, run)
    assert _gone(run)


def test_a_close_out_with_no_denial_carries_its_state_back(tmp_path):
    """The must-not-fire case of the test above: the same close-out, refused nothing, carries
    the key its session wrote back and closes out."""
    box, _systemp = _launcher_box(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    box.req(closeout={"state_extra": MARKER})
    assert box.approve(orch) == "approved"
    state = run.read_primary_state()
    assert state["closeOut"]["status"] == "ok", state["closeOut"]
    assert state["carriedMarker"] == MARKER["carriedMarker"]
    assert "close_out_state_carried" in _kinds(box, run)


def test_a_sandboxed_tool_record_fails_the_close_out_and_carries_nothing_back(tmp_path):
    """ADR-14, BR-15 (Phase 5 F4): the resumed session's stream records a tool call that ran
    in Copilot's sandbox (`toolTelemetry.properties.sandboxApplied: "true"`) on a block
    declaring `fence_runner_env: admitted`: a Rule B violation, recorded, so the close-out
    fails and nothing it wrote is carried back; the REQ's merge stands."""
    box, _systemp = _launcher_box(tmp_path)
    assert box.adapter().fence_runner_env == "admitted"
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    box.req(closeout={"commands": ["printf ok"], "sandbox_applied": True,
                      "state_extra": MARKER})
    assert box.approve(orch) == "approved"
    assert run.status == "merged"
    state = run.read_primary_state()
    closing = state["closeOut"]
    assert closing["status"] == "failed", closing
    assert se.PROTOCOL in closing["reason"] and "sandboxApplied" in closing["reason"]
    assert "fence_runner_env: admitted" in closing["reason"]
    assert "carriedMarker" not in state
    assert "close_out_state_carried" not in _kinds(box, run)
    assert any("ran 1 tool call in its sandbox" in v for v in se.violations_of(run))
    assert _gone(run)


def test_the_launcher_folder_goes_at_every_end_of_a_launch(tmp_path, monkeypatch):
    """Fact 3, Phase 5 F5: the launcher's folder is gone after a denied launch, a failed one
    (exit 1, `exitClass: error`) and one refused before its harness started (the binary gone
    once the launcher was written), each read through the engine; and after an aborted one,
    present while the harness ran."""
    (tmp_path / "denied").mkdir()
    box, _systemp = _launcher_box(tmp_path / "denied")
    box.req(refused=[DENIED])
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "blocked" and run.exec["exitClass"] == "denied"
    assert _gone(run)

    (tmp_path / "failed").mkdir()
    box, _systemp = _launcher_box(tmp_path / "failed")
    box.req(exit_early=1, text="")
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "failed" and run.exec["exitClass"] == "error", run.exec
    assert _gone(run)

    (tmp_path / "refused").mkdir()
    box, _systemp = _launcher_box(tmp_path / "refused")
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness=box.harness, shared=True)
    with monkeypatch.context() as patch:
        # The version lookups still run (`--no-auto-update --version`), so the gate admits it.
        eh.popen_fails(patch, batch.binary, lambda argv, env: "--version" not in argv)
        orch.launch_batch(box.reqs, batch)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not orch.children and not box.argvs()
    assert "runner_launcher_written" in _kinds(box, run)
    assert _gone(run)

    (tmp_path / "aborted").mkdir()
    box, _systemp = _launcher_box(tmp_path / "aborted")
    go = tmp_path / "aborted" / "go"
    box.req(wait_for=str(go))
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    try:
        eh.until(lambda: se.pid_alive(run.exec.get("pid")), what="the harness to start")
        assert os.path.isfile(run.doc["runnerLauncher"])
        orch.abort("REQ-901", by="operator")
    finally:
        go.write_text("")
    assert run.status == "failed" and run.exec["abortedFrom"] == "running"
    assert _gone(run)


def test_a_launcher_folder_the_session_opened_is_left_with_one_note(tmp_path):
    """Phase 5 F5: a session that makes the launcher's folder another mode leaves a folder the
    engine does not remove (``exec_adapter.remove_launcher`` touches only a private one): the
    run says so in one note, however many ends of the launch meet it, and the next write of
    the launcher refuses that folder."""
    box, _systemp = _launcher_box(tmp_path)
    box.req(commands=['chmod 755 "$(dirname {runner})"'])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    folder = os.path.dirname(run.doc["runnerLauncher"])
    try:
        assert os.path.isdir(folder) and stat.S_IMODE(os.lstat(folder).st_mode) == 0o755
        note = "the fence runner's launcher could not be removed: %s" % run.doc["runnerLauncher"]
        assert run.doc["notes"].count(note) == 1, run.doc["notes"]
        assert "runner_launcher_removed" not in _kinds(box, run)
        with pytest.raises(se.Refused, match="mode 0700"):
            orch._write_launcher(run, orch._child_env(run))
    finally:
        shutil.rmtree(folder, ignore_errors=True)



def test_a_resume_under_another_temp_directory_is_refused_unlaunched(tmp_path):
    """Fact 3, Phase 5 F6: the run's launcher path was chosen under the temp directory its
    launch's child had. A close-out from an invocation whose TMPDIR names another directory
    cannot write it where the harness would run it (`exec_adapter.write_launcher` refuses),
    and the engine turns that into a refused close-out: its harness is never resumed, nothing
    is written under either directory, and the REQ's merge stands."""
    box, systemp = _launcher_box(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    launcher = run.doc["runnerLauncher"]
    moved = tmp_path / "moved"
    moved.mkdir()
    later = box.orch(TMPDIR=str(moved))
    later.resume()
    assert box.approve(later) == "approved"
    run = later.runs["REQ-901"]
    assert run.status == "merged"
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed", closing
    assert "the fence runner's launcher could not be written" in closing["reason"]
    assert "not directly under the harness's temp directory" in closing["reason"]
    assert len(box.argvs()) == 1 and "--resume" not in box.argvs()[0]
    assert not os.path.lexists(os.path.dirname(launcher))
    assert os.listdir(str(moved)) == [] and not [
        name for name in os.listdir(systemp) if name.startswith(ea.LAUNCHER_DIR_PREFIX)]


# ---- Phase 5: a classic token where the child's token is the harness's login (ADR-21) -------
#: What `exec.child_token_login` declares for Copilot (ADR-21): the token GH_TOKEN carries is
#: its login, and it rejects a classic personal access token at authentication.
TOKEN_LOGIN = {"refused_prefixes": ["ghp_"], "refused": "a classic personal access token",
               "accepted": "a fine-grained personal access token with the Copilot Requests "
                           "permission, or an OAuth token"}
CLASSIC = "ghp_" + "Z" * 36


def _token_login_box(tmp_path, monkeypatch, token):
    """A Copilot launcher sandbox whose block declares `child_token_login` (the shipped one, or
    :data:`TOKEN_LOGIN` where it does not yet), with ``token`` in the child-token variable."""
    box, _systemp = _launcher_box(tmp_path)
    base = box.adapter()
    adapter = base if "child_token_login" in base.block else ea.ExecAdapter(
        dict(base.adapter, exec=dict(base.block, child_token_login=TOKEN_LOGIN)), box.toolkit)
    monkeypatch.setattr(ea, "load", lambda name, toolkit=None, adapter_path=None: adapter)
    box.environ["CHILD_GH"] = token
    return box


def test_a_classic_token_is_refused_where_it_becomes_the_harness_login(tmp_path, monkeypatch):
    """ADR-21 (Phase 5, operator decision): on a block whose child token is the harness's own
    login, the pre-flight refuses a classic `ghp_` token in the child-token variable without
    `--shared-credentials`, saying what Copilot takes instead, and launches nothing. The token
    is never printed. With `--shared-credentials` the same variable is not the child's token,
    and the pre-flight goes on (the must-not-fire case)."""
    box = _token_login_box(tmp_path, monkeypatch, CLASSIC)
    with pytest.raises(se.Refused) as caught:
        box.start(shared=False)
    said = str(caught.value)
    assert "CHILD_GH" in said and "classic personal access token" in said
    assert "fine-grained personal access token with the Copilot Requests permission" in said
    assert "OAuth token" in said and "--shared-credentials" in said
    assert CLASSIC not in said and CLASSIC not in box.out.getvalue()
    assert not box.argvs()
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)


def test_a_fine_grained_token_launches_where_it_becomes_the_harness_login(tmp_path,
                                                                           monkeypatch):
    """ADR-21, the benign path: a fine-grained `github_pat_` token in the child-token variable
    passes the pre-flight and the run reaches the gate on it, the child's GH_TOKEN; an OAuth
    `gho_` token and an adapter that declares nothing are not refused either."""
    token = "github_pat_" + "Z" * 40
    box = _token_login_box(tmp_path, monkeypatch, token)
    orch = box.go(shared=False)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    adapter = box.adapter()
    assert se.login_token_refusal(adapter, "gho_" + "Z" * 36, "CHILD_GH") is None
    assert se.login_token_refusal(adapter, CLASSIC, "CHILD_GH")
    claude = ea.ExecAdapter(ha.resolve_adapter("claude", None, TOOLKIT), TOOLKIT)
    assert "child_token_login" not in claude.block
    assert se.login_token_refusal(claude, CLASSIC, "CHILD_GH") is None


# ---- Phase 5: the trust watch logs a config it cannot place or open (ADR-15) -----------------
def test_the_trust_watch_logs_a_config_it_cannot_place_or_open(tmp_path):
    """ADR-15, BR-5 (Phase 5): the watched `trustedFolders` is read before a grant and after its
    revoke. A config this run's environment cannot place (no HOME) is recorded `unreadable` on
    both sides, logged, and the note says "before and after" and why; one that cannot be
    opened before the grant (a directory in its place) and reads after is logged with
    `unreadable` before; a readable file, or none, on both sides logs nothing (the must-not-fire
    cases). An adapter that names no user config takes no baseline, HOME or not."""
    box, _systemp = _launcher_box(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    wc = run.wc
    config = os.path.join(str(box.home), ".copilot", "config.json")

    def cycle():
        before = len(eh.events(box, run, "trust_file_changed"))
        orch.grant_trust(run, wc)
        taken = dict(run.doc["trustBaseline"][wc])
        orch.revoke_trust(run, wc)
        return taken, eh.events(box, run, "trust_file_changed")[before:]

    assert not os.path.exists(config)
    assert cycle()[1] == []
    os.makedirs(os.path.dirname(config), exist_ok=True)
    with open(config, "w", encoding="utf-8") as fh:
        fh.write('// managed\n{"trustedFolders": ["/srv/other"]}\n')
    assert cycle()[1] == []

    os.unlink(config)
    os.mkdir(config)
    orch.grant_trust(run, wc)
    assert run.doc["trustBaseline"][wc]["sha256"] == se.UNREADABLE
    os.rmdir(config)
    with open(config, "w", encoding="utf-8") as fh:
        fh.write('// managed\n{"trustedFolders": ["/srv/other"]}\n')
    notes = len(run.doc.get("notes") or [])
    orch.revoke_trust(run, wc)
    [changed] = eh.events(box, run, "trust_file_changed")
    assert changed["before"] == se.UNREADABLE and changed["after"] != se.UNREADABLE
    [note] = run.doc["notes"][notes:]
    assert "could not be read before the trust grant for %s" % wc in note, note
    assert se.OPEN_FAILED_WHY in note and "before and after" not in note

    home = orch.environ.pop("HOME")
    try:
        notes = len(run.doc.get("notes") or [])
        taken, changed = cycle()
        assert taken["sha256"] == se.UNREADABLE and taken["placed"] is False
        [changed] = changed
        assert changed["before"] == changed["after"] == se.UNREADABLE
        assert changed["config"] == "$HOME/.copilot/config.json"
        said = [n for n in run.doc["notes"][notes:] if "trust grant" in n]
        assert len(said) == 1, said
        assert "could not be read before and after the trust grant for %s" % wc in said[0]
        assert "$HOME is not an absolute path" in said[0], said[0]
        claude = ea.ExecAdapter(ha.resolve_adapter("claude", None, TOOLKIT), TOOLKIT)
        assert orch._trust_baseline(run, "/elsewhere", claude) is False
        assert "/elsewhere" not in run.doc.get("trustBaseline", {})
    finally:
        orch.environ["HOME"] = home


# ---- REQ-662 stage 2, the re-verify findings: the engine passes the temp guard its paths -----
def test_a_temp_directory_over_the_repository_refuses_the_run_before_any_launch(tmp_path):
    """The re-verify findings (must-fix): the engine hands `exec_adapter.temp_dir` the run's
    primary repository, each repository and working copy and its ToolkitRoot
    (`sprint_exec.launcher_avoid`). A TMPDIR that holds the primary repository refuses the run
    while it is prepared, naming the repository: no harness starts, no working copy is made and
    nothing is written under that directory. The benign case: the same run with TMPDIR beside
    the repository, not over it, launches."""
    box, systemp = _launcher_box(tmp_path)
    holder = tmp_path / "holder"
    holder.mkdir()
    os.rename(str(box.repo), str(holder / "widgets"))
    box.repo = holder / "widgets"
    box.write_scenario()
    box.environ["TMPDIR"] = str(holder)
    with pytest.raises(se.Refused) as caught:
        box.start(shared=True)
    said = str(caught.value)
    assert "the temp directory %s is, holds or sits inside the primary repository %s" % (
        os.path.realpath(str(holder)), os.path.realpath(str(box.repo))) in said, said
    assert not box.argvs()
    assert os.listdir(str(holder)) == ["widgets"]
    assert not (box.repo / ".worktrees" / "REQ-901").exists()
    box.environ["TMPDIR"] = systemp
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    assert os.path.dirname(os.path.dirname(run.doc["runnerLauncher"])) == systemp
    names = [name for name, _path in se.launcher_avoid(run.doc, box.toolkit)]
    assert names == ["the primary repository", "repository widgets",
                     "the working copy of widgets", "the toolkit root"], names


def test_a_temp_directory_inside_a_working_copy_is_refused_at_the_write(tmp_path):
    """The re-verify findings: the launcher's write reads the same paths, the close-out's
    working copy among them once the record holds it. A close-out from an invocation whose
    TMPDIR sits inside the run's working copy (in its ignored `.worktrees/`, so the tree stays
    clean) is refused at the write, before its harness is resumed, naming the directory; the
    merge stands and nothing is written there."""
    box, _systemp = _launcher_box(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    launcher = run.doc["runnerLauncher"]
    inside = os.path.join(run.wc, ".worktrees", "scratch")
    os.makedirs(inside)
    later = box.orch(TMPDIR=inside)
    later.resume()
    assert box.approve(later) == "approved"
    run = later.runs["REQ-901"]
    assert run.status == "merged"
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed", closing
    assert "the fence runner's launcher could not be written" in closing["reason"]
    assert "the temp directory %s is, holds or sits inside the primary repository" % (
        os.path.realpath(inside)) in closing["reason"], closing["reason"]
    assert len(box.argvs()) == 1 and "--resume" not in box.argvs()[0]
    assert not os.path.lexists(os.path.dirname(launcher))
    assert not os.path.isdir(inside) or os.listdir(inside) == []
    doc = dict(run.doc, closeOutWorkingCopy="/abs/close-out")
    assert ("the close-out working copy", "/abs/close-out") in se.launcher_avoid(doc, None)


def test_a_classic_token_set_after_the_preflight_is_refused_before_the_close_out(
        tmp_path, monkeypatch):
    """The re-verify findings (ADR-21): the child token is read again for every relaunch,
    resume and close-out (`_child_env`), and the pre-flight's login check runs there too, so a
    classic token set in a later invocation gets the engine's named refusal before anything
    starts, never a failure at the harness's authentication. The token is never said."""
    box = _token_login_box(tmp_path, monkeypatch, "github_pat_" + "Z" * 40)
    orch = box.go(shared=False)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    later = box.orch(CHILD_GH=CLASSIC)
    later.resume()
    with pytest.raises(se.Refused) as caught:
        later._child_env(later.runs["REQ-901"])
    assert "CHILD_GH" in str(caught.value) and "classic personal access token" in str(
        caught.value) and CLASSIC not in str(caught.value)
    assert box.approve(later) == "approved"
    run = later.runs["REQ-901"]
    assert run.status == "merged"
    closing = run.read_primary_state()["closeOut"]
    assert closing["status"] == "failed", closing
    assert "classic personal access token" in closing["reason"], closing["reason"]
    assert CLASSIC not in closing["reason"] and CLASSIC not in box.out.getvalue()
    assert len(box.argvs()) == 1 and "--resume" not in box.argvs()[0]


def test_a_long_denied_commands_list_is_cut_and_marked():
    """The re-verify findings: the refused commands a denied run's blocker quotes, joined, are
    cut to `REFUSED_COMMANDS_MAX` and end with `…` when there were more; a list within it is
    quoted whole and unmarked. Copilot's block declares no `denied_stderr`, so its stderr arm
    reads nothing there (Codex's block is the one that declares it)."""
    head = "denied commands: "
    many = ["rm -rf build-%03d" % i for i in range(100)]
    result = {"denials": [{"message": "m", "command": c} for c in many], "text": ""}
    part = se.Orchestrator._refusals(result, None)[0]
    assert part.startswith(head) and part.endswith("…")
    assert len(part) == len(head) + se.REFUSED_COMMANDS_MAX
    assert part[len(head):-1] == "; ".join(many)[:se.REFUSED_COMMANDS_MAX - 1]
    exact = "x" * se.REFUSED_COMMANDS_MAX
    assert se.Orchestrator._refusals({"denials": [{"command": exact}]}, None)[0] == head + exact
    assert se.Orchestrator._refusals({"denials": [{"command": "rm -rf a"}]}, None)[0] == \
        head + "rm -rf a"
    copilot = ea.load("copilot", TOOLKIT)
    assert "denied_stderr" not in copilot.block
    assert copilot.refusal_line("Permission denied: rm -rf build\n") is None
    assert "denied_stderr" in ea.load("codex", TOOLKIT).block
