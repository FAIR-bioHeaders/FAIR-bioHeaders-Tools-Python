# Implementation Plan: `strip` and `verify-links` through the opt-in Rust engine

**Spec**: [spec.md](spec.md)

## Summary

Add two engine hooks to `bioheaders/_engine.py`, `strip` and
`verify_parent_links`, built on the existing replay-and-trace helpers. Then
dispatch to them from `bioheaders/cli.py` `_strip` and `_verify_links` when the
engine is active. `verify-links` output moves into one renderer
(`_links_report`) that both paths share, so the text can't drift between them.

## Technical context

- Engine: `fair-bioheaders-tools` C ABI 0.2 / PyO3 `ABI_VERSION` "0.2" from
  FAIR-bioHeaders-Tools `main` (#241, #242, #243). The pin is
  `.github/engine-pin.json`, and engine.yml builds it from source.
- `Engine.strip(source, *, container, output)` streams the payload into a
  file object. A late rejection after payload bytes leaves those bytes in the
  object, and `write_output` discards its temporary file on the exception.
- `Engine.verify_parent_links(target, parents, *, require_all,
  target_container)` gives `ParentLinkReport` claims (verdict, parent indices)
  and rows (disposition, each parent's own `Report`).

## Design

- `_engine._verify_failed(report, python_verify)`: the failure branch shared by
  `verify` and `verify-links` targets.
- `_engine.strip(path, kind, output, python_strip)` and
  `_engine.verify_parent_links(target, kind, parents, require_all,
  python_target)`.
- `cli._strip_engine`: an optional null-device pass for stdout, then
  `write_to(output, engine strip into the stream)`.
- `cli._verify_links_engine`: guards (FR-006), engine call, D-08/legacy
  fallback, then per-parent tuples in the Python path's shape and the shared
  renderer with engine claims. `cli._unchecked_parent` replays `_parent` for
  the reason and traces when Python computes a checksum.
- The claim mapping: `checked-pass` lists the matching parents (label
  `matched`), `checked-fail` the compared ones (`not matched`, with each
  parent's computed checksum), and `not-checked` lists all unreadable or
  unsupported parents, or "no supplied file of that header type". Exit 3 on
  any `checked-fail`, or under `--require-all` on any `not-checked`.

## Constitution check

There's no schema, contract or default-behaviour change, and no new dependency
(the engine stays optional). Python stays the reference, and every divergence
is either kept on the Python path or traced.

## Verification

`poetry run pytest` in both modes (`BIOHEADERS_ENGINE=rust
FHR_REQUIRE_ENGINE=1 BIOHEADERS_ENGINE_TRACE=...`), with no divergence in the
trace (`scripts/check_engine_trace.py`; `fallback` events are allowed).
Plus ruff, isort, black and mypy.
