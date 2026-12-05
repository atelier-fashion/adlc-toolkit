# Fixture: the benign twin of zsh-modifier.md (BUG-315) — nothing is flagged.

Every fenced line below is read alike by sh, bash and zsh: the variable is
braced, the colon is followed by something other than a letter, the text is
single-quoted or a comment, or the `$` is escaped.

```sh
ib=main; br=fix/x
git fetch origin "+refs/heads/${ib}:refs/remotes/origin/${ib}" "+refs/heads/${br}:refs/remotes/origin/${br}"
at="$base:$(git rev-parse --show-prefix)"
v="${name:-default}"; p="$dir:/usr/bin"; q="$x":tail
printf '%s\n' '$ib:refs is literal in single quotes'
printf '%s\n' "it's ${ib}:refs" "\$ib:refs"
# a comment naming "$ib:refs" is not run
echo "$$:pid"
```

End.
