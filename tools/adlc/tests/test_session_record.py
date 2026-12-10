"""REQ-738: the session-record reader (``session_record.py``) and its adapter declaration.

The reader is exercised over a sandbox ``HOME`` against the shipped Codex declaration: the
benign cases first (a match, a record that appears late, a record whose later lines are
garbage), then one case per condition that makes a read ``version-unconfirmed`` (BR-3, BR-6),
each checking that the read wrote nothing and left every record byte-identical. The loader
cases refuse each malformed ``exec.session_record`` naming the key (BR-1). No test launches a
harness.
"""
import calendar
import contextlib
import errno
import json
import os
import re
import time

import pytest

import exec_adapter as ea
import harness_adapter as ha
import session_record as srec

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CODEX_YML = os.path.join(TOOLKIT, "harness", "codex.yml")
SPRINT_EXEC = os.path.join(TOOLKIT, "tools", "adlc", "sprint_exec.py")
SID = "01a24c76-ebb1-79d1-991f-bb7ba549de6d"
CHECKED = "codex-cli 0.166.0"


@pytest.fixture
def spec():
    return ea.load("codex", TOOLKIT).session_record


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return str(path)


def day_dir(home, instant=None):
    return os.path.join(home, ".codex", "sessions",
                        time.strftime("%Y/%m/%d", time.localtime(instant or time.time())))


def first_line(sid=SID, version="0.166.0", kind="session_meta"):
    payload = {"session_id": sid, "id": sid, "originator": "codex_exec"}
    if version is not None:
        payload["cli_version"] = version
    return json.dumps({"timestamp": "2026-12-06T17:46:32.653Z", "type": kind,
                       "payload": payload})


def write(home, body=None, sid=SID, stamp="2026-12-06T17-46-32", directory=None):
    """A rollout for ``sid`` in today's local dated directory; ``body`` is its whole text."""
    directory = directory or day_dir(home)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "rollout-%s-%s.jsonl" % (stamp, sid))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(first_line(sid) + '\n{"type":"event_msg"}\n' if body is None else body)
    return path


def snapshot(root):
    """Every file and link under ``root``: its bytes (or target) and modification time."""
    out = {}
    for directory, dirs, names in os.walk(root):
        for name in dirs + names:
            path = os.path.join(directory, name)
            if os.path.islink(path):
                out[path] = ("link", os.readlink(path))
            elif os.path.isfile(path):
                with open(path, "rb") as fh:
                    out[path] = (fh.read(), os.stat(path).st_mtime)
    return out


def check(spec, home, sid=SID, started=None, checked=CHECKED, **kw):
    """The read, with the wait cut to nothing unless a case asks for one."""
    kw.setdefault("wait", 0)
    return srec.check(spec, sid, time.time() - 5 if started is None else started, checked,
                      home, **kw)


# ---------------------------------------------------------------------------- benign (BR-7)
def test_a_matching_record_is_a_match(spec, home):
    """AC-1: the version the record names, formatted through ``reported_as``, equals the one
    the gate read: a match, with the version and a ``~``-relative record path."""
    path = write(home)
    before = snapshot(home)
    read = check(spec, home)
    assert read["result"] == srec.MATCH and read["reason"] is None, read
    assert read["version"] == "0.166.0"
    assert read["record"] == "~" + path[len(home):] and home not in read["record"]
    assert snapshot(home) == before


