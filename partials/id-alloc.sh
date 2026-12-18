# partials/id-alloc.sh — collision-safe id allocation, remote as source of truth (REQ-518).
#
# Source this partial, then call adlc_alloc_id WITHIN THE SAME fenced block, after the
# fence's ToolkitRoot root line (conventions.md "Bash in skills"):
#   if [ -f .adlc/partials/id-alloc.sh ]; then . .adlc/partials/id-alloc.sh; else . "$ADLC_TOOLKIT_ROOT/partials/id-alloc.sh"; fi
#   REQ_NUM=$(adlc_alloc_id req)
#   # `exit 1` inside adlc_alloc_id's subshell terminates only the subshell — REQ_NUM
#   # would be silently empty. Guard the parent context (REQ-416 verify D-pass).
#   [ -n "$REQ_NUM" ] || { echo "ERROR: failed to allocate REQ number — aborting" >&2; exit 1; }
#
# The three counters (req/bug/lesson) share ONE allocation helper parameterized by
# kind (BR-5), replacing the near-identical inline blocks in /spec, /bugfix, /wrapup.
# Allocation order (BR-1): derive remote high-water -> max(remote, local) -> allocate
# max+1 -> fast-forward the local counter, all inside the existing mkdir lock with its
# symlink/TOCTOU guards intact. The local counter is a CACHE, not an authority.
# Machine state needs no installer (REQ-669 BR-6): the plugin route never runs
# install.sh, so the home may not exist yet. adlc_alloc_id creates the lock's parent
# directory before it takes the lock (the lock mkdir needs it), and an absent counter
# bootstraps from the local scan as it always has.
#
# The machine-global counters, their lock dirs and the reservations ledger live under
# ADLC_HOME, default ~/.claude (REQ-654 BR-1), resolved by partials/adlc-home.sh. This
# file sources that partial once, at load: its own directory first (bash and zsh can
# name it), then the two-level convention. With ADLC_HOME unset every path is the
# literal it always was, so a consumer still carrying a pre-REQ-654 copy of this file
# reads and writes exactly the same counters (REQ-654 BR-3, AC-11).
#
# Functions exported:
#   adlc_id_kind_counter <kind>   -> prints the <ADLC_HOME> counter path for the kind
#   adlc_id_kind_lockdir <kind>   -> prints the mkdir-lock dir path for the kind
#   adlc_id_kind_prefix  <kind>   -> prints the id prefix (REQ|BUG|LESSON)
#   adlc_id_kind_scan    <kind>   -> prints "<find-path-glob> <find-type>" for bootstrap
#   adlc_id_list_max     <list>   -> max of a newline-separated number list (zsh-safe)
#   adlc_remote_artifact_nums <repo> <kind> <prefix>  -> prints "<nums>\n<ran>" where
#                                   <ran>=1 iff a forge-aware artifact scan actually ran
#   adlc_remote_high     <kind>   -> prints "<high_water> <degraded>" (BR-2)
#   adlc_alloc_id        <kind>   -> prints max(local,remote)+1; fast-forwards the counter
#
# Degradation signalling (REQ-523 BR-2): adlc_remote_high prints TWO space-separated
# tokens on stdout — "<high_water> <degraded>" — because both callers invoke it through
# command substitution ($(...)), a subshell whose variable writes can NEVER reach the
# parent (LESSON-015). The old "sets ADLC_ALLOC_DEGRADED=1 in the CALLER's env" contract
# was structurally broken (the write died with the subshell); it is removed. The degraded
# bit is 1 whenever ANY source that should have run for the requested kind could not run
# or failed: ls-remote failure, gh absent AND git-transport fallback failed, gh api
# failure with no fallback, an Azure DevOps scan that could not run, a non-GitHub/non-ADO
# forge with no usable scan, or no participating remote at all. A warning is also emitted
# to stderr. The branch scan and the artifact scan are INDEPENDENT derivation sources
# (BR-1): a failure of one never skips the other for the same repo. For kind=lesson
# (branch-less), the artifact scan is the ONLY source, so its absence is ALWAYS degraded
# with a warning — never a silent 0 (BR-3). Allocation NEVER blocks on network
# availability — a degraded derivation still allocates from local state.
#
# Portable across sh/bash/zsh (BR-6): prefixed globals (no `local`), no `\b` in grep -E,
# no bare $<digit>, no [0] indexing, no `status=` variable, and NO `for x in $var`
# iteration over newline-separated lists — zsh does not word-split unquoted parameter
# expansions (SH_WORD_SPLIT off by default), so the whole list arrives as one word
# (BUG-116). Reduce lists via printf '%s\n' pipelines instead (LESSON-329). Modeled on
# trial-merge.sh.
#
# Prefix-sibling safety (REQ-524 audit): every id match in this file is either a
# maximal-munch EXTRACTION (`grep -oE '<PREFIX>-[0-9][0-9]*'` — ERE `*` is greedy, so
# scanning for REQ-120 against `REQ-1200-slug` extracts the full `1200`, never a
# truncated `120`) reduced by numeric max, or an exact-equality compare on the
# extracted number (`grep -qx` in id-recheck.sh). There is NO substring/`grep <id>`
# membership test keyed on a bare id, so REQ-120 vs REQ-1200 cannot cross-match
# (cf. renumber.py's _id_boundary_re/_id_boundary_ere; LESSON-016 substring buckets).

# --- the machine-state home (REQ-654 BR-1) ------------------------------------------
# Loaded once, here, from the first of three candidates that exists: the adlc-home.sh
# beside this file (bash and zsh can name the file being sourced, as id-recheck.sh
# finds id-alloc.sh), then the vendored .adlc/partials/ copy, then ToolkitRoot's. Every
# candidate is proven with [ -f ] before it is sourced, the last one included, so the
# load can never be fatal under sh: most of this file (adlc_main_worktree, the list
# helpers) needs no home, and a missing resolver is reported loudly by _adlc_id_home
# at the one call that does. ToolkitRoot's operand is not reached with neither
# ADLC_TOOLKIT_ROOT nor HOME set (a `set -u` caller would abort on it).
if [ -n "${BASH_VERSION:-}" ]; then
  _ADLC_ALLOC_DIR=$(dirname -- "${BASH_SOURCE}")
elif [ -n "${ZSH_VERSION:-}" ]; then
  # ${(%):-%x} expands to the path of the file currently being sourced under zsh.
  _ADLC_ALLOC_DIR=$(dirname -- "${(%):-%x}")
else
  _ADLC_ALLOC_DIR=""
fi
if ! command -v adlc_home >/dev/null 2>&1; then
  if [ -n "$_ADLC_ALLOC_DIR" ] && [ -f "$_ADLC_ALLOC_DIR/adlc-home.sh" ]; then . "$_ADLC_ALLOC_DIR/adlc-home.sh"; fi
