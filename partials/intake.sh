#!/bin/sh
# partials/intake.sh — unstructured-source intake helpers for /spec Step 1.4 (REQ-594).
#
# SOURCED, not executed — call sites source this and then call the functions in the
# SAME fenced block, because SKILL.md fenced blocks do not share shell state across
# steps (conventions.md "Bash in skills"; enforced by tools/lint-skills's
# cross-fence-fn check). This is REQ-594 BR-10.
#
# Functions:
#   adlc_intake_detect <args>...  BR-1 trigger check.
#                                 0 = run intake, 1 = ordinary request, skip.
#                                 Exports ADLC_INTAKE_KIND / _PATH / _REASON /
#                                 _INLINE. An inline (pasted) source is written to
#                                 a temp file so _PATH is ALWAYS a real file on the
#                                 intake path; _INLINE=1 marks that case.
#   adlc_intake_segment <path>    Build the delimited, budget-checked corpus.
#                                 0 = ok, 2 = unreadable, 3 = over budget (refusal).
#                                 Exports ADLC_INTAKE_SEGMENTS / _LINES / _CORPUS /
#                                 _SOURCE.
#   adlc_intake_range <n> <total> Print "<start> <end>" for segment n of a <total>-line
#                                 source, so a segment the delegate omitted can be read
#                                 directly from the ORIGINAL source by line offset
#                                 (BR-12). Stateless by design — see its own comment.
#   adlc_intake_redact <path>     Apply the 5-pattern credential chain in place.
#   adlc_intake_sections          Print the gap-checklist section list, derived from
#                                 the requirement template (never hardcoded).
#
# Everything the functions communicate travels through EXPORTED ADLC_INTAKE_* vars,
# never through bare shell variables: tools/lint-skills's cross-fence-var check flags
# a non-exported var assigned in one fence and read in another, and an exported var is
# the sanctioned way to cross that boundary.
#
# POSIX sh only, and must pass under BOTH bash and zsh (partials/tests/run.sh):
#   * no `local` (underscore-prefixed _ai_* globals stand in, as in
#     partials/emit-step-telemetry.sh's _aest_* convention)
#   * no `[[`, no arrays, no `function` keyword, no GNU-only flags
#   * no `\b` in `grep -E` — BSD grep silently fails on it (LESSON-013). Whole-line
#     fixed-string matching uses `grep -vxF` instead.
#   * no variable named `status` — reserved in zsh (LESSON-329)
#   * no unquoted word-splitting for path lists — zsh does not word-split (LESSON-335)
#   * temp files via `mktemp` templates, never a predictable path (LESSON-008)
#
# Sourcing emits nothing on stdout or stderr.

# --- Constants (REQ-594 ADR-3) -------------------------------------------------
# 200 lines/segment mirrors REQ-423's `tail -n 200` bound — the toolkit's established
# unit for "one readable chunk". 40 segments = 8000 lines covers a three-hour meeting
# transcript (roughly 3000-6000 lines, the worst case adversary finding F5 named) while
# still refusing genuinely unbounded input.
#
# Deliberately fixed constants, not env/config knobs: ADR-7 defers configurability
# until real sources have been run through intake, and a hidden env override would be
# exactly the undocumented config surface that decision declined to add.
ADLC_INTAKE_SEGMENT_LINES=200
ADLC_INTAKE_MAX_SEGMENTS=40
# BR-1(c). Hardcoded per ADR-7; the requirement's own Assumptions section argues both
# misclassification directions are tolerable.
ADLC_INTAKE_LINE_TRIGGER=25
export ADLC_INTAKE_SEGMENT_LINES ADLC_INTAKE_MAX_SEGMENTS ADLC_INTAKE_LINE_TRIGGER

