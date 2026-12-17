# Delegation CLIs (provider-agnostic)

Small command-line tools that let a Claude Code session delegate token-heavy
I/O work — bulk file reading, boilerplate generation, documentation diffs — to a
configured *delegate* model behind any OpenAI-compatible chat-completions
endpoint. The point is to keep Claude's context window focused on reasoning
while a cheap model does the mechanical reading and writing. Introduced by
REQ-412; made provider-agnostic by REQ-515.

The shipped defaults point at [Kimi K2.5](https://platform.moonshot.ai/)
(Moonshot AI), so an existing setup keeps working with zero changes. A new
adopter can point the same tools at any OpenAI-compatible provider (Ollama,
Groq, DeepSeek, an Anthropic OpenAI-compat key, etc.) via a config file or env
vars — see [Configuration](#configuration).

Commands:

- `adlc-read` — read one or more files and answer a question about them, returning a summary.
- `adlc-write` — generate boilerplate (tests, config, docstrings, repetitive patterns) to a target file.
- `extract-chat` — flatten a Claude Code session `.jsonl` transcript into plain text (feeds `adlc-read`).

> **Privacy & data governance:** `adlc-read` and `adlc-write` send file contents
> to the configured third-party endpoint. **Whether that transmission is
> permitted is the adopter's responsibility** — confirm your company's
> data-handling policy before enabling delegation. Only the basename of each
> path is included in the request — full filesystem paths stay local. Every real
> run prints a one-line stderr notice; silence it with `--no-warn` or
> `ADLC_DELEGATE_NO_WARN=1`. `extract-chat` is purely local and makes no API calls.

## Configuration

A "provider" is three values: a **base URL**, a **model name**, and the **name
of an env var** holding the API key (the key value itself is never stored in any
file). They are resolved by the following precedence (highest first):

| Precedence | Source | Keys |
|-----------:|--------|------|
| 1 | CLI flags | `--model`, `--base-url` |
| 2 | `ADLC_DELEGATE_*` env | `ADLC_DELEGATE_MODEL`, `ADLC_DELEGATE_BASE_URL`, `ADLC_DELEGATE_API_KEY_ENV` |
| 3 | config file | `delegate.base_url`, `delegate.model`, `delegate.api_key_env` |
| 4 | legacy key-env continuity | `MOONSHOT_API_KEY` / `KIMI_API_KEY` |
| 5 | shipped defaults | `https://api.moonshot.ai/v1`, `kimi-k2.6`, `MOONSHOT_API_KEY` |

The `enabled` flag follows this same order — rank 2 (`ADLC_DELEGATE_ENABLED`)
outranks rank 3 (the config file), which outranks rank 4 (a legacy key). It did
not before BUG-205, when a legacy key silently outranked the config file and an
explicit `enabled: false` never took effect.

### Opt-in (delegation is OFF by default)

On a fresh install delegation transmits nothing until you explicitly opt in.
Opt-in is satisfied by **any one** of:

- `ADLC_DELEGATE_ENABLED=1` in the environment, OR
- `enabled: true` under `delegate:` in the config file, OR
- an already-set legacy `KIMI_API_KEY` / `MOONSHOT_API_KEY` — key continuity for
  pre-config installs, **unless the config file says `enabled: false`**, which
  overrides it, **or the config file is malformed**, which refuses outright.

Setting only `ADLC_DELEGATE_BASE_URL` / `_MODEL` is **not** opt-in.

### The CLIs enforce this themselves

`adlc-read` and `adlc-write` refuse to transmit unless delegation is opted in, and
exit non-zero with an actionable message. This is deliberate redundancy with the
shell gate: the gate is **vendored per repo** (`.adlc/partials/delegate-gate.sh`,
sourced ahead of the toolkit copy), so a repo carrying a stale copy could otherwise
call straight through a correct opt-out. A control that lives only in the layer that
gets copied around is not a control (BUG-206).

The refusal fires before any provider resolution or network touch. `--dry-run`,
`--print-enabled`, and `--version` still work while delegation is off — a dry run
sends nothing, and the probes are how you diagnose a disabled setup.

Delegating skills already treat a non-zero exit as "fall back and read directly", so
a refusal degrades exactly like a missing binary.

### Who resolves opt-in (REQ-603)

One resolver, in Python: `_common.resolve_gate_verdict()`. The shell gate
(`partials/delegate-gate.sh`) may **withhold** delegation — an unresolvable binary,
or the `ADLC_DISABLE_DELEGATE` veto — but may never **grant** it. Every path that
concludes "delegated" goes through one `adlc-read --print-gate` call.

```
adlc-read --print-gate     # -> "<enabled> <reason>", e.g. "1 ok" or "0 disabled-via-env"
```

`--print-gate` exits 0 on every path including disabled: it reports, it never
refuses. `--print-enabled` keeps its `1`/`0` shape for callers that predate it, but is **not** byte-frozen: it inherited the fail-closed unreadable-config rule (BR-4 D5) — a config that exists but cannot be read now yields `0` where it yielded `1`.

The veto lives in both layers on purpose — a veto can only return *disabled*, so
the copies agree or abstain but cannot contradict, provided Python recognises at
least every input the shell does. Both test the literal `"1"`.

**Upgrade the gate and the CLI together.** An `adlc-read` predating `--print-gate`
makes the gate fail closed: delegation is off, safely but silently, reported as
`not-opted-in`.

```
adlc-read --print-family   # -> the configured `delegate.family`, e.g. "moonshot"
```

`--print-family` prints one family from the closed set (see the schema below) and
exits 0: `unknown` when the key is absent or the config is absent or malformed. It
is how a shell learns the reviewer family for the cross-family review (REQ-722),
without parsing YAML itself. It reports and never authorizes, so it works with
delegation off and with `ADLC_DISABLE_DELEGATE=1`, and makes no network call; a
caller that will transmit still asks `--print-gate`.

### Which `adlc-read` runs (REQ-609)

The gate resolves the binary by asking the **filesystem**, never the shell. It
walks `$PATH` itself and takes the first entry holding an executable *regular
file* named `adlc-read`; then `$HOME/bin/adlc-read`, and only when `$HOME` is
itself absolute. It never calls `command -v`, `type`, or `which`: those answer out
of the shell's own machinery — functions, aliases, the hash table — and none of
those is a statement about the filesystem (BUG-209).

**A `$PATH` entry that does not begin with `/` is rejected**, as is an empty entry.
A relative entry names whatever directory the caller happens to be sitting in,
which is not a property of the machine's install; a `PATH` of
`relative/bin:/abs/bin` with `adlc-read` only under `relative/bin` resolves to
nothing and the gate returns `2 no-binary`. `timeout(1)`, which bounds the probe,
is likewise taken from a fixed list of absolute paths and never from `$PATH`.

The result is exported as `ADLC_READ_BIN` and is an **absolute path or empty**.
Empty is a refusal for a call site to act on, not an invitation to resolve the
name a second time by a weaker rule — see `partials/delegate-gate.md`.

### The rc-file key read

`resolve_key` — on the path a real call and `adlc-read --print-gate` share, which
is why the probe reports what the call would do (LESSON-392) — falls back to
reading `export MOONSHOT_API_KEY="…"` out of `~/.zshrc`, `~/.bash_profile`, or
`~/.bashrc` when the environment is empty. This is the macOS
launchctl-propagation defense, and it applies **only** to the legacy default
Moonshot var; a custom provider's key var is expected to be set in the environment
directly. It never sources or evaluates the rc file — a narrow textual extraction
of the canonical non-indented `export VAR="…"` form (REQ-422 / LESSON-011).

The read opens by descriptor (`O_RDONLY | O_NONBLOCK`) and decides `S_ISREG` on
**the descriptor it actually opened**, so a `~/.zshrc` that is a fifo cannot block
it forever and a file swapped between `stat` and `open` cannot change what it
reads. It is bounded at **256 KiB** and, unlike the config cap, **truncates rather
than refusing**: an rc file is not a governance document, and a key export past a
quarter-megabyte of shell startup is not a shape worth failing a real machine
over. Its decode stays lossy for the same reason.

Note the asymmetry this creates, which is deliberate: `--print-gate` resolves the
key and so can report `0 disabled-via-config` on a machine where `--version` prints
`enabled: true`. `--version` reports the *opt-in cascade*; the gate additionally
requires that the key the cascade names can actually be found.

### Turning delegation off

Writing `enabled: false` under `delegate:` turns delegation off, and outranks
any legacy key in the environment. `export ADLC_DISABLE_DELEGATE=1` forces it off from
the environment, overriding everything including `ADLC_DELEGATE_ENABLED=1`.

An **absent** `enabled` key is not the same as `enabled: false`. Absence is a
default and yields to the key-continuity rule above; a written `false` is an
instruction and does not. Before BUG-205 the two were collapsed, so an exported
`MOONSHOT_API_KEY` re-enabled delegation on a machine whose config said `false`
— and since `install.sh` scaffolds a config containing exactly that line, that
was the default posture of any install with a key in the environment.

If you rely on a legacy key to opt in and your config carries the scaffolded
`enabled: false`, delegation is now **off**. Set `enabled: true` (or export
`ADLC_DELEGATE_ENABLED=1`) to turn it back on. Check which way a machine will
resolve with:

```
adlc-read --version      # prints the resolved `enabled:` value
```

### Config file

Default location `~/.claude/adlc/config.yml` (override with `ADLC_CONFIG`):

```yaml
delegate:
  enabled: true                       # true => opt in; false => opt OUT, and
                                      # outranks a legacy key. Absent => defer
                                      # to the key-continuity rule.
  base_url: "https://api.groq.com/openai/v1"
  model: "llama-3.3-70b-versatile"
  api_key_env: "GROQ_API_KEY"         # the NAME of an env var, never the key
  family: meta                        # the model's family, declared (see the
                                      # schema below). Absent => unknown.
```

`api_key_env` must be the **name** of an environment variable, in
`UPPER_SNAKE_CASE`. The value the whole cascade resolves to is validated —
including an `ADLC_DELEGATE_API_KEY_ENV` override, which outranks the file — so
a key pasted into either place is refused with an actionable error before any
network call. The refusal never echoes the offending value.

### The `delegate:` schema (REQ-609)

The file is parsed by **PyYAML** (`yaml.safe_load`, never `yaml.load`) behind a
**closed schema**. The `delegate:` section accepts exactly these five keys and
nothing else:

<!-- delegate-schema:start -->

| key | type | meaning |
|-----|------|---------|
| `enabled` | boolean | opt in (`true`) or opt OUT (`false`, which outranks a legacy key). Absent ⇒ defer to key continuity. |
| `model` | string | the model name a real call sends |
| `base_url` | string | the OpenAI-compatible chat-completions endpoint |
| `api_key_env` | string | the **NAME** of the env var holding the key, never the key |
| `family` | string, one of a closed set | the declared model family of the configured `model`: exactly one of `anthropic`, `openai`, `moonshot`, `google`, `meta`, `other`, `unknown` (`tools/delegate/model_family.py`). Absent ⇒ `unknown`. Never inferred from `model` or `base_url`. An `ADLC_DELEGATE_MODEL` or `ADLC_DELEGATE_BASE_URL` override that differs from the file makes `--print-family` report `unknown`, because the declaration describes the model the file names (REQ-722). |

<!-- delegate-schema:end -->

The section is validated, not scanned. Anything the schema does not recognise is
**refused** — the file is reported malformed and delegation is off — rather than
skipped:

- an **unknown key** under `delegate:`, `enbaled: false` included. A typo silently
  ignored is an exfiltration the operator wrote down and did not get (LESSON-483);
  forward compatibility can be versioned when there is a second schema revision.
- a **`family` outside its set**: a case variant (`Anthropic`), a model name
  (`kimi-k2.6`) or any other string, and any non-string. Compared by equality only,
  so nothing is read out of a near miss (REQ-722 BR-2).
- a **non-boolean `enabled`**. `enabled: "false"` is the *string* `"false"`, which
  Python treats as true; it is refused as ambiguous rather than lowercased into an
  opt-out nobody wrote. YAML 1.1 spellings (`yes`, `no`, `on`, `off`) do arrive as
  booleans and are accepted.
- a **nested mapping or sequence** anywhere under `delegate:`. A nested block
  hoisting `enabled: true` over a written `false` was a real fail-open.
- a **repeated key anywhere in the document**, `delegate:` itself included. PyYAML's
  default loader silently keeps the last one; in a governance file that is a silent
  override, so a custom loader raises and the refusal names the key and its line.
  The refusal is **whole-document** — a duplicate under `forge:` makes the delegate
  section malformed too — because one loader gives one verdict.

`tools/adlc/forge_config.py` reads the `forge:` section of the same document
through the same loader, so a multi-section config cannot lock one consumer out
by the other's rule. The `agents:` block still has its own reader in
`tools/adlc/agents_render.py` — schemas for the other sections are out of scope
here, and only `delegate:` carries a strict one today.

Structural limits, both unconditional:

| limit | value | on breach |
|-------|-------|-----------|
| config file size | **64 KiB** | refused (`over-cap`) — a truncated YAML document can still parse, so the cap cannot be conditional on parseability |
| rc-file key read | **256 KiB** | truncated, not refused (see below) |

Also refused: a non-regular file at the path with **no exceptions** — a directory,
a fifo, a device node. `ADLC_CONFIG=/dev/null` used to mean *absence*, which fell
through to legacy-key continuity and turned delegation **on** (BUG-205's shape). A
dangling symlink is malformed; only a genuinely missing path is *absent*.

An **empty file, or one holding only comments, is not a refusal** — it parses to a
null document, which is treated exactly like a mapping with no `delegate:` key:
*unconfigured*, so key continuity may still apply. An operator who created the file
and wrote nothing has not opted out, and anyone able to truncate the file could
equally have written `enabled: true` into it. Likewise a config carrying only a
`forge:` section leaves delegation unconfigured rather than locking it out.

### PyYAML is a hard dependency of the delegate venv

`pyyaml` is pinned in `tools/delegate/requirements.txt` (floor `>=6.0`, pinned at
the tested `==6.0.3`) and installed into `~/.claude/delegate-venv` by the
installer. The import is **lazy** — `--help`, and a `--version` on a machine with
no config file, never pay for it.

If PyYAML is not importable at runtime the outcome is `malformed` /
`dependency-missing`, one stderr line names the package and the interpreter, and
the delegate CLIs **fail closed**: a partial install never falls through to "no
config found". `adlc doctor`'s `pyyaml` check reports whether it imports in the
interpreter `adlc` itself runs under, with a copy-pasteable fix. The one carve-out
is `tools/adlc/forge_config.py`, which treats *that single reason* as unconfigured
after the same stderr line — a missing parser is a statement about the machine's
install, not about the file, and `forge.auth` never carries authority. Every other
malformed reason refuses for both consumers.

To get PyYAML into an existing venv, re-run the installer:

```bash
./install.sh --with-delegation          # or: bash tools/delegate/install.sh
```

## Setup

1. **Get an API key** for your provider (the default is a Moonshot key from
   <https://platform.moonshot.ai/> → Console → API Keys).
2. **Run the installer:**
   ```bash
   bash tools/delegate/install.sh
   ```
   This creates a Python venv at `~/.claude/delegate-venv`, installs the `openai`
   client and `pyyaml` into it, writes wrapper scripts to `~/bin/` (for `adlc-read`,
   `adlc-write`, `extract-chat`), adds
   `~/bin` to your `PATH`, appends the routing block to `~/.claude/CLAUDE.md`,
   and adds the commands to the allowlist in `~/.claude/settings.json`. It is
   idempotent — safe to re-run.
3. **Set your API key** in your shell rc (the installer does not write it):
   ```bash
   export MOONSHOT_API_KEY="sk-..."      # or your provider's key var
   ```
4. **Restart your shell** (or `source ~/.zshrc`) so `PATH` and the env var take effect.

## Usage

```bash
# Ask a question across one or more files
adlc-read --paths src/foo.py src/bar.py --question "How does foo call bar? Summarize the data flow."

# Override the provider per-invocation
adlc-read --paths notes.md --question "summarize" --model some-model --base-url https://host/v1

# Generate boilerplate to a file
adlc-write --spec "pytest tests for the parse_args function" --context src/cli.py --target tests/test_cli.py
adlc-write --spec "..." --context ref.py --target out.py --force   # overwrite an existing target

# Flatten a session transcript to plain text
extract-chat ~/.claude/projects/<proj>/<session>.jsonl -o /tmp/chat.txt
```

### Transcript formats (`extract-chat --format`)

`/wrapup` chooses the format from the session sidecar `.adlc/.session/<id>`, which the
`session-record` hook writes, or from the harness root the transcript was found under.

`--format` names the harness that wrote the transcript. It accepts `claude`,
`codex`, `copilot`, `gemini` and `antigravity`; omitting it means `claude`, so every
existing call is unchanged. An unknown value exits 2 and names the accepted values.

**Only `claude` is proven.** A format gets a parser only with a transcript captured
from a real session on that harness, kept in `tests/fixtures/transcripts/` with its
expected output and a provenance note. The other four values exist so `/wrapup` can
pass a session's harness through unchanged: each exits 1 with one stderr line,
before the input is opened, and writes nothing to `-o`.

The output is `## Human` and `## Assistant` sections. Tool calls, tool results,
images, data URIs and raw base64 are dropped. So is any record whose `type` is
present and is neither `user` nor `assistant`, before its `message` is read: Claude
Code's `api-request-blob` records hold injected context in a user-role `message`,
which would otherwise come out as `## Human` text. A record with no `type` still
parses.

### Output budget (`--max-tokens`)

Both delegate CLIs default `--max-tokens` to **20000**, from one shared constant
(`_common.DEFAULT_MAX_TOKENS`) so the two cannot drift apart again. On reasoning
models the cap covers **reasoning and output together** — `kimi-k2.6` spends most
of it thinking before the first output token — and the reasoning cost of an
*identical* request varies roughly 2x between runs. So no fixed number is enough
every time, and the CLIs do not pretend otherwise:

- A response that stops because it hit the cap (`finish_reason=length`) is a
  **failure**, whether or not output had already been emitted. The partial output
  is discarded, not printed and not written to `--target`. The message names the
  cap, how much was emitted before the cutoff, and the reasoning-token count when
  the provider reports one. Re-run with a higher `--max-tokens`.
- A response that finishes for any *other* reason with nothing to return names
  that reason (`stop`, `content_filter`, …) instead of blaming `--max-tokens`.

Before BUG-213, `adlc-read` defaulted to 8192 and `adlc-write` to 16384, both set
for a non-reasoning model; a run that hit the cap with output already emitted was
returned as if complete — and on the write path, written to disk under `wrote:`,
replacing a good file under `--force`. If a script depended on the old defaults
it will only notice by getting a whole answer where it previously got a partial
one.

### Version & resolved provider (`--version`)

All three CLIs accept `--version` (or `-V`). It is scanned out of the arguments
*before* parsing, so it needs no other arguments (`adlc-write --version` works
without `--spec`/`--target`), and it runs before every guard — no network call,
no API key, no config file, and no `openai` SDK required. The scan is
value-aware: it only matches `--version`/`-V` in *flag* position, so
`adlc-read --question -V` asks about the string `-V` (and gets argparse's own
error) rather than silently printing the version, and it stops at `--`.

`adlc-read` and `adlc-write` also print the provider a **real call would
resolve**, through the same resolver and the same precedence table as above — so
it answers "which endpoint is this install actually talking to?" without reading
the config file, the environment, and `_common.py` by hand. That includes
rank 1: `--model` / `--base-url` passed alongside `--version` are reflected in
the output, in both the `--model VALUE` and `--model=VALUE` forms. The API key
**value** is never read or printed; only the *name* of the env var holding it:

```bash
$ adlc-read --version
adlc-toolkit <version>
base_url: https://api.groq.com/openai/v1
model: llama-3.3-70b-versatile
api_key_env: GROQ_API_KEY
enabled: true
```

`extract-chat` has no provider config, so it prints the version line only:

```bash
$ extract-chat --version
adlc-toolkit <version>
```

The output is a stable, machine-parseable contract (exit 0, stdout): the first
line is always `adlc-toolkit <version>` — the first line of the repo `VERSION`
file, resolved from the script's own location, so it reports the toolkit's
version and not anything derived from the directory you ran it in (nor, when the
toolkit is vendored inside another git repo, that host repo's version) —
followed by exactly the `base_url`, `model`, `api_key_env`, and `enabled`
(`true`/`false`) lines. When a config file exists, a `family:` line follows them
with the declared family (`unknown` when the file has no `family` key or cannot be
read); with no config file there is no `family:` line (REQ-722).

If the printed `base_url` carries credentials (`https://user:pass@host/v1`), the
userinfo is redacted to `***@host` **on the print path only** — the real call
still receives the URL intact.

If provider resolution is **refused** — the resolved `api_key_env` is a key
value rather than an `UPPER_SNAKE_CASE` env var name, whether it came from the
config file or from `ADLC_DELEGATE_API_KEY_ENV` — `--version` never crashes with
a traceback. It prints the version line plus a single diagnostic line in place
of the config block, and still exits 0. The refused value is never echoed back:

```bash
$ adlc-read --version
adlc-toolkit <version>
config_error: config 'delegate.api_key_env' must be the NAME of an environment variable (e.g. MY_PROVIDER_KEY), not a key value. ...
```

A config file that simply cannot be *parsed* is a different case. Since REQ-609 it
is a **refusal of the opt-in**: the file yields no usable `delegate:` keys, the
gate reports `disabled-via-config`, and `--version` prints `enabled: false`. But
the provider block still shows the shipped defaults with **no** `config_error:`
line, because `config_error:` marks a *written value* that was refused — a key
pasted into `api_key_env` — and not "the file is unreadable". The two are
different operator problems and the output distinguishes them.

## Run-outcome telemetry (REQ-648)

A second log, separate from the delegation log, holds one JSON line per pipeline
terminal: `$ADLC_RUN_OUTCOMES_LOG`, default `~/Library/Logs/adlc-run-outcomes.log`,
created mode 0600. Unlike the delegation tools these need only the system
`python3` (stdlib), not the delegate venv, and they work with delegation off.

| Tool | Role |
|---|---|
| `run_outcome.py` | Derives the line from the primary-path `pipeline-state.json` (`emit`), and writes the state keys it reads: `record-harness` (once, at `/proceed` Step 0), `record-validate` (absolute, monotone attempt count), `record-verify` (normalised Phase-5 findings; it keeps the panel route's `verify.panel`, REQ-745), `record-lessons-written` (`/wrapup`, end of Step 4), and for engines without a Gate Protocol of their own `record-phase` (a `phaseHistory` completion entry, or `--start` for `startedAt`) and `record-agent-usage` (validated `agentUsage` entries, `--replace <agent>` for a whole-transcript writer). Every count, class, retry total and per-phase second is computed here, never by the model (REQ-742: `phaseSeconds` from `startedAt` and `phaseHistory`, read from the worktree copy when the primary-path copy has none; `phaseAgents` from `agentUsage`). |
| `emit-run-outcome.sh` | The call-site wrapper (`"$DELEGATE_TOOLS"/emit-run-outcome.sh`). Emits and appends under `umask 077`, or passes a `record-*` subcommand through. **Always exits 0**: a failure is one `run-outcome: <reason>` line on stderr, never a blocked pipeline. Execute it; never source it. |
| `check-run-outcomes.sh` | The reader. `--recurrence --reqs REQ-a,REQ-b` prints `<class>\t<k>\t<N>\t<tier>` per defect class over the latest line of each listed REQ, then a `no-record` row for each REQ with no line (`/sprint`'s Recurrence section). The default `--window <N>d` prints a TSV grouped by `toolkit_version` (`/analyze` Step 1.10), whose last column, `rejected`, counts the runs declined at the merge gate: no log is no output, a log with nothing in the window is `no runs in <N>d window`, and a log none of whose lines parse exits 1. `--cost [--window <N>d]` (REQ-742) prints one row per phase 0–8 over the latest line per REQ: `phase runs median_s p90_s median_tokens` (median of an even count floored, p90 nearest-rank, `-` for unknown tokens), or `<phase>\tno data`; every other mode ignores the two objects. `--skips [--window <N>d]` (REQ-745) prints `<agent>\t<skips>\t<runs>` for the four routable reviewers over the latest line per REQ, from its `panelSkips` (the Phase-5 panel route's skips, summed over repos, which `emit` writes after `phaseAgents` whenever `verify.panel` is a non-empty list, a run with no skip counting `"0"` for each); same exit contract as `--cost`, and every other mode ignores `panelSkips`. |

`terminal` is one of `merged`, `pr-ready`, `blocked`, `failed` and `rejected`.
`blocked_reason` is empty, or one of `validation-exhausted`,
`reflector-questions`, `merge-conflict`, `merge-unverified`, `close-out-failed`,
`cross-family-dispositions` (the workflow engine's Phase-6 disposition refusal, REQ-722),
`arbiter-dispute` (a solo run's halt #5, the fixer disputing an `upheld` arbiter verdict, REQ-723),
`arbiter-verdicts` (the workflow engine's Phase-6 hold when `arbiter.py check` refuses, REQ-723),
`adversary-questions` (halt #2 raised in Phase 1 by the spec attack's open questions, REQ-740),
`adversary-findings` (the workflow engine's hold when the spec-attack record does not bind, REQ-740),
`setup-error`, `no-worktree`, `no-pr`, `aborted` and `other`. Only the exec
engine writes `rejected` (a person declined the PR at its merge gate) and
`aborted` (its `abort` verb ended the run, with `terminal` `failed`) (REQ-719):
`emit` refuses `rejected` with any other `--engine` as a usage error, a
`rejected` line's `blocked_reason` is always empty, and `aborted` from any other
`--engine` is written as `other`, so a session's own line cannot claim an
operator's abort. A run rejected before
REQ-719 stays recorded `failed` / `other`.

The record is flat (every value a string, counts as quoted decimals or `-`), so
it is read with `awk`, never `jq`. A finding's `class` is a lesson id, a
reviewer-emitted pattern name, or a `title-slug:` fallback, validated by regex
rather than redacted, because the redaction chain would rewrite a slug such as
`task-ordering-race` (it contains `sk-` and twenty more characters).
`emit-telemetry.sh` and `check-delegation.sh` are not involved.

## Bake-off tools (REQ-741)

`/innovate REQ-xxx` runs competing teams on one validated spec. The models draft
the brief, write the gate suite, build the entries and judge them. These two
tools decide everything with a right answer. Like the run-outcome tools they need
only the system `python3` (stdlib), and they work with delegation off. Both keep
their record in the `innovate` object of the primary-path `pipeline-state.json`,
and every subcommand except `preflight`, `brief` and `roster` takes `--state <that
file>`. Each module's docstring is the full reference.

| Tool | Role |
|---|---|
| `innovate.py` | The bake-off record and its lifecycle. **Refusals:** `preflight` (BR-1, BR-7, BR-22: the REQ id, a non-interactive caller, a harness with no subagent dispatch, a cross-repo config, a complete or in-flight REQ, phases past 1), `brief` (every missing or bad field of `## Innovation Brief`), `roster` (`innovate.teams`, refused outside 2 to 4, never clamped). **Halts:** `begin`, `halt`, `answer` (refused unless its key is the pending halt, LESSON-959), `resume`. **Sizing** (REQ-749): `size` (the separable criteria, and whether a sizer runs), `size-prompt`, `size-record` (checks the sizer's reply; an invalid one is recorded `skipped`), `apply-sizing` (the proposed stances into the brief, read back with the one parser). **Setup:** `start`, `phase1-plan`, `rewind`, `phase1-done`, `cost`, `prepare-gate`, `prepare-teams`. **Teams:** `team-prompt`, `check-prompts` (no prompt names another team's worktree or branch), `teams-todo`, `team-done`. **The mark** `/proceed` and `/sprint` honour: `guard`, `stop`, `release`, `status`, `branches`. **Judging:** `mechanical-done`, `attack` (the adversary's diff-lens reply), `scorecard` (ranks `benchmark:` and `test:` criteria itself from the gate's recorded values, REQ-750; checks every citation of the comparator's `review:` values, ranks `unverified` ones last, computes totals and the recommendation; with no `review:` criterion it takes no `--input`; `--print` shows the side-by-side table). **The end:** `pick`, `ship` (a fast-forward of the REQ branch, then Phases 2 to 4 recorded), `findings`, `report` (`innovation-report.md`), `cleanup` (removes a worktree only when its branch is on `origin` at its local head), `finish`. Runs `git` only, as an argv list with no shell. |
| `innovate_gate.py` | The only toolkit code that runs a test or benchmark. `gate-check` runs the tester's suite on the gate commit and refuses it as a gate when a test passes, cannot load, is skipped or is not an assertion failure, or when the manifest and the commit disagree; on a pass it records the gate and a baseline of the existing suite. `entry-check --stance N` runs the mechanical gate on one entry and eliminates it with `gate-files-changed`, `acceptance-failed`, `existing-tests-failed` or `benchmark-failed`, or records it `surviving`. It reads `gate-manifest.json` with `git cat-file` at the gate commit, never from a worktree an entry controls, and runs the commands it names with no shell. |

Exit codes follow `spec_attack.py` in both: **0** ok; **1** a refusal, a failed
check or an elimination, one reason per line; **2** usage, a state file that cannot
be read or written, or a step out of order; **3** an invalid model reply
(`innovate.py attack` and `scorecard` only).

## CLAUDE.md routing block

`install.sh` appends the canonical routing block to `~/.claude/CLAUDE.md`, and
skips the append if the `delegate-routing:start` marker (or the legacy
`kimi-delegation:start` marker from a pre-REQ-522 install) is already present so
re-running is safe.

<!-- Canonical routing block lives at claude-md-routing.txt — hash-pinned at claude-md-routing.txt.sha256 -->

The block content (including its `<!-- delegate-routing:start -->` /
`<!-- delegate-routing:end -->` HTML-comment markers) is the verbatim contents
of [`claude-md-routing.txt`](claude-md-routing.txt). To preview what gets
appended, `cat` that file.

### Updating the Claude routing block

The routing block is hash-pinned (REQ-426 BR-1 / ADR-1) so a casual edit
to the canonical file cannot silently change every developer's
`~/.claude/CLAUDE.md` on the next `install.sh` run. Workflow:

1. Edit `tools/delegate/claude-md-routing.txt` with the new content.
2. Regenerate the pin (match install.sh's hashing — it hashes the file content
   with trailing newlines collapsed to one):

   ```sh
   ROUTING_CONTENT=$(cat tools/delegate/claude-md-routing.txt)
   printf '%s\n' "$ROUTING_CONTENT" | shasum -a 256 | awk '{print $1}' > tools/delegate/claude-md-routing.txt.sha256
   ```

   (Use `sha256sum` instead of `shasum -a 256` on Linux — both produce the
   same hex digest.)
3. Commit both files in the same PR. Reviewers see the diff in both, so a
   stealth edit to the .txt without bumping the .sha256 is impossible to land.

`install.sh` recomputes the hash of the .txt at install time and refuses
to modify `~/.claude/CLAUDE.md` if the digest does not match the pinned
value. The marker-guarded append (no double-injection) is unchanged.

### Updating dependencies

Python dependencies for the venv are pinned in `tools/delegate/requirements.txt`
with exact `==` versions for reproducibility (REQ-416 BR-6/BR-7). `install.sh`
installs strictly from that file — there is no `--upgrade` flag, so re-running
the installer will not silently pull a newer `openai` SDK that breaks the CLIs.

To bump a pinned version:

1. Open a hotfix REQ (the pinned API surface is part of the toolkit contract —
   a bump that changes call shapes is a real change worth tracking).
2. Edit `tools/delegate/requirements.txt` to the new pin.
3. Delete `~/.claude/delegate-venv` and re-run `bash tools/delegate/install.sh` on a
   clean state to verify the new pin installs cleanly.
4. Run the `tools/delegate/tests/` pytest suite against the new venv.
5. Land the bump with the rest of the hotfix.

### Troubleshooting

- **GUI-launched Claude Code can't see `MOONSHOT_API_KEY`** — usually self-heals via the
  LaunchAgent below, but `adlc-read` also has a last-resort rc-file fallback that reads the
  default Moonshot key directly from `~/.zshrc` (or `~/.bash_profile` / `~/.bashrc`) when the
  env is empty. As long as the export is in one of those files, the default-provider tools
  work regardless of how Claude Code was launched. (Custom provider key vars are expected to
  be set in the environment directly.)
- **The LaunchAgent** — `install.sh` installs `com.adlc-toolkit.delegate-setenv` that runs at
  every login and re-populates the launchctl session env from your rc. If you change the
  key in `~/.zshrc` mid-session, run `launchctl setenv MOONSHOT_API_KEY "$MOONSHOT_API_KEY"`
  once to update the current session (or log out + back in).
- **bash login shell?** `install.sh` writes the PATH entry to `~/.bash_profile` (not
  `~/.zshrc`) when your login shell is bash. If you previously hand-edited `~/.zshrc`
  and you're on bash, either copy the lines to `~/.bash_profile` or run
  `chsh -s /bin/zsh` and restart Terminal.app for the change to take effect.
- **Linux** — the venv, CLIs, gate, and telemetry all work on Linux. The macOS-only
  launchctl / LaunchAgent steps are skipped with a notice (not a failure) when `launchctl`
  is absent; set your key var in the environment the usual way.
- **Inspect the LaunchAgent** — `launchctl list | grep adlc-toolkit` confirms it's
  loaded; `cat ~/Library/Logs/delegate-launchctl-setenv.log` shows what it did at the last
  login (path checked, key length — never the key value itself).
- **`.in` files** — `tools/delegate/*.in` are install-time templates. `install.sh` copies and
  substitutes (`__HOME__` → your `$HOME`) into the deployed locations. Do not run them in
  place; edit the `.in` source and re-run `install.sh`.
- **Security trade-off (deliberate)** — once the launchctl session env has the key, ANY
  GUI app the user launches can read it via `launchctl getenv` or its own process env.
  This is the cost of making GUI-launched Claude Code see the key. A compromised
  user-space process can already read `~/.zshrc`; this widens that exposure modestly.