fi
# Under `fence-run` (ADLC_FENCE_TOOLKIT_ONLY=1) the working copy's arm is never taken
# (REQ-682 ADR-4); unset, it reads exactly as before.
if ! command -v adlc_home >/dev/null 2>&1 && { { [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f .adlc/partials/adlc-home.sh ]; } || { [ -n "${ADLC_TOOLKIT_ROOT:-}${HOME+x}" ] && [ -f "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/partials/adlc-home.sh" ]; }; }; then
  if [ "${ADLC_FENCE_TOOLKIT_ONLY:-0}" != 1 ] && [ -f .adlc/partials/adlc-home.sh ]; then . .adlc/partials/adlc-home.sh; else . "${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/partials/adlc-home.sh"; fi
fi

# _adlc_id_home — the home, or rc 1 with one stderr line. Never a literal fallback:
# a second spelling of the rule here is the drift the parity test exists to stop.
_adlc_id_home() {
  if command -v adlc_home >/dev/null 2>&1; then
    adlc_home
    return $?
  fi
  echo "ERROR: partials/adlc-home.sh is not loaded, so the machine-state home cannot be resolved (REQ-654) — re-run /init (/adlc:init on the plugin install) to vendor it, or check the toolkit install" >&2
  return 1
}

# --- numeric normalizer -------------------------------------------------------------
# Strip leading zeros so a value is treated as DECIMAL, not octal: in sh/bash/zsh
# `$(( 042 ))` is 34 (octal). Portable across all three (no `10#` bashism). Keeps a
# lone 0 as 0; empty input -> 0.
adlc_id_dec() {
  printf '%s' "${1:-0}" | sed -E 's/^0+([0-9])/\1/' | sed -E 's/^$/0/'
}

# --- newline-safe list max ------------------------------------------------------------
# Max of a newline-separated number list, portable to zsh: never `for x in $var`
# (BUG-116 — zsh passes the whole list as one word and the integer test explodes).
# Each line is decimal-normalized (octal trap) before the sort. Empty input -> 0.
# A non-numeric line fails LOUD (ERROR on stderr, prints nothing, rc 2) instead of
# spamming per-candidate `[: integer expression expected` and degrading silently.
adlc_id_list_max() {
  adlc_lm_in=$(printf '%s\n' "${1:-}" | sed -E '/^[[:space:]]*$/d')
  if [ -z "$adlc_lm_in" ]; then echo 0; return 0; fi
  if printf '%s\n' "$adlc_lm_in" | grep -qvE '^[0-9]+$'; then
    echo "ERROR: adlc_id_list_max: non-numeric candidate in id list — refusing integer compare (BUG-116)" >&2
    return 2
  fi
  printf '%s\n' "$adlc_lm_in" | sed -E 's/^0+([0-9])/\1/' | sort -n | tail -1
}

# --- kind mappers (one table; three kinds; BR-8 one namespace per kind) -------------

adlc_id_kind_prefix() {
  case "$1" in
    req)    echo "REQ" ;;
    bug)    echo "BUG" ;;
    lesson) echo "LESSON" ;;
    assume) echo "ASSUME" ;;
    *) echo "adlc_id_kind_prefix: unknown kind '$1' (want req|bug|lesson|assume)" >&2; return 2 ;;
  esac
}

# --- main-worktree resolution (BUG-210) ----------------------------------------------
# `git rev-parse --show-toplevel` returns the CURRENT worktree. Inside a linked worktree
# that is NOT the repo whose siblings define the machine-global namespace: `/proceed` and
# `/sprint` run every pipeline in `<repo>/.worktrees/<id>` or `<repo>/.claude/worktrees/<id>`,
# so the parent-of-toplevel default for ADLC_REPOS_ROOT resolves to the worktree CONTAINER
# and the scan collapses from every repo on the machine to one checkout. BR-11 makes the
# scan root define the namespace, so a narrowed root silently narrows the namespace — and
# it is NOT flagged degraded, because a worktree has a perfectly good `origin` and every
# source "succeeds" against it. That is BUG-210: three REQ ids double-issued on 2026-08-31.
#
# `--git-common-dir` points at the MAIN worktree's .git for both a main checkout and a
# linked worktree, so its parent is the main worktree in both cases. Prints nothing (rc 1)
# outside a git repo, so callers keep their existing "not a repo" branch.
adlc_main_worktree() {
  adlc_mw_common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
  # --path-format needs git >= 2.31; fall back to resolving a possibly-relative answer.
  if [ -z "$adlc_mw_common" ]; then
    adlc_mw_raw=$(git rev-parse --git-common-dir 2>/dev/null) || return 1
    [ -n "$adlc_mw_raw" ] || return 1
    adlc_mw_common=$(cd "$adlc_mw_raw" 2>/dev/null && pwd) || return 1
  fi
  [ -n "$adlc_mw_common" ] || return 1
  adlc_mw_top=$(cd "$(dirname "$adlc_mw_common")" 2>/dev/null && pwd) || return 1
  [ -n "$adlc_mw_top" ] || return 1
  printf '%s\n' "$adlc_mw_top"
}

# The counter path. req/bug/lesson are machine-global (one file under ADLC_HOME);
# `assume` is PER-REPO (BR-12): the reservation makes the per-project namespace
# collision-safe across clones without globalizing it. The per-repo counter/lock live
# under the allocating repo's .adlc/, resolved from the current git worktree.
adlc_id_kind_counter() {
  case "$1" in
    req|bug|lesson)
      adlc_ic_home=$(_adlc_id_home) || return 2
      echo "$adlc_ic_home/.global-next-$1" ;;
    assume)
      adlc_ic_top=$(adlc_main_worktree)
      [ -n "$adlc_ic_top" ] || { echo "adlc_id_kind_counter: assume requires a git repo (main-worktree resolution failed)" >&2; return 2; }
      echo "$adlc_ic_top/.adlc/.next-assume" ;;
    *) echo "adlc_id_kind_counter: unknown kind '$1'" >&2; return 2 ;;
  esac
}

adlc_id_kind_lockdir() {
  case "$1" in
    req|bug|lesson)
      adlc_il_home=$(_adlc_id_home) || return 2
      echo "$adlc_il_home/.global-next-$1.lock.d" ;;
    assume)
      adlc_il_top=$(adlc_main_worktree)
      [ -n "$adlc_il_top" ] || { echo "adlc_id_kind_lockdir: assume requires a git repo (main-worktree resolution failed)" >&2; return 2; }
      echo "$adlc_il_top/.adlc/.next-assume.lock.d" ;;
    *) echo "adlc_id_kind_lockdir: unknown kind '$1'" >&2; return 2 ;;
  esac
}

# Prints "<find -path glob> <find -type flag>" for the bootstrap scan. REQ specs are
# directories (-type d); bugs, lessons, and assumptions are .md files (-type f) —
# deliberate, do not "correct" (see /bugfix SKILL.md note).
adlc_id_kind_scan() {
  case "$1" in
    req)    echo "*/.adlc/specs/REQ-* d" ;;
    bug)    echo "*/.adlc/bugs/BUG-* f" ;;
    lesson) echo "*/.adlc/knowledge/lessons/LESSON-* f" ;;
    assume) echo "*/.adlc/knowledge/assumptions/ASSUME-* f" ;;
    *) echo "adlc_id_kind_scan: unknown kind '$1'" >&2; return 2 ;;
  esac
}

