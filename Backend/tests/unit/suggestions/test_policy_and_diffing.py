"""Unit tests for Phase 8 suggestion policy, forbidden paths, and deterministic diffing."""

from __future__ import annotations

import pytest

from app.core.redaction import normalize_repo_path
from app.modules.ai.enums import Confidence
from app.modules.ai.schemas import FileChange
from app.modules.suggestions.diffing import (
    apply_file_diff_hunks,
    build_suggestion_diff,
    clamp_confidence,
)
from app.modules.suggestions.policy import (
    MAX_CHANGED_LINES,
    PolicyViolationError,
    apply_and_validate_changes,
    is_forbidden_path,
)


@pytest.mark.parametrize(
    "bad_path",
    [
        ".github/workflows/deploy.yml",
        ".github/actions/setup/action.yml",
        "package-lock.json",
        "frontend/pnpm-lock.yaml",
        "yarn.lock",
        "Backend/poetry.lock",
        "uv.lock",
        "Pipfile.lock",
        "Gemfile.lock",
        "go.sum",
        "Cargo.lock",
        ".env",
        ".env.production",
        "config/tls.pem",
        "keys/private.key",
        "certs/app.p12",
        "ssh/id_rsa",
        "secrets/api.json",
        "app/secrets/tokens.py",
        "config/credentials.yaml",
        "../etc/passwd",
        "/abs/path.py",
        "",
    ],
)
def test_forbidden_paths_rejected(bad_path: str) -> None:
    assert is_forbidden_path(bad_path) is True


def test_allowed_paths_and_normalization() -> None:
    assert normalize_repo_path("./src\\checkout.py") == "src/checkout.py"
    assert is_forbidden_path("src/checkout.py") is False
    assert is_forbidden_path("Backend/app/modules/auth/service.py") is False


def test_policy_rejects_unknown_missing_ambiguous_noop_and_too_many_files() -> None:
    fetched = {
        "src/app.py": ("x = 1\ny = 2\ny = 2\n", "sha1"),
    }

    with pytest.raises(PolicyViolationError) as exc_empty:
        apply_and_validate_changes([], fetched)
    assert exc_empty.value.reason == "validation_failed"

    with pytest.raises(PolicyViolationError) as exc_forb:
        apply_and_validate_changes(
            [
                FileChange(
                    path=".env.local",
                    original_snippet="A=1",
                    suggested_snippet="A=2",
                    explanation="nope",
                )
            ],
            fetched,
        )
    assert exc_forb.value.reason == "forbidden_path"

    with pytest.raises(PolicyViolationError) as exc_unk:
        apply_and_validate_changes(
            [
                FileChange(
                    path="src/new_file.py",
                    original_snippet="x = 1",
                    suggested_snippet="x = 2",
                    explanation="new",
                )
            ],
            fetched,
        )
    assert exc_unk.value.reason == "unknown_file"

    with pytest.raises(PolicyViolationError) as exc_missing:
        apply_and_validate_changes(
            [
                FileChange(
                    path="src/app.py",
                    original_snippet="missing_line = 9",
                    suggested_snippet="missing_line = 10",
                    explanation="missing",
                )
            ],
            fetched,
        )
    assert exc_missing.value.reason == "snippet_not_found"

    with pytest.raises(PolicyViolationError) as exc_ambig:
        apply_and_validate_changes(
            [
                FileChange(
                    path="src/app.py",
                    original_snippet="y = 2",
                    suggested_snippet="y = 3",
                    explanation="ambig",
                )
            ],
            fetched,
        )
    assert exc_ambig.value.reason == "snippet_ambiguous"

    with pytest.raises(PolicyViolationError) as exc_noop:
        apply_and_validate_changes(
            [
                FileChange(
                    path="src/app.py",
                    original_snippet="x = 1",
                    suggested_snippet="x = 1",
                    explanation="same",
                )
            ],
            fetched,
        )
    assert exc_noop.value.reason == "validation_failed"


def test_build_suggestion_diff_hunks_sha_stability_and_size_limit() -> None:
    original = "\n".join(
        [
            "def handle(timeout_ms: int = 200):",
            "    if timeout_ms < 500:",
            "        raise TimeoutError('slow')",
            "    return True",
        ]
    )
    fetched = {"src/handler.py": (original, "blobsha123")}
    changes = [
        FileChange(
            path="src/handler.py",
            original_snippet="def handle(timeout_ms: int = 200):\n    if timeout_ms < 500:",
            suggested_snippet="def handle(timeout_ms: int = 2000):\n    if timeout_ms < 2000:",
            explanation="Increase timeout threshold",
        )
    ]

    built1 = build_suggestion_diff(changes, fetched)
    built2 = build_suggestion_diff(changes, fetched)
    assert built1.diff_sha256 == built2.diff_sha256
    assert len(built1.diff_sha256) == 64
    assert len(built1.files) == 1
    assert built1.files[0].additions == 2
    assert built1.files[0].deletions == 2
    assert built1.files[0].original_content_sha == "blobsha123"
    assert "--- a/src/handler.py" in built1.unified_diff
    assert "+++ b/src/handler.py" in built1.unified_diff
    hunk_lines = built1.files[0].hunks[0].lines
    assert any(line.type == "del" and line.old_no == 1 for line in hunk_lines)
    assert any(line.type == "add" and line.new_no == 1 for line in hunk_lines)
    assert any(line.type == "context" for line in hunk_lines)

    # Exceeding MAX_CHANGED_LINES raises too_large
    big_orig = "\n".join(f"line_{i} = {i}" for i in range(MAX_CHANGED_LINES + 10))
    big_new = "\n".join(f"line_{i} = {i + 1}" for i in range(MAX_CHANGED_LINES + 10))
    with pytest.raises(PolicyViolationError) as exc_big:
        build_suggestion_diff(
            [
                FileChange(
                    path="src/big.py",
                    original_snippet=big_orig,
                    suggested_snippet=big_new,
                    explanation="huge change",
                )
            ],
            {"src/big.py": (big_orig, "bigsha")},
        )
    assert exc_big.value.reason == "too_large"


def test_clamp_confidence_never_exceeds_hypothesis_ceiling() -> None:
    assert clamp_confidence(Confidence.HIGH, Confidence.LOW) == Confidence.LOW
    assert clamp_confidence(Confidence.HIGH, Confidence.MEDIUM) == Confidence.MEDIUM
    assert clamp_confidence(Confidence.LOW, Confidence.HIGH) == Confidence.LOW
    assert clamp_confidence(Confidence.HIGH, Confidence.HIGH) == Confidence.HIGH


def test_apply_file_diff_hunks_reconstructs_exact_content() -> None:
    original = "\n".join(f"line {i}" for i in range(1, 21)) + "\n"
    built = build_suggestion_diff(
        [
            FileChange(
                path="src/multi.py",
                original_snippet="line 15",
                suggested_snippet="line 15 updated\nline 15b",
                explanation="Add line after line 15",
            )
        ],
        {"src/multi.py": (original, "sha1")},
    )
    rebuilt = apply_file_diff_hunks(original, built.files[0])
    expected = original.replace("line 15\n", "line 15 updated\nline 15b\n")
    assert rebuilt == expected

    no_nl_orig = "first\nsecond"
    built_no_nl = build_suggestion_diff(
        [
            FileChange(
                path="src/short.py",
                original_snippet="first",
                suggested_snippet="FIRST",
                explanation="Uppercase first",
            )
        ],
        {"src/short.py": (no_nl_orig, "sha2")},
    )
    assert apply_file_diff_hunks(no_nl_orig, built_no_nl.files[0]) == "FIRST\nsecond"
