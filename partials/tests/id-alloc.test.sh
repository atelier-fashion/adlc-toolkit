#!/bin/sh
# partials/tests/id-alloc.test.sh — AC test matrix for id-alloc.sh + id-recheck.sh (REQ-518).
#
# Fully offline: a sandbox HOME (counter fixtures), a sandbox ADLC_REPOS_ROOT, and a local
# bare repo standing in for the "remote". No network, no real ~/.claude mutation.
#
# Run under BOTH shells to satisfy BR-6 / the Linux-parity AC:
#   bash partials/tests/id-alloc.test.sh
#   zsh  partials/tests/id-alloc.test.sh
# or run the wrapper which invokes both:  sh partials/tests/run.sh
#
# Exits 0 iff every case passes; prints one line per case.

# Resolve the partials dir (this script lives in partials/tests/).
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PARTIALS=$(CDPATH= cd -- "$HERE/.." && pwd)

FAILS=0
pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
check() { # check <desc> <expected> <actual>
  if [ "$2" = "$3" ]; then pass "$1 (= $3)"; else fail "$1 (expected '$2', got '$3')"; fi
}

new_sandbox() {
  SBX=$(mktemp -d -t idalloc.XXXXXX)
  HOME="$SBX/home"; export HOME; mkdir -p "$HOME/.claude"
  # The sandbox home also carries the CANONICAL id-alloc.sh, as every real install
  # does (~/.claude/skills is the toolkit symlink). id-recheck.sh finds its sibling
  # via BASH_SOURCE / zsh %x first, but dash exposes neither, so under dash the
  # recheck legitimately falls to the ~/.claude/skills/partials/ convention path
  # (REQ-610 — the dash pass in run.sh is what surfaced this).
  mkdir -p "$HOME/.claude/skills/partials"
  ln -s "$PARTIALS/id-alloc.sh" "$HOME/.claude/skills/partials/id-alloc.sh"
  # REQ-654: id-alloc.sh sources the home resolver the same way, sibling first.
  ln -s "$PARTIALS/adlc-home.sh" "$HOME/.claude/skills/partials/adlc-home.sh"
  ADLC_REPOS_ROOT="$SBX/repos"; export ADLC_REPOS_ROOT; mkdir -p "$ADLC_REPOS_ROOT"
  # REQ-546: the allocator now PUSHES a reservation ref to the current repo's origin.
  # GIT_TERMINAL_PROMPT=0 guarantees a push/ls-remote against an unreachable or
  # auth-required remote fails FAST instead of hanging on a credential prompt.
  GIT_TERMINAL_PROMPT=0; export GIT_TERMINAL_PROMPT
  # An isolated cwd repo with a LOCAL bare origin, deliberately OUTSIDE $ADLC_REPOS_ROOT
  # so it is not itself a participating repo. Cases that don't cd into a scenario repo run
  # HERE, so their reservation pushes land on a throwaway local bare — NEVER the
  # developer's real origin (which cwd would otherwise resolve to under run.sh).
  # BUG-338: every bare remote in this harness is made with `-b main` (git 2.28), so its
  # HEAD names the branch the cases push, as a forge remote's HEAD names its default
  # branch. Without it HEAD follows init.defaultBranch (master when unset), dangles, and
  # the git-transport scan's `ls-remote origin HEAD` finds no tip on such machines.
  CWDBARE="$SBX/cwd.git"; git init -q --bare -b main "$CWDBARE"
  CWDREPO="$SBX/cwd"; git clone -q "$CWDBARE" "$CWDREPO" 2>/dev/null
  ( cd "$CWDREPO" && git config user.email t@t && git config user.name t \
      && git commit -q --allow-empty -m init && git push -q origin HEAD:main 2>/dev/null )
}
make_remote_with_branch() { # make_remote_with_branch <branch> [<branch>...]
  BARE="$SBX/remote.git"; git init -q --bare -b main "$BARE"
  CLONE="$ADLC_REPOS_ROOT/proj"; git clone -q "$BARE" "$CLONE" 2>/dev/null
  ( cd "$CLONE" && git config user.email t@t && git config user.name t \
      && git commit -q --allow-empty -m init && git push -q origin HEAD:main 2>/dev/null \
      && for MRB_B in "$@"; do \
           git checkout -q -b "$MRB_B" && git push -q origin "$MRB_B" 2>/dev/null && git checkout -q main; \
         done )
}
cleanup() { rm -rf "$SBX"; }

