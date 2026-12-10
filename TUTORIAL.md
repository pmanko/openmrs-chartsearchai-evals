# Evaluation Tutorial: OpenMRS ChartSearchAI + `openmrs-ai-engine`

This guide walks you through running reproducible clinical evaluations against a live OpenMRS 3 stack.
Every scenario uses synthetic public patient records, so you need zero real patient data to run, judge, or compare models.

## 1. Choose Your Inference Mode

You can pair `openmrs-ai-engine` with either local weights or a hosted OpenAI-compatible API:

- **Local GGUF (`llama-router` or host Metal):** Default mode in `openmrs-contrib-ansible-docker-compose` (`files/emr-3-ai-hub`). `openmrs-ai-engine` automatically downloads and SHA-256 verifies pinned GGUFs such as `gemma-4-12b` and `gemma-e4b`.
- **Hosted Open-Weight API (`OpenRouter`):** Fastest way to run multi-model comparisons on a laptop without large GPU memory. Set `OPENMRS_AI_SOUTHBOUND_PROVIDER=openrouter` and `OPENROUTER_API_KEY` in `.env`, and clear `OPENMRS_AI_PRELOAD_MODELS=`.

## 2. Start the OpenMRS 3 Stack

The `emr-3-ai-hub` stack runs published images only. Until [openmrs-contrib-ansible-docker-compose#81](https://github.com/openmrs/openmrs-contrib-ansible-docker-compose/pull/81) merges, fetch the stack files from that pull request:

```bash
git clone https://github.com/openmrs/openmrs-contrib-ansible-docker-compose.git
cd openmrs-contrib-ansible-docker-compose
git fetch origin pull/81/head:emr-3-ai-hub && git checkout emr-3-ai-hub   # skip once #81 merges
cd files/emr-3-ai-hub
cp env.template .env
# Edit .env: set OMRS_DB_PASSWORD, MYSQL_ROOT_PASSWORD, GRAFANA_ADMIN_PASSWORD,
# OPENMRS_AI_QUERYSTORE_PASSWORD, CHARTSEARCH_HUB_API_KEY, and optionally OPENROUTER_API_KEY.
# For historical synthetic suites anchored at 2026-11-26, set OPENMRS_AI_REFERENCE_DATE=2026-11-26.
docker compose pull
docker compose up -d --no-build
```

Wait until OpenMRS responds cleanly at `http://localhost:8889/openmrs/ws/rest/v1/session`.

## 3. Install `chartsearchai-eval`

Install this evaluation repository in an isolated Python virtual environment:

```bash
git clone https://github.com/pmanko/openmrs-chartsearchai-evals.git
cd openmrs-chartsearchai-evals
python3 -m venv .venv
.venv/bin/pip install -e ".[seed,dev]"
```

Verify the bundled scenario pack offline before touching your server:

```bash
.venv/bin/chartsearchai-eval verify
.venv/bin/chartsearchai-eval check --all
```

## 4. Seed Synthetic Patients and Check Readiness

Load the six synthetic clinical-breadth demonstration patients (if not already present) and inspect your live instance:

```bash
.venv/bin/chartsearchai-eval seed --apply
.venv/bin/chartsearchai-eval doctor
```

The `doctor` command verifies REST authentication, ChartSearchAI global properties (`chartsearchai.providers.enabled`, `chartsearchai.hub.endpointUrl`, `chartsearchai.hub.presets`), a sample QueryStore query, and all synthetic patients.
Do not proceed until `doctor` prints `Readiness: READY`.

## 5. Run a 3-Scenario Quickstart Pilot

Start with `quickstart-3`, which tests longitudinal HIV lab retrieval, HIV/TB drug-safety checking, and out-of-chart abstention honesty:

```bash
.venv/bin/chartsearchai-eval run quickstart-3 --configure-gp
```

Passing `--configure-gp` temporarily relaxes `chartsearchai.rateLimitPerMinute` and ensures required `chartsearchai.hub.presets` entries exist. It restores your previous OpenMRS Global Properties when the run finishes.

Historical synthetic suites such as `macbook-engine-closeout-12`, `smoke-6`, and `three-tier-closeout-200` anchor medication windows to `2026-11-26`. Set `OPENMRS_AI_REFERENCE_DATE=2026-11-26` on `openmrs-ai-engine` before running those suites, because `openmrs-module-chartsearchai` does not forward `chartsearchai.referenceDate` to Hub endpoints.

Want to test a different backend arm or single scenario without editing files? Use `--backends` and `--scenarios`:

```bash
# Run quickstart-3 using OpenRouter Gemma 4 26B A4B + Qwen 4 35B
.venv/bin/chartsearchai-eval run quickstart-3 \
  --backends api-engine-gemma4-26b,api-engine-qwen4-35b \
  --configure-gp

# Re-run a single scenario on one arm
.venv/bin/chartsearchai-eval run quickstart-3 \
  --backends mac-engine-gemma4-e4b \
  --scenarios d631-tb-hiv-ddi-dtg \
  --configure-gp
```

If an external proxy is set in your shell for local OpenMRS traffic, prefix live commands with `NO_PROXY=localhost,127.0.0.1`.

## 6. Score Deterministic Assertions, Judge, and Inspect Reports

Each run writes structured JSONL artifacts under `artifacts/validate/<run_id>/`.
Run the deterministic expectation checks and emit the updated v2 report packet:

```bash
.venv/bin/chartsearchai-eval expect <run_id>
.venv/bin/chartsearchai-eval report <run_id>
```

Optionally score response quality with blind multi-judge evaluation (requires a configured CLI judge agent such as `claude`, `codex`, or `gemini`):

```bash
.venv/bin/chartsearchai-eval judge <run_id> --blind --agent claude
.venv/bin/chartsearchai-eval report <run_id>
```

Key output files inside `artifacts/validate/<run_id>/`:

- `results.jsonl`: Raw envelopes, latency breakdowns, token counts, and citation counts per turn.
- `expectations.jsonl`: Deterministic pass/fail checks for dates, active medications, and abstentions.
- `report-data.json`, `run-summary.json`, `dashboard-data.json`, and `dashboard-details/`: Portable v2 comparison packet ready for `preview-report.py`, `publish-report.py`, or CI gates.

Pass `--hardware-metadata <hardware.json>`, `--git-sha <sha>`, and `--trace-file <trace.jsonl>` to `chartsearchai-eval run` when capturing publication-ready runs (`--git-sha` defaults to the active repository revision when omitted).

## 7. Scale Up to Full Comparison Sets

Once `quickstart-3` passes cleanly, scale to broader benchmark suites using the same CLI:

- `smoke-6`: 6 scenarios spanning all synthetic cohort patients (`chartsearchai-eval check smoke-6`).
- `macbook-engine-closeout-12`: 12 multi-turn and single-turn scenarios for local 64 GB laptops.
- `openrouter-qwen4-gemma4-scale-v1`: Open-weight scaling head-to-head via OpenRouter.
- `three-tier-closeout-200`: Full 34-scenario synthetic suite.

To add a new scenario or backend arm, add a scenario JSON under `scenarios/` (or register a backend in `backends.json`), add its chart snapshot under `charts/`, update your comparison set under `comparison_sets/`, and run `chartsearchai-eval verify && chartsearchai-eval check <set_id>`.
