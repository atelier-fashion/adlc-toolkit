#!/usr/bin/env python3
"""exec_prompt — the bytes an exec run delivers on stdin (REQ-659 BR-6, BR-7, BR-14, BR-24).

The prompt is derived from skills that change every week, so it fails closed. Each
excision is a heading-to-delimiter cut, and each rewrite an ``(old, new)`` pair whose
``old`` must occur exactly once: a changed sentence stops the launch and fails the test,
naming the anchor, rather than leaving a merge instruction in front of an unattended
model. The scan then reads the final bytes.

Every allowlist is a full-line regex, never a substring and never a line number, so an
edit that shifts lines neither hides a new mention nor strands an old one.

Sources are read from the toolkit install and the primary path, never a working copy
(BR-17). The one ``!`` line is replaced by its text, not run. Standard library only.
"""

import os
import re
import secrets

import harness_adapter as ha

PIPELINE_SOURCES = ("proceed/phases-state.md", "proceed/phases-telemetry.md",
                    "proceed/phase-0-setup.md", "proceed/phases-1-3-validation.md",
                    "proceed/phase-4-implementation.md", "proceed/phases-6-8-ship.md",
                    "proceed/phases-lite.md", "proceed/phases-cross-family.md",
                    "proceed/phases-arbiter.md", "proceed/phases-adversary.md",
                    "proceed/phases-tests.md", "proceed/phases-base-check.md",
                    "proceed/phases-panel-route.md")

#: Tokens no prompt may hold, with an empty allowlist (BR-24).
EMPTY_ALLOWLIST = ("adlc_forge_pr_merge", "gh pr merge", "az repos pr", "you own the merge",
                   "report `merged`", "pr-ready", "{merged")
#: The close-out prompt's further tokens (BR-14), plus the stored deploy command.
CLOSEOUT_EMPTY = ("worktree remove", "branch -D", "--force-with-lease", "./deploy.sh",
                  "terraform apply", "terraform destroy")

ETHOS_LINE = re.compile(r"^!`test -s \.adlc/ETHOS\.md && cat \.adlc/ETHOS\.md .*`$")

#: token -> full-line regexes that may carry it, pipeline prompt.
PIPELINE_ALLOW = {
    "/wrapup": (
        r"\*\*Applies when\*\*: Running `/proceed`, `/wrapup`, or any multi-phase skill\..*",
        r"- Strip a `--full` flag from the argument before any REQ-id parsing "
        r"\(the `/wrapup --close-out` precedent\)\..*",
        r"actor — `/wrapup --close-out` writes `status: \"ok\"`; the orchestrator that invoked it",
        r"flag; `lessonsWritten` the `/wrapup` lesson outcome \(recorded at the end of its Step 4\).*",
        r"4\. \*\*Determine the integration branch of each touched repo, then fetch it there\.\*\*.*"
        r"`/wrapup`, `/template-drift`.*",
        r"   \*\*The harness stamp \(REQ-648 BR-10\)\*\* is .*even when `/wrapup` or `/sprint`.*",
        r"   were: they are the record of what triage decided, and `/wrapup`'s escalation",
    ),
    "worktree remove": (
        r"       git -C '<repo-path>' worktree remove '<path>' .*",
    ),
}

#: The close-out prompt's: log prefixes and mentions, each anchored on its own content.
CLOSEOUT_ALLOW = {
    "/wrapup": (
        # The ETHOS line the pipeline prompt also allows: a fresh close-out launch opens with
        # the ETHOS text (REQ-662 ADR-32).
        r"\*\*Applies when\*\*: Running `/proceed`, `/wrapup`, or any multi-phase skill\..*",
        r"The target is the argument: whatever follows `/wrapup` in the invocation .*",
        r"Close-out mode exists for the actor that \*\*performed a merge it did not implement\*\*.*",
        r"- Name files: `ASSUME-xxx-slug\.md`\. Determine the next ID .*",
        r"  The reservation is PER-REPO scoped \(BR-12\): .*",
        r"   \*\*A miss refuses; it never falls back\.\*\* .*",
        r"   Capture stdout as the draft\. \*\*If `adlc-read` exits non-zero\*\*.*",
        r"6\. The success line `/wrapup: Lessons Learned drafted via the delegate` is emitted .*",
        r"- Emit `/wrapup: adlc-read unavailable — Claude drafting lesson directly` to stderr.*",
        r"A /wrapup lesson has a contrast only when a Phase-5 finding or a failing test backs it.*",
        r"- \*\*Allocate the next ID atomically via the global .*",
        r"- \*\*rc 0\*\* — the lesson passes\. On the delegated path, .*",
        r"Step 4's lesson outcome is now settled: .*",
    ),
}


class PromptBuildError(ValueError):
    """An anchor did not match, or a source is missing: nothing launches."""


class PromptRefused(ValueError):
    """The scan found a token: nothing launches (BR-24)."""

    def __init__(self, token, lineno, line):
        ValueError.__init__(self, "prompt refused: %r at line %d: %s"
                            % (token, lineno, line.strip()[:160]))
        self.token = token
        self.lineno = lineno
        self.line = line


class ExecPromptRefused(PromptRefused):
    """A fence in the delivered text has no route, or the text sends the model to a file the
    exec set lacks: nothing launches (REQ-682 BR-8). Recorded as ``exec_prompt_refused``."""

    def __init__(self, fence_id, statement, reason):
        detail = "; the first statement no allow admits: %s" % statement if statement else ""
        ValueError.__init__(self, "exec_prompt_refused: %s: %s%s" % (fence_id, reason, detail))
        self.token = "exec_prompt_refused"
        self.lineno = 0
        self.line = statement or ""
        self.fence_id = fence_id
        self.statement = statement
        self.reason = reason


def _read(root, rel):
    path = os.path.join(root, rel)
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise PromptBuildError("cannot read %s: %s" % (rel, exc))


def strip_frontmatter(text):
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5:].lstrip("\n")
    return text


def rewrite(text, rel, pairs):
    """Apply ``(old, new)`` pairs, each of which must occur exactly once."""
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            raise PromptBuildError("%s: anchor matched %d times, expected once: %s"
                                   % (rel, count, old[:90]))
        text = text.replace(old, new)
    return text


def cut_lines(text, rel, start, end=None):
    """Remove from the line equal to or starting with ``start`` up to ``end``.

    ``end`` is a predicate on a line: the first line after ``start`` for which it holds
    survives. With none the cut runs to the end of the text.
    """
    lines = text.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln == start or ln.startswith(start)]
    if len(hits) != 1:
        raise PromptBuildError("%s: section anchor matched %d times, expected once: %s"
                               % (rel, len(hits), start[:90]))
    first = hits[0]
    last = len(lines)
    if end is not None:
        for i in range(first + 1, len(lines)):
            if end(lines[i]):
                last = i
                break
        else:
            raise PromptBuildError("%s: no end for section %s" % (rel, start[:90]))
    return "\n".join(lines[:first] + lines[last:])


GATE_TEXT = """### The merge gate

**Gate**: `currentPhase` must be `8` and `7` must be in `completedPhases`.

You stop here, before any trial merge. The orchestrator that launched you performs every
one-way move after an operator approves it: you never merge, deploy, force-push or remove a
worktree, in either topology.

1. On a REQ still on the lite lane, run **The lane check** (`proceed/phases-lite.md`) first, so
   the halted state already reflects it. A failure escalates.
2. Write `status: "awaiting_approval"` and this `approval` object to `pipeline-state.json`:
   `{ "action": "merge", "repos": [<every touched repo id>], "prs": [<every touched repo's PR
   url>], "deploy": <true when the spec says deployable, else false>, "requestedAt": "<now>" }`.
   Everything you write there is display data: the orchestrator recomputes what it will do.
3. Do **not** append `8` to `completedPhases`, leave `completed` at `false`, and never set
   `repos[<id>].merged`. Those belong to the actors that perform the steps.
4. Exit. The first line of your final report is `Terminal state: awaiting_approval`, and it
   carries your Phase-5 findings, task list and PR URLs, which the close-out will draw on.

Your terminal vocabulary is `{awaiting_approval, blocked, failed}`. A blocker that needs a human
ends `blocked`, with `blockers` populated. Anything past automatic recovery ends `failed`, with
the detail in `notes`.
"""

