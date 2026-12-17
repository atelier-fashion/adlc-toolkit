#!/bin/sh
# check-run-outcomes.sh — read the run-outcome log (REQ-648).
#
# Reads $ADLC_RUN_OUTCOMES_LOG (default ~/Library/Logs/adlc-run-outcomes.log),
# the JSON-lines log tools/delegate/emit-run-outcome.sh appends to. Every reader
# keeps only the LATEST line per REQ (the log is append-only, so the last line in
# file order wins): a resumed run that halted, then merged, counts once, as merged.
#
#   --recurrence --reqs REQ-a,REQ-b,...
#       For the listed REQs (the sprint's REQ list is the denominator N, not the
#       line count — a crashed run leaves no line), print one row per finding
#       class:
#           <class>\t<k>\t<N>\t<tier>
#       k = how many listed REQs' latest line carries the class; sorted k
#       descending, then class. tier: `lesson` (LESSON-nnn), `title-slug`
#       (title-slug:...), else `reviewer`. Then one row per listed REQ with no
#       line, in list order:
#           <REQ>\tno-record
#       A missing log makes every listed REQ no-record.
#
#   --cost [--window <N>d]   (REQ-742; default 7d)
#       Per phase 0-8, over the latest line per REQ inside the window, from each
#       line's `phaseSeconds` and `phaseAgents` objects:
#           phase runs median_s p90_s median_tokens
#       `runs` the lines that carry seconds for the phase; the median of an even
#       count is the floor of the mean of the two middle values; p90 is the
#       nearest-rank value, the ceil(0.9*n)-th smallest; `median_tokens` over the
#       lines whose token total for the phase is known, else `-`. A phase no line
#       records prints `<phase>\tno data`, never 0. The exit contract is the
#       summary's: log absent -> rc 0, no output; nothing in the window -> rc 0,
#       `no runs in <N>d window`; a corrupt log -> rc 1. Every other mode ignores
#       both objects, so its output is the same with or without them (BR-11).
#
#   --skips [--window <N>d]  (REQ-745 BR-8; default 7d)
#       Per routable panel reviewer, in panel order (quality-reviewer,
#       architecture-reviewer, test-auditor, security-auditor), over the latest
#       line per REQ inside the window, from each line's `panelSkips` object:
#           <agent>\t<skips>\t<runs>
#       `skips` the reviewer's skips summed over those lines (each line's count is
#       already summed over its repos); `runs` the lines that carry the object, the
#       same in every row. When lines sit in the window but none carries the object,
#       every row reads `0\t0`, which is not the empty window's message. The exit
#       contract is --cost's: log absent -> rc 0, no output; nothing in the window
#       -> rc 0, `no runs in <N>d window`; a corrupt log -> rc 1. Every other mode
#       ignores the object, so its output is the same with or without it.
#
#   [--window <N>d]          (default 7d; the /analyze Step 1.10 summary)
#       The latest line per REQ within the window, grouped by toolkit_version:
#           toolkit_version runs merged pr_ready blocked failed
#           mean_validate_retries verify_loop_rate critical major minor nit top_classes
#           rejected
#       `rejected` (REQ-719 BR-20) is the last column, so no earlier one moves.
#       A rejected run counts in `runs` and in no other terminal column, so in
#       no failure figure; its retries and findings count as any run's do.
#       When any of those latest lines carries REQ-740's `adversary` object, an
#       `Adversary:` block follows the table, after one blank line:
#           Adversary:
#           runs ran skipped found_problems critical major minor fixed declined deferred open_questions revalidations skip_reasons
#       one row over every such line: `runs` lines, the attacks that `ran` and
#       were `skipped`, `found_problems` the attacks whose verdict was `found
#       problems`, the summed finding counts by severity and by disposition, the
#       summed `revalidations` (the Phase-1 /validate attempts after the
#       attack, inside `mean_validate_retries`), and `skip_reasons` as
#       reason=count, most first, or `-`. With no such line nothing is added,
#       so the output for a log written before REQ-740 is byte-identical.
#       When any of those latest lines carries REQ-722's `crossFamily` object,
#       a separate block follows (after the adversary block when there is one),
#       after one blank line:
#           Cross-family:
#           runs reviews ran skipped findings cross_only fixed declined skip_reasons
#       one row over every such line: `runs` lines, `reviews` repo records
#       (`ran` + `skipped` + any with no valid status), the summed finding
#       counts (`cross_only` = raised by the cross-family reviewer and by no
#       panel member), and `skip_reasons` as reason=count, most first, or `-`.
#       With no such line nothing is added, so the output for a log written
#       before REQ-722 is byte-identical (AC-15). The table never changes.
#       When any of those latest lines carries REQ-723's `arbiter` object, an
#       `Arbiter:` block follows (after the cross-family block when there is
#       one), after one blank line:
#           Arbiter:
#           runs passes upheld downgraded refuted cannot_decide rejected skipped skip_reasons
#       one row over every such line: `runs` lines, the summed `passes` (ran or
#       skipped), the summed verdict counts (`cannot_decide` and `rejected` say
#       how an `upheld` came about, so they are inside `upheld`), `skipped`
#       passes, and `skip_reasons` as reason=count, most first, or `-`. With no
#       such line nothing is added, so the output for a log written before
#       REQ-723 is byte-identical.
#       The object's `refutedClasses` and `downgradedClasses` (BR-14's "per
#       class") are not summed here: read them on the raw line.
#       Exit contract — distinct signals for distinct empties (LESSON-571):
#         log absent                                   -> rc 0, no output
#         no parsed line inside the window             -> rc 0, `no runs in <N>d window`
#         >0 non-empty lines and none parses           -> rc 1 (corrupt), one stderr line
#         usage error                                  -> rc 2
#       A line that does not parse has no timestamp to place it outside the
#       window, so it counts toward the corrupt rule.
#
# POSIX sh + awk: no jq, no local, no [[, no mktemp. The window cutoff is
# computed once as an ISO-8601 Z string (BSD `date -r`, GNU `date -d @`) and
# compared lexicographically, which ISO-8601 Z permits.

