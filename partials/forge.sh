# partials/forge.sh — forge-neutral PR-operation adapter (REQ-520).
#
# The SINGLE place gh/az PR commands live (BR-1). Source this partial, then call
# the adapter functions WITHIN THE SAME fenced block (conventions.md cross-fence
# rule), after the fence's ToolkitRoot root line (conventions.md "Bash in skills"):
#   if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi
#   out=$(adlc_forge_pr_view "$pr" --fields state,url); rc=$?
#
# Provider resolution (BR-2): per-project .adlc/config.yml forge.provider >
# machine <ADLC_HOME>/adlc/config.yml forge.provider > auto (origin URL).
# ADLC_HOME defaults to ~/.claude (REQ-654); both it and the delegate venv come from
# partials/adlc-home.sh, loaded below. `auto` on
# an unrecognized host fails loud (never a silent GitHub default). Resolution and
# the key-shaped-auth refusal live in tools/adlc/forge_config.py (no shell YAML
# parsing — REQ-515 ADR-3); the no-config fast path stays pure-shell.
#
# Result/error surface (BR-4), normalized — identical field names from BOTH
# backends. On success: newline-delimited `key=value` lines. On failure:
#   error_class=<auth-missing|pr-not-found|pr-already-exists|merge-blocked-by-policy|
#                feature-unsupported|local-git|api-refused|network>
#   raw=<verbatim backend stderr>          # never swallowed (LESSON-008)
# and a non-zero return. Distinct failures never collapse into one label.
# `api-refused` (BUG-332): the backend refused the API by policy before it did anything,
# and no retry gets past it. `network` is the only class that reads as transient.
#
# State normalization (BR-4): pr_view.state in {OPEN, MERGED, CLOSED}. GitHub
# passes through; ADO active->OPEN, completed->MERGED, abandoned->CLOSED.
#
# CI read (REQ-719 BR-22, ADR-6): adlc_forge_pr_checks <pr> makes ONE read and never
# waits; the wait is the caller's. On a successful read it returns 0 and prints
#   checks=<pass|fail|pending|none>
#   check=<pass|fail|pending|skipped><TAB><name>      one line per check
# fail when any check failed, else pending when any is in flight, else pass when at
# least one is reported (skipped ones count), else none. No checks reported is `none`,
# never an error, whatever the backend's own command exits with.
#
# Backends: github (gh), azure-devops (az repos). The GitHub path is BYTE-COMPATIBLE
# with the pre-migration direct `gh pr` calls (BR-3). ADLC_FORGE_MOCK=1 routes every
# op to an offline fixture dispatcher (BR-10) — no gh/az/network.
#
# GitHub REST route (BUG-332): every `gh pr` subcommand is GraphQL, which Claude Code
# cloud sessions refuse. Each GitHub op runs its `gh pr` command first; when that call is
# refused as `api-refused`, the op runs once more through `gh api` REST and answers in
# the same shape. ADLC_FORGE_GH_API=rest skips the GraphQL call, =graphql never leaves it.
# The route is described above _adlc_forge_gh_api below and in forge.md.
#
# Credentials (BR-6): forge.auth is a source NAME (gh/az/an env-var name). PATs are
# read from the named env var at call time, NEVER echoed/logged/sent to telemetry.
#
# Portability (BR-9): prefixed globals (no `local`), no `set -eu` (return codes are
# the contract), no `\b` in grep -E, no bare $<digit>, no [0] indexing, no `status=`,
# no cross-block function state; $? captured immediately after each sub-call. Runs
# under sh/bash/zsh and Ubuntu bash.
#
# ADO REST-via-PAT fallback (documented, NOT shipped in v1 — ADR-2): when `az` is
# absent, each ADO op maps to a single ADO REST call authenticated by the PAT env
# var. The mapping per op:
#   pr_create -> POST  {org}/{proj}/_apis/git/repositories/{repo}/pullrequests?api-version=7.1
#   pr_view   -> GET   .../pullrequests/{id}?api-version=7.1
#   pr_list   -> GET   .../pullrequests?searchCriteria.status=active&api-version=7.1
#   pr_ready  -> PATCH .../pullrequests/{id}  body {"isDraft":false}
#   pr_edit   -> PATCH .../pullrequests/{id}  body {"title":...,"description":...}
#   pr_merge  -> PATCH .../pullrequests/{id}  body {"status":"completed",
#                "completionOptions":{"deleteSourceBranch":true,"mergeStrategy":"squash"}}
#   pr_comment-> POST  .../pullrequests/{id}/threads (thread API) — feature-unsupported in v1
#   pr_checks -> GET   {org}/{proj}/_apis/policy/evaluations?artifactId=
#                      vstfs:///CodeReview/CodeReviewId/{projectId}/{id}&api-version=7.1-preview.1
# Auth header: `Authorization: Basic base64(:$PAT)`. A future REQ implements this
# behind the same adapter functions without changing any call site.

# --- the machine-state home (REQ-654 BR-1) -----------------------------------
# The same non-fatal load as id-alloc.sh: the adlc-home.sh beside this file (bash
# and zsh can name it), then the vendored copy, then ToolkitRoot's, each proven with
# [ -f ] first. A missing resolver is reported by the call that needs a home.
if [ -n "${BASH_VERSION:-}" ]; then
  _ADLC_FORGE_DIR=$(dirname -- "${BASH_SOURCE}")
elif [ -n "${ZSH_VERSION:-}" ]; then
  # ${(%):-%x} expands to the path of the file currently being sourced under zsh.
  _ADLC_FORGE_DIR=$(dirname -- "${(%):-%x}")
else
  _ADLC_FORGE_DIR=""
fi
if ! command -v adlc_home >/dev/null 2>&1; then
  if [ -n "$_ADLC_FORGE_DIR" ] && [ -f "$_ADLC_FORGE_DIR/adlc-home.sh" ]; then . "$_ADLC_FORGE_DIR/adlc-home.sh"; fi
fi
# Under `fence-run` (ADLC_FENCE_TOOLKIT_ONLY=1, REQ-682 ADR-4) the working copy's arm is
# never taken: the exec model can write it. Unset, every arm reads exactly as before.
if ! command -v adlc_home >/dev/null 2>&1 && { { [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f .adlc/partials/adlc-home.sh ]; } || { [ -n "${ADLC_TOOLKIT_ROOT:-}${HOME+x}" ] && [ -f "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/partials/adlc-home.sh" ]; }; }; then
  if [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f .adlc/partials/adlc-home.sh ]; then . .adlc/partials/adlc-home.sh; else . "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/partials/adlc-home.sh"; fi
fi

# --- internal: resolve provider into ADLC_FORGE_PROVIDER --------------------
# Echoes the provider; exports ADLC_FORGE_PROVIDER. rc!=0 on unrecognized auto.
# Honors the mock override (ADLC_FORGE_MOCK_PROVIDER) so the offline matrix can
# exercise both providers without a real remote.
adlc_forge_provider() {
  adlc_fg_repo=${1:-.}
  if [ "${ADLC_FORGE_MOCK:-0}" = "1" ]; then
    export ADLC_FORGE_PROVIDER="${ADLC_FORGE_MOCK_PROVIDER:-github}"
    printf '%s\n' "$ADLC_FORGE_PROVIDER"
    return 0
  fi
  # Explicit override (callers/tests) short-circuits config + remote probes.
  if [ -n "${ADLC_FORGE_PROVIDER_OVERRIDE:-}" ]; then
    export ADLC_FORGE_PROVIDER="$ADLC_FORGE_PROVIDER_OVERRIDE"
    printf '%s\n' "$ADLC_FORGE_PROVIDER"
    return 0
  fi
  # Config file present anywhere in the precedence chain -> Python resolver
  # (handles project>machine>auto + fail-loud). Otherwise pure-shell auto.
  adlc_fg_cfg_proj="$adlc_fg_repo/.adlc/config.yml"
  # The machine config (REQ-654): $ADLC_CONFIG, else <ADLC_HOME>/adlc/config.yml.
  # An unusable ADLC_HOME fails loud here, naming the variable, rather than reading
  # a default the operator did not choose (BR-2).
  if [ -n "${ADLC_CONFIG:-}" ]; then
    adlc_fg_cfg_mach=$ADLC_CONFIG
  elif command -v adlc_machine_config >/dev/null 2>&1; then
    adlc_fg_cfg_mach=$(adlc_machine_config) || return 2
  else
    echo "forge: partials/adlc-home.sh is not loaded, so the machine config cannot be located (REQ-654) — re-run /init (/adlc:init on the plugin install) to vendor it, or set ADLC_CONFIG" >&2
    return 2
  fi
  if [ -f "$adlc_fg_cfg_proj" ] || [ -f "$adlc_fg_cfg_mach" ]; then
    # The resolver's stderr is CAPTURED and re-emitted, never discarded (BR-4,
    # LESSON-008). It carries two things an operator must see: the fail-loud
    # message on a bad provider / unrecognized host, and — on an exit-0 run —
    # the one `dependency-missing` line that says this machine could not parse
    # the config, so the `forge.provider` it names was not honoured and the
    # provider below was auto-detected from the origin URL instead. Swallowing
    # it made that override silent, which is the whole failure it warns about.
    # One invocation, not two: re-running the resolver to "surface" the error
    # printed it twice and paid for the parse twice.
    adlc_fg_errf=$(mktemp 2>/dev/null || mktemp -t forge)
    adlc_fg_pv=$(_adlc_forge_py "$adlc_fg_repo" resolve-provider "$adlc_fg_repo" 2>"$adlc_fg_errf")
    adlc_fg_rc=$?
    if [ -s "$adlc_fg_errf" ]; then cat "$adlc_fg_errf" >&2; fi
    rm -f "$adlc_fg_errf"
    if [ "$adlc_fg_rc" -eq 0 ] && [ -n "$adlc_fg_pv" ]; then
      export ADLC_FORGE_PROVIDER="$adlc_fg_pv"
      printf '%s\n' "$ADLC_FORGE_PROVIDER"
      return 0
    fi
    if [ "$adlc_fg_rc" -ne 0 ]; then
      # Resolver failed loud (unrecognized host / bad explicit provider); its
      # message is already on stderr, verbatim.
      return 2
    fi
  fi
  # No config: pure-shell auto from origin URL.
  adlc_fg_url=$(git -C "$adlc_fg_repo" remote get-url origin 2>/dev/null)
  case "$adlc_fg_url" in
    *github.com[:/]*)  export ADLC_FORGE_PROVIDER="github" ;;
    *dev.azure.com[:/]*|*.visualstudio.com[:/]*|*.visualstudio.com:*)
                       export ADLC_FORGE_PROVIDER="azure-devops" ;;
    "") echo "forge: cannot auto-detect provider: no 'origin' remote. Set forge.provider in .adlc/config.yml (github|azure-devops)." >&2
        return 2 ;;
    *)  echo "forge: cannot auto-detect provider from origin URL '$adlc_fg_url'. Supported: github, azure-devops. Set forge.provider explicitly." >&2
        return 2 ;;
  esac
  printf '%s\n' "$ADLC_FORGE_PROVIDER"
  return 0
}

