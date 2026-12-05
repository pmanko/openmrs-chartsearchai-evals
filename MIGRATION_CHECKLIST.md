# Phase 2 Evaluation Fixture Migration Checklist

## Phase 1: Clean OpenMRS Evaluation Scaffold (Completed)

- [x] Initialize `pyproject.toml`, `README.md`, `ARCHITECTURE.md`, `.gitignore`, and `.github/workflows/ci.yml`.
- [x] Author `backends.json`, `model_registry.json`, and `arm_metadata/three-tier-closeout-200.json` targeting `openmrs-ai-engine` and OpenMRS Bundled parity arms.
- [x] Author `datasets/synthetic_cohort_manifest.json` documenting all 3 canonical synthetic HIV demo patients and 5 PR `#631` clinical-breadth synthetic patients (+ 1 linked newborn).
- [x] Populate `comparison_sets/smoke-6.json`, `comparison_sets/three-tier-closeout-200.json`, and all 6 pre-flight scenarios under `scenarios/` (`date-aloice-last-visit-exact` + 5 PR `#631` clinical domains).
- [x] Add `scripts/verify_pack.py`, `scripts/run_evaluation.sh`, and `tests/test_eval_pack_integrity.py` enforcing referential integrity and repository hygiene.

## Phase 2: Full 34-Scenario & Chart Snapshot Population

- [ ] Copy the remaining 17 canonical synthetic HIV single-turn and multi-turn scenarios (`hiv-zabella-*`, `hiv-aloice-*`, `am-*`, `ek-growth`, `abstain-out-of-chart`, `convo-*`) into `scenarios/`.
- [ ] Copy the remaining 11 PR `#631` synthetic scenarios (`d631-anc-meds-expired-status`, `d631-convo-*`, `d631-dm-hba1c-table`, `d631-htn-bp-6mo`, `d631-tb-phase-transition`, `d631-depression-phq9-trend`, `d631-asthma-active-vs-resolved`, `d631-vl-blip-history`) into `scenarios/`.
- [ ] Copy `demo_631_slice.json.gz` into `datasets/demo_631_slice.json.gz` and port `scripts/seed_demo_slice.py` for one-command MariaDB slice loading + synchronous QueryStore per-patient reindexing.
- [ ] Export and commit the 8 synthetic QueryStore chart snapshots under `charts/` so `harness-cli validate judge --blind` runs 100% offline.
- [ ] Verify `harness-cli validate check three-tier-closeout-200 --data-root .` passes in CI.
