# Handling version differences

Read this file when `jj --version` does not report exact stable version
`jj 0.45.1`, the only version supported by this skill release.

Run `jj --version` once per task and reuse the result. On an exact match,
continue silently. On any older, newer, nightly, or otherwise different
version:

1. Report the installed and supported versions once.
2. Do not install, upgrade, downgrade, browse, or guess.
3. Before each required `jj` command, use only that installed binary's focused
   help to establish its exact syntax, selectors, effects, and
   non-interactivity.
4. Continue when installed help establishes the selected operation safely.
5. Stop only an operation whose syntax or effect cannot be established; other
   safe work may continue.

Use installed help at the relevant depth, for example:

```sh
jj help <command>
jj help git <command>
jj help bookmark <command>
jj help workspace <command>
```

Do not turn a mismatch into general command discovery. The fallback validates
only the operation already selected by this skill. Report a skipped operation
and the missing or incompatible capability as requiring a skill update.