# --- case: local-ahead — counter=500, no remote => allocate 500, counter -> 501 -----
# Runs in $CWDREPO (local bare origin) so the reservation push stays offline-local.
new_sandbox
echo 500 > "$HOME/.claude/.global-next-req"
N=$( cd "$CWDREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "local-ahead allocates local value" "500" "$N"
check "local-ahead fast-forwards counter" "501" "$(cat "$HOME/.claude/.global-next-req")"
cleanup

# --- case: BUG-338 — the harness's remotes do not depend on init.defaultBranch --------
# Built with git's default branch pinned to master: the remote's HEAD still names main,
# so `ls-remote origin HEAD` (the git-transport scan's tip) finds the seed commit.
new_sandbox
( GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=master
  export GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0
  make_remote_with_branch )
# The subshell's BARE and CLONE are gone; the helper's paths are fixed.
check "BUG-338: bare remote HEAD names main under init.defaultBranch=master" \
  "refs/heads/main" "$(git -C "$SBX/remote.git" symbolic-ref HEAD 2>/dev/null)"
check "BUG-338: ls-remote origin HEAD finds the remote tip" \
  "$(git -C "$SBX/remote.git" rev-parse --verify -q refs/heads/main || echo no-main-branch)" \
  "$(git -C "$ADLC_REPOS_ROOT/proj" ls-remote origin HEAD 2>/dev/null | awk '{print $1; exit}')"
cleanup

# --- case: empty-counter refusal — counter file empty => no allocation --------------
new_sandbox
: > "$HOME/.claude/.global-next-req"
N=$( cd "$CWDREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "empty-counter refusal yields no id" "" "$N"
cleanup

# --- case: symlink-swap refusal — lock dir is a symlink => no allocation -------------
new_sandbox
echo 100 > "$HOME/.claude/.global-next-req"
ln -s /tmp "$HOME/.claude/.global-next-req.lock.d"
N=$( cd "$CWDREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "symlink-swap refusal yields no id" "" "$N"
cleanup

# --- case: bootstrap — no counter, local spec REQ-042 => allocate 43 ----------------
new_sandbox
mkdir -p "$ADLC_REPOS_ROOT/myrepo/.adlc/specs/REQ-042-foo"
( cd "$ADLC_REPOS_ROOT/myrepo" && git init -q )
N=$( cd "$ADLC_REPOS_ROOT/myrepo"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "bootstrap from local scan (octal-safe)" "43" "$N"
cleanup

# --- case_no_dot_claude_dir (REQ-669 BR-6): no ~/.claude at all => allocation succeeds --
# The plugin route never runs install.sh, so ~/.claude may not exist. The allocator
# creates it before taking the lock; the counter bootstraps from the local scan as above.
new_sandbox
case "$SBX" in
  */idalloc.*) rm -rf "$SBX/home/.claude" ;;
  *) fail "case_no_dot_claude_dir: sandbox path '$SBX' is not one new_sandbox made — not deleting" ;;
esac
mkdir -p "$ADLC_REPOS_ROOT/myrepo/.adlc/specs/REQ-042-foo"
( cd "$ADLC_REPOS_ROOT/myrepo" && git init -q )
check "case_no_dot_claude_dir: fixture has no ~/.claude" "absent" "$([ -e "$HOME/.claude" ] && echo present || echo absent)"
# No ~/.claude also means no ~/.claude/skills, so this is the plugin route: the
# fence's root line has set ADLC_TOOLKIT_ROOT, which is where dash (no sibling
# lookup) finds adlc-home.sh (REQ-654).
N=$( cd "$ADLC_REPOS_ROOT/myrepo"; ADLC_TOOLKIT_ROOT=$(dirname "$PARTIALS"); export ADLC_TOOLKIT_ROOT; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "case_no_dot_claude_dir: allocates with no ~/.claude" "43" "$N"
check "case_no_dot_claude_dir: counter created" "44" "$(cat "$HOME/.claude/.global-next-req" 2>/dev/null)"
check "case_no_dot_claude_dir: lock released" "absent" "$([ -e "$HOME/.claude/.global-next-req.lock.d" ] && echo present || echo absent)"
cleanup

# --- case: remote-ahead — local counter=100, remote feat/REQ-600 => allocate 601 ----
new_sandbox
make_remote_with_branch feat/REQ-600-x
echo 100 > "$HOME/.claude/.global-next-req"
N=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "remote-ahead allocates above remote branch" "601" "$N"
cleanup

# --- case: lock contention — two concurrent allocators get distinct ids -------------
# Same $CWDREPO (shared local bare origin): the machine-local mkdir lock serializes the
# two, and each reserves its distinct number on the shared bare.
new_sandbox
echo 200 > "$HOME/.claude/.global-next-req"
( cd "$CWDREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null ) > "$SBX/a" &
( cd "$CWDREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null ) > "$SBX/b" &
wait
A=$(cat "$SBX/a"); B=$(cat "$SBX/b")
if [ -n "$A" ] && [ -n "$B" ] && [ "$A" != "$B" ]; then
  pass "lock contention yields distinct ids ($A, $B)"
else
  fail "lock contention distinct ids (got '$A' and '$B')"
fi
cleanup

# --- BUG-316: a lock mkdir that fails for any reason but a held lock is not contention --
# The old loop threw mkdir's error away, retried EACCES/EPERM for the full ~5s budget and
# then blamed contention; and its guard tested that the lock EXISTED, so a lock held by
# another allocator for the whole budget let this one in unlocked. Each case runs the
# allocator in $CWDREPO with stderr captured, and times it with whole seconds: "fast" is
# well under the 5s retry budget.
BUG316_REAL_MKDIR=$(command -v mkdir)
bug316_shim() { # bug316_shim <mode>: a mkdir on PATH that fails the lock mkdir
  mkdir -p "$SBX/shim"
  {
    echo '#!/bin/sh'
    echo 'for a in "$@"; do case "$a" in -p) exec "'"$BUG316_REAL_MKDIR"'" "$@" ;; esac; done'
    echo 'for a in "$@"; do case "$a" in *.lock.d)'
    case "$1" in
      # Codex's sandbox: the directory is writable by its mode, the kernel refuses anyway.
      eperm) echo '  echo "mkdir: $a: Operation not permitted" >&2; exit 1 ;;' ;;
      # The holder released between this mkdir failing and the allocator's look: the
      # first lock mkdir says EEXIST with no lock left behind, the next one succeeds.
      race) echo '  if [ ! -e "$BUG316_STATE" ]; then : > "$BUG316_STATE"; echo "mkdir: $a: File exists" >&2; exit 1; fi ;;' ;;
    esac
    echo 'esac; done'
    echo 'exec "'"$BUG316_REAL_MKDIR"'" "$@"'
  } > "$SBX/shim/mkdir"
  chmod +x "$SBX/shim/mkdir"
}
bug316_run() { # bug316_run [<PATH prefix>] — sets N, RC, ELAPSED; stderr in $SBX/err
  BUG316_T0=$(date +%s); RC=0
  N=$( cd "$CWDREPO"; [ -z "${1-}" ] || PATH="$1:$PATH"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" ) || RC=$?
  ELAPSED=$(( $(date +%s) - BUG316_T0 ))
}
bug316_err_has() { # bug316_err_has <desc> <fixed string>
  if grep -qF -- "$2" "$SBX/err"; then pass "$1"; else fail "$1 (stderr: $(cat "$SBX/err"))"; fi
}
bug316_err_lacks() {
  if grep -qF -- "$2" "$SBX/err"; then fail "$1 (stderr: $(cat "$SBX/err"))"; else pass "$1"; fi
}

# case_bug316_unwritable_home: the home's mode forbids creating the lock.
new_sandbox
echo 300 > "$HOME/.claude/.global-next-req"
if [ "$(id -u)" = 0 ]; then
  echo "SKIP: case_bug316_unwritable_home — root ignores directory modes"
else
  chmod 555 "$HOME/.claude"
  bug316_run
  chmod 755 "$HOME/.claude"
  check "case_bug316_unwritable_home: no id" "" "$N"
  if [ "$RC" -ne 0 ]; then pass "case_bug316_unwritable_home: non-zero (rc $RC)"; else fail "case_bug316_unwritable_home: returned 0"; fi
  if [ "$ELAPSED" -le 2 ]; then pass "case_bug316_unwritable_home: fails fast (${ELAPSED}s)"; else fail "case_bug316_unwritable_home: took ${ELAPSED}s — the retry budget was spent"; fi
  bug316_err_has "case_bug316_unwritable_home: names the unwritable path" "$HOME/.claude is not writable"
  bug316_err_has "case_bug316_unwritable_home: says it is not contention" "not lock contention"
  bug316_err_lacks "case_bug316_unwritable_home: no contention message" "after 50 retries"
  check "case_bug316_unwritable_home: counter untouched" "300" "$(cat "$HOME/.claude/.global-next-req")"
fi
cleanup

# case_bug316_sandbox_eperm: the mode says writable, mkdir still fails (Codex's sandbox).
new_sandbox
echo 300 > "$HOME/.claude/.global-next-req"
bug316_shim eperm
bug316_run "$SBX/shim"
check "case_bug316_sandbox_eperm: no id" "" "$N"
if [ "$ELAPSED" -le 2 ]; then pass "case_bug316_sandbox_eperm: fails fast (${ELAPSED}s)"; else fail "case_bug316_sandbox_eperm: took ${ELAPSED}s — the retry budget was spent"; fi
bug316_err_has "case_bug316_sandbox_eperm: names the unwritable path" "$HOME/.claude is not writable"
bug316_err_has "case_bug316_sandbox_eperm: carries mkdir's reason" "Operation not permitted"
bug316_err_lacks "case_bug316_sandbox_eperm: no contention message" "after 50 retries"
check "case_bug316_sandbox_eperm: counter untouched" "300" "$(cat "$HOME/.claude/.global-next-req")"
cleanup

# case_bug316_release_race: EEXIST with no lock left is a release, not a permission failure.
new_sandbox
echo 300 > "$HOME/.claude/.global-next-req"
bug316_shim race
BUG316_STATE="$SBX/shim/state"; export BUG316_STATE
bug316_run "$SBX/shim"
unset BUG316_STATE
check "case_bug316_release_race: allocates after the release" "300" "$N"
check "case_bug316_release_race: the race was exercised" "present" "$([ -e "$SBX/shim/state" ] && echo present || echo absent)"
check "case_bug316_release_race: lock released" "absent" "$([ -e "$HOME/.claude/.global-next-req.lock.d" ] && echo present || echo absent)"
cleanup

# case_bug316_held_lock: another allocator holds the lock for the whole budget.
new_sandbox
echo 300 > "$HOME/.claude/.global-next-req"
mkdir "$HOME/.claude/.global-next-req.lock.d"
bug316_run
check "case_bug316_held_lock: no id while the lock is held" "" "$N"
if [ "$RC" -ne 0 ]; then pass "case_bug316_held_lock: non-zero (rc $RC)"; else fail "case_bug316_held_lock: returned 0"; fi
check "case_bug316_held_lock: the holder's lock is left alone" "present" "$([ -d "$HOME/.claude/.global-next-req.lock.d" ] && echo present || echo absent)"
check "case_bug316_held_lock: counter untouched" "300" "$(cat "$HOME/.claude/.global-next-req")"
bug316_err_has "case_bug316_held_lock: says another allocator holds it" "another allocator holds it"
bug316_err_lacks "case_bug316_held_lock: not a permission message" "not writable"
cleanup

# case_bug316_lock_not_a_dir: a file at the lock path (REQ-663's tombstone) is not a lock.
new_sandbox
echo 300 > "$HOME/.claude/.global-next-req"
echo tombstone > "$HOME/.claude/.global-next-req.lock.d"
bug316_run
check "case_bug316_lock_not_a_dir: no id" "" "$N"
if [ "$ELAPSED" -le 2 ]; then pass "case_bug316_lock_not_a_dir: fails fast (${ELAPSED}s)"; else fail "case_bug316_lock_not_a_dir: took ${ELAPSED}s"; fi
bug316_err_has "case_bug316_lock_not_a_dir: says it is not a directory" "is not a directory"
check "case_bug316_lock_not_a_dir: the file is left alone" "tombstone" "$(cat "$HOME/.claude/.global-next-req.lock.d")"
cleanup

# --- case: remote-unreachable — degraded warning + local-only success ---------------
new_sandbox
# A repo whose origin points at a non-existent path => ls-remote fails (unreachable).
BADREPO="$ADLC_REPOS_ROOT/bad"; mkdir -p "$BADREPO"; ( cd "$BADREPO" && git init -q && git remote add origin "$SBX/nonexistent.git" )
echo 300 > "$HOME/.claude/.global-next-req"
# Call the allocator ONCE — capture stdout (the id) and stderr (the warning) separately
# via a temp file, so the counter is fast-forwarded exactly once.
N=$( cd "$BADREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
# Allocation still succeeds from local state (300) despite the unreachable remote.
check "remote-unreachable still allocates locally" "300" "$N"
case "$ERR" in
  *unreachable*|*"local-only"*) pass "remote-unreachable emits a degraded warning" ;;
  *) fail "remote-unreachable degraded warning (got: $ERR)" ;;
esac
cleanup

# --- case: remote-multi-branch — MULTI-line candidate list under the executor shell -
# Regression for BUG-116: with >=2 matching remote branches the candidate list is
# multi-line; zsh does not word-split `for x in $var`, so the whole list reached the
# `[ -gt ]` integer test as one word, adlc_remote_high returned 0, and allocation
# silently degraded to the local counter. The original fixtures only ever pushed ONE
# matching branch, which is why the matrix passed on the broken code.
new_sandbox
make_remote_with_branch feat/REQ-600-x feat/REQ-650-y feat/REQ-610-z
echo 100 > "$HOME/.claude/.global-next-req"
N=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
check "remote-multi-branch allocates above max remote branch" "651" "$N"
case "$ERR" in
  *"integer expression expected"*) fail "remote-multi-branch must not spam integer-test errors (got: $ERR)" ;;
  *) pass "remote-multi-branch emits no integer-test errors" ;;
esac
cleanup

# --- case: leading-zero branch numbers — decimal, not octal, in a multi-line list ----
new_sandbox
make_remote_with_branch feat/REQ-042-x feat/REQ-007-y
echo 10 > "$HOME/.claude/.global-next-req"
N=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "leading-zero branches normalize to decimal (042 -> 42 -> alloc 43)" "43" "$N"
cleanup

# --- case: lesson artifact listing via stubbed gh — multi-entry remote listing -------
# The incident path for BUG-116: lessons have no branch namespace, so the remote
# footprint is the merged artifact listing (gh api). Stub `gh` to return a real-shaped
# multi-entry listing (incl. a leading-zero name) without network.
new_sandbox
mkdir -p "$SBX/bin"
cat > "$SBX/bin/gh" <<'EOF'
#!/bin/sh
case "$1" in
  api)
    printf '%s\n' \
      "LESSON-007-old-thing.md" \
      "LESSON-329-printf-newlines.md" \
      "LESSON-356-latest-thing.md"
    ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$SBX/bin/gh"
