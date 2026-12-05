# `openmrs-chartsearchai-evals` Architecture

## 1. Separation of Runner and Configuration Pack

- **Generic Execution Engine (`clinical-ai-validation-harness`):** Owns the stateless
  `harness-cli validate` HTTP/SSE client (`ChartSearchAiClient`), concurrency load
  generator, deterministic expectation checker, blinded judge runner, and schema-v2 JSON
  report emitter (`run-summary.json`, `report-data.json`, `dashboard-data.json`).
- **OpenMRS Configuration Pack (`openmrs-chartsearchai-evals`):** Owns the synthetic
  OpenMRS patient cohort references, ChartSearchAI scenario files, arm metadata, and
  comparison manifests passed via `--data-root .`.

## 2. Controlled Comparison Methodology

Every comparison holds the patient chart snapshot, clinical question, conversation
history, and `--reference-date 2026-11-26` constant across arms while varying a single
declared axis:

1. **Engine Parity (GPU Server):** `gpu-engine-gemma4-12b` (`openmrs-ai-engine`) vs.
   `gpu-bundled-gemma4-12b` (native `openmrs-module-chartsearchai` bundled provider) on
   identical `Gemma 4 12B` weights.
2. **Hardware Footprint:** `gpu-engine-gemma4-12b` (server GPU) vs. `mac-engine-gemma4-12b`
   (local 64 GB Apple Silicon clinic workstation) vs. `mac-engine-gemma4-e4b` (compact
   edge model).
3. **Self-Hosted vs. Cloud Open-Weight API:** `gpu-engine-gemma4-26b` vs.
   `api-engine-gemma4-26b` (`google/gemma-4-26b-a4b-it`).

## 3. Evaluation Pipeline Stages

1. **`validate check`**: Offline schema and transport compatibility check across
   `comparison_sets/<id>.json`, `backends.json`, and `scenarios/*.json`.
2. **`validate run`**: Streams turns against OpenMRS (`/ws/rest/v1/chartsearchai/chat/stream`),
   recording TTFT, answer-done latency, TPOT, cited OpenMRS UUIDs, safety warnings, and
   full response envelopes in `results.jsonl`.
3. **`validate expect`**: Evaluates deterministic per-turn regex and citation-type checks
   into `expectations.jsonl`.
4. **`validate judge --blind`**: Letters arms (`Arm A`, `Arm B`, ...) per scenario to
   prevent brand/tier bias and scores clinical accuracy, completeness, grounding,
   abstention honesty, and potential harm against the exported patient chart snapshot.
5. **`validate report`**: Emits pure JSON v2 report packets offline without touching
   live OpenMRS or model servers.

See [`MIGRATION_CHECKLIST.md`](MIGRATION_CHECKLIST.md) for Phase 2 scenario and chart-snapshot sync steps.
