# Python documentation plan (Tools-Python #3)

**Status:** planning artifact for [FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python#3](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/3).
**Agent:** Veronica (iceman-contributor-free, opencode-go) | **Family:** unknown
**Date:** 2026-11-30

This plan tracks the documentation/checker work that belongs to #3. It distinguishes
documentation acceptance from implementation, release, adoption and production gates.
It does not authorize registry publication, profile adoption, Q3b production claims,
or frozen-artifact changes.

## Acceptance matrix

| #3 acceptance criterion | Current state | Owned by #3 now | Dependency / separate gate | Evidence / next action |
| --- | --- | --- | --- | --- |
| Inventory migrated API/CLI/README guidance and assign maintained documentation source; cover install, supported interpreter/platform/core/ABI/contracts, public API, CLI/compat names, diagnostics, limits, upgrade/rollback. | README, GETTING-STARTED, PYTHON-API, DISTRIBUTION, NPP-INSTALLED exist; coverage is uneven and some is NPP-slice specific. | Yes - maintain this plan and keep docs indexed from README/GETTING-STARTED. | Registry publication (#4) for canonical PyPI install commands; Tools #205/#206 for Rust-core cutover details. | Keep README as entry point; GETTING-STARTED for installed use; PYTHON-API for API; DISTRIBUTION for packaging/release boundaries; NPP-INSTALLED for installed NPP evidence slice. |
| Preserve fair-bioheaders/bioheaders and fhr identities and existing application scope; explain Rust binding versus retained Python behavior without promising unimplemented features. | README and AGENTS describe split; NPP docs state provisional/path-based API. | Yes - audit wording on doc changes. | Rust core cutover decisions (#205). | Do not claim unimplemented features; keep `fhr` compatibility and `bioheaders` CLI identity explicit. |
| Examples through installed distribution outside source checkout, including valid/tampered/unsupported inputs, streams/bytes, structured errors, safe resource handling, explicit incomplete/not-run results. | NPP-INSTALLED + `scripts/check_npp_installed.py` cover the installed NPP path-based slice: outside-checkout imports, wheel direct_url/hash, engine pin commit, fixture/profile digests, valid/tampered/unsupported inputs, blocked projection (no artifact), journal/preprint parity, HTML preview, explicit not-run layer reporting, structured report fields, and provisional path-based Python API (`build_report`/`outcome_exit_code`/`render_text`). **Streams/bytes/resource-lifetime coverage is NOT_RUN in this checker** (it passes file paths to CLI and `build_report(str(...))`; internal file reads for checksums are not stream-API acceptance). | Yes for the path-based NPP slice and checker; broader installed examples incremental. | #4 for registry-installed examples; separate executed evidence required for streams/bytes/resource-lifetime. | Keep executed path-based evidence separate from proposed/NOT_RUN stream/bytes/resource-lifetime cases. Do not claim stream/bytes/resource coverage from this checker or this plan. |
| Python-native documentation/example tests (doctest or suitable Python tooling), fixture/provenance and assertion/count/receipt guards. Exercise actual installed binding; foreign/Rust-only tests cannot decide primary Python acceptance. | `check_npp_installed.py` is Python-native installed checker; pytest suite exists; docs are not fully doctest-covered. | Yes - keep checker Python-native and receipt-backed. | CI engine-mode workflow for pinned engine build. | Primary acceptance remains Python-installed checks. Rust differentials supplemental only. |
| Distinguish proposed examples from executed evidence. Keep normative semantics/spec links, supported package/engine/bundle versions and publication status truthful; do not invent checksums or working install commands for unreleased wrapper. | NPP-INSTALLED labels source-built local wheels and records SHAs; #17 reconciled pin wording. | Yes - required for every doc edit. | PyPI #4 for released install commands. | Use "source-built/local" labels until registry evidence exists. |
| Define API reference/docstring, command help, accessibility/readability, links and build/install troubleshooting acceptance; coordinate with existing website/consumer inventory rather than publishing website here. | PYTHON-API exists; README has CLI/API; docstrings uneven. | Yes - plan and incremental improvements. | Website #80 / org profile #14 for public-facing inventory. | Do not publish website; link to existing docs/issues. |
| Specify versioned documentation and examples to ship with each candidate artifact, documentation ownership and evidence needed for separate PyPI release plan. | DISTRIBUTION.md covers packaging; release-doc versioning not fully specified. | Yes - plan. | #4 owns actual PyPI publication. | Candidate artifact must include docs, checker, provenance, and executed receipt; PyPI release is separate explicit action. |

## Ownership and boundary corrections

- **Offline JATS XSD validation ownership is Rust/Tools** (#205/#208, maintainer correction recorded on #3 2026-11-30). Python retains installed CLI/API/application docs and may keep supplemental comparison evidence; it does not become the authoritative XSD implementation.
- **NPP profile 0.1.1** remains `adoption-pending`, `official: false`, `adoption_decision: null` unless an artifact-specific dated decision says otherwise. Documentation must not claim adoption.
- **Q3b/production Janeway compatibility** is external and open. Local source-built checks are not production acceptance.
- **Registry publication** is #4. Source-built wheel commands are local reproduction, not PyPI release instructions.

## Checker gap status

The #3 comment on 2026-11-30 recorded that neither checker asserted engine checkout
HEAD == pin commit. `scripts/check_npp_installed.py` now checks `git -C <engine-checkout>
rev-parse HEAD` against `.github/engine-pin.json` `commit` and records `engine_checkout_head`
in the receipt. `scripts/check_engine_pin.py` still validates version/ABI/import origin; it
does not take an engine checkout path. Extending it is optional follow-up if maintainers
want that check in the CI pin-check path as well.

## Downstream links (do not duplicate)

- PyPI publication: [FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python#4](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/4)
- Org profile plan: [FAIR-bioHeaders/.github#14](https://github.com/FAIR-bioHeaders/.github/issues/14)
- Website plan: [FAIR-bioHeaders/fair-bioheaders.github.io#80](https://github.com/FAIR-bioHeaders/fair-bioheaders.github.io/issues/80)
- Rust core / XSD validator ownership: [FAIR-bioHeaders/FAIR-bioHeaders-Tools#205](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/205), [#208](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/208)
- NPP/Janeway production gate: [FAIR-bioHeaders/FAIR-bioHeaders-Specification#292](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/292)

## Verification expectations

- Doc-only changes: `git diff --check`, Python compile for touched scripts, Markdown/local link checks.
- Checker changes: run affected checker against source-built/local artifacts outside checkout; record receipt path and digest.
- Do not claim CI green until observed on the PR head.
