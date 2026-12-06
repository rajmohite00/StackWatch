"""Safe subset JSONPath evaluator ($ root, .key, ["key"], [index])."""

from __future__ import annotations

from typing import Any


class InvalidJsonPathError(ValueError):
    """Raised when a JSONPath expression does not match the supported safe subset."""


def parse_json_path(path: str) -> list[str | int]:
    """Parse a restricted JSONPath expression into property/index tokens."""
    if not path or not path.startswith("$"):
        raise InvalidJsonPathError("JSONPath must start with '$'.")

    tokens: list[str | int] = []
    idx = 1
    n = len(path)

    while idx < n:
        ch = path[idx]
        if ch == ".":
            idx += 1
            if idx >= n:
                raise InvalidJsonPathError("Trailing '.' in JSONPath.")
            start = idx
            while idx < n and path[idx] not in ".[":
                idx += 1
            key = path[start:idx]
            if not key or "*" in key or "?" in key:
                raise InvalidJsonPathError("Invalid key segment in JSONPath.")
            tokens.append(key)
        elif ch == "[":
            end = path.find("]", idx + 1)
            if end == -1:
                raise InvalidJsonPathError("Unclosed '[' in JSONPath.")
            inner = path[idx + 1 : end].strip()
            if (inner.startswith('"') and inner.endswith('"')) or (
                inner.startswith("'") and inner.endswith("'")
            ):
                if len(inner) <= 2:
                    raise InvalidJsonPathError("Empty quoted key.")
                tokens.append(inner[1:-1])
            elif inner.isdigit():
                tokens.append(int(inner))
            else:
                raise InvalidJsonPathError("Unsupported bracket expression in JSONPath.")
            idx = end + 1
        else:
            raise InvalidJsonPathError(f"Unexpected character '{ch}' in JSONPath.")

    return tokens


def evaluate_json_path(data: Any, path: str) -> tuple[bool, Any]:
    """Resolve a restricted JSONPath against parsed JSON data."""
    tokens = parse_json_path(path)
    current = data
    for tok in tokens:
        if isinstance(tok, str):
            if not isinstance(current, dict) or tok not in current:
                return False, None
            current = current[tok]
        else:
            if not isinstance(current, list) or tok < 0 or tok >= len(current):
                return False, None
            current = current[tok]
    return True, current