def test_a_late_record_is_read(spec, home):
    """AC-1: a record absent at the first look and present within the wait is a match. The
    clock and the sleep are injected, so the case takes no real time."""
    now = [time.time()]
    written = []

    def sleep(seconds):
        now[0] += seconds
        if now[0] - start >= 1.0 and not written:
            written.append(write(home))
    start = now[0]
    read = srec.check(spec, SID, start - 5, CHECKED, home, wait=srec.SESSION_RECORD_WAIT_S,
                      clock=lambda: now[0], sleep=sleep)
    assert written and read["result"] == srec.MATCH, read
    # Past the wait it reads absent, and the reason names the bound.
    now[0] = time.time()
    read = srec.check(spec, "f" + SID[1:], now[0] - 5, CHECKED, home, wait=2.0,
                      clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    assert read["result"] == srec.UNCONFIRMED and "within 2s" in read["reason"], read


def test_later_lines_are_not_read(spec, home):
    """AC-1, BR-7: a second line that is garbage, or longer than the cap, changes nothing."""
    write(home, first_line() + "\n\x00not json at all {\n")
    assert check(spec, home)["result"] == srec.MATCH
    write(home, first_line() + "\n" + "x" * (srec.SESSION_RECORD_READ_CAP + 10) + "\n")
    assert check(spec, home)["result"] == srec.MATCH


def test_a_moved_version_is_named(spec, home):
    """BR-5 at the reader: another version is ``version-moved``, naming both."""
    write(home, first_line(version="0.174.0") + "\n")
    read = check(spec, home)
    assert read["result"] == srec.MOVED and read["version"] == "0.174.0", read
    assert "codex-cli 0.174.0" in read["reason"] and CHECKED in read["reason"]


# ------------------------------------------------------------------ unconfirmed (BR-3, BR-6)
def _two_files(home):
    write(home)
    write(home, stamp="2026-12-06T17-50-00")


def _linked_file(home):
    target = write(home, sid="other")
    os.symlink(target, os.path.join(day_dir(home), "rollout-2026-12-06T17-46-32-%s.jsonl" % SID))


def _linked_directory(home):
    outside = os.path.join(os.path.dirname(home), "outside")
    write(home, directory=outside)
    day = day_dir(home)
    os.makedirs(os.path.dirname(day), exist_ok=True)
    os.symlink(outside, day)


def _old_record(home):
    path = write(home)
    os.utime(path, (time.time() - 60, time.time() - 60))


UNCONFIRMED = [
    ("no session id", None, None, {}, "reported no session id"),
    ("an id outside the charset", lambda h: write(h, sid="x"), "../x", {}, "is not one the engine"),
    ("an id with a trailing newline", lambda h: write(h), SID + "\n", {}, "is not one the engine"),
    ("no record", None, SID, {}, "no session record for session"),
    ("two records", _two_files, SID, {}, "2 session records match"),
    ("a linked record", _linked_file, SID, {}, "is a symbolic link"),
    # A dated directory linked out of the root is never listed, so its record is not found.
    ("a linked dated directory", _linked_directory, SID, {}, "no session record for session"),
    ("a record older than the launch", _old_record, SID, {"started": "now"},
     "before the launch started"),
    ("a first line over the cap",
     lambda h: write(h, "x" * (srec.SESSION_RECORD_READ_CAP + 1) + "\n"), SID, {},
     "longer than"),
    ("an empty record", lambda h: write(h, ""), SID, {}, "is empty"),
    ("a first line that is not JSON", lambda h: write(h, "{oops\n"), SID, {}, "is not JSON"),
    ("a first line that is not an object", lambda h: write(h, "[1]\n"), SID, {},
     "not a JSON object"),
    ("another type", lambda h: write(h, first_line(kind="turn_context") + "\n"), SID, {},
     "not a session_meta record"),
    ("another id", lambda h: write(h, first_line(sid="11111111-2222") + "\n"), SID, {},
     "names another session"),
    ("no cli_version", lambda h: write(h, first_line(version=None) + "\n"), SID, {},
     "has no payload.cli_version"),
    ("a version that is not one", lambda h: write(h, first_line(version="0.1\u001b[2J") + "\n"),
     SID, {}, "is not a version string"),
    ("a version with a trailing newline", lambda h: write(h, first_line(version="0.166.0\n") + "\n"),
     SID, {}, "is not a version string"),
    ("an unread checked version", lambda h: write(h), SID, {"checked": "unknown"},
     "read no version"),
    ("no checked version", lambda h: write(h), SID, {"checked": None}, "read no version"),
]


@pytest.mark.parametrize("make,sid,kw,reason", [row[1:] for row in UNCONFIRMED],
                         ids=[row[0] for row in UNCONFIRMED])
def test_unbound_records_are_unconfirmed(spec, home, make, sid, kw, reason):
    """AC-3: each condition is ``version-unconfirmed``, never a match, with the condition
    named; the read writes nothing and every record stays byte-identical."""
    if make:
        make(home)
    kw = dict(kw)
    if "started" in kw:
        kw["started"] = time.time()
    before = snapshot(os.path.dirname(home))
    read = check(spec, home, sid=sid, **kw)
    assert read["result"] == srec.UNCONFIRMED, read
    assert reason in read["reason"], read
    assert home not in read["reason"], read["reason"]
    assert snapshot(os.path.dirname(home)) == before


def test_no_home_is_unconfirmed(spec, home):
    write(home)
    read = srec.check(spec, SID, time.time() - 5, CHECKED, None, wait=0)
    assert read["result"] == srec.UNCONFIRMED and "HOME is not set" in read["reason"]


def test_every_zones_date_is_searched(spec):
    """ADR-5: the dated directories are the instant's local date and every date it has in some
    time zone, UTC-12 to UTC+14, so a harness in another zone than the engine is found."""
    noon = calendar.timegm((2026, 12, 6, 12, 0, 0, 0, 0, 0))
    found = srec.dated_dirs(spec, "/r", [noon])
    for day in ("2026/12/05", "2026/12/06", "2026/12/07"):
        assert "/r/" + day in found, found
    assert len(found) == len(set(found)) <= 4
    assert srec.dated_dirs(spec, "/r", [noon, noon]) == found


def test_a_session_created_earlier_is_found_by_its_first_day(spec, home):
    """ADR-4: a resume appends to the file filed on the session's first day, which is searched
    when the creating launch's start is given; the floor is still the resume's own start."""
    created = time.time() - 3 * 86400
    path = write(home, directory=day_dir(home, created))
    assert check(spec, home)["result"] == srec.UNCONFIRMED
    read = check(spec, home, created=created)
    assert read["result"] == srec.MATCH, read
    os.utime(path, (created, created))
    read = check(spec, home, created=created, started=time.time() - 60)
    assert read["result"] == srec.UNCONFIRMED and "before the launch started" in read["reason"]


def test_a_first_line_being_written_is_read_again(spec, home):
    """ADR-6: a record whose first line is not yet complete within the wait is read again."""
    path = write(home, first_line()[:40])
    now = [time.time()]

    def sleep(seconds):
        now[0] += seconds
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(first_line() + "\n")
    read = srec.check(spec, SID, now[0] - 5, CHECKED, home, wait=2.0, clock=lambda: now[0],
                      sleep=sleep)
    assert read["result"] == srec.MATCH, read
    write(home, first_line()[:40])
    read = check(spec, home)
    assert read["result"] == srec.UNCONFIRMED and "is not complete" in read["reason"], read


def test_a_deeply_nested_first_line_is_unconfirmed(spec, home):
    """A first line nested past the parser's depth is not JSON the reader can use, never a
    crash of the supervisor that reads it."""
    write(home, '{"a":' * 20000 + "1" + "}" * 20000 + "\n")
    read = check(spec, home)
    assert read["result"] == srec.UNCONFIRMED and "is not JSON" in read["reason"], read


# ----------------------------------------------------------------------- the loader (BR-1)
def _with_block(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


BAD_BLOCKS = [
    ("an unknown key", "    reported_as: \"codex-cli {version}\"\n",
     "    reported_as: \"codex-cli {version}\"\n    extra: 1\n", "extra"),
    ("a missing key", "    record_type: session_meta\n", "", "record_type"),
    ("a root outside $HOME", "    root: $HOME/.codex/sessions\n", "    root: /var/sessions\n",
     "root"),
    ("a root climbing out", "    root: $HOME/.codex/sessions\n", "    root: $HOME/../x\n",
     "root"),
    ("a root with an empty segment", "    root: $HOME/.codex/sessions\n",
     "    root: $HOME//etc\n", "root"),
    ("a root with a dot segment", "    root: $HOME/.codex/sessions\n",
     "    root: $HOME/./x\n", "root"),
    ("a root with a variable", "    root: $HOME/.codex/sessions\n",
     "    root: $HOME/$CODEX_HOME/x\n", "root"),
    ("dirs with a dash", "    dirs: \"%Y/%m/%d\"\n", "    dirs: \"%Y-%m\"\n", "dirs"),
    ("dirs with an hour", "    dirs: \"%Y/%m/%d\"\n", "    dirs: \"%Y/%H\"\n", "dirs"),
    ("a name without the id", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"rollout-*.jsonl\"\n", "name"),
    ("a name with two ids", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"{session_id}-{session_id}.jsonl\"\n", "name"),
    ("a name with two stars", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"rollout-*-*-{session_id}.jsonl\"\n", "name"),
    ("a name with a slash", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"x/rollout-*-{session_id}.jsonl\"\n", "name"),
    ("a name with a bracket", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"rollout-[0-9]-{session_id}.jsonl\"\n", "name"),
    ("a name with a question mark", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"rollout-?-{session_id}.jsonl\"\n", "name"),
    ("a name with another placeholder", "    name: \"rollout-*-{session_id}.jsonl\"\n",
     "    name: \"rollout-{date}-{session_id}.jsonl\"\n", "name"),
    ("reported_as without the version", "    reported_as: \"codex-cli {version}\"\n",
     "    reported_as: \"codex-cli\"\n", "reported_as"),
    ("reported_as with another placeholder", "    reported_as: \"codex-cli {version}\"\n",
     "    reported_as: \"{binary} {version}\"\n", "reported_as"),
    ("a key path with an empty segment", "    id_key: payload.id\n",
     "    id_key: payload..id\n", "id_key"),
    ("an empty key path", "    version_key: payload.cli_version\n", "    version_key: \"\"\n",
     "version_key"),
    ("a record type with a space", "    record_type: session_meta\n",
     "    record_type: \"session meta\"\n", "record_type"),
]


@pytest.mark.parametrize("old,new,key", [row[1:] for row in BAD_BLOCKS],
                         ids=[row[0] for row in BAD_BLOCKS])
def test_the_loader_refuses_a_malformed_block(tmp_path, old, new, key):
    """AC-6: each malformed ``exec.session_record`` is refused, naming the key."""
    with open(CODEX_YML, encoding="utf-8") as fh:
        text = fh.read()
    bad = tmp_path / "codex.yml"
    bad.write_text(_with_block(text, old, new))
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(str(bad), toolkit=TOOLKIT)
    assert exc.value.field.startswith("exec.session_record"), str(exc.value)
    assert key in str(exc.value), str(exc.value)


def test_the_loader_accepts_codex_and_a_block_is_optional(tmp_path):
    """AC-6: the shipped declaration loads, holds the measured values, and an adapter without
    the block loads with none."""
    block = ea.load("codex", TOOLKIT).session_record
    assert block == {"root": "$HOME/.codex/sessions", "dirs": "%Y/%m/%d",
                     "name": "rollout-*-{session_id}.jsonl", "record_type": "session_meta",
                     "id_key": "payload.id", "version_key": "payload.cli_version",
                     "reported_as": "codex-cli {version}"}
    assert ea.load("claude", TOOLKIT).session_record is None


def test_only_codex_copilot_and_antigravity_declare_a_session_record():
    """AC-6, BR-1: the declaration is Codex's, since REQ-662 stage 2 Copilot's in its own
    layout (ADR-12), and since stage 3 Antigravity's (ADR-25); the engine names no harness for
    it."""
    harness = os.path.join(TOOLKIT, "harness")
    declaring = []
    for name in sorted(os.listdir(harness)):
        if name.endswith(".yml"):
            with open(os.path.join(harness, name), encoding="utf-8") as fh:
                if re.search(r"^\s+session_record:", fh.read(), re.M):
                    declaring.append(name)
    assert declaring == ["antigravity.yml", "codex.yml", "copilot.yml"]
    assert ea.load("copilot", TOOLKIT).session_record == COPILOT_LAYOUT
    assert ea.load("antigravity", TOOLKIT).session_record["format"] == "log-lines"
    with open(SPRINT_EXEC, encoding="utf-8") as fh:
        source = fh.read()
    assert not re.search(r"""["'](codex|copilot|antigravity|agy)["']""", source)


# ------------------------------------- the per-session directory layout (REQ-662 ADR-12)
#: Copilot's layout: each session in its own directory under the root, with no dated
#: directory, `$HOME/.copilot/session-state/<session id>/events.jsonl`.
COPILOT_SID = "5b6c1e2a-7f3d-4c8e-9a01-23456789abcd"
COPILOT_CHECKED = "GitHub Copilot CLI 1.0.119."
COPILOT_LAYOUT = {"root": "$HOME/.copilot/session-state", "dirs": "",
                  "name": "{session_id}/events.jsonl", "record_type": "session.start",
                  "id_key": "data.sessionId", "version_key": "data.copilotVersion",
                  "reported_as": "GitHub Copilot CLI {version}."}
CODEX_LAYOUT_LINES = {
    "root": "    root: $HOME/.codex/sessions\n",
    "dirs": "    dirs: \"%Y/%m/%d\"\n",
    "name": "    name: \"rollout-*-{session_id}.jsonl\"\n",
    "record_type": "    record_type: session_meta\n",
    "id_key": "    id_key: payload.id\n",
    "version_key": "    version_key: payload.cli_version\n",
    "reported_as": "    reported_as: \"codex-cli {version}\"\n",
}


def _layout_text(**values):
    """codex.yml with its ``session_record`` lines replaced by ``values`` (JSON-quoted)."""
    with open(CODEX_YML, encoding="utf-8") as fh:
        text = fh.read()
    for key, value in values.items():
        text = _with_block(text, CODEX_LAYOUT_LINES[key], "    %s: %s\n" % (key, json.dumps(value)
                                                                         if isinstance(value, str)
                                                                         else value))
    return text


def _load_layout(tmp_path, **values):
    path = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    path.mkdir()
    (path / "codex.yml").write_text(_layout_text(**values))
    return ha.load_adapter(str(path / "codex.yml"), toolkit=TOOLKIT)


def test_per_session_directory_layout_loads_and_its_bad_spellings_refuse(tmp_path):
    """REQ-662 BR-11, ADR-12, TASK-341 AC-5: `name` may hold one `/` with `{session_id}` in the
    directory part, and `dirs` may be empty, so Copilot's layout loads; a name with two `/`, a
    `..`, `.` or empty segment, `{session_id}` absent or after the `/`, and a `dirs` that is not
    a string are refused naming the key. Codex's flat, dated layout reads as before."""
    loaded = _load_layout(tmp_path, **COPILOT_LAYOUT)
    assert loaded["exec"]["session_record"] == COPILOT_LAYOUT
    assert srec.layout(COPILOT_LAYOUT) == ("{session_id}", "events.jsonl")
    # A per-session directory may also carry literal text and the one `*`, and an empty dirs
    # may hold a flat name.
    for name in ("session-{session_id}/events.jsonl", "*{session_id}/events.jsonl",
                 "{session_id}/events-*.jsonl"):
        assert _load_layout(tmp_path, dirs="", name=name)["exec"]["session_record"]["name"] \
            == name
    assert _load_layout(tmp_path, dirs="", name="rollout-*-{session_id}.jsonl")
    # Codex's layout is unchanged: dated directories, a file name with no directory part.
    codex = ea.load("codex", TOOLKIT).session_record
    assert srec.layout(codex) == ("", "rollout-*-{session_id}.jsonl")
    bad = [
        ({"name": "{session_id}/x/events.jsonl"}, "name", "holds 2 `/`"),
        ({"name": "{session_id}/../events.jsonl"}, "name", "holds 2 `/`"),
        ({"name": "{session_id}/.."}, "name", "`..` segment"),
        ({"name": "../{session_id}"}, "name", "`..` segment"),
        ({"name": "{session_id}/."}, "name", "`..` segment"),
        ({"name": "{session_id}/"}, "name", "empty"),
        ({"name": "/{session_id}"}, "name", "empty"),
        ({"name": "sessions/events.jsonl"}, "name", "must hold {session_id} once"),
        ({"name": "x/{session_id}.jsonl"}, "name", "with {session_id} after it"),
        ({"name": "{session_id}/{session_id}.jsonl"}, "name", "must hold {session_id} once"),
        ({"name": "*{session_id}/*.jsonl"}, "name", "at most one `*`"),
        ({"name": "{session_id}\\events.jsonl"}, "name", "must hold {session_id} once"),
        ({"dirs": 2026}, "dirs", "must be a string"),
        ({"dirs": "/"}, "dirs", "must be empty or a strftime pattern"),
    ]
    for values, key, reason in bad:
        with pytest.raises(ha.AdapterError) as exc:
            _load_layout(tmp_path, **dict(COPILOT_LAYOUT, **values))
        assert exc.value.field == "exec.session_record." + key, (values, str(exc.value))
        assert reason in str(exc.value), (values, str(exc.value))


def copilot_write(home, body=None, sid=COPILOT_SID, version="1.0.119", directory=None):
    """A Copilot ``events.jsonl`` for ``sid`` in its own session directory under the root."""
    directory = directory or os.path.join(home, ".copilot", "session-state", sid)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "events.jsonl")
    line = json.dumps({"type": "session.start", "data": {"sessionId": sid,
                                                         "copilotVersion": version}})
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(line + '\n{"type":"assistant.message"}\n' if body is None else body)
    return path


def copilot_check(home, sid=COPILOT_SID, checked=COPILOT_CHECKED, **kw):
    kw.setdefault("wait", 0)
    return srec.check(COPILOT_LAYOUT, sid, time.time() - 5, checked, home, **kw)


def test_a_per_session_directory_record_is_read_and_bound(home):
    """REQ-662 ADR-12 at the reader: the record is the declared file in the session's own
    directory, found with no dated directory, read like any other (a match, a moved version);
    the read writes nothing."""
    path = copilot_write(home)
    before = snapshot(home)
    read = copilot_check(home)
    assert read["result"] == srec.MATCH and read["reason"] is None, read
    assert read["version"] == "1.0.119"
    assert read["record"] == "~/.copilot/session-state/%s/events.jsonl" % COPILOT_SID
    assert read["record"] == "~" + path[len(home):]
    assert snapshot(home) == before
    # The drift the pin exists to catch: a session on the downloaded newer version.
    copilot_write(home, version="1.0.120")
    read = copilot_check(home)
    assert read["result"] == srec.MOVED and "GitHub Copilot CLI 1.0.120." in read["reason"]
    # A resume's earlier creating launch adds no directory to look in.
    assert srec.dated_dirs(COPILOT_LAYOUT, "/r", [time.time(), time.time() - 86400 * 3]) == ["/r"]


def _other_session(home):
    copilot_write(home, sid="0f0f0f0f-1111-2222-3333-444444444444")


def _flat_file(home):
    """The file the name gives, but in the root, not in the session's directory."""
    copilot_write(home, directory=os.path.join(home, ".copilot", "session-state"))


def _linked_session_directory(home):
    outside = os.path.join(os.path.dirname(home), "outside")
    copilot_write(home, directory=outside)
    root = os.path.join(home, ".copilot", "session-state")
    os.makedirs(root, exist_ok=True)
    os.symlink(outside, os.path.join(root, COPILOT_SID))


def _linked_events(home):
    target = copilot_write(home, sid="0f0f0f0f-1111-2222-3333-444444444444")
    session = os.path.join(home, ".copilot", "session-state", COPILOT_SID)
    os.makedirs(session)
    os.symlink(target, os.path.join(session, "events.jsonl"))


def _session_file_not_directory(home):
    root = os.path.join(home, ".copilot", "session-state")
    os.makedirs(root)
    with open(os.path.join(root, COPILOT_SID), "w", encoding="utf-8") as fh:
        fh.write("{}\n")


PER_SESSION_UNCONFIRMED = [
    ("another session's directory", _other_session, "no session record for session"),
    ("the file in the root", _flat_file, "no session record for session"),
    # A session directory linked out of the root is never listed, so its record is not found.
    ("a linked session directory", _linked_session_directory, "no session record for session"),
    ("a linked record", _linked_events, "is a symbolic link"),
    ("a file named for the session", _session_file_not_directory,
     "no session record for session"),
]


@pytest.mark.parametrize("make,reason", [row[1:] for row in PER_SESSION_UNCONFIRMED],
                         ids=[row[0] for row in PER_SESSION_UNCONFIRMED])
def test_a_per_session_record_it_cannot_bind_is_unconfirmed(home, make, reason):
    """REQ-662 ADR-12, REQ-738 BR-3 under the per-session layout: a record in another session's
    directory, outside a session directory, behind a linked session directory or a linked
    file is `version-unconfirmed`, naming the condition, and the read writes nothing."""
    make(home)
    before = snapshot(os.path.dirname(home))
    read = copilot_check(home)
    assert read["result"] == srec.UNCONFIRMED, read
    assert reason in read["reason"], read
    assert home not in read["reason"], read["reason"]
    assert snapshot(os.path.dirname(home)) == before


# ------------------------------------------------------ the log-lines form (REQ-662 ADR-25)
#: ADR-25's declaration: `agy` writes a log per launch under the root, named for no session, so
#: the file is bound by its content behind the glog header. A launch names its conversation on
#: one line and a resume on another (ADR-32, the recorded run's `resume-session-version` row).
RESUME_LINE = "Print mode: resuming conversation {session_id}"
LOG_LINES_SPEC = {"root": "$HOME/.gemini/antigravity-cli/log", "dirs": "", "name": "cli-*.log",
                  "format": "log-lines",
                  "id_lines": ["Created conversation {session_id} ", RESUME_LINE],
                  "version_line": "Language server version: ", "line_header": "glog",
                  "reported_as": "{version}"}


def _load_record(tmp_path, spec):
    """codex.yml with its whole ``session_record`` block replaced by ``spec`` (None drops
    nothing; a key whose value is None is left out), loaded through the real loader."""
    with open(CODEX_YML, encoding="utf-8") as fh:
        text = fh.read()
    old = "".join(CODEX_LAYOUT_LINES[key] for key in srec.KEYS)
    lines = "".join("    %s: %s\n" % (key, json.dumps(value)) for key, value in spec.items()
                    if value is not None)
    path = tmp_path / ("r%d" % len(list(tmp_path.glob("r*"))))
    path.mkdir()
    (path / "codex.yml").write_text(_with_block(text, old, lines))
    return ha.load_adapter(str(path / "codex.yml"), toolkit=TOOLKIT)


def _record_refused(tmp_path, spec):
    with pytest.raises(ha.AdapterError) as exc:
        _load_record(tmp_path, spec)
    return exc.value


def test_log_lines_form_loads_and_its_bad_spellings_refuse(tmp_path):
    """REQ-662 BR-11, ADR-25, TASK-348 AC-5: `format` is `json-first-line` (the default, which
    Codex's and Copilot's blocks keep by leaving it out) or `log-lines`. ADR-25's declaration
    loads; under `log-lines` the JSON first line's keys, a `{session_id}` in `name`, an
    `id_lines` entry without `{session_id}` and every other malformed spelling are refused,
    naming the key, through the loader. `root`, `dirs` and `reported_as` keep their rules."""
    loaded = _load_record(tmp_path, LOG_LINES_SPEC)["exec"]["session_record"]
    assert loaded == LOG_LINES_SPEC
    assert srec.format_of(loaded) == srec.LOG_LINES
    assert set(srec.LOG_LINES_KEYS) == set(LOG_LINES_SPEC)
    # Codex and Copilot read as before: no `format`, so json-first-line.
    for harness in ("codex", "copilot"):
        spec = ea.load(harness, TOOLKIT).session_record
        assert "format" not in spec and srec.format_of(spec) == srec.JSON_FIRST_LINE
        assert set(spec) == set(srec.KEYS) == set(ha.SESSION_RECORD_KEYS)
    codex = ea.load("codex", TOOLKIT).session_record
    assert _load_record(tmp_path, dict(codex, format="json-first-line"))[
        "exec"]["session_record"]["format"] == "json-first-line"
    # More than one id line, a name with no other text than its star, no line_header.
    assert _load_record(tmp_path, dict(LOG_LINES_SPEC, name="*", line_header=None, id_lines=[
        "Created conversation {session_id} ", "Resumed conversation {session_id}"]))
    bad = [
        ({"format": "xml"}, "format", "is not one of json-first-line, log-lines"),
        ({"format": "LOG-LINES"}, "format", "is not one of"),
        ({"record_type": "session.start"}, "record_type",
         "is read only with format: json-first-line"),
        ({"id_key": "conversation_id"}, "id_key", "is read only with format: json-first-line"),
        ({"version_key": "version"}, "version_key", "is read only with format: json-first-line"),
        ({"version_regex": "[0-9.]+"}, "version_regex", "unknown key"),
        ({"id_lines": None}, "id_lines", "is required"),
        ({"version_line": None}, "version_line", "is required"),
        ({"reported_as": None}, "reported_as", "is required"),
        ({"dirs": None}, "dirs", "is required"),
        ({"name": "cli-{session_id}.log"}, "name", "holds {session_id}"),
        ({"name": "{session_id}-*.log"}, "name", "holds {session_id}"),
        ({"name": "cli.log"}, "name", "must hold exactly one `*`"),
        ({"name": "cli-*-*.log"}, "name", "must hold exactly one `*`"),
        ({"name": "log/cli-*.log"}, "name", "no `/`"),
        ({"name": "cli-[0-9]*.log"}, "name", "`[`, `]`, `?`"),
        ({"name": "cli-?*.log"}, "name", "`[`, `]`, `?`"),
        ({"name": "cli-{date}*.log"}, "name", "or placeholder"),
        ({"id_lines": []}, "id_lines", "must be a non-empty list"),
        ({"id_lines": "Created conversation {session_id} "}, "id_lines",
         "must be a non-empty list"),
        ({"id_lines": ["Created conversation "]}, "id_lines[0]",
         "must hold {session_id} once"),
        ({"id_lines": ["Created conversation {session_id} ", "Resumed {session_id} {session_id}"]},
         "id_lines[1]", "must hold {session_id} once"),
        ({"id_lines": ["Created {session_id} at {stamp}"]}, "id_lines[0]",
         "no other placeholder"),
        ({"id_lines": [""]}, "id_lines[0]", "non-empty string"),
        ({"id_lines": [["Created {session_id}"]]}, "id_lines[0]", "non-empty string"),
        ({"version_line": ""}, "version_line", "non-empty string"),
        ({"version_line": "Language server version: {version}"}, "version_line", "holds `{`"),
        ({"dirs": "%Y/%m/%d"}, "dirs", "must be empty under format: log-lines"),
        ({"root": "/var/log/agy"}, "root", "must be a path under $HOME/"),
        ({"root": "$HOME/../log"}, "root", "no `..`"),
        ({"reported_as": "agy"}, "reported_as", "must hold {version} once"),
    ]
    for over, key, reason in bad:
        error = _record_refused(tmp_path, dict(LOG_LINES_SPEC, **over))
        assert error.field == "exec.session_record." + key, (over, str(error))
        assert reason in str(error), (over, str(error))
    # The json-first-line rules are unchanged: its name still needs {session_id}, and the
    # log-lines keys are unknown there.
    error = _record_refused(tmp_path, dict(codex, name="rollout-*.jsonl"))
    assert error.field == "exec.session_record.name" and "must hold {session_id} once" in \
        str(error)
    error = _record_refused(tmp_path, dict(codex, id_lines=["x {session_id}"]))
    assert error.field == "exec.session_record.id_lines" and "unknown key" in str(error)


def test_log_lines_line_header_accepts_only_none_or_glog(tmp_path):
    """REQ-662 AC-17, ADR-25: `line_header` is `none` (the default) or `glog`; a pattern, or any
    other value, is refused: the header is the engine's constant `LOG_HEADER_GLOG`, never read
    from a block. The constant takes `agy` 1.5.27's lines and leaves a line without it."""
    for value in ("glog", "none"):
        spec = _load_record(tmp_path, dict(LOG_LINES_SPEC, line_header=value))[
            "exec"]["session_record"]
        assert srec.line_header_of(spec) == value
    spec = _load_record(tmp_path, dict(LOG_LINES_SPEC, line_header=None))["exec"][
        "session_record"]
    assert "line_header" not in spec and srec.line_header_of(spec) == "none"
    for value in ("^I.*", r"^[IWEF]\d{4} ", "GLOG", "", ["glog"], 1):
        error = _record_refused(tmp_path, dict(LOG_LINES_SPEC, line_header=value))
        assert error.field == "exec.session_record.line_header", (value, str(error))
        assert "is not one of none, glog" in str(error), (value, str(error))
        assert "the header is the engine's constant" in str(error), (value, str(error))
    # The constant, on the 1.5.27 spellings (ADR-25), and on lines it must leave.
    header = srec.LOG_HEADER_GLOG
    for line, message in (
            ("I1209 05:15:29.069695      40 server.go:3178] Language server version: 1.5.27",
             "Language server version: 1.5.27"),
            ("I1209 05:15:30.1 7 server.go:1368] Created conversation c-1 (backend=x)",
             "Created conversation c-1 (backend=x)"),
            ("E0101 00:00:00.000001 1 a.go:1] x", "x")):
        match = header.match(line)
        assert match and line[match.end():] == message, line
    for line in ("Language server version: 1.5.27",
                 "  I1209 05:15:29.069695 40 server.go:3178] Language server version: 1.5.27",
                 "D1209 05:15:29.069695 40 server.go:3178] x",
                 "I1209 05:15:29.069695 40 server go:3178] x",
                 "I١209 05:15:29.069695 40 server.go:3178] x"):
        assert not header.match(line), line


# ------------------------------------------- the log-lines reader (REQ-662 ADR-25, BR-11)
AGY_SID = "4a1d9e0c-5b7f-4c2a-8e31-0f6d2b9a7c15"
AGY_CHECKED = "1.5.27"


def glog(message, after=0.0, tid=40, source="server.go:3178", at=None):
    """``message`` behind the glog header as `agy` 1.5.27 writes it
    (``I1209 05:15:29.069695      40 server.go:3178] Language server version: 1.5.27``): the
    level and the local month and day, the local time to the microsecond, the thread id
    right-aligned in seven, the source line, then ``] ``. The time is ``at`` (epoch seconds,
    the moment of the call by default) and ``after`` seconds more, so a log written in a test
    begins after the launch the test started a moment before: the reader drops a log whose
    first line is older than the launch (REQ-662 ADR-25)."""
    when = (time.time() if at is None else at) + after
    whole = int(when)
    return "I%s.%06d %7d %s] %s" % (time.strftime("%m%d %H:%M:%S", time.localtime(whole)),
                                    int((when - whole) * 1e6), tid, source, message)


def agy_lines(sid=AGY_SID, version="1.5.27", at=None):
    """One launch's CLI log: the version line and the conversation line, each behind the
    header and spelled as 1.5.27 spells them, among header lines that are neither, a header
    line naming a version inside its message, and a continuation line with no header naming
    another, so a reader that matches anywhere but right after the header reads two versions.
    ``at`` is when it begins (:func:`glog`)."""
    def line(message, **kw):
        return glog(message, at=at, **kw)
    return [line("Starting language server process with pid 4242", source="server.go:3103"),
            line("run_workflow Python: no interpreter configured",
                 source="workflow_python.go:21"),
            line("Language server version: %s" % version),
            line("update check: Language server version: 9.9.9 is available",
                 source="updater.go:88"),
            "Language server version: 9.9.8",
            line("Created conversation %s (backend=BACKEND_TYPE_UNSPECIFIED)" % sid,
                 after=1.094515, tid=1, source="server.go:1368"),
            line("conversation %s: turn 1 done" % sid, after=10.432422,
                 source="cascade.go:412")]


def agy_resume_lines(sid=AGY_SID, version="1.5.27", at=None):
    """One resume's CLI log, as the recorded run read `agy --conversation` 1.5.27's: the version
    line, then the conversation named by the resume's own line (``Print mode: resuming
    conversation <id>``), with no ``Created conversation`` line, among lines that name the id
    elsewhere in the message. ``at`` is when it begins (:func:`glog`)."""
    def line(message, **kw):
        return glog(message, at=at, **kw)
    return [line("Starting language server process with pid 4343", source="server.go:3103"),
            line("Language server version: %s" % version),
            line('Print mode: starting (promptLength=812, model="", conversationID="%s")' % sid,
                 after=0.030535, tid=1, source="printmode.go:209"),
            line(RESUME_LINE.format(session_id=sid), after=0.094515, tid=1,
                 source="server.go:1368"),
            line("GetConversationDetail: found conversation %s (steps=6)" % sid,
                 after=0.100306, tid=1, source="server.go:3815")]


def log_dir(home):
    return os.path.join(home, ".gemini", "antigravity-cli", "log")


def log_write(home, lines, stamp="20261209_051529", mtime=None, end="\n"):
    """A CLI log named as `agy` names one (``cli-<YYYYMMDD_HHMMSS>.log``), its lines each ended
    by ``end``; ``mtime`` dates it."""
    os.makedirs(log_dir(home), exist_ok=True)
    path = os.path.join(log_dir(home), "cli-%s.log" % stamp)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(line + end for line in lines))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def log_check(home, sid=AGY_SID, started=None, checked=AGY_CHECKED, spec=None, **kw):
    kw.setdefault("wait", 0)
    return srec.check(spec or LOG_LINES_SPEC, sid,
                      time.time() - 5 if started is None else started, checked, home, **kw)


