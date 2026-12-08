# Evaluation Harness Extraction & Pack Checklist

## Phase 1: Clean OpenMRS Evaluation Scaffold (Completed)

- [x] Initialize `pyproject.toml`, `README.md`, `ARCHITECTURE.md`, `.gitignore`, and `.github/workflows/ci.yml`.
- [x] Author `backends.json`, `model_registry.json`, and `arm_metadata/three-tier-closeout-200.json` targeting `openmrs-ai-engine` and OpenMRS Bundled parity arms.
- [x] Author `datasets/synthetic_cohort_manifest.json` documenting all 3 canonical synthetic HIV demo patients and 5 PR `#631` clinical-breadth synthetic patients (+ 1 linked newborn).
- [x] Populate `comparison_sets/smoke-6.json`, `comparison_sets/three-tier-closeout-200.json`, and all 6 pre-flight scenarios under `scenarios/`.

## Phase 2: Full 34-Scenario & Chart Snapshot Population (Completed)

- [x] Populate all 34 synthetic single-turn and multi-turn scenarios (`hiv-*`, `am-*`, `ek-*`, `abstain-*`, `convo-*`, `d631-*`) under `scenarios/`.
- [x] Bundle `datasets/demo_631_slice.json.gz` and `scripts/seed_demo_slice.py` for fast MariaDB slice loading and synchronous QueryStore per-patient reindexing.
- [x] Commit the 8 synthetic QueryStore chart snapshots under `charts/` so blind judging runs offline.

## Phase 3: Standalone `chartsearchai-eval` Package & `clinical-eval-core` Integration (Completed)

- [x] Depend on lightweight `clinical-eval-core` (`requests` only) extracted in `pmanko/clinical-ai-validation-harness`.
- [x] Implement `src/openmrs_chartsearchai_evals/` (`ChartSearchAiTransport`, `OpenMrsGlobalPropertyGuard`, ChartSearchAI defaults, and `chartsearchai-eval` CLI).
- [x] Validate `chartsearchai-eval check --all`, pack hygiene, offline end-to-end execution/reporting, and live OpenMRS smoke execution in an isolated virtual environment.
