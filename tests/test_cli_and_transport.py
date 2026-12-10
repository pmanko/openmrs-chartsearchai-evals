"""Tests for the standalone `chartsearchai-eval` CLI and OpenMRS transport."""

from __future__ import annotations

from argparse import Namespace
import json
from pathlib import Path
from typing import Any

import pytest

from clinical_eval_core import judge_prep
from clinical_eval_core.transports import get_transport_spec
from openmrs_chartsearchai_evals.cli import main
from openmrs_chartsearchai_evals.transport import (
    ChartSearchAiTransport,
    OpenMrsGlobalPropertyGuard,
)


class _FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        json_data: Any = None,
        text: str = "",
        lines: list[bytes | str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self._lines = lines
        self.ok = 200 <= status_code < 300

    def json(self) -> Any:
        return self._json_data

    def iter_lines(self, chunk_size: int = 1, decode_unicode: bool = False):
        for line in self._lines or ():
            if decode_unicode and isinstance(line, bytes):
                yield line.decode("utf-8")
            else:
                yield line


class _FakeCookieJar:
    def __init__(self) -> None:
        self.values: dict[str, str] = {"JSESSIONID": "stale"}
        self.clear_count = 0

    def clear(self) -> None:
        self.clear_count += 1
        self.values.clear()


class _FakeSession:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.auth = None
        self.headers: dict[str, str] = {}
        self.cookies = _FakeCookieJar()
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append((method, url, kwargs))
        return self._handler(method, url, kwargs)

    def get(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self.request("POST", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self.request("DELETE", url, **kwargs)


def test_chartsearchai_transport_registered_and_check_all_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    spec = get_transport_spec("chartsearchai")
    assert spec is not None and spec.factory is ChartSearchAiTransport

    rc = main(["check", "--all"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "check smoke-6: chartsearchai transport" in out
    assert "check three-tier-closeout-200: chartsearchai transport" in out


def test_transport_sse_collapse_and_transient_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("openmrs_chartsearchai_evals.transport.time.sleep", lambda _s: None)
    chat_attempts = 0

    def _handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResponse:
        nonlocal chat_attempts
        if url.endswith("/ws/rest/v1/chartsearchai/chat/new"):
            assert kwargs["json"] == {"patient": "pat-1", "provider": "hub"}
            return _FakeResponse(status_code=200, json_data={"session": "sess-123"})
        if url.endswith("/ws/rest/v1/chartsearchai/chat/stream"):
            chat_attempts += 1
            if chat_attempts == 1:
                return _FakeResponse(status_code=429, text="rate limited")
            return _FakeResponse(
                status_code=200,
                lines=[
                    b"event: answer_delta",
                    b'data: {"text":"Hemoglobin 11.2 g/dL [1]."}',
                    b"",
                    b"event: answer_done",
                    b'data: {"session":"sess-123","answer":"Hemoglobin 11.2 g/dL [1].","references":[{"index":1,"resourceType":"Observation","resourceUuid":"obs-1"}],"blocks":[]}',
                    b"",
                    b"event: turn_done",
                    b'data: {"session":"sess-123"}',
                    b"",
                ],
            )
        raise AssertionError(f"unexpected {method} {url}")

    transport = ChartSearchAiTransport(
        base_url="http://localhost:8889/openmrs",
        min_interval_s=0.0,
        retry_wait_s=0.0,
        session=_FakeSession(_handler),  # type: ignore[arg-type]
    )
    sess = transport.new_session("pat-1", provider="hub")
    assert sess == "sess-123"

    res = transport.chat("pat-1", sess, "Latest hemoglobin?", profile="gemma-4-12b", provider="hub")
    assert chat_attempts == 2
    assert res.status == 200
    assert res.envelope is not None
    assert "11.2 g/dL" in res.envelope["answer"]
    assert res.envelope["stream_timings"]["answer_delta_count"] == 1


def test_global_property_guard_restores_on_exception() -> None:
    store: dict[str, dict[str, Any]] = {
        "chartsearchai.referenceDate": {"uuid": "gp-ref", "property": "chartsearchai.referenceDate", "value": ""},
        "chartsearchai.rateLimitPerMinute": {"uuid": "gp-rate", "property": "chartsearchai.rateLimitPerMinute", "value": "10"},
    }

    def _handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResponse:
        if method == "GET" and url.endswith("/ws/rest/v1/systemsetting"):
            q = (kwargs.get("params") or {}).get("q")
            matches = [v for k, v in store.items() if k == q]
            return _FakeResponse(status_code=200, json_data={"results": matches})
        if method == "POST" and "/ws/rest/v1/systemsetting/" in url:
            uuid = url.rsplit("/", 1)[-1]
            for item in store.values():
                if item["uuid"] == uuid:
                    item["value"] = kwargs["json"]["value"]
                    return _FakeResponse(status_code=200, json_data=item)
        raise AssertionError(f"unexpected {method} {url}")

    sess = _FakeSession(_handler)
    with pytest.raises(RuntimeError, match="boom"):
        with OpenMrsGlobalPropertyGuard(
            base_url="http://localhost:8889/openmrs",
            reference_date="2026-11-26",
            rate_limit_per_minute="600",
            session=sess,  # type: ignore[arg-type]
        ):
            assert store["chartsearchai.referenceDate"]["value"] == "2026-11-26"
            assert store["chartsearchai.rateLimitPerMinute"]["value"] == "600"
            raise RuntimeError("boom")

    assert store["chartsearchai.referenceDate"]["value"] == ""
    assert store["chartsearchai.rateLimitPerMinute"]["value"] == "10"


def test_cli_offline_end_to_end_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pack_root = Path(__file__).resolve().parents[1]
    data_root = tmp_path / "pack"
    (data_root / "comparison_sets").mkdir(parents=True)
    (data_root / "scenarios").mkdir(parents=True)
    (data_root / "charts").mkdir(parents=True)
    (data_root / "arm_metadata").mkdir(parents=True)

    scen_id = "d631-ckd-art-switch"
    scen_data = json.loads((pack_root / "scenarios" / f"{scen_id}.json").read_text(encoding="utf-8"))
    (data_root / "scenarios" / f"{scen_id}.json").write_text(json.dumps(scen_data), encoding="utf-8")
    (data_root / "charts" / "edda-kesho.json").write_text(
        (pack_root / "charts" / "edda-kesho.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (data_root / "backends.json").write_text((pack_root / "backends.json").read_text(encoding="utf-8"), encoding="utf-8")
    (data_root / "arm_metadata" / "three-tier-closeout-200.json").write_text(
        (pack_root / "arm_metadata" / "three-tier-closeout-200.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (data_root / "comparison_sets" / "mini.json").write_text(
        json.dumps(
            {
                "id": "mini",
                "transport": "chartsearchai",
                "scenario_ids": [scen_id],
                "backend_ids": ["mac-engine-qwen4-35b", "mac-engine-gemma4-12b"],
            }
        ),
        encoding="utf-8",
    )

    class _FakeChartTransport:
        def __init__(self, **kwargs: Any) -> None:
            self.calls = 0

        def new_session(self, patient: str, provider: str | None = None) -> str:
            return f"sess-{patient}"

        def chat(
            self,
            patient: str,
            session: str | None,
            question: str,
            *,
            profile: str | None = None,
            provider: str | None = None,
            request_id: str | None = None,
        ) -> Any:
            from clinical_eval_core.transports import ChatResult

            self.calls += 1
            return ChatResult(
                status=200,
                envelope={
                    "session": session,
                    "answer": (
                        "Switched from tenofovir (TDF) to tenofovir alafenamide (TAF) due to "
                        "elevated creatinine and declining eGFR [1]."
                    ),
                    "references": [
                        {
                            "index": 1,
                            "resourceType": "Observation",
                            "resourceUuid": scen_data["turns"][0].get("checks", {}).get("gold_uuids", ["obs-1"])[0]
                            if isinstance(scen_data["turns"][0].get("checks"), dict)
                            else "obs-1",
                        }
                    ],
                    "blocks": [],
                },
                latency_ms=35,
            )

    monkeypatch.setattr("openmrs_chartsearchai_evals.cli.ChartSearchAiTransport", _FakeChartTransport)
    hw_path = tmp_path / "hardware.json"
    hw_path.write_text(json.dumps({"chip": "Apple M3 Ultra", "memory_gb": 64}), encoding="utf-8")
    out_dir = tmp_path / "runs"
    rc = main(
        [
            "run",
            "mini",
            "--data-root",
            str(data_root),
            "--output-dir",
            str(out_dir),
            "--hardware-metadata",
            str(hw_path),
        ]
    )
    assert rc == 0

    run_dir = next(out_dir.iterdir())
    assert (run_dir / "results.jsonl").is_file()
    report_blob = json.loads((run_dir / "report-data.json").read_text(encoding="utf-8"))
    summary_blob = json.loads((run_dir / "run-summary.json").read_text(encoding="utf-8"))
    dash_blob = json.loads((run_dir / "dashboard-data.json").read_text(encoding="utf-8"))
    assert report_blob["schema"] == "clinical_eval.report.v2"
    assert summary_blob["schema"] == "clinical_eval.summary.v2"
    assert dash_blob["schema"] == "clinical_eval.dashboard.v2"
    assert summary_blob["reference_date"] == "2026-11-26"
    assert summary_blob["hardware"] == {"chip": "Apple M3 Ultra", "memory_gb": 64}
    assert any((run_dir / "dashboard-details").glob("*.json"))

    # Verify frozen charts work with clinical_eval_core.judge_prep --blind offline.
    judge_prep.main([str(run_dir), "--blind"])
    assert (run_dir / "judge-cells.jsonl").is_file()
    assert any((run_dir / "judge-bundles").glob("*.jsonl"))

    rc_rep = main(["report", "--run-dir", str(run_dir)])
    assert rc_rep == 0
    assert (run_dir / "dashboard-data.json").is_file()


def test_global_property_guard_ensures_missing_hub_presets_and_restores() -> None:
    store: dict[str, dict[str, Any]] = {
        "chartsearchai.referenceDate": {"uuid": "gp-ref", "property": "chartsearchai.referenceDate", "value": ""},
        "chartsearchai.rateLimitPerMinute": {"uuid": "gp-rate", "property": "chartsearchai.rateLimitPerMinute", "value": "10"},
        "chartsearchai.providers.enabled": {"uuid": "gp-prov", "property": "chartsearchai.providers.enabled", "value": "bundled"},
        "chartsearchai.hub.presets": {
            "uuid": "gp-presets",
            "property": "chartsearchai.hub.presets",
            "value": json.dumps([{"id": "gemma-4-12b", "model": "gemma-4-12b", "execution": {"mode": "quick"}}]),
        },
    }
    prior_presets = store["chartsearchai.hub.presets"]["value"]

    def _handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResponse:
        if method == "GET" and url.endswith("/ws/rest/v1/systemsetting"):
            q = (kwargs.get("params") or {}).get("q")
            matches = [v for k, v in store.items() if k == q]
            return _FakeResponse(status_code=200, json_data={"results": matches})
        if method == "POST" and "/ws/rest/v1/systemsetting/" in url:
            uuid = url.rsplit("/", 1)[-1]
            for item in store.values():
                if item["uuid"] == uuid:
                    item["value"] = kwargs["json"]["value"]
                    return _FakeResponse(status_code=200, json_data=item)
        raise AssertionError(f"unexpected {method} {url}")

    sess = _FakeSession(_handler)
    with OpenMrsGlobalPropertyGuard(
        base_url="http://localhost:8889/openmrs",
        reference_date="2026-11-26",
        rate_limit_per_minute="600",
        ensure_hub_models=("gemma-4-12b", "qwen-4-35b"),
        ensure_providers=("hub",),
        session=sess,  # type: ignore[arg-type]
    ):
        assert store["chartsearchai.providers.enabled"]["value"] == "bundled,hub"
        presets_now = json.loads(store["chartsearchai.hub.presets"]["value"])
        assert [p["id"] for p in presets_now] == ["gemma-4-12b", "qwen-4-35b"]

    assert store["chartsearchai.providers.enabled"]["value"] == "bundled"
    assert store["chartsearchai.hub.presets"]["value"] == prior_presets


def test_check_override_backends_and_doctor(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["check", "quickstart-3", "--backends", "api-engine-gemma4-26b", "--scenarios", "am-cd4-history"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "check quickstart-3: chartsearchai transport, 1 arms, 1 scenarios" in out

    from openmrs_chartsearchai_evals.doctor import inspect_openmrs_readiness

    monkeypatch.setattr(
        "openmrs_chartsearchai_evals.cli.inspect_openmrs_readiness",
        lambda **kwargs: {
            "base_url": "http://localhost:8889/openmrs",
            "session_authenticated": True,
            "global_properties": {"chartsearchai.providers.enabled": "hub"},
            "hub_preset_ids": ["gemma-4-12b", "gemma-4-e4b"],
            "patients": {"p1": {"name": "Aloice Mukangu", "cohort": "canonical_hiv_demo", "present": True}},
            "missing_patient_uuids": [],
            "ready": True,
        },
    )
    rc_doc = main(["doctor", "--json"])
    doc_payload = json.loads(capsys.readouterr().out)
    assert rc_doc == 0
    assert doc_payload["ready"] is True

    def _doctor_handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResponse:
        if url.endswith("/ws/rest/v1/session"):
            return _FakeResponse(status_code=200, json_data={"authenticated": True})
        if url.endswith("/ws/rest/v1/systemsetting"):
            q = (kwargs.get("params") or {}).get("q")
            if q == "chartsearchai.providers.enabled":
                return _FakeResponse(status_code=200, json_data={"results": [{"property": q, "value": "hub"}]})
            return _FakeResponse(status_code=200, json_data={"results": []})
        if "/ws/rest/v1/patient/" in url:
            return _FakeResponse(status_code=200, json_data={"uuid": "p"})
        if url.endswith("/ws/rest/v1/querystore/patientrecord"):
            return _FakeResponse(status_code=200, json_data={"totalCount": 42, "projectionComplete": True})
        raise AssertionError(f"unexpected {method} {url}")

    live_diag = inspect_openmrs_readiness(
        data_root=Path(__file__).resolve().parents[1],
        session=_FakeSession(_doctor_handler),  # type: ignore[arg-type]
    )
    assert live_diag["ready"] is True
    assert live_diag["querystore_sample"]["total_count"] == 42
    assert "OPENMRS_AI_REFERENCE_DATE=2026-11-26" in live_diag["hub_anchor_hint"]


def test_global_property_guard_clears_stale_cookies_and_retries_on_401() -> None:
    store: dict[str, dict[str, Any]] = {
        "chartsearchai.referenceDate": {"uuid": "gp-ref", "property": "chartsearchai.referenceDate", "value": ""},
        "chartsearchai.rateLimitPerMinute": {"uuid": "gp-rate", "property": "chartsearchai.rateLimitPerMinute", "value": "10"},
    }
    post_attempts = 0
    sess: _FakeSession

    def _handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResponse:
        nonlocal post_attempts
        if method == "GET" and url.endswith("/ws/rest/v1/systemsetting"):
            q = (kwargs.get("params") or {}).get("q")
            return _FakeResponse(status_code=200, json_data={"results": [v for k, v in store.items() if k == q]})
        if method == "POST" and "/ws/rest/v1/systemsetting/" in url:
            post_attempts += 1
            if sess.cookies.values:
                return _FakeResponse(status_code=401, text="HTTP Status 401")
            uuid = url.rsplit("/", 1)[-1]
            for item in store.values():
                if item["uuid"] == uuid:
                    item["value"] = kwargs["json"]["value"]
                    return _FakeResponse(status_code=200, json_data=item)
        raise AssertionError(f"unexpected {method} {url}")

    sess = _FakeSession(_handler)
    with OpenMrsGlobalPropertyGuard(
        base_url="http://localhost:8889/openmrs",
        reference_date="2026-11-26",
        rate_limit_per_minute="600",
        session=sess,  # type: ignore[arg-type]
    ):
        assert store["chartsearchai.rateLimitPerMinute"]["value"] == "600"
        sess.cookies.values["JSESSIONID"] = "expired-after-30m"

    assert sess.cookies.clear_count >= 2
    assert store["chartsearchai.rateLimitPerMinute"]["value"] == "10"
    assert store["chartsearchai.referenceDate"]["value"] == ""
    assert post_attempts >= 5
