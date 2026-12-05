# Plan: verify-links by path (ABI 0.6)

- `_engine.py`: `REQUIRED_ABI = "0.6"`, `ENGINE_COMMIT` = `395eb7f…`, `ENGINE_RELEASED = False`; remove `LINKS_BUFFER_LIMIT`; `verify_parent_links` takes the target path; the module doc and `FALLBACK_REASONS` comment follow.
- `cli.py`: `_links_engine_guard` drops the size sum; `_verify_links_engine` passes `args.input` and each parent path, and maps `OSError` to `unreadable` and any `ValueError` (no longer a regular file, or replaced during the call) to `changed`, a new `FALLBACK_REASONS` entry.
- `.github/engine-pin.json`: `395eb7f`, 0.5.0, ABI 0.6.
- Tests: the buffer-limit tests go; new tests: the engine receives paths (a spy), a parent or target removed between the guard and the call (`unreadable`) or replaced by a FIFO or directory (`changed`), a parent saved over during the engine call (`changed`), and a peak-RSS test on a 128 MiB parent (`test_links_large_parent_memory_stays_flat`, Linux only: engine mode adds under 32 MiB over a small parent and stays within 32 MiB of the Python path).
- Docs: AGENTS.md, CHANGELOG, `docs/PATH_HANDOFF_MATRIX.md`, the engine workflow comment; specs/009's follow-up item points here.