# --- Kind classification (internal) --------------------------------------------
# Sets ADLC_INTAKE_KIND to transcript | notes | ticket | prose. Filename signals win
# over content signals: a file someone named "standup-transcript.txt" is a transcript
# even if it does not happen to carry timestamps.
_adlc_intake_kind() {
    _ai_name=""
    if [ -n "$ADLC_INTAKE_PATH" ]; then
        _ai_name=$(basename "$ADLC_INTAKE_PATH" | tr '[:upper:]' '[:lower:]')
    fi

    case "$_ai_name" in
        *transcript*)            ADLC_INTAKE_KIND="transcript"; return 0 ;;
        *ticket*|*issue*|*jira*) ADLC_INTAKE_KIND="ticket";      return 0 ;;
        *notes*|*meeting*)       ADLC_INTAKE_KIND="notes";       return 0 ;;
    esac

    if [ -n "$ADLC_INTAKE_PATH" ] && [ -r "$ADLC_INTAKE_PATH" ]; then
        # Leading clock times ("09:15", "[1:03]") are the strongest transcript tell.
        _ai_ts=$(grep -cE '^[[:space:]]*\[?[0-9]{1,2}:[0-9]{2}' "$ADLC_INTAKE_PATH" 2>/dev/null)
        [ -n "$_ai_ts" ] || _ai_ts=0
        # "Speaker:" turn markers are the second.
        _ai_sp=$(grep -cE '^[[:space:]]*[A-Z][A-Za-z. ]{1,30}:[[:space:]]' "$ADLC_INTAKE_PATH" 2>/dev/null)
        [ -n "$_ai_sp" ] || _ai_sp=0
        if [ "$_ai_ts" -ge 3 ] || [ "$_ai_sp" -ge 5 ]; then
            ADLC_INTAKE_KIND="transcript"
            return 0
        fi
        _ai_bul=$(grep -cE '^[[:space:]]*[-*+][[:space:]]' "$ADLC_INTAKE_PATH" 2>/dev/null)
        [ -n "$_ai_bul" ] || _ai_bul=0
        if [ "$_ai_bul" -ge 5 ]; then
            ADLC_INTAKE_KIND="notes"
            return 0
        fi
    fi

    ADLC_INTAKE_KIND="prose"
    return 0
}

# --- BR-1: trigger detection ----------------------------------------------------
# Intake activates on ANY of: (a) an explicit --intake flag, (b) the argument
# resolving to a readable file path, (c) the argument exceeding 25 lines.
#
# An ordinary one-line feature request trips none of the three, so /spec behaves
# exactly as it does today: no intake step, no gap list, no Provenance section, no
# stderr line (AC-1). That is the whole point of gating here rather than always
# running intake and hoping it no-ops.
adlc_intake_detect() {
    ADLC_INTAKE_KIND=""
    ADLC_INTAKE_PATH=""
    ADLC_INTAKE_REASON=""
    export ADLC_INTAKE_KIND ADLC_INTAKE_PATH ADLC_INTAKE_REASON

    _ai_raw="$*"

    # (a) explicit flag, in either `--intake <path>` or `--intake=<path>` form
    _ai_flag=0
    case " $_ai_raw " in
        *" --intake "*|*" --intake="*) _ai_flag=1 ;;
    esac

    # The source is whatever remains once the flag itself is stripped.
    _ai_body=$(printf '%s\n' "$_ai_raw" \
        | sed -e 's/--intake=/ /g' -e 's/--intake//g' \
        | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')

    _ai_lines=$(printf '%s\n' "$_ai_raw" | wc -l | tr -d ' ')
    [ -n "$_ai_lines" ] || _ai_lines=0

    # (b) a readable file path. Checked even when the flag is absent, since a bare
    # path argument is itself a trigger.
    if [ -n "$_ai_body" ] && [ -f "$_ai_body" ] && [ -r "$_ai_body" ]; then
        ADLC_INTAKE_PATH="$_ai_body"
    fi

    if [ "$_ai_flag" -eq 1 ]; then
        ADLC_INTAKE_REASON="flag"
    elif [ -n "$ADLC_INTAKE_PATH" ]; then
        ADLC_INTAKE_REASON="path"
    elif [ "$_ai_lines" -gt "$ADLC_INTAKE_LINE_TRIGGER" ]; then
        ADLC_INTAKE_REASON="lines"
    else
        return 1
    fi

    # Materialize an INLINE source to a file.
    #
    # Two of BR-1's three triggers hand us a path; the third — input over 25 lines
    # pasted directly — does not. Everything downstream (segmentation, the budget
    # check, the delegated read, direct re-reads during reconciliation) is
    # file-based, so without this the entire trigger-(c) path dies at
    # "source not readable" and BR-1(c) is dead on arrival.
    #
    # The file is named `inline-request.txt` inside a private temp dir rather than
    # given a mktemp-random basename, because that basename is what BR-7 puts in the
    # corpus header — `<source name="inline-request.txt">` is meaningful to a reader,
    # `adlc-intake.XXXXXX.k3f9Qm` is noise.
    if [ -z "$ADLC_INTAKE_PATH" ]; then
        _ai_dir=$(mktemp -d -t adlc-intake.XXXXXX) || {
            echo "adlc_intake_detect: could not create a temp dir for the inline source" >&2
            return 1
        }
        ADLC_INTAKE_PATH="$_ai_dir/inline-request.txt"
        printf '%s\n' "$_ai_raw" > "$ADLC_INTAKE_PATH"
        ADLC_INTAKE_INLINE=1
    else
        ADLC_INTAKE_INLINE=0
    fi
    export ADLC_INTAKE_INLINE

    _adlc_intake_kind
    return 0
}

