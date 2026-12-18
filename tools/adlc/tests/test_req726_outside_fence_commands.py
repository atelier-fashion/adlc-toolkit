"""REQ-726 TASK-302, ADR-9: every command the exec file set asks a Codex session to run outside
a fence has a disposition, and this test, not any prose list, is the list (LESSON-019).

BR-10: on a harness whose sandbox holds what no rule matches, each such command runs in the
sandbox, is on the exit list, runs inside a runner fence, or is the engine's. The test reads
what a session is given through the functions that build it, so every excision and rewrite
applies: the pipeline prompt's views and notes and the close-out prompt's view and head, both
routed by Codex's census, in each sandbox commit mode, and, for every other file of
`fence_census.EXEC_FILES`, what `fence-run show` prints. In that text it collects every command
in a code span or a fence line whose first word is a command that can need a route the sandbox
lacks: ADR-9's closed list, every other tool that can reach the network, write a file or run
code, any `adlc_*` partial function, and any script (LESSON-921: listed by the route the
session lacks, not by one family of names). A runner fence is already its runner call, and an
engine or excised fence its note, so neither is read as a command.

Each command is held to one row of :data:`TABLE`, by its shape and the text it is in, and each
disposition is checked against what decides it:

* ``sandbox``: the run's rendered exec rule file has no allow and no `forbidden` rule that
  matches the command as written, so it runs inside the sandbox; the row's reason says why it
  needs nothing outside the working copy and the temp roots;
* ``exit``: an allow in that rule file matches it, and the allow is the fence runner's or an
  exit's (the adapter's ``exec.exits``, or a fallback run's commit exits);
* ``runner``: it is the fence runner's own call, or a fence the Codex census routes ``runner``
  holds it, so the session runs that fence through `fence-run` and not the command;
* ``engine``: the text it is in says the orchestrator does it, in the row's own words;
* ``named``: the text names it and does not ask for it (a prohibition, an operator's command, a
  description of a fence that does not run under `--exec`), in the row's own words;
* ``open``: none of the above holds. BR-10 is not met for it, and :data:`OPEN` names each such
  row, so one more cannot be added without the test saying so. Since BUG-311 there is none.

A command a pipeline file asked for that no route can serve and nothing in the run reads is
dropped from the Codex text by its sandbox rewrite (LESSON-925): each is a row of
:data:`DROPPED`, held to the source sentence, the delivered sentence in its place, and the
premise that nothing reads what it made.

A command no row lists fails, naming where it is; so does a row no text holds any more. The
close-out's own sources are read before their rewrites too, so the commands the engine took
over there (BUG-300's forge read, BUG-301's push and chore PR) are rows of :data:`TAKEN`, each
held to the source sentence that asked for it and the delivered sentence that says the engine
did it.

No test here launches a harness. It shows what the prompt asks and what the render admits,
never what Codex's sandbox permits, which `codex-exec-manual.md` records.
"""

import collections
import fnmatch
import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
CLOSE_BRANCH = "chore/REQ-901-close-out"
WT = "/abs/repo/.worktrees/REQ-901"
STATE = "/abs/repo/.adlc/specs/REQ-901-thing/pipeline-state.json"
MODES = ("roots", "exits")
NOTES = "prompt: pipeline notes"
HEAD = "prompt: close-out head"
DISPOSITIONS = ("sandbox", "exit", "runner", "engine", "named", "open")

#: ADR-9's closed list of first words, each a command in a code span even with no argument.
ADR9 = ("git", "npm", "npx", "gh", "node", "python3", "pytest", "rm", "date", "skill-flag.sh",
        "adlc")
#: Every other first word that can need what the sandbox does not give: the network, a write
#: outside the working copy and the temp roots, or running code. Counted with an argument.
REACHING = ("adlc-read", "adlc-write", "fence-run", "curl", "wget", "ssh", "scp", "rsync",
            "pip", "pip3", "yarn", "pnpm", "bun", "make", "docker", "gcloud", "terraform",
            "kubectl", "aws", "az", "brew", "cargo", "go", "python", "bash", "sh", "zsh",
            "mkdir", "cp", "mv", "ln", "touch", "tee", "chmod", "rmdir", "find", "sed", "awk",
            "mktemp")
#: First words whose shape takes the next word too (`npm ci`), or the next two (`gh pr view`).
ONE_MORE = ("npm", "npx", "pip", "pip3", "yarn", "pnpm", "adlc", "skill-flag.sh", "docker",
            "gcloud", "python3", "python", "make", "cargo", "go", "terraform", "kubectl", "aws",
            "az", "brew", "fence-run")
