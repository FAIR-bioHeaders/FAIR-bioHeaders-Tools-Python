# Feature Specification: `combine`, `convert` and `metadata --stats-from` through the opt-in Rust engine

**Feature Branch**: `p14-w2-routing`

**Created**: 2026-12-01

**Status**: Draft

**Input**: FAIR-bioHeaders-Tools#214, W2 slice D (claim 7319538624, export shape
7319706508; design in FAIR-bioHeaders-Tools `specs/010-w2-abi-exports/`). The
engine's C ABI 0.3 exports the W2 writers (`Engine.combine`, `Engine.convert`,
`Engine.vital_stats`; FAIR-bioHeaders-Tools#253). This feature routes the
toolkit's `combine`, `convert` and `metadata --stats-from` through them when the
user opts into the engine. It changes no schema, metadata field, output format
or default behaviour.

## Clarifications

### Session 2026-12-01

From the brief, the #214 record and the W1 slice D precedent (`specs/006-*`).

- Q: Default backend? → A: Python, unchanged.
- Q: What does the engine do in each command? → A: `combine`: reads the
  metadata file, strips and hashes the sequence, stamps and validates the
  record and produces the combined bytes. `convert`: produces the JSON, YAML or
  FASTA/GFA/GFF3 header text. `--stats-from`: computes the statistics. Reading,
  validation messages, warnings, default output names and the
  "Output must differ" checks stay as they are (the reading and validation are
  already engine-backed in engine mode).
- Q: Writer? → A: the toolkit's. `write_to`/`write_output` keep all-or-nothing
  replacement, permissions and plain stdout; the engine streams `combine`'s
  output into the writer's file object and returns `convert`'s text.
- Q: Ordering of `combine`'s required-value warnings? → A: as in Python: after
  the header is stamped and validated, before the first output byte (the engine
  writes nothing before then; the warnings are printed on its first write).
- Q: Which runs stay in Python (each a `fallback` trace event)? → A: standard
  input (`stdin`); metadata that is not a regular file (`non-regular`, already
  read once) or unreadable (`unreadable`); JSON-LD and HTML inputs or outputs
  (`form`); `.gz`/`.bgz` outputs (`bgzf-output`, the toolkit's BGZF writer);
  a non-regular `--stats-from` input (`non-regular`; review round 1);
  `convert` input over `CONVERT_BUFFER_LIMIT` (`size-limit`, 64 MiB,
  `BIOHEADERS_ENGINE_CONVERT_LIMIT`; a FASTA/GFA/GFF3 input passes only its
  leading header block, review round 1); and an engine limit the Python path does
  not have (`engine-limit`, e.g. the in-memory decompression bound, or decision
  2 of #214 7299911112: the engine refuses a stamped header over its header
  limits).
- Q: Error text? → A: on any engine rejection or I/O error the Python path is
  replayed for its exception; where Python accepts, the engine's message stands
  and a `python-accepted` event is traced (none is known: the W2 parity
  manifests have no divergence).

## Requirements

- **FR-001**: `REQUIRED_ABI` is "0.3"; `.github/engine-pin.json` names the
  FAIR-bioHeaders-Tools `main` merge commit of #253 (version 0.2.0, ABI 0.3).
- **FR-002**: with the engine selected, `combine` of a regular-file sequence
  with YAML/JSON/FASTA/GFA/GFF3 metadata into a plain path or stdout uses
  `Engine.combine`; identical stdout, stderr, exit status and files.
- **FR-003**: `convert` between the YAML, JSON, FASTA, GFA and GFF3 forms of a
  regular-file input uses `Engine.convert` for the output text.
- **FR-004**: `metadata --stats-from FILE` uses `Engine.vital_stats`.
- **FR-005**: every other run takes the Python path with a traced reason.

## Success Criteria

- **SC-001**: `tests/engine_writers_test.py` runs every case in both backends
  (subprocesses) and finds no difference; the whole suite passes in engine mode
  with no divergence in the trace (engine.yml).
