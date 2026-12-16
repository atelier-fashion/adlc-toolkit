#!/bin/sh
# partials/tests/tests-diff.test.sh — REQ-743: the `adlc_tests` wrapper end to end.
#
# tools/adlc/tests/test_test_baseline_*.py cover every rule of the engine. This harness
# proves the shell half under every shell run.sh drives: that `adlc_tests` runs the
# engine at ToolkitRoot, passes each verdict and exit code through unchanged, and turns
# every run that breaks the contract into an error, never a pass. Every case asserts on
# the verdict line, not on the exit status alone (LESSON-754).
#
#   exit_codes_pass_through (BR-3, benign) — a stub engine's pass/0, fail/1, unjudged/3,
#                           gate pass/0, back-to-Step-C/1, test-failures/3, select/0 and
#                           error/2 reach the caller with the same first line and code
#   contract_breaks_are_errors — an exit outside the contract, a verdict that does not
#                           match its code or its verb, and empty output -> error, rc 2
#   engine_is_toolkit_root_copy (BR-1, benign) — the engine run is ToolkitRoot's, even
#                           with an engine planted in the current directory
#   wrapper_errors — a bad verb, a relative ADLC_TOOLKIT_ROOT, a missing engine -> error, rc 2
#   real_engine_select (benign) — the real engine in this checkout, on a fixture repo

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PARTIALS=$(CDPATH= cd -- "$HERE/.." && pwd)
TOOLKIT=$(CDPATH= cd -- "$PARTIALS/.." && pwd)
SUT=${ADLC_TEST_SHELL:-/bin/sh}

FAILS=0
CASES=0
pass() { echo "PASS: $1"; CASES=$((CASES + 1)); }
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); CASES=$((CASES + 1)); }
check() { # check <desc> <expected> <actual>
  if [ "$2" = "$3" ]; then pass "$1 (= $3)"; else fail "$1 (expected '$2', got '$3')"; fi
}
first() { printf '%s\n' "$1" | sed -n 1p; }

SANDBOX=$(mktemp -d "${TMPDIR:-/tmp}/adlc-testsdiff.XXXXXX") || { echo "tests-diff.test.sh: mktemp failed" >&2; exit 1; }
[ -n "$SANDBOX" ] && [ -d "$SANDBOX" ] || { echo "tests-diff.test.sh: sandbox path invalid" >&2; exit 1; }
trap 'rm -rf "$SANDBOX"' EXIT INT TERM
mkdir -p "$SANDBOX/home"
HOME="$SANDBOX/home"; export HOME
unset ADLC_TOOLKIT_ROOT CLAUDE_PLUGIN_ROOT GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE

. "$PARTIALS/forge.sh"
. "$PARTIALS/tests-diff.sh"

# mkstub <name> <stdout text> <exit code> — a ToolkitRoot whose engine prints and exits.
mkstub() {
  mkdir -p "$SANDBOX/stubs/$1/tools/adlc"
  printf 'import sys\nsys.stdout.write(%s)\nsys.exit(%s)\n' "$2" "$3" > "$SANDBOX/stubs/$1/tools/adlc/test_baseline.py"
}
# run_stub <name> <verb> — run the wrapper against stub <name>; sets out and rc.
run_stub() {
  out=$(ADLC_TOOLKIT_ROOT="$SANDBOX/stubs/$1" adlc_tests "$2" --base refs/heads/main); rc=$?
}

