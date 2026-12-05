# Feature Specification: verify-links reads parents by path in engine mode (ABI 0.6)

**Feature Branch**: `p14-engine-streaming-links`
**Input**: Tools#214; FAIR-bioHeaders-Tools specs/016-streaming-parent-paths (PR 1: FAIR-bioHeaders-Tools#283, merged as `395eb7f`); the follow-up list in specs/009 (the streaming, path-based parent API lifting `LINKS_BUFFER_LIMIT`).

Engine-mode `verify-links` reads the target and every parent into memory and hands the bytes to the engine, so its memory grows with the input. With a 174 MiB parent it peaked at 217 MiB against 35 MiB on the Python path, and runs over `LINKS_BUFFER_LIMIT` (256 MiB) took the Python path (`size-limit`). ABI 0.6 lets the engine read regular files by path in 1 MiB chunks.

## User Scenarios

### User Story 1: engine-mode verify-links uses about as little memory as the Python path (P1)

Under `BIOHEADERS_ENGINE=rust`, `verify-links` passes the target and the parents as paths, so its peak memory is close to the Python path's and no run is too large for the engine. The output, exit status and trace are the Python path's, as before.

### User Story 2: inputs the engine does not read stay on the Python path, traced (P1)

Standard input and any input that is not a regular file take the Python path, as before (`stdin`, `non-regular`, checked before anything is read). A file that cannot be opened or read, or that changes after the toolkit checked it (no longer a regular file, or another file saved over it during the run), also takes the Python path (`unreadable`, `changed`), which then fails or reads with its own text.

## Requirements

- **FR-001**: `REQUIRED_ABI` is `0.6`; `.github/engine-pin.json` names FAIR-bioHeaders-Tools `main` `395eb7f` (package version 0.5.0, ABI 0.6). `ENGINE_RELEASED` is false until a `core-v*` release has ABI 0.6, so the install hint says to build from the pinned commit.
- **FR-002**: `verify-links` in engine mode passes the target and each supported parent as a path. No input file is read into memory by the toolkit.
- **FR-003**: The `size-limit` fallback of `verify-links`, `LINKS_BUFFER_LIMIT` and `BIOHEADERS_ENGINE_LINKS_LIMIT` go. `size-limit` stays a fallback reason for `convert` and the header report.
- **FR-004**: An `OSError` from the engine call is the `unreadable` fallback; any `ValueError` from it (the engine's refusal of an input that is no longer a regular file, or was replaced during the call) is the `changed` fallback; neither depends on the message text. Nothing is printed before either.
- **FR-005**: The other fallbacks and the trace are unchanged.

## Success Criteria

- **SC-001**: Engine-mode `verify-links` on a 174 MiB parent peaks within 1.5 times the Python path's RSS.
- **SC-002**: Both suites (Python and engine mode) pass, and the engine trace check reports no divergence.

## Out of scope

- An engine release with ABI 0.6 (after FAIR-bioHeaders-Tools PR 3 clears `TOOLKIT_ABI_TRANSITION`).