# THE ONE INTERPRETER RULE (REQ-609 BR-8, ADR-2).
#
#   Prefer <ADLC_HOME>/delegate-venv/bin/python3 when it is a regular
#   executable file AND that venv carries a `yaml` package directory under
#   lib/python*/site-packages/; otherwise python3 from $PATH. ADLC_HOME defaults
#   to ~/.claude (REQ-654 ADR-3); when it cannot be resolved, python3 from $PATH,
#   and the caller that needs the home reports why.
#
# Written out at three sites, because a partial cannot import Python and a
# Python module cannot be sourced by sh. The other two:
#   * `ensure_adlc_shim` in the root install.sh — the `adlc` shim's own text
#   * tools/adlc/checks.py::_delegate_interpreter — the doctor probes
# Change one, change all three.
#
# Why this file needs it at all: this is the path /proceed actually takes for
# every PR operation, and it ran a bare `python3` while the shim preferred the
# venv — two interpreters answering one question. On a machine whose venv
# predates REQ-609 (openai, no PyYAML) or whose $PATH python3 lacks PyYAML
# (a fresh Mac: PyYAML is NOT shipped by Apple), the loser answers
# `dependency-missing`, forge_config takes its ADR-2 carve-out, and a written
# forge.provider is silently overridden by origin-URL auto-detection.
#
# `find` with a QUOTED pattern rather than a shell glob: this partial is sourced
# under zsh too, where an unmatched glob is an error that writes to stderr and
# aborts the command (LESSON-335). No interpreter is spawned to answer the
# question, so the shim can ask it identically.
#
# Three details of that `find` are what make "identically" true (REQ-609 D1):
#   * `-L`. The shim tests `[ -d "$_d" ]` and checks.py calls `os.path.isdir`,
#     and both FOLLOW symlinks. A `site-packages/yaml` that is a symlink to a
#     directory is an ordinary shape, and a bare `-type d` does not follow it —
#     so this site alone answered no, and one machine got two interpreters.
#   * `*/python*/site-packages/yaml`, not `*/site-packages/yaml`. The other two
#     sites glob `lib/python*`, which a `lib/pypy3.10/...` layout does not
#     satisfy; the unanchored pattern matched it here. Same split, other
#     direction.
#   * the pattern never interpolates the venv path. `-path` takes a PATTERN, so
#     a `$HOME` like `h[1] x` would be read as a character class and match
#     nothing — the identical bug `glob.escape` fixes in checks.py. The venv is
#     passed as find's starting POINT, where it is a literal, and `-maxdepth 3`
#     keeps the walk to `lib/<interpreter>/site-packages/yaml`.
_adlc_forge_python() {
  adlc_fpy_home=""
  if command -v adlc_home >/dev/null 2>&1; then
    adlc_fpy_home=$(adlc_home 2>/dev/null) || adlc_fpy_home=""
  fi
  adlc_fpy_venv="$adlc_fpy_home/delegate-venv"
  adlc_fpy_exe="$adlc_fpy_venv/bin/python3"
  if [ -n "$adlc_fpy_home" ] && [ -f "$adlc_fpy_exe" ] && [ -x "$adlc_fpy_exe" ] && [ -d "$adlc_fpy_venv/lib" ]; then
    adlc_fpy_yaml=$(find -L "$adlc_fpy_venv/lib" -maxdepth 3 -type d \
                      -path '*/python*/site-packages/yaml' 2>/dev/null)
    if [ -n "$adlc_fpy_yaml" ]; then
      printf '%s\n' "$adlc_fpy_exe"
      return 0
    fi
  fi
  printf '%s\n' "python3"
  return 0
}

# Locate and invoke forge_config.py with the two-level fallback (project vendored
# copy first, then toolkit). Args after the repo are passed to the script.
# The toolkit tier is ToolkitRoot's copy (REQ-669 ADR-2). Its default arm reads a
# bare $HOME, so with ADLC_TOOLKIT_ROOT and HOME both unset (where a `set -u` caller
# would abort on it) that tier fails loud with rc 2 instead. Never an empty path:
# `python3 ''` runs `__main__.py` from the current directory, the tree under check.
#
# Every invocation goes through `command` (REQ-609 D5, ADR-3). On the fallback
# arm `$adlc_fp_py` is the BARE WORD `python3`, and this partial is SOURCED into
# the caller's shell — so a function named `python3` there (a debug wrapper, a
# version shim, a planted one) takes precedence over the $PATH lookup and would
# receive the forge_config path, making its stdout the resolved provider.
# `command` bypasses function lookup, which is why the delegate gate's own probe
# already used it; this is the site /proceed takes for every PR operation.
#
# Under `fence-run` (ADLC_FENCE_TOOLKIT_ONLY=1, REQ-682 ADR-4) neither the repo's own
# copy nor the vendored one runs: both are in the working copy, which the exec model
# can write. Only ToolkitRoot's copy does.
_adlc_forge_py() {
  adlc_fp_repo=$1
  shift
  adlc_fp_py=$(_adlc_forge_python)
  adlc_fp_local="$adlc_fp_repo/tools/adlc/forge_config.py"
  adlc_fp_vend="$adlc_fp_repo/.adlc/tools/adlc/forge_config.py"
  if [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f "$adlc_fp_local" ]; then
    command "$adlc_fp_py" "$adlc_fp_local" "$@"
  elif [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f "$adlc_fp_vend" ]; then
    command "$adlc_fp_py" "$adlc_fp_vend" "$@"
  elif [ -z "${ADLC_TOOLKIT_ROOT:-}${HOME+x}" ]; then
    echo "_adlc_forge_py: forge_config.py not found: no vendored copy, and neither ADLC_TOOLKIT_ROOT nor HOME is set" >&2
    return 2
  else
    command "$adlc_fp_py" "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/tools/adlc/forge_config.py" "$@"
  fi
}

# --- internal: normalized error emission ------------------------------------
# _adlc_forge_err <class> <raw-stderr-file-or-string>
# Echoes the normalized class + verbatim raw stderr beneath it (BR-4).
_adlc_forge_err() {
  adlc_fe_class=$1
  adlc_fe_raw=$2
  printf 'error_class=%s\n' "$adlc_fe_class"
  if [ -f "$adlc_fe_raw" ]; then
    while IFS= read -r adlc_fe_line; do
      printf 'raw=%s\n' "$adlc_fe_line"
    done < "$adlc_fe_raw"
  elif [ -n "$adlc_fe_raw" ]; then
    printf 'raw=%s\n' "$adlc_fe_raw"
  fi
}

# Classify backend stderr into a normalized error class. Order matters: the most
# specific signatures first. Anything unmatched is `network` (the conservative
# default for "the call failed but we can't attribute it") — callers still get the
# raw stderr beneath it, so nothing is lost (BR-4).
_adlc_forge_classify() {
  adlc_fc_raw=$1
  case "$adlc_fc_raw" in
    # BUG-332: a refusal by policy, said before the forge did anything: Claude Code cloud
    # sessions refuse GitHub GraphQL (`HTTP 403: GitHub GraphQL is not available from Claude
    # Code sessions; use the REST API …`), and refuse a repository outside the session's
    # scope (`GitHub access to this repository is not enabled for this session. … with
    # credentials. (HTTP 403)`). Both used to fall elsewhere: the first to `network`, the
    # class that invites a retry, the second to `auth-missing` by its word "credentials".
    # No retry and no credential gets past either, so they have a class of their own.
    # FIRST, before BUG-292's arm too: a policy refusal means the request never reached
    # GitHub, so no other class can be true of it, and its long sentences name pull
    # requests, merges, drafts and credentials, words the later arms wait for. Both
    # signatures hold spaces, so no branch, repository or URL quoted elsewhere can forge
    # them (LESSON-904). Each GitHub op answers a GraphQL refusal through REST
    # (_adlc_forge_gh_refused), so a caller sees this class only from the scope refusal, or
    # with ADLC_FORGE_GH_API=graphql. Both sentences measured 2026-12-16.
    *"GraphQL is not available"*|*"is not enabled for this session"*)
      echo "api-refused" ;;
    # BUG-292: a forge refuses a second open PR for one head and base. Three sentences say so:
    # `gh pr create`'s own pre-check (`a pull request for branch "<head>" into branch "<base>"
    # already exists:`, then the PR's URL), GitHub's refusal of the create itself when that
    # pre-check did not see the PR (`A pull request already exists for <owner>:<head>.`), and
    # Azure DevOps's TF401179. They used to fall to `network`, which invites a retry of a
    # create that is refused every time. FIRST, against the order below, because the refusal
    # quotes the head, the base and the PR's URL, which are the project's own words: a branch
    # named `fix/credentials-policy` would otherwise read `auth-missing`. No branch name can
    # forge the signature itself: a ref holds no space. gh's sentence is the format string in
    # the gh 2.103.3 binary. GitHub's own is as third-party code that catches it quotes it, and
    # TF401179 is matched by its code alone. None was read off a live forge (forge.md).
    *"a pull request for branch "*" already exists"*|*"ull request already exists for "*|*"TF401179"*)
      echo "pr-already-exists" ;;
    *"not logged"*|*"auth status"*|*"authentication"*|*"Unauthorized"*|*"TF400813"*|*"PAT"*"not set"*|*"auth-missing"*|*"az login"*|*"gh auth login"*|*"Please run"*"login"*|*"credentials"*)
      echo "auth-missing" ;;
    # A shell's own answer for a backend CLI that is not on PATH: `command not found` (bash,
    # zsh) or `<cmd>: not found` (dash, ash, ksh), with exit 127. It holds "not found" but is
    # not the forge saying a PR does not exist, so it never reads `pr-not-found`, which a
    # caller treats as a wrong value to correct (REQ-719). No class names a missing CLI: it
    # takes the default, and the raw= line says what happened.
    *"command not found"*|*"gh: not found"*|*"az: not found"*|*"git: not found"*|*"python3: not found"*)
      echo "network" ;;
    # `Could not resolve to a PullRequest` is gh 2.103.3's whole answer for an unknown PR
    # number (`GraphQL: … with the number of <n>. (repository.pullRequest)`, measured
    # 2026-11-20): no "Not Found" in it, so it used to fall to `network` (REQ-719).
    *"not found"*|*"Not Found"*|*"could not resolve"*|*"Could not resolve to a PullRequest"*|*"no pull request"*|*"TF401174"*)
      echo "pr-not-found" ;;
    *"policy"*|*"Policy"*|*"required review"*|*"branch protection"*|*"TF402455"*|*"not mergeable"*|*"blocked"*)
      echo "merge-blocked-by-policy" ;;
    # BUG-201 (reported as infrastructure BUG-199): the branch-protection refusals
    # `gh pr merge` surfaces from the GraphQL `mergePullRequest` mutation. Branch
    # protection states its objection in prose that shares NO substring with the
    # patterns above — "4 of 4 required status checks are expected", "Base branch
    # was modified" — so every one of them fell through to the `network` default.
    # That is the one class that reads as transient and invites a retry, while the
    # real fix is to update the branch / wait for checks to re-report / get a
    # review. Kept as its own arm rather than widened into the line above so each
    # signature stays legible and the pre-BUG-201 pattern set is unchanged.
    # `policies` (plural) is here because `*"policy"*` does not match it: the ADO
    # completion refusals say "policies".
    *"required status check"*|*"Required status check"*|\
    *"policies"*|*"Policies"*|*"are not met"*|*"is not met"*|\
    *"review is required"*|*"approving review"*|*"review required"*|*"Required review"*|\
    *"Base branch was modified"*|*"base branch was modified"*|\
    *"Changes must be made through a pull request"*|\
    *"protected branch"*|*"Protected branch"*|\
    *"not authorized to push"*|*"must be approved"*|*"merge queue"*)
      echo "merge-blocked-by-policy" ;;
    *"unsupported"*|*"not supported"*|*"feature-unsupported"*)
      echo "feature-unsupported" ;;
    *"failed to run git"*|*"already used by worktree"*|*"fatal: "*)
      # BUG-150: a LOCAL git failure is not a network condition. It used to fall
      # to the default and be reported as `network`, which reads as transient and
      # invites a retry. Placed after the specific classes above so an auth or
      # policy signature that happens to mention git still wins.
      echo "local-git" ;;
    *)
      echo "network" ;;
  esac
}

# --- mock backend (BR-10) ---------------------------------------------------
# The plugin build for the Claude directory leaves the mock out: the block between the
# dev-only markers below, and the stateful helper it runs. This stand-in is what the
# build keeps, so ADLC_FORGE_MOCK=1 there fails loudly instead of reaching the real forge.
# Everywhere else the mock that follows replaces it (the later definition wins).
_adlc_forge_mock() {
  _adlc_forge_err "feature-unsupported" "ADLC_FORGE_MOCK=1, but this install has no mock forge (test material the plugin build leaves out)"
  return 1
}