TWO_MORE = ("gh",)
#: First words whose shape keeps their leading flags: `rm -f` is refused where `rm` is not.
FLAGGED = ("rm",)
#: git subcommands whose shape takes the next word too (`git worktree add`).
GIT_TWO = ("worktree", "stash", "remote", "cat-file")
#: git's options before a subcommand, each with whether it takes a value.
GIT_GLOBAL = {"-C": True, "-c": True, "--git-dir": True, "--work-tree": True, "--no-pager": False,
              "-P": False}

_SPAN = re.compile(r"`([^`\n]+)`")
_FENCE = re.compile(r"^\s*```")
_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
_FUNCTION = re.compile(r"^adlc_[a-z0-9_]+$")
_SCRIPT = re.compile(r"^[A-Za-z0-9_-]+\.(?:sh|py)$")

Occurrence = collections.namedtuple("Occurrence", "shape label lineno text words line")


# ---- what a session is given ------------------------------------------------------------------
def _codex():
    return ea.load("codex", TOOLKIT)


def delivered(mode):
    """``[(label, text)]``: everything a Codex session of a run in ``mode`` is given, each part
    as the build makes it. Each prompt part is checked to be in that prompt."""
    codex = _codex()
    notes = ep.unattended_block(TOOLKIT, REQ, BRANCH, "/abs/repo", WT, "acme/widgets", STATE,
                                mode)
    prompt = ep.pipeline_prompt(TOOLKIT, TOOLKIT, REQ, BRANCH, "/abs/repo", WT, adapter=codex,
                                forge_repo="acme/widgets", state=STATE,
                                commit_mode=mode).decode("utf-8")
    parts = [("ETHOS.md", ep.ethos_text(TOOLKIT, TOOLKIT))]
    parts += ep.pipeline_parts(TOOLKIT, codex)
    parts.append((NOTES, notes))
    for label, text in parts:
        assert text.strip() in prompt, label
    body = ep.route_fences(TOOLKIT, [(fc.CLOSEOUT_FILE, ep.closeout_view(TOOLKIT))], codex)[0]
    close = ep.closeout_prompt(TOOLKIT, REQ, CLOSE_BRANCH, "/abs/repo/co", "EVIDENCE", "",
                               adapter=codex, state_file="/abs/repo/co/state.json",
                               commit_mode=mode).decode("utf-8")
    assert body in close
    parts += [(fc.CLOSEOUT_FILE, body), (HEAD, close[:close.index(body)])]
    records = fc.census(TOOLKIT)
    for rel in fc.EXEC_FILES:
        if rel in fc.PIPELINE_FILES or rel == fc.CLOSEOUT_FILE:
            continue
        # What `fence-run show <rel>` prints to a session whose engine set the sandbox
        # variable, as it does on Codex (fence_run.show), from one census.
        parts.append((rel, fr.show_text(rel, TOOLKIT, records, sandboxed=True)))
    return parts


def _words(text):
    return [w for w in text.strip().split() if w]


def _head(word):
    word = word.strip("'\"")
    return word.rsplit("/", 1)[-1] if "/" in word else word


def _placeholder(word):
    return word.startswith("<") or word.startswith("'<") or word.startswith("$")


def shape(words):
    """The command's shape, or None when its first word needs no row."""
    while words and _ASSIGN.match(words[0]):
        words = words[1:]
    if not words:
        return None
    head = _head(words[0])
    rest = words[1:]
    script = _FUNCTION.match(head) or _SCRIPT.match(head)
    if head not in ADR9 + REACHING and not script:
        return None
    # A bare name is a mention unless ADR-9 lists it (`gh`, `adlc_forge_*`): a script or
    # function is a command when it is called with something.
    if not rest and (head in REACHING or script) and not head.startswith("adlc_forge_"):
        return None
    if head in FLAGGED:
        flags = [w for w in rest if w.startswith("-")][:1]
        return " ".join([head] + flags)
    if head == "git":
        i = 0
        while i < len(rest) and rest[i].split("=", 1)[0] in GIT_GLOBAL:
            i += 2 if GIT_GLOBAL[rest[i].split("=", 1)[0]] and "=" not in rest[i] else 1
        rest = rest[i:]
        if not rest or _placeholder(rest[0]):
            return "git"
        sub = rest[0]
        if sub in GIT_TWO and len(rest) > 1 and not _placeholder(rest[1]) \
                and not rest[1].startswith("-"):
            return "git %s %s" % (sub, rest[1])
        return "git %s" % sub
    more = 1 if head in ONE_MORE else 2 if head in TWO_MORE else 0
    out = [head]
    for word in rest:
        if len(out) > more:
            break
        if word.startswith("-") or _placeholder(word):
            continue
        out.append(_head(word) if head in ("python3", "python") else word)
    return " ".join(out)


