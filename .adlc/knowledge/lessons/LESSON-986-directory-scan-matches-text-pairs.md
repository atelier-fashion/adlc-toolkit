---
id: LESSON-986
title: "The plugin directory's scan matches text, mostly pairs in one file: locate the pair by probe builds before rewording, and appeal a match that rewording only moves"
component: "adlc/plugin-dist"
domain: "adlc"
stack: ["markdown", "shell", "python", "javascript"]
concerns: ["distribution", "security"]
tags: ["claude-directory", "plugin-validation", "scanner-findings", "probe-builds", "delta-debugging", "appeal"]
req: REQ-751
created: 2026-12-18
updated: 2026-12-18
kind: domain
evidence: "REQ-751 .adlc/specs/REQ-751-directory-scan-findings/findings.md (33 plugin-probe builds; 'After the fixes' section); Phase-5 Major finding at architect/SKILL.md:335 - TASK-451's printf-bodied heredoc left the F2 npm warning on probe 3f37052, the one-line awk on probe 17c22a6 cleared it; merged as 35bd48bc"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-751 had to clear the Claude directory portal's findings on the plugin build. The
portal names a file and a finding class, never a line. TASK-450 located each match by
building `plugin-probe` with parts of each file blanked and validating every build in the
portal (33 probes, delta debugging). Most findings fired only while two parts sat in the
same file, and clearing either part cleared the finding: a `git clone` line next to a
`plugin install` line, or a doc host next to a `$PWD` read.

The fixes were text changes, so behavior stayed the same. They worked only where they
changed the text the scan matched. TASK-451 rewrote the F2 heredoc body as
`$(printf '%s\n' "$repos_prs")`, which produced the same bytes. The portal check of
`8acd3ecf` (probe `3f37052`) still warned. Phase 5 recorded this as a Major finding.
Replacing the heredoc loop with one `awk` line cleared it (probe `17c22a6`). The `awk`
line needed `$(1)`/`$(2)` fields, because the probed `$1`/`$2` would have been rewritten
by Skill argument templating (LESSON-335).

Rewording the remaining F1 and F4 lines only moved each match to the next host or command
in the same file. Rewording `/init`'s "pass <word>" prose moved the `plugin.json` finding
to `/proceed`. Those findings went to appeal (`docs/directory-submission.md`).

## Lesson

Treat a directory-scan finding as a text match, usually a pair of lines in one file, not a
judgment about behavior. Before rewording anything, find the exact lines with probe builds
on a scratch branch (`publish.sh --branch plugin-probe`), and record both halves of each
pair. Re-validate every fix in the portal. An equivalent rewrite that keeps the matched
shape fails, so a passing local test proves nothing about the scan. When a file has
several hosts or credential-looking names, rewording one only moves the match. Stop after
one probe shows that and appeal the finding with the located lines. A fix suggested from
outside the repo, such as by the portal or a probe, must still pass `tools/lint-skills`
before it lands in a SKILL.md.

## Why It Matters

Each blind rewording costs a build, a portal run and a review loop, and it can still leave
the finding in place, as TASK-451's did. Chasing a credential pair from host to host
changes many files and clears nothing. A finding located down to its lines can be appealed
in one request.

## Applies When

Clearing Claude plugin directory portal findings (warnings, "will be refused" or blocking),
or any third-party scanner that reports a file and a class but no line. It also applies
when deciding whether to reword or appeal a finding that is still there after one fix.
