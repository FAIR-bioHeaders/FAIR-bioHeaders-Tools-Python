# NPP verification-report prototype (Tools #169, increment PR-A)

**Status: prototype.** The command `bioheaders npp` builds a layered verification
report for one file, bound to the corrected NPP/Janeway mapping slice
(`npp-fhr-publication`, profile_version `0.1.1`, `official: false`,
`status: adoption-pending`; merged specification main commit (PR #310)
`f958516ab1d41f74f1976e6e599cccdd84707cc8`, version direction on specification
#249 comment 7248936862).
0.1.1 carries the three #309 corrections (legal kwd markup, JATS day/month/year
date order, unitless L50/L90/scaffold-L counts; N50/N90 remain bp). It is not a
JATS exporter, not a registration or deposit tool, and it implies no scientific
certification.

```console
$ bioheaders npp genome.fhr.fasta                      # JSON report to stdout
$ bioheaders npp genome.fhr.fasta --text               # human summary
$ bioheaders npp protein.fhp.fasta --parent genome.fhr.fasta
```

Layers are decided independently and reported separately:

| layer | source of truth | outcomes |
| --- | --- | --- |
| `schema` | version-aware bundled selection; contracts outside the bundle raise `UnsupportedSchemaVersion` | `valid` / `invalid` / `refused-unsupported-schema` / `limit-outcome` (an integer literal over the toolkit's 100,000-digit R13 limit: neither valid nor invalid; overall `fail`, exit 4) |
| `integrity` | header SHA-512/256 vs recomputed over the exact bytes | `pass` / `fail` / `absent` / `error` (the header or the bytes could not be read) |
| `parent_links` | in-process link classification cross-checked with `verify-links` exit codes (0/1/2/3); messages are data, never verdicts | `pass` / `pass-with-unchecked` / `mismatch` / `mismatch-or-unchecked` / `input-error` / `usage-error` / `classifier-disagreement` / `launch-error` / `verifier-timeout` / `not-classifiable` (incl. `candidate-error` rows) / `error-exit-N` / `not-run` |
| `not_run` | biology, live services, JATS projection | always explicit; absence never reads as success |

The report binds the input (`bytes`, `sha256`, header checksum), toolkit version,
selected contract and bundled-schema digest, and the accepted profile pair.
The report hashes and scans the same private disk-backed physical-byte capture,
using bounded memory. Initial and closing source identity, metadata and digest
checks fail observed changes without discarding completed layers. Initial path
stat failures and child launch failures remain explicit report evidence; launch
failures have no fabricated exit code. Genome references are classified with the
same SeqCol/accession comparator as verify-links, and tolerated unchecked links
are named explicitly rather than rendered as plain passes.

Capture is not an atomic filesystem snapshot: concurrent writes during copying
can yield mixed bytes, though the digest and scan still bind the same capture.
The separate parent verifier rereads source/candidate paths; a swap and revert
inside those reads cannot be excluded on every filesystem. Use read-only
snapshots for adversarial inputs. Reports expose this limitation in known_limits.

A report reads the physical source up to three times: capture, closing descriptor
digest, and closing path digest. The last read is skipped after an identity
mismatch. The captured file is scanned separately; all passes use bounded memory.
Input and closing-path opens are nonblocking and descriptor-checked for regular
files before reading, so a substituted FIFO cannot stall these opens.

Builds are deterministic for fixed bytes, paths, file metadata, candidates and
environment (no clocks or network).

**Overall outcomes and exit codes:** the explicit exit-0 set is `pass`,
`pass-unchecked-parents` (no candidates supplied), and `pass-with-unchecked-links`
(tolerated recorded links remain unchecked under `--no-require-all`). The
corresponding parent layer is `not-run` or `pass-with-unchecked`, respectively;
neither means every parent matched. `fail` exits 1, or 4 when the schema layer
is `limit-outcome` (R13); input failures before a
report can be built also exit 1. CLI usage errors exit 2. Unknown overall outcome
values never receive exit 0. `error-exit-N` records an unexpected verifier code
(including a negative signal return); `launch-error` records no exit code.

## JATS projection layer (PR-B, this build)

```console
$ bioheaders npp book.fhr.fasta --context publication.yaml --jats-out table.xml
```

`--context` adds a FOURTH, fully separate layer, `projection`, to the report:
`pass` (artifact written, artifact sha256 recorded), `blocked` (issues listed,
no partial artifact), or absent when no context is given (the PR-A `not_run`
placeholder remains). Attempted projections are removed from `not_run` even
when blocked, and `--text` shows their outcome, issues and artifact scope with
terminal control characters escaped. Prerequisites are enforced, never assumed: the schema AND
integrity layers must pass, the input must have remained stable during the report,
and a bounded-memory physical snapshot must match the report’s SHA-256 and size.
The snapshot is scanned again to match its logical checksum, so the projected
metadata and digest come from the same captured bytes. The fragment binds the VERIFIED recomputed
digest - never the header's declared one. Rendering follows the accepted
crosswalk exactly: every leaf must exist in the reviewed table or the render
refuses; the vendored profile and fixture bytes are drift-guarded against
`bioheaders/npp_profile/provenance.json` (authority: specification merged main commit
`f958516a…`, profile `0.1.1`, `official: false`, `adoption-pending`). Journal and
preprint contexts over identical bytes render byte-identically (the #292
2026-11-21 surface-parity rule). Identity guards from the accepted slice
block, never merge: agency unpinned, article/dataset DOI conflation,
article-DOI conflicts, declared-vs-verified checksum mismatch.

**A produced fragment is evidence of deterministic projection only.** It is
not a JATS-schema validation (well-formedness of our fragment is checked;
conformance inside a venue's full article flow is not), not registration,
not deposit, not publication, and not production Janeway compatibility.
The Janeway plugin must never register dataset DOIs; dataset-record
projections, where built at all, are prepared artifacts for the data
repository (maintainer decision 2026-11-26).

```console
$ bioheaders npp book.fhr.fasta --html-out preview.html     # microdata preview layer
```

`--html-out` adds the independent `html_preview` layer: the supported
`convert` rendering of an accepted, schema-valid **FHR** record (the slice's
source type; FHGFF3 experimental/FHT refusal semantics live in `convert` and
are not re-implemented here). A preview is a rendering, never a verification:
it cannot change schema/integrity/parent/projection outcomes, a blocked
preview sets no artifact, and publishing stays out of scope.

Installed source-built CLI/API reproduction, artifact identities, examples and
limits are documented in [NPP-INSTALLED.md](NPP-INSTALLED.md). The Python NPP API
remains provisional and path-based; versioned documentation shipping and the
remaining package criteria stay on Tools-Python#2/#3. Production Janeway
compatibility is gated by Q3b (specification #292, round NPP-3) and is
**not** claimed here.

### Count units and historical fixture parity

L50/L90 count contigs; scaffoldL50/scaffoldL90 count scaffolds. They carry no
`bp` suffix. N50/N90 and their scaffold counterparts remain lengths in bp.
The historical draft.2 `efa67d71` harness/golden appended bp to the four
L-statistics. Corrected profile `0.1.1` at specification commit `f958516ab1d41f74f1976e6e599cccdd84707cc8`
removes those suffixes in the current vendored profile and golden; the draft.2
acceptance remains historical at that version only.
[Specification #307](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/307)
records the completed owning correction. This is not a new schema or profile adoption.

Context YAML uses the toolkit's metadata byte, node and depth bounds and rejects
aliases and duplicate keys. Active URLs must pass the complete link guard;
rejected values remain plain table text. XML character references preserve
carriage returns in text and whitespace in attributes rather than letting XML
normalization silently change supplied values.

DOI collision/conflict guards compare equivalent bare, `doi:` and DOI-resolver
spellings case-insensitively, reusing the assembly-export resolver parser.
This comparison never rewrites a supplied identifier in the output.
