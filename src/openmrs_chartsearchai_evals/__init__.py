"""Standalone OpenMRS ChartSearchAI evaluation package."""

from __future__ import annotations

from clinical_eval_core.config import configure_defaults
from clinical_eval_core.dashboard_data import write_dashboard_data

from .defaults import (
    DEFAULT_BASE_URL,
    DEFAULT_CLINICAL_ACCOUNTS,
    DEFAULT_COMPARISON_SET,
    DEFAULT_REFERENCE_DATE,
    resolve_arm_metadata,
    resolve_data_root,
)
from .transport import (
    ChartSearchAiTransport,
    OpenMrsGlobalPropertyGuard,
    register_chartsearchai_transport,
    validate_chartsearchai_contract,
)

configure_defaults(
    project_name="openmrs-chartsearchai-evals",
    schema_prefix="clinical_eval",
    write_dashboard_hook=write_dashboard_data,
)
register_chartsearchai_transport()

__all__ = [
    "ChartSearchAiTransport",
    "DEFAULT_BASE_URL",
    "DEFAULT_CLINICAL_ACCOUNTS",
    "DEFAULT_COMPARISON_SET",
    "DEFAULT_REFERENCE_DATE",
    "OpenMrsGlobalPropertyGuard",
    "register_chartsearchai_transport",
    "resolve_arm_metadata",
    "resolve_data_root",
    "validate_chartsearchai_contract",
]
