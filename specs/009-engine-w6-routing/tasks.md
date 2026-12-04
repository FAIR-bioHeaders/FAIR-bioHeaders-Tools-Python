# Tasks: D-08 and FHGM through the engine

- [x] T001 `_engine.genome_reference_result`; `verify-links` decides D-08 through the engine (no `d08` fallback).
- [x] T002 `_engine.fhgm_check_models`; `fhgm.check_models` routes after its own gate, contract, warning and digest steps.
- [x] T003 Tests: D-08 cases (every status, `--require-all`, compressed and GFA genomes, unsupported names, `python-raises`, `unrepresentable`), and FHGM cases per rule under both contracts, with every fallback reason. Both modes compared.
- [x] T003a Fold in the #279 review:
  - every raise falls back, including one carrying marks;
  - `divergence` uses `FhgmResult.effective_divergences`, so `unicode-repr` counts only on another Unicode version;
  - D-08 falls back on any `TypeError`/`ValueError`, and a reference limit is `engine-limit`;
  - a seeded differential test over tricky characters, which passes under Python 3.13 and 3.14.
- [ ] T004 `REQUIRED_ABI` 0.5 and `.github/engine-pin.json` to #279's merge commit; docs and changelog.
- [ ] T005 PR, CI green (Engine mode and pytest).
