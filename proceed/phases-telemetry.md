---
parent: proceed
section: "Run-outcome telemetry (REQ-648)"
---

# /proceed — Run-outcome telemetry

Companion to `proceed/SKILL.md` (REQ-661). Its "Run-outcome telemetry (REQ-648)" section sends you here before Step 0. Read this file whole, then return to `proceed/SKILL.md` at Step 0. Later steps name these fences as **Run-outcome telemetry** R1 to R5; each is run where that step says, and this file is where its text lives.

## Run-outcome telemetry (REQ-648)

Every terminal appends one flat JSON line to `~/Library/Logs/adlc-run-outcomes.log`
(`$ADLC_RUN_OUTCOMES_LOG`). `tools/delegate/run_outcome.py` builds it from the
primary-path state; you never compute a field. You supply only the terminal, the
engine (`solo` for a direct `/proceed`, `legacy` in subagent mode), a halt token,
and, at Phase 5, the consolidated findings. Each fence below runs
`"$DELEGATE_TOOLS"/emit-run-outcome.sh`, which always exits 0: relay the one line
it prints and continue, because telemetry never halts the pipeline (BR-3).
`<state>` is the primary-path `pipeline-state.json` named in `proceed/phases-state.md`
("Pipeline State Tracking") (the worktree's copy when that spec directory does not exist on the
primary checkout).

No fence here runs on reading this file: each waits for the step that names it, and the
first, R1, waits for Step 0 item 8. On a fresh run `<state>` does not exist until item 7's
lessons fence (`proceed/phase-0-setup.md`) has created it. A `run-outcome: state file not found`
line therefore means only that the file is not there yet; it is never a blocker, a
`setup-error` or a reason to stop. If the lessons fence has not run, run it, then run this
fence again; if the line prints a second time, relay it and continue (BUG-289).

**R1 — the harness stamp** (Step 0 item 8 in `proceed/phase-0-setup.md`, before item 8a's push). `<mode>` is
`--fresh` on a fresh run and empty on a resume: the same decision Step 0 item 7
makes for the lessons, read from the progress record and never from whether a
`harness` key exists (LESSON-719). `--fresh` also clears the `validateAttempts`,
`verify`, `lessonsWritten`, `crossFamilyReview`, `arbiter` and `specAttack` an earlier run of this REQ left behind.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/delegate-tools-path.sh ]; then . .adlc/partials/delegate-tools-path.sh; else . "$ADLC_TOOLKIT_ROOT/partials/delegate-tools-path.sh"; fi
"$DELEGATE_TOOLS"/emit-run-outcome.sh record-harness --state "<state>" --toolkit-root "$ADLC_TOOLKIT_ROOT" <mode>
```

**R2 — a validation attempt** (Phases 1 and 3, before each `/validate`). The
attempt number is absolute, so a repeated call never double-counts.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/delegate-tools-path.sh ]; then . .adlc/partials/delegate-tools-path.sh; else . "$ADLC_TOOLKIT_ROOT/partials/delegate-tools-path.sh"; fi
"$DELEGATE_TOOLS"/emit-run-outcome.sh record-validate --state "<state>" --phase <1|3> --attempt <n>
```

