#!/usr/bin/env bash
set -euo pipefail

COMPARISON_SET="${1:-smoke-6}"
REFERENCE_DATE="${REFERENCE_DATE:-2026-11-26}"
OUTPUT_DIR="${OUTPUT_DIR:-artifacts/validate}"

cd "$(dirname "$0")/.."

DEFAULT_ARM_META="arm_metadata/three-tier-closeout-200.json"
if [[ -f "arm_metadata/${COMPARISON_SET}.json" ]]; then
  DEFAULT_ARM_META="arm_metadata/${COMPARISON_SET}.json"
fi
ARM_METADATA="${ARM_METADATA:-${DEFAULT_ARM_META}}"

harness-cli validate check "${COMPARISON_SET}" --data-root .
harness-cli validate run "${COMPARISON_SET}" \
  --data-root . \
  --arm-metadata "${ARM_METADATA}" \
  --reference-date "${REFERENCE_DATE}" \
  --output-dir "${OUTPUT_DIR}"
