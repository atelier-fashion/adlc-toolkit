#!/bin/sh
# partials/tests/intake.test.sh — AC test matrix for partials/intake.sh (REQ-594 TASK-005).
#
# Fully offline: sandbox fixtures under mktemp -d, no network, no adlc-read invocation.
# The delegate is never called here — the delegation contract lives in
# spec/references/intake-source-read.md prose (moved out of spec/SKILL.md by
# REQ-661); what this harness owns is the partial's behavior plus the two
# validation regexes that companion specifies (see section 7's coupling note).
#
# Run under BOTH shells (BR-9 / cross-shell AC):
#   bash partials/tests/intake.test.sh
#   zsh  partials/tests/intake.test.sh
# or via the wrapper:  sh partials/tests/run.sh
#
# Exits 0 iff every case passes; prints one line per case.

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PARTIALS=$(CDPATH= cd -- "$HERE/.." && pwd)
ROOT=$(CDPATH= cd -- "$PARTIALS/.." && pwd)

FAILS=0
pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
check() { # check <desc> <expected> <actual>
  if [ "$2" = "$3" ]; then pass "$1 (= $3)"; else fail "$1 (expected '$2', got '$3')"; fi
}
contains() { # contains <desc> <needle> <haystack>
  case "$3" in
    *"$2"*) pass "$1 (found '$2')" ;;
    *) fail "$1 (missing '$2' in: $3)" ;;
  esac
}
absent() { # absent <desc> <needle> <haystack>
  case "$3" in
    *"$2"*) fail "$1 (unexpectedly found '$2')" ;;
    *) pass "$1 (absent '$2')" ;;
  esac
}

SANDBOX=$(mktemp -d)
trap 'rm -rf "$SANDBOX"' EXIT

# The section derivation reads the requirement template relative to the CWD
# (repo-local first), so run from the repo root.
CDPATH= cd -- "$ROOT" || exit 1

. "$PARTIALS/intake.sh"

# Build a line-numbered fixture of N lines. Written with a while loop rather than
# `seq` so the harness does not depend on a non-POSIX utility.
mkfixture() { # mkfixture <path> <count> <prefix>
  _i=1
  : > "$1"
  while [ "$_i" -le "$2" ]; do
    echo "$3 $_i" >> "$1"
    _i=$((_i + 1))
  done
}

# ===========================================================================
# 1. BR-1 trigger detection — the three positive triggers and the negative
# ===========================================================================
printf 'one\ntwo\n' > "$SANDBOX/team-notes.md"

adlc_intake_detect "$SANDBOX/team-notes.md"; rc=$?
check "detect (b) bare file path rc" "0" "$rc"
check "detect (b) reason" "path" "$ADLC_INTAKE_REASON"

adlc_intake_detect "--intake $SANDBOX/team-notes.md"; rc=$?
check "detect (a) --intake <path> rc" "0" "$rc"
check "detect (a) reason" "flag" "$ADLC_INTAKE_REASON"
check "detect (a) path captured" "$SANDBOX/team-notes.md" "$ADLC_INTAKE_PATH"

adlc_intake_detect "--intake=$SANDBOX/team-notes.md"; rc=$?
check "detect (a) --intake=<path> rc" "0" "$rc"
check "detect (a=) path captured" "$SANDBOX/team-notes.md" "$ADLC_INTAKE_PATH"

LONG=$(_i=1; while [ "$_i" -le 30 ]; do echo "requirement line $_i"; _i=$((_i + 1)); done)
adlc_intake_detect "$LONG"; rc=$?
check "detect (c) 30-line input rc" "0" "$rc"
check "detect (c) reason" "lines" "$ADLC_INTAKE_REASON"

# AC-1: the common path. A one-line feature request must trip nothing.
adlc_intake_detect "add a logout button to the settings screen"; rc=$?
check "AC-1 one-line request does NOT trigger intake" "1" "$rc"
check "AC-1 no reason exported" "" "$ADLC_INTAKE_REASON"
check "AC-1 no kind exported" "" "$ADLC_INTAKE_KIND"
check "AC-1 no path exported" "" "$ADLC_INTAKE_PATH"

# Threshold boundary: BR-1(c) says "exceeding 25 lines", so 25 must NOT trigger.
B25=$(_i=1; while [ "$_i" -le 25 ]; do echo "line $_i"; _i=$((_i + 1)); done)
adlc_intake_detect "$B25"; check "boundary 25 lines does not trigger" "1" "$?"
B26=$(_i=1; while [ "$_i" -le 26 ]; do echo "line $_i"; _i=$((_i + 1)); done)
adlc_intake_detect "$B26"; check "boundary 26 lines triggers" "0" "$?"

# A path that does not exist is not a trigger on its own.
adlc_intake_detect "$SANDBOX/does-not-exist.txt"; check "nonexistent path does not trigger" "1" "$?"

# BR-1(c) end to end: pasted input over 25 lines carries no file path, but everything
# downstream is file-based. detect must materialize it, or trigger (c) is dead on
# arrival at "source not readable". Regression guard for that whole path.
adlc_intake_detect "$LONG"
check "BR-1(c) inline source is materialized" "1" "$ADLC_INTAKE_INLINE"
[ -f "$ADLC_INTAKE_PATH" ] && pass "BR-1(c) inline path is a real file" \
                           || fail "BR-1(c) inline path is not a file: $ADLC_INTAKE_PATH"
