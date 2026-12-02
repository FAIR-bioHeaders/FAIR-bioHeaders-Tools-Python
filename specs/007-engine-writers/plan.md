# Implementation Plan: writers through the opt-in Rust engine

**Branch**: `p14-w2-routing` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

## Summary

Step 2 of the ABI-change sequence (FAIR-bioHeaders-Tools
`release/ENGINE-RELEASE.md`, "Changing the ABI"): require ABI 0.3, pin the
engine to the Tools `main` commit with the 0.3 exports, and route the three
writer paths through it in engine mode.

## Design

- `_engine.combine(metadata, format, sequence, kind, output, announce, python)`:
  `Engine.combine(..., output=_Announced(stream, announce))`. Rejection →
  `python()` (the Python header computation) raises the reference exception;
  an engine `LIMIT.*` with Python accepting → the Python header is written
  (`engine-limit`); otherwise `python-accepted` + the engine's diagnostic.
- `_engine.convert(path, from, to, python)`: `Engine.convert(bytes)`; the same
  replay rule with `python()` = `cli.metadata_text`.
- `_engine.vital_stats(path, python)`: `Engine.vital_stats(path)`; warnings get
  the `--stats-from: ` prefix; failures replay `metadata.fasta_stats`.
- `cli`: `_combine_engine_reason`/`_combine_engine`,
  `_convert_engine_reason`/`_convert_engine`, `_vital_stats`; `write_metadata`
  split into `metadata_text` and `write_text` so both backends store text the
  same way.

## Files

```text
bioheaders/_engine.py  bioheaders/cli.py  tests/engine_writers_test.py
.github/engine-pin.json  .github/workflows/engine.yml (comment)  CHANGELOG.md  AGENTS.md
```
