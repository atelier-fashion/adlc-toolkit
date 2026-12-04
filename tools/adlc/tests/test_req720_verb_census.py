"""REQ-720: the verb census, and the checks that nothing was widened (BR-13, BR-25, BR-26).

The census classifies every verb of ``adlc sprint-exec`` (``sprint_exec.VERBS``, which the
engine's parser is built from) as minting a token, spending one or neither, and checks every
minting or spending verb against the ``engine_deny`` of each exec-capable adapter under
``harness/``. Both checks are functions of plain arguments, so the failing fixtures AC-11 names
are arguments to them (LESSON-781). No count of verbs or of adapters is written here: each is
read from the engine and from ``harness/*.yml`` (LESSON-403).

The relaunch and home tests run offline under ``exec_helpers.Sandbox``, against the fake harness
and the mock forge, with ``HOME``, ``ADLC_HOME`` and ``XDG_STATE_HOME`` in throwaway
directories. Every token a test presents is one its own orchestrator minted (BR-26).

Not pinned here: the byte-identity of ``.claude/settings.json`` and of both adapters' census
goldens with ``origin/main``. The pipeline checks that on the final diff, and
``test_fence_census.py`` and ``adlc harness render --check`` hold them to what the toolkit
renders; a hash here would fail the next requirement that changes one legitimately
(LESSON-403).
"""

import argparse
import inspect
import json
import os
import pwd
import re
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import exec_ledger as el  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402
import harness_adapter as ha  # noqa: E402
import sprint_exec as se  # noqa: E402

TOOLKIT = eh.TOOLKIT
REQ = "REQ-901"
REPLY = "the second option"
#: The relaunch the reply starts ends at the gate, on a new commit: the fake commits what it
#: writes, and a launch with nothing new to commit exits with an error.
TO_THE_GATE = {"status": "awaiting_approval", "claim": "awaiting_approval", "blockers": None,
               "files": {"z.txt": "z\n"}}

MINTS, SPENDS, NEITHER = "mints", "spends", "neither"
#: How each verb of ``adlc sprint-exec`` stands to a token (BR-13). A verb that mints, prints or
#: replaces a token gets the guards of the verb that spends it (LESSON-781).
TOKEN_ROLE = {
    "run": MINTS,        # the supervisor: an approve token at the gate, an answer token on a block
    "resume": MINTS,     # a new supervisor over unfinished runs prints fresh tokens
    "reissue": MINTS,    # prints fresh tokens for a run
    "approve": SPENDS,
    "answer": SPENDS,
    "reject": NEITHER,
    "abort": NEITHER,
    "status": NEITHER,   # the dashboard, without tokens
}
#: The argv every verb runs under: a deny entry for a verb is this followed by the verb.
ENGINE = ("adlc", "sprint-exec")

#: The operator's real home, read before any test moves ``HOME`` (the conftest moves it for
#: every test, and the Sandbox gives the engine its own): the passwd entry's, and ``~`` at
#: import. Only these paths are compared; nothing under them is listed or read (BR-26).
REAL_HOMES = tuple(sorted({
    os.path.realpath(p) for p in (pwd.getpwuid(os.getuid()).pw_dir, os.path.expanduser("~"))
    if p and os.path.isabs(p) and os.path.realpath(p) != os.sep}))


class UnclassifiedVerb(AssertionError):
    """A verb :data:`TOKEN_ROLE` does not classify: a new verb fails the census until someone
    says whether it mints, spends or neither (LESSON-781)."""


def classify(verbs):
    """Each of ``verbs`` to its role in :data:`TOKEN_ROLE`. Raises :class:`UnclassifiedVerb`
    naming every verb the table lacks."""
    unknown = [v for v in verbs if v not in TOKEN_ROLE]
    if unknown:
        raise UnclassifiedVerb(
            "unclassified verb(s) of adlc sprint-exec: %s; classify each as %s, %s or %s in "
            "TOKEN_ROLE (REQ-720 BR-13)" % (", ".join(unknown), MINTS, SPENDS, NEITHER))
    return {v: TOKEN_ROLE[v] for v in verbs}


def _denies(entry, argv):
    """Whether deny ``entry``, an argv token list, covers ``argv``: it is a leading run of its
    tokens, as a deny of the whole command covers every verb under it (LESSON-781)."""
    entry = [str(token) for token in entry]
    return 0 < len(entry) <= len(argv) and list(argv[:len(entry)]) == entry


def missing_from_deny(verbs, engine_deny):
    """The minting and spending ``verbs``, in their order, that no entry of ``engine_deny``
    covers as ``[adlc, sprint-exec, <verb>]``. Classifies ``verbs`` first, so an unclassified
    verb raises (:func:`classify`)."""
    roles = classify(verbs)
    return [v for v in verbs if roles[v] != NEITHER
            and not any(_denies(e, ENGINE + (v,)) for e in engine_deny or ())]


