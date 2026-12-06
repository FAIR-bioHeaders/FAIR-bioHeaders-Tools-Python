# Path-Level Handoff Matrix for Tools #266: Retire Final Python Components

This **partial inventory** tracks the disposition of Python components in `FAIR-bioHeaders-Tools` and their migration to `FAIR-bioHeaders-Tools-Python` or Rust replacements.

## Python Shims and Tests

| Path | Type | Owner | Disposition | Blocker |
|------|------|-------|-------------|---------|
| `bioheaders/` | Python package | Tools-Python | Migrate supported API/CLI | Tools #206, #208 |
| `fhr.py` | Deprecated alias | Tools-Python | Migrate or retire | Tools #206 |
| `fhr/` | Checkout-only files | Tools-Python | Migrate or retire | Tools #206 |
| `compat/fhr/` | Compatibility distribution | Tools-Python | Migrate or retire | Tools #206 |
| `tests/` | Python test suite | Tools-Python | Migrate to Tools-Python | Tools #206 |
| `bioheaders/cli.py` | CLI entry point | Tools-Python | Migrate | Tools #206 |
| `bioheaders/metadata.py` | Metadata writer | Tools-Python | Migrate or replace with Rust | Tools #214 |
| `bioheaders/faidx.py` | FAI/GZI indexing | Tools-Python | Migrate or replace with Rust | Tools #108 |
| `bioheaders/jsonld.py` | JSON-LD serializer | Tools-Python | Migrate or replace with Rust | Tools #214 |
| `bioheaders/assess/` | Assessment tool | Tools-Python | Migrate or replace with Rust | Tools #208 |
| `bioheaders/selection.py` | Schema selection | Rust core | Replace with Rust | Tools #213 |

## Application Modules

| Path | Type | Owner | Disposition | Blocker |
|------|------|-------|-------------|---------|
| `fasta/` | FASTA utilities | Tools-Python | Migrate or replace | Tools #206 |
| `gfa/` | GFA utilities | Tools-Python | Migrate or replace | Tools #206 |
| `gff3/` | GFF3 utilities | Tools-Python | Migrate or replace | Tools #206 |
| `examples/` | Example files | Tools-Python | Migrate | Tools #206 |
| `references/` | Reference data | Tools-Python | Migrate | Tools #206 |

## Package/Release Ownership

| Path | Type | Owner | Disposition | Blocker |
|------|------|-------|-------------|---------|
| `pyproject.toml` | Package metadata | Tools-Python | Retire from Tools | Tools #210 |
| `poetry.lock` | Dependency lock | Tools-Python | Retire from Tools | Tools #210 |
| `Dockerfile` | Container build | Tools-Python | Retire from Tools | Tools #210 |
| `docker/` | Container config | Tools-Python | Retire from Tools | Tools #210 |
| `compat/fhr/` | Compat distribution | Tools-Python | Retire from Tools | Tools #210 |

## Cross-Repository References

| Path | Type | Owner | Disposition | Blocker |
|------|------|-------|-------------|---------|
| `galaxy/tools/fair_bioheaders/` | Galaxy wrappers | Tools (Galaxy) | Coordinate with #204/#305 | Tools #204 |
| `scripts/` | Build/release helpers | Tools-Python/Rust | Migrate or replace | Tools #206 |
| `.github/workflows/` | CI workflows | Tools-Python | Retire Python-specific | Tools #206 |
| `plugins/` | Claude plugin | Tools-Python | Migrate or replace | Tools #206 |

## Rust-Written Adapters (Rust core, not Python)

| Path | Type | Owner | Disposition |
|------|------|-------|-------------|
| `crates/fair-bioheaders-tools/` | Rust core engine | Rust (Tools) | Keep as Rust code |
| `crates/fair-bioheaders-tools-capi/` | C ABI adapter | Rust (Tools) | Keep as Rust code |
| `crates/fair-bioheaders-tools-bundles/` | Schema bundles | Rust (Tools) | Keep as Rust code |

## PyO3 Crate (mixed-language: Rust adapter + Python shim)

| Path | Type | Owner | Disposition | Blocker |
|------|------|-------|-------------|---------|
| `crates/fair-bioheaders-tools-python/src/` | Rust PyO3 bindings | Rust (Tools) | Keep as Rust code | — |
| `crates/fair-bioheaders-tools-python/python/fair_bioheaders_tools/__init__.py` | Python shim/wrapper | Tools-Python | Migrate to Tools-Python or replace | Tools #266, #206, #210 |
| `crates/fair-bioheaders-tools-python/tests/*.py` | Python tests | Tools-Python | Migrate to Tools-Python | Tools #266, #206, #208 |
| `crates/fair-bioheaders-tools-python/bench/verify_bench.py` | Python benchmark | Tools-Python | Migrate or replace | Tools #266, #206 |
| `crates/fair-bioheaders-tools-python/Cargo.toml` | Rust manifest | Rust (Tools) | Keep as Rust code | — |
| `crates/fair-bioheaders-tools-python/pyproject.toml` | Python packaging | Tools-Python | Migrate to Tools-Python | Tools #210 |