# >>> adlc-dev-only
# Deterministic offline fixtures keyed by (op, ADLC_FORGE_MOCK_PROVIDER,
# ADLC_FORGE_MOCK_SCENARIO). SCENARIO defaults to `ok`; set it to an error-class
# name to drive the failure path. Honors provider semantics faithfully:
# ADO pr_comment is feature-unsupported; state normalization differs by provider.
# The `checks-*` scenarios (REQ-719 BR-23) are pr_checks's, which forge_mock.py always
# answers; every other op reads them as `ok`.
_adlc_forge_mock() {
  adlc_mk_op=$1
  adlc_mk_prov="${ADLC_FORGE_MOCK_PROVIDER:-github}"
  adlc_mk_scn="${ADLC_FORGE_MOCK_SCENARIO:-ok}"
  # REQ-659 BR-26: the flag allowlist guards the mock path too, so a refused flag
  # is refused the same way with no `az` on the machine.
  if [ "$adlc_mk_prov" = "azure-devops" ]; then
    case "$adlc_mk_op" in
      pr_create|pr_ready|pr_edit)
        shift
        _adlc_forge_ado_check "$@" || return 1
        set -- "$adlc_mk_op" "$@" ;;
    esac
  fi
  # The stateful mock (REQ-659 ADR-8): a store sends every call to the helper; with
  # no store, only what REQ-659 added does, so the fixed strings below stay as they
  # were for every older call site.
  if _adlc_forge_mock_new "$@"; then
    _adlc_forge_mock_py "$@"
    return $?
  fi
  # ADO pr_comment is always feature-unsupported in v1, regardless of scenario.
  if [ "$adlc_mk_op" = "pr_comment" ] && [ "$adlc_mk_prov" = "azure-devops" ]; then
    _adlc_forge_err "feature-unsupported" "ADO pr_comment is not supported in v1 (no az repos comment subcommand; REST thread API deferred)"
    return 1
  fi
  case "$adlc_mk_scn" in
    ok|checks-pass|checks-fail|checks-pending|checks-none|checks-pending-then-pass) : ;;
    auth-missing|pr-not-found|pr-already-exists|merge-blocked-by-policy|feature-unsupported|local-git|api-refused|network)
      _adlc_forge_err "$adlc_mk_scn" "mock backend ($adlc_mk_prov): simulated $adlc_mk_scn for $adlc_mk_op"
      return 1 ;;
    *)
      _adlc_forge_err "network" "mock backend: unknown scenario '$adlc_mk_scn'"
      return 1 ;;
  esac
  # Happy-path normalized output per op. State normalization is provider-aware:
  # the mock returns already-normalized OPEN/MERGED/CLOSED (the adapter's job).
  case "$adlc_mk_op" in
    pr_create) printf 'url=%s\nnumber=%s\nstate=OPEN\n' "https://mock.forge/$adlc_mk_prov/pr/101" "101" ;;
    pr_ready)  printf 'state=OPEN\n' ;;
    pr_edit)   printf 'url=%s\n' "https://mock.forge/$adlc_mk_prov/pr/101" ;;
    pr_view)   printf 'number=%s\nurl=%s\nstate=%s\nmergedAt=%s\nbody=%s\n' "101" "https://mock.forge/$adlc_mk_prov/pr/101" "OPEN" "" "mock body" ;;
    pr_list)   printf 'number=101|url=https://mock.forge/%s/pr/101|head=feat/REQ-520-forge-adapter\n' "$adlc_mk_prov" ;;
    pr_merge)  printf 'state=MERGED\n' ;;
    pr_comment) printf 'ok=1\n' ;;
    *) _adlc_forge_err "network" "mock backend: unknown op '$adlc_mk_op'"; return 1 ;;
  esac
  return 0
}

# True when this mock call needs tools/adlc/forge_mock.py.
_adlc_forge_mock_new() {
  [ -n "${ADLC_FORGE_MOCK_STORE:-}" ] && return 0
  adlc_mkn_op=$1
  shift
  case "$adlc_mkn_op" in
    branch_protection|commit_prs|pr_checks) return 0 ;;
    pr_view|pr_list|pr_merge)
      for adlc_mkn_a in "$@"; do
        case "$adlc_mkn_a" in
          --head|--match-head-commit|*headRefOid*|*headRefName*|*baseRefName*|*isCrossRepository*|*mergeCommit*|files|files,*|*,files|*,files,*)
            return 0 ;;
        esac
      done ;;
  esac
  return 1
}

# The interpreter rule, and `command` so a function named python3 cannot intercept
# the call (REQ-609 D5). -E, as lane-check.sh does for the engine it runs.
_adlc_forge_mock_py() {
  adlc_mkp_py=$(_adlc_forge_python)
  command "$adlc_mkp_py" -E "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/tools/adlc/forge_mock.py" "$@"
}
# <<< adlc-dev-only

# The Azure DevOps flag allowlist (REQ-659 BR-26 f). What reaches `az` is
# --title --description --draft --source-branch --target-branch. The five flags that
# would complete, abandon or bypass a PR are refused by name before `az` runs, and so
# is anything else unrecognized: the old `--*) :` drop is how a pin went missing
# silently. gh-shaped --body, --body-file, --base, --head and -R are the call sites'
# spelling, and _adlc_forge_ado_run translates them.
_adlc_forge_ado_check() {
  while [ "$#" -gt 0 ]; do
    adlc_fac_a=$1
    shift
    case "$adlc_fac_a" in
      --title|--description|--source-branch|--target-branch|--body|--body-file|--base|--head|-R)
        [ "$#" -gt 0 ] && shift ;;
      --draft)
        case "${1:-}" in true|false) shift ;; esac ;;
      --status|--auto-complete|--squash|--delete-source-branch|--bypass-policy)
        _adlc_forge_err "feature-unsupported" "forge: $adlc_fac_a is refused on the azure-devops backend: it would change a PR's merge state outside adlc_forge_pr_merge"
        return 1 ;;
      -*)
        _adlc_forge_err "feature-unsupported" "forge: $adlc_fac_a is not on the azure-devops flag allowlist"
        return 1 ;;
    esac
  done
  return 0
}

# _adlc_forge_ado_run <create|update> <caller args...>: translate the gh-shaped
# flags, rebuilding "$@" in place (POSIX, word-split-free under zsh), then run az.
_adlc_forge_ado_run() {
  adlc_far_sub=$1
  shift
  _adlc_forge_ado_check "$@" || return 1
  adlc_far_n=$#
  adlc_far_id=""
  while [ "$adlc_far_n" -gt 0 ]; do
    adlc_far_a=$1
    shift
    adlc_far_n=$((adlc_far_n - 1))
    case "$adlc_far_a" in
      --title|--description|--source-branch|--target-branch)
        set -- "$@" "$adlc_far_a" "$1"; shift; adlc_far_n=$((adlc_far_n - 1)) ;;
      --body)
        set -- "$@" --description "$1"; shift; adlc_far_n=$((adlc_far_n - 1)) ;;
      --body-file)
        adlc_far_body=$(cat -- "$1"); shift; adlc_far_n=$((adlc_far_n - 1))
        set -- "$@" --description "$adlc_far_body" ;;
      --base)
        set -- "$@" --target-branch "$1"; shift; adlc_far_n=$((adlc_far_n - 1)) ;;
      --head)
        set -- "$@" --source-branch "$1"; shift; adlc_far_n=$((adlc_far_n - 1)) ;;
      -R)
        shift; adlc_far_n=$((adlc_far_n - 1)) ;;   # az reads the repo from its defaults
      --draft)
        case "${1:-}" in
          true|false)
            if [ "$adlc_far_n" -gt 0 ]; then
              set -- "$@" --draft "$1"; shift; adlc_far_n=$((adlc_far_n - 1))
            else
              set -- "$@" --draft
            fi ;;
          *) set -- "$@" --draft ;;
        esac ;;
      *)
        adlc_far_id=$adlc_far_a ;;
    esac
  done
  if [ "$adlc_far_sub" = "update" ]; then
    _adlc_forge_run -- az repos pr update --id "$adlc_far_id" "$@"
  else
    _adlc_forge_run -- az repos pr create "$@"
  fi
}

# --- backend runner: run a command, capture stderr, classify on failure ------
# _adlc_forge_run -- <cmd...>
# A leading `--` sentinel separates the runner's own (currently none) options from
# the command argv; it is shifted off before exec. Runs the command; on success
# streams stdout; on failure classifies stderr and emits the normalized error
# block. Returns the command's rc (non-zero on failure).
_adlc_forge_run() {
  [ "$1" = "--" ] && shift
  # Under fence-run (REQ-682 BR-5) the Azure DevOps backend is not admitted: `az repos pr`
  # is an exec-scope deny, and a runner fence must not reach it through this function.
  # The flag is set by the runner itself, after it builds the fence's environment.
  if [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" = 1 ] && [ "${1:-}" = "az" ]; then
    echo "opaque_entry_refused: forge: the Azure DevOps backend is not admitted under fence-run (REQ-662 owns its exec route)" >&2
    return 3
  fi
  adlc_rn_errf=$(mktemp 2>/dev/null || mktemp -t forge)
  # shellcheck disable=SC2068 — intentional: run the passed argv as the command.
  adlc_rn_out=$("$@" 2>"$adlc_rn_errf")
  adlc_rn_rc=$?
  if [ "$adlc_rn_rc" -eq 0 ]; then
    [ -n "$adlc_rn_out" ] && printf '%s\n' "$adlc_rn_out"
    rm -f "$adlc_rn_errf"
    return 0
  fi
  adlc_rn_rawall=$(cat "$adlc_rn_errf" 2>/dev/null)
  adlc_rn_class=$(_adlc_forge_classify "$adlc_rn_rawall")
  _adlc_forge_err "$adlc_rn_class" "$adlc_rn_errf"
  rm -f "$adlc_rn_errf"
  return "$adlc_rn_rc"
}

# --- GitHub REST route (BUG-332) --------------------------------------------
# Every `gh pr` subcommand speaks GraphQL, and Claude Code cloud sessions refuse GraphQL
# with a 403 that the classifier reads as `api-refused`. Each GitHub arm still runs its
# `gh pr` command first, so wherever GraphQL answers, the command and its bytes are the
# pre-BUG-332 ones (BR-3). After a GraphQL refusal the arm runs the same op ONCE through
# `gh api` REST. The refusal came before GitHub did anything, so a create, a merge or a
# comment is never done twice. ADLC_FORGE_GH_API=rest skips the GraphQL call;
# =graphql never takes the REST route, and the refusal reaches the caller.
#
# The REST answers keep each op's contract: url=/state= for create, key=value lines for
# view --fields, checks= for checks. view --json/-q and list --json/--jq print what gh
# prints with the same field names, computed by `gh api --jq` over the REST object, so
# a caller's own --jq program runs unchanged. They are shape-compatible, not
# byte-identical: gh api writes `<`, `>` and `&` in a JSON string as <, > and
# &. A flag, field or form this route cannot map is refused with
# feature-unsupported, never dropped. Draft-to-ready has no public REST route: the route
# uses the session's CCR route (`…/pulls/{n}/ccr/ready_for_review`), the one the
# GraphQL refusal names.
_ADLC_FORGE_NL='
'
# gh's JSON field names over one REST pull object.
_ADLC_FORGE_GH_PR_MAP='{number: .number, url: .html_url, state: (if .merged_at != null then "MERGED" elif .state == "open" then "OPEN" else "CLOSED" end), title: .title, body: (.body // ""), isDraft: (.draft == true), createdAt: .created_at, updatedAt: .updated_at, closedAt: .closed_at, mergedAt: .merged_at, mergeCommit: (if .merged_at != null and .merge_commit_sha != null then {oid: .merge_commit_sha} else null end), headRefName: .head.ref, headRefOid: .head.sha, baseRefName: .base.ref, isCrossRepository: (.head.repo == null or .head.repo.full_name != .base.repo.full_name), author: {login: (.user.login // "")}, headRepositoryOwner: {login: (.head.repo.owner.login // "")}, labels: [(.labels // [])[] | {name: .name}], mergeable: (if .mergeable == true then "MERGEABLE" elif .mergeable == false then "CONFLICTING" else "UNKNOWN" end), mergeStateStatus: ((.mergeable_state // "unknown") | ascii_upcase)}'
# The list endpoint omits `mergeable`, and `files` is a call per PR: view only.
_ADLC_FORGE_GH_LIST_FIELDS='number url state title body isDraft createdAt updatedAt closedAt mergedAt mergeCommit headRefName headRefOid baseRefName isCrossRepository author headRepositoryOwner labels'
_ADLC_FORGE_GH_VIEW_FIELDS="$_ADLC_FORGE_GH_LIST_FIELDS mergeable mergeStateStatus files"
# gh pr checks's buckets (gh's own mapping; STARTUP_FAILURE reads fail, not pending).
_ADLC_FORGE_GH_RUNS_JQ='.check_runs[] | [(if .status != "completed" then "pending" else ({"success": "pass", "skipped": "skipping", "neutral": "skipping", "failure": "fail", "timed_out": "fail", "action_required": "fail", "startup_failure": "fail", "cancelled": "cancel"}[.conclusion // ""] // "pending") end), .name] | @tsv'
_ADLC_FORGE_GH_STATUS_JQ='.statuses[] | [({"success": "pass", "failure": "fail", "error": "fail"}[.state] // "pending"), .context] | @tsv'

# True when ADLC_FORGE_GH_API asks for REST without trying GraphQL.
_adlc_forge_gh_rest_first() {
  [ "${ADLC_FORGE_GH_API:-}" = "rest" ]
}

# _adlc_forge_gh_refused <rc> <output>: true when a GitHub arm takes the REST route: its
# gh pr call failed on the GraphQL refusal, and ADLC_FORGE_GH_API is not `graphql`. The
# repository-scope refusal is `api-refused` too, but REST would meet it again.
_adlc_forge_gh_refused() {
  [ "$1" -ne 0 ] || return 1
  [ "${ADLC_FORGE_GH_API:-}" != "graphql" ] || return 1
  case "$2" in
    *"error_class=api-refused"*"GraphQL is not available"*) return 0 ;;
  esac
  return 1
}

