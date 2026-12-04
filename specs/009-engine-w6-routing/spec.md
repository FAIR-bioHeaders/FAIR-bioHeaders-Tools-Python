# Feature Specification: D-08 and FHGM through the engine (ABI 0.5)

**Feature Branch**: `p14-w6-engine-routing`

**Created**: 2026-12-03

**Status**: Draft

**Input**: "W6 PR 2 (FAIR-bioHeaders-Tools#214): set REQUIRED_ABI to 0.5 and pin the engine at PR 1's merge commit (FAIR-bioHeaders-Tools#279). Under `BIOHEADERS_ENGINE=rust`, route the D-08 path in verify-links and FHGM `check_models`. Output must be identical in both modes, with traced fallbacks and Python replay. Python stays the default, and FHGM stays behind `BIOHEADERS_EXPERIMENTAL_FHGM`."

**Sources**:
- FAIR-bioHeaders-Tools #214;
- FAIR-bioHeaders-Tools `specs/015-w6-abi-exports/` (the exports, #279);
- the W3 routing precedent (`specs/008-engine-header-report/`).

## Clarifications

### Session 2026-12-03

- Q: What does D-08 change in `verify-links`? → A: The `d08` fallback is gone. When the engine's verified target records a `genomeReference`, `Engine.genome_reference_result` compares it with the supplied genomes:
  - It uses the bytes already read for the parent-link verdicts.
  - A file of a type the Python path never reads is passed empty, by its name.
  - The result (status, detail and matched labels) goes into the unchanged report printer.
- Q: When does Python decide D-08? → A: In these cases, each traced:
  - `python-raises`: a genome the Python path raises reading. The Python path then raises its own error.
  - `engine-limit`.
  - `unrepresentable`: a value that is not plain JSON.
- Q: Where does FHGM route? → A: In `fhgm.check_models`, after the Python path's own steps: contract selection, the gate, the draft warning, the disclosure and the digest-checked pinned bytes. So a closed gate, an unknown contract and digest drift raise as before, and the draft warning is emitted once.
- Q: How does the engine run, and when is its report used? → A: It runs with the lane open and the selected contract (`native` for a released entry, otherwise `draft`). Its report fills the fresh `FHGMReport` only when all of these hold:
  - its label, contract and disclosure are the bundled ones;
  - every registered FHGFF3 base's bundled bytes match their digest (the Python path refuses a drifted base);
  - the base that judged the carrier is a registered one;
  - it has no `inexact` field;
  - it has no `divergences`.
- Q: When does Python run FHGM? → A: In these cases, each traced:
  - `argument-type`: a non-`bytes`/`bytearray` carrier or predecessor, or predecessors that are not a list or tuple. The Python path consumes an iterable lazily.
  - `bundle-mismatch`.
  - `python-raises`: an engine `raised` or `lane` result.
  - `engine-limit`.
  - `inexact-message`.
  - `divergence`.
- Q: What about SeqCol? → A: The toolkit computes no SeqCol digest. The export has no routing target here.

### Review of #30 (2026-12-04)

An independent review found engine-mode output that differed from the Python path's without a trace. Every finding is fixed, so FR-002 and FR-003 hold for the cases below.
- Q: Header numbers whose exact value is not Python's float, non-finite floats and integers over Python's 4300-digit limit? → A: The engine (FAIR-bioHeaders-Tools W6 follow-up) marks them `python-number`, and the run falls back as a `divergence`. The engine's FHR reader for D-08 and parent views applies the integer limit as Python does. Its general reader keeps exact integers, so `verify`, `verify-links` (target), the read hooks and `convert`/`combine` fall back as `integer-limit` for a record holding one (review of FAIR-bioHeaders-Tools#280, finding 5).
- Q: Parents the Python reader refuses (`.inf`, a non-string key, invalid UTF-8, U+0085/U+2028, an over-limit integer)? → A: `verify-links` no longer replays `_parent` or asks the engine for a separate D-08 result. Each `ParentRow.reference` is the Python reader's view of that parent (read, unread with the reason, raised, or limit). The toolkit builds the Python path's parent tuples from it and runs the Python comparison: `read` and exact `unread` are used, an inexact reason falls back as `inexact-message`, `raised` as `python-raises`, and `limit` as `engine-limit`. `unrepresentable` and `legacy-fhr-json` are gone. The engine types a legacy `/fhr.json` parent FHR, as `_parent` does. Each genome is now scanned once.
- Q: Bundle checks? → A: `fair_bioheaders_tools.fhgm_bundle(contract)` gives the engine's registry entry and the SHA-256 of every file it names. The routing compares the entry with the selected one, the base registry with `fhgm.base_registry()`, and each artifact (`fhgm.pinned`) and base (`fhgm.base_bytes`) with the engine's digest. Any difference, or an error reading them (including `OSError`), is `bundle-mismatch`.

## Requirements *(mandatory)*

- **FR-001**: `REQUIRED_ABI` is `"0.5"`. `.github/engine-pin.json` names the FAIR-bioHeaders-Tools `main` merge commit of #280 (which carries #279), `167c040e981dc1b3fa5e9e8d80104b1f2d0b86d6` (package version 0.4.0, ABI 0.5).
- **FR-002**: `verify-links` with a `genomeReference` target gives the same output and exit status in both modes (`tests/engine_commands_test.py`).
- **FR-003**: `fhgm.check_models` gives the same outcome in both modes, under both contracts (`tests/engine_fhgm_test.py`). The outcome is either the layers, the label, the printed block and the warnings, or the same exception.
- **FR-004**: Every fallback is a traced `fallback` event. `FALLBACK_REASONS` drops `d08` and `legacy-fhr-json`, and gains `divergence`, `bundle-mismatch`, `integer-limit`, `python-number` (a `verify`/`verify-links` rejection only of numbers Python reads otherwise; review of FAIR-bioHeaders-Tools#280, finding 2) and `missing-feature` (an engine without `fhgm_bundle` or `ParentRow.reference`, which report the same ABI and version as one with them; review of FAIR-bioHeaders-Tools#280, finding 7).
- **FR-005**: `python -B -W error -c "import bioheaders"` succeeds, and CI runs it.

## Success Criteria *(mandatory)*

- **SC-001**: The full suite passes in both modes. The engine-mode trace has no `python-accepted` divergence.
