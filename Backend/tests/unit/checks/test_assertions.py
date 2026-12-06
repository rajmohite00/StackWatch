"""Unit tests for status code expression parser and assertion evaluator (AC-07.1)."""

from __future__ import annotations

import pytest

from app.core.errors import ValidationFailedError
from app.modules.checks.assertions import evaluate_assertions, parse_expected_status_codes


def test_parse_expected_status_codes() -> None:
    codes = parse_expected_status_codes("200-202, 204, 304")
    assert codes == frozenset({200, 201, 202, 204, 304})

    with pytest.raises(ValidationFailedError):
        parse_expected_status_codes("")
    with pytest.raises(ValidationFailedError):
        parse_expected_status_codes("99-200")
    with pytest.raises(ValidationFailedError):
        parse_expected_status_codes("300-200")
    with pytest.raises(ValidationFailedError):
        parse_expected_status_codes("abc")


def test_ac_07_1_assertions_pass_and_fail() -> None:
    headers = {"Content-Type": "application/json", "X-Env": "prod"}
    body = '{"status": "ok", "count": 5}'

    passing = [
        {"type": "body_contains", "value": "status"},
        {"type": "body_not_contains", "value": "error"},
        {"type": "json_path_exists", "path": "$.count"},
        {"type": "json_path_equals", "path": "$.status", "value": "ok"},
        {"type": "header_equals", "name": "x-env", "value": "prod"},
        {"type": "response_time_below", "value": 500},
    ]
    assert evaluate_assertions(passing, headers=headers, body_text=body, response_time_ms=120) == []

    degraded = '{"status": "degraded"}'
    failures = evaluate_assertions(
        [{"type": "json_path_equals", "path": "$.status", "value": "ok"}],
        headers=headers,
        body_text=degraded,
        response_time_ms=120,
    )
    assert len(failures) == 1
    assert failures[0]["reason"] == "value_mismatch"
    assert failures[0]["actual"] == "degraded"

    invalid_json_failures = evaluate_assertions(
        [{"type": "json_path_exists", "path": "$.status"}],
        headers=headers,
        body_text="not-json",
        response_time_ms=120,
    )
    assert invalid_json_failures[0]["reason"] == "invalid_json"

    multi_fail = evaluate_assertions(
        [
            {"type": "body_contains", "value": "missing"},
            {"type": "body_not_contains", "value": "degraded"},
            {"type": "header_equals", "name": "x-env", "value": "staging"},
            {"type": "response_time_below", "value": 100},
        ],
        headers=headers,
        body_text=degraded,
        response_time_ms=250,
    )
    assert len(multi_fail) == 4