# _adlc_forge_gh_api <host> <gh api args...>: one REST call. On failure the response body,
# which gh prints on stdout, is classified and kept with gh's stderr: GitHub's reason
# (`A pull request already exists for …`) is in the body, not in gh's one-line message.
_adlc_forge_gh_api() {
  adlc_ga_host=$1
  shift
  if [ -n "$adlc_ga_host" ]; then set -- --hostname "$adlc_ga_host" "$@"; fi
  adlc_ga_errf=$(mktemp 2>/dev/null || mktemp -t forge)
  adlc_ga_out=$(gh api "$@" 2>"$adlc_ga_errf")
  adlc_ga_rc=$?
  if [ "$adlc_ga_rc" -eq 0 ]; then
    [ -n "$adlc_ga_out" ] && printf '%s\n' "$adlc_ga_out"
    rm -f "$adlc_ga_errf"
    return 0
  fi
  [ -n "$adlc_ga_out" ] && printf '%s\n' "$adlc_ga_out" >> "$adlc_ga_errf"
  adlc_ga_class=$(_adlc_forge_classify "$(cat "$adlc_ga_errf" 2>/dev/null)")
  _adlc_forge_err "$adlc_ga_class" "$adlc_ga_errf"
  rm -f "$adlc_ga_errf"
  return "$adlc_ga_rc"
}

# A value as a jq string literal. Refs hold no newline, and the callers pass refs, logins
# and label names.
_adlc_forge_jq_str() {
  printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
}

# The refusal of a flag or form the REST route cannot map.
_adlc_forge_rest_unmapped() {
  _adlc_forge_err "feature-unsupported" "forge: $1 has no mapping on the GitHub REST route (BUG-332), which this op took because GraphQL was refused"
  return 1
}

# _adlc_forge_rest_sel <csv> <allowed>: the jq object that keeps those fields, as `{a,b}`.
# An unknown field, or one that is not a plain name, is refused before any call.
_adlc_forge_rest_sel() {
  adlc_fs_rest="$1,"
  adlc_fs_ok=" $2 "
  adlc_fs_sel=""
  while [ -n "$adlc_fs_rest" ]; do
    adlc_fs_f=${adlc_fs_rest%%,*}
    adlc_fs_rest=${adlc_fs_rest#*,}
    [ -n "$adlc_fs_f" ] || continue
    case "$adlc_fs_f" in
      *[!A-Za-z]*) _adlc_forge_rest_unmapped "the field '$adlc_fs_f'"; return 1 ;;
    esac
    case "$adlc_fs_ok" in
      *" $adlc_fs_f "*) adlc_fs_sel="$adlc_fs_sel${adlc_fs_sel:+,}$adlc_fs_f" ;;
      *) _adlc_forge_rest_unmapped "the field '$adlc_fs_f'"; return 1 ;;
    esac
  done
  if [ -z "$adlc_fs_sel" ]; then _adlc_forge_rest_unmapped "an empty field list"; return 1; fi
  printf '{%s}\n' "$adlc_fs_sel"
}

