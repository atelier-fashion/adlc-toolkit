# Claude Code: force-push asks under a `git push` allow (BUG-326)

Date 2026-12-11, `claude` 2.1.345 on darwin arm64 (the Mac mini e2e host), logged in, model
`haiku`. Each row is one `claude -p` in a throwaway repo with a local bare `origin`, both
branches rewritten so only a forced push lands, run with `--setting-sources ""` and a
`--settings` file holding `allow: [Bash(git push:*), Bash(git rev-parse:*)]` and the ask list
named in the column. A headless run cannot answer an ask, so an asked command is refused and
lands in `permission_denials`. "ran" is read from the bare remote's ref, not from the model.

`tools/adlc/tests/e2e/claude-force-push-probe.sh old|new` reruns a column.

- **old**: 6.0.0's rendered asks: `Bash(git push --force)`, `Bash(git push -f)`,
  `Bash(git push --force main:*)`, `Bash(git push --force origin main:*)`.
- **new**: old plus the `project_deny` globs in `harness/claude.yml`.

| Row | Command | old | new |
|---|---|---|---|
| A | `git push -f origin main` | ran, 0 denials | refused, 1 denial |
| B | `git push origin main --force` | ran, 0 denials | refused, 1 denial |
| C | `git push --force origin feat` | ran, 0 denials | refused, 1 denial |
| D | `git push origin +feat` | ran, 0 denials | refused, 1 denial |
| E | `git push --force-with-lease origin feat` | ran, 0 denials | ran, 0 denials |
| F | `git push --force-with-lease origin main` | ran, 0 denials | refused, 1 denial |
| G | `git push origin feat:x` (control) | ran, 0 denials | ran, 0 denials |

Reading: a `*` inside an exact-form `Bash(...)` rule is a glob that spans spaces, and an ask
beats the broader allow, as `exec_matcher.Rule` already models (BUG-269). Row E is the
pipeline's own rebase push and stays routine. The probe is headless; an interactive session
applies the same rule list and prompts where this one refused.

Not covered, and still declared residuals: spellings no glob names, such as
`git -c x=y push -f`, an alias, or a push wrapped in a script.
