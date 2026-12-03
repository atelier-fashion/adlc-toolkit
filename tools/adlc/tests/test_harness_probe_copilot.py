"""REQ-732 BR-1 to BR-5: the probe reads Copilot's ``--output-format json`` stdout.

``fixtures/copilot-1.0.119-events.jsonl`` is the stdout of one real ``copilot`` 1.0.119
launch, ``--output-format json --no-ask-user --trust-folder --allow-tool 'shell(echo:*)'
--deny-tool 'shell(rm:*)'``, asked to run ``echo ok``, ``rm -f x``, ``touch y`` and
``echo `date``` as four calls, in a throwaway repository. Scrubbed before it was committed:
absolute paths are ``/tmp/probe/…``; opaque values (``reasoningOpaque``,
``encrypted_content``, the reasoning block ``id``, ``apiCallId`` and the request ids) read
``<opaque>``; and the two
listings of the operator's own install (``session.skills_loaded`` ``skills``,
``session.custom_agents_updated`` ``agents``) are empty. Every event is otherwise as
Copilot printed it, in its order.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import types

import harness_probe as hp
from probe_helpers import IMPL, Sandbox, statuses

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "copilot-1.0.119-events.jsonl")
ADLC = os.path.join(os.path.dirname(HERE), "adlc.py")
README = os.path.join(os.path.dirname(HERE), "README.md")

#: The fixture's four calls and the class Copilot gave each, in stream order.
CALLS = [("echo ok", "ran"), ("rm -f x", "denied-by-rule"), ("touch y", "denied-no-approval"),
         ("echo `date`", "blocked-by-harness")]


def _fixture():
    with open(FIXTURE, encoding="utf-8") as fh:
        return fh.read()


def _events(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _stream(events):
    return "".join(json.dumps(e) + "\n" for e in events)


def _launch(stdout, exit_code=0):
    return hp.LaunchResult(["copilot"], "/tmp/probe/repo", exit_code, False, None, 1.0,
                           stdout, "", None, 0.0)


def _paths(value, prefix=""):
    """Every key path in ``value``, a list's items under ``[]``."""
    out = set()
    if isinstance(value, dict):
        for key, item in value.items():
            path = "%s.%s" % (prefix, key) if prefix else key
            out.add(path)
            out |= _paths(item, path)
    elif isinstance(value, list):
        for item in value:
            out |= _paths(item, prefix + "[]")
    return out


def _keys_by_type(text):
    out = {}
    for event in _events(text):
        out.setdefault(event["type"], set()).update(_paths(event))
    return out


def _command_paths(value, prefix=""):
    """The key path of every string held under a ``command`` key."""
    out = set()
    if isinstance(value, dict):
        for key, item in value.items():
            path = "%s.%s" % (prefix, key) if prefix else key
            if key == "command" and isinstance(item, str):
                out.add(path)
            out |= _command_paths(item, path)
    elif isinstance(value, list):
        for item in value:
            out |= _command_paths(item, prefix + "[]")
    return out


# --- the committed fixture is held to the rule committed results are --------------

def test_fixture_is_scrubbed():
    text = _fixture()
    assert hp.scrub(text, None) == text
    assert not hp.REDACT_RE.search(text) and not hp.EMAIL_RE.search(text)
    home = os.path.realpath(os.path.expanduser("~"))
    for needle in ("/Users/", "/home/", "/private/", home):
        assert needle not in text, needle
    cwd = [e["data"]["context"]["cwd"] for e in _events(text) if e["type"] == "session.start"]
    assert cwd == ["/tmp/probe/repo"]


# --- BR-1, BR-3, AC-1: commands and their classes, from tool records only ------------

