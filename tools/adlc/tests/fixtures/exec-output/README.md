# Exec output parser fixtures (REQ-662 BR-6, AC-6)

The `codex-exec-*.0.166.0.*` files are **real**: one `codex exec --json` launch and its
`codex exec resume`, captured on 2026-11-18 with codex-cli 0.166.0 and passed through REQ-664
BR-9's credential redaction and `$HOME` to `~` rewrite (`harness_probe.scrub`).
`.adlc/research/harness-probes/codex-exec-manual.md` records the runs they come from. A
`*.derived.*` file is cut from a real one by hand, and a `*.synthetic.*` file is written by
hand. No file holds a credential or an absolute home path.

The `copilot-exec-*.1.0.119.*` files are **real** too: GitHub Copilot CLI 1.0.119 launched by
the exec engine's own argv on 2026-12-08, recorded in
`.adlc/research/harness-probes/copilot-exec-manual.md` (`tools/adlc/tests/e2e/copilot-exec-live.py`
reruns it). Each was scrubbed the same way. In addition, opaque values read `<opaque>`, the
operator's own skill and agent listings are emptied, the operator's own MCP servers in
`session.mcp_servers_loaded` read `user-mcp-1` to `user-mcp-3` (each record keeps its shape,
and the built-in `github-mcp-server` keeps its name), and every `*_delta` record's text reads
`<delta>`: it holds a few characters of a value that the full record after it carries whole.

| File | What the parser must say |
|------|--------------------------|
| `codex-exec-launch.0.166.0.stdout.jsonl` + `.last-message.txt` | parses: the session id is `thread.started`'s `thread_id`, the final message is the `-o` file |
| `codex-exec-launch.0.166.0.stderr.txt` | holds the harness's refusal of a `forbidden` command, the adapter's `denied_stderr` |
| `codex-exec-resume.0.166.0.*` | the resume of that session: the same session id |
| `codex-exec-launch.no-terminal.derived.stdout.jsonl` | parse failure: no `turn.completed`, the stream was truncated |
| `codex-exec-launch.turn-failed.derived.stdout.jsonl` | parses as a turn Codex ended itself (BUG-309): the no-terminal stream plus an `error` and a `turn.failed` event, `is_error` true, the message from `turn.failed`'s `error.message` (synthetic wording; no raw failed stream was kept) |
| `codex-exec-launch.cut.derived.stdout.jsonl` | parse failure: the last line is cut, with no newline |
| `codex-exec.empty.derived.last-message.txt` | parse failure: the final message is empty |
| `not-json.synthetic.stdout.txt` | parse failure under either format: stdout is not JSON |
| `claude-json.synthetic.stdout.json` | parses under `format: json` |
| `codex-exec-rollout.0.166.0.session-meta.derived.jsonl` | the first line of a real `codex exec` rollout (`~/.codex/sessions/2026/12/06/rollout-…-<id>.jsonl`, 2026-12-06, codex-cli 0.166.0, launched while the app-server daemon served 0.174.0), trimmed by hand to its scalar keys: `base_instructions`, `cwd`, `runtime_workspace_roots`, the creator ids and `context_window` are dropped. The exec fake's rollout record is held to its keys (REQ-738 BR-11) |
| `copilot-exec-launch.1.0.119.stdout.jsonl` | parses under `harness/copilot.yml`: the session id is `result.sessionId` (the same as `session.start`'s), the final message is the last `assistant.message`, and the refusals, each joined to the command it refused, read `denied` |
| `copilot-exec-resume.1.0.119.stdout.jsonl` | the `--resume` of that session from the same working copy. It opens with `session.resume`, which names no session, and its `result.sessionId` is the launch's; its reply is the word the launch was told to keep, and its `rm -r` refusal reads `denied` |
| `copilot-exec-resume-close.1.0.119.stdout.jsonl` | the same session resumed from another working copy, as the close-out runs it: the launch's session id and the word, with no refusal |
| `copilot-exec-refused.1.0.119.stdout.jsonl` + `.stderr.txt` | a launch Copilot refused before the session ran (an empty HOME: no login): one `result` record, `exitCode` 1, and the message on stderr; it reads `error`. The exec fake's refused turn is held to its keys |
