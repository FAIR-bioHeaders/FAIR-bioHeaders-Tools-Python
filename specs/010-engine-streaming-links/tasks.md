# Tasks: verify-links by path (ABI 0.6)

- [x] T001 `REQUIRED_ABI` 0.6, the pin at FAIR-bioHeaders-Tools#283's merge (`395eb7f`), `ENGINE_RELEASED` false.
- [x] T002 `verify-links` passes paths; `size-limit`, `LINKS_BUFFER_LIMIT` and `BIOHEADERS_ENGINE_LINKS_LIMIT` go; `unreadable` and `non-regular` from the engine call.
- [x] T003 Tests in both modes: paths reach the engine, the fallbacks, the memory comparison.
- [x] T004 Docs and CHANGELOG.
- [ ] T005 PR, CI green (Engine mode and pytest), independent review.
