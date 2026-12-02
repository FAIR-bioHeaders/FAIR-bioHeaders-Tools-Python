# Tasks: writers through the opt-in Rust engine

- [x] T001 `REQUIRED_ABI` "0.3"; `.github/engine-pin.json` to Tools `main` `6d63195` (the #253 merge; version `0.2.0`, ABI `0.3`).
- [x] T002 `_engine.combine`, `_engine.convert`, `_engine.vital_stats`, `FORMS`, `CONVERT_BUFFER_LIMIT`, new `FALLBACK_REASONS` (`form`, `bgzf-output`, `engine-limit`).
- [x] T003 `cli`: combine, convert and `--stats-from` dispatch; `metadata_text`/`write_text`.
- [x] T004 `tests/engine_writers_test.py`: every case in both backends as subprocesses (stdout, stderr, status, files with modes), engine-call and fallback assertions, replay and divergence hooks.
- [x] T005 CHANGELOG, AGENTS.md engine section, `_engine` docstring.
- [x] T006 Review round 1 (Claude Sonnet 5.5): non-regular `--stats-from` falls back; combine warnings before output-creation errors; header-only `convert` input (64 MiB limit); real-engine `engine-limit` test; `-o /dev/stdout` through the descriptor in both modes; pin and fallback docs.
- [x] T009 After `core-v0.3.0` was released, move the pin to the tag commit `5ce10bd` (version `0.3.0`, ABI `0.3`).
