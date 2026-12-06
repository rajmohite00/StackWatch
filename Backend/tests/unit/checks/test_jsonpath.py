"""Unit tests for the safe JSONPath evaluator."""

from __future__ import annotations

import pytest

from app.modules.checks.jsonpath import InvalidJsonPathError, evaluate_json_path


def test_jsonpath_valid_expressions() -> None:
    payload = {
        "status": "ok",
        "meta data": {"version": 2},
        "items": [{"name": "first"}, {"name": "second"}],
    }
    assert evaluate_json_path(payload, "$") == (True, payload)
    assert evaluate_json_path(payload, "$.status") == (True, "ok")
    assert evaluate_json_path(payload, '$["meta data"].version') == (True, 2)
    assert evaluate_json_path(payload, "$.items[1].name") == (True, "second")
    assert evaluate_json_path(payload, "$.items[5]") == (False, None)
    assert evaluate_json_path(payload, "$.missing") == (False, None)


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "status",
        "$.",
        "$.*",
        "$.items[?(@.id==1)]",
        "$.items[unclosed",
        '$[""]',
        "$invalid",
    ],
)
def test_jsonpath_rejects_unsupported_syntax(bad_path: str) -> None:
    with pytest.raises(InvalidJsonPathError):
        evaluate_json_path({}, bad_path)