# --- forge-aware artifact-path mapper -----------------------------------------------
# Prints the in-repo path that holds the merged artifacts for a kind.
adlc_id_kind_artifact_path() {
  case "$1" in
    req)    echo ".adlc/specs" ;;
    bug)    echo ".adlc/bugs" ;;
    lesson) echo ".adlc/knowledge/lessons" ;;
    assume) echo ".adlc/knowledge/assumptions" ;;
    *) echo "adlc_id_kind_artifact_path: unknown kind '$1'" >&2; return 2 ;;
  esac
}

# --- forge host classifier (REQ-523 M4/BR-5) ----------------------------------------
# Classify an origin URL into a forge family, mirroring forge.sh adlc_forge_provider's
# host-detection shape so the artifact scan resolves the SAME way the real PR ops do
# (LESSON-392). Prints: github | azure-devops | other.
adlc_forge_host_class() {
  case "$1" in
    *github.com[:/]*)                                  echo "github" ;;
    *dev.azure.com[:/]*|*.visualstudio.com[:/]*|*.visualstudio.com:*) echo "azure-devops" ;;
    *)                                                 echo "other" ;;
  esac
}

# --- git-transport merged-artifact scan (REQ-523 BR-4/BR-5) -------------------------
# Forge-AGNOSTIC merged-artifact listing read straight from the REMOTE's default branch
# over git transport alone — works for gh-absent GitHub AND Azure DevOps (both speak
# git), never touching the local working tree. Resolve the default-branch tip via
# ls-remote, shallow-fetch that exact object if it is not already local (a stale clone
# may lack the newest tip), then ls-tree the artifact directory. Prints the artifact
# numbers (may be empty); rc 0 iff the scan actually ran (ls-tree succeeded), rc 1 if it
# could not run (transport failure). Never prints non-numeric noise.
# --- artifact-listing filter (BUG-145) -----------------------------------------------
# Reads raw artifact-listing lines on stdin (gh basenames OR ls-tree paths) and emits
# either the extracted numbers (mode=nums, the historical behavior) or the full entry
# BASENAMES (mode=names — used by the recheck's own-artifact self-identification,
# which must compare full names because a number alone cannot distinguish the current
# work item's own merged artifact from a colleague's duplicate at the same number).
adlc_id_artifact_filter() {
  adlc_af_prefix=$1; adlc_af_mode=${2:-nums}
  if [ "$adlc_af_mode" = "names" ]; then
    awk -F/ '{print $NF}' | grep -E "^$adlc_af_prefix-[0-9]"
  else
    grep -oE "$adlc_af_prefix-[0-9][0-9]*" | grep -oE '[0-9][0-9]*'
  fi
  return 0
}

adlc_remote_git_artifact_nums() {
  adlc_ga_repo=$1; adlc_ga_kind=$2; adlc_ga_prefix=$3; adlc_ga_mode=${4:-nums}
  adlc_ga_path=$(adlc_id_kind_artifact_path "$adlc_ga_kind") || return 1
  adlc_ga_tip=$(git -C "$adlc_ga_repo" ls-remote origin HEAD 2>/dev/null | awk '{print $1; exit}')
  [ -n "$adlc_ga_tip" ] || return 1
  # ls-tree fails if the tip object isn't local yet; shallow-fetch it and retry once.
  adlc_ga_tree=$(git -C "$adlc_ga_repo" ls-tree --name-only "$adlc_ga_tip" "$adlc_ga_path/" 2>/dev/null)
  if [ $? -ne 0 ]; then
    git -C "$adlc_ga_repo" fetch --depth=1 -q origin "$adlc_ga_tip" 2>/dev/null || return 1
    adlc_ga_tree=$(git -C "$adlc_ga_repo" ls-tree --name-only "$adlc_ga_tip" "$adlc_ga_path/" 2>/dev/null) || return 1
  fi
  printf '%s\n' "$adlc_ga_tree" | adlc_id_artifact_filter "$adlc_ga_prefix" "$adlc_ga_mode"
  return 0
}

# --- shared forge-aware artifact scan (REQ-523 BR-4/BR-5/BR-6) -----------------------
# The SINGLE artifact-derivation surface used by BOTH adlc_remote_high and
# adlc_recheck_id (BR-6 — no recheck-only copy). For a repo + kind, derive the merged
# artifact id numbers and report whether a scan actually ran.
# Prints two lines:
#   line 1: the newline-joined artifact numbers, joined by spaces (may be empty)
#   line 2: "1" if a scan ran (result is authoritative), "0" if no scan could run
# GitHub: try the cheap `gh api contents` read first; on gh-absent OR gh failure, fall
# through to the forge-agnostic git-transport scan. Azure DevOps + any other git host:
# the git-transport scan directly (BR-5 parity). The only "no scan ran" outcomes are an
# unrecognized host with no usable scan, or git-transport failure with no gh path.
adlc_remote_artifact_nums() {
  adlc_an_repo=$1; adlc_an_kind=$2; adlc_an_prefix=$3; adlc_an_mode=${4:-nums}
  adlc_an_url=$(git -C "$adlc_an_repo" remote get-url origin 2>/dev/null)
  adlc_an_host=$(adlc_forge_host_class "$adlc_an_url")
  adlc_an_nums=""
  adlc_an_ran=0

  if [ "$adlc_an_host" = "github" ]; then
    # Fast path: gh api contents on owner/repo parsed from the URL.
    adlc_an_owner=$(printf '%s' "$adlc_an_url" \
      | sed -E 's#^git@github.com:##; s#^https://github.com/##; s#\.git$##')
    if command -v gh >/dev/null 2>&1 && printf '%s' "$adlc_an_owner" | grep -qE '^[^/]+/[^/]+$'; then
      adlc_an_apath=$(adlc_id_kind_artifact_path "$adlc_an_kind") || return 1
      adlc_an_listing=$(gh api "repos/$adlc_an_owner/contents/$adlc_an_apath" --jq '.[].name' 2>/dev/null)
      if [ $? -eq 0 ] && [ -n "$adlc_an_listing" ]; then
        adlc_an_nums=$(printf '%s\n' "$adlc_an_listing" \
          | adlc_id_artifact_filter "$adlc_an_prefix" "$adlc_an_mode")
        adlc_an_ran=1
      fi
    fi
    # gh absent / gh failed / empty listing -> git-transport fallback (BR-4).
    if [ "$adlc_an_ran" -eq 0 ]; then
      adlc_an_nums=$(adlc_remote_git_artifact_nums "$adlc_an_repo" "$adlc_an_kind" "$adlc_an_prefix" "$adlc_an_mode")
      [ $? -eq 0 ] && adlc_an_ran=1
    fi
  elif [ "$adlc_an_host" = "azure-devops" ]; then
    # ADO parity (BR-5): git transport speaks to ADO too. Full scan, not degraded.
    adlc_an_nums=$(adlc_remote_git_artifact_nums "$adlc_an_repo" "$adlc_an_kind" "$adlc_an_prefix" "$adlc_an_mode")
    [ $? -eq 0 ] && adlc_an_ran=1
  else
    # Unrecognized host: try a generic git-transport scan (it may still be a git
    # remote); if even that fails, the scan did not run (caller flags degraded).
    adlc_an_nums=$(adlc_remote_git_artifact_nums "$adlc_an_repo" "$adlc_an_kind" "$adlc_an_prefix" "$adlc_an_mode")
    [ $? -eq 0 ] && adlc_an_ran=1
  fi

  # Collapse the numbers to a single space-joined line so the two-line contract holds
  # even when the list is multi-element (BUG-116 — never word-split downstream).
  printf '%s\n%s\n' "$(printf '%s\n' "$adlc_an_nums" | tr '\n' ' ' | sed -E 's/[[:space:]]+$//')" "$adlc_an_ran"
}

