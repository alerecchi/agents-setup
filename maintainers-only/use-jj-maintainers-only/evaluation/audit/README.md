# Supported-version audit evidence

This evidence is maintainer-only and intentionally outside the runtime package.
The runtime text was freshly reconciled on 2026-07-29 against the official
`jj` v0.43.0 release, official Jujutsu concepts/reference material, and the
installed `jj 0.43.0` binary's focused help.

The release page establishes the exact source tag and identifies v0.43.0
changes relevant to this playbook, including bookmark track/untrack pattern
syntax and rewritten-change behavior during fetch. The official docs provide
semantic context for conflicts, bookmarks, working copies, and operation-log
recovery. Exact syntax and option support is gated by the installed-help hashes
in `jj-0.43.0-audit.json`.

The complete release gate verifies the audit record before running any
clean-room live evaluation. A version refresh must replace this evidence; it
must not silently bless another binary with these hashes.

