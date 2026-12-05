# Plan: verify-links by path (ABI 0.6)

- `_engine.py`: `REQUIRED_ABI = "0.6"`, `ENGINE_COMMIT` = `395eb7f…`, `ENGINE_RELEASED = False`; remove `LINKS_BUFFER_LIMIT`; `verify_parent_links` takes the target path; the module doc and `FALLBACK_REASONS` comment follow.
- `cli.py`: `_links_engine_guard` drops the size sum; `_verify_links_engine` passes `args.input` and each parent path, and maps `OSError` to `unreadable` and the engine's "not a regular file" `ValueError` to `non-regular`.
- `.github/engine-pin.json`: `395eb7f`, 0.5.0, ABI 0.6.
- Tests: the buffer-limit tests go; new tests: the engine receives paths (a spy), a parent removed between the guard and the call (`unreadable`), a parent replaced by a FIFO (`non-regular`), and a peak-RSS comparison of both modes on a large parent (engine mode only).
- Docs: AGENTS.md, CHANGELOG, `docs/PATH_HANDOFF_MATRIX.md`, the engine workflow comment; specs/009's follow-up item points here.