check "BR-1(c) inline basename is meaningful" "inline-request.txt" "$(basename "$ADLC_INTAKE_PATH")"
INLINE_DIR=$(dirname "$ADLC_INTAKE_PATH")
adlc_intake_segment "$ADLC_INTAKE_PATH"; rc=$?
check "BR-1(c) inline source segments cleanly" "0" "$rc"
check "BR-1(c) inline line count" "30" "$ADLC_INTAKE_LINES"
contains "BR-1(c) corpus names the synthetic basename" '<source name="inline-request.txt"' \
  "$(cat "$ADLC_INTAKE_CORPUS")"
rm -f "$ADLC_INTAKE_CORPUS"; rm -rf "$INLINE_DIR"

# A file-backed source must NOT be marked inline.
adlc_intake_detect "$SANDBOX/team-notes.md"
check "file-backed source is not marked inline" "0" "$ADLC_INTAKE_INLINE"

# AC-1 corollary: the ordinary path returns before materialization, so a one-line
# request creates no temp file at all.
adlc_intake_detect "add a logout button"
check "AC-1 no temp file for an ordinary request" "" "$ADLC_INTAKE_PATH"

# ===========================================================================
# 2. Kind classification
# ===========================================================================
printf 'x\n' > "$SANDBOX/standup-transcript.txt"
adlc_intake_detect "$SANDBOX/standup-transcript.txt"
check "kind transcript (filename)" "transcript" "$ADLC_INTAKE_KIND"

printf 'x\n' > "$SANDBOX/JIRA-42-issue.txt"
adlc_intake_detect "$SANDBOX/JIRA-42-issue.txt"
check "kind ticket (filename)" "ticket" "$ADLC_INTAKE_KIND"

printf 'x\n' > "$SANDBOX/meeting-notes.md"
adlc_intake_detect "$SANDBOX/meeting-notes.md"
check "kind notes (filename)" "notes" "$ADLC_INTAKE_KIND"

# Content signal: leading clock times mark a transcript even without a telling name.
printf '09:01 Alice: hi\n09:02 Bob: hello\n09:03 Alice: ok\n09:04 Bob: bye\n' > "$SANDBOX/raw.txt"
adlc_intake_detect "$SANDBOX/raw.txt"
check "kind transcript (timestamp content)" "transcript" "$ADLC_INTAKE_KIND"

printf 'We should let owners archive projects. It needs a confirm step.\n' > "$SANDBOX/blurb.txt"
adlc_intake_detect "$SANDBOX/blurb.txt"
check "kind prose (fallback)" "prose" "$ADLC_INTAKE_KIND"

# ===========================================================================
# 3. BR-12 segmentation and the ADR-3 budget
# ===========================================================================
mkfixture "$SANDBOX/src450.txt" 450 "line"
adlc_intake_detect "$SANDBOX/src450.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH"; rc=$?
check "segment 450 lines rc" "0" "$rc"
check "segment 450 -> 3 segments" "3" "$ADLC_INTAKE_SEGMENTS"
check "segment 450 line count" "450" "$ADLC_INTAKE_LINES"
CORPUS450="$ADLC_INTAKE_CORPUS"

contains "corpus has source header" '<source name="src450.txt"' "$(cat "$CORPUS450")"
contains "corpus has S01" '<segment id="S01" lines="1-200">' "$(cat "$CORPUS450")"
contains "corpus has S02" '<segment id="S02" lines="201-400">' "$(cat "$CORPUS450")"
contains "corpus has S03 (short tail)" '<segment id="S03" lines="401-450">' "$(cat "$CORPUS450")"
check "corpus segment-block count" "3" "$(grep -c '<segment id=' "$CORPUS450")"

# AC-8 / BR-7: only the basename may appear. The sandbox dir path must not leak.
absent "AC-8 corpus carries no full path" "$SANDBOX" "$(cat "$CORPUS450")"
rm -f "$CORPUS450"

# Every source line must survive segmentation — no silent truncation anywhere.
mkfixture "$SANDBOX/src37.txt" 37 "z"
adlc_intake_detect "$SANDBOX/src37.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH"
check "37 lines -> 1 segment" "1" "$ADLC_INTAKE_SEGMENTS"
check "all 37 body lines present in corpus" "37" "$(grep -c '^z ' "$ADLC_INTAKE_CORPUS")"
contains "last line survives" "z 37" "$(cat "$ADLC_INTAKE_CORPUS")"
rm -f "$ADLC_INTAKE_CORPUS"

# A final line with no trailing newline must still be counted, or the tail is lost.
printf 'a\nb\nc' > "$SANDBOX/noeol.txt"
adlc_intake_detect "$SANDBOX/noeol.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH"
check "unterminated final line is counted" "3" "$ADLC_INTAKE_LINES"
rm -f "$ADLC_INTAKE_CORPUS"

# Budget boundary: 8000 lines is exactly 40 segments and must pass.
mkfixture "$SANDBOX/at-budget.txt" 8000 "b"
adlc_intake_detect "$SANDBOX/at-budget.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH"; rc=$?
check "AC-10 at-budget (8000 lines) accepted" "0" "$rc"
check "AC-10 at-budget -> 40 segments" "40" "$ADLC_INTAKE_SEGMENTS"
rm -f "$ADLC_INTAKE_CORPUS"

# One line over must be REFUSED, with the size named, and no corpus produced.
#
# Called DIRECTLY (stderr redirected to a file) rather than via `ERR=$(...)`:
# command substitution runs the function in a subshell, so its variable resets
# would not reach this shell and the ADLC_INTAKE_CORPUS assertion below would read
# a stale value from the at-budget call above. Real call sites in spec/SKILL.md
# invoke it directly too, so this shape is also the faithful one.
mkfixture "$SANDBOX/over-budget.txt" 8001 "b"
adlc_intake_detect "$SANDBOX/over-budget.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH" 2>"$SANDBOX/refusal.err"; rc=$?
ERR=$(cat "$SANDBOX/refusal.err")
check "AC-10 over-budget (8001 lines) rc=3" "3" "$rc"
contains "AC-10 refusal names the actual size" "8001 lines" "$ERR"
contains "AC-10 refusal names the budget" "40 segments / 8000 lines" "$ERR"
contains "AC-10 refusal says it never truncates" "never truncates" "$ERR"
check "AC-10 no corpus written on refusal" "" "$ADLC_INTAKE_CORPUS"