# _adlc_forge_rest_repo <-R value>: sets adlc_ft_host (empty for gh's default host) and
# adlc_ft_repo, OWNER/REPO, or gh's own {owner}/{repo} placeholders, which gh resolves
# from the working directory's remotes and GH_REPO as gh pr does.
_adlc_forge_rest_repo() {
  adlc_ft_host=""
  adlc_ft_repo='{owner}/{repo}'
  case "$1" in
    "") : ;;
    */*/*) adlc_ft_host=${1%%/*}; adlc_ft_repo=${1#*/} ;;
    */*) adlc_ft_repo=$1 ;;
    *) _adlc_forge_rest_unmapped "the repository '$1', which is not OWNER/REPO or HOST/OWNER/REPO,"; return 1 ;;
  esac
  return 0
}

# _adlc_forge_rest_target <ref> <-R value>: sets adlc_ft_host, adlc_ft_repo and adlc_ft_num.
# A ref is read as gh reads one: a number, #number, a PR url (its host and repository win),
# or a branch, and no ref is the current branch. A branch is looked up among the repo's
# 100 most recent PRs, an open one first.
_adlc_forge_rest_target() {
  _adlc_forge_rest_repo "$2" || return 1
  adlc_ft_ref=$1
  adlc_ft_num=""
  case "$adlc_ft_ref" in
    http://*|https://*)
      adlc_ft_p=${adlc_ft_ref#*://}
      adlc_ft_host=${adlc_ft_p%%/*}; adlc_ft_p=${adlc_ft_p#*/}
      adlc_ft_o=${adlc_ft_p%%/*}; adlc_ft_p=${adlc_ft_p#*/}
      adlc_ft_n=${adlc_ft_p%%/*}; adlc_ft_p=${adlc_ft_p#*/}
      case "$adlc_ft_p" in
        pull/*) adlc_ft_num=${adlc_ft_p#pull/}; adlc_ft_num=${adlc_ft_num%%/*}; adlc_ft_num=${adlc_ft_num%%[?#]*} ;;
      esac
      adlc_ft_repo="$adlc_ft_o/$adlc_ft_n"
      [ "$adlc_ft_host" = "github.com" ] && adlc_ft_host=""
      case "$adlc_ft_num" in
        '' | *[!0-9]*) _adlc_forge_err "pr-not-found" "forge: $adlc_ft_ref is not a pull request url"; return 1 ;;
      esac
      return 0 ;;
    '#'*) adlc_ft_num=${adlc_ft_ref#'#'} ;;
    *) adlc_ft_num=$adlc_ft_ref ;;
  esac
  case "$adlc_ft_num" in
    '' | *[!0-9]*) : ;;
    *) return 0 ;;
  esac
  adlc_ft_b=$adlc_ft_ref
  [ -n "$adlc_ft_b" ] || adlc_ft_b=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
  adlc_ft_q=$(_adlc_forge_jq_str "$adlc_ft_b")
  adlc_ft_num=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls?state=all&per_page=100" \
    --jq "[.[] | select(.head.ref == $adlc_ft_q)] | (map(select(.state == \"open\")) + .) | .[0].number // empty") \
    || { printf '%s\n' "$adlc_ft_num"; return 1; }
  if [ -z "$adlc_ft_num" ]; then
    _adlc_forge_err "pr-not-found" "no pull requests found for branch \"$adlc_ft_b\""
    return 1
  fi
  return 0
}

# adlc_forge_pr_create's REST route: POST repos/{o}/{r}/pulls.
_adlc_forge_rest_create() {
  adlc_rc_base=""; adlc_rc_head=""; adlc_rc_title=""; adlc_rc_t=0; adlc_rc_body=""
  adlc_rc_bodyf=""; adlc_rc_draft=0; adlc_rc_r=""
  while [ "$#" -gt 0 ]; do
    adlc_rc_a=$1; shift
    case "$adlc_rc_a" in
      --base|-B)      adlc_rc_base=${1-}; [ "$#" -gt 0 ] && shift ;;
      --head|-H)      adlc_rc_head=${1-}; [ "$#" -gt 0 ] && shift ;;
      --title|-t)     adlc_rc_title=${1-}; adlc_rc_t=1; [ "$#" -gt 0 ] && shift ;;
      --body|-b)      adlc_rc_body=${1-}; [ "$#" -gt 0 ] && shift ;;
      --body-file|-F) adlc_rc_bodyf=${1-}; [ "$#" -gt 0 ] && shift ;;
      --repo|-R)      adlc_rc_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      --draft|-d)     adlc_rc_draft=1 ;;
      *) _adlc_forge_rest_unmapped "adlc_forge_pr_create's argument '$adlc_rc_a'"; return 1 ;;
    esac
  done
  if [ "$adlc_rc_t" -ne 1 ]; then _adlc_forge_rest_unmapped "adlc_forge_pr_create without --title"; return 1; fi
  _adlc_forge_rest_repo "$adlc_rc_r" || return 1
  [ -n "$adlc_rc_head" ] || adlc_rc_head=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
  if [ -z "$adlc_rc_base" ]; then
    adlc_rc_base=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo" --jq .default_branch) \
      || { printf '%s\n' "$adlc_rc_base"; return 1; }
  fi
  set -- -X POST "repos/$adlc_ft_repo/pulls" -f "title=$adlc_rc_title" -f "head=$adlc_rc_head" -f "base=$adlc_rc_base"
  if [ -n "$adlc_rc_bodyf" ]; then set -- "$@" -F "body=@$adlc_rc_bodyf"; else set -- "$@" -f "body=$adlc_rc_body"; fi
  [ "$adlc_rc_draft" -eq 1 ] && set -- "$@" -F draft=true
  adlc_rc_out=$(_adlc_forge_gh_api "$adlc_ft_host" "$@" --jq .html_url)
  adlc_rc_rc=$?
  if [ "$adlc_rc_rc" -ne 0 ]; then printf '%s\n' "$adlc_rc_out"; return "$adlc_rc_rc"; fi
  printf 'url=%s\nstate=OPEN\n' "$adlc_rc_out"
  return 0
}

# adlc_forge_pr_ready's REST route: the session's CCR route, after a read that leaves a PR
# that is already ready alone, as gh pr ready does. Where the route does not exist it
# answers 404, which is feature-unsupported here, never pr-not-found: the read just found
# the PR.
_adlc_forge_rest_ready() {
  adlc_rd_ref=""; adlc_rd_r=""
  while [ "$#" -gt 0 ]; do
    adlc_rd_a=$1; shift
    case "$adlc_rd_a" in
      --repo|-R) adlc_rd_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      -*) _adlc_forge_rest_unmapped "adlc_forge_pr_ready's argument '$adlc_rd_a'"; return 1 ;;
      *) [ -n "$adlc_rd_ref" ] || adlc_rd_ref=$adlc_rd_a ;;
    esac
  done
  _adlc_forge_rest_target "$adlc_rd_ref" "$adlc_rd_r" || return 1
  adlc_rd_draft=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls/$adlc_ft_num" --jq .draft) \
    || { printf '%s\n' "$adlc_rd_draft"; return 1; }
  if [ "$adlc_rd_draft" = "true" ]; then
    adlc_rd_out=$(_adlc_forge_gh_api "$adlc_ft_host" -X POST "repos/$adlc_ft_repo/pulls/$adlc_ft_num/ccr/ready_for_review")
    adlc_rd_rc=$?
    if [ "$adlc_rd_rc" -ne 0 ]; then
      case "$adlc_rd_out" in
        "error_class=pr-not-found"*)
          printf 'error_class=feature-unsupported\n'
          printf 'raw=forge: draft to ready has no public REST route, and the CCR route answered 404: this is not a Claude Code session\n'
          printf '%s\n' "$adlc_rd_out" | sed -n 's/^raw=/raw=/p' ;;
        *) printf '%s\n' "$adlc_rd_out" ;;
      esac
      return "$adlc_rd_rc"
    fi
  fi
  printf 'state=OPEN\n'
  return 0
}

# adlc_forge_pr_edit's REST route: PATCH repos/{o}/{r}/pulls/{n}; prints the PR's URL, as
# gh pr edit does.
_adlc_forge_rest_edit() {
  adlc_re_ref=""; adlc_re_r=""; adlc_re_title=""; adlc_re_t=0; adlc_re_body=""; adlc_re_b=0
  adlc_re_bodyf=""; adlc_re_base=""
  while [ "$#" -gt 0 ]; do
    adlc_re_a=$1; shift
    case "$adlc_re_a" in
      --title|-t)     adlc_re_title=${1-}; adlc_re_t=1; [ "$#" -gt 0 ] && shift ;;
      --body|-b)      adlc_re_body=${1-}; adlc_re_b=1; [ "$#" -gt 0 ] && shift ;;
      --body-file|-F) adlc_re_bodyf=${1-}; [ "$#" -gt 0 ] && shift ;;
      --base|-B)      adlc_re_base=${1-}; [ "$#" -gt 0 ] && shift ;;
      --repo|-R)      adlc_re_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      -*) _adlc_forge_rest_unmapped "adlc_forge_pr_edit's argument '$adlc_re_a'"; return 1 ;;
      *) [ -n "$adlc_re_ref" ] || adlc_re_ref=$adlc_re_a ;;
    esac
  done
  _adlc_forge_rest_target "$adlc_re_ref" "$adlc_re_r" || return 1
  set -- -X PATCH "repos/$adlc_ft_repo/pulls/$adlc_ft_num"
  [ "$adlc_re_t" -eq 1 ] && set -- "$@" -f "title=$adlc_re_title"
  [ "$adlc_re_b" -eq 1 ] && set -- "$@" -f "body=$adlc_re_body"
  [ -n "$adlc_re_bodyf" ] && set -- "$@" -F "body=@$adlc_re_bodyf"
  [ -n "$adlc_re_base" ] && set -- "$@" -f "base=$adlc_re_base"
  _adlc_forge_gh_api "$adlc_ft_host" "$@" --jq .html_url
}

# adlc_forge_pr_view's REST route, both modes. --fields prints key=value lines through
# the same helper as the GraphQL path; --json [-q|--jq] prints what gh pr view prints.
_adlc_forge_rest_view() {
  adlc_rv_ref=""; adlc_rv_r=""; adlc_rv_fields=""; adlc_rv_json=""; adlc_rv_j=0
  adlc_rv_jq=""; adlc_rv_q=0
  while [ "$#" -gt 0 ]; do
    adlc_rv_a=$1; shift
    case "$adlc_rv_a" in
      --fields)  adlc_rv_fields=${1-}; [ "$#" -gt 0 ] && shift ;;
      --json)    adlc_rv_json=${1-}; adlc_rv_j=1; [ "$#" -gt 0 ] && shift ;;
      -q|--jq)   adlc_rv_jq=${1-}; adlc_rv_q=1; [ "$#" -gt 0 ] && shift ;;
      --repo|-R) adlc_rv_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      -*) _adlc_forge_rest_unmapped "adlc_forge_pr_view's argument '$adlc_rv_a'"; return 1 ;;
      *) [ -n "$adlc_rv_ref" ] || adlc_rv_ref=$adlc_rv_a ;;
    esac
  done
  adlc_rv_raw=0
  if [ -z "$adlc_rv_fields" ] && { [ "$adlc_rv_j" -eq 1 ] || [ "$adlc_rv_q" -eq 1 ]; }; then adlc_rv_raw=1; fi
  if [ "$adlc_rv_raw" -eq 1 ]; then
    if [ "$adlc_rv_j" -ne 1 ]; then _adlc_forge_rest_unmapped "adlc_forge_pr_view's --jq without --json"; return 1; fi
    adlc_rv_fields=$adlc_rv_json
  fi
  [ -n "$adlc_rv_fields" ] || adlc_rv_fields="state,url,number"
  adlc_rv_sel=$(_adlc_forge_rest_sel "$adlc_rv_fields" "$_ADLC_FORGE_GH_VIEW_FIELDS") \
    || { printf '%s\n' "$adlc_rv_sel"; return 1; }
  _adlc_forge_rest_target "$adlc_rv_ref" "$adlc_rv_r" || return 1
  adlc_rv_prog="$_ADLC_FORGE_GH_PR_MAP"
  case ",$adlc_rv_fields," in
    *,files,*)
      adlc_rv_files=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls/$adlc_ft_num/files?per_page=100" \
        --jq '[.[] | {path: .filename, additions: .additions, deletions: .deletions}]') \
        || { printf '%s\n' "$adlc_rv_files"; return 1; }
      adlc_rv_prog="$adlc_rv_prog | . + {files: $adlc_rv_files}" ;;
  esac
  adlc_rv_prog="$adlc_rv_prog | $adlc_rv_sel"
  if [ "$adlc_rv_raw" -eq 1 ]; then
    [ "$adlc_rv_q" -eq 1 ] && adlc_rv_prog="$adlc_rv_prog | ($adlc_rv_jq)"
    _adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls/$adlc_ft_num" --jq "$adlc_rv_prog"
    return $?
  fi
  adlc_rv_out=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls/$adlc_ft_num" --jq "$adlc_rv_prog") \
    || { printf '%s\n' "$adlc_rv_out"; return 1; }
  printf '%s\n' "$adlc_rv_out" | _adlc_forge_json_to_kv
}

# adlc_forge_pr_list's REST route. gh pr list filters before its limit, so the filter runs
# inside one jq program per page of 100, which carries the rows so far into the next
# page's program as a literal; the page that reaches the limit, or the last page, prints
# "F" and then the caller's answer, every other page "C" and the rows. At most 10 pages
# (1000 PRs) are read.
_adlc_forge_rest_list() {
  adlc_rl_r=""; adlc_rl_state=open; adlc_rl_limit=30; adlc_rl_json=""; adlc_rl_j=0
  adlc_rl_jq=""; adlc_rl_q=0; adlc_rl_filter="true"
  while [ "$#" -gt 0 ]; do
    adlc_rl_a=$1; shift
    case "$adlc_rl_a" in
      --repo|-R)   adlc_rl_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      --head|-H)   adlc_rl_filter="$adlc_rl_filter and .head.ref == $(_adlc_forge_jq_str "${1-}")"; [ "$#" -gt 0 ] && shift ;;
      --base|-B)   adlc_rl_filter="$adlc_rl_filter and .base.ref == $(_adlc_forge_jq_str "${1-}")"; [ "$#" -gt 0 ] && shift ;;
      --author|-A) adlc_rl_filter="$adlc_rl_filter and .user.login == $(_adlc_forge_jq_str "${1-}")"; [ "$#" -gt 0 ] && shift ;;
      --label|-l)  adlc_rl_filter="$adlc_rl_filter and ([(.labels // [])[].name] | index($(_adlc_forge_jq_str "${1-}")) != null)"; [ "$#" -gt 0 ] && shift ;;
      --draft|-d)  adlc_rl_filter="$adlc_rl_filter and .draft == true" ;;
      --state|-s)  adlc_rl_state=${1-}; [ "$#" -gt 0 ] && shift ;;
      --limit|-L)  adlc_rl_limit=${1-}; [ "$#" -gt 0 ] && shift ;;
      --json)      adlc_rl_json=${1-}; adlc_rl_j=1; [ "$#" -gt 0 ] && shift ;;
      -q|--jq)     adlc_rl_jq=${1-}; adlc_rl_q=1; [ "$#" -gt 0 ] && shift ;;
      *) _adlc_forge_rest_unmapped "adlc_forge_pr_list's argument '$adlc_rl_a'"; return 1 ;;
    esac
  done
  if [ "$adlc_rl_j" -ne 1 ]; then _adlc_forge_rest_unmapped "adlc_forge_pr_list without --json"; return 1; fi
  case "$adlc_rl_limit" in
    '' | *[!0-9]*) _adlc_forge_rest_unmapped "adlc_forge_pr_list's --limit '$adlc_rl_limit'"; return 1 ;;
  esac
  case "$adlc_rl_state" in
    open|all) adlc_rl_qs=$adlc_rl_state ;;
    closed)   adlc_rl_qs=closed; adlc_rl_filter="$adlc_rl_filter and .merged_at == null" ;;
    merged)   adlc_rl_qs=closed; adlc_rl_filter="$adlc_rl_filter and .merged_at != null" ;;
    *) _adlc_forge_rest_unmapped "adlc_forge_pr_list's --state '$adlc_rl_state'"; return 1 ;;
  esac
  adlc_rl_sel=$(_adlc_forge_rest_sel "$adlc_rl_json" "$_ADLC_FORGE_GH_LIST_FIELDS") \
    || { printf '%s\n' "$adlc_rl_sel"; return 1; }
  _adlc_forge_rest_repo "$adlc_rl_r" || return 1
  adlc_rl_user="."
  [ "$adlc_rl_q" -eq 1 ] && adlc_rl_user="($adlc_rl_jq)"
  adlc_rl_prev="[]"
  adlc_rl_page=1
  while :; do
    adlc_rl_prog="(length) as \$n | ($adlc_rl_prev + [.[] | select($adlc_rl_filter) | $_ADLC_FORGE_GH_PR_MAP]) as \$acc | if \$n < 100 or (\$acc | length) >= $adlc_rl_limit or $adlc_rl_page >= 10 then \"F\", (\$acc[:$adlc_rl_limit] | map($adlc_rl_sel) | $adlc_rl_user) else \"C\", (\$acc | tojson) end"
    adlc_rl_out=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls?state=$adlc_rl_qs&per_page=100&page=$adlc_rl_page" --jq "$adlc_rl_prog") \
      || { printf '%s\n' "$adlc_rl_out"; return 1; }
    case "$adlc_rl_out" in
      F) return 0 ;;
      "F$_ADLC_FORGE_NL"*) printf '%s\n' "${adlc_rl_out#"F$_ADLC_FORGE_NL"}"; return 0 ;;
      "C$_ADLC_FORGE_NL"*) adlc_rl_prev=${adlc_rl_out#"C$_ADLC_FORGE_NL"}; adlc_rl_page=$((adlc_rl_page + 1)) ;;
      *) _adlc_forge_err "network" "forge: the REST list read printed no page marker"; return 1 ;;
    esac
  done
}

# adlc_forge_pr_merge's REST route: PUT repos/{o}/{r}/pulls/{n}/merge. --delete-branch is
# stripped by the caller, as for gh. --auto and --admin have no REST equivalent.
_adlc_forge_rest_merge() {
  adlc_rm_ref=""; adlc_rm_r=""; adlc_rm_method=""; adlc_rm_sha=""; adlc_rm_subj=""; adlc_rm_s=0
  adlc_rm_body=""; adlc_rm_b=0; adlc_rm_bodyf=""
  while [ "$#" -gt 0 ]; do
    adlc_rm_a=$1; shift
    case "$adlc_rm_a" in
      --squash|-s)         adlc_rm_method=squash ;;
      --merge|-m)          adlc_rm_method=merge ;;
      --rebase|-r)         adlc_rm_method=rebase ;;
      --match-head-commit) adlc_rm_sha=${1-}; [ "$#" -gt 0 ] && shift ;;
      --subject|-t)        adlc_rm_subj=${1-}; adlc_rm_s=1; [ "$#" -gt 0 ] && shift ;;
      --body|-b)           adlc_rm_body=${1-}; adlc_rm_b=1; [ "$#" -gt 0 ] && shift ;;
      --body-file|-F)      adlc_rm_bodyf=${1-}; [ "$#" -gt 0 ] && shift ;;
      --repo|-R)           adlc_rm_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      -*) _adlc_forge_rest_unmapped "adlc_forge_pr_merge's argument '$adlc_rm_a'"; return 1 ;;
      *) [ -n "$adlc_rm_ref" ] || adlc_rm_ref=$adlc_rm_a ;;
    esac
  done
  if [ -z "$adlc_rm_method" ]; then _adlc_forge_rest_unmapped "adlc_forge_pr_merge without --squash, --merge or --rebase"; return 1; fi
  _adlc_forge_rest_target "$adlc_rm_ref" "$adlc_rm_r" || return 1
  set -- -X PUT "repos/$adlc_ft_repo/pulls/$adlc_ft_num/merge" -f "merge_method=$adlc_rm_method"
  [ -n "$adlc_rm_sha" ] && set -- "$@" -f "sha=$adlc_rm_sha"
  [ "$adlc_rm_s" -eq 1 ] && set -- "$@" -f "commit_title=$adlc_rm_subj"
  [ "$adlc_rm_b" -eq 1 ] && set -- "$@" -f "commit_message=$adlc_rm_body"
  [ -n "$adlc_rm_bodyf" ] && set -- "$@" -F "commit_message=@$adlc_rm_bodyf"
  adlc_rm_out=$(_adlc_forge_gh_api "$adlc_ft_host" "$@")
  adlc_rm_rc=$?
  if [ "$adlc_rm_rc" -ne 0 ]; then printf '%s\n' "$adlc_rm_out"; return "$adlc_rm_rc"; fi
  return 0
}

# adlc_forge_pr_comment's REST route: a PR's comments are its issue's.
_adlc_forge_rest_comment() {
  adlc_rk_ref=""; adlc_rk_r=""; adlc_rk_body=""; adlc_rk_bodyf=""
  while [ "$#" -gt 0 ]; do
    adlc_rk_a=$1; shift
    case "$adlc_rk_a" in
      --body|-b)      adlc_rk_body=${1-}; [ "$#" -gt 0 ] && shift ;;
      --body-file|-F) adlc_rk_bodyf=${1-}; [ "$#" -gt 0 ] && shift ;;
      --repo|-R)      adlc_rk_r=${1-}; [ "$#" -gt 0 ] && shift ;;
      -*) _adlc_forge_rest_unmapped "adlc_forge_pr_comment's argument '$adlc_rk_a'"; return 1 ;;
      *) [ -n "$adlc_rk_ref" ] || adlc_rk_ref=$adlc_rk_a ;;
    esac
  done
  _adlc_forge_rest_target "$adlc_rk_ref" "$adlc_rk_r" || return 1
  if [ -n "$adlc_rk_bodyf" ]; then set -- -F "body=@$adlc_rk_bodyf"; else set -- -f "body=$adlc_rk_body"; fi
  adlc_rk_out=$(_adlc_forge_gh_api "$adlc_ft_host" -X POST "repos/$adlc_ft_repo/issues/$adlc_ft_num/comments" "$@")
  adlc_rk_rc=$?
  if [ "$adlc_rk_rc" -ne 0 ]; then printf '%s\n' "$adlc_rk_out"; return "$adlc_rk_rc"; fi
  printf 'ok=1\n'
  return 0
}

# adlc_forge_pr_checks's REST route: the head commit's check runs and its commit statuses,
# the two kinds gh pr checks lists, as the same TSV rows _adlc_forge_checks_norm reads.
_adlc_forge_rest_checks() {
  _adlc_forge_rest_target "$1" "" || return 1
  adlc_rx_sha=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/pulls/$adlc_ft_num" --jq .head.sha) \
    || { printf '%s\n' "$adlc_rx_sha"; return 1; }
  adlc_rx_runs=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/commits/$adlc_rx_sha/check-runs?per_page=100" \
    --jq "$_ADLC_FORGE_GH_RUNS_JQ") || { printf '%s\n' "$adlc_rx_runs"; return 1; }
  adlc_rx_stat=$(_adlc_forge_gh_api "$adlc_ft_host" "repos/$adlc_ft_repo/commits/$adlc_rx_sha/status?per_page=100" \
    --jq "$_ADLC_FORGE_GH_STATUS_JQ") || { printf '%s\n' "$adlc_rx_stat"; return 1; }
  adlc_rx_rows=$adlc_rx_runs
  if [ -n "$adlc_rx_stat" ]; then adlc_rx_rows="$adlc_rx_rows${adlc_rx_rows:+$_ADLC_FORGE_NL}$adlc_rx_stat"; fi
  if [ -z "$adlc_rx_rows" ]; then printf 'checks=none\n'; return 0; fi
  printf '%s\n' "$adlc_rx_rows" | _adlc_forge_checks_norm tsv
}

# _adlc_forge_gh_view_json <ref|""> <fields>: the PR's JSON as gh pr view --json prints it,
# through the adapter, so GraphQL first and REST after a refusal; nothing when neither
# answers. adlc_forge_pr_merge's re-reads use it.
_adlc_forge_gh_view_json() {
  if [ -n "$1" ]; then
    adlc_gv_out=$(adlc_forge_pr_view "$1" --json "$2" 2>/dev/null) || return 1
  else
    adlc_gv_out=$(adlc_forge_pr_view --json "$2" 2>/dev/null) || return 1
  fi
  printf '%s\n' "$adlc_gv_out"
}

# ============================================================================
# Public ops. Each resolves the provider (cheap, cached in ADLC_FORGE_PROVIDER),
# then dispatches. The GitHub branch reproduces the exact pre-migration `gh`
# command/flags (BR-3). All ops honor ADLC_FORGE_MOCK.
# ============================================================================

# adlc_forge_pr_create --base B --head H --title T --body BODY [--draft]
adlc_forge_pr_create() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_create "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      # Byte-compatible with: gh pr create --base .. --head .. --title .. --body .. [--draft]
      # gh pr create prints the new PR URL on stdout. Normalize it to url=/state=.
      # BUG-332: REST after a GraphQL refusal, or first with ADLC_FORGE_GH_API=rest.
      if _adlc_forge_gh_rest_first; then _adlc_forge_rest_create "$@"; return $?; fi
      adlc_fc_out=$(_adlc_forge_run -- gh pr create "$@"); adlc_fc_rc=$?
      if _adlc_forge_gh_refused "$adlc_fc_rc" "$adlc_fc_out"; then _adlc_forge_rest_create "$@"; return $?; fi
      [ "$adlc_fc_rc" -ne 0 ] && { printf '%s\n' "$adlc_fc_out"; return "$adlc_fc_rc"; }
      # The runner already streamed the raw URL; re-emit as a normalized field too.
      printf 'url=%s\nstate=OPEN\n' "$adlc_fc_out"; return 0 ;;
    azure-devops)
      _adlc_forge_ado_run create "$@"; return $? ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_ready <number|url>
adlc_forge_pr_ready() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_ready "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      if ! _adlc_forge_gh_rest_first; then
        adlc_fr_out=$(_adlc_forge_run -- gh pr ready "$@"); adlc_fr_rc=$?
        if ! _adlc_forge_gh_refused "$adlc_fr_rc" "$adlc_fr_out"; then
          [ -n "$adlc_fr_out" ] && printf '%s\n' "$adlc_fr_out"
          [ "$adlc_fr_rc" -eq 0 ] && printf 'state=OPEN\n'
          return "$adlc_fr_rc"
        fi
      fi
      _adlc_forge_rest_ready "$@"; return $? ;;
    azure-devops) _adlc_forge_ado_run update "$@" --draft false; adlc_fr_rc=$?; [ "$adlc_fr_rc" -eq 0 ] && printf 'state=OPEN\n'; return "$adlc_fr_rc" ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_edit <number|url> [--title T] [--body BODY] [--body-file F]
adlc_forge_pr_edit() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_edit "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      if ! _adlc_forge_gh_rest_first; then
        adlc_fed_out=$(_adlc_forge_run -- gh pr edit "$@"); adlc_fed_rc=$?
        if ! _adlc_forge_gh_refused "$adlc_fed_rc" "$adlc_fed_out"; then
          [ -n "$adlc_fed_out" ] && printf '%s\n' "$adlc_fed_out"
          return "$adlc_fed_rc"
        fi
      fi
      _adlc_forge_rest_edit "$@"; return $? ;;
    azure-devops)
      # gh's --title/--body/--body-file map to az repos pr update
      # --title/--description; _adlc_forge_ado_run translates them, and refuses
      # anything off the allowlist before az runs (REQ-659 BR-26 f).
      _adlc_forge_ado_run update "$@"; return $? ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_view <number|url> --fields f1,f2,...   (normalized mode)
#                    | <number|url> --json … [-q …] [-R …]   (raw passthrough)
#
# Two modes, by flag shape:
#   * --fields f1,f2,…  -> normalized: emits requested fields as key=value with
#     state coerced to {OPEN,MERGED,CLOSED} (the cross-backend contract).
#   * gh-native --json/-q/--jq/-R (no --fields) -> raw passthrough: the GitHub
#     backend forwards the WHOLE argv verbatim to `gh pr view`, so callers that
#     need the raw body string (e.g. footprint reads) stay byte-identical (BR-3).
#     ADO has no raw-gh shape; it always normalizes via `az repos pr show`.
adlc_forge_pr_view() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_view "$@"; return $?; }
  adlc_fv_ref=""
  adlc_fv_fields=""
  adlc_fv_raw_mode=0
  for adlc_fv_a in "$@"; do
    case "$adlc_fv_a" in
      --json|-q|--jq|-R|--repo) adlc_fv_raw_mode=1 ;;
    esac
  done
  # Locate --fields (normalized mode) and the ref positional without consuming
  # the gh-native flags (which raw mode forwards verbatim).
  adlc_fv_prev=""
  for adlc_fv_a in "$@"; do
    if [ "$adlc_fv_prev" = "--fields" ]; then adlc_fv_fields=$adlc_fv_a; fi
    case "$adlc_fv_a" in
      --*|-*) : ;;
      *) [ -z "$adlc_fv_ref" ] && [ "$adlc_fv_prev" != "--fields" ] && adlc_fv_ref=$adlc_fv_a ;;
    esac
    adlc_fv_prev=$adlc_fv_a
  done
  [ -n "$adlc_fv_fields" ] && adlc_fv_raw_mode=0
  [ -n "$adlc_fv_fields" ] || adlc_fv_fields="state,url,number"
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      # BUG-332: both modes take the REST route after a GraphQL refusal.
      if _adlc_forge_gh_rest_first; then _adlc_forge_rest_view "$@"; return $?; fi
      if [ "$adlc_fv_raw_mode" = "1" ]; then
        # Byte-compatible raw passthrough: exactly `gh pr view <args…>`.
        adlc_fv_raw=$(_adlc_forge_run -- gh pr view "$@"); adlc_fv_rc=$?
        if _adlc_forge_gh_refused "$adlc_fv_rc" "$adlc_fv_raw"; then _adlc_forge_rest_view "$@"; return $?; fi
        [ -n "$adlc_fv_raw" ] && printf '%s\n' "$adlc_fv_raw"
        return "$adlc_fv_rc"
      fi
      adlc_fv_raw=$(_adlc_forge_run -- gh pr view "$adlc_fv_ref" --json "$adlc_fv_fields"); adlc_fv_rc=$?
      if _adlc_forge_gh_refused "$adlc_fv_rc" "$adlc_fv_raw"; then _adlc_forge_rest_view "$@"; return $?; fi
      [ "$adlc_fv_rc" -ne 0 ] && { printf '%s\n' "$adlc_fv_raw"; return "$adlc_fv_rc"; }
      # GitHub states already match {OPEN,MERGED,CLOSED}; emit normalized k=v.
      printf '%s\n' "$adlc_fv_raw" | _adlc_forge_json_to_kv ;;
    azure-devops)
      adlc_fv_raw=$(_adlc_forge_run -- az repos pr show --id "$adlc_fv_ref"); adlc_fv_rc=$?
      [ "$adlc_fv_rc" -ne 0 ] && { printf '%s\n' "$adlc_fv_raw"; return "$adlc_fv_rc"; }
      # ADO status active|completed|abandoned -> OPEN|MERGED|CLOSED (BR-4).
      printf '%s\n' "$adlc_fv_raw" | _adlc_forge_ado_view_to_kv ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_list --state open --branch-pattern PAT
#                    | --head <branch> --state all --json number,url,headRefOid,baseRefName,isCrossRepository
# The --head form (REQ-659 BR-26 b) returns a JSON array on both backends.
adlc_forge_pr_list() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_list "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      if ! _adlc_forge_gh_rest_first; then
        adlc_fl_out=$(_adlc_forge_run -- gh pr list "$@"); adlc_fl_rc=$?
        if ! _adlc_forge_gh_refused "$adlc_fl_rc" "$adlc_fl_out"; then
          [ -n "$adlc_fl_out" ] && printf '%s\n' "$adlc_fl_out"
          return "$adlc_fl_rc"
        fi
      fi
      _adlc_forge_rest_list "$@"; return $? ;;
    azure-devops)
      adlc_fl_head=""
      adlc_fl_prev=""
      for adlc_fl_a in "$@"; do
        [ "$adlc_fl_prev" = "--head" ] && adlc_fl_head=$adlc_fl_a
        adlc_fl_prev=$adlc_fl_a
      done
      if [ -n "$adlc_fl_head" ]; then
        adlc_fl_raw=$(_adlc_forge_run -- az repos pr list --source-branch "$adlc_fl_head" --status all); adlc_fl_rc=$?
        [ "$adlc_fl_rc" -ne 0 ] && { printf '%s\n' "$adlc_fl_raw"; return "$adlc_fl_rc"; }
        printf '%s\n' "$adlc_fl_raw" | _adlc_forge_ado_list_norm
        return $?
      fi
      _adlc_forge_run -- az repos pr list "$@"; return $? ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_merge <number|url> [--squash] [--delete-branch] [--match-head-commit <oid>]
#
# --match-head-commit pins the merge to the head a caller verified (REQ-659 BR-11): a
# head that moved makes the forge refuse. GitHub forwards it. The Azure DevOps backend
# cannot pin, so it answers feature-unsupported: a pinned merge is never unpinned.
adlc_forge_pr_merge() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_merge "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      # BUG-252: `--delete-branch` is never handed to gh. gh's `-d` means "delete
      # the local AND the remote branch", and gh 2.103.3 makes the local delete
      # succeed by first REMOVING the linked worktree that has the branch checked
      # out. /proceed Phase 8 merges from the primary checkout while the REQ's
      # worktree still holds the branch, so gh deleted `.worktrees/REQ-647`, and
      # the gitignored pipeline-state.json in it, before Step 8b could write the
      # terminal record. The contract had assumed git would refuse; gh no longer
      # leaves the decision to git. Strip the flag (rebuilding "$@" in place, which
      # is POSIX and word-split-free under zsh) and delete the remote ref below with
      # `git push origin --delete`, which touches no local ref (LESSON-572). The
      # local branch and its worktree stay the caller's to remove, in order.
      adlc_fm_delreq=0
      adlc_fm_n=$#
      while [ "$adlc_fm_n" -gt 0 ]; do
        adlc_fm_a=$1; shift; adlc_fm_n=$((adlc_fm_n - 1))
        case "$adlc_fm_a" in
          --delete-branch|-d) adlc_fm_delreq=1 ;;
          *) set -- "$@" "$adlc_fm_a" ;;
        esac
      done
      # BUG-150: `gh pr merge` can exit non-zero after the merge API call has
      # landed, when a LOCAL step it runs afterwards fails. Returning that
      # verbatim reported three completed merges as failures, classified
      # `network` — the one class that invites a retry against an already-merged
      # PR. The common trigger was gh's branch cleanup colliding with the default
      # branch checked out in ANOTHER worktree, which is the normal state for any
      # agent session working out of `.worktrees/`.
      #
      # The exit code is a claim; the PR's state is the evidence. Capture the
      # runner's normalized output rather than letting it stream, and on failure
      # ask the forge what actually happened before believing it.
      # BUG-332: REST after a GraphQL refusal, or first with ADLC_FORGE_GH_API=rest. The
      # re-reads below go through the adapter (_adlc_forge_gh_view_json), so they do too.
      if _adlc_forge_gh_rest_first; then
        adlc_fm_out=$(_adlc_forge_rest_merge "$@"); adlc_fm_rc=$?
      else
        adlc_fm_out=$(_adlc_forge_run -- gh pr merge "$@"); adlc_fm_rc=$?
        if _adlc_forge_gh_refused "$adlc_fm_rc" "$adlc_fm_out"; then
          adlc_fm_out=$(_adlc_forge_rest_merge "$@"); adlc_fm_rc=$?
        fi
      fi
      # PR ref = first non-flag positional (same extraction the ADO arm does).
      adlc_fm_ref=""
      adlc_fm_prev=""
      for adlc_fm_a in "$@"; do
        case "$adlc_fm_a" in
          --*) : ;;
          *) [ "$adlc_fm_prev" != "--match-head-commit" ] && [ -z "$adlc_fm_ref" ] && adlc_fm_ref="$adlc_fm_a" ;;
        esac
        adlc_fm_prev=$adlc_fm_a
      done
      if [ "$adlc_fm_rc" -ne 0 ]; then
        if [ -z "$adlc_fm_ref" ] || ! _adlc_forge_gh_view_json "$adlc_fm_ref" state \
             | grep -q '"state":"MERGED"'; then
          # Genuinely not merged — re-emit the runner's error block unchanged.
          [ -n "$adlc_fm_out" ] && printf '%s\n' "$adlc_fm_out"
          return "$adlc_fm_rc"
        fi
        # Merged after all. Report success, but never silently: every warn= below
        # carries this prefix so the caller knows gh did not finish cleanly.
        adlc_fm_pfx='merge completed remotely, but gh exited non-zero after it'
      else
        adlc_fm_pfx='merge completed'
      fi
      adlc_fm_state=MERGED
      adlc_fm_branch=""
      adlc_fm_fork=""
      if [ "$adlc_fm_delreq" -eq 1 ]; then
        # One call for every fact the deletion needs. `isCrossRepository` guards the
        # case that must never be auto-deleted: a PR from a fork, where the head
        # branch belongs to someone else's repo. `state` guards a zero exit that did
        # not merge (auto-merge, a merge queue): deleting an open PR's head closes it.
        # No ref means "the current branch's PR", which `gh pr view` resolves too.
        adlc_fm_meta=$(_adlc_forge_gh_view_json "$adlc_fm_ref" state,headRefName,isCrossRepository)
        adlc_fm_branch=$(printf '%s' "$adlc_fm_meta" \
          | sed -n 's/.*"headRefName":"\([^"]*\)".*/\1/p')
        case "$adlc_fm_meta" in *'"isCrossRepository":true'*) adlc_fm_fork=1 ;; esac
        adlc_fm_vs=$(printf '%s' "$adlc_fm_meta" | sed -n 's/.*"state":"\([^"]*\)".*/\1/p')
        [ -n "$adlc_fm_vs" ] && adlc_fm_state=$adlc_fm_vs
      fi
      printf 'state=%s\n' "$adlc_fm_state"
      if [ "$adlc_fm_delreq" -eq 1 ] && [ -n "$adlc_fm_fork" ]; then
        printf 'warn=%s; the source branch is on a fork and was NOT deleted (never auto-deleted)\n' "$adlc_fm_pfx"
        printf 'branch_deleted=skipped-fork\n'
      elif [ "$adlc_fm_delreq" -eq 1 ] && [ "$adlc_fm_state" != "MERGED" ]; then
        printf 'warn=gh exited 0 but the PR is %s, not MERGED (auto-merge or a merge queue); the source branch was kept, because deleting it would close the PR\n' "$adlc_fm_state"
        printf 'branch_deleted=0\n'
      elif [ "$adlc_fm_delreq" -eq 1 ] && [ -n "$adlc_fm_branch" ]; then
        # BUG-195: `--delete-branch` is a request, so finish it here rather than
        # emitting an imperative sentence into a machine-read channel. Idempotent by
        # construction: a remote ref that is already gone is the state we wanted.
        adlc_fm_delerr=$(git -C "${ADLC_FORGE_REPO:-.}" push origin --delete \
          "$adlc_fm_branch" 2>&1); adlc_fm_delrc=$?
        if [ "$adlc_fm_delrc" -eq 0 ]; then
          [ "$adlc_fm_rc" -ne 0 ] && printf 'warn=%s; the adapter deleted the remote branch (local branch, if any, is the caller to clean up)\n' "$adlc_fm_pfx"
          printf 'branch_deleted=1\n'
        else
          case "$adlc_fm_delerr" in
            *"remote ref does not exist"*)
              [ "$adlc_fm_rc" -ne 0 ] && printf 'warn=%s; the remote branch was already gone\n' "$adlc_fm_pfx"
              printf 'branch_deleted=1\n' ;;
            *)
              printf 'warn=%s, but the adapter could not delete the remote branch — remove it with: git push origin --delete %s\n' "$adlc_fm_pfx" "$adlc_fm_branch"
              printf 'branch_deleted=0\n'
              printf '%s\n' "$adlc_fm_delerr" | sed 's/^/delete_raw=/' ;;
          esac
        fi
      elif [ "$adlc_fm_delreq" -eq 1 ]; then
        # The branch name could not be resolved.
        printf 'warn=%s; the source branch could not be resolved and is likely NOT deleted — remove it with: git push origin --delete <branch>\n' "$adlc_fm_pfx"
        printf 'branch_deleted=0\n'
      elif [ "$adlc_fm_rc" -ne 0 ]; then
        printf 'warn=%s\n' "$adlc_fm_pfx"
      fi
      # Demote the captured error block to warnings so the diagnostics survive
      # without the output claiming failure.
      [ "$adlc_fm_rc" -ne 0 ] && [ -n "$adlc_fm_out" ] \
        && printf '%s\n' "$adlc_fm_out" | sed 's/^error_class=/warn_class=/'
      return 0 ;;
    azure-devops)
      # REQ-523 BR-9: callers pass gh-shaped flags (`<ref> --squash --delete-branch`).
      # `az repos pr update` does NOT understand `--squash` (bare) or `--delete-branch`;
      # forwarding "$@" verbatim made the ADO merge error out. Split the PR ref (first
      # non-flag positional) from the gh-shaped flags and TRANSLATE:
      #   --squash         -> --squash true
      #   --delete-branch  -> --delete-source-branch true
      # Other gh-only flags (e.g. --merge/--rebase/--admin) are dropped for v1; never
      # forwarded verbatim. --status completed is always set (auto-complete the PR).
      # Build the az flag list portably (no arrays — sh/bash/zsh parity): rebuild the
      # positional set so the ref and translated flags survive word boundaries safely.
      adlc_fm_ref=""
      adlc_fm_squash=""
      adlc_fm_delsrc=""
      for adlc_fm_a in "$@"; do
        case "$adlc_fm_a" in
          --squash)        adlc_fm_squash="--squash true" ;;
          --delete-branch) adlc_fm_delsrc="--delete-source-branch true" ;;
          --match-head-commit)
            _adlc_forge_err "feature-unsupported" "adlc_forge_pr_merge (azure-devops): --match-head-commit cannot be honoured; refusing rather than merge unpinned (REQ-659 BR-26 e)"
            return 1 ;;
          --merge|--rebase|--admin|--auto) : ;;  # gh-only; drop (never forward to az)
          --*) : ;;                               # any other gh-only flag; drop
          *) [ -z "$adlc_fm_ref" ] && adlc_fm_ref="$adlc_fm_a" ;;  # first positional = ref
        esac
      done
      if [ -z "$adlc_fm_ref" ]; then
        _adlc_forge_err "pr-not-found" "adlc_forge_pr_merge (azure-devops): no PR id/url positional in args: $*"
        return 1
      fi
      # Rebuild argv as: --id <ref> --status completed [--squash true] [--delete-source-branch true]
      # via `set --` so each translated token is a distinct word (no eval, no array).
      set -- --id "$adlc_fm_ref" --status completed
      [ -n "$adlc_fm_squash" ] && set -- "$@" --squash true
      [ -n "$adlc_fm_delsrc" ] && set -- "$@" --delete-source-branch true
      # Policy blocks surface as merge-blocked-by-policy via the classifier (never
      # bypassed — ethos #6).
      _adlc_forge_run -- az repos pr update "$@"; adlc_fm_rc=$?
      [ "$adlc_fm_rc" -eq 0 ] && printf 'state=MERGED\n'; return "$adlc_fm_rc" ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_branch_protection <branch> — exactly one of protected, unprotected,