_SKILL_PAIRS = (
    ("3. **Merge conflicts during rebase** (Phase 8 / wrapup) — surface conflicts and wait.",
     "3. **Merge conflicts during the Phase 7 rebase** — surface conflicts and stop."),
    ("# Merge order for Phase 8 when this repo is primary. If omitted, defaults to",
     "# Merge order when this repo is primary. If omitted, defaults to"),
    ("touched/untouched repos, prune untouched-sibling worktrees, rebuild",
     "touched/untouched repos, leave untouched-sibling working copies in place (the\n"
     "orchestrator removes them at cleanup), rebuild"),
    ("the **authoritative** gate is Phase 8 pre-merge.",
     "the **authoritative** gate is the orchestrator's, at approval."),
)

_STATE_PAIRS = (
    # REQ-748: Phase 8 is the orchestrator's under exec, so its two boundary calls are too.
    ("| Phase 8, after the merge and before the close-out skill | `carry`, which is R4 (Step 8b) |\n"
     "| Phase 8, after the close-out skill and before teardown | `end 8` (Step 8b, "
     "`proceed/phases-6-8-ship.md`) |\n",
     "| Phase 8 | none: the merge, R4 and the terminal record are the orchestrator's |\n"),
    ("`mergeOrder` is the list of touched repo ids in the order Phase 8 will merge them",
     "`mergeOrder` is the list of touched repo ids in the order the orchestrator will merge them"),
    ("7. **Per-repo writes during Phases 6–8**: when a PR is created, write its URL to "
     "`repos[id].prUrl`. When a PR merges, set `repos[id].merged = true`. These writes let a "
     "mid-Phase-8 interruption resume merges in order without double-merging.",
     "7. **Per-repo writes during Phases 6–7**: when a PR is created, write its URL to "
     "`repos[id].prUrl`. Never write `repos[id].merged`: the orchestrator does."),
    ("8. **On completion**: After Phase 8 (Wrapup) finishes, set `\"completed\": true` in the "
     "state file.",
     "8. **At the merge gate**: leave `\"completed\"` at `false`. The actors after you write it."),
)

_TELEMETRY_PAIRS = (
    ("engine (`solo` for a direct `/proceed`, `legacy` in subagent mode), a halt token,",
     "engine (`exec` in this run), a halt token,"),
    ("**R5 — the line itself.** Run it once at each terminal this run reaches: after\n"
     "Step 8b for `merged`, after Step 8c's note for `pr-ready`, at each legitimate\n"
     "halt before you stop (`blocked`, with the halt's token below), and on a `failed`\n"
     "terminal. A resumed run that reaches another terminal emits again; readers keep\n"
     "the latest line per REQ.",
     "**R5 — the line itself.** Run it at each legitimate halt before you stop\n"
     "(`blocked`, with the halt's token below) and on a `failed` terminal. The merge\n"
     "gate is not a terminal, so it writes no line."),
    ("--terminal \"<merged|pr-ready|blocked|failed>\" --engine \"<solo|legacy>\" --reason",
     "--terminal \"<blocked|failed>\" --engine exec --reason"),
)

_PHASE0_PAIRS = (
    ("Post-Phase-2, untouched repos will be marked `touched: false`, and Phase 2's prune removes "
     "each one's worktree and its branch.",
     "Post-Phase-2, untouched repos will be marked `touched: false`, and the orchestrator "
     "removes their working copies at cleanup."),
    # BUG-317: the orchestrator made every repo's working copy before launch, and removes each
    # one and its branch at cleanup, so under exec a lite REQ's siblings are left in place.
    ("and items 4 to 8a give it no worktree and no branch, no fetch and no draft PR. A lite REQ "
     "is single-repo by definition (a cross-repo REQ is always triaged `full`), so a sibling "
     "worktree here only becomes an empty `feat/REQ-xxx` branch the run never deletes. If an "
     "escalation's Phase 2 later gives a sibling a task, Phase 2 creates its worktree then.",
     "and item 8a opens no draft PR for it. The orchestrator made every repo's working copy "
     "before launch: leave a sibling's in place, the orchestrator removes it and its branch at "
     "cleanup."),
    ("`integrationBranch` is the value resolved in step 4 — Phase 6 (PR base) and Phase 8 "
     "(merge target) MUST read it from state, never re-derive or assume `main`.",
     "`integrationBranch` is the value resolved in step 4 — Phase 6 (PR base) MUST read it from "
     "state, never re-derive or assume `main`."),
)

_VALIDATION_PAIRS = (
    ("set `touched: false` and prune it with the fence below, which removes its worktree by the "
     "absolute path recorded in state and then deletes its branch, unless the branch holds a "
     "commit no `origin` branch has (BUG-317). Step 0 cut that branch for this REQ, and Phase 8 "
     "deletes branches only in touched repos, so a prune that removes only the worktree leaves an "
     "empty `feat/REQ-xxx` branch behind. `<repo-path>` is `repos[<id>].path`, `<worktree>` is "
     "`repos[<id>].worktree` and `<branch>` is `repos[<id>].branch`, each substituted inside its "
     "single quotes. The worktree remove refuses a worktree with uncommitted changes, and the "
     "branch is then left whole. A `kept` line names a branch with work of its own: leave it, and "
     "say so in the end-of-phase log. The prune touches no remote, and since BUG-318 an "
     "untouched sibling has nothing there. A sibling whose state records a `prNumber`, or whose "
     "branch is on `origin`, was pushed by a run whose Step 0 predates BUG-318: its branch and "
     "PR stay there, so name both in the end-of-phase log for the operator to delete.\n"
     "     ```sh\n"
     "     repo='<repo-path>'; wt='<worktree>'; br='<branch>'\n"
     "     git -C \"${repo}\" worktree remove \"${wt}\" && if ! git -C \"${repo}\" rev-parse "
     "--verify -q \"refs/heads/${br}\" >/dev/null; then\n"
     "       printf 'pruned %s: no branch %s to delete\\n' \"${repo}\" \"${br}\"\n"
     "     elif own=$(git -C \"${repo}\" rev-list -n 1 \"refs/heads/${br}\" --not "
     "--remotes=origin) && [ -z \"${own}\" ]; then\n"
     "       git -C \"${repo}\" branch -D \"${br}\"\n"
     "     else\n"
     "       printf 'kept %s in %s: it holds a commit no origin branch has\\n' \"${br}\" "
     "\"${repo}\"\n"
     "     fi\n"
     "     ```",
     "set `touched: false` and rebuild `mergeOrder`; leave the working copy in place, the "
     "orchestrator removes it and its branch at cleanup."),
)

_SHIP_PAIRS = (
    ("# /proceed — Phases 6–8: Ship", "# /proceed — Phases 6–7: Ship"),
    ("into PRs (one per touched repo), sanity-check each PR, then merge in\n"
     "configured order, deploy, and capture knowledge via `/wrapup`. SKILL.md\n"
     "keeps a one-paragraph summary of each; the per-step PR body templates,\n"
     "merge sequencing, and terminal-state contract live here.",
     "into PRs (one per touched repo), sanity-check each PR, then stop at the\n"
     "merge gate. SKILL.md keeps a one-paragraph summary of each; the per-step\n"
     "PR body templates live here."),
    ("**Lite lane (REQ-652):** these phases run on a lite REQ too, with three\n"
     "differences, all detailed in `proceed/phases-lite.md`: Phase 6 uses the lite PR\n"
     "body (a `## Lane` section, no Tasks, Architecture or Reflection sections); Phase\n"
     "7 re-runs the lane check if it added commits; Phase 8 re-runs the lane check\n"
     "immediately before the trial-merge gate. A failed check escalates (or, for a\n"
     "forced-lite REQ in a solo run, is legitimate halt #4).",
     "**Lite lane (REQ-652):** these phases run on a lite REQ too, with three\n"
     "differences, all detailed in `proceed/phases-lite.md`: Phase 6 uses the lite PR\n"
     "body (a `## Lane` section, no Tasks, Architecture or Reflection sections); Phase\n"
     "7 re-runs the lane check if it added commits; the check runs last, immediately\n"
     "before `awaiting_approval` is written. A failed check escalates."),
    ("Continue to Phase 8 immediately.", "Continue to the merge gate immediately."),
)