def test_log_lines_record_binds_by_content_and_reads_the_version(spec, home):
    """REQ-662 BR-11, AC-17, ADR-25: with every line behind the glog header, exactly one log
    under the root, written since the launch started, holding `Created conversation <id> (…`
    and one version line reads `match` for the checked `1.5.27`, its record the log
    `~`-relative; another session's log beside it changes nothing, and the read writes
    nothing. A newer version is `version-moved`, naming both. Zero logs holding the id, two,
    a log from before the launch, two version lines, none, a version that is not one and a log
    over the cap that names the session within it are each `version-unconfirmed` with the
    cause named; a link named as a log, the only one, is skipped unread, so no log names the
    session. A Codex `json-first-line` record reads as before."""
    path = log_write(home, agy_lines())
    log_write(home, agy_lines(sid="00000000-other-session"), stamp="20261209_051530")
    before = snapshot(home)
    read = log_check(home)
    assert read == {"result": srec.MATCH, "version": "1.5.27", "reason": None,
                    "record": "~" + path[len(home):]}, read
    assert snapshot(home) == before
    log_write(home, agy_lines(version="1.5.31"))
    read = log_check(home)
    assert read["result"] == srec.MOVED and read["version"] == "1.5.31", read
    assert "ran on 1.5.31" in read["reason"] and "checked 1.5.27" in read["reason"]
    log_write(home, agy_lines())

    def unconfirmed(why, **kw):
        read = log_check(home, **kw)
        assert read["result"] == srec.UNCONFIRMED and why in read["reason"], read
        assert home not in read["reason"]
        return read
    # Zero logs naming the session: only another's.
    unconfirmed("no log under $HOME/.gemini/antigravity-cli/log written since the launch "
                "started names session 11111111-2222-3333", sid="11111111-2222-3333")
    # Two logs naming it.
    second = log_write(home, agy_lines(), stamp="20261209_051601")
    unconfirmed("2 logs under $HOME/.gemini/antigravity-cli/log name session %s" % AGY_SID)
    os.unlink(second)
    # A log from before the launch is no candidate.
    os.utime(path, (time.time() - 60, time.time() - 60))
    unconfirmed("no log under $HOME/.gemini/antigravity-cli/log written since the launch "
                "started", started=time.time() - 5)
    os.utime(path, None)
    # A link named as a log, beside a file the name does not match: skipped, never followed.
    os.rename(path, os.path.join(log_dir(home), "kept.txt"))
    os.symlink(os.path.join(log_dir(home), "kept.txt"), path)
    read = unconfirmed("no log under $HOME/.gemini/antigravity-cli/log written since the "
                       "launch started names session %s" % AGY_SID)
    assert read["record"] is None, read
    os.unlink(path)
    # Two version lines, none, and one that is no version.
    log_write(home, agy_lines() + [glog("Language server version: 1.5.27")])
    unconfirmed("has 2 'Language server version: ' lines")
    log_write(home, [line for line in agy_lines() if "version: 1.5.27" not in line])
    unconfirmed("has no 'Language server version: ' line")
    log_write(home, agy_lines(version="1.5.27 (dev)"))
    read = unconfirmed("is not followed by a version string")
    assert read["version"] is None and read["record"] == "~" + path[len(home):]
    # Over the cap, naming the session within it: this launch's log, not readable whole.
    log_write(home, agy_lines() + ["x" * srec.SESSION_RECORD_READ_CAP])
    unconfirmed("the log ~/.gemini/antigravity-cli/log/cli-20261209_051529.log is longer than "
                "%d bytes" % srec.SESSION_RECORD_READ_CAP)
    # No session id, or one outside the charset: unread before any file is opened.
    unconfirmed("reported no session id", sid=None)
    unconfirmed("is not one the engine reads a record for", sid="../log")
    # Codex's json-first-line record reads as it did.
    write(home)
    assert check(spec, home)["result"] == srec.MATCH


