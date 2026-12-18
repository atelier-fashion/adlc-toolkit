---
name: innovate
description: Competing-teams bake-off for one REQ — a gate suite written first, two to four teams building the spec in parallel under different stances, code-checked elimination, an adversary attack and a cited scorecard, then the operator picks the winner, which continues at /proceed Phase 5. Use when the user says "innovate", "bake-off" or "competing designs", or wants several designs of one REQ built and compared.
argument-hint: REQ-xxx ID, or REQ-xxx --release to clear a stopped bake-off
---

# /innovate — Competing Teams for One Spec

You run a bake-off for one requirement (REQ-741). Phase 0 and Phase 1 run as `/proceed`
runs them. Then a tester that belongs to no team writes a gate suite that fails on the
gate commit, and two to four teams build the spec in parallel from that commit, each under
its own stance. Code runs the gate on every entry and eliminates what fails; the adversary
attacks each survivor's diff; code ranks the measured criteria and a comparator judges the
review criteria, every value citing its evidence; and the operator picks the winner. The winner's branch becomes the REQ branch,
and the REQ continues at `/proceed` Phase 5 with the full review panel.

You hold no logic the tools decide. `tools/delegate/innovate.py` and
`tools/delegate/innovate_gate.py` decide every refusal, every elimination, every total and
every state change, and keep the run's record in the `innovate` object of the REQ's
primary-path `pipeline-state.json` (`proceed/phases-state.md`). You order the steps, ask
each halt, dispatch the agents, and read each tool's exit code. You never write the
`innovate` object, and you never apply an operator's answer yourself: each goes to the
tool keyed to the halt that asked it.

## Ethos

!`test -s .adlc/ETHOS.md && cat .adlc/ETHOS.md || echo No ethos found — run /init, or /adlc:init on the plugin install, to vendor .adlc/ETHOS.md`

## Context

Run this block first, with your shell tool, and read its output before you continue. Each read prints a notice instead of failing when its file is absent.

```sh
# adlc-context
echo '--- Current directory'
pwd
echo '--- Existing worktrees'
git worktree list 2>/dev/null || echo 'Not a git repo'
echo '--- Available specs'
ls .adlc/specs/ 2>/dev/null || echo 'No specs found'
echo '--- Project config'
cat .adlc/config.yml 2>/dev/null || echo 'No .adlc/config.yml (one repo, three teams by default)'
```

## Input

The argument is whatever follows `/innovate` in the invocation (on Claude Code it can also
arrive as an `ARGUMENTS:` line appended to this text): one REQ id, optionally followed by
`--release`. Strip `--release` before you read the id. The id must match
`^REQ-[0-9]{3,6}$`; `preflight` checks it again before it builds any path from it.

- **`REQ-xxx`** starts a bake-off, resumes the one in progress, or starts the next run
  after a stop.
- **`REQ-xxx --release`** clears a stopped run's mark, so `/proceed REQ-xxx` continues
  the REQ from Phase 2 on the REQ branch. It runs no step of the order below: go to
  **Release** in `innovate/references/teams-and-pick.md`.

## Prerequisites

1. `.adlc/context/project-overview.md`, `.adlc/context/architecture.md` and
   `.adlc/context/conventions.md` exist — run `/init` (`/adlc:init` on the plugin install)
   if any is missing.
2. The REQ has one spec directory, `.adlc/specs/REQ-xxx-<slug>/`, with a `requirement.md`.
3. You run in the primary checkout of a single-repo project, in an interactive session
   whose harness can dispatch subagents. `preflight` refuses anything else.

## Values

Each fence takes its values as single-quoted literals, with every `'` in a value written
`'\''`. The companions use the same names.

- `<req>` — the REQ id from the argument.
- `<repo>` — the primary checkout's absolute path (the directory this skill runs in).
- `<state>` — the primary-path `pipeline-state.json`: the `state:` line `preflight` prints.
- `<req-worktree>` — the REQ worktree Phase 0 creates: `repos[<primary>].worktree` in the
  state once Phase 0 has run, `<repo>/.worktrees/<req>` by default.
- `<phase-state>` — the REQ worktree's copy of the state, `pipeline-state.json` under the
  REQ's spec directory in `<req-worktree>`.