# --- BR-12: segmentation, budget enforcement, corpus construction ---------------
# Splits the source into ordered, labelled segments and writes the delimited corpus
# that gets handed to the delegate. Requiring one block per segment in the response,
# and reconciling what comes back against this list, is what makes a partial summary
# detectable — without it a truncated read yields zero gaps precisely because the
# unread remainder is invisible, and BR-11's benign path would certify it.
#
# BR-7: only the BASENAME of the source is embedded in the corpus. Full local paths
# stay on the machine.
adlc_intake_segment() {
    ADLC_INTAKE_SEGMENTS=0
    ADLC_INTAKE_LINES=0
    ADLC_INTAKE_CORPUS=""
    ADLC_INTAKE_SOURCE=""
    export ADLC_INTAKE_SEGMENTS ADLC_INTAKE_LINES ADLC_INTAKE_CORPUS ADLC_INTAKE_SOURCE

    _ai_src="$1"
    if [ -z "$_ai_src" ] || [ ! -f "$_ai_src" ] || [ ! -r "$_ai_src" ]; then
        echo "adlc_intake_segment: source not readable: ${_ai_src:-<empty>}" >&2
        return 2
    fi
    ADLC_INTAKE_SOURCE="$_ai_src"

    _ai_total=$(wc -l < "$_ai_src" | tr -d ' ')
    [ -n "$_ai_total" ] || _ai_total=0
    # wc -l counts newlines, so a final line with no trailing newline is uncounted.
    # Add it back: undercounting here would silently drop the tail of the source,
    # which is the exact class of invisible loss intake exists to prevent.
    if [ -s "$_ai_src" ]; then
        _ai_nl=$(tail -c 1 "$_ai_src" | wc -l | tr -d ' ')
        [ -n "$_ai_nl" ] || _ai_nl=0
        if [ "$_ai_nl" -eq 0 ]; then
            _ai_total=$((_ai_total + 1))
        fi
    fi
    ADLC_INTAKE_LINES="$_ai_total"

    _ai_need=$(( (_ai_total + ADLC_INTAKE_SEGMENT_LINES - 1) / ADLC_INTAKE_SEGMENT_LINES ))
    [ "$_ai_need" -gt 0 ] || _ai_need=1

    # AC-10: refuse, naming the size. Never truncate.
    if [ "$_ai_need" -gt "$ADLC_INTAKE_MAX_SEGMENTS" ]; then
        echo "adlc_intake_segment: REFUSED — source is ${_ai_total} lines (${_ai_need} segments of ${ADLC_INTAKE_SEGMENT_LINES} lines); the budget is ${ADLC_INTAKE_MAX_SEGMENTS} segments / $((ADLC_INTAKE_MAX_SEGMENTS * ADLC_INTAKE_SEGMENT_LINES)) lines. Split the source and run intake on each part. Intake never truncates: a partial read would report zero gaps precisely because the unread remainder is invisible (REQ-594 BR-12)." >&2
        return 3
    fi

    _ai_corpus=$(mktemp -t adlc-intake.XXXXXX) || {
        echo "adlc_intake_segment: could not create a temp corpus file" >&2
        return 2
    }

    _ai_base=$(basename "$_ai_src")
    {
        printf '<source name="%s" kind="%s" lines="%s" segments="%s">\n' \
            "$_ai_base" "${ADLC_INTAKE_KIND:-prose}" "$_ai_total" "$_ai_need"
        _ai_i=1
        while [ "$_ai_i" -le "$_ai_need" ]; do
            _ai_start=$(( (_ai_i - 1) * ADLC_INTAKE_SEGMENT_LINES + 1 ))
            _ai_end=$(( _ai_i * ADLC_INTAKE_SEGMENT_LINES ))
            [ "$_ai_end" -le "$_ai_total" ] || _ai_end="$_ai_total"
            printf '<segment id="S%02d" lines="%s-%s">\n' "$_ai_i" "$_ai_start" "$_ai_end"
            sed -n "${_ai_start},${_ai_end}p" "$_ai_src"
            printf '\n</segment>\n'
            _ai_i=$(( _ai_i + 1 ))
        done
        printf '</source>\n'
    } > "$_ai_corpus"

    ADLC_INTAKE_SEGMENTS="$_ai_need"
    ADLC_INTAKE_CORPUS="$_ai_corpus"
    return 0
}

