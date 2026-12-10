"""Preflight readiness diagnostics (`chartsearchai-eval doctor`) for OpenMRS + AI Engine."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests

from .defaults import DEFAULT_PASSWORD, DEFAULT_USER
from .transport import _resolve_base_url


def _lookup_setting(
    session: requests.Session, base_url: str, prop_name: str, *, timeout: float
) -> str | None:
    resp = session.get(
        f"{base_url}/ws/rest/v1/systemsetting",
        params={"q": prop_name, "v": "full"},
        timeout=timeout,
    )
    if not resp.ok:
        return None
    for item in (resp.json() or {}).get("results") or []:
        if isinstance(item, dict) and item.get("property") == prop_name:
            val = item.get("value")
            return None if val is None else str(val)
    return None


def inspect_openmrs_readiness(
    *,
    data_root: Path,
    base_url: str | None = None,
    user: str | None = None,
    password: str | None = None,
    session: requests.Session | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Check OpenMRS session auth, ChartSearchAI settings, and synthetic cohort patients."""
    resolved_url = _resolve_base_url(base_url)
    sess = session or requests.Session()
    sess.auth = (
        user
        or os.environ.get("CHARTSEARCH_USER")
        or os.environ.get("CHARTSEARCH_ADMIN_USER", DEFAULT_USER),
        password
        or os.environ.get("CHARTSEARCH_PASSWORD")
        or os.environ.get("CHARTSEARCH_ADMIN_PASSWORD", DEFAULT_PASSWORD),
    )

    report: dict[str, Any] = {
        "base_url": resolved_url,
        "session_authenticated": False,
        "global_properties": {},
        "hub_preset_ids": [],
        "patients": {},
        "missing_patient_uuids": [],
        "hub_anchor_hint": (
            "Set OPENMRS_AI_REFERENCE_DATE=2026-11-26 on openmrs-ai-engine when running historical "
            "synthetic suites anchored at 2026-11-26."
        ),
        "ready": False,
    }

    try:
        s_resp = sess.get(f"{resolved_url}/ws/rest/v1/session", timeout=timeout)
        s_json = s_resp.json() if s_resp.ok else {}
        report["session_authenticated"] = bool(s_json.get("authenticated") is True)
        if not s_resp.ok:
            report["session_error"] = f"HTTP {s_resp.status_code}"
    except Exception as exc:
        report["session_error"] = f"{type(exc).__name__}: {exc}"
        return report

    if not report["session_authenticated"]:
        return report

    for prop in (
        "chartsearchai.providers.enabled",
        "chartsearchai.providers.default",
        "chartsearchai.hub.endpointUrl",
        "chartsearchai.hub.presets",
        "chartsearchai.referenceDate",
    ):
        report["global_properties"][prop] = _lookup_setting(
            sess, resolved_url, prop, timeout=timeout
        )

    raw_presets = report["global_properties"].get("chartsearchai.hub.presets") or ""
    try:
        parsed_presets = json.loads(raw_presets) if raw_presets.strip() else []
    except json.JSONDecodeError:
        parsed_presets = []
    if isinstance(parsed_presets, list):
        report["hub_preset_ids"] = [
            str(entry.get("id"))
            for entry in parsed_presets
            if isinstance(entry, dict) and entry.get("id")
        ]

    manifest_path = data_root / "datasets" / "synthetic_cohort_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for cohort_name, group in (manifest.get("cohorts") or {}).items():
        for pat in group.get("patients") or []:
            uuid = str(pat["uuid"])
            present = False
            try:
                p_resp = sess.get(f"{resolved_url}/ws/rest/v1/patient/{uuid}", timeout=timeout)
                present = p_resp.status_code == 200
            except Exception:
                present = False
            report["patients"][uuid] = {
                "name": pat.get("name"),
                "cohort": cohort_name,
                "present": present,
            }
            if not present:
                report["missing_patient_uuids"].append(uuid)

    # Probe QueryStore projection availability for the first present patient if possible
    for uuid, info in report["patients"].items():
        if not info["present"]:
            continue
        try:
            q_resp = sess.get(
                f"{resolved_url}/ws/rest/v1/querystore/patientrecord",
                params={"patient": uuid, "limit": 1},
                timeout=timeout,
            )
            if q_resp.ok:
                q_json = q_resp.json() or {}
                report["querystore_sample"] = {
                    "patient_uuid": uuid,
                    "total_count": q_json.get("totalCount"),
                    "projection_complete": q_json.get("projectionComplete"),
                }
            else:
                report["querystore_sample"] = {
                    "patient_uuid": uuid,
                    "http_status": q_resp.status_code,
                }
        except Exception as exc:
            report["querystore_sample"] = {
                "patient_uuid": uuid,
                "error": f"{type(exc).__name__}: {exc}",
            }
        break

    providers_raw = str(
        report["global_properties"].get("chartsearchai.providers.enabled") or ""
    )
    has_provider = bool(providers_raw.strip())
    report["ready"] = (
        report["session_authenticated"]
        and has_provider
        and not report["missing_patient_uuids"]
    )
    return report