- `<spec>` — the REQ's `requirement.md`: under the `spec:` directory `preflight` prints
  before Phase 0, and under the REQ's spec directory in `<req-worktree>` from Phase 0 on.
- `<brief-path>` — `drafted` when this run drafted the brief, `complete` when the brief
  check found it complete (REQ-749).
- `<sizer-reply>` — `innovate-sizer.json` beside `<state>`, the sizer's reply as written.
- `<sizing-question>` — `innovate-sizing-question.json` beside `<state>`, the `sizing`
  halt's question as plain text (named to match the ignored `innovate-*.json` working files).

Exit codes are the same for every verb of both tools: 0 done, 1 a refusal whose reasons it
prints one per line (show them to the operator), 2 a usage or order error (stop and show
it; never retry it unchanged), and 3 an agent reply that is not valid.

## The order (BR-2)

Run these steps in this order. Every refusal comes before Phase 0, so a refused run leaves
no worktree, branch or PR behind.

1. **Refusals.** `preflight`, then the `brief` check (**Refusals** below).
2. **Brief.** The brief drafted from the spec and confirmed at the `brief` halt, when the
   spec does not already carry a complete one (BR-4, BR-5). Then the brief is sized before
   `start` (REQ-749): code counts the criteria that can separate the entries, a `sizer`
   agent proposes the stances to keep, drop or add, or no bake-off, and the operator
   decides at the `brief` or `sizing` halt. `proceed-instead` ends the run here, before
   Phase 0, and the REQ goes through `/proceed`.
3. **Phase 0.** `start` sets the in-progress mark, then Phase 0 runs as `/proceed` runs
   it, as `/proceed REQ-xxx --full` on a lite spec (BR-9).
4. **Brief commit.** The confirmed brief committed on the REQ branch, before Phase 1 reads
   the spec.
5. **Phase 1.** `/validate` and the adversary's spec attack, as `/proceed` runs them, then
   `phase1-done`.
6. **Cost.** The stances, the team count and the estimate in agent runs, shown at the
   `cost` halt; nothing goes on without the operator's go-ahead (BR-7).
7. **Gate.** Dispatch the `tester` agent to write the gate suite on the gate branch, and
   `gate-check` it (BR-10).
8. **Teams.** One team per stance, in parallel, each in its own worktree (BR-11).
9. **Mechanical gate.** `entry-check` on every built entry (BR-13, BR-14).
10. **Attack.** The adversary's diff lens on each surviving entry (BR-16).
11. **Compare.** Code ranks the `benchmark:` and `test:` criteria from the gate's values;
    the comparator judges the `review:` criteria, and runs only when the brief has one;
    code checks and totals the scorecard (BR-17, REQ-750).
12. **Pick.** The operator's pick at the `pick` halt (BR-18).
13. **Ship or stop.** The ship to `/proceed` Phase 5 (BR-19, BR-20), or the stop.

Steps 2 to 7 are in `innovate/references/setup-and-gate.md`, and steps 8 to 13 in
`innovate/references/teams-and-pick.md`.

Every step that dispatches an agent dispatches it as a subagent: the sizer, the tester, the
teams, the adversary and the comparator each need a context that has not seen another's work, so
none of them is ever run inline in your own context (BR-22).

This step requires a harness that can run subagents: if this harness cannot, or you are a subagent, stop here and say so, and run each REQ with `/proceed` instead. Agent names are bare on the symlink install and `adlc:`-prefixed on the plugin install (`adlc:<name>`): before dispatching, check which form the Agent tool lists and use that one, and do not wait for an error, because a name it does not list can silently run a generic agent without the checklist; if neither form is listed, say which agent is missing and stop.

A stop here leaves the run as recorded: an interactive session that can run subagents
resumes it with `/innovate REQ-xxx`.

## Refusals

Run both fences before anything else, and before any file is written.

**Preflight.** `--caller` is `interactive` in a session a person is driving, `subagent`
when you are a subagent, and `workflow-leaf` inside a Workflow script. `--workflow` is
`yes` when the Workflow tool is invocable in this session, else `no`. `--agent` is `yes`
when the Agent tool is, else `no`. Say what you passed in one line.

