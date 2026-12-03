# Implementation Plan: `gff3.header_report` through the engine

**Branch**: `p14-w3-header-report-routing` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

This is step 2 of the ABI-change sequence (FAIR-bioHeaders-Tools `release/ENGINE-RELEASE.md`, "Changing the ABI"): require ABI 0.4, pin the engine to the Tools `main` merge commit of #267, and route `gff3.header_report`. Step 3 is a Tools PR that moves `TOOLKIT_COMMIT` to this PR's merge commit and clears `TOOLKIT_ABI_TRANSITION`.

Files: `bioheaders/_engine.py` (`header_report`, `HEADER_REPORT_BUFFER_LIMIT`, two fallback reasons, `REQUIRED_ABI`), `bioheaders/gff3.py` (routing, PathLike genome fix), `tests/engine_header_report_test.py`, `.github/engine-pin.json`, `.github/workflows/engine.yml` (comment), `AGENTS.md`, `CHANGELOG.md`.
