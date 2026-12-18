#!/bin/sh
# tools/plugin-dist/publish.sh — commit the slim plugin tree onto the `plugin` branch.
#
# The Claude directory listing tracks the `plugin` branch, not `main` (see
# build.py for why). A release runs this after tagging:
#
#   sh tools/plugin-dist/publish.sh vX.Y.Z            # build and commit locally
#   sh tools/plugin-dist/publish.sh vX.Y.Z --push     # ...and push the branch
#
# It builds <ref> with build.py into a temporary directory, writes that tree as
# one new commit on refs/heads/plugin (parented on the branch's last commit, so
# the branch keeps its history), and pushes only with --push. It never checks
# anything out and never touches the working tree or index of this checkout.

set -eu

ref=${1:?usage: publish.sh <ref> [--push]}
push=${2:-}
case $push in '' | --push) ;; *) echo "publish.sh: unknown option $push" >&2; exit 2 ;; esac

repo=$(git rev-parse --show-toplevel)
gitdir=$(git -C "$repo" rev-parse --absolute-git-dir)
commit=$(git -C "$repo" rev-parse --verify "$ref^{commit}")
tmp=$(mktemp -d "${TMPDIR:-/tmp}/adlc-plugin.XXXXXX")
trap 'rm -rf "$tmp"' EXIT INT TERM

python3 "$repo/tools/plugin-dist/build.py" --ref "$commit" --out "$tmp/tree" >"$tmp/summary.json"

GIT_INDEX_FILE="$tmp/index"
export GIT_INDEX_FILE
# -f: a global or repository ignore rule must not drop a file the build wrote.
git --git-dir="$gitdir" --work-tree="$tmp/tree" -C "$tmp/tree" add -A -f .
tree=$(git -C "$repo" write-tree)
unset GIT_INDEX_FILE

parent=$(git -C "$repo" rev-parse -q --verify refs/heads/plugin || true)
if [ -n "$parent" ] && [ "$(git -C "$repo" rev-parse "$parent^{tree}")" = "$tree" ]; then
  echo "publish.sh: refs/heads/plugin already holds this tree; nothing to commit"
else
  msg="chore(plugin): build of $ref ($commit)"
  if [ -n "$parent" ]; then
    new=$(git -C "$repo" commit-tree "$tree" -p "$parent" -m "$msg")
  else
    new=$(git -C "$repo" commit-tree "$tree" -m "$msg")
  fi
  git -C "$repo" update-ref refs/heads/plugin "$new" ${parent:+"$parent"}
  echo "publish.sh: refs/heads/plugin is now $new"
fi
cat "$tmp/summary.json"

if [ "$push" = --push ]; then
  git -C "$repo" push origin refs/heads/plugin:refs/heads/plugin
fi