_LITE_PAIRS = (
    ("  → Phase 8 (+ lane check before the trial merge) → /wrapup",
     "  → lane check → `awaiting_approval` (the merge gate)"),
    ("| Phase 8, immediately before the trial-merge gate | always; it is cheap and idempotent |\n"
     "| Phase 8, after any conflict-resolution commit | always, together with the trial-merge "
     "gate it re-runs |",
     "| Immediately before `awaiting_approval` is written | always; it is cheap and idempotent |"),
    ("because Phase 8 merges the remote head and a check of anything else certifies",
     "because the orchestrator merges the remote head and a check of anything else certifies"),
    ("(a cross-repo REQ is always triaged `full`), so on a fresh lite run Step 0\n"
     "   item 3 (`proceed/phase-0-setup.md`) makes the primary the only touched repo\n"
     "   and creates none in a sibling: no worktree, no branch (BUG-317). For every\n"
     "   non-primary repo: make sure state says `touched: false`, and skip its draft\n"
     "   PR; rebuild `mergeOrder` as the primary alone. A sibling that has a worktree\n"
     "   in state anyway (a run Step 0 began before BUG-317, or one whose lane Step 0\n"
     "   read as `full`) is pruned now with Phase 2's prune fence\n"
     "   (`proceed/phases-1-3-validation.md` Phase 2 item 3), which removes the\n"
     "   worktree and deletes the branch Step 0 cut for it: Phase 2 does not run on\n"
     "   this lane, and Phase 8 deletes branches only in touched repos. If an\n"
     "   escalation's Phase 2 later puts a task in a sibling, Phase 2's reconcile\n"
     "   step marks it touched again and creates its worktree then.",
     "(a cross-repo REQ is always triaged `full`). For every non-primary repo: set\n"
     "   `touched: false`, leave its working copy in place, the orchestrator removes it\n"
     "   and its branch at cleanup, and skip its draft PR; rebuild `mergeOrder` as the\n"
     "   primary alone. If an escalation's Phase 2 later puts a task in a sibling,\n"
     "   Phase 2's reconcile step marks it touched again."),
    ("### Phases 6–8 on the lite lane", "### Phases 6–7 on the lite lane"),
    ("- **Phase 8**: run **The lane check** immediately before the pre-merge\n"
     "  trial-merge gate. `/wrapup` then runs as usual; it writes an escalation\n"
     "  lesson only for a REQ that escalated (BR-14).",
     "- **The merge gate**: run **The lane check** immediately before\n"
     "  `awaiting_approval` is written."),
)

_PAIRS = {"proceed/phases-state.md": _STATE_PAIRS, "proceed/phases-telemetry.md": _TELEMETRY_PAIRS,
          "proceed/phase-0-setup.md": _PHASE0_PAIRS,
          "proceed/phases-1-3-validation.md": _VALIDATION_PAIRS,
          "proceed/phases-6-8-ship.md": _SHIP_PAIRS, "proceed/phases-lite.md": _LITE_PAIRS}

_UNATTENDED_PAIRS = (
    ("You are in SUBAGENT MODE — execute all phases sequentially, do not dispatch sub-agents.\n",
     ""),
    ("Use the WORKTREE PATH above verbatim for `git worktree add` in Phase 0. All later phases",
     "The orchestrator has created that worktree on branch `{branch}`, so Step 0 item 4b takes "
     "its same-branch reuse path; you never run `git worktree add`. All later phases"),
    ("The only sanctioned operation against the parent repo path is `gh pr merge` in Phase 8 "
     "single-repo topology; every other read/write/cd belongs inside the worktree. (See "
     "`agents/pipeline-runner.md` \"Worktree Isolation\" section for the canonical rules.)",
     "No operation against the parent repo path is sanctioned in this run; every read, write "
     "and cd belongs inside the worktree."),
    ("Follow all /proceed phases (0-8) exactly as documented.",
     "Follow all /proceed phases (0-7) exactly as documented."),
    ("Phase 8 merge ownership follows REQ topology: single-repo REQs — you own the merge and "
     "report `merged`. Cross-repo REQs — stop after Phase 7 and report `pr-ready` so the "
     "orchestrator can sequence merges per `mergeOrder`. Your final report MUST lead with one "
     "of `{merged, pr-ready, blocked, failed}`.",
     "You never merge. Stop at the merge gate; your final report MUST lead with "
     "`Terminal state: <awaiting_approval|blocked|failed>`."),
)

#: BUG-290: what a refused command means, and where scratch files go. Launch 9 of
#: ``codex-exec-manual.md`` chained ``rm -f /tmp/… && git add … && git commit …``: the harness
#: refused the line, and the session reported the commit blocked by the sandbox without running
#: it on a line of its own. One line, in the pipeline's notes and the close-out's head. A solo
#: ``/proceed`` reads neither: its deny tier asks a person, and no line is refused.
#:
#: BUG-304: the last sentence sends scratch files to the folder the engine makes in every
#: working copy (``exec_surfaces.SCRATCH_DIR``) and asks for no delete. It once said to remove
#: each with a plain ``rm``, which Claude's tier does not admit: the first Claude run's PR-body
#: file stayed in the tree, and the lite lane check refused the dirty tree.
REFUSED_LINE_NOTE = (
    "The harness refuses some commands outright in this run, `rm -f` and `rm -rf` among them. "
    "A refused line ran none of its commands, the allowed ones chained on it included. "
    "A refusal is not a sandbox failure and not a blocker, and it says nothing about the other "
    "commands on the line: run those again on a line of their own, leave the refused command "
    "out and do not retry it under another spelling, and report a blocker only for a command "
    "that fails when run that way. "
    "Never put a cleanup on the same line as a `git add`, a `git commit`, a push or a fence "
    "call. "
    "Write every scratch file, such as a body you pass with `--arg-file`, in `.adlc-scratch/` "
    "at the root of your working copy, never under `/tmp` and never elsewhere in the tree: the "
    "engine made that folder, git ignores everything in it, and the engine removes it with "
    "the working copy, so do not delete a scratch file and never commit one.\n")

#: BUG-291: what Git's `index.lock` failure means on a chained line. Launch 11 of
#: ``codex-exec-manual.md`` (fact 13) put ``git add … && git commit …`` at the end of a line that
#: began with ``git show … | rg …``. One command on it had no allow, so the whole line ran in
#: the sandbox, where Git cannot write a linked worktree's git directory, and the session
#: reported a blocker without running the two alone. No fence runner was on the line, so
#: nothing printed ``fence_run_sandboxed``: Git's own message was all the session had. One
#: line, after :data:`REFUSED_LINE_NOTE` wherever that goes, except in a run whose working copy
#: has the commit roots, where :data:`SANDBOX_COMMIT_NOTE` takes its place (REQ-726 BR-12). A
#: solo ``/proceed`` reads neither: it has no sandbox for a chained line to fall into, so the
#: sentence would be false there.
SANDBOXED_GIT_NOTE = (
    "A `git add` or a `git commit` chained after another command can run inside the harness's "
    "sandbox, where Git cannot write its index. "
    "It then fails with `index.lock` and `Operation not permitted`, and that command changed "
    "nothing. "
    "That is the sandbox and not a blocker: run `git add <paths>` on a line of its own, then "
    "`git commit` on a line of its own, and go on. "
    "Report a blocker only if one of them fails that way when run alone.\n")

#: REQ-726 ADR-8, BR-12: what Git's one non-fatal line means where the run's working copy has
#: the commit roots (``exec.sandboxCommit`` mode ``roots``, ``sprint_exec._sandbox_commit``).
#: There a `git commit` runs inside the sandbox whatever the line holds, so
#: :data:`SANDBOXED_GIT_NOTE`'s advice would be false, and this line takes its place. Real: the
#: hand runs of 2026-12-02 (``codex-exec-manual.md``, "REQ-726: a commit inside the sandbox")
#: committed under the thirteen roots, exited 0 and printed the ``packed-refs.lock`` line
#: (``AUTO_MERGE.lock`` under C2), and both sessions reported a commit that had landed as failed.
#: Git 2.54 tries to delete ``AUTO_MERGE`` on a commit and takes the packed-refs lock to do it.
#: Where the run fell back (mode ``exits``), and on a harness with no sandbox, the notes are
#: byte for byte what they were (BR-22).
SANDBOX_COMMIT_NOTE = (
    "Your `git add` and `git commit` run inside the harness's sandbox in this run, and a "
    "`git commit` there can print `error: Unable to create '…/packed-refs.lock': Operation not "
    "permitted`, or the same line for `'…/AUTO_MERGE.lock'`, and still exit 0: the commit "
    "landed, `git log -1` shows it, and that line is not a blocker, so go on.\n")

