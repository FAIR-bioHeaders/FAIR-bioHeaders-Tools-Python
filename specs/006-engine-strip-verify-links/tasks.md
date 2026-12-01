# Tasks: `strip` and `verify-links` through the opt-in Rust engine

- [x] T001 Move `REQUIRED_ABI` to "0.2" and `.github/engine-pin.json` to Tools `main` `0578630` (version `0.1.0`, ABI `0.2`); engine.yml comment.
- [x] T002 `_engine._verify_failed`, `_engine.strip`, `_engine.verify_parent_links`, `LINKS_BUFFER_LIMIT`.
- [x] T003 `cli._strip_engine` and the engine dispatch in `_strip` (FR-001, FR-002).
- [x] T004 Split `_verify_links` into `_links_target`, `_links_report` and `_verify_links_engine`, with `_unchecked_parent` (FR-003 to FR-006).
- [x] T005 `tests/engine_commands_test.py`: both-mode comparisons and path assertions for strip (plain, gz, bgz outputs; gzip input; stdout; rejection; stdin) and verify-links (verdict matrix × `--require-all`, reasons, no claims, target errors, D-08, legacy parent, buffer limit, stdin), plus the trace tests.
- [x] T006 CHANGELOG, AGENTS.md engine section, `_engine` docstring.
- [ ] T007 After the Tools release PR (#245) merges and `core-v0.2.0` is tagged, move the pin to the tag commit (version `0.2.0`).