REPO="$ADLC_REPOS_ROOT/proj"; mkdir -p "$REPO"
( cd "$REPO" && git init -q && git remote add origin "https://github.com/acme/proj.git" )
echo 5 > "$HOME/.claude/.global-next-lesson"
N=$( cd "$REPO"; PATH="$SBX/bin:$PATH"; export PATH; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id lesson 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
check "lesson allocates above multi-entry remote artifact listing" "357" "$N"
case "$ERR" in
  *"integer expression expected"*) fail "lesson listing must not spam integer-test errors (got: $ERR)" ;;
  *) pass "lesson listing emits no integer-test errors" ;;
esac
cleanup

# --- case: adlc_id_list_max unit — multi-line, leading zeros, garbage fails loud -----
new_sandbox
M=$( . "$PARTIALS/id-alloc.sh"; adlc_id_list_max "$(printf '600\n042\n650\n7')" 2>/dev/null )
check "list_max picks numeric max of multi-line list" "650" "$M"
M=$( . "$PARTIALS/id-alloc.sh"; adlc_id_list_max "" 2>/dev/null )
check "list_max of empty list is 0" "0" "$M"
RC=0; M=$( . "$PARTIALS/id-alloc.sh"; adlc_id_list_max "$(printf '600\nDROP TABLE\n650')" 2>"$SBX/err" ) || RC=$?
check "list_max rejects non-numeric input (rc 2)" "2" "$RC"
check "list_max prints nothing on garbage" "" "$M"
case "$(cat "$SBX/err")" in
  *ERROR*non-numeric*) pass "list_max fails loud on garbage" ;;
  *) fail "list_max loud-failure message (got: $(cat "$SBX/err"))" ;;
esac
cleanup

# --- case: recheck collision — remote has feat/REQ-600, recheck REQ-600 => rc 1 -----
new_sandbox
make_remote_with_branch feat/REQ-600-x
RC=0; MSG=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-600 2>&1 ) || RC=$?
check "recheck collision returns 1" "1" "$RC"
case "$MSG" in
  *"adlc renumber REQ-600 REQ-601"*) pass "recheck collision prints renumber command" ;;
  *) fail "recheck collision renumber command (got: $MSG)" ;;
esac
cleanup

# --- case: recheck no-collision — recheck REQ-700 => rc 0 ---------------------------
new_sandbox
make_remote_with_branch feat/REQ-600-x
RC=0; ( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-700 2>/dev/null ) || RC=$?
check "recheck no-collision returns 0" "0" "$RC"
cleanup

# --- case: recheck prefix-sibling safety — remote feat/REQ-1200, recheck REQ-120 => rc 0
# The exact-equality (grep -qx on the decimal-normalized full digit run) probe must NOT
# treat REQ-120 as present merely because the sibling-prefix REQ-1200 is on the remote
# (REQ-545 AC-7 / REQ-524 boundary safety). A substring/prefix match would false-halt here.
new_sandbox
make_remote_with_branch feat/REQ-1200-unrelated
RC=0; ( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-120 2>/dev/null ) || RC=$?
check "recheck prefix-sibling REQ-120 not hit by feat/REQ-1200 returns 0" "0" "$RC"
cleanup

# --- case: recheck multi-branch — renumber suggestion uses the REAL high-water -------
# adlc_recheck_id inherits adlc_remote_high; under broken zsh iteration (BUG-116) the
# high-water was 0 and a collision suggested "renumber ... REQ-001". With >=2 branches
# the suggestion must be high+1 = 651.
new_sandbox
make_remote_with_branch feat/REQ-600-x feat/REQ-650-y
RC=0; MSG=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-600 2>&1 ) || RC=$?
check "recheck multi-branch collision returns 1" "1" "$RC"
case "$MSG" in
  *"adlc renumber REQ-600 REQ-651"*) pass "recheck multi-branch suggests real high-water + 1" ;;
  *) fail "recheck multi-branch renumber suggestion (got: $MSG)" ;;
esac
cleanup

# ====================================================================================
# REQ-523 cases
# ====================================================================================

# Helper: build a bare remote whose `main` contains real merged artifact dirs/files, so
# the git-transport scan (ls-remote tip + shallow fetch + ls-tree) can derive them with
# NO gh. <kind-path> e.g. .adlc/specs; names are passed as the remaining args.
make_remote_with_artifacts() { # make_remote_with_artifacts <artifact-path> <name> [<name>...]
  MRA_PATH=$1; shift
  BARE="$SBX/remote.git"; git init -q --bare -b main "$BARE"
  SEED="$SBX/seed"; git clone -q "$BARE" "$SEED" 2>/dev/null
  ( cd "$SEED" && git config user.email t@t && git config user.name t
    for MRA_N in "$@"; do mkdir -p "$MRA_PATH/$MRA_N"; echo x > "$MRA_PATH/$MRA_N/f.md"; done
    git add -A && git commit -q -m seed && git push -q origin HEAD:main 2>/dev/null )
  CLONE="$ADLC_REPOS_ROOT/proj"; git clone -q "$BARE" "$CLONE" 2>/dev/null
}