# --- BR-12: direct-read offsets for an omitted segment --------------------------
# Prints "<start> <end>" for segment n against the ORIGINAL source, so reconciliation
# can read just the segment the delegate skipped rather than re-reading everything.
#
# Deliberately STATELESS — it takes the total line count as an argument rather than
# reading ADLC_INTAKE_LINES. Reconciliation happens in a different SKILL.md fenced
# block than segmentation, and fenced blocks do not share shell state (not even for
# exported vars: each block is a separate shell invocation). A version that read the
# export would silently see an empty value and reject every segment as out of range.
# Pure arithmetic from explicit arguments is the only shape that works at that call
# site. Both arguments are echoed by adlc_intake_segment for the caller to thread
# through as literals, exactly as the telemetry `flag` path is threaded.
#
#   adlc_intake_range <segment-number> <total-lines>
adlc_intake_range() {
    for _ai_v in "$1" "$2"; do
        case "$_ai_v" in
            ''|*[!0-9]*)
                echo "adlc_intake_range: usage: adlc_intake_range <segment-number> <total-lines> (both positive integers)" >&2
                return 2
                ;;
        esac
    done

    # Decimal-normalize BEFORE any arithmetic (LESSON-396). Segment labels are
    # zero-padded (S01..S40), so the natural call after reconciliation spots a
    # missing S08 is `adlc_intake_range 08 <lines>` — and $(( 08 )) is an octal
    # literal. This is shell-divergent, which makes it worse than a plain error:
    # bash fails with "value too great for base", while zsh (the macOS executor
    # shell) silently accepts it. A bug that only appears under bash would sail
    # through local dogfooding. `sed` rather than `10#$n`, which is a bashism.
    _ai_n=$(printf '%s' "$1" | sed -e 's/^0*//' -e 's/^$/0/')
    _ai_tot=$(printf '%s' "$2" | sed -e 's/^0*//' -e 's/^$/0/')

    _ai_max=$(( (_ai_tot + ADLC_INTAKE_SEGMENT_LINES - 1) / ADLC_INTAKE_SEGMENT_LINES ))
    [ "$_ai_max" -gt 0 ] || _ai_max=1
    if [ "$_ai_n" -lt 1 ] || [ "$_ai_n" -gt "$_ai_max" ]; then
        echo "adlc_intake_range: segment ${_ai_n} is outside 1..${_ai_max} for a ${_ai_tot}-line source" >&2
        return 2
    fi

    _ai_s=$(( (_ai_n - 1) * ADLC_INTAKE_SEGMENT_LINES + 1 ))
    _ai_e=$(( _ai_n * ADLC_INTAKE_SEGMENT_LINES ))
    [ "$_ai_e" -le "$_ai_tot" ] || _ai_e="$_ai_tot"
    printf '%s %s\n' "$_ai_s" "$_ai_e"
    return 0
}

# --- Cleanup of intake's own temp artifacts -------------------------------------
# Prints the physical path of a directory, with every symlink and `..` resolved.
# Prints nothing and returns non-zero when the directory cannot be entered.
# `realpath` and `readlink -f` are not portable; `cd -P` and `pwd -P` are POSIX.
#
# The shell that runs a fence can hold a function or an alias named `cd` (a
# directory jumper, a snapshot of the user's profile), and one that lands somewhere
# else would hand the caller the wrong directory to delete (LESSON-717). So the
# subshell drops any such function first, and the backslash stops alias expansion.
# `command cd` is not the remedy here: under zsh it runs the external /usr/bin/cd,
# which changes no directory, and `builtin` is not in dash.
#
# `|| :` because zsh returns 1 from `unset -f` of a name that is no function, and
# under a caller's `set -e` that would end the subshell before it resolved anything.
_adlc_intake_realdir() {
    ( unset -f cd 2>/dev/null || :
      unset -f pwd 2>/dev/null || :
      CDPATH= \cd -P -- "$1" >/dev/null 2>&1 && \pwd -P )
}

