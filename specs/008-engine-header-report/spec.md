# Feature Specification: `gff3.header_report` through the engine (ABI 0.4)

**Feature Branch**: `p14-w3-header-report-routing`

**Created**: 2026-12-03

**Status**: Draft

**Input**: "W3 PR c (FAIR-bioHeaders-Tools#214, inventory row 19): require ABI 0.4, pin the engine to the Tools `main` merge commit of the ABI 0.4 exports (FAIR-bioHeaders-Tools#267), and route `bioheaders.gff3.header_report`, which gff3-validator's `headers` extra calls, through the engine under `BIOHEADERS_ENGINE=rust`. Results must be identical in both modes, and fallbacks are traced. Python stays the default."

**Sources**: FAIR-bioHeaders-Tools #214 (claim 7352643638, proposal 7353243291); FAIR-bioHeaders-Tools `specs/011-w3-gff3-header-report/` (the port, #264, and the exports, #267); the W2 routing precedent (`specs/007-engine-writers/`).

## Clarifications

### Session 2026-12-03

- Q: When does the engine answer? → A: Under `BIOHEADERS_ENGINE=rust`, when the target is a regular file of at most `BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT` bytes (256 MiB by default, read into memory once) and the engine's result is the reference's in full (`HeaderReportResult.exact`).
- Q: When does Python answer? → A: In every other case, each recorded as a `fallback` trace event with its reason:
  - `stdin`, `non-regular`, `unreadable` (the Python path raises its own error);
  - `size-limit`;
  - `inexact-message` (a PyYAML syntax error or a deflate-data failure, whose text is the engine's);
  - `python-raises` (an unreadable genome: the caller gets Python's own exception);
  - `engine-limit`.
- Q: A truthy non-iterable `derivedFrom`? → A: The reference raises `TypeError` there. The engine returns a report marked `reference_raises` (Tools #267), and the routed path falls back (`python-raises`), so the toolkit raises the same `TypeError` in both modes.
- Q: A PathLike `genome`? → A: The Python path failed with `TypeError` in `genome_reference_result` (`", ".join` of a path). It now uses the path's text, as both the engine and the `genome_detail` messages already did.

## Requirements *(mandatory)*

- **FR-001**: `REQUIRED_ABI` is `"0.4"`. `.github/engine-pin.json` names the FAIR-bioHeaders-Tools `main` merge commit of #267, `f2e67d230d1725a588a2b0c43b2e8002681f371f` (package version 0.3.0, ABI 0.4).
- **FR-002**: `header_report(path, genome)` returns the same dict, or raises the same exception, in both modes (`tests/engine_header_report_test.py`).
- **FR-003**: Every fallback is a traced `fallback` event. `FALLBACK_REASONS` gains `inexact-message` and `python-raises`.

## Success Criteria *(mandatory)*

- **SC-001**: The full suite passes in both modes. The engine-mode trace has no `python-accepted` divergence.
- **SC-002**: gff3-validator's HDR cases and the toolkit's GFF3 files give identical results in both modes, with or without a genome.