# --- BR-1: ls-remote fails but gh shows merged REQ-800 => alloc>=801 AND degraded ----
# Independent sources: the branch scan (ls-remote) failing must NOT skip the artifact
# scan (gh) for the same repo. A bad-origin repo makes ls-remote fail; a gh stub returns
# a merged REQ-800 listing. Expect 801 AND a degraded warning on stderr.
new_sandbox
mkdir -p "$SBX/bin"
cat > "$SBX/bin/gh" <<'EOF'
#!/bin/sh
case "$1" in
  api) printf '%s\n' "REQ-790-a" "REQ-800-b" ;;   # multi-element listing
  *) exit 1 ;;
esac
EOF
chmod +x "$SBX/bin/gh"
BADREPO="$ADLC_REPOS_ROOT/proj"; mkdir -p "$BADREPO"
( cd "$BADREPO" && git init -q && git remote add origin "https://github.com/acme/proj.git" \
    && git remote set-url origin "$SBX/nonexistent.git" )
# NOTE: origin URL must look like GitHub for the host classifier to take the gh path,
# but point ls-remote at a nonexistent path so the BRANCH scan fails. We achieve this by
# leaving the github.com URL and relying on ls-remote failing for an unreachable repo.
( cd "$BADREPO" && git remote set-url origin "https://github.com/acme/does-not-exist-zzz.git" )
echo 100 > "$HOME/.claude/.global-next-req"
N=$( cd "$BADREPO"; PATH="$SBX/bin:$PATH"; export PATH; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
check "BR-1 independent sources: gh artifact scan runs despite ls-remote failure" "801" "$N"
case "$ERR" in
  *DEGRADED*|*degraded*|*unreachable*) pass "BR-1 emits a degraded warning (branch source failed)" ;;
  *) fail "BR-1 degraded warning (got: $ERR)" ;;
esac
cleanup

# --- BR-2: degraded bit survives command substitution -------------------------------
# A caller using $(adlc_remote_high ...) must observe the degraded token. No remote at
# all => degraded=1; the SECOND stdout token is the signal.
new_sandbox
# Empty repos root (no participating repo) => saw_remote=0 => degraded.
RH=$( . "$PARTIALS/id-alloc.sh"; adlc_remote_high req 2>/dev/null )
DEG=${RH##* }
HIGH=${RH%% *}
check "BR-2 cmd-sub: high-water token is 0 with no remote" "0" "$HIGH"
check "BR-2 cmd-sub: degraded token observable through \$()" "1" "$DEG"
cleanup

# --- BR-3: kind=lesson, gh absent and no git fallback => degraded, never silent 0 ----
# A GitHub-shaped origin pointing at a nonexistent repo, with gh forced absent, leaves
# NO usable artifact scan for a lesson (its only source) => degraded with a warning.
new_sandbox
LREPO="$ADLC_REPOS_ROOT/proj"; mkdir -p "$LREPO"
( cd "$LREPO" && git init -q && git remote add origin "https://github.com/acme/no-such-repo-xyz.git" )
echo 5 > "$HOME/.claude/.global-next-lesson"
# Force gh to FAIL (stands in for absent) via a failing stub at the front of PATH; keep
# the full PATH so git/sed/grep/tr remain available. The git-transport fallback also
# fails (the repo does not exist), leaving NO usable scan for the lesson => degraded.
mkdir -p "$SBX/bin"; printf '#!/bin/sh\nexit 1\n' > "$SBX/bin/gh"; chmod +x "$SBX/bin/gh"
RH=$( cd "$LREPO"; PATH="$SBX/bin:$PATH"; export PATH; . "$PARTIALS/id-alloc.sh"; adlc_remote_high lesson 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
DEG=${RH##* }
check "BR-3 lesson no-gh no-fallback is degraded (token=1)" "1" "$DEG"
case "$ERR" in
  *"could not run"*|*degraded*|*DEGRADED*) pass "BR-3 lesson emits a degraded warning (never silent 0)" ;;
  *) fail "BR-3 lesson degraded warning (got: $ERR)" ;;
esac
cleanup

# --- BR-4: gh absent, GitHub remote reachable over git transport => artifacts derived -
# A real bare remote with merged spec dirs on main; gh forced to FAIL (stands in for
# "gh absent" — same code path: gh fast-path yields nothing, git-transport fallback
# runs). The fallback (ls-remote tip + shallow fetch + ls-tree) must still derive
# REQ-700/REQ-720. Keep the FULL PATH so the lock's mkdir/seq/sleep work; only `gh` is
# shadowed by a failing stub at the FRONT of PATH.
new_sandbox
make_remote_with_artifacts ".adlc/specs" REQ-700-a REQ-720-b
( cd "$ADLC_REPOS_ROOT/proj" && git remote set-url origin "$SBX/remote.git" )
mkdir -p "$SBX/bin"; printf '#!/bin/sh\nexit 1\n' > "$SBX/bin/gh"; chmod +x "$SBX/bin/gh"
echo 100 > "$HOME/.claude/.global-next-req"
N=$( cd "$ADLC_REPOS_ROOT/proj"; PATH="$SBX/bin:$PATH"; export PATH; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "BR-4 git-transport scan derives merged artifacts with no usable gh" "721" "$N"
cleanup

# --- BR-5: Azure DevOps origin => artifacts derived via the same git-transport scan ---
# An ADO-shaped origin URL classifies as azure-devops; the forge-agnostic git-transport
# scan delivers full parity (the bare remote IS reachable). gh absent throughout.
new_sandbox
make_remote_with_artifacts ".adlc/specs" REQ-900-a REQ-910-b
# Point origin at the bare remote for transport, but set a SECOND remote URL string that
# the classifier sees as ADO. Simplest: verify the classifier + git scan path directly.
DEG_RAN=$( cd "$ADLC_REPOS_ROOT/proj"; . "$PARTIALS/id-alloc.sh"
  # Force the ADO classification by feeding an ADO URL to the host classifier and run
  # the git-transport scan against the (real) origin bare remote.
  cls=$(adlc_forge_host_class "git@ssh.dev.azure.com:v3/org/proj/repo")
  out=$(adlc_remote_artifact_nums "$ADLC_REPOS_ROOT/proj" req REQ)
  ran=$(printf '%s\n' "$out" | sed -n '2p')
  nums=$(printf '%s\n' "$out" | sed -n '1p')
  printf '%s|%s|%s' "$cls" "$ran" "$nums" )
CLS=$(printf '%s' "$DEG_RAN" | cut -d'|' -f1)
RAN=$(printf '%s' "$DEG_RAN" | cut -d'|' -f2)
NUMS=$(printf '%s' "$DEG_RAN" | cut -d'|' -f3)
check "BR-5 ADO URL classifies as azure-devops" "azure-devops" "$CLS"
check "BR-5 ADO git-transport scan runs (parity, not degraded)" "1" "$RAN"
case "$NUMS" in *900*) case "$NUMS" in *910*) pass "BR-5 ADO scan derives both merged ids (900, 910)";; *) fail "BR-5 ADO scan missing 910 (got: $NUMS)";; esac;; *) fail "BR-5 ADO scan missing 900 (got: $NUMS)";; esac
cleanup

# --- BR-5: a genuinely unsupported forge with no usable scan => degraded with warning -
new_sandbox
UREPO="$ADLC_REPOS_ROOT/proj"; mkdir -p "$UREPO"
( cd "$UREPO" && git init -q && git remote add origin "https://gitlab.com/o/r.git" )
echo 5 > "$HOME/.claude/.global-next-lesson"
# gitlab.com classifies as `other`; the generic git-transport scan fails (no such
# remote), so no usable scan for the lesson => degraded with a forge-naming warning.
RH=$( cd "$UREPO"; . "$PARTIALS/id-alloc.sh"; adlc_remote_high lesson 2>"$SBX/err" )
DEG=${RH##* }
ERR=$(cat "$SBX/err")
check "BR-5 unsupported forge with no scan is degraded" "1" "$DEG"
case "$ERR" in *"could not run"*|*degraded*|*DEGRADED*) pass "BR-5 unsupported forge warns (never silent skip)";; *) fail "BR-5 unsupported-forge warning (got: $ERR)";; esac
cleanup

