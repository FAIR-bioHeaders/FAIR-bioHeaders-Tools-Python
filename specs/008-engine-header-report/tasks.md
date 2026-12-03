# Tasks: `gff3.header_report` through the engine

- [x] T001 `_engine.header_report` with traced fallbacks; `gff3.header_report` routes under the engine backend.
- [x] T002 PathLike genome fix in `_genome_match`.
- [x] T003 `tests/engine_header_report_test.py`: the toolkit's GFF3 files and the HDR cases with and without genomes, one test per fallback reason, both modes compared.
- [x] T004 `REQUIRED_ABI` 0.4 and `.github/engine-pin.json` to #267's merge commit (`f2e67d2`); docs and changelog.
- [x] T005 PR, CI green (Engine mode and pytest).
- [x] T006 Review fixes (Claude Sonnet 5.5 via Adam): genome checked like the GFF3 (non-regular, unreadable, size-limit; only a genome the reference would read); `argument-type` fallback for bytes paths and tuple genomes; memory and second scan documented; tests for the PathLike seqcol fix, a FIFO genome, `-`, argument types and an oversized genome.
