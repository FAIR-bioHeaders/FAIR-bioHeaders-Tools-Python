# Implementation Plan: D-08 and FHGM through the engine

**Branch**: `p14-w6-engine-routing` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

This is step 2 of the ABI-change sequence (FAIR-bioHeaders-Tools `release/ENGINE-RELEASE.md`, "Changing the ABI"): require ABI 0.5, pin the engine to #279's merge commit, and route D-08 and FHGM. Step 3 is a Tools PR that moves `TOOLKIT_COMMIT` to this PR's merge commit and clears `TOOLKIT_ABI_TRANSITION`.

Files:
- `bioheaders/_engine.py`: `genome_reference_result`, `fhgm_check_models`, the fallback reasons, `REQUIRED_ABI`;
- `bioheaders/cli.py`: D-08 in `_verify_links_engine`, and `_links_report`'s `reference_result`;
- `bioheaders/fhgm.py`: routing in `check_models`;
- `tests/engine_commands_test.py`;
- `tests/engine_fhgm_test.py`;
- `.github/engine-pin.json`;
- `.github/workflows/engine.yml` (comment);
- `AGENTS.md`;
- `CHANGELOG.md`.