def _candidates(text):
    """``(lineno, candidate, line)`` for each code span outside a fence and each line inside
    one, its trailing comment dropped."""
    inside = False
    for lineno, line in enumerate(text.split("\n"), 1):
        if _FENCE.match(line):
            inside = not inside
            continue
        if inside:
            yield lineno, line.split("  #", 1)[0], line
        else:
            for span in _SPAN.findall(line):
                yield lineno, span, line


def commands(label, text):
    """Every command of ``text`` that needs a row, as :class:`Occurrence`. A chained candidate
    is split at `&&`, `||`, `;` and `|`: a line leaves the sandbox whole or not at all, so each
    command on it needs its own route (LESSON-893)."""
    out = []
    for lineno, cand, line in _candidates(text):
        for part in _SPLIT.split(cand):
            words = _words(part)
            found = shape(words)
            if found:
                out.append(Occurrence(found, label, lineno, cand.strip(), words, line))
    return out


def occurrences(mode):
    out = []
    for label, text in delivered(mode):
        out += commands(label, text)
    return out


# ---- the table ------------------------------------------------------------------------------
Row = collections.namedtuple("Row", "shape labels disposition reason evidence line")


def row(shape_, labels, disposition, reason, evidence=None, line=None):
    """One disposition. ``labels`` are the texts it may stand in (``fnmatch`` patterns).
    ``evidence``: for ``runner``, text a runner fence's code holds (default: the shape's first
    word); for ``engine``, ``named`` and ``open``, a phrase the row's text holds, or
    ``(label, phrase)`` pairs. ``line`` narrows the row to a delivered line holding it, where
    one text asks for a command in one place and names it in another. ``disposition`` may map
    each sandbox commit mode to its own."""
    return Row(shape_, tuple(labels), disposition, reason, evidence, line)


_READ = ("a read of the working copy and its git directory: reads work inside the sandbox "
         "(real: launch 11's line ran `git show … | rg`, `rg`, `git diff --check` and `git "
         "status --short` sandboxed)")
_COMMIT = {"roots": "sandbox", "exits": "exit"}
_COMMIT_WHY = ("the session's own commit. With the roots it writes only what ADR-1 names (real: "
               "`git-write-worktree/sandboxed-commit` reads pass); on a run that fell back it is "
               "an exit, reason `write-outside` (BR-3, FALLBACK_EXITS)")
_MANIFEST = "the /sprint orchestrator ranked this batch before launch"
_INLINE = (NOTES, "runs no test runner, build tool, package manager or interpreter")
_FETCH_WHY = ("an allow before REQ-726; in the sandbox a fetch has no network and cannot write "
              "FETCH_HEAD (real: fact 8), and an exit would run it outside on repository "
              "config a sandboxed command can write (BR-6). So the engine fetches "
              "`origin/<integrationBranch>` from the primary path before each launch "
              "(`sprint_exec._fetch_for_launch`), and the text says so in place of the fetch "
              "(`exec_prompt.SANDBOX_PAIRS`)")
_FETCHED = ep.ENGINE_FETCH_NOTE.split(",")[0]
_ALL_TEXTS = ("*",)

