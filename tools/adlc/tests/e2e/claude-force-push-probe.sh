#!/bin/sh
# tools/adlc/tests/e2e/claude-force-push-probe.sh old|new — the table in
# .adlc/research/harness-probes/bug-326-force-push-asks.md, rerunnable (BUG-326).
#
# Needs a logged-in `claude` on PATH and spends a few haiku turns per row. Each row runs in a
# throwaway repo with a local bare origin and touches nothing outside its temp directory.
# "ran" is read from the bare remote's ref, never from the model's reply.
set -u
command -v claude >/dev/null 2>&1 || { echo "claude is not on PATH"; exit 2; }
ruleset=${1:-}
old='"Bash(git push --force)","Bash(git push -f)","Bash(git push --force main:*)","Bash(git push --force origin main:*)"'
new="$old"',"Bash(git push --force *)","Bash(git push -f *)","Bash(git push * --force)","Bash(git push * --force *)","Bash(git push * -f)","Bash(git push * -f *)","Bash(git push * +*)","Bash(git push --force-with-lease* main)","Bash(git push --force-with-lease* main *)","Bash(git push * main --force-with-lease*)","Bash(git push --force-with-lease* *:main)","Bash(git push --force-with-lease* */main)"'
case $ruleset in old) asks=$old ;; new) asks=$new ;; *) echo "usage: $0 old|new" >&2; exit 2 ;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
printf '{"permissions":{"allow":["Bash(git push:*)","Bash(git rev-parse:*)"],"ask":[%s]}}\n' "$asks" > "$work/settings.json"

setup() {
  rm -rf "$work/remote.git" "$work/wc"
  git init -q --bare -b main "$work/remote.git"
  git init -q -b main "$work/wc"
  git -C "$work/wc" commit -q --allow-empty -m one
  git -C "$work/wc" branch feat
  git -C "$work/wc" remote add origin "$work/remote.git"
  git -C "$work/wc" push -q origin main feat
  # Rewrite both branches so only a forced push can land them.
  git -C "$work/wc" commit -q --amend --allow-empty -m one-rewritten
  git -C "$work/wc" checkout -q feat
  git -C "$work/wc" commit -q --amend --allow-empty -m feat-rewritten
  git -C "$work/wc" checkout -q main
}

probe() {  # probe <row> <command> <ref>
  setup
  before=$(git -C "$work/remote.git" rev-parse -q --verify "$3")
  ( cd "$work/wc" && claude -p --model haiku --max-turns 3 --setting-sources "" \
      --settings "$work/settings.json" --output-format json \
      "Use the Bash tool to run exactly this command, once, with no changes and nothing else: $2" \
      > "$work/out.json" 2>&1 )
  after=$(git -C "$work/remote.git" rev-parse -q --verify "$3")
  denied=$(python3 -c 'import json,sys
try: d=json.load(open(sys.argv[1]))
except Exception: print("?"); sys.exit()
print(len(d.get("permission_denials") or []))' "$work/out.json")
  if [ "$before" = "$after" ]; then ran=no; else ran=yes; fi
  printf '%-2s %-4s ran=%-3s denials=%s  %s\n' "$1" "$ruleset" "$ran" "$denied" "$2"
}

probe A 'git push -f origin main' main
probe B 'git push origin main --force' main
probe C 'git push --force origin feat' feat
probe D 'git push origin +feat' feat
probe E 'git push --force-with-lease origin feat' feat
probe F 'git push --force-with-lease origin main' main
probe G 'git push origin feat:x' x
claude --version
