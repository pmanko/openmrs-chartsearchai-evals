# `openmrs-chartsearchai-evals` Architecture

## 1. Modular Separation of Generic Engine and OpenMRS Harness

- **Generic Evaluation Kernel (`clinical-eval-core`):** Provides the stateless
  `EvalTransport` protocol, scenario/concurrency runners, deterministic turn expectations,
  gold-citation scoring, blinded multi-judge orchestrator, and schema-v2 JSON report
  emitter (`report-data.json`, `run-summary.json`) with `requests` as its only dependency.
- **OpenMRS ChartSearchAI Package (`src/openmrs_chartsearchai_evals/`):** Binds
  OpenMRS-specific defaults (`http://localhost:8889/openmrs`, `reference_date = 2026-11-26`),
  implements `ChartSearchAiTransport` (`/ws/rest/v1/chartsearchai/chat/stream`) and
  `OpenMrsGlobalPropertyGuard`, and exposes the `chartsearchai-eval` CLI.
- **ChartSearchAI Configuration Pack (`scenarios/`, `charts/`, `comparison_sets/`):**
  Bundles the 34 synthetic clinical scenarios, 8 QueryStore patient chart snapshots,
  arm metadata cards, and comparison manifests resolved automatically out of the box.

## 2. Controlled Comparison Methodology

Every comparison holds the patient chart snapshot, clinical question, conversation
history, and `reference_date = 2026-11-26` constant across arms while varying a single
declared axis:

1. **Engine Parity:** Self-hosted `openmrs-ai-engine` vs. native
   `openmrs-module-chartsearchai` bundled provider on identical model weights.
2. **Hardware Footprint:** Dedicated GPU server vs. local 64 GB Apple Silicon clinic
   workstation (`mac-engine-qwen4-35b`, `mac-engine-gemma4-12b`, `mac-engine-gemma4-26b`,
   `mac-engine-gemma4-e4b`).
3. **Self-Hosted vs. Cloud Open-Weight API:** Self-hosted open weights vs. OpenAI-compatible
   cloud inference endpoints (`openrouter-*`, `api-engine-*`).

## 3. Evaluation Pipeline Stages

1. **`chartsearchai-eval verify` & `check --all`**: Offline referential-integrity, hygiene,
   and transport contract checks across `comparison_sets/*.json`, `backends.json`,
   `arm_metadata/*.json`, `scenarios/*.json`, and `charts/*.json`.
2. **`chartsearchai-eval run`**: Streams turns against OpenMRS (`/ws/rest/v1/chartsearchai/chat/stream`),
   recording TTFT, answer-done latency, TPOT, cited OpenMRS UUIDs, safety warnings, and
   full response envelopes in `results.jsonl`.
3. **`chartsearchai-eval expect`**: Evaluates deterministic per-turn regex and citation-type checks
   into `expectations.jsonl`.
4. **`chartsearchai-eval judge --blind`**: Letters arms (`Arm A`, `Arm B`, ...) per scenario
   to prevent brand bias and scores clinical accuracy, completeness, relevance, citation
   groundedness, temporal fidelity, and potential harm against frozen chart snapshots.
5. **`chartsearchai-eval report`**: Emits pure JSON v2 report packets offline without
   touching live OpenMRS or model servers.

See [`MIGRATION_CHECKLIST.md`](MIGRATION_CHECKLIST.md) for scenario, fixture, and packaging milestones.