# Unreadable source is a distinct failure (2), not a budget refusal (3).
adlc_intake_segment "$SANDBOX/absent.txt" >/dev/null 2>&1
check "unreadable source rc=2" "2" "$?"

# ===========================================================================
# 4. BR-12 direct-read ranges (stateless — see the partial's rationale)
# ===========================================================================
check "range S01 of 4200" "1 200" "$(adlc_intake_range 1 4200)"
check "range S07 of 4200" "1201 1400" "$(adlc_intake_range 7 4200)"
check "range S21 of 4200 (exact last)" "4001 4200" "$(adlc_intake_range 21 4200)"
check "range clamps short tail" "401 450" "$(adlc_intake_range 3 450)"
adlc_intake_range 22 4200 >/dev/null 2>&1
check "range rejects out-of-range segment" "2" "$?"
adlc_intake_range 0 4200 >/dev/null 2>&1
check "range rejects segment 0" "2" "$?"
adlc_intake_range abc 4200 >/dev/null 2>&1
check "range rejects non-numeric segment" "2" "$?"
adlc_intake_range 3 >/dev/null 2>&1
check "range rejects missing total-lines" "2" "$?"

# LESSON-396 regression: segment labels are zero-padded (S01..S40), so the natural
# call after reconciliation spots a missing S08 is `adlc_intake_range 08 <lines>`.
# $(( 08 )) is an OCTAL literal — bash errors "value too great for base", zsh
# silently accepts. Shell-divergent, so a regression here would pass under the
# macOS executor shell and fail under bash. Assert every padded label 01-09.
check "LESSON-396 padded 01" "1 200"       "$(adlc_intake_range 01 4200 2>&1)"
check "LESSON-396 padded 07" "1201 1400"   "$(adlc_intake_range 07 4200 2>&1)"
check "LESSON-396 padded 08" "1401 1600"   "$(adlc_intake_range 08 4200 2>&1)"
check "LESSON-396 padded 09" "1601 1800"   "$(adlc_intake_range 09 4200 2>&1)"
check "LESSON-396 padded 10" "1801 2000"   "$(adlc_intake_range 10 4200 2>&1)"
check "LESSON-396 padded total-lines" "1 200" "$(adlc_intake_range 1 0900 2>&1)"
adlc_intake_range 08 4200 >/dev/null 2>&1
check "LESSON-396 padded call returns 0" "0" "$?"

# The range must be usable to recover the omitted segment's real content.
mkfixture "$SANDBOX/recover.txt" 450 "line"
set -- $(adlc_intake_range 2 450)
check "recovered S02 first line" "line 201" "$(sed -n "${1},${2}p" "$SANDBOX/recover.txt" | head -1)"
check "recovered S02 last line" "line 400" "$(sed -n "${1},${2}p" "$SANDBOX/recover.txt" | tail -1)"

# ===========================================================================
# 4b. Cleanup guards — must never delete anything it did not create
#
# The guards exist because `rm -rf "$(dirname "$VAR")"` at a call site becomes
# `rm -rf .` the moment VAR is empty. These cases assert the dangerous inputs are
# refused, so a future edit cannot quietly turn cleanup into a wipe.
# ===========================================================================
GUARD="$SANDBOX/guard"
mkdir -p "$GUARD"
printf 'precious\n' > "$GUARD/user-source.txt"

# Empty args are a no-op, not a `.` deletion.
( CDPATH= cd -- "$GUARD" && adlc_intake_cleanup "" "" )
check "cleanup: empty args do not delete cwd" "0" "$( [ -d "$GUARD" ] && echo 0 || echo 1 )"

# A user's own source file is never removed — wrong basename.
adlc_intake_cleanup "" "$GUARD/user-source.txt"
check "cleanup: user source file preserved" "0" "$( [ -f "$GUARD/user-source.txt" ] && echo 0 || echo 1 )"
check "cleanup: user source dir preserved" "0" "$( [ -d "$GUARD" ] && echo 0 || echo 1 )"

