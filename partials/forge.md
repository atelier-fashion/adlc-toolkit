# forge.sh — forge-neutral PR-operation adapter (REQ-520)

`partials/forge.sh` is the **single** place `gh`/`az` PR commands live (BR-1).
Every skill that touches the PR lifecycle sources it and calls the adapter
functions instead of shelling out to `gh pr` directly. A `lint-skills` check
(`forge-direct-gh`) rejects new direct `gh pr <op>` usage in skills.

## Call pattern

Source the partial with the guarded two-level spelling, after the fence's ToolkitRoot root line (conventions.md "Bash in skills", REQ-669 ADR-1), and call the op **in the same
fenced block** (conventions.md cross-fence rule):

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi
out=$(adlc_forge_pr_view "$pr" --fields state,url); rc=$?
# branch on rc and the normalized error_class / fields in $out
```

## Provider resolution (BR-2)

`adlc_forge_provider [<repo-dir>]` resolves, in precedence order:

1. per-project `.adlc/config.yml` → `forge.provider`
2. machine `${ADLC_HOME:-$HOME/.claude}/adlc/config.yml` → `forge.provider`
3. `auto` — detect from the `origin` remote URL

`auto` maps `github.com` → `github`, `dev.azure.com` / `*.visualstudio.com`
(incl. the `ssh.dev.azure.com` / `vs-ssh.*.visualstudio.com` SSH hosts) →
`azure-devops`. An unrecognized host **fails loud**, naming the URL and the two
supported providers — never a silent GitHub default (LESSON-009). Config parsing
and the fail-loud message live in `tools/adlc/forge_config.py` (no shell YAML
parsing — REQ-515 ADR-3); the no-config path is pure shell.

**Which interpreter runs the resolver** (REQ-609 BR-8 / ADR-2). `_adlc_forge_python`
carries the one interpreter rule: prefer `${ADLC_HOME:-$HOME/.claude}/delegate-venv/bin/python3`
when it is a regular executable file **and** that venv carries a `yaml` package
directory under `lib/python*/site-packages/`; otherwise `python3` from `$PATH`.
The same rule is written out in the root `install.sh`'s `adlc` shim and in
`tools/adlc/checks.py::_delegate_interpreter` — change one, change all three. The
venv directory is tested rather than an interpreter spawned, so all three sites can
ask the identical question.

**The resolver's stderr is never swallowed.** Where the selected interpreter cannot
import PyYAML, `forge_config.py` proceeds *unconfigured* — a written
`forge.provider` is then ignored and the provider is auto-detected from the origin
URL. That is tolerable only because the operator is told: the resolver's stderr is
captured and re-emitted verbatim, and it names the missing package and the
interpreter.

## Config: the `forge:` section

```yaml
forge:
  provider: azure-devops   # github | azure-devops | auto (default: auto)
  auth: ADO_PAT            # a credential SOURCE NAME, never a key value