#: The sandbox commit modes a run records (``exec.sandboxCommit.mode``). None is a run with no
#: such record: a harness that does not sandbox what no rule matches, or an older record.
COMMIT_MODES = (None, "exits", "roots")

#: The exec notes' first two lines, which hold for the pipeline prompt alone: its argument, and
#: that its companion files are inlined. A fresh close-out launch carries the notes without
#: them (:func:`closeout_prompt`, REQ-662 ADR-32).
_PIPELINE_NOTES = """The argument to this pipeline is {req}, on branch `{branch}`.
Every companion file the text names is inlined in this prompt, so do not look for them on disk.
"""

#: The exec notes every session of a run reads, the pipeline prompt's after its two lines and a
#: fresh close-out launch's (REQ-662 ADR-32), up to :data:`REFUSED_LINE_NOTE`; the git note for
#: the session's commit mode follows them (:func:`git_note`).
_SHARED_NOTES = """`git -C` is not on your allowlist: where the text writes `git -C <worktree> <command>`, run `<command>` from your working copy.
Toolkit skills and agents are not loaded in this session. Wherever the text says to invoke `/<skill>`, or to follow a skill, reference or agent file, run `{runner} show <skill>/SKILL.md` (or `agents/<name>.md`, or the `references/` file the skill names) and follow what it prints. A file it refuses is not part of this run.
Dispatch no toolkit agent by name: none is loaded, and a name the Agent tool does not list runs a generic agent without the checklist. Run each agent's checklist inline from `{runner} show agents/<name>.md`, as the dispatch paragraph's inline arm says: an inline review reports findings only, applies no fixes, and runs no test runner, build tool, package manager or interpreter.
A fence shown as a `{runner} run <id>` call runs only that way. Replace each `'<…>'` stub with its value as one single-quoted literal, every `'` in it written `'\\''`, or pass a file with `--arg-file NAME=PATH`: the runner reads only a file inside your working copy, so write it in that copy's `.adlc-scratch/` folder, and never commit it. Run each such call as a command of its own, never chained after another command: a chained call can run inside the harness's sandbox, where it cannot push, fetch or write `<state>`. Exit 69 with a `fence_run_sandboxed:` line is that case and not a refusal: nothing ran, so run the same line again on its own; if it answers the same way a second time, report the line and stop. Exit 65 with a `fence_run_bad_value:` line means a value you passed has the wrong shape, such as a relative path where the fence takes an absolute one, or an `--arg-file` outside your working copy: nothing ran, so correct the value the line names and run the call again. For a PR number, 65 can also mean it is not the open PR of your working copy's branch: correct it from `repos[<id>].prNumber` in the state file and run the line once more, and if a second 65 names the same value, report it as a blocker and stop instead of retrying. Only exit 3 with an `opaque_entry_refused:` line is a refusal; the line the runner prints names the case, never the number alone. Never source a partial yourself: no allow admits `.` or `source`. Exit 3 with an `opaque_entry_refused:` line is the runner refusing, so report the line and stop as the gate protocol says.
Exit 75 with a `fence_run_unverified:` line means the runner could not read the forge to check that a PR number you passed is the open PR of your working copy's branch: nothing ran, so run the same line once more, and if it answers the same way, report it as a blocker and stop.
""" + REFUSED_LINE_NOTE

#: The pipeline prompt's exec notes for a run without the commit roots (:func:`exec_notes`).
_EXEC_NOTES = _PIPELINE_NOTES + _SHARED_NOTES + SANDBOXED_GIT_NOTE


def git_note(commit_mode=None):
    """The line after :data:`REFUSED_LINE_NOTE` for a run whose sandbox commit mode is
    ``commit_mode``: :data:`SANDBOX_COMMIT_NOTE` with the roots, else
    :data:`SANDBOXED_GIT_NOTE` (REQ-726 ADR-8). A mode outside :data:`COMMIT_MODES` stops the
    build: the prompt cannot say what is true for a run it cannot read."""
    if commit_mode not in COMMIT_MODES:
        raise PromptBuildError("unknown sandbox commit mode %r" % (commit_mode,))
    return SANDBOX_COMMIT_NOTE if commit_mode == "roots" else SANDBOXED_GIT_NOTE


def exec_notes(commit_mode=None):
    """The pipeline prompt's exec notes for ``commit_mode`` (:func:`git_note`). Without the
    roots they are :data:`_EXEC_NOTES` itself, so that text is the same object it was."""
    note = git_note(commit_mode)
    if note is SANDBOXED_GIT_NOTE:
        return _EXEC_NOTES
    return _PIPELINE_NOTES + _SHARED_NOTES + note


def ethos_text(toolkit, primary):
    """The primary path's vendored ETHOS, else the toolkit's own (BR-17)."""
    for path in (os.path.join(primary, ".adlc", "ETHOS.md"), os.path.join(toolkit, "ETHOS.md")):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        if text.strip():
            return text
    raise PromptBuildError("no ETHOS text at the primary path or in the toolkit")


def _render_bang_lines(text, rel):
    out = []
    for line in text.split("\n"):
        if line.startswith("!"):
            if not ETHOS_LINE.match(line):
                raise PromptBuildError("%s: a `!` line the engine does not render: %s"
                                       % (rel, line[:90]))
            out.append("(The ETHOS text is at the top of this prompt.)")
        else:
            out.append(line)
    return "\n".join(out)


def _proceed_body(toolkit):
    rel = "proceed/SKILL.md"
    text = strip_frontmatter(_read(toolkit, rel))
    text = _render_bang_lines(text, rel)
    text = rewrite(text, rel, _SKILL_PAIRS)
    lines = text.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln == "### Phase 8: Wrapup"]
    if len(hits) != 1:
        raise PromptBuildError("%s: the Phase 8 heading matched %d times" % (rel, len(hits)))
    end = next((i for i in range(hits[0] + 1, len(lines)) if lines[i] == "---"), None)
    if end is None:
        raise PromptBuildError("%s: no delimiter after Phase 8" % rel)
    lines[hits[0]:end] = GATE_TEXT.split("\n")
    text = "\n".join(lines)
    text = cut_lines(text, rel, "- **Merge conflicts**: If any feature branch has conflicts",
                     lambda ln: not ln.startswith("- **Merge conflicts**"))
    text = rewrite(text, rel, (("- **Partial merge recovery**: If the pipeline is interrupted "
                                "mid-Phase-8, resume by reading `pipeline-state.json` — the merge "
                                "loop walks `mergeOrder` and skips any repo where `merged: true`.",
                                "- **Merge conflicts**: A conflict at the Phase 7 rebase stops the "
                                "run: record it in `blockers` and stop. You never resolve one."),))
    return text


def _companion(toolkit, rel):
    text = strip_frontmatter(_read(toolkit, rel))
    text = rewrite(text, rel, _PAIRS.get(rel, ()))
    if rel == "proceed/phases-6-8-ship.md":
        marker = "\n---\n\n### Phase 8: Wrapup\n"
        if text.count(marker) != 1:
            raise PromptBuildError("%s: the Phase 8 section anchor moved" % rel)
        text = text[:text.index(marker)] + "\n"
    if rel == "proceed/phase-0-setup.md":
        text = cut_lines(text, rel, "9. When the pipeline completes",
                         lambda ln: ln.startswith("**Preflight verified**"))
    if rel == "proceed/phases-telemetry.md":
        text = cut_lines(text, rel, "**R4 — carry the run's state**",
                         lambda ln: ln.startswith("**R5 — the line itself.**"))
        text = rewrite(text, rel, (("R1 to R5; each is run where that step says",
                                    "R1 to R5, R4 being the orchestrator's; each is run where "
                                    "that step says"),))
    return text


#: What the fence runner accepts for a forge repository (`owner/name`); a slug outside it is
#: left out of the prompt, and the model resolves the repository itself, as before.
_FORGE_REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")
#: Two values the pipeline text leaves to the reader and only the orchestrator knows for sure
#: under exec: the forge repository of the primary repo, which the session cannot look up (a
#: local or mock origin has none to read), and which copy of `pipeline-state.json` a fence's
#: `<state>` names.
_FORGE_REPO_NOTE = ("The forge repository of this run's primary repo is `{forge_repo}`. Pass it "
                    "wherever a fence or the text asks for `<owner/repo>`; do not derive it from "
                    "the remote URL.\n")