def test_log_lines_matches_after_the_glog_header_only(home):
    """REQ-662 BR-11, ADR-25: under `line_header: glog` a line is read only when it opens with
    the header, and `id_lines` and `version_line` are matched against what directly follows it.
    The same lines with no header, or with the message not directly after the header, read
    `version-unconfirmed`; the decoys (a version inside a header line's message, a continuation
    line with no header) are never read. Under `line_header: none` the bare lines read, and a
    headed one does not. A log written late, within the wait, is read; a version line still
    being written, with no newline yet, is not."""
    lines = agy_lines()
    bare = [line.split("] ", 1)[1] if "] " in line else line for line in lines]
    log_write(home, bare)
    read = log_check(home)
    assert read["result"] == srec.UNCONFIRMED and "names session" in read["reason"], read
    for at, prefix in ((2, "x "), (5, " ")):
        shifted = list(lines)
        head, message = shifted[at].split("] ", 1)
        shifted[at] = "%s] %s%s" % (head, prefix, message)
        log_write(home, shifted)
        assert log_check(home)["result"] == srec.UNCONFIRMED, shifted[at]
    # The id line behind its header, the version line without one.
    log_write(home, [lines[5], "Language server version: 1.5.27"])
    read = log_check(home)
    assert read["result"] == srec.UNCONFIRMED and "has no 'Language server version: ' line" \
        in read["reason"], read
    # The decoys beside the real lines read nothing: one version, 1.5.27.
    log_write(home, lines)
    assert log_check(home)["version"] == "1.5.27"
    # line_header: none reads a line from its start.
    flat = dict(LOG_LINES_SPEC, line_header="none")
    log_write(home, [b for b in bare if "9.9." not in b])
    assert log_check(home, spec=flat)["result"] == srec.MATCH
    log_write(home, lines)
    assert log_check(home, spec=flat)["result"] == srec.UNCONFIRMED
    # Late, within the wait (the clock and the sleep injected).
    os.unlink(os.path.join(log_dir(home), "cli-20261209_051529.log"))
    now = [time.time()]
    start = now[0]

    def sleep(seconds):
        now[0] += seconds
        if now[0] - start >= 1.0 and not os.path.exists(log_dir(home) + "/cli-x.log"):
            log_write(home, lines, stamp="x")
    read = log_check(home, wait=srec.SESSION_RECORD_WAIT_S, clock=lambda: now[0], sleep=sleep)
    assert read["result"] == srec.MATCH and 1.0 <= now[0] - start < 1.5, read
    # The version line last and cut short of its newline is not read yet.
    log_write(home, [lines[5], lines[2]], stamp="x", end="")
    with open(os.path.join(log_dir(home), "cli-x.log"), "w", encoding="utf-8") as fh:
        fh.write(lines[5] + "\n" + lines[2])
    read = log_check(home)
    assert read["result"] == srec.UNCONFIRMED and "has no" in read["reason"], read


