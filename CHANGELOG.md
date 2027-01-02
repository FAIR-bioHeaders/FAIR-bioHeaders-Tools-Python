# Changelog

## Unreleased

- **The Python reader is removed; the Rust engine reads and checks every file**
  (FAIR-bioHeaders/FAIR-bioHeaders-Tools#215). `bioheaders.engine()` and
  `bioheaders.set_engine()` are gone, and `BIOHEADERS_ENGINE=python` has no effect but a warning.
  0.14.1 is the last release with the Python reader. **These inputs were accepted and are now
  refused**:
  - A character written as surrogate escapes in YAML, such as `"\ud83d\ude00"`: write the
    character itself. JSON escapes of a whole pair are still read.
  - Half of a surrogate pair (`\ud800` alone) in JSON, JSON-LD, HTML or a record built in Python.
  - A number with an exponent beyond 64 bits, such as `1.0e-9223372036854775808`.
  - In `verify` and `verify-links`, a number that is an integer only after rounding, such as
    `0.99999999999999999999` for a count.
  - Data that still starts with the gzip signature after decompression, when `verify -` or a
    library method such as `input_fasta` reads it: `the data is still gzip-compressed;
    decompress it first`.
  - In `convert` to YAML, FASTA, GFA or GFF3, a record whose output would be over the limit of
    20,000 YAML nodes. Such an output failed `validate`.
  - In the library, text given to `bioheaders.load_yaml` that is not a mapping, such as a list or
    an empty text. It returned the value or `None`.

  The library's `checksum` and `combine`, `npp`, `assess` and the FHGM model checks use the
  engine's checksum too, so Python's SHA-512/256 support is no longer needed.
  `bioheaders.metadata.FastaStats`, `fasta_stats` and `nx_lx` and the internals of
  `bioheaders.cli.SequenceScan` are gone.

  For a header that cannot be read, the `npp` report gives the reason and no header type. It said
  `'schema' is a required property` and the type `FHR`, whatever the header held.
  The `integrity` outcome of such a file is `error`, no longer `absent`.
  With `--parent`, such a file's parent links are `not-classifiable`, no longer `input-error`.

  `verify-links` reports a piped parent whose header is not a mapping as `not checked`, as it does
  for a file. It stopped with an error.

  `verify-links` no longer reads its files again when one changes during the run; it stops with
  an error.
- **The engine's error messages are now the toolkit's** (FAIR-bioHeaders/FAIR-bioHeaders-Tools#215).
  Before, the toolkit ran the old Python reader again on every rejected file to word the error.
  Exit codes stay the same; **scripts that match exact
  error text may need a change**:
  - YAML errors are one line and name the line: `found duplicate key 'genome' (line 12)`.
    In the library they are both `yaml.YAMLError` and `ValueError`; PyYAML's subclasses, such as
    `ParserError`, are no longer raised. Invalid UTF-8 and metadata nested too deeply raise the
    same class, no longer `UnicodeDecodeError` and `RecursionError`. A JSON syntax error is still
    a `json.JSONDecodeError`.
  - Schema errors name the exact field: `$.assemblySoftware[0].uri`, not the whole
    `$.assemblySoftware`. An error about `schema` or `schemaVersion` comes first.
  - A blank value and one with a line break are described in words, not by a pattern, and a
    checksum in the wrong form is reported as rule R4.
  - For a `ValidationError`, `validator` and `validator_value` no longer name the schema keyword;
    use the message and `json_path`.
- Standard input, pipes, `.gz` and `.bgz` output and JSON-LD or HTML input now go through the
  engine in `combine`, `convert`, `strip`, `verify-links` and `metadata --stats-from`. The
  sequence of `combine` and the input of `verify-links` are first copied to the temporary
  directory (`TMPDIR`) when they are standard input or a pipe; `strip -` still streams.
  `BIOHEADERS_ENGINE_CONVERT_LIMIT` no longer has an effect.
- The experimental FHGM model checks may word a reason as the engine does.
- `verify-links` says so when a genome's `accessionID` is not an object, instead of
  `'str' object has no attribute 'get'`.
- A missing or incompatible engine raises `bioheaders.EngineRequiredError`, an `ImportError`.

- **New command `bioheaders migrate`**: moves an FHR 2.x, FHP 1.x or FHGFF3 1.x file, or YAML
  or JSON metadata, to FHR 3.0, FHP 2.0 or FHGFF3 2.0 (Specification v1.0.0;
  FAIR-bioHeaders/FAIR-bioHeaders-Tools specs/020 contracts/migrate.md). The input is never
  replaced and must verify first; values that v1.0.0 needs and the record lacks are reported
  (exit 3), never invented; `--ledger` carries new parent checksums to derived files. It
  always uses the Rust engine.

- **Specification v1.0.0 is supported and current: FHR 3.0, FHP 2.0 and FHGFF3 2.0**
  (FHT stays 1.0; FAIR-bioHeaders/FAIR-bioHeaders-Tools specs/020 T070). All 478 v1.0.0
  conformance vectors pass.
  - The raw-main schema URL now selects v1.0.0. A record that cites it and states an
    earlier major (`'2.1'`, `'1.2'`, ...) is read against v0.8.0 with a warning (rule V8),
    HTML microdata included. Files that cite a release keep their result.
  - A raw `>` or `@` on a FASTA header line is an error in a record that states FHR 3.0
    or FHP 2.0 or later, and stays a warning before that (rule R11).
    `convert` still reads such a file, with a warning, so that it can be repaired.
  - `validate` reads a FASTA input once, so it now reports R11 for standard input and
    pipes too. Before, it skipped the check there.
  - `bioheaders metadata` writes FHR 3.0 citing v1.0.0. **Toolkits up to 0.14.0 reject a
    v1.0.0 citation** as an unsupported schema version.
  - The engine profile is `family-1` (was `python`).
  - `ITEM_TYPE` no longer comes from the schema's `$id`, which now names a release; its
    value is unchanged.

- **The toolkit now uses the shared Rust engine** (FAIR-bioHeaders/FAIR-bioHeaders-Tools
  specs/020 T070). `fair-bioheaders-tools` 0.11 is a required dependency, installed with the
  toolkit. PyPI has wheels for Linux (glibc 2.28 or later, or musl; x86-64 and ARM), macOS
  (x86-64 and ARM) and Windows (x86-64). Elsewhere pip builds it, which needs a Rust toolchain.
  Results and messages stay the same, with one deliberate difference: JSON metadata is now held
  to the limits YAML already had, 20,000 nodes and 64 levels of nesting.
  `import bioheaders` raises `ImportError` when the engine is missing or has another ABI.

- `cross_check` reads the v1.0.0 taxon forms, but only when a record
  selects an FHGFF3 2.0 contract (FAIR-bioHeaders/FAIR-bioHeaders-Tools#377,
  specs/020 T022c, FAIR-bioHeaders/FAIR-bioHeaders-Specification#330). It
  reads the anchored OBO PURL
  `http(s)://purl.obolibrary.org/obo/NCBITaxon_<id>` as an NCBI taxid and
  the ITIS URL as its exact TSN, with the engine's wording (T026b). Two ITIS
  TSNs are compared with each other; an ITIS TSN next to an NCBI taxid is
  reported as not directly comparable. The new `v1_taxon_forms(metadata)`
  says whether a record reads them, and `cross_check` takes an optional
  keyword `v1_forms`. Earlier contracts behave exactly as before.

- The engine pin moves to the FAIR-bioHeaders-Tools `main` merge commit of
  #385, `3f4103b` (package version 0.10.0, ABI 0.8: the C ABI adds
  `migrate`, additive). `REQUIRED_ABI` is now `0.8`. No release has ABI 0.8
  yet (PyPI's 0.10.0 has ABI 0.7), so `ENGINE_RELEASED` is `False` and the
  install hint says to build the engine from that commit until the next
  `core-v*` release. No toolkit behavior changes.

- The toolkit now names the engine's `python` profile explicitly
  (`_engine.PROFILE`), so a later change of the engine binding's default
  profile to `family-1` (FAIR-bioHeaders/FAIR-bioHeaders-Tools#360) does not
  change what it reads. Behaviour is unchanged.

- The engine pin moves to the released `core-v0.10.0` (`e58c818`;
  `fair-bioheaders-tools` 0.10.0 on PyPI, ABI 0.7, unchanged from the
  `core-v0.9.0` pin); the Engine mode workflow still builds that commit from
  source. Engine 0.10.0 fixes the Wasm module's memory edge cases and very
  long numbers (FAIR-bioHeaders/FAIR-bioHeaders-Tools#307 and the 0.10.0
  notes in that repository's `crates/CHANGELOG.md`).

- The engine pin moves to the released `core-v0.9.0` (`0775c13`;
  `fair-bioheaders-tools` 0.9.0 on PyPI, ABI 0.7, unchanged from the
  `core-v0.8.0` pin); the Engine mode workflow still builds that commit from
  source. Engine 0.9.0 reports the first size limit crossed, in byte order
  (FAIR-bioHeaders/FAIR-bioHeaders-Tools#319).

- The engine pin moves to the released `core-v0.8.0` (`d51dad2`;
  `fair-bioheaders-tools` 0.8.0 on PyPI, ABI 0.7, unchanged from the
  `core-v0.7.0` pin); the Engine mode workflow still builds that commit from
  source.

- The engine pin moves to the released `core-v0.7.0` (`0c4b06e`;
  `fair-bioheaders-tools` 0.7.0 on PyPI, ABI 0.7); the Engine mode workflow
  still builds that commit from source. The ABI is unchanged from the
  previous pin (a Tools `main` commit, 9e22533, package version 0.6.0). The
  engine-missing and ABI-mismatch errors now say `pip install
  fair-bioheaders-tools` (`ENGINE_RELEASED`), as PyPI's 0.7.0 has ABI 0.7.

- The engine pin moves to the FAIR-bioHeaders-Tools `main` merge commit of
  #309, `9e22533` (package version 0.6.0, ABI 0.7: the SeqCol limit
  `seqcol_memory_bytes` is separate from the in-memory decompressed-bytes
  limit). `REQUIRED_ABI` is now `0.7`. No release has ABI 0.7 yet (PyPI's
  0.6.0 has ABI 0.6), so `ENGINE_RELEASED` is `False` and the install hint
  says to build the engine from that commit until the next `core-v*`
  release. The toolkit never computes SeqCol digests, so no toolkit
  behavior changes.

- **FHP canonical JSON-LD keeps huge integers exactly (FHP-Specification PR
  #50, FORMAT.md R13).** The FHP writer wrote an integer outside the finite
  binary64 range as a bare JSON number, which a JSON-LD processor cannot
  expand. It now writes the same `xsd:integer` typed literal as the FHR
  canonical form, `{"@value": "<digits>", "@type":
  "http://www.w3.org/2001/XMLSchema#integer"}`, byte-identical to
  FHP-Specification's reference writer, and `fhp_is_canonical` and
  `fhp_canonical_record` accept that spelling only and restore the exact
  integer. A document with the bare number is still read. The FHP context
  and schema are unchanged. The fixture is vendored in
  `tests/fixtures/fhp-jsonld-r13` with its provenance.

- **`assess` names the R13 limit outcome (assessment report contract 1.1.0).**
  A header that is a limit outcome is now reported with conformance
  `not_assessed`, reason `limit-outcome` (added by FAIR-bioHeaders-Specification
  in report contract 1.1.0),
  instead of `input-unreadable`; the indicators that cite conformance
  (RDA-R1.3-01M and RDA-R1.3-02M) carry the same reason, and the header lines'
  evidence concept is `fair-bioheaders-limit-outcome` rather than
  `fair-bioheaders-invalid`. A report states the earliest report contract it
  satisfies: `report_version` is `1.1.0` only when a result or the
  conformance section pairs `not_assessed` with `limit-outcome`, and every other report stays
  `1.0.0`, unchanged for 1.0.0 readers. The batch summary keeps `1.0.0` (it has no reasons). The bundled
  `assessment-report.schema.json` is the specification's 1.1.0 contract,
  byte-identical.

- **Integer literals are exact at any length (FAIR-bioHeaders-Specification
  FORMAT.md R13, #318).** CPython refuses `int`/`str` conversion past 4,300
  digits by default, so every command and the API stopped on a longer
  integer in metadata (a YAML header, JSON, JSON-LD or HTML) with Python's
  own message and exit status 1, the status of an invalid record; `assess`
  called the record invalid and `export-dcmi` rejected it. Engine mode fell
  back to the same Python error (`integer-limit`). Now the readers and
  writers convert long integers through `decimal` (`bioheaders._integers`:
  `ExactInt`, an `int` that prints exactly, and an exact JSON writer)
  without changing `sys.set_int_max_str_digits`, so no process-wide state
  changes and other threads and the caller's own limit are untouched. A
  documented resource limit applies: an integer literal over 100,000 digits
  (`bioheaders.MAX_INTEGER_DIGITS`; conversion is quadratic), or literals of
  more than 600 digits totalling over 1,000,000 digits in one document
  (`MAX_INTEGER_DIGITS_TOTAL`; for metadata built in Python, a shared list or
  object counts each time it appears, as in its JSON text), is an R13 limit
  outcome, neither valid nor
  invalid, and wins over any other error in the record. Commands print the
  value's location and the limit and exit with status 4, `verify-links` also
  for a parent; the API raises `bioheaders.IntegerLimitError`, a
  `ValueError`; `assess` reports conformance as not assessed
  (`input-unreadable`, the report contract's nearest reason); `npp`
  reports a `limit-outcome` schema layer and exits 4; FHGM reports the
  limit outcome rather than a B1 refusal. `assess --format json`, its batch
  summary, the `npp` JSON report and every JSON-LD writer print long
  integers exactly. `ExactInt` formats exactly with decimal format specs, as
  `int.__format__` does (zero padding and grouping included; `n` does not
  apply the locale's grouping); printf-style `%d` stays Python's own
  conversion. Engine mode keeps the engine's exact reading up to the
  limit (no `integer-limit` fallback), installs it as `ExactInt`, and takes
  the Python path over it; `gff3.header_report` and `verify-links` parents,
  which the engine reads by Python's default 4,300-digit limit, take the
  Python path when the engine's result is exactly that limit's message (a
  failed `yaml` layer, or a parent's reason), never text that only contains
  it. The
  FHGM route is no longer sent to the Python path under a non-default
  interpreter limit (FHGM's reader is exact too). The
  `metadata --json` reader is exact too; its `--stat` keeps its 30-character
  bound. The four R13 vectors are vendored from the specification
  (`tests/fixtures/r13`, revision f17af9a; not yet in a release).

- **Canonical JSON-LD keeps huge integers exactly (FAIR-bioHeaders-Specification
  JSONLD.md J1, #319, #320).** An integer outside the finite binary64 range
  (above about 1.8e308, for example the 400-digit `totalBasePairs` of
  `fasta-vital-stats-huge-integer`) was written as a bare JSON number, which
  PyLD cannot expand (`OverflowError`), and the specification's typed-literal
  form was refused ("datatype ...XMLSchema#integer; allowed: none"). The
  writer now emits `{"@value": "<digits>", "@type":
  "http://www.w3.org/2001/XMLSchema#integer"}` exactly as the specification's
  writer does, and the canonical reader restores the integer; only that
  spelling is canonical. The schema.org export profile writes such an
  integer the same way (the toolkit's choice; the specification does not
  cover the export). FHP JSON-LD is unchanged.

- Engine-mode `fhr.fhr_validate` of a record that cannot be written as JSON
  (a NaN or infinity built in Python, not read through an engine read hook)
  ran the Python checks without a trace event; it is now traced as fallback
  reason `not-json`.

- The engine pin moves to the released `core-v0.6.0` (`b1f1468`;
  `fair-bioheaders-tools` 0.6.0 on PyPI, ABI 0.6); the Engine mode workflow
  still builds that commit from source. The ABI is unchanged from the
  previous pin (a Tools `main` commit, 3e15f25, package version 0.5.0). The
  engine-missing and ABI-mismatch errors now say `pip install
  fair-bioheaders-tools` (`ENGINE_RELEASED`), as PyPI's 0.6.0 has ABI 0.6.

- **Engine-mode validate-only no longer computes a checksum it ignores
  (FAIR-bioHeaders-Tools#212 SC-006, Tools specs/018).** The engine-mode
  read hook behind `validate`, `convert` and every other header read
  (`input_fasta`, `input_gfa`, `input_gff3`) framed the whole input with the
  engine's `verify`, so it paid for a SHA-512/256 digest of every byte and
  then discarded it; engine-mode `fhr-validate` was 1.76 to 4.22 times
  slower than the Python path (0.56 to 0.94 times with this change; Tools
  specs/018 research R4). With an engine that has the `"validate-whole"`
  operation (`has_feature("validate_whole")`) the hook uses it: the same
  whole-input framing and late-header (R10) check, without the digest.
  gzip and BGZF outcomes and messages are unchanged because the transport is
  still Python's: the hook reads the toolkit's own decompressing stream.
  Verdicts, messages, fallbacks and trace events are unchanged; an engine
  without the operation keeps the `verify` route. The engine pin moves to
  the FAIR-bioHeaders-Tools `main` merge commit of #293, `3e15f25`
  (package version 0.5.0, ABI 0.6), the first with the operation.

- **Engine mode no longer decompresses a hook's input a second time
  (review of FAIR-bioHeaders-Tools#293, F8).** The toolkit decompresses a
  gzip or BGZF file once, in `open_input`, and the Python readers take what
  they are given as it is. The engine sniffs the transport of whatever it is
  fed, so in engine mode a decompressed input that still started with the
  gzip magic (`1f 8b`) was decompressed again. A gzip or BGZF member inside
  a gzip or BGZF file was read by `read_metadata`, `validate` and `verify -`,
  where the Python path reads the inner member as data and finds no header.
  `convert` of a file whose header block began with a `1f 8b` line, which
  the Python path reads, failed with "Invalid gzip input". Gzip bytes or a
  gzip stream handed to `input_fasta`, `input_gfa`, `input_gff3`,
  `input_yaml` or `input_json` were decompressed and read. Each such input
  now takes the Python path, traced as the new fallback reason
  `gzip-magic`, so both modes give the same result. Files the engine reads
  by path (`verify`, `strip`, `verify-links`), and YAML or JSON files that
  `convert` hands over as they are on disk, were already decompressed once,
  as on the Python path, and are unchanged.

- **Engine-mode `verify-links` reads its inputs by path (ABI 0.6;
  FAIR-bioHeaders-Tools#283, specs/010-engine-streaming-links).** The engine
  now reads the target and every parent itself, in 1 MiB chunks, never whole,
  so engine-mode memory no longer grows with the input. The `size-limit`
  fallback of `verify-links`, `LINKS_BUFFER_LIMIT` and
  `BIOHEADERS_ENGINE_LINKS_LIMIT` are removed; no run is too large for the
  engine. Standard input and non-regular inputs still take the Python path
  (`stdin`, `non-regular`). A file the engine then cannot open or read takes
  it too (`unreadable`), and so does one the engine refuses because it
  changed after the toolkit checked it (`changed`, a new fallback reason):
  another file saved over it (`os.replace`) during the run, or a directory,
  FIFO or device in its place. Output, exit status and every other fallback
  are unchanged.
  - **Memory.** `verify-links` on a 174 MiB parent (`/usr/bin/time`,
    maximum RSS): engine mode is 45 MiB, of which 44 MiB is an engine-mode
    run on a small file, so the parent adds about 1 MiB. The Python path is
    35 MiB, so engine mode is 1.3 times Python. Before ABI 0.6, engine mode
    was 217 MiB, against 35 MiB. A Linux test now checks that a 128 MiB
    parent adds under 32 MiB in engine mode.
  - **Pin.** `REQUIRED_ABI` is now `0.6`. The engine pin moves to the
    FAIR-bioHeaders-Tools `main` merge commit of #283, `395eb7f` (package
    version 0.5.0, ABI 0.6). No release has ABI 0.6 yet (PyPI's 0.5.0 has
    ABI 0.5), so the install hint says to build the engine from that commit
    until the next `core-v*` release.

- The engine pin moves to the released `core-v0.5.0` (`de083f1`;
  `fair-bioheaders-tools` 0.5.0 on PyPI, ABI 0.5); the Engine mode workflow
  still builds that commit from source. The ABI is unchanged. The
  engine-missing and ABI-mismatch errors now say `pip install
  fair-bioheaders-tools` (`ENGINE_RELEASED`), as PyPI's 0.5.0 has ABI 0.5.

- **`gff3.header_report` reports a malformed `derivedFrom` instead of raising
  (Tools-Python#31).** A present, truthy value that is not a YAML sequence
  (`#~derivedFrom: 1`, `1.5`, `true`, a mapping or a string) raised
  `TypeError` from the native-directive cross-check, so the gff3-validator's
  optional FHGFF3 header report crashed on an untrusted file. The schema
  layer now reports the contract's own finding: FHGFF3
  `properties.derivedFrom` is `{"type": "array"}` (bundled v0.6.0), so
  `schema.ok` is `False` with the type message. Ancillary readers
  (`cross_check`, link-form and genome-match) treat a non-sequence as no
  parent entries; the schema still receives the original value, never a
  repaired one. With no link form recorded, `genome_link` is `not checked`
  rather than claiming one; a valid independent `genomeReference` link, a
  valid parent list and `[]` keep their own results. The engine-backed path
  returns the same report: it takes its traced `python-raises` fallback where
  the pinned engine marks `reference_raises`, and its recorded
  `inexact-message` fallback where the port calls the vacuous cardinality
  finding exact for a non-sequence value. No core change is made here; the
  port's own text for that value is recorded for the core owner. Tests cover
  the reported scalars, falsy values, mapping and string values, the empty
  list, an independent reference link and a valid parent.
- **`verify-links`' `genomeReference` comparison and `fhgm.check_models`
  through the engine (opt-in, ABI 0.5; FAIR-bioHeaders-Tools#214 W6,
  specs/009-engine-w6-routing).**
  - **D-08 and parent rows.** With `BIOHEADERS_ENGINE=rust`, a
    `verify-links` target that records a `genomeReference` no longer falls
    back (`d08` is gone), and neither does a parent typed FHR only by the
    legacy `/fhr.json` rule (`legacy-fhr-json` is gone).
    - The engine reads each parent once and gives the Python reader's view
      of it (`ParentRow.reference`): its checksum, header type and
      metadata, or the reason the Python reader cannot read it (such as a
      non-finite number, a non-string key, invalid UTF-8, a line separator
      or an integer over Python's 4300-digit limit). The `derivedFrom` and
      `genomeReference` comparisons are then the Python path's own, over
      those values, so a parent the Python reader refuses is `not checked`
      with its reason in both modes, and no genome is scanned twice.
    - These cases fall back, traced:
      - a parent the Python reader raises on (`python-raises`);
      - engine limits;
      - a reason that is the engine's text, not the reader's
        (`inexact-message`).
  - **FHGM.** With the engine selected and `BIOHEADERS_EXPERIMENTAL_FHGM`
    open, the model layers come from the engine
    (`Engine.fhgm_check_models`).
    - It runs after the Python path's own contract selection, gate, draft
      warning and digest checks, so those behave exactly as before.
    - The report is used only when it is the reference's in full: the
      engine's FHGM bundle is this package's (the registry entry, the base
      registry and every artifact and base file's SHA-256, compared with
      `fair_bioheaders_tools.fhgm_bundle`), the same label, contract and
      disclosure, no inexact text and no pinned divergence.
    - Otherwise the Python path runs, traced:
      - `argument-type`;
      - `bundle-mismatch`;
      - `python-raises`;
      - `engine-limit`;
      - `inexact-message`;
      - `divergence`: decision 9's ECMA-262 whitespace, K3's Unicode
        version, or a header number whose exact value is not the one Python
        reads (`python-number`: excess precision, an exponent beyond f64,
        a non-finite float, an integer over Python's 4300-digit limit).
  - **Tests.** For every case in `tests/engine_commands_test.py` and
    `tests/engine_fhgm_test.py`, both backends give the same output, report,
    warnings or exception; where the engine's answer might differ, it falls
    back, traced, and the Python path gives the output. The cases include a
    seeded differential test over characters where ECMA-262, Python's `re`,
    `repr` or Unicode normalisation may disagree, a differential test over
    header numbers (excess precision, exponents, `inf`/`nan`, big, hex,
    octal and YAML 1.1 integers), and parents the Python reader refuses.
  - **Integers over Python's limit.** The engine keeps integers of any
    length exactly; the Python reader refuses a decimal literal over its
    integer string-conversion limit and cannot print a longer value. The
    limit is read when each command runs (`sys.get_int_max_str_digits()`,
    4300 by default, 0 for none, as on Python 3.10.0 to 3.10.6). A record
    holding such an integer now runs the Python path (`integer-limit`,
    traced) in `verify`, `verify-links` and the read hooks behind
    `validate`, `convert`, `combine` and the API (which install the Python
    reader's reading in the caller's record), so the error and exit status
    are the reference's. The routes where the engine reads as the Python
    reader does by the default limit (`verify-links` parents, FHGM number
    marks, `gff3.header_report`) run the Python path under any other limit
    (`integer-limit`).
  - **Scalars Python reads as another value.** When the engine rejects a
    record that the Python reader accepts, and the rejection comes only from
    how it reads scalars, the Python path's verdict stands, traced:
    `python-number` where the engine passes the record as Python reads it
    (its decimals as Python's floats: `0.99999999999999999999` is `1.0`, an
    integer) or cannot read an exponent beyond 64 bits
    (`1.0e-9223372036854775808`, Python's `0.0`), and `surrogate` for a
    quoted surrogate escape (`"\ud800"`, or a surrogate pair), which Python
    keeps as lone surrogates and no engine string can hold. This covers
    `verify`, `verify-links`, the read hooks, `validate`, `convert` and
    `combine`; the Python path's validation still runs through the engine
    on its own reading, so a deliberate decision-9 difference still gives
    the engine's error (`python-accepted`). A decimal `-0.0` now keeps its
    sign, as Python's float does (engine fix).
  - **Streams over the replay limit.** `verify` and the read hooks keep up
    to `REPLAY_LIMIT` (64 MiB) of standard input or a FIFO to run the Python
    reader again; past it they now keep the leading header block (up to
    `MAX_HEADER_BYTES` plus 1 MiB of comment, directive and blank lines),
    which is all the Python reader needs apart from the checksum's digest,
    taken from the engine. Where even that is not kept, or a framing error
    lies past it, the engine's verdict stands, traced `unchecked` (a
    failure in `scripts/check_engine_trace.py`).
  - **Python path output.** Where the Python path runs again to decide a
    `verify` or `verify-links` verdict, its output (warnings, `Checksum
    verified.`) is written only when its verdict stands, or before its own
    error; a `python-accepted` divergence prints only the engine's error.
    `verify-links` carries the Python target checks on rather than reading
    and warning about the target again. `verify` on an unreadable file
    fails with the Python reader's error text. A `verify-links` parent the
    engine cannot read but the Python reader may (a U+FEFF, an exponent
    beyond 64 bits) falls back as `inexact-message`, not `python-raises`.
  - **Feature detection.** An engine built before `fhgm_bundle` or
    `ParentRow.reference` reports the same ABI and version as one with them,
    so each route checks for its feature by name as well as by the pin; one
    without it runs the Python path (`missing-feature`, traced).
  - **Install hint.** Until an engine release had ABI 0.5 (PyPI's 0.4.0 has
    ABI 0.4), the engine-missing and ABI-mismatch errors said to build it from
    the pinned commit; with 0.5.0 released they say `pip install
    fair-bioheaders-tools` (see the pin entry above).
  - **CI.** `python -B -W error -c "import bioheaders"` runs before the tests,
    so an invalid escape (a SyntaxWarning from Python 3.12) fails CI.
  - **Pin.** `REQUIRED_ABI` is now `0.5`. The engine pin moves to the
    FAIR-bioHeaders-Tools `main` merge commit of #280, `167c040` (package
    version 0.4.0, ABI 0.5; it carries #279's W6 exports and #280's
    follow-up: `ParentRow.reference`, `fhgm_bundle`, the PyYAML flow and
    block reader fixes). The next `core-v*` release replaces it.
  - Python stays the default.

- The engine pin moves to the released `core-v0.4.0` (`23c2ccd`;
  `fair-bioheaders-tools` 0.4.0 on PyPI, ABI 0.4); the Engine mode workflow
  still builds that commit from source.

- **`gff3.header_report` through the engine (opt-in, ABI 0.4;
  FAIR-bioHeaders-Tools#214 W3).**
  - With `BIOHEADERS_ENGINE=rust`, the report gff3-validator's `headers`
    extra uses (HDR-004..010) comes from the engine's port
    (`Engine.gff3_header_report`), whenever its result is this function's in
    full.
  - Otherwise the Python path runs, recorded as a `fallback` trace event:
    - arguments it refuses itself (`argument-type`: a bytes path, a tuple genome);
    - a GFF3 read from standard input, or a GFF3 or genome (a genome only
      when it would be read) that is non-regular (a FIFO) or unreadable;
    - a GFF3 or genome over 256 MiB (`BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT`);
    - a message whose text is the engine's (`inexact-message`, a PyYAML syntax error);
    - inputs the Python path raises on (`python-raises`);
    - engine limits.
  - Memory: in engine mode the GFF3 and the genome are each read whole, so the
    limit bounds memory where the Python path streams. A genome path costs a
    second scan of the GFF3.
  - Both backends return the same dict, or raise the same exception
    (`tests/engine_header_report_test.py`).
  - `REQUIRED_ABI` is now `0.4` (engine pin: see above).
  - Python stays the default.
- Fixed: `gff3.header_report(path, genome)` with a `PathLike` genome whose
  header records a `seqcol_id` raised `TypeError` (`", ".join` of a path in
  `genome_reference_result`). The genome label is now the path's text.

- **Breaking:** Python 3.9 is no longer supported (end of life October 2025);
  3.10 or later is required. `fair-bioheaders` and the `fhr` compatibility
  distribution now declare `>=3.10`, CI tests 3.10 and 3.13, and the dev
  dependencies resolve to black 26.10.1 and pytest 9.0.3 on every supported
  interpreter. The next release needs a version bump that reflects this (decided
  in the release PR).

- The engine pin moves to the released `core-v0.3.0` (`5ce10bd`;
  `fair-bioheaders-tools` 0.3.0 on PyPI, ABI 0.3), so the pin names a released
  commit; the Engine mode workflow still builds that commit from source.

- `-o /dev/stdout` and other descriptor outputs: closed standard streams
  (`1>&-`, which makes `sys.stdout` None) no longer break the flush before
  writing, and an unopened or out-of-range descriptor (`/dev/fd/N`) is an
  error naming the output. Descriptor and non-regular outputs are written in
  place and are not all-or-nothing (documented).

- `-o /dev/stdout` (and `/dev/stderr`, `/dev/fd/N`, `/proc/self/fd/N`) is
  written through a duplicate of that descriptor, in place, in both backends:
  to a pipe it used to fail (the writer tried to resolve and replace it), and
  a redirected file (`> out`, `>> out`) used to be replaced, losing what it
  already held.

- Engine mode (`BIOHEADERS_ENGINE=rust`, opt-in): `bioheaders combine` (and
  the `fhr-*-combine` commands), `convert` and `metadata --stats-from` now run
  through the `fair-bioheaders-tools` engine's ABI 0.3 writers
  (`Engine.combine`, `Engine.convert`, `Engine.vital_stats`;
  FAIR-bioHeaders-Tools#214, W2 slice D). The engine stamps and validates
  `combine`'s header and streams the combined file (hashing the sequence once)
  into the toolkit's all-or-nothing writer, writes `convert`'s JSON, YAML and
  FASTA/GFA/GFF3 header text, and computes the `--stats-from` statistics.
  Output, warnings, exit statuses and error messages are unchanged: an engine
  rejection or I/O error replays the Python path for its message. These runs
  keep the Python path, each traced as a `fallback` event with its reason:
  standard input (`stdin`); `combine` metadata or a `convert` input that is
  not a regular file (`non-regular`); JSON-LD and HTML inputs or outputs
  (`form`); `.gz`/`.bgz` outputs (`bgzf-output`, the toolkit's BGZF writer);
  a `--stats-from` FASTA that is not a regular file (`non-regular`: a FIFO,
  pipe or process substitution cannot be read again for an error message);
  a YAML/JSON `convert` input, or a FASTA/GFA/GFF3 input's leading header
  block, over 64 MiB (`size-limit`; the engine holds about two to three
  times what it is given; `BIOHEADERS_ENGINE_CONVERT_LIMIT` in bytes
  changes it); and inputs an engine limit refuses that the Python path
  accepts (`engine-limit`). A header-sourced `convert` hands the engine only
  the bytes before the first record (decompressed as a stream), never the
  body; the record itself is still read from the whole file, as before. `REQUIRED_ABI` is now `0.3`; the engine pin names the
  released `core-v0.3.0` (see above).

- Engine mode (`BIOHEADERS_ENGINE=rust`, opt-in): `bioheaders strip` and
  `verify-links` (and the `fhr-*-strip` commands) now run through the
  `fair-bioheaders-tools` engine's ABI 0.2 exports `Engine.strip` and
  `Engine.verify_parent_links` (FAIR-bioHeaders-Tools#214, W1 slice D). Output,
  exit statuses and error messages are unchanged: an engine rejection or I/O
  error replays the Python reader for its message, and a parent the engine
  could not check gets the Python reader's reason. `strip` output keeps the
  toolkit's all-or-nothing writer and BGZF for `.gz`/`.bgz` paths. These runs
  keep the Python path and give exactly its result:
  - `strip` from stdin;
  - `verify-links` from stdin or with a non-regular input;
  - `verify-links` with an input the toolkit cannot read (the Python path's
    error text and header-type label);
  - `verify-links` runs over 256 MiB in total on disk (until ABI 0.6; see
    the entry above);
  - `verify-links` with more than 4096 parents, or a parent file name over
    4096 UTF-8 bytes or not decodable (the engine's parent-set limits);
  - a target recording a `genomeReference` (D-08);
  - a parent typed FHR only by the legacy `/fhr.json` URL (Tools#215);
  - a target whose only engine errors are header-family (R17) errors, which
    `verify-links` has never checked (`verify` does). Whether it should is
    an open decision, recorded on FAIR-bioHeaders-Tools#214.

  Each fallback is written to `BIOHEADERS_ENGINE_TRACE` as a `fallback`
  event with its reason (`stdin`, `non-regular`, `unreadable`, `size-limit`,
  `parent-limit`, `label-limit`, `d08`, `legacy-fhr-json`, `r17-only`).
  Divergences stay `python-accepted` events, and the `Engine mode` workflow
  now fails only on those (`scripts/check_engine_trace.py`). The Python
  backend stays the default. `REQUIRED_ABI` is now `0.2`, so engine mode needs
  `fair-bioheaders-tools` 0.2.0 or the pinned Tools commit, and refuses an
  ABI 0.1 engine (PyPI `fair-bioheaders-tools` 0.1.0). The engine pin moves
  to the released `core-v0.2.0` (`4fab39a`; `fair-bioheaders-tools` 0.2.0 on
  PyPI, ABI 0.2).

- CI: the new `Engine mode` workflow builds the `fair-bioheaders-tools` engine
  from the FAIR-bioHeaders-Tools commit pinned in `.github/engine-pin.json` and
  runs the suite with `BIOHEADERS_ENGINE=rust`; `FHR_REQUIRE_ENGINE=1` makes an
  absent engine fail instead of reporting NOT_RUN. The toolkit still declares
  no dependency on the engine. `scripts/check_engine_pin.py` checks the
  installed toolkit and engine (outside the checkout) against the pin.
  The pin now follows the released `core-v0.1.0` (`fair-bioheaders-tools`
  0.1.0 on PyPI).

- NPP reports hash and scan a single private disk-backed capture, fail initial
  identity errors and observed source changes, classify genome references with
  the verifier's comparator, and retain completed layers on subprocess launch
  failures. Merge current JATS rendering without dropping link classifications.

- NPP identity guards compare DOI case/prefix/resolver spellings using the
  existing assembly-export resolver parser, without rewriting supplied values.
  Equivalent article DOIs no longer bypass collision checks or create a false
  scholarly-article conflict.

- NPP review hardening: require full-string safe-link matches, preserve XML
  text/attribute whitespace through character references, and load context YAML
  through the toolkit’s bounded parser. Regression tests cover the earlier
  provenance, context, XML, link and output-failure review fixes.

- NPP human reports include projection outcome, blocking issues and artifact
  scope with terminal escaping. Attempted projections no longer appear in
  `not_run`, whether they pass or are blocked (FAIR-bioHeaders-Tools#221).

- NPP projection now refuses unstable reports and changed input revisions; a
  disk-spooled physical snapshot is hash/size-bound to the report and rescanned
  for its logical checksum before rendering the captured header (FAIR-bioHeaders-Tools#221).

- NPP JATS projection: render L50/L90 and scaffold L50/L90 as counts, without
  incorrect bp labels. Preserve historical fixture/provenance bytes and record
  the four-row correction explicitly in parity checks (FAIR-bioHeaders-Tools#221).

- Opt-in Rust engine backend (Project 14 Phase 1; carried from
  FAIR-bioHeaders-Tools#217, specs/006-rust-core-read-verify there):
  `bioheaders/_engine.py` routes the Phase 1 read/validate/verify paths through
  the separate `fair-bioheaders-tools` engine distribution when it is selected
  with `BIOHEADERS_ENGINE=rust` or `bioheaders.set_engine("rust")`. The default
  stays the pure-Python reader and no public name changes. The engine is built
  in FAIR-bioHeaders-Tools and is not yet published, so this repository's CI
  runs the default mode only; the engine-mode tests skip with a NOT_RUN reason
  when the engine is not installed. No schema change.

## 0.14.0 (2026-11-26)

- Relocation release. The Python toolkit (the `fair-bioheaders` and `fhr`
  distributions, the `bioheaders` package, the deprecated `fhr` module and all
  13 commands) moved from
  [FAIR-bioHeaders-Tools](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools) to
  [FAIR-bioHeaders-Tools-Python](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python), which
  was created from FAIR-bioHeaders-Tools `main` at
  `c7abb7358bbe09796051caa663000cd43bd605f6` by a history-preserving
  `git filter-repo` import (FAIR-bioHeaders-Tools#206; record, path list and
  commit map in `docs/relocation/`). Package, import and command names, entry
  points and behaviour are unchanged; the packaged code is the same as at that commit,
  apart from repository URLs and version numbers. FAIR-bioHeaders-Tools becomes
  the Rust core library and keeps the 0.3–0.13 tags, releases and this file's
  earlier history; the Galaxy wrappers stay there, so their `@TOOL_VERSION@` is
  no longer a release holder of this package. Releases are published from this
  repository's `release.yml` through PyPI trusted publishing with PEP 740
  attestations, and archived under a new Zenodo concept DOI that continues
  `10.5281/zenodo.6762547` (FHR File Converter).

- First release of the Round 16A maintenance changes merged after 0.13.1
  (FAIR-bioHeaders-Tools#203; record in `docs/ROUND16-MAINTENANCE.md`): MD5
  sequence identifiers are requested with `usedforsecurity=False`; the export
  context and the FHGM prior-lane input are read with their size limits;
  a malformed `BIOHEADERS_FHGM_MAX_BYTES` no longer makes every command
  unimportable and is refused only when the FHGM lane is opened; the FHT HTML
  contract digest check applies to the draft lane; GFF3 header-report error
  grouping is explicit; `bioheaders-pin-audit` treats a run with no answered
  reference as unreachable; and the user guides (`docs/GETTING-STARTED.md`,
  `docs/PYTHON-API.md`) are added.

- `bioheaders metadata --json FILE` (or `-` for stdin) reads the metadata
  options from a JSON document whose keys are the options without their dashes
  (FAIR-bioHeaders-Tools#197, specs/005-metadata-json-options). Repeatable
  options are lists (authors as `name`/`orcid` objects, software as
  `name`/`version`/`uri`, `stat` and `extra` as `key`/`value`); `null` or `[]`
  means not given. The output is byte for byte that of the equivalent flags,
  with the same checks; unknown or duplicate keys, wrong JSON types,
  `NaN`/`Infinity`, invalid UTF-8, a byte order mark and documents over 1 MiB
  are refused, and metadata flags given with `--json` are refused (only `-o`
  and `--format` may accompany it). JSON only. The Galaxy metadata wrapper can
  then call the installed command and drop its helper script (follow-up after
  the release). No schema change.

## 0.13.1 (2026-11-20)

- Correct release citation metadata and run the shared version preflight in PR CI
  before tagging. The immutable v0.13.0 tag was an unsuccessful publication
  attempt: its citation still named 0.12.0, so the release guard stopped before
  any GitHub Release, PyPI package or container was published. No tag is moved.

- Deliberately bundle actual specification v0.6.1, v0.7.0 and v0.8.0
  tag artifacts, add normal default FHT 1.0 support and preserve the separate
  historical owning V7 lane. Refresh 119 exact publication inputs, including
  seven HTML triples and the 93-counterpart manifest. FHT HTML keeps the fixed
  v0.7.0 schema itemtype. External redirect activation and toolkit publication
  remain independent gates. Bundle the actual published native FHGM0.1 contract
  separately from the four-header registry, retain the opt-in implementation
  gate and explicit historical V7 replay, and keep all four validation layers
  separate. Deliberately test both accepted carrier bases without expanding
  their citation allowlist. Preserve the original 291-payload ledger.


- Round 15: deliberately refresh the gated owning FHT contract/suite to 93
  vectors and FHGM suite to 92. Implement FHT C1 BUSCO arithmetic and port the
  reviewed FHT typed HTML binding behind the existing opt-in; JSON-LD stays
  unsupported. Preserve FHGM per-rule evidence and unavailable-predecessor
  not-run results. No release/default promotion is implied.
- Enforce adopted R4 canonical checksums in metadata and nested standard file
  links; keep frozen published JSON Schema bytes unchanged. Refuse YAML
  directives/document-start wrappers, reject gzip trailing garbage, allow final
  NUL padding and verify FHCRC (shared #258/#267).
- Reuse the immutable shared reference checker with a dynamic current Tools
  declaration adapter and advisory schedule. No automatic repinning.

- FHGM draft lane (FAIR-bioHeaders-Tools#135 preparation, refs only): with
  `BIOHEADERS_EXPERIMENTAL_FHGM=1`, `bioheaders verify` on a GFF3 carrier reads the
  pinned FHGM development bytes - the native record contract and the transport
  overlay vendored as `bioheaders/schemas/fhgm-model-draft.json` and
  `bioheaders/schemas/fhgm-transport-draft.json` - and reports the model rules
  K1-K6 in their own `FHGM draft lane:` block, apart from the released FHGFF3
  header verdict, apart from the file checksum, and apart from the GFF3 feature
  layer, which stays with `gff3-validator`. `--fhgm-predecessor FILE` (repeatable)
  supplies the prior snapshots a revision pointer may resolve against, and only
  those. With the gate closed nothing runs: a carrier holding `x-fhgm-models`
  verifies exactly as it did before, because the key is already admissible under
  released docs/FORMAT.md R15. FHGM has no released contract - no `schemaVersion`,
  no schema URL, no registry row, no alias URL and no support claim (rule V7) - and
  this adds none: `bioheaders-pin-audit` reports the six new rows as
  `draft, not acceptance`. `tests/fhgm_conformance_test.py` scores the pinned
  62-vector development suite through the lane against the owning manifest's
  recorded layers. See `docs/FHGM-DRAFT-LANE.md`.


- JSON-LD (rule J1): the release context URLs of FAIR-bioHeaders-Specification
  v0.4.0 to v0.6.0 (raw tag and w3id), whose `jsonld/fhr.context.jsonld` is
  byte-identical to the bundled context, are known context URLs; they were
  refused. Release tag URLs under the old repository name, which return 404,
  are not added.
- JSON-LD (rule J5): a value with a base direction (`@direction`) is refused
  like a language-tagged value; it was dropped.
- HTML microdata (rule M1): an `itemref` on the item or any element inside it
  is refused by the FHR, FHP and FHGFF3 readers; it was ignored. The check
  covers every element in the item, including `<script>` and `<template>`
  elements and template content, which metadata extraction skips.
- The rule V6 warning for an FHR 1 record citing raw main suggests the current
  `schemaVersion` ("2.1", from the bundled schema) instead of "2.0".
- Read schema `pattern` and `format: date` as JSON Schema defines them. A
  pattern's `$` now matches only at the end of the value, as in ECMA-262, so
  `masking: "not-masked\n"` and other values with a trailing newline are invalid
  (Python's `$` also matched before a final newline). `format: date` is RFC 3339
  `full-date`, so years from 0000 are valid (`0000-01-01` was refused because
  Python's date type starts at year 1). One validator,
  `bioheaders.schema_validator`, is used for FHR, FHP, FHGFF3, GFF3 headers,
  microdata and `export-dcmi`; `bioheaders metadata --date-created` uses the same
  date rule. No schema changes.
- `bioheaders metadata`: `--format` must agree with any extension that names a
  format, so `--format yaml -o m.html` (or `-o genome.fa`) is refused instead of
  writing YAML under that name. Free-text options refuse bidirectional controls,
  directional marks, zero-width space and the byte order mark (U+202A-U+202E,
  U+2066-U+2069, U+200B, U+200E, U+200F, U+FEFF); ZWNJ and ZWJ stay allowed.
  `--stats-from` rounds `gcContent` halves up, exactly (1 G/C in 32 bases is
  3.13; Python's `round` gave 3.12), and the README says so.
- Tests: the installed-wheel round trip skips when `ensurepip` is unavailable.

- Galaxy: the FAIR-bioHeaders metadata tool no longer passes user text through
  the shell (review on galaxyproject/tools-iuc#8980). Its command holds only
  Galaxy-controlled paths; the parameter values go to an inputs configfile,
  and the new `fair_bioheaders_metadata.py` runs `bioheaders metadata` from it
  without a shell and prints the command to stderr. Quotes, backslashes, `$`
  and backticks still reach bioheaders unchanged (two new tests), and
  `tests/galaxy_metadata_tool_test.py` checks the command and the script.
- HTML writers refuse NUL in emitted metadata instead of silently losing it
  when the browser-compatible reader drops NUL. JSON/YAML metadata is unchanged;
  carriage returns remain losslessly encoded as character references. The
  FHR, FHP and FHGFF3 writers (`convert --to html`, `output_microdata`,
  `write_page`) check the whole record first and name the refused value's
  path; they also refuse lone surrogates (no UTF-8 encoding) and property
  names that are empty or contain ASCII whitespace (an itemprop attribute
  splits them), and `convert` writes no output. Other control characters and
  noncharacters are kept by HTML parsing and round-trip.

- HTML microdata readers agree on HTML parsing details. The FHR reader now
  treats `<script>` and `<template>` contents as inert, as the FHP/FHGFF3
  reader already did (MICRODATA.md M2, H6): properties or text inside them were
  read into FHR records. `<noscript>` content stays parsed by every reader, as
  in a parser with scripting disabled. All readers normalise raw CR and CRLF to
  LF, drop NUL from text and read NUL in attribute values as U+FFFD, as HTML
  parsing does; a `&#13;` reference still gives a CR.
- The FHP and FHGFF3 "unsupported schema version" messages say the reader has
  schemas for main as well as the listed releases.
- An FHGFF3 HTML page is parsed once per self-closing policy (twice), not three
  or four times, and the shared parser refuses input over 64 MiB when called
  directly (the CLI's stream reader already stopped there).
- The H8 table test compares each fixture's table with the rows built from the
  metadata extracted from that same page.
- `release.yml` also checks that the Galaxy `@TOOL_VERSION@`, the Claude Code
  plugin's `plugin.json` version and `CITATION.cff` name the tag's version.
- `bioheaders-pin-audit --exit-on-drift` also fails on a derived suite whose
  declared transform is a MISMATCH, a failed negative control and a merge-
  conflict marker, and says which on stderr; without the flag nothing changes.
  The text report names a copied-tree row with no provenance record as such
  and prints its reason on a `detail:` line instead of `- @ revision` and one
  long line.
- `scripts/smoke_container_image.sh` step 4 now always checks the tag: without
  a RepoDigest it compares the tag pull's image with the digest pull's instead
  of skipping. Its second example uses BioContainers, not Docker Hub.
- Docs: the Docker Hub decision is dated 2026-10-24 everywhere (retirement in
  code confirmed 2026-11-10); DISTRIBUTION.md records `latest` = `0.12` =
  `0.12.0` with its registry digests, and the README container example uses
  0.12.0.
- Galaxy: a verify test for a failed check labelled with a non-FHR header type.

- The CLI prints the experimental FHGFF3 HTML microdata warning and the FHT
  draft-lane warning as `FHGFF3: warning: …` / `FHT: warning: …` lines, once per
  run, instead of Python's `…/site-packages/…py:NNN: ExperimentalMicrodataWarning:`
  form with a source line; HTML-to-HTML `convert` printed the FHGFF3 one twice.
  The library still raises them through `warnings` for API users.
- Rule V7: the bundled FHT draft contract (`schemas/fht-draft.json`) is hashed
  when it is first loaded, and a `DraftDigestWarning` names both digests when the
  bytes differ from the SHA-256 recorded in `schemas/bundled.json`, since the
  pinned commit and digest the draft warnings disclose would not describe them.

- `bioheaders assess`: with `BIOHEADERS_EXPERIMENTAL_FHT=1`, an FHT record is
  validated against the bundled draft contract as `validate` and `verify` do
  (result valid or invalid; `schema_used` names the pinned FHT-Specification
  commit and the bundled bytes' SHA-256), and the report carries the V7 draft
  warning. With the lane closed (the default) FHT stays `not_assessed`. The
  capability matrix probe and docs/FHT-SELECTION-DESIGN.md are updated.
- `bioheaders assess`: the FHT draft note is added once, to the FASTA
  suggestion that names the schema, instead of to every FASTA suggestion; the
  "FHR schemaVersion 1 has no … field" note is limited to FHR records; the
  schema suggestion's example URL is the current w3id form
  (`https://w3id.org/fair-bioheaders/fhr/v0.6.0`) instead of the old
  FHR-Specification raw-main URL (rubric 1.1.1; no status rule changed).
- `bioheaders --help` lists `export-dcmi` after the other commands instead of
  first.

- Galaxy wrappers: add a fifth tool, **FAIR-bioHeaders metadata**
  (`fair_bioheaders_metadata.xml`), wrapping `bioheaders metadata`: every FHR field
  as a workflow-connectable parameter, authors and assembly software as repeats,
  no default date or masking, optional statistics from a FASTA, YAML or JSON
  output. Text values are passed unsanitized and single-quoted in the `=` form;
  line breaks and control characters are refused. To go to tools-iuc with the
  0.12.0 update (#171, #176).
- Show values read from an input escaped in messages and reports. The rule V4
  "unsupported schema version" message (validate, verify, JSON input) and the
  assess "cited schema:" line now quote the `schema` and `schemaVersion` values
  as the near-miss warning has since #174, so terminal escape sequences and
  bidirectional overrides are shown as `\x1b` or `\u202e` rather than acted on.
  Text and Markdown assess reports, and the batch summaries, escape control and
  format characters in the header lines they cite. One shared helper
  (`selection.shown`, `selection.escape_controls`) does this.
- `bioheaders export-dcmi`: every value written as an IRI (`taxon.uri`,
  `relatedLink`, `assemblyProtocol`, `resourceIRI`, `metadataRecordIRI`) must
  pass the FORMAT.md R14 link check, so `javascript:` and other schemes, and
  IRIs with whitespace or control characters (including the trailing newline a
  JSON Schema `$` pattern admits), give a rejected report instead of Turtle.
  Deeply nested JSON also gives a rejected report with the inputs preserved,
  instead of a bare error with no bundle.
- Fix a 0.10.0 regression: the HTML microdata depth limit (128 elements)
  applied to the whole document, and every HTML input is parsed for its item
  scopes, so a page whose item scope sat inside deep layout markup (for
  example the FHR example inside 130 `<span>` elements, accepted by 0.9.0)
  failed with "nested too deeply". The 128 limit now counts only elements
  inside the outermost open item scope, where the recursive readers walk;
  layout around the scopes may nest up to 1024 deep, which keeps the parser's
  ancestor scans bounded.
- Label FHGFF3 and FHP HTML microdata errors with their header type, known from
  the item scope's itemtype before the record loads, instead of "FHR:".
- Split HTML `itemtype` and `itemprop` attributes on ASCII whitespace only in
  the FHP/FHGFF3 reader, as the FHR reader already did: U+00A0 and other
  Unicode spaces are part of a token.
- CI: the specification comparison `tests/selection_test.py::test_bundled_copies_match_the_specification_releases`
  was skipped whole under CI's `--depth 1 --branch v0.6.0` clone, because it reached
  the missing v0.3.0 tag first. It now compares the current release before the
  loop, CI fetches the release tags, and `FHR_REQUIRE_SPECIFICATION=1` (set in CI,
  like `FHR_REQUIRE_FAIDX_TOOLS`) turns a missing checkout or tag into a failure.
  CI runs pytest with `-rs` so every skip is listed.
- CI: a new `fht-conformance` job runs `tests/fht_conformance_test.py` with
  FHT-Specification checked out at the suite revision pinned in
  `drafts.FHT.suite` and `BIOHEADERS_EXPERIMENTAL_FHT=1`; `FHT_REQUIRE_SUITE=1`
  makes a missing checkout or closed lane fail instead of skipping. Draft
  evidence only; no support claim changes.
- `bioheaders-pin-audit`: a `--checkout` path that does not exist crashed with
  ValueError (the resolver returned two values where three are unpacked); it is
  now reported as a miss. An unexpected crash exits 2 with its traceback, and
  `pin-audit.yml` fails on exit codes above 1 instead of hiding them behind
  `continue-on-error`. Findings still never fail it.
- `release.yml` no longer passes `secrets: inherit` to `container.yml`, which
  uses only the workflow's `GITHUB_TOKEN`.

- Cite the specification's assembly-statistics definitions, FORMAT.md rule R16
  (FAIR-bioHeaders-Specification#253), in the README, the `bioheaders.metadata`
  docstring and `specs/004-bioheaders-metadata/plan.md`, which said the
  specification defines no gap rule. R16 is on the specification's main branch
  and in no release yet: v0.6.0, the release this toolkit bundles, predates it.
  `--stats-from` already computes statistics that way; no behaviour change.

- Implement the adopted mapping-v1 fixed FHR v0.4.0 assembly projection through
  `bioheaders export-dcmi` and `bioheaders.dcmi.export_assembly`: deterministic
  qualified DCMI Turtle, explicit loss/omission/conflict reports and unchanged
  source/context byte preservation, including readable rejected inputs. Refuse
  other types/versions, existing output paths and invalid/conflicting data. No
  runtime RDF dependency, deposit adapter, canonical-format replacement or
  publication/official-label change (FAIR-bioHeaders-Specification#56).

- Add opt-in advisory pin currency and known-consumer reports (#167), keeping
  recorded integrity separate from same-path default-content comparison. Capture
  default branch commits, preserve digest-equivalent recorded revisions, withhold
  currency for unverified pins and expose missing consumer evidence. Classify
  filtered conformance manifests as declared derived relationships with whole
  parent and vector-list checks. Reporting writes nothing. Separately apply the
  explicitly approved dated FHT reconciliation: runtime 68 / audit 66 both name
  the 72-vector `be9bcc82` suite; the draft contract and all other pins remain
  unchanged.
- Extend the existing capability-matrix checks from #172 with explicit execution
  conditions beside each cited test, including parameterized test references and
  prose citations. Reject undeclared, stale and detached conditions. The shared
  suite ledger retains #181's runner column and interpreter-specific JSON-LD
  accounting; historical measurements are dated and attributed.
- Add wrapped FASTA indexing probes with exact hand-computed rows. Negative
  controls reject both an unwrapped fixture and a last-line-wins scanner, so
  first-line width behavior cannot pass by accident. The generated matrix has
  245 cells and 191 probes; the expanded tests retain all 16 original #172 tests
  and all five initial #181 additions, plus the reviewed #173 controls and both
  #181 review fixes. Eleven deliberate-defect controls must reject their defects.
- Preserve #172's installed-package isolation, immutable tag inputs, EOF/line-width
  checks, published-grid digest and read-only CI. Add the dedicated orphan-footnote
  mutation control and matrix/metadata guidance cross-links. These extend existing
  guards; they do not imply that the original orphan guard was absent.
  These matrix changes make no runtime, dependency, schema or consumer pin
  changes (specification #211 item 5).
- CI: a routing guard (`tests/schema_validator_routing_test.py`) parses every
  module under `bioheaders/` with `ast` and fails if any module outside
  `bioheaders/schema_validator.py` references the stock
  `jsonschema.Draft202012Validator` or `FormatChecker`, aliased imports and
  re-exports included. The two assessment modules that deliberately keep the
  stock validator (#189 review) sit on an explicit allow-list whose entries
  fail once they stop importing it. This bounds direct references to those
  two symbols; other public entry points such as `jsonschema.validate` and
  `jsonschema.validators.validator_for` are outside the scan. The `assess/render.py`
  bare-`FormatChecker()` date divergence is pinned as recorded behavior with
  its remediation named in the failure text. No runtime, dependency or schema
  changes.

## 0.12.0 — 2026-11-16

New command `bioheaders metadata` (#171, #175): schema-validated FHR metadata
from typed fields, with optional `vitalStats` computed from the FASTA. Also
the capability matrix, `bioheaders-pin-audit`, header-type-labelled CLI
messages and escaped near-miss warnings. No schema or contract change: the
bundled schemas are those of FAIR-bioHeaders-Specification v0.6.0, as in
0.11.0.

- **New command `bioheaders metadata` (Refs #171):** writes FHR metadata from
  typed command-line fields (`--genome`, `--taxon-name`, `--taxon-id`,
  `--version`, `--metadata-author`, `--assembly-author`, `--date-created`,
  `--masking` and every optional FHR 2.1 field, plus `--extra x-KEY=VALUE`),
  citing `https://w3id.org/fair-bioheaders/fhr/v0.6.0` with `schemaVersion`
  `'2.1'`. Required values are never invented: a missing one is listed and the
  command exits 1, and `--date-created` has no default. The record is
  validated against the bundled schema before anything is written; ORCID check
  digits, numeric taxon ids, real ISO dates and R14 link schemes are checked,
  and control characters are refused. The output has no `checksum`
  (`combine` writes it), and its YAML follows R11, R12 and R13 so it can be
  embedded as header lines. `--stats-from FASTA` streams plain, gzip or BGZF
  FASTA, headed or not, and computes `vitalStats` (totals, contig and scaffold
  counts, contig and scaffold N50/L50/N90/L90, GC content) under definitions
  stated in the README, since the specification defines no gap rule: contigs
  split at every run of `N`. `--stat KEY=VALUE` takes `readTechnology` or
  statistics from another tool. `--type` defaults to `fhr`; `fhp` and `fhgff3`
  are refused for now. No schema or contract change.

- Render near-miss schema citations and suggestions as escaped representations
  in warnings, preventing embedded terminal controls and forged lines while
  preserving supplied metadata, schema selection and command exit behavior
  (#140). Correct bundled-schema and selection documentation to describe the
  already implemented opt-in V7 draft lane (specification #244). Experimental
  FHGFF3 disclosures distinguish the merged canonical-documentation PR #16
  from the outstanding binding adoption and release.

- Extend [capability-matrix](docs/CAPABILITY-MATRIX.md) checks with an independent published-grid digest,
  citation and ledger tests, repeatable rendering, additional deliberate failure
  controls, and CI proof that checks leave generated files unchanged (Refs #211).
  Preserve the existing operation-specific diagnostic probes and native
  interoperability/parent-link evidence. Add matrix cross-links and clarify
  implemented-but-experimental FHGFF3 microdata wording; no runtime or pin change.

- Add a generated capability matrix with CLI evidence, contract-version and
  operation-specific compression coverage, a CI drift guard and deliberate
  failure controls (Refs #155). Run all six shared-suite formats against the
  installed commands in the matrix job. The matrix reports the existing FHT
  runtime/audit suite-record mismatch without changing either pin, and keeps
  FHGM implementation and release-dependent scope open.

- **Fix: every CLI message now names the header type it is about, and the FHT
  draft disclosure names its pin (FAIR-bioHeaders-Tools#162):** a failed
  `verify`, `validate`, `convert`, `combine` or `verify-links` printed
  `FHR: Checksum verification failed` (and the other `run()` verdicts) for every
  header type, so a tampered FHP, FHGFF3 or draft-lane FHT file told the user it
  had an FHR problem, and an FHGFF3 directive cross-check warned under `FHR:`.
  The commands now thread the resolved header type into every message emitter:
  the failure and warning prefixes follow the record (`FHR:`, `FHP:`, `FHGFF3:`
  or `FHT:`), while messages printed before a type can be known (an unreadable
  file, an unparsable header) keep the `FHR:` default. The FHT draft-lane
  warning now also carries rule V7's required claim — `(commit <full sha>,
  sha256 <digest> of those bytes)` from `drafts.FHT` in
  `bioheaders/schemas/bundled.json` — in both the CLI warning and the
  `ExperimentalDraftWarning`; previously a lane-on run named no commit and no
  digest (measured: 0 hits for `commit|sha256` in captured stdout+stderr). The
  disclosure is provenance only: no `schemaVersion`, no `versions.json` row, no
  w3id URL and no support claim is added for FHT or FHGM (rule V7), and `assess`
  still echoes the file's own `schemaVersion` faithfully without release
  framing. Default behaviour is otherwise unchanged: the vendored
  conformance-vector and CLI suites (FHP, FHGFF3, JSON-LD, microdata) run
  802 passed / 5 skipped / 0 failed byte-identically before and after, apart
  from the three label tests this PR adds, and exit codes are unchanged for
  every scenario captured in a 23-command default-behaviour transcript; the
  full `poetry run pytest` is green (2673 passed, 27 skipped). Genuine FHR
  output is unchanged (`bioheaders_test.py` still asserts `FHR: Checksum
  verification failed` for a tampered FHR file). The Galaxy verify wrapper's
  crash grep accepts the four type prefixes.

- **New reference class `copied-tree` in `bioheaders-pin-audit`
  (FAIR-bioHeaders-Tools#163):** the #241 gate modelled four classes of
  single-file references while the shared guidance gained a fifth — whole
  byte-copied upstream directories under one provenance record, the shape of
  `header/` in FHGM-Specification and FHGFF3. A `copied-tree` row names the
  authority (repository, revision) and the consumer's `provenance` record; the
  audit resolves every recorded path to the authority bytes **at that
  revision**, compares SHA-256 digests (hash, never stat: the measured case has
  eight same-size/different-digest files) and reports per-path `DRIFT-DIGEST`
  plus the set axes a per-file sweep cannot see: recorded-with-no-bytes,
  in-tree-but-unrecorded (declared `ignore` entries exempt), authority-only
  paths under an optional `prefixes` enumeration (`git ls-tree` / fixture walk;
  the HTTPS backend declines listings and says so), and paths present on only
  one side of two consumers' records via `against_provenance`. Rule 1 holds for
  trees: a copied tree of released material pinned at a branch — FHGM's
  `source.ref = "main"` — is reported unusable, not silently scored. Measured
  2026-11-16 against the specification at tag `v0.6.0`: FHGM's tree 29
  identical / 10 DRIFT-DIGEST (8 same-size; the model itself `fhgff3_linkml.yml`
  5,391 B `cc71178b…` vs 5,527 B `f09249cf…`), 10 paths recorded on the FHGFF3
  side only; FHGFF3's tree 49/49 FRESH; the same consumer scored against its own
  record's `main` pin is refused. The gate now also turns on this repository:
  all 26 specification-`v0.6.0` `examples/` files are vendored byte-identically
  with no copied-tree record, so the shipped table carries
  `spec-examples-tree@unrecorded` as a deliberate `ABSENT` — absence of a
  record is the finding, not a pass. Output stays advisory
  (`FRESH`/`DRIFT`/`ABSENT`, exit 0, `"wrote": []`): **a tree check never
  re-pins**; moving a pin or writing a record is a dated human commit. No draft
  gains a release shape (rule V7), and the class is a reference gate, not a
  feature-row resolver — carrier-layer verdict semantics stay with
  `gff3-validator#31` and the conformance suite (FHGM-Specification#22).
  `bioheaders/pins.json` moves to table version 2, 31 rows; the shipped audit
  measures 26 FRESH, 0 DRIFT, 5 ABSENT over HTTPS on 2026-11-16 with every
  negative control 404 as expected. Docs: docs/PIN-AUDIT.md ("The copied-tree
  class"), README, AGENTS.md.

- **New advisory command `bioheaders-pin-audit` (FAIR-bioHeaders-Specification#241
  reference implementation):** `bioheaders/pins.json` enumerates every cross-repo
  contract reference this repository holds in the four classes the issue names —
  `released-contract` (a specification **tag**), `draft-contract` (a commit),
  `conformance-suite` (the suite's own commit) and `base-carrier` (the released
  schema a draft embeds, at the tag that draft pins) — each with the authority's
  repository, revision, path and the recorded `sha256`/`bytes` of the pinned bytes.
  `bioheaders/pin_audit.py` resolves each row to the authoritative bytes **at the
  revision it names** (HTTPS at a literal ref with redirects refused, a local
  `git show`, or an offline `<repo>@<revision>/<path>` fixture directory), reports
  `FRESH` / `DRIFT` / `ABSENT` with both digests, runs a 404 negative control per
  backend and withholds verdicts from a backend that cannot produce a negative, and
  probes tracked files for unresolved merge-conflict markers (`git grep -I` for
  `^<<<<<<< ` / `^>>>>>>> `). It is non-gating and read-only: it never re-pins, and
  exits 0 whatever it finds unless `--exit-on-drift` is given. Released rows are
  compared to tags, never to `main`, because a self-consistency gate cannot detect
  drift that both sides of the comparison share; draft rows are labelled
  `draft, not acceptance` and nothing here gives FHT or FHGM a release shape (rule
  V7). Measured on 2026-11-15: 26 FRESH, 0 DRIFT, 4 ABSENT of 30 rows, the four
  ABSENT being documented holes (an unrevisioned `fhp.context.jsonld` copy, two
  filtered per-format suite manifests, and the FHGM base/carrier axis the toolkit
  does not hold yet — FAIR-bioHeaders-Tools#135). `.github/workflows/pin-audit.yml`
  runs the report on a schedule with every step `continue-on-error`. No existing
  command's behaviour, output or exit status changes: `bioheaders --help`, the
  installed command list, and the closed-gate and open-gate FHT verify transcripts
  are byte-identical before and after (docs/PIN-AUDIT.md).

- **Documentation counts corrected:** `AGENTS.md` said the package installs nine
  entry points and eight `fhr-*` names; `pyproject.toml` defines `bioheaders` plus
  eleven `fhr-*` (the count `tests/bioheaders_test.py::test_compat_distribution_matches`
  asserts), and `bioheaders-pin-audit` is a thirteenth script that is deliberately
  not an `fhr-*` name.

- **FHT suite pin refreshed the same day (FAIR-bioHeaders-Tools#153, follow-up to
  #159):** `drafts.FHT.suite` advances from FHT-Specification
  `24d3b033ab951ef7…` / sha256 `9b07179497bdc724…` (56,250 B, 66 `fht-fasta`
  vectors) to `7503b26423296ba0…` / sha256 `ab72fc985a2629df…` (59,791 B, 68
  vectors), because `FHT-Specification#46` merged about twenty minutes after #159
  landed and added `fht-fasta-gzip-multimember` (valid, R1) and
  `fht-fasta-gzip-sequence-tampered` (invalid, R3) with nothing removed and no
  pre-existing vector entry changed. **The contract row is untouched:** `fht.json`
  is byte-identical at `59ad9641adcb0e55…` (29,430 B) at `226f923c`, `24d3b033` and
  `7503b264`, so no contract byte moves — which is the point of holding the two
  axes as two records. Scored against the new revision: 75 passed, 62 skipped;
  against the old one, 1 failed / 72 passed / 60 skipped, the pin test naming both
  digests. `test_suite_manifest_matches_pin` now asserts digest, then size, then
  vector count, in that order: a measured case from the same day, FHGM's
  `development/conformance/manifest.json`, moved from `31f14f022ff08581…` (35,269 B)
  to `5620f00cbb4bcb4b…` (36,001 B) between its #15 and #17 with the same 31 vectors
  and the same `expected` outcomes, so a count-keyed check reports FRESH against the
  wrong bytes. FHGM stays unpinned here on purpose: the toolkit holds no FHGM
  reference, and `FHGM-Specification#18` is open and will move that manifest again.
  Docs: `docs/FHT-SELECTION-DESIGN.md` §6.2 supersedes the §6.1 suite row. No
  release shape for FHT (rule V7); no behaviour change.

- **FHT draft pin audit (FAIR-bioHeaders-Tools#153, FAIR-bioHeaders-Specification#241):**
  the reported stale `drafts.FHT` contract pin was re-measured and is **already
  fresh on `main`** since `fdc9677` — `schemas/fht-draft.json`, `revision`
  `226f923c28b680ed…` and `sha256 59ad9641adcb0e55…` are byte-identical to
  FHT-Specification `fht.json` at the named commit and at its live `main`, and
  nothing was re-pinned here. The stale bytes remain only in the immutable
  released `fair-bioheaders 0.11.0` wheel (`11c69d66…` at `b9ad19a6…`), which is a
  release decision, recorded in docs/FHT-SELECTION-DESIGN.md §6.1. What was
  missing is the other axis: `drafts.FHT.suite` now pins the conformance suite
  apart from the contract (FHT-Specification `conformance/manifest.json` at
  `24d3b033ab951ef7…`, sha256 `9b07179497bdc724…`, 66 `fht-fasta` vectors,
  labelled "draft, not acceptance"), and `tests/fht_conformance_test.py` fails by
  name when the manifest it scored is not those bytes — until now the vectors
  were read from whatever revision `FHT_SPECIFICATION` pointed at while the
  registry named only the contract. No selection, validation, warning or
  exit-code behaviour changes, and no release shape for FHT (rule V7).

- **assess:** the FASTA suggestion note no longer calls the protein header FHP
  draft. FHP has been a released contract since specification v0.4.0 (1.2 since
  v0.6.0); only the transcript header FHT remains unreleased, and the note now
  says so (FAIR-bioHeaders-Tools#155 audit). No schema, selection, validation or
  exit-code behavior changes: this is the appended note text of `suggest()` in
  reports and its test assertion, updated together.

- Version 0.12.0 for fair-bioheaders, the `fhr` compatibility package and its
  pin, the Claude Code plugin and the Galaxy wrappers; CITATION.cff, the README
  lead version, the capability matrix, the version test asserts and the plugin
  skill's `bioheaders metadata` note (now released in 0.12.0) follow.

## 0.11.0 — 2026-11-13

- **Documentation:** point pipeline authors to the merged upstream
  `fairbioheaders/combine`, `validate`, `convert` and `verify` modules in
  nf-core/modules, with installation commands. The separate Nextflow/Dockstore
  workflow remains in FAIR-bioHeaders-Nextflow. No runtime or module pins change.

Dotted BUSCO dataset versions (FAIR-bioHeaders-Specification#170): bundles the
schemas prepared for FAIR-bioHeaders-Specification v0.6.0 (FHR 2.1, FHP and
FHGFF3 1.2; specification#222), and adds the gated experimental FHT draft
selection lane (#144). The v0.3.x, v0.4.x and v0.5.0 schemas and rules V1-V6
are unchanged.

- **Schemas:** `fhp_schema.json` and `fhgff3_schema.json` are the v0.6.0
  schemas (byte-identical to specification `main` at commit
  `1bae89db257c4733ad8522b74abc808746a0cc34`); `schemas/fhp-1.2.json` and
  `schemas/fhgff3-1.2.json` are new frozen copies, and `schemas/bundled.json`
  names v0.6.0 as the current release, as 0.9.0 did for the then-un-tagged
  v0.5.0. FHR is unaffected: v0.6.0 names the unchanged FHR 2.1 schema (no
  completeness slot; there is no FHR 2.2), `fhr_schema.json` and its
  compatibility copies and the frozen 1.0/1.1/2.0/2.1 snapshots keep their
  released bytes. The v0.3.x/v0.4.x/v0.5.0 copies and rules V1-V6 are
  unchanged, so records citing them validate exactly as before.
- **The 1.2 contract (spec#222):** `completeness.lineageDataset` accepts the
  dotted dataset versions the BUSCO user guide documents, for example
  `diptera_odb12.2`. The widening is held to the stated minor by the schema
  itself: a record citing a v0.4.x or v0.5.0 schema, or stating `'1.0'` or
  `'1.1'`, still rejects dotted ids.
- The FHP and FHGFF3 microdata readers now resolve `v0.6.0` citations to the
  bundled 1.2 copies.
- **Experimental FHT draft lane (#144):** with `BIOHEADERS_EXPERIMENTAL_FHT`
  set to `1`, `true`, `yes` or `on`, the toolkit recognises exactly one draft
  citation — the literal raw-main `fht.json` URL of FHT-Specification — and
  validates against the bundled draft contract
  (`schemas/fht-draft.json`, FHT `'1.0'` draft), reporting
  `ExperimentalDraftWarning`. FHT has no released contract: it has no entry in
  the shared release registry, no tag and no w3id alias, so an FHT tag URL or
  w3id URL stays rule V5, and with the gate off every FHT citation is read as
  FHR with the near-miss warning, exactly as before. This is a draft lane in
  preparation for publication, not a release of anything; the design and
  acceptance list are in `docs/FHT-SELECTION-DESIGN.md` (FHT-Specification#9).
- Examples and the FHP and FHGFF3 conformance fixtures follow the
  specification (v0.6.0-citing examples with recomputed checksums and 7 new
  vectors: 2 valid dotted, 5 invalid malformed-dotted). The Claude Code
  plugin skill keeps citing the released v0.5.0 schemas; its schema table
  and example follow v0.6.0 when the specification tag exists.
- CI checks out the specification commit that adds the v0.6.0 schemas, pinned
  by hash, until v0.6.0 is tagged.
- Version 0.11.0 for fair-bioheaders, the `fhr` compatibility package and its
  pin, the Claude Code plugin and the Galaxy wrappers; the README lead version
  and the version test asserts follow.
- Housekeeping: `scripts/smoke_container_image.sh` probes the registry
  anonymously when buildx is a user-level plugin (#143), and CITATION.cff
  carries the Zenodo version DOI and release date of v0.10.0 (#146).

## 0.10.0 — 2026-11-11

Near-miss schema warnings (rule V5; Tools#125) and the FHGFF3 typed HTML
microdata runtime for the reviewed binding (Tools#104, hardened into a shared
FHP/FHGFF3 reader in Tools#140/#141), plus the formal retirement of Docker Hub
distribution (Tools#49; documentation and workflow only, no user-visible
change). The bundled contracts stay at FAIR-bioHeaders-Specification v0.5.0
(FHR 2.1, FHP and FHGFF3 1.1), as in 0.9.0. FHGFF3 HTML support is
**experimental** while its binding awaits release (FHGFF3#16): it emits
`ExperimentalMicrodataWarning`. Runtime availability does not imply release
of the draft binding or website enablement.

- Rule V5 now warns on near-miss schema URLs (#125). A `schema` value that starts with
  `https://w3id.org/fair-bioheaders/` or a raw GitHub URL into the FAIR-bioHeaders org,
  yet matches none of the rule V1-V4 forms (the w3id path form `…/fhr/v0.4.0/fhr.json`,
  another type's file such as `…/fhp/v0.5.0/fhp.json` or a mistyped `…/main/fht.json`, a
  non-schema file such as `…/main/core.yaml`, a mistyped tag), is still read as FHR
  against the current schema — and now also prints an informational warning. `convert`,
  `validate`, `combine`, `verify` and `verify-links` print it on stderr and `assess`
  shows it in its text report. Validation outcomes, exit codes and schema selection are
  unchanged, and any other value — third-party profile URLs included — stays silent, as
  rule V5 requires. The suggested URL is derived from `schemas/bundled.json`; a value
  naming another type is reported as "read as FHR, not FHP" and gets no URL suggestion,
  never an FHT one, since no FHT contract is released.
- **Distribution (not user-visible):** Docker Hub is formally not a
  distribution channel (maintainer decision 2026-11-10, #49, Path B in
  `docs/DISTRIBUTION.md`). The never-executed secrets-gated Docker Hub push was
  removed from `container.yml`; GHCR remains the published image and
  BioContainers serves the Nextflow/Galaxy consumers. No behavioral change to
  releases.
Post-merge microdata hardening (Refs #140; follow-up to #139):

- FHP and FHGFF3 now share the bounded HTML tree, typed value reader and writer.
  Both reject schema URLs with trailing whitespace, typed containers lacking
  `itemprop`, and object containers lacking `itemscope`. Mixed FHR/FHP/FHGFF3
  item scopes are rejected by dispatch and by the typed readers.
- HTML writers encode carriage returns as `&#13;` so browser preprocessing
  preserves scalar whitespace. Template end tags cannot expose inert subtrees.
  Parsing stops at 128 open elements before expensive ancestor scans; excessive
  nesting keeps the existing readable depth error.
- FHGFF3 HTML reading and writing emits `ExperimentalMicrodataWarning` while
  its binding awaits release under FHGFF3#16. This does not release the binding.
- FHR and FHP retain their released self-closing leaf behavior. FHGFF3 retains
  HTML M2 behavior for non-void self-closing tags; the shared tree exposes this
  compatibility policy explicitly. Aligning the released readers needs a
  separate reviewed compatibility decision under #140.

FHGFF3 HTML microdata (FAIR-bioHeaders-Tools#104): the reviewed FHGFF3 binding
is implemented as an experimental runtime pending FHGFF3#16; it has not been
released. FHGFF3 JSON-LD stays refused.

- **FHGFF3 microdata (`bioheaders.fhgff3_microdata`):** a typed reader/writer for
  FHGFF3 `docs/FHGFF3-MICRODATA.md` (rules H1 to H8 on the shared M1 to M5 and R9),
  the binding named canonical by the shared `docs/MICRODATA.md` "Type-specific
  bindings" section (published through FAIR-bioHeaders-Specification#216/#217).
  The record scope carries the raw-main `fhgff3.json` itemtype (H1; the pre-rename
  repository URL is the same identity) and never the FHR or FHP one: an
  FHR-itemtype page is rejected instead of read as FHGFF3. The `schema` property
  selects the contract through the bundled registry (`selection`): `main` plus the
  fixed releases v0.4.0, v0.4.1, v0.4.2 (FHGFF3 1.0) and v0.5.0 (FHGFF3 1.1);
  anything else, including an FHR or FHP URL, is unsupported-version and is
  rejected, never silently validated as FHR (H2). Ordered arrays, nested
  `source`/`genomeReference`/`annotates`/`derivedFrom` objects, zero values, empty
  arrays, `false` and escaped Unicode and markup round-trip exactly (H3, H5, H6);
  repeated scalars and repeated array containers are rejected (H7). Script and
  template content and event-handler attributes are inert data (H6). Microdata
  carries no extension fields (M5): the writer leaves `x-` keys out and names
  them, the reader rejects them.
- **CLI:** `bioheaders convert` and `validate` now accept FHGFF3 HTML (`.html`
  input/output, `--from/--to html`, stdin, gzip/BGZF) beside the existing JSON,
  YAML, GFF3 and FASTA-header forms; the readable annotation table the writer
  emits is built from the same record as the metadata block and stays labelled
  asserted/producer data (H8). JSON-LD output for FHGFF3 keeps failing with a
  clear message: no reviewed FHGFF3 JSON-LD binding exists.
- **Fixtures:** the binding's conformance set — `minimal-reference`,
  `minimal-parent` and `rich-microdata` (HTML + canonical JSON + YAML) and the
  ten `invalid-*` rejection documents — is packaged under `examples/fhgff3/`
  (provenance in `examples/fhgff3/README.md`, copied from FHGFF3 `main` at
  commit `1bfccedbe444e5a9d9c39ae3e7d1b35e43df77e0`). The committed HTML is byte
  for byte the writer output; every negative fixture is rejected with a readable
  message. `tests/fhgff3_microdata_test.py` exercises all of it against the
  shipped package, including a wheel-install round trip outside the checkout.
- The README support wording follows: FHGFF3's released contract status
  (`"1.0"` in v0.4.0, `"1.1"` in v0.5.0) replaces the stale "not released yet",
  and the microdata support sentences replace the old refusals. `bioheaders
  assess` and all sequence byte paths are unchanged.

## 0.9.0 — 2026-11-04

Extension fields (R15; FAIR-bioHeaders-Specification#197, spec 015): bundles the
FAIR-bioHeaders-Specification v0.5.0 schemas (FHR 2.1, FHP and FHGFF3 1.1), which accept
top-level `x-` keys. The v0.3.x and v0.4.x schemas are unchanged.

- **Schemas:** `fhr_schema.json` (and its compatibility copies), `fhp_schema.json` and
  `fhgff3_schema.json` are the v0.5.0 schemas; `schemas/fhr-2.1.json`, `fhp-1.1.json`
  and `fhgff3-1.1.json` are new frozen copies, and `schemas/bundled.json` names v0.5.0
  as the current release. The v0.3.x and v0.4.x copies are unchanged, so files that cite
  them are validated exactly as before (rules V1 to V6 are unchanged).
- **Extension fields (R15):** a top-level key matching `^x-[A-Za-z0-9][A-Za-z0-9_.-]*$`
  may hold any value in FHR 2.1 and FHP and FHGFF3 1.1 records. Every other unknown key,
  an `x-` key in a nested object and an `x-` key in a record that states `'2.0'`/`'1.0'`
  or cites v0.4.x stay invalid, with readable messages (new module
  `bioheaders.extensions`). `combine`, `strip`, `verify` and JSON/YAML conversion keep
  them, R8/R11/R12/R13 apply to them, and the checksum covers them.
- **JSON-LD and microdata (J9, M5):** the canonical JSON-LD, schema.org export and
  microdata writers (FHR and FHP) leave extension fields out, and `convert` prints which;
  the JSON-LD readers (canonical, general and FHP) and the microdata readers (FHR and FHP)
  reject a document with an `x-` key (`--ignore-unknown-terms` drops them from FHR JSON-LD
  with a warning; FHP JSON-LD always rejects them).
- FHP microdata selects the v0.5.0 FHP contract too. `assess` reports the selected
  schema's own version (`2.1`) as `schema_used.version`, not the list of accepted minors.
  FHGFF3 header reports keep extension-field errors out of the genome-link result.
- Examples and the FHP, FHGFF3 and JSON-LD conformance fixtures follow the specification
  (v0.5.0 examples with recomputed checksums; 34 new vectors in the specification, 11 of
  them in these fixtures). The Claude Code plugin skill documents extension fields, and
  its schema table and example cite v0.5.0 with FHR `'2.1'` and FHP and FHGFF3 `'1.1'`.
- Version 0.9.0 for fair-bioheaders, the `fhr` compatibility package and its pin, the
  Claude Code plugin and the Galaxy wrappers; CITATION.cff and the README follow.
- CI checks out the FAIR-bioHeaders-Specification v0.5.0 tag.

## 0.8.6 — 2026-11-01

More FASTA extensions are recognised without `--type`, the Nextflow copies are removed
(now in FAIR-bioHeaders-Nextflow), and the package metadata points at this repository.
Follows FAIR-bioHeaders-Specification v0.4.2; the bundled schemas are unchanged.

- Tests: `fhr1_compat_test.py::test_old_toolkit_examples_still_validate` now skips, with the
  reason, when `git` is not installed, the source is not a git checkout or the `v0.3.1` tag
  is missing, instead of failing with `FileNotFoundError` (seen in FAIR-bioHeaders-Nextflow's
  converter-test container, which has no `git`).
- Removed the Nextflow modules and Dockstore workflow (`nextflow/`, `.dockstore.yml`), which
  moved to FAIR-bioHeaders/FAIR-bioHeaders-Nextflow (FAIR-bioHeaders-Nextflow#21) and are
  maintained there (v0.1.0); this repository's old Dockstore entry is archived (#123, #127).
  New CI (`dockerfile.yml`) builds and smoke-tests the Docker image when the Dockerfile changes.
- Packaging: the `documentation` URL in the package metadata (shown on PyPI) now points
  to this repository's README instead of the old FHR-Specification repository.
- File types: `.fas` is now inferred as FASTA by `convert`, `validate`, `combine`,
  `strip`, `verify` and `verify-links`, as are `.ffn`, `.frn`, `.fsa` and `.mpfa`
  (also when compressed as `.gz`/`.bgz`), so these no longer need `--type`/`--from`/`--to`.
  `.fas` was already replaced by `combine`'s default output name but not recognised
  elsewhere; the replaced suffixes are now derived from the same table so the two
  cannot drift apart again. `assess` recognises the same FASTA extensions.
- Tests: sync the FHGFF3 conformance fixtures with FAIR-bioHeaders-Specification
  (32 vectors, from 28: `fhgff3-version-3-trailing-whitespace`, `fhgff3-version-30`,
  `fhgff3-version-3x` and `fhgff3-version-3-1`). CI now checks out the specification at
  v0.4.2, so the comparison tests against it run instead of being skipped.

## 0.8.5 — 2026-10-28

Hardening: accept only the FHR JSON-LD context, restrict link schemes, and escape
JSON-LD in HTML script elements (#119). Follows FAIR-bioHeaders-Specification v0.4.2;
the bundled schemas are unchanged.

- JSON-LD reading (spec rule J3): a document read by expansion may use only the FHR
  context, by a known URL or an embedded copy, alone and on the top-level object. Any
  other context is refused before expansion with `FHR: JSON-LD: ...; only the FHR context
  may be used ...`: an embedded context that differs from the FHR context (for example one
  that maps an FHR key such as `genome` to another field's IRI), an
  extra context in an array, `@import`, `@vocab`, any nested `@context`, and `@nest`
  (which hides a property from JSON readers). A document
  compacted with a schema.org `@vocab` is no longer read; write it in the canonical form.
  Embedded contexts are compared as JSON with types kept apart, so `"@protected": 1` is not
  the FHR context. FHP JSON-LD was already canonical-only.
- Link schemes (spec rule R14): the canonical JSON-LD writer (FHR and FHP) and the
  schema.org export refuse a record whose `relatedLink`, `assemblyProtocol`,
  `accessionID.url`, software `uri`, taxon or author `uri` (or FHP `source[].url`,
  `predictionProtocol`) uses a scheme other than http, https, ftp, urn, doi or info, for
  example `javascript:`, `data:` or `file:`, or has whitespace, control characters or
  bidirectional formatting characters.
  `validate`, `convert`, `combine` and `verify` print `TYPE: warning: <field> uses the URI
  scheme '<scheme>'; ...` for such values in any format; the record stays schema-valid.
  Text becomes an IRI (`documentation` as `subjectOf`, `documentation` and
  `reuseConditions` in the export) only when it is an http, https or ftp URL, no longer any
  `scheme://` text. The export context's `id` and `url` must be http, https or ftp URLs.
- `bioheaders.jsonld.script_element()` and `script_text()` write JSON-LD for an HTML
  `<script type="application/ld+json">` element with `<`, `>`, `&`, U+2028 and U+2029
  escaped (spec rule J8). The microdata writers already escaped values; tests now cover
  values such as `</script>` and `<!--<script>`.
- Register FAIR-bioHeaders-Specification v0.4.2: `https://w3id.org/fair-bioheaders/<type>/v0.4.2`
  and the raw URLs at tag v0.4.2 select the same bundled schemas as v0.4.0 and v0.4.1.

## 0.8.4 — 2026-10-28

- FHR 1 compatibility (#113, #114): read FHR 1 records that cite the raw-main schema
  URL as FHR 1 again (FAIR-bioHeaders-Specification rule V6,
  docs/SCHEMA-VERSIONS.md). FHR 1 told writers to cite `https://raw.githubusercontent.com/FAIR-bioHeaders/FHR-Specification/main/fhr.json`
  with `schemaVersion: 1`, and since 0.7.0 raw-main selects FHR 2.0, so valid FHR 1
  files failed with `schemaVersion: 1 is not of type 'string'`. A record citing the
  raw-main `fhr.json` URL (either repository name) whose `schemaVersion` is the
  number 1 (`1` or `1.0`; not the string `'1'` or a boolean) is now checked against
  the bundled v0.3.1 schema by `validate`, `verify`, `convert`, `combine`,
  `verify-links` and `assess`, with the warning `FHR: warning: schemaVersion 1 via
  the raw-main schema URL is read as FHR 1 (v0.3.1); cite
  https://w3id.org/fair-bioheaders/fhr/v0.3.1 or move to schemaVersion "2.0"`. The
  exit status follows the v0.3.1 result. `assess` reports the v0.3.1 schema under
  `schema_used`. Every other record selects its schema as before; FHP and FHGFF3
  are unaffected. `bioheaders.selection.select_record()` and
  `bioheaders.schema_warnings()` expose the rule.
- HTML microdata without `data-fhr-type` now takes its numeric fields from the
  schema the record selects, not always the current one, so a record citing v0.3.1
  (or raw-main FHR 1) reads `schemaVersion` 1 as a number (rule M3, #114).
- A schema error for a number where a string is required now says to quote the
  value: `6.67 is not of type 'string'; quote the value exactly as written to keep it
  a string` (not for `schemaVersion`; #114).
- A microdata `schemaVersion` declared `data-fhr-type="string"` now stays a string
  (rule M3), so it never selects an FHR 1 schema (#114).
- Galaxy wrappers: merged into galaxyproject/tools-iuc (#8793) and published on the main Tool Shed as `suite_fair_bioheaders`; tools-iuc is now the canonical copy (#115, #116).

## 0.8.3 — 2026-10-27

- Add `bioheaders faidx` (#108, #109): write the `.fai` index that `samtools faidx`
  would write, and a `.gzi` for BGZF input, for FASTA (FHR or FHP) files with a
  header, so htslib-based tools (`samtools faidx REGION`, bcftools, pysam
  `FastaFile`, bedtools getfasta, JBrowse add-assembly, VEP) read the file
  through the pre-built index. The header is skipped as `strip` removes it and
  offsets count it; records follow htslib's `fai_build_core` rules, and for
  files without a header the output is byte-identical to samtools'. Duplicate
  sequence names are an error; the README lists every deliberate difference
  from samtools. CI installs samtools and pysam for the
  comparison tests.
- Move the nf-core-style `fairbioheaders/combine` and `fairbioheaders/verify`
  Nextflow modules from `fair-bioheaders` 0.8.1 to 0.8.2
  (`bioconda::fair-bioheaders=0.8.2`,
  `quay.io/biocontainers/fair-bioheaders:0.8.2--pyhdfd78af_0` and the Galaxy depot
  Singularity image), and regenerate their nf-test snapshots with nf-test 0.9.5 and
  Nextflow 26.04.6; the output md5s are unchanged (#107).
- The Dockstore workflow now uses the modules' BioContainers image instead of its
  `ghcr.io/fair-bioheaders/fair-bioheaders` override, and its conda profile only the
  Bioconda package, without a separate `pyld`: from 0.8.2 the Bioconda package and
  BioContainers image include `pyld`. Its test samplesheet gains a `jsonld` row with
  expanded JSON-LD metadata, which needs `pyld`, and its CI job checks that the
  workflow sets no container and that its Bioconda pin equals the modules' pins (#107).
- Galaxy wrappers: license the wrapper files under MIT, as in tools-iuc (`galaxy/LICENSE`; the toolkit stays MPL-2.0), add the maintainers as `<creator>`, and raise the tool profile from 24.0 to 25.0, for the IUC submission (#106).
- Galaxy wrappers, after the tools-iuc review (galaxyproject/tools-iuc#8793): `.shed.yml` is now a suite definition (one Tool Shed repository per tool plus `suite_fair_bioheaders`), and the help no longer claims that most tools read headed files; it says a headed FASTA must be given the `fasta` datatype by hand and points to the strip tool and the tool compatibility survey (#110).
- Galaxy wrappers: require only `fair-bioheaders`; the Bioconda package includes `pyld` from 0.8.2, so the tools use the single BioContainers image instead of a mulled one (#105).
- CI: run planemo's bio.tools xref check as a non-blocking step, so a bio.tools outage does not fail the Galaxy job (#102; merged just before the v0.8.2 tag, so the tag already includes it).

## 0.8.2 — 2026-10-23

- Move the nf-core-style `fairbioheaders/combine` and `fairbioheaders/verify`
  Nextflow modules from `fair-bioheaders` 0.5.0 to 0.8.1, now on Bioconda and
  BioContainers (`bioconda::fair-bioheaders=0.8.1`,
  `quay.io/biocontainers/fair-bioheaders:0.8.1--pyhdfd78af_0` and the Galaxy depot
  Singularity image), so their GFF3 nf-test cases (#83) run. The FHR test metadata
  now uses `schema: https://w3id.org/fair-bioheaders/fhr/v0.4.0` and
  `schemaVersion: '2.0'`, which 0.8.1 requires, and all snapshots were regenerated
  with nf-test 0.9.5 and Nextflow 26.04.6.
- The Dockstore workflow keeps its own `ghcr.io/fair-bioheaders/fair-bioheaders:0.8.1`
  image, because the BioContainers image lacks `pyld` (the `jsonld` extra) and so
  cannot read non-canonical JSON-LD metadata. Its conda profile now uses
  `bioconda::fair-bioheaders=0.8.1` plus `pyld` from conda-forge in place of PyPI,
  and its CI job checks that the image, the conda environment and the modules pin
  the same release.


- Document issue, project and code-review expectations in AGENTS.md (#97).
- Link to bio.tools entry for fair-bioheaders (#90; already includes Dockstore registration).
- Add FHP canonical JSON-LD and HTML microdata reading and writing (#58), using
  the reviewed FHP-Specification contracts. `convert`, `input_jsonld`,
  `output_jsonld`, `input_microdata` and `output_microdata` now work for FHP;
  FHR output is unchanged. FHP JSON-LD embeds the bundled context and known
  raw-main context URLs only, rejects unknown contexts, unsupported `@version`
  values, non-canonical documents, wrong or missing nested `@type` values and
  author types that contradict `nameType` or the ORCID/ROR identifier, and keeps
  ordered `@list` arrays, nested `derivedFrom[].accessionID` (`PropertyValue`),
  integer counts and absent optional fields. FHP has no schema.org export, so
  `--jsonld-profile export` and `--export-context` fail clearly for it instead of
  writing an FHR graph.
- Add the FHP microdata reader and writer (#58) from the reviewed
  FHP-Specification #5 binding. The reader accepts only the FHP itemtype (never
  FHR), supports the fixed v0.4.0/v0.4.1 releases and the bundled current
  contract for raw-main, and rejects unknown releases, repeated scalars and
  repeated array containers, malformed nesting, and metadata that exists only in
  `script` or `template` content. The writer emits escaped, inert standalone
  HTML with a readable table consistent with the embedded typed metadata.
- Bundle the FHP JSON-LD context as `bioheaders/fhp.context.jsonld`: a
  byte-identical copy of FHP-Specification `main` at commit
  `9931a30cd6cb77619cd8d53b91ab41b5aae95eca` (SHA-256
  `cb0b91c6bd55ff6026f0a3e7a30524c3a1d800922dbbf7117f6fe79c7760a984`). It
  reuses the shared vocabulary pinned to FAIR-bioHeaders-Specification v0.4.0
  (commit `84c2f90ab0e97c81d8afbf33eafe80ebade7a009`; `jsonld/terms.ttl`
  SHA-256 `0c641879818a1ce02ed10348b344cb11c37fd86c8a120a9f9bfe8e618d32042c`).
  The bundled FHP 1.0 schema is that release's `fhp.json` (SHA-256
  `e3f8f45260b833f931644e87ff7530cb9b4151e67094023dd96edde9a1d90366`). Context
  publication is coordinated through FAIR-bioHeaders-Specification#107. FHGFF3
  still has no JSON-LD or microdata form and continues to refuse both.
- Add self-contained FHP JSON-LD and microdata fixtures under `examples/fhp/`
  (canonical records from FHP-Specification, writer-generated `.fhp.jsonld` and
  `.microdata.fhp.html` files) with provenance in `examples/fhp/README.md`; the
  tests do not read a sibling checkout.
- Point the README and the Nextflow workflow README to
  [FHR-Nextflow](https://github.com/FAIR-bioHeaders/FHR-Nextflow) for the full pipeline
  (creation, conversion, stripping, GFF3 validation, FHP); this repository keeps the
  reusable combine/verify modules and a minimal example workflow.
- Enforce the FHGFF3 G1 `##gff-version` line grammar (#91): line 1 must be
  `##gff-version 3` with an optional `.x.y` version and optional trailing spaces or
  tabs, so near misses such as `##gff-version 30`, `3x`, `3.1`, `3.1.2.3` and `4`
  are rejected by `validate`, `verify` and `combine`. LF, CRLF and CR-only
  terminators are accepted, and a valid `##gff-version 3.1.26` line is preserved.
- Reject NaN and infinite numbers explicitly (FORMAT.md R13) for FHR, FHP and
  FHGFF3 metadata, naming the offending field (for example
  `FHR: vitalStats.gcContent is not a finite number`) instead of reporting a JSON
  serialisation error (#92).
- Warn, without changing the exit status, when a required value is empty in
  schemaVersion 2.0 or 1.0 metadata (#93). Each empty required string, list or
  object is named, as are author objects without a non-empty `name` and a taxon
  with neither a non-empty `name` nor `uri`, until the next major schemaVersion.
  The required values come from the selected bundled schema, including nested
  objects and list items; `validate`, `verify`, `combine` and `convert` print the
  warnings, once per command.

- Galaxy wrappers: add the bio.tools xref ([`fair-bioheaders`](https://bio.tools/fair-bioheaders)) and register links for Dockstore (#90).
- Add a Nextflow workflow, `nextflow/workflows/fairbioheaders`, that combines and then
  verifies metadata for a samplesheet of FASTA, GFA or GFF3 files, with docker,
  singularity, apptainer, conda and test profiles and a CI job, and register it on
  Dockstore with `.dockstore.yml`. The workflow runs fair-bioheaders 0.8.1 (the current
  BioContainers image; the modules themselves have moved to 0.8.1 from Bioconda (#101)).

- `combine` keeps a suffix that is not a known sequence extension in its default
  output name, so `GCF_000001405.39` and `GCF_000001405.40` produce distinct files
  instead of overwriting `GCF_000001405.fhr.fasta`; `.fas` is now treated as a
  sequence extension. It refuses to overwrite an existing default output,
  including a dangling symlink; give `-o` to write to that path anyway (an
  explicit `-o` writes through a symlink rather than replacing it). A non-regular
  sequence input (stdin, `/dev/stdin`, process substitution or a FIFO) writes
  stdout when `-o` is omitted (#77).
- Configure mypy in `pyproject.toml` (`explicit_package_bases`, plus
  `ignore_missing_imports` for the optional `pyld` dependency), fix its remaining
  type errors, and run `mypy -p bioheaders` in `pytest.yaml`, so the existing dev
  dependency is checked in CI (#78).
- Remove the unused `.github/workflows/stale.yml`, an unedited `actions/stale@v5`
  template that was disabled for inactivity and would close long-running issues
  and PRs if re-enabled (#78).
- Fix GFF3 handling (#75): `convert` to `.gff3` now writes `##gff-version 3` as
  the first line, so its output validates and round-trips (the file still contains
  metadata header lines only, as for FASTA and GFA). Every sequence output now
  checks the header family, so GFF3 requires FHGFF3 metadata and FHGFF3 metadata
  cannot be written to FASTA or GFA; FHP metadata cannot be written to GFA. Those
  files would be rejected by `verify`. `bioheaders.gff3.header_report`
  returns schema and genome-link results instead of raising when a `derivedFrom`
  item lacks `checksum`, a non-object item sits beside a valid one, or an
  `annotates` item has a string `accessionID`. Native directive values split across
  read chunks are no longer truncated, including when a boundary falls just after
  a directive name whose line continues (for example `#!genome-build` followed by
  `-accession`). A compared directive line longer than 64 KiB is ignored (it is
  still hashed), and invalid metadata with several `annotates` items uses the
  first one that has a checksum. The `combine`, `strip`, `verify`,
  `verify-links`, and `convert` help and the README now list GFF3 and the `.gff`
  and `.faa` extensions.
- The Nextflow `fairbioheaders/combine` module names a GFF3 output
  `.fhgff3.gff3`, matching the CLI and the FHGFF3 header family, and both modules
- The Nextflow `fairbioheaders/combine` module names a GFF3 output
   `.fhgff3.gff3`, matching the CLI and the FHGFF3 header family, and both modules
   gain GFF3 nf-test cases. The BioContainers image is updated for fair-bioheaders 0.8.1.
- Add the Zenodo DOI of v0.8.1 to CITATION.cff (10.5281/zenodo.23548408) (#86).


## 0.8.1 — 2026-10-21

- Security: verification now requires the root checksum line to hold only the
  checksum value, plain or quoted, with spaces (FAIR-bioHeaders-Specification
  docs/FORMAT.md R5). A comment, tag, tab or other text on that line is rejected,
  because the line is excluded from the checksum; so is a non-canonical base64
  value (R4). Header YAML is read with YAML 1.2 core-schema types and must read the
  same under YAML 1.1 (R12): explicit tags and plain values such as `010`, `1_000`,
  `1:30`, `yes`, `on` or `1e3` are rejected, dates are kept as written, and the
  writers quote strings that either YAML version would read as another type.
  Files written by earlier versions of the toolkit pass unless they hold such a
  plain value. See GHSA-4hc8-hc87-xvc8.
- Security: limits for hostile input. FHR header blocks are capped at 1 MiB (was
  16 MiB) and 10,000 lines, header YAML at 20,000 nodes and 64 levels of nesting,
  and metadata files (JSON, YAML, JSON-LD, HTML, also gzip-compressed) at 64 MiB
  after decompression. Running out of memory, malformed JSON-LD contexts that made
  PyLD raise `KeyError`, and other unexpected errors are reported as one `FHR:`
  line with exit status 1 instead of a traceback. Deeply nested YAML no longer
  aborts a whole `bioheaders assess` batch. See GHSA-76mq-wm9f-pv33.
- Security: `bioheaders assess --online` requests only globally routable unicast
  addresses: shared address space (100.64.0.0/10, used by some cloud metadata
  services), site-local IPv6 (fec0::/10) and IPv6 forms that carry a private IPv4
  address (6to4, Teredo, NAT64) are refused. Each request, with its redirects, must
  finish within three times the timeout.
- Security: `bioheaders assess` batch summaries escape file names and messages in
  `summary.md`, so a crafted file name can't inject HTML or a `javascript:` link,
  and `--pairs` paths must be relative paths inside the assessed directory.
  See GHSA-626v-93xc-945f for this and the `--online` change.
- Security: the Nextflow modules quote file names and `meta.id` for the shell, and
  pass `--type gff3` for GFF3 input (they passed `--type fasta`).
- `combine` and `strip` read a FIFO, process substitution or device input once and
  spool it; they read such input twice before, and wrote a file without its data.

- Select the schema from raw URLs with a multi-segment ref correctly: `refs/tags/v0.4.0`,
  `refs/heads/main` and a branch such as `feature/x` now raise
  `unsupported schema version` (rule V4) instead of falling through to the current
  FHR schema. Only the short `main` and `vX.Y.Z` refs select a schema, so an FHP or
  FHGFF3 record is never checked against FHR (#76).
- Microdata `itemtype` recognises the raw-main `fhr.json` URL under either repository
  name, `FHR-Specification` and `FAIR-bioHeaders-Specification`, as the 0.7.0 rename
  promised; writers keep the bundled schema's URL (#76).
- Type JSON-LD author nodes from an explicit v0.4 `nameType` before their `uri`
  (FAIR-bioHeaders-Specification docs/JSONLD.md rule J7): `Personal` writes
  `Person` and `Organizational` writes `Organization` in both the canonical form
  and the schema.org export. Previously the writers typed only from an ORCID or
  ROR `uri`, so a `nameType`-only author stayed `Agent` (#74).

- Add Galaxy wrappers in `galaxy/tools/fair_bioheaders` (FAIR-bioHeaders combine, verify,
  strip and convert), laid out for galaxyproject/tools-iuc and requiring
  `fair-bioheaders` 0.8.1 from Bioconda. `galaxy-tools.yml` runs `planemo lint`,
  `planemo shed_lint` and `planemo test` against the checkout.

- The Nextflow modules `fairbioheaders/combine` and `fairbioheaders/verify` now use the
  Bioconda package and its BioContainers image (`bioconda::fair-bioheaders=0.5.0`,
  `quay.io/biocontainers/fair-bioheaders:0.5.0--pyhdfd78af_0`, and the Galaxy depot
  Singularity image) instead of the GHCR image, so `nf-core modules lint` passes its
  Bioconda and registry checks. They will move to 0.8.0 once that version is on Bioconda.
  The GHCR image is still published for each release; `nextflow-modules.yml` keeps
  building and smoke-testing it from the Dockerfile.

- Reject header families incompatible with the file format in `combine` and
  `verify` (including the `fhr-*-combine` and `fhr-*-validate` commands): FHR
  supports FASTA/GFA, FHP supports FASTA, and FHGFF3 supports GFF3. A valid
  checksum no longer allows a mismatched family to pass verification (#72).

- Add a Claude Code plugin, `plugins/fair-bioheaders`, with a skill for adding,
  verifying, converting and stripping FAIR-bioHeaders headers with `bioheaders`, and
  a marketplace manifest (`.claude-plugin/marketplace.json`):
  `/plugin marketplace add FAIR-bioHeaders/FAIR-bioHeaders-Tools`, then
  `/plugin install fair-bioheaders@fair-bioheaders`. `tests/claude_plugin_test.py`
  checks that the skill's example still combines and verifies and that the plugin
  version follows the package version. AGENTS.md gains a section for using
  FAIR-bioHeaders in another project.

## 0.8.0 — 2026-10-19

- Escape `>` and `@` in FASTA header lines (FAIR-bioHeaders-Specification docs/FORMAT.md
  rule R11, #127): kseq-based readers start a record at either character anywhere in a
  line, so a raw one made them read a bogus record. The FASTA header writer (`combine`
  for FHR and FHP) double-quotes a string that holds one and writes `\x3E` or `\x40`;
  reading the header returns the real characters, and every other output format holds
  them. Output for metadata without these characters is byte-identical. `verify`,
  `fhr-fasta-validate` and `validate` (FASTA input) warn on a raw `>` or `@` in an FHR
  header line without changing the result.

## 0.7.0 — 2026-10-14

- The specification repository is now `FAIR-bioHeaders-Specification` (renamed from
  `FHR-Specification`; FAIR-bioHeaders-Specification#108). Raw GitHub schema and JSON-LD
  context URLs under either name are recognised: the bundled FHP and FHGFF3 schemas
  accept both, `assess` treats both raw-main FHR URLs as FHR, and both context URLs are
  known contexts. Links use the new name. Tests find a spec checkout under either
  directory name.
- Choose the schema from the record's `schema` URL, following FHR-Specification
  docs/SCHEMA-VERSIONS.md (spec 012, FHR-Specification#44): the raw-main URL selects
  the bundled current schema, a release's raw tag or
  `https://w3id.org/fair-bioheaders/<type>/vX.Y.Z` URL selects the bundled copy of
  that release, and a release that is not bundled, a release without that header
  type or a branch or commit URL is an error, `unsupported schema version`, never a
  check against another schema. The bundled schemas are FHR-Specification v0.4.0
  (FHR `schemaVersion` `"2.0"`, FHP and FHGFF3 `"1.0"`), with frozen copies for
  v0.3.0, v0.3.1 (FHR 1) and v0.4.0 listed in `bioheaders/schemas/bundled.json`.
  New module `bioheaders.selection`; `UnsupportedSchemaVersion` is a `ValueError`.
  `assess` reports `unsupported-schema-version` only for such URLs and otherwise
  validates (a wrong `schemaVersion` under a bundled URL is `invalid`), and
  `verify-links` recognises the w3id forms. **Breaking for v0.3 files that cite the
  raw-main URL with `schemaVersion: 1`**: they fail the current FHR 2.0 schema;
  cite `https://w3id.org/fair-bioheaders/fhr/v0.3.1` or update them (see README).
  Examples, conformance fixtures and the JSON-LD context are FHR-Specification
  v0.4.0's.

- Add `bioheaders convert --jsonld-profile export`, the one-way schema.org export of
  FHR-Specification feature 013 (`docs/SCHEMAORG-EXPORT.md`, rules X1 to X9). It writes
  a metadata-record `CreativeWork`, a `Grant` for `funding`, an `Observation` per numeric
  statistic (Units Ontology units), a `CreateAction` for `assemblySoftware` (with the
  protocol as `HowTo` only when the export context sets `assemblyProtocolHowTo`), a
  `ScholarlyArticle` for a strict DOI and a structured SeqCol identifier. The output is
  byte-identical to the specification's example and fixtures, which are copied into
  `tests/fixtures/schemaorg-export/`. It needs no new dependency.
  - Reading an export document fails with a message naming the canonical form.
  - Nested keys with no export target are left out with a warning.
  - The canonical JSON-LD output is unchanged and stays the default.
  - `bioheaders.jsonld.to_export` is provisional, like the rest of that module.
- Update current author/package metadata and private reporting contacts to `molik@fhref.org` and `wright@fhref.org`, including the compatibility distribution. Metadata checks confirm no non-email package/citation changes; runtime behavior and historical notices are unchanged.

## 0.6.0 — 2026-10-13

- Support the **draft** GFF3 annotation header FHGFF3 (FHR-Specification spec 007):
  - `.gff3` and `.gff` (plain, gzip, BGZF) are a new sequence kind `gff3`, with
    `fhr-gff3-combine`, `fhr-gff3-strip` and `fhr-gff3-validate`, and `--type gff3`
    for the `bioheaders` commands. The `#~` header goes after `##gff-version 3`; the
    leading block also ends at `##FASTA`, and `#~` lines on line 1 or after the block
    are rejected (rule G1). `combine` keeps the version line first;
  - the bundled `fhgff3_schema.json`, selected by an `fhgff3.json` schema URL, with a
    readable message when the required genome link is missing;
  - `verify` warns (`FHR: warning:`) where the header disagrees with `##species`,
    `##genome-build`, `#!genome-build` or `#!genome-build-accession`, without
    changing the result;
  - `verify-links` accepts GFF3 files and parents, so the genome → annotation →
    proteins chain verifies, and reports a `genomeReference` as matched only
    against an FHR genome that records the same SeqCol digest (it never computes
    one);
  - `bioheaders.gff3.header_report` gives the gff3-validator its header results;
  - `assess` reports FHGFF3 schema conformance;
  - JSON-LD and HTML microdata output are refused for FHGFF3.

  FHR and FHP output is unchanged. The usage error for a non-sequence file now
  reads `Expected a FASTA, GFA or GFF3 file`. A GFF3 parent given to `verify-links`
  is now checksummed instead of reported as `GFF3 headers are not specified yet`.
- Add a container image and Nextflow modules (#49). The image is built from a release's
  wheel on top of hash-locked runtime dependencies (`docker/requirements.txt`), for
  `linux/amd64` and `linux/arm64`, runs as an unprivileged user and has no entrypoint, so
  workflow managers can run scripts in it. The new `container.yml` workflow smoke-tests it
  and pushes `X.Y.Z`, `X.Y` and (for the newest release) `latest` to
  `ghcr.io/fair-bioheaders/fair-bioheaders`, and to Docker Hub when the
  `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` secrets are set; `release.yml` calls it after
  the GitHub release, and it can be run by hand for an existing release such as 0.5.0.
  `nextflow/modules/nf-core/fairbioheaders/{combine,verify}` are nf-core-template modules
  that attach validated FHR metadata to a FASTA or GFA file and verify an FHR file, with
  nf-test tests on the nf-core test data (`nextflow-modules.yml`). They use the GHCR image
  until `fair-bioheaders` is on Bioconda. The old `Dockerfile` (unpinned, `fhr-convert`
  entrypoint) is replaced.
- Support the **draft** protein FASTA header FHP (FHR-Specification spec 006):
  - the bundled `fhp_schema.json`, a copy of FHR-Specification `fhp.json`;
  - every command validates a record against the FHP schema when its `schema`
    is an `fhp.json` URL in FHR-Specification, and against FHR otherwise, so FHR
    results and messages are unchanged;
  - `validate` prints `FHP metadata is valid.` for FHP;
  - `combine` names its default output `X.fhp.fasta` for FHP metadata;
  - `.faa` is a FASTA extension;
  - JSON-LD and HTML microdata output are refused for FHP.
  New `bioheaders verify-links` reports each recorded `derivedFrom` parent as
  `matched`, `not matched` or `not checked` against files on disk, by checksums
  computed from their bytes, and never writes. `bioheaders assess` reports FHP
  schema conformance. Tests cover the 23 FHP conformance vectors and byte
  preservation for every residue class.

## 0.5.0 — 2026-10-10

- Add `bioheaders assess` (FHR-Specification feature 010): a FAIR checklist for the header of
  a FASTA, GFF3, GAF, VCF, GFA or other text file against the 41 RDA FAIR Data Maturity Model
  indicators, with the cited header lines and a suggestion in the file's own convention for
  each gap; no score. It reports FAIR-bioHeaders schema conformance separately, verifies
  recorded links against a `--related` file and reports name/length agreement as
  circumstantial evidence. Batch mode (`--recursive`, `--include`, `--exclude`, `--jobs`,
  `--pairs`, `--output`) writes per-file reports and `summary.json`/`.md`/`.tsv`,
  byte-identical on a re-run; 200 synthetic files took about 20 s on a laptop
  (`scripts/bench_assess.py`). Offline by default; `--online` (with `--online-timeout`)
  resolves only header identifiers and URLs, refusing private addresses and never sending
  file contents. The rubric (1.1.0), synonym and reference tables ship in
  `bioheaders/assess/data/`; the `bioheaders.assess` API is provisional. RDA indicator text is
  used under CC BY 4.0 with attribution. No new runtime dependency; existing commands are
  unchanged.
- Add JSON-LD (`.jsonld`, `--from/--to jsonld`) for FHR metadata, following
  FHR-Specification docs/JSONLD.md (feature 011): the record with its own keys, an
  embedded bundled context and typed nodes (`Dataset`, `Taxon`, `Person`/`Organization`/`Agent`
  from the author identifier, `PropertyValue`, `SoftwareApplication`, `VitalStats`). Output
  is byte-identical to the specification's examples. A `documentation` URL is written as
  `subjectOf`. The context also defines the node types at its root, so JSON-LD 1.0 tools such
  as validator.schema.org recognise them. Reading the canonical form (rule J1) needs no new dependency. 
  Other JSON-LD forms (expanded, compacted with another context, one record in `@graph`) are read by
  JSON-LD expansion (rules J3 to J5) with the new optional `jsonld` extra (PyLD, Python
  3.10+); terms that map to no FHR field fail the read unless `convert`/`validate` get
  `--ignore-unknown-terms`, which reports them as warnings. Nothing is fetched: contexts
  come only from the bundled copy. `convert --export-context FILE` adds the dataset `@id`, `url` and
  `keywords` and claims Bioschemas Dataset 1.0-RELEASE conformance only when complete
  (provisional). The new `bioheaders.jsonld` API is provisional. Existing formats and
  commands are unchanged.
- Document the MPL-2.0 transition for new project contributions from March 2025 onward, 
- preserve historical permissions and third-party notices, and align README/package/citation 
- licensing. No runtime behavior changes.

## 0.4.0 — 2026-10-08

0.4.0 renames the project; FHR metadata, checksums, and file handling are
unchanged, and every 0.3 command and import keeps working.

- Rename the PyPI distribution `fhr` to `fair-bioheaders` and the Python package
  `fhr` to `bioheaders`; the repository moved from FHR-File-Converter to
  FAIR-bioHeaders-Tools (old URLs redirect). Zenodo DOIs are unchanged.
- Add the `bioheaders` command with `convert`, `validate`, `combine`, `strip`,
  and `verify` (alias `checksum`) subcommands. The sequence subcommands detect
  FASTA or GFA from the file extension, including before `.gz`/`.bgz`, or take
  `--type fasta|gfa` (required for stdin). `python -m bioheaders` runs it.
- Keep the eight `fhr-*` commands with unchanged options, output, and exit
  status; they print no deprecation notice.
- Keep `import fhr` and `fhr.cli` as deprecated aliases: an `fhr` module, installed
  by `fair-bioheaders`, makes them the same module objects as `bioheaders` and
  `bioheaders.cli` and emits one `DeprecationWarning`.
- Publish `fhr` 0.4.0 as a compatibility distribution without code that requires
  `fair-bioheaders==0.4.0` and declares the `fhr-*` commands, so `pip install fhr`
  and `pip install -U fhr` from 0.3 keep working. It is built from `compat/fhr`.
- The release workflow builds, checks, attaches, and publishes both distributions.
- The packaged schema moves to `bioheaders/fhr_schema.json`; the root and
  `fhr/fhr_schema.json` copies stay for FHR-Specification's release checks.

## 0.3.3 — 2026-10-08 (patch release of v0.3)

- Read gzip, multi-member gzip, and BGZF FASTA/GFA (and metadata) input, detected
  by magic bytes and decompressed as it streams. Checksums cover the decompressed
  bytes, so plain and compressed copies validate with the same checksum. Corrupt
  or truncated gzip input is a concise `FHR:` error. Plain-file behaviour is
  unchanged.
- Write BGZF when an output path ends in `.gz` or `.bgz`, with a small
  standard-library writer (`fhr.cli.BgzfWriter`). Combine without `-o` keeps a
  compressed input's extension. Stdout is never compressed.
- Accept `-` for stdin and stdout in validate, strip, combine, and convert;
  add `--from`/`--to` format options to `fhr-convert` and `--from` to
  `fhr-validate`. Combine spools stdin to a temporary file in `TMPDIR`.
- Add `fhr.cli.open_input` and `fhr.cli.write_to` for compressed and standard
  stream input and output. No new dependencies.

## 0.3.2 — 2026-10-08 (patch release of v0.3)

- Stream FASTA/GFA validate, strip, combine, and convert in 1 MiB chunks with
  bounded memory (#24): about 35 MB peak instead of about 5x the file size, and
  faster. Checksums and outputs are unchanged.
- Limit FHR header lines to 16 MiB in total, with a clear error.
- Write all command outputs atomically through a temporary file and rename.
- Add `fhr.sequence_parts`, `fhr.read_chunks`, `fhr.cli.SequenceScan`,
  `fhr.cli.strip_parts`, and `fhr.cli.write_output` for streaming use; the bytes
  API uses the same code.
- Build and publish releases from a version tag: the GitHub release, and PyPI
  through trusted publishing. This is the first PyPI release since 0.1.1.

## 0.3.1 — 2026-10-08 (patch release of v0.3)

- Reject duplicate mapping keys in FASTA/GFA headers, YAML, and JSON; a later
  `;~`/`#~` line can no longer silently override an earlier header field.
- Reject YAML anchors, aliases, and merge keys (unbounded alias expansion and
  YAML 1.1-only merge semantics).
- Parse FASTA/GFA headers from the same byte lines that are hashed; only header
  lines must be UTF-8. Header lines must not contain U+0085, U+2028, or U+2029,
  which YAML reads as line breaks; the YAML writer escapes them.
- Require the checksum value on the checksum line itself as a single-line scalar.
- Require FHR lines to form the leading header block; reject `;~`/`#~` lines
  after the first FASTA `>` line or GFA record line, including concatenated files.
- Reject FASTA/GFA files that begin with a UTF-8 byte order mark; ignore one at
  the start of JSON, YAML, or HTML metadata.
- Read microdata with HTML implied end tags, whitespace-separated `itemtype` and
  `itemprop` lists, first-wins duplicate attributes, and microdata value attributes
  only on their defining elements. Typed values must match `data-fhr-type`.
- Report schema errors as a JSON path and message; report excessive nesting as an error.
- Development dependencies: pytest 9.0.3+ on Python 3.10+ (CVE-2025-71176) and
  black 24.3.0+ on Python 3.9 (CVE-2024-21503). pytest 9 does not support 3.9.

## 0.3.0 — 2026-10-07 (coordinated FHR v0.3, from v0.2)

- Package metadata moves from the checkout's historical 0.1.1 to the coordinated 0.3.0 target.
- Package the schema and CLI entry points so installed tools work outside the checkout.
- Replace inconsistent format-specific state with a preserved metadata mapping;
  input methods accept text, bytes, or readable streams. Optional fields are not filled with null.
- Validate parsed objects with date/URI format checking. Add assembly provenance,
  protocol, N90/GC, and supplied SeqCol support; preserve legacy software strings.
- Repair YAML output, FASTA/GFA combine and strip inputs, and failure exit codes.
- Preserve non-FHR sequence bytes and comments. Verify exact-byte SHA-512/256 over
  metadata plus sequence, excluding the checksum line. Regenerate old MD5/payload-only checksums.
- Serialize YAML headers safely and HTML with escaped values and explicit types.
- Add regression/installed CLI tests, update CI, guidance, examples, Docker, and Chicago citations.

Constructor keyword fields remain available; obsolete positional arguments need
migration to keywords. Empty optional defaults are no longer emitted. SeqCol
identifiers are preserved, not calculated or checked against sequence contents.
Sequence helpers currently read complete files into memory.

### Post-merge #139/#140 verification — 2026-11-11

Python 3.12: **2532 passed, 24 skipped**, including the 40 new shared-reader
regressions and the installed-wheel round trip outside the checkout. Ruff,
isort, Black, mypy and `git diff --check` pass. The first targeted run lacked
the Poetry build backend and permission for a localhost test; after installing
the backend and enabling local test sockets, the complete suite passes.
The Galaxy workflow includes #138's exact lint policy so wrapper tests can run;
Docker's daemon is unavailable locally, so Galaxy execution is verified in CI.
The stale shared runtime status is corrected separately in specification PR #219.