# --- BR-2: recheck under a degraded derivation takes the degraded branch -------------
# No participating remote => degraded; recheck must return 0 and emit NO renumber
# suggestion derived from a zero high-water.
new_sandbox
# Empty repos root => degraded derivation.
RC=0; MSG=$( . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-600 2>&1 ) || RC=$?
check "BR-2 recheck-degraded returns 0 (cannot find collision)" "0" "$RC"
case "$MSG" in
  *"renumber"*"REQ-001"*) fail "BR-2 recheck-degraded must NOT suggest renumber from zero high-water (got: $MSG)" ;;
  *DEGRADED*|*degraded*) pass "BR-2 recheck-degraded takes the degraded branch (warns, no zero-renumber)" ;;
  *) pass "BR-2 recheck-degraded returns 0 with no zero-derived renumber" ;;
esac
cleanup

# ====================================================================================
# REQ-546 reservation cases (all fully offline: local bare remotes only)
# ====================================================================================

# Helper: a shared bare remote + two clones with INDEPENDENT ~/.claude homes and repo
# roots, modelling two MACHINES that share one origin. The mkdir locks live under each
# home's .claude, so the two race for real (a shared home would serialize them). Sets:
# SHARED_BARE, RA/RB (repo A/B), HA/HB (home A/B), ROOTA/ROOTB (repos roots).
two_machines() {
  SHARED_BARE="$SBX/shared.git"; git init -q --bare -b main "$SHARED_BARE"
  HA="$SBX/homeA"; HB="$SBX/homeB"; mkdir -p "$HA/.claude" "$HB/.claude"
  # Same canonical-sibling link as new_sandbox, per machine home (dash has no BASH_SOURCE — REQ-610).
  mkdir -p "$HA/.claude/skills/partials" "$HB/.claude/skills/partials"
  ln -s "$PARTIALS/id-alloc.sh" "$HA/.claude/skills/partials/id-alloc.sh"
  ln -s "$PARTIALS/id-alloc.sh" "$HB/.claude/skills/partials/id-alloc.sh"
  ln -s "$PARTIALS/adlc-home.sh" "$HA/.claude/skills/partials/adlc-home.sh"
  ln -s "$PARTIALS/adlc-home.sh" "$HB/.claude/skills/partials/adlc-home.sh"
  ROOTA="$SBX/reposA"; ROOTB="$SBX/reposB"; mkdir -p "$ROOTA" "$ROOTB"
  RA="$ROOTA/proj"; RB="$ROOTB/proj"
  git clone -q "$SHARED_BARE" "$RA" 2>/dev/null
  ( cd "$RA" && git config user.email a@a && git config user.name a \
      && git commit -q --allow-empty -m init && git push -q origin HEAD:main 2>/dev/null )
  git clone -q "$SHARED_BARE" "$RB" 2>/dev/null
  ( cd "$RB" && git config user.email b@b && git config user.name b )
}

# --- two-clone race: exactly one wins N, the other transparently gets N+1 (BR-1/2/5) -
new_sandbox
two_machines
echo 100 > "$HA/.claude/.global-next-req"
echo 100 > "$HB/.claude/.global-next-req"
( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null ) > "$SBX/ra" &
( HOME="$HB"; export HOME; ADLC_REPOS_ROOT="$ROOTB"; export ADLC_REPOS_ROOT
  cd "$RB"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null ) > "$SBX/rb" &
wait
RAV=$(cat "$SBX/ra"); RBV=$(cat "$SBX/rb")
if { [ "$RAV" = 100 ] && [ "$RBV" = 101 ]; } || { [ "$RAV" = 101 ] && [ "$RBV" = 100 ]; }; then
  pass "two-clone race: one wins 100, the other transparently gets 101 (got $RAV, $RBV)"
else
  fail "two-clone race: one wins 100, the other transparently gets 101 (got '$RAV','$RBV')"
fi
RREFS=$(git ls-remote "$SHARED_BARE" 'refs/adlc/ids/req/*' | grep -oE 'req/[0-9]+' | sort | tr '\n' ' ')
case "$RREFS" in
  *req/100*) case "$RREFS" in *req/101*) pass "two-clone race: both reservation refs on remote (got: $RREFS)";; *) fail "two-clone race: both reservation refs on remote (got: $RREFS)";; esac ;;
  *) fail "two-clone race: both reservation refs on remote (got: $RREFS)" ;;
esac
cleanup

# --- same-object hazard: identical object pushed twice both 'succeed' (BR-2) ----------
new_sandbox
two_machines
ET=$(git -C "$RA" hash-object -t tree /dev/null)
OBJ=$(printf 'same-payload\n' | git -C "$RA" commit-tree "$ET")
git -C "$RA" push origin "${OBJ}:refs/adlc/ids/req/900" >/dev/null 2>&1; R1=$?
git -C "$RA" push origin "${OBJ}:refs/adlc/ids/req/900" >/dev/null 2>&1; R2=$?
check "same-object hazard: first push of identical object succeeds" "0" "$R1"
check "same-object hazard: SECOND identical-object push also 'succeeds' (no-op)" "0" "$R2"
O1=$(printf 'a\n' | git -C "$RA" commit-tree "$ET"); O2=$(printf 'b\n' | git -C "$RA" commit-tree "$ET")
if [ "$O1" != "$O2" ]; then pass "distinct payloads produce distinct objects (defeats the hazard)"; else fail "distinct payloads collided ($O1)"; fi
N1=$( . "$PARTIALS/id-alloc.sh"; adlc_reservation_nonce )
N2=$( . "$PARTIALS/id-alloc.sh"; adlc_reservation_nonce )
if [ "$N1" != "$N2" ]; then pass "adlc_reservation_nonce is distinct per call"; else fail "nonce not distinct ($N1)"; fi
cleanup

# --- cross-machine visibility: reservation alone raises the other machine's high-water -
new_sandbox
two_machines
echo 500 > "$HA/.claude/.global-next-req"
NA=$( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "cross-machine: A allocates 500 (reservation pushed, no branch, no merge)" "500" "$NA"
NB=$( HOME="$HB"; export HOME; ADLC_REPOS_ROOT="$ROOTB"; export ADLC_REPOS_ROOT
  cd "$RB"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
if [ -n "$NB" ] && [ "$NB" -ge 501 ]; then
  pass "cross-machine: B derives high-water >= 501 from the reservation namespace alone (got $NB)"
else
  fail "cross-machine visibility (got '$NB', want >= 501)"
fi
cleanup

# --- recheck detects a reservation-only collision (BR-3) -----------------------------
new_sandbox
two_machines
echo 700 > "$HA/.claude/.global-next-req"
( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req >/dev/null 2>&1 )   # reserves req/700
RC=0; MSG=$( HOME="$HB"; export HOME; ADLC_REPOS_ROOT="$ROOTB"; export ADLC_REPOS_ROOT
  cd "$RB"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-700 2>&1 ) || RC=$?
check "recheck reservation-only collision returns 1" "1" "$RC"
case "$MSG" in *"adlc renumber REQ-700"*) pass "recheck reservation-only prints renumber command";; *) fail "recheck reservation-only renumber cmd (got: $MSG)";; esac
cleanup

# --- degraded: network blackhole => allocation succeeds, warns, no reservation ref ---
new_sandbox
BH="$ADLC_REPOS_ROOT/bh"; mkdir -p "$BH"; ( cd "$BH" && git init -q && git remote add origin "$SBX/nope.git" )
echo 300 > "$HOME/.claude/.global-next-req"
N=$( cd "$BH"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
check "blackhole: allocation still succeeds locally (BR-4)" "300" "$N"
case "$ERR" in *"WITHOUT remote reservation"*) pass "blackhole: degraded-reservation warning emitted";; *) fail "blackhole degraded-reservation warning (got: $ERR)";; esac
if [ ! -e "$SBX/nope.git" ]; then pass "blackhole: no reservation ref exists (remote never reached)"; else fail "blackhole: unexpected remote materialized"; fi
cleanup