# unknown on stdout, always rc 0 (REQ-659 BR-8, BR-26 c). `protected` is defined in
# tools/adlc/forge_protection.py; a failed lookup is never `protected`. Runs as whatever
# identity GH_TOKEN names, which is how a caller asks about the child's token. The `gh
# api` placeholders resolve from the working directory, hence the subshell.
adlc_forge_branch_protection() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock branch_protection "$@"; return $?; }
  adlc_fb_branch=${1:-}
  if [ -z "$adlc_fb_branch" ] || ! adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null 2>&1; then
    printf 'unknown\n'
    return 0
  fi
  case "$ADLC_FORGE_PROVIDER" in
    github) : ;;
    *) printf 'unknown\n'; return 0 ;;
  esac
  adlc_fb_dir=$(mktemp -d 2>/dev/null || mktemp -d -t forge)
  (
    cd "${ADLC_FORGE_REPO:-.}" 2>/dev/null || exit 1
    gh api "repos/{owner}/{repo}/rules/branches/$adlc_fb_branch" >"$adlc_fb_dir/rules.json" 2>/dev/null \
      || : >"$adlc_fb_dir/rules.failed"
    adlc_fb_ids=$(_adlc_forge_ruleset_ids "$adlc_fb_dir/rules.json")
    # A pipe, not `for x in $list`: zsh does not split an unquoted variable (LESSON-329).
    printf '%s\n' "$adlc_fb_ids" | while IFS= read -r adlc_fb_id; do
      [ -n "$adlc_fb_id" ] || continue
      gh api "repos/{owner}/{repo}/rulesets/$adlc_fb_id" >"$adlc_fb_dir/ruleset-$adlc_fb_id.json" 2>/dev/null \
        || rm -f "$adlc_fb_dir/ruleset-$adlc_fb_id.json"
    done
    adlc_fb_err=$(gh api "repos/{owner}/{repo}/branches/$adlc_fb_branch/protection" 2>&1 >"$adlc_fb_dir/classic.json")
    if [ "$?" -ne 0 ]; then
      rm -f "$adlc_fb_dir/classic.json"
      case "$adlc_fb_err" in
        *"Branch not protected"*) : ;;
        *) : >"$adlc_fb_dir/classic.failed" ;;
      esac
    fi
    gh api "repos/{owner}/{repo}" >"$adlc_fb_dir/repo.json" 2>/dev/null || rm -f "$adlc_fb_dir/repo.json"
    gh api user --jq .login >"$adlc_fb_dir/login" 2>/dev/null || rm -f "$adlc_fb_dir/login"
  )
  adlc_fb_py=$(_adlc_forge_python)
  adlc_fb_out=$(command "$adlc_fb_py" -E "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/tools/adlc/forge_protection.py" "$adlc_fb_dir" 2>/dev/null) || adlc_fb_out=unknown
  rm -rf "$adlc_fb_dir"
  case "$adlc_fb_out" in
    protected|unprotected) printf '%s\n' "$adlc_fb_out" ;;
    *) printf 'unknown\n' ;;
  esac
  return 0
}

