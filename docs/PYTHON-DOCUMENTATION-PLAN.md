# Python documentation plan (Tools-Python #3)

**Status:** planning artifact for [FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python#3](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/3).
**Agent:** Veronica (Iceman Contributor Free, opencode-go) | **Family:** Iceman
**Date:** 2026-12-01 (planning-acceptance completion pass; prior 2026-11-30 slice by Veronica/unknown recorded in git history)

This plan completes the #3 planning acceptance criteria as a documentation/planning deliverable. It distinguishes **executed evidence** from **proposed/planned examples** and from **NOT_RUN**. It does not authorize registry publication, profile adoption, Q3b production claims, deployment, or frozen-artifact changes. It does not add runtime features.

## Evidence-status legend

| Label | Meaning |
|---|---|
| **EXECUTED** | Observed in a recorded run with identified artifact/environment/command/receipt or equivalent evidence. Do not generalize beyond the recorded scope. |
| **PROPOSED** | Planned example/case for a future executed run. Not executed; no pass/fail claimed. |
| **NOT_RUN** | Case identified but not executed in the cited evidence. Not a pass, fail, or skip-pass. |
| **BLOCKED** | Cannot be executed until a named dependency/gate is satisfied. |

## 1. Maintained documentation sources and inventory (#3 criterion 1,4,6,7)

| Source | Role / maintained scope | Primary maintainer responsibility | Status |
|---|---|---|---|
| `README.md` | Package entry point: install summary, identity (`fair-bioheaders`/`bioheaders`/`fhr`), scope, links to maintained docs. | Tools-Python maintainers; changes reviewed in PRs touching user-facing behavior/install claims. | Maintained. |
| `docs/GETTING-STARTED.md` | Installed-package quickstart, offline round trip, command selection, safety boundaries. | Tools-Python maintainers. | Maintained. |
| `docs/PYTHON-API.md` | Public Python API guide: supported classes/helpers, boundaries, errors, env gates. | Tools-Python maintainers; API changes require doc update in same PR. | Maintained. |
| `docs/DISTRIBUTION.md` | Packaging/distribution/release-boundary guidance. | Tools-Python maintainers with release owners for publication facts. | Maintained. |
| `docs/CAPABILITY-MATRIX.md` | Generated type/transport/version support matrix. | Generated/checked by `scripts/render_capability_matrix.py` and tests/workflow; do not hand-edit. | Maintained (generated). |
| `docs/NPP-INSTALLED.md` | Installed NPP source-built reproduction and boundaries; provisional NPP API notes. | Tools-Python maintainers; NPP/profile owners for profile status facts. | Maintained (slice-specific). |
| `scripts/check_npp_installed.py` | Python-native installed NPP checker (path-based slice). | Tools-Python maintainers. | Maintained (executed evidence tool). |
| `docs/PYTHON-DOCUMENTATION-PLAN.md` | This plan: acceptance mapping, example matrix, guards, ownership, handoffs. | Tools-Python maintainers; update on #3/#4 planning changes. | Maintained (planning). |
| CLI `--help` / argparse | Command interface contract for installed CLI. | Code owners; doc/examples must match observed help. | Maintained (code). |
| Docstrings | API reference details near code. | Code owners; no claim of complete coverage. | Partial/incremental. |

**Coverage inventory notes:** README/GETTING-STARTED cover install/commands/identities; PYTHON-API covers `fhr` container, `header_type`, `select_record`/`schema_for`, assess/DCMI/faidx/SequenceScan boundaries, and env gates. NPP-INSTALLED covers installed source-built NPP path-based slice and explicitly states NPP bytes/stream API is not exposed. Gaps requiring planned future executed evidence: installed stream/bytes/resource-lifetime examples, registry-installed command examples, full doctest coverage, and released-artifact documentation packaging receipts.

## 2. Planned example matrix: paths, streams, bytes, resource lifetime (#3 criterion 3)

All examples below are **PROPOSED** unless marked **EXECUTED**. Proposed examples must be run only against an identified installed artifact/environment outside checkout; results must be recorded before being labeled executed.

| ID | Case | Input form | Installed API / command to exercise | Expected outcome | Evidence status | Notes / dependency |
|---|---|---|---|---|---|---|
| E-PATH-VALID | Valid metadata validation from file path | File path | CLI: `bioheaders validate <file>`. Python API (alternative case): construct `bioheaders.fhr()` record, load via documented stream loader (e.g., `record.input_json(stream)` / `record.input_yaml(stream)`), then call `record.fhr_validate()` | Valid; exit 0 / no validation exception | PROPOSED | Use existing packaged/example fixture with recorded provenance. Record which surface (CLI/API) was exercised. |
| E-PATH-TAMPER | Tampered sequence/header checksum | File path | `bioheaders verify <tampered-file>` | Integrity/checksum failure; exit nonzero; no pass claim | PROPOSED | Tamper bytes in a disposable copy; record exact mutation. |
| E-PATH-UNSUPPORTED | Unsupported schema/version/contract | File path | `bioheaders validate` or NPP `bioheaders npp` as applicable | Explicit unsupported/refused outcome; exit nonzero; no silent fallback | PROPOSED | NPP unsupported-schema case is EXECUTED in NPP checker path-based slice (see E-NPP-*). |
| E-PATH-ERROR | Malformed input / missing file | File path | CLI command or Python API call | Structured/clear error; nonzero exit or exception; not reported as valid/NOT_RUN pass | PROPOSED | Cover argparse/ValueError/OSError boundaries separately. |
| E-STREAM-VALID | Valid metadata from stream/file-like object | Stream (`rb` file handle / BytesIO where supported) | Python `record.input_json(stream)` / `record.input_yaml(stream)` as supported by actual signature; `fhr_validate()` | Valid parse+validate | PROPOSED | Verify actual signatures before execution; do not claim BytesIO if unsupported. |
| E-STDIN-VERIFY-VALID | Intact headed sequence read from stdin | CLI stdin (`-`) | `bioheaders verify - --type fasta < intact.fhr.fasta` | Checksum verified; exit 0 | PROPOSED | Existing CLI verification surface. Requires an installed-package run outside checkout with fixture digest, command and output receipt before being marked EXECUTED. Not a direct NPP stream API. |
| E-STREAM-TAMPER | Tampered payload read from stream | Stream | CLI stream case: `bioheaders verify - --type fasta < tampered.fhr.fasta` (reads `sys.stdin.buffer`, computes/compares the checksum; `bioheaders/cli.py` `open_input`/`_verify_python`) | Invalid/tamper detected; nonzero exit; no pass claim | PROPOSED | The CLI stdin integrity check is **existing** (verify advertises `-` for stdin and compares the checksum). This payload-tamper case uses CLI verification only: Python `record.fhr_validate()` validates metadata and does not compare the connected sequence bytes against its checksum. Execution against an installed package outside checkout remains PROPOSED pending recorded installed receipts; source-tree probes are not installed acceptance. A genuinely absent direct bytes/stream NPP API is kept separate as E-BYTES-INTEGRITY-NPP (BLOCKED). |
| E-STREAM-UNSUPPORTED | Unsupported input via stream | Stream | Python/CLI stream-capable path | Explicit unsupported/refused error | PROPOSED | Same dependency caveat as E-STREAM-TAMPER. |
| E-STREAM-ERROR | Truncated/invalid stream | Stream | Python/CLI stream-capable path | Clear error; resource closed | PROPOSED | Resource-lifetime assertion required. |
| E-BYTES-META-VALID | Valid metadata bytes parsed and validated | Bytes/text (`bytes` UTF-8 decoded by `_text`, or `str`; `bytearray` is not currently accepted by `_text`) | Python API: `record = bioheaders.fhr(); record.input_json(b"...")` or `record.input_yaml(b"...")`; then `record.fhr_validate()` | Parse succeeds; `fhr_validate()` succeeds (metadata-contract validity only; no file-integrity checksum claim) | PROPOSED | Existing metadata-byte parsing APIs are named here; execution remains PROPOSED until run against installed package outside checkout with recorded receipt. Source-tree probes are not installed-package acceptance. |
| E-BYTES-META-MALFORMED | Malformed metadata bytes | Bytes | Same as E-BYTES-META-VALID (parse step) | Clear parse error (e.g., `JSONDecodeError`/YAML parser error); no valid record produced | PROPOSED | Covers malformed JSON/YAML bytes. Separate from checksum/tamper integrity cases. |
| E-BYTES-META-UNSUPPORTED | Unsupported-schema/unsupported-version metadata bytes | Bytes | Same as E-BYTES-META-VALID, then `record.fhr_validate()` or schema selection as applicable | Explicit unsupported/refused validation outcome; no silent fallback | PROPOSED | Use a fixture/constructed metadata payload that is syntactically parseable but unsupported by the selected contract; record exact contract/version. |
| E-BYTES-INTEGRITY-NPP | Direct NPP bytes/stream file-integrity interface | Bytes/stream | N/A - no public bytes/stream NPP API; NPP `build_report(path, ...)` requires a filesystem path; CLI `verify -` is separately available | N/A until capability exists | BLOCKED (capability unavailable) | **Genuinely unavailable direct byte/stream NPP API, kept separate from (a) metadata-byte parsing/validation and (b) the existing CLI stdin integrity check (E-STREAM-TAMPER).** Owning dependency: Tools-Python NPP/API design and/or FAIR-bioHeaders-Tools core capability for a direct bytes/stream NPP surface. Do not claim metadata-byte parse support or CLI stdin verification as satisfying this case. |
| E-LIFE-VALID | Resource lifetime - valid case | File/stream | Any API opening files/streams | Handles closed after success; no temp leak in test harness | PROPOSED | Use Python context managers; include fd/tempdir checks in test harness. |
| E-LIFE-ERROR | Resource lifetime - error case | File/stream | Parse/validate failure path | Handles closed on exception; no partial output artifact where contract forbids it | PROPOSED | For NPP projection, blocked projection writes no artifact - EXECUTED for path-based cases. |
| E-NPP-PATH-EXEC | NPP installed path-based valid/tampered/unsupported/blocked/text/API cases | File paths | `bioheaders npp ...`, `build_report`, `outcome_exit_code`, `render_text` | As recorded in NPP-INSTALLED/checker receipt | **EXECUTED (source-built local, 2026-11-30)** | Evidence: `docs/NPP-INSTALLED.md`, `scripts/check_npp_installed.py`; not registry-installed, not Q3b production. |

**API availability notes (factual):**
- `bioheaders.fhr.input_json` / `input_yaml` accept file-like/stream inputs (documented in existing API guide examples as `open(...,'rb')` streams) and also accept text/bytes values through `_read`/`_text` (bytes are UTF-8 decoded; a UTF-8 BOM is stripped). Metadata validation is separate: call `record.fhr_validate()` after loading. These are existing metadata-byte parsing/validation APIs; concrete byte cases above are PROPOSED until executed against an installed package outside checkout with recorded receipt. Source-tree probes are not installed-package acceptance.
- `bioheaders.npp_report.build_report(path, parents=(), require_all=True, kind=None)` is path-based and provisional; `docs/NPP-INSTALLED.md` states no public bytes/stream NPP API. A direct bytes/stream NPP interface remains BLOCKED as capability-unavailable (E-BYTES-INTEGRITY-NPP), separate from metadata-byte parsing/validation. **Existing CLI stdin integrity verification is a different case:** `bioheaders verify - --type <kind>` reads `sys.stdin.buffer` (`open_input`) and computes/compares the checksum (`_verify_python`), so valid/tampered stdin cases are PROPOSED pending installed evidence (E-STDIN-VERIFY-VALID / E-STREAM-TAMPER), not BLOCKED on an unavailable capability. File-integrity verification from a file path (`bioheaders verify <file>`) remains file/artifact oriented.
- CLI stdin/pipe behavior is command-specific; do not claim uniform stream support without command-level executed evidence.

## 3. Expected outcomes and installed API mapping (#3 criterion 3)

| Outcome class | Meaning | Expected report/exit behavior | Evidence label rule |
|---|---|---|---|
| Valid | Input satisfies the exercised contract/check | Exit 0; validation pass; no tamper/unsupported flags | EXECUTED only with recorded command/output/receipt. |
| Tampered | Bytes/content altered so integrity/checksum or bound artifact check fails | Nonzero exit; integrity fail; no pass claim | EXECUTED only with recorded mutation and result. |
| Unsupported | Schema/version/type/feature outside supported/selected contract | Explicit unsupported/refused; nonzero or structured refusal; no silent fallback | EXECUTED only with observed refusal. |
| Error | Malformed input, missing file, bad args, runtime/read failure | Nonzero exit / exception; diagnostic clear; not counted as valid | EXECUTED only with observed error. |
| NOT_RUN | Check identified but not executed (missing prerequisite, out of scope, not requested) | Report/summary marks NOT_RUN; never counted as pass | Must remain visible in receipts/summaries. |

**Guardrail:** a blocked projection, unsupported schema, missing parent, or NOT_RUN layer is not a success for that layer. Aggregate outcome must preserve layer status.

## 4. Python-native fixture provenance, assertion/count/receipt, and missing/zero/skipped guards (#3 criterion 4)

This section defines the **plan/requirements**. It does not claim new checker implementation beyond existing executed scripts.

### 4.1 Fixture provenance

| Requirement | Plan | Executed evidence / gap |
|---|---|---|
| Fixture identity | Every fixture used by an acceptance/example run has path, byte size, SHA-256, and source/provenance record. | EXECUTED for NPP path-based checker: `scripts/check_npp_installed.py` verifies fixture digests against installed `bioheaders/npp_profile/provenance.json`. Other example suites: PROPOSED. |
| Provenance source | Provenance file is versioned in-repo or in the installed package artifact being tested; its digest recorded in receipt. | EXECUTED for NPP profile provenance digest in checker receipt. |
| No invented fixtures | Synthetic fixtures must be labeled synthetic and carry generation inputs/commit; no invented biological provenance. | PROPOSED as a required check for future example suites. |

### 4.2 Assertion/count/receipt guards

| Guard | Required behavior | Status |
|---|---|---|
| Assertion count / case count | Receipt records total cases, passed, failed, errors, skipped, NOT_RUN, BLOCKED. A run with zero executed required cases is FAIL (not pass). | PROPOSED for general example suite; NPP checker records case results but should be treated as path-slice evidence only. |
| Missing required suite | If a required suite/case is absent from receipt, overall status is FAIL/incomplete. | PROPOSED. |
| Zero-case guard | `total_executed == 0` for a required suite => FAIL. | PROPOSED. |
| Skipped required case | Required case skip is FAIL unless explicitly marked optional with rationale; optional skips remain visible. | PROPOSED. |
| NOT_RUN visibility | NOT_RUN layers/cases included in receipt with reason; never collapsed into pass. | EXECUTED pattern in NPP reporting/checker; PROPOSED as general requirement. |
| Receipt schema/version | Receipt includes `receipt_version`, tool version, timestamp (UTC ISO8601), command args, environment, artifact identities, fixture digests, case outcomes, and summary counts. | PROPOSED general schema; NPP checker emits JSON receipt (existing executed tool). |
| Installed-package assertion | Tests/examples intended as installed acceptance run outside checkout and assert imports resolve to site/dist packages, not checkout paths. | EXECUTED for NPP checker (`inside` checkout refusal, direct_url/wheel checks). PROPOSED for other suites. |

### 4.3 Python-native execution and installed-binding rule

Primary acceptance for #3 examples/docs is Python-native: run through the installed `bioheaders` package/CLI as exercised by Python tooling/scripts. It is not delegated to Rust-only tests or foreign harnesses.

**Binding-backed acceptance (required when engine/binding path is exercised):** proposed/executed acceptance cases that depend on the Rust engine/binding must select and verify the installed engine/binding, record origin/version/ABI (and wheel/direct-url/SHA-256 when applicable), and fail when the required binding cannot run or does not match the expected pin/ABI. Rust/core engine calls may occur underneath Python acceptance, but a Python-only run does not satisfy a binding-backed case.

**Retained Python-only application coverage:** Python-only/application behavior (metadata parsing/serialization, CLI UX, docs, packaging checks, retained Python assessment/export/statistics/indexing behavior as applicable) is separately identified and tested in Python. It must not be mislabeled as binding-backed engine verification. Cross-language differentials are supplemental and separately labeled.

## 5. Maintained documentation versioning and candidate-artifact shipping (#3 criterion 6,7)

| Artifact candidate | Documentation to ship | Versioning rule | Acceptance evidence required before claiming shipped |
|---|---|---|---|
| Source tree / dev checkout | README, docs/* maintained sources, scripts/check_*.py, AGENTS, capability matrix source/generator. | Git commit SHA + branch/tag; dev docs may be ahead of release. | N/A for release claim; label as source/development. |
| sdist | README, LICENSE, required docs, package metadata, schemas/contexts, scripts intended for distribution if packaged; no checkout-only assumptions. | Version == package version; changelog/release notes updated. | Build sdist, inspect contents, install in clean env outside checkout, run smoke/docs-example checks. PROPOSED. |
| Wheel | Installed package metadata, package data (schemas/contexts), console entry points; docs as package data only if intentionally included. | Version == package version; wheel filename/metadata recorded. | Build wheel, inspect RECORD/METADATA, install outside checkout, run smoke checks. PROPOSED. |
| Source-built local wheel (NPP slice) | N/A as published artifact; local reproduction docs + checker. | Pin commit + wheel SHA-256 recorded. | EXECUTED for 2026-11-30 NPP local slice; not a registry/publication artifact. |
| PyPI release (future) | sdist/wheel published; docs URLs/version references consistent; release notes/changelog. | Released version/tag; immutable PyPI artifacts. | Publication issue #4 gates; registry evidence required. BLOCKED on #4 human/publication actions. |

**Doc versioning policy (planned):** user-facing docs reference released version numbers only for released artifacts; unreleased changes labeled `main`/source-built with commit SHA. Capability matrix and generated docs must be regenerated/checked in CI. Any doc claiming "shipped" must cite release/tag and artifact.

## 6. Handoff to publication #4 and website/profile plans (#3 criterion 7 + user request)

### 6.1 Publication handoff (Tools-Python #4)

**Owned by #3 (complete for planning):** documentation source inventory, example matrix, outcome/NOT_RUN semantics, fixture/provenance/receipt guard plan, doc maintenance/versioning/candidate-artifact shipping plan, criterion-6 proposed checks, and this handoff.

**Owned by #4 planning (not execution, not #3):** plan PyPI project identity/owner/trusted-publisher continuity checks, release-owner/backup and credential/permission management *planning*, candidate artifact content/version/dependency/license/provenance *planning*, Python-native installed acceptance *planning*, optional staging/TestPyPI *planning* as separate from real publication, explicitly authorized human publication sequence *planning*, recovery/yanking/supported-version/security-fix/downstream handoff *planning*, and evidence requirements. Issue #4 is planning-only; completing #4 does not authorize or complete publication.

**Separately authorized operational/publication work (outside #3 and outside #4 planning completion):** account/permission/publisher/token changes, workflow/release execution, TestPyPI/PyPI uploads, tag/release creation, registry mutation, yanking/replacement publication, and any production/deployment action. These require explicit human authorization and separate evidence/gates; they must not be treated as completed by this plan or by #4 planning closure.

**Registry-routing note (maintainer direction 2026-12-01, planning/tracking correction):** Rust Tools → crates.io; Tools-Python → PyPI; Tools-R → CRAN; Tools-Perl → CPAN; Tools-Julia → General registration with JuliaPackages discovery. Controlling matrix/boundaries: [Tools #205 comment](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/205#registry-routing--maintainer-direction-december-1-2026). Keep Rust-core publication separate from native-wrapper publication; retain source/development vs published-support labels; preserve existing releases/identities. This updates planning/registry-link matrix/owner-handoff/exact-version release-evidence expectations; it does not authorize package publication.

| Package/registry planning row | Registry | Owner/publication planning owner | Exact-version release evidence (required before publication claim) | Status |
|---|---|---|---|---|
| `fair-bioheaders` (Python) | PyPI | Tools-Python maintainers/release owners per #4 planning | Published PyPI files/version/hashes/metadata, release/tag/SBOM/attestation evidence as available, clean registry install smoke, #4/#205/#296 linkage | Existing 0.14.0 published; future releases planning-only here |
| `fhr` (Python compat) | PyPI | Tools-Python maintainers/release owners per #4 planning | Same as above; compatibility dependency/entry points verified against published artifact | Existing 0.14.0 published; future releases planning-only here |
| Rust core/crates | crates.io | Tools/Rust-core owners per #210/#205 | crates.io package/version/owner/provenance evidence; separate from Python wrapper release | Separate planning/decision; not #3/#4 execution |

**Required handoff artifacts into #4:** this plan; NPP-INSTALLED executed local evidence; capability matrix; distribution doc; candidate artifact content checklist; registry-routing matrix row above; and unresolved human confirmations recorded on #4.

### 6.2 Website/profile handoff

- **Org profile**: [FAIR-bioHeaders/.github#14](https://github.com/FAIR-bioHeaders/.github/issues/14) - public-facing inventory only; no package publication claim from #3.
- **Website**: [FAIR-bioHeaders/fair-bioheaders.github.io#80](https://github.com/FAIR-bioHeaders/fair-bioheaders.github.io/issues/80) - website consumes released/approved docs; do not publish website changes as part of #3 closure.

#3 completion does not require website/profile publication. Website/profile may cite #3 artifacts only after they are merged and accurately labeled.

### 6.3 Criterion 6 proposed checks/evidence (concrete plan)

These checks are **PROPOSED** unless explicitly labeled EXECUTED in a cited receipt. Executing them is not required to close this planning issue; defining them concretely is.

| Area | Proposed check | Required evidence when executed | Status |
|---|---|---|---|
| API reference / docstrings | For each public API documented in PYTHON-API/README, verify signature, parameters, return/exception behavior, and boundary notes against installed package (`inspect.signature`, help/docstring, and targeted example). | Checklist mapping doc claim -> installed symbol/signature -> pass/fail; recorded package version/commit. | PROPOSED |
| Command help | Run `bioheaders --help` and `bioheaders <cmd> --help` for all documented commands in a clean installed env outside checkout; compare to GETTING-STARTED/README command table. | Captured help outputs (or digests) + diff/checklist against docs; command set matches installed entry points. | PROPOSED |
| Accessibility/readability | Review docs for plain-language headings, alt text/captions where images used, link text clarity, code-block labeling, and avoidance of color-only meaning; run markdown lint/readability check if adopted. | Review checklist with findings/dispositions; any lint tool output recorded. | PROPOSED |
| Links | Run local/CI markdown link checker for relative links and validate external links with recorded HTTP status policy; treat 503/transient failures per workspace rules (not silently pass). | Link-check report with command, date, pass/fail/known-transient classification. | PROPOSED |
| Build/install troubleshooting | In clean env outside checkout, exercise documented install/build troubleshooting paths (missing optional deps, engine ABI mismatch, checkout-import confusion, unsupported Python/platform) as applicable; verify error messages and doc guidance. | Case receipts with command, expected diagnostic, observed diagnostic, environment. | PROPOSED |
| Website/profile coordination | Confirm website/profile plans consume released/approved docs only; no publication from #3. | Links to #14/#80 and PR/issue disposition notes. | PROPOSED (coordination gate) |

## 7. Acceptance criteria assessment (planning)

| #3 criterion | Planning status | Evidence |
|---|---|---|
| Inventory migrated API/CLI/README guidance and assign maintained documentation source; cover install, supported interpreter/platform/core/ABI/contracts, public API, CLI/compat names, diagnostics, limits, upgrade/rollback. | Satisfied by plan | Sections 1,5,6; inventory table assigns sources/owners. |
| Preserve documented fair-bioheaders/bioheaders and fhr identities and existing application scope; explain Rust binding vs retained Python behavior without promising unimplemented features. | Satisfied by plan | Section 1 + existing README/AGENTS/NPP docs references; no new runtime claims. |
| Specify examples through installed distribution outside source checkout, including valid/tampered/unsupported inputs, streams/bytes, structured errors, safe resource handling and explicit incomplete/not-run results. | Satisfied by plan | Section 2 matrix covers file/stream/bytes/resource lifetime and valid/tampered/unsupported/error/NOT_RUN; executed vs proposed/blocked labeled. |
| Plan Python-native documentation/example tests (doctest or suitable Python tooling), fixture/provenance and assertion/count/receipt guards. Exercise actual installed binding; foreign/Rust-only tests cannot decide primary Python acceptance. | Satisfied by plan | Section 4 defines Python-native rule, provenance, counts, receipts, missing/zero/skipped/NOT_RUN guards. |
| Distinguish proposed examples from executed evidence. Keep normative semantics/spec links, supported package/engine/bundle versions and publication status truthful; do not invent checksums or working install commands for unreleased wrapper. | Satisfied by plan | Evidence-status legend; executed NPP slice explicitly scoped; no unreleased install commands invented. |
| Define API reference/docstring, command help, accessibility/readability, links and build/install troubleshooting acceptance; coordinate with existing website/consumer inventory rather than publishing website here. | Satisfied by plan | Sections 1,5,6.3,6.2; concrete proposed checks/evidence enumerated in §6.3; website/profile handoff explicit. |
| Specify versioned documentation and examples to ship with each candidate artifact, documentation ownership and evidence needed for separate PyPI release plan. | Satisfied by plan | Sections 5,6. |

## 8. Ownership and boundary corrections (retained)

- **Offline JATS XSD validation ownership is Rust/Tools** (#205/#208, maintainer correction 2026-11-30). Python retains installed CLI/API/application docs and may keep supplemental comparison evidence; it does not become authoritative XSD implementation.
- **NPP profile 0.1.1** remains `adoption-pending`, `official: false`, `adoption_decision: null` unless an artifact-specific dated decision says otherwise.
- **Q3b/production Janeway compatibility** is external and open. Local source-built checks are not production acceptance.
- **Registry publication** is #4. Source-built wheel commands are local reproduction, not PyPI release instructions.

## 9. Verification expectations

- Doc-only changes: `git diff --check`; Markdown/local link checks; Python compile only for touched scripts (none expected in this PR).
- Do not claim CI green until observed on PR head.
- Do not claim executed example evidence for PROPOSED/NOT_RUN/BLOCKED matrix cases.

## Downstream links

- PyPI publication: [FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python#4](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/4)
- Org profile plan: [FAIR-bioHeaders/.github#14](https://github.com/FAIR-bioHeaders/.github/issues/14)
- Website plan: [FAIR-bioHeaders/fair-bioheaders.github.io#80](https://github.com/FAIR-bioHeaders/fair-bioheaders.github.io/issues/80)
- Rust core / XSD validator ownership: [FAIR-bioHeaders/FAIR-bioHeaders-Tools#205](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/205), [#208](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/208)
- NPP/Janeway production gate: [FAIR-bioHeaders/FAIR-bioHeaders-Specification#292](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/292)