# --- namespace-rejecting remote (pre-receive) => degrades loudly, no fail-loop (BR-4) -
new_sandbox
git init -q --bare -b main "$SBX/ro.git"
printf '#!/bin/sh\necho "reservation namespace forbidden by policy" >&2\nexit 1\n' > "$SBX/ro.git/hooks/pre-receive"
chmod +x "$SBX/ro.git/hooks/pre-receive"
RREPO="$ADLC_REPOS_ROOT/ro"; git clone -q "$SBX/ro.git" "$RREPO" 2>/dev/null
( cd "$RREPO" && git config user.email t@t && git config user.name t )
echo 400 > "$HOME/.claude/.global-next-req"
N=$( cd "$RREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>"$SBX/err" )
ERR=$(cat "$SBX/err")
check "policy-reject: allocation still succeeds (degraded, not fail-loud) (BR-4)" "400" "$N"
case "$ERR" in *"WITHOUT remote reservation"*) pass "policy-reject: degrades loudly (BR-4)";; *) fail "policy-reject degraded warning (got: $ERR)";; esac
case "$ERR" in *"exhausted"*) fail "policy-reject must NOT spin the retry loop (a decline is not a race, BR-4/BR-5)";; *) pass "policy-reject: a decline is not a race — no retry-loop exhaustion";; esac
RREFS=$(git -C "$RREPO" ls-remote origin 'refs/adlc/ids/req/*' 2>/dev/null)
check "policy-reject: no reservation ref created" "" "$RREFS"
cleanup

# --- BUG-339: the reservation push's result, one output shape at a time ---------------
# adlc_reserve_classify sorts a push's exit code and output into won (0), race lost (1)
# and degraded (2), with no real race needed. The lost-race shapes are copied from pushes
# that lost a create race against a local bare remote (git 2.43; the same over file://,
# git:// and smart HTTP) and from git's receive-pack for 2.51+. Before BUG-339 the
# `[remote rejected] ... (failed to update ref)` loser degraded and kept the winner's id.
BUG339_REF=refs/adlc/ids/req/100
BUG339_OBJ=86f506f9197671b8aef98534f7f74da11c7a77a2
bug339_class() { # bug339_class <exit-code> <output>  -> prints the return code
  ( . "$PARTIALS/id-alloc.sh"; adlc_reserve_classify "$BUG339_REF" "$1" "$2"; echo $? )
}
BUG339_TO="To ../remote.git"
BUG339_FAIL="error: failed to push some refs to '../remote.git'"
# Sideband pads each `remote:` line with spaces; keep them, as the real output has them.
BUG339_PAD='        '
BUG339_LOCK="remote: error: cannot lock ref '$BUG339_REF': reference already exists$BUG339_PAD"
check "BUG-339 classify: won (exit 0, [new reference])" "0" \
  "$(bug339_class 0 "$BUG339_TO
 * [new reference]   $BUG339_OBJ -> $BUG339_REF")"
check "BUG-339 classify: lost create race, git <= 2.50 ((failed to update ref) + cannot lock ref) is a race" "1" \
  "$(bug339_class 1 "$BUG339_LOCK
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (failed to update ref)
$BUG339_FAIL")"
check "BUG-339 classify: lost create race, git 2.51-2.53 ((reference already exists) alone) is a race" "1" \
  "$(bug339_class 1 "$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (reference already exists)
$BUG339_FAIL")"
check "BUG-339 classify: lost create race, git >= 2.54 (both lines) is a race" "1" \
  "$(bug339_class 1 "$BUG339_LOCK
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (reference already exists)
$BUG339_FAIL")"
check "BUG-339 classify: lost create race with CRLF line ends is a race" "1" \
  "$(bug339_class 1 "$(printf '%s\r\n%s\r\n ! [remote rejected] %s -> %s (failed to update ref)\r\n' "$BUG339_LOCK" "$BUG339_TO" "$BUG339_OBJ" "$BUG339_REF")")"
check "BUG-339 classify: ref already there, client [rejected] (fetch first) is a race" "1" \
  "$(bug339_class 1 "$BUG339_TO
 ! [rejected]        $BUG339_OBJ -> $BUG339_REF (fetch first)
$BUG339_FAIL")"
check "BUG-339 classify: ref already there, client [rejected] (non-fast-forward) is a race" "1" \
  "$(bug339_class 1 "$BUG339_TO
 ! [rejected]        $BUG339_OBJ -> $BUG339_REF (non-fast-forward)
$BUG339_FAIL")"
check "BUG-339 classify: a colored status line (color.push=always) still reads as a race" "1" \
  "$(bug339_class 1 "$(printf '%s\n%s\n \033[31m! [remote rejected]\033[m %s -> %s (reference already exists)\n' "$BUG339_LOCK" "$BUG339_TO" "$BUG339_OBJ" "$BUG339_REF")")"
check "BUG-339 classify: pre-receive hook declined degrades" "2" \
  "$(bug339_class 1 "remote: reservation namespace forbidden by policy$BUG339_PAD
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (pre-receive hook declined)
$BUG339_FAIL")"
check "BUG-339 classify: a decline whose hook message mentions the lock and the race reason still degrades" "2" \
  "$(bug339_class 1 "remote: cannot lock ref '$BUG339_REF': reference already exists (failed to update ref)$BUG339_PAD
$BUG339_LOCK
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (pre-receive hook declined)
$BUG339_FAIL")"
check "BUG-339 classify: (failed to update ref) from an unwritable ref store degrades" "2" \
  "$(bug339_class 1 "remote: error: cannot lock ref '$BUG339_REF': Unable to create '/srv/remote.git/$BUG339_REF.lock': Permission denied$BUG339_PAD
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (failed to update ref)
$BUG339_FAIL")"
check "BUG-339 classify: (failed to update ref) with another ref's lock error degrades" "2" \
  "$(bug339_class 1 "remote: error: cannot lock ref '${BUG339_REF}0': reference already exists$BUG339_PAD
$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (failed to update ref)
$BUG339_FAIL")"
check "BUG-339 classify: a hidden-ref decline degrades" "2" \
  "$(bug339_class 1 "$BUG339_TO
 ! [remote rejected] $BUG339_OBJ -> $BUG339_REF (deny updating a hidden ref)
$BUG339_FAIL")"
check "BUG-339 classify: transport failure (exit 128) degrades" "2" \
  "$(bug339_class 128 "fatal: '../nope.git' does not appear to be a git repository
fatal: Could not read from remote repository.

Please make sure you have the correct access rights
and the repository exists.")"
check "BUG-339 classify: auth refusal (HTTP 403) degrades" "2" \
  "$(bug339_class 128 "remote: Permission to o/r.git denied to someone.
fatal: unable to access 'https://github.com/o/r.git/': The requested URL returned error: 403")"

# --- ASSUME two-clone race + per-repo scope (a sibling's assume ns is not consulted) --
new_sandbox
two_machines
# A real ADLC repo always has .adlc/ (the per-repo assume counter + lock live there).
mkdir -p "$RA/.adlc" "$RB/.adlc"
# A sibling repo UNDER machine A's repos root, carrying a HIGHER assume reservation. If
# assume derivation wrongly scanned the root (like the global kinds), A would jump to
# 1000 — it must NOT (BR-12 per-repo scope).
git init -q --bare -b main "$SBX/sib.git"
SIB="$ROOTA/sibling"; git clone -q "$SBX/sib.git" "$SIB" 2>/dev/null
( cd "$SIB" && git config user.email s@s && git config user.name s \
    && git commit -q --allow-empty -m i && git push -q origin HEAD:main 2>/dev/null )
SET=$(git -C "$SIB" hash-object -t tree /dev/null)
SOBJ=$(printf 'sib\n' | git -C "$SIB" commit-tree "$SET")
git -C "$SIB" push origin "${SOBJ}:refs/adlc/ids/assume/999" >/dev/null 2>&1
( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id assume 2>/dev/null ) > "$SBX/aa" &
( HOME="$HB"; export HOME; ADLC_REPOS_ROOT="$ROOTB"; export ADLC_REPOS_ROOT
  cd "$RB"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id assume 2>/dev/null ) > "$SBX/ab" &