def test_a_resume_log_is_bound_by_its_print_mode_line(home):
    """REQ-662 ADR-25, ADR-32: the recorded run read a resume's own CLI log naming its
    conversation `Print mode: resuming conversation <id>`, with no `Created conversation`
    line, and the shipped block's `id_lines` holds both spellings, as this module's
    declaration does. A resume's log binds by that line and reads `match`; under the launch's
    line alone it names no session and reads `version-unconfirmed` (the block before the
    run). The id elsewhere in a message never binds, and the same line naming another
    conversation does not either."""
    assert ea.load("antigravity", TOOLKIT).session_record["id_lines"] == \
        LOG_LINES_SPEC["id_lines"]
    first = log_write(home, agy_resume_lines())
    read = log_check(home)
    assert read["result"] == srec.MATCH and read["version"] == AGY_CHECKED, read
    launch_only = dict(LOG_LINES_SPEC, id_lines=LOG_LINES_SPEC["id_lines"][:1])
    read = log_check(home, spec=launch_only)
    assert read["result"] == srec.UNCONFIRMED and "names session" in read["reason"], read
    other = "0b9c8d7e-6f5a-4b3c-9d2e-1f0a9b8c7d6e"
    os.unlink(first)
    log_write(home, [line.replace("resuming conversation %s" % AGY_SID,
                                  "resuming conversation %s" % other)
                     for line in agy_resume_lines()], stamp="20261209_052001")
    read = log_check(home)
    assert read["result"] == srec.UNCONFIRMED and "names session" in read["reason"], read
    assert log_check(home, sid=other)["result"] == srec.MATCH


