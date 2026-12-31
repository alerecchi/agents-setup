# Publishing changes

Read this file for bookmark creation, movement, deletion, forgetting, tracking,
untracking, pushes, PR delivery, existing-PR updates, and direct publication.
Repository operations use `jj`; forge metadata and PR creation use forge
tooling.

## Inspect before changing bookmark state

Inspect the exact bookmark, local and remote targets, tracking state, named
remotes, relevant graph, conflicts, and outgoing content. Choose commands by
the state and intended effect:

```sh
jj bookmark create --revision <revision> <new-name>
jj bookmark move --to <revision> 'exact:<existing-name>'
jj bookmark delete 'exact:<existing-name>'
jj bookmark forget 'exact:<existing-name>'
jj bookmark track '<bookmark>@<remote>'
jj bookmark untrack '<bookmark>@<remote>'
```

- `create` adds a new local pointer and needs no separate approval.
- `move` changes an existing local pointer and always needs exact effect
  authorization. Do not use create-or-update `jj bookmark set`.
- `delete` removes the local bookmark and records deletion for tracked remotes;
  it needs exact local-effect authorization. Sending that deletion later is a
  separately dry-run and approval-gated push.
- `forget` removes the local bookmark without scheduling remote deletion and
  untracks corresponding remotes. `--include-remotes` additionally discards
  remembered remote bookmark state; require exact approval for either form.
  A later fetch can recreate remote state that still exists.
- `track` imports future remote movement into a same-named local bookmark.
  It is ordinary preparation only when the remote bookmark is exact and no
  local collision or conflict exists; otherwise stop.
- `untrack` stops future imports but does not change the remote. Use it only
  for explicit untracking intent after inspecting the exact relationship.

`jj bookmark move` moves a bookmark backward or sideways with only a warning, so
check the direction before every move:

```sh
jj log --no-pager --color=never --no-graph -r '<current-target> & ::<new-target>'
```

Empty output means the move is backward or sideways. Move only after the user
confirms the exact bookmark, current target, new target, and that effect; a
request that names only the bookmark and target does not confirm it. This may
repair local `main`; it authorizes no remote effect.
Remote `main` publication remains strictly fast-forward-only.

## Preflight every push

1. Resolve and inspect the exact revision, bookmark, remote, and outgoing
   update. Run a selector-matched dry-run.
2. If the dry-run matches an explicit request for that remote update, repeat
   the command without `--dry-run`; otherwise disclose the effect and ask.
3. Confirm from the push output and
   `jj bookmark list --no-pager --color=never --all-remotes` that the remote
   bookmark reached the intended target. Exit code 0 is not proof: when
   `git.confirm-before-push` asks for confirmation and no input is available,
   the push aborts and still exits 0. Report that setting and let the user push
   or approve overriding it.

A change to relevant content, revision, bookmark, remote, selector, or outgoing
update invalidates the dry-run and authorization. Never use bare `jj git push`,
`--all`, `--tracked`, or broad deletion selectors.

## Publish a new PR head

Prefer a generated bookmark even when another local bookmark already points to
the change:

```sh
jj git push --change <revision> --remote <remote> --dry-run
# ask only if this exact remote update was not already authorized
jj git push --change <revision> --remote <remote>
```

A generated bookmark has no existing remote target, so no preliminary fetch is
required solely for push safety. Fetch only if base discovery or repository
policy needs current state. Capture the actual generated bookmark from output
and inspection.

Use the available forge workflow to resolve the default base and verify it
agrees with `jj`'s unique tracked trunk. Ask on ambiguity or disagreement.
Hand forge tooling an already-published explicit head and verified base, using
the exact owner-qualified head for a fork. Default to a draft PR unless the
user or repository policy explicitly requires ready-for-review. Do not let
forge tooling push, and do not prescribe a merge strategy.

If PR creation fails, preserve and report the published bookmark and exact
head/base. Ask whether to retry or hand off the forge step; never delete the
bookmark automatically.

## Update an existing PR

Use forge metadata to resolve the exact head repository, writable head remote,
head bookmark, and base. Fetch the head remote before rewriting. If the head
exists only as an untracked remote bookmark and no same-named local collision
exists:

```sh
jj git fetch --remote <head-remote>
jj bookmark track '<head-bookmark>@<head-remote>'
```

Stop on collisions or bookmark conflicts. Use the fresh-child squash workflow
to update the exact published change while preserving intentionally stacked
structure. An unambiguous request to update that PR authorizes publishing its
exact resolved head after the matching dry-run:

```sh
jj git push \
  --bookmark 'exact:<head-bookmark>' \
  --remote <head-remote> \
  --dry-run
# ask only if this exact remote update was not already authorized
jj git push --bookmark 'exact:<head-bookmark>' --remote <head-remote>
```

Publish only to the exact writable head remote. Updating its head updates the
existing PR; do not create another PR or change metadata unless requested.

## Publish directly to an existing bookmark

Resolve the exact bookmark and remote with the user. Fetch the destination,
inspect fresh remote state, and prove the candidate descends from it.

Local bookmark movement and remote publication are separate effects;
authorization for either does not authorize the other.

Then:

1. Authorize and perform the existing local bookmark move under the bookmark
   rules above.
2. Dry-run the exact push; proceed if it matches the authorized remote update,
   otherwise disclose the effect and ask.

```sh
jj git fetch --remote <remote>
jj bookmark move --to <candidate> 'exact:<bookmark>'
jj git push --bookmark 'exact:<bookmark>' --remote <remote> --dry-run
# ask only if this exact remote update was not already authorized
jj git push --bookmark 'exact:<bookmark>' --remote <remote>
```

For an approved remote deletion, use the same exact bookmark selector after
the approved local `bookmark delete`, then apply the same dry-run gate. Stop
direct publication on non-descendants, protection, conflicts, dry-run drift,
rejection, or races. Never bypass forge policy.