# Right basename but outside any temp root — still refused.
#
# These fixtures must live outside every temp root, not under $SANDBOX: mktemp -d
# returns a path under /var/folders on macOS, so a "non-temp" fixture built inside the
# sandbox is in fact inside a temp root and the guard correctly deletes it. The repo
# is not enough either (BUG-325): a checkout under /var/folders (plugin-sandbox.sh's
# suite_partials) or /tmp sits in a temp root too. FIXBASE is a fresh directory under
# the first of the repo, $HOME and /var/tmp that resolves outside /tmp, /var/folders
# and $TMPDIR; with none, the guard cases are skipped with that reason.
under_temp_root() { # under_temp_root <dir>: 0 when <dir> resolves to a temp root or under one
  _utr=$(CDPATH= cd -P -- "$1" 2>/dev/null && pwd -P) || return 0
  for _utr_t in /tmp /var/folders "${TMPDIR:-}"; do
    [ -n "$_utr_t" ] && [ "$_utr_t" != / ] || continue
    _utr_r=$(CDPATH= cd -P -- "$_utr_t" 2>/dev/null && pwd -P) || _utr_r=$_utr_t
    for _utr_x in "${_utr_t%/}" "${_utr_r%/}"; do
      [ -n "$_utr_x" ] || continue
      case "$_utr/" in "$_utr_x"/*) return 0 ;; esac
    done
  done
  return 1
}
FIXBASE=
for _fb in "$ROOT" "${HOME:-}" /var/tmp; do
  [ -n "$_fb" ] && [ -d "$_fb" ] && [ -w "$_fb" ] || continue
  under_temp_root "$_fb" && continue
  FIXBASE=$(mktemp -d "$_fb/.adlc-intake-guard.XXXXXX" 2>/dev/null) || FIXBASE=
  [ -n "$FIXBASE" ] && break
done
trap 'rm -rf "$SANDBOX"; [ -n "$FIXBASE" ] && rm -rf "$FIXBASE"' EXIT
if [ -z "$FIXBASE" ]; then
  echo "SKIP: cleanup temp-root guard cases (BUG-325): none of the repo, \$HOME and /var/tmp is a writable directory outside /tmp, /var/folders and \$TMPDIR"
else
NONTMP="$FIXBASE/.intake-guard-fixture"
mkdir -p "$NONTMP"
printf 'x\n' > "$NONTMP/inline-request.txt"
adlc_intake_cleanup "" "$NONTMP/inline-request.txt"
check "cleanup: non-temp dir refused even with matching basename" "0" \
  "$( [ -d "$NONTMP" ] && echo 0 || echo 1 )"
rm -rf "$NONTMP"

# BUG-293: the case above passed only because the suite ran with TMPDIR set. The
# TMPDIR arm was `"${TMPDIR%/}"/*`, which is the pattern `/*` when TMPDIR is unset,
# empty or `/`, and that matches every absolute path: the guard then removed any
# directory holding a file named inline-request.txt. Each case below sets TMPDIR
# itself, in a subshell, so none depends on the environment the suite was started
# in. The fixture is rebuilt per case because the defect deletes it.
bug293_refused() { # bug293_refused <label> unset | bug293_refused <label> set <TMPDIR>
  mkdir -p "$NONTMP"
  printf 'x\n' > "$NONTMP/inline-request.txt"
  if [ "$2" = unset ]; then
    ( unset TMPDIR; adlc_intake_cleanup "" "$NONTMP/inline-request.txt" )
  else
    ( TMPDIR=$3; export TMPDIR; adlc_intake_cleanup "" "$NONTMP/inline-request.txt" )
  fi
  check "BUG-293 cleanup: non-temp dir refused with TMPDIR $1" "0" \
    "$( [ -d "$NONTMP" ] && echo 0 || echo 1 )"
}
bug293_refused "unset" unset
bug293_refused "empty" set ""
bug293_refused "'/'" set "/"
# Passed before the fix too (`//*` matches no ordinary path): pins that stripping
# every trailing slash does not leave an empty root that matches everything.
bug293_refused "'//'" set "//"

# A relative TMPDIR names a different place in every working directory, so it is not
# a temp root: `TMPDIR=.` made `./*` the pattern, which matched any `./dir/` source.
mkdir -p "$NONTMP"
printf 'x\n' > "$NONTMP/inline-request.txt"
( TMPDIR=.; export TMPDIR; adlc_intake_cleanup "" "./.intake-guard-fixture/inline-request.txt" )
check "BUG-293 cleanup: non-temp dir refused with a relative TMPDIR" "0" \
  "$( [ -d "$NONTMP" ] && echo 0 || echo 1 )"
rm -rf "$NONTMP"

# The TMPDIR arm must still work. This root is under the repo, outside /tmp and
# /var/folders, so only the TMPDIR arm can admit a directory inside it.
TROOT="$FIXBASE/.intake-guard-tmproot"
bug293_removed() { # bug293_removed <label> <TMPDIR>
  mkdir -p "$TROOT/adlc-intake.fixture"
  printf 'x\n' > "$TROOT/adlc-intake.fixture/inline-request.txt"
  ( TMPDIR=$2; export TMPDIR
    adlc_intake_cleanup "" "$TROOT/adlc-intake.fixture/inline-request.txt" )
  check "BUG-293 cleanup: dir under TMPDIR removed, TMPDIR $1" "1" \
    "$( [ -d "$TROOT/adlc-intake.fixture" ] && echo 0 || echo 1 )"
}
bug293_removed "as given" "$TROOT"
bug293_removed "with a trailing slash" "$TROOT/"
# Left behind before the fix: only one trailing slash was stripped.
bug293_removed "with two trailing slashes" "$TROOT//"
# The temp root itself is never the directory removed.
printf 'x\n' > "$TROOT/inline-request.txt"
( TMPDIR=$TROOT; export TMPDIR; adlc_intake_cleanup "" "$TROOT/inline-request.txt" )
check "BUG-293 cleanup: TMPDIR itself is not removed" "0" \
  "$( [ -d "$TROOT" ] && echo 0 || echo 1 )"
rm -rf "$TROOT"

# With TMPDIR unset a materialized inline dir is still removed: mktemp puts it under
# /tmp or /var/folders, and those arms do not depend on TMPDIR.
check "BUG-293 cleanup: materialized inline dir removed with TMPDIR unset" "removed" \
  "$( unset TMPDIR
      adlc_intake_detect "$LONG" >/dev/null 2>&1
      _d=$(dirname "$ADLC_INTAKE_PATH")
      adlc_intake_cleanup "" "$ADLC_INTAKE_PATH"
      [ -d "$_d" ] && echo "left: $_d" || echo removed )"

# BUG-296: every case above names its directory plainly. The guard matched the TEXT
# of the parent directory against the temp roots, so a path that only reads as
# sitting under one was admitted: `<root>/../elsewhere`, or `<root>/link/sub` where
# `link` points out of the root. `rm -rf` then followed the path to where it really
# led. The guard now also resolves the parent and the root (`cd -P`, `pwd -P`) and
# removes the directory only when the resolved one is under the resolved root.
#
# Each case builds its own fixtures and sets its own TMPDIR, in a subshell. Three
# temp roots are used so every arm is reached on every platform:
#   * $TROOT, under the repo: only the TMPDIR arm can admit a path through it.
#   * $SANDBOX: a real temp dir, to hold symlinks that point out of it.
#   * $T296, made as /tmp/...: the /tmp arm. On macOS /tmp is a symlink to
#     /private/tmp, so this is also the case where the root itself resolves
#     elsewhere and must still be admitted.
# More `..` than any temp root is deep: the extra ones stay at `/`. One `..` is not
# enough on macOS, where `/tmp/..` is `/private`.
UP296=/../../../../../../../../../../../..
T296=$(mktemp -d /tmp/adlc-intake-test.XXXXXX)
bug296_fixture() {
  rm -rf "$NONTMP" "$TROOT"
  mkdir -p "$NONTMP/sub" "$TROOT/x" "$TROOT/home" "$TROOT/adlc-intake.fixture"
  printf 'x\n' > "$NONTMP/inline-request.txt"
  printf 'x\n' > "$NONTMP/sub/inline-request.txt"
  printf 'x\n' > "$TROOT/home/inline-request.txt"
  printf 'x\n' > "$TROOT/adlc-intake.fixture/inline-request.txt"
}
bug296_state() { [ -d "$1" ] && echo kept || echo removed; }

check "BUG-296 fixture: a temp dir made as /tmp/..." "0" "$( [ -d "$T296" ] && echo 0 || echo 1 )"

# --- `..` leaves the temp root -------------------------------------------------
bug296_fixture
( TMPDIR=$TROOT; export TMPDIR
  adlc_intake_cleanup "" "$TROOT/../.intake-guard-fixture/inline-request.txt" )
check "BUG-296 cleanup: '..' out of TMPDIR refused" "kept" "$(bug296_state "$NONTMP")"

bug296_fixture
( unset TMPDIR
  adlc_intake_cleanup "" "/tmp$UP296$FIXBASE/.intake-guard-fixture/inline-request.txt" )
check "BUG-296 cleanup: '..' out of /tmp refused" "kept" "$(bug296_state "$NONTMP")"

# Fails without the fix only where /var/folders exists (macOS). Elsewhere the path
# names nothing, and the case passes either way.
bug296_fixture
( unset TMPDIR
  adlc_intake_cleanup "" "/var/folders$UP296$FIXBASE/.intake-guard-fixture/inline-request.txt" )
check "BUG-296 cleanup: '..' out of /var/folders refused" "kept" "$(bug296_state "$NONTMP")"

# The `"$HOME"` refusal compared text too: `<root>/x/../home` is not the string $HOME.
bug296_fixture
( TMPDIR=$TROOT; HOME=$TROOT/home; export TMPDIR HOME
  adlc_intake_cleanup "" "$TROOT/x/../home/inline-request.txt" )
check "BUG-296 cleanup: HOME reached through '..' refused" "kept" "$(bug296_state "$TROOT/home")"

# --- a symlink leaves the temp root --------------------------------------------
# The link is a middle component, so `rm -rf` follows it. (A link that IS the parent
# was never followed: rm unlinks it. That case is pinned further down.)
bug296_fixture
ln -s "$NONTMP" "$SANDBOX/bug296-link"
( TMPDIR=$SANDBOX; export TMPDIR
  adlc_intake_cleanup "" "$SANDBOX/bug296-link/sub/inline-request.txt" )
check "BUG-296 cleanup: symlink out of TMPDIR refused" "kept" "$(bug296_state "$NONTMP/sub")"
rm -f "$SANDBOX/bug296-link"

bug296_fixture
ln -s "$NONTMP" "$T296/link"
( unset TMPDIR
  adlc_intake_cleanup "" "$T296/link/sub/inline-request.txt" )
check "BUG-296 cleanup: symlink out of /tmp refused" "kept" "$(bug296_state "$NONTMP/sub")"

# Passed before the fix too: pins that the target survives when the link is the
# parent directory itself.
( unset TMPDIR
  adlc_intake_cleanup "" "$T296/link/inline-request.txt" )
check "BUG-296 cleanup: target of a symlinked parent kept" "kept" "$(bug296_state "$NONTMP")"
rm -f "$T296/link"

# A TMPDIR that is a symlink to `/` is `/`, which BUG-293 refuses by its text.
bug296_fixture
ln -s / "$SANDBOX/bug296-rootlink"
( TMPDIR=$SANDBOX/bug296-rootlink; export TMPDIR
  adlc_intake_cleanup "" "$SANDBOX/bug296-rootlink$FIXBASE/.intake-guard-fixture/inline-request.txt" )
check "BUG-296 cleanup: TMPDIR that is a symlink to '/' refused" "kept" "$(bug296_state "$NONTMP")"
rm -f "$SANDBOX/bug296-rootlink"

# --- what must still be removed ------------------------------------------------
# These four passed before the fix and pin it from the other side: the resolved
# form of a temp root is admitted, so the rule is where a path leads, not how it is
# spelled.
bug296_fixture
ln -s "$TROOT" "$SANDBOX/bug296-troot"
( TMPDIR=$SANDBOX/bug296-troot; export TMPDIR
  adlc_intake_cleanup "" "$SANDBOX/bug296-troot/adlc-intake.fixture/inline-request.txt" )
check "BUG-296 cleanup: dir under a symlinked TMPDIR removed" "removed" \
  "$(bug296_state "$TROOT/adlc-intake.fixture")"
rm -f "$SANDBOX/bug296-troot"

mkdir -p "$T296/adlc-intake.fixture"
printf 'x\n' > "$T296/adlc-intake.fixture/inline-request.txt"
( unset TMPDIR
  adlc_intake_cleanup "" "$T296/adlc-intake.fixture/inline-request.txt" )
check "BUG-296 cleanup: dir under /tmp removed with TMPDIR unset" "removed" \
  "$(bug296_state "$T296/adlc-intake.fixture")"

bug296_fixture
( TMPDIR=$TROOT; export TMPDIR
  adlc_intake_cleanup "" "$TROOT/x/../adlc-intake.fixture/inline-request.txt" )
check "BUG-296 cleanup: '..' that stays inside TMPDIR removed" "removed" \
  "$(bug296_state "$TROOT/adlc-intake.fixture")"

# --- a `cd` the executor shell replaced (LESSON-717) ---------------------------
# The guard resolves a path by running `cd`, and the shell that runs a fence can
# hold a function of that name (a directory jumper, a snapshot of the user's
# profile). This one goes where it is told, except that it lands in a decoy under
# the temp root for the two parent directories the cases below pass in. The guard
# must not take the decoy for the directory it was given: it drops the function
# inside its own subshell, and it removes a resolved directory only when that is
# the same directory as the one named.
bug296_wrapped() { # bug296_wrapped <source path>
  ( TMPDIR=$TROOT; export TMPDIR
    cd() {
      for _to in "$@"; do :; done
      case "$_to" in
        */../*|*/adlc-intake.fixture) _to="$TROOT/decoy" ;;
      esac
      if [ -n "${ZSH_VERSION-}" ]; then builtin cd "$_to"; else command cd "$_to"; fi
    }
    adlc_intake_cleanup "" "$1" )
}
bug296_fixture
mkdir -p "$TROOT/decoy"
bug296_wrapped "$TROOT/../.intake-guard-fixture/inline-request.txt"
check "BUG-296 cleanup: a function over cd does not move the deletion" "kept" \
  "$(bug296_state "$TROOT/decoy")"