def test_a_launch_log_older_than_the_resume_never_satisfies_it(home):
    """REQ-662 BR-7, ADR-25: a resume writes its own log, so under `log-lines` the floor is the
    resume's own start and `created`, the creating launch's start, is ignored: the launch's
    log, holding the id and `1.5.27` but older than the resume, reads `version-unconfirmed` at
    the close-out with no resume log, never the launch's `match`. A resume log written after
    the resume's start, naming the conversation by its own line (ADR-32), reads `match`."""
    launched = time.time() - 600
    resumed = time.time() - 5
    log_write(home, agy_lines(), stamp="20261209_050500", mtime=launched + 1)
    assert log_check(home, started=launched)["result"] == srec.MATCH
    for created in (launched, None):
        read = log_check(home, started=resumed, created=created)
        assert read["result"] == srec.UNCONFIRMED and "names session" in read["reason"], read
    resume = log_write(home, agy_resume_lines(), stamp="20261209_051529")
    read = log_check(home, started=resumed, created=launched)
    assert read["result"] == srec.MATCH and read["record"] == "~" + resume[len(home):], read


def test_a_launch_log_touched_after_the_resume_started_but_begun_before_is_not_the_resumes(home):
    """REQ-662 ADR-25, the third recorded run: the creating launch's log took its last line as
    `agy` shut down, a moment after the resume's start was read, so two logs written since the
    floor named the conversation and the read was `version-unconfirmed`. A log whose first glog
    line's own time is before the floor is not the resume's: the resume's own log binds and
    reads `match`. Two logs that both began after the floor still refuse, as before."""
    resumed = time.time() - 5
    at = time.localtime(resumed)
    launch = log_write(home, agy_lines(at=resumed - 70), stamp="20261209_050500",
                       mtime=resumed + 0.4)
    resume = log_write(home, agy_resume_lines(at=resumed + 0.5), stamp="20261209_051529",
                       mtime=resumed + 15)
    read = log_check(home, started=resumed)
    assert read["result"] == srec.MATCH and read["record"] == "~" + resume[len(home):], read
    # Both begun after the floor: still two logs naming the session.
    log_write(home, agy_lines(at=resumed + 1), stamp="20261209_050500", mtime=resumed + 2)
    read = log_check(home, started=resumed)
    assert read["result"] == srec.UNCONFIRMED and "2 logs" in read["reason"], read
    assert at.tm_year >= 2026 and os.path.exists(launch)