wait
AAV=$(cat "$SBX/aa"); ABV=$(cat "$SBX/ab")
if { [ "$AAV" = 1 ] && [ "$ABV" = 2 ]; } || { [ "$AAV" = 2 ] && [ "$ABV" = 1 ]; }; then
  pass "ASSUME two-clone race: one wins 1, the other gets 2 (got $AAV, $ABV)"
else
  fail "ASSUME two-clone race: one wins 1, the other gets 2 (got '$AAV','$ABV')"
fi
if [ -n "$AAV" ] && [ -n "$ABV" ] && [ "$AAV" -lt 999 ] && [ "$ABV" -lt 999 ]; then
  pass "ASSUME per-repo scope: the sibling's assume/999 is never consulted (BR-12)"
else
  fail "ASSUME leaked the sibling namespace ($AAV, $ABV)"
fi
cleanup

# --- ASSUME recheck stays per-repo (BR-12): a sibling's ASSUME is not a collision ------
# adlc_remote_high scopes assume to the current repo, and the exact-id probe has to
# match it. A sibling's reservation of the same number is another namespace; a
# reservation in this repo's own origin is still a real collision.
new_sandbox
two_machines
mkdir -p "$RA/.adlc"
git init -q --bare -b main "$SBX/sibr.git"
SIB="$ROOTA/sibling"; git clone -q "$SBX/sibr.git" "$SIB" 2>/dev/null
( cd "$SIB" && git config user.email s@s && git config user.name s \
    && git commit -q --allow-empty -m i && git push -q origin HEAD:main 2>/dev/null )
SET=$(git -C "$SIB" hash-object -t tree /dev/null)
SOBJ=$(printf 'sib\n' | git -C "$SIB" commit-tree "$SET")
git -C "$SIB" push origin "${SOBJ}:refs/adlc/ids/assume/18" >/dev/null 2>&1
RC=0; MSG=$( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id assume ASSUME-018 2>&1 ) || RC=$?
check "ASSUME recheck: a sibling's ASSUME-018 is not a collision (BR-12)" "0" "$RC"
case "$MSG" in *COLLISION*) fail "ASSUME recheck named a sibling collision (got: $MSG)";; *) pass "ASSUME recheck prints no collision for a sibling";; esac
ROBJ=$(printf 'own\n' | git -C "$RB" commit-tree "$(git -C "$RB" hash-object -t tree /dev/null)")
git -C "$RB" push origin "${ROBJ}:refs/adlc/ids/assume/19" >/dev/null 2>&1
RC=0; MSG=$( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id assume ASSUME-019 2>&1 ) || RC=$?
check "ASSUME recheck: this repo's own origin is still a collision" "1" "$RC"
case "$MSG" in *"adlc renumber ASSUME"*) fail "ASSUME recheck printed a renumber command that refuses ASSUME ids (got: $MSG)";; *"by hand"*) pass "ASSUME recheck names the by-hand rename";; *) fail "ASSUME recheck remedy (got: $MSG)";; esac
# A bug recheck earlier in the same shell must not leave its branch pattern behind:
# fix/bug-19-x is no assume footprint, so ASSUME-020 stays free after it.
RSHA=$(git -C "$RB" rev-parse HEAD)
git -C "$RB" push origin "${RSHA}:refs/heads/fix/bug-20-x" >/dev/null 2>&1
RC=0; ( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id bug BUG-999 >/dev/null 2>&1
  adlc_recheck_id assume ASSUME-020 ) >/dev/null 2>&1 || RC=$?
check "ASSUME recheck: an earlier bug recheck's branch pattern does not carry over" "0" "$RC"
cleanup

# --- ASSUME historical high-water: merged ASSUME-040 + stale counter=5 => >= 41 (BR-12)
new_sandbox
git init -q --bare -b main "$SBX/ah.git"
AHSEED="$SBX/ahseed"; git clone -q "$SBX/ah.git" "$AHSEED" 2>/dev/null
( cd "$AHSEED" && git config user.email t@t && git config user.name t
  mkdir -p .adlc/knowledge/assumptions && echo x > .adlc/knowledge/assumptions/ASSUME-040-foo.md
  git add -A && git commit -q -m seed && git push -q origin HEAD:main 2>/dev/null )
AHREPO="$ADLC_REPOS_ROOT/ah"; git clone -q "$SBX/ah.git" "$AHREPO" 2>/dev/null
( cd "$AHREPO" && git config user.email t@t && git config user.name t )
echo 5 > "$AHREPO/.adlc/.next-assume"
N=$( cd "$AHREPO"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id assume 2>/dev/null )
if [ -n "$N" ] && [ "$N" -ge 41 ]; then
  pass "ASSUME historical high-water: merged ASSUME-040 raises to >= 41 despite stale counter=5 (got $N)"
else
  fail "ASSUME historical high-water (got '$N', want >= 41)"
fi
cleanup

# --- BUG-145: own reservation is self, not a collision -------------------------------
# Machine A allocates (reservation pushed + ledger recorded), then A rechecks the SAME
# id: must be rc=0 with the self note — never the renumber treadmill. Machine B (no
# ledger entry) rechecking the same id must still see the collision (covered again
# here alongside the dedicated case above).
new_sandbox
two_machines
echo 700 > "$HA/.claude/.global-next-req"
( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req >/dev/null 2>&1 )   # reserves req/700
LEDG=$(cat "$HA/.claude/.adlc-own-reservations" 2>/dev/null)
case "$LEDG" in "req 700 "*) pass "BUG-145: won reservation recorded to the own ledger";; *) fail "BUG-145 ledger record (got: '$LEDG')";; esac
RC=0; MSG=$( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-700 2>&1 ) || RC=$?
check "BUG-145: own reservation rechecks CLEAR (self)" "0" "$RC"
case "$MSG" in *"self, not a collision"*) pass "BUG-145: self-reservation stderr note emitted";; *) fail "BUG-145 self note (got: $MSG)";; esac
RC=0; ( HOME="$HB"; export HOME; ADLC_REPOS_ROOT="$ROOTB"; export ADLC_REPOS_ROOT
  cd "$RB"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-700 >/dev/null 2>&1 ) || RC=$?
check "BUG-145: other machine (no ledger entry) still collides" "1" "$RC"
# Ledger wiped on A -> degrades to the safe collision direction.
rm -f "$HA/.claude/.adlc-own-reservations"
RC=0; ( HOME="$HA"; export HOME; ADLC_REPOS_ROOT="$ROOTA"; export ADLC_REPOS_ROOT
  cd "$RA"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-700 >/dev/null 2>&1 ) || RC=$?
check "BUG-145: wiped ledger degrades to collision (safe default)" "1" "$RC"
cleanup

# --- BUG-145: own merged artifact (same full name) is self; different name collides ---
# The normal /proceed flow: the REQ's spec dir is ALREADY merged on the default branch
# when the Step-4 recheck fires. With the own-name arg it must pass; a same-number dir
# with a DIFFERENT slug (a colleague's duplicate) must still halt; omitting the arg
# keeps the historical conservative halt.
new_sandbox
git init -q --bare -b main "$SBX/art.git"
ARTSEED="$SBX/artseed"; git clone -q "$SBX/art.git" "$ARTSEED" 2>/dev/null
( cd "$ARTSEED" && git config user.email t@t && git config user.name t
  mkdir -p .adlc/specs/REQ-777-own-slug && echo x > .adlc/specs/REQ-777-own-slug/requirement.md
  git add -A && git commit -q -m seed && git push -q origin HEAD:main 2>/dev/null )
ARTREPO="$ADLC_REPOS_ROOT/art"; git clone -q "$SBX/art.git" "$ARTREPO" 2>/dev/null
( cd "$ARTREPO" && git config user.email t@t && git config user.name t )
RC=0; MSG=$( cd "$ARTREPO"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-777 REQ-777-own-slug 2>&1 ) || RC=$?
check "BUG-145: own merged spec dir (matching name) rechecks CLEAR" "0" "$RC"
case "$MSG" in *"own 'REQ-777-own-slug'"*) pass "BUG-145: own-artifact stderr note emitted";; *) fail "BUG-145 own-artifact note (got: $MSG)";; esac
RC=0; ( cd "$ARTREPO"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-777 REQ-777-different-slug >/dev/null 2>&1 ) || RC=$?
check "BUG-145: same number, DIFFERENT name still collides" "1" "$RC"
RC=0; ( cd "$ARTREPO"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-777 >/dev/null 2>&1 ) || RC=$?
check "BUG-145: no own-name arg keeps the conservative halt" "1" "$RC"
# Prefix-sibling safety of the name compare: a remote REQ-7770-* dir must NOT be
# counted as a same-number entry when rechecking REQ-777 (maximal-munch extraction
# in the awk filter) — if it were, the foreign name would wrongly re-halt self.
( cd "$ARTSEED" && mkdir -p .adlc/specs/REQ-7770-other && echo y > .adlc/specs/REQ-7770-other/requirement.md
  git add -A && git commit -q -m sib && git push -q origin HEAD:main 2>/dev/null )
