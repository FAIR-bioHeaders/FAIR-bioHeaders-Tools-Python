# Tasks: D-08 and FHGM through the engine

- [x] T001 `_engine.genome_reference_result`; `verify-links` decides D-08 through the engine (no `d08` fallback).
- [x] T002 `_engine.fhgm_check_models`; `fhgm.check_models` routes after its own gate, contract, warning and digest steps.
- [x] T003 Tests: D-08 cases (every status, `--require-all`, compressed and GFA genomes, unsupported names, `python-raises`, `unrepresentable`), and FHGM cases per rule under both contracts, with every fallback reason. Both modes compared.
- [x] T003a Fold in the #279 review:
  - every raise falls back, including one carrying marks;
  - `divergence` uses `FhgmResult.effective_divergences`, so `unicode-repr` counts only on another Unicode version;
  - D-08 falls back on any `TypeError`/`ValueError`, and a reference limit is `engine-limit`;
  - a seeded differential test over tricky characters, which passes under Python 3.13 and 3.14.
- [x] T004 `REQUIRED_ABI` 0.5 and `.github/engine-pin.json` to #279's merge commit; docs and changelog.
- [x] T004a Fold in the independent review of #30 (Claude Fable 5.2, 8 findings + 1 pre-existing): engine fixes in FAIR-bioHeaders-Tools#280; parent rows from `ParentRow.reference`; the whole FHGM bundle compared (`fhgm_bundle`); `python-number` divergences; install hint; warning-free import in CI.
- [x] T004b Fold in #280's reviews: `integer-limit` and `python-number` fallbacks, `missing-feature` detection.
- [x] T004c Re-pin to #280's merge commit `167c040`.
- [x] T004d Fold in the re-review of #30 (Claude Fable 5.2, 8 findings): Python's integer limit read at call time, the `integer-limit` reading installed in the caller's record, stream header blocks kept past `REPLAY_LIMIT` (`unchecked` otherwise), exponents beyond 64 bits and surrogate escapes (`python-number`, `surrogate`), recorded Python-run output, `verify-links` going on from the Python target checks, unreadable `verify` input, parent `inexact-message` labels; follow-up list in spec.md.
- [ ] T005 PR, CI green (Engine mode and pytest).
