#!/usr/bin/env python3
"""Offline integrity and repository-hygiene verifier for openmrs-chartsearchai-evals."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def verify() -> None:
    backends = json.loads((ROOT / "backends.json").read_text(encoding="utf-8"))
    models = json.loads((ROOT / "model_registry.json").read_text(encoding="utf-8"))
    cohort = json.loads(
        (ROOT / "datasets" / "synthetic_cohort_manifest.json").read_text(encoding="utf-8")
    )
    arm_meta_closeout = json.loads(
        (ROOT / "arm_metadata" / "three-tier-closeout-200.json").read_text(encoding="utf-8")
    )

    assert cohort["synthetic_only"] is True
    assert cohort["contains_phi"] is False

    known_patient_uuids = {
        p["uuid"]
        for group in cohort["cohorts"].values()
        for p in group["patients"]
    }
    assert len(known_patient_uuids) == 9, (
        f"expected 3 HIV + 6 PR #631 synthetic UUIDs, got {len(known_patient_uuids)}"
    )

    for bid, spec in backends.items():
        assert spec["modelName"] in models, f"{bid} references unregistered model {spec['modelName']}"

    for aid in arm_meta_closeout:
        assert aid in backends, f"arm_metadata key {aid} missing from backends.json"

    scenario_files = sorted((ROOT / "scenarios").glob("*.json"))
    chart_files = sorted((ROOT / "charts").glob("*.json"))
    assert len(scenario_files) == 34, f"expected 34 scenario JSON files, got {len(scenario_files)}"
    assert len(chart_files) == 8, f"expected 8 chart snapshot JSON files, got {len(chart_files)}"

    chart_by_patient: dict[str, Path] = {}
    for cpath in chart_files:
        cdata = json.loads(cpath.read_text(encoding="utf-8"))
        puuid = str((cdata.get("patient") or {}).get("uuid") or "")
        assert puuid in known_patient_uuids, f"chart fixture {cpath.name} has unknown patient {puuid}"
        assert isinstance(cdata.get("chart_snapshot"), str) and cdata["chart_snapshot"].strip(), (
            f"chart fixture {cpath.name} missing chart_snapshot"
        )
        assert isinstance(cdata.get("mappings"), list) and cdata["mappings"], (
            f"chart fixture {cpath.name} missing mappings"
        )
        chart_by_patient[puuid] = cpath

    for spath in scenario_files:
        scen = json.loads(spath.read_text(encoding="utf-8"))
        assert scen["id"] == spath.stem
        assert scen["patient_ref"] in known_patient_uuids, (
            f"scenario {scen['id']} patient {scen['patient_ref']} not in synthetic cohort manifest"
        )
        assert scen["patient_ref"] in chart_by_patient, (
            f"scenario {scen['id']} patient {scen['patient_ref']} lacks chart fixture under charts/"
        )

    for cpath in sorted((ROOT / "comparison_sets").glob("*.json")):
        cset = json.loads(cpath.read_text(encoding="utf-8"))
        assert "context" not in cset, (
            f"comparison set {cpath.name} must not carry external umbrella context URLs"
        )
        per_set_meta_path = ROOT / "arm_metadata" / cpath.name
        arm_meta = (
            json.loads(per_set_meta_path.read_text(encoding="utf-8"))
            if per_set_meta_path.is_file()
            else arm_meta_closeout
        )
        for bid in cset["backend_ids"]:
            assert bid in backends, f"{cpath.name} backend {bid} missing from backends.json"
            assert bid in arm_meta, (
                f"{cpath.name} backend {bid} missing from resolved arm_metadata ({per_set_meta_path.name if per_set_meta_path.is_file() else 'three-tier-closeout-200.json'})"
            )
        for sid in cset["scenario_ids"]:
            assert (ROOT / "scenarios" / f"{sid}.json").is_file(), (
                f"{cpath.name} scenario missing: {sid}"
            )

    closeout = json.loads(
        (ROOT / "comparison_sets" / "three-tier-closeout-200.json").read_text(encoding="utf-8")
    )
    for bid in closeout["backend_ids"]:
        assert bid in backends and bid in arm_meta_closeout

    slice_path = ROOT / "datasets" / "demo_631_slice.json.gz"
    assert slice_path.is_file(), f"missing demo slice fixture: {slice_path}"
    slice_raw = gzip.decompress(slice_path.read_bytes()).decode("utf-8")
    slice_data = json.loads(slice_raw)
    assert slice_data.get("schema_version") == "openmrs_demo_631_slice.v1"

    forbidden_hex = (
        "6f70656e636c696e6169",
        "77616873",
        "636174616c797374",
        "6c617961",
        "646973736572746174696f6e",
        "706864",
    )
    words = [bytes.fromhex(h).decode("ascii") for h in forbidden_hex]
    pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)
    hits = []
    for match in pat.finditer(slice_raw):
        hits.append(f"datasets/demo_631_slice.json.gz (decompressed): {match.group(0)}")
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if (
            rel.startswith((".git/", ".venv/", ".pytest_cache/", "artifacts/", "build/", "dist/"))
            or "__pycache__" in rel
            or ".egg-info" in rel
            or rel.endswith(".gz")
        ):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in pat.finditer(text):
            hits.append(f"{rel}: {match.group(0)}")
    assert not hits, "Found non-OpenMRS identifiers:\n" + "\n".join(hits)


if __name__ == "__main__":
    verify()
    print("openmrs-chartsearchai-evals pack integrity & hygiene: OK")
    sys.exit(0)