### PyO3 Crate Inventory Status
This is a **partial map**. The PyO3 crate contains both Rust-written adapter code (which stays in Tools) and Python shim/tests/benchmarks (which are in scope for Tools #266 final retirement). The Python components must receive explicit move/replacement dispositions before the Tools repository can be declared entirely Rust. The Rust adapter source remains in Tools regardless of the Python shim's disposition.

## Movable Python Integration vs. Shared Semantics

### Movable (Python integration glue)
- Django/Janeway plugin integration code
- Galaxy wrapper Python helpers
- CI/build helper scripts
- CLI command wrappers

### Shared semantics awaiting Rust parity
- Schema selection (`bioheaders/selection.py`)
- Checksum computation (partially Rust)
- Metadata parsing (partially Rust)
- Assessment logic (`bioheaders/assess/`)
- Exporters and serializers

## Release and development identities

The versions below describe different artifacts. An installed Toolkit wheel
test does not establish that Janeway, Galaxy, or another consumer has migrated.

| Artifact | Identity |
|-----------|----------|
| Published Toolkit | `fair-bioheaders` 0.14.0; consult its [PyPI metadata](https://pypi.org/project/fair-bioheaders/0.14.0/) for the published Python floor |
| Published engine | `fair-bioheaders-tools` 0.5.0, ABI 0.5, Tools tag `core-v0.5.0` at `de083f1eb9339c7ead068913a10217dffd06e9d1` |
| Toolkit development pin (ABI 0.6) | Tools commit `3e15f256a8d7656446d19b2971ada95677e94b74` (the merge of #293, which adds the `validate-whole` operation), package version 0.5.0 and ABI 0.6 (see [engine-pin.json](../.github/engine-pin.json)). It is not the PyPI 0.5.0 wheel, which has ABI 0.5; until an ABI 0.6 release, build the engine from this commit |
| Bundled schema release | `v0.8.0` in [bundled.json](../bioheaders/schemas/bundled.json); check the corresponding release and file map |

## Current Support Boundaries

- **Toolkit source**: Python 3.10+ on current main; the installed wheel tests
  cover Python 3.10 and 3.13. The engine's separately built cp39-abi3 wheels
  do not lower the Toolkit source floor.
- **Commands**: `bioheaders`, eleven compatibility `fhr-*` commands and
  `bioheaders-pin-audit` as listed in [pyproject.toml](../pyproject.toml).
- **Engine mode**: opt-in via `BIOHEADERS_ENGINE=rust`; default remains Python.
  Exact engine commit and ABI must accompany any installed evidence.
- **Platform scope**: this Toolkit wheel check runs on Linux CI. It neither
  qualifies every engine wheel nor proves downstream installed compatibility.

## Rollback Dependencies

- Tools-Python #1: Python toolkit migration
- Tools-Python #2: Python wheel delivery
- Tools #206: Rust workspace and Python transition plan
- Tools #208: Shared conformance and compatibility gates
- Tools #210: Rust artifact builds and release handoffs
- Tools #214: Shared Rust API and C ABI
- Tools #215: Parent cutover controls
- Tools #260: Toolkit-pin movement (landed)
- Tools-Python #26: Published ABI 0.3 pin (merged)
- Tools-Python #28: Development ABI 0.4 pin (merged); Tools #272 tracks the corresponding repin
- Tools-Python #30: Development ABI 0.5 pin (W6 routing); the Tools follow-up moves `TOOLKIT_COMMIT` and clears `TOOLKIT_ABI_TRANSITION`

## Negative Control Verification

The positive guard discovers distribution metadata only in this interpreter's
`purelib`/`platlib` directories. Package and CLI module origins and every named
resource must match files in that installed wheel's manifest. Being outside a
known checkout is insufficient; the guard uses no source-root blacklist.

Required isolated-wheel CI runs three poisoning controls: the actual
Tools-Python source, the retained Tools `bioheaders/__init__.py` at the immutable
engine pin, and an unrelated temporary worktree without a location hint. The
Tools source file is a negative-test fixture only and is refused before its code
executes; positive API/resource checks use the installed wheel exclusively.
`FHR_RETAINED_TOOLS_ROOT` selects that negative fixture, never trusted origins.
The child probes remove both Tools-location hints before invoking the guard.

The test file: `tests/installed_acceptance_test.py`
- `test_installed_package_location`: Requires the installed wheel's package file
- `test_negative_control_editable_install_detection`: Three source-origin controls
- `test_installed_cli_version`: Real CLI operation
- `test_installed_cli_validate_real_operation`: Real validation
- `test_installed_cli_convert_roundtrip`: Real conversion
- `test_installed_api_real_operation`: API module origin and real API usage
- `test_installed_bundled_resources`: Manifest-bound schemas, contexts and pins