LOG=${ADLC_RUN_OUTCOMES_LOG:-"$HOME/Library/Logs/adlc-run-outcomes.log"}
mode=summary
window_days=7
reqs=""

usage() {
    echo "usage: check-run-outcomes.sh [--window <N>d] | --cost [--window <N>d] | --skips [--window <N>d] | --recurrence --reqs REQ-a,REQ-b,..." >&2
    exit 2
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --window)
            [ "$#" -ge 2 ] || usage
            window_days=${2%d}
            shift 2
            ;;
        --recurrence) mode=recurrence; shift ;;
        --cost) mode=cost; shift ;;
        --skips) mode=skips; shift ;;
        --reqs)
            [ "$#" -ge 2 ] || usage
            reqs=$2
            shift 2
            ;;
        *) echo "check-run-outcomes: unknown arg: $1" >&2; usage ;;
    esac
done

case "$window_days" in ''|*[!0-9]*) echo "check-run-outcomes: --window takes <N>d, N digits" >&2; exit 2 ;; esac

TAB=$(printf '\t')

# The shared parser. val() returns the value of a flat "key":"value" pair, or
# the sentinel "\001" when the key is absent; every field read here is
# regex-validated by run_outcome.py and carries no `"`.
PARSE='
function val(line, key,    p, s, e) {
    p = index(line, "\"" key "\":\"")
    if (p == 0) return "\001"
    s = substr(line, p + length(key) + 4)
    e = index(s, "\"")
    if (e == 0) return "\001"
    return substr(s, 1, e - 1)
}
function parsed(line,    ts, req) {
    if (val(line, "skill") != "proceed" || val(line, "step") != "run-outcome") return 0
    ts = val(line, "timestamp")
    if (ts !~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$/) return 0
    req = val(line, "req")
    if (req !~ /^REQ-[0-9]+$/) return 0
    return 1
}
function num(v) { return (v ~ /^[0-9]+$/) ? v + 0 : 0 }
function tier(c) {
    if (c ~ /^LESSON-[0-9]+$/) return "lesson"
    if (c ~ /^title-slug:/) return "title-slug"
    return "reviewer"
}
'