```

`auth` discipline (BR-6): the value is a *source name* — `gh` (logged-in CLI),
`az` (CLI login), or the **NAME** of an env var holding a PAT. A key-shaped value
is refused with an actionable error. PATs are read from the named env var at call
time, never echoed, logged, or sent to telemetry.

## Operations

| Function | GitHub backend | ADO backend |
|----------|----------------|-------------|
| `adlc_forge_pr_create --base --head --title --body [--draft]` | `gh pr create …` | `az repos pr create …` |
| `adlc_forge_pr_ready <n\|url>` | `gh pr ready` | `az repos pr update --draft false` |
| `adlc_forge_pr_edit <n> [--title --body]` | `gh pr edit` | `az repos pr update --title/--description` |
| `adlc_forge_pr_view <n\|url> --fields …` | `gh pr view --json` | `az repos pr show` |
| `adlc_forge_pr_list [flags]` | `gh pr list` | `az repos pr list` |
| `adlc_forge_pr_merge <n\|url> [--squash] [--delete-branch]` | `gh pr merge` | `az repos pr update --status completed --squash true --delete-source-branch true` |
| `adlc_forge_pr_comment <n\|url> --body` | `gh pr comment` | `feature-unsupported` (v1) |
| `adlc_forge_pr_checks <n\|url>` | `gh pr checks <n> --json name,bucket --jq '.[] \| [.bucket, .name] \| @tsv'` | `az repos pr policy list --id <n> --output json` |

The GitHub backend is **byte-compatible** with the pre-migration direct `gh pr`
calls (BR-3): the same command and flags, so existing GitHub installs see zero
behavior change. That holds wherever GitHub answers GraphQL; where it is refused, each
op answers through REST (next section).

## The GitHub REST route (BUG-332)

Every `gh pr` subcommand speaks GraphQL, and Claude Code cloud sessions refuse GraphQL:

```
HTTP 403: GitHub GraphQL is not available from Claude Code sessions; use the REST API (gh api repos/{owner}/{repo}/...). …
```

So each GitHub op runs its `gh pr` command first and, when that call fails with this
refusal, runs the same op **once** through `gh api` REST. The refusal comes before GitHub
does anything, so a create, a merge or a comment is never done twice. Wherever GraphQL
answers, nothing changes: one `gh pr` call, its bytes (BR-3).

| Op | REST route |
|---|---|
| `pr_create` | `POST repos/{o}/{r}/pulls` (`-F draft=true` for `--draft`); prints `url=` and `state=OPEN` |
| `pr_ready` | reads the PR, then the session's CCR route `POST …/pulls/{n}/ccr/ready_for_review` when it is a draft. There is no public REST route: where the CCR route is absent it answers 404, reported as `feature-unsupported`, not `pr-not-found` |
| `pr_edit` | `PATCH repos/{o}/{r}/pulls/{n}`; prints the PR's URL, as `gh pr edit` does |
| `pr_view` | `GET repos/{o}/{r}/pulls/{n}` (plus `…/files` for `files`). `--fields` prints the same key=value lines; `--json [-q\|--jq]` prints what `gh pr view` prints |
| `pr_list` | `GET repos/{o}/{r}/pulls?state=…`, a page of 100 at a time and at most 10, filtered by `--head`, `--base`, `--author`, `--label`, `--draft` and the state before `--limit` applies, as gh does; `--json` is required |
| `pr_merge` | `PUT repos/{o}/{r}/pulls/{n}/merge`, `--match-head-commit` as `sha`; its re-reads go through `adlc_forge_pr_view`, so they take the route too. `--auto` and `--admin` are refused |
| `pr_comment` | `POST repos/{o}/{r}/issues/{n}/comments` |
| `pr_checks` | the head commit's `check-runs` and `status`, the two kinds `gh pr checks` lists, with gh's buckets; the same `checks=` contract and exit statuses |

A ref is read as gh reads one: a number, `#number`, a PR URL (its host and repository
win) or a branch, and `-R`/`--repo` names the repository; otherwise `gh api` resolves
`{owner}/{repo}` from the working directory and `GH_REPO`, as `gh pr` does.