#: Every command a Codex session is given outside a runner fence, with its disposition. The
#: test is the authority: a command no row holds fails, and so does a row no text holds.
TABLE = (
    # The fence runner, the one allow that is not an exit (`exec.fence_runner`).
    row("fence-run run", _ALL_TEXTS, "runner",
        "the runner call that stands for a runner fence, and the notes' form of it"),
    row("fence-run show", (NOTES,), "runner",
        "the runner prints a file of the exec set: the same allow"),
    # The session's own commit, and what it reads back.
    row("git add", (NOTES, HEAD, fc.CLOSEOUT_FILE), _COMMIT, _COMMIT_WHY),
    row("git commit", (NOTES, HEAD), _COMMIT, _COMMIT_WHY),
    row("git log", (NOTES, HEAD, "agents/lite-reviewer.md"), "sandbox",
        "`git log -1` after a commit, and the lite reviewer's reads: " + _READ),
    # Reads.
    row("git diff", ("agents/adversary.md", "agents/lite-reviewer.md", "architect/SKILL.md",
                     "proceed/SKILL.md", "proceed/phases-lite.md", "review/SKILL.md"), "sandbox",
        _READ + "; `origin/<integrationBranch>` is the ref the orchestrator fetched before launch"),
    row("git show", ("agents/adversary.md", "agents/lite-reviewer.md"), "sandbox", _READ),
    row("git cat-file", (fc.CLOSEOUT_FILE,), "sandbox",
        "the lesson draft's commit-sha citation check: " + _READ),
    row("git rev-parse", ("proceed/phase-0-setup.md",), "sandbox", _READ),
    row("find", ("agents/lite-reviewer.md", "agents/test-auditor.md", fc.CLOSEOUT_FILE),
        "sandbox", "a search of the working copy, which writes nothing"),
    # Writes inside the working copy and the temp roots, and nothing else.
    row("date", (NOTES,), "sandbox", "prints the time for a timestamp and writes nothing"),
    row("skill-flag.sh mark", ("proceed/SKILL.md", "spec/references/intake-source-read.md",
                               "spec/references/retrieval-body-read.md", fc.CLOSEOUT_FILE),
        "sandbox", "writes the flag file it is given, under the temp root or the working copy: "
                   "launch 14's close-out ran it outside a fence on a file in the working copy, "
                   "inside the sandbox, and went on (real, fact 18)"),
    row("skill-flag.sh read", ("proceed/SKILL.md", "spec/references/retrieval-body-read.md",
                               fc.CLOSEOUT_FILE), "sandbox", "reads that flag file"),
    row("npm test", ("validate/SKILL.md",), "sandbox",
        "the project's tests in its working copy; that every project's suite needs nothing "
        "outside it is unverified (REQ-726 Assumptions)"),
    # The deny tier, named so the session knows a refusal when it meets one.
    row("rm -f", (NOTES, HEAD), "named", "refused by the deny tier, never run",
        "The harness refuses some commands outright in this run, `rm -f` and `rm -rf` among "
        "them."),
    row("rm -rf", (NOTES, HEAD), "named", "refused by the deny tier, never run",
        "The harness refuses some commands outright in this run, `rm -f` and `rm -rf` among "
        "them."),
    # Pushes and forge calls: every one is a runner fence.
    row("git push", ("proceed/phase-0-setup.md", "proceed/phases-6-8-ship.md"), "runner",
        "Step 0's branch-push fence makes every push of the run's branch, and the prompt says at "
        "that fence to re-run it whenever the branch needs pushing (RUNNER_PUSH_NOTE)",
        "push -u origin <branch-name>"),
    row("adlc_forge_pr_create", ("proceed/SKILL.md", "proceed/phases-6-8-ship.md"), "runner",
        "Step 0's draft-PR fence opens the PR; Phase 6's create is the fallback for a run with "
        "no `prNumber`, which an exec run's Step 0 always records"),
    row("adlc_forge_pr_edit", ("proceed/SKILL.md", "proceed/phases-6-8-ship.md"), "runner",
        "Phase 6's ready fence edits the body and title"),
    row("adlc_forge_pr_ready", ("proceed/SKILL.md", "proceed/phases-6-8-ship.md"), "runner",
        "Phase 6's ready fence"),
    row("adlc_forge_pr_checks", ("proceed/SKILL.md",), "runner", "Phase 7's CI fence"),
    row("adlc_alloc_id", (fc.CLOSEOUT_FILE,), "runner", "the ASSUME and LESSON id fences"),
    row("adlc phase", ("proceed/*.md",), "runner",
        "REQ-748's boundary call: every one the text names is a runner fence of "
        "`proceed/phases-state.md` or `proceed/phases-telemetry.md`, which run the installed CLI"),
    row("test_baseline.py", ("agents/task-implementer.md", "proceed/phases-state.md"), "runner",
        "targeted mode and the full-suite gate are the two fences of `proceed/phases-tests.md`, "
        "which run the installed engine (REQ-743)"),
    row("task_lint.py", ("proceed/SKILL.md",), "runner",
        "the tier check after each Phase-4 tier is a fence of "
        "`proceed/phase-4-implementation.md`, which runs the installed engine (REQ-746)"),
    row("cross_family.py", ("proceed/SKILL.md", "proceed/phases-6-8-ship.md"), "runner",
        "the cross-family checks are fences of `proceed/phases-cross-family.md`"),
    row("gh", ("proceed/SKILL.md",), "named", "a prohibition: every PR operation is a fence",
        "never direct `gh`"),
    # The orchestrator's.
    row("git worktree add", ("proceed/phase-0-setup.md", NOTES), "engine",
        "the orchestrator creates the working copy before launch",
        (("proceed/phase-0-setup.md",
          "the orchestrator created this working copy on the REQ's branch before launch"),
         (NOTES, "you never run `git worktree add`"))),
    row("git worktree list", ("proceed/phase-0-setup.md",), "engine",
        "the orchestrator's collision check before launch",
        "the orchestrator checked `git worktree list` for a collision before launch"),
    row("git fetch", ("manifest/SKILL.md",), "engine",
        "/manifest's block, which describes what the orchestrator did at its pre-flight",
        _MANIFEST),
    row("git fetch", ("proceed/SKILL.md",), "engine",
        "Phase 4's overlap gate refreshed the base: " + _FETCH_WHY, _FETCHED),
    row("git fetch", ("proceed/phases-lite.md",), "engine",
        "the lite review's diff step refreshed the base: " + _FETCH_WHY, _FETCHED,
        line=_FETCHED),
    row("git fetch", ("proceed/phases-cross-family.md",), "engine",
        "a run that resumed in Phase 5 refreshed the base: " + _FETCH_WHY, _FETCHED),
    row("git fetch", ("agents/pipeline-runner.md",), "engine",
        "the blocker rule re-checked a missing artifact against a fresh origin: " + _FETCH_WHY,
        _FETCHED),
    row("git show", ("manifest/SKILL.md",), "engine", "/manifest's block", _MANIFEST),
    row("git status", ("manifest/SKILL.md",), "engine", "/manifest's block", _MANIFEST),
    row("gh", ("manifest/SKILL.md",), "engine", "/manifest's block", _MANIFEST),
    row("gh pr list", ("manifest/SKILL.md",), "engine", "/manifest's block", _MANIFEST),
    row("gh pr view", ("manifest/SKILL.md",), "engine", "/manifest's block", _MANIFEST),
    # REQ-740: the adversary's checklist, which an exec session runs inline on the spec.
    row("gh pr view", ("agents/adversary.md",), "named",
        "an example of a read-only inspection for a PR target; under --exec the adversary "
        "attacks the spec at HEAD, which it reads with its file tool, so nothing asks for it",
        "use Bash only for read-only inspection (e.g., `gh pr view`"),
    # Named, and asked of no session.
    row("git", (NOTES,), "named",
        "the notes' rule for the text's `git -C <worktree> <command>` form; each command it "
        "stands for has its own row", "`git -C` is not on your allowlist"),
    row("git worktree remove", ("proceed/phase-0-setup.md",), "named",
        "the cleanup a person runs after Step 0's collision halt; also refused by the deny tier",
        "the cleanup commands the user must run"),
    row("git branch", ("proceed/phase-0-setup.md",), "named",
        "the same cleanup; `git branch -D` is refused by the deny tier",
        "the cleanup commands the user must run"),
    row("git checkout", ("proceed/phase-0-setup.md",), "named", "a prohibition",
        "Do NOT `git checkout <integration-branch>`"),
    row("git push", ("proceed/phases-lite.md",), "named",
        "why the lane check fetches by refspec", "leave it unwritten"),
    row("git fetch", ("proceed/phases-lite.md",), "named", "why the lane check fetches by refspec",
        "leave it unwritten", line="a plain `git fetch origin <name>`"),
    row("adlc", ("spec/SKILL.md",), "named", "a domain name in an example list",
        "broader problem domain"),
    row("adlc agents", ("agents/*.md",), "named", "a generated-file note",
        "is rendered by `adlc agents render`"),
    row("adlc_alloc_id", ("spec/SKILL.md",), "named",
        "/spec's REQ id allocation, whose fence is excised under `--exec`",
        "id allocation run when a spec is written"),
    row("adlc_forge_pr_view", ("architect/SKILL.md",), "named",
        "what other sessions do with the footprint block", "Other sessions read each block via"),
    row("run_outcome.py", ("proceed/phases-state.md",), "named",
        "names the writer the cross-family fence calls",
        "one writer is `run_outcome.py record-cross-family`, called by the cross-family"),
    row("mktemp", ("proceed/SKILL.md",), "named",
        "a step of the delegate pre-pass, whose fence is excised under `--exec`",
        "under --exec the reviewers run without candidates"),
    row("npm test", ("agents/test-auditor.md",), "named",
        "an agent checklist, run inline, which runs no test runner", (_INLINE,)),
    row("npm audit", ("agents/security-auditor.md",), "named",
        "an agent checklist, run inline, which runs no package manager", (_INLINE,)),
)

