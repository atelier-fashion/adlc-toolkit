"""REQ-738: the session-record reader (``session_record.py``) and its adapter declaration.

The reader is exercised over a sandbox ``HOME`` against the shipped Codex declaration: the
benign cases first (a match, a record that appears late, a record whose later lines are
garbage), then one case per condition that makes a read ``version-unconfirmed`` (BR-3, BR-6),
each checking that the read wrote nothing and left every record byte-identical. The loader
cases refuse each malformed ``exec.session_record`` naming the key (BR-1). No test launches a
harness.
"""
import calendar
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


def test_only_codex_and_copilot_declare_a_session_record():
    """AC-6, BR-1: the declaration is Codex's and, since REQ-662 stage 2, Copilot's in its own
    layout (ADR-12); the engine names no harness for it."""
    harness = os.path.join(TOOLKIT, "harness")
    declaring = []
    for name in sorted(os.listdir(harness)):
        if name.endswith(".yml"):
            with open(os.path.join(harness, name), encoding="utf-8") as fh:
                if re.search(r"^\s+session_record:", fh.read(), re.M):
                    declaring.append(name)
    assert declaring == ["codex.yml", "copilot.yml"]
    assert ea.load("copilot", TOOLKIT).session_record == COPILOT_LAYOUT
    with open(SPRINT_EXEC, encoding="utf-8") as fh:
        source = fh.read()
    assert not re.search(r"""["'](codex|copilot)["']""", source)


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