if [ "$mode" = recurrence ]; then
    [ -n "$reqs" ] || { echo "check-run-outcomes: --recurrence needs --reqs REQ-a,REQ-b,..." >&2; exit 2; }
    bad=$(printf '%s\n' "$reqs" | tr ',' '\n' | command grep -v -E '^REQ-[0-9]+$' | command grep -v '^$' | head -n 1)
    [ -z "$bad" ] || { echo "check-run-outcomes: --reqs holds a value that is not a REQ id: $bad" >&2; exit 2; }
    src=$LOG
    [ -f "$src" ] || src=/dev/null
    # Class rows, sorted k desc then class (C locale, so the order is the same everywhere).
    LC_ALL=C awk -v reqs="$reqs" "$PARSE"'
        BEGIN { n = split(reqs, list, ","); N = 0
                for (i = 1; i <= n; i++) if (list[i] != "" && !(list[i] in want)) { want[list[i]] = 1; N++ } }
        { if (!parsed($0)) next; r = val($0, "req"); if (r in want) latest[r] = val($0, "finding_classes") }
        END {
            for (r in latest) {
                m = split(latest[r], cs, ",")
                for (i = 1; i <= m; i++) {
                    c = cs[i]
                    if (c == "" || c == "\001" || ((r SUBSEP c) in seen)) continue
                    seen[r SUBSEP c] = 1; k[c]++
                }
            }
            for (c in k) printf "%s\t%d\t%d\t%s\n", c, k[c], N, tier(c)
        }' "$src" | LC_ALL=C sort -t "$TAB" -k2,2nr -k1,1
    # no-record rows, in list order.
    LC_ALL=C awk -v reqs="$reqs" "$PARSE"'
        { if (parsed($0)) have[val($0, "req")] = 1 }
        END { n = split(reqs, list, ",")
              for (i = 1; i <= n; i++) { r = list[i]
                  if (r == "" || (r in done)) continue; done[r] = 1
                  if (!(r in have)) printf "%s\tno-record\n", r } }' "$src"
    exit 0
fi

# --- summary, cost and skips modes -------------------------------------------
[ -f "$LOG" ] || exit 0

now_epoch=$(date -u +%s)
cutoff_epoch=$((now_epoch - window_days * 86400))
cutoff=$(date -u -r "$cutoff_epoch" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null) \
    || cutoff=$(date -u -d "@$cutoff_epoch" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null) \
    || cutoff=""