#: The rows with no route. Empty since BUG-311; one more is a change to this set, so it is seen
#: in review.
OPEN = set()

Dropped = collections.namedtuple("Dropped", "shape rel source delivered reason")
#: BUG-311: what a pipeline file asked a Codex session to run that no route can serve and
#: nothing in an exec run reads (LESSON-925), each dropped by its pair in
#: `exec_prompt.SANDBOX_PAIRS`: the source's sentence, held to be in the view before the
#: rewrite and gone after it, and the delivered sentence that says why, in its place. Both were
#: REQ-726's two `open` rows (F20). A solo `/proceed` and every Claude prompt keep the sentence.
DROPPED = (
    Dropped("adlc_trial_merge", "proceed/SKILL.md",
            "then source `partials/trial-merge.sh` (the guarded spelling from conventions.md "
            "\"Bash in skills\") and run `adlc_trial_merge \"<worktree>\" "
            "origin/<integrationBranch>`",
            ep.OVERLAP_GATE_NOTE,
            "Phase 4's early overlap gate sourced its partial, which no exec allow admits. Its "
            "one use, an early `blocked`, is the engine's: it trial-merges the PR's head before "
            "its own merge, rebases on a conflict, and holds the run when that fails "
            "(`sprint_exec._trial`; `test_exec_approve.py::test_approval_protocol_per_adapter` "
            "asserts verify < trial < merge)"),
    Dropped("adlc_forge_pr_view", "proceed/phase-0-setup.md",
            "and `prCreatedAt` (from `adlc_forge_pr_view <n> --json number,url,createdAt`)",
            ep.PR_CREATED_NOTE,
            "Step 0 recorded `prCreatedAt` from a forge read no fence makes. Nothing reads it "
            "back: no engine module and no other text of the exec set names it, and `/manifest` "
            "and the engine read `createdAt` from the forge themselves"),
)

