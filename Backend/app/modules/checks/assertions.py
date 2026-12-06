"""Status code expression parser and API monitor assertion evaluator."""

from __future__ import annotations

import json
from typing import Any

from app.core.errors import ValidationFailedError
from app.modules.checks.jsonpath import InvalidJsonPathError, evaluate_json_path


def parse_expected_status_codes(expr: str) -> frozenset[int]:
    """Parse an expression like '200-299,304' into a set of HTTP status codes."""
    raw_parts = [part.strip() for part in expr.split(",") if part.strip()]
    if not raw_parts or len(raw_parts) > 20:
        raise ValidationFailedError(
            message="Expected status codes must contain 1 to 20 comma-separated parts."
        )

    codes: set[int] = set()
    for part in raw_parts:
        if "-" in part:
            bounds = part.split("-", 1)
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                raise ValidationFailedError(message=f"Invalid status range '{part}'.")
            start, end = int(bounds[0]), int(bounds[1])
            if not (100 <= start <= end <= 599):
                raise ValidationFailedError(
                    message=f"Status range '{part}' must be within 100-599."
                )
            codes.update(range(start, end + 1))
        else:
            if not part.isdigit():
                raise ValidationFailedError(message=f"Invalid status code '{part}'.")
            code = int(part)
            if not (100 <= code <= 599):
                raise ValidationFailedError(message=f"Status code '{part}' must be within 100-599.")
            codes.add(code)

    return frozenset(codes)


def evaluate_assertions(
    assertions: list[dict[str, Any]],
    *,
    headers: dict[str, str],
    body_text: str | None,
    response_time_ms: int,
) -> list[dict[str, Any]]:
    """Evaluate all configured assertions and return any failures."""
    if not assertions:
        return []

    failures: list[dict[str, Any]] = []
    lower_headers = {k.lower(): v for k, v in headers.items()}

    parsed_json: Any = None
    json_loaded = False
    json_error = False

    def _get_json() -> tuple[bool, Any]:
        nonlocal parsed_json, json_loaded, json_error
        if not json_loaded:
            json_loaded = True
            try:
                parsed_json = json.loads(body_text or "")
            except (json.JSONDecodeError, TypeError):
                json_error = True
        return not json_error, parsed_json

    for assertion in assertions:
        a_type = str(assertion.get("type", ""))
        if a_type == "body_contains":
            needle = str(assertion.get("value", ""))
            if body_text is None or needle not in body_text:
                failures.append({"type": a_type, "reason": "text_not_found", "expected": needle})
        elif a_type == "body_not_contains":
            needle = str(assertion.get("value", ""))
            if body_text is not None and needle in body_text:
                failures.append(
                    {"type": a_type, "reason": "forbidden_text_found", "expected": needle}
                )
        elif a_type == "json_path_exists":
            path = str(assertion.get("path", ""))
            ok, data = _get_json()
            if not ok:
                failures.append({"type": a_type, "path": path, "reason": "invalid_json"})
                continue
            try:
                found, _ = evaluate_json_path(data, path)
            except InvalidJsonPathError:
                failures.append({"type": a_type, "path": path, "reason": "invalid_path"})
                continue
            if not found:
                failures.append({"type": a_type, "path": path, "reason": "path_not_found"})
        elif a_type == "json_path_equals":
            path = str(assertion.get("path", ""))
            expected = assertion.get("value")
            ok, data = _get_json()
            if not ok:
                failures.append({"type": a_type, "path": path, "reason": "invalid_json"})
                continue
            try:
                found, actual = evaluate_json_path(data, path)
            except InvalidJsonPathError:
                failures.append({"type": a_type, "path": path, "reason": "invalid_path"})
                continue
            if not found:
                failures.append({"type": a_type, "path": path, "reason": "path_not_found"})
            elif type(actual) is not type(expected) or actual != expected:
                failures.append(
                    {
                        "type": a_type,
                        "path": path,
                        "reason": "value_mismatch",
                        "expected": expected,
                        "actual": actual,
                    }
                )
        elif a_type == "header_equals":
            name = str(assertion.get("name", ""))
            expected_val = str(assertion.get("value", ""))
            actual_val = lower_headers.get(name.lower())
            if actual_val != expected_val:
                failures.append(
                    {
                        "type": a_type,
                        "name": name,
                        "reason": "header_mismatch",
                        "expected": expected_val,
                        "actual": actual_val,
                    }
                )
        elif a_type == "response_time_below":
            threshold = int(assertion.get("value", 0))
            if response_time_ms >= threshold:
                failures.append(
                    {
                        "type": a_type,
                        "reason": "latency_exceeded",
                        "expected": threshold,
                        "actual": response_time_ms,
                    }
                )

    return failures