_CLOCK_NOTE = ("You have no clock. Wherever the text asks for a timestamp, run "
               "`date -u +%Y-%m-%dT%H:%M:%SZ` and write what it prints; never write a time from "
               "memory.\n")
_STATE_NOTE = ("Wherever a fence takes `<state>`, pass `{state}`: the parent repository's copy of "
               "`pipeline-state.json`, which the fence runner writes for you and which is the one "
               "path outside your working copy this run names. Your own reads and writes of "
               "`pipeline-state.json` use the copy inside your working copy; the orchestrator "
               "merges the two when the session ends. Wherever a fence takes `<run-state>` "
               "(REQ-748's boundary call), pass that copy inside your working copy: the call "
               "checks and writes the gate there, and writes its run-outcome record to "
               "`{state}`.\n")


def unattended_block(toolkit, req, branch, repo_path, worktree, forge_repo=None, state=None,
                     commit_mode=None, runner=None):
    rel = "sprint/SKILL.md"
    text = _read(toolkit, rel)
    match = re.search(r"^```\nWORKTREE PATH \(mandatory\): <absolute-path>\n\n(.*?)^```$", text,
                      re.M | re.S)
    if match is None:
        raise PromptBuildError("%s: the dispatch block moved" % rel)
    block = match.group(1)
    pairs = [(old, new.replace("{branch}", branch)) for old, new in _UNATTENDED_PAIRS]
    block = rewrite(block, rel, pairs)
    block = rewrite(block, rel, (("Run the /proceed skill for REQ-xxx in the repository at "
                                  "[current repo path].",
                                  "Run the /proceed pipeline below for %s in the repository at %s."
                                  % (req, repo_path)),))
    head = "WORKTREE PATH (mandatory): %s\n\n" % worktree
    notes = exec_notes(commit_mode).replace("{req}", req).replace("{branch}", branch).replace(
        "{runner}", _runner(toolkit, runner))
    notes += _CLOCK_NOTE
    # A value the runtime scan would refuse (a repository named `wrapup-bot` holds `/wrapup`)
    # is left out like a slug of the wrong shape: the note is a help, and a launch it refuses
    # is worse than a session that resolves the value itself.
    if forge_repo and _FORGE_REPO.match(forge_repo):
        note = _FORGE_REPO_NOTE.replace("{forge_repo}", forge_repo)
        notes += "" if scan(note) else note
    if state:
        note = _STATE_NOTE.replace("{state}", state)
        notes += "" if scan(note) else note
    return head + block + notes


def _runner(toolkit, runner=None):
    """What a session calls the fence runner by, as the exec tiers admit it (REQ-682 ADR-8):
    ``runner``, the run's launcher under the system temp directory on an adapter declaring
    ``fence_runner_launcher: temp`` (copilot-exec-manual.md fact 3), else the runner's own
    absolute path."""
    return runner or os.path.join(os.path.realpath(toolkit), "tools", "adlc", "fence-run")


#: What a launcher the engine wrote (``exec_adapter.launcher_text``) sets, to its own path,
#: before it execs the runner: ``fence-run show`` names the runner by it in the lines it prints,
#: so a session reads the same call its prompt shows. Like :data:`SANDBOX_ENV`, it chooses which
#: words are printed and nothing that runs.
RUNNER_ENV = "ADLC_FENCE_RUNNER"


#: REQ-662 ADR-9: where the Step 0 branch push takes the runner route (a harness whose rules
#: have no exact form), this one sentence follows that fence's runner line. It is placed by
#: :func:`rewrite`, so it lands exactly once or the build stops.
RUNNER_PUSH_NOTE = ("A plain `git push` is refused on this harness, so the fence runner makes "
                    "this one push: re-run this line, with the same values, whenever you need "
                    "to push this branch.")


def _push_note(text, rel, view, rec, root, runner=None):
    """``text`` with :data:`RUNNER_PUSH_NOTE` under the runner line of the branch-push fence
    ``rec``, anchored on that line and its closing fence, matched exactly once."""
    import fence_census as fc
    import fence_run as fr
    fence = next((f for f in fc.fences(view, rel) if f.id == rec["id"]), None)
    if fence is None:
        raise PromptBuildError("%s: the branch push fence %s is not in the view"
                               % (rel, rec["id"]))
    call = fr.runner_call(rec, root, fr._placeholders_for(fence), runner)
    old = "%s%s\n%s```\n" % (fence.indent, call, fence.indent)
    return rewrite(text, rel, ((old, old + fence.indent + RUNNER_PUSH_NOTE + "\n"),))


def route_fences(toolkit, parts, adapter=None, runner=None):
    """``parts`` (``(rel, view)`` pairs) with every fence in its route's form (REQ-682).

    The census is ``adapter``'s, computed once, from the toolkit, over the same views
    (REQ-662 ADR-8). With no adapter it is the merge over every exec-capable adapter, which
    routes a fence ``runner`` wherever any adapter does. A fence with no route raises
    :class:`ExecPromptRefused`, naming it and the first statement no allow admits, before any
    byte reaches a model (BR-8). With an adapter, a branch-push fence routed ``runner`` gains
    :data:`RUNNER_PUSH_NOTE` (REQ-662 ADR-9). ``runner`` is what each runner line calls
    (:func:`_runner`): the run's launcher, or by default the runner itself.
    """
    import fence_census as fc
    import fence_run as fr
    try:
        records = fc.census(toolkit, adapter)
    except fc.CensusError as exc:
        raise PromptBuildError(str(exc))
    root = os.path.realpath(toolkit)
    out = []
    for rel, text in parts:
        try:
            routed = fr.rewrite_text(text, rel, records, root, runner)
        except fc.CensusError as exc:
            bad = [r for r in records if r["route"] == "unrouted" and
                   r["id"].startswith(rel + "#")]
            if not bad:
                raise PromptBuildError(str(exc))
            refused = bad[0].get("refused") or []
            raise ExecPromptRefused(bad[0]["id"], refused[0] if refused else None,
                                    bad[0]["reason"])
        if adapter is not None:
            for rec in records:
                if rec["route"] == "runner" and rec.get("push") == fc.BRANCH_PUSH and \
                        rec["id"].startswith(rel + "#"):
                    routed = _push_note(routed, rel, text, rec, root, runner)
        out.append(routed)
    return out


#: REQ-726 TASK-302, BR-10: the variable the engine sets in its child's environment, to
#: ``sandbox``, on a harness that runs what no rule matches inside a sandbox, and on no other.
#: ``fence-run show`` reads it to give a file the same :data:`SANDBOX_PAIRS` the prompt has. It
#: chooses which words a session reads, never what runs.
SANDBOX_ENV = "ADLC_EXEC_UNMATCHED_DEFAULT"

#: What the engine did in place of the session's own `git fetch`. On such a harness a fetch
#: runs inside the sandbox, where it has no network and cannot write `FETCH_HEAD` (real:
#: ``codex-exec-manual.md`` fact 8), so the engine fetches the integration branch from the
#: primary path before each pipeline launch and relaunch (``sprint_exec._fetch_for_launch``).
ENGINE_FETCH_NOTE = ("The orchestrator fetched `origin/<integrationBranch>` before this "
                     "launch, so use that ref as it stands and do not run `git fetch` "
                     "yourself: inside the harness's sandbox a fetch has no network and cannot "
                     "write `FETCH_HEAD`, so it fails.")
#: :data:`ENGINE_FETCH_NOTE` for a launch whose fetch by the engine failed (REQ-726 Phase 5,
#: LESSON-920): the prompt says what the engine did, never a fetch it did not make.
ENGINE_FETCH_FAILED_NOTE = ("The orchestrator's fetch of `origin/<integrationBranch>` failed "
                            "before this launch, so that ref may be stale: use it as it stands, "
                            "and still do not run `git fetch` yourself: inside the harness's "
                            "sandbox a fetch has no network and cannot write `FETCH_HEAD`, so "
                            "it fails.")

#: REQ-747 BR-11: the rolling base check on such a harness. Its fetch cannot run in the
#: sandbox, so the check uses the ref the orchestrator fetched before the launch (when that
#: fetch succeeded) and records that it fetched nothing. Not :data:`ENGINE_FETCH_NOTE`: this
#: pair replaces no `git fetch` the text asks for, the fence's own fetch is the engine's.
BASE_CHECK_SANDBOX_NOTE = ("`<context>` is `exec-sandboxed` in this run: inside the harness's "
                           "sandbox a fetch has no network, so the check fetches nothing and "
                           "trial-merges `origin/<integrationBranch>` as the orchestrator "
                           "fetched it before this launch, and its entry records "
                           "`fetched: false`.")
