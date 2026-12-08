"""ChartSearchAI-specific evaluation defaults and bundled fixture resolvers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "http://localhost:8889/openmrs"
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "Admin123"
DEFAULT_REFERENCE_DATE = "2026-11-26"
DEFAULT_COMPARISON_SET = "smoke-6"
DEFAULT_OUTPUT_DIR = "artifacts/validate"
DEFAULT_CONCURRENCY_OUTPUT_DIR = "artifacts/concurrency"
DEFAULT_DATASET_ID = "openmrs-synthetic-chartsearchai-cohort"
DEFAULT_DATASET_VERSION = "demo-data-5945-2026-11-26"
DEFAULT_SCHEMA_MAPPING_VERSION = "openmrs-3.x-querystore@v1"

DEFAULT_CLINICAL_ACCOUNTS: tuple[tuple[str, str], ...] = (
    ("eval-doctor", "Admin123"),
    ("eval-nurse", "Admin123"),
    ("eval-pharmacy", "Admin123"),
    ("eval-clinical-officer", "Admin123"),
    ("eval-counsellor", "Admin123"),
    ("eval-records", "Admin123"),
    ("eval-peer", "Admin123"),
    ("admin", "Admin123"),
)


def _looks_like_pack_root(path: Path) -> bool:
    return (
        (path / "comparison_sets").is_dir()
        and (path / "scenarios").is_dir()
        and (path / "backends.json").is_file()
    )


def resolve_data_root(explicit: str | Path | None = None) -> Path:
    """Resolve the ChartSearchAI comparison/scenario pack root directory."""
    if explicit is not None:
        return Path(explicit).resolve()
    repo_root = Path(__file__).resolve().parents[2]
    if _looks_like_pack_root(repo_root):
        return repo_root
    return Path.cwd().resolve()


def resolve_arm_metadata(
    data_root: Path,
    comparison_set_id: str,
    explicit: str | Path | None = None,
) -> dict[str, dict[str, Any]] | None:
    """Resolve arm card metadata for a comparison set."""
    if explicit is not None:
        return json.loads(Path(explicit).read_text(encoding="utf-8"))
    per_set = data_root / "arm_metadata" / f"{comparison_set_id}.json"
    if per_set.is_file():
        return json.loads(per_set.read_text(encoding="utf-8"))
    fallback = data_root / "arm_metadata" / "three-tier-closeout-200.json"
    if fallback.is_file():
        return json.loads(fallback.read_text(encoding="utf-8"))
    return None