# --- exit_codes_pass_through (BR-3, benign) ---------------------------------
for row in \
  'diff|0|tests-diff: pass' 'diff|1|tests-diff: fail' 'diff|3|tests-diff: unjudged' \
  'diff|2|tests-diff: error' 'gate|0|tests-gate: pass' \
  'gate|1|tests-gate: back to Step C (failure 1 of 2)' \
  'gate|3|tests-gate: test failures — the gate failed 3 times' \
  'select|0|tests-select: targeted' 'select|0|tests-select: whole' 'gate|2|tests-gate: error'; do
  verb=${row%%|*}; rest=${row#*|}; code=${rest%%|*}; head=${rest#*|}
  name="ok_${verb}_$code"
  mkstub "$name" "'$head\\nsuite x: ran=1\\n'" "$code"
  run_stub "$name" "$verb"
  check "exit_codes_pass_through: $verb rc $code keeps its code" "$code" "$rc"
  check "exit_codes_pass_through: $verb rc $code keeps its verdict" "$head" "$(first "$out")"
  check "exit_codes_pass_through: $verb rc $code keeps the lines below" "suite x: ran=1" "$(printf '%s\n' "$out" | sed -n 2p)"
done

# --- contract_breaks_are_errors ----------------------------------------------
for row in \
  'diff|5|tests-diff: pass' 'diff|0|tests-diff: fail' 'diff|1|tests-gate: pass' \
  'gate|1|tests-gate: pass' 'gate|3|tests-diff: unjudged' 'select|1|tests-select: whole' \
  'diff|0|'; do
  verb=${row%%|*}; rest=${row#*|}; code=${rest%%|*}; head=${rest#*|}
  name="bad_${verb}_${code}_$(printf '%s' "$head" | tr -c 'a-z' '_')"
  mkstub "$name" "'$head\\n'" "$code"
  run_stub "$name" "$verb"
  check "contract_breaks_are_errors: $verb rc $code '$head' -> rc 2" 2 "$rc"
  check "contract_breaks_are_errors: $verb rc $code '$head' -> error verdict" "tests-$verb: error" "$(first "$out")"
done

# --- engine_is_toolkit_root_copy (BR-1, benign) -------------------------------
mkstub installed "'tests-diff: pass\\ninstalled engine\\n'" 0
mkdir -p "$SANDBOX/tree/tools/adlc" "$SANDBOX/tree/.adlc/partials"
printf 'import sys\nsys.stdout.write("tests-diff: pass\\nplanted engine\\n")\n' > "$SANDBOX/tree/tools/adlc/test_baseline.py"
printf '_adlc_forge_python() { echo /bin/false; }\n' > "$SANDBOX/tree/.adlc/partials/forge.sh"
out=$(cd "$SANDBOX/tree" && ADLC_TOOLKIT_ROOT="$SANDBOX/stubs/installed" adlc_tests diff --base refs/heads/main); rc=$?
check "engine_is_toolkit_root_copy: rc" 0 "$rc"
check "engine_is_toolkit_root_copy: the installed engine ran" "installed engine" "$(printf '%s\n' "$out" | sed -n 2p)"

# --- wrapper_errors ------------------------------------------------------------
out=$(adlc_tests bogus); rc=$?
check "wrapper_errors: bad verb rc" 2 "$rc"
check "wrapper_errors: bad verb verdict" "tests-diff: error" "$(first "$out")"
out=$(ADLC_TOOLKIT_ROOT=relative/root adlc_tests diff --base refs/heads/main); rc=$?
check "wrapper_errors: relative ADLC_TOOLKIT_ROOT rc" 2 "$rc"
check "wrapper_errors: relative ADLC_TOOLKIT_ROOT verdict" "tests-diff: error" "$(first "$out")"
out=$(ADLC_TOOLKIT_ROOT="$SANDBOX/nowhere" adlc_tests gate --base refs/heads/main 2>/dev/null); rc=$?
check "wrapper_errors: missing engine rc" 2 "$rc"
check "wrapper_errors: missing engine verdict" "tests-gate: error" "$(first "$out")"

# --- real_engine_select (benign) -----------------------------------------------
if command -v git >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  R="$SANDBOX/repo"
  mkdir -p "$R/pkg/tests"
  git -C "$R" init -q -b main . && git -C "$R" config user.email t@example.invalid && git -C "$R" config user.name t
  printf 'A = 1\n' > "$R/pkg/mod_a.py"
  printf 'def test_a():\n    pass\n' > "$R/pkg/tests/test_mod_a.py"
  git -C "$R" add -A && git -C "$R" commit -q -m base && git -C "$R" checkout -q -b feat
  printf 'A = 2\n' > "$R/pkg/mod_a.py"
  out=$(ADLC_TOOLKIT_ROOT="$TOOLKIT" ADLC_HOME="$SANDBOX/adlc-home" adlc_tests select --root "$R" --base refs/heads/main); rc=$?
  check "real_engine_select: rc" 0 "$rc"
  check "real_engine_select: verdict" "tests-select: targeted" "$(first "$out")"
  check "real_engine_select: the named test is selected" "suite pkg (pytest): pkg/tests/test_mod_a.py" "$(printf '%s\n' "$out" | sed -n 3p)"
else
  pass "real_engine_select: skipped (no git or python3)"
fi

if [ "$CASES" -eq 0 ]; then
  echo "tests-diff.test.sh: no cases ran" >&2
  exit 1
fi
if [ "$FAILS" -ne 0 ]; then
  echo "tests-diff.test.sh: $FAILS of $CASES checks FAILED ($SUT)"
  exit 1
fi
echo "tests-diff.test.sh: ALL CASES PASS ($SUT)"
