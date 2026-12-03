# Path-Level Handoff Matrix for Tools #266: Retire Final Python Components

This matrix tracks the disposition of Python components in `FAIR-bioHeaders-Tools` and their migration to `FAIR-bioHeaders-Tools-Python` or Rust replacements.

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

## Rust-Written Adapters (Rust, not Python)

| Path | Type | Owner | Disposition |
|------|------|-------|-------------|
| `crates/fair-bioheaders-tools-python/` | PyO3 bindings | Rust (Tools) | Keep as Rust code; directory name is historical |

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

## Exact Package/Core/ABI Identities

| Component | Version | Identity |
|-----------|---------|----------|
| fair-bioheaders (PyPI) | 0.14.0 | `fair_bioheaders-0.14.0-py3-none-any.whl` |
| fair-bioheaders-tools (PyPI) | 0.3.0 | `fair_bioheaders_tools-0.3.0-cp39-abi3-macosx_11_0_arm64.whl` |
| Rust core ABI | 0.3 | `fhcore.h` ABI 0.3 |
| Rust core version | 0.2.0 | `Cargo.toml` workspace version |
| Bundled schemas | v0.6.0 | FHR 2.1, FHP 1.2, FHGFF3 1.2 |

## Current Support Boundaries

- **Python**: $\ge 3.9$
- **CPython**: 3.9+ (abi3)
- **Platforms**: Linux (glibc/musl), macOS (arm64/x86_64), Windows (x86_64)
- **Engine mode**: Opt-in via `BIOHEADERS_ENGINE=rust`
- **Default mode**: Python (not yet Rust)
- **Supported CLI**: 13 commands (bioheaders + 12 fhr-*)

## Rollback Dependencies

- Tools-Python #1: Python toolkit migration
- Tools-Python #2: Python wheel delivery
- Tools #206: Rust workspace and Python transition plan
- Tools #208: Shared conformance and compatibility gates
- Tools #210: Rust artifact builds and release handoffs
- Tools #214: Shared Rust API and C ABI
- Tools #215: Parent cutover controls
- Tools #260: Toolkit-pin movement (landed)
- Tools-Python #26: Engine pin to released core-v0.3.0 (pending)

## Negative Control Verification

The installed acceptance test includes a guard that verifies the imported package
location is outside the source checkout. An editable install or manipulated
PYTHONPATH that points to the checkout will be detected and the test will fail.

The test file: `tests/installed_acceptance_test.py`
- `test_installed_package_location`: Verifies package is outside checkout
- `test_negative_control_editable_install_detection`: Verifies the guard logic
- `test_installed_cli_version`: Real CLI operation
- `test_installed_cli_validate_real_operation`: Real validation
- `test_installed_cli_convert_roundtrip`: Real conversion
- `test_installed_api_real_operation`: Real API usage
- `test_installed_bundled_resources`: Resource loading from installed package