# adlc_forge_commit_prs <sha> — the numbers of the merged PRs associated with a commit,
# one per line, nothing when there are none (REQ-659 BR-26 d). A failed lookup is an
# error block and a non-zero return, never an empty answer.
adlc_forge_commit_prs() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock commit_prs "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      (
        cd "${ADLC_FORGE_REPO:-.}" 2>/dev/null || exit 1
        _adlc_forge_run -- gh api "repos/{owner}/{repo}/commits/$1/pulls" --jq '.[] | select(.merged_at != null) | .number'
      )
      return $? ;;
    *) _adlc_forge_err "feature-unsupported" "adlc_forge_commit_prs has no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_comment <number|url> --body BODY
adlc_forge_pr_comment() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_comment "$@"; return $?; }
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      if ! _adlc_forge_gh_rest_first; then
        adlc_fcm_out=$(_adlc_forge_run -- gh pr comment "$@"); adlc_fcm_rc=$?
        if ! _adlc_forge_gh_refused "$adlc_fcm_rc" "$adlc_fcm_out"; then
          [ -n "$adlc_fcm_out" ] && printf '%s\n' "$adlc_fcm_out"
          [ "$adlc_fcm_rc" -eq 0 ] && printf 'ok=1\n'
          return "$adlc_fcm_rc"
        fi
      fi
      _adlc_forge_rest_comment "$@"; return $? ;;
    azure-devops) _adlc_forge_err "feature-unsupported" "ADO pr_comment is not supported in v1 (no az repos comment subcommand; REST thread API deferred)"; return 1 ;;
    *) _adlc_forge_err "feature-unsupported" "no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# adlc_forge_pr_checks <number|url> — ONE read of a PR's CI state (REQ-719 BR-22, ADR-6).