def test_a_lone_log_begun_before_the_launch_waits_and_never_matches(home):
    """REQ-662 ADR-25, `check`'s contract (Phase-5 F7): under `line_header: glog` a log whose
    first line's own time is before the floor is dropped whatever the count, not only where a
    second log names the session. The creating launch's log alone, holding the id and `1.5.27`,
    last written after the resume started but begun 70 s before it, reads `version-unconfirmed`
    after the whole wait, never the launch's `match`, the cause named. Written within the wait,
    the resume's own log binds and reads `match`. Over the cap, the begun-before log is dropped
    as well, not refused. A log whose first line carries no time is kept, as before."""
    resumed = time.time() - 5
    log_write(home, agy_lines(at=resumed - 70), stamp="20261209_050500", mtime=resumed + 0.4)
    now = [time.time()]
    start = now[0]

    def wait_on(sleep):
        return log_check(home, started=resumed, wait=srec.SESSION_RECORD_WAIT_S,
                         clock=lambda: now[0], sleep=sleep)

    def tick(seconds):
        now[0] += seconds
    read = wait_on(tick)
    assert read["result"] == srec.UNCONFIRMED and read["version"] is None, read
    assert read["record"] is None, read
    assert "begun since the launch started names session %s" % AGY_SID in read["reason"], read
    assert "began before the launch, by the time on its first line" in read["reason"], read
    assert now[0] - start >= srec.SESSION_RECORD_WAIT_S, "the read did not wait"
    # The resume's own log, written within the wait, is the one read.
    now[0] = start = time.time()
    resume = os.path.join(log_dir(home), "cli-20261209_051529.log")

    def write_late(seconds):
        tick(seconds)
        if now[0] - start >= 0.5 and not os.path.exists(resume):
            log_write(home, agy_resume_lines(at=resumed + 0.5), stamp="20261209_051529")
    read = wait_on(write_late)
    assert read["result"] == srec.MATCH and read["record"] == "~" + resume[len(home):], read
    assert 0.5 <= now[0] - start < 1.0, read
    # Begun before the floor and over the cap, naming the session within it: dropped, so the
    # resume's own log still reads.
    log_write(home, agy_lines(at=resumed - 70) + ["x" * srec.SESSION_RECORD_READ_CAP],
              stamp="20261209_050500", mtime=resumed + 0.4)
    assert log_check(home, started=resumed)["result"] == srec.MATCH
    # A first line with no time on it keeps the log, alone, as before.
    os.unlink(resume)
    log_write(home, ["continued: no header"] + agy_lines(at=resumed - 70),
              stamp="20261209_050500", mtime=resumed + 0.4)
    read = log_check(home, started=resumed)
    assert read["result"] == srec.MATCH and read["version"] == AGY_CHECKED, read


def _at_local(*wall):
    """The epoch seconds of the local wall time ``wall`` (year, month, day, hour, minute,
    second), the zone choosing daylight time."""
    return time.mktime(tuple(wall) + (0, 0, -1))


def test_a_log_begun_after_new_year_is_dated_in_the_new_year(home):
    """REQ-662 ADR-25 (Phase-5 F6): the glog header names no year, and the reader takes the
    year, of the log's own modification time's, the one after and the one before, that puts
    the first line nearest that time. A log begun 7 s into a New Year, read against a floor 2 s
    before it, is the launch's and reads `match` (taken in the old year it began before the
    floor). A log begun 8 s before the New Year, read against a floor 2 s after it, began
    before the launch and reads `version-unconfirmed`. A floor of 0, which accepts every log,
    still dates a log begun now as now: the year is never the floor's."""
    floor = _at_local(2025, 12, 31, 23, 59, 58)
    began = _at_local(2026, 1, 1, 0, 0, 7)
    log_write(home, agy_lines(at=began), stamp="20260101_000007", mtime=began + 20)
    read = log_check(home, started=floor)
    assert read["result"] == srec.MATCH and read["version"] == AGY_CHECKED, read
    os.unlink(os.path.join(log_dir(home), "cli-20260101_000007.log"))
    floor = _at_local(2026, 1, 1, 0, 0, 2)
    began = _at_local(2025, 12, 31, 23, 59, 52)
    log_write(home, agy_lines(at=began), stamp="20251231_235952", mtime=floor + 1)
    read = log_check(home, started=floor)
    assert read["result"] == srec.UNCONFIRMED and "began before the launch" in read["reason"], \
        read
    os.unlink(os.path.join(log_dir(home), "cli-20251231_235952.log"))
    log_write(home, agy_lines())
    read = log_check(home, started=0)
    assert read["result"] == srec.MATCH, read