check "BUG-296 cleanup: '..' out of TMPDIR refused under a function over cd" "kept" \
  "$(bug296_state "$NONTMP")"
bug296_wrapped "$TROOT/adlc-intake.fixture/inline-request.txt"
check "BUG-296 cleanup: dir under TMPDIR removed under a function over cd" "removed" \
  "$(bug296_state "$TROOT/adlc-intake.fixture")"
check "BUG-296 cleanup: the decoy survives that removal" "kept" "$(bug296_state "$TROOT/decoy")"

# The resolved path is read through `$(...)`, which strips trailing newlines. A link
# whose target is named `real<newline>` would resolve to its sibling `real`, so the
# guard also requires the resolved directory to be the one that was named (`-ef`).
bug296_fixture
BUG296_NL='
'
mkdir -p "$TROOT/real" "$TROOT/real$BUG296_NL"
printf 'x\n' > "$TROOT/real$BUG296_NL/inline-request.txt"
ln -s "$TROOT/real$BUG296_NL" "$TROOT/nl-link"
( TMPDIR=$TROOT; export TMPDIR
  adlc_intake_cleanup "" "$TROOT/nl-link/inline-request.txt" )
check "BUG-296 cleanup: a resolved name cut at a newline does not remove its sibling" "kept" \
  "$(bug296_state "$TROOT/real")"

