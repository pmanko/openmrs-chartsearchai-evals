"""OpenMRS ChartSearchAI REST/SSE transport and global-property lifecycle guard."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Sequence
from uuid import uuid4

import requests

from clinical_eval_core.models import Backend, ComparisonSet
from clinical_eval_core.transports import (
    ChatResult,
    TransportSpec,
    _validate_chartsearchai_contract,
    collapse_turn_stream,
    register_transport,
)

from .defaults import (
    DEFAULT_BASE_URL,
    DEFAULT_CLINICAL_ACCOUNTS,
    DEFAULT_PASSWORD,
    DEFAULT_USER,
)

_REST = "/ws/rest/v1/chartsearchai"
_RETRYABLE = frozenset({401, 429, 500, 502, 503, 504})


def _resolve_base_url(base_url: str | None = None) -> str:
    return (
        base_url
        or os.environ.get("CHARTSEARCH_BASE_URL")
        or DEFAULT_BASE_URL
    ).rstrip("/")


class ChartSearchAiTransport:
    """HTTP/SSE client targeting OpenMRS ``/ws/rest/v1/chartsearchai`` endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        user: str | None = None,
        password: str | None = None,
        location_uuid: str | None = None,
        timeout: float = 2400.0,
        min_interval_s: float | None = None,
        max_retries: int | None = None,
        retry_wait_s: float | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = _resolve_base_url(base_url)
        self.timeout = timeout
        self.min_interval_s = (
            min_interval_s
            if min_interval_s is not None
            else float(os.environ.get("VALIDATE_MIN_INTERVAL_S", "6.5"))
        )
        self.max_retries = (
            max_retries
            if max_retries is not None
            else int(os.environ.get("VALIDATE_MAX_RETRIES", "3"))
        )
        self.retry_wait_s = (
            retry_wait_s
            if retry_wait_s is not None
            else float(os.environ.get("VALIDATE_RETRY_WAIT_S", "7.0"))
        )
        self.location_uuid = (
            location_uuid
            if location_uuid is not None
            else os.environ.get("CHARTSEARCH_LOCATION_UUID")
        )
        self._location_applied = False
        self._last_call = 0.0
        self._session = session or requests.Session()
        self._session.auth = (
            user
            or os.environ.get("CHARTSEARCH_USER")
            or os.environ.get("CHARTSEARCH_ADMIN_USER", DEFAULT_USER),
            password
            or os.environ.get("CHARTSEARCH_PASSWORD")
            or os.environ.get("CHARTSEARCH_ADMIN_PASSWORD", DEFAULT_PASSWORD),
        )
        self._session.headers.update({"Content-Type": "application/json"})

    def _url(self, path: str) -> str:
        return f"{self.base_url}{_REST}{path}"

    def _ensure_session_location(self) -> None:
        if not self.location_uuid or self._location_applied:
            return
        attempt = 0
        while True:
            resp = self._session.post(
                f"{self.base_url}/ws/rest/v1/session",
                json={"location": self.location_uuid},
                timeout=self.timeout,
            )
            if resp.status_code in _RETRYABLE and attempt < self.max_retries:
                attempt += 1
                time.sleep(self.retry_wait_s)
                continue
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"session location({self.location_uuid!r}) failed [{resp.status_code}]: {resp.text[:300]}"
                )
            self._location_applied = True
            return

    def new_session(self, patient: str, provider: str | None = None) -> str:
        """Close any active conversation for this patient and open a fresh session."""
        self._ensure_session_location()
        body: dict[str, str] = {"patient": patient}
        if provider:
            body["provider"] = provider
        attempt = 0
        while True:
            resp = self._session.post(
                self._url("/chat/new"), json=body, timeout=self.timeout
            )
            if resp.status_code in _RETRYABLE and attempt < self.max_retries:
                attempt += 1
                time.sleep(self.retry_wait_s)
                continue
            if resp.status_code != 200:
                raise RuntimeError(
                    f"new_session({patient!r}) failed [{resp.status_code}]: {resp.text[:300]}"
                )
            return resp.json().get("session")

    def _throttle(self) -> None:
        if self.min_interval_s > 0:
            wait = self.min_interval_s - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)

    @staticmethod
    def _consume_sse_response(
        resp: Any, start_ns: int
    ) -> tuple[str, list[tuple[str, float]]]:
        """Incrementally read named SSE lines and capture per-event monotonic timings."""
        event_timings: list[tuple[str, float]] = []
        if hasattr(resp, "iter_lines"):
            lines: list[str] = []
            current_event = ""
            event_stamped = False
            try:
                line_iter = resp.iter_lines(chunk_size=1, decode_unicode=False)
            except TypeError:
                line_iter = resp.iter_lines(decode_unicode=False)
            for raw_line in line_iter:
                line = (
                    raw_line.decode("utf-8", errors="replace")
                    if isinstance(raw_line, (bytes, bytearray))
                    else str(raw_line)
                )
                lines.append(line)
                if not line:
                    current_event = ""
                    event_stamped = False
                elif line.startswith("event:"):
                    current_event = line.split(":", 1)[1].strip()
                    event_stamped = False
                elif line.startswith("data:") and current_event and not event_stamped:
                    elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                    event_timings.append((current_event, elapsed_ms))
                    event_stamped = True
            return "\n".join(lines), event_timings

        raw_bytes = getattr(resp, "content", b"")
        raw_text = (
            raw_bytes.decode("utf-8", errors="replace")
            if isinstance(raw_bytes, (bytes, bytearray))
            else str(raw_bytes or getattr(resp, "text", ""))
        )
        elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
        current_event = ""
        for line in raw_text.splitlines():
            if line.startswith("event:"):
                current_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and current_event:
                event_timings.append((current_event, elapsed_ms))
                current_event = ""
        return raw_text, event_timings

    def chat(
        self,
        patient: str,
        session: str | None,
        question: str,
        *,
        profile: str | None = None,
        provider: str | None = None,
        request_id: str | None = None,
    ) -> ChatResult:
        """Stream one chat turn via ``POST /chat/stream`` and collapse the SSE response."""
        self._ensure_session_location()
        request_id = request_id or str(uuid4())
        body: dict[str, str] = {
            "patient": patient,
            "question": question,
            "requestId": request_id,
        }
        if session:
            body["session"] = session
        if profile:
            body["profile"] = profile
        if provider:
            body["provider"] = provider

        attempt = 0
        while True:
            self._throttle()
            start = time.monotonic()
            start_ns = time.perf_counter_ns()
            try:
                resp = self._session.post(
                    self._url("/chat/stream"),
                    json=body,
                    timeout=self.timeout,
                    headers={"Accept": "text/event-stream"},
                    stream=True,
                )
                if resp.status_code == 200:
                    raw_text, event_timings = self._consume_sse_response(resp, start_ns)
                else:
                    raw_text = getattr(resp, "text", "") or ""
                    event_timings = []
            except requests.RequestException:
                self._last_call = time.monotonic()
                if attempt < self.max_retries:
                    attempt += 1
                    time.sleep(self.retry_wait_s)
                    continue
                raise
            latency_ms = int((time.monotonic() - start) * 1000)
            self._last_call = time.monotonic()
            if resp.status_code in _RETRYABLE and attempt < self.max_retries:
                attempt += 1
                time.sleep(self.retry_wait_s)
                continue
            if resp.status_code != 200:
                return ChatResult(
                    status=resp.status_code,
                    envelope=None,
                    latency_ms=latency_ms,
                    raw_text=raw_text,
                )
            return ChatResult(
                status=200,
                envelope=collapse_turn_stream(
                    raw_text,
                    event_timings=event_timings,
                    total_latency_ms=latency_ms,
                ),
                latency_ms=latency_ms,
                raw_text="",
            )

    def get_patient_profile(self, patient: str) -> dict[str, Any]:
        """Fetch basic OpenMRS demographics/vitals metadata when reachable."""
        base = f"{self.base_url}/ws"

        def _get(path: str) -> Any:
            try:
                resp = self._session.get(base + path, timeout=self.timeout)
                return resp.json() if resp.ok else None
            except Exception:
                return None

        out: dict[str, Any] = {}
        demo = _get(
            f"/rest/v1/patient/{patient}?v=custom:(identifiers:(identifier,"
            "identifierType:(name)),person:(display,gender,age,birthdate))"
        )
        if isinstance(demo, dict):
            person = demo.get("person") or {}
            out["display"] = person.get("display")
            out["gender"] = person.get("gender")
            out["age"] = person.get("age")
            out["birthdate"] = (person.get("birthdate") or "")[:10] or None
            ids = [
                {"id": i.get("identifier"), "type": (i.get("identifierType") or {}).get("name")}
                for i in (demo.get("identifiers") or [])
                if i.get("identifier")
            ]
            if ids:
                out["identifiers"] = ids
                out["identifier"] = ids[0]["id"]

        meds = _get(f"/fhir2/R4/MedicationRequest?patient={patient}")
        if isinstance(meds, dict):
            names = []
            for entry in meds.get("entry") or []:
                res = entry.get("resource") or {}
                if res.get("status") == "active":
                    name = (res.get("medicationReference") or {}).get("display") or (
                        res.get("medicationCodeableConcept") or {}
                    ).get("text")
                    if name:
                        names.append(name)
            if names:
                out["medications"] = sorted(set(names))

        enc = _get(f"/rest/v1/encounter?patient={patient}&limit=1&totalCount=true")
        if isinstance(enc, dict) and enc.get("totalCount") is not None:
            out["encounter_count"] = enc["totalCount"]
        return out


