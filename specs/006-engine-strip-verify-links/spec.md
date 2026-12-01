# Feature Specification: `strip` and `verify-links` through the opt-in Rust engine

**Feature Branch**: `p14-w1-slice-d`

**Created**: 2026-11-30

**Status**: Draft

**Input**: FAIR-bioHeaders-Tools#214, W1 slice D (claim 7289991536, progress
7291950288, claim 7298773075). The engine's C ABI 0.2 exports framing-only
strip (`Engine.strip`, Tools#242) and parent-link verification in the ratified
shape (`Engine.verify_parent_links`, Tools#243; ratification 7263775462). This
feature routes the toolkit's `strip` and `verify-links` commands through those
exports when the user opts into the engine. It changes no schema, metadata
field, output format or default behaviour.

## Clarifications

### Session 2026-11-30

The decisions come from the brief and the #214 record. No new questions were
needed.

- Q: Default backend? → A: Python, unchanged. Only `BIOHEADERS_ENGINE=rust` or
  `set_engine("rust")` routes these commands through the engine.
- Q: Error text? → A: unchanged. On an engine rejection the Python reader is
  replayed for its exception and message (the existing replay-on-failure
  semantics). Where the Python reader accepts, the engine's diagnostic stands
  and the divergence goes to `BIOHEADERS_ENGINE_TRACE`.
- Q: Strip output writer? → A: the toolkit's. `write_to` keeps all-or-nothing
  replacement, BGZF for `.gz`/`.bgz` and plain stdout. The engine streams the
  plain payload into the writer's file object (`Engine.strip(output=...)`).
- Q: Which `verify-links` runs stay on the Python path? → A: a target recording
  `genomeReference` (spec 007 D-08, not in the engine), and any parent typed
  FHR only by the legacy `/fhr.json` URL rule (recorded divergence, Tools#215).
  Also stdin and non-regular inputs, inputs the toolkit cannot read (so the
  error text and its header-type label are the Python path's), labels over
  the engine's 4096-byte limit or undecodable file names, more than 4096
  parents, and runs over `LINKS_BUFFER_LIMIT`. That limit exists because
  `Engine.verify_parent_links` takes buffers and peaks at about four times
  their size (review round 1: 1.09 GB RSS for a 256 MiB parent, against
  34 MB in Python). It defaults to 256 MiB in total on disk, and
  `BIOHEADERS_ENGINE_LINKS_LIMIT` (bytes) overrides it.
  `fh_parent_set_add_file` (the engine reading parent files itself) is the
  recorded follow-up on Tools#214. `strip` from stdin stays on the Python
  path too.
- Q: How are fallbacks recorded? → A: as `fallback` events in
  `BIOHEADERS_ENGINE_TRACE`, with the command and a reason (`stdin`,
  `non-regular`, `unreadable`, `size-limit`, `parent-limit`, `label-limit`,
  `d08`, `legacy-fhr-json`, `r17-only`). They are not divergences: the result
  is the Python path's. Divergences stay `python-accepted` events.
- Q: ABI? → A: `REQUIRED_ABI` moves to `0.2`, exactly matching the engine ABI
  (decision 14). The engine pin names a Tools `main` commit with ABI 0.2 until
  `core-v0.2.0` is tagged, then that tag's commit.

## User scenarios

1. **Strip in engine mode** (P1). `bioheaders strip in.fhr.fa out.fa` (also
   `.gz` input or output, stdout, GFA and GFF3) writes the same bytes as the
   Python backend. A malformed input writes nothing and fails with the same
   message.
2. **verify-links in engine mode** (P1). `bioheaders verify-links target
   parents...` prints the same lines in the same order, with the same exit
   status (0, 1 or 3, with or without `--require-all`). Unreadable and
   unsupported parents are reported with the Python reader's reasons.
3. **Out-of-scope inputs** (P2). A D-08 target, a legacy `/fhr.json` parent,
   stdin and oversized runs give exactly the Python backend's result.

## Requirements

- **FR-001**: With the engine selected, `strip` of a regular file uses
  `Engine.strip` with the input's kind as the container, writing through
  `write_to`. A stdout output is checked first in a pass to the null device,
  so a rejection writes nothing to stdout.
- **FR-002**: A strip rejection, or an engine I/O error (`OSError`), replays
  the Python reader (raising its exception). If Python accepts, the engine diagnostic's message is raised as
  `ValueError` and a `python-accepted` trace event is recorded.
- **FR-003**: With the engine selected, `verify-links` on regular files runs
  `Engine.verify_parent_links` with the target and every parent whose suffix
  is FASTA, GFA or GFF3 (plain or gzip/BGZF). Parents of other types are
  reported `unsupported file type` without being read, as in the Python path.
- **FR-004**: When the engine reports the target invalid, the Python target
  checks are replayed for their exception. Otherwise the engine's first error
  is raised, with a trace event, as in `verify`.
- **FR-005**: The report is rendered by the Python path's renderer from the
  engine's claim verdicts and parent indices. A parent's checksum comes from
  its engine report, and an unchecked parent's reason from the Python reader.
- **FR-006**: The runs listed in the clarifications return to the Python path
  before anything is printed, as does a target whose only engine errors are
  header-family (R17) errors, which `verify-links` has never checked
  (`verify` does). Each fallback, in both commands, writes a `fallback` trace
  event with its reason. Whether `verify-links` should apply R17, as
  `verify` does, is an open decision recorded on Tools#214.
- **FR-007**: The Python backend's behaviour is unchanged.

## Success criteria

- **SC-001**: The full suite passes in both modes, and the engine-mode
  divergence trace holds no `python-accepted` (or other non-`fallback`)
  event (engine.yml, `scripts/check_engine_trace.py`). `fallback` events are
  counted in the log, not failures.
- **SC-002**: The new tests (`tests/engine_commands_test.py`) compare stdout,
  stderr, exit status and written files across both modes. They also assert
  which path ran.