# The function is sourced into the caller's shell, and a caller can run `set -e`.
# Nothing in the guard may end that shell. Two things did in the first version of
# the fix: `unset -f` of a name that is no function returns 1 in zsh, and the
# resolution of a $HOME that cannot be entered was the last command of an && list.
bug296_fixture
check "BUG-296 cleanup: returns under set -e, and removes the dir" "removed returned" \
  "$( set -e; TMPDIR=$TROOT; export TMPDIR
      adlc_intake_cleanup "" "$TROOT/adlc-intake.fixture/inline-request.txt"
      echo "$(bug296_state "$TROOT/adlc-intake.fixture") returned" )"
bug296_fixture
check "BUG-296 cleanup: returns under set -e with a HOME that cannot be entered" "removed returned" \
  "$( set -e; TMPDIR=$TROOT; HOME=$TROOT/no-such-home; export TMPDIR HOME
      adlc_intake_cleanup "" "$TROOT/adlc-intake.fixture/inline-request.txt"
      echo "$(bug296_state "$TROOT/adlc-intake.fixture") returned" )"

# /spec calls cleanup twice on one inline source: the second call finds no parent.
check "BUG-296 cleanup: a parent that is gone is a quiet no-op" "rc=0 out=" \
  "$( TMPDIR=$TROOT; export TMPDIR
      _o=$(adlc_intake_cleanup "" "$TROOT/gone/inline-request.txt" 2>&1)
      echo "rc=$? out=$_o" )"
check "BUG-296 cleanup: the temp root survives a parent that is gone" "kept" "$(bug296_state "$TROOT")"

rm -rf "$NONTMP" "$TROOT"
[ -n "$T296" ] && rm -rf "$T296"
fi

# The real case: a materialized inline source IS removed, corpus and all.
adlc_intake_detect "$LONG"
REAL_SRC="$ADLC_INTAKE_PATH"
REAL_DIR=$(dirname "$REAL_SRC")
adlc_intake_segment "$REAL_SRC"
REAL_CORPUS="$ADLC_INTAKE_CORPUS"
adlc_intake_cleanup "$REAL_CORPUS" "$REAL_SRC"
check "cleanup: corpus removed" "1" "$( [ -f "$REAL_CORPUS" ] && echo 0 || echo 1 )"
check "cleanup: materialized inline dir removed" "1" "$( [ -d "$REAL_DIR" ] && echo 0 || echo 1 )"