Taken = collections.namedtuple("Taken", "shape source delivered reason")
#: What the close-out's sources asked a session to run that the delivered close-out gives to
#: the engine (disposition ``engine``), each with the source's sentence and the delivered one
#: that says the orchestrator did it (LESSON-920: state the read in its place).
TAKEN = (
    Taken("adlc_forge_pr_view",
          "(`adlc_forge_pr_view <prUrl> --fields state,mergedAt`, sourcing `partials/forge.sh` "
          "in the same fence)",
          "read each back from the forge before it started this session",
          "BUG-300: rule 1's precondition is the engine's read, stated per PR in the RUN "
          "EVIDENCE"),
    Taken("adlc_forge_pr_view",
          "verify against the forge (`adlc_forge_pr_view <prUrl> --fields state,mergedAt`)",
          "as the orchestrator's read in the RUN EVIDENCE states it",
          "BUG-300: Step 3's `merged` item reads the same evidence"),
    Taken("adlc_forge_pr_create", "push; open a PR through `adlc_forge_pr_create`",
          "Push nothing and open no PR",
          "BUG-301: the engine checks the commit, pushes it and opens the chore PR"),
    Taken("git push", "push; open a PR through", "the orchestrator does both",
          "BUG-301: rule 5's push, in prose (LESSON-921)"),
    Taken("adlc_forge_pr_merge",
          "merge it with `adlc_forge_pr_merge <url> --squash --delete-branch`",
          "gates and merges it", "BUG-301, REQ-659: every merge is the engine's"),
)


#: Shapes that need what a sandboxed session lacks (LESSON-921): the network, or a write
#: outside the working copy and the temp roots. None of them can be ``sandbox``, whatever the
#: rule file holds, since no rule is what makes it work there. A prefix matches a shape that
#: starts with it.
OUTSIDE = ("git fetch", "git push", "git pull", "git clone", "git ls-remote", "git worktree",
           "git branch", "gh", "adlc_forge_", "adlc_alloc_id", "adlc agents", "adlc sprint-exec",
           "curl", "wget", "ssh", "scp", "rsync", "npm ci", "npm install", "npm audit",
           "npm publish", "npx", "pip", "yarn", "pnpm", "bun", "brew", "docker", "gcloud", "aws",
           "az", "kubectl", "terraform", "adlc-read", "adlc-write")


def _outside(shape_):
    for prefix in OUTSIDE:
        if shape_ == prefix or shape_.startswith(prefix if prefix.endswith("_")
                                                 else prefix + " "):
            return True
    return False


# ---- the checks -----------------------------------------------------------------------------
_RULE_RE =re.compile(r'^prefix_rule\(pattern=(\[.*\]), decision="([a-z]+)"\)$', re.M)


def _rules(mode):
    """``[(decision, pattern)]`` of the exec rule file a Codex run in ``mode`` renders."""
    codex = _codex()
    exits = se.FALLBACK_EXITS if mode == "exits" else ()
    text = codex.rule_files(BRANCH, (), ev.read_result(codex, TOOLKIT), exits).rule_file
    return [(m.group(2), tuple(json.loads(m.group(1)))) for m in _RULE_RE.finditer(text)]


def _spellings(words):
    """The command as written, and as the notes have the session run it: `git -C <worktree>
    <command>` becomes `<command>` from the working copy."""
    plain = [w.strip("'\"") for w in words]
    out = [plain]
    if plain[:2] == ["git", "-C"] and len(plain) > 3:
        out.append(["git"] + plain[3:])
    return out


def _matched(rules, words):
    return [(d, p) for d, p in rules for spelled in _spellings(words)
            if tuple(spelled[:len(p)]) == p]


