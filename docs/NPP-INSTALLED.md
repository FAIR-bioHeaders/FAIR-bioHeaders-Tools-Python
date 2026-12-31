# Installed NPP CLI/API reproduction

This guide is the maintained reproduction source for the NPP prototype tracked by
[FAIR-bioHeaders-Tools#169](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools/issues/169)
and the Python documentation/package work in
[Tools-Python#2](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/2) and
[Tools-Python#3](https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools-Python/issues/3).
It describes **locally source-built wheels**, not registry releases.

The mapping profile is `0.1.1` at specification commit
`f958516ab1d41f74f1976e6e599cccdd84707cc8`. Its status remains
`adoption-pending`, `official: false`, `adoption_decision: null`. Nothing here is
artifact-specific adoption, publication, registration, deployment or production
Janeway/Q3b acceptance.

## Verified local artifact set

The 2026-11-30 receipt used macOS arm64, Python 3.15.2, toolkit source
`4b877f29222881862e7c653d8c80cb24c430cf3a`, and the engine pin at that time,
`4c38a0d6d91e83e243c297988c56b0a63287cd76` (engine `0.1.0.dev0`). The toolkit's
engine pin has since moved (Tools-Python #16) to the released `core-v0.1.0`
at `54f8f90129f7612f3270614e086ad78023cb47c4` (engine `0.1.0`, ABI `0.1`); the
table below is the historical identity of that recorded run, not the current
pin. Reproduce against the live pin as described in the following sections.

| Artifact | Version / identity | SHA-256 |
| --- | --- | --- |
| `fair_bioheaders-0.14.0-py3-none-any.whl` | `fair-bioheaders==0.14.0` | `790420bbd92cef726863ad5e136221b66dd3cf6e7f4eb0a250a6dcfcb838ae4f` |
| `fair_bioheaders_tools-0.1.0.dev0-cp39-abi3-macosx_11_0_arm64.whl` | engine `0.1.0.dev0`, ABI `0.1` | `83e7c5e87e04a5385a9968c46dea5ebe600f84cad3d8b26fdbac201163068995` |
| Installed `bioheaders/schemas/bundled.json` | selected FHR contract `v0.8.0` / schema `2.1` | `fa42a76e4e5994bf0b063eba32ed52c12b6a4120c524522be6d43a5ff69ee076` |
| Selected `schemas/fhr-2.1.json` | resolved by the report | `694ab5afaf8c3743eacf9e2aacb5551f7cbe37073b6f4afc3ae4a65b47f9d4df` |
| Installed `bioheaders/npp_profile/provenance.json` | profile `0.1.1`, pending | `2b0e4f690a0fdd0cec12d48c01a51e2968f4069da4d201a71d06e388a8ba7792` |

Both packages were installed into one fresh virtual environment. Their recorded
import origins were beneath that environment's `site-packages`, not either source
checkout. The engine wheel was built from the exact commit `.github/engine-pin.json`
named at recording time; no registry artifact was used.

## Build and install outside the source trees

Use separate build and runtime environments. The engine checkout must be at the
commit named by the toolkit's `.github/engine-pin.json` — read it live instead of
hardcoding a historical value:

```console
$ ENGINE_COMMIT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['commit'])" "$TOOLKIT/.github/engine-pin.json")
$ git -C "$TOOLS" fetch --quiet origin "$ENGINE_COMMIT"
$ git -C "$TOOLS" checkout --quiet "$ENGINE_COMMIT"
$ python3 -m venv .venv-npp-build
$ .venv-npp-build/bin/pip install 'maturin==1.16.0'
$ .venv-npp-build/bin/maturin build --release --locked \
    -m "$TOOLS/crates/fair-bioheaders-tools-python/Cargo.toml" -o dist-engine
$ .venv-npp-build/bin/pip wheel "$TOOLKIT" --no-deps -w dist-toolkit
$ python3 -m venv .venv-npp-run
$ .venv-npp-run/bin/pip install dist-toolkit/fair_bioheaders-0.14.0-py3-none-any.whl
$ .venv-npp-run/bin/pip install --force-reinstall --no-deps dist-engine/fair_bioheaders_tools-*.whl
```

The recorded 2026-11-30 run built engine `0.1.0.dev0` from
`4c38a0d6d91e83e243c297988c56b0a63287cd76`; against the current pin
(`core-v0.1.0`, `54f8f90129f7612f3270614e086ad78023cb47c4`) the built wheel is
engine `0.1.0` and the wheel filename differs — the glob above covers both.
`scripts/check_engine_pin.py` compares the installed engine's version and ABI
(and the toolkit's required ABI) against the live pin file. `scripts/check_npp_installed.py`
also asserts that the engine checkout `HEAD` matches the pin `commit` and records
`engine_checkout_head` in the receipt. A build of `4c38a0d` fails against the
current pin because its version string differs (`0.1.0.dev0` != `0.1.0`); the
commit-identity check additionally guards against a different commit that happens
to produce identical version and ABI.

The engine is the default and a dependency of the toolkit; a missing or ABI-mismatched
engine raises `ImportError` rather than silently falling back. This receipt was recorded
while it was opt-in. The commands build it from source to tie the wheel to a commit.

## Reproduce the installed receipt

Run from a directory outside both checkouts. The checker refuses package imports
from either checkout, verifies the installed wheels' `direct_url.json` records and
hashes, validates fixture hashes against the installed profile provenance, and writes
all generated artifacts plus `npp-installed-receipt.json` beneath `--output-dir`.

```console
$ cd /tmp/npp-installed-run
$ "$RUNTIME/bin/python" "$TOOLKIT/scripts/check_engine_pin.py" \
    --pin "$TOOLKIT/.github/engine-pin.json" --checkout "$TOOLKIT"
$ BIOHEADERS_ENGINE=rust FHR_REQUIRE_ENGINE=1 \
    "$RUNTIME/bin/python" "$TOOLKIT/scripts/check_npp_installed.py" \
    --checkout "$TOOLKIT" --engine-checkout "$TOOLS" \
    --pin "$TOOLKIT/.github/engine-pin.json" \
    --toolkit-wheel "$TOOLKIT_WHEEL" --engine-wheel "$ENGINE_WHEEL" \
    --fixtures "$TOOLKIT/tests/data/npp" --output-dir /tmp/npp-installed-run
```

The 2026-11-30 run passed all cases:

| Case | Expected and observed result |
| --- | --- |
| Journal projection | exit 0; schema `valid`, integrity `pass`, projection `pass`; `journal.xml` SHA-256 `0d4b4603e690bd0086e631147902174c0d38025242d9cf9d4b87ae7e9ecd825c` |
| Repository/preprint projection | exit 0; output byte-identical to the journal fragment |
| HTML preview | exit 0; independent `html_preview: pass`; unrequested JATS remains in `not_run` |
| Missing agency | exit 1; projection `blocked` with `AGENCY_UNPINNED`; no artifact written |
| Article/dataset DOI collision | exit 1; projection `blocked` with `IDENTITY_MIXUP`; no artifact written |
| Tampered carrier | exit 1; integrity `fail`; overall `fail` |
| Unsupported schema citation | exit 1; schema `refused-unsupported-schema`; overall `fail` |
| Text report | exit 0; contains `outcome: pass-unchecked-parents` and profile `0.1.1` |
| Python API | `build_report(path)` returns the same bound layers; `outcome_exit_code(report) == 0`; `render_text(report)` contains the outcome |

`pass-unchecked-parents` is not a claim that every parent matched. With no candidate
parent files, the parent-link layer is explicitly `not-run`.

## CLI examples

```console
$ bioheaders npp "$FIXTURES/spikeset.fhr.fasta" \
    --context "$FIXTURES/context.yaml" --jats-out journal.xml
$ bioheaders npp "$FIXTURES/spikeset.fhr.fasta" \
    --context "$FIXTURES/preprint/context-preprint.yaml" --jats-out preprint.xml
$ bioheaders npp "$FIXTURES/spikeset.fhr.fasta" --html-out preview.html
$ bioheaders npp "$FIXTURES/spikeset.fhr.fasta" --text
$ bioheaders npp "$FIXTURES/spikeset.fhr.fasta" \
    --context "$FIXTURES/failures/omission-agency/context.yaml" --jats-out blocked.xml
```

The last command exits 1 and leaves `blocked.xml` absent. JSON reports bind the
input SHA-256, toolkit version, resolved schema/bundle digest and profile commit.
Projection and HTML artifacts record their own SHA-256 in the report.

## Provisional Python API

```python
from bioheaders.npp_report import build_report, outcome_exit_code, render_text

report = build_report("/path/to/npp-fixtures/spikeset.fhr.fasta")  # any path; run from outside the checkouts
assert outcome_exit_code(report) == 0
print(render_text(report))
```

The NPP API currently accepts a filesystem path plus optional parent paths,
`require_all` and `kind`. It does **not** expose a public bytes/stream NPP API in this
prototype; callers that need streaming use the toolkit's existing readers and pass a
regular-file path to `build_report`. The CLI remains the supported NPP interface.

## Diagnostics, limits and rollback

- A projection is deterministic offline rendering only. It is not full-article JATS
  validation, registration, deposit, publication or production Janeway compatibility.
- Schema validity, exact-file integrity, parent identity, projection, HTML preview,
  biology and external services remain separate report layers.
- A blocked projection writes no partial artifact. Output destinations must be
  regular files and must not alias inputs.
- Unsupported contracts are refused explicitly; they are not silently treated as the
  current schema.
- For a local source-built install, rollback means reinstalling the previously
  recorded toolkit/engine wheels, or `BIOHEADERS_ENGINE=python`. Do not describe a source merge or local wheel as a registry release.
- If an import originates in a checkout, rerun from outside the checkout with the
  runtime interpreter directly. If the engine ABI differs, install the exact pinned
  engine wheel; do not bypass the check.

## Remaining acceptance outside this guide

Registry publication, platform matrix completion, wheel/sdist notice repair,
versioned documentation shipping, dated artifact-specific 0.1.1 adoption and Q3b
production access remain on their owning issues. This guide and its local receipt do
not close those criteria.