#
# It never waits: a caller that wants a settled verdict reads again, and the time between
# reads is the caller's. The output contract is in the header above. Every reported check
# counts, required or not. A PR ref is required: gh with no ref reads the current branch's
# PR, which is not necessarily the one the caller holds.
#
# GitHub. `gh pr checks` answers with its exit status as well as its rows: 1 when a check
# failed, 8 while one is pending, and 1 with `no checks reported on the '<branch>' branch`
# on stderr for a PR that has none (gh 2.103.3, measured 2026-11-20). _adlc_forge_run takes
# any non-zero status for a failure, so this arm captures gh itself. Rows decide the
# verdict whenever there are any; stderr is read only when there are none.
#
# Azure DevOps. The PR's policy evaluations: only Build and Status policies are CI, so a
# reviewer policy is not listed. `az` goes through _adlc_forge_run, so fence-run's refusal
# of the Azure DevOps backend (REQ-682 BR-5) holds for this op too.
adlc_forge_pr_checks() {
  [ "${ADLC_FORGE_MOCK:-0}" = "1" ] && { _adlc_forge_mock pr_checks "$@"; return $?; }
  adlc_fk_ref=${1:-}
  if [ -z "$adlc_fk_ref" ]; then
    _adlc_forge_err "pr-not-found" "adlc_forge_pr_checks: no PR number or url was given, so nothing was read"
    return 1
  fi
  adlc_forge_provider "${ADLC_FORGE_REPO:-.}" >/dev/null || return 2
  case "$ADLC_FORGE_PROVIDER" in
    github)
      if _adlc_forge_gh_rest_first; then _adlc_forge_rest_checks "$adlc_fk_ref"; return $?; fi
      adlc_fk_errf=$(mktemp 2>/dev/null || mktemp -t forge)
      adlc_fk_rows=$(gh pr checks "$adlc_fk_ref" --json name,bucket --jq '.[] | [.bucket, .name] | @tsv' 2>"$adlc_fk_errf")
      adlc_fk_rc=$?
      adlc_fk_err=$(cat "$adlc_fk_errf" 2>/dev/null)
      adlc_fk_none=0
      if [ -n "$adlc_fk_rows" ]; then
        # 0 all settled, 1 one failed, 8 one pending: each is an answer when rows came back.
        case "$adlc_fk_rc" in
          0|1|8)
            rm -f "$adlc_fk_errf"
            printf '%s\n' "$adlc_fk_rows" | _adlc_forge_checks_norm tsv
            return $? ;;
        esac
      elif [ "$adlc_fk_rc" -eq 0 ]; then
        adlc_fk_none=1
      else
        case "$adlc_fk_err" in
          *"no checks reported"*) adlc_fk_none=1 ;;
        esac
      fi
      if [ "$adlc_fk_none" -eq 1 ]; then
        rm -f "$adlc_fk_errf"
        printf 'checks=none\n'
        return 0
      fi
      adlc_fk_class=$(_adlc_forge_classify "$adlc_fk_err")
      # BUG-332: a GraphQL refusal is read again through REST, once.
      if _adlc_forge_gh_refused "$adlc_fk_rc" "error_class=$adlc_fk_class$_ADLC_FORGE_NL$adlc_fk_err"; then
        rm -f "$adlc_fk_errf"
        _adlc_forge_rest_checks "$adlc_fk_ref"
        return $?
      fi
      _adlc_forge_err "$adlc_fk_class" "$adlc_fk_errf"
      rm -f "$adlc_fk_errf"
      return "$adlc_fk_rc" ;;
    azure-devops)
      adlc_fk_json=$(_adlc_forge_run -- az repos pr policy list --id "$adlc_fk_ref" --output json); adlc_fk_rc=$?
      if [ "$adlc_fk_rc" -ne 0 ]; then
        [ -n "$adlc_fk_json" ] && printf '%s\n' "$adlc_fk_json"
        return "$adlc_fk_rc"
      fi
      printf '%s\n' "$adlc_fk_json" | _adlc_forge_checks_norm ado
      return $? ;;
    *) _adlc_forge_err "feature-unsupported" "adlc_forge_pr_checks has no backend for provider '$ADLC_FORGE_PROVIDER'"; return 1 ;;
  esac
}

# --- JSON -> key=value helpers (no jq dependency; gh emits compact JSON) -----
# Every inline interpreter runs `command python3 -I`: isolated mode puts neither the working
# directory nor a PYTHON* variable nor the user site on its path, so a `json.py` the session
# planted in its working copy is never imported, outside the sandbox, with the run's
# credential (REQ-719). The helpers are standard library only, and `command` bypasses a
# function named python3, as _adlc_forge_py does (REQ-609 D5).
# GitHub: pass-through state. Minimal parser for the flat fields gh --json emits.
_adlc_forge_json_to_kv() {
  command python3 -I -c '
import sys, json
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if isinstance(d, dict):
    for k, v in d.items():
        if k == "mergeCommit":
            v = v.get("oid", "") if isinstance(v, dict) else ""
        elif k == "files" and isinstance(v, list):
            v = [f.get("path", "") if isinstance(f, dict) else f for f in v]
        if isinstance(v, bool):
            v = "true" if v else "false"
        elif isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(",", ":"))
        print(f"{k}={v}")
'
}

# The ids of the rulesets an effective-rules response names, one per line.
_adlc_forge_ruleset_ids() {
  command python3 -I -c '
import sys, json
try:
    with open(sys.argv[1]) as fh:
        rules = json.load(fh)
except Exception:
    sys.exit(0)
if isinstance(rules, list):
    for i in sorted({r.get("ruleset_id") for r in rules if isinstance(r, dict)} - {None}):
        print(i)
' "$1"
}

# ADO: normalize `status` -> state {OPEN,MERGED,CLOSED}; surface url/number/title.
_adlc_forge_ado_view_to_kv() {
  command python3 -I -c '
import sys, json
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not isinstance(d, dict):
    sys.exit(0)
status = (d.get("status") or "").lower()
state = {"active": "OPEN", "completed": "MERGED", "abandoned": "CLOSED"}.get(status, status.upper())
print(f"state={state}")
num = d.get("pullRequestId")
if num is not None:
    print(f"number={num}")
url = d.get("url") or d.get("_links", {}).get("web", {}).get("href")
if url:
    print(f"url={url}")
ct = d.get("closedDate")
if status == "completed" and ct:
    print(f"mergedAt={ct}")
desc = d.get("description")
if desc is not None:
    print(f"body={desc}")
def ref(name):
    value = d.get(name) or ""
    return value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
print(f"headRefName={ref('sourceRefName')}")
print(f"baseRefName={ref('targetRefName')}")
print("headRefOid=" + ((d.get("lastMergeSourceCommit") or {}).get("commitId") or ""))
print("mergeCommit=" + ((d.get("lastMergeCommit") or {}).get("commitId") or ""))
print("isCrossRepository=" + ("true" if d.get("forkSource") else "false"))
print("files=[]")
'
}

# ADO: `az repos pr list` to the GitHub shape of the --head form (REQ-659 BR-26 b).
_adlc_forge_ado_list_norm() {
  command python3 -I -c '
import sys, json
try:
    rows = json.load(sys.stdin)
except Exception:
    print("[]")
    sys.exit(0)
out = []
def ref(value):
    value = value or ""
    return value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
for d in rows if isinstance(rows, list) else []:
    status = (d.get("status") or "").lower()
    out.append({"number": d.get("pullRequestId"), "url": d.get("url") or "",
                "headRefOid": (d.get("lastMergeSourceCommit") or {}).get("commitId") or "",
                "baseRefName": ref(d.get("targetRefName")),
                "isCrossRepository": bool(d.get("forkSource")),
                "state": {"active": "OPEN", "completed": "MERGED", "abandoned": "CLOSED"}.get(status, status.upper())})
print(json.dumps(out))
'
}

# The CI rows of one read, printed as adlc_forge_pr_checks's contract (REQ-719 ADR-6).
# Mode `tsv` reads gh's `[.bucket, .name] | @tsv` rows, undoing @tsv's escapes; mode `ado`
# reads the JSON array of an Azure DevOps PR's policy evaluations, keeping the Build and
# Status ones (their type ids, for an organisation whose display names are translated).
# A name's tabs, newlines, other control characters and the line and paragraph separators
# (U+2028, U+2029, which Python's splitlines() splits on) become spaces, so each check is
# one line. A state the mapping does not know reads pending, never pass. An answer that
# is not a JSON array is an error, never `none`.
_adlc_forge_checks_norm() {
  command python3 -I -c '
import json, sys, unicodedata
mode = sys.argv[1]
text = sys.stdin.buffer.read().decode("utf-8", "replace")
def obj(value):
    return value if isinstance(value, dict) else {}
def one_line(name):
    return "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in str(name))
def unescape(field):
    out, i = [], 0
    while i < len(field):
        if field[i] == "\\" and i + 1 < len(field):
            out.append({"t": "\t", "n": "\n", "r": "\r", "\\": "\\"}.get(field[i + 1], field[i:i + 2]))
            i += 2
        else:
            out.append(field[i])
            i += 1
    return "".join(out)
rows = []
if mode == "tsv":
    buckets = {"pass": "pass", "fail": "fail", "cancel": "fail", "pending": "pending",
               "skipping": "skipped"}
    for line in text.split("\n"):
        if line:
            bucket, _, name = line.partition("\t")
            rows.append((buckets.get(bucket.strip(), "pending"), unescape(name)))
else:
    try:
        evaluations = json.loads(text)
    except ValueError:
        evaluations = None
    if not isinstance(evaluations, list):
        print("error_class=network")
        print("raw=adlc_forge_pr_checks: the policy evaluations are not a JSON array")
        sys.exit(1)
    ci_types = ("0609b952-1397-4640-95ec-e00a01b2c241", "cbdc66da-9728-4af8-aada-9a5a32e4a226")
    statuses = {"approved": "pass", "rejected": "fail", "broken": "fail", "queued": "pending",
                "running": "pending", "notapplicable": "skipped"}
    for ev in evaluations:
        conf = obj(obj(ev).get("configuration"))
        kind = obj(conf.get("type"))
        if kind.get("displayName") not in ("Build", "Status") and \
                str(kind.get("id") or "").lower() not in ci_types:
            continue
        settings = obj(conf.get("settings"))
        name = settings.get("displayName") or settings.get("defaultDisplayName")
        if not name and settings.get("statusName"):
            name = "/".join(p for p in (settings.get("statusGenre"), settings.get("statusName")) if p)
        name = name or obj(ev.get("context")).get("buildDefinitionName") or \
            kind.get("displayName") or "check"
        rows.append((statuses.get(str(ev.get("status") or "").lower(), "pending"), name))
states = [state for state, _ in rows]
if "fail" in states:
    verdict = "fail"
elif "pending" in states:
    verdict = "pending"
elif states:
    verdict = "pass"
else:
    verdict = "none"
lines = ["checks=" + verdict] + ["check=%s\t%s" % (state, one_line(name)) for state, name in rows]
sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
' "$1"
}