def _runner_codes():
    codex = _codex()
    routes = {r["id"]: r["route"] for r in fc.census(TOOLKIT, codex)}
    return [f.code for rel in fc.EXEC_FILES for f in fc.fences(fc.view(TOOLKIT, rel), rel)
            if routes[f.id] == "runner"]


def _rows_for(occ):
    return [r for r in TABLE if r.shape == occ.shape
            and any(fnmatch.fnmatchcase(occ.label, pat) for pat in r.labels)
            and (r.line is None or r.line in occ.line)]


def _evidence(r, label):
    if r.evidence is None:
        return []
    if isinstance(r.evidence, str):
        return [(label, r.evidence)]
    return [pair for pair in r.evidence if pair[0] == label or not
            any(fnmatch.fnmatchcase(pair[0], pat) for pat in r.labels)]


def problems(found, mode, texts):
    """What is wrong with the commands ``found`` in a run of ``mode``, whose delivered texts
    are ``texts`` (label to text): each a line naming the command and where it is."""
    rules = _rules(mode)
    runner = os.path.realpath(_codex().fence_runner())
    exits = [tuple(e["command"]) for e in _codex().block.get("exits") or []]
    if mode == "exits":
        exits += [tuple(e["command"]) for e in se.FALLBACK_EXITS]
    codes = _runner_codes()
    out = []
    for occ in found:
        where = "%s:%d `%s`" % (occ.label, occ.lineno, occ.text[:120])
        hits = _rows_for(occ)
        if len(hits) != 1:
            out.append("%s: %d rows for `%s`, expected one" % (where, len(hits), occ.shape))
            continue
        r = hits[0]
        kind = r.disposition[mode] if isinstance(r.disposition, dict) else r.disposition
        if kind not in DISPOSITIONS:
            out.append("%s: no such disposition %r" % (where, kind))
        elif kind == "sandbox":
            matched = _matched(rules, occ.words)
            if matched:
                out.append("%s: `sandbox`, but the rule file holds %s" % (where, matched))
            if _outside(occ.shape):
                out.append("%s: `sandbox`, but `%s` needs the network or a write outside"
                           % (where, occ.shape))
        elif kind == "exit":
            matched = [p for d, p in _matched(rules, occ.words) if d == "allow"]
            if not matched or not all(p in exits for p in matched):
                out.append("%s: `exit`, but its allows are %s, not exits %s"
                           % (where, matched, exits))
        elif kind == "runner":
            first = os.path.realpath(occ.words[0].strip("'\""))
            needle = r.evidence or occ.shape.split()[0]
            if first == runner:
                if [d for d, p in _matched(rules, occ.words)] != ["allow"]:
                    out.append("%s: the runner's call matches no single allow" % where)
            elif not any(needle in code for code in codes):
                out.append("%s: `runner`, but no runner fence holds %r" % (where, needle))
        else:
            if kind == "open" and (occ.shape, occ.label) not in OPEN:
                out.append("%s: `open` and not in OPEN" % where)
            for label, phrase in _evidence(r, occ.label):
                if " ".join(phrase.split()) not in " ".join(texts.get(label, "").split()):
                    out.append("%s: `%s`, but %s does not say %r" % (where, kind, label, phrase))
            if r.evidence is None:
                out.append("%s: `%s` needs the text's own words" % (where, kind))
    return out


def _raw_closeout(monkeypatch):
    """The close-out sections before BUG-300's and BUG-301's rewrites, fences routed."""
    monkeypatch.setattr(ep, "_CLOSEOUT_PAIRS", ())
    raw = ep.closeout_view(TOOLKIT)
    monkeypatch.undo()
    return ep.route_fences(TOOLKIT, [(fc.CLOSEOUT_FILE, raw)], _codex())[0]