RC=0; ( cd "$ARTREPO"; . "$PARTIALS/id-recheck.sh"; adlc_recheck_id req REQ-777 REQ-777-own-slug >/dev/null 2>&1 ) || RC=$?
check "BUG-145: name compare is prefix-sibling safe (REQ-7770 not counted as 777)" "0" "$RC"
cleanup

# --- BR-6: the reservation mechanism is pure git transport (no gh/az) ----------------
if grep -E 'refs/adlc/ids' "$PARTIALS/id-alloc.sh" | grep -qE '(^|[^a-z])gh |(^|[^a-z])az '; then
  fail "BR-6: gh/az appears on a reservation line in id-alloc.sh"
else
  pass "BR-6: no gh/az on any reservation line (pure git transport)"
fi
if grep -qE 'git .*push.*refs/adlc/ids' "$PARTIALS/id-alloc.sh" \
   && grep -qE 'ls-remote.*refs/adlc/ids' "$PARTIALS/id-alloc.sh"; then
  pass "BR-6: reservation uses git push + git ls-remote for the namespace"
else
  fail "BR-6: reservation git push/ls-remote for refs/adlc/ids missing"
fi


# --- BUG-210: a linked worktree must not narrow the machine-global namespace ---------
# KNOWN-BAD — RUN, and this is what actually went red. Mutation: make adlc_main_worktree
# return `git rev-parse --show-toplevel` (its pre-fix behaviour). Both cases fail:
#   case 1: expected .../repos/alpha, got .../repos/alpha/.worktrees/wt
#   case 2: expected 2, got 1        <- the namespace collapse itself, in a test
# Case 2 is the one that matters: 1 instead of 2 is precisely the shape that double-issued
# REQ-600/601/602 on 2026-08-31 — seven participating repos seen as one. It was NEVER
# flagged degraded, because a linked worktree has a perfectly good `origin` and every
# derivation source "succeeds" against it, so the caller gets a confident wrong answer.
BUG210_SBX=$(mktemp -d -t idalloc210.XXXXXX)
mkdir -p "$BUG210_SBX/repos/alpha" "$BUG210_SBX/repos/beta"
for r in alpha beta; do
  git -C "$BUG210_SBX/repos/$r" init -q 2>/dev/null
  git -C "$BUG210_SBX/repos/$r" -c user.email=t@t -c user.name=t commit -q --allow-empty -m init 2>/dev/null
done
# A linked worktree nested under alpha, mirroring `<repo>/.worktrees/<id>`.
BUG210_WTERR=$(git -C "$BUG210_SBX/repos/alpha" worktree add -q -b bug210wt "$BUG210_SBX/repos/alpha/.worktrees/wt" 2>&1)
BUG210_WTRC=$?
[ "$BUG210_WTRC" -eq 0 ] || echo "  (bug210 fixture: worktree add rc=$BUG210_WTRC err=$BUG210_WTERR)" >&2

BUG210_WT="$BUG210_SBX/repos/alpha/.worktrees/wt"
if [ -d "$BUG210_WT" ]; then
  # Case 1: the helper resolves the MAIN worktree from inside the linked one.
  # Source the partial INSIDE the subshell, as every other case in this file does —
  # nothing here is sourced globally.
  BUG210_MAIN=$( cd "$BUG210_WT" && . "$PARTIALS/id-alloc.sh" && adlc_main_worktree )
  [ -n "$BUG210_MAIN" ] || echo "  (bug210 fixture: adlc_main_worktree returned EMPTY from $BUG210_WT)" >&2
  BUG210_WANT=$( cd "$BUG210_SBX/repos/alpha" && pwd -P )
  check "BUG-210: adlc_main_worktree from a linked worktree returns the main worktree" \
    "$BUG210_WANT" "$(cd "$BUG210_MAIN" 2>/dev/null && pwd -P)"

  # Case 2: the derived scan root still sees BOTH sibling repos. This is the
  # non-vacuity arm — a root that resolved to the worktree container would count 1.
  BUG210_ROOT=$( cd "$BUG210_WT" && . "$PARTIALS/id-alloc.sh" && cd "$(adlc_main_worktree)/.." 2>/dev/null && pwd -P )
  BUG210_N=0
  for g in "$BUG210_ROOT"/*; do
    { [ -d "$g/.git" ] || [ -f "$g/.git" ]; } && BUG210_N=$((BUG210_N + 1))
  done
  check "BUG-210: scan root from a linked worktree still covers every sibling repo" \
    "2" "$BUG210_N"
else
  fail "BUG-210: could not create the linked worktree fixture (git worktree add failed)"
fi
rm -rf "$BUG210_SBX"

# --- case: adlc_home_override — REQ-654 BR-1: ADLC_HOME moves every machine-global ----
# path, and the default home is left untouched. Benign half: with ADLC_HOME unset the
# same allocation lands in $HOME/.claude, exactly as before REQ-654.
new_sandbox
AH_ALT="$SBX/alt home"
mkdir -p "$ADLC_REPOS_ROOT/myrepo/.adlc/specs/REQ-070-foo"
( cd "$ADLC_REPOS_ROOT/myrepo" && git init -q )
N=$( cd "$ADLC_REPOS_ROOT/myrepo"; ADLC_HOME="$AH_ALT"; export ADLC_HOME; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "adlc_home_override: allocates under ADLC_HOME" "71" "$N"
check "adlc_home_override: counter written under ADLC_HOME" "72" "$(cat "$AH_ALT/.global-next-req" 2>/dev/null)"
check "adlc_home_override: default counter untouched" "absent" "$([ -e "$HOME/.claude/.global-next-req" ] && echo present || echo absent)"
check "adlc_home_override: lock released under ADLC_HOME" "absent" "$([ -e "$AH_ALT/.global-next-req.lock.d" ] && echo present || echo absent)"
P=$( ADLC_HOME="$AH_ALT"; export ADLC_HOME; . "$PARTIALS/id-alloc.sh"; adlc_id_kind_counter bug; adlc_id_kind_lockdir lesson; adlc_id_own_ledger )
check "adlc_home_override: every machine-global path under ADLC_HOME" \
  "$AH_ALT/.global-next-bug|$AH_ALT/.global-next-lesson.lock.d|$AH_ALT/.adlc-own-reservations" \
  "$(printf '%s\n' "$P" | tr '\n' '|' | sed 's/|$//')"
P=$( . "$PARTIALS/id-alloc.sh"; adlc_id_kind_counter req; adlc_id_own_ledger )
check "adlc_home_override: benign — unset ADLC_HOME is \$HOME/.claude" \
  "$HOME/.claude/.global-next-req|$HOME/.claude/.adlc-own-reservations" \
  "$(printf '%s\n' "$P" | tr '\n' '|' | sed 's/|$//')"
RC=$( ADLC_HOME=relative; export ADLC_HOME; . "$PARTIALS/id-alloc.sh"; adlc_id_kind_counter req >/dev/null 2>&1; echo $? )
check "adlc_home_override: a relative ADLC_HOME is refused (rc 2)" "2" "$RC"
N=$( cd "$ADLC_REPOS_ROOT/myrepo"; ADLC_HOME=relative; export ADLC_HOME; . "$PARTIALS/id-alloc.sh"; adlc_alloc_id req 2>/dev/null )
check "adlc_home_override: allocation refuses a relative ADLC_HOME" "" "$N"
cleanup

echo
if [ "$FAILS" -eq 0 ]; then
  echo "ALL PASS"
  exit 0
else
  echo "$FAILS FAILURE(S)"
  exit 1
fi