#: BUG-311: what a session on such a harness reads in place of Phase 4's early overlap gate.
#: The gate sources a partial, which no exec allow admits, and its one use, an early `blocked`,
#: is the engine's: it trial-merges the PR's head before its own merge (``sprint_exec._trial``),
#: rebases on a conflict and holds the run when that fails (LESSON-925: the step is dropped).
OVERLAP_GATE_NOTE = ("Under `--exec` you do not run this early gate: it sources "
                     "`partials/trial-merge.sh`, and no allow here admits `.` or `source`. Go "
                     "straight to implementing. The orchestrator runs the authoritative gate "
                     "itself before it merges: it trial-merges the PR's head against "
                     "`origin/<integrationBranch>` in a detached worktree of its own, and on a "
                     "conflict rebases the branch or holds the run `blocked`.")
#: BUG-311: Step 0's record of the draft PR on such a harness. `prCreatedAt` came from a forge
#: read no fence makes, and nothing reads it back: `/manifest` and the engine read `createdAt`
#: from the forge themselves (LESSON-925: the step is dropped).
PR_CREATED_NOTE = ("Then record `repos[<id>].prUrl` and `prNumber` into `pipeline-state.json` "
                   "(under `--exec` leave `prCreatedAt` unset: the forge read it takes is in "
                   "no fence here, and nothing reads it back),")

#: Per file, the sentences that ask a session for a `git fetch`, each replaced by
#: :data:`ENGINE_FETCH_NOTE` on a sandboxing harness only (:func:`sandbox_rewrite`). Each ``old``
#: must occur exactly once, so a changed sentence stops the build. Phase 4's overlap gate, the
#: lite review's diff step and a Phase 5 resume are in the pipeline prompt; the pipeline
#: runner's blocker rule is what ``fence-run show agents/pipeline-runner.md`` prints. Two more
#: drop a step no route can serve and nothing in the run reads (BUG-311): Phase 4's overlap
#: gate itself, whose fetch's pair it shares (:data:`OVERLAP_GATE_NOTE`), and Step 0's
#: `prCreatedAt` (:data:`PR_CREATED_NOTE`).
SANDBOX_PAIRS = {
    "proceed/SKILL.md": (
        ("Before implementing, `git -C <worktree> fetch origin <integrationBranch>` (refresh "
         "the base — the Step-0 fetch is stale by now), then source `partials/trial-merge.sh` "
         "(the guarded spelling from conventions.md \"Bash in skills\") and run "
         "`adlc_trial_merge \"<worktree>\" origin/<integrationBranch>`. On **rc=1** (real "
         "conflict) with an in-flight REQ ranked **ahead** in `/manifest`'s verdict → return "
         "the `blocked` terminal now, rather than sinking implementation effort into a branch "
         "that must rebase (BR-9). **rc=0** (clean — including a footprint overlap that merges "
         "clean) does NOT block (BR-7); **rc=2/3** (precondition / unfetched ref) is a setup "
         "error, not a conflict — surface it, never as `blocked`. This early gate is "
         "best-effort (an overlapping branch may not have code yet); the **authoritative** "
         "gate is the orchestrator's, at approval. If the Step-0 `/manifest` verdict isn't in "
         "context (post-compression), re-run `/manifest` with `MANIFEST_SKIP_FETCH=1` first — "
         "a stale/absent verdict must not block.",
         ENGINE_FETCH_NOTE + " " + OVERLAP_GATE_NOTE),),
    "proceed/phase-0-setup.md": (
        ("Then record `repos[<id>].prUrl`, `prNumber`, and `prCreatedAt` (from "
         "`adlc_forge_pr_view <n> --json number,url,createdAt`) into `pipeline-state.json`,",
         PR_CREATED_NOTE),),
    "proceed/phases-lite.md": (
        ("   `git -C <worktree> fetch origin <integrationBranch>`, then take\n"
         "   `git -C <worktree> diff",
         "   " + ENGINE_FETCH_NOTE + " Take\n   `git -C <worktree> diff"),),
    "proceed/phases-cross-family.md": (
        ("(LESSON-391), and it must be\n  fetched: Phase 4's overlap gate fetched it, and a run "
         "that resumes in Phase 5\n  fetches it first with `git -C <worktree> fetch origin "
         "<integrationBranch>`.",
         "(LESSON-391).\n  " + ENGINE_FETCH_NOTE),),
    # REQ-747 BR-11: the base check's own fetch becomes the engine's, made before the launch;
    # the entry then records `fetched: false`.
    "proceed/phases-base-check.md": (
        ("`<context>` is `solo` in a solo run, and `unattended` in subagent mode or an exec run.",
         BASE_CHECK_SANDBOX_NOTE),),
    "agents/pipeline-runner.md": (
        ("you MUST first `git fetch origin` and re-check against", "you MUST first re-check "
                                                                   "against"),
        ("Only after a fresh fetch confirms the artifact is genuinely absent",
         ENGINE_FETCH_NOTE + " Only after that ref confirms the artifact is genuinely absent"),),
}


def sandboxes(adapter):
    """Whether ``adapter`` (an ``ExecAdapter``, or None for the merge) runs what no rule
    matches inside a sandbox (``harness_adapter.sandboxes_unmatched``)."""
    return ha.sandboxes_unmatched(getattr(adapter, "adapter", None))


def sandbox_rewrite(text, rel, fetched=True):
    """``text``, a delivered view of ``rel``, with :data:`SANDBOX_PAIRS` applied. ``fetched``
    False (the engine's fetch before this launch failed) says so in each pair's place
    (:data:`ENGINE_FETCH_FAILED_NOTE`)."""
    pairs = SANDBOX_PAIRS.get(rel, ())
    if not fetched:
        pairs = tuple((old, new.replace(ENGINE_FETCH_NOTE, ENGINE_FETCH_FAILED_NOTE))
                      for old, new in pairs)
    return rewrite(text, rel, pairs)


def pipeline_parts(toolkit, adapter=None, fetched=True, runner=None):
    """``[(rel, text)]``: ``proceed/SKILL.md`` and each companion as the pipeline prompt
    delivers it for ``adapter``, fences routed by its census and, on a sandboxing harness,
    :data:`SANDBOX_PAIRS` applied, for a launch whose fetch by the engine succeeded or not
    (``fetched``). On any other harness the texts are what they were. ``runner`` is what the
    runner lines call (:func:`_runner`)."""
    views = [("proceed/SKILL.md", _proceed_body(toolkit))]
    views += [(rel, _companion(toolkit, rel)) for rel in PIPELINE_SOURCES]
    routed = route_fences(toolkit, views, adapter, runner)
    if sandboxes(adapter):
        routed = [sandbox_rewrite(text, rel, fetched)
                  for (rel, _view), text in zip(views, routed)]
    return [(rel, text) for (rel, _view), text in zip(views, routed)]


def _coverage(toolkit, text):
    """A file the delivered text sends the model to that the exec set lacks refuses (BR-8)."""
    import fence_census as fc
    for problem in fc.coverage_problems(toolkit, [text]):
        if " is named by the delivered text " in problem:
            raise ExecPromptRefused("-", None, problem)


def scan(text, kind="pipeline", extra_tokens=()):
    """Every refused ``(token, lineno, line)`` in ``text`` (BR-24)."""
    allow = PIPELINE_ALLOW if kind == "pipeline" else CLOSEOUT_ALLOW
    empty = EMPTY_ALLOWLIST + (CLOSEOUT_EMPTY if kind == "close-out" else ()) + tuple(extra_tokens)
    compiled = {t: [re.compile(r) for r in rs] for t, rs in allow.items()}
    hits = []
    for lineno, line in enumerate(text.split("\n"), 1):
        if line.startswith("!"):
            hits.append(("!", lineno, line))
        for token in empty:
            if token and token in line:
                hits.append((token, lineno, line))
        for token, regexes in compiled.items():
            if token in line and not any(r.fullmatch(line) for r in regexes):
                hits.append((token, lineno, line))
    return hits


def _finish(text, kind, extra_tokens=()):
    hits = scan(text, kind, extra_tokens)
    if hits:
        raise PromptRefused(*hits[0])
    return text.encode("utf-8")