# --- reservation nonce (REQ-546 BR-2 distinct payload) ------------------------------
# A per-attempt nonce so two allocators computing the SAME candidate build DIFFERENT
# commit objects. Two identical objects pushed to the same new ref both "succeed" (the
# second is an up-to-date no-op — verified) and would silently defeat first-wins race
# detection. urandom hex when available, ALWAYS salted with wall-clock + pid so the
# payload is distinct even without /dev/urandom.
adlc_reservation_nonce() {
  adlc_rn_hex=""
  if [ -r /dev/urandom ] && command -v od >/dev/null 2>&1; then
    adlc_rn_hex=$(od -An -N8 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')
  fi
  printf '%s-%s-%s' "$(date +%s 2>/dev/null)" "$$" "${adlc_rn_hex:-0}"
}

# --- own-reservation ledger (BUG-145) ------------------------------------------------
# Records the reservation objects THIS machine pushed, so the recheck can recognize the
# allocator's own reservation ref as self instead of reporting it as a collision
# (LESSON-435 — a number-keyed probe cannot self-identify; the ledger supplies the
# missing identity as the exact object SHA this machine pushed, which is precise per
# allocation EVENT — the same user on a second machine correctly does NOT match).
# Two lines per won push (BUG-294):
#   <kind> <num> <sha>            the commit this machine pushed
#   <kind> <num> nonce=<nonce>    the nonce in that commit's subject
# The SHA names the object, and an object does not survive a history rewrite: the
# rewritten commit has another SHA, and the SHA line alone then called the machine's
# own id a collision (LESSON-905). The nonce is in the commit's subject, which a rewrite
# of commit metadata keeps, so the recheck falls back to it when the SHA has changed.
# The nonce is a line of its own, not a fourth field on the SHA line, because a reader
# from before BUG-294 matches the SHA line whole (`grep -qxF "<kind> <num> <sha>"`): a
# consumer's vendored id-recheck.sh would stop recognizing every new reservation if
# that line grew. `nonce=` cannot be read as a SHA, so that reader ignores the line.
# adlc_recheck_id (id-recheck.sh) is the reader; id-recheck-rewrite.test.sh runs the
# two together.
# The ledger is advisory self-identification data, NEVER an authority: a missing ledger
# or missing entry safely degrades to the collision behavior. Symlink refusal mirrors
# the counter files (LESSON-014); the append runs inside the allocation lock on the
# alloc path.
adlc_id_own_ledger() {
  adlc_io_home=$(_adlc_id_home) || return 1
  echo "$adlc_io_home/.adlc-own-reservations"
}

# adlc_record_own_reservation <kind> <num> <sha> [<nonce>]
adlc_record_own_reservation() {
  adlc_ro_ledger=$(adlc_id_own_ledger) || return 1
  if [ -L "$adlc_ro_ledger" ]; then
    echo "WARNING: $adlc_ro_ledger is a symlink — refusing to record own reservation (TOCTOU risk, LESSON-014)." >&2
    return 1
  fi
  # Best-effort append: a failed record only costs a future false-collision (safe
  # direction), never the allocation itself. One printf, so the two lines land together.
  if [ -n "${4:-}" ]; then
    printf '%s %s %s\n%s %s nonce=%s\n' "$1" "$2" "$3" "$1" "$2" "$4" >> "$adlc_ro_ledger" 2>/dev/null || :
  else
    printf '%s %s %s\n' "$1" "$2" "$3" >> "$adlc_ro_ledger" 2>/dev/null || :
  fi
}

# --- atomic reservation push (REQ-546 BR-1/BR-2/BR-5/BR-6) ---------------------------
# Reserve <num> for <kind> on <repo>'s origin by creating the ref
# refs/adlc/ids/<kind>/<num> pointing at a DISTINCT commit object. Git ref-creation over
# push is first-wins: each allocator pushes an unrelated root commit, so only one create
# of a given ref can land. Returns:
#   0 = won (ref created) ; 1 = race lost (retry next number, BR-5) ;
#   2 = degraded (offline / no auth / server policy forbids the namespace — BR-4).
# Pure git transport, no gh/az (BR-6). Push output is captured (2>&1 into a var) so it
# never leaks to the allocator's stdout (which carries the allocated number);
# adlc_reserve_classify, below, sorts the push's exit code and output into 0/1/2.
adlc_reserve_id() {
  adlc_ri_repo=$1; adlc_ri_kind=$2; adlc_ri_num=$3
  # The empty tree is a well-known object present in every repo; commit-tree stamps the
  # allocator identity (git config user.name/email) and author time natively (BR-2).
  adlc_ri_tree=$(git -C "$adlc_ri_repo" hash-object -t tree /dev/null 2>/dev/null)
  [ -n "$adlc_ri_tree" ] || adlc_ri_tree=4b825dc642cb6eb9a060e54bf8d69288fbee4904
  # The subject is the reservation's identity beyond its SHA (BUG-294): the ledger keeps
  # the nonce, and adlc_recheck_id reads this exact line back from the remote commit.
  # Change its shape in both places or in neither.
  adlc_ri_nonce=$(adlc_reservation_nonce)
  adlc_ri_msg="adlc-id-reservation kind=$adlc_ri_kind num=$adlc_ri_num nonce=$adlc_ri_nonce"
  adlc_ri_obj=$(printf '%s\n' "$adlc_ri_msg" | git -C "$adlc_ri_repo" commit-tree "$adlc_ri_tree" 2>/dev/null)
  # Could not even build the object (e.g. git identity unset) -> degraded, non-blocking.
  [ -n "$adlc_ri_obj" ] || return 2
  # Brace-form refspec is MANDATORY: bare `$obj:refs` triggers zsh's `:r` word modifier
  # and silently corrupts the refspec (LESSON-335 class — verified during REQ-546 design).
  # GIT_TERMINAL_PROMPT=0 is LOAD-BEARING: this push runs INSIDE the mkdir lock (ADR-1),
  # so a credential prompt would HANG allocation while holding the lock. Failing fast on a
  # missing credential degrades (non-blocking) per BR-4 — never block on push permission.
  adlc_ri_out=$(GIT_TERMINAL_PROMPT=0 git -C "$adlc_ri_repo" push origin "${adlc_ri_obj}:refs/adlc/ids/${adlc_ri_kind}/${adlc_ri_num}" 2>&1)
  adlc_ri_rc=$?
  adlc_reserve_classify "refs/adlc/ids/${adlc_ri_kind}/${adlc_ri_num}" "$adlc_ri_rc" "$adlc_ri_out"
  adlc_ri_class=$?
  if [ "$adlc_ri_class" -eq 0 ]; then
    # Won: record the pushed object SHA so the recheck can self-identify this
    # reservation later (BUG-145) — without the ledger entry, the recheck would
    # report the allocator's own ref as a collision (the renumber treadmill). The
    # nonce goes with it, for the day the SHA no longer names the ref's commit (BUG-294).
    adlc_record_own_reservation "$adlc_ri_kind" "$adlc_ri_num" "$adlc_ri_obj" "$adlc_ri_nonce"
  fi
  return "$adlc_ri_class"
}

# --- reservation push result: won (0), race lost (1) or degraded (2) (BUG-339) ------
# adlc_reserve_classify <ref> <push-exit-code> <push-output>. Exit code 0 is a won
# reservation (0); only the exit code says so, never the output. A failed push returns 1
# when another allocator already holds <ref> (retry the next number, BR-5), else 2
# (degrade, BR-4).
#
# A lost race has two shapes, depending on when the loser's push looks at the ref
# (BUG-339; observed against local bare remotes over file://, git:// and smart HTTP with
# git 2.43, and read in git's builtin/receive-pack.c and refs/*-backend.c for 2.48–2.55):
#   - The ref was already there when the push started: the CLIENT refuses it, as
#     `! [rejected] <obj> -> <ref> (fetch first)` (or `(non-fast-forward)`).
#   - Both pushes saw the ref absent and sent a create; the server took one and failed the
#     other's ref lock. git <= 2.50 prints
#       remote: error: cannot lock ref '<ref>': reference already exists
#        ! [remote rejected] <obj> -> <ref> (failed to update ref)
#     git 2.51–2.53 prints only `! [remote rejected] <obj> -> <ref> (reference already
#     exists)`, and git >= 2.54 prints that status line with the `remote: error:` line.
# `failed to update ref` is receive-pack's GENERIC reason: an unwritable or full ref store
# gives it too (`cannot lock ref '<ref>': Unable to create '...lock': Permission denied`).
# So it is a lost race only beside the `cannot lock ref '<ref>': reference already exists`
# line for the same ref; `reference already exists` as the status reason is git's own
# CREATE_EXISTS code and is enough alone. Every other `[remote rejected]` reason (`pre-receive
# hook declined`, `hook declined`, `deny updating a hidden ref`, a forge's protected-ref
# reasons) and every transport failure (exit 128) degrades: a decline must never spin the
# retry loop (BR-4).
#
# The reason is read only from git's own status line for <ref>, never from a `remote:`
# line: a hook's stderr reaches the client as `remote: ...` and may say anything, including
# "cannot lock ref" and "(failed to update ref)", but the status line it gets is
# `(pre-receive hook declined)`. Not yet observed: what GitHub's or Azure DevOps's
# receive-pack prints for a lost create; an unrecognized shape degrades, and
# adlc_recheck_id still catches a duplicate before push.
adlc_reserve_classify() {
  adlc_rc_ref=$1; adlc_rc_out=$3
  [ "$2" = 0 ] && return 0
  adlc_rc_reason=''; adlc_rc_exists=0
  adlc_rc_cr=$(printf '\r')
  while IFS= read -r adlc_rc_line; do
    adlc_rc_line=${adlc_rc_line%"$adlc_rc_cr"}
    case "$adlc_rc_line" in
      ("remote: "*"cannot lock ref '$adlc_rc_ref': reference already exists"*) adlc_rc_exists=1 ;;
      ("remote:"*) ;;
      (*"[remote rejected]"*" -> $adlc_rc_ref ("*")"*)
        adlc_rc_reason=${adlc_rc_line##*" -> $adlc_rc_ref ("}
        adlc_rc_reason=${adlc_rc_reason%%")"*} ;;
      (*"[rejected]"*" -> $adlc_rc_ref ("*) adlc_rc_reason=client-rejected ;;
    esac
  done <<ADLC_RC_EOF
$adlc_rc_out
ADLC_RC_EOF
  case "$adlc_rc_reason" in
    (client-rejected|"reference already exists") return 1 ;;
    ("failed to update ref") [ "$adlc_rc_exists" -eq 1 ] && return 1 ;;
  esac
  return 2
}

# --- reservation namespace scan (REQ-546 BR-3) --------------------------------------
# List the reservation refs for <kind> on <repo>'s origin and print their trailing
# numbers. Maximal-munch extraction on the final path segment is prefix-sibling safe:
# refs/adlc/ids/req/120 and .../1200 are distinct refs, so reserving 120 never matches
# 1200. rc 0 iff the ls-remote ran (empty output with rc 0 = no reservations yet, NOT a
# failure — ls-remote only errors on transport failure); rc 1 on transport failure. The
# `*` is inside double quotes so the shell never globs it; git fnmatch-matches it.
adlc_remote_reservation_nums() {
  adlc_rr_repo=$1; adlc_rr_kind=$2
  # GIT_TERMINAL_PROMPT=0: an auth-required or unreachable remote must fail FAST (degraded)
  # rather than hang on a credential prompt (BR-4 non-blocking posture).
  adlc_rr_refs=$(GIT_TERMINAL_PROMPT=0 git -C "$adlc_rr_repo" ls-remote origin "refs/adlc/ids/$adlc_rr_kind/*" 2>/dev/null) || return 1
  printf '%s\n' "$adlc_rr_refs" \
    | grep -oE "refs/adlc/ids/$adlc_rr_kind/[0-9][0-9]*" \
    | grep -oE '[0-9][0-9]*'
  return 0
}

# --- remote high-water derivation (REQ-523 BR-1/BR-2/BR-3/BR-4/BR-5) -----------------
# Reads the REMOTE, not local clones' state — stale local checkouts must not LOWER the
# result. Derive-don't-store surface (ADR-2): pushed feat/REQ-* / fix/bug-* branch names
# (req/bug) PLUS merged artifact dirs/files on the default branch, across participating
# repos = checkouts under $ADLC_REPOS_ROOT (default: parent of the current repo) that
# have a remote.
#
# The branch scan and the artifact scan are INDEPENDENT sources (BR-1): a failed
# ls-remote no longer skips the artifact scan for the same repo. Prints
# "<high_water> <degraded>" on stdout (BR-2): the degraded bit (1/0) survives command
# substitution, unlike the old parent-env ADLC_ALLOC_DEGRADED write. For kind=lesson the
# artifact scan is the ONLY source, so a repo where it could not run is ALWAYS degraded
# (BR-3).
adlc_remote_high() {
  adlc_rh_kind=$1
  adlc_rh_prefix=$(adlc_id_kind_prefix "$adlc_rh_kind") || return 2

  # Branch pattern per kind: REQ -> feat/REQ-NNN-, BUG -> fix/bug-NNN- (lesson and assume
  # have no branch of their own; a lesson rides a feat/fix branch and an assumption rides
  # a wrapup branch, so their remote footprint is the merged artifact dir + the
  # reservation namespace, scanned below).
  case "$adlc_rh_kind" in
    req)    adlc_rh_branch_re='feat/REQ-[0-9][0-9]*' ;;
    bug)    adlc_rh_branch_re='fix/bug-[0-9][0-9]*' ;;
    lesson) adlc_rh_branch_re='' ;;
    assume) adlc_rh_branch_re='' ;;
  esac

  adlc_rh_max=0
  adlc_rh_saw_remote=0
  adlc_rh_scanned=0
  adlc_rh_degraded=0
  adlc_rh_unreachable=""

  # Build the participating-repo set as POSITIONAL PARAMETERS so the loop iterates with
  # `for x in "$@"` — never `for x in $var` (zsh does not word-split unquoted expansions,
  # BUG-116). Scope is kind-dependent: `assume` is per-repo (BR-12) — only the current
  # repo's origin, never siblings. req/bug/lesson scan every checkout under
  # $ADLC_REPOS_ROOT (default: parent of the current repo), the machine-global namespace
  # scope (BR-11 — the scan root defines the namespace, LESSON-313).
  if [ "$adlc_rh_kind" = assume ]; then
    adlc_rh_top=$(adlc_main_worktree)
    adlc_rh_root="${adlc_rh_top:-.}"
    if [ -n "$adlc_rh_top" ]; then set -- "$adlc_rh_top"; else set --; fi
  else
    adlc_rh_root="${ADLC_REPOS_ROOT:-$(cd "$(adlc_main_worktree)/.." 2>/dev/null && pwd)}"
    [ -n "$adlc_rh_root" ] || adlc_rh_root="."
    # zsh aborts the whole enclosing eval on a no-match glob (NOMATCH); sh/bash leave the
    # pattern literal and the .git check skips it. Make zsh behave like nullglob, scoped
    # to this function (BUG-116 — an empty root must degrade loudly, not abort silently).
    if [ -n "${ZSH_VERSION:-}" ]; then setopt localoptions nullglob 2>/dev/null; fi
    set --
    for adlc_rh_g in "$adlc_rh_root"/*; do set -- "$@" "$adlc_rh_g"; done
  fi

  for adlc_rh_repo in "$@"; do
    [ -d "$adlc_rh_repo/.git" ] || [ -f "$adlc_rh_repo/.git" ] || continue
    adlc_rh_url=$(git -C "$adlc_rh_repo" remote get-url origin 2>/dev/null) || continue
    [ -n "$adlc_rh_url" ] || continue
    adlc_rh_saw_remote=1
    adlc_rh_scanned=$(( adlc_rh_scanned + 1 ))

    # --- SOURCE 1: pushed branch names (req/bug) via ls-remote on the REMOTE ---------
    # A failure here is recorded as degraded but does NOT skip SOURCE 2 (BR-1 — the two
    # sources are independent; git transport (SSH) and gh (HTTPS+token) fail apart).
    if [ -n "$adlc_rh_branch_re" ]; then
      adlc_rh_refs=$(git -C "$adlc_rh_repo" ls-remote --heads origin 2>/dev/null)
      if [ $? -ne 0 ]; then
        adlc_rh_unreachable="$adlc_rh_unreachable $adlc_rh_url"
        adlc_rh_degraded=1
        # fall through — do NOT continue (BR-1).
      else
        # Extract NNN from refs/heads/<branch_re>-...; grep -oE then strip the prefix.
        # Reduce via adlc_id_list_max — NOT `for x in $nums` (zsh word-split, BUG-116).
        adlc_rh_nums=$(printf '%s\n' "$adlc_rh_refs" \
          | grep -oE "$adlc_rh_branch_re" \
          | grep -oE '[0-9][0-9]*' )
        adlc_rh_cand=$(adlc_id_list_max "$adlc_rh_nums") || return 2
        [ "$adlc_rh_cand" -gt "$adlc_rh_max" ] && adlc_rh_max=$adlc_rh_cand
      fi
    fi

    # --- SOURCE 2: merged artifact dirs/files via the shared forge-aware scan --------
    # gh fast-path -> git-transport fallback (BR-4) -> ADO parity (BR-5). The helper
    # reports whether a scan actually ran; if not, this repo is degraded for the
    # requested kind. For lessons this is the ONLY source (BR-3).
    adlc_rh_art=$(adlc_remote_artifact_nums "$adlc_rh_repo" "$adlc_rh_kind" "$adlc_rh_prefix")
    # Line 1 = space-joined artifact numbers; line 2 = scan-ran bit. Re-split the
    # numbers onto newlines for adlc_id_list_max (which rejects a space-joined line).
    adlc_rh_art_nums=$(printf '%s\n' "$adlc_rh_art" | sed -n '1p' | tr ' ' '\n')
    adlc_rh_art_ran=$(printf '%s\n' "$adlc_rh_art" | sed -n '2p')
    if [ "$adlc_rh_art_ran" = "1" ]; then
      adlc_rh_cand=$(adlc_id_list_max "$adlc_rh_art_nums") || return 2
      [ "$adlc_rh_cand" -gt "$adlc_rh_max" ] && adlc_rh_max=$adlc_rh_cand
    else
      adlc_rh_host=$(adlc_forge_host_class "$adlc_rh_url")
      echo "WARNING: merged-artifact scan could not run for $adlc_rh_prefix in '$adlc_rh_repo' (forge=$adlc_rh_host, url=$adlc_rh_url) — derivation degraded (BR-5)." >&2
      adlc_rh_degraded=1
    fi

    # --- SOURCE 3: reservation namespace via ls-remote (REQ-546 BR-3) ---------------
    # A first-class INDEPENDENT source (REQ-523 BR-1 parity): a reservation pushed
    # seconds ago on another machine — with no branch and no merge — raises the
    # high-water here immediately. A transport failure of this ls-remote means the
    # same remote is unreachable (already flagged degraded by SOURCE 1/2 above), so it
    # degrades quietly rather than emitting a duplicate warning.
    adlc_rh_res=$(adlc_remote_reservation_nums "$adlc_rh_repo" "$adlc_rh_kind")
    if [ $? -eq 0 ]; then
      adlc_rh_cand=$(adlc_id_list_max "$adlc_rh_res") || return 2
      [ "$adlc_rh_cand" -gt "$adlc_rh_max" ] && adlc_rh_max=$adlc_rh_cand
    else
      adlc_rh_degraded=1
    fi
  done

  # --- scope visibility (BUG-210 second half / LESSON-620) ----------------------------
  # BUG-210's fix corrected the ONE input that was silently wrong. It did not close the
  # class: `degraded` keys on a source FAILING, so a namespace that was narrowed rather
  # than broken still reports healthy. A mis-set ADLC_REPOS_ROOT, a moved repos dir, or a
  # future caller resolving the root some third way would all produce a confident wrong
  # answer with every source "succeeding".
  #
  # The remedy is the one LESSON-620 names: make the SCOPE observable instead of judging
  # it. This emits the count and the root on every derivation — no threshold, no heuristic,
  # nothing to tune. A collapse shows up as "1 participating repo" next to an answer the
  # caller can sanity-check, which is exactly what nobody could see on 2026-08-31.
  #
  # Deliberately a note, not a degradation: one participating repo is legitimate on a
  # fresh single-repo machine, and flagging it degraded would cry wolf on every such
  # install. Zero participants is already degraded above (adlc_rh_saw_remote).
  echo "note: $adlc_rh_prefix high-water derived from $adlc_rh_scanned participating repo(s) under '$adlc_rh_root'." >&2
  if [ "$adlc_rh_kind" != assume ] && [ "$adlc_rh_scanned" -eq 1 ]; then
    echo "note: $adlc_rh_prefix is a MACHINE-GLOBAL id namespace but only one repo was scanned — expected on a single-repo machine, otherwise check ADLC_REPOS_ROOT (BUG-210)." >&2
  fi

  if [ -n "$adlc_rh_unreachable" ]; then
    echo "WARNING: remote(s) unreachable during $adlc_rh_prefix branch high-water derivation:$adlc_rh_unreachable" >&2
    echo "  -> id allocated without full remote verification — verify before PR (BR-2)." >&2
  fi
  if [ "$adlc_rh_saw_remote" -eq 0 ]; then
    echo "WARNING: no participating repo with an origin remote found under '$adlc_rh_root' — local-only allocation (BR-3)." >&2
    adlc_rh_degraded=1
  fi

  printf '%s %s\n' "$adlc_rh_max" "$adlc_rh_degraded"
}

# --- bootstrap scan (counter absent) ------------------------------------------------
# Local-filesystem high-water across $ADLC_REPOS_ROOT — same as today's inline blocks.
# Only used to SEED an absent counter; remote derivation still runs on top.
adlc_local_scan_high() {
  adlc_ls_kind=$1
  adlc_ls_prefix=$(adlc_id_kind_prefix "$adlc_ls_kind") || return 2
  adlc_ls_scan=$(adlc_id_kind_scan "$adlc_ls_kind") || return 2
  # split "<glob> <type>"
  adlc_ls_glob=${adlc_ls_scan% *}
  adlc_ls_type=${adlc_ls_scan##* }
  # assume is per-repo (BR-12): bootstrap-seed from the CURRENT repo only, never
  # siblings. The global kinds seed from the machine-global $ADLC_REPOS_ROOT scan.
  if [ "$adlc_ls_kind" = assume ]; then
    adlc_ls_root=$(adlc_main_worktree)
    [ -n "$adlc_ls_root" ] || adlc_ls_root="."
  else
    adlc_ls_root="${ADLC_REPOS_ROOT:-$(cd "$(adlc_main_worktree)/.." 2>/dev/null && pwd)}"
    [ -n "$adlc_ls_root" ] || adlc_ls_root="."
  fi
  adlc_ls_high=$(find "$adlc_ls_root" -path "$adlc_ls_glob" -type "$adlc_ls_type" 2>/dev/null \
    | grep -oE "$adlc_ls_prefix-[0-9]+" | sed "s/$adlc_ls_prefix-//" | sort -n | tail -1)
  # Normalize to decimal — `$(( 042 + 1 ))` is 35 in sh/bash because a leading 0 means
  # octal (adlc_id_dec strips leading zeros portably).
  adlc_id_dec "${adlc_ls_high:-0}"
}

# --- the allocator (BR-1) -----------------------------------------------------------
# Prints the allocated NUMBER (not the prefixed id) on stdout. The lock block is ported
# VERBATIM from /spec Step 2 (REQ-416 verify rationale comments preserved — LESSON-023),
# extended only with the remote high-water max.
adlc_alloc_id() {
  adlc_ai_kind=$1
  adlc_ai_counter=$(adlc_id_kind_counter "$adlc_ai_kind") || return 2
  adlc_ai_lock=$(adlc_id_kind_lockdir "$adlc_ai_kind") || return 2

  # Remote high-water is derived OUTSIDE the lock — it makes network calls that must
  # not hold the mkdir lock for seconds; the lock only guards the local read/write.
  # adlc_remote_high prints "<high_water> <degraded>" (REQ-523 BR-2). Split the two
  # tokens; the high-water drives allocation, the degraded bit is surfaced to the caller.
  adlc_ai_rh=$(adlc_remote_high "$adlc_ai_kind")
  adlc_ai_remote=${adlc_ai_rh%% *}
  adlc_ai_degraded=${adlc_ai_rh##* }
  # Loud-fail guard (BUG-116): the high-water token is always a number on success (0 when
  # degraded — that path stays non-blocking per BR-2/BR-3). Empty or non-numeric means an
  # internal derivation error — abort rather than silently allocating from local alone.
  case "$adlc_ai_remote" in
    ''|*[!0-9]*)
      echo "ERROR: adlc_remote_high returned non-numeric high-water '$adlc_ai_remote' for kind '$adlc_ai_kind' — aborting allocation (BUG-116)" >&2
      return 1 ;;
  esac
  # On a degraded derivation, warn on stderr (the warning detail already came from
  # adlc_remote_high; this is the allocation-level summary). We do NOT set a parent-env
  # flag here: adlc_alloc_id is itself invoked via $(...) in the sanctioned usage, so any
  # variable write would die in the subshell — the SAME class of bug REQ-523 repairs
  # (LESSON-015). The degraded bit is carried by the stdout token already consumed; a
  # skill that needs it must read it from adlc_remote_high directly, not from a flag.
  if [ "$adlc_ai_degraded" = "1" ]; then
    echo "WARNING: $adlc_ai_kind id derived from a DEGRADED remote scan — verify before PR (REQ-523 BR-2)." >&2
  fi

  # The reservation (REQ-546 BR-1) targets the origin of the repo the allocation runs in
  # (BR-11/BR-12) — the current git worktree. Resolved OUTSIDE the lock; empty means we
  # are not in a git repo, so allocation proceeds unreserved (degraded, non-blocking).
  # DELIBERATELY the CURRENT worktree, not adlc_main_worktree (BUG-210): a linked
  # worktree shares its main repo's `origin`, so the reservation lands on the same remote
  # either way, and `git -C <worktree> push` is valid. Only the NAMESPACE SCOPE had to
  # move to the main worktree; the push target did not.
  adlc_ai_reserve_repo=$(git rev-parse --show-toplevel 2>/dev/null)

  adlc_ai_num=$(
    LOCK="$adlc_ai_lock"
    COUNTER="$adlc_ai_counter"
    REMOTE_HIGH="$adlc_ai_remote"
    KIND="$adlc_ai_kind"
    RESERVE_REPO="$adlc_ai_reserve_repo"
    MAXTRIES="${ADLC_RESERVE_MAX_TRIES:-10}"
    # REQ-669 BR-6: create the home rather than assume install.sh made it. Without
    # it every lock mkdir below fails and allocation dies after the full retry budget.
    # The lock's parent IS the home (REQ-654), so nothing is resolved a second time.
    LOCKPARENT=$(dirname -- "$LOCK")
    mkdir -p "$LOCKPARENT" || { echo "ERROR: cannot create $LOCKPARENT for the $KIND counter and lock — aborting" >&2; exit 1; }
    if [ -L "$LOCK" ]; then
      echo "ERROR: $LOCK is a symlink — refusing (TOCTOU risk). Inspect manually." >&2
      exit 1
    fi
    # BUG-316: a lock that can never be created is not contention. Fail at once,
    # naming the directory, instead of spending the retry budget and blaming another
    # allocator (Codex's workspace-write sandbox keeps the home read-only).
    if [ ! -w "$LOCKPARENT" ]; then
      echo "ERROR: cannot create the $KIND id lock $LOCK: $LOCKPARENT is not writable. This is a permission failure, not lock contention — allocate where $LOCKPARENT is writable (outside a sandbox that keeps it read-only)." >&2
      exit 1
    fi
    # Only a lock that EXISTS is retried (50 × 0.1s = ~5s budget). LOCKED records that
    # THIS allocator's mkdir created it: the old guard tested that the lock existed,
    # which a lock held by another allocator also passes, so a contended lock fell
    # through to the critical section unguarded and its rmdir freed the holder's lock
    # (BUG-316; REQ-416 verify C1 is the mutual exclusion this restores). The parent
    # may look writable while mkdir is refused anyway (a sandbox denies the call
    # itself), so mkdir's own error decides once no lock is there. LC_ALL=C keeps the
    # EEXIST text matchable; the match only picks the message — LOCKED is the guard.
    # The case patterns open with "(": bash 3.2 (macOS /bin/sh) reads a bare
    # pattern's ")" inside this $( ) as the end of the substitution.
    LOCKED=0
    for _ in $(seq 50); do
      LOCKERR=$(LC_ALL=C mkdir "$LOCK" 2>&1) && { LOCKED=1; break; }
      if [ -L "$LOCK" ]; then
        echo "ERROR: $LOCK is a symlink — refusing (TOCTOU risk). Inspect manually." >&2
        exit 1
      fi
      if [ ! -d "$LOCK" ] && [ -e "$LOCK" ]; then
        echo "ERROR: $LOCK exists and is not a directory (a REQ-663 lock tombstone, or a stray file) — refusing to allocate; inspect it (adlc doctor reports tombstones)." >&2
        exit 1
      fi
      if [ ! -d "$LOCK" ]; then
        case "$LOCKERR" in
          (*"File exists"*) ;;   # the holder released between our mkdir and this look
          (*)
            echo "ERROR: cannot create the $KIND id lock $LOCK: $LOCKPARENT is not writable here (${LOCKERR##*: }). This is a permission failure, not lock contention — allocate where $LOCKPARENT is writable (outside a sandbox that keeps it read-only)." >&2
            exit 1 ;;
        esac
      fi
      sleep 0.1
    done
    [ "$LOCKED" = 1 ] || { echo "ERROR: failed to acquire $LOCK after 50 retries — another allocator holds it; aborting to avoid duplicate id. If no allocator is running the lock is stale: rmdir it and allocate again." >&2; exit 1; }

    # Counter read inside lock. If the counter is ABSENT, bootstrap-seed it from the
    # local filesystem scan (same as today). If it exists but is unreadable/empty mid
    # critical-section, fail hard rather than silently resetting the global counter
    # (REQ-416 verify M2).
    if [ -f "$COUNTER" ]; then
      NUM=$(cat "$COUNTER" 2>/dev/null) || { echo "ERROR: counter $COUNTER unreadable inside lock — aborting" >&2; rmdir "$LOCK" 2>/dev/null; exit 1; }
      [ -n "$NUM" ] || { echo "ERROR: counter $COUNTER is empty — aborting (would reset to 1)" >&2; rmdir "$LOCK" 2>/dev/null; exit 1; }
    else
      NUM=$(( $(adlc_local_scan_high "$KIND") + 1 ))
    fi

    # The collision-safe step (BR-1): the local counter is a cache. Take the max of the
    # remotely-derived high-water and the local counter value, then allocate max+1.
    # Normalize both to decimal first (octal trap on any stray leading zero).
    NUM=$(adlc_id_dec "$NUM")
    REMOTE_HIGH=$(adlc_id_dec "$REMOTE_HIGH")
    LOCAL_HIGH=$(( NUM - 1 ))
    HIGH=$LOCAL_HIGH
    [ "$REMOTE_HIGH" -gt "$HIGH" ] && HIGH=$REMOTE_HIGH
    ALLOC=$(( HIGH + 1 ))

    # --- atomic reservation retry loop (REQ-546 BR-1/BR-5) --------------------------
    # Reserve ALLOC on the remote BEFORE returning it. First-wins: a lost race (another
    # machine reserved this number first) retries with the next candidate; a degraded
    # push (offline / no auth / server policy forbids the namespace) proceeds unreserved
    # and non-blocking (BR-4). The push executes INSIDE the lock (ADR-1): it is ONE
    # round-trip and this fully serializes same-machine allocation through the
    # reservation, so only cross-machine races reach the retry. A race is NOT degradation
    # (BR-5) — exhausting the bounded retries (default 10) fails loud rather than
    # returning a possibly-colliding number.
    RESERVED=0
    TRIES=0
    if [ -n "$RESERVE_REPO" ]; then
      while [ "$TRIES" -lt "$MAXTRIES" ]; do
        adlc_reserve_id "$RESERVE_REPO" "$KIND" "$ALLOC"
        RRC=$?
        if [ "$RRC" -eq 0 ]; then RESERVED=1; break; fi
        if [ "$RRC" -eq 1 ]; then
          echo "note: $KIND id $ALLOC reserved by a concurrent allocator — retrying next number (BR-5)." >&2
          ALLOC=$(( ALLOC + 1 )); TRIES=$(( TRIES + 1 )); continue
        fi
        break   # RRC=2 -> degraded reservation, non-blocking (BR-4)
      done
      if [ "$RESERVED" -eq 0 ] && [ "$TRIES" -ge "$MAXTRIES" ]; then
        echo "ERROR: exhausted $MAXTRIES reservation retries for $KIND — too many concurrent allocators racing (BR-5)" >&2
        if [ ! -L "$LOCK" ]; then rmdir "$LOCK" 2>/dev/null; fi
        exit 1
      fi
      if [ "$RESERVED" -eq 0 ]; then
        echo "WARNING: $KIND id $ALLOC allocated WITHOUT remote reservation (push degraded: offline / no auth / namespace forbidden) — verify before PR (BR-4)." >&2
      fi
    else
      echo "WARNING: no git origin to reserve $KIND id $ALLOC against — allocated without remote reservation (BR-4)." >&2
    fi

    # Fast-forward the local counter to one past the (possibly retried) allocated id.
    echo $(( ALLOC + 1 )) > "$COUNTER"

    # rmdir is guarded by the same symlink check (residual TOCTOU window between
    # check and rmdir is accepted risk per ADR-4 — see LESSON-014).
    if [ ! -L "$LOCK" ]; then rmdir "$LOCK" 2>/dev/null; fi
    echo "$ALLOC"
  )
  # `exit 1` inside the $(...) subshell terminates only the subshell — adlc_ai_num
  # would be silently empty. The CALLER must also guard (see header usage example).
  [ -n "$adlc_ai_num" ] || { echo "ERROR: failed to allocate $adlc_ai_kind number" >&2; return 1; }
  echo "$adlc_ai_num"
}
