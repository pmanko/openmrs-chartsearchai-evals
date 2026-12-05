#!/usr/bin/env python3
"""Offline integrity and repository-hygiene verifier for openmrs-chartsearchai-evals."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def verify() -> None:
    backends = json.loads((ROOT / "backends.json").read_text(encoding="utf-8"))
    models = json.loads((ROOT / "model_registry.json").read_text(encoding="utf-8"))
    cohort = json.loads((ROOT / "datasets" / "synthetic_cohort_manifest.json").read_text(encoding="utf-8"))
    arm_meta = json.loads((ROOT / "arm_metadata" / "three-tier-closeout-200.json").read_text(encoding="utf-8"))

    assert cohort["synthetic_only"] is True
    assert cohort["contains_phi"] is False

    known_patient_uuids = {
        p["uuid"]
        for group in cohort["cohorts"].values()
        for p in group["patients"]
    }
    assert len(known_patient_uuids) == 9, f"expected 3 HIV + 6 PR #631 synthetic UUIDs, got {len(known_patient_uuids)}"

    for bid, spec in backends.items():
        assert spec["modelName"] in models, f"{bid} references unregistered model {spec['modelName']}"

    for aid in arm_meta:
        assert aid in backends, f"arm_metadata key {aid} missing from backends.json"

    smoke = json.loads((ROOT / "comparison_sets" / "smoke-6.json").read_text(encoding="utf-8"))
    for bid in smoke["backend_ids"]:
        assert bid in backends, f"smoke-6 backend {bid} missing from backends.json"
    for sid in smoke["scenario_ids"]:
        spath = ROOT / "scenarios" / f"{sid}.json"
        assert spath.is_file(), f"smoke-6 scenario missing: {spath}"
        scen = json.loads(spath.read_text(encoding="utf-8"))
        assert scen["id"] == sid
        assert scen["patient_ref"] in known_patient_uuids, (
            f"scenario {sid} patient {scen['patient_ref']} not in synthetic cohort manifest"
        )

    closeout = json.loads((ROOT / "comparison_sets" / "three-tier-closeout-200.json").read_text(encoding="utf-8"))
    assert "context" not in closeout, "comparison sets must not carry external umbrella context URLs"
    for bid in closeout["backend_ids"]:
        assert bid in backends and bid in arm_meta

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
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith((".git/", ".venv/", ".pytest_cache/")) or "__pycache__" in rel:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in pat.finditer(text):
            hits.append(f"{rel}: {match.group(0)}")
    assert not hits, "Found non-OpenMRS identifiers:\n" + "\n".join(hits)


if __name__ == "__main__":
    verify()
    print("openmrs-chartsearchai-evals pack integrity & hygiene: OK")
    sys.exit(0)
