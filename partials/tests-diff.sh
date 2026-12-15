# partials/tests-diff.sh — the test baseline and targeted selection, for /proceed's
# fences and task-implementer (REQ-743; the engine is tools/adlc/test_baseline.py).
#
# Source this partial, then call adlc_tests WITHIN THE SAME fenced block, after the
# fence's ToolkitRoot root line (conventions.md "Bash in skills"):
#   if [ -f .adlc/partials/tests-diff.sh ]; then . .adlc/partials/tests-diff.sh; else . "$ADLC_TOOLKIT_ROOT/partials/tests-diff.sh"; fi
#   adlc_tests diff --root '<worktree>' --base 'refs/remotes/origin/<integrationBranch>'; rc=$?
#
# Contract — adlc_tests <select|diff|gate> [args...] (full text: partials/tests-diff.md):
#   select  `tests-select: targeted|whole`, the base, one `suite …` line per suite; rc 0.
#   diff    `tests-diff: pass` rc 0 | `tests-diff: fail` rc 1 (a new failure or a suite
#           that ran zero tests) | `tests-diff: unjudged` rc 3 (no baseline, and a test
#           failed: never 0, never 1).
#   gate    `tests-gate: pass` rc 0 | `tests-gate: back to Step C …` rc 1 |
#           `tests-gate: test failures …` rc 3 (the operator, or `blocked` under /sprint).
#   Every verb: `tests-<verb>: error`, then one reason line, rc 2. An error is never a pass.
# The wrapper adds no line and swallows no stderr. When the engine's exit code is one the
# verb's contract has and its first line is a verdict that code means, stdout and the code
# pass through unchanged; anything else becomes the two-line error contract and rc 2.
#
# The engine is ALWAYS the installed toolkit's, <ToolkitRoot>/tools/adlc/test_baseline.py,
# never a copy in the tree under check, which could judge itself (BR-1, LESSON-718); the
# engine also refuses a --root that contains it. forge.sh, for `_adlc_forge_python`, comes
# from ToolkitRoot only, never from `.adlc/partials/` in the current directory.
#
# POSIX only, dash-clean: prefixed globals (no `local`), no arrays, no `case` inside `$( )`.

if ! command -v _adlc_forge_python >/dev/null 2>&1 && [ -n "${ADLC_TOOLKIT_ROOT:-}${HOME+x}" ]; then
  adlc_tst_forge="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/partials/forge.sh"
  if [ -f "$adlc_tst_forge" ]; then . "$adlc_tst_forge"; fi
fi

# _adlc_tests_error <verb> <detail> — the two-line error contract on stdout.
_adlc_tests_error() {
  printf 'tests-%s: error\n%s\n' "$1" "$2"
}

adlc_tests() {
  adlc_tst_verb=${1-}
  case "$adlc_tst_verb" in
    select | diff | gate) ;;
    *)
      echo "adlc_tests: usage: adlc_tests <select|diff|gate> [args...]" >&2
      _adlc_tests_error diff 'usage: adlc_tests <select|diff|gate> [args...]'
      return 2
      ;;
  esac
  if [ -z "${ADLC_TOOLKIT_ROOT:-}" ]; then
    case "${HOME:-}" in
      /*) ;;
      *)
        _adlc_tests_error "$adlc_tst_verb" 'HOME is not an absolute path'
        return 2
        ;;
    esac
  fi
  adlc_tst_script="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/tools/adlc/test_baseline.py"
  case "$adlc_tst_script" in
    /*) ;;
    *)
      _adlc_tests_error "$adlc_tst_verb" 'ADLC_TOOLKIT_ROOT is not an absolute path'
      return 2
      ;;
  esac
  if [ ! -f "$adlc_tst_script" ]; then
    echo "adlc_tests: test_baseline.py not found in the installed toolkit — it predates REQ-743 or is not installed (symlink route: git pull the clone; plugin route: claude plugin install adlc@adlc-toolkit)" >&2
    _adlc_tests_error "$adlc_tst_verb" 'test_baseline.py not found in the installed toolkit'
    return 2
  fi
  if ! command -v _adlc_forge_python >/dev/null 2>&1; then
    _adlc_tests_error "$adlc_tst_verb" 'interpreter resolver _adlc_forge_python is not defined'
    return 2
  fi
  adlc_tst_py=$(_adlc_forge_python)
  if [ -z "$adlc_tst_py" ]; then
    _adlc_tests_error "$adlc_tst_verb" 'interpreter resolver _adlc_forge_python printed nothing'
    return 2
  fi
  # `command` so a function named python3 cannot intercept; `-E` so PYTHONPATH (which
  # may name the tree under check) cannot shadow a standard-library module.
  adlc_tst_out=$(command "$adlc_tst_py" -E "$adlc_tst_script" "$@")
  adlc_tst_rc=$?
  adlc_tst_nl='
'
  adlc_tst_head=${adlc_tst_out%%"$adlc_tst_nl"*}
  adlc_tst_ok=0
  case "$adlc_tst_verb:$adlc_tst_rc:$adlc_tst_head" in
    'select:0:tests-select: targeted' | 'select:0:tests-select: whole') adlc_tst_ok=1 ;;
    'diff:0:tests-diff: pass' | 'diff:1:tests-diff: fail' | 'diff:3:tests-diff: unjudged') adlc_tst_ok=1 ;;
    'gate:0:tests-gate: pass') adlc_tst_ok=1 ;;
    'gate:1:tests-gate: back to Step C'*) adlc_tst_ok=1 ;;
    'gate:3:tests-gate: test failures'*) adlc_tst_ok=1 ;;
    "$adlc_tst_verb:2:tests-$adlc_tst_verb: error") adlc_tst_ok=1 ;;
  esac
  if [ "$adlc_tst_ok" != 1 ]; then
    _adlc_tests_error "$adlc_tst_verb" "test_baseline.py exited $adlc_tst_rc without a verdict that code means"
    return 2
  fi
  printf '%s\n' "$adlc_tst_out"
  return "$adlc_tst_rc"
}
