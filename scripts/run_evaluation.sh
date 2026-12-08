#!/usr/bin/env bash
set -euo pipefail

COMPARISON_SET="${1:-smoke-6}"
REFERENCE_DATE="${REFERENCE_DATE:-2026-11-26}"
OUTPUT_DIR="${OUTPUT_DIR:-artifacts/validate}"

cd "$(dirname "$0")/.."

CLI="chartsearchai-eval"
if [[ -x ".venv/bin/chartsearchai-eval" ]]; then
  CLI=".venv/bin/chartsearchai-eval"
fi

"${CLI}" check "${COMPARISON_SET}"
"${CLI}" run "${COMPARISON_SET}" \
  --reference-date "${REFERENCE_DATE}" \
  --output-dir "${OUTPUT_DIR}" \
  "${@:2}"