**R3 — the Phase-5 findings** (Step B, then again before Phase 5's end-of-phase
log, and once more before arbiter pass 2, `proceed/phases-arbiter.md` "Step D"). One
JSON object per consolidated finding: `severity`, `file`, `title`, the `class` its
reviewer gave it, `lessonId` when it matched a lesson in the Phase-5 set, `mustFix:
true` on every must-fix finding, `fixed` (`true` only once its fix commit has landed),
and its `line` when it has one, and in cross-repo mode its `repo` (the arbiter's
evidence is checked in the primary worktree, so a sibling repo's finding is never
refuted). `mustFix` goes on every record, whoever raised the
finding: the arbiter's scope takes every Critical and must-fix finding, and Phase 6's
checks refuse to let one be deferred, all read from here (REQ-723). `--loops` is `1`
when Step D re-verified, else `0`. The engine normalises the severity scale and
the class tiers; pass what the reviewers reported. When the cross-family reviewer
ran (REQ-722), also pass each finding's `source` (`["panel"]`, `["cross-family"]`,
or both). Once Step C has decided a finding, pass its `disposition` (`fixed`,
`deferred`, `declined`, or after arbiter pass 2 `unresolved`) and, for a decline,
its `declineReason`. A re-record that leaves them out keeps the earlier record's, so
Step D's call cannot erase a decline. Never pass `verdict`: `arbiter.py` writes the
arbiter's verdict on each finding, every re-record keeps it, and a `verdict` in the
input is ignored. The review's
own record is written by `record-cross-family`, which the cross-family review partial
calls when the review runs or skips; no fence in this file makes that call.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/delegate-tools-path.sh ]; then . .adlc/partials/delegate-tools-path.sh; else . "$ADLC_TOOLKIT_ROOT/partials/delegate-tools-path.sh"; fi
"$DELEGATE_TOOLS"/emit-run-outcome.sh record-verify --state "<state>" --loops <0|1> --findings - <<'ADLC_VERIFY_JSON'
[{"severity":"Major","file":"<path>","title":"<title>","class":"<defect-pattern>","fixed":false}]
ADLC_VERIFY_JSON
```

**R4 — carry the run's state** (Phase 8 Step 8b, before `/wrapup`). It copies
every key of the worktree copy that the primary-path copy lacks, so the record
the line is built from survives teardown; the primary-path copy's own keys win.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/delegate-tools-path.sh ]; then . .adlc/partials/delegate-tools-path.sh; else . "$ADLC_TOOLKIT_ROOT/partials/delegate-tools-path.sh"; fi
"$DELEGATE_TOOLS"/emit-run-outcome.sh record-carry --state "<state>" --from "<repos[primary].worktree>/.adlc/specs/REQ-xxx-<slug>/pipeline-state.json"
```

**R5 — the line itself.** Run it once at each terminal this run reaches: after
Step 8b for `merged`, after Step 8c's note for `pr-ready`, at each legitimate
halt before you stop (`blocked`, with the halt's token below), and on a `failed`
terminal. A resumed run that reaches another terminal emits again; readers keep
the latest line per REQ. Halt tokens: `validation-exhausted` (halt #1),
`reflector-questions` (#2), `adversary-questions` (#2, the adversary's open questions
in Phase 1, `proceed/phases-adversary.md` "Step 6"), `merge-conflict` (#3), `other` (#4, a failed lane
check), `arbiter-dispute` (#5, a disputed arbiter verdict, solo runs only). A
`failed` terminal passes `setup-error`, `no-worktree` or `no-pr`. When the state
holds a cross-family review, the line ends with a `crossFamily` object that the
emitter derives from it (REQ-722 BR-13), and when it holds an arbiter record, with
an `arbiter` object after it (REQ-723 BR-14). When the state holds a `specAttack`
record, the line carries the adversary's object of counts, before `crossFamily`
(REQ-740 BR-11). When the state holds an `innovate` object, a bake-off's record
(REQ-741 BR-21), the line carries the emitter's `innovate` object first among the
bake-off and review objects, before the adversary's: its keys are `run` (`r<n>`), `stances`,
`entries` (`<stance>:<state>[:<reason>]`, `;`-joined), `recommendation`, `pick`,
`match`, `outcome` (`in-progress`, `shipped`, `stopped`, `released` or
`proceed-instead`), then the sizing's `sizing` (`bake-off`, `no-bake-off` or `skipped`),
`proposedTeams`, `confirmedTeams` and `sizingAnswer` (REQ-749 BR-11), every
value is a string (`-` for what is not recorded yet), and it has no `status` key, so
`check-run-outcomes.sh` reads the line as it would without it. The winner's line is
this run's own Phase-8 line, whose `outcome` reads `shipped`, and a stopped bake-off
writes one `failed` line from the solo engine whose `outcome` reads `stopped`.
Before all four, the line carries `phaseSeconds`, the wall-clock seconds of each completed
phase derived from `startedAt` and `phaseHistory` (the worktree copy's when the
primary-path copy has none yet, so a line written before Phase 8 has them too), and
`phaseAgents` when the state holds `agentUsage` (REQ-742). You pass nothing more.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/delegate-tools-path.sh ]; then . .adlc/partials/delegate-tools-path.sh; else . "$ADLC_TOOLKIT_ROOT/partials/delegate-tools-path.sh"; fi
"$DELEGATE_TOOLS"/emit-run-outcome.sh --state "<state>" --terminal <merged|pr-ready|blocked|failed> --engine <solo|legacy> --reason "<token, or empty>"
```

The terminal `rejected` and the reason `aborted` are written by the exec engine only
(REQ-719); this fence never passes either.