# ===========================================================================
# 5. Credential redaction — all five patterns
# ===========================================================================
{
  echo "openai sk-abcdefghij0123456789XYZlmnop"
  echo "aws AKIAABCDEFGHIJKLMNOP"
  echo "github ghp_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  echo "header Bearer abcdefghijklmnopqrstuvwxyz012345"
  echo "MOONSHOT_API_KEY=supersecretvalue"
  echo "SERVICE_TOKEN: tok_abcdefghijklmnop"
  echo "keep this ordinary line"
} > "$SANDBOX/creds.txt"

adlc_intake_redact "$SANDBOX/creds.txt"
check "redact rc" "0" "$?"
RED=$(cat "$SANDBOX/creds.txt")
absent "redact sk- key"        "sk-abcdefghij"    "$RED"
absent "redact AKIA key"       "AKIAABCDEFGH"     "$RED"
absent "redact ghp_ token"     "ghp_aaaaaaaa"     "$RED"
absent "redact Bearer token"   "abcdefghijklmnop" "$RED"
absent "redact _API_KEY assign" "supersecretvalue" "$RED"
absent "redact _TOKEN assign"  "tok_abcdefghijklmnop" "$RED"
contains "redact preserves ordinary text" "keep this ordinary line" "$RED"
check "redact removes the .bak file" "" "$(ls "$SANDBOX/creds.txt.bak" 2>/dev/null)"

adlc_intake_redact "$SANDBOX/nope.txt" >/dev/null 2>&1
check "redact rejects unwritable path" "2" "$?"

# BUG-295: the name before _API_KEY or _TOKEN is read for 64 characters, so the arm no
# longer re-reads a long line from every start. A real name still goes whole. A longer
# one keeps its head and loses its value, which is the part that matters.
N64=$(printf '%064d' 0 | tr 0 A)
N70=$(printf '%070d' 0 | tr 0 A)
{
  echo "${N64}_API_KEY=supersecretvalue tail"
  echo "${N70}_TOKEN: tok_abcdefghijklmnop tail"
  echo "export ACTIONS_ID_TOKEN_REQUEST_TOKEN=tok_abcdefghijklmnop next"
  echo "fooBAR_TOKEN=tok_abcdefghijklmnop"
} > "$SANDBOX/bound.txt"
adlc_intake_redact "$SANDBOX/bound.txt"
check "BUG-295 redact rc" "0" "$?"
check "BUG-295 redact: a 64-character name goes whole" "[REDACTED] tail" "$(sed -n 1p "$SANDBOX/bound.txt")"
check "BUG-295 redact: a 70-character name keeps six characters and loses its value" "AAAAAA[REDACTED] tail" "$(sed -n 2p "$SANDBOX/bound.txt")"
check "BUG-295 redact: a real name is redacted as before" "export [REDACTED] next" "$(sed -n 3p "$SANDBOX/bound.txt")"
check "BUG-295 redact: a name inside a word is redacted as before" "foo[REDACTED]" "$(sed -n 4p "$SANDBOX/bound.txt")"

# ===========================================================================
# 6. Template-derived gap sections
# ===========================================================================
SECTIONS=$(adlc_intake_sections)
check "sections rc" "0" "$?"
for want in "System Model" "Business Rules" "Acceptance Criteria" "External Dependencies" "Out of Scope"; do
  contains "sections include '$want'" "$want" "$SECTIONS"
done
# Excluded because they are OUTPUTS of intake, not inputs to it. Provenance and
# Retrieved Context genuinely appear as '## ' headings in the template's guidance
# comments, so these exclusions are load-bearing, not defensive.
for skip in "Description" "Assumptions" "Open Questions" "Retrieved Context" "Provenance" "Innovation Brief"; do
  absent "sections exclude '$skip'" "$skip" "$SECTIONS"
done
check "sections count" "5" "$(printf '%s\n' "$SECTIONS" | grep -c .)"

# ===========================================================================
# 7. AC-7 citation-validation regexes
#
# COUPLING NOTE: these regexes are specified in spec/references/intake-source-read.md
# (/spec Step 1.4 step 3, item 5 "Citation post-validation"), not in this partial —
# the validation is Claude's to perform on delegate output. They are asserted here
# so that a future divergence between the documented regex and a tested one is
# visible rather than silent. If that companion's regexes change, change these too.
# ===========================================================================
req_ok()    { printf '%s' "$1" | grep -qE '^REQ-[0-9]{3,6}$'; }
lesson_ok() { printf '%s' "$1" | grep -qE '^LESSON-[0-9]{3,6}$'; }
# Path check: charset AND no '..' anywhere (the charset permits '.', so '..' would
# otherwise slip through as parent-directory traversal).
path_ok() {
  printf '%s' "$1" | grep -qE '^[A-Za-z0-9_./-]+$' || return 1
  case "$1" in *..*) return 1 ;; esac
  return 0
}

req_ok "REQ-594";     check "AC-7 REQ-594 accepted" "0" "$?"
req_ok "REQ-999999";  check "AC-7 REQ-999999 charset-valid (dropped later by ls)" "0" "$?"
req_ok "REQ-9999999"; check "AC-7 REQ-9999999 rejected (7 digits)" "1" "$?"
req_ok "REQ-1";       check "AC-7 REQ-1 rejected (too few digits)" "1" "$?"
req_ok "REQ-594; rm -rf /"; check "AC-7 REQ with shell metachars rejected" "1" "$?"
lesson_ok "LESSON-013";   check "AC-7 LESSON-013 accepted" "0" "$?"
lesson_ok "LESSON-abc";   check "AC-7 LESSON-abc rejected" "1" "$?"

