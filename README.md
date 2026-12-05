# `openmrs-chartsearchai-evals`

Standalone, reproducible clinical evaluation configuration pack for **OpenMRS ChartSearchAI**
and [`openmrs-ai-engine`](https://github.com/openmrs/openmrs-ai-engine), executed via the
lightweight `validate` runner in `clinical-ai-validation-harness`.

## Overview

This repository packages 100% synthetic OpenMRS demonstration patient references, clinical
question scenarios, hardware/model arm cards, and comparison manifests for evaluating
ChartSearchAI across three deployment tiers:

1. **Tier 1 — Dedicated GPU Server:** Self-hosted `openmrs-ai-engine` (`Gemma 4 12B`, `Gemma 4 26B A4B`) alongside built-in `openmrs-module-chartsearchai` Bundled (`Gemma 4 12B`) parity control.
2. **Tier 2 — Local Clinic Workstation (64 GB Apple Silicon Mac):** Offline local clinic deployment (`Gemma 4 12B` default and `Gemma 4 E4B` edge profile).
3. **Tier 3 — Hosted OpenAI-Compatible Cloud API:** Open-weight cloud inference bridge (`Gemma 4 26B A4B`, `Qwen 3.5 9B`).

## Synthetic Demonstration Patient Cohort (Zero Real PHI)

All scenarios target public, 100% synthetic OpenMRS demonstration records documented in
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

## Reproducible Evaluation Commands

```bash
# 1. Install slim validation runner (only PyYAML + requests required)
python3 -m venv .venv
.venv/bin/pip install clinical-ai-validation-harness

# 2. Pre-flight check of comparison set & arm transport contracts
.venv/bin/harness-cli validate check smoke-6 --data-root .

# 3. Execute pre-flight smoke benchmark at fixed reference date
.venv/bin/harness-cli validate run smoke-6 \
  --data-root . \
  --arm-metadata arm_metadata/three-tier-closeout-200.json \
  --reference-date 2026-11-26 \
  --output-dir artifacts/validate

# 4. Run deterministic turn assertions, blind LLM judging, and v2 JSON report emission
.venv/bin/harness-cli validate expect <run_id> --output-dir artifacts/validate
.venv/bin/harness-cli validate judge <run_id> --output-dir artifacts/validate --blind
.venv/bin/harness-cli validate report <run_id> --output-dir artifacts/validate

# 5. Concurrent multi-clinician SSE throughput & TTFT/TPOT goodput benchmark
.venv/bin/harness-cli validate concurrency smoke-6 \
  --data-root . \
  --backend-id mac-engine-gemma4-12b \
  --users 4 --turns-per-user 2 \
  --output-dir artifacts/concurrency
```

## Repository Structure

- `backends.json` & `model_registry.json`: Engine endpoint, provider (`bundled` vs `hub` / `openmrs-ai-engine`), and open-weight model descriptors.
- `comparison_sets/`: `smoke-6.json` (6-scenario pre-flight) and `three-tier-closeout-200.json` (34-scenario × 6-arm matrix).
- `scenarios/`: Turn-by-turn clinical prompts and deterministic citation/content assertions.
- `datasets/`: Synthetic cohort provenance manifest (`synthetic_cohort_manifest.json`) and slice seeding metadata.
- `arm_metadata/`: Hardware tier, model family, and clinical safety configuration cards (`three-tier-closeout-200.json`).
- `scripts/`: `run_evaluation.sh` and `verify_pack.py`.

## License

Licensed under **MPL-2.0 with Healthcare Disclaimer** (standard OpenMRS license, Apache-2.0 compatible).