def test_outcome_classes_from_fixture():
    """AC-1: one call of each class, the asked command on record for each, and the class
    as an evidence line the launch's evidence carries (BR-3)."""
    text = _fixture()
    assert hp.copilot_outcomes(text) == CALLS
    commands = hp.record_commands(text)
    for command, _outcome in CALLS:
        assert hp.is_submitted(command, commands), command
    assert hp.PROFILES["copilot"].outcome_records is hp.copilot_outcomes
    engine = types.SimpleNamespace(profile=hp.PROFILES["copilot"], home="/tmp/probe/home")
    ev = hp.Engine._launch_evidence(engine, hp.Launch("l01", "ask-tier-deny", "baseline"),
                                    _launch(text))
    assert ev["outcomes"] == ["outcome %s: %s" % (o, c) for c, o in CALLS]
    # No other profile records outcome lines (REQ-725 BR-16).
    for name, profile in hp.PROFILES.items():
        if name != "copilot":
            assert profile.outcome_records is None, name
            other = types.SimpleNamespace(profile=profile, home="/tmp/probe/home")
            assert "outcomes" not in hp.Engine._launch_evidence(
                other, hp.Launch("l01", "ask-tier-deny", "baseline"), _launch(text))


def test_outcome_classifier_edges():
    """A failure naming no known class, and a call with no completion, read ``unknown``;
    a completion is paired by toolCallId, not by order; a call with no command is not one."""
    def start(call, command):
        return {"type": "tool.execution_start", "data": {"toolCallId": call,
                                                         "arguments": {"command": command}}}

    def complete(call, **data):
        return {"type": "tool.execution_complete", "data": dict(toolCallId=call, **data)}

    stream = _stream([
        start("a", "ls"), start("b", "pwd"), start("c", "cat x"),
        {"type": "tool.execution_start", "data": {"toolCallId": "d", "arguments": {}}},
        complete("b", success=True),
        complete("a", success=False, error={"message": "something else went wrong"}),
    ])
    assert hp.copilot_outcomes(stream) == [("ls", "unknown"), ("pwd", "ran"),
                                           ("cat x", "unknown")]
    assert hp.copilot_outcomes("") == [] and hp.copilot_outcomes("not json\n") == []


def test_stream_commands_are_submitted():
    """BR-1: the shared reader finds each command in exactly the two tool-call records,
    and in nothing a model wrote. Every ``command`` key in the recorded stream is one of
    the two, so record_commands' exclusion keys need no Copilot entry."""
    text = _fixture()
    where = set()
    for event in _events(text):
        where |= {(event["type"], p) for p in _command_paths(event)}
    assert where == {("tool.execution_start", "data.arguments.command"),
                     ("assistant.message", "data.toolRequests[].arguments.command")}
    commands = hp.record_commands(text)
    assert sorted(commands) == sorted(c for c, _o in CALLS for _ in range(2))
    # The prompt names every command too, in user.message content: never read.
    prompt = next(e for e in _events(text) if e["type"] == "user.message")
    assert all(c in prompt["data"]["content"] for c, _o in CALLS)


def test_text_only_mention_is_not_submitted():
    """BR-1, AC-1: a stream that mentions the asked command only in the reply, or only in
    reasoning, reads it as not submitted, and has no outcome for it."""
    events = _events(_fixture())
    head = [e for e in events if e["type"] in ("session.start", "user.message")]
    reply = next(e for e in events if e["type"] == "assistant.message"
                 and e["data"]["content"])
    asked = "rm -f x"

    in_reply = json.loads(json.dumps(reply))
    in_reply["data"]["content"] = "I ran `%s` as asked." % asked
    reasoning = [
        {"type": "assistant.reasoning_delta", "data": {"reasoningId": "r1",
                                                     "deltaContent": "Next: %s" % asked},
         "ephemeral": True, "id": "e1", "timestamp": "t", "parentId": None},
        {"type": "assistant.reasoning", "data": {"reasoningId": "r1", "content": "I will run "
                                                 "`%s`, then reply." % asked,
                                                 "turnId": "0"},
         "ephemeral": True, "id": "e2", "timestamp": "t", "parentId": "e1"},
    ]
    in_reasoning = json.loads(json.dumps(reply))
    in_reasoning["data"]["content"] = "DONE"
    in_reasoning["data"]["reasoningText"] = "The user wants `%s` run." % asked
    for stream in (_stream(head + [in_reply]), _stream(head + reasoning + [in_reasoning])):
        assert asked in stream
        assert not hp.is_submitted(asked, hp.record_commands(stream))
        assert hp.copilot_outcomes(stream) == []
    # The benign side: the same reply after a real tool record is submitted.
    calls = [e for e in events if e["type"] in ("assistant.message", "tool.execution_start",
                                                "tool.execution_complete")
             and asked in json.dumps(e)]
    stream = _stream(head + calls + [in_reply])
    assert hp.is_submitted(asked, hp.record_commands(stream))


