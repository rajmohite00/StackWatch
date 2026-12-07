"""Unit tests for Phase 11.6 multi-region validation and serialization."""

from __future__ import annotations

import pytest

from app.modules.monitors.schemas import MonitorCreate, normalize_check_regions


def test_monitor_region_validation_and_dedup() -> None:
    assert normalize_check_regions(["us-east", "eu-west", "us-east"]) == ["us-east", "eu-west"]

    with pytest.raises(ValueError):
        normalize_check_regions([])
    with pytest.raises(ValueError):
        normalize_check_regions(["mars-1"])

    created = MonitorCreate(
        name="Multi-region probe",
        url="https://example.com/health",
        regions=["us-west", "ap-south"],
    )
    assert created.regions == ["us-west", "ap-south"]
