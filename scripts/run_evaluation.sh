#!/usr/bin/env bash
set -euo pipefail

COMPARISON_SET="${1:-smoke-6}"
REFERENCE_DATE="${REFERENCE_DATE:-2026-11-26}"
OUTPUT_DIR="${OUTPUT_DIR:-artifacts/validate}"

cd "$(dirname "$0")/.."

harness-cli validate check "${COMPARISON_SET}" --data-root .
harness-cli validate run "${COMPARISON_SET}" \
  --data-root . \
  --arm-metadata arm_metadata/three-tier-closeout-200.json \
  --reference-date "${REFERENCE_DATE}" \
  --output-dir "${OUTPUT_DIR}"