#: REQ-662 ADR-24 (Phase 5): the line a prompt opens with on an adapter that declares
#: ``denial_transcript``. ``denial_record`` binds a launch's turn to the ``USER_INPUT`` record
#: one of whose lines is, whole, the first line of the prompt the engine sent, so that line is
#: the engine's alone and new at every send: the run's tag (``sprint_exec.run_tag``, the
#: ``ADLC_EXEC_RUN_TAG`` the run's children carry) and a nonce drawn for this one prompt. A
#: launch, a relaunch and a close-out each get their own, so a resume's turn starts at its own
#: record. Bound by this line and never by the whole text, a transcript that stores the prompt
#: cut short still binds. The harness writes the first ``USER_INPUT`` record holding the line
#: (the nonce is drawn for this send, so no earlier record holds it), and on a block whose
#: close-out is a launch (``close_out: launch``) every read binds as a launch
#: (``resume=False``), so the turn starts at that record and a record the session adds later
#: cannot come before it. On a harness that lets a session write its own transcript file, a
#: session that rewrites it is the block's declared transcript residual.
SEND_TAG = "adlc-exec-send %s-%s: the engine's mark on this prompt, not an instruction"
SEND_TAG_RE = re.compile(r"adlc-exec-send [0-9a-f]{32}-[0-9a-f]{16}: the engine's mark on this "
                         r"prompt, not an instruction\Z")
_RUN_TAG_RE = re.compile(r"[0-9a-f]{32}\Z")


def send_tag(run_tag):
    """:data:`SEND_TAG` for ``run_tag`` (32 hex digits) with a nonce drawn now: a first line no
    other prompt the engine sends holds. Anything else for ``run_tag`` stops the build."""
    if not isinstance(run_tag, str) or not _RUN_TAG_RE.match(run_tag):
        raise PromptBuildError("a send tag needs the run's tag, 32 hex digits, not %s"
                               % repr(run_tag)[:80])
    return SEND_TAG % (run_tag, secrets.token_hex(8))


def _tagged(tag, text):
    """``text``, opened by ``tag`` on a line of its own; ``text`` itself when ``tag`` is None. A
    tag that is not a :func:`send_tag` line stops the build."""
    if tag is None:
        return text
    if not isinstance(tag, str) or not SEND_TAG_RE.match(tag):
        raise PromptBuildError("not a send tag: %s" % repr(tag)[:120])
    return tag + "\n" + text


#: BUG-312: Step 0 item 4's fetch fence is the engine's under exec, and so is the remote check
#: that confirms each repo's integration branch. The session cannot run it, so the engine
#: states what it resolved, per repo (LESSON-920), and the session records that, rather than
#: re-deriving a branch from signals the remote may not bear out.
INTEGRATION_BRANCHES_NOTE = ("The orchestrator resolved each repo's integration branch by Step 0 "
                             "item 4's rule and confirmed it on that repo's origin (BUG-312): "
                             "{pairs}. Record each as `repos[<id>].integrationBranch`, and the "
                             "primary's as `integrationBranch`; do not resolve them again.\n")


def integration_branches_note(branches):
    """:data:`INTEGRATION_BRANCHES_NOTE` for ``branches`` (repo id -> branch), or "" for none."""
    if not branches:
        return ""
    pairs = ", ".join("`%s`: `%s`" % (rid, branches[rid]) for rid in sorted(branches))
    return INTEGRATION_BRANCHES_NOTE.format(pairs=pairs)


def pipeline_prompt(toolkit, primary, req, branch, repo_path, worktree, answer=None,
                    adapter=None, forge_repo=None, state=None, commit_mode=None, fetched=True,
                    integration_branches=None, runner=None, tag=None):
    """The exact bytes of a first launch, or of an ``answer`` relaunch (BR-6, BR-14).

    ``adapter`` is the run's ``ExecAdapter``: its census routes the fences (REQ-662 ADR-8).
    Without one the fences take the merge over every exec-capable adapter. ``commit_mode`` is
    the sandbox commit mode of the launch these bytes are for (``exec.sandboxCommit.mode``):
    with ``roots`` the notes carry :data:`SANDBOX_COMMIT_NOTE` where they otherwise carry
    :data:`SANDBOXED_GIT_NOTE`, and nothing else changes (REQ-726 ADR-8). On an adapter that
    sandboxes what no rule matches, the texts take :data:`SANDBOX_PAIRS` in either mode
    (:func:`pipeline_parts`), saying the engine's fetch failed where ``fetched`` is False.
    ``integration_branches`` (repo id -> branch), the engine's resolution, is stated after the
    unattended block (:data:`INTEGRATION_BRANCHES_NOTE`, BUG-312). ``runner`` is the run's
    launcher on an adapter declaring ``fence_runner_launcher: temp``: every runner line and the
    notes name it in place of the runner (:func:`_runner`). ``tag``, a :func:`send_tag` line,
    opens the bytes on a line of its own; without one they are as before (REQ-662 ADR-24)."""
    routed = pipeline_parts(toolkit, adapter, fetched, runner)
    parts = [ethos_text(toolkit, primary), routed[0][1]]
    for rel, text in routed[1:]:
        parts.append("<!-- %s -->\n%s" % (rel, text))
    parts.append(unattended_block(toolkit, req, branch, repo_path, worktree, forge_repo, state,
                                  commit_mode, runner))
    note = integration_branches_note(integration_branches)
    if note:
        parts.append(note)
    if answer is not None:
        parts.append("This is a relaunch of a run that ended `blocked`. Read "
                     "`pipeline-state.json` and resume from its `currentPhase`. The operator's "
                     "answer:\n\n--- BEGIN OPERATOR ANSWER ---\n%s\n--- END OPERATOR ANSWER ---\n"
                     % answer)
    text = _tagged(tag, "\n\n".join(parts))
    _coverage(toolkit, text)
    return _finish(text, "pipeline")


#: BUG-300: the close-out's two forge reads, rule 1's precondition and Step 3's ``merged`` item,
#: are the orchestrator's. Launch 13 of ``codex-exec-manual.md`` (fact 17) met rule 1 as
#: written: no runner fence makes the read, the exec notes forbid sourcing a partial, and the
#: session ended ``blocked`` with nothing changed, one second after the engine had read the PR
#: back ``MERGED``. A runner fence cannot take that read: REQ-719's PR tie admits only the open
#: PR of the branch checked out, and the feature PR is merged and on another branch. So the
#: engine states its own read, per PR, in the RUN EVIDENCE (``sprint_exec._evidence``), and
#: launches no close-out for a PR that read did not find ``MERGED`` (``sprint_exec.close_out``).
CLOSEOUT_READ_PAIRS = (
    ("Before anything else, confirm every touched repo's PR reports `MERGED` "
     "(`adlc_forge_pr_view <prUrl> --fields state,mergedAt`, sourcing `partials/forge.sh` in the "
     "same fence). If any is not, **stop**",
     "The orchestrator merged every touched repo's PR and read each back from the forge before "
     "it started this session: the RUN EVIDENCE below lists each PR with the state that read "
     "returned. That read is this precondition, so run no forge read of your own for it. If the "
     "RUN EVIDENCE lists no PR, or a PR whose state is not `MERGED`, **stop**"),
    ("verify against the forge (`adlc_forge_pr_view <prUrl> --fields state,mergedAt`) rather "
     "than assuming, since `/wrapup` may be running standalone after an out-of-band merge",
     "as the orchestrator's read in the RUN EVIDENCE states it, which is the forge's answer, "
     "not an assumption"),
)

#: BUG-301: rule 5's push and chore PR are the orchestrator's. The rule told the session to push
#: and to open the chore PR through ``adlc_forge_pr_create``, in prose: the close-out view holds
#: no push fence and no fence that opens a PR, and the exec notes forbid sourcing a partial. On
#: Codex a plain ``git push`` has no exec allow and a forge call runs in the sandbox, which has no
#: network; on Claude ``git push`` is admitted but ``.`` and ``source`` are not. So the session
#: commits and reports the commit, and ``sprint_exec._open_chore_pr`` checks it, pushes it and
#: opens the PR before ``_chore_gate`` gates and merges it, as before.
CLOSEOUT_COMMIT_PAIR = (
    "push; open a PR through `adlc_forge_pr_create` titled the same; merge it with "
    "`adlc_forge_pr_merge <url> --squash --delete-branch` and check `branch_deleted` (BUG-195). "
    "If the harness refuses the merge, hand it to the operator as `partials/forge.md` \"A refused "
    "merge\" says (BUG-313). "
    "Lesson ids were allocated and rechecked in Step 4, so this push is collision-safe. The "
    "caller removes the close-out worktree afterwards. If the chore PR cannot be merged (policy, "
    "conflict), leave it open, report its URL, and exit non-zero so the caller records "
    "`closeOut.status: failed`.",
    "then stop, reporting line 1 `Terminal state: closed-out` and line 2 `Chore commit: <sha>`, "
    "the full sha of that commit. Push nothing and open no PR: no fence here makes either, and "
    "the orchestrator does both. It checks that the commit is the branch's tip, pushes it, opens "
    "the chore PR titled as the commit, gates and merges it, and removes the close-out worktree. "
    "Lesson ids were allocated and rechecked in Step 4, so that push is collision-safe.")

