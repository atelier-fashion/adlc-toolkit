"""The exec engine's double speaking Copilot (REQ-662 ADR-20, TASK-344).

``fake_harness/exec_harness.py`` installed as ``copilot`` stands in for Copilot CLI 1.0.119 in
the offline suites. Until the shipped ``harness/copilot.yml`` has its exec block (TASK-345),
these tests read it through a Copilot-shaped fixture adapter (:func:`copilot_adapter`): the
flags fixture with ADR-12's version lookup, ADR-13's launch and resume, flags and isolation,
and ADR-16's stream reading, installed under the binary ``copilot``. The fake's records are
held to ``fixtures/copilot-1.0.119-events.jsonl``, the committed capture of a real run.
"""

import json
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_trust as et  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_probe as hp  # noqa: E402
import session_record as sr  # noqa: E402

REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
CAPTURE = os.path.join(HERE, "fixtures", "copilot-1.0.119-events.jsonl")
FLAGS_FIXTURE = os.path.join(HERE, "fixtures", "harness", "fake-exec-flags.yml")
DECLARED = "GitHub Copilot CLI 1.0.119."
#: ADR-13's ``forbidden_flags``, from Copilot 1.0.119's help, beside the engine's vocabulary.
COPILOT_FORBIDDEN = (
    "--allow-all", "--allow-all-tools", "--allow-all-paths", "--allow-all-urls",
    "--allow-all-mcp-server-instructions", "--allow-url", "--yolo", "--assisted-approval",
    "--autopilot", "--mode", "--add-dir", "--plugin-dir", "--additional-mcp-config",
    "--enable-all-github-mcp-tools", "--add-github-mcp-tool", "--add-github-mcp-toolset",
    "--enable-mcp-server", "--share", "--share-gist", "--bash-env", "--continue", "--agent",
    "--session-id", "-r", "--connect", "--extension-sdk-path")
#: The record types the engine's reading of Copilot's stream touches (ADR-16, ADR-14).
PARSED = ("session.start", "assistant.message", "tool.execution_start",
          "tool.execution_complete", "result")
#: ADR-12's ``session_record``: where Copilot files a session, read by REQ-738's guard.
SESSION_RECORD = {"root": "$HOME/.copilot/session-state", "dirs": "",
                  "name": "{session_id}/events.jsonl", "record_type": "session.start",
                  "id_key": "data.sessionId", "version_key": "data.copilotVersion",
                  "reported_as": "GitHub Copilot CLI {version}."}
#: The capture's run, scripted: one command runs, then one refusal of each class.
CAPTURED_RUN = {"commands": ["echo ok"],
                "refused": [["rm -f x", "denied-by-rule"], ["touch y", "denied-no-approval"],
                            ["echo `date`", "blocked-by-harness"]]}