class OpenMrsGlobalPropertyGuard:
    """Temporarily set OpenMRS ChartSearchAI global properties and restore them on exit."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        user: str | None = None,
        password: str | None = None,
        reference_date: str | None = None,
        rate_limit_per_minute: str | None = None,
        ensure_hub_models: Sequence[str] = (),
        ensure_providers: Sequence[str] = (),
        session: requests.Session | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = _resolve_base_url(base_url)
        self.updates: dict[str, str] = {}
        if reference_date is not None:
            self.updates["chartsearchai.referenceDate"] = str(reference_date)
        if rate_limit_per_minute is not None:
            self.updates["chartsearchai.rateLimitPerMinute"] = str(rate_limit_per_minute)
        self.ensure_hub_models = tuple(
            dict.fromkeys(str(m).strip() for m in ensure_hub_models if str(m).strip())
        )
        self.ensure_providers = tuple(
            dict.fromkeys(str(p).strip() for p in ensure_providers if str(p).strip())
        )
        self.timeout = timeout
        self._session = session or requests.Session()
        self._session.auth = (
            user
            or os.environ.get("CHARTSEARCH_USER")
            or os.environ.get("CHARTSEARCH_ADMIN_USER", DEFAULT_USER),
            password
            or os.environ.get("CHARTSEARCH_PASSWORD")
            or os.environ.get("CHARTSEARCH_ADMIN_PASSWORD", DEFAULT_PASSWORD),
        )
        self._session.headers.update({"Content-Type": "application/json"})
        self._prior: list[dict[str, Any]] = []

    def _clear_cookies(self) -> None:
        cookies = getattr(self._session, "cookies", None)
        if cookies is not None:
            cookies.clear()

    def _lookup_property(self, prop_name: str) -> dict[str, Any] | None:
        resp = self._session.get(
            f"{self.base_url}/ws/rest/v1/systemsetting",
            params={"q": prop_name, "v": "full"},
            timeout=self.timeout,
        )
        if resp.status_code == 401:
            self._clear_cookies()
            resp = self._session.get(
                f"{self.base_url}/ws/rest/v1/systemsetting",
                params={"q": prop_name, "v": "full"},
                timeout=self.timeout,
            )
        if not resp.ok:
            raise RuntimeError(
                f"Failed to query OpenMRS systemsetting {prop_name!r} [{resp.status_code}]: {resp.text[:300]}"
            )
        results = (resp.json() or {}).get("results") or []
        for item in results:
            if isinstance(item, dict) and item.get("property") == prop_name:
                return item
        return None

    def _set_property(self, prop_name: str, uuid: str | None, value: str) -> str | None:
        url = (
            f"{self.base_url}/ws/rest/v1/systemsetting/{uuid}"
            if uuid
            else f"{self.base_url}/ws/rest/v1/systemsetting"
        )
        payload = {"value": value} if uuid else {"property": prop_name, "value": value}
        resp = self._session.post(url, json=payload, timeout=self.timeout)
        if resp.status_code == 401:
            self._clear_cookies()
            resp = self._session.post(url, json=payload, timeout=self.timeout)
        if not resp.ok:
            raise RuntimeError(
                f"Failed to set OpenMRS systemsetting {prop_name!r} [{resp.status_code}]: {resp.text[:300]}"
            )
        data = resp.json() if resp.text else {}
        return data.get("uuid") if isinstance(data, dict) else uuid

    def _apply_property(self, prop_name: str, new_val: str) -> None:
        existing = self._lookup_property(prop_name)
        if existing is not None:
            uuid = existing.get("uuid")
            old_val = "" if existing.get("value") is None else str(existing.get("value"))
            self._prior.append(
                {"property": prop_name, "existed": True, "uuid": uuid, "value": old_val}
            )
            self._set_property(prop_name, uuid, new_val)
        else:
            created_uuid = self._set_property(prop_name, None, new_val)
            self._prior.append(
                {"property": prop_name, "existed": False, "uuid": created_uuid, "value": ""}
            )

    def __enter__(self) -> "OpenMrsGlobalPropertyGuard":
        self._prior = []
        for prop_name, new_val in self.updates.items():
            self._apply_property(prop_name, new_val)

        if self.ensure_providers:
            existing_prov = self._lookup_property("chartsearchai.providers.enabled")
            raw_prov = (existing_prov or {}).get("value") or ""
            current_prov = [p.strip() for p in str(raw_prov).split(",") if p.strip()]
            missing_prov = [p for p in self.ensure_providers if p not in current_prov]
            if missing_prov:
                self._apply_property(
                    "chartsearchai.providers.enabled",
                    ",".join([*current_prov, *missing_prov]),
                )

        if self.ensure_hub_models:
            existing_presets = self._lookup_property("chartsearchai.hub.presets")
            raw_presets = (existing_presets or {}).get("value") or ""
            try:
                parsed_presets = json.loads(raw_presets) if str(raw_presets).strip() else []
            except json.JSONDecodeError:
                parsed_presets = []
            if not isinstance(parsed_presets, list):
                parsed_presets = []
            known_ids = {
                str(entry.get("id")).strip()
                for entry in parsed_presets
                if isinstance(entry, dict) and entry.get("id")
            }
            added = False
            for idx, model_id in enumerate(self.ensure_hub_models):
                if model_id in known_ids:
                    continue
                parsed_presets.append(
                    {
                        "id": model_id,
                        "label": model_id,
                        "description": f"Temporary evaluation preset for {model_id}.",
                        "default": False,
                        "selection_priority": 100 + len(parsed_presets) + idx,
                        "model": model_id,
                        "execution": {
                            "mode": "quick",
                            "preset_id": model_id,
                            "checks": {
                                "temporal": "enforce",
                                "confidence": "findings",
                                "drug_safety": True,
                            },
                        },
                    }
                )
                known_ids.add(model_id)
                added = True
            if added:
                self._apply_property(
                    "chartsearchai.hub.presets",
                    json.dumps(parsed_presets, separators=(",", ":")),
                )
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._clear_cookies()
        errors: list[str] = []
        for item in reversed(self._prior):
            try:
                if item["existed"] and item.get("uuid"):
                    self._set_property(item["property"], item["uuid"], item["value"])
                elif not item["existed"] and item.get("uuid"):
                    resp = self._session.delete(
                        f"{self.base_url}/ws/rest/v1/systemsetting/{item['uuid']}",
                        params={"purge": "true"},
                        timeout=self.timeout,
                    )
                    if resp.status_code == 401:
                        self._clear_cookies()
                        resp = self._session.delete(
                            f"{self.base_url}/ws/rest/v1/systemsetting/{item['uuid']}",
                            params={"purge": "true"},
                            timeout=self.timeout,
                        )
                    if resp.status_code >= 400:
                        errors.append(f"{item['property']}: HTTP {resp.status_code}")
            except Exception as restore_exc:  # pragma: no cover - defensive restore tracking
                errors.append(f"{item['property']}: {restore_exc}")
        if errors and exc is None:
            raise RuntimeError("Failed to restore OpenMRS global properties: " + "; ".join(errors))


def validate_chartsearchai_contract(
    comparison: ComparisonSet, backends: list[Backend]
) -> None:
    """Validate ChartSearchAI comparison-set backend definitions."""
    _validate_chartsearchai_contract(comparison, backends)


def register_chartsearchai_transport() -> None:
    """Register the OpenMRS ChartSearchAI transport in `clinical_eval_core`."""
    register_transport(
        TransportSpec(
            name="chartsearchai",
            factory=ChartSearchAiTransport,
            validate_contract=validate_chartsearchai_contract,
            default_accounts=DEFAULT_CLINICAL_ACCOUNTS,
        )
    )