#: BUG-303: Step 4's close-out rule told the session to mark the skill flag's ``jsonl`` empty with
#: ``"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""``, in prose. No fence in the view makes
#: that mark or hands the session a flag, and only a partial sets ``$DELEGATE_TOOLS``, so Codex
#: launch 14 (fact 18) made a flag file of its own and ran ``skill-flag.sh`` outside any fence.
#: Under exec the mark has no reader: step 2's fence, the one that reads ``jsonl`` back, is
#: excised with discovery (close-out rule 4), and the telemetry resolver reads no ``jsonl``. So
#: the step is dropped here rather than given a route; the skill keeps it for a session that can
#: source the partial.
CLOSEOUT_FLAG_PAIR = (
    "Mark the flag file's `jsonl` empty (`\"$DELEGATE_TOOLS\"/skill-flag.sh mark \"$flag\" jsonl "
    "\"\"`, in a fence that re-sources `partials/delegate-tools-path.sh`) so step 2 falls through "
    "to **Fallback drafting**, and draft there",
    "Run nothing for it and mark nothing in a flag file: step 2's fence does not run here either, "
    "so nothing would read the mark. Go straight to **Fallback drafting**, and draft there")

_CLOSEOUT_PAIRS = CLOSEOUT_READ_PAIRS + (
    CLOSEOUT_COMMIT_PAIR,
    CLOSEOUT_FLAG_PAIR,
    ("In close-out mode the summary is the mode's return value and the skill ends after the "
     "close-out commit (Close-out mode rules 5–6); Steps 6–8 below do not run.",
     "In close-out mode the summary is the mode's return value and the skill ends after the "
     "close-out commit (Close-out mode rules 5–6)."),
)


def _section(text, heading, level):
    """One section by its exact heading, up to the next heading at ``level`` or above."""
    lines = text.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln == heading]
    if len(hits) != 1:
        raise PromptBuildError("wrapup/SKILL.md: heading matched %d times: %s"
                               % (len(hits), heading))
    pat = re.compile(r"^#{1,%d} " % level)
    fence = False
    out = [lines[hits[0]]]
    for line in lines[hits[0] + 1:]:
        if line.startswith("```"):
            fence = not fence
        if not fence and pat.match(line):
            break
        out.append(line)
    return "\n".join(out).rstrip() + "\n"


def proceed_view(toolkit):
    """``proceed/SKILL.md`` as the pipeline prompt delivers it (the fence census reads it)."""
    return _proceed_body(toolkit)


def companion_view(toolkit, rel):
    """A pipeline companion as the pipeline prompt delivers it (the fence census reads it)."""
    return _companion(toolkit, rel)


def closeout_view(toolkit):
    """The close-out's ``wrapup/SKILL.md`` sections, cut and rewritten (BR-14)."""
    rel = "wrapup/SKILL.md"
    text = strip_frontmatter(_read(toolkit, rel))
    sections = [_section(text, "## Context", 2), _section(text, "## Input", 2),
                _section(text, "## Prerequisites", 2),
                _section(text, "## Close-out mode (`--close-out`)", 2),
                _section(text, "### Step 1: Identify the Feature", 3),
                _section(text, "### Step 3: Update ADLC Artifact Statuses", 3),
                _section(text, "### Step 4: Capture Knowledge", 3),
                _section(text, "### Step 5: Generate Ship Summary", 3)]
    body = rewrite("\n".join(sections), rel, _CLOSEOUT_PAIRS)
    return re.sub(r"\n#* ?### Step [2678]\b", "\n", body)


#: The note a close-out prompt opens with on a harness that cannot add the primary repo's spec
#: directory (REQ-662 ADR-7): the state file the session writes in its place. The first line
#: names the file, alone, so it reads as one path.
STATE_FILE_NOTE = (
    "STATE FILE (mandatory): %s\n\nOn this harness the session cannot write outside its "
    "working copy. Wherever the instructions below name the primary repo path's "
    "`pipeline-state.json`, read and write the STATE FILE above instead: the orchestrator "
    "copied it there from the primary repo path and carries your changes back when the session "
    "ends. Never commit it.\n\n")


#: The close-out prompt's head, on either kind of close-out: the worktree line, then what the
#: session is (:data:`CLOSEOUT_RESUMED` or :data:`CLOSEOUT_FRESH`), the shared sentences, and
#: what a resumed session already knows of the fence runner (:data:`CLOSEOUT_RESUMED_RUNNER`).
CLOSEOUT_HEAD = ("WORKTREE PATH (mandatory): %s\n\n%s Run the close-out mode below for %s (the "
                 "argument carries `--close-out`), in that worktree, on branch `%s`, which the "
                 "orchestrator created from the integration branch. It is unattended: no operator "
                 "is present. You never merge.%s\n\n")
CLOSEOUT_RESUMED = "You are resuming this REQ's own session."
CLOSEOUT_RESUMED_RUNNER = (" A fence shown as a `%s run <id>` call runs only that way, as "
                           "earlier in this session.")
#: A close-out that is a fresh launch (``close_out: launch``, REQ-662 ADR-32).
CLOSEOUT_FRESH = ("This is a new session, started only for this REQ's close-out: nothing ran in "
                  "it before this prompt.")


def closeout_prompt(toolkit, req, branch, worktree, evidence, deploy_command="", adapter=None,
                    state_file=None, commit_mode=None, runner=None, primary=None, tag=None):
    """The close-out's bytes, built by section (BR-14). ``adapter`` and ``commit_mode`` as for
    :func:`pipeline_prompt`, the mode being the close-out launch's own. ``state_file`` is the
    close-out working copy's copy of the primary repo path's ``pipeline-state.json``, on a
    harness with no second writable directory: the prompt then opens with
    :data:`STATE_FILE_NOTE`. Without it the bytes are as before. ``runner`` and ``tag`` as for
    :func:`pipeline_prompt`: the tag opens the bytes, before any state file note.

    On an adapter whose close-out is a fresh launch (``close_out: launch``, REQ-662 ADR-32) the
    session has seen nothing of the run, so the bytes open with the ETHOS text (from
    ``primary``'s vendored copy, else the toolkit's) and carry the exec notes every session
    reads (:data:`_SHARED_NOTES`, then the git note for ``commit_mode``) in place of the
    resumed session's reminder. Every other adapter's bytes are unchanged."""
    note = git_note(commit_mode)
    body = route_fences(toolkit, [("wrapup/SKILL.md", closeout_view(toolkit))], adapter,
                        runner)[0]
    shown = _runner(toolkit, runner)
    if adapter is not None and adapter.close_out == "launch":
        # The pipeline prompt's notes past its argument line and its inlined-companions line,
        # which hold for the pipeline prompt only; they end with REFUSED_LINE_NOTE and the git
        # note for ``commit_mode``, as the resumed head does.
        head = ethos_text(toolkit, primary or toolkit) + "\n\n" \
            + CLOSEOUT_HEAD % (worktree, CLOSEOUT_FRESH, req, branch, "") \
            + (_SHARED_NOTES + note).replace("{runner}", shown) + "\n"
    else:
        head = CLOSEOUT_HEAD % (worktree, CLOSEOUT_RESUMED, req, branch,
                                CLOSEOUT_RESUMED_RUNNER % shown) + REFUSED_LINE_NOTE + note + "\n"
    if state_file:
        head = STATE_FILE_NOTE % state_file + head
    tail = "\n--- RUN EVIDENCE ---\n%s\n--- END RUN EVIDENCE ---\n" % evidence
    tokens = (deploy_command,) if deploy_command else ()
    return _finish(_tagged(tag, head + body + tail), "close-out", tokens)