def _exec_adapters(root=TOOLKIT):
    """Every ``harness/*.yml`` under ``root`` whose exec block carries ``exec_schema_version``,
    the engine's own test for an exec-capable adapter (``fence_census.exec_adapters``), read with
    the repository's YAML loader: its name to ``(path, loaded document)``. An exec block with
    ``flags`` alone is an adapter the engine does not launch."""
    folder = os.path.join(root, "harness")
    out = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".yml"):
            continue
        path = os.path.join(folder, name)
        loaded = ha.load_adapter(path, toolkit=root)
        if "exec_schema_version" in (loaded.get("exec") or {}):
            out[loaded["name"]] = (path, loaded)
    return out


# ---- BR-13, AC-11: the verb census ------------------------------------------------------------
def test_the_parser_is_built_from_verbs():
    """BR-13: the sub-commands of ``adlc sprint-exec`` are exactly ``VERBS``, in order, so the
    census reads every verb the engine takes."""
    parser = se._parser()
    [sub] = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    assert tuple(sub.choices) == se.VERBS
    assert len(set(se.VERBS)) == len(se.VERBS)


def test_every_minting_or_spending_verb_is_denied_by_each_adapter():
    """BR-13, AC-11: every verb of the engine is classified, and each exec-capable adapter's
    deny tier holds every verb that mints or spends a token. The adapters are read from
    ``harness/*.yml``, so a new one is covered without an edit here."""
    roles = classify(se.VERBS)
    assert any(r != NEITHER for r in roles.values()), "the census would check nothing"
    adapters = _exec_adapters()
    assert sorted(adapters) == sorted(a.name for a in fc.exec_adapters(TOOLKIT))
    assert {"claude", "codex"} <= set(adapters), sorted(adapters)
    missing = {name: missing_from_deny(se.VERBS, loaded["exec"].get("engine_deny"))
               for name, (_path, loaded) in adapters.items()}
    assert missing == {name: [] for name in adapters}, missing


def test_the_census_fails_on_a_missing_deny_and_on_an_unclassified_verb(tmp_path):
    """AC-11: a fixture adapter whose ``engine_deny`` omits ``reissue`` yields ``["reissue"]``,
    made from each shipped exec-capable adapter with that one line removed and read with the
    repository's loader; and a verb list holding ``frobnicate`` raises naming it."""
    entry = re.compile(r"^[ \t]*- \[adlc, sprint-exec, reissue\][ \t]*\n", re.M)
    for name, (path, _loaded) in _exec_adapters().items():
        text = eh.read_text(path)
        assert len(entry.findall(text)) == 1, "%s: no one `reissue` deny line to drop" % name
        folder = tmp_path / name
        folder.mkdir()
        fixture = folder / os.path.basename(path)
        fixture.write_text(entry.sub("", text), encoding="utf-8")
        loaded = ha.load_adapter(str(fixture), toolkit=TOOLKIT)
        assert missing_from_deny(se.VERBS, loaded["exec"]["engine_deny"]) == ["reissue"], name
    every = [list(ENGINE + (v,)) for v in se.VERBS]
    assert missing_from_deny(se.VERBS, every) == []
    assert missing_from_deny(se.VERBS, [e for e in every if e[-1] != "reissue"]) == ["reissue"]
    # A deny of the whole command covers each verb under it (LESSON-781).
    assert missing_from_deny(se.VERBS, [list(ENGINE)]) == []
    assert missing_from_deny(se.VERBS, []) == [
        v for v in se.VERBS if TOKEN_ROLE[v] != NEITHER]
    with pytest.raises(UnclassifiedVerb, match=r"\bfrobnicate\b"):
        classify(se.VERBS + ("frobnicate",))
    with pytest.raises(UnclassifiedVerb, match=r"\bfrobnicate\b"):
        missing_from_deny(se.VERBS + ("frobnicate",), every)


# ---- BR-25, AC-21: the relaunch prompt is the reply and nothing new ---------------------------
def _spy_prompts(monkeypatch):
    """Record every ``exec_prompt.pipeline_prompt`` call the engine makes, as its bound
    arguments, and build each prompt with the real function. Returns the real function and the
    list the calls land in."""
    real = ep.pipeline_prompt
    signature = inspect.signature(real)
    calls = []

    def spy(*args, **kw):
        calls.append(dict(signature.bind(*args, **kw).arguments))
        return real(*args, **kw)
    monkeypatch.setattr(ep, "pipeline_prompt", spy)
    return real, calls


