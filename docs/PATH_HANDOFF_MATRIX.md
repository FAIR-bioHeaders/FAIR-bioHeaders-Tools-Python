# Path-Level Handoff Matrix and Python Retirement Inventory (Tools #266, #206, #215)

**Status: documentation-only inventory. It does not authorize deletion, movement, a
default change, a new implementation assignment or closing the retirement umbrella.**

This file replaces the earlier partial matrix. Its git history preserves that
partial version. It inventories the Python responsibilities remaining in
`FAIR-bioHeaders-Tools` at the revision below and reconciles them with the current
Rust engine, the Python toolkit handoff, native wrappers, Janeway, Nextflow, Galaxy,
NPP/MP-4, faidx and the separate Wasm/JavaScript ownership.

The architectural requirement is that `FAIR-bioHeaders-Tools` becomes entirely
Rust. Python remains supported through `FAIR-bioHeaders-Tools-Python` and the
consumer repositories that embed it (Janeway plugin, NPP, Galaxy wrappers,
Nextflow runtime). Final Python removal from Tools remains **blocked**; the
accepted G1 pair (toolkit `c8b9ff1`) is bounded evidence, not removal authority.

## 1. Authority and owning surface

| Source | Role |
| --- | --- |
| [Tools #266](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/266) | Final-removal child: owns the complete inventory and per-component disposition. |
| [Tools #206](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/206) | Owns Python repository/package ownership, history-preserving handoff and the gated D6 step 5 cleanup. |
| [Tools #215](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/215) | Owns cutover controls, comparison window, security-fix ownership, retirement decision and rollback. |
| [Tools #205](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/205) | Project 14 umbrella and original migration inventory. |
| [Specification #296](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/296) | Owns the shared acceptance and the bounded G1 decision. |
| [Relocation record](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/blob/main/docs/relocation/README.md) | Owns the import cut, path list, commit map and tag locations. |

This matrix is the durable inventory surface that #266 already links. It is
documentation, not a removal plan approval.

## 2. Revision pins and artifact identities

These pins describe **different artifacts**. A toolkit pin is not an engine pin;
an engine release is not a toolkit release; an installed wheel is not a Galaxy or
Janeway deployment.

| Item | Pinned value | Where it is evidenced |
| --- | --- | --- |
| Tools tree inventoried here | `af98c828ae9f4be4b8cdbd2da19efac6a50b61a5` (`main`, 2026-12-15) | Tools `git rev-parse origin/main` |
| Tools-Python source of truth | `92eaa3bc9f6f8c2a36dd84b005473b32c78ae409` (`main`, merge of Python #49) | Tools-Python `git rev-parse origin/main` |
| Released engine | `fair-bioheaders-tools` 0.10.0, ABI 0.7, tag `core-v0.10.0` at `e58c81895ffdd6023319286974bd65a605187b1e` | Tools-Python `.github/engine-pin.json`; ABI constant `crates/fair-bioheaders-tools/src/engine.rs:35` |
| Toolkit pinned by the engine CI | `8d62a524276f6fcfd304b8522c3877dcf3c6bc5c` | `.github/workflows/engine-python.yml` (`TOOLKIT_COMMIT`) |
| Accepted G1 toolkit pair | `c8b9ff1` (Tools-Python PR #37 merge), an ancestor of `92eaa3bc9` | [G1 acceptance](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/296#issuecomment-7520715031) |
| Toolkit release identity | `fair-bioheaders` 0.14.1 (published) | [Tools-Python #4](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/4) |
| Relocation cut | Tools `c7abb7358bbe09796051caa663000cd43bd605f6`; import head `bfd73ddc6d6037f9842f4bb95d4ebaf2fab72dc9` | Tools-Python `docs/relocation/README.md` |
| MP-4 frozen kit | Accepted/frozen 2026-11-28 | [Specification #293 acceptance](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/issues/293#issuecomment-7246947211) |

The Tools checkout still contains the **pre-relocation** Python tree. It is not the
maintained copy. For example, `bioheaders/_engine.py:29` here requires ABI `"0.1"`,
while the maintained Tools-Python copy at the pin requires ABI `"0.7"`
(`bioheaders/_engine.py:55`). The duplicate must not be used as evidence of current
engine compatibility.

## 3. Method, classification and completeness audit

### 3.1 Enumeration

Tracked Python at the Tools pin was enumerated from git, not from a working-tree
walk, so build output and untracked environments cannot enter the count:

```
git ls-tree -r --name-only HEAD | grep -E '\.(py|pyi|ipynb)$' | sort
```

Result: **158** tracked Python files (the December 2 issue text recorded 145 at
tree `65992f5`; the difference is later additions, not a disposition change).

Each path was compared with the Tools-Python pin:

- **123** exist at the same path in Tools-Python `92eaa3bc9` (relocated-owned).
- **35** exist only in Tools.
- Of the 123, **93 are byte-identical** and **30 have diverged**, including
  `bioheaders/_engine.py`, `bioheaders/cli.py`, `bioheaders/metadata.py` and
  `tests/engine_backend_test.py`. Divergence demonstrates that the Tools copies
  are stale snapshots, not a second maintained implementation.

Non-`.py` Python surfaces (embedded heredocs, inline `python -c`, packaging,
workflows, Galaxy XML helpers, shell-embedded Python) are enumerated in
Appendix B and Appendix C.

### 3.2 Classes

| Class | Meaning |
| --- | --- |
| **A** | Relocated Python-toolkit surface; maintained in Tools-Python; Tools copy is a gated cleanup candidate. |
| **B** | Python-language surface of the Rust engine binding (PyO3 crate): shim, installed-wheel acceptance tests, benchmark. |
| **C** | Rust development, CI, release or generator helper written in Python; must be replaced natively or moved to a Python-owning repository. |
| **D** | Galaxy integration (wrappers, CI, round-trip harness, metadata helper). |
| **E** | Historical evidence or benchmark artifact; not executable product. |
| **F** | Third-party or agent tooling, not project product code. |

Counts are accounting only. **A file count is not functional parity**: 158 paths do
not mean 158 independent behaviours, and one Rust module may replace several Python
modules or none.

### 3.3 Audit (both blocks; empty or unclassified fails)

Appendix A is the tracked-Python ledger (`GROUP<TAB>path`). Appendix B is the
embedded-Python ledger (`GROUP<TAB>file:line`, or `GROUP<TAB>file` for a whole
file). The audit below validates the group column **before** extracting values,
runs under `set -eu`, and terminates on every mismatch. It exits nonzero for a
missing, substituted, duplicated or unclassified entry, and for an empty
inventory.

```sh
#!/bin/sh
# Audit both inventory blocks of docs/PATH_HANDOFF_MATRIX.md.
# Run from the FAIR-bioHeaders-Tools worktree at the pinned revision.
# Usage: sh audit.sh /path/to/PATH_HANDOFF_MATRIX.md
set -eu
DOC=${1:?usage: audit.sh DOC}
TAB=$(printf '\t')
GROUP_IDS="A1 A2 A3 A4 A5 A6 B1 B2 B3 C1 C2 C3 C4 C5 C6 C7 D1 D2 D3 D4 E1 E2 F1 F2"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
block() { sed -n "/^\`\`\`$1\$/,/^\`\`\`\$/p" "$DOC" | grep -v '^```' || true; }
valid_rows() {
  awk -F"$TAB" -v groups="$GROUP_IDS" '
    NF != 2 { printf "row %d: expected GROUP<TAB>value\n", NR; bad = 1; next }
    $2 == "" { printf "row %d: empty value\n", NR; bad = 1 }
    index(" " groups " ", " " $1 " ") == 0 {
      printf "row %d: undefined group %s\n", NR, $1; bad = 1
    }
    END { exit bad }' "$1"
}

# ---- 1. Tracked Python paths (Appendix A)
block inventory-paths > "$tmp/rows"
[ -s "$tmp/rows" ] || fail "empty tracked-Python inventory"
valid_rows "$tmp/rows" || fail "invalid tracked-Python rows"
cut -f2 "$tmp/rows" | sort > "$tmp/inv"
git ls-tree -r --name-only HEAD | grep -E '\.(py|pyi|ipynb)$' | sort > "$tmp/act" || true
[ -s "$tmp/act" ] || fail "no tracked Python paths found"
diff -u "$tmp/act" "$tmp/inv" || fail "inventory does not match the tracked tree"
[ -z "$(uniq -d "$tmp/inv")" ] || fail "duplicate tracked-Python path"
[ "$(wc -l < "$tmp/inv")" -eq "$(wc -l < "$tmp/act")" ] || fail "tracked-Python count mismatch"
echo "PASS tracked-Python: $(wc -l < "$tmp/inv") paths"

# ---- 2. Embedded/inline Python sites (Appendix B)
scan() {
  FILES=$(git ls-tree -r --name-only HEAD | grep -E \
    '(^\.github/workflows/.*\.ya?ml$|^galaxy/.*\.(sh|xml)$|^release/.*\.sh$|^scripts/.*\.sh$|^crates/fair-bioheaders-tools-wasm/packaging/build\.sh$|^\.specify/scripts/bash/.*\.sh$)')
  for f in $FILES; do
    awk -v F="$f" '
      !/^[[:space:]]*#/ && !/^[[:space:]]*<!--/ &&
      !/(setup-python|python-version|python: [\x27$[]|matrix\.python|python -m pip|python3 -m pip|python -m venv|poetry |pip install|pip wheel|for candidate in \/opt\/python|vpy=)/ &&
      !/(working-directory|manifest=|--manifest-path|mv ")[^ ]*fair-bioheaders-tools-python/ &&
      !/(THIRD-PARTY-LICENSES-SUPPLEMENT|--supplement-root|cargo .*exclude .*fair-bioheaders-tools-python)/ &&
      (/(^|[^A-Za-z])python(3)?([^A-Za-z]|$)/ || /vpy.*<</) { print F ":" FNR }
    ' "$f"
  done
}
scan > "$tmp/actual_sites"
block python-sites > "$tmp/sites"
[ -s "$tmp/sites" ] || fail "empty embedded-Python inventory"
valid_rows "$tmp/sites" || fail "invalid embedded-Python rows"
[ -s "$tmp/actual_sites" ] || fail "embedded scan found no sites"
# Every explicit ledger entry must be a real scanned site; a whole-file entry
# must cover at least one scanned site.
awk -F"$TAB" 'NR==FNR { actual[$0] = 1; next }
  {
    if ($2 ~ /:[0-9]+$/) { if (!($2 in actual)) { printf "stale ledger entry: %s\n", $2; bad = 1 } }
    else {
      found = 0
      for (a in actual) if (substr(a, 1, length($2) + 1) == $2 ":") { found = 1; break }
      if (!found) { printf "stale whole-file entry: %s\n", $2; bad = 1 }
    }
  }
  END { exit bad }' "$tmp/actual_sites" "$tmp/sites" || fail "ledger has entries not present in the scan"
# Expand whole-file entries and require the scan to be a subset of the ledger.
awk -F"$TAB" 'NR==FNR { actual[++n] = $0; next }
  {
    if ($2 ~ /:[0-9]+$/) print $2
    else for (i = 1; i <= n; i++) if (substr(actual[i], 1, length($2) + 1) == $2 ":") print actual[i]
  }' "$tmp/actual_sites" "$tmp/sites" > "$tmp/ledger_expanded"
[ -z "$(sort "$tmp/ledger_expanded" | uniq -d)" ] || fail "duplicate embedded-Python entry"
sort -u "$tmp/ledger_expanded" > "$tmp/ledger_sorted"
sort "$tmp/actual_sites" > "$tmp/actual_sorted"
comm -23 "$tmp/actual_sorted" "$tmp/ledger_sorted" > "$tmp/unaccounted"
[ ! -s "$tmp/unaccounted" ] || { echo "unaccounted sites:" >&2; cat "$tmp/unaccounted" >&2; fail "embedded scan has unaccounted sites"; }
echo "PASS embedded-Python: $(wc -l < "$tmp/actual_sorted") sites, all accounted for"
```

Receipts at this revision (`af98c82`):

```
PASS tracked-Python:      158 paths
PASS embedded-Python:      117 sites, all accounted for
```

Negative controls were run against copies of this file; every one exits nonzero:

| Control | Result |
| --- | --- |
| One tracked path removed | `FAIL: inventory does not match the tracked tree` (exit 1) |
| One tracked path substituted | same failure (exit 1) |
| One tracked path duplicated | same failure (exit 1) |
| Group changed to `UNCLASSIFIED` | `undefined group UNCLASSIFIED` (exit 1) |
| Tracked-Python block emptied | `FAIL: empty tracked-Python inventory` (exit 1) |
| One embedded site removed | `unaccounted sites` (exit 1) |
| Embedded site changed to a stale line | `stale ledger entry` (exit 1) |
| Embedded entry duplicated | `FAIL: duplicate embedded-Python entry` (exit 1) |
| Embedded group changed to `UNCLASSIFIED` | `undefined group UNCLASSIFIED` (exit 1) |
| Embedded ledger emptied | `FAIL: empty embedded-Python inventory` (exit 1) |

An inventory that is empty, omits a path or site, substitutes a value or contains
an unclassified entry therefore fails rather than passing silently.

## 4. Responsibility records

Every record below carries the fields required by #266: path, function, consuming
repositories, intended owner, accepted replacement, immutable evidence, missing
tests, rollback mechanism, retirement prerequisite and owning issue. Exact path
membership is in Appendix A.

### A1 · `bioheaders/` core package

- **Class / paths:** A; 21 tracked Python files.
- **Function:** the supported Python API and CLI implementation: package front end, CLI, engine adapter, microdata, faidx, FHGM, FHP/FHT/FHGFF3 microdata, GFF3, JSON-LD, metadata, NPP JATS/report, pin audit/currency, schema validation and selection.
- **Consuming repositories:** Tools-Python (maintained copy); Galaxy wrappers; Nextflow runtime container; Janeway plugin through Tools-Python; NPP/microPublication.
- **Intended owner:** Tools-Python.
- **Accepted replacement:** The history-preserving handoff is accepted in design (Tools #206 D4, decisions 25/29). The maintained copy exists at `92eaa3bc9`. Final removal is **not** accepted; G1 accepted only the bounded engine pair using toolkit `c8b9ff1`.
- **Immutable evidence:** relocation record (`c7abb735` → `bfd73ddc`), `python-paths.txt`, commit map, Tools pin `af98c82`, 30 diverged files, ABI `0.1` vs `0.7`.
- **Missing tests:** the relocated suite covers the package; faidx comparison tests require samtools/pysam and skip without them. The Tools copy's own suite is not acceptance evidence.
- **Rollback mechanism:** keep the Tools copy until cleanup; Tools-Python `main`; published `fair-bioheaders` 0.14.1; `BIOHEADERS_ENGINE=python` remains the default in the toolkit.
- **Retirement prerequisite:** #206 D6 step 5 authorization; supported API/CLI parity; installed-artifact evidence outside the checkout; no hidden fallback to the Tools checkout.
- **Owning issue:** #206 (removal umbrella #266).

### A2 · `bioheaders/assess/`

- **Class / paths:** A; 15 tracked Python files.
- **Function:** the assessment subsystem (`sniff`, conventions, synonyms, rubric, suggestions, links, related, circumstantial, conformance, renderers, batch, opt-in online resolution).
- **Consuming repositories:** Tools-Python; Galaxy assessment paths; any NPP/Janeway assessment call through the toolkit.
- **Intended owner:** Tools-Python.
- **Accepted replacement:** none for assessment itself. The Rust engine does not implement the assessment pipeline; `specs/006-rust-core-read-verify/spec.md` records assessment as staying in Python (D7). Some data-path helpers have Rust analogues (microdata, vitalStats), but that is not assess parity.
- **Immutable evidence:** relocation record; frozen assessment data contracts; `docs/CAPABILITY-MATRIX.md` assess rows are CLI-level evidence.
- **Missing tests:** relocated assess tests exist; online tests are opt-in and local-server only.
- **Rollback mechanism:** as A1.
- **Retirement prerequisite:** as A1, plus an explicit statement that assessment remains a Tools-Python capability rather than a Rust gap to be closed by deletion.
- **Owning issue:** #206; #208 for conformance evidence.

### A3 · Python test suite (`tests/`)

- **Class / paths:** A; 66 tracked Python files.
- **Function:** the toolkit's unit/integration/conformance suite, plus `conftest.py` and helpers.
- **Consuming repositories:** Tools-Python (maintained suite); Tools CI `pytest.yaml` still runs it here as a transition.
- **Intended owner:** Tools-Python.
- **Accepted replacement:** the same suite in Tools-Python at the pin.
- **Immutable evidence:** path list; 66/66 present in Tools-Python; `pytest.yaml` is marked `transition` by the owned-path guard.
- **Missing tests:** this is the test surface, not a tested component. Conditional tests (faidx, container) skip without their dependencies.
- **Rollback mechanism:** keep the Tools copy and workflow until the cleanup.
- **Retirement prerequisite:** #206 D6 step 5; Tools `pytest.yaml` retired or retargeted; Rust CI must not depend on this suite.
- **Owning issue:** #206.

#### Historical JATS coverage for A3 and A6 (Tools #266)

[Tools-Python #54](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/pull/54)
restored manual pytest dispatch. The [manual run](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/actions/runs/51106077984)
at `74ec156b` covered the current toolkit. It did not replay the earlier profile.

[The offline regression](../tests/jats_draft2_test.py) preserves the
[Tools draft.2 runner's expectations](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/blob/7813b509f55d63b8cb183c7a3b3baf73bf620b4a/scripts/check_jats_1_4.py).
Its [test-only copy](../tests/data/jats14/historical-draft2.xml) is byte-identical
to the [Specification 0.1.0-draft.2 golden](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Specification/blob/efa67d71fecb90a7b47e47f6c036324d2f71d19b/mappings/proposals/fixtures/npp-fhr-publication/output-jats.xml).
Both profiles use the same [35-file JATS 1.4 Archiving closure](../tests/data/jats14/schema-manifest.json).

Run `poetry run pytest -q tests/jats_draft2_test.py tests/jats_xsd_test.py`.
The historical replay checks four valid placements, two misplaced elements
and two specific defects. Removing the forbidden keyword attribute and
reordering the date children in memory must each restore validity. The
current 0.1.1 validator must reject the original and pass its own fixture.
These checks cover wrapped fragments only.

Keep the transitional Tools job until the [D6 criteria](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/206#issuecomment-7172928109)
are met or a narrower handoff is approved. If the replay needs to be
reverted, the original Tools checks remain available.

### A4 · Root compatibility shims and entry points

- **Class / paths:** A; 11 tracked Python files (`__init__.py`, `fhr.py`, `fhr/cli.py`, `fhr_convert.py`, `fhr_validate.py`, `fasta/*` 3, `gfa/*` 3).
- **Function:** deprecated `fhr` import/CLI compatibility names and the top-level FASTA/GFA wrappers.
- **Consuming repositories:** Tools-Python (`fhr` compatibility distribution and console names); external users of the historical names; Galaxy CI installs `fhr.py` references.
- **Intended owner:** Tools-Python.
- **Accepted replacement:** Tools-Python compatibility distribution (`compat/fhr`) and the maintained shims.
- **Immutable evidence:** relocation record; `compat/` in the path list; guard marks these paths `owned`.
- **Missing tests:** covered by `tests/bioheaders_test.py` and `tests/fhr1_compat_test.py` in the relocated suite.
- **Rollback mechanism:** as A1; the compatibility distribution remains published from Tools-Python.
- **Retirement prerequisite:** as A1; confirm no Galaxy or downstream workflow executes `fhr.py` from this checkout.
- **Owning issue:** #206.

### A5 · Python packaging, container, plugin and examples

- **Class / paths:** A (non-`.py`); `pyproject.toml`, `poetry.lock`, `pytest.ini`, `.flake8`, `Dockerfile`, `.dockerignore`, `docker/`, `compat/`, `plugins/`, `examples/`, `references/`; the owned documentation/spec paths are in Appendix C. The Python toolkit container workflows `container.yml` and `dockerfile.yml` belong here too.
- **Function:** Python package metadata and lock, lint/test config, the Python toolkit container and its image workflows, compatibility distribution, Claude plugin, examples and reference data.
- **Consuming repositories:** Tools-Python (future Python/PyPI/container ownership per the December 1 registry routing); Galaxy and Nextflow consume published toolkit/container artifacts.
- **Intended owner:** Tools-Python (Python/PyPI/container). The Rust Alpine runtime container (`container-alpine.yml`) is separately Rust-owned in #210.
- **Accepted replacement:** Tools-Python packaging at the pin; published toolkit 0.14.1.
- **Immutable evidence:** relocation record; guard rules list every path; `Dockerfile` installs the `fair_bioheaders` wheel, not the Rust engine. `container.yml` downloads `fair_bioheaders-*-py3-none-any.whl` and pushes `ghcr.io/fair-bioheaders/fair-bioheaders`; `dockerfile.yml` downloads the same wheel, builds the image and smoke-tests `bioheaders`/`fhr-convert`. Neither workflow builds the Rust engine.
- **Missing tests:** `tests/container_test.py` exists in the relocated suite but container evidence is platform-dependent.
- **Rollback mechanism:** published 0.14.1 wheel and historical container tags.
- **Retirement prerequisite:** #206 D6 step 5 and #210 artifact handoff; retarget the two image workflows with the toolkit rather than deleting their behavior.
- **Owning issue:** #206; #210 for registry/artifact routing.

### A6 · Relocated helper scripts still invoked from Tools

- **Class / paths:** A; 7 tracked Python files: `scripts/audit_declared_references.py`, `scripts/bench_assess.py`, `scripts/check_jats_1_4.py`, `scripts/check_reference_controls.py`, `scripts/check_release_versions.py`, `scripts/gen_notice.py`, `scripts/render_capability_matrix.py`.
- **Function:** reference audit, SC-004 benchmark, JATS 1.4/XSD checks, reference-control prover, release-version preflight, notice generation, capability-matrix rendering.
- **Consuming repositories:** Tools CI (`declared-references.yml` uses the audit; `capability-matrix.yml` uses the renderer; `pytest.yaml` uses the release check); the relocated tests exercise `check_jats_1_4.py` and `gen_notice.py`; `references/README.md` documents the control prover; README/CHANGELOG document the benchmark.
- **Intended owner:** Tools-Python.
- **Accepted replacement:** the Tools-Python copies exist at the pin, but the Tools workflows still execute them here. No retarget is accepted yet.
- **Immutable evidence:** guard exemptions for the audit and control scripts; workflow path filters; test references.
- **Missing tests:** `check_reference_controls.py` has no automated test (manual prover). The rest are exercised by the relocated suite or CI.
- **Rollback mechanism:** keep the scripts in place; workflows are reversible in git.
- **Retirement prerequisite:** retarget each workflow to a Tools-Python checkout (or replace with Rust/native tooling) and record the installed artifact; then remove the Tools copy.
- **Owning issue:** #206; #210 where the workflow is release-related.

### B1 · PyO3 package shim

- **Class / paths:** B; `crates/fair-bioheaders-tools-python/python/fair_bioheaders_tools/__init__.py`, plus `crates/fair-bioheaders-tools-python/pyproject.toml` (maturin packaging).
- **Function:** the Python facade over the compiled `_native` extension: `Engine`, `Report`, error and result types, stream/container helpers, `OPERATIONS`, ABI/version constants.
- **Consuming repositories:** the `fair-bioheaders-tools` engine wheel (PyPI); Tools-Python's `bioheaders/_engine.py` adapter; Janeway/Galaxy/Nextflow only through those supported layers.
- **Intended owner:** Tools (Rust crate). The PyO3/C-ABI crate is Rust even though this facade is Python; #266 explicitly forbids deleting it merely because of its directory name.
- **Accepted replacement:** none. The shim *is* the engine's Python surface. Whether it can be folded into the native module is undecided; no binding exception is assumed.
- **Immutable evidence:** engine 0.9.0/ABI 0.7 release; `core-v0.9.0`; pyproject module name `fair_bioheaders_tools._native`.
- **Missing tests:** no Rust-side unit test of the facade; acceptance is the Python suite in B2. The module docstring still says microdata is outside the engine while `microdata_export`/`microdata_embed` are exported (`__init__.py:19`, `:1524`, `:1540`) and `tests/test_conformance.py` still lists microdata as `OUTSIDE`; that stale expectation is a documented gap, not a pass.
- **Rollback mechanism:** published engine 0.9.0 wheel; `core-v0.9.0` tag; ABI 0.7.
- **Retirement prerequisite:** an accepted decision on the facade's native form, plus the Python-native binding test handoff in B2. The Tools `cargo test` path must stay independent of any Python interpreter.
- **Owning issue:** #214 (shared Rust API/C ABI); #266 for the disposition.

### B2 · PyO3 Python acceptance tests

- **Class / paths:** B; 10 tracked Python files under `crates/fair-bioheaders-tools-python/tests/`.
- **Function:** installed-wheel acceptance of the binding: API values/errors/ownership, conformance corpora, corpus guards, header report, microdata export/embed, parent links, strip, W6 (SeqCol/genomeReference/FHGM), writers.
- **Consuming repositories:** the `fair-bioheaders-tools` engine wheel; Tools Rust CI runs them through `engine-python.yml`/`engine-wheels.yml` (`release/installed-suite.sh`).
- **Intended owner:** Tools-Python for the Python-native client acceptance. The Rust PyO3 adapter they exercise stays in Tools.
- **Accepted handoff:** none recorded yet. #266 requires the primary Python client tests to live in Tools-Python and the normal Tools test path to run without a Python interpreter. These tests exist only in Tools today, so that handoff is incomplete.
- **Immutable evidence:** manifests under `crates/fair-bioheaders-tools/tests/corpus/`; installed-wheel guards in `conftest.py`; engine-wheels matrix.
- **Missing tests:** cross-repository coverage of the installed engine wheel from Tools-Python is missing. The microdata conformance expectation noted in B1 is stale.
- **Rollback mechanism:** published engine wheel plus git revert.
- **Retirement prerequisite:** a Python-native installed-binding test handoff to Tools-Python with cross-repository coverage, while `cargo test` in Tools remains a complete Rust test path with no Python interpreter. An embedded-interpreter Rust test driver or a test-only exception is not an accepted substitute.
- **Owning issue:** #208; #214; #206 for the cross-repository handoff.

### B3 · PyO3 benchmark

- **Class / paths:** B; `crates/fair-bioheaders-tools-python/bench/verify_bench.py`.
- **Function:** throughput and peak-memory comparison of the pure-Python reader and the engine; explicitly not part of acceptance counts.
- **Consuming repositories:** none automatically; referenced by `specs/006` and `specs/018` evidence.
- **Intended owner:** Tools-Python (reference benchmark) or Tools Rust (`cargo bench`).
- **Accepted replacement:** none.
- **Immutable evidence:** performance evidence in `specs/018-sc006-engine-speed/`.
- **Missing tests:** not a test; it generates synthetic inputs and measures.
- **Rollback mechanism:** git history.
- **Retirement prerequisite:** a Rust benchmark harness, or an explicit move to Tools-Python, with the evidence retained.
- **Owning issue:** #208; #209 for cost/support ownership.

### C1 · Engine release tooling

- **Class / paths:** C; `release/engine_release.py`, `release/engine_release_test.py`.
- **Function:** `preflight`, `version`, `check-dist`, `check-wasm`, `notices` and `sums` for the Rust engine distribution, including ABI-transition refusal and licence checks.
- **Consuming repositories:** Tools `release.yml`, `engine-python.yml`, `engine-wheels.yml`, `wasm.yml`, `release/stage-release.sh`, `release/ENGINE-RELEASE.md`.
- **Intended owner:** Tools (Rust) as a native `xtask`/Rust release tool.
- **Accepted replacement:** none. This is a genuine Rust-side implementation gap.
- **Immutable evidence:** `core-v0.9.0` release `0775c139`; the seven wheels plus sdist layout; `engine_release_test.py`.
- **Missing tests:** the Python test exists; no Rust replacement or parity test exists.
- **Rollback mechanism:** the pinned script at `af98c82`; release artifacts are immutable, and `--recovery` exists for re-publication.
- **Retirement prerequisite:** Rust-native release checker passing the same tests against the real 0.9.0 artifact layout and refusal controls.
- **Owning issue:** #210.

### C2 · Bundle refresh generator

- **Class / paths:** C; `crates/fair-bioheaders-tools-bundles/tools/refresh_bundle.py`.
- **Function:** regenerate `data/bundle.json` and `data/schemas/` from the toolkit's pinned schema copies.
- **Consuming repositories:** the Rust bundles crate and its tests; bundled schema releases.
- **Intended owner:** Tools (Rust) as an `xtask`; possibly Tools-Python if the source of truth remains the toolkit's pinned copies.
- **Accepted replacement:** the committed bundle data, verified by Rust digest tests. The generator itself has no replacement.
- **Immutable evidence:** `data/bundle.json` digests; Rust tests.
- **Missing tests:** no test of the generator; only its outputs are checked.
- **Rollback mechanism:** committed bundle data.
- **Retirement prerequisite:** a Rust-native regeneration command with digest parity, or a documented Tools-Python ownership for the generator.
- **Owning issue:** #214; #210 for release artifacts.

### C3 · Entity and HTML-entity generators

- **Class / paths:** C; `crates/fair-bioheaders-tools/tools/gen_entity_corpus.py`, `crates/fair-bioheaders-tools/tools/gen_html_entities.py`.
- **Function:** generate the microdata entity-parity corpus using the reference interpreter's `html.unescape` as oracle; regenerate `src/html_entities.rs`.
- **Consuming repositories:** Rust microdata tests and the Rust source table.
- **Intended owner:** Tools-Python for the CPython-oracle corpus generator; Tools (Rust) for the source-table generator where a Rust data source can replace the oracle.
- **Accepted replacement:** committed `entity_parity.jsonl` and `html_entities.rs`, consumed by Rust tests.
- **Immutable evidence:** committed corpus and source table; Rust microdata lane tests.
- **Missing tests:** neither generator is tested; outputs are.
- **Rollback mechanism:** committed outputs.
- **Retirement prerequisite:** document who regenerates the oracle and where; move the oracle-dependent generator to a Python-owning repository.
- **Owning issue:** #214; #208.

### C4 · Rust parity-manifest generators

- **Class / paths:** C; 9 tracked Python files under `specs/009`, `specs/011`, `specs/012`, `specs/013`, `specs/014` parity directories.
- **Function:** regenerate committed parity manifests (combine, convert, printable table, serializer, vitalStats, GFF3 header report, SeqCol, genomeReference, FHGM) from the Python reference.
- **Consuming repositories:** Rust parity tests (`combine_parity.rs`, `convert_parity.rs`, `serializer_parity.rs`, `vitalstats_parity.rs`, `header_report_parity.rs`, `seqcol_parity.rs`, `genome_reference_parity.rs`, `fhgm_parity.rs`) and `pyrepr_table.rs`.
- **Intended owner:** Tools-Python (reference-dependent generation); the manifests stay pinned in Tools.
- **Accepted replacement:** the committed manifests are accepted downstream evidence; each generator's own docstring says it is not run in CI.
- **Immutable evidence:** manifests under `crates/fair-bioheaders-tools/tests/corpus/` and the Rust tests that consume them.
- **Missing tests:** explicit: generators are not run in CI and have no automated test.
- **Rollback mechanism:** committed manifests.
- **Retirement prerequisite:** a regeneration runbook naming the Tools-Python reference pin, plus an owner for future regeneration after the generator leaves Tools. `generate_printable_table.py` may be replaceable by a Rust implementation.
- **Owning issue:** #208.

### C5 · Python owned-path guard

- **Class / paths:** C; `.github/scripts/check_python_owned_paths.py`, with rules `.github/python-owned-paths.txt` and workflow `python-owned-paths.yml`.
- **Function:** fail a PR that adds or changes a path owned by Tools-Python; warn on transition workflows; allow deletions for the cleanup.
- **Consuming repositories:** Tools pull requests only.
- **Intended owner:** Tools as a temporary transition control.
- **Accepted replacement:** none needed; it is self-retiring.
- **Immutable evidence:** the 95-line rules file; workflow self-test.
- **Missing tests:** the workflow runs `--self-test`; no separate unit suite.
- **Rollback mechanism:** the guard itself; it must not be removed before the cleanup it protects.
- **Retirement prerequisite:** D6 step 5 completion. Its `transition` list includes `release.yml`, which is Rust engine release ownership and must be reconciled with #210 before retirement (G-10); `container.yml` and `dockerfile.yml` are correctly Python transitions (A5).
- **Owning issue:** #206; #266.

### C6 · Inline Python in Rust-owned workflows

- **Class / paths:** C; workflow snippets listed in Appendix B: `engine-python.yml:133,223,288,310`, `engine-wheels.yml:196,200`, `wasm.yml:352`, `declared-references.yml:36` (invokes A6), plus the Python-toolkit transition workflows (`capability-matrix.yml:32,79,83`, `pin-audit.yml:54`, `pytest.yaml:29,50,51,94,126`) and Galaxy workflows (D1/D2). `container.yml:95` and `dockerfile.yml:55` belong to A5, not here.
- **Function:** report generation, ABI/pin checks, no-Rust install diagnosis, bench fixture generation, `pyld` import probes.
- **Consuming repositories:** Tools CI/release workflows.
- **Intended owner:** Tools (Rust) for Rust-owned workflows; Tools-Python for the transition workflows.
- **Accepted replacement:** none; snippets are inline and untracked as files.
- **Immutable evidence:** workflow pins in git; CI run logs.
- **Missing tests:** inline snippets have no unit tests; only workflow execution.
- **Rollback mechanism:** workflow git history; rerun from the pinned commit.
- **Retirement prerequisite:** rewrite each snippet as Rust/native shell or move it with the workflow.
- **Owning issue:** #210 for release/engine workflows; #206 for transition workflows; #204 for Galaxy.

### C7 · Python embedded in Rust-owned shell scripts

- **Class / paths:** C; `release/installed-suite.sh:60,71` (installed receipt and Python-native test run), `scripts/smoke_container_image.sh:75,119,196` (OCI index parsing and `pyld` probe), `crates/fair-bioheaders-tools-wasm/packaging/build.sh:87` (pom edit). `release/build-wheel.sh` invokes Python only to run maturin. Exact lines are in Appendix B.
- **Function:** installed-artifact receipt, container smoke test, Wasm Maven pom version edit, wheel build toolchain.
- **Consuming repositories:** Tools engine wheels/release, container workflows, Wasm packaging.
- **Intended owner:** Tools (Rust) for release/container helpers; the Wasm packaging stays with the separate Wasm/JavaScript ownership.
- **Accepted replacement:** none.
- **Immutable evidence:** installed-suite receipts from engine-wheels; container digests; Wasm release checks.
- **Missing tests:** the snippets are exercised only by their workflows; the smoke script is manual.
- **Rollback mechanism:** script git history.
- **Retirement prerequisite:** native shell/Rust equivalents, or an explicitly approved exception where the script is a build toolchain rather than project code.
- **Owning issue:** #210; Wasm ownership for `build.sh`.

### D1 · Galaxy CI helpers

- **Class / paths:** D; `galaxy/ci/prepare_galaxy26_tests.py`, `galaxy/ci/prepare_galaxy26_tests_test.py`.
- **Function:** filter native Pearson tests from a temporary Galaxy 26.1 compatibility suite, with regression controls.
- **Consuming repositories:** `.github/workflows/galaxy-tools.yml`; Galaxy 26.1 test suite.
- **Intended owner:** the Galaxy support surface. `galaxy/` stayed in Tools at relocation (decision 29); final ownership is #204/#305.
- **Accepted replacement:** none; Galaxy wrappers and their helpers are inherently Python-executed.
- **Immutable evidence:** Galaxy upstream PR #24967 (datatype), open IUC PRs #8985/#9129; wrapper versions 0.14.0+galaxy0 on EU.
- **Missing tests:** `prepare_galaxy26_tests_test.py` exists and runs in the workflow.
- **Rollback mode / mechanism:** wrapper XML and `.shed.yml` remain; Galaxy upstream versions are pinned by the server, not by this repo.
- **Retirement prerequisite:** an explicit decision that Galaxy Python lives in a Galaxy-owned repository (or an explicitly approved non-product exception); keep wrapper commands, datatypes and actual job-input bytes intact.
- **Owning issue:** #204; #305 in Specification.

### D2 · Galaxy round-trip harness

- **Class / paths:** D; `galaxy/roundtrip/read_key.py`, `run_roundtrip.py`, `test_roundtrip.py`.
- **Function:** local author round trip on the native `pearson_fasta` datatype; admin key read; focused regressions without live Galaxy.
- **Consuming repositories:** `galaxy-roundtrip.yml`, `run_local.sh`, `author-roundtrip.gxwf.yml`.
- **Intended owner:** Galaxy support surface (#204/#305).
- **Accepted replacement:** none.
- **Immutable evidence:** Galaxy PR #24967; round-trip workflow; pinned planemo/bioblend/toolkit.
- **Missing tests:** `test_roundtrip.py` is the focused regression set; no live Galaxy is required for it.
- **Rollback mechanism:** pinned planemo and toolkit versions in the workflow.
- **Retirement prerequisite:** as D1.
- **Owning issue:** #204.

### D3 · Galaxy metadata wrapper helper

- **Class / paths:** D; `galaxy/tools/fair_bioheaders/fair_bioheaders_metadata.py`.
- **Function:** run `bioheaders metadata` from the Galaxy tool's parameter JSON and write the output.
- **Consuming repositories:** `fair_bioheaders_metadata.xml`; Galaxy Tool Shed distribution.
- **Intended owner:** Galaxy support surface (#204/#305).
- **Accepted replacement:** none; the Galaxy wrapper requires a Python helper.
- **Immutable evidence:** wrapper XML command/inputs; Tool Shed metadata; EU tool listing.
- **Missing tests:** `tests/galaxy_metadata_tool_test.py` covers shell-text safety.
- **Rollback mechanism:** wrapper XML and `.shed.yml`; historical Tool Shed revisions.
- **Retirement prerequisite:** as D1; do not silently delete working Galaxy support.
- **Owning issue:** #204.

### D4 · Galaxy wrapper test

- **Class / paths:** D; `tests/galaxy_metadata_tool_test.py`.
- **Function:** verify user text reaches the wrapper unchanged and is not interpolated by the shell.
- **Consuming repositories:** Tools CI only; explicitly exempt from the Python-owned guard because Galaxy stayed here.
- **Intended owner:** Galaxy support surface (#204/#305).
- **Accepted replacement:** none.
- **Immutable evidence:** guard exemption; wrapper XML.
- **Missing tests:** it is the test.
- **Rollback mechanism:** git history.
- **Retirement prerequisite:** moves with D3.
- **Owning issue:** #204.

### E1 · Historical audit runtime helper

- **Class / paths:** E (also under an owned `docs/` path); `docs/audit-2026-11-20/runtime_requirements.py`.
- **Function:** record runtime requirements for the November 20 audit; not product code.
- **Consuming repositories:** none at runtime; `docs/audit-2026-11-20/README.md` cites it.
- **Intended owner:** documentation/history (Tools-Python imported `docs/`).
- **Accepted replacement:** not needed; the record is the artifact.
- **Immutable evidence:** the audit README and dispositions.
- **Missing tests:** not applicable.
- **Rollback mechanism:** git history.
- **Retirement prerequisite:** archive or keep as documentation; do not treat as an executable component.
- **Owning issue:** none directly; recorded under #206 history.

### E2 · SHA-2 benchmark evidence script

- **Class / paths:** E; `specs/018-sc006-engine-speed/evidence/sha2-ab/openssl.py`.
- **Function:** historical benchmark helper for the SHA-2 performance comparison; `raw.txt` is the evidence.
- **Consuming repositories:** none; specs/006 onward are Rust-development records and stay in Tools.
- **Intended owner:** Tools Rust evidence archive.
- **Accepted replacement:** `raw.txt` and the Rust benchmark results are the retained evidence.
- **Immutable evidence:** `raw.txt`.
- **Missing tests:** not a test.
- **Rollback mechanism:** git history.
- **Retirement prerequisite:** none for correctness; optional archive when evidence is consolidated.
- **Owning issue:** #208 (performance evidence).

### F1 · Agent skill API helpers

- **Class / paths:** F; `.agent/.claude/skills/caltechdata/scripts/caltechdata_api.py`, `.agent/.claude/skills/zenodo/scripts/zenodo_api.py`.
- **Function:** authenticated API helpers for the CaltechDATA and Zenodo skills.
- **Consuming repositories:** agent skill configuration in both Tools and Tools-Python; not product code.
- **Intended owner:** shared agent tooling, not the Tools package.
- **Accepted replacement:** the copies in Tools-Python and the shared skill sources.
- **Immutable evidence:** `SKILL.md` references in each repository.
- **Missing tests:** skill-level, not project tests.
- **Rollback mechanism:** git history.
- **Retirement prerequisite:** distribute skills from a shared location; then remove from the Tools tree. Not a retirement gate for the product.
- **Owning issue:** none; record as agent tooling.

### F2 · Spec-kit scaffolding

- **Class / paths:** F; `.specify/scripts/bash/*.sh` (contains inline `python3` at `common.sh:115,276,417,420`).
- **Function:** third-party specification-workflow scaffolding, not FAIR-bioHeaders code.
- **Consuming repositories:** developer workflow only.
- **Intended owner:** upstream spec-kit tooling.
- **Accepted replacement:** upstream.
- **Immutable evidence:** upstream provenance in the files.
- **Missing tests:** upstream.
- **Rollback mechanism:** upstream reinstall.
- **Retirement prerequisite:** none; it is excluded from the product Python count as third-party tooling, and the literal "entirely Rust" claim must name this exclusion.
- **Owning issue:** none.

## 5. Ordered list of independently removable groups

"Independently removable" means the group can leave without the others **once
its own prerequisite is met**. It is not authorization. No group here is
removable today merely because its replacement file exists elsewhere.

| Order | Group | Ready when | Independence / coupling |
| --- | --- | --- | --- |
| 1 | E1, E2 | Documentation archive is consolidated | No runtime dependency; pure evidence. |
| 2 | F1 | Skills are distributed from a shared source | Not product code; both repos have copies. |
| 3 | B3 | A Rust benchmark or a Tools-Python home is accepted | Not acceptance; no wheel dependency. |
| 4 | C4 | Regeneration runbook and reference owner are recorded | Manifests stay pinned; generators are not in CI. |
| 5 | C3 | Oracle-dependent generator is moved to Tools-Python | Rust tests consume committed outputs. |
| 6 | C2 | Rust-native bundle regeneration exists | Digest tests already guard outputs. |
| 7 | A5, A4, A3, A2, A1 | #206 D6 step 5 is authorized and parity/installed evidence is accepted | Collectively the relocated toolkit; individually separable only with the same gate. `A6` stays until workflows retarget. |
| 8 | A6 | Each invoking workflow is retargeted or rewritten | Coupled to `pytest.yaml`, `capability-matrix.yml`, `declared-references.yml`. |
| 9 | C6, C7 | Native equivalents exist for Rust-owned workflows/scripts | Per-site replacement. |
| 10 | D1, D2, D3, D4 | Galaxy ownership is decided (#204/#305) | Must move together with wrapper behavior. |
| 11 | C1 | Rust-native release checker passes parity and refusal tests | Highest risk: every core release uses it. |
| 12 | B2, B1 | Python-native binding tests are handed off to Tools-Python with cross-repository coverage, and Tools `cargo test` needs no Python interpreter | The binding artifact must keep working. |
| 13 | C5 | Last, after the cleanup it guards | Self-retiring guard. |

## 6. Genuine implementation gaps

These are real missing implementations or decisions, not cleanup bookkeeping.

- **G-1 · No Rust release tooling.** `release/engine_release.py` (C1) performs every engine release check and has no Rust equivalent.
- **G-2 · Python-native binding tests are not handed off.** The installed-wheel acceptance of the PyO3 binding is Python-only and lives in Tools (B2), while #266 requires the primary Python client tests in Tools-Python with the normal Tools test path needing no Python interpreter. Cross-repository coverage is absent.
- **G-3 · Python facade remains.** The PyO3 binding exposes a hand-written Python facade (B1); folding it into the native module is undecided. No binding exception is assumed.
- **G-4 · Parity generation is Python-only and untested in CI.** The nine generators (C4) are documented as "not run in CI", with no owner after retirement.
- **G-5 · Bundle refresh is Python-only.** `refresh_bundle.py` (C2) has no Rust replacement.
- **G-6 · Entity generation depends on a CPython oracle.** `gen_entity_corpus.py` and `gen_html_entities.py` (C3).
- **G-7 · Galaxy Python has no agreed home outside Tools.** D1-D4 are working Galaxy support that cannot simply be deleted; #204/#305 must decide ownership.
- **G-8 · Inline workflow Python.** Several Rust-owned workflows contain Python heredocs (C6).
- **G-9 · Shell-embedded Python.** Release, container and Wasm scripts contain Python (C7).
- **G-10 · Guard transition list and Rust release ownership.** `.github/python-owned-paths.txt` marks `release.yml` as a Python-transition path although #210 now owns the Rust engine release (it publishes `fair-bioheaders-tools` and the Wasm artifacts on `core-v*` tags). `container.yml` and `dockerfile.yml` are correctly Python transitions: they build and smoke-test the Python toolkit image from the `fair_bioheaders` wheel (A5). Reconcile `release.yml` before the guard retires; do not reclassify the two image workflows as Rust.
- **G-11 · Stale duplicate engine adapter.** The Tools `bioheaders/_engine.py` at ABI 0.1 is not the maintained 0.7 adapter; it must not be cited as compatibility evidence.
- **G-12 · Stale microdata expectation in the binding.** The binding docstring says microdata is outside the engine and the conformance test lists it as `OUTSIDE` while microdata export/embed is exported and tested. Reconcile the expectation.
- **G-13 · faidx has no Rust implementation.** `bioheaders/faidx.py` remains a Python capability. `specs/006-rust-core-read-verify/spec.md:63` records builders, faidx and CLI orchestration as staying in Python (D7); this is an explicit deferral, not a removal candidate.
- **G-14 · Third-party scaffolding contains Python.** `.specify` scripts (F2) mean the literal claim "no Python in the tree" needs a named exclusion.
- **G-15 · Agent skill helpers are Python.** F1 exists in both repositories and needs a shared distribution decision.

## 7. Reconciliation with the current engine, consumers and frozen work

| Surface | Current pinned state | Effect on this inventory |
| --- | --- | --- |
| Rust engine | 0.9.0, ABI 0.7, `core-v0.9.0` at `0775c139`; Rust modules include read/validate/verify, writers, strip, parent links, selection, SeqCol, genomeReference, FHGM, microdata and JSON-LD internals. | Many Python semantics have a Rust implementation, but Python surface removal still needs Python-native parity and installed-consumer evidence. The newer engine pin does **not** authorize removal. |
| Python #49 | Merged source pin to `core-v0.9.0` in Tools-Python; toolkit 0.14.1 published. | The maintained adapter is Tools-Python's at ABI 0.7. Tools' duplicate is stale. |
| Native wrappers | R, Julia, Perl follow the Rust API/C ABI in their own repositories. JavaScript is an independent implementation that does not use the Rust backend. | Wrapper Python is not Tools Python; wrapper acceptance does not prove Tools is Rust-only or that a Python removal is safe. |
| Janeway | Python/Django plugin is supported architecture: plugin → Tools-Python API/worker → Rust shared semantics. | Do not rewrite Django hooks/jobs/permissions in Rust, and do not blanket-delete NPP modules. |
| Nextflow | Separate repository; consumes published toolkit/container artifacts and validates workflows. | Not a Tools Python removal gate; its runtime pins must stay working. |
| Galaxy | `galaxy/` stayed in Tools (decision 29); datatype merged upstream, IUC tool PRs open, EU server at 0.14.0+galaxy0. | D1-D4 must be preserved until ownership moves; a local pass is not server deployment. |
| NPP / microPublication | Janeway plugin path; NPP JATS/report Python; MP-4 kit frozen. | Preserve MP-4 behavior; no kit rebuild, deposit or outreach. |
| MP-4 | Frozen 2026-11-28 at the #293 acceptance. | Any removal must prove it does not alter frozen behavior; DRAFT is not consent. |
| faidx | Python implementation, explicit deferral (G-13). | Stays in Tools-Python; not a Rust removal candidate. |
| Wasm / JavaScript | Wasm crate is Rust-owned in Tools; JavaScript lives in its own repository with separate packaging. | Do not conflate Wasm packaging Python (`build.sh`) with the JavaScript implementation; JS support claims are verified independently. |

### 7.1 Review record and retained rollout authority

- **Reused review:** the completed [#304 post-merge delta review](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/215#issuecomment-7754409990) (Iceman, family undisclosed; no actionable findings; delta `c256e742..d90aac23`, reviewed head `d90aac23`). It covers the `verify_paths` fuzz/differential delta, **not** this inventory; it is reused as the current Rust-delta review record rather than re-run.
- **Pins stay distinct:** the accepted G1 pair uses toolkit `c8b9ff1`. That is not the current Tools-Python pin `92eaa3bc9`, not the toolkit CI pin `8d62a524`, and not engine `core-v0.9.0`/ABI 0.7. No later pin inherits G1's acceptance.
- **Retained by David and Adam:** comparison window and stop rule, wider engine activation, the toolkit default switch, external deployment, Galaxy/VGP placement (Adam), Janeway production access, and publication/deposit/outreach. This inventory records them as decisions, not as completed work.

## 8. Non-Python-owned surfaces accounted for (not executable Python)

| Surface | Disposition |
| --- | --- |
| `docs/`, `specs/001-005`, `examples/`, `references/`, `plugins/`, `.flake8`, `.dockerignore`, `Dockerfile`, `docker/`, `compat/` | Relocated-owned (A5); see the guard rules. Documentation examples are examples, not executable components. |
| `tests/fixtures/`, `tests/data/`, schemas, JSON manifests and binary test data | Fixtures/data, not first-party executable Python. They move with the suite. |
| `docker/requirements.txt`, `docs/audit-2026-11-20/runtime-requirements.txt` | Hash-locked third-party dependency lists, not project Python. |
| Markdown code fences in docs/specs | Documentation examples; not executed by the project. |
| `target/`, virtualenvs, caches | Untracked build output; excluded by the git-based enumeration. |
| Rust sources containing the string "python" (profile names, comments) | Rust code; not Python. |

## Appendix A · Complete path accounting (`GROUP<TAB>path`)

Every tracked `.py`/`.pyi`/`.ipynb` path at Tools `af98c82` appears exactly once.
The audit in section 3.3 parses this block.

```inventory-paths
A1	bioheaders/__init__.py
A1	bioheaders/__main__.py
A1	bioheaders/_engine.py
A1	bioheaders/_microdata.py
A1	bioheaders/cli.py
A1	bioheaders/dcmi.py
A1	bioheaders/extensions.py
A1	bioheaders/faidx.py
A1	bioheaders/fhgff3_microdata.py
A1	bioheaders/fhgm.py
A1	bioheaders/fhp_microdata.py
A1	bioheaders/fht_microdata.py
A1	bioheaders/gff3.py
A1	bioheaders/jsonld.py
A1	bioheaders/metadata.py
A1	bioheaders/npp_jats.py
A1	bioheaders/npp_report.py
A1	bioheaders/pin_audit.py
A1	bioheaders/pin_currency.py
A1	bioheaders/schema_validator.py
A1	bioheaders/selection.py
A2	bioheaders/assess/__init__.py
A2	bioheaders/assess/batch.py
A2	bioheaders/assess/circumstantial.py
A2	bioheaders/assess/conformance.py
A2	bioheaders/assess/conventions.py
A2	bioheaders/assess/data.py
A2	bioheaders/assess/links.py
A2	bioheaders/assess/model.py
A2	bioheaders/assess/online.py
A2	bioheaders/assess/related.py
A2	bioheaders/assess/render.py
A2	bioheaders/assess/rubric.py
A2	bioheaders/assess/sniff.py
A2	bioheaders/assess/suggestions.py
A2	bioheaders/assess/synonyms.py
A3	tests/assess_batch_test.py
A3	tests/assess_cli_test.py
A3	tests/assess_conformance_test.py
A3	tests/assess_conventions_test.py
A3	tests/assess_data_test.py
A3	tests/assess_helpers.py
A3	tests/assess_links_test.py
A3	tests/assess_online_test.py
A3	tests/assess_report_test.py
A3	tests/assess_rubric_test.py
A3	tests/assess_sniff_test.py
A3	tests/assess_suggestions_test.py
A3	tests/audit_boundaries_test.py
A3	tests/bioheaders_test.py
A3	tests/busco_lineage_12_test.py
A3	tests/capability_matrix_test.py
A3	tests/checksum_line_test.py
A3	tests/claude_plugin_test.py
A3	tests/cli_warnings_test.py
A3	tests/compression_test.py
A3	tests/conftest.py
A3	tests/container_test.py
A3	tests/context_link_html_test.py
A3	tests/dcmi_test.py
A3	tests/engine_backend_test.py
A3	tests/extension_fields_test.py
A3	tests/faidx_test.py
A3	tests/fhgff3_microdata_test.py
A3	tests/fhgff3_test.py
A3	tests/fhgm_conformance_test.py
A3	tests/fhgm_native_conformance_test.py
A3	tests/fhgm_native_selection_test.py
A3	tests/fhgm_test.py
A3	tests/fhp_formats_test.py
A3	tests/fhp_test.py
A3	tests/fhr_test.py
A3	tests/fhr1_compat_test.py
A3	tests/fht_conformance_test.py
A3	tests/fht_microdata_test.py
A3	tests/fht_publication_test.py
A3	tests/fht_test.py
A3	tests/hardening_test.py
A3	tests/header_family_test.py
A3	tests/jats_xsd_test.py
A3	tests/jsonld_export_test.py
A3	tests/jsonld_test.py
A3	tests/metadata_json_test.py
A3	tests/metadata_test.py
A3	tests/microdata_html_parsing_test.py
A3	tests/microdata_itemref_test.py
A3	tests/microdata_shared_test.py
A3	tests/near_miss_test.py
A3	tests/npp_html_test.py
A3	tests/npp_jats_test.py
A3	tests/npp_report_test.py
A3	tests/pin_audit_test.py
A3	tests/pin_currency_test.py
A3	tests/record_markers_test.py
A3	tests/release_versions_test.py
A3	tests/runtime_policy_test.py
A3	tests/schema_validator_routing_test.py
A3	tests/schema_validator_test.py
A3	tests/selection_test.py
A3	tests/streaming_test.py
A3	tests/terminal_escape_test.py
A3	tests/validation_rules_test.py
A4	__init__.py
A4	fasta/fhr_fasta_combine.py
A4	fasta/fhr_fasta_strip.py
A4	fasta/fhr_fasta_validate.py
A4	fhr_convert.py
A4	fhr_validate.py
A4	fhr.py
A4	fhr/cli.py
A4	gfa/fhr_gfa_combine.py
A4	gfa/fhr_gfa_strip.py
A4	gfa/fhr_gfa_validate.py
A6	scripts/audit_declared_references.py
A6	scripts/bench_assess.py
A6	scripts/check_jats_1_4.py
A6	scripts/check_reference_controls.py
A6	scripts/check_release_versions.py
A6	scripts/gen_notice.py
A6	scripts/render_capability_matrix.py
B1	crates/fair-bioheaders-tools-python/python/fair_bioheaders_tools/__init__.py
B2	crates/fair-bioheaders-tools-python/tests/conftest.py
B2	crates/fair-bioheaders-tools-python/tests/test_api.py
B2	crates/fair-bioheaders-tools-python/tests/test_conformance.py
B2	crates/fair-bioheaders-tools-python/tests/test_corpus_guards.py
B2	crates/fair-bioheaders-tools-python/tests/test_header_report.py
B2	crates/fair-bioheaders-tools-python/tests/test_microdata_export.py
B2	crates/fair-bioheaders-tools-python/tests/test_parentlinks.py
B2	crates/fair-bioheaders-tools-python/tests/test_strip.py
B2	crates/fair-bioheaders-tools-python/tests/test_w6.py
B2	crates/fair-bioheaders-tools-python/tests/test_writers.py
B3	crates/fair-bioheaders-tools-python/bench/verify_bench.py
C1	release/engine_release_test.py
C1	release/engine_release.py
C2	crates/fair-bioheaders-tools-bundles/tools/refresh_bundle.py
C3	crates/fair-bioheaders-tools/tools/gen_entity_corpus.py
C3	crates/fair-bioheaders-tools/tools/gen_html_entities.py
C4	specs/009-w2-writers/parity/generate_combine_parity.py
C4	specs/009-w2-writers/parity/generate_convert_parity.py
C4	specs/009-w2-writers/parity/generate_printable_table.py
C4	specs/009-w2-writers/parity/generate_serializer_parity.py
C4	specs/009-w2-writers/parity/generate_vitalstats_parity.py
C4	specs/011-w3-gff3-header-report/parity/generate_header_report_parity.py
C4	specs/012-w6-seqcol-digest/parity/generate_seqcol_parity.py
C4	specs/013-w6-genome-reference/parity/generate_genome_reference_parity.py
C4	specs/014-w6-fhgm-k-rules/parity/generate_fhgm_parity.py
C5	.github/scripts/check_python_owned_paths.py
D1	galaxy/ci/prepare_galaxy26_tests_test.py
D1	galaxy/ci/prepare_galaxy26_tests.py
D2	galaxy/roundtrip/read_key.py
D2	galaxy/roundtrip/run_roundtrip.py
D2	galaxy/roundtrip/test_roundtrip.py
D3	galaxy/tools/fair_bioheaders/fair_bioheaders_metadata.py
D4	tests/galaxy_metadata_tool_test.py
E1	docs/audit-2026-11-20/runtime_requirements.py
E2	specs/018-sc006-engine-speed/evidence/sha2-ab/openssl.py
F1	.agent/.claude/skills/caltechdata/scripts/caltechdata_api.py
F1	.agent/.claude/skills/zenodo/scripts/zenodo_api.py
```

## Appendix B · Embedded and inline Python sites

These are separate from the 158 tracked `.py` paths in Appendix A. The ledger is
machine-readable (`GROUP<TAB>file:line`, or `GROUP<TAB>file` for every scanned
line in that file) and is audited by section 3.3 against the scan embedded in the
audit. Over-inclusion of a line that merely mentions an interpreter is deliberate
and visible; omission is not.

Galaxy shell and XML sites are kept separate from the tracked Galaxy `.py`
helpers (D1-D3): `galaxy/roundtrip/run_local.sh:40,66,75` (D2) and
`galaxy/tools/fair_bioheaders/fair_bioheaders_metadata.xml:62` (D3). The Cheetah
template token `@BASE_TYPE@` in `galaxy/tools/fair_bioheaders/macros.xml:58-65`
(`#set`, `#if`, `#return`) is executable Galaxy template code, not a Python
interpreter invocation; it is recorded here in prose under D3 and is not part of
the machine scan.

`container.yml:95` and `dockerfile.yml:55` are probes inside the Python toolkit
image (A5), not Rust workflow code. `engine-python.yml:288` is an inline
`python -c` that reads the bundled schema release.

```python-sites
A5	.github/workflows/container.yml:95
A5	.github/workflows/dockerfile.yml:55
A5	.github/workflows/pytest.yaml:72
A6	.github/workflows/capability-matrix.yml:32
A6	.github/workflows/capability-matrix.yml:79
A6	.github/workflows/capability-matrix.yml:83
A6	.github/workflows/declared-references.yml:36
A6	.github/workflows/pin-audit.yml:54
A6	.github/workflows/pytest.yaml:126
A6	.github/workflows/pytest.yaml:29
A6	.github/workflows/pytest.yaml:50
A6	.github/workflows/pytest.yaml:51
A6	.github/workflows/pytest.yaml:94
C1	.github/workflows/engine-python.yml:109
C1	.github/workflows/engine-python.yml:40
C1	.github/workflows/engine-python.yml:56
C1	.github/workflows/engine-python.yml:70
C1	.github/workflows/engine-python.yml:78
C1	.github/workflows/engine-wheels.yml:40
C1	.github/workflows/release.yml:191
C1	.github/workflows/release.yml:195
C1	.github/workflows/release.yml:222
C1	.github/workflows/release.yml:225
C1	.github/workflows/release.yml:64
C1	.github/workflows/wasm.yml:186
C1	.github/workflows/wasm.yml:233
C1	.github/workflows/wasm.yml:236
C1	release/stage-release.sh:29
C1	release/stage-release.sh:34
C1	release/stage-release.sh:48
C1	release/stage-release.sh:49
C5	.github/workflows/python-owned-paths.yml:21
C5	.github/workflows/python-owned-paths.yml:37
C5	.github/workflows/python-owned-paths.yml:44
C5	.github/workflows/python-owned-paths.yml:51
C5	.github/workflows/python-owned-paths.yml:54
C6	.github/workflows/engine-python.yml:106
C6	.github/workflows/engine-python.yml:133
C6	.github/workflows/engine-python.yml:173
C6	.github/workflows/engine-python.yml:193
C6	.github/workflows/engine-python.yml:197
C6	.github/workflows/engine-python.yml:223
C6	.github/workflows/engine-python.yml:255
C6	.github/workflows/engine-python.yml:270
C6	.github/workflows/engine-python.yml:286
C6	.github/workflows/engine-python.yml:288
C6	.github/workflows/engine-python.yml:298
C6	.github/workflows/engine-python.yml:310
C6	.github/workflows/engine-python.yml:96
C6	.github/workflows/engine-wheels.yml:196
C6	.github/workflows/engine-wheels.yml:200
C6	.github/workflows/wasm.yml:352
C7	.github/workflows/engine-wheels.yml:143
C7	.github/workflows/engine-wheels.yml:148
C7	.github/workflows/engine-wheels.yml:149
C7	.github/workflows/engine-wheels.yml:188
C7	crates/fair-bioheaders-tools-wasm/packaging/build.sh:87
C7	release/installed-suite.sh:18
C7	release/installed-suite.sh:52
C7	release/installed-suite.sh:60
C7	release/installed-suite.sh:65
C7	release/installed-suite.sh:71
C7	scripts/smoke_container_image.sh:119
C7	scripts/smoke_container_image.sh:196
C7	scripts/smoke_container_image.sh:75
D1	.github/workflows/galaxy-tools.yml:56
D1	.github/workflows/galaxy-tools.yml:58
D1	.github/workflows/galaxy-tools.yml:90
D1	.github/workflows/galaxy-tools.yml:92
D2	.github/workflows/galaxy-roundtrip.yml:59
D2	.github/workflows/galaxy-roundtrip.yml:67
D2	galaxy/roundtrip/run_local.sh:40
D2	galaxy/roundtrip/run_local.sh:66
D2	galaxy/roundtrip/run_local.sh:75
D3	galaxy/tools/fair_bioheaders/fair_bioheaders_metadata.xml:62
F2	.specify/scripts/bash/common.sh
F2	.specify/scripts/bash/create-new-feature.sh
```

## Appendix C · Python-owned non-`.py` surfaces

These are owned by Tools-Python through the guard even though they are not Python
files: `pyproject.toml`, `poetry.lock`, `pytest.ini`, `.flake8`, `Dockerfile`,
`.dockerignore`, `docker/`, `compat/`, `plugins/`, `examples/`, `references/`,
`docs/`, and `specs/001-streaming-large-files/` through
`specs/005-metadata-json-options/`. `specs/006-*` onward stay in Tools.

The guard's `transition` workflows are `pytest.yaml`, `release.yml`,
`container.yml`, `dockerfile.yml`, `capability-matrix.yml` and `pin-audit.yml`.
`container.yml` and `dockerfile.yml` are correctly Python transitions: both build
and smoke-test the Python toolkit image (A5). `release.yml` is the ownership
conflict: it is the Rust engine/Wasm release (G-10). Exemptions are the assessment
data schemas, `tests/galaxy_metadata_tool_test.py`,
`scripts/audit_declared_references.py`, `scripts/check_reference_controls.py` and
`docs/TERMS.md`.

## Appendix D · Update procedure

When the Tools tree changes:

1. Re-run the enumeration at the new Tools pin.
2. Regenerate Appendix A and diff against the previous block; every added/removed path must be classified.
3. Re-run the section 3.3 audit. An empty or unclassified inventory fails.
4. Update the affected record's evidence, prerequisite and owning issue; do not silently change a group's owner.
5. Post the new pin and material changes to #266, #206 and #215. Do not close #266 on an inventory update.