**Shape-compatible, not byte-identical.** `pr_view --json` and `pr_list --json` build gh's
field names from the REST object with `gh api --jq` (`url` from `html_url`, `state` from
`state` and `merged_at`, `mergeCommit` as `{oid}`, `mergeable` and `mergeStateStatus` in
gh's spelling, and so on), and apply the caller's own `--jq` program after it, so callers
run unchanged. `gh api` writes `<`, `>` and `&` inside a JSON string as `\u003c`, `\u003e`
and `\u0026`, which `gh pr view` does not. A field, flag or form the route cannot map
(`reviewDecision`, `--web`, a list without `--json`) is refused with `feature-unsupported`,
never dropped.

**`ADLC_FORGE_GH_API`.** Unset, the route is taken after a refusal. `rest` skips the
GraphQL call; `graphql` never takes the route, and the refusal reaches the caller as
`api-refused`. Like every `ADLC_FORGE_*` name, a fence the exec engine runs may not set it.

### A refused merge (BUG-313)

`adlc_forge_pr_merge` is in the deny tier of `templates/permissions.yml` beside
`gh pr merge`, because the skills merge through it and a harness matches its rules
against the command text it is shown, never what a shell function runs. Claude
Code renders the deny tier as a prompt. Copilot's printed line renders it as a
hard deny, so on that harness the merge fence is refused, and that is the
intended path, not an error to work around.

When the harness refuses a merge fence, do not retry it in another spelling: not
through `gh` directly, a script, or a string run as code. Print the exact command for
the operator to run from their own shell, with the fence's own arguments:

```
gh pr merge <prUrl> --squash --delete-branch
```

(`--match-head-commit <oid>` too when the step pinned one; `az repos pr update`
on Azure DevOps). Wait for the operator to say it ran, then confirm it with
`adlc_forge_pr_view <prUrl> --json state,mergeCommit`: `MERGED` continues the
step exactly as a merge the fence ran would; anything else stops there and
reports the state.

## Reading CI: `adlc_forge_pr_checks` (REQ-719 BR-22, ADR-6)

One call is **one read**, and it never waits. A caller that wants a settled verdict
reads again later; the wait between reads is the caller's, so no call outlasts a
harness's shell limit. On every successful read it returns 0 and prints:

```
checks=<pass|fail|pending|none>
check=<pass|fail|pending|skipped><TAB><name>     # one line per check, in the backend's order
```

The verdict is `fail` when any check failed, else `pending` when any is in flight,
else `pass` when at least one check is reported, else `none`. Every reported check
counts, required or not. A `skipped` check does not change the verdict, so a PR
whose only checks are skipped reads `pass`. A PR with no checks is `none`: not an
error and not a failure, whatever the backend's own command exits with. A forge
error is the usual `error_class=` block and a non-zero return. A check name's tabs,
newlines and other control characters become spaces, so each check is one line. A
state the mapping does not know reads `pending`, never `pass`. A PR ref is required:
with none, nothing is read and the answer is `pr-not-found`.

| Backend | Check | `pass` | `fail` | `pending` | `skipped` |
|---|---|---|---|---|---|
| GitHub | every row `gh pr checks` reports, by its `bucket` | `pass` | `fail`, `cancel` | `pending` | `skipping` |
| Azure DevOps | each policy evaluation whose type is `Build` or `Status` | `approved` | `rejected`, `broken` | `queued`, `running` | `notApplicable` |

**GitHub's exit status is part of its answer.** Measured on `gh` 2.103.3
(2026-11-20): a failing check exits 1 and still prints its rows, a pending one exits
8, a PR with no checks exits 1 with `no checks reported on the '<branch>' branch` on
stderr and nothing on stdout, and an unknown PR exits 1 with `GraphQL: Could not
resolve to a PullRequest with the number of <n>.` So this op does not go through
`_adlc_forge_run`, which takes any non-zero status for a failure. When rows come
back with status 0, 1 or 8, they decide the verdict. With no rows, `no checks
reported` (or status 0) is `none`, and anything else is classified like every other
op's stderr; the unknown-PR line is `pr-not-found`. `@tsv` writes a name's tab,
newline and backslash as `\t`, `\n` and `\\`, and the adapter reads them back.

**Azure DevOps** reads the PR's policy evaluations through `_adlc_forge_run`, so
`fence-run`'s refusal of that backend holds for this op too. A reviewer policy
(minimum reviewers, required reviewers, comments, work items) is not CI and is not
listed. A Build or Status policy is recognized by its type id as well as its display
name, for an organisation whose display names are translated. The name is the
policy's display name, else the status check's `genre/name`, else the build
definition's name. An answer that is not a JSON array is an error, never `none`.

## Normalized result / error surface (BR-4)

Success: newline-delimited `key=value` lines (`url=`, `number=`, `state=`,
`mergedAt=`, `body=`, …) — identical field names from both backends.

Failure: a non-zero return plus

```
error_class=<auth-missing|pr-not-found|pr-already-exists|merge-blocked-by-policy|
             feature-unsupported|local-git|api-refused|network>
raw=<verbatim backend stderr, one raw= line per stderr line>
```

The raw backend stderr is **never swallowed** — the class is for branching, the
`raw=` lines for human diagnosis (LESSON-008). Distinct failures never collapse
into one label.

**`network` is the fall-through default, which makes it the class to distrust
(BUG-201).** `_adlc_forge_classify` substring-matches backend stderr, so a
refusal signature the patterns do not know about does not fail loudly — it
silently acquires `network`, the one class that reads as transient and invites a
retry. BUG-201 was exactly that: every GitHub `mergePullRequest` branch-protection
refusal ("4 of 4 required status checks are expected", "Base branch was
modified", "approving review is required") landed on `network`, and so did the
Azure DevOps completion refusals whose prose says "policies" — plural, which
`*"policy"*` does not match. Both backends share the one classifier, so a missing
pattern is never a single-backend defect.

Consequences for anyone editing the classifier:

- **Add the signature *and* pin it.** `partials/tests/forge.test.sh` §4b holds the
  table of real backend stderr strings mapped to the class each must produce, and
  §4c fails if the classifier can emit a class the header does not document — the
  guard that caught `local-git` having been added by BUG-150 without updating the
  contract line.
- **Order is load-bearing.** After the `pr-already-exists` arm (below), patterns are
  tried most-specific-first, so an
  `auth-missing` or `pr-not-found` signature that happens to mention a policy word
  still wins. Note that `You're not authorized to push to this branch` is a
  *policy* refusal, not `auth-missing`: the credential is fine, the permission is
  the point.
- **A missing CLI is not a missing PR (REQ-719).** With `gh` or `az` off `PATH` the
  shell answers `gh: command not found` (bash, zsh) or `gh: not found` (dash), with
  exit 127. Both hold "not found", and used to read `pr-not-found`, which a caller
  treats as a wrong value to correct. They now fall to the default, and
  `fence-run`'s PR read counts any exit of 126, 127 or above 128 as unverified
  before it looks at the class.

**`api-refused` is a refusal by policy, and no retry gets past it (BUG-332).** Two
sentences carry it, both from a Claude Code cloud session's GitHub proxy, both measured
2026-12-16:

| Words | Before BUG-332 |
|---|---|
| `HTTP 403: GitHub GraphQL is not available from Claude Code sessions; use the REST API …` | `network` |
| `GitHub access to this repository is not enabled for this session. … with credentials. (HTTP 403)` | `auth-missing`, by its word "credentials" |

Each GitHub op answers the first through REST (above), so a caller meets the class from
the second, from a caller that sets `ADLC_FORGE_GH_API=graphql`, or from an
op whose REST call is refused the same way. A caller never retries it: `/proceed` Phase 7
ends its CI wait at once as `ci-unread`, and Step 0 item 8a stops without its second run.
The arm is tried first, before `pr-already-exists`: a policy refusal means the request
never reached GitHub, so no other class can be true of it, and its sentences name pull
requests, merges, drafts and credentials, which later arms match. Both signatures hold
spaces, so no quoted ref can forge them (LESSON-904).

**`pr-already-exists` is the caller's own PR, not a failure to retry (BUG-292).** A
forge holds one open PR for a head and base, and refuses a second.
`adlc_forge_pr_create` is the op that meets the refusal. Three sentences carry it:

| Said by | Words | Names the PR |
|---|---|---|
| `gh pr create`, its own check before it creates | `a pull request for branch "<head>" into branch "<base>" already exists:` | yes: its URL is the next `raw=` line |
| GitHub, when that check did not see the PR | `A pull request already exists for <owner>:<head>.` | no |
| Azure DevOps | `TF401179: An active pull request for the source and target branch already exists.` | no |

Before this class all three read `network`, and a retry of the create is refused
every time. A caller that reads `pr-already-exists` uses the open PR: the one the
`raw=` line names, else the one `adlc_forge_pr_list --head <head> --base <base>
--state open` prints. It never opens one under another title or from another
branch to get past the refusal. The op still returns the backend's status and
prints no `url=`: finding the PR is the caller's read.

This arm is tried **first**, the one exception to most-specific-first. The refusal
quotes the head, the base and the PR's URL, which are the project's own words, so a
branch named `fix/credentials-policy` would otherwise read `auth-missing`. A ref
holds no space, so no branch name can forge the signature itself.

Not measured: none of the three was read off a live forge, since that takes
opening a duplicate PR. `gh`'s sentence is the format string the `gh` 2.103.3
binary holds. GitHub's own is as third-party code that catches it quotes it
(`A pull request already exists for`), found by a web search and not in GitHub's
reference. `TF401179` is confirmed as this refusal by a community module that
catches the code; its prose is unconfirmed, and only the code is matched. A project
whose vendored `forge.sh` is older than this class still reads `network` for the
same words.

**Inline interpreters run isolated (REQ-719).** The JSON helpers at the end of
`forge.sh` run `command python3 -I -c '…'`. Without `-I` Python puts the working
directory first on its path, so a `json.py` or `unicodedata.py` the session left in
its working copy would run, outside any harness sandbox, with the run's credential.
They are standard library only, so isolated mode costs nothing.

**State normalization:** `pr_view.state ∈ {OPEN, MERGED, CLOSED}`. GitHub states
pass through; ADO `active→OPEN`, `completed→MERGED`, `abandoned→CLOSED`.

**Partial success on `pr_merge` (BUG-150, BUG-195).** `gh pr merge` performs a
remote merge and then a local tidy-up, and it aborts that tidy-up at the first
failure — routinely, because the default branch is checked out in another
worktree. The merge is real; gh's exit code is not evidence about it. The adapter
therefore asks the forge what happened and, when the PR is `MERGED`, returns 0
with `state=MERGED` plus a `warn=` line and the demoted `warn_class=`/`raw=`
diagnostics (never `error_class=` — the merge did not fail).

When `--delete-branch` was requested, `pr_merge` additionally emits:

```
branch_deleted=<1|0|skipped-fork>
```

`1` the remote branch is gone (the adapter deleted it, or it was already absent); `0` it survives and the `warn=` line names
the exact `git push origin --delete <branch>` to run; `skipped-fork` the head
branch lives on a fork and is never auto-deleted. **Branch on this field, not on
`warn=` prose** — BUG-195 was precisely a remediation written as an English
sentence in a channel every caller parses for `key=value`. Only the *remote* ref
is the adapter's to clean up; the local branch stays the caller's own cleanup step
(it may still be checked out).

**`--delete-branch` is never forwarded to gh (BUG-252).** gh's `-d` deletes the
local branch as well as the remote one, and since gh 2.103.3 it removes the linked
worktree that has the branch checked out to make the local delete succeed. Run from
the primary checkout, as `/proceed` Phase 8 does, that deleted
`.worktrees/REQ-647` and its gitignored `pipeline-state.json`. The GitHub arm
therefore strips `--delete-branch`/`-d` from the gh argv. Once the PR reads `MERGED`,
it deletes the remote ref itself with `git push origin --delete`, which touches no
local ref, on the clean path and on the partial-success path alike. A PR that is not
`MERGED` after a zero exit (auto-merge, a merge queue) keeps its branch:
`branch_deleted=0`, because deleting the head of an open PR closes it.

**Capability mismatches (BR-5), explicit:** ADO draft (`--draft`/publish), squash
(`--squash` + auto-complete `--status completed`), delete-source-branch, and a
branch-policy block → `merge-blocked-by-policy` (surfaced as a blocker, **never
bypassed** — ethos #6; this covers the prose forms, not just the `TF` codes,
since BUG-201). `pr_comment` on ADO → `feature-unsupported` with the
documented degradation.

<!-- >>> adlc-dev-only -->
## Mock backend (BR-10)

`ADLC_FORGE_MOCK=1` routes every op to an offline fixture dispatcher — no
`gh`/`az`/network. Keyed by:

- `ADLC_FORGE_MOCK_PROVIDER` — `github` | `azure-devops` (default `github`)
- `ADLC_FORGE_MOCK_SCENARIO` — `ok` (default) or any error-class name, which
  means *every* class the classifier can emit, `local-git` included (before
  BUG-201 that one fell to the unknown-scenario arm and came back as `network` —
  the same mislabel, reproduced inside the harness), or a `checks-*` scenario
  (below), which every op but `pr_checks` reads as `ok`

The mock honors the same provider semantics (ADO `pr_comment` →
`feature-unsupported`, normalized state) so it is a faithful stand-in, not a stub
that hides mapping bugs. This is the authoritative test surface for ADO (since
neither `az` nor a live org is required to exercise the mappings).
<!-- <<< adlc-dev-only -->

## ADO REST-via-PAT fallback (documented, NOT shipped in v1 — ADR-2)

The capability spike found `az` absent locally; `az repos` is the documented
primary backend. When `az` is unavailable, each ADO op maps to a single ADO REST
call authenticated by `Authorization: Basic base64(:$PAT)`. The per-op REST
mapping is documented inline at the top of `forge.sh` so a future REQ can
implement it behind the same adapter functions without changing any call site.

## The exec engine's additions (REQ-659 BR-26)

`/sprint --exec` binds an approval to the exact PR an operator saw, so it needs more of
the forge than a merge. Each op below honours `ADLC_FORGE_MOCK`.

| Op | Contract |
|---|---|
| `adlc_forge_pr_view <ref> --fields ...` | also takes `number`, `url`, `headRefName`, `headRefOid`, `baseRefName`, `isCrossRepository`, `files`, `mergeCommit`. `files` is a JSON list of paths, `mergeCommit` an oid, a boolean `true` or `false`. Azure DevOps prints the same keys, its id numeric, with `files=[]` because `az repos pr show` has no file list |
| `adlc_forge_pr_list --head <branch> --state all --json number,url,headRefOid,baseRefName,isCrossRepository` | a JSON array for that head ref, `state` included on Azure DevOps |
| `adlc_forge_branch_protection <branch>` | exactly one of `protected`, `unprotected`, `unknown` on stdout, rc 0. `protected` means the effective rules require a pull request, give the current identity no bypass, forbid force-push and forbid deletion (`tools/adlc/forge_protection.py`). A lookup that failed is `unknown`. Set `GH_TOKEN` to ask about another identity |
| `adlc_forge_commit_prs <sha>` | one merged PR number per line, nothing when none. A failed lookup is an error block and a non-zero return, never an empty answer |
| `adlc_forge_pr_merge <ref> --match-head-commit <oid>` | forwarded on GitHub, so a moved head makes the forge refuse. Azure DevOps cannot pin, and answers `feature-unsupported`: a pinned merge is never unpinned |

**The Azure DevOps flag allowlist.** `adlc_forge_pr_edit`, `adlc_forge_pr_ready` and
`adlc_forge_pr_create` let only `--title --description --draft --source-branch
--target-branch` reach `az`, after translating the call sites' gh-shaped `--body`,
`--body-file`, `--base`, `--head` and `-R`. `--status --auto-complete --squash
--delete-source-branch --bypass-policy`, and any other flag, are refused with
`feature-unsupported` before `az` runs. Those five would complete or bypass a PR
outside `adlc_forge_pr_merge`. The check runs on the mock path too.

<!-- >>> adlc-dev-only -->
**The stateful mock (`tools/adlc/forge_mock.py`).** `ADLC_FORGE_MOCK_STORE=<dir>` sends
every mock call to it: PRs as JSON, a `calls.log` of the argv each op received, and a
`pr_merge` that squashes into the bare remote named in `config.json`, so a local diff
gate sees what a forge would leave. `ADLC_FORGE_MOCK_SCENARIO`, or a `scenario` file in
the store read at each call, selects `head-advances`, `pr-replaced`, `pr-other-repo`,
`cross-repo`, `second-open-pr`, `base-other`, `head-other`, `merged` or a `protection-*`
value. Its `pr_create` refuses a head and base that already have an open PR, with
`pr-already-exists` and the provider's own words (BUG-291, BUG-292). `forge_mock.py
make-head` builds a PR-head commit with plumbing, for fixtures that need a rename, a
symlink, a gitlink or a mode. Without a store, a call that uses none of the above gets
the fixed strings it always got.

**`pr_checks` on the mock (REQ-719 BR-23).** `pr_checks` always goes to
`forge_mock.py`, store or no store. It reads the PR record's `checks` list, and a PR
with none recorded reads `none`. An unknown PR is `pr-not-found`, as on the forge.
Five scenarios replace the list:

| Scenario | Read |
|---|---|
| `checks-pass` | `pass`: one passing check and one skipped |
| `checks-fail` | `fail`: one failing check and one passing |
| `checks-pending` | `pending`: one pending check and one passing |
| `checks-none` | `none` |
| `checks-pending-then-pass` | `pending` on a PR's first read, `pass` on every later one. It counts reads per PR in the store's `checks_reads.json`, so without a store it is a `feature-unsupported` error |

The error-class scenarios are the forge error, as for every op. `forge_mock.py
set-checks <pr> [<state>=<name>]...` writes a PR's list in the store, in order (no
spec writes an empty one). Like `make-head` it is a test helper, not a forge op: it
is not recorded in `calls.log`, and no scenario applies to it.
<!-- <<< adlc-dev-only -->
