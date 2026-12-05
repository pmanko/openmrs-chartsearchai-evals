# Exported QueryStore Chart Snapshots

Committed synthetic chart JSON snapshots live in this directory for offline blinded LLM
judging (`harness-cli validate judge --blind`). Refresh snapshots from a running local
OpenMRS QueryStore instance using `openmrs-ai-export-chart --patient <uuid> --out charts/<slug>.json`.
