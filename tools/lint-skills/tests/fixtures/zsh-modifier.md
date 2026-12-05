# Fixture: an unbraced `$name:` followed by a letter in a shell fence (BUG-315).

zsh reads `$ib:r` as a modifier on the expansion, so each fenced line marked
FLAG below must be flagged (`zsh-modifier`), whatever the fence's label: the
label does not choose the shell that runs the block. The prose line
"+refs/heads/$ib:refs/remotes/origin/$ib" outside a fence is not flagged.

```sh
ib=main; br=fix/x
git fetch origin "+refs/heads/$ib:refs/remotes/origin/$ib"  # FLAG-SH
```

```bash
printf '%s\n' "$br:t"  # FLAG-BASH
```

```shell
scp file $host:tmp/  # FLAG-SHELL
```

End.