def test_the_relaunch_prompt_is_the_reply_and_nothing_new(tmp_path, monkeypatch):
    """BR-25, AC-21: after a blocked run is answered, ``prompt.2.txt`` is, byte for byte, what
    ``exec_prompt.pipeline_prompt`` builds from the reply and the arguments ``_relaunch`` passes
    (rebuilt here from the run record), and holds neither the token nor its digest. The token
    reaches no argument of the prompt builder: the reply is the one thing an answer adds."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    real, calls = _spy_prompts(monkeypatch)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked"
    token = box.answer_token(REQ)
    assert token and re.fullmatch(r"[0-9a-f]{32}", token)
    digest = el.token_digest(token, "answer:" + REQ)
    assert orch.answer_tokens[REQ] == digest
    box.answer(orch, REQ, REPLY)
    box.wait(orch)
    assert run.status == "awaiting_approval" and run.doc["launches"] == 2
    expected = real(orch.toolkit, orch.primary, REQ, run.doc["branch"], orch.primary, run.wc,
                    answer=REPLY, adapter=orch.adapter(run),
                    forge_repo=se._forge_repo(run.doc.get("origin")),
                    state=run.primary_state_path(),
                    integration_branches=run.doc.get("integrationBranches"))
    with open(run.file("prompt.2.txt"), "rb") as fh:
        written = fh.read()
    assert written == expected
    for needle in (token, digest):
        assert needle.encode("utf-8") not in written
    answered = [c for c in calls if c.get("answer") is not None]
    assert [c["answer"] for c in answered] == [REPLY]
    for call in calls:
        for value in call.values():
            text = value if isinstance(value, str) else repr(value)
            assert token not in text and digest not in text, call


# ---- BR-26, AC-22: nothing under the real home ------------------------------------------------
def _under(path, root):
    """Whether ``path`` is ``root`` or inside it, by path component."""
    return os.path.commonpath([path, root]) == root


def _place(path):
    """``path`` with its directories resolved and its last component left as it is, so a
    symlink's own location is judged, never where it points."""
    return os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))


def _strings(doc):
    """Every string in the JSON value ``doc``, keys included."""
    if isinstance(doc, str):
        yield doc
    elif isinstance(doc, dict):
        for key, value in doc.items():
            yield key
            yield from _strings(value)
    elif isinstance(doc, list):
        for value in doc:
            yield from _strings(value)


def _recorded_paths(doc):
    """Every absolute path the run record holds: each string, split on whitespace, quotes,
    ``=`` and the path separator, kept where it starts with ``/``."""
    split = re.compile(r"[\s'\"=%s]+" % re.escape(os.pathsep))
    return sorted({p for s in _strings(doc) for p in split.split(s) if os.path.isabs(p)})


def _walk(top):
    """Every entry under ``top`` (``top`` included), without following a symlink."""
    out = [top]
    for folder, dirs, files in os.walk(top):
        out += [os.path.join(folder, name) for name in dirs + files]
    return out


def test_the_suite_writes_nothing_under_the_real_home(tmp_path, monkeypatch):
    """BR-26, AC-22: a run that blocks and is answered writes only under the sandbox's temporary
    root. Its HOME, run directory, supervisor's directory and working copy are there, the
    harness's own writes land in the throwaway HOME because that is the HOME it was given, and
    no path the run record holds is under the operator's real home. The real home is compared
    by path alone and never listed or read."""
    root = os.path.realpath(str(tmp_path))
    if any(_under(root, home) for home in REAL_HOMES):
        pytest.skip("the temporary root %s is under the real home, so nothing here can tell the "
                    "engine's writes from the test's own: run with a TMPDIR outside it" % root)
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch = box.orch()
    monkeypatch.chdir(str(box.repo))            # bind() moves this process into its directory
    server = orch.bind()
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        run = orch.runs[REQ]
        assert run.status == "blocked"
        box.answer(orch, REQ, REPLY)
        box.wait(orch)
        assert run.status == "awaiting_approval" and run.doc["launches"] == 2
        for name in ("HOME", "ADLC_HOME", "XDG_STATE_HOME"):
            assert _under(os.path.realpath(box.environ[name]), root), name
        places = {"HOME": str(box.home), "the run directory": run.path,
                  "the supervisor's directory": orch.sup_dir, "the working copy": run.wc}
        found = []
        for what, top in places.items():
            assert top and os.path.isdir(top), what
            found += [(what, _place(p)) for p in _walk(top)]
        outside = [(what, p) for what, p in found if not _under(p, root)
                   or any(_under(p, home) for home in REAL_HOMES)]
        assert outside == []
        # The harness wrote into the throwaway HOME because that is the HOME it was given.
        names = {os.path.basename(p) for what, p in found if what == "HOME"}
        dumps = sorted(n for n in names if n.startswith("env-raw-"))
        assert dumps, sorted(names)
        for dump in dumps:
            env = dict(ln.split("=", 1) for ln in eh.read_text(box.home / dump).splitlines()
                       if "=" in ln)
            for name in ("HOME", "ADLC_HOME", "XDG_STATE_HOME"):
                if name in env:
                    assert _under(os.path.realpath(env[name]), root), (dump, name, env[name])
        assert {"run.json", "prompt.txt", "prompt.2.txt"} <= {
            os.path.basename(p) for what, p in found if what == "the run directory"}
        with open(run.file(el.RUN_RECORD), encoding="utf-8") as fh:
            record = json.load(fh)
        recorded = _recorded_paths(record)
        assert run.wc in recorded and orch.sup_dir in recorded, recorded
        assert [p for p in recorded if not _under(_place(p), root)] == []
        assert [(p, home) for p in recorded for home in REAL_HOMES
                if _under(_place(p), home) or _under(p, home)] == []
    finally:
        server.close()
        shutil.rmtree(orch.sup_dir, ignore_errors=True)