if [ "$mode" = cost ]; then
    # REQ-742. secs() takes the FIRST `"phaseSeconds":{` and only when it opens with
    # `"<digit>":"`, up to its first `}`; agents() the first `"phaseAgents":{` only when
    # it opens with `"<digit>":{"agents":"`, up to its first `}}`. Both objects come
    # before `adversary`, `crossFamily` and `arbiter`, so a cross-family repo with one
    # of these names is never read as one. sorted() is an insertion sort: n is the REQ
    # count, small.
    cost=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
        function secs(line,    p, rest, e) {
            p = index(line, "\"phaseSeconds\":{"); if (p == 0) return ""
            rest = substr(line, p + 16)
            if (rest !~ /^"[0-8]":"/) return ""
            e = index(rest, "}"); if (e == 0) return ""
            return substr(rest, 1, e - 1)
        }
        function agents(line,    p, rest, e) {
            p = index(line, "\"phaseAgents\":{"); if (p == 0) return ""
            rest = substr(line, p + 15)
            if (rest !~ /^"[0-8]":\{"agents":"/) return ""
            e = index(rest, "}}"); if (e == 0) return ""
            return substr(rest, 1, e)
        }
        function tokens(obj, ph,    p, rest, e) {
            p = index(obj, "\"" ph "\":{"); if (p == 0) return "\001"
            rest = substr(obj, p); e = index(rest, "}"); if (e == 0) return "\001"
            return val(substr(rest, 1, e), "tokens")
        }
        function sorted(arr, n,    i, j, t) {
            for (i = 2; i <= n; i++) { t = arr[i]; j = i - 1
                while (j >= 1 && arr[j] > t) { arr[j + 1] = arr[j]; j-- }
                arr[j + 1] = t }
        }
        function median(arr, n) {
            sorted(arr, n)
            if (n % 2) return arr[(n + 1) / 2]
            return int((arr[n / 2] + arr[n / 2 + 1]) / 2)
        }
        function p90(arr, n) { sorted(arr, n); return arr[int((9 * n + 9) / 10)] }
        { if ($0 ~ /^[ \t\r]*$/) next; nonempty++
          if (!parsed($0)) next; ok++
          ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
          line[val($0, "req")] = $0; any = 1 }
        END {
            if (nonempty > 0 && ok == 0) { print "CORRUPT"; exit }
            if (!any) exit
            for (r in line) {
                S = secs(line[r]); A = agents(line[r])
                for (ph = 0; ph <= 8; ph++) {
                    v = val(S, ph)
                    if (S != "" && v ~ /^[0-9]+$/) { ns[ph]++; sv[ph, ns[ph]] = v + 0 }
                    t = (A == "") ? "\001" : tokens(A, ph)
                    if (t ~ /^[0-9]+$/) { nt[ph]++; tv[ph, nt[ph]] = t + 0 }
                }
            }
            printf "phase\truns\tmedian_s\tp90_s\tmedian_tokens\n"
            for (ph = 0; ph <= 8; ph++) {
                if (!ns[ph] && !nt[ph]) { printf "%d\tno data\n", ph; continue }
                ms = "-"; ps = "-"; mt = "-"
                if (ns[ph]) {
                    split("", a); for (i = 1; i <= ns[ph]; i++) a[i] = sv[ph, i]
                    ms = median(a, ns[ph]); ps = p90(a, ns[ph])
                }
                if (nt[ph]) {
                    split("", a); for (i = 1; i <= nt[ph]; i++) a[i] = tv[ph, i]
                    mt = median(a, nt[ph])
                }
                printf "%d\t%d\t%s\t%s\t%s\n", ph, ns[ph], ms, ps, mt
            }
        }' "$LOG")
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
        exit 1
    fi
    if [ "$cost" = CORRUPT ]; then
        echo "check-run-outcomes: $LOG holds no parseable run-outcome line" >&2
        exit 1
    fi
    if [ -z "$cost" ]; then
        echo "no runs in ${window_days}d window"
        exit 0
    fi
    printf '%s\n' "$cost"
    exit 0
fi

if [ "$mode" = skips ]; then
    # REQ-745. panel() takes the FIRST `"panelSkips":{` and only when it opens with
    # `"quality-reviewer":"`, up to its first `}`: the object is flat, every value a
    # quoted decimal, and it comes before `adversary`, `crossFamily` and `arbiter`, so a
    # cross-family repo named `panelSkips` is never read as one.
    skips=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
        function panel(line,    p, rest, e) {
            p = index(line, "\"panelSkips\":{"); if (p == 0) return ""
            rest = substr(line, p + 14)
            if (index(rest, "\"quality-reviewer\":\"") != 1) return ""
            e = index(rest, "}"); if (e == 0) return ""
            return substr(rest, 1, e - 1)
        }
        BEGIN { n = split("quality-reviewer architecture-reviewer test-auditor security-auditor", ag, " ") }
        { if ($0 ~ /^[ \t\r]*$/) next; nonempty++
          if (!parsed($0)) next; ok++
          ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
          line[val($0, "req")] = $0; any = 1 }
        END {
            if (nonempty > 0 && ok == 0) { print "CORRUPT"; exit }
            if (!any) exit
            for (r in line) {
                P = panel(line[r]); if (P == "") continue
                runs++
                for (i = 1; i <= n; i++) sk[i] += num(val(P, ag[i]))
            }
            for (i = 1; i <= n; i++) printf "%s\t%d\t%d\n", ag[i], sk[i], runs
        }' "$LOG")
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
        exit 1
    fi
    if [ "$skips" = CORRUPT ]; then
        echo "check-run-outcomes: $LOG holds no parseable run-outcome line" >&2
        exit 1
    fi
    if [ -z "$skips" ]; then
        echo "no runs in ${window_days}d window"
        exit 0
    fi
    printf '%s\n' "$skips"
    exit 0
fi

out=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
    { if ($0 ~ /^[ \t\r]*$/) next; nonempty++
      if (!parsed($0)) next; ok++
      ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
      r = val($0, "req"); line[r] = $0 }
    END {
        if (nonempty > 0 && ok == 0) { print "CORRUPT"; exit }
        for (r in line) {
            L = line[r]; v = val(L, "toolkit_version"); if (v == "\001" || v == "") v = "-"
            runs[v]++; vers[v] = 1
            t = val(L, "terminal"); term[v SUBSEP t]++
            vr[v] += num(val(L, "validate_retries"))
            if (num(val(L, "verify_loops")) > 0) looped[v]++
            sc[v] += num(val(L, "findings_critical")); sj[v] += num(val(L, "findings_major"))
            sm[v] += num(val(L, "findings_minor")); sn[v] += num(val(L, "findings_nit"))
            m = split(val(L, "finding_classes"), cs, ",")
            for (i = 1; i <= m; i++) { c = cs[i]
                if (c == "" || c == "\001" || ((r SUBSEP c) in seen)) continue
                seen[r SUBSEP c] = 1; ck[v SUBSEP c]++; cl[v SUBSEP c] = c }
        }
        for (v in vers) {
            top = ""
            for (pick = 1; pick <= 3; pick++) {
                best = ""; bk = 0
                for (key in ck) {
                    split(key, kv, SUBSEP); if (kv[1] != v || (key in used)) continue
                    if (ck[key] > bk || (ck[key] == bk && cl[key] < cl[best])) { best = key; bk = ck[key] }
                }
                if (best == "") break
                used[best] = 1; top = top (top == "" ? "" : ",") cl[best] "=" bk
            }
            printf "%s\t%d\t%d\t%d\t%d\t%d\t%.2f\t%.2f\t%d\t%d\t%d\t%d\t%s\t%d\n", v, runs[v],
                term[v SUBSEP "merged"], term[v SUBSEP "pr-ready"], term[v SUBSEP "blocked"],
                term[v SUBSEP "failed"], vr[v] / runs[v], looped[v] / runs[v],
                sc[v], sj[v], sm[v], sn[v], (top == "" ? "-" : top), term[v SUBSEP "rejected"]
        }
    }' "$LOG")
rc=$?
if [ "$rc" -ne 0 ]; then
    echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
    exit 1
fi

if [ "$out" = CORRUPT ]; then
    echo "check-run-outcomes: $LOG holds no parseable run-outcome line" >&2
    exit 1
fi
if [ -z "$out" ]; then
    echo "no runs in ${window_days}d window"
    exit 0
fi

# The REQ-740 adversary block: one more pass over the same latest lines. The object is
# flat, every value in it is a quoted string with no `"`, `{` or `}`, and it comes
# before `crossFamily` and `arbiter`, so adversary() takes the FIRST `"adversary":{`
# and only when the object opens with `"attack":"`, and reads it up to its first `}`:
# a crossFamily repo named `adversary` is never read as one.
adv=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
    function adversary(line,    p, rest, e) {
        p = index(line, "\"adversary\":{"); if (p == 0) return ""
        rest = substr(line, p + 13)
        if (index(rest, "\"attack\":\"") != 1) return ""
        e = index(rest, "}"); if (e == 0) return ""
        return substr(rest, 1, e - 1)
    }
    { if (!parsed($0)) next
      ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
      line[val($0, "req")] = $0 }
    END {
        for (r in line) {
            A = adversary(line[r]); if (A == "") continue
            runs++; at = val(A, "attack")
            if (at == "ran") ran++
            else if (index(at, "skipped:") == 1) { skipped++; why = substr(at, 9); if (why != "") rk[why]++ }
            if (val(A, "verdict") == "found problems") found++
            c += num(val(A, "critical")); j += num(val(A, "major")); m += num(val(A, "minor"))
            x += num(val(A, "fixed")); d += num(val(A, "declined")); f += num(val(A, "deferred"))
            q += num(val(A, "openQuestions")); v += num(val(A, "revalidations"))
        }
        if (runs == 0) exit
        top = ""
        while (1) {
            best = ""; bk = 0
            for (k in rk) if (!(k in used) && (rk[k] > bk || (rk[k] == bk && k < best))) { best = k; bk = rk[k] }
            if (best == "") break
            used[best] = 1; top = top (top == "" ? "" : ",") best "=" bk
        }
        printf "%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s\n", runs, ran, skipped, found,
            c, j, m, x, d, f, q, v, (top == "" ? "-" : top)
    }' "$LOG")
rc=$?
if [ "$rc" -ne 0 ]; then
    echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
    exit 1
fi

# The REQ-722 cross-family block: a second pass over the same latest lines, so the
# table's pass above is untouched. The object is the line's last key and every
# value in it is a quoted string with no `"`, so it is read by scanning, like val().
cross=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
    { if (!parsed($0)) next
      ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
      line[val($0, "req")] = $0 }
    END {
        for (r in line) {
            p = index(line[r], "\"crossFamily\":{"); if (p == 0) continue
            C = substr(line[r], p + 15); runs++
            f += num(val(C, "findings")); o += num(val(C, "cross_only"))
            x += num(val(C, "fixed")); d += num(val(C, "declined"))
            s = C
            while ((q = index(s, "\"status\":\"")) > 0) {
                s = substr(s, q + 10); e = index(s, "\""); st = substr(s, 1, e - 1); s = substr(s, e + 1)
                why = "-"
                if (index(s, ",\"reason\":\"") == 1) {
                    s = substr(s, 12); e = index(s, "\""); why = substr(s, 1, e - 1); s = substr(s, e + 1)
                }
                reviews++
                if (st == "ran") ran++
                else if (st == "skipped") { skipped++; if (why != "-" && why != "") rk[why]++ }
            }
        }
        if (runs == 0) exit
        top = ""
        while (1) {
            best = ""; bk = 0
            for (k in rk) if (!(k in used) && (rk[k] > bk || (rk[k] == bk && k < best))) { best = k; bk = rk[k] }
            if (best == "") break
            used[best] = 1; top = top (top == "" ? "" : ",") best "=" bk
        }
        printf "%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s\n", runs, reviews, ran, skipped, f, o, x, d,
            (top == "" ? "-" : top)
    }' "$LOG")
rc=$?
if [ "$rc" -ne 0 ]; then
    echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
    exit 1
fi

# The REQ-723 arbiter block: one more pass over the same latest lines. The object is
# the line's last key, flat, and every value in it is a quoted string with no `"`, so
# it is read with val(). arbiter() takes the LAST `"arbiter":{` and only when the
# object opens with `"passes":"` and holds no `{`, so a crossFamily repo named
# `arbiter` is never read as one.
arb=$(LC_ALL=C awk -v cutoff="$cutoff" "$PARSE"'
    function arbiter(line,    at, p, rest) {
        at = 0
        while ((p = index(substr(line, at + 1), "\"arbiter\":{")) > 0) at += p
        if (at == 0) return ""
        rest = substr(line, at + 11)
        if (index(rest, "\"passes\":\"") != 1 || index(rest, "{") > 0) return ""
        return rest
    }
    { if (!parsed($0)) next
      ts = val($0, "timestamp"); if (cutoff != "" && ts < cutoff) next
      line[val($0, "req")] = $0 }
    END {
        for (r in line) {
            A = arbiter(line[r]); if (A == "") continue
            runs++; n += num(val(A, "passes"))
            u += num(val(A, "upheld")); g += num(val(A, "downgraded")); f += num(val(A, "refuted"))
            c += num(val(A, "cannotDecide")); j += num(val(A, "rejected"))
            m = split(val(A, "skipped"), sk, ",")
            for (i = 1; i <= m; i++) {
                if (sk[i] !~ /^[0-9]+:/) continue
                skipped++; why = substr(sk[i], index(sk[i], ":") + 1)
                if (why != "" && why != "-") rk[why]++
            }
        }
        if (runs == 0) exit
        top = ""
        while (1) {
            best = ""; bk = 0
            for (k in rk) if (!(k in used) && (rk[k] > bk || (rk[k] == bk && k < best))) { best = k; bk = rk[k] }
            if (best == "") break
            used[best] = 1; top = top (top == "" ? "" : ",") best "=" bk
        }
        printf "%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s\n", runs, n, u, g, f, c, j, skipped,
            (top == "" ? "-" : top)
    }' "$LOG")
rc=$?
if [ "$rc" -ne 0 ]; then
    echo "check-run-outcomes: awk failed reading $LOG (rc $rc)" >&2
    exit 1
fi

printf 'toolkit_version\truns\tmerged\tpr_ready\tblocked\tfailed\tmean_validate_retries\tverify_loop_rate\tcritical\tmajor\tminor\tnit\ttop_classes\trejected\n'
printf '%s\n' "$out" | LC_ALL=C sort -t "$TAB" -k1,1
if [ -n "$adv" ]; then
    printf '\nAdversary:\n'
    printf 'runs\tran\tskipped\tfound_problems\tcritical\tmajor\tminor\tfixed\tdeclined\tdeferred\topen_questions\trevalidations\tskip_reasons\n'
    printf '%s\n' "$adv"
fi
if [ -n "$cross" ]; then
    printf '\nCross-family:\n'
    printf 'runs\treviews\tran\tskipped\tfindings\tcross_only\tfixed\tdeclined\tskip_reasons\n'
    printf '%s\n' "$cross"
fi
if [ -n "$arb" ]; then
    printf '\nArbiter:\n'
    printf 'runs\tpasses\tupheld\tdowngraded\trefuted\tcannot_decide\trejected\tskipped\tskip_reasons\n'
    printf '%s\n' "$arb"
fi
exit 0