path_ok "partials/intake.sh";        check "AC-7 ordinary path accepted" "0" "$?"
path_ok "../../etc/passwd";          check "AC-7 traversal path rejected" "1" "$?"
path_ok "partials/../../../etc/pw";  check "AC-7 embedded traversal rejected" "1" "$?"
path_ok "spec/..SKILL.md";           check "AC-7 adjacent '..' rejected" "1" "$?"
path_ok 'partials/x;rm -rf /';       check "AC-7 metachar path rejected" "1" "$?"
path_ok 'partials/$(whoami).sh';     check "AC-7 command-substitution path rejected" "1" "$?"

# A REQ id that is charset-valid but does not exist must still be dropped by the
# existence check the SKILL.md pairs with the regex. That pairing is the actual
# AC-7 defense; the regex alone is necessary but not sufficient.
check "AC-7 REQ-999999 has no spec dir" "" "$(ls -d "$ROOT"/.adlc/specs/REQ-999999-* 2>/dev/null)"

# ===========================================================================
# 8. AC-9 segment-omission reconciliation
#
# Simulates a delegate response that returned S01 and S03 but silently dropped S02
# — the exact failure adversary finding F5 named. Reconciliation must notice.
# ===========================================================================
mkfixture "$SANDBOX/recon.txt" 450 "line"
adlc_intake_detect "$SANDBOX/recon.txt"
adlc_intake_segment "$ADLC_INTAKE_PATH"
EXPECTED="$ADLC_INTAKE_SEGMENTS"
TOTAL="$ADLC_INTAKE_LINES"
rm -f "$ADLC_INTAKE_CORPUS"

cat > "$SANDBOX/response.txt" <<'RESPONSE'
<segment id="S01">covered the opening</segment>
<segment id="S03">covered the tail</segment>
<distilled>a feature request</distilled>
RESPONSE

RETURNED=$(grep -o '<segment id="S[0-9][0-9]"' "$SANDBOX/response.txt" | grep -c .)
check "AC-9 expected segment count" "3" "$EXPECTED"
check "AC-9 delegate returned fewer" "2" "$RETURNED"

MISSING=""
_n=1
while [ "$_n" -le "$EXPECTED" ]; do
  _lbl=$(printf 'S%02d' "$_n")
  if ! grep -q "<segment id=\"$_lbl\"" "$SANDBOX/response.txt"; then
    MISSING="$MISSING $_lbl"
  fi
  _n=$((_n + 1))
done
check "AC-9 reconciliation identifies the omitted segment" " S02" "$MISSING"

# And the omitted segment must be recoverable by direct read at its range.
set -- $(adlc_intake_range 2 "$TOTAL")
check "AC-9 omitted segment recovered by direct read" "line 201" \
  "$(sed -n "${1},${2}p" "$SANDBOX/recon.txt" | head -1)"

# ===========================================================================
# 9. AC-6 second half — the disabled path degrades, it does not fail closed
# ===========================================================================
# The gate answers "no binary" (2) before it reads the veto, so the disabled path is
# only reachable with an adlc-read to find. A stub on PATH stands in for it, so the
# case does not depend on whether this machine installed delegation: the stub is
# never run, because the veto returns before any probe. HOME is a sandbox, so a
# real ~/bin/adlc-read cannot answer either.
# The checks run in a subshell; its FAILS is a copy, so the subshell exits with the
# number it added and the parent adds that back. Without that, a FAIL printed in
# here was lost and the file still reported ALL PASS.
mkdir -p "$SANDBOX/ac6-bin" "$SANDBOX/ac6-home"
printf '#!/bin/sh\necho "adlc-read stub: must not run" >&2\nexit 1\n' > "$SANDBOX/ac6-bin/adlc-read"
chmod +x "$SANDBOX/ac6-bin/adlc-read"
. "$PARTIALS/delegate-gate.sh"
_ac6_before=$FAILS
( export ADLC_DISABLE_DELEGATE=1
  PATH="$SANDBOX/ac6-bin:$PATH"; export PATH
  HOME="$SANDBOX/ac6-home"; export HOME
  adlc_delegate_gate_check 2>"$SANDBOX/ac6.err"; g=$?
  check "AC-6 ADLC_DISABLE_DELEGATE=1 -> gate=1 (disabled)" "1" "$g"
  check "AC-6 disabled reason recorded" "disabled-via-env" "$ADLC_DELEGATE_GATE_REASON"
  check "AC-6 the adlc-read stub was never run" "0" "$(grep -c 'must not run' "$SANDBOX/ac6.err")"
  exit $((FAILS - _ac6_before))
) || FAILS=$((FAILS + $?))

# With delegation disabled the intake functions must still work end to end —
# the source is read directly and the spec is still produced.
( export ADLC_DISABLE_DELEGATE=1
  adlc_intake_detect "$SANDBOX/recon.txt" || exit 1
  adlc_intake_segment "$ADLC_INTAKE_PATH" || exit 1
  [ "$ADLC_INTAKE_SEGMENTS" -eq 3 ] || exit 1
  adlc_intake_sections >/dev/null || exit 1
  rm -f "$ADLC_INTAKE_CORPUS"
)
check "AC-6 intake still operates with delegation disabled" "0" "$?"

# ===========================================================================
echo
if [ "$FAILS" -eq 0 ]; then
  echo "intake.test.sh: ALL PASS"
  exit 0
fi
echo "intake.test.sh: $FAILS FAILURE(S)"
exit 1