# Removes the corpus and, ONLY for a materialized inline source, its temp dir.
#
# This exists so no call site has to write `rm -rf "$(dirname "$SOMEVAR")"`. That
# idiom is a landmine: if the variable is ever empty, `dirname ""` yields `.` and the
# command becomes `rm -rf .`. Guarding it indirectly at the call site means one
# careless future edit turns a cleanup line into a working-directory wipe. The
# guards live here instead, where they cannot drift from the deletion:
#   * the path must be non-empty
#   * it must sit under a real temp root (TMPDIR / /tmp / /var/folders)
#   * its basename must be exactly the name this partial creates
# A user-supplied source file is NEVER deleted — only what intake itself created.
#
# TMPDIR counts as a temp root only when it is an absolute path other than `/`
# (BUG-293). The arm used to be `"${TMPDIR%/}"/*`, which is the pattern `/*` when
# TMPDIR is unset, empty or `/` (unset is the usual state on Linux), and `/*`
# matches every absolute path: the directory of any absolute source named
# inline-request.txt was removed. A relative TMPDIR is refused too, because it names
# a different place in every working directory. A refused TMPDIR costs at most a
# leaked temp dir; an admitted one that is not a temp root costs a user's directory.
#
# "Under a temp root" is decided twice (BUG-296). The text of the parent directory
# picks the root it claims to sit under, as before. The claim is then checked on the
# filesystem: the parent and that root are both resolved (`cd -P`, `pwd -P`), and the
# directory is removed only when the resolved parent is under the resolved root. The
# text alone admitted `/tmp/../../Users/x/docs`, and `<root>/link/sub` where `link`
# points out of the root, and `rm -rf` followed both to where they really led. The
# root is resolved too because a temp root is often a symlink itself: on macOS /tmp
# is /private/tmp and /var/folders is /private/var/folders. What is removed is the
# resolved directory, so the path that was checked is the path that is deleted. A
# parent that cannot be entered, or that resolves anywhere else, is left alone.
adlc_intake_cleanup() {
    _ai_corp="$1"
    _ai_srcf="$2"

    [ -n "$_ai_corp" ] && [ -f "$_ai_corp" ] && rm -f "$_ai_corp"

    [ -n "$_ai_srcf" ] || return 0
    # Only ever remove the synthetic inline file this partial wrote.
    [ "$(basename "$_ai_srcf")" = "inline-request.txt" ] || return 0

    _ai_pdir=$(dirname "$_ai_srcf")
    case "$_ai_pdir" in
        ''|'.'|'/'|"$HOME") return 0 ;;
    esac

    # Strip every trailing slash, not one: `/` and `//` both become empty and are
    # refused below, and `<root>//` still matches a directory under `<root>`.
    _ai_troot=${TMPDIR-}
    while :; do
        case "$_ai_troot" in
            */) _ai_troot=${_ai_troot%/} ;;
            *) break ;;
        esac
    done
    # The text of the parent names the one root it claims to sit under.
    _ai_root=
    case "$_ai_troot" in
        /?*)
            case "$_ai_pdir" in
                "$_ai_troot"/*) _ai_root=$_ai_troot ;;
            esac
            ;;
    esac
    # Otherwise one of the two fixed roots, by a prefix test on the text.
    if [ -z "$_ai_root" ]; then
        if [ "${_ai_pdir#/tmp/}" != "$_ai_pdir" ]; then
            _ai_root=/tmp
        elif [ "${_ai_pdir#/var/folders/}" != "$_ai_pdir" ]; then
            _ai_root=/var/folders
        else
            return 0
        fi
    fi

    # The claim is checked against where the two paths really lead (BUG-296).
    _ai_rdir=$(_adlc_intake_realdir "$_ai_pdir") || return 0
    _ai_rroot=$(_adlc_intake_realdir "$_ai_root") || return 0
    # The resolved directory must be the same directory as the parent named above.
    # This holds whatever `cd` did, and it refuses a link whose target has a name
    # ending in a newline: `$(...)` strips that, and what is left can name a sibling.
    [ "$_ai_rdir" -ef "$_ai_pdir" ] || return 0
    # A root that resolves to `/` is no temp root, as a TMPDIR of `/` is not (BUG-293).
    case "$_ai_rroot" in
        /?*) ;;
        *) return 0 ;;
    esac
    # The `$HOME` refusal above compared text; `<root>/x/../home` got past it.
    # An `if`, and `||` on the assignment: a $HOME that cannot be entered must not
    # end a caller that runs `set -e`.
    _ai_rhome=
    if [ -n "${HOME-}" ]; then
        _ai_rhome=$(_adlc_intake_realdir "$HOME") || _ai_rhome=
    fi
    case "$_ai_rdir" in
        ''|'/'|"${HOME-}"|"$_ai_rhome") return 0 ;;
    esac

    case "$_ai_rdir" in
        "$_ai_rroot"/*) rm -rf "$_ai_rdir" ;;
    esac
    return 0
}

# --- Credential redaction -------------------------------------------------------
# The 5-pattern BSD-sed chain /proceed Phase 5 applies to its verify diff, with one
# difference (below). The broader [A-Z_]{1,64}_(API_KEY|TOKEN) arm subsumes
# MOONSHOT_API_KEY, so no separate pattern is needed. `-i.bak` (not bare `-i ''`) is
# the form that works on both BSD and GNU sed; the .bak is removed immediately.
# The name is read for 64 characters here, where /proceed's copy has `+` (BUG-295):
# this regex is the one copied into backtracking engines (Python, the Space's
# JavaScript), and unbounded they re-read a long line from every start. A longer name
# keeps its head and still loses its value. The copies that only sed runs keep `+`.
# Mirrored in tools/adlc/credential_redact.py and pinned by tools/adlc/tests/test_credential_redact.py.
adlc_intake_redact() {
    _ai_f="$1"
    if [ -z "$_ai_f" ] || [ ! -f "$_ai_f" ] || [ ! -w "$_ai_f" ]; then
        echo "adlc_intake_redact: file not writable: ${_ai_f:-<empty>}" >&2
        return 2
    fi
    sed -i.bak -E 's/(sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|ghp_[A-Za-z0-9]{36,}|Bearer [A-Za-z0-9._-]{20,}|[A-Z_]{1,64}_(API_KEY|TOKEN)[[:space:]]*[=:][[:space:]]*[^[:space:]]+)/[REDACTED]/g' "$_ai_f" || {
        echo "adlc_intake_redact: sed failed on ${_ai_f}" >&2
        rm -f "$_ai_f.bak"
        return 2
    }
    rm -f "$_ai_f.bak"
    return 0
}

# --- Gap-checklist sections -----------------------------------------------------
# Derived from the requirement template, never hardcoded, so a future template section
# is gap-checked automatically (the requirement's own Assumptions section commits to
# this). These headings are excluded. Five are OUTPUTS of intake rather than inputs to
# it: Description is written from the source, Assumptions and Open Questions are where
# gaps land, Retrieved Context is produced by Step 1.6, and Provenance is the intake
# record itself. Innovation Brief is optional and only for a bake-off (REQ-741), so a
# source that does not mention one has no gap there.
#
# Resolution order is repo-local first (LESSON-441): a worktree must read its own
# template copy, not the installed toolkit's, or a template change under test is invisible.
# The installed copy is ToolkitRoot's (REQ-669 ADR-2). Its default arm reads a bare
# $HOME, so that candidate is built only when ADLC_TOOLKIT_ROOT or HOME is set: an unset
# HOME under a `set -u` caller then skips it (`[ -r "" ]` is false) instead of aborting.
adlc_intake_sections() {
    _ai_tpl=""
    _ai_root_tpl=""
    if [ -n "${ADLC_TOOLKIT_ROOT:-}${HOME+x}" ]; then
        _ai_root_tpl="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}/templates/requirement-template.md"
    fi
    for _ai_c in \
        ".adlc/templates/requirement-template.md" \
        "templates/requirement-template.md" \
        "$_ai_root_tpl"
    do
        if [ -r "$_ai_c" ]; then
            _ai_tpl="$_ai_c"
            break
        fi
    done

    if [ -z "$_ai_tpl" ]; then
        echo "adlc_intake_sections: no requirement-template.md found (looked in .adlc/templates, templates, <ToolkitRoot>/templates)" >&2
        return 2
    fi

    # grep -vxF: whole-line, fixed-string. NOT `grep -E '\b...'` — BSD grep silently
    # fails on \b in -E and would pass everything through (LESSON-013).
    grep '^## ' "$_ai_tpl" \
        | sed -e 's/^##[[:space:]]*//' -e 's/[[:space:]]*$//' \
        | grep -vxF 'Description' \
        | grep -vxF 'Assumptions' \
        | grep -vxF 'Open Questions' \
        | grep -vxF 'Retrieved Context' \
        | grep -vxF 'Provenance' \
        | grep -vxF 'Innovation Brief'
}