This fence does not run on reading this file. It needs only the REQ id and the checkout.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py" preflight --req '<req>' --repo '<repo>' --caller <interactive|subagent|workflow-leaf> --workflow <yes|no> --agent <yes|no>
```

- Exit 1: each `innovate refused:` line is a refusal (BR-1, BR-7, BR-22). Show every line
  and stop. Nothing has been written.
- Exit 0 prints `mode:` (`workflow` or `agent`: how the teams are dispatched at step 8),
  `run:`, `spec:` and `state:`. Keep all four.
  - `run: fresh` — no bake-off is recorded. Go on to the brief check.
  - `run: resume` — a run is in progress. Skip the brief check and go to **On a resume**.
  - `run: new-run` — the last run stopped. The brief check reads the REQ worktree's
    `<spec>`, which carries the brief the last run committed.

**The brief check.** This fence does not run on reading this file. It needs `<spec>`.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py" brief --spec '<spec>' --repo '<repo>'
```

- Exit 0 (`brief: complete`, `teams:`, `stances:`): the spec carries a complete brief, so
  there is no `brief` halt. Go to **The brief** in `innovate/references/setup-and-gate.md`
  and take its complete-brief path straight to `start` and Phase 0.
- Exit 1 (`innovate brief refused:` lines): the brief is missing or incomplete. Go to
  **The brief** there and draft it. A line that names `fixedInterface` and BR-5 is the
  refusal of a spec whose innovation is the interface, when you cannot name one from the
  spec: that spec goes through `/proceed`.
- Exit 2: `<spec>` could not be read. Stop and say so.

## On a resume

Decide where the run is from `innovate.stage` and `pending`, never from whether a file,
branch or worktree exists (LESSON-719). The one exception is the ship's steps after the
fast-forward (footprint, report commit, push, cleanup): no stage records them, so they are
read from git and the remote, which is safe because each is a no-op once done. This fence does not run on reading this file. It
needs `<state>`.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py" resume --state '<state>'
```

It prints `run:`, `status:`, `stage:` and `pending:`, and for a pending halt its
`question:` and an `answer with:` line. Read it again after every halt you ask. Then:

| Recorded | Where you resume |
|---|---|
| `pending` set | ask that halt again, with the question it printed; the answer goes only to `answer --key <pending>` (the `pick` halt's goes to `pick`) |
| stage `brief` | **The brief** in the setup companion, then its **Sizing**: `size` reuses a sizing recorded for an unchanged brief and dispatches no sizer |
| stage `setup` / `phase1` | Phase 0 or Phase 1 by `/proceed`'s own resume rules, then on from the brief commit or Phase 1 |
| stage `cost` | **The cost** in the setup companion: run `cost`, then ask the `cost` halt |
| stage `gate` | **The gate** in the setup companion, from its resume rule: `gate-check` reruns nothing on a commit it already passed |
| stage `teams` | **The teams** in the teams companion: `teams-todo`, the `unfinished-teams` halt for any it lists, then dispatch only those |
| stage `mechanical` | **The mechanical gate**: `entry-check` for each built entry; one already checked at its head is reprinted, not rerun |
| stage `attack` | **The attack**: only the survivors with no recorded attack |
| stage `compare` | **The compare**: the comparator runs only when no scorecard is recorded and the brief has a `review:` criterion |
| stage `pick` | **The pick**: ask the `pick` halt with the recorded scorecard |
| stage `ship` / `report` | **The ship**, from the first of its steps whose effect is not on disk or on the remote |
| stage `done` | nothing: the REQ continues under `/proceed REQ-xxx` at Phase 5, whose Step B reads the winner's attack findings from the record |

## The companions

Read `innovate/references/setup-and-gate.md` and follow it before you continue. It holds
steps 2 to 7: the brief, Phase 0 and Phase 1 as `/proceed` runs them, the brief commit,
the Phase-1 plan for a new run, the cost halt, and the gate with its tester dispatch and
its `gate-refused` halt. Nothing in this file replaces it.

Read `innovate/references/teams-and-pick.md` and follow it before you continue. It holds
steps 8 to 13: the teams and their dispatch, the `unfinished-teams` halt, the mechanical
gate, the attack, the compare, the pick, the ship to `/proceed` Phase 5, the stop, and
`--release`. Nothing in this file replaces it.