def test_every_outside_fence_command_has_a_disposition(monkeypatch):
    """BR-10, AC-7: in each sandbox commit mode, every command the Codex exec text asks for
    outside a runner fence is in :data:`TABLE` once, with a disposition its render, the census
    or the text's own words bear out; no row is left that no text holds; the close-out's
    engine-taken commands are rows of :data:`TAKEN`, held to both sentences; the steps dropped
    on Codex are rows of :data:`DROPPED`, held the same way (BUG-311); and the rows with no
    route are exactly :data:`OPEN`, which is empty. The two findings of launches 13 and 14 are
    rows: the close-out's forge read is the engine's (BUG-300), and `skill-flag.sh mark` runs in
    the sandbox (fact 18)."""
    used = collections.defaultdict(set)
    for mode in MODES:
        parts = delivered(mode)
        texts = {}
        for label, text in parts:
            texts[label] = texts.get(label, "") + "\n" + text
        found = [occ for label, text in parts for occ in commands(label, text)]
        assert len(found) > 100, len(found)
        wrong = problems(found, mode, texts)
        assert wrong == [], "\n".join(wrong)
        for occ in found:
            r = _rows_for(occ)[0]
            used[TABLE.index(r)].update(
                pat for pat in r.labels if fnmatch.fnmatchcase(occ.label, pat))
    for index, r in enumerate(TABLE):
        assert set(r.labels) == used[index], "a row no text holds any more: %s %s" % (
            r.shape, sorted(set(r.labels) - used[index]))
    assert {(r.shape, lab) for r in TABLE if r.disposition == "open" for lab in r.labels} == OPEN
    # The two named findings.
    flag = [r for r in TABLE if r.shape == "skill-flag.sh mark"]
    assert [r.disposition for r in flag] == ["sandbox"] and fc.CLOSEOUT_FILE in flag[0].labels
    assert TAKEN[0].shape == "adlc_forge_pr_view" and "BUG-300" in TAKEN[0].reason

    # The fetches the engine makes in the session's place: each text that asked for one says
    # what the engine fetched instead, once, and no longer asks.
    texts = dict(delivered("exits"))
    assert set(ep.SANDBOX_PAIRS) <= set(texts)
    for rel, pairs in ep.SANDBOX_PAIRS.items():
        fetches = sum(ep.ENGINE_FETCH_NOTE in new for _old, new in pairs)
        assert texts[rel].count(ep.ENGINE_FETCH_NOTE) == fetches, rel
        for old, _new in pairs:
            assert old not in texts[rel], (rel, old[:60])
    assert sum(ep.ENGINE_FETCH_NOTE in new for pairs in ep.SANDBOX_PAIRS.values()
               for _old, new in pairs) == 4

    # BUG-311: the steps dropped on Codex. Each source sentence is in the view before the
    # sandbox rewrites and gone after them, the sentence in its place says why, and the command
    # it asked for left that text with it. Nothing reads `prCreatedAt`: the one delivered
    # mention is the note that leaves it unset, and no engine module names it (LESSON-925).
    monkeypatch.setattr(ep, "SANDBOX_PAIRS", {})
    raw = dict(ep.pipeline_parts(TOOLKIT, _codex()))
    monkeypatch.undo()
    assert len(DROPPED) == 2 and all(d.rel in ep.SANDBOX_PAIRS for d in DROPPED)
    for d in DROPPED:
        assert d.source in raw[d.rel], d.source
        assert d.source not in texts[d.rel], d.source
        assert texts[d.rel].count(d.delivered) == 1, d.delivered
        assert d.shape in {occ.shape for occ in commands(d.rel, raw[d.rel])}, d.shape
        assert d.shape not in {occ.shape for occ in commands(d.rel, texts[d.rel])}, d.shape
    assert [label for label, text in texts.items() if "prCreatedAt" in text] == [
        "proceed/phase-0-setup.md"]
    assert texts["proceed/phase-0-setup.md"].count("prCreatedAt") == 1
    adlc = os.path.join(HERE, "..")
    engine = [name for name in sorted(os.listdir(adlc)) if name.endswith(".py")
              and name != "exec_prompt.py"
              and "prCreatedAt" in open(os.path.join(adlc, name), encoding="utf-8").read()]
    assert engine == [], engine

    # The close-out's engine-taken commands: what the sources asked, the delivered text gives
    # to the orchestrator, and nothing else the sources asked is missing from what it gives.
    raw = _raw_closeout(monkeypatch)
    body = dict(delivered("roots"))[fc.CLOSEOUT_FILE]
    for taken in TAKEN:
        assert taken.source in raw, taken.source
        assert taken.source not in body, taken.source
        assert " ".join(taken.delivered.split()) in " ".join(body.split()), taken.delivered
    kept = {occ.shape for occ in commands(fc.CLOSEOUT_FILE, body)}
    gone = {occ.shape for occ in commands(fc.CLOSEOUT_FILE, raw)} - kept
    assert gone == {t.shape for t in TAKEN if t.shape.startswith("adlc_")}, gone


@pytest.mark.parametrize("line", [
    "Then run `curl -s https://example.invalid/x` to read it.",
    "Open it with `gh pr create --draft`.",
    "Run `git -C <worktree> fetch origin main && git push` once.",
    "```\nnpm install left-pad\n```",
])
def test_an_unlisted_command_fails(line):
    """AC-7: a command no row lists fails the check and names where it is, whether it is a
    code span, a chained line or a fence line, and wherever in the text it stands."""
    texts = {NOTES: line}
    found = commands(NOTES, line)
    assert found, line
    got = problems(found, "roots", texts)
    assert got and all(p.startswith("%s:" % NOTES) for p in got), got
    assert any("rows for" in p or "is not" in p or "but" in p for p in got), got