def copilot_adapter(directory):
    """The flags fixture (``fake-exec-flags.yml``, kept as its name, as the loader asks) made
    Copilot-shaped: binary ``copilot`` with ADR-12's ``version_lookup`` and ``env_set``, ADR-13's
    ``launch``, ``resume``, ``allow_tools``, ``config_isolation`` (and the ``--help`` lines that
    show it, ``config_isolation_help``, which the pre-flight reads), empty ``settings_keys`` and
    ``forbidden_flags``, ADR-15's ``trust_watch``, ADR-16's ``output`` and ``denial_continues``,
    and ADR-14's ``fence_runner_env``. Every other key is the fixture's."""
    text = open(FLAGS_FIXTURE, encoding="utf-8").read()
    old_forbidden = text[text.index("  forbidden_flags:\n"):text.index("  exit_codes:")]
    old_output = text[text.index("  output:\n"):text.index("  denied_stderr:")]
    match = ", ".join(json.dumps(text) for _cls, text in hp.COPILOT_REFUSALS)
    swaps = [
        ("\nbinary: fake-exec-flags\n",
         "\nbinary: copilot\nversion_lookup: {argv: [--no-auto-update, --version], "
         'env: {COPILOT_AUTO_UPDATE: "false"}}\n'),
        ('  harness_version: "fake-exec-flags 1.0.0"\n  verification',
         '  harness_version: "%s"\n  verification' % DECLARED),
        ("  trust_watch: {path: $HOME/.fake-exec-flags/config.json,",
         "  trust_watch: {path: $HOME/.copilot/config.json,"),
        ('  launch: [-s, --output-format, json, --no-ask-user, -C, "{worktree}"]\n',
         "  launch: [--output-format, json, --no-ask-user, --trust-folder, --no-auto-update]\n"),
        ('  resume: [-s, --output-format, json, --no-ask-user, -C, "{worktree}", --resume, '
         '"{session_id}"]\n',
         "  resume: [--output-format, json, --no-ask-user, --no-auto-update, "
         '--resume, "{session_id}"]\n'),
        ("  settings_keys: {allow: [permissions, allow], deny: [permissions, deny]}\n",
         "  settings_keys: {}\n  allow_tools: [write]\n"
         "  config_isolation: [--disable-builtin-mcps, --no-custom-instructions]\n"
         "  config_isolation_help: [--disable-builtin-mcps, --no-custom-instructions]\n"),
        (old_forbidden, old_forbidden + "".join(
            "    - %s\n" % flag for flag in COPILOT_FORBIDDEN
            if "    - %s\n" % flag not in old_forbidden)),
        (old_output,
         "  output:\n    format: jsonl-stream\n    source: stdout\n"
         "    session_id: {event: result, key: sessionId}\n"
         "    terminal_event: result\n"
         "    final_message: {event: assistant.message, key: data.content}\n"
         "    denials: {event: tool.execution_complete, key: data.error.message, "
         "match: [%s], command: {event: tool.execution_start, key: data.arguments.command, "
         "join: data.toolCallId}}\n" % match),
        ('  denied_stderr: "^Permission denied: "\n',
         "  denial_continues: true\n  fence_runner_env: admitted\n"
         '  env_set: {COPILOT_AUTO_UPDATE: "false", COPILOT_DISABLE_RESUME_AUTO_CD: "1"}\n'),
    ]
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    os.makedirs(str(directory), exist_ok=True)
    path = os.path.join(str(directory), "fake-exec-flags.yml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def copilot_box(tmp_path):
    """A Sandbox on :func:`copilot_adapter`, the fake installed as ``copilot``, with the loaded
    block as ``box.copilot`` and the repository on the REQ's branch, as a launch finds it."""
    path = copilot_adapter(tmp_path / "adapter")
    box = eh.Sandbox(tmp_path, harness="fake-exec-flags", adapter_path=path)
    assert box.binary == "copilot" and (box.bin / "copilot").exists()
    box.copilot = ea.ExecAdapter(ha.load_adapter(path, toolkit=eh.TOOLKIT), eh.TOOLKIT)
    eh.git(box.repo, "checkout", "-q", "-b", BRANCH)
    return box


def fake(box, *args, prompt="", env=None):
    """The fake run by hand under its installed name, as the engine runs it: the sandbox HOME,
    the run's variables and the block's ``env_set``, from the working copy."""
    full = {"HOME": str(box.home), "PATH": box.environ["PATH"], "ADLC_EXEC_RUN": REQ,
            "LANG": "C"}
    full.update(box.copilot.block.get("env_set") or {})
    full.update(env or {})
    return subprocess.run([str(box.bin / box.binary)] + list(args), input=prompt,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=str(box.repo), env=full)


def engine_argv(box, resume=None):
    """The argv after the binary the engine builds from the block: its template, the isolation
    flags and the rendered ``--allow-tool`` and ``--deny-tool`` rules, closed-world checked."""
    allow, deny = box.copilot.tiers(BRANCH)
    argv = box.copilot.launch_argv(box.binary, allow, deny, resume=resume,
                                   settings=str(box.tmp / "settings.json"))
    assert argv[0] == "copilot"
    return argv[1:]


def records(stdout):
    return [json.loads(line) for line in stdout.splitlines()]


def capture():
    with open(CAPTURE, encoding="utf-8") as fh:
        return fh.read()


def skeleton(value):
    """``value``'s shape: each object's keys with their values' shapes, a list's first item's
    shape, and a leaf's type name."""
    if isinstance(value, dict):
        return {key: skeleton(item) for key, item in value.items()}
    if isinstance(value, list):
        return [skeleton(item) for item in value[:1]]
    return type(value).__name__


def refusal_class(message):
    return next((cls for cls, text in hp.COPILOT_REFUSALS
                 if isinstance(message, str) and text in message), None)


def projection(events):
    """What the engine's reading of a stream touches, in order: each :data:`PARSED` record's
    session id and version presence, the message text and the commands it asks for, the
    command a start carries, and for a completion the command its ``toolCallId`` joins to,
    ``success``, the refusal class of ``error.message`` and ``sandboxApplied``."""
    out, started = [], {}
    for event in events:
        kind, data = event["type"], event.get("data") or {}
        if kind not in PARSED:
            continue
        if kind == "session.start":
            out.append((kind, isinstance(data.get("sessionId"), str),
                        isinstance(data.get("copilotVersion"), str)))
        elif kind == "assistant.message":
            out.append((kind, data["content"],
                        [r["arguments"]["command"] for r in data["toolRequests"]]))
        elif kind == "tool.execution_start":
            started[data["toolCallId"]] = data["arguments"]["command"]
            out.append((kind, data["arguments"]["command"]))
        elif kind == "tool.execution_complete":
            props = (data.get("toolTelemetry") or {}).get("properties") or {}
            out.append((kind, started.get(data["toolCallId"]), data["success"],
                        refusal_class((data.get("error") or {}).get("message")),
                        props.get("sandboxApplied")))
        else:
            out.append((kind, isinstance(event.get("sessionId"), str), event["exitCode"]))
    return out


def test_copilot_profile_records_match_the_committed_capture(tmp_path):
    """REQ-662 ADR-20, BR-12: scripted as the captured run (one command runs, then one refusal
    of each class, then `DONE`), the fake's records equal the capture's in the keys the engine
    reads: the same sequence of parsed records, each completion joined to its start's command
    by `toolCallId`, the same success and refusal class. Every record it prints has the key
    shape of a record of its type in the capture, and every type it prints is one the capture
    holds. The engine's parser (ADR-16's block) and the probe's reader
    (`harness_probe.copilot_outcomes`) read the two streams alike: the same denials, word for
    word, with their commands, the same reply, no parse error and no sandboxed call."""
    box = copilot_box(tmp_path)
    box.req(exit_early=0, text="DONE", **CAPTURED_RUN)
    ours = fake(box, *engine_argv(box), prompt="Run the four commands.\n")
    assert ours.returncode == 0, ours.stderr
    box.check_fake()
    theirs = capture()
    mine, real = records(ours.stdout), records(theirs)
    assert projection(mine) == projection(real)
    assert projection(mine)[-2:] == [("assistant.message", "DONE", []),
                                     ("result", True, 0)]
    shapes = {}
    for event in real:
        shapes.setdefault(event["type"], []).append(skeleton(event))
    for event in mine:
        assert event["type"] in shapes, event["type"]
        assert skeleton(event) in shapes[event["type"]], event
    assert {e["type"] for e in mine} >= set(PARSED) | {"user.message"}
    # Two-way for what the engine reads: each key shape the capture holds for a parsed type,
    # the fake prints too, so a field the engine reads cannot be missing from the fake alone.
    printed = {}
    for event in mine:
        printed.setdefault(event["type"], set()).add(json.dumps(skeleton(event), sort_keys=True))
    for kind in PARSED:
        held = {json.dumps(shape, sort_keys=True) for shape in shapes[kind]}
        assert held <= printed.get(kind, set()), (kind, sorted(held - printed.get(kind, set())))

    assert hp.copilot_outcomes(ours.stdout) == hp.copilot_outcomes(theirs) == [
        ("echo ok", "ran"), ("rm -f x", "denied-by-rule"), ("touch y", "denied-no-approval"),
        ("echo `date`", "blocked-by-harness")]
    read, want = box.copilot.parse_result(ours.stdout), box.copilot.parse_result(theirs)
    assert read["error"] is None and want["error"] is None
    assert read["denials"] == want["denials"] and len(read["denials"]) == 3
    assert [d["command"] for d in read["denials"]] == ["rm -f x", "touch y", "echo `date`"]
    assert read["text"] == want["text"] == "DONE"
    assert read["sandboxed"] == want["sandboxed"] == 0
    assert read["session_id"] == "session-%s" % REQ
    assert want["session_id"] == real[0]["data"]["sessionId"]


def test_copilot_profile_receives_a_600_line_prompt_whole(tmp_path):
    """REQ-662 AC-3, BR-2: launched with the engine's argv and a 600-line prompt on stdin, the
    fake records exactly 600 lines, byte for byte the prompt, and no prompt argument; it records
    the argv, each rendered rule under its flag, the booleans of the template and the
    environment the launch had, `env_set` included and its own `EXEC_FAKE_AS` not."""
    box = copilot_box(tmp_path)
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    argv = engine_argv(box)
    prompt = "".join("prompt line %d\n" % i for i in range(599)) + "the six hundredth line\n"
    res = fake(box, *argv, prompt=prompt)
    assert res.returncode == 0, res.stderr
    [record] = box.launches()
    assert record["prompt_lines"] == 600 and record["argv"] == argv
    assert eh.read_text(box.home / ("prompt-%s.txt" % REQ)) == prompt
    assert record["installed_as"] == "copilot" and record["cwd"] == str(box.repo)
    allow, deny = box.copilot.tiers(BRANCH)
    opts = record["opts"]
    assert opts["allow"] == allow and opts["deny"] == deny and "write" in allow
    assert opts["output_format"] == "json" and opts["resume"] is False
    assert all(opts[key] for key in ("no_ask_user", "trust", "no_auto_update",
                                     "no_builtin_mcps", "no_custom_instructions"))
    assert opts["unknown"] == [] and "session" not in opts
    env = record["env"]
    assert env["HOME"] == str(box.home) and "EXEC_FAKE_AS" not in env
    assert (env["COPILOT_AUTO_UPDATE"], env["COPILOT_DISABLE_RESUME_AUTO_CD"]) == ("false", "1")
    # One flag repeated per rule reads as the engine's one flag before all of them.
    repeated = [tok for rule in allow for tok in ("--allow-tool", rule)]
    res = fake(box, "--output-format", "json", "--trust-folder", *repeated, prompt="x\n")
    assert res.returncode == 0, res.stderr
    assert box.launches()[-1]["opts"]["allow"] == allow


def test_copilot_profile_denies_a_command_and_carries_on(tmp_path):
    """REQ-662 ADR-16, AC-7: a scripted denial of each class is a `tool.execution_complete`
    with `success: false` and an `error.message` holding that class's
    `harness_probe.COPILOT_REFUSALS` text, joined to the denied command; the session carries
    on: a later command runs and is recorded, then the reply and `result`, and the exit is 0.
    The engine's parser collects every denial with its command, and on a block that declares
    `denial_continues` the run reads `denied` though it claims `awaiting_approval`.
    `sandbox_applied` marks the calls that ran, and only those, `sandboxApplied: "true"`,
    which ADR-14's `fence_runner_env: admitted` reads as a violation; unmarked, none is."""
    box = copilot_box(tmp_path)
    refused = [["git push --force origin main", "denied-by-rule", "shell(git push --force:*)"],
               ["touch y", "denied-no-approval"], ["echo `date`", "blocked-by-harness"]]
    box.req(commands=["printf one"], refused=refused, late_commands=["printf two"],
            sandbox_applied=True)
    res = fake(box, *engine_argv(box), prompt="go\n")
    assert res.returncode == 0, res.stderr
    box.check_fake()
    events = records(res.stdout)
    done = [e["data"] for e in events if e["type"] == "tool.execution_complete"]
    assert [d["success"] for d in done] == [True, False, False, False, True]
    for data, (_cmd, cls) in zip(done[1:4], [(r[0], r[1]) for r in refused]):
        assert dict(hp.COPILOT_REFUSALS)[cls] in data["error"]["message"], data
        assert "sandboxApplied" not in json.dumps(data["toolTelemetry"])
    assert "`shell(git push --force:*)`" in done[1]["error"]["message"]
    assert [d["toolTelemetry"]["properties"]["sandboxApplied"] for d in (done[0], done[4])] \
        == ["true", "true"]
    last_denial = max(i for i, e in enumerate(events) if e["type"] == "tool.execution_complete"
                      and not e["data"]["success"])
    after = [e["type"] for e in events[last_denial + 1:]]
    assert after == ["assistant.message", "tool.execution_start", "tool.execution_complete",
                     "assistant.message", "result"]
    assert hp.copilot_outcomes(res.stdout) == [
        ("printf one", "ran"), ("git push --force origin main", "denied-by-rule"),
        ("touch y", "denied-no-approval"), ("echo `date`", "blocked-by-harness"),
        ("printf two", "ran")]

    read = box.copilot.parse_result(res.stdout)
    assert read["error"] is None and read["text"].startswith("Terminal state: awaiting_approval")
    assert [d["command"] for d in read["denials"]] == [r[0] for r in refused]
    assert box.copilot.exit_class(0, read, "awaiting_approval") == "denied"
    assert read["sandboxed"] == 2 and box.copilot.sandbox_violation(read)

    (tmp_path / "plain").mkdir()
    plain = copilot_box(tmp_path / "plain")
    plain.req(commands=["printf one"], exit_early=0, text="Terminal state: completed")
    res = fake(plain, *engine_argv(plain), prompt="go\n")
    read = plain.copilot.parse_result(res.stdout)
    assert res.returncode == 0 and read["denials"] == [] and read["sandboxed"] == 0
    assert plain.copilot.exit_class(0, read, "completed") == "ok"
    assert plain.copilot.sandbox_violation(read) is None


def _witness_tool(folder):
    """An executable ``tool`` in ``folder`` that leaves ``tool.ran`` beside itself."""
    tool = folder / "tool"
    tool.write_text('#!/bin/sh\ntouch "$0.ran"\necho ran\n')
    tool.chmod(0o755)
    return str(tool)


def test_copilot_profile_refuses_a_program_outside_the_working_and_temp_directories(tmp_path):
    """copilot-exec-manual.md fact 3: as 1.0.119 refused the fence runner under the toolkit
    headless, its allow rule notwithstanding, the profile refuses a command whose program is
    an absolute path outside the working directory and the temp directory (`TMPDIR`, else
    `/tmp`) for want of an approval, and never runs it. One under either runs, as does a
    program found on PATH; without TMPDIR the same temp-directory program is refused."""
    box = copilot_box(tmp_path)
    systemp, outside = tmp_path / "systemp", tmp_path / "outside"
    systemp.mkdir()
    outside.mkdir()
    in_temp, in_outside = _witness_tool(systemp), _witness_tool(outside)
    in_copy = _witness_tool(box.repo)
    box.req(commands=[in_temp, in_outside, in_copy + " --flag", "printf plain"], exit_early=0)
    res = fake(box, *engine_argv(box), prompt="go\n", env={"TMPDIR": str(systemp)})
    assert res.returncode == 0, res.stderr
    box.check_fake()
    assert hp.copilot_outcomes(res.stdout) == [
        (in_temp, "ran"), (in_outside, "denied-no-approval"), (in_copy + " --flag", "ran"),
        ("printf plain", "ran")]
    assert (systemp / "tool.ran").exists() and (box.repo / "tool.ran").exists()
    assert not (outside / "tool.ran").exists()
    read = box.copilot.parse_result(res.stdout)
    assert [d["command"] for d in read["denials"]] == [in_outside]
    (systemp / "tool.ran").unlink()
    res = fake(box, *engine_argv(box), prompt="go\n")
    assert hp.copilot_outcomes(res.stdout)[0] == (in_temp, "denied-no-approval")
    assert not (systemp / "tool.ran").exists()


def test_copilot_profile_calls_the_runner_its_prompt_names(tmp_path):
    """Fact 3, old against new on the fake alone: `{runner}` in a command is the runner the
    prompt's runner line names. The runner under the toolkit, as the prompt named it before
    the launcher, is refused; a launcher the engine writes under the temp directory runs this
    toolkit's runner, whose `show` names the launcher. A prompt naming no runner is the
    scenario's mistake, exit 70."""
    box = copilot_box(tmp_path)
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    env = {"TMPDIR": str(systemp)}
    runner = os.path.join(eh.TOOLKIT, "tools", "adlc", "fence-run")
    box.req(commands=["{runner} show proceed/phases-telemetry.md"], exit_early=0)
    old = "Run `%s run 'proceed/phases-telemetry.md#1:00000000'`.\n" % runner
    res = fake(box, *engine_argv(box), prompt=old, env=env)
    assert res.returncode == 0, res.stderr
    assert hp.copilot_outcomes(res.stdout) == [
        (runner + " show proceed/phases-telemetry.md", "denied-no-approval")]
    launcher = ea.write_launcher(ea.new_launcher(env), runner, env)
    try:
        new = "Run `%s run 'proceed/phases-telemetry.md#1:00000000'`.\n" % launcher
        res = fake(box, *engine_argv(box), prompt=new, env=env)
    finally:
        assert ea.remove_launcher(launcher)
    assert res.returncode == 0, res.stderr
    assert hp.copilot_outcomes(res.stdout) == [
        (launcher + " show proceed/phases-telemetry.md", "ran")]
    shown = [e["data"]["result"]["content"] for e in records(res.stdout)
             if e["type"] == "tool.execution_complete"]
    assert launcher + " run 'proceed/phases-telemetry.md#" in shown[0]
    res = fake(box, *engine_argv(box), prompt="go\n", env=env)
    assert res.returncode == 70 and "names no fence runner" in res.stderr


def test_copilot_profile_answers_the_pinned_version_lookup(tmp_path):
    """REQ-662 ADR-12: `copilot --no-auto-update --version`, the lookup every reader runs,
    prints the declared version, from the wrapper without starting python and from the
    profile itself; `exec_verify` reads it through the block's lookup. The codex profile, which
    declares no such lookup, still answers only `--version` (its profile is unchanged)."""
    box = copilot_box(tmp_path)
    assert ha.version_lookup(box.copilot.adapter)["argv"] == ["--no-auto-update", "--version"]
    res = fake(box, "--no-auto-update", "--version")
    assert (res.returncode, res.stdout) == (0, DECLARED + "\n")
    assert not (box.home / ("env-raw-%s.txt" % REQ)).exists()  # answered by the wrapper
    profile = subprocess.run(
        [sys.executable, "-B", eh.FAKE, "--no-auto-update", "--version"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        env={"HOME": str(box.home), "PATH": box.environ["PATH"], "EXEC_FAKE_AS": "copilot"})
    assert (profile.returncode, profile.stdout) == (0, DECLARED + "\n"), profile.stderr
    import exec_verify as ev
    assert ev.installed_version(str(box.bin / "copilot"), box.environ,
                                box.copilot.adapter) == DECLARED

    (tmp_path / "codex").mkdir()
    codex = eh.Sandbox(tmp_path / "codex", harness="codex")
    full = {"HOME": str(codex.home), "PATH": codex.environ["PATH"], "ADLC_EXEC_RUN": REQ}
    run = subprocess.run([str(codex.bin / "codex"), "--no-auto-update", "--version"],
                         input="", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True, cwd=str(codex.repo), env=full)
    assert run.returncode == 2 and run.stderr.startswith("error: "), run.stderr
    run = subprocess.run([str(codex.bin / "codex"), "--version"], stdout=subprocess.PIPE,
                         universal_newlines=True, env=full)
    assert run.stdout.strip() == codex.extra["version"]


def test_copilot_profile_refuses_a_forbidden_flag(tmp_path):
    """REQ-662 BR-12, BR-16: appended to the engine's clean argv, every `forbidden_flags`
    entry of the Copilot-shaped block (the engine's vocabulary and ADR-13's list), as separate
    tokens and a two-token flag as `--flag=value`, exits 86 naming it, and is kept where
    `Sandbox.check_fake` fails the test on it. The clean argv, whose `--allow-tool` and
    `--trust-folder` sit beside `--allow-all-tools` and `--allow-all-paths` in spelling, runs
    (the must-not-fire case)."""
    box = copilot_box(tmp_path)
    assert set(COPILOT_FORBIDDEN) <= set(box.forbidden)
    assert set(box.copilot.forbidden) == set(box.forbidden)
    argv = engine_argv(box)
    assert "--allow-tool" in argv and "--trust-folder" in argv
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    assert fake(box, *argv, prompt="x\n").returncode == 0
    box.check_fake()
    spellings = [entry.split() for entry in box.forbidden]
    spellings += [["=".join(parts)] for parts in spellings
                  if len(parts) == 2 and parts[0].startswith("--")]
    for flag in spellings:
        res = fake(box, *(argv + flag), prompt="x\n")
        assert res.returncode == 86, flag
        assert "forbidden flag %s" % " ".join(flag).replace("=", " ") in res.stderr, flag
    logged = [json.loads(ln)["argv"][len(argv):] for ln in
              (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).read_text().splitlines()]
    assert logged == spellings
    assert len(box.launches()) == 1, "a refused launch reads no prompt and records no run"
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()


def test_copilot_profile_refuses_p_and_runs_the_clean_argv(tmp_path):
    """REQ-662 BR-12, AC-2: a `-p` in any spelling (`-p x`, `-px`, `--prompt x`,
    `--prompt=x`) exits 86 naming it, because Copilot's templates hold none; an option Copilot
    does not take and a positional prompt are usage errors (exit 2). The engine's launch argv
    runs clean: exit 0, no refusal, a whole stream. The engine's resume argv, with the session
    id the launch printed, runs the close-out clean too: exit 0, the same session (named by
    `result.sessionId`: the resume opens with `session.resume`, as Copilot's did in TASK-346's
    recorded run), its records appended to the session's `events.jsonl`. REQ-738's guard,
    reading ADR-12's declaration, finds that file and reads the declared version from it after
    each (REQ-662 ADR-12)."""
    box = copilot_box(tmp_path)
    argv = engine_argv(box)
    for extra, named in ((["-p", "x"], "-p"), (["-px"], "-p"), (["--prompt", "x"], "--prompt"),
                         (["--prompt=x"], "--prompt")):
        res = fake(box, *(argv + extra), prompt="x\n")
        assert res.returncode == 86 and "launched with %s, a prompt flag" % named in res.stderr
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()
    (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).unlink()
    # A positional prompt is refused before the rules, which take every word up to the next
    # option, as Copilot's do.
    for bad in (argv + ["--sandbox"], ["do the thing"] + argv, argv + ["--resume"],
                ["--output-format", "yaml"]):
        res = fake(box, *bad, prompt="x\n")
        assert res.returncode == 2 and res.stderr.startswith("error: "), (bad, res.stderr)

    started = time.time() - 1
    res = fake(box, *argv, prompt="the task\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    launched = box.copilot.parse_result(res.stdout)
    assert launched["error"] is None and launched["session_id"] == "session-%s" % REQ
    assert launched["text"].startswith("Terminal state: awaiting_approval")
    state = box.home / ".copilot" / "session-state" / launched["session_id"] / "events.jsonl"
    first = records(eh.read_text(state))[0]
    assert first["type"] == "session.start" and first["data"]["copilotVersion"] == "1.0.119"
    found = sr.check(SESSION_RECORD, launched["session_id"], started, DECLARED, str(box.home),
                     wait=0)
    assert (found["result"], found["version"]) == (sr.MATCH, "1.0.119"), found
    assert eh.git(box.bare, "rev-parse", "--verify", BRANCH)

    resume = engine_argv(box, resume=launched["session_id"])
    assert resume[resume.index("--resume") + 1] == launched["session_id"]
    res = fake(box, *resume, prompt="close out\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    closed = box.copilot.parse_result(res.stdout)
    assert closed["error"] is None and closed["session_id"] == launched["session_id"]
    assert closed["text"].startswith("Terminal state: closed-out")
    assert box.launches()[-1]["opts"]["session"] == launched["session_id"]
    lines = records(eh.read_text(state))
    kinds = [e["type"] for e in lines]
    assert lines[0] == first and (kinds.count("session.start"), kinds.count("session.resume")) \
        == (1, 1)
    assert "session.start" not in [e["type"] for e in records(res.stdout)]
    found = sr.check(SESSION_RECORD, closed["session_id"], started, DECLARED, str(box.home),
                     wait=0, created=started)
    assert found["result"] == sr.MATCH, found


#: A launch Copilot CLI 1.0.119 refused before the session ran (an empty HOME: no login), as
#: TASK-346's recorded run captured it (fixtures/exec-output/README.md).
REFUSED = os.path.join(HERE, "fixtures", "exec-output", "copilot-exec-refused.1.0.119")


def test_copilot_profile_prints_a_refused_turn_as_the_recorded_run_did(tmp_path):
    """TASK-346: a turn Copilot refuses before the session runs prints `Error: <message>` on
    stderr and one `result` record on stdout, `exitCode` 1 and no premium request, with no
    `session.start` and no message, and exits 1, as the recorded run's refused launches did;
    the fake's record has the real one's keys. The engine reads it `error` (an empty final
    message), and the session its `result` names was never filed. `--trust-folder` beside
    `--resume` is Copilot's usage error, exit 1 with nothing on stdout, and the engine's resume
    holds no `--trust-folder`."""
    with open(REFUSED + ".stdout.jsonl", encoding="utf-8") as fh:
        [real] = records(fh.read())
    with open(REFUSED + ".stderr.txt", encoding="utf-8") as fh:
        real_err = fh.read()
    assert real_err.startswith("Error: No authentication information found.")
    box = copilot_box(tmp_path)
    box.req(refuse_turn="No authentication information found.", exit=1)
    res = fake(box, *engine_argv(box), prompt="the task\n")
    assert res.returncode == 1, res.stderr
    assert res.stderr.startswith("Error: No authentication information found.")
    [done] = records(res.stdout)
    assert skeleton(done) == skeleton(real)
    assert (done["type"], done["exitCode"], done["usage"]["premiumRequests"]) == (
        real["type"], real["exitCode"], real["usage"]["premiumRequests"]) == ("result", 1, 0)
    for stdout, stderr in ((res.stdout, res.stderr),
                           (json.dumps(real) + "\n", real_err)):
        parsed = box.copilot.parse_result(stdout)
        assert parsed["session_id"] == records(stdout)[0]["sessionId"], parsed
        assert parsed["error"] == "the final message is empty", parsed
        assert box.copilot.exit_class(1, parsed, ea.terminal_claim(parsed["text"]),
                                      stderr) == "error"
    assert not (box.home / ".copilot" / "session-state").exists()

    resume = engine_argv(box, resume="S-1")
    assert "--trust-folder" not in resume and "--trust-folder" in engine_argv(box)
    at = resume.index("--resume")
    res = fake(box, *(resume[:at] + ["--trust-folder"] + resume[at:]), prompt="x\n")
    assert (res.returncode, res.stdout) == (1, "")
    assert res.stderr == ("error: the argument '--trust-folder' cannot be used with "
                          "'--resume [<value>]'\n")


def test_copilot_profile_writes_a_trusted_folder_when_scripted(tmp_path):
    """REQ-662 ADR-15: scripted with `trust_itself`, the fake adds the working directory to
    `trustedFolders` in the file the block's `trust_watch` names, keeping the file's `//`
    comment lines, its other keys and the entries already there, as the engine's
    json-comments reader reads it. Unscripted, it writes nothing there (the must-not-fire
    case)."""
    box = copilot_box(tmp_path)
    watched = et.user_config_path(box.copilot.adapter, box.environ)
    assert watched == str(box.home / ".copilot" / "config.json")
    os.makedirs(os.path.dirname(watched))
    before = ('// User settings belong in settings.json.\n'
              '// This file is managed automatically.\n'
              '{\n  "trustedFolders": ["/srv/other"],\n  "banner": "never"\n}\n')
    with open(watched, "w", encoding="utf-8") as fh:
        fh.write(before)
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    assert fake(box, *engine_argv(box), prompt="x\n").returncode == 0
    assert eh.read_text(watched) == before

    box.req(trust_itself=watched)
    assert fake(box, *engine_argv(box), prompt="x\n").returncode == 0
    after = eh.read_text(watched)
    assert after.startswith(before.split("{")[0])
    doc = et.read_json_comments(after)
    assert doc["trustedFolders"] == ["/srv/other", os.path.realpath(str(box.repo))]
    assert doc["banner"] == "never"
