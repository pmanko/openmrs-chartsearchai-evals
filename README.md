# `openmrs-chartsearchai-evals`

Standalone, reproducible clinical evaluation harness and synthetic benchmark pack for
**OpenMRS ChartSearchAI** and [`openmrs-ai-engine`](https://github.com/openmrs/openmrs-ai-engine).
It installs the generic `clinical-eval-core` evaluation engine alongside the OpenMRS
transport, global-property guard, `demo_631` slice seeder, and 34 synthetic clinical
scenarios via the `chartsearchai-eval` CLI.

## Synthetic Demonstration Patient Cohort (Zero Real PHI)

All scenarios target public, synthetic OpenMRS demonstration records documented in
[`datasets/synthetic_cohort_manifest.json`](datasets/synthetic_cohort_manifest.json):

- **3 Canonical Synthetic HIV Demo Patients (`large-demo-data-2-7-0`):**
  - `Aloice Mukangu` (`dd5558ed-1691-11df-97a5-7038c432aabf`)
  - `Zabella Halambe` (`dd75c020-1691-11df-97a5-7038c432aabf`)
  - `Ellcky Minayo` (`dd8b9076-1691-11df-97a5-7038c432aabf`)
- **5 Clinical-Breadth Synthetic Demo Patients (`openmrs-module-chartsearchai` PR `#631`, release `demo-data-5945-2026-11-26`):**
  - `Adhiambo Simiyu` (`ae9ad92d-2df1-566b-83c3-4ef4219fe347`, plus linked newborn `Hassan Simiyu`) — antenatal care through term delivery, anaemia in pregnancy, postnatal follow-up.
  - `Edda Kesho` (`dd8c2a6e-1691-11df-97a5-7038c432aabf`) — hypertension, type 2 diabetes, CKD, renal TDF-to-TAF switch, longitudinal HbA1c and creatinine.
  - `Nevele Ngososei` (`dd74bff5-1691-11df-97a5-7038c432aabf`) — HIV + pulmonary TB co-infection, RHZE-to-RH transition, rifampicin–dolutegravir DDI supplemental dosing.
  - `Jecynter Otwane` (`dd808ed9-1691-11df-97a5-7038c432aabf`) — sulfonamide drug allergy, stopped co-trimoxazole & TPT, depression on fluoxetine with PHQ-9 trajectory.
  - `Godwil Kogo` (`dd661f3d-1691-11df-97a5-7038c432aabf`) — chronic asthma + HIV on TLD, 5 resolved acute illnesses (`INACTIVE`), 35 stopped historical orders, viral load blip.

## Installation and Quickstart

See [TUTORIAL.md](TUTORIAL.md) for a step-by-step walkthrough covering Compose setup, local vs. OpenRouter model configuration, custom `--backends` overrides, and blind judging.

Install the standalone package in a fresh virtual environment without cloning any upstream monorepo:

```bash
uv venv && uv pip install --python .venv/bin/python -e ".[seed,dev]"
```

Run the full evaluation lifecycle with pre-configured ChartSearchAI defaults
(`http://localhost:8889/openmrs`, `reference_date = 2026-11-26`, bundled `scenarios/`,
`charts/`, `backends.json`, and `arm_metadata/`):

```bash
# 1. Verify scenario pack integrity and validate all comparison manifests offline
.venv/bin/chartsearchai-eval verify
.venv/bin/chartsearchai-eval check --all

# 2. Seed PR #631 clinical-breadth patients (if missing) and check stack readiness
.venv/bin/chartsearchai-eval seed --apply
.venv/bin/chartsearchai-eval doctor

# 3. Run the 3-scenario pilot comparison (temporarily configures & restores OpenMRS GPs)
# Note: set OPENMRS_AI_REFERENCE_DATE=2026-11-26 on openmrs-ai-engine for historical suites such as smoke-6 or macbook-engine-closeout-12.
.venv/bin/chartsearchai-eval run quickstart-3 --configure-gp

# 4. Run deterministic assertions, blind LLM judging, and portable v2 report emission
.venv/bin/chartsearchai-eval expect <run_id>
.venv/bin/chartsearchai-eval judge <run_id> --blind
.venv/bin/chartsearchai-eval report <run_id>  # writes report-data.json, run-summary.json, dashboard-data.json + shards

# 5. Concurrent multi-clinician SSE throughput & TTFT/TPOT benchmark
.venv/bin/chartsearchai-eval concurrency smoke-6 --backend-id mac-engine-qwen4-35b --users 4 --turns-per-user 2
```

## Repository Structure

- `src/openmrs_chartsearchai_evals/`: OpenMRS `ChartSearchAiTransport`, `OpenMrsGlobalPropertyGuard`, ChartSearchAI defaults, and the `chartsearchai-eval` CLI built on `clinical-eval-core`.
- `backends.json` & `model_registry.json`: Engine endpoint, provider (`bundled` vs `hub` / `openmrs-ai-engine`), and open-weight model descriptors.
- `comparison_sets/`: `smoke-6.json`, `three-tier-closeout-200.json`, `macbook-engine-closeout-12.json`, and OpenRouter model comparison manifests.
- `scenarios/` & `charts/`: 34 synthetic multi-turn clinical scenarios and 8 QueryStore patient chart snapshots.
- `arm_metadata/`: Hardware tier, model family, and serving configuration cards per backend ID.
- `datasets/`: Synthetic cohort provenance manifest and compact PR `#631` MariaDB slice (`demo_631_slice.json.gz`).
- `scripts/`: `seed_demo_slice.py`, `verify_pack.py`, and `run_evaluation.sh`.

## License

Released under the [Mozilla Public License 2.0](LICENSE).