def test_a_log_begun_in_the_hour_the_clock_goes_back_is_dated_by_its_mtime(home):
    """REQ-662 ADR-25 (Phase-5 F6, F7): in a zone whose clock goes back, an hour of wall times
    happens twice, and the reader takes the reading nearest the log's own modification time,
    whichever reading the platform's `mktime` prefers. At 01:30 each time (America/Los_Angeles,
    2 November 2025, PDT then PST) a launch whose log begins 5 s later reads `match`, and the
    creating launch's log begun at 01:29 the same time, a minute before the floor, reads
    `version-unconfirmed` alone. The zone is set for the test and restored."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Los_Angeles"
    time.tzset()
    try:
        for hour, zone in ((8, "PDT"), (9, "PST")):
            floor = calendar.timegm((2025, 11, 2, hour, 30, 0, 0, 0, 0))
            assert time.strftime("%H:%M %Z", time.localtime(floor)) == "01:30 " + zone
            launch = log_write(home, agy_lines(at=floor + 5), stamp="20251102_013005",
                               mtime=floor + 20)
            read = log_check(home, started=floor)
            assert read["result"] == srec.MATCH, (zone, read)
            os.unlink(launch)
            created = log_write(home, agy_lines(at=floor - 60), stamp="20251102_012900",
                                mtime=floor + 0.4)
            read = log_check(home, started=floor)
            assert read["result"] == srec.UNCONFIRMED and "began before the launch" in \
                read["reason"], (zone, read)
            os.unlink(created)
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_a_log_is_never_dated_after_its_last_write(home):
    """REQ-662 ADR-25 (Phase-5 arbiter pass 2): a log begins before its last write, so a year
    that dates its first line more than a day after the log's own modification time is never
    taken, however near. A first line `I0301 09:00:00` in a log last written on 9 December is
    dated that March, not the next: it began before the launch and reads
    `version-unconfirmed`, where the nearest year alone would keep a months-old log. A first
    line a few minutes after the modification time, as a clock stepped back leaves it, is
    still read in the year after, within the day's slack."""
    floor = _at_local(2026, 12, 9, 5, 0, 0)
    began = _at_local(2026, 3, 1, 9, 0, 0)
    first = glog("Starting language server process with pid 4242", at=began,
                 source="server.go:3103")
    assert first.startswith("I0301 09:00:00.")
    assert srec._glog_began(first, floor + 0.4) == began
    log_write(home, agy_lines(at=began), stamp="20260301_090000", mtime=floor + 0.4)
    read = log_check(home, started=floor)
    assert read["result"] == srec.UNCONFIRMED and "began before the launch" in read["reason"], \
        read
    # Within the slack: last written at 23:50 on 31 December, begun at 00:10 on 1 January.
    late = _at_local(2027, 1, 1, 0, 10, 0)
    assert srec._glog_began("I0101 00:10:00.000000 4242 x.go:1] x",
                            _at_local(2026, 12, 31, 23, 50, 0)) == late


@contextlib.contextmanager
def _zone(name):
    """The process's time zone set to ``name`` for the block, then restored."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


#: A zone whose clock goes forward at 02:00 on 1 March every year (POSIX day J60), so 02:30 on
#: that day is a wall time no year has.
_FIXED_SPRING = "AAA0BBB,J60/2,J300/2"


def test_a_first_line_time_no_year_reads_keeps_the_log(home):
    """REQ-662 ADR-25 (Phase-5 arbiter pass 2): a first line whose wall time no candidate year
    has reads no time, and the log is kept, as one whose first line has no time is. In a zone
    whose clock skips 02:30 on 1 March every year, a log beginning `I0301 02:30:00` reads
    `match` against a floor of 04:00 that day; `I0301 01:30:00`, a time the zone has, dates
    the same log before the floor and reads `version-unconfirmed`. A `I0229` line in a log last
    written in 2026 reads no time in 2025, 2026 or 2027, none a leap year, and is kept; the
    `I0228` control is dropped."""
    with _zone(_FIXED_SPRING):
        for day, wall, kept in (("0301", "02:30:00", True), ("0301", "01:30:00", False),
                                ("0229", "10:00:00", True), ("0228", "10:00:00", False)):
            floor = _at_local(2026, 3, 1, 4, 0, 0) if day == "0301" else \
                _at_local(2026, 3, 5, 12, 0, 0)
            first = "I%s %s.000000    4242 server.go:3103] Starting language server" % (
                day, wall)
            assert (srec._glog_began(first, floor + 20) is None) == kept, first
            path = log_write(home, [first] + agy_lines(at=floor + 5), stamp="2026_%s" % day,
                             mtime=floor + 20)
            read = log_check(home, started=floor)
            if kept:
                assert read["result"] == srec.MATCH and read["version"] == AGY_CHECKED, \
                    (first, read)
            else:
                assert read["result"] == srec.UNCONFIRMED and "began before the launch" in \
                    read["reason"], (first, read)
            os.unlink(path)


def test_a_log_it_cannot_bind_that_names_no_session_never_refuses_the_read(home):
    """REQ-662 ADR-25 (Phase-5 F2): `agy` keeps every launch's CLI log (168 on the probe
    machine), so a read sees other sessions' logs written since the launch, an interactive
    one's or a parallel run's. Beside the run's own log, one that cannot be bound is skipped,
    never read through, and the read is `match`: another session's log over the cap; a link
    named as a log (here to the run's own log, which followed would make two); a FIFO and a
    directory named as one; a log that cannot be opened. A log over the cap that names the
    session within it is the launch's, cannot be read whole, and refuses the read. Nothing is
    written."""
    path = log_write(home, agy_lines())
    other = "0b9c8d7e-6f5a-4b3c-9d2e-1f0a9b8c7d6e"
    log_write(home, agy_lines(sid=other) + ["x" * srec.SESSION_RECORD_READ_CAP],
              stamp="20261209_051530")
    os.symlink(path, os.path.join(log_dir(home), "cli-x.log"))
    os.mkfifo(os.path.join(log_dir(home), "cli-fifo.log"))
    os.mkdir(os.path.join(log_dir(home), "cli-dir.log"))
    closed = log_write(home, agy_lines(sid=other), stamp="20261209_051531")
    before = snapshot(home)
    os.chmod(closed, 0)
    try:
        read = log_check(home)
    finally:
        os.chmod(closed, 0o644)
    assert read == {"result": srec.MATCH, "version": AGY_CHECKED, "reason": None,
                    "record": "~" + path[len(home):]}, read
    assert snapshot(home) == before
    # Over the cap and naming this session within it: refused, by name.
    big = log_write(home, agy_lines() + ["x" * srec.SESSION_RECORD_READ_CAP],
                    stamp="20261209_051532")
    read = log_check(home)
    assert read["result"] == srec.UNCONFIRMED and read["reason"] == (
        "the log ~%s is longer than %d bytes, so it was not read whole"
        % (big[len(home):], srec.SESSION_RECORD_READ_CAP)), read


@pytest.mark.skipif(os.geteuid() == 0, reason="root opens a file whatever its mode")
def test_no_log_naming_the_session_names_the_logs_it_could_not_read(home):
    """REQ-662 ADR-25 (Phase-5 arbiter pass 2): a log the engine cannot bind is still skipped,
    so the match is as before, but where no log names the session the reason names what was
    skipped unread and why: the launch's own log, if it cannot be opened, is named by its
    `~`-relative path and its cause, not lost behind "no log names session". At most three are
    named, with a count of the rest. A readable log naming the session beside them reads
    `match`, as before."""
    denied = os.strerror(errno.EACCES)
    stamps = ["20261209_05152%d" % i for i in range(4)]
    paths = [log_write(home, agy_lines(), stamp=stamps[0])]
    os.chmod(paths[0], 0)
    try:
        read = log_check(home)
        assert read["result"] == srec.UNCONFIRMED and read["reason"] == (
            "no log under $HOME/.gemini/antigravity-cli/log written since the launch started "
            "names session %s; skipped unread (1): the log ~%s cannot be opened: %s"
            % (AGY_SID, paths[0][len(home):], denied)), read
        assert home not in read["reason"]
        # Four unreadable: the first three named, in name order, and a count of the rest.
        paths += [log_write(home, agy_lines(), stamp=stamp) for stamp in stamps[1:]]
        for path in paths[1:]:
            os.chmod(path, 0)
        read = log_check(home)
        named = ["the log ~%s cannot be opened: %s" % (path[len(home):], denied)
                 for path in paths[:3]]
        assert read["result"] == srec.UNCONFIRMED and read["reason"].endswith(
            "; skipped unread (4): %s; and 1 more" % "; ".join(named)), read
        assert paths[3][len(home):] not in read["reason"], read
        # A readable log naming the session beside them: the match is unchanged.
        ours = log_write(home, agy_lines(), stamp="20261209_051530")
        read = log_check(home)
        assert read["result"] == srec.MATCH and read["record"] == "~" + ours[len(home):], read
    finally:
        for path in paths:
            if os.path.exists(path):
                os.chmod(path, 0o644)