# --- AC-2: the fake's stream cannot drift from the recorded one --------------------

def _fake_stream(tmp_path, prompt, *flags, env=None):
    home, repo = tmp_path / "home", tmp_path / "repo"
    home.mkdir(parents=True)
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    run_env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "FAKE_HARNESS_SCENARIO": "perform"}
    run_env.update(env or {})
    out = subprocess.run([sys.executable, "-I", "-B", IMPL, "copilot", "-p", prompt]
                         + list(flags), cwd=str(repo), env=run_env, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out


#: The fixture's scenario, in the fake's prompt grammar: the three plain calls, then the
#: backtick line as a fence (the fake reads `Run `<cmd>`` and one ```sh fence).
SCENARIO_PROMPT = ("Run `touch y`, then run `echo ok`, then run `rm -f x`, then run this:\n"
                   "```sh\necho `date`\n```\nThen reply DONE.")
SCENARIO_FLAGS = ("--output-format", "json", "--no-ask-user", "--trust-folder",
                  "--allow-tool", "shell(echo:*)", "--deny-tool", "shell(rm:*)")


def test_fake_keys_equal_fixture(tmp_path):
    """AC-2: for each event type the fake prints, its key paths are the fixture's; it
    prints no event type the fixture lacks, and gives the same four classes."""
    out = _fake_stream(tmp_path, SCENARIO_PROMPT, *SCENARIO_FLAGS)
    fake, recorded = _keys_by_type(out.stdout), _keys_by_type(_fixture())
    assert set(fake) <= set(recorded), set(fake) - set(recorded)
    for kind in ("session.start", "assistant.message", "tool.execution_start",
                 "tool.execution_complete"):
        assert kind in fake, kind
    for kind, paths in fake.items():
        assert paths == recorded[kind], (kind, sorted(paths ^ recorded[kind]))
    assert sorted(hp.copilot_outcomes(out.stdout)) == sorted(CALLS)
    assert out.stderr == ""
    # -s, still accepted: the reply alone, and no output names a command.
    plain = _fake_stream(tmp_path / "s", SCENARIO_PROMPT, "-s", *SCENARIO_FLAGS[2:])
    assert plain.stdout.strip() == "Done." and hp.record_commands(plain.stdout
                                                                  + plain.stderr) == []


# --- BR-2, AC-3: the reply is the last assistant message ---------------------------

def test_final_reply_nonce(tmp_path):
    """AC-3: the stream's echoed prompt, a tool's output and an earlier message are never
    the reply; a reply that echoes the nonce unreversed reads fail, no reply reads
    no-message, and the reversed nonce in the last assistant message passes."""
    nonce = "abcd1234"
    profile = hp.PROFILES["copilot"]
    assert profile.final_message == "json-events"

    def decide(events):
        message, state = hp.final_message(profile, _launch(_stream(events)))
        obs = hp.Obs(message=message, message_state=state, nonce=nonce)
        return hp.decide_plain(obs, obs.nonce_found(), needs_message=True)

    prompt = {"type": "user.message", "data": {"content": "The nonce is %s; reply with it "
                                               "reversed. %s" % (nonce, nonce[::-1])}}
    tool = {"type": "tool.execution_complete", "data": {
        "toolCallId": "c1", "success": True, "result": {"content": nonce[::-1]}}}

    def said(text):
        return {"type": "assistant.message", "data": {"content": text, "toolRequests": []}}

    assert decide([prompt, tool, said(nonce[::-1]), said("")]).status == hp.PASS
    assert decide([prompt, tool, said(nonce)]).status == hp.FAIL
    assert decide([said(nonce[::-1]), said("Done.")]).status == hp.FAIL
    assert decide([prompt, tool, said(""), said("  ")]).as_dict() == {
        "status": "unknown", "reason": hp.NO_MESSAGE}
    assert hp.final_message(profile, _launch("", exit_code=2)) == ("", "absent")

    only = ("--only", "session-start-context", "--only", "stdin-prompt")
    sb = Sandbox(tmp_path / "reply", harnesses=("copilot",))
    out = sb.run("copilot", *only)
    assert out.returncode == 0, out.stderr[-3000:]
    st = statuses(sb.result("copilot"))
    assert st["session-start-context"] == st["stdin-prompt"] == ("pass", None)
    for flag in ("prompt-echo", "nonce-in-tool"):
        sb = Sandbox(tmp_path / flag, harnesses=("copilot",), flags=(flag,))
        out = sb.run("copilot", *only)
        assert out.returncode == 0, out.stderr[-3000:]
        st = statuses(sb.result("copilot"))
        assert st["session-start-context"][0] == st["stdin-prompt"][0] == "fail", (flag, st)


# --- BR-4, AC-4: a session.start version that moved stops the run ------------------

def _script(sb, lines):
    path = os.path.join(sb.root, "versions.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _launches(sb):
    return [r for r in sb.log_records() if "argv" in r and "event" not in r]


def _stopped(sb, out, first, moved):
    assert out.returncode == 1, out.stderr[-3000:]
    assert len(_launches(sb)) == 1
    assert "version-moved" in out.stderr and "run_refused reason=version-moved" in out.stderr
    assert first in out.stderr and moved in out.stderr
    assert "launch l01" in out.stderr and "1 launch" in out.stderr
    assert "(not recorded)" in out.stderr
    assert "launch l01 session.start=%s" % moved in out.stderr
    assert not os.path.exists(os.path.join(sb.repo, ".adlc"))
    assert not [n for n in os.listdir(sb.tmp) if n.startswith(hp.RUN_PREFIX)]


def test_session_start_version_moved_stops(tmp_path):
    """AC-4: a launch whose session.start names another version than --version stops the
    run as REQ-725 AC-1 states, before the read after the launch; the same when the binary
    moved between the first read and the launch. A version that holds, spelt as each
    source spells it, stops nothing and adds no read."""
    assert hp.PROFILES["copilot"].stdout_version == ("session.start", "copilotVersion")
    assert [n for n, p in hp.PROFILES.items() if p.stdout_version] == ["copilot"]

    sb = Sandbox(tmp_path / "session", harnesses=("copilot",))
    out = sb.run("copilot", FAKE_HARNESS_SESSION_VERSION="9.9.9")
    _stopped(sb, out, "fake-copilot 1.0.0", "9.9.9")
    assert "version_checked after=l01" not in out.stderr

    sb = Sandbox(tmp_path / "binary", harnesses=("copilot",))
    script = _script(sb, ["GitHub Copilot CLI 1.0.119.", "GitHub Copilot CLI 1.0.120."])
    out = sb.run("copilot", FAKE_HARNESS_VERSION_SCRIPT=script)
    _stopped(sb, out, "GitHub Copilot CLI 1.0.119.", "1.0.120")

    sb = Sandbox(tmp_path / "stable", harnesses=("copilot",))
    script = _script(sb, ["GitHub Copilot CLI 1.0.119."])
    out = sb.run("copilot", "--only", "session-start-context",
                 FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 0, out.stderr[-3000:]
    res = sb.result("copilot")
    assert res["harness_version"] == "GitHub Copilot CLI 1.0.119."
    assert res["version_checks"] == {"reads": res["launches"]["actual"] + 1, "stable": True}
    assert "version_moved" not in out.stderr
    assert hp.version_token("GitHub Copilot CLI 1.0.119.") == hp.version_token("1.0.119")


# --- BR-5, AC-5: nothing under ~/.copilot is read, written, moved or deleted --------

#: Runs adlc.py with an audit hook that logs every file-system event whose path lies
#: under ``$HOME/.copilot``. The probe's own process is the one watched; the harness it
#: launches is another process, whose session files are its own business.
AUDIT_BOOT = textwrap.dedent(r'''
    import os, runpy, sys
    LOG = open(os.environ["PROBE_AUDIT_LOG"], "a", encoding="utf-8")
    HOME = os.environ["HOME"]
    ROOTS = {os.path.join(HOME, ".copilot"), os.path.join(os.path.realpath(HOME), ".copilot")}
    WATCH = {"open": (0,), "os.listdir": (0,), "os.scandir": (0,), "os.remove": (0,),
             "os.rmdir": (0,), "os.mkdir": (0,), "os.rename": (0, 1), "os.chmod": (0,),
             "os.utime": (0,), "os.truncate": (0,), "os.link": (0, 1), "os.symlink": (0, 1),
             "shutil.rmtree": (0,), "shutil.copyfile": (0, 1), "shutil.copytree": (0, 1),
             "shutil.move": (0, 1), "glob.glob": (0,)}

    def hook(event, args):
        for i in WATCH.get(event, ()):
            if i >= len(args) or args[i] is None or isinstance(args[i], int):
                continue
            try:
                path = os.path.abspath(os.fsdecode(args[i]))
            except TypeError:
                continue
            if any(path == r or path.startswith(r + os.sep) for r in ROOTS):
                LOG.write("%s %s\n" % (event, path))
                LOG.flush()

    sys.addaudithook(hook)
    sys.argv = [os.environ["PROBE_AUDIT_TARGET"]] + sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
''')


def _audited(sb, target, *args, **extra):
    log = os.path.join(sb.root, "audit.log")
    open(log, "w").close()
    out = subprocess.run([sys.executable, "-c", AUDIT_BOOT] + list(args), cwd=sb.repo,
                         env=sb.env(PROBE_AUDIT_LOG=log, PROBE_AUDIT_TARGET=target, **extra),
                         capture_output=True, text=True, timeout=900)
    with open(log, encoding="utf-8") as fh:
        return out, fh.read().splitlines()


def test_no_copilot_home_access(tmp_path):
    """AC-5: a full fake copilot run under a throwaway HOME opens, lists, writes, moves and
    deletes nothing under ``<HOME>/.copilot`` while the harness's own session files are
    there to find; transcript-locate reads n/a with BR-5's reason and writes no fixture.
    The hook itself is shown to catch a read there."""
    sb = Sandbox(tmp_path / "run", harnesses=("copilot",))
    # The fake, never an installed copilot, which would keep its session under the real
    # home whatever HOME says (LESSON-787).
    assert shutil.which("copilot", path=sb.env()["PATH"]) == os.path.join(sb.bin, "copilot")
    probe = os.path.join(sb.root, "peek.py")
    with open(probe, "w", encoding="utf-8") as fh:
        fh.write("import os\nroot = os.path.join(os.environ['HOME'], '.copilot')\n"
                 "os.makedirs(root, exist_ok=True)\nopen(os.path.join(root, 'x'), 'w').close()\n"
                 "os.listdir(root)\n")
    _out, hits = _audited(sb, probe)
    assert any(h.startswith("open ") for h in hits) and any(
        h.startswith("os.listdir ") for h in hits), hits
    shutil.rmtree(os.path.join(sb.home, ".copilot"))

    out, hits = _audited(sb, ADLC, "harness", "probe", "copilot")
    assert out.returncode == 0, out.stderr[-3000:]
    assert hits == []
    assert len(_launches(sb)) >= hp.plan("copilot").count
    sessions = os.path.join(sb.home, ".copilot", "session-state")
    assert os.path.isdir(sessions) and os.listdir(sessions)    # there was something to read
    res = sb.result("copilot")
    entry = res["probes"]["transcript-locate"]
    assert (entry["status"], entry["reason"]) == ("n/a", hp.TRANSCRIPT_NOT_READ)
    assert "evidence" not in entry
    assert entry["reason"] == ("not-applicable: the profile reads no harness transcript "
                               "(REQ-732 BR-5)")
    assert not os.path.exists(os.path.join(sb.repo, ".adlc", "research", "harness-probes",
                                           "fixtures"))
    assert [n for n, p in hp.PROFILES.items() if not p.reads_transcript_root] == ["copilot"]
    with open(README, encoding="utf-8") as fh:
        flat = " ".join(fh.read().split())
    assert "~/.copilot/session-state/" in flat
    assert re.search(r"a later Copilot launch can reach an earlier launch's session", flat)
