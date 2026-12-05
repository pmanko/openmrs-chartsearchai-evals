"""Pytest suite verifying synthetic cohort provenance, comparison manifests, and hygiene."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_eval_pack_integrity_and_hygiene() -> None:
    spec = importlib.util.spec_from_file_location("verify_pack", ROOT / "scripts" / "verify_pack.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.verify()
